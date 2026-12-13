"""Lucy's curiosities and the small things she makes (2026-11-29, Eray: "sıkılmadan 1 hafta geçireceğim bir
prototip"; "çöp üretmesin; basit hobileri ... ucuza yapsın kendi isteğiyle").

Memory she reads, written only by HER decisions (life loop `ilgi` / `sey`), never by a generator:
- `merak`: something that actually caught her, in her words — what, why, where it came from (Eray's words, what he
  watches / plays, something she saw and did not understand, her own notebook, a memory). She closes it herself.
- `sey`: a small real thing she made out of a curiosity (a few lines of her own, a link with her reason, an idea for
  Eray). It is not "done" when written: she looks at it in a later look and keeps it (`tut`, with how much she cares:
  `onem`) or drops it (`birak`) with a line why. Keeping it makes wanting to show it a real wish of hers
  (`will.desire`, strength = how much she cares): the will's own proposal urge, bargaining stances and disappointment
  apply (2026-11-29, Eray: "bir şey göstermek istediği zaman bir heyecanlansın, biraz diretsin"). She shows it through
  `soyle` + `gosterilen` (the wish is proposed with her line); if he put it off or did not answer she may show it
  again, her call; once he marked that line it is settled. His reaction (his mark on that line, else his next words,
  else nothing) is read back from `eray_marks` / `memory_gist`, never guessed.
Store: `_ilgiler.json` in her notebook folder (her own space; Eray can read it). Nothing is ever created as an empty
folder; the text of a thing lives in the record itself (bounded).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

DOSYA = "_ilgiler.json"
KAYNAKLAR = ("eray_sozu", "eray_izliyor", "gordugum", "defterim", "hatira", "okudugum", "diger")
_METIN_MAX = 300          # one field of hers (characters)
_ICERIK_MAX = 1500        # the text of a small thing (engineering bound; length is hers within it)
_KAYIT_MAX = 200          # engineering: records kept (oldest closed / dropped ones go first)
_TEPKI_SN = 900.0         # engineering: his words within this long after she showed it count as his reaction
_LOCK = threading.RLock()
_YOL: dict = {"p": None}


def _path() -> Path | None:
    if _YOL["p"] is not None:
        return Path(_YOL["p"])
    try:
        from core.mind import notebook

        kok = notebook.klasor(create=True)
    except (ImportError, OSError):
        _swallowed()
        return None
    return (kok / DOSYA) if kok is not None else None


def _one(s: object, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _load() -> list[dict]:
    p = _path()
    if p is None:
        return []
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in (d.get("kayitlar") or []) if isinstance(x, dict)] if isinstance(d, dict) else []


def _save(rows: list[dict]) -> bool:
    p = _path()
    if p is None:
        return False
    acik = [r for r in rows if r.get("durum") == "acik" or (r.get("tur") == "sey" and r.get("karar") != "birak")]
    rest = [r for r in rows if r not in acik]
    rows = (rest[-max(0, _KAYIT_MAX - len(acik)):] + acik) if len(rows) > _KAYIT_MAX else rows
    rows.sort(key=lambda r: float(r.get("t") or 0.0))
    try:
        from core.data_paths import atomic_write_text

        atomic_write_text(p, json.dumps({"v": 1, "kayitlar": rows}, ensure_ascii=False, indent=1))
        return True
    except (OSError, TypeError, ValueError):
        _swallowed()
        return False


def _yeni_id(rows: list[dict], on: str) -> str:
    n = max([int(str(r.get("id", ""))[1:] or 0) for r in rows if str(r.get("id", "")).startswith(on)
             and str(r.get("id", ""))[1:].isdigit()] or [0])
    return f"{on}{n + 1}"


def _bul(rows: list[dict], rid: str) -> dict | None:
    return next((r for r in rows if r.get("id") == rid), None)


# ---------------------------------------------------------------- her acts
def merak(ne: str, neden: str, kaynak: str = "", now: float | None = None, kirli: bool = False) -> tuple[bool, str]:
    """She noted a curiosity (her words: what and why). `kirli`: written on a look that carried outside content (a page
    she read, a job report): the record is marked so that when it comes back to mind (`past`) the look is treated as
    carrying outside content too. A record without the mark is clean."""
    ne, neden = _one(ne, _METIN_MAX), _one(neden, _METIN_MAX)
    if not ne or not neden:
        return False, "neyi ve neden merak ettiğin boştu"
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = _load()
        if any(r.get("tur") == "merak" and r.get("durum") == "acik" and r.get("ne", "").casefold() == ne.casefold()
               for r in rows):
            return False, "bunu zaten merak ediyordun"
        rid = _yeni_id(rows, "m")
        rows.append({"id": rid, "tur": "merak", "t": round(t, 1), "ne": ne, "neden": neden,
                     "kaynak": kaynak if kaynak in KAYNAKLAR else "diger", "durum": "acik",
                     **({"kirli": True} if kirli else {})})
        return (True, f"merakını not ettin ({rid})") if _save(rows) else (False, "merak defterine yazılamadı")


def kapat(rid: str, neden: str, now: float | None = None, kirli: bool = False) -> tuple[bool, str]:
    """She closes a curiosity (satisfied, lost interest, turned into something) with a line why."""
    with _LOCK:
        rows = _load()
        r = _bul(rows, rid)
        if r is None or r.get("tur") != "merak" or r.get("durum") != "acik":
            return False, f"«{rid}» diye açık bir merakın yok"
        r.update(durum="kapandi", kapanis=_one(neden, _METIN_MAX) or "kendi kararım",
                 kapanis_t=round(time.time() if now is None else float(now), 1))
        if kirli:
            r["kirli"] = True
        return (True, "merakını kapattın") if _save(rows) else (False, "yazılamadı")


def yaz(baslik: str, icerik: str, neden: str, merak_id: str = "", yer: str = "",
        now: float | None = None, kirli: bool = False) -> tuple[bool, str]:
    """She made a small thing (her own text; optionally where it points: a link, a page, a file)."""
    baslik, icerik = _one(baslik, 120), str(icerik or "").strip()[:_ICERIK_MAX]
    if not baslik or not icerik:
        return False, "başlığı ya da içeriği boştu"
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = _load()
        rid = _yeni_id(rows, "s")
        rows.append({"id": rid, "tur": "sey", "t": round(t, 1), "baslik": baslik, "icerik": icerik,
                     "neden": _one(neden, _METIN_MAX), "merak": _one(merak_id, 12), "yer": _one(yer, 300),
                     "karar": "", "karar_neden": "", "gosterim": None,
                     **({"kirli": True} if kirli else {})})
        return (True, f"yazdın ({rid}); bir sonraki bakışında tutup tutmayacağına karar verirsin") if _save(rows) \
            else (False, "yazılamadı")


ONEMLER = {"az": 0.4, "orta": 0.65, "cok": 0.9}   # her words for how much she cares -> wish strength (natural flow)


def karar(rid: str, tut: bool, neden: str, onem: str = "orta", now: float | None = None,
          kirli: bool = False) -> tuple[bool, str]:
    """Her own verdict on a small thing she made: keep (worth it; how much she cares) or drop (with a line why). A kept
    thing becomes her wish to show it (`will.desire`)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = _load()
        r = _bul(rows, rid)
        if r is None or r.get("tur") != "sey":
            return False, f"«{rid}» diye bir şey hazırlamamıştın"
        if not neden.strip():
            return False, "neden tuttuğunu ya da bıraktığını yazmadın"
        onem = onem if onem in ONEMLER else "orta"
        r.update(karar="tut" if tut else "birak", karar_neden=_one(neden, _METIN_MAX), karar_t=round(t, 1),
                 onem=onem if tut else "")
        if kirli:
            r["kirli"] = True
        if tut:
            try:
                from core.mind import will

                d = will.desire(f"«{r['baslik']}» adlı şeyimi Eray'a göstermek", ONEMLER[onem], kaynak=f"ilgi:{rid}",
                                now=t)
                r["istek"] = str((d or {}).get("id") or "")
            except (ImportError, OSError, ValueError, TypeError):
                _swallowed()
        return (True, "tuttun" if tut else "bıraktın") if _save(rows) else (False, "yazılamadı")


