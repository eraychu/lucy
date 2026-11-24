"""Ricalar ve izlenimler — Lucy'nin Eray'la ilişkisinden doğan davranış bilgisi (ADR-044; vizyon §8A).

Huy ayarı yoktur ("konuşkanlık %70" robotik olurdu; Eray 2026-11-20). Lucy'nin karakteri sabittir (persona); değişen
şey ilişkidir:

- **Rica:** Eray bir şey istediğinde ("bu video boyunca sus", "daha çok yorum yap", "bana bu kadar küsme") Lucy bunu
  kabul ettiği bir söz olarak tutar. Ne zamana kadar geçerli olduğunu anlama katmanı sözden çıkarır (`gecerlilik`);
  burada yalnız DURUMA bakılır: `bu_etkinlik` / `belirsiz` → durum değişince (başka video, başka iş) biter; `bugun` →
  gün dönünce; `kalici` → Eray vazgeçene ya da "eski haline dön" diyene kadar. Sönme sabiti (eskiden 45 dk / 5 dk) yok.
- **İzlenim:** Lucy'nin Eray'ın tepkilerinden kendi değerlendirmesiyle, kanıtla edindiği bilgi ("oyun oynarken laf
  atınca sinirleniyor"). Sayaç yok; çelişen kanıt ayrıca kaydedilir, değerlendirmeyi model yapar (C6).

Hepsi düz cümledir, bilinç bloğuna girer (`prompt_line`) ve istek motorunu yönlendirir (`tilt`). Tek yazar bu modül;
`initiative.restrain/release` buraya iner. Kalıcılık `data/rapport.json` (git dışı).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed
from core.understanding.schema import DAVRANISLAR, GECERLILIK

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from core.data_paths import data_file  # noqa: E402
STORE = data_file("JARVIS_RAPPORT_FILE", "rapport.json")
# "konuşma" şemsiyedir: sus ricası yorumu, seslenmeyi, iç sesi ve anlatımı da kapsar.
KONUSMA_ALTI = ("yorum", "seslenme", "ic_ses", "anlatim")
# Lucy'yle konuşmak ya da bilgisayardan uzaklaşmak "yeni bir etkinlik" değildir: rica sürer.
_GECIS_SAYILMAZ = ("lucy_ile", "boşta")
# `silme` (how much Lucy asks before a PERMANENT delete; judged deletion, design 2026-11-24) is not a restraint on
# speech and its requests are scoped by what they name ("temp'i sorma" / "fotoğrafları hep sor"): a general
# "konuşabilirsin" release does not end it, and a new one does not supersede an older one (the judge reads them
# newest first; a newer one overrides where they overlap).
_KISMA_DISI = ("silme",)
# `silme` izlenimler are the judged-deletion judge's facts only (written by the approval hook, `kaynak` "silme:…"): they
# never enter Lucy's consciousness line (a target name there would persist an injection and push real character
# impressions out of the last six) and the acquaintance evaluation can neither write nor touch them.
_SILME_KAYNAK = "silme:"
_GECERLILIK_TR = {"bu_etkinlik": "bu iş sürdükçe", "bugun": "bugün", "kalici": "artık hep", "belirsiz": "şimdilik"}

_LOCK = threading.RLock()


@dataclass
class Rica:
    id: str
    metin: str
    davranis: str
    yon: str                 # artir | azalt
    siddet: float
    gecerlilik: str
    ayrinti: str = ""
    at: float = 0.0
    durum_baglami: dict = field(default_factory=dict)   # {"tur", "medya"} — kabul edildiği an
    gun: str = ""
    durum: str = "gecerli"   # gecerli | bitti
    bitis: str = ""


@dataclass
class Izlenim:
    id: str
    metin: str
    davranis: str = ""
    yon: str = ""
    siddet: float = 0.5
    baglam: str = ""          # etkinlik türü ("oyun", "izliyor") ya da "" (her yerde)
    kanit: list = field(default_factory=list)
    karsi_kanit: list = field(default_factory=list)
    at: float = 0.0
    durum: str = "gecerli"    # gecerli | birakildi
    guncellendi: float = 0.0  # C6: last reinforce / weaken
    kaynak: str = ""          # C6: who formed it ("tanima:<model>"; "" = older records)
    hedef: dict = field(default_factory=dict)   # data fields of a `silme` izlenim: {"sahip", "yol"} (never inside `metin`)


# C6: impressions may also target a feeling (jealousy sensitivity, `soul/jealousy_guard`); requests cannot.
IZLENIM_DAVRANISLAR = (*DAVRANISLAR, "kiskanclik")
# Exact-match targets: a "genel" request/impression does not tilt a feeling.
_SADECE_KENDISI = ("kiskanclik",)
# Engineering bounds (storage, not behaviour): evidence entries kept per impression, released impressions kept on disk,
# evidence reference / paraphrase length. Evidence = "<eval_id>:<evidence_id> | <model paraphrase>" (PRIV: never raw
# Eray text; the paraphrase is the model's).
_KANIT_SAKLA = 12
_BIRAKILDI_SAKLA = 30
_REF_KIRP = 60
_OZET_KIRP = 120
_KANIT_AYRAC = " | "

# `ops`: dosya okunamazken (unread) yapılan değiştirici işlemler (bırak, bitir, sıfırla, yeni ricanın eskiyi bitirmesi,
# izlenim güçlendirme/zayıflatma/bırakma, kanıt silme). Dosya okununca dosyadaki kayıtlara da uygulanır (tur 3 #3).
_S: dict = {"ricalar": [], "izlenimler": [], "loaded": False, "readonly": False, "unread": False, "ops": []}


def _day(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _records(cls, items, lossy: list) -> list:
    """Kayıtları tek tek kur: bilinmeyen alan atılır (yeni şema / sürüm düşürme), bozuk kayıt tek başına atlanır.
    Kayıpla okunan her şey `lossy`'ye yazılır (dosya ezilmeden önce yedeklenir)."""
    if items is None:
        return []
    if not isinstance(items, list):
        lossy.append(f"{cls.__name__}: liste değil")
        return []
    names = {f.name for f in fields(cls)}
    out = []
    for d in items:
        if not isinstance(d, dict):
            lossy.append(f"{cls.__name__}: kayıt sözlük değil")
            continue
        extra = sorted(set(d) - names)
        if extra:
            lossy.append(f"{cls.__name__}: bilinmeyen alan {extra}")
        try:
            out.append(cls(**{k: v for k, v in d.items() if k in names}))
        except TypeError:
            lossy.append(f"{cls.__name__}: eksik alanlı kayıt atlandı")
    return out


