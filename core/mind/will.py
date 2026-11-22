"""İrade — Lucy'nin kendi istekleri, önerisi, Eray'ın reddi, müzakere ve ukde (vizyon §8B, Ek D §2; Adım 3).

Lucy'nin aklına düşen bir istek (iç sesten doğar: `inner_monologue.think` → `desire`) bir **istek şiddeti** taşır ve
zamanla doğal olarak söner. İstek `oneri` dürtüsünü besler (`core/mind/initiative`); dürtü ateşlenince Lucy isteği
Eray'a kendi sözüyle önerir ve Bekleyen Sorular'da `oneri` türünde bir soru açılır (`propose`). Eray'ın cevabı Anlama
katmanından, KANITLA gelir (`Anlam.proposal_answer`: alıntı kelime sınırında sözde geçmeli, güven eşiği; kelime
yedeği yok — ADR-043). Kanıtsız ya da düşük güvenli söz hiçbir şeyi değiştirmez.

Durumlar: `acik` → `onerildi` → (`kabul` | `ertelendi` | `muzakere` → (`kabul` | `vazgecti` | `ukde`)) ; doğal sönme
`sondu`. Reddedilen istek SİLİNMEZ: `muzakere`ye geçer, Lucy tavrını (yağ çekme / tartışma / diretme / gönülsüz
geçiştirme) modelde, bağlamla seçer ve cevabına etiketle yazar (`note_reply` → `choose_stance`). Geçiştirmede ukde
kalır: kalıcıdır (bu dosya) ve özel iç sesin "Ukdelerin" satırında görünür (`private_voice` buradan okur; kopya yok).
Ukde ruh hâline de siner (C3): olay will kilidi bırakıldıktan sonra `affect.appraise(AffectEvent("ukde"))` ile duygu
otoritesine gider; burukluk (anlık keyif düşüşü + sönen iz) soul/mood'un kendi hissidir (`_flush_feelings`).
Tavır yüzde, hafif jestte ve seste görünür (C3 §5): seçilen tavır aynı yoldan, kilit bırakıldıktan sonra `will.stance`
olarak yayınlanır; ses tonu ve yüz `active_stance` ile buradan SALT OKUNUR okunur (kopya yok).

- **Sayaç yok** (ADR-044): kaç kez diretileceği, ne zaman bırakılacağı yazılmaz; isteğin şiddeti, duygu ve
  izlenimler belirler. Sönme hızları yalnız `config/persona.yaml` → `ic_dunya.irade` (günlük kaymalı).
- **Öneri yalnız sözdür:** bu modül hiçbir araç çağırmaz, hiçbir iş başlatmaz. `kabul` yalnız bir kayıttır; bir işin
  yapılması yine Eray'ın açık isteğinden ve olağan izin yollarından geçer.
- **K1:** Ret bağlar — Eray uzaktayken de. Reddedilmiş istek `may_pursue` ile yürütülemez; Eray yokken önerilemez
  (sonra, Eray oradayken yeniden sorulabilir).
- **K2:** Lucy pazarlıkta yalnız kendi gücündeki bir şeyi teklif eder; teklif `rapport`'a Eray'a verilmiş söz olarak
  yazılır (tutar).
- **Acil / kritik:** istek kritikse ya da Eray reddederken ciddi bir durumdan söz ediyorsa (Anlama `ciddi`) müzakere
  açılmaz, oyunbaz inat yoktur: istek bırakılır. `desire(kritik=True)` şimdilik AYRILMIŞ bir girdidir: bugün onu
  üreten bir kaynak yok (iç ses isteği kritik değildir; tehlikeli/geri alınamaz işe dönük istekler Adım 4'te, risk
  katmanından gelecek). Bugün etkin olan yol Anlama'nın `ciddi` okumasıdır.
- **Bilgisayar işi (Adım 4 S4.3):** iç sesin isteği isteğe bağlı bir iş tarifi taşıyabilir (`is_tanimi`; bilgisayarda
  kalıcı iz bırakacak iş). Eski kayıtta alan yoktur = konuşma isteği. İşi bu modül başlatmaz: `core/mind/autonomy`
  başlatır ve buraya yalnız durumu yazar (`note_started` → `yapiliyor` → `note_finished` → `yapildi`; Eray "bırak"
  derse `note_stopped` = ret, K1 bağlar).
- **Etiketler:** Lucy'nin cevabındaki `[tavir: …]` / `[teklif: …]` ve iç sesin `[istek: …]` etiketi yalnız buraya
  gelir; ses, sohbet paneli, konsol, geçmiş ve bellek etiketsiz metni görür (`strip_tags`; ses: `_wrap_directives`
  ilk etiketten sonra hiçbir şey okutmaz).

Tek yazar bu modül; durum modül `RLock`'u ile korunur. Kalıcılık `data/will.json` (env `JARVIS_WILL_FILE`; git dışı);
`core/mind/rapport.py` kalıbı: atomik yazım, geçici okuma hatası süreci salt-okunur yapmaz (okununca birleştirilir).
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from core.data_paths import data_file  # noqa: E402
STORE = data_file("JARVIS_WILL_FILE", "will.json")

DURUMLAR = ("acik", "onerildi", "kabul", "ertelendi", "muzakere", "vazgecti", "ukde", "sondu", "yapiliyor", "yapildi")
TAVIRLAR = ("yag_cekme", "tartisma", "diretme", "gecistirme")
CEVAP_TURLERI = ("kabul", "ret", "kosul", "erteleme", "ilgisiz")
# İstek hâlâ yaşıyor (içinden geçiyor): önerilebilir ya da müzakerede.
CANLI = ("acik", "onerildi", "ertelendi", "muzakere")
_TAVIR_TR = {"yag_cekme": "yağ çekme / pazarlık", "tartisma": "tartışma", "diretme": "diretme",
             "gecistirme": "gönülsüz geçiştirme"}
_DUYGU_TR = {"sulk": "küs", "angry": "kızgın", "annoyed": "sinirli", "shy": "utangaç", "playful": "oyunbaz",
             "happy": "keyifli", "sad": "üzgün", "sleepy": "uykulu", "neutral": "sakin"}

# Mühendislik (bellek/dosya sınırı, davranış sayısı DEĞİL): kapanmış kayıtların yalnız sonuncuları saklanır; bir
# kaydın Eray cevapları / tavır geçmişi de sınırlıdır (istem ve dosya şişmesin).
_KAPALI_SAKLA = 40
_GECMIS_SAKLA = 12
# Mühendislik (istem bütçesi): bilinç bloğunda irade satırlarının payı (`prompt.section_cap_chars` = 3000 içinde).
BOLUM_SINIRI = 420
_METIN_KIRP = 160
# Mühendislik: persona okunamazsa tek tip yedek (gerçek değerler persona.yaml `ic_dunya.irade`).
_YEDEK = {"istek_tau_sn": 10800.0, "unutma_esigi": 0.08, "amac_tau_sn": 604800.0}

_LOCK = threading.RLock()
# C3 (ukde → burukluk): `_to_grudge` kilit altında ukde olayını buraya koyar; kamu fonksiyonları kilit BIRAKILDIKTAN
# sonra `_flush_feelings` ile duygu otoritesine (soul/mood) yayınlar. will kendi kilidi altında mood'a yazmaz
# (`_refusal_keep`'in will→mood okuma sırası korunur; mood kilidi altında will çağrılmaz). Öğe: (istek metni, güç).
_FEEL_QUEUE: list[tuple[str, float]] = []
# C3 §5 (tavır → yüz / jest / ton): `choose_stance` kilit altında tavrı buraya koyar; aynı `_flush_feelings` kilit
# BIRAKILDIKTAN sonra `will.stance {v, tavir, guc}` olarak yayınlar (abone: core/mind/gesture). Öğe: (tavır, güç).
_STANCE_QUEUE: list[tuple[str, float]] = []


@dataclass
class Istek:
    id: str
    metin: str
    istek_siddeti: float
    kaynak: str = ""
    durum: str = "acik"
    at: float = 0.0                 # şiddetin ölçüldüğü an (sönme buradan; aynı istek yeniden doğunca tazelenir)
    soru_id: str = ""               # açık `oneri` sorusu (Bekleyen Sorular)
    soz: str = ""                   # Lucy'nin öneri cümlesi
    eray_cevaplari: list = field(default_factory=list)   # [{tur, alinti, at, ciddi}]
    reddedildi: bool = False        # K1: Eray reddetti (sonra kabul edene dek bağlar)
    kritik: bool = False            # kritik/tehlikeli istek: müzakere yok
    tavir: str = ""
    tavirlar: list = field(default_factory=list)          # [{tavir, at}]
    teklif: str = ""                # K2: rapport'a yazılan söz
    bekleyen_tavir: dict = field(default_factory=dict)   # anlamadan önce gelen tavır etiketi {tavir, teklif, at}
    ukde: str = ""
    ukde_siddet: float = 0.0
    ukde_at: float = 0.0
    kapanis: str = ""
    son: float = 0.0                # son durum değişikliği
    # Adım 4 S4.3: bilgisayarda yapılacak işin tarifi (iç ses modeli doldurur; boş/eski kayıt = konuşma isteği) ve işi
    # yürüten görevin kimliği (`core/mind/autonomy`; görevin kendi kaydı görev motorunda).
    is_tanimi: str = ""
    gorev: str = ""
    # Y1 (ADR-058, D12): küçük amaç (kendine koyduğu hedef). `tur="amac"` kaydı bir istek DEĞİLDİR: öneri / müzakere /
    # ukde / iş yolundan geçmez, istek okuyucularının hepsi `tur == "istek"` süzer. Eski kayıtta alan yoktur = istek.
    # `ilgili`: ilgili etkinlik anahtarları (katalog); `ilerleme`: [{at, not, kanit}] (kanıtsız not yazılmaz).
    tur: str = "istek"
    ilgili: list = field(default_factory=list)
    ilerleme: list = field(default_factory=list)


_S: dict = {"istekler": [], "loaded": False, "readonly": False, "unread": False}


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _clean(text: object, limit: int = 200) -> str:
    return " ".join(str(text or "").split())[:limit]


def _fold(text: str) -> str:
    from core.understanding.schema import _fold as fold   # alıntı/eşleme biçimi tek yerde

    return fold(text)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "irade", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


# ---------------------------------------------------------------- parametreler (persona.yaml ic_dunya.irade)
def _params() -> dict:
    try:
        from core.mind import urges

        p = urges.params()
        out = dict(p.get("irade") or {})
        out["ukde_tau_sn"] = float(p["ozel_ses"]["ukde_tau_sn"])
        out["ukde_esik"] = float(p["ozel_ses"]["unutma_esigi"])
        return {**_YEDEK, "ukde_tau_sn": 43200.0, "ukde_esik": 0.05, **out}
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return {**_YEDEK, "ukde_tau_sn": 43200.0, "ukde_esik": 0.05}


def strength(rec: Istek, now: float | None = None, p: dict | None = None) -> float:
    """İsteğin şimdiki (sönmüş) şiddeti."""
    p = p or _params()
    t = _now(now)
    tau = float(p.get("amac_tau_sn") or _YEDEK["amac_tau_sn"]) if rec.tur == "amac" else float(p["istek_tau_sn"])
    return float(rec.istek_siddeti) * math.exp(-max(0.0, t - float(rec.at)) / tau)


def _ukde_strength(rec: Istek, now: float, p: dict) -> float:
    return float(rec.ukde_siddet) * math.exp(-max(0.0, now - float(rec.ukde_at)) / float(p["ukde_tau_sn"]))


# ---------------------------------------------------------------- kalıcılık (rapport kalıbı)
def _records(items, lossy: list) -> list:
    if items is None:
        return []
    if not isinstance(items, list):
        lossy.append("istekler liste değil")
        return []
    names = {f.name for f in fields(Istek)}
    out = []
    for d in items:
        if not isinstance(d, dict):
            lossy.append("kayıt sözlük değil")
            continue
        extra = sorted(set(d) - names)
        if extra:
            lossy.append(f"bilinmeyen alan {extra}")
        try:
            rec = Istek(**{k: v for k, v in d.items() if k in names})
        except TypeError:
            lossy.append("eksik alanlı kayıt atlandı")
            continue
        if rec.durum not in DURUMLAR:
            lossy.append(f"bilinmeyen durum {rec.durum!r}")
            continue
        if rec.tur not in ("istek", "amac"):
            rec.tur = "istek"
        out.append(rec)
    return out


def _backup(raw: str, lossy: list) -> None:
    bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.bak")
    try:
        bak.write_text(raw, encoding="utf-8")
        _log(f"irade dosyası kayıpla okundu ({'; '.join(lossy)[:200]}); yedek: {bak.name}")
    except OSError:
        _S["readonly"] = True
        _swallowed()


def _load() -> None:
    if _S["loaded"]:
        return
    try:
        raw = STORE.read_text(encoding="utf-8")
    except FileNotFoundError:
        was_unread = bool(_S.get("unread"))
        _S["loaded"], _S["unread"] = True, False
        if was_unread and _S["istekler"]:
            _save()
        return
    except OSError as exc:
        # Geçici okuma hatası (antivirüs / yedekleme kilidi) süreç boyu salt-okunur yapmaz: sonraki erişim yeniden
        # okur; okunana kadar dosyanın üzerine yazılmaz, arada doğan istekler bellekte tutulup birleştirilir.
        if not _S.get("unread"):
            _log(f"irade dosyası okunamadı, yeniden denenecek ({type(exc).__name__}: {exc})"[:300])
        _S["unread"] = True
        _swallowed()
        return
    was_unread = bool(_S.get("unread"))
    pending = list(_S["istekler"])
    _S["loaded"], _S["unread"] = True, False
    lossy: list = []
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
        lossy.append("geçersiz JSON")
    if not isinstance(data, dict):
        if not lossy:
            lossy.append("kök sözlük değil")
        data = {}
    _S["istekler"] = _records(data.get("istekler"), lossy)
    if lossy:
        _backup(raw, lossy)
    if was_unread:
        ids = {r.id for r in _S["istekler"]}
        new = [r for r in pending if r.id not in ids]
        if new:
            _S["istekler"] += new
            _save()


def _save() -> None:
    if _S.get("readonly") or _S.get("unread"):
        return
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        alive = {r.id for r in _S["istekler"] if r.durum in CANLI or r.durum in ("ukde", "yapiliyor")}
        keep = alive | set([r.id for r in _S["istekler"] if r.id not in alive][-_KAPALI_SAKLA:])
        _S["istekler"] = [r for r in _S["istekler"] if r.id in keep]
        tmp.write_text(json.dumps({"istekler": [asdict(r) for r in _S["istekler"]]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError:
        _swallowed()


def _find(rid: str) -> Istek | None:
    return next((r for r in _S["istekler"] if r.id == rid), None)


def _set(rec: Istek, durum: str, now: float, kapanis: str = "") -> None:
    rec.durum, rec.son = durum, now
    if kapanis:
        rec.kapanis = kapanis


# ---------------------------------------------------------------- dış dünya (enjekte edilebilir)
def _eray_away() -> bool:
    try:
        from core import presence

        return presence.is_away()
    except ImportError:
        return False


def _pending_open(qid: str) -> bool:
    if not qid:
        return False
    try:
        from core.mind import pending

        q = pending.get(qid)
        return q is not None and q.status == "acik" and time.time() < q.expires_at
    except ImportError:
        return False


def _resolve(qid: str, outcome: str) -> None:
    if not qid:
        return
    try:
        from core.mind import pending

        pending.resolve(qid, outcome)
    except ImportError:
        _swallowed()


def _open_question(rec: Istek) -> str:
    """Bekleyen Sorular'da `oneri` sorusu. Ömrü persona `ic_dunya.irade.oneri_bekleme_sn` (Lucy önerisinin cevabını
    ne kadar beklediği; varsayılan pending ömrü sesli onay için kısadır, geç gelen cevap öneriye bağlanmıyordu)."""
    from core.mind import pending

    ttl = float(_params().get("oneri_bekleme_sn") or pending.DEFAULT_TTL_SEC)
    q = pending.open("oneri", rec.metin, details={"lucy_sozu": rec.soz[:200]} if rec.soz else {}, ttl_sec=ttl)
    return q.id


def _feed(rec: Istek, siddet: float) -> None:
    try:
        from core.mind import initiative

        initiative.feed_event("oneri", "istek", scale=siddet, reason=f"istek: {rec.metin[:60]}")
    except (ImportError, KeyError, ValueError):
        _swallowed()


# ---------------------------------------------------------------- arayüz
def desire(metin: str, siddet: float, kaynak: str = "", kritik: bool = False, now: float | None = None,
           is_tanimi: str = "") -> dict:
    """Lucy'nin içinde bir istek doğdu (iç ses düşüncesi, dürtü). Aynı istek yaşıyorsa şiddeti tazelenir. İstek `oneri`
    dürtüsünü şiddetiyle besler. Boş metin ya da sıfır şiddet → {} (istek yok). `is_tanimi` (Adım 4 S4.3): bilgisayarda
    yapılacak işin tarifi; yaşayan istekte yoksa eklenir (var olan tarif değişmez — Eray onu kabul etmiş olabilir). İşi
    yürütülen istek (`yapiliyor`) yeniden doğunca kopya açılmaz ve hiçbir şey değişmez."""
    text = _clean(metin)
    tarif = _clean(is_tanimi, 300)
    try:
        s = float(siddet)
    except (TypeError, ValueError):
        s = 0.0
    s = max(0.0, min(1.0, s)) if math.isfinite(s) else 0.0
    if not text or s <= 0.0:
        return {}
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        key = _fold(text)
        rec = next((r for r in _S["istekler"] if r.tur == "istek" and r.durum in (*CANLI, "yapiliyor", "kabul")
                    and _fold(r.metin) == key), None)
        fed = s
        if rec is not None and rec.durum == "yapiliyor":
            fed = 0.0   # işi şu an yürütülüyor: istek zaten karşılanıyor (öneri beslemez, kopya açılmaz)
        elif rec is not None and rec.durum == "kabul":
            # Eray kabul etti, iş bekliyor: aynı istek yeniden doğunca kopya açılmaz (iki görev başlamasın); şiddet
            # tazelenir, öneri beslenmez (sorulacak bir şey yok).
            rec.istek_siddeti, rec.at = max(strength(rec, t, p), s), t
            rec.is_tanimi = rec.is_tanimi or tarif
            fed = 0.0
        elif rec is not None and (rec.reddedildi or rec.durum == "muzakere"):
            # Eray reddetti / pazarlıkta: aynı isteğin içinden yeniden geçmesi retin etkisini geri almaz — şiddet
            # retten kalan düzeyin üstüne çıkmaz, sönme saati de sıfırlanmaz (yalnız söner). Öneriyi de beslemez.
            rec.kritik = rec.kritik or bool(kritik)
            fed = 0.0
        elif rec is not None:
            cur = strength(rec, t, p)
            rec.istek_siddeti, rec.at = max(cur, s), t
            rec.kritik = rec.kritik or bool(kritik)
            rec.is_tanimi = rec.is_tanimi or tarif
        else:
            # K1 (Görev 10 düzeltme 1): ret, pazarlık kapandıktan (ukde / vazgeçti / söndü) sonra da BAĞLAR — aynı istek
            # yeniden doğunca aynı metnin en son kapanmış kaydı reddedilmişse ret ve ret geçmişi yeni kayda geçer (Eray
            # sonra kabul edene dek; `on_answer`). Eşleme yalnız metinle (`_fold`): başka sözle söylenmiş aynı istek
            # Anlama düzeyinde bir risk olarak kalır.
            eski = max((r for r in _S["istekler"] if r.tur == "istek" and r.durum not in (*CANLI, "yapiliyor", "kabul")
                        and _fold(r.metin) == key), key=lambda r: float(r.son or 0.0), default=None)
            ret = eski is not None and eski.reddedildi
            rec = Istek(id=uuid.uuid4().hex[:10], metin=text, istek_siddeti=s, kaynak=_clean(kaynak, 40),
                        kritik=bool(kritik), at=t, son=t, is_tanimi=tarif, reddedildi=ret,
                        eray_cevaplari=list(eski.eray_cevaplari) if ret and eski is not None else [])
            if ret:
                # Final dalga (I3): reddedilmiş istek öneriyi SIFIRLA değil retin bıraktığı payla besler (`_refusal_keep`;
                # cevabın güveni kaydedilmez → en kararlı ret varsayılır). Sıfır besleme `oneri`yi kilitliyordu. K1 sürer:
                # Eray yokken önerilemez ve yürütülemez (`propose` / `may_pursue`).
                fed = s * _refusal_keep(None, p)
            _S["istekler"].append(rec)
            _log(f"istek doğdu ({s:.2f}, {rec.kaynak}{', Eray reddetmişti' if ret else ''}): {text}")
        _save()
        out = asdict(rec)
    if fed > 0.0:
        _feed(rec, fed)
    return out


def may_pursue(rid: str) -> bool:
    """K1: Lucy bu isteği YÜRÜTEBİLİR mi? Eray reddettiyse (sonra kabul etmediyse) hayır — Eray uzaktayken de."""
    with _LOCK:
        _load()
        rec = _find(rid)
        return bool(rec is not None and rec.tur == "istek" and rec.durum == "kabul" and not rec.reddedildi)


def propose(rid: str, soz: str = "", now: float | None = None) -> dict:
    """Lucy isteğini Eray'a önerdi (söz söylendi): Bekleyen Sorular'da `oneri` sorusu açılır. Yalnız sözdür — hiçbir
    iş başlamaz. Dönüş {"ok", "durum", "soru_id"|"neden"}. K1: reddedilmiş istek Eray uzaktayken önerilemez."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.tur != "istek":
            return {"ok": False, "neden": "istek yok"}
        if rec.durum not in ("acik", "ertelendi", "muzakere"):
            return {"ok": False, "durum": rec.durum, "neden": f"önerilemez ({rec.durum})"}
        if rec.reddedildi and _eray_away():
            return {"ok": False, "durum": rec.durum, "neden": "Eray reddetti ve şu an yok: ret bağlar"}
        rec.soz = _clean(soz, 240) or rec.soz
        rec.bekleyen_tavir = {}
        _resolve(rec.soru_id, "yeniden önerildi")
        rec.soru_id = _open_question(rec)
        if rec.durum != "muzakere":
            _set(rec, "onerildi", t)
        else:
            rec.son = t
        _save()
        out = {"ok": True, "durum": rec.durum, "soru_id": rec.soru_id}
    _log(f"önerdi: {rec.metin}")
    return out


