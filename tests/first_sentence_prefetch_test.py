"""First-sentence prefetch (voice latency, 2026-12-13): the spoken chat stream's first sentence waits at the lane gate for
the understanding's verdict (core/turn/lane.py, ADR-043); its clip is synthesized meanwhile and is heard only if released.

Pins: the held sentence is prefetched exactly once, before the verdict, and never passed on before it; a chat verdict plays
the PREFETCHED clip (no second synthesis); a tool / cancelled verdict plays nothing; the stream's own synth is used when the
prefetch is for another sentence, too old, or the switch is off; `_wrap_directives` buys the text the speaker is handed
(tags stripped). Fakes only (the speaker rig of speaker_ahead_test)."""
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import speaker_ahead_test as A  # noqa: E402  (fake mixer + speaker rig)
from core.turn import lane  # noqa: E402
from core.turn import speech  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- lane gate

class _Sink:
    def __init__(self):
        self.said, self.prefetched = [], []

    def __call__(self, s):
        self.said.append(s)

    def prefetch(self, s):
        self.prefetched.append((s, list(self.said)))


def _gate(sink, plan_lane="chat", on_final=None):
    box = {"ev": threading.Event(), "anlam": None}
    plan_fn = lambda anlam: SimpleNamespace(lane=plan_lane)  # noqa: E731
    g = lane.LaneGate(lane.OpenGate(sink), box, deadline=time.monotonic() + 3.0, plan_fn=plan_fn, on_final=on_final)
    return g, box


def _release_later(box, after=0.15):
    def _go():
        time.sleep(after)
        box["anlam"] = object()
        box["ev"].set()
    threading.Thread(target=_go, daemon=True).start()


def test_held_sentence_prefetched_then_released():
    sink = _Sink()
    g, box = _gate(sink)
    _release_later(box)
    g("Merhaba Eray.")
    g("İkinci cümle.")
    check(sink.prefetched == [("Merhaba Eray.", [])], f"prefetched once, before anything was said: {sink.prefetched}")
    check(sink.said == ["Merhaba Eray.", "İkinci cümle."], f"released after the chat verdict: {sink.said}")


def test_no_prefetch_when_verdict_already_in():
    sink = _Sink()
    g, box = _gate(sink)
    box["anlam"] = object()
    box["ev"].set()
    g("Merhaba.")
    check(sink.prefetched == [] and sink.said == ["Merhaba."], "nothing held, nothing prefetched")


def test_tool_verdict_says_nothing():
    sink = _Sink()
    g, box = _gate(sink, plan_lane="tool")
    _release_later(box)
    g("Bakıyorum hemen.")
    check(len(sink.prefetched) == 1, "the held sentence was prefetched")
    check(sink.said == [] and g.escalate, "tool verdict: nothing passed, the turn escalates")


def test_cancelled_turn_says_nothing():
    sink = _Sink()
    g, box = _gate(sink, on_final=lambda lane_: False)
    _release_later(box)
    g("Ne dedin?")
    check(sink.said == [] and g.cancelled, "not for her: nothing passed")


def test_prefetch_error_never_stops_the_turn():
    class _Bad(_Sink):
        def prefetch(self, s):
            raise RuntimeError("boom")
    sink = _Bad()
    g, box = _gate(sink)
    _release_later(box, 0.05)
    g("Merhaba.")
    check(sink.said == ["Merhaba."], "a failing prefetch does not change the turn")


def test_open_gate_without_prefetch_is_fine():
    said = []
    og = lane.OpenGate(said.append)
    og.prefetch("x")
    check(said == [], "a sink without prefetch: no-op")


# ---------------------------------------------------------------- _wrap_directives

def test_wrap_directives_prefetches_clean_text():
    got = []
    fake = SimpleNamespace(prefetch_held=lambda t: got.append(t))
    w = speech._wrap_directives(lambda s: None)
    with patch.dict(sys.modules, {"voice.speaker": fake}):
        w.prefetch("[anim: wave] Selam Eray!")
    check(got and "[" not in got[0] and "Selam Eray!" in got[0], f"tags stripped before buying: {got}")


# ---------------------------------------------------------------- speaker

def _rig():
    rig = A._Rig(lambda t: 0.2)
    rig.sp._prefetch_job = None
    return rig


def test_released_sentence_uses_prefetched_clip():
    rig = _rig()
    with A._patched(rig):
        check(rig.sp.prefetch("Merhaba Eray.") is True, "prefetch started")
        time.sleep(0.1)
        check([t for t, _ in rig.synth] == ["Merhaba Eray."], "bought once, before the stream")
        check(rig.played == [], "nothing played by the prefetch")
        rig.run_stream(["Merhaba Eray.", "Nasılsın?"])
        rig.join()
    check([t for t, _ in rig.synth] == ["Merhaba Eray.", "Nasılsın?"], f"no second synth of the held sentence: {rig.synth}")
    check([t for t, _ in rig.played] == ["Merhaba Eray.", "Nasılsın?"], f"played in order: {rig.played}")


def test_other_sentence_synthesizes_itself():
    rig = _rig()
    with A._patched(rig):
        rig.sp.prefetch("Bunu söylemeyecek.")
        time.sleep(0.1)
        rig.run_stream(["Başka bir cümle."])
        rig.join()
    check([t for t, _ in rig.played] == ["Başka bir cümle."], "the unreleased clip is never heard")


def test_stale_prefetch_not_used():
    rig = _rig()
    with A._patched(rig):
        rig.sp.prefetch("Merhaba.")
        time.sleep(0.1)
        rig.sp._prefetch_job["t"] -= S.PREFETCH_TTL_SEC + 1
        rig.run_stream(["Merhaba."])
        rig.join()
    check([t for t, _ in rig.synth] == ["Merhaba.", "Merhaba."], "too old: synthesized again")


def test_waits_for_inflight_prefetch():
    gate_ev = threading.Event()
    rig = A._Rig(lambda t: 0.2, gate={"Uzun bir cümle.": gate_ev})
    rig.sp._prefetch_job = None
    with A._patched(rig):
        rig.sp.prefetch("Uzun bir cümle.")
        time.sleep(0.05)
        rig.run_stream(["Uzun bir cümle."])
        time.sleep(0.15)
        check(rig.played == [], "waits for the clip in flight")
        gate_ev.set()
        rig.join()
    check(len(rig.synth) == 1 and [t for t, _ in rig.played] == ["Uzun bir cümle."], "one synth, played once")


def test_switch_off():
    rig = _rig()
    with A._patched(rig), A._env(JARVIS_SES_ILK_CUMLE_ONSENTEZ="false"):
        check(rig.sp.prefetch("Merhaba.") is False, "switch off: nothing bought")
    check(rig.synth == [], "no synth")


def test_module_hook_without_voice():
    with patch.object(S, "_ACTIVE", None):
        check(S.prefetch_held("x") is False, "no voice in the process: False")


def main():
    os.environ.setdefault("JARVIS_CANLI_SOZ_AHEAD_SEC", "2.0")
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"ILK CUMLE ONSENTEZ TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"ILK CUMLE ONSENTEZ TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
