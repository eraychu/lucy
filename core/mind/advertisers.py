"""Y1 yaşam motoru (ADR-058) — fiiller ve yerleşik reklamcılar: hakemin (`core/mind/arbiter`) seçenekleri.

Fiil = gerçek bir yetenek (yürütücüsü kodda olan): `register_fiil(Fiil(...))`. Yeni yetenek = yeni fiil kaydı; sonraki
dilimler (C4/C5/Y2/Adım 5) yalnız `register_fiil` çağırır. Etkinlik = fiil + konu (+ bağlam): katalog verisidir
(`config/persona.yaml` `yasam.etkinlikler` + yansımada edinilenler; `life.view`). Fiili kayıtlı olmayan etkinliğin
seçeneği yoktur (yetenek yoksa sahte meşguliyet yok).

Yerleşik seçenekler: `konus:<kanal>` (olgun söz kanalı başına), `oner`, `hobi:<anahtar>` (katalog), `beden:gez` /
`ic:hatirla` (katalogda karşılığı yoksa yedek), `el:kendi_isi:<istek>` (Adım 4 özerkliğinin olgun adayları), `hic`.

Reklamcılar SALT OKUR (ön-uçuş D10): `Durum` + `will.view/goals`, `life` görünümü (Durum'da), `autonomy.ripe`,
dürtü kanalının nedeni (`urges.snapshot`; dönüş raporu, D11) ve `hatirla` için oturum özetleri (yalnız tetikleyen olay
varken). `next_proposal/open_items/decay` reklamda çağrılmaz. Gerekçe (`neden`) sözleri sayısız durum bildirimidir;
Lucy'nin cümlesi değil, modelin okuyacağı olgudur (ADR-010). Saat, kota, sayaç, bekleme süresi yok (ADR-044); kelime
listesi yok (ADR-043). `core.redline` / `core.task_engine` içe aktarılmaz: el işinin tek yolu `autonomy.start`.
"""
from __future__ import annotations

import math
import random
import threading
from dataclasses import dataclass
from typing import Callable, Iterable

from core.jarvis_log import swallowed as _swallowed
from core.mind import arbiter
from core.mind.arbiter import Bilesen, Durum, Secenek, Secim, Sonuc

_OZET_PENCERE = 6        # mühendislik: hatırlanacak anı için bakılan son oturum özeti sayısı
_OZET_KIRP = 900         # mühendislik: düşünceye tohum olarak verilen özetin uzunluğu
_ISTEK_KIRP = 160        # mühendislik: el işinden doğan isteğin metin uzunluğu
_NOTR = 0.5              # girdisi olmayan ihtiyacın nötr değeri (ne iter ne çeker)

SOZ_NIYET = {"seslenme": "callout", "kiskanclik": "jealousy", "ic_ses": "inner_monologue", "yorum": "watch",
             "anlatim": "narration", "oneri": "proposal"}
HATIRLA_OLAYLARI = frozenset({"etkinlik_degisti", "sohbet_bitti", "bosa_dustu", "sikilma"})
KENDI_ISI_OLAYI = "kendi_isi"   # autonomy.OLGUN_OLAYI ile aynı (olgun kendi işi aklında)

_ISTEK_NEDEN = {
    "seslenme": "Eray'a seslenmek istiyordun",
    "kiskanclik": "içinde bir kıskançlık kıpırdıyordu",
    "ic_ses": "içinden geçen bir şeyi söylemek istedin",
    "yorum": "ekrandakine bir şey demek istedin",
    "anlatim": "ekranda olanı anlatmak istedin",
    "oneri": "içinde Eray'a açmak istediğin bir istek vardı",
    "hareket": "yerinde duramıyordun",
}
_KONUS_IPUCU = {
    "seslenme": "Eray'a seslenmek",
    "kiskanclik": "kıskançlığını söylemek",
    "ic_ses": "içinden geçeni söylemek",
    "yorum": "ekrandakine yorum yapmak",
    "anlatim": "ekranda olanı anlatmak",
}
_ERAY_TR = {
    "oyun": "Eray oyun oynuyordu",
    "görüşme": "Eray görüşmedeydi",
    "izliyor": "Eray bir şey izliyordu",
    "odaklı_iş": "Eray işine odaklanmıştı",
    "geziniyor": "Eray internette geziniyordu",
    "lucy_ile": "Eray seninle konuşuyordu",
    "boşta": "Eray bilgisayarın başında boştaydı",
}
# Katalogdaki duygu eğilimi → duygu otoritesinin ekseni (arayüz eşlemesi; persona'nın Türkçe adları).
_DUYGU_EKSEN = {"oyunbazlik": "playful", "ofke": "anger", "kirginlik": "hurt", "utanma": "flustered"}
_TAKIL_IPUCU = ("İçinden Eray'a sevgiyle takılmak, onunla biraz uğraşmak geçiyor; ne diyeceğin ve söyleyip "
                "söylememek senin kararın.")


@dataclass(frozen=True)
class Fiil:
    ad: str
    tur: str
    tetik: frozenset
    uygun: Callable[[Durum], bool]
    yap: Callable[[Secim], Sonuc]
    bitir: Callable[[Secim], None] | None = None
    surer: bool = False
    bolunebilir: bool = True
    kanal: str = ""   # söz fiilinin konuşma kanalı / beden fiilinin dürtü kanalı (yoksa olay tetikli)
    # Y1.5 sözleşme yaması (C4 `izle`, C5 beden fiilleri): fiilin kendi bileşenleri — `(durum, etkinlik) →
    # Bilesen'ler`, ortak bileşenlerin yanına eklenir (hata o fiilin seçeneğini düşürür). `sessizlik`: "Eray bir
    # süredir sessiz" bileşeni gerekli mi; None → tür varsayılanı (yalnız `ic`).
    bilesenler: Callable[[Durum, object], Iterable[Bilesen]] | None = None
    sessizlik: bool | None = None
    # Y2 T4 (own space): an `el` verb's addition to the work description (`(etkinlik) → metin`, where the work goes and
    # what it is not) and the desire's `kaynak` (structured marker: `alan:eser` / `alan:arsiv` makes `autonomy.start`
    # preset the mission folder inside Lucy's own space). Empty → today's behaviour (`yasam`).
    hedef_eki: Callable[[object], str] | None = None
    kaynak: str = ""


