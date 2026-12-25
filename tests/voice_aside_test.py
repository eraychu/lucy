"""Standalone `(Label: text)` stage asides are removed before TTS in both modes.

Offline: no audio device, no TTS call, no model call, no Lucy. Only clean_text_for_speech.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_voice_aside_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))

from voice.speaker import clean_text_for_speech  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def both(name: str, text: str, expected: str) -> None:
    for fish in (False, True):
        got = clean_text_for_speech(text, fish_tags=fish)
        check(f"{name} (fish={fish})", got == expected, f"got={got!r} expected={expected!r}")


def test_removed_in_both_modes() -> None:
    for name, text in (
        ("kamera aside", "(Kamera: yavaşça yaklaş.)"),
        ("narrator aside", "(Narrator: The door opens.)"),
        ("gülümser aside", "(Gülümser: Merhaba Eray.)"),
        ("not aside", "(Not: bu bir sahne notu)"),
        ("kamera ikinci aside", "(Kamera: yaklaş.)"),
        ("narrator üç nokta", "(Narrator: ...)"),
        ("ışık aside", "(Işık: ışıklar söner.)"),
        ("müzik aside", "(Müzik: yumuşak bir melodi.)"),
        ("Türkçe iç ses", "(İç ses: bunu söyleme.)"),
        ("Unicode etiket", "(Düşünceli: bir an durur.)"),
        ("çok kelimeli etiket", "(Sahne notu: ışıklar söner.)"),
        ("boşluklu etiket", "(  Sahne  :  kapı açılır.  )"),
        ("iç noktalama", "(Sahne: kapı açılır...!)"),
    ):
        both(f"silinir: {name}", text, "")

    for punct in (".", "!", "?", "...", "…", " ?!", "..."):
        both(f"sonda noktalama {punct!r}", f"(Sahne: kapı açılır){punct}", "")
    both("sonda boşluklu noktalama", "(Sahne: kapı açılır) .", "")


def test_fish_tags_before_aside() -> None:
    for name, text in (
        ("whisper", "[whisper] (Sahne: kapıyı açar.)"),
        ("laugh + soft tone", "[laugh] [soft tone] (Kamera: yaklaş.)"),
        ("Türkçe alias", "[fısıldıyor] (Sahne: kapı açılır.)"),
        ("bilinmeyen etiket", "[bilinmeyen] (Sahne: kapı açılır.)"),
        ("kontrol etiketi", "[anim: dans] (Sahne: kapı açılır.)"),
        ("noktalama + fish", "[laugh] (Gülümser: Merhaba.)!"),
    ):
        both(f"fish etiketli aside silinir: {name}", text, "")


def test_preserved_natural_and_mixed() -> None:
    for name, text in (
        ("doğal parantezli soru", "Merhaba (nasılsın?) diye sordu."),
        ("doğal parantezli cümle", "(Bugün hava çok güzel.)"),
        ("doğal parantezli ara söz", "Bence (aslında) haklısın."),
        ("doğal parantezli zaman", "Bunu (bir gün) hatırlayacağım."),
        ("karışık düzyazı", "Merhaba. (Sahne: kapı açılır.) Devam ediyorum."),
        ("gömülü etiketli aside", "Ona (Gülümser: Merhaba) dedim."),
        ("baştaki gömülü aside", "(Sahne: kapı açılır) ve konuşma devam eder."),
        ("parantezli doğal ünlem", "Bence (gerçekten!) haklısın."),
    ):
        both(f"korunur: {name}", text, text)

    for name, text in (
        ("saat", "(5:30)"),
        ("sıfırlı saat", "(03:15)"),
        ("oran", "(16:9)"),
        ("saniyeli saat", "(12:30:45)"),
        ("düz saat", "Saat 5:30 oldu."),
        ("düz oran", "Oran 16:9."),
        ("düz tarih", "Tarih 2026-12-24."),
        ("parantezsiz etiket", "Label: text"),
        ("parantezsiz sahne", "Sahne: kapı açılır."),
        ("parantezsiz kolon cümlesi", "Sunu söyleyeyim: iyiyim."),
        ("parantezsiz sonuç", "Sonuç: her şey yolunda."),
        ("noktalama korunur", "Merhaba, Eray! Bugün nasılsın?"),
        ("natural paren noktalama", "Merhaba (dostum)."),
    ):
        both(f"korunur: {name}", text, text)


def test_preserved_structure_and_controls() -> None:
    for name, text in (
        ("kapanmamış parantez", "(Sahne: kapı açılır"),
        ("açılmamış parantez", "Sahne: kapı açılır)"),
        ("fazla kapanan parantez", "(Sahne: kapı açılır))"),
        ("iç içe dış parantez", "((Sahne: kapı açılır))"),
        ("içeride iç içe parantez", "(Sahne: kapı (iç not) açılır.)"),
        ("iki ayrı grup", "(Sahne: kapı açılır) (Kamera: yaklaş)"),
        ("boş içerik", "(Sahne:)"),
        ("boşluklu içerik", "(Sahne: )"),
        ("rakamlı etiket", "(Sahne2: kapı açılır.)"),
        ("uzun etiket", "(Bu çok uzun ve gereksiz bir sahne notu etiketi: kapı açılır.)"),
        ("noktalı etiket", "(Sahne-1: kapı açılır.)"),
    ):
        both(f"yapısal olarak korunur: {name}", text, text)

    for name, text in (
        ("anim kontrolü", "[anim: dans] Merhaba"),
        ("ifade kontrolü", "Evet bakıyorum. [tavir: gecistirme]"),
        ("bilinmeyen etiket", "[bilinmeyen] merhaba"),
        ("markdown bağlantı", "[bağlantı](https://x.y) bak"),
    ):
        expected = "Merhaba" if name == "anim kontrolü" else (
            "Evet bakıyorum." if name == "ifade kontrolü" else (
                "merhaba" if name == "bilinmeyen etiket" else "bağlantı bak"
            )
        )
        both(f"mevcut temizlik: {name}", text, expected)

    both("SESSIZ boş", "[SESSIZ]", "")
    check("fish açık: laugh korunur", clean_text_for_speech("[laugh] Harika!", True) == "[laugh] Harika!")
    check("fish kapalı: laugh silinir", clean_text_for_speech("[laugh] Harika!", False) == "Harika!")
    check("fish açık: whisper korunur", clean_text_for_speech("[whisper] Gel buraya", True) == "[whisper] Gel buraya")
    check("fish kapalı: whisper silinir", clean_text_for_speech("[whisper] Gel buraya", False) == "Gel buraya")
    check("fish açık: pause + sigh korunur",
          clean_text_for_speech("Merhaba [pause] ben [sigh] buradayım", True) == "Merhaba [pause] ben [sigh] buradayım")
    check("fish kapalı: pause + sigh silinir",
          clean_text_for_speech("Merhaba [pause] ben [sigh] buradayım", False) == "Merhaba ben buradayım")


def main() -> int:
    for fn in (test_removed_in_both_modes, test_fish_tags_before_aside,
               test_preserved_natural_and_mixed, test_preserved_structure_and_controls):
        print(fn.__name__)
        fn()
    print(f"\n{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all ok'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
