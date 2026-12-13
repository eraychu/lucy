"""File hands: move / rename / copy, make folders, zip and unzip (Lucy's own tools, not PowerShell).

Why: moving, copying and archiving through `run_powershell` meant a loop script with variable targets, which the
red-line gate cannot read (evidence 2026-11-29: "organise this folder" was deferred for approval). These tools take
explicit paths, so the gate reads every target from the arguments (`core/arac/dosya.py` declares the target fields).

Design centre: reversible by construction (ADR-046).
- Nothing is silently overwritten. A destination that exists is a plain fact and the item is skipped, unless the
  caller asks to `replace`: then the old item first goes to the Recycle Bin (the same machinery as `delete_file`, so
  `restore_file` brings it back) and only a VERIFIED bin entry lets the new item land.
- Every item is checked after the act (source gone, destination present, file count and bytes equal; copies and
  archives are read back). A result states what happened per item; nothing is claimed that was not read back.
- A move reports its exact inverse, so it can be undone with one more `move_path`.
- Extraction never writes outside the destination folder (absolute names, `..`, drive letters, alternate streams,
  reserved device names, links and a pre-existing link inside the destination are all refused per entry).

Paths go through `tools.local._resolve_path` (known folders incl. the OneDrive Desktop) and the same protected-path
guard `write_file` has, so the gate and the tool read one and the same path.
"""
from __future__ import annotations

import filecmp
import os
import shutil
import zipfile
from pathlib import Path

# Engineering bounds (never behaviour): an archive that declares more than this is refused before any byte is written.
_MAX_UNZIP_BYTES = 64 * 1024 ** 3
_MAX_UNZIP_ENTRIES = 500_000
_MAX_REPORT_ROWS = 40
_COMPARE_LIMIT = 64 * 1024 ** 2          # single files up to this size are compared byte for byte after a copy
_CHUNK = 1024 * 1024
_WIN_RESERVED = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                           *(f"lpt{i}" for i in range(1, 10))})

OK, SKIP, FAIL, UNVERIFIED = "ok", "skip", "fail", "unverified"
_PAST = {"TAŞINDI": "taşındı", "KOPYALANDI": "kopyalandı", "OLUŞTURULDU": "oluşturuldu", "ZIP'LENDİ": "zip'lendi"}


# ---------------------------------------------------------------- small helpers
def _local():
    from tools import local

    return local


def _row(name: str, status: str, note: str = "") -> dict:
    return {"ad": name, "durum": status, "not": note}


def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def _same(a, b) -> bool:
    return _norm(a) == _norm(b)


def _inside(child, parent) -> bool:
    """`child` is `parent` itself or lies below it (component boundary, case-insensitive on Windows)."""
    c, p = _norm(child), _norm(parent)
    if c == p:
        return True
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:                   # different drives
        return False


def _in_bin(p) -> bool:
    return "$recycle.bin" in str(p).lower()


def _is_root(p: Path) -> bool:
    """A drive root, the user's home or a known folder itself (Desktop, Documents, Downloads, OneDrive): never moved."""
    if p == p.parent:
        return True
    roots = [Path.home()]
    try:
        from tools.known_folders import known_folder

        roots += [known_folder(k) for k in ("desktop", "documents", "downloads")]
    except (ImportError, OSError, ValueError):
        pass
    one = os.environ.get("OneDrive")
    if one:
        roots.append(Path(one))
    return any(_same(p, r) for r in roots)


def _kind(p: Path) -> str:
    return "klasör" if p.is_dir() else "dosya"


def _tree_stats(p: Path, skip_protected: bool = False) -> tuple[int, int, int]:
    """(files, folders, bytes) under `p` (a file counts as 1 file); links are not followed.
    `skip_protected`: leave out what the tool's own guard keeps protected (secrets, `.git` ...)."""
    local = _local()
    try:
        if p.is_symlink() or not p.is_dir():
            return (1, 0, int(os.lstat(p).st_size)) if p.exists() or p.is_symlink() else (0, 0, 0)
    except OSError:
        return (0, 0, 0)
    files = dirs = size = 0
    for root, dnames, fnames in os.walk(p, followlinks=False):
        if skip_protected:
            dnames[:] = [d for d in dnames if not local._is_protected_path(Path(root) / d)]
        dirs += len(dnames)
        for f in fnames:
            fp = Path(root) / f
            if skip_protected and local._is_protected_path(fp):
                continue
            try:
                size += int(os.lstat(fp).st_size)
            except OSError:
                continue
            files += 1
    return (files, dirs, size)


