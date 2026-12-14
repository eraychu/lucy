"""Lean slice 4 — one verdict per turn (`core/turn/verdict.py`, DESIGN §5).

What is pinned:
- `TurnVerdict`: one clock (a later wait finds the horizon already spent), one decided kind, one late flag.
- Every reader takes it from the box under `prompt.lean` (`_start_understanding` attaches it) and keeps its own wait off.
- The late-escalation bug of the slice-2 live smoke: a chat turn already answering from her inline look-ups is NOT moved to
  the tool lane by a late verdict (her answer is not thrown away and redone); a request that needs real hands still is.
- When the understanding is in before the request is built, its effort is used directly.
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="turn_verdict_logs_"))
os.environ["JARVIS_TURN_LOOK_TREE_FACT"] = "0"
os.environ.pop("JARVIS_PROMPT_LEAN", None)

_spec = importlib.util.spec_from_file_location("_pull_helpers", ROOT / "tests" / "chat_pull_test.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)
os.environ.pop("JARVIS_PROMPT_LEAN", None)

from core.turn import chat_escape, lane, verdict  # noqa: E402
from core.turn.verdict import TurnVerdict  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey istiyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"invalid test understanding: {over}"
    return a


def H(yetenek, eylem="yap", nesne=""):
    return {"eylem": eylem, "nesne": nesne, "yetenek": yetenek, "guncel": False, "kisitlar": []}


def box(anlam=None, ready=False, age=0.0, lean=True, speak=3.0, settle=8.0):
    """An understanding box; `age`: how long ago the turn began (seconds); `lean`: it carries the turn's verdict."""
    b = {"ev": threading.Event(), "anlam": anlam}
    if ready:
        b["ev"].set()
    if lean:
        b["verdict"] = TurnVerdict(b, t0=time.monotonic() - age, speak_wait=speak, settle_wait=settle)
    return b


def arrive(b, anlam):
    b["anlam"] = anlam
    b["ev"].set()


RECALL = lambda: A(hedefler=[H("bellek", "hatırla", "geçen konuşma")])   # noqa: E731
WORK = lambda: A(hedefler=[H("dosya", "yaz", "not.txt")])                # noqa: E731


# ------------------------------------------------------------------ the verdict itself
def test_one_clock_a_later_wait_finds_the_horizon_spent():
    b = box(speak=0.3, settle=0.6)
    v = b["verdict"]
    t = time.monotonic()
    check(v.wait_speak() is False, "no understanding: the speak wait ends at its deadline")
    d1 = time.monotonic() - t
    check(0.2 <= d1 < 0.6, f"speak wait ~0.3 s ({d1:.2f})")
    t = time.monotonic()
    check(v.wait_speak() is False and time.monotonic() - t < 0.05, "a second speak wait finds the deadline spent")
    t = time.monotonic()
    check(v.wait_settle() is False, "settle wait ends at the settle deadline")
    d2 = time.monotonic() - t
    check(0.2 <= d2 < 0.55, f"settle counts from the turn's start, not from now ({d2:.2f})")
    t = time.monotonic()
    check(v.wait_settle() is False and v.wait_settle(5.0) is False and time.monotonic() - t < 0.05,
          "and the next settle waits (any `cap`) cost nothing: 8 s never stacks")
    check(v.wait_settle(0.0) is False, "cap 0 = look only")


def test_arrival_wakes_every_waiter_and_the_kind_is_decided_once():
    b = box(speak=5.0, settle=5.0)
    v = b["verdict"]
    check(v.kind() is None and not v.arrived and v.anlam is None, "nothing known before it arrives")
    threading.Timer(0.15, arrive, args=(b, RECALL())).start()
    t = time.monotonic()
    check(v.wait_speak() is True and time.monotonic() - t < 1.0, "woken at arrival, not at the deadline")
    calls = []
    from core.understanding import turn as T

    real = T.decide_turn
    with patch.object(T, "decide_turn", side_effect=lambda a: calls.append(a) or real(a)):
        k1, k2, k3 = v.kind(), v.kind(), v.decide()
    check(k1 == k2 == k3 == "cevap" and len(calls) == 1, f"decide_turn read once ({len(calls)})")
    check(v.late is False, "arrived in time: not late")


