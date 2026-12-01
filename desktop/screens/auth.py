"""Кіру, тіркелу, құпиясөзді қалпына келтіру және Google профилін толтыру беттері.

Бұрынғы login.html / register.html / forgot.html / google_complete.html (+ auth3.css «V7» картасы):
сол жақта ғарыш сахнасы (глобус, спутник), оң жақта кесілген бұрышты жасыл шыны карта.
Тексеру ережелері мен қате мәтіндері серверден келеді (validators.py — бір дереккөз).
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..api import Api, ApiError, run_async
from ..state import Session
from ..theme import AUTH, font
from ..widgets.backgrounds import AuthScene
from ..widgets.base import Button, Field, label, line_edit, shadow
from ..widgets.icons import icon_pixmap

CUT = 54        # кесілген бұрыш (auth3.css --cut)
TAB = 40        # бұрыштағы үшбұрыш (--tab)
RESET_TTL_MIN = 30
INTRO_MS = 2200


# ───────────────────────── Шыны карта (V7) ─────────────────────────

class AuthCard(QWidget):
    """Жоғарғы сол және төменгі оң бұрышы кесілген жасыл шыны карта, алтын-жасыл жиегімен."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(40, 40, 38, 34)
        self.lay.setSpacing(16)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        shadow(self, blur=60, dy=24, color=theme.rgba(0, 0, 0, 0.55))

    @staticmethod
    def _shape(r: QRectF) -> QPainterPath:
        path = QPainterPath(QPointF(r.left() + CUT, r.top()))
        path.lineTo(r.right(), r.top())
        path.lineTo(r.right(), r.bottom() - CUT)
        path.lineTo(r.right() - CUT, r.bottom())
        path.lineTo(r.left(), r.bottom())
        path.lineTo(r.left(), r.top() + CUT)
        path.closeSubpath()
        return path

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        frame = QLinearGradient(r.topLeft(), r.bottomRight())
        frame.setColorAt(0, theme.rgba(190, 240, 210, 0.45))
        frame.setColorAt(0.4, theme.rgba(120, 190, 150, 0.12))
        frame.setColorAt(1, theme.rgba(224, 169, 59, 0.34))
        p.fillPath(self._shape(r), QBrush(frame))
        inner = r.adjusted(1, 1, -1, -1)
        glass = QLinearGradient(inner.topLeft(), inner.bottomLeft())
        glass.setColorAt(0, theme.rgba(36, 82, 60, 0.92))
        glass.setColorAt(0.55, theme.rgba(14, 40, 29, 0.95))
        glass.setColorAt(1, theme.rgba(8, 26, 19, 0.97))
        p.fillPath(self._shape(inner), QBrush(glass))
        glow = QRadialGradient(QPointF(inner.right() - inner.width() * 0.15, inner.top()), inner.width() * 0.9)
        glow.setColorAt(0, theme.rgba(120, 200, 150, 0.16))
        glow.setColorAt(1, theme.rgba(120, 200, 150, 0.0))
        p.fillPath(self._shape(inner), QBrush(glow))
        for corner in ("tl", "br"):  # бұрыштағы шыны үшбұрыштар
            tri = QPainterPath()
            if corner == "tl":
                tri.moveTo(r.left(), r.top() + TAB)
                tri.lineTo(r.left(), r.top())
                tri.lineTo(r.left() + TAB, r.top())
            else:
                tri.moveTo(r.right(), r.bottom() - TAB)
                tri.lineTo(r.right(), r.bottom())
                tri.lineTo(r.right() - TAB, r.bottom())
            tri.closeSubpath()
            p.fillPath(tri, theme.rgba(22, 60, 43, 0.78))
            p.setPen(QPen(theme.rgba(190, 240, 210, 0.35), 1.2))
            p.drawPath(tri)


