from core import data_isolation as _data_isolation

# Before anything writes: an automated run (dev API) must be on its isolated data root (stability #4).
if __name__ == "__main__":
    _data_isolation.refuse_unisolated_start()

from core.jarvis_log import setup_logging, get_logger, swallowed as _swallowed  # noqa: E402

setup_logging("run_jarvis3d")

import asyncio
import ctypes
import queue
import socket
import subprocess
import sys
import threading
import time

import uvicorn

from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView

from server import app, uvicorn_peer_settings
from jarvis_bridge import bind_event_loop

# Sabitler + ortak yardımcılar body/pet_config.py'de; pencere davranışları body/ mixin'lerinde (Phase C).
from body.pet_config import (  # noqa: E402,F401 — geriye uyumluluk: rj.DEPTH_*, rj._virtual_bounds …
    DEPTH_MAX, DEPTH_MIN, DEPTH_MODE, DEPTH_NEUTRAL, DEPTH_RATE, DRAG_LOG_HZ,
    DROP_FRICTION, DROP_GRAVITY, GENISLIK, LEDGE_DEADZONE, LEDGE_FOLLOW_SPEED, LEDGE_HYSTERESIS_PX,
    LEDGE_LOST_TOLERANCE, LEDGE_MAX_JUMP, LEDGE_MIN_OVERLAP, LEDGE_MIN_WIDTH, LEDGE_POLL_SEC, LEDGE_RESIT_COOLDOWN_SEC,
    LEDGE_SETTLE_SEC, LEDGE_SIT_DROP_RATIO, LEDGE_TELEPORT_CONSECUTIVE, LEDGE_TOL, LEDGE_TOP_JUMP, MOTION_HZ,
    PORT, RESIZE_MIN_INTERVAL, WALK_STEP_PX, WALK_TICK_MS, YUKSEKLIK, _POINT,
    _hold_log, _ledge_log, _touch_log, _virtual_bounds, _walk_log,
)
from body.geometry import GeometryMixin  # noqa: E402
from body.bridge import BridgeMixin  # noqa: E402
from body.touch import TouchMixin  # noqa: E402
from body.locomotion import LocomotionMixin  # noqa: E402
from body.ledge import LedgeMixin  # noqa: E402
from tools import launch_guard as _launch_guard  # noqa: E402 — exit codes shared with the launcher loop (jarvisModel.bat)


