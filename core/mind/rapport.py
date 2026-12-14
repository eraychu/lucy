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
import re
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
# Independent requests (`silme`, and `uslup` = how she answers, 2026-12-08): a speech release ("konuşabilirsin") does not
# end them and a request of the same behaviour does not replace them by name alone — only the understanding layer's own
# judgement (`yerine`: which standing request this one replaces / lifts) or an explicit lift ends them.
_BAGIMSIZ = (*_KISMA_DISI, "uslup")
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
    bitis_at: float = 0.0    # when it ended (epoch); with `bitis` (the reason) the trace of a lifted request, her memory only
    soz: str = ""            # Eray's own words of the request (verbatim quote); she keeps them as he said them
    kanal: str = ""          # ses | qt | http ("" = unknown / older record): the door the words came in by (review W1 S1)
    kodla: bool = False      # the CODE ended it on a sensed fact he had named (`_refresh`: the day turned / the content changed)
    gorulen: dict = field(default_factory=dict)  # one-shot "it ended" fact: {consumer: key of the turn / look that was shown it}


@dataclass
class Tutma:
    """A hold: something Lucy keeps because Eray said it (`yazan` eray_sozu, built only from an understood request
    addressed to her) or because she chose it herself (`yazan` kendi). It is a FACT for her, not a switch: nothing
    here blocks a move or a pose. Whether it still stands is her judgement; she drops it with her reason."""
    id: str
    soz: str                 # his words verbatim (eray_sozu) / her own sentence (kendi)
    at: float
    yazan: str = "eray_sozu"  # eray_sozu | kendi
    kanal: str = ""          # ses | qt | http ("" = unknown); for ses the speaker is not verified
    baglam: str = ""         # what was going on when it was written (short)
    yaptigin: str = ""       # what she did right then ("yere oturdun")
    durum: str = "acik"      # acik | birakildi | karantina (quarantined: written in a turn outside content touched; not shown)
    bitis: str = ""          # her reason for dropping it
    bitis_at: float = 0.0
    eylem: dict = field(default_factory=dict)   # the act she did for it, structured: {"pose": "sitting", "at": epoch}; {} = none / older record
    gorulen: dict = field(default_factory=dict)  # one-shot facts (his withdrawal from the page): {consumer: key of the turn / look that was shown it}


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
_SOZ_KIRP = 200   # engineering: stored length of his quoted words
_STANDING_MAX = 6   # engineering: prompt size (holds shown to her)
_SHORT_MAX = 5      # engineering: holds shown in the lean turn block (the rest is one count line)
_HOLD_KEEP = 30     # engineering: dropped / quarantined holds kept on disk (open ones are all kept)
_HOLD_WORDS = 140   # engineering: shown length of one hold's words in her context
_HOLDS_CHARS = 2400  # engineering: size of the holds block in her turn (newest lines in full while they fit; the rest is one count line)
NOT_YET = "o anda henüz bir şey yapmadın"   # a body request written before she acted: true at that moment, whatever she does later

# `ops`: dosya okunamazken (unread) yapılan değiştirici işlemler (bırak, bitir, sıfırla, yeni ricanın eskiyi bitirmesi,
# izlenim güçlendirme/zayıflatma/bırakma, kanıt silme). Dosya okununca dosyadaki kayıtlara da uygulanır (tur 3 #3).
_S: dict = {"ricalar": [], "izlenimler": [], "tutmalar": [], "loaded": False, "readonly": False, "unread": False,
            "ops": []}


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
    pending_r, pending_i, pending_t = list(_S["ricalar"]), list(_S["izlenimler"]), list(_S["tutmalar"])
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
    _S["tutmalar"] = _records(Tutma, data.get("tutmalar"), lossy)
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
        ids_t = {t.id for t in _S["tutmalar"]}
        new_t = [t for t in pending_t if t.id not in ids_t]
        if new_r or new_i or new_t or ops:
            _S["ricalar"] += new_r
            _S["izlenimler"] += new_i
            _S["tutmalar"] += new_t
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
    if kind == "end_ids":   # the understanding layer named exactly which standing requests a new one replaces / lifts
        _k, ids, neden = op
        for r in ricalar:
            if r.durum == "gecerli" and r.id in ids:
                r.durum, r.bitis, r.bitis_at = "bitti", neden, time.time()
                n += 1
        return n
    if kind in ("release", "end", "reset", "supersede", "revert"):
        _k, davranis, neden = op
        for r in ricalar:
            if r.durum != "gecerli":
                continue
            if kind == "release" and not (r.yon == "azalt" and _in_scope(r, davranis)
                                          and (davranis is not None or r.davranis not in _BAGIMSIZ)):
                continue
            if kind in ("end", "revert") and not _in_scope(r, davranis):
                continue
            if kind == "reset" and r.davranis in _KISMA_DISI:
                continue                 # "eskisi gibi ol" is about her character; `silme` ends only by its own revert
            if kind == "supersede" and (r.davranis != davranis or davranis in _BAGIMSIZ):
                continue
            r.durum, r.bitis, r.bitis_at = "bitti", neden, time.time()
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


