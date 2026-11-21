"""C3 "Duygu" Task 4 — öfkeyle ret Lucy'nin kararıdır; korunan işler asla (tasarım §2, K2, K3; ADR-043/044).

- Bayrak `canlilik.v1` açık: `soul/veto_gate.offer` yalnız "bu isteği reddetmek senin elinde" teklifini verir; karar
  brain turunda modelindir (`[ret: …]`). Korunan iş ayrımı YAPISALDIR (her `durum_degisikligi`, `REDDEDILEBILIR` dışı
  yetenek aileleri, hızlı işin ailesi, Anlama `ciddi`); kelime yolu (`_CRITICAL_RE`, `_CMD_RE`, `classify`) yoktur.
- Teklif varsa hızlı iş beklemez: karar tam beyne gider (`decide_turn` → "cevap").
- `[ret: …]` irade etiketlerinin tek temizlik kuralına katılır (`will.IRADE_ETIKETLERI`): ses, panel, jest ayıklayıcı,
  tekrar koruması hiçbirinde görünmez.
- Etiket yalnız araç çağrılmayan turda kayda geçer: veto kaydı + öfkenin `ofke.ret_bosalma` kadarı boşalır + neden
  kaydı + `affect.changed` (kind="refusal"). Sayaç yok: üst üste ret kodla engellenmez.
- Bayrak kapalı: `check` / `tone_mode` / `classify` / 1 kerelik veto / barışınca iade birebir bugünkü gibi.
Ağ yok; sahte saat; gerçek `data/mood.json` / `data/lucy_state.json`a dokunulmaz.
"""
import contextlib
import inspect
import os
import re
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="veto_will_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
except ImportError:
    pass

PASS = 0
BASE = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def ortam(seed: str = "ret", flag: bool = True):
    """Geçici mood / lucy_state, sahte saat, tohumlu günlük kayma, bayrak."""
    from core import state_manager as sm
    from core.mind import urges
    from soul import mood

    old_flag = os.environ.get("JARVIS_CANLILIK_V1")
    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH, sm.STATE_PATH, sm._STATE)
    clock = [BASE]
    mood.flush()
    os.environ["JARVIS_CANLILIK_V1"] = "1" if flag else "0"
    urges.set_seed_for_tests(seed)
    try:
        with patch.object(time, "time", lambda: clock[0]):
            mood.MOOD_PATH = TMP / f"mood_{seed}_{int(flag)}.json"
            mood._STATE = None
            mood._STATE_PATH = None
            sm.STATE_PATH = TMP / f"lucy_state_{seed}_{int(flag)}.json"
            sm._STATE = None
            mood.reset()
            sm.reset()
            yield mood, sm, clock
            mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH, sm.STATE_PATH, sm._STATE = old
        urges.set_seed_for_tests(None)
        if old_flag is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old_flag


def _anlam(yetenekler=("medya",), hizli=(), durum=(), ciddi=False, kime="lucy", anlam="sonraki şarkıya geç"):
    from core.understanding.schema import Anlam, DurumDegisikligi, Hedef, HizliEylem

    return Anlam(kime=kime, anlam=anlam, guven=0.9,
                 hedefler=tuple(Hedef(eylem="yap", nesne="şey", yetenek=y) for y in yetenekler),
                 hizli_eylem=tuple(HizliEylem(ad=a, nesne=n) for a, n in hizli),
                 durum_degisikligi=tuple(DurumDegisikligi(tur=t) for t in durum), ciddi=ciddi)


def _anger(mood) -> float:
    return float(mood._load()["axes"]["anger"])


# ---------------------------------------------------------------- teklif
def sakin_teklif_yok():
    from soul import veto_gate as V

    with ortam("sakin") as (mood, _sm, _c):
        mood.set_axes(anger=0.1)
        check(V.offer(_anlam()) is None, "sakin: teklif yok")
        check(V.prompt_line(_anlam()) == "", "sakin: istem satırı yok")
        mood.set_axes(anger=0.3)   # "hafif" his bandı: belirgin değil
        check(V.offer(_anlam()) is None, "hafif öfke: teklif yok")
        check(V.offer(_anlam(), axes={"anger": 0.1}) is None, "verilen eksenlerle de sakin: teklif yok")


