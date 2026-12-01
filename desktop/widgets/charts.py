"""Графиктер (QPainter): сызықтық график, дөңгелек диаграмма, сақина, спарклайн, табыс жолағы.

Бұрынғы dash3.js-тегі SVG графиктердің Python нұсқасы:
  LineChart    — «Көміртегі жинақталуы» (өлшенген — саз-қызыл, RothC болжамы — қара үзік сызық),
                 тінтуір үстінде мәні бар нүкте мен tooltip, пайда болғанда сызық біртіндеп сызылады.
  DonutChart   — «Учаскелер бойынша»: бөлікті таңдағанда ортасындағы сан өзгереді.
  ProgressRing — Hero картасындағы 68% сақина және оның айналасындағы орбита иконкалары.
  Sparkline    — KPI карточкаларының төменгі оң жағындағы кішкентай сызық.
  IncomeBar    — фермер 75% / платформа 25% жолағы.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .. import theme
from ..formatting import group
from ..theme import DASH, font
from .icons import draw_icon


def _smooth_path(points: list[QPointF], tension: float = 0.18) -> QPainterPath:
    """Нүктелер арқылы жұмсақ (Catmull-Rom → Bezier) қисық."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1, p2 = points[i], points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        c1 = QPointF(p1.x() + (p2.x() - p0.x()) * tension, p1.y() + (p2.y() - p0.y()) * tension)
        c2 = QPointF(p2.x() - (p3.x() - p1.x()) * tension, p2.y() - (p3.y() - p1.y()) * tension)
        path.cubicTo(c1, c2, p2)
    return path


def nice_max(value: float, ticks: int = 4) -> tuple[float, float]:
    """Ось шегі мен қадамы: 543 → (600, 200), 31 → (40, 10)."""
    if value <= 0:
        return 1.0, 0.25
    raw = value / ticks
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step >= raw:
            break
    top = math.ceil(value / step) * step
    return top, step


class _Reveal(QWidget):
    """Пайда болғанда 0→1 өсетін прогресі бар виджет."""

    def __init__(self, parent: QWidget | None = None, duration: int = 1100):
        super().__init__(parent)
        self.progress = 1.0
        self.animated = True
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    def _step(self, v) -> None:
        self.progress = float(v)
        self.update()

    def replay(self) -> None:
        if not self.animated:
            self.progress = 1.0
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()


# ───────────────────────── Сызықтық график ─────────────────────────

@dataclass
class SeriesPoint:
    label: str
    measured: float
    forecast: float


