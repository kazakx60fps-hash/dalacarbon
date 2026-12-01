"""Негізгі виджеттер: шыны карта, батырмалар, өріс, сегмент, ауыстырғыш, аватар, санауыш.

Бұрынғы CSS кластарының баламасы:
  .glass / .panel3      → GlassCard
  .btn3--*              → Button(variant=...)
  .seg                  → Segmented (жылжымалы «pill» анимациясымен)
  .toggle3              → Toggle
  .avatar               → Avatar
  .count                → CountBadge
  .odo                  → Odometer (сан біртіндеп өседі)
  .f3 / .field          → Field (жазба + өріс + қате мәтіні)
"""

from __future__ import annotations

import html
from collections.abc import Callable, Sequence

from PyQt6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import QBrush, QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..theme import DASH, GLASS, GLASS_EDGE, R_LG, font
from .icons import icon, icon_pixmap

EASE = QEasingCurve.Type.OutCubic
SPRING = QEasingCurve.Type.OutBack


# ───────────────────────── Көмекшілер ─────────────────────────

def label(text: str = "", role: str | None = None, wrap: bool = False, parent: QWidget | None = None,
          selectable: bool = False) -> QLabel:
    lb = QLabel(text, parent)
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    lb.setTextFormat(Qt.TextFormat.PlainText)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def styled_label(text: str, size: float, weight: int = 400, color: str | QColor = DASH.ink,
                 kind: str = "sans", wrap: bool = False, italic: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setFont(font(size, weight, kind, italic))
    lb.setStyleSheet(f"color: {theme.css(theme.parse_color(color))}; background: transparent;")
    lb.setWordWrap(wrap)
    lb.setTextFormat(Qt.TextFormat.PlainText)
    return lb


def clear_layout(layout: QLayout) -> None:
    """Орналасудағы барлық виджетті өшіру (тізімдерді қайта салу үшін)."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def hbox(*widgets, spacing: int = 10, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for w in widgets:
        if isinstance(w, QLayout):
            lay.addLayout(w)
        elif isinstance(w, str) and w == "stretch":
            lay.addStretch(1)
        else:
            lay.addWidget(w)
    return lay


def vbox(*widgets, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for w in widgets:
        if isinstance(w, QLayout):
            lay.addLayout(w)
        elif isinstance(w, str) and w == "stretch":
            lay.addStretch(1)
        else:
            lay.addWidget(w)
    return lay


def shadow(widget: QWidget, blur: int = 40, dy: int = 18, color: QColor | None = None) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(color or theme.rgba(80, 30, 15, 0.28))
    widget.setGraphicsEffect(eff)


def clear_bg(widget: QWidget) -> None:
    """Контейнердің өз фонын мөлдір ету. Селекторсыз «background: transparent» барлық ішкі
    виджеттерге (батырмаларға да) таралады, сондықтан objectName арқылы тек өзіне береміз."""
    widget.setObjectName("clearBg")
    widget.setStyleSheet("#clearBg { background: transparent; }")


def repolish(widget: QWidget) -> None:
    """Динамикалық property өзгергенде QSS-ті қайта қолдану."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


# ───────────────────────── Шыны карта ─────────────────────────

class GlassCard(QFrame):
    """Жартылай мөлдір кремді карта: жұмсақ градиент, ақ жиек, үстіңгі жарқыл, көлеңке.

    tone: glass | strong | hot (саз-қызыл градиент, ақ мәтін) | ink (қою) | plain
    """

    def __init__(self, parent: QWidget | None = None, tone: str = "glass", radius: int = R_LG,
                 padding: int | tuple[int, int, int, int] = 22, with_shadow: bool = True, spacing: int = 12):
        super().__init__(parent)
        self.tone = tone
        self.radius = radius
        pad = (padding,) * 4 if isinstance(padding, int) else padding
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*pad)
        self._layout.setSpacing(spacing)
        if with_shadow:
            shadow(self, blur=46, dy=18, color=theme.rgba(80, 30, 15, 0.40 if tone == "hot" else 0.20))

    def body(self) -> QVBoxLayout:
        return self._layout

    def set_tone(self, tone: str) -> None:
        self.tone = tone
        self.update()

    def _fill(self, r: QRectF) -> tuple[QLinearGradient, QColor]:
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        if self.tone == "hot":
            grad.setColorAt(0, QColor(DASH.clay_2))
            grad.setColorAt(0.55, QColor(DASH.clay))
            grad.setColorAt(1, QColor("#b8432c"))
            return grad, theme.rgba(255, 255, 255, 0.28)
        if self.tone == "ink":
            grad.setColorAt(0, QColor("#3a2820"))
            grad.setColorAt(1, QColor(DASH.ink))
            return grad, theme.rgba(255, 255, 255, 0.12)
        if self.tone == "strong":
            grad.setColorAt(0, theme.rgba(255, 252, 249, 0.88))
            grad.setColorAt(1, theme.rgba(255, 246, 240, 0.78))
            return grad, GLASS_EDGE
        if self.tone == "plain":
            grad.setColorAt(0, QColor("#fffaf6"))
            grad.setColorAt(1, QColor("#fff3ec"))
            return grad, theme.rgba(42, 26, 20, 0.08)
        grad.setColorAt(0, theme.rgba(255, 250, 246, 0.66))
        grad.setColorAt(1, GLASS)
        return grad, GLASS_EDGE

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        grad, edge = self._fill(r)
        p.fillPath(path, QBrush(grad))
        shine = QLinearGradient(r.topLeft(), QPointF(r.left(), r.top() + 40))  # inset 0 1px 0 ақ жарқыл
        shine.setColorAt(0, theme.rgba(255, 255, 255, 0.18 if self.tone == "hot" else 0.35))
        shine.setColorAt(1, theme.rgba(255, 255, 255, 0))
        p.fillPath(path, QBrush(shine))
        p.setPen(QPen(edge, 1))
        p.drawPath(path)


