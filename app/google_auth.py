"""Google арқылы кіру — жұмыс үстелі қосымшасы үшін (OAuth 2.0 + OpenID Connect, Authlib; RFC 8252).

Ағын:
  1. Қосымша браузерде ашады: /auth/google/desktop?redirect_uri=http://127.0.0.1:<порт>/callback
     &code_challenge=<S256>&state=<кездейсоқ>. Сервер тек loopback мекенжайын қабылдайды.
  2. Сервер Google-ға бағыттайды (state, nonce, PKCE — Authlib), Google /auth/google/callback-ке қайтарады.
  3. id_token тексеріледі, пайдаланушы табылады/байланысады, сосын қосымшаның портына бір реттік
     `code` жіберіледі (қолтаңбалы, 2 минут, тек бір рет).
  4. Қосымша POST /api/v1/auth/google/exchange {code, verifier} → API токені, ал жаңа пайдаланушыға —
     pending_token (профильді толтыру үшін, 15 минут) → POST /api/v1/auth/google/complete.
Код ұсталса да пайдасыз: verifier тек қосымшаның жадында (PKCE).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from urllib.parse import urlencode, urlsplit

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.flask_client import OAuth
from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .db import find_user_by_email, find_user_by_google_sub, get_db, link_google

bp = Blueprint("google", __name__, url_prefix="/auth/google")

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
CODE_TTL_S = 120
PENDING_TTL_S = 15 * 60
_DESKTOP = "google_desktop"
_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")       # base64url(SHA-256), толтырғышсыз
_STATE_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

NOTICES = {
    "not_configured": "Google арқылы кіру әлі бапталмаған. Әзірге логин мен құпиясөзді пайдаланыңыз.",
    "failed": "Google арқылы кіру сәтсіз аяқталды немесе тоқтатылды. Қайта көріңіз.",
    "unverified": "Бұл Google аккаунтының email-і расталмаған. Басқа аккаунтты таңдаңыз.",
    "bad_request": "Сұраныс қате: Google арқылы кіруді DalaCarbon AI қосымшасынан бастаңыз.",
}


def init_google(app) -> None:
    """GOOGLE_CLIENT_ID/SECRET берілсе ғана Google клиентін тіркейді."""
    enabled = bool(app.config.get("GOOGLE_CLIENT_ID") and app.config.get("GOOGLE_CLIENT_SECRET"))
    app.config["GOOGLE_ENABLED"] = enabled
    if enabled:
        oauth = OAuth(app)
        oauth.register(
            name="google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            server_metadata_url=GOOGLE_METADATA_URL,
            client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
        )
        app.extensions["dalacarbon_oauth"] = oauth
    app.extensions["google_used_codes"] = _UsedCodes()
    app.register_blueprint(bp)


def google_client():
    return current_app.extensions["dalacarbon_oauth"].create_client("google")


# ───────────────────────── Қолтаңбалы кодтар ─────────────────────────

def _signer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=salt)


class _UsedCodes:
    """Бір реттік кодтар екінші рет қолданылмасын (жад; кодтың өзі 2 минутта ескіреді)."""

    def __init__(self):
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def use(self, jti: str) -> bool:
        now = time.monotonic()
        with self._lock:
            for k in [k for k, t in self._seen.items() if now - t > CODE_TTL_S * 2]:
                del self._seen[k]
            if jti in self._seen:
                return False
            self._seen[jti] = now
            return True


def s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def make_code(challenge: str, *, uid: int | None = None, pending: dict | None = None) -> str:
    payload: dict = {"jti": secrets.token_urlsafe(12), "challenge": challenge}
    if uid is not None:
        payload["uid"] = uid
    if pending is not None:
        payload["pending"] = pending
    return _signer("google-desktop-code").dumps(payload)


class GoogleCodeError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def read_code(code: str, verifier: str) -> dict:
    """Кодты тексереді: қолтаңба, мерзімі, PKCE, бір рет қолдану. Қате болса GoogleCodeError."""
    try:
        data = _signer("google-desktop-code").loads(code or "", max_age=CODE_TTL_S)
    except SignatureExpired as exc:
        raise GoogleCodeError("Google коды ескірді. Қайта кіріп көріңіз.", 410) from exc
    except BadSignature as exc:
        raise GoogleCodeError("Google коды жарамсыз.", 400) from exc
    if not verifier or not hmac.compare_digest(s256(verifier), str(data.get("challenge", ""))):
        raise GoogleCodeError("Google коды бұл қосымшаға берілмеген.", 400)
    if not current_app.extensions["google_used_codes"].use(str(data.get("jti"))):
        raise GoogleCodeError("Google коды бұрын қолданылған. Қайта кіріп көріңіз.", 410)
    return data


def pending_token(pending: dict) -> str:
    return _signer("google-pending").dumps(pending)


def read_pending(token: str) -> dict:
    try:
        return _signer("google-pending").loads(token or "", max_age=PENDING_TTL_S)
    except SignatureExpired as exc:
        raise GoogleCodeError("Профильді толтыру уақыты өтті. Google арқылы қайта кіріңіз.", 410) from exc
    except BadSignature as exc:
        raise GoogleCodeError("Google сеансы жарамсыз. Қайта кіріңіз.", 410) from exc


# ───────────────────────── Браузер беттері ─────────────────────────

def valid_loopback(uri: str) -> bool:
    """Тек http://127.0.0.1:<порт>/callback (немесе localhost) — басқа сайтқа код жіберілмейді."""
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS and port is not None
            and 1024 <= port <= 65535 and parts.path == "/callback" and not parts.query
            and not parts.fragment and not parts.username and not parts.password)


