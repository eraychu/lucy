"""Small dispatch observer for tool effect evidence.

Never retries, probes disk or trusts result text. It wraps one real dispatch,
emits allowlisted telemetry and derives effect_status only from an in-dispatch
contextvar marker that tools.local sets after an actual verified readback
(write_file/edit_file). Unknown or missing evidence stays unverified; read-only
tools are not_applicable via chain._reads.
"""
from __future__ import annotations

import contextlib
import contextvars
import time

VERIFIED = "verified"
UNVERIFIED = "unverified"
NOT_APPLICABLE = "not_applicable"


class _Evidence:
    __slots__ = ("tool", "verified", "dispatched")

    def __init__(self) -> None:
        self.tool = ""
        self.verified = False
        self.dispatched = False


_EVIDENCE = contextvars.ContextVar("lucy_effect_evidence", default=None)


def mark_verified(tool: str) -> None:
    """Set evidence ONLY after a real successful readback in tools.local."""
    marker = _EVIDENCE.get()
    if marker is not None:
        marker.tool = str(tool or "")


@contextlib.contextmanager
def per_call():
    """Yield one mutable evidence box for the tool call(s) dispatched in this scope."""
    evidence = _Evidence()
    token = _EVIDENCE.set(evidence)
    try:
        yield evidence
    finally:
        _EVIDENCE.reset(token)


def verified_for(evidence, tool: str) -> bool:
    """True when this per-call scope observed a real matching readback verification."""
    return bool(evidence is not None and evidence.verified and evidence.tool == str(tool or ""))


def note_skipped(name, args, reason: str) -> None:
    """Record a call that ended before dispatch (stale/cancel/esc) without touching tools."""
    with contextlib.suppress(Exception):
        from core.turn import telemetry

        call_hash = telemetry.tool_hash(name, args if isinstance(args, dict) else {})
        telemetry.count("skipped")
        telemetry.emit("tool_skipped", tool=name, tool_hash=call_hash, call_hash=call_hash,
                       reason=str(reason or ""), status="skipped")


def _effect(name, args, marker):
    from core.turn import chain

    if chain._reads(name, args):
        return NOT_APPLICABLE, "read_only"
    if marker is not None and marker.tool == str(name or "") and marker.tool in ("write_file", "edit_file"):
        return VERIFIED, "readback_verified"
    return UNVERIFIED, "no_evidence"


def dispatch(dispatch_tool, name, args, question=""):
    """Run one tool dispatch unchanged and observe it (no retry, no extra IO)."""
    from core import tool_result
    from core.turn import telemetry

    call_hash = telemetry.tool_hash(name, args)
    telemetry.count("attempted")
    telemetry.emit("tool_dispatch", tool=name, tool_hash=call_hash, call_hash=call_hash)
    outer = _EVIDENCE.get()
    marker = _Evidence()
    token = _EVIDENCE.set(marker)
    t0 = time.monotonic()
    result = None
    returned = False
    try:
        result = dispatch_tool(name, args, question)
        returned = True
        return result
    finally:
        with contextlib.suppress(Exception):
            status = tool_result.classify(result, name).status if returned else "error"
            failed = (not returned) or status != "ok"
            effect_status, effect_reason = _effect(name, args, marker)
            duration_ms = (time.monotonic() - t0) * 1000.0
            if outer is not None:
                outer.dispatched = True
                if effect_status == VERIFIED:
                    outer.tool = str(name or "")
                    outer.verified = True
            if returned:
                telemetry.count("returned")
            if failed:
                telemetry.count("failed")
            bucket = {
                VERIFIED: "effect_verified",
                NOT_APPLICABLE: "not_applicable",
            }.get(effect_status, "effect_unverified")
            telemetry.count(bucket)
            telemetry.emit(
                "tool_result",
                tool=name,
                tool_hash=call_hash,
                call_hash=call_hash,
                duration_ms=duration_ms,
                status=status,
                returned=returned,
                failed=failed,
                effect_status=effect_status,
                effect_reason=effect_reason,
            )
        _EVIDENCE.reset(token)
