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
STORE = Path(os.getenv("JARVIS_WILL_FILE") or (BASE_DIR / "data" / "will.json"))

DURUMLAR = ("acik", "onerildi", "kabul", "ertelendi", "muzakere", "vazgecti", "ukde", "sondu")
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
_YEDEK = {"istek_tau_sn": 10800.0, "unutma_esigi": 0.08}

_LOCK = threading.RLock()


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
    return float(rec.istek_siddeti) * math.exp(-max(0.0, t - float(rec.at)) / float(p["istek_tau_sn"]))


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
        alive = {r.id for r in _S["istekler"] if r.durum in CANLI or r.durum == "ukde"}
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
def desire(metin: str, siddet: float, kaynak: str = "", kritik: bool = False, now: float | None = None) -> dict:
    """Lucy'nin içinde bir istek doğdu (iç ses düşüncesi, dürtü). Aynı istek yaşıyorsa şiddeti tazelenir. İstek `oneri`
    dürtüsünü şiddetiyle besler. Boş metin ya da sıfır şiddet → {} (istek yok)."""
    text = _clean(metin)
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
        rec = next((r for r in _S["istekler"] if r.durum in CANLI and _fold(r.metin) == key), None)
        fed = s
        if rec is not None and (rec.reddedildi or rec.durum == "muzakere"):
            # Eray reddetti / pazarlıkta: aynı isteğin içinden yeniden geçmesi retin etkisini geri almaz — şiddet
            # retten kalan düzeyin üstüne çıkmaz, sönme saati de sıfırlanmaz (yalnız söner). Öneriyi de beslemez.
            rec.kritik = rec.kritik or bool(kritik)
            fed = 0.0
        elif rec is not None:
            cur = strength(rec, t, p)
            rec.istek_siddeti, rec.at = max(cur, s), t
            rec.kritik = rec.kritik or bool(kritik)
        else:
            rec = Istek(id=uuid.uuid4().hex[:10], metin=text, istek_siddeti=s, kaynak=_clean(kaynak, 40),
                        kritik=bool(kritik), at=t, son=t)
            _S["istekler"].append(rec)
            _log(f"istek doğdu ({s:.2f}, {rec.kaynak}): {text}")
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
        return bool(rec is not None and rec.durum == "kabul" and not rec.reddedildi)


def propose(rid: str, soz: str = "", now: float | None = None) -> dict:
    """Lucy isteğini Eray'a önerdi (söz söylendi): Bekleyen Sorular'da `oneri` sorusu açılır. Yalnız sözdür — hiçbir
    iş başlamaz. Dönüş {"ok", "durum", "soru_id"|"neden"}. K1: reddedilmiş istek Eray uzaktayken önerilemez."""
    t = _now(now)
    with _LOCK:
        _load()
        rec = _find(rid)
        if rec is None:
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
        if rec is None:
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
    _log(f"Eray'ın cevabı {tur} → {durum}: {rec.metin}")
    held_at = float(held.get("at") or 0.0)
    same_turn = heard_at is None or held_at >= float(heard_at)
    if durum == "muzakere" and held.get("tavir") in TAVIRLAR and t - held_at < _ETIKET_TAZE_SN and same_turn:
        choose_stance(rid, str(held["tavir"]), teklif=str(held.get("teklif") or ""), now=t)
        with _LOCK:
            after = _find(rid)
            durum = after.durum if after is not None else durum
    return durum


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
        if rec is None or rec.durum != "muzakere" or rec.kritik:
            return
        rec.tavir = tavir
        rec.tavirlar = (rec.tavirlar + [{"tavir": tavir, "at": t}])[-_GECMIS_SAKLA:]
        if tavir == "gecistirme":
            _to_grudge(rec, t, _params(), "gönülsüzce geçiştirdi")
        else:
            rec.son = t
            _resolve(rec.soru_id, "yeniden üsteledi")
            rec.soru_id = _open_question(rec)
        if offer:
            rec.teklif = offer
        _save()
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
    return n


