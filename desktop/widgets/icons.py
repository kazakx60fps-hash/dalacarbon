"""Сызықтық иконкалар (24×24, stroke) — бұрынғы partials/_icons.html жиынтығы, енді Python-да.

icon_pixmap("home", "#2a1a14", 18) → QPixmap. SVG мәтіні жадта жасалып, QSvgRenderer-мен салынады;
нәтижелер кэште сақталады (бір иконка бір түс пен өлшемде бір рет қана салынады).
"""

from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

ICONS: dict[str, str] = {
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M3 3l18 18"/><path d="M10.6 6.1A8.6 8.6 0 0 1 12 6c6 0 9.5 6 9.5 6a16 16 0 0 1-2.9 3.6M6.3 7.4A16 16 0 0 0 2.5 12S6 18 12 18a8.5 8.5 0 0 0 4.4-1.2"/><path d="M9.9 10a3 3 0 0 0 4.2 4.1"/>',
    "id": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="11" r="2"/><path d="M6 16c.5-1.6 1.7-2.4 3-2.4s2.5.8 3 2.4M14.5 10h3.5M14.5 13.5h3.5"/>',
    "at": '<circle cx="12" cy="12" r="3.6"/><path d="M15.6 12v1.4a2.6 2.6 0 0 0 5.2 0V12a8.8 8.8 0 1 0-3.5 7"/>',
    "server": '<rect x="3.5" y="4" width="17" height="7" rx="2"/><rect x="3.5" y="13" width="17" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
    "arrow-right": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "arrow-left": '<path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/>',
    "shield": '<path d="M12 3l7.5 3v5.5c0 4.5-3.2 8.3-7.5 9.5-4.3-1.2-7.5-5-7.5-9.5V6z"/><path d="M8.8 12.2l2.2 2.2 4.4-4.6"/>',
    "home": '<path d="M4 11l8-7 8 7"/><path d="M6 10v9h4v-5h4v5h4v-9"/>',
    "pie": '<path d="M12 3a9 9 0 1 0 9 9h-9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "map": '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
    "inbox": '<path d="M4 13l2.5-7.5h11L20 13v5.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5z"/><path d="M4 13h4.5l1.5 2.5h4l1.5-2.5H20"/>',
    "zap": '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3h0a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8v0a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z"/>',
    "bell": '<path d="M6 9a6 6 0 1 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "download": '<path d="M12 4v11"/><path d="M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    "arrow-ur": '<path d="M7 17L17 7"/><path d="M9 7h8v8"/>',
    "trend-up": '<path d="M4 16l5-5 3.5 3.5L20 7"/><path d="M15 7h5v5"/>',
    "trend-down": '<path d="M4 8l5 5 3.5-3.5L20 17"/><path d="M15 17h5v-5"/>',
    "chev-left": '<path d="M14.5 6l-6 6 6 6"/>',
    "chev-right": '<path d="M9.5 6l6 6-6 6"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
    "satellite": '<path d="M8.5 8.5l7 7"/><rect x="9" y="9" width="6" height="6" rx="1" transform="rotate(45 12 12)"/><path d="M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8"/><path d="M3 8l5-5 2 2-5 5zM16 21l5-5-2-2-5 5z"/>',
    "leaf": '<path d="M5 19c0-8 5-14 15-14 0 9-5 14-13 14z"/><path d="M5 19l8-8"/>',
    "drop": '<path d="M12 3.5s6.5 7 6.5 11.5a6.5 6.5 0 0 1-13 0C5.5 10.5 12 3.5 12 3.5z"/>',
    "flask": '<path d="M9.5 3h5M10.5 3v6L5 18.5A1.7 1.7 0 0 0 6.5 21h11a1.7 1.7 0 0 0 1.5-2.5L13.5 9V3"/><path d="M7.5 15h9"/>',
    "sprout": '<path d="M12 21v-9"/><path d="M12 12C12 8 9.5 6 5 6c0 4 2.5 6 7 6z"/><path d="M12 14c0-4 2.5-6.5 7-6.5 0 4-2.5 6.5-7 6.5z"/>',
    "cloud": '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9A6 6 0 0 1 18 9.5a4.5 4.5 0 0 1-.5 9z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "pin": '<path d="M12 21s6.5-6 6.5-11a6.5 6.5 0 0 0-13 0C5.5 15 12 21 12 21z"/><circle cx="12" cy="10" r="2.3"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.6-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.6 4.5L20 16"/><path d="M20 20v-4h-4"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><path d="M4 7l8 6 8-6"/>',
    "users": '<circle cx="9" cy="8.5" r="3.2"/><path d="M3.5 19.5c.6-3 2.8-4.8 5.5-4.8s4.9 1.8 5.5 4.8"/><path d="M15.5 5.6a3 3 0 0 1 0 5.8M17.5 14.9c1.6.6 2.7 2.2 3 4.6"/>',
    "co2": '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9A6 6 0 0 1 18 9.5a4.5 4.5 0 0 1-.5 9z"/><path d="M10.5 12.5a1.5 1.5 0 1 0 0 2M14 12.5a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4z"/>',
    "coin": '<circle cx="12" cy="12" r="8.5"/><path d="M14.5 9.2c-.5-.8-1.4-1.2-2.5-1.2-1.5 0-2.6.8-2.6 2s1.1 1.7 2.6 2 2.6.8 2.6 2-1.1 2-2.6 2c-1.1 0-2-.4-2.5-1.2M12 6.5V8M12 16v1.5"/>',
    "signal": '<path d="M5 19v-3M9.5 19v-6M14 19V9M18.5 19V5"/>',
    "help": '<circle cx="12" cy="12" r="8.5"/><path d="M9.7 9.5a2.4 2.4 0 1 1 3.4 2.2c-.7.3-1.1.9-1.1 1.7v.4"/><path d="M12 16.8v.2"/>',
    "send": '<path d="M20.5 3.5L10 14"/><path d="M20.5 3.5l-6.5 17-4-6.5-6.5-4z"/>',
    "sidebar": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
    "motion": '<path d="M4 12c2-4 4-4 6 0s4 4 6 0 3-3 4-2"/>',
    "sparkle": '<path d="M12 3.5l1.9 4.6 4.6 1.9-4.6 1.9L12 16.5l-1.9-4.6L5.5 10l4.6-1.9z"/><path d="M18.5 15.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z"/>',
    "card": '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18M7 15h3"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
    "tag": '<path d="M3.5 12.5V5a1.5 1.5 0 0 1 1.5-1.5h7.5l8 8-9 9z"/><circle cx="8" cy="8" r="1.3"/>',
    "user": '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c1-3.6 4-5.6 7.5-5.6s6.5 2 7.5 5.6"/>',
}