def test_decide_without_the_understanding_is_provisional_and_late():
    b = box(speak=0.1)
    v = b["verdict"]
    check(v.decide() == "cevap" and v.late is True, "no understanding by the deadline: provisional chat, late")
    arrive(b, RECALL())
    check(v.kind() == "cevap" and v.late is True, "a later arrival changes nothing about `late` (a fact of the first decision)")
    b2 = box(ready=True, anlam=None)   # a failed understanding releases its box with None
    check(b2["verdict"].decide() == "cevap" and b2["verdict"].late is False, "failed understanding: the brain understands")


def test_off_path_readers_keep_their_own_waits():
    b = box(lean=False)
    check(verdict.of(b) is None and verdict.of(None) is None, "no verdict on the box when the switch is off")
    t = time.monotonic()
    check(verdict.wait_settle(b, 0.2) is False and 0.15 <= time.monotonic() - t < 0.6, "old wait: the given seconds")
    t = time.monotonic()
    check(chat_escape.verdict(b, wait=0.2) == "undecided" and 0.15 <= time.monotonic() - t < 0.6, "chat_escape.verdict waits as before")
    t = time.monotonic()
    check(chat_escape.not_for_her(b, wait=0.2) is False and 0.15 <= time.monotonic() - t < 0.6, "not_for_her waits as before")
    check(chat_escape.said_to_her(b, "ses", wait=0.0) is False, "said_to_her unchanged")


def test_chat_escape_readers_share_the_settle_horizon():
    b = box(age=100.0)   # the turn began long ago: the settle horizon is spent
    t = time.monotonic()
    check(chat_escape.verdict(b) == "undecided", "verdict: undecided, no fresh 8 s")
    check(chat_escape.not_for_her(b, "x", wait=8.0) is False, "not_for_her(wait=8) finds it spent")
    check(chat_escape.said_to_her(b, "x", wait=8.0) in (True, False), "said_to_her(wait=8) finds it spent")
    check(time.monotonic() - t < 0.5, f"three readers, no stacked waits ({time.monotonic() - t:.2f}s)")
    b2 = box(age=0.0, speak=0.2, settle=0.4)
    t = time.monotonic()
    chat_escape.verdict(b2)
    chat_escape.not_for_her(b2, "x", wait=8.0)
    chat_escape.said_to_her(b2, "x", wait=8.0)
    check(time.monotonic() - t < 1.0, f"the three together wait for one horizon ({time.monotonic() - t:.2f}s)")
    b3 = box(ready=True, anlam=RECALL())
    check(chat_escape.verdict(b3) == "ok", "arrived and for her: ok (the one decided kind)")


def test_start_understanding_attaches_the_verdict_only_under_lean():
    from mind import turn_control as TC

    for on in (True, False):
        b = {"ev": threading.Event(), "anlam": None}
        with patch("core.turn.lean_context.enabled", return_value=on):
            TC._attach_verdict(b)
        check(("verdict" in b) is on, f"lean {on}: verdict attached = {on}")
    b = {"ev": threading.Event(), "anlam": None}
    with patch("core.turn.lean_context.enabled", side_effect=RuntimeError("x")):
        TC._attach_verdict(b)
    check("verdict" not in b, "an unreadable switch never breaks the turn")


# ------------------------------------------------------------------ the lane gate
def _gate(b, passed=0, pulled=0, calls=None, inner=None, on_final=None, plan_fn=None):
    from core.understanding.capabilities import plan_for

    g = lane.LaneGate(inner or (lambda s: None), b, deadline=time.monotonic() - 1, plan_fn=plan_fn or plan_for,
                      on_final=on_final)
    g.passed, g.pulled, g.pull_calls = passed, pulled, calls
    return g


def _late_gate(anlam, **kw):
    """A gate whose chat stream already began provisionally (the understanding was late), then the verdict lands."""
    b = box(age=10.0)
    g = _gate(b, **kw)
    g._resolve(wait=True)   # the deadline is spent: provisional chat
    check(g.decided and g._late and not g.escalate, "provisional chat first")
    arrive(b, anlam)
    return g, b


def test_late_recall_verdict_does_not_move_an_answering_turn():
    for what, kw in (("a sentence was spoken", {"passed": 1}), ("a look-up ran", {"pulled": 1}),
                     ("a look-up call is being assembled", {"calls": SimpleNamespace(started=True)})):
        g, _b = _late_gate(RECALL(), **kw)
        check(g.tripped is False and g.escalate is False and g.lane == "chat", f"{what}: the turn stays hers")
        check(g.plan is not None and g.plan.lane == "tool", "the verdict's own plan is still the tool plan (not hidden)")
    g, _b = _late_gate(RECALL(), passed=1)
    g.settle()
    check(g.escalate is False, "settle() at the end of the stream does not move it either")


