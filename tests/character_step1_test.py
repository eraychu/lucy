"""Karakter planı Adım 1 (docs/archive/plans-2026-11/LUCY_KARAKTER_PLANI.md): karakter çekirdeği, kademeli kırgınlık,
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

    ident = " ".join(yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["identity"].split())
    check("aynı turda yumuşarsın" not in ident, "persona anında affetmeyi istememeli")
    # 2026-12-15 compact persona (blind-judged on Eray's turns): character, his own measure, honesty; the per-turn
    # blocks (time/bond, variety, repair stage) are facts in the turn, not rules the persona has to name.
    # 2026-12-15 talk tuning: a person, not a database; warm under the fluster; not his mother.
    # 2026-12-18 first conversation wave: shorter persona with a clearer point of view.
    for need in ("kendi zevki, huyu", "Biraz sivri dillisin", "Birkaç kelime yettiğinde", "Cevabın bittiği yerde bırak",
                 "kırgınlığın", "Nazın soğukluk değildir", "Hatırladığın anlamı tırnak içinde", "kendi gözünden söyle"):
        check(need in ident, f"persona: {need}")
    check("Esprinin dayandığı gerçek ayrıntıyı yakala" in ident, "no canned jokes")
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

    # 6g (ADR-043/044): no regex measures distress or seriousness and no hour grants a licence: plain facts only.
    check(not hasattr(C, "tease_license") and not hasattr(C, "_DISTRESS_RE"), "takılma izni / dert regex'i yok")
    line = C.prompt_lines(bond="partner", hour=3, minute=5)[0]
    check(line == "[ZAMAN VE BAĞ] Saat 03:05; Eray'la bağınız: çok yakınsınız.", line)
    check("serbest" not in line and "açık" not in line and "kapalı" not in line, "gece saati serbestlik demez")


def test_consciousness_has_lines():
    from core.nervous_system.consciousness import ConsciousnessSnapshot
    from unittest.mock import patch
    import time

    now = time.time()
    own = [{"role": "assistant", "at": now - 60 * (5 - i), "text": t}
           for i, t in enumerate(["Hıh, ne?", "Hıh, ne oldu?", "Hıh, bir şey mi?", "Hıh, söylesene?"])]
    snap = ConsciousnessSnapshot(pose="standing", emotion_label="neutral", bond_stage="close",
                                 recent_lines=("Hıh, ne?", "Hıh, ne oldu?", "Hıh, bir şey mi?"))
    with patch("soul.conversation.last_user_text", lambda: "selam"),             patch("core.memory_gist.own_lines", lambda n=7: own[-n:]):
        block = snap.prompt_block()
    check("[ZAMAN VE BAĞ]" in block and "[KONUŞMA ÇEŞİTLİLİĞİ]" in block, "bilinç bloğunda iki satır")
    check(block.count("[KONUŞMA ÇEŞİTLİLİĞİ]") == 1, "çeşitlilik satırı tek kaynaktan, tekrarsız")
    check(block.index("[ZAMAN VE BAĞ]") < block.index("Son iç seslerin"), "kurallarla birlikte, listeden önce")
    # Her recent sentences are all in the durable "Eray'a son söylediklerin" line: the tail does not pay for them twice.
    check("Son cümlelerin" not in block and block.count("Hıh, bir şey mi?") == 1, "aynı cümle bloğa iki kez girmez")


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