def _acik_mi(r: dict, now: float | None = None) -> bool:
    """May she show it (again)? Kept, and either never shown or his last reaction leaves it open (no answer, or words
    she may read as "later"); a line he marked settles it; while she waits for his answer, not again."""
    if r.get("tur") != "sey" or r.get("karar") != "tut":
        return False
    if not r.get("gosterim"):
        return True
    return tepki(r, now).get("ne") in ("karsiliksiz", "soz")


def gosterildi(rid: str, soz: str, now: float | None = None) -> bool:
    """She told Eray about a kept thing: the line she used is kept to read his reaction (every showing is recorded)."""
    t = round(time.time() if now is None else float(now), 1)
    with _LOCK:
        rows = _load()
        r = _bul(rows, rid)
        if r is None or not _acik_mi(r, t):
            return False
        g = {"t": t, "soz": _one(soz, 400)}
        r["gosterim"] = g
        r["gosterimler"] = (list(r.get("gosterimler") or []) + [g])[-10:]
        return _save(rows)


def gosterilebilir(rid: str) -> bool:
    with _LOCK:
        r = _bul(_load(), rid)
    return bool(r and _acik_mi(r))


def istek_of(rid: str) -> str:
    """The will wish (to show it) of a kept thing, or ""."""
    with _LOCK:
        r = _bul(_load(), rid)
    return str((r or {}).get("istek") or "")


