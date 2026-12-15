"""Her Unity body (LucyUnitySpike `LucyDemo.exe -live -motion`) as a second body: the same live moments the web avatar
gets - he talks, she thinks, she speaks a line, she reacts - mirrored to ws://127.0.0.1:8790 as actor commands.

Fire-and-forget: every call returns at once; a background thread keeps one connection, reconnects quietly, and drops
what it cannot send (a body that is not running costs nothing). Off with LUCY_UNITY_BODY=0.

Commands (LucyPerformer.Actor.cs): state listen|think|speak|idle, say {wav, cues, emo, w}, react {v, k}, nod {k},
cue {v, hold}, mood {v, w}.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time

URL = os.environ.get("LUCY_UNITY_BODY_URL", "ws://127.0.0.1:8790/")
_q: queue.Queue = queue.Queue(maxsize=64)
_thread: threading.Thread | None = None
_lock = threading.Lock()
connected = False
sent = 0


def enabled() -> bool:
    v = os.environ.get("LUCY_UNITY_BODY", "")
    if v == "0":
        return False
    # a test copy (lucy_drive: own data root) never drives Eray's real body unless asked to with LUCY_UNITY_BODY=1
    return v == "1" or not os.environ.get("JARVIS_DATA_ROOT")


def _run() -> None:
    global connected, sent
    from websockets.sync.client import connect

    while True:
        try:
            with connect(URL, open_timeout=1.5, close_timeout=0.5) as ws:
                connected = True
                while True:
                    msg = _q.get()
                    ws.send(msg)
                    sent += 1
        except Exception:  # noqa: BLE001 - no body running / it closed: wait and retry, never disturb her mind
            connected = False
            # what queued while the body was away is stale (a line already spoken): drop it
            while not _q.empty():
                try:
                    _q.get_nowait()
                except queue.Empty:
                    break
            time.sleep(3.0)


def _ensure() -> None:
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_run, name="unity-body", daemon=True)
            _thread.start()


def send(a: dict) -> None:
    if not enabled():
        return
    _ensure()
    if not connected:
        return
    try:
        _q.put_nowait(json.dumps({"cmd": "actor", "a": a}, ensure_ascii=False))
    except queue.Full:
        pass


def state(v: str, gesture: str = "", hold: float = 0.8) -> None:
    d = {"cmd": "state", "v": v}
    if gesture:
        d.update(gesture=gesture, hold=hold)
    send(d)


def say(wav: str, cues: list | None = None, emo: str = "", w: float = 0.4) -> None:
    send({"cmd": "say", "wav": os.path.abspath(wav), "cues": cues or [], "emo": emo, "w": w})


def react(kind: str, k: float = 1.0) -> None:
    send({"cmd": "react", "v": kind, "k": k})


def nod(k: float = 0.4) -> None:
    send({"cmd": "nod", "k": k})


def cue(name: str, hold: float = 0.8) -> None:
    send({"cmd": "cue", "v": name, "hold": hold})


def mood(v: str, w: float = 0.15) -> None:
    send({"cmd": "mood", "v": v, "w": w})


# ---------------- mirror of what the web avatar gets ----------------
# jarvis_bridge._send hands every avatar payload here too. Her own choices (the [anim:] she wrote, the emotion of her
# sentence, her mood) become the Unity body's reactions and face; the code only translates names.
_EMO = {"happy": ("happy", 0.35), "sad": ("sad", 0.4), "angry": ("angry", 0.4), "surprised": ("surprised", 0.35),
        "relaxed": ("relaxed", 0.2), "shy": ("happy", 0.2), "smug": ("relaxed", 0.5), "thinking": ("relaxed", 0.1),
        "neutral": ("relaxed", 0.08)}
_ACT = {"celebrate": ("react", "happy"), "jump": ("react", "happy"), "dance": ("react", "happy"),
        "sulk": ("react", "annoyed"), "angry": ("react", "annoyed"), "angry_gesture": ("react", "annoyed"),
        "look_away": ("react", "annoyed"), "bashful": ("react", "shy"), "nod": ("nod", ""),
        "laugh": ("react", "laugh"), "surprised": ("react", "surprised"), "smug": ("react", "smug"),
        "sad": ("react", "sad"), "think": ("think", "")}
_last_state = {"v": ""}


def mirror(payload: dict) -> None:
    if not enabled() or not isinstance(payload, dict):
        return
    if payload.get("type") == "posture":
        _on_posture(str(payload.get("base") or "standing"))
    _ensure()
    if not connected:
        return
    t = payload.get("type")
    if t == "state":
        v, prev = payload.get("value"), _last_state["v"]
        _last_state["v"] = v
        if v == "listening" and prev != "listening":
            state("listen")
        elif v == "thinking" and prev != "thinking":
            state("think")
        elif v == "idle":
            send({"cmd": "hush"})
            if prev == "listening":
                nod(0.45)                       # he stopped talking: a small "mm-hm"
        elif v == "watching":
            state("idle")
    elif t == "emotion":
        e = _EMO.get(str(payload.get("value") or ""))
        if e:
            mood(*e)
    elif t == "posture":
        _on_posture(str(payload.get("base") or "standing"))
    elif t == "action":
        a = _ACT.get(str(payload.get("id") or ""))
        if a and a[0] == "react":
            react(a[1], 0.9)
        elif a and a[0] == "nod":
            nod(0.6)
        elif a and a[0] == "think":
            state("think", gesture="think_chin", hold=1.6)


_n = {"i": 0}


def say_bytes(wav_bytes: bytes, emo: str = "") -> None:
    """her sentence's levelled wav, at the moment it starts playing: the body analyses it and speaks it"""
    if not enabled() or not connected or not wav_bytes:
        return
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "lucy_unity")
    os.makedirs(d, exist_ok=True)
    _n["i"] = (_n["i"] + 1) % 6                 # a few rotating files: the body reads one while the next is written
    p = os.path.join(d, f"say_{_n['i']}.wav")
    with open(p, "wb") as f:
        f.write(bytes(wav_bytes))
    e = _EMO.get(emo or "", ("", 0.0))
    say(p, [], e[0], e[1])


