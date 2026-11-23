"""Dürtü motoru ve konuşma zemini — Lucy bir şeyi İSTEDİĞİ için yapar (ADR-044; vizyon §8A; Adım 3 tasarımı).

Lucy'nin kendiliğinden davranışları (yorum, seslenme, iç ses, anlatım, kıskançlık, öneri) saat, kota ya da sayaçla
yönetilmez. Her kanalda bir **dürtü düzeyi** vardır:

- **Birikme:** kaynak olaylar (ekranda bir an, sıkılma, duygu, Eray'ın yokluğu) `feed` ile düzeyi artırır.
- **Sönme:** düzey kendiliğinden, üstel olarak söner (`tau_sn`); söylenmeyen istek zamanla geçer.
- **Ateşleme:** olasılıklıdır, `p = 1 - exp(-k · düzey · alıcılık · dt)`. Alıcılığı (Eray'ın dikkat olasılığı, rica
  eğimi, konuşma yorgunluğu) çağıran hesaplar; burada yalnız çarpandır. Böylece Lucy bazen dakikalarca susar, bazen
  arka arkaya konuşur; iki ateşleme arasında sabit bir taban yoktur.
- **Tüketim:** söz söylenince (`spoke`) dürtü harcanır; model bakıp susmayı seçerse (`[SESSIZ]` → `silent`) kısmen
  harcanır; söz hiç başlamadıysa (`blocked`) harcanmaz.

**Konuşma zemini** (`floor_*`): zemin kimde (`eray` / `lucy` / `bos`) ve sohbetin canlılığı (her sözle doygunluğa
yaklaşır, sürekli söner). Tek kesin kural: zemin `eray` ya da `lucy` iken yeni kendiliğinden söz BAŞLAMAZ. Zemin
boşken canlı sohbette zayıf dürtü bekler, çok güçlü bir an araya girebilir (`zemin_esigi · canlılık`).
Kendiliğinden söz zemini **atomik talep** ile alır (`try_claim` → `claim_valid` sözden hemen önce → `release_claim`):
ateşleme ile sözün başlaması arasındaki yarışta iki kaynak üst üste konuşamaz, Eray araya girerse talep düşer.

Hızlar ve katsayılar yalnız `config/persona.yaml` → `ic_dunya:` altında durur (iç dünyanın doğal akışı, huy ayarı
değil) ve her gün küçük bir rastgele kayma alır (tohum = tarih). Bu modül saf durum + matematiktir: kendi iş parçacığı
yoktur; `initiative` tick'i ve olay girişleri sürer. Tek yazar burasıdır; durum modül `RLock`'u ile korunur.
"""
from __future__ import annotations

import copy
import math
import random
import threading
import time
import uuid

from core.jarvis_log import swallowed as _swallowed

CHANNELS = ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "hareket", "merak", "haber",
            "jest", "dalma")
# C5 G1: `dalma` (her mind drifting into a thought of her own; a silent channel, not speech) is appended LAST, after
# `jest`; boredom feeds it, a thought born through `inner_monologue.consider` spends part of it. Its parameters come
# from a separate drift stream (`_dalma`), so every earlier value keeps its drift.
# C5 G1: `jest` (the urge to gesture; a silent body channel) is appended LAST; its parameters come from a separate
# drift stream (`_jest`), so `_compute` and every earlier value keep their drift.
# Step 5 MM5: `haber` (something to tell Eray: a finished background job of his; the task engine's ResultDesk feeds
# it, the arbiter advertiser `gorevler` tells it in Lucy's own voice). A speech channel, appended LAST in CHANNELS and
# computed at the END of `_compute`, so the daily drift sequence of every earlier value stays the same.
_SONA_KANALLAR = ("haber",)
# Sessiz (beden) kanalları — CT1 B9 / C5 K1: söz değildir, konuşma zeminine TABİ DEĞİLDİR. İnsan dinlerken de kıpırdar;
# Eray konuşurken gezinmenin kabalığı zeminle değil alıcılıkla (`initiative.body_receptivity`, dinleme payı) gözetilir.
# `should_fire` zemin kuralını uygulamaz, `try_claim` hata verir, `floor_blocks` kanalsız ortalaması yalnız söz
# kanallarındandır. C4 `merak` (bakma isteği: ekrana bakmak söz değildir) bu kümeye girdi; C5 (`jest`) ekler.
# `hareket` parametreleri `_compute`'un SONUNDA, `merak` parametreleri ayrı `_merak` akışında hesaplanır
# (kayma dizisi korunur).
SESSIZ_KANALLAR = frozenset({"hareket", "merak", "jest", "dalma"})
# Body channels (C5): the two silent channels the body acts on (`initiative.body_receptivity`).
BEDEN_KANALLARI = frozenset({"jest", "hareket"})
SOZ_KANALLARI = tuple(ch for ch in CHANNELS if ch not in SESSIZ_KANALLAR)
HOLDERS = ("eray", "lucy", "bos")
OUTCOMES = ("spoke", "silent", "blocked")
_KEYS = ("tau_sn", "k", "kismi_tuketim", "zemin_esigi")

# Mühendislik: persona.yaml okunamaz ya da bir değer bozuksa motor çökmesin diye tek tip yedek. Gerçek değerler
# persona.yaml'dadır (test: her kanal orada tanımlı); bu yedek kanallara özgü bir kişilik taşımaz.
_YEDEK_KANAL = {"tau_sn": 120.0, "k": 0.02, "kismi_tuketim": 0.4, "zemin_esigi": 1.5}
_YEDEK_ZEMIN = {"canlilik_artis": 0.5, "canlilik_tau_sn": 45.0}
# Mühendislik: tick başına dosya durumu sorgulanmasın diye persona.yaml en çok bu sıklıkta yeniden denetlenir.
_YENIDEN_OKU_SN = 5.0
# Mühendislik sigortası (davranış sayısı DEĞİL): VoiceGate talebi bir hata yüzünden hiç bırakılmazsa Lucy sonsuza
# dek susmasın. LLM üretimi + teslim bundan çok kısadır (llm.timeout 60 sn); normalde talep `release_claim` ile biter.
_TALEP_SIGORTA_SN = 180.0
# Alıcılık ve besleme yedekleri (persona okunamazsa; gerçek değerler persona.yaml `ic_dunya`'da). Kişilik taşımaz.
_YEDEK_ALICILIK = {"varsayilan": 0.5, "etkilesim_tau_sn": 120.0, "yorgunluk": 0.5}
_YEDEK_BESLEME = {"ilginc_an": 1.0, "sikilma": 0.003, "sahne": 0.1, "ekran_olayi": 0.2, "anlatim": 0.3,
                  "anlatim_istegi": 1.0, "dusunce": 0.5}
