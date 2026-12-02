"""NDVI картасы — бұрынғы сайттағы Leaflet картасы, қосымшаның ішінде (QWebEngineView).

Карта беті: desktop/assets/map.html + Leaflet 1.9.4 (жоба ішінде, CDN жоқ). Python оны басқарады:
облыс, маусым, фон, мөлдірлік және «Суретті жаңарту». Шекара GeoJSON-ын Python серверден алып береді.
PyQt6-WebEngine орнатылмаса — LEAFLET_AVAILABLE = False, сонда desktop/widgets/map.py (таза Python) қолданылады.
"""

from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtWidgets import QWidget

try:
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    LEAFLET_AVAILABLE = True
except ImportError:  # PyQt6-WebEngine жоқ
    QWebEngineView = QWidget  # type: ignore[misc,assignment]
    LEAFLET_AVAILABLE = False

MAP_PAGE = Path(__file__).resolve().parent.parent / "assets" / "map.html"


class LeafletMap(QWebEngineView):  # type: ignore[misc,valid-type]
    """SlippyMap-пен бірдей интерфейс: set_base, set_season, set_opacity, refresh, fly_to_region, ..."""

    status_changed = pyqtSignal(str, bool)  # Leaflet күйді өзі көрсетеді — сигнал үйлесімділік үшін
    native_controls = True                  # +/− батырмалары мен күй белгісі картаның өзінде

    def __init__(self, ndvi: dict, parent: QWidget | None = None, opacity: float = 0.8):
        super().__init__(parent)
        self.cfg = ndvi
        self.animated = True
        self._opacity = opacity
        self._border: dict | None = None
        self._ready = False
        self._queue: list[str] = []
        settings = self.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.setMinimumHeight(380)
        self.loadFinished.connect(self._on_loaded)
        self.load(QUrl.fromLocalFile(str(MAP_PAGE)))

    # ── JS көпірі ──

    def _js(self, code: str) -> None:
        if self._ready:
            self.page().runJavaScript(code)
        else:
            self._queue.append(code)

    def _call(self, fn: str, *args) -> None:
        self._js(f"window.dcMap && window.dcMap.{fn}({', '.join(json.dumps(a, ensure_ascii=False) for a in args)});")

    def _on_loaded(self, ok: bool) -> None:
        if not ok:
            self.status_changed.emit("Карта беті жүктелмеді", True)
            return
        opts = {"motion": self.animated, "opacity": self._opacity}
        self.page().runJavaScript(
            f"window.dcMap.init({json.dumps(self.cfg, ensure_ascii=False)}, "
            f"{json.dumps(self._border, ensure_ascii=False)}, {json.dumps(opts)});")
        self._ready = True
        for code in self._queue:
            self.page().runJavaScript(code)
        self._queue.clear()

    # ── сыртқы басқару (NdviView) ──

    def set_border_geojson(self, geo: dict) -> None:
        self._border = geo
        if self._ready:
            self._call("setBorder", geo)

    def set_base(self, base: str) -> None:
        self._call("setBase", base)

    def set_season(self, key: str) -> None:
        self._call("setSeason", key)

    def set_opacity(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, value))
        self._call("setOpacity", self._opacity)

    def refresh(self) -> None:
        self._call("refresh")

    def fly_to_region(self, key: str) -> None:
        self._call("resize")  # көрінбей тұрып құрылған карта өлшемін жаңартады
        self._call("setRegion", key)

    def zoom_by(self, _delta: float, _anchor=None) -> None:
        """Leaflet-тің өз +/− батырмалары бар."""

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._ready:
            self._call("resize")