_LOCK = threading.RLock()
_FIILLER: dict[str, Fiil] = {}


def register_fiil(f: Fiil) -> None:
    """Fiil kaydet (aynı adla yeniden kayıt öncekinin yerini alır)."""
    if not isinstance(f, Fiil) or f.tur not in arbiter.TURLER or not callable(f.uygun) or not callable(f.yap):
        raise TypeError("geçersiz fiil")
    with _LOCK:
        _FIILLER[f.ad] = f


def fiiller() -> dict[str, Fiil]:
    with _LOCK:
        return dict(_FIILLER)


# ---------------------------------------------------------------- yardımcılar
def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "yasam", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _x(v: object) -> float:
    """Bileşen girdisi: [0,1]'e kırpılır; sayı değilse ya da sonlu değilse 0."""
    try:
        x = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(x):
        return 0.0
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def _sayisiz(metin: str) -> str:
    return "" if any(c.isdigit() for c in metin) else metin


def _yasam_p() -> dict:
    try:
        from core.mind import urges

        return urges.params()["yasam"]
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        from core.mind import urges as _u

        return dict(_u._YEDEK_YASAM)


def _eray_tr(d: Durum) -> str:
    return _ERAY_TR.get(d.eray_etkinlik, "Eray bilgisayarda bir şeyle uğraşıyordu")


def _kapi(d: Durum) -> bool:
    return str(d.kaynak or "").startswith("kapi:")


def _etkinlikler(d: Durum) -> tuple:
    return tuple(getattr(d.yasam, "etkinlikler", ()) or ())


def _katalogda(d: Durum, fiil: str) -> bool:
    return any(getattr(e, "fiil", "") == fiil for e in _etkinlikler(d))


# ---------------------------------------------------------------- bileşenler (her biri sayısız bir neden sözüyle)
def _b_istek(d: Durum, kanal: str, neden: str = "") -> Bilesen:
    x = _x(min(1.0, _x_ham((d.duzey or {}).get(kanal, 0.0))))
    return Bilesen("istek", x, "gerekli", neden or _ISTEK_NEDEN.get(kanal, "aklına geldi"))


def _x_ham(v: object) -> float:
    try:
        x = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return x if math.isfinite(x) else 0.0


def _b_alicilik(d: Durum, kanal: str) -> Bilesen:
    x = _x((d.alicilik or {}).get(kanal, 0.0))
    return Bilesen("alicilik", x, "gerekli", "Eray dinlemeye açıktı" if x >= 0.5 else _eray_tr(d))


def _davet(d: Durum) -> bool:
    """Bu karar Eray'ın gezinme davetinden mi (`initiative.invite_move`)? Eray kendisi çağırdı: görgü sorusu yok
    (görgü = davet, görgü baskısı yok). Ek bir "davet" artısı YOK: gidip gitmemek yine onun hali (yorgunluk, his)."""
    return str(d.kaynak or "").startswith("davet:")


def _b_gorgu(d: Durum) -> Bilesen:
    x = _x(d.beden_alicilik)
    if _davet(d):
        return Bilesen("gorgu", x, "gerekli", "Eray seni kendisi gezinmeye çağırdı" if x > 0.0 else _eray_tr(d))
    return Bilesen("gorgu", x, "gerekli", "etrafta dolaşmana uygun bir andı" if x >= 0.5 else _eray_tr(d))


def _b_davet_istegi(d: Durum) -> Bilesen | None:
    """Davete uymak istemek (yalnız davet kararında): davet Eray'ın isteğidir, Lucy'nin hali değil (§2.16) — ona
    kırgınken çağrısı o kadar çekmez; küsken (C3 otoritesi `mood.is_sulking`) hiç çekmez (`_kirginlik`, takılmakla
    aynı eksen). Doğrudan istek bu değildir (`initiative.move_on_request`: küsken bile olasılıklı yapılır). Eğri persona
    `ic_dunya.yasam.egriler.davet_istegi`. Davet değilse yok."""
    if not _davet(d):
        return None
    kirgin = _kirginlik(d)
    return Bilesen("davet_istegi", _x(1.0 - kirgin), "gerekli",
                   "Eray çağırdı ama ona kırgındın" if kirgin >= 0.5 else "Eray'ın çağrısı hoşuna gitti")


def _b_sevgi(d: Durum, e) -> Bilesen:
    ad = _sayisiz(str(getattr(e, "ad", "") or ""))
    x = _x((getattr(d.yasam, "sevgi", {}) or {}).get(e.anahtar, getattr(e, "onsel", _NOTR)))
    neden = (f"{ad} hoşuna gider" if x >= 0.5 else f"{ad} bu aralar pek hoşuna gitmiyor") if ad else ""
    return Bilesen("sevgi", x, "gerekli", neden)


def _b_doyma(d: Durum, e) -> Bilesen:
    ad = _sayisiz(str(getattr(e, "ad", "") or ""))
    x = _x((getattr(d.yasam, "doyma", {}) or {}).get(e.anahtar, 0.0))
    neden = (f"{ad} yakın zamanda yapmıştın, doymuştun" if x >= 0.5 else f"{ad} bir süredir yapmamıştın") if ad else ""
    return Bilesen("doyma", x, "gerekli", neden)


