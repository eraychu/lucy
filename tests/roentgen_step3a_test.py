"""Röntgen Adım 3a (tek duygu kaynağı — prompt tarafı) sözleşmeleri.

1. Bilinç bloğu ve iç ses duyguyu YALNIZ soul/mood'dan alır (character_state'in eski alanları prompt'a girmez).
2. Sallama öfke üretir; baş okşama sabrı da toparlar; dokunmada zaman akar.
3. Persona ve canlı tepkiler "asistan" demez; canlı tepki önbelleği ruh hali değişince atılır.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh_mood():
    from soul import mood

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_s3_")) / "mood.json"
    mood.on_user_message("merhaba")
    return mood


def test_single_source():
    from core.nervous_system import consciousness as C
    from unittest.mock import patch

    mood = _fresh_mood()
    for _ in range(4):
        mood.note("harsh_shake", patience=-0.2, anger=0.2)
    fake_state = {"emotion": "happy", "affection": 0.9, "annoyance": 0.0, "mood": "neutral", "physical": {}}
    with patch("core.self_state.get", lambda: fake_state):
        r = C._collect()
        snap = C.snapshot()
    check(r["emotion"] == mood.label() and r["mood"] == mood.label(), f"duygu mood'dan: {r['emotion']}")
    check(r["avatar_expression"] == "happy", "avatar ifadesi ayrı alan")
    check(snap.annoyance > 0.5, f"sinir mood'dan türetilir: {snap.annoyance}")
    check(abs(snap.affection - mood.status()["affinity"]) < 0.01, "yakınlık = mood affinity")
    _s, user = snap.inner_voice_context("poke")
    # ADR-033: iç ses sayısal yakınlık/sinir görmez; duygu yalnız mood_line'dan (tek otorite).
    check("sinir=" not in user and "affection=0.9" not in user, "iç ses eski alanları görmez")

    import core.self_state as SS
    snip = SS.snippet()
    check("TEK DOĞRU KAYNAK" not in snip and "affection=" not in snip and "annoyance=" not in snip,
          "self_state bloğu ruh hali yazmaz")
    check("yüz ifaden=" in snip and "KESİN KURAL" in snip, "beden/eylem ve dürüstlük kuralı kalır")


def test_touch_dynamics():
    mood = _fresh_mood()
    # ADR-031: temasın duygu etkisi tek kapıda (mood.apply_touch); sunucu oraya yönlendirir.
    src = (ROOT / "soul" / "mood.py").read_text(encoding="utf-8")
    check('ax["anger"] = _clamp(float(ax["anger"]) + 0.10 * i)' in src, "sallama öfke üretir")
    check("affect.appraise" in (ROOT / "server.py").read_text(encoding="utf-8"), "sunucu duygu kapısını kullanır")
    before = mood.emotion_axes()["anger"]
    for _ in range(6):
        mood.note("harsh_shake", valence=-0.04, patience=-0.08, anger=0.10, hurt=0.03, flustered=-0.05)
    after = mood.status()
    check(after["axes"]["anger"] >= before + 0.5, f"6 sallama öfkeyi belirgin artırır: {after['axes']['anger']}")
    check(after["label"] in ("annoyed", "angry"), f"etiket kızgın: {after['label']}")
    pat = after["patience"]
    mood.apply_headpat(1.0)
    check(mood.status()["patience"] > pat, "baş okşama sabrı toparlar")


def test_no_assistant_wording():
    yaml = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8")
    check("kişisel asistanısın" not in yaml and "asistanı değil" in yaml, "persona canlı stil")
    lv = (ROOT / "core" / "live_voice.py").read_text(encoding="utf-8")
    check("asistanısın" not in lv, "canlı tepki yedek sistemi")

    from core import live_voice as LV
    from unittest.mock import patch

    LV._BUFFERS["wake"].clear()
    LV._BUFFERS["wake"].extend(["Keyifli günaydın!", "Yaşasın!"])
    LV._BUFFER_MOOD["wake"] = "happy"
    with patch.object(LV, "_mood_now", lambda: ("sulk", "[RUH HALİ] küs")), \
         patch.object(LV, "_call_single", lambda ctx: "Hıh, uyandım."), \
         patch.object(LV, "warmup_live_buffers", lambda: None):
        line = LV.generate_live_reaction("uyandın", cache_key="wake")
        sys_text = LV._system()
    check(line == "Hıh, uyandım.", f"başka ruh halinde üretilmiş önbellek atılır: {line}")
    check(not LV._BUFFERS["wake"], "bayat önbellek temizlendi")
    check("[RUH HALİ] küs" in sys_text, "canlı tepki sistemi ruh halini içerir")


def main():
    from soul import mood

    old = mood.MOOD_PATH
    try:
        for fn in (test_single_source, test_touch_dynamics, test_no_assistant_wording):
            fn()
    finally:
        mood.flush()
        mood.MOOD_PATH = old
    print(f"ROENTGEN ADIM 3A TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
