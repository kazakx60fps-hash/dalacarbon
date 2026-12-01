"""Жазылымды төлеу терезесі «DalaCarbon Pay» (ДЕМО) — бұрынғы _checkout.html + checkout.js.

Үш баған: (1) аударылатын банк картасы және түс таңдау, (2) төлем деректері, (3) жазылым және сома.
Төлегенде: «Төлем өңделуде…» → «Төлем қабылданды», түбіртек. Тегін кезең біткенде (402) терезе
жабылмайтын күйде ашылады (locked=True): тек төлеу немесе «Шығу».

ҚАУІПСІЗДІК: карта нөмірі мен CVV тек осы терезеде тексеріледі (desktop/card.py) және серверге
ЖІБЕРІЛМЕЙДІ — серверге тек карта түрі мен соңғы 4 саны кетеді. Соманы сервер қайта есептейді.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QTransform
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import card as cardlib
from .. import theme
from ..api import Api, ApiError, run_async
from ..formatting import tenge
from ..state import Session
from ..theme import CARD_SKINS, DASH, font
from ..widgets.base import Button, Field, GlassCard, IconButton, Pill, Toggle, clear_bg, clear_layout, label, styled_label
from ..widgets.icons import draw_logo, icon, icon_pixmap
from .dialogs import Overlay

PROCESS_MS = 1600


# ───────────────────────── Банк картасы ─────────────────────────

class BankCard(QWidget):
    """Карта суреті: алдыңғы жағы (нөмір, иесі, мерзімі), артқы жағы (CVV). Аударылу — 3D айналу."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(340, 214)
        self.skin = "clay"
        self.number = ""
        self.holder = ""
        self.expiry = ""
        self.cvv = ""
        self.brand = ""
        self.angle = 0.0  # 0 — алды, 180 — арты
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(700)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.valueChanged.connect(self._set_angle)

    def _set_angle(self, v) -> None:
        self.angle = float(v)
        self.update()

    def flip(self, back: bool | None = None, animate: bool = True) -> None:
        target = (180.0 if self.angle < 90 else 0.0) if back is None else (180.0 if back else 0.0)
        if not animate:
            self._set_angle(target)
            return
        self._anim.stop()
        self._anim.setStartValue(self.angle)
        self._anim.setEndValue(target)
        self._anim.start()

    def set_skin(self, skin: str) -> None:
        self.skin = skin
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        scale_x = abs(math.cos(math.radians(self.angle)))  # айналу: ені кішірейіп, қайта үлкейеді
        t = QTransform()
        t.translate(w / 2, h / 2)
        t.scale(max(scale_x, 0.02), 1.0)
        t.translate(-w / 2, -h / 2)
        p.setTransform(t)
        light, base, dark, glow, _name = CARD_SKINS[self.skin]
        r = QRectF(8, 8, w - 16, h - 16)
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(light))
        g.setColorAt(0.45, QColor(base))
        g.setColorAt(1, QColor(dark))
        p.fillPath(path, QBrush(g))
        sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
        sheen.setColorAt(0, theme.rgba(255, 255, 255, 0.22))
        sheen.setColorAt(0.5, theme.rgba(255, 255, 255, 0.0))
        p.fillPath(path, QBrush(sheen))
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.35), 1))
        p.drawPath(path)
        if self.angle < 90:
            self._front(p, r)
        else:
            self._back(p, r)

    def _front(self, p: QPainter, r: QRectF) -> None:
        chip = QRectF(r.left() + 22, r.top() + 26, 40, 30)
        cg = QLinearGradient(chip.topLeft(), chip.bottomRight())
        cg.setColorAt(0, QColor("#f6e1a6"))
        cg.setColorAt(1, QColor("#c99a3c"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(cg))
        p.drawRoundedRect(chip, 6, 6)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.85), 1.8))  # контактсыз төлем белгісі
        for i in range(3):
            rr = QRectF(chip.right() + 10 - i * 4, chip.top() + 6 - i * 3, 12 + i * 8, 18 + i * 6)
            p.drawArc(rr, -50 * 16, 100 * 16)
        p.setPen(QColor("#ffffff"))
        p.setFont(font(15, 800, spacing=1))
        brand = cardlib.BRAND_LABELS.get(self.brand, "")
        p.drawText(QRectF(r.right() - 140, r.top() + 22, 118, 26), Qt.AlignmentFlag.AlignRight, brand)
        p.setFont(font(19, 600, "mono", spacing=1.5))
        p.drawText(QRectF(r.left() + 22, r.top() + 82, r.width() - 44, 30), Qt.AlignmentFlag.AlignLeft,
                   cardlib.mask_for_display(self.number))
        p.setFont(font(9, 700, spacing=1.2))
        p.setPen(theme.rgba(255, 255, 255, 0.7))
        p.drawText(QRectF(r.left() + 22, r.bottom() - 52, 180, 14), Qt.AlignmentFlag.AlignLeft, "КАРТА ИЕСІ")
        p.drawText(QRectF(r.left() + 200, r.bottom() - 52, 80, 14), Qt.AlignmentFlag.AlignLeft, "МЕРЗІМІ")
        p.setPen(QColor("#ffffff"))
        p.setFont(font(13, 700, spacing=0.8))
        holder = (self.holder or "АТЫ-ЖӨНІ").upper()[:22]
        p.drawText(QRectF(r.left() + 22, r.bottom() - 36, 176, 20), Qt.AlignmentFlag.AlignLeft, holder)
        p.drawText(QRectF(r.left() + 200, r.bottom() - 36, 80, 20), Qt.AlignmentFlag.AlignLeft,
                   self.expiry or "АА/ЖЖ")
        draw_logo(p, QRectF(r.right() - 44, r.bottom() - 42, 26, 26), "#fff6ef", "#fff6ef")

    def _back(self, p: QPainter, r: QRectF) -> None:
        p.fillRect(QRectF(r.left(), r.top() + 26, r.width(), 40), theme.rgba(20, 10, 6, 0.85))
        sign = QRectF(r.left() + 22, r.top() + 86, r.width() - 110, 34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.rgba(255, 255, 255, 0.85))
        p.drawRoundedRect(sign, 4, 4)
        cvv = QRectF(sign.right() + 8, sign.top(), 58, 34)
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(cvv, 4, 4)
        p.setPen(QColor(DASH.ink))
        p.setFont(font(14, 700, "mono"))
        p.drawText(cvv, Qt.AlignmentFlag.AlignCenter, "•" * len(self.cvv) if self.cvv else "•••")
        p.setPen(theme.rgba(255, 255, 255, 0.75))
        p.setFont(font(10.5, 500))
        p.drawText(QRectF(r.left() + 22, r.bottom() - 40, r.width() - 44, 20), Qt.AlignmentFlag.AlignLeft,
                   "DalaCarbon AI · демо карта. Ақша алынбайды.")


