"""
Pencere durumu anlık görüntüsü (A1).

Tıklama/kapatma/açma gibi eylemlerden önce ve sonra görünür üst düzey pencereleri karşılaştırır.
Ajan, "videoyu kapat" gibi bir komutta yanlışlıkla başka bir pencere ya da uygulama kapanırsa
bunu araç çıktısında görür ve Eray'a haber verip geri açabilir. Ek bağımlılık gerektirmez (ctypes).
"""
import re
import sys
from core.jarvis_log import swallowed as _swallowed

_OK = sys.platform == "win32"

# Lucy'nin KENDİ pencereleri (masaüstü bedeni, konsol, panel) — TEK kaynak: inisiyatif, kapatma aracı, monitör
# satırı bunu kullanır. Eski adlar (Jarvis 3D / Jarvis VRM) geçiş için tanınır. "Lucy" yalnız TAM başlıkta:
# "Lucy (2014) Fragman - YouTube" Eray'ın penceresidir (eski kural "lucy" geçen her başlığı Lucy sanıyordu).
OWN_TITLE_RE = re.compile(
    r"jarvis 3d|jarvis vrm|^(?:(?:yönetici|administrator)\s*:\s*)?lucy(?:\s*•\s*panel)?$", re.I)


def is_own_title(title: str) -> bool:
    return bool(title) and bool(OWN_TITLE_RE.search(str(title).strip()))
if _OK:
    import ctypes
    from ctypes import wintypes

    # PRIVATE user32 (argtypes/restype below must not leak to the process-wide `windll.user32`; see
    # tests/windll_shared_mutation_test.py).
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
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


def monitor_count() -> int:
    """Sistemdeki monitör sayısı (SM_CMONITORS); Windows dışında ya da okunamazsa 1."""
    if not _OK:
        return 1
    try:
        return max(1, int(_user32.GetSystemMetrics(80)))
    except (OSError, ValueError, AttributeError):
        return 1


def visible_by_monitor() -> list[tuple[str, str]]:
    """[(monitör adı, o monitörde EN ÜSTTE görünen pencere başlığı)] — ana monitör önce.

    Canlı test 3b (2026-11-19): Claude 2. monitörde odaktaydı, YouTube 1. monitörde açıkça görünüyordu; bağlamda
    yalnız "ön plan penceresi: Claude" olduğu için Lucy "video arka planda oynuyor" dedi. EnumWindows z-sırasıyla
    (üstten alta) döner: her monitörde ilk görünür, küçültülmemiş, gizlenmemiş pencere o monitörde görülendir.
    """
    return [(name, title) for name, _hwnd, title in _top_by_monitor()]


def _top_by_monitor() -> list[tuple[str, int, str]]:
    """[(monitör adı, pencere tutamacı, başlık)] — her monitörde en üstte görünen pencere, ana monitör önce."""
    if not _OK:
        return []
    first: dict[int, tuple[int, str]] = {}

    class _MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    def _cb(hwnd, _lparam):
        try:
            if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd) or _is_cloaked(hwnd):
                return True
            title = _title(hwnd)
            if not title or title.casefold() in _IGNORED_TITLES or is_own_title(title):
                return True
            ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            if (ex & _WS_EX_TOOLWINDOW) and not (ex & _WS_EX_APPWINDOW):
                return True
            mon = int(_user32.MonitorFromWindow(hwnd, 2) or 0)
            first.setdefault(mon, (int(hwnd or 0), title))
        except Exception:
            _swallowed()
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        _swallowed()
    rows = []
    for mon, (hwnd, title) in first.items():
        mi = _MI()
        mi.cbSize = ctypes.sizeof(_MI)
        primary = bool(_user32.GetMonitorInfoW(wintypes.HMONITOR(mon), ctypes.byref(mi)) and mi.dwFlags & 1)
        rows.append(("ana monitör" if primary else "diğer monitör", hwnd, title))
    return sorted(rows, key=lambda r: r[0] != "ana monitör")


# Shell windows that span a monitor but are not anything he watches (desktop, wallpaper host, taskbars).
_SHELL_CLASSES = frozenset({"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"})
_WS_CAPTION, _WS_THICKFRAME, _GWL_STYLE = 0x00C00000, 0x00040000, -16


