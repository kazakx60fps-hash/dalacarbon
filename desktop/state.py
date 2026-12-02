"""Сақталатын күй: сервер мекенжайы, кіру токені және интерфейс баптаулары.

Файл: %APPDATA%\\DalaCarbon\\session.json. Токен Windows DPAPI арқылы шифрланады (тек осы пайдаланушы
осы компьютерде аша алады) — мобильді қосымшадағы Android Keystore-дың баламасы. DPAPI жоқ жүйеде
(Linux/macOS) токен файлда сақталады, бірақ файлға тек иесі қол жеткізе алатындай рұқсат қойылады.
Құпиясөз ешқашан сақталмайды.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_SERVER = os.environ.get("DALACARBON_API", "http://127.0.0.1:5000").rstrip("/")


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    return Path(base) / "DalaCarbon"


# ───────────────────────── Windows DPAPI (ctypes, қосымша кітапхана жоқ) ─────────────────────────

def _dpapi(data: bytes, protect: bool) -> bytes | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    ok = fn(ctypes.byref(blob_in), None, None, None, None, flags, ctypes.byref(blob_out))
    if not ok:
        return None
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def protect(token: str) -> str:
    raw = token.encode()
    sealed = _dpapi(raw, protect=True)
    if sealed is None:
        return "plain:" + base64.b64encode(raw).decode()
    return "dpapi:" + base64.b64encode(sealed).decode()


def unprotect(value: str) -> str | None:
    try:
        kind, payload = value.split(":", 1)
        data = base64.b64decode(payload)
    except (ValueError, TypeError):
        return None
    if kind == "plain":
        return data.decode(errors="ignore") or None
    if kind == "dpapi":
        opened = _dpapi(data, protect=False)
        return opened.decode(errors="ignore") if opened else None
    return None


# ───────────────────────── Күй ─────────────────────────

@dataclass
class Prefs:
    motion: bool = True      # анимациялар (сандар, графиктер, ауысулар)
    compact: bool = False    # жинақы мәзір (тек иконкалар)
    intro_seen: bool = False
    remember: bool = True


@dataclass
class Session:
    server: str = DEFAULT_SERVER
    token: str | None = None
    login_prefill: str = ""
    prefs: Prefs = field(default_factory=Prefs)
    path: Path = field(default_factory=lambda: config_dir() / "session.json", repr=False)
    current_user: dict | None = field(default=None, repr=False)

    @classmethod
    def load(cls, path: Path | None = None) -> "Session":
        s = cls(path=path or config_dir() / "session.json")
        try:
            data = json.loads(s.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        s.server = str(data.get("server") or DEFAULT_SERVER).rstrip("/")
        s.login_prefill = str(data.get("login_prefill") or "")
        sealed = data.get("token")
        s.token = unprotect(sealed) if isinstance(sealed, str) else None
        prefs = data.get("prefs") or {}
        s.prefs = Prefs(**{k: bool(prefs[k]) for k in asdict(Prefs()) if k in prefs})
        return s

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keep_token = self.token and self.prefs.remember
        data = {
            "server": self.server,
            "login_prefill": self.login_prefill,
            "token": protect(self.token) if keep_token else None,
            "prefs": asdict(self.prefs),
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    def sign_in(self, token: str, remember: bool = True, user: dict | None = None) -> None:
        self.token = token
        self.current_user = user
        self.prefs.remember = remember
        self.save()

    def sign_out(self) -> None:
        self.token = None
        self.current_user = None
        self.save()
