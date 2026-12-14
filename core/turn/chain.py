"""A tool round may carry several calls: the hard limit for a chain of changing steps (work eval 2026-12-15).

The loop already runs a round's calls in the order she wrote them whenever one of them changes something
(`brain_exec._paralel_serbest`: only pure reads run together). What was missing is a limit for such a chain: a CHANGING step
that follows a step of the same round which did not complete (error, refused, blocked, timed out, unverified) does not run: a
delete after a failed copy, a move into a folder that was not made. It comes back to her as a plain "YAPILMADI" fact and she
decides what to do; look-ups are never held back. Code does not decide what she chains (ADR-073).

Measured (work eval, 14 turns, backup brain): telling her in the prompt that she may chain steps did NOT cut rounds in a
way the bench could see (2 runs with / 2 without: rounds 41 / 37 vs 38 / 40, run-to-run spread larger than that), so no
prompt line was added (lean prompt rule: a new block needs a measured win). `skip_text` is the limit the sequential loop
applies before each call.
"""
from __future__ import annotations

HALT = frozenset({"error", "denied", "blocked", "timeout", "unverified"})   # `tool_result` statuses that break a chain

NOT_RUN_HEAD = "YAPILMADI — bu çağrı çalıştırılmadı"   # the effort ladder does not count such a step as a failed approach
NOT_RUN = (NOT_RUN_HEAD + ": aynı turdaki önceki adım ({prev}) tamamlanamadı ({status}); bu adım "
           "ona bağlı olabilir. Önce onu gör ve düzelt, sonra bunu yeniden çağır.")


def _reads(name, args) -> bool:
    """A pure look-up (registered effect class `okuma`): never held back by an earlier failure. Unknown tools are not reads."""
    try:
        from core.redline import effects

        return effects.of(str(name or ""), args if isinstance(args, dict) else {}) == "okuma"
    except (ImportError, AttributeError, TypeError, ValueError):
        return False


def failed_before(done: list) -> tuple[str, str] | None:
    """(tool, status) of the first call in `done` ([(name, result text)] of this round so far) that broke the chain, else None."""
    from core import tool_result

    for name, text in done:
        status = tool_result.classify(str(text or ""), str(name or "")).status
        if status in HALT:
            return str(name), str(status)
    return None


def skip_text(done: list, name, args) -> str | None:
    """The result to hand back INSTEAD of running `name`: it changes something and an earlier call of the same round failed.
    None = run it (nothing failed before, or it is a pure look-up)."""
    if not done or _reads(name, args):
        return None
    broken = failed_before(done)
    return NOT_RUN.format(prev=broken[0], status=broken[1]) if broken else None
