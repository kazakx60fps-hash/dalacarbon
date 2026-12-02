"""Басқару тақтасының терезесі: бүйірлік мәзір + бөлімдер + қалқымалы беттер + ИИ көмекші батырмасы.

Бұрынғы dashboard.html-дің «қаңқасы» (.d3-side, .d3-main, .ai-fab) және dash3.js-тегі навигация.
"""

from __future__ import annotations

from pathlib import Path

import requests
from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QShortcut
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import theme
from ..api import Api, ApiError, run_async
from ..state import Session
from ..theme import DASH, font
from ..widgets.backgrounds import DashBackground
from ..widgets.base import Avatar, CountBadge, FadeStack, IconButton, label, shadow, styled_label
from ..widgets.icons import draw_logo, icon, icon_pixmap
from ..widgets.toast import ToastHost
from .dialogs import DrawerOverlay, NotificationsPop, PaletteOverlay, ParcelOverlay
from .views_admin import AdminView
from .views_main import AnalyticsView, OverviewView, ParcelsView, ScheduleView
from .views_work import ActivityView, InboxView, NdviView, SettingsView

NAV = [
    ("Негізгі", [("overview", "home", "Шолу"), ("analytics", "pie", "Талдау"),
                 ("parcels", "layers", "Алқаптар"), ("schedule", "calendar", "Кесте")]),
    ("Жұмыс", [("ndvi", "map", "NDVI картасы"), ("inbox", "inbox", "Хабарлар"), ("activity", "zap", "Белсенділік")]),
    ("Жүйе", [("settings", "settings", "Профиль")]),
]
ADMIN_LINK = ("admin", "shield", "Әкімшілік")
SIDE_W, SIDE_COMPACT_W = 268, 84


# ───────────────────────── Бүйірлік мәзір ─────────────────────────

class NavLink(QPushButton):
    def __init__(self, key: str, ic: str, text: str):
        super().__init__()
        self.key, self.ic, self.text_value = key, ic, text
        self.active = False
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(42)
        self.setToolTip(text)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(12)
        self.icon_lbl = QLabel()
        lay.addWidget(self.icon_lbl)
        self.text_lbl = QLabel(text)
        self.text_lbl.setFont(font(14.5, 500))
        lay.addWidget(self.text_lbl, 1)
        self.badge = CountBadge(0, "hot" if key == "inbox" else "soft")
        self.badge.hide()
        lay.addWidget(self.badge)
        self.setStyleSheet("QPushButton { background: transparent; border: 0; border-radius: 14px; }"
                           " QPushButton:hover { background: rgba(255, 255, 255, 30); }")
        self.set_active(False)

    def set_active(self, on: bool) -> None:
        self.active = on
        color = DASH.ink if on else DASH.cream
        self.icon_lbl.setPixmap(icon_pixmap(self.ic, color, 18))
        self.text_lbl.setStyleSheet(f"color: {color}; background: transparent;")
        self.text_lbl.setFont(font(14.5, 650 if on else 500))

    def set_compact(self, on: bool) -> None:
        self.text_lbl.setVisible(not on)
        self.layout().setContentsMargins(16 if on else 12, 0, 10, 0)


