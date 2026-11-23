"""Pencere kenarına/üstüne oturma, takip, kalkma, düşme (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import time
from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication
from body.pet_config import (  # noqa: F401
    LEDGE_DEADZONE, LEDGE_FOLLOW_SPEED, LEDGE_HYSTERESIS_PX, LEDGE_LOST_TOLERANCE, LEDGE_MAX_JUMP, LEDGE_MIN_OVERLAP, LEDGE_POLL_SEC, LEDGE_SETTLE_SEC, LEDGE_SIT_DROP_RATIO, LEDGE_TOL, LEDGE_TOP_JUMP, _ledge_log, _virtual_bounds,
)
from body import pet_windows
from core.jarvis_log import swallowed as _swallowed

SEAT_ROUTE_MIN_DX = 8          # px: closer than this to the window's span the seat needs no walk
SEAT_ROUTE_TTL_SEC = 90.0      # engineering: a long route keeps its pending action this long (per id)


def _zero_motion_once(pet) -> None:
    """Send setMotion(0,0) once per still spell (`_motion_zeroed`); any motion send re-arms it."""
    if getattr(pet, "_motion_zeroed", False):
        return
    pet._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")
    pet._motion_zeroed = True


class LedgeMixin:
    """DesktopPetWindow karışımı: pencere kenarına/üstüne oturma, takip, kalkma, düşme."""

    def _ledge_logical(self, r):
        """Win32 physical rect -> Qt logical rect (uniform DPI assumption)."""
        try:
            scr = QGuiApplication.screenAt(QPoint((int(r.left) + int(r.right)) // 2,
                                                  (int(r.top) + int(r.bottom)) // 2))
            dpr = float(scr.devicePixelRatio() or 1.0) if scr is not None else 1.0
        except Exception:
            dpr = 1.0
        if dpr <= 1.01:
            return r
        if abs(dpr - self._ledge_dpr) > 0.01:
            self._ledge_dpr = dpr
            _ledge_log(f"dpi scale={dpr:.2f} (physical->logical)", level="warning")
        return pet_windows.WindowRect(
            r.hwnd, r.title,
            round(int(r.left) / dpr), round(int(r.top) / dpr),
            round(int(r.right) / dpr), round(int(r.bottom) / dpr),
            active=getattr(r, "active", False),
        )

    def _screen_bounds_logical(self):
        vx, vy, vw, vh = _virtual_bounds()
        try:
            scr = QGuiApplication.screenAt(QPoint(vx + vw // 2, vy + vh // 2))
            dpr = float(scr.devicePixelRatio() or 1.0) if scr is not None else 1.0
        except Exception:
            dpr = 1.0
        if dpr <= 1.01:
            return (vx, vy, vw, vh)
        return (round(vx / dpr), round(vy / dpr), round(vw / dpr), round(vh / dpr))

    def _ledge_seat_drop_px(self) -> int:
        """Otururken pencereyi kaç px aşağı kaydıracağız (kalça = ledge hizası)."""
        try:
            return int(round(max(0, self.height()) * LEDGE_SIT_DROP_RATIO))
        except Exception:
            return 0

    def _restore_ledge_drop(self) -> None:
        """Oturmadan çıkarken pencereyi eski (ayaklar ledge üstünde) konuma al."""
        drop = int(getattr(self, "_ledge_drop", 0) or 0)
        self._ledge_drop = 0
        if drop <= 0:
            return
        try:
            nx, ny = self._clamp_pos(self.x(), self.y() - drop)
            self.move(nx, ny)
            _ledge_log(f"restore drop={drop} -> ({nx},{ny})")
        except Exception:
            _swallowed()

    def _sit_on_window(self, source=None) -> tuple[bool, str]:
        """Sesli/LLM 'pencereye otur': uygun pencereyi seç, üstüne taşı, kenarına otur.

        `source`: the command's source; the seat is recorded under it (E1: a seat Eray ordered stays his).
        """
        from core import posture
        src = posture.source_from_tag(f"cmd:{source}" if source else "_sit_on_ledge")
        if getattr(self, "_sitting", None) is not None:
            if source:
                posture.gate("ledge_sitting", src, "pencereye otur (zaten kenarda)")  # E1: the seat becomes his
            return True, "zaten pencere kenarında"
        if self._dragging:
            return False, "şu an tutuluyor"
        pre = posture.get_machine().decide("ledge_sitting", src)
        if not pre.accepted:
            return False, f"duruş izin vermedi: {pre.reason}"   # refuse before moving her up there
        try:
            rects = pet_windows.list_windows(self._own_hwnds())
        except Exception as exc:
            return False, f"pencereler okunamadı: {type(exc).__name__}"
        if not rects:
            return False, "ekranda oturulacak pencere yok"
        # Pencere dikdörtgenleri fiziksel piksel; Lucy'nin konumu mantıksal → karşılaştırmayı mantıksal yap.
        logical = [(r, self._ledge_logical(r)) for r in rects]
        sb = self._screen_bounds_logical()
        top = int(sb[1]) if sb else 0
        pick = pet_windows.choose_seat_window(
            [lr for _r, lr in logical], self.x() + self.width() // 2, self.width(), self.height(),
            screen_top=top, exclude_hwnds=set())
        if pick is None:
            return False, "üstünde yer olan uygun pencere yok"
        original = next(r for r, lr in logical if lr is pick)
        nx = max(pick.left, min(pick.right - self.width(), self.x()))
        if abs(nx - self.x()) > SEAT_ROUTE_MIN_DX:
            # C5 S1: she walks to the window's foot first (X1 route, crossings included); the seat is judged on
            # arrival by `_route_then`. The pending action stays open (per-id TTL) until then.
            tx, _ty = self._clamp_pos(nx, self._bottom_y())
            self._seat_req = {"hwnd": int(original.hwnd), "source": source}
            try:
                from core.mind import actions
                actions.extend("sit_on_window", SEAT_ROUTE_TTL_SEC)
            except Exception:
                _swallowed()
            from body import locomotion
            locomotion.start_route(self, tx, {"source": source or "self", "then": f"sit_ledge:{int(original.hwnd)}"})
            if getattr(self, "_route", None) is None:
                self._seat_req = None
                return False, "pencerenin dibine yol kurulamadı"
            return None, f"'{pick.title[:40]}' penceresine yürüyor"
        return self._seat_on(original, pick, source)

    def _seat_on(self, original, pick, source=None) -> tuple[bool, str]:
        """Up onto the window (placement; the jump's look is for the animation stage) and sit on its edge."""
        nx = max(pick.left, min(pick.right - self.width(), self.x()))
        ny = int(pick.top) - self.height()
        self._walk_target = None
        self._set_locomotion("stop")
        self.move(*self._clamp_pos(nx, ny))
        if self._sit_on_ledge(original, source=source):
            return True, f"'{pick.title[:40]}' penceresine oturdu"
        return False, f"'{pick.title[:40]}' kenarına oturamadı (dar/ekran dışı)"

    def _route_then(self, then, r=None) -> None:
        """X1 route hook: she arrived at the window's foot -> judge the seat now (no assumed success)."""
        if not str(then).startswith("sit_ledge:"):
            return
        req, self._seat_req = getattr(self, "_seat_req", None), None
        ok, why = self._seat_arrive(req)
        try:
            from core.mind import actions
            if ok:
                actions.confirm("sit_on_window")
            else:
                actions.fail("sit_on_window", why)
        except Exception:
            _swallowed()
        _ledge_log(f"sit_on_window (route) {'ok' if ok else 'başarısız'}: {why}")

    def _route_then_fail(self, then, reason: str) -> None:
        """X1 route hook: the route ended half-way (grab, blocked, stop, screens changed)."""
        if not str(then).startswith("sit_ledge:"):
            return
        self._seat_req = None
        try:
            from core.mind import actions
            actions.fail("sit_on_window", f"yolda kesildi: {reason}")
        except Exception:
            _swallowed()

    def _seat_arrive(self, req) -> tuple[bool, str]:
        from core import posture
        if not req:
            return False, "oturma isteği kayboldu"
        source = req.get("source")
        if self._dragging:
            return False, "şu an tutuluyor"
        src = posture.source_from_tag(f"cmd:{source}" if source else "_sit_on_ledge")
        if not posture.get_machine().decide("ledge_sitting", src).accepted:
            return False, "duruş izin vermedi"
        try:
            rects = pet_windows.list_windows(self._own_hwnds())
        except Exception as exc:
            return False, f"pencereler okunamadı: {type(exc).__name__}"
        original = next((r for r in rects if int(r.hwnd) == int(req["hwnd"])), None)
        if original is None:
            return False, "pencere kayboldu"
        pick = self._ledge_logical(original)
        return self._seat_on(original, pick, source)

    def _sit_on_ledge(self, ledge, source=None) -> bool:
        """Pencere üst kenarına otur; görünür title bar + yumuşak takip başlat.

        `source=None` = shell physics (drag-drop/fall onto a ledge) -> posture source `physical`.
        """
        try:
            ledge = self._ledge_logical(ledge)
            drop = int(self._ledge_seat_drop_px())
            fit = pet_windows.follow_ledge(
                ledge, self.x(), self.width(), self.height(),
                min_overlap=LEDGE_MIN_OVERLAP, screen_bounds=self._screen_bounds_logical(),
                seat_drop=drop,
            )
            if not fit.get("ok"):
                _ledge_log(f"reject reason={fit.get('reason')} top={ledge.top} "
                           f"pet=({self.x()},{self.y()}) h={self.height()}", level="warning")
                return False
            nx, ny = int(fit["x"]), int(fit["y"])
            self._ledge_drop = int(fit.get("drop") or 0)
            self._dropping = False
            self._drop_vy = 0.0
            self._drop_vx = 0.0
            self._hold_vx = 0.0
            self._hold_vy = 0.0
            self._depth_target = self._depth
            self._walk_target = None
            self.move(nx, ny)
            now = time.time()
            self._sitting = {
                "hwnd": int(ledge.hwnd), "title": str(ledge.title),
                "top": int(ledge.top), "left": int(ledge.left),
                "right": int(ledge.right), "bottom": int(ledge.bottom),
                "last_poll": now,
            }
            self._ledge_last_poll = now
            self._ledge_lost_count = 0
            self._ledge_teleport_count = 0
            self._ledge_settle_until = now + LEDGE_SETTLE_SEC
            if source:
                seat = self._set_pose("ledge_sitting", source=source)
            else:
                seat = self._set_pose("ledge_sitting")   # test stubs take no `source`
            if seat is False:
                # Makine reddettiyse kabuk "oturuyorum" sanmasın, dosyaya da yazılmasın (tek otorite).
                self._sitting = None
                _ledge_log(f"reject reason=posture_gate title={ledge.title!r}", level="warning")
                return False
            self._record_pose_safe("ledge_sitting")
            from perception import touch_gate
            touch_gate.note_settle()
            self._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")
            self._motion_zeroed = True   # sit ticks resend nothing until a follow step moves her
            try:
                from core import self_state
                self_state.record_ledge(ledge.title, ledge.top, ledge.hwnd)
                self_state.record_contact("ledge", "sit")
            except Exception:
                _swallowed()
            _ledge_log(f"sit hwnd={ledge.hwnd} title={ledge.title!r} top={ledge.top} "
                       f"pet=({nx},{ny}) drop={self._ledge_drop} tol={LEDGE_TOL}")
            try:
                # Oturma da bir beden olayı: kısa iç ses tepkisi (grab/drop ile aynı yol).
                from server import emit_interaction_threadsafe
                emit_interaction_threadsafe("sit", "ledge", 0.5, "pet")  # kendi içinde hata yutar
            except ImportError:  # sunucusuz testler
                _swallowed()
            self._report_screen(force=True)
            return True
        except Exception as exc:
            _ledge_log(f"sit failed: {type(exc).__name__}: {exc}", level="error")
            return False

    def _fall_from_ledge(self, reason: str):
        hwnd = (self._sitting or {}).get("hwnd")
        title = (self._sitting or {}).get("title", "")
        self._leave_ledge(reason)
        _ledge_log(f"fall reason={reason} hwnd={hwnd} title={title!r}", level="warning")
        self._set_pose("falling")
        self._record_pose_safe("falling")
        self._start_drop(allow_ledge=False)

    def _leave_ledge(self, reason: str, restore: bool = False):
        if getattr(self, "_sitting", None) is None:
            if restore:
                self._restore_ledge_drop()
            return
        self._ledge_last_leave_at = time.time()
        self._ledge_last_hwnd = int((self._sitting or {}).get("hwnd") or 0)
        self._sitting = None
        self._ledge_lost_count = 0
        self._ledge_teleport_count = 0
        self._ledge_settle_until = 0.0
        self._motion_zeroed = False
        try:
            from core import self_state
            self_state.clear_ledge()
        except Exception:
            _swallowed()
        _ledge_log(f"leave reason={reason}")
        if restore:
            self._restore_ledge_drop()
        else:
            # Düşme/sürükleme: konum korunur, ama eski drop hatırlanmaz —
            # sonraki "stand" komutu pencereyi yanlışlıkla yukarı çekmesin.
            self._ledge_drop = 0

    def _zero_motion_once(self) -> None:
        """Still while sitting: send setMotion(0,0) once, not on every poll (idle JS bridge traffic)."""
        _zero_motion_once(self)

    def _tick_sitting(self, now: float) -> bool:
        """Otururken pencereyi yumuşakça takip et; gerçekten kaybolursa düş."""
        if self._sitting is None:
            return False
        if now - self._ledge_last_poll < LEDGE_POLL_SEC:
            return True
        dt = max(0.01, min(0.25, now - self._ledge_last_poll))
        self._ledge_last_poll = now

        r = pet_windows.get_window_rect(self._sitting.get("hwnd", 0))
        if r is None:
            self._fall_from_ledge("closed/minimized")
            return True
        r = self._ledge_logical(r)
        old = self._sitting
        top_jump = abs(int(r.top) - int(old.get("top", r.top)))
        jump = top_jump + abs(int(r.left) - int(old.get("left", r.left)))
        size_jump = (abs(int(r.right) - int(old.get("right", r.right)))
                     + abs(int(r.bottom) - int(old.get("bottom", r.bottom))))
        # 20 px histerezis: pencere üstü mikro oynamalarda Lucy kalkıp yeniden
        # oturmaz; takip hedefi de titremez. Genişlik/yükseklik değişimi büyükse
        # (daralma/taşma) kontrolü atlamayız.
        if jump <= LEDGE_HYSTERESIS_PX and size_jump <= LEDGE_HYSTERESIS_PX:
            old["last_poll"] = now
            _zero_motion_once(self)
            return True
        settling = now < float(getattr(self, "_ledge_settle_until", 0.0) or 0.0)
        if not settling and (jump > LEDGE_MAX_JUMP or top_jump > LEDGE_TOP_JUMP):
            # Gerçek pencere teleportu: hemen düş (mevcut sözleşme korunur).
            self._fall_from_ledge(f"window_teleport jump={jump}")
            return True

        fit = pet_windows.follow_ledge(
            r, self.x(), self.width(), self.height(),
            min_overlap=LEDGE_MIN_OVERLAP, screen_bounds=self._screen_bounds_logical(),
            # Başlangıçta uygulanan (ekran altı kırpılmış) drop'u kullan; yeniden
            # hesaplama hedefi kaydırıp oturma titremesi üretmesin.
            seat_drop=int(self._ledge_drop),
        )
        if not fit.get("ok"):
            reason = str(fit.get("reason") or "?")
            # Daralma/ekran dışı gibi kesin kayıplar hemen düşer; low_overlap
            # gibi sınır durumları 3 poll tolere edilir (kalkıp geri oturma yok).
            if reason in ("too_narrow", "off_screen", "no_ledge"):
                self._fall_from_ledge(f"lost:{reason}")
                return True
            self._ledge_lost_count = int(getattr(self, "_ledge_lost_count", 0) or 0) + 1
            if self._ledge_lost_count >= LEDGE_LOST_TOLERANCE:
                self._fall_from_ledge(f"lost:{reason} (tolerance={self._ledge_lost_count})")
                return True
            _ledge_log(
                f"follow tolerated reason={reason} "
                f"lost={self._ledge_lost_count}/{LEDGE_LOST_TOLERANCE}",
                level="warning",
            )
            old["last_poll"] = now
            return True
        self._ledge_lost_count = 0

        fx, fy = int(fit["x"]), int(fit["y"])
        cx, cy = self.x(), self.y()
        step = LEDGE_FOLLOW_SPEED * dt
        nx = cx if abs(fx - cx) <= LEDGE_DEADZONE else cx + max(-step, min(step, fx - cx))
        ny = cy if abs(fy - cy) <= LEDGE_DEADZONE else cy + max(-step, min(step, fy - cy))
        nx, ny = self._clamp_pos(nx, ny)
        if nx != cx or ny != cy:
            self.move(nx, ny)
            vx = (nx - cx) / dt
            vy = -(ny - cy) / dt
            self._js("window.__lucy && window.__lucy.setMotion && "
                     f"window.__lucy.setMotion({vx:.0f},{vy:.0f})")
            self._motion_zeroed = False
            self._report_screen()
            if now - self._ledge_log_t > 1.0:
                self._ledge_log_t = now
                _ledge_log(f"follow hwnd={r.hwnd} top={r.top} pet=({nx},{ny}) "
                           f"v=({vx:.0f},{vy:.0f})")
        else:
            _zero_motion_once(self)

        self._sitting.update({
            "top": int(r.top), "left": int(r.left),
            "right": int(r.right), "bottom": int(r.bottom),
            "title": str(r.title), "last_poll": now,
        })
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        return True
