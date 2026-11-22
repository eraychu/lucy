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
        if getattr(self, "_roam_req", None) and not self._walk_target:
            self._report_roam_end()   # istekli yürüyüş bitti (vardı / yolda durdu): sonuç gövdenin yerinden

        now = time.time()
        dt = min(0.1, max(1e-4, now - self._last_tick))
        self._last_tick = now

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

    def _initiative_roam(self, hedef: dict | None = None) -> bool:
        """İnisiyatif motoru 'gezin' dedi: uygunsa yürü (thread-safe kuyruk). Kuyruğa girdiyse True.

        `hedef` yoksa (doğrudan çağrı) rastgele `walk_dir`. İnisiyatif yolunda (CT1 B9) backend niyeti söyler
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
            # Yön çeşitliliği: ileri/geri pencereyi büyütüp küçültür.
            d = random.choices(["left", "right", "forward", "back"], weights=[34, 34, 16, 16], k=1)[0]
            return bool(self.enqueue({"op": "walk_dir", "dir": d}))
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
        self._handle_cmd({"op": "walk_to", "x": int(hedef["x"]), "source": str(cmd.get("source") or "auto")})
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
