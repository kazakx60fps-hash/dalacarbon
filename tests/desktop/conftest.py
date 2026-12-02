"""PyQt6 қосымшасының тесттері: экрансыз (offscreen) режимде, нақты терезе ашылмайды.

PyQt6 орнатылмаған ортада (тек сервер) бұл тесттер өткізіліп жіберіледі.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DALACARBON_PYTHON_MAP", "1")  # тесттерде WebEngine (Chromium) емес, жеңіл Python картасы
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def sync_jobs(monkeypatch):
    """Фондық ағындарды синхронды етеміз: тест нәтижені бірден көреді."""
    import desktop.api as api_mod

    def run_now(fn, on_done=None, on_error=None):
        try:
            result = fn()
        except api_mod.ApiError as exc:
            if on_error:
                on_error(exc)
        else:
            if on_done:
                on_done(result)

    for name in ("desktop.screens.auth", "desktop.screens.dashboard", "desktop.screens.dialogs",
                 "desktop.screens.checkout", "desktop.screens.assistant", "desktop.app"):
        module = __import__(name, fromlist=["run_async"])
        monkeypatch.setattr(module, "run_async", run_now)
    return run_now


@pytest.fixture()
def session(tmp_path):
    from desktop.state import Session

    s = Session(path=tmp_path / "session.json")
    s.prefs.motion = False  # анимациясыз — тесттер тұрақты әрі жылдам
    return s


@pytest.fixture(autouse=True)
def close_windows():
    """Әр тесттен кейін барлық терезені жабу: ескі терезелердің таймерлері келесі тестке кедергі жасамасын."""
    yield
    app = QApplication.instance()
    if app is None:
        return
    for w in QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    app.processEvents()
