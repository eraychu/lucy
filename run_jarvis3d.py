from core.jarvis_log import setup_logging, get_logger, swallowed as _swallowed

setup_logging("run_jarvis3d")

import asyncio
import ctypes
import math
import queue
import random
import socket
import subprocess
import sys
import threading
import time

import uvicorn

from PySide6.QtCore import Qt, QUrl, QEvent, QTimer, QPoint
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView

from server import app
from jarvis_bridge import bind_event_loop
from core import pet_physics as pp
from core import pet_windows

# Kompakt, şeffaf, her zaman üstte Desktop Pet penceresi + pencere-yürüme.
# Lucy, frontend/ içindeki VRM renderer'i ile çizilir; duygu/durum/dudak
# sinyalleri WebSocket (/ws) üzerinden gelir. Bu betik ayrıca telefon sunucusunu
# (FastAPI, port 8765) ve Jarvis ses motorunu başlatır.

PORT = 8765
GENISLIK = 300
YUKSEKLIK = 450

WALK_STEP_PX = 7
WALK_TICK_MS = 16
DROP_GRAVITY = 2400.0
DROP_FRICTION = 3.0          # bırakma sonrası yatay sürtünme (1/s)

# --- Derinlik (ileri/geri yürüme) -----------------------------------------
# Pencere YÜKSEKLİĞİ büyür/küçülür; alt kenar görev çubuğunda sabit kalır.
# Kamera pencereye sığdırdığı için karakterin piksel boyu da orantılı değişir
# (avatar.js placeCamera: px = h/(1+pad)). Genişlik büyütmek boyutu etkilemez.
DEPTH_MIN = pp.DEPTH_MIN        # 0.86 → 387 px (uzak)
DEPTH_NEUTRAL = pp.DEPTH_NEUTRAL
DEPTH_MAX = pp.DEPTH_MAX        # 1.22 → 549 px (yakın)
DEPTH_RATE = pp.DEPTH_RATE      # 0.16 / s
DEPTH_MODE = "resize"           # "resize" | "headroom" (titreme olursa fallback)
RESIZE_MIN_INTERVAL = 0.033     # en fazla ~30 Hz yeniden boyutlandırma
MOTION_HZ = 60.0                # pencere hızını frontend'e gönderme sıklığı (60 FPS)
LEDGE_TOL = 70                  # bırakırken üst kenara dikey tolerans (px)
LEDGE_MIN_OVERLAP = 0.35        # yatay örtüşme oranı
DRAG_LOG_HZ = 5.0               # sürükleme hız/ivme log sıklığı

# Pencere üstünde oturma: yumuşak takip (sticky) + kopma eşikleri
LEDGE_POLL_SEC = 0.10
LEDGE_FOLLOW_SPEED = 1400.0
LEDGE_DEADZONE = 2
LEDGE_MAX_JUMP = 500
LEDGE_TOP_JUMP = 220
LEDGE_MIN_WIDTH = 90
# Otururken KALÇA hizası: pencere, ledge çizgisinin bu oranı kadar ALTINA kayar.
# Paketteki Sitting_idle klibinde kalça, ayaklardan ~0.52 m yukarıda (model 1.75 m,
# 450 px pencere ≈ 446 px gövde) → ~132 px ≈ %29. Böylece kalça ledge üstüne
# oturur, alt bacaklar pencereden aşağı sarkar (ayaklar değil).
LEDGE_SIT_DROP_RATIO = 0.29

