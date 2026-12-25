"""The dynamic view of one utterance, shared by chat, lookups and the tool loop."""
from __future__ import annotations

import time

from core.turn import telemetry
from core.understanding import turn_facts


def _offsets(box):
    start = box.get("started_at")
    if not isinstance(start, (float, int)):
        return {}
    return {key: (box[stamp] - start) * 1000
            for key, stamp in (("understanding_ms", "understood_at"), ("feelings_checked_ms", "feelings_checked_at"),
                               ("settled_ms", "settled_at")) if isinstance(box.get(stamp), (float, int))}


def sentence_sink(sink, box, mark):
    """Measure the callback boundary only. A callback is not a playback receipt."""
    started = (box or {}).get("started_at") or time.monotonic()
    count = 0

    def handoff(sentence):
        nonlocal count
        mark("first_sentence")
        elapsed = (time.monotonic() - started) * 1000
        result = sink(sentence)
        count += 1
        telemetry.emit("sentence_handoff", index=count, handoff_ms=elapsed, phase="callback", accepted=result is not False)
        return result

    probe = getattr(sink, "gate_probe", None)
    if callable(probe):
        handoff.gate_probe = probe
    return handoff


class ReplyContext:
    """Re-read a provisional view only on the transition to a settled understanding.

    The box publishes its event *after* controls and affect have been checked.
    Keep the dynamic list itself alive: later tool hints serialize that same list.
    Neither memory retrieval nor the state-changing understanding is run here.
    """

    def __init__(self, build, box, *, voice_mode, lean, test, plan):
        self.build = build
        self.box = box
        self.voice_mode = voice_mode
        self.lean = lean
        self.test = test
        self.plan = plan
        self.dyn = []
        self.settled = False
        self.meaning = None
        self.built = 0
        # Facts only, kept separate from action/critic evidence and from the dialogue itself.
        self.lookups: list[tuple[str, str]] = []
        # Only within this turn. Never put the result text into a system note or a saved receipt.
        self.lookup_messages: list[dict] = []

    def _ready(self):
        return self.box is not None and self.box["ev"].is_set()

    def assemble(self):
        from core import claudetest
        from core.brain_context import voice_turn_facts
        from core.turn.request_context import _control_facts

        extra = self.dyn[self.built:]
        self.settled = self._ready()
        self.meaning = self.box.get("anlam") if self.settled else None
        parts, sections = self.build()
        self.dyn[:] = sections
        if self.voice_mode:
            self.dyn.extend(voice_turn_facts(self.box))
        if self.test:
            self.dyn.append(claudetest.PROMPT_LINE)
        if self.settled:
            meaning = self.meaning
            if not self.test:
                from soul import veto_gate

                self.dyn.extend(filter(None, [veto_gate.prompt_line(meaning)]))
            if not self.lean:
                self.dyn.extend(filter(None, [turn_facts.meaning_line(meaning)]))
            self.dyn.extend(_control_facts(self.box, self.plan, "\n".join(self.dyn)))
        self.built = len(self.dyn)
        self.dyn.extend(extra)
        return parts, self.dyn

    def enter_tools(self, parts, plan):
        """The caller switched its builder to tools. Keep caller notes, regenerate all derived facts."""
        self.plan = plan
        if self.lean:
            self.lean = False
            updated, _ = self.assemble()
            parts[:] = updated
        if self.lookups:
            from core.turn.trail import lookup_line

            self.dyn.append(lookup_line(self.lookups))
        self.sync("tool")

    def sync(self, phase):
        """Late binding before dispatch or when another round is already needed. Never wait."""
        if not self.settled and self._ready():
            self.assemble()
        content = "\n\n".join(self.dyn)
        box = self.box or {}
        meaning = self.meaning
        expectation = turn_facts.expectation_line(meaning)
        reading = turn_facts.meaning_line(meaning, lean=self.lean)
        summary = turn_facts.summary_text(meaning)
        source = turn_facts.source_reading(meaning)
        hearing = box.get("hearing_line")
        start = box.get("started_at")
        telemetry.emit("turn_context", phase=phase, settled=self.settled, voice_mode=self.voice_mode,
                       input_source=box.get("input_source"), with_expectation=bool(expectation and expectation in content),
                       with_reading=bool(reading and reading in content), with_source=bool(source and source in content),
                       with_summary=bool(summary and f"«{summary}»" in reading and "[ANLAMA]" in reading and reading in content),
                       with_job_update=bool(box.get("job_update") and box["job_update"] in content),
                       with_hearing=bool(hearing and hearing in content),
                       context_ms=(time.monotonic() - start) * 1000 if start else None, **_offsets(box))
        return content

    def resolution(self, reason):
        box = self.box or {}
        late = not self.settled and self._ready() and bool(turn_facts.expectation_line(box.get("anlam")))
        telemetry.emit("draft_resolution", reason=reason, settled=self._ready(), late_expectation=late, **_offsets(box))