def _save() -> bool:
    """Write the store. True = the file was written (a caller that must be sure — the legacy-rule conversion — checks it)."""
    if _S.get("readonly") or _S.get("unread"):
        return False
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        keep = [r for r in _S["ricalar"] if r.durum == "gecerli"] + \
               [r for r in _S["ricalar"] if r.durum != "gecerli"][-30:]
        # engineering storage bound: every live impression + the latest released ones (oldest released go first)
        gone = {id(i) for i in [i for i in _S["izlenimler"] if i.durum != "gecerli"][-_BIRAKILDI_SAKLA:]}
        keep_i = [i for i in _S["izlenimler"] if i.durum == "gecerli" or id(i) in gone]
        keep_t = [t for t in _S["tutmalar"] if t.durum == "acik"] + \
                 [t for t in _S["tutmalar"] if t.durum != "acik"][-_HOLD_KEEP:]
        tmp.write_text(json.dumps({"ricalar": [asdict(r) for r in keep],
                                   "izlenimler": [asdict(i) for i in keep_i],
                                   "tutmalar": [asdict(t) for t in keep_t]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STORE)
        return True
    except OSError:
        _swallowed()
        return False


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
    """Ricanın durumu bitti mi? Neden ya da "" (bitmedi). Yalnız Eray'ın açık söylediği süre kodla biter ("bu video
    boyunca" = bu_etkinlik, "bugün"); süre söylenmediyse (belirsiz) ve kalıcıysa kod bitirmez: Lucy bırakır (tutma)."""
    if r.gecerlilik in ("kalici", "belirsiz"):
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
    if r.gecerlilik != "bu_etkinlik" or not _transparent(r.durum_baglami) or _transparent(current):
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
            r.durum, r.bitis, r.bitis_at, r.kodla = "bitti", why, time.time(), True
            changed = True
            _log(f"rica bitti ({why}): {r.metin}")
    if changed:
        _save()


def _resolve(current: dict | None) -> dict:
    return current if current is not None else situation()


def accept(davranis: str, yon: str, metin: str, siddet: float = 0.8, gecerlilik: str = "belirsiz",
           ayrinti: str = "", current: dict | None = None, now: float | None = None, soz: str = "",
           yerine: tuple | None = None, kanal: str = "") -> Rica:
    """Eray'ın ricasını kabul et. `kanal`: sözün geldiği kapı (ses | qt | http); sesli ricada konuşan doğrulanmadığı bağlamda yazar. `soz`: ricanın Eray'ın kendi sözleriyle alıntısı. `yerine`: anlama katmanının
    yerine geçtiğini söylediği ricaların kimlikleri (boş = hiçbirini bitirme); None = söylenmedi: aynı davranışa önceki
    rica yerini yeniye bırakır (eski yol: narration / initiative)."""
    if davranis not in DAVRANISLAR or yon not in ("artir", "azalt"):
        raise ValueError(f"bilinmeyen rica: {davranis}/{yon}")
    now = time.time() if now is None else now
    cur = _resolve(current)
    with _LOCK:
        _load()
        _refresh(cur, now)
        if yerine is None:
            _mutate(("supersede", davranis, "yeni rica geldi"))
        elif yerine:
            _mutate(("end_ids", tuple(str(i) for i in yerine), "yeni rica geldi"))
        r = Rica(id=uuid.uuid4().hex[:10], metin=" ".join(str(metin or "").split())[:200], davranis=davranis,
                 yon=yon, siddet=max(0.0, min(1.0, float(siddet))),
                 gecerlilik=gecerlilik if gecerlilik in GECERLILIK else "belirsiz",
                 ayrinti=" ".join(str(ayrinti or "").split())[:160], at=now, durum_baglami=_anchor(cur),
                 gun=_day(now), soz=" ".join(str(soz or "").split())[:_SOZ_KIRP],
                 kanal=kanal if kanal in _KANAL_TR else "")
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


def end_ids(ids, neden: str = "") -> int:
    """Eray lifts exactly these standing requests (the understanding layer named them by id). Returns how many ended."""
    ids = tuple(str(i) for i in (ids or ()))
    if not ids:
        return 0
    with _LOCK:
        _load()
        n = _mutate(("end_ids", ids, neden or "Eray kaldırdı"))
        if n:
            _save()
    return n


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


def when_tr(at: float, now: float | None = None) -> str:
    """When he said it, as a plain phrase: "bugün 11:40" or "2026-12-07 22:15" (format work)."""
    now = time.time() if now is None else now
    try:
        stamp = time.strftime("%H:%M", time.localtime(float(at)))
        return f"bugün {stamp}" if _day(float(at)) == _day(now) else f"{_day(float(at))} {stamp}"
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


# ---------------------------------------------------------------- holds (tutmalar)
# One store, two writers: what Eray asked of her that stays true until it stops being true. The body requests ("yere otur,
# biraz öyle kal") and her own standing choices are `Tutma` records; his speech requests ("sus", "bu video boyunca …")
# are `Rica` records (they also tilt her urges). She sees both as one list of facts and drops either herself.
_KANAL_TR = {"ses": "sesle (konuşan doğrulanmadı)", "qt": "yazıyla", "http": "telefon/ağdan yazıyla"}
_HOLD_HEAD = ("Tuttukların: Eray'dan hatırladığın istekler ve kendi kararların (sözleri aynen; ne zaman söylendiği ve o günden beri olanlar "
              "kayıtlardan; hâlâ geçerli olup olmadığına sen karar verirsin):")
_HOLD_HANDS = ("Bırakmak senin elinde: cevabının sonuna [birak: kimlik — neden] (sesli okunmaz), `kendim` aracının birak eylemi ya da "
               "kendi başına bakarken \"tutma\" kararı; kendi kararını [tut: söz] ile yazarsın.")
HOLD_HANDS = _HOLD_HANDS   # the lean prompt says it once in its static part (`core/turn/lean_context`)
# The life loop answers in JSON (no reply text to tag): her hands there are the decision kind `tutma` (`core/mind/self_loop`).
_HOLD_HANDS_LIFE = ('Bırakmak senin elinde: "tutma" kararı {"eylem": "birak", "id": kimliği, "neden": kendi sözünle} (sohbette cevabının '
                    'sonundaki [birak: kimlik — neden] de aynı işi görür); kendi kararını {"eylem": "yaz", "soz": kendi kararın} ile yazarsın.')
_HOLD_FULL = 3      # engineering: the newest holds carry all their facts; older open ones are one compact line each (prompt size)
_HOLD_OLD_WORDS = 70  # engineering: shown length of an older hold's words (compact line)
_TAG_MAX = 3   # engineering: tags of one kind applied per reply
# Her own reply tags (format work, `core/mind/will.IRADE_ETIKETLERI` lists the names: they are never spoken or shown).
_BIRAK_RE = re.compile(r"\[\s*b[iıIİ]rak\s*:\s*([A-Za-z0-9]{3,12})(?:\s*[—–:|,-]+\s*|\s+)?([^\[\]\n]{0,160})\]", re.IGNORECASE)
_TUT_RE = re.compile(r"\[\s*t[uüUÜ]t\s*:\s*([^\[\]\n]{3,200})\]", re.IGNORECASE)


def _clean(text, n: int) -> str:
    return " ".join(str(text or "").split())[:n]


def _safe(text, n: int) -> str:
    """Text that is shown inside her trusted holds block: one line, no `«»` (they close the quote the line puts it in) and no
    `[` `]` (a tag or a bracketed fact), bounded. A hold's words can come from his speech, her own tag or an old record, so
    none of them can fake another line or a control tag there (review W1 S2). Format work only."""
    t = str(text or "").replace("«", '"').replace("»", '"').replace("[", "(").replace("]", ")")
    return " ".join(t.split())[:n]


def _hold_id() -> str:
    return "h" + uuid.uuid4().hex[:5]


def _run_starts() -> list[float]:
    try:
        from core import self_knowledge

        return list(self_knowledge.run_starts())
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        _swallowed()
        return []


def _age_tr(sec: float) -> str:
    sec = max(0.0, float(sec))
    if sec < 120:
        return "az önce"
    if sec < 7200:
        return f"{int(sec // 60)} dk önce"
    if sec < 172800:
        return f"{int(sec // 3600)} saat önce"
    return f"{int(sec // 86400)} gün önce"


def _context_words(cur: dict) -> str:
    """What was going on, in a few words: the activity KIND only. A media / page title is outside content (anybody can name a
    video): it is never stored in a hold and re-read every turn (review W1 S2)."""
    return _safe(cur.get("tur"), 30)


def _add_hold(h: Tutma) -> bool:
    """Append and write. Caller holds `_LOCK`, store loaded. False = the file could not be written (kept in memory)."""
    _S["tutmalar"].append(h)
    return _save()


def note_body_request(soz: str, kanal: str = "", yaptigin: str = "", now: float | None = None,
                      pose: str = "") -> Tutma:
    """Eray's understood request about her body ("yere otur", "yerinde dur"): his words as a hold. The caller built it only
    from an understood request addressed to her (`Anlam.changes()`); no flag, lock or rule is written anywhere. `pose`: the
    posture she really entered for it (structured twin of `yaptigin`; "" = no posture act): the hold line later states, from
    the posture authority's own record, whether she is still in it."""
    t = time.time() if now is None else float(now)
    cur = _resolve(None)   # outside the lock: it reads perception / initiative
    pose = _clean(pose, 24).lower()
    with _LOCK:
        _load()
        h = Tutma(id=_hold_id(), soz=_clean(soz, _SOZ_KIRP), at=t, yazan="eray_sozu",
                  kanal=kanal if kanal in _KANAL_TR else "", baglam=_context_words(cur), yaptigin=_clean(yaptigin, 100),
                  eylem={"pose": pose, "at": t} if pose else {})
        _add_hold(h)
    _log(f"tutma yazıldı ({h.id}): {h.soz}")
    return h


def note_hold_act(hold_id: str, pose: str, did: str, at: float | None = None) -> bool:
    """What she really did for a body request already written (`note_body_request`): her own posture act of the same exchange
    landed after the hold (the reply streams in parallel with the understanding). Fills `eylem` (the posture she entered) and
    `yaptigin` (in her words) of an open hold that has no act yet; a refusal arrives with an empty `pose` (words only)."""
    pose = _clean(pose, 24).lower()
    with _LOCK:
        _load()
        for h in _S["tutmalar"]:
            if h.id == str(hold_id) and h.durum == "acik" and not h.eylem:
                h.yaptigin = _clean(did, 100) or h.yaptigin
                if pose:
                    h.eylem = {"pose": pose, "at": float(at) if at else time.time()}
                _save()
                return True
    return False


def note_legacy_rule(soz: str, at: float, baglam: str = "") -> Tutma | None:
    """A rule stored before holds existed becomes a hold with its original date (`core/state_manager._convert_legacy`).
    None = it could not be written and verified (the caller then changes nothing). The same words and date are one hold."""
    soz = _clean(soz, _SOZ_KIRP)
    with _LOCK:
        _load()
        if _S.get("unread") or _S.get("readonly"):
            return None
        for h in _S["tutmalar"]:
            if h.soz == soz and abs(h.at - float(at)) < 1.0:
                return h
        h = Tutma(id=_hold_id(), soz=soz, at=float(at), yazan="eray_sozu", baglam=_clean(baglam, 200))
        if not _add_hold(h):
            _S["tutmalar"].remove(h)
            return None
    _log(f"eski kural tutmaya çevrildi ({h.id}): {h.soz}")
    return h


def _tainted() -> bool:
    """Did anything from outside (a page, a file, a tool result, words not said to her) enter this turn? The red-line code's
    own signal (`core/turn/provenance.seen`). Unreadable = tainted (fail closed); so is a thread with NO provenance tracking
    (no turn / task box: a live interjection line made on the loop thread, any background writer): nothing is known about
    what entered it (review W1 MF2)."""
    try:
        from core.turn import provenance

        return provenance.box() is None or bool(provenance.seen())
    except (ImportError, AttributeError, TypeError, RuntimeError):
        _swallowed()
        return True


def _quarantine(op: str, content: str, why: str, now: float) -> None:
    """A hold tag that is not applied is kept, not shown, with a log line (a note for Eray, never a hold for her)."""
    with _LOCK:
        _load()
        _S["tutmalar"].append(Tutma(id=_hold_id(), soz=_clean(f"[{op}: {content}]", _SOZ_KIRP), at=now, yazan="kendi",
                                    baglam=why, durum="karantina"))
        held = [t for t in _S["tutmalar"] if t.durum == "karantina"]
        gone = {id(t) for t in held[:-_HOLD_KEEP]}   # engineering bound in memory too (every tagged event reaction may write one)
        if gone:
            _S["tutmalar"][:] = [t for t in _S["tutmalar"] if id(t) not in gone]
        _save()
    _log(f"tutma etiketi uygulanmadı, karantinada ({why}): [{op}: {_clean(content, 80)}]")


def write_own(soz: str, now: float | None = None, answers_him: bool = True, tainted: bool | None = None) -> tuple[bool, str]:
    """Her own standing choice. Applied only when the turn answers Eray and nothing from outside entered it; otherwise
    quarantined (stored, not shown). `tainted`: the caller's own verdict on what entered the decision (the life loop knows its
    snapshot, `core/mind/self_loop`; its decision is her own goal, not an answer to him); None = the turn's provenance box.
    -> (applied, text for her)."""
    t = time.time() if now is None else float(now)
    soz = _clean(soz, _SOZ_KIRP)
    if len(soz) < 3:
        return False, "boş bir söz tutulmaz"
    if not answers_him or (_tainted() if tainted is None else tainted):
        _quarantine("tut", soz, "cevap Eray'a değildi" if not answers_him else "turda dışarıdan içerik vardı", t)
        return False, "yazılmadı: bu turda dışarıdan gelen içerik var (karantinaya alındı)"
    cur = _resolve(None)
    with _LOCK:
        _load()
        h = Tutma(id=_hold_id(), soz=soz, at=t, yazan="kendi", baglam=_context_words(cur))
        _add_hold(h)
    _log(f"kendi tutması yazıldı ({h.id}): {h.soz}")
    return True, h.id


def drop_hold(hold_id: str, neden: str = "", now: float | None = None, answers_him: bool = True,
              tainted: bool | None = None, kendi_karari: bool = False) -> tuple[bool, str]:
    """She drops a hold (his request or her own) with her reason. Same safety as `write_own` (`tainted`: the caller's own
    verdict, None = the turn's provenance box). `kendi_karari`: her own life-loop decision, not an answer to him: the record
    says so ("kendi kararı: <reason>"). -> (dropped, text)."""
    t = time.time() if now is None else float(now)
    hid = str(hold_id or "").strip()
    why = _clean(neden, 160) or "bıraktım"
    if kendi_karari:
        why = _clean(f"kendi kararı: {why}", 160)
    if not hid:
        return False, "hangi tutma? kimliği yaz"
    if not answers_him or (_tainted() if tainted is None else tainted):
        _quarantine("birak", f"{hid} — {why}", "cevap Eray'a değildi" if not answers_him
                    else "turda dışarıdan içerik vardı", t)
        return False, "bırakılmadı: bu turda dışarıdan gelen içerik var (karantinaya alındı)"
    with _LOCK:
        _load()
        for h in _S["tutmalar"]:
            if h.id == hid and h.durum == "acik":
                h.durum, h.bitis, h.bitis_at = "birakildi", why, t
                _save()
                _log(f"tutma bırakıldı ({hid}): {h.soz} — {why}")
                return True, hid
        if hid in {r.id for r in _S["ricalar"] if r.durum == "gecerli" and r.davranis != "silme"}:
            n = _mutate(("end_ids", (hid,), why))
            if n:
                _save()
                _log(f"rica bırakıldı ({hid}): {why}")
                return True, hid
    return False, f"{hid} açık bir tutma değil"


HOLD_WITHDRAWN = "Eray geri aldı (panelden)"   # the stored reason of a hold he took back on his control page
_WITHDRAWN_FACT_MAX = 3   # engineering: size of the "he withdrew" fact lines in her block


def withdraw_hold(hold_id: str, now: float | None = None) -> tuple[bool, str]:
    """Eray takes one of HIS open holds back on his control page. The hold ends (`birakildi`, reason `HOLD_WITHDRAWN`) and
    `holds_lines` tells her next turn that he withdrew it; she is not asked. Her own holds (`kendi`) are hers: refused here.
    -> (done, reason when not)."""
    t = time.time() if now is None else float(now)
    hid = str(hold_id or "").strip()
    with _LOCK:
        _load()
        if _S.get("unread") or _S.get("readonly"):
            return False, "kayıt şu an yazılamıyor"
        for h in _S["tutmalar"]:
            if h.id != hid:
                continue
            if h.yazan != "eray_sozu":
                return False, "bu tutma Lucy'nin kendi kararı"
            if h.durum != "acik":
                return False, "tutma zaten açık değil"
            h.durum, h.bitis, h.bitis_at = "birakildi", HOLD_WITHDRAWN, t
            _save()
            _log(f"tutma Eray tarafından geri alındı ({hid}): {h.soz}")
            return True, ""
    return False, "böyle bir tutma yok"


def all_holds(closed_max: int = 20, now: float | None = None) -> list[dict]:
    """Read-only list for his control page: the open holds (newest first), then the newest `closed_max` dropped / quarantined
    ones. Each: id, soz, yazan, at, kanal, baglam, yaptigin, since (the posture note of the hold line), durum, bitis, bitis_at.
    Facts as stored; the page escapes them."""
    now = time.time() if now is None else now
    with _LOCK:
        _load()
        rows = [asdict(h) for h in _S["tutmalar"]]
    out = []
    for h in rows:
        d = {k: h.get(k) for k in ("id", "soz", "yazan", "at", "kanal", "baglam", "yaptigin", "durum", "bitis", "bitis_at")}
        d["since"] = _since_note(h, now) if h["durum"] == "acik" else ""
        out.append(d)
    opened = sorted((d for d in out if d["durum"] == "acik"), key=lambda d: -float(d["at"] or 0))
    closed = sorted((d for d in out if d["durum"] != "acik"), key=lambda d: -float(d["bitis_at"] or d["at"] or 0))
    return opened + closed[:max(0, int(closed_max))]


def _once_key(shown_to: str, now: float) -> str:
    """Identity of the turn / look a one-shot fact is shown to: the turn's provenance box (every build of ONE turn shares it, so
    a speculative or repeated build of the same turn does not spend the fact), the look's own moment for the life loop."""
    if shown_to == "dongu":
        return f"d{now:.3f}"
    try:
        from core.turn import provenance

        box = provenance.box()
    except (ImportError, AttributeError, TypeError, RuntimeError):
        _swallowed()
        box = None
    return f"b{id(box)}" if box is not None else f"t{int(now)}"


def _withdrawn_lines(now: float, shown_to: str = "") -> list[str]:
    """One-shot fact: the holds he took back on his page. Shown to the NEXT turn (`shown_to` "tur" / "canli") and to the NEXT
    life-loop look ("dongu"), once each, then gone; no consumer named (the tool's list, the page) = nothing."""
    if not shown_to:
        return []
    key = _once_key(shown_to, now)
    with _LOCK:
        _load()
        gone = [h for h in _S["tutmalar"] if h.durum == "birakildi" and h.bitis == HOLD_WITHDRAWN
                and h.gorulen.get(shown_to, key) == key]
        gone.sort(key=lambda h: h.bitis_at)
        gone = gone[-_WITHDRAWN_FACT_MAX:]
        fresh = [h for h in gone if shown_to not in h.gorulen]
        for h in fresh:
            h.gorulen[shown_to] = key
        if fresh:
            _save()
    return [f"- {_safe(h.id, 12)} «{_safe(h.soz, _HOLD_WORDS)}» — Eray bunu panelden geri aldı, {_age_tr(now - h.bitis_at)}; artık açık değil"
            for h in gone]


_ENDED_FACT_MAX = 3   # engineering: size of the "it ended by itself" fact lines in her block


def _ended_lines(now: float, shown_to: str = "") -> list[str]:
    """One-shot fact: the requests the code ended on a sensed fact he had named ("bugün": the day turned; "bu video boyunca":
    the content changed; `_refresh`). The code keeps ending them (his stated scope, executed exactly as he said it); she is
    told once that it ended and why, in the next turn (`shown_to` "tur" / "canli") and the next life-loop look ("dongu"), each
    once. No consumer named (the tool's list, the page) = nothing. Ended by his own words / a new request / her drop: not here."""
    if not shown_to:
        return []
    key = _once_key(shown_to, now)
    with _LOCK:
        _load()
        gone = [r for r in _S["ricalar"] if r.durum == "bitti" and r.kodla and r.davranis != "silme"
                and r.gorulen.get(shown_to, key) == key]
        gone.sort(key=lambda r: r.bitis_at)
        gone = gone[-_ENDED_FACT_MAX:]
        fresh = [r for r in gone if shown_to not in r.gorulen]
        for r in fresh:
            r.gorulen[shown_to] = key
        if fresh:
            _save()
    out = []
    for r in gone:
        who = "senin sözün" if r.davranis == TEKLIF else "Eray"
        sure = _GECERLILIK_TR.get(r.gecerlilik, "")
        stamp = time.strftime("%H:%M", time.localtime(r.bitis_at)) if r.bitis_at else ""
        out.append(f"- {_safe(r.id, 12)} «{_safe(r.soz or r.metin, _HOLD_WORDS)}» — {who}" + (f", «{sure}» diye" if sure else "")
                   + f"; bitti: {_safe(r.bitis, 60)}" + (f" ({stamp})" if stamp else "") + "; artık açık değil")
    return out


def end_holds(neden: str, yazan: str = "eray_sozu") -> int:
    """His explicit lift ("kuralları kaldır"): the open holds he wrote end. Her own (`kendi`) stay."""
    t = time.time()
    n = 0
    with _LOCK:
        _load()
        for h in _S["tutmalar"]:
            if h.durum == "acik" and h.yazan == yazan:
                h.durum, h.bitis, h.bitis_at = "birakildi", _clean(neden, 160), t
                n += 1
        if n:
            _save()
    return n


def note_reply(text: str, answers_him=True, now: float | None = None) -> list[str]:
    """Her reply's `[birak: kimlik — neden]` / `[tut: söz]` tags (format work: her own tags only). `answers_him`: the line is
    her answer to HIS words (said to her: `chat_escape.said_to_her`; a bool or a zero-argument callable, called only when a
    tag exists); a line that is not (an event reaction, a spontaneous remark, a guest's or the TV's words) or a turn that
    read outside content only gets its tags quarantined. Returns what happened, one text per tag (empty = no tag)."""
    s = str(text or "")
    drops, writes = _BIRAK_RE.findall(s)[:_TAG_MAX], _TUT_RE.findall(s)[:_TAG_MAX]
    if not drops and not writes:
        return []
    if callable(answers_him):   # decided only now that a tag exists (it may wait for the understanding: `chat_escape.said_to_her`)
        try:
            answers_him = bool(answers_him())
        except Exception:   # noqa: BLE001 — an addressee check that fails is "not him"
            _swallowed()
            answers_him = False
    out: list[str] = []
    for hid, why in drops:
        out.append(drop_hold(hid, why, now=now, answers_him=answers_him)[1])
    for soz in writes:
        out.append(write_own(soz, now=now, answers_him=answers_him)[1])
    return out


# What a request's behaviour class is about, as a plain fact for its hold line (the class names' own meaning; "genel", "kuslik",
# "saka" and her own offers name no scope word: nothing is guessed). A speech request is about her words and voice, not "stay still".
_KAPSAM_TR = {**{c: "sözünle ve sesinle ilgili" for c in ("konusma", *KONUSMA_ALTI)},
              "uslup": "cevap verme biçimiyle ilgili", "hareket": "hareketinle ilgili", "jest": "jestlerinle ilgili"}


def open_holds(current: dict | None = None, now: float | None = None) -> list[dict]:
    """Every open hold as one list (oldest first): his body requests and her own choices (`tutma`) and his speech requests
    (`rica`). Facts only. `silme` requests are the deletion judge's, not hers."""
    now = time.time() if now is None else now
    cur = _resolve(current)
    reqs = active(cur, now)
    out: list[dict] = []
    with _LOCK:
        _load()
        for h in _S["tutmalar"]:
            if h.durum == "acik":
                out.append({"id": h.id, "tur": "tutma", "soz": h.soz, "at": h.at, "yazan": h.yazan, "kanal": h.kanal,
                            "baglam": h.baglam, "yaptigin": h.yaptigin, "sure": "", "eylem": dict(h.eylem or {}),
                            "simdi": "", "kapsam": ""})
    for r in reqs:
        if r.davranis != "silme":
            out.append({"id": r.id, "tur": "rica", "soz": r.soz or r.metin, "at": r.at,
                        "yazan": "kendi" if r.davranis == TEKLIF else "eray_sozu", "kanal": r.kanal, "baglam": "",
                        "yaptigin": "", "sure": _scope_tr(r), "simdi": _then_now(r.durum_baglami or {}, cur),
                        "kapsam": _KAPSAM_TR.get(r.davranis, "")})
    return sorted(out, key=lambda d: d["at"])


def _then_now(then: dict, cur: dict) -> str:
    """What Eray was doing when he said it vs what the senses say now: the activity KIND and whether the same content is still
    on (compared, never named: a media title is outside content). "" = nothing known to compare."""
    was, now_ = _safe((then or {}).get("tur"), 30), _safe((cur or {}).get("tur"), 30)
    parts = []
    if was:
        parts.append(f"o sırada Eray'ın durumu: {was}" + (f"; şimdi: {now_}" if now_ else ""))
    if (then or {}).get("medya"):
        if (cur or {}).get("medya"):
            parts.append("o sırada açık olan içerik hâlâ açık" if cur["medya"] == then["medya"] else "şu an başka bir içerik açık")
        else:
            parts.append("o sırada açık olan içerik şu an açık değil")
    return "; ".join(parts)


# Posture words for the "since then" note (format work: labels of the posture authority's own names).
_POSE_NOW_TR = {"standing": "ayaktasın", "sitting": "oturuyorsun", "lying_side": "yan yatıyorsun",
                "ledge_sitting": "kenarda oturuyorsun", "walking": "yürüyorsun"}
_POSE_MOVED_TR = {"standing": "ayağa kalktın", "sitting": "oturdun", "lying_side": "yan yattın",
                  "ledge_sitting": "kenara oturdun", "walking": "yürümeye başladın"}
_POSE_SRC_TR = {"user": "Eray'ın komutu", "physical": "beden/kabuk", "rule": "kural", "self": "senin isteğin",
                "auto": "otomatik", "speech": "konuşma"}


def _since_note(h: dict, now: float) -> str:
    """For a hold whose recorded act is a posture: what the posture authority's own record says happened to it since. Still in
    that posture -> "" (the block does not grow). Left it -> when, to what, and the machine's source + reason AS STORED
    (`core/pose_trace`; nothing is interpreted). No leave event on record (restart, ring rolled over) but she is in another
    posture now -> just that fact. Nothing is closed or judged here: whether the hold still stands is hers."""
    act = h.get("eylem") or {}
    pose = str(act.get("pose") or "")
    if not pose:
        return ""
    try:
        from core import pose_trace, posture

        cur = str(posture.current() or "")
        if not cur or cur == pose:
            return ""
        at = float(act.get("at") or h.get("at") or 0.0)
        left = [e for e in pose_trace.recent(200)
                if not e.get("ignored") and e.get("old") == pose and e.get("new") != pose and float(e.get("ts") or 0.0) >= at]
        left = [e for e in left if str(e.get("source") or "").startswith("posture:")] or left   # the machine's own decisions first (not the state mirror)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return ""
    if not left:
        return "şu an " + _POSE_NOW_TR.get(cur, _safe(cur, 20) + " duruşundasın")
    e = left[-1]
    try:
        stamp = time.strftime("%H:%M", time.localtime(float(e["ts"])))
        stamp = stamp if _day(float(e["ts"])) == _day(now) else f"{_day(float(e['ts']))} {stamp}"
    except (TypeError, ValueError, OverflowError, OSError, KeyError):
        stamp = ""
    src = _POSE_SRC_TR.get(str(e.get("source") or "").rsplit(":", 1)[-1], "")
    why = _safe(e.get("reason"), 70)
    rec = "; ".join(x for x in (stamp, (f"kaynak: {src}" if src else ""), (f"kayıt: «{why}»" if why else "")) if x)
    return "sonra " + _POSE_MOVED_TR.get(str(e.get("new")), "poz değiştirdin") + (f" ({rec})" if rec else "")


def _talk_since(at: float) -> tuple[int, int] | None:
    """How many times Eray wrote / spoke to her and how many times she answered since `at`, from her own conversation record
    (`messages`, written by every real turn). None = the record cannot be read (the fact is then left out). Older rows may
    have been dropped by the record's own retention: the counts say "in the record"."""
    try:
        from memory import database

        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(at)))   # the record's clock is UTC
        with database.connect() as db:
            rows = db.execute("SELECT role, COUNT(*) FROM messages WHERE created_at >= ? AND role IN ('user', 'assistant') "
                              "GROUP BY role", (stamp,)).fetchall()
        got = {str(r): int(n) for r, n in rows}
        return got.get("user", 0), got.get("assistant", 0)
    except Exception:   # noqa: BLE001 — a fact source never breaks a turn
        _swallowed()
        return None


