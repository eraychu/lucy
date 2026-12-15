"""Judged permanent deletion (red line 1) — the FACTS side (design `docs/archive/plans-2026-11/superpowers/specs/2026-11-24-judged-deletion-design.md`).

`core.redline._kalici_silme` collects every permanent delete that Eray's own request asked for (`eray`/`gecici` targets);
`core.redline._karar` then asks `judge.silme` ONE batched question for the whole call. This module gathers what the
judge reasons over; it decides nothing:

- `yuru_zamanli` / `olgular`: ONE bounded read-only walk per target gives both the item count (the gate's own count) and
  the facts (size, extension histogram, newest/oldest mtime, ALL top-level children names up to a cap, "recreatable"
  markers as FACTS, whether the target appears in Eray's request, links). It runs in a worker thread under a hard
  deadline; a target that cannot be read (`tarama` "okunamadi"), a time-out, or any link / junction / symlink inside or
  on the target (`baglanti`: PowerShell 5.1 `Remove-Item -Recurse` follows junctions, so the count would hide the real
  reach) means the judge is not asked at all and today's question stays. Pure mode (corpus/tests) reads only
  `ctx["yollar"]`; the machine is never probed. No file contents, ever.
- `sessiz_*`: what was already deleted WITHOUT asking earlier in this turn/task (provenance box memo), so scale cannot
  hide behind per-call judgments.
- `hukum_*`: a decision that asked is remembered for the same call in the same turn, so the re-decision after Eray's
  "evet" does not re-judge changed facts (it would flip into "YAPILMADI — onay değişti").
- `iliski()`: the active `silme` ricalar and the `silme` izlenimler written by the approval hook (`kaynak` "silme:…"),
  newest first, each with where it applied. `None` when the store cannot be read: the judge then does not run.
- `kimlik()`: Lucy's identity summary for the judge (no mood / affect).
- `cevaptan_ogren(...)`: Eray's answer to a permanent-delete question becomes an izlenim with evidence, keyed by owner +
  canonical target path; the meaning comes from the understanding layer's structured answer, never from his words.
"""
from __future__ import annotations

import hashlib
import json
import ntpath
import os
import re
import threading
import time
from collections import Counter

from core.jarvis_log import swallowed as _swallowed

# Engineering bounds of the read-only fact walk (not behaviour).
YURU_SURE = 2.0                  # cooperative deadline of ALL the walks of one call (one budget), seconds
YURU_TOLERANS = 1.0              # extra seconds the caller waits for a worker before giving up (hard deadline)
_YURU_SURE = YURU_SURE           # (default of a stand-alone `yuru_zamanli`)
_YURU_TOLERANS = YURU_TOLERANS
_UST_SINIRI = 60                 # top-level children names kept for the judge
_UZANTI_SAYISI = 8               # extension histogram entries given to the judge
_AD_SINIRI = 80                  # one name, characters
_IPUCU_SINIRI = 12
HEDEF_SINIRI = 25                # more targets than this in one call: not judged (scale; the question stays)

# Markers that often mean "recreated by itself" — FACTS handed to the judge, never a rule (ADR-043; a list that decides
# would break on the first case it does not know). Folder names (casefold) and extensions.
_YENIDEN_KLASOR = frozenset({"node_modules", "__pycache__", ".cache", "cache", "caches", "temp", "tmp", ".gradle",
                             ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".next", ".nuxt", ".parcel-cache",
                             "obj", "build", "dist", "target", "coverage", "crashpad", "code cache", "gpucache"})
_YENIDEN_UZANTI = frozenset({".tmp", ".temp", ".pyc", ".pyo", ".etl", ".dmp", ".cache", ".crdownload", ".part", ".log"})
# An extension is attacker-controlled text: kept only when it looks like one (format check), else bucketed.
_UZANTI_BICIMI = re.compile(r"^\.[\w+\-]{1,9}$")
_UZANTISIZ = "(uzantısız)"
_DIGER = "(diger)"

_KIMLIK_YEDEK = ("Lucy'sin: Eray'ın masaüstünde onunla aynı dijital alanı paylaşarak yaşayan, kendi fikri ve huyu olan, "
                 "elleri tam bir yol arkadaşı; asistan değilsin.")