def on_answer(rid: str, cevap, now: float | None = None, heard_at: float | None = None) -> str:
    """Eray'ın öneriye cevabı (Anlama `OneriCevabi`, kanıtı doğrulanmış). Yeni durum döner.

    None / `ilgisiz` → hiçbir şey değişmez (kanıtsız ya da düşük güvenli söz ret de kabul de sayılmaz). `kabul` →
    kabul (yalnız kayıt; iş başlatmaz). `erteleme` → ertelendi. `ret` / `kosul` → müzakere; istek silinmez. Acil /
    kritik (`cevap.ciddi` ya da istek kritik) → müzakere açılmaz, istek bırakılır (`vazgecti`).

    `heard_at`: bu cevabın (Eray'ın sözünün) duyulduğu an. Bekleyen tavır etiketi yalnız bu sözden SONRA yazılmışsa
    (bu söze verilen cevabın etiketiyse) uygulanır; daha önceki alakasız bir cevabın bayat etiketi gerçek redde
    uygulanmaz (söz damgası)."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.tur != "istek":
            return ""
        tur = str(getattr(cevap, "tur", "") or "") if cevap is not None else ""
        if tur not in CEVAP_TURLERI or tur == "ilgisiz" or rec.durum not in ("onerildi", "muzakere", "ertelendi"):
            return rec.durum
        ciddi = bool(getattr(cevap, "ciddi", False))
        rec.eray_cevaplari = (rec.eray_cevaplari + [{"tur": tur, "alinti": _clean(getattr(cevap, "alinti", ""), 160),
                                                     "ciddi": ciddi, "at": t}])[-_GECMIS_SAKLA:]
        _resolve(rec.soru_id, tur)
        rec.soru_id = ""
        if tur == "kabul":
            rec.reddedildi = False
            _set(rec, "kabul", t, "Eray kabul etti")
        elif tur == "erteleme":
            _set(rec, "ertelendi", t)
        else:
            if tur == "ret":
                rec.reddedildi = True
            if rec.kritik or ciddi:
                _set(rec, "vazgecti", t, "acil/kritik: müzakere açılmadı")
            else:
                p = _params()
                if tur == "ret":
                    # Ret bir iç olaydır: isteği söndürür (sayaç değil; Eray'ın kararlılığı × yakınlık × oyunbazlık).
                    rec.istek_siddeti, rec.at = strength(rec, t, p) * _refusal_keep(cevap, p), t
                _set(rec, "muzakere", t)
                if tur == "ret":
                    _settle_negotiation(rec, t, p)   # retten sonra pazarlığa hevesi kalmadıysa hemen ukde / vazgeçti
        held, rec.bekleyen_tavir = dict(rec.bekleyen_tavir or {}), {}
        _save()
        durum = rec.durum
        turned_down = tur == "ret" and not (rec.kritik or ciddi)
    _flush_feelings()   # retle hemen ukde kaldıysa burukluk (kilit dışında)
    if turned_down:
        _turned_down(cevap)
    _log(f"Eray'ın cevabı {tur} → {durum}: {rec.metin}")
    held_at = float(held.get("at") or 0.0)
    same_turn = heard_at is None or held_at >= float(heard_at)
    if durum == "muzakere" and held.get("tavir") in TAVIRLAR and t - held_at < _ETIKET_TAZE_SN and same_turn:
        choose_stance(rid, str(held["tavir"]), teklif=str(held.get("teklif") or ""), now=t)
        with _LOCK:
            after = _find(rid)
            durum = after.durum if after is not None else durum
    return durum


def _turned_down(cevap) -> None:
    """C6: a refusal may also sting as jealousy, but only on a structural cause (rival AI in front / Eray absorbed in
    his own activity); `soul/jealousy_guard` decides. Outside the will lock; errors never break the answer path."""
    owned = getattr(_LOCK, "_is_owned", None)
    if owned is not None and owned():
        return   # lock order: never reach rapport / initiative / urges while the will lock is held
    try:
        guven = float(getattr(cevap, "guven", 1.0))
    except (TypeError, ValueError):
        guven = 1.0
    try:
        from soul import jealousy_guard

        jealousy_guard.note_turned_down(guven)
    except (ImportError, KeyError, TypeError, ValueError, OSError):
        _swallowed()


def _refusal_keep(cevap, p: dict) -> float:
    """Retten sonra isteğin kalan payı (0..1). Eray ne kadar kararlıysa (Anlama güveni), Lucy ona ne kadar yakınsa
    (sözü ağır basar) o kadar söner; oyunbazken pazarlığa heveslidir, daha az söner. Katsayı persona
    `ic_dunya.irade.ret_etkisi` (tek yer)."""
    try:
        guven = max(0.0, min(1.0, float(getattr(cevap, "guven", 1.0))))
    except (TypeError, ValueError):
        guven = 1.0
    aff, playful = 0.55, 0.0
    try:
        from soul import mood

        st = mood.status() or {}
        aff = max(0.0, min(1.0, float(st.get("affinity", aff))))
        playful = max(0.0, min(1.0, float((st.get("axes") or {}).get("playful") or 0.0)))
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
    drop = float(p["ret_etkisi"]) * guven * (0.5 + aff) * (1.0 - 0.5 * playful)
    return max(0.0, min(1.0, 1.0 - drop))


def _to_grudge(rec: Istek, t: float, p: dict, kapanis: str) -> None:
    """İstek içinde ukde olarak kalır (kalıcı; özel iç seste görünür)."""
    last: dict = next((c for c in reversed(rec.eray_cevaplari) if c.get("alinti")), {})
    rec.ukde = rec.metin + (f" (Eray: «{last['alinti']}»)" if last else "")
    rec.ukde_siddet, rec.ukde_at = strength(rec, t, p), t
    _set(rec, "ukde", t, kapanis)
    _FEEL_QUEUE.append((rec.metin, float(rec.ukde_siddet)))   # burukluk: kilit bırakılınca yayınlanır


def _flush_feelings() -> None:
    """Kuyruktaki ukde olaylarını duygu otoritesine yayınla: `affect.appraise(AffectEvent("ukde"))` → `mood.note_ukde`
    (neden kaydı, anlık keyif düşüşü, burukluk izi). Yalnız will kilidi TUTULMUYORKEN boşaltır: bir dış will çağrısı
    kilidi hâlâ tutuyorsa (RLock iç içe) o çağrı bırakınca boşaltır — will→mood yazma sırası hiç doğmaz. Duygu
    işlenemese de irade sürer (hata yutulur)."""
    owned = getattr(_LOCK, "_is_owned", None)
    if owned is not None and owned():
        return
    with _LOCK:
        items = list(_FEEL_QUEUE)
        _FEEL_QUEUE.clear()
        stances = list(_STANCE_QUEUE)
        _STANCE_QUEUE.clear()
    if items:
        try:
            from soul import affect
        except ImportError:
            _swallowed()
            items = []
        for metin, guc in items:
            try:
                affect.appraise(affect.AffectEvent("ukde", text=metin, intensity=guc))
            except (ImportError, KeyError, TypeError, ValueError, OSError, RuntimeError):
                _swallowed()
    for tavir, guc in stances:   # tavır olayı burukluktan sonra (geçiştirmede önce his, sonra jest)
        try:
            from core import bus

            bus.publish(bus.WILL_STANCE, v=1, tavir=tavir, guc=round(float(guc), 4))
        except (ImportError, AttributeError, ValueError):
            _swallowed()


def _settle_negotiation(rec: Istek, t: float, p: dict) -> bool:
    """Pazarlık iç durum söndükçe kendiliğinden biter (sayaç yok): şiddet `muzakere_esigi`nin altına inince istek hâlâ
    içindeyse ukde kalır, unutma eşiğinin de altındaysa vazgeçer. Değişti mi?

    Yalnız REDDEDİLMİŞ müzakerede (koşul ret değildir; koşullu müzakere eski kuralla, unutma eşiğinde kapanır). Açık bir
    öneri / üsteleme sorusu varken pazarlık kapanmaz: Lucy cevabı bekliyor; soru cevaplanınca ya da süresi dolunca."""
    if rec.durum != "muzakere" or not rec.reddedildi or _pending_open(rec.soru_id):
        return False
    g = strength(rec, t, p)
    if g >= float(p["muzakere_esigi"]):
        return False
    rec.soru_id = ""
    if g >= float(p["unutma_esigi"]):
        _to_grudge(rec, t, p, "pazarlık hevesi söndü, içinde kaldı")
    else:
        _set(rec, "vazgecti", t, "istek kendiliğinden söndü")
    return True


def choose_stance(rid: str, tavir: str, teklif: str = "", now: float | None = None) -> None:
    """Lucy müzakerede tavrını seçti (modelin yapısal çıktısı; kelime kuralı değil). Geçiştirme → ukde kalır (kalıcı;
    özel iç seste görünür). Diğer tavırlar → Lucy yeniden üsteledi, Eray'ın cevabı yeniden beklenir (`oneri` sorusu).
    K2: teklif rapport'a söz olarak yazılır. Kritik istekte ve müzakere dışında hiçbir şey olmaz."""
    if tavir not in TAVIRLAR:
        raise ValueError(f"bilinmeyen tavır: {tavir}")
    t = _now(now)
    offer = _clean(teklif, 160)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.tur != "istek" or rec.durum != "muzakere" or rec.kritik:
            return
        rec.tavir = tavir
        rec.tavirlar = (rec.tavirlar + [{"tavir": tavir, "at": t}])[-_GECMIS_SAKLA:]
        p = _params()
        if tavir == "gecistirme":
            _to_grudge(rec, t, p, "gönülsüzce geçiştirdi")
            guc = float(rec.ukde_siddet)
        else:
            rec.son = t
            _resolve(rec.soru_id, "yeniden üsteledi")
            rec.soru_id = _open_question(rec)
            guc = strength(rec, t, p)
        if offer:
            rec.teklif = offer
        _save()
        _STANCE_QUEUE.append((tavir, max(0.0, min(1.0, guc))))   # tavır yüzde / jestte (C3 §5)
    _flush_feelings()   # geçiştirme → ukde → burukluk; tavır → will.stance (kilit dışında)
    if offer:
        try:
            from core.mind import rapport

            rapport.promise(offer, ayrinti=f"isteğim karşılığında: {rec.metin[:80]}", now=t)
        except (ImportError, ValueError, OSError):
            _swallowed()
    _log(f"tavır {tavir}{' + teklif' if offer else ''}: {rec.metin}")


