"""Live defect 2026-11-29 19:28-19:31: "Devam et, sen hallet." (understood as devam_et[is2]) and a plain work request
whose understanding landed late were both answered by the tool-less chat lane (Haiku): she announced work and did none.

Pinned here (no words, only the structure of the Anlam + what the task engine really did):
- a devam_et / oncele aimed at one of Eray's open inline jobs that no mission resumed is a REAL work turn for that job:
  tool lane, the same ledger item (no duplicate), goal + her last report in front of her;
- a job control that did not happen and has nothing to pick up (beklet, mission-backed job, closed job) is answered
  from the tool lane with the honest fact in the hint, opens no job, and is never a silent "feedback" turn;
- a control the engine really did (ok) stays a chat-lane answer;
- understanding that lands AFTER the chat stream started (it takes 3-4 s, the gate waits 3 s) still escalates asked-for
  work to the tool lane: the invariant "an Anlam with goals never ends as a tool-less chat answer".
No network.
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

import understanding_lane_test as UL   # noqa: E402  (shared fake brain + Anlam builders)

PASS = 0
GOAL = "WhatsApp'tan Erayçu diye kayıtlı kendi numarama 'Lucy deneme mesajı' yaz"
REPORT = "Mesajı gönderemedim, henüz hiçbir şey gitmedi. Ekranda iki WhatsApp penceresi var."


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def anlam(is_ids=("is1",), **over):
    import json

    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray başarısız olan işe devam etmeni istiyor", "guven": 0.85,
            "cevap_gerekir": True, "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False), is_ids=set(is_ids))
    assert a is not None, over
    return a


def fresh_ledger():
    from core.mind import commitments as C
    from core.mind import pending as P

    C.reset_for_tests(tempfile.mkdtemp(prefix="devam_") + "/commitments.json")
    P.reset_for_tests()
    return C


def failed_inline_job(C):
    """An Eray turn that ended failed: the ledger keeps its goal + her last report; no mission behind it."""
    jid = C.begin(GOAL, task_id="t1")
    C.on_turn_done("", REPORT, ["error"], task_id="t1")
    return jid


def applied(a, text, kontrol):
    """Run the real apply path (understanding -> self_control -> hooks.kontrol) with the engine's answer fixed."""
    from core.turn import interruption as I

    I.APPLIED.update(text="", at=0.0, done=[], keys=[], controls={})
    with patch("core.task_engine.hooks.kontrol", kontrol):
        return I.apply_changes(a, text, running=None)


NOT_RUNNING = lambda is_id, eylem: f"BULUNAMADI: «{is_id}» diye açık bir görev yok"   # noqa: E731  (inline job: no mission)


def plan_resumes_the_job():
    from core.turn.lane import turn_plan
    from core.understanding.turn import decide_turn

    C = fresh_ledger()
    jid = failed_inline_job(C)
    check(C.job_item(jid)["status"] == "başarısız", f"setup: the job is failed: {C.job_item(jid)}")
    a = anlam(is_ids=(jid,), durum_degisikligi=[{"tur": "devam_et", "is_id": jid}])
    applied(a, "Devam et, sen hallet.", NOT_RUNNING)
    p = turn_plan(a)
    check(p.lane == "tool" and p.continuing and p.job_id == jid, f"work turn tied to the same ledger item: {p}")
    check(GOAL in p.query and REPORT[:40] in p.hint and "dürüstçe" in p.hint, f"goal + last report reach her: {p.hint}")
    check(p.tools is None and not p.no_job, "all the hands, and the turn is the job's own")
    check(decide_turn(a) == "cevap", "a job control is never a turn dropped as feedback")
    a2 = anlam(is_ids=(jid,), cevap_gerekir=False, durum_degisikligi=[{"tur": "devam_et", "is_id": jid}])
    applied(a2, "Devam et.", NOT_RUNNING)
    check(decide_turn(a2) == "cevap" and turn_plan(a2).lane == "tool",
          "even if understanding says no spoken answer is needed, the unfinished job is picked up")
    # oncele aimed at the same kind of job: the same shape, the same root cause
    a3 = anlam(is_ids=(jid,), durum_degisikligi=[{"tur": "oncele", "is_id": jid}])
    applied(a3, "Önce şunu yap.", NOT_RUNNING)
    p3 = turn_plan(a3)
    check(p3.lane == "tool" and p3.job_id == jid, f"oncele of an inline job is picked up too: {p3}")
    # peek (written-mode lane choice) has no side effect and gives the same plan
    check(turn_plan(a, peek=True).job_id == jid, "peek: same plan")
    return C, jid


def engine_did_it_stays_chat():
    from core.turn.lane import turn_plan

    C = fresh_ledger()
    jid = failed_inline_job(C)
    a = anlam(is_ids=(jid,), durum_degisikligi=[{"tur": "devam_et", "is_id": jid}])
    applied(a, "Devam et.", lambda is_id, eylem: "«iş» sürüyor.")
    check(turn_plan(a).lane == "chat", "the engine really resumed it: nothing more to do, chat says so")