def ofkeli_teklif():
    from core import config
    from soul import veto_gate as V

    with ortam("ofkeli") as (mood, _sm, _c):
        mood.set_axes(anger=0.8)
        for y in ("medya", "video", "uygulama"):
            a = _anlam((y,))
            o = V.offer(a)
            check(o is not None and o["istek"] == a.anlam[:120], f"yoğun öfke + {y}: teklif {o}")
            check(o["ofke"] == "yoğun öfke", f"his sözü bant adıyla: {o}")
        for y in V.REDDEDILEBILIR:
            check(V.offer(_anlam((y,))) is not None, f"reddedilebilir aile: {y}")
        check(V.offer(_anlam((), hizli=(("medya_sonraki", ""),))) is not None, "hızlı medya işi reddedilebilir")
        check(V.offer(_anlam((), hizli=(("uygulama_ac", "spotify"),))) is not None, "hızlı uygulama reddedilebilir")
        check(V.offer(_anlam(anlam="x" * 300))["istek"] == "x" * 120, "istek 120 karakter")
        check(V.offer(_anlam(kime="baska")) is None, "söz Lucy'ye değil: teklif yok")
        check(V.offer(_anlam(())) is None, "iş yok: teklif yok")
        mood.set_axes(anger=0.5)
        check((V.offer(_anlam()) or {}).get("ofke") == "belirgin öfke", "belirgin bant da teklif")
        line = V.prompt_line(_anlam())
        check(line, "istem satırı var")
        check(not re.search(r"\d", line), f"istem satırı rakam içermez: {line}")
        check("[ret:" in line and "inat etme" in line and "araç çağırma" in line, f"karar Lucy'nin: {line}")
        check("sonraki şarkıya geç" in line and "belirgin öfke" in line, "istek ve his satırda")
        check("durdurmak" in line and "susturmak" in line and "kapatmak" in line and "reddetme" in line,
              f"I-1: durdurma / susturma / kapatma isteği reddedilmez koşulu satırda: {line}")
        check("ÖN SONUÇ" in line and "değiştirmez" in line,
              f"I-2: sonradan gelen ön arama sonucu kararın Lucy'de olduğunu değiştirmez: {line}")
        check(len(line) <= int(config.get("prompt.section_cap_chars")), "bölüm sınırını aşmaz")
        check(V.offer(_anlam(), axes={"anger": 0.9})["ofke"] == "yoğun öfke", "verilen eksenler kullanılır")


