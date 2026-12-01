"""Фондар: басқару тақтасының жылжымалы дақтары және кіру бетінің «ғарыш» сахнасы.

DashBackground — бұрынғы .d3-bg (үш бұлдыр дақ баяу жүзеді, төменде төбелер).
AuthScene      — бұрынғы _scene.html/_intro.html: қою жасыл фон, тор, жыпылықтаған жұлдыздар,
                 айналатын глобус, орбитадағы Sentinel-2 спутнигі және «Алқаптардың көміртегі есебі».
"""

from __future__ import annotations

import math
import random

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from .. import theme
from ..theme import AUTH, DASH, font

FPS_MS = 33  # ~30 кадр/с — фон үшін жеткілікті, процессорды аз жүктейді


class _Animated(QWidget):
    """Таймермен қайта салынатын фон. motion=False — қозғалыссыз (Баптаулар → Анимациялар)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self.motion = True
        self._timer.start(FPS_MS)

    def set_motion(self, on: bool) -> None:
        self.motion = on
        if on:
            self._timer.start(FPS_MS)
        else:
            self._timer.stop()
        self.update()

    def t(self) -> float:
        return self._clock.elapsed() / 1000.0 if self.motion else 0.0


# ───────────────────────── Басқару тақтасы ─────────────────────────

class DashBackground(_Animated):
    BLOBS = [  # (ені экранның үлесі, x, y, түс, кезең секундпен, фазасы)
        (0.46, -0.08, -0.12, DASH.blob_1, 26.0, 0.0),
        (0.38, 0.62, 0.30, DASH.blob_2, 32.0, 8.0),
        (0.30, 0.35, 0.78, DASH.blob_3, 38.0, 16.0),
    ]

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0, QColor("#f3b79b"))
        base.setColorAt(0.5, QColor(DASH.bg_base))
        base.setColorAt(1, QColor(DASH.bg_light))
        p.fillRect(self.rect(), base)
        t = self.t()
        for size, x, y, color, period, phase in self.BLOBS:
            r = size * w / 2
            a = 2 * math.pi * (t + phase) / period
            cx = (x * w) + r + math.sin(a) * w * 0.04
            cy = (y * h) + r + math.cos(a * 0.8) * h * 0.05
            g = QRadialGradient(QPointF(cx, cy), r * 1.15)
            c = QColor(color)
            c.setAlphaF(0.75)
            g.setColorAt(0, c)
            c2 = QColor(color)
            c2.setAlphaF(0.0)
            g.setColorAt(1, c2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), r * 1.15, r * 1.15)
        self._hills(p, w, h)
        # жұмсақ дән (noise орнына — жұқа жарық перде)
        veil = QLinearGradient(0, 0, 0, h)
        veil.setColorAt(0, theme.rgba(255, 246, 239, 0.10))
        veil.setColorAt(1, theme.rgba(255, 246, 239, 0.0))
        p.fillRect(self.rect(), veil)

    def _hills(self, p: QPainter, w: float, h: float) -> None:
        """Төменгі жақтағы далалық төбелер (бұрынғы .d3-bg__hills)."""
        for i, (alpha, lift) in enumerate(((0.18, 0.16), (0.24, 0.09))):
            path = QPainterPath(QPointF(0, h))
            steps = 6
            for s in range(steps + 1):
                x = w * s / steps
                y = h * (1 - lift) + math.sin(s * 1.3 + i * 2) * h * 0.03
                path.lineTo(QPointF(x, y))
            path.lineTo(QPointF(w, h))
            path.closeSubpath()
            p.fillPath(path, theme.rgba(169, 58, 40, alpha))


# ───────────────────────── Кіру беті ─────────────────────────

# Глобустағы құрлықтар (стильдендірілген, 0..1 координаттар — сайттағы SVG-ге ұқсас)
_LANDS = [
    [(0.18, 0.42), (0.30, 0.30), (0.46, 0.27), (0.60, 0.24), (0.74, 0.28), (0.86, 0.36), (0.88, 0.44),
     (0.76, 0.47), (0.64, 0.44), (0.52, 0.48), (0.40, 0.46), (0.28, 0.50)],
    [(0.10, 0.55), (0.20, 0.52), (0.24, 0.62), (0.20, 0.78), (0.14, 0.84), (0.10, 0.70)],
    [(0.46, 0.56), (0.56, 0.54), (0.58, 0.66), (0.52, 0.80), (0.46, 0.70)],
    [(0.64, 0.58), (0.70, 0.56), (0.72, 0.70), (0.66, 0.72)],
    [(0.74, 0.76), (0.86, 0.72), (0.88, 0.84), (0.78, 0.88)],
]


class AuthScene(_Animated):
    """Сол жақтағы сахна: глобус, спутник, жұлдыздар, тақырып."""

    def __init__(self, parent: QWidget | None = None, show_title: bool = True):
        super().__init__(parent)
        self.show_title = show_title
        rnd = random.Random(7)
        self._stars = [(rnd.random(), rnd.random(), rnd.uniform(0.6, 1.8), rnd.uniform(0, 6.28)) for _ in range(70)]
        self._sparks = [(rnd.uniform(0.1, 0.9), rnd.uniform(0.08, 0.7), rnd.uniform(0, 6.28)) for _ in range(5)]

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = self.t()
        self._backdrop(p, w, h)
        self._stars_layer(p, w, h, t)
        gx, gy, gr = w * 0.30, h * 0.56, min(w * 0.24, h * 0.30)
        self._globe(p, gx, gy, gr, t)
        self._satellite(p, gx, gy, gr, t)
        if self.show_title:
            self._title(p, w, h)

    @staticmethod
    def _backdrop(p: QPainter, w: float, h: float) -> None:
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(AUTH.bg_top))
        g.setColorAt(0.55, QColor(AUTH.bg_mid))
        g.setColorAt(1, QColor(AUTH.bg_bottom))
        p.fillRect(QRectF(0, 0, w, h), g)
        glow = QRadialGradient(QPointF(w * 0.3, h * 0.55), max(w, h) * 0.6)
        glow.setColorAt(0, theme.rgba(60, 130, 90, 0.25))
        glow.setColorAt(1, theme.rgba(60, 130, 90, 0.0))
        p.fillRect(QRectF(0, 0, w, h), glow)
        # сызықтық тор (бұрынғы фондағы толқынды сызықтар)
        p.setPen(QPen(theme.rgba(170, 220, 190, 0.05), 1))
        for i in range(1, 9):
            y = h * i / 9
            path = QPainterPath(QPointF(0, y))
            for s in range(1, 13):
                x = w * s / 12
                path.lineTo(QPointF(x, y + math.sin(s * 0.9 + i) * 6))
            p.drawPath(path)

    def _stars_layer(self, p: QPainter, w: float, h: float, t: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, r, ph in self._stars:
            a = 0.25 + 0.35 * (0.5 + 0.5 * math.sin(t * 1.4 + ph))
            p.setBrush(theme.rgba(220, 240, 228, a))
            p.drawEllipse(QPointF(x * w, y * h), r * 0.7, r * 0.7)
        for x, y, ph in self._sparks:  # алтын төрт бұрышты жұлдызшалар
            s = 4 + 2 * math.sin(t * 2 + ph)
            self._spark(p, QPointF(x * w, y * h), s, QColor(AUTH.gold))

    @staticmethod
    def _spark(p: QPainter, c: QPointF, s: float, color: QColor) -> None:
        path = QPainterPath(QPointF(c.x(), c.y() - s))
        path.quadTo(c, QPointF(c.x() + s, c.y()))
        path.quadTo(c, QPointF(c.x(), c.y() + s))
        path.quadTo(c, QPointF(c.x() - s, c.y()))
        path.quadTo(c, QPointF(c.x(), c.y() - s))
        p.fillPath(path, color)

    def _globe(self, p: QPainter, cx: float, cy: float, r: float, t: float) -> None:
        # сыртқы сақиналар
        for k, alpha in ((1.18, 0.10), (1.08, 0.16)):
            p.setPen(QPen(theme.rgba(170, 220, 190, alpha), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r * k, r * k)
        sphere = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.5)
        sphere.setColorAt(0, QColor("#4f8c68"))
        sphere.setColorAt(0.6, QColor("#2c5c44"))
        sphere.setColorAt(1, QColor("#173a2b"))
        p.setPen(QPen(theme.rgba(190, 240, 210, 0.35), 1.2))
        p.setBrush(QBrush(sphere))
        p.drawEllipse(QPointF(cx, cy), r, r)
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), r, r)
        p.save()
        p.setClipPath(clip)
        # меридиандар мен параллельдер (айналады)
        p.setPen(QPen(theme.rgba(200, 240, 215, 0.14), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        spin = (t * 0.08) % 1.0
        for i in range(6):
            phase = (i / 6 + spin) % 1.0
            rx = abs(math.cos(phase * math.pi)) * r
            p.drawEllipse(QPointF(cx, cy), rx, r)
        for lat in (-0.6, -0.3, 0.0, 0.3, 0.6):
            y = cy + lat * r
            half = math.sqrt(max(0.0, r * r - (lat * r) ** 2))
            p.drawLine(QPointF(cx - half, y), QPointF(cx + half, y))
        # құрлықтар баяу жылжиды
        shift = (t * 0.02) % 1.0
        for poly in _LANDS:
            for offset in (0.0, -1.0):
                path = QPainterPath()
                for j, (x, y) in enumerate(poly):
                    px = cx - r + (x + shift + offset) * 2 * r
                    py = cy - r + y * 2 * r
                    if j == 0:
                        path.moveTo(px, py)
                    else:
                        path.lineTo(px, py)
                path.closeSubpath()
                p.fillPath(path, theme.rgba(150, 205, 165, 0.78))
                p.setPen(QPen(theme.rgba(220, 250, 230, 0.35), 1))
                p.drawPath(path)
        p.restore()
        # Қазақстандағы пилоттық алқап: NDVI торы + алтын бұрыштар
        target = QRectF(cx - r * 0.12, cy - r * 0.42, r * 0.34, r * 0.26)
        cells = 5
        for i in range(cells):
            for j in range(cells):
                v = (i * 37 + j * 61) % 7 / 7
                c = QColor(theme.NDVI_RAMP[2 + int(v * 4)])
                c.setAlphaF(0.85)
                cw, ch = target.width() / cells, target.height() / cells
                p.fillRect(QRectF(target.left() + i * cw, target.top() + j * ch, cw - 1, ch - 1), c)
        self._corners(p, target.adjusted(-6, -6, 6, 6), QColor(AUTH.gold), 8)

    @staticmethod
    def _corners(p: QPainter, r: QRectF, color: QColor, size: float) -> None:
        pen = QPen(color, 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for (x, y, dx, dy) in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                               (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * size, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * size))

    def _satellite(self, p: QPainter, cx: float, cy: float, r: float, t: float) -> None:
        orx, ory = r * 1.55, r * 0.62
        ocx, ocy = cx + r * 0.25, cy - r * 1.05
        pen = QPen(theme.rgba(190, 235, 205, 0.28), 1.2, Qt.PenStyle.DashLine)
        pen.setDashPattern([2, 5])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(ocx, ocy), orx, ory)
        a = t * 0.35
        sx, sy = ocx + math.cos(a) * orx, ocy + math.sin(a) * ory
        # көру сәулесі глобусқа
        beam = QPainterPath(QPointF(sx, sy))
        beam.lineTo(QPointF(cx - r * 0.1, cy - r * 0.38))
        beam.lineTo(QPointF(cx + r * 0.25, cy - r * 0.38))
        beam.closeSubpath()
        p.fillPath(beam, theme.rgba(242, 196, 106, 0.06))
        p.save()
        p.translate(sx, sy)
        # күн панельдері
        for side in (-1, 1):
            panel = QRectF(-26 if side < 0 else 12, -6, 14, 12)
            p.setPen(QPen(QColor("#6b4c12"), 1))
            p.setBrush(QColor(AUTH.gold))
            p.drawRoundedRect(panel, 2, 2)
            p.setPen(QPen(theme.rgba(80, 55, 10, 0.6), 1))
            for k in range(1, 3):
                x = panel.left() + panel.width() * k / 3
                p.drawLine(QPointF(x, panel.top()), QPointF(x, panel.bottom()))
        body = QRectF(-9, -9, 18, 18)
        p.setPen(QPen(QColor(AUTH.cream), 1.2))
        p.setBrush(QColor("#1d3d2e"))
        p.drawRoundedRect(body, 4, 4)
        p.setPen(QPen(QColor(AUTH.cream), 1))
        p.drawLine(QPointF(-4, -2), QPointF(4, -2))
        p.drawLine(QPointF(-4, 2), QPointF(4, 2))
        p.setPen(QPen(QColor(AUTH.gold), 2))
        p.setBrush(QColor("#1d3d2e"))
        p.drawEllipse(QPointF(0, 15), 4, 4)
        p.restore()
        # белгі
        p.setFont(font(9.5, 600, "mono", spacing=1.6))
        text = "SENTINEL-2"
        fm_w = 78
        tag = QRectF(sx - fm_w / 2, sy + 26, fm_w, 18)
        p.setPen(QPen(theme.rgba(244, 241, 234, 0.25), 1))
        p.setBrush(theme.rgba(8, 28, 21, 0.6))
        p.drawRoundedRect(tag, 4, 4)
        p.setPen(theme.rgba(244, 241, 234, 0.7))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _title(p: QPainter, w: float, h: float) -> None:
        x, y = 56, h - 150
        p.fillRect(QRectF(x, y, 36, 3), QColor(AUTH.gold))
        p.setPen(QColor(AUTH.cream))
        p.setFont(font(min(48, max(30, w * 0.045)), 700, "display"))
        p.drawText(QRectF(x, y + 16, w - x - 20, 130), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                   "Алқаптардың\nкөміртегі есебі")
