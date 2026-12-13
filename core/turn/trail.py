"""Her own trail (CLAIM_AUDIT cause 4): what her hands did in a turn, kept next to her reply.

Only her final text used to be saved, so the next turn knew WHAT SHE SAID but not what she DID: a correct, verified job
was "corrected" into "I did not do it" (two real cases). The trail is a compact FACT record (tool, status from
`core/tool_result`, one short evidence line) stored in a side table (`memory.database.save_trail`, keyed by the reply's
row) and shown only in the model's chat history, as her own record: not a request, not an order (ADR-073: code senses,
she decides what it means). Everything else that reads her rows (repeat, question check, voice, memory) sees pure speech.

Outside content (provenance, `core/turn/provenance.py`): a later turn starts with a clean box, so text repeated into
history would lose its taint. An evidence line is therefore cut ONLY from the result of a tool whose class is her own
local work (`core.redline.icerik.not_edilir` is False: the project's own "this output is not outside data" rule), that is
not wrapped as outside data, not a source tool, in a turn whose box read no outside content. Anything else keeps tool name
+ status only. Secrets go through `core.secret_filter.redact`. All numbers below are engineering caps, not behaviour.
"""
from __future__ import annotations

import threading

MAX_CALLS = 10          # engineering: newest calls kept in one trail
EVIDENCE_CHARS = 100    # engineering: one evidence line
MAX_CHARS = 700         # engineering: whole trail (about 200 tokens)
# "O cevabımın" (not "Bu turun", until 2026-12-13): in history this sits under an EARLIER reply; "bu tur" clashed with the
# chat lane's "nothing done in this reply" fact and read as "nothing was done" (core/brain_context.PAST_WORK_FACT).
HEAD = "(O cevabımın iş kaydı: o turda araçlarımın döndürdüğü olgular, yeni bir istek değil. "

_LOCAL = threading.local()


def note_inner(round_calls) -> None:
    """The recovery (inner) turn of the same ask ran these calls: they belong to the outer turn's trail
    (`brain_agent._verify_and_recover` runs `_ask_impl(skip_critic=True)` in the same thread)."""
    lst = getattr(_LOCAL, "inner", None)
    if lst is None:
        lst = _LOCAL.inner = []
    lst.extend(round_calls or ())


def peek_inner() -> list:
    return list(getattr(_LOCAL, "inner", None) or ())


def take_inner() -> list:
    lst = list(getattr(_LOCAL, "inner", None) or ())
    _LOCAL.inner = []
    return lst


def _evidence_allowed(name: str, args, text: str) -> bool:
    try:
        from core.brain_policy import UNTRUSTED_SOURCE_TOOLS
        from core.redline import effects, icerik
        from core.turn import provenance
        from core import tool_result

        if name in UNTRUSTED_SOURCE_TOOLS or tool_result.unwrap(text) != str(text or ""):   # source tool / wrapped data
            return False
        if provenance.box() is None or provenance.seen():                                    # unknown or dirty turn
            return False
        return not icerik.not_edilir(effects.of(name, args if isinstance(args, dict) else {}))
    except Exception:  # noqa: BLE001 — any doubt: tool name + status only
        return False


def _evidence(text: str) -> str:
    from core import secret_filter, tool_result

    for line in str(tool_result.unwrap(text) or "").splitlines():
        line = " ".join(line.split())
        if line:
            line = secret_filter.redact(line).replace("«", "").replace("»", "")
            return line if len(line) <= EVIDENCE_CHARS else line[:EVIDENCE_CHARS - 1].rstrip() + "…"
    return ""


def build(calls) -> str:
    """`calls`: [(name, args, result_text)] of the turn -> "move_path: ok «8 dosya …»; keep_move: ok" ("" = no call)."""
    from core import tool_result

    items: list[str] = []
    for name, args, text in calls or ():
        name = str(name or "").strip()
        if not name:
            continue
        text = str(text or "")
        entry = f"{name}: {tool_result.classify(text, name).status}"
        ev = _evidence(text) if _evidence_allowed(name, args, text) else ""
        if ev:
            entry += f" «{ev}»"
        items.append(entry)
    if not items:
        return ""
    packed: list[list] = []   # consecutive identical entries -> "x ×N": [entry, count]
    for it in items:
        if packed and packed[-1][0] == it:
            packed[-1][1] += 1
        else:
            packed.append([it, 1])
    kept: list[str] = []
    covered = size = 0
    for entry, n in reversed(packed[-MAX_CALLS:]):
        part = entry if n == 1 else f"{entry} ×{n}"
        if kept and size + len(part) + 2 > MAX_CHARS:
            break
        kept.append(part)
        covered += n
        size += len(part) + 2
    kept.reverse()
    older = len(items) - covered
    return (f"(daha önceki {older} çağrı kayıtta yok); " if older > 0 else "") + "; ".join(kept)


def record(message_id, calls) -> str:
    """After the reply row is saved: store the turn's trail (own calls + the recovery turn's). Returns the trail."""
    own = list(calls or ()) + take_inner()
    try:
        trail = build(own)
        if trail and isinstance(message_id, int) and not isinstance(message_id, bool):
            from memory.database import save_trail

            save_trail(message_id, trail)
        return trail
    except Exception:  # noqa: BLE001 — a missing trail never costs the turn
        return ""


def for_context(content: str, trail: str) -> str:
    """Her reply as the model sees it in history, with her own record after it."""
    t = " ".join(str(trail or "").split())
    return f"{content}\n{HEAD}{t})" if t else content
