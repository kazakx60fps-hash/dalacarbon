"""Дизайн жүйесі: түстер, қаріптер, радиустар және QSS стильдері.

Сайттағы екі тақырып сақталған:
  • AUTH — кіру/тіркелу беттері (қою жасыл шыны, алтын батырма) — бұрынғы app.css + auth3.css;
  • DASH — басқару тақтасы (саз-қызыл фон, кремді шыны карталар) — бұрынғы dash3.css + checkout.css.
Барлық виджет түстерді тек осы жерден алады: тақырыпты өзгерту үшін осы файлды түзету жеткілікті.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QFontDatabase


def rgba(r: int, g: int, b: int, a: float = 1.0) -> QColor:
    """CSS-тегідей rgba(r, g, b, a) → QColor (a — 0..1)."""
    return QColor(r, g, b, round(a * 255))


def hex_color(value: str, alpha: float = 1.0) -> QColor:
    c = QColor(value)
    c.setAlphaF(alpha)
    return c


def parse_color(value: "str | QColor") -> QColor:
    """«#d4553c», «rgba(255, 255, 255, 0.78)» (CSS сияқты, альфа 0..1) немесе QColor → QColor."""
    if isinstance(value, QColor):
        return QColor(value)
    text = value.strip()
    if text.startswith("rgb"):
        parts = [x.strip() for x in text[text.index("(") + 1:text.rindex(")")].split(",")]
        r, g, b = (int(float(x)) for x in parts[:3])
        a = float(parts[3]) if len(parts) > 3 else 1.0
        return rgba(r, g, b, a if a <= 1 else a / 255)
    return QColor(text)


def css(c: QColor) -> str:
    """QColor → QSS мәтіні (rgba)."""
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {c.alpha()})"


# ───────────────────────── Кіру беттерінің палитрасы (жасыл) ─────────────────────────

@dataclass(frozen=True)
class AuthPalette:
    bg: str = "#03100C"
    card: str = "#121E19"
    input: str = "#0B1511"
    line: str = "#2A3D34"
    line_strong: str = "#5E7369"
    sso: str = "#1A2923"
    sso_line: str = "#2E4239"
    text: str = "#ECF1EE"
    text_2: str = "#DCE5E0"
    muted: str = "#A9B8B0"
    muted_2: str = "#8FA198"
    placeholder: str = "#7E9088"
    gold: str = "#E0A93B"
    gold_hi: str = "#F2C46A"
    gold_lo: str = "#D9A23A"
    gold_btn_end: str = "#F0C978"
    ink: str = "#0B1F18"
    cream: str = "#F4F1EA"
    err: str = "#F04438"
    err_text: str = "#FDA29B"
    req: str = "#F97066"
    ok: str = "#8FD6B0"
    # фон градиенті (app2.css: қою жасыл түн)
    bg_top: str = "#0E2A1F"
    bg_mid: str = "#08201A"
    bg_bottom: str = "#03100C"
    globe: str = "#7FB98F"
    globe_dark: str = "#2F5E46"


# ───────────────────────── Басқару тақтасының палитрасы (саз-қызыл) ─────────────────────────

@dataclass(frozen=True)
class DashPalette:
    ink: str = "#2a1a14"
    clay: str = "#d4553c"
    clay_2: str = "#ec7b5c"
    clay_deep: str = "#a93a28"
    cream: str = "#fff6ef"
    mint: str = "#2f9963"
    gold: str = "#d79a2b"
    sky: str = "#3d6fd1"
    red: str = "#e0463a"
    # фондағы дақтар (d3-bg__blob)
    blob_1: str = "#c4573c"
    blob_2: str = "#f3c3a3"
    blob_3: str = "#e7845f"
    bg_base: str = "#e9a184"
    bg_light: str = "#f8d6c2"
    side_top: str = "#b4482f"
    side_bottom: str = "#8f3523"


AUTH = AuthPalette()
DASH = DashPalette()

