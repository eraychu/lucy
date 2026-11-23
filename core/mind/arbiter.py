"""Y1 yaşam motoru (ADR-058) — fayda hakemi: Lucy'nin kendiliğinden ne yapacağını karşılaştırarak seçer.

Dürtünün olgunlaşması (`urges.should_fire`) "aklına geldi" anıdır; NE yapılacağına burada karar verilir. Her karar tek
bir `Durum` anlık görüntüsüyle verilir; kayıtlı reklamcılar (`register`) seçenekleri üretir; mutlak kapılar (zemin,
duyulabilirlik, olgunluk, beden alıcılığı, G-SEC) açık olanlar IAUS biçimiyle puanlanır:

    skor = önem · birleşim(eğri(x) : gerekli) · Π(1 + eğri(x) : katkı) · (1 + sürdürme)

ve en iyi skorun bandı içindekiler arasından tohumlanabilir tek zarla biri seçilir (bant dışı ASLA seçilmez).

Tek yazar: karar halkası ve süren etkinlik (`simdiki`). Dürtülere yalnız `initiative` API'si yazar (`satisfy`,
`pass_over`); konuşma kanallarını VoiceGate harcar (ön-uçuş D4). Tek uçuş (D6): kilit yalnız anlık görüntü, reklam,
puan ve seçimi kapsar; yürütme kilidin dışındadır; meşgulse karar yok, dürtü harcanmaz. Saat, kota, sayaç, bekleme
süresi yoktur (ADR-044); kelime listesi yoktur (ADR-043). Deneyim (Task 6): yapılan etkinliğin açılış ölçümü tutulur;
söz deneyimi Eray'ın Anlama'dan gelen tepkisiyle, Lucy yine konuşunca / sohbet bitince / Eray uzaklaşınca (cevapsızsa
cezalı) ya da susturulunca (kesildi) kapanır; anlık deneyim sonraki kararda, süren `bitti`'de (OZERK_IS) — keyif
`life.keyif` ile kanıttan. Sohbetin bitişi, Eray'ın uzaklaşması ve süren etkinliğin sonu yansıma sınırıdır. Gerekçe cümleleri sayısızdır ve Lucy'nin sözü değil, modelin
okuyacağı durum ifadeleridir (ADR-010).
"""
from __future__ import annotations

import math
import random
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Iterable, Mapping

from core.jarvis_log import swallowed as _swallowed
from core.mind import utility

TURLER = ("soz", "beden", "ifade", "ic", "el", "hic")
SONUCLAR = ("yapildi", "basladi", "engellendi", "bos")
KIPLER = ("gerekli", "katki")
SURUM = 1

_HALKA = 64          # mühendislik: karar halkasının boyu
_OLAY_KUYRUGU = 32   # mühendislik: bekleyen olay kuyruğunun boyu (fazlası en eskiyi düşürür)
_YEDEK_EGRI = utility.Egri("dogrusal", 1.0, 0.0)   # persona'da eğrisi olmayan bileşen: x olduğu gibi


@dataclass(frozen=True)
class Bilesen:
    ad: str
    x: float
    kip: str = "gerekli"
    neden: str = ""


@dataclass(frozen=True)
class Sonuc:
    durum: str
    kanit: str = ""


@dataclass(frozen=True)
class Secenek:
    ad: str
    tur: str
    tetik: frozenset
    bilesenler: tuple = ()
    birlesim: str = "ve"
    onem: str = ""
    etkinlik: str = ""
    kanal: str = ""
    surer: bool = False
    bolunebilir: bool = True
    tatmin: Mapping[str, float] = field(default_factory=dict)
    yap: Callable[["Secim"], Sonuc] | None = None
    bitir: Callable[["Secim"], None] | None = None
    ipucu: str = ""
    amac_id: str = ""   # reklamcı bildiğinde: bu seçenek hangi amaca yarıyor (yoksa hakem `amac` bileşeninden bulur)
    # Y1.5: süren işin sonu bir yansıma sınırı mı? None → tür varsayılanı (beden/ifade değil: kısa yürüyüş ya da jest
    # bir dönem değildir; C5 uzun bir beden etkinliğini True ile işaretleyebilir).
    yansitir: bool | None = None
    # C5 V1: a body act that begins by getting up from a seat she took herself (`kalk`, a sulky `uzaklas` while
    # seated). The standing body's gate (`beden_alicilik`) is 0 whenever she is not standing, so such an act is gated
    # by `kalkis_alicilik` instead (E1 inside: never from Eray's seat).
    kalkis: bool = False


@dataclass(frozen=True)
class Durum:
    now: float
    kaynak: str
    olgun: frozenset
    olaylar: tuple
    ctx: object
    duzey: Mapping[str, float]
    alicilik: Mapping[str, float]
    beden_alicilik: float
    zemin: Mapping
    varlik: str
    duygu: Mapping[str, float]
    sikilma: float
    enerji: float
    yorgunluk: float
    eray_etkinlik: str
    eray_tonu: str
    simdiki: "Secim | None"
    yasam: object
    amaclar: tuple
    ozerklik: bool
    gorev_motoru: bool
    bos_monitor: bool
    ses_caliyor: bool
    # Y1.5 sözleşme yaması (varsayılanlı: eski kurucular bozulmaz). `yorgunluk` konuşma yorgunluğudur; beden yorgunluğu
    # ayrı (C5 `core/mind/motion` tek yazar; yoksa 0). `an_gucu`: kapıdaki anın gücü (C4 Task 4c). `eray_tonlari`:
    # Eray'ın son tonunun etiketleri (C6 çok etiketli hal; `eray_tonu` eski tek metin).
    beden_yorgunlugu: float = 0.0
    an_gucu: float = 0.0
    eray_tonlari: tuple = ()
    kalkis_alicilik: float = 0.0   # C5 V1: openness to getting up by herself (`initiative.rise_receptivity`)


@dataclass
class Secim:
    id: str
    secenek: Secenek
    skor: float
    neden_tr: str
    ikinci: str
    ikinci_engel: str
    olgun: frozenset
    olaylar: tuple
    kaynak: str
    at: float
    deneyim_id: str = ""
    eray_etkinlik: str = ""
    # Yürütücü reddederse (engellendi) aynı kararda bir kez yeniden seçilecek bant içi adaylar (D8).
    yedekler: tuple = field(default=(), repr=False)
    bant: float = 0.0
    keskinlik: float = 1.0
    amac_id: str = ""   # deneyim bu amaca bağlanır (`life.note_done(amac_id=...)`; yansıma amacı ilerletir)
    amaclar: tuple = field(default=(), repr=False)   # karar anındaki amaçlar (yeniden seçimde amaç bulmak için)
    # yürütücüden ÖNCEKİ (sıkılma, valens, oyunbazlık)
    olcum: tuple[float, float, float] | None = field(default=None, repr=False)
    rng: random.Random | None = field(default=None, repr=False, compare=False)   # karara verilen zar (yeniden seçim de onu kullanır)