def test_late_work_verdict_still_takes_the_turn():
    g, _b = _late_gate(WORK(), passed=1)
    check(g.tripped and g.escalate and g.lane == "tool", "a file write needs real hands: escalated as before")
    g, _b = _late_gate(A(hedefler=[H("bellek", "hatırla"), H("dosya", "yaz", "not.txt")]), passed=2, pulled=1)
    check(g.tripped and g.escalate, "a mixed request (a recall AND a write): the hands win")
    g, _b = _late_gate(RECALL(), passed=0)
    check(g.tripped and g.escalate, "nothing in flight yet: the old escalation costs nothing, kept")


def test_in_time_verdict_while_pulling_stays_chat_and_off_path_is_unchanged():
    b = box(age=0.0)
    g = _gate(b, pulled=1, on_final=lambda l: True)
    arrive(b, RECALL())
    g._resolve(wait=False)
    check(g.decided and not g.escalate and g.lane == "chat", "arrived in time, she is mid-look-up: stays chat")
    b = box(age=0.0, lean=False)   # the same facts, switch off: today's rule
    g = _gate(b, passed=1, pulled=1)
    g._late, g.decided = True, True
    arrive(b, RECALL())
    g._resolve(wait=False)
    check(g.escalate is True, "off path: a late recall verdict escalates as it always did")


def test_the_gate_waits_to_the_verdicts_deadline_and_flags_late_once():
    b = box(age=0.0, speak=0.3)
    seen = []
    plan = SimpleNamespace(secs=0.0, speculative=True)
    g = lane.wrap_speculative(lambda s: seen.append(s), plan, b, on_lane=lambda l: True)
    check(isinstance(g, lane.LaneGate) and abs(g._deadline - b["verdict"].speak_deadline) < 1e-6,
          "the gate's deadline IS the verdict's")
    t = time.monotonic()
    g("Merhaba.")
    check(0.2 <= time.monotonic() - t < 1.0 and seen == ["Merhaba."], "first sentence held to the deadline, then spoken")
    check(b["verdict"].late is True, "the missed deadline is the turn's one late flag")


# ------------------------------------------------------------------ the observed bug, end to end
def _ask(j, spoken, lanes, b):
    from core import brain as B
    from core import brain_agent as BA
    from core.turn import lean_context

    def run():
        with patch.object(B, "save_message") as sm, patch.object(BA, "save_message", sm), patch.object(B, "remember_reply"), \
                patch.object(B, "_after_lucy_reply"), \
                patch.object(lean_context, "build", return_value=["[ŞU AN] deneme"]), \
                patch.object(lean_context, "static_text", return_value="[SABİT]"):
            return j._ask_impl(P.ASK, on_sentence=spoken.append, anlam_box=b, on_lane=lambda lane_: lanes.append(lane_) or True)

    out, _skill = P.patched(run)
    return out


def _late_recall_turn(anlam, with_verdict=True):
    """Spoken chat turn, lean on: she pulls (`memory_lookup`), speaks; the understanding lands only after her first sentence
    ("Geçen sefer ne konuşmuştuk?" -> `bellek`: the tool lane in the catalog)."""
    b = box(age=10.0, lean=with_verdict)   # the turn began 10 s ago: the first sentence is not held
    first = "Geçen sefer antrenmandan söz etmiştik."
    tail = "Sonra haritalara bakmıştık."
    spoken, lanes = [], []

    def on_spoken(s):
        spoken.append(s)
        if not b["ev"].is_set():
            arrive(b, anlam)   # the verdict lands right after the first sentence reached the speaker

    with P.lean():
        j, streamed, _reqs, ran = P._harness(
            [P.openai_fragments("memory_lookup", {"sorgu": "geçen konuşma"}),
             [P._chunk(first + " "), P._chunk(tail)]],
            tool_fn=lambda name, args: "Valorant antrenmanı; haritalar")
        out = _ask(j, SimpleNamespace(append=on_spoken), lanes, b)
    return out, spoken, lanes, ran, streamed


