"""«Дала көмекшісі» — ИИ чат панелі (бұрынғы assistant.js + .ai-panel).

Оң жақ төменгі бұрышта ашылатын панель: сәлемдесу, дайын сұрақтар, жауаптағы **қалың** мәтін мен
тізімдер, қолданылған деректер белгілері («Алқаптар», «Кесте»…), «жазып жатыр» анимациясы.
Сұрақтар серверге (`/api/v1/assistant`) жіберіледі, сервер Google Gemini-мен сөйлеседі — кілт қосымшада жоқ.
Әңгіме тек осы сеанс жадында сақталады (соңғы 30 хабар).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import markdown, theme
from ..api import ApiError, run_async
from ..theme import DASH
from ..widgets.base import IconButton, clear_bg, clear_layout, label, shadow, styled_label
from ..widgets.icons import icon, icon_pixmap

if TYPE_CHECKING:
    from .dashboard import DashboardWindow

TOOL_LABELS = {
    "get_overview": "Шолу", "list_parcels": "Алқаптар", "estimate_carbon": "Есептеу",
    "get_monthly_sequestration": "Талдау", "get_schedule": "Кесте", "get_messages": "Хабарлар",
    "get_ndvi_map_info": "NDVI картасы",
}
SUGGESTIONS = ["Алқаптарым жылына қанша табыс әкеледі?", "300 га алқапқа көміртегі есебін шығар",
               "Бүгін қандай жұмыстар бар?", "Топырақтағы көміртегін қалай арттырамын?"]
MAX_KEEP = 30
MAX_CHARS = 2000
PANEL_W, PANEL_H = 420, 600


class Bubble(QFrame):
    """Бір хабар: пайдаланушыныкі — оң жақта саз-қызыл, көмекшінікі — сол жақта ақ."""

    def __init__(self, role: str, text: str, tools: list[str] | None = None):
        super().__init__()
        self.role = role
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)
        body = QLabel()
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        color = "#ffffff" if role == "user" else DASH.ink
        html_text = markdown.plain(text) if role == "user" else markdown.to_html(text)
        body.setText(f'<div style="color:{color}; font-size:13.5px; line-height:140%;">{html_text}</div>')
        lay.addWidget(body)
        names = list(dict.fromkeys(TOOL_LABELS[t] for t in tools or [] if t in TOOL_LABELS))
        if names:
            row = QHBoxLayout()
            row.setSpacing(5)
            for n in names:
                chip = QLabel(n)
                chip.setStyleSheet("background: rgba(212, 85, 60, 26); color: #a93a28; border-radius: 8px;"
                                   " padding: 2px 8px; font-size: 11px; font-weight: 700;")
                row.addWidget(chip)
            row.addStretch(1)
            lay.addLayout(row)
        self.setMaximumWidth(330)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        if self.role == "user":
            p.fillPath(path, QColor(DASH.clay))
        else:
            p.fillPath(path, QColor("#ffffff"))
            p.setPen(QPen(theme.rgba(42, 26, 20, 0.08), 1))
            p.drawPath(path)


class Typing(QWidget):
    """«Көмекші жазып жатыр» — үш секіретін нүкте."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(64, 34)
        self.t = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(60)
        self.setAccessibleName("Көмекші жазып жатыр")

    def _tick(self) -> None:
        self.t += 1
        self.update()

    def paintEvent(self, _e) -> None:
        import math

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        for i in range(3):
            y = 17 + math.sin((self.t + i * 4) / 3) * 3
            p.setBrush(theme.rgba(42, 26, 20, 0.45))
            p.drawEllipse(QRectF(16 + i * 12, y - 3, 7, 7))


