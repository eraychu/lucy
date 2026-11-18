"""Masaüstü penceresi sabitleri + ortak yardımcılar (run_jarvis3d.py'den birebir taşındı)."""
import ctypes
from PySide6.QtGui import QGuiApplication
from body import pet_physics as pp
from core.jarvis_log import swallowed as _swallowed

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
LEDGE_DROP_BELOW_RATIO = 0.45   # bırakırken ayak, üst kenarın pencere boyunun bu oranı kadar ALTINDA olabilir (~kalça)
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
LEDGE_SIT_BASE_RATIO = 0.29
# Sarkan ayak tuvalin altına taşıp bilekten kesiliyordu (canlı test 2026-11-18): frontend oturunca modeli
# tuvalde LEDGE_FOOT_LIFT (avatar.js, model boyunun %8'i) kadar kaldırır; pencere de aynı oranda fazladan
# aşağı kayar → kalça yine kenarda, ayak için altta pay kalır. İki sabit birlikte değişir.
LEDGE_FOOT_LIFT = 0.08
LEDGE_SIT_DROP_RATIO = LEDGE_SIT_BASE_RATIO + LEDGE_FOOT_LIFT

# Oturma histerezisi: pencere 15-20 px oynadığında Lucy kalkıp geri oturmasın.
# Mevcut LEDGE_* sözleşme değerleri korunur; yalnızca yeni toleranslar eklenir.
LEDGE_LOST_TOLERANCE = 3        # ardışık başarısız poll (≈300 ms) sonra düş
LEDGE_TELEPORT_CONSECUTIVE = 2  # ardışık aşırı sıçrama sayısı
LEDGE_SETTLE_SEC = 0.5          # oturduktan sonra jump kontrolünü gevşet
LEDGE_HYSTERESIS_PX = 20        # pencere üstü oturma: mikro oynamalarda kalkma
LEDGE_RESIT_COOLDOWN_SEC = 0.5  # kalktıktan hemen sonra aynı pencereye tekrar oturma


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

