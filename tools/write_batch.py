"""One-call batch writer: a single folder plus independent, never-overwriting text files.

The public ``write_files`` reuses ``tools.local``'s path resolution, protected-path guard and read-back
verifier, so a batch cannot reach anything ``write_file`` protects and never claims success without reading the
bytes back. It differs from ``write_file`` on purpose: existing targets are refused (no overwrite mode), only one
leaf folder is ever created, and every item has its own verified result. Writes run sequentially, once each,
with ``O_EXCL`` semantics; a failed item is never retried and never hides the successful ones.
"""
from __future__ import annotations

import os
from pathlib import Path

OK = "ok"
SKIP = "skip"
FAIL = "fail"
UNVERIFIED = "unverified"

_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
})


def _local():
    from tools import local

    return local


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _is_link_like(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    attrs = int(getattr(st, "st_file_attributes", 0) or 0)
    tag = int(getattr(st, "st_reparse_tag", 0) or 0)
    return bool(attrs & 0x400) or bool(tag & 0x20000000) or os.path.islink(path)


def _link_in_path(path: Path, stop: Path | None = None) -> bool:
    """True when ``path`` or an ancestor before ``stop`` is a symlink/junction (lexical walk, no resolution)."""
    cur = Path(os.path.abspath(str(path)))
    stop_norm = _norm(stop) if stop is not None else None
    while True:
        if stop_norm is not None and _norm(cur) == stop_norm:
            return False
        if _is_link_like(cur):
            return True
        parent = cur.parent
        if parent == cur:
            return False
        cur = parent


def _bad_name_reason(name: str) -> str | None:
    if not name or name in (".", ".."):
        return "dosya adı boş ya da '.'/'..' olamaz"
    if name != name.strip():
        return "dosya adının başında/sonunda boşluk olamaz"
    if len(name) > 255:
        return "dosya adı 255 karakterden uzun"
    if any(ord(ch) < 32 or ch in '<>:"/\\|?*' for ch in name):
        return "dosya adında Windows'ta yasak karakter var"
    if name.endswith((".", " ")):
        return "dosya adı nokta ya da boşlukla bitemez"
    if name.split(".", 1)[0].rstrip(" .").upper() in _RESERVED_NAMES:
        return "Windows aygıt adı dosya adı olarak kullanılamaz"
    return None


def _folder_raw_is_link(local, raw: str) -> bool:
    """Check the caller's spelling before ``_resolve_path`` follows a folder link/junction."""
    s = raw.strip()
    low = s.lower().replace("\\", "/")
    anchor = None
    for prefix, key in (
        ("desktop/", "desktop"),
        ("masaüstü/", "desktop"),
        ("masaustu/", "desktop"),
        ("masa üstü/", "desktop"),
        ("documents/", "documents"),
        ("belgeler/", "documents"),
        ("downloads/", "downloads"),
        ("indirilenler/", "downloads"),
    ):
        if low == prefix[:-1] or low.startswith(prefix):
            rest = s[len(prefix[:-1]):].lstrip("/\\")
            if not rest:
                return False
            from tools.known_folders import known_folder

            anchor = known_folder(key)
            break
    try:
        p = local._expand_path(s)
    except (OSError, ValueError, RuntimeError):
        return False
    return _link_in_path(p, anchor)


def _lexical_path_reason(raw: str) -> str | None:
    if not raw or raw != raw.strip():
        return "yol boş olamaz ya da başında/sonunda boşluk olamaz"
    if any(ord(ch) < 32 for ch in raw):
        return "yolda kontrol karakteri var"
    parts = raw.replace("\\", "/").split("/")
    if any(part in (".", "..") for part in parts):
        return "yolda '.' ya da '..' bileşeni var (klasör dışına çıkılamaz)"
    last = parts[-1] if parts else ""
    if not last:
        return "yol bir dosya adıyla bitmeli"
    return _bad_name_reason(last)


def _unpack(files, folder):
    """Accept ``write_files({...})`` (registry/file-hands style) and direct ``write_files(files, folder)``."""
    if isinstance(files, dict):
        payload = files
        if folder is None:
            folder = payload.get("folder")
        files = payload.get("files")
    elif isinstance(files, str) and isinstance(folder, (list, tuple)):
        files, folder = folder, files
    return files, folder


def _rows_for(items, folder_path: Path, folder_given: bool) -> tuple[list[dict], list[dict]]:
    """Validate every item before touching the disk. Returns (rows in input order, writable candidates)."""
    local = _local()
    rows: list[dict] = []
    candidates: list[dict] = []
    for i, item in enumerate(items, 1):
        row = {"ad": f"dosya[{i}]", "durum": SKIP, "mesaj": "", "hedef": None, "icerik": None, "index": i}
        rows.append(row)
        if not isinstance(item, dict):
            row.update(durum=FAIL, mesaj="öğe {path, content} olan bir nesne olmalı")
            continue
        raw = item.get("path")
        content = item.get("content")
        if not isinstance(raw, str):
            row.update(durum=FAIL, mesaj="path metin olmalı")
            continue
        row["ad"] = raw
        if not isinstance(content, str):
            row.update(durum=FAIL, mesaj="content metin olmalı")
            continue
        if "\x00" in content:
            row.update(durum=FAIL, mesaj="içerik NUL içeriyor; bu araç yalnız metin yazar")
            continue
        try:
            content.encode("utf-8")
        except UnicodeError as exc:
            row.update(durum=FAIL, mesaj=f"içerik UTF-8'e kodlanamıyor ({exc})")
            continue

        lex = _lexical_path_reason(raw)
        if lex:
            row.update(durum=FAIL if raw != raw.strip() or not raw else SKIP, mesaj=lex)
            continue
        try:
            if folder_given:
                assert folder_path is not None
                if any(ch in raw for ch in ("/", "\\", ":")):
                    target = local._resolve_path(raw)
                    if _norm(target.parent) != _norm(folder_path):
                        row.update(durum=SKIP, mesaj=f"hedef istenen klasörün doğrudan altında değil ({folder_path})")
                        continue
                    reason = _bad_name_reason(target.name)
                    if reason:
                        row.update(durum=SKIP, mesaj=reason)
                        continue
                else:
                    target = folder_path / raw
            else:
                target = local._resolve_path(raw)
        except (OSError, ValueError, RuntimeError) as exc:
            row.update(durum=FAIL, mesaj=f"yol çözülemedi ({exc})")
            continue

        if folder_given and target.parent != folder_path and _norm(target.parent) != _norm(folder_path):
            row.update(durum=SKIP, mesaj=f"hedef istenen klasörün doğrudan altında değil ({folder_path})")
            continue
        row["hedef"] = target
        row["icerik"] = content
        candidates.append(row)

    # Duplicate spelling / case variants: every occurrence is refused, so no duplicate ever writes or overwrites.
    counts: dict[str, int] = {}
    for row in candidates:
        key = _norm(row["hedef"])
        counts[key] = counts.get(key, 0) + 1
    writable: list[dict] = []
    for row in rows:
        if row["durum"] in (FAIL, UNVERIFIED) or row["hedef"] is None:
            continue
        target: Path = row["hedef"]
        if counts.get(_norm(target), 0) > 1:
            row.update(durum=SKIP, mesaj="aynı hedef çağrıda birden fazla kez verilmiş — hiç yazılmadı")
            continue
        if local._is_protected_path(target, write_mode=True):
            row.update(durum=SKIP, mesaj="korumalı yol (gizli anahtar/veritabanı/depo içi/sistem klasörü) — yazmadım")
            continue
        if target.suffix.lower() in local.WRITE_BLOCKED_SUFFIXES:
            row.update(durum=SKIP, mesaj="bu uzantıya doğrudan yazma güvenlik nedeniyle kapalı")
            continue
        if os.path.lexists(target):
            what = "klasör" if target.is_dir() else "dosya/bağlantı"
            row.update(durum=SKIP, mesaj=f"hedefte zaten bir {what} var ({target}) — üzerine yazmadım")
            continue
        writable.append(row)
    return rows, writable


def _report(rows: list[dict], folder_path: Path | None, created: bool, preflight_error: str | None = None) -> str:
    if preflight_error:
        return preflight_error
    if not rows:
        return "HATA: yapılacak dosya verilmedi."
    ok = [r for r in rows if r["durum"] == OK]
    skip = [r for r in rows if r["durum"] == SKIP]
    fail = [r for r in rows if r["durum"] == FAIL]
    unv = [r for r in rows if r["durum"] == UNVERIFIED]
    folder_note = f"klasör: '{folder_path}'" if folder_path is not None else "klasör yok"
    if created and folder_path is not None:
        folder_note += " (oluşturuldu)"
    if len(ok) == len(rows):
        head = f"Başarılı (doğrulandı): {len(ok)} dosya yazıldı; {folder_note}."
    elif ok:
        parts = [f"{len(ok)} dosya yazıldı (doğrulandı)"]
        if skip:
            parts.append(f"{len(skip)} atlandı")
        if fail:
            parts.append(f"{len(fail)} yapılamadı")
        if unv:
            parts.append(f"{len(unv)} doğrulanamadı")
        head = "KISMEN: " + ", ".join(parts) + f"; {folder_note}."
    elif unv:
        head = (f"DOĞRULANAMADI: {len(unv)} dosya için diskteki sonuç okunamadı"
                + (f"; {len(skip)} atlandı, {len(fail)} yapılamadı" if skip or fail else "") + f"; {folder_note}.")
    elif fail:
        head = (f"HATA: hiçbir dosya yazılamadı ({len(fail)} hata"
                + (f", {len(skip)} atlandı" if skip else "") + f"); {folder_note}.")
    else:
        head = f"ATLANDI: hiçbir dosya yazılmadı ({len(skip)} atlandı); {folder_note}."
    lines = [head]
    for r in rows:
        label = str(r["hedef"]) if r["hedef"] is not None else str(r["ad"])
        if r["durum"] == OK:
            lines.append(f"- '{label}': yazıldı (doğrulandı, {len(r['icerik'])} karakter)")
        else:
            tag = {SKIP: "ATLANDI", FAIL: "HATA", UNVERIFIED: "DOĞRULANAMADI"}[r["durum"]]
            lines.append(f"- '{label}': {tag} — {r['mesaj']}")
    return "\n".join(lines)


def write_files(files=None, folder=None) -> str:
    """Create one folder (if needed) and distinct, never-overwriting UTF-8 text files inside it.

    Canonical schema shape: ``{"folder": "Desktop/notlar", "files": [{"path": "a.txt", "content": "..."}]}``.
    Call either ``write_files({"folder": ..., "files": [...]})`` or ``write_files(files=[...], folder=...)``
    (``files=...`` alone infers the one shared parent folder). With ``folder``, each ``path`` is a bare file name
    directly inside that folder, or a path that resolves to a direct child of it; subfolders and traversal are
    refused. Existing targets are never overwritten, and every item is validated with the same protected-path,
    blocked-extension and read-back checks as ``write_file``. Writes are sequential, each attempted once, and each
    returns its own verified success or error line; partial failures keep the successful files and report honestly.
    """
    local = _local()
    files, folder = _unpack(files, folder)
    if not isinstance(files, (list, tuple)) or not files:
        return "HATA: files boş olmayan bir liste olmalı: [{path, content}, ...]"
    if folder is not None and not isinstance(folder, str):
        return "HATA: folder bir metin (klasör yolu) olmalı."
    folder_raw = folder if isinstance(folder, str) and folder.strip() else ""
    folder_given = bool(folder_raw)
    folder_path: Path | None = None
    created = False
    if folder_given:
        if _folder_raw_is_link(local, folder_raw):
            return f"HATA: klasör hedefi bir bağlantı (symlink/junction) olamaz: '{folder_raw}'"
        try:
            folder_path = local._resolve_path(folder_raw)
        except (OSError, ValueError, RuntimeError) as exc:
            return f"HATA: klasör yolu çözülemedi: '{folder_raw}' ({exc})"
        if local._is_protected_path(folder_path, write_mode=True):
            return "HATA: Güvenlik nedeniyle korumalı klasörlere yazılamaz."
        if folder_path.parent == folder_path:
            return f"HATA: sürücü kökü bir klasör hedefi olamaz: '{folder_path}'"
        exists = os.path.lexists(folder_path)
        if exists:
            if _is_link_like(folder_path) or not folder_path.is_dir():
                return f"HATA: klasör hedefi zaten var ama normal bir klasör değil: '{folder_path}'"
        else:
            bad_folder = _bad_name_reason(folder_path.name)
            if bad_folder:
                return f"HATA: klasör adı geçersiz: '{folder_path.name}' ({bad_folder})"
            if not folder_path.parent.is_dir():
                return (f"HATA: üst klasör yok: '{folder_path.parent}'. Tek çağrıda yalnız istenen klasör açılır; "
                        "önce üst klasörü oluşturun.")

    rows, writable = _rows_for(files, folder_path, folder_given)  # type: ignore[arg-type]
    if not folder_given:
        parents = {_norm(r["hedef"].parent) for r in rows if r["hedef"] is not None}
        if len(parents) > 1:
            return "HATA: dosyalar tek bir klasörde olmalı; birden fazla hedef klasör var, folder alanını verin."
        if parents:
            sample = next(r["hedef"] for r in rows if r["hedef"] is not None)
            folder_path = sample.parent
            if local._is_protected_path(folder_path, write_mode=True):
                return "HATA: Güvenlik nedeniyle korumalı klasörlere yazılamaz."
            if folder_path.parent == folder_path:
                return f"HATA: sürücü kökü bir klasör hedefi olamaz: '{folder_path}'"
            exists = os.path.lexists(folder_path)
            if exists:
                if _is_link_like(folder_path) or not folder_path.is_dir():
                    return f"HATA: klasör hedefi zaten var ama normal bir klasör değil: '{folder_path}'"
            else:
                bad_folder = _bad_name_reason(folder_path.name)
                if bad_folder:
                    return f"HATA: klasör adı geçersiz: '{folder_path.name}' ({bad_folder})"
                if not folder_path.parent.is_dir():
                    return (f"HATA: üst klasör yok: '{folder_path.parent}'. Tek çağrıda yalnız istenen klasör açılır.")
            # The single shared parent set above already guarantees every candidate is a direct child of it.
    if folder_path is None:
        return _report(rows, None, False)
    if not writable:
        return _report(rows, folder_path if created or os.path.lexists(folder_path) else None, created)

    # Only now touch the disk: create the single leaf folder if it does not exist yet.
    if not os.path.lexists(folder_path):
        try:
            folder_path.mkdir(exist_ok=False)
            created = True
        except FileExistsError:
            if _is_link_like(folder_path) or not folder_path.is_dir():
                for row in writable:
                    row.update(durum=FAIL, mesaj="klasör açılamadı: hedef arada normal olmayan bir klasörle değişti")
                return _report(rows, folder_path, False)
        except OSError as exc:
            for row in writable:
                row.update(durum=FAIL, mesaj=f"klasör açılamadı ({exc})")
            return _report(rows, folder_path, False)
    if _is_link_like(folder_path) or not folder_path.is_dir():
        for row in writable:
            row.update(durum=FAIL, mesaj="klasör hedefi normal bir klasör değil")
        return _report(rows, folder_path, created)

    for row in writable:
        target: Path = row["hedef"]
        content: str = row["icerik"]
        if local._is_protected_path(target, write_mode=True):
            row.update(durum=SKIP, mesaj="korumalı yol (gizli anahtar/veritabanı/depo içi/sistem klasörü) — yazmadım")
            continue
        if target.suffix.lower() in local.WRITE_BLOCKED_SUFFIXES:
            row.update(durum=SKIP, mesaj="bu uzantıya doğrudan yazma güvenlik nedeniyle kapalı")
            continue
        if _norm(target.parent) != _norm(folder_path):
            row.update(durum=SKIP, mesaj="hedef tek klasörün doğrudan altında değil — yazmadım")
            continue
        if _is_link_like(folder_path) or not folder_path.is_dir():
            row.update(durum=FAIL, mesaj="klasör hedefi artık normal bir klasör değil")
            continue
        if os.path.lexists(target):
            row.update(durum=SKIP, mesaj=f"hedefte zaten bir öğe var ({target}) — üzerine yazmadım")
            continue
        try:
            if local._dispatch_refusal("write_files"):
                row.update(durum=FAIL, mesaj="talimat değişti, yazılmadı")
                continue
            handle = open(target, "x", encoding="utf-8")
        except FileExistsError:
            row.update(durum=SKIP, mesaj=f"hedefte zaten bir öğe var ({target}) — üzerine yazmadım")
            continue
        except (OSError, ValueError) as exc:
            row.update(durum=FAIL, mesaj=f"yazma hatası ({exc})")
            continue
        try:
            with handle:
                handle.write(local._to_lf(content))
        except (OSError, ValueError) as exc:
            # Only the file this call just created may be rolled back; never unlink a path that
            # appeared concurrently or was swapped for a link.
            cleanup_error = None
            if os.path.lexists(target):
                try:
                    if _is_link_like(target) or not target.is_file():
                        cleanup_error = "hedef artık normal dosya değil"
                    else:
                        target.unlink()
                except OSError as unlink_exc:
                    cleanup_error = unlink_exc
            detail = f"; yarım dosya silinemedi ({cleanup_error})" if cleanup_error else ""
            row.update(durum=FAIL, mesaj=f"yazma hatası ({exc}){detail}")
            continue
        if local._written(target, content):
            row.update(durum=OK, mesaj=f"yazıldı (doğrulandı, {len(content)} karakter)")
        else:
            reason = "geri okunan içerik eşleşmiyor" if os.path.lexists(target) else "hedef geri okunamadı (artık yerinde değil)"
            row.update(durum=UNVERIFIED, mesaj=f"yazıldı ama {reason}. 'Yazdım' deme.")
    return _report(rows, folder_path, created)