@dataclass
class _Puan:
    secenek: Secenek
    skor: float
    gerekli: list           # [(ad, u, neden)]
    katki: list             # [(ad, u, neden)]
    sifirlayan: tuple | None   # (bileşen adı, neden): skoru sıfırlayan gerekli bileşen


@dataclass
class _Acik:
    """Açık bir deneyimin keyif kanıtı (spec §3a, §6): açılıştaki ölçüm + Eray'ın tepkisi. `tur`: `soz` (Eray'ın
    tepkisiyle / sonraki sınırda kapanır), `an` (anlık beden/iç etkinlik: sonraki kararda), `surer` (`bitti`'de)."""
    deneyim_id: str
    secim_id: str
    tur: str
    sikilma: float
    valens: float
    oyunbaz: float
    cevaplandi: bool = False
    eray_arti: float = 0.0
    eray_eksi: float = 0.0
    ad: str = ""   # seçeneğin adı (süren işin bitişi halkaya bakmadan bulunur)


class _Hal:
    def __init__(self) -> None:
        self.reklamcilar: dict[str, Callable[[Durum], Iterable[Secenek]]] = {}
        self.olaylar: deque = deque(maxlen=_OLAY_KUYRUGU)
        self.halka: deque = deque(maxlen=_HALKA)
        self.simdiki: Secim | None = None
        self.bekleyen_soz: dict[str, Secim] = {}   # konuşma kanalı → söylenmeyi bekleyen seçim (D4)
        self.soz_sonucu: dict[str, str] = {}       # seçim id → VoiceGate'in yürütücü sırasında verdiği sonuç
        self.calisan: set[str] = set()             # yürütücüsü şu an çalışan söz seçimleri (soz_sonucu yalnız bunlara)
        self.acik: dict[str, _Acik] = {}           # deneyim id → açık deneyimin kanıtı (Task 6; kapanınca düşer)
        self.baslatiliyor: dict[str, str] = {}     # süren seçenek adı → yürütülmekte olan seçim id (yurut_secim içinde)
        self.erken_bitti: set[str] = set()         # başlatılırken biten süren işler (yurut_secim kapanışta kapatır)


_LOCK = threading.RLock()        # durum kilidi: kısa; altında başka modül çağrılmaz
_UCUS = threading.Lock()         # tek uçuş: engellemesiz alınır (meşgul → karar yok)
_RNG = random.Random()
_S = _Hal()


# ---------------------------------------------------------------- yardımcılar
def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "yasam", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _korumali(ne: str, fn: Callable, *args):
    """Başka modülün kodunu (reklamcı, yürütücü, bitir) çağır; hata dışarı sızmaz, günlüğe yazılır.
    Döner: (başarılı mı, değer)."""
    try:
        return True, fn(*args)
    except Exception as exc:  # noqa: BLE001 — yabancı kod: türü bilinemez; her hata görünür kılınır (system_log + swallowed)
        _swallowed(ne)
        _log("error", f"{ne}: {type(exc).__name__}: {exc}")
        return False, None


def _birim(v: object) -> float:
    try:
        x = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(x):
        return 0.0
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def _sayisiz(metin: str) -> bool:
    return not any(c.isdigit() for c in metin)


def _bayrak_acik() -> bool:
    try:
        from core import config

        return bool(config.get("yasam.v1"))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False   # sigorta okunamıyorsa kendiliğinden hiçbir şey başlamaz


def _yasam_p() -> dict:
    try:
        from core.mind import urges

        return urges.params()["yasam"]
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        from core.mind import urges as _u

        return dict(_u._YEDEK_YASAM)


def _soz_kanallari() -> frozenset:
    from core.mind import urges

    return frozenset(urges.SOZ_KANALLARI)


# ---------------------------------------------------------------- kayıt ve olaylar
def register(ad: str, reklamci: Callable[[Durum], Iterable[Secenek]]) -> None:
    """Reklamcı kaydet (aynı adla yeniden kayıt öncekinin yerini alır)."""
    if not callable(reklamci):
        raise TypeError("reklamcı çağrılabilir olmalı")
    with _LOCK:
        _S.reklamcilar[str(ad)] = reklamci


def unregister(ad: str) -> None:
    with _LOCK:
        _S.reklamcilar.pop(str(ad), None)


def reklamcilar() -> tuple[str, ...]:
    """Kayıtlı reklamcıların adları (initiative, boşsa yerleşikleri kurar)."""
    with _LOCK:
        return tuple(_S.reklamcilar)


def olay_bildir(tur: str) -> None:
    """Bir olay türünü kuyruğa yaz (dinleyici karar vermez; tick kuyruğu boşaltıp karara çevirir)."""
    t = str(tur or "").strip()
    if not t:
        return
    with _LOCK:
        _S.olaylar.append(t)
    if t == "sohbet_bitti":
        _sinir("sohbet_bitti")   # sohbet bitti: cevapsız söz kapanır, yansıma sınırı (Task 6)


def bekleyen_olaylar() -> tuple[str, ...]:
    """Kuyruktakileri ver ve kuyruğu boşalt."""
    with _LOCK:
        out = tuple(_S.olaylar)
        _S.olaylar.clear()
    return out


def simdiki() -> Secim | None:
    with _LOCK:
        return _S.simdiki


# ---------------------------------------------------------------- anlık görüntü
def _eray_tonu(now: float | None = None) -> str:
    """Eray'ın son konuşmasının tonu (soul/affect değerlendirmesinin halkası; mood verisi, salt okuma).
    C6 T5a: only while fresh (`appraisal.TON_TAZE_SN`), so a stale state never steers `hobi:` choices."""
    try:
        from soul import mood
        from soul.affect.appraisal import TON_TAZE_SN

        with mood._LOCK:
            items = list(mood._load().get("tone") or [])
        son = items[-1] if items else None
        if not isinstance(son, dict):
            return ""
        t = time.time() if now is None else float(now)
        if t - float(son.get("t") or 0.0) > TON_TAZE_SN:
            return ""
        return str(son.get("tone") or "")
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return ""


def _tonlar(ton: str) -> tuple:
    """Tonun etiketleri (biçim işi: Anlama `ton`u serbest metindir, "şakacı, yorgun" gibi virgül/eğik çizgiyle
    ayrılmış olabilir; anlam çıkarılmaz)."""
    out: list[str] = []
    for parca in str(ton or "").replace("/", ",").replace(";", ",").split(","):
        t = " ".join(parca.split()).strip(" .")
        if t and t not in out:
            out.append(t)
    return tuple(out)


