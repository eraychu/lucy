"""6c honesty, canned lines: where a turn has something to say, she says it through the one speech path from the FACT
(`core/live_voice`); where the model gave nothing, she says nothing; a cancel result is a mark, not her sentence; a
stale budget text is replaced by the true reason (ADR-069).

No keyword/regex decisions (ADR-043), no counters or caps (ADR-044).
"""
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

_spec = importlib.util.spec_from_file_location("_t8_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Msg, fake_jarvis, patched, tool_route = H.Msg, H.fake_jarvis, H.patched, H.tool_route

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _turn(j, msg, extra=(), **kw):
    return patched(lambda: j._ask_impl(msg, route_info=tool_route(msg), **kw), extra=extra)


def empty_model_answer_is_silence_not_a_canned_line():
    from core import brain as B

    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(""))
    with patch.object(B, "remember_reply") as rem, patch.object(B, "_after_lucy_reply") as after:
        (out, _skill) = _turn(j, "naber", skip_critic=False)
    check(out == "", f"the model gave no words twice -> she says nothing, not a made-up line: {out!r}")
    check(len(reqs) == 2, f"one retry, then silence: {len(reqs)} requests")
    check(not rem.called and not after.called, "a silent turn is not saved or remembered as something she said")
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("Buradayım, seni dinliyorum" not in src, "the canned fallback line is gone from brain.py")


def esc_stop_is_worded_from_the_fact():
    from core import brain as B

    facts = []
    j, _reqs, ran = fake_jarvis(lambda kw, n: Msg("hiç çağrılmamalı"))
    with patch.object(B, "_is_esc_pressed", lambda: True), \
            patch.object(B, "_say_fact", lambda f: facts.append(f) or "tamam, durdum"):
        (out, _s) = _turn(j, "dosyaları temizle", skip_critic=True)
    check(out == "tamam, durdum" and not ran, f"her own line for the ESC stop: {out!r}")
    check(len(facts) == 1 and "ESC" in facts[0] and "durdurdun" in facts[0], f"the model got the fact: {facts}")
    # The speech path itself: the fact goes to live_voice as the event; a silent / unreachable voice = no line.
    seen = []
    with patch("core.live_voice.generate_live_reaction", lambda ctx, **k: seen.append(ctx) or "  söz  "):
        check(B._say_fact("olay") == "söz" and seen == ["olay"], "_say_fact hands the fact to the one speech path")
    with patch("core.live_voice.generate_live_reaction", lambda ctx, **k: ""):
        check(B._say_fact("olay") == "", "the voice stayed silent -> no line")
    with patch("core.live_voice.generate_live_reaction", side_effect=RuntimeError("ağ yok")):
        check(B._say_fact("olay") == "", "the voice path failed -> silence, never a canned sentence")
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("ESC algılandı" not in src, "no canned ESC sentence left in brain.py")


def cancel_result_is_a_mark():
    from core import brain as B
    from core.turn import lane

    check(B.CANCEL_LINE == lane.CANCEL_MARK and " " not in B.CANCEL_LINE, f"a mark, not words: {B.CANCEL_LINE!r}")
    ev = threading.Event()
    ev.set()
    j, _reqs, _ran = fake_jarvis(lambda kw, n: Msg("söz"))
    (out, _s) = _turn(j, "videoyu indir", skip_critic=True, cancel_event=ev)
    check(out == B.CANCEL_LINE, f"a cancelled turn returns the mark: {out!r}")
    # (the job ledger keeping the mark out of a job's "last" is checked in tests/job_ledger_test.py)


def background_cancel_has_no_canned_sentence():
    ev = threading.Event()
    ev.set()
    j, _reqs, _ran = fake_jarvis(lambda kw, n: Msg("söz"))
    (out, _s) = patched(lambda: j.run_background_task("x", cancel_event=ev))
    check(out == "", f"cancelled background job: no sentence ({out!r})")
    j, _reqs, _ran = fake_jarvis(lambda kw, n: Msg(""))
    (out, _s) = patched(lambda: j.run_background_task("bir şey yap"))
    check("tamamlandı" not in out.lower() and out, f"an empty result is stated as a fact, not as success: {out!r}")


def own_work_budget_reason_is_true():
    from core import llm_gateway as G
    from core.mind import self_act as S

    from core import metrics as M

    # the real week period (active from 2026-11-30) must not leak into the test: pin both branches
    with patch.object(G, "over_ceiling", lambda: False), patch.object(G, "own_work_pool", lambda *a, **k: (0.0, 30.0, 9)), \
            patch.object(M, "period", lambda *a, **k: None):
        r = S._butce_nedeni()
    check("yarın" not in r and "bugün" not in r, f"the day's $3 does not stop her own work any more: {r!r}")
    check("havuz" in r and "9 gün" in r and "ay dönünce" in r, f"monthly pool + days left: {r!r}")
    with patch.object(G, "over_ceiling", lambda: False), patch.object(G, "own_work_pool", lambda *a, **k: (0.0, 5.0, 4)), \
            patch.object(M, "period", lambda *a, **k: {"durum": "surer"}):
        r = S._butce_nedeni()
    check("dönem" in r and "4 gün" in r and "ay dönünce" not in r, f"inside a period: the period's share: {r!r}")
    with patch.object(G, "over_ceiling", lambda: True), patch.object(M, "period", lambda *a, **k: None):
        r = S._butce_nedeni()
    check("tavan" in r and "ay dönene kadar" in r, f"ceiling reason: {r!r}")
    src = (ROOT / "core" / "mind" / "self_act.py").read_text(encoding="utf-8")
    check("yarın sürdürebilirsin" not in src, "stale text removed")


def main():
    empty_model_answer_is_silence_not_a_canned_line()
    esc_stop_is_worded_from_the_fact()
    cancel_result_is_a_mark()
    background_cancel_has_no_canned_sentence()
    own_work_budget_reason_is_true()
    print(f"HONEST VOICE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