# ---------------------------------------------------------------- his reaction (read back, never guessed)
def tepki(r: dict, now: float | None = None) -> dict:
    """{ne: iyi|yapay|soz|karsiliksiz|bekleniyor, metin} — his mark on the line she used, else his next words
    within `_TEPKI_SN`, else nothing (once that time has passed)."""
    g = r.get("gosterim") or {}
    if not g:
        return {}
    t = time.time() if now is None else float(now)
    try:
        from core.mind import eray_marks

        m = eray_marks.latest_by_line().get(str(g.get("soz") or ""))
        if m:
            return {"ne": m["isaret"], "metin": str(m.get("not") or "")}
    except (ImportError, OSError, ValueError):
        _swallowed()
    try:
        from core import memory_gist

        g_t = float(g.get("t") or 0.0)
        for rec in memory_gist._records():
            at = float(rec.get("at") or 0.0)
            if rec.get("role") == "user" and g_t < at <= g_t + _TEPKI_SN:
                return {"ne": "soz", "metin": _one(rec.get("text"), 200)}
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
    return {"ne": "karsiliksiz", "metin": ""} if t - float(g.get("t") or t) > _TEPKI_SN else {"ne": "bekleniyor"}


# ---------------------------------------------------------------- what she reads
def _yas(t: float, now: float) -> str:
    d = (datetime.fromtimestamp(now).date() - datetime.fromtimestamp(t).date()).days
    return "bugün" if d <= 0 else "dün" if d == 1 else f"{d} gün önce"