def _count_protected(p: Path) -> int:
    """How many protected files a copy/zip of `p` leaves out (only for the report)."""
    return max(0, _tree_stats(p)[0] - _tree_stats(p, skip_protected=True)[0])


def _resolve(raw: str) -> Path:
    return _local()._resolve_path(raw)


def _final_target(src: Path, dst: Path, raw_to: str, shared: bool = False) -> Path:
    """`mv` semantics: an existing folder, a path written with a trailing slash, or a destination that several items
    of the same call name (a rename target cannot be shared) receives the item INSIDE it; anything else is the exact
    new path (a rename)."""
    into = shared or dst.is_dir() or str(raw_to).rstrip(" ").endswith(("/", "\\"))
    return dst / src.name if into else dst


def _tgt_key(raw_to: str) -> str:
    try:
        return _norm(_resolve(raw_to))
    except (OSError, ValueError):
        return ""


def _shared_targets(pairs: list[tuple[str, str]]) -> set[str]:
    """Normalised resolved destinations that two or more pairs of one call name: those are folders."""
    seen: dict[str, int] = {}
    for _f, t in pairs:
        try:
            k = _norm(_resolve(t))
        except (OSError, ValueError):
            continue
        seen[k] = seen.get(k, 0) + 1
    return {k for k, n in seen.items() if n > 1}


def _make_room(final: Path, replace: bool) -> str | None:
    """Destination handling shared by move/copy/zip: None when `final` is free (or was just moved to the Recycle Bin
    on request and verified there), otherwise the plain reason the item must be skipped."""
    if not os.path.lexists(final):
        return None
    what = _kind(final)
    if not replace:
        try:
            size = _tree_stats(final)[2]
            facts = f"{what}, {size} B"
        except OSError:
            facts = what
        return (f"hedefte aynı ad var ({final}; {facts}) — üzerine yazmadım. Üstüne koymak istenirse replace=true "
                "(eskisi Geri Dönüşüm Kutusu'na gider, geri getirilebilir); yoksa başka bir ad ver")
    if _in_bin(final):
        return "hedef Geri Dönüşüm Kutusu'nun içinde"
    try:
        from core.redline import paths as _paths

        ok = _paths.recycle_supported(str(final), None)
    except (ImportError, OSError, ValueError):
        ok = False
    if not ok:
        return (f"eski {what} Geri Dönüşüm Kutusu'na alınamıyor (sürücü/boyut/bulut yer tutucu); geri alınamayacak bir "
                "üzerine yazma yapmadım")
    res = _local().delete_file(str(final))
    if not str(res).startswith("SİLİNDİ (doğrulandı)"):
        return f"eski {what} Geri Dönüşüm Kutusu'na doğrulanarak alınamadı ({str(res)[:140]}); üzerine yazmadım"
    return None


def _guard(src: Path | None, dst: Path | None, *, read_only_src: bool) -> str | None:
    """Refusals that do not depend on the disk state: protected paths, the Recycle Bin, roots."""
    local = _local()
    if src is not None:
        if local._is_protected_path(src, write_mode=not read_only_src):
            return "korumalı yol (gizli anahtar/veritabanı/depo içi/sistem klasörü) — dokunmadım"
        if _in_bin(src):
            return ("kaynak Geri Dönüşüm Kutusu'nun içinde; bir şeyi geri getirmek için restore_file, kutuya atmak "
                    "için delete_file")
        if not read_only_src and _is_root(src):
            return "sürücü kökü ya da Masaüstü/Belgeler/İndirilenler/ev klasörünün kendisi taşınmaz"
    if dst is not None:
        if local._is_protected_path(dst, write_mode=True):
            return "hedef korumalı bir yol (gizli anahtar/veritabanı/depo içi/sistem klasörü) — yazmadım"
        if _in_bin(dst):
            return "hedef Geri Dönüşüm Kutusu; bir şeyi kutuya atmak için delete_file"
    return None


def _pairs(args: dict) -> tuple[list[tuple[str, str]], list[str]]:
    """The (from, to) pairs a call names: `from`+`to` and/or `pairs` [{from, to}, ...]. Only exact string fields
    count, the very fields the gate reads (`core/arac/dosya.py` declares them); anything else is reported, not guessed."""
    pairs: list[tuple[str, str]] = []
    bad: list[str] = []
    a, b = args.get("from"), args.get("to")
    if a is not None or b is not None:
        if isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip():
            pairs.append((a, b))
        else:
            bad.append("from ve to ikisi de dolu bir yol (metin) olmalı")
    lst = args.get("pairs")
    if lst is not None:
        if not isinstance(lst, (list, tuple)):
            bad.append("pairs bir liste olmalı: [{from, to}, ...]")
        else:
            for i, it in enumerate(lst, 1):
                f, t = (it.get("from"), it.get("to")) if isinstance(it, dict) else (None, None)
                if isinstance(f, str) and isinstance(t, str) and f.strip() and t.strip():
                    pairs.append((f, t))
                else:
                    bad.append(f"pairs[{i}]: from ve to ikisi de dolu bir yol (metin) olmalı")
    return pairs, bad