_YEDEK_BESLEME_KISKANCLIK = {"rakip_ai": 1.0}
_YEDEK_BESLEME_IRADE = {"istek": 1.0, "istek_surekli": 0.0003}
_YEDEK_IRADE = {"istek_tau_sn": 10800.0, "unutma_esigi": 0.08}
# Son inceleme düzeltmeleri (Adım 3): retin isteğe etkisi, pazarlığın doğal bitişi, öneri sorusunun ömrü; konuşma
# yorgunluğunun sönmesi (soul/mood); sıkılmanın akışı (initiative); görmezden gelinen seslenme (alıcılık). Kişilik
# taşımaz; gerçek değerler persona.yaml `ic_dunya`'da. Hepsi `_compute`'un SONUNA eklenir (önceki kayma dizisi aynı).
_YEDEK_IRADE_RET = {"ret_etkisi": 0.4, "muzakere_esigi": 0.3, "oneri_bekleme_sn": 600.0}
_YEDEK_DUYGU = {"konusma_yorgunlugu_tau_sn": 1040.0}
_YEDEK_SIKILMA = {"tau_sn": 900.0}
_YEDEK_SIKILMA_ESIKLER = (0.4, 0.6, 0.8)
_YEDEK_SOZ_GIDERIR = {"seslenme": 0.6, "kiskanclik": 0.4, "ic_ses": 0.4, "oneri": 0.4}
_YEDEK_UMURSANMAMA = {"umursanmama": 0.5, "umursanmama_tau_sn": 1800.0}
_YEDEK_OZEL_SES = {"dusunce_tau_sn": 1800.0, "ukde_tau_sn": 43200.0, "unutma_esigi": 0.05, "dusunme": 1.0,
                   "tekrar_yenilik": 0.3, "girdi_tau_sn": 20.0, "guc_taban": 0.5, "guc_ic_durum": 0.5}
# C3 Duygu (Task 1): küslüğün doğuşu ve çözülmesi (soul/mood `kus`). Mühendislik yedeği; kişilik taşımaz, gerçek
# değerler persona.yaml `ic_dunya.kuslik`'te. `_compute`'un SONUNA eklenir (önceki kayma dizisi aynı kalır).
_YEDEK_KUSLIK = {"alinganlik": 2.5, "tau_sn": 1600.0, "esik": 0.4, "tekrar_derinlik": 1.0, "yakinlik_etkisi": 1.0,
                 "rica_etkisi": 0.5, "ofke_etkisi": 1.0, "onarim": 0.6, "sicaklik": 0.3, "oksama": 0.3}
# C3 Duygu (Task 3): laf sokma izinin sönmesi (soul/affect/grievances) ve umursanmamanın hafif kırgınlığı (soul/mood).
# Mühendislik yedeği; kişilik taşımaz. `_compute`'un SONUNA eklenir (önceki kayma dizisi aynı kalır).
_YEDEK_KUSLIK_IZ = {"sitem_izi_tau_sn": 480.0}
_YEDEK_DUYGU_KIRGINLIK = {"umursanmama_kirginlik": 0.2}
# C3 Duygu (Task 4): öfkeyle reddetmenin öfkeyi boşaltması (soul/mood.note_refusal). Mühendislik yedeği; kişilik
# taşımaz, gerçek değer persona.yaml `ic_dunya.ofke`'de. `_compute`'un SONUNA eklenir (önceki kayma dizisi aynı kalır).
_YEDEK_OFKE = {"ret_bosalma": 0.35}
# C3 Duygu (Task 5): kıskançlığın yakın bağda açtığı hafif kırgınlık (soul/affect/appraisal.rival). Mühendislik
# yedeği; kişilik taşımaz, gerçek değer persona.yaml `ic_dunya.kiskanclik`'te. `_compute`'un SONUNA eklenir (önceki
# kayma dizisi aynı kalır).
_YEDEK_KISKANCLIK = {"kirginlik": 0.15}
# CT1 B2: kıskançlık ilişkiden doğar (soul/jealousy_guard.note_preferred_other, note_ignored_for_rival). Mühendislik
# yedeği; kişilik taşımaz, gerçek değerler persona.yaml `ic_dunya.besleme`'de. `_compute`'un SONUNA eklenir (önceki kayma
# dizisi aynı kalır). `rakip_ai` (yukarıda) artık beslemez; kayma dizisi değişmesin diye yedekte durur.
_YEDEK_BESLEME_ILISKI = {"baskasini_tercih": 0.25, "yok_sayilma_rakip": 0.25}
# CT1 B9: hareket (beden) dürtüsü — sıkılma ve boş monitör besler; alıcılık Eray'ın etkinliğine göre görgü × dinleme
# payı. Mühendislik yedeği; kişilik taşımaz, gerçek değerler persona.yaml `ic_dunya.hareket` / `besleme`'de.
# `_compute`'un SONUNA eklenir (önceki kayma dizisi aynı kalır).
_YEDEK_BESLEME_HAREKET = {"hareket_sikilma": 0.005, "hareket_bos_ekran": 0.0015}
_YEDEK_HAREKET = {"varsayilan": 0.5, "dinleme_payi": 0.1, "bos_ekran_tercihi": 2.0}
# E2E 2026-11-21: Eray'ın gezinme daveti ("dolaş istersen") hareket dürtüsünü bir kez besler (izin yalnız "yerinde dur"
# kuralını kaldırıyordu; Lucy "bir tur atayım" deyip yürümüyordu). Mühendislik yedeği; gerçek değer persona `besleme`.
_YEDEK_BESLEME_DAVET = {"hareket_davet": 2.5}
# C3 Duygu (Task 6): ukdenin ruh hâlinde bıraktığı burukluk (soul/mood.note_ukde, `ukde_izi`). Mühendislik yedeği;
# kişilik taşımaz, gerçek değerler persona.yaml `ic_dunya.ukde`'de. `_compute`'un SONUNA eklenir (önceki kayma dizisi
# — CT1 hareket dahil — aynı kalır).
_YEDEK_UKDE = {"anlik": 0.15, "iz": 0.25, "burukluk_tau_sn": 3600.0}
# C3 Duygu (Task 7): tavır ve küslüğün yüzde / seste görünüşü (soul/affect/snapshot, core/mind/will.active_stance).
# Mühendislik yedeği; kişilik taşımaz, gerçek değerler persona.yaml `ic_dunya.ifade`'de. `_compute`'un SONUNA eklenir
# (önceki kayma dizisi — ukde dahil — aynı kalır).
_YEDEK_IFADE = {"tavir_tau_sn": 180.0, "kus_ses_kisma": 0.25}
# Adım 4 Görev 10: Eray yokken kendi işinin ateşlenme katsayısı (core/mind/autonomy; p = 1 - exp(-k · şiddet · dt)).
# Mühendislik yedeği; kişilik taşımaz, gerçek değer persona.yaml `ic_dunya.ozerklik`'te. Ayrı kayma akışı (`_ozerklik`).
_YEDEK_OZERKLIK = {"k": 0.001}
# Y1 yaşam motoru (ADR-058): seçimin iç dünya akışı (core/mind/arbiter, utility, life). Mühendislik yedeği; kişilik
# taşımaz, gerçek değerler persona.yaml `ic_dunya.yasam`'da. Ayrı kayma akışı (`_yasam`, ön-uçuş D14): `_compute`
# çıktısı ve var olan kayma dizisi birebir aynı kalır. Task 11 ayarlarsa buradaki yedek de aynalanır.
_YEDEK_YASAM: dict = {
    "onem": {"konus": 1.0, "takil": 1.0, "oner": 1.0, "gez": 1.0, "hatirla": 0.7, "kendi_isi": 1.0, "hic": 0.55,
             "hobi": 1.0},
    "momentum": 0.5,
    "taban_bant": 0.15,
    "kararsizlik": 1.0,
    "keskinlik": 2.0,
    "efor": {"hafif": 0.3, "orta": 0.6, "yorucu": 0.9},
    "egriler": {
        "istek": {"tur": "kuvvet", "a": 0.5},
        "alicilik": {"tur": "kuvvet", "a": 0.5},
        "gorgu": {"tur": "kuvvet", "a": 0.5},
        "sevgi": {"tur": "dogrusal", "a": 0.8, "b": 0.2},
        "doyma": {"tur": "ters_lojistik", "a": 8.0, "b": 0.6},
        "duygu_uyumu": {"tur": "dogrusal", "a": 1.0, "b": 0.0},
        "enerji_uyumu": {"tur": "dogrusal", "a": 0.6, "b": 0.4},
        "sessizlik": {"tur": "dogrusal", "a": 0.7, "b": 0.3},
        "aliskanlik": {"tur": "dogrusal", "a": 0.6, "b": 0.0},
        "amac": {"tur": "dogrusal", "a": 0.5, "b": 0.0},
        "bos_alan": {"tur": "dogrusal", "a": 0.5, "b": 0.0},
        "huzur": {"tur": "lojistik", "a": 8.0, "b": 0.6},
        "gorgu_baskisi": {"tur": "lojistik", "a": 8.0, "b": 0.7},
        "yorgunluk": {"tur": "lojistik", "a": 8.0, "b": 0.7},
    },
    "sevgi": {"n0": 3.0, "unutma_tau_sn": 1209600.0, "edinilen_tau_sn": 604800.0, "unutma_esigi": 0.1},
    "doyma": {"artis": 0.35, "tau_sn": 1800.0},
    "aliskanlik": {"tau_sn": 1209600.0, "ritim_genislik_sa": 1.5, "etkinlik_benzerlik": 0.3},
    "ritim": {"pay": 0.5, "alt": 0.45, "ust": 0.8, "guven_tau_gun": 4.0,
              "hareketlilik": {"oyun": 1.0, "lucy_ile": 1.0, "izliyor": 0.7, "geziniyor": 0.6, "diğer": 0.5,
                               "odaklı_iş": 0.5, "boşta": 0.2, "yok": 0.0}},
    "keyif": {"sikilma": 0.5, "duygu": 0.5, "eray": 1.0, "kesilme": 0.8, "dogal_bitis": 0.1, "cevapsiz": 0.3},
    "merak": {"zayif": 0.25, "orta": 0.45, "guclu": 0.65},
}
_YEDEK_IRADE_AMAC = {"amac_tau_sn": 604800.0}
# Mühendislik: 0..1 ölçekli değerler kaymayla 1'i aşmasın; bant sigortası (≤ 0.5) seçimi zara çevirmesin.
_YASAM_BIRIM = frozenset({"momentum", "sevgi.unutma_esigi", "doyma.artis", "aliskanlik.etkinlik_benzerlik",
                          "ritim.pay", "ritim.alt", "ritim.ust"})