# Жартылай мөлдір түстер (CSS-тегі --ink-2, --glass т.б.)
INK_2 = rgba(42, 26, 20, 0.64)
INK_3 = rgba(42, 26, 20, 0.44)
LINE = rgba(42, 26, 20, 0.09)
GLASS = rgba(255, 247, 241, 0.52)
GLASS_STRONG = rgba(255, 249, 245, 0.74)
GLASS_EDGE = rgba(255, 255, 255, 0.60)
SIDE = rgba(150, 66, 46, 0.58)
SHADOW = rgba(80, 30, 15, 0.45)

# Радиустар (dash3.css: --r-xl, --r-lg, --r-md)
R_XL, R_LG, R_MD, R_SM = 28, 22, 16, 12

# Карта (төлем) түстерінің «терілері»: (жарық, негізгі, қою, жарқыл)
CARD_SKINS = {
    "clay": ("#f08a66", "#d4553c", "#9f3322", rgba(169, 58, 40, 0.75), "Дала қызылы"),
    "steppe": ("#4cb47d", "#2f9963", "#145c3c", rgba(20, 92, 60, 0.70), "Дала жасылы"),
    "gold": ("#f3c870", "#d79a2b", "#95601a", rgba(149, 96, 26, 0.70), "Алтын"),
    "night": ("#5a4038", "#2a1a14", "#120a07", rgba(18, 10, 7, 0.80), "Түн"),
}

# Оқиға түрлерінің түсі (кестедегі сызықша): кездесу, спутник, сынама
EVENT_COLORS = {"meet": DASH.gold, "sat": DASH.sky, "sample": DASH.mint, "field": DASH.clay}
# Белсенділік иконкаларының тоны
TONES = {
    "mint": (rgba(47, 153, 99, 0.14), DASH.mint),
    "clay": (rgba(212, 85, 60, 0.14), DASH.clay),
    "gold": (rgba(215, 154, 43, 0.16), DASH.gold),
    "ink": (rgba(42, 26, 20, 0.08), DASH.ink),
    "sky": (rgba(61, 111, 209, 0.12), DASH.sky),
}

# NDVI шкаласы (0 — жалаңаш жер … 0,9 — қалың өсімдік)
NDVI_RAMP = ["#a8775a", "#d2b48c", "#e8e0a0", "#b5d77a", "#6fb554", "#2f8a3c", "#145c26"]


# ───────────────────────── Қаріптер ─────────────────────────
# Сайтта Inter / Instrument Serif / IBM Plex Mono қолданылған. Жүйеде болса — солар,
# болмаса Windows-тың ұқсас қаріптері: Segoe UI, Georgia (курсив), Consolas.

_SANS = ("Inter", "Segoe UI Variable Text", "Segoe UI", "Arial")
_SERIF = ("Instrument Serif", "Georgia", "Times New Roman")
_MONO = ("IBM Plex Mono", "Cascadia Mono", "Consolas", "Courier New")
_DISPLAY = ("Barlow Semi Condensed", "Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI")

_resolved: dict[str, str] = {}


def _first_available(candidates: tuple[str, ...]) -> str:
    key = candidates[0]
    if key not in _resolved:
        families = set(QFontDatabase.families())
        _resolved[key] = next((f for f in candidates if f in families), candidates[-1])
    return _resolved[key]


def font(size: float = 14, weight: int = 400, kind: str = "sans", italic: bool = False,
         spacing: float = 0.0) -> QFont:
    """kind: sans | serif | mono | display. weight — CSS-тегідей 100..900."""
    family = _first_available({"serif": _SERIF, "mono": _MONO, "display": _DISPLAY}.get(kind, _SANS))
    f = QFont(family)
    f.setPixelSize(max(1, round(size)))
    f.setWeight(_qt_weight(weight))
    f.setItalic(italic)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def _qt_weight(weight: int) -> QFont.Weight:
    table = [
        (150, QFont.Weight.Thin), (250, QFont.Weight.ExtraLight), (350, QFont.Weight.Light),
        (450, QFont.Weight.Normal), (550, QFont.Weight.Medium), (650, QFont.Weight.DemiBold),
        (750, QFont.Weight.Bold), (850, QFont.Weight.ExtraBold),
    ]
    for limit, w in table:
        if weight < limit:
            return w
    return QFont.Weight.Black