def _report(verb: str, rows: list[dict], extra: list[str] | None = None, noun: str = "öğe") -> str:
    """Stamp first (the event preview is cut at ~140 chars), then per-item facts, then undo hints."""
    ok = [r for r in rows if r["durum"] == OK]
    skip = [r for r in rows if r["durum"] == SKIP]
    fail = [r for r in rows if r["durum"] == FAIL]
    unv = [r for r in rows if r["durum"] == UNVERIFIED]
    others = skip + fail + unv
    if not rows:
        head = "HATA: yapılacak bir öğe verilmedi."
    elif len(ok) == len(rows):
        head = f"{verb} (doğrulandı): {len(ok)} {noun}"
    elif ok:
        parts = [f"{len(ok)} {noun} {_PAST.get(verb, verb)} ve kontrol edildi"]
        if skip:
            parts.append(f"{len(skip)} atlandı")
        if fail:
            parts.append(f"{len(fail)} yapılamadı")
        if unv:
            parts.append(f"{len(unv)} doğrulanamadı")
        head = "KISMEN: " + ", ".join(parts)
    elif unv:
        head = f"DOĞRULANAMADI: {len(unv)} {noun} için sonuç diskte okunamadı" + (
            f"; {len(skip)} atlandı, {len(fail)} yapılamadı" if skip or fail else "")
    elif fail:
        head = f"HATA: hiçbir {noun} yapılamadı ({len(fail)} hata" + (f", {len(skip)} atlandı)" if skip else ")")
    else:
        head = f"ATLANDI: hiçbir {noun} yapılmadı ({len(skip)} atlandı)"
    lines = [head]
    shown = 0
    for r in others:
        if shown >= _MAX_REPORT_ROWS:
            break
        tag = {SKIP: "ATLANDI", FAIL: "HATA", UNVERIFIED: "DOĞRULANAMADI"}[r["durum"]]
        lines.append(f"- {r['ad']}: {tag} — {r['not']}")
        shown += 1
    for r in ok:
        if shown >= _MAX_REPORT_ROWS:
            break
        lines.append(f"- {r['ad']}" + (f": {r['not']}" if r["not"] else ""))
        shown += 1
    hidden = len(rows) - shown
    if hidden > 0:
        lines.append(f"... ve {hidden} {noun} daha (sayılar yukarıdaki özetle aynı; hepsi tek tek kontrol edildi)")
    lines.extend(extra or [])
    return "\n".join(lines)


