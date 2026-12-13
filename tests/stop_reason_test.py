"""Truthful stop actor: the arbiter's "kendi işimi bıraktım" cancel is no longer recorded as "Eray durdurdu"; old bare
labels are resolved from the log or declared unrecorded in the backlog-review context."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core.mind import autonomy
    from core.task_engine import hooks, stop_reason as sr
    from core.task_engine.mission import Mission

    got = []

    class Eng:
        def cancel(self, mid, neden=""):
            got.append((mid, neden))
            return True

        def get(self, mid):
            return None

    autonomy._engine = lambda: Eng()
    autonomy._iptal("M60", "Lucy kendi işini bıraktı: başka bir şeye geçti")
    check(got[-1][1].startswith("Lucy kendi işini bıraktı"), f"actor passed to the engine: {got}")
    check("Eray" not in got[-1][1], "no false Eray claim")

    lines = {"M60": "Lucy kendi işini bıraktı: başka bir şeye geçti", "M70": "Eray durdurdu (iş defterini kapattı)"}
    check(sr.truthful("M60", "Eray durdurdu", lines) == lines["M60"], "legacy label resolved from the log")
    check(sr.truthful("M99", "Eray durdurdu", lines) == sr.UNKNOWN, "no evidence: unrecorded, not Eray")
    check(sr.truthful("M99", "Eray durdurdu: «dur»", lines) == "Eray durdurdu: «dur»", "quoted words are evidence")
    check(sr.truthful("M99", "acil durdurma (x)", lines) == "acil durdurma (x)", "kill switch passes through")
    check(sr.truthful("M99", "bütçe doldu: ...", lines).startswith("bütçe doldu"), "budget pause passes through")

    m = Mission(id="M99", goal="arşiv", phase="vazgeçildi", failure_reason="Eray durdurdu")
    sr_lines = sr.log_lines
    sr.log_lines = lambda: {}
    try:
        d = hooks._ozet(m, 0.0)
    finally:
        sr.log_lines = sr_lines
    check("Eray durdurdu" not in d["neden_durdu"] and "kayıtlı değil" in d["neden_durdu"], d["neden_durdu"])
    print(f"DURDURMA KAYNAGI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
