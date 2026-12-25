"""A tool-lane round heard while it is written (2026-12-16, "fişek gibi").

Voice turns used to hear the tool lane's final answer only after the whole reply and the whole turn, voiced as one clip by
the dialog loop: first sound 0.4-2.4 s (median 0.86 s) after the answer existed, against 0.63 s for a chat sentence
(Eray's 12-12 latency record). Here a tool-loop round streams; each sentence goes to the speaker the moment it is
complete, with the chat stream's split and cleaning (`_SENTENCE_SPLIT_RE`, `_clean_dsml_leak`, words before a call
written as text stand, nothing after it).

The brain asks for a voiced round only where nothing needs the whole text first (`brain._ask_impl`): a voice turn, a tool
already ran this turn (the claim guard never reviews such an answer), and the critic gate would not hold the answer for
its verdict (`_critic_gate(..., peek=True)`). Everything else keeps the plain call. A round whose text turns out to be a
preamble to tool calls was heard as a status line (as `on_progress` said it before); the dialog loop closes that stream
when the tool starts.

`create` returns the same response shape as the plain call (`choices[0].message` with `content`, `tool_calls`,
`model_dump`), so the loop reads both the same way. Engineering only: no word of hers decides anything here.
"""
from __future__ import annotations

from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed


class DraftSentences:
    """Collect complete sentences locally while a draft's tool calls are still unknown."""

    def __init__(self):
        self.parts: list[str] = []

    def __call__(self, part: str) -> bool:
        self.parts.append(part)
        return False   # no sentence reached the speaker


def create(client: Any, request: dict, sink: Callable[[str], Any] | None = None, cancel_event=None,
           stop: Callable[[], bool] | None = None) -> tuple[Any, list]:
    """Return the response and delivered sentences. A plain call has no sink. A draft returns no response when interrupted
    or incomplete, so its caller can check the current verdict before retrying. `stop` ends reading like cancellation."""
    if sink is None:
        return client.chat.completions.create(**request), []
    stream = client.chat.completions.create(**request, stream=True)
    if hasattr(stream, "choices"):   # a client that answers whole (test doubles, a provider without streams)
        return stream, []
    voice = _Voice(sink)

    def halted() -> bool:
        return bool((cancel_event is not None and cancel_event.is_set()) or (stop is not None and stop()))

    try:
        resp, finished, was_halted = _consume(stream, voice, halted)
    finally:
        _close(stream)
    if isinstance(sink, DraftSentences):
        complete = finished and not was_halted
        if not complete or resp.choices[0].finish_reason == "content_filter":
            sink.parts.clear()
        return (resp if complete else None), []
    if finished or was_halted:
        return resp, voice.said
    # The stream broke before its end (the gateway does not retry a stream that already gave words): the plain call keeps
    # the round whole, else a half reply would read as her final answer and a lost tool call as a job left undone.
    _note(f"akış yarıda kesildi ({len(voice.said)} cümle söylenmişti): tur akışsız yeniden istendi")
    if not voice.said:
        return client.chat.completions.create(**request), []
    return _go_on(client, request, voice)


def _go_on(client: Any, request: dict, voice: "_Voice") -> tuple[Any, list]:
    """A broken stream after some sentences were heard: the retry knows what Eray already heard and writes only the rest,
    and only the rest is said (review 12-16: the whole answer was heard a second time). A sentence it repeats anyway is
    not said again; the round's text is what was heard plus the rest."""
    from core.brain import _SENTENCE_SPLIT_RE
    from core.brain_util import _clean_dsml_leak, tool_markup_start

    heard = " ".join(voice.said)
    note = {"role": "system", "content": (
        f"[AKIŞ KESİLDİ] Bu cevabının şu kısmını Eray zaten duydu: «{heard}». Onu tekrar yazma; kaldığın yerden "
        "devam et (araç gerekiyorsa çağır).")}
    resp = client.chat.completions.create(**dict(request, messages=list(request["messages"]) + [note]))
    from core.turn.pull import refused
    if refused(resp):
        return resp, voice.said
    msg = resp.choices[0].message
    before = set(voice.said)
    new = " ".join(p.strip() for p in _SENTENCE_SPLIT_RE.split(msg.content or "")
                   if p.strip() and _clean_dsml_leak(p) not in before)   # a sentence it repeats anyway is not said again
    cut = tool_markup_start(new)
    for part in _SENTENCE_SPLIT_RE.split(new[:cut] if cut >= 0 else new):
        voice.say(part)
    msg.content = f"{heard} {new}".strip()
    return resp, voice.said