# ---------------------------------------------------------------- move / rename
def _move_one(raw_from: str, raw_to: str, replace: bool, shared: bool = False) -> tuple[dict, tuple[str, str] | None, bool]:
    """One move. Returns (row, (src, final) when done and verified, an old item went to the Recycle Bin)."""
    ad = raw_from
    try:
        src, dst = _resolve(raw_from), _resolve(raw_to)
    except (OSError, ValueError) as exc:
        return _row(ad, FAIL, f"yol çözülemedi ({exc})"), None, False
    why = _guard(src, dst, read_only_src=False)
    if why:
        return _row(ad, SKIP, why), None, False
    if not os.path.lexists(src):
        similar = _local()._similar_names(src)
        hint = f" Aynı klasörde benzerleri: {', '.join(similar)}." if similar else ""
        return _row(ad, SKIP, f"kaynak yok ({src}).{hint} Tahminle başka şeyi taşımadım"), None, False
    base = os.path.basename(str(raw_to).rstrip("/\\ "))
    if _same(src, dst) and base and base != src.name and base.casefold() == src.name.casefold():
        final = src.with_name(base)        # a case-only rename: `resolve()` hands back the on-disk spelling, not the new one
    else:
        final = _final_target(src, dst, raw_to, shared)
    if _in_bin(final):
        return _row(ad, SKIP, "hedef Geri Dönüşüm Kutusu; delete_file kullan"), None, False
    case_only = _same(src, final) and str(src) != str(final)
    if _same(src, final) and not case_only:
        return _row(ad, SKIP, f"zaten orada ({src})"), None, False
    if src.is_dir() and not src.is_symlink() and _inside(final, src):
        return _row(ad, SKIP, f"klasör kendi içine taşınamaz ({src} → {final})"), None, False
    if _inside(src, final) and not case_only:
        return _row(ad, SKIP, f"hedef ({final}) kaynağı içeriyor; üstüne taşıyıp kaynağı da kaybettirirdi"), None, False
    replaced = False
    if not case_only:
        replaced = os.path.lexists(final)
        why = _make_room(final, replace)
        if why:
            return _row(ad, SKIP, why), None, False
    before = _tree_stats(src)
    made = not final.parent.exists()
    try:
        final.parent.mkdir(parents=True, exist_ok=True)
        if case_only:
            os.rename(src, final)
        else:
            shutil.move(str(src), str(final))
    except OSError as exc:
        both = os.path.lexists(src) and os.path.lexists(final)
        extra = " (kaynak da hedef de var; yarım kalmış olabilir — kontrol et)" if both else ""
        return _row(ad, FAIL, f"taşınamadı: {exc}{extra}"), None, False
    if case_only:
        gone = final.name in os.listdir(final.parent)
    else:
        gone = not os.path.lexists(src)
    here = os.path.lexists(final)
    after = _tree_stats(final)
    if gone and here and after == before:
        note = f"{src} → {final}" + (" (hedef klasör açıldı)" if made else "")
        return _row(ad, OK, note + (" (eski öğe Geri Dönüşüm Kutusu'na alındı)" if replaced else "")), (str(src), str(final)), replaced
    detail = []
    if not gone:
        detail.append("kaynak hâlâ yerinde")
    if not here:
        detail.append("hedef görünmüyor")
    if after != before:
        detail.append(f"boyut/sayı tutmuyor ({before[0]} dosya {before[2]} B → {after[0]} dosya {after[2]} B)")
    return _row(ad, UNVERIFIED, "; ".join(detail) + ". 'Taşıdım' deme"), None, False


def move_path(args: dict) -> str:
    pairs, bad = _pairs(args if isinstance(args, dict) else {})
    replace = (args or {}).get("replace") is True
    if not pairs and bad:
        return "HATA: " + "; ".join(bad)
    if not pairs:
        return "HATA: taşınacak bir şey verilmedi (from+to ya da pairs)."
    rows: list[dict] = []
    done: list[tuple[str, str]] = []
    bin_note = False
    shared = _shared_targets(pairs)
    for f, t in pairs:
        row, ok, replaced = _move_one(f, t, replace, _tgt_key(t) in shared)
        bin_note = bin_note or replaced
        rows.append(row)
        if ok:
            done.append(ok)
    rows.extend(_row("(verilen ama anlaşılamayan öğe)", FAIL, b) for b in bad)
    extra: list[str] = []
    if done:
        if len(done) == 1:
            extra.append(f"GERİ ALMAK İÇİN: move_path from='{done[0][1]}' to='{done[0][0]}'")
        else:
            extra.append("GERİ ALMAK İÇİN: aynı pairs listesini from/to yer değiştirmiş hâliyle move_path'e ver "
                         "(hedeften eski yerine).")
    if bin_note:
        extra.append("Üzerine konan eskiler Geri Dönüşüm Kutusu'nda: restore_file(name=...) ile geri gelir.")
    return _report("TAŞINDI", rows, extra)


