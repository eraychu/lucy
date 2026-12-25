"""Direct typed turn. Reuse the learning queue, never apply controls from a late reading."""
import threading
import time
from contextvars import ContextVar
from functools import partial

from core.jarvis_log import swallowed as _swallowed

CONTROL = {
    "type": "function",
    "function": {
        "name": "lucy_kontrol",
        "description": ("Lucy'nin kendisine yönelik uyuma, kapanma, dinleme, sessizlik, konuşma, "
                        "davranış veya hızlı tepki isteğini mevcut denetim akışına ilet. "
                        "Böyle bir istek varsa ilk adımda yalnız bunu çağır. Bilgisayar işleri için kullanma."),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}


def requests_control(message):
    # The model can request a fresh reading of the original words, never supply the action or its authority.
    return any(call.function.name == CONTROL["function"]["name"] for call in message.tool_calls or ())


_jobs = ContextVar("post_turn_jobs", default=None)


def _eligible(text, hints, channels):
    from core import claudetest, config, listening, understanding
    from core.mind import commitments, pending
    from core.understanding import overheard
    from perception import remote_input

    if not config.get("thin_core.enabled") or hints or not str(text or "").strip():
        return None
    if remote_input.channel_of(text) not in channels or not understanding.enabled():
        return None
    if claudetest.active() or claudetest.active(text) or listening.state()["uyuyor"] or overheard.overhearing():
        return None
    if pending.get_open() or commitments.open_jobs() or commitments.running_id():
        return None
    if any(i.get("kind") == "gorev" and i.get("status") in commitments.OPEN_STATES for i in commitments.mission_items()):
        return None
    return True


def prepare_voice(box, text, hints=None):
    """Only the live loop can opt a fresh microphone turn in. Keep its real understanding."""
    from core import config
    from core.turn.voice_draft import SpeechHold
    from core.understanding.turn import company

    try:
        # Relative loudness is passive context, not a hearing warning. Keep it
        # in the reading and draft, without relaxing any other eligibility gate.
        checks = hints
        if isinstance(hints, dict) and isinstance(hints.get("ses_duzeyi"), str) and hints["ses_duzeyi"].strip():
            checks = {key: value for key, value in hints.items() if key != "ses_duzeyi"}
        if config.get("thin_core.voice") and _eligible(text, checks, ("ses",)) and not company():
            box["voice_hold"] = SpeechHold()
    except Exception:  # noqa: BLE001 — an unavailable signal keeps the regular voice path
        _swallowed()


def start_direct_turn(text, hints=None):
    if not _eligible(text, hints, ("qt", "http")):
        return None
    from core.mind import gesture
    gesture.begin_exchange()
    event = threading.Event()
    event.set()
    return {"ev": event, "anlam": None, "applied": [], "gorev_cevabi": [],
            "direct": partial(_reflect, text, time.time())}


def _reflect(text, heard_at):
    from core import understanding
    from mind import turn_control as tc

    meaning = understanding.understand(text, source="yazi", hints=None)
    if meaning is not None:
        _run([partial(tc._apply_feelings, meaning, text),
              partial(tc._apply_will, meaning, text, heard_at),
              partial(tc._note_acquaintance, meaning, text, [], heard_at),
              partial(tc._note_company, meaning, text)])


def _run(jobs):
    for job in jobs:
        try:
            job()
        except Exception:  # noqa: BLE001 — isolate each callback so a failed reading cannot discard later jobs
            _swallowed()


def begin(box):
    # Nested recovery asks have their own scope and cannot consume the outer turn.
    return _jobs.set([box["direct"]] if box and box.get("direct") else None)


def defer(fn, *args):
    jobs = _jobs.get()
    if jobs is None:
        return False
    jobs.append(partial(fn, *args))
    return True


def finish(token, owner, completed):
    jobs = _jobs.get()
    _jobs.reset(token)
    if jobs and completed and not getattr(owner, "_closed", False):
        owner._learn_queue.put(partial(_run, jobs))
