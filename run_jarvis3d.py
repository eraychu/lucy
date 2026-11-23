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

from server import app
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


def _port_busy(port=PORT):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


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
    if lan:
        log.info(f"Telefon (aynı Wi-Fi/LAN): {api_auth.phone_url(lan, PORT)}")
    if ts:
        log.info(f"Telefon (Tailscale): {api_auth.phone_url(ts, PORT)}")


def start_fastapi():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    bind_event_loop(loop)
    from core import config as _cfg
    # Telefon kapalıysa ağa hiç açılma; açıksa her /api ucu token ister (server._lan_guard).
    host = "0.0.0.0" if _cfg.get("server.lan") else "127.0.0.1"
    config = uvicorn.Config(app, host=host, port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    loop.run_until_complete(server.serve())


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
        print("[run_jarvis3d] Beyin art arda çöktü; yeniden başlatma durdu. Ayrıntı: logs/system.log")


def _single_instance() -> bool:
    """Adlandırılmış Windows mutex'i: iki Lucy aynı anda açılamaz (port yoklaması yarışa açık)."""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, r"Local\LucyJarvisDesktop")
        globals()["_INSTANCE_MUTEX"] = handle  # süreç boyunca açık kalsın
        return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        _swallowed()
        return True



class DesktopPetWindow(GeometryMixin, BridgeMixin, TouchMixin, LocomotionMixin, LedgeMixin, QMainWindow):
    """Kompakt, şeffaf, her zaman üstte; pencere-seviyesinde yürür, tutulur, düşer."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(GENISLIK, YUKSEKLIK)
        self._place_bottom_right()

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

        QApplication.instance().installEventFilter(self)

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


if __name__ == "__main__":
    if not _single_instance():
        print("[HATA] Lucy zaten açık.")
        sys.exit(1)
    if _port_busy():
        get_logger("run_jarvis3d").critical(f"Port {PORT} dolu: Jarvis zaten açık.")
        print(f"\n[HATA] Port {PORT} dolu. Eski pencereyi kapatıp tekrar aç.")
        sys.exit(1)
    threading.Thread(target=start_fastapi, daemon=True).start()
    threading.Thread(target=log_phone_urls, daemon=True).start()
    threading.Thread(target=start_jarvis, daemon=True).start()

    qt_app = QApplication(sys.argv)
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
    import signal as _signal
    _signal.signal(_signal.SIGINT, lambda *_a: _lifecycle.on_interrupt())   # tek basış kopyalamadır, kapatmaz
    win = DesktopPetWindow()
    win.show()
    print(f"[run_jarvis3d] Hazır — Lucy masaüstünde ({GENISLIK}x{YUKSEKLIK}). Çıkmak için iki kez Ctrl+C.")
    sys.exit(qt_app.exec())
