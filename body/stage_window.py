"""The desktop body's two stage windows (core/stage is the authority; the pages render, this file only places them).

- panel window: the surface beside her. A normal opaque card in its own small top-level window, sized and placed to the
  free side of her window (`stage_geometry.place_panel`) and following her as she walks. Because the window IS the card
  (nothing transparent around it), there is no click-through problem: it is clickable (scroll, close, "open in its app")
  and it covers nothing but itself. It does not take focus when it appears (`WindowDoesNotAcceptFocus` +
  `WA_ShowWithoutActivating`), so it never steals Eray's typing.
- subtitle window: a transparent, input-transparent (`WindowTransparentForInput`) strip above her; clicks go straight
  through it to whatever is below.
Her own window, its physics, gaze and framing are not touched. Hidden whenever her window is not shown (the PC page has
her: `_gorunmez`). Windows are created on first need and stay hidden otherwise; one 50 ms tick reads `stage.snapshot()`
(memory only) — nothing runs while there is nothing to show."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from body import stage_geometry as geo
from body.pet_config import PORT
from core.jarvis_log import swallowed as _swallowed

TICK_MS = 50
_PAGE = "/static/stage.html"


class _StagePage(QWebEnginePage):
    """Its top frame stays on the stage page (an iframe's link or script cannot navigate the window away)."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802 - Qt override
        if is_main_frame and url.path() != _PAGE:
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class _StageWindow(QWidget):
    def __init__(self, role: str, input_transparent: bool):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowDoesNotAcceptFocus)
        if input_transparent:
            flags |= Qt.WindowType.WindowTransparentForInput
        super().__init__(None, flags)
        self.role = role
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.view.setPage(_StagePage(self.view))
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self.view.setStyleSheet("background: transparent;")
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        lay.addWidget(self.view)
        self._install_session()
        self.view.load(QUrl(f"http://127.0.0.1:{PORT}{_PAGE}?role={role}"))

    def _install_session(self) -> None:
        """Same as the body window (`BridgeMixin._install_session`): the page gets the per-process key from this process,
        in memory only (never in a URL), so its close / open / ack calls and its socket are accepted."""
        try:
            from core import local_session

            sc = QWebEngineScript()
            sc.setName("lucy-session")
            sc.setSourceCode(local_session.page_script(PORT))
            sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            sc.setRunsOnSubFrames(False)
            self.view.page().scripts().insert(sc)
        except Exception:  # noqa: BLE001 - a window without the key still shows what it is told (reads are open)
            _swallowed()


class StageController:
    def __init__(self, pet):
        self.pet = pet
        self.panel: _StageWindow | None = None
        self.sub: _StageWindow | None = None
        self._rects: dict[str, tuple] = {}
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        try:
            QApplication.instance().aboutToQuit.connect(self.close)
        except (RuntimeError, AttributeError):
            _swallowed()

    # ---- geometry inputs from her window ----
    def _pet_rect(self) -> geo.Rect:
        g = self.pet.frameGeometry()
        return (g.x(), g.y(), g.width(), g.height())

    def _avail_rect(self) -> geo.Rect:
        g = self.pet._screen_avail() or self.pet._geom()
        if g is None:
            return (0, 0, 1920, 1080)
        return (g.x(), g.y(), g.width(), g.height())

    def _tick(self) -> None:
        try:
            from core import stage

            snap = stage.snapshot()
            away = bool(getattr(self.pet, "_gorunmez", False)) or not self.pet.isVisible()
            self._sync("panel", snap["visible"] and not away)
            self._sync("sub", snap["sub_active"] and not away)
        except Exception:  # noqa: BLE001 - the stage never breaks her window's tick
            _swallowed()

    def _sync(self, which: str, want: bool) -> None:
        win = self.panel if which == "panel" else self.sub
        if not want:
            if win is not None and win.isVisible():
                win.hide()
            return
        if win is None:
            win = _StageWindow("panel" if which == "panel" else "subtitle", input_transparent=(which == "sub"))
            if which == "panel":
                self.panel = win
            else:
                self.sub = win
        pet, avail = self._pet_rect(), self._avail_rect()
        rect = geo.place_panel(pet, avail)[0] if which == "panel" else geo.place_subtitle(pet, avail)
        if self._rects.get(which) != rect:
            self._rects[which] = rect
            win.setGeometry(QRect(*rect))
        if not win.isVisible():
            win.show()
            try:   # her own windows are hidden from her screenshots and are never ledge candidates
                self.pet._own_hwnds()
            except Exception:  # noqa: BLE001
                _swallowed()

    def close(self) -> None:
        for w in (self.panel, self.sub):
            try:
                if w is not None:
                    w.close()
            except RuntimeError:
                _swallowed()