def _b_aliskanlik(d: Durum, e) -> Bilesen:
    x = _x((getattr(d.yasam, "aliskanlik", {}) or {}).get(e.anahtar, 0.0))
    return Bilesen("aliskanlik", x, "katki", "bu sıralar bunu yapmaya alışkındın" if x > 0.0 else "")


def _kirginlik(d: Durum) -> float:
    """Kırgınlık ekseni: duygu otoritesinin `hurt`'ü ile C3 küslüğünün büyüğü; küsken (C3 otoritesi `mood`) tam.
    Okunamazsa yalnız `hurt`."""
    hurt = _x((d.duygu or {}).get("hurt", 0.0))
    try:
        from soul import mood

        if mood.is_sulking():
            return 1.0
        return max(hurt, _x(mood.kus_level()))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return hurt


def _b_duygu(d: Durum, e) -> Bilesen:
    """Duygu uyumu: hisse yatkın uğraş öne çıkar (0.5 + 0.5·Σ w⁺·his); karşıt his çarpanla bastırır
    (Π (1 − his)^|w⁻|): tam öfke/küslük ona karşıt uğraşı (sevgiyle takılmak) sıfırlar, hafif his az kısar."""
    pos, carpan = 0.0, 1.0
    kirgin: float | None = None
    for ad, egilim in (getattr(e, "duygu", {}) or {}).items():
        eksen = _DUYGU_EKSEN.get(str(ad))
        if eksen is None:
            continue
        w = _x_ham(egilim)
        if eksen == "hurt":
            if kirgin is None:
                kirgin = _kirginlik(d)
            his = kirgin
        else:
            his = _x((d.duygu or {}).get(eksen, 0.0))
        if w >= 0.0:
            pos += w * his
        else:
            carpan *= (1.0 - his) ** (-w)
    x = _x((0.5 + 0.5 * min(1.0, pos)) * carpan)
    return Bilesen("duygu_uyumu", x, "gerekli", "havan buna uygundu" if x >= 0.5 else "havan buna pek uygun değildi")


def eray_hali_uyumu(d: Durum, e) -> Bilesen | None:
    """C6 T5a: Eray's current state (`Durum.eray_tonlari`, ERAY_HALLERI labels from Understanding) against the
    activity's persona tendencies (`Etkinlik.eray_hali`): a state it suits lifts it (0.5 + 0.5·Σ w⁺), a state it
    clashes with damps it (Π (1 + w⁻)), e.g. `uzgun` lowers `hobi:erayla_ugrasmak`. No matching label → no component
    (the score stays as before)."""
    egilim = getattr(e, "eray_hali", None) or {}
    ortak = [x for x in (d.eray_tonlari or ()) if x in egilim]
    if not ortak:
        return None
    pos, carpan = 0.0, 1.0
    for x in ortak:
        w = max(-1.0, min(1.0, _x_ham(egilim[x])))
        if w >= 0.0:
            pos += w
        else:
            carpan *= 1.0 + w
    v = _x((0.5 + 0.5 * min(1.0, pos)) * carpan)
    try:
        from core.understanding.schema import ERAY_HALLERI
    except ImportError:
        ERAY_HALLERI = {}
    hal = ", ".join(ERAY_HALLERI.get(x, x) for x in ortak)
    return Bilesen("eray_hali_uyumu", v, "gerekli",
                   f"Eray'ın hâli ({hal}) buna uygundu" if v >= 0.5 else f"Eray'ın hâli ({hal}) buna uygun değildi")


def _b_enerji(d: Durum, efor_adi: str, p: dict) -> Bilesen:
    efor = _x((p.get("efor") or {}).get(efor_adi, _NOTR))
    enerji = _x(d.enerji)
    x = _x(1.0 - abs(efor - enerji))
    if x >= 0.5:
        neden = "enerjin buna yetiyordu"
    else:
        neden = "buna enerjin yoktu" if enerji < efor else "bu sana fazla durgun geliyordu"
    return Bilesen("enerji_uyumu", x, "gerekli", neden)


def _b_dinclik(d: Durum, efor_adi: str, p: dict) -> Bilesen:
    """Bedensel uğraşın dinçliği: enerjinin uğraşın eforuna yetme payı, bedenin yorgunluğuyla kısılır (C5 `motion`
    yoksa 0). `enerji_uyumu`ndan farkı: bitkin bir beden için yürümek gerçekten ağırdır (taban yok); eğri persona
    `ic_dunya.yasam.egriler.dinclik`."""
    efor = max(_x((p.get("efor") or {}).get(efor_adi, _NOTR)), 1e-6)
    x = _x(min(1.0, _x(d.enerji) / efor) * (1.0 - _x(getattr(d, "beden_yorgunlugu", 0.0))))
    return Bilesen("dinclik", x, "gerekli", "bedenin dinçti" if x >= 0.5 else "yorgundun, bedenin dinlenmek istiyordu")


def _b_amac(d: Durum, *anahtarlar: str) -> Bilesen | None:
    keys = {k for k in anahtarlar if k}
    if not keys:
        return None
    guc = 0.0
    for g in d.amaclar or ():
        if isinstance(g, dict) and keys & {str(k) for k in (g.get("ilgili") or ())}:
            guc = max(guc, _x(g.get("guc")))
    if guc <= 0.0:
        return None
    return Bilesen("amac", guc, "katki", "bir amacına yarıyordu")


def _b_bos_alan(d: Durum) -> Bilesen:
    return Bilesen("bos_alan", 1.0 if d.bos_monitor else 0.0, "katki", "boş bir ekran vardı" if d.bos_monitor else "")


