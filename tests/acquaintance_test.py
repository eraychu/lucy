"""C6 T1 — acquaintance book (`core/mind/acquaintance.py`) + the Understanding hook in `mind/turn_control.py`.

The book keeps what Eray did right after Lucy's own lines and decisions (structural flags, no keyword reading), never
records in a meeting / paused Omni, persists with a debounced atomic save, and the hook never delays the reply.
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="acq_"))

from core import bus  # noqa: E402
from core.mind import acquaintance as A  # noqa: E402
from core.understanding.schema import Anlam, DurumDegisikligi, OneriCevabi, Tutum  # noqa: E402

PASS = 0
SIT = {"gizli": False, "etkinlik": "oyun", "medya": "", "eray_vardi": True}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh(name: str) -> Path:
    p = TMP / f"{name}.json"
    A.reset_for_tests(str(p))
    return p


def sit(**kw):
    d = dict(SIT)
    d.update(kw)
    return patch.object(A, "_situation", lambda: dict(d))


def lucy_anlam(**kw):
    kw.setdefault("guven", 0.9)
    return Anlam(kime=kw.pop("kime", "lucy"), anlam=kw.pop("anlam", "x"), **kw)


def lucy_line_and_decision():
    fresh("lucy")
    long = "ş" * 250
    with sit():
        bus.publish(bus.LUCY_SPOKE, text=long, source="watch")
        bus.publish(bus.LUCY_SPOKE, text="cevabım", source="chat")   # a chat reply is not a spontaneous line
        bus.publish(bus.YASAM_KARAR, v=1, secenek="hobi:gezinmek", tur="beden", etkinlik="", neden="", kaynak="",
                    sonuc="basladi", deneyim_id="d7", secim_id="s1")
        bus.publish(bus.YASAM_KARAR, v=1, secenek="soz:yorum", tur="soz", sonuc="yapildi", deneyim_id="", secim_id="s2")
        bus.publish(bus.YASAM_KARAR, v=1, secenek="hobi:dans", tur="beden", sonuc="engellendi", deneyim_id="",
                    secim_id="s3")
    ev = A.evidence()
    check(len(ev) == 2, f"one spontaneous line + one visible decision: {ev}")
    line, karar = ev
    check(line["kim"] == "lucy" and line["kaynak"] == "watch" and len(line["metin"]) == A.TEXT_CAP
          and line["uzunluk"] == 250 and line["etkinlik"] == "oyun", f"line capped, length exact: {line}")
    check(karar["kaynak"] == "karar" and karar["secenek"] == "hobi:gezinmek" and karar["deneyim_id"] == "d7"
          and karar["metin"] == "", f"decision keeps deneyim_id: {karar}")
    check(not A.has_new_evidence(), "unanswered Lucy lines alone are not new evidence")


def eray_turn():
    fresh("eray")
    with sit():
        rid = A.note_eray_turn(lucy_anlam(tutum=(Tutum("saka", 0.8),)), "haha iyiydi", [], heard_at=100.0)
        none = A.note_eray_turn(lucy_anlam(kime="baska"), "anne geliyorum", [], heard_at=101.0)
    check(rid and none is None, f"Lucy-addressed turn recorded, someone else's not: {rid} {none}")
    rec = A.evidence()[0]
    check(rec["tutum"] == [{"tur": "saka", "siddet": 0.8}] and rec["yuklu"] and rec["kime"] == "lucy",
          f"stance carried, loaded: {rec}")
    check(A.has_new_evidence(), "a loaded Eray turn is new evidence")


def request_record():
    fresh("rica")
    ch = DurumDegisikligi(tur="rica", davranis="yorum", yon="azalt", gecerlilik="bu_etkinlik", ayrinti="yorum azalt")
    with sit():
        A.note_eray_turn(lucy_anlam(durum_degisikligi=(ch,)), "biraz az yorum yap", ["rica (yorum azalt)"],
                         heard_at=10.0)
        A.note_eray_turn(lucy_anlam(durum_degisikligi=(ch,)), "başka söz", [], heard_at=50.0)
    a, b = A.evidence()
    check(a["degisiklikler"] == [{"tur": "rica", "davranis": "yorum", "yon": "azalt", "gecerlilik": "bu_etkinlik"}]
          and a["yuklu"], f"applied request carried structurally: {a}")
    check(b["degisiklikler"] == [] and not b["yuklu"], f"an unapplied change is not recorded as applied: {b}")
    fresh("rica2")
    ch2 = DurumDegisikligi(tur="rica", davranis="saka", yon="azalt", gecerlilik="bugun", ayrinti="saka azalt")
    with sit():
        A.note_eray_turn(lucy_anlam(durum_degisikligi=(ch, ch2)), "az yorum az şaka", ["rica (yorum azalt)"],
                         heard_at=10.0)
    got = A.evidence()[0]["degisiklikler"]
    check([d["davranis"] for d in got] == ["yorum"], f"of two requests only the applied one is recorded: {got}")


def proposal_answer():
    fresh("oneri")
    oc = OneriCevabi(soru_id="w1", tur="kabul", alinti="olur", guven=0.9)
    with sit():
        A.note_eray_turn(lucy_anlam(oneri_cevabi=oc), "olur gidelim", [], heard_at=1.0)
        bad = OneriCevabi(soru_id="w2", tur="kabul", alinti="olursa", guven=0.9)
        A.note_eray_turn(lucy_anlam(oneri_cevabi=bad), "olur mu bilmem", [], heard_at=40.0)
    a, b = A.evidence()
    check(a.get("oneri_cevabi") == {"soru_id": "w1", "tur": "kabul"} and a["yuklu"], f"validated answer: {a}")
    check("oneri_cevabi" not in b and not b["yuklu"], f"an unproven quote is no proposal answer: {b}")


def reacted_after_line():
    fresh("sonra")
    with sit():
        l1 = A.note_lucy_line("bu oyunu sevdim", "watch", now=100.0)
        e1 = A.note_eray_turn(lucy_anlam(), "hı", [], heard_at=105.0)
        l2 = A.note_lucy_line("bak şuraya", "watch", now=110.0)
    by = {r["id"]: r for r in A.evidence()}
    check(by[l1]["sonra_eray_konustu"] and by[l1]["tepkili"], f"line answered → reacted: {by[l1]}")
    check(not by[l2]["sonra_eray_konustu"] and not by[l2]["tepkili"], f"later line not answered: {by[l2]}")
    check(by[e1]["onceki_lucy"] == l1 and not by[e1]["yuklu"], f"neutral reply links the line: {by[e1]}")
    check(A.has_new_evidence(), "a reacted line is new evidence")
    with sit():
        A.note_eray_turn(lucy_anlam(), "tamam", [], heard_at=108.0)   # heard before l2 → does not answer it
    check(not {r["id"]: r for r in A.evidence()}[l2]["tepkili"], "an utterance heard before a line does not answer it")


def silenced():
    fresh("sus")
    ch = DurumDegisikligi(tur="sessizlik", gecerlilik="bu_etkinlik")
    with sit():
        l1 = A.note_lucy_line("şu karakter çok saçma", "watch", now=1.0)
        A.note_eray_turn(lucy_anlam(durum_degisikligi=(ch,)), "sus biraz", ["sessizlik"], heard_at=2.0)
    rec = {r["id"]: r for r in A.evidence()}[l1]
    check(rec["susturuldu"] and rec["tepkili"], f"silencing change marks the line: {rec}")


def silence_close():
    fresh("cevapsiz")
    with sit():
        here = A.note_lucy_line("hey", "watch", now=1.0)
    with sit(eray_vardi=False):
        away = A.note_lucy_line("orada mısın", "watch", now=2.0)
    check(not A.has_new_evidence(), "open lines are not evidence yet")
    closed = A.close_unanswered(now=3.0)
    by = {r["id"]: r for r in A.evidence()}
    check(set(closed) == {here, away} and by[here]["tepkili"] and by[here]["cevapsiz"], f"silence-close: {by}")
    check(not by[away]["tepkili"] and by[away]["kapandi"], f"unanswered while away stays neutral: {by[away]}")
    check(A.has_new_evidence(), "a silence-close while present is evidence")
    with sit():
        A.note_eray_turn(lucy_anlam(), "geldim", [], heard_at=4.0)
    check(not {r["id"]: r for r in A.evidence()}[away]["sonra_eray_konustu"], "a closed line is not answered later")


def neutral_chat_no_evidence():
    fresh("notr")
    with sit():
        for i in range(20):
            A.note_eray_turn(lucy_anlam(), f"dosyayı aç {i}", [], heard_at=float(i * 30))
    check(len(A.evidence()) == 20 and not A.has_new_evidence(), "20 neutral task turns → no new evidence")


def dedupe():
    fresh("tekrar")
    ch = DurumDegisikligi(tur="rica", davranis="saka", yon="azalt", gecerlilik="bugun", ayrinti="saka azalt")
    with sit():
        a = A.note_eray_turn(lucy_anlam(), "bugün az şaka", [], heard_at=100.0)
        b = A.note_eray_turn(lucy_anlam(), "bugün az şaka", [], heard_at=100.0)
        c = A.note_eray_turn(lucy_anlam(durum_degisikligi=(ch,)), "bugün az şaka", ["rica (saka azalt)"],
                             heard_at=103.0)   # interruption path: same utterance re-understood
    ev = A.evidence()
    check(a == b == c and len(ev) == 1, f"same utterance recorded once: {a} {b} {c} {ev}")
    check(ev[0]["degisiklikler"] and ev[0]["yuklu"], f"re-understanding merges its applied change: {ev[0]}")
    with sit():
        d = A.note_eray_turn(lucy_anlam(), "bugün az şaka", [], heard_at=300.0)
    check(d != a, "the same words much later are a new utterance")


def privacy():
    fresh("gizli")
    with sit(gizli=True):
        bus.publish(bus.LUCY_SPOKE, text="merhaba", source="watch")
        bus.publish(bus.YASAM_KARAR, v=1, secenek="hobi:gezinmek", tur="beden", sonuc="basladi", deneyim_id="d1")
        r = A.note_eray_turn(lucy_anlam(tutum=(Tutum("saka", 0.8),)), "haha", [], heard_at=1.0)
    check(r is None and A.evidence() == [], "meeting / paused Omni → nothing recorded")
    # the real situation reader: meeting activity, then a paused Omni
    from core.mind import initiative, rapport

    with patch.object(initiative, "current_activity", lambda: "görüşme"), \
            patch.object(rapport, "situation", lambda: {"tur": "izliyor", "medya": "x"}):
        check(A._situation()["gizli"], "a meeting is private even while media plays")

    class _Omni:
        @staticmethod
        def status():
            return {"paused": True}

    with patch.dict(sys.modules, {"perception.omni_watch": _Omni}), \
            patch.object(initiative, "current_activity", lambda: "oyun"), \
            patch.object(rapport, "situation", lambda: {"tur": "oyun", "medya": ""}):
        check(A._situation()["gizli"], "paused Omni is private")
        check(A.note_lucy_line("selam", "watch") is None, "no line while Omni is paused")


def persistence():
    p = fresh("kalici")
    with sit():
        l1 = A.note_lucy_line("ilk", "watch", now=1.0)
        A.note_eray_turn(lucy_anlam(tutum=(Tutum("sitem", 0.6),)), "yine mi", [], heard_at=2.0)
    check(not p.exists(), "append is in memory (debounced save)")
    check(A.flush() and p.exists(), "flush writes the book")
    before = A.evidence()
    A._S.update(items=[], next=1, loaded=False, last_eray=None)
    check(A.evidence() == before, f"book reloads from the file: {A.evidence()} vs {before}")
    leftovers = [x.name for x in p.parent.iterdir() if x.name.startswith(p.name) and x.name != p.name]
    check(not leftovers, f"atomic write leaves no temp file: {leftovers}")
    # transient read error: not read-only, the unread file is not overwritten, records merge with fresh ids
    A._S.update(items=[], next=1, loaded=False, last_eray=None)
    real_read = Path.read_text

    def locked(self, *a, **kw):
        if self == p:
            raise PermissionError("locked")
        return real_read(self, *a, **kw)

    with patch.object(Path, "read_text", locked), sit():
        mid = A.note_lucy_line("kilitliyken", "watch", now=3.0)
        A.flush()
    check(mid is not None and A._S["unread"], "a read error does not stop recording")
    check([r["id"] for r in A.evidence()][:2] == [l1, before[1]["id"]] and len(A.evidence()) == 3,
          f"file read later, merged: {A.evidence()}")
    ids = [r["id"] for r in A.evidence()]
    check(len(set(ids)) == 3 and ids[2] not in (l1, before[1]["id"]), f"no id reused after merge: {ids}")
    # corrupt file → empty book, process keeps working
    A.flush()
    p.write_text("{bozuk", encoding="utf-8")
    A._S.update(items=[], next=1, loaded=False, last_eray=None)
    check(A.evidence() == [] and not A._S["unread"], "corrupt file → empty book, not read-only")
    with sit():
        check(A.note_lucy_line("yeniden", "watch", now=9.0), "records again after a corrupt file")
    # unknown fields are dropped on read
    import json

    p.write_text(json.dumps({"v": 1, "next": 5, "kayitlar": [{"id": "k4", "an": 1, "kim": "lucy", "metin": "a",
                                                              "fazla": "x"}, {"kim": "eray"}]}), encoding="utf-8")
    A._S.update(items=[], next=1, loaded=False, last_eray=None)
    ev = A.evidence()
    check(len(ev) == 1 and "fazla" not in ev[0], f"unknown fields and broken records dropped: {ev}")


def size_bound():
    fresh("sinir")
    with sit():
        first = A.note_lucy_line("a" * 199, "watch", now=0.0)
        for i in range(1, 80):
            A.note_lucy_line("b" * 199, "watch", now=float(i))
    ev = A.evidence()
    total = sum(len(r["metin"]) for r in ev)
    check(total <= A.BOOK_CHAR_BUDGET and len(ev) <= A.BOOK_MAX_ITEMS, f"bounded: {total} {len(ev)}")
    check(first not in {r["id"] for r in ev}, "oldest dropped first")
    with sit():
        A.note_eray_turn(lucy_anlam(tutum=(Tutum("saka", 0.8),)), "c" * 199, [], heard_at=1000.0)
        for i in range(60):
            A.note_lucy_line("d" * 199, "watch", now=2000.0 + i)
    check(any(r["kim"] == "eray" for r in A.evidence()), "a loaded record outlives newer neutral ones")
    last = max(A._id_num(r["id"]) for r in A.evidence())
    A.clear([r["id"] for r in A.evidence()])
    with sit():
        nid = A.note_lucy_line("yeni", "watch", now=5000.0)
    check(A._id_num(nid) > last, f"ids are never reused: {nid} after k{last}")


def clear_and_fence():
    p = fresh("cit")
    with sit():
        a = A.note_lucy_line("x", "watch", now=1.0)
        b = A.note_eray_turn(lucy_anlam(tutum=(Tutum("saka", 0.8),)), "y", [], heard_at=2.0)
    A.clear([a])
    check([r["id"] for r in A.evidence()] == [b], "clear removes evaluated records")
    g = A.generation()
    A.clear_all()
    check(A.generation() == g + 1 and A.evidence() == [], "clear_all bumps the generation and empties the book")
    import json

    check(json.loads(p.read_text(encoding="utf-8"))["kayitlar"] == [], "the wipe reaches the file at once")
    # a failed wipe write is kept for the next save (the old evidence must not come back after a restart)
    with sit():
        A.note_lucy_line("z", "watch", now=3.0)
    A.flush()
    with patch.object(A, "atomic_write_json", side_effect=PermissionError("locked")):
        A.clear_all()
    check(A._S["pending"] is not None and A._S["pending"]["kayitlar"] == [], "failed wipe write stays pending")
    check(A.flush() and json.loads(p.read_text(encoding="utf-8"))["kayitlar"] == [], "the retry lands the wipe")
    # clear while the file is unread: a memory id never deletes the file's record with the same id
    p.write_text(json.dumps({"v": 1, "next": 2, "kayitlar": [{"id": "k1", "an": 1.0, "kim": "lucy", "metin": "f"}]}),
                 encoding="utf-8")
    A._S.update(items=[], next=1, loaded=False, last_eray=None)
    real_read = Path.read_text

    def locked(self, *a, **kw):
        if self == p:
            raise PermissionError("locked")
        return real_read(self, *a, **kw)

    with patch.object(Path, "read_text", locked), sit():
        mid = A.note_lucy_line("m", "watch", now=5.0)
        A.clear([mid])
    check(mid == "k1" and [r["metin"] for r in A.evidence()] == ["f"], f"file record survives: {A.evidence()}")


def hook_after_event():
    """The hook runs after the reply event is set; the book file is written later (debounced)."""
    from mind import turn_control as T

    p = fresh("kanca")
    go = threading.Event()
    seen = {}
    boxes = []

    def fake_understand(text, source="voice", hints=None):
        go.wait(5.0)
        return lucy_anlam(tutum=(Tutum("saka", 0.8),))

    real = A.note_eray_turn

    def spy(anlam, text, applied=None, heard_at=None, now=None):
        seen["ev"] = boxes[0]["ev"].is_set()
        seen["file"] = p.exists()
        seen["heard_at"] = heard_at
        return real(anlam, text, applied, heard_at=heard_at, now=now)

    with patch("core.understanding.understand", side_effect=fake_understand), \
            patch.object(T, "_apply_changes", lambda a, t, running=None: []), \
            patch.object(T, "_answer_missions", lambda a: []), \
            patch.object(T, "_apply_feelings", lambda a, t: None), \
            patch.object(T, "_apply_will", lambda a, t, h=None: None), \
            patch.object(A, "note_eray_turn", spy), sit():
        boxes.append(T._start_understanding("haha"))
        go.set()
        boxes[0]["ev"].wait(5.0)
        for _ in range(100):
            if A.evidence():
                break
            time.sleep(0.02)
    check(seen.get("ev") is True and seen.get("file") is False, f"ev set before any book write: {seen}")
    check(isinstance(seen.get("heard_at"), float), "heard_at passed to the book")
    check(len(A.evidence()) == 1 and A.flush() and p.exists(), "record kept, saved on flush")


def hook_error_swallowed():
    from mind import turn_control as T

    calls = []

    def boom(*a, **kw):
        raise RuntimeError("book broke")

    with patch("core.understanding.understand", lambda text, source="voice", hints=None: lucy_anlam()), \
            patch.object(T, "_apply_changes", lambda a, t, running=None: calls.append("changes") or ["x"]), \
            patch.object(T, "_answer_missions", lambda a: []), \
            patch.object(T, "_apply_feelings", lambda a, t: calls.append("feel")), \
            patch.object(T, "_apply_will", lambda a, t, h=None: calls.append("will")), \
            patch.object(A, "note_eray_turn", boom), patch.object(T, "_swallowed", lambda *a, **k: calls.append("sw")):
        box = T._start_understanding("selam")
        box["ev"].wait(5.0)
        for _ in range(100):
            if "sw" in calls:
                break
            time.sleep(0.02)
    check(box["anlam"] is not None and box["applied"] == ["x"], f"box filled despite a hook error: {box}")
    check(calls[:3] == ["changes", "feel", "will"] and "sw" in calls, f"feelings/will ran, error swallowed: {calls}")


def tone_in_appraise_meta():
    """T1→T5a contract: the utterance appraisal carries Understanding's `ton`."""
    from mind import turn_control as T

    got = []
    import soul.affect as SA
    from soul import mood, repair_loop

    with patch.object(SA, "appraise", lambda ev: got.append(ev.meta)), \
            patch.object(SA, "preferred_other", lambda *a, **k: None), \
            patch.object(repair_loop, "after_user_message", lambda *a, **k: None), \
            patch.object(mood, "emotion_axes", lambda: {}), \
            patch("core.emotion_sync.push", lambda: None):
        T._FELT.update(text="", at=0.0)
        T._apply_feelings(lucy_anlam(ton="aceleci", tutum=(Tutum("saka", 0.5),)), "hızlı ol")
    check(got and got[0].get("ton") == "aceleci" and "tutum" in got[0], f"ton in appraise meta: {got}")