# ---------------------------------------------------------------- copy
def _copy_one(raw_from: str, raw_to: str, replace: bool, shared: bool = False) -> tuple[dict, bool]:
    ad = raw_from
    try:
        src, dst = _resolve(raw_from), _resolve(raw_to)
    except (OSError, ValueError) as exc:
        return _row(ad, FAIL, f"yol çözülemedi ({exc})"), False
    local = _local()
    why = _guard(src, dst, read_only_src=True)
    if why is None and local._is_protected_path(src):
        why = "korumalı yol (gizli anahtar/veritabanı/depo içi) — kopyalamadım"
    if why:
        return _row(ad, SKIP, why), False
    if not os.path.lexists(src):
        similar = local._similar_names(src)
        hint = f" Aynı klasörde benzerleri: {', '.join(similar)}." if similar else ""
        return _row(ad, SKIP, f"kaynak yok ({src}).{hint} Tahminle başka şeyi kopyalamadım"), False
    final = _final_target(src, dst, raw_to, shared)
    if _in_bin(final):
        return _row(ad, SKIP, "hedef Geri Dönüşüm Kutusu"), False
    if _same(src, final):
        return _row(ad, SKIP, f"kaynak ve hedef aynı yer ({src})"), False
    is_dir = src.is_dir() and not src.is_symlink()
    if is_dir and _inside(final, src):
        return _row(ad, SKIP, f"klasör kendi içine kopyalanamaz ({src} → {final})"), False
    if _inside(src, final):
        return _row(ad, SKIP, f"hedef ({final}) kaynağı içeriyor; üstüne kopyalamak kaynağı da bozardı"), False
    replaced = os.path.lexists(final)
    why = _make_room(final, replace)
    if why:
        return _row(ad, SKIP, why), False
    left_out = _count_protected(src) if is_dir else 0
    want = _tree_stats(src, skip_protected=True)
    made = not final.parent.exists()
    try:
        final.parent.mkdir(parents=True, exist_ok=True)
        if is_dir:
            def _ignore(folder, names):
                return [n for n in names if local._is_protected_path(Path(folder) / n)]
            shutil.copytree(src, final, symlinks=True, ignore=_ignore)
        else:
            shutil.copy2(src, final)
    except (OSError, shutil.Error) as exc:
        return _row(ad, FAIL, f"kopyalanamadı: {exc}" + (" (hedefte yarım kalmış olabilir)"
                                                         if os.path.lexists(final) else "")), False
    got = _tree_stats(final)
    same_bytes = True
    if not is_dir and want[2] <= _COMPARE_LIMIT:
        try:
            same_bytes = filecmp.cmp(src, final, shallow=False)
        except OSError:
            same_bytes = False
    if os.path.lexists(final) and got == want and same_bytes:
        note = f"{src} → {final} ({want[0]} dosya, {want[2]} B)"
        if replaced:
            note += " (eski öğe Geri Dönüşüm Kutusu'na alındı)"
        if made:
            note += " (hedef klasör açıldı)"
        if left_out:
            note += f" ({left_out} korumalı dosya kopyalanmadı)"
        return _row(ad, OK, note), True
    return _row(ad, UNVERIFIED, f"kopya diskte tutmuyor (beklenen {want[0]} dosya {want[2]} B, bulunan {got[0]} dosya "
                                f"{got[2]} B{'' if same_bytes else '; içerik farklı'}). 'Kopyaladım' deme"), False


def copy_path(args: dict) -> str:
    pairs, bad = _pairs(args if isinstance(args, dict) else {})
    replace = (args or {}).get("replace") is True
    if not pairs and bad:
        return "HATA: " + "; ".join(bad)
    if not pairs:
        return "HATA: kopyalanacak bir şey verilmedi (from+to ya da pairs)."
    rows: list[dict] = []
    replaced_any = False
    shared = _shared_targets(pairs)
    for f, t in pairs:
        row, _ok = _copy_one(f, t, replace, _tgt_key(t) in shared)
        replaced_any = replaced_any or "Geri Dönüşüm Kutusu'na alındı" in row["not"]
        rows.append(row)
    rows.extend(_row("(verilen ama anlaşılamayan öğe)", FAIL, b) for b in bad)
    extra = ["Üzerine konan eskiler Geri Dönüşüm Kutusu'nda: restore_file(name=...) ile geri gelir."] if replaced_any else []
    return _report("KOPYALANDI", rows, extra)


# ---------------------------------------------------------------- make folders
def make_dir(args: dict) -> str:
    a = args if isinstance(args, dict) else {}
    raws: list[str] = []
    if isinstance(a.get("path"), str) and a["path"].strip():
        raws.append(a["path"])
    lst = a.get("paths")
    if isinstance(lst, (list, tuple)):
        raws.extend(x for x in lst if isinstance(x, str) and x.strip())
    if not raws:
        return "HATA: klasör yolu verilmedi (path ya da paths)."
    rows: list[dict] = []
    for raw in raws:
        try:
            p = _resolve(raw)
        except (OSError, ValueError) as exc:
            rows.append(_row(raw, FAIL, f"yol çözülemedi ({exc})"))
            continue
        why = _guard(None, p, read_only_src=False)
        if why:
            rows.append(_row(raw, SKIP, why))
            continue
        if p.is_dir():
            rows.append(_row(raw, OK, f"{p} zaten vardı (dokunmadım)"))
            continue
        if os.path.lexists(p):
            rows.append(_row(raw, SKIP, f"aynı adda bir dosya var ({p})"))
            continue
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            rows.append(_row(raw, FAIL, f"açılamadı: {exc}"))
            continue
        rows.append(_row(raw, OK, f"{p} açıldı") if p.is_dir()
                    else _row(raw, UNVERIFIED, f"{p} diskte görünmüyor. 'Açtım' deme"))
    return _report("OLUŞTURULDU", rows, noun="klasör")