# ───────────────────────── Батырмалар ─────────────────────────

_ICON_COLORS = {
    "ink": DASH.cream, "glass": DASH.ink, "light": DASH.ink, "outline": DASH.cream, "outline-ink": DASH.clay_deep,
    "clay": "#ffffff", "icon": DASH.ink, "icon-ghost": DASH.cream, "link": DASH.clay_deep, "chip": DASH.ink,
    "gold": theme.AUTH.ink, "sso": theme.AUTH.text,
}


class Button(QPushButton):
    """Сайттағы .btn3 батырмасы. variant: ink | glass | light | outline | outline-ink | clay | icon | link ..."""

    def __init__(self, text: str = "", variant: str = "ink", icon_name: str | None = None,
                 on_click: Callable[[], None] | None = None, parent: QWidget | None = None,
                 icon_size: int = 16, small: bool = False, icon_color: str | None = None, trailing: bool = False):
        super().__init__(text, parent)
        self.setProperty("variant", variant)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        if small:
            self.setStyleSheet("min-height: 32px; max-height: 32px; padding: 0 14px; border-radius: 16px;"
                               " font-size: 12.5px;")
        if icon_name:
            self.setIcon(icon(icon_name, icon_color or _ICON_COLORS.get(variant, DASH.ink), icon_size))
            self.setIconSize(QSize(icon_size, icon_size))
            if trailing:
                self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        if on_click:
            self.clicked.connect(lambda _=False: on_click())
        self._idle_text = text

    def set_busy(self, busy: bool, text: str | None = None) -> None:
        """Сұраныс кезінде батырманы құлыптау («Сақталуда…»)."""
        if busy:
            self._idle_text = self.text()
            self.setText(text or "Күте тұрыңыз…")
        else:
            self.setText(self._idle_text)
        self.setEnabled(not busy)


class IconButton(Button):
    def __init__(self, icon_name: str, tooltip: str = "", variant: str = "icon", size: int = 17,
                 on_click: Callable[[], None] | None = None, color: str | None = None, parent: QWidget | None = None):
        super().__init__("", variant, icon_name, on_click, parent, icon_size=size, icon_color=color)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)


# ───────────────────────── Сегмент (3 ай / 6 ай / 12 ай) ─────────────────────────