_YASAM_BIRIM_TABLO = frozenset({"efor", "ritim.hareketlilik", "merak"})
_BANT_SIGORTA = 0.5

_LOCK = threading.RLock()
_RNG = random.Random()


def _blank() -> dict:
    return {
        "kanallar": {ch: {"duzey": 0.0, "t": 0.0, "neden": "", "besleme_at": 0.0} for ch in CHANNELS},
        "zemin": {"holder": "bos", "since": 0.0, "canlilik": 0.0, "t": 0.0, "son_konusan": "", "talep": None},
        "seed": None,          # test tohumu; None = bugünün tarihi
        "params_cache": None,  # (tohum, ham ic_dunya, sonuç, monotonik denetim anı)
    }


_S: dict = _blank()


# ---------------------------------------------------------------- parametreler (persona.yaml ic_dunya + günlük kayma)
def _raw() -> dict:
    try:
        from soul import persona

        return persona.ic_dunya()
    except ImportError:
        _swallowed()
        return {}


def _num(value: object, fallback: float, positive: bool = True) -> float:
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(x) or (positive and x <= 0) or x < 0:
        return fallback
    return x


def _seed() -> str:
    seed = _S["seed"]
    return str(seed) if seed is not None else time.strftime("%Y-%m-%d")


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _compute(raw: dict, seed: str) -> dict:
    drift = min(0.5, _num(raw.get("gunluk_kayma"), 0.0, positive=False))
    rng = random.Random(f"ic_dunya:{seed}")

    def jitter(x: float) -> float:
        return x * rng.uniform(1.0 - drift, 1.0 + drift) if drift else x

    kanallar_raw = _dict(raw.get("kanallar"))
    kanallar: dict = {}

    def kanal(ch: str) -> dict:
        src = _dict(kanallar_raw.get(ch))
        row = {key: jitter(_num(src.get(key), _YEDEK_KANAL[key], positive=key != "kismi_tuketim")) for key in _KEYS}
        row["kismi_tuketim"] = max(0.0, min(1.0, row["kismi_tuketim"]))
        return row

    for ch in SOZ_KANALLARI:   # sessiz kanallar en sonda (kayma dizisi korunur)
        if ch not in _SONA_KANALLAR:
            kanallar[ch] = kanal(ch)
    zsrc = _dict(raw.get("zemin"))
    zemin = {
        "canlilik_artis": max(0.0, min(1.0, jitter(_num(zsrc.get("canlilik_artis"), _YEDEK_ZEMIN["canlilik_artis"])))),
        "canlilik_tau_sn": jitter(_num(zsrc.get("canlilik_tau_sn"), _YEDEK_ZEMIN["canlilik_tau_sn"])),
    }
    # Alıcılık (Lucy'nin sezgisi: Eray onu duymaya ne kadar açık) ve besleme miktarları — aynı tek yer, aynı kayma.
    asrc = _dict(raw.get("alicilik"))
    alicilik: dict = {key: jitter(_num(asrc.get(key), fb)) for key, fb in _YEDEK_ALICILIK.items()}
    alicilik["varsayilan"] = min(1.0, alicilik["varsayilan"])
    alicilik["yorgunluk"] = min(1.0, alicilik["yorgunluk"])
    alicilik["etkinlik"] = {str(name): min(1.0, jitter(_num(val, alicilik["varsayilan"], positive=False)))
                            for name, val in _dict(asrc.get("etkinlik")).items()}
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME.items()}
    # Özel iç sesin (söylenmeyen düşünce, ukde) doğal sönmesi — core/mind/private_voice okur.
    osrc = _dict(raw.get("ozel_ses"))
    ozel_ses = {key: jitter(_num(osrc.get(key), fb)) for key, fb in _YEDEK_OZEL_SES.items()}
    # Kıskançlık beslemesi (Task 4) sona eklenir: önceki değerlerin günlük kayma dizisi değişmez.
    besleme.update({key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_KISKANCLIK.items()})
    # İrade (Task 5): öneri beslemesi ve isteklerin doğal sönmesi (core/mind/will) — yine sona: önceki dizi aynı kalır.
    besleme.update({key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_IRADE.items()})
    isrc = _dict(raw.get("irade"))
    irade = {key: jitter(_num(isrc.get(key), fb)) for key, fb in _YEDEK_IRADE.items()}
    irade["unutma_esigi"] = min(0.9, irade["unutma_esigi"])
    # Son inceleme düzeltmeleri — yine sona (önceki kayma dizisi aynı kalır).
    irade.update({key: jitter(_num(isrc.get(key), fb)) for key, fb in _YEDEK_IRADE_RET.items()})
    irade["ret_etkisi"] = min(1.0, irade["ret_etkisi"])
    irade["muzakere_esigi"] = min(0.95, max(irade["unutma_esigi"], irade["muzakere_esigi"]))
    dsrc = _dict(raw.get("duygu"))
    duygu = {key: jitter(_num(dsrc.get(key), fb)) for key, fb in _YEDEK_DUYGU.items()}
    ssrc = _dict(raw.get("sikilma"))
    sikilma: dict = {key: jitter(_num(ssrc.get(key), fb)) for key, fb in _YEDEK_SIKILMA.items()}
    bands_raw = ssrc.get("esikler")
    bands = [_num(b, -1.0, positive=False) for b in bands_raw] if isinstance(bands_raw, (list, tuple)) else []
    bands = sorted(min(0.99, jitter(b)) for b in bands if 0.0 < b < 1.0) or list(_YEDEK_SIKILMA_ESIKLER)
    sikilma["esikler"] = tuple(bands)
    gsrc = _dict(ssrc.get("soz_giderir"))
    sikilma["soz_giderir"] = {key: min(1.0, jitter(_num(gsrc.get(key), fb))) for key, fb in _YEDEK_SOZ_GIDERIR.items()}
    alicilik.update({key: jitter(_num(asrc.get(key), fb)) for key, fb in _YEDEK_UMURSANMAMA.items()})
    alicilik["umursanmama"] = min(1.0, alicilik["umursanmama"])
    # C3 Duygu: küslüğün akışı (soul/mood) — yine sona (önceki kayma dizisi aynı kalır).
    ksrc = _dict(raw.get("kuslik"))
    kuslik = {key: jitter(_num(ksrc.get(key), fb)) for key, fb in _YEDEK_KUSLIK.items()}
    kuslik["esik"] = min(0.95, kuslik["esik"])   # mühendislik: kaymayla eşik doygunluğun (1) üstüne çıkmasın
    # C3 Task 3 — yine sona (önceki kayma dizisi aynı kalır).
    kuslik.update({key: jitter(_num(ksrc.get(key), fb)) for key, fb in _YEDEK_KUSLIK_IZ.items()})
    duygu.update({key: jitter(_num(dsrc.get(key), fb)) for key, fb in _YEDEK_DUYGU_KIRGINLIK.items()})
    duygu["umursanmama_kirginlik"] = min(1.0, duygu["umursanmama_kirginlik"])   # mühendislik: doygunluk sigortası
    # C3 Task 4 — yine sona (önceki kayma dizisi aynı kalır).
    fsrc = _dict(raw.get("ofke"))
    ofke = {key: jitter(_num(fsrc.get(key), fb)) for key, fb in _YEDEK_OFKE.items()}
    ofke["ret_bosalma"] = min(0.95, ofke["ret_bosalma"])   # mühendislik: kaymayla öfke bir retle sıfırlanmasın
    # C3 Task 5 — yine sona (önceki kayma dizisi aynı kalır).
    jsrc = _dict(raw.get("kiskanclik"))
    kiskanclik = {key: jitter(_num(jsrc.get(key), fb)) for key, fb in _YEDEK_KISKANCLIK.items()}
    kiskanclik["kirginlik"] = min(1.0, kiskanclik["kirginlik"])   # mühendislik: doygunluk sigortası
    # CT1 B2 — yine sona (önceki kayma dizisi aynı kalır).
    besleme.update({key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_ILISKI.items()})
    # CT1 B9 — sessiz (beden) kanalları ve hareketin iç dünyası yine sona (önceki kayma dizisi aynı kalır).
    kanallar["hareket"] = kanal("hareket")   # `merak` ayrı `_merak` akışında (ön-uçuş B1): burada DEĞİL
    hsrc = _dict(raw.get("hareket"))
    hareket: dict = {key: jitter(_num(hsrc.get(key), fb)) for key, fb in _YEDEK_HAREKET.items()}
    hareket["varsayilan"] = min(1.0, hareket["varsayilan"])
    hareket["dinleme_payi"] = min(1.0, hareket["dinleme_payi"])
    hareket["gorgu"] = {str(name): min(1.0, jitter(_num(val, hareket["varsayilan"], positive=False)))
                        for name, val in _dict(hsrc.get("gorgu")).items()}
    besleme.update({key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_HAREKET.items()})
    # C3 Task 6 — ukde → burukluk, yine sona (önceki kayma dizisi aynı kalır).
    usrc = _dict(raw.get("ukde"))
    ukde = {key: jitter(_num(usrc.get(key), fb)) for key, fb in _YEDEK_UKDE.items()}
    ukde["anlik"] = min(1.0, ukde["anlik"])   # mühendislik: doygunluk sigortası (kaymayla 1'i aşmasın)
    ukde["iz"] = min(1.0, ukde["iz"])
    # C3 Task 7 — tavır / küslük ifadesi, yine sona (önceki kayma dizisi aynı kalır).
    fsrc_ifade = _dict(raw.get("ifade"))
    ifade = {key: jitter(_num(fsrc_ifade.get(key), fb)) for key, fb in _YEDEK_IFADE.items()}
    # Mühendislik: kaymayla kazanç ses çalarının alt sınırının (0.5; voice/speaker) altına inmesin.
    ifade["kus_ses_kisma"] = min(0.5, ifade["kus_ses_kisma"])
    # E2E 2026-11-21 — gezinme daveti, yine sona (önceki kayma dizisi aynı kalır).
    besleme.update({key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_DAVET.items()})
    # Step 5 MM5 — `haber` speech channel, last of all (the earlier drift sequence stays the same).
    for ch in _SONA_KANALLAR:
        kanallar[ch] = kanal(ch)
    return {"tohum": seed, "gunluk_kayma": drift, "zemin": zemin, "kanallar": kanallar, "alicilik": alicilik,
            "besleme": besleme, "ozel_ses": ozel_ses, "irade": irade, "duygu": duygu, "sikilma": sikilma,
            "kuslik": kuslik, "ofke": ofke, "kiskanclik": kiskanclik, "hareket": hareket, "ukde": ukde,
            "ifade": ifade}


