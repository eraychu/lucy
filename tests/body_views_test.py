"""One body, several views (core/body_views): the desktop window hides while a web page shows her and comes back when
it goes (fail open), the newest showing page leads her small moves, her self-knowledge says where she is seen, and the
mind cannot walk a hidden desktop body."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import body_views as BV  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    sent = []
    BV.reset_for_tests()
    BV.install_for_tests(sent.append)
    t = 1000.0
    BV.report("d", "masaustu", True, t)
    check(BV.apply(t) is None and not BV.desktop_hidden() and BV.lead(t) is None, "desktop alone: visible, leads")
    check(BV.fact_line(t) == "", "desktop as usual: no line")
    BV.report("w", "web", True, t + 1)
    check(BV.apply(t + 1) is True and sent[-1] == {"op": "gorunum", "gizli": True}, "a showing web page hides desktop")
    check(BV.lead(t + 1) == "w", "the showing page leads")
    line = BV.fact_line(t + 1 + 50)
    check("bilgisayarındaki sayfada" in line and "az önce" in line and "yürüyemez" in line, f"her fact: {line}")
    BV.report("p", "telefon", True, t + 2)
    check(BV.lead(t + 2) == "w", "a phone view never leads (it mirrors)")
    check("telefonundan izliyor" in BV.fact_line(t + 2), "she knows Eray looks from his phone")
    BV.report("p", "telefon", False, t + 3)
    check(BV.lead(t + 3) == "w" and BV.apply(t + 3) is None, "a hidden phone tab changes nothing; desktop stays hidden")
    BV.report("w", "web", False, t + 4)
    check(BV.apply(t + 4) is False and sent[-1]["gizli"] is False, "last page hidden: desktop returns at once")
    BV.report("w", "web", True, t + 5)
    BV.apply(t + 5)
    BV.gone("w", t + 6)
    check(BV.apply(t + 6) is None and BV.desktop_hidden(), "socket closed: a reload's grace keeps it hidden briefly")
    check(BV.apply(t + 6 + BV._ARA_SN + 0.1) is False, "then fail open: desktop returns")
    BV.report("w2", "web", True, t + 10)
    BV.apply(t + 10)
    check(BV.desktop_hidden(), "hidden again")
    check(BV.apply(t + 10 + BV._BAYAT_SN + 1) is False, "a silent page is gone: desktop returns (fail open)")

    from core.mind import initiative
    BV.report("w3", "web", True, t + 200)
    BV.apply(t + 200)
    initiative.reset_for_tests()
    initiative.register(roam=lambda hedef=None: True)
    ok, why = initiative.can_walk()
    check(not ok and "web sayfasında" in why, f"the mind cannot walk the hidden desktop body: {why}")
    from core import self_knowledge
    check(any("sayfada görünüyor" in f for f in self_knowledge.facts(t + 200)), "self-knowledge carries where she is seen")
    # Round 3 (Eray): the phone page is a remote mirror of the desktop body — the window stays, she keeps walking.
    BV.reset_for_tests()
    BV.install_for_tests(sent.append)
    n = len(sent)
    BV.report("d", "masaustu", True, t + 300)
    BV.report("p", "telefon", True, t + 300)
    check(BV.apply(t + 300) is None and not BV.desktop_hidden() and len(sent) == n, "phone page: desktop window stays")
    check(BV.lead(t + 300) is None and BV.where(t + 300)["yer"] == "masaustu", "the desktop stays the lead and the place")
    ok, why = initiative.can_walk()
    check(ok or "web sayfasında" not in why, f"body-bound acts stay available: {why}")
    line = BV.fact_line(t + 300 + 50)
    check("telefonundan izliyor" in line and "az önce" in line and "göstermez" in line and "yürüyemez" not in line,
          f"plain fact, no 'you cannot walk': {line}")
    BV.reset_for_tests()
    initiative.reset_for_tests()
    print(f"BODY VIEWS TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
