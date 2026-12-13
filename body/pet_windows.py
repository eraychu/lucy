"""Masaüstü pencere dikdörtgenleri ve "pencere kenarına oturma" seçimi.

Lucy pet penceresi bırakıldığında, alt kenarı açık bir pencerenin ÜST kenarına
yakınsa orayı zemin kabul eder. Bu modül Qt'den bağımsız saf fonksiyonlar
içerir; böylece `tests/pet_windows_test.py` ile Win32 açmadan test edilebilir.

Windows tarafında `EnumWindows` kullanılır; görünmez, simge durumuna küçültülmüş,
DWM tarafından gizlenmiş (cloaked) ve araç pencereleri elenir. Diğer platformlarda
boş liste döner (pet normal şekilde görev çubuğuna iner).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
import os
import sys
import threading
from dataclasses import dataclass

_IS_WIN = sys.platform == "win32"

if _IS_WIN:  # pragma: no cover - platforma bağlı
    import ctypes
    from ctypes import wintypes

    # A PRIVATE user32: argtypes set below must not leak to the process-wide `windll.user32` (other modules passing
    # their own RECT / callback types to the same functions would raise ArgumentError). Ratchet: windll_shared_mutation_test.
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _dwm = ctypes.windll.dwmapi
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]

_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_DWMWA_CLOAKED = 14
_DWMWA_EXTENDED_FRAME_BOUNDS = 9

_IGNORED_TITLES = {
    "program manager", "windows input experience", "microsoft text input application",
}
_IGNORED_CLASSES = {
    "progman", "workerw", "shell_traywnd", "shell_secondarytraywnd",
    "windows.ui.core.corewindow", "applicationmanager_desktopshellwindow",
    "xamlexplorerhostislandwindow", "multitaskingviewframe",
}

# Lucy/Jarvis kendi pencereleri: ledge adayı olmasın ve ekran görüntüsünde
# "sahne" sanılmasın diye global kayıt. run_jarvis3d doldurur.
_OWN_HWNDS: set[int] = set()
_OWN_LOCK = threading.Lock()


WDA_EXCLUDEFROMCAPTURE = 0x11
_AFFINITY_DONE: set[int] = set()


def exclude_from_capture(hwnd: int) -> bool:
    """Pencere ekran görüntülerinde hiç görünmesin (Lucy kendini 'görmesin'). Başarılıysa True.
    Desteklenmeyen sistemde False döner; o zaman eski siyah maske (tools/video) devrede kalır."""
    if not _IS_WIN or not hwnd:
        return False
    # Yalnız geliştirme/uçtan uca test: Claude'un video kaydı Lucy'nin bedenini görebilsin. Lucy'nin kendi görüşü bu
    # durumda eski siyah maskeyle (tools/video) korunur; normal kullanımda değişken yoktur.
    if os.getenv("JARVIS_ALLOW_SELF_CAPTURE") == "1":
        return False
    try:
        ok = bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(hwnd), WDA_EXCLUDEFROMCAPTURE))
        if ok:
            _AFFINITY_DONE.add(int(hwnd))
        return ok
    except Exception:
        return False


def set_own_hwnds(hwnds) -> None:
    try:
        ids = {int(h) for h in (hwnds or set()) if h}
    except Exception:
        ids = set()
    with _OWN_LOCK:
        _OWN_HWNDS.clear()
        _OWN_HWNDS.update(ids)
    if not capture_hidden():
        # Eray ekran görüntüsü alabilsin / yayında göstersin diye açık; Omni'nin siyah maskesi devrede kalır. A window that
        # was hidden while she switched to "visible" comes back still excluded: it follows her choice now.
        if _RUNTIME_HIDE[0] is False and _IS_WIN:
            for h in ids & _AFFINITY_DONE:
                try:
                    ctypes.windll.user32.SetWindowDisplayAffinity(int(h), WDA_NONE)
                except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
                    continue
                _AFFINITY_DONE.discard(int(h))
        return
    for h in ids - _AFFINITY_DONE:
        exclude_from_capture(h)


WDA_NONE = 0x0
# This run's own choice (None = the setting decides). She switches it with the `capture_visibility` tool when Eray wants to
# show her on a stream / in a recording (live 2026-12-08: he shared his screen on Discord and she was simply not there).
_RUNTIME_HIDE: list = [None]


def capture_hidden() -> bool:
    """Is her body kept out of screenshots, recordings and streams right now? (Her own looks paint her windows black
    either way: `tools/vision._mask_own_windows_on_shot`, `tools/video._mask_own_windows`.)"""
    if _RUNTIME_HIDE[0] is not None:
        return bool(_RUNTIME_HIDE[0])
    return os.getenv("JARVIS_ALLOW_SELF_CAPTURE") != "1" and _hide_self_from_capture()


def _affinity(hwnd: int) -> int | None:
    """The window's display affinity as Windows reports it (None = unreadable)."""
    try:
        val = ctypes.c_ulong(0)
        if ctypes.windll.user32.GetWindowDisplayAffinity(int(hwnd), ctypes.byref(val)):
            return int(val.value)
    except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
        return None
    return None


