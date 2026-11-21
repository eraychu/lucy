"""Karakter planı Adım 1 (docs/LUCY_KARAKTER_PLANI.md): karakter çekirdeği, kademeli kırgınlık,
konuşma çeşitliliği, takılma izni. İlke: kod cümle üretmez, yalnız durum bildirir.
"""
import contextlib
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


def _fresh():
    from soul import mood

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_c1_")) / "mood.json"
    mood.on_user_message("merhaba")
    return mood


def test_persona_and_prompt():
    import yaml

    ident = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["identity"]
    check("aynı turda yumuşarsın" not in ident, "persona anında affetmeyi istememeli")
    for need in ("[TAKILMA İZNİ]", "[KONUŞMA ÇEŞİTLİLİĞİ]", "Zorbalık", "soğuk → nazlı → yumuşamış → barıştı",
                 "Asistan değilsin"):
        check(need in ident, f"persona: {need}")
    check("ortak şaka\" uydurmazsın" in ident, "uydurma ortak şaka yasağı")
    src = (ROOT / "soul" / "mood.py").read_text(encoding="utf-8")
    check("aynı \"\n            \"turda yumuşa" not in src and "çabuk yumuşa" not in src, "ruh hali satırı hızlı affetme istemez")


@contextlib.contextmanager
def _tohum():
    """Günlük kayma sabit: sonuç güne göre değişmesin."""
    from core.mind import urges

    urges.set_seed_for_tests("karakter-adim1")
    try:
        yield
    finally:
        urges.set_seed_for_tests(None)


def test_staged_forgiveness():
    with _tohum():
        _staged_forgiveness_kus()


def _staged_forgiveness_kus():
    """Kademeli barışma, küslük düzeyiyle (tur yok)."""
    mood = _fresh()
    mood.on_user_message("sen aptalsın")
    k0 = mood.kus_level()
    check(mood.label() == "sulk" and k0 > 0, "hakaret küsme başlatır")
    mood.on_user_message("canım benim")
    check(mood.label() == "sulk", f"tatlı hitap küslüğü bitirmez: {mood.kus_level()}")
    mood.on_user_message("pardon")
    check(mood.label() == "sulk", "zayıf özür küslüğü bitirmez")
    mood2 = _fresh()
    mood2.on_user_message("sen aptalsın")
    first = mood2.kus_level()
    sincere = "özür dilerim haklısın canım, kırmak istemedim"
    mood2.on_user_message(sincere)
    k1 = mood2.kus_level()
    check(0 < k1 < first and mood2.label() == "sulk", f"ilk samimi özür yalnız yumuşatır: {first} -> {k1}")
    check("Onarım aşaman" in mood2.prompt_line(), "aşama istemde durum olarak girer")
    mood2.on_user_message(sincere)
    check(mood2.label() != "sulk", f"ikinci samimi adımda (öfke inmişken) barışır: {mood2.kus_level()}")


def test_repeat_offense():
    with _tohum():
        mood = _fresh()
        mood.on_user_message("sen aptalsın")
        mood.set_axes(anger=0.0, hurt=0.0)
        second = mood.on_user_message("aptal mısın")
        check(second.get("repeat_offense", 0) >= 1, "tekrar sayısı tutulur")
        check("ilk değil" in mood.prompt_line(), "tekrar istemde durum olarak girer")


def test_variety_and_tease():
    from soul import conversation as C

    samey = ["Hıh, ne oldu?", "Hıh, yine mi bir şey mi oldu?", "Tamam, bir şey mi oldu?", "Hıh, söylesene?"]
    line = C.variety_line(samey)
    check("soruyla bitti" in line and "hıh" in line, line)
    check("bir şey mi" in line, "tekrar eden kalıp yakalanır")
    diverse = ["Bugün çok uykulusun.", "Aptal, o pencere değil.", "Pamuk yine klavyede mi?"]
    check(C.variety_line(diverse) == "", "çeşitli konuşmada uyarı yok")

    check(C.tease_license("bugün çok yoruldum ya", bond="partner")[0] == "kapalı", "dertliyken takılma kapalı")
    check(C.tease_license("moralim bozuk", bond="partner")[0] == "kapalı", "moral bozukken kapalı")
    check(C.tease_license("selam", bond="partner", hour=15)[0] == "açık", "yakınken açık")
    check(C.tease_license("selam", bond="new", hour=15)[0] == "ölçülü", "yeniyken ölçülü")
    check(C.tease_license("selam", bond="partner", anger=0.9, hour=15)[0] == "ölçülü", "çok kızgınken ölçülü")
    check(C.tease_license("canım sıkıldı", bond="friend", hour=15)[0] == "açık", "sıkılmak dert değil")


def test_consciousness_has_lines():
    from core.nervous_system.consciousness import ConsciousnessSnapshot
    from unittest.mock import patch

    snap = ConsciousnessSnapshot(pose="standing", emotion_label="neutral", bond_stage="close",
                                 recent_lines=("Hıh, ne?", "Hıh, ne oldu?", "Hıh, bir şey mi?"))
    with patch("soul.conversation.last_user_text", lambda: "selam"):
        block = snap.prompt_block()
    check("[TAKILMA İZNİ]" in block and "[KONUŞMA ÇEŞİTLİLİĞİ]" in block, "bilinç bloğunda iki satır")
    check(block.index("[TAKILMA İZNİ]") < block.index("Son cümlelerin"), "kurallarla birlikte, listeden önce")


def main():
    from soul import mood

    old = mood.MOOD_PATH
    try:
        for fn in (test_persona_and_prompt, test_staged_forgiveness, test_repeat_offense,
                   test_variety_and_tease, test_consciousness_has_lines):
            fn()
    finally:
        mood.flush()
        mood.MOOD_PATH = old
    print(f"KARAKTER ADIM 1 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