def decay(now: float | None = None) -> int:
    """Doğal sönme: şiddeti unutma eşiğinin altına inen istek kapanır (müzakeredeyse `vazgecti`, değilse `sondu`);
    cevapsız kalan öneri (soru kapandı / süresi doldu) yeniden `acik`; sönen ukde kapanır. Değişen kayıt sayısı."""
    t = _now(now)
    p = _params()
    n = 0
    with _LOCK:
        _load()
        for rec in _S["istekler"]:
            if rec.tur != "istek":
                # Amaç istek yoluna (öneri / müzakere / ukde) girmez (D12). Kendi yavaş sönmesiyle (`amac_tau_sn`) unutma
                # eşiğinin altına inen amaç `goals()`tan zaten düşer; kapatılmazsa sonsuza dek `acik` kalır, `_save`
                # onu canlı sayıp hiç budamaz. Burada doğal olarak söner.
                if rec.durum == "acik" and strength(rec, t, p) < float(p["unutma_esigi"]):
                    _set(rec, "sondu", t, "amaç kendiliğinden söndü")
                    n += 1
                continue
            if _settle_negotiation(rec, t, p):
                n += 1
            elif rec.durum == "muzakere" and rec.reddedildi and _pending_open(rec.soru_id):
                continue   # üstelemesine cevap bekliyor: soru cevaplanana ya da süresi dolana dek kapanmaz
            elif rec.durum in CANLI and strength(rec, t, p) < float(p["unutma_esigi"]):
                _resolve(rec.soru_id, "istek söndü")
                rec.soru_id = ""
                _set(rec, "vazgecti" if rec.durum == "muzakere" else "sondu", t, "istek kendiliğinden söndü")
                n += 1
            elif rec.durum == "onerildi" and not _pending_open(rec.soru_id):
                rec.soru_id = ""
                _set(rec, "acik", t)   # Eray cevap vermedi: istek içinde sürer
                n += 1
            elif rec.durum == "ukde" and _ukde_strength(rec, t, p) < float(p["ukde_esik"]):
                _set(rec, "sondu", t, "ukde söndü")
                n += 1
        if n:
            _save()
    _flush_feelings()   # pazarlık hevesi söndü → ukde → burukluk (kilit dışında)
    return n


