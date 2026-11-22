"""A3a — sözün kararı Anlama'dan (ADR-043; plan §6C).

Eskiden sesli söz modele varmadan kelime kapılarından geçiyordu (EXIT/SLEEP alt dizesi, BARE_STOP, "tamam" yutucu, hitap
kalıbı, beden komutu kalıbı, veto, hızlı refleks; görev sürerken PAUSE/RESUME/STOP/is_command). Artık karar anlamdan:
kime söylendi, cevap bekliyor mu, uyku/kapanma/durdurma, hızlı iş. Bu test karar mantığını ve bağlantıyı sınar; anlamanın
kalitesi `tools/understand_eval.py --live` ile gerçek modelde ölçülür.
"""
import contextlib
import json
import os
import sys
import tempfile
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


@contextlib.contextmanager
def sakin_ruh_hali():
    """Gerçek `data/mood.json`'dan yalıt (C3 Task 4): hızlı işin kararı öfkeli Lucy'nin ret teklifine bağlı
    (`soul/veto_gate.offer`); bu testler sakin Lucy'nin kararını sınar."""
    from soul import mood

    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH)
    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="turn_mood_")) / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    try:
        mood.reset()
        yield
        mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old


def A(**over):
    from core.understanding import schema as S

    base = {"kime": "lucy", "anlam": "test", "guven": 0.9, "cevap_gerekir": True}
    base.update(over)
    return S.parse(json.dumps(base, ensure_ascii=False))


def schema_v2():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 2, "şema sürümü arttı")
    a = A(hizli_eylem=[{"ad": "beden", "nesne": "dance"}, {"ad": "uygulama_ac", "nesne": "spotify"}])
    check(a and [h.ad for h in a.hizli_eylem] == ["beden", "uygulama_ac"], f"hızlı işler okunur: {a}")
    check(A(hizli_eylem=[{"ad": "bilgisayari_bicimlendir"}]) is None, "Lucy'nin listesinde olmayan iş kabul edilmez")
    check(A(hizli_eylem=[{"ad": "beden", "nesne": "uç"}]) is None, "katalogda olmayan beden hareketi kabul edilmez")
    check(A(durum_degisikligi=[{"tur": "programi_kapat"}]) is not None, "kapanma bir durum değişikliği türü")
    from core.understanding.schema import parse
    check(parse(json.dumps({"kime": "lucy", "anlam": "x", "guven": 0.9})).cevap_gerekir is True,
          "cevap_gerekir yoksa varsayılan: cevap ver (güvenli)")


def decide_turn():
    from core.understanding.turn import decide_turn as D

    check(D(None) == "cevap", "anlama yoksa beyin kendisi anlar (kelime yedeği yok)")
    check(D(A(kime="baska")) == "yok_say", "başkasına söylenen sözle tur açılmaz")
    check(D(A(kime="baska", guven=0.4)) == "cevap", "emin değilse yok saymaz (cevap verir)")
    check(D(A(cevap_gerekir=False)) == "geri_bildirim", "'hı hı' gibi geri bildirimde tur açılmaz")
    check(D(A(cevap_gerekir=False, hedefler=[{"eylem": "aç"}])) == "cevap", "hedef varsa geri bildirim sayılmaz")
    check(D(A(durum_degisikligi=[{"tur": "uyu"}])) == "uyu", "uyku isteği")
    check(D(A(durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.95)) == "kapan", "kapanma isteği (yüksek güven)")
    check(D(A(durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.7)) == "cevap",
          "kapanma için güven yetmezse kapanmaz, Lucy konuşur (yanlış kapanma yok)")
    check(D(A(durum_degisikligi=[{"tur": "devam_et"}])) == "devam", "kesilen cevaba devam isteği")
    check(D(A(hizli_eylem=[{"ad": "medya_sonraki"}])) == "hizli", "tek hızlı iş → beyin turu gerekmez")
    check(D(A(hizli_eylem=[{"ad": "medya_sonraki"}], hedefler=[{"eylem": "araştır"}])) == "cevap",
          "hızlı iş + başka hedef → tam tur (iş yarım kalmaz)")