# ---------------- one body on screen ----------------
# The Unity window sits on her shell window's rect (physical px from Win32) and is shown only when it can play the
# moment: she stands (posture) and the shell is still (not walking, dragged, falling, following a ledge) and the shell
# is her pet window (not the wide panel). Otherwise the web avatar draws her. Whichever draws, the other is invisible;
# the web avatar keeps rendering under opacity 0, so its hit mask, touch and drag stay exactly as they are.
_shell = {"rect": None, "moved_at": 0.0, "posture": "standing", "show": None, "web_hidden": False}
STILL_S = 0.45
PET_MAX_W = 420


def _win_rect(hwnd: int):
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def _web_avatar(hidden: bool) -> None:
    now = time.monotonic()
    # re-said every 2 s while hidden: a reloaded page starts visible and would show both bodies
    if _shell["web_hidden"] == hidden and not (hidden and now - _shell.get("web_at", 0.0) > 2.0):
        return
    _shell["web_hidden"] = hidden
    _shell["web_at"] = now
    try:
        import jarvis_bridge
        jarvis_bridge._send({"type": "unity_body", "on": hidden})
    except (ImportError, RuntimeError, ValueError):
        pass


# postures the Unity body draws itself; grabbed / falling / landing stay with the web avatar (its held physics)
UNITY_POSES = frozenset({"standing", "walking", "sitting", "ledge_sitting", "lying_side", "sleeping", "sulking"})
WALK_DIRS = frozenset({"left", "right", "forward", "back"})