def _hold_line(h: dict, now: float, starts: list[float], full: bool = True) -> str:
    """One hold as a fact line, newest facts first in the sentence: his words aynen, when and how long ago, which opening of her
    it was said in and how many openings since, what has passed between them since (the conversation record), what he was
    doing then vs now (senses), what she did for it, the duration the understanding read. `full=False`: the compact form of an
    older hold. Everything that came from words (his speech, her own tag, an old record) goes through `_safe`: it cannot close
    the quote, fake another line or write a tag (review W1 S2). Her own hold is always rendered as hers ("senin kararın"),
    whatever its words say. Nothing here says whether the hold still stands: that is hers."""
    who = "Eray" if h["yazan"] == "eray_sozu" else "senin kararın"
    n = sum(1 for t in starts if t > h["at"])   # her openings since he said it (this one included)
    sess = ""
    if starts:
        sess = f"başka bir açılışta söylendi, o günden beri {n} kez yeniden açıldın" if n else "bu açılışta söylendi"
    if not full:
        words = _safe(h["soz"], _HOLD_OLD_WORDS)
        facts = [x for x in (_age_tr(now - h["at"]), sess, h["sure"], h.get("kapsam")) if x]
        return f"- {_safe(h['id'], 12)} «{words}» — {who}, " + "; ".join(facts)
    first = [who, _age_tr(now - h["at"]) + f" ({when_tr(h['at'], now)})"] + ([_KANAL_TR[h["kanal"]]] if h["kanal"] in _KANAL_TR else [])
    tail = [sess] if sess else []
    talk = _talk_since(h["at"])
    if talk is not None:
        u, a = talk
        tail.append(f"o günden beri Eray sana {u} kez yazdı / konuştu, sen {a} kez cevap verdin" if u or a
                    else "o günden beri hiç konuşmadınız")
    if h.get("simdi"):
        tail.append(_safe(h["simdi"], 160))
    if h.get("kapsam"):
        tail.append(h["kapsam"])
    if h["sure"]:
        tail.append(f"anlama katmanı süresini «{_safe(h['sure'], 30)}» okumuştu")
    ctx = _safe(h["baglam"], 80)
    if ctx:
        tail.append(("" if ctx.startswith("eski kayıt") else "o sırada: ") + ctx)
    if h["yaptigin"]:
        tail.append("sen: " + _safe(h["yaptigin"], 100))
    since = _since_note(h, now)
    if since:
        tail.append(since)
    return f"- {_safe(h['id'], 12)} «{_safe(h['soz'], _HOLD_WORDS)}» — {', '.join(first)}; " + "; ".join(tail)


