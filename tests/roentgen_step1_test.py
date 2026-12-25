"""Röntgen Adım 1 (kanama durdurma) sözleşmeleri — docs/archive/plans-2026-11/LUCY_ROENTGEN_2026-11-18.md §4.1.

1. Ruh hali sözlüğü kelime başından eşleşir: "pencereyi kapat" hakaret DEĞİL, "canım sıkıldı" sevgi DEĞİL.
2. Etiket hijyeni: uzun [anim: …] etiketleri geçmişten/özetten/tekrar hafızasından temizlenir.
3. Bilinç bloğu: "tekrar etme" listesi EN YENİ cümlelerle, kurallardan SONRA gelir.
4. Ses kapısı: söylenemeyen cevap sessizce kaybolmaz, ertelenir.
5. İptal cümlesi geçmişe yazılmaz; sohbet şeridi küslük sayacını işler.
6. Duruş: LLM jesti "speech" (istenmediyse); yerde otururken yürüme makineye sorulur; iniş geçişi yayınlanır.
"""
import json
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


# ------------------------------------------------------------------ 1. ruh hali sözlüğü
def test_mood_lexicon():
    from soul import mood

    old = mood.MOOD_PATH
    try:
        def fresh():
            mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_s1_")) / "mood.json"
            return mood.on_user_message("merhaba")

        base = fresh()
        after = mood.on_user_message("pencereyi kapat lütfen")
        check(after["axes"]["anger"] <= base["axes"]["anger"] + 1e-9,
              f"'kapat' hakaret sayılmamalı: {after['axes']['anger']}")
        check(mood._hits("videoyu kapatır mısın", mood._INSULT) == 0, "kapat alt dizesi eşleşmemeli")

        fresh()
        hit = mood.on_user_message("sen aptalsın")
        # C3 Task 1: küslük tur değil, kırgınlıktan doğan `kus` düzeyidir.
        sulked = float((hit.get("kus") or {}).get("duzey") or 0.0) > 0.0
        check(hit["last_trigger"] == "insult" and sulked, "gerçek hakaret ('aptalsın') hâlâ eşleşmeli (ek serbest)")

        fresh()
        before = mood.on_user_message("selam")
        bored = mood.on_user_message("canım sıkıldı ya")
        check(bored["affinity"] == before["affinity"], "'canım sıkıldı' sevgi sözcüğü sayılmamalı")
        loving = mood.on_user_message("canım benim")
        check(loving["affinity"] > bored["affinity"], "'canım benim' sevgi sayılmalı")
        check(mood._hits("şakacı değilim", mood._JOKE) == 1 and mood._hits("başka", mood._JOKE) == 0,
              "kelime başı eşleşme: 'şaka' kelime başında eşleşir, 'başka' içinde eşleşmez")
    finally:
        mood.MOOD_PATH = old


# ------------------------------------------------------------------ 2. etiket hijyeni
LONG_TAG = "[anim: eğil, ifade: utangaç] [pause] Bana mı? [whisper] Peki."


def test_tag_hygiene():
    from core.mind import repeat_guard
    from core import brain, memory_gist

    check(repeat_guard.strip_tags(LONG_TAG) == "Bana mı? Peki.", repeat_guard.strip_tags(LONG_TAG))
    check(repeat_guard.clean("[Arka Plan Özeti] bitti") == "bitti", "özet etiketi temizlenmeli")

    hist = brain._sanitize_history([
        {"role": "user", "content": "[not] kullanıcı metni"},
        {"role": "assistant", "content": LONG_TAG},
        {"role": "assistant", "content": "[anim: eğil, ifade: utangaç]"},
    ])
    check(hist[0]["content"] == "[not] kullanıcı metni", "kullanıcı mesajına dokunulmamalı")
    check(hist[1]["content"] == "Bana mı? Peki.", f"asistan etiketleri temizlenmeli: {hist[1]}")
    check(len(hist) == 2, "yalnız etiketten oluşan asistan satırı düşmeli")

    old = memory_gist.GIST_PATH
    try:
        memory_gist.GIST_PATH = Path(tempfile.mkdtemp(prefix="gist_s1_")) / "g.jsonl"
        memory_gist.GIST_PATH.write_text(json.dumps({"role": "assistant", "text": LONG_TAG}), encoding="utf-8")
        memory_gist.append_turn("assistant", "[anim: dön, ifade: kendinden_emin] Oh, sonunda!")
        snip = memory_gist.snippet()
        check("[anim" not in snip and "[pause]" not in snip and "Oh, sonunda!" in snip, snip)
    finally:
        memory_gist.GIST_PATH = old


# ------------------------------------------------------------------ 3. bilinç bloğu
def test_consciousness_block():
    from core.nervous_system.consciousness import BLOCK_MAX, ConsciousnessSnapshot

    lines = tuple(f"cumle{i:02d} " + "x" * 200 for i in range(20))  # eskiden yeniye (guard.recent sırası)
    snap = ConsciousnessSnapshot(pose="standing", emotion_label="neutral", recent_lines=lines)
    rb = snap.recent_block()
    check(rb.startswith("cumle19") and "cumle10" in rb and "cumle09" not in rb,
          f"en yeni 10 cümle, en yeni önce: {rb[:40]}")
    block = snap.prompt_block()
    check(len(block) <= BLOCK_MAX, f"blok sınırı: {len(block)}")
    check(block.index("- Beden:") < block.index("Son cümlelerin"), "kurallar listeden önce gelmeli")
    _sys, user = snap.inner_voice_context("poke")
    check("cumle19" in user and "cumle00" not in user, "iç ses de en yeni cümleleri görmeli")