def _port_busy(port=PORT):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _wait_port_free(seconds: float = 20.0) -> bool:
    """A previous run (crashed / just restarted by the launcher) may hold the port for a moment: wait before giving up."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not _port_busy():
            return True
        time.sleep(1.0)
    return not _port_busy()


def _lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except Exception:
        _swallowed()
        return ""


def _tailscale_ip():
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=4)
        return (out.stdout or "").strip().splitlines()[0] if out.returncode == 0 and out.stdout.strip() else ""
    except Exception:
        _swallowed()
        return ""


def log_phone_urls():
    log = get_logger("run_jarvis3d")
    from core import api_auth, config as _cfg
    if not _cfg.get("server.lan"):
        log.info("Telefon/LAN erişimi kapalı (server.lan=false)")
        return
    lan, ts = _lan_ip(), _tailscale_ip()
    # 6l: the link carries the API token — the one key between Eray's phone and Lucy's own tools. It is NEVER logged (a
    # log is readable by her tools): the log names the address only; the real link is shown in a window for Eray
    # (`tools/phone_link.py`, `Telefon Linki.bat`).
    if lan:
        log.info(f"Telefon (aynı Wi-Fi/LAN): {api_auth.phone_url_masked(lan, PORT)}  (gerçek bağlantı: Telefon Linki.bat)")
    if ts:
        log.info(f"Telefon (Tailscale): {api_auth.phone_url_masked(ts, PORT)}  (gerçek bağlantı: Telefon Linki.bat)")


def start_fastapi():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    bind_event_loop(loop)
    from core import config as _cfg
    # Telefon kapalıysa ağa hiç açılma; açıksa her /api ucu token ister (server._lan_guard).
    host = "0.0.0.0" if _cfg.get("server.lan") else "127.0.0.1"
    # 6m (F4): never trust `X-Forwarded-For` / `X-Forwarded-Proto` (uvicorn's default trusts them from 127.0.0.1): a local
    # process could otherwise fake a remote peer address and pass for Eray's phone. There is no proxy in front of Lucy.
    config = uvicorn.Config(app, host=host, port=PORT, log_level="warning", **uvicorn_peer_settings())
    server = uvicorn.Server(config)

    def _run_beat():   # the run record's "still alive" stamp (engineering; throttled inside; off the loop's thread)
        try:
            from core import self_knowledge
            self_knowledge.heartbeat()
        except Exception:  # noqa: BLE001 - a stamp never matters to the loop
            _swallowed()

    async def _beat():   # slice 6h: proof the event loop that serves both pages still turns (a blocked loop stops this)
        from core import liveness
        while True:
            liveness.beat("server")
            loop.run_in_executor(None, _run_beat)   # not awaited: a slow disk must not stop the proof above
            await asyncio.sleep(5.0)

    loop.create_task(_beat())
    loop.run_until_complete(server.serve())


_EXIT_CODE = [0]   # set before a quit that the launcher must treat as a crash (brain gave up)


def start_jarvis():
    """Beyin süpervizörü: çökerse geri çekilerek yeniden başlatır (saatte en fazla 5);
    vedalaşmayla ("görüşürüz") dönerse uygulamayı kapatır. Durum: /api/debug/health → lifecycle."""
    from core import lifecycle

    def _run():
        import main
        main.main()

    outcome = lifecycle.supervise(_run)
    if outcome in ("returned", "exit"):
        lifecycle.request_quit(f"beyin: {outcome}")
    elif outcome == "gave_up":
        # The brain thread crashed over and over. A window without a brain is silent for days, so end the whole process
        # with a crash code: the launcher (`tools/launch_guard.py`) leaves a trace, backs off and starts her again.
        print("[run_jarvis3d] Beyin art arda çöktü; süreç yeniden başlatılmak üzere kapanıyor. Ayrıntı: logs/system.log")
        _EXIT_CODE[0] = _launch_guard.EXIT_BRAIN_GAVE_UP
        lifecycle.request_quit("beyin: gave_up (başlatıcı yeniden açacak)")


HOUSEKEEPING_SEC = 1800   # engineering: how often the log rotation and the day record run
HUNG_EXIT_GRACE_SEC = 20.0   # engineering: the polite quit gets this long before the process is ended outright
_HUNG_HANDLED = [False]


def _housekeeping_once():
    """The slow, record-only jobs (never a model call): bound the logs nothing else bounds (`core/log_rotate`) and keep
    today's record file `logs/gun_ozeti/<date>.md` (and any unfinished earlier day) current."""
    try:
        from core import log_rotate
        res = log_rotate.housekeeping()
        if res["rotated"] or res["pruned"]:
            get_logger("run_jarvis3d").info(f"log bakımı: {res}")
    except Exception:  # noqa: BLE001 - housekeeping must never die
        _swallowed()
    try:
        from tools import day_digest
        day_digest.write_pending()
    except Exception:  # noqa: BLE001 - housekeeping must never die
        _swallowed()


def _end_hung(rep: dict) -> None:
    """A loop is frozen but the process is alive (`core/liveness`): leave the trace FIRST, then end the process with the
    crash code so the launcher (`tools/launch_guard.py`) starts her again. The polite quit goes through Qt; a frozen window
    thread never runs it, so after a short grace the process is ended outright (the state hooks run first, bounded)."""
    from core import lifecycle, liveness
    why = liveness.reason(rep)
    log = get_logger("run_jarvis3d")
    trace = liveness.write_trace(rep)   # first-minute S3 / R2c: the trace file and the quit marker go to disk BEFORE any logging
    try:
        from core.data_paths import real_data
        if real_data():
            _launch_guard.write_quit_marker(why)
    except Exception:  # noqa: BLE001 - a marker never blocks the quit
        _swallowed()
    log.critical(f"[liveness] {why}")
    try:
        from core.system_log import system_log
        system_log("error", "liveness", why)
    except Exception:  # noqa: BLE001
        _swallowed()
    if trace is not None:
        log.critical(f"[liveness] iz: {trace}")
    _HUNG_HANDLED[0] = True
    _EXIT_CODE[0] = _launch_guard.EXIT_HUNG

    def _hard():
        try:
            lifecycle.shutdown(timeout=3.0)
        except Exception:  # noqa: BLE001
            _swallowed()
        try:
            from core import console_out as _co
            _co.drain(0.5)   # the last console lines (liveness critical) reach the window
        except Exception:  # noqa: BLE001
            _swallowed()
        import os as _os
        _os._exit(_launch_guard.EXIT_HUNG)

    t = threading.Timer(HUNG_EXIT_GRACE_SEC, _hard)
    t.daemon = True
    t.start()
    lifecycle.request_quit(why)


