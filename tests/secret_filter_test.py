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


def test_clipboard_never_stores_secret():
    from core import clipboard_watcher as W

    db = Path(tempfile.mkdtemp(prefix="clip_")) / "jarvis.db"
    with patch.object(W, "_DB_PATH", db):
        for raw in (FAKE_KEY, "Gizli#Parola2026", "normal not: süt al"):
            text, secret = W.screen_clip(raw)
            if not secret:
                W._save_clip_db(W.classify_clipboard(text), text)
        rows = [r[0] for r in sqlite3.connect(db).execute("SELECT content FROM clipboard_history")]
    check(rows == ["normal not: süt al"], f"DB'de yalnız normal metin: {rows}")
    text, secret = W.screen_clip(f"log satırı {FAKE_KEY} bitti")
    check(text == "" and secret == "api anahtarı", "kısa panodaki anahtar hiç saklanmaz")
    nl = chr(10)
    long_log = ("INFO başlatıldı" + nl) * 12 + f"istek başlığı ve anahtar {FAKE_KEY}" + nl + ("INFO bitti" + nl) * 5
    text, secret = W.screen_clip(long_log)
    check(not secret and FAKE_KEY not in text and "[gizli: api anahtarı]" in text and "INFO bitti" in text,
          "uzun metinde yalnız anahtar sansürlenir")
    with patch("tools.window_state.foreground_title", lambda: "Bitwarden - Kasa"):
        check(W._sensitive_window(), "parola yöneticisi öndeyken pano okunmaz")


def test_clipboard_get_redacts():
    from tools import local

    class _R:
        stdout = FAKE_KEY

    with patch("subprocess.run", lambda *a, **k: _R()):
        out = local.clipboard_get()
    check(FAKE_KEY not in out and "gizli bilgi" in out, f"LLM'e gitmez: {out}")


def main():
    for fn in (test_classify, test_redact_and_findings, test_clipboard_never_stores_secret, test_clipboard_get_redacts):
        fn()
    print(f"GIZLI BILGI SUZGECI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
