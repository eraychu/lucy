"""Yürüme/bırakma fiziği ve inisiyatif gezinmesi (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import math
import random
import time
from PySide6.QtCore import QTimer
from body.pet_config import (  # noqa: F401
    DEPTH_RATE, DRAG_LOG_HZ, DROP_FRICTION, DROP_GRAVITY, LEDGE_DROP_BELOW_RATIO, LEDGE_MIN_OVERLAP, LEDGE_RESIT_COOLDOWN_SEC, LEDGE_TOL, WALK_STEP_PX, _hold_log, _walk_log,
)
from body import pet_physics as pp
from body import pet_windows
from core.jarvis_log import swallowed as _swallowed


class LocomotionMixin:
    """DesktopPetWindow karışımı: yürüme/bırakma fiziği ve inisiyatif gezinmesi."""

    def _start_drop(self, allow_ledge: bool = True):
        self._walk_target = None
        self._set_locomotion("stop")
        # Pencere kenarına bırakıldı mı? (görev çubuğu yerine pencere üstü)
        if allow_ledge and getattr(self, "_sitting", None) is None:
            try:
                ledge = pet_windows.find_ledge(
                    self.x(), self.x() + self.width(), self.y() + self.height(),
                    exclude_hwnds=getattr(self, "_own_hwnds", lambda: set())(),
                    tol=LEDGE_TOL, min_overlap=LEDGE_MIN_OVERLAP,
                    tol_above=LEDGE_TOL,
                    tol_below=int(self.height() * LEDGE_DROP_BELOW_RATIO),
                )
            except Exception:
                ledge = None
            if ledge is not None:
                try:
                    recent = (time.time() - float(getattr(self, "_ledge_last_leave_at", 0.0) or 0.0)) < LEDGE_RESIT_COOLDOWN_SEC
                    same = int(ledge.hwnd) == int(getattr(self, "_ledge_last_hwnd", 0) or 0)
                    if recent and same:
                        ledge = None
                except Exception:
                    _swallowed()
            if ledge is not None and self._sit_on_ledge(ledge):
                return
        self._sitting = None
        self._dropping = True
        self._drop_vy = 0.0
        # Bırakma momentumu: sürükleme hızının yarısı yatayda devam eder.
        self._drop_vx = pp.clamp_velocity(self._hold_vx * 0.5, 2500.0)
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._set_pose("falling")
        self._record_pose_safe("falling")
        _hold_log(f"release vx={self._drop_vx:.0f} depth={self._depth:.2f}")
        try:
            from server import emit_interaction_threadsafe
            emit_interaction_threadsafe("drop", "body", 0.5, "pet")
        except Exception:
            _swallowed()

    def _pump_moves(self):
        while not self._cmd_q.empty():
            try:
                self._handle_cmd(self._cmd_q.get_nowait())
            except Exception:
                _swallowed()

        now = time.time()
        dt = min(0.1, max(1e-4, now - self._last_tick))
        self._last_tick = now

        # Pencere kenarında oturuyorsa: pencereyi takip et / kaybolursa düş.
        tick_sit = getattr(self, "_tick_sitting", None)
        if callable(tick_sit) and tick_sit(now):
            return

        # --- Derinlik geçişi: yaklaşma/uzaklaşma (pencere büyür/küçülür) ---
        if abs(self._depth_target - self._depth) > 1e-4 and not self._dragging:
            self._depth, done = pp.depth_step(self._depth, self._depth_target, dt, DEPTH_RATE)
            self._apply_depth()
            if done:
                # Son 1 px'i garanti et: throttle yüzünden 388'de kalmasın.
                self._apply_depth(force=True)
                if self._walk_dir in ("forward", "back"):
                    self._walk_target = None
                    self._set_locomotion("stop")
                    _walk_log(f"[depth] hedefe ulaştı depth={self._depth:.3f} h={self.height()}")
        self._log_depth(now)

        # Emniyet kemeri: yürüme aktifken (x, y, YÜKSEKLİK) 300 ms değişmezse dur.
        if self._walk_dir in ("left", "right", "forward", "back") and not self._dropping:
            pos = (self.x(), self.y(), self.height())
            if pos != self._last_pos:
                self._last_pos = pos
                self._last_move_t = now
            elif now - self._last_move_t > 0.3:
                self._walk_target = None
                self._depth_target = self._depth
                self._set_locomotion("stop")
                self._last_move_t = now
                try:
                    from core import self_state
                    self_state.record_state("idle")
                    _walk_log("watchdog: 300ms hareketsizlik -> stopWalk/idle", level="warning")
                except Exception:
                    _swallowed()

        # Sürüklerken imleç durursa hız sıfıra sönsün (yoksa hep yatar kalır).
        if self._dragging and (now - self._last_drag_t) > 0.05:
            decay = math.exp(-8.0 * dt)
            self._hold_vx *= decay
            self._hold_vy *= decay
            if abs(self._hold_vx) < 5.0:
                self._hold_vx = 0.0
            if abs(self._hold_vy) < 5.0:
                self._hold_vy = 0.0
            self._send_motion()

        # Sürükleme telemetrisi: hız + ivme (system.log'a kanıt).
        if self._dragging and (now - getattr(self, "_last_drag_log_t", 0.0)) > (1.0 / DRAG_LOG_HZ):
            self._last_drag_log_t = now
            speed = math.hypot(self._hold_vx, self._hold_vy)
            ax_now = getattr(self, "_drag_ax", 0.0)
            ay_now = getattr(self, "_drag_ay", 0.0)
            _hold_log(f"drag vx={self._hold_vx:.0f} vy={self._hold_vy:.0f} "
                      f"ax={ax_now:.0f} ay={ay_now:.0f} speed={speed:.0f} "
                      f"region={getattr(self, '_hold_region', '?')}")
            if speed > 1800:
                from core.system_log import system_log
                system_log("info", "mood", f"harsh drag speed={speed:.0f} ax={ax_now:.0f}")
            # Yön değişimi (sert sallama) anında ayrıca logla.
            cur_dir = 1 if self._hold_vx > 120 else (-1 if self._hold_vx < -120 else 0)
            last_dir = getattr(self, "_last_drag_dir", 0)
            if cur_dir and last_dir and cur_dir != last_dir:
                _hold_log(f"drag direction flip vx={self._hold_vx:.0f} ax={ax_now:.0f}", level="warning")
            if cur_dir:
                self._last_drag_dir = cur_dir

        if self._dropping and self._dragging:
            # Emniyet: elde tutulan Lucy'ye yerçekimi UYGULANMAZ (tutma düşüşü bitirir).
            self._dropping = False
            self._drop_vx = 0.0
            self._drop_vy = 0.0
        if self._dropping:
            self._drop_vy += DROP_GRAVITY * dt
            nx = self.x() + int(self._drop_vx * dt)
            ny = self.y() + int(self._drop_vy * dt)
            self._drop_vx *= math.exp(-DROP_FRICTION * dt)
            bx, by = self._clamp_pos(nx, ny)
            self.move(bx, by)
            # Düşerken pencere hızı: saç/etek yukarı savrulsun (+y yukarı → vy negatif).
            self._hold_vx = self._drop_vx
            self._hold_vy = -self._drop_vy
            self._send_motion()
            self._report_screen()
            if by >= self._bottom_y():
                impact = self._drop_vy
                self._dropping = False
                self._drop_vy = 0.0
                self._drop_vx = 0.0
                self._hold_vx = 0.0
                self._hold_vy = 0.0
                self._js("window.__lucy && window.__lucy.setLanding && "
                         f"window.__lucy.setLanding({impact:.0f})")
                self._set_pose("landing")
                from perception import touch_gate
                touch_gate.note_settle()
                self._bump()
                self._record_pose_safe("landing")
                # İniş darbesi: kumaş aşağı savrulur (vy pozitif → sözde kuvvet aşağı).
                self._js("window.__lucy && window.__lucy.setMotion && "
                         f"window.__lucy.setMotion(0,{min(1500.0, impact * 0.35):.0f})")
                QTimer.singleShot(160, lambda: self._js(
                    "window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)"))
                # Tek iniş saati PostureMachine.LANDING_SEC: kayıt ondan SONRA (eskiden 750 ms < 900 ms
                # → character_state "landing"de kalıyordu).
                from core.posture.machine import LANDING_SEC
                QTimer.singleShot(int(LANDING_SEC * 1000) + 60, self._record_pose_if_settled)
                _hold_log(f"landed impact={impact:.0f} at=({self.x()},{self.y()})")
            return
        if self._walk_target:
            tx, _ty = self._walk_target
            ty = self._bottom_y()        # derinlik değişirse hedef y bayatlamasın
            self._walk_target = (tx, ty)
            cx, cy = self.x(), self.y()
            dx, dy = tx - cx, ty - cy
            dist = math.hypot(dx, dy)
            if dist <= WALK_STEP_PX:
                self.move(tx, ty)
                self._walk_target = None
                self._set_locomotion("stop")
            else:
                step = min(WALK_STEP_PX, dist)
                nx, ny = self._clamp_pos(cx + int(step * dx / dist), cy + int(step * dy / dist))
                if nx == cx and ny == cy:
                    self._walk_target = None
                    self._set_locomotion("stop")
                else:
                    self.move(nx, ny)
            self._report_screen()

    def _initiative_roam(self) -> bool:
        """İnisiyatif motoru 'gezin' dedi: uygunsa bir yöne yürü (thread-safe kuyruk). Yürüdüyse True."""
        try:
            from core import posture
            if posture.current() != "standing":
                return False
        except Exception:
            return False
        if self._dragging or self._dropping or self._walk_target:
            return False
        if getattr(self, "_sitting", None) is not None:
            return False
        if abs(self._depth_target - self._depth) > 1e-4:
            return False
        # Yön çeşitliliği: ileri/geri pencereyi büyütüp küçültür.
        d = random.choices(["left", "right", "forward", "back"], weights=[34, 34, 16, 16], k=1)[0]
        return bool(self.enqueue({"op": "walk_dir", "dir": d}))
