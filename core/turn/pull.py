"""The lean chat lane's pull hands: she looks something up in the middle of the conversation (design
`.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §2, slice 2).

Why: the lean per-turn block (`core/turn/lean_context`) carries only what matters now; the rest of what she knows (older
records, the profile's details, her outfit, her own moves, what she did while he was away, the action record) is one
look-up away. Escalating such a question to the tool lane (`need_hands`) costs a second, slow turn for a plain read, so the
chat-lane request carries a few READ-ONLY hands beside `need_hands`, and a call to one of them runs right here, inline:
the result goes back to her in the same request chain and her answer continues, spoken through the same sentence gate.

What may run inline (the dispatcher's whole rule, structural, never a word of hers):
- the name is in `PULL` (`memory_lookup`, `hatirla`, `durumum`, `defter`, `kendim`), and
- the call only READS: a tool whose registered effect class is `okuma`, or (`defter`, `kendim`: their registered class is the
  write class of her own store, one tool for several actions) one of the action values that only read (`READ_ACTIONS`;
  these mirror the executors in `core/arac/defter.py` / `kendim.py`).
Anything else she calls here (a write action, a tool the lean lane does not offer) does NOT run: she gets a plain fact back as
the call's result (that nothing was done and that `need_hands` opens her real hands) and goes on from there. No call is
dropped silently.

The call itself goes through the same gated path as every tool call (`Jarvis._execute_tool`: red line, provenance, quarantine
of outside content, the loop log), so a pull is no way around anything. The assistant call and its result are part of THIS
request chain only: they are never written to the chat history (the caller saves the final spoken text, as always).
At most `MAX_ROUNDS` rounds per turn; after them the request stays the same (tool list = cache, a tool round is in the
history) but its tool choice is closed, so she answers in words.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

from core.jarvis_log import swallowed as _swallowed
from core.turn import chat_escape

PULL = ("durumum", "defter", "hatirla", "kendim", "memory_lookup")   # fixed order: the tool list is a prompt-cache prefix
MAX_ROUNDS = 2                                                       # engineering: pulls per turn (a look, then one more)
RESULT_MAX = 9000                                                    # engineering: one result's size (the consciousness block's own cap)
READ_ACTIONS = {"defter": ("liste", "oku"), "kendim": ("liste",)}    # actions of a multi-action tool that only read

_NOT_RUN = ("YAPILMADI: bu turda yalnız bakabilirsin; bu çağrı hiçbir şeyi değiştirmedi. Bir şeyi yazmak, açmak ya da yapmak "
            "için `need_hands` çağır (aynı tur tüm araçlarınla sürer).")


# ---------------------------------------------------------------- what may run
def _action(args: dict) -> str:
    return str(args.get("eylem") or "liste").strip()


def runnable(name, args) -> bool:
    """May this call run inline in the chat lane? In `PULL` and only reads (see the module docstring); fail closed."""
    name = str(name or "").strip()
    if name not in PULL or not isinstance(args, dict):
        return False
    from core.arac import kayit

    if kayit.get(name) is None or kayit.tanim(name) is None:
        return False
    if name in READ_ACTIONS:
        return _action(args) in READ_ACTIONS[name]
    return kayit.etki_of(name, args) == "okuma"


# ---------------------------------------------------------------- the definitions she is offered
_CHAT_DEFINITIONS = {
    "defter": ("Kendi defterin: her hedefin ya da ilgin için bir sayfa. Bu turda yalnız bakabilirsin: 'liste' sayfaların "
               "adlarını, 'oku' bir sayfanın içini verir. Yazmak ya da kapatmak için `need_hands`."),
    "kendim": ("Tuttukların: Eray'ın senden istediği ve sürdüğü şeyler ile kendi kararların. Bu turda yalnız bakabilirsin: "
               "'liste' açık olanları kimlikleri ve ne zaman söylendikleriyle verir. Bırakmak ya da yeni tutmak için "
               "`need_hands`."),
}
_CHAT_ENUMS = {"defter": ["liste", "oku"], "kendim": ["liste"]}


def definitions() -> list[dict]:
    """The pull hands as chat-lane tool definitions, in `PULL` order, from the registry (a tool the registry does not offer is
    left out). `defter` / `kendim` show only their reading actions here (the dispatcher enforces it anyway)."""
    from core.arac import kayit

    out = []
    for name in PULL:
        d = kayit.tanim(name)
        if d is None:
            continue
        fn = d["function"]
        if name in _CHAT_DEFINITIONS:
            fn["description"] = _CHAT_DEFINITIONS[name]
            eylem = (fn.get("parameters") or {}).get("properties", {}).get("eylem")
            if isinstance(eylem, dict):
                eylem["enum"] = list(_CHAT_ENUMS[name])
        out.append(d)
    return out


# ---------------------------------------------------------------- calls of one response
def _field(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


class Calls:
    """The tool calls of ONE response, assembled from stream deltas. Both provider shapes: the Claude adapter hands each whole
    call in one delta (`index`, `id`, `function.name`, `function.arguments`); the OpenAI-style providers send the call in
    fragments of the same `index` (id and name in the first, the arguments in pieces). `closed`: this round's tool choice is
    closed (the pull rounds are used up). `reasoning`: a backup brain's reasoning text, kept so it can be handed back."""

    @property
    def started(self) -> bool:
        """The model has begun a look-up call in this round (the lane gate reads it: she is answering inline)."""
        return bool(self._slots)

    def __init__(self, closed: bool = False):
        self.closed = bool(closed)
        self.refused = False
        self.reasoning = ""
        self._slots: list[dict] = []
        self._index: dict = {}

    def feed(self, delta) -> None:
        """Take what one stream delta says about tool calls (and reasoning); anything else is ignored."""
        piece = _field(delta, "reasoning_content")
        if isinstance(piece, str):
            self.reasoning += piece
        calls = _field(delta, "tool_calls") or []
        if not isinstance(calls, (list, tuple)):
            calls = [calls]
        for tc in calls:
            fn = _field(tc, "function")
            idx = _field(tc, "index")
            cid = _field(tc, "id")
            name = _field(fn, "name") if fn is not None else _field(tc, "name")
            args = _field(fn, "arguments") if fn is not None else _field(tc, "arguments")
            if idx is None:   # a provider without an index: a new id starts a new call, a fragment without one continues the last
                idx = ("id", cid) if cid and (not self._slots or self._slots[-1]["id"] != cid) else (len(self._slots) - 1)
            slot = self._index.get(idx)
            if slot is None:
                slot = {"id": "", "name": "", "arguments": ""}
                self._index[idx] = slot
                self._slots.append(slot)
            if cid and not slot["id"]:
                slot["id"] = str(cid)
            if isinstance(name, str) and name and not slot["name"]:
                slot["name"] = name.strip().split(":")[0].split(".")[-1]   # "functions.x" / "x:0": format work only
            if isinstance(args, str):
                slot["arguments"] += args
            elif isinstance(args, dict):   # a provider that hands the arguments already parsed
                slot["arguments"] = json.dumps(args, ensure_ascii=False)

    def items(self) -> list[dict]:
        """The assembled calls (those with a name), each `{"id", "name", "arguments"}`; a missing id is made up so the result
        can point at its call."""
        out = []
        for n, s in enumerate(self._slots):
            if s["name"]:
                out.append({"id": s["id"] or f"call_pull_{n}", "name": s["name"], "arguments": s["arguments"]})
        return out


