"""Lucy'nin kendi hayatı — sevdikleri, doyması, alışkanlıkları, Eray'ın ritmi (Y1 yaşam motoru, ADR-058; spec §5).

Tek yazar burasıdır (`data/life.json`, env `JARVIS_LIFE_FILE`); `rapport`/`will` düzeni: modül `RLock`'u, atomik yazım
(benzersiz geçici dosya + `os.replace`), okuma hatasında salt-okunur kalmaz (sonraki erişim yeniden okur), kayıpla okunan
dosya `.bak` olarak yedeklenir ve sonraki yazım o yedeğe dokunmaz.

- **Katalog:** persona `yasam.etkinlikler` (karakterin önseli; kural değil, örnek) + yansımayla edinilen ilgiler
  (`kaynak="edinilen"`; önseli zamanla söner, unutma eşiğinin altında katalogdan düşer). Persona önseli silinmez.
- **Sevgi:** `(önsel·n0 + Σ w·k) / (n0 + Σ w)`, `k = (keyif + 1)/2`, `w = exp(−yaş / unutma_tau_sn)`. Kanıtsız
  deneyim (keyif None) öğretmez.
- **Doyma:** her yapışta `doyma += artis·(1 − doyma)`; kendiliğinden söner. Bekleme süresi değildir.
- **Alışkanlık:** `1 − exp(−Σ max(0, keyif)·K(saat farkı)·M(Eray'ın etkinliği)·exp(−yaş/tau))`; `K` günün saatinde
  dairesel yumuşak çekirdek. Saat hiçbir zaman tetik değildir: geçmiş yokken etkisi TAM sıfırdır.
- **Eray'ın ritmi:** yalnız tür + zaman (pencere başlığı yok; kapalı sözlük `ERAY_DURUMLARI`); saat dilimlerinde süre
  ağırlıkları olarak tutulur (art arda aynı tür birleşir, kısa parçalar süre ağırlığına katlanır, ~iki hafta saklanır).
- **Karşılaşmalar / amaç deneyimleri:** yansımanın girdisi (`unreviewed` / `mark_reviewed`).

Kilit düzeni tek yönlüdür: `life` kendi kilidi altında başka bir otoriteye yazmaz, `soul/mood`'u içe aktarmaz (mood →
life okuması tek yönlü). Parametreler `urges.params()["yasam"]`'dan, kilit alınmadan önce okunur.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Iterable, Mapping

from core.jarvis_log import swallowed as _swallowed

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from core.data_paths import data_file  # noqa: E402
STORE = data_file("JARVIS_LIFE_FILE", "life.json")

# Eray'ın ritminde kabul edilen türler (kapalı sözlük; biçim denetimi, anlama kararı değil): initiative.classify
# çıktıları (ACTIVITY_PATTERNS adları + oyun/lucy_ile/boşta/diğer) ve yokluk. Pencere başlığı asla kaydedilmez.
ERAY_DURUMLARI = ("görüşme", "izliyor", "odaklı_iş", "geziniyor", "oyun", "lucy_ile", "boşta", "diğer", "yok")
# core/presence durumları: away → yok, idle → boşta; present yalnız bir yok/boşta parçasını kapatır (→ diğer).
_VARLIK = {"away": "yok", "idle": "boşta"}
_EFORLAR = ("hafif", "orta", "yorucu")

# Mühendislik (davranış sayısı DEĞİL): kayıt halkalarının boyu, saklama, metin sınırları.
_SURUM = 1
_DENEYIM_SAKLA = 600
_KARSILASMA_SAKLA = 200
_HATIRA_SAKLA = 300
_EDINILEN_SAKLA = 200               # edinilen ilgi kayıtları (bırakılan / sönen önce düşer)
_DOYMA_SAKLA = 300                  # doyma izleri (en eskisi önce düşer; sönmüş iz zaten ~0)
_RITIM_SAKLA_SN = 14 * 86400.0      # Eray'ın ritmi ~iki hafta saklanır
_RITIM_PARCA_SINIR_SN = 86400.0     # tek parça en çok bir gün sayılır (Lucy kapalıyken geçen süre uydurulmaz)
_KANIT_SINIR = 200
_KONU_SINIR = 120
_AD_SINIR = 80
_SATIR_SINIR = 500
_SATIR_FARK = 0.05                  # önselden fark edilir sapma (satırdaki "bu aralar" ayrımı)

_LOCK = threading.RLock()


def _blank_data() -> dict:
    return {"surum": _SURUM, "son_id": 0, "deneyimler": [], "doyma": {}, "edinilen": {}, "karsilasmalar": [],
            "ritim": {"kova": {}, "acik": None}, "hatira": {}}


_S: dict = {"loaded": False, "unread": False, "readonly": False, "data": _blank_data()}


@dataclass
class Etkinlik:
    anahtar: str
    ad: str
    fiil: str
    konu: str = ""
    baglam: str = ""
    onsel: float = 0.5
    kaynak: str = "persona"
    ihtiyac: tuple = ()
    efor: str = "orta"
    duygu: dict = field(default_factory=dict)
    # C6 T5a: how Eray's current state (ERAY_HALLERI label) pulls (+) or pushes (-) this activity, -1..1 (persona prior).
    eray_hali: dict = field(default_factory=dict)
    edinme_at: float = 0.0
    durum: str = "gecerli"


@dataclass(frozen=True)
class Gorunum:
    etkinlikler: tuple
    sevgi: Mapping[str, float]
    doyma: Mapping[str, float]
    aliskanlik: Mapping[str, float]


# ---------------------------------------------------------------- yardımcılar
def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "yasam", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _fin(value: object, fallback: float) -> float:
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    return x if math.isfinite(x) else fallback


def _unit(x: float) -> float:
    return max(0.0, min(1.0, x))


def _kisa(text: object, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _y() -> dict:
    from core.mind import urges

    return urges.params()["yasam"]


def _persona_rows() -> dict:
    try:
        from soul import persona

        return persona.yasam().get("etkinlikler") or {}
    except ImportError:
        _swallowed()
        return {}


def _omni_paused() -> bool:
    """Omni duraklatıldıysa (Eray'ın özel anı) kanıt yazılmaz. Modül yüklenmemişse çalışmıyordur. Okunamazsa gizlilik
    lehine duraklatılmış sayılır."""
    mod = sys.modules.get("perception.omni_watch")
    if mod is None:
        return False
    try:
        return bool(mod.status().get("paused"))
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()
        return True


def _saat(t: float) -> float:
    """Günün yerel saati (kesirli). Yalnız öğrenilmiş bağlamın çekirdeğinde kullanılır; tetik değildir."""
    lt = time.localtime(t)
    return lt.tm_hour + lt.tm_min / 60.0 + lt.tm_sec / 3600.0


def _cekirdek(h1: float, h2: float, sigma: float) -> float:
    d = abs(h1 - h2) % 24.0
    d = min(d, 24.0 - d)
    return math.exp(-(d * d) / (2.0 * sigma * sigma))


def _gun(t: float) -> int:
    return datetime.date.fromtimestamp(t).toordinal()


# ---------------------------------------------------------------- kalıcılık
def _valid_records(value: object, need: tuple, lossy: list, what: str) -> list:
    if not isinstance(value, list):
        if value is not None:
            lossy.append(f"{what} liste değil")
        return []
    out = []
    for rec in value:
        if isinstance(rec, dict) and all(k in rec for k in need) and isinstance(rec.get("id"), str):
            if isinstance(rec.get("at"), (int, float)):
                out.append(rec)
                continue
        lossy.append(f"bozuk {what} kaydı atlandı")
    return out


def _valid_map(value: object, lossy: list, what: str) -> dict:
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items() if isinstance(v, dict)}
    if value is not None:
        lossy.append(f"{what} sözlük değil")
    return {}


def _kova_gecerli(key: object, value: object) -> bool:
    """Ritim kovası biçimi `gün|saat|tür` (biçim denetimi): gün sıra numarası, saat 0..23, tür kapalı sözlükte; değer
    sonlu pozitif süre (bool değil)."""
    if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not (math.isfinite(value) and value > 0):
        return False
    parts = key.split("|")
    if len(parts) != 3 or not all(x.isascii() and x.isdigit() for x in parts[:2]):
        return False
    return 0 <= int(parts[1]) <= 23 and parts[2] in ERAY_DURUMLARI


def _sira(ident: object) -> int:
    """`d12` / `k3` / `e7` → 12 / 3 / 7; sıralı olmayan kimlik (okunamazken üretilen) → 0."""
    tail = str(ident)[1:]
    return int(tail) if tail.isascii() and tail.isdigit() else 0


def _parse(raw: str, lossy: list) -> dict:
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
        lossy.append("geçersiz JSON")
    if not isinstance(data, dict):
        if not lossy:
            lossy.append("kök sözlük değil")
        data = {}
    out = _blank_data()
    out["son_id"] = int(_fin(data.get("son_id"), 0.0))
    out["deneyimler"] = _valid_records(data.get("deneyimler"), ("id", "anahtar", "at"), lossy, "deneyim")
    out["karsilasmalar"] = _valid_records(data.get("karsilasmalar"), ("id", "konu", "at"), lossy, "karşılaşma")
    out["doyma"] = _valid_map(data.get("doyma"), lossy, "doyma")
    out["edinilen"] = _valid_map(data.get("edinilen"), lossy, "edinilen")
    out["hatira"] = _valid_map(data.get("hatira"), lossy, "hatıra")
    ritim = data.get("ritim")
    if isinstance(ritim, dict) and isinstance(ritim.get("kova"), dict):
        kova = {k: float(v) for k, v in ritim["kova"].items() if _kova_gecerli(k, v)}
        if len(kova) != len(ritim["kova"]):
            lossy.append("bozuk ritim kovası atlandı")
        out["ritim"]["kova"] = kova
    elif ritim is not None:
        lossy.append("ritim bozuk")
    # Yeni süreç: önceki sürecin açık parçası bilinmez (Lucy kapalıyken ne olduğu uydurulmaz).
    ids = [_sira(r["id"]) for r in out["deneyimler"] + out["karsilasmalar"]] + [_sira(k) for k in out["edinilen"]]
    out["son_id"] = max([out["son_id"], *ids])
    return out


def _merge_pending(data: dict, pending: dict) -> bool:
    """Dosya okunamazken bellekte biriken yazımları (kimlikleri sıralı değil, çakışmaz) okunan veriye kat. Bir şey
    katıldıysa True."""
    added = False
    for name in ("deneyimler", "karsilasmalar"):
        ids = {r["id"] for r in data[name]}
        new = [r for r in pending[name] if r.get("id") not in ids]
        data[name] += new
        added = added or bool(new)
    for name, stamp in (("doyma", "t"), ("hatira", "t"), ("edinilen", "edinme_at")):
        for key, rec in pending[name].items():
            old = data[name].get(key)
            if old is None or _fin(rec.get(stamp), 0.0) >= _fin(old.get(stamp), 0.0):
                data[name][key] = rec
                added = True
    kova = data["ritim"]["kova"]
    for key, sec in pending["ritim"]["kova"].items():
        kova[key] = kova.get(key, 0.0) + sec
        added = True
    if pending["ritim"].get("acik"):
        data["ritim"]["acik"] = pending["ritim"]["acik"]
        added = True
    return added


def _backup(raw: str, lossy: list) -> None:
    bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.bak")
    try:
        bak.write_text(raw, encoding="utf-8")
        _log(f"yaşam dosyası kayıpla okundu ({'; '.join(lossy)[:200]}); yedek: {bak.name}")
    except OSError:
        _S["readonly"] = True
        _swallowed()


def _load() -> None:
    if _S["loaded"]:
        return
    try:
        raw = STORE.read_text(encoding="utf-8")
    except FileNotFoundError:
        _S["loaded"], _S["unread"] = True, False
        return
    except OSError as exc:
        # Geçici okuma hatası süreç boyu salt-okunur yapmaz: sonraki erişim yeniden okur; okunana dek üzerine yazılmaz.
        if not _S["unread"]:
            _log(f"yaşam dosyası okunamadı, yeniden denenecek ({type(exc).__name__}: {exc})"[:300])
        _S["unread"] = True
        _swallowed()
        return
    was_unread = bool(_S["unread"])
    _S["loaded"], _S["unread"] = True, False
    lossy: list = []
    data = _parse(raw, lossy)
    if lossy:
        _backup(raw, lossy)
    # Yeniden başlatma: açık kalmış deneyim keyifsiz kapanır (uydurulmuş sonuçla sevgi değişmez).
    acik = False
    for rec in data["deneyimler"]:
        if rec.get("acik"):
            rec.update(acik=False, keyif=None, kapanis="yeniden_baslatma")
            acik = True
    if was_unread and _merge_pending(data, _S["data"]):
        acik = True
    _S["data"] = data
    if acik:
        _save()


def _save() -> None:
    if _S["readonly"] or _S["unread"]:
        return
    data = _S["data"]
    deneyimler = data["deneyimler"]
    if len(deneyimler) > _DENEYIM_SAKLA:
        acik = [r for r in deneyimler if r.get("acik")]
        yer = _DENEYIM_SAKLA - len(acik)
        kapali = [r for r in deneyimler if not r.get("acik")][-yer:] if yer > 0 else []
        keep = {id(r) for r in acik + kapali}
        data["deneyimler"] = [r for r in deneyimler if id(r) in keep]
    data["karsilasmalar"] = data["karsilasmalar"][-_KARSILASMA_SAKLA:]
    if len(data["hatira"]) > _HATIRA_SAKLA:
        recent = sorted(data["hatira"].items(), key=lambda kv: _fin(kv[1].get("t"), 0.0))[-_HATIRA_SAKLA:]
        data["hatira"] = dict(recent)
    if len(data["edinilen"]) > _EDINILEN_SAKLA:
        order = sorted(data["edinilen"].items(),
                       key=lambda kv: (kv[1].get("durum") == "gecerli", _fin(kv[1].get("edinme_at"), 0.0)))
        data["edinilen"] = dict(order[-_EDINILEN_SAKLA:])
    if len(data["doyma"]) > _DOYMA_SAKLA:
        recent = sorted(data["doyma"].items(), key=lambda kv: _fin(kv[1].get("t"), 0.0))[-_DOYMA_SAKLA:]
        data["doyma"] = dict(recent)
    tmp = STORE.with_name(f"{STORE.name}.{uuid.uuid4().hex}.tmp")
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError:
        _swallowed()
        try:
            tmp.unlink()
        except OSError:
            pass


def _new_id(prefix: str) -> str:
    if _S["unread"]:
        # Dosya okunamazken sıra bilinmez: çakışmayan kimlik; okununca kayıt dosyadakilere katılır (`_merge_pending`).
        return f"{prefix}u{uuid.uuid4().hex[:12]}"
    data = _S["data"]
    data["son_id"] = int(data["son_id"]) + 1
    return f"{prefix}{data['son_id']}"


# ---------------------------------------------------------------- katalog
def _from_persona(key: str, row: dict) -> Etkinlik | None:
    ad, fiil = row.get("ad"), row.get("fiil")
    if not (isinstance(ad, str) and ad.strip() and isinstance(fiil, str) and fiil.strip()):
        return None
    ihtiyac = row.get("ihtiyac")
    ham_duygu = row.get("duygu")
    duygu = ham_duygu if isinstance(ham_duygu, dict) else {}
    efor = row.get("efor") if row.get("efor") in _EFORLAR else "orta"
    return Etkinlik(anahtar=key, ad=ad.strip(), fiil=fiil.strip(), konu=_kisa(row.get("konu"), _KONU_SINIR),
                    baglam=_kisa(row.get("baglam"), 40), onsel=_unit(_fin(row.get("sevgi"), 0.5)), kaynak="persona",
                    ihtiyac=tuple(str(x) for x in ihtiyac) if isinstance(ihtiyac, (list, tuple)) else (),
                    efor=str(efor),
                    duygu={str(k): _fin(v, 0.0) for k, v in duygu.items() if math.isfinite(_fin(v, math.nan))},
                    eray_hali=_eray_hali(row.get("eray_hali")))


def _eray_hali(raw: object) -> dict:
    """Persona `eray_hali` row -> {ERAY_HALLERI label: weight in [-1, 1]}; unknown labels and non-numbers dropped."""
    if not isinstance(raw, dict):
        return {}
    try:
        from core.understanding.schema import ERAY_HALLERI
    except ImportError:
        return {}
    return {str(k): max(-1.0, min(1.0, _fin(v, 0.0))) for k, v in raw.items()
            if str(k) in ERAY_HALLERI and math.isfinite(_fin(v, math.nan))}


def _acquired_prior(rec: dict, t: float, p: dict) -> float:
    age = max(0.0, t - _fin(rec.get("edinme_at"), t))
    return _unit(_fin(rec.get("onsel"), 0.0)) * math.exp(-age / p["sevgi"]["edinilen_tau_sn"])


def _catalog(rows: dict, t: float, p: dict) -> list[Etkinlik]:
    out = [e for e in (_from_persona(k, r) for k, r in rows.items()) if e is not None]
    persona_keys = {e.anahtar for e in out}
    esik = p["sevgi"]["unutma_esigi"]
    for key, rec in _S["data"]["edinilen"].items():
        if key in persona_keys or rec.get("durum") != "gecerli":
            continue
        prior = _acquired_prior(rec, t, p)
        if prior <= esik:
            continue   # ilgisi söndü
        out.append(Etkinlik(anahtar=key, ad=str(rec.get("ad") or key), fiil=str(rec.get("fiil") or ""),
                            konu=str(rec.get("konu") or ""), baglam=str(rec.get("baglam") or ""), onsel=prior,
                            kaynak="edinilen", efor=rec.get("efor") if rec.get("efor") in _EFORLAR else "orta",
                            edinme_at=_fin(rec.get("edinme_at"), t), durum="gecerli"))
    return out


def _prior(key: str, rows: dict, t: float, p: dict) -> float:
    row = rows.get(key)
    if isinstance(row, dict):
        e = _from_persona(key, row)
        if e is not None:
            return e.onsel
    rec = _S["data"]["edinilen"].get(key)
    if rec is not None and rec.get("durum") == "gecerli":
        return _acquired_prior(rec, t, p)
    return 0.5


def catalog(now: float | None = None) -> list[Etkinlik]:
    """Persona + sönmemiş edinilen etkinlikler."""
    t, p, rows = _now(now), _y(), _persona_rows()
    with _LOCK:
        _load()
        return _catalog(rows, t, p)


# ---------------------------------------------------------------- sevgi / doyma / alışkanlık (kilit altında)
def _closed(key: str) -> list:
    return [r for r in _S["data"]["deneyimler"]
            if r.get("anahtar") == key and not r.get("acik") and r.get("keyif") is not None]


def _sevgi(key: str, prior: float, t: float, p: dict) -> float:
    n0, tau = p["sevgi"]["n0"], p["sevgi"]["unutma_tau_sn"]
    num, den = prior * n0, n0
    for r in _closed(key):
        w = math.exp(-max(0.0, t - _fin(r.get("at"), t)) / tau)
        num += w * (_fin(r.get("keyif"), 0.0) + 1.0) / 2.0
        den += w
    return _unit(num / den)


def _doyma(key: str, t: float, p: dict) -> float:
    rec = _S["data"]["doyma"].get(key)
    if not rec:
        return 0.0
    age = max(0.0, t - _fin(rec.get("t"), t))
    return _unit(_fin(rec.get("d"), 0.0) * math.exp(-age / p["doyma"]["tau_sn"]))


def _aliskanlik(key: str, eray: str, t: float, p: dict) -> float:
    a = p["aliskanlik"]
    h = _saat(t)
    total = 0.0
    for r in _closed(key):
        k = _fin(r.get("keyif"), 0.0)
        if k <= 0.0:
            continue
        at = _fin(r.get("at"), t)
        m = 1.0 if r.get("eray") == eray else a["etkinlik_benzerlik"]
        total += k * _cekirdek(_saat(at), h, a["ritim_genislik_sa"]) * m * math.exp(-max(0.0, t - at) / a["tau_sn"])
    return _unit(1.0 - math.exp(-total))


def sevgi(anahtar: str, now: float | None = None) -> float:
    t, p, rows = _now(now), _y(), _persona_rows()
    with _LOCK:
        _load()
        return _sevgi(anahtar, _prior(anahtar, rows, t, p), t, p)


def doyma(anahtar: str, now: float | None = None) -> float:
    t, p = _now(now), _y()
    with _LOCK:
        _load()
        return _doyma(anahtar, t, p)


def aliskanlik(anahtar: str, eray_etkinlik: str, now: float | None = None) -> float:
    t, p = _now(now), _y()
    with _LOCK:
        _load()
        return _aliskanlik(anahtar, str(eray_etkinlik or ""), t, p)


def view(eray_etkinlik: str, now: float | None = None) -> Gorunum:
    """Karar anının salt-okunur görünümü (tek kilit geçişi). Hiçbir şey yayınlamaz, hiçbir şey yazmaz."""
    t, p, rows = _now(now), _y(), _persona_rows()
    eray = str(eray_etkinlik or "")
    with _LOCK:
        _load()
        cat = _catalog(rows, t, p)
        sv = {e.anahtar: _sevgi(e.anahtar, e.onsel, t, p) for e in cat}
        dy = {e.anahtar: _doyma(e.anahtar, t, p) for e in cat}
        al = {e.anahtar: _aliskanlik(e.anahtar, eray, t, p) for e in cat}
    return Gorunum(etkinlikler=tuple(cat), sevgi=MappingProxyType(sv), doyma=MappingProxyType(dy),
                   aliskanlik=MappingProxyType(al))


# ---------------------------------------------------------------- deneyimler
def note_done(anahtar: str, eray_etkinlik: str, kanit: str = "", amac_id: str = "", now: float | None = None) -> str:
    """Bir etkinlik yapıldı (kanıtla; komut başarı değildir — çağıran kanıtı görünce çağırır): açık deneyim açılır,
    doyma artar. Deneyim kimliği `d<N>` döner. Görüşmede ya da Omni duraklatılmışken kanıt saklanmaz."""
    key = _kisa(anahtar, _AD_SINIR)
    if not key:
        return ""
    t, p = _now(now), _y()
    eray = eray_etkinlik if eray_etkinlik in ERAY_DURUMLARI else ""
    gizli = eray == "görüşme" or _omni_paused()
    with _LOCK:
        _load()
        did = _new_id("d")
        _S["data"]["deneyimler"].append({
            "id": did, "anahtar": key, "eray": eray, "at": t, "kanit": "" if gizli else _kisa(kanit, _KANIT_SINIR),
            "amac_id": _kisa(amac_id, 40), "acik": True, "keyif": None, "kapanis": "", "kapanis_at": None,
            "incelendi": False})
        cur = _doyma(key, t, p)
        _S["data"]["doyma"][key] = {"d": cur + p["doyma"]["artis"] * (1.0 - cur), "t": t}
        _save()
        return did


def note_outcome(deneyim_id: str, keyif: float | None, kanit: str = "", now: float | None = None) -> bool:
    """Deneyimi kapat. `keyif` −1..1 (kanıttan); None → öğrenmeden kapanır. Bilinmeyen / kapalı deneyim → False."""
    t = _now(now)
    k = None if keyif is None else _fin(keyif, math.nan)
    k = None if k is None or not math.isfinite(k) else max(-1.0, min(1.0, k))
    paused = _omni_paused()
    with _LOCK:
        _load()
        rec = next((r for r in _S["data"]["deneyimler"] if r.get("id") == deneyim_id), None)
        if rec is None or not rec.get("acik"):
            return False
        gizli = paused or rec.get("eray") == "görüşme"
        rec.update(acik=False, keyif=k, kapanis="sonuc", kapanis_at=t,
                   kapanis_kanit="" if gizli else _kisa(kanit, _KANIT_SINIR))
        _save()
        return True


@dataclass(frozen=True)
class KeyifGirdisi:
    """Bir deneyimin kanıtı (spec §6, K12): açılış/kapanış ölçümleri + Eray'ın tepkisi + nasıl bittiği."""
    sikilma_once: float
    sikilma_sonra: float
    valens_once: float
    valens_sonra: float
    oyunbaz_once: float
    oyunbaz_sonra: float
    eray_arti: float = 0.0
    eray_eksi: float = 0.0
    kesildi: bool = False
    dogal_bitti: bool = False
    cevapsiz: bool = False


_SIFIR = 1e-9   # mühendislik: ölçüm farkının "değişmedi" sayıldığı sınır


def keyif(g: KeyifGirdisi) -> float | None:
    """Kanıttan keyif (−1..1). Ağırlıklar `ic_dunya.yasam.keyif`. Hiçbir kanıt yoksa (fark yok, Eray'dan işaret yok,
    bayrak yok) None: uydurulmuş deneyim sevgiyi değiştirmez."""
    w = _y()["keyif"]
    d_sik = _fin(g.sikilma_once, 0.0) - _fin(g.sikilma_sonra, 0.0)
    d_duygu = ((_fin(g.valens_sonra, 0.0) - _fin(g.valens_once, 0.0))
               + (_fin(g.oyunbaz_sonra, 0.0) - _fin(g.oyunbaz_once, 0.0))) / 2.0
    arti, eksi = _unit(_fin(g.eray_arti, 0.0)), _unit(_fin(g.eray_eksi, 0.0))
    if (abs(d_sik) < _SIFIR and abs(d_duygu) < _SIFIR and arti < _SIFIR and eksi < _SIFIR
            and not (g.kesildi or g.dogal_bitti or g.cevapsiz)):
        return None
    k = (float(w["sikilma"]) * d_sik + float(w["duygu"]) * d_duygu + float(w["eray"]) * (arti - eksi)
         - float(w["kesilme"]) * float(bool(g.kesildi)) + float(w["dogal_bitis"]) * float(bool(g.dogal_bitti))
         - float(w["cevapsiz"]) * float(bool(g.cevapsiz)))
    return max(-1.0, min(1.0, k)) if math.isfinite(k) else None


def open_experiences() -> list[dict]:
    with _LOCK:
        _load()
        return [dict(r) for r in _S["data"]["deneyimler"] if r.get("acik")]


# ---------------------------------------------------------------- karşılaşmalar / yansıma girdisi
def note_encounter(konu: str, tur: str, guc: float, kanit: str, now: float | None = None) -> str:
    """Lucy'nin güçlü tepki verdiği bir şey (yeni ilgi adayı; ilgi değil, yansımanın girdisi). `k<N>` döner.
    Omni duraklatılmışken hiçbir şey kaydedilmez ("" döner). Dış içerik veridir."""
    text = _kisa(konu, _KONU_SINIR)
    if not text or _omni_paused():
        return ""
    t = _now(now)
    with _LOCK:
        _load()
        kid = _new_id("k")
        _S["data"]["karsilasmalar"].append({"id": kid, "konu": text, "tur": _kisa(tur, 40),
                                            "guc": _unit(_fin(guc, 0.0)), "kanit": _kisa(kanit, _KANIT_SINIR),
                                            "at": t, "incelendi": False})
        _save()
        return kid


def unreviewed() -> dict:
    with _LOCK:
        _load()
        data = _S["data"]
        return {"karsilasmalar": [dict(r) for r in data["karsilasmalar"] if not r.get("incelendi")],
                "deneyimler": [dict(r) for r in data["deneyimler"]
                               if r.get("amac_id") and not r.get("acik") and not r.get("incelendi")]}


def mark_reviewed(ids: Iterable[str]) -> None:
    wanted = {str(i) for i in ids}
    if not wanted:
        return
    with _LOCK:
        _load()
        data = _S["data"]
        for rec in data["karsilasmalar"] + data["deneyimler"]:
            if rec.get("id") in wanted:
                rec["incelendi"] = True
        _save()


# ---------------------------------------------------------------- edinilen ilgiler
def add_acquired(ad: str, fiil: str, konu: str, baglam: str, onsel: float, kanit: str,
                 now: float | None = None) -> str:
    name, verb, ctx = _kisa(ad, _AD_SINIR), _kisa(fiil, 40), _kisa(baglam, 40)
    o = _fin(onsel, math.nan)
    if not name or not verb or not math.isfinite(o) or (ctx and ctx not in ERAY_DURUMLARI):
        return ""
    t = _now(now)
    with _LOCK:
        _load()
        key = _new_id("e")
        _S["data"]["edinilen"][key] = {"ad": name, "fiil": verb, "konu": _kisa(konu, _KONU_SINIR),
                                       "baglam": ctx, "onsel": _unit(o),
                                       "kanit": _kisa(kanit, _KANIT_SINIR), "edinme_at": t, "durum": "gecerli"}
        _save()
        return key


def set_acquired_onsel(anahtar: str, onsel: float, now: float | None = None) -> bool:
    """Edinilen ilginin önselini yenile (yansıma pekiştirdi): önsel ve sönmenin başlangıcı tazelenir. Persona → False."""
    o = _fin(onsel, math.nan)
    if not math.isfinite(o):
        return False
    t = _now(now)
    with _LOCK:
        _load()
        rec = _S["data"]["edinilen"].get(anahtar)
        if rec is None or rec.get("durum") != "gecerli":
            return False
        rec.update(onsel=_unit(o), edinme_at=t)
        _save()
        return True


def drop_acquired(anahtar: str, neden: str = "") -> bool:
    """Edinilen ilgiyi bırak. Persona etkinliği bırakılamaz (False)."""
    with _LOCK:
        _load()
        rec = _S["data"]["edinilen"].get(anahtar)
        if rec is None or rec.get("durum") != "gecerli":
            return False
        rec.update(durum="birakildi", neden=_kisa(neden, _KONU_SINIR))
        _save()
        return True


# ---------------------------------------------------------------- Eray'ın ritmi (tür + zaman)
def _fold(kova: dict, tur: str, start: float, end: float) -> None:
    """[start, end) süresini (gün, saat dilimi, tür) süre ağırlıklarına katla."""
    end = min(end, start + _RITIM_PARCA_SINIR_SN)
    start = max(start, end - _RITIM_SAKLA_SN)
    s = start
    while s < end:
        lt = time.localtime(s)
        into = lt.tm_min * 60 + lt.tm_sec + (s - math.floor(s))
        nxt = min(end, s + 3600.0 - into)
        if nxt <= s:
            nxt = min(end, s + 1.0)
        key = f"{_gun(s)}|{lt.tm_hour}|{tur}"
        kova[key] = kova.get(key, 0.0) + (nxt - s)
        s = nxt


def _prune(kova: dict, t: float) -> None:
    today = _gun(t)
    oldest = _gun(t - _RITIM_SAKLA_SN)
    for key in [k for k in kova if not oldest <= int(k.split("|", 1)[0]) <= today + 1]:
        del kova[key]


def _rhythm_buckets(t: float) -> dict:
    ritim = _S["data"]["ritim"]
    kova = dict(ritim["kova"])
    acik = ritim.get("acik")
    if acik and t > acik["at"]:
        _fold(kova, acik["tur"], acik["at"], t)
    _prune(kova, t)
    return kova


def note_eray_state(tur: str, now: float | None = None) -> None:
    """Eray'ın etkinlik / varlık değişimi (yalnız tür + zaman; başlık asla). Kapalı sözlük dışı girdi reddedilir.
    Tür değişmediyse hiçbir şey yazılmaz (art arda aynı tür birleşir)."""
    if not isinstance(tur, str):
        return
    if tur in _VARLIK:
        tur = _VARLIK[tur]
    elif tur != "present" and tur not in ERAY_DURUMLARI:
        return
    t = _now(now)
    with _LOCK:
        _load()
        ritim = _S["data"]["ritim"]
        acik = ritim.get("acik")
        if tur == "present":
            if not acik or acik["tur"] not in ("yok", "boşta"):
                return
            tur = "diğer"
        if acik and acik["tur"] == tur:
            return
        if acik:
            _fold(ritim["kova"], acik["tur"], acik["at"], t)
        ritim["acik"] = {"tur": tur, "at": t}
        _prune(ritim["kova"], t)
        _save()


def expected_liveliness(now: float | None = None) -> float | None:
    """Eray bu saatlerde genelde ne kadar hareketli (0..1): aynı çekirdekle, sürelerle ağırlıklı ortalama. Veri yok →
    None. Tetik değildir; `soul/mood` enerji hedefini buna hafifçe çeker."""
    t, p = _now(now), _y()
    tablo = p["ritim"]["hareketlilik"]
    sigma = p["aliskanlik"]["ritim_genislik_sa"]
    with _LOCK:
        _load()
        kova = _rhythm_buckets(t)
    if not kova:
        return None
    h = _saat(t)
    num = den = 0.0
    for key, sec in kova.items():
        _, slot, tur = key.split("|", 2)
        w = _cekirdek(int(slot) + 0.5, h, sigma) * sec
        num += w * _unit(_fin(tablo.get(tur, tablo.get("diğer", 0.5)), 0.5))
        den += w
    return _unit(num / den) if den > 0.0 else None


def rhythm_confidence(now: float | None = None) -> float:
    """Ritme güven: `1 − exp(−veri_günü / guven_tau_gun)`. Veri yok → tam 0."""
    t, p = _now(now), _y()
    with _LOCK:
        _load()
        kova = _rhythm_buckets(t)
    days = len({k.split("|", 1)[0] for k in kova})
    return 1.0 - math.exp(-days / p["ritim"]["guven_tau_gun"])


# ---------------------------------------------------------------- hatırlama izi
def note_recalled(kaynak_id: str, now: float | None = None) -> None:
    """Bir anıyı düşündü: iz tazelenir (doyma gibi; kendiliğinden söner)."""
    key = _kisa(kaynak_id, _AD_SINIR)
    if not key:
        return
    t, p = _now(now), _y()
    with _LOCK:
        _load()
        cur = _trace(key, t, p)
        _S["data"]["hatira"][key] = {"iz": cur + p["doyma"]["artis"] * (1.0 - cur), "t": t}
        _save()


def _trace(key: str, t: float, p: dict) -> float:
    rec = _S["data"]["hatira"].get(key)
    if not rec:
        return 0.0
    age = max(0.0, t - _fin(rec.get("t"), t))
    return _unit(_fin(rec.get("iz"), 0.0) * math.exp(-age / p["doyma"]["tau_sn"]))


def recall_trace(kaynak_id: str, now: float | None = None) -> float:
    t, p = _now(now), _y()
    with _LOCK:
        _load()
        return _trace(_kisa(kaynak_id, _AD_SINIR), t, p)


# ---------------------------------------------------------------- bilinç satırı
def _ad(e: Etkinlik) -> str:
    return "" if any(c.isdigit() for c in e.ad) else e.ad


def _join(items: list) -> str:
    return ", ".join(x for x in items if x)


def prompt_line(now: float | None = None) -> str:
    """Kendi hayatının sayısız özeti (model okur; Lucy'nin cümlesi değil, durum bildirimi). Uzunluk mühendislik."""
    t, p, rows = _now(now), _y(), _persona_rows()
    with _LOCK:
        _load()
        cat = _catalog(rows, t, p)
        sv = {e.anahtar: _sevgi(e.anahtar, e.onsel, t, p) for e in cat}
    if not cat:
        return ""
    ranked = sorted(cat, key=lambda e: sv[e.anahtar], reverse=True)
    parts = []
    sevdikleri = _join([_ad(e) for e in ranked[:4]])
    if sevdikleri:
        parts.append(f"Sevdiğin uğraşlar: {sevdikleri}.")
    artan = _join([_ad(e) for e in ranked if sv[e.anahtar] - e.onsel >= _SATIR_FARK][:3])
    if artan:
        parts.append(f"Bu aralar daha çok tadını aldığın: {artan}.")
    azalan = _join([_ad(e) for e in ranked if e.onsel - sv[e.anahtar] >= _SATIR_FARK][:3])
    if azalan:
        parts.append(f"Son zamanlarda pek keyif vermeyen: {azalan}.")
    yeni = _join([_ad(e) for e in cat if e.kaynak == "edinilen"][:3])
    if yeni:
        parts.append(f"Yeni ilgilerin: {yeni}.")
    line = " ".join(parts)
    if len(line) > _SATIR_SINIR:
        line = line[:_SATIR_SINIR].rsplit(" ", 1)[0]
    return "".join(c for c in line if not c.isdigit())


# ---------------------------------------------------------------- test
def reset_for_tests(path: str | None = None) -> None:
    """Bellek durumunu sıfırla (yeni süreç eşdeğeri); dosyaya dokunmaz. `path` verilirse depo oraya taşınır."""
    global STORE
    with _LOCK:
        if path:
            STORE = Path(path)
        _S.update(loaded=False, unread=False, readonly=False, data=_blank_data())