def _housekeeping_loop():
    """Week-long unattended run. Every `liveness.CHECK_SEC`: is a loop that must keep turning frozen (`core/liveness`)?
    Every `HOUSEKEEPING_SEC`: the record-only jobs, on their own thread so a slow disk never blinds the watchdog."""
    from core import lifecycle, liveness
    time.sleep(90)   # let the start finish first
    last_slow, slow_th, seen_resumes = 0.0, None, 0
    while True:
        try:
            rep = liveness.step()
            res = liveness.status()["resumes"]
            if res != seen_resumes:
                seen_resumes = res
                get_logger("run_jarvis3d").warning("[liveness] sistem uykudan/kilitten döndü (süreç bir süre donmuştu): "
                                                   "bekçi sayaçlarını sıfırladı, ses çıkışı yeniden açılıyor")
                liveness.run_resume_hooks()   # audio output (voice/speaker) is opened afresh; the mic has its own deaf check
            if rep is not None and not _HUNG_HANDLED[0] and not lifecycle.stopping():
                _end_hung(rep)
        except Exception:  # noqa: BLE001 - the watchdog must never die
            _swallowed()
        now = time.monotonic()
        if now - last_slow >= HOUSEKEEPING_SEC and (slow_th is None or not slow_th.is_alive()):
            last_slow = now
            slow_th = threading.Thread(target=_housekeeping_once, name="housekeeping-jobs", daemon=True)
            slow_th.start()
        time.sleep(liveness.CHECK_SEC)


def _single_instance() -> bool:
    """Adlandırılmış Windows mutex'i: iki Lucy aynı anda açılamaz (port yoklaması yarışa açık)."""
    try:
        kernel32 = ctypes.WinDLL("kernel32")   # private: restype stays off the shared windll (GetLastError read below)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, r"Local\LucyJarvisDesktop")
        globals()["_INSTANCE_MUTEX"] = handle  # süreç boyunca açık kalsın
        return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        _swallowed()
        return True



