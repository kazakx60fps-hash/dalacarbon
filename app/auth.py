"""Кіру қауіпсіздігі (сайт беттері жоқ — кіру/тіркелу PyQt қосымшасы мен мобильді қосымшада, /api/v1 арқылы).

Осы модульде қалғандары:
  • құпиясөзді таңдап көруге, тіркелу мен қалпына келтіру спамына шектеу (API ортақ қолданады);
  • құпиясөзді қалпына келтіру хаты және хаттағы сілтеме ашатын жалғыз веб-бет /reset/<token>
    (хат браузерде ашылады — телефонда да, компьютерде де).
"""

from __future__ import annotations

import hashlib
import ipaddress
import secrets
from urllib.parse import urlsplit

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from .db import (
    complete_password_reset,
    create_password_reset,
    find_password_reset,
    find_user_by_email,
    get_db,
    reset_recently_requested,
)
from .mailer import send_mail
from .security import check_csrf, client_ip, get_limiter, hash_password
from .validators import validate_new_password

bp = Blueprint("auth", __name__)


@bp.get("/")
def index():
    """Сервердің өзінде сайт беттері жоқ: қосымшалар осы API-мен жұмыс істейді."""
    return jsonify(
        ok=True, name="DalaCarbon AI API", api="/api/v1",
        apps={"desktop": "python -m desktop", "mobile": "mobile/ (Flutter)"},
    )


# ---------- Жиілікті шектеу (компьютер мен мобильді қосымшаға ортақ) ----------
# Қате кіру екі кілтпен саналады: логин бойынша (бір аккаунтты таңдап көру) және IP бойынша
# (көп аккаунтты қатар таңдап көру). Сәтті кіргенде сол логиннің есебі нөлденеді.

def _login_keys(login: str) -> list[tuple[str, str]]:
    return [("login_user", login.strip().lower()), ("login_ip", client_ip())]


def login_wait(login: str) -> int:
    """Кіру уақытша жабық болса — қанша секунд күту керек (0 — кіруге болады)."""
    return max(get_limiter(name).retry_after(key) for name, key in _login_keys(login))


def login_failed(login: str) -> None:
    for name, key in _login_keys(login):
        get_limiter(name).record(key)


def login_succeeded(login: str) -> None:
    get_limiter("login_user").reset(login.strip().lower())


def register_wait() -> int:
    return get_limiter("register").retry_after(client_ip())


def register_done() -> None:
    get_limiter("register").record(client_ip())


def forgot_wait() -> int:
    """Қалпына келтіру сұрауын санайды. Шектен асса — күту секунды (email бар-жоғына тәуелсіз)."""
    limiter = get_limiter("forgot")
    return 0 if limiter.allow(client_ip()) else limiter.retry_after(client_ip())


# ---------- Құпиясөзді қалпына келтіру ----------
# 1) Қосымша POST /api/v1/auth/forgot жібереді. Жауап әрқашан бірдей (email тіркелген бе — білінбейді).
# 2) Хатта бір реттік сілтеме: /reset/<token>. Базада тек токеннің SHA-256 хеші, мерзімі — 30 минут.
# 3) Жаңа құпиясөз сақталғанда: барлық сілтемелер жарамсыз, барлық сессия мен API токені жабылады,
#    email расталған деп белгіленеді (хат иесі email-ге қол жеткізе алатынын дәлелдеді).

RESET_THROTTLE_SECONDS = 60
SUCCESS_RESET = "Құпиясөз жаңартылды. DalaCarbon AI қосымшасына оралып, жаңа құпиясөзбен кіріңіз."


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_DEV_HOSTS = {"localhost", "10.0.2.2"}  # 10.0.2.2 — Android эмуляторынан компьютерге


def _is_local_host(host: str) -> bool:
    """Сұраныс компьютердің өзінен немесе жергілікті желіден (Wi-Fi) келді ме."""
    name = (urlsplit("//" + host).hostname or "").lower()
    if name in _DEV_HOSTS or name.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _external_url(endpoint: str, **values) -> str | None:
    """Хаттағы сілтеме. APP_BASE_URL берілсе — сол (Host тақырыбына сенбейміз).
    Берілмесе, тек жергілікті әзірлеуде сұраныстың хостын аламыз: интернеттегі серверде бөтен
    Host жіберіп, сілтемені өз сайтына бұру (password reset poisoning) мүмкін болмасын."""
    base = current_app.config.get("APP_BASE_URL")
    if base:
        return base + url_for(endpoint, **values)
    if _is_local_host(request.host):
        return url_for(endpoint, _external=True, **values)
    current_app.logger.error("APP_BASE_URL орнатылмаған: %s хостына хат сілтемесі жасалмады", request.host)
    return None


def _reset_email(link: str, ttl: int) -> str:
    return (
        "Сәлеметсіз бе!\n\n"
        "DalaCarbon AI аккаунтыңыздың құпиясөзін қалпына келтіру сұралды.\n"
        f"Жаңа құпиясөз орнату үшін сілтемені ашыңыз (ол {ttl} минут жарамды және бір рет қана қолданылады):\n\n"
        f"{link}\n\n"
        "Егер мұны сіз сұрамасаңыз, хатты елемеңіз — құпиясөзіңіз өзгермейді.\n\n"
        "— DalaCarbon AI"
    )


def _no_referrer(response):
    """Сілтемедегі токен басқа сайтқа Referer арқылы кетпесін және кэште қалмасын."""
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


def request_password_reset(email: str) -> None:
    """Email тіркелген болса — бір реттік сілтеме жасап, хат жібереді.
    Шақырушы жауапты әрқашан бірдей қайтаруы тиіс (email бар-жоғы білінбейді)."""
    conn = get_db()
    user = find_user_by_email(conn, email)
    if user and not reset_recently_requested(conn, user["id"], RESET_THROTTLE_SECONDS):
        token = secrets.token_urlsafe(32)
        ttl = current_app.config["PASSWORD_RESET_TTL_MIN"]
        link = _external_url("auth.reset_password", token=token)
        if link is None:
            return
        create_password_reset(conn, user["id"], _token_hash(token), ttl)
        send_mail(user["email"], "DalaCarbon AI — құпиясөзді қалпына келтіру", _reset_email(link, ttl))


def _page(status: int = 200, **ctx):
    return _no_referrer(current_app.make_response((render_template("reset.html", **ctx), status)))


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    conn = get_db()
    record = find_password_reset(conn, _token_hash(token)) if 20 <= len(token) <= 128 else None
    if record is None:
        return _page(410, invalid=True)

    if request.method == "GET":
        return _page(errors={}, username=record["username"])

    check_csrf()
    password, errors = validate_new_password(request.form, record["username"])
    if errors:
        return _page(422, errors=errors, username=record["username"])

    complete_password_reset(conn, record["user_id"], hash_password(password))
    session.clear()
    return _page(done=True, username=record["username"], message=SUCCESS_RESET)
