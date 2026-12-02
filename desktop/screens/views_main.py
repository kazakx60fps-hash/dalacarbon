"""Басқару тақтасының бөлімдері (1): Шолу, Талдау, Алқаптар, Кесте.

Әр бөлім — бұрынғы dashboard.html-дегі <section class="d3-view"> баламасы. Деректер `/api/v1/dashboard`
жауабынан алынады; бөлім `refresh(data)` арқылы жаңарады, `on_enter()` ашылғанда анимацияны қайталайды.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..formatting import day_label, group, number, parse_date, usd
from ..theme import DASH, font
from ..widgets.base import (
    Button,
    GlassCard,
    IconButton,
    IconTile,
    Odometer,
    Pill,
    Segmented,
    clear_bg,
    clear_layout,
    label,
    styled_label,
)
from ..widgets.calendar import EventList, MonthGrid, WeekStrip
from ..widgets.charts import DONUT_COLORS, DonutChart, IncomeBar, LineChart, ProgressRing, Sparkline

if TYPE_CHECKING:
    from .dashboard import DashboardWindow

RANGES = [("3", "3 ай"), ("6", "6 ай"), ("12", "12 ай")]


# ───────────────────────── Ортақ бөліктер ─────────────────────────

class View(QScrollArea):
    """Айналдырылатын бөлім: тақырып (h1 + сипаттама + әрекеттер) және мазмұн."""

    title = ""

    def __init__(self, ctx: "DashboardWindow"):
        super().__init__()
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QWidget()
        clear_bg(self.inner)
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(36, 30, 36, 40)
        self.lay.setSpacing(20)
        self.setWidget(self.inner)
        clear_bg(self.viewport())

    def header(self, title: str, sub: str | QWidget, actions: list[QWidget] | None = None,
               extra: QWidget | None = None) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        h1 = label(title, "h1")
        h1.setWordWrap(True)
        left.addWidget(h1)
        if isinstance(sub, QWidget):
            left.addWidget(sub)
        else:
            left.addWidget(label(sub, "sub", wrap=True))
        if extra is not None:
            hold = QHBoxLayout()
            hold.addWidget(extra)
            hold.addStretch(1)
            left.addLayout(hold)
        row.addLayout(left, 1)
        for a in actions or []:
            row.addWidget(a, 0, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(row)
        return h1

    def on_enter(self) -> None:
        self.verticalScrollBar().setValue(0)

    def refresh(self, data: dict) -> None:  # noqa: B027 — бөлімдер қажетінше қайта жазады
        """Деректер жаңарғанда."""


def panel_head(title: str, sub: str = "", tools: list[QWidget] | None = None) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    box = QVBoxLayout()
    box.setSpacing(3)
    box.addWidget(label(title, "h2"))
    if sub:
        box.addWidget(label(sub, "muted", wrap=True))
    row.addLayout(box, 1)
    for t in tools or []:
        row.addWidget(t, 0, Qt.AlignmentFlag.AlignTop)
    return row


def legend(items: list[tuple[str, str]]) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(16)
    for color, text in items:
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
        row.addWidget(dot)
        row.addWidget(label(text, "muted"))
    row.addStretch(1)
    return row


class ClickCard(GlassCard):
    """Басылатын шыны карта (жылдам әрекеттер)."""

    def __init__(self, on_click, tone: str = "glass", padding: int = 16):
        super().__init__(tone=tone, padding=padding)
        self._on_click = on_click
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self._on_click()

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._on_click()
        else:
            super().keyPressEvent(e)


# KPI карточкаларының спарклайндары (сайттағы SVG жолдарының y мәндері)
SPARKS = {
    "map": [30, 27, 28, 22, 23, 15, 13, 6], "co2": [28, 30, 24, 25, 18, 19, 10, 8],
    "coin": [10, 14, 12, 20, 17, 24, 22, 30], "signal": [24, 22, 25, 16, 18, 12, 13, 7],
}


class KpiCard(GlassCard):
    def __init__(self, ic: str, title: str, value: float, fmt: str, delta: str, note: str, hot: bool = False):
        super().__init__(tone="hot" if hot else "glass", padding=18, spacing=6)
        fg = "#ffffff" if hot else DASH.ink
        top = QHBoxLayout()
        top.addWidget(IconTile(ic, 34, 17, "hot" if hot else "soft"))
        top.addStretch(1)
        top.addWidget(Pill(delta, "glass" if hot else "up", "trend-up", 11))
        self.body().addLayout(top)
        self.value = Odometer(value, fmt)
        self.value.setFont(font(30, 700))
        self.value.setStyleSheet(f"color: {fg}; background: transparent;")
        self.body().addSpacing(4)
        self.body().addWidget(self.value)
        bottom = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(2)
        t = styled_label(title, 12.5, 700, fg, wrap=True)
        n = styled_label(note, 11.5, 500, "rgba(255,255,255,0.78)" if hot else DASH.ink, wrap=True)
        if not hot:
            n.setStyleSheet("color: rgba(42, 26, 20, 140); background: transparent;")
        texts.addWidget(t)
        texts.addWidget(n)
        bottom.addLayout(texts, 1)
        self.spark = Sparkline([36 - v for v in SPARKS[ic]], "#ffffff" if hot else DASH.clay)
        bottom.addWidget(self.spark, 0, Qt.AlignmentFlag.AlignBottom)
        self.body().addLayout(bottom)
        self.setMinimumHeight(176)

    def play(self, motion: bool) -> None:
        self.value.play(motion)
        self.spark.animated = motion
        self.spark.replay()


def kpi_row(n: dict) -> tuple[QHBoxLayout, list[KpiCard]]:
    cards = [
        KpiCard("map", "Пилоттық алаң, га", n["area_raw"], "int", "12%", "Базалық сценарий"),
        KpiCard("co2", "Таза секвестрация, т CO₂e/жыл", n["net_raw"], "int", "8%", "15% буферден кейін"),
        KpiCard("coin", "Фермер табысы / жыл", n["farmer_raw"], "money", "5%", "Түсімнің 75%-ы", hot=True),
        KpiCard("signal", "Деректер толықтығы", 99.2, "pct", "0,4%", "Sentinel-2 · соңғы 30 күн"),
    ]
    row = QHBoxLayout()
    row.setSpacing(16)
    for c in cards:
        row.addWidget(c, 1)
    return row, cards


def series_tail(series: list[dict], months: int) -> list[dict]:
    """Соңғы N ай (бүгінгі айға дейін)."""
    return series[-months:]


def chart_sub(series: list[dict], months: int) -> str:
    tail = series_tail(series, months)
    total = sum(s["measured"] for s in tail)
    fc = sum(s["forecast"] for s in tail) or 1
    diff = (total - fc) / fc * 100
    sign = "+" if diff >= 0 else "−"
    return f"Соңғы {months} айда {group(total)} т CO₂e · болжамнан {sign}{group(abs(diff), 1)}%"


# ───────────────────────── Шолу ─────────────────────────

class OverviewView(View):
    title = "Шолу"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        d = data["data"]
        n = data["numbers"]
        user = data["user"]
        todo = sum(1 for m in data["inbox"] if m.get("unread")) + len(data["notifs"])
        status = d["billing"]["status"]
        trial = None
        if status["state"] == "trial":
            trial = QPushButton(f"◷  Тегін кезең: {status['days_left']} күн қалды   Төлеу")
            trial.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            soon = status["days_left"] <= 7
            trial.setStyleSheet(
                f"QPushButton {{ border-radius: 14px; padding: 6px 12px; font-size: 12px; font-weight: 700;"
                f" color: {'#ffffff' if soon else DASH.ink};"
                f" background: {DASH.clay if soon else 'rgba(255, 249, 245, 190)'};"
                f" border: 1px solid rgba(255,255,255,150); }}")
            trial.clicked.connect(self.ctx.open_checkout)
        self.header(f"{data['greeting']}, {user['display_name']}",
                    f"{data['today_label']} · {todo} іс назарыңызды күтеді",
                    [Button("Белсенділік журналы", "glass", "clock", self.ctx.open_drawer),
                     Button("Алқап қосу", "ink", "plus", self.ctx.open_parcel_dialog)], extra=trial)
        hero_row = QHBoxLayout()
        hero_row.setSpacing(18)
        hero_row.addWidget(self._hero(d), 13)
        hero_row.addWidget(self._calendar(data), 9)
        self.lay.addLayout(hero_row)
        row, self.kpis = kpi_row(n)
        self.lay.addLayout(row)
        self.lay.addLayout(self._quick(data))
        charts = QHBoxLayout()
        charts.setSpacing(18)
        charts.addWidget(self._chart_panel(d), 13)
        charts.addWidget(self._donut_panel(d, n), 9)
        self.lay.addLayout(charts)
        self.lay.addStretch(1)
        self.on_enter()

    def _hero(self, d: dict) -> GlassCard:
        card = GlassCard(tone="hot", padding=(30, 26, 26, 26))
        row = QHBoxLayout()
        row.setSpacing(10)
        body = QVBoxLayout()
        body.setSpacing(14)
        year = parse_date(d["today"]).year
        count = len(d["parcels"]) or 4
        pill = Pill(f"{year} маусымы · {count} учаске бақылауда", "glass", "dot")
        body.addWidget(pill)
        h2 = QLabel()
        h2.setTextFormat(Qt.TextFormat.RichText)
        h2.setWordWrap(True)
        serif = font(40, 400, "serif", italic=True).family()
        h2.setText('<span style="font-size:38px; font-weight:700; color:#ffffff;">Алқаптарыңыз биыл '
                   f'<span style="font-family:\'{serif}\'; font-style:italic; font-weight:400;">жақсы</span> '
                   'нәтиже көрсетуде</span>')
        body.addWidget(h2)
        body.addWidget(styled_label("Маусымдық MRV жоспарының 68%-ы орындалды, үш учаске верификацияға дайын.",
                                    14.5, 500, "#ffffff", wrap=True))
        stats = QHBoxLayout()
        stats.setSpacing(28)
        self.hero_odos: list[Odometer] = []
        for value, fmt, text in ((4, "int", "учаске"), (12, "int", "сынама"), (98, "pct0", "уақытында")):
            box = QVBoxLayout()
            box.setSpacing(0)
            o = Odometer(value, fmt)
            o.setFont(font(24, 700))
            o.setStyleSheet("color: #ffffff; background: transparent;")
            self.hero_odos.append(o)
            box.addWidget(o)
            box.addWidget(styled_label(text, 12, 500, "rgba(255,255,255,0.8)"))
            stats.addLayout(box)
        stats.addStretch(1)
        body.addLayout(stats)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addWidget(Button("Жоспарды көру", "light", "arrow-ur", lambda: self.ctx.go("schedule"), trailing=True))
        actions.addWidget(Button("Алқап қосу", "outline", "plus", self.ctx.open_parcel_dialog))
        actions.addStretch(1)
        body.addLayout(actions)
        row.addLayout(body, 1)
        self.ring = ProgressRing(68, size=230)
        self.ring.set_motion(self.ctx.motion)
        row.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body().addLayout(row)
        return card

    def _calendar(self, data: dict) -> GlassCard:
        d = data["data"]
        today = parse_date(d["today"])
        events = d["events"]
        card = GlassCard(tone="strong", padding=22)
        head = QHBoxLayout()
        head.setSpacing(12)
        self.cal_day = styled_label(f"{today.day:02d}", 46, 700, DASH.clay)
        head.addWidget(self.cal_day)
        meta = QVBoxLayout()
        meta.setSpacing(2)
        self.cal_weekday = styled_label(day_label(today).split(",")[0], 16, 700)
        self.cal_meta = label("", "muted")
        meta.addWidget(self.cal_weekday)
        meta.addWidget(self.cal_meta)
        head.addLayout(meta, 1)
        head.addWidget(IconButton("calendar", "Толық кестені ашу", on_click=lambda: self.ctx.go("schedule")))
        card.body().addLayout(head)
        week = WeekStrip(today, events)
        card.body().addWidget(week)
        self.today_events = EventList()
        card.body().addWidget(self.today_events)
        card.body().addStretch(1)

        def show(day: date) -> None:
            evs = events.get(day.isoformat(), [])
            self.cal_day.setText(f"{day.day:02d}")
            self.cal_weekday.setText(day_label(day).split(",")[0])
            self.cal_meta.setText(f"{data['month_label']} · {len(evs)} оқиға")
            self.today_events.set_events(evs)

        week.day_selected.connect(show)
        show(today)
        return card

    def _quick(self, data: dict) -> QGridLayout:
        unread = sum(1 for m in data["inbox"] if m.get("unread"))
        provider = "Sentinel-2" if data["data"]["ndvi"]["provider"] == "sentinel" else "MODIS"
        items = [
            ("plus", "Алқап қосу", "Жаңа учаскені тіркеу", self.ctx.open_parcel_dialog),
            ("refresh", "Спутник суретін жаңарту", "NDVI қабатын қайта жүктеу", self.ctx.refresh_satellite),
            ("download", "Есепті жүктеу", "CSV · Excel-де ашылады", self.ctx.download_report),
            ("mail", "Хабарларды оқу", f"{unread} оқылмаған", lambda: self.ctx.go("inbox")),
            ("map", "NDVI картасы", f"Қазақстан · {provider}", lambda: self.ctx.go("ndvi")),
            ("help", "Көмек және іздеу", "Ctrl + K", self.ctx.open_palette),
        ]
        grid = QGridLayout()
        grid.setSpacing(14)
        for i, (ic, title, sub, fn) in enumerate(items):
            card = ClickCard(fn)
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(IconTile(ic, 38, 18, "clay"))
            box = QVBoxLayout()
            box.setSpacing(1)
            box.addWidget(styled_label(title, 13.5, 700))
            box.addWidget(label(sub, "muted"))
            row.addLayout(box, 1)
            card.body().addLayout(row)
            grid.addWidget(card, i // 3, i % 3)
        return grid

    def _chart_panel(self, d: dict) -> GlassCard:
        card = GlassCard(padding=22)
        self.range = Segmented(RANGES, "6")
        self.chart_sub_lbl = label("", "muted")
        head = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(3)
        box.addWidget(label("Көміртегі жинақталуы", "h2"))
        box.addWidget(self.chart_sub_lbl)
        head.addLayout(box, 1)
        head.addWidget(self.range, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(Button("Есеп", "ink", "download", self.ctx.download_report, small=True), 0,
                       Qt.AlignmentFlag.AlignTop)
        card.body().addLayout(head)
        card.body().addLayout(legend([(DASH.clay, "Өлшенген"), (DASH.ink, "RothC болжамы")]))
        self.chart = LineChart(height=260)
        self.chart.animated = self.ctx.motion
        card.body().addWidget(self.chart, 1)

        def apply(key: str) -> None:
            months = int(key)
            self.chart.set_data(series_tail(d["series"], months), self.ctx.motion)
            self.chart_sub_lbl.setText(chart_sub(d["series"], months))

        self.range.changed.connect(apply)
        apply("6")
        return card

    def _donut_panel(self, d: dict, n: dict) -> GlassCard:
        card = GlassCard(padding=22)
        card.body().addLayout(panel_head("Учаскелер бойынша", "Таза секвестрация · бөлікті таңдаңыз"))
        holder = QWidget()
        holder.setMinimumHeight(230)
        self.donut = DonutChart(holder, 220)
        self.donut.animated = self.ctx.motion
        center = QVBoxLayout(holder)
        center.setContentsMargins(0, 0, 0, 0)
        center.addWidget(self.donut)
        overlay = QWidget(holder)
        ov = QVBoxLayout(overlay)
        ov.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.donut_value = styled_label(f"{n['net_total']} т", 22, 700)
        self.donut_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.donut_label = label("барлығы", "muted")
        self.donut_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov.addWidget(self.donut_value)
        ov.addWidget(self.donut_label)
        overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        holder.resizeEvent = lambda _e: overlay.setGeometry(holder.rect())  # type: ignore[method-assign]
        card.body().addWidget(holder)
        split = d["split"]
        self.donut.set_data([(s["name"], s["tonnes"]) for s in split])
        rows = QVBoxLayout()
        rows.setSpacing(4)
        self.split_rows: list[QPushButton] = []
        for i, s in enumerate(split):
            b = QPushButton()
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setStyleSheet("QPushButton { background: transparent; border: 0; border-radius: 10px; padding: 6px 4px;"
                            " text-align: left; } QPushButton:hover { background: rgba(255,255,255,120); }")
            lay = QHBoxLayout(b)
            lay.setContentsMargins(8, 4, 8, 4)
            dot = QLabel()
            dot.setFixedSize(9, 9)
            dot.setStyleSheet(f"background: {DONUT_COLORS[i % len(DONUT_COLORS)]}; border-radius: 4px;")
            lay.addWidget(dot)
            lay.addWidget(label(s["name"], "muted"), 1)
            lay.addWidget(styled_label(f"{group(s['tonnes'])} т", 13, 700))
            b.setMinimumHeight(34)
            b.clicked.connect(lambda _=False, k=i: self.donut.select(-1 if self.donut.active == k else k))
            rows.addWidget(b)
            self.split_rows.append(b)
        card.body().addLayout(rows)

        def on_select(i: int) -> None:
            if i < 0:
                self.donut_value.setText(f"{n['net_total']} т")
                self.donut_label.setText("барлығы")
            else:
                self.donut_value.setText(f"{group(split[i]['tonnes'])} т")
                self.donut_label.setText(split[i]["name"])

        self.donut.selected.connect(on_select)
        return card

    def on_enter(self) -> None:
        super().on_enter()
        m = self.ctx.motion
        for k in getattr(self, "kpis", []):
            k.play(m)
        for o in getattr(self, "hero_odos", []):
            o.play(m)
        if hasattr(self, "ring"):
            self.ring.animated = m
            self.ring.replay()
        if hasattr(self, "chart"):
            self.chart.animated = m
            self.chart.replay()
        if hasattr(self, "donut"):
            self.donut.animated = m
            self.donut.replay()


# ───────────────────────── Талдау ─────────────────────────

class AnalyticsView(View):
    title = "Талдау"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        d, n, user = data["data"], data["numbers"], data["user"]
        sub = QWidget()
        sl = QHBoxLayout(sub)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        sl.addWidget(label(f"{user['region_label']} · {user['farm_type_label']} ·", "sub"))
        badge = label("Демо деректер", "badge")
        sl.addWidget(badge)
        sl.addStretch(1)
        self.header("Талдау", sub, [Button("Есепті жүктеу", "ink", "download", self.ctx.download_report)])
        row, self.kpis = kpi_row(n)
        self.lay.addLayout(row)
        charts = QHBoxLayout()
        charts.setSpacing(18)
        chart_card = GlassCard(padding=22)
        self.range = Segmented(RANGES, "12")
        self.sub_lbl = label("", "muted")
        head = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(3)
        box.addWidget(label("Ай сайынғы секвестрация", "h2"))
        box.addWidget(self.sub_lbl)
        head.addLayout(box, 1)
        head.addWidget(self.range, 0, Qt.AlignmentFlag.AlignTop)
        chart_card.body().addLayout(head)
        chart_card.body().addLayout(legend([(DASH.clay, "Өлшенген"), (DASH.ink, "RothC болжамы")]))
        self.chart = LineChart(height=300)
        chart_card.body().addWidget(self.chart, 1)

        def apply(key: str) -> None:
            self.chart.set_data(series_tail(d["series"], int(key)), self.ctx.motion)
            self.sub_lbl.setText(chart_sub(d["series"], int(key)))

        self.range.changed.connect(apply)
        apply("12")
        charts.addWidget(chart_card, 13)
        charts.addWidget(self._income(d, n), 9)
        self.lay.addLayout(charts)
        self.lay.addStretch(1)
        self.on_enter()

    def _income(self, d: dict, n: dict) -> GlassCard:
        card = GlassCard(padding=22, spacing=14)
        card.body().addLayout(panel_head("1 гектардан түсетін табыс", "15% буфер шегерілген"))
        big = QHBoxLayout()
        big.setSpacing(8)
        big.addWidget(styled_label(n["revenue_per_ha"], 40, 700))
        big.addWidget(label("/ га / жыл", "muted"), 0, Qt.AlignmentFlag.AlignBottom)
        big.addStretch(1)
        card.body().addLayout(big)
        self.bar = IncomeBar(d.get("farmerShare", 0.75))
        card.body().addWidget(self.bar)
        for color, text, value in ((DASH.clay, "Фермер · 75%", n["farmer_per_ha"]),
                                   (DASH.ink, "DalaCarbon AI · 25%", n["platform_per_ha"])):
            row = QHBoxLayout()
            dot = QLabel()
            dot.setFixedSize(9, 9)
            dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
            row.addWidget(dot)
            row.addWidget(label(text, "muted"), 1)
            row.addWidget(styled_label(value, 14, 700))
            card.body().addLayout(row)
        card.body().addWidget(label(f"{n['net_per_ha']} т CO₂e × {n['price']} · Әдістеме: Verra VM0042 / VT0014 · "
                                    "RothC + ML", "faint", wrap=True))
        card.body().addStretch(1)
        return card

    def on_enter(self) -> None:
        super().on_enter()
        for k in getattr(self, "kpis", []):
            k.play(self.ctx.motion)
        if hasattr(self, "chart"):
            self.chart.animated = self.ctx.motion
            self.chart.replay()
            self.bar.animated = self.ctx.motion
            self.bar.replay()


# ───────────────────────── Алқаптар ─────────────────────────

class ParcelCard(GlassCard):
    def __init__(self, p: dict, on_delete):
        super().__init__(padding=(16, 12, 14, 12), spacing=0)
        self.parcel = p
        self.on_delete = on_delete
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(IconTile("sprout", 40, 20, "mint"))
        main = QVBoxLayout()
        main.setSpacing(2)
        main.addWidget(styled_label(p["name"], 14, 700))
        main.addWidget(label(f"{p['crop']} · {p['practice']}", "muted"))
        row.addLayout(main, 1)
        for value, unit, hot in ((number(p["area_ha"]), "га", False), (number(p["tonnes"]), "т CO₂e", False),
                                 (usd(p["farmer_usd"]), "жылына", True)):
            col = QVBoxLayout()
            col.setSpacing(0)
            v = styled_label(value, 15, 700, DASH.clay_deep if hot else DASH.ink)
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            u = label(unit, "faint")
            u.setAlignment(Qt.AlignmentFlag.AlignRight)
            col.addWidget(v)
            col.addWidget(u)
            holder = QWidget()
            holder.setLayout(col)
            holder.setMinimumWidth(84)
            row.addWidget(holder)
        self.delete_btn = IconButton("trash", f"«{p['name']}» алқабын өшіру", on_click=self._delete)
        row.addWidget(self.delete_btn)
        self.body().addLayout(row)
        self._armed = False

    def _delete(self) -> None:
        """Бірінші басу — растау сұрайды («Өшіру?»), екіншісі — өшіреді (3 секунд ішінде)."""
        if not self._armed:
            self._armed = True
            self.delete_btn.setText("Өшіру?")
            self.delete_btn.setStyleSheet("min-width: 72px; max-width: 72px; color: #a93a28; font-weight: 700;")
            QTimer.singleShot(3000, self._disarm)
            return
        self.delete_btn.setEnabled(False)
        self.on_delete(self.parcel)

    def _disarm(self) -> None:
        if self._armed and self.delete_btn.isEnabled():
            self._armed = False
            self.delete_btn.setText("")
            self.delete_btn.setStyleSheet("")


class ParcelsView(View):
    title = "Алқаптар"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        d, n = data["data"], data["numbers"]
        parcels = d["parcels"]
        self.parcel_cards: dict[int, ParcelCard] = {}
        self.header("Менің алқаптарым", f"Дерекқорда сақталады · бағалау {n['net_per_ha']} т CO₂e/га/жыл бойынша",
                    [Button("Алқап қосу", "ink", "plus", self.ctx.open_parcel_dialog)])
        sums = QHBoxLayout()
        sums.setSpacing(14)
        total_area = sum(p["area_ha"] for p in parcels)
        total_t = sum(p["tonnes"] for p in parcels)
        total_usd = sum(p["farmer_usd"] for p in parcels)
        for title, value, hot in (("Учаскелер", str(len(parcels)), False), ("Жалпы аудан", f"{number(round(total_area, 1))} га", False),
                                  ("Секвестрация / жыл", f"{number(round(total_t, 1))} т", False),
                                  ("Фермер табысы / жыл", usd(total_usd), True)):
            c = GlassCard(tone="hot" if hot else "glass", padding=(18, 14, 18, 16), spacing=4)
            c.body().addWidget(styled_label(title, 12, 500, "rgba(255,255,255,0.85)" if hot else "rgba(42,26,20,0.6)"))
            c.body().addWidget(styled_label(value, 24, 700, "#ffffff" if hot else DASH.ink))
            sums.addWidget(c, 1)
        self.lay.addLayout(sums)
        if not parcels:
            empty = GlassCard(padding=36, spacing=10)
            empty.body().setAlignment(Qt.AlignmentFlag.AlignCenter)
            tile = IconTile("layers", 56, 28, "clay")
            empty.body().addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
            t = label("Әзірге алқап жоқ", "h2")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.body().addWidget(t)
            s = label("Алғашқы учаскеңізді қосыңыз — жүйе секвестрация мен табысты бірден есептейді.", "muted", wrap=True)
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.body().addWidget(s)
            empty.body().addWidget(Button("Алқап қосу", "ink", "plus", self.ctx.open_parcel_dialog), 0,
                                   Qt.AlignmentFlag.AlignHCenter)
            self.lay.addWidget(empty)
        for p in parcels:
            card = ParcelCard(p, self.ctx.delete_parcel)
            self.parcel_cards[p["id"]] = card
            self.lay.addWidget(card)
        self.lay.addStretch(1)

    def scroll_to_parcel(self, parcel_id: int) -> None:
        card = self.parcel_cards.get(parcel_id)
        if card is not None:
            self.ensureWidgetVisible(card)


# ───────────────────────── Кесте ─────────────────────────

class ScheduleView(View):
    title = "Кесте"

    def refresh(self, data: dict) -> None:
        clear_layout(self.lay)
        d = data["data"]
        today = parse_date(d["today"])
        self.header("Кесте", f"{data['month_label']} · сынама алу, спутник суреттері және кездесулер")
        row = QHBoxLayout()
        row.setSpacing(18)
        month = GlassCard(padding=22)
        month.body().addWidget(label(data["month_label"], "h2"))
        grid = MonthGrid(today, d["events"])
        month.body().addWidget(grid)
        row.addWidget(month, 13)
        side = GlassCard(padding=22)
        self.day_title = label(day_label(today), "h2")
        side.body().addWidget(self.day_title)
        side.body().addWidget(label("Күнді таңдаңыз", "muted"))
        events = EventList(big=True)
        side.body().addWidget(events)
        side.body().addStretch(1)
        row.addWidget(side, 9, Qt.AlignmentFlag.AlignTop)
        self.lay.addLayout(row)
        self.lay.addStretch(1)

        def show(day: date) -> None:
            self.day_title.setText(day_label(day))
            events.set_events(d["events"].get(day.isoformat(), []))

        grid.day_selected.connect(show)
        show(today)