def _backup(raw: str, lossy: list) -> None:
    """Hata avı C9: kayıpla okunan dosya bir sonraki kayıtla ezilmeden önce yedeklenir; yedek alınamazsa dosyanın
    üzerine hiç yazılmaz (yalnız bellekte)."""
    bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.bak")
    try:
        bak.write_text(raw, encoding="utf-8")
        _log(f"rapport dosyası kayıpla okundu ({'; '.join(lossy)[:200]}); yedek: {bak.name}")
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
        _S["loaded"], _S["unread"], _S["ops"] = True, False, []
        if was_unread and (_S["ricalar"] or _S["izlenimler"]):
            _save()   # okunamazken verilen ricalar (dosya yokmuş) diske yazılır
        return
    except OSError as exc:
        # Tur 2 N6: geçici okuma hatası (antivirüs / yedekleme kilidi) süreç boyu salt-okunur yapmaz: `loaded` False
        # kalır, sonraki erişim yeniden okur. Okunana kadar dosyanın üzerine yazılmaz (_save); arada verilen ricalar
        # bellekte tutulur ve okununca dosyadakilerle birleştirilir.
        if not _S.get("unread"):
            _log(f"rapport dosyası okunamadı, yeniden denenecek ({type(exc).__name__}: {exc})"[:300])
        _S["unread"] = True
        _swallowed()
        return
    was_unread = bool(_S.get("unread"))
    ops = list(_S.get("ops") or [])
    _S["loaded"], _S["unread"], _S["ops"] = True, False, []
    pending_r, pending_i = list(_S["ricalar"]), list(_S["izlenimler"])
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
    _S["ricalar"] = _records(Rica, data.get("ricalar"), lossy)
    _S["izlenimler"] = _records(Izlenim, data.get("izlenimler"), lossy)
    if lossy:
        _backup(raw, lossy)
    if was_unread:
        _log("rapport dosyası bu kez okundu")
        # Tur 3 #3: okunamazken verilen kararlar (Eray'ın son sözü) dosyadaki eski kayıtlara da uygulanır; yoksa
        # bırakılan rica dirilir, aynı davranışa zıt iki rica birlikte geçerli kalırdı. Dosyadaki her kayıt bu
        # işlemlerden eskidir (okunamazken dosyaya yazılmaz); bellekteki kayıtlar işlemleri zaten gördü.
        for op in ops:
            _apply_op(op, _S["ricalar"], _S["izlenimler"])
        ids_r, ids_i = {r.id for r in _S["ricalar"]}, {i.id for i in _S["izlenimler"]}
        new_r = [r for r in pending_r if r.id not in ids_r]
        new_i = [i for i in pending_i if i.id not in ids_i]
        if new_r or new_i or ops:
            _S["ricalar"] += new_r
            _S["izlenimler"] += new_i
            _save()