class AlertBox(QFrame):
    """Карта ішіндегі хабар: err (қызыл), ok (жасыл), info (алтын)."""

    STYLES = {
        "err": ("rgba(240, 68, 56, 30)", "rgba(240, 68, 56, 110)", "#FDA29B", "x"),
        "ok": ("rgba(143, 214, 176, 26)", "rgba(143, 214, 176, 100)", "#8FD6B0", "check"),
        "info": ("rgba(224, 169, 59, 26)", "rgba(224, 169, 59, 100)", "#F2C46A", "clock"),
    }

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.icon)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.text, 1)
        self.kind = ""
        self.hide()

    def show_message(self, kind: str, title: str, message: str) -> None:
        bg, edge, fg, ic = self.STYLES[kind]
        self.kind = kind
        self.setStyleSheet(f"AlertBox {{ background: {bg}; border: 1px solid {edge}; border-radius: 12px; }}")
        self.icon.setPixmap(icon_pixmap(ic, fg, 19))
        self.text.setText(
            f'<div style="color:{fg}; font-weight:700; font-size:13.5px;">{html.escape(title)}</div>'
            f'<div style="color:{AUTH.text_2}; font-size:13px; margin-top:2px;">{html.escape(message)}</div>')
        self.show()


def _title(main: str, accent: str) -> QLabel:
    """«Қош келдіңіз!» — екінші бөлігі алтын түсті (бұрынғы h1 em)."""
    lb = QLabel()
    lb.setProperty("role", "title")
    lb.setTextFormat(Qt.TextFormat.RichText)
    lb.setWordWrap(True)
    lb.setText(f'{html.escape(main)} <span style="color:{AUTH.gold_hi};">{html.escape(accent)}</span>')
    return lb


def _divider(text: str) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 2, 0, 2)
    for i in range(3):
        if i == 1:
            lb = label(text, "divider")
            lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(lb)
        else:
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background: rgba(244, 241, 234, 30);")
            lay.addWidget(line, 1)
    return w


def _footer(question: str, link_text: str, on_click: Callable[[], None]) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lay.addStretch(1)
    lay.addWidget(label(question, "hint"))
    link = Button(link_text, "link", on_click=on_click)
    link.setStyleSheet("text-decoration: none;")
    lay.addWidget(link)
    lay.addStretch(1)
    return w


def _combo(placeholder: str) -> QComboBox:
    cb = QComboBox()
    cb.addItem(placeholder, "")
    cb.setCursor(Qt.CursorShape.PointingHandCursor)
    return cb


def _sso_row(on_google: Callable[[], None], on_apple: Callable[[], None]) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(12)
    row.addWidget(Button("Google", "sso", "google", on_google, icon_size=18))
    row.addWidget(Button("Apple", "sso", "apple", on_apple, icon_size=18, icon_color=AUTH.text))
    return row


# ───────────────────────── Құпиясөз күші ─────────────────────────