def _beden_yorgunlugu(t: float) -> float:
    """Beden yorgunluğu (C5 `core/mind/motion.level`; modül henüz yoksa 0). Konuşma yorgunluğundan ayrıdır."""
    import importlib.util

    try:
        if importlib.util.find_spec("core.mind.motion") is None:
            return 0.0
        from core.mind import motion

        return _birim(motion.level(t))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return 0.0


def _bos_gorunum():
    from core.mind import life

    bos: Mapping[str, float] = MappingProxyType({})
    return life.Gorunum(etkinlikler=(), sevgi=bos, doyma=bos, aliskanlik=bos)


def durum_al(olgun: Iterable[str] = (), olaylar: Iterable[str] = (), kaynak: str = "tick", ctx=None,
             now: float | None = None, an_gucu: float = 0.0) -> Durum:
    """Tek karar anının salt-okunur görüntüsü. Arbiter'in durum kilidi tutulmadan okunur; her okuma kendi dar
    korumasında (okunamayan değer nötr düşer, günlüğe yazılır). `an_gucu` (C4): kapıdaki anın gücü, söz alıcılığına
    geçer. Kaynak `davet:` (Eray Lucy'yi kendisi gezinmeye çağırdı): beden alıcılığı görgüden değil davetten okunur
    (`initiative.invite_receptivity`; kesin engeller aynen)."""
    from core.mind import initiative, urges

    t = time.time() if now is None else float(now)
    if ctx is None:
        try:
            ctx = initiative.last_context()
        except (AttributeError, RuntimeError):
            _swallowed()
            ctx = initiative.Context()
    etkinlik = str(getattr(ctx, "activity", "") or "")

    duzey: dict[str, float] = {}
    for ch in urges.CHANNELS:
        try:
            duzey[ch] = float(urges.level(ch, now=t))
        except (KeyError, TypeError, ValueError):
            _swallowed()
            duzey[ch] = 0.0
    ters = {ch: intent for intent, ch in initiative._KANAL.items()}
    alicilik: dict[str, float] = {}
    an = _birim(an_gucu)
    for ch in urges.SOZ_KANALLARI:
        try:
            alicilik[ch] = float(initiative.receptivity(ters.get(ch, ch), ctx, an_gucu=an) if an > 0.0
                                 else initiative.receptivity(ters.get(ch, ch), ctx))
        except (ImportError, KeyError, TypeError, ValueError, AttributeError):
            _swallowed()
            alicilik[ch] = 0.0
    try:
        beden = float(initiative.invite_receptivity(ctx) if str(kaynak).startswith("davet:")
                      else initiative.body_receptivity("hareket", ctx))
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        beden = 0.0
    try:
        kalkis = float(initiative.rise_receptivity(ctx))
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        kalkis = 0.0
    try:
        zemin: Mapping = dict(urges.floor_state(now=t))
    except (KeyError, TypeError, ValueError):
        _swallowed()
        zemin = {"holder": "bos"}
    try:
        from core import presence

        duyulur = bool(presence.audible_ok()[0])
        varlik = "present" if duyulur else str(presence.state())
    except (ImportError, AttributeError, KeyError, ValueError):
        _swallowed()
        varlik = "present"
    duygu: dict[str, float] = {}
    try:
        from soul import mood

        for k, v in (mood.emotion_axes() or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                duygu[str(k)] = float(v)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
    try:
        sikilma = float(initiative.boredom(t))
    except (KeyError, TypeError, ValueError):
        _swallowed()
        sikilma = 0.0
    try:
        from core.mind import life

        yasam: object = life.view(etkinlik, now=t)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        yasam = _bos_gorunum()
    amaclar: tuple = ()
    try:
        from core.mind import will

        fn = getattr(will, "goals", None)
        amaclar = tuple(fn()) if callable(fn) else ()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
    try:
        from core.mind import autonomy

        ozerklik = bool(autonomy.enabled())   # D2: ozerklik.enabled VE task_engine VE kirmizi_cizgi.v1
    except (ImportError, AttributeError):
        _swallowed()
        ozerklik = False
    try:
        from core.mind import body_urge

        bos_monitor = bool(body_urge.empty_monitor())
    except (ImportError, AttributeError):
        _swallowed()
        bos_monitor = False
    try:
        ses = bool(initiative.lucy_audible())
    except (AttributeError, RuntimeError):
        _swallowed()
        ses = False
    ton = _eray_tonu(t)
    with _LOCK:
        cur = _S.simdiki
    return Durum(
        now=t, kaynak=str(kaynak), olgun=frozenset(olgun), olaylar=tuple(olaylar), ctx=ctx,
        duzey=MappingProxyType(duzey), alicilik=MappingProxyType(alicilik), beden_alicilik=beden,
        zemin=MappingProxyType(dict(zemin)), varlik=varlik, duygu=MappingProxyType(duygu), sikilma=sikilma,
        enerji=float(duygu.get("energy", 0.7)), yorgunluk=float(duygu.get("speech_fatigue", 0.0)),
        eray_etkinlik=etkinlik, eray_tonu=ton, simdiki=cur, yasam=yasam, amaclar=amaclar,
        # Görev motoru `autonomy.enabled()` içinde okunur; arbiter task_engine'i içe aktarmaz (ön-uçuş kuralı 7).
        ozerklik=ozerklik, gorev_motoru=ozerklik, bos_monitor=bos_monitor, ses_caliyor=ses,
        beden_yorgunlugu=_beden_yorgunlugu(t), an_gucu=an, eray_tonlari=_tonlar(ton),
        kalkis_alicilik=kalkis)


# ---------------------------------------------------------------- kapılar ve puan
def _kapi(s: Secenek, d: Durum) -> bool:
    if s.yap is None or s.tur not in TURLER:
        return False
    cur = d.simdiki
    surdurulen = cur is not None and cur.secenek.ad == s.ad
    if cur is not None and not surdurulen and not cur.secenek.bolunebilir and cur.secenek.tur == s.tur:
        return False   # bölünemeyen iş aynı türden başkasına yer bırakmaz
    if s.tur == "soz":
        if not s.kanal or s.kanal not in d.olgun:
            return False
        if (d.zemin or {}).get("holder") in ("eray", "lucy"):
            return False   # tek kesin kural (ADR-044)
        if d.varlik != "present" or d.ses_caliyor:
            return False
    elif s.tur == "beden":
        if not (d.kalkis_alicilik if s.kalkis else d.beden_alicilik) > 0.0:
            return False
    elif s.tur == "ifade":
        # Y1.5: ifade (bakış, jest) birinin görmesi içindir: Eray yokken ya da görüşmedeyken yok.
        if d.varlik != "present" or d.eray_etkinlik == "görüşme":
            return False
    elif s.tur == "el":
        if not (d.ozerklik and d.gorev_motoru):
            return False
    if s.tur == "hic" or surdurulen:
        return True
    return bool(set(s.tetik) & (set(d.olgun) | set(d.olaylar)))


def _puanla(s: Secenek, d: Durum, p: dict) -> _Puan:
    egriler = p.get("egriler") or {}
    gerekli: list = []
    katki: list = []
    for b in s.bilesenler:
        if not isinstance(b, Bilesen):
            continue
        u = utility.uygula(utility.egri(egriler.get(b.ad), _YEDEK_EGRI), _birim(b.x))
        (katki if b.kip == "katki" else gerekli).append((b.ad, u, str(b.neden or "")))
    taban = utility.birlestir([u for _, u, _ in gerekli], s.birlesim if s.birlesim in ("ve", "veya") else "ve") \
        if gerekli else 1.0
    sifirlayan = None
    if taban <= 0.0 and gerekli:
        ad, _, neden = min(gerekli, key=lambda g: g[1])
        sifirlayan = (ad, neden)
    carpan = 1.0
    for _, u, _ in katki:
        carpan *= 1.0 + u
    onem_tablo = p.get("onem") or {}
    onem = float(onem_tablo.get(s.onem, 1.0)) if s.onem else 1.0
    if not math.isfinite(onem) or onem < 0.0:
        onem = 0.0
    surdurme = 0.0
    cur = d.simdiki
    if cur is not None and cur.secenek.ad == s.ad:
        g = d.yasam
        sevgi = float((getattr(g, "sevgi", {}) or {}).get(s.etkinlik, 0.5)) if s.etkinlik else 0.5
        doyma = float((getattr(g, "doyma", {}) or {}).get(s.etkinlik, 0.0)) if s.etkinlik else 0.0
        surdurme = _birim(p.get("momentum", 0.5)) * _birim(sevgi) * (1.0 - _birim(doyma))
    skor = onem * taban * carpan * (1.0 + surdurme)
    if not math.isfinite(skor) or skor < 0.0:
        skor = 0.0
    return _Puan(s, skor, gerekli, katki, sifirlayan)


def _gerekce(sec: _Puan, ikinci: _Puan | None) -> tuple[str, str]:
    """(neden_tr, ikincinin engeli). Sayı içeren ya da boş neden sözü atlanır."""
    adaylar = [(ad, u, n) for ad, u, n in sec.gerekli + sec.katki if n and u > 0.0 and _sayisiz(n)]
    adaylar.sort(key=lambda g: -g[1])
    parca = []
    for _, _, n in adaylar:
        if n not in parca:
            parca.append(n)
        if len(parca) == 2:
            break
    metin = "; ".join(parca)
    engel = ""
    if ikinci is not None:
        if ikinci.sifirlayan is not None:
            engel = ikinci.sifirlayan[1] if _sayisiz(ikinci.sifirlayan[1]) else ""
        elif ikinci.gerekli:
            _, _, n = min(ikinci.gerekli, key=lambda g: g[1])
            engel = n if _sayisiz(n) else ""
        ip = ikinci.secenek.ipucu
        if ip and _sayisiz(ip):
            ek = f"{ip} da aklından geçti" + (f" ama {engel}" if engel else "")
            metin = f"{metin} — {ek}" if metin else ek
    return metin, engel


def _amac_bul(s: Secenek, amaclar: tuple) -> str:
    """Seçeneğin yaradığı amaç: reklamcı verdiyse o; yoksa `amac` bileşeni taşıyorsa ilgili en güçlü amaç."""
    if s.amac_id:
        return str(s.amac_id)
    if not any(isinstance(b, Bilesen) and b.ad == "amac" for b in s.bilesenler):
        return ""
    keys = {k for k in (s.etkinlik, s.ad.rsplit(":", 1)[-1]) if k}
    best, guc = "", 0.0
    for g in amaclar or ():
        if not isinstance(g, Mapping) or not g.get("id") or not keys & {str(k) for k in (g.get("ilgili") or ())}:
            continue
        x = _birim(g.get("guc"))
        if x > guc:
            best, guc = str(g["id"]), x
    return best


def _yeni_secim(sec: _Puan, puanlar: list, d: Durum, bant: float, keskinlik: float,
                rng: random.Random | None = None) -> Secim:
    digerleri = [q for q in puanlar if q is not sec]
    yasayan = sorted((q for q in digerleri if q.skor > 0.0), key=lambda q: -q.skor)
    ikinci = yasayan[0] if yasayan else next((q for q in digerleri if q.sifirlayan is not None), None)
    neden_tr, engel = _gerekce(sec, ikinci)
    esik = max((q.skor for q in puanlar), default=0.0) * (1.0 - bant)
    yedekler = tuple(q for q in yasayan if q.skor >= esik)
    return Secim(id=uuid.uuid4().hex[:12], secenek=sec.secenek, skor=sec.skor, neden_tr=neden_tr,
                 ikinci=ikinci.secenek.ad if ikinci is not None else "", ikinci_engel=engel, olgun=d.olgun,
                 olaylar=d.olaylar, kaynak=d.kaynak, at=d.now, eray_etkinlik=d.eray_etkinlik, yedekler=yedekler,
                 bant=bant, keskinlik=keskinlik, amac_id=_amac_bul(sec.secenek, d.amaclar), amaclar=tuple(d.amaclar),
                 rng=rng)


def _kayit(s: Secim, puan: _Puan | None = None) -> dict:
    bilesen = {} if puan is None else {ad: round(u, 4) for ad, u, _ in puan.gerekli + puan.katki}
    return {"id": s.id, "at": s.at, "secilen": s.secenek.ad, "tur": s.secenek.tur, "etkinlik": s.secenek.etkinlik,
            "ipucu": s.secenek.ipucu, "skor": round(s.skor, 4), "bilesenler": bilesen, "ikinci": s.ikinci,
            "ikinci_engel": s.ikinci_engel, "tetikler": sorted(set(s.olgun) | set(s.olaylar)), "kaynak": s.kaynak,
            "neden_tr": s.neden_tr, "sonuc": "", "kanitli": False, "deneyim_id": "",
            "yansitir": s.secenek.yansitir}


def _kayit_guncelle(secim_id: str, **alan) -> None:
    with _LOCK:
        for r in reversed(_S.halka):
            if r.get("id") == secim_id:
                r.update(alan)
                return


def _sec(puanlar: list, bant: float, keskinlik: float, rng: random.Random) -> _Puan | None:
    adlar = {f"{i}": q for i, q in enumerate(puanlar)}
    sec = utility.sec([utility.Puanli(k, q.skor) for k, q in adlar.items()], bant, keskinlik, rng)
    return adlar.get(sec.ad) if sec is not None else None


# ---------------------------------------------------------------- karar
def karar(olgun: Iterable[str] = (), olaylar: Iterable[str] = (), kaynak: str = "tick", ctx=None,
          now: float | None = None, rng: random.Random | None = None, _durum: Durum | None = None,
          an_gucu: float = 0.0) -> Secim | None:
    """Tek karar. Sigorta kapalı, uçuş meşgul, tetik yok (olgunlaşma da olay da yok) ya da hiçbir seçenek
    tartılamadı → None (dürtü harcanmaz). `_durum`: test kancası (elle kurulmuş anlık görüntü)."""
    if not _bayrak_acik():
        return None
    if not _UCUS.acquire(blocking=False):
        return None
    try:
        d = _durum if _durum is not None else durum_al(olgun, olaylar, kaynak, ctx, now, an_gucu=an_gucu)
        if not d.olgun and not d.olaylar:
            return None   # karar anı yok: aklına bir şey gelmedi, bir şey de olmadı (saat tetik değildir)
        with _LOCK:
            reklamcilar = list(_S.reklamcilar.items())
        secenekler: list[Secenek] = []
        gorulen: set[str] = set()
        for ad, fn in reklamcilar:
            ok, cikti = _korumali(f"reklamcı {ad}", lambda f=fn: list(f(d) or ()))
            if not ok:
                continue
            for s in cikti:
                if not isinstance(s, Secenek) or s.ad in gorulen:
                    continue
                gorulen.add(s.ad)
                secenekler.append(s)
        p = _yasam_p()
        puanlar = [_puanla(s, d, p) for s in secenekler if _kapi(s, d)]
        if not puanlar:
            return None
        bant = _birim(p.get("taban_bant", 0.15)) * (1.0 + float(p.get("kararsizlik", 1.0) or 0.0)
                                                     * _birim(d.duygu.get("playful", 0.0)))
        bant = min(max(bant, 0.0), 0.5)   # mühendislik sigortası (utility de kırpar)
        keskinlik = float(p.get("keskinlik", 2.0) or 1.0)
        zar = rng or _RNG
        sec = _sec(puanlar, bant, keskinlik, zar)
        if sec is None:
            return None
        secim = _yeni_secim(sec, puanlar, d, bant, keskinlik, zar)
        with _LOCK:
            _S.halka.append(_kayit(secim, sec))
        return secim
    finally:
        _UCUS.release()


# ---------------------------------------------------------------- yürütme
def _harca(secim: Secim, sonuc: str, koru: frozenset = frozenset()) -> None:
    """Dürtülerin harcanması (yalnız initiative API'si; D4). Konuşma kanalını VoiceGate harcar. `koru`: aynı kararda
    önce reddedilen seçimin kanalları — onları VoiceGate/note_moved zaten karara bağladı ya da hazır beklemeli."""
    from core.mind import initiative

    s = secim.secenek
    soz = _soz_kanallari()
    if sonuc in ("yapildi", "basladi"):
        for kanal, pay in dict(s.tatmin).items():
            if kanal in soz:
                continue
            _korumali(f"satisfy {kanal}", initiative.satisfy, kanal, pay)
        dokunma = set(dict(s.tatmin)) | ({s.kanal} if s.kanal else set())
    elif sonuc == "bos":
        dokunma = {s.kanal} if s.kanal in soz else set()
    else:
        return
    for kanal in sorted(secim.olgun):
        if kanal not in dokunma and kanal not in koru:
            _korumali(f"pass_over {kanal}", initiative.pass_over, kanal)


def _calistir(secim: Secim) -> Sonuc:
    """Yürütücüyü çalıştır. Söz seçeneği yürütülmeden ÖNCE bekleyen söz olarak yazılır: tick yürütücüsü sözü eşzamanlı
    söyler ve VoiceGate'in `spoke` kanıtı (`note_speech_outcome`) yürütücü dönmeden gelir (D4). Söz başlamadıysa
    (engellendi/bos) bekleyen kayıt silinir."""
    yap = secim.secenek.yap
    if yap is None:
        return Sonuc("engellendi", "yürütücü yok")
    s = secim.secenek
    if s.surer:
        with _LOCK:
            _S.baslatiliyor[s.ad] = secim.id   # bitiş olayı simdiki kurulmadan gelirse kaybolmasın (yurut_secim)
    soz = s.tur == "soz" and bool(s.kanal)
    if soz:
        with _LOCK:
            _S.bekleyen_soz[s.kanal] = secim
            _S.calisan.add(secim.id)
    ok, out = _korumali(f"yürütücü {secim.secenek.ad}", yap, secim)
    if not ok:
        out = Sonuc("engellendi", "yürütücü hatası")
    elif not isinstance(out, Sonuc) or out.durum not in SONUCLAR:
        _log("error", f"yürütücü {secim.secenek.ad}: geçersiz sonuç {out!r}")
        out = Sonuc("engellendi", "yürütücü geçersiz sonuç verdi")
    with _LOCK:
        _S.calisan.discard(secim.id)
        vg = _S.soz_sonucu.pop(secim.id, "") if soz else ""
    if soz and out.durum == "engellendi" and vg:
        # VoiceGate söz yolunu çalıştırıp kanalı karara bağladı ([SESSIZ], tekrar, bayat, teslim): bu bir ret değil.
        # `bos` → yeniden seçim yok, kanal ikinci kez harcanmaz; `spoke` kanıtı varsa yapıldı.
        out = Sonuc("yapildi", "söylendi") if vg == "spoke" else Sonuc("bos", "söz sessiz kaldı")
    if soz and out.durum not in ("yapildi", "basladi"):
        with _LOCK:
            if _S.bekleyen_soz.get(s.kanal) is secim:
                _S.bekleyen_soz.pop(s.kanal, None)
    return out


def _yeniden_sec(secim: Secim) -> Secim | None:
    yedek = [q for q in secim.yedekler if q.secenek.ad != secim.secenek.ad]
    if not yedek:
        return None
    sec = _sec(yedek, secim.bant, secim.keskinlik, secim.rng or _RNG)
    if sec is None:
        return None
    ikinci = next((q for q in yedek if q is not sec), None)
    neden_tr, engel = _gerekce(sec, ikinci)
    yeni = Secim(id=uuid.uuid4().hex[:12], secenek=sec.secenek, skor=sec.skor, neden_tr=neden_tr,
                 ikinci=ikinci.secenek.ad if ikinci is not None else "", ikinci_engel=engel, olgun=secim.olgun,
                 olaylar=secim.olaylar, kaynak=secim.kaynak, at=secim.at, eray_etkinlik=secim.eray_etkinlik,
                 bant=secim.bant, keskinlik=secim.keskinlik, amac_id=_amac_bul(sec.secenek, secim.amaclar),
                 amaclar=secim.amaclar, olcum=secim.olcum, rng=secim.rng)
    with _LOCK:
        _S.halka.append(_kayit(yeni, sec))
    return yeni


def _deneyim_ac(secim: Secim, kanit: str) -> None:
    s = secim.secenek
    if not s.etkinlik:
        return
    # Açılış ölçümü: keyif bunun kapanıştakiyle farkından (kanıt; spec §6). Yürütücüden ÖNCE alınmış olanı kullan:
    # yürütücünün kendi rahatlatması (ör. gezinmenin `engaged`) "sonra sıkılma arttı" diye keyfi eksiye çekmesin.
    olcum = secim.olcum if secim.olcum is not None else _olc()
    try:
        from core.mind import life

        secim.deneyim_id = life.note_done(s.etkinlik, secim.eray_etkinlik, kanit=kanit, amac_id=secim.amac_id,
                                          now=None)
        _kayit_guncelle(secim.id, deneyim_id=secim.deneyim_id)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        _log("error", f"deneyim açılamadı: {s.etkinlik}")
        return
    if not secim.deneyim_id:
        return
    tur = "soz" if s.tur == "soz" and s.kanal else "surer" if s.surer else "an"
    with _LOCK:
        _S.acik[secim.deneyim_id] = _Acik(secim.deneyim_id, secim.id, tur, *olcum, ad=s.ad)


# ---------------------------------------------------------------- deneyimin kapanışı ve keyif (Task 6; spec §3a, §6)
def _olc() -> tuple[float, float, float]:
    """(sıkılma, valens, oyunbazlık) şimdiki hali; okunamayan değer nötr (0) düşer. Arbiter kilidi dışında çağrılır."""
    sik = val = oyun = 0.0
    try:
        from core.mind import initiative

        sik = float(initiative.boredom())
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    try:
        from soul import mood

        st = mood.status() or {}
        val = float(st.get("valence") or 0.0)
        oyun = float((st.get("axes") or {}).get("playful") or 0.0)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
    return sik, val, oyun


def _al(turler: frozenset) -> list[_Acik]:
    """Bu türlerdeki açık deneyimleri kayıttan çıkar (her deneyim tam bir kez kapanır)."""
    with _LOCK:
        out = [a for a in _S.acik.values() if a.tur in turler]
        for a in out:
            _S.acik.pop(a.deneyim_id, None)
    return out


def _kapat(acik: list[_Acik], kanit: str, *, kesildi: bool = False, dogal_bitti: bool = False,
           cevapsizsa: bool = False) -> None:
    """Deneyimleri kanıtla kapat: `life.note_outcome(id, life.keyif(...))`. `cevapsizsa`: Eray'ın sözü gelmemiş
    olanlar cevapsız kapanır. Kilit dışında çağrılır."""
    if not acik:
        return
    sonra = _olc()
    try:
        from core.mind import life
    except ImportError:
        _swallowed()
        return
    for a in acik:
        try:
            g = life.KeyifGirdisi(a.sikilma, sonra[0], a.valens, sonra[1], a.oyunbaz, sonra[2],
                                  eray_arti=a.eray_arti, eray_eksi=a.eray_eksi, kesildi=kesildi,
                                  dogal_bitti=dogal_bitti, cevapsiz=cevapsizsa and not a.cevaplandi)
            life.note_outcome(a.deneyim_id, life.keyif(g), kanit=kanit)
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            _swallowed()
            _log("error", f"deneyim kapanamadı: {a.deneyim_id}")


_TANIMA_SINIR = {"etkinlik_bitti": "etkinlik_bitti", "sohbet_bitti": "sohbet_bitti", "varlik_yok": "eray_ayrildi"}


def _yansima(sinir: str) -> None:
    """Anlamlı bir sınır: yansıma gerekirse arka planda başlar (girdi yoksa çağrı yok; `life_review`)."""
    try:
        from core.mind import life_review

        life_review.maybe_review(sinir)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
        _log("error", f"yansıma başlatılamadı: {sinir}")
    kind = _TANIMA_SINIR.get(sinir)
    if kind:   # C6: acquaintance evaluation on the same boundary; no payload (D15), outside every lock
        try:
            from core.mind import acquaintance

            acquaintance.on_boundary(kind)
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
            _swallowed()
            _log("error", f"tanıma sınırı başlatılamadı: {sinir}")


def _sinir(neden: str) -> None:
    """Sohbet bitti / Eray uzaklaştı: söz deneyimleri kapanır (Eray'ın sözü gelmemişse cevapsız), yansıma sınırı."""
    _kapat(_al(frozenset({"soz"})), neden, cevapsizsa=True)
    _yansima(neden)


# Eray'ın tepkisi Anlama'dan gelir (`soul/affect.appraise`: tutum → `mood.signals_to_hits`; ön-uçuş D13). Sayılan
# türler: artı → şaka, sevgi, teşekkür, özür; eksi → hakaret (şiddetiyle), küçümseme, geçiştirme (ilgisizlik), kısa
# cevap. Bus `AFFECT_CHANGED` türleri EŞLENMEZ (kaynağı yok; oradaki `ignored` Lucy'nin kendi cevapsız seslenmesidir).
_ARTI = ("joke", "affection", "thanks", "apology")
_HAKARET_TAVAN = 3.0   # mühendislik: signals_to_hits hakareti 1..3 verir (1 + yuvarla(2·şiddet))


def _tepki(hits: Mapping) -> tuple[float, float]:
    def sayi(k: str) -> float:
        try:
            x = float(hits.get(k) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return x if math.isfinite(x) else 0.0

    arti = 1.0 if any(sayi(k) > 0.0 for k in _ARTI) else 0.0
    eksi = max(_birim(sayi("insult") / _HAKARET_TAVAN), 1.0 if sayi("ai_label") > 0.0 else 0.0,
               _birim(sayi("ignored")), _birim(sayi("short_reply")))
    return arti, eksi


def note_eray_reaction(hits: Mapping) -> None:
    """Eray'ın Lucy'ye sözü anlaşıldı (Anlama tutumu → tetikler): açık söz deneyimleri bu tepkiyle kapanır. Tepkisiz
    (nötr) anlaşılmış söz de bir cevaptır: deneyim Eray'dan işaretsiz kapanır."""
    if not isinstance(hits, Mapping):
        return
    arti, eksi = _tepki(hits)
    acik = _al(frozenset({"soz"}))
    for a in acik:
        a.cevaplandi = True
        a.eray_arti, a.eray_eksi = max(a.eray_arti, arti), max(a.eray_eksi, eksi)
    _kapat(acik, "Eray'ın tepkisi")


def note_user_turn() -> None:
    """Eray konuştu (`initiative.note_user_chat`): açık söz deneyimleri artık cevapsız sayılmaz. Kapanış tepkiyle
    (`note_eray_reaction`; Anlama sözden sonra da bitebilir) ya da sonraki sınırda."""
    with _LOCK:
        for a in _S.acik.values():
            if a.tur == "soz":
                a.cevaplandi = True


def note_silenced() -> None:
    """Eray susturdu / anlatımı kapattı (`soul/self_control`): açık söz deneyimleri kesilmiş olarak kapanır. Sözün
    metni buraya gelmez (karar Anlama'da verildi; ADR-043)."""
    _kapat(_al(frozenset({"soz"})), "Eray susturdu", kesildi=True)


def acik_deneyimler() -> list[dict]:
    """Teşhis/test: arbiter'in kanıtını tuttuğu açık deneyimler."""
    with _LOCK:
        return [dict(vars(a)) for a in _S.acik.values()]


def yurut(secim: Secim) -> Sonuc:
    """Seçileni yürüt. Yürütücü reddederse (engellendi) bant içi başka bir aday aynı kararda bir kez denenir (D8).
    yapildi/basladi → tatmin + olgun ama seçilmeyen kanallara kısmi tüketim + deneyim; bos → yalnız kısmi tüketim;
    engellendi → hiçbir dürtü harcanmaz. Her çağrıda tek `YASAM_KARAR` (kilit dışında)."""
    return yurut_secim(secim)[1]


def yurut_secim(secim: Secim) -> tuple[Secim, Sonuc]:
    """`yurut` ile aynı; ek olarak SON yürütülen seçimi verir (yeniden seçimde ilk seçilen değil). Kapı bunu okur:
    kendi söz seçeneği mi yürüdü, başka bir şey mi (ön-uçuş D5)."""
    # Anlık (beden/iç) deneyim sonraki kararda kapanır; söz deneyimi kararla kapanmaz (D13).
    _kapat(_al(frozenset({"an"})), "sonraki karar")
    with _LOCK:
        cur = _S.simdiki
    if cur is not None and secim.secenek.surer and cur.secenek.ad == secim.secenek.ad:
        # Süren işe devam: yeniden başlatılmaz, ikinci deneyim/doyma açılmaz, `simdiki` ve açık deneyimi korunur.
        out = Sonuc("yapildi", "sürüyor")
        _kayit_guncelle(secim.id, sonuc=out.durum, deneyim_id=cur.deneyim_id)
        _harca(secim, out.durum)
        _yayinla(secim, out)
        return secim, out
    son = secim
    koru: frozenset = frozenset()
    secim.olcum = _olc()   # yürütücüden önceki hal (keyfin açılış ölçümü)
    try:
        out = _calistir(secim)
        if out.durum == "engellendi":
            _kayit_guncelle(secim.id, sonuc="engellendi")
            alt = _yeniden_sec(secim)
            if alt is not None:
                # Reddedilen ilk seçimin kanalları yeni seçimin kısmi tüketimine girmez: ret harcamaz, hazır bekler.
                ilk = secim.secenek
                koru = frozenset(dict(ilk.tatmin)) | ({ilk.kanal} if ilk.kanal else frozenset())
                son = alt
                out = _calistir(alt)
        _kayit_guncelle(son.id, sonuc=out.durum)
        s = son.secenek
        if out.durum in ("yapildi", "basladi", "bos"):
            _harca(son, out.durum, koru)
        if out.durum in ("yapildi", "basladi"):
            if not (s.tur == "soz" and s.kanal):
                # Söz deneyimi yalnız kanıtla açılır: VoiceGate `spoke` bildirince (note_speech_outcome; D4). Bekleyen
                # söz kaydı yürütücüden önce yazıldı (`_calistir`).
                _deneyim_ac(son, out.kanit)
                _kayit_guncelle(son.id, kanitli=True)
            _surdur(son)
    finally:
        with _LOCK:
            for q in (secim, son):
                if _S.baslatiliyor.get(q.secenek.ad) == q.id:
                    _S.baslatiliyor.pop(q.secenek.ad, None)
            erken = son.secenek.ad in _S.erken_bitti
            _S.erken_bitti.discard(secim.secenek.ad)
            _S.erken_bitti.discard(son.secenek.ad)
    _yayinla(son, out)
    if erken and son.secenek.surer and out.durum in ("yapildi", "basladi"):
        bitti(son.id, kanit="kendi işi bitti")   # iş, simdiki kurulmadan bitmişti (bitiş olayı beklemede kaldı)
    return son, out


def _surdur(secim: Secim) -> None:
    s = secim.secenek
    with _LOCK:
        onceki = _S.simdiki
        devral = s.surer or (onceki is not None and onceki.secenek.tur == s.tur and s.tur != "hic")
        if onceki is not None and onceki.secenek.ad == s.ad:
            devral = False
        if devral and onceki is not None:
            _S.simdiki = None
        if s.surer:
            _S.simdiki = secim
    if devral and onceki is not None and onceki.secenek.bitir is not None:
        _korumali(f"bitir {onceki.secenek.ad}", onceki.secenek.bitir, onceki)


def _yayinla(secim: Secim, out: Sonuc) -> None:
    try:
        from core import bus

        # Y1.5: `deneyim_id` (C6 Task 3a) — açılan deneyimin kimliği; söz deneyimi VoiceGate `spoke`la sonra açılır →
        # o an "" (C6 kimliği `secim_id` ile `son_kararlar` halkasından okur). Ek alanlar: v1 tüketicileri bozulmaz.
        bus.publish(bus.YASAM_KARAR, v=SURUM, secenek=secim.secenek.ad, tur=secim.secenek.tur,
                    etkinlik=secim.secenek.etkinlik, neden=secim.neden_tr, kaynak=secim.kaynak, sonuc=out.durum,
                    deneyim_id=secim.deneyim_id, secim_id=secim.id)
    except (ImportError, AttributeError, ValueError):
        _swallowed()


def note_speech_outcome(kanal: str, outcome: str) -> None:
    """VoiceGate sonucu (initiative.release_floor/note_spoken'dan; Task 5 bağlar): `spoke` → bekleyen söz deneyimi
    açılır; `silent` → bekleyen düşer; `blocked` → söz hiç başlamadı, hazır istek gibi bekler."""
    try:
        from core.mind import initiative

        ch = initiative.channel_for(kanal) or str(kanal or "")
    except (ImportError, AttributeError):
        ch = str(kanal or "")
    if outcome == "blocked":
        return
    with _LOCK:
        secim = _S.bekleyen_soz.pop(ch, None)
        if secim is not None and secim.id in _S.calisan:
            _S.soz_sonucu[secim.id] = str(outcome)
    if secim is None or outcome != "spoke":
        return
    # Lucy yine konuştu: önceki söz deneyimi Eray'ın sözü gelmeden kaldıysa cevapsız kapanır (spec §3a).
    _kapat(_al(frozenset({"soz"})), "yeniden konuştu", cevapsizsa=True)
    _deneyim_ac(secim, "söylendi")
    _kayit_guncelle(secim.id, kanitli=True)


_KANITTAN = object()   # bitti(): keyif verilmedi → kanıttan hesaplanır


def bitti(secim_id: str, keyif: object = _KANITTAN, kanit: str = "") -> None:
    """Süren etkinliğin sonu: deneyim kapanır. Hâlâ süren (hakemin bırakmadığı) etkinlik doğal bitmiştir; hakem başka
    bir şeye geçtikten sonra gelen bitiş doğal değildir. `keyif` verilmezse kanıttan (`life.keyif`); None → öğrenmeden.
    Süren biterse olay kuyruğa düşer; her bitiş bir yansıma sınırıdır."""
    with _LOCK:
        cur = _S.simdiki
        bulunan = cur if cur is not None and cur.id == secim_id else None
        yansitir = _yansitir(bulunan.secenek) if bulunan is not None else _yansitir_kayit(secim_id)
        if bulunan is not None:
            _S.simdiki = None
        if bulunan is None:
            # Açık deneyim kaydı halkadan bağımsızdır (halka dönse de süren işin deneyimi bulunur).
            a = next((a for a in _S.acik.values() if a.secim_id == secim_id), None)
            if a is not None:
                did = a.deneyim_id
            else:
                rec = next((r for r in reversed(_S.halka) if r.get("id") == secim_id), None)
                did = str(rec.get("deneyim_id") or "") if rec else ""
        else:
            did = bulunan.deneyim_id
        acik = _S.acik.pop(did, None) if did else None
    if did and keyif is _KANITTAN:
        if acik is not None:
            _kapat([acik], kanit or "bitti", dogal_bitti=bulunan is not None)
    elif did:
        try:
            from core.mind import life

            k = float(keyif) if isinstance(keyif, (int, float)) else None
            life.note_outcome(did, k, kanit=kanit)
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
            _swallowed()
            _log("error", f"deneyim kapanamadı: {did}")
    if bulunan is not None:
        olay_bildir("etkinlik_bitti")
    if (did or bulunan is not None) and yansitir:
        _yansima("etkinlik_bitti")


_YANSITMAZ = frozenset({"beden", "ifade"})   # tür varsayılanı: yürüyüş/jest bitişi bir dönem sınırı değildir (Y1.5)


def _yansitir(s: Secenek) -> bool:
    return bool(s.yansitir) if s.yansitir is not None else s.tur not in _YANSITMAZ


def _yansitir_kayit(secim_id: str) -> bool:
    """Kilit altında: halkadaki kaydın türü (seçenek nesnesi artık elde değil). Kayıt yoksa yansıtır (eski davranış)."""
    rec = next((r for r in reversed(_S.halka) if r.get("id") == secim_id), None)
    if rec is None:
        return True
    y = rec.get("yansitir")
    return bool(y) if y is not None else str(rec.get("tur") or "") not in _YANSITMAZ


# ---------------------------------------------------------------- okuma
def son_kararlar(n: int = 8) -> list[dict]:
    with _LOCK:
        kayitlar = list(_S.halka)[-max(0, int(n)):] if n > 0 else []
        return [dict(r) for r in kayitlar]


def prompt_line(now: float | None = None) -> str:
    """Bilinç bloğu: yalnız en son kendiliğinden yapılan (hic değil; söz ise söylenmiş) ve gerekçesi. Sayı yok."""
    from core.mind import initiative

    t = time.time() if now is None else float(now)
    with _LOCK:
        rec = next((dict(r) for r in reversed(_S.halka)
                    if r.get("tur") != "hic" and r.get("sonuc") in ("yapildi", "basladi") and r.get("kanitli")),
                   None)
    if rec is None or not rec.get("ipucu"):
        return ""
    yas = t - float(rec.get("at") or 0.0)
    if yas < initiative.CHAT_RECENT_SEC:
        ne_zaman = "Az önce"
    elif yas < initiative.IDLE_SEC:
        ne_zaman = "Biraz önce"
    else:
        return ""
    neden = str(rec.get("neden_tr") or "")
    satir = f"{ne_zaman} kendiliğinden yaptığın: {rec['ipucu']}" + (f" ({neden})" if neden else "")
    return satir if _sayisiz(satir) else ""


def reset_for_tests() -> None:
    global _S
    with _LOCK:
        _S = _Hal()
        _RNG.seed("arbiter-test")


# ---------------------------------------------------------------- olay girişleri (dinleyici karar vermez; Task 5)
# Varlık değişimi, duygu değişimi ve Lucy'nin bir etkinliğinin bitişi birer karar anıdır: tür kuyruğa yazılır, bir
# sonraki tick hakeme taşır. Eray'ın ritmi (`life.note_eray_state`) tek yerden, initiative tick'inden yazılır
# (varlık otoritesini o an okur); dinleyici başka bir otoriteye yazmaz.
def _on_presence(new: str = "", **_p) -> None:
    olay_bildir("varlik")
    if new == "away":
        _sinir("varlik_yok")   # Eray uzaklaştı: cevapsız söz kapanır, yansıma sınırı (Task 6)


def _on_ozerk_is(durum: str = "", will_id: str = "", **_p) -> None:
    """Adım 4 kendi işi bitti (ön-uçuş D3): hakemin seçtiği `el:kendi_isi:<istek>` deneyimi kapanır."""
    if durum != "bitti" or not will_id:
        return
    ad = f"el:kendi_isi:{will_id}"
    with _LOCK:
        if ad in _S.baslatiliyor:
            _S.erken_bitti.add(ad)   # hâlâ başlatılıyor: yurut_secim simdiki kurulunca kapatır (yarış)
            return
        cur = _S.simdiki
        if cur is not None and cur.secenek.ad == ad:
            sid = cur.id
        else:
            a = next((a for a in _S.acik.values() if a.tur == "surer" and a.ad == ad), None)
            sid = a.secim_id if a is not None else ""
    if sid:
        bitti(sid, kanit="kendi işi bitti")


def _on_affect(**_p) -> None:
    olay_bildir("duygu")


def _on_activity(change: str = "", **_p) -> None:
    if change == "ended":
        olay_bildir("etkinlik_bitti")


try:
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="arbiter")
    _bus.subscribe(_bus.AFFECT_CHANGED, _on_affect, module="arbiter")
    _bus.subscribe(_bus.ACTIVITY_CHANGED, _on_activity, module="arbiter")
    _bus.subscribe(_bus.OZERK_IS, _on_ozerk_is, module="arbiter")
except (ImportError, AttributeError, ValueError):
    _swallowed()
try:
    from core.mind import motion as _motion  # noqa: F401  (import subscribes body fatigue to POSTURE_CHANGED at boot)
except ImportError:
    _swallowed()