def _kapsamda(kendi: str, davranis: str | None) -> bool:
    """Is `kendi` within `davranis`? ("konusma" umbrella covers its sub-behaviours; None = all)."""
    return not davranis or kendi == davranis or (davranis == "konusma" and kendi in KONUSMA_ALTI)


def _in_scope(r: Rica, davranis: str | None) -> bool:
    """Rica bu davranışa mı ait? ("konusma" şemsiyesi alt davranışları da kapsar; None = hepsi)."""
    return _kapsamda(r.davranis, davranis)


def _apply_op(op: tuple, ricalar: list, izlenimler: list) -> int:
    """Değiştirici bir işlemi verilen kayıtlara uygular; etkilenen kayıt sayısı. Canlı işlem ve dosya okununca
    yeniden oynatma (tur 3 #3) aynı kuralı kullanır."""
    kind = op[0]
    n = 0
    if kind in ("release", "end", "reset", "supersede", "revert"):
        _k, davranis, neden = op
        for r in ricalar:
            if r.durum != "gecerli":
                continue
            if kind == "release" and not (r.yon == "azalt" and _in_scope(r, davranis)
                                          and (davranis is not None or r.davranis not in _KISMA_DISI)):
                continue
            if kind in ("end", "revert") and not _in_scope(r, davranis):
                continue
            if kind == "reset" and r.davranis in _KISMA_DISI:
                continue                 # "eskisi gibi ol" is about her character; `silme` ends only by its own revert
            if kind == "supersede" and (r.davranis != davranis or davranis in _KISMA_DISI):
                continue
            r.durum, r.bitis = "bitti", neden
            n += 1
        if kind == "reset":
            for i in izlenimler:
                if i.davranis not in _KISMA_DISI:
                    i.durum = "birakildi"
        if kind == "revert":
            for i in izlenimler:
                if i.durum == "gecerli" and i.davranis and _kapsamda(i.davranis, davranis):
                    i.durum = "birakildi"
                    n += 1
        return n
    if kind == "forget_evidence":
        for i in izlenimler:
            if i.kanit or i.karsi_kanit:
                i.kanit, i.karsi_kanit = [], []
                n += 1
        return n
    izlenim_id = op[1]
    for i in izlenimler:
        if i.id != izlenim_id:
            continue
        if kind == "drop":
            if i.durum != "gecerli":
                return 0
            i.durum = "birakildi"
            return 1
        if kind in ("reinforce", "weaken"):
            return _grade(i, op)
    return 0


def _ref(entry: str) -> str:
    """Evidence reference of a stored entry (`<eval_id>:<evidence_id>`; a legacy free-text entry is its own ref)."""
    return str(entry).split(_KANIT_AYRAC, 1)[0].strip()


def evidence(eval_id: str, evidence_id: str, ozet: str = "") -> str:
    """C6 evidence entry: `<eval_id>:<evidence_id> | <model paraphrase ≤ 120>` (PRIV: never raw Eray text)."""
    ref = f"{str(eval_id or '').strip()}:{str(evidence_id or '').strip()}"
    return _entry(ref + (_KANIT_AYRAC + str(ozet) if str(ozet or "").strip() else ""))


def _entry(kanit: object) -> str:
    """Bound one evidence entry (engineering): ref ≤ 60, paraphrase ≤ 120, whitespace folded."""
    text = " ".join(str(kanit or "").split())
    if _KANIT_AYRAC in text:
        ref, ozet = text.split(_KANIT_AYRAC, 1)
        return f"{ref.strip()[:_REF_KIRP]}{_KANIT_AYRAC}{ozet.strip()[:_OZET_KIRP]}"
    return text[:_OZET_KIRP]


def _entries(kanit) -> tuple:
    items = kanit if isinstance(kanit, (list, tuple)) else [kanit]
    return tuple(e for e in (_entry(k) for k in items) if e)


def _grade(i: Izlenim, op: tuple) -> int:
    """Reinforce / graded weaken on one impression (live and replay share it). No-op when every evidence ref is
    already recorded (a re-evaluated batch after a crash does not count twice)."""
    kind, _id, entries, target, rate = op[0], op[1], op[2], op[3], op[4]
    now = op[-1]
    if i.durum != "gecerli":
        return 0
    store = i.kanit if kind == "reinforce" else i.karsi_kanit
    known = {_ref(e) for e in store}
    fresh = [e for e in entries if _ref(e) not in known]
    if entries and not fresh:
        return 0
    store.extend(fresh)
    del store[:-_KANIT_SAKLA]
    s = float(i.siddet)
    if kind == "reinforce":
        s = max(s, target) if target is not None else s + (1.0 - s) * rate
    else:
        s = min(s, target) if target is not None else s * (1.0 - rate)
        if s < op[5]:
            i.durum = "birakildi"
    i.siddet = max(0.0, min(1.0, s))
    i.guncellendi = float(now)
    return 1