def message_calls(message) -> list[dict]:
    """The calls of a finished (non-stream) assistant message, in the `Calls.items` shape."""
    out = []
    for n, tc in enumerate(_field(message, "tool_calls") or []):
        fn = _field(tc, "function")
        name = _field(fn, "name") if fn is not None else _field(tc, "name")
        args = _field(fn, "arguments") if fn is not None else _field(tc, "arguments")
        if isinstance(name, str) and name:
            out.append({"id": str(_field(tc, "id") or f"call_pull_{n}"), "name": name.strip().split(":")[0].split(".")[-1],
                        "arguments": args if isinstance(args, str) else json.dumps(args or {}, ensure_ascii=False)})
    return out


def _parse(arguments: str) -> dict:
    try:
        args = json.loads(arguments or "{}")
    except (ValueError, TypeError):
        return {}
    return args if isinstance(args, dict) else {}


# ---------------------------------------------------------------- running them
def _run_one(jarvis, call: dict, question: str, view=None) -> str:
    """One call's result text: executed through the gated path when it is a pure read, a plain fact when it is not."""
    name, args = call["name"], _parse(call["arguments"])
    if not runnable(name, args):
        return _NOT_RUN
    started = time.monotonic()
    res = ""
    try:
        print(f"\nLUCY BAKIŞ > {name}")
        res = str(jarvis._execute_tool(name, args, question=question) or "")
    except Exception as error:  # noqa: BLE001 — a failing look-up is a fact for her, never a broken turn
        _swallowed()
        res = f"Araç çağrısı işlenemedi: {error}"
    finally:
        dt = time.monotonic() - started
        try:
            from core.metrics import add_tool

            add_tool(name, dt)
        except Exception:  # noqa: BLE001
            _swallowed()
        try:
            from core import tool_result
            from core.jarvis_log import log_event

            result = tool_result.classify(res, name)
            if view is not None and hasattr(view, "lookups"):
                view.lookups.append((name, result.status))
            log_event("tool", name=name, sec=round(dt, 2), len=len(res), ok=result.ok, status=result.status, pull=True)
        except Exception:  # noqa: BLE001
            _swallowed()
    from core.redline import icerik

    return icerik.kisalt(res, RESULT_MAX) or "Boş sonuç döndü."


