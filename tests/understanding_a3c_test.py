"""A3c — kalan kelime yolları Anlama'ya (ADR-043; docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md §6E).

1) "ne dedin" → hızlı iş `tekrarla` (beyindeki `_REPEAT_RE` kalktı).
2) Duyma teyidi → anlamayla netleştirme (komut kalıbı, evet/hayır listeleri ve hazır "Şunu mu dedin" kalktı).
3) Vazgeçme ve netleştirme cevabı → `vazgec` değişikliği + Bekleyen Sorular (`commitments._CANCEL_RE` kalktı).
4) Duygu tetikleri → `Anlam.tutum` (mood kelime sözlükleri canlı yolda kullanılmaz; sayısal motor aynı).
5) "Her şeyi unut" → `forget_all_memory` aracı + konuşmalı onay (kelimeyle tetik/onay ve hazır cümleler kalktı).
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="a3c_"))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"geçersiz test anlamı: {over}"
    return a


def box(anlam):
    b = {"ev": threading.Event(), "anlam": anlam}
    b["ev"].set()
    return b


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def schema_v4():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 4, "şema sürümü ≥ 4 (A3c alanları)")
    check("tekrarla" in S.HIZLI_EYLEMLER and "vazgec" in S.DURUM_TURLERI and "unutma" in S.YETENEKLER, "yeni adlar")
    a = A(tutum=[{"tur": "ozur", "siddet": 0.8}, {"tur": "sevgi", "siddet": 0.5}])
    check([(t.tur, t.siddet) for t in a.tutum] == [("ozur", 0.8), ("sevgi", 0.5)], f"tutum okunur: {a.tutum}")
    bad = json.dumps({"kime": "lucy", "anlam": "x", "guven": 0.9, "tutum": [{"tur": "nefret_kusmak"}]})
    check(S.parse(bad) is None, "bilinmeyen tutum türü uydurulmaz")
    check(A().tutum == (), "tutum yoksa boş")


def repeat():
    from core.understanding.turn import decide_turn, run_quick

    a = A(hizli_eylem=[{"ad": "tekrarla"}])
    from soul import mood   # C3 Task 4: hızlı işin kararı duyguya bağlı (ret teklifi) → gerçek mood.json'dan yalıt

    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH)
    mood.flush()
    mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = TMP / "mood.json", None, None
    try:
        mood.reset()
        check(decide_turn(a) == "hizli", "'ne dedin' hızlı iş")
        mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old
    check(run_quick(a) == [], "tekrarı ses döngüsü yapar (run_quick dokunmaz)")
    brain = src("core/brain.py")
    check("_REPEAT_RE" not in brain and "def last_reply(self)" in brain, "beyinde 'ne dedin' kalıbı yok; son cevap metodu")
    from core import brain as B

    j = object.__new__(B.Jarvis)
    j._session_min_id = 0
    hist = [{"role": "user", "content": "selam"}, {"role": "assistant", "content": "Selam Eray, buradayım."},
            {"role": "user", "content": "ne dedin"}]
    with patch.object(B, "get_history", return_value=hist):
        check(j.last_reply() == "Selam Eray, buradayım.", "son cevap aynen")
    loop = src("mind/dialog_loop.py")
    check('"tekrarla"' in loop and "jarvis.last_reply()" in loop, "ses döngüsü son cevabı aynen söyler")
    from core.understanding.capabilities import plan_for
    check(plan_for(a).lane == "chat", "telefon/yazılı yolda beyin kendisi tekrarlar (araç yok)")


def clarify():
    from core.understanding.turn import decide_turn
    from core.understanding.capabilities import plan_for

    unsure = A(guven=0.5, netlestir="Hangi dosyayı silmemi istiyorsun?",
               hedefler=[{"eylem": "sil", "nesne": "dosya", "yetenek": "silme"}])
    check(decide_turn(unsure) == "netlestir", "emin olunmayan iş isteği → Lucy sorar")
    check(plan_for(unsure).lane == "chat" and not plan_for(unsure).tools, "netleştirme turunda araç yok (iş yapılmaz)")
    sure = A(guven=0.9, netlestir="", hedefler=[{"eylem": "sil", "nesne": "x.txt", "yetenek": "silme"}])
    check(decide_turn(sure) == "cevap", "emin → iş")
    chat = A(guven=0.5, netlestir="Ne demek istedin?")
    check(decide_turn(chat) == "cevap", "iş istemeyen belirsiz söz → sohbet (Lucy beyniyle sorar)")

    from mind import intent_patterns as IP
    check(IP.stt_low_confidence({"avg_logprob": -2.0, "no_speech": 0.1})
          and not IP.stt_low_confidence({"avg_logprob": -0.1, "no_speech": 0.0})
          and not IP.stt_low_confidence(None), "duyma güveni yalnız sinyal (komut kalıbı yok)")
    check("is_command" not in src("mind/intent_patterns.py") and "_YES_WORDS" not in src("mind/intent_patterns.py"),
          "komut kalıbı ve evet/hayır listeleri kalktı")
    loop = "".join(src(f"mind/{m}.py") for m in ("dialog_loop", "turn_control", "bg_events", "console_io"))  # Task 0
    check("_confirm_heard" not in loop and "Şunu mu dedin" not in loop and "stt_needs_confirm" not in loop,
          "hazır teyit cümlesi ve kelime teyidi kalktı")
    check('"netlestir"' in loop and "commitments.ask(" in loop, "ses döngüsü netleştirmeyi sorar ve açık soru açar")

    from core import understanding as U
    calls = []

    class _R:
        def __init__(self):
            self.choices = [type("C", (), {"message": type("M", (), {"content": json.dumps(
                {"kime": "lucy", "anlam": "x", "guven": 0.5})})()})()]

    def create(purpose, **kw):
        calls.append(kw)
        return _R()

    with patch("core.llm_gateway.create", side_effect=create):
        U.understand("dosyayı sil", source="voice", pending=[], hints={"duyma": "düşük güven"})
    check("düşük güven" in json.dumps(calls[0]["messages"], ensure_ascii=False), "duyma güveni anlamaya bağlam olarak gider")


def cancel_and_followup():
    from core.mind import commitments as C
    from core.mind import pending as P
    from core.understanding.turn import decide_interruption

    check("_CANCEL_RE" not in src("core/mind/commitments.py") and "def note_user" not in src("core/mind/commitments.py"),
          "vazgeçme kalıbı kalktı")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec"}]), False) == "durdur", "görev sürerken vazgeç = durdur")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec"}],
                                hedefler=[{"eylem": "aç", "nesne": "YouTube", "yetenek": "video"}]), False)
          == "yeni_istek", "vazgeç + yeni hedef = yeni istek")

    import time as _t
    now = _t.time()
    C.reset_for_tests(str(TMP / "c1.json"))
    P.reset_for_tests()
    C.on_turn_done("Opera'yı kapat", "Opera kapanmadı.", ["unverified"], lane="tool", now=now)
    from soul import self_control
    check(self_control.apply_change(A(durum_degisikligi=[{"tur": "vazgec"}]).durum_degisikligi[0], "boşver kalsın")
          and C.pending(now + 1) is None, "vazgeç değişikliği açık işi kapatır")

    C.reset_for_tests(str(TMP / "c2.json"))
    P.reset_for_tests()
    goal = "Lucy, masaüstündeki T-dosis'i siler misin?"
    C.on_turn_done(goal, "Masaüstünde T-dosis yok; vücut geliştirme.txt mi demek istedin?", ["empty"], lane="tool",
                   now=now)
    qs = [q for q in P.get_open() if q.kind == "netlestirme"]
    check(len(qs) == 1 and "T-dosis" in qs[0].about, f"netleştirme sorusu Bekleyen Sorular'da: {[q.brief() for q in qs]}")
    qid = qs[0].id
    answer = A(bekleyen_sorular=[{"soru_id": qid, "ilgili": True, "eray_ne_diyor": "evet, vücut geliştirme.txt, masaüstünde",
                                  "izin_alintisi": "", "istenen_degisiklik": "", "sorusu": ""}])
    from core.turn import plan_turn

    def boom(*a, **k):
        raise AssertionError("kelime yönlendiricisi çağrılmamalı")

    p = plan_turn("evet o, masaüstünde", [], anlam_box=box(answer), route_fn=boom, classify_fn=boom,
                  memory_fn=lambda m: "")
    check(p.lane == "tool" and any("açık işin devamı" in n for n in p.notes), f"netleştirme cevabı işin devamı: {p}")
    check("T-dosis" in p.route_info["query"] and "vücut geliştirme" in p.route_info["query"], "hedef + Eray'ın bilgisi")
    # T6b SF3: the pipeline only PEEKS; the brain closes the question once the lane listener accepted the turn
    check(P.get(qid).status == "acik", "plan_turn yalnız bakar: soru lane kabul edilene dek açık")
    from core.turn import lane as _lane
    _lane.consume_followup(p.capability, answer)
    check(P.get(qid).status != "acik" and not [q for q in P.get_open() if q.kind == "netlestirme"], "soru kapandı")
    # Tur 7: devam turu asıl işin kimliğini taşır (tur başında `begin`); sonuç tur kimliğiyle o işe yazılır.
    C.begin("evet o, masaüstünde", task_id="tur-a3c", job_id=p.capability.job_id, now=now + 20)
    done = C.on_turn_done("x", "Sildim, geri dönüşüm kutusunda.", ["ok"], task_id="tur-a3c", now=now + 30)
    check(done["status"] == "yapıldı" and done["goal"] == goal[:160] and len(C._ITEMS) == 1,
          "devam turunda AYNI iş güncellenir (yeni iş açılmaz)")

    C.reset_for_tests(str(TMP / "c3.json"))
    P.reset_for_tests()
    C.on_turn_done(goal, "Hangisi, vücutgeliştirme.txt mi?", ["empty"], lane="tool", now=now)
    qid = [q for q in P.get_open() if q.kind == "netlestirme"][0].id
    other = A(bekleyen_sorular=[{"soru_id": qid, "ilgili": False, "eray_ne_diyor": "", "izin_alintisi": "",
                                 "istenen_degisiklik": "", "sorusu": ""}])
    p = plan_turn("bugün hava güzel", [], anlam_box=box(other), route_fn=boom, classify_fn=boom, memory_fn=lambda m: "")
    check(p.lane == "chat" and not any("devamı" in n for n in p.notes), "ilgisiz söz işin devamı sayılmaz")
    gave_up = A(durum_degisikligi=[{"tur": "vazgec"}], bekleyen_sorular=[
        {"soru_id": qid, "ilgili": True, "eray_ne_diyor": "vazgeçiyor", "izin_alintisi": "", "istenen_degisiklik": "", "sorusu": ""}])
    p = plan_turn("boşver gerek yok", [], anlam_box=box(gave_up), route_fn=boom, classify_fn=boom,
                  memory_fn=lambda m: "")
    check(p.lane == "chat", "vazgeçme işin devamı sayılmaz")
    P.reset_for_tests()


def feelings():
    from soul import mood
    from soul.affect import AffectEvent, appraise, grievances

    old = mood.MOOD_PATH
    try:
        mood.flush()
        mood.MOOD_PATH = TMP / "mood1.json"
        mood.reset()
        appraise(AffectEvent(kind="utterance", text="sus artık ya", meta={"tutum": ()}))
        check(not grievances.open_list(mood._load()), "'sus artık' anlamda hakaret değilse küsme yok")
        appraise(AffectEvent(kind="utterance", text="sen ne biçim bir şeysin ya",
                             meta={"tutum": A(tutum=[{"tur": "hakaret", "siddet": 0.8}]).tutum}))
        g = grievances.open_list(mood._load())
        # C3 Task 1: küslük tur değil, kırgınlıktan doğan `kus` (etiket "sulk").
        sulked = mood.label() == "sulk"
        check(g and g[0][0]["kind"] == "insult" and sulked, "kalıpta olmayan hakaret de anlaşılır → kırgınlık")
        before = mood.emotion_axes()
        appraise(AffectEvent(kind="utterance", text="tamam haklısın, kusura bakma, öyle demek istemedim",
                             meta={"tutum": A(tutum=[{"tur": "ozur", "siddet": 0.8}]).tutum}))
        after = mood.emotion_axes()
        check(after["anger"] < before["anger"], "samimi özür (siddet) öfkeyi yumuşatır")

        mood.MOOD_PATH = TMP / "mood2.json"
        mood.reset()
        appraise(AffectEvent(kind="utterance", text="aptal bir film izledim bugün", meta={"tutum": ()}))
        check(not grievances.open_list(mood._load()), "kelimede 'aptal' geçmesi hakaret değil (anlam söylemedi)")
        appraise(AffectEvent(kind="utterance", text="biraz dinleneceğim",
                             meta={"tutum": A(tutum=[{"tur": "ayrilma", "siddet": 0.6},
                                                     {"tur": "yorgunluk", "siddet": 0.7}]).tutum}))
        d = mood._load()
        check(d.get("leave_notice_at") and any(t.get("label") == "yorgun" or t.get("t") for t in (d.get("tone") or [])),
              "ayrılma ve yorgunluk anlamdan")
        from soul import repair_loop
        check(repair_loop.is_repair_signal(A(tutum=[{"tur": "ozur", "siddet": 0.5}]).tutum)
              and not repair_loop.is_repair_signal(()), "gönül alma girişimi anlamdan")
    finally:
        mood.flush()
        mood.MOOD_PATH = old
        mood._STATE = None

    from core.brain import _turn_mood
    with patch.object(mood, "tick_turn") as tick, patch.object(mood, "emotion_axes", return_value={}), \
            patch.object(mood, "on_user_message") as fallback, patch("soul.repair_loop.after_user_message") as repair, \
            patch("soul.jealousy_guard.mark_activity"), patch("core.emotion_sync.push"):
        _turn_mood("merhaba", has_understanding=True)
        check(tick.call_count == 1 and not fallback.called and not repair.called,
              "anlam varken duygu ve gönül alma ikinci kez işlenmez")
        _turn_mood("merhaba", has_understanding=False)
        check(tick.call_count == 2 and fallback.call_count == 1 and repair.call_count == 1,
              "anlam kutusu yoksa duygu yedeği bir kez çalışır")
    loop = src("mind/turn_control.py")   # Task 0: duygu kapısı (_apply_feelings) anlama kapısı modülünde
    check('meta={"tutum": tutum' in loop and "_own_stance(anlam, text)" in loop, "duygu anlam gelince tek kapıdan (affect.appraise) işlenir")


def forget():
    from core.understanding.capabilities import CATALOG, plan_for
    from core.brain_policy import AUTONOMOUS_TOOLS

    check("forget_all_memory" in (CATALOG["unutma"].araclar or ()) and "forget_all_memory" not in AUTONOMOUS_TOOLS,
          "unutma aracı katalogda, onaysız değil")
    p = plan_for(A(hedefler=[{"eylem": "unut", "nesne": "her şey", "yetenek": "unutma"}]))
    check(p.lane == "tool" and "forget_all_memory" in p.tools, "'her şeyi unut' → araç şeridi")
    from mind import approval
    q = approval.describe("forget_all_memory", {})
    check("KALICI" in q and "geri alınamaz" in q, f"onay sorusu insan diliyle, geri alınamazlığı söyler: {q}")
    from core.brain_exec import ToolExecutorMixin  # noqa: F401
    from memory import retention
    check(not hasattr(retention, "handle_command") and "_RE_FORGET" not in src("memory/retention.py"),
          "kelimeyle tetik/onay ve hazır cümleler kalktı")
    check(not hasattr(__import__("soul.self_control", fromlist=["x"]), "apply"), "self_control.apply kalktı")
    check(all("_handle_forget" not in src(f"mind/{m}.py") for m in ("dialog_loop", "turn_control", "bg_events",
                                                                     "console_io")), "döngüde unutma kelime kapısı yok")
    db = TMP / "m.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, content TEXT)")
        c.execute("INSERT INTO messages (role, content) VALUES ('user', 'x'), ('assistant', 'y')")
    from core import brain_exec
    with patch("core.memory_gist.clear"), patch.object(retention, "_DB_DEFAULT", db):
        out = brain_exec.forget_all_memory_tool()
    with sqlite3.connect(db) as c:
        n = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    check(n == 0 and "2" in out and "silindi" in out.lower(), f"araç gerçekten siler ve doğrulanmış sayıyı döner: {out}")


def main():
    schema_v4()
    repeat()
    clarify()
    cancel_and_followup()
    feelings()
    forget()
    print(f"ANLAMA A3C TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
