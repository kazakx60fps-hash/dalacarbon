"""NDVI картасы — Leaflet-тің орнына таза Python (QPainter + QNetworkAccessManager).

• Негізгі қабат: Esri World Imagery (спутник) немесе OpenStreetMap (карта).
• NDVI қабаты: NASA GIBS MODIS Terra NDVI (кілтсіз, 250 м, z ≤ 9 — одан әрі үлкейтіледі) немесе
  Copernicus Sentinel-2 WMS (серверде SENTINEL_HUB_INSTANCE_ID болса, 10 м).
• Қазақстан шекарасы (GeoJSON), облыс орталығының белгісі, мөлдірлік, тінтуірмен жылжыту, дөңгелекпен
  үлкейту, +/− батырмалары, тайлдар жүктелгенде күй белгісі және дереккөз жазуы.
Тайлдар жадта (LRU) және дискіде (QNetworkDiskCache) кэштеледі.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Callable
from urllib.parse import quote, urlencode

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QUrl, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QWidget

from .. import __version__, theme
from ..state import config_dir
from ..theme import DASH, font

TILE = 256
MIN_ZOOM, MAX_ZOOM = 4, 16
GIBS_MAX_NATIVE = 9
KZ_BOUNDS = ((40.5, 46.5), (55.5, 87.3))  # (оңтүстік, батыс), (солтүстік, шығыс)
KZ_CENTER = (48.02, 66.92)
CACHE_TILES = 700
MAX_LAT = 85.05112878

BASES = {
    "sat": ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            "Esri, Maxar, Earthstar Geographics", 19),
    "osm": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "© OpenStreetMap", 19),
}
GIBS_URL = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_L3_NDVI_16Day/default/"
            "{time}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.png")
SENTINEL_WMS = "https://sh.dataspace.copernicus.eu/ogc/wms/{instance}"


# ───────────────────────── Web Mercator ─────────────────────────

def lonlat_to_world(lat: float, lon: float, zoom: float) -> QPointF:
    """Ендік/бойлық → «әлем» пикселі (берілген масштабта)."""
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    scale = TILE * (2 ** zoom)
    x = (lon + 180.0) / 360.0 * scale
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * scale
    return QPointF(x, y)


def world_to_lonlat(p: QPointF, zoom: float) -> tuple[float, float]:
    scale = TILE * (2 ** zoom)
    lon = p.x() / scale * 360.0 - 180.0
    n = math.pi - 2 * math.pi * p.y() / scale
    lat = math.degrees(math.atan(math.sinh(n)))
    return lat, lon


def tile_bbox_3857(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Тайлдың EPSG:3857 шекарасы (WMS сұранысы үшін)."""
    origin = 20037508.342789244
    size = 2 * origin / (2 ** z)
    minx = -origin + x * size
    maxy = origin - y * size
    return minx, maxy - size, minx + size, maxy


def base_url(base: str, z: int, x: int, y: int) -> str:
    return BASES[base][0].format(z=z, x=x, y=y)


def ndvi_url(cfg: dict, season: dict, z: int, x: int, y: int) -> str:
    """NDVI тайлының мекенжайы (провайдерге қарай)."""
    if cfg.get("provider") == "sentinel" and cfg.get("instance"):
        minx, miny, maxx, maxy = tile_bbox_3857(z, x, y)
        params = {
            "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": cfg.get("layer") or "NDVI",
            "FORMAT": "image/png", "TRANSPARENT": "true", "WIDTH": TILE, "HEIGHT": TILE, "CRS": "EPSG:3857",
            "BBOX": f"{minx},{miny},{maxx},{maxy}", "MAXCC": 20, "TIME": f"{season['from']}/{season['to']}",
        }
        return SENTINEL_WMS.format(instance=quote(cfg["instance"], safe="")) + "?" + urlencode(params)
    return GIBS_URL.format(time=season["date"], z=z, x=x, y=y)


def tile_in_kz(z: int, x: int, y: int) -> bool:
    """NDVI тек Қазақстан аумағына сұралады (артық сұраныс жоқ)."""
    (s, w), (n, e) = KZ_BOUNDS
    tl = lonlat_to_world(n, w, z)
    br = lonlat_to_world(s, e, z)
    return tl.x() / TILE - 1 <= x <= br.x() / TILE and tl.y() / TILE - 1 <= y <= br.y() / TILE


# ───────────────────────── Виджет ─────────────────────────

