"""Hata avı düzeltmeleri (2026-11-20, liste Y): anlama katmanı + konuşma yolu + onay.

Ağ yok: model çıktısı elle yazılmış JSON, anlama/dinleme sahte. Her blok bir bulgunun regresyon testidir:
B2 "ilgisiz" cevabı açık işi ele geçirmez · B3 araya giren söz yeni tura dönünce değişiklikler iki kez uygulanmaz ·
B4 onay cevabındaki "dur" görevi durdurur · B5 netleştirme kararı sorusunun cevabı isteği kaybetmez ·
B7 anlaşılamayan araya giren söz işi kesmez · B8 yalnız gerçekten uygulanan değişiklik "uygulandı" sayılır ·
B9 NaN/bool güven reddedilir · B10 izin alıntısı kelime sınırında · B11 bozuk alan türleri · D-1 son cevap etiketsiz.
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="und_fix_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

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


def _fresh():
    from core.mind import commitments as C
    from core.mind import pending as P

    C.reset_for_tests(str(TMP / f"c_{time.monotonic_ns()}.json"))
    P.reset_for_tests()
    return C, P


# ---------------------------------------------------------------- şema (B9, B10, B11)

def b9_nan_bool_guven():
    from core.understanding.schema import parse

    for raw in ('"nan"', "NaN", "true", "false", '"inf"'):
        a = parse('{"kime":"lucy","anlam":"izin verdi","guven":' + raw + ',"bekleyen_sorular":[{"soru_id":"Q1",'
                  '"eray_ne_diyor":"evet","izin_alintisi":"evet"}],"durum_degisikligi":[{"tur":"sessizlik"}]}')
        check(a is None, f"güven {raw} → geçersiz çıktı (anlamadan eylem yok): {a and a.guven}")
    from core.understanding.schema import _conf

    check(_conf(float("nan")) is None and _conf(True) is None and _conf(0.5) == 0.5, "_conf NaN/bool reddeder")


def b10_consent_word_boundary():
    # Tur 3 #5: izin yalnız soruyla ilgili (`ilgili: true`) cevaptan; burada sınanan alıntının kelime sınırı.
    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "yapma diyor", "izin_alintisi": "yap"}])
    ok, why = a.consent_for("Q1", "sakın yapma")
    check(not ok, f"'yap' alıntısı 'sakın yapma'da izin değildir: {why}")
    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "x", "izin_alintisi": "tamam"}])
    check(not a.consent_for("Q1", "tamamen saçma")[0], "'tamam' ≠ 'tamamen'")
    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "x", "izin_alintisi": "olur"}])
    check(not a.consent_for("Q1", "olursa bakarız")[0], "'olur' ≠ 'olursa'")
    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "onay", "izin_alintisi": "Tamam, yap"}])
    check(a.consent_for("Q1", "peki tamam yap!")[0], "çok kelimeli alıntı kelime sınırında geçer")
    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "onay", "izin_alintisi": "evet"}])
    check(a.consent_for("Q1", "Evet")[0], "tek kelimelik söz")


def b11_field_types():
    a = A(hedefler=[{"eylem": "aç", "nesne": "video", "kisitlar": "bugünkü", "yetenek": "video"}])
    check(a.hedefler[0].kisitlar == ("bugünkü",), f"dize kısıt tek eleman: {a.hedefler[0].kisitlar}")
    a = A(hedefler=[{"eylem": "aç", "nesne": "video", "kisitlar": 5, "yetenek": "video"}])
    check(a.hedefler[0].kisitlar == (), f"liste olmayan kısıt yok sayılır: {a.hedefler[0].kisitlar}")
    check(A(cevap_gerekir="false").cevap_gerekir is True, "dize 'false' gerçek bool değil → True (cevap verilir)")
    check(A(cevap_gerekir=0).cevap_gerekir is True, "0 gerçek bool değil → True")
    check(A(cevap_gerekir=False).cevap_gerekir is False, "gerçek False korunur")


# ---------------------------------------------------------------- defter + bekleyen sorular (B2, B3, B5)

def b2_ilgisiz():
    from core.turn.lane import turn_plan

    for said in ("İlgisiz", "ilgisiz.", "ilgisiz; hava durumundan bahsediyor", "ILGISIZ"):
        C, P = _fresh()
        item = C.on_turn_done("masaüstündeki dosyayı sil", "Hangi dosyayı silmemi istersin?", ["ok"], lane="tool")
        qid = item["soru_id"]
        a = A(anlam="Eray hava durumundan bahsediyor", bekleyen_sorular=[{"soru_id": qid, "ilgili": False, "eray_ne_diyor": said}])
        p = turn_plan(a)
        check(p is not None and not p.continuing and p.lane == "chat", f"{said!r}: açık iş ele geçirilmez: {p}")
        check(P.get(qid).status == "acik", f"{said!r}: soru açık kalır")


def b3_cancel_latest_window():
    C, P = _fresh()
    now = time.time()
    C.on_turn_done("eski iş: rapor indir", "", ["error"], lane="tool", now=now - 20 * 60)
    got = C.cancel_latest(now=now)
    check(got is None, f"KEEP_OPEN_SEC dışındaki eski iş vazgeçmeyle kapanmaz: {got}")
    check(C._ITEMS[-1]["status"] == "başarısız", "eski iş dokunulmadan kalır")
    C.on_turn_done("yeni iş: video aç", "", ["timeout"], lane="tool", now=now - 60)
    got = C.cancel_latest(now=now)
    check(got and got["goal"].startswith("yeni iş"), f"pencere içindeki son iş kapanır: {got}")


def b3_apply_changes_once():
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    D._APPLIED.update(text="", at=0.0, done=[])
    calls = []
    a = A(durum_degisikligi=[{"tur": "vazgec"}])
    # Sahte uygulama bir işi gerçekten kapatmış gibi döner (tur 6 #6: hiçbir iş kapanmadıysa uygulandı sayılmaz).
    with patch("soul.self_control.apply_change",
               side_effect=lambda ch, t: calls.append(ch.tur) or {"kind": ch.tur, "closed": "eski iş"}):
        first = D._apply_changes(a, "onu bırak, YouTube'u aç")
        second = D._apply_changes(a, "onu bırak, YouTube'u aç")
    check(calls == ["vazgec"], f"aynı söz ikinci kez anlaşılsa da değişiklik bir kez uygulanır: {calls}")
    check(first == second == ["vazgec (eski iş)"], f"ikinci çağrı uygulanmış listeyi döner: {first} {second}")
    D._APPLIED.update(text="", at=0.0, done=[])


def b3_carried_box():
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    box = {"ev": threading.Event(), "anlam": A()}
    box["ev"].set()
    carried = {"text": "onu bırak, YouTube'u aç", "box": box}
    with patch.object(D, "_start_understanding", side_effect=AssertionError("yeniden anlaşılmamalı")):
        got = D._take_understanding(carried, "onu bırak, YouTube'u aç")
    check(got is box and not carried, "araya giren sözün kutusu yeni tura taşınır (ikinci anlama yok)")
    started = []
    with patch.object(D, "_start_understanding", side_effect=lambda t, hints=None, typed=False: started.append(t) or {"x": 1}):
        got = D._take_understanding({"text": "başka", "box": box}, "yeni söz")
    check(started == ["yeni söz"] and got == {"x": 1}, "farklı söz yeniden anlaşılır")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_voice_mode"):]
    check("_understand_now(interruption)" not in body and "_take_understanding(" in body,
          "sesli döngü araya giren sözün kutusunu taşır")


def b5_netlestir_without_ledger():
    """Ses döngüsünün netleştirme sorusu (iş henüz yapılmadı): iş isteği soru açılırken deftere yazılır (tur 7,
    `commitments.ask`); cevap o işin devamıdır, kimliği taşınır ve sonuç yalnız o işe yazılır."""
    from core.mind import commitments as C0
    from core.turn.lane import turn_plan

    C, P = _fresh()
    q = C0.ask("şunu sil", "Eray'ın «şunu sil» sözü — Lucy sordu: hangisini?", istek=True, vazgec=False)
    a = A(anlam="masaüstündeki rapor dosyası", bekleyen_sorular=[{"soru_id": q.id, "ilgili": True, "eray_ne_diyor": "masaüstündeki rapor"}])
    f = C0.followup_for(a)
    check(f and f["goal"] == "şunu sil" and f["ek"] == "masaüstündeki rapor", f"istek kaybolmaz: {f}")
    check(P.get(q.id).status == "kapandi", "soru cevaplandı")
    C, P = _fresh()
    q = C0.ask("şunu sil", "Eray'ın «şunu sil» sözü — Lucy sordu: hangisini?", istek=True, vazgec=False)
    job = C._ITEMS[-1]
    a = A(anlam="masaüstündeki rapor dosyası", bekleyen_sorular=[{"soru_id": q.id, "ilgili": True, "eray_ne_diyor": "masaüstündeki rapor"}])
    p = turn_plan(a)
    check(p.lane == "tool" and p.continuing and "şunu sil" in p.query and "masaüstündeki rapor" in p.query
          and p.job_id == job["id"], f"plan işin devamı (kimliğiyle): {p}")
    C.begin("masaüstündeki rapor", task_id="tur-b5", job_id=p.job_id)
    done = C.on_turn_done("x", "Sildim.", ["ok"], task_id="tur-b5")
    check(done["goal"] == "şunu sil" and done["status"] == "yapıldı" and len(C._ITEMS) == 1,
          f"defterde AYNI iş kapanır: {done}")


# ---------------------------------------------------------------- karar (B7)

def b7_interruption_unknown():
    from core.understanding.turn import decide_interruption

    check(decide_interruption(None, False) == "durum", "anlaşılamayan söz işi kesmez (durum cevabı)")
    check(decide_interruption(None, True) == "durum", "duraklatılmışken de")


# ---------------------------------------------------------------- onay (B4)

def b4_approval_stop():
    from mind import approval as AP

    _fresh()
    listener = SimpleNamespace(listen_once=lambda **k: "dur dur, hepsini bırak, bir de sus")
    spoken = []
    speaker = SimpleNamespace(speak=lambda t, block=True: spoken.append(t))

    def understand(reply, source="voice", pending=None):
        q = pending[0]
        return A(anlam="Eray işi durdurmamı ve susmamı istiyor",
                 durum_degisikligi=[{"tur": "durdur"}, {"tur": "sessizlik"}],
                 bekleyen_sorular=[{"soru_id": q.id, "eray_ne_diyor": "durmamı istiyor"}])

    r = AP.converse(speaker, listener, "run_powershell", {"command": "Remove-Item x.txt"}, request="sil",
                    understand_fn=understand, verify_fn=lambda *a: True, explain_fn=lambda c: "",
                    question_fn=lambda *a: "Silinsin mi?")   # CT1 B6: soru modelden üretilebilir; testte ağ yok
    check(not r and r.stop, f"durdurma onay cevabında görevi durdurur: {r!r}")
    check("durdur" in r.note.casefold() and "planı değiştir" not in r.note, f"not görev durduruldu der: {r.note}")
    check([c.tur for c in r.changes] == ["durdur", "sessizlik"] and r.reply.startswith("dur dur"), "değişiklikler taşınır")

    from mind import approval as D   # Task 0: onay cevabı takibi onay modülünde

    applied, ev = [], threading.Event()
    with patch("soul.self_control.apply_change", side_effect=lambda ch, t: applied.append((ch.tur, t)) or {}):
        stopped = D._approval_followup(r, ev)
    check(stopped and ev.is_set(), "döngü cancel_event'i kurar")
    check(applied == [("sessizlik", r.reply)], f"diğer değişiklikler uygulanır, durdurma tekrar uygulanmaz: {applied}")

    ok = AP.ApprovalResult(True, "x")
    ev2 = threading.Event()
    check(not D._approval_followup(ok, ev2) and not ev2.is_set() and not ok.stop, "olağan onayda görev sürer")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_voice_mode"):]
    check("_approval_followup(result, cancel_event" in body, "sesli onay yolu durdurmayı uygular")


# ---------------------------------------------------------------- yazılı mod (B8)

def b8_only_applied_changes():
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    prompts = []
    fake = SimpleNamespace(generate_live_reaction=lambda p, fallback="": prompts.append(p) or "Tamam.")
    a = A(durum_degisikligi=[{"tur": "uyu"}])
    with patch.dict(sys.modules, {"core.live_voice": fake}), patch.object(D, "send_chat"), \
         patch.object(D, "set_chat_hold"):
        handled = D._reply_if_only_change(a, "uyu", applied=[])
        check(not handled and not prompts, "uygulanmamış değişiklik 'sistem doğruladı' diye söylenmez, tur yutulmaz")
        a2 = A(durum_degisikligi=[{"tur": "sessizlik"}, {"tur": "durdur"}])
        handled = D._reply_if_only_change(a2, "sus", applied=["sessizlik"])
        check(handled and prompts and "sessizlik" in prompts[-1] and "durdur" not in prompts[-1],
              f"yalnız uygulanan söylenir: {prompts[-1:]}")

    mic = [True]
    k = A(guven=0.95, durum_degisikligi=[{"tur": "programi_kapat"}])
    check(D._text_turn_control(k, [], mic) == ("exit", []), "yazılı modda programı kapat gerçekten çıkar")
    low = A(guven=0.7, durum_degisikligi=[{"tur": "programi_kapat"}])
    check(D._text_turn_control(low, [], mic)[0] == "turn", "emin olunamayan kapatma → beyin cevaplar")
    u = A(durum_degisikligi=[{"tur": "uyu"}])
    kind, applied = D._text_turn_control(u, [], mic)
    check(kind == "turn" and mic == [False] and applied and applied[0].startswith("uyu"),
          f"yazılı modda uyku gerçekten uygulanır (mikrofon dinlemesi kapanır): {kind} {applied} {mic}")
    check(D._text_turn_control(None, [], [True]) == ("turn", []), "anlam yok → beyin turu")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    text = src[src.index("def run_text_mode"):src.index("def run_voice_mode")]
    check("_text_turn_control(" in text and 'applied=' in text, "yazılı döngü kararı ve uygulananları kullanır")


# ---------------------------------------------------------------- D-1

def d1_last_reply_strips_tags():
    from core import brain as B

    j = object.__new__(B.Jarvis)
    j._session_min_id = 0
    hist = [{"role": "assistant", "content": "[anim: eğil, ifade: utangaç] [pause] Merhaba Eray."},
            {"role": "user", "content": "ne dedin"}, {"role": "assistant", "content": "[pause]"}]
    with patch.object(B, "get_history", return_value=hist):
        got = j.last_reply()
    check(got == "Merhaba Eray.", f"tekrarlanan söz etiketsiz: {got!r}")


def main():
    b9_nan_bool_guven()
    b10_consent_word_boundary()
    b11_field_types()
    b2_ilgisiz()
    b3_cancel_latest_window()
    b3_apply_changes_once()
    b3_carried_box()
    b5_netlestir_without_ledger()
    b7_interruption_unknown()
    b4_approval_stop()
    b8_only_applied_changes()
    d1_last_reply_strips_tags()
    print(f"ANLAMA DUZELTMELERI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
