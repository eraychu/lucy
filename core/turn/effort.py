"""How hard Lucy thinks in a chat/tool turn (step 3 of "one set of hands").

The chat loop runs Claude with adaptive thinking; this module only picks the effort level, from what the model layer
already judged (ADR-043, no word lists):
- turn start: `Anlam.derinlik` (understanding's own judgement) plus structural floors from its goals (a deletion or
  restore, several goals, low confidence / a clarification question);
- trouble inside the loop (`Ladder`): a failed, unverified, empty or repeated tool round raises the next round to
  `high`; after two different failed ACTING approaches the loop consults the advisor once (`core/turn/advisor.py`) and
  runs at `xhigh`; if two more different acting approaches fail after the advice and nothing she did worked in between,
  Lucy stops and tells Eray what blocks her.
  The ladder is a fuse against a turn that keeps failing without progress, not a count of how much work was done:
  - a failed read-only probe (effect class "okuma" in `core.redline.effects`: ui_tree, windows, find, read_text, ...)
    is exploration, not a failed approach; only a long run of failed probes with nothing working in between
    (`PROBE_STUCK`) reaches the same rungs;
  - a successful acting call she had not made before this turn is progress: it clears the failed approaches counted so
    far (before and after the advice), so a turn that is moving is never stopped by older failures;
  - a repeated call (the loop fuse's own note) always counts as a failed approach, whatever the tool.
  The same-call-same-result loop (`core/loop_fuse`), the gateway's runaway fuse, ESC/cancel and the budgets sit beside it.

The level reaches the provider as a marker on an OpenAI-format message (`_lucy_effort`); the Claude adapter renders it
as a per-message `output_config.effort` (cache-preserving). Deploy maps chat levels to `reasoning_effort`;
low and medium have the same effect there. The lane checks the provider that actually began the response.
The thresholds are engineering limits of one turn's tool loop, not behaviour quotas (ADR-044).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.jarvis_log import get_logger
from core.jarvis_log import swallowed as _swallowed

log = get_logger("effort")

LEVELS = ("low", "medium", "high", "xhigh", "max")
MARK = "_lucy_effort"                       # private message key; never sent to a provider as is
DEPTH = {"az": "low", "orta": "medium", "derin": "high"}
CHAT_DEFAULT = "low"                        # no understanding yet (speculative voice stream): quick small talk
TOOL_DEFAULT = "medium"                     # tool lane without understanding
ESCALATED = "high"
ADVISED = "xhigh"
THINKS = "medium"                           # chat stream: from this level up the unspoken first stream is redone
# Goal capabilities whose mistakes cost Eray something: think at least this hard (structural field, not words).
_FLOORS = {"silme": "high", "geri_getirme": "high", "dosya": "medium", "sistem": "medium", "oz_kod": "medium",
           "arka_plan": "medium", "zamanlama": "medium"}
_LOW_CONF = 0.6                             # engineering: below this understanding confidence the turn is ambiguous
FAILED = frozenset({"error", "blocked", "timeout", "unverified", "empty"})   # `tool_result` statuses = trouble
REPEAT_MARK = "[SİGORTA]"                   # the loop fuse's own note (core/loop_fuse.message): same call, same result
FOCUS_LOST = "DİKKAT:"                      # the hands layer's own warning (tools/hands.state_text)
ADVISE_AFTER = 2                            # distinct failed acting approaches before the advisor is consulted
REPORT_AFTER = 2                            # further distinct failed acting approaches after the advice -> report, stop
PROBE_STUCK = 4                             # distinct failed state probes in a row (nothing worked between) = stuck too


def rank(level: str) -> int:
    return LEVELS.index(level) if level in LEVELS else -1


def at_least(level: str, floor: str) -> str:
    return floor if rank(floor) > rank(level) else level


def _anlam_of(anlam_box):
    if anlam_box is None:
        return None
    ev = anlam_box.get("ev")
    return anlam_box.get("anlam") if ev is not None and ev.is_set() else None


def for_turn(anlam, tool_lane: bool) -> str:
    """Effort for this turn's first request. `anlam` None -> lane default."""
    if anlam is None:
        return TOOL_DEFAULT if tool_lane else CHAT_DEFAULT
    level = DEPTH.get(getattr(anlam, "derinlik", "") or "") or (TOOL_DEFAULT if tool_lane else CHAT_DEFAULT)
    # Deploy maps both low and medium to no reasoning. Resolve linked statements before speaking.
    if not tool_lane and getattr(anlam, "kime", "") == "lucy":
        from core.understanding.turn_facts import source_reading

        if source_reading(anlam):
            level = at_least(level, "high")
    goals = tuple(getattr(anlam, "hedefler", ()) or ())
    for g in goals:
        level = at_least(level, _FLOORS.get(getattr(g, "yetenek", ""), "low"))
    if len(goals) >= 2:
        level = at_least(level, "medium")
    ambiguous = bool(getattr(anlam, "netlestir", "")) or float(getattr(anlam, "guven", 1.0) or 0.0) < _LOW_CONF
    if tool_lane and ambiguous:
        level = at_least(level, "medium")
    return level


