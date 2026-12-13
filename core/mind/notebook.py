"""Lucy's notebook (one mind, move 2): one small markdown page per goal or interest, in her own words.

Lives in her own space (`own_space.notebook_dir()`, folder `Lucy Defteri`): free of approvals, Lucy is its only author.
A page says why she wants it, what she did, what did not work and what is next; `_dizin.md` is a short index derived
from the pages (the pages are the single source; the index is rewritten after every write).

Readers: `ozet()` (bounded compact view for the life loop's snapshot), `oku()` (one page), `sayfalar()` (metadata).
Writer: `yaz()` (create / update; `neden`/`sirada` replace, `yaptim`/`olmadi` append a dated line), `kapat()`.
Tool: `core/arac/defter.py` (brain channel, own-space write).

First use (`ilk_kurulum`): when the folder does not exist yet she does not start from zero — one factual page per
earlier wish of her own (will records + their missions' outcome and backlog review + the stop lines in system.log),
and what lies in `Lucy Arşivi` / `Lucy Eserleri` (names, sizes, dates). Nothing is deleted or moved anywhere.

Bounds below are engineering (prompt budget, file size), not behaviour (ADR-044).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

DIZIN = "_dizin.md"
BOLUMLER = (("neden", "Neden istiyorum"), ("yaptim", "Ne yaptım"), ("olmadi", "Ne olmadı"),
            ("sirada", "Sırada"), ("elimde", "Elimde olanlar"))
_BASLIK_TR = dict(BOLUMLER)
_TR_BASLIK = {v: k for k, v in BOLUMLER}
_EKLENEN = ("yaptim", "olmadi")          # appended as dated lines; the others are replaced

_YAZI_MAX = 1200        # one written field
_SAYFA_MAX = 16_000     # one page file; beyond it a write is refused (she condenses or opens a new page)
_OKU_MAX = 4000         # one page read back
_OZET_MAX = 1500        # compact view for the snapshot
_OZET_SAYFA = 400       # one open page in the compact view (was 320; room for her whole `sırada` + later bits)
_AD_MAX = 60
_ONCEKI_MAX = 120       # the previous text of a replaced section, shown back in the write result
_KISA_AD = {"neden": "neden", "yaptim": "yaptım", "olmadi": "olmadı", "sirada": "sırada", "elimde": "elimde"}

_LOCK = threading.RLock()
_S: dict = {"kok": None, "kurulum": None}   # tests: an explicit folder; first-run seeding done once per process


# ---------------------------------------------------------------- paths
def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "defter", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def klasor(create: bool = False) -> Path | None:
    """The notebook folder (None when her own space is off / not hers)."""
    if _S["kok"] is not None:
        p = Path(_S["kok"])
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p
    try:
        from core import own_space

        if not own_space.enabled():
            return None
        return own_space.notebook_dir(create=create)
    except (ImportError, OSError, ValueError):
        _swallowed()
        return None


def kimlik(baslik: str) -> str:
    """Path-safe page id from a title (format work): the file is `<kimlik>.md`."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f«»“”‘’\']', " ", str(baslik or ""))
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    s = s[:_AD_MAX].strip()
    return s.lstrip("_") or ""


def _yol(kok: Path, kid: str) -> Path | None:
    if not kid:
        return None
    p = kok / f"{kid}.md"
    try:
        rk = os.path.normcase(os.path.realpath(str(kok)))
        rp = os.path.normcase(os.path.realpath(str(p)))
        if os.path.commonpath([rk, rp]) != rk or rp == rk:
            return None
    except (OSError, ValueError):
        return None
    return p


