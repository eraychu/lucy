"""Small dispatch observer for tool effect evidence.

Never retries, probes disk or trusts result text. It wraps one real dispatch,
emits allowlisted telemetry and derives effect_status only from an in-dispatch
contextvar marker set by the executing tool after an actual verified readback. Unknown or missing evidence stays unverified; read-only
tools are not_applicable via chain._reads.
"""
from __future__ import annotations

import contextlib
import contextvars
import time
import threading
import unicodedata

VERIFIED = "verified"
UNVERIFIED = "unverified"
NOT_APPLICABLE = "not_applicable"


def _norm_target(value) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Mn", "Cf"))
    return " ".join(text.split())


_NO_EFFECT_PREFIXES = ("Değişiklik yok:",)


class TurnEvidence:
    """One turn's observed effects. Tool text can signal uncertainty but never attest a write."""
    def __init__(self):
        self.uncertain = threading.Event()
        self.missing = threading.Event()
        self.verified = []
        self._lock = threading.Lock()
        self._live_started = False
        self._missing_result = ""
        self._unsafe_click_targets: set[str] = set()

    def admit(self, name, args):
        args = args if isinstance(args, dict) else {}
        if name == "click_ui_element":
            target = _norm_target(args.get("target_name"))
            if target:
                with self._lock:
                    if target in self._unsafe_click_targets:
                        return False
        if name != "live_control" or str(args.get("action")).strip().lower() != "run":
            return True
        with self._lock:
            if self._live_started:
                return False
            self._live_started = True
        return True

    def observe(self, name, args, evidence, result):
        from core import tool_result

        if verified_for(evidence, name):
            self.verified.append(name)
            return
        args = args if isinstance(args, dict) else {}
        if tool_result.pending_click(name, result):
            target = _norm_target(args.get("target_name"))
            if target:
                with self._lock:
                    self._unsafe_click_targets.add(target)
            return
        result_text = tool_result.unwrap(result).lstrip()
        if name in ("write_file", "edit_file") and result_text.startswith(_NO_EFFECT_PREFIXES):
            # The local tool proved that it skipped the write because the target already
            # contained the requested content. There is no physical effect to read back.
            return
        live = name == "live_control" and str(args.get("action")).strip().lower() == "run"
        guarded = name in ("type_into_ui_element", "click_ui_element", "edit_file",
                           "write_file", "browser_type", "browser_click")
        if live or (guarded and tool_result.unwrap(result).lstrip().startswith(("DOĞRULANAMADI", "TARAYICI ZAMAN AŞIMI"))):
            self._missing_result = ("Hedef alandaki son değeri" if name in ("type_into_ui_element", "browser_type")
                                    else "Dosyanın son içeriğini" if name in ("write_file", "edit_file")
                                    else "Hedefte beklenen değişikliği")
            self.uncertain.set()
        if name in ("write_file", "edit_file") and evidence.dispatched:
            if tool_result.classify(str(result or ""), name).status == "ok":
                self.missing.set()
                self._missing_result = "Dosyanın son içeriğini"
                self.uncertain.set()

    def uncertainty_message(self):
        return f"{self._missing_result} doğrulayamadım. Burada durdum."

    def learning_result(self, calls, accepted):
        from core.turn.chain import _reads

        effects = [n for n, args, _ in calls if not _reads(n, args)]
        if not effects or not set(effects) <= {"write_file", "edit_file", "type_into_ui_element"}:
            return None
        if self.missing.is_set():
            return None
        if self.uncertain.is_set():
            return False
        if accepted and effects == self.verified and not self.missing.is_set():
            return True
        return None


class _Evidence:
    __slots__ = ("tool", "verified", "dispatched")

    def __init__(self) -> None:
        self.tool = ""
        self.verified = False
        self.dispatched = False


_EVIDENCE = contextvars.ContextVar("lucy_effect_evidence", default=None)


def mark_verified(tool: str) -> None:
    """Set evidence ONLY after a real successful readback."""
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
    if marker is not None and marker.tool == str(name or "") and marker.tool in (
            "write_file", "edit_file", "make_qr", "type_into_ui_element", "live_control"):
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