class Segmented(QWidget):
    """Таңдалған бөлікке қарай жылжитын қою «pill». light=True — ашық фондағы нұсқа."""

    changed = pyqtSignal(str)

    def __init__(self, options: Sequence[tuple[str, str]], current: str | None = None, light: bool = False,
                 parent: QWidget | None = None, height: int = 34):
        super().__init__(parent)
        self.options = list(options)
        self.light = light
        self._current = current or self.options[0][0]
        self._pill = QRectF()
        self._buttons: dict[str, QPushButton] = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(2)
        for key, text in self.options:
            b = QPushButton(text)
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setFlat(True)
            b.setFixedHeight(height - 8)
            b.setFont(font(12.5, 600))
            b.clicked.connect(lambda _=False, k=key: self.set_current(k))
            self._buttons[key] = b
            lay.addWidget(b)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(380)
        self._anim.setEasingCurve(EASE)
        self._anim.valueChanged.connect(self._on_anim)
        self._restyle()

    def current(self) -> str:
        return self._current

    def set_current(self, key: str, emit: bool = True) -> None:
        if key not in self._buttons:
            return
        changed = key != self._current
        self._current = key
        target = QRectF(self._buttons[key].geometry())
        if self._pill.isNull() or not self.isVisible():
            self._pill = target
            self.update()
        else:
            self._anim.stop()
            self._anim.setStartValue(self._pill)
            self._anim.setEndValue(target)
            self._anim.start()
        self._restyle()
        if changed and emit:
            self.changed.emit(key)

    def _on_anim(self, value) -> None:
        self._pill = value
        self.update()

    def _restyle(self) -> None:
        for key, b in self._buttons.items():
            color = DASH.cream if key == self._current else "rgba(42, 26, 20, 150)"
            b.setStyleSheet(f"QPushButton {{ color: {color}; background: transparent; border: 0; padding: 0 14px; }}")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._snap)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._snap)

    def _snap(self) -> None:
        b = self._buttons.get(self._current)
        if b is not None:
            self._pill = QRectF(b.geometry())
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.7), 1))
        p.setBrush(theme.rgba(255, 255, 255, 0.55) if self.light else theme.rgba(255, 249, 245, 0.62))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if not self._pill.isNull():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(DASH.ink))
            p.drawRoundedRect(self._pill, self._pill.height() / 2, self._pill.height() / 2)


# ───────────────────────── Ауыстырғыш (toggle) ─────────────────────────

class Toggle(QWidget):
    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(46, 26)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(SPRING)

    def isChecked(self) -> bool:  # noqa: N802 (Qt атауымен үйлесімді)
        return self._checked

    def setChecked(self, value: bool) -> None:  # noqa: N802
        if value == self._checked:
            return
        self._checked = value
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if value else 0.0)
        self._anim.start()
        self.toggled.emit(value)

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = pyqtProperty(float, _get_knob, _set_knob)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.setChecked(not self._checked)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        off, on = theme.rgba(42, 26, 20, 0.16), QColor(DASH.clay)
        t = self._pos
        track = QColor(
            round(off.red() + (on.red() - off.red()) * t), round(off.green() + (on.green() - off.green()) * t),
            round(off.blue() + (on.blue() - off.blue()) * t), round(off.alpha() + (on.alpha() - off.alpha()) * t),
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.left() + 3 + (r.width() - d - 6) * t
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))
        if self.hasFocus():
            p.setPen(QPen(theme.rgba(212, 85, 60, 0.45), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), r.height() / 2, r.height() / 2)


# ───────────────────────── Аватар, санауыш, белгілер ─────────────────────────

class Avatar(QWidget):
    """Аты-жөнінің бас әріптері, саз-қызыл градиент шеңбер. online=True — жасыл нүкте."""

    def __init__(self, text: str, size: int = 38, online: bool = False, parent: QWidget | None = None,
                 tone: str = "clay"):
        super().__init__(parent)
        self.text, self.online, self.tone = text, online, tone
        self.setFixedSize(size, size)

    def set_text(self, text: str) -> None:
        self.text = text
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        if self.tone == "cream":
            grad.setColorAt(0, QColor("#fff6ef"))
            grad.setColorAt(1, QColor("#f6d9c8"))
            fg = DASH.clay_deep
        else:
            grad.setColorAt(0, QColor(DASH.clay_2))
            grad.setColorAt(1, QColor(DASH.clay_deep))
            fg = "#ffffff"
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.7), 1.5))
        p.setBrush(QBrush(grad))
        p.drawEllipse(r)
        p.setPen(QColor(fg))
        p.setFont(font(max(10, r.height() * 0.36), 700))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)
        if self.online:
            d = r.width() * 0.28
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.setBrush(QColor("#3bb273"))
            p.drawEllipse(QRectF(r.right() - d, r.bottom() - d, d, d))