class LineChart(_Reveal):
    def __init__(self, parent: QWidget | None = None, height: int = 250):
        super().__init__(parent)
        self.points: list[SeriesPoint] = []
        self.hover: int | None = None
        self.setMinimumHeight(height)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, series: list[dict], animate: bool = True) -> None:
        self.points = [SeriesPoint(s["label"], float(s["measured"]), float(s["forecast"])) for s in series]
        self.hover = None
        if animate:
            self.replay()
        else:
            self.progress = 1.0
            self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(44, 14, max(10, self.width() - 60), max(10, self.height() - 46))

    def _xy(self, i: int, value: float, top: float, r: QRectF) -> QPointF:
        n = max(1, len(self.points) - 1)
        return QPointF(r.left() + r.width() * i / n, r.bottom() - r.height() * (value / top))

    def paintEvent(self, _event) -> None:
        if not self.points:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot_rect()
        top, step = nice_max(max(max(s.measured, s.forecast) for s in self.points) * 1.05)
        # тор және ось жазулары
        p.setFont(font(10.5, 500))
        v = 0.0
        while v <= top + 1e-6:
            y = r.bottom() - r.height() * v / top
            p.setPen(QPen(theme.rgba(42, 26, 20, 0.08), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(theme.INK_3)
            p.drawText(QRectF(0, y - 8, r.left() - 8, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       group(v))
            v += step
        for i, s in enumerate(self.points):
            x = self._xy(i, 0, top, r).x()
            p.setPen(theme.INK_3)
            p.drawText(QRectF(x - 24, r.bottom() + 8, 48, 16), Qt.AlignmentFlag.AlignCenter, s.label)
        measured = [self._xy(i, s.measured, top, r) for i, s in enumerate(self.points)]
        forecast = [self._xy(i, s.forecast, top, r) for i, s in enumerate(self.points)]
        p.save()
        p.setClipRect(QRectF(0, 0, r.left() + r.width() * self.progress + 2, self.height()))
        # өлшенген мәннің астындағы градиент аймақ
        area = _smooth_path(measured)
        area.lineTo(QPointF(measured[-1].x(), r.bottom()))
        area.lineTo(QPointF(measured[0].x(), r.bottom()))
        area.closeSubpath()
        fill = QLinearGradient(0, r.top(), 0, r.bottom())
        fill.setColorAt(0, theme.rgba(212, 85, 60, 0.30))
        fill.setColorAt(1, theme.rgba(212, 85, 60, 0.0))
        p.fillPath(area, QBrush(fill))
        dash = QPen(QColor(DASH.ink), 1.6, Qt.PenStyle.DashLine)
        dash.setDashPattern([3, 3])
        p.setPen(dash)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_smooth_path(forecast))
        line = QPen(QColor(DASH.clay), 2.6)
        line.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(line)
        p.drawPath(_smooth_path(measured))
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(QColor(DASH.clay))
        for pt in measured:
            p.drawEllipse(pt, 3.6, 3.6)
        p.restore()
        if self.hover is not None and self.progress >= 1.0:
            self._draw_hover(p, r, measured[self.hover], forecast[self.hover], self.points[self.hover])

    def _draw_hover(self, p: QPainter, r: QRectF, m: QPointF, f: QPointF, s: SeriesPoint) -> None:
        p.setPen(QPen(theme.rgba(42, 26, 20, 0.25), 1))
        p.drawLine(QPointF(m.x(), r.top()), QPointF(m.x(), r.bottom()))
        p.setPen(QPen(QColor("#ffffff"), 2.5))
        p.setBrush(QColor(DASH.clay))
        p.drawEllipse(m, 6, 6)
        p.setBrush(QColor(DASH.ink))
        p.drawEllipse(f, 4, 4)
        lines = [s.label, f"Өлшенген: {group(s.measured)} т", f"RothC: {group(s.forecast)} т"]
        p.setFont(font(11.5, 600))
        fm = QFontMetricsF(p.font())
        w = max(fm.horizontalAdvance(t) for t in lines) + 22
        h = len(lines) * 18 + 12
        x = min(max(r.left(), m.x() - w / 2), r.right() - w)
        y = max(0, min(m.y(), f.y()) - h - 14)
        box = QRectF(x, y, w, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(DASH.ink))
        p.drawRoundedRect(box, 10, 10)
        for i, t in enumerate(lines):
            p.setPen(QColor(DASH.cream) if i else theme.rgba(255, 246, 239, 0.6))
            p.drawText(QRectF(box.left() + 11, box.top() + 6 + i * 18, w, 18), Qt.AlignmentFlag.AlignVCenter, t)

    def mouseMoveEvent(self, event) -> None:
        if not self.points:
            return
        r = self._plot_rect()
        n = max(1, len(self.points) - 1)
        i = round((event.position().x() - r.left()) / r.width() * n)
        i = min(max(i, 0), len(self.points) - 1)
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, _event) -> None:
        self.hover = None
        self.update()


# ───────────────────────── Дөңгелек диаграмма ─────────────────────────

DONUT_COLORS = [DASH.clay, "#f0a58a", DASH.ink, DASH.gold, DASH.mint, DASH.sky]


class DonutChart(_Reveal):
    selected = pyqtSignal(int)  # -1 — барлығы

    def __init__(self, parent: QWidget | None = None, size: int = 210):
        super().__init__(parent)
        self.items: list[tuple[str, float]] = []
        self.active = -1
        self._hover = -1
        self.setMinimumSize(size, size)
        self.setMouseTracking(True)

    def set_data(self, items: list[tuple[str, float]]) -> None:
        self.items = items
        self.active = -1
        self.replay()

    def total(self) -> float:
        return sum(v for _, v in self.items) or 1.0

    def _ring(self) -> QRectF:
        s = min(self.width(), self.height()) - 16
        return QRectF((self.width() - s) / 2, (self.height() - s) / 2, s, s)

    def paintEvent(self, _event) -> None:
        if not self.items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._ring()
        thick = r.width() * 0.13
        start = 90.0
        total = self.total()
        gap = 2.0
        for i, (_, v) in enumerate(self.items):
            span = 360.0 * v / total * self.progress
            pen = QPen(QColor(DONUT_COLORS[i % len(DONUT_COLORS)]), thick + (6 if i in (self.active, self._hover) else 0))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap if span > 8 else Qt.PenCapStyle.FlatCap)
            if self.active not in (-1, i):
                c = pen.color()
                c.setAlphaF(0.35)
                pen.setColor(c)
            p.setPen(pen)
            inner = r.adjusted(thick / 2 + 4, thick / 2 + 4, -thick / 2 - 4, -thick / 2 - 4)
            p.drawArc(inner, round((start - gap) * 16), round(-(span - gap * 2) * 16))
            start -= span

    def _index_at(self, pos: QPointF) -> int:
        r = self._ring()
        c = r.center()
        dx, dy = pos.x() - c.x(), c.y() - pos.y()
        dist = math.hypot(dx, dy)
        if dist < r.width() * 0.30 or dist > r.width() * 0.55:
            return -1
        ang = (90 - math.degrees(math.atan2(dy, dx))) % 360
        acc = 0.0
        total = self.total()
        for i, (_, v) in enumerate(self.items):
            acc += 360 * v / total
            if ang <= acc:
                return i
        return -1

    def mouseMoveEvent(self, event) -> None:
        i = self._index_at(event.position())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        i = self._index_at(event.position())
        self.select(-1 if i == self.active else i)

    def select(self, i: int) -> None:
        self.active = i
        self.update()
        self.selected.emit(i)