def _ozerklik(raw: dict, seed: str) -> dict:
    """Adım 4 Görev 10: Eray yokken kendi işinin ateşleme katsayısı — günlük kayması AYRI bir akıştan (tohum
    `ozerklik:<gün>`). `_compute`'un ortak dizisine ve çıktısına girmez: var olan kanalların günlük kayması ve dizinin
    özeti değişmez (final dalga; ct1_motion altın dizisi). `params()["ozerklik"]` olarak okunur."""
    drift = min(0.5, _num(raw.get("gunluk_kayma"), 0.0, positive=False))
    rng = random.Random(f"ozerklik:{seed}")
    src = _dict(raw.get("ozerklik"))
    return {key: _num(src.get(key), fb) * (rng.uniform(1.0 - drift, 1.0 + drift) if drift else 1.0)
            for key, fb in _YEDEK_OZERKLIK.items()}


# C4 merak (ADR-051): persona okunamazsa yedekler (kişilik taşımaz; gerçek değerler persona.yaml `ic_dunya`'da).
_YEDEK_MERAK = {"sohbet_dikkati": 0.5, "sikilma_merak": 0.5, "alisma_artis": 0.3, "alisma_tau_sn": 120.0,
                "izleme_dikkati": 0.3, "ilgi_varsayilan": 0.4, "tepki_us": 2.0}
_MERAK_BIRIM = ("sohbet_dikkati", "izleme_dikkati", "ilgi_varsayilan")
_YEDEK_BESLEME_MERAK = {"merak_akis": 0.02, "bilinmeyen_sayfa": 1.0}
# Bir sahne hissinin (`[his: ...]`) birim şiddet başına duygu eksenlerine etkisi (soul/mood eksen adları; eksi olabilir).
# Kırgınlık ekseni yoktur: izlenen içeriğe duyulan sinir Eray'a karşı kırgınlık açmaz.
_YEDEK_SAHNE = {"heyecan": {"playful": 0.15, "energy": 0.1}, "sinir": {"anger": 0.12},
                "saskinlik": {"flustered": 0.15}, "uzuntu": {"energy": -0.08, "playful": -0.1},
                "keyif": {"playful": 0.12, "energy": 0.06}}