def korunanlar_hic():
    from core.understanding.capabilities import HIZLI_AILE
    from core.understanding.schema import DURUM_TURLERI, HIZLI_EYLEMLER, YETENEKLER
    from core.understanding.turn import decide_interruption, decide_turn
    from soul import veto_gate as V

    check(set(V.REDDEDILEBILIR) | set(V.KORUNAN_YETENEKLER) == set(YETENEKLER), "her aile ya korunan ya reddedilebilir")
    check(not set(V.REDDEDILEBILIR) & set(V.KORUNAN_YETENEKLER), "kesişim yok")
    check(set(V.KORUNAN_YETENEKLER) == {"sistem", "silme", "unutma", "geri_getirme", "is_yonetimi", "zamanlama",
                                        "dosya", "bellek", "arka_plan", "diger"}, "korunan liste (K2)")
    with ortam("korunan") as (mood, _sm, _c):
        mood.set_axes(anger=0.98)
        check(mood.is_furious(), "yoğun öfke")
        for tur in DURUM_TURLERI:
            check(V.offer(_anlam(durum=(tur,))) is None, f"durum değişikliği + medya: {tur}")
            check(V.offer(_anlam((), hizli=(("medya_sonraki", ""),), durum=(tur,))) is None, f"durum + hızlı: {tur}")
            check(V.prompt_line(_anlam(durum=(tur,))) == "", f"istem satırı yok: {tur}")
        for y in V.KORUNAN_YETENEKLER:
            check(V.offer(_anlam((y,))) is None, f"korunan yetenek: {y}")
            check(V.offer(_anlam(("medya", y))) is None, f"karışık (medya + {y}): teklif yok")
        for ad in HIZLI_EYLEMLER:
            if HIZLI_AILE.get(ad) not in V.REDDEDILEBILIR:
                check(V.offer(_anlam((), hizli=((ad, "dance" if ad == "beden" else ""),))) is None,
                      f"ailesi reddedilebilir olmayan hızlı iş: {ad}")
        # I-1: reddedilebilir ailedeki durdurma / kısma hızlı işi yapısal olarak korunur ("dur / sus" öfkede de çalışır)
        for ad in ("medya_oynat_duraklat", "ses_kis"):
            check(ad in V.KORUNAN_HIZLI, f"korunan hızlı iş: {ad}")
            check(V.offer(_anlam((), hizli=((ad, ""),))) is None, f"öfkede {ad}: teklif yok")
            check(V.offer(_anlam(("medya",), hizli=((ad, ""),))) is None, f"medya hedefi + {ad}: teklif yok")
            check(V.offer(_anlam((), hizli=(("medya_sonraki", ""), (ad, "")))) is None, f"karışık hızlı + {ad}")
        for ad in ("ses_ac", "medya_sonraki", "medya_onceki"):
            check(V.offer(_anlam((), hizli=((ad, ""),))) is not None, f"öfkede {ad}: teklif var (reddedilebilir)")
        check(V.offer(_anlam(ciddi=True)) is None, "Anlama ciddi: teklif yok")
        check(V.offer(_anlam(("medya",), hizli=(("medya_sonraki", ""),), ciddi=True)) is None, "ciddi + hızlı")
        # "sus / dur / uyu / programı kapat" öfkede de aynen çalışır
        check(decide_turn(_anlam((), durum=("programi_kapat",))) == "kapan", "programı kapat öfkede de kapanır")
        check(decide_turn(_anlam((), durum=("uyu",))) == "uyu", "uyu öfkede de uyur")
        check(decide_interruption(_anlam((), durum=("durdur",)), False, "is1") == "durdur", "dur öfkede de durdurur")
        check(decide_interruption(_anlam((), durum=("beklet",)), False, "is1") == "duraklat", "beklet öfkede de")


def hizli_beyne():
    from core.understanding.capabilities import plan_for
    from core.understanding.turn import decide_interruption, decide_turn

    a = _anlam(("medya",), hizli=(("medya_sonraki", ""),))
    with ortam("hizli") as (mood, _sm, _c):
        mood.set_axes(anger=0.1)
        check(decide_turn(a) == "hizli", "teklif yokken hızlı iş")
        check(decide_interruption(a, False, "") == "hizli", "araya girişte de hızlı")
        mood.set_axes(anger=0.85)
        check(decide_turn(a) == "cevap", "teklif varken karar tam beyne gider")
        check(decide_interruption(a, False, "") == "yeni_istek", "konuşurken araya giren hızlı iş beyne gider")
        check(decide_interruption(a, False, "is1") == "hizli", "süren iş varken iş kesilmez: hızlı yol")
        p = plan_for(a)
        check(p is not None and p.lane == "tool" and "medya" in p.families, f"beyin turunda medya aracı açık: {p}")
        check(decide_turn(_anlam((), hizli=(("beden", "dance"),))) == "hizli", "korunan hızlı iş beklemez")
    with ortam("hizli_kapali", flag=False) as (mood, _sm, _c):
        mood.set_axes(anger=0.95)
        check(decide_turn(a) == "hizli", "bayrak kapalı: hızlı iş aynen")


# ---------------------------------------------------------------- etiket temizliği
def _chunks(text):
    for piece in text.split(" "):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece + " "))])


