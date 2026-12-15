"""C6 T1 + T3 — acquaintance book (`core/mind/acquaintance.py`), the Understanding hook in `mind/turn_control.py` and
the boundary evaluation (structural validation rules a-e, FENCE, restart without double apply, D15 isolation, own
`tanima` model purpose).

The book keeps what Eray did right after Lucy's own lines and decisions (structural flags, no keyword reading), never
records in a meeting / paused Omni, persists with a debounced atomic save, and the hook never delays the reply.
"""
import json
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

from core import bus, config  # noqa: E402
from core.mind import acquaintance as A  # noqa: E402
from core.mind import rapport as R  # noqa: E402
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
        bus.publish(bus.YASAM_KARAR, v=2, secenek="git:gez", tur="git", etkinlik="", neden="", kaynak="",
                    sonuc="basladi", deneyim_id="d7")
        bus.publish(bus.YASAM_KARAR, v=2, secenek="soyle", tur="soyle", sonuc="yapildi", deneyim_id="")
        bus.publish(bus.YASAM_KARAR, v=2, secenek="jest:dance", tur="jest", sonuc="olmadi", deneyim_id="")
    ev = A.evidence()
    check(len(ev) == 2, f"one spontaneous line + one visible decision: {ev}")
    line, karar = ev
    check(line["kim"] == "lucy" and line["kaynak"] == "watch" and len(line["metin"]) == A.TEXT_CAP
          and line["uzunluk"] == 250 and line["etkinlik"] == "oyun", f"line capped, length exact: {line}")
    check(karar["kaynak"] == "karar" and karar["secenek"] == "git:gez" and karar["deneyim_id"] == "d7"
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
    check(total <= config.get("tanima.kitap_karakter") and len(ev) <= config.get("tanima.kitap_kayit"), f"bounded: {total} {len(ev)}")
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
    check(got[0].get("guven") == 0.9, f"REV: Understanding confidence reaches the appraisal (emin değilsin): {got}")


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


# ---------------------------------------------------------------- T3: boundary evaluation
OPUS = "claude-opus-5-5"
ERAY_SOZU = "oyun oynarken bu kadar konuşma artık"


def ev_fresh(name: str) -> Path:
    p = fresh(name)
    R.reset_for_tests(str(TMP / f"{name}_rapport.json"))
    return p


def seed_negative(etkinlik: str = "oyun", text: str = ERAY_SOZU, t: float = 1.0) -> tuple:
    """A Lucy line in a game, then Eray's belittling turn to Lucy (polarity `azalt`)."""
    with sit(etkinlik=etkinlik):
        lid = A.note_lucy_line("bu bölüm zor görünüyor", "watch", now=t)
        eid = A.note_eray_turn(lucy_anlam(tutum=(Tutum("kucumseme", 0.7),)), text, [], heard_at=t + 1.0)
    return lid, eid


def model(out, name: str = OPUS, calls: list | None = None):
    def f(messages):
        if calls is not None:
            calls.append(messages)
        return (out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)), name
    return f


def yeni_op(kanit, **kw) -> dict:
    d = {"islem": "yeni", "metin": "Oyun oynarken laf atmamdan hoşlanmıyor", "davranis": "yorum", "yon": "azalt",
         "baglam": "", "guc": "orta", "kanit": kanit, "ozet": "oyunda yorumuma bozuldu"}
    d.update(kw)
    return d


def cikti(ogr=(), hat=()) -> dict:
    return {"tanima": {"ogrendiklerim": list(ogr)}, "hatiralar": list(hat)}


# Synthetic records for the pure validation rules.
L1 = {"id": "k1", "kim": "lucy", "etkinlik": "oyun", "metin": "bu bölüm zor", "tepkili": True, "kapandi": True,
      "sonra_eray_konustu": True}
E2 = {"id": "k2", "kim": "eray", "etkinlik": "oyun", "metin": ERAY_SOZU, "yuklu": True,
      "tutum": [{"tur": "kucumseme", "siddet": 0.7}]}
L3 = {"id": "k3", "kim": "lucy", "etkinlik": "oyun", "metin": "hadi bakalım", "tepkili": True, "kapandi": True,
      "cevapsiz": True, "eray_vardi": True}
L4 = {"id": "k4", "kim": "lucy", "etkinlik": "oyun", "metin": "ses yok", "tepkili": False, "kapandi": True,
      "cevapsiz": True, "eray_vardi": False}
E5 = {"id": "k5", "kim": "eray", "etkinlik": "izliyor", "metin": "haha bu çok iyiydi gerçekten", "yuklu": True,
      "tutum": [{"tur": "saka", "siddet": 0.8}]}
EV = [L1, E2, L3, L4, E5]