# ------------------------------------------------------------------ 4. ses kapısı
class _Speaker:
    def __init__(self, ok):
        self.ok, self.said = ok, []

    def speak(self, text, block=False, interrupt=True):
        self.said.append(text)
        return self.ok


def test_say_defers():
    from mind import bg_events as dl   # Task 0: _say + erteleme kuyruğu dialog_loop'tan ayrıştı

    dl._DEFERRED_SPEECH.clear()
    check(dl._say(_Speaker(True), "merhaba", "test") is True and not dl._DEFERRED_SPEECH, "söylenince ertelenmez")
    check(dl._say(_Speaker(False), "seni duydum", "refleks") is False, "konuşamadı")
    check(dl._DEFERRED_SPEECH == [(["seni duydum"], [])], f"ertelenmeli: {dl._DEFERRED_SPEECH}")
    check(dl._say(_Speaker(False), "   ", "boş") is False and len(dl._DEFERRED_SPEECH) == 1, "boş metin ertelenmez")
    dl._DEFERRED_SPEECH.clear()
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    # ADR-043 A3a (2026-11-19): kelimeyle tetiklenen "eylem onayı" (beden komutu), "veto" ve "refleks" yolları kaldırıldı;
    # yerlerini Anlama kararlı "hızlı iş" ve "devam" aldı — onlar da tek konuşma kapısından geçmeli.
    for where in ("canlı durum", "hızlı iş", "devam", "uyanma", "cevap"):
        check(f'"{where}")' in src, f"{where} yolu _say kapısından geçmeli")


# ------------------------------------------------------------------ 5. iptal + küslük sayacı
def test_brain_reply_paths():
    from core import brain

    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check(src.count("answer = CANCEL_LINE") == 5 and "CANCEL_LINE = _lane.CANCEL_MARK" in src
          and 'answer = "Tamam, işlemi durdurdum."' not in src, "iptal sonucu tek sabitten gelmeli (hazır cümle yok)")
    check("if answer == CANCEL_LINE" in src, "iptal cümlesi geçmişe yazılmamalı")
    start = src.index("answer, draft = _lane.spoken_chat(")   # the chat→tool switch is a helper above the stream now (A9)
    stream = src[start:src.index("_first_resp = None", start)]
    check("_after_lucy_reply(" in stream, "sohbet şeridi küslük sayacını işlemeli")
    check(brain.CANCEL_LINE == "[turn-cancelled]" and " " not in brain.CANCEL_LINE,
          "6c: iptal sonucu bir işaret, Lucy'nin cümlesi değil")


# ------------------------------------------------------------------ 6. duruş
def test_posture():
    from core import posture, bus
    from core.mind import gesture

    # Cümle sarmalayıcısı core/brain.py'den core/turn/speech.py'ye ayrıştırıldı (ADR-038 C, 2026-11-18).
    src = (ROOT / "core" / "turn" / "speech.py").read_text(encoding="utf-8")
    check('src = "user" if why == gesture.WHY_REQUESTED else "speech"' in src, "LLM jesti kaynağı")
    check(gesture.WHY_REQUESTED == "kullanıcı istedi", "gesture nedeni sabiti")

    m = posture.reset_machine()
    check(not posture.gate("sitting", "speech").accepted, "speech alt vücudu değiştiremez")

    # İniş → ayakta geçişi okuma sırasında yayınlanır.
    seen = []
    handler = lambda **kw: seen.append(kw)  # noqa: E731
    bus.subscribe(bus.POSTURE_CHANGED, handler, module="test")
    try:
        posture.gate("landing", "physical")
        seen.clear()
        t = [1000.0]
        m.clock = lambda: t[0]
        m.entered_at = 1000.0
        t[0] += 5
        check(posture.current() == "standing", "iniş sonrası ayakta")
        check(seen and seen[-1].get("old") == "landing" and seen[-1].get("new") == "standing",
              f"landing→standing yayınlanmalı: {seen}")
    finally:
        bus.unsubscribe(bus.POSTURE_CHANGED, handler)

    # Yerde otururken yürüme: önce makineye sorulur.
    from body.bridge import _may_walk

    class Fake:
        def _may_walk(self, cmd):
            return _may_walk(self, cmd)

        def __init__(self):
            self.drawn = []

        def _apply_pose_js(self, pose, tag):
            self.drawn.append(pose)

    posture.reset_machine()
    posture.gate("sitting", "user")
    f = Fake()
    check(f._may_walk({"op": "walk_to", "source": "auto"}) is False and posture.current() == "sitting",
          "otomatik yürüme oturan Lucy'yi kaldırmamalı")
    check(f._may_walk({"op": "walk_to"}) is True and posture.current() == "standing" and f.drawn == ["standing"],
          "kullanıcı yürüme komutu önce kaldırır")
    check(f._may_walk({"op": "walk_dir", "source": "auto"}) is True, "ayaktayken yürüme serbest")
    posture.reset_machine()

    led = (ROOT / "body" / "ledge.py").read_text(encoding="utf-8")
    check('seat = self._set_pose("ledge_sitting")' in led and "if seat is False:" in led,
          "kenara oturma makine kararına uymalı")
    loc = (ROOT / "body" / "locomotion.py").read_text(encoding="utf-8")
    check("int(LANDING_SEC * 1000)" in loc and "singleShot(750" not in loc, "tek iniş saati (kabuk)")
    js = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("const LANDING_MS = 900;" in js and "}, 700);" not in js, "tek iniş saati (JS)")


def main():
    for fn in (test_mood_lexicon, test_tag_hygiene, test_consciousness_block, test_say_defers,
               test_brain_reply_paths, test_posture):
        fn()
    print(f"ROENTGEN ADIM 1 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