class CountBadge(QLabel):
    """Мәзірдегі сан (алқаптар саны, оқылмаған хаттар). tone: soft | hot | red"""

    def __init__(self, value: int | str = 0, tone: str = "soft", parent: QWidget | None = None):
        super().__init__(str(value), parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFont(font(11, 700))
        self.setMinimumWidth(22)
        self.setFixedHeight(20)
        bg, fg = {"hot": ("#e7a93b", "#3b2508"), "red": ("#e0463a", "#ffffff")}.get(
            tone, ("rgba(255, 246, 239, 64)", "#fff6ef"))
        self.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 10px; padding: 0 6px;")

    def set_value(self, value: int | str) -> None:
        self.setText(str(value))
        self.setVisible(str(value) not in ("", "0"))


class Pill(QLabel):
    """Шағын белгі: «2026 маусымы · 4 учаске», «↗ 12%», «Тегін кезең · 30 күн»."""

    STYLES = {
        "up": ("rgba(47, 153, 99, 36)", "#1f7a4b"),
        "down": ("rgba(212, 85, 60, 36)", "#a93a28"),
        "glass": ("rgba(255, 255, 255, 46)", "#fff6ef"),
        "mint": ("rgba(47, 153, 99, 30)", "#1f7a4b"),
        "gold": ("rgba(215, 154, 43, 40)", "#8a5a10"),
        "clay": ("rgba(212, 85, 60, 30)", "#a93a28"),
        "ink": ("#2a1a14", "#fff6ef"),
        "white": ("rgba(255, 255, 255, 230)", "#2a1a14"),
        "dark": ("rgba(8, 28, 21, 128)", "#ECF1EE"),
    }
    MARKS = {"trend-up": "↗ ", "trend-down": "↘ ", "check": "✓ ", "clock": "◷ ", "lock": "● ", "dot": "● "}

    def __init__(self, text: str, tone: str = "glass", mark: str | None = None, size: float = 11.5,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(font(size, 600))
        self.set_tone(tone)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(self.MARKS.get(mark or "", "") + text)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_tone(self, tone: str) -> None:
        bg, fg = self.STYLES.get(tone, self.STYLES["glass"])
        self.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 11px; padding: 4px 10px;")


class IconTile(QLabel):
    """Квадрат иконка-плитка (KPI, жылдам әрекет, алқап карточкасы)."""

    TONES = {
        "soft": ("rgba(255, 255, 255, 170)", DASH.ink),
        "clay": ("rgba(212, 85, 60, 30)", DASH.clay_deep),
        "mint": ("rgba(47, 153, 99, 34)", "#1f7a4b"),
        "hot": ("rgba(255, 255, 255, 56)", "#ffffff"),
        "ink": (DASH.ink, DASH.cream),
        "gold": ("rgba(215, 154, 43, 40)", "#8a5a10"),
        "sky": ("rgba(61, 111, 209, 30)", DASH.sky),
        "grad": ("qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ec7b5c, stop:1 #a93a28)", "#ffffff"),
    }

    def __init__(self, name: str, size: int = 38, icon_size: int = 18, tone: str = "soft",
                 parent: QWidget | None = None):
        super().__init__(parent)
        bg, fg = self.TONES.get(tone, self.TONES["soft"])
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"background: {bg}; border-radius: {size // 3}px;")
        self.setPixmap(icon_pixmap(name, fg, icon_size))


# ───────────────────────── Санауыш (odometer) ─────────────────────────

class Odometer(QLabel):
    """Сан 0-ден мәніне дейін біркелкі өседі (бұрынғы .odo). fmt: int | money | pct | pct0 | float1"""

    def __init__(self, value: float, fmt: str = "int", parent: QWidget | None = None, duration: int = 1100):
        super().__init__(parent)
        self.value, self.fmt = value, fmt
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutQuart)
        self._anim.valueChanged.connect(lambda v: self.setText(self.format(float(v))))
        self.setText(self.format(value))

    def format(self, v: float) -> str:
        from ..formatting import group

        if self.fmt == "money":
            return "$" + group(v)
        if self.fmt == "pct":
            return group(v, 1) + "%"
        if self.fmt == "pct0":
            return group(v) + "%"
        if self.fmt == "float1":
            return group(v, 1)
        return group(v)

    def play(self, enabled: bool = True) -> None:
        if not enabled:
            self.setText(self.format(self.value))
            return
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(float(self.value))
        self._anim.start()

    def set_value(self, value: float, animate: bool = True) -> None:
        start, self.value = self.value, value
        if not animate:
            self.setText(self.format(value))
            return
        self._anim.stop()
        self._anim.setStartValue(float(start))
        self._anim.setEndValue(float(value))
        self._anim.start()