def honest_report_when_nothing_to_pick_up():
    from core.turn.lane import turn_plan
    from core.understanding.turn import decide_turn

    C = fresh_ledger()
    # a closed job: not open any more
    jid = failed_inline_job(C)
    C.cancel(jid)
    a = anlam(is_ids=(jid,), durum_degisikligi=[{"tur": "devam_et", "is_id": jid}])
    applied(a, "Devam et.", NOT_RUNNING)
    p = turn_plan(a)
    check(p.lane == "tool" and p.no_job and not p.continuing and "uygulamadı" in p.hint and "yaptım deme" in p.hint,
          f"closed job: honest tool-lane report, no job opened: {p}")
    # a mission-backed job the engine could not resume belongs to the engine, not to an inline re-run
    C = fresh_ledger()
    mid = C.begin_mission("Büyük araştırma")
    C.attach_mission(mid, "g1")
    C.set_mission_status(mid, "başarısız", last="kaynak bulunamadı")
    check(C.resumable(mid) is None, "a mission-backed item is not resumable here")
    a = anlam(is_ids=(mid,), durum_degisikligi=[{"tur": "devam_et", "is_id": mid}])
    applied(a, "Devam et.", lambda i, e: f"YAPILMADI — «{i}» zaten başarısız. Sürüyor deme.")
    p = turn_plan(a)
    check(p.no_job and p.lane == "tool" and "Sürüyor deme" in p.hint, f"mission-backed: honest report: {p}")
    # beklet that did not happen: the fact must reach the speaker too
    C = fresh_ledger()
    jid = failed_inline_job(C)
    a = anlam(is_ids=(jid,), cevap_gerekir=False, durum_degisikligi=[{"tur": "beklet", "is_id": jid}])
    applied(a, "Bunu beklet.", NOT_RUNNING)
    p = turn_plan(a)
    check(decide_turn(a) == "cevap" and p.no_job and jid in p.hint, f"beklet not done: spoken, with the fact: {p}")
    # an id that could not be verified: nothing is touched, and she says so
    a = anlam(is_ids=("is1",), durum_degisikligi=[{"tur": "devam_et", "is_id": "is99"}])
    applied(a, "Devam et.", NOT_RUNNING)
    p = turn_plan(a)
    check(p.no_job and "doğrulanamadı" in p.hint, f"unverifiable id: {p}")
    # goals present: the ordinary work plan, unchanged (the control hint already rides on it)
    a = anlam(is_ids=("is1",), durum_degisikligi=[{"tur": "devam_et", "is_id": "is1"}],
              hedefler=[UL.H("web", "bul", "dolar kuru")])
    applied(a, "Devam et ve dolar kurunu bul.", NOT_RUNNING)
    p = turn_plan(a)
    check(p.lane == "tool" and not p.no_job and not p.continuing, f"goals present: unchanged: {p}")


def bare_continue_without_a_job_id():
    """Sibling: «devam et» with no job named. Nothing cut off -> the open jobs are the referent, not a chat guess."""
    from core.turn.lane import turn_plan
    from core.understanding.turn import decide_turn

    C = fresh_ledger()
    a = anlam(durum_degisikligi=[{"tur": "devam_et"}])
    check(decide_turn(a) == "devam" and turn_plan(a).lane == "chat", "no open job: nothing to continue, chat asks")
    jid = failed_inline_job(C)
    p = turn_plan(a)
    check(decide_turn(a) == "devam", "the turn decision is unchanged (the voice loop still resumes a cut sentence first)")
    check(p.lane == "tool" and p.job_id == jid and p.continuing, f"one open job: that job, same ledger item: {p}")
    j2 = C.begin("Masaüstüne bir not yaz", task_id="t2")
    C.on_turn_done("", "Not dosyası açılamadı.", ["error"], task_id="t2")
    p = turn_plan(a)
    check(p.lane == "tool" and p.no_job and not p.job_id and "hangisini kastettiğini" in p.hint
          and "WhatsApp" in p.hint and "Masaüstüne bir not" in p.hint, f"several open jobs: she decides or asks: {p}")
    check(j2 != jid, "setup: two jobs")


