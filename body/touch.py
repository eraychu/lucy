"""Dokunma/tutma: tıklama-sürükleme olayları, tutma bölgesi, dürtme, imleç (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import ctypes
import time
from PySide6.QtCore import QEvent
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from body.pet_config import (  # noqa: F401
    _hold_log, _touch_log,
)
from body import pet_physics as pp
from core.jarvis_log import swallowed as _swallowed


def _gate():
    from perception import touch_gate
    return touch_gate


GAZE_TARGET_STEP = 0.004   # normalised units; below this a target move is not re-sent


def _gaze_norm(pet, gx, gy):
    """Logical screen px -> the cursor's normalised window space (same mapping as `_push_cursor`)."""
    nx = ((gx - pet.x()) / max(1, pet.width())) * 2 - 1
    ny = -(((gy - pet.y()) / max(1, pet.height())) * 2 - 1)
    return max(-8.0, min(8.0, nx)), max(-8.0, min(8.0, ny))


def _push_gaze_target(pet):
    """Qt thread, cursor tick (<= 30 Hz): push the body/gaze.py target in the cursor's normalised space.

    Physical rects become logical here (`_ledge_logical`, the ledge-sitting helper). Re-sent only when the
    value moves (Lucy walks, the window moves) or after a page reload; a clear is sent once.
    """
    try:
        from body import gaze as _gaze_owner
        if getattr(pet, "_cursor_sent", None) is None:
            pet._gaze_sent = None if getattr(pet, "_gaze_sent", None) is None else "reload"
        tgt = _gaze_owner.active()
        if tgt is None:
            if getattr(pet, "_gaze_sent", None) is not None:
                pet._js("window.__setGazeTarget && window.__setGazeTarget(null);")
                pet._gaze_sent = None
            return
        if tgt.get("rect_phys"):
            from body import pet_windows
            l, t, r, b = tgt["rect_phys"]
            lr = pet._ledge_logical(pet_windows.WindowRect(0, "", l, t, r, b))
            gx, gy = (lr.left + lr.right) / 2.0, (lr.top + lr.bottom) / 2.0
        else:
            gx, gy = tgt["point_logical"]
        nx, ny = _gaze_norm(pet, gx, gy)
        sent = getattr(pet, "_gaze_sent", None)
        if isinstance(sent, tuple) and abs(sent[0] - nx) < GAZE_TARGET_STEP and abs(sent[1] - ny) < GAZE_TARGET_STEP:
            return
        pet._js(f"window.__setGazeTarget && window.__setGazeTarget({nx:.4f},{ny:.4f});")
        pet._gaze_sent = (nx, ny)
    except (AttributeError, TypeError, ValueError, RuntimeError, ImportError):
        _swallowed()