def imp(iid: str, davranis: str = "yorum", yon: str = "azalt", baglam: str = "oyun", metin: str = "x",
        siddet: float = 0.55, kanit=()) -> dict:
    return {"id": iid, "metin": metin, "davranis": davranis, "yon": yon, "baglam": baglam, "siddet": siddet,
            "kanit": list(kanit), "karsi_kanit": [], "durum": "gecerli", "guncellendi": 0.0}


def reasons(out, impressions=()) -> tuple:
    kabul, red = A.validate(out, EV, list(impressions))
    return kabul, [r["neden"] for r in red]


def prompt_prefix_fixed():
    a = A.build_prompt([L1, E2], [], [])
    b = A.build_prompt([E5, L3], [imp("i1")], [{"davranis": "yorum", "yon": "azalt", "gecerlilik": "bugun",
                                                 "metin": "az yorum"}], ["kırgınlık: hafif"])
    check(a[0] == b[0] and a[0]["content"] == A._SISTEM, "istem_onek_sabit: system prefix byte-identical")
    user = a[1]["content"]
    check('<dis_veri kaynak="tanima_kanit">' in user and "k1 | lucy | oyun" in user
          and "k2 | eray | oyun | tutum: kucumseme 0.7" in user, f"compact lines as declared data: {user}")
    check("<dis_veri" in b[1]["content"].split("Kanıt defteri")[0], "impressions / requests also declared data")
    check("tepkiler" not in A._SISTEM, "no `tepkiler` section (`_tepki` is the single reaction mapping)")


def rule_kanit_and_lucy_only():
    _k, n = reasons(cikti([yeni_op([]), yeni_op(["k99"]), yeni_op(["k4"])]))
    check(n == ["kanit", "kanit", "yalniz_lucy"], f"kanitsiz_ret / unknown id / yalniz_lucy_ret: {n}")


def rule_a_polarity():
    k, n = reasons(cikti([yeni_op(["k2"], yon="artir")]))
    check(n == ["yon"] and not k["tanima"], f"(a) yeni yon against the cited stance rejected: {n}")
    k, n = reasons(cikti([{"islem": "guclendir", "izlenim_id": "i1", "kanit": ["k5"]}]),
                   [imp("i1", baglam="")])
    check(n == ["yon"], f"(a) reinforce needs a same-direction signal: {n}")
    k, n = reasons(cikti([{"islem": "zayiflat", "izlenim_id": "i1", "kanit": ["k5"]}]), [imp("i1", baglam="")])
    check(n == [] and k["tanima"][0]["islem"] == "zayiflat", f"(a) a laugh weakens 'comment less': {k} {n}")


def rule_b_context():
    k, n = reasons(cikti([yeni_op(["k2"], baglam="izliyor")]))
    check(n == ["baglam"], f"(b) baglam of no cited record rejected: {n}")
    k, _n = reasons(cikti([yeni_op(["k1", "k2"])]))
    check(k["tanima"][0]["baglam"] == "oyun", f"(b) one context only: coerced: {k}")
    k, _n = reasons(cikti([yeni_op(["k2", "k5"], yon="azalt")]))
    check(k["tanima"][0]["baglam"] == "", f"(b) '' kept across two activities: {k}")
    _k, n = reasons(cikti([{"islem": "zayiflat", "izlenim_id": "i1", "kanit": ["k5"]}]), [imp("i1")])
    check(n == ["baglam"], f"(b) evidence from another activity cannot touch an 'oyun' impression: {n}")


def rule_c_silence():
    _k, n = reasons(cikti([yeni_op(["k3"])]))
    check(n == ["yeni_eraysiz"], f"(c) silence alone forms no new impression: {n}")
    k, n = reasons(cikti([{"islem": "guclendir", "izlenim_id": "i1", "kanit": ["k3"]}]), [imp("i1")])
    check(n == [] and k["tanima"][0]["islem"] == "guclendir", f"(c) silence may reinforce: {n}")
    _k, n = reasons(cikti([{"islem": "birak", "izlenim_id": "i1", "kanit": ["k3"]}]), [imp("i1", yon="artir")])
    check(n == ["birak_eraysiz"], f"(c) silence alone cannot release an impression: {n}")


def rule_d_catalog_and_half():
    _k, n = reasons(cikti([yeni_op(["k2"], davranis="ucmak"), yeni_op(["k2"], yon=""),
                           yeni_op(["k2"], davranis="", yon="azalt"), yeni_op(["k2"], guc="cok"),
                           {"islem": "guclendir", "izlenim_id": "yok", "kanit": ["k2"]}, {"islem": "sil"}]))
    check(n == ["davranis", "yarim", "yarim", "guc", "izlenim_id", "islem"], f"(d) catalog / half / id: {n}")
    k, n = reasons(cikti([yeni_op(["k2"], davranis="kiskanclik")]))
    check(n == [] and k["tanima"][0]["davranis"] == "kiskanclik", f"impression-only target accepted: {n}")


def rule_e_duplicates_and_bound():
    k, n = reasons(cikti([yeni_op(["k2"])]), [imp("i1")])
    check(n == [] and k["tanima"][0] == {"islem": "guclendir", "izlenim_id": "i1", "kanit": k["tanima"][0]["kanit"],
                                         "siddet": R.strength_for("orta")}, f"(e) duplicate yeni -> reinforce: {k}")
    k, n = reasons(cikti([yeni_op(["k2"], davranis="", yon="", metin="Oyun  oynarken, sessizlik ister")]),
                   [imp("i2", davranis="", yon="", metin="oyun oynarken sessizlik ister")])
    check(n == [] and k["tanima"][0]["islem"] == "guclendir", f"(e) duplicate info impression -> reinforce: {k}")
    _k, n = reasons(cikti([yeni_op(["k2"]), yeni_op(["k1", "k2"])]))
    check(n == ["cift"], f"(e) the same new impression twice in one batch: {n}")
    many = [imp(f"i{x}", davranis="", yon="", metin=f"bilgi {x}", siddet=0.5 + x / 1000) for x in range(A.IZLENIM_SAKLA)]
    k, n = reasons(cikti([yeni_op(["k2"])]), many)
    drops = [o for o in k["tanima"] if o["islem"] == "birak"]
    check(n == [] and drops == [{"islem": "birak", "izlenim_id": "i0"}], f"(e) storage bound drops the weakest: {k}")


def privacy_paraphrase():
    _k, n = reasons(cikti([yeni_op(["k2"], metin="Eray dedi ki " + ERAY_SOZU)]))
    check(n == ["ham_soz"], f"an impression quoting Eray verbatim is rejected: {n}")
    _k, n = reasons(cikti([yeni_op(["k2"], metin="Bana " + " ".join(ERAY_SOZU.split()[1:6]) + " dedi")]))
    check(n == ["ham_soz"], f"a partial verbatim quote (5 consecutive words) is rejected too: {n}")
    k, _n = reasons(cikti([yeni_op(["k2"], ozet=ERAY_SOZU.upper() + "!")]))
    check(all(" | " not in e for e in k["tanima"][0]["kanit"]), f"a verbatim paraphrase is dropped: {k}")
    k, _n = reasons(cikti([yeni_op(["k2"])]))
    check(k["tanima"][0]["kanit"] == ["e0:k2 | oyunda yorumuma bozuldu"], f"kanit = <eval>:<id> | paraphrase: {k}")


def memory_items():
    h = {"ozet": "Birlikte güldüğümüz an", "ayrintilar": ["şaka tuttu", "haha bu çok iyiydi gerçekten"],
         "duygu": "neşe", "onem": "guclu", "kanit": ["k5", "k1"]}
    k, n = A.validate({"tanima": [], "hatiralar": [h, dict(h, kanit=["k1"]), dict(h, kanit=["k4"]),
                                                     dict(h, onem="x", kanit=["k5"])]}, EV, [])
    check([r["neden"] for r in n] == ["cift", "yalniz_lucy", "onem"], f"memory rejects: {n}")
    item = k["hatiralar"][0]
    check(item == {"ozet": "Birlikte güldüğümüz an", "ayrintilar": ["şaka tuttu"], "duygu": {"etiket": "neşe"},
                   "onem": "guclu", "kaynak": "tanima:?", "kayit_ref": "e0:k1:hatira"},
          f"memory item for the sink (anchor = earliest evidence, raw detail dropped): {item}")


def evaluate_new_impression():
    ev_fresh("ev_yeni")
    seed_negative()
    calls: list = []
    res = A.evaluate(llm=model(cikti([yeni_op(["k1", "k2"])]), calls=calls))
    imps = R.impressions()
    check(res["durum"] == "tamam" and len(calls) == 1 and len(imps) == 1, f"yeni_izlenim applied: {res}")
    i = imps[0]
    check(i.davranis == "yorum" and i.yon == "azalt" and i.baglam == "oyun" and i.siddet == R.strength_for("orta"),
          f"impression fields: {i}")
    check(i.kaynak == f"tanima:{OPUS}" and res["model"] == OPUS, f"model logged in kaynak: {i.kaynak}")
    check(i.kanit[0] == f"{res['eval_id']}:k1 | oyunda yorumuma bozuldu" and i.kanit[1] == f"{res['eval_id']}:k2",
          f"evidence refs: {i.kanit}")
    check(A.evidence() == [] and not A.has_new_evidence(), "evaluated evidence deleted")
    check(ERAY_SOZU in calls[0][1]["content"], "the isolated call sees the evidence")


def evaluate_grades():
    ev_fresh("ev_derece")
    a = R.note_impression("oyunda az konuşmamı istiyor", "yorum", "azalt", 0.4, "oyun", kanit="x:k0")
    b = R.note_impression("film izlerken susmamı istiyor", "yorum", "azalt", 0.6, "izliyor", kanit="x:k0")
    c = R.note_impression("sabahları yorgun", kanit="x:k0")
    seed_negative()
    with sit(etkinlik="izliyor"):
        A.note_lucy_line("bu sahne güzel", "watch", now=10.0)
        A.note_eray_turn(lucy_anlam(tutum=(Tutum("saka", 0.8),)), "haha evet bu çok iyi", [], heard_at=11.0)
    out = cikti([{"islem": "guclendir", "izlenim_id": a.id, "kanit": ["k2"], "guc": "guclu"},
                 {"islem": "zayiflat", "izlenim_id": b.id, "kanit": ["k4"]},
                 {"islem": "birak", "izlenim_id": c.id, "kanit": ["k2"]}])
    res = A.evaluate(llm=model(out))
    byid = {i.id: i for i in R._S["izlenimler"]}
    check(res["durum"] == "tamam" and byid[a.id].siddet == R.strength_for("guclu"), f"guclendir: {byid[a.id]}")
    check(byid[b.id].siddet < 0.6 and byid[b.id].karsi_kanit, f"zayiflat: {byid[b.id]}")
    check(byid[c.id].durum == "birakildi", f"birak: {byid[c.id]}")


def evaluate_no_double():
    ev_fresh("ev_cift")
    seed_negative()
    A.evaluate(llm=model(cikti([yeni_op(["k2"])])))
    seed_negative(t=20.0)
    ids = [r["id"] for r in A.evidence()]
    A.evaluate(llm=model(cikti([yeni_op([ids[1]])])))
    imps = R.impressions()
    check(len(imps) == 1 and len(imps[0].kanit) == 2, f"cift_kayit_yok: a repeated lesson reinforces: {imps}")


def evaluate_empty_broken_error():
    ev_fresh("ev_bos")
    seed_negative()
    res = A.evaluate(llm=model(cikti()))
    check(res["durum"] == "tamam" and A.evidence() == [] and R.impressions() == [], f"bos_sonuc is valid: {res}")
    for name, llm in (("bozuk_json", model("bu JSON değil {")), ("cagri_hatasi", None)):
        ev_fresh(f"ev_{name}")
        seed_negative()

        def boom(_m):
            raise RuntimeError("503")
        res = A.evaluate(llm=llm or boom)
        ev = A.evidence()
        check(res["durum"] == name and len(ev) == 2 and R.impressions() == [], f"{name}: nothing applied: {res}")
        check(all(not r.get("degerlendiriliyor") for r in ev) and A.has_new_evidence(),
              f"{name}: book kept, stamps removed: {ev}")
    ev_fresh("ev_kanitsiz")
    with sit():
        A.note_lucy_line("açık satır", "watch", now=1.0)
    calls: list = []
    res = A.evaluate(llm=model(cikti(), calls=calls))
    check(res["durum"] == "kanit_yok" and not calls, f"no evidence -> no call: {res}")


def evaluate_summary_private():
    ev_fresh("ev_ozet")
    seed_negative()
    A.evaluate(llm=model(cikti([yeni_op(["k2"]), yeni_op(["k99"])])))
    from core import observation_log

    rows = observation_log.read("degerlendirme")
    row = rows[-1]
    blob = json.dumps(rows, ensure_ascii=False)
    check(row["durum"] == "tamam" and row["uygulanan"] == 1 and row["red"] == {"kanit": 1} and row["model"] == OPUS,
          f"ozet_gizli: counts and labels: {row}")
    check(ERAY_SOZU not in blob and "bozuldu" not in blob and "metin" not in row, "ozet_gizli: no text in the log")


def evaluate_broken_section():
    h = {"ozet": "Oyunda bana kızdığı an", "onem": "orta", "kanit": ["k2"]}
    for tan, hat, want_imp, want_mem in (("bozuk", [h], 0, 1), ({"ogrendiklerim": [yeni_op(["k2"])]}, "x", 1, 0)):
        ev_fresh("ev_bolum")
        seed_negative()
        got: list = []
        res = A.evaluate(llm=model({"tanima": tan, "hatiralar": hat}), sinks={"hatira": got.append})
        check(res["durum"] == "kismi" and len(R.impressions()) == want_imp and len(got) == want_mem,
              f"bolum_bozuk: the valid section still applies: {res} {got}")
        check(len(A.evidence()) == 2, "bolum_bozuk: the book is kept for a re-run")


def evaluate_d15_isolated():
    from core.mind import life

    ev_fresh("ev_d15")
    life_path = TMP / "ev_d15_life.json"
    life.reset_for_tests(str(life_path))
    secret = "GIZLI cumle onbes oyun konusma"
    with sit():
        A.note_lucy_line("bak şuna", "watch", now=1.0)
        A.note_eray_turn(lucy_anlam(tutum=(Tutum("kucumseme", 0.7),)), secret, [], heard_at=2.0)
    calls: list = []
    A.evaluate(llm=model(cikti([yeni_op(["k2"])], [{"ozet": "oyunda bozuldu", "onem": "orta", "kanit": ["k2"]}]),
                         calls=calls), sinks={"hatira": lambda _h: None})
    check(secret in calls[0][1]["content"], "only the isolated tanima call sees Eray's words")
    life.note_eray_state("oyun", now=1_800_000_000.0)
    life_text = life_path.read_text(encoding="utf-8") if life_path.exists() else ""
    check(secret not in life_text, "d15_izole: nothing reaches data/life.json")
    check(secret not in R.STORE.read_text(encoding="utf-8"), "rapport keeps refs + paraphrase, never Eray's words")


SONNET_6I = "claude-sonnet-5-5"


def model_role():
    from core import llm_gateway as gw
    from core import model_policy as mp
    from core.llm.providers import anthropic_provider as ap

    deep = {"thinking": {"type": "adaptive"}, "effort": "medium"}   # 6i: was Opus / high; the model field is gone (model switch)
    # Model switch: tanima is cheap-role, so its chain is the backup pool, the same as learn's (the `background` group
    # puts Haiku in front only when an `anthropic` pair is in the chain: a no-op with the shipped defaults).
    check(mp.role_of(A.AMAC) == "cheap" and mp.chain_for(A.AMAC) == mp.chain_for("learn"),
          f"tanima = the learn chain (the pool): {mp.chain_for('tanima')}")
    check(mp.anthropic_profile("tanima") == deep and "tanima" in mp._ANTHROPIC_PROFILES,
          f"O2: own profile (Sonnet adaptive since 6i), no silent chat fallback: {mp.anthropic_profile('tanima')}")
    raw = json.loads(mp.CONFIG_PATH.read_text(encoding="utf-8"))
    check(raw["anthropic_profiles"].get("tanima") == deep and "tanima" not in raw.get("purposes", {}),
          "agents.json mirrors the tanima profile and writes no chain for it")
    old = mp.CONFIG_PATH
    try:
        mp.CONFIG_PATH = TMP / "yok.json"
        check(mp.anthropic_profile("tanima") == deep and mp.chain_for("tanima") == mp.chain_for("learn"),
              "code tables carry tanima without agents.json")
    finally:
        mp.CONFIG_PATH = old
    check(ap._DEFAULT_PROFILES.get("tanima") == ap._DEFAULT_PROFILES["learn"], "provider fallback table knows tanima")
    check(gw.timeout_for("tanima") == 90.0, "PURPOSE_TIMEOUT tanima = 90 s")
    seen: dict = {}

    def fake_create(**kw):
        seen.update(kw)
        return type("Resp", (), {"model": OPUS, "choices": [type("C", (), {"message": type("M", (), {
            "content": "{}"})()})()]})()

    with patch.object(gw, "create", fake_create):
        text, name = A._yanit(A._model_cagir([{"role": "user", "content": "x"}]))
    check(seen.get("purpose") == "tanima" and text == "{}" and name == OPUS, f"default caller uses tanima: {seen}")
    ev_fresh("ev_llm")
    seed_negative()
    try:
        A.evaluate()
        raised = False
    except RuntimeError:
        raised = True
    check(raised and len(A.evidence()) == 2, "evaluate without an injected llm raises under tests (no network)")


def reset_in_flight():
    ev_fresh("ev_sifir")
    old = R.note_impression("eskiden gelen", "saka", "artir", 0.6, "", kanit="x:k0")
    seed_negative()
    got: list = []

    def llm(_m):
        R.reset("eski haline dön")   # Eray reverts while the call is in flight
        return json.dumps(cikti([yeni_op(["k2"])], [{"ozet": "oyunda bozuldu", "onem": "orta", "kanit": ["k2"]}]))
    res = A.evaluate(llm=llm, sinks={"hatira": got.append})
    check(res["durum"] == "iptal" and R.impressions() == [] and not got, f"sifirlama_ucusta: nothing applied: {res}")
    check(A.evidence() == [] and not A.has_new_evidence(), "sifirlama_ucusta: the reset wiped the book first")
    check(all(i.durum == "birakildi" for i in R._S["izlenimler"] if i.id == old.id), "the old impression released")
    ev_fresh("ev_sifir2")
    seed_negative()
    g = A.generation()
    R.reset("eski haline dön")
    check(A.generation() == g + 1 and A.evidence() == [], "rapport.reset calls acquaintance.clear_all")


def restart_no_double_apply():
    p = ev_fresh("ev_restart")
    seed_negative()
    h = {"ozet": "Oyunda bana kızdığı an", "onem": "orta", "kanit": ["k1", "k2"]}
    out = cikti([yeni_op(["k1", "k2"])], [h])

    def crash(_item):
        raise OSError("disk")   # the process "dies" after the rapport apply
    res1 = A.evaluate(llm=model(out), sinks={"hatira": crash})
    check(res1["durum"] == "kismi" and len(R.impressions()) == 1, f"first run applied rapport only: {res1}")
    A.flush()
    check(all(r.get("degerlendiriliyor") == res1["eval_id"] for r in json.loads(p.read_text("utf-8"))["kayitlar"]),
          "stamps are on disk")
    A._S.update(items=[], next=1, loaded=False, last_eray=None, inflight=None)   # restart: book from the file
    R.reset_for_tests(str(R.STORE), keep_file=True)                               # rapport from its file
    check(A.has_new_evidence(), "a stale stamp is evidence again after a restart")
    got: list = []
    res2 = A.evaluate(llm=model(out), sinks={"hatira": got.append})
    imps = R.impressions()
    check(res2["durum"] == "tamam" and len(imps) == 1 and len(imps[0].kanit) == 2,
          f"restart: no double apply: {res2} {[i.kanit for i in imps]}")
    check(got and got[0]["kayit_ref"] == f"{res1['eval_id']}:k1:hatira", f"memory ref stable across runs: {got}")
    check(A.evidence() == [], "book cleared after the complete run")


def single_flight():
    ev_fresh("ev_tek")
    seed_negative()
    inner: list = []

    def llm(_m):
        inner.append(A.evaluate(llm=model(cikti())))
        return json.dumps(cikti())
    A.evaluate(llm=llm)
    check(inner and inner[0]["durum"] == "ucusta", f"a second evaluation while one flies makes no call: {inner}")
    ev_fresh("ev_acik")
    seed_negative()
    with sit():
        open_id = A.note_lucy_line("hâlâ cevap bekliyor", "watch", now=50.0)
    A.evaluate(llm=model(cikti()))
    left = A.evidence()
    check([r["id"] for r in left] == [open_id] and not left[0].get("degerlendiriliyor"),
          f"an open Lucy line waits for its answer: {left}")


def forget_book_failure():
    """A failed book wipe still drops the impression evidence texts and the tables."""
    from memory import retention

    fresh("b_unut_hata")
    seen: list = []

    def boom():
        raise OSError("disk")
    with patch.object(A, "clear_all", boom), patch.object(R, "forget_evidence", lambda: seen.append(1) or 0):
        out = retention.forget_everything(db_path=TMP / "unut_hata.db", clear_gist=False)
    check(seen == [1] and isinstance(out, dict), f"forget_evidence runs even when clear_all fails: {seen}")


# ---------------------------------------------------------------- T4: boundary wiring
def _counting():
    calls: list = []
    return calls, model(cikti(), calls=calls)


def no_call_without_boundary():
    fresh("b_sinirsiz")
    calls, llm = _counting()
    with patch.object(A, "_model_cagir", llm), sit():
        for i in range(50):
            A.note_lucy_line(f"satır {i}", "watch", now=float(i))
            A.note_eray_turn(lucy_anlam(tutum=(Tutum("kucumseme", 0.7),)), f"söz {i}", [], heard_at=100.0 + i)
    check(A.wait_idle_for_tests(2.0) and not calls, f"sinirsiz_cagri_yok: {len(calls)}")


def boundary_without_evidence():
    fresh("b_kanitsiz")
    calls, llm = _counting()
    for kind in ("etkinlik_bitti", "eray_etkinligi", "sohbet_bitti", "eray_ayrildi"):
        check(A.on_boundary(kind, llm=llm) is False, f"kanitsiz_sinir {kind}")
    check(A.on_boundary("bilinmeyen", llm=llm) is False, "unknown kind: no call")
    A.wait_idle_for_tests(2.0)
    check(not calls, f"kanitsiz_sinir: {len(calls)} calls")


def alt_tab_storm():
    fresh("b_alttab")
    calls, llm = _counting()
    with sit():
        for i in range(50):
            A.note_lucy_line(f"satır {i}", "watch", now=float(i))   # only Lucy lines, nothing reacted yet
    for _ in range(50):
        A.on_boundary("eray_etkinligi", llm=llm)
    A.wait_idle_for_tests(2.0)
    check(not calls, f"alt_tab_firtinasi: {len(calls)}")
    fresh("b_alttab2")
    seed_negative()
    check(A.on_boundary("eray_etkinligi", llm=llm) is True, "an Eray reaction in the book lets the activity change fire")
    A.wait_idle_for_tests(2.0)
    check(len(calls) == 1, "one call")


def one_call_per_boundary():
    ev_fresh("b_tek")
    seed_negative()
    calls, llm = _counting()
    check(A.on_boundary("etkinlik_bitti", "metin yok sayilir", llm=llm) is True, "evidence + boundary starts a worker")
    check(A.wait_idle_for_tests(5.0), "worker finishes")
    check(A.on_boundary("eray_ayrildi", llm=llm) is False and len(calls) == 1,
          f"sinir_tek_cagri: no new evidence -> still one call: {len(calls)}")


