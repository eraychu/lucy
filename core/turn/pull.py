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
def _run_one(jarvis, call: dict, question: str) -> str:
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
            from core.jarvis_log import log_event

            log_event("tool", name=name, sec=round(dt, 2), len=len(res), ok=True, preview=" ".join(res.split())[:140], pull=True)
        except Exception:  # noqa: BLE001
            _swallowed()
    from core.redline import icerik

    return icerik.kisalt(res, RESULT_MAX) or "Boş sonuç döndü."


_CLOSED = ("Bu turda arama bitti, artık araç çağrısı yok. Şimdi elindeki sonuçlarla kendi sözlerinle cevap ver. "
           "Aramada çıkmaması olayın yaşanmadığını göstermez. Eksik kalan kısmı açık bırak.")


def _round_messages(jarvis, text: str, calls: list[dict], question: str, reasoning: str = "",
                    *, closed=False) -> list[dict]:
    """The assistant call and its results, as the next request carries them (this request chain only, never history)."""
    assistant = {"role": "assistant", "content": text or None,
                 "tool_calls": [{"id": c["id"], "type": "function",
                                 "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for c in calls]}
    if reasoning:
        assistant["reasoning_content"] = reasoning   # a thinking backup brain wants its reasoning back beside its tool call
    results = [{"role": "tool", "tool_call_id": c["id"], "content": _run_one(jarvis, c, question)} for c in calls]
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
    return bool((cancel_event is not None and cancel_event.is_set()) or getattr(gate, "tripped", False))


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
        texts.append(jarvis._stream_completion(sent, gate, cancel_event, pull=calls) or "")
        todo = calls.items()
        # her hands (`need_hands`) win over a look-up: the turn goes on in the tool lane, which has every hand
        if (not todo or calls.closed or _stopped(gate, cancel_event) or chat_escape.requested(gate)
                or any(c["name"] == chat_escape.NAME for c in todo)):
            break
        _note(gate, pulled=len(todo))
        sent = sent + _round_messages(jarvis, texts[-1], todo, question, calls.reasoning,
                                      closed=rnd + 1 >= MAX_ROUNDS)
    _note(gate, pull_calls=None)
    return " ".join(t.strip() for t in texts if t and t.strip()) if len(texts) > 1 else texts[0]


# ---------------------------------------------------------------- the typed turn
def typed(jarvis, messages, first_resp, cancelled=None, question: str = "", temperature: float = 0.75):
    """The typed / API chat turn's counterpart of `stream`: `first_resp` is the first (non-stream) response; while her message
    holds pull calls (and not `need_hands`), run them and ask again, at most `MAX_ROUNDS` times. Returns the last response
    (what the caller treats as the turn's one chat call)."""
    resp, sent = first_resp, list(messages)
    for rnd in range(MAX_ROUNDS):
        msg = resp.choices[0].message
        todo = message_calls(msg)
        if not todo or chat_escape.has_call(msg) or (cancelled is not None and cancelled()):
            return resp
        sent = sent + _round_messages(jarvis, _field(msg, "content") or "", todo, question,
                                      str(_field(msg, "reasoning_content") or ""), closed=rnd + 1 >= MAX_ROUNDS)
        resp = jarvis.client.chat.completions.create(
            messages=sent, temperature=temperature, **chat_escape.request_kwargs(lean=True, closed=rnd + 1 >= MAX_ROUNDS))
    return resp