# ───────────────────────── Өріс ─────────────────────────

class Field(QWidget):
    """Жазба + өріс + қате мәтіні. Өріс қате болса, property invalid=true (қызыл жиек)."""

    def __init__(self, title: str, editor: QWidget, required: bool = False, hint: str = "",
                 parent: QWidget | None = None, label_role: str = "label", error_role: str = "error"):
        super().__init__(parent)
        self.editor = editor
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.title = QLabel()
        self.title.setProperty("role", label_role)
        self.title.setTextFormat(Qt.TextFormat.RichText)
        star = ' <span style="color:#F97066">*</span>' if required else ""
        self.title.setText(html.escape(title) + star)
        self.title.setVisible(bool(title))
        lay.addWidget(self.title)
        lay.addWidget(editor)
        self.hint = label(hint, "hint", wrap=True)
        self.hint.setVisible(bool(hint))
        lay.addWidget(self.hint)
        self.error = label("", error_role, wrap=True)
        self.error.hide()
        lay.addWidget(self.error)

    def set_error(self, message: str | None) -> None:
        self.error.setText(message or "")
        self.error.setVisible(bool(message))
        self.editor.setProperty("invalid", "true" if message else "false")
        repolish(self.editor)
        self.editor.setAccessibleDescription(message or "")


def line_edit(placeholder: str = "", lead_icon: str | None = None, password: bool = False,
              icon_color: str = "#8FA198", max_length: int = 254) -> QLineEdit:
    """Алдыңғы иконкасы бар өріс; password=True — «көз» батырмасы (көрсету/жасыру)."""
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    e.setMaxLength(max_length)
    if lead_icon:
        e.addAction(icon(lead_icon, icon_color, 17), QLineEdit.ActionPosition.LeadingPosition)
    if password:
        e.setEchoMode(QLineEdit.EchoMode.Password)
        act = e.addAction(icon("eye", icon_color, 18), QLineEdit.ActionPosition.TrailingPosition)
        act.setToolTip("Құпиясөзді көрсету")

        def toggle() -> None:
            hidden = e.echoMode() == QLineEdit.EchoMode.Password
            e.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
            act.setIcon(icon("eye-off" if hidden else "eye", icon_color, 18))
            act.setToolTip("Құпиясөзді жасыру" if hidden else "Құпиясөзді көрсету")

        act.triggered.connect(toggle)
    return e


# ───────────────────────── Беттер ауысуы ─────────────────────────

class FadeStack(QStackedWidget):
    """Бет ауысқанда жаңа бет біртіндеп пайда болады (бұрынғы .d3-view анимациясы)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.animated = True
        self._anim: QPropertyAnimation | None = None

    def show_widget(self, widget: QWidget) -> None:
        if widget is self.currentWidget():
            return
        self.setCurrentWidget(widget)
        if not self.animated:
            return
        eff = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", widget)
        anim.setDuration(320)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(EASE)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start()
        self._anim = anim


class Spinner(QWidget):
    """Жүктелу белгісі (айналатын доға)."""

    def __init__(self, size: int = 18, color: str = DASH.clay, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.color = QColor(color)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def _tick(self) -> None:
        self._angle = (self._angle + 8) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self.color, 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(QRectF(self.rect()).adjusted(2, 2, -2, -2), -self._angle * 16, 270 * 16)


class Divider(QFrame):
    def __init__(self, color: QColor | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setStyleSheet(f"background: {theme.css(color or theme.LINE)}; border: 0;")
