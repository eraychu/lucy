"""live-2 A4 - planner replies that are not JSON, a cancel while planning, status grounded in mission records.

Fakes only: scripted planner (prose / empty / JSON), temp mission store + workspace, no network, no Lucy start."""
import json
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
PROSE = "Tabii! Önce rüzgar türbinlerini araştıracağım, sonra masaüstüne bir not yazacağım. Anahtar: sk-ant-" + "a" * 30


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


GOOD = {
    "understanding": "Rüzgar türbinleri hakkında kısa not.", "assumptions": [], "blocking_questions": [],
    "methods": [{"name": "dosya", "pro": "basit", "con": "-"}], "chosen": {"name": "dosya", "why": "basit"},
    "success_criteria": [{"kind": "file_exists", "params": {"path": "not.md"}}],
    "steps": [{"title": "Yaz", "intent": "not.md yaz", "tool_hints": [], "checks": [
        {"kind": "file_exists", "params": {"path": "not.md"}}]}],
}


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _grab():
    h = _Grab()
    lg = logging.getLogger("jarvis.task_engine.planner")
    lg.addHandler(h)
    lg.setLevel(logging.WARNING)
    return h, lg


def _seq(*answers):
    calls = []
    it = iter(answers)

    def llm(messages):
        calls.append(messages)
        return next(it)
    return llm, calls


def prose_reply():
    from core.task_engine import planner as P

    h, lg = _grab()
    try:
        llm, calls = _seq(PROSE * 40, PROSE, PROSE)
        r = P.make_plan("rüzgar türbini notu", env_text="-", tools_text="-", llm=llm)
        check(r.plan is None and r.calls == 3, "prose every time: no plan, first call + two re-asks")
        check("JSON nesnesi yok" in r.error and "düz yazı" in r.error, f"failure says what came back: {r.error}")
        hatirlat = calls[1][-1]["content"]
        check("geçersiz" in hatirlat and "tek bir JSON nesnesi" in hatirlat, "retry carries a format reminder")
        check(calls[1][-2]["role"] == "assistant", "the prose reply is shown back to the model")
        check(len(h.lines) == 3 and all("JSON değil" in x for x in h.lines), f"every raw reply logged: {h.lines}")
        check("3 denemede" in r.error, f"failure says how many calls were made: {r.error}")
        check("sk-ant-" not in h.lines[0] and "[gizli" in h.lines[0], "raw reply is redacted in the log")
        check(len(h.lines[0]) < 1200, f"raw reply is bounded in the log ({len(h.lines[0])})")

        llm, calls = _seq(PROSE, json.dumps(GOOD, ensure_ascii=False))
        r = P.make_plan("x", env_text="-", tools_text="-", llm=llm)
        check(r.plan is not None and r.calls == 2, "prose then JSON: the retry plans")

        h.lines.clear()
        llm, calls = _seq("", "   ", "")
        r = P.make_plan("x", env_text="-", tools_text="-", llm=llm)
        check(r.plan is None and "boş yanıt" in r.error, f"empty reply named as such: {r.error}")
        check(calls[1][-1]["role"] == "user" and calls[1][-2]["role"] != "assistant",
              "an empty reply is not echoed as an empty assistant turn")
        check(len(h.lines) == 3 and "boş yanıt" in h.lines[0], "empty replies are logged too")

        llm, calls = _seq(PROSE, json.dumps(GOOD))
        r = P.make_plan("x", env_text="-", tools_text="-", llm=llm, cancelled=lambda: True)
        check(r.plan is None and r.calls == 1 and r.error == "iptal", "cancelled between calls: no second call")
    finally:
        lg.removeHandler(h)


def _engine(planner_llm):
    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.task_engine.voice import VoicePolicy

    notes = []
    eng = Engine(MissionStore(tempfile.mkdtemp(prefix="te_store_")), planner_llm=planner_llm,
                 worker=lambda *a, **k: {"content": "", "tool_calls": []}, notifier=notes.append, env_text="-",
                 ws_base=tempfile.mkdtemp(prefix="te_ws_"), run_free=False, retry_sec=0.05, wait_tries=5,
                 voice_policy=VoicePolicy(), progress_judge=lambda m: "surdur", fuse_root=Fuse("test"))
    return eng, notes


def cancel_while_planning(neden=""):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def planner_llm(messages):
        calls.append(messages)
        entered.set()
        release.wait(10)
        return PROSE   # the slow planner then fails to plan: the cancel must still win

    eng, notes = _engine(planner_llm)
    m = eng.start("güneş panelleri hakkında not", background=True)
    check(entered.wait(10), "planner call started")
    check(eng.get(m.id).phase == "planlanıyor", "mission is planning")
    check(eng.cancel(m.id, neden) if neden else eng.cancel(m.id), "cancel accepted while planning")
    release.set()
    eng.join(m.id, 10)
    m = eng.store.load(m.id)
    check(m.phase == "vazgeçildi", f"cancel during planning ends vazgeçildi, not başarısız: {m.phase} {m.failure_reason}")
    check(m.failure_reason == (neden or "durduruldu (kimin durdurduğu kayıtlı değil)"), f"stop reason recorded: {m.failure_reason}")
    check(len(calls) == 1, "no repair call after the cancel")
    check(not any(n.get("kind") == "failed" for n in notes), "no failure milestone for a stopped mission")


def plan_failure_is_honest():
    eng, notes = _engine(lambda messages: PROSE)
    m = eng.start("x", background=False)
    m = eng.run(m.id)
    check(m.phase == "başarısız" and "JSON nesnesi yok (düz yazı" in m.failure_reason,
          f"an unplannable mission fails visibly: {m.failure_reason}")
    check("başarısız" in m.progress_line(), "its record says failed")


def status_from_records():
    from core import brain_context as B
    from core.task_engine import hooks

    orig = hooks.list_lines
    try:
        hooks.list_lines = lambda last=6: ["- M4 (iş is18) [başarısız] rüzgar türbini notu :: başarısız: uygulanabilir "
                                    "bir plan çıkaramadım (JSON nesnesi yok)"]
        out = B.mission_records_context()
        check(out.startswith("[GÖREV MOTORU İŞLERİ — kayıt]") and "M4" in out and "[başarısız]" in out,
              "the chat context carries the mission record")
        check("YALNIZ" in out and "iddia etme" in out, "and says status comes only from the record")
        hooks.list_lines = lambda last=6: []
        check(B.mission_records_context() == "", "no missions: nothing added")

        def boom(last=6):
            raise KeyError("x")
        hooks.list_lines = boom
        check(B.mission_records_context() == "", "a registry read failure adds nothing (never raises)")
    finally:
        hooks.list_lines = orig


def main():
    prose_reply()
    cancel_while_planning()
    cancel_while_planning("acil durdurma (test)")
    plan_failure_is_honest()
    status_from_records()
    print(f"GOREV MOTORU PLAN HATASI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