def test_the_slice2_smoke_bug_a_late_recall_verdict_does_not_redo_her_answer():
    out, spoken, lanes, ran, streamed = _late_recall_turn(RECALL())
    check("tool" not in lanes and lanes == ["chat"], f"the turn never left the chat lane: {lanes}")
    check(ran == [("memory_lookup", {"sorgu": "geçen konuşma"})], f"her one look-up: {ran}")
    check(spoken == ["Geçen sefer antrenmandan söz etmiştik.", "Sonra haritalara bakmıştık."],
          f"her inline answer was spoken whole, once: {spoken}")
    check(out.strip() == " ".join(spoken), f"and it is the turn's answer: {out!r}")
    check(len(streamed) == 2, f"two stream rounds (look-up + answer), no tool-lane redo: {len(streamed)}")


def test_control_without_the_verdict_the_bug_reproduces():
    # the plan-time reroute of a memory-only plan (`lane.lean_recall`) is a second guard against the same bug; this control isolates
    # the verdict by taking the reroute away (the catalog's tool-lane plan, as before slice 4)
    with patch.object(lane, "lean_recall", lambda base, anlam: base):
        out, spoken, lanes, _ran, _streamed = _late_recall_turn(RECALL(), with_verdict=False)
    check("tool" in lanes, f"no verdict on the box and no reroute = today's rule: the late verdict escalates ({lanes})")


def test_the_memory_reroute_alone_also_keeps_a_late_recall_in_the_chat_lane():
    out, spoken, lanes, _ran, _streamed = _late_recall_turn(RECALL(), with_verdict=False)
    check("tool" not in lanes, f"the plan itself is a chat-lane plan under lean: no late escalation to redo her answer ({lanes})")


def test_a_late_real_work_verdict_still_reaches_the_tool_lane_without_repeating_her_words():
    out, spoken, lanes, _ran, _streamed = _late_recall_turn(WORK())
    check("tool" in lanes, f"a request that needs hands still moves to the tool lane: {lanes}")
    check(spoken.count("Geçen sefer antrenmandan söz etmiştik.") == 1, f"what was said is not said twice: {spoken}")


# ------------------------------------------------------------------ item 3: the arrived understanding's effort
def test_effort_comes_straight_from_an_arrived_understanding():
    from core.turn import effort

    deep = A(derinlik="derin")
    b = box(anlam=deep, ready=True)
    check(effort.for_box(b, tool_lane=False) == effort.for_turn(deep, False), "effort read from the arrived box")
    check(effort.for_box(b, tool_lane=False) != effort.CHAT_DEFAULT, "a deep question is not the chat default")
    b2 = box(anlam=deep, ready=False)
    check(effort.for_box(b2, tool_lane=False) == effort.CHAT_DEFAULT, "not arrived: the lane default (no re-stream later under lean)")
    g = lane.LaneGate(lambda s: None, b, deadline=time.monotonic() + 1, plan_fn=lane._peek_plan)
    check(g.effort == "" and g.take_rethink() is None, "lean never sets the gate's effort: no rethink / re-stream")


def test_needs_hands_rule_from_the_registries():
    from core.understanding.capabilities import CATALOG

    check(verdict.pull_served("bellek") and not verdict.pull_served("dosya") and not verdict.pull_served("sistem"),
          "only the memory family is served by inline look-ups")
    check(not verdict.pull_served("yok-boyle-bir-aile"), "unknown family: fail closed")
    check(all(f in CATALOG for f in ("bellek", "dosya", "sistem")), "catalog names")
    plan = A(hedefler=[H("bellek")])
    from core.understanding.capabilities import plan_for

    p = plan_for(plan)
    check(verdict.needs_hands(p, answering=False) and not verdict.needs_hands(p, answering=True), "recall: hers once answering")
    check(verdict.needs_hands(None, True), "no plan: fail closed")
    import dataclasses

    check(verdict.needs_hands(dataclasses.replace(p, continuing=True), True), "an open job's follow-up always needs the tool lane")


def test_the_voice_loop_runs_its_gate_and_late_paths_on_the_verdict():
    """`mind/dialog_loop._gate` / `_late_verdict` / `_late_unclear` under the switch: the loop's own test (every spoken turn
    of it goes through the real `_start_understanding`, so each box carries a verdict) must pass with `prompt.lean` on."""
    import subprocess

    env = {**os.environ, "JARVIS_PROMPT_LEAN": "1", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "loop_interjection_test.py")], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=300)
    check(r.returncode == 0 and "PASSED" in r.stdout, f"loop under lean: rc={r.returncode} {r.stdout[-300:]} {r.stderr[-300:]}")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok  ", name)
    print(f"turn_verdict_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