class _Voice:
    """What a round said aloud: sentence by sentence to the sink, cleaned, under the voice's runaway fuse."""

    def __init__(self, sink: Callable[[str], Any]):
        self.sink, self.open, self.size = sink, True, 0
        self.said: list[str] = []

    def say(self, part: str) -> None:
        from core.brain import _SES_KACAK_SINIRI
        from core.brain_util import _clean_dsml_leak

        clean = _clean_dsml_leak(part)
        if not clean or not self.open:
            return
        if self.size + len(clean) > _SES_KACAK_SINIRI:   # the voice's runaway fuse (as `_voice_short`): text stays, voice stops
            self.open = False
            return
        self.size += len(clean)
        if self.sink(clean) is not False:
            self.said.append(clean)


def _consume(stream, voice: _Voice, halted: Callable[[], bool]) -> tuple[Any, bool, bool]:
    from core.turn.pull import refused_choice
    from core.brain import _PARTIAL_DSML_TAIL_RE, _SENTENCE_SPLIT_RE
    from core.brain_util import tool_markup_start

    text: list[str] = []
    reasoning: list[str] = []
    calls: dict[int, dict] = {}
    finish = None
    meta = {"id": "chatcmpl-stream", "model": "", "created": 0}
    buf = ""
    stopped = False

    for chunk in stream:
        if halted():
            stopped = True
            break   # stopped (cancel / ESC): the loop ends the turn right after; nothing more is read or said
        meta.update({k: getattr(chunk, k) for k in ("id", "model", "created") if getattr(chunk, k, None)})
        if not chunk.choices:
            continue
        choice = chunk.choices[0]
        if refused_choice(choice):
            finish, buf = "content_filter", ""
            calls.clear()
            break
        finish = getattr(choice, "finish_reason", None) or finish
        delta = getattr(choice, "delta", None)
        if delta is None:
            continue
        for tc in getattr(delta, "tool_calls", None) or ():
            _add_call(calls, tc)
        rc = getattr(delta, "reasoning_content", None)
        if rc:
            reasoning.append(rc)
        piece = getattr(delta, "content", None) or ""
        if not piece:
            continue
        text.append(piece)
        if not voice.open:
            continue
        buf += piece
        cut = tool_markup_start(buf)
        if cut >= 0:   # a call written as text: the words before it stand, nothing of the markup or after is said
            for part in _SENTENCE_SPLIT_RE.split(buf[:cut]):
                voice.say(part)
            buf, voice.open = "", False
            continue
        if _PARTIAL_DSML_TAIL_RE.search(buf):
            continue
        parts = _SENTENCE_SPLIT_RE.split(buf)
        for part in parts[:-1]:
            voice.say(part)
        buf = parts[-1]
    if buf and finish is not None and not stopped:
        voice.say(buf)   # the last sentence of a whole reply (a stream that broke off never says its half sentence)
    content = "" if finish == "content_filter" else "".join(text)   # a refusal has no words (as the plain call)
    message: dict = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
    if reasoning:
        message["reasoning_content"] = "".join(reasoning)   # providers that think aloud want it back with the calls
    return _completion(meta, message, finish), finish is not None, stopped


def _add_call(calls: dict, tc) -> None:
    """Tool-call deltas by index: Claude's adapter gives each call whole; OpenAI-style streams give the name first and the
    arguments in pieces."""
    idx = getattr(tc, "index", None)
    idx = len(calls) if idx is None else int(idx)
    cur = calls.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
    if getattr(tc, "id", None):
        cur["id"] = tc.id
    fn = getattr(tc, "function", None)
    if fn is not None:
        if getattr(fn, "name", None):
            cur["function"]["name"] = fn.name
        if getattr(fn, "arguments", None):
            cur["function"]["arguments"] += fn.arguments


_FINISHES = ("stop", "length", "tool_calls", "content_filter", "function_call")


def _completion(meta: dict, message: dict, finish) -> Any:
    from openai.types.chat import ChatCompletion

    if finish not in _FINISHES:   # the schema's values only (a provider's own word would fail validation)
        finish = "tool_calls" if message.get("tool_calls") else "stop"
    return ChatCompletion.model_validate({
        "id": meta["id"] or "chatcmpl-stream", "object": "chat.completion", "created": int(meta["created"] or 0),
        "model": meta["model"] or "", "choices": [{"index": 0, "finish_reason": finish, "message": message}],
    })


def _close(stream) -> None:
    fn = getattr(stream, "close", None)
    if callable(fn):
        try:
            fn()
        except Exception:  # noqa: BLE001 - closing a finished stream never breaks the turn
            _swallowed()


def _note(msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log("warning", "ses_akisi", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()