class Sidebar(QWidget):
    navigate = pyqtSignal(str)

    def __init__(self, win: "DashboardWindow"):
        super().__init__(win)
        self.win = win
        self.links: dict[str, NavLink] = {}
        self._pill = QRectF()
        self.compact = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 16, 14, 16)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.logo = _LogoTile()
        head.addWidget(self.logo)
        self.brand = QWidget()
        bl = QVBoxLayout(self.brand)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(styled_label("DalaCarbon AI", 15, 700, DASH.cream))
        bl.addWidget(styled_label("MRV платформасы", 11.5, 500, "rgba(255,246,239,0.7)"))
        head.addWidget(self.brand, 1)
        self.collapse = IconButton("chev-left", "Мәзірді жию", "icon", 15, self.win.toggle_compact)
        self.collapse.setFixedSize(26, 26)
        self.collapse.setStyleSheet("min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;"
                                    " border-radius: 13px;")
        head.addWidget(self.collapse)
        lay.addLayout(head)
        lay.addSpacing(10)
        self.search = QPushButton()
        self.search.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.search.setFixedHeight(40)
        self.search.setToolTip("Іздеу (Ctrl+K)")
        self.search.setStyleSheet("QPushButton { background: rgba(255, 246, 239, 34); border: 1px solid"
                                  " rgba(255, 246, 239, 50); border-radius: 14px; }"
                                  " QPushButton:hover { background: rgba(255, 246, 239, 52); }")
        sl = QHBoxLayout(self.search)
        sl.setContentsMargins(10, 0, 8, 0)
        sl.setSpacing(10)
        orb = _Orb()
        sl.addWidget(orb)
        self.search_text = styled_label("Іздеу немесе өту…", 13, 500, "rgba(255,246,239,0.85)")
        sl.addWidget(self.search_text, 1)
        self.kbd = QLabel("Ctrl K")
        self.kbd.setStyleSheet(f"background: rgba(42, 26, 20, 70); color: {DASH.cream}; border-radius: 6px;"
                               " padding: 2px 6px; font-size: 10.5px; font-weight: 700;")
        sl.addWidget(self.kbd)
        self.search.clicked.connect(self.win.open_palette)
        lay.addWidget(self.search)
        lay.addSpacing(10)
        self.group_labels: list[QLabel] = []
        for group_name, items in NAV:
            g = label(group_name.upper(), "group")
            g.setContentsMargins(10, 8, 0, 4)
            self.group_labels.append(g)
            lay.addWidget(g)
            links = [*items, ADMIN_LINK] if group_name == "Жүйе" else items
            for key, ic, text in links:
                link = NavLink(key, ic, text)
                link.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
                self.links[key] = link
                lay.addWidget(link)
        lay.addStretch(1)
        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(255, 246, 239, 40);")
        lay.addWidget(line)
        self.notif = NavLink("notif", "bell", "Хабарламалар")
        self.notif.badge.deleteLater()
        self.notif.badge = CountBadge(0, "red")
        self.notif.layout().addWidget(self.notif.badge)
        self.notif.clicked.connect(self.win.open_notifications)
        lay.addWidget(self.notif)
        user_row = QHBoxLayout()
        user_row.setContentsMargins(4, 6, 0, 0)
        user_row.setSpacing(10)
        self.avatar = Avatar("?", 38, online=True, tone="cream")
        user_row.addWidget(self.avatar)
        self.user_box = QWidget()
        ub = QVBoxLayout(self.user_box)
        ub.setContentsMargins(0, 0, 0, 0)
        ub.setSpacing(0)
        self.user_name = styled_label("", 13, 700, DASH.cream)
        self.user_role = styled_label("", 11.5, 600, "rgba(255,246,239,0.85)")
        ub.addWidget(self.user_name)
        ub.addWidget(self.user_role)
        user_row.addWidget(self.user_box, 1)
        self.logout_btn = IconButton("logout", "Шығу", "icon-ghost", 17, self.win.logout, color=DASH.cream)
        user_row.addWidget(self.logout_btn)
        lay.addLayout(user_row)
        self._anim = QPropertyAnimation(self, b"geometry")
        shadow(self, blur=50, dy=20, color=theme.rgba(80, 30, 15, 0.35))

    def set_user(self, data: dict) -> None:
        u = data["user"]
        self.avatar.set_text(data["initials"])
        self.user_name.setText(u["display_name"])
        self.user_role.setText(u.get("role", "user").capitalize())
        self.links["admin"].setVisible(self.win.is_admin)

    def set_counts(self, parcels: int, unread: int, notifs: int) -> None:
        self.links["parcels"].badge.set_value(parcels)
        self.links["inbox"].badge.set_value(unread)
        self.notif.badge.set_value(notifs)

    def set_active(self, key: str) -> None:
        for k, link in self.links.items():
            link.set_active(k == key)
        link = self.links.get(key)
        if link is not None:
            target = QRectF(link.geometry())
            if self._pill.isNull() or not self.win.motion:
                self._pill = target
                self.update()
            else:
                self._slide(target)

    def _slide(self, target: QRectF) -> None:
        from PyQt6.QtCore import QVariantAnimation

        anim = QVariantAnimation(self)
        anim.setDuration(420)
        anim.setEasingCurve(QEasingCurve.Type.OutBack)
        anim.setStartValue(self._pill)
        anim.setEndValue(target)
        anim.valueChanged.connect(self._set_pill)
        self._pill_anim = anim
        anim.start()

    def _set_pill(self, r) -> None:
        self._pill = r
        self.update()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: self.set_active(self.win.current))

    def set_compact(self, on: bool) -> None:
        self.compact = on
        for w in (self.brand, self.search_text, self.kbd, self.user_box, self.logout_btn, *self.group_labels):
            w.setVisible(not on)
        for link in [*self.links.values(), self.notif]:
            link.set_compact(on)
        self.collapse.setIcon(icon("chev-right" if on else "chev-left", DASH.ink, 15))
        self.collapse.setToolTip("Мәзірді ашу" if on else "Мәзірді жию")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, theme.rgba(180, 72, 47, 0.86))
        g.setColorAt(1, theme.rgba(143, 53, 35, 0.90))
        path = QPainterPath()
        path.addRoundedRect(r, 26, 26)
        p.fillPath(path, g)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.28), 1))
        p.drawPath(path)
        if not self._pill.isNull():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#fff6ef"))
            p.drawRoundedRect(self._pill, 14, 14)


