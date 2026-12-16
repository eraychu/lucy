"""No-touch input policy for the Cua Driver hands (Eray 12-15: "mouse'umu hiç ellemeden, klavyemi hiç ellemeden").

The driver works in the BACKGROUND (UIA Invoke / ValuePattern / PostMessage). Some surfaces refuse that (Win11 Notepad's
Ctrl+S, Electron, LibreOffice); the driver then offers `foreground_fallback` / `delivery_mode:"foreground"` = a real
SendInput with the window activated and the pointer possibly moved. This module is the one gate every driver call passes
(`Driver.call`), so it holds whatever the model writes:

1. Background first, always. A call that asks for foreground (top-level or in a step) has the request STRIPPED and runs in
   the background. Only after the driver itself REFUSED for that window (its text says to retry in the foreground) is the
   request let through on a later call - and the executor prompt says to prefer `invoke_menu` (File > Save) or a value
   pattern over a hotkey, so most jobs never get here.
2. Never while Eray's hands are active. Before a real input the gate waits (engineering limit `MAX_WAIT_SEC`) until his
   physical input has been quiet for `IDLE_SEC` (the hand sense; the input ledger without it). If he stays active nothing
   is injected: the call returns a Turkish FACT for Lucy (she asks him; code never decides what to say to him).
3. The pointer goes back where it was after a real input ONLY when the hand sense saw his hands untouched for the whole call
   (then the move was ours). If he touched the mouse meanwhile, nothing is restored: snapping the pointer to an old spot
   under his moving hand is a teleport (Eray 12-16: "mouse'um yakınımda ışınlanıyor"). The same for the front window: it
   goes back only if it is still the window the call activated.

No keyword rules about apps or words: only "did the driver refuse background" and "are his hands busy" (ADR-043/044/073).
"""
from __future__ import annotations

import json
import threading
import time

from core.jarvis_log import swallowed as _swallowed

MAX_WAIT_SEC = 3.0     # engineering: the longest the gate waits for Eray's hands to rest
IDLE_SEC = 1.2         # engineering: how long his input must have been quiet
_POLL = 0.1

_REFUSED: set = set()  # window ids whose background delivery the driver refused (this process)
_LOCK = threading.Lock()


def reset() -> None:
    with _LOCK:
        _REFUSED.clear()


# ---------------------------------------------------------------------- what a call asks for
def _wants_fg(a: dict) -> bool:
    return a.get("foreground_fallback") is True or str(a.get("delivery_mode") or "").lower() == "foreground"


def wants_foreground(name: str, args: dict | None) -> bool:
    a = args if isinstance(args, dict) else {}
    if name == "bring_to_front" or _wants_fg(a):
        return True
    for st in a.get("steps") or ():
        if isinstance(st, dict):
            sa = st.get("args") if isinstance(st.get("args"), dict) else st
            if isinstance(sa, dict) and _wants_fg(sa):
                return True
    if name == "run_script" and "foreground" in str(a.get("script") or "").lower():
        return True
    return False


def _strip(a: dict) -> dict:
    out = {k: v for k, v in a.items() if k != "foreground_fallback"}
    if str(out.get("delivery_mode") or "").lower() == "foreground":
        out["delivery_mode"] = "background"
    if isinstance(out.get("steps"), list):
        steps = []
        for st in out["steps"]:
            if isinstance(st, dict):
                sa = st.get("args") if isinstance(st.get("args"), dict) else None
                if sa is not None:
                    st = {**st, "args": _strip(sa)}
                else:
                    st = _strip(st)
            steps.append(st)
        out["steps"] = steps
    return out


def _window(args: dict):
    from core.hands import cua_run

    try:
        return cua_run.target_window("", args)
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def note_refusal(name: str, args: dict | None, text: str) -> None:
    """The driver's own words say it refused background delivery: later foreground requests for that window may pass."""
    low = str(text or "").lower()
    if "foreground" in low and ("background" in low or "delivery_mode" in low or "fallback" in low):
        with _LOCK:
            _REFUSED.add(_window(args or {}))


def background_refused(wid) -> bool:
    """This window already showed it drops background input of some kind (this process): real input may be asked."""
    with _LOCK:
        return wid is not None and wid in _REFUSED


def note_no_effect(wid) -> None:
    """Background input was sent, the driver said "ok", and a pixel check of the target showed NOTHING changed (Paint's
    canvas ignores posted mouse events: 30 executor calls, 150 s, live 12-16). That is a refusal by effect: later
    foreground requests for this window may pass, still only while Eray's hands rest (`before`)."""
    if wid is not None:
        with _LOCK:
            _REFUSED.add(wid)


# ---------------------------------------------------------------------- Eray's hands
def eray_idle_for(span: float) -> bool:
    """Has Eray's physical input been quiet for `span` seconds? Unknown = busy (fail closed)."""
    try:
        from perception import hand_sense

        if hand_sense.ensure():
            return not hand_sense.deliberate(hand_sense.since(hand_sense.now() - span))
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core.task_engine.resources import eray_input_idle

        return float(eray_input_idle()) >= span
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def _sleep(sec: float) -> None:
    time.sleep(sec)