def _fin(value: object, fallback: float) -> float:
    """Sonlu sayı (eksi de olabilir; eğri katsayıları ve eksen etkileri için) ya da yedek."""
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    return x if math.isfinite(x) else fallback


def _merak(raw: dict, seed: str) -> dict:
    """C4 (ADR-051): merak kanalı, `merak` bölümü, besleme (`merak_akis`, `bilinmeyen_sayfa`) ve `duygu.sahne` —
    günlük kayması AYRI bir akıştan (tohum `merak:<gün>`; ön-uçuş B1). `_compute`'un ortak dizisine ve çıktısına
    girmez: var olan değerlerin kayması birebir aynı kalır. Bozuk/eksik değer yedeğe düşer; motor çökmez.
    `_params` bunu `kanallar.merak`, `merak`, `besleme.*` ve `duygu.sahne` olarak birleştirir."""
    drift = min(0.5, _num(raw.get("gunluk_kayma"), 0.0, positive=False))
    rng = random.Random(f"merak:{seed}")

    def jitter(x: float) -> float:
        return x * rng.uniform(1.0 - drift, 1.0 + drift) if drift else x

    src = _dict(_dict(raw.get("kanallar")).get("merak"))
    row = {key: jitter(_num(src.get(key), _YEDEK_KANAL[key], positive=key != "kismi_tuketim")) for key in _KEYS}
    row["kismi_tuketim"] = max(0.0, min(1.0, row["kismi_tuketim"]))
    msrc = _dict(raw.get("merak"))
    merak = {key: jitter(_num(msrc.get(key), fb)) for key, fb in _YEDEK_MERAK.items()}
    for key in _MERAK_BIRIM:
        merak[key] = min(1.0, merak[key])   # mühendislik: kaymayla pay 1'i aşmasın
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_MERAK.items()}
    ssrc = _dict(_dict(raw.get("duygu")).get("sahne"))
    sahne: dict = {}
    for his, fb_axes in _YEDEK_SAHNE.items():
        axes_src = _dict(ssrc.get(his))
        sahne[his] = {ax: jitter(_fin(axes_src.get(ax), fb)) for ax, fb in fb_axes.items()}
    return {"kanallar": {"merak": row}, "merak": merak, "besleme": besleme, "duygu": {"sahne": sahne}}


# C5 G1 jest (gesture urge): fallbacks only (no personality; real values in persona.yaml `ic_dunya.jest`,
# `kanallar.jest` and `besleme.jest_*`).
_YEDEK_JEST = {"varsayilan": 0.6, "dinleme_payi": 0.6, "dramatik_uyum": 0.6}
_YEDEK_BESLEME_JEST = {"jest_duygu": 0.05, "jest_oneri": 1.0, "jest_ilginc": 0.8}
_JEST_BIRIM = ("varsayilan", "dinleme_payi", "dramatik_uyum")
# C5 G1 dalma (mind-wandering urge): fallback only (real value in persona.yaml `besleme.dalma_sikilma`).
_YEDEK_BESLEME_DALMA = {"dalma_sikilma": 0.001}


# C6 recognition (rapport impressions) and emotionally weighted memory: fallbacks only (no personality; real values in
# persona.yaml `ic_dunya.tanima` / `ic_dunya.hatira` / `besleme.geri_cevrilme`).
_YEDEK_TANIMA = {"pekisme": 0.3, "zayiflama": 0.35, "unutma_esigi": 0.2}
_YEDEK_TANIMA_GUC = {"zayif": 0.35, "orta": 0.55, "guclu": 0.8}
_YEDEK_BESLEME_TANIMA = {"geri_cevrilme": 0.2}
_YEDEK_HATIRA = {"taban_tau_sn": 172800.0, "duygu_carpani": 25.0, "ayrinti_us": 2.0, "unutma_esigi": 0.15,
                 "anilma_artis": 0.5}
_YEDEK_HATIRA_ONEM = {"zayif": 0.2, "orta": 0.5, "guclu": 0.9}
# engineering: shares / thresholds on a 0..1 scale must not drift above 1
_TANIMA_BIRIM = ("pekisme", "zayiflama", "unutma_esigi")
_HATIRA_BIRIM = ("unutma_esigi",)


def _stream(raw: dict, prefix: str, seed: str):
    """Separate drift stream (seed `<prefix>:<day>`), like `_merak`: `_compute` and its drift sequence stay intact."""
    drift = min(0.5, _num(raw.get("gunluk_kayma"), 0.0, positive=False))
    rng = random.Random(f"{prefix}:{seed}")

    def jitter(x: float) -> float:
        return x * rng.uniform(1.0 - drift, 1.0 + drift) if drift else x

    return jitter


def _tanima(raw: dict, seed: str) -> dict:
    """C6: impression strengthening/weakening flow (`ic_dunya.tanima`) and the share-refusal jealousy feed
    (`besleme.geri_cevrilme`). Broken/missing values fall back; `_params` merges `tanima` and `besleme.*`."""
    jitter = _stream(raw, "tanima", seed)
    src = _dict(raw.get("tanima"))
    tanima: dict = {key: jitter(_num(src.get(key), fb)) for key, fb in _YEDEK_TANIMA.items()}
    for key in _TANIMA_BIRIM:
        tanima[key] = min(1.0, tanima[key])
    gsrc = _dict(src.get("guc"))
    tanima["guc"] = {key: min(1.0, jitter(_num(gsrc.get(key), fb))) for key, fb in _YEDEK_TANIMA_GUC.items()}
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_TANIMA.items()}
    return {"tanima": tanima, "besleme": besleme}


def _hatira(raw: dict, seed: str) -> dict:
    """C6 / T5b: memory fading flow (`ic_dunya.hatira`; strength = exp(-age / tau), tau = taban_tau *
    (1 + duygu_carpani * weight^2) * (1 + recall trace); details fade as strength^ayrinti_us)."""
    jitter = _stream(raw, "hatira", seed)
    src = _dict(raw.get("hatira"))
    hatira: dict = {key: jitter(_num(src.get(key), fb)) for key, fb in _YEDEK_HATIRA.items()}
    for key in _HATIRA_BIRIM:
        hatira[key] = min(1.0, hatira[key])
    osrc = _dict(src.get("onem"))
    hatira["onem"] = {key: min(1.0, jitter(_num(osrc.get(key), fb))) for key, fb in _YEDEK_HATIRA_ONEM.items()}
    return {"hatira": hatira}


# Y2 T1: someone looked into Lucy's own space (`soul/mood.apply_kurcalama`). Fallbacks only (no personality; real
# values in persona.yaml `ic_dunya.duygu.kurcalama*` / `besleme.kurcalama`). Axis rows are per unit strength and may
# be negative; `kirginlik` (grievance share), `soz` (speech-urge share) and `hatira` (memory weight) are 0..1.
_KURCALAMA_EKSEN = ("flustered", "anger", "hurt", "playful")
_KURCALAMA_PAY = ("kirginlik", "soz", "hatira")
_YEDEK_KURCALAMA = {
    "gunluk": {"flustered": 0.3, "anger": 0.1, "hurt": 0.15, "playful": -0.1, "kirginlik": 0.25, "soz": 1.0,
               "hatira": 0.8},
    "eser_bitmedi": {"flustered": 0.15, "anger": 0.12, "hurt": 0.08, "playful": -0.05, "kirginlik": 0.15, "soz": 0.9,
                     "hatira": 0.5},
    "eser": {"flustered": 0.12, "playful": 0.06, "soz": 0.6},
    "arsiv": {"flustered": 0.08, "anger": 0.03, "soz": 0.4},
    "diger": {"flustered": 0.08, "anger": 0.03, "soz": 0.4},
}
_YEDEK_KURCALAMA_DURUSTLUK = 0.3
_YEDEK_BESLEME_KURCALAMA = {"kurcalama": 1.0}


