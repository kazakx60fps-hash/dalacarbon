"""Flask серверінің `/api/v1` клиенті және фондық ағындар.

Барлық желі сұранысы фондық ағында (QThreadPool) орындалады, нәтижесі UI ағынына сигнал арқылы
қайтады — терезе ешқашан «қатып» қалмайды. Қате мәтіндері сервердің өзінен келеді (қазақша).
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import requests
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from . import __version__

TIMEOUT = 20
ASSISTANT_TIMEOUT = 75
Json = dict[str, Any]

NETWORK_ERROR = "Серверге қосылу мүмкін болмады. Сервер іске қосулы ма? (python run.py)"


@dataclass
class ApiError(Exception):
    status: int
    message: str
    errors: dict[str, str] = field(default_factory=dict)
    payload: Json = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message

    @property
    def is_auth(self) -> bool:
        return self.status == 401

    @property
    def is_paywall(self) -> bool:
        return self.status == 402

    @property
    def is_network(self) -> bool:
        return self.status == 0


class Api:
    """Синхронды клиент (фондық ағыннан шақырылады). Токен — Bearer тақырыбында."""

    def __init__(self, base_url: str, token: str | None = None, session: requests.Session | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.http = session or requests.Session()
        self.http.headers["User-Agent"] = f"DalaCarbon-Desktop/{__version__}"

    # ── төменгі деңгей ──

    def _url(self, path: str) -> str:
        return f"{self.base_url}/api/v1{path}"

    def _send(self, method: str, path: str, json: Json | None = None, params: Json | None = None,
              timeout: float = TIMEOUT, raw: bool = False):
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            resp = self.http.request(method, self._url(path), json=json, params=params,
                                     headers=headers, timeout=timeout)
        except requests.Timeout as exc:
            raise ApiError(0, "Сервер уақытында жауап бермеді. Қайта көріңіз.") from exc
        except requests.RequestException as exc:
            raise ApiError(0, NETWORK_ERROR) from exc
        if raw and resp.ok:
            return resp
        if resp.status_code == 204:
            return {}
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if not resp.ok or data.get("ok") is False:
            message = data.get("error") or f"Сервер қатесі ({resp.status_code})"
            raise ApiError(resp.status_code, message, data.get("errors") or {}, data)
        return data

    # ── кіру / тіркелу ──

    def login(self, login: str, password: str) -> Json:
        return self._send("POST", "/auth/login", {"login": login, "password": password})

    def register(self, form: Json) -> Json:
        return self._send("POST", "/auth/register", form)

    def forgot(self, email: str) -> Json:
        return self._send("POST", "/auth/forgot", {"email": email})

    def logout(self) -> None:
        if self.token:
            try:
                self._send("POST", "/auth/logout")
            except ApiError:
                pass  # токен бәрібір өшіріледі
        self.token = None

    def google_exchange(self, code: str, verifier: str) -> Json:
        return self._send("POST", "/auth/google/exchange", {"code": code, "verifier": verifier})

    def google_complete(self, form: Json) -> Json:
        return self._send("POST", "/auth/google/complete", form)

    def meta(self) -> Json:
        return self._send("GET", "/meta")

    def health(self) -> Json:
        return self._send("GET", "/meta", timeout=5)

    # ── деректер ──

    def me(self) -> Json:
        return self._send("GET", "/me")

    def dashboard(self) -> Json:
        return self._send("GET", "/dashboard")

    def parcels(self) -> Json:
        return self._send("GET", "/parcels")

    def add_parcel(self, form: Json) -> Json:
        return self._send("POST", "/parcels", form)

    def delete_parcel(self, parcel_id: int) -> Json:
        return self._send("DELETE", f"/parcels/{int(parcel_id)}")

    def admin_users(self) -> Json:
        return self._send("GET", "/admin/users")

    def admin_change_role(self, user_id: int, role: str) -> Json:
        return self._send("PATCH", f"/admin/users/{user_id}/role", {"role": role})

    def admin_parcels(self) -> Json:
        return self._send("GET", "/admin/parcels")

    def report_csv(self) -> tuple[str, bytes]:
        resp = self._send("GET", "/report.csv", raw=True)
        name = "dalacarbon-report.csv"
        disp = resp.headers.get("Content-Disposition", "")
        if 'filename="' in disp:
            name = disp.split('filename="', 1)[1].split('"', 1)[0]
        return name, resp.content

    def assistant(self, messages: list[Json]) -> Json:
        return self._send("POST", "/assistant", {"messages": messages}, timeout=ASSISTANT_TIMEOUT)

    # ── жазылым ──

    def billing(self) -> Json:
        return self._send("GET", "/billing")

    def quote(self, period: str, promo: str | None = None) -> Json:
        return self._send("POST", "/billing/quote", {"period": period, "promo": promo or ""})

    def pay(self, payload: Json) -> Json:
        if "card_number" in payload or "cvv" in payload:
            raise ValueError("Карта нөмірі мен CVV серверге жіберілмейді")
        return self._send("POST", "/billing/pay", payload)


# ───────────────────────── Фондық орындау ─────────────────────────

class _Signals(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(object)


class _Job(QRunnable):
    def __init__(self, fn: Callable[[], Any]):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self.fn()
        except ApiError as exc:
            self.signals.failed.emit(exc)
        except Exception as exc:  # бағдарлама қатесі — пайдаланушыға жалпы хабар, терминалға толығы
            traceback.print_exc()
            self.signals.failed.emit(ApiError(-1, f"Күтпеген қате: {exc}"))
        else:
            self.signals.done.emit(result)


_alive: set[_Job] = set()


def run_async(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
              on_error: Callable[[ApiError], None] | None = None) -> None:
    """fn() фондық ағында орындалады; on_done / on_error — UI ағынында."""
    job = _Job(fn)
    _alive.add(job)

    def finish(callback, value):
        _alive.discard(job)
        if callback:
            callback(value)

    job.signals.done.connect(lambda v: finish(on_done, v))
    job.signals.failed.connect(lambda e: finish(on_error, e))
    QThreadPool.globalInstance().start(job)
