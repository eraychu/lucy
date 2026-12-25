"""Doğrulayıcı kanıt sözleşmesi: boş seçici/metin reddi, pencere eşleşmesi, gecikmeli eşleşme ve iptal.

Gerçek pencere açmaz; pencere listesini sahte bir kaynakla değiştirir.
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))


def _with_windows(fake, run):
    """tools.window_state.list_windows'u geçici olarak `fake` ile değiştirip `run()` koşar."""
    from tools import window_state

    old = window_state.list_windows
    window_state.list_windows = fake
    try:
        return run()
    finally:
        window_state.list_windows = old


def test_file_contains_bos_metin_reddedilir():
    from core.task_engine import verify as V

    ws = Path(tempfile.mkdtemp(prefix="verify_bos_"))
    (ws / "not.txt").write_text("merhaba dünya\n", encoding="utf-8")
    for text in ("", "   ", "\t\n"):
        ok, detail = V.run_check({"kind": "file_contains", "params": {"path": "not.txt", "text": text}}, ws)
        assert ok is False, f"boş metin kanıt olmamalı: {text!r} -> {ok}"
        assert "boş" in detail, f"Türkçe açıklama beklenir: {detail}"
    ok, detail = V.run_check({"kind": "file_contains", "params": {"path": "not.txt", "text": "DÜNYA"}}, ws)
    assert ok is True and "var" in detail, f"geçerli metin eşleşmeli: {detail}"
    ok, detail = V.run_check({"kind": "file_contains", "params": {"path": "not.txt", "text": "yok"}}, ws)
    assert ok is False and "yok" in detail, f"olmayan metin kanıt olmamalı: {detail}"


def test_window_title_bos_secici_reddedilir():
    from core.task_engine import verify as V

    ws = Path(tempfile.mkdtemp(prefix="verify_pencere_bos_"))
    calls = []

    def fake():
        calls.append(1)
        return {1: "Belge - Not Defteri"}

    for contains in ("", "   ", "\t"):
        ok, detail = _with_windows(
            fake,
            lambda c=contains: V.run_check({"kind": "window_title", "params": {"contains": c, "wait": 1}}, ws),
        )
        assert ok is False, f"boş seçici tüm başlıklara uymamalı: {contains!r} -> {ok}"
        assert "boş" in detail, f"Türkçe açıklama beklenir: {detail}"
    assert not calls, "boş seçici pencereleri hiç taramamalı"


def test_window_title_gecerli_kontrol():
    from core.task_engine import verify as V

    ws = Path(tempfile.mkdtemp(prefix="verify_pencere_"))
    titles = {7: "proje.py - Visual Studio Code", 9: "Belge - Not Defteri"}

    ok, detail = _with_windows(
        lambda: dict(titles),
        lambda: V.run_check({"kind": "window_title", "params": {"contains": "VİSUAL studio", "wait": 1}}, ws),
    )
    assert ok is True and "Visual Studio Code" in detail, f"geçerli başlık eşleşmeli: {detail}"
    ok, detail = _with_windows(
        lambda: dict(titles),
        lambda: V.run_check({"kind": "window_title", "params": {"contains": "olmayan_baslik_xyz", "wait": 0}}, ws),
    )
    assert ok is False and "yok" in detail, f"eşleşmeyen başlık kanıt olmamalı: {detail}"


def test_window_title_gecikmeli_eslesme():
    from core.task_engine import verify as V

    ws = Path(tempfile.mkdtemp(prefix="verify_pencere_gecikme_"))
    polls = []

    def fake():
        polls.append(time.monotonic())
        if len(polls) < 3:
            return {}
        return {3: "Hazır - Proje"}

    t0 = time.monotonic()
    ok, detail = _with_windows(
        fake,
        lambda: V.run_check({"kind": "window_title", "params": {"contains": "proje", "wait": 4}}, ws),
    )
    elapsed = time.monotonic() - t0
    assert ok is True and "Hazır - Proje" in detail, f"gecikmeli pencere yakalanmalı: {detail}"
    assert len(polls) >= 3, f"pencere yeniden yoklanmalı: {len(polls)}"
    assert elapsed < 4, f"erken eşleşince bekleme bitmeli: {elapsed:.2f} sn"


def test_window_title_iptal_duyarli():
    from core.task_engine import verify as V

    ws = Path(tempfile.mkdtemp(prefix="verify_pencere_iptal_"))
    calls = []

    def fake():
        calls.append(1)
        return {}

    # Önceden iptal edilmiş bağlam: hiç taramadan hızlı döner.
    ev = threading.Event()
    ev.set()
    t0 = time.monotonic()
    ok, detail = _with_windows(
        fake,
        lambda: V.run_check(
            {"kind": "window_title", "params": {"contains": "pencere", "wait": 10}},
            ws,
            V.VerifyContext(cancel_event=ev),
        ),
    )
    assert ok is False and "iptal" in detail, f"iptal edilmiş arama kanıt olmamalı: {detail}"
    assert time.monotonic() - t0 < 1.0, "önceden iptal edilmiş arama beklemeden dönmeli"
    assert not calls, "önceden iptal edilmiş arama pencere listesini taramamalı"

    # Arama sırasında iptal: bekleme süresi dolmadan döner.
    calls.clear()
    ev2 = threading.Event()
    timer = threading.Timer(0.2, ev2.set)
    timer.start()
    t0 = time.monotonic()
    try:
        ok, detail = _with_windows(
            fake,
            lambda: V.run_check(
                {"kind": "window_title", "params": {"contains": "pencere", "wait": 10}},
                ws,
                V.VerifyContext(cancel_event=ev2),
            ),
        )
    finally:
        timer.cancel()
    elapsed = time.monotonic() - t0
    assert ok is False and "iptal" in detail, f"iptal edilen arama kanıt olmamalı: {detail}"
    assert elapsed < 2.0, f"iptal bekleme süresini kesmeli: {elapsed:.2f} sn"
    assert len(calls) <= 2, f"iptal sonrası yoklama durmalı: {len(calls)}"


def main():
    tests = [
        test_file_contains_bos_metin_reddedilir,
        test_window_title_bos_secici_reddedilir,
        test_window_title_gecerli_kontrol,
        test_window_title_gecikmeli_eslesme,
        test_window_title_iptal_duyarli,
    ]
    for test in tests:
        test()
        print(f"  ok  {test.__name__}")
    print(f"mission_verifier_evidence_test: {len(tests)} test geçti")


if __name__ == "__main__":
    main()