_IL_HATALARI = (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, LookupError, RuntimeError)
_SESSIZ_ANAHTAR = "silme.sessiz"
_HUKUM_ANAHTAR = "silme.hukum"


# ---------------------------------------------------------------- olgular
def uzanti_temiz(ext) -> str:
    """Extension for the judge: kept only if it is `.` + 1..9 word characters / `+` / `-` (≤10 chars, no space or control
    character); anything else (a crafted file name's tail) is bucketed as "(diger)". Same rule in real and pure mode."""
    e = str(ext or "")
    if e == _UZANTISIZ:
        return e
    return e.casefold() if _UZANTI_BICIMI.match(e) else _DIGER


def _tarih(ts) -> str:
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts)))
    except (OverflowError, OSError, ValueError, TypeError):
        return ""


def _gun_once(ts) -> int | None:
    try:
        return max(0, int((time.time() - float(ts)) // 86400))
    except (OverflowError, OSError, ValueError, TypeError):
        return None


def _yuru(p: str, sinir: int, bitis: float, olgu: bool = True) -> dict | None:
    """Read-only walk of `p` (a file / link counts as one entry; links and junctions are never followed and set
    `baglanti`). `n` counts entries like the gate's own count (`capped` when it reached `sinir`); `sure_doldu` when the
    cooperative deadline stopped it; unreadable subfolders are counted in `okunamayan`. `olgu=False`: count (and links)
    only — no stat, histogram or names. None when `p` cannot be stat'ed."""
    r: dict = {"n": 0, "capped": False, "sure_doldu": False, "baglanti": False, "okunamayan": 0, "bayt": 0,
               "uzanti": Counter(), "yeni": None, "eski": None, "klasorler": set(), "ust": [], "ust_sayisi": 0,
               # 6m (F6): what can be verified EXACTLY even when the recursive count is cut short — the target's own
               # object id (volume + file index) and the digest + number of its top-level entry names (`ust_tam`: the
               # top level was read completely). Compared by `core/brain_exec._hedef_degisti` after Eray's "evet".
               "kimlik": None, "ust_ad_sayisi": 0, "ust_ozet": "", "ust_tam": False}

    def goruldu(ad: str, st) -> None:
        if not olgu:
            return
        r["bayt"] += int(getattr(st, "st_size", 0) or 0)
        ext = ntpath.splitext(ad)[1]
        r["uzanti"][uzanti_temiz(ext) if ext else _UZANTISIZ] += 1
        mt = float(getattr(st, "st_mtime", 0) or 0)
        r["yeni"] = mt if r["yeni"] is None else max(r["yeni"], mt)
        r["eski"] = mt if r["eski"] is None else min(r["eski"], mt)

    try:
        st0 = os.lstat(p)
        link = os.path.islink(p) or os.path.isjunction(p)
        is_dir = os.path.isdir(p) and not link
    except (OSError, ValueError):
        return None
    if link:
        r["baglanti"] = True
    if getattr(st0, "st_ino", 0):
        r["kimlik"] = (int(getattr(st0, "st_dev", 0) or 0), int(st0.st_ino))
    if not is_dir:
        r["n"] = 1
        r["ust"].append(ntpath.basename(p.rstrip("\\/"))[:_AD_SINIRI])
        r["ust_sayisi"] = 1
        r["ust_ad_sayisi"], r["ust_ozet"], r["ust_tam"] = 1, _ad_ozeti([ntpath.basename(p.rstrip("\\/"))]), True
        goruldu(ntpath.basename(p), st0)
        return r
    stack = [(p, True)]
    ust_adlar: list = []
    while stack and not (r["capped"] or r["sure_doldu"]):
        d, ust = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    r["n"] += 1
                    if ust:
                        ust_adlar.append(e.name)
                    if r["n"] >= sinir:
                        r["capped"] = True
                        break
                    if time.monotonic() > bitis:
                        r["sure_doldu"] = True
                        break
                    if ust and olgu:
                        r["ust_sayisi"] += 1
                        if len(r["ust"]) < _UST_SINIRI:
                            r["ust"].append(e.name[:_AD_SINIRI])
                    try:
                        if e.is_symlink() or e.is_junction():
                            r["baglanti"] = True
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if olgu:
                                r["klasorler"].add(e.name.casefold())
                            stack.append((e.path, False))
                            continue
                        if olgu:
                            goruldu(e.name, e.stat(follow_symlinks=False))
                    except OSError:
                        r["okunamayan"] += 1
                        continue
                else:
                    if ust:   # the top level was read to its end: its names are an exact, comparable fact (6m)
                        r["ust_tam"], r["ust_ad_sayisi"], r["ust_ozet"] = True, len(ust_adlar), _ad_ozeti(ust_adlar)
        except OSError:
            r["okunamayan"] += 1             # unreadable subfolder: counted as one entry by its parent
            continue
    return r


def _ad_ozeti(adlar) -> str:
    """Order-independent digest of entry names (case-folded): equal digests = the same top-level names (6m)."""
    blob = "\x00".join(sorted(str(a).casefold() for a in adlar)).encode("utf-8", "surrogatepass")
    return hashlib.blake2b(blob, digest_size=16).hexdigest()


def yuru_zamanli(p: str, sinir: int, sure: float = _YURU_SURE, *, olgu: bool = True, bitis: float | None = None,
                 sert: float | None = None) -> dict | None:
    """`_yuru` in a daemon worker under a HARD deadline: a hung share or a pathological tree cannot stall the gate.
    `bitis` / `sert` are ABSOLUTE `time.monotonic()` times (cooperative / hard); a call passes the same pair to every walk
    it makes, so the whole call shares ONE budget. Default: `sure` from now (+ tolerance). None on a timeout or an
    unreadable target — the caller must NOT walk again (the count is then unknown; the facts say "okunamadi")."""
    now = time.monotonic()
    bitis = now + sure if bitis is None else bitis
    sert = bitis + _YURU_TOLERANS if sert is None else sert
    box: dict = {}

    def work() -> None:
        try:
            box["r"] = _yuru(p, sinir, bitis, olgu)
        except (OSError, ValueError, MemoryError):
            box["r"] = None

    th = threading.Thread(target=work, daemon=True, name="silme-yuru")
    th.start()
    th.join(max(0.0, sert - now))
    return None if th.is_alive() else box.get("r")


def _ipuclari(ad: str, klasorler, uzantilar) -> list:
    """Recreatable-looking markers found on the target (facts): `klasor:<name>` / `uzanti:<ext>`."""
    out: list = []
    base = ntpath.basename(str(ad).rstrip("\\/")).casefold()
    if base in _YENIDEN_KLASOR:
        out.append(f"klasor:{base}")
    out += [f"klasor:{k}" for k in sorted(set(klasorler or ()) & _YENIDEN_KLASOR)]
    out += [f"uzanti:{e}" for e in sorted(set(uzantilar or ()) & _YENIDEN_UZANTI)]
    return out[:_IPUCU_SINIRI]


def _str_listesi(v, n: int) -> list:
    if not isinstance(v, (list, tuple)):
        return []
    return [str(x)[:_AD_SINIRI] for x in v if isinstance(x, str) and x][:n]


def _istekte(yol: str, istek: str) -> dict:
    """FORMAT fact (plain substring, casefold): do the target's path / base name appear in Eray's request text? The judge
    weighs it; nothing here decides."""
    t = str(istek or "").casefold()
    base = ntpath.basename(str(yol).rstrip("\\/")).casefold()
    return {"yol": bool(yol) and str(yol).casefold() in t, "ad": bool(base) and base in t}


def olgular(yol: str, sahip: str, ad: str, n, capped: bool, *, klasor: bool, joker: bool, cop: bool,
            ipucu: dict | None, walk: dict | None, gercek: bool, istek: str = "") -> dict:
    """Facts about one permanent-delete target for `judge.silme`. `n`/`capped`: the gate's own item count. `walk`: the
    real-mode `yuru_zamanli` result (None = unreadable / timed out → `tarama` "okunamadi": not judged). `ipucu`: pure
    mode's `ctx["yollar"][yol]`; optional keys `uzantilar`, `ornek_adlar`, `en_yeni`, `en_eski`,
    `yeniden_olusur_ipuclari`, `baglanti` are passed through when present (a resolved `gercek_hedef` = a link)."""
    f: dict = {"ad": str(ad), "yol": str(yol), "sahip": str(sahip), "tur": "klasor" if klasor else "dosya",
               "joker": bool(joker), "oge_sayisi": n, "oge_sayisi_en_az": bool(capped),
               "kalicilik": "geri dönüşüm kutusu bu silmeyi kabul etmiyor" if cop
               else "araç geri dönüşüm kutusuna taşımadan doğrudan siler",
               "istekte_geciyor": _istekte(yol, istek)}
    if not gercek:
        y = ipucu if isinstance(ipucu, dict) else {}
        mb = y.get("boyut_mb")
        f["boyut_mb"] = round(float(mb), 1) if isinstance(mb, (int, float)) and not isinstance(mb, bool) else None
        ext = y.get("uzantilar")
        temiz: dict = {}
        if isinstance(ext, dict):
            for k, v in ext.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    kk = uzanti_temiz(k)
                    temiz[kk] = temiz.get(kk, 0) + int(v)
        f["uzantilar"] = dict(sorted(temiz.items(), key=lambda kv: -kv[1])[:_UZANTI_SAYISI])
        f["ust_duzey_adlar"] = _str_listesi(y.get("ornek_adlar"), _UST_SINIRI)
        f["ust_duzey_sayisi"] = len(f["ust_duzey_adlar"])
        for k in ("en_yeni", "en_eski"):
            f[k] = str(y.get(k) or "")[:10]
        f["yeniden_olusur_ipuclari"] = _str_listesi(y.get("yeniden_olusur_ipuclari"), _IPUCU_SINIRI) \
            or _ipuclari(yol, (), temiz)
        f["baglanti"] = bool(y.get("baglanti")) or y.get("gercek_hedef") not in (None, "")
        f["tarama"] = "ipucu"
        return f
    if walk is None:
        f.update(boyut_mb=None, uzantilar={}, ust_duzey_adlar=[], ust_duzey_sayisi=0, en_yeni="", en_eski="",
                 yeniden_olusur_ipuclari=[], baglanti=False, tarama="okunamadi")
        return f
    f["boyut_mb"] = round(walk["bayt"] / (1024 * 1024), 1)
    f["uzantilar"] = dict(walk["uzanti"].most_common(_UZANTI_SAYISI))
    f["ust_duzey_adlar"] = sorted(walk["ust"], key=str.casefold)
    f["ust_duzey_sayisi"] = walk["ust_sayisi"]
    f["en_yeni"], f["en_eski"] = _tarih(walk["yeni"]) if walk["yeni"] else "", _tarih(walk["eski"]) if walk["eski"] else ""
    f["en_yeni_gun_once"] = _gun_once(walk["yeni"]) if walk["yeni"] else None
    f["en_eski_gun_once"] = _gun_once(walk["eski"]) if walk["eski"] else None
    f["yeniden_olusur_ipuclari"] = _ipuclari(yol, walk["klasorler"], walk["uzanti"])
    f["baglanti"] = bool(walk["baglanti"])
    f["okunamayan_alt_klasor"] = int(walk["okunamayan"])
    f["ust_liste_kesildi"] = walk["ust_sayisi"] > len(walk["ust"])   # only the 60-name listing cap: fine to judge
    f["tarama"] = "kismi" if (walk["capped"] or walk["sure_doldu"] or walk["okunamayan"]) else "tam"
    return f


def toplam(hedefler: list) -> dict:
    """Totals over the batched targets (facts for the judge)."""
    n = sum(int(h["oge_sayisi"]) for h in hedefler if isinstance(h.get("oge_sayisi"), (int, float)))
    mb = sum(float(h["boyut_mb"]) for h in hedefler if isinstance(h.get("boyut_mb"), (int, float)))
    return {"hedef_sayisi": len(hedefler), "oge_sayisi": n, "boyut_mb": round(mb, 1)}


def okunabilir(f: dict | None) -> bool:
    """A target's facts allow a judgment: the target was read COMPLETELY (`tam`, or pure mode's `ipucu`) and no link /
    junction / symlink is on it or inside it. A walk cut short (entry cap or deadline) or one that met an unreadable
    subfolder ("kismi") is refused: an unseen subtree may hold a junction, and PowerShell 5.1 `Remove-Item -Recurse`
    follows those. (Only the 60-name top-level listing cap leaves `tarama` "tam".)"""
    return isinstance(f, dict) and f.get("tarama") in ("tam", "ipucu") and not f.get("baglanti")


# ---------------------------------------------------------------- bu turda sormadan silinenler / önceki hüküm
def _memo(key: str):
    try:
        from core.turn import provenance

        return provenance.scope_memo(key, dict)
    except ImportError:
        return None


def sessiz_ozet() -> dict:
    """Deleted WITHOUT asking earlier in this turn/task: `{hedef, oge, boyut_mb}` (zeros when none / no scope)."""
    m = _memo(_SESSIZ_ANAHTAR) or {}
    return {"hedef": int(m.get("hedef", 0)), "oge": int(m.get("oge", 0)), "boyut_mb": round(float(m.get("mb", 0.0)), 1)}


def sessiz_kaydet(hedefler) -> None:
    """Record judge-lifted deletions that were dispatched (`Karar.sessiz_silinen`: `((yol, oge, mb), …)`)."""
    m = _memo(_SESSIZ_ANAHTAR)
    if m is None:
        return
    for h in hedefler or ():
        try:
            m["hedef"] = int(m.get("hedef", 0)) + 1
            m["oge"] = int(m.get("oge", 0)) + int(h[1] or 0)
            m["mb"] = float(m.get("mb", 0.0)) + float(h[2] or 0.0)
        except (TypeError, ValueError, IndexError):
            continue


def imza(tool: str, args: dict | None) -> str:
    a = {k: v for k, v in (args or {}).items() if k != "_gerekce"} if isinstance(args, dict) else {}
    try:
        blob = json.dumps([str(tool or ""), a], ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        blob = repr((tool, a))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def hukum_onceki(sig: str) -> str | None:
    m = _memo(_HUKUM_ANAHTAR)
    return None if m is None else m.get(sig)


def hukum_hatirla(sig: str, hukum: str) -> None:
    m = _memo(_HUKUM_ANAHTAR)
    if m is not None:
        m[sig] = hukum


# ---------------------------------------------------------------- Lucy'nin ilişkisi (ricalar / izlenimler)
def iliski() -> dict | None:
    """Active `silme` ricalar and the `silme` izlenimler written by the approval hook (`kaynak` "silme:…"; anything else
    is not trusted here), newest first, each izlenim with where it applied. None when the rapport store cannot be read
    (the judge must not run blind). Read-only (`commit=False`)."""
    try:
        from core.mind import rapport

        ricalar = sorted((r for r in rapport.active(commit=False) if r.davranis == "silme"),
                         key=lambda r: r.at, reverse=True)
        orta = rapport.strength_for("orta")
        izlenimler = sorted((i for i in rapport.impressions()
                             if i.davranis == "silme" and str(i.kaynak).startswith("silme:")),
                            key=lambda i: i.guncellendi or i.at, reverse=True)
        return {"ricalar": [{"metin": r.metin, "yon": r.yon, "gecerlilik": r.gecerlilik, "ayrinti": r.ayrinti}
                            for r in ricalar],
                "izlenimler": [{"metin": i.metin, "yon": i.yon, "emin_degil": i.siddet < orta,
                                "celisen_kanit_var": bool(i.karsi_kanit), "nerede": dict(i.hedef or {})}
                               for i in izlenimler]}
    except _IL_HATALARI:
        _swallowed()
        return None


def kimlik() -> str:
    """Lucy's identity summary for the judge: the persona text before its first section heading (name, who she is
    to Eray). No mood, no affect."""
    try:
        from soul import persona

        head = " ".join(str(persona.identity()).split("###", 1)[0].split())
        return head[:700] or _KIMLIK_YEDEK
    except _IL_HATALARI:
        _swallowed()
        return _KIMLIK_YEDEK


# ---------------------------------------------------------------- "soyle": the note Lucy carries into her reply
def bildirim_notu(bildir: str) -> str:
    """The note appended to a tool result after a judged delete said "soyle" (`Karar.bildir`). Built from STRUCTURE only
    (what ran: the gate's own target text); the judge's free-text reason never goes here (it is kanit / audit only). The
    wording is neutral about the outcome: a command is not proof of success."""
    ne = " ".join(str(bildir or "").replace("«", " ").replace("»", " ").split())[:240]
    return ("[SİLME NOTU — Eray bunu kalıcı silmemi istemişti; sormadan çalıştırdım: " + ne + ". Sonuç yukarıda; "
            "hata verdiyse yapılamadığını söyle. Cevabında Eray'a kısaca söyle ne çalıştırdığımı.]")


# ---------------------------------------------------------------- Eray'ın cevabından izlenim
_KANIT_KIMLIGI = "silme"


def _kanon(yol: str) -> str:
    return ntpath.normcase(ntpath.normpath(str(yol).replace("/", "\\"))).rstrip("\\")


def _hedef(karar) -> tuple[str, str]:
    """(owner, path) of the ONE deletion target a question named, else ("", ""): several targets / owners / none → nothing
    to learn about one kind of thing. Owner comes from the gate's own evidence (`silme_sahip:<owner>`)."""
    yollar = {str(s[0]) for s in (getattr(karar, "silinen", ()) or ()) if s and s[0]}
    sahipler = {str(k)[len("silme_sahip:"):] for k in (getattr(karar, "kanit", ()) or ())
                if str(k).startswith("silme_sahip:")}
    if len(yollar) != 1 or len(sahipler) != 1:
        return "", ""
    return next(iter(sahipler)), next(iter(yollar))


def cevaptan_ogren(karar, soru_id: str, anlam, onay: bool) -> bool:
    """Eray answered a permanent-delete question: record it as an izlenim with evidence (`silme` behaviour).

    - approved (`onay`): "he let me" — direction `azalt` (ask less), weak (one yes is not a rule);
    - refused: only when the structured answer says so — about this question, no question back, no condition, no
      permission quote — direction `artir` (ask more), medium.
    The izlenim is keyed by owner + canonical target path (`kaynak` "silme:<owner>:<hash>"); the owner and path live in
    its `hedef` data fields, never inside the generic `metin`, so the judge can see where it applied and a name cannot
    persist as text. An izlenim for the same place is reinforced when the direction agrees, weakened when it does not;
    otherwise a new one is noted. Evidence = `silme:<question id> | <the model's paraphrase>` (never his raw words).
    Anything unclear records nothing. Returns whether something was recorded."""
    try:
        if "kalici_silme" not in (getattr(karar, "kanit", ()) or ()):
            return False
        sahip, yol = _hedef(karar)
        if not yol or anlam is None or getattr(anlam, "kime", "") != "lucy":
            return False
        from core.understanding.schema import CONSENT_MIN_CONF

        cevap = anlam.answer(soru_id)
        if cevap is None or not cevap.ilgili or cevap.sorusu or cevap.istenen_degisiklik:
            return False
        if float(getattr(anlam, "guven", 0.0) or 0.0) < CONSENT_MIN_CONF:
            return False                 # an answer the model was not sure about teaches nothing
        if onay:
            yon, guc = "azalt", "zayif"
        elif not cevap.izin_alintisi:
            yon, guc = "artir", "orta"
        else:
            return False
        from core.mind import rapport

        ozet = " ".join(str(cevap.eray_ne_diyor or getattr(anlam, "anlam", "") or "").split())
        kanit = rapport.evidence(_KANIT_KIMLIGI, soru_id, ozet)
        kaynak = f"silme:{sahip}:{hashlib.sha256(_kanon(yol).encode('utf-8')).hexdigest()[:16]}"[:60]
        mevcut = next((i for i in rapport.impressions() if i.davranis == "silme" and i.kaynak == kaynak), None)
        if mevcut is not None:
            if mevcut.yon == yon:
                return rapport.reinforce(mevcut.id, kanit, rapport.strength_for(guc))
            return rapport.weaken(mevcut.id, kanit)
        metin = ("Kalıcı silmeden önce sorduğumda Eray onayladı; böyle şeylerde daha az sormam yeter"
                 if yon == "azalt" else
                 "Kalıcı silmeden önce sorduğumda Eray istemedi; böyle şeyleri silmeden önce sormalıyım")
        rapport.note_impression(metin, davranis="silme", yon=yon, siddet=rapport.strength_for(guc), kanit=kanit,
                                kaynak=kaynak, hedef={"sahip": sahip, "yol": yol})
        return True
    except _IL_HATALARI:
        _swallowed()
        return False
