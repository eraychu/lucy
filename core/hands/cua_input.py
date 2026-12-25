"""Input gate for the Cua Driver hands: real mouse and keyboard whenever they are faster, never INTO Eray's moving hands.

Eray 12-16: "fareyi kullanabilir ... Skydive gibi hızlı olsun": real input is allowed whenever it is faster (Skydive, the
speed reference, clicks the real mouse ~300 times a minute). His 12-15 "mouse'umu hiç ellemeden" meant without HIM
touching the mouse, not that she may not. So there is no "background first" here any more:
- UIA (Invoke / ValuePattern / a menu walk) is the fast path where the tree has the element: instant, the pointer stays.
- Real input (`delivery_mode:"foreground"`, `foreground_fallback`, `bring_to_front`) where it is faster or the tree is
  blind (a canvas, a shortcut a modern app ignores when posted): passed as asked, no prior refusal needed.

What this gate still does (`Driver.call` is the one door every driver call passes):
1. Collision guard: a real input waits (engineering limit `MAX_WAIT_SEC`) until his physical input has been quiet for
   `IDLE_SEC` (the hand sense; the input ledger without it). If his hands keep moving nothing is injected: the call
   returns a Turkish FACT for Lucy (she asks him; code never decides what to say to him).
2. No real input from inside `run_script`: the script's own calls never pass this door, so the collision guard could not
   see them (one gated call per real action instead).
3. The pointer goes back where it was after a real input ONLY when the hand sense saw his hands untouched for the whole
   call (then the move was ours). If he touched the mouse meanwhile, nothing is restored: snapping the pointer to an old
   spot under his moving hand is a teleport (Eray 12-16: "mouse'um yakınımda ışınlanıyor"). The same for the front
   window: it goes back only if it is still the window the call activated.

No keyword rules about apps or words: only "does the call ask for real input" and "are his hands moving" (ADR-043/044/073).
"""
from __future__ import annotations

import json
import time

from core.jarvis_log import swallowed as _swallowed

MAX_WAIT_SEC = 2.0     # engineering: the longest a real input waits for Eray's hands to stop
IDLE_SEC = 0.4         # engineering: his input must have been quiet this long (a collision guard, not a courtesy pause)
_POLL = 0.05
# Eray 12-16: "mouse'umun geri yerine gelmesi işi bozuyor olabilir, şimdilik siktir edelim" - after a real input the
# pointer and the front window stay where the job left them (putting them back between steps broke the next step).
RESTORE_AFTER = False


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


def _window(args: dict):
    from core.hands import cua_run

    try:
        return cua_run.target_window("", args)
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


# ---------------------------------------------------------------------- Eray's hands
def eray_idle_for(span: float) -> bool:
    """Has Eray's physical input been quiet for `span` seconds? Unknown = busy (fail closed)."""
    try:
        from perception import hand_sense

        if hand_sense.ensure() and hand_sense.SENSE.up_for() >= span:
            return not hand_sense.deliberate(hand_sense.since(hand_sense.now() - span))
        # The sense was not listening for the whole span (fresh start): what happened before it is unknown, so the OS
        # clock of the last input answers (it also counts injected input: fail closed). Probe 12-16: right after
        # start the sense called him idle for 60 s while he was typing.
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


def is_cancelled(cancel_event) -> bool:
    """Has the turn been stopped? No event = never stopped."""
    try:
        return cancel_event is not None and bool(cancel_event.is_set())
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def wait_idle(cancel_event=None) -> bool | None:
    """Wait (at most `MAX_WAIT_SEC`) for his hands to rest. True = quiet now, False = still busy, None = cancelled."""
    end = time.monotonic() + MAX_WAIT_SEC
    while True:
        if is_cancelled(cancel_event):
            return None
        if eray_idle_for(IDLE_SEC):
            return True
        if is_cancelled(cancel_event):
            return None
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
BUSY = ("YAPILMADI — bu adım gerçek fare/klavye istiyor ama Eray'ın elleri şu an farede/klavyede; çakışmasın diye hiçbir "
        "şey gönderilmedi. Ağaçta öğesi varsa UIA yolu (tıklama, set, menü) fareye dokunmadan şimdi de çalışır; yoksa "
        "bir an sonra yeniden dene ya da Eray'a bir saniyeliğine bırakmasını sor.")
SCRIPT_FG = ("YAPILMADI — gerçek fare/klavye run_script içinden gönderilmez (betiğin çağrıları kapıdan geçmez, Eray'ın "
             "elleriyle çakışmayı göremez); aracın kendisini (drag, click, hotkey) delivery_mode foreground ile doğrudan "
             "çağır.")
CANCELLED = "YAPILMADI — iş durduruldu; çağrı iptal edildi, hiçbir şey gönderilmedi."
NO_EFFECT = ("\n[eller] Bu pencere sessiz (gerçek fare olmayan) sürüklemeyi yok saydı: sürükleme 'ok' ama pencerede hiçbir "
             "şey değişmedi (tuval/çizim alanı). Aynı sürüklemeyi delivery_mode \"foreground\" ile gönder (gerçek fare).")


class Plan:
    """What `Driver.call` does around one call."""

    def __init__(self, args: dict, refusal: str = "", real: bool = False):
        self.args, self.refusal, self.real = args, refusal, real
        self.cursor = None
        self.front = 0
        self.t0 = 0.0
        self.wid = None


def before(name: str, args: dict | None, cancel_event=None) -> Plan:
    a = dict(args) if isinstance(args, dict) else {}
    if is_cancelled(cancel_event):
        return Plan(a, CANCELLED)
    if not wants_foreground(name, a):
        return Plan(a)
    if name == "run_script":           # its inner calls never pass this door: the collision guard could not see them
        return Plan(a, SCRIPT_FG)
    idle = wait_idle(cancel_event)
    if idle is None:
        return Plan(a, CANCELLED)
    if not idle:
        return Plan(a, BUSY)
    p = Plan(a, real=True)
    p.cursor, p.front, p.t0, p.wid = cursor_pos(), front_window(), time.monotonic(), _window(a)
    print(f"[CUA] GERÇEK GİRDİ: {name} - Eray'ın elleri boş, imleç sonra geri konur")
    return p


def _drag_ignored(name: str, text: str) -> bool:
    """A quiet (posted) drag the driver sent ("drag ok") while its own observation of the window saw nothing change."""
    low = str(text or "").lower()
    return name in ("drag", "run_steps") and "drag ok" in low and "no change since" in low


def after(plan: Plan, name: str, text: str, wid=None) -> str:
    """Book-keeping after a call; returns a note for the caller to append to the result ("" = none)."""
    if not plan.real and _drag_ignored(name, text):
        return NO_EFFECT
    if plan.real and RESTORE_AFTER:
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
    return ""


def dumps(a: dict) -> str:
    return json.dumps(a, ensure_ascii=False)