def snapshot(now: float | None = None) -> str:
    """For her life loop: open curiosities, things waiting for her verdict, kept things not shown yet, what Eray did
    with the ones she showed. Compact; empty when she has none."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = _load()
    out: list[str] = []
    acik = [r for r in rows if r.get("tur") == "merak" and r.get("durum") == "acik"][-6:]
    for r in acik:
        out.append(f"Merakın [{r['id']}] ({_yas(float(r['t']), t)}): {r['ne']} — çünkü {r['neden']}")
    seyler = [r for r in rows if r.get("tur") == "sey"]
    for r in [x for x in seyler if not x.get("karar")][-3:]:
        out.append(f"Hazırladığın, henüz bakıp karar vermediğin [{r['id']}] «{r['baslik']}»: {_one(r['icerik'], 400)}")
    for r in [x for x in seyler if x.get("karar") == "tut" and not x.get("gosterim")][-3:]:
        ne_kadar = {"az": "biraz", "orta": "epey", "cok": "çok"}.get(str(r.get("onem") or ""), "epey")
        out.append(f"Tuttuğun, Eray'a henüz göstermediğin [{r['id']}] «{r['baslik']}» — {ne_kadar} önemsiyorsun; "
                   f"neden: {r['karar_neden']}")
    for r in [x for x in seyler if x.get("gosterim")][-3:]:
        tp = tepki(r, t)
        ne = {"iyi": "beğendi (işaretledi)", "yapay": "yapay buldu (işaretledi)", "soz": f"dedi ki: «{tp.get('metin')}»",
              "karsiliksiz": "bir karşılık vermedi", "bekleniyor": "henüz bir şey demedi"}.get(tp.get("ne", ""), "")
        not_ = f" ({tp['metin']})" if tp.get("ne") in ("iyi", "yapay") and tp.get("metin") else ""
        kac = len(r.get("gosterimler") or [r["gosterim"]])
        out.append(f"Eray'a gösterdiğin [{r['id']}] «{r['baslik']}» ({kac} kez, en son "
                   f"{_yas(float(r['gosterim']['t']), t)}): {ne}{not_}")
    return "\n".join(out)


def past(now: float | None = None) -> list[dict]:
    """READ-ONLY: what `snapshot` does not show any more, as facts for `core/mind/akil` (what may cross her mind):
    closed curiosities, dropped things, and shown things older than the last 3 (those stay in `snapshot`). One dict per
    record: {id, tur, olay: kapandi|birakildi|gosterildi, t (when it ended / was shown), ne, neden, onem, kac, kirli}. Writes
    nothing, creates nothing; unreadable / missing store -> []."""
    with _LOCK:
        rows = _load()
    out: list[dict] = []
    for r in rows:
        try:
            if r.get("tur") == "merak" and r.get("durum") == "kapandi":
                out.append({"id": str(r["id"]), "tur": "merak", "olay": "kapandi",
                            "t": float(r.get("kapanis_t") or r.get("t") or 0.0), "ne": str(r.get("ne") or ""),
                            "neden": str(r.get("kapanis") or ""), "onem": "", "kac": 0, "kirli": bool(r.get("kirli"))})
            elif r.get("tur") == "sey" and r.get("karar") == "birak":
                out.append({"id": str(r["id"]), "tur": "sey", "olay": "birakildi",
                            "t": float(r.get("karar_t") or r.get("t") or 0.0), "ne": str(r.get("baslik") or ""),
                            "neden": str(r.get("karar_neden") or ""), "onem": "", "kac": 0, "kirli": bool(r.get("kirli"))})
        except (KeyError, TypeError, ValueError):
            continue
    shown = [x for x in rows if x.get("tur") == "sey" and x.get("gosterim")]
    for r in shown[:-3] if len(shown) > 3 else []:   # the last 3 are in `snapshot`
        try:
            g = r["gosterim"]
            out.append({"id": str(r["id"]), "tur": "sey", "olay": "gosterildi", "t": float(g.get("t") or 0.0),
                        "ne": str(r.get("baslik") or ""), "neden": str(r.get("karar_neden") or ""),
                        "onem": str(r.get("onem") or ""), "kac": len(r.get("gosterimler") or [g]),
                        "kirli": bool(r.get("kirli"))})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def list_for_api(now: float | None = None, limit: int = 50) -> list[dict]:
    """The PC / phone page list (newest first). Contract in `AI_HANDOFF.md`."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = _load()
    out = []
    for r in reversed(rows):
        if r.get("tur") == "merak":
            out.append({"id": r["id"], "tur": "merak", "baslik": r.get("ne", ""), "t": r.get("t"),
                        "neden": r.get("neden", ""), "kaynak": r.get("kaynak", ""), "durum": r.get("durum", ""),
                        "kapanis": r.get("kapanis", "")})
        elif r.get("tur") == "sey":
            g = r.get("gosterim") or {}
            out.append({"id": r["id"], "tur": "sey", "baslik": r.get("baslik", ""), "t": r.get("t"),
                        "icerik": r.get("icerik", ""), "neden": r.get("neden", ""), "yer": r.get("yer", ""),
                        "merak": r.get("merak", ""), "karar": r.get("karar", ""),
                        "karar_neden": r.get("karar_neden", ""), "onem": r.get("onem", ""), "gosterildi": bool(g),
                        "gosterim_sayisi": len(r.get("gosterimler") or ([g] if g else [])),
                        "gosterim_t": g.get("t"), "gosterim_soz": g.get("soz", ""), "tepki": tepki(r, t) if g else {}})
        if len(out) >= limit:
            break
    return out


def reset_for_tests(path: str | Path | None = None) -> None:
    _YOL["p"] = str(path) if path else None