class _Swatch(QPushButton):
    def __init__(self, skin: str):
        super().__init__()
        self.skin = skin
        self.active = False
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(CARD_SKINS[skin][4])
        self.setAccessibleName(CARD_SKINS[skin][4])
        self.setStyleSheet("background: transparent; border: 0;")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light, base, dark, _g, _n = CARD_SKINS[self.skin]
        if self.active:
            p.setPen(QPen(QColor(DASH.ink), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(1, 1, 26, 26))
        g = QLinearGradient(0, 0, 28, 28)
        g.setColorAt(0, QColor(light))
        g.setColorAt(1, QColor(dark))
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.8), 1.5))
        p.setBrush(QBrush(g))
        p.drawEllipse(QRectF(5, 5, 18, 18))


class PeriodTile(QPushButton):
    """«Ай сайын 4 990 ₸» / «Жылына 49 900 ₸ · 2 ай тегін» таңдау плиткасы."""

    def __init__(self, per: dict):
        super().__init__()
        self.key = per["key"]
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(72)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(1)
        self.small = QLabel(per["label"])
        self.price = QLabel(tenge(per["price"]))
        self.note = QLabel(per.get("note") or "")
        for lb in (self.small, self.price, self.note):
            lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay.addWidget(lb)
        self.note.setVisible(bool(per.get("note")))
        self.toggled.connect(self._style)
        self._style(False)

    def _style(self, on: bool) -> None:
        bg = DASH.ink if on else "rgba(255, 255, 255, 150)"
        fg = DASH.cream if on else DASH.ink
        self.setStyleSheet(f"QPushButton {{ background: {bg}; border-radius: 14px;"
                           f" border: 1px solid {'transparent' if on else 'rgba(42,26,20,25)'}; }}")
        self.small.setStyleSheet(f"color: {fg}; font-size: 11.5px; font-weight: 600; background: transparent;")
        self.price.setStyleSheet(f"color: {fg}; font-size: 16px; font-weight: 800; background: transparent;")
        self.note.setStyleSheet(f"color: {'#f3c870' if on else DASH.mint}; font-size: 11px; font-weight: 700;"
                                " background: transparent;")


class ProgressBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self.value = 0.0

    def set_value(self, v: float) -> None:
        self.value = v
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.rgba(42, 26, 20, 0.1))
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        p.setBrush(QColor(DASH.clay))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self.value, self.height()), 3, 3)


# ───────────────────────── Терезе ─────────────────────────

class CheckoutOverlay(Overlay):
    paid = pyqtSignal(dict)
    finished = pyqtSignal()
    logout_requested = pyqtSignal()

    def __init__(self, host: QWidget, api: Api, session: Session, locked: bool = False,
                 billing: dict | None = None, payer: str = "", email: str = ""):
        super().__init__(host, width=1180, closable=not locked, dim=0.30)
        self.api, self.session, self.locked = api, session, locked
        self.billing = billing or {}
        self.payer, self.email = payer, email
        self.period = "month"
        self.quote: dict | None = None
        self._quote_seq = 0
        self.card.set_tone("strong")
        self.card.radius = 30
        self._build()

    # ── құрылым ──

    def _build(self) -> None:
        b = self.card.body()
        b.setSpacing(16)
        bar = QHBoxLayout()
        brand = QLabel()
        brand.setTextFormat(Qt.TextFormat.RichText)
        brand.setText(f'<span style="color:{DASH.cream}; font-weight:700;">&nbsp;DalaCarbon</span>'
                      f' <span style="color:#f3c870; font-weight:800;">Pay&nbsp;</span>')
        brand.setStyleSheet(f"background: {DASH.ink}; border-radius: 13px; padding: 5px 10px; font-size: 13px;")
        bar.addWidget(brand)
        bar.addStretch(1)
        secure = QLabel("🔒  Карта деректері серверге жіберілмейді · ДЕМО режим")
        secure.setStyleSheet("color: rgba(42,26,20,150); font-size: 12px; font-weight: 600;")
        bar.addWidget(secure)
        bar.addStretch(1)
        if self.locked:
            bar.addWidget(Button("Шығу", "outline-ink", "logout", self.logout_requested.emit, small=True,
                                 icon_color=DASH.clay_deep))
        else:
            bar.addWidget(IconButton("x", "Жабу", on_click=self.close_overlay))
        b.addLayout(bar)
        self.title = label("", "h1")
        self.sub = label("", "sub")
        b.addWidget(self.title)
        b.addWidget(self.sub)
        self.grid = QWidget()
        cols = QHBoxLayout(self.grid)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(18)
        cols.addLayout(self._stage(), 10)
        cols.addWidget(self._pay_panel(), 9)
        order = QScrollArea()  # жазылым бағаны ұзын — сайттағыдай өз ішінде айналады
        order.setWidgetResizable(True)
        order.setFrameShape(QFrame.Shape.NoFrame)
        order.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        order.setWidget(self._order_panel())
        clear_bg(order.viewport())
        order.setMinimumHeight(420)
        cols.addWidget(order, 10)
        b.addWidget(self.grid)
        self.result = QWidget()
        self._build_result()
        self.result.hide()
        b.addWidget(self.result)
        b.addLayout(self._steps())

    def _stage(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(14)
        payer = GlassCard(tone="plain", padding=(16, 10, 16, 10), spacing=0, with_shadow=False)
        payer.body().addWidget(label("Төлеуші", "faint"))
        self.payer_lbl = styled_label(self.payer, 14, 700)
        payer.body().addWidget(self.payer_lbl)
        col.addWidget(payer)
        self.bank = BankCard()
        col.addWidget(self.bank, 0, Qt.AlignmentFlag.AlignHCenter)
        sw = QHBoxLayout()
        sw.addStretch(1)
        self.swatches: list[_Swatch] = []
        for skin in CARD_SKINS:
            s = _Swatch(skin)
            s.clicked.connect(lambda _=False, k=skin: self._skin(k))
            self.swatches.append(s)
            sw.addWidget(s)
        sw.addStretch(1)
        col.addLayout(sw)
        flip = Button("Картаны аудару", "chip", "refresh", lambda: self.bank.flip(animate=self.session.prefs.motion),
                      icon_size=14)
        col.addWidget(flip, 0, Qt.AlignmentFlag.AlignHCenter)
        hint = label(f"Сынақ картасы: {cardlib.TEST_CARD}, кез келген болашақ мерзім, кез келген CVV.", "faint",
                     wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(hint)
        col.addStretch(1)
        self._skin("clay")
        return col

    def _pay_panel(self) -> GlassCard:
        panel = GlassCard(tone="plain", padding=20, spacing=12)
        head = QHBoxLayout()
        head.addWidget(label("Төлем деректері", "h2"), 1)
        head.addWidget(Pill("Қорғалған", "mint", "lock"))
        panel.body().addLayout(head)
        self.holder = QLineEdit()
        self.holder.setPlaceholderText("AIGERIM SEITOVA")
        self.holder.setMaxLength(60)
        self.number = QLineEdit()
        self.number.setPlaceholderText("0000 0000 0000 0000")
        self.number.setProperty("mono", True)
        self.number.setMaxLength(23)
        self.expiry = QLineEdit()
        self.expiry.setPlaceholderText("АА/ЖЖ")
        self.expiry.setMaxLength(5)
        self.expiry.setProperty("mono", True)
        self.cvv = QLineEdit()
        self.cvv.setPlaceholderText("•••")
        self.cvv.setMaxLength(4)
        self.cvv.setEchoMode(QLineEdit.EchoMode.Password)
        self.fields = {
            "holder": Field("Карта иесі", self.holder, label_role="muted"),
            "number": Field("Карта нөмірі", self.number, label_role="muted"),
            "expiry": Field("Мерзімі", self.expiry, label_role="muted"),
            "cvv": Field("CVV", self.cvv, label_role="muted"),
        }
        panel.body().addWidget(self.fields["holder"])
        panel.body().addWidget(self.fields["number"])
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.fields["expiry"])
        row.addWidget(self.fields["cvv"])
        panel.body().addLayout(row)
        rec = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon_pixmap("mail", DASH.ink, 17))
        rec.addWidget(ic)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(styled_label("Түбіртекті email-ге жіберу", 13, 700))
        self.email_lbl = label(self.email, "faint")
        texts.addWidget(self.email_lbl)
        rec.addLayout(texts, 1)
        self.receipt_toggle = Toggle(True)
        rec.addWidget(self.receipt_toggle)
        panel.body().addLayout(rec)
        self.error = label("", "error", wrap=True)
        self.error.hide()
        panel.body().addWidget(self.error)
        panel.body().addStretch(1)
        self.pay_btn = Button("Төлеу", "ink", "lock", self._pay)
        self.pay_btn.setMinimumHeight(52)
        self.pay_btn.setEnabled(False)
        panel.body().addWidget(self.pay_btn)
        self.holder.textChanged.connect(self._on_holder)
        self.number.textEdited.connect(self._on_number)
        self.expiry.textEdited.connect(self._on_expiry)
        self.cvv.textEdited.connect(self._on_cvv)
        self.cvv.installEventFilter(self)
        return panel

    def _order_panel(self) -> GlassCard:
        panel = GlassCard(tone="plain", padding=20, spacing=12)
        head = QHBoxLayout()
        head.addWidget(label("Жазылым", "h2"), 1)
        self.status_pill = Pill("", "mint")
        head.addWidget(self.status_pill)
        panel.body().addLayout(head)
        product = GlassCard(tone="glass", padding=12, spacing=0, with_shadow=False)
        pr = QHBoxLayout()
        pr.setSpacing(12)
        tile = _LogoBadge()
        pr.addWidget(tile)
        pt = QVBoxLayout()
        pt.setSpacing(1)
        self.product_name = styled_label("DalaCarbon AI", 14, 800)
        pt.addWidget(self.product_name)
        pt.addWidget(label("Толық қолжетімділік · компьютер + мобильді қосымша", "faint", wrap=True))
        pr.addLayout(pt, 1)
        product.body().addLayout(pr)
        panel.body().addWidget(product)
        self.features = QVBoxLayout()
        self.features.setSpacing(4)
        panel.body().addLayout(self.features)
        self.periods_row = QHBoxLayout()
        self.periods_row.setSpacing(10)
        panel.body().addLayout(self.periods_row)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("background: rgba(47, 153, 99, 26); color: #1f6e45; border-radius: 12px;"
                                " padding: 9px 12px; font-size: 12.5px;")
        panel.body().addWidget(self.note)
        promo = QHBoxLayout()
        self.promo = QLineEdit()
        self.promo.setPlaceholderText("Промокод")
        self.promo.setMaxLength(20)
        self.promo.addAction(icon("tag", DASH.ink, 15), QLineEdit.ActionPosition.LeadingPosition)
        promo.addWidget(self.promo, 1)
        promo.addWidget(Button("Қолдану", "glass", on_click=self._apply_promo))
        panel.body().addLayout(promo)
        self.promo_err = label("", "error")
        self.promo_err.hide()
        panel.body().addWidget(self.promo_err)
        self.sum_rows = QVBoxLayout()
        self.sum_rows.setSpacing(6)
        panel.body().addLayout(self.sum_rows)
        self.promo.returnPressed.connect(self._apply_promo)
        return panel

    def _steps(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        self.step_labels: dict[str, QLabel] = {}
        for i, (key, text) in enumerate((("trial", "Тегін кезең"), ("pay", "Төлем"), ("done", "Дайын"))):
            if i:
                line = QWidget()
                line.setFixedSize(40, 2)
                line.setStyleSheet("background: rgba(42, 26, 20, 40);")
                row.addWidget(line, 0, Qt.AlignmentFlag.AlignVCenter)
            lb = QLabel(text)
            self.step_labels[key] = lb
            row.addWidget(lb)
        row.addStretch(1)
        self._set_step("pay")
        return row

    def _set_step(self, active: str) -> None:
        order = ["trial", "pay", "done"]
        for key, lb in self.step_labels.items():
            if order.index(key) < order.index(active):
                css = "background: rgba(47,153,99,30); color: #1f6e45;"
                lb.setText("✓ " + lb.text().lstrip("✓ "))
            elif key == active:
                css = f"background: {DASH.ink}; color: {DASH.cream};"
            else:
                css = "background: rgba(255,255,255,160); color: rgba(42,26,20,130);"
            lb.setStyleSheet(css + " border-radius: 13px; padding: 5px 12px; font-size: 12px; font-weight: 700;")

    def _build_result(self) -> None:
        lay = QHBoxLayout(self.result)
        lay.setContentsMargins(20, 10, 20, 10)
        lay.setSpacing(36)
        self.result_card = BankCard()
        lay.addWidget(self.result_card, 0, Qt.AlignmentFlag.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(10)
        self.progress = ProgressBar()
        box.addWidget(self.progress)
        self.status_title = styled_label("Төлем өңделуде…", 22, 800)
        self.status_sub = label("Банкпен қауіпсіз байланыс орнатылуда", "muted")
        box.addWidget(self.status_title)
        box.addWidget(self.status_sub)
        self.receipt_box = QVBoxLayout()
        self.receipt_box.setSpacing(6)
        box.addLayout(self.receipt_box)
        self.actions = QHBoxLayout()
        self.finish_btn = Button("Қосымшаға өту" if self.locked else "Дайын", "ink", on_click=self._finish)
        self.again_btn = Button("Тағы төлеу", "outline-ink", on_click=self._again)
        self.actions.addWidget(self.finish_btn)
        if not self.locked:
            self.actions.addWidget(self.again_btn)
        self.actions.addStretch(1)
        box.addLayout(self.actions)
        box.addStretch(1)
        lay.addLayout(box, 1)

    # ── ашылу ──

    def on_open(self) -> None:
        self.grid.show()
        self.result.hide()
        self._set_step("pay")
        self._load_billing()
        self.holder.setFocus()

    def _load_billing(self) -> None:
        run_async(self.api.billing, self._apply_billing, lambda e: self._show_error(e.message))

    def _apply_billing(self, billing: dict) -> None:
        self.billing = billing
        status = billing["status"]
        locked = self.locked or status["state"] == "expired"
        self.title.setText("Тегін кезең аяқталды" if locked else "Жазылымды рәсімдеу")
        self.sub.setText("DalaCarbon AI-ды жалғастыру үшін жазылымды төлеңіз — деректеріңіз сақталған"
                         if locked else "Кезеңді таңдап, карта деректерін енгізіңіз")
        tone = {"trial": "mint", "active": "mint", "expired": "clay"}[status["state"]]
        self.status_pill.setText(status["label"])
        self.status_pill.set_tone(tone)
        self.product_name.setText(billing["product"]["name"])
        clear_layout(self.features)
        for f in billing["product"]["features"]:
            row = QHBoxLayout()
            ok = QLabel()
            ok.setPixmap(icon_pixmap("check", DASH.mint, 15))
            row.addWidget(ok)
            row.addWidget(label(f, None), 1)
            self.features.addLayout(row)
        clear_layout(self.periods_row)
        self.period_tiles: dict[str, PeriodTile] = {}
        for per in billing["periods"]:
            t = PeriodTile(per)
            t.clicked.connect(lambda _=False, k=per["key"]: self._select_period(k))
            self.period_tiles[per["key"]] = t
            self.periods_row.addWidget(t, 1)
        self.note.setVisible(status["state"] == "trial")
        self.note.setText(f"◷  Тегін кезең {status['until']} дейін. Қазір төлесеңіз, жазылым сол күннен кейін "
                          "басталады — тегін күндер жоғалмайды.")
        self._select_period(self.period if self.period in self.period_tiles else "month")
        self.place()

    def _select_period(self, key: str) -> None:
        self.period = key
        for k, t in getattr(self, "period_tiles", {}).items():
            t.setChecked(k == key)
        self._fetch_quote()

    # ── сома ──

    def _fetch_quote(self, promo: str | None = None) -> None:
        self._quote_seq += 1
        seq = self._quote_seq
        promo = self.promo.text().strip() if promo is None else promo

        def done(res: dict) -> None:
            if seq != self._quote_seq:
                return  # ескі жауап — елемейміз
            self.quote = res["quote"]
            self.promo_err.hide()
            self._render_sum()

        def failed(err: ApiError) -> None:
            if seq != self._quote_seq:
                return
            if err.errors.get("promo"):
                self.promo_err.setText(err.errors["promo"])
                self.promo_err.show()
                self.promo.clear()
                self._fetch_quote("")
            else:
                self._show_error(err.message)

        run_async(lambda: self.api.quote(self.period, promo), done, failed)

    def _apply_promo(self) -> None:
        self._fetch_quote()

    def _render_sum(self) -> None:
        clear_layout(self.sum_rows)
        q = self.quote or {}
        rows = [("Аралық сома", tenge(q.get("subtotal", 0)), False)]
        if q.get("discount"):
            rows.append((f"Жеңілдік {q.get('promo') or ''}", "−" + tenge(q["discount"]), False))
        rows.append(("Барлығы", tenge(q.get("total", 0)), True))
        for key, value, total in rows:
            r = QHBoxLayout()
            k = styled_label(key, 15 if total else 13, 800 if total else 500,
                             DASH.ink if total else "rgba(42,26,20,0.65)")
            v = styled_label(value, 22 if total else 13.5, 800 if total else 700,
                             DASH.mint if value.startswith("−") else DASH.ink)
            r.addWidget(k, 1)
            r.addWidget(v)
            self.sum_rows.addLayout(r)
        self.pay_btn.setText(f"Төлеу {tenge(q.get('total', 0))}")
        self._validate(silent=True)

    # ── өрістер ──

    def _on_holder(self, text: str) -> None:
        self.bank.holder = text
        self.bank.update()
        self._validate(silent=True)

    def _on_number(self, text: str) -> None:
        digits = cardlib.only_digits(text)[: cardlib.MAX_DIGITS]
        grouped = cardlib.group_card(digits)
        if grouped != text:
            self.number.setText(grouped)
        self.bank.number = digits
        self.bank.brand = cardlib.card_brand(digits)
        self.bank.update()
        self._validate(silent=True)

    def _on_expiry(self, text: str) -> None:
        formatted = cardlib.format_expiry(text)
        if formatted != text:
            self.expiry.setText(formatted)
        self.bank.expiry = formatted
        self.bank.update()
        self._validate(silent=True)

    def _on_cvv(self, text: str) -> None:
        digits = cardlib.only_digits(text)[:4]
        if digits != text:
            self.cvv.setText(digits)
        self.bank.cvv = digits
        self.bank.update()
        self._validate(silent=True)

    def eventFilter(self, obj, e) -> bool:
        """CVV өрісіне кіргенде карта аударылады, шыққанда — қайта алдына."""
        if obj is self.cvv:
            if e.type() == e.Type.FocusIn:
                self.bank.flip(True, self.session.prefs.motion)
            elif e.type() == e.Type.FocusOut:
                self.bank.flip(False, self.session.prefs.motion)
        return super().eventFilter(obj, e)

    def _skin(self, skin: str) -> None:
        self.bank.set_skin(skin)
        for s in self.swatches:
            s.active = s.skin == skin
            s.update()

    def _validate(self, silent: bool = False) -> bool:
        errors = cardlib.validate(self.number.text(), self.holder.text(), self.expiry.text(), self.cvv.text())
        ok = not errors and self.quote is not None
        self.pay_btn.setEnabled(ok)
        if not silent:
            for key, f in self.fields.items():
                f.set_error(errors.get(key))
        return ok

    def _show_error(self, message: str) -> None:
        self.error.setText(message)
        self.error.setVisible(bool(message))

    # ── төлеу ──

    def _pay(self) -> None:
        self._show_error("")
        if not self._validate(silent=False) or self.quote is None:
            return
        payload = {
            **cardlib.safe_payload(self.number.text(), self.holder.text()),
            "period": self.period, "promo": self.quote.get("promo") or "",
            "expected_total": self.quote["total"], "email_receipt": self.receipt_toggle.isChecked(),
        }
        self.pay_btn.set_busy(True, "Төлем өңделуде…")
        self._start_processing()

        def done(res: dict) -> None:
            QTimer.singleShot(max(0, PROCESS_MS - self._elapsed()), lambda: self._success(res))

        def failed(err: ApiError) -> None:
            self.pay_btn.set_busy(False)
            self.grid.show()
            self.result.hide()
            self._set_step("pay")
            if err.status == 409:
                self._fetch_quote()
            for k, msg in err.errors.items():
                key = "number" if k == "card_number" else k
                if key in self.fields:
                    self.fields[key].set_error(msg)
            self._show_error(err.message)

        run_async(lambda: self.api.pay(payload), done, failed)

    def _start_processing(self) -> None:
        from time import monotonic

        self._t0 = monotonic()
        rc = self.result_card
        rc.skin, rc.number, rc.holder, rc.expiry, rc.brand = (self.bank.skin, self.bank.number, self.bank.holder,
                                                               self.bank.expiry, self.bank.brand)
        rc.flip(False, animate=False)
        self.grid.hide()
        self.result.show()
        clear_layout(self.receipt_box)
        self.finish_btn.hide()
        self.again_btn.hide()
        self.status_title.setText("Төлем өңделуде…")
        self.status_sub.setText("Банкпен қауіпсіз байланыс орнатылуда")
        anim = QVariantAnimation(self)
        anim.setDuration(PROCESS_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(0.92)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda v: self.progress.set_value(float(v)))
        anim.start()
        self._progress_anim = anim
        self.place()

    def _elapsed(self) -> int:
        from time import monotonic

        return int((monotonic() - getattr(self, "_t0", monotonic())) * 1000)

    def _success(self, res: dict) -> None:
        self.pay_btn.set_busy(False)
        self.progress.set_value(1.0)
        r = res["receipt"]
        self.status_title.setText("✓  Төлем қабылданды")
        self.status_sub.setText(f"Жазылым {r['valid_until']} дейін белсенді. Рақмет!")
        for key, value in (("Түбіртек №", r["receipt_no"]), ("Жазылым", f"{r['plan_name']} · {r['period_label']}"),
                           ("Карта", r["card"]), ("Барлығы", tenge(r["total"])),
                           ("Мерзімі", f"{r['valid_until']} дейін")):
            row = QHBoxLayout()
            row.addWidget(label(key, "muted"), 1)
            row.addWidget(styled_label(value, 13.5, 700))
            self.receipt_box.addLayout(row)
        self.finish_btn.show()
        self.again_btn.setVisible(not self.locked)
        self._set_step("done")
        for f in (self.number, self.expiry, self.cvv):
            f.clear()  # карта деректері жадта қалмасын
        self.bank.number = self.bank.cvv = self.bank.expiry = ""
        self.bank.update()
        self.quote = None
        if "billing" in res:
            self.billing = res["billing"]
        self.paid.emit(res)
        self.place()

    def _finish(self) -> None:
        self.close_overlay()
        self.finished.emit()

    def _again(self) -> None:
        self.on_open()

    def place(self) -> None:
        self.setGeometry(self.host.rect())
        w = min(1180, self.host.width() - 40)
        self.card.setFixedWidth(w)
        self.card.adjustSize()
        h = min(self.card.sizeHint().height(), self.height() - 30)
        self.card.setGeometry((self.width() - w) // 2, max(15, (self.height() - h) // 2), w, h)


class _LogoBadge(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(46, 46)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, 46, 46)
        g.setColorAt(0, QColor(DASH.clay_2))
        g.setColorAt(1, QColor(DASH.clay_deep))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        draw_logo(p, QRectF(10, 10, 26, 26), "#fff6ef", "#fff6ef")
