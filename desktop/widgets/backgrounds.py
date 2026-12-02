"""Фондар: басқару тақтасының жылжымалы дақтары және кіру бетінің «ғарыш» сахнасы.

DashBackground — бұрынғы .d3-bg (үш бұлдыр дақ баяу жүзеді, төменде төбелер).
AuthScene      — бұрынғы _scene.html/_intro.html: қою жасыл фон, тор, жыпылықтаған жұлдыздар,
                 айналатын глобус, орбитадағы Sentinel-2 спутнигі және «Алқаптардың көміртегі есебі».
"""

from __future__ import annotations

import math
import random

from PyQt6.QtCore import QByteArray, QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtSvg import QSvgRenderer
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

# Бұрынғы сайттағы (_intro.html) глобус пен спутниктің SVG-сі — сол сурет өзгеріссіз қолданылады.
# Жер: 400×400 өлшемде, радиусы 182; құрлықтар мен өзен сызықтары (меридиан торын QPainter салады).
EARTH_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" width="400" height="400">
<defs><radialGradient id="g" cx="38%" cy="32%" r="75%">
<stop offset="0" stop-color="#4F7F5E"/><stop offset=".6" stop-color="#2F5A43"/><stop offset="1" stop-color="#1B3A2C"/>
</radialGradient></defs>
<circle cx="200" cy="200" r="182" fill="url(#g)"/>
<g fill="#6E9F78" stroke="#8FBF97" stroke-width="1.2" stroke-linejoin="round">
<path d="M40 120 L88 92 118 104 150 78 182 90 214 66 248 82 286 74 320 96 352 104 380 132 362 152 330 150 306 176 276 170 254 190 236 176 210 186 188 172 164 182 132 166 104 172 78 154 52 150Z"/>
<path d="M206 188 L242 192 236 232 220 262 208 236 198 208Z"/>
<path d="M268 194 L298 204 308 234 290 256 274 238Z"/>
<path d="M30 178 L86 182 104 218 96 264 76 306 58 284 44 246 26 212Z"/>
<path d="M300 292 L348 286 360 312 334 334 306 322Z"/>
</g>
<g stroke="#1F402E" stroke-opacity=".55" stroke-width="1" fill="none">
<path d="M120 120 C150 112 190 124 230 112"/><path d="M140 140 C170 134 210 146 260 134"/>
<path d="M100 150 C140 146 180 156 220 150"/>
</g></svg>"""

SATELLITE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 200" width="340" height="200">
<g stroke="#E0A93B" stroke-width="5" stroke-linejoin="round">
<rect x="6" y="30" width="112" height="70" rx="6" fill="#B8862C"/>
<rect x="222" y="30" width="112" height="70" rx="6" fill="#B8862C"/>
</g><g fill="#5A4316">
<rect x="16" y="40" width="28" height="50" rx="2"/><rect x="48" y="40" width="28" height="50" rx="2"/>
<rect x="80" y="40" width="28" height="50" rx="2"/><rect x="232" y="40" width="28" height="50" rx="2"/>
<rect x="264" y="40" width="28" height="50" rx="2"/><rect x="296" y="40" width="28" height="50" rx="2"/>
</g>
<rect x="126" y="8" width="88" height="96" rx="14" fill="#0F2E24" stroke="#DCE5E0" stroke-width="9"/>
<path d="M150 46h40M150 62h40" stroke="#5FA97F" stroke-width="5" stroke-linecap="round"/>
<rect x="163" y="104" width="14" height="30" fill="#DCE5E0"/>
<circle cx="170" cy="160" r="30" fill="#0F2E24" stroke="#E0A93B" stroke-width="8"/>
<circle cx="170" cy="160" r="15" fill="#7FAF9A" stroke="#DCE5E0" stroke-width="3"/>
<circle cx="164" cy="154" r="4" fill="#F4F1EA" opacity=".8"/></svg>"""

EARTH_R = 182.0                  # SVG-дегі Жер радиусы
KZ_TARGET = (184, 94, 246, 146)  # Қазақстан тұсындағы нысана (SVG координаттары)
PARCEL_LEVELS = 6                # NDVI деңгейлері (0 — жалаңаш топырақ, 5 — қалың өсімдік)
PARCEL_COLORS = ["#8a6a4a", "#b58f5e", "#d8c98a", "#a9cf7a", "#5fae58", "#2f8a3c"]


def parcel_cells() -> list[int]:
    """Пилоттық алқаптың 6×6 NDVI ұяшықтары (бұрынғы сайттағы формула)."""
    cells = []
    for r in range(6):
        for c in range(6):
            base = 0.8 if c < 3 else (0.15 if r > 3 else 0.5)
            noise = ((c * 37 + r * 61) % 7) / 7 * 0.3 - 0.15
            cells.append(int(min(max(base + noise, 0.0), 0.999) * PARCEL_LEVELS))
    return cells