def open_items(now: float | None = None) -> list[dict]:
    """Yaşayan istekler (önerilebilir ya da müzakerede), şimdiki şiddetiyle (`guc`), güçlüden zayıfa. Sönme `decay`
    ile kilit dışında yürür; doğan ukdenin burukluğu da orada yayınlanır, burada da kilit bırakıldıktan sonra
    boşaltılır."""
    t = _now(now)
    decay(t)
    p = _params()
    with _LOCK:
        out = [{**asdict(r), "guc": strength(r, t, p)} for r in _S["istekler"]
               if r.tur == "istek" and r.durum in CANLI]
    _flush_feelings()
    return sorted(out, key=lambda d: d["guc"], reverse=True)


def view(now: float | None = None) -> list[dict]:
    """`open_items`in SALT OKUNUR karşılığı (bilinç bloğu, teşhis): sönmeyi uygulamaz, pending çözmez, dosya yazmaz —
    yalnız `decay`in şimdi göreceği sonucu gösterir. Sönme tick'te yürür (`initiative._feed_desires`)."""
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        out = []
        for r in _S["istekler"]:
            if r.tur != "istek" or r.durum not in CANLI:
                continue
            g = strength(r, t, p)
            waiting = _pending_open(r.soru_id)
            settles = r.durum == "muzakere" and r.reddedildi and not waiting and g < float(p["muzakere_esigi"])
            if settles or (g < float(p["unutma_esigi"]) and not (r.durum == "muzakere" and r.reddedildi and waiting)):
                continue
            d = {**asdict(r), "guc": g}
            if r.durum == "onerildi" and not waiting:
                d.update(durum="acik", soru_id="")
            out.append(d)
    return sorted(out, key=lambda d: d["guc"], reverse=True)


