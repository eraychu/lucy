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
    t_end = time.monotonic() + 15.0  # engineering bound: poll until the grandchild is gone (or never started)
    child = 0
    while time.monotonic() < t_end:
        child = int(child_file.read_text() or 0) if child_file.exists() else 0
        if child and not proc.alive(child):
            break
        time.sleep(0.05)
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


def schema_v2():
    """T4a: schema v2 in one bump, v1 migration with backup, in-flight step marker, terminal files to done/."""
    import json

    from core import data_paths
    from core.task_engine.mission import SCHEMA_VERSION, Check, Mission, MissionStore, PhaseError, Step

    check(SCHEMA_VERSION == 2, "şema 2")
    saved = os.environ.pop("JARVIS_MISSIONS_DIR", None)
    try:
        default_root = MissionStore().root
        check(default_root != ROOT / "data" / "missions" and default_root.is_dir(),
              f"kök data_paths üzerinden (testte gerçek data/ değil): {default_root}")
    finally:
        if saved is not None:
            os.environ["JARVIS_MISSIONS_DIR"] = saved
    check(not data_paths.real_data(), "test süreci gerçek veriye yazmaz")

    root = Path(tempfile.mkdtemp(prefix="missions_v2_"))
    store = MissionStore(root)
    m = store.create("rapor hazırla")
    for f, v in (("kind", "gorev"), ("parent_id", ""), ("alt_isler", []), ("oncelik", "normal"), ("depends_on", []),
                 ("on_dep_fail", "sor"), ("fuse", {}), ("anlatildi", False), ("denenen_yontemler", []),
                 ("arastirma", {}), ("elestiri", []), ("maliyet", {}), ("bilinen_eksikler", []), ("beceri_ref", ""),
                 ("bekleyen_onaylar", [])):
        check(getattr(m, f) == v, f"v2 alanı varsayılanı: {f}")
    check(m.sira_t > 0 and m.schema_version == 2, "sıra zamanı ve sürüm")

    # v1 file → migrated in memory, v1 original kept as a backup before the first v2 write
    v1 = {"id": "M7", "goal": "eski iş", "created": 100.0, "updated": 101.0, "phase": "yürütülüyor",
          "steps": [{"idx": 0, "title": "a", "status": "çalışıyor"}], "schema_version": 1, "untrusted": True}
    (root / "M7.json").write_text(json.dumps(v1, ensure_ascii=False), encoding="utf-8")
    old = store.load("M7")
    check(old is not None and old.schema_version == 2 and old.sira_t == 100.0 and old.oncelik == "normal"
          and old.depends_on == [] and old.steps[0].inflight is None, "v1 dosyası v2'ye taşınır (eksik alan varsayılan)")
    check(old.yetki is not None and old.koken == {"seen": True}, "Görev 9 öncesi köken göçü korunur")
    store.save(old)
    bak = root / "M7.v1.bak"
    check(bak.exists() and json.loads(bak.read_text(encoding="utf-8"))["schema_version"] == 1,
          "ilk v2 yazımından önce v1 yedeği alınır")
    check(json.loads((root / "M7.json").read_text(encoding="utf-8"))["schema_version"] == 2, "diskte v2")
    check(Mission.from_dict({**v1, "oncelik": "uydurma", "kind": "x", "on_dep_fail": "y"}).oncelik == "normal",
          "bilinmeyen öncelik varsayılana döner")

    # queued phase
    q = store.create("sonra yapılacak", oncelik="kendi", depends_on=[m.id])
    check(q.phase == "planlanıyor" and q.oncelik == "kendi" and q.depends_on == [m.id], "create v2 alanlarını alır")
    q2 = Mission(id="Q", goal="g", phase="sırada")
    check(q2.active and "sırada" in q2.progress_line(), "sırada etkin ve okunur")
    q2.set_phase("planlanıyor", "kabul")
    try:
        Mission(id="Q3", goal="g", phase="sırada").set_phase("yürütülüyor")
    except PhaseError:
        check(True, "sırada → yürütülüyor atlanamaz (önce plan)")
    else:
        raise AssertionError("sırada → yürütülüyor izinli olmamalı")

    # in-flight marker: set before a run, cleared only when the attempt is recorded
    m.steps = [Step(0, "dosya gönder", checks=[Check("file_exists", {"path": "x"})]), Step(1, "özet")]
    m.set_phase("yürütülüyor")
    st = m.steps[0]
    m.begin_step(st)
    check(st.status == "çalışıyor" and st.inflight and st.inflight["deneme"] == 1, "adım başlarken işaret konur")
    store.save(m)
    m.record_attempt(st, {"ok": False, "summary": "olmadı"})
    check(st.inflight is None and st.attempts[-1]["ok"] is False and "t" in st.attempts[-1], "deneme kaydı işareti siler")
    m.begin_step(st)
    check(st.inflight["deneme"] == 2, "ikinci deneme numarası")
    store.save(m)
    # simulated crash: reload from disk, restart_scan keeps the marker
    store.restart_scan()
    back = store.load(m.id)
    check(back.phase == "yarıda_kaldı" and back.interrupted_steps() == [back.steps[0]]
          and back.steps[0].inflight["deneme"] == 2, "yeniden başlatma işareti korur: yarım adım bilinir")
    s0 = back.steps[0]
    back.settle_interrupted(s0, verified=True)
    check(s0.status == "doğrulandı" and s0.inflight is None and back.cursor == 1 and s0.attempts[-1]["kesildi"],
          "doğrulayıcı geçerse yarım adım yeniden çalıştırılmaz")
    back2 = store.load(m.id)
    s1 = back2.steps[0]
    back2.settle_interrupted(s1, verified=False)
    check(s1.status == "bekliyor" and s1.inflight is None and s1.attempts[-1]["kesildi"]
          and s1.attempts[-1]["ok"] is False and back2.cursor == 0, "doğrulanmazsa kesinti kaydedilir, adım bekler")
    check(back2.interrupted_steps() == [], "işaret temizlendi")

    # terminal missions move to done/; active() scans only live files; load still finds them
    t = store.create("biten iş")
    t.set_phase("yürütülüyor")
    t.set_phase("doğrulanıyor")
    t.set_phase("tamamlandı", "ok")
    store.save(t)
    check(not (root / f"{t.id}.json").exists() and (root / "done" / f"{t.id}.json").exists(),
          "bitmiş görev done/ klasörüne taşınır")
    check(store.load(t.id) is not None and store.load(t.id).phase == "tamamlandı", "done/ içinden de okunur")
    check(t.id not in [x.id for x in store.active()] and t.id in [x.id for x in store.all()], "active canlı, all hepsi")
    nid = store.new_id()
    check(int(nid[1:]) > int(t.id[1:]), f"kimlik done/ içindekileri de sayar: {nid}")
    # stray terminal file left in live dir (crash between write and move) is swept by active()
    stray = Mission(id="M90", goal="g", phase="vazgeçildi")
    (root / "M90.json").write_text(json.dumps(stray.to_dict(), ensure_ascii=False), encoding="utf-8")
    store.active()
    check(not (root / "M90.json").exists() and (root / "done" / "M90.json").exists(), "artık bitmiş dosya süpürülür")
    # corrupt JSON is preserved as .bak, not lost, and never parsed again
    (root / "M95.json").write_text("{yarım", encoding="utf-8")
    check(store.load("M95") is None and (root / "M95.corrupt.bak").exists() and not (root / "M95.json").exists(),
          "bozuk dosya yedeklenir")
    check(int(store.new_id()[1:]) > 95, "kenara alınan dosyanın kimliği yeniden kullanılmaz")
    (root / "M96.json").write_bytes(b"\xff\xfe\x00bozuk")
    check(store.load("M96") is None and (root / "M96.corrupt.bak").exists(), "çözülemeyen bayt da bozuk sayılır")
    (root / "M97.json").write_text("[1, 2]", encoding="utf-8")
    check(store.load("M97") is None and (root / "M97.corrupt.bak").exists(), "nesne olmayan JSON bozuk sayılır")
    # a v1 file already in done/ is backed up too before its first v2 write
    (root / "done" / "M98.json").write_text(json.dumps({**v1, "id": "M98", "phase": "tamamlandı"}, ensure_ascii=False),
                                            encoding="utf-8")
    d98 = store.load("M98")
    d98.anlatildi = True
    store.save(d98)
    bak98 = root / "done" / "M98.v1.bak"
    check(bak98.exists() and json.loads(bak98.read_text(encoding="utf-8"))["schema_version"] == 1
          and json.loads((root / "done" / "M98.json").read_text(encoding="utf-8"))["anlatildi"] is True,
          "done/ içindeki v1 dosyası da yedeklenir")
    # newer schema: not parsed, not touched
    (root / "M99.json").write_text(json.dumps({**v1, "id": "M99", "schema_version": 9}), encoding="utf-8")
    check(store.load("M99") is None and (root / "M99.json").exists(), "daha yeni şema dokunulmadan kalır")


def long_goal_roundtrip():
    from core.task_engine.mission import MissionStore

    store = MissionStore(tempfile.mkdtemp(prefix="missions_long_"))
    body = "Uzun hedef: " + " ".join(f"adım{i:03d}" for i in range(90)) + " SON"
    m = store.create(f"  {body}  ")
    check(len(body) > 500, f"test hedefi 500 karakterden uzun: {len(body)}")
    check(m.goal == body, f"uzun hedef kırpılmadan saklanır: {len(m.goal)}")
    back = store.load(m.id)
    check(back is not None and back.goal == body, "uzun hedef diskten birebir geri okunur")


def main():
    mission_state()
    long_goal_roundtrip()
    schema_v2()
    workspace_rules()
    processes()
    verifiers()
    print(f"GOREV MOTORU S1 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
