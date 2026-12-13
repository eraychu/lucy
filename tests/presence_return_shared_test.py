"""L3 (live-1): the return/absence line is news once, then known shared context (state, not a counter or clock).

Live bug: Lucy mentioned Eray's 311-minute absence in 3 of 8 replies of one session, because the presence line offered
"Eray ~311 dk yoktu; döndü" as news in every prompt of the return window. Now: once Lucy's first reply after the return
is delivered (`LUCY_SPOKE`), the return is marked shared; the line stays available (if Eray asks) but is no longer news.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
# The return publishes PRESENCE_CHANGED, which the absence log hears: keep it off the real data/absence.json
# (an empty temp log has nothing to report, so no model call either) when this file runs standalone.
os.environ.setdefault("JARVIS_ABSENCE_FILE", str(Path(tempfile.mkdtemp(prefix="jarvis_test_absence_")) / "absence.json"))

from core import presence as P  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _away_then_back(m: P.PresenceMachine, t0: float = 0.0, minutes: float = 311.0) -> float:
    m.observe(t0 + 10.0, 5.0)
    m.observe(t0 + 700.0, 690.0)                 # away (counted from the last input at t0+10)
    back = t0 + 10.0 + minutes * 60.0
    # B (2026-11-30): a return needs input that continues, not one reading
    m.observe(back - 16.0, 0.5)
    m.observe(back - 8.0, 0.5)
    m.observe(back, 0.5)                          # present again
    return back


def test_machine_marks_shared_once_spoken():
    m = P.PresenceMachine(since=0.0)
    back = _away_then_back(m)
    v = m.view(back + 5.0)
    check(v["returned"] and not v["return_shared"], f"fresh return is news: {v}")
    check(not m.note_spoken(back - 1.0), "speech before the return does not share it")
    check(m.note_spoken(back + 20.0), "first delivered reply after the return shares it")
    check(m.view(back + 30.0)["return_shared"], "shared is state")
    check(m.view(back + 30.0)["return_shared_ago_sec"] == 10, "the view says when her first line after the return went out")
    check(not m.note_spoken(back + 60.0), "already shared: nothing changes")
    check(m.view(back + 60.0)["returned"] and m.view(back + 60.0)["last_away_minutes"] is not None,
          "the facts stay available (if Eray asks)")
    # A new absence/return is new news again.
    back2 = _away_then_back(m, t0=back + 100.0, minutes=30.0)
    check(not m.view(back2 + 5.0)["return_shared"] and m.view(back2 + 5.0)["return_shared_ago_sec"] is None,
          "a new return is news again")


def test_machine_no_return_no_mark():
    m = P.PresenceMachine(since=0.0)
    check(not m.note_spoken(50.0), "no return: nothing to share")
    m.observe(10.0, 5.0)
    m.observe(700.0, 690.0)
    check(not m.note_spoken(710.0), "while away: not shared (Eray did not hear it)")


def test_prompt_line_news_then_context():
    from core import bus

    P.reset_for_tests()
    P.observe(600.0, 0.0, now=10_000.0)
    t = 9_400.0 + 311 * 60.0                     # away counted from the last input (10_000 - 600)
    P.note_voice(now=t)
    news = P.prompt_line(now=t + 10.0)
    check("döndü" in news and "311" in news, f"news line (a fact, no nudge to remark on it): {news}")
    bus.publish(bus.LUCY_SPOKE, text="Hoş geldin!", source="chat")
    after = P.prompt_line(now=t + 40.0)
    check("311" in after, f"fact still available: {after}")
    check(after != news and "ilk sözünü az önce söyledin" in after, f"carries the fact that she spoke (when): {after}")
    check("yeniden" not in after and "konuş" not in after, f"a fact, no instruction about the facts: {after}")
    P.reset_for_tests()


def main():
    for fn in (test_machine_marks_shared_once_spoken, test_machine_no_return_no_mark,
               test_prompt_line_news_then_context):
        fn()
    print(f"DONUS PAYLASILDI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
