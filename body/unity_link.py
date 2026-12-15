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
    return os.environ.get("LUCY_UNITY_BODY", "1") != "0"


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
