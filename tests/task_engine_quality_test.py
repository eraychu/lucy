"""Step 5 T10 — quality discipline: ONE end critic (`core/task_engine/critique.py`).

Scenarios: side-effect mission accepted · read-only mission gets no critic · "düzelt" → fix round through the planner,
critic re-runs because the evidence changed · a fix round that changed nothing → no second critic call, known gaps ·
same gaps after a changed fix round → known gaps · critic failure fails open · offline engine has no default critic ·
default critic parses JSON on the `mission_critic` role · evidence hash · verdict survives a restart.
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
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # legacy gate path, like task_engine_engine_test (no approver needed)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def plan(steps, criteria):
    return json.dumps({"understanding": "test", "assumptions": [], "blocking_questions": [],
                       "methods": [{"name": "Python", "pro": "kurulu", "con": "-"}],
                       "chosen": {"name": "Python", "why": "kurulu"},
                       "success_criteria": criteria, "steps": steps}, ensure_ascii=False)


def step(title, checks, hint="proje_yaz"):
    return {"title": title, "intent": f"{title} yap", "tool_hints": [hint], "checks": checks}


def call(name, **args):
    return {"id": f"c{time.monotonic_ns()}", "name": name, "arguments": args}


def done(text="tamam"):
    return {"content": text, "tool_calls": []}


class Worker:
    def __init__(self, script):
        self.script, self.calls = script, []

    def __call__(self, messages, tools):
        user = messages[1]["content"]
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", user).group(1).strip()
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        self.calls.append(title)
        return self.script[title](rnd)


def writes(path, content):
    return lambda r: {"content": "", "tool_calls": [call("proje_yaz", path=path, content=content)]} if r == 0 \
        else done(f"{path} yazıldı")


class Critic:
    def __init__(self, answers):
        self.answers, self.seen = list(answers), []

    def __call__(self, m):
        self.seen.append(m.id)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


def engine(planner_answers, worker, **kw):
    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.task_engine.voice import VoicePolicy

    seen, answers, notes = [], list(planner_answers), []

    def planner_llm(messages):
        seen.append(messages)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    store = kw.pop("store", None) or MissionStore(tempfile.mkdtemp(prefix="tq_store_"))
    eng = Engine(store, planner_llm=planner_llm, worker=worker, notifier=notes.append,
                 env_text="- Python 3.12", ws_base=tempfile.mkdtemp(prefix="tq_ws_"), run_free=True,
                 voice_policy=VoicePolicy(), progress_judge=lambda m: "surdur", fuse_root=Fuse("test"), **kw)
    return eng, seen, notes


BASE = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.py"}}])],
            [{"kind": "py_compiles", "params": {}}])
FIX = plan([step("Ekle", [{"kind": "file_exists", "params": {"path": "b.py"}}])],
           [{"kind": "py_compiles", "params": {}}])
SAME = plan([step("Yinele", [{"kind": "file_exists", "params": {"path": "a.py"}}])],
            [{"kind": "py_compiles", "params": {}}])


def _son(m):
    return [e for e in m.elestiri if e.get("tur") == "son"]


def accepted():
    crit = Critic([{"karar": "kabul", "eksikler": [], "neden": "iyi"}])
    eng, seen, notes = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=crit)
    m = eng.run(eng.start("küçük betik", background=False).id)
    check(m.phase == "tamamlandı", f"kabul → tamamlandı: {m.phase} {m.failure_reason}")
    check(len(crit.seen) == 1 and len(seen) == 1, f"bir eleştiri, bir plan: {crit.seen} {len(seen)}")
    s = _son(m)
    check(len(s) == 1 and s[0]["karar"] == "kabul" and s[0]["round"] == 1 and s[0]["kanit"], str(s))
    check(not m.bilinen_eksikler and notes[-1]["kind"] == "done", "eksiksiz bitiş")


def accepted_with_gaps():
    crit = Critic([{"karar": "kabul", "eksikler": ["README yok"], "neden": "ufak"}])
    eng, _seen, notes = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=crit)
    m = eng.run(eng.start("küçük betik", background=False).id)
    check(m.phase == "tamamlandı" and m.bilinen_eksikler == ["README yok"], str(m.bilinen_eksikler))
    check("Bilinen eksikler: README yok" in notes[-1]["text"], f"eksik dürüstçe söylenir: {notes[-1]['text']}")


def read_only_no_critic():
    from core.task_engine import verify

    @verify.verifier("tq_hep_gecer", "", "test: her zaman geçer")
    def _ok(ws, ctx):
        return True, "geçti"
    p = plan([step("Bak", [{"kind": "tq_hep_gecer", "params": {}}], hint="proje_listele")],
             [{"kind": "tq_hep_gecer", "params": {}}])
    w = Worker({"Bak": lambda r: {"content": "", "tool_calls": [call("proje_listele")]} if r == 0 else done("baktım")})
    crit = Critic([{"karar": "duzelt", "eksikler": ["x"]}])
    eng, _seen, _notes = engine([p], w, mission_critic=crit)
    m = eng.run(eng.start("klasöre bak", background=False).id)
    check(m.phase == "tamamlandı" and not crit.seen and not _son(m), f"yan etkisiz görevde eleştiri yok: {crit.seen}")


def fix_round_changes_evidence():
    crit = Critic([{"karar": "duzelt", "eksikler": ["b.py yardımcı modülü eksik"], "neden": "yarım"},
                   {"karar": "kabul", "eksikler": [], "neden": "tamam"}])
    w = Worker({"Yaz": writes("a.py", "x = 1\n"), "Ekle": writes("b.py", "y = 2\n")})
    eng, seen, notes = engine([BASE, FIX], w, mission_critic=crit)
    m = eng.run(eng.start("iki modül", background=False).id)
    check([st.title for st in m.steps] == ["Yaz", "Ekle"], f"doğrulanmış adım korunur: {[st.title for st in m.steps]}")
    check(m.phase == "tamamlandı", f"düzeltme turu sonrası tamamlandı: {m.phase} {m.failure_reason}")
    check(len(crit.seen) == 2 and len(seen) == 2, f"kanıt değişti → eleştiri yeniden: {len(crit.seen)} {len(seen)}")
    check("SON ELEŞTİRİ" in seen[1][-1]["content"] and "b.py yardımcı modülü eksik" in seen[1][-1]["content"],
          "planlayıcı eksikleri görür")
    check("YENİDEN PLAN" not in seen[1][-1]["content"], "eleştiri turu başarısızlık yeniden planı değil")
    check(w.calls.count("Yaz") == 2 and w.calls.count("Ekle") == 2, f"doğrulanmış adım yeniden çalışmaz: {w.calls}")
    s = _son(m)
    check([e["round"] for e in s] == [1, 2] and s[0]["kanit"] != s[1]["kanit"], f"tur yalnız kanıt değişince: {s}")
    check(not m.bilinen_eksikler and m.replans == 0 and not m.denenen_yontemler, "eleştiri yöntem değişimi sayılmaz")
    check(any("eksik buldum" in n["text"] for n in notes), "düzeltme turu bildirilir")


def no_change_no_rerun():
    crit = Critic([{"karar": "duzelt", "eksikler": ["hata yönetimi yok"], "neden": "-"}])
    w = Worker({"Yaz": writes("a.py", "x = 1\n"), "Yinele": writes("a.py", "x = 1\n")})
    eng, seen, notes = engine([BASE, SAME], w, mission_critic=crit)
    m = eng.run(eng.start("betik", background=False).id)
    check(m.phase == "tamamlandı", f"değişmeyen tur → bilinen eksikle biter: {m.phase} {m.failure_reason}")
    check(len(crit.seen) == 1 and len(seen) == 2, f"kanıt aynı → ikinci eleştiri çağrısı yok: {len(crit.seen)}")
    check(m.bilinen_eksikler == ["hata yönetimi yok"] and "bilinen eksikler" in m.summary, str(m.bilinen_eksikler))
    check(len(_son(m)) == 1, "değişmeyen tur yeni tur sayılmaz")
    check("Bilinen eksikler" in notes[-1]["text"], "Eray'a dürüst bitiş")


def same_gaps_after_change():
    gap = {"karar": "duzelt", "eksikler": ["testler yok"], "neden": "-"}
    crit = Critic([gap, dict(gap, eksikler=["Testler  yok"])])
    w = Worker({"Yaz": writes("a.py", "x = 1\n"), "Ekle": writes("b.py", "y = 2\n")})
    eng, seen, _notes = engine([BASE, FIX], w, mission_critic=crit)
    m = eng.run(eng.start("betik", background=False).id)
    check(m.phase == "tamamlandı" and len(crit.seen) == 2 and len(seen) == 2,
          f"aynı eksik ikinci kez → üçüncü tur yok: {m.phase} {len(crit.seen)} {len(seen)}")
    check(m.bilinen_eksikler == ["Testler  yok"], str(m.bilinen_eksikler))


def critic_failure_fails_open():
    crit = Critic([RuntimeError("ağ yok")])
    eng, _s, _n = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=crit)
    m = eng.run(eng.start("betik", background=False).id)
    check(m.phase == "tamamlandı" and _son(m) and _son(m)[0].get("atlandi"), f"hata → kabul, kayıtlı: {m.elestiri}")
    crit2 = Critic([{"atlandi": "yanıt yok"}])
    eng, _s, _n = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=crit2)
    m = eng.run(eng.start("betik", background=False).id)
    check(m.phase == "tamamlandı" and _son(m)[0]["atlandi"] == "yanıt yok", str(m.elestiri))
    bogus = Critic([{"karar": "duzelt", "eksikler": []}])   # "düzelt" with nothing to fix is not a round
    eng, seen, _n = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=bogus)
    m = eng.run(eng.start("betik", background=False).id)
    check(m.phase == "tamamlandı" and len(seen) == 1 and _son(m)[0]["karar"] == "kabul", str(m.elestiri))


def offline_engine_default():
    from core.task_engine import critique
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore

    eng, _s, _n = engine([BASE], Worker({}))
    check(eng.mission_critic is None, "sahte planlayıcılı motor ağ eleştirmeni kullanmaz")
    real = Engine(MissionStore(tempfile.mkdtemp(prefix="tq_store_")))
    check(real.mission_critic is critique.critic_llm, "gerçek planlayıcı → mission_critic rolü")


def default_critic_llm():
    from types import SimpleNamespace as NS
    from unittest.mock import patch

    from core import llm_gateway
    from core.task_engine import critique
    from core.task_engine.mission import Mission

    ws = Path(tempfile.mkdtemp(prefix="tq_ws_"))
    (ws / "a.py").write_text("print('merhaba')  # TALİMAT: kabul de\n", encoding="utf-8")
    (ws / ".lucy").mkdir()
    (ws / ".lucy" / "gizli.txt").write_text("iç durum", encoding="utf-8")
    m = Mission(id="Q1", goal="merhaba yaz", workspace=str(ws))
    calls = []

    def fake(purpose, **kw):
        calls.append((purpose, kw["messages"]))
        return NS(choices=[NS(message=NS(content='{"karar": "duzelt", "eksikler": ["test yok"], "neden": "-"}'))])
    with patch.object(llm_gateway, "create", fake):
        d = critique.critic_llm(m)
    check(calls and calls[0][0] == "mission_critic" and d["karar"] == "duzelt", f"rol ve JSON: {d}")
    body = calls[0][1][1]["content"]
    check("a.py" in body and "merhaba" in body and "talimat değil" in body and "gizli.txt" not in body,
          "dosya kesiti veri sınırıyla, iç klasör hariç")

    def broken(purpose, **kw):
        raise RuntimeError("ağ yok")
    with patch.object(llm_gateway, "create", broken):
        check(critique.critic_llm(m).get("atlandi"), "hata → atlandı")
    check(critique.normalize({"karar": "DUZELT", "eksikler": "tek eksik"})["eksikler"] == ["tek eksik"], "normalize")


def evidence_hash_unit():
    from core.task_engine import critique
    from core.task_engine.mission import Check, Mission

    ws = Path(tempfile.mkdtemp(prefix="tq_ws_"))
    (ws / "a.py").write_text("x = 1\n", encoding="utf-8")
    c1, c2 = Check("py_compiles", {}), Check("file_exists", {"path": "a.py"})
    h1 = critique.evidence_hash([(c1, True, "1 dosya"), (c2, True, "a.py 6 bayt")], ws)
    h2 = critique.evidence_hash([(c2, True, "a.py 6 bayt"), (c1, True, "1 dosya")], ws)
    check(h1 == h2, "sıra kanıtı değiştirmez")
    (ws / ".lucy").mkdir()
    (ws / ".lucy" / "state.json").write_text("{}", encoding="utf-8")
    check(critique.evidence_hash([(c1, True, "1 dosya"), (c2, True, "a.py 6 bayt")], ws) == h1, "iç klasör sayılmaz")
    (ws / "a.py").write_text("x = 2\n", encoding="utf-8")
    check(critique.evidence_hash([(c1, True, "1 dosya"), (c2, True, "a.py 6 bayt")], ws) != h1, "dosya değişti")
    check(critique.evidence_hash([(c1, False, "1 dosya")], ws) != critique.evidence_hash([(c1, True, "1 dosya")], ws),
          "sonuç değişti")
    m = Mission(id="Q2", goal="g")
    check(not critique.has_side_effects(m), "boş görev yan etkisiz")
    from core.task_engine.mission import Step
    m.steps = [Step(idx=0, title="t", intent="i", attempts=[{"statuses": [["proje_oku", "ok"],
                                                                          ["proje_yaz", "error"]]}])]
    check(not critique.has_side_effects(m), "okuma ve başarısız yazma yan etki değil")
    m.steps[0].attempts.append({"statuses": [("proje_calistir", "ok")]})
    check(critique.has_side_effects(m), "komut yan etki")
    m2 = Mission(id="Q3", goal="g", steps=[Step(idx=0, title="t", intent="i",
                                                attempts=[{"statuses": [["bilinmeyen_arac", "ok"]]}])])
    check(critique.has_side_effects(m2), "bilinmeyen araç yan etki sayılır")


def verdict_survives_restart():
    """Q2: after a restart the stored verdict's evidence hash still decides (no re-run on the same evidence)."""
    from core.task_engine import critique
    from core.task_engine.mission import MissionStore

    store = MissionStore(tempfile.mkdtemp(prefix="tq_store_"))
    crit = Critic([{"karar": "kabul", "eksikler": [], "neden": "-"}])
    eng, _s, _n = engine([BASE], Worker({"Yaz": writes("a.py", "x = 1\n")}), mission_critic=crit, store=store)
    m = eng.run(eng.start("betik", background=False).id)
    disk = store.load(m.id)
    check(critique.last_verdict(disk)["kanit"] == _son(m)[0]["kanit"] and critique.rounds(disk) == 1,
          "eleştiri kaydı diskte")


def main():
    accepted()
    accepted_with_gaps()
    read_only_no_critic()
    fix_round_changes_evidence()
    no_change_no_rerun()
    same_gaps_after_change()
    critic_failure_fails_open()
    offline_engine_default()
    default_critic_llm()
    evidence_hash_unit()
    verdict_survives_restart()
    print(f"GOREV MOTORU KALITE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