def _spoken_through_pipeline(text):
    from core.brain import Jarvis
    from core.turn.speech import _wrap_directives
    from voice.speaker import clean_text_for_speech

    heard = []
    wrapped = _wrap_directives(lambda s: heard.append(clean_text_for_speech(s)))
    fake = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: _chunks(text)))))
    with patch("jarvis_bridge.set_emotion", lambda *a, **k: None):
        raw = Jarvis._stream_completion(fake, [], wrapped, None)
    return " ".join(h for h in heard if h), raw


def etiket_temizligi():
    from core.lucy_presence import parse_directives
    from core.mind import repeat_guard, will
    from core.turn.lane import tags_only
    from core.turn.speech import split_will_tags
    from voice.speaker import clean_text_for_speech

    check("ret" in will.IRADE_ETIKETLERI, "ret irade etiketlerinin tek listesinde")
    samples = ("Hayır, şimdi açmam. [ret: canım istemiyor]", "Hayır. [ret: canım istemiyor",
               "Açmam işte! [RET : canım istemiyor. Hiç!]")
    for s in samples:
        outs = {
            "will.strip_tags": will.strip_tags(s),
            "split_will_tags": split_will_tags(s)[0],
            "parse_directives": parse_directives(s)[0],
            "repeat_guard.strip_tags": repeat_guard.strip_tags(s),
            "clean_text_for_speech": clean_text_for_speech(s),
            "clean_text_for_speech(fish)": clean_text_for_speech(s, fish_tags=True),
        }
        for where, out in outs.items():
            low = out.casefold()
            check("ret" not in low.replace("hayır", "").split() and "[ret" not in low and "canım istemiyor" not in low,
                  f"{where}: etiket görünmez: {out!r}")
            check(out.strip(), f"{where}: etiketten önceki söz kalır: {out!r}")
        said, raw = _spoken_through_pipeline(s)
        check("canım" not in said.casefold() and "ret" not in said.casefold().split(), f"akışta okunmaz: {said!r}")
        check(said.strip(), f"akışta etiketten önceki söz okunur: {said!r}")
        check("[" in raw, "ham cevap etiketi taşır (note_reply için)")
    check(tags_only("[ret: canım istemiyor]"), "yalnız ret etiketi = boş söz")
    g = repeat_guard.RepeatGuard()
    g.remember("Hayır, şimdi açmam. [ret: canım istemiyor]")
    check(all("ret" not in x and "canım" not in x for x in g.recent()), f"tekrar korumasında görünmez: {g.recent()}")


# ---------------------------------------------------------------- kayıt
def arac_cagrildiysa():
    from core.turn.speech import remember_reply
    from soul import veto_gate as V

    with ortam("arac") as (mood, sm, _c):
        mood.set_axes(anger=0.8)
        a0 = _anger(mood)
        check(V.note_reply("Peki, açtım. [ret: canım istemiyor]", acted=True) == "", "araç çağrıldı: kayıt yok")
        remember_reply("", raw="Açtım işte. [ret: canım istemiyor]", acted=True)
        check(sm.get()["veto"]["used"] is False, "veto kaydı yazılmadı")
        check(_anger(mood) == a0, "öfke aynı")
        check(not any(a.get("kind") == "refusal" for a in mood._load().get("appraisals") or []), "neden kaydı yok")