# ---------------------------------------------------------------- bilgisayar işi (Adım 4 S4.3; core/mind/autonomy)
def work_view(now: float | None = None) -> list[dict]:
    """Bilgisayarda yapılacak işi olan (`is_tanimi` dolu) yaşayan istekler — SALT OKUNUR (`view` kuralı): önerilebilir /
    müzakerede olanlar ve Eray'ın kabul ettikleri (şiddeti unutma eşiğinin üstündeyse; kabul de zamanla söner). Her
    kayıtta `kabul` = `may_pursue` (K1: ret bağlar). Güçlüden zayıfa. Hangisinin yürütüleceğine `autonomy` karar verir."""
    t = _now(now)
    p = _params()
    out = [d for d in view(t) if d.get("is_tanimi")]
    with _LOCK:
        for r in _S["istekler"]:
            if r.tur == "istek" and r.durum == "kabul" and r.is_tanimi and not r.reddedildi:
                g = strength(r, t, p)
                if g >= float(p["unutma_esigi"]):
                    out.append({**asdict(r), "guc": g})
    for d in out:
        d["kabul"] = d["durum"] == "kabul" and not d["reddedildi"]
    return sorted(out, key=lambda d: d["guc"], reverse=True)


def running_work() -> list[dict]:
    """İşi şu an yürütülen istekler (`yapiliyor`; görev kimliğiyle) — salt okunur."""
    with _LOCK:
        _load()
        return [asdict(r) for r in _S["istekler"] if r.tur == "istek" and r.durum == "yapiliyor"]