def decide_interruption():
    from core.understanding.turn import decide_interruption as I

    check(I(A(durum_degisikligi=[{"tur": "durdur"}]), False) == "durdur", "durdurma")
    check(I(A(durum_degisikligi=[{"tur": "beklet"}]), False) == "duraklat", "bekletme")
    check(I(A(durum_degisikligi=[{"tur": "devam_et"}]), True) == "devam", "duraklatılmışken devam")
    check(I(A(kime="baska"), False) == "surdur", "başkasına söylenen söz işi kesmez")
    check(I(A(cevap_gerekir=False), False) == "surdur", "geri bildirim işi kesmez")
    # CT1 B5 (ADR-049): yeni hedef süren işi iptal etmez — eklenir ("ekle"; eskiden "yeni_istek" işi öldürüyordu).
    check(I(A(hedefler=[{"eylem": "kapat", "nesne": "video"}]), False) == "ekle", "yeni istek süren işe eklenir")
    # Ölçüm 2026-11-19 23:02: model "Spotify'ı aç"ı hem hızlı işe hem hedefe yazdı → gereksiz tam tur.
    from core.understanding.turn import decide_turn as D
    dup = dict(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "spotify"}],
               hedefler=[{"eylem": "aç", "nesne": "Spotify", "yetenek": "uygulama"}])
    check(D(A(**dup)) == "hizli" and I(A(**dup), False) == "hizli", "hızlı işi tekrarlayan hedef tam tur açmaz")
    more = dict(dup, hedefler=dup["hedefler"] + [{"eylem": "söyle", "nesne": "hava durumu", "yetenek": "web"}])
    check(D(A(**more)) == "cevap" and I(A(**more), False) == "ekle", "hızlı iş + başka hedef = tam tur (CT1: eklenir)")
    # Ölçüm 2026-11-19 22:59: "onu bırak, YouTube'u aç" → durdur + hedef; yeni istek kayboluyordu.
    check(I(A(durum_degisikligi=[{"tur": "durdur"}], hedefler=[{"eylem": "aç", "nesne": "YouTube"}]), False)
          == "yeni_istek", "durdur + yeni hedef → eski iş bırakılır, yeni istek yapılır")
    check(I(A(anlam="ne durumda diye soruyor"), False) == "durum", "hedefsiz soru → durum cevabı")
    # Hata avı B7 (2026-11-20): anlaşılamayan söz ("hı hı", arka plan sesi) süren işi kesmez → durum cevabı.
    check(I(None, False) == "durum", "anlaşılamazsa iş sürer, Lucy durumu söyler (anlaşılamayan sözde iş yapılmaz)")


def quick_actions_run_verified():
    from core.understanding import turn as T

    calls = []
    with patch("tools.local.media_control", side_effect=lambda a: calls.append(("medya", a)) or "Sonraki parça."), \
         patch.object(T, "_quick_app", lambda n: True), \
         patch("tools.local.open_target", side_effect=lambda t: calls.append(("ac", t)) or "Uygulama başlatıldı: spotify"), \
         patch("jarvis_bridge.send_action", side_effect=lambda i, p=None, source="": calls.append(("beden", i))):
        done = T.run_quick(A(hizli_eylem=[{"ad": "medya_sonraki"}, {"ad": "uygulama_ac", "nesne": "Spotify"},
                                         {"ad": "beden", "nesne": "dance"}]))
    check(("medya", "next") in calls and ("ac", "Spotify") in calls and ("beden", "dance") in calls, f"işler yapılır: {calls}")
    check(len(done) == 3 and all(d["ok"] for d in done), f"sonuçlar doğrulanmış kaydedilir: {done}")
    with patch.object(T, "_quick_app", lambda n: True), \
            patch("tools.local.open_target", side_effect=lambda t: "AÇMA HATASI: bulunamadı"):
        done = T.run_quick(A(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "spotify"}]))
    check(done and not done[0]["ok"], "başarısız iş 'yaptım' sayılmaz")
    with patch("tools.local.open_target", side_effect=AssertionError("çağrılmamalı")):
        done = T.run_quick(A(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "C:/Windows/System32/cmd.exe"}]))
    check(done and not done[0]["ok"] and T.TAM_TUR_NOTU in done[0]["sonuc"],
          "yol hızlı yoldan açılmaz; ses döngüsü tam tura düşer (beyin + kırmızı çizgi)")


def voice_loop_has_no_keyword_gates():
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_voice_mode"):]
    for gate in ("EXIT_PHRASES", "SLEEP_PHRASES", "BARE_STOP_RE.match", "reason_not_for_jarvis(", "dispatch_action(",
                 "try_fast_reflex(", "_veto_check(", "PAUSE_RE.search", "RESUME_RE.search", "STOP_RE.search",
                 "is_command(", "is_ack("):
        check(gate not in body, f"sesli döngüde kelime kapısı kalmadı: {gate}")
    check("decide_turn(" in body and "_understand_interruption(" in body and "run_quick(" in body,
          "sesli döngü kararını Anlama'dan alır (araya giren söz: yazılı modla ortak _understand_interruption)")
    tc = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")   # Task 0: anlama kapısı kendi modülünde
    check("decide_interruption(" in tc[tc.index("def _understand_interruption"):], "ortak yardımcı Anlama kararı")


def main():
    schema_v2()
    with sakin_ruh_hali():
        decide_turn()
        decide_interruption()
    quick_actions_run_verified()
    voice_loop_has_no_keyword_gates()
    print(f"ANLAMA TUR KARARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