def _voice_line() -> str:
    """Her real voice level as a fact beside the holds ("" when she has no voice in this process). A request about HOW she
    speaks ("kısık, sakin, bağırmadan") has a real counterpart here: her output level (`voice/loudness`, persistent, applies
    from her next clip) and the per-sentence delivery tags; keeping it is heard, so it needs no announcing. Before this the
    request sat in every turn with nothing to do it with, and she SAID «sesim kısık, söz» in 12 replies (audit 2026-12-13)."""
    try:
        from voice import loudness

        if not loudness.is_ready():
            return ""
        pct = loudness.level_percent()
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return ""
    return (f"Konuşma sesinin düzeyi şu an normalin %{pct:.0f}'inde (100 = normal; kalıcı, Windows sesinden ayrı). Eray'ın ses "
            "tarzıyla ilgili isteğinin (kısık, sakin, yüksek) gerçek karşılığı bu düzey ve cümle başına ses tonu etiketleridir "
            "([whisper], [soft tone]); düzeyi `system_settings` action=voice level ile ayarlarsın, level vermeden okursan "
            "son cümlelerinin ölçülmüş gerçek düzeyini de verir. Bu duyulur: ayarlandığını sözle söylemen onun için "
            "fazladır.")


def _hold_short(h: dict, now: float) -> str:
    """The lean turn's hold line (design 2026-12-14 §1 item 7): id, his words aynen, who / how long ago; the duration he gave
    after a semicolon. The longer provenance (openings since, what passed, senses) is `kendim` territory; nothing here says
    whether the hold still stands."""
    who = "Eray" if h["yazan"] == "eray_sozu" else "senin kararın"
    sure = f"; {_safe(h['sure'], 30)}" if h["sure"] else ""
    return f"- {_safe(h['id'], 12)} «{_safe(h['soz'], _HOLD_OLD_WORDS)}» ({who}, {_age_tr(now - h['at'])}{sure})"