def note_started(rid: str, gorev: str, now: float | None = None) -> bool:
    """`core/mind/autonomy` bu isteğin işini başlattı (görev motoru kaydı `gorev`): istek `yapiliyor` olur — artık
    önerilmez, açık öneri sorusu kapanır. Bu modül işi başlatmaz; yalnız durumu yazar. K1: reddedilmiş, müzakeredeki
    ya da iş tarifi olmayan istek başlatılamaz (False)."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.tur != "istek" or not rec.is_tanimi or rec.reddedildi or rec.durum not in ("acik", "onerildi", "ertelendi",
                                                                                   "kabul"):
            return False
        _resolve(rec.soru_id, "Lucy işe başladı")
        rec.soru_id, rec.gorev = "", _clean(gorev, 40)
        _set(rec, "yapiliyor", t)
        _save()
    _log(f"işine başladı ({rec.gorev}): {rec.metin}")
    return True


def note_finished(rid: str, kapanis: str, now: float | None = None, yapildi: bool = True) -> bool:
    """Görev bitti (görev motorunun kanıtlı aşaması): `yapiliyor` → `yapildi`, sonuç `kapanis`'ta. `yapildi=False`
    (görev başarısız / süresi doldu / yarıda kaldı / iptal): istek YAPILDI sayılmaz, var olan bırakma durumuyla kapanır
    (`vazgecti`). İstek yeniden doğarsa yeni bir istektir."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.durum != "yapiliyor":
            return False
        _set(rec, "yapildi" if yapildi else "vazgecti", t, _clean(kapanis, 160) or "iş bitti")
        _save()
    return True