class DesktopPetWindow(GeometryMixin, BridgeMixin, TouchMixin, LocomotionMixin, LedgeMixin, QMainWindow):
    """Kompakt, şeffaf, her zaman üstte; pencere-seviyesinde yürür, tutulur, düşer."""

    def _unity_tick(self):
        try:
            from body import unity_link
            unity_link.tick(int(self.winId()), self.isVisible() and not self.isMinimized(),
                            getattr(self, "_shell_pose", None), getattr(self, "_walk_dir", None))
        except (ImportError, OSError, ValueError, RuntimeError):
            _swallowed()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(GENISLIK, YUKSEKLIK)
        if not self._restore_rest():   # where Eray last left her, if that spot is still on a monitor
            self._place_bottom_right(self._leftmost_avail())

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        self.view.setStyleSheet("background: transparent;")
        self.setCentralWidget(self.view)
        self._load_tries = 0
        self.view.loadFinished.connect(self._on_load_finished)
        # A (re)loaded page starts with an empty cursor state; _push_cursor sends only on change,
        # so forget the last sent sample and the next tick re-sends it.
        self.view.loadFinished.connect(lambda _ok: setattr(self, "_cursor_sent", None))
        self._install_session()   # 6m: the page gets the per-process secret + API key from this process, in memory only
        self.view.load(QUrl(f"http://127.0.0.1:{PORT}/"))
        self._panel_w = 900
        self._panel_h = 650
        try:
            self.view.urlChanged.connect(self._on_url_changed)
        except Exception:
            _swallowed()

        self._pressed = False
        self._dragging = False
        from perception import touch_gate
        touch_gate.shell_attached()   # dokunma kanıtı artık kabuktan (ADR-033)
        self._press_global = None
        self._drag_offset = None

        self._cmd_q = queue.Queue()
        self._walk_target = None
        self._dropping = False
        self._drop_vy = 0.0
        self._walk_dir = None
        self._last_report = 0.0

        # Derinlik (yaklaşma/uzaklaşma) + sürükleme momentumu durumu
        self._depth = DEPTH_NEUTRAL
        self._depth_target = DEPTH_NEUTRAL
        self._last_resize_t = 0.0
        self._last_tick = time.time()
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._last_motion_t = 0.0
        self._drop_vx = 0.0
        self._hold_region = "?"
        self._depth_log_t = 0.0
        self._last_drag_t = 0.0
        self._last_drag_pt = None
        # Pencere kenarına oturma + sürükleme telemetrisi
        self._sitting = None          # {hwnd, title, top, left, right, bottom}
        self._ledge_drop = 0          # otururken pencere kaydırma miktarı (px) — TEK kaynak
        self._ledge_last_leave_at = 0.0
        self._ledge_last_hwnd = 0
        self._pose = "standing"
        self._ledge_last_poll = 0.0
        self._ledge_log_t = 0.0
        self._ledge_dpr = 1.0
        self._ledge_lost_count = 0
        self._ledge_teleport_count = 0
        self._ledge_settle_until = 0.0
        self._press_t = 0.0
        self._last_drag_log_t = 0.0
        self._drag_ax = 0.0
        self._drag_ay = 0.0
        self._prev_motion_v = (0.0, 0.0)
        self._last_drag_dir = 0
        # Ekran görüntüsü maskelemesi için kendi pencerelerimizi hemen kaydet.
        try:
            self._own_hwnds()
        except Exception:
            _swallowed()

        try:
            from body import perf_telemetry
            perf_telemetry.install(self)   # opt-in (JARVIS_BODY_TELEMETRY=1); before the timers bind the methods
        except Exception:
            _swallowed()
        self._move_timer = QTimer(self)
        self._move_timer.timeout.connect(self._pump_moves)
        self._move_timer.start(WALK_TICK_MS)
        # Gezinme zamanlayıcıyla değil, inisiyatif motorunun kararıyla olur (core.mind.initiative).
        try:
            from core.mind import initiative
            initiative.register(roam=self._initiative_roam)
        except Exception:
            _swallowed()
        self._cursor_timer = QTimer(self)
        self._cursor_timer.timeout.connect(self._push_cursor)
        self._cursor_timer.start(33)
        # her Unity body (when running) stands on this window's rect; it draws her while she stands still here
        self._unity_timer = QTimer(self)
        self._unity_timer.timeout.connect(self._unity_tick)
        self._unity_timer.start(33)
        try:
            from body import unity_link
            unity_link.launch()   # Eray 12-15 "geç": her Unity body is her body when it can play the moment
        except (ImportError, OSError, ValueError):
            _swallowed()

        QApplication.instance().installEventFilter(self)

        try:   # click-through: input passes through wherever she is not drawn (body/hit_mask; kill switch ui.click_through)
            from body import hit_mask
            hit_mask.install(self)
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, OSError):
            _swallowed()
        try:   # the drawing process dies / hangs / loses WebGL: notice, reload, re-push, tell her (body/renderer_guard)
            from body import renderer_guard
            renderer_guard.install(self)
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, OSError):
            _swallowed()

        try:
            import jarvis_bridge
            jarvis_bridge.set_window_controller(self.enqueue)
        except Exception:
            _swallowed()
        try:
            from core import posture
            posture.register_applier(self.enqueue)
        except Exception:
            _swallowed()
        try:   # the surface beside her + subtitles: two small windows placed next to hers (core/stage; body/stage_window)
            from body.stage_window import StageController
            self._stage = StageController(self)
        except Exception:  # noqa: BLE001 - the stage is optional; her body must start without it
            _swallowed()

        # Hareket emniyet kemeri için son konum/zaman
        self._last_pos = (self.x(), self.y())
        self._last_move_t = time.time()

        # Algılanan monitörleri + sanal sınırı logla (çoklu monitör doğrulaması)
        try:
            from core.system_log import system_log
            for i, scr in enumerate(QGuiApplication.screens()):
                g = scr.geometry()
                a = scr.availableGeometry()
                system_log("info", "screen",
                           f"monitor{i}: geom=({g.x()},{g.y()},{g.width()},{g.height()}) "
                           f"work=({a.x()},{a.y()},{a.width()},{a.height()})")
            vx, vy, vw, vh = _virtual_bounds()
            system_log("info", "screen", f"virtual=({vx},{vy},{vw},{vh})")
        except Exception:
            _swallowed()
        try:   # the launcher's console also opens on the left monitor (Eray 2026-11-29)
            from body.console_place import move_console_left
            move_console_left()
            for ms in (2000, 6000):   # the console's title/placement may settle after our window is up
                QTimer.singleShot(ms, move_console_left)
        except Exception:  # noqa: BLE001 - the watchdog loop must never die
            _swallowed()