def _voice_short() -> str:
    """Her voice level in one fact (the lean block; the long form `_voice_line` stays for the full block). Said only when it is
    not the normal level, so a plain turn carries nothing."""
    try:
        from voice import loudness

        if not loudness.is_ready():
            return ""
        pct = loudness.level_percent()
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return ""
    return "" if abs(pct - 100.0) < 1.0 else f"Konuşma sesinin düzeyi şu an normalin %{pct:.0f}'inde (`system_settings` voice level ile ayarlanır)."


def holds_lines(current: dict | None = None, now: float | None = None, hands: str = "", bound: bool = False,
                more: str = "`kendim` aracıyla görürsün", shown_to: str = "", short: bool = False) -> list[str]:
    """The holds as facts for her context (empty list = none: nothing is added to the turn): newest first, his words, when,
    how long ago, which opening it was said in, what has passed since, what he was doing then and now, what she did, and her
    hands once. No "you must": whether a hold still stands is hers to judge. `bound` (her turn's block): the newest
    `_HOLD_FULL` in full, older open ones compact, as many as fit (`_STANDING_MAX` lines, `_HOLDS_CHARS` characters), the rest as
    one count line saying where to see them (`more`); unbound (the `kendim` list) shows all in full. `shown_to` ("tur", "canli",
    "dongu"): the consumer that receives the one-shot facts (his withdrawals from the page), each once."""
    now = time.time() if now is None else now
    items = open_holds(current, now)
    back = _withdrawn_lines(now, shown_to)
    ended = _ended_lines(now, shown_to)
    tail = (["Eray'ın panelden geri aldığı tutmalar:"] + back if back else []) \
        + (["Kendiliğinden biten tutmalar (süresi ya da içeriği bitti):"] + ended if ended else [])
    if not items:
        return tail
    items.reverse()   # newest first
    if short:   # lean turn block: one short line per hold, the drop instruction lives in the static prompt (`_HOLD_HANDS`)
        brief = [_hold_short(h, now) for h in items[:_SHORT_MAX]]
        short_out = ["Tuttukların:"] + brief
        if len(items) > len(brief):
            short_out.append(f"(+{len(items) - len(brief)} eski tutma: {more})" if more else f"(+{len(items) - len(brief)} eski tutma daha var)")
        short_out.extend(tail)
        say = _voice_short()
        if say:
            short_out.append(say)
        return short_out
    starts = _run_starts()
    head = [_HOLD_HEAD]
    old = sum(1 for h in items if starts and h["at"] < starts[-1])   # said before this opening
    if old:
        head.append(f"Yeniden açıldın; bunlardan {old} tanesi önceki açılışlardan kaldı.")
    voice = _voice_line()
    if bound:
        room = _HOLDS_CHARS - sum(len(x) + 1 for x in head) - len(hands or _HOLD_HANDS) - len(voice)
        shown: list[str] = []
        for i, h in enumerate(items[:_STANDING_MAX]):
            ln = _hold_line(h, now, starts, full=i < _HOLD_FULL)
            if shown and room - len(ln) < 0:
                break
            room -= len(ln) + 1
            shown.append(ln)
    else:
        shown = [_hold_line(h, now, starts) for h in items]
    out = head + shown
    if len(items) > len(shown):
        out.append(f"(+{len(items) - len(shown)} eski tutma" + (f": {more}" if more else " daha var") + ")")
    out.extend(tail)
    out.append(hands or _HOLD_HANDS)
    if voice:
        out.append(voice)
    return out


