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

# --- C5 W1 gait: clip-led cruise, turn-length ramp, ease-out, sub-pixel position -------------------------------
# Shared with frontend/js/avatar.js (same names; tests/walk_gait_test.py checks they match).
YAW_DAMP = 8.0                 # facing damp rate (1/s) of the body turn toward the walk direction
WALK_NATURAL_H_PER_S = 0.81    # walk clip at timeScale 1: zero-slip speed in window heights/s (probe stride
                               # 364.5 px/s at h=450, probe-main 2026-11-22)
WALK_CADENCE_MIN = 0.8         # clip timeScale bounds: no slow-motion shuffle, no scurry
WALK_CADENCE_MAX = 1.25
# Python only.
TURN_DONE = 0.02               # the turn counts as finished with 2 % of its angle left
WALK_RAMP_S = math.log(1.0 / TURN_DONE) / YAW_DAMP   # ~0.49 s: cruise only once the turn is done
WALK_BRAKE_S = WALK_RAMP_S     # the stop turns back to the viewer with the same damp
WALK_FLOOR_PX_S = 8.0          # minimum speed while a gait runs: an integer pixel within 125 ms (300 ms seatbelt)
SPEED_PUSH_MIN_S = 1.0 / 30.0  # speed reaches JS at <= 30 Hz ...
SPEED_PUSH_REL = 0.05          # ... and only on a >= 5 % change