def open_items(now: float | None = None) -> list[dict]:
    """Yaşayan istekler (önerilebilir ya da müzakerede), şimdiki şiddetiyle (`guc`), güçlüden zayıfa."""
    t = _now(now)
    decay(t)
    p = _params()
    with _LOCK:
        out = [{**asdict(r), "guc": strength(r, t, p)} for r in _S["istekler"] if r.durum in CANLI]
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
            if r.durum not in CANLI:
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


def grudges(now: float | None = None) -> list[dict]:
    """Görünür ukdeler (özel iç ses okur): {id, metin, tur: "ukde", guc, at, soylendi}."""
    t = _now(now)
    p = _params()
    with _LOCK:
        _load()
        items = [(r, _ukde_strength(r, t, p)) for r in _S["istekler"] if r.durum == "ukde"]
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


def prompt_line(now: float | None = None, cap: int = BOLUM_SINIRI) -> str:
    """Bilinç satırı: önerdiği / müzakeredeki / içindeki istekler (düz cümle, sayı yok; `cap` karakter). Ukdeler
    özel iç sesin satırındadır. Salt okunur (`view`); sıra: müzakere (tavır bekleniyor) → önerdiği → içindeki."""
    oncelik = {"muzakere": 0, "onerildi": 1}
    items = sorted(view(now), key=lambda d: (oncelik.get(d["durum"], 2), -float(d["guc"])))
    if not items:
        return ""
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
IRADE_ETIKETLERI = ("tavir", "teklif", "istek", "ret")
_ETIKET_ADI = "(?:" + "|".join(ad.replace("i", "[iıIİ]") for ad in IRADE_ETIKETLERI) + ")"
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
_ISTEK_RE = re.compile(r"\[\s*istek\s*:\s*([0-9]*[.,]?[0-9]+)\s*\|\s*([^\[\]\n]{2,160})\]", re.IGNORECASE)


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
        cands = sorted((r for r in _S["istekler"] if r.durum == "muzakere"), key=lambda r: r.son, reverse=True)
        rid = cands[0].id if cands else ""
        if not rid:
            # Yarış: sesli kipte Lucy'nin cevabı, Eray'ın sözünün anlaşılmasından önce bitebilir. Etiket cevabı
            # beklenen önerinin yanında bekler; anlama o öneriyi müzakereye alırsa uygulanır (`on_answer`), almazsa
            # düşer. Tek başına hiçbir şey yapmaz (ret yalnız Anlama'dan, kanıtla).
            waiting = sorted((r for r in _S["istekler"] if r.durum == "onerildi" and _pending_open(r.soru_id)),
                             key=lambda r: r.son, reverse=True)
            if waiting:
                waiting[0].bekleyen_tavir = {"tavir": tavir, "teklif": offer, "at": t, "soru_id": waiting[0].soru_id}
                _save()
            return ""
    choose_stance(rid, tavir, teklif=offer, now=now)
    return tavir


def desire_from_tags(tags, kaynak: str = "ic_ses", now: float | None = None) -> dict:
    """İç ses düşüncesinin yapısal istek etiketi (`[istek: 0.7 | ne istediği]`, modelin kendi çıktısı) → `desire`."""
    for tag in tags or ():
        m = _ISTEK_RE.search(str(tag))
        if m:
            try:
                s = float(m.group(1).replace(",", "."))
            except ValueError:
                continue
            return desire(m.group(2), s, kaynak=kaynak, now=now)
    return {}


def handle_understanding(anlam, text: str, now: float | None = None, heard_at: float | None = None) -> list[str]:
    """Eray'ın sözü (Anlama) Lucy'nin açık bir önerisine cevap mı? Kanıtı doğrulanmış cevap (`proposal_answer`)
    `on_answer`'a gider; kanıtsız söz hiçbir şeyi değiştirmez. `heard_at`: sözün duyulduğu an (bayat tavır etiketi
    koruması; `on_answer`). Dönüş: yeni durumlar."""
    if anlam is None or not hasattr(anlam, "proposal_answer"):
        return []
    with _LOCK:
        _load()
        waiting = [(r.id, r.soru_id) for r in _S["istekler"] if r.durum in ("onerildi", "muzakere") and r.soru_id]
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