def standing_lines(now: float | None = None, shown_to: str = "tur", short: bool = False) -> list[str]:
    """The block the chat brain and the live voice read (`turn_facts`, `live_voice._bond_part`): the holds. `short`: the lean
    turn block's compact form (`holds_lines`)."""
    return holds_lines(None, now, bound=True, shown_to=shown_to, short=short)


def prompt_line(current: dict | None = None, now: float | None = None, requests: bool = True) -> str:
    """Bilinç satırı: düz cümleler. `requests=False`: tutmalar ayrı bölümde gelir (sohbet: `standing_lines`; yaşam döngüsü:
    kendi "tutmalar" bölümü, `holds_part`); `requests=True`: tutmalar bu satırın başında."""
    parts = []
    held = holds_part(current, now) if requests else ""
    if held:
        parts.append(held)
    imps = [i for i in impressions() if i.davranis not in _KISMA_DISI]
    if imps:
        zayif = strength_for("orta")   # below "orta" = not yet sure (C6; no numbers in the line)
        parts.append("- Eray hakkında izlenimlerin: " + "; ".join(
            f"«{i.metin}»" + (" (henüz emin değilsin)" if i.siddet < zayif else "")
            + (" (ama çelişen bir şey de gördün)" if i.karsi_kanit else "") for i in imps[-6:])
            + ". Davranışına yansıt; sorulursa nedenini anlat.")
    return "\n".join(parts)


