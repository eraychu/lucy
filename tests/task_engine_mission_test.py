"""ADR-041 S1 — Görev Motoru temeli: görev durumu, çalışma klasörü, süreç ve doğrulayıcılar.

Gerçek süreç çalıştırır (geçici klasörde, kısa Python betikleri); pencere açmaz, ağ kullanmaz.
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

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def mission_state():
    from core.task_engine.mission import Check, MissionStore, PhaseError, Step

    store = MissionStore(tempfile.mkdtemp(prefix="missions_"))
    m = store.create("Basit bir satranç oyunu yap")
    check(m.id == "M1" and m.phase == "planlanıyor" and m.active, "yeni görev planlanıyor")
    check(store.new_id() == "M2", "kimlik artar")
    m.steps = [Step(0, "Proje iskeleti", checks=[Check("file_exists", {"path": "main.py"})]),
               Step(1, "Hamle kuralları")]
    m.success_criteria = [Check("py_compiles", {})]
    m.set_phase("yürütülüyor", "plan hazır")
    try:
        m.set_phase("tamamlandı")
    except PhaseError:
        check(True, "kanıt aşaması atlanamaz (yürütülüyor → tamamlandı yok)")
    else:
        raise AssertionError("yürütülüyor → tamamlandı izinli olmamalı")
    m.add_evidence(m.steps[0].checks[0], True, "main.py 120 bayt")
    check("adım 1/2" in m.progress_line() and "main.py" in m.progress_line(), f"ilerleme satırı: {m.progress_line()}")
    check(m.granted("calistir") is None, "sorulmamış onay None")
    m.remember_grant("calistir", "*", True)
    m.remember_grant("pip", "pygame", False)
    check(m.granted("calistir", "main.py") is True and m.granted("pip", "pygame") is False,
          "görev içi onay belleği: joker onay, ret hatırlanır")
    m.add_note("tahta kenarında harfler olsun")
    check(m.pending_notes() == ["tahta kenarında harfler olsun"], "Eray'ın notu kuyrukta")
    m.mark_notes_applied()
    check(m.pending_notes() == [], "not uygulandı")
    store.save(m)
    back = store.load("M1")
    check(back is not None and back.to_dict() == m.to_dict(), "JSON gidiş-dönüş birebir")
    check(isinstance(back.steps[0].checks[0], Check), "iç içe veri yapıları geri kurulur")
    m.set_phase("doğrulanıyor")
    m.set_phase("tamamlandı", "ölçütler geçti")
    check(not m.active and "tamamlandı" in m.progress_line(), "bitmiş görev etkin değil")
    try:
        m.set_phase("yürütülüyor")
    except PhaseError:
        check(True, "tamamlanmış görev yeniden yürütülemez")
    store.save(m)
    m2 = store.create("yılan oyunu")
    m2.set_phase("yürütülüyor")
    store.save(m2)
    changed = store.restart_scan()
    check([x.id for x in changed] == ["M2"] and store.load("M2").phase == "yarıda_kaldı",
          "yeniden başlatmada yalnız bitmemiş görev yarıda kalır")
    check(store.load("M1").phase == "tamamlandı", "bitmiş görev değişmez")
    try:
        from core.task_engine.mission import Mission
        Mission.from_dict({**m.to_dict(), "schema_version": 99})
    except ValueError:
        check(True, "daha yeni şema reddedilir")


def workspace_rules():
    from core.task_engine import workspace as W

    check(W.slugify("Basit bir Satranç oyunu yap!") == "basit-bir-satranc-oyunu-yap", "Türkçe ad")
    check(W.slugify("???") == "proje", "boş ad")
    base = Path(tempfile.mkdtemp(prefix="ws_root_"))
    a = W.create("satranç", base=base, now=0)
    b = W.create("satranç", base=base, now=0)
    check(a.exists() and b.exists() and a != b and b.name.endswith("-2"), "aynı ad çakışmaz")
    check(W.resolve_in(a, "src/oyun.py") == (a / "src" / "oyun.py").resolve(), "göreli yol içeride")
    for bad in ("..\\disari.txt", "../../x.py", str(base / "baska.txt"), "C:\\Windows\\win.ini"):
        try:
            W.resolve_in(a, bad)
        except W.WorkspaceError:
            check(True, f"dışarı çıkış reddedildi: {bad}")
        else:
            raise AssertionError(f"dışarı çıkış kabul edildi: {bad}")
    check(W.is_core_path(ROOT / "core" / "brain.py") and W.is_core_path(ROOT / "main.py"), "CORE yolu")
    check(W.is_core_path(ROOT / "core" / ".." / "tools" / "local.py"), "dolambaçlı CORE yolu")
    check(not W.is_core_path(ROOT / "data" / "x.json") and not W.is_core_path(a / "main.py"), "data/ ve proje serbest")


def processes():
    from core.task_engine import proc
    from core.tool_result import classify

    ws = Path(tempfile.mkdtemp(prefix="proc_"))
    r = proc.run(["{python}", "-c", "print('merhaba ş')"], ws, timeout=30)
    check(r.ok and "merhaba ş" in r.out and r.text().startswith("TAMAM (çıkış 0)"), f"başarılı süreç: {r.text()[:80]}")
    r = proc.run(["python", "-c", "import sys; sys.exit(3)"], ws, timeout=30)
    check(not r.ok and r.text().startswith("BAŞARISIZ (çıkış 3)") and classify(r.text()).status == "error",
          "çıkış kodu ≠ 0 artık hata sınıflanır")
    child_file = ws / "child.pid"
    script = ("import subprocess, sys, time\n"
              "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
              f"open(r'{child_file}', 'w').write(str(c.pid))\n"
              "time.sleep(60)\n")
    (ws / "ebeveyn.py").write_text(script, encoding="utf-8")
    r = proc.run(["python", "ebeveyn.py"], ws, timeout=3)
    time.sleep(0.8)
    child = int(child_file.read_text()) if child_file.exists() else 0
    check(r.timed_out and classify(r.text()).status == "timeout", "süre aşımı sınıflanır")
    check(child and not proc.alive(child), "zaman aşımında süreç AĞACI öldü (torun süreç yaşamıyor)")
    ev = threading.Event()
    threading.Timer(1.0, ev.set).start()
    r = proc.run(["python", "-c", "import time; time.sleep(30)"], ws, timeout=60, cancel_event=ev)
    check(r.cancelled and r.secs < 10 and classify(r.text()).status == "error", "iptal süreci durdurur")


def verifiers():
    from core.task_engine import verify as V
    from core.task_engine.mission import Check

    ws = Path(tempfile.mkdtemp(prefix="verify_"))
    (ws / "main.py").write_text("print('oyun')\n", encoding="utf-8")
    (ws / "bozuk.py").write_text("def f(:\n  pass\n", encoding="utf-8")
    (ws / "yasar.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    (ws / "coker.py").write_text("raise RuntimeError('tahta yok')\n", encoding="utf-8")
    check(V.run_check(Check("file_exists", {"path": "main.py"}), ws)[0] is True, "dosya var")
    check(V.run_check({"kind": "file_exists", "params": {"path": "yok.py"}}, ws)[0] is False, "dosya yok")
    check(V.run_check(Check("file_contains", {"path": "main.py", "text": "OYUN"}), ws)[0] is True, "içerik (harf duyarsız)")
    ok, detail = V.run_check(Check("py_compiles", {}), ws)
    check(ok is False and "bozuk.py" in detail and "satır 1" in detail, f"derleme hatası yeriyle: {detail}")
    check(V.run_check(Check("py_compiles", {"glob": "main.py"}), ws)[0] is True, "tek dosya derlenir")
    check(V.run_check(Check("cmd_exit0", {"cmd": ["python", "main.py"]}), ws)[0] is None,
          "çalıştırma onayı yoksa kod çalışmaz (None = bakılamadı)")
    spawned = []
    ctx = V.VerifyContext(allow_run=lambda _c: True, on_spawn=spawned.append)
    check(V.run_check(Check("cmd_exit0", {"cmd": ["python", "main.py"]}), ws, ctx)[0] is True, "komut 0 çıkış")
    check(V.run_check(Check("cmd_exit0", {"cmd": ["python", "bozuk.py"]}), ws, ctx)[0] is False, "bozuk komut")
    ok, detail = V.run_check(Check("process_survives", {"cmd": ["python", "yasar.py"], "secs": 1.5}), ws, ctx)
    check(ok is True and spawned and not __import__("core.task_engine.proc", fromlist=["x"]).alive(spawned[-1]),
          f"süreç yaşadı ve sonra öldürüldü: {detail}")
    ok, detail = V.run_check(Check("process_survives", {"cmd": ["python", "coker.py"], "secs": 3}), ws, ctx)
    check(ok is False and "tahta yok" in detail, f"çöken program yakalanır: {detail}")
    check(V.run_check(Check("file_exists", {"path": "..\\..\\x"}), ws)[0] is False, "klasör dışı yol kanıt sayılmaz")
    check(V.run_check(Check("uydurma", {}), ws)[0] is False, "bilinmeyen doğrulayıcı")
    check(V.run_check(Check("file_exists", {"yol": "x"}), ws)[0] is False, "yanlış parametre")
    check(V.run_check(Check("window_title", {"contains": "lucy_eval_olmayan_pencere_xyz", "wait": 0}), ws)[0] is False,
          "olmayan pencere")
    d = V.describe()
    check(all(k in d for k in ("file_exists", "py_compiles", "process_survives", "window_title")), "planlayıcı listesi")


def main():
    mission_state()
    workspace_rules()
    processes()
    verifiers()
    print(f"GOREV MOTORU S1 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