def for_box(anlam_box, tool_lane: bool) -> str:
    return for_turn(_anlam_of(anlam_box), tool_lane)


def deep_model(anlam_box) -> str | None:
    """The model of a `derin` TOOL turn (multi-step work, research, code, planning, game strategy), for the whole tool loop
    of that turn (one model per turn: caches and thinking blocks are model-scoped): `llm.deep_model` (LUCY_DEEP,
    `provider:model`). None = the chat chain as usual (the setting is empty). Understanding's own judgement decides
    (`Anlam.derinlik`, a structural field, no word lists). Audit 2026-12-13 D7: hard requests never reached a deeper model."""
    anlam = _anlam_of(anlam_box)
    if anlam is None or getattr(anlam, "derinlik", "") != "derin":
        return None
    try:
        from core import model_policy

        return model_policy.deep_model()
    except Exception:  # noqa: BLE001 - the model choice never breaks a turn: the usual chain
        _swallowed()
        return None


def rethink(anlam, current: str) -> str | None:
    """Chat lane: the stream started before understanding arrived (adaptive at `low`). If understanding asks for any
    reasoning (`orta` -> medium, `derin` -> high: a level of `THINKS` or more above the running one), the unspoken
    stream is redone at that level with adaptive thinking; else None (keep it). Audit 2026-12-13 D1: `orta` questions
    (a problem to solve, advice) used to keep the thinking-off stream."""
    if anlam is None:
        return None
    want = for_turn(anlam, tool_lane=False)
    return want if rank(want) >= rank(THINKS) and rank(want) > rank(current) else None


def marker(level: str, text: str = "") -> dict:
    """OpenAI-format system message carrying the effort level (and optional model-facing text)."""
    return {"role": "system", "content": text, MARK: level}


@dataclass
class Step:
    effort: str | None = None     # raise the next round to this level (None: unchanged)
    advise: bool = False          # consult the advisor now (once per turn)
    report: bool = False          # stop trying: tell Eray what blocks her and what she would try next
    failed: tuple = ()            # (tool, short reason) of this round's failed calls


@dataclass(frozen=True)
class Outcome:
    """One tool call of a round, read for the ladder: what it was and whether it worked."""
    sig: str          # canonical call signature (`core.loop_fuse.signature`)
    name: str
    status: str       # `core.tool_result` status
    reason: str       # "" = no trouble; else the failure kind (status, "tekrar" = loop fuse note, "odak" = focus lost)
    probe: bool       # read-only state probe (ui_tree, windows, find, ...): looking, not acting

    @property
    def failed(self) -> bool:
        return bool(self.reason)

    @property
    def worked(self) -> bool:
        return not self.reason and self.status == "ok"