_CLOSED = ("Bu turda arama bitti, artık araç çağrısı yok. Elindeki sonuçlarla kendi sözlerinle cevap ver. "
           "Kanıtı olan kısmı ayır. Yalnız eski sözün veya boş arama varsa olayın kendisi hâlâ belirsiz. "
           "O sözü neden söylediğini de bundan çıkaramazsın.")
_EMPTY_RETRY = "Araç çağırmadan, elindeki bilgilerle doğrudan doğal Türkçe cevap ver."
_UNABLE = "Bu sefer yanıt oluşturamadım."


def _round_messages(jarvis, text: str, calls: list[dict], question: str, reasoning: str = "",
                    *, closed=False, view=None) -> list[dict]:
    """The assistant call and its results, as the next request carries them (this request chain only, never history)."""
    assistant: dict = {"role": "assistant", "content": text or None,
                 "tool_calls": [{"id": c["id"], "type": "function",
                                 "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for c in calls]}
    if reasoning:
        assistant["reasoning_content"] = reasoning   # a thinking backup brain wants its reasoning back beside its tool call
    results = [{"role": "tool", "tool_call_id": c["id"], "content": _run_one(jarvis, c, question, view)} for c in calls]
    # If she subsequently opens the full tools, retain the actual read in its original
    # tool role and with the same wrapping. No drafts, reasoning or unexecuted proposals.
    if view is not None and hasattr(view, "lookup_messages"):
        reads = [(tc, result) for tc, result in zip(assistant["tool_calls"], results, strict=True)
                 if result["content"] != _NOT_RUN]
        if reads:
            view.lookup_messages.append({"role": "assistant", "content": None,
                                         "tool_calls": [tc for tc, _ in reads]})
            view.lookup_messages.extend(result for _, result in reads)
    if closed:
        results.append({"role": "system", "content": _CLOSED})
    return [assistant, *results]


def _note(gate, pull_calls="", pulled: int = 0) -> None:
    """Tell the sentence gate what the look-ups are doing (facts only). A gate that cannot carry attributes ignores it."""
    try:
        if pull_calls != "":
            gate.pull_calls = pull_calls
        if pulled:
            gate.pulled = int(getattr(gate, "pulled", 0) or 0) + pulled
    except (AttributeError, TypeError):
        pass


def _stopped(gate, cancel_event) -> bool:
    return bool((cancel_event is not None and cancel_event.is_set())
                or getattr(gate, "tripped", False) or getattr(gate, "cancelled", False))


def _empty_text(text) -> bool:
    return not str(text or "").strip()


def _tags_only(text) -> bool:
    try:
        from core.turn.lane import tags_only
        return tags_only(text)
    except (ImportError, TypeError, ValueError):
        _swallowed()
        return False


def _speech(text) -> bool:
    return bool(str(text or "").strip()) and not _tags_only(text)


def _said(gate) -> bool:
    try:
        return any(str(s).strip() for s in (getattr(gate, "said", None) or []))
    except TypeError:
        return False


def _has_call_shape(msg) -> bool:
    return bool(_field(msg, "tool_calls")) or bool(chat_escape.has_call(msg))


def _retry_chain(sent: list[dict]) -> list[dict]:
    return [*sent, {"role": "system", "content": _EMPTY_RETRY}]


def may_recover(gate) -> bool:
    """A delivery notice or retry needs an answerable turn, even after a late voice verdict."""
    if hasattr(gate, "settle"):
        gate.settle()
    return not _stopped(gate, None) and chat_escape.verdict(getattr(gate, "recovery_box", None), wait=0.0) == "ok"


def _say_unable(gate) -> None:
    gate(_UNABLE)


class _TypedMessage:
    def __init__(self, content: str):
        self.role = "assistant"
        self.content = content
        self.tool_calls = None
        self.reasoning_content = ""

    def model_dump(self, **_kwargs):
        return {"role": self.role, "content": self.content}


def _unable_response() -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=_TypedMessage(_UNABLE))])