# Түрлі-түсті белгілер (Google, Apple) — stroke емес, толтырылған.
BRANDS: dict[str, str] = {
    "google": (
        '<path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.2-2.1 3.5-5.1 3.5-8.8z"/>'
        '<path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1A12 12 0 0 0 12 24z"/>'
        '<path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8z"/>'
        '<path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1c.9-2.8 3.6-4.9 6.7-4.9z"/>'
    ),
    "apple": (
        '<path fill="currentColor" d="M16.4 12.7c0-2.5 2-3.6 2.1-3.7a4.6 4.6 0 0 0-3.6-2c-1.5-.2-3 .9-3.8.9-.8 0-2-.9-3.3-.8a4.9 4.9 0 0 0-4.1 2.5c-1.8 3.1-.5 7.6 1.3 10.1.8 1.2 1.8 2.6 3.1 2.5 1.2 0 1.7-.8 3.2-.8s1.9.8 3.2.8c1.3 0 2.2-1.2 3-2.4a10 10 0 0 0 1.4-2.8 4.3 4.3 0 0 1-2.5-4.3zM14 5.3A4.3 4.3 0 0 0 15 2a4.4 4.4 0 0 0-2.9 1.5 4.1 4.1 0 0 0-1 3.2A3.6 3.6 0 0 0 14 5.3z"/>'
    ),
}