def _b_sessizlik(d: Durum) -> Bilesen:
    try:
        from core.mind import urges

        tau = float(urges.params()["ozel_ses"]["girdi_tau_sn"])
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        tau = 0.0
    idle = _x_ham(getattr(d.ctx, "idle_sec", 0.0))
    x = _x(1.0 - math.exp(-max(0.0, idle) / tau)) if tau > 0.0 else 0.0
    return Bilesen("sessizlik", x, "gerekli", "Eray bir süredir sessizdi" if x >= 0.5 else "Eray az önce bir şey yapıyordu")


def _b_ihtiyac(d: Durum, e) -> Bilesen:
    """Olay tetikli etkinliğin isteği: iyi geldiği iç ihtiyacın şimdiki düzeyi (girdisi olmayan ihtiyaç nötr)."""
    girdiler = {
        "sikilma": (_x(d.sikilma), "sıkılmıştın"),
        "dinlenme": (max(_x(d.yorgunluk), 1.0 - _x(d.enerji)), "dinlenmek istiyordun"),
        "ilgi": (_x(min(1.0, _x_ham((d.duzey or {}).get("seslenme", 0.0)))), "ilgi istiyordun"),
    }
    secilen = [girdiler[i] for i in (getattr(e, "ihtiyac", ()) or ()) if i in girdiler]
    if not secilen:
        return Bilesen("istek", _NOTR, "gerekli", "aklına geldi")
    x, neden = max(secilen, key=lambda g: g[0])
    return Bilesen("istek", x, "gerekli", neden)


# ---------------------------------------------------------------- yürütücülerin ortak parçaları
def _initiative():
    from core.mind import initiative

    return initiative


def _etkinlik_ipucu() -> str:
    """Bugünkü tick'in söz ipucu (Eray'ın etkinliği; hazır cümle değil)."""
    try:
        ctx = _initiative().last_context()
    except (ImportError, AttributeError, RuntimeError):
        _swallowed()
        return ""
    title = str(getattr(ctx, "title", "") or "")
    return f"Eray şu an: {getattr(ctx, 'activity', '')}" + (f" ({title[:50]})" if title else "")


def _rahatlama(kanal: str, eski: float) -> float:
    try:
        return float(_initiative()._spoke_relief(kanal, eski))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return eski


def _karar_gunlugu(tur: str, metin: str) -> None:
    try:
        _initiative()._decide_log(tur, metin)
    except (ImportError, AttributeError):
        _swallowed()


def _seslen(secim: Secim, ek: str) -> Sonuc:
    """Seslenme sözü (bugünkü `speak("callout")` yolu → VoiceGate). Söylendiyse cevap bekleyişi + sıkılma payı."""
    I = _initiative()
    ipucu = "\n".join(x for x in (_etkinlik_ipucu(), ek) if x)
    if not I.perform("speak", "callout", ipucu):
        return Sonuc("engellendi", "söz çıkmadı")
    I.note_callout_unanswered()
    I.engaged(_rahatlama("seslenme", 0.6))
    _karar_gunlugu("laf attı", secim.neden_tr)
    return Sonuc("yapildi", "seslendi")


def _konus_yap(kanal: str) -> Callable[[Secim], Sonuc]:
    def yap(secim: Secim) -> Sonuc:
        if _kapi_kaynak(secim):
            return Sonuc("basladi", "söz kapıdan üretiliyor")   # sözü kapıyı açan yol üretir (izin)
        I = _initiative()
        if kanal == "seslenme":
            return _seslen(secim, "")
        if kanal == "kiskanclik":
            ipucu = "\n".join(x for x in (_etkinlik_ipucu(), I._jealousy_hint()) if x)
            if not I.perform("speak", "jealousy", ipucu):
                return Sonuc("engellendi", "söz çıkmadı")
            I.engaged(_rahatlama("kiskanclik", 0.4))
            _karar_gunlugu("kıskandı", secim.neden_tr)
            return Sonuc("yapildi", "kıskançlığını söyledi")
        if kanal == "ic_ses":
            if not I.perform("speak", "inner_monologue", _etkinlik_ipucu()):
                return Sonuc("engellendi", "söz çıkmadı")
            I.engaged(_rahatlama("ic_ses", 0.4))
            _karar_gunlugu("iç ses", secim.neden_tr)
            return Sonuc("yapildi", "içinden geçeni söyledi")
        if kanal == "anlatim":
            from core import narration   # anlatımın kendi dürtü yolu (kip + ekran değişimi → VoiceGate)

            return Sonuc("yapildi", "anlattı") if narration.tick() else Sonuc("engellendi", "anlatılmadı")
        return Sonuc("engellendi", "bu söz sahneden doğar")   # yorum: watch_react yolu (kapıdan)
    return yap


def _kapi_kaynak(secim: Secim) -> bool:
    return str(secim.kaynak or "").startswith("kapi:")


def _takil_yap(secim: Secim) -> Sonuc:
    if _kapi_kaynak(secim):
        return Sonuc("basladi", "söz kapıdan üretiliyor")
    return _seslen(secim, _TAKIL_IPUCU)


def _oner_yap(secim: Secim) -> Sonuc:
    """Bugünkü `initiative._propose` gövdesi (K1 korunur: `will.next_proposal` reddedilmiş isteği Eray yokken vermez)."""
    if _kapi_kaynak(secim):
        return Sonuc("basladi", "söz kapıdan üretiliyor")
    from core.mind import will

    I = _initiative()
    d = will.next_proposal()
    if d is None:
        return Sonuc("engellendi", "önerilecek istek yok")
    ok, r = I.allows_speech("proposal", I.last_context())
    if not ok:
        return Sonuc("engellendi", "söz izni yok")
    ipucu = "\n".join(x for x in (_etkinlik_ipucu(), will.proposal_hint(d)) if x)
    if not I.perform("speak", "proposal", ipucu):
        return Sonuc("engellendi", "söz çıkmadı")
    res = will.propose(str(d["id"]), soz=I._last_spoken_line())
    _karar_gunlugu("önerdi", f"{r} | {d['metin'][:60]} | {res.get('neden') or res.get('soru_id')}")
    I.engaged(_rahatlama("oneri", 0.4))
    return Sonuc("yapildi", "önerdi")