# ───────────────────────── Сақина (68%) және орбита ─────────────────────────

class ProgressRing(_Reveal):
    ORBIT = ["satellite", "leaf", "drop", "flask", "cloud", "sprout"]

    def __init__(self, percent: float, parent: QWidget | None = None, size: int = 210):
        super().__init__(parent, duration=1400)
        self.percent = percent
        self.setFixedSize(size, size)
        self._spin = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._rotate)
        self._timer.start(40)

    def set_motion(self, on: bool) -> None:
        self.animated = on
        if on:
            self._timer.start(40)
        else:
            self._timer.stop()

    def _rotate(self) -> None:
        self._spin = (self._spin + 0.25) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        orbit_r = self.width() / 2 - 20
        ring_r = orbit_r * 0.58
        # орбита шеңбері
        pen = QPen(theme.rgba(255, 246, 239, 0.22), 1, Qt.PenStyle.DashLine)
        pen.setDashPattern([2, 4])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, orbit_r, orbit_r)
        # айналадағы иконкалар
        for i, name in enumerate(self.ORBIT):
            a = math.radians(self._spin + i * 60 - 90)
            pos = QPointF(c.x() + math.cos(a) * orbit_r, c.y() + math.sin(a) * orbit_r)
            p.setPen(QPen(theme.rgba(255, 255, 255, 0.55), 1))
            p.setBrush(theme.rgba(255, 249, 245, 0.92))
            p.drawEllipse(pos, 16, 16)
            draw_icon(p, name, QRectF(pos.x() - 8, pos.y() - 8, 16, 16), DASH.clay_deep)
        # сақина
        rect = QRectF(c.x() - ring_r, c.y() - ring_r, ring_r * 2, ring_r * 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.25), 11))
        p.drawEllipse(rect)
        bar = QPen(QColor("#ffffff"), 11)
        bar.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(bar)
        p.drawArc(rect, 90 * 16, round(-360 * 16 * self.percent / 100 * self.progress))
        p.setPen(QColor("#ffffff"))
        p.setFont(font(30, 700))
        value = round(self.percent * self.progress)
        p.drawText(QRectF(rect.left(), c.y() - 26, rect.width(), 36), Qt.AlignmentFlag.AlignCenter, f"{value}%")
        p.setPen(theme.rgba(255, 246, 239, 0.8))
        p.setFont(font(11.5, 500))
        p.drawText(QRectF(rect.left(), c.y() + 10, rect.width(), 18), Qt.AlignmentFlag.AlignCenter, "орындалды")


# ───────────────────────── Спарклайн ─────────────────────────

class Sparkline(_Reveal):
    def __init__(self, values: list[float], color: str = DASH.clay, parent: QWidget | None = None):
        super().__init__(parent, duration=1300)
        self.values = values
        self.color = QColor(color)
        self.setFixedSize(96, 34)

    def paintEvent(self, _event) -> None:
        if len(self.values) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lo, hi = min(self.values), max(self.values)
        span = (hi - lo) or 1
        w, h = self.width() - 4, self.height() - 6
        pts = [QPointF(2 + w * i / (len(self.values) - 1), 3 + h * (1 - (v - lo) / span))
               for i, v in enumerate(self.values)]
        p.setClipRect(QRectF(0, 0, self.width() * self.progress, self.height()))
        pen = QPen(self.color, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        p.drawPath(path)


# ───────────────────────── Табыс жолағы (75 / 25) ─────────────────────────

class IncomeBar(_Reveal):
    def __init__(self, farmer_share: float = 0.75, parent: QWidget | None = None):
        super().__init__(parent)
        self.share = farmer_share
        self.setFixedHeight(14)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        gap = 6
        fw = (r.width() - gap) * self.share * self.progress
        pw = (r.width() - gap) * (1 - self.share) * self.progress
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(DASH.clay))
        p.drawRoundedRect(QRectF(0, 0, fw, r.height()), 7, 7)
        p.setBrush(QColor(DASH.ink))
        p.drawRoundedRect(QRectF(r.width() - pw, 0, pw, r.height()), 7, 7)


class NdviLegend(QWidget):
    """Карта астындағы «0 · жалаңаш жер ▬▬▬ 0,9 · қалың өсімдік» шкаласы."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(10)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), 0)
        for i, c in enumerate(theme.NDVI_RAMP):
            g.setColorAt(i / (len(theme.NDVI_RAMP) - 1), QColor(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(self.rect()), 5, 5)


def show_tooltip(widget: QWidget, text: str) -> None:
    QToolTip.showText(widget.mapToGlobal(widget.rect().center()), text, widget)