def is_probe(name, args) -> bool:
    """A read-only look at state. The registry's own effect class decides ("okuma", `core.redline.effects.of`: the
    registry plus the legacy table, which also knows the hands tools); unknown tools (MCP, plugins) are not probes."""
    try:
        from core.redline import effects

        return effects.of(str(name or ""), args if isinstance(args, dict) else {}) == "okuma"
    except Exception:  # noqa: BLE001 — a lookup failure must not break the loop: treat it as an acting call
        _swallowed()
        return False


def round_outcomes(calls) -> list[Outcome]:
    """`calls`: [(name, args, result_text)] of one round -> one `Outcome` per call, in order."""
    from core import loop_fuse, tool_result
    from core.turn.chain import NOT_RUN_HEAD

    out = []
    for name, args, text in calls or ():
        t = str(text or "")
        if tool_result.pending_click(name, t):
            continue  # A new status awaits model review. Neither a failed approach nor a verified action.
        if t.lstrip().startswith(NOT_RUN_HEAD):
            continue   # a step held back behind a failed one never ran: not an approach that failed (core/turn/chain.py)
        a = args if isinstance(args, dict) else {}
        st = tool_result.classify(t, name).status
        reason = ""
        if st in FAILED:
            reason = st
        elif REPEAT_MARK in t:
            reason = "tekrar"
        elif FOCUS_LOST in t:
            reason = "odak"
        out.append(Outcome(loop_fuse.signature(name, a), str(name), st, reason, is_probe(name, a)))
    return out


def round_failures(calls) -> list[tuple[str, str, str]]:
    """`calls`: [(name, args, result_text)] of one round -> [(signature, name, reason)] of the failed ones."""
    return [(o.sig, o.name, o.reason) for o in round_outcomes(calls) if o.failed]


@dataclass
class _Run:
    """Distinct failed signatures of one kind since the last reset; `after` = those that came after the advice."""
    sigs: list = field(default_factory=list)
    after: list = field(default_factory=list)

    def add(self, sig: str, advised: bool) -> None:
        if sig in self.sigs:
            return
        self.sigs.append(sig)
        if advised:
            self.after.append(sig)

    def clear(self) -> None:
        self.sigs.clear()
        self.after.clear()


@dataclass
class Ladder:
    """One per tool-lane turn. `after_round` reads each round's results and says what the next round needs."""
    level: str = TOOL_DEFAULT
    acts: _Run = field(default_factory=_Run)       # failed acting approaches since the last progress
    probes: _Run = field(default_factory=_Run)     # failed state probes since anything last worked
    worked: set = field(default_factory=set)       # signatures of acting calls that already worked this turn
    advised: bool = False
    reported: bool = False

    @property
    def failed_sigs(self) -> list:
        return self.acts.sigs

    @property
    def after_advice(self) -> list:
        return self.acts.after

    def _note(self, o: Outcome) -> None:
        if o.failed:
            (self.probes if o.probe and o.reason != "tekrar" else self.acts).add(o.sig, self.advised)
        elif o.worked:
            self.probes.clear()                       # something answered: the probing is not dead-ended
            if not o.probe and o.sig not in self.worked:
                self.worked.add(o.sig)                # real progress: an act she had not made that worked
                if self.acts.after:
                    log.info(f"[EFFORT] ilerleme: {o.name} çalıştı, danışman sonrası başarısızlıklar sıfırlandı")
                self.acts.clear()

    def after_round(self, calls) -> Step:
        outs = round_outcomes(calls)
        if self.reported:
            return Step()
        for o in outs:
            self._note(o)
        failed = tuple((o.name, o.reason) for o in outs if o.failed)
        if not failed:
            return Step()
        step = Step(failed=failed)
        if self.advised and (len(self.acts.after) >= REPORT_AFTER or len(self.probes.after) >= PROBE_STUCK):
            self.reported = True
            step.report = True
            return step
        if not self.advised and (len(self.acts.sigs) >= ADVISE_AFTER or len(self.probes.sigs) >= PROBE_STUCK):
            self.advised = True
            step.advise = True
            target = ADVISED
        else:
            target = ADVISED if self.advised else ESCALATED
        if rank(target) > rank(self.level):
            self.level = target
            step.effort = target
        return step