def set_capture_hidden(hidden: bool) -> tuple[int, int]:
    """Put every own window in or out of screen captures NOW, for this run. Returns (windows that verifiably are in
    the wanted state, windows known). Reversible, nothing written; a window opened later follows the same choice."""
    want = WDA_EXCLUDEFROMCAPTURE if hidden else WDA_NONE
    _RUNTIME_HIDE[0] = bool(hidden)
    ids = get_own_hwnds()
    ok = 0
    if not _IS_WIN:
        return 0, len(ids)
    for h in ids:
        try:
            ctypes.windll.user32.SetWindowDisplayAffinity(int(h), want)
        except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
            continue
        if _affinity(h) == want:   # evidence, not the command's return value
            ok += 1
            (_AFFINITY_DONE.add if hidden else _AFFINITY_DONE.discard)(int(h))
    return ok, len(ids)


def capture_fact_line() -> str:
    """What is true about her body and screen captures (a fact for her; `core/self_knowledge.facts`)."""
    if not _IS_WIN or not get_own_hwnds():
        return ""
    if capture_hidden():
        return ("Bedenin Eray'ın ekranında görünür ama ekran görüntülerinde, kayıtlarda ve yayınlarda (Discord ekran "
                "paylaşımı gibi) görünmez: pencerelerin yakalamaların dışında tutuluyor. `capture_visibility` ile bunu "
                "açıp kapatabilirsin. Kendi ekran bakışlarında bedeninin olduğu yer siyah bir dikdörtgendir; bu, "
                "çizilmediğin anlamına gelmez.")
    return ("Bedenin şu an ekran görüntülerinde, kayıtlarda ve yayınlarda da görünüyor (`capture_visibility` ile "
            "kapatılır). Kendi ekran bakışlarında bedeninin olduğu yer yine siyah bir dikdörtgendir.")


def _hide_self_from_capture() -> bool:
    """`omni.hide_self_from_capture` (varsayılan açık). Kapalıysa Lucy ekran görüntülerinde görünür."""
    try:
        from core import config
        return bool(config.get("omni.hide_self_from_capture"))
    except (ImportError, KeyError):
        return True


def get_own_hwnds() -> set[int]:
    with _OWN_LOCK:
        return set(_OWN_HWNDS)


@dataclass(frozen=True)
class WindowRect:
    hwnd: int
    title: str
    left: int
    top: int
    right: int
    bottom: int
    active: bool = False

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)


def _class_name(hwnd) -> str:  # pragma: no cover - platforma bağlı
    try:
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, buf, 256)
        return (buf.value or "").strip()
    except Exception:
        return ""


def _title(hwnd) -> str:  # pragma: no cover - platforma bağlı
    try:
        n = _user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        return (buf.value or "").strip()
    except Exception:
        return ""


def _is_cloaked(hwnd) -> bool:  # pragma: no cover - platforma bağlı
    try:
        val = wintypes.DWORD(0)
        _dwm.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
        return val.value != 0
    except Exception:
        return False


def _rect_of(hwnd) -> tuple[int, int, int, int] | None:  # pragma: no cover
    try:
        r = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        return None

def _visible_rect_of(hwnd) -> tuple[int, int, int, int] | None:  # pragma: no cover
    # Visible window rect via DWM extended frame bounds (fallback GetWindowRect).
    if not _IS_WIN:
        return None
    try:
        r = wintypes.RECT()
        hr = _dwm.DwmGetWindowAttribute(
            hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
        )
        if int(hr) == 0 and (int(r.right) - int(r.left)) >= 1 and (int(r.bottom) - int(r.top)) >= 1:
            return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        _swallowed()
    return _rect_of(hwnd)