def _kurcalama(raw: dict, seed: str) -> dict:
    """Y2 T1: per-sub feeling rows of an intrusion into Lucy's own space (`ic_dunya.duygu.kurcalama.<sub>`), the
    honesty share of a confession (`duygu.kurcalama_durustluk`) and the speech feed (`besleme.kurcalama`). Separate
    drift stream (seed `kurcalama:<day>`): `_compute` output stays byte-identical. Broken values fall back."""
    jitter = _stream(raw, "kurcalama", seed)
    dsrc = _dict(raw.get("duygu"))
    ksrc = _dict(dsrc.get("kurcalama"))
    rows: dict = {}
    for sub, fb in _YEDEK_KURCALAMA.items():
        src = _dict(ksrc.get(sub))
        row: dict = {}
        for ax in _KURCALAMA_EKSEN:
            row[ax] = jitter(_fin(src.get(ax), float(fb.get(ax, 0.0))))
        for key in _KURCALAMA_PAY:
            row[key] = max(0.0, min(1.0, jitter(_num(src.get(key), float(fb.get(key, 0.0)), positive=False))))
        rows[sub] = row
    durustluk = max(0.0, min(1.0, jitter(_num(dsrc.get("kurcalama_durustluk"), _YEDEK_KURCALAMA_DURUSTLUK,
                                              positive=False))))
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_KURCALAMA.items()}
    return {"duygu": {"kurcalama": rows, "kurcalama_durustluk": durustluk}, "besleme": besleme}


def _jest(raw: dict, seed: str) -> dict:
    """C5 G1: the `jest` channel row, the `jest` section (receptivity by Eray's activity, listening share, how much
    vigour a dramatic gesture needs) and the `besleme.jest_*` feeds, from a separate drift stream (seed `jest:<day>`).
    `_params` merges them as `kanallar.jest`, `jest` and `besleme.*`."""
    jitter = _stream(raw, "jest", seed)
    src = _dict(_dict(raw.get("kanallar")).get("jest"))
    row = {key: jitter(_num(src.get(key), _YEDEK_KANAL[key], positive=key != "kismi_tuketim")) for key in _KEYS}
    row["kismi_tuketim"] = max(0.0, min(1.0, row["kismi_tuketim"]))
    jsrc = _dict(raw.get("jest"))
    jest: dict = {key: jitter(_num(jsrc.get(key), fb)) for key, fb in _YEDEK_JEST.items()}
    for key in _JEST_BIRIM:
        jest[key] = min(1.0, jest[key])   # engineering: shares on a 0..1 scale must not drift above 1
    jest["gorgu"] = {str(name): min(1.0, jitter(_num(val, jest["varsayilan"], positive=False)))
                     for name, val in _dict(jsrc.get("gorgu")).items()}
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_JEST.items()}
    return {"kanallar": {"jest": row}, "jest": jest, "besleme": besleme}


def _dalma(raw: dict, seed: str) -> dict:
    """C5 G1: the `dalma` channel row and the `besleme.dalma_sikilma` feed, from a separate drift stream (seed
    `dalma:<day>`). `_params` merges them as `kanallar.dalma` and `besleme.dalma_sikilma`."""
    jitter = _stream(raw, "dalma", seed)
    src = _dict(_dict(raw.get("kanallar")).get("dalma"))
    row = {key: jitter(_num(src.get(key), _YEDEK_KANAL[key], positive=key != "kismi_tuketim")) for key in _KEYS}
    row["kismi_tuketim"] = max(0.0, min(1.0, row["kismi_tuketim"]))
    bsrc = _dict(raw.get("besleme"))
    besleme = {key: jitter(_num(bsrc.get(key), fb)) for key, fb in _YEDEK_BESLEME_DALMA.items()}
    return {"kanallar": {"dalma": row}, "besleme": besleme}


# Tablo bölümleri: persona yeni bir anahtar ekleyebilir (yeni seçenek, eğri, Eray etkinliği). Diğer bölümler kapalıdır.
_YASAM_ACIK = frozenset({"onem", "efor", "egriler", "ritim.hareketlilik", "keyif", "merak"})


def _yasam(raw: dict, seed: str) -> dict:
    """Y1 (ADR-058): `ic_dunya.yasam` + `irade.amac_tau_sn` — günlük kayması AYRI bir akıştan (tohum `yasam:<gün>`;
    ön-uçuş D14). `_compute`'un ortak dizisine ve çıktısına girmez: var olan değerlerin kayması birebir aynı kalır.
    Bozuk/eksik değer yedeğe düşer; motor çökmez."""
    drift = min(0.5, _num(raw.get("gunluk_kayma"), 0.0, positive=False))
    rng = random.Random(f"yasam:{seed}")

    def jitter(x: float) -> float:
        return x * rng.uniform(1.0 - drift, 1.0 + drift) if drift else x

    def positive(key: str) -> bool:
        return key in ("n0", "keskinlik", "kararsizlik") or key.endswith(("tau_sn", "tau_gun", "_sa"))

    def curve(fb: dict | None, src: object) -> dict | None:
        s = _dict(src)
        tur = s.get("tur") if isinstance(s.get("tur"), str) and s.get("tur") else (fb or {}).get("tur")
        if not tur:
            return None
        out: dict = {"tur": str(tur)}
        for k in ("a", "b"):
            f = (fb or {}).get(k)
            if k in s or f is not None:
                out[k] = jitter(_fin(s.get(k), 0.0 if f is None else float(f)))
        return out

    def walk(fb: dict, src: dict, path: str) -> dict:
        out: dict = {}
        acik = path.rstrip(".") in _YASAM_ACIK
        keys = list(fb) + (sorted(k for k in src if isinstance(k, str) and k not in fb) if acik else [])
        for key in keys:
            p = f"{path}{key}"
            f, v = fb.get(key), src.get(key)
            if path == "egriler.":
                c = curve(f, v)
                if c is not None:
                    out[key] = c
            elif isinstance(f, dict):
                out[key] = walk(f, _dict(v), p + ".")
            elif f is None:
                x = _num(v, -1.0, positive=positive(key))
                if x < 0:
                    continue
                out[key] = jitter(x)
            else:
                out[key] = jitter(_num(v, float(f), positive=positive(key)))
            if key in out and isinstance(out[key], float):
                if p in _YASAM_BIRIM or path.rstrip(".") in _YASAM_BIRIM_TABLO:
                    out[key] = min(1.0, out[key])
        return out

    yasam = walk(_YEDEK_YASAM, _dict(raw.get("yasam")), "")
    yasam["taban_bant"] = min(_BANT_SIGORTA, yasam["taban_bant"])
    ritim = yasam["ritim"]
    ritim["alt"] = min(ritim["alt"], ritim["ust"])   # mühendislik: aralık ters dönmesin
    isrc = _dict(raw.get("irade"))
    irade = {key: jitter(_num(isrc.get(key), fb)) for key, fb in _YEDEK_IRADE_AMAC.items()}
    return {"yasam": yasam, "irade": irade}