class PasswordMeter(QWidget):
    """Төрт бөлікті жолақ + «Күші: …» + ережелер тізімі (бұрынғы register.js)."""

    RULES = [("length", "Кемінде 8 таңба"), ("case", "Бас және кіші әріп"),
             ("digit", "Кемінде бір сан"), ("special", "Арнайы таңба (ұсынылады)")]
    LEVELS = ["—", "Әлсіз", "Орташа", "Жақсы", "Күшті"]
    COLORS = ["#2A3D34", "#F04438", "#E0A93B", "#8FD6B0", "#3DBA7A"]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.score = 0
        self.checks = {k: False for k, _ in self.RULES}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.bar = _MeterBar(self)
        top.addWidget(self.bar, 1)
        self.level = label("Күші: —", "hint")
        top.addWidget(self.level)
        lay.addLayout(top)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        self.rule_labels: dict[str, QLabel] = {}
        for i, (key, _text) in enumerate(self.RULES):
            lb = QLabel()
            lb.setTextFormat(Qt.TextFormat.RichText)
            self.rule_labels[key] = lb
            grid.addWidget(lb, i // 2, i % 2)
        lay.addLayout(grid)
        self.update_for("")

    @staticmethod
    def evaluate(password: str) -> dict[str, bool]:
        return {
            "length": len(password) >= 8,
            "case": any(c.islower() for c in password) and any(c.isupper() for c in password),
            "digit": any(c.isdigit() for c in password),
            "special": any(not c.isalnum() for c in password),
        }

    def update_for(self, password: str) -> None:
        self.checks = self.evaluate(password)
        self.score = 0 if not password else max(1, sum(self.checks.values()))
        self.level.setText(f"Күші: {self.LEVELS[self.score]}")
        for key, text in self.RULES:
            mark, color = ("●", AUTH.ok) if self.checks[key] else ("○", AUTH.muted_2)
            self.rule_labels[key].setText(
                f'<span style="color:{color}; font-size:12px;">{mark}&nbsp; {html.escape(text)}</span>')
        self.bar.update()


class _MeterBar(QWidget):
    def __init__(self, meter: PasswordMeter):
        super().__init__(meter)
        self.meter = meter
        self.setFixedHeight(6)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = (self.width() - 9) / 4
        score = self.meter.score
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(4):
            p.setBrush(QColor(PasswordMeter.COLORS[score] if i < score else "#20322A"))
            p.drawRoundedRect(QRectF(i * (w + 3), 0, w, 6), 3, 3)


# ───────────────────────── Беттер ─────────────────────────

class _Page(QWidget):
    """Барлық беттің ортақ бөлігі: тақырып, хабар, өрістер қатесі."""

    def __init__(self, ctx: "AuthWindow"):
        super().__init__()
        self.ctx = ctx
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(14)
        self.fields: dict[str, Field] = {}
        self.alert = AlertBox()

    def head(self, main: str, accent: str, lead: str) -> None:
        box = QVBoxLayout()
        box.setContentsMargins(18, 0, 0, 0)
        box.setSpacing(6)
        box.addWidget(_title(main, accent))
        box.addWidget(label(lead, "lead", wrap=True))
        self.lay.addLayout(box)
        self.lay.addWidget(self.alert)

    def add_field(self, key: str, field: Field) -> Field:
        self.fields[key] = field
        return field

    def clear_errors(self) -> None:
        for f in self.fields.values():
            f.set_error(None)
        self.alert.hide()

    def show_errors(self, err: ApiError, title: str) -> None:
        shown = False
        for key, message in (err.errors or {}).items():
            if key in self.fields:
                self.fields[key].set_error(message)
                shown = True
        if not shown:
            self.alert.show_message("err", title, err.message)
        first = next((f for f in self.fields.values() if f.error.isVisible()), None)
        if first:
            first.editor.setFocus()

    def on_show(self) -> None:
        """Бет ашылғанда (фокус, толтыру)."""


class LoginPage(_Page):
    def __init__(self, ctx: "AuthWindow"):
        super().__init__(ctx)
        self.head("Қош", "келдіңіз!", "DalaCarbon AI аккаунтыңызға кіріңіз")
        self.login = line_edit("jasyl_dala немесе name@example.kz", "user")
        self.password = line_edit("••••••••", "lock", password=True, max_length=128)
        self.lay.addWidget(self.add_field("login", Field("Логин немесе email", self.login)))
        self.lay.addWidget(self.add_field("password", Field("Құпиясөз", self.password)))
        row = QHBoxLayout()
        self.remember = QCheckBox("Мені есте сақта")
        self.remember.setChecked(ctx.session.prefs.remember)
        row.addWidget(self.remember)
        row.addStretch(1)
        row.addWidget(Button("Құпиясөзді ұмыттыңыз ба?", "link", on_click=lambda: ctx.go("forgot")))
        self.lay.addLayout(row)
        self.submit = Button("Кіру", "gold", "arrow-right", self._submit, trailing=True, icon_color=AUTH.ink)
        self.lay.addWidget(self.submit)
        self.lay.addWidget(_divider("НЕМЕСЕ ЖАЛҒАСТЫРЫҢЫЗ"))
        self.lay.addLayout(_sso_row(ctx.start_google, ctx.apple_notice))
        self.lay.addWidget(_footer("Аккаунт жоқ па?", "Тіркелу", lambda: ctx.go("register")))
        self.login.returnPressed.connect(self.password.setFocus)
        self.password.returnPressed.connect(self._submit)

    def on_show(self) -> None:
        if not self.login.text():
            self.login.setText(self.ctx.session.login_prefill)
        (self.password if self.login.text() else self.login).setFocus()

    def _submit(self) -> None:
        self.clear_errors()
        login, password = self.login.text().strip(), self.password.text()
        if not login:
            self.fields["login"].set_error("Логин немесе email өрісін толтырыңыз")
        if not password:
            self.fields["password"].set_error("Құпиясөзді енгізіңіз")
        if not login or not password:
            return
        self.submit.set_busy(True, "Кіруде…")
        remember = self.remember.isChecked()

        def done(res: dict) -> None:
            self.submit.set_busy(False)
            self.password.clear()
            self.ctx.session.login_prefill = login
            self.ctx.finish(res, remember)

        def failed(err: ApiError) -> None:
            self.submit.set_busy(False)
            self.password.clear()
            if err.status == 429:
                self.alert.show_message("err", "Кіру уақытша жабық", err.message)
            elif err.status == 401:
                self.alert.show_message("err", "Кіру сәтсіз аяқталды", err.message)
            else:
                self.show_errors(err, "Кіру сәтсіз аяқталды")
            self.password.setFocus()

        api = self.ctx.api()
        run_async(lambda: api.login(login, password), done, failed)

    def notify(self, kind: str, title: str, message: str) -> None:
        self.alert.show_message(kind, title, message)


class RegisterPage(_Page):
    def __init__(self, ctx: "AuthWindow"):
        super().__init__(ctx)
        self.head("Аккаунт", "ашу", "Топырағыңыздағы көміртегін табысқа айналдырыңыз")
        self.full_name = line_edit("мысалы, «Жасыл Дала» ШҚ", "user", max_length=120)
        self.email = line_edit("you@example.kz", "mail")
        self.username = line_edit("jasyl_dala", "at", max_length=32)
        self.password = line_edit("", "lock", password=True, max_length=128)
        self.confirm = line_edit("", "lock", password=True, max_length=128)
        self.lay.addWidget(self.add_field("full_name", Field("Аты-жөні немесе шаруашылық атауы", self.full_name)))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.addWidget(self.add_field("email", Field("Email", self.email, required=True)), 0, 0,
                       Qt.AlignmentFlag.AlignTop)
        grid.addWidget(self.add_field("username", Field("Логин", self.username, required=True,
                                                        hint="Латын әріптері, сандар және «_», 4–32 таңба")), 0, 1,
                       Qt.AlignmentFlag.AlignTop)
        grid.addWidget(self.add_field("password", Field("Құпиясөз", self.password, required=True)), 1, 0)
        grid.addWidget(self.add_field("password_confirm",
                                      Field("Құпиясөзді қайталау", self.confirm, required=True)), 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.lay.addLayout(grid)
        self.meter = PasswordMeter()
        self.password.textChanged.connect(self.meter.update_for)
        self.lay.addWidget(self.meter)
        farm = QLabel('Шаруашылық туралы <span style="color:#F97066">*</span>')
        farm.setProperty("role", "label")
        farm.setTextFormat(Qt.TextFormat.RichText)
        self.lay.addWidget(farm)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.region = _combo("Облыс")
        self.farm_type = _combo("Шаруашылық түрі")
        row.addWidget(self.add_field("region", Field("", self.region)))
        row.addWidget(self.add_field("farm_type", Field("", self.farm_type)))
        self.lay.addLayout(row)
        self.newsletter = QCheckBox("Агро-кеңестер мен жаңалықтарды email арқылы алғым келеді (міндетті емес)")
        self.lay.addWidget(self.newsletter)
        self.submit = Button("Аккаунт ашу", "gold", "arrow-right", self._submit, trailing=True, icon_color=AUTH.ink)
        self.lay.addWidget(self.submit)
        legal = label("«Аккаунт ашу» батырмасын басу арқылы сіз DalaCarbon AI пайдалану шарттарымен келісесіз "
                      "және құпиялылық саясатымен танысқаныңызды растайсыз.", "legal", wrap=True)
        legal.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(legal)
        self.lay.addWidget(_divider("НЕМЕСЕ ТІРКЕЛІҢІЗ"))
        self.lay.addLayout(_sso_row(ctx.start_google, ctx.apple_notice))
        self.lay.addWidget(_footer("Аккаунтыңыз бар ма?", "Кіру", lambda: ctx.go("login")))

    def on_show(self) -> None:
        self.ctx.fill_meta(self.region, self.farm_type)
        self.email.setFocus()

    def form(self) -> dict:
        return {
            "full_name": self.full_name.text().strip(), "email": self.email.text().strip(),
            "username": self.username.text().strip(), "password": self.password.text(),
            "password_confirm": self.confirm.text(), "region": self.region.currentData() or "",
            "farm_type": self.farm_type.currentData() or "", "newsletter": self.newsletter.isChecked(),
        }

    def _submit(self) -> None:
        self.clear_errors()
        form = self.form()
        self.submit.set_busy(True, "Тіркелуде…")

        def done(res: dict) -> None:
            self.submit.set_busy(False)
            self.ctx.session.login_prefill = form["username"]
            self.ctx.finish(res, True)

        def failed(err: ApiError) -> None:
            self.submit.set_busy(False)
            self.show_errors(err, "Тіркелу аяқталмады")
            if err.errors:
                self.alert.show_message("err", "Тіркелу аяқталмады", "Белгіленген өрістерді тексеріп, қайта жіберіңіз.")

        api = self.ctx.api()
        run_async(lambda: api.register(form), done, failed)


class ForgotPage(_Page):
    def __init__(self, ctx: "AuthWindow"):
        super().__init__(ctx)
        self.head("Құпиясөзді", "қалпына келтіру", "Тіркелген email-ді жазыңыз — сілтеме жібереміз")
        self.email = line_edit("you@example.kz", "mail")
        self.lay.addWidget(self.add_field("email", Field("Email", self.email, required=True)))
        self.submit = Button("Сілтеме жіберу", "gold", "arrow-right", self._submit, trailing=True,
                             icon_color=AUTH.ink)
        self.lay.addWidget(self.submit)
        note = label("Google арқылы тіркелген болсаңыз, осы жерден құпиясөз орнатып, кейін логинмен де кіре аласыз.",
                     "hint", wrap=True)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(note)
        self.lay.addWidget(_footer("Құпиясөз есіңізге түсті ме?", "Кіру", lambda: ctx.go("login")))
        self.email.returnPressed.connect(self._submit)

    def on_show(self) -> None:
        self.email.setFocus()

    def _submit(self) -> None:
        self.clear_errors()
        email = self.email.text().strip()
        if not email:
            self.fields["email"].set_error("Email өрісін толтырыңыз")
            return
        self.submit.set_busy(True, "Жіберілуде…")

        def done(_res: dict) -> None:
            self.submit.set_busy(False)
            self.alert.show_message(
                "ok", "Хат жіберілді",
                f"Егер {email} тіркелген болса, оған құпиясөзді қалпына келтіру сілтемесі жіберілді. "
                f"Сілтеме {RESET_TTL_MIN} минут жарамды: жаңа құпиясөзді браузерде орнатып, осында кіріңіз.")

        def failed(err: ApiError) -> None:
            self.submit.set_busy(False)
            self.show_errors(err, "Хат жіберілмеді")

        api = self.ctx.api()
        run_async(lambda: api.forgot(email), done, failed)


class GoogleCompletePage(_Page):
    """Google арқылы бірінші рет кіргенде: логин, облыс, шаруашылық түрі."""

    def __init__(self, ctx: "AuthWindow"):
        super().__init__(ctx)
        self.pending: dict = {}
        self.head("Профильді", "толтырыңыз", "Google аккаунтыңыз расталды. Бірнеше мәлімет қалды.")
        self.email_label = label("", "hint")
        self.lay.addWidget(self.email_label)
        self.full_name = line_edit("Аты-жөні", "user", max_length=120)
        self.username = line_edit("jasyl_dala", "at", max_length=32)
        self.lay.addWidget(self.add_field("full_name", Field("Аты-жөні немесе шаруашылық атауы", self.full_name)))
        self.lay.addWidget(self.add_field("username", Field("Логин", self.username, required=True,
                                                            hint="Латын әріптері, сандар және «_», 4–32 таңба")))
        row = QHBoxLayout()
        self.region = _combo("Облыс")
        self.farm_type = _combo("Шаруашылық түрі")
        row.addWidget(self.add_field("region", Field("Облыс", self.region, required=True)))
        row.addWidget(self.add_field("farm_type", Field("Шаруашылық түрі", self.farm_type, required=True)))
        self.lay.addLayout(row)
        self.newsletter = QCheckBox("Агро-кеңестер мен жаңалықтарды email арқылы алғым келеді (міндетті емес)")
        self.lay.addWidget(self.newsletter)
        self.submit = Button("Аккаунтты аяқтау", "gold", "arrow-right", self._submit, trailing=True,
                             icon_color=AUTH.ink)
        self.lay.addWidget(self.submit)
        self.lay.addWidget(_footer("Басқа аккаунт керек пе?", "Болдырмау", self._cancel))

    def start(self, pending: dict) -> None:
        self.pending = pending
        self.email_label.setText(f"Email: {pending.get('email', '')}")
        self.full_name.setText(pending.get("name", ""))
        self.username.setText(pending.get("suggested_username", ""))

    def on_show(self) -> None:
        self.ctx.fill_meta(self.region, self.farm_type)
        self.username.setFocus()

    def _cancel(self) -> None:
        self.pending = {}
        self.ctx.go("login")

    def _submit(self) -> None:
        self.clear_errors()
        form = {
            "pending_token": self.pending.get("pending_token", ""), "full_name": self.full_name.text().strip(),
            "username": self.username.text().strip(), "region": self.region.currentData() or "",
            "farm_type": self.farm_type.currentData() or "", "newsletter": self.newsletter.isChecked(),
        }
        self.submit.set_busy(True, "Сақталуда…")

        def done(res: dict) -> None:
            self.submit.set_busy(False)
            self.ctx.finish(res, True)

        def failed(err: ApiError) -> None:
            self.submit.set_busy(False)
            if err.status == 410:
                self.ctx.show_login_notice("err", "Google арқылы кіру", err.message)
                return
            self.show_errors(err, "Профиль сақталмады")

        api = self.ctx.api()
        run_async(lambda: api.google_complete(form), done, failed)


# ───────────────────────── Сервер мекенжайы ─────────────────────────

class ServerDialog(QDialog):
    """Қосымша қай серверге қосылады (мобильдегі «Сервер мекенжайы» сияқты)."""

    def __init__(self, session: Session, parent: QWidget | None = None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("Сервер мекенжайы")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(f"QDialog {{ background: #0E2219; }} {theme.auth_qss()}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(12)
        lay.addWidget(label("Сервер мекенжайы", "label"))
        self.edit = QLineEdit(session.server)
        self.edit.setPlaceholderText("http://127.0.0.1:5000")
        lay.addWidget(self.edit)
        lay.addWidget(label("Компьютердегі сервер: http://127.0.0.1:5000. Желідегі басқа компьютер болса — "
                            "оның IP мекенжайы. Нақты серверде міндетті түрде https:// қолданыңыз.", "hint", wrap=True))
        self.status = label("", "hint", wrap=True)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        row.addWidget(Button("Тексеру", "sso", "server", self._check, icon_size=16, icon_color=AUTH.text))
        row.addStretch(1)
        row.addWidget(Button("Сақтау", "gold", on_click=self._save))
        lay.addLayout(row)

    def _url(self) -> str | None:
        url = self.edit.text().strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            self.status.setText("Мекенжай http:// немесе https:// деп басталуы тиіс")
            return None
        return url

    def _check(self) -> None:
        url = self._url()
        if not url:
            return
        self.status.setText("Тексерілуде…")
        api = Api(url)
        run_async(api.health, lambda _r: self.status.setText("Сервер жауап берді ✓"),
                  lambda e: self.status.setText(e.message))

    def _save(self) -> None:
        url = self._url()
        if not url:
            return
        self.session.server = url
        self.session.save()
        self.accept()


# ───────────────────────── Терезе ─────────────────────────

class AuthWindow(QWidget):
    """Кіру терезесі. authenticated(нәтиже, есте сақтау) — сәтті кіргенде/тіркелгенде."""

    authenticated = pyqtSignal(dict, bool)
    google_requested = pyqtSignal()

    def __init__(self, session: Session, parent: QWidget | None = None, intro: bool = True):
        super().__init__(parent)
        self.session = session
        self.meta: dict | None = None
        self.setStyleSheet(theme.auth_qss())
        self.scene = AuthScene(self)
        self.scene.set_motion(session.prefs.motion)
        self._build_chrome()
        # Беттер жай орналасуда: тек көрінетіні өлшем береді (QStackedWidget ең үлкен беттің
        # биіктігін алатындықтан, кіру картасы тіркелу бетіндей ұзын болып кететін).
        self.stack = QWidget()
        stack_lay = QVBoxLayout(self.stack)
        stack_lay.setContentsMargins(0, 0, 0, 0)
        self.pages: dict[str, _Page] = {
            "login": LoginPage(self), "register": RegisterPage(self),
            "forgot": ForgotPage(self), "google": GoogleCompletePage(self),
        }
        for page in self.pages.values():
            page.hide()
            stack_lay.addWidget(page)
        self.current: _Page = self.pages["login"]
        self.card = AuthCard()
        self.card.lay.addWidget(self.stack)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(24, 70, 34, 40)
        hl.addStretch(1)
        hl.addWidget(self.card)
        hl.addStretch(1)
        self.scroll.setWidget(holder)
        self.go("login", animate=False)
        self._load_meta()
        if intro and session.prefs.motion:
            self._play_intro()

    # ── сыртқы көрініс ──

    def _build_chrome(self) -> None:
        self.brand = QLabel(self)
        self.brand.setTextFormat(Qt.TextFormat.RichText)
        self.brand.setText(f'<span style="color:{AUTH.cream};">DalaCarbon</span> '
                           f'<span style="color:{AUTH.gold};">AI</span>')
        self.brand.setFont(font(14, 700))
        self.brand.setStyleSheet("background: rgba(8, 28, 21, 128); border: 1px solid rgba(244, 241, 234, 36);"
                                 " border-radius: 17px; padding: 6px 14px;")
        self.skip = Button("Анимацияны өткізу", "chip", on_click=self._end_intro)
        self.skip.setParent(self)
        self.skip.hide()
        self.server_btn = Button("", "chip", "server", self._server, icon_size=15, icon_color=AUTH.text_2)
        self.server_btn.setParent(self)
        self.server_btn.setToolTip("Сервер мекенжайы")
        self.server_btn.setFixedWidth(42)

    def resizeEvent(self, event) -> None:
        if event is not None:
            super().resizeEvent(event)
        w, h = self.width(), self.height()
        self.scene.setGeometry(0, 0, w, h)
        self.scene.show_title = w >= 900
        wide = isinstance(self.current, RegisterPage)
        card_w = min(580 if wide else 500, max(380, w - 80))
        left = w - card_w - 90 if w >= 900 else (w - card_w) // 2 - 24
        self.scroll.setGeometry(max(0, left), 0, card_w + 60, h)
        self.card.setFixedWidth(card_w)
        self.brand.adjustSize()
        self.brand.move(28, 20)
        self.skip.adjustSize()
        self.skip.move(w // 2 - self.skip.width() // 2, 22)
        self.server_btn.move(w - 66, 20)
        for wdg in (self.brand, self.skip, self.server_btn):
            wdg.raise_()

    # ── навигация ──

    TITLES = {"login": "Кіру — DalaCarbon AI", "register": "Аккаунт ашу — DalaCarbon AI",
              "forgot": "Құпиясөзді қалпына келтіру — DalaCarbon AI", "google": "Профиль — DalaCarbon AI"}

    def go(self, name: str, animate: bool = True) -> None:
        page = self.pages[name]
        if animate and self.session.prefs.motion:
            eff = QGraphicsOpacityEffect(self.stack)
            self.stack.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(360)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: self.stack.setGraphicsEffect(None))
            self._page_anim = anim
            anim.start()
        for p in self.pages.values():
            p.setVisible(p is page)
        self.current = page
        self.card.adjustSize()
        self.window().setWindowTitle(self.TITLES[name])
        page.on_show()
        QTimer.singleShot(0, lambda: self.resizeEvent(None))

    def api(self) -> Api:
        return Api(self.session.server)

    def finish(self, result: dict, remember: bool) -> None:
        self.authenticated.emit(result, remember)

    def show_login_notice(self, kind: str, title: str, message: str) -> None:
        self.go("login", animate=False)
        login = self.pages["login"]
        assert isinstance(login, LoginPage)
        login.notify(kind, title, message)

    def start_google(self) -> None:
        self.google_requested.emit()

    def google_pending(self, pending: dict) -> None:
        page = self.pages["google"]
        assert isinstance(page, GoogleCompletePage)
        page.start(pending)
        self.go("google")

    def apple_notice(self) -> None:
        page = self.current
        if isinstance(page, _Page):
            page.alert.show_message("info", "Apple арқылы кіру", "Apple арқылы кіру әзірге қолжетімсіз. "
                                    "Логин мен құпиясөзді немесе Google-ды пайдаланыңыз.")

    def _server(self) -> None:
        if ServerDialog(self.session, self).exec():
            self.meta = None
            self.pages["login"].alert.hide()
            self._load_meta()

    # ── /meta: облыстар мен шаруашылық түрлері ──

    def _load_meta(self) -> None:
        api = self.api()

        def done(meta: dict) -> None:
            self.meta = meta
            for name in ("register", "google"):
                page = self.pages[name]
                self.fill_meta(page.region, page.farm_type)  # type: ignore[attr-defined]

        def failed(err: ApiError) -> None:
            self.pages["login"].alert.show_message("err", "Сервер қолжетімсіз", err.message)

        run_async(api.meta, done, failed)

    def fill_meta(self, region: QComboBox, farm_type: QComboBox) -> None:
        if not self.meta or region.count() > 1:
            return
        for it in self.meta.get("regions", []):
            region.addItem(it["label"], it["key"])
        for it in self.meta.get("farm_types", []):
            farm_type.addItem(it["label"], it["key"])

    # ── кіріспе анимациясы ──

    def _play_intro(self) -> None:
        """Алдымен тек ғарыш сахнасы (спутник ұшады), сосын карта біртіндеп пайда болады."""
        self.scroll.hide()
        self.skip.show()
        QTimer.singleShot(INTRO_MS, self._end_intro)

    def _end_intro(self) -> None:
        if self.scroll.isVisible():
            return
        self.skip.hide()
        self.session.prefs.intro_seen = True
        self.scroll.show()
        eff = QGraphicsOpacityEffect(self.scroll)
        self.scroll.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(700)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: self.scroll.setGraphicsEffect(None))
        self._intro_anim = anim
        anim.start()
        self.pages["login"].on_show()