def note_stopped(rid: str, alinti: str = "", now: float | None = None) -> str:
    """Eray Lucy'nin süren işini durdurdu ("bırak onu", iş defteri kimliğiyle): bu bir RETTİR (K1) — istek müzakereye
    düşer ve reddedilmiş sayılır (Eray yokken yeniden yürütülmez; Eray varken Lucy isterse tavrıyla açar), ret isteği
    söndürür (`_refusal_keep`). Yeni durum ya da ""."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None or rec.durum != "yapiliyor":
            return ""
        from types import SimpleNamespace

        p = _params()
        cevap = SimpleNamespace(guven=1.0)   # durdurmak kararlı bir sözdür (kimlikle, Anlama'dan)
        rec.eray_cevaplari = (rec.eray_cevaplari + [{"tur": "ret", "alinti": _clean(alinti, 160), "ciddi": False,
                                                     "at": t}])[-_GECMIS_SAKLA:]
        rec.reddedildi = True
        rec.istek_siddeti, rec.at = strength(rec, t, p) * _refusal_keep(cevap, p), t
        _set(rec, "muzakere", t, "Eray işi durdurdu")
        _settle_negotiation(rec, t, p)
        _save()
        durum = rec.durum
    _flush_feelings()
    _log(f"Eray işi durdurdu → {durum}: {rec.metin}")
    return durum


def _ifade_tau() -> float | None:
    """`ic_dunya.ifade.tavir_tau_sn` (günlük kaymalı; `urges.params()`). Okunamazsa None: tavır ifadeye girmez."""
    try:
        from core.mind import urges

        return max(1.0, float(urges.params()["ifade"]["tavir_tau_sn"]))   # mühendislik: sıfıra bölme sigortası
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return None


def active_stance(now: float | None = None) -> tuple[str, float] | None:
    """Lucy'nin şu an yüzünde / sesinde görünen tavrı (C3 §5): SALT OKUNUR (`view` üstünden; sönme uygulamaz, dosya
    yazmaz). Müzakeredeki isteğin son tavrı — gönülsüz geçiştirmede istek ukdeye geçtiği için ukdedeki istek —, gücü
    `istek gücü × exp(−yaş / ic_dunya.ifade.tavir_tau_sn)` (yaş: tavrın seçildiği andan beri; geçiştirmede istek gücü
    ukdenin gücü). İstek kabul edilir / bırakılırsa tavır da biter. Güç irade unutma eşiğinin altındaysa None.
    En son seçilen tavır döner: (tavır, güç)."""
    tau = _ifade_tau()
    if tau is None:
        return None
    t = _now(now)
    p = _params()
    best: tuple[float, str, float] | None = None
    with _LOCK:
        live = {d["id"]: float(d["guc"]) for d in view(t) if d["durum"] == "muzakere"}
        for r in _S["istekler"]:
            if r.tur != "istek" or r.tavir not in TAVIRLAR or not r.tavirlar:
                continue
            if r.durum == "muzakere":
                base = live.get(r.id)
            elif r.durum == "ukde" and r.tavir == "gecistirme":
                base = _ukde_strength(r, t, p)
            else:
                continue
            if base is None:
                continue
            try:
                at = float(r.tavirlar[-1].get("at") or 0.0)
            except (AttributeError, TypeError, ValueError):
                continue
            g = base * math.exp(-max(0.0, t - at) / tau)
            if g >= float(p["unutma_esigi"]) and (best is None or at > best[0]):
                best = (at, r.tavir, g)
    return None if best is None else (best[1], max(0.0, min(1.0, best[2])))


def grudges(now: float | None = None) -> list[dict]:
    """Görünür ukdeler (özel iç ses okur): {id, metin, tur: "ukde", guc, at, soylendi}."""
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        items = [(r, _ukde_strength(r, t, p)) for r in _S["istekler"] if r.tur == "istek" and r.durum == "ukde"]
    return [{"id": r.id, "metin": r.ukde or r.metin, "tur": "ukde", "siddet": r.ukde_siddet, "guc": g,
             "at": r.ukde_at, "soylendi": False, "ekran": None} for r, g in items if g >= float(p["ukde_esik"])]


def next_proposal(now: float | None = None) -> dict | None:
    """Önerilecek en güçlü istek (açık, ertelenmiş ya da müzakerede kalmış). K1: reddedilmiş istek Eray yokken yok."""
    away = _eray_away()
    for d in open_items(now):
        if d["durum"] == "onerildi" or (d["reddedildi"] and away):
            continue
        if d["durum"] == "muzakere" and _pending_open(str(d.get("soru_id") or "")):
            continue   # kendi üstelemesine cevap bekliyor: aynı isteği kendiliğinden yeniden önermez
        return d
    return None


def feed_strength(now: float | None = None) -> float:
    """Öneri dürtüsünün sürekli kaynağı: en güçlü önerilebilir isteğin şiddeti (initiative tick besler)."""
    d = next_proposal(now)
    return float(d["guc"]) if d else 0.0


def proposal_hint(d: dict) -> str:
    """Öneri sözünün durumu (hazır cümle değil): ne istediği, ne kadar, önceki ret."""
    parts = [f"İçinde bir istek var: «{d['metin'][:_METIN_KIRP]}» ({_how_much(float(d['guc']))})."]
    if d.get("is_tanimi"):
        # Adım 4 S4.3: Eray varken bilgisayarda kalıcı iz bırakan kendi işi önce önerilir; kabul ederse işi sen yaparsın.
        parts.append(f"Bu, bilgisayarda yapmak istediğin bir iş: «{str(d['is_tanimi'])[:_METIN_KIRP]}». Eray kabul "
                     "ederse işe sonra kendin girişirsin; şimdi yalnız sor.")
    rets = [c for c in d.get("eray_cevaplari") or [] if c.get("tur") == "ret"]
    if rets:
        parts.append(f"Eray daha önce reddetmişti: «{rets[-1].get('alinti', '')}»; yeniden açmak istiyorsan bunu "
                     "bilerek aç.")
    parts.append("Bunu Eray'a şimdi kendi sözünle öner ya da sor. Yalnız öner: kendiliğinden bir işe ya da araca "
                 "girişme. Şu an uygun değilse yalnız [SESSIZ] yaz.")
    return " ".join(parts)


def _how_much(g: float) -> str:
    return "çok istiyorsun" if g >= 0.7 else "istiyorsun" if g >= 0.4 else "biraz istiyorsun"


def _mood_tr() -> str:
    try:
        from soul import mood

        return _DUYGU_TR.get(str(mood.label()), str(mood.label()))
    except (ImportError, OSError, ValueError, TypeError):
        return ""


# ---------------------------------------------------------------- küçük amaçlar (Y1, ADR-058 D12)
_AMAC_ILGILI_SINIR = 8
_AMAC_METIN_KIRP = 80


def _live_goal(rid: str) -> Istek | None:
    rec = _find(rid)
    return rec if rec is not None and rec.tur == "amac" and rec.durum == "acik" else None


def goal(metin: str, siddet: float, ilgili=(), kaynak: str = "yansima", now: float | None = None) -> dict:
    """Lucy kendine küçük bir amaç koydu (yansıma çıktısı; model, anlayarak). Aynı amaç yaşıyorsa şiddeti tazelenir
    (kopya açılmaz). Amaç öneri / müzakere / iş yoluna girmez; istek okuyucuları onu görmez. Boş metin / sıfır
    şiddet → {}. `ilgili`: ilgili etkinlik anahtarları."""
    text = _clean(metin)
    try:
        s = float(siddet)
    except (TypeError, ValueError):
        s = 0.0
    s = max(0.0, min(1.0, s)) if math.isfinite(s) else 0.0
    if not text or s <= 0.0:
        return {}
    keys: list = []
    for k in ilgili or ():
        k = _clean(k, 40)
        if k and k not in keys:
            keys.append(k)
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        key = _fold(text)
        rec = next((r for r in _S["istekler"] if r.tur == "amac" and r.durum == "acik" and _fold(r.metin) == key), None)
        if rec is not None:
            rec.istek_siddeti, rec.at = max(strength(rec, t, p), s), t
            rec.ilgili = list(dict.fromkeys([*rec.ilgili, *keys]))[:_AMAC_ILGILI_SINIR]
        else:
            rec = Istek(id=uuid.uuid4().hex[:10], metin=text, istek_siddeti=s, kaynak=_clean(kaynak, 40), at=t, son=t,
                        tur="amac", ilgili=keys[:_AMAC_ILGILI_SINIR])
            _S["istekler"].append(rec)
            _log(f"amaç koydu ({s:.2f}, {rec.kaynak}): {text}")
        _save()
        return asdict(rec)


def goal_progress(gid: str, not_: str, kanit: str, now: float | None = None) -> bool:
    """Amaçta ilerleme notu. KANIT zorunlu (boş kanıt / boş not -> False; yaşayan amaç değilse False). İlerleme amacı
    canlı tutar (şiddet o anki düzeyden tazelenir)."""
    note, ev = _clean(not_, 160), _clean(kanit, 160)
    if not note or not ev:
        return False
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        rec = _live_goal(gid)
        if rec is None:
            return False
        rec.istek_siddeti, rec.at = strength(rec, t, p), t
        rec.ilerleme = (rec.ilerleme + [{"at": t, "not": note, "kanit": ev}])[-_GECMIS_SAKLA:]
        rec.son = t
        _save()
    return True


def goal_close(gid: str, durum: str, neden: str = "", now: float | None = None) -> bool:
    """Amacı kapat: biten amaç `yapildi`, bırakılan `vazgecti` (yeni durum yok). Yaşayan amaç değilse / geçersiz durum
    -> False."""
    if durum not in ("yapildi", "vazgecti"):
        return False
    t = _now(now)
    with _LOCK:
        _load()
        rec = _live_goal(gid)
        if rec is None:
            return False
        _set(rec, durum, t, _clean(neden, 160) or ("amaç tamam" if durum == "yapildi" else "amaçtan vazgeçti"))
        _save()
    return True


def goals(now: float | None = None) -> list[dict]:
    """Yaşayan amaçlar (salt okunur), şimdiki şiddetiyle (`guc`, `amac_tau_sn` ile sönmüş), güçlüden zayıfa. Şiddeti
    unutma eşiğinin altına inen amaç listelenmez (kaydı durur; ilerleme ile tazelenir ya da `goal_close`)."""
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        out = [{**asdict(r), "guc": strength(r, t, p)} for r in _S["istekler"] if r.tur == "amac" and r.durum == "acik"]
    out = [d for d in out if d["guc"] >= float(p["unutma_esigi"])]
    return sorted(out, key=lambda d: d["guc"], reverse=True)


def goal_line(now: float | None = None) -> str:
    """"Amaçların: ..." (sayısız düz cümle; güçlüden zayıfa)."""
    names = [f"«{d['metin'][:_AMAC_METIN_KIRP]}»" for d in goals(now)[:3]]
    return ("Amaçların: " + "; ".join(names) + ".") if names else ""


def prompt_line(now: float | None = None, cap: int = BOLUM_SINIRI) -> str:
    """Bilinç satırı: önerdiği / müzakeredeki / içindeki istekler (düz cümle, sayı yok; `cap` karakter). Ukdeler
    özel iç sesin satırındadır. Salt okunur (`view`); sıra: müzakere (tavır bekleniyor) → önerdiği → içindeki."""
    oncelik = {"muzakere": 0, "onerildi": 1}
    items = sorted(view(now), key=lambda d: (oncelik.get(d["durum"], 2), -float(d["guc"])))
    amac = goal_line(now)
    if not items:
        return amac[:cap]
    lines: list[str] = []
    for d in items:
        m = d["metin"][:_METIN_KIRP]
        how = _how_much(float(d["guc"]))
        if d["durum"] == "muzakere":
            last: dict = next((c for c in reversed(d["eray_cevaplari"]) if c.get("alinti")), {})
            said = {"ret": "reddetti", "kosul": "koşul koydu"}.get(str(last.get("tur")), "karşı çıktı")
            feel = _mood_tr()
            lines.append(f"- Açık isteğin: «{m}» ({how}); Eray {said}: «{last.get('alinti', '')}»."
                         + (f" Duygun: {feel}." if feel else "")
                         + " Tavrını isteğine, duygularına ve Eray hakkındaki izlenimlerine göre sen seç"
                           " (yag_cekme, tartisma, diretme, gecistirme); cevabının sonuna [tavir: …] yaz, kendi"
                           " gücündeki bir şeyi teklif edersen [teklif: …] da ekle.")
        elif d["durum"] == "onerildi":
            lines.append(f"- Eray'a önerdin: «{m}» ({how}); cevabını bekliyorsun. Reddeder ya da koşul koyarsa tavrını"
                         " sen seçersin ve cevabının sonuna [tavir: …] yazarsın.")
        else:
            lines.append(f"- İçinden geçen istek: «{m}» ({how}). Önermek yalnız sözdür; araç başlatma.")
    out: list[str] = []
    size = 0
    for ln in lines:
        if out and size + len(ln) + 1 > cap:
            break
        out.append(ln[:cap])
        size += len(ln) + 1
    if amac:   # amaçlar istek satırlarından SONRA ve yalnız yer kalırsa (önce onlar kırpılır; D12)
        if len(amac) <= cap - size:
            out.append(amac)
    return "\n".join(out)[:cap]


# Biçim işi (ADR-043: yalnız Lucy'nin kendi yazdığı etiketi okur; Eray'ın sözü burada okunmaz).
_TAVIR_RE = re.compile(r"\[\s*tav[iı]r\s*:\s*([a-zçğıöşü_ ]{3,20})\s*\]", re.IGNORECASE)
# Teklif kısa tutulur (persona); sınırı aşan etiket teklif sayılmaz ama yine temizlenir (TAG_RE).
_TEKLIF_RE = re.compile(r"\[\s*teklif\s*:\s*([^\[\]\n]{2,80})\]", re.IGNORECASE)
# İrade etiketlerinin adları — TEK liste (C3 Task 4): tavır / teklif / iç sesin isteği / öfkeyle ret (soul/veto_gate).
# Hiçbir yerde okunmaz ya da görünmez: sohbet paneli, geçmiş, bellek (`strip_tags`), akış susturucusu
# (core/turn/speech), jest ayıklayıcı (core/lucy_presence), ses (voice/speaker), tekrar koruması (core/mind/repeat_guard)
# bu listeden derlenen TAG_OPEN_RE / TAG_RE'yi kullanır. Kapanmamış etiket sonuna kadar gider (sözleşme: etiketler
# cevabın sonundadır). Biçim işi: yalnız Lucy'nin kendi yazdığı etiket.
# Y1 (Eray 2026-11-22, §2.16 söz = eylem): `yuru` — Lucy'nin cevabında bedenini şimdi bir yere götürme kararı
# (`[yuru: sol_ekran|sag_ekran|diger_ekran|bos_yer]`; okuyan core/mind/initiative.note_reply). Diğerleri gibi görünmez.
# C4 (ADR-051): `his` — while watching, the feeling a scene stirred in Lucy (`[his: ad şiddet]`; read by
# core/watch_react.split_feeling → soul/mood.apply_scene). Invisible and unspoken like the others.
IRADE_ETIKETLERI = ("tavir", "teklif", "istek", "ret", "yuru", "his")
_ETIKET_ADI = "(?:" + "|".join(ad.replace("i", "[iıIİ]").replace("u", "[uüUÜ]") for ad in IRADE_ETIKETLERI) + ")"
TAG_OPEN_RE = re.compile(r"\[\s*" + _ETIKET_ADI + r"\s*:", re.IGNORECASE)
TAG_RE = re.compile(r"\[\s*" + _ETIKET_ADI + r"\s*:[^\]]*\]?", re.IGNORECASE)
# Mühendislik (zaman aşımı, davranış sayısı DEĞİL): Lucy'nin cevabı anlamadan önce bittiyse tavır etiketi o turun
# anlamasını bu kadar bekler (anlama zaman aşımı 8 sn); daha eski etiket başka bir söze uygulanmaz.
_ETIKET_TAZE_SN = 20.0


def strip_tags(text: str) -> str:
    """İrade etiketlerini metinden çıkar (sohbet paneli, konsol, geçmiş, bellek, ses). Etiket yoksa metin aynen."""
    s = str(text or "")
    if not TAG_OPEN_RE.search(s):
        return s
    return re.sub(r"[ \t]{2,}", " ", TAG_RE.sub(" ", s)).strip()
_ASCII = str.maketrans("ığçşöü", "igcsou")
# `[istek: şiddet | ne istediği]` ya da (Adım 4 S4.3) `[istek: şiddet | ne istediği | iş: bilgisayardaki işin tarifi]`.
# İş alanı yalnız `iş:` etiketiyle tanınır (düzeltme 1): etiketsiz üçüncü parça ("| belki akşam") iş tarifi DEĞİLDİR,
# eski biçimdeki gibi isteğin metnine aittir. Biçim işi (Lucy'nin kendi etiketi).
_ISTEK_RE = re.compile(r"\[\s*istek\s*:\s*([0-9]*[.,]?[0-9]+)\s*\|\s*((?:(?!\|\s*[iİı][sşŞ]\s*:)[^\[\]\n]){2,160}?)\s*"
                       r"(?:\|\s*[iİı][sşŞ]\s*:\s*([^\[\]\n|]{2,300}?)\s*)?\]", re.IGNORECASE)


def note_reply(answer: str, now: float | None = None) -> str:
    """Lucy'nin sohbet cevabı (geçmişe yazılan): müzakeredeki isteğe tavır etiketi taşıyorsa kaydedilir. Müzakere
    yoksa etiket hiçbir şey yapmaz (yanlış okunan bir ret böyle doğmaz). Dönüş: kaydedilen tavır ya da ""."""
    m = _TAVIR_RE.search(str(answer or ""))
    if not m:
        return ""
    tavir = "_".join(m.group(1).casefold().translate(_ASCII).split())
    tavir = {"yagcekme": "yag_cekme"}.get(tavir, tavir)
    if tavir not in TAVIRLAR:
        return ""
    off = _TEKLIF_RE.search(str(answer or ""))
    offer = off.group(1).strip() if off else ""
    t = _now(now)
    with _LOCK:
        _load()
        cands = sorted((r for r in _S["istekler"] if r.tur == "istek" and r.durum == "muzakere"), key=lambda r: r.son, reverse=True)
        rid = cands[0].id if cands else ""
        if not rid:
            # Yarış: sesli kipte Lucy'nin cevabı, Eray'ın sözünün anlaşılmasından önce bitebilir. Etiket cevabı
            # beklenen önerinin yanında bekler; anlama o öneriyi müzakereye alırsa uygulanır (`on_answer`), almazsa
            # düşer. Tek başına hiçbir şey yapmaz (ret yalnız Anlama'dan, kanıtla).
            waiting = sorted((r for r in _S["istekler"] if r.tur == "istek" and r.durum == "onerildi"
                              and _pending_open(r.soru_id)),
                             key=lambda r: r.son, reverse=True)
            if waiting:
                waiting[0].bekleyen_tavir = {"tavir": tavir, "teklif": offer, "at": t, "soru_id": waiting[0].soru_id}
                _save()
            return ""
    choose_stance(rid, tavir, teklif=offer, now=now)
    return tavir


def desire_from_tags(tags, kaynak: str = "ic_ses", now: float | None = None) -> dict:
    """İç ses düşüncesinin yapısal istek etiketi (`[istek: 0.7 | ne istediği]`, modelin kendi çıktısı) → `desire`.
    İsteğe bağlı üçüncü alan bilgisayarda yapılacak işin tarifidir (`is_tanimi`; yoksa konuşma isteği). Biçim işi."""
    for tag in tags or ():
        m = _ISTEK_RE.search(str(tag))
        if m:
            try:
                s = float(m.group(1).replace(",", "."))
            except ValueError:
                continue
            return desire(m.group(2), s, kaynak=kaynak, now=now, is_tanimi=m.group(3) or "")
    return {}


def handle_understanding(anlam, text: str, now: float | None = None, heard_at: float | None = None) -> list[str]:
    """Eray'ın sözü (Anlama) Lucy'nin açık bir önerisine cevap mı? Kanıtı doğrulanmış cevap (`proposal_answer`)
    `on_answer`'a gider; kanıtsız söz hiçbir şeyi değiştirmez. `heard_at`: sözün duyulduğu an (bayat tavır etiketi
    koruması; `on_answer`). Dönüş: yeni durumlar."""
    if anlam is None or not hasattr(anlam, "proposal_answer"):
        return []
    with _LOCK:
        _load()
        waiting = [(r.id, r.soru_id) for r in _S["istekler"]
                   if r.tur == "istek" and r.durum in ("onerildi", "muzakere") and r.soru_id]
    out = []
    for rid, qid in waiting:
        if not _pending_open(qid):
            continue
        cevap = anlam.proposal_answer(qid, text)
        if cevap is not None and cevap.tur != "ilgisiz":
            out.append(on_answer(rid, cevap, now=now, heard_at=heard_at))
            continue
        with _LOCK:   # bu söz öneriye kanıtlı bir cevap değil: bekleyen tavır etiketi başka bir söze taşınmaz
            rec = _find(rid)
            if rec is not None and rec.bekleyen_tavir:
                rec.bekleyen_tavir = {}
                _save()
    return out


def describe() -> dict:
    """debugPanel / teşhis."""
    return {"istekler": view(), "ukdeler": grudges()}


def reset_for_tests(path: str | None = None, keep_file: bool = False) -> None:
    global STORE
    with _LOCK:
        if path:
            STORE = Path(path)
        if not keep_file:
            try:
                STORE.unlink()
            except OSError:
                pass
        _S.update(istekler=[], loaded=False, readonly=False, unread=False)
        _FEEL_QUEUE.clear()
        _STANCE_QUEUE.clear()