def family(kind: str = "sans") -> str:
    return _first_available({"serif": _SERIF, "mono": _MONO, "display": _DISPLAY}.get(kind, _SANS))


# ───────────────────────── QSS ─────────────────────────

CHECK_ICON = (Path(__file__).parent / "assets" / "check.svg").as_posix()  # «Мені есте сақта» белгісі


def auth_qss() -> str:
    """Кіру/тіркелу терезесінің стильдері (бұрынғы .v7 картасы, .input--glass, .btn--gold)."""
    p = AUTH
    sans = family("sans")
    return f"""
    QWidget {{ font-family: "{sans}"; color: {p.text}; }}
    QLabel {{ background: transparent; }}
    QLabel[role="title"] {{ font-size: 34px; font-weight: 700; color: {p.cream}; }}
    QLabel[role="lead"] {{ font-size: 14px; color: {p.muted}; }}
    QLabel[role="label"] {{ font-size: 13px; font-weight: 600; color: {p.text_2}; }}
    QLabel[role="hint"] {{ font-size: 12.5px; color: {p.muted_2}; }}
    QLabel[role="error"] {{ font-size: 12.5px; color: {p.err_text}; }}
    QLabel[role="divider"] {{ font-size: 11px; font-weight: 600; color: {p.muted_2}; letter-spacing: 1.5px; }}
    QLabel[role="legal"] {{ font-size: 12px; color: {p.muted_2}; }}
    QLabel a {{ color: {p.gold_hi}; }}

    QLineEdit, QComboBox {{
        min-height: 46px; padding: 0 14px; border-radius: 12px; font-size: 14px;
        background: rgba(3, 18, 12, 133); border: 1px solid rgba(200, 240, 215, 36);
        color: {p.text}; selection-background-color: {p.gold}; selection-color: {p.ink};
    }}
    QLineEdit:hover, QComboBox:hover {{ border-color: rgba(200, 240, 215, 66); }}
    QLineEdit:focus, QComboBox:focus {{ background: rgba(3, 18, 12, 178); border: 1px solid {p.gold}; }}
    QLineEdit[invalid="true"], QComboBox[invalid="true"] {{ border: 1px solid {p.err}; }}
    QLineEdit[lead="true"] {{ padding-left: 40px; }}
    QLineEdit[trail="true"] {{ padding-right: 42px; }}
    QComboBox::drop-down {{ border: 0; width: 34px; }}
    QComboBox QAbstractItemView {{
        background: #0B1F17; color: {p.text}; border: 1px solid {p.line}; border-radius: 10px;
        selection-background-color: rgba(224, 169, 59, 60); outline: 0; padding: 4px;
    }}

    QCheckBox {{ font-size: 13px; color: {p.text_2}; spacing: 10px; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px;
        border: 1px solid rgba(244, 241, 234, 64); background: rgba(3, 18, 12, 120); }}
    QCheckBox::indicator:checked {{ background: {p.gold}; border-color: {p.gold}; image: url("{CHECK_ICON}"); }}
    QCheckBox::indicator:hover {{ border-color: {p.gold}; }}

    QPushButton {{ font-family: "{sans}"; }}
    QPushButton[variant="gold"] {{
        min-height: 48px; border-radius: 12px; border: 0; font-size: 15px; font-weight: 700; color: {p.ink};
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.gold_lo}, stop:1 {p.gold_btn_end});
    }}
    QPushButton[variant="gold"]:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #E5B04A, stop:1 #F6D58E);
    }}
    QPushButton[variant="gold"]:disabled {{ color: rgba(11, 31, 24, 140); }}
    QPushButton[variant="sso"] {{
        min-height: 44px; border-radius: 12px; font-size: 14px; font-weight: 600; color: {p.text};
        background: rgba(244, 241, 234, 15); border: 1px solid rgba(244, 241, 234, 36);
    }}
    QPushButton[variant="sso"]:hover {{ background: rgba(244, 241, 234, 26); }}
    QPushButton[variant="link"] {{
        border: 0; background: transparent; color: {p.gold_hi}; font-size: 13px; font-weight: 600;
        text-decoration: underline; padding: 0;
    }}
    QPushButton[variant="link"]:hover {{ color: {p.cream}; }}
    QPushButton[variant="chip"] {{
        min-height: 34px; padding: 0 16px; border-radius: 17px; font-size: 12px; font-weight: 600;
        color: {p.text}; background: rgba(8, 28, 21, 128); border: 1px solid rgba(244, 241, 234, 36);
    }}
    QPushButton[variant="chip"]:hover {{ border-color: rgba(244, 241, 234, 80); }}
    QPushButton[variant="eye"] {{ border: 0; background: transparent; border-radius: 8px; }}
    QPushButton[variant="eye"]:hover {{ background: rgba(244, 241, 234, 18); }}

    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; margin: 6px 2px; }}
    QScrollBar::handle:vertical {{ background: rgba(244, 241, 234, 50); border-radius: 3px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{ background: #0B1F17; color: {p.text}; border: 1px solid {p.line}; padding: 6px 8px; border-radius: 6px; }}
    """