def refused_choice(choice) -> bool:
    return (str(_field(choice, "finish_reason") or "").lower() in ("content_filter", "refusal")
            or bool(_field(choice, "refusal") or _field(_field(choice, "delta"), "refusal")
                    or _field(_field(choice, "message"), "refusal")))


def refused(resp) -> bool:
    """A provider's own refusal is not an empty answer to retry (checks optional metadata defensively)."""
    choices = _field(resp, "choices") or []
    choice = choices[0] if choices else None
    return refused_choice(choice) or bool(_field(resp, "refusal"))


def refusal_text(choice) -> str:
    if _field(choice, "finish_reason") == "content_filter":
        return ""
    return _field(_field(choice, "message") or _field(choice, "delta"), "content") or ""


def _typed_retry(jarvis, sent, cancelled, temperature):
    retry = jarvis.client.chat.completions.create(
        messages=_retry_chain(sent), temperature=temperature,
        **chat_escape.request_kwargs(lean=True, closed=True))
    if cancelled is not None and cancelled():
        return retry
    msg = retry.choices[0].message
    if refused(retry):
        return retry
    if _has_call_shape(msg) or _empty_text(_field(msg, "content")):
        return _unable_response()
    return retry


def _continue_lookup(sent, view, idx):
    """An already needed follow-up can use the latest reading without redoing the read."""
    if view is None or view.settled or idx is None:
        return
    from core.brain_prompt import _put_dynamic, _set_effort
    from core.turn import effort

    _put_dynamic(sent, idx, view.sync("lookup"))
    level = effort.rethink(view.meaning, sent[idx].get(effort.MARK, "low"))
    if level:
        _set_effort(sent, idx, level)


