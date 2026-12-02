"""Хабарландыру («toast») — терезенің төменгі ортасында қысқа уақыт көрінетін хабар (бұрынғы .toasts)."""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QWidget

from ..theme import DASH, font
from .icons import icon_pixmap

DURATION_MS = 3200


class Toast(QWidget):
    def __init__(self, parent: QWidget, text: str, kind: str = "ok"):
        super().__init__(parent)
        self.kind = kind
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 18, 11)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icon_pixmap("x" if kind == "err" else "check", "#ffb4a3" if kind == "err" else "#9fe0bc", 17))
        msg = QLabel(text)
        msg.setFont(font(13.5, 600))
        msg.setStyleSheet(f"color: {DASH.cream}; background: transparent;")
        msg.setWordWrap(True)
        msg.setMaximumWidth(460)
        lay.addWidget(ic)
        lay.addWidget(msg)
        self.adjustSize()
        self._fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fx)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0, 0, -1, -1), 16, 16)
        p.fillPath(path, QColor(DASH.ink))


class ToastHost:
    """Бір терезедегі барлық хабарландыруды басқарады (бірінің үстіне бірі шықпайды)."""

    def __init__(self, window: QWidget):
        self.window = window
        self._items: list[Toast] = []

    def show(self, text: str, kind: str = "ok") -> None:
        t = Toast(self.window, text, kind)
        t.show()
        t.raise_()
        self._items.append(t)
        self._layout()
        end = t.pos()
        start = end + QPoint(0, 18)
        t.move(start)
        slide = QPropertyAnimation(t, b"pos", t)
        slide.setDuration(320)
        slide.setStartValue(start)
        slide.setEndValue(end)
        slide.setEasingCurve(QEasingCurve.Type.OutBack)
        fade = QPropertyAnimation(t._fx, b"opacity", t)
        fade.setDuration(240)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        slide.start()
        fade.start()
        timer = QTimer(t)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._dismiss(t))
        timer.start(DURATION_MS)

    def _dismiss(self, t: Toast) -> None:
        if t not in self._items:
            return
        fade = QPropertyAnimation(t._fx, b"opacity", t)
        fade.setDuration(260)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)

        def done() -> None:
            if t in self._items:
                self._items.remove(t)
            t.deleteLater()
            self._layout()

        fade.finished.connect(done)
        fade.start()

    def _layout(self) -> None:
        y = self.window.height() - 28
        for t in reversed(self._items):
            t.adjustSize()
            y -= t.height()
            t.move((self.window.width() - t.width()) // 2, y)
            y -= 10