def dash_qss() -> str:
    """Басқару тақтасының стильдері (бұрынғы .btn3, .f3, .seg, .toggle3 т.б.)."""
    d = DASH
    sans = family("sans")
    mono = family("mono")
    return f"""
    QWidget {{ font-family: "{sans}"; color: {d.ink}; }}
    QLabel {{ background: transparent; }}
    QLabel[role="h1"] {{ font-size: 34px; font-weight: 700; color: {d.ink}; }}
    QLabel[role="sub"] {{ font-size: 13.5px; color: rgba(42, 26, 20, 163); }}
    QLabel[role="h2"] {{ font-size: 17px; font-weight: 700; color: {d.ink}; }}
    QLabel[role="h2-light"] {{ font-size: 17px; font-weight: 700; color: {d.cream}; }}
    QLabel[role="muted"] {{ font-size: 12.5px; color: rgba(42, 26, 20, 163); }}
    QLabel[role="faint"] {{ font-size: 12px; color: rgba(42, 26, 20, 112); }}
    QLabel[role="group"] {{ font-size: 10.5px; font-weight: 700; color: rgba(255, 246, 239, 150); letter-spacing: 1.4px; }}
    QLabel[role="mono"] {{ font-family: "{mono}"; font-size: 12px; color: rgba(42, 26, 20, 163); }}
    QLabel[role="badge"] {{
        font-size: 11px; font-weight: 700; color: #8a5a10; background: rgba(215, 154, 43, 46);
        border-radius: 8px; padding: 3px 8px;
    }}
    QLabel[role="error"] {{ font-size: 12px; color: {d.clay_deep}; }}

    QPushButton {{ font-family: "{sans}"; font-size: 13.5px; font-weight: 600; }}
    QPushButton[variant="ink"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; border: 0; color: {d.cream}; background: {d.ink};
    }}
    QPushButton[variant="ink"]:hover {{ background: #3d2a22; }}
    QPushButton[variant="ink"]:disabled {{ background: rgba(42, 26, 20, 110); }}
    QPushButton[variant="glass"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; color: {d.ink};
        background: rgba(255, 249, 245, 189); border: 1px solid rgba(255, 255, 255, 153);
    }}
    QPushButton[variant="glass"]:hover {{ background: rgba(255, 252, 250, 230); }}
    QPushButton[variant="light"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; border: 0; color: {d.ink}; background: {d.cream};
    }}
    QPushButton[variant="light"]:hover {{ background: #ffffff; }}
    QPushButton[variant="outline"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; color: {d.cream};
        background: rgba(255, 255, 255, 20); border: 1px solid rgba(255, 246, 239, 115);
    }}
    QPushButton[variant="outline"]:hover {{ background: rgba(255, 255, 255, 46); }}
    QPushButton[variant="outline-ink"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; color: {d.clay_deep};
        background: transparent; border: 1px solid rgba(169, 58, 40, 90);
    }}
    QPushButton[variant="outline-ink"]:hover {{ background: rgba(212, 85, 60, 20); }}
    QPushButton[variant="clay"] {{
        min-height: 40px; padding: 0 18px; border-radius: 20px; border: 0; color: #fff;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {d.clay_2}, stop:1 {d.clay});
    }}
    QPushButton[variant="clay"]:hover {{ background: {d.clay}; }}
    QPushButton[variant="clay"]:disabled {{ background: rgba(212, 85, 60, 120); }}
    QPushButton[variant="sm"] {{ min-height: 32px; padding: 0 14px; border-radius: 16px; font-size: 12.5px; }}
    QPushButton[variant="icon"] {{
        min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; border-radius: 12px;
        background: rgba(255, 249, 245, 170); border: 1px solid rgba(255, 255, 255, 140);
    }}
    QPushButton[variant="icon"]:hover {{ background: #ffffff; }}
    QPushButton[variant="icon-ghost"] {{
        min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px; border-radius: 10px;
        background: transparent; border: 0;
    }}
    QPushButton[variant="icon-ghost"]:hover {{ background: rgba(255, 255, 255, 46); }}
    QPushButton[variant="link"] {{
        border: 0; background: transparent; color: {d.clay_deep}; font-size: 12.5px; font-weight: 700; padding: 0;
    }}
    QPushButton[variant="link"]:hover {{ color: {d.clay}; }}
    QPushButton[variant="chip"] {{
        min-height: 30px; padding: 0 12px; border-radius: 15px; font-size: 12px; font-weight: 600;
        color: {d.ink}; background: rgba(255, 249, 245, 200); border: 1px solid rgba(42, 26, 20, 26);
    }}
    QPushButton[variant="chip"]:hover {{ border-color: rgba(212, 85, 60, 120); color: {d.clay_deep}; }}

    QLineEdit, QComboBox, QPlainTextEdit {{
        min-height: 42px; padding: 0 14px; border-radius: 12px; font-size: 14px; color: {d.ink};
        background: rgba(255, 255, 255, 178); border: 1px solid rgba(42, 26, 20, 31);
        selection-background-color: {d.clay}; selection-color: #fff;
    }}
    QPlainTextEdit {{ padding: 8px 12px; }}
    QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
        background: #ffffff; border: 1px solid {d.clay};
    }}
    QLineEdit[invalid="true"], QComboBox[invalid="true"] {{ border: 1px solid {d.clay_deep}; background: #fff4f0; }}
    QLineEdit[mono="true"] {{ font-family: "{mono}"; letter-spacing: 1px; }}
    QLineEdit[lead="true"] {{ padding-left: 38px; }}
    QComboBox::drop-down {{ border: 0; width: 30px; }}
    QComboBox QAbstractItemView {{
        background: #fffaf6; color: {d.ink}; border: 1px solid rgba(42, 26, 20, 36); border-radius: 10px;
        selection-background-color: rgba(212, 85, 60, 40); selection-color: {d.ink}; outline: 0; padding: 4px;
    }}

    QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: rgba(42, 26, 20, 30); }}
    QSlider::sub-page:horizontal {{ border-radius: 3px; background: {d.clay}; }}
    QSlider::handle:horizontal {{
        width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; background: #fff; border: 2px solid {d.clay};
    }}

    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; margin: 8px 2px; }}
    QScrollBar::handle:vertical {{ background: rgba(42, 26, 20, 50); border-radius: 3px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: rgba(42, 26, 20, 90); }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QScrollBar:horizontal {{ height: 0; }}
    QToolTip {{
        background: {d.ink}; color: {d.cream}; border: 0; padding: 6px 9px; border-radius: 8px; font-size: 12px;
    }}
    QMenu {{ background: #fffaf6; border: 1px solid rgba(42, 26, 20, 36); border-radius: 10px; padding: 6px; }}
    QMenu::item {{ padding: 6px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: rgba(212, 85, 60, 36); }}
    """