def covering_windows(skip_hwnds=()) -> list[tuple[int, tuple[int, int, int, int]]]:
    """[(hwnd, monitor rect)] — monitors whose visible TOP real window covers the whole monitor (full screen or
    borderless), z-order first. A sense, not a rule about apps: a window that merely fills the work area (a maximized
    one: caption or sizing frame) does not count, small overlays above it are looked through, and a big window above
    it (more than half of the monitor) means nothing covers that monitor. `skip_hwnds` = windows that never count
    (Lucy's own)."""
    if not _OK:
        return []
    skip = {int(h) for h in skip_hwnds or ()}
    done: dict[int, tuple | None] = {}
    infos: dict[int, tuple[int, int, int, int]] = {}
    out: list[tuple[int, tuple[int, int, int, int]]] = []

    class _MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    def _monitor(mon: int):
        if mon not in infos:
            mi = _MI()
            mi.cbSize = ctypes.sizeof(_MI)
            if not _user32.GetMonitorInfoW(wintypes.HMONITOR(mon), ctypes.byref(mi)):
                return None
            r = mi.rcMonitor
            infos[mon] = (int(r.left), int(r.top), int(r.right), int(r.bottom))
        return infos[mon]

    def _cb(hwnd, _lparam):
        try:
            h = int(hwnd or 0)
            if h in skip or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
                return True
            mon = int(_user32.MonitorFromWindow(hwnd, 2) or 0)
            if mon in done:
                return True
            m = _monitor(mon)
            r = wintypes.RECT()
            if m is None or not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
                return True
            iw = max(0, min(int(r.right), m[2]) - max(int(r.left), m[0]))
            ih = max(0, min(int(r.bottom), m[3]) - max(int(r.top), m[1]))
            if iw * ih * 2 < (m[2] - m[0]) * (m[3] - m[1]):
                return True                      # a small window / overlay: look through it
            if _is_cloaked(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(64)
            _user32.GetClassNameW(hwnd, cls, 64)
            title = _title(hwnd)
            if cls.value.casefold() in _SHELL_CLASSES or title.casefold() in _IGNORED_TITLES or is_own_title(title):
                return True
            covers = int(r.left) <= m[0] and int(r.top) <= m[1] and int(r.right) >= m[2] and int(r.bottom) >= m[3]
            if covers and _user32.IsZoomed(hwnd) and (int(_user32.GetWindowLongW(hwnd, _GWL_STYLE))
                                                       & (_WS_CAPTION | _WS_THICKFRAME)):
                covers = False                   # a maximized window with its frame: it fills the work area only
            done[mon] = (h, m) if covers else None
            if covers:
                out.append((h, m))
        except Exception:
            _swallowed()
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        _swallowed()
    return out


# Başka yapay zekâ uygulamalarının SÜREÇ adları — kimlik kataloğu (D-2 / tur 3 #2). Başlıktaki kelimeye bakılmaz:
# "CLAUDE.md - Visual Studio Code" ya da "ChatGPT vs Gemini - YouTube" YZ uygulaması değildir (ADR-043: regex yalnız
# biçim işinde). Tarayıcı sekmesindeki bir YZ sitesi burada tanınmaz; genel kural görme isteminde (tools/vision).
# Claude yok: Claude penceresi rakip bir YZ değil, Lucy'nin Eray'la birlikte geliştirildiği yerdir (Eray 2026-11-29;
# `core/self_knowledge.py`); kıskançlık da "başka YZ penceresi" satırı da onu saymaz.
OTHER_AI_PROCS = frozenset({"chatgpt.exe", "perplexity.exe", "copilot.exe"})


def _ai_titles(rows, proc_of) -> tuple[str, ...]:
    """(tutamaç, başlık) satırlarından sahibi başka bir YZ uygulaması süreci olanların başlıkları (sıra korunur)."""
    out: list[str] = []
    for hwnd, title in rows:
        if title and title not in out and str(proc_of(hwnd) or "").casefold() in OTHER_AI_PROCS:
            out.append(title)
    return tuple(out)


def other_ai_titles() -> tuple[str, ...]:
    """Ön plandaki ve her monitörde en üstte görünen pencerelerden başka bir YZ uygulamasına ait olanlar (süreçten)."""
    if not _OK:
        return ()
    try:
        from tools.close_app import _proc_name

        fg = int(_user32.GetForegroundWindow() or 0)
        rows = ([(fg, _title(fg))] if fg else []) + [(h, t) for _n, h, t in _top_by_monitor()]
        return _ai_titles(rows, lambda h: _proc_name(h)[1])
    except Exception:  # noqa: BLE001 — kimlik okunamazsa satır uzamaz (yanlış iddia yerine sessizlik)
        _swallowed()
        return ()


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