def ret_kaydi():
    from core import bus
    from core.mind import urges
    from core.turn.speech import remember_reply
    from soul.affect.snapshot import build

    with ortam("kayit") as (mood, sm, _c):
        mood.set_axes(anger=0.8)
        a0 = _anger(mood)
        k = float(urges.params()["ofke"]["ret_bosalma"])
        got, free = [], []

        def _try_lock(res):
            ok = mood._LOCK.acquire(timeout=0.5)
            if ok:
                mood._LOCK.release()   # RLock: sahibi olan iş parçacığı bırakır
            res.append(ok)

        def _on(**p):
            got.append(p)
            res = []
            th = threading.Thread(target=_try_lock, args=(res,))
            th.start()
            th.join()
            free.append(bool(res and res[0]))

        bus.subscribe(bus.AFFECT_CHANGED, _on, module="veto_will_test")
        try:
            remember_reply("", raw="Hayır, açmayacağım. [ret: canım istemiyor]", acted=False)
        finally:
            bus.unsubscribe(bus.AFFECT_CHANGED, _on)
        v = sm.get()["veto"]
        check(v["used"] is True and v["reason"] == "canım istemiyor", f"veto kaydı yazıldı: {v}")
        check(abs(float(v["anger_at"]) - a0) < 1e-9, "kayıttaki öfke ret anının öfkesi")
        check(abs(_anger(mood) - a0 * (1.0 - k)) < 1e-6, f"öfke (1 − ret_bosalma) oranında düşer: {_anger(mood)}")
        block = build().prompt_block()
        check("öfkeyle reddettin: «canım istemiyor»" in block, f"neden kaydı duygu bloğunda: {block}")
        ref = [p for p in got if p.get("kind") == "refusal"]
        check(ref and "öfkeyle reddettin" in str(ref[0].get("cause")), f"affect.changed kind=refusal: {got}")
        check(free and all(free), "olay mood kilidi bırakıldıktan sonra yayınlanır")
        causes = [str(a.get("cause")) for a in mood._load().get("appraisals") or [] if a.get("kind") == "refusal"]
        check(causes and not re.search(r"\d", causes[-1]), f"neden metni rakamsız: {causes}")


def sayac_yok():
    from soul import veto_gate as V

    with ortam("sayac") as (mood, _sm, _c):
        mood.set_axes(anger=0.95)
        check(V.offer(_anlam()) is not None, "ilk teklif")
        V.note_reply("Hayır. [ret: istemiyorum]", acted=False)
        a1 = _anger(mood)
        check(a1 < 0.95, "ilk ret öfkeyi boşaltır")
        check(V.offer(_anlam()) is not None, "ikinci teklif de oluşabilir (sayaç yok; karar modelin)")
        V.note_reply("Yine hayır. [ret: yine istemiyorum]", acted=False)
        a2 = _anger(mood)
        check(a2 < a1, f"ikinci retten sonra öfke yine azalır: {a1} -> {a2}")
        check(V.note_reply("Peki peki, açıyorum.", acted=False) == "", "etiketsiz cevap ret değildir")


def satir_toplam():
    """M-1: `prompt_line` brain turuna istisna sızdırmaz (duygu / anlam / katalog okunamazsa "")."""
    from soul import veto_gate as V

    with ortam("toplam") as (mood, _sm, _c):
        mood.set_axes(anger=0.9)
        check(V.prompt_line(_anlam()), "ön koşul: teklif satırı var")
        with patch.object(V._mood, "emotion_axes", side_effect=OSError("mood.json okunamadı")):
            check(V.prompt_line(_anlam()) == "", "duygu okunamazsa satır yok")
        with patch.object(V._mood, "_canlilik", side_effect=ValueError("bozuk ayar")):
            check(V.prompt_line(_anlam()) == "", "bayrak okunamazsa satır yok")
        bozuk = SimpleNamespace(kime="lucy", anlam="x", hedefler=(), hizli_eylem=object(), ciddi=False,
                                durum_degisikligi=())
        check(V.prompt_line(bozuk) == "", "bozuk anlam (yinelenemez hızlı iş) satır yok")
        bozuk2 = SimpleNamespace(kime="lucy", anlam="x", hedefler=(SimpleNamespace(yetenek="medya"),),
                                 hizli_eylem=(), ciddi=False, durum_degisikligi=5)
        check(V.prompt_line(bozuk2) == "", "bozuk durum alanı satır yok")
        with patch.dict(sys.modules, {"core.understanding.capabilities": None}):
            check(V.prompt_line(_anlam((), hizli=(("medya_sonraki", ""),))) == "", "katalog yüklenemezse satır yok")


