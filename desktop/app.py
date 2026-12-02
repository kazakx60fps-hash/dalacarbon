"""Қосымшаның басқарушысы: қай экран көрінеді (кіру → басқару тақтасы → төлем беті).

  • Сақталған токен болса — бірден басқару тақтасы (сервер 401 қайтарса — кіру беті).
  • Сервер 402 қайтарса (тегін кезең аяқталды) — жабылмайтын төлем терезесі, тек төлеу немесе шығу.
  • Google арқылы кіру — google_login.GoogleLogin (браузер + loopback).
"""

from __future__ import annotations

import sys

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

from . import APP_NAME, __version__, theme
from .api import Api, ApiError, run_async
from .google_login import GoogleLogin
from .screens.auth import AuthWindow
from .screens.checkout import CheckoutOverlay
from .screens.dashboard import DashboardWindow
from .state import Session
from .theme import DASH, font
from .widgets.backgrounds import DashBackground
from .widgets.base import Spinner, styled_label
from .widgets.icons import draw_logo

MIN_W, MIN_H = 1080, 700


def app_icon() -> QIcon:
    ic = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        px = QPixmap(size, size)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#fff6ef"))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
        m = size * 0.16
        draw_logo(p, QRectF(m, m, size - 2 * m, size - 2 * m))
        p.end()
        ic.addPixmap(px)
    return ic


class LoadingScreen(QWidget):
    """Деректер жүктелгенше: фон + айналатын белгі."""

    def __init__(self, text: str = "Деректер жүктелуде…"):
        super().__init__()
        self.bg = DashBackground(self)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin = Spinner(34, DASH.cream)
        lay.addWidget(spin, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(styled_label(text, 15, 600, DASH.cream), 0, Qt.AlignmentFlag.AlignHCenter)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.bg.setGeometry(self.rect())


class PaywallScreen(QWidget):
    """Тегін кезең аяқталды: артында фон, алдында жабылмайтын төлем терезесі (бұрынғы paywall.html)."""

    def __init__(self, session: Session, api: Api, user: dict):
        super().__init__()
        self.setStyleSheet(theme.dash_qss())
        self.bg = DashBackground(self)
        self.bg.set_motion(session.prefs.motion)
        self.checkout = CheckoutOverlay(self, api, session, locked=True, payer=user.get("display_name", ""),
                                        email=user.get("email", ""))

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.checkout.open()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.bg.setGeometry(self.rect())
        if self.checkout.isVisible():
            self.checkout.place()


class MainWindow(QMainWindow):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.google: GoogleLogin | None = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(MIN_W, MIN_H)
        self.resize(1440, 900)
        if self.session.token:
            self.load_dashboard()
        else:
            self.show_auth(intro=True)

    # ── экрандар ──

    def _set(self, widget: QWidget) -> None:
        old = self.centralWidget()
        self.setCentralWidget(widget)
        if old is not None:
            old.deleteLater()

    def api(self) -> Api:
        return Api(self.session.server, self.session.token)

    def show_auth(self, intro: bool = False, notice: tuple[str, str, str] | None = None) -> None:
        auth = AuthWindow(self.session, intro=intro)
        auth.authenticated.connect(self._on_authenticated)
        auth.google_requested.connect(lambda: self._start_google(auth))
        self._set(auth)
        if notice:
            auth.show_login_notice(*notice)

    def load_dashboard(self) -> None:
        self._set(LoadingScreen())
        api = self.api()
        run_async(api.dashboard, lambda data: self._show_dashboard(api, data), self._on_load_error)

    def _show_dashboard(self, api: Api, data: dict) -> None:
        dash = DashboardWindow(self.session, api, data)
        dash.logged_out.connect(self.logout)
        dash.session_expired.connect(self._expired)
        dash.paywall.connect(lambda _s: self._show_paywall())
        self._set(dash)

    def _on_load_error(self, err: ApiError) -> None:
        if err.is_auth:
            self._expired()
        elif err.is_paywall:
            self._show_paywall()
        else:
            self.show_auth(notice=("err", "Деректер жүктелмеді", err.message))

    def _show_paywall(self) -> None:
        api = self.api()

        def show(me: dict) -> None:
            screen = PaywallScreen(self.session, api, me.get("user", {}))
            screen.checkout.finished.connect(self.load_dashboard)
            screen.checkout.logout_requested.connect(self.logout)
            self._set(screen)
            self.setWindowTitle("Жазылым — DalaCarbon AI")

        run_async(api.me, show, self._on_load_error)

    def _expired(self) -> None:
        self.session.sign_out()
        self.show_auth(notice=("info", "Қайта кіріңіз", "Кіру мерзімі өтті немесе құпиясөз өзгерді."))

    # ── кіру / шығу ──

    def _on_authenticated(self, result: dict, remember: bool) -> None:
        token = result.get("token")
        if not token:
            return
        user = result.get("user") or {}
        self.session.login_prefill = user.get("username", self.session.login_prefill)
        self.session.sign_in(token, remember, user)
        self.load_dashboard()

    def logout(self) -> None:
        api = self.api()
        run_async(api.logout)
        self.session.sign_out()
        self.show_auth(notice=("ok", "Шықтыңыз", "Аккаунттан сәтті шықтыңыз."))

    def _start_google(self, auth: AuthWindow) -> None:
        if self.google is not None:
            self.google.cancel()
        flow = GoogleLogin(self.session.server, self)
        self.google = flow
        auth.pages["login"].alert.show_message("info", "Google арқылы кіру",
                                               "Браузерде Google аккаунтын таңдаңыз, сосын осында оралыңыз.")

        def exchange(code: str, verifier: str) -> None:
            api = Api(self.session.server)

            def done(res: dict) -> None:
                if res.get("token"):
                    self._on_authenticated(res, True)
                else:
                    auth.google_pending(res)

            run_async(lambda: api.google_exchange(code, verifier), done,
                      lambda e: auth.show_login_notice("err", "Google арқылы кіру", e.message))

        flow.code_received.connect(exchange)
        flow.failed.connect(lambda msg: auth.show_login_notice("err", "Google арқылы кіру", msg))
        flow.start()


def _preload_webengine() -> None:
    """Leaflet картасы (QtWebEngine) QApplication құрылмай тұрып импортталуы тиіс — Qt талабы."""
    try:
        import PyQt6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pass  # WebEngine жоқ — NDVI картасы таза Python нұсқасында ашылады


def main(argv: list[str] | None = None) -> int:
    _preload_webengine()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("DalaCarbon")
    app.setFont(font(14))
    app.setWindowIcon(app_icon())
    session = Session.load()
    win = MainWindow(session)
    win.show()
    return app.exec()

