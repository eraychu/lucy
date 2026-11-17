"""Pencere geometrisi, ekran sınırları, derinlik (pencere yüksekliği) (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import time
from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication
from body.pet_config import (  # noqa: F401
    DEPTH_MAX, DEPTH_MODE, GENISLIK, RESIZE_MIN_INTERVAL, YUKSEKLIK, _virtual_bounds, _walk_log,
)
from core import pet_physics as pp
from core import pet_windows
from core.jarvis_log import swallowed as _swallowed


class GeometryMixin:
    """DesktopPetWindow karışımı: pencere geometrisi, ekran sınırları, derinlik (pencere yüksekliği)."""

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

    def _place_bottom_right(self):
        """Sağ alt köşe; ALT KENAR görev çubuğuna tam değer (ayak boşluğu yok)."""
        try:
            g = self._screen_avail() or self._geom()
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
