"""A tool round may carry several calls: the hard limit for a chain of changing steps (work eval 2026-12-15).

In a mixed round, adjacent independent reads share a pool. Changes run one by one, on the turn thread. A changing step
that follows a step of the same round which did not complete (error, refused, blocked, timed out, unverified) does not run: a
delete after a failed copy, a move into a folder that was not made. It comes back to her as a plain "YAPILMADI" fact and she
decides what to do; look-ups are never held back. Code does not decide what she chains (ADR-073).

Measured (work eval, 14 turns, backup brain): telling her in the prompt that she may chain steps did NOT cut rounds in a
way the bench could see (2 runs with / 2 without: rounds 41 / 37 vs 38 / 40, run-to-run spread larger than that), so no
prompt line was added (lean prompt rule: a new block needs a measured win). `skip_text` is the limit the sequential loop
applies before each call.
"""
from __future__ import annotations

HALT = frozenset({"error", "denied", "blocked", "timeout", "unverified", "deferred"})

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


def legacy_parallel(batch, arguments, jarvis, redline_on) -> bool:
    """The pre-redline group path: several calls all free to run without approval while the redline is off."""
    return (len(batch) > 1 and not redline_on()
            and all(not jarvis._needs_approval(tc.function.name, args) for tc, args in zip(batch, arguments)))


def legacy_results(batch, arguments, run, jarvis):
    """Run an approved parallel batch: external reads first, then risky calls; results keep the model's order."""
    from concurrent.futures import ThreadPoolExecutor

    from core.brain_policy import RISKY_AFTER_UNTRUSTED, UNTRUSTED_SOURCE_TOOLS
    from core.turn import lane

    reads = [tc for tc in batch if tc.function.name in UNTRUSTED_SOURCE_TOOLS]
    rest = [tc for tc in batch if tc.function.name not in UNTRUSTED_SOURCE_TOOLS]
    waves = ([reads, rest] if reads and any(tc.function.name in RISKY_AFTER_UNTRUSTED for tc in rest)
             else [batch])
    pooled, by_tc = lane.pooled(run, jarvis), {}   # tur kimliği havuzda
    with ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
        for wave in waves:
            by_tc.update(zip(map(id, wave), pool.map(pooled, wave)))
    return (by_tc[id(tc)] for tc in batch)


def mixed_results(batch, arguments, run, jarvis):
    """Yield one ordered (call id, result) per call. No work crosses a write, approval or unknown effect.

    The pool inherits the turn and its shared provenance. Finish each group before evaluating the next
    action, so it sees everything the previous reads learned. Only create workers for adjacent free reads.
    """
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack

    from core.turn import lane
    from core.turn import telemetry

    done, start = [], 0
    pool = None
    with ExitStack() as stack:
        while start < len(batch):
            stop = start
            while stop < len(batch):
                name = batch[stop].function.name
                args = arguments[stop]
                if not _reads(name, args) or jarvis._needs_approval(name, args):
                    break
                stop += 1
            if stop - start >= 2:
                if pool is None:
                    pool = stack.enter_context(ThreadPoolExecutor(max_workers=min(4, len(batch))))
                group = batch[start:stop]
                results = list(pool.map(lane.pooled(run, jarvis), group))
                for tc, result in zip(group, results):
                    done.append((tc.function.name, result[1]))
                    yield result
                start = stop
                continue
            tc = batch[start]
            name = tc.function.name
            skip = skip_text(done, name, arguments[start])
            if skip:
                call_hash = telemetry.tool_hash(name, arguments[start])
                telemetry.emit("tool_skipped", tool=name, tool_hash=call_hash, call_hash=call_hash,
                               reason="halt", status="skipped")
                telemetry.count("skipped")
            result = (tc.id, skip) if skip else run(tc)
            done.append((name, result[1]))
            yield result
            start += 1