def _foreground_hwnd() -> int:  # pragma: no cover
    try:
        return int(_user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def list_windows(exclude_hwnds: set[int] | None = None) -> list[WindowRect]:
    """Görünür, başlıklı, gerçek üst düzey pencereler (dikdörtgenleriyle)."""
    if not _IS_WIN:
        return []
    exclude = {int(h) for h in (exclude_hwnds or set())}
    fg = _foreground_hwnd()
    out: list[WindowRect] = []

    def _cb(hwnd, _lparam):  # pragma: no cover - platforma bağlı
        try:
            h = int(hwnd or 0)
            if not h or h in exclude:
                return True
            if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
                return True
            title = _title(hwnd)
            if not title or title.casefold() in _IGNORED_TITLES:
                return True
            if _class_name(hwnd).casefold() in _IGNORED_CLASSES:
                return True
            ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            if (ex & _WS_EX_TOOLWINDOW) and not (ex & _WS_EX_APPWINDOW):
                return True
            if _is_cloaked(hwnd):
                return True
            rect = _visible_rect_of(hwnd)
            if rect is None:
                return True
            left, top, right, bottom = rect
            if (right - left) < 120 or (bottom - top) < 80:
                return True
            out.append(WindowRect(h, title, left, top, right, bottom, active=(h == fg)))
        except Exception:
            _swallowed()
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        return out
    return out


def get_window_rect(hwnd: int) -> WindowRect | None:
    """Pencere hâlâ açık/görünürse güncel dikdörtgeni döner."""
    if not _IS_WIN or not hwnd:
        return None
    try:
        h = int(hwnd)
        if not _user32.IsWindow(h):
            return None
        if not _user32.IsWindowVisible(h) or _user32.IsIconic(h):
            return None
        if _is_cloaked(h):
            return None
        rect = _visible_rect_of(h)
        if rect is None:
            return None
        left, top, right, bottom = rect
        if (right - left) < 40 or (bottom - top) < 40:
            return None
        return WindowRect(h, _title(h), left, top, right, bottom, active=(h == _foreground_hwnd()))
    except Exception:
        return None


def pick_ledge(
    rects: list[WindowRect],
    x_left: int,
    x_right: int,
    y_bottom: int,
    *,
    tol: int = 70,
    min_overlap: float = 0.35,
    exclude_hwnds: set[int] | None = None,
    tol_above: int | None = None,
    tol_below: int | None = None,
) -> WindowRect | None:
    """Üst kenarı `y_bottom`'a yakın ve yatay olarak örtüşen en iyi pencereyi seç.

    Saf fonksiyon: testler sahte `WindowRect` listesi verebilir.
    `tol_above`/`tol_below`: ayak tabanı üst kenarın en fazla bu kadar ÜSTÜNDE / ALTINDA olabilir
    (verilmezse ikisi de `tol` → eski simetrik davranış). Bırakırken bacaklar pencerenin önüne
    sarkabilsin diye alt tolerans geniş tutulur (canlı test 2026-11-18: ±70 px çok dardı).
    """
    above = int(tol if tol_above is None else tol_above)
    below = int(tol if tol_below is None else tol_below)
    exclude = {int(h) for h in (exclude_hwnds or set())}
    pet_w = max(1, int(x_right) - int(x_left))
    best = None
    best_score = None
    for r in rects or []:
        if r.hwnd in exclude or r.bottom <= r.top or r.right <= r.left:
            continue
        delta = int(y_bottom) - int(r.top)   # + : ayak üst kenarın altında
        if delta < -above or delta > below:
            continue
        dy = abs(delta)
        overlap = min(r.right, int(x_right)) - max(r.left, int(x_left))
        if overlap <= 0:
            continue
        need = min(pet_w, r.width) * max(0.0, min(1.0, float(min_overlap)))
        if overlap < need:
            continue
        center_gap = abs(((r.left + r.right) / 2.0) - ((int(x_left) + int(x_right)) / 2.0))
        # Yakınlık birincil, yatay merkez ikincil; küçük pencerelere hafif ceza.
        score = dy + 0.16 * center_gap + (0.0 if r.width >= pet_w else 12.0)
        if getattr(r, "active", False):
            score -= 12.0
        if best_score is None or score < best_score:
            best, best_score = r, score
    return best


def choose_seat_window(
    rects: list[WindowRect],
    pet_cx: int,
    pet_w: int,
    pet_h: int,
    *,
    screen_top: int = 0,
    exclude_hwnds: set[int] | None = None,
) -> WindowRect | None:
    """'Pencereye otur' komutu için en uygun pencere (saf fonksiyon, test edilebilir).

    Şartlar: üst kenarın üstünde Lucy'nin sığacağı boşluk (pet_h * 0.6) olmalı ve pencere
    Lucy'nin yarısından dar olmamalı. Tercih: öndeki (aktif) pencere, sonra Lucy'ye yatayda en yakın.
    """
    exclude = {int(h) for h in (exclude_hwnds or set())}
    best, best_score = None, None
    for r in rects or []:
        if r.hwnd in exclude or r.width < max(LEDGE_MIN_WIDTH, int(pet_w * 0.5)):
            continue
        if int(r.top) - int(screen_top) < int(pet_h * 0.6):
            continue  # üstünde yer yok (ekranın tepesine yapışık / tam ekran)
        cx = (r.left + r.right) / 2.0
        dist = 0.0 if r.left <= pet_cx <= r.right else min(abs(pet_cx - r.left), abs(pet_cx - r.right))
        # "Şu pencereye otur" çoğunlukla kullanıcının o an kullandığı (öndeki) pencereyi kasteder.
        score = dist + 0.05 * abs(cx - pet_cx) - (1e6 if getattr(r, "active", False) else 0.0)
        if best_score is None or score < best_score:
            best, best_score = r, score
    return best


def find_ledge(
    x_left: int,
    x_right: int,
    y_bottom: int,
    *,
    exclude_hwnds: set[int] | None = None,
    tol: int = 70,
    min_overlap: float = 0.35,
    tol_above: int | None = None,
    tol_below: int | None = None,
) -> WindowRect | None:
    """Gerçek pencereler arasından ledge arar (pencere kontrolcüsü kullanır)."""
    return pick_ledge(
        list_windows(exclude_hwnds),
        x_left, x_right, y_bottom,
        tol=tol, min_overlap=min_overlap, exclude_hwnds=exclude_hwnds,
        tol_above=tol_above, tol_below=tol_below,
    )


LEDGE_MIN_WIDTH = 90


def follow_ledge(
    ledge: WindowRect,
    pet_left: int,
    pet_width: int,
    pet_height: int,
    *,
    min_overlap: float = 0.35,
    screen_bounds: tuple[int, int, int, int] | None = None,
    seat_drop: int = 0,
) -> dict:
    # Compute the pet position while sitting on a window top edge.
    # `seat_drop`: pencereyi ledge çizgisinin ALTINA doğru kaydırır; modelin
    # KALÇASI ledge üstüne gelir, bacaklar aşağı sarkar (ayaklar değil).
    # Returns {'ok': bool, 'x': int, 'y': int, 'reason': str, 'drop': int}.
    if ledge is None:
        return {"ok": False, "x": int(pet_left), "y": 0, "reason": "no_ledge", "drop": 0}
    width = max(1, int(pet_width))
    height = max(1, int(pet_height))
    left = int(pet_left)
    if ledge.width < LEDGE_MIN_WIDTH:
        return {"ok": False, "x": left, "y": int(ledge.top) - height,
                "reason": "too_narrow", "drop": 0}

    drop = max(0, int(seat_drop))
    sx = sy = 0
    sw = sh = 0
    if screen_bounds:
        sx, sy, sw, sh = (int(v) for v in screen_bounds)
        # Alt kenar ekran dışına taşmasın: drop'u kırp.
        if sh > 0:
            drop = min(drop, max(0, (sy + sh) - int(ledge.top)))
    y = int(ledge.top) - height + drop
    if screen_bounds:
        if y < sy or (sh > 0 and (y + height) > (sy + sh)):
            return {"ok": False, "x": left, "y": y, "reason": "off_screen", "drop": drop}
        left = max(sx, min(left, sx + max(1, sw) - width))

    overlap = min(int(ledge.right), left + width) - max(int(ledge.left), left)
    need = max(40, int(min(width, ledge.width) * max(0.0, min(1.0, float(min_overlap)))))
    if overlap < need:
        if ledge.width >= width:
            left = max(int(ledge.left), min(left, int(ledge.right) - width))
        else:
            left = int(ledge.left)
        if screen_bounds:
            left = max(sx, min(left, sx + max(1, sw) - width))
        overlap = min(int(ledge.right), left + width) - max(int(ledge.left), left)
        need = max(40, int(min(width, ledge.width) * max(0.0, min(1.0, float(min_overlap)))))
        if overlap < need:
            return {"ok": False, "x": left, "y": y, "reason": "low_overlap", "drop": drop}

    return {"ok": True, "x": int(left), "y": int(y), "reason": "ok", "drop": int(drop)}


def rect_distance(rect: WindowRect, x: int, y: int) -> float:
    """Bir noktanın pencere dikdörtgenine uzaklığı (teşhis/test için)."""
    dx = max(rect.left - x, 0, x - rect.right)
    dy = max(rect.top - y, 0, y - rect.bottom)
    return math.hypot(dx, dy)