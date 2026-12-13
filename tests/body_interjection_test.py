"""W2D (2026-12-12): a body request said while she talks or works is never lost (review W2C M1) + the stale sit (S2).

`decide_interruption` used to send a lone `beden` / `git` quick item to the quick lane; `run_quick` skips the folded items (her own
tags do them), returned [] and `all([])` is True: both loops (voice ~1207, typed ~292) counted it as done: no act, no reply. Now a body
request is given to her mind ("ekle" to a running job, "yeni_istek" when nothing runs), an empty quick result is never "done", and
the rollback (`beden.anlama_oynatir`) keeps the old routing. Also: the posture tag she wrote after a walk belongs to THAT walk.
Reuses the real `run_voice_mode` / `run_text_mode` harness of `tests/loop_interjection_test.py`.
Run: python tests/body_interjection_test.py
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="body_interj_logs_"))

from tests import loop_interjection_test as L  # noqa: E402  (the harness + its env)

H = L.H
ASK = L.ASK
EL = "Kuzu, el salla."
GIT = "Biraz kenara çekil."
PASS = 0
ROLLBACK = {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wave():
    return H.A(anlam="el sallamasını istiyor", cevap_gerekir=True, hizli_eylem=[{"ad": "beden", "nesne": "wave"}])


def _walk():
    return H.A(anlam="kenara çekilmesini istiyor", cevap_gerekir=True, hizli_eylem=[{"ad": "git", "nesne": "kenara_cekil"}])


def _volume_and_wave():
    return H.A(anlam="sesi açıp el sallamasını istiyor", cevap_gerekir=True,
               hizli_eylem=[{"ad": "ses_ac", "nesne": ""}, {"ad": "beden", "nesne": "wave"}])


def decisions():
    """The decision itself: a body request is never "hizli"; the reflex items alone still are; the rollback keeps the old routing."""
    from core.understanding.turn import decide_interruption, quick_done

    for make in (_wave, _walk, _volume_and_wave):
        a = make()
        check(decide_interruption(a, False, "") == "yeni_istek", f"{make.__name__}: nothing running -> her mind gets a turn")
        check(decide_interruption(a, False, "job1") == "ekle", f"{make.__name__}: a job runs -> the words are added to it")
        check(decide_interruption(a, True, "job1") == "ekle", f"{make.__name__}: a paused job too")
    check(decide_interruption(H.A(anlam="sesi aç", hizli_eylem=[{"ad": "ses_ac", "nesne": ""}]), False, "") == "hizli",
          "a reflex quick item alone stays on the quick lane")
    with patch.dict(os.environ, ROLLBACK):
        check(decide_interruption(_wave(), False, "") == "hizli", "rollback: the old routing (the quick lane does it)")
    check(not quick_done([]) and not quick_done([{"ok": False}]) and quick_done([{"ok": True}]) and not quick_done([{"ok": True}, {"ok": False}]),
          "an empty quick result is never 'done'")


def _voice_job_gets_the_words(anlam, said):
    from core.turn import addenda as AD

    H._fresh()
    seen, started = {}, threading.Event()
    with patch.object(L, "SORU", said):
        out, heard, calls = L._voice(lambda said_, status: "", [L._job(seen, started)], H.__dict__["_interrupts"]((started, said)), soru=anlam)
    return seen, out, heard, calls, AD


def voice_path_task():
    """Voice loop (~1207), a tool job running: the body request reaches the job's addenda box (her mind reads it), it is not
    swallowed as 'done' (before: nothing happened and nobody replied)."""
    for anlam, said in ((_wave(), EL), (_walk(), GIT)):
        seen, out, heard, calls, AD = _voice_job_gets_the_words(anlam, said)
        ek = seen.get("ek") or []
        check([e["text"] for e in ek] == [said], f"{said}: the running job got his words: {ek} | {out[-300:]}")
        check(calls == [ASK] and heard.count(said) == 1, f"{said}: no second turn (the job carries it), understood once: {calls} {heard}")


def voice_path_chat():
    """Voice loop, nothing running (she is only speaking): the body request becomes the next turn (it cuts her line, understood
    once, carried), so her reply can carry the tag."""
    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}

    def chat(text, kw):
        kw["on_lane"]("chat")
        started.set()
        time.sleep(1.5)
        seen["cancel"] = kw["cancel_event"].is_set()
        return "Tamam."

    with patch.object(L, "SORU", EL):
        out, heard, calls = L._voice(lambda said, status: "", [chat, H._record(nxt)], H.__dict__["_interrupts"]((started, EL)), soru=_wave())
    check(calls == [ASK, EL] and nxt.get("next") == EL, f"a body request interjected into her speech gets a turn of its own: {calls}")
    check(heard.count(EL) == 1, f"understood once (the box is carried): {heard}")


def task_path_typed():
    """Typed loop (~292), a job running: the same."""
    for anlam, said in ((_wave(), EL), (_walk(), GIT)):
        with patch.object(L, "SORU", said), patch.object(L, "_asking", lambda a=anlam: a):
            out, seen, asked, heard = L._typed("", reads=True)
        ek = seen.get("ek") or []
        check([e["text"] for e in ek] == [said], f"typed {said}: the running job got his words: {ek}")
        check(asked == [ASK], f"typed {said}: the job carries it, no extra turn: {asked}")
        check(heard.count(said) == 1, f"typed {said}: understood once: {heard}")
    # a job that never reads its box: the words are still not lost, they become the next turn (the unanswered-note rule)
    with patch.object(L, "SORU", EL), patch.object(L, "_asking", lambda: _wave()):
        out, seen, asked, heard = L._typed("", reads=False)
    check(asked == [ASK, EL], f"typed: an unread body request becomes the next turn: {asked}")


def stale_sit():
    """S2: the posture tag she wrote after her walk tag is done when THAT walk ends, never at the end of another walk, and it is
    dropped at a new exchange, on a barge-in and when another walk replaces it."""
    from core import posture, state_manager
    from core.mind import action_ledger, gesture, initiative as I

    def fresh():
        I.reset_for_tests()
        gesture.reset_for_tests()
        action_ledger.reset()
        posture.reset_machine()
        state_manager.reset_for_tests() if hasattr(state_manager, "reset_for_tests") else None

    def start(hedef="bos_yer", sonra="sit", bagla=True):
        """Her walk starts (the shell reports `yola_cikti`); the sit tag rides on it. -> the walk id."""
        if sonra:
            I._S.yuruyus_sonrasi, I._S.yuruyus_sonrasi_id = sonra, ""   # what `bind_own_words` stores before the walk exists
        ids = []

        def roam(yer):
            ids.append(yer["istek"])
            return True

        with patch.object(I, "perform", lambda kind, yer=None, *a, **k: roam(yer) if kind == "roam" else True), \
                patch.object(I, "YURUYUS_BEKLE_SN", 0.05):
            I._yuru_kabuk(hedef, "kendi_sozu", False, bagla)
        return ids[0]

    # 1. ends of the right walk apply it, of another walk never
    fresh()
    a = start()
    check(I._S.yuruyus_sonrasi == "sit" and I._S.yuruyus_sonrasi_id == a, "the sit is bound to its walk's id")
    applied = []
    with patch.object(gesture, "act_own_posture", lambda t: applied.append(t) or (True, "")):
        I.note_walk("baska-bir-yuruyus", "vardi")
        time.sleep(0.2)
        check(applied == [] and I._S.yuruyus_sonrasi == "sit", f"another walk's end leaves it alone: {applied}")
        I.note_walk(a, "vardi")
        for _ in range(40):
            if applied:
                break
            time.sleep(0.05)
    check(applied == ["sit"] and I._S.yuruyus_sonrasi == "" and I._S.yuruyus_sonrasi_id == "", f"its own walk's end applies it once: {applied}")
    # 2. a new exchange drops it (and nothing is done at the end of that walk)
    fresh()
    a = start()
    gesture.begin_exchange()
    check(I._S.yuruyus_sonrasi == "" and I._S.yuruyus_sonrasi_id == "", "a new exchange drops the stale sit")
    applied.clear()
    with patch.object(gesture, "act_own_posture", lambda t: applied.append(t) or (True, "")):
        I.note_walk(a, "vardi")
        time.sleep(0.3)
    check(applied == [], f"nothing is applied at the end of the walk it belonged to: {applied}")
    # 3. a barge-in drops it
    fresh()
    start()
    check(I.drop_walk_sit() == "sit" and I._S.yuruyus_sonrasi == "", "the barge-in hook drops it (and says what)")
    check(I.drop_walk_sit() == "", "nothing to drop twice")
    # 4. another walk replaces it: dropped, and the ledger says she did not sit
    fresh()
    a = start()
    b = start(sonra="", bagla=False)
    check(a != b and I._S.yuruyus_sonrasi == "" and I._S.yuruyus_sonrasi_id == "", "a walk without her sit replaces the stale one")
    check(any("başka bir yürüyüş" in f["reason"] for f in action_ledger.recent_failures(60) if f["id"] == "sit"),
          "the ledger says the sit was not done and why")
    applied.clear()
    with patch.object(gesture, "act_own_posture", lambda t: applied.append(t) or (True, "")):
        I.note_walk(a, "vardi")
        I.note_walk(b, "vardi")
        time.sleep(0.3)
    check(applied == [], f"neither end applies a replaced sit: {applied}")
    # 5. a new walk WITH its own sit takes over the id
    fresh()
    a = start()
    b = start(sonra="lie_down")
    check(I._S.yuruyus_sonrasi == "lie_down" and I._S.yuruyus_sonrasi_id == b and b != a, "the newer sit is bound to the newer walk")
    fresh()


def bare_repeat():
    """W2-fix3: a bare "tekrarla" said over her work is the loop's reflex (`run_quick` skips it on purpose): it is neither added
    to the running job as a goal (it was, once `quick_done([])` stopped counting nothing as done) nor silently dropped: her
    last line comes again (nothing of hers was cut off here) and the job goes on."""
    from core.understanding.turn import decide_interruption, repeat_only

    said = "Ne dedin?"
    a = H.A(anlam="son söylediğini tekrar etmesini istiyor", cevap_gerekir=True, hizli_eylem=[{"ad": "tekrarla", "nesne": ""}])
    check(repeat_only(a) and decide_interruption(a, False, "job1") == "hizli", "a bare repeat is a quick (reflex) interjection")
    check(not repeat_only(_wave()) and not repeat_only(None), "only repeat items count")
    real = L.SimpleNamespace

    def ns(**kw):
        kw["last_reply"] = lambda: "Önceki cevabım."
        return real(**kw)

    H._fresh()
    seen, started, finish = {}, threading.Event(), threading.Event()
    threading.Timer(1.5, finish.set).start()
    with patch.object(H, "SimpleNamespace", ns):
        out, heard, calls = H._voice_run([ASK], {ASK: H._research(), said: a}, [L._job(seen, started, finish)],
                                         H._interrupts((started, said)))
    check(not seen.get("ek") and calls == [ASK], f"voice: the words are not a goal for the job: {seen.get('ek')} {calls}")
    check("LUCY (TEKRAR) > Önceki cevabım." in out, f"voice: her last line came again: {out[-300:]}")
    with patch.object(L, "SORU", said), patch.object(L, "_asking", lambda: a), patch.object(L, "LAST_REPLY", "Önceki cevabım."):
        out, seen, asked, heard = L._typed("", reads=True)
    check(not seen.get("ek") and asked == [ASK], f"typed: not a goal for the job either: {seen.get('ek')} {asked}")
    check("LUCY (TEKRAR) > Önceki cevabım." in out, f"typed: her last line came again: {out[-300:]}")


def clip_then_walk():
    """W2-fix3: a clip tag followed by a walk tag in one reply: the walk starts when the clip has ended (the body's own
    `action_done`; the full-body clip is cut by a walk start otherwise: `ok=False`, "hareket yarıda kesildi")."""
    from core.mind import action_ledger, gesture, initiative as I

    action_ledger.reset()
    gesture.reset_for_tests()
    I.reset_for_tests()
    gesture.begin_exchange()
    t0 = time.time()
    action_ledger.pending("nod", {})
    gesture.note_clip_act("nod", True)
    check([c for c, _t in gesture.clips_sent_this_exchange()] == ["nod"], "the clip she wrote is known for this exchange")
    threading.Timer(0.6, lambda: action_ledger.confirm("nod")).start()
    t = time.monotonic()
    I._settle_own_clip()
    waited = time.monotonic() - t
    check(0.4 < waited < 3.0 and action_ledger.outcome("nod", t0)[0] == "done", f"it waits for the clip's own end ({waited:.2f}s)")
    # a clip the body refused (or already ended) never holds the walk
    action_ledger.reset()
    gesture.reset_for_tests()
    gesture.begin_exchange()
    gesture.note_clip_act("nod", False, "nod oynamadı: yorgunsun")
    t = time.monotonic()
    I._settle_own_clip()
    check(time.monotonic() - t < 0.3, "a refused clip is not waited for")
    gesture.begin_exchange()
    check(gesture.clips_sent_this_exchange() == [], "a new exchange forgets the clips of the old one")
    # 4. the reason of a refused clip names the move once
    gesture.reset_for_tests()
    gesture.begin_exchange()
    gesture.note_clip_act("wave", False, "wave oynamadı: tutuluyorsun")
    did = gesture._state["acts"][-1]["did"]
    check(did == "wave oynamadı (tutuluyorsun)", f"the refusal reads once: {did}")
    gesture.note_clip_act("wave", False, "tutuluyorsun")
    check(gesture._state["acts"][-1]["did"] == "wave oynamadı (tutuluyorsun)", "a bare reason is wrapped as before")
    gesture.reset_for_tests()
    action_ledger.reset()


def main():
    bare_repeat()
    clip_then_walk()
    decisions()
    voice_path_task()
    voice_path_chat()
    task_path_typed()
    stale_sit()
    print(f"BODY INTERJECTION TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
