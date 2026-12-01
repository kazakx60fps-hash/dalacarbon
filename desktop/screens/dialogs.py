"""Терезе ішіндегі қалқымалы беттер (бұрынғы <dialog> элементтері).

Overlay           — күңгірт фон + ортасындағы карта, Esc немесе фонды басу жабады, біртіндеп пайда болады.
ParcelOverlay     — «Жаңа алқап» (секвестрация мен табыс бірден есептеледі).
PaletteOverlay    — Ctrl+K іздеу: бетке өту немесе әрекет (тізім пернетақтамен басқарылады).
DrawerOverlay     — оң жақтан шығатын «Белсенділік журналы».
NotificationsPop  — мәзірдің төменгі жағындағы «Хабарламалар» терезесі.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QPainter
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..api import ApiError, run_async
from ..formatting import group, usd
from ..theme import DASH
from ..widgets.base import Button, Field, GlassCard, IconButton, IconTile, clear_layout, label, styled_label
from ..widgets.icons import icon, icon_pixmap
from .views_work import timeline

if TYPE_CHECKING:
    from .dashboard import DashboardWindow


class Overlay(QWidget):
    """Терезені толық жабатын күңгірт қабат; мазмұны — self.card."""

    closed = pyqtSignal()

    def __init__(self, host: QWidget, width: int = 520, align: str = "center", dim: float = 0.34,
                 closable: bool = True):
        super().__init__(host)
        self.host = host
        self.align = align
        self.dim = dim
        self.closable = closable
        self.card = GlassCard(self, tone="strong", padding=24, spacing=14)
        self.card.setFixedWidth(width)
        self.hide()
        # Мөлдірлік эффектісі (QGraphicsOpacityEffect) қолданылмайды: картаның өз көлеңке эффектісі
        # бар, ал Qt-та кірістірілген графикалық эффектілер дұрыс салынбайды. Фон ғана біртіндеп қоюланады.
        self._fade = 1.0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), theme.rgba(42, 20, 12, self.dim * self._fade))

    def _set_fade(self, v) -> None:
        self._fade = float(v)
        self.update()

    def place(self) -> None:
        self.setGeometry(self.host.rect())
        self.card.adjustSize()
        w, h = self.width(), self.height()
        ch = min(self.card.sizeHint().height(), h - 40)
        if self.align == "top":
            self.card.setGeometry((w - self.card.width()) // 2, 70, self.card.width(), ch)
        elif self.align == "right":
            self.card.setGeometry(w - self.card.width() - 18, 18, self.card.width(), h - 36)
        else:
            self.card.setGeometry((w - self.card.width()) // 2, max(20, (h - ch) // 2), self.card.width(), ch)

    def open(self) -> None:
        self.place()
        self.show()
        self.raise_()
        self.setFocus()
        if not getattr(self.host, "motion", True):  # Баптаулар → Анимациялар өшірулі
            self._fade = 1.0
            self.on_open()
            return
        anim = QVariantAnimation(self)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(self._set_fade)
        anim.start()
        start = self.card.pos() + (QPoint(40, 0) if self.align == "right" else QPoint(0, 14))
        slide = QPropertyAnimation(self.card, b"pos", self)
        slide.setDuration(320)
        slide.setStartValue(start)
        slide.setEndValue(self.card.pos())
        slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        slide.start()
        self._anims = (anim, slide)
        self.on_open()

    def on_open(self) -> None:
        """Ашылғанда (фокус, тазалау)."""

    def close_overlay(self) -> None:
        if not self.isVisible():
            return
        self.hide()
        self.closed.emit()

    def mousePressEvent(self, e) -> None:
        if self.closable and not self.card.geometry().contains(e.position().toPoint()):
            self.close_overlay()

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() == Qt.Key.Key_Escape and self.closable:
            self.close_overlay()
        else:
            super().keyPressEvent(e)

    def head(self, ic: str, title: str, sub: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        if ic:
            row.addWidget(IconTile(ic, 40, 19, "clay"))
        box = QVBoxLayout()
        box.setSpacing(2)
        box.addWidget(label(title, "h2"))
        box.addWidget(label(sub, "muted"))
        row.addLayout(box, 1)
        row.addWidget(IconButton("x", "Жабу", on_click=self.close_overlay), 0, Qt.AlignmentFlag.AlignTop)
        return row


# ───────────────────────── Жаңа алқап ─────────────────────────

class ParcelOverlay(Overlay):
    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx, 540)
        self.ctx = ctx
        b = self.card.body()
        b.addLayout(self.head("sprout", "Жаңа алқап", "Секвестрация мен табыс бірден есептеледі"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Мысалы: Солтүстік алқап")
        self.name.setMaxLength(60)
        self.area = QLineEdit()
        self.area.setPlaceholderText("250")
        self.crop = QComboBox()
        self.practice = QComboBox()
        self.fields = {
            "name": Field("Атауы", self.name, label_role="muted"),
            "area_ha": Field("Ауданы, га", self.area, label_role="muted"),
            "crop": Field("Дақыл", self.crop, label_role="muted"),
            "practice": Field("Тәжірибе", self.practice, label_role="muted"),
        }
        b.addWidget(self.fields["name"])
        b.addWidget(self.fields["area_ha"])
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.fields["crop"])
        row.addWidget(self.fields["practice"])
        b.addLayout(row)
        self.estimate = QLabel()
        self.estimate.setStyleSheet("background: rgba(212, 85, 60, 22); border-radius: 12px; padding: 10px 14px;"
                                    f" color: {DASH.clay_deep}; font-size: 13px; font-weight: 600;")
        b.addWidget(self.estimate)
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(Button("Болдырмау", "glass", on_click=self.close_overlay))
        self.save = Button("Сақтау", "clay", "check", self._submit)
        foot.addWidget(self.save)
        b.addLayout(foot)
        self.area.textChanged.connect(self._estimate)
        self.name.returnPressed.connect(self.area.setFocus)
        self.area.returnPressed.connect(self._submit)

    def on_open(self) -> None:
        data = self.ctx.data
        if self.crop.count() == 0:
            for combo, items in ((self.crop, data["crops"]), (self.practice, data["practices"])):
                combo.addItem("Таңдаңыз", "")
                for it in items:
                    combo.addItem(it["label"], it["key"])
        for w in (self.name, self.area):
            w.clear()
        self.crop.setCurrentIndex(0)
        self.practice.setCurrentIndex(0)
        for f in self.fields.values():
            f.set_error(None)
        self._estimate("")
        self.name.setFocus()

    def _estimate(self, text: str) -> None:
        d = self.ctx.data["data"]
        try:
            area = float(text.replace(" ", "").replace(",", "."))
        except ValueError:
            area = 0.0
        if area <= 0:
            self.estimate.setText("Бағалау: — т CO₂e/жыл · фермерге —")
            return
        tonnes = area * d["netPerHa"]
        farmer = tonnes * d["price"] * d["farmerShare"]
        self.estimate.setText(f"Бағалау: {group(tonnes, 1)} т CO₂e/жыл · фермерге {usd(farmer)}")

    def _submit(self) -> None:
        for f in self.fields.values():
            f.set_error(None)
        form = {"name": self.name.text().strip(), "area_ha": self.area.text().strip(),
                "crop": self.crop.currentData() or "", "practice": self.practice.currentData() or ""}
        self.save.set_busy(True, "Сақталуда…")
        api = self.ctx.api

        def done(res: dict) -> None:
            self.save.set_busy(False)
            self.close_overlay()
            self.ctx.toast(f"«{res['parcel']['name']}» алқабы қосылды")
            self.ctx.reload(go_to="parcels")

        def failed(err: ApiError) -> None:
            self.save.set_busy(False)
            if err.errors:
                for k, msg in err.errors.items():
                    if k in self.fields:
                        self.fields[k].set_error(msg)
            elif not self.ctx.handle_api_error(err):
                self.ctx.toast(err.message, "err")

        run_async(lambda: api.add_parcel(form), done, failed)


# ───────────────────────── Ctrl+K іздеу ─────────────────────────

class PaletteOverlay(Overlay):
    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx, 560, align="top", dim=0.22)
        self.ctx = ctx
        self.card.body().setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icon_pixmap("search", DASH.ink, 18))
        row.addWidget(ic)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Бетке өту немесе әрекет…")
        self.input.setAccessibleName("Іздеу")
        row.addWidget(self.input, 1)
        esc = QLabel("Esc")
        esc.setStyleSheet("background: rgba(42,26,20,18); border-radius: 6px; padding: 3px 7px; font-size: 11px;")
        row.addWidget(esc)
        self.card.body().addLayout(row)
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget { background: transparent; border: 0; outline: 0; font-size: 13.5px; }"
            "QListWidget::item { padding: 10px 10px; border-radius: 10px; color: #2a1a14; }"
            f"QListWidget::item:selected {{ background: {DASH.ink}; color: {DASH.cream}; }}"
            "QListWidget::item:hover:!selected { background: rgba(255,255,255,150); }")
        self.list.setMinimumHeight(330)
        self.card.body().addWidget(self.list)
        self.empty = label("Ештеңе табылмады", "muted")
        self.empty.hide()
        self.card.body().addWidget(self.empty)
        self.items: list[tuple[str, str, str, Callable[[], None]]] = []
        self.input.textChanged.connect(self._filter)
        self.input.returnPressed.connect(self._run_current)
        self.list.itemActivated.connect(lambda _it: self._run_current())
        self.input.installEventFilter(self)

    def set_items(self, items: list[tuple[str, str, str, Callable[[], None]]]) -> None:
        """(иконка, атауы, түрі «Бет»/«Әрекет», әрекет)."""
        self.items = items

    def on_open(self) -> None:
        self.input.clear()
        self._filter("")
        self.input.setFocus()

    def _filter(self, text: str) -> None:
        self.list.clear()
        q = text.strip().lower()
        for ic, title, kind, fn in self.items:
            if q and q not in title.lower():
                continue
            it = QListWidgetItem(icon(ic, DASH.ink, 16), f"{title}")
            it.setData(Qt.ItemDataRole.UserRole, fn)
            it.setToolTip(kind)
            self.list.addItem(it)
        self.empty.setVisible(self.list.count() == 0)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, e) -> bool:
        if obj is self.input and e.type() == e.Type.KeyPress:
            if e.key() == Qt.Key.Key_Down:
                self.list.setCurrentRow(min(self.list.currentRow() + 1, self.list.count() - 1))
                return True
            if e.key() == Qt.Key.Key_Up:
                self.list.setCurrentRow(max(self.list.currentRow() - 1, 0))
                return True
            if e.key() == Qt.Key.Key_Escape:
                self.close_overlay()
                return True
        return super().eventFilter(obj, e)

    def _run_current(self) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        fn = it.data(Qt.ItemDataRole.UserRole)
        self.close_overlay()
        fn()


# ───────────────────────── Белсенділік журналы ─────────────────────────

class DrawerOverlay(Overlay):
    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx, 420, align="right", dim=0.22)
        self.ctx = ctx

    def on_open(self) -> None:
        body = self.card.body()
        clear_layout(body)
        body.addLayout(self.head("", "Белсенділік журналы", "Соңғы 7 күн"))
        tl = timeline(self.ctx.data["activity"])
        tl.setGraphicsEffect(None)
        body.addWidget(tl)
        body.addStretch(1)
        body.addWidget(Button("Толық журнал", "ink", "arrow-ur", self._full, trailing=True))

    def _full(self) -> None:
        self.close_overlay()
        self.ctx.go("activity")


# ───────────────────────── Хабарламалар ─────────────────────────

class NotificationsPop(Overlay):
    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx, 340, dim=0.0)
        self.ctx = ctx
        self.anchor = QRect()

    def place(self) -> None:
        self.setGeometry(self.host.rect())
        self.card.adjustSize()
        h = self.card.sizeHint().height()
        x = self.anchor.left()
        y = max(10, self.anchor.top() - h - 8)
        self.card.setGeometry(x, y, self.card.width(), h)

    def on_open(self) -> None:
        body = self.card.body()
        clear_layout(body)
        head = QHBoxLayout()
        head.addWidget(label("Хабарламалар", "h2"), 1)
        head.addWidget(Button("Оқылды деп белгілеу", "link", on_click=self._clear))
        body.addLayout(head)
        if not self.ctx.notifs:
            body.addWidget(label("Жаңа хабарлама жоқ", "muted"))
        for n in self.ctx.notifs:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(IconTile(n.get("icon", "bell"), 32, 15, "clay"))
            t = QVBoxLayout()
            t.setSpacing(1)
            t.addWidget(styled_label(n["title"], 13, 700))
            t.addWidget(label(n["text"], "muted", wrap=True))
            row.addLayout(t, 1)
            row.addWidget(label(n["time"], "faint"), 0, Qt.AlignmentFlag.AlignTop)
            body.addLayout(row)
        self.place()

    def _clear(self) -> None:
        self.ctx.clear_notifications()
        self.close_overlay()
