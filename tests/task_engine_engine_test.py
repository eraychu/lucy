"""ADR-041 S4 — Görev Motoru uçtan uca (senaryolu sahte planlayıcı/işçi; dosyalar ve süreçler GERÇEK, geçici klasörde).

Senaryolar: düzeltmeli mutlu yol (çalıştırma onayı görev başına BİR kez) · imkânsız adım → 2 yeniden plan → dürüst
başarısızlık · iptal → alt süreç ölür · görev ortasında "şunu da ekle" · Eray yokken onay bekleme · onay kanalı yok →
ret · engelleyici soru → cevapla yeniden plan · konuşma seyrekleştirme.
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
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # final wave I1: legacy (flag-off) expectations; the new path has its own tests


PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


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

    def __init__(self, script, hook=None):
        self.script, self.hook, self.calls = script, hook, []

    def __call__(self, messages, tools):
        user = messages[1]["content"]
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", user).group(1).strip()
        attempt = 2 if "ÖNCEKİ DENEME BAŞARISIZ" in user else 1
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        self.calls.append((title, attempt, rnd))
        if self.hook:
            self.hook(title, attempt, rnd)
        return self.script[title](attempt, rnd)


def done(text="tamam"):
    return {"content": text, "tool_calls": []}


def engine(planner_answers, worker, **kw):
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.task_engine.voice import VoicePolicy

    seen = []
    answers = list(planner_answers)

    def planner_llm(messages):
        seen.append(messages)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    notes = []
    eng = Engine(MissionStore(tempfile.mkdtemp(prefix="te_store_")), planner_llm=planner_llm, worker=worker,
                 notifier=notes.append, env_text="- Python 3.12; pygame var", ws_base=tempfile.mkdtemp(prefix="te_ws_"),
                 run_free=False, max_minutes=5, retry_sec=0.05, wait_tries=40,
                 voice_policy=VoicePolicy(), **kw)
    return eng, seen, notes


def happy_path():
    p = plan([step("İskelet", [{"kind": "file_exists", "params": {"path": "main.py"}}]),
              step("Kurallar", [{"kind": "py_compiles", "params": {}}]),
              step("Dene", [{"kind": "process_survives", "params": {"cmd": ["python", "main.py"], "secs": 1}}])],
             [{"kind": "py_compiles", "params": {}},
              {"kind": "cmd_exit0", "params": {"cmd": ["python", "-m", "py_compile", "main.py"]}}])
    main = "import time\nimport kurallar\nprint(kurallar.ok())\ntime.sleep(4)\n"
    holder, marks = [], []

    def on_disk(title, attempt, rnd):   # T4a: the in-flight marker is on disk before the worker acts
        if rnd == 0 and holder:
            mm = holder[0].store.load(holder[1])
            st = next(x for x in mm.steps if x.title == title)
            marks.append((title, (st.inflight or {}).get("deneme"), st.status))

    w = Worker({
        "İskelet": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="main.py", content=main)]}
        if r == 0 else done("main.py yazıldı"),
        "Kurallar": lambda a, r: {"content": "", "tool_calls": [call(
            "proje_yaz", path="kurallar.py", content="def ok(:\n" if a == 1 else "def ok():\n    return True\n")]}
        if r == 0 else done("kurallar yazıldı"),
        "Dene": lambda a, r: {"content": "", "tool_calls": [call("proje_calistir", file="main.py", detached=True,
                                                                  check_secs=1)]} if r == 0 else done("çalıştı"),
    }, hook=on_disk)
    asked = []
    eng, seen, notes = engine([p], w, approver=lambda q, m: asked.append(q) or True)
    m = eng.start("basit bir satranç oyunu yap", background=False)
    holder[:] = [eng, m.id]
    m = eng.run(m.id)
    check(("Kurallar", 1, "çalışıyor") in marks and ("Kurallar", 2, "çalışıyor") in marks
          and all(d is not None for _t, d, _s in marks), f"her çalıştırmadan önce yarım-adım işareti diskte: {marks}")
    check(all(s.inflight is None for s in m.steps), "bitmiş adımlarda işaret kalmaz")
    check(m.phase == "tamamlandı", f"mutlu yol tamamlandı: {m.phase} {m.failure_reason}")
    check([s.status for s in m.steps] == ["doğrulandı"] * 3, "her adım kanıtla doğrulandı")
    check(len(m.steps[1].attempts) == 2 and not m.steps[1].attempts[0]["ok"], "bozuk kod 2. denemede düzeltildi")
    check(("Kurallar", 2, 0) in w.calls, "işçi 2. denemede başarısızlık nedenini gördü")
    check(len(asked) == 1 and "bir kez" in asked[0], f"çalıştırma onayı görev başına BİR kez: {len(asked)}")
    check(any(e["check"] == "process_survives" and e["ok"] for e in m.evidence), "çalışma kanıtı kayıtlı")
    kinds = [n["kind"] for n in notes]
    check(kinds[0] == "plan" and kinds[-1] == "done" and notes[-1]["final"], f"kilometre taşları: {kinds}")
    check("Python" in notes[0]["text"] and "HTML" in notes[0]["text"], "seçilen yöntem ve alternatif söylenir")
    check(eng.store.load(m.id).phase == "tamamlandı" and "tamamlandı" in eng.status(m.id), "durum diskte")
    from core.task_engine.proc import kill_tree
    for pid in m.processes:
        kill_tree(pid)


def impossible():
    p = plan([step("İmkânsız", [{"kind": "file_contains", "params": {"path": "x.txt", "text": "olmaz"}}])],
             [{"kind": "file_exists", "params": {"path": "x.txt"}}])
    w = Worker({"İmkânsız": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="x.txt", content="başka")]}
                if r == 0 else done("yazdım, oldu")})
    eng, seen, notes = engine([p], w, approver=lambda q, m: True)
    m = eng.run(eng.start("imkânsız iş", background=False).id)
    check(m.phase == "başarısız" and "İmkânsız" in m.failure_reason, f"dürüst başarısızlık: {m.failure_reason}")
    check(len(seen) == 3 and m.replans == 2, f"2 yeniden plan (planlayıcı 3 kez): {len(seen)}")
    check("Denenen yöntem" in seen[1][-1]["content"] and "YENİDEN PLAN" in seen[1][-1]["content"],
          "yeniden plan neyin başarısız olduğunu bilir")
    check(notes[-1]["kind"] == "failed" and "tamamlanamadı" in notes[-1]["text"], "başarısızlık söylenir")
    check(not any(e["ok"] for e in m.evidence if e["check"] == "file_contains"), "işçinin 'oldu' demesi kanıt değil")


def cancel_kills_children():
    from core.task_engine.proc import alive

    holder = {}
    p = plan([step("Uzun iş", [{"kind": "file_exists", "params": {"path": "bitti.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "bitti.txt"}}])

    def script(a, r):
        if r == 0:
            return {"content": "", "tool_calls": [
                call("proje_yaz", path="uzun.py", content="import time\ntime.sleep(60)\n"),
                call("proje_calistir", file="uzun.py", detached=True, check_secs=0.5)]}
        return {"content": "", "tool_calls": [call("proje_listele")]}

    def hook(title, attempt, rnd):
        if rnd == 1:
            holder["eng"].cancel(holder["mid"])

    w = Worker({"Uzun iş": script}, hook=hook)
    eng, _seen, notes = engine([p], w, approver=lambda q, m: True)
    holder["eng"] = eng
    m = eng.start("uzun iş", background=False)
    holder["mid"] = m.id
    m = eng.run(m.id)
    time.sleep(0.5)
    check(m.phase == "vazgeçildi" and notes[-1]["kind"] == "cancelled", f"iptal: {m.phase}")
    check(m.processes and not any(alive(pid) for pid in m.processes), "iptalde başlatılan süreçler öldü")


def note_midway():
    p1 = plan([step("Tahta", [{"kind": "file_exists", "params": {"path": "tahta.py"}}]),
               step("Taşlar", [{"kind": "file_exists", "params": {"path": "taslar.py"}}])],
              [{"kind": "py_compiles", "params": {}}])
    p2 = plan([step("Harfler", [{"kind": "file_contains", "params": {"path": "tahta.py", "text": "abcdefgh"}}])],
              [{"kind": "py_compiles", "params": {}}])
    holder = {}

    def hook(title, attempt, rnd):
        if title == "Tahta" and rnd == 0:
            holder["eng"].add_note(holder["mid"], "tahta kenarında harfler olsun")

    w = Worker({
        "Tahta": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="tahta.py", content="T = 8\n")]}
        if r == 0 else done(),
        "Harfler": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="tahta.py",
                                                                     content="T = 8\nH = 'abcdefgh'\n")]}
        if r == 0 else done(),
    }, hook=hook)
    eng, seen, _notes = engine([p1, p2], w, approver=lambda q, m: True)
    holder["eng"] = eng
    m = eng.start("satranç", background=False)
    holder["mid"] = m.id
    m = eng.run(m.id)
    check(m.phase == "tamamlandı", f"notla tamamlandı: {m.phase} {m.failure_reason}")
    check("tahta kenarında harfler" in seen[1][-1]["content"], "not adım sınırında plana katıldı")
    check([s.title for s in m.steps] == ["Tahta", "Harfler"] and m.replans == 0,
          "biten adım korundu, not yeniden plan hakkı yemedi")
    check(not m.pending_notes(), "not uygulandı")


def away_then_approve():
    answers = [None, None, True]
    p = plan([step("Çalıştır", [{"kind": "cmd_exit0", "params": {"cmd": ["python", "a.py"]}}])],
             [{"kind": "file_exists", "params": {"path": "a.py"}}])
    w = Worker({"Çalıştır": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.py", content="print(1)\n")]}
                if r == 0 else done()})
    eng, _seen, notes = engine([p], w, approver=lambda q, m: answers.pop(0))
    m = eng.run(eng.start("bir şey çalıştır", background=False).id)
    check(m.phase == "tamamlandı", f"Eray dönünce onayla devam: {m.phase} {m.failure_reason}")
    check(any(h["phase"] == "onay_bekliyor" for h in m.history), "cevap yokken görev bekledi (ret sayılmadı)")
    check(any(n["kind"] == "need_input" and n["urgent"] for n in notes), "girdi gereksinimi acil bildirildi")


def no_channel_denies():
    p = plan([step("Çalıştır", [{"kind": "cmd_exit0", "params": {"cmd": ["python", "a.py"]}}])],
             [{"kind": "file_exists", "params": {"path": "a.py"}}])
    w = Worker({"Çalıştır": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.py", content="print(1)\n")]}
                if r == 0 else done()})
    eng, _seen, _notes = engine([p], w, approver=None)
    m = eng.run(eng.start("çalıştır", background=False).id)
    check(m.phase == "başarısız" and "onay" in m.failure_reason, f"onay kanalı yoksa kod çalışmaz: {m.failure_reason}")
    check(m.granted("calistir", "*") is False, "ret görev boyunca hatırlanır")


def blocking_question():
    p1 = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "a.txt"}}], questions=["Hangi renk başlasın?"])
    p2 = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "a.txt"}}])
    w = Worker({"Yaz": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="beyaz")]}
                if r == 0 else done()})
    asked = []
    eng, seen, notes = engine([p1, p2], w, approver=lambda q, m: True, asker=lambda q, m: asked.append(q) or "beyaz")
    m = eng.run(eng.start("satranç", background=False).id)
    check(asked == ["Hangi renk başlasın?"] and m.phase == "tamamlandı", f"soru soruldu ve devam: {m.phase}")
    check("Eray'ın cevabı" in seen[1][-1]["content"] and "beyaz" in seen[1][-1]["content"], "cevap plana girdi")
    eng2, _s, _n = engine([p1], w, approver=lambda q, m: True, asker=lambda q, m: None)
    m2 = eng2.run(eng2.start("satranç", background=False).id)
    check(m2.phase == "başarısız" and "netleştirme" in m2.failure_reason, "cevapsız engelleyici soruda tahmin yok")


def background_cancel_early():
    p = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "a.txt"}}])
    w = Worker({"Yaz": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="x")]}
                if r == 0 else done()})
    eng, _s, _n = engine([p], w, approver=lambda q, m: True)
    m = eng.start("arka plan", background=True)
    check(eng.cancel(m.id), "iş parçacığı başlar başlamaz gelen 'dur' kaybolmaz")
    eng.join(m.id, 30)
    check(eng.get(m.id).phase == "vazgeçildi", f"arka plan görevi durdu: {eng.get(m.id).phase}")


def voice_policy():
    from core.task_engine.mission import Mission
    from core.task_engine.voice import VoicePolicy

    # Kilometre taşı bir olaydır: iki cümle arasında sabit en az ara yok (tests/consumers_urges_test.gorev_sesi).
    v = VoicePolicy()
    m = Mission(id="M9", goal="x")
    check(v.milestone(m, "plan", "a") is not None, "plan her zaman")
    check(v.milestone(m, "progress", "b") is not None, "ilerleme olaydır, sabit ara yok")
    check(v.milestone(m, "need_input", "c")["urgent"], "girdi gereksinimi beklemez")
    check(v.milestone(m, "visible", "d") is not None and v.milestone(m, "visible", "e") is None,
          "görünür sonuç bir kez")
    check(v.milestone(m, "done", "f")["final"], "bitiş her zaman")


def main():
    happy_path()
    impossible()
    cancel_kills_children()
    note_midway()
    away_then_approve()
    no_channel_denies()
    blocking_question()
    background_cancel_early()
    voice_policy()
    print(f"GOREV MOTORU S4 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