# ---------------------------------------------------------------- the spoken turn
def stream(jarvis, messages, gate, cancel_event=None, question: str = "") -> str:
    """The lean chat lane's spoken stream with its pull rounds: `Jarvis._stream_completion` once per round (the same sentence
    gate every time, so what was spoken before a pull stands and the continuation is voiced through the same gate). Returns
    the whole answer text (every round's words, in order). `messages` is never changed (the turn's list is indexed elsewhere);
    the pull messages live only in the chain this function builds."""
    sent = list(messages)
    texts: list[str] = []
    for rnd in range(MAX_ROUNDS + 1):
        calls = Calls(closed=rnd >= MAX_ROUNDS)
        _note(gate, pull_calls=calls)   # the lane gate sees a look-up begin (a late verdict must not cut it, core/turn/verdict.py)
        text = jarvis._stream_completion(sent, gate, cancel_event, pull=calls) or ""
        texts.append(text)
        if calls.refused:
            gate.refused = True
            break
        todo = calls.items()
        # her hands (`need_hands`) win over a look-up: the turn goes on in the tool lane, which has every hand
        if (not todo or calls.closed or _stopped(gate, cancel_event) or chat_escape.requested(gate)
                or any(c["name"] == chat_escape.NAME for c in todo)):
            if (not todo and not calls.started and _empty_text(text)
                    and not _stopped(gate, cancel_event) and not chat_escape.requested(gate)
                    and not _said(gate) and not any(_speech(t) for t in texts[:-1])
                    and may_recover(gate) and not _stopped(gate, cancel_event)):
                retry_calls = Calls(closed=True)
                _note(gate, pull_calls=retry_calls)
                retry_text = jarvis._stream_completion(_retry_chain(sent), gate, cancel_event, pull=retry_calls) or ""
                if chat_escape.requested(gate):
                    gate.hands_requested = False
                texts[-1] = retry_text
                if (_empty_text(retry_text) and not retry_calls.refused and not _stopped(gate, cancel_event)
                        and not chat_escape.requested(gate)):
                    _say_unable(gate)
                    texts[-1] = _UNABLE
            break
        _note(gate, pulled=len(todo))
        sent = sent + _round_messages(jarvis, texts[-1], todo, question, calls.reasoning,
                                      closed=rnd + 1 >= MAX_ROUNDS, view=getattr(gate, "view", None))
        _continue_lookup(sent, getattr(gate, "view", None), getattr(gate, "dynamic_index", None))
    _note(gate, pull_calls=None)
    return " ".join(t.strip() for t in texts if t and t.strip()) if len(texts) > 1 else texts[0]


# ---------------------------------------------------------------- the typed turn
def typed(jarvis, messages, first_resp, cancelled=None, question: str = "", temperature: float = 0.75, *, view=None, idx=None):
    """The typed / API chat turn's counterpart of `stream`: `first_resp` is the first (non-stream) response; while her message
    holds pull calls (and not `need_hands`), run them and ask again, at most `MAX_ROUNDS` times. Returns the last response
    (what the caller treats as the turn's one chat call)."""
    resp, sent = first_resp, list(messages)
    for rnd in range(MAX_ROUNDS + 1):
        msg = resp.choices[0].message
        todo = message_calls(msg)
        cancelled_now = cancelled is not None and cancelled()
        if chat_escape.has_call(msg) or cancelled_now:
            return resp
        if refused(resp):
            return resp
        content = _field(msg, "content") or ""
        if not todo:
            if _empty_text(content) and not _has_call_shape(msg):
                return _typed_retry(jarvis, sent, cancelled, temperature)
            return resp
        if rnd >= MAX_ROUNDS:
            return resp
        sent = sent + _round_messages(jarvis, _field(msg, "content") or "", todo, question,
                                      str(_field(msg, "reasoning_content") or ""), closed=rnd + 1 >= MAX_ROUNDS, view=view)
        if cancelled is not None and cancelled():
            return resp
        _continue_lookup(sent, view, idx)
        resp = jarvis.client.chat.completions.create(
            messages=sent, temperature=temperature, **chat_escape.request_kwargs(lean=True, closed=rnd + 1 >= MAX_ROUNDS))
    return resp