def _params() -> dict:
    """Önbellekli iç sürüm (kopyasız; yalnız kilit altında okunur). Tohum değişince (gün dönünce) yeniden hesaplanır;
    persona.yaml düzenlemesi en geç `_YENIDEN_OKU_SN` içinde görülür."""
    seed, mono = _seed(), time.monotonic()
    cache = _S["params_cache"]
    if cache is not None and cache[0] == seed and mono - cache[3] < _YENIDEN_OKU_SN:
        return cache[2]
    raw = _raw()
    if cache is not None and cache[0] == seed and cache[1] == raw:
        _S["params_cache"] = (seed, cache[1], cache[2], mono)
        return cache[2]
    out = {**_compute(raw, seed), "ozerklik": _ozerklik(raw, seed)}
    yasam = _yasam(raw, seed)   # ayrı akış (D14): `_compute` çıktısı aynı kalır
    out["yasam"] = yasam["yasam"]
    out["irade"] = {**out["irade"], **yasam["irade"]}
    mk = _merak(raw, seed)   # ayrı akış (ön-uçuş B1): `_compute` çıktısı aynı kalır
    out["kanallar"]["merak"] = mk["kanallar"]["merak"]
    out["merak"] = mk["merak"]
    out["besleme"].update(mk["besleme"])
    out["duygu"]["sahne"] = mk["duygu"]["sahne"]
    tn = _tanima(raw, seed)   # separate streams (C6): `_compute` output stays the same
    out["tanima"] = tn["tanima"]
    out["besleme"].update(tn["besleme"])
    out["hatira"] = _hatira(raw, seed)["hatira"]
    kr = _kurcalama(raw, seed)   # Y2 T1, separate stream
    out["duygu"].update(kr["duygu"])
    out["besleme"].update(kr["besleme"])
    js = _jest(raw, seed)   # separate stream (C5 G1): `_compute` output stays the same
    out["kanallar"]["jest"] = js["kanallar"]["jest"]
    out["jest"] = js["jest"]
    out["besleme"].update(js["besleme"])
    dm = _dalma(raw, seed)   # separate stream (C5 G1): earlier values keep their drift
    out["kanallar"]["dalma"] = dm["kanallar"]["dalma"]
    out["besleme"].update(dm["besleme"])
    _S["params_cache"] = (seed, copy.deepcopy(raw), out, mono)
    return out


def _clone(x: object) -> object:
    """Fast deep copy for the params tree (dict/list/tuple of str/float only); hot path, ~30 calls per tick.
    Anything else falls back to `copy.deepcopy`."""
    t = type(x)
    if t is dict:
        return {k: _clone(v) for k, v in x.items()}  # type: ignore[attr-defined]
    if t is tuple or t is list:
        return t(_clone(v) for v in x)  # type: ignore[attr-defined]
    if t in (float, int, str, bool) or x is None:
        return x
    return copy.deepcopy(x)


def params() -> dict:
    """Bugünün iç dünya akışı: persona.yaml `ic_dunya` + günlük küçük kayma (tohum = tarih)."""
    with _LOCK:
        return _clone(_params())  # type: ignore[return-value]


def param(*keys: str) -> object:
    """One section/value of `params()` (e.g. `param("kuslik")`, `param("duygu", "konusma_yorgunlugu_tau_sn")`):
    copies only that subtree. Hot readers (several per tick) use this; copying the whole tree each time was most of
    the tick's CPU. Missing key -> KeyError, as with `params()[...]`."""
    with _LOCK:
        node: object = _params()
        for key in keys:
            node = node[key]  # type: ignore[index]
        return _clone(node)


def set_seed_for_tests(seed: object | None) -> None:
    """Günlük kayma tohumunu sabitle (None = bugünün tarihi) ve modülün yedek rastgele üretecini tohumla."""
    with _LOCK:
        _S["seed"] = seed
        _S["params_cache"] = None
        if seed is not None:
            _RNG.seed(f"urges:{seed}")


# ---------------------------------------------------------------- dürtüler
def _check_channel(channel: str) -> None:
    if channel not in CHANNELS:
        raise ValueError(f"bilinmeyen dürtü kanalı: {channel}")


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _decayed(channel: str, now: float) -> float:
    st = _S["kanallar"][channel]
    if st["duzey"] <= 0.0:
        return 0.0
    tau = _params()["kanallar"][channel]["tau_sn"]
    return float(st["duzey"] * math.exp(-max(0.0, now - st["t"]) / tau))


def _settle(channel: str, now: float) -> dict:
    """Düzeyi `now` anına sönmüş haliyle yaz (sonraki işlem bu andan başlar)."""
    st = _S["kanallar"][channel]
    st["duzey"], st["t"] = _decayed(channel, now), max(now, st["t"])
    return st


def feed(channel: str, amount: float, reason: str = "", now: float | None = None) -> None:
    """Dürtüyü besle (an, sıkılma, duygu…). Eksi ya da sonlu olmayan besleme yok sayılır."""
    _check_channel(channel)
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return
    if not math.isfinite(amt) or amt <= 0.0:
        return
    t = _now(now)
    with _LOCK:
        st = _settle(channel, t)
        st["duzey"] += amt
        st["besleme_at"] = t
        if reason:
            st["neden"] = " ".join(str(reason).split())[:160]


def level(channel: str, now: float | None = None) -> float:
    """Kanalın şu anki (sönmüş) dürtü düzeyi."""
    _check_channel(channel)
    t = _now(now)
    with _LOCK:
        return _decayed(channel, t)


def should_fire(channel: str, receptivity: float, dt: float, rng: random.Random | None = None,
                now: float | None = None) -> bool:
    """Bu `dt` aralığında dürtü söze/eyleme dönüşüyor mu? `p = 1 - exp(-k · düzey · alıcılık · dt)`.

    Zemin Eray'da ya da Lucy'de ise her zaman False (tek kesin kural). Canlı sohbette zayıf dürtü bekler. Ateşleme
    dürtüyü kendiliğinden harcamaz: sonucu çağıran `discharge` ile bildirir (söz / [SESSIZ] / bloklandı). Sessiz
    (beden) kanalları zemine tabi değildir (`SESSIZ_KANALLAR`); kabalığı alıcılık gözetir."""
    _check_channel(channel)
    t = _now(now)
    sessiz = channel in SESSIZ_KANALLAR
    with _LOCK:
        _expire_claim(t)
        if not sessiz and _S["zemin"]["holder"] in ("eray", "lucy"):
            return False
        try:
            rec, step = float(receptivity), float(dt)
        except (TypeError, ValueError):
            return False
        if not (math.isfinite(rec) and math.isfinite(step)) or rec <= 0.0 or step <= 0.0:
            return False
        lvl = _decayed(channel, t)
        if lvl <= 0.0 or (not sessiz and floor_blocks(lvl, channel=channel, now=t)):
            return False
        p = 1.0 - math.exp(-_params()["kanallar"][channel]["k"] * lvl * rec * step)
        return (rng or _RNG).random() < p


def discharge(channel: str, outcome: str, now: float | None = None) -> None:
    """Eylemin sonucu: `spoke` harcar, `silent` ([SESSIZ]) kısmen harcar, `blocked` harcamaz."""
    _check_channel(channel)
    if outcome not in OUTCOMES:
        raise ValueError(f"bilinmeyen sonuç: {outcome}")
    if outcome == "blocked":
        return
    t = _now(now)
    with _LOCK:
        st = _settle(channel, t)
        if outcome == "spoke":
            st["duzey"] = 0.0
        else:
            st["duzey"] *= 1.0 - _params()["kanallar"][channel]["kismi_tuketim"]


def tatmin(channel: str, pay: float, now: float | None = None) -> None:
    """Y1 (ADR-058): dürtünün bir payı giderildi — düzey × (1 − pay), pay 0..1'e sıkıştırılır. VoiceGate'in harcamadığı
    kanallar için (beden; ön-uçuş D4). Sonlu olmayan pay yok sayılır; bilinmeyen kanal hata."""
    _check_channel(channel)
    try:
        share = float(pay)
    except (TypeError, ValueError):
        return
    if not math.isfinite(share):
        return
    share = max(0.0, min(1.0, share))
    t = _now(now)
    with _LOCK:
        st = _settle(channel, t)
        st["duzey"] *= 1.0 - share


