"""Faz C — Duygu otoritesi v2 (soul/affect; ADR-031): nedenli duygu, kırgınlık defteri, tek okuma API'si.

Senaryolar Eray'ın canlı test bulgularından (2026-11-18):
- tek "özür dilerim" her şeyi siliyordu; Lucy söylendiği şey için "ben zaten kızmadım" diyordu,
- model nedenleri göremeyip uyduruyordu ("yanağım yanıyor"),
- sabır 0 iken 0.68 okunuyordu,
- şefkatli anda ses yüksekti.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh():
    from soul import mood

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="affect_")) / "mood.json"
    mood.reset()
    return mood


def test_shake_grievance_and_partial_apology():
    from soul import affect
    from soul.affect import grievances as G

    mood = _fresh()
    for _ in range(3):
        affect.appraise(affect.AffectEvent("touch", sub="harsh_shake", region="body", intensity=0.9))
    data = mood._load()
    open_g = G.open_list(data)
    check(open_g and open_g[0][0]["kind"] == "shake", f"art arda sarsma kırgınlık açar: {data.get('grievances')}")
    check(mood.is_sulking(), "kırgınlık tabanı: Lucy kırgın")
    snap = affect.snapshot()
    block = snap.prompt_block()
    check("sarstı" in block and "hatıra" in block, f"neden blokta, hatıra olarak:\n{block}")
    # Öfke 30 dk'da büyük ölçüde söner ama kırgınlık sürer
    data["last_ts"] = time.time() - 30 * 60
    for g in data["grievances"]:
        g["at"] -= 30 * 60
        g["last"] -= 30 * 60
    mood.on_user_message("tamam tamam özür dilerim")
    left = G.open_list(mood._load())
    check(left and left[0][1] > 0.1, f"tek özür kırgınlığı kapatmaz: {left}")
    st = left[0][0]
    check(0 < st["repaired"] < st["severity"], f"özür kısmen onarır: {st}")
    check("barış" in G.repair_state_tr(st) or "yumuşa" in G.repair_state_tr(st), G.repair_state_tr(st))
    mood.on_user_message("haklısın canım, kusura bakma, seni sarsmamalıydım, özür dilerim")
    mood.on_user_message("gerçekten özür dilerim canım, benim hatam, bir daha yapmayacağım")
    mood.apply_headpat(0.8)
    left2 = G.open_list(mood._load())
    check(not left2 or left2[0][1] < 0.12, f"samimi gönül alma + zaman → kapanıyor: {left2}")


def test_insult_needs_time_not_one_word():
    from soul.affect import grievances as G

    mood = _fresh()
    mood.on_user_message("sen aptalsın")
    mood.on_user_message("özür dilerim")
    g = G.open_list(mood._load())
    check(g and g[0][0]["kind"] == "insult" and "aptal" in g[0][0]["cause"], f"hakaret alıntısıyla kayıt: {g}")
    check(G.residual(g[0][0]) > 0.3, "kısa özürle hakaret kırgınlığı sürer")
    mood.on_lucy_reply("Hı.")
    check(all(x["voiced"] for x in mood._load()["grievances"]), "konuştu → dile getirilmiş")


def test_touch_causes_turkish_and_no_numbers():
    from soul import affect

    mood = _fresh()
    for _ in range(3):
        affect.appraise(affect.AffectEvent("touch", sub="poke", region="chest", intensity=0.6))
    affect.appraise(affect.AffectEvent("touch", sub="headpat", region="face", intensity=0.7))
    block = affect.prompt_block()
    check("göğsüme dürttü" in block and "yüzümü okşadı" in block, block)
    check("chest" not in block and "poke" not in block, "İngilizce ham ad yok")
    import re
    body = block.split("- KURAL")[0]
    check(not re.search(r"\d\.\d", body), f"blokta ondalık sayı yok:\n{body}")
    check("UYDURMA" in block, "uydurma yasağı")
    check(len(mood._load()["appraisals"]) == 4, "her temas bir neden kaydı")


def test_absence_and_notice():
    from soul import affect
    from soul.affect import grievances as G

    mood = _fresh()
    mood.note("bond", affinity=0.3)   # yakın bağ
    affect.appraise(affect.AffectEvent("absence", minutes=25))
    data = mood._load()
    check(data["appraisals"][-1]["kind"] == "absence" and "25 dk" in data["appraisals"][-1]["cause"], "dönüş fark edildi")
    check(not G.open_list(data), "25 dk: kırgınlık değil özlem")
    affect.appraise(affect.AffectEvent("absence", minutes=90))
    check(not any(g["kind"] == "absence" for g in mood._load().get("grievances") or []),
          "habersiz 90 dk da kabahat değil: kırgınlık açılmaz (Eray 2026-11-29)")
    mood2 = _fresh()
    mood2.note("bond", affinity=0.3)
    mood2.on_user_message("yemeğe gidiyorum birazdan dönerim")
    data2 = mood2._load()
    data2["leave_notice_at"] = time.time() - 91 * 60
    affect.appraise(affect.AffectEvent("absence", minutes=90))
    check(not any(g["kind"] == "absence" for g in mood2._load()["grievances"]), "haber verdiyse sitem yok")
    check("söylemişti" in mood2._load()["appraisals"][-1]["cause"], "haber verdiği bilinir")


def test_presence_bus_triggers_absence():
    from core import bus

    mood = _fresh()
    bus.publish(bus.PRESENCE_CHANGED, old="away", new="present",
                view={"returned": True, "last_away_minutes": 30.0})
    check(mood._load()["appraisals"][-1]["kind"] == "absence", "PRESENCE_CHANGED → yokluk değerlendirmesi")


def test_patience_zero_is_zero():
    mood = _fresh()
    mood.note("x", patience=-1.0)
    check(mood.status()["patience"] == 0.0, "sabır 0 → 0 kalır")
    check(mood.label() == "angry", f"sabır 0 öfkeli etiket: {mood.label()}")


def test_expression_caring():
    from soul import affect

    mood = _fresh()
    mood.on_user_message("bugün çok yoruldum")
    ex = affect.expression("bugün çok yoruldum")
    check(ex.caring and ex.tts_tag == "soft tone" and ex.gain < 1.0, f"şefkatte yumuşak + kısık: {ex}")
    from voice import speaker
    with patch("soul.conversation.last_user_text", lambda: "bugün çok yoruldum"):
        check(speaker._mood_speech_tag() == "soft tone", "TTS etiketi ifade eşlemesinden")
        check(speaker._expression_gain() < 1.0, "çalma kazancı kısık")
    mood.on_user_message("sen aptalsın")
    mood.note("x", anger=0.6)
    check(affect.expression("").tts_tag == "angry", "öfke şefkati ezer")


def test_migration_backup():
    from core import state_schema

    d = Path(tempfile.mkdtemp(prefix="mig_"))
    p = d / "mood.json"
    old = {"schema": 1, "valence": 0.2, "axes": {"anger": 0.1}}
    p.write_text(json.dumps(old), encoding="utf-8")
    out = state_schema.read_json(p, "mood")
    check(out["schema"] == 2 and out["grievances"] == [] and out["appraisals"] == [], f"v1→v2: {out}")
    bak = d / "mood.v1.bak.json"
    check(bak.exists() and json.loads(bak.read_text(encoding="utf-8")) == old, "göç öncesi doğrulanmış yedek")


def test_wiring():
    src = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("affect.prompt_block" in src, "bilinç bloğu duygu otoritesini okur")
    lv = (ROOT / "core" / "live_voice.py").read_text(encoding="utf-8")
    check("affect.prompt_block" in lv, "canlı ses aynı bloğu okur")
    from core import self_state

    with patch.object(self_state, "STATE_PATH", Path(tempfile.mkdtemp(prefix="cs_")) / "character_state.json"):
        self_state.record_batch({"affection": 0.01, "annoyance": 0.99, "mood": "angry"})
        st = self_state.get()
    check(st.get("annoyance") != 0.99, "frontend duygu yazamaz")


def test_downtime_decay_at_hydrate():
    """stab1 (triage #4/C): `annoyance=0.93, mood=angry` ~25 sa kapalı kaldıktan sonra açılışta aynen geri geliyordu —
    sönüm yalnız bir olayda çalışıyordu. Diskten ilk okumada aynı sönüm yasası geçen gerçek süreye uygulanır; açık
    kırgınlık tabanı korunur (bilerek süren duygu sürer)."""
    from soul import mood
    from soul.affect import grievances as G

    mood.flush()
    now = time.time()
    p = Path(tempfile.mkdtemp(prefix="downtime_")) / "mood.json"
    p.write_text(json.dumps({"schema": 2, "valence": -0.6, "last_ts": now - 25 * 3600, "eray_ts": now - 25 * 3600,
                             "axes": {"anger": 0.93, "playful": 0.6, "hurt": 0.2}, "grievances": [],
                             "appraisals": []}), encoding="utf-8")
    mood.MOOD_PATH, mood._STATE = p, None
    ax = mood.emotion_axes()
    check(ax["anger"] < 0.05 and ax["playful"] < 0.05, f"ham öfke kapalı geçen sürede gevşer: {ax}")
    check(ax["label"] != "angry", f"açılış etiketi bayat öfke değil: {ax['label']}")
    check(mood._load()["eray_ts"] == now - 25 * 3600, "Eray'la etkileşim zamanı değişmez (Lucy'nin kendi olayı)")
    check(abs(mood.emotion_axes()["anger"] - ax["anger"]) < 1e-6, "ikinci okuma yeniden söndürmez (tek sefer)")

    data = {"grievances": []}
    G.open_(data, "insult", "test kırgınlığı", 0.9, now=now - 60)
    _hurt_floor, anger_floor = mood._mood_floor(data, now)
    p2 = p.parent / "mood2.json"
    p2.write_text(json.dumps({"schema": 2, "last_ts": now - 25 * 3600, "axes": {"anger": 0.93},
                              "grievances": data["grievances"], "appraisals": []}), encoding="utf-8")
    mood.MOOD_PATH, mood._STATE = p2, None
    a2 = mood.emotion_axes()["anger"]
    check(anger_floor > 0.0 and a2 >= anger_floor - 1e-3, f"açık kırgınlık öfke tabanı korunur: {a2} ≥ {anger_floor}")
    _fresh()


def main():
    for fn in (test_shake_grievance_and_partial_apology, test_insult_needs_time_not_one_word,
               test_touch_causes_turkish_and_no_numbers, test_absence_and_notice,
               test_presence_bus_triggers_absence, test_patience_zero_is_zero, test_expression_caring,
               test_migration_backup, test_wiring, test_downtime_decay_at_hydrate):
        fn()
    print(f"DUYGU OTORITESI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