def holds_part(current: dict | None = None, now: float | None = None) -> str:
    """Her holds as the life loop's own snapshot section (`core/mind/self_loop`): the same facts as her turn, her hand there is
    the decision kind `tutma`; the one-shot facts go to this look ("dongu")."""
    return "\n".join(holds_lines(current, now, hands=_HOLD_HANDS_LIFE, bound=True, more="", shown_to="dongu"))


def describe() -> dict:
    """debugPanel / durum özeti."""
    return {"ricalar": [asdict(r) for r in active()], "izlenimler": [asdict(i) for i in impressions()],
            "tutmalar": open_holds()}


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
        _S.update(ricalar=[], izlenimler=[], tutmalar=[], loaded=False, readonly=False, unread=False, ops=[])


# ---- curation hands (Eray's memory page, `memory/curation.py`) ----
# What Lucy learned about him can be read, corrected and withdrawn by him. Withdrawing is the same state change as her
# own `drop` (durum "birakildi": no reader sees it); the snapshot lets him undo it. Nothing here runs while the file is
# unreadable (`unread`): an unverified change is refused, not queued.
def listed_impressions() -> list[dict]:
    """Live impressions for the page (never the judged-deletion facts, `silme`: those are the judge's, not a memory)."""
    with _LOCK:
        _load()
        return [asdict(i) for i in _S["izlenimler"] if i.durum == "gecerli" and i.davranis != "silme"]


