"""Құпиясөзді хештеу, CSRF қорғанысы және HTTP қауіпсіздік тақырыптары."""

from __future__ import annotations

import hmac
import math
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import abort, current_app, request, session

# Argon2id (OWASP №1 ұсынысы). argon2-cffi әдепкі мәндері: 64 МиБ жад,
# 3 итерация, 4 параллель ағын — OWASP минимумынан (19 МиБ, t=2) жоғары.
# Тұз (salt) әр хешке автоматты түрде қосылады.
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:  # тек Google арқылы кіретін аккаунт
        verify_dummy(password)
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Хеш параметрлері ескірсе (мысалы, жад көбейтілсе) — кіргенде жаңартамыз."""
    return _hasher.check_needs_rehash(password_hash)


# Логин табылмаса да Argon2 тексерісі бәрібір орындалады — жауап уақыты
# бойынша «мұндай логин бар ма» деген ақпарат сыртқа шықпайды (OWASP).
_DUMMY_HASH = _hasher.hash("dalacarbon-timing-equaliser")


def verify_dummy(password: str) -> None:
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


_CSRF_SESSION_KEY = "_csrf_token"


def csrf_token() -> str:
    """Сессияға байланған CSRF токенін қайтарады (жоқ болса жасайды)."""
    token = session.get(_CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[_CSRF_SESSION_KEY] = token
    return token


def check_csrf() -> None:
    """POST сұранысындағы токенді тексереді; сәйкес келмесе 400 қайтарады."""
    sent = request.form.get("csrf_token", "")
    expected = session.get(_CSRF_SESSION_KEY, "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Форманың мерзімі өтті. Бетті жаңартып, қайта жіберіңіз.")


_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        # NDVI картасының тайлдары: Esri спутнигі, OpenStreetMap, NASA GIBS, Copernicus Sentinel Hub
        "img-src 'self' data: https://server.arcgisonline.com https://tile.openstreetmap.org"
        " https://gibs.earthdata.nasa.gov https://sh.dataspace.copernicus.eu",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
    ]
)


HSTS = "max-age=31536000; includeSubDomains"


def add_security_headers(response):
    response.headers.setdefault("Content-Security-Policy", _CSP)
    if request.is_secure:  # тек HTTPS арқылы келген жауапқа (HTTP-де браузер бәрібір елемейді)
        response.headers.setdefault("Strict-Transport-Security", HSTS)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


# ---------- Сұраныс жиілігін шектеу (brute force, спам) ----------
# Жадта сақталады: бір серверлік процеске жеткілікті. Бірнеше процесс/сервер болса — Redis сияқты ортақ қойма керек.

class RateLimiter:
    """Жылжымалы терезе: `window_s` секундта бір кілтке ең көбі `limit` оқиға."""

    def __init__(self, limit: int, window_s: int):
        self.limit, self.window = limit, window_s
        self._hits: dict = defaultdict(deque)
        self._lock = threading.Lock()

    def _fresh(self, key, now: float) -> deque | None:
        q = self._hits.get(key)
        if q is None:
            return None
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:  # бос кілттерді өшіреміз — жад шексіз өспесін
            del self._hits[key]
            return None
        return q

    def retry_after(self, key) -> int:
        """Шектеу әлі қанша секунд әрекет етеді (0 — шектеу жоқ). Оқиғаны санамайды."""
        now = time.monotonic()
        with self._lock:
            q = self._fresh(key, now)
            if q is None or len(q) < self.limit:
                return 0
            return max(1, math.ceil(self.window - (now - q[0])))

    def record(self, key) -> None:
        with self._lock:
            self._fresh(key, time.monotonic())
            self._hits[key].append(time.monotonic())

    def allow(self, key) -> bool:
        """Шектеуден аспаса — оқиғаны санап, True қайтарады."""
        now = time.monotonic()
        with self._lock:
            q = self._fresh(key, now)
            if q is not None and len(q) >= self.limit:
                return False
            self._hits[key].append(now)
            return True

    def reset(self, key) -> None:
        with self._lock:
            self._hits.pop(key, None)


def get_limiter(name: str) -> RateLimiter:
    """Қосымшаға ортақ шектегіш. Мәні конфигтегі <NAME>_RATE = (саны, секунд)."""
    ext = current_app.extensions
    key = f"{name}_limiter"
    if key not in ext:
        limit, window = current_app.config[f"{name.upper()}_RATE"]
        ext[key] = RateLimiter(limit, window)
    return ext[key]


def client_ip() -> str:
    """Клиенттің IP-і. Сервер прокси (nginx) артында болса, ProxyFix қосылуы тиіс — әйтпесе бұл прокси IP-і."""
    return request.remote_addr or "?"


def wait_message(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    return f"Тым көп әрекет жасалды. {minutes} минуттан соң қайта көріңіз."