def _gez_yap(secim: Secim) -> Sonuc:
    """CT1 keşif yürüyüşü: kabuk komutu kuyruğa aldıysa `basladi` (varış kanıtı C5'te); dürtü kabuğun sonucuyla
    harcanır (`note_moved`; blocked harcamaz)."""
    I = _initiative()
    if I.perform("roam", {"niyet": "kesif"}):
        I.note_moved("hareket", "moved")
        _karar_gunlugu("gezindi", secim.neden_tr)
        I.engaged(0.25)
        return Sonuc("basladi", "gezinme komutu kabukta")
    I.note_moved("hareket", "blocked")
    return Sonuc("engellendi", "kabuk gezinmeyi kabul etmedi")


def _ozetler() -> list[dict]:
    """Son oturum özetleri (gerçek anılar; `memory/sessions`). Okunamazsa boş."""
    try:
        import sqlite3

        from memory import sessions

        rows = sessions.get_recent_summaries(_OZET_PENCERE)
    except (ImportError, OSError, sqlite3.Error, TypeError, ValueError):
        _swallowed()
        return []
    return [r for r in rows or [] if isinstance(r, dict) and r.get("id") is not None and str(r.get("summary") or "")]


def _hatiralar() -> list[dict]:
    """Emotionally weighted memories (`memory/hatiralar`), strongest first. Unreadable -> []."""
    try:
        import sqlite3

        from memory import hatiralar

        rows = hatiralar.recall("", _OZET_PENCERE)  # engineering: candidate window
    except (ImportError, OSError, sqlite3.Error, TypeError, ValueError):
        _swallowed()
        return []
    return [r for r in rows or [] if isinstance(r, dict) and r.get("id") and str(r.get("ozet") or "").strip()]


def _ozet_anahtari(r: dict) -> str:
    return f"oturum:{r.get('id')}"


def _az_anilan(ozetler: list[dict]) -> dict | None:
    """En az anılan özet (hatırlama izi en düşük); eşitlikte en yenisi."""
    if not ozetler:
        return None
    from core.mind import life

    def iz(r: dict) -> float:
        try:
            return float(life.recall_trace(_ozet_anahtari(r)))
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            _swallowed()
            return 0.0

    sirali = list(reversed(ozetler))   # en yeni önce: eşitlikte yeni kazanır
    return min(sirali, key=iz)


_SON_ANI = {"anahtar": ""}   # the moment Lucy recalled last (this process); not a counter


def _hatirla_adayi(hatlar: list[dict], ozet: dict | None) -> tuple[dict | None, dict | None]:
    """Which moment comes to mind (ADR-044: drawn, not a fixed index). Memories weigh by their strength; the
    least-recalled session summary competes as an average memory. The moment just recalled is set aside (a recall
    resets its strength to the top, so a pure strength pick would lock onto it); alone, it may come back."""
    aday: list[tuple[str, dict | None, dict | None, float]] = [
        (f"hatira:{h['id']}", h, None, float(h.get("guc") or 0.0)) for h in hatlar]
    if ozet is not None:
        ort = sum(a[3] for a in aday) / len(aday) if aday else 1.0
        aday.append((_ozet_anahtari(ozet), None, ozet, ort))
    if not aday:
        return None, None
    taze = [a for a in aday if a[0] != _SON_ANI["anahtar"]] or aday
    secilen = random.choices(taze, weights=[max(a[3], 1e-9) for a in taze])[0]   # engineering: no zero weight
    return secilen[1], secilen[2]


def _hatirla_yap(secim: Secim) -> Sonuc:
    hat, ozet = _hatirla_adayi(_hatiralar(), _az_anilan(_ozetler()))
    if hat is not None:
        ham = hat.get("ozet")
    elif ozet is not None:
        ham = ozet.get("summary")
    else:
        return Sonuc("bos", "hatırlanacak anı yok")
    metin = " ".join(str(ham or "").split())[:_OZET_KIRP]
    neden = "eski bir sohbetinizi düşünmek"
    ek = f"Aklına Eray'la geçmiş bir sohbetiniz geldi; ondan aklında kalan:\n{metin}"
    out = _initiative().perform("recall", neden, ek)
    if not (isinstance(out, str) and out.strip()) and out is not True:
        return Sonuc("bos", "düşünce çıkmadı")
    if hat is not None:
        try:
            from memory import hatiralar

            hatiralar.note_recalled(str(hat["id"]))
        except (ImportError, AttributeError, OSError, TypeError, ValueError):
            _swallowed()
        _SON_ANI["anahtar"] = f"hatira:{hat['id']}"
        return Sonuc("yapildi", f"hatira:{hat['id']}")
    if ozet is None:
        return Sonuc("yapildi")
    try:
        from core.mind import life

        life.note_recalled(_ozet_anahtari(ozet))
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        _swallowed()
    _SON_ANI["anahtar"] = _ozet_anahtari(ozet)
    return Sonuc("yapildi", _ozet_anahtari(ozet))


def _kendi_isi_kimligi(secim: Secim) -> str:
    return secim.secenek.ad.rsplit(":", 1)[-1]


def _kendi_isi_yap(secim: Secim) -> Sonuc:
    """Adım 4'ün tek başlatma yolu (`autonomy.start`: taze aday denetimi, acil durdurma, `lucy_hedefi` yetkisi)."""
    from core.mind import autonomy

    rid = _kendi_isi_kimligi(secim)
    mid = autonomy.start({"id": rid})
    if not mid:
        return Sonuc("engellendi", "kendi işi başlamadı")
    _karar_gunlugu("kendi işine girişti", secim.neden_tr)
    return Sonuc("basladi", f"görev {mid}")


