"""Step 5 MM3: ApprovalBroker — one open mission question per channel, job named, rebuilt from mission records.

The broker never speaks or listens; it opens `core/mind/pending` and the dialog side resolves it. Restart with two
parked approvals -> exactly one asked, then the other (critic finding, plan v4 row MM3).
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
os.environ.setdefault("JARVIS_MOVED_PATHS_FILE", str(Path(tempfile.mkdtemp(prefix="jarvis_moved_")) / "moved_paths.json"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _istek(ne, neden="geri alınamaz"):
    from core.redline import Karar
    from core.turn.tool_guard import OnayIstegi
    return OnayIstegi({"path": "C:/x"}, Karar(cizgi="yikim", eylem="onay", ne=ne, neden=neden))


def _mission(mid, goal, items, **kw):
    from core.task_engine.mission import Mission
    m = Mission(id=mid, goal=goal, **kw)
    m.phase = "onay_bekliyor"
    m.bekleyen_onaylar = [{"t": t, "adim": "adım", "arac": arac, "ne": ne, "neden": "geri alınamaz", "cizgi": "yikim"}
                          for t, arac, ne in items]
    return m


def _open():
    from core.mind import pending
    return [q for q in pending.get_open() if q.kind == "onay"]


def _fresh(**kw):
    from core.mind import pending
    from core.task_engine.approval_broker import ApprovalBroker
    pending.reset_for_tests()
    kw.setdefault("present", lambda: True)
    return ApprovalBroker(**kw)


def _wait_open(n=1, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if len(_open()) >= n:
            return _open()
        time.sleep(0.02)
    return _open()


def test_restart_two_waiting():
    answers = []
    b = _fresh(on_answer=lambda mid, item, res: answers.append((mid, item["ne"], bool(res))))
    m1 = _mission("M1", "Rapor klasörünü temizle", [(100.0, "delete_file", "eski raporları kalıcı sileceğim")])
    m2 = _mission("M2", "Yedek diski düzenle", [(200.0, "delete_file", "yedek kopyaları kalıcı sileceğim")])
    b.recover([m2, m1])
    o = _open()
    check(len(o) == 1, f"restart with 2 waiting approvals -> exactly one asked: {[q.about for q in o]}")
    q = o[0]
    check(q.details.get("mission_id") == "M1", f"oldest first (FIFO by queue time): {q.details}")
    check(q.details.get("lucy_sozu", "").startswith("«Rapor klasörünü temizle» için:"), f"job named: {q.details}")
    check(q.details.get("kanal") == "ses", "channel recorded")
    b.recover([m2, m1])   # a second recover (e.g. recover after the greeting) does not double the question
    check([x.id for x in _open()] == [q.id], "recover is idempotent: still one, the same question")
    check(b.resolve(q.id, True), "the open question resolves")
    check(answers == [("M1", "eski raporları kalıcı sileceğim", True)], f"restored answer -> on_answer: {answers}")
    o2 = _open()
    check(len(o2) == 1 and o2[0].details.get("mission_id") == "M2", f"then the other: {[x.details for x in o2]}")
    check(not b.resolve(q.id, True), "a late answer to the closed question opens nothing")
    b.resolve(o2[0].id, False)
    check(answers[-1] == ("M2", "yedek kopyaları kalıcı sileceğim", False), "the no reaches M2")
    check(_open() == [], "queue empty")


def test_recover_withdraws_gone():
    b = _fresh()
    m1 = _mission("M1", "İş bir", [(1.0, "delete_file", "a dosyasını sileceğim")])
    b.recover([m1])
    check(len(_open()) == 1, "asked")
    m1.bekleyen_onaylar = []
    b.recover([m1])
    check(_open() == [] and b.queued() == [], "a record no longer waiting -> its question withdrawn")


def _ask(b, out, mid, title, ne, **kw):
    out[mid] = b.request(mid, title, "delete_file", _istek(ne), **kw)


def test_live_one_at_a_time_tier_order():
    b = _fresh()
    out = {}
    t3 = threading.Thread(target=_ask, args=(b, out, "L1", "Kendi işim", "eski notları sileceğim"),
                          kwargs={"tier": "P3"})
    t3.start()
    first = _wait_open(1)
    check(len(first) == 1 and first[0].details["mission_id"] == "L1", "first question open")
    ta = threading.Thread(target=_ask, args=(b, out, "E1", "Eray'ın işi", "log klasörünü sileceğim"),
                          kwargs={"tier": "P2"})
    tb = threading.Thread(target=_ask, args=(b, out, "E2", "Acil iş", "geçici klasörü sileceğim"),
                          kwargs={"tier": "P1"})
    ta.start()
    time.sleep(0.05)
    tb.start()
    time.sleep(0.1)
    check(len(_open()) == 1, "one open question per channel while three wait")
    order = [x["mission_id"] for x in b.queued()]
    check(order == ["E2", "E1", "L1"], f"queue order by tier then FIFO: {order}")
    b.resolve(first[0].id, False)
    t3.join(2)
    check(out.get("L1") is False, "answer reached the asking mission")
    nxt = _wait_open(1)
    check(nxt[0].details["mission_id"] == "E2", f"P1 asked before P2: {nxt[0].details}")
    b.resolve(nxt[0].id, True)
    tb.join(2)
    nxt = _wait_open(1)
    check(nxt[0].details["mission_id"] == "E1", "then P2")
    b.resolve(nxt[0].id, True)
    ta.join(2)
    check(out == {"L1": False, "E2": True, "E1": True}, f"each mission got its own answer: {out}")


def test_dedup_fanout_and_extra():
    from mind.approval import ApprovalResult
    notes = []
    b = _fresh(add_note=lambda mid, text: notes.append((mid, text)))
    out = {}
    ts = [threading.Thread(target=_ask, args=(b, out, mid, "Büyük iş", "ortak klasörü sileceğim"),
                           kwargs={"root_mid": "R1"}) for mid in ("A1", "A2")]
    for t in ts:
        t.start()
    o = _wait_open(1)
    time.sleep(0.1)
    check(len(_open()) == 1 and len(b.queued()) == 1, "siblings asking the same thing -> one question")
    res = ApprovalResult(True, "evet", extra=("bir de özet çıkar",))
    b.resolve(o[0].id, res)
    for t in ts:
        t.join(2)
    check(out.get("A1") is res and out.get("A2") is res, f"answer fanned out: {out}")
    check(sorted(notes) == [("A1", "bir de özet çıkar"), ("A2", "bir de özet çıkar")],
          f"extra goes to the named missions, not the foreground: {notes}")


def test_away_expiry_cancel():
    from core.mind import pending
    b = _fresh(present=lambda: False)
    check(b.request("E1", "İş", "delete_file", _istek("x dosyasını sileceğim")) is None, "Eray away -> None (ertele)")
    check(_open() == [], "nothing opened while away")
    b = _fresh()
    out = {}
    t = threading.Thread(target=_ask, args=(b, out, "E1", "İş", "y dosyasını sileceğim"))
    t.start()
    q = _wait_open(1)[0]
    pending.get(q.id).expires_at = 0.0   # the pending TTL ran out: unanswered
    t.join(3)
    check("E1" in out and out["E1"] is None and b.queued() == [], f"unanswered -> None, queue clear: {out}")
    ev = threading.Event()
    out = {}
    t = threading.Thread(target=_ask, args=(b, out, "E2", "İş", "z dosyasını sileceğim"), kwargs={"cancel_event": ev})
    t.start()
    q = _wait_open(1)[0]
    ev.set()
    t.join(3)
    check(out.get("E2", 1) is None and pending.get(q.id).status == "kapandi", "cancel -> None, question withdrawn")
    check(_open() == [] and b.queued() == [], "nothing left")


def test_supersede_and_announce():
    seen = []
    b = _fresh(announce=lambda info: seen.append(info))
    m1 = _mission("M1", "Rapor işi", [(1.0, "delete_file", "raporu sileceğim")])
    b.recover([m1])
    q = _open()[0]
    check(len(seen) == 1 and seen[0]["soru_id"] == q.id and "«Rapor işi» için:" in seen[0]["soru"],
          f"opening a question announces it (MM5 -> VoiceGate): {seen}")
    check(b.current("ses")["mission_id"] == "M1" and b.current("metin") is None, "current per channel")
    with b.supersede("ses"):
        check(_open() == [] and b.current("ses") is None, "foreground question takes the channel")
        check(len(b.queued()) == 1, "mission question requeued, not lost")
    o = _open()
    check(len(o) == 1 and o[0].id != q.id and o[0].details["mission_id"] == "M1", "asked again afterwards")
    check(not b.resolve(q.id, True), "an answer to the withdrawn question is refused")
    check(b.resolve(o[0].id, True), "the reopened one resolves")


def test_no_voice():
    import ast
    src = (ROOT / "core" / "task_engine" / "approval_broker.py").read_text(encoding="utf-8")
    names = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
    check(not names & {"speak", "listen_once", "converse"}, f"broker never speaks or listens: {names & {'speak'}}")


def test_restored_with_live_waiter():
    answers = []
    b = _fresh(on_answer=lambda mid, item, res: answers.append((mid, bool(res))))
    ne = "ortak arşivi kalıcı sileceğim"
    m1 = _mission("C1", "Büyük iş", [(5.0, "delete_file", ne)], parent_id="R9")
    m2 = _mission("C2", "Büyük iş", [(6.0, "delete_file", ne)], parent_id="R9")
    b.recover([m1, m2])
    check(len(_open()) == 1 and len(b.queued()) == 1, "restored siblings share one question")
    out = {}
    ev = threading.Event()
    t = threading.Thread(target=_ask, args=(b, out, "C1", "Büyük iş", ne),
                         kwargs={"root_mid": "R9", "cancel_event": ev})
    t.start()
    time.sleep(0.1)
    ev.set()
    t.join(2)
    check(out.get("C1", 1) is None and len(b.queued()) == 1 and len(_open()) == 1,
          "a cancelled live waiter does not drop the record-backed question")
    t = threading.Thread(target=_ask, args=(b, out, "C1", "Büyük iş", ne), kwargs={"root_mid": "R9", "tier": "P1"})
    t.start()
    time.sleep(0.1)
    check(b.queued()[0]["missions"] == ["C1", "C2"], "live mission joins the restored question")
    b.resolve(_open()[0].id, True)
    t.join(2)
    check(out.get("C1") is True, "the live waiter got the answer")
    check(answers == [("C2", True)], f"the restored sibling with no thread resumes via on_answer: {answers}")


def test_tier_upgrade_on_join():
    b = _fresh()
    out = {}
    ts = [threading.Thread(target=_ask, args=(b, out, "X1", "İş", "başka klasörü sileceğim"), kwargs={"tier": "P2"}),
          threading.Thread(target=_ask, args=(b, out, "Y1", "İş", "aynı klasörü sileceğim"),
                           kwargs={"tier": "P3", "root_mid": "R"}),
          threading.Thread(target=_ask, args=(b, out, "Y2", "İş", "aynı klasörü sileceğim"),
                           kwargs={"tier": "P1", "root_mid": "R"})]
    for t in ts:
        t.start()
        time.sleep(0.05)
    time.sleep(0.1)
    order = [x["missions"] for x in b.queued()]
    check(order[0] == ["Y1", "Y2"], f"a P1 sibling lifts the shared question: {order}")
    for _ in range(2):
        b.resolve(_wait_open(1)[0].id, True)
    for t in ts:
        t.join(2)
    check(out == {"X1": True, "Y1": True, "Y2": True}, f"all answered: {out}")


def main():
    for fn in (test_restart_two_waiting, test_recover_withdraws_gone, test_live_one_at_a_time_tier_order,
               test_dedup_fanout_and_extra, test_away_expiry_cancel, test_supersede_and_announce, test_restored_with_live_waiter,
               test_tier_upgrade_on_join, test_no_voice):
        fn()
    print(f"APPROVAL BROKER TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