def away_boundary_no_call():
    """2026-11-30: a Haiku `tanima` call went out at 10:57 while Eray was away. With `presence.away_model_calls` off a
    boundary reached while he is away starts no worker; the evidence stays in the book for the next boundary."""
    from core import presence

    ev_fresh("b_uzakta")
    seed_negative()
    calls, llm = _counting()
    with patch.object(presence, "away_calls_blocked", lambda varlik=None: True):
        check(A.on_boundary("eray_ayrildi", llm=llm) is False, "away + switch off: no worker")
    check(A.wait_idle_for_tests(2.0) and not calls, f"away: no model call ({len(calls)})")
    with patch.object(presence, "away_calls_blocked", lambda varlik=None: False):
        check(A.on_boundary("sohbet_bitti", llm=llm) is True, "evidence kept: the next boundary evaluates it")
    A.wait_idle_for_tests(5.0)
    check(len(calls) == 1, f"one call once he is back: {len(calls)}")


def single_flight_worker():
    ev_fresh("b_ucus")
    seed_negative()
    gate, started, calls = threading.Event(), threading.Event(), []

    def llm(m):
        calls.append(m)
        started.set()
        gate.wait(5.0)
        return json.dumps(cikti())
    check(A.on_boundary("sohbet_bitti", llm=llm) is True and started.wait(5.0), "first boundary starts")
    seed_negative(t=30.0)
    check(A.on_boundary("etkinlik_bitti", llm=llm) is False, "tek_ucus: a boundary during a flight starts no second call")
    gate.set()
    A.wait_idle_for_tests(5.0)
    check(len(calls) == 1, f"one call: {len(calls)}")


def arbiter_boundaries():
    """The boundaries the book is evaluated on (the deleted arbiter used to relay them): Eray left / an own activity
    ended (bus) and the chat ending (initiative tick); kind only, no payload; a failing evaluation is swallowed."""
    from core import bus
    from core.mind import initiative as I

    seen: list = []
    with patch.object(A, "on_boundary", lambda *a, **k: seen.append((a, k)) or False):
        bus.publish(bus.PRESENCE_CHANGED, old="present", new="away")
        bus.publish(bus.PRESENCE_CHANGED, old="away", new="present")
        bus.publish(bus.ACTIVITY_CHANGED, change="ended")
        bus.publish(bus.ACTIVITY_CHANGED, change="started")
        I._tanima_siniri("sohbet_bitti")
    check(seen == [(("eray_ayrildi",), {}), (("etkinlik_bitti",), {}), (("sohbet_bitti",), {})],
          f"boundaries reach the book, kind only (no payload): {seen}")
    with patch.object(A, "on_boundary", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))):
        I._tanima_siniri("sohbet_bitti")   # must not raise
    check(True, "a failing on_boundary is swallowed")


def fuse_off():
    ev_fresh("b_kapali")
    calls, llm = _counting()
    with patch.dict(os.environ, {"JARVIS_TANIMA_DEGERLENDIRME": "0"}):
        seed_negative()
        check(A.has_new_evidence(), "the book still records")
        check(A.on_boundary("etkinlik_bitti", llm=llm) is False, "kapali_anahtar")
    A.wait_idle_for_tests(2.0)
    check(not calls, "0 calls")


def neutral_chat_no_call():
    fresh("b_notr")
    calls, llm = _counting()
    with sit():
        for i in range(20):
            A.note_lucy_line("cevabım", "chat", now=float(i))
            A.note_eray_turn(lucy_anlam(), f"sıradan söz {i}", [], heard_at=100.0 + i)
    check(not A.has_new_evidence(), "neutral turns are no evidence")
    check(A.on_boundary("sohbet_bitti", llm=llm) is False, "notr_sohbet_cagri_yok")
    A.wait_idle_for_tests(2.0)
    check(not calls, "0 calls")


def sink_and_prune():
    ev_fresh("b_sink")
    seed_negative()
    ids = [r["id"] for r in A.evidence()]
    h = {"ozet": "Oyunda laf atınca bozuldu", "ayrintilar": ["kısa kesti"], "duygu": "hayal kırıklığı", "onem": "guclu",
         "kanit": [ids[0], ids[1]]}
    added: list = []
    pruned: list = []
    from memory import hatiralar

    with patch.object(hatiralar, "add", lambda *a, **k: added.append((a, k)) or "m1"), \
            patch.object(hatiralar, "prune", lambda *a, **k: pruned.append(1) or 0):
        A.on_boundary("etkinlik_bitti", llm=model(cikti(hat=[h])))
        A.wait_idle_for_tests(5.0)
    check(len(added) == 1 and added[0][0][0] == h["ozet"] and added[0][0][3] == hatiralar.onem("guclu"),
          f"memory item reaches hatiralar.add: {added}")
    check(len(pruned) == 1 and A.evidence() == [], "prune after the evaluation; the book is cleared")