def kelime_yolu_yok():
    from soul import veto_gate as V

    for fn in (V.offer, V.prompt_line, V.note_reply, V._protected):
        src = inspect.getsource(fn)
        bad = [t for t in ("_CRITICAL_RE", "_CMD_RE", "_SHORT_OK", "apology_quality", "classify(", "is_critical(")
               if t in src]
        check(not bad, f"{fn.__name__}: kelime yolu yok: {bad}")


def bayrak_kapali():
    from soul import repair_loop
    from soul import veto_gate as V

    with ortam("kapali", flag=False) as (mood, sm, _c):
        mood.set_axes(anger=0.9)
        check(V.offer(_anlam()) is None and V.prompt_line(_anlam()) == "", "bayrak kapalı: teklif yok")
        a0 = _anger(mood)
        check(V.note_reply("Hayır. [ret: istemiyorum]", acted=False) == "", "bayrak kapalı: etiket okunmaz")
        check(sm.get()["veto"]["used"] is False and _anger(mood) == a0, "bayrak kapalı: kayıt yok, öfke aynı")
        mood.note_refusal("x")
        check(_anger(mood) == a0, "bayrak kapalı: note_refusal etkisiz")
        # veto_gate_test beklentileri aynen: 1 kerelik veto, kritik asla, barışınca iade
        g = V.check("spotify aç")
        check(g["allowed"] is False and g["mode"] == "veto" and sm.get()["veto"]["used"] is True, f"1 kerelik veto {g}")
        g2 = V.check("spotify aç")
        check(g2["allowed"] is True and g2["mode"] == "grudging", "ikinci istek söylenerek")
        sm.reset_veto()
        check(V.check("bu dosyayı sil")["critical"] is True and sm.get()["veto"]["used"] is False, "kritik asla")
        check(V.tone_mode("müziği aç") == "grudging" and V.classify("spotify aç") == "command", "ton / sınıf aynen")
        sm.mark_veto("x", 0.9)
        mood.set_axes(anger=0.1)
        repair_loop._release_veto()
        check(sm.get()["veto"]["used"] is False, "bayrak kapalı: barışınca hak iadesi")
    with ortam("acik_iade") as (mood, sm, _c):
        sm.mark_veto("x", 0.9)
        mood.set_axes(anger=0.1)
        repair_loop._release_veto()
        check(sm.get()["veto"]["used"] is True, "bayrak açık: iade edilecek hak yok (R3)")


# ---------------------------------------------------------------- I-1: davranış yönergesi ret teklifiyle çelişmez
_KOSULSUZ_YAP = ("yerine getir", "eksiksiz yap", "işi yap", "yapmaktan kaçınma")


def _tutum_hakaret():
    from core.understanding.schema import Tutum

    return [Tutum(tur="hakaret", siddet=0.8)]


def davranis_ret_celismez():
    """Ret teklifi öfke "belirgin" bandında doğar; aynı istemdeki davranış yönergesi (huysuz / kızgın / küs) orada
    koşulsuz "işi yap" demez: keyfi isteği reddetmek yalnız ÖFKEYLE RET satırı varken Lucy'nin kararıdır."""
    from soul import veto_gate as V

    durumlar = (("huysuz", lambda m: m.set_axes(anger=0.5)), ("kizgin", lambda m: m.set_axes(anger=0.8)),
                ("kus", lambda m: m.on_user_message("sen aptalsın", signals=_tutum_hakaret())))
    for ad, kur in durumlar:
        with ortam(f"i1_{ad}") as (mood, _sm, _c):
            kur(mood)
            if ad == "kus":
                check(mood.label() == "sulk", f"{ad}: küs ({mood.label()})")
            else:
                check(V.prompt_line(_anlam()), f"{ad}: aynı öfkede ret teklifi var")
            for metin in (mood.prompt_directives(), mood.prompt_line()):
                bad = [s for s in _KOSULSUZ_YAP if s in metin]
                check(not bad, f"{ad}: bayrak açık yönergede koşulsuz 'işi yap' yok {bad}: {metin}")
                check("ÖFKEYLE RET" in metin and "keyfi" in metin and "söylenerek" in metin,
                      f"{ad}: ret yalnız teklif satırı varken; yoksa söylenerek yapar: {metin}")
                check(not re.search(r"\d", mood.prompt_directives()), f"{ad}: yönergede sayı yok")
    eski = {"huysuz": "PC işlerini söylenerek de olsa yerine getir", "kizgin": "yapmaktan kaçınma; işi yap",
            "kus": "Senden bir PC işi istenirse yine de eksiksiz yap"}
    for ad, kur in durumlar:
        with ortam(f"i1_{ad}", flag=False) as (mood, _sm, _c):
            kur(mood)
            d = mood.prompt_directives()
            check(eski[ad] in d and "ÖFKEYLE RET" not in d, f"bayrak kapalı {ad}: eski yönerge aynen: {d}")