# ---------------------------------------------------------------- page format (our own markdown)
def _zaman(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def _parse(text: str) -> dict:
    """{baslik, durum, kapanis, acildi, guncellendi, bolumler: {key: text}, diger: [(title, text)]} — tolerant of
    hand edits: unknown sections are kept as they are."""
    out: dict = {"baslik": "", "durum": "açık", "kapanis": "", "acildi": "", "guncellendi": "",
                 "bolumler": {}, "diger": []}
    cur = None
    buf: list[str] = []

    def flush() -> None:
        if cur is None:
            return
        body = "\n".join(buf).strip()
        key = _TR_BASLIK.get(cur)
        if key:
            out["bolumler"][key] = body
        else:
            out["diger"].append((cur, body))

    for line in str(text or "").splitlines():
        if line.startswith("# ") and not out["baslik"] and cur is None:
            out["baslik"] = line[2:].strip()
            continue
        if line.startswith("## "):
            flush()
            cur, buf = line[3:].strip(), []
            continue
        if cur is None:
            m = re.match(r"^- (durum|açıldı|güncellendi): ?(.*)$", line.strip())
            if m:
                k, v = m.group(1), m.group(2).strip()
                if k == "durum":
                    d, _, why = v.partition(" — ")
                    out["durum"] = "kapandı" if d.strip().startswith("kapan") else "açık"
                    out["kapanis"] = why.strip()
                else:
                    out["acildi" if k == "açıldı" else "guncellendi"] = v
            continue
        buf.append(line)
    flush()
    return out


def _render(p: dict) -> str:
    durum = "kapandı" + (f" — {p['kapanis']}" if p.get("kapanis") else "") if p["durum"] == "kapandı" else "açık"
    lines = [f"# {p['baslik']}", f"- durum: {durum}", f"- açıldı: {p['acildi']}", f"- güncellendi: {p['guncellendi']}"]
    for key, title in BOLUMLER:
        body = str(p["bolumler"].get(key) or "").strip()
        if body:
            lines += ["", f"## {title}", body]
    for title, body in p.get("diger") or ():
        lines += ["", f"## {title}", str(body or "").strip()]
    return "\n".join(lines).rstrip() + "\n"


def _clean(v: object) -> str:
    return re.sub(r"[ \t]+", " ", str(v or "")).strip()[:_YAZI_MAX]


def _write(path: Path, text: str) -> None:
    from core import data_paths

    data_paths.atomic_write_text(path, text)
    try:
        from core.mind import own_writes

        own_writes.note(path)   # how she left it (she can later see that a page changed since)
    except ImportError:
        _swallowed()


# ---------------------------------------------------------------- readers
def _pages(kok: Path) -> list[dict]:
    out = []
    try:
        files = sorted(kok.glob("*.md"))
    except OSError:
        return []
    for f in files:
        if f.name == DIZIN or f.name.startswith("_"):
            continue
        try:
            p = _parse(f.read_text(encoding="utf-8"))
            mtime = f.stat().st_mtime
        except (OSError, UnicodeDecodeError):
            _swallowed()
            continue
        out.append({**p, "kimlik": f.stem, "baslik": p["baslik"] or f.stem, "mtime": mtime})
    out.sort(key=lambda p: -p["mtime"])
    return out


def sayfalar() -> list[dict]:
    """Page metadata (newest first): kimlik, baslik, durum, kapanis, guncellendi, mtime."""
    ilk_kurulum()
    kok = klasor()
    if kok is None or not kok.exists():
        return []
    with _LOCK:
        return [{k: p[k] for k in ("kimlik", "baslik", "durum", "kapanis", "guncellendi", "mtime")}
                for p in _pages(kok)]


def surum() -> tuple:
    """A cheap change stamp of the notebook (her own writes) for the life loop's gate."""
    kok = klasor()
    if kok is None:
        return ()
    try:
        return tuple(sorted((f.name, f.stat().st_mtime_ns) for f in kok.glob("*.md")))
    except OSError:
        return ()


def oku(sayfa: str) -> str:
    """One page as written (bounded), or an honest 'no such page' line."""
    ilk_kurulum()
    kok = klasor()
    kid = kimlik(sayfa)
    path = _yol(kok, kid) if kok is not None else None
    if path is None or not path.exists():
        names = ", ".join(f"«{p['baslik']}»" for p in sayfalar()[:8])
        return f"DEFTERDE YOK: «{sayfa}» diye bir sayfa yok." + (f" Sayfaların: {names}." if names else "")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"DEFTER OKUNAMADI: {type(exc).__name__}"
    text = text if len(text) <= _OKU_MAX else text[:_OKU_MAX - 1] + "…"
    try:
        from core.mind import own_writes

        fark = own_writes.changed_fact(path)
    except ImportError:
        fark = ""
    return f"{text}\n\n[{fark}]" if fark else text


def _son_satir(body: str) -> str:
    lines = [ln.strip("- ").strip() for ln in str(body or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def _bas_son(body: str, sinir: int) -> str:
    """The whole text on one line; over `sinir`, its HEAD and its TAIL are kept with «…» between (what the page was
    about comes first, her latest decision usually last; the tail gets the larger share)."""
    t = " ".join(str(body or "").split())
    if len(t) <= sinir:
        return t
    bas = max(1, (sinir - 1) // 3)
    son = max(1, sinir - 1 - bas)
    return t[:bas].rstrip() + "…" + t[-son:].lstrip()


def ozet(sinir: int = _OZET_MAX) -> str:
    """Compact, bounded view for the snapshot: open pages first (title, what is next, the last thing that did not
    work, the last thing done), then closed page titles. Empty when there is no notebook."""
    ps = sayfalar()
    if not ps:
        return ""
    acik = [p for p in ps if p["durum"] != "kapandı"]
    kapali = [p for p in ps if p["durum"] == "kapandı"]
    kok = klasor()
    full = {p["kimlik"]: p for p in _pages(kok)} if kok is not None else {}
    parts: list[str] = []
    for p in acik:
        b = (full.get(p["kimlik"]) or {}).get("bolumler") or {}
        head = f"«{p['baslik']}» (açık, güncellendi {p['guncellendi'] or '?'})"
        if b.get("sirada"):
            # Her latest decision usually comes LAST in the text: keep it whole; when it must be cut keep the head
            # and the tail.
            head += "; sırada: " + _bas_son(b["sirada"], max(120, _OZET_SAYFA - len(head) - 12))
        rest = []
        if b.get("olmadi"):
            rest.append("son olmayan: " + _son_satir(b["olmadi"])[:120])
        if b.get("yaptim"):
            rest.append("son yaptığın: " + _son_satir(b["yaptim"])[:100])
        s = "; ".join([head] + rest)
        if len(s) > _OZET_SAYFA:
            # The page cut falls on the later bits, never on her `sırada`.
            room = _OZET_SAYFA - len(head) - 2
            tail = "; ".join(rest)
            s = head if room < 20 or not tail else head + "; " + tail[:room - 1] + "…"
        parts.append(s)
    if kapali:
        parts.append("kapanmış: " + ", ".join(f"«{p['baslik']}»" + (f" ({p['kapanis'][:60]})" if p["kapanis"] else "")
                                             for p in kapali[:6])
                     + (f" ve {len(kapali) - 6} sayfa daha" if len(kapali) > 6 else ""))
    text = "\n".join(f"  - {x}" for x in parts)
    return text if len(text) <= sinir else text[:sinir - 1] + "…"


# ---------------------------------------------------------------- writer
def _dizin_yaz(kok: Path) -> None:
    ps = _pages(kok)
    lines = ["# Defterimin dizini", "", "(Sayfalardan kendiliğinden yazılır; asıl kayıt sayfalardadır.)", ""]
    for p in ps:
        d = "açık" if p["durum"] != "kapandı" else "kapandı"
        lines.append(f"- [{p['baslik']}]({p['kimlik']}.md) — {d}, {p['guncellendi'] or '?'}")
    try:
        _write(kok / DIZIN, "\n".join(lines) + "\n")
    except OSError:
        _swallowed()


def yaz(sayfa: str, *, neden: str = "", yaptim: str = "", olmadi: str = "", sirada: str = "", elimde: str = "",
        kapat_neden: str | None = None, now: float | None = None, _kurulum: bool = True) -> str:
    """Create or update a page. `neden`/`sirada`/`elimde` replace their section; `yaptim`/`olmadi` add a dated line.
    `kapat_neden` (not None) closes the page with that reason. Returns an honest one-line result (Turkish, for the
    model)."""
    if _kurulum:
        ilk_kurulum()
    t = time.time() if now is None else float(now)
    kid = kimlik(sayfa)
    if not kid:
        return "DEFTERE YAZILMADI: sayfa adı boş."
    kok = klasor(create=True)
    path = _yol(kok, kid) if kok is not None else None
    if kok is None or path is None:
        return "DEFTERE YAZILMADI: kendi alanın şu an kapalı."
    fields = {"neden": _clean(neden), "yaptim": _clean(yaptim), "olmadi": _clean(olmadi), "sirada": _clean(sirada),
              "elimde": str(elimde or "").strip()[:_YAZI_MAX * 3]}
    if not any(fields.values()) and kapat_neden is None:
        return "DEFTERE YAZILMADI: yazılacak bir şey yok (neden / yaptım / olmadı / sırada boş)."
    with _LOCK:
        yeni = not path.exists()
        p: dict
        if yeni:
            p = {"baslik": _clean(sayfa)[:_AD_MAX * 2], "durum": "açık", "kapanis": "", "acildi": _zaman(t),
                 "guncellendi": _zaman(t), "bolumler": {}, "diger": []}
        else:
            try:
                p = _parse(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError) as exc:
                return f"DEFTERE YAZILMADI: sayfa okunamadı ({type(exc).__name__})."
            p["baslik"] = p["baslik"] or _clean(sayfa)
            p["acildi"] = p["acildi"] or _zaman(t)
        b = p["bolumler"]
        notlar: list[str] = []   # facts for her: what each write replaced / appended (nothing is judged or refused)
        for key, val in fields.items():
            if not val:
                continue
            ad = _KISA_AD[key]
            if key in _EKLENEN:
                line = f"- {time.strftime('%m-%d %H:%M', time.localtime(t))} — {val}"
                b[key] = (str(b.get(key) or "").rstrip() + "\n" + line).strip()
                notlar.append(f"«{ad}» satırı eklendi")
            else:
                onceki = " ".join(str(b.get(key) or "").split())
                if onceki:
                    onceki = onceki if len(onceki) <= _ONCEKI_MAX else onceki[:_ONCEKI_MAX - 1] + "…"
                    notlar.append(f"«{ad}» kısmının yerine yazdın; önceki: «{onceki}»")
                b[key] = val
        if kapat_neden is not None:
            p["durum"], p["kapanis"] = "kapandı", _clean(kapat_neden)[:200]
        elif any(fields.values()) and p["durum"] == "kapandı" and (fields["sirada"] or fields["yaptim"]):
            p["durum"], p["kapanis"] = "açık", ""   # she picked it up again
        p["guncellendi"] = _zaman(t)
        text = _render(p)
        if len(text) > _SAYFA_MAX:
            return ("DEFTERE YAZILMADI: bu sayfa doldu. Önce 'neden' ve 'sırada' kısımlarını özetleyerek güncelle ya da "
                    "yeni bir sayfa aç.")
        try:
            _write(path, text)
        except OSError as exc:
            return f"DEFTERE YAZILMADI: {type(exc).__name__}."
        _dizin_yaz(kok)
    ne = "kapandı" if kapat_neden is not None else ("yeni sayfa açıldı" if yeni else "güncellendi")
    _log("info", f"defter: «{p['baslik']}» {ne}")
    return f"DEFTERE YAZILDI (doğrulandı): «{p['baslik']}» {ne}." + (f" {'; '.join(notlar)}." if notlar else "")


def kapat(sayfa: str, neden: str, now: float | None = None) -> str:
    kid = kimlik(sayfa)
    kok = klasor()
    path = _yol(kok, kid) if kok is not None else None
    if path is None or not path.exists():
        return f"DEFTERDE YOK: «{sayfa}» diye bir sayfa yok."
    return yaz(sayfa, kapat_neden=str(neden or "bitti"), now=now)


# ---------------------------------------------------------------- first run: what already exists
def _norm(s: object) -> str:
    s = re.sub(r"[«»“”\"'‘’]", " ", str(s or "")).casefold()
    return re.sub(r"\s+", " ", s).strip()


def _gruplar(kayitlar: list[dict]) -> list[list[dict]]:
    """Her earlier wishes grouped by near-identical wording (one page per goal; difflib on the text, format work)."""
    groups: list[list[dict]] = []
    for r in sorted(kayitlar, key=lambda r: float(r.get("at") or r.get("son") or 0.0)):
        n = _norm(r.get("metin"))
        if not n:
            continue
        for g in groups:
            if difflib.SequenceMatcher(None, n, _norm(g[0].get("metin"))).ratio() >= 0.8:
                g.append(r)
                break
        else:
            groups.append([r])
    return groups


def _durdurma_satirlari() -> dict[str, str]:
    """mission id -> the reason her own stop line gives ("kendi işimi bıraktım (M60): başka bir şeye geçti") from
    system.log and its rotation (log format parsing). The mission record itself says only "Eray durdurdu"."""
    out: dict[str, str] = {}
    try:
        from core.system_log import SYSLOG_FILE
    except ImportError:
        return out
    for p in (Path(str(SYSLOG_FILE) + ".1"), Path(SYSLOG_FILE)):
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = re.search(r"kendi işimi bıraktım \((M\d+)\): (.*)$", line)
                    if m:
                        out[m.group(1)] = m.group(2).strip()
        except OSError:
            continue
    return out


def _gorev(mid: str):
    try:
        from core.task_engine.mission import MissionStore

        return MissionStore().load(mid)
    except Exception:  # noqa: BLE001 — a missing/corrupt mission must not stop the summary
        _swallowed()
        return None


def _klasor_listesi(d: Path | None, en_cok: int = 30) -> str:
    if d is None or not d.exists():
        return ""
    rows = []
    try:
        items = sorted(d.iterdir(), key=lambda x: x.name.casefold())
    except OSError:
        return ""
    for x in items[:en_cok]:
        try:
            st = x.stat()
            if x.is_dir():
                files = [f for f in x.rglob("*") if f.is_file()]
                size = sum(f.stat().st_size for f in files)
                rows.append(f"- {x.name}/ (klasör, {len(files)} dosya, {size} bayt, {_zaman(st.st_mtime)})")
            else:
                rows.append(f"- {x.name} ({st.st_size} bayt, {_zaman(st.st_mtime)})")
        except OSError:
            continue
    if len(items) > en_cok:
        rows.append(f"- … ve {len(items) - en_cok} öğe daha")
    return "\n".join(rows)


def _kayitlar() -> list[dict]:
    """Her own wishes and goals as the will store has them (read-only; no public all-records view exists)."""
    try:
        from core.mind import will

        data = json.loads(Path(will.STORE).read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError, AttributeError):
        _swallowed()
        return []
    recs = data.get("istekler") if isinstance(data, dict) else data
    return [r for r in recs or () if isinstance(r, dict) and r.get("metin")]


def ilk_sayfalar() -> list[dict]:
    """The factual first pages (no write): [{baslik, neden, yaptim, olmadi, elimde, kapat_neden}]."""
    from core import own_space

    dur = _durdurma_satirlari()
    pages = []
    for g in _gruplar(_kayitlar()):
        variants: dict[str, int] = {}
        for r in g:
            k = re.sub(r"[«»“”\"]", "", str(r["metin"])).strip()
            variants[k] = variants.get(k, 0) + 1
        baslik = sorted(variants, key=lambda k: (-variants[k], len(k)))[0]
        ts = [float(r.get("at") or r.get("son") or 0.0) for r in g]
        tur = "amacımdı" if any(r.get("tur") == "amac" for r in g) else "isteğimdi"
        neden = (f"Bu benim kendi {tur}; {len(g)} kez aklıma geldi"
                 + (f" ({_zaman(min(ts))} ile {_zaman(max(ts))} arası)" if min(ts) > 0 else "") + ".")
        yaptim, olmadi = [], []
        goal_texts = []
        tamam = 0
        suren = False   # a linked mission still in the engine (not terminal) keeps the page open
        for r in g:
            mid = str(r.get("gorev") or "")
            if not mid:
                if r.get("durum") in ("sondu", "vazgecti", "yapildi"):
                    olmadi.append(f"{r.get('durum')}: işe dönüşmeden kapandı" + (f" ({r['kapanis'][:80]})"
                                                                                if r.get("kapanis") else ""))
                continue
            m = _gorev(mid)
            if m is None:
                olmadi.append(f"{mid}: görev kaydı bulunamadı")
                continue
            goal_texts.append(str(m.goal or ""))
            when = _zaman(float(m.created or 0))
            if m.phase == "tamamlandı":
                tamam += 1
                yaptim.append(f"{mid} ({when}) tamamlandı dendi: {str(m.summary or '')[:100]}")
            elif m.phase in ("vazgeçildi", "başarısız", "yarıda_kaldı"):
                why = str(m.failure_reason or m.phase)
                if mid in dur and "Eray" in why:
                    why = (f"kayıtta '{why}' yazıyor ama günlüğe göre ben başka bir şeye geçince kesildi "
                           f"({dur[mid][:60]})")
                olmadi.append(f"{mid} ({when}) {m.phase}: {why[:220]}")
            else:
                suren = True
                yaptim.append(f"{mid} ({when}) şu an {m.phase}")
        elimde = []
        joined = " ".join(goal_texts)
        for name, fn in ((own_space.ARSIV, own_space.archive_dir), (own_space.ESERLER, own_space.works_dir)):
            if name in joined:
                listing = _klasor_listesi(fn())
                if listing:
                    elimde.append(f"{name} klasöründe şunlar var (düzenli bir sonuç olup olmadığını kontrol "
                                  f"etmedim):\n{listing}")
        if goal_texts:
            neden += f" {len(goal_texts)} kez işe dönüştü, {tamam} tanesi tamamlandı dendi."
        acik = suren or any(r.get("durum") in ("acik", "onerildi", "kabul", "yapiliyor", "muzakere", "ertelendi") for r in g)
        son = sorted(g, key=lambda r: float(r.get("son") or r.get("at") or 0.0))[-1]
        pages.append({"baslik": baslik, "neden": neden, "yaptim": yaptim[-12:], "olmadi": olmadi[-12:],
                      "yaptim_eski": max(0, len(yaptim) - 12), "olmadi_eski": max(0, len(olmadi) - 12),
                      "elimde": "\n\n".join(elimde),
                      "kapat_neden": None if acik else f"son durum: {son.get('durum')}"})
    return pages


def ilk_kurulum(force: bool = False) -> int:
    """Seed the notebook once, the first time it is used and only when its folder does not exist yet. Returns the
    number of pages written (0 when already there / own space off)."""
    with _LOCK:
        if _S["kurulum"] is not None and not force:
            return 0
        _S["kurulum"] = True
        kok = klasor()
        if kok is None or (kok.exists() and not force):
            return 0
        try:
            pages = ilk_sayfalar()
        except Exception:  # noqa: BLE001 — seeding is best effort; the notebook itself must still work
            _swallowed()
            pages = []
        kok = klasor(create=True)
        if kok is None:
            return 0
        n = 0
        t = time.time()
        for pg in pages:
            kid = kimlik(pg["baslik"])
            path = _yol(kok, kid)
            if path is None or path.exists():
                continue
            yaptim = "\n".join(f"- {x}" for x in pg["yaptim"])
            olmadi = "\n".join(f"- {x}" for x in pg["olmadi"])
            if pg["yaptim_eski"]:
                yaptim = f"- (daha eski {pg['yaptim_eski']} kayıt burada yok)\n" + yaptim
            if pg["olmadi_eski"]:
                olmadi = f"- (daha eski {pg['olmadi_eski']} kayıt burada yok)\n" + olmadi
            p = {"baslik": pg["baslik"], "durum": "açık" if pg["kapat_neden"] is None else "kapandı",
                 "kapanis": pg["kapat_neden"] or "", "acildi": _zaman(t), "guncellendi": _zaman(t),
                 "bolumler": {"neden": pg["neden"], "yaptim": yaptim.strip(), "olmadi": olmadi.strip(),
                              "elimde": pg["elimde"]},
                 "diger": [("Not", "Bu sayfayı defterin ilk açılışında eski kayıtlarından çıkarılan olgular "
                                   "doldurdu; bundan sonrası senin sözlerin.")]}
            try:
                _write(path, _render(p)[:_SAYFA_MAX])
                n += 1
            except OSError:
                _swallowed()
        _dizin_yaz(kok)
    _log("info", f"defter ilk kez açıldı: {n} sayfa eski kayıtlardan")
    return n


def reset_for_tests(kok: str | Path | None = None, kurulum_yapildi: bool = True) -> None:
    with _LOCK:
        _S["kok"] = str(kok) if kok is not None else None
        _S["kurulum"] = True if kurulum_yapildi else None