# ---------------------------------------------------------------- konuşma zemini
def _liveliness(now: float) -> float:
    z = _S["zemin"]
    if z["canlilik"] <= 0.0:
        return 0.0
    tau = _params()["zemin"]["canlilik_tau_sn"]
    return float(z["canlilik"] * math.exp(-max(0.0, now - z["t"]) / tau))


def _expire_claim(now: float) -> None:
    """Mühendislik sigortası: unutulmuş VoiceGate talebi zemini sonsuza dek tutmasın (kilit altında çağrılır)."""
    z = _S["zemin"]
    talep = z.get("talep")
    if talep is not None and now - float(talep["at"]) >= _TALEP_SIGORTA_SN:
        z["talep"] = None
        if z["holder"] == "lucy":
            z["holder"], z["since"] = "bos", now
        _log_note(f"zemin talebi sigortayla düştü ({talep['channel']})")


def _log_note(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("warn", "urges", msg, echo_console=False)
    except ImportError:
        _swallowed()


def floor_set(holder: str, now: float | None = None) -> None:
    """Zemin kimde: `eray` (Eray konuşuyor), `lucy` (Lucy'nin sohbet sırası), `bos`.

    Süren bir kendiliğinden söz talebi (`try_claim`) varken: `eray` ve `lucy` talebi düşürür (Eray araya girdi ya da
    sohbet cevabı önceliklidir; VoiceGate sözden hemen önce bunu görür). `bos` talebe dokunmaz — sohbet döngüsünün
    "sıra bitti" girdisi süren kendiliğinden sözü bozmaz; talep kendi sahibince bırakılır."""
    if holder not in HOLDERS:
        raise ValueError(f"bilinmeyen zemin sahibi: {holder}")
    t = _now(now)
    with _LOCK:
        z = _S["zemin"]
        _expire_claim(t)
        if z.get("talep") is not None:
            if holder == "bos":
                return
            z["talep"] = None
        if z["holder"] != holder:
            z["holder"], z["since"] = holder, t


def try_claim(channel: str, now: float | None = None) -> str:
    """Kendiliğinden söz başlamadan zemini ATOMİK al: zemin boşsa Lucy'ye geçer, talep jetonu döner; doluysa "".

    `should_fire` True ile sözün gerçekten başlaması arasındaki yarışı kapatır (iki kaynak aynı anda konuşamaz; Eray
    araya girerse `floor_set("eray")` talebi düşürür). Talep `release_claim` ile bırakılır. Sessiz (beden) kanalı söz
    değildir, zemin alamaz (hata)."""
    _check_channel(channel)
    if channel in SESSIZ_KANALLAR:
        raise ValueError(f"sessiz kanal zemin talep etmez: {channel}")
    t = _now(now)
    with _LOCK:
        _expire_claim(t)
        z = _S["zemin"]
        if z["holder"] != "bos" or z.get("talep") is not None:
            return ""
        token = f"{channel}:{uuid.uuid4().hex}"   # tohumlu üreteci tüketmez (istatistik testleri)
        z["talep"] = {"token": token, "channel": channel, "at": t}
        z["holder"], z["since"] = "lucy", t
        return token


def claim_valid(token: str, now: float | None = None) -> bool:
    """Talep hâlâ zeminin sahibi mi? (sözden hemen önceki yeniden denetim)"""
    if not token:
        return False
    with _LOCK:
        _expire_claim(_now(now))
        talep = _S["zemin"].get("talep")
        return bool(talep is not None and talep["token"] == token and _S["zemin"]["holder"] == "lucy")


def release_claim(token: str, spoke: bool, now: float | None = None) -> bool:
    """Talebi bırak: zemin boşa döner; söz söylendiyse sohbet canlılığı artar (`floor_note_turn("lucy")`).
    Talep zaten düşmüşse (Eray araya girdi, sigorta) hiçbir şeye dokunmaz ve False döner."""
    if not token:
        return False
    t = _now(now)
    with _LOCK:
        z = _S["zemin"]
        talep = z.get("talep")
        if talep is None or talep["token"] != token:
            return False
        z["talep"] = None
        if z["holder"] == "lucy":
            z["holder"], z["since"] = "bos", t
        if spoke:
            floor_note_turn("lucy", now=t)
        return True


def floor_note_turn(who: str, now: float | None = None) -> None:
    """Bir söz söylendi (Eray ya da Lucy): sohbetin canlılığı doygunluğa doğru artar."""
    if who not in ("eray", "lucy"):
        raise ValueError(f"bilinmeyen konuşan: {who}")
    t = _now(now)
    with _LOCK:
        z = _S["zemin"]
        cur = _liveliness(t)
        z["canlilik"] = cur + _params()["zemin"]["canlilik_artis"] * (1.0 - cur)
        z["t"], z["son_konusan"] = max(t, z["t"]), who


def floor_state(now: float | None = None) -> dict:
    """`{"holder", "liveliness", "since", "son_konusan"}` (canlılık 0..1, sönmüş haliyle)."""
    t = _now(now)
    with _LOCK:
        _expire_claim(t)
        z = _S["zemin"]
        talep = z.get("talep")
        return {"holder": z["holder"], "liveliness": _liveliness(t), "since": z["since"],
                "son_konusan": z["son_konusan"], "talep": talep["channel"] if talep else ""}


def floor_blocks(strength: float, channel: str | None = None, now: float | None = None) -> bool:
    """Zemin bu güçteki bir dürtüyü bekletir mi? Zemin `eray`/`lucy` → her zaman. Boşken: dürtü, kanalın
    `zemin_esigi` × sohbet canlılığından zayıfsa bekler (kanal verilmezse SÖZ kanallarının ortalama eşiği). Sonlu
    olmayan ya da sayı olmayan güç her zaman bekler (bozuk girdi zemini delemez). Sessiz (beden) kanalı zemine tabi
    değildir: hiç beklemez."""
    t = _now(now)
    try:
        s = float(strength)
    except (TypeError, ValueError):
        return True
    if not math.isfinite(s):
        return True
    if channel is not None and channel in SESSIZ_KANALLAR:
        return False
    with _LOCK:
        _expire_claim(t)
        if _S["zemin"]["holder"] in ("eray", "lucy"):
            return True
        kanallar = _params()["kanallar"]
        if channel is not None:
            _check_channel(channel)
            esik = kanallar[channel]["zemin_esigi"]
        else:
            esik = sum(kanallar[ch]["zemin_esigi"] for ch in SOZ_KANALLARI) / len(SOZ_KANALLARI)
        return s < esik * _liveliness(t)


# ---------------------------------------------------------------- teşhis / test
def snapshot(now: float | None = None) -> dict:
    """Bilinç / teşhis özeti: kanal düzeyleri ve son nedenleri, zemin, bugünün tohumu."""
    t = _now(now)
    with _LOCK:
        return {
            "kanallar": {ch: {"duzey": round(_decayed(ch, t), 4), "neden": _S["kanallar"][ch]["neden"],
                              "besleme_at": _S["kanallar"][ch]["besleme_at"]} for ch in CHANNELS},
            "zemin": floor_state(t),
            "tohum": _seed(),
        }


def reset_for_tests() -> None:
    with _LOCK:
        _S.clear()
        _S.update(_blank())
        _RNG.seed()