def _kendi_isi_bitir(secim: Secim) -> None:
    """Hakem başka bir şeye geçti: görev iş defterindeki kaydıyla durur (ret değil; ADR-049, D3)."""
    from core.mind import autonomy, will

    rid = _kendi_isi_kimligi(secim)
    rec = next((r for r in will.running_work() if str(r.get("id")) == rid), None)
    mid = str((rec or {}).get("gorev") or "")
    if mid:
        autonomy.durdur(mid, "başka bir şeye geçti")


def _hic_yap(secim: Secim) -> Sonuc:
    return Sonuc("yapildi")


def _el_istek_yap(e, f: Fiil | None = None) -> Callable[[Secim], Sonuc]:
    """Katalogdaki el etkinliği araç ÇAĞIRMAZ: bir istek doğurur (spec K9). Eray buradaysa öneri yolu, uzaktaysa
    sonraki kararda `el:kendi_isi` olarak tartılır. Fiilin `hedef_eki` iş tarifine eklenir, `kaynak`ı isteğe yazılır."""
    def yap(secim: Secim) -> Sonuc:
        from core.mind import will

        tarif = (str(e.ad) + (f": {e.konu}" if getattr(e, "konu", "") else ""))[:_ISTEK_KIRP]
        if f is not None and f.hedef_eki is not None:
            tarif += str(f.hedef_eki(e) or "")
        d = will.desire(str(e.ad)[:_ISTEK_KIRP], _x(secim.skor), kaynak=(f.kaynak if f is not None else "") or "yasam",
                        is_tanimi=tarif)
        return Sonuc("yapildi", "istek doğdu") if d else Sonuc("bos", "istek doğmadı")
    return yap


# ---------------------------------------------------------------- uygunluk (yetenek şu an var mı; kapı)
def _onerilebilir(d: Durum) -> bool:
    """Önerilebilir bir istek var mı — SALT OKUMA (`will.view`; öneri seçiminin kendisi sönme/yazma yapabilir)."""
    try:
        from core.mind import will

        away = d.varlik == "away"
        for r in will.view(d.now):
            if r.get("durum") == "onerildi" or (r.get("reddedildi") and away):
                continue
            if r.get("durum") == "muzakere" and will._pending_open(str(r.get("soru_id") or "")):
                continue
            return True
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
    return False


def _govde_ayakta() -> bool:
    try:
        from core import posture

        return posture.get_machine().snapshot().get("base") == "standing"
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return False


def _gez_uygun(d: Durum) -> bool:
    return "hareket" in d.olgun and _x(d.beden_alicilik) > 0.0 and _govde_ayakta()


def _dusunce_bu_an() -> bool:
    """Tetiğin düşüncesi bu anda zaten geçtiyse ikinci düşünce (hatırlama) açılmaz — bir anda tek düşünce."""
    try:
        return bool(_initiative().thought_this_moment())
    except (ImportError, AttributeError, TypeError, RuntimeError):
        _swallowed()
        return False


def _hatirla_uygun(d: Durum) -> bool:
    return bool(HATIRLA_OLAYLARI & set(d.olaylar)) and not _dusunce_bu_an() and bool(_hatiralar() or _ozetler())


def _takil_uygun(d: Durum) -> bool:
    return "seslenme" in d.olgun and not _kapi(d)


def _oner_uygun(d: Durum) -> bool:
    return "oneri" in d.olgun and _onerilebilir(d)


def _kendi_isi_uygun(d: Durum) -> bool:
    return bool(d.ozerklik and d.gorev_motoru and d.varlik == "away")


def _uygun(f: Fiil, d: Durum) -> bool:
    try:
        return bool(f.uygun(d))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
        # kayıtlı fiil sonraki dilimlerin kodudur: yalnız o fiilin seçeneği düşer, hata görünür kılınır
        _swallowed(f"fiil {f.ad}")
        _log("error", f"fiil {f.ad} uygunluk: {type(exc).__name__}: {exc}")
        return False


# ---------------------------------------------------------------- reklamcılar
def _seslenme_donus(d: Durum) -> bool:
    """Seslenme dürtüsü dönüş raporundan mı beslendi (D11): Eray döndü, anlatacakları var."""
    if "seslenme" not in d.olgun:
        return False
    try:
        from core.mind import urges

        return str(urges.snapshot(d.now)["kanallar"]["seslenme"].get("neden") or "") == "donus"
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return False


def _reklam_soz(d: Durum) -> list[Secenek]:
    """Olgun her söz kanalı için `konus:<kanal>`; `oneri` için `oner`. Katalogda `takil` satırı varsa seslenme
    `hobi:` üzerinden gelir (D9: tek `speak('callout')` seçeneği) — dönüş raporu hariç (D11)."""
    from core.mind import urges

    p = _yasam_p()
    out: list[Secenek] = []
    donus = _seslenme_donus(d)
    takil_katalogda = "takil" in fiiller() and _katalogda(d, "takil")
    for kanal in sorted(set(d.olgun) & set(urges.SOZ_KANALLARI)):
        if kanal in ("oneri", "haber"):   # haber: told by the task engine's `gorevler` advertiser (MM5)
            continue
        if kanal == "seslenme" and takil_katalogda and not donus and not _kapi(d):
            continue
        neden = "Eray döndü; ona anlatmak istediğin şeyler vardı" if kanal == "seslenme" and donus else ""
        bil = [_b_istek(d, kanal, neden), _b_alicilik(d, kanal), _b_enerji(d, "hafif", p)]
        if kanal == "seslenme" and donus:
            bil.append(Bilesen("haber", 1.0, "katki", "Eray yokken olanları ona anlatman gerekiyordu"))
        out.append(Secenek(ad=f"konus:{kanal}", tur="soz", tetik=frozenset({kanal}), bilesenler=tuple(bil),
                           onem="konus", kanal=kanal, yap=_konus_yap(kanal), ipucu=_KONUS_IPUCU.get(kanal, "")))
    if "oneri" in d.olgun and (_kapi(d) or _onerilebilir(d)):
        bil = [_b_istek(d, "oneri"), _b_alicilik(d, "oneri"), _b_enerji(d, "hafif", p)]
        out.append(Secenek(ad="oner", tur="soz", tetik=frozenset({"oneri"}), bilesenler=tuple(bil), onem="oner",
                           kanal="oneri", yap=_oner_yap, ipucu="isteğini Eray'a önermek"))
    return out