def backup_skips_book():
    import shutil

    from core import data_paths, state_backup as sb

    tmp = Path(tempfile.mkdtemp(prefix="acq_sb_"))
    (tmp / "data").mkdir()
    (tmp / "memory").mkdir()
    for n in ("mood.json", "acquaintance.json"):
        (tmp / "data" / n).write_text("{}", encoding="utf-8")
    old_base, old_real = data_paths.BASE_DIR, data_paths.real_data
    try:
        data_paths.BASE_DIR = tmp
        data_paths.real_data = lambda: True
        d = sb.snapshot("t1")
        check(d is not None and sorted(x.name for x in d.iterdir()) == ["mood.json"], "snapshot skips the book")
        (d / "acquaintance.json").write_text("{}", encoding="utf-8")   # an old snapshot that still has one
        check(sb.restore(d) == ["mood.json"], "restore never brings the book back")
    finally:
        data_paths.BASE_DIR, data_paths.real_data = old_base, old_real
        shutil.rmtree(tmp, ignore_errors=True)


def source_audit():
    src = (ROOT / "core" / "mind" / "acquaintance.py").read_text(encoding="utf-8")
    check("import re" not in src and " re." not in src, "no regex in the book (reactions come from Understanding)")
    tc = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")
    i_set, i_hook = tc.index('box["ev"].set()'), tc.index("_note_acquaintance(box[")
    check(i_hook > i_set, "turn_control: the hook sits after ev.set()")
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    check("data/acquaintance.json" in gi and "data/acquaintance.json.*" in gi, "book is gitignored")


def main() -> int:
    tests = (lucy_line_and_decision, eray_turn, request_record, proposal_answer, reacted_after_line, silenced,
             silence_close, neutral_chat_no_evidence, dedupe, privacy, persistence, size_bound, clear_and_fence,
             hook_after_event, hook_error_swallowed, tone_in_appraise_meta, backup_skips_book, source_audit)
    for fn in tests:
        fn()
    A.reset_for_tests(str(TMP / "end.json"))
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"ACQUAINTANCE TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
