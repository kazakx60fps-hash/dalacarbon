"""Күнтізбе: апта жолағы (Шолу), ай торы (Кесте) және оқиғалар тізімі.

Оқиғалар серверден келеді: {"2026-12-01": [{"kind": "meet", "time": "10:00", "title": "...", "place": "..."}]}.
"""

from __future__ import annotations

import calendar as pycal
from datetime import date, timedelta

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import theme
from ..formatting import WEEKDAYS_SHORT
from ..theme import DASH, EVENT_COLORS, font
from .base import clear_layout, label
from .icons import icon_pixmap

Events = dict[str, list[dict]]


class _DayCell(QWidget):
    clicked = pyqtSignal(date)

    def __init__(self, day: date, small: str, events: int, today: bool, parent: QWidget | None = None,
                 compact: bool = False):
        super().__init__(parent)
        self.day, self.small, self.events, self.today = day, small, events, today
        self.selected = today
        self.compact = compact
        self.hover = False
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumSize(40 if compact else 44, 58 if compact else 54)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def enterEvent(self, _e) -> None:
        self.hover = True
        self.update()

    def leaveEvent(self, _e) -> None:
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.day)

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.day)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.compact:
            self._paint_week(p, r)
        else:
            self._paint_month(p, r)

    def _paint_week(self, p: QPainter, r: QRectF) -> None:
        if self.selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(DASH.clay))
            p.drawRoundedRect(r, 12, 12)
        elif self.hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.rgba(255, 255, 255, 0.55))
            p.drawRoundedRect(r, 12, 12)
        p.setPen(theme.rgba(255, 246, 239, 0.8) if self.selected else theme.INK_3)
        p.setFont(font(10.5, 600))
        p.drawText(QRectF(r.left(), r.top() + 6, r.width(), 16), Qt.AlignmentFlag.AlignCenter, self.small)
        p.setPen(QColor("#ffffff") if self.selected else QColor(DASH.ink))
        p.setFont(font(15, 700))
        p.drawText(QRectF(r.left(), r.top() + 22, r.width(), 22), Qt.AlignmentFlag.AlignCenter, str(self.day.day))
        if self.events and not self.selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(DASH.clay))
            p.drawEllipse(QRectF(r.center().x() - 2, r.bottom() - 7, 4, 4))

    def _paint_month(self, p: QPainter, r: QRectF) -> None:
        if self.selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(DASH.clay))
        else:
            p.setPen(QPen(theme.rgba(255, 255, 255, 0.7), 1))
            p.setBrush(theme.rgba(255, 255, 255, 0.62 if self.hover else 0.42))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QColor("#ffffff") if self.selected else QColor(DASH.ink))
        p.setFont(font(13, 700 if self.today else 600))
        p.drawText(QRectF(r.left() + 10, r.top() + 8, r.width(), 18), Qt.AlignmentFlag.AlignLeft, str(self.day.day))
        for i in range(min(self.events, 3)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff") if self.selected else QColor(DASH.clay))
            p.drawEllipse(QRectF(r.left() + 11 + i * 7, r.top() + 30, 4.5, 4.5))


class WeekStrip(QWidget):
    """Осы аптаның жеті күні (Дс…Жк). Күнді таңдағанда day_selected сигналы."""

    day_selected = pyqtSignal(date)

    def __init__(self, today: date, events: Events, parent: QWidget | None = None):
        super().__init__(parent)
        self.today = today
        self.cells: list[_DayCell] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        monday = today - timedelta(days=today.weekday())
        for i in range(7):
            d = monday + timedelta(days=i)
            cell = _DayCell(d, WEEKDAYS_SHORT[i], len(events.get(d.isoformat(), [])), d == today, compact=True)
            cell.clicked.connect(self.select)
            self.cells.append(cell)
            lay.addWidget(cell)

    def select(self, day: date) -> None:
        for c in self.cells:
            c.selected = c.day == day
            c.update()
        self.day_selected.emit(day)


class MonthGrid(QWidget):
    day_selected = pyqtSignal(date)

    def __init__(self, today: date, events: Events, parent: QWidget | None = None):
        super().__init__(parent)
        self.today = today
        self.events = events
        self.cells: list[_DayCell] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(6)
        for wd in WEEKDAYS_SHORT:
            lb = label(wd, "faint")
            lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            head.addWidget(lb, 1)
        outer.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setSpacing(6)
        outer.addLayout(self.grid)
        self._build()

    def _build(self) -> None:
        clear_layout(self.grid)
        self.cells.clear()
        weeks = pycal.Calendar(firstweekday=0).monthdatescalendar(self.today.year, self.today.month)
        for row, week in enumerate(weeks):
            for col, d in enumerate(week):
                if d.month != self.today.month:
                    spacer = QWidget()
                    spacer.setMinimumHeight(54)
                    self.grid.addWidget(spacer, row, col)
                    continue
                cell = _DayCell(d, "", len(self.events.get(d.isoformat(), [])), d == self.today)
                cell.clicked.connect(self.select)
                self.cells.append(cell)
                self.grid.addWidget(cell, row, col)

    def select(self, day: date) -> None:
        for c in self.cells:
            c.selected = c.day == day
            c.update()
        self.day_selected.emit(day)


class EventRow(QWidget):
    """«10:00 | Верификатормен қоңырау · 📍 Verra VVB» — түрлі-түсті сызықшамен."""

    def __init__(self, event: dict, big: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.color = QColor(EVENT_COLORS.get(event.get("kind", ""), DASH.clay))
        self.big = big
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(14)
        t = QLabel(event.get("time", ""))
        t.setFont(font(13, 600, "mono"))
        t.setStyleSheet(f"color: {DASH.ink}; background: transparent;")
        t.setFixedWidth(46)
        lay.addWidget(t)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(event.get("title", ""))
        title.setFont(font(13.5 if big else 13, 700))
        title.setStyleSheet(f"color: {DASH.ink}; background: transparent;")
        title.setWordWrap(True)
        place = QHBoxLayout()
        place.setSpacing(4)
        pin = QLabel()
        pin.setPixmap(icon_pixmap("pin", theme.INK_3, 12))
        pl = label(event.get("place", ""), "faint")
        place.addWidget(pin)
        place.addWidget(pl)
        place.addStretch(1)
        text.addWidget(title)
        text.addLayout(place)
        lay.addLayout(text, 1)
        self._t_width = 46 + 14 + 14

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.75), 1))
        p.setBrush(theme.rgba(255, 255, 255, 0.58))
        p.drawRoundedRect(r, 14, 14)
        x = r.left() + self._t_width - 7
        pen = QPen(self.color, 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(int(x), int(r.top() + 12), int(x), int(r.bottom() - 12))


class EventList(QWidget):
    def __init__(self, big: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.big = big
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)

    def set_events(self, events: list[dict]) -> None:
        clear_layout(self.lay)
        if not events:
            empty = label("Бұл күні жоспар жоқ", "muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(60)
            self.lay.addWidget(empty)
            return
        for e in events:
            self.lay.addWidget(EventRow(e, self.big))
