"""Görev motoru: yeniden planlama başarı ölçütlerini düşürmez (gerçek dosyalar, geçici klasör, çevrimdışı motor).

Senaryolar: (A) ilk ölçüt doğrulanmadan ikinci plan yalnız gürültü önerir → sahte başarı yok, eski ölçüt korunur ve
son aşama dürüst başarısızdır; (B) ikinci plan yeni ölçüt ekler → eski + yeni birlikte doğrulanır, doğrulanmış ilk adım
yeniden çalışmaz; (C) yeni ölçüt gerçekten zorunludur; (D) birleştirme kanonik parametreye göre tekilleştirir, JSON /
disk turu ve eski şema kaydı uyumludur; (E) `Engine.add_note` eklemelidir; (F) yalnız yeni düzeltme açıkça
işaretlenen ölçütü değiştirebilir ve eski yazımı durdurur.
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"

from core.loop_fuse import Fuse
from core.task_engine import planner
from core.task_engine.engine import Engine
from core.task_engine.mission import Check, Mission, MissionStore, Step
from core.task_engine.voice import VoicePolicy


PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


OLD = {"kind": "file_contains", "params": {"path": "old.txt", "text": "hedef"}, "desc": "eski hedef"}
MARKER = {"kind": "file_exists", "params": {"path": "marker.txt"}}
NOISE = {"kind": "file_contains", "params": {"path": "noise.txt", "text": "gürültü"}, "desc": "gürültü"}


def plan(steps, criteria, questions=()):
    return json.dumps({"understanding": "test", "assumptions": ["varsayım"], "blocking_questions": list(questions),
                       "methods": [{"name": "Python", "pro": "kurulu", "con": "-"},
                                   {"name": "HTML", "pro": "tarayıcı", "con": "-"}],
                       "chosen": {"name": "Python", "why": "kurulu"},
                       "success_criteria": criteria, "steps": steps}, ensure_ascii=False)


def step(title, checks):
    return {"title": title, "intent": f"{title} yap", "tool_hints": ["proje_yaz"], "checks": checks}


def call(name, **args):
    return {"id": f"c{time.monotonic_ns()}", "name": name, "arguments": args}


class Worker:
    """Adım başlığına göre senaryo: script[başlık](deneme, tur) -> yanıt."""

    def __init__(self, script):
        self.script, self.calls = script, []

    def __call__(self, messages, tools):
        user = messages[1]["content"]
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", user).group(1).strip()
        attempt = 2 if "ÖNCEKİ DENEME BAŞARISIZ" in user else 1
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        self.calls.append((title, attempt, rnd))
        return self.script[title](attempt, rnd)


def done(text="tamam"):
    return {"content": text, "tool_calls": []}


def writer(writes, title, path, content):
    def run(_attempt, rnd):
        if rnd == 0:
            writes.append(title)
            return {"content": "", "tool_calls": [call("proje_yaz", path=path, content=content)]}
        return done(f"{path} yazıldı")
    return run


def make_engine(planner_answers, worker, judge_decision="vazgec", *, store=None, ws_base=None):
    seen, answers, judged, notes = [], list(planner_answers), [], []

    def planner_llm(messages):
        seen.append(messages)
        if not answers:
            raise AssertionError("planlayıcı beklenenden fazla çağrıldı")
        return answers.pop(0)

    def progress_judge(m):
        judged.append(m.id)
        return judge_decision

    eng = Engine(store or MissionStore(tempfile.mkdtemp(prefix="te_criteria_store_")),
                 planner_llm=planner_llm, worker=worker, approver=lambda _q, _m: True,
                 notifier=notes.append, env_text="- Python 3.12", ws_base=ws_base or tempfile.mkdtemp(prefix="te_criteria_ws_"),
                 run_free=False, retry_sec=0.05, wait_tries=40, voice_policy=VoicePolicy(),
                 fuse_root=Fuse("test"), progress_judge=progress_judge)
    return eng, seen, notes, judged


def criteria_tuples(items):
    return [(c.kind, c.params, c.desc) for c in items]


def false_success_regression():
    writes = []
    w = Worker({"İlk adım": writer(writes, "İlk adım", "marker.txt", "ok"),
                "Gürültü adımı": writer(writes, "Gürültü adımı", "noise.txt", "gürültü")})
    answers = [plan([step("İlk adım", [MARKER])], [OLD]),
               plan([step("Gürültü adımı", [NOISE])], [NOISE])]
    eng, seen, notes, judged = make_engine(answers, w, "vazgec")
    m = eng.start("eski hedefi koru", background=False)
    m = eng.run(m.id)

    check(len(seen) == 2, f"iki plan çağrısı: {len(seen)}")
    check(m.phase == "başarısız", f"eski ölçüt düşürülüp sahte başarı yok: {m.phase} ({m.failure_reason})")
    check("ilerlemiyorum" in m.failure_reason and "old.txt" in m.failure_reason,
          f"başarısızlık nedeni eski ölçütü dürüstçe söyler: {m.failure_reason!r}")
    check(any(e.get("tur") == "ilerleme" and e.get("karar") == "vazgec" for e in m.elestiri),
          f"ilerleme yargıcı vazgeç kararı kayıtlı: {m.elestiri}")
    check(judged == [m.id], f"yargıç bir kez çağrıldı: {judged}")
    check(m.replans == 1, f"bir yeniden plan: {m.replans}")

    crits = criteria_tuples(m.success_criteria)
    check(len(crits) == 2, f"eski + yeni ölçüt birleşti: {crits}")
    check(crits[0] == ("file_contains", OLD["params"], "eski hedef"), f"eski ölçüt aynen korunur: {crits[0]}")
    check(crits[1] == ("file_contains", NOISE["params"], "gürültü"), f"gürültü ölçütü eklendi: {crits[1]}")

    ws = Path(m.workspace)
    check(not (ws / "old.txt").exists(), "eski hedef dosyası gerçekten yok")
    check((ws / "noise.txt").read_text(encoding="utf-8") == "gürültü", "gürültü dosyası gerçekten yazıldı")

    old_ev = [e for e in m.evidence if e["check"] == "file_contains" and "old.txt" in e.get("detail", "")]
    noise_ev = [e for e in m.evidence if e["check"] == "file_contains" and "noise.txt" in e.get("detail", "")]
    check(old_ev and old_ev[-1]["ok"] is False, f"son kanıt: eski ölçüt başarısız: {old_ev}")
    check(noise_ev and noise_ev[-1]["ok"] is True, f"son kanıt: gürültü ölçütü başarılı: {noise_ev}")

    check(writes == ["İlk adım", "Gürültü adımı"], f"doğrulanmış ilk adım yeniden çalışmadı: {writes}")
    check([s.title for s in m.steps] == ["İlk adım", "Gürültü adımı"], f"ilk adım korundu: {[s.title for s in m.steps]}")
    check(m.steps[0].status == "doğrulandı", f"ilk adım doğrulanmış kalır: {m.steps[0].status}")

    check(not any(n.get("kind") == "done" for n in notes), f"tamamlandı bildirimi yok: {notes}")
    check(notes[-1]["kind"] == "failed" and "tamamlanamadı" in notes[-1]["text"],
          f"son bildirim dürüst başarısızlık: {notes[-1]}")

    prompt2 = seen[1][-1]["content"]
    check("ÖNCEKİ BAŞARI ÖLÇÜTLERİ" in prompt2 and "AYNEN korunmalı" in prompt2,
          "yeniden plan istemi önceki ölçütleri güvenilir görev durumu olarak taşır")
    check("file_contains" in prompt2 and "old.txt" in prompt2 and "hedef" in prompt2 and "eski hedef" in prompt2,
          "isteme eski ölçütün türü, parametreleri ve açıklaması girer")
    check("Bu ölçütlerin hiçbiri çıkarılamaz" in prompt2 and "hepsi bulunmalıdır" in prompt2,
          "istem ölçütlerin korunmasını açıkça ister")


def positive_control_old_and_new_merge():
    writes = []
    w = Worker({"İlk adım": writer(writes, "İlk adım", "marker.txt", "ok"),
                "Hedefi yaz": writer(writes, "Hedefi yaz", "old.txt", "hedef"),
                "Gürültüyü yaz": writer(writes, "Gürültüyü yaz", "noise.txt", "gürültü")})
    answers = [plan([step("İlk adım", [MARKER])], [OLD]),
               plan([step("Hedefi yaz", [OLD]), step("Gürültüyü yaz", [NOISE])], [NOISE])]
    eng, seen, notes, judged = make_engine(answers, w, "vazgec")
    m = eng.start("eski ve yeni ölçütü tamamla", background=False)
    m = eng.run(m.id)

    check(m.phase == "tamamlandı", f"olumlu kontrol tamamlandı: {m.phase} ({m.failure_reason})")
    check(judged == [], f"olumlu kontrolde yargıç çağrılmadı: {judged}")
    check(len(seen) == 2 and m.replans == 1, f"bir yeniden plan: {len(seen)} / {m.replans}")

    crits = criteria_tuples(m.success_criteria)
    check(len(crits) == 2 and crits[0][1]["path"] == "old.txt" and crits[1][1]["path"] == "noise.txt",
          f"eski ve yeni ölçüt birlikte: {crits}")
    check(crits[0][2] == "eski hedef" and crits[1][2] == "gürültü", "ölçüt açıklamaları korunur")
    check(writes == ["İlk adım", "Hedefi yaz", "Gürültüyü yaz"], f"her adım bir kez çalıştı: {writes}")
    check([s.title for s in m.steps] == ["İlk adım", "Hedefi yaz", "Gürültüyü yaz"],
          f"doğrulanmış ilk adım korunup yeni adımlar eklendi: {[s.title for s in m.steps]}")
    check(all(s.status == "doğrulandı" for s in m.steps), "bütün adımlar doğrulandı")

    ws = Path(m.workspace)
    check((ws / "old.txt").read_text(encoding="utf-8") == "hedef", "eski hedef dosyası yazıldı")
    check((ws / "noise.txt").read_text(encoding="utf-8") == "gürültü", "yeni ölçüt dosyası yazıldı")
    old_ok = any(e["check"] == "file_contains" and "old.txt" in e.get("detail", "") and e["ok"] for e in m.evidence)
    noise_ok = any(e["check"] == "file_contains" and "noise.txt" in e.get("detail", "") and e["ok"]
                   for e in m.evidence)
    check(old_ok and noise_ok, f"iki ölçüt de kanıtla doğrulandı: {m.evidence}")

    prompt2 = seen[1][-1]["content"]
    check("ÖNCEKİ BAŞARI ÖLÇÜTLERİ" in prompt2 and "old.txt" in prompt2 and "AYNEN korunmalı" in prompt2,
          "ikinci plan önceki ölçütleri istemde görür")
    reloaded = MissionStore(eng.store.root).load(m.id)
    check(reloaded is not None and reloaded.phase == "tamamlandı", "tamamlanan görev diskten okunur")
    check(criteria_tuples(reloaded.success_criteria) == crits, "disk turunda iki ölçüt de korunur")


def new_criterion_is_also_required():
    writes = []
    w = Worker({"İlk adım": writer(writes, "İlk adım", "marker.txt", "ok"),
                "Hedefi yaz": writer(writes, "Hedefi yaz", "old.txt", "hedef")})
    answers = [plan([step("İlk adım", [MARKER])], [OLD]),
               plan([step("Hedefi yaz", [OLD])], [NOISE])]
    eng, seen, notes, judged = make_engine(answers, w, "vazgec")
    m = eng.start("yeni ölçüt de zorunlu", background=False)
    m = eng.run(m.id)

    check(m.phase == "başarısız", f"yeni ölçüt karşılanmadan tamamlanmaz: {m.phase} ({m.failure_reason})")
    check("ilerlemiyorum" in m.failure_reason and "noise.txt" in m.failure_reason,
          f"başarısızlık nedeni yeni ölçütü söyler: {m.failure_reason!r}")
    check(len(seen) == 2 and m.replans == 1, f"iki plan: {len(seen)} / {m.replans}")
    check(len(judged) == 1, f"yargıç yeni ölçüt eksiğini gördü: {judged}")
    crits = criteria_tuples(m.success_criteria)
    check([c[1]["path"] for c in crits] == ["old.txt", "noise.txt"], f"iki ölçüt de listede: {crits}")
    ws = Path(m.workspace)
    check((ws / "old.txt").read_text(encoding="utf-8") == "hedef" and not (ws / "noise.txt").exists(),
          "eski hedef yazıldı, yeni ölçüt dosyası yok")
    old_ok = any(e["check"] == "file_contains" and "old.txt" in e.get("detail", "") and e["ok"] for e in m.evidence)
    noise_bad = [e for e in m.evidence
                 if e["check"] == "file_contains" and "noise.txt" in e.get("detail", "") and not e["ok"]]
    check(old_ok and noise_bad, f"eski ölçüt geçti, yeni ölçüt kaldı: {m.evidence}")
    check(writes == ["İlk adım", "Hedefi yaz"], f"ilk doğrulanmış adım yine çalışmadı: {writes}")


def merge_and_apply_plan():
    existing = [
        {"kind": "file_exists", "params": {"b": 2, "a": {"y": 1, "x": 2}}, "desc": "first"},
        Check(kind="file_contains", params={"path": "p.txt", "text": "x"}, desc="old"),
    ]
    proposed = [
        {"kind": "file_exists", "params": {"a": {"x": 2, "y": 1}, "b": 2}, "desc": "second"},
        {"kind": "file_exists", "params": {"a": {"x": 1, "y": 2}, "b": 2}, "desc": "nested different"},
        {"kind": "custom", "params": {"items": [1, 2]}, "desc": "ordered"},
        {"kind": "custom", "params": {"items": [2, 1]}, "desc": "reordered list"},
        {"kind": "custom", "params": {"items": [1, 2]}, "desc": "dup list"},
        {"kind": "new", "params": {}},
    ]
    merged = planner.merge_criteria(existing, proposed)
    check(len(merged) == 6, f"kanonik tekilleştirme + gerçekten yeni ölçütler: {len(merged)}")
    check(isinstance(merged[0], Check) and merged[0].desc == "first"
          and merged[0].params == {"b": 2, "a": {"y": 1, "x": 2}}, "mevcut ölçüt sırası/içeriği korunur")
    check(merged[1] == existing[1], "mevcut Check nesnesi aynen korunur")
    check([c.desc for c in merged[2:]] == ["nested different", "ordered", "reordered list", ""],
          f"yinelenen öneri atlanır, liste sırası farklı parametre sayılır: {[c.desc for c in merged]}")
    check("second" not in [c.desc for c in merged] and "dup list" not in [c.desc for c in merged],
          "mevcut kazanır; öneri içi tekrar da eklenmez")
    missing = planner.merge_criteria([], [{"kind": "file_exists"}])
    check(len(missing) == 1 and missing[0].params == {} and missing[0].desc == "",
          "eksik params/desc eski kayıtlarda varsayılana tamamlanır")

    m = Mission(id="M_APPLY", goal="hedef",
                success_criteria=[Check(kind="file_contains", params={"path": "old.txt", "text": "hedef"},
                                        desc="eski hedef")])
    m.steps = [Step(idx=0, title="doğrulanmış adım", intent="x",
                    checks=[Check(kind="file_exists", params={"path": "marker.txt"})],
                    status="doğrulandı", attempts=[{"ok": True}])]
    m.cursor = 1
    p1 = {"understanding": "yeni", "assumptions": [], "blocking_questions": [], "methods": [],
          "chosen": {"name": "Python", "why": "kurulu"}, "success_criteria": [NOISE],
          "steps": [{"title": "yeni adım", "intent": "yeni", "tool_hints": [], "checks": [NOISE]}]}
    planner.apply_plan(m, p1, keep_done=True)
    check([c.params["path"] for c in m.success_criteria] == ["old.txt", "noise.txt"],
          f"plan yalnız yeni ölçüt önerse de eskisi korunur: {criteria_tuples(m.success_criteria)}")
    check(len(m.steps) == 2 and m.steps[0].title == "doğrulanmış adım" and m.steps[0].status == "doğrulandı"
          and m.cursor == 1, "keep_done doğrulanmış adımı korur")

    p2 = {"understanding": "netleştirme", "assumptions": [], "blocking_questions": [], "methods": [],
          "chosen": {"name": "Python", "why": "kurulu"},
          "success_criteria": [
              {"kind": "file_contains", "params": {"text": "hedef", "path": "old.txt"}, "desc": "farklı açıklama"},
              NOISE,
              {"kind": "file_exists", "params": {"path": "extra.txt"}, "desc": "yeni"},
          ],
          "steps": [{"title": "yalnız yeni", "intent": "yeni", "tool_hints": [], "checks": [NOISE]}]}
    planner.apply_plan(m, p2, keep_done=False)
    check(len(m.steps) == 1 and m.steps[0].title == "yalnız yeni", "keep_done=False adımları yeniler")
    crits = criteria_tuples(m.success_criteria)
    check([c[1]["path"] for c in crits] == ["old.txt", "noise.txt", "extra.txt"],
          f"keep_done=False yolunda da ölçütler korunur: {crits}")
    check(crits[0][2] == "eski hedef", "mevcut açıklama öneri tarafından değiştirilmez")


def serialization_legacy_and_notes():
    m = Mission(id="M_JSON", goal="serileştir", success_criteria=[Check(**OLD), Check(**NOISE)])
    roundtrip = Mission.from_dict(json.loads(json.dumps(m.to_dict(), ensure_ascii=False)))
    check(criteria_tuples(roundtrip.success_criteria) == criteria_tuples(m.success_criteria),
          "JSON turu ölçütleri korur")
    root = tempfile.mkdtemp(prefix="te_criteria_json_")
    store = MissionStore(root)
    store.save(m)
    loaded = MissionStore(root).load("M_JSON")
    check(loaded is not None and criteria_tuples(loaded.success_criteria) == criteria_tuples(m.success_criteria),
          "disk turu ölçütleri korur")

    old_record = Mission.from_dict({"schema_version": 1, "id": "M_OLD", "goal": "eski",
                                    "success_criteria": [OLD], "steps": []})
    check(criteria_tuples(old_record.success_criteria) == [("file_contains", OLD["params"], "eski hedef")],
          "eski şema kaydı eksik alanlara rağmen ölçütü okur")

    eng, _seen, _notes, _judged = make_engine([], Worker({}))
    active = eng.start("notları koru", background=False)
    active.success_criteria = [Check(**OLD)]
    active.add_note("önceki not")
    eng.save(active)
    check(eng.add_note(active.id, "birinci not") is True, "add_note ilk notu ekler")
    check(eng.add_note(active.id, "ikinci not") is True, "add_note ikinci notu ekler")
    fresh = MissionStore(eng.store.root).load(active.id)
    check(fresh is not None, "not eklenen görev diskten okunur")
    check([n["text"] for n in fresh.inbox] == ["önceki not", "birinci not", "ikinci not"],
          f"add_note eklemelidir, mevcut notları silmez: {fresh.inbox}")
    check(all(n.get("applied") is False for n in fresh.inbox), "notlar uygulanmamış kalır")
    check(fresh.pending_notes() == ["önceki not", "birinci not", "ikinci not"], "bekleyen notların hepsi sırada")
    check(criteria_tuples(fresh.success_criteria) == [("file_contains", OLD["params"], "eski hedef")],
          "not eklemek başarı ölçütlerini değiştirmez")


def legacy_record_engine_and_first_plan():
    root = tempfile.mkdtemp(prefix="te_legacy_store_")
    ws_base = tempfile.mkdtemp(prefix="te_legacy_ws_")
    record = {"schema_version": 1, "id": "M1", "goal": "eski kayıt hedefi", "phase": "planlanıyor",
              "success_criteria": [OLD], "steps": []}
    Path(root, "M1.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    store = MissionStore(root)
    legacy = store.load("M1")
    check(legacy is not None and len(legacy.success_criteria) == 1, "eski kayıt yüklenir")

    writes = []

    def two_files(_attempt, rnd):
        if rnd == 0:
            writes.append("İki dosyayı yaz")
            return {"content": "", "tool_calls": [call("proje_yaz", path="old.txt", content="hedef"),
                                                  call("proje_yaz", path="noise.txt", content="gürültü")]}
        return done("iki dosya yazıldı")

    w = Worker({"İki dosyayı yaz": two_files})
    answer = plan([step("İki dosyayı yaz", [OLD, NOISE])], [NOISE])
    eng, seen, notes, judged = make_engine([answer], w, "vazgec", store=store, ws_base=ws_base)
    m = eng.run("M1")
    check(m.phase == "tamamlandı", f"eski kayıt gerçek motorla tamamlanır: {m.phase} ({m.failure_reason})")
    check(writes == ["İki dosyayı yaz"] and not judged, "eski kayıtta tek adım çalışır, yargıç çağrılmaz")
    crits = criteria_tuples(m.success_criteria)
    check([c[1]["path"] for c in crits] == ["old.txt", "noise.txt"] and crits[0][2] == "eski hedef",
          f"eski kaydın ilk planında da ölçüt korunur: {crits}")
    check(len(seen) == 1 and "ÖNCEKİ BAŞARI ÖLÇÜTLERİ" in seen[0][-1]["content"]
          and "old.txt" in seen[0][-1]["content"], "ilk plan istemi de mevcut ölçütü güvenilir durum olarak görür")
    ws = Path(m.workspace)
    check((ws / "old.txt").read_text(encoding="utf-8") == "hedef"
          and (ws / "noise.txt").read_text(encoding="utf-8") == "gürültü", "iki dosya gerçekten yazıldı")
    reloaded = MissionStore(root).load("M1")
    check(reloaded is not None and reloaded.phase == "tamamlandı", "eski kayıt yeni şemayla diskte")
    check(criteria_tuples(reloaded.success_criteria) == crits, "yeni şema turunda iki ölçüt de kalır")
    check(any(n.get("kind") == "done" for n in notes), "tamamlanma bildirimi verildi")


def fresh_correction_replaces_only_referenced_criterion():
    note = "old.txt yerine updated.txt yaz, marker.txt şartı aynı kalsın."
    stale_note = "Bu önceki not artık uygulanmış durumda."
    updated = {"kind": "file_contains", "params": {"path": "updated.txt", "text": "güncel"}}
    initial_plan = plan([step("İlk adım", [MARKER]), step("Eski yazım", [OLD])], [OLD, MARKER])
    cases = [("yeni", {"index": 1, "note": note}, True),
             ("eski", {"index": 1, "note": stale_note}, False),
             ("eksik", {"index": 1}, False)]
    for label, reference, accepted in cases:
        writes = []

        def obsolete_write(_attempt, rnd):
            assert rnd == 0 and eng.add_note(mission.id, note)
            return {"content": "", "tool_calls": [call("proje_yaz", path="old.txt", content="hedef")]}

        worker = Worker({"İlk adım": writer(writes, "İlk adım", "marker.txt", "ok"),
                         "Eski yazım": obsolete_write,
                         "Güncel yazım": writer(writes, "Güncel yazım", "updated.txt", "güncel"),
                         "Günceli doğrula": lambda _a, _r: done()})
        corrected = json.loads(plan([step("Güncel yazım", [updated])], [updated]))
        corrected["superseded_criteria"] = [reference]
        answers = [initial_plan, json.dumps(corrected, ensure_ascii=False)]
        if not accepted:
            retry = json.loads(plan([step("Günceli doğrula", [updated])], [updated]))
            # The now-applied correction is still in the conversation but cannot be reused by a technical replan.
            retry["superseded_criteria"] = [{"index": 1, "note": note}]
            answers.append(json.dumps(retry, ensure_ascii=False))

        eng, seen, notes, judged = make_engine(answers, worker)
        mission = eng.start("old.txt ve marker.txt yaz", background=False)
        mission.add_note(stale_note)
        mission.mark_notes_applied()
        eng.save(mission)
        result = eng.run(mission.id)
        workspace = Path(result.workspace)
        expected_paths = ["marker.txt", "updated.txt"] if accepted else ["old.txt", "marker.txt", "updated.txt"]
        check([c.params["path"] for c in result.success_criteria] == expected_paths, f"{label} referans kapsamı")
        check((workspace / "marker.txt").read_text(encoding="utf-8") == "ok", "bağımsız çıktı korunur")
        check((workspace / "updated.txt").read_text(encoding="utf-8") == "güncel", "güncel çıktı gerçekten yazıldı")
        check(not (workspace / "old.txt").exists() and writes == ["İlk adım", "Güncel yazım"],
              "eski yazım durur ve ilk adım tekrarlanmaz")
        check("YENİ NOTLAR:\n" + note in seen[1][-1]["content"], "planlayıcı yalnız yeni notu taze görür")
        check(any(e["check"] == "file_contains" and "updated.txt" in e["detail"] and e["ok"]
                  for e in result.evidence), "güncel ölçüt kanıtla doğrulanır")
        if accepted:
            check(result.phase == "tamamlandı" and not judged and len(seen) == 2,
                  f"yeni not ile düzeltilen görev tamamlandı: {result.failure_reason}")
        else:
            check(result.phase == "başarısız" and "old.txt" in result.failure_reason and judged == [result.id],
                  f"{label} referans eski yükümlülüğü kaldıramaz: {result.failure_reason}")
            check(len(seen) == 3 and "YENİ NOTLAR:" not in seen[2][-1]["content"],
                  "teknik yeniden plan uygulanmış notu taze görmez")
            check(not any(n.get("kind") == "done" for n in notes), "geçersiz referansla tamamlandı denmez")


def main():
    false_success_regression()
    positive_control_old_and_new_merge()
    new_criterion_is_also_required()
    merge_and_apply_plan()
    serialization_legacy_and_notes()
    legacy_record_engine_and_first_plan()
    fresh_correction_replaces_only_referenced_criterion()
    print(f"GOREV OLÇÜT KORUMA TESTİ GEÇTİ ({PASS} kontrol)")


if __name__ == "__main__":
    main()