class SlippyMap(QWidget):
    status_changed = pyqtSignal(str, bool)  # мәтін, қате ме

    def __init__(self, ndvi: dict, parent: QWidget | None = None, fetch_border: Callable[[str], bytes] | None = None):
        super().__init__(parent)
        self.cfg = ndvi
        self.season = (ndvi.get("seasons") or [{"key": "x", "label": "", "date": "2024-07-12",
                                                "from": "2024-06-01", "to": "2024-08-31"}])[0]
        self.base = "sat"
        self.opacity = 0.8
        self.zoom = 5.0
        self.center = KZ_CENTER
        self.marker: tuple[float, float] | None = None
        self.border: list[list[tuple[float, float]]] = []
        self.animated = True
        self._tiles: OrderedDict[str, QPixmap | None] = OrderedDict()
        self._pending: dict[str, QNetworkReply] = {}
        self._failed = 0
        self._drag: QPointF | None = None
        self._fly = QVariantAnimation(self)
        self._fly.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._fly.valueChanged.connect(self._fly_step)
        self._fly_from = self._fly_to = (self.center, self.zoom)
        self.net = QNetworkAccessManager(self)
        cache = QNetworkDiskCache(self)
        cache.setCacheDirectory(str(config_dir() / "tiles"))
        cache.setMaximumCacheSize(200 * 1024 * 1024)
        self.net.setCache(cache)
        self.setMinimumHeight(380)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.setAccessibleName("Қазақстанның NDVI картасы. Жылжыту үшін тінтуірді немесе бағыт пернелерін қолданыңыз.")
        self._fetch_border = fetch_border

    # ── сыртқы басқару ──

    def set_border_geojson(self, geo: dict) -> None:
        rings: list[list[tuple[float, float]]] = []
        for feat in geo.get("features", []):
            g = feat.get("geometry") or {}
            polys = g.get("coordinates", [])
            if g.get("type") == "Polygon":
                polys = [polys]
            for poly in polys:
                for ring in poly:
                    rings.append([(lat, lon) for lon, lat in ring])
        self.border = rings
        self.update()

    def set_base(self, base: str) -> None:
        if base in BASES and base != self.base:
            self.base = base
            self.update()

    def set_season(self, key: str) -> None:
        for s in self.cfg.get("seasons", []):
            if s["key"] == key:
                self.season = s
                self._drop_layer("ndvi")
                self.update()
                return

    def set_opacity(self, value: float) -> None:
        self.opacity = max(0.0, min(1.0, value))
        self.update()

    def refresh(self) -> None:
        """«Суретті жаңарту»: NDVI тайлдарын қайта жүктеу."""
        self._drop_layer("ndvi")
        self.update()

    def fly_to(self, lat: float, lon: float, zoom: float) -> None:
        target = ((lat, lon), max(MIN_ZOOM, min(MAX_ZOOM, zoom)))
        if not self.animated or not self.isVisible():
            self.center, self.zoom = target
            self.update()
            return
        self._fly.stop()
        self._fly_from = (self.center, self.zoom)
        self._fly_to = target
        self._fly.setDuration(1400)
        self._fly.setStartValue(0.0)
        self._fly.setEndValue(1.0)
        self._fly.start()

    def fly_to_region(self, key: str) -> None:
        if key == "kz":
            self.marker = None
            self.fly_to(KZ_CENTER[0], KZ_CENTER[1], 5)
            return
        for r in self.cfg.get("regions", []):
            if r["key"] == key:
                lat, lon = r["center"]
                self.marker = (lat, lon)
                self.fly_to(lat, lon, 7)
                return

    def zoom_by(self, delta: float, anchor: QPointF | None = None) -> None:
        new = max(MIN_ZOOM, min(MAX_ZOOM, round(self.zoom + delta)))
        if new == self.zoom:
            return
        if anchor is not None:  # курсор астындағы нүкте орнында қалады
            before = self._screen_to_lonlat(anchor)
            self.zoom = new
            after = self._screen_to_lonlat(anchor)
            self.center = (self.center[0] + before[0] - after[0], self.center[1] + before[1] - after[1])
        else:
            self.zoom = new
        self.update()

    # ── координаттар ──

    def _center_world(self, zoom: float | None = None) -> QPointF:
        return lonlat_to_world(self.center[0], self.center[1], self.zoom if zoom is None else zoom)

    def _screen_to_lonlat(self, pt: QPointF) -> tuple[float, float]:
        c = self._center_world()
        world = QPointF(c.x() + pt.x() - self.width() / 2, c.y() + pt.y() - self.height() / 2)
        return world_to_lonlat(world, self.zoom)

    def _to_screen(self, lat: float, lon: float) -> QPointF:
        c = self._center_world()
        w = lonlat_to_world(lat, lon, self.zoom)
        return QPointF(w.x() - c.x() + self.width() / 2, w.y() - c.y() + self.height() / 2)

    def _fly_step(self, t) -> None:
        t = float(t)
        (la0, lo0), z0 = self._fly_from
        (la1, lo1), z1 = self._fly_to
        bump = math.sin(t * math.pi) * (0.8 if abs(z1 - z0) < 1 else 0.0)  # «ұшу» әсері
        self.center = (la0 + (la1 - la0) * t, lo0 + (lo1 - lo0) * t)
        self.zoom = z0 + (z1 - z0) * t - bump
        if t >= 1.0:
            self.zoom = round(z1)
        self.update()

    # ── тайлдар ──

    def _key(self, layer: str, z: int, x: int, y: int) -> str:
        if layer == "ndvi":
            return f"ndvi:{self.season['key']}:{z}/{x}/{y}"
        return f"{layer}:{z}/{x}/{y}"

    def _drop_layer(self, prefix: str) -> None:
        for k in [k for k in self._tiles if k.startswith(prefix + ":")]:
            del self._tiles[k]
        for k in [k for k in self._pending if k.startswith(prefix + ":")]:
            self._pending.pop(k).abort()

    def _request(self, key: str, url: str) -> None:
        if key in self._tiles or key in self._pending:
            return
        req = QNetworkRequest(QUrl(url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"DalaCarbon-Desktop/{__version__}")
        req.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                         QNetworkRequest.CacheLoadControl.PreferCache)
        reply = self.net.get(req)
        self._pending[key] = reply
        if key.startswith("ndvi:") and len([k for k in self._pending if k.startswith("ndvi:")]) == 1:
            self.status_changed.emit(f"NDVI жүктелуде · {self.provider_name()} · {self.season['label']}", False)
        reply.finished.connect(lambda k=key, r=reply: self._on_tile(k, r))

    def _on_tile(self, key: str, reply: QNetworkReply) -> None:
        self._pending.pop(key, None)
        pm = None
        if reply.error() == QNetworkReply.NetworkError.NoError:
            pm = QPixmap()
            if not pm.loadFromData(reply.readAll()):
                pm = None
        elif reply.error() != QNetworkReply.NetworkError.OperationCanceledError and key.startswith("ndvi:"):
            self._failed += 1
        reply.deleteLater()
        self._tiles[key] = pm
        while len(self._tiles) > CACHE_TILES:
            self._tiles.popitem(last=False)
        if not any(k.startswith("ndvi:") for k in self._pending):
            if self._failed > 2:
                msg = ("NDVI суреттері жүктелмеді: Instance ID-ді немесе интернетті тексеріңіз"
                       if self.cfg.get("provider") == "sentinel" else
                       "NDVI суреттері жүктелмеді: интернет байланысын тексеріңіз")
                self.status_changed.emit(msg, True)
            else:
                self.status_changed.emit("", False)
            self._failed = 0
        self.update()

    def provider_name(self) -> str:
        return "Sentinel-2" if self.cfg.get("provider") == "sentinel" else "MODIS"

    # ── сурет салу ──

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 18, 18)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#6f5b4c" if self.base == "sat" else "#efe7dc"))
        zi = int(round(self.zoom))
        scale = 2 ** (self.zoom - zi)
        self._draw_layer(p, "base", zi, scale)
        p.setOpacity(self.opacity)
        self._draw_layer(p, "ndvi", zi, scale)
        p.setOpacity(1.0)
        self._draw_border(p)
        self._draw_marker(p)
        self._draw_attribution(p)
        p.setClipping(False)
        p.setPen(QPen(theme.rgba(255, 255, 255, 0.6), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)

    def _draw_layer(self, p: QPainter, layer: str, zi: int, scale: float) -> None:
        cw = lonlat_to_world(self.center[0], self.center[1], zi)
        size = TILE * scale
        half_w, half_h = self.width() / 2 / scale, self.height() / 2 / scale
        x0, x1 = math.floor((cw.x() - half_w) / TILE), math.floor((cw.x() + half_w) / TILE)
        y0, y1 = math.floor((cw.y() - half_h) / TILE), math.floor((cw.y() + half_h) / TILE)
        n = 2 ** zi
        for ty in range(max(0, y0), min(n - 1, y1) + 1):
            for tx in range(x0, x1 + 1):
                wx = tx % n
                sx = self.width() / 2 + (tx * TILE - cw.x()) * scale
                sy = self.height() / 2 + (ty * TILE - cw.y()) * scale
                target = QRectF(sx, sy, size + 0.5, size + 0.5)
                if layer == "base":
                    key = self._key(self.base, zi, wx, ty)
                    self._request(key, base_url(self.base, zi, wx, ty))
                    pm = self._tiles.get(key)
                    if pm is None:
                        pm = self._fallback(self.base, zi, wx, ty, target, p)
                    if pm is not None:
                        p.drawPixmap(target, pm, QRectF(pm.rect()))
                else:
                    self._draw_ndvi_tile(p, zi, wx, ty, target)

    def _draw_ndvi_tile(self, p: QPainter, zi: int, x: int, y: int, target: QRectF) -> None:
        native = zi if self.cfg.get("provider") == "sentinel" else min(zi, GIBS_MAX_NATIVE)
        shift = zi - native
        nx, ny = x >> shift, y >> shift
        if not tile_in_kz(native, nx, ny):
            return
        key = self._key("ndvi", native, nx, ny)
        self._request(key, ndvi_url(self.cfg, self.season, native, nx, ny))
        pm = self._tiles.get(key)
        if pm is None:
            return
        if shift == 0:
            p.drawPixmap(target, pm, QRectF(pm.rect()))
            return
        part = TILE / (2 ** shift)  # z>9: GIBS тайлының бір бөлігін үлкейтеміз
        src = QRectF((x - (nx << shift)) * part, (y - (ny << shift)) * part, part, part)
        p.drawPixmap(target, pm, src)

    def _fallback(self, base: str, z: int, x: int, y: int, target: QRectF, p: QPainter) -> QPixmap | None:
        """Тайл әлі келмесе — бір деңгей төменгі тайлдың бөлігін көрсетеміз (бос тесік болмасын)."""
        if z <= MIN_ZOOM:
            return None
        parent = self._tiles.get(self._key(base, z - 1, x // 2, y // 2))
        if parent is None:
            return None
        half = TILE / 2
        src = QRectF((x % 2) * half, (y % 2) * half, half, half)
        p.drawPixmap(target, parent, src)
        return None

    def _draw_border(self, p: QPainter) -> None:
        if not self.border:
            return
        pen = QPen(QColor(DASH.cream if self.base == "sat" else DASH.clay_deep), 1.6)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for ring in self.border:
            if len(ring) < 3:
                continue
            path = QPainterPath(self._to_screen(*ring[0]))
            step = 1 if self.zoom >= 6 else 2
            for lat, lon in ring[1::step]:
                path.lineTo(self._to_screen(lat, lon))
            path.closeSubpath()
            p.drawPath(path)

    def _draw_marker(self, p: QPainter) -> None:
        if not self.marker:
            return
        pt = self._to_screen(*self.marker)
        p.setPen(QPen(QColor("#ffffff"), 2.5))
        p.setBrush(QColor(DASH.red))
        p.drawEllipse(pt, 6.5, 6.5)

    def _draw_attribution(self, p: QPainter) -> None:
        nd = ("Copernicus Sentinel-2" if self.cfg.get("provider") == "sentinel" else "NASA GIBS · MODIS Terra NDVI")
        text = f"{BASES[self.base][1]} · {nd}"
        p.setFont(font(10.5, 500))
        w = p.fontMetrics().horizontalAdvance(text) + 16
        box = QRectF(self.width() - w - 8, self.height() - 26, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.rgba(255, 255, 255, 0.78))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor(DASH.ink))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    # ── тінтуір мен пернетақта ──

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.position()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))

    def mouseMoveEvent(self, e) -> None:
        if self._drag is None:
            return
        delta = e.position() - self._drag
        self._drag = e.position()
        self._pan(-delta.x(), -delta.y())

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

    def mouseDoubleClickEvent(self, e) -> None:
        self.zoom_by(1, e.position())

    def wheelEvent(self, e) -> None:
        steps = e.angleDelta().y() / 120
        if steps:
            self.zoom_by(1 if steps > 0 else -1, e.position())

    def keyPressEvent(self, e) -> None:
        moves = {Qt.Key.Key_Left: (-80, 0), Qt.Key.Key_Right: (80, 0), Qt.Key.Key_Up: (0, -80), Qt.Key.Key_Down: (0, 80)}
        if e.key() in moves:
            self._pan(*moves[e.key()])
        elif e.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1)
        elif e.key() == Qt.Key.Key_Minus:
            self.zoom_by(-1)
        else:
            super().keyPressEvent(e)

    def _pan(self, dx: float, dy: float) -> None:
        c = self._center_world()
        lat, lon = world_to_lonlat(QPointF(c.x() + dx, c.y() + dy), self.zoom)
        self.center = (max(35.0, min(60.0, lat)), max(40.0, min(95.0, lon)))
        self.update()