def forget_in_flight():
    from memory import retention

    ev_fresh("b_unut")
    seed_negative()
    ids = [r["id"] for r in A.evidence()]
    gate, started, added = threading.Event(), threading.Event(), []

    def llm(_m):
        started.set()
        gate.wait(5.0)
        return json.dumps(cikti([yeni_op([ids[1]])], [{"ozet": "bir an", "ayrintilar": [], "duygu": "", "onem": "orta",
                                                        "kanit": [ids[1]]}]), ensure_ascii=False)
    from memory import hatiralar

    order: list = []
    with patch.object(hatiralar, "add", lambda *a, **k: added.append(a) or "m"):
        check(A.on_boundary("sohbet_bitti", llm=llm) is True and started.wait(5.0), "evaluation in flight")
        real_clear, real_forget = A.clear_all, R.forget_evidence
        with patch.object(A, "clear_all", lambda: (order.append("book"), real_clear())[1]), \
                patch.object(R, "forget_evidence", lambda: (order.append("evidence"), real_forget())[1]):
            retention.forget_everything(db_path=TMP / "unut.db", clear_gist=False)
        gate.set()
        A.wait_idle_for_tests(5.0)
    check(order == ["book", "evidence"], f"forget order: book -> evidence -> tables: {order}")
    check(not added and R.impressions() == [] and A.evidence() == [],
          f"unut_ucusta: nothing applied after the wipe, book and evidence empty: {added}")


def boundary_closes_open_lines():
    """REV: the boundary closes Lucy's open lines (present -> cevapsiz/tepkili, away -> neutral); an Eray turn after
    the boundary does not mark lines from before it as answered."""
    fresh("b_kapat")
    calls, llm = _counting()
    with sit():
        here = A.note_lucy_line("bu oyun güzelmiş", "watch", now=1.0)
    with sit(eray_vardi=False):
        away = A.note_lucy_line("orada mısın", "watch", now=2.0)
    check(A.on_boundary("eray_etkinligi", llm=llm) is False, "no Eray reaction -> no call, but the lines are closed")
    A.wait_idle_for_tests(2.0)
    by = {r["id"]: r for r in A.evidence()}
    check(by[here]["kapandi"] and by[here]["cevapsiz"] and by[here]["tepkili"], f"present -> silence-close: {by[here]}")
    check(by[away]["kapandi"] and not by[away]["tepkili"], f"away -> neutral close: {by[away]}")
    with sit(etkinlik="sohbet"):
        A.note_eray_turn(lucy_anlam(tutum=(Tutum("kucumseme", 0.7),)), "neyse", [], heard_at=time.time() + 1.0)
    by = {r["id"]: r for r in A.evidence()}
    check(not by[here].get("sonra_eray_konustu") and not by[away].get("sonra_eray_konustu"),
          f"a later Eray turn does not answer lines from before the boundary: {by}")
    check(not calls, f"no call: {len(calls)}")
    fresh("b_kapat2")
    with sit():
        A.note_lucy_line("şuna bak", "watch", now=1.0)
    check(A.on_boundary("sohbet_bitti", llm=llm) is True, "a silence-close while present is evidence for the boundary")
    A.wait_idle_for_tests(5.0)
    check(len(calls) == 1, f"one call: {len(calls)}")


def main() -> int:
    tests = (lucy_line_and_decision, eray_turn, request_record, proposal_answer, reacted_after_line, silenced,
             silence_close, neutral_chat_no_evidence, dedupe, privacy, persistence, size_bound, clear_and_fence,
             hook_after_event, hook_error_swallowed, tone_in_appraise_meta, backup_skips_book, source_audit,
             prompt_prefix_fixed, rule_kanit_and_lucy_only, rule_a_polarity, rule_b_context, rule_c_silence,
             rule_d_catalog_and_half, rule_e_duplicates_and_bound, privacy_paraphrase, memory_items,
             evaluate_new_impression, evaluate_grades, evaluate_no_double, evaluate_empty_broken_error,
             evaluate_summary_private, evaluate_broken_section, evaluate_d15_isolated, model_role,
             reset_in_flight, restart_no_double_apply, single_flight,
             no_call_without_boundary, boundary_without_evidence, alt_tab_storm, one_call_per_boundary,
             away_boundary_no_call, single_flight_worker, arbiter_boundaries, fuse_off, neutral_chat_no_call, sink_and_prune,
             forget_in_flight, forget_book_failure, boundary_closes_open_lines)
    for fn in tests:
        fn()
    A.reset_for_tests(str(TMP / "end.json"))
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"ACQUAINTANCE TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