class AssistantPanel(QFrame):
    def __init__(self, ctx: "DashboardWindow"):
        super().__init__(ctx)
        self.ctx = ctx
        self.history: list[dict] = []
        self.busy = False
        self.setFixedSize(PANEL_W, PANEL_H)
        shadow(self, blur=60, dy=24, color=theme.rgba(80, 30, 15, 0.4))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._head())
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.log_w = QWidget()
        clear_bg(self.log_w)
        self.log = QVBoxLayout(self.log_w)
        self.log.setContentsMargins(16, 14, 16, 14)
        self.log.setSpacing(10)
        self.log.addStretch(1)
        self.scroll.setWidget(self.log_w)
        clear_bg(self.scroll.viewport())
        lay.addWidget(self.scroll, 1)
        self.chips = QWidget()
        cl = QHBoxLayout(self.chips)
        cl.setContentsMargins(14, 0, 14, 8)
        cl.setSpacing(6)
        chip_scroll = QScrollArea()
        chip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        chip_scroll.setFixedHeight(44)
        chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        clear_bg(inner)
        il = QHBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(6)
        for q in SUGGESTIONS:
            b = QPushButton(q)
            b.setProperty("variant", "chip")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, text=q: self.ask(text))
            il.addWidget(b)
        chip_scroll.setWidget(inner)
        clear_bg(chip_scroll.viewport())
        cl.addWidget(chip_scroll)
        lay.addWidget(self.chips)
        lay.addWidget(self._form())
        note = label("Сұрақтар Google Gemini-ге жіберіледі. Маңызды шешім алдында жауапты тексеріңіз.", "faint",
                     wrap=True)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        note.setContentsMargins(16, 0, 16, 12)
        lay.addWidget(note)
        self._hello()
        self.hide()

    # ── құрылым ──

    def _head(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(16, 14, 12, 12)
        row.setSpacing(10)
        av = QLabel()
        av.setFixedSize(38, 38)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setStyleSheet(f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {DASH.clay_2},"
                         f" stop:1 {DASH.clay_deep}); border-radius: 12px;")
        av.setPixmap(icon_pixmap("sparkle", "#ffffff", 19))
        row.addWidget(av)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(styled_label("Дала көмекшісі", 15, 800))
        status = QLabel()
        status.setTextFormat(Qt.TextFormat.RichText)
        status.setText(f'<span style="color:{DASH.mint};">●</span> <span style="color:rgba(42,26,20,0.6);'
                       ' font-size:11.5px;">Алқаптарыңыздың деректерімен жұмыс істейді</span>')
        texts.addWidget(status)
        row.addLayout(texts, 1)
        row.addWidget(IconButton("refresh", "Жаңа әңгіме", on_click=self.reset))
        row.addWidget(IconButton("x", "Жабу", on_click=self.hide))
        w.setStyleSheet("border-bottom: 1px solid rgba(42, 26, 20, 20);")
        return w

    def _form(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(14, 6, 14, 8)
        row.setSpacing(8)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Сұрағыңызды жазыңыз…")
        self.input.setFixedHeight(46)
        self.input.setAccessibleName("Сұрақ")
        self.input.installEventFilter(self)
        row.addWidget(self.input, 1)
        self.send_btn = QPushButton()
        self.send_btn.setIcon(icon("send", "#ffffff", 18))
        self.send_btn.setFixedSize(44, 44)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setToolTip("Жіберу (Enter)")
        self.send_btn.setStyleSheet(f"QPushButton {{ background: {DASH.ink}; border-radius: 14px; border: 0; }}"
                                    " QPushButton:disabled { background: rgba(42,26,20,90); }")
        self.send_btn.clicked.connect(lambda: self.ask(self.input.toPlainText()))
        row.addWidget(self.send_btn)
        return w

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 26, 26)
        p.fillPath(path, QColor("#fff8f3"))
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.9), 1))
        p.drawPath(path)

    # ── көрсету ──

    def place(self) -> None:
        host = self.ctx
        self.move(host.width() - self.width() - 24, host.height() - self.height() - 86)

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.place()
        self.show()
        self.raise_()
        self.input.setFocus()
        if self.ctx.motion:
            end = self.pos()
            anim = QPropertyAnimation(self, b"pos", self)
            anim.setDuration(320)
            anim.setStartValue(end + QPoint(0, 24))
            anim.setEndValue(end)
            anim.setEasingCurve(QEasingCurve.Type.OutBack)
            anim.start()
            self._anim = anim

    def _hello(self) -> None:
        name = self.ctx.user.get("display_name", "")
        self._add_bubble("assistant", f"Сәлеметсіз бе, {name}! Мен алқаптарыңыз, көміртегі есебі, кесте мен NDVI "
                                      "картасы туралы сұрақтарға жауап беремін.")

    def reset(self) -> None:
        self.history.clear()
        clear_layout(self.log)
        self.log.addStretch(1)
        self._hello()
        self.chips.show()

    def _add_bubble(self, role: str, text: str, tools: list[str] | None = None) -> None:
        b = Bubble(role, text, tools)
        row = QHBoxLayout()
        if role == "user":
            row.addStretch(1)
            row.addWidget(b)
        else:
            row.addWidget(b)
            row.addStretch(1)
        self.log.addLayout(row)
        QTimer.singleShot(30, self._scroll_bottom)

    def _scroll_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ── сұрақ-жауап ──

    def eventFilter(self, obj, e) -> bool:
        if obj is self.input and e.type() == e.Type.KeyPress:
            ke: QKeyEvent = e
            if ke.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not ke.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.ask(self.input.toPlainText())
                return True
            if ke.key() == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, e)

    def ask(self, text: str) -> None:
        text = (text or "").strip()[:MAX_CHARS]
        if not text or self.busy:
            return
        self.busy = True
        self.send_btn.setEnabled(False)
        self.chips.hide()
        self.input.clear()
        self.history.append({"role": "user", "text": text})
        self._add_bubble("user", text)
        typing = Typing()
        holder = QHBoxLayout()
        holder.addWidget(typing)
        holder.addStretch(1)
        self.log.addLayout(holder)
        QTimer.singleShot(30, self._scroll_bottom)
        messages = self.history[-16:]

        def finish() -> None:
            typing.hide()
            typing.deleteLater()
            self.busy = False
            self.send_btn.setEnabled(True)
            self.input.setFocus()

        def done(res: dict) -> None:
            finish()
            reply = res.get("reply") or "Жауап бос келді. Сұрақты басқаша қойып көріңіз."
            self.history.append({"role": "assistant", "text": reply})
            del self.history[:-MAX_KEEP]
            self._add_bubble("assistant", reply, res.get("tools"))

        def failed(err: ApiError) -> None:
            finish()
            if err.is_auth or err.is_paywall:
                self.ctx.handle_api_error(err)
                return
            self.history.pop()  # жауапсыз сұрақ тарихта қалмасын
            self._add_bubble("assistant", f"⚠ {err.message}")

        api = self.ctx.api
        run_async(lambda: api.assistant(messages), done, failed)