# Oturma histerezisi: pencere 15-20 px oynadığında Lucy kalkıp geri oturmasın.
# Mevcut LEDGE_* sözleşme değerleri korunur; yalnızca yeni toleranslar eklenir.
LEDGE_LOST_TOLERANCE = 3        # ardışık başarısız poll (≈300 ms) sonra düş
LEDGE_TELEPORT_CONSECUTIVE = 2  # ardışık aşırı sıçrama sayısı
LEDGE_SETTLE_SEC = 0.5          # oturduktan sonra jump kontrolünü gevşet
LEDGE_HYSTERESIS_PX = 20        # pencere üstü oturma: mikro oynamalarda kalkma
LEDGE_RESIT_COOLDOWN_SEC = 0.5  # kalktıktan hemen sonra aynı pencereye tekrar oturma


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


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _virtual_bounds():
    """Tüm monitörleri kapsayan sanal ekran sınırları (negatif x/y destekli)."""
    try:
        u = ctypes.windll.user32
        x = int(u.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
        y = int(u.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
        w = int(u.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
        h = int(u.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
        if w > 0 and h > 0:
            return x, y, w, h
    except Exception:
        _swallowed()
    try:
        g = QGuiApplication.primaryScreen().virtualGeometry()
        return int(g.x()), int(g.y()), int(g.width()), int(g.height())
    except Exception:
        return 0, 0, 1920, 1080


def _walk_log(msg: str, level: str = "info") -> None:
    """Yürüme/derinlik günlüklerini system.log'a yaz (log kategorisi: locomotion)."""
    try:
        from core.system_log import system_log
        system_log(level, "locomotion", msg)
    except Exception:
        _swallowed()


def _hold_log(msg: str, level: str = "info") -> None:
    """Tutma/bırakma günlükleri (log kategorisi: hold)."""
    try:
        from core.system_log import system_log
        system_log(level, "hold", msg)
    except Exception:
        _swallowed()


def _ledge_log(msg: str, level: str = "info") -> None:
    """Pencere kenarı oturma algılama günlükleri."""
    try:
        from core.system_log import system_log
        system_log(level, "ledge", msg)
    except Exception:
        _swallowed()


def _touch_log(msg: str, level: str = "info") -> None:
    """Poke / headpat algılama günlükleri (Qt tıklama köprüsü)."""
    try:
        from core.system_log import system_log
        system_log(level, "touch", msg)
    except Exception:
        _swallowed()


class DesktopPetWindow(QMainWindow):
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
        self.view.load(QUrl(f"http://127.0.0.1:{PORT}/"))
        self._panel_w = 900
        self._panel_h = 650
        try:
            self.view.urlChanged.connect(self._on_url_changed)
        except Exception:
            _swallowed()

        self._pressed = False
        self._dragging = False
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

    # ---------- frontend köprüsü ----------
    def _js(self, code):
        try:
            self.view.page().runJavaScript(code)
        except Exception:
            _swallowed()

    def _set_locomotion(self, direction):
        self._walk_dir = direction
        self._js(f"window.__lucy && window.__lucy.setLocomotion && window.__lucy.setLocomotion('{direction}')")

    def _set_pose(self, pose, reason=""):
        """Poz uygula: önce PostureMachine'e sor (tek otorite), kabul edilirse çiz."""
        tag = reason or sys._getframe(1).f_code.co_name
        from core import posture
        d = posture.gate(pose, posture.source_from_tag(tag), tag)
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
        """Thread-safe komut kuyruğu (walk_to/walk_dir/grab/drop/stop)."""
        try:
            self._cmd_q.put(cmd)
            return True
        except Exception:
            return False

    # ---------- hareket motoru ----------
    def _handle_cmd(self, cmd):
        op = (cmd or {}).get("op")
        if getattr(self, "_sitting", None) is not None and op in ("walk_to", "walk_dir"):
            _ledge_log(f"pencere kenarında otururken {op} yoksayıldı")
            return True
        if op == "walk_to":
            x = int(cmd.get("x", self.x()))
            tx = x - self.width() // 2
            tx, ty = self._clamp_pos(tx, self._bottom_y())
            self._walk_target = (tx, ty)
            self._set_locomotion("left" if tx < self.x() else "right")
            _walk_log(f"walk_to x={x} target=({tx},{ty}) depth={self._depth:.2f}")
        elif op == "walk_dir":
            d = str(cmd.get("dir", "right")).lower()
            if d in ("left", "right"):
                tx = self.x() + (-WALK_STEP_PX * 20 if d == "left" else WALK_STEP_PX * 20)
                tx, ty = self._clamp_pos(tx, self._bottom_y())
                self._walk_target = (tx, ty)
                self._set_locomotion(d)
                _walk_log(f"walk_dir dir={d} target=({tx},{ty}) depth={self._depth:.2f}")
            elif d in ("forward", "back"):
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
        elif op == "stop":
            self._walk_target = None
            self._depth_target = self._depth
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
            if self._sitting is not None and d.new != "ledge_sitting":
                self._leave_ledge(f"{op} command", restore=True)
            self._walk_target = None
            self._depth_target = self._depth
            self._set_locomotion("stop")
            self._apply_pose_js(d.new, tag)
            self._record_pose_safe(d.new)
            _ledge_log(f"pose={d.new} ({source})")
        elif op == "grab":
            if getattr(self, "_sitting", None) is not None:
                self._leave_ledge("grab command")
            self._set_pose("grabbed", reason="cmd:grab")
            self._record_pose_safe("grabbed")
        elif op == "sit_on_window":
            ok, why = self._sit_on_window()
            try:
                from core.mind import actions
                if ok:
                    actions.confirm("sit_on_window")
                else:
                    actions.fail("sit_on_window", why)
            except Exception:
                _swallowed()
            _ledge_log(f"sit_on_window {'ok' if ok else 'başarısız'}: {why}")
        elif op == "drop":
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

    def _log_depth(self, now):
        if now - self._depth_log_t < 0.5:
            return
        self._depth_log_t = now
        # Geçiş yoksa (hedefe ulaşıldıysa) tekrar tekrar loglama.
        if abs(self._depth_target - self._depth) < 1e-4:
            return
        _walk_log(f"[depth] depth={self._depth:.3f} target={self._depth_target:.3f} "
                  f"h={self.height()} mode={DEPTH_MODE}")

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

    def _sit_on_window(self) -> tuple[bool, str]:
        """Sesli/LLM 'pencereye otur': uygun pencereyi seç, üstüne taşı, kenarına otur."""
        if getattr(self, "_sitting", None) is not None:
            return True, "zaten pencere kenarında"
        if self._dragging:
            return False, "şu an tutuluyor"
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
        # Pencerenin üstüne, yatayda pencere içinde kalacak şekilde taşı; oturmayı _sit_on_ledge yapar.
        nx = max(pick.left, min(pick.right - self.width(), self.x()))
        ny = int(pick.top) - self.height()
        self._walk_target = None
        self._set_locomotion("stop")
        self.move(*self._clamp_pos(nx, ny))
        if self._sit_on_ledge(original):
            return True, f"'{pick.title[:40]}' penceresine oturdu"
        return False, f"'{pick.title[:40]}' kenarına oturamadı (dar/ekran dışı)"

    def _sit_on_ledge(self, ledge) -> bool:
        """Pencere üst kenarına otur; görünür title bar + yumuşak takip başlat."""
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
            self._set_pose("ledge_sitting")
            self._record_pose_safe("ledge_sitting")
            self._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")
            try:
                from core import self_state
                self_state.record_ledge(ledge.title, ledge.top, ledge.hwnd)
                self_state.record_contact("ledge", "sit")
            except Exception:
                _swallowed()
            _ledge_log(f"sit hwnd={ledge.hwnd} title={ledge.title!r} top={ledge.top} "
                       f"pet=({nx},{ny}) drop={self._ledge_drop} tol={LEDGE_TOL}")
            self._report_screen()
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
            self._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")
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
            self._report_screen()
            if now - self._ledge_log_t > 1.0:
                self._ledge_log_t = now
                _ledge_log(f"follow hwnd={r.hwnd} top={r.top} pet=({nx},{ny}) "
                           f"v=({vx:.0f},{vy:.0f})")
        else:
            self._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")

        self._sitting.update({
            "top": int(r.top), "left": int(r.left),
            "right": int(r.right), "bottom": int(r.bottom),
            "title": str(r.title), "last_poll": now,
        })
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        return True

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
                self._bump()
                self._record_pose_safe("landing")
                # İniş darbesi: kumaş aşağı savrulur (vy pozitif → sözde kuvvet aşağı).
                self._js("window.__lucy && window.__lucy.setMotion && "
                         f"window.__lucy.setMotion(0,{min(1500.0, impact * 0.35):.0f})")
                QTimer.singleShot(160, lambda: self._js(
                    "window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)"))
                QTimer.singleShot(750, self._record_pose_if_settled)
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

    def _report_screen(self):
        now = time.time()
        if now - self._last_report < 0.4:
            return
        self._last_report = now
        try:
            from core import self_state
            self_state.record_screen(self.x(), self.y())
            self_state.record_window(self.width(), self.height())
            # Konum telemetrisi: daha önce hiç yazılmıyordu (JSON'da hep 0 kalıyordu).
            self_state.record_position(self.x(), self.y(), 0)
        except Exception:
            _swallowed()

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

    def _on_load_finished(self, ok):
        if not ok and self._load_tries < 20:
            self._load_tries += 1
            QTimer.singleShot(500, lambda: self.view.load(QUrl(f"http://127.0.0.1:{PORT}/")))
            return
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
                if want != "standing":
                    posture.gate(want, "rule", "açılışta kayıtlı kural")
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
            g = self._screen_avail() or self._geom()
            if g:
                self.move(max(g.left(), g.center().x() - self._panel_w // 2),
                          max(g.top(), g.center().y() - self._panel_h // 2))
        else:
            h = pp.window_height(self._depth, YUKSEKLIK, max_h=self._max_window_height())
            self.resize(GENISLIK, h)
            self._place_bottom_right()
            self._apply_depth(force=True)
        self._report_screen()

    # ---------- tut / sürükle / düş ----------
    def eventFilter(self, obj, event):
        if hasattr(obj, "window") and obj.window() is self:
            et = event.type()
            if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._pressed = True
                self._dragging = False
                self._press_t = time.time()
                self._press_global = event.globalPosition().toPoint()
                self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            elif et == QEvent.Type.MouseMove and self._pressed and (event.buttons() & Qt.MouseButton.LeftButton):
                pt = event.globalPosition().toPoint()
                now = time.time()
                if not self._dragging and self._press_global is not None:
                    if (pt - self._press_global).manhattanLength() > 6:
                        self._dragging = True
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
                        self._probe_grab_region(self._press_global)
                        _hold_log(f"grab at=({pt.x()},{pt.y()}) depth={self._depth:.2f} h={self.height()}")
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
                    self._start_drop()
                elif press_pt is not None and 0.0 < held_ms <= 0.30:
                    # Hızlı tek tıklama → poke (bölge raycast ile belirlenir).
                    self._probe_poke(press_pt)
        return super().eventFilter(obj, event)

    def _push_cursor(self):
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
            self._js("window.__setCursor && window.__setCursor("
                     f"{nx:.4f},{ny:.4f},{'true' if pressed else 'false'},{'true' if inside else 'false'});")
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
    from core import lifecycle as _lifecycle
    from PySide6.QtCore import QMetaObject
    # Tek kapanış yolu: pencere kapanınca / vedalaşınca / Ctrl+C → kayıtlı durdurucular (≤3 sn).
    _lifecycle.set_quit_callback(lambda: QMetaObject.invokeMethod(qt_app, "quit", Qt.QueuedConnection))
    qt_app.aboutToQuit.connect(lambda: _lifecycle.shutdown(timeout=3.0))
    import signal as _signal
    _signal.signal(_signal.SIGINT, lambda *_a: _lifecycle.request_quit("Ctrl+C"))
    win = DesktopPetWindow()
    win.show()
    print(f"[run_jarvis3d] Hazır — Lucy masaüstünde ({GENISLIK}x{YUKSEKLIK}). Çıkmak için Ctrl+C.")
    sys.exit(qt_app.exec())
