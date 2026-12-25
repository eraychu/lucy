"""Run ONE Cua Driver call for the executor and shape what the model reads (the body of the registered tool `cua`).

Called by `core/arac/cua.py` AFTER the red-line gate. Notes element names for the next gate check (`cua.BOOK`), hands
screenshots to the turn's picture channel (`eyes.give`), keeps the driver's own seconds for the job report, and shields a
sensitive window the way `computer_tool` does (the picture / tree of a banking-like window never goes to a cloud model).
"""
from __future__ import annotations

import contextlib
import threading
import time

from core.hands import cua
from core.jarvis_log import swallowed as _swallowed

MAX_TEXT = 12000          # engineering: the brain cuts a tool result at 14000 chars (`MAX_TOOL_RESULT_CHARS`)
_STATS = {"sec": 0.0, "calls": 0}      # process-wide: the brain runs a tool on any worker thread
_SLOCK = threading.Lock()
_BUSY_LOCK = threading.Lock()
_ACTIVE = 0


def busy() -> bool:
    """Is a hands lane call active right now? (background pre-read skips while it is)."""
    with _BUSY_LOCK:
        return _ACTIVE > 0


@contextlib.contextmanager
def busy_scope():
    """Mark one hands lane call active; nested scopes are counted (the pre-read only looks when none is)."""
    global _ACTIVE
    with _BUSY_LOCK:
        _ACTIVE += 1
    try:
        yield
    finally:
        with _BUSY_LOCK:
            _ACTIVE = max(0, _ACTIVE - 1)


def reset_stats() -> None:
    with _SLOCK:
        _STATS.update(sec=0.0, calls=0)


def stats() -> tuple[float, int]:
    with _SLOCK:
        return float(_STATS["sec"]), int(_STATS["calls"])


def window_title(hwnd) -> str:
    """The title of a top-level window (empty when unreadable). window_id of the driver IS the Win32 handle."""
    try:
        import ctypes

        h = int(hwnd)
        buf = ctypes.create_unicode_buffer(300)
        ctypes.windll.user32.GetWindowTextW(h, buf, 300)
        return buf.value
    except Exception:  # noqa: BLE001 - not Windows / bad handle
        _swallowed()
        return ""


def front_title() -> str:
    try:
        import ctypes

        return window_title(ctypes.windll.user32.GetForegroundWindow())
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def _sensitive(title: str) -> bool | None:
    try:
        text = title.strip() if isinstance(title, str) else ""
        if not text:
            return None
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS
        low = text.casefold()
        return any(k in low for k in SENSITIVE_WINDOW_KEYWORDS)
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def target_window(tool: str, a: dict):
    """The window id a call names (its own, or the default of a batch / the first step that names one)."""
    if a.get("window_id") is not None:
        return a.get("window_id")
    t = a.get("target")
    if isinstance(t, dict) and t.get("window_id") is not None:
        return t.get("window_id")
    for st in a.get("steps") or ():
        if isinstance(st, dict):
            sa = st.get("args") if isinstance(st.get("args"), dict) else st
            w = sa.get("window_id") if isinstance(sa, dict) else None
            if w is not None:
                return w
    return None


def _target_windows(a: dict) -> list:
    """Every window id a call names: its own, target's and each step's (args, target or step level)."""
    out = []

    def add(w):
        if w is not None:
            out.append(w)

    def add_target(t):
        if isinstance(t, dict):
            add(t.get("window_id"))

    add(a.get("window_id"))
    t = a.get("target")
    add_target(t)
    for st in a.get("steps") or ():
        if isinstance(st, dict):
            add(st.get("window_id"))
            sa = st.get("args") if isinstance(st.get("args"), dict) else None
            if sa is not None:
                add(sa.get("window_id"))
                add_target(sa.get("target"))
            add_target(st.get("target"))
    return out


_SENSITIVE_MSG = ("GİZLİLİK KALKANI AKTİF: hedef pencere hassas olabilir ya da başlığı okunamadığı veya güvenle "
                  "sınıflandırılamadığı için hassasiyeti doğrulanamadı; içerik buluta gönderilmedi; "
                  "bu pencerede iş yapma, Eray'a söyle.")


def _refused(title) -> bool:
    try:
        return _sensitive(title) is not False
    except Exception:  # noqa: BLE001
        _swallowed()
        return True


def _title_of(fn, *args) -> str:
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


SESSION = "lucy-hands"     # one driver session for every call of the hands: a picture / snapshot is bound to its session
                           # (a run_script after a get_window_state of another session: "belongs to another session")


def _with_session(drv, tool: str, inner: dict) -> dict:
    if "session" in inner:
        return inner
    try:
        t = next((x for x in drv.tools() if x.get("name") == tool), None)
        if t and "session" in ((t.get("inputSchema") or {}).get("properties") or {}):
            return {**inner, "session": SESSION}
    except Exception:  # noqa: BLE001
        _swallowed()
    return inner


def execute(args: dict, drv: "cua.Driver | None" = None, cancel_event=None) -> str:
    tool = str(args.get("tool") or "").strip()
    inner = args.get("args") if isinstance(args.get("args"), dict) else {}
    if tool not in cua.CURATED and tool not in cua.ACTIONS:
        return f"YAPILMADI — cua: '{tool[:40]}' bu ellerde yok; hiçbir şey yapılmadı."
    drv = drv or cua.get()
    if tool == "run_steps" and "observe" not in inner:
        inner = {**inner, "observe": {}}
    from core.turn import eyes

    wid = target_window(tool, inner)
    if tool in ("get_window_state", "get_desktop_state", "zoom", "run_steps"):
        wids = _target_windows(inner) if tool == "run_steps" else ([wid] if wid is not None else [])
        titles = [_title_of(window_title, w) for w in wids] if wids else [_title_of(front_title)]
        if any(_refused(t) for t in titles):
            return _SENSITIVE_MSG
    inner = _with_session(drv, tool, inner)
    t0 = time.monotonic()
    with busy_scope():
        r = drv.call(tool, inner, cancel_event=cancel_event)
    with _SLOCK:
        _STATS["sec"] += time.monotonic() - t0
        _STATS["calls"] += 1
    try:
        if tool in ("get_window_state", "run_steps"):
            cua.BOOK.note(r.text, r.data)
            obs = r.data.get("observation") if isinstance(r.data.get("observation"), dict) else None
            if obs:
                cua.BOOK.note(str(obs.get("tree_markdown") or obs.get("text") or ""), obs)
    except Exception:  # noqa: BLE001
        _swallowed()
    for im in r.images[:1]:
        try:
            eyes.give(im["b64"], im["mime"])
        except Exception:  # noqa: BLE001
            _swallowed()
    text = r.text if len(r.text) <= MAX_TEXT else r.text[:MAX_TEXT] + "\n[Sonuç uzun olduğu için kısaltıldı.]"
    if r.is_error:
        return f"YAPILMADI — cua {tool}: {text}"
    if tool == "invoke_menu" and (r.data.get("ok") is False or "not found" in text[:200].lower()):
        # "menu path segment 1 was not found" comes back as an ordinary result: nothing was invoked (Win11 Notepad, 12-16)
        return f"YAPILMADI — cua invoke_menu: {text}"
    if tool == "run_steps" and r.data.get("ok") is False:     # the batch stopped at a failed step (earlier steps DID run)
        n = r.data.get("failed_step")
        done = r.data.get("executed")
        return (f"YAPILMADI — cua run_steps: {n}. adım başarısız ({done}/{r.data.get('total')} adım çalıştı, öncekiler "
                f"geri alınmadı).\n{text}")
    return text or "(boş sonuç)"