def _hobi_secenegi(d: Durum, e, f: Fiil, p: dict, donus: bool) -> Secenek | None:
    if f.tur == "soz" and (_kapi(d) or (f.kanal == "seslenme" and donus)):
        return None   # kapıda yalnız o kanalın `konus` seçeneği; dönüş raporu `konus:seslenme`yle anlatılır (D11)
    if f.tur == "el" and not (d.ozerklik and d.gorev_motoru):
        return None
    if not _uygun(f, d):
        return None
    bil: list = [_b_istek(d, f.kanal) if f.kanal else _b_ihtiyac(d, e)]
    if f.tur == "soz":
        bil.append(_b_alicilik(d, f.kanal))
    elif f.tur == "beden":
        bil += [_b_gorgu(d), _b_dinclik(d, getattr(e, "efor", "orta"), p)]
        bil += [b for b in (_b_davet_istegi(d),) if b is not None]
    bil += [_b_sevgi(d, e), _b_doyma(d, e), _b_duygu(d, e), _b_enerji(d, getattr(e, "efor", "orta"), p),
            _b_aliskanlik(d, e)]
    hal = eray_hali_uyumu(d, e)
    if hal is not None:
        bil.append(hal)
    amac = _b_amac(d, e.anahtar)
    if amac is not None:
        bil.append(amac)
    if f.ad == "gez":
        bil.append(_b_bos_alan(d))
    if f.sessizlik if f.sessizlik is not None else f.tur == "ic":
        bil.append(_b_sessizlik(d))
    if f.bilesenler is not None:
        try:
            bil += [b for b in (f.bilesenler(d, e) or ()) if isinstance(b, Bilesen)]
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
            _swallowed(f"fiil {f.ad} bileşenleri")
            _log("error", f"fiil {f.ad} bileşenleri: {type(exc).__name__}: {exc}")
            return None
    yap = _el_istek_yap(e, f) if f.tur == "el" else f.yap
    onem_tablo = p.get("onem") or {}
    return Secenek(ad=f"hobi:{e.anahtar}", tur=f.tur, tetik=frozenset(f.tetik), bilesenler=tuple(bil),
                   onem=f.ad if f.ad in onem_tablo else "hobi", etkinlik=e.anahtar,
                   kanal=f.kanal if f.tur in ("soz", "beden") else "", surer=f.surer and f.tur != "el",
                   bolunebilir=f.bolunebilir, yap=yap, bitir=f.bitir if f.tur != "el" else None,
                   ipucu=_sayisiz(str(e.ad)))


def _reklam_katalog(d: Durum) -> list[Secenek]:
    """Fiili kayıtlı ve şu an uygun her katalog etkinliği için `hobi:<anahtar>` (bağlamı olan etkinlik yalnız o
    bağlamda)."""
    p = _yasam_p()
    verbs = fiiller()
    donus = _seslenme_donus(d)
    out: list[Secenek] = []
    for e in _etkinlikler(d):
        f = verbs.get(str(getattr(e, "fiil", "") or ""))
        if f is None:
            continue   # yetenek yok → seçenek yok
        baglam = str(getattr(e, "baglam", "") or "")
        if baglam and baglam != d.eray_etkinlik:
            continue
        s = _hobi_secenegi(d, e, f, p, donus)
        if s is not None:
            out.append(s)
    return out


def _reklam_beden(d: Durum) -> list[Secenek]:
    """Katalogda `gez` karşılığı yoksa yerleşik `beden:gez` (sevgi nötr: bileşen yok)."""
    f = fiiller().get("gez")
    if f is None or _katalogda(d, "gez") or not _uygun(f, d):
        return []
    p = _yasam_p()
    bil = tuple(b for b in (_b_istek(d, "hareket"), _b_gorgu(d), _b_enerji(d, "orta", p), _b_dinclik(d, "orta", p),
                            _b_davet_istegi(d), _b_bos_alan(d)) if b is not None)
    return [Secenek(ad="beden:gez", tur="beden", tetik=frozenset(f.tetik), bilesenler=bil, onem="gez",
                    kanal="hareket", yap=f.yap, ipucu="boş ekranlarda gezinmek")]


def _reklam_ic(d: Durum) -> list[Secenek]:
    """Katalogda `hatirla` karşılığı yoksa yerleşik `ic:hatirla`."""
    f = fiiller().get("hatirla")
    if f is None or _katalogda(d, "hatirla") or not _uygun(f, d):
        return []
    p = _yasam_p()
    bil = (Bilesen("istek", _x(d.sikilma), "gerekli", "sıkılmıştın"), _b_sessizlik(d), _b_enerji(d, "hafif", p))
    return [Secenek(ad="ic:hatirla", tur="ic", tetik=frozenset(f.tetik), bilesenler=bil, onem="hatirla",
                    yap=f.yap, ipucu="anılarını düşünmek")]