if __name__ == "__main__":
    if not _single_instance():
        print("[HATA] Lucy zaten açık.")
        sys.exit(_launch_guard.EXIT_ALREADY_RUNNING)
    try:   # first-minute S2: closing her console ends her through her own path (hooks run, reason recorded); no-op without a console
        from core import console_guard as _console_guard
        _console_guard.install()
    except Exception:  # noqa: BLE001 - a guard that cannot install leaves her as she was
        _swallowed()
    if _port_busy() and not _wait_port_free():
        get_logger("run_jarvis3d").critical(f"Port {PORT} dolu: Jarvis zaten açık.")
        print(f"\n[HATA] Port {PORT} dolu. Eski pencereyi kapatıp tekrar aç.")
        sys.exit(1)
    _launch_guard.note_start()   # started right after a crash? (quiet start: no paid model call just for starting)
    _launch_guard.write_run_marker()   # the launcher computes this run's uptime (and tells a crash loop apart) from it
    try:   # first-minute S1: her run record opens now, so a run that dies before her voice exists is still a known run
        from core import self_knowledge as _self_knowledge
        _self_knowledge.open_run()
    except Exception:  # noqa: BLE001 - a record never stops a start
        _swallowed()
    threading.Thread(target=start_fastapi, daemon=True).start()
    threading.Thread(target=log_phone_urls, daemon=True).start()
    threading.Thread(target=start_jarvis, daemon=True).start()
    threading.Thread(target=_housekeeping_loop, name="housekeeping", daemon=True).start()
    from core import net_state as _net_state
    _net_state.start()   # reachability as a fact (no model call): she knows when she is offline
    try:
        from core.kanal import telegram as _telegram
        _telegram.start()   # Telegram channel: dormant (no thread, no network) unless TELEGRAM_BOT_TOKEN exists
    except Exception:  # noqa: BLE001 - an optional channel never stops her from starting
        _swallowed()

    qt_app = QApplication(sys.argv)
    from core import liveness as _liveness
    _liveness.beat("qt")
    _liveness.watch_thread("life", "tek-zihin")   # her inner loop is event-driven: judged by its thread's stack, not by stamps
    _QT_BEAT = QTimer()   # slice 6h: a frozen window thread stops this (module-level name keeps the timer alive)
    _QT_BEAT.timeout.connect(lambda: _liveness.beat("qt"))
    _QT_BEAT.start(3000)
    try:   # dev monitor list: geometry cached on this (Qt) thread, read by the server thread
        from server import install_monitor_cache
        install_monitor_cache(qt_app)
    except (ImportError, RuntimeError, AttributeError) as exc:
        get_logger("run_jarvis3d").warning(f"monitor cache not installed: {exc!r}")
    from core import lifecycle as _lifecycle
    from PySide6.QtCore import QMetaObject
    # Tek kapanış yolu: pencere kapanınca / vedalaşınca / Ctrl+C → kayıtlı durdurucular (≤3 sn).
    _lifecycle.set_quit_callback(lambda: QMetaObject.invokeMethod(qt_app, "quit", Qt.QueuedConnection))
    qt_app.aboutToQuit.connect(lambda: _lifecycle.shutdown(timeout=3.0))
    from core import state_backup as _sb   # local state snapshot at start (background) and clean stop
    _sb.snapshot_async("start"); _lifecycle.register("state_backup", lambda: _sb.snapshot("stop"))
    try:   # the run's clean end is recorded from the first second on (before: only once her voice had opened)
        from core import self_knowledge as _sk
        _lifecycle.register("self_knowledge", _sk.end)
    except Exception:  # noqa: BLE001
        _swallowed()
    import signal as _signal
    _signal.signal(_signal.SIGINT, lambda *_a: _lifecycle.on_interrupt())   # tek basış kopyalamadır, kapatmaz
    win = DesktopPetWindow()
    win.show()
    try:   # start-up stage "pencere": the window exists (measurement; `[açılış] pencere +X.Xs` in the log)
        _sk.phase("pencere")
    except Exception:  # noqa: BLE001
        _swallowed()
    print(f"[run_jarvis3d] Hazır — Lucy masaüstünde ({GENISLIK}x{YUKSEKLIK}). Çıkmak için iki kez Ctrl+C.")
    _rc = qt_app.exec()
    sys.exit(_EXIT_CODE[0] or _rc)