class _LogoTile(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 40)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#fff6ef"))
        p.drawRoundedRect(QRectF(self.rect()), 12, 12)
        draw_logo(p, QRectF(7, 7, 26, 26))


class _Orb(QWidget):
    """Іздеу батырмасындағы түрлі-түсті шар (бұрынғы .d3-search__orb)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 18)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, 18, 18)
        g.setColorAt(0, QColor("#f7b4ff"))
        g.setColorAt(0.5, QColor("#a06bff"))
        g.setColorAt(1, QColor("#ff8a5c"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QRectF(1, 1, 16, 16))


class AiFab(QPushButton):
    """Оң жақ төменгі бұрыштағы «ИИ көмекші» батырмасы."""

    def __init__(self, parent: QWidget):
        super().__init__("  ИИ көмекші", parent)
        self.setIcon(icon("sparkle", "#ffffff", 20))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(48)
        self.setStyleSheet(
            "QPushButton { color: #ffffff; font-size: 14px; font-weight: 700; padding: 0 20px; border-radius: 24px;"
            f" border: 1px solid rgba(255,255,255,90); background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            f" stop:0 {DASH.clay_2}, stop:1 {DASH.clay_deep}); }}"
            f" QPushButton:hover {{ background: {DASH.clay}; }}")
        shadow(self, blur=30, dy=12, color=theme.rgba(169, 58, 40, 0.5))


# ───────────────────────── Терезе ─────────────────────────

class DashboardWindow(QWidget):
    logged_out = pyqtSignal()
    paywall = pyqtSignal(dict)       # 402: тегін кезең аяқталды
    session_expired = pyqtSignal()   # 401: токен жарамсыз

    def __init__(self, session: Session, api: Api, data: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.session, self.api, self.data = session, api, data
        self.notifs = list(data.get("notifs", []))
        self.current = "overview"
        self.setStyleSheet(theme.dash_qss())
        self.bg = DashBackground(self)
        self.bg.set_motion(self.motion)
        self.toasts = ToastHost(self)
        self.sidebar = Sidebar(self)
        self.sidebar.navigate.connect(self.go)
        self.stack = FadeStack(self)
        self.stack.animated = self.motion
        self.views = {
            "overview": OverviewView(self), "analytics": AnalyticsView(self), "parcels": ParcelsView(self),
            "schedule": ScheduleView(self), "ndvi": NdviView(self), "inbox": InboxView(self),
            "activity": ActivityView(self), "settings": SettingsView(self),
        }
        for v in self.views.values():
            self.stack.addWidget(v)
        self.parcel_overlay = ParcelOverlay(self)
        self.palette = PaletteOverlay(self)
        self.drawer = DrawerOverlay(self)
        self.notif_pop = NotificationsPop(self)
        self.assistant = None
        self.checkout = None
        self.fab = AiFab(self)
        self.fab.clicked.connect(self.open_assistant)
        self.fab.setVisible(bool(data.get("assistant")))
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        self.apply_data(data)
        self.sidebar.set_compact(self.session.prefs.compact)
        self.go("overview")

    # ── қасиеттер ──

    @property
    def motion(self) -> bool:
        return self.session.prefs.motion

    @property
    def user(self) -> dict:
        return self.data["user"]

    @property
    def is_admin(self) -> bool:
        return self.user.get("role") == "admin"

    # ── орналасу ──

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        w, h = self.width(), self.height()
        self.bg.setGeometry(0, 0, w, h)
        side_w = SIDE_COMPACT_W if self.session.prefs.compact else SIDE_W
        self.sidebar.setGeometry(18, 18, side_w, h - 36)
        left = side_w + 30
        self.stack.setGeometry(left, 18, w - left - 18, h - 36)
        self.fab.adjustSize()
        self.fab.move(w - self.fab.width() - 30, h - self.fab.height() - 26)
        for ov in (self.parcel_overlay, self.palette, self.drawer, self.notif_pop):
            if ov.isVisible():
                ov.place()
        if self.assistant is not None and self.assistant.isVisible():
            self.assistant.place()
        if self.checkout is not None and self.checkout.isVisible():
            self.checkout.place()
        self.fab.raise_()

    def paintEvent(self, _e) -> None:
        """Мазмұн аймағының үлкен шыны «парағы» (скриншоттағы ақшыл жақтау)."""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.stack.geometry()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 30, 30)
        p.fillPath(path, theme.rgba(255, 246, 239, 0.30))
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.55), 1))
        p.drawPath(path)

    # ── деректер ──

    def apply_data(self, data: dict) -> None:
        self.data = data
        self.session.current_user = data["user"]
        if self.is_admin and "admin" not in self.views:
            self.views["admin"] = AdminView(self)
            self.stack.addWidget(self.views["admin"])
        elif not self.is_admin and "admin" in self.views:
            if self.current == "admin":
                self.go("overview")
            view = self.views.pop("admin")
            self.stack.removeWidget(view)
            view.deleteLater()
        self.notifs = list(data.get("notifs", self.notifs))
        self.sidebar.set_user(data)
        self.messages_changed()
        for v in self.views.values():
            v.refresh(data)
        self._palette_items()
        self.fab.setVisible(bool(data.get("assistant")))

    def reload(self, go_to: str | None = None) -> None:
        def done(data: dict) -> None:
            inbox_state = {m["id"]: m.get("unread") for m in self.data.get("inbox", [])}
            for m in data.get("inbox", []):  # оқылған хаттар оқылған күйінде қалады
                if m["id"] in inbox_state:
                    m["unread"] = inbox_state[m["id"]]
            data["notifs"] = self.notifs
            self.apply_data(data)
            if go_to:
                self.go(go_to)

        run_async(self.api.dashboard, done, self.handle_api_error)

    def handle_api_error(self, err: ApiError) -> bool:
        """401/402 — контроллерге (кіру беті / төлем беті). True — өңделді."""
        if err.is_auth:
            self.session_expired.emit()
            return True
        if err.is_paywall:
            self.paywall.emit(err.payload.get("subscription") or {})
            return True
        self.toast(err.message, "err")
        return True

    def messages_changed(self) -> None:
        unread = sum(1 for m in self.data.get("inbox", []) if m.get("unread"))
        self.sidebar.set_counts(len(self.data["data"]["parcels"]), unread, len(self.notifs))

    def clear_notifications(self) -> None:
        self.notifs = []
        self.messages_changed()
        self.toast("Хабарламалар оқылды")

    # ── навигация ──

    def go(self, key: str) -> None:
        if key == "admin" and not self.is_admin:
            self.toast("Бұл әрекетке рұқсатыңыз жоқ.", "err")
            return
        view = self.views.get(key)
        if view is None:
            return
        self.current = key
        self.stack.show_widget(view)
        self.sidebar.set_active(key)
        self.window().setWindowTitle(f"{view.title} — DalaCarbon AI")
        view.on_enter()

    def toggle_compact(self) -> None:
        self.set_pref("compact", not self.session.prefs.compact)

    def set_pref(self, key: str, value: bool) -> None:
        setattr(self.session.prefs, key, value)
        self.session.save()
        if key == "motion":
            self.bg.set_motion(value)
            self.stack.animated = value
            self.toast("Анимациялар қосылды" if value else "Анимациялар өшірілді")
        if key == "compact":
            self.sidebar.set_compact(value)
            self.resizeEvent(None)
            self.update()

    # ── әрекеттер ──

    def toast(self, text: str, kind: str = "ok") -> None:
        self.toasts.show(text, kind)

    def open_parcel_dialog(self) -> None:
        self.parcel_overlay.open()

    def open_palette(self) -> None:
        self.palette.open()

    def open_parcel(self, parcel_id: int) -> None:
        self.go("parcels")
        self.views["parcels"].scroll_to_parcel(parcel_id)

    def open_drawer(self) -> None:
        self.drawer.open()

    def open_notifications(self) -> None:
        g = self.sidebar.notif.geometry()
        self.notif_pop.anchor = QRect(self.sidebar.mapTo(self, g.topLeft()), g.size())
        self.notif_pop.open()

    def open_checkout(self) -> None:
        from .checkout import CheckoutOverlay

        if self.checkout is None:
            self.checkout = CheckoutOverlay(self, self.api, self.session, locked=False,
                                            payer=self.user["display_name"], email=self.user["email"])
            self.checkout.paid.connect(lambda _r: self.reload())
        self.checkout.open()

    def open_assistant(self) -> None:
        from .assistant import AssistantPanel

        if self.assistant is None:
            self.assistant = AssistantPanel(self)
        self.assistant.toggle()

    def ask_assistant(self) -> None:
        if self.data.get("assistant"):
            self.open_assistant()

    def refresh_satellite(self) -> None:
        ndvi = self.views["ndvi"]
        assert isinstance(ndvi, NdviView)
        ndvi.refresh_tiles()
        self.toast("Спутник суреті жаңартылды")

    def delete_parcel(self, parcel: dict) -> None:
        def done(_res) -> None:
            self.toast(f"«{parcel['name']}» алқабы өшірілді")
            self.reload()

        run_async(lambda: self.api.delete_parcel(parcel["id"]), done, self.handle_api_error)

    def download_report(self) -> None:
        default = str(Path.home() / "Downloads" / "dalacarbon-report.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Есепті сақтау", default, "CSV (*.csv)")
        if not path:
            return

        def done(result: tuple[str, bytes]) -> None:
            Path(path).write_bytes(result[1])
            self.toast(f"Есеп сақталды: {Path(path).name}")

        run_async(self.api.report_csv, done, self.handle_api_error)

    def load_border(self, slippy) -> None:
        url = f"{self.api.base_url}/static/data/kazakhstan.geojson"

        def fetch() -> dict:
            try:
                resp = requests.get(url, timeout=20)
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError) as exc:  # шекарасыз да карта жұмыс істейді
                raise ApiError(0, "Қазақстан шекарасы жүктелмеді") from exc

        run_async(fetch, slippy.set_border_geojson, lambda _e: None)

    def logout(self) -> None:
        self.logged_out.emit()

    def _palette_items(self) -> None:
        pages = [(k, ic, t) for _g, items in NAV for k, ic, t in items]
        if self.is_admin:
            pages.append(ADMIN_LINK)
        items = [(ic, t, "Бет", (lambda k=k: self.go(k))) for k, ic, t in pages]
        items.extend(
            ("layers", p["name"], "Менің алқаптарым", lambda pid=p["id"]: self.open_parcel(pid))
            for p in self.data["data"]["parcels"]
        )
        items += [
            ("plus", "Алқап қосу", "Әрекет", self.open_parcel_dialog),
            ("download", "Есепті жүктеу (CSV)", "Әрекет", self.download_report),
            ("refresh", "Спутник суретін жаңарту", "Әрекет", self.refresh_satellite),
            ("clock", "Белсенділік журналы", "Әрекет", self.open_drawer),
            ("card", "Төлем және жазылым", "Әрекет", self.open_checkout),
            ("sparkle", "ИИ көмекшіден сұрау", "Әрекет", self.ask_assistant),
        ]
        self.palette.set_items(items)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and self.assistant is not None and self.assistant.isVisible():
            self.assistant.hide()
        else:
            super().keyPressEvent(e)
