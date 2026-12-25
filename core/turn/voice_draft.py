"""A spoken turn can prepare one native call while listening. Only the normal tool loop executes it."""
import json
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar


_proposal = ContextVar("spoken_proposal", default=None)
STALE = "İşlem başlamadı. Yeni sözü dikkate al."


@contextmanager
def proposal(hold, revision, cancel, pause):
    """Bind each worker's original revision across approval and policy checks."""
    if hold is None:
        if current_proposal() is not None or (cancel is None and pause is None):
            yield
            return
        hold = SpeechHold()
    token = _proposal.set((hold, revision, cancel, pause))
    try:
        yield
    finally:
        _proposal.reset(token)


def current_proposal():
    return _proposal.get()


def dispatch_guard(timeout=None):
    """Capture caller authority for an asynchronous provider. Never wait inside a worker."""
    pending = current_proposal()
    deadline = time.monotonic() + timeout if timeout is not None else None
    epoch = pending[0].epoch if pending else None

    def allowed():
        if deadline is not None and time.monotonic() >= deadline:
            return False
        if not pending:
            return True
        hold, revision, cancel, pause = pending
        return (hold.epoch == epoch and revision == hold.revision and not hold.listening()
                and not (cancel and cancel.is_set()) and not (pause and pause.is_set()))
    return allowed


def may_dispatch():
    pending = _proposal.get()
    if pending is None:
        return True
    hold, revision, cancel, pause = pending
    if getattr(hold, "_holds_effect", lambda: False)():
        return (not hold.listening()
                and not (cancel and cancel.is_set())
                and not (pause and pause.is_set())
                and revision == hold.revision)
    return hold.wait(cancel, pause) and revision == hold.revision


class EffectGate:
    """Authority for one local side effect, held under the active proposal's lock."""

    def __init__(self, pending=None, allowed=True):
        self._pending = pending
        self._allowed = bool(allowed)
        hold = pending[0] if pending else None
        self._epoch = hold.epoch if hold else None

    def __bool__(self):
        return self._allowed

    def recheck(self):
        """Revalidate under the already-held effect lock without waiting."""
        if not self._allowed:
            return False
        pending = self._pending
        if pending is None:
            return True
        hold, revision, cancel, pause = pending
        with hold._effect_lock:
            return (hold.epoch == self._epoch
                    and revision == hold.revision
                    and not hold.listening()
                    and not (cancel and cancel.is_set())
                    and not (pause and pause.is_set()))


@contextmanager
def effect():
    """Hold the active proposal's gate across a side effect; wait only outside its lock."""
    pending = _proposal.get()
    if pending is None:
        yield EffectGate()
        return
    hold, revision, cancel, pause = pending
    while True:
        try:
            ready = may_dispatch()
        except (RuntimeError, OSError, AttributeError, TypeError):
            ready = False
        if not ready:
            yield EffectGate(pending, allowed=False)
            return
        retry = False
        hold._effect_lock.acquire()
        try:
            if cancel and cancel.is_set():
                allowed = False
            elif revision != hold.revision:
                allowed = False
            elif hold.listening() or (pause and pause.is_set()):
                allowed = None
                retry = True
            else:
                allowed = True
            if allowed is True:
                depth = getattr(hold._effect_local, "depth", 0)
                hold._effect_local.depth = depth + 1
                try:
                    yield EffectGate(pending)
                finally:
                    if depth:
                        hold._effect_local.depth = depth
                    else:
                        del hold._effect_local.depth
                return
        finally:
            hold._effect_lock.release()
        if not retry:
            yield EffectGate(pending, allowed=False)
            return


class SpeechHold:
    """One turn, one listener. An acoustic interruption is separate from an explicit user pause."""

    def __init__(self):
        self._clear = threading.Event()
        self._clear.set()
        self._effect_lock = threading.RLock()
        self._effect_local = threading.local()
        self.changed = False
        self.revision = 0
        self.epoch = 0

    def begin(self):
        with self._effect_lock:
            self._clear.clear()
            self.epoch += 1
            self.changed = True

    def release(self):
        with self._effect_lock:
            self._clear.set()

    def revise(self):
        with self._effect_lock:
            self.changed = True
            self.revision += 1

    def _holds_effect(self):
        return getattr(self._effect_local, "depth", 0) > 0

    def listening(self):
        return not self._clear.is_set()

    def wait(self, cancel_event, pause=None):
        while True:
            if cancel_event is not None and cancel_event.is_set():
                return False
            if not self._clear.wait(0.05):
                continue
            if pause is None or not pause.is_set():
                if self._clear.is_set():
                    return not (cancel_event and cancel_event.is_set())
                continue
            time.sleep(0.05)