def _message_page(reason: str, status: int):
    return render_template("message.html", title="Google арқылы кіру", message=NOTICES[reason]), status


def _back_to_app(desk: dict, **params):
    return redirect(desk["redirect_uri"] + "?" + urlencode({**params, "state": desk["state"]}))


@bp.get("/desktop")
def desktop_start():
    uri = request.args.get("redirect_uri", "")
    challenge = request.args.get("code_challenge", "")
    state = request.args.get("state", "")
    if not (valid_loopback(uri) and _CHALLENGE_RE.match(challenge) and _STATE_RE.match(state)):
        return _message_page("bad_request", 400)
    desk = {"redirect_uri": uri, "challenge": challenge, "state": state}
    if not current_app.config.get("GOOGLE_ENABLED"):
        return _back_to_app(desk, error="not_configured", error_description=NOTICES["not_configured"])
    session[_DESKTOP] = desk
    callback_url = current_app.config.get("GOOGLE_REDIRECT_URI") or url_for("google.callback", _external=True)
    return google_client().authorize_redirect(callback_url, prompt="select_account")


@bp.get("/callback")
def callback():
    desk = session.pop(_DESKTOP, None)
    if not desk:
        return _message_page("bad_request", 400)
    if not current_app.config.get("GOOGLE_ENABLED"):
        return _back_to_app(desk, error="not_configured", error_description=NOTICES["not_configured"])
    try:
        token = google_client().authorize_access_token()  # state, PKCE, id_token қолтаңбасы, nonce
    except OAuthError:
        return _back_to_app(desk, error="failed", error_description=NOTICES["failed"])
    info = token.get("userinfo") or {}
    sub, email = info.get("sub"), (info.get("email") or "").lower()
    if not sub or not email:
        return _back_to_app(desk, error="failed", error_description=NOTICES["failed"])
    if not info.get("email_verified"):
        return _back_to_app(desk, error="unverified", error_description=NOTICES["unverified"])

    conn = get_db()
    user = find_user_by_google_sub(conn, sub)
    if user is None:
        user = find_user_by_email(conn, email)
        # Google email-ді растады — бұрын тіркелген аккаунтқа байланыстырамыз. Email бұрын расталмаған
        # болса, ескі құпиясөз бен сессиялар жабылады (бөтен адам ашқан болуы мүмкін — pre-hijacking).
        if user is not None and link_google(conn, user["id"], sub):
            current_app.logger.info("google link user=%s: unverified password removed", user["id"])
    if user is not None:
        code = make_code(desk["challenge"], uid=user["id"])
    else:
        code = make_code(desk["challenge"], pending={"sub": sub, "email": email, "name": info.get("name") or ""})
    return _back_to_app(desk, code=code)
