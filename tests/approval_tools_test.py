"""Faz E — günlük işler onaysız (close_app, ADR-030) + onay ayrıştırıcı (G-SEC ölçüt a, ADR-013).

Canlı test 2026-11-18: "Operayı kapatır mısın?" → run_powershell Stop-Process → onay istendi; Eray
"Onaylıyorum" dedi → ret sayıldı ("onayla" alt dizesi yok). Ayrıca "yapma"/"devam etme" onay sayılıyordu.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_parser():
    from mind import approval as A

    for yes in ("Evet.", "Onaylıyorum.", "onayla", "tamam yap", "olur", "devam", "kabul ediyorum", "evet onaylıyorum"):
        check(A.parse(yes), f"onay: {yes!r}")
    for no in ("Yapma.", "devam etme", "hayır", "iptal", "dur", "onaylamıyorum", "istemiyorum", "vazgeç",
               "evet ama yapma", "tamam hayır", "", "hmm", "ne?", "bilmiyorum"):
        check(not A.parse(no), f"ret/belirsiz: {no!r}")
    q = A.question("run_powershell", {"command": "Remove-Item C:/x.txt"})
    # Canlı test 3b: soru ham komutu/tam yolu okuyordu ("saçma şeyler"). Araç İNSAN dilinde + etki + hedefin adı.
    check("PowerShell" in q and "KALICI" in q and "x.txt" in q, f"soru araç + etki + hedef: {q}")
    check("Remove-Item" not in q and "run_powershell" not in q and "C:/" not in q, f"ham komut/yol okunmaz: {q}")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check('("evet", "onayla", "tamam", "olur", "yap", "devam")' not in src
          and '("evet", "onayla", "tamam", "olur", "yap")' not in src, "eski alt dize ayrıştırıcı kalmadı")
    check(src.count("approval.parse(") >= 2, "sesli ve arka plan onayı aynı ayrıştırıcı")


def test_policy():
    from core.brain_exec import ToolExecutorMixin
    from core import brain_tools, tool_policy

    m = ToolExecutorMixin()
    check(m._needs_approval("close_app", {"target": "opera"}) is False, "close_app onaysız (R1)")
    check(m._needs_approval("run_powershell", {"command": "Remove-Item C:/x.txt"}) is True, "silme onaylı (R2)")
    check(m._needs_approval("run_powershell", {"command": "Get-Process opera | Stop-Process -Force"}) is True,
          "zorla süreç öldürme hâlâ onaylı")
    names = {t["function"]["name"] for t in brain_tools.TOOLS} if hasattr(brain_tools, "TOOLS") else set()
    src = (ROOT / "core" / "brain_tools.py").read_text(encoding="utf-8")
    check('"name": "close_app"' in src and "Stop-Process" in src, f"şema + kullanım kuralı ({len(names)})")
    a = tool_policy.advice("Operayı kapatır mısın")
    check(a["rule"] == "close_app" and "close_app" in a["tools"], f"kapatma isteği → close_app: {a}")
    check(tool_policy.advice("şu sekmeyi kapat")["rule"] != "close_app", "sekme kapatma tüm tarayıcıyı kapatmaz")
    check(len(tool_policy.ALWAYS) <= 11, "çekirdek liste şişmedi")


def test_tasks_timeout():
    from core import tasks

    check(tasks.APPROVAL_TIMEOUT_SEC > 0, "arka plan onayında zaman aşımı = ret")
    src = (ROOT / "core" / "tasks.py").read_text(encoding="utf-8")
    check("ev.wait(timeout=APPROVAL_TIMEOUT_SEC)" in src, "sonsuz bekleme yok")


def test_close_app_logic():
    from tools import close_app as C

    wins = {1: "Komik video - YouTube - Opera", 2: "opera notları.txt - Not Defteri", 3: "Jarvis 3D", 4: "Dosya Gezgini"}
    procs = {1: (100, "opera.exe"), 2: (200, "notepad.exe"), 3: (os.getpid(), "python.exe"), 4: (300, "explorer.exe")}
    with patch("tools.window_state.list_windows", lambda: dict(wins)), \
            patch.object(C, "_proc_name", lambda h: procs[h]), \
            patch.object(C, "_own_hwnds", lambda: {3}):
        found = C.find_windows("opera")
        check([w[0] for w in found] == [1], f"süreç adı önce (Not Defteri'ndeki 'opera' değil): {found}")
        check(C.find_windows("Not Defteri") and C.find_windows("Not Defteri")[0][0] == 2, "alias/başlık")
        check(not C.find_windows("jarvis"), "Lucy kendi penceresini kapatmaz")
        check(not C.find_windows("dosya gezgini"), "sistem süreci (explorer) korunur")
        check(C.close_app("olmayanuygulama").startswith("BULUNAMADI"), "bulunamadı dürüstçe söylenir")
        if sys.platform == "win32":
            with patch("ctypes.windll.user32.PostMessageW", lambda *a: 1), \
                    patch.object(C, "_alive", lambda h: True), patch.object(C, "VERIFY_SEC", 0.3):
                out = C.close_app("opera")
            check(out.startswith("DOĞRULANAMADI"), f"kapanmadıysa 'kapandı' denmez: {out}")
            with patch("ctypes.windll.user32.PostMessageW", lambda *a: 1), patch.object(C, "_alive", lambda h: False):
                out = C.close_app("opera")
            check(out.startswith("KAPANDI (doğrulandı)"), out)


def main():
    for fn in (test_parser, test_policy, test_tasks_timeout, test_close_app_logic):
        fn()
    print(f"ONAY + GUNLUK ARAC TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
