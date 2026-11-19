"""G-SEC ölçüt (c) — pano gizli bilgi süzgeci (ADR-013)."""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import secret_filter as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# Sahte ama biçimce geçerli örnekler (gerçek hesaplara ait değil).
FAKE_KEY = "sk-" + "a1B2c3D4e5F6g7H8i9J0kLmN"
FAKE_IBAN = "TR33 0006 1005 1978 6457 8413 26"       # mod-97 geçerli örnek IBAN
FAKE_CARD = "4111 1111 1111 1111"                     # test kart numarası (Luhn geçerli)
FAKE_TC = "10000000146"                               # algoritmaya uyan örnek


def test_classify():
    check(S.classify(FAKE_KEY) == "api anahtarı", "api anahtarı")
    check(S.classify(FAKE_IBAN) == "IBAN", "IBAN")
    check(S.classify(FAKE_CARD) == "kart numarası", "kart")
    check(S.classify(FAKE_TC) == "TC kimlik", "TC")
    check(S.classify("Gizli#Parola2026") == "parola benzeri", "parola benzeri")
    check(S.classify("şifre: kediler123") == "parola alanı", "parola alanı")
    for ok in ("https://www.youtube.com/watch?v=abc", "merhaba nasılsın", "C:/Users/Eraychu/Belgeler",
               "Traceback (most recent call last): ValueError", "eray@example.com", "12345678901", "4111 1111 1111 1112",
               "TR33 0006 1005 1978 6457 8413 27", "toplantı yarın 14:30'da"):
        check(S.classify(ok) == "", f"gizli sayılmaz: {ok!r}")


def test_redact_and_findings():
    txt = f"anahtarım {FAKE_KEY} ve IBAN {FAKE_IBAN} burada"
    red = S.redact(txt)
    check(FAKE_KEY not in red and "0006" not in red and "[gizli: api anahtarı]" in red and "[gizli: IBAN]" in red, red)
    f = S.findings(txt)
    check([k for k, _ in f] == ["api anahtarı", "IBAN"], f"bulgular: {f}")
    check(all(isinstance(pos, int) for _, pos in f) and FAKE_KEY not in repr(f), "bulgu gizli metni içermez")


def main():
    for fn in (test_classify, test_redact_and_findings):
        fn()
    print(f"GIZLI BILGI SUZGECI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
