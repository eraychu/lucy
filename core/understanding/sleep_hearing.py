"""Idle sleep and the name: a sentence without her name is understood, not dropped by a word match (ADR-043).

Until 2026-12-13 a sentence heard while she was asleep went through `extract_wake_command` (a name regex): no name, the
sentence was dropped and never reached the understanding. After she dozed off from idleness this made her ignore a
sentence said to her ("bu sahne çok iyiydi") while Eray watched or played with her.

Two kinds of sleep stay apart:
- `"bosta"`: she dozed off because nothing was heard for a long time (nobody asked for it). A sentence without her name
  goes to the SAME understanding call an awake sentence gets, with one added context FACT (`dinleme`, built here). The
  model reads whom it was for; `decide_turn` applies its field; the loop wakes her only when it was for her.
- `"istek"`: Eray asked for it (the `uyu` request, the page button). His chosen key is her name, exactly as before.

This module only routes and words facts; it decides nothing about the sentence. The loop in `mind/dialog_loop.py` does
the waking. Switch off with `ses.uyku_anlama` (off = the old name-only rule for both kinds).
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed

SLEEP_IDLE = "bosta"      # she dozed off from idleness
SLEEP_REQUESTED = "istek"  # Eray asked for it (request through the understanding, page button)

ROUTE_NAME = "wake_name"
ROUTE_UNDERSTAND = "understand"
ROUTE_DROP = "drop"

WAIT_SEC = 8.0   # engineering: how long a woken-by-understanding sentence waits for the model (same bound as `_understand_now`)


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get("ses.uyku_anlama"))
    except (ImportError, KeyError):
        return True


def asleep_route(woke: bool, sleep_reason: str, flag_on: bool) -> str:
    """What to do with a sentence heard while asleep. `woke`: her name is in it (`extract_wake_command`; the name path is
    unchanged). Understanding only for idle sleep with the flag on; everything else without the name is dropped."""
    if woke:
        return ROUTE_NAME
    if flag_on and sleep_reason == SLEEP_IDLE:
        return ROUTE_UNDERSTAND
    return ROUTE_DROP


def _sn(sec: float) -> str:
    sec = max(0.0, float(sec))
    if sec >= 90.0:
        return f"{round(sec / 60.0)} dk"
    return f"{round(sec)} sn"


def dinleme_fact(quiet_sec: float, lucy_quiet_sec: float | None = None, video_listening: bool = False) -> dict:
    """The hint for the understanding (merged into its context as `dinleme`): facts, no instruction. `quiet_sec`: how long
    nothing was heard / said before this sentence; `lucy_quiet_sec`: since she last spoke (None = unknown)."""
    parts = [f"Lucy boşluk yüzünden uyku kipindeydi (yaklaşık {_sn(quiet_sec)} boyunca mikrofon konuşma duymamış, "
             "Lucy de konuşmamıştı); bu söz Lucy'nin adı geçmeden geldi."]
    if lucy_quiet_sec is not None:
        parts.append(f"Lucy en son {_sn(lucy_quiet_sec)} önce konuşmuştu.")
    if video_listening:
        parts.append("Video dinleme açık: Eray ile Lucy bir videoyu birlikte izliyor olabilir.")
    return {"dinleme": " ".join(parts)}


def video_listening() -> bool:
    try:
        from tools import video

        return bool(video.is_listening())
    except Exception:  # noqa: BLE001 - a fact that cannot be read is simply not given
        _swallowed()
        return False


def after_understanding(anlam, decide=None) -> tuple[str, str]:
    """("wake" | "sleep", reason) once the understanding of an idle-sleep sentence is back (`anlam` None = it never
    arrived). Not read -> she stays asleep (no action on words that could not be understood). Said to someone else or to
    himself (`decide_turn` -> "yok_say", the model's field with its confidence floor) -> asleep, the words are already in
    `overheard`. Anything else (for her, unclear, a request to sleep...) -> the normal turn, as an awake sentence."""
    if anlam is None:
        return "sleep", "anlasilamadi"
    if decide is None:
        from core.understanding.turn import decide_turn as decide
    try:
        kind = decide(anlam)
    except (AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return "sleep", "anlasilamadi"
    if kind == "yok_say":
        return "sleep", "baska"
    if str(getattr(anlam, "kime", "") or "") == "kendi" and float(getattr(anlam, "guven", 0.0) or 0.0) >= _other_conf():
        # Awake, a mutter in the room goes to her turn (O1, `turn._hers_in_the_room`); asleep it does not wake her: his
        # self-talk was never a call to her (the words stay in `overheard`).
        return "sleep", "baska"
    return "wake", "lucy"


def _other_conf() -> float:
    from core.understanding.turn import OTHER_MIN_CONF

    return OTHER_MIN_CONF