def wait_idle() -> bool:
    """Wait (at most `MAX_WAIT_SEC`) for his hands to rest. True = quiet now."""
    end = time.monotonic() + MAX_WAIT_SEC
    while True:
        if eray_idle_for(IDLE_SEC):
            return True
        if time.monotonic() >= end:
            return False
        _sleep(_POLL)


# ---------------------------------------------------------------------- pointer / front window
def cursor_pos():
    try:
        import ctypes
        from ctypes import wintypes

        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return (pt.x, pt.y)
    except Exception:  # noqa: BLE001
        return None


def set_cursor(pos) -> None:
    try:
        import ctypes

        ctypes.windll.user32.SetCursorPos(int(pos[0]), int(pos[1]))
    except Exception:  # noqa: BLE001
        _swallowed()


def front_window() -> int:
    try:
        import ctypes

        return int(ctypes.windll.user32.GetForegroundWindow())
    except Exception:  # noqa: BLE001
        return 0


def refront(hwnd: int) -> None:
    try:
        import ctypes

        if hwnd and ctypes.windll.user32.IsWindow(hwnd):
            ctypes.windll.user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001
        _swallowed()


# ---------------------------------------------------------------------- the gate
BUSY = ("YAPILMADI — bu adım uygulamanın arka planda kabul etmediği bir girdi: gerçek fare/klavye gerekiyor, ama Eray şu an "
        "bilgisayarı kullanıyor; hiçbir şey gönderilmedi. Eray'a bir saniyeliğine fare/klavyesini bırakmasını sor.")
SCRIPT_FG = ("YAPILMADI — gerçek fare/klavye run_script içinden gönderilmez (kapı onu göremez, Eray'ın ellerini "
             "bekleyemez); aracın kendisini (drag, click, hotkey) delivery_mode foreground ile doğrudan çağır: arka plan "
             "denendiyse ve Eray'ın elleri boşsa kapı geçirir.")
NO_EFFECT = ("\n[eller] Bu pencere arka plandan gelen sürüklemeyi yok saydı (sürükleme 'ok' ama pencerede hiçbir şey "
             "değişmedi: tuval/çizim alanı). Aynı sürüklemeyi bir daha arka planda deneme; delivery_mode \"foreground\" "
             "ile gönder (gerçek fare, yalnız Eray'ın elleri boşken; imleç sonra geri konur).")
NOT_REFUSED = ("YAPILMADI — arka plan henüz denenmedi: önce aynı işi foreground_fallback/delivery_mode foreground OLMADAN "
               "çağır (ya da `invoke_menu` / `set_value` gibi arka planda çalışan yolu kullan); sürücü reddederse yalnız "
               "başarısız adımı ve sonrasını foreground_fallback:true ile tekrarla.")


class Plan:
    """What `Driver.call` does around one call."""

    def __init__(self, args: dict, refusal: str = "", real: bool = False):
        self.args, self.refusal, self.real = args, refusal, real
        self.cursor = None
        self.front = 0
        self.t0 = 0.0
        self.wid = None


def before(name: str, args: dict | None) -> Plan:
    a = dict(args) if isinstance(args, dict) else {}
    if not wants_foreground(name, a):
        return Plan(a)
    if name == "run_script":           # real input from inside a script would pass the gate unseen (Paint, live 12-16)
        return Plan(a, SCRIPT_FG)
    if name == "bring_to_front":
        wid = _window(a)
        with _LOCK:
            ok = wid in _REFUSED
        if not ok:
            return Plan(a, NOT_REFUSED)
    else:
        wid = _window(a)
        with _LOCK:
            allowed = wid in _REFUSED
        if not allowed:
            return Plan(_strip(a))         # background first: the request is dropped, the driver tries the quiet way
    if not wait_idle():
        return Plan(a, BUSY)
    p = Plan(a, real=True)
    p.cursor, p.front, p.t0, p.wid = cursor_pos(), front_window(), time.monotonic(), wid
    print(f"[CUA] GERÇEK GİRDİ (foreground): {name} - Eray'ın elleri boş, imleç sonra geri konur")
    return p


def _drag_ignored(name: str, text: str) -> bool:
    """A background drag the driver sent ("drag ok") while its own observation of the window saw nothing change."""
    low = str(text or "").lower()
    return name in ("drag", "run_steps") and "drag ok" in low and "no change since" in low


def after(plan: Plan, name: str, text: str, wid=None) -> str:
    """Book-keeping after a call; returns a note for the caller to append to the result ("" = none)."""
    if not plan.real and _drag_ignored(name, text):
        note_no_effect(_window(plan.args))
        note_refusal(name, plan.args, text)
        return NO_EFFECT
    if plan.real:
        try:
            # only when his physical input stayed quiet for the whole call is a moved pointer / window OUR doing
            untouched = eray_idle_for(max(IDLE_SEC, time.monotonic() - plan.t0 + 0.2))
            if untouched:
                if plan.cursor is not None and cursor_pos() != plan.cursor:
                    set_cursor(plan.cursor)
                now_front = front_window()
                if plan.front and now_front != plan.front and plan.wid is not None and now_front == int(plan.wid):
                    refront(plan.front)
        except Exception:  # noqa: BLE001
            _swallowed()
    else:
        note_refusal(name, plan.args, text)
    return ""


def dumps(a: dict) -> str:
    return json.dumps(a, ensure_ascii=False)