def tick(hwnd: int, visible: bool = True, pose: str | None = None, walk_dir: str | None = None) -> None:
    """her shell window's timer (~30 Hz): place the Unity window, tell it her posture and walk, decide which body
    draws. `pose` / `walk_dir` are the shell's own (`_shell_pose`, `_walk_dir`): with a shell they never pass `_send`."""
    if not enabled():
        return
    _ensure()
    if not connected:
        _shell["show"] = None
        _shell["sent_pose"] = _shell["sent_walk"] = None     # a (re)connected body is told everything again
        _shell["rect"] = None
        _web_avatar(False)                     # no Unity body: the web avatar is her body, always
        return
    now = time.monotonic()
    if now - _shell.get("alive_at", 0.0) > 2.0:          # the body ends itself 15 s after her shell goes quiet
        _shell["alive_at"] = now
        send({"cmd": "alive"})
    if pose:
        _shell["posture"] = pose
    pose = _shell["posture"] or "standing"
    walk = walk_dir if walk_dir in WALK_DIRS else "stop"
    if pose != _shell.get("sent_pose"):
        _shell["sent_pose"] = pose
        send({"cmd": "posture", "v": pose})
    if walk != "stop":
        _shell["walk_at"] = now
    if walk != _shell.get("sent_walk"):
        _shell["sent_walk"] = walk
        send({"cmd": "loco", "v": walk})
    rect = _win_rect(hwnd) if visible else None
    if rect != _shell["rect"]:
        _shell["rect"] = rect
        if rect:
            send({"cmd": "place", "rect": list(rect)})
        if walk == "stop" and pose == "standing" and now - _shell.get("walk_at", -9.0) > 1.0:
            _shell["moved_at"] = now           # standing still yet carried (not a walk's last glide): a move it cannot play
    show = bool(rect and visible and pose in UNITY_POSES and rect[2] <= PET_MAX_W
                and now - _shell["moved_at"] >= STILL_S and _wearing_unity_outfit())
    if show != _shell["show"]:
        _shell["show"] = show
        send({"cmd": "show", "v": "on" if show else "off"})
    _web_avatar(bool(show))


UNITY_OUTFIT = os.environ.get("LUCY_UNITY_OUTFIT", "lucy_v2_ink")


_outfit = {"at": -9.0, "on": False}


def _wearing_unity_outfit() -> bool:
    """the Unity body is one outfit (its cloth is built for that dress): it draws her only when she wears it - her
    wardrobe is her choice, and a body must never swap clothes mid-walk. Read once a second (tick runs at 30 Hz)."""
    now = time.monotonic()
    if now - _outfit["at"] < 1.0:
        return _outfit["on"]
    _outfit["at"] = now
    try:
        from core import wardrobe
        _outfit["on"] = wardrobe.current() == UNITY_OUTFIT
    except (ImportError, OSError, ValueError, RuntimeError):
        _outfit["on"] = False
    return _outfit["on"]


def _on_posture(base: str) -> None:
    _shell["posture"] = base or "standing"


# ---------------- her Unity body starts and ends with her ----------------
EXE = os.environ.get("LUCY_UNITY_EXE", r"C:\Users\Eraychu\LucyUnitySpike\Build\DemoV2Ink\LucyDemo.exe")
_proc = {"p": None}


def launch() -> bool:
    """start the Unity body next to her shell (once); it closes when she does. False when off or not built."""
    if not enabled() or _proc["p"] is not None or not os.path.exists(EXE):
        return False
    import atexit
    import subprocess
    proj = os.path.dirname(os.path.dirname(os.path.dirname(EXE)))
    _proc["p"] = subprocess.Popen(
        [EXE, "-screen-width", "300", "-screen-height", "450", "-screen-fullscreen", "0", "-live", "-motion",
         "-logFile", os.path.join(proj, "Logs", "live.log")], cwd=proj)

    def _end():
        p = _proc["p"]
        if p is not None and p.poll() is None:
            p.terminate()
    atexit.register(_end)
    _ensure()
    return True