def reuse_reason(response, box, plan, definitions):
    """Why a draft can (or cannot) be reused — exact ordered gates, measurement only."""
    hold = box.get("voice_hold")
    if not hold:
        return "no_hold"
    if hold.changed:
        return "changed"
    if not box["ev"].is_set():
        return "not_settled"
    if box.get("applied"):
        return "corrected"
    meaning = box.get("anlam")
    if (not meaning or meaning.kime != "lucy" or meaning.netlestir or meaning.duzeltmeler
            or meaning.durum_degisikligi or meaning.hizli_eylem or len(meaning.hedefler) != 1):
        return "meaning"
    if not plan or plan.lane != "tool" or plan.continuing or plan.prefetch or not plan.tools:
        return "plan"
    try:
        choice = response.choices[0]
        if choice.finish_reason != "tool_calls" or (choice.message.content or "").strip():
            return "response"
        try:
            call, = choice.message.tool_calls
        except (TypeError, ValueError):
            return "response"
        name = call.function.name
        if not (call.id and name in plan.tools
                and any((d.get("function") or {}).get("name") == name for d in definitions)):
            return "schema"
        if not isinstance(json.loads(call.function.arguments), dict):
            return "schema"
        return "ok"
    except (AttributeError, IndexError, TypeError, ValueError):
        return "response"


def reusable(response, box, plan, definitions):
    """A draft has no authority. Require agreement with a settled, uncorrected, single spoken goal."""
    try:
        return reuse_reason(response, box, plan, definitions) == "ok"
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False


def decide(draft, box, plan, definitions, *, can_use_tools, deep, look_job):
    """Measure one pre-made draft; emit its decision and latency mark, return whether it is reused."""
    from core.brain_prompt import _lat_mark
    from core.turn import telemetry

    try:
        reason = reuse_reason(draft, box, plan, definitions)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        reason = "error"
    if reason == "ok" and not (can_use_tools and not deep and not look_job):
        reason = "no_tools" if not can_use_tools else ("deep" if deep else "look_job")
    reused = reason == "ok"
    telemetry.emit("voice_draft_decision", reused=reused, reason=reason)
    _lat_mark("voice_draft_used" if reused else "voice_draft_discarded")
    return reused


def stream(brain, messages, gate, cancel_event):
    """Stream normal sentences through the existing verdict. Keep a tool proposal entirely local."""
    from core.brain_prompt import _lat_mark
    from core.brain_util import _clean_dsml_leak
    from core.hands import computer_tool
    from core.turn import answer_stream, chat_escape, look_ahead, pull, speech, text_call

    hands = computer_tool.start_turn(brain, True)
    try:
        sent = list(messages)
        hands.rewrite(sent)
        request = dict(messages=sent, temperature=0.65, tools=hands.tools(brain.tool_definitions), tool_choice="auto")
    finally:
        hands.close()   # schema only, never keep a computer session attached to chat
    _lat_mark("voice_draft_start")
    _lat_mark("llm_call")
    # A provider can append a call *after* a sentence. Never voice that preamble
    # as an answer before the tool and its verification have even run.
    def stopped():
        tripped = gate.tripped   # resolve any verdict that arrived during the draft
        return ((cancel_event is not None and cancel_event.is_set()) or getattr(gate, "cancelled", False)
                or (tripped and getattr(gate, "escalate", False)
                    and look_ahead.enabled() and look_ahead.wanted(getattr(gate, "plan", None))))

    candidates = answer_stream.DraftSentences()
    response, _ = answer_stream.create(brain.client, request, candidates, cancel_event, stop=stopped)
    if response is None and not stopped() and not gate.tripped:
        # The interrupted draft has no usable proposal. Retry only if its context still applies.
        response, _ = answer_stream.create(brain.client, request)
    _lat_mark("llm_first_done")
    if stopped() or response is None:
        return "", None
    if pull.refused(response):
        return "", response
    msg = response.choices[0].message
    text = msg.content or ""
    if msg.tool_calls or text_call.written(text):
        chat_escape.mark(gate)
        return "", response
    if candidates.parts:
        for part in candidates.parts:
            if gate.tripped or (cancel_event and cancel_event.is_set()):
                break
            gate(part)
    elif text and not gate.tripped and not (cancel_event and cancel_event.is_set()):
        speech._emit_sentences(text, gate, cancel_event)
    return _clean_dsml_leak(text), response