def _reklam_el(d: Durum) -> list[Secenek]:
    """Adım 4'ün OLGUN kendi işleri (`autonomy.ripe`; kabul edilmiş iş hakemsiz başlar). Eray buradayken yok (öneri)."""
    f = fiiller().get("kendi_isi")
    if f is None or not _uygun(f, d):
        return []
    from core.mind import autonomy

    adlar = {str(getattr(e, "ad", "")): e for e in _etkinlikler(d)}
    out: list[Secenek] = []
    for a in autonomy.ripe(d.now):
        rid = str(a.get("id") or "")
        if not rid:
            continue
        e = adlar.get(str(a.get("metin") or ""))
        bil: list = [Bilesen("istek", _x(a.get("guc")), "gerekli", "kendi işin aklına geldi")]
        if e is not None:
            bil.append(_b_sevgi(d, e))
        amac = _b_amac(d, rid, getattr(e, "anahtar", "") if e is not None else "")
        if amac is not None:
            bil.append(amac)
        out.append(Secenek(ad=f"el:kendi_isi:{rid}", tur="el", tetik=frozenset(f.tetik), bilesenler=tuple(bil),
                           onem="kendi_isi", etkinlik=getattr(e, "anahtar", "") if e is not None else "",
                           surer=True, bolunebilir=f.bolunebilir, yap=f.yap, bitir=f.bitir,
                           ipucu=_sayisiz(f"kendi işine girişmek: {str(a.get('metin') or '')[:60]}")))
    return out


def _reklam_hic(d: Durum) -> list[Secenek]:
    """Her kararda: hiçbir şey yapmamak (en az biri yeter: huzur, Eray meşgul, yorgunluk)."""
    istekler = [_x(min(1.0, _x_ham((d.duzey or {}).get(ch, 0.0)))) for ch in d.olgun if ch in (d.duzey or {})]
    # Olayla gelen olgun kendi işi de bir istektir (dürtü kanalı değil): olay kararında huzur onu da görür.
    if KENDI_ISI_OLAYI in d.olaylar:
        f = fiiller().get("kendi_isi")
        if f is not None and _uygun(f, d):
            try:
                from core.mind import autonomy

                istekler += [_x(a.get("guc")) for a in autonomy.ripe(d.now)]
            except (ImportError, AttributeError, KeyError, TypeError, ValueError):
                _swallowed()
    huzur = 1.0 - max(istekler, default=0.0)
    # Görgü baskısı yalnız Eray buradayken: yok/boştayken alıcılık sıfırdır ama gözetilecek biri yoktur.
    alici = [_x(v) for v in (d.alicilik or {}).values()]
    baski = (1.0 - max(alici) if alici else 0.0) if d.varlik == "present" else 0.0
    if _davet(d):
        baski = 0.0   # Eray kendisi çağırdı: "onu rahatsız etmeyeyim" diye kalmak yok (kalırsa sebebi kendi hali)
    yorgun = max(_x(d.yorgunluk), 1.0 - _x(d.enerji))
    bil: tuple[Bilesen, ...] = (Bilesen("huzur", _x(huzur), "gerekli",
                                         "içinde seni sıkıştıran bir istek yoktu" if huzur >= 0.5
                                         else "içinde seni dürten bir istek vardı"),
                                 Bilesen("gorgu_baskisi", _x(baski), "gerekli",
                                         _eray_tr(d) if baski >= 0.5 else "Eray müsaitti"),
                                 Bilesen("yorgunluk", _x(yorgun), "gerekli", "yorgundun" if yorgun >= 0.5 else "dinçtin"))
    if _davet(d):
        # Eray çağırdı: ona kırgınken kalmak da bir sebeptir (veya; C3 otoritesi).
        kirgin = _kirginlik(d)
        bil += (Bilesen("kirginlik", kirgin, "gerekli", "Eray'a kırgındın" if kirgin >= 0.5 else "Eray'a kırgın değildin"),)
    return [Secenek(ad="hic", tur="hic", tetik=frozenset(), bilesenler=bil, birlesim="veya", onem="hic", yap=_hic_yap,
                    ipucu="hiçbir şey yapmamak, olduğun gibi durmak")]


_REKLAMCILAR: dict[str, Callable[[Durum], list[Secenek]]] = {
    "soz": _reklam_soz, "katalog": _reklam_katalog, "beden": _reklam_beden, "ic": _reklam_ic, "el": _reklam_el,
    "hic": _reklam_hic,
}


def _yerlesik_fiiller() -> tuple[Fiil, ...]:
    return (
        Fiil("takil", "soz", frozenset({"seslenme"}), _takil_uygun, _takil_yap, kanal="seslenme"),
        Fiil("oner", "soz", frozenset({"oneri"}), _oner_uygun, _oner_yap, kanal="oneri"),
        Fiil("gez", "beden", frozenset({"hareket"}), _gez_uygun, _gez_yap, kanal="hareket"),
        Fiil("hatirla", "ic", HATIRLA_OLAYLARI, _hatirla_uygun, _hatirla_yap),
        Fiil("kendi_isi", "el", frozenset({KENDI_ISI_OLAYI}), _kendi_isi_uygun, _kendi_isi_yap,
             bitir=_kendi_isi_bitir, surer=True, bolunebilir=True),
    )


def install() -> None:
    """Yerleşik fiilleri ve reklamcıları hakeme kaydet (yeniden çağrı güvenli: aynı adlar üzerine yazılır)."""
    for f in _yerlesik_fiiller():
        register_fiil(f)
    for ad, fn in _REKLAMCILAR.items():
        arbiter.register(ad, fn)


def reset_for_tests() -> None:
    _SON_ANI["anahtar"] = ""
    with _LOCK:
        _FIILLER.clear()
    for ad in _REKLAMCILAR:
        arbiter.unregister(ad)
