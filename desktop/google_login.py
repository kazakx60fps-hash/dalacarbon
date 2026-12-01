"""Google арқылы кіру — жұмыс үстелі қосымшасына арналған ағын (RFC 8252: loopback + PKCE).

1. Қосымша 127.0.0.1-дегі кездейсоқ портта уақытша HTTP тыңдаушы ашады.
2. Браузерде сервердің /auth/google/desktop бетін ашады (redirect_uri = сол порт, code_challenge, state).
3. Сервер Google-мен OAuth жасайды (state, nonce, PKCE — серверде) да, бір реттік `code`-ты осы портқа
   қайтарады. Код 2 минут жарамды, тек code_verifier-ді білетін қосымша ғана оны токенге айырбастай алады —
   сондықтан кодты ұстап алған басқа бағдарлама оны пайдалана алмайды.
4. Қосымша `POST /api/v1/auth/google/exchange {code, verifier}` → токен (немесе жаңа профильді толтыру).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices

TIMEOUT_MS = 3 * 60 * 1000
CALLBACK_PATH = "/callback"

DONE_PAGE = """<!doctype html><html lang="kk"><meta charset="utf-8"><title>DalaCarbon AI</title>
<body style="margin:0;height:100vh;display:grid;place-items:center;background:#08201A;color:#ECF1EE;
font:16px Segoe UI,system-ui,sans-serif"><div style="text-align:center;max-width:420px">
<h1 style="color:#F2C46A;font-size:26px">{title}</h1><p>{text}</p></div></body></html>"""


def make_verifier() -> str:
    return secrets.token_urlsafe(48)


def challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class _Handler(BaseHTTPRequestHandler):
    flow: "GoogleLogin"

    def do_GET(self) -> None:  # noqa: N802 (http.server атауы)
        url = urlparse(self.path)
        if url.path != CALLBACK_PATH:
            self.send_response(404)
            self.end_headers()
            return
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        ok = self.flow.receive(params)
        title, text = (("Кіру аяқталды", "DalaCarbon AI қосымшасына оралыңыз — бұл бетті жабуға болады.") if ok else
                       ("Кіру тоқтатылды", "Қосымшаға оралып, қайта көріңіз."))
        body = DONE_PAGE.format(title=title, text=text).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:  # терминалға лас жазбалар шықпасын
        return


class GoogleLogin(QObject):
    """code_received(code, verifier) немесе failed(хабар)."""

    code_received = pyqtSignal(str, str)
    failed = pyqtSignal(str)
    _deliver = pyqtSignal(dict)

    def __init__(self, server_url: str, parent: QObject | None = None):
        super().__init__(parent)
        self.server_url = server_url.rstrip("/")
        self.verifier = make_verifier()
        self.state = secrets.token_urlsafe(24)
        self._httpd: HTTPServer | None = None
        self._done = False
        self._deliver.connect(self._on_params)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._fail("Google арқылы кіру уақыты өтті. Қайта көріңіз."))

    def start(self) -> None:
        handler = type("Handler", (_Handler,), {"flow": self})
        self._httpd = HTTPServer(("127.0.0.1", 0), handler)
        port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        query = urlencode({
            "redirect_uri": f"http://127.0.0.1:{port}{CALLBACK_PATH}",
            "code_challenge": challenge_for(self.verifier),
            "state": self.state,
        })
        self._timer.start(TIMEOUT_MS)
        if not QDesktopServices.openUrl(QUrl(f"{self.server_url}/auth/google/desktop?{query}")):
            self._fail("Браузер ашылмады.")

    def receive(self, params: dict) -> bool:
        """HTTP ағынынан шақырылады — нәтижені UI ағынына сигналмен береміз."""
        ok = params.get("state") == self.state and bool(params.get("code"))
        self._deliver.emit(params)
        return ok

    def _on_params(self, params: dict) -> None:
        if self._done:
            return
        if params.get("state") != self.state:
            self._fail("Google жауабы бұл сұранысқа сәйкес келмейді. Қайта көріңіз.")
            return
        if params.get("error") or not params.get("code"):
            self._fail(params.get("error_description") or "Google арқылы кіру сәтсіз аяқталды немесе тоқтатылды.")
            return
        self._done = True
        self._stop()
        self.code_received.emit(params["code"], self.verifier)

    def _fail(self, message: str) -> None:
        if self._done:
            return
        self._done = True
        self._stop()
        self.failed.emit(message)

    def cancel(self) -> None:
        self._done = True
        self._stop()

    def _stop(self) -> None:
        self._timer.stop()
        if self._httpd is not None:
            httpd, self._httpd = self._httpd, None
            threading.Thread(target=httpd.shutdown, daemon=True).start()
