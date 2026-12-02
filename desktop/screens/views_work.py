"""Басқару тақтасының бөлімдері (2): NDVI картасы, Хабарлар, Белсенділік, Баптаулар."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from .. import theme
from ..formatting import dmy, tenge
from ..theme import DASH, TONES
from ..widgets.base import (
    Avatar,
    Button,
    GlassCard,
    IconTile,
    Segmented,
    Toggle,
    clear_layout,
    label,
    styled_label,
)
from ..widgets.charts import NdviLegend
from ..widgets.icons import icon, icon_pixmap
from ..widgets.leaflet_map import LEAFLET_AVAILABLE, LeafletMap
from ..widgets.map import SlippyMap
from .views_main import View

if TYPE_CHECKING:
    from .dashboard import DashboardWindow


def make_map(ndvi: dict, motion: bool):
    """Бұрынғы сайттағы Leaflet картасы (PyQt6-WebEngine бар болса), әйтпесе таза Python картасы.
    DALACARBON_PYTHON_MAP=1 — Python картасын еріксіз таңдау (тесттер, WebEngine жоқ компьютер)."""
    if LEAFLET_AVAILABLE and not os.environ.get("DALACARBON_PYTHON_MAP"):
        m = LeafletMap(ndvi)
    else:
        m = SlippyMap(ndvi)
    m.animated = motion
    return m


# ───────────────────────── NDVI картасы ─────────────────────────

class NdviView(View):
    title = "NDVI картасы"

    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx)
        self.map: SlippyMap | LeafletMap | None = None

    def refresh(self, data: dict) -> None:
        if self.map is not None:  # карта бір рет құрылады (тайлдар кэші сақталады)
            return
        clear_layout(self.lay)
        ndvi = data["data"]["ndvi"]
        sentinel = ndvi["provider"] == "sentinel"
        self.header("NDVI картасы",
                    "Қазақстан · " + ("Copernicus Sentinel-2 · 10 м" if sentinel else "NASA MODIS Terra · 250 м"),
                    [Button("Суретті жаңарту", "glass", "refresh", self.refresh_tiles)])
        card = GlassCard(padding=20, spacing=14)
        tools = QHBoxLayout()
        tools.setSpacing(12)
        self.region = QComboBox()
        self.region.addItem(icon("pin", DASH.ink, 15), "Бүкіл Қазақстан", "kz")
        for r in ndvi["regions"]:
            self.region.addItem(icon("pin", DASH.ink, 15), r["name"], r["key"])
        idx = self.region.findData(ndvi.get("region"))
        self.region.setCurrentIndex(max(0, idx))
        self.region.setMinimumWidth(220)
        tools.addWidget(self.region)
        seasons = [(s["key"], s["label"]) for s in ndvi["seasons"]]
        self.seasons = Segmented(seasons, seasons[0][0], light=True)
        tools.addWidget(self.seasons)
        self.base = Segmented([("sat", "Спутник"), ("osm", "Карта")], "sat", light=True)
        tools.addWidget(self.base)
        tools.addStretch(1)
        tools.addWidget(label("NDVI", "muted"))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(80)
        self.opacity.setFixedWidth(120)
        self.opacity.setAccessibleName("NDVI қабатының мөлдірлігі")
        tools.addWidget(self.opacity)
        self.opacity_out = styled_label("80%", 12.5, 700)
        self.opacity_out.setFixedWidth(38)
        tools.addWidget(self.opacity_out)
        card.body().addLayout(tools)
        self.map = make_map(ndvi, self.ctx.motion)
        self.map.setMinimumHeight(460)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.map)
        self.status = QLabel(holder)
        self.status.setStyleSheet(f"background: {DASH.ink}; color: {DASH.cream}; border-radius: 12px;"
                                  " padding: 5px 12px; font-size: 12px; font-weight: 600;")
        self.status.hide()
        self.zoom_in = Button("", "icon", "plus", lambda: self.map.zoom_by(1), parent=holder, icon_size=15)
        self.zoom_out = Button("−", "icon", None, lambda: self.map.zoom_by(-1), parent=holder)
        self.zoom_out.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.zoom_in.setToolTip("Үлкейту")
        self.zoom_out.setToolTip("Кішірейту")
        if getattr(self.map, "native_controls", False):  # Leaflet-тің өз +/− батырмалары мен күй белгісі бар
            self.zoom_in.hide()
            self.zoom_out.hide()
        holder.resizeEvent = self._place_overlays  # type: ignore[method-assign]
        card.body().addWidget(holder, 1)
        self.warn = QLabel()
        self.warn.setTextFormat(Qt.TextFormat.RichText)
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("background: rgba(61, 111, 209, 24); border-radius: 12px; padding: 8px 12px;"
                                " color: #2a3f6e; font-size: 12.5px;")
        self.warn.setText("Қыс айларында жерді қар басады — NDVI төмен (сұр/қоңыр) болып көрінеді. "
                          "Өсімдікті бағалау үшін жаз маусымын таңдаңыз.")
        self.warn.hide()
        card.body().addWidget(self.warn)
        scale = QHBoxLayout()
        scale.addWidget(label("0 · жалаңаш жер", "muted"))
        scale.addWidget(NdviLegend(), 1)
        scale.addWidget(label("0,9 · қалың өсімдік", "muted"))
        card.body().addLayout(scale)
        src = ("Дереккөз: Copernicus Sentinel-2 L2A (Sentinel Hub, " + ndvi.get("layer", "NDVI") +
               " қабаты), бұлттылығы 20%-дан төмен суреттер." if sentinel else
               "Дереккөз: NASA GIBS · MODIS Terra NDVI (16 күндік композит, 250 м). Алқап деңгейіндегі 10 м дәлдік "
               "үшін серверде .env файлына SENTINEL_HUB_INSTANCE_ID жазыңыз.")
        card.body().addWidget(label(src, "faint", wrap=True))
        self.lay.addWidget(card, 1)
        self.region.currentIndexChanged.connect(lambda _i: self.map.fly_to_region(self.region.currentData()))
        self.seasons.changed.connect(self._season)
        self.base.changed.connect(self.map.set_base)
        self.opacity.valueChanged.connect(self._opacity)
        self.map.status_changed.connect(self._status)
        self.ctx.load_border(self.map)
        self.map.fly_to_region(ndvi.get("region") or "kz")

    def _place_overlays(self, _event) -> None:
        holder = self.map.parentWidget()
        self.zoom_in.move(12, 12)
        self.zoom_out.move(12, 54)
        self.status.adjustSize()
        self.status.move((holder.width() - self.status.width()) // 2, 12)
        for w in (self.zoom_in, self.zoom_out, self.status):
            w.raise_()

    def _season(self, key: str) -> None:
        self.map.set_season(key)
        season = next((s for s in self.ctx.data["data"]["ndvi"]["seasons"] if s["key"] == key), {})
        self.warn.setVisible(bool(season.get("winter")))

    def _opacity(self, v: int) -> None:
        self.opacity_out.setText(f"{v}%")
        self.map.set_opacity(v / 100)

    def _status(self, text: str, error: bool) -> None:
        self.status.setVisible(bool(text))
        self.status.setText(("⚠  " if error else "◌  ") + text)
        bg = DASH.clay_deep if error else DASH.ink
        self.status.setStyleSheet(f"background: {bg}; color: {DASH.cream}; border-radius: 12px;"
                                  " padding: 5px 12px; font-size: 12px; font-weight: 600;")
        self._place_overlays(None)

    def refresh_tiles(self) -> None:
        if self.map is not None:
            self.map.refresh()

    def on_enter(self) -> None:
        super().on_enter()
        if self.map is None:
            return
        self.map.setFocus()
        if not getattr(self, "_centered", False):
            # Карта жасырын бөлімде құрылған (өлшемі жоқ) — бөлім алғаш ашылғанда облысқа ұшамыз.
            self._centered = True
            region = self.region.currentData()
            QTimer.singleShot(250, lambda: self.map.fly_to_region(region))


# ───────────────────────── Хабарлар ─────────────────────────

class InboxView(View):
    title = "Хабарлар"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        self.messages = data["inbox"]
        self.unread_lbl = label("", "sub")
        self.header("Хабарлар", self.unread_lbl,
                    [Button("Барлығын оқылды деп белгілеу", "glass", "check", self._read_all)])
        row = QHBoxLayout()
        row.setSpacing(18)
        self.list_card = GlassCard(padding=10, spacing=4)
        row.addWidget(self.list_card, 9, Qt.AlignmentFlag.AlignTop)
        self.reader = GlassCard(padding=26, spacing=10)
        row.addWidget(self.reader, 11, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(row)
        self.lay.addStretch(1)
        self._render_list()
        self._empty_reader()

    def _render_list(self) -> None:
        clear_layout(self.list_card.body())
        unread = sum(1 for m in self.messages if m.get("unread"))
        self.unread_lbl.setText(f"{unread} оқылмаған хат")
        for m in self.messages:
            b = QPushButton()
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setMinimumHeight(58)
            b.setStyleSheet("QPushButton { background: transparent; border: 0; border-radius: 14px; text-align: left; }"
                            " QPushButton:hover { background: rgba(255, 255, 255, 120); }")
            lay = QHBoxLayout(b)
            lay.setContentsMargins(12, 8, 12, 8)
            lay.setSpacing(12)
            lay.addWidget(Avatar(m["from"][:1].upper(), 32))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(styled_label(m["from"], 13, 700 if m.get("unread") else 600))
            text.addWidget(label(m["subject"], "muted"))
            lay.addLayout(text, 1)
            if m.get("unread"):
                dot = QLabel()
                dot.setFixedSize(7, 7)
                dot.setStyleSheet(f"background: {DASH.clay}; border-radius: 3px;")
                lay.addWidget(dot)
            lay.addWidget(label(m["time"], "faint"))
            b.clicked.connect(lambda _=False, msg=m: self._open(msg))
            self.list_card.body().addWidget(b)

    def _empty_reader(self) -> None:
        clear_layout(self.reader.body())
        box = QVBoxLayout()
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic = QLabel()
        ic.setPixmap(icon_pixmap("mail", theme.INK_3, 28))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(ic)
        t = label("Оқу үшін хатты таңдаңыз", "muted")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(t)
        holder = QWidget()
        holder.setLayout(box)
        holder.setMinimumHeight(150)
        self.reader.body().addWidget(holder)

    def _open(self, m: dict) -> None:
        if m.get("unread"):
            m["unread"] = False
            self.ctx.messages_changed()
            self._render_list()
        clear_layout(self.reader.body())
        self.reader.body().addWidget(label(m["subject"], "h2"))
        self.reader.body().addWidget(label(f"{m['from']} · {m['time']}", "muted"))
        body = label(m["body"], None, wrap=True, selectable=True)
        body.setStyleSheet(f"font-size: 14px; color: {DASH.ink}; line-height: 150%;")
        self.reader.body().addWidget(body)

    def _read_all(self) -> None:
        for m in self.messages:
            m["unread"] = False
        self.ctx.messages_changed()
        self._render_list()
        self.ctx.toast("Барлық хат оқылды деп белгіленді")


# ───────────────────────── Белсенділік ─────────────────────────

def timeline(items: list[dict]) -> GlassCard:
    card = GlassCard(padding=(20, 12, 20, 12), spacing=0)
    for i, a in enumerate(items):
        row = QHBoxLayout()
        row.setContentsMargins(0, 12, 0, 12)
        row.setSpacing(14)
        bg, fg = TONES.get(a.get("tone", "ink"), TONES["ink"])
        tile = QLabel()
        tile.setFixedSize(34, 34)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet(f"background: {theme.css(bg)}; border-radius: 11px;")
        tile.setPixmap(icon_pixmap(a.get("icon", "zap"), fg, 16))
        row.addWidget(tile)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(styled_label(a["title"], 13.5, 700))
        text.addWidget(label(a["text"], "muted"))
        row.addLayout(text, 1)
        row.addWidget(label(a["time"], "faint"))
        holder = QWidget()
        holder.setLayout(row)
        if i:
            holder.setStyleSheet("border-top: 1px solid rgba(42, 26, 20, 23);")
        card.body().addWidget(holder)
    return card


class ActivityView(View):
    title = "Белсенділік"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        self.header("Белсенділік", "Аккаунттағы соңғы оқиғалар")
        self.lay.addWidget(timeline(data["activity"]))
        self.lay.addStretch(1)


# ───────────────────────── Баптаулар ─────────────────────────

class SettingsView(View):
    title = "Профиль"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        user = data["user"]
        billing = data["data"]["billing"]
        self.header("Профиль", "Интерфейс және жазылым")
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(self._profile(data, user), 1)
        row.addWidget(self._interface(), 1, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(row)
        self.lay.addWidget(self._billing(billing))
        self.lay.addStretch(1)

    def _profile(self, data: dict, user: dict) -> GlassCard:
        card = GlassCard(padding=24, spacing=12)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(Avatar(data["initials"], 58))
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(styled_label(user["display_name"], 19, 700))
        names.addWidget(label(f"@{user['username']}", "muted"))
        head.addLayout(names, 1)
        card.body().addLayout(head)
        methods = user.get("login_methods", [])
        method = ("Құпиясөз + Google" if {"password", "google"} <= set(methods)
                  else "Google" if "google" in methods else "Құпиясөз")
        for key, value in (("Рөл", user.get("role", "user").capitalize()),
                           ("Email", user["email"]), ("Облыс", user["region_label"]),
                           ("Шаруашылық түрі", user["farm_type_label"]), ("Кіру тәсілі", method),
                           ("Тіркелген күні", dmy(user["created_at"])), ("Сервер", self.ctx.session.server)):
            r = QHBoxLayout()
            r.setContentsMargins(0, 6, 0, 6)
            r.addWidget(label(key, "muted"))
            r.addStretch(1)
            v = styled_label(value, 13, 600)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            r.addWidget(v)
            card.body().addLayout(r)
        return card

    def _interface(self) -> GlassCard:
        card = GlassCard(padding=24, spacing=10)
        card.body().addWidget(label("Интерфейс", "h2"))
        prefs = self.ctx.session.prefs
        for key, ic, title, sub, value in (
                ("motion", "motion", "Анимациялар", "Сандар, графиктер және ауысулар", prefs.motion),
                ("compact", "sidebar", "Жинақы мәзір", "Тек иконкалар көрінеді", prefs.compact)):
            r = QHBoxLayout()
            r.setContentsMargins(0, 8, 0, 8)
            r.setSpacing(12)
            ic_lbl = QLabel()
            ic_lbl.setPixmap(icon_pixmap(ic, DASH.ink, 18))
            r.addWidget(ic_lbl)
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(styled_label(title, 13.5, 700))
            texts.addWidget(label(sub, "muted"))
            r.addLayout(texts, 1)
            t = Toggle(value)
            t.setAccessibleName(title)
            t.toggled.connect(lambda on, k=key: self.ctx.set_pref(k, on))
            r.addWidget(t)
            card.body().addLayout(r)
        logout = QHBoxLayout()
        logout.addWidget(Button("Аккаунттан шығу", "outline-ink", "logout", self.ctx.logout,
                                icon_color=DASH.clay_deep))
        logout.addStretch(1)
        card.body().addLayout(logout)
        return card

    def _billing(self, billing: dict) -> GlassCard:
        card = GlassCard(padding=24, spacing=12)
        status = billing["status"]
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(IconTile("card", 42, 20, "grad"))
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("Жазылым", "h2"))
        sub = status["label"] + (f" · {status['until']} дейін" if status["state"] == "trial" else "")
        texts.addWidget(styled_label(sub, 13, 600))
        head.addLayout(texts, 1)
        text = "Жазылымды ұзарту" if status["state"] == "active" else "Жазылымды төлеу"
        head.addWidget(Button(text, "ink", "card", self.ctx.open_checkout))
        card.body().addLayout(head)
        history = billing.get("history", [])[:4]
        if not history:
            card.body().addWidget(label("Төлемдер әлі жоқ", "muted"))
        for h in history:
            r = QHBoxLayout()
            r.setSpacing(12)
            ok = QLabel()
            ok.setPixmap(icon_pixmap("check", DASH.mint, 15))
            r.addWidget(ok)
            t = QVBoxLayout()
            t.setSpacing(1)
            t.addWidget(styled_label(f"{h['period_label']} · {tenge(h['total'])}", 13, 700))
            t.addWidget(label(f"{h['receipt_no']} · {h['card']}", "faint"))
            r.addLayout(t, 1)
            r.addWidget(label(h["created_at"][:10], "faint"))
            card.body().addLayout(r)
        return card
