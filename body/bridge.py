"""Frontend köprüsü: JS çağrıları, komut kuyruğu, poz kaydı, sayfa yükleme (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import sys
import time
from PySide6.QtCore import QTimer
from PySide6.QtCore import QUrl
from body.pet_config import (  # noqa: F401
    DEPTH_MAX, DEPTH_MIN, GENISLIK, MOTION_HZ, PORT, WALK_STEP_PX, YUKSEKLIK, _ledge_log, _walk_log,
)
from body import pet_physics as pp
from core.jarvis_log import swallowed as _swallowed


def _may_walk(pet, cmd) -> bool:
    """Yerde otururken/yatarken yürüme komutu: önce PostureMachine'e kalkmayı sor (tek otorite).

    Eskiden yalnız pencere kenarı (`_sitting`) kontrol ediliyordu → duruş "sitting" iken yürüyebiliyordu.
    """
    from core import posture
    if posture.current() not in posture.SEATED:
        return True
    src = str((cmd or {}).get("source") or "user")
    d = posture.gate("standing", src if src in posture.PRIORITY else "user", "yürümek için kalk")
    if not d.accepted:
        _walk_log(f"{(cmd or {}).get('op')} reddedildi: {d.reason}", level="warning")
        return False
    pet._apply_pose_js(d.new, "walk")
    return True


class BridgeMixin:
    """DesktopPetWindow karışımı: frontend köprüsü: js çağrıları, komut kuyruğu, poz kaydı, sayfa yükleme."""

    # ---------- frontend köprüsü ----------
    def _js(self, code):
        try:
            self.view.page().runJavaScript(code)
        except Exception:
            _swallowed()

    def _install_session(self):
        """6m (F1/F2/F3): hand the page the two things only THIS process holds — the per-process "typed in Lucy's own
        window" secret (`core/local_session`) and the API key — by running a script inside the page it loaded (never in a
        URL, a file, the environment or a log). Done twice on purpose: a `QWebEngineScript` at document creation (so the
        page's modules and its WebSocket already see it) and `runJavaScript` after every load (covers a script that did not
        take). The script does nothing outside this server's own origin."""
        try:
            from PySide6.QtWebEngineCore import QWebEngineScript
            from core import local_session

            src = local_session.page_script(PORT)
            sc = QWebEngineScript()
            sc.setName("lucy-session")
            sc.setSourceCode(src)
            sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            sc.setRunsOnSubFrames(False)
            self.view.page().scripts().insert(sc)
        except Exception:  # noqa: BLE001 — the runJavaScript push below still hands the page its key
            _swallowed()
        self.view.loadFinished.connect(lambda _ok: self._push_session())

    def _push_session(self):
        try:
            from core import local_session

            self._js(local_session.page_script(PORT))
        except Exception:  # noqa: BLE001 — a page without the key says so itself (typed text cannot go)
            _swallowed()

    def _set_locomotion(self, direction):
        self._walk_dir = direction
        self._js(f"window.__lucy && window.__lucy.setLocomotion && window.__lucy.setLocomotion('{direction}')")

    def _set_pose(self, pose, reason="", source=None):
        """Poz uygula: önce PostureMachine'e sor (tek otorite), kabul edilirse çiz.

        `source`: the command's own source (e.g. Eray's 'pencereye otur' = user) wins over the tag, so the
        machine records who put her into the seat; without it the tag decides (shell physics = physical).
        """
        tag = reason or sys._getframe(1).f_code.co_name
        from core import posture
        src = posture.source_from_tag(f"cmd:{source}" if source else tag)
        d = posture.gate(pose, src, tag)
        if not d.accepted:
            return False
        self._apply_pose_js(d.new, tag)
        return True

    def _apply_pose_js(self, pose, tag):
        """Karar verilmiş duruşu frontend'e çizdir (karar vermez)."""
        self._shell_pose = str(pose)
        self._js(f"window.__lucy && window.__lucy.setPose && window.__lucy.setPose('{pose}', 'shell:{tag}')")

    def _bump(self):
        self._js("window.__lucy && window.__lucy.bump && window.__lucy.bump()")

    def enqueue(self, cmd):
        """Thread-safe komut kuyruğu (walk_to/walk_dir/roam/grab/drop/stop)."""
        try:
            self._cmd_q.put(cmd)
            return True
        except Exception:
            return False

    # ---------- hareket motoru ----------
    def _fade_window(self, show: bool, ms: int = 260):
        """Handover between the desktop window and a page: a short opacity fade instead of a pop (GUI thread)."""
        from PySide6.QtCore import QPropertyAnimation
        anim = getattr(self, "_fade_anim", None)
        if anim is not None:
            anim.stop()
        try:
            if show:
                self.setWindowOpacity(0.0)
                self.show()
            anim = QPropertyAnimation(self, b"windowOpacity", self)
            anim.setDuration(int(ms))
            anim.setStartValue(float(self.windowOpacity()))
            anim.setEndValue(1.0 if show else 0.0)
            if not show:
                anim.finished.connect(lambda: self.hide() if getattr(self, "_gorunmez", False) else None)
            self._fade_anim = anim
            anim.start()
        except (RuntimeError, TypeError, AttributeError):
            _swallowed()   # no animation: the plain switch (never left invisible)
            self.setWindowOpacity(1.0)
            if show:
                self.show()
            else:
                self.hide()

    def _handle_cmd(self, cmd):
        op = (cmd or {}).get("op")
        if op == "gorunum":
            # One visible body (core/body_views): a web page shows her -> the desktop window hides where it is and
            # its page stops rendering; the page goes -> it comes back at the same place.
            gizli = bool(cmd.get("gizli"))
            self._gorunmez = gizli
            if gizli:
                self._handle_cmd({"op": "stop"})   # a walk under way brakes to a stop (no hidden wandering)
            self._fade_window(not gizli)
            _walk_log(f"masaüstü penceresi {'gizlendi' if gizli else 'geri açıldı'}")
            return True
        if getattr(self, "_gorunmez", False) and op in ("walk_to", "walk_dir", "roam", "izle_yer", "sit_on_window"):
            _walk_log(f"{op} yoksayıldı: beden şu an web sayfasında, masaüstünde görünmüyor")
            return True
        if getattr(self, "_sitting", None) is not None and op in ("walk_to", "walk_dir"):
            _ledge_log(f"pencere kenarında otururken {op} yoksayıldı")
            return True
        if op in ("walk_to", "walk_dir") and not _may_walk(self, cmd):
            return True
        if op == "walk_to":
            x = int(cmd.get("x", self.x()))
            tx = x - self.width() // 2
            tx, ty = self._clamp_pos(tx, self._bottom_y())
            from body import locomotion
            # A route (C5 X1): legs on each monitor floor, a crossing maneuver at each floor change. Eray's request
            # (user source / an `istek` walk) walks a slightly quicker cadence (W1).
            locomotion.start_route(self, tx, cmd)
            _walk_log(f"walk_to x={x} target=({tx},{ty}) depth={self._depth:.2f}")
        elif op == "walk_dir":
            # Only forward/back (depth). The fixed 140 px left/right step was removed (C5 W1): side walks go to a
            # place (`walk_to` / `roam`).
            d = str(cmd.get("dir", "")).lower()
            if d in ("forward", "back"):
                from body import locomotion
                locomotion.abort_route(self, "yaklaşman ya da uzaklaşman istendi", drop=locomotion.airborne(self))
                # İLERİ/GERİ: konum hedefi yok; DERİNLİK değişir → pencere büyür/küçülür.
                self._walk_target = None
                self._depth_target = DEPTH_MAX if d == "forward" else DEPTH_MIN
                if abs(self._depth_target - self._depth) < 0.005:
                    self._set_locomotion("stop")
                    _walk_log(f"walk_dir dir={d} zaten hedefte (depth={self._depth:.2f})")
                else:
                    self._set_locomotion(d)
                    _walk_log(f"walk_dir dir={d} depth {self._depth:.2f} -> {self._depth_target:.2f}")
            else:
                # ESKİ HATA: bilinmeyen yön sessizce 'sağa' yürütüyordu.
                _walk_log(f"walk_dir BİLİNMEYEN dir={d!r} (yoksayıldı)", level="warning")
        elif op == "roam":
            # CT1 B9: kendiliğinden gezinme niyeti — yer GUI iş parçacığında çözülür (body/locomotion._roam_to).
            self._roam_to(cmd)
        elif op == "izle_yer":
            # C5 V1: a K8 seat next to the watched picture (body/watch_seat; the backend gives intent + inner state).
            from body import watch_seat
            watch_seat.handle(self, cmd)
        elif op == "stop":
            self._depth_target = self._depth
            from body import locomotion
            locomotion.stop_route(self)       # no further legs; in the air she lands first (X1)
            if locomotion.airborne(self):
                _walk_log("stop: in the air, the route ends on landing")
            elif locomotion.brake_walk(self):   # mid-walk: she slows to a stop point, no freeze (W1)
                _walk_log(f"stop: braking to x={self._walk_target[0]} depth={self._depth:.2f}")
            else:
                self._walk_target = None
                locomotion.end_route(self)
                self._set_locomotion("stop")
                _walk_log(f"stop depth={self._depth:.2f}")
        elif op in ("pose", "stand"):
            if op == "stand":
                pose, source = "standing", "user"
            else:
                pose = str(cmd.get("pose") or "standing").lower()
                source = str(cmd.get("source") or "auto").lower()
            tag = f"cmd:{source}"
            from core import posture
            d = posture.gate(pose, posture.source_from_tag(tag), str(cmd.get("reason") or tag))
            if not d.accepted:
                _ledge_log(f"pose={pose} reddedildi ({source}): {d.reason}")
                return True
            from body import locomotion
            if locomotion.abort_route(self, "duruşun değişti", drop=locomotion.airborne(self)) and self._dropping:
                return True    # it was asked in the air: she falls and lands first (physics wins)
            if self._sitting is not None and d.new != "ledge_sitting":
                self._leave_ledge(f"{op} command", restore=True)
            self._walk_target = None
            self._depth_target = self._depth
            self._set_locomotion("stop")
            self._apply_pose_js(d.new, tag)
            self._record_pose_safe(d.new)
            _ledge_log(f"pose={d.new} ({source})")
        elif op == "grab":
            from body import locomotion
            locomotion.abort_route(self, "yolda tutuldun")
            if getattr(self, "_sitting", None) is not None:
                self._leave_ledge("grab command")
            self._set_pose("grabbed", reason="cmd:grab")
            self._record_pose_safe("grabbed")
        elif op == "sit_on_window":
            ok, why = self._sit_on_window(source=cmd.get("source"))
            try:
                from core.mind import actions
                if ok is None:
                    pass            # a route is under way: `_route_then` confirms/fails on arrival (C5 S1)
                elif ok:
                    actions.confirm("sit_on_window")
                else:
                    actions.fail("sit_on_window", why)
            except Exception:
                _swallowed()
            _ledge_log(f"sit_on_window {'yolda' if ok is None else 'ok' if ok else 'başarısız'}: {why}")
        elif op == "drop":
            from body import locomotion
            locomotion.abort_route(self, "bırakıldın")
            if getattr(self, "_sitting", None) is not None:
                # Otururken bırakma: önce kalk, sonra normal düşme (tekrar oturma yok).
                self._leave_ledge("drop command", restore=True)
                self._start_drop(allow_ledge=False)
            else:
                self._start_drop()
        return True

    def _send_motion(self, force=False):
        """Pencere hızını (px/s, +y YUKARI) frontend'e gönder — 30 Hz throttle."""
        now = time.time()
        if not force and (now - self._last_motion_t) < (1.0 / MOTION_HZ):
            return
        dtm = now - self._last_motion_t if self._last_motion_t > 0 else (1.0 / MOTION_HZ)
        dtm = max(1.0 / 240.0, min(0.25, dtm))
        self._drag_ax = pp.clamp_velocity((self._hold_vx - self._prev_motion_v[0]) / dtm, 20000.0)
        self._drag_ay = pp.clamp_velocity((self._hold_vy - self._prev_motion_v[1]) / dtm, 20000.0)
        self._prev_motion_v = (self._hold_vx, self._hold_vy)
        self._last_motion_t = now
        self._js("window.__lucy && window.__lucy.setMotion && "
                 f"window.__lucy.setMotion({self._hold_vx:.0f},{self._hold_vy:.0f},"
                 f"{self._drag_ax:.0f},{self._drag_ay:.0f})")

    def _record_pose_if_settled(self):
        """İnişten sonra kaydı makinenin GERÇEK duruşuyla yaz (tekrar tutulduysa 'standing' yazma)."""
        try:
            from core import posture
            self._record_pose_safe(posture.current())
        except Exception:
            _swallowed()

    def _record_pose_safe(self, pose):
        self._pose = str(pose or "standing")
        try:
            from core import self_state
            self_state.record_pose(pose)
        except Exception:
            _swallowed()

    def _screen_place(self):
        """Monitor description (computed only when the screen set/side changes). GUI thread."""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication

        screens = list(QGuiApplication.screens())
        scr = QGuiApplication.screenAt(QPoint(self.x() + self.width() // 2, self.y() + self.height() // 2))
        primary = QGuiApplication.primaryScreen()
        key = (tuple((s.geometry().x(), s.geometry().width()) for s in screens),
               scr.geometry().x() if scr is not None else None)
        if key == getattr(self, "_place_key", None):
            return None
        self._place_key = key
        if scr is None or len(screens) < 2:
            name = "tek monitör" if len(screens) < 2 else ""
        else:
            order = sorted(screens, key=lambda s: s.geometry().x())
            i = order.index(scr)
            side = ("sol" if i == 0 else "sağ" if i == len(order) - 1 else "orta") + " monitör"
            name = side + (" (ana)" if scr is primary else "")
        return {"screen": name, "monitors": len(screens)}

    def _report_screen(self, force=False):
        """Throttled (0.4 s) telemetry; a throttled call schedules one trailing report so the stop/land/sit
        position is never left stale. Arrival, a blocked stop, landing and a ledge seat pass force=True: the place
        line built right after them (initiative.note_walk, 'vardım') must name where she is now."""
        now = time.time()
        if not force and now - self._last_report < 0.4:
            if not getattr(self, "_report_pending", False):
                self._report_pending = True
                QTimer.singleShot(450, self._report_trailing)
            return
        self._last_report = now
        self._report_pending = False   # this write is fresh: a scheduled trailing report has nothing to add
        try:
            from core import self_state
            place = self._screen_place()
            # Position telemetry was never written before (JSON stayed 0).
            self_state.record_body(self.x(), self.y(), self.width(), self.height(), place)
        except Exception:
            _swallowed()

    def _report_trailing(self):
        if not getattr(self, "_report_pending", False):
            return   # a write already happened after it was scheduled
        self._report_screen(force=True)

    def _on_load_finished(self, ok):
        if not ok and self._load_tries < 20:
            self._load_tries += 1
            QTimer.singleShot(500, lambda: self.view.load(QUrl(f"http://127.0.0.1:{PORT}/")))
            return
        from body import locomotion
        locomotion.abort_route(self, "sayfa yenilendi", drop=True)   # the JS body restarted mid-route (X1)
        self._report_screen()
        # Duruşun sahibi PostureMachine; sayfa yenilense de RAM'deki duruş geri çizilir.
        pose = "standing"
        try:
            from core import posture, state_manager
            st = state_manager.get()
            posture.set_locked(bool(st.get("pose_locked")))
            if not getattr(self, "_posture_restored", False):
                self._posture_restored = True
                want = str(st.get("pose") or "standing")
                if want in ("sulking", "sleeping"):   # never carried across a restart: no way out of them by rule
                    want = "standing"
                if want != "standing":
                    # Only Eray's locked pose is his rule; an unlocked saved pose is her own (she can leave it).
                    posture.gate(want, "rule" if st.get("pose_locked") else "self", "açılışta kayıtlı poz")
            pose = posture.current()
        except Exception:
            _swallowed()
        self._record_pose_safe(pose)
        if pose != "standing":
            self._apply_pose_js(pose, "reload")
        self._apply_depth(force=True)

    def _on_url_changed(self, url):
        """Panel (/desktop) modunda pencereyi genişlet; pet (/) modunda kompaktlaştır."""
        try:
            is_panel = "/desktop" in (url.path() or "")
        except Exception:
            is_panel = False
        if is_panel:
            self.resize(self._panel_w, self._panel_h)
            g = self._leftmost_avail() or self._screen_avail() or self._geom()
            if g:
                self.move(max(g.left(), g.center().x() - self._panel_w // 2),
                          max(g.top(), g.center().y() - self._panel_h // 2))
        else:
            h = pp.window_height(self._depth, YUKSEKLIK, max_h=self._max_window_height())
            self.resize(GENISLIK, h)
            if not self._restore_rest():   # the page (re)loads: back to where she stood, else the corner
                self._place_bottom_right()
            self._apply_depth(force=True)
        self._report_screen()
