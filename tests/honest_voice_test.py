"""6c honesty, canned lines: where a turn has something to say, she says it through the one speech path from the FACT
(`core/live_voice`); two empty replies give a delivery notice; a cancel result is a mark, not her sentence; a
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


def empty_model_answer_reports_delivery_failure():
    from core import brain as B

    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(""))
    with patch.object(B, "remember_reply") as rem, patch.object(B, "_after_lucy_reply") as after:
        (out, _skill) = _turn(j, "naber", skip_critic=False)
    from core.turn import pull
    check(out == pull._UNABLE, f"an explicit delivery failure: {out!r}")
    check(len(reqs) == 2, f"one retry, then notice: {len(reqs)} requests")
    check(rem.call_count == after.call_count == 1, "only the delivered notice is remembered")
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
    check(out.detail == "Görev sonuç metni vermeden sona erdi.",
          f"an empty result carries explicit incomplete status, not a success sentence: {out!r}")


def background_read_outcomes():
    from core.tasks import BackgroundTaskFailure

    def case(results):
        def script(kw, n):
            if n > len(results):
                return Msg("İşçi raporu")
            return Msg("", [H.Call(str(n), "read_file", {"path": f"{n}.txt"})])

        values = iter(results)
        j, _, ran = fake_jarvis(script, tool_fn=lambda name, args: next(values))
        out, _ = patched(lambda: j.run_background_task("Dosyadan oku"))
        check(len(ran) == len(results), "the worker actually tried the reads")
        return out

    check(isinstance(case(["Hata: erişilemedi"]), BackgroundTaskFailure), "failed read with text is not completed")
    check(isinstance(case(["HATA: x", "Araç hatası: y"]), BackgroundTaskFailure), "all attempts failed")
    check(case(["Hata: x", "34"]) == "İşçi raporu", "a successful alternative still works")
    check(case([]) == "İşçi raporu", "a text-only task needs no tool")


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
    empty_model_answer_reports_delivery_failure()
    esc_stop_is_worded_from_the_fact()
    cancel_result_is_a_mark()
    background_cancel_has_no_canned_sentence()
    background_read_outcomes()
    own_work_budget_reason_is_true()
    print(f"HONEST VOICE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