class AuthScene(_Animated):
    """Сол жақтағы сахна: глобус, спутник, жұлдыздар, тақырып."""

    def __init__(self, parent: QWidget | None = None, show_title: bool = True):
        super().__init__(parent)
        self.show_title = show_title
        rnd = random.Random(7)
        self._stars = [(rnd.random(), rnd.random(), rnd.uniform(0.6, 1.8), rnd.uniform(0, 6.28)) for _ in range(70)]
        self._sparks = [(rnd.uniform(0.1, 0.9), rnd.uniform(0.08, 0.7), rnd.uniform(0, 6.28)) for _ in range(6)]
        self._earth = QSvgRenderer(QByteArray(EARTH_SVG.encode()))
        self._sat = QSvgRenderer(QByteArray(SATELLITE_SVG.encode()))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = self.t()
        self._backdrop(p, w, h)
        self._stars_layer(p, w, h, t)
        gx, gy, gr = w * 0.30, h * 0.55, min(w * 0.22, h * 0.29)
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
        k = r / EARTH_R  # SVG → экран масштабы
        for ring, alpha, width in ((198, 0.10, 2), (190, 0.16, 1)):  # сыртқы жұқа сақиналар
            p.setPen(QPen(theme.rgba(143, 214, 176, alpha), width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), ring * k, ring * k)
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), r, r)
        p.save()
        p.setClipPath(clip)
        self._earth.render(p, QRectF(cx - 200 * k, cy - 200 * k, 400 * k, 400 * k))
        p.setPen(QPen(theme.rgba(244, 241, 234, 0.10), 1))  # меридиандар баяу айналады
        p.setBrush(Qt.BrushStyle.NoBrush)
        spin = (t * 0.04) % 1.0
        for i in range(4):
            phase = (i / 4 + spin) % 1.0
            p.drawEllipse(QPointF(cx, cy), abs(math.cos(phase * math.pi)) * r, r)
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        for ry in (70, 132):
            p.drawEllipse(QPointF(cx, cy), r, ry * k)
        p.restore()
        self._target(p, cx, cy, k, t)

    def _target(self, p: QPainter, cx: float, cy: float, k: float, t: float) -> None:
        """Қазақстан тұсындағы пилоттық алқап: NDVI торы және алтын бұрыштар (жайлап «тыныстайды»)."""
        x0, y0, x1, y1 = KZ_TARGET
        rect = QRectF(cx + (x0 - 200) * k, cy + (y0 - 200) * k, (x1 - x0) * k, (y1 - y0) * k)
        grid = rect.adjusted(rect.width() * 0.14, rect.height() * 0.14, -rect.width() * 0.14, -rect.height() * 0.14)
        cw, ch = grid.width() / 6, grid.height() / 6
        for i, level in enumerate(parcel_cells()):
            c = QColor(PARCEL_COLORS[level])
            c.setAlphaF(0.92)
            p.fillRect(QRectF(grid.left() + (i % 6) * cw, grid.top() + (i // 6) * ch, cw - 0.8, ch - 0.8), c)
        pulse = 1.0 + 0.04 * math.sin(t * 2.2)
        frame = QRectF(rect.center().x() - rect.width() * pulse / 2, rect.center().y() - rect.height() * pulse / 2,
                       rect.width() * pulse, rect.height() * pulse)
        self._corners(p, frame, QColor(AUTH.gold), max(6.0, rect.width() * 0.16))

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
        orx, ory = r * 1.62, r * 0.80                    # бұрынғы .intro__orbit эллипсі (600×300)
        ocx, ocy = cx + r * 0.10, cy - r * 0.95
        pen = QPen(theme.rgba(244, 241, 234, 0.22), 1.5, Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([2, 4.6])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(ocx, ocy), orx, ory)
        a = -0.35 + math.sin(t * 0.18) * 0.55              # орбитаның жоғарғы оң бөлігінде жүзеді
        sx, sy = ocx + math.cos(a) * orx, ocy + math.sin(a) * ory
        k = r / EARTH_R
        tx = cx + ((KZ_TARGET[0] + KZ_TARGET[2]) / 2 - 200) * k
        ty = cy + ((KZ_TARGET[1] + KZ_TARGET[3]) / 2 - 200) * k
        beam = QPainterPath(QPointF(sx, sy + 10))           # спутниктен алқапқа түскен жарық
        beam.lineTo(QPointF(tx - 26 * k, ty))
        beam.lineTo(QPointF(tx + 26 * k, ty))
        beam.closeSubpath()
        p.fillPath(beam, theme.rgba(242, 196, 106, 0.07))
        w = max(60.0, r * 0.38)
        h = w * 200 / 340
        self._sat.render(p, QRectF(sx - w / 2, sy - h / 2, w, h))
        p.setFont(font(10, 600, "mono", spacing=1.8))
        tag = QRectF(sx - 46, sy + h / 2 + 8, 92, 20)
        p.setPen(QPen(theme.rgba(244, 241, 234, 0.25), 1))
        p.setBrush(theme.rgba(8, 28, 21, 0.6))
        p.drawRoundedRect(tag, 5, 5)
        p.setPen(theme.rgba(244, 241, 234, 0.78))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, "SENTINEL-2")

    @staticmethod
    def _title(p: QPainter, w: float, h: float) -> None:
        x, y = 56, h - 150
        p.fillRect(QRectF(x, y, 36, 3), QColor(AUTH.gold))
        p.setPen(QColor(AUTH.cream))
        p.setFont(font(min(48, max(30, w * 0.045)), 700, "display"))
        p.drawText(QRectF(x, y + 16, w - x - 20, 130), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                   "Алқаптардың\nкөміртегі есебі")