def _mutate(op: tuple) -> int:
    """Canlı işlem (`_LOCK` + `_load` sonrası): bellekteki kayıtlara uygular; dosya okunamıyorsa işlemi deftere yazar
    (okununca dosyadakilere de uygulanır)."""
    n = _apply_op(op, _S["ricalar"], _S["izlenimler"])
    if _S.get("unread"):
        _S["ops"].append(op)
    return n


def _save() -> None:
    if _S.get("readonly") or _S.get("unread"):
        return
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        keep = [r for r in _S["ricalar"] if r.durum == "gecerli"] + \
               [r for r in _S["ricalar"] if r.durum != "gecerli"][-30:]
        # engineering storage bound: every live impression + the latest released ones (oldest released go first)
        gone = {id(i) for i in [i for i in _S["izlenimler"] if i.durum != "gecerli"][-_BIRAKILDI_SAKLA:]}
        keep_i = [i for i in _S["izlenimler"] if i.durum == "gecerli" or id(i) in gone]
        tmp.write_text(json.dumps({"ricalar": [asdict(r) for r in keep],
                                   "izlenimler": [asdict(i) for i in keep_i]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError:
        _swallowed()


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "iliski", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def situation() -> dict:
    """Şu anki durum: Eray ne yapıyor, hangi içerik (rica geçerliliğinin bağlamı). Algıdan okunur."""
    tur, medya = "", ""
    try:
        from perception import screen_state

        s = screen_state.snapshot()
        # Hata avı C2: medya ancak oynuyorsa ya da penceresi görünüyorsa etkinliktir (arka planda duraklatılmış bir
        # sekme "izliyor" demek değildir; rica ona çapalanırsa hiç bitmez).
        if s.ts and (s.media_window or (s.medya.durum == "oynuyor" and s.medya.baslik)):
            medya = s.medya.baslik or s.page_title
    except ImportError:
        _swallowed()
    try:
        from core.mind import initiative

        tur = initiative.current_activity()   # describe() DEĞİL: o rica gücünü sorar → döngü
    except (ImportError, AttributeError):
        _swallowed()
    if medya:
        tur = "izliyor"
    return {"tur": tur, "medya": medya}


def _ended_reason(r: Rica, current: dict, now: float) -> str:
    """Ricanın durumu bitti mi? Neden ya da "" (bitmedi)."""
    if r.gecerlilik == "kalici":
        return ""
    if r.gecerlilik == "bugun":
        return "gün döndü" if _day(now) != r.gun else ""
    anchor = r.durum_baglami or {}
    if anchor.get("medya"):
        if current.get("medya") and current["medya"] != anchor["medya"]:
            return "başka içeriğe geçildi"
        if not current.get("medya") and current.get("tur") not in ("izliyor", *_GECIS_SAYILMAZ, ""):
            return "içerik kapandı, başka işe geçildi"
        return ""
    cur, was = current.get("tur") or "", anchor.get("tur") or ""
    if cur in _GECIS_SAYILMAZ or not cur:
        return ""
    if was in _GECIS_SAYILMAZ or not was:
        return ""   # henüz çapasız (Eray'ın işi bilinmiyordu): ilk görülen işe çapalanır (_reanchor), bitmez
    return "etkinlik değişti" if cur != was else ""


def _transparent(sit: dict) -> bool:
    """Durum bir "iş" değil mi (Lucy'yle konuşmak, boşta, bilinmiyor)?"""
    return not (sit or {}).get("medya") and ((sit or {}).get("tur") or "") in (*_GECIS_SAYILMAZ, "")


def _anchor(cur: dict) -> dict:
    """Ricanın çapası (hata avı C3). Rica çoğunlukla Lucy'yle konuşurken verilir ("kod yazarken sus"); "lucy_ile"ye
    çapalanan rica hiçbir zaman bitmiyordu. Çapa, ekrandaki gerçek iştir — sohbet sürerken de izlenir (initiative
    tutar; tur 2 N1: sohbet sırasında açılan oyun çapadır, sohbetten önceki iş değil)."""
    cur = dict(cur or {})
    if not _transparent(cur):
        return cur
    try:
        from core.mind import initiative

        work = initiative.work_activity()
    except (ImportError, AttributeError):
        work = ""
    if work:
        cur["tur"] = work
    return cur


def _reanchor(r: Rica, current: dict) -> bool:
    """Çapasız (iş bilinmeden verilmiş) durum-ricası, görülen ilk gerçek işe bağlanır; o iş değişince biter."""
    if r.gecerlilik not in ("bu_etkinlik", "belirsiz") or not _transparent(r.durum_baglami) or _transparent(current):
        return False
    r.durum_baglami = {"tur": current.get("tur") or "", "medya": current.get("medya") or ""}
    _log(f"rica şu işe bağlandı ({r.durum_baglami['medya'] or r.durum_baglami['tur']}): {r.metin}")
    return True


def _refresh(current: dict, now: float) -> None:
    changed = False
    for r in _S["ricalar"]:
        if r.durum != "gecerli":
            continue
        if _reanchor(r, current):
            changed = True
            continue
        why = _ended_reason(r, current, now)
        if why:
            r.durum, r.bitis = "bitti", why
            changed = True
            _log(f"rica bitti ({why}): {r.metin}")
    if changed:
        _save()


def _resolve(current: dict | None) -> dict:
    return current if current is not None else situation()


def accept(davranis: str, yon: str, metin: str, siddet: float = 0.8, gecerlilik: str = "belirsiz",
           ayrinti: str = "", current: dict | None = None, now: float | None = None) -> Rica:
    """Eray'ın ricasını kabul et. Aynı davranışa önceki rica yerini yeniye bırakır."""
    if davranis not in DAVRANISLAR or yon not in ("artir", "azalt"):
        raise ValueError(f"bilinmeyen rica: {davranis}/{yon}")
    now = time.time() if now is None else now
    cur = _resolve(current)
    with _LOCK:
        _load()
        _refresh(cur, now)
        _mutate(("supersede", davranis, "yeni rica geldi"))
        r = Rica(id=uuid.uuid4().hex[:10], metin=" ".join(str(metin or "").split())[:200], davranis=davranis,
                 yon=yon, siddet=max(0.0, min(1.0, float(siddet))),
                 gecerlilik=gecerlilik if gecerlilik in GECERLILIK else "belirsiz",
                 ayrinti=" ".join(str(ayrinti or "").split())[:160], at=now, durum_baglami=_anchor(cur),
                 gun=_day(now))
        _S["ricalar"].append(r)
        _save()
    _log(f"rica kabul edildi ({r.gecerlilik}): {r.metin}")
    return r


TEKLIF = "teklif"   # K2 (Adım 3, irade): Lucy'nin pazarlıkta verdiği söz — bir davranış eğimi değildir (tilt etkisiz)


def promise(metin: str, gecerlilik: str = "bugun", ayrinti: str = "", current: dict | None = None,
            now: float | None = None) -> Rica:
    """K2: Lucy pazarlıkta kendi gücündeki bir şeyi teklif etti ("karşılığında bugün sana laf atmam"). Teklif Eray'a
    verilmiş bir söz olarak tutulur ("Eray'a verdiğin sözler" satırı; bozmaz) ve geçerliliği bitince (varsayılan gün
    dönünce) biter. Davranış eğimi taşımaz; başka sözlerin yerini almaz."""
    now = time.time() if now is None else now
    cur = _resolve(current)
    with _LOCK:
        _load()
        _refresh(cur, now)
        r = Rica(id=uuid.uuid4().hex[:10], metin=" ".join(str(metin or "").split())[:200], davranis=TEKLIF,
                 yon="soz", siddet=1.0, gecerlilik=gecerlilik if gecerlilik in GECERLILIK else "bugun",
                 ayrinti=" ".join(str(ayrinti or "").split())[:160], at=now, durum_baglami=_anchor(cur), gun=_day(now))
        _S["ricalar"].append(r)
        _save()
    _log(f"Lucy söz verdi ({r.gecerlilik}): {r.metin}")
    return r


def release(davranis: str | None = None, neden: str = "", now: float | None = None) -> int:
    """Kısma ricalarını bitir ("konuşabilirsin"). `davranis` verilirse yalnız o (ve şemsiyesi)."""
    with _LOCK:
        _load()
        n = _mutate(("release", davranis, neden or "Eray vazgeçti"))
        if n:
            _save()
    return n


def end(davranis: str, neden: str = "") -> int:
    """Bir davranışla ilgili bütün ricaları bitir (yönden bağımsız; "eski haline dön" o davranış için)."""
    with _LOCK:
        _load()
        n = _mutate(("end", davranis, neden or "Eray eski haline dönmemi istedi"))
        if n:
            _save()
    return n


def revert(davranis: str, neden: str = "") -> int:
    """"Eski haline dön" for one behaviour: its requests end AND its learned impressions are dropped (`end` alone
    leaves the impression, so `tilt` would fall back to it). FENCE as in `reset`: the acquaintance book is wiped
    first, so the next boundary cannot re-learn it from old evidence. Returns the number of records changed."""
    try:
        from core.mind import acquaintance

        acquaintance.clear_all()
    except ImportError:
        _swallowed()
    with _LOCK:
        _load()
        n = _mutate(("revert", davranis, neden or "Eray eski haline dönmemi istedi"))
        if n:
            _save()
    _log(f"{davranis}: ricalar ve izlenimler bırakıldı: {neden}")
    return n


def reset(neden: str = "", now: float | None = None) -> None:
    """"Eski haline dön": bütün ricalar biter, izlenimler bırakılır.

    FENCE (C6 T3): the acquaintance book is wiped FIRST (`clear_all` bumps its generation under `_APPLY_LOCK`), so an
    in-flight evaluation applies nothing and the next boundary cannot re-learn the reverted impressions from old
    evidence. Called before this module's lock is taken (an evaluation holds `_APPLY_LOCK` while it calls in here)."""
    try:
        from core.mind import acquaintance

        acquaintance.clear_all()
    except ImportError:
        _swallowed()
    with _LOCK:
        _load()
        _mutate(("reset", None, neden or "eski haline dönüldü"))
        _save()
    _log(f"ricalar ve izlenimler bırakıldı: {neden}")


def active(current: dict | None = None, now: float | None = None, commit: bool = True) -> list[Rica]:
    """Geçerli ricalar. `commit=False`: varsayımsal bir durumla yalnız bak (biten ricayı kalıcı bitirme)."""
    now = time.time() if now is None else now
    cur = _resolve(current)
    with _LOCK:
        _load()
        if commit:
            _refresh(cur, now)
            return [r for r in _S["ricalar"] if r.durum == "gecerli"]
        return [r for r in _S["ricalar"] if r.durum == "gecerli" and not _ended_reason(r, cur, now)]


def all_requests() -> list[Rica]:
    with _LOCK:
        _load()
        return list(_S["ricalar"])


def _tanima_params() -> dict:
    """`ic_dunya.tanima` (daily drift; core/mind/urges). Fallback values if urges cannot be read."""
    try:
        from core.mind import urges

        p = urges.params()["tanima"]
        return p if isinstance(p, dict) else {}
    except (ImportError, KeyError, TypeError):
        _swallowed()
        return {}


def strength_for(guc: str) -> float:
    """Impression strength for the model's confidence word (`zayif | orta | guclu`; `ic_dunya.tanima.guc`)."""
    table = _tanima_params().get("guc") or {}
    if guc not in ("zayif", "orta", "guclu"):
        raise ValueError(f"bilinmeyen güç: {guc}")
    try:
        return max(0.0, min(1.0, float(table[guc])))
    except (KeyError, TypeError, ValueError):
        return {"zayif": 0.35, "orta": 0.55, "guclu": 0.8}[guc]


def _rate(key: str, fallback: float) -> float:
    try:
        return max(0.0, min(1.0, float(_tanima_params().get(key, fallback))))
    except (TypeError, ValueError):
        return fallback


def _target(siddet) -> float | None:
    return None if siddet is None else max(0.0, min(1.0, float(siddet)))


def _build(metin: str, davranis: str = "", yon: str = "", siddet: float = 0.5, baglam: str = "", kanit=(),
           kaynak: str = "", now: float | None = None, hedef: dict | None = None) -> Izlenim:
    """Validated new impression (no half impressions: an unknown target or a target without a direction is
    rejected, not blanked; an info impression carries neither)."""
    davranis, yon = str(davranis or ""), str(yon or "")
    if davranis and davranis not in IZLENIM_DAVRANISLAR:
        raise ValueError(f"bilinmeyen izlenim davranışı: {davranis}")
    if davranis == "silme" and not str(kaynak or "").startswith(_SILME_KAYNAK):
        raise ValueError("silme izlenimi yalnız onay cevabından (kaynak 'silme:') yazılır")
    if davranis and yon not in ("artir", "azalt"):
        raise ValueError(f"izlenimin yönü yok: {davranis}/{yon}")
    if not davranis:
        yon = ""
    text = " ".join(str(metin or "").split())[:200]
    if not text:
        raise ValueError("boş izlenim")
    now = time.time() if now is None else float(now)
    return Izlenim(id=uuid.uuid4().hex[:10], metin=text, davranis=davranis, yon=yon,
                   siddet=max(0.0, min(1.0, float(siddet))), baglam=str(baglam or "")[:40],
                   kanit=list(_entries(kanit))[-_KANIT_SAKLA:] if kanit else [], at=now, guncellendi=now,
                   kaynak=str(kaynak or "")[:60],
                   hedef={str(k)[:20]: str(v)[:300] for k, v in (hedef or {}).items()} if davranis == "silme" else {})


def _grade_op(kind: str, izlenim_id: str, kanit, siddet, now: float) -> tuple:
    if kind == "reinforce":
        return ("reinforce", str(izlenim_id), _entries(kanit), _target(siddet), _rate("pekisme", 0.3), now)
    return ("weaken", str(izlenim_id), _entries(kanit), _target(siddet), _rate("zayiflama", 0.35),
            _rate("unutma_esigi", 0.2), now)


def note_impression(metin: str, davranis: str = "", yon: str = "", siddet: float = 0.5, baglam: str = "",
                    kanit: str = "", now: float | None = None, kaynak: str = "", hedef: dict | None = None) -> Izlenim:
    """Lucy'nin Eray hakkında edindiği izlenim (kanıtıyla). Değerlendirmeyi model yapar (C6). Katalog dışı davranış ya
    da yönsüz davranış `ValueError` (yarım izlenim yazılmaz)."""
    i = _build(metin, davranis, yon, siddet, baglam, kanit, kaynak, now, hedef)
    with _LOCK:
        _load()
        _S["izlenimler"].append(i)
        _save()
    _log(f"izlenim: {i.metin}")
    return i


def reinforce(izlenim_id: str, kanit, siddet: float | None = None, now: float | None = None) -> bool:
    """Destekleyen kanıt: kanıt eklenir; şiddet `siddet` verilmezse `ic_dunya.tanima.pekisme` payıyla doygunluğa (1)
    yaklaşır, verilirse en az o değere çıkar (hiç düşmez). Kanıt kimliği zaten kayıtlıysa hiçbir şey olmaz."""
    t = time.time() if now is None else float(now)
    op = _grade_op("reinforce", izlenim_id, kanit, siddet, t)   # reads urges params: outside the rapport lock
    with _LOCK:
        _load()
        if _mutate(op):
            _save()
            return True
    return False   # yok / bırakılmış / aynı kanıt / okunamayan dosyada (defterde, okununca uygulanır)


def weaken(izlenim_id: str, kanit, siddet: float | None = None, now: float | None = None) -> bool:
    """Çelişen kanıt (sayaç değil; değerlendirme modelde): karşı kanıt eklenir; şiddet `zayiflama` payıyla (ya da
    verilen değere) düşer; `unutma_esigi` altına inen izlenim bırakılır."""
    t = time.time() if now is None else float(now)
    op = _grade_op("weaken", izlenim_id, kanit, siddet, t)   # reads urges params: outside the rapport lock
    with _LOCK:
        _load()
        if _mutate(op):
            _save()
            return True
    return False   # okunamayan dosyadaki izlenimse işlem defterde: okununca uygulanır (burada doğrulanmadı)


def drop(izlenim_id: str) -> bool:
    with _LOCK:
        _load()
        if _mutate(("drop", izlenim_id, "")):
            _save()
            return True
    return False


BATCH_ISLEMLER = ("yeni", "guclendir", "zayiflat", "birak")


def _batch_evidence(islem: str, kanit) -> None:
    """C6 batch ops carry evidence references (format check only): every entry starts with `<eval_id>:<evidence_id>`
    (no spaces), so a raw sentence cannot land in `kanit` (PRIV) and the crash-replay dedupe always has a key."""
    entries = _entries(kanit or ())
    if not entries:
        raise ValueError(f"kanıtsız izlenim işlemi: {islem}")
    for e in entries:
        ref = _ref(e)
        a, sep, b = ref.partition(":")
        if not (sep and a and b) or any(c.isspace() for c in ref):
            raise ValueError(f"kanıt kimliği biçimi yanlış: {islem}")


def apply_batch(ops, now: float | None = None) -> bool:
    """C6 boundary evaluation result in one go: every op is validated first (an invalid op raises `ValueError` and
    nothing is applied), then all are applied under one lock with a single save and a single log line.

    Op shapes (dicts): `{"islem": "yeni", "metin", "davranis"?, "yon"?, "siddet", "baglam"?, "kanit": [..],
    "kaynak"?}`; `{"islem": "guclendir" | "zayiflat", "izlenim_id", "kanit": [..], "siddet"?}`;
    `{"islem": "birak", "izlenim_id"}`. Returns whether anything changed."""
    t = time.time() if now is None else float(now)
    plan: list = []
    for op in ops or ():
        if not isinstance(op, dict) or op.get("islem") not in BATCH_ISLEMLER:
            raise ValueError(f"bilinmeyen izlenim işlemi: {op!r}"[:200])
        islem = op["islem"]
        if islem != "birak":
            _batch_evidence(islem, op.get("kanit"))
        if islem == "yeni":
            plan.append(("yeni", _build(op.get("metin", ""), op.get("davranis", ""), op.get("yon", ""),
                                        op.get("siddet", 0.5), op.get("baglam", ""), op.get("kanit") or (),
                                        op.get("kaynak", ""), t)))
            continue
        iid = str(op.get("izlenim_id") or "")
        if not iid:
            raise ValueError(f"izlenim kimliği yok: {islem}")
        if islem == "birak":
            plan.append(("op", ("drop", iid, "")))
        else:
            kind = "reinforce" if islem == "guclendir" else "weaken"
            plan.append(("op", _grade_op(kind, iid, op.get("kanit") or (), op.get("siddet"), t)))
    if not plan:
        return False
    changed = 0
    with _LOCK:
        _load()
        for kind, item in plan:
            if kind == "yeni":
                _S["izlenimler"].append(item)
                changed += 1
            else:
                changed += 1 if _mutate(item) else 0
        if changed:
            _save()
    _log(f"izlenimler güncellendi: {changed}/{len(plan)} işlem")
    return bool(changed)


def forget_evidence() -> int:
    """"Her şeyi unut" (PRIV): izlenimler kalır, kanıt / karşı kanıt metinleri silinir. Etkilenen izlenim sayısı."""
    with _LOCK:
        _load()
        n = _mutate(("forget_evidence",))
        _save()
    _log("izlenimlerin kanıtları silindi")
    return n


def impressions() -> list[Izlenim]:
    with _LOCK:
        _load()
        return [i for i in _S["izlenimler"] if i.durum == "gecerli"]


def _applies(davranis: str, target: str) -> bool:
    if davranis in _SADECE_KENDISI:
        return target == davranis
    return target == davranis or target == "genel" or (target == "konusma" and davranis in KONUSMA_ALTI)


def tilt(davranis: str, current: dict | None = None, now: float | None = None, commit: bool = True) -> float:
    """Bu davranışa ilişkinin yönü: + daha çok, − daha az, 0 etkisiz (istek motoru kullanır; kullanıcıya gösterilmez).

    En özel ve en yeni geçerli rica belirler; rica yoksa o bağlamdaki izlenim."""
    now = time.time() if now is None else now
    cur = _resolve(current)
    reqs = [r for r in active(cur, now, commit=commit) if _applies(davranis, r.davranis)]
    if reqs:
        best = max(reqs, key=lambda r: (r.davranis == davranis, r.at))
        return best.siddet if best.yon == "artir" else -best.siddet
    imps = [i for i in impressions() if i.davranis and i.yon and _applies(davranis, i.davranis)
            and (not i.baglam or i.baglam == cur.get("tur"))]
    if imps:
        best_i = max(imps, key=lambda i: (bool(i.baglam), i.at))
        return best_i.siddet if best_i.yon == "artir" else -best_i.siddet
    return 0.0


def _scope_tr(r: Rica) -> str:
    if r.gecerlilik in ("bu_etkinlik", "belirsiz") and (r.durum_baglami or {}).get("medya"):
        return "bu içerik sürdükçe" if r.gecerlilik == "bu_etkinlik" else "şimdilik"
    return _GECERLILIK_TR.get(r.gecerlilik, "şimdilik")


def prompt_line(current: dict | None = None, now: float | None = None) -> str:
    """Bilinç satırı: düz cümleler, sayı/yüzde yok."""
    parts = []
    reqs = active(current, now)
    if reqs:
        parts.append("- Eray'a verdiğin sözler: " + "; ".join(f"«{r.metin}» ({_scope_tr(r)})" for r in reqs)
                     + ". Bu sözleri tut; takılabilirsin ama bozma.")
    imps = [i for i in impressions() if i.davranis not in _KISMA_DISI]
    if imps:
        zayif = strength_for("orta")   # below "orta" = not yet sure (C6; no numbers in the line)
        parts.append("- Eray hakkında izlenimlerin: " + "; ".join(
            f"«{i.metin}»" + (" (henüz emin değilsin)" if i.siddet < zayif else "")
            + (" (ama çelişen bir şey de gördün)" if i.karsi_kanit else "") for i in imps[-6:])
            + ". Davranışına yansıt; sorulursa nedenini anlat.")
    return "\n".join(parts)


def describe() -> dict:
    """debugPanel / durum özeti."""
    return {"ricalar": [asdict(r) for r in active()], "izlenimler": [asdict(i) for i in impressions()]}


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
        _S.update(ricalar=[], izlenimler=[], loaded=False, readonly=False, unread=False, ops=[])