def brain_turn_continues_the_same_job():
    """End to end through Jarvis.ask: voice turn, understanding lands late, the job is continued in the tool lane."""
    C = fresh_ledger()
    jid = failed_inline_job(C)
    n_items = len(C._ITEMS)
    a = anlam(is_ids=(jid,), durum_degisikligi=[{"tur": "devam_et", "is_id": jid}])
    applied(a, "Devam et, sen hallet.", NOT_RUNNING)
    b = {"ev": threading.Event(), "anlam": None}
    calls, lanes, said = [], [], []

    def stream(messages, gate, cancel_event, pull=None):
        # the chat stream starts before the understanding is there (it is late); one sentence passes the timed-out gate
        gate("Arama kutusuna geçiyorum.")
        b["anlam"] = a
        b["ev"].set()   # ... and the understanding lands while the stream is still running
        gate("Sonra yazacağım.")
        return "Arama kutusuna geçiyorum. Sonra yazacağım."

    j = UL._fake_jarvis(stream, calls)
    begins = []
    real_begin = C.begin

    def spy(goal, **kw):
        begins.append(kw)
        return real_begin(goal, **kw)

    with patch.object(C, "begin", spy), patch("core.turn.lane.SPEAK_WAIT_SEC", 0.05):
        out, _save = UL._patched(lambda: j.ask("Devam et, sen hallet.", on_sentence=said.append, voice_mode=True,
                                               anlam_box=b, on_lane=lambda lane: lanes.append(lane) or True))
    req = [c for c in calls if "messages" in c]
    check(lanes == ["chat", "tool"], f"timed-out gate said chat, the landed understanding made it a work turn: {lanes}")
    check(req and req[0].get("tools"), "the work turn sends the tools (the tool lane, not the chat lane)")
    blob = " ".join(str(m.get("content")) for m in req[0]["messages"]) if req else ""
    check(GOAL in blob and REPORT[:40] in blob, "the job's goal and her last report are in the brain's context")
    check(said == ["Arama kutusuna geçiyorum."], f"only the sentence that passed before the verdict was spoken: {said}")
    check(begins and begins[0].get("job_id") == jid, f"the turn is tied to the SAME ledger item: {begins}")
    check(len(C._ITEMS) == n_items, f"no duplicate job: {len(C._ITEMS)} vs {n_items}")
    check("Sonra yazacağım" not in (out or ""), f"the cut chat stream is not the turn's answer: {out!r}")


def late_understanding_never_leaves_work_in_chat():
    from core.turn.lane import LaneGate, turn_plan

    # (a) late, work asked for: escalates (between sentences)
    said, lanes = [], []
    b = {"ev": threading.Event(), "anlam": None}
    g = LaneGate(said.append, b, deadline=time.monotonic() + 0.05, plan_fn=turn_plan,
                 on_final=lambda lane: lanes.append(lane) or True)
    g("Bunu hemen yazıyorum.")
    check(said == ["Bunu hemen yazıyorum."] and lanes == ["chat"] and not g.tripped, "timed out: provisional chat")
    b["anlam"] = UL.A(hedefler=[UL.H("dosya", "yaz", "taş kağıt makas oyunu")])
    b["ev"].set()
    check(g.tripped and g.escalate and g.plan.lane == "tool", "the understanding lands late: the stream is cut, tool lane")
    g("<html>...")
    check(said == ["Bunu hemen yazıyorum."], "nothing more is spoken from the chat stream")
    # (b) the whole chat stream is over before the understanding lands: settle() waits for it and escalates
    said = []
    b = {"ev": threading.Event(), "anlam": None}
    g = LaneGate(said.append, b, deadline=time.monotonic() + 0.05, plan_fn=turn_plan, on_final=lambda lane: True)
    g("Tamam.")
    threading.Timer(0.1, lambda: (b.update(anlam=UL.A(hedefler=[UL.H("dosya", "yaz", "x")])), b["ev"].set())).start()
    check(not g.tripped, "still waiting")
    g.settle(timeout=2.0)
    check(g.escalate and g.plan.lane == "tool", "settle(): work asked for never ends as a chat answer")
    # (c) late chat verdict: nothing changes
    said = []
    b = {"ev": threading.Event(), "anlam": None}
    g = LaneGate(said.append, b, deadline=time.monotonic() + 0.05, plan_fn=turn_plan, on_final=lambda lane: True)
    g("Buradayım.")
    b["anlam"] = UL.A()
    b["ev"].set()
    g.settle(timeout=1.0)
    check(not g.tripped and not g.escalate and g.lane == "chat", "late chat verdict: the answer stands")
    # (d) usual case: decided by the first sentence, settle() costs nothing
    b = {"ev": threading.Event(), "anlam": UL.A()}
    b["ev"].set()
    g = LaneGate(lambda s: None, b, deadline=time.monotonic() + 1, plan_fn=turn_plan, on_final=lambda lane: True)
    g("Merhaba.")
    t0 = time.monotonic()
    g.settle(timeout=5.0)
    check(time.monotonic() - t0 < 0.5 and not g.escalate, "decided gate: settle() returns at once")


def main():
    plan_resumes_the_job()
    engine_did_it_stays_chat()
    honest_report_when_nothing_to_pick_up()
    bare_continue_without_a_job_id()
    brain_turn_continues_the_same_job()
    late_understanding_never_leaves_work_in_chat()
    print(f"DEVAM ET IS TURU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