# ---------------------------------------------------------------- zip
def _zip_sources(args: dict) -> list[str]:
    src = args.get("sources")
    out: list[str] = []
    if isinstance(src, str) and src.strip():
        out.append(src)
    elif isinstance(src, (list, tuple)):
        out.extend(x for x in src if isinstance(x, str) and x.strip())
    return out


def zip_paths(args: dict) -> str:
    a = args if isinstance(args, dict) else {}
    local = _local()
    raws = _zip_sources(a)
    raw_to = a.get("to")
    replace = a.get("replace") is True
    if not raws:
        return "HATA: arşivlenecek yollar verilmedi (sources)."
    if not isinstance(raw_to, str) or not raw_to.strip():
        return "HATA: arşivin yolu verilmedi (to, ör. 'masaüstü/yedek.zip')."
    try:
        out = _resolve(raw_to)
        srcs = [(r, _resolve(r)) for r in raws]
    except (OSError, ValueError) as exc:
        return f"HATA: yol çözülemedi ({exc})"
    if out.is_dir():
        out = out / ((srcs[0][1].stem if len(srcs) == 1 else "arsiv") + ".zip")
    elif out.suffix.lower() != ".zip":
        out = out.with_name(out.name + ".zip")
    why = _guard(None, out, read_only_src=False)
    if why:
        return f"HATA: {why}"
    rows: list[dict] = []
    entries: list[tuple[Path, str, bool]] = []     # (disk path, archive name, is_dir)
    seen: set[str] = set()
    left_out = 0
    for raw, p in srcs:
        if _in_bin(p) or local._is_protected_path(p):
            rows.append(_row(raw, SKIP, "korumalı yol ya da Geri Dönüşüm Kutusu içi — arşive koymadım"))
            continue
        if not os.path.lexists(p):
            rows.append(_row(raw, SKIP, f"kaynak yok ({p})"))
            continue
        base = p.name or p.drive.rstrip(":\\/")
        added = 0
        if p.is_dir() and not p.is_symlink():
            top = base.replace("\\", "/")
            if top.casefold() in seen:
                rows.append(_row(raw, SKIP, f"arşivde aynı ad zaten var ({top})"))
                continue
            seen.add(top.casefold())
            entries.append((p, top + "/", True))
            for root, dnames, fnames in os.walk(p, followlinks=False):
                dnames[:] = [d for d in dnames if not local._is_protected_path(Path(root) / d)]
                rel = os.path.relpath(root, p).replace("\\", "/")
                for d in dnames:
                    entries.append((Path(root) / d, f"{top}/{'' if rel == '.' else rel + '/'}{d}/", True))
                for f in fnames:
                    fp = Path(root) / f
                    if local._is_protected_path(fp):
                        left_out += 1
                        continue
                    if _same(fp, out) or _same(str(fp) + ".lucy-part", out):
                        continue
                    if os.path.islink(fp):
                        left_out += 1
                        continue
                    entries.append((fp, f"{top}/{'' if rel == '.' else rel + '/'}{f}", False))
                    added += 1
            rows.append(_row(raw, OK, f"{p} ({added} dosya)"))
        else:
            if base.casefold() in seen:
                rows.append(_row(raw, SKIP, f"arşivde aynı ad zaten var ({base})"))
                continue
            seen.add(base.casefold())
            entries.append((p, base, False))
            rows.append(_row(raw, OK, str(p)))
    files = [e for e in entries if not e[2]]
    if not files and not any(e[2] for e in entries):
        return _report("ZIP'LENDİ", rows, noun="kaynak")
    old_replaced = os.path.lexists(out)
    why = _make_room(out, replace)
    if why:
        return _report("ZIP'LENDİ", [_row(str(out), SKIP, why)], noun="arşiv")
    part = out.with_name(out.name + ".lucy-part")
    total_in = 0
    unreadable: list[str] = []
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for p, name, is_dir in entries:
                if is_dir:
                    zf.writestr(zipfile.ZipInfo(name), b"")
                    continue
                try:
                    zf.write(p, name)
                    total_in += os.path.getsize(p)
                except OSError as exc:
                    unreadable.append(f"{p} ({exc})")
        os.replace(part, out)
    except (OSError, zipfile.BadZipFile) as exc:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
        return f"HATA: arşiv yazılamadı: {exc}"
    # Read it back: every file entry present, bytes add up, CRC clean.
    want_names = {n for p, n, d in entries if not d and not any(str(p) in u for u in unreadable)}
    try:
        with zipfile.ZipFile(out) as zf:
            bad = zf.testzip()
            infos = [i for i in zf.infolist() if not i.is_dir()]
            got_names = {i.filename for i in infos}
            got_bytes = sum(i.file_size for i in infos)
    except (OSError, zipfile.BadZipFile) as exc:
        return f"DOĞRULANAMADI: arşiv yazıldı ama geri okunamadı ({exc}). 'Arşivledim' deme: {out}"
    if bad is not None or got_names != want_names or got_bytes != total_in:
        return (f"DOĞRULANAMADI: arşiv ({out}) beklenenle tutmuyor (bozuk girdi: {bad}; {len(got_names)}/"
                f"{len(want_names)} dosya, {got_bytes}/{total_in} B). 'Arşivledim' deme")
    notes = []
    if left_out:
        notes.append(f"{left_out} korumalı/bağlantı dosyası arşive konmadı.")
    if unreadable:
        notes.append("Okunamayıp atlanan: " + "; ".join(unreadable[:5]) + (" ..." if len(unreadable) > 5 else ""))
    csize = os.path.getsize(out)
    head = f"ZIP'LENDİ (doğrulandı): {out} — {len(infos)} dosya, {total_in} B → {csize} B"
    if unreadable or any(r["durum"] != OK for r in rows):
        head = (f"KISMEN: {out} — {len(infos)} dosya arşivlendi ve geri okundu ({total_in} B → {csize} B); "
                "bazı kaynaklar alınamadı")
    body = [f"- {r['ad']}: " + (r["not"] if r["durum"] == OK else f"ATLANDI — {r['not']}") for r in rows[:_MAX_REPORT_ROWS]]
    if old_replaced:
        notes.append("Üzerine yazılan eski arşiv Geri Dönüşüm Kutusu'nda: restore_file(name=...) ile geri gelir.")
    return "\n".join([head, *body, *notes])


