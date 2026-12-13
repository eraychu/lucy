"""Pencere geometrisi, ekran sınırları, derinlik (pencere yüksekliği) (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import time
from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication
from body.pet_config import (  # noqa: F401
    DEPTH_MAX, DEPTH_MODE, GENISLIK, RESIZE_MIN_INTERVAL, YUKSEKLIK, _virtual_bounds, _walk_log,
)
from body import pet_physics as pp
from body import pet_windows
from core.jarvis_log import swallowed as _swallowed


REST_PREF = "body.rest"   # where she last stood still (core/preferences.py: Eray's place for her, kept across restarts)


def rest_record(screen_name, avail, cx, bottom):
    """The resting place as a monitor-relative record: which monitor (by name) and where on its work area `avail`
    (left, top, width, height) the window's horizontal centre and bottom edge are. Relative, so a rearranged desktop
    (monitor moved, primary changed) keeps her on the same monitor, in the same spot."""
    left, top, w, h = avail
    return {"monitor": str(screen_name), "dx": int(cx) - int(left), "dy": int(bottom) - int(top), "sw": int(w), "sh": int(h)}


def rest_target(rec, screens, width, height):
    """Window top-left (x, y) for a saved resting place, or None when it cannot be used: no record, the monitor is gone
    or its work area changed size, or the saved spot is not on it. `screens`: [(name, (left, top, width, height))]."""
    if not isinstance(rec, dict):
        return None
    try:
        name, dx, dy, sw, sh = str(rec["monitor"]), int(rec["dx"]), int(rec["dy"]), int(rec["sw"]), int(rec["sh"])
    except (KeyError, TypeError, ValueError):
        return None
    for sname, (left, top, w, h) in screens:
        if sname != name:
            continue
        if (w, h) != (sw, sh) or not (0 <= dx <= w and 0 < dy <= h) or width > w or height > h:
            return None
        x = max(left, min(left + dx - width // 2, left + w - width))
        return x, top + dy - height
    return None


class GeometryMixin:
    """DesktopPetWindow karışımı: pencere geometrisi, ekran sınırları, derinlik (pencere yüksekliği)."""

    # ---------- dinlenme yeri (yeniden başlatmada aynı yerde belirmek) ----------
    def _screens_avail(self):
        """[(name, (left, top, width, height))] work areas of the monitors that exist now."""
        out = []
        for scr in QGuiApplication.screens():
            g = scr.availableGeometry()
            out.append((scr.name(), (g.left(), g.top(), g.width(), g.height())))
        return out

    def _restore_rest(self):
        """Move to the saved resting place when it is still valid. True when she was placed there."""
        try:
            from core import preferences
            tgt = rest_target(preferences.get(REST_PREF), self._screens_avail(), self.width(), self.height())
        except (RuntimeError, AttributeError, TypeError, ValueError, OSError):
            return False
        if tgt is None:
            return False
        self.move(*tgt)
        self._rest_key = (self.x(), self.y(), self.width(), self.height())
        return True

    def _note_rest(self):
        """Called on an idle tick (not held, falling, walking, sitting on a window edge or in the panel): she stands
        still here. Saves the place when it changed since the last save (a few bytes, never per walking frame)."""
        if not getattr(self, "_rest_armed", False):   # not moved since start: keep the saved place (it may be on a monitor
            return                                   # that is away today; the default spot must not overwrite it)
        key = (self.x(), self.y(), self.width(), self.height())
        if key == getattr(self, "_rest_key", None) or not self._depth_enabled():
            return
        self._rest_key = key
        try:
            scr = QGuiApplication.screenAt(QPoint(self.x() + self.width() // 2, self.y() + max(1, self.height() - 2)))
            if scr is None:
                return
            g = scr.availableGeometry()
            rec = rest_record(scr.name(), (g.left(), g.top(), g.width(), g.height()),
                              self.x() + self.width() // 2, self.y() + self.height())
            from core import preferences
            if preferences.get(REST_PREF) != rec:
                preferences.set(REST_PREF, rec)
        except (RuntimeError, AttributeError, TypeError, ValueError, OSError):
            _swallowed()

    # ---------- konum ----------
    def _geom(self):
        try:
            return QApplication.primaryScreen().availableGeometry()
        except Exception:
            return None

    def _own_hwnds(self):
        """Kendi uygulama pencerelerimizi ledge adayı yapma (pet + panel)."""
        ids = set()
        try:
            ids.add(int(self.winId()))
        except Exception:
            _swallowed()
        try:
            for w in QApplication.topLevelWidgets():
                try:
                    if w is not None and w.isVisible():
                        ids.add(int(w.winId()))
                except Exception:
                    _swallowed()
        except Exception:
            _swallowed()
        try:
            pet_windows.set_own_hwnds(ids)
        except Exception:
            _swallowed()
        return ids

    def _clamp_pos(self, x, y):
        """Sanal ekran (tüm monitörler) sınırları içinde tut."""
        vx, vy, vw, vh = _virtual_bounds()
        x = max(vx, min(int(x), vx + vw - self.width()))
        y = max(vy, min(int(y), vy + vh - self.height()))
        return x, y

    def _screen_avail(self):
        """Pencerenin ALT-ORTA noktasındaki monitörün çalışma alanı.

        Alt-orta nokta seçildi: pencere yukarı doğru büyürken (yaklaşma) merkez
        başka monitöre kayarsa alt kenar yanlış ekrana yapışmasın.
        """
        try:
            px = self.x() + self.width() // 2
            py = self.y() + max(1, self.height() - 2)
            scr = QGuiApplication.screenAt(QPoint(px, py))
            if scr is None:
                scr = QGuiApplication.screenAt(QPoint(self.x() + self.width() // 2,
                                                      self.y() + self.height() // 2))
            if scr is None:
                scr = QGuiApplication.primaryScreen()
            return scr.availableGeometry()
        except Exception:
            return self._geom()

    def _bottom_y(self):
        g = self._screen_avail()
        return (g.bottom() - self.height()) if g else self.y()

    def _leftmost_avail(self):
        """Work area of the leftmost monitor (Eray 2026-11-29: Lucy and the panel open on the left monitor)."""
        try:
            scrs = list(QGuiApplication.screens())
            return min(scrs, key=lambda s: s.geometry().x()).availableGeometry() if scrs else None
        except (RuntimeError, AttributeError, ValueError):
            return None

    def _place_bottom_right(self, g=None):
        """Sağ alt köşe; ALT KENAR görev çubuğuna tam değer (ayak boşluğu yok). `g`: hedef çalışma alanı."""
        try:
            g = g or self._screen_avail() or self._geom()
            h = max(1, self.height())
            self.move(max(g.left(), g.right() - self.width()),
                      max(g.top(), g.bottom() - h))
        except Exception:
            self.move(1200, 300)

    def _max_window_height(self):
        g = self._screen_avail() or self._geom()
        return max(160, g.height()) if g else YUKSEKLIK * 2

    def _depth_enabled(self):
        """Panel (/desktop) modunda derinlik ölçeklendirmesi kapalı."""
        try:
            return "/desktop" not in (self.view.url().path() or "")
        except Exception:
            return True

    def _apply_depth(self, force=False):
        """Derinliği pencere YÜKSEKLİĞİNE uygula; alt kenar sabit.

        Kamera pencereye sığdırdığı için piksel boyu = h/(1+pad) → yaklaşırken
        karakter büyür, uzaklaşırken küçülür. Genişlik bilinçli olarak sabit:
        masaüstünde daha az yer kaplar ve boyutu zaten etkilemez.
        """
        if not self._depth_enabled():
            return
        max_h = self._max_window_height()
        if DEPTH_MODE == "headroom":
            h = pp.window_height(DEPTH_MAX, YUKSEKLIK, max_h=max_h)
        else:
            h = pp.window_height(self._depth, YUKSEKLIK, max_h=max_h)
        if not force and h == self.height():
            return
        now = time.time()
        if not force and (now - self._last_resize_t) < RESIZE_MIN_INTERVAL:
            return
        self._last_resize_t = now
        self.resize(GENISLIK, h)
        g = self._screen_avail() or self._geom()
        if g:
            self.move(max(g.left(), min(self.x(), g.right() - self.width())),
                      max(g.top(), g.bottom() - h))
        self._js("window.__lucy && window.__lucy.debug && window.__lucy.debug.setDepthInfo"
                 f" && window.__lucy.debug.setDepthInfo({{depth:{self._depth:.3f},"
                 f" maxDepth:{DEPTH_MAX:.3f}, h:{h},"
                 f" headroom:{'true' if DEPTH_MODE == 'headroom' else 'false'}}})")

    def _log_depth(self, now):
        if now - self._depth_log_t < 0.5:
            return
        self._depth_log_t = now
        # Geçiş yoksa (hedefe ulaşıldıysa) tekrar tekrar loglama.
        if abs(self._depth_target - self._depth) < 1e-4:
            return
        _walk_log(f"[depth] depth={self._depth:.3f} target={self._depth_target:.3f} "
                  f"h={self.height()} mode={DEPTH_MODE}")