class TouchMixin:
    """DesktopPetWindow karışımı: dokunma/tutma: tıklama-sürükleme olayları, tutma bölgesi, dürtme, imleç."""

    def _probe_grab_region(self, pt):
        """Basılan noktanın modeldeki bölgesini JS'e sorar (asenkron)."""
        try:
            gx = (pt.x() - self.x()) / max(1, self.width())
            gy = (pt.y() - self.y()) / max(1, self.height())
            nx = max(-1.0, min(1.0, gx * 2 - 1))
            ny = max(-1.0, min(1.0, -(gy * 2 - 1)))
            self.view.page().runJavaScript(
                "window.__lucy && window.__lucy.debug && window.__lucy.debug.hitTest"
                f" ? window.__lucy.debug.hitTest({nx:.4f},{ny:.4f}) : null",
                self._on_grab_hit)
        except Exception:
            _swallowed()

    def _on_grab_hit(self, res):
        try:
            region = res.get("region") if isinstance(res, dict) else None
            if region:
                self._hold_region = str(region)
                from core import self_state
                self_state.record_contact(self._hold_region, "grab")
                self._js("window.__lucy && window.__lucy.setGrabRegion && "
                         f"window.__lucy.setGrabRegion('{self._hold_region}')")
                _hold_log(f"grab region={self._hold_region} rel={res.get('rel')}")
                try:
                    from server import emit_interaction_threadsafe
                    emit_interaction_threadsafe("grab", self._hold_region, 0.5, "pet")
                except Exception:
                    _swallowed()
            else:
                self._hold_region = "empty"
                _hold_log("grab region=empty (model dışı)")
        except Exception:
            _swallowed()

    def _probe_poke(self, pt):
        """Hızlı tek tıklamada bölgeyi raycast'ten alıp poke'u JS'e iletir."""
        try:
            gx = (pt.x() - self.x()) / max(1, self.width())
            gy = (pt.y() - self.y()) / max(1, self.height())
            nx = max(-1.0, min(1.0, gx * 2 - 1))
            ny = max(-1.0, min(1.0, -(gy * 2 - 1)))
            self.view.page().runJavaScript(
                "window.__lucy && window.__lucy.debug && window.__lucy.debug.pokeAt"
                f" ? window.__lucy.debug.pokeAt({nx:.4f},{ny:.4f}) : null",
                self._on_poke_result)
        except Exception:
            _swallowed()

    def _on_poke_result(self, res):
        try:
            region = res.get("region") if isinstance(res, dict) else None
            if region:
                _touch_log(f"poke region={region} annoyance={res.get('annoyance')} "
                           f"streak={res.get('streak')}")
            else:
                _touch_log("poke ignored (model dışı / dedupe)")
        except Exception:
            _swallowed()

    # ---------- tut / sürükle / düş ----------
    def _begin_grab(self, pt, now, *, mid_air: bool = False):
        """Tutmayı başlat. Havada (düşerken) yakalandıysa düşüş ANINDA durur.

        Eskiden `_dropping` tutulunca kapanmıyordu: `_pump_moves` her karede yerçekimini uygulamaya
        devam ediyor, fare durunca Lucy elden kayıp düşüyordu (canlı test 2026-11-18).
        """
        self._dragging = True
        _gate().note_grab_start()
        if getattr(self, "_dropping", False):
            self._dropping = False
            self._drop_vx = 0.0
            self._drop_vy = 0.0
        self._walk_target = None
        self._depth_target = self._depth      # tutarken derinlik DONAR
        self._set_locomotion("stop")
        if self._sitting is not None:
            self._leave_ledge("drag start")
        self._prev_motion_v = (0.0, 0.0)
        self._last_drag_dir = 0
        self._set_pose("grabbed")
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._last_drag_t = now
        self._last_drag_pt = pt
        self._last_motion_t = 0.0
        self._record_pose_safe("grabbed")
        # Basılan bölgeyi (bel/göğüs/baş) JS raycast'ten al.
        self._probe_grab_region(self._press_global if self._press_global is not None else pt)
        _hold_log(f"grab at=({pt.x()},{pt.y()}) depth={self._depth:.2f} h={self.height()}"
                  + (" (havada yakalandı)" if mid_air else ""))

    def eventFilter(self, obj, event):
        if hasattr(obj, "window") and obj.window() is self:
            et = event.type()
            if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._pressed = True
                self._dragging = False
                self._press_t = time.time()
                self._press_global = event.globalPosition().toPoint()
                self._drag_offset = self._press_global - self.frameGeometry().topLeft()
                if getattr(self, "_dropping", False):
                    # Düşerken basıldı: fare kıpırdamasa da HEMEN yakala (6 px eşiği beklenmez;
                    # yoksa pencere imlecin altından kayıp gidiyordu).
                    self._begin_grab(self._press_global, self._press_t, mid_air=True)
            elif et == QEvent.Type.MouseMove and self._pressed and (event.buttons() & Qt.MouseButton.LeftButton):
                pt = event.globalPosition().toPoint()
                now = time.time()
                if not self._dragging and self._press_global is not None:
                    if (pt - self._press_global).manhattanLength() > 6:
                        self._begin_grab(pt, now)
                if self._dragging and self._drag_offset is not None:
                    # Pencere hızı: son ölçümden bu yana gerçek yer değişimi.
                    dtm = max(1e-3, now - self._last_drag_t)
                    if self._last_drag_pt is not None:
                        dx = pt.x() - self._last_drag_pt.x()
                        dy = pt.y() - self._last_drag_pt.y()
                        self._hold_vx = pp.clamp_velocity(0.35 * self._hold_vx + 0.65 * (dx / dtm), 6000)
                        # +y YUKARI: pencere aşağı giderse vy negatif olur.
                        self._hold_vy = pp.clamp_velocity(0.35 * self._hold_vy + 0.65 * (-dy / dtm), 6000)
                    self._last_drag_t = now
                    self._last_drag_pt = pt
                    nx, ny = self._clamp_pos(pt.x() - self._drag_offset.x(), pt.y() - self._drag_offset.y())
                    self.move(nx, ny)
                    self._send_motion()
                    self._report_screen()
            elif et == QEvent.Type.MouseButtonRelease:
                was_drag = self._dragging
                press_pt = self._press_global
                held_ms = (time.time() - self._press_t) if self._press_t else 0.0
                self._pressed = False
                self._dragging = False
                self._press_global = None
                self._drag_offset = None
                self._last_drag_pt = None
                self._press_t = 0.0
                if was_drag:
                    _gate().note_grab_end()
                    self._start_drop()
                elif press_pt is not None and 0.0 < held_ms <= 0.30:
                    # Hızlı tek tıklama → poke (bölge raycast ile belirlenir).
                    self._probe_poke(press_pt)
        return super().eventFilter(obj, event)

    def _push_cursor(self):
        _push_gaze_target(self)
        try:
            # QCursor.pos() Qt'nin mantıksal koordinatıdır (DPI ölçekli ekranda da pencereyle aynı birim).
            pt = QCursor.pos()
            gx = (pt.x() - self.x()) / max(1, self.width())
            gy = (pt.y() - self.y()) / max(1, self.height())
            inside = (0.0 <= gx <= 1.0 and 0.0 <= gy <= 1.0)
            # ±1'e kırpma YOK: imleç pencere dışındayken ne kadar uzakta olduğu bakışa gitsin.
            nx = max(-8.0, min(8.0, gx * 2 - 1))
            ny = max(-8.0, min(8.0, -(gy * 2 - 1)))
            pressed = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
            # Push only on change: JS keeps the last value (gaze smoothing runs in its own frame loop),
            # so resending an identical sample is idle bridge traffic. The key is the sent text's precision.
            key = (f"{nx:.4f}", f"{ny:.4f}", pressed, inside)
            if key == getattr(self, "_cursor_sent", None):
                return
            self._js("window.__setCursor && window.__setCursor("
                     f"{key[0]},{key[1]},{'true' if pressed else 'false'},{'true' if inside else 'false'});")
            self._cursor_sent = key
            # The same changed sample feeds her reflex sense (perception/reflex: a cursor rushing at her); nothing
            # is published while the cursor rests.
            from core import bus
            bus.publish(bus.USER_GAZE, inside=inside, nx=nx, ny=ny, x=pt.x(), y=pt.y())
        except Exception:
            _swallowed()
