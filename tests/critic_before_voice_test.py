"""CLAIM_AUDIT (cause "heard before judged"): in a tool turn the critic WILL judge, the final answer is not voiced until the
critic's verdict; then the accepted (or recomposed) answer is voiced ONCE. A turn the critic does not judge (no tool, a
read-only turn, `_critic_needless`, an inner `skip_critic` turn) keeps the immediate voice. A critic that breaks -> her own
answer is voiced (never silence); a stop during the critic voices nothing."""
import importlib.util
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_cbv_logs_"))

_spec = importlib.util.spec_from_file_location("_cbv_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

from core import brain as B  # noqa: E402

PASS = 0
ASK = "iki not yaz"
DRAFT = "Yazdım, hepsi tamam."
RECOMPOSED = "Yazamadım, dosya yerinde yok."


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


def _write(kw, n):
    if n == 1:
        return Msg("", [Call("c1", "write_file", {"path": "C:/x/1.txt", "content": "a"})])
    return Msg(DRAFT)


def _read(kw, n):
    if n == 1:
        return Msg("", [Call("c1", "read_file", {"path": "C:/x/1.txt"})])
    return Msg("Okudum, içinde bir şey yok.")


def _none(kw, n):
    return Msg("Merhaba, buradayım.")


def turn(script, verify=None, needless=False, cancel=None, **kw):
    """Real `_ask_impl`; `events` is the order of what happened: ("say", sentence) / ("verify",)."""
    events = []
    j, _reqs, _ran = fake_jarvis(script)

    def fake_verify(goal, answer, **k):
        events.append(("verify",))
        if verify is None:
            k["outcome"]["accepted"] = True
            return answer
        return verify(goal, answer, **k)

    j._verify_and_recover = fake_verify
    out, _skill = patched(
        lambda: j._ask_impl(ASK, route_info=tool_route(ASK), on_sentence=lambda s: events.append(("say", s)),
                            cancel_event=cancel, **kw),
        extra=(patch.object(B, "_critic_needless", return_value=needless),))
    said = [e[1] for e in events if e[0] == "say"]
    return out, events, said


def test_accepted_is_voiced_once_after_the_verdict():
    out, events, said = turn(_write)
    check(events[0] == ("verify",), events)   # the critic spoke first
    check(said == [DRAFT], said)              # then her answer, once, as it was
    check(events == [("verify",), ("say", DRAFT)], events)
    check(out == DRAFT, out)


def test_rejected_voices_only_the_recomposed_text():
    out, events, said = turn(_write, verify=lambda g, a, **k: RECOMPOSED)
    check(said == [RECOMPOSED], said)
    check(not any(DRAFT in s for s in said), "the rejected draft is never heard")
    check(events[0] == ("verify",), events)
    check(out == RECOMPOSED, out)


def test_rejected_to_silence_voices_nothing():
    out, events, said = turn(_write, verify=lambda g, a, **k: "")
    check(said == [] and out == "", (said, out))


def test_chat_turn_without_tools_is_voiced_immediately():
    out, events, said = turn(_none)
    check(events == [("say", "Merhaba, buradayım.")], events)   # the critic never ran, nothing waited
    check(out == "Merhaba, buradayım.", out)


def test_read_only_turn_is_voiced_immediately():
    out, events, said = turn(_read)
    check(events == [("say", "Okudum, içinde bir şey yok.")], events)


def test_critic_needless_turn_is_voiced_immediately():
    out, events, said = turn(_write, needless=True)
    check(events == [("say", DRAFT)], events)


def test_inner_skip_critic_turn_is_voiced_immediately():
    out, events, said = turn(_write, skip_critic=True)
    check(events == [("say", DRAFT)], events)


def test_critic_that_breaks_voices_her_own_answer():
    def boom(goal, answer, **k):
        raise RuntimeError("critic down")

    out, events, said = turn(_write, verify=boom)
    check(said == [DRAFT], said)
    check(out == DRAFT, out)


def test_stop_during_the_critic_voices_nothing():
    cancel = threading.Event()

    def stopped(goal, answer, **k):
        cancel.set()   # Eray: "dur" while the critic works
        return answer

    out, events, said = turn(_write, verify=stopped, cancel=cancel)
    check(said == [], said)
    check(out == B.CANCEL_LINE, out)   # an answer nobody heard is not saved or voiced


def test_gate_is_one_predicate():
    j, _r, _ran = fake_jarvis(_write)
    base = dict(jarvis=j, calls=1, used=["write_file"], cancelled=False, skip_critic=False, fast_lane=False,
                needs_tools=True, anlam_box=None, turn_calls=[("write_file", {}, "ok")], corrections=0)
    with patch.object(B, "_critic_needless", return_value=False):
        check(B._critic_gate(**base) == "run")
        for k, v in (("calls", 0), ("used", ["read_file"]), ("cancelled", True), ("skip_critic", True),
                     ("fast_lane", True), ("needs_tools", False)):
            check(B._critic_gate(**{**base, k: v}) == "skip", k)
    with patch.object(B, "_critic_needless", return_value=True):
        check(B._critic_gate(**base) == "verified")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print(f"CRITIC ONCE SES TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
