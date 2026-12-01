"""DalaCarbon AI — Flask сервері: JSON API (/api/v1) PyQt және мобильді қосымша үшін.

Сайт беттері жоқ: интерфейс — desktop/ (PyQt6) және mobile/ (Flutter). Браузерде тек хаттағы
құпиясөзді қалпына келтіру беті (/reset/<token>) және Google кіру беттері ашылады.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Windows: psycopg-ке PostgreSQL-дің libpq.dll кітапханасын табуға көмектесеміз.
_pg_bin = os.environ.get("PG_BIN")
if os.name == "nt" and _pg_bin and os.path.isdir(_pg_bin):
    os.environ["PATH"] = _pg_bin + os.pathsep + os.environ.get("PATH", "")

from flask import Flask  # noqa: E402

from . import db  # noqa: E402
from datetime import timedelta  # noqa: E402

from .auth import bp as auth_bp  # noqa: E402
from .google_auth import init_google  # noqa: E402
from .api import bp as api_bp  # noqa: E402
from .security import add_security_headers, csrf_token  # noqa: E402

def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),  # «Мені есте сақта»
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID", ""),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        GOOGLE_REDIRECT_URI=os.environ.get("GOOGLE_REDIRECT_URI", ""),
        # NDVI картасы: бос болса — NASA MODIS (кілтсіз), толса — Copernicus Sentinel-2 (10 м)
        SENTINEL_HUB_INSTANCE_ID=os.environ.get("SENTINEL_HUB_INSTANCE_ID", "").strip(),
        SENTINEL_HUB_LAYER=os.environ.get("SENTINEL_HUB_LAYER", "NDVI").strip() or "NDVI",
        # Құпиясөзді қалпына келтіру хаттары (SMTP). MAIL_SERVER бос болса — сілтеме терминалға шығады.
        MAIL_SERVER=os.environ.get("MAIL_SERVER", "").strip(),
        MAIL_PORT=os.environ.get("MAIL_PORT", "587").strip() or "587",
        MAIL_USERNAME=os.environ.get("MAIL_USERNAME", "").strip(),
        MAIL_PASSWORD=os.environ.get("MAIL_PASSWORD", ""),
        MAIL_FROM=os.environ.get("MAIL_FROM", "").strip(),
        # Хаттағы сілтеменің адресі. Бос болса — сұраныс келген хост (әзірлеуге ыңғайлы).
        # Нақты серверде міндетті түрде толтырыңыз: Host тақырыбын бұрмалау шабуылынан қорғайды.
        APP_BASE_URL=os.environ.get("APP_BASE_URL", "").strip().rstrip("/"),
        PASSWORD_RESET_TTL_MIN=30,
        # ИИ көмекші: Google Gemini API (aistudio.google.com → Get API key). Бос болса — көмекші өшірулі.
        GEMINI_API_KEY=os.environ.get("GEMINI_API_KEY", "").strip(),
        GEMINI_MODEL=os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash",
        GEMINI_FALLBACK_MODEL=os.environ.get("GEMINI_FALLBACK_MODEL", "").strip() or "gemini-3.5-flash-lite",
        ASSISTANT_RATE=(20, 600),  # бір пайдаланушыға 10 минутта 20 сұрақ
        # Құпиясөзді таңдап көруден (brute force) және спамнан қорғаныс: (саны, секунд)
        LOGIN_USER_RATE=(10, 900),   # бір логинге 15 минутта 10 қате кіру
        LOGIN_IP_RATE=(50, 900),     # бір IP-ден 15 минутта 50 қате кіру
        REGISTER_RATE=(5, 3600),     # бір IP-ден сағатына 5 жаңа аккаунт
        FORGOT_RATE=(10, 3600),      # бір IP-ден сағатына 10 қалпына келтіру сұрауы
    )
    if test_config:
        app.config.update(test_config)
    # Нақты сервер (APP_BASE_URL https://...) — cookie тек HTTPS арқылы жүреді.
    if app.config["APP_BASE_URL"].startswith("https://"):
        app.config["SESSION_COOKIE_SECURE"] = True
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY орнатылмаған (.env файлын тексеріңіз)")

    db.init_app(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)  # мобильді қосымша: /api/v1
    init_google(app)
    app.after_request(add_security_headers)

    @app.url_defaults
    def _static_version(endpoint, values):
        """CSS/JS өзгерсе, браузер ескі нұсқаны кэштен алмауы үшін ?v=<өзгерген уақыты>."""
        if endpoint == "static" and "filename" in values:
            try:
                values["v"] = int(os.stat(os.path.join(app.static_folder, values["filename"])).st_mtime)
            except OSError:
                pass

    app.jinja_env.globals.update(csrf_token=csrf_token)
    _register_error_pages(app)

    @app.get("/favicon.ico")
    def favicon():
        from flask import redirect, url_for

        return redirect(url_for("static", filename="img/mark-color.svg"), code=301)

    return app


_ERRORS = {
    405: ("Әдіс қолданылмайды", "Бұл мекенжай мұндай сұранысты қабылдамайды."),
    400: ("Сұраныс қабылданбады", "Форманың мерзімі өтті немесе деректер бүлінген. Бетті жаңартып, қайта көріңіз."),
    404: ("Бет табылмады", "Мұндай мекенжай жоқ. Сілтемені тексеріңіз."),
    500: ("Сервер қатесі", "Бірдеңе дұрыс болмады. Біраз уақыттан соң қайта көріңіз."),
}


def _register_error_pages(app: Flask) -> None:
    from flask import jsonify, render_template, request

    def make_handler(code: int):
        title, message = _ERRORS[code]

        def handler(_error):
            if request.path.startswith("/api/"):  # мобильді қосымшаға — HTML емес, JSON
                return jsonify(ok=False, error=message), code
            return render_template("error.html", title=title, message=message), code

        return handler

    for code in _ERRORS:
        app.register_error_handler(code, make_handler(code))