# ---------------------------------------------------------------- unzip
def _safe_parts(name: str) -> list[str] | None:
    """Path components of an archive entry, or None when the name could leave the destination or means something
    else on Windows (absolute, drive, `..`, alternate stream, device name, control characters, trailing dot/space)."""
    n = str(name).replace("\\", "/")
    if not n or n.startswith("/") or "\x00" in n:
        return None
    parts = [x for x in n.split("/") if x not in ("", ".")]
    if not parts:
        return None
    for x in parts:
        if x == ".." or ":" in x or x != x.rstrip(" ."):
            return None
        if x.split(".")[0].lower() in _WIN_RESERVED:
            return None
        if any(ord(ch) < 32 for ch in x) or any(ch in '<>"|?*' for ch in x):
            return None
    return parts


def _is_link_entry(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def unzip(args: dict) -> str:
    a = args if isinstance(args, dict) else {}
    local = _local()
    raw_zip, raw_to = a.get("zip"), a.get("to")
    replace = a.get("replace") is True
    if not isinstance(raw_zip, str) or not raw_zip.strip():
        return "HATA: açılacak arşivin yolu verilmedi (zip)."
    if not isinstance(raw_to, str) or not raw_to.strip():
        return "HATA: hedef klasör verilmedi (to). Arşivin yanında yeni bir klasör istersen onu yaz."
    try:
        zp, dest = _resolve(raw_zip), _resolve(raw_to)
    except (OSError, ValueError) as exc:
        return f"HATA: yol çözülemedi ({exc})"
    if local._is_protected_path(zp):
        return "HATA: korumalı yol — arşivi açmadım."
    why = _guard(None, dest, read_only_src=False)
    if why:
        return f"HATA: {why}"
    if not zp.is_file():
        similar = local._similar_names(zp)
        hint = f" Aynı klasörde benzerleri: {', '.join(similar)}." if similar else ""
        return f"BULUNAMADI: arşiv yok ({zp}).{hint} Tahminle başka arşiv açmadım."
    if os.path.lexists(dest) and not dest.is_dir():
        return f"HATA: hedef bir klasör değil, aynı adda dosya var ({dest})."
    try:
        zf = zipfile.ZipFile(zp)
    except (OSError, zipfile.BadZipFile) as exc:
        return f"HATA: arşiv okunamadı ({exc})"
    rows: list[dict] = []
    written = 0
    written_bytes = 0
    replaced = 0
    with zf:
        infos = zf.infolist()
        declared = sum(i.file_size for i in infos if not i.is_dir())
        if len(infos) > _MAX_UNZIP_ENTRIES or declared > _MAX_UNZIP_BYTES:
            return (f"HATA: arşiv çok büyük ({len(infos)} girdi, {declared} B açılmış boyut); açmadım "
                    "(sıkıştırma bombası olabilir). Eray'a sor.")
        try:
            anchor = dest if dest.exists() else next(p for p in dest.parents if p.exists())
            free = shutil.disk_usage(anchor).free
        except (OSError, StopIteration):
            free = None
        if free is not None and declared > free:
            return f"HATA: yetmeyen yer: arşiv {declared} B açılacak, hedef sürücüde {free} B boş. Açmadım."
        made = not dest.exists()
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return f"HATA: hedef klasör açılamadı: {exc}"
        dest_real = os.path.realpath(dest)
        for info in infos:
            name = info.filename
            parts = _safe_parts(name)
            if parts is None:
                rows.append(_row(name, SKIP, "güvensiz ad (mutlak yol, '..', sürücü harfi, akış ya da aygıt adı) — "
                                             "hedefin dışına yazılabileceği için açmadım"))
                continue
            target = Path(dest_real).joinpath(*parts)
            # Resolve the NEAREST EXISTING ancestor (a pre-existing junction/symlink `j` in `j/new/x` must be caught
            # even though `new` does not exist yet; a dangling link counts as existing and resolves outside).
            anc = target.parent
            while not os.path.lexists(anc) and anc.parent != anc:
                anc = anc.parent
            real_parent = os.path.realpath(anc)
            if not _inside(target, dest_real) or not _inside(real_parent, dest_real):
                rows.append(_row(name, SKIP, "hedefin dışına çıkıyor (bağlantı/üst klasör) — açmadım"))
                continue
            if _is_link_entry(info):
                rows.append(_row(name, SKIP, "sembolik bağlantı girdisi — açmadım"))
                continue
            if local._is_protected_path(target, write_mode=True):
                rows.append(_row(name, SKIP, "korumalı ad (gizli anahtar/depo içi) — yazmadım"))
                continue
            if info.is_dir():
                try:
                    target.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    rows.append(_row(name, FAIL, f"klasör açılamadı: {exc}"))
                continue
            if info.flag_bits & 0x1:
                rows.append(_row(name, SKIP, "şifreli girdi — açılamaz"))
                continue
            if os.path.lexists(target):
                if target.is_dir():
                    rows.append(_row(name, SKIP, f"hedefte aynı adda klasör var ({target})"))
                    continue
                why = _make_room(target, replace)
                if why:
                    rows.append(_row(name, SKIP, why))
                    continue
                replaced += 1
            part = target.with_name(target.name + ".lucy-part")
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                n = 0
                with zf.open(info) as src, open(part, "wb") as dst:
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        n += len(chunk)
                        if n > info.file_size:            # the header lied about the size: stop writing
                            raise zipfile.BadZipFile("bildirilenden fazla veri")
                        dst.write(chunk)
                if n != info.file_size:
                    raise zipfile.BadZipFile("bildirilenden az veri")
                os.replace(part, target)
            except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                rows.append(_row(name, FAIL, f"açılamadı: {exc}"))
                continue
            if target.is_file() and target.stat().st_size == info.file_size:
                written += 1
                written_bytes += info.file_size
            else:
                rows.append(_row(name, UNVERIFIED, f"yazıldı ama diskte boyut tutmuyor ({target})"))
    problems = [r for r in rows if r["durum"] != OK]
    stamp_ok = written
    if not written and not problems:
        return f"HATA: arşiv boş ({zp})."
    if not problems:
        head = f"AÇILDI (doğrulandı): {stamp_ok} dosya, {written_bytes} B → {dest}" + (" (klasör açıldı)" if made else "")
    elif written:
        head = (f"KISMEN: {written} dosya açıldı ve boyutu kontrol edildi → {dest}; {len(problems)} girdi "
                "atlandı/yapılamadı")
    else:
        head = f"ATLANDI: hiçbir dosya açılmadı ({len(problems)} girdi atlandı/yapılamadı) → {dest}"
    lines = [head]
    for r in problems[:_MAX_REPORT_ROWS]:
        tag = {SKIP: "ATLANDI", FAIL: "HATA", UNVERIFIED: "DOĞRULANAMADI"}[r["durum"]]
        lines.append(f"- {r['ad']}: {tag} — {r['not']}")
    if len(problems) > _MAX_REPORT_ROWS:
        lines.append(f"... ve {len(problems) - _MAX_REPORT_ROWS} girdi daha")
    if replaced:
        lines.append(f"{replaced} eski dosya Geri Dönüşüm Kutusu'na alındı: restore_file(name=...) ile geri gelir.")
    return "\n".join(lines)