def forget_impression(izlenim_id: str) -> dict | None:
    """Withdraw one live impression; returns its snapshot (None when it does not exist or cannot be verified)."""
    with _LOCK:
        _load()
        if _S.get("unread"):
            return None
        for i in _S["izlenimler"]:
            if i.id == str(izlenim_id) and i.durum == "gecerli" and i.davranis != "silme":
                snap = asdict(i)
                i.durum = "birakildi"
                _save()
                _log("izlenim Eray'ın isteğiyle geri çekildi")
                return snap
    return None


def restore_impression(snap: dict) -> bool:
    """Undo `forget_impression` (also re-creates it when the released record has been trimmed from the file)."""
    if not isinstance(snap, dict) or not snap.get("id"):
        return False
    with _LOCK:
        _load()
        if _S.get("unread"):
            return False
        for i in _S["izlenimler"]:
            if i.id == snap["id"]:
                i.durum = "gecerli"
                _save()
                return True
        names = {f.name for f in fields(Izlenim)}
        try:
            _S["izlenimler"].append(Izlenim(**{k: v for k, v in snap.items() if k in names}))
        except TypeError:
            return False
        _save()
        return True


def edit_impression(izlenim_id: str, metin: str) -> str | None:
    """Replace the sentence of one live impression (his correction). Returns the old sentence, or None."""
    text = " ".join(str(metin or "").split())[:200]
    if not text:
        return None
    with _LOCK:
        _load()
        if _S.get("unread"):
            return None
        for i in _S["izlenimler"]:
            if i.id == str(izlenim_id) and i.durum == "gecerli" and i.davranis != "silme":
                old, i.metin = i.metin, text
                _save()
                return old
    return None
