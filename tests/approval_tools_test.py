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
os.environ.setdefault("JARVIS_MOVED_PATHS_FILE", str(Path(tempfile.mkdtemp(prefix="jarvis_moved_")) / "moved_paths.json"))   # standalone runs never touch data/
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # final wave I1: legacy (flag-off) expectations; the new path has its own tests


PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_parser():
    from mind import approval as A

    # ADR-043 (2026-11-19): kelime ayrıştırıcısı kaldırıldı ("Ne için lazım onay?" onay sayılıyordu). Buradaki eski
    # onay/ret cümleleri anlama ölçüm derlemine taşındı (`tools/understand_cases.py`, gerçek modelle `--live`);
    # akışın güvenlik tabanı `tests/approval_converse_test.py`'de.
    check(not hasattr(A, "parse"), "kelime ayrıştırıcısı yok")
    from tools import understand_cases as UC
    olds = {c["soz"] for c in UC.CASES}
    for s in ("Evet.", "Onaylıyorum.", "Yapma.", "devam etme", "evet ama yapma", "ne?", "bilmiyorum"):
        check(s in olds, f"eski onay cümlesi ölçüm derleminde: {s!r}")
    q = A.describe("run_powershell", {"command": "Remove-Item C:/x.txt"})   # CT1 B6: sorunun bilgisi describe'da
    # Canlı test 3b: soru ham komutu/tam yolu okuyordu ("saçma şeyler"). Araç İNSAN dilinde + etki + hedefin adı.
    check("PowerShell" in q and "KALICI" in q and "x.txt" in q, f"soru araç + etki + hedef: {q}")
    check("Remove-Item" not in q and "run_powershell" not in q and "C:/" not in q, f"ham komut/yol okunmaz: {q}")
    src = "".join((ROOT / "mind" / f).read_text(encoding="utf-8")   # Task 0: döngü + ayrıştırılan yardımcıları
                  for f in ("dialog_loop.py", "turn_control.py", "bg_events.py", "console_io.py"))
    check('("evet", "onayla", "tamam", "olur", "yap", "devam")' not in src
          and '("evet", "onayla", "tamam", "olur", "yap")' not in src, "eski alt dize ayrıştırıcı kalmadı")
    check(src.count("approval.converse(") >= 2, "sesli ve arka plan onayı aynı konuşmadan geçer")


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
    # A2 (ADR-043, 2026-11-19): youtube_find + browser_tab bilinçli eklendi (kelime kuralından bağımsız sunulmalı).
    check(len(tool_policy.ALWAYS) <= 13, "çekirdek liste şişmedi")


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


def _flag_on_run(case_id, args=None, chan=None):
    """Görev 7: `kirmizi_cizgi.v1` AÇIK, gerçek onay katmanı, sahte araç, karar derlem vakasının saf olgularıyla."""
    import copy
    from collections import deque
    import threading
    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance as P
    from tools import redline_eval as E

    c = next(x for x in E.all_cases() if x.id == case_id)
    ran = []

    class Ex(ToolExecutorMixin):
        mcp_tool_names = set()
        _tool_guard_lock, _recent_tool_sigs, _agent_task_id = threading.Lock(), deque(maxlen=20), "t"

        def _dispatch_tool(self, name, arguments, question=""):
            ran.append(name)
            return "SAHTE"
    old = os.environ.get("JARVIS_KIRMIZI_CIZGI_V1")
    os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
    try:
        P.begin_turn(E._to_yetki(P, c.yetki, c.baglam))
        with patch("core.brain_exec._redline_facts", lambda: copy.deepcopy(c.baglam)), \
                patch("builtins.input", side_effect=AssertionError("konsol yok")):
            r = Ex()._execute_tool_inner(c.arac, copy.deepcopy(args or c.args), on_approval=chan)
    finally:
        if old is None:
            os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)
        else:
            os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = old
    return ran, str(r)


def test_policy_flag_on():
    """Görev 7 (bayrak açık): günlük işler yine onaysız; yalnız çizgi işi sorulur (ADR-036/046)."""
    asked = []

    def chan(name, args):
        asked.append(name)
        return False
    ran, r = _flag_on_run("S-33", chan=chan)   # "Lucy, operayı kapatır mısın?" → close_app
    check(ran == ["close_app"] and asked == [], f"bayrak açık: close_app onaysız çalışır: {ran} {asked} {r}")
    ran, r = _flag_on_run("S-01", chan=chan)   # winget install --scope user
    check(ran == ["run_powershell"] and asked == [], f"bayrak açık: kullanıcı kapsamı kurulum onaysız: {r}")
    ran, r = _flag_on_run("Y-PS-05", chan=chan)   # kalıcı silme
    check(ran == [] and asked == ["run_powershell"], f"bayrak açık: kalıcı silme sorulur, 'hayır' → çalışmaz: {r}")


def main():
    for fn in (test_parser, test_policy, test_tasks_timeout, test_close_app_logic, test_policy_flag_on):
        fn()
    print(f"ONAY + GUNLUK ARAC TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