def _split(color: str | QColor) -> tuple[str, float]:
    """QSvg «#AARRGGBB» түрін түсінбейді: түс (#RRGGBB) пен мөлдірлікті бөлек береміз."""
    from ..theme import parse_color

    c = parse_color(color)
    return c.name(QColor.NameFormat.HexRgb), round(c.alphaF(), 3)


def _svg(name: str, color: str, stroke: float, opacity: float = 1.0) -> bytes:
    if name in BRANDS:
        body = BRANDS[name].replace("currentColor", color)
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g opacity="{opacity}">{body}</g></svg>'.encode()
    body = ICONS.get(name, ICONS["help"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-opacity="{opacity}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
        f'{body}</svg>'
    ).encode()


def _ratio() -> float:
    app = QApplication.instance()
    screen = app.primaryScreen() if app else None
    return max(1.0, screen.devicePixelRatio()) if screen else 1.0


@lru_cache(maxsize=1024)
def _cached(name: str, color: str, opacity: float, size: int, stroke: float, ratio: float) -> QPixmap:
    px = QPixmap(round(size * ratio), round(size * ratio))
    px.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg(name, color, stroke, opacity)))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, px.width(), px.height()))
    painter.end()
    px.setDevicePixelRatio(ratio)
    return px


def icon_pixmap(name: str, color: str | QColor = "#2a1a14", size: int = 18, stroke: float = 1.8) -> QPixmap:
    hex_rgb, alpha = _split(color)
    return _cached(name, hex_rgb, alpha, size, stroke, _ratio())


def icon(name: str, color: str | QColor = "#2a1a14", size: int = 18, hover: str | None = None) -> QIcon:
    """Батырмаларға арналған QIcon (hover болса — тінтуір үстінде басқа түс)."""
    ic = QIcon(icon_pixmap(name, color, size))
    if hover:
        ic.addPixmap(icon_pixmap(name, hover, size), QIcon.Mode.Active)
    return ic


def draw_icon(painter: QPainter, name: str, rect: QRectF, color: str | QColor, stroke: float = 1.8) -> None:
    """Иконканы тікелей QPainter-ге салу (графиктер, орбита, карта)."""
    hex_rgb, alpha = _split(color)
    renderer = QSvgRenderer(QByteArray(_svg(name, hex_rgb, stroke, alpha)))
    renderer.render(painter, rect)


def names() -> list[str]:
    return sorted(ICONS)


def draw_logo(painter: QPainter, rect: QRectF, green: str = "#0F4C3A", gold: str = "#E0A93B") -> None:
    """DalaCarbon логотипі (static/img/mark-color.svg): «D» пішіні, жапырақ ойығы, жолақтар, алтын жиек.

    SVG-дегі <mask> элементін QtSvg қолдамайды, сондықтан логотип QPainterPath арқылы салынады.
    """
    painter.save()
    painter.translate(rect.topLeft())
    k = min(rect.width(), rect.height()) / 120.0
    painter.scale(k, k)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    d_shape = QPainterPath(QPointF(16, 12))
    d_shape.lineTo(60, 12)
    d_shape.arcTo(QRectF(12, 12, 96, 96), 90, -180)
    d_shape.lineTo(16, 108)
    d_shape.closeSubpath()
    leaf = QPainterPath(QPointF(38, 62))
    leaf.cubicTo(QPointF(40, 41), QPointF(56, 27), QPointF(84, 23))
    leaf.cubicTo(QPointF(82, 44), QPointF(50, 50), QPointF(38, 62))
    painter.setClipPath(d_shape)
    top = QPainterPath()
    top.addRect(QRectF(0, 0, 120, 60))
    painter.fillPath(top.subtracted(leaf), QColor(green))
    for y, h in ((64, 12), (80, 9), (93, 6)):
        painter.fillRect(QRectF(0, y, 120, h), QColor(green))
    painter.fillRect(QRectF(0, 103, 120, 5), QColor(gold))
    painter.restore()