def _smoothstep(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def body_state() -> dict:
    """The single walk/crossing state assembly (C5): body fatigue (core/mind/motion), arousal (mood energy). Dev
    overrides (`core/dev_overrides`, JARVIS_DEV_API=1 only) are read here and nowhere else."""
    st = {"fatigue": 0.0, "arousal": 0.5}
    try:
        from core.mind import motion
        st["fatigue"] = float(motion.level())
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()
    try:
        from soul import mood
        st["arousal"] = float((mood.emotion_axes() or {}).get("energy", 0.5))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
    try:
        from core import dev_overrides
        ov = dev_overrides.get_body_state()
        if ov:
            st.update(ov)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    return st


def cadence_factor(state: dict, urgent: bool = False) -> float:
    """State -> walk cadence (1 = the clip's natural pace): tired slower, aroused / asked by Eray faster. Physics of
    the body, not temperament; bounded by the clip's cadence range."""
    def unit(k, d):
        try:
            v = float(state.get(k, d))
        except (TypeError, ValueError):
            return d
        return min(1.0, max(0.0, v)) if math.isfinite(v) else d
    k = 1.0 - 0.25 * unit("fatigue", 0.0) + 0.3 * (unit("arousal", 0.5) - 0.5) + (0.12 if urgent else 0.0)
    return min(WALK_CADENCE_MAX, max(WALK_CADENCE_MIN, k))


def cruise_speed(height: float, factor: float) -> float:
    """Cruise px/s = natural stride speed at this window height x cadence (the character's pixel size scales with
    the window height, avatar.js placeCamera)."""
    return WALK_NATURAL_H_PER_S * max(1.0, float(height)) * min(WALK_CADENCE_MAX, max(WALK_CADENCE_MIN, factor))


def stop_distance(v: float, cruise: float) -> float:
    """Distance to brake from `v` with the constant deceleration that stops cruise in WALK_BRAKE_S."""
    a = max(1e-6, cruise / WALK_BRAKE_S)
    return v * v / (2.0 * a)


def _ramp_time_for(v: float, cruise: float) -> float:
    """Ramp time at which the eased start reaches speed `v` (inverse of the smoothstep ramp, by bisection)."""
    u = max(0.0, min(1.0, v / max(cruise, 1e-6)))
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if _smoothstep(mid) < u:
            lo = mid
        else:
            hi = mid
    return hi * WALK_RAMP_S


def gait_speed(elapsed: float, remaining: float, cruise: float) -> float:
    """Speed now: eased start over the turn (WALK_RAMP_S), constant-deceleration ease-out toward the target."""
    v_acc = cruise * _smoothstep(elapsed / WALK_RAMP_S)
    v_brk = math.sqrt(max(0.0, 2.0 * (cruise / WALK_BRAKE_S) * max(0.0, remaining)))
    return max(WALK_FLOOR_PX_S, min(cruise, v_acc, v_brk))


def begin_walk(pet, tx: int, ty: int, urgent: bool = False, now: float | None = None) -> str:
    """Start or retarget a walk to window x `tx` (GUI thread; bridge `walk_to`). Returns the locomotion direction
    to show now ("left"/"right"). A retarget keeps the gait going: same direction with room to brake -> only the
    target moves; otherwise she brakes first (a stop point she can reach) and walks on to `tx` afterwards."""
    now = time.time() if now is None else now
    g = getattr(pet, "_gait", None)
    if g is not None and pet._walk_target is not None and g["v"] > WALK_FLOOR_PX_S:
        s = 1 if tx > g["fx"] else -1
        brake = stop_distance(g["v"], g["cruise"])
        if s == g["dir"] and abs(tx - g["fx"]) >= brake:
            # Speed stays continuous: while braking/settling she re-accelerates along the ramp from her current
            # speed (no jump back to cruise in one tick).
            g.update(tx=float(tx), then=None, settled=False, sent_v=None,
                     t0=now - _ramp_time_for(g["v"], g["cruise"]))
        else:
            bx, _by = pet._clamp_pos(int(round(g["fx"] + g["dir"] * brake)), ty)
            g.update(tx=float(bx), then=int(tx))
            if g.get("settled"):
                # Already fading to idle: keep the clip stopped; the walk on starts from rest at the stop point.
                g["urgent"] = bool(g.get("urgent") or urgent)
                pet._walk_target = (int(round(g["tx"])), ty)
                return "stop"
        g["urgent"] = bool(g.get("urgent") or urgent)
        pet._walk_target = (int(round(g["tx"])), ty)
        return "right" if g["dir"] > 0 else "left"
    if g is not None:
        _end_gait(pet, now)
    d = 1 if tx > pet.x() else -1
    factor = cadence_factor(body_state(), urgent)
    pet._gait = {"fx": float(pet.x()), "tx": float(tx), "dir": d, "v": 0.0, "t0": now, "start": now,
                 "factor": factor, "cruise": cruise_speed(pet.height(), factor), "then": None, "urgent": urgent,
                 "sent_v": None, "sent_t": -1e9}
    pet._walk_target = (int(tx), ty)
    return "right" if d > 0 else "left"


def brake_walk(pet) -> bool:
    """`stop` while walking: brake to the reachable stop point instead of freezing. False = nothing to brake."""
    g = getattr(pet, "_gait", None)
    if g is None or pet._walk_target is None or g["v"] <= WALK_FLOOR_PX_S:
        return False
    ty = pet._walk_target[1]
    bx, _by = pet._clamp_pos(int(round(g["fx"] + g["dir"] * stop_distance(g["v"], g["cruise"]))), ty)
    g.update(tx=float(bx), then=None)
    pet._walk_target = (bx, ty)
    return True


def _end_gait(pet, now: float) -> None:
    """Gait over (arrived, stopped, grabbed): the walked seconds become body effort (core/mind/motion). Billed from
    the last gait tick, never `now`, so an idle gap (seat, stall) before the cleanup is not counted as walking."""
    g, pet._gait = getattr(pet, "_gait", None), None
    if not g:
        return
    try:
        from core.mind import motion
        walked = max(0.0, float(g.get("last", g["start"])) - g["start"])
        motion.note_effort("walk", walked, now=now)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()


def _push_speed(pet, g: dict, now: float) -> None:
    """Walk speed to JS (clip cadence): <= 30 Hz and only on a >= 5 % change."""
    sent = g["sent_v"]
    if g.get("settled") or now - g["sent_t"] < SPEED_PUSH_MIN_S:   # settled: JS already fades to idle
        return
    if sent is not None and abs(g["v"] - sent) < SPEED_PUSH_REL * max(sent, 1.0):
        return
    g["sent_v"], g["sent_t"] = g["v"], now
    d = "right" if g["dir"] > 0 else "left"
    pet._js(f"window.__lucy && window.__lucy.setLocomotion && window.__lucy.setLocomotion('{d}',{g['v']:.1f})")


def _gait_tick(pet, now: float, dt: float) -> None:
    """One walk tick: speed from the profile, float x accumulator, integer window move."""
    tx_i, _ty = pet._walk_target
    ty = pet._bottom_y()           # derinlik değişirse hedef y bayatlamasın
    g = getattr(pet, "_gait", None)
    if g is None or int(round(g["tx"])) != int(tx_i):
        # Target set without begin_walk (legacy callers, tests): a fresh gait from rest toward it.
        _end_gait(pet, now)
        begin_walk(pet, int(tx_i), ty, now=now)
        g = pet._gait
    g["last"] = now
    pet._walk_target = (int(round(g["tx"])), ty)
    cx, cy = pet.x(), pet.y()
    if abs(cx - round(g["fx"])) > 1:   # moved by someone else (clamp, screen change): resync
        g["fx"] = float(cx)
    remaining = (g["tx"] - g["fx"]) * g["dir"]
    v = gait_speed(now - g["t0"], remaining, g["cruise"])
    slowing = v < g["v"]
    g["v"] = v
    if slowing and not g.get("settled") and v < WALK_CADENCE_MIN * WALK_NATURAL_H_PER_S * pet.height():
        # Braked to the clip's slowest cadence: the last stretch is the settle. The clip fades to idle now (JS stop
        # fade) while the window glides to the stop point, so the feet do not skate at the cadence floor.
        g["settled"] = True
        pet._set_locomotion("stop")
    step = v * dt
    if remaining <= step:
        pet.move(int(round(g["tx"])), ty)
        nxt = g.get("then")
        settled = bool(g.get("settled"))
        if nxt is not None and abs(nxt - pet.x()) > 1:
            # Braked for a retarget the other way (or too close to brake): walk on from rest, the turn first.
            urgent = bool(g.get("urgent"))
            _end_gait(pet, now)
            pet._set_locomotion(begin_walk(pet, int(nxt), ty, urgent=urgent, now=now))
        else:
            _end_gait(pet, now)
            pet._walk_target = None
            if not settled:
                pet._set_locomotion("stop")
        pet._report_screen(force=True)   # arrival: the place line must not lag behind her
        return
    g["fx"] += g["dir"] * step
    want_x = int(round(g["fx"]))
    dy = ty - cy
    lim = max(1.0, step)
    ny = cy + (dy if abs(dy) <= lim else int(math.copysign(lim, dy)))
    nx, ny = pet._clamp_pos(want_x, ny)
    if nx != want_x and nx == cx and ny == cy:
        # Blocked at the screen edge: stop where she stands.
        _end_gait(pet, now)
        pet._walk_target = None
        pet._set_locomotion("stop")
        pet._report_screen(force=True)
        return
    if nx != want_x:
        g["fx"] = float(nx)
    if (nx, ny) != (cx, cy):
        pet.move(nx, ny)
    _push_speed(pet, g, now)
    pet._report_screen()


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
        if getattr(self, "_roam_req", None) and not self._walk_target:
            self._report_roam_end()   # istekli yürüyüş bitti (vardı / yolda durdu): sonuç gövdenin yerinden

        now = time.time()
        dt = min(0.1, max(1e-4, now - self._last_tick))
        self._last_tick = now

        # Walk cleared elsewhere (grab, ledge, pose, drop): end the gait before the ledge early return, or a ledge
        # seat keeps it alive until she leaves.
        if getattr(self, "_gait", None) is not None and not self._walk_target:
            _end_gait(self, now)
        # Pencere kenarında oturuyorsa: pencereyi takip et / kaybolursa düş.
        tick_sit = getattr(self, "_tick_sitting", None)
        if callable(tick_sit) and tick_sit(now):
            return
        # Idle tick: nothing below would run (each block is gated on one of these), so return before
        # any geometry/JS work. The timer itself never stops: it is the only drain of the cross-thread
        # _cmd_q above, and a QTimer cannot be restarted from a non-Qt thread.
        if (not self._walk_target and not self._dropping and not self._dragging
                and self._walk_dir not in ("left", "right", "forward", "back")
                and abs(self._depth_target - self._depth) <= 1e-4):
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
                self._report_screen(force=True)   # landed: the place line names the floor she is on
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
            _gait_tick(self, now, dt)

    def _initiative_roam(self, hedef: dict | None = None) -> bool:
        """İnisiyatif motoru 'gezin' dedi: uygunsa yürü (thread-safe kuyruk). Kuyruğa girdiyse True.

        `hedef` yoksa (doğrudan çağrı) `kesif` niyeti. İnisiyatif yolunda (CT1 B9) backend niyeti söyler
        (`{"niyet": "kesif"}`): inisiyatif iş parçacığından çağrıldığı için burada Qt'ye DOKUNULMAZ; niyet
        kuyruğa `roam` komutu olarak girer, yer GUI iş parçacığında (`_handle_cmd` → `_roam_to`) kabuğun geometrisiyle
        çözülür (K4). Hazır x'li hedef doğrudan `walk_to`. Dönüş "kuyruğa girdi"dir; varış doğrulaması C5'te."""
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
        if hedef is None:
            hedef = {"niyet": "kesif"}   # no fixed 140 px step: the place comes from destinations (W1)
        if "x" in hedef:
            _walk_log(f"gezinme hedefi x={hedef['x']} ({hedef.get('monitor', '')})")
            return bool(self.enqueue({"op": "walk_to", "x": int(hedef["x"]), "source": "auto"}))
        niyet = str(hedef.get("niyet") or "")
        cmd = {"op": "roam", "niyet": niyet, "source": "auto"}
        for k in ("ekran", "istek"):   # Eray'ın istediği yön ve isteğin kimliği (sonuç `initiative.note_walk`'a)
            if hedef.get(k):
                cmd[k] = str(hedef[k])
        return bool(niyet) and bool(self.enqueue(cmd))

    def _roam_to(self, cmd: dict) -> bool:
        """GUI iş parçacığı (`_handle_cmd`): `roam` niyetinin yerini çöz ve oraya yürü. Kuyrukta beklerken Lucy
        tutulduysa/düştüyse/oturduysa yürümez. Yer yoksa False (yalnız günlük; dürtü backend'de zaten harcandı).
        CT1 final: kuyrukta beklerken başka bir yürüme (Eray'ın walk_to'su) başladıysa onu ezmez; ayakta değilken (iniş,
        yatma) yürümez."""
        cmd = cmd or {}
        istek, ekran = str(cmd.get("istek") or ""), str(cmd.get("ekran") or "")
        if self._dragging or self._dropping or self._walk_target or getattr(self, "_sitting", None) is not None:
            self._report_walk(istek, "engellendi", neden="o an tutuluyordun, düşüyordun ya da zaten yürüyordun")
            return False
        try:
            from core import posture
            if posture.current() != "standing":
                self._report_walk(istek, "engellendi", neden="ayakta değildin")
                return False
        except (ImportError, AttributeError, RuntimeError):
            self._report_walk(istek, "engellendi", neden="duruşun okunamadı")
            return False
        hedef = self._roam_destination(str(cmd.get("niyet") or ""), ekran)
        if not hedef:
            _walk_log(f"gezinme: '{cmd.get('niyet')}' ({ekran or 'yön yok'}) için uygun yer yok")
            self._report_walk(istek, "yer_yok", neden=self._roam_no_place(ekran))
            return False
        _walk_log(f"gezinme hedefi x={hedef['x']} ({hedef.get('monitor', '')})")
        walk = {"op": "walk_to", "x": int(hedef["x"]), "source": str(cmd.get("source") or "auto")}
        if istek:
            walk["istek"] = istek   # Eray asked: she walks a little faster (W1 cadence)
        self._handle_cmd(walk)
        if istek:
            self._roam_req = {"istek": istek, "x": int(hedef["x"]), "geom": hedef.get("geom")}
            self._report_walk(istek, "yola_cikti")
        return True

    def _report_walk(self, istek: str, durum: str, neden: str = "") -> None:
        """İstekli yürüyüşün kabuktaki gerçek sonucu backend'e (`initiative.note_walk`; istek kimliği yoksa hiçbir
        şey). Bildirim düşerse yürüyüş yine sürer; istek tarafı "haber gelmedi" der (sahte başarı yok)."""
        if not istek:
            return
        try:
            from core.mind import initiative
            initiative.note_walk(istek, durum, neden=neden)
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
            _swallowed()

    def _roam_no_place(self, ekran: str) -> str:
        """Yer bulunamadıysa nedeni (geometriden): o yönde monitör yok mu, yoksa o ekranda boş yer mi yok."""
        if not ekran:
            return "gidecek boş bir yer yoktu"
        from body import destinations
        try:
            yan = destinations.yandaki(self._roam_screens(), {"x": self.x(), "w": self.width()}, ekran)
        except (RuntimeError, OSError, AttributeError, TypeError, ValueError):
            _swallowed()
            return "ekranlar okunamadı"
        if not yan:
            return {"sol": "solunda başka bir ekran yoktu", "sag": "sağında başka bir ekran yoktu"}.get(
                ekran, "başka bir ekran yoktu")
        return "o ekranda gidecek boş bir yer yoktu"

    def _report_roam_end(self) -> None:
        """İstekli yürüyüş durdu (`_walk_target` boşaldı: vardı, tutuldu, engele takıldı, durduruldu). Varış
        varsayılmaz: gövdenin ortası hedef monitörde ve hedefe bir adım mesafesindeyse `vardi`, değilse `yarida`."""
        req, self._roam_req = self._roam_req, None
        self._report_screen(force=True)   # the prompt block built for her 'vardım' must name the current monitor
        try:
            cx = self.x() + self.width() / 2.0
            geom = req.get("geom")
            ekranda = True
            if geom:
                gx, _gy, gw, _gh = geom
                ekranda = gx <= cx < gx + gw
            vardi = ekranda and abs(cx - float(req["x"])) <= 2 * WALK_STEP_PX
        except (RuntimeError, AttributeError, TypeError, ValueError, KeyError):
            _swallowed()
            vardi = False
        self._report_walk(str(req.get("istek") or ""), "vardi" if vardi else "yarida",
                          neden="" if vardi else "yolda durdun, hedefe varmadın")

    def _roam_screens(self) -> list[dict]:
        """Monitörlerin çalışma alanları (Qt mantıksal koordinat; yalnız GUI iş parçacığında)."""
        from PySide6.QtGui import QGuiApplication

        primary = QGuiApplication.primaryScreen()
        out = []
        for i, scr in enumerate(QGuiApplication.screens()):
            g = scr.availableGeometry()
            ad = "ana monitör" if scr is primary else f"monitör {i + 1}"
            out.append({"ad": ad, "geom": (g.x(), g.y(), g.width(), g.height()), "bos": False})
        return out

    def _roam_windows(self) -> list:
        """Görünür pencereler (Win32 FİZİKSEL koordinat), Lucy'nin kendi pencereleri hariç."""
        from tools.window_state import is_own_title

        return [w for w in pet_windows.list_windows(exclude_hwnds=self._own_hwnds()) if not is_own_title(w.title)]

    def _roam_destination(self, niyet: str, ekran: str = "") -> dict | None:
        """Niyetin yeri (K4: geometri kabukta; GUI iş parçacığı): monitörlerin çalışma alanları, Lucy'nin penceresi ve
        görünür pencereler `body/destinations.resolve`'a TEK koordinat uzayında (Qt mantıksal) verilir — Win32 pencere
        dikdörtgenleri kenar oturmanın dönüşümüyle (`_ledge_logical`) çevrilir (DPI %125/%150). Monitör boşluğu pencere
        geometrisinden (`destinations.mark_empty`)."""
        from body import destinations

        try:
            monitors = self._roam_screens()
            windows = [self._ledge_logical(w) for w in self._roam_windows()]
            pet = {"x": self.x(), "w": self.width()}
        except (RuntimeError, OSError, AttributeError, TypeError, ValueError):
            _swallowed()
            return None
        monitors = destinations.mark_empty(monitors, windows)
        hedef = destinations.resolve(niyet, pet, monitors, windows, random, ekran=ekran)
        if hedef:   # varış denetimi için hedef monitörün geometrisi (`_report_roam_end`)
            geom = next((m["geom"] for m in monitors if str(m.get("ad") or "") == hedef.get("monitor")), None)
            hedef = dict(hedef, geom=geom)
        return hedef
