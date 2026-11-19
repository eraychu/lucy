"""
Pencere durumu anlık görüntüsü (A1).

Tıklama/kapatma/açma gibi eylemlerden önce ve sonra görünür üst düzey pencereleri karşılaştırır.
Ajan, "videoyu kapat" gibi bir komutta yanlışlıkla başka bir pencere ya da uygulama kapanırsa
bunu araç çıktısında görür ve Eray'a haber verip geri açabilir. Ek bağımlılık gerektirmez (ctypes).
"""
import sys
from core.jarvis_log import swallowed as _swallowed

_OK = sys.platform == "win32"
if _OK:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _dwm = ctypes.windll.dwmapi
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = ctypes.c_long
    _user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    _user32.GetForegroundWindow.restype = wintypes.HWND

_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_DWMWA_CLOAKED = 14
_IGNORED_TITLES = {"program manager", "windows input experience", "microsoft text input application"}


def _title(hwnd) -> str:
    n = _user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    _user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value.strip()


def _is_cloaked(hwnd) -> bool:
    try:
        val = wintypes.DWORD(0)
        _dwm.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
        return val.value != 0
    except Exception:
        return False


def foreground_title() -> str:
    if not _OK:
        return ""
    try:
        return _title(_user32.GetForegroundWindow())
    except Exception:
        return ""


def list_windows() -> dict:
    """{hwnd: başlık} — görünür, başlıklı, gerçek (araç/gizli olmayan) üst düzey pencereler."""
    if not _OK:
        return {}
    found = {}

    def _cb(hwnd, _lparam):
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            title = _title(hwnd)
            if not title or title.casefold() in _IGNORED_TITLES:
                return True
            ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            if (ex & _WS_EX_TOOLWINDOW) and not (ex & _WS_EX_APPWINDOW):
                return True
            if _is_cloaked(hwnd):
                return True
            found[int(hwnd or 0)] = title
        except Exception:
            _swallowed()
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        _swallowed()
    return found


def visible_by_monitor() -> list[tuple[str, str]]:
    """[(monitör adı, o monitörde EN ÜSTTE görünen pencere başlığı)] — ana monitör önce.

    Canlı test 3b (2026-11-19): Claude 2. monitörde odaktaydı, YouTube 1. monitörde açıkça görünüyordu; bağlamda
    yalnız "ön plan penceresi: Claude" olduğu için Lucy "video arka planda oynuyor" dedi. EnumWindows z-sırasıyla
    (üstten alta) döner: her monitörde ilk görünür, küçültülmemiş, gizlenmemiş pencere o monitörde görülendir.
    """
    if not _OK:
        return []
    import re

    own = re.compile(r"jarvis 3d|jarvis vrm|^lucy$", re.I)
    first: dict[int, str] = {}

    class _MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    def _cb(hwnd, _lparam):
        try:
            if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd) or _is_cloaked(hwnd):
                return True
            title = _title(hwnd)
            if not title or title.casefold() in _IGNORED_TITLES or own.search(title):
                return True
            ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            if (ex & _WS_EX_TOOLWINDOW) and not (ex & _WS_EX_APPWINDOW):
                return True
            mon = int(_user32.MonitorFromWindow(hwnd, 2) or 0)
            first.setdefault(mon, title)
        except Exception:
            _swallowed()
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        _swallowed()
    rows = []
    for mon, title in first.items():
        mi = _MI()
        mi.cbSize = ctypes.sizeof(_MI)
        primary = bool(_user32.GetMonitorInfoW(wintypes.HMONITOR(mon), ctypes.byref(mi)) and mi.dwFlags & 1)
        rows.append(("ana monitör" if primary else "diğer monitör", title))
    return sorted(rows, key=lambda r: r[0] != "ana monitör")


def monitors_line() -> str:
    """Bağlam için tek satır; tek monitörde boş."""
    rows = visible_by_monitor()
    if len(rows) < 2:
        return ""
    shown = "; ".join(f"{name}: {_short(title, 60)}" for name, title in rows)
    return (f"Monitörlerde görünen: {shown}. Birden çok monitör var: odakta olmayan pencere de AÇIKÇA görünür; "
            "'arka planda' deme.")


def snapshot() -> dict:
    return {"windows": list_windows(), "fg": foreground_title()}


def _short(t, n=70):
    t = (t or "").replace("\n", " ")
    return t if len(t) <= n else t[: n - 1] + "…"


def diff_text(before: dict, after: dict) -> str:
    """İki anlık görüntü arasındaki farkı ajan için kısa bir nota çevirir; fark yoksa boş döner."""
    bw, aw = before.get("windows", {}), after.get("windows", {})
    closed = [t for h, t in bw.items() if h not in aw]
    opened = [t for h, t in aw.items() if h not in bw]
    fg_b, fg_a = before.get("fg", ""), after.get("fg", "")
    parts = []
    if closed:
        parts.append("Kapanan: " + "; ".join(f"'{_short(t)}'" for t in closed[:4]) + (f" (+{len(closed) - 4})" if len(closed) > 4 else ""))
    if opened:
        parts.append("Açılan: " + "; ".join(f"'{_short(t)}'" for t in opened[:4]) + (f" (+{len(opened) - 4})" if len(opened) > 4 else ""))
    if fg_b != fg_a:
        parts.append(f"Ön plan: '{_short(fg_b)}' → '{_short(fg_a)}'")
    if not parts:
        return ""
    note = "[PENCERE DEĞİŞİKLİĞİ] " + " | ".join(parts)
    if closed:
        note += (
            " — Beklemediğin bir pencere kapandıysa dur, Eray'a haber ver ve geri aç "
            "(tarayıcı sekmesi için Ctrl+Shift+T)."
        )
    return note