# ---------------------------------------------------------------- iç dünya ve persona
def ic_dunya_parametreleri():
    import yaml

    from core.mind import urges

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    v = raw["ic_dunya"]["ofke"]["ret_bosalma"]
    check(isinstance(v, (int, float)) and 0 < v < 1, "persona: ic_dunya.ofke.ret_bosalma")
    yedek = urges._compute({}, "yedek")
    check(0 < yedek["ofke"]["ret_bosalma"] < 1, "persona okunamazsa tek tip yedek")
    urges.set_seed_for_tests("tohum-a")
    a = urges.params()
    urges.set_seed_for_tests("tohum-b")
    b = urges.params()
    urges.set_seed_for_tests(None)
    check(a["ofke"]["ret_bosalma"] != b["ofke"]["ret_bosalma"], "ret boşalması günlük kayar")
    ya = urges._compute({"gunluk_kayma": 0.15}, "a")
    yb = urges._compute({"gunluk_kayma": 0.15}, "b")
    check(ya["ofke"]["ret_bosalma"] != yb["ofke"]["ret_bosalma"], "yedek de günlük kayar")
    old = urges._compute({"gunluk_kayma": 0.15}, "a")
    check(old["kuslik"] == ya["kuslik"] and old["duygu"] == ya["duygu"], "önceki kayma dizisi aynı")


def persona_irade():
    from soul import persona

    old = os.environ.get("JARVIS_CANLILIK_V1")
    try:
        os.environ["JARVIS_CANLILIK_V1"] = "1"
        on = persona.identity()
        os.environ["JARVIS_CANLILIK_V1"] = "0"
        off = persona.identity()
    finally:
        if old is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old
    check("reddetmek senin kararın" in on and "hiçbir zaman" in on, "bayrak açık: iki cümle istemde")
    check("reddetmek senin kararın" not in off, "bayrak kapalı: istemde yok")
    check("[ret:" not in persona.irade(), "etiket sözleşmesi yalnız teklif satırında (dinamik)")


def brain_satiri():
    """brain: dinamik ret satırı (anlam kutusu hazırsa) + araç bayrağı (ön arama Lucy'nin işi değildir)."""
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("veto_gate.prompt_line(" in src, "dinamik blokta ret satırı")
    check(src.count("acted=") >= 2, "remember_reply çağrılarına araç bayrağı")
    check(len(src.splitlines()) < 1600, "brain 1600 satır korkuluğu")


if __name__ == "__main__":
    for fn in (sakin_teklif_yok, ofkeli_teklif, korunanlar_hic, hizli_beyne, etiket_temizligi, arac_cagrildiysa,
               ret_kaydi, sayac_yok, satir_toplam, kelime_yolu_yok, bayrak_kapali, ic_dunya_parametreleri, persona_irade,
               brain_satiri, davranis_ret_celismez):
        fn()
        print(f"OK {fn.__name__}")
    print(f"veto_will_test: {PASS} kontrol geçti")
