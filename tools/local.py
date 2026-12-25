import ctypes
from core.jarvis_log import swallowed as _swallowed
import os
import sys
import time
import re
import stat
import subprocess
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent

BLOCKED_NAME_PARTS = (".env", "jarvis.db", "id_rsa", "id_ed25519", "api_token")
BLOCKED_DIR_PARTS = {".git", ".venv", "__pycache__", "backups"}
WRITE_BLOCKED_SUFFIXES = (".exe", ".dll", ".sys", ".bat", ".cmd")

# Tarayıcı adı -> kurulum yolları (ilk bulunan kullanılır). Opera'nın sistem varsayılanı
# olmasına rağmen Jarvis'in Edge açması Playwright kanalından kaynaklanıyordu; burada
# doğrudan exe ile açıyoruz ki kullanıcının alışkanlığı korunsun.
BROWSERS = {
    "opera-gx": (
        ("LOCALAPPDATA", r"Programs\Opera GX\opera.exe"),
        ("PROGRAMFILES", r"Opera GX\opera.exe"),
        ("PROGRAMFILES(X86)", r"Opera GX\opera.exe"),
    ),
    "opera": (
        ("LOCALAPPDATA", r"Programs\Opera\opera.exe"),
        ("PROGRAMFILES", r"Opera\opera.exe"),
        ("PROGRAMFILES(X86)", r"Opera\opera.exe"),
        # Düz "Opera" kurulu değilse GX'e düş (kullanıcıda yalnız Opera GX var).
        ("LOCALAPPDATA", r"Programs\Opera GX\opera.exe"),
        ("PROGRAMFILES", r"Opera GX\opera.exe"),
    ),
    "edge": (
        ("PROGRAMFILES(X86)", r"Microsoft\Edge\Application\msedge.exe"),
        ("PROGRAMFILES", r"Microsoft\Edge\Application\msedge.exe"),
    ),
    "chrome": (
        ("PROGRAMFILES", r"Google\Chrome\Application\chrome.exe"),
        ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"),
    ),
    "firefox": (
        ("PROGRAMFILES", r"Mozilla Firefox\firefox.exe"),
        ("PROGRAMFILES(X86)", r"Mozilla Firefox\firefox.exe"),
    ),
}


def browser_exe(name: str) -> str:
    """Tarayıcının gerçek exe yolunu döndürür (yoksa "")."""
    key = (name or "").strip().lower()
    for env_name, rel in BROWSERS.get(key, ()):
        root = os.getenv(env_name) or os.getenv("PROGRAMFILES")
        if not root:
            continue
        path = Path(root) / rel
        if path.exists():
            return str(path)
    return ""

READONLY_PS_PREFIXES = (
    "get-date", "get-location", "pwd", "get-childitem", "dir", "ls",
    "get-process", "ps", "get-service", "whoami", "hostname",
    "ipconfig", "systeminfo", "get-clipboard", "test-path",
    "get-content", "gc", "cat", "type", "select-string",
    "where-object", "select-object", "sort-object", "measure-object",
    "format-table", "format-list",
)

DANGEROUS_PS_TOKENS = (
    ";", "&&", "||", ">", ">>", "`", "$(", "remove-", "del ", "erase ",
    "rm ", "rmdir", "set-content", "out-file", "add-content", "new-item",
    "rename-item", "move-item", "copy-item", "stop-process", "kill ",
    "stop-service", "restart-", "shutdown", "format-volume", "format-disk", "invoke-expression",
    # Metot çağrısı / .NET tipi / splat / çağrı operatörü: `$_.Delete()`, `[IO.File]::...`, `& x.exe`
    "(", "[", "@", "&",
    "iex", "invoke-webrequest", "iwr", "curl ", "wget ", "start-process",
    "reg ", "set-item", "clear-content",
)


def _norm_mixed(text: str) -> str:
    if not text:
        return ""
    return text.lower() + " " + text.replace("İ", "i").replace("I", "ı").casefold()


def _expand_path(raw_path: str) -> Path:
    """Expand a user path spelling (known-folder alias, env vars, ~, repo-relative) without following links."""
    raw = (raw_path or ".").strip()
    low = raw.lower().replace("\\", "/")
    # Gerçek bilinen klasörler (OneDrive yönlendirmesi dahil). Eskiden Path.home()/"Desktop" kullanılıyordu →
    # Eray'ın masaüstü OneDrive'dayken Lucy yanlış klasöre bakıp "dosya yok" diyordu (canlı test 2026-11-18).
    from tools.known_folders import known_folder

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
            rest = raw[len(prefix[:-1]):].lstrip("/\\")
            root = known_folder(key)
            return root / rest if rest else root

    expanded = os.path.expandvars(os.path.expanduser(raw))
    p = Path(expanded)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p


def _resolve_path(raw_path: str) -> Path:
    from tools.known_folders import remap_legacy

    return remap_legacy(_expand_path(raw_path).resolve())


def _is_protected_path(path: Path, write_mode: bool = False) -> bool:
    """Secrets (`.env`, memory DB, keys, API token) and repo internals: protected for reads AND writes. System
    folders (`C:\\Windows`, Program Files) only for writes: Lucy reads anywhere (spec S5.4 K3; T6/D9). This is the
    tool's own second guard (also on the task-engine path); the T4 shield and `red_line` decide first."""
    low = _norm_mixed(str(path))
    if any(part in low for part in BLOCKED_NAME_PARTS):
        return True
    try:   # 6l: the RESOLVED file (a link, a short name, another spelling of the token file / `.env`), not only its name
        from core import secret_guard

        if secret_guard.is_secret_path(str(path)):
            return True
    except ImportError:
        pass
    if any(p.lower() in BLOCKED_DIR_PARTS for p in path.parts):
        return True
    if write_mode and any(s in low for s in ("c:\\windows", "c:/windows", "\\program files", "/program files")):
        return True
    return False


def list_dir(path: str = ".", max_items: int = 120) -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target):
            return "HATA: Bu dizine güvenlik nedeniyle erişilemiyor."
        if not target.exists():
            return f"HATA: Yol bulunamadı: {target}"
        if not target.is_dir():
            return f"HATA: Bu bir klasör değil: {target}"

        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold()))
        lines = [f"[KLASÖR: {target}]"]
        shown = 0
        for item in entries:
            if item.name in {".git", ".venv", "__pycache__"} or item.name.startswith(".env"):
                continue
            tag = "[DIR]" if item.is_dir() else f"[{item.stat().st_size} B]"
            lines.append(f"- {item.name} {tag}")
            shown += 1
            if shown >= max_items:
                lines.append(f"... (toplam {len(entries)} öğeden ilk {max_items} gösterildi)")
                break
        return "\n".join(lines) if shown else f"[KLASÖR BOŞ: {target}]"
    except Exception as exc:
        return f"KLASÖR OKUMA HATASI: {exc}"


def _similar_names(target: Path, n: int = 4) -> list[str]:
    """Bulunamayan dosya için aynı klasörde benzer adlar (Lucy tahminle değil, sorarak ilerlesin)."""
    import difflib

    parent = target.parent
    if not parent.is_dir():
        return []
    names = [p.name for p in parent.iterdir() if not p.name.startswith(".")]
    want = target.name.casefold()
    close = difflib.get_close_matches(want, [x.casefold() for x in names], n=n, cutoff=0.45)
    by_fold = {x.casefold(): x for x in names}
    stem = target.stem.casefold()
    extra = [x for x in names if stem and stem in x.casefold()]
    out = [by_fold[c] for c in close] + [x for x in extra if x.casefold() not in close]
    return out[:n]


_RESTORE_PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$want = $env:LUCY_RESTORE_NAME
$sh = New-Object -ComObject Shell.Application
$rb = $sh.Namespace(10)
$all = @($rb.Items())
$hits = @()
foreach ($it in $all) {
  $name = $rb.GetDetailsOf($it, 0)
  $orig = $rb.GetDetailsOf($it, 1)
  $ext = [System.IO.Path]::GetExtension($it.Path)
  $full = if ($ext -and -not $name.ToLower().EndsWith($ext.ToLower())) { $name + $ext } else { $name }
  if ($full -like "*$want*" -or $name -like "*$want*") { $hits += [pscustomobject]@{name=$full; orig=$orig; item=$it} }
}
$exact = @($hits | Where-Object { $_.name -ieq $want })
if ($exact.Count -eq 1) { $hits = $exact }
if ($hits.Count -eq 0) {
  Write-Output ("YOK::" + (($all | Select-Object -First 12 | ForEach-Object { $rb.GetDetailsOf($_, 0) }) -join ' | '))
  exit 0
}
if ($hits.Count -gt 1) {
  Write-Output ("COK::" + (($hits | Select-Object -First 8 | ForEach-Object { $_.name + ' (' + $_.orig + ')' }) -join ' | '))
  exit 0
}
$h = $hits[0]
$dest = $sh.Namespace($h.orig)
if ($null -eq $dest) { Write-Output ("HEDEF::" + $h.orig); exit 0 }
$dest.MoveHere($h.item, 16)
$path = Join-Path $h.orig $h.name
for ($i = 0; $i -lt 20 -and -not (Test-Path -LiteralPath $path); $i++) { Start-Sleep -Milliseconds 150 }
Write-Output ("TAMAM::" + $path + "::" + (Test-Path -LiteralPath $path))
"""


def _bin_roots() -> list[Path]:
    """`X:\\$Recycle.Bin` of every fixed drive (the Shell's bin namespace is the union of these)."""
    roots: list[Path] = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if mask & (1 << i):
                drive = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(drive) == 3:   # DRIVE_FIXED
                    roots.append(Path(drive) / "$Recycle.Bin")
    except (OSError, AttributeError):
        pass
    return roots


def _bin_entries(roots) -> list | None:
    """All `$I` metadata entries (DirEntry) of the readable bin folders; None when no folder is readable.
    Listing is cheap (names + mtimes come with the directory scan); reading each record is what costs."""
    out, readable = [], False
    for root in roots:
        try:
            sids = [e.path for e in os.scandir(root) if e.is_dir()]
        except OSError:
            continue
        for sid in sids:
            try:
                entries = list(os.scandir(sid))
            except OSError:
                continue            # other users' folders are not accessible
            readable = True
            out.extend(e for e in entries if e.name.upper().startswith("$I"))
    return out if readable else None


def _bin_read(entries, deadline: float, cache: dict) -> bool:
    """Read the `$I` records of `entries` in parallel (small-file reads are latency bound: antivirus) into `cache`
    {path: (original path, $R path, mtime)}. Returns False when the deadline cut the work short."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [e for e in entries if e.path not in cache]
    complete = True

    def one(e):
        nonlocal complete
        if time.time() > deadline:
            complete = False
            return
        try:
            orig = _recycle_record_path(Path(e.path).read_bytes())
            rpath = os.path.join(os.path.dirname(e.path), "$R" + e.name[2:])
            cache[e.path] = (orig, rpath, e.stat().st_mtime) if orig and os.path.lexists(rpath) else None
        except OSError:
            cache[e.path] = None

    if todo:
        with ThreadPoolExecutor(max_workers=24) as pool:
            list(pool.map(one, todo))
    return complete


def _bin_find(want: str, roots=None, budget: float = 30.0):
    """Find bin items whose original name contains `want` (case-insensitive) WITHOUT walking the whole bin through
    the Shell COM namespace (that took ~200 s on a 40k-item bin). A `$R<id><.ext>` item keeps the original extension,
    so a wanted name that ends in an extension first reads only the `$I` records with a matching extension; the
    rest of the bin is read only when that finds nothing. Returns (hits, all_names_sample, complete) with hits
    = [(name, original dir, $R path, $I path, mtime)], or None when the bin cannot be read at all."""
    entries = _bin_entries(roots if roots is not None else _bin_roots())
    if entries is None:
        return None
    deadline, cache = time.time() + budget, {}
    low = want.casefold()
    m = re.search(r"\.([A-Za-z0-9_~-]{1,12})$", want)
    complete, passes = True, []
    if m:
        tail = m.group(1).casefold()
        passes.append([e for e in entries if "." in e.name and e.name.rpartition(".")[2].casefold().startswith(tail)])
    passes.append(entries)
    hits = []
    for batch in passes:
        complete = _bin_read(batch, deadline, cache) and complete
        hits = []
        for e in batch:
            rec = cache.get(e.path)
            if not rec:
                continue
            orig, rpath, mt = rec
            name = os.path.basename(orig)
            if low in name.casefold():
                hits.append((name, os.path.dirname(orig), rpath, e.path, mt))
        if hits:
            break
    sample = sorted((r for r in cache.values() if r), key=lambda r: -r[2])[:12]
    return hits, [os.path.basename(r[0]) for r in sample], complete


def restore_file(name: str, _roots=None) -> str:
    """Geri Dönüşüm Kutusu'ndaki öğeyi ÖZGÜN yerine geri getirir (geri alınabilir → R1, onaysız) ve doğrular.

    Canlı test 3b (2026-11-19): "geri getirir misin" için araç yoktu; Lucy PowerShell COM komutu yazdı, onay sorusu
    komutu okudu, iki kez onay istedi. Ad (yol değil) ile çalışır; birden fazla eşleşmede tahmin etmez, sorar.
    2026-12-05: gerçek kutuda (40 bin öğe) Shell COM taraması ~200 sn sürüp zaman aşımına düşüyordu; artık `$I`
    kayıtlarından aranır (`_bin_find`), kutu okunamıyorsa eski COM yolu yedek kalır.
    """
    if sys.platform != "win32":
        return "HATA: Geri Dönüşüm Kutusu yalnız Windows'ta."
    given = str(name or "").strip().strip('"')
    parts = re.split(r"[\\/]", given)
    want = parts[-1]
    if not want:
        return "HATA: geri getirilecek öğenin adını ver (ör. 'api.txt')."
    found = _bin_find(want, _roots)
    if found is None:
        return _restore_via_shell(want)
    hits, sample, complete = found
    if len(parts) > 1:   # a directory was given: prefer the deleted copies that lived there
        there = [h for h in hits if os.path.normcase(h[1]) == os.path.normcase(os.path.dirname(given))]
        hits = there or hits
    exact = [h for h in hits if h[0].casefold() == want.casefold()]
    if len(exact) == 1:
        hits = exact
    if not hits:
        if not complete:
            return "ZAMAN AŞIMI: Geri Dönüşüm Kutusu 30 sn içinde taranamadı; yeniden dene."
        return (f"BULUNAMADI: Geri Dönüşüm Kutusu'nda '{want}' yok. İçindekilerden bazıları: "
                f"{' | '.join(sample) or '(boş)'}. Tahminle başka öğe getirme; Eray'a sor.")
    if len(hits) > 1:
        shown = " | ".join(f"{h[0]} ({h[1]})" for h in sorted(hits, key=lambda h: -h[4])[:8])
        return f"DOĞRULANAMADI: '{want}' ile birden fazla öğe eşleşti: {shown}. Hangisi olduğunu Eray'a sor."
    hname, hdir, rpath, ipath, _ = hits[0]
    if not os.path.isdir(hdir):
        return f"HATA: öğenin özgün klasörü artık yok ({hdir}); nereye konacağını Eray'a sor."
    dest = os.path.join(hdir, hname)
    if os.path.lexists(dest):
        return f"DOĞRULANAMADI: {dest} yerinde zaten başka bir öğe var; üzerine yazmadım. Eray'a sor."
    try:
        os.rename(rpath, dest)          # same drive: the bin lives on the item's own volume
    except OSError as exc:
        return f"GERİ GETİRME HATASI: {exc}"
    try:
        os.remove(ipath)                # the bin forgets the item (what the Shell does after a restore)
    except OSError:
        _swallowed("restore_file: $I kaydı silinemedi")
    if os.path.lexists(dest) and not os.path.lexists(rpath):
        return f"GERİ GETİRİLDİ (doğrulandı): {dest}"
    return f"DOĞRULANAMADI: {dest} yerinde görünmüyor. 'Geri getirdim' deme."


def _restore_via_shell(want: str) -> str:
    """Old path (Shell COM enumeration): only when no `$Recycle.Bin` folder can be read directly."""
    env = dict(os.environ, LUCY_RESTORE_NAME=want)   # ad komut metnine gömülmez (enjeksiyon yok)
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", _RESTORE_PS], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=40, env=env)
    except subprocess.TimeoutExpired:
        return "ZAMAN AŞIMI: geri getirme 40 sn içinde bitmedi."
    except OSError as exc:
        return f"GERİ GETİRME HATASI: {exc}"
    line = next((ln for ln in reversed((res.stdout or "").splitlines()) if "::" in ln), "")
    kind, _, rest = line.partition("::")
    if kind == "YOK":
        return (f"BULUNAMADI: Geri Dönüşüm Kutusu'nda '{want}' yok. İçindekilerden bazıları: {rest or '(boş)'}. "
                "Tahminle başka öğe getirme; Eray'a sor.")
    if kind == "COK":
        return f"DOĞRULANAMADI: '{want}' ile birden fazla öğe eşleşti: {rest}. Hangisi olduğunu Eray'a sor."
    if kind == "HEDEF":
        return f"HATA: öğenin özgün klasörü artık yok ({rest}); nereye konacağını Eray'a sor."
    if kind == "TAMAM":
        path, _, ok = rest.rpartition("::")
        if ok.strip().lower() == "true":
            return f"GERİ GETİRİLDİ (doğrulandı): {path}"
        return f"DOĞRULANAMADI: {path} yerinde görünmüyor. 'Geri getirdim' deme."
    err = (res.stderr or "").strip().splitlines()[:1]
    return f"GERİ GETİRME HATASI: {err[0] if err else 'beklenmeyen çıktı'}"


def _recycle_record_path(data: bytes) -> str:
    """Geri Dönüşüm Kutusu `$I` kaydındaki özgün yol (sürüm 2: Windows 10/11; sürüm 1: Vista/7). Biçim işi."""
    if len(data) < 28:
        return ""
    if int.from_bytes(data[:8], "little") == 2:
        n = int.from_bytes(data[24:28], "little")
        raw = data[28:28 + 2 * n]
    else:
        raw = data[24:24 + 520]
    return raw.decode("utf-16-le", errors="replace").split("\x00")[0]


def _recycled(target: Path, since: float, bin_root: Path | None = None) -> bool | None:
    """Silinen yol bu silmeden beri Geri Dönüşüm Kutusu'na girdi mi? True/False; kutu okunamazsa None.

    Yalnız `since`'ten sonra yazılmış `$I` kayıtları okunur (birkaç dosya; tüm kutu taranmaz). Kutu sürücünün
    kökündedir (`X:\\$Recycle.Bin\\<SID>`); başka kullanıcıların klasörü erişilemez, atlanır."""
    root = Path(bin_root) if bin_root is not None else Path(target.anchor or "C:\\") / "$Recycle.Bin"
    want = os.path.normcase(str(target))
    try:
        sids = [e.path for e in os.scandir(root) if e.is_dir()]
    except OSError:
        return None
    readable = False
    for sid in sids:
        try:
            entries = list(os.scandir(sid))
        except OSError:
            continue
        readable = True
        for e in entries:
            if not e.name.upper().startswith("$I"):
                continue
            try:
                if e.stat().st_mtime < since - 5:   # dosya sistemi zaman çözünürlüğü payı (mühendislik)
                    continue
                if os.path.normcase(_recycle_record_path(Path(e.path).read_bytes())) == want:
                    return True
            except OSError:
                continue
    return False if readable else None


def delete_file(path: str) -> str:
    """Dosya/klasörü GERİ DÖNÜŞÜM KUTUSU'na taşır (geri alınabilir → R1, ADR-036) ve doğrular.

    Kalıcı silme bu araçla yapılmaz (`run_powershell Remove-Item`, onaylı R2).
    """
    try:
        target = _resolve_path(path)
        if _is_protected_path(target, write_mode=True):
            return "HATA: Bu yol güvenlik nedeniyle silinemez."
        if not target.exists():
            similar = _similar_names(target)
            hint = f" Aynı klasörde benzerleri: {', '.join(similar)}." if similar else ""
            return f"BULUNAMADI: {target.name} ({target.parent}) yok.{hint} Tahminle silme; Eray'a hangisi olduğunu sor."
        if sys.platform != "win32":
            return "HATA: Geri dönüşüm kutusu yalnız Windows'ta."
        kind = "DeleteDirectory" if target.is_dir() else "DeleteFile"
        script = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
                  f"[Microsoft.VisualBasic.FileIO.FileSystem]::{kind}($env:LUCY_DEL_PATH, 'OnlyErrorDialogs', "
                  "'SendToRecycleBin')")
        env = dict(os.environ, LUCY_DEL_PATH=str(target))   # yol komut metnine gömülmez (tırnak/enjeksiyon yok)
        since = time.time()
        res = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=20, env=env)
        if target.exists():
            err = (res.stderr or res.stdout or "").strip().splitlines()[:1]
            return f"DOĞRULANAMADI: {target} hâlâ yerinde. {err[0] if err else ''} 'Sildim' deme.".strip()
        # CT1 B8: yerinde olmaması yetmez — Geri Dönüşüm Kutusu'na gittiği de denetlenir (kutu sığmayanı sessizce
        # kalıcı silebilir; o zaman "geri alınabilir" yalan olur).
        binned = _recycled(target, since)
        if binned is False:
            return (f"DOĞRULANAMADI: {target} yerinde yok ama Geri Dönüşüm Kutusu'nda bulunamadı (kalıcı silinmiş "
                    "olabilir). 'Geri alınabilir' deme; Eray'a dürüstçe söyle.")
        if binned is None:   # kutu okunamadı (ağ / çıkarılabilir sürücü): damga yok → denetçi görür
            return (f"SİLİNDİ: {target} yerinde yok; Geri Dönüşüm Kutusu denetlenemedi — geri alınabilir olduğunu "
                    "söyleme.")
        # Damga başta: olay önizlemesi ilk 140 karakterde kesilir (denetçi kapısı onu okur).
        return f"SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — {target}"
    except subprocess.TimeoutExpired:
        return "ZAMAN AŞIMI: silme 20 sn içinde bitmedi."
    except OSError as exc:
        return f"SİLME HATASI: {exc}"


def read_file(path: str, max_chars: int = 14000) -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target):
            return "HATA: Güvenlik nedeniyle .env, veritabanı, anahtar ve depo iç dosyaları okunamaz."
        if not target.is_file():
            return f"HATA: Dosya bulunamadı: {target}"
        if target.stat().st_size > 2 * 1024 * 1024:
            return f"HATA: Dosya çok büyük ({target.stat().st_size} B)."

        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return content[:max_chars] + f"\n\n[... kısaltıldı, toplam {len(content)} karakter]"
        return content or "[Dosya boş]"
    except Exception as exc:
        return f"DOSYA OKUMA HATASI: {exc}"


def _append_repeats_existing(target: Path, before: dict, content: str, payload: bytes) -> bool:
    """Ekleme içeriği mevcut UTF-8 dosyanın tamamını satır sınırında baştan içeriyor ve üstüne yeni metin
    ekliyorsa True. Sınırlı okur; büyük, boş, ikili/geçersiz UTF-8 dosyayı atlar; CRLF/LF yalnız karşılaştırmada
    eşitlenir."""
    limit = len(payload) * 2
    try:
        if before.get("kind") != "file" or int(before.get("size", 0)) > limit:
            return False
        with open(target, "rb") as fh:
            raw = fh.read(limit + 1)
    except OSError:
        return False
    if len(raw) > limit:
        return False
    try:
        existing = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    if not existing.strip():
        return False
    old = existing.replace("\r\n", "\n")
    new = content.replace("\r\n", "\n")
    if len(new) <= len(old) or not new.startswith(old):
        return False
    if not old.endswith("\n") and new[len(old)] != "\n":
        return False
    return True


def write_file(path: str, content: str, mode: str = "overwrite", repeat_existing: bool = False) -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target, write_mode=True):
            return "HATA: Güvenlik nedeniyle korumalı dosyalara yazılamaz."
        if target.suffix.lower() in WRITE_BLOCKED_SUFFIXES:
            return "HATA: Bu uzantıya doğrudan yazma güvenlik nedeniyle kapalı."
        if not isinstance(content, str):
            return "DOSYA YAZMA HATASI: içerik metin (str) olmalı; dosyaya dokunulmadı."

        args = {"path": path, "mode": mode}
        from core.turn import voice_draft

        stale = _dispatch_refusal("write_file", args)
        if stale:
            return stale
        try:
            payload = _encoded_text(content)
        except UnicodeEncodeError:
            return "DOSYA YAZMA HATASI: içerik geçerli UTF-8'e kodlanamıyor; dosyaya dokunulmadı."
        before = _target_state(target)

        parent = target.parent
        if before["kind"] not in ("missing", "file"):
            return _target_changed_message(target)
        if mode == "append" and before["kind"] == "file":
            if repeat_existing is not True and _append_repeats_existing(target, before, content, payload):
                return ("YAPILMADI — Hiçbir şey yazılmadı. append içeriği mevcut dosyanın tamamını yeniden içeriyor. "
                        "Yalnız yeni kısmı gönder. Eski metni bilerek çoğaltacaksan repeat_existing=true kullan.")
            with voice_draft.effect() as gate:
                if not gate:
                    return _stale_effect("write_file", args)
                refusal = _guard_before_effect(path, target, before, "write_file", args)
                if refusal:
                    return refusal
                if not gate.recheck():
                    return _stale_effect("write_file", args)
                with open(target, "ab") as f:
                    try:
                        current = os.fstat(f.fileno())
                        same_object = (
                            int(getattr(current, "st_dev", 0)) == before.get("dev")
                            and int(getattr(current, "st_ino", 0)) == before.get("ino")
                            and int(getattr(current, "st_size", -1)) == before.get("size")
                            and int(getattr(current, "st_mtime_ns", -1)) == before.get("mtime_ns")
                        )
                    except OSError:
                        same_object = False
                    if not same_object:
                        return _target_changed_message(target)
                    if not gate.recheck():
                        return _stale_effect("write_file", args)
                    f.write(payload)
            try:
                post_size = target.stat().st_size
            except OSError:
                post_size = -1
            if post_size != before.get("size", 0) + len(payload) or not _written(target, content, tail=True):
                return f"DOĞRULANAMADI: '{target}' sonuna ekleme geri okunamadı. 'Ekledim' deme."
            _mark_verified_effect("write_file")
            # Damga başta: olay önizlemesi ilk 140 karakterde kesilir (denetçi kapısı onu okur; CT1 B8).
            return f"Başarılı (doğrulandı): '{target}' sonuna {len(content)} karakter eklendi."

        same_content = False
        if before["kind"] == "file" and before.get("size") == len(payload):
            try:
                same_content = target.read_bytes() == payload
            except OSError:
                same_content = False
        with voice_draft.effect() as gate:
            if not gate:
                return _stale_effect("write_file", args)
            refusal = _guard_before_effect(path, target, before, "write_file", args)
            if refusal:
                return refusal
            if not gate.recheck():
                return _stale_effect("write_file", args)
            if same_content:
                return f"Değişiklik yok: '{target}' zaten aynı içerikte; yazma atlandı, dosya yazılmadı."

            if not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)
            target.write_text(_local_text(content), encoding="utf-8", newline="")
        if not _written(target, content):
            return f"DOĞRULANAMADI: '{target}' yazıldı ama geri okunan içerik eşleşmiyor. 'Yazdım' deme."
        _mark_verified_effect("write_file")
        return f"Başarılı (doğrulandı): '{target}' yazıldı ({len(content)} karakter)."
    except Exception as exc:
        return f"DOSYA YAZMA HATASI: {exc}"


def _to_lf(text: str) -> str:
    """Normalize CRLF and lone CR to LF for matching without touching the stored text."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _local_text(text) -> str:
    """Normalize line endings to the local convention (new lines use os.linesep)."""
    return _to_lf(text).replace("\n", os.linesep)


def _encoded_text(text) -> bytes:
    """Strictly encode local-format text as UTF-8 (lone surrogates raise UnicodeEncodeError)."""
    return _local_text(text).encode("utf-8")


def _dispatch_refusal(tool: str, args=None) -> str:
    """Fail closed when the dispatch was superseded before this hand acts."""
    from core.turn import effect_verify, voice_draft
    try:
        if voice_draft.may_dispatch():
            return ""
    except (RuntimeError, OSError, AttributeError, TypeError):
        pass
    effect_verify.note_skipped(tool, args or {}, "stale")
    return voice_draft.STALE


def _stale_effect(tool: str, args=None) -> str:
    """Record one refused physical effect without repeating the dispatch wait."""
    from core.turn import effect_verify, voice_draft

    effect_verify.note_skipped(tool, args or {}, "stale")
    return voice_draft.STALE


def _target_state(target: Path) -> dict:
    """Resolved target location plus its current non-secret filesystem identity."""
    try:
        resolved = os.path.normcase(os.path.realpath(str(target)))
    except (OSError, ValueError):
        resolved = os.path.normcase(str(target))
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return {"resolved": resolved, "kind": "missing"}
    except OSError as exc:
        return {"resolved": resolved, "kind": "error", "error": type(exc).__name__}
    if stat.S_ISLNK(st.st_mode):
        kind = "link"
    elif stat.S_ISREG(st.st_mode):
        kind = "file"
    elif stat.S_ISDIR(st.st_mode):
        kind = "dir"
    else:
        kind = "other"
    return {
        "resolved": resolved,
        "kind": kind,
        "dev": int(getattr(st, "st_dev", 0)),
        "ino": int(getattr(st, "st_ino", 0)),
        "size": int(getattr(st, "st_size", 0)),
        "mtime_ns": int(getattr(st, "st_mtime_ns", 0)),
    }


def _target_changed_message(target: Path) -> str:
    return (f"YAPILMADI — hedef değişti: '{target}' işlem başladığında aynı hedefti; şimdi başka bir yer/öğe "
            "gösteriyor. Dosyaya dokunulmadı; yapıldı deme.")


def _guard_before_effect(raw_path: str, target: Path, before: dict, tool: str, args=None) -> str:
    """Last-moment check: dispatch still valid and the resolved target is the same object."""
    stale = _dispatch_refusal(tool, args)
    if stale:
        return stale
    try:
        fresh = _resolve_path(raw_path)
        fresh_real = os.path.normcase(os.path.realpath(str(fresh)))
    except (ValueError, RuntimeError, OSError):
        fresh_real = ""
    if fresh_real != before.get("resolved") or _target_state(target) != before:
        return _target_changed_message(target)
    return ""


def _mark_verified_effect(tool: str) -> None:
    """Report real readback evidence to the dispatch observer; never called when readback failed."""
    from core.turn import effect_verify

    effect_verify.mark_verified(tool)


def _written(target: Path, content: str, tail: bool = False) -> bool:
    """Yazma doğrulaması (CT1 B8): dosya diskten geri okunur; baytlar (boyut + içerik) metin kipinin yazacağıyla
    (satır sonu `os.linesep`, UTF-8) eşleşir mi? Eklemede dosyanın sonu eklenen parçayla eşleşmeli."""
    if not isinstance(content, str):
        return False
    try:
        want = _encoded_text(content)
    except UnicodeEncodeError:
        return False
    try:
        if not target.is_file():
            return False
        with open(target, "rb") as fh:
            if tail:
                fh.seek(0, os.SEEK_END)
                end = fh.tell()
                if end < len(want):
                    return False
                fh.seek(end - len(want))
                return fh.read(len(want)) == want
            size = int(os.fstat(fh.fileno()).st_size)
            if size != len(want):
                return False
            data = fh.read(size)
            return data == want
    except OSError:
        return False


def write_files(files=None, folder=None) -> str:
    """Batch text writer: one folder + independent non-overwriting files (see tools.write_batch)."""
    from tools.write_batch import write_files as _write_files

    return _write_files(files, folder)


def edit_file(path: str, old_text: str, new_text: str) -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target, write_mode=True):
            return "HATA: Güvenlik nedeniyle korumalı dosyalar düzenlenemez."
        if not target.is_file():
            if not target.exists():
                similar = _similar_names(target)
                if similar:
                    return (f"HATA: Dosya bulunamadı: {target}. Aynı klasörde benzerleri: {', '.join(similar)}. "
                            "Tahminle düzenleme; Eray'a hangisi olduğunu sor.")
            return f"HATA: Dosya bulunamadı: {target}"
        if not old_text:
            return "HATA: Değiştirilecek eski metin (old_text) boş olamaz."
        if not isinstance(old_text, str) or not isinstance(new_text, str):
            return "DOSYA DÜZENLEME HATASI: eski ve yeni metin (str) olmalı; dosyaya dokunulmadı."

        args = {"path": path}
        from core.turn import voice_draft

        stale = _dispatch_refusal("edit_file", args)
        if stale:
            return stale
        try:
            replacement = _local_text(new_text)
            replacement.encode("utf-8")
        except UnicodeEncodeError:
            return "DOSYA DÜZENLEME HATASI: yeni metin geçerli UTF-8'e kodlanamıyor; dosyaya dokunulmadı."
        before = _target_state(target)
        try:
            raw_bytes = target.read_bytes()
        except OSError:
            return f"HATA: Dosya okunamadı: {target}"
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return f"DOSYA DÜZENLEME HATASI: '{target}' geçerli UTF-8 kodlamasında değil; dosyaya dokunulmadı."

        old_lf = _to_lf(old_text)
        normalized = _to_lf(raw_text)
        count = normalized.count(old_lf)
        if count == 1 and normalized.find(old_lf) != normalized.rfind(old_lf):
            count = 2
        if count == 0:
            return "HATA: Belirtilen old_text dosya içinde bulunamadı. Önce read_file ile içeriği doğrula."
        if count > 1:
            return f"HATA: old_text dosyada {count} kez geçiyor; benzersiz olması için çevresinden birkaç satır daha ekle."

        # Only CRLF changes the offset. Avoid a pair of Python int arrays per character.
        pos = normalized.index(old_lf)
        span_start, span_end = pos, pos + len(old_lf)
        for match in re.finditer(r"\r\n", raw_text):
            if match.start() >= span_end:
                break
            if match.start() < span_start:
                span_start += 1
            span_end += 1
        separator = (re.search(r"\r\n|[\r\n]", raw_text[span_start:span_end])
                     or re.search(r"\r\n|[\r\n]", raw_text[span_end:])
                     or re.search(r"\r\n|[\r\n]", raw_text))
        if separator:
            replacement = _to_lf(new_text).replace("\n", separator.group())
        updated = raw_text[:span_start] + replacement + raw_text[span_end:]
        try:
            expected_bytes = updated.encode("utf-8")
        except UnicodeEncodeError:
            return "DOSYA DÜZENLEME HATASI: yeni metin geçerli UTF-8'e kodlanamıyor; dosyaya dokunulmadı."
        if expected_bytes == raw_bytes:
            refusal = _guard_before_effect(path, target, before, "edit_file", args)
            if refusal:
                return refusal
            return f"Değişiklik yok: '{target}' içeriği zaten aynı; düzenleme atlandı, dosya yazılmadı."

        refusal = _guard_before_effect(path, target, before, "edit_file", args)
        if refusal:
            return refusal
        try:
            if target.read_bytes() != raw_bytes:
                return _target_changed_message(target)
        except OSError:
            return _target_changed_message(target)
        with voice_draft.effect() as gate:
            if not gate:
                return _stale_effect("edit_file", args)
            refusal = _guard_before_effect(path, target, before, "edit_file", args)
            if refusal:
                return refusal
            if not gate.recheck():
                return _stale_effect("edit_file", args)
            target.write_text(updated, encoding="utf-8", newline="")
        try:
            back_bytes = target.read_bytes()
        except OSError:
            return f"DOĞRULANAMADI: '{target}' düzenlendi ama geri okunamadı."
        if back_bytes != expected_bytes:
            return f"DOĞRULANAMADI: '{target}' düzenlendi ama geri okunan içerik eşleşmiyor."
        _mark_verified_effect("edit_file")
        return f"Başarılı: '{target}' içinde belirtilen blok güncellendi."
    except Exception as exc:
        return f"DOSYA DÜZENLEME HATASI: {exc}"


SEARCH_DEADLINE_SEC = 8.0   # engineering: a content search never holds a turn longer (live 12-15: home dir = minutes)
_CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000   # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS: reading would download


def search_files(pattern: str, path: str = ".", file_glob: str = "*", max_matches: int = 50) -> str:
    try:
        root = _resolve_path(path)
        if _is_protected_path(root):
            return "HATA: Korumalı dizinde arama yapılamaz."
        if not root.exists():
            return f"HATA: Yol bulunamadı: {root}"

        regex = re.compile(pattern, re.IGNORECASE)
        matches = []
        deadline = time.monotonic() + SEARCH_DEADLINE_SEC
        for fpath in root.rglob(file_glob or "*"):
            if time.monotonic() > deadline:
                head = "\n".join(matches) if matches else "Eşleşme yok (taranan kısımda)."
                return (f"{head}\n... ({SEARCH_DEADLINE_SEC:.0f} sn sınırı doldu; arama yarım kaldı: daha dar bir klasör "
                        "ver. Bu araç dosya İÇERİĞİNDE arar; dosya ADI için list_dir / kabuk kullan.)")
            if not fpath.is_file():
                continue
            try:
                if getattr(fpath.stat(), "st_file_attributes", 0) & _CLOUD_ONLY:
                    continue   # a OneDrive cloud-only file: reading it would download it
            except OSError:
                continue
            if any(part in BLOCKED_DIR_PARTS for part in fpath.parts):
                continue
            if _is_protected_path(fpath) or fpath.stat().st_size > 512 * 1024:
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                if regex.search(line):
                    rel = fpath.relative_to(root) if root.is_dir() else fpath.name
                    matches.append(f"{rel}:{idx}: {line.strip()[:160]}")
                    if len(matches) >= max_matches:
                        return "\n".join(matches) + f"\n... (ilk {max_matches} eşleşme)"
        return "\n".join(matches) if matches else "Eşleşme bulunamadı."
    except Exception as exc:
        return f"ARAMA HATASI: {exc}"


_URL_LIKE_RE = re.compile(r"^(?:[\w-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$", re.I)


def _looks_like_url(text: str) -> bool:
    low = (text or "").strip()
    if not low or " " in low:
        return False
    if low.startswith(("www.", "youtube.com", "youtu.be")):
        return True
    return bool(_URL_LIKE_RE.match(low))


STARTFILE_WAIT_SEC = 8.0   # engineering bound on a ShellExecute that may sit behind a Windows dialog
QUIET_SETTLE_SEC = 1.5     # engineering: a launched window needs about this long to appear (and to take the foreground)


def _launch_browser(name: str, url: str = "", explicit: bool = False) -> str:
    """Tarayıcıyı exe ile açar; tercihi/alışkanlığı günceller. Başarısızsa ""."""
    try:
        from core import preferences
    except Exception:
        return ""
    exe = browser_exe(name)
    if not exe:
        return ""
    quiet, before = _quiet_begin()   # a protected game runs: launched without activation, the foreground is read back
    try:
        subprocess.Popen([exe] + ([url] if url else []), close_fds=True, **_popen_kwargs(quiet))
    except Exception as exc:
        return f"TARAYICI AÇMA HATASI: {exc}"
    note = preferences.note_explicit_browser(name) if explicit else preferences.remember_browser(name)
    label = preferences.DISPLAY.get(name, name)
    head = f"{label} açıldı: {url}" if url else f"{label} başlatıldı."
    if quiet:
        head = (f"{label} için açma komutu verildi: {url}" if url else f"{label} için başlatma komutu verildi.")
        head += " Pencerenin göründüğü doğrulanmadı." + _quiet_end(before)
    return head + (f" {note}" if note else "")


def _quiet_begin() -> tuple:
    """(quiet, foreground title before): quiet = a kernel-anti-cheat-protected game is running (courtesy, not a refusal: the launch
    happens, but without taking the foreground from the game)."""
    try:
        from tools import desk_home

        quiet = desk_home.quiet_launch()
        return quiet, desk_home.foreground_before(quiet)
    except Exception:  # noqa: BLE001 — a launch is never worth failing on the sensor
        _swallowed()
        return False, None


def _popen_kwargs(quiet: bool) -> dict:
    try:
        from tools import desk_home

        return desk_home.popen_kwargs(quiet)
    except Exception:  # noqa: BLE001
        _swallowed()
        return {}


def _quiet_end(before) -> str:
    try:
        from tools import desk_home

        return desk_home.focus_note(before, settle=QUIET_SETTLE_SEC)
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def open_url(url: str, browser: str = "") -> str:
    """URL'yi açık tercih > kullanıcı alışkanlığı > Windows varsayılanı sırasıyla açar."""
    raw = (url or "").strip()
    if not raw:
        return "HATA: URL belirtilmedi."
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw
    try:
        from core import preferences
        explicit = bool(preferences.normalize_browser(browser))
        name = preferences.effective_browser(browser)
    except Exception:
        explicit, name = False, ""
    if name:
        res = _launch_browser(name, raw, explicit=explicit)
        if res and not res.startswith("TARAYICI AÇMA HATASI"):
            return res
    return _startfile(raw, f"Varsayılan tarayıcıda açıldı: {raw}")


def _path_like(raw: str) -> bool:
    """Formatting only (ADR-043): the target is written as a path (separator, drive, ~ or %VAR%)."""
    t = str(raw or "").strip()
    return ("/" in t or "\\" in t or t.startswith(("~", "%")) or bool(re.match(r"^[a-zA-Z]:", t)))


def _browser_key(raw: str) -> str:
    """`BROWSERS` key when the target is exactly a browser's own name ("opera gx", "chrome"); formatting only."""
    from tools.apps import norm

    try:
        from core.preferences import DISPLAY
    except ImportError:
        DISPLAY = {}
    key = norm(raw).replace(" ", "")
    for k in BROWSERS:
        if key and key in (k.replace("-", ""), norm(DISPLAY.get(k, "")).replace(" ", "")):
            return k
    return ""


def _note_own_open(p: Path) -> None:
    """Lucy opens this path herself: own_space remembers it if it lies in her own space (no-op elsewhere)."""
    try:
        from core import own_space

        own_space.note_self_open(str(p))
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _startfile(target: str, done: str) -> str:
    """`os.startfile` with a bound. ShellExecute can block for good while Windows shows its own dialog ("Bir uygulama
    seçin" for a type with no default app, seen live 2026-11-29: the tool call never returned and the turn hung).
    A call that has not returned is reported as unverified — the window change note says what is on screen."""
    import threading

    box: dict = {}
    quiet, before = _quiet_begin()   # a protected game runs: SW_SHOWNOACTIVATE, foreground read back (never fronted)
    kw: dict = {"show_cmd": 4} if quiet else {}   # tools/desk_home.SW_SHOWNOACTIVATE

    def _run() -> None:
        try:
            os.startfile(target, **kw)
        except OSError as exc:
            box["err"] = exc

    th = threading.Thread(target=_run, daemon=True, name="startfile")
    th.start()
    th.join(STARTFILE_WAIT_SEC)
    if th.is_alive():
        return (f"DOĞRULANAMADI: Windows açma komutu {STARTFILE_WAIT_SEC:.0f} sn içinde dönmedi: {target}. Ekranda Windows'un "
                "kendi penceresi (ör. uygulama seçimi) bekliyor olabilir. 'Açtım' deme; ekrana bak."
                + (_quiet_end(before) if quiet else ""))
    if "err" in box:
        return f"AÇMA HATASI: {box['err']}"
    if quiet:
        return (f"Açma komutu verildi: {target}. Pencerenin göründüğü doğrulanmadı (bu yolda pencere kanıtı yok)."
                + _quiet_end(before))
    return done


def _open_file_in_browser(p: Path, browser: str) -> str:
    """A local file opened in a NAMED browser (file URI): no default-app question, and Eray's browser preference for
    web pages is not touched (this is not him choosing a browser). "" when that browser is not installed."""
    try:
        from core import preferences

        name = preferences.normalize_browser(browser)
        exe = browser_exe(name) if name else ""
        if not exe:
            return ""
        quiet, before = _quiet_begin()
        subprocess.Popen([exe, p.as_uri()], close_fds=True, **_popen_kwargs(quiet))
        if quiet:
            return (f"Dosya {preferences.DISPLAY.get(name, name)} ile açma komutu verildi: {p}. Pencerenin göründüğü "
                    "doğrulanmadı." + _quiet_end(before))
        return f"Dosya {preferences.DISPLAY.get(name, name)} ile açıldı: {p}"
    except Exception as exc:  # noqa: BLE001 - a failed launch is an honest tool result, never a raise
        return f"TARAYICI AÇMA HATASI: {exc}"


def open_target(target: str, browser: str = "") -> str:
    raw = (target or "").strip()
    if not raw:
        return "HATA: Hedef belirtilmedi."

    low = raw.lower()
    try:
        from tools import apps

        # "setup.exe" / "notepad.exe" look like host names: an executable name is never treated as a web address.
        if low.startswith(("http://", "https://")) or (_looks_like_url(low) and not apps.executable_target(raw)):
            # CT1 B3: komut başarı kanıtı değildir — açılan sayfanın gerçek durumu (oynuyor mu, engel kimin işi).
            # Açmadan ÖNCEKİ tarayıcı başlıkları: pencere hâlâ eski sayfayı gösteriyorsa ona bakılmaz.
            from tools import page_check

            onceki = page_check.browser_titles()
            res = open_url(raw, browser)
            if res.startswith(("HATA", "TARAYICI AÇMA HATASI")):
                return res
            from core.redline.icerik import birlestir   # Adım 4 Görev 8: SAYFA DURUMU yönergesi sınırın dışında

            return birlestir(res, "\n", page_check.line_for("", raw, onceki))

        if apps.uri_scheme(raw):
            # Protocol URI (ms-settings:, spotify:, steam://…): the OS handler opens it (no list; T6).
            return _startfile(raw, f"Açıldı: {raw}")

        tarayici = _browser_key(raw)
        if tarayici:
            res = _launch_browser(tarayici, explicit=True)
            if res:
                return res          # not installed → falls through to name resolution (Start menu may know it)

        p = _resolve_path(raw)
        if _path_like(raw) or p.exists() and (p != (BASE_DIR / raw).resolve() or p.suffix):
            if _is_protected_path(p):
                return "HATA: Korumalı dosya/klasör açılamaz."
            _note_own_open(p)   # Y2 T3: her own-space window is not Eray looking (perception/own_space_watch)
            if p.is_dir():
                return _startfile(str(p), f"Klasör açıldı: {p}")
            if p.is_file():
                if apps.executable_target(str(p)):
                    # Runs a program: `red_line` already judged it as `komut` (core/arac/sistem.py `_open_etki`).
                    return apps.launch_verified(apps.Aday(p.stem, "path", str(p)))
                if browser:   # she (or Eray) named a browser for this file: that browser opens it
                    res = _open_file_in_browser(p, browser)
                    if res:
                        return res
                # any document type: the OS default handler (no extension list; T6)
                return _startfile(str(p), f"Dosya açıldı: {p}")
            if _path_like(raw):
                return f"BULUNAMADI: {p} yok. Tahminle başka bir şey açma; yolu Eray'a sor."

        return apps.open_app(raw)
    except Exception as exc:
        return f"AÇMA HATASI: {exc}"


def is_safe_readonly_powershell(command: str) -> bool:
    """Eski yol (kirmizi_cizgi.v1 kapalı; `brain_exec._needs_approval`) — canlı test 2 sonrası silinecek. Bayrak açıkken
    PowerShell kararı `core.redline` (kabuk etkileri) verir; `run_powershell` iki yolda da aynıdır."""
    cmd = (command or "").strip()
    if not cmd:
        return False
    low = _norm_mixed(cmd)
    if any(tok in low for tok in DANGEROUS_PS_TOKENS):
        return False
    if any(part in low for part in BLOCKED_NAME_PARTS):
        return False
    segments = [seg.strip() for seg in cmd.lower().split("|") if seg.strip()]
    if not segments:
        return False
    for seg in segments:
        first_word = re.split(r"\s+", seg, maxsplit=1)[0]
        if first_word not in READONLY_PS_PREFIXES:
            return False
    return True


def calisma_klasoru(cwd: str = "") -> Path:
    """The folder `run_powershell` runs in and names in its result header (`DİZİN:`): the resolved `cwd`, else (no `cwd`,
    or not a folder) Lucy's own folder. One place, so the content trace can tell that echo from the command's output."""
    work_dir = _resolve_path(cwd) if cwd else BASE_DIR
    return work_dir if work_dir.is_dir() else BASE_DIR


def run_powershell(command: str, timeout: int = 45, cwd: str = "") -> str:
    cmd = (command or "").strip()
    if not cmd:
        return "HATA: Boş komut."
    low = _norm_mixed(cmd)
    if any(part in low for part in BLOCKED_NAME_PARTS):
        return "HATA: Korumalı dosyalara (.env / jarvis.db) PowerShell üzerinden erişilemez."
    work_dir = calisma_klasoru(cwd)
    try:   # 6l: last backstop on EVERY path (red-line gate, legacy gate, task engine): the resolved targets of the command
        from core import secret_guard

        if secret_guard.command_reason(cmd, str(work_dir)):
            return "HATA: Bu komut Lucy'nin çekirdeğinin anahtarına ya da kapısına uzanıyor; çekirdek güvende kalır."
    except ImportError:
        pass

    wrapped = f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; {cmd}"
    # T5: a tracked job (Job Object tree + log readers). The old subprocess.run(timeout) killed only powershell.exe;
    # a grandchild kept the pipe, wedged the turn and reported a false failure. Still running after `timeout`
    # (engineering wait) -> handed back as a job id, not killed; the kill switch stops every job tree.
    try:
        from core import proc_handles

        job = proc_handles.run_handoff(["powershell", "-NoProfile", "-Command", wrapped], cwd=work_dir,
                                       wait_sec=float(timeout), label=cmd[:200])
    except Exception as exc:  # noqa: BLE001 — tool boundary: report, never raise into the turn
        return f"KOMUT HATASI: {exc}"
    if job.state == proc_handles.FAILED:
        return f"KOMUT HATASI: {job.reason}"
    if job.state == proc_handles.RUNNING:
        try:   # security fix 5: this box started the job -> `process_stop <id>` in the same turn/task needs no judge
            from core.turn import provenance

            provenance.note_own_job(job.id)
        except ImportError:
            pass
        so_far = job.tail("out", 1500).strip()
        # The header and the guidance are the CORE's own text (the id is minted by `proc_handles` as "P<n>", the pid is
        # an int): outside the data boundary and not a content trace. The working folder and the command's output are
        # data. (`Parcali` built directly like `tools/desk_control._guided`: the ids are not third-party values.)
        from core.redline.icerik import Parcali

        # secfix6 LOW 4: every interpolated value must be core-minted — the id must look like "P<n>" (else it goes in as
        # data), the pid and the wait are ints.
        jid_parca = (not re.fullmatch(r"P\d+", str(job.id)), str(job.id))
        return Parcali((
            (False, "[SÜRÜYOR: iş "), jid_parca, (False, f" | PID {int(job.pid)} | "),
            (True, f"DİZİN: {work_dir}"),
            (False, f"]\nKomut {int(float(timeout))} sn içinde bitmedi; öldürülmedi, arka planda çalışmaya devam ediyor. "
                    "Bittiğini söylemeden önce process_status / process_output ile ('"),
            jid_parca,
            (False, "') doğrula; gerekirse process_stop."),
            *(((False, "\n[şu ana kadarki çıktı]\n"), (True, so_far)) if so_far else ()),
        ))
    if job.state in (proc_handles.STOPPED, proc_handles.KILLED):
        return f"HATA: Komut durduruldu ({job.reason or job.state}); süreç ağacı sonlandırıldı."
    out = job.head("out", 10000).strip()
    err = job.head("err", 2500).strip()
    parts = [f"[ÇIKIŞ KODU: {job.code} | DİZİN: {work_dir}]"]
    if out:
        parts.append(out[:10000])
    if err:
        parts.append(f"[STDERR]\n{err[:2500]}")
    return "\n".join(parts)

_MEDIA_VK = {
    "play_pause": 0xB3,
    "play": 0xB3,
    "pause": 0xB3,
    "stop": 0xB2,
    "next": 0xB0,
    "prev": 0xB1,
    "previous": 0xB1,
    "volume_up": 0xAF,
    "volume_down": 0xAE,
    "mute": 0xAD,
}


def _get_now_playing() -> str:
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    $mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
    $op = $mgrType::RequestAsync()
    $task = $asTaskGeneric.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]).Invoke($null, @($op))
    $mgr = $task.GetAwaiter().GetResult()
    $session = $mgr.GetCurrentSession()
    if ($session) {
        $infoOp = $session.TryGetMediaPropertiesAsync()
        $infoTask = $asTaskGeneric.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]).Invoke($null, @($infoOp))
        $props = $infoTask.GetAwaiter().GetResult()
        $pb = $session.GetPlaybackInfo()
        $status = if ($pb) { $pb.PlaybackStatus.ToString() } else { "" }
        $artist = ($props.Artist | Out-String).Trim()
        $title = ($props.Title | Out-String).Trim()
        $app = $session.SourceAppUserModelId
        if ($title -or $artist) {
            Write-Output ("PLAYING: " + $artist + " - " + $title + " [" + $status + " | " + $app + "]")
            exit 0
        }
    }
} catch {}
$sp = Get-Process -Name Spotify -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle } | Select-Object -First 1
if ($sp) { Write-Output ("SPOTIFY: " + $sp.MainWindowTitle); exit 0 }
Write-Output "NO_MEDIA"
"""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=6,
        )
        out = (res.stdout or "").strip()
        if not out or out == "NO_MEDIA":
            return "Şu an aktif bir medya oturumu bulunamadı."
        return out
    except Exception as exc:
        return f"MEDYA BİLGİ HATASI: {exc}"


_VOLUME_KEYS = ("volume_up", "volume_down", "mute")
_READBACK_WAIT_S = 0.35    # engineering: the audio endpoint / media session settle after a key or a session call
_READBACK_RETRY_S = 0.8    # engineering: one more look for transport commands (the session reports late)


def _parse_now_playing(text: str) -> dict:
    """Format matching on `_get_now_playing`'s own output: "PLAYING: artist - title [Status | app]" or "SPOTIFY: window
    title"; anything else = no media session. -> {"title", "status", "app"} ("status" "" when the source gives none)."""
    t = str(text or "").strip()
    m = re.match(r"^PLAYING:\s*(.*?)\s*\[([^|\]]*)\|\s*([^\]]*)\]\s*$", t, re.S)
    if m:
        return {"title": m.group(1).strip(), "status": m.group(2).strip(), "app": m.group(3).strip()}
    if t.startswith("SPOTIFY:"):
        return {"title": t[len("SPOTIFY:"):].strip(), "status": "", "app": "Spotify"}
    return {"title": "", "status": "", "app": "", "none": True}


def _media_snapshot(key: str) -> tuple:
    """What `key` is meant to change, read NOW -> (state, why). Volume keys: Core Audio {level, muted}; transport keys: the
    media session. `state` is None (and `why` says why) when it cannot be read."""
    try:
        if key in _VOLUME_KEYS:
            from tools.desk_system import AUDIO

            s = AUDIO.get()
            return {"level": float(s.get("level") or 0.0), "muted": bool(s.get("muted"))}, ""
        raw = _get_now_playing()
        if raw.startswith("MEDYA BİLGİ HATASI"):
            return None, raw[:120]
        return _parse_now_playing(raw), ""
    except Exception as exc:  # noqa: BLE001 — an unreadable state is a fact the result states, never a crash
        _swallowed()
        return None, f"{type(exc).__name__}: {str(exc)[:80]}"


def _media_changed(key: str, before: dict, after: dict) -> bool:
    if key in _VOLUME_KEYS:
        return abs(after["level"] - before["level"]) >= 0.5 or after["muted"] != before["muted"]
    return (before.get("title"), before.get("status"), bool(before.get("none"))) != \
           (after.get("title"), after.get("status"), bool(after.get("none")))


def _media_pair(key: str, before: dict, after: dict) -> str:
    """The state before -> after as a fact line (Turkish, her runtime text)."""
    if key in _VOLUME_KEYS:
        yn = lambda v: "evet" if v else "hayır"   # noqa: E731
        return (f"ses %{before['level']:.0f} → %{after['level']:.0f}; sessiz {yn(before['muted'])} → {yn(after['muted'])}")

    def one(s: dict) -> str:
        return "aktif medya oturumu yok" if s.get("none") else f"{s.get('status') or 'durum yok'}: {s.get('title') or '?'}"

    if not before.get("none") and not after.get("none") and before.get("title") == after.get("title"):
        return f"{before.get('status') or 'durum yok'} → {after.get('status') or 'durum yok'} («{after.get('title') or '?'}»)"
    return f"{one(before)} → {one(after)}"


def _media_with_readback(key: str, lead: str, before, before_why: str, head: str = "GÖNDERİLDİ") -> str:
    """After the key / session call: read the state back and return it as a fact (ADR-073: a hand returns evidence; "sent"
    is not "done"). Changed -> `lead` + the state before -> after (status `ok`); readable but unchanged -> `DOĞRULANAMADI`;
    not readable -> `<head> (okunamaz)`. Both unverified forms classify as `unverified` (`core/tool_result.py`)."""
    time.sleep(_READBACK_WAIT_S)
    after, why = _media_snapshot(key)
    if before is not None and after is not None and key not in _VOLUME_KEYS and not _media_changed(key, before, after):
        time.sleep(_READBACK_RETRY_S)
        after, why = _media_snapshot(key)
    if before is None or after is None:
        return f"{head} (okunamaz): {lead}; etkisini okuyamadım ({before_why or why or 'durum okunamadı'})."
    pair = _media_pair(key, before, after)
    if _media_changed(key, before, after):
        return f"{lead}. Okunan durum: {pair}."
    return f"DOĞRULANAMADI: {lead}; okunan durum değişmedi: {pair}."


def media_control(action: str = "play_pause") -> str:
    if sys.platform != "win32":
        return "HATA: Yalnızca Windows desteklenir."
    key = (action or "play_pause").strip().lower()
    if key in ("now_playing", "status", "current"):
        return _get_now_playing()
    vk = _MEDIA_VK.get(key)
    if not vk:
        return f"HATA: Geçersiz medya komutu '{action}'. Seçenekler: now_playing, {', '.join(_MEDIA_VK.keys())}"
    try:
        from core.task_engine.resources import own_input

        before, before_why = _media_snapshot(key)   # a key is only a send: what it did is read back below
        u32 = ctypes.windll.user32
        with own_input():   # Lucy's injected input: not counted as Eray's activity
            u32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
            u32.keybd_event(vk, 0, 2, 0)
    except Exception as exc:
        return f"MEDYA HATASI: {exc}"
    return _media_with_readback(key, f"Medya komutu gönderildi: {key}", before, before_why)


def screen_click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    if sys.platform != "win32":
        return "HATA: Yalnızca Windows desteklenir."
    try:
        # Same hands as the `mouse` tool: one atomic move + press, own-input discount, the window / hand / screen facts.
        from tools import input_hands

        return input_hands.mouse("double" if double else "click", x=x, y=y, button=(button or "left").strip().lower())
    except Exception as exc:
        return f"TIKLAMA HATASI: {exc}"


def get_active_context() -> str:
    win_title = ""
    if sys.platform == "win32":
        try:
            u32 = ctypes.windll.user32
            hwnd = u32.GetForegroundWindow()
            if hwnd:
                length = u32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    u32.GetWindowTextW(hwnd, buf, length + 1)
                    win_title = buf.value.strip()
        except Exception:
            _swallowed()
    # Pano okuma kaldırıldı (Eray kararı, canlı test 3b): ekran algısı yeterli. Birden çok monitörde
    # odakta olmayan pencere de görünür → "arka planda" yanılgısı olmasın.
    from tools.window_state import monitors_line

    mons = monitors_line()
    return f"[ODAKTAKİ PENCERE]: {win_title or 'Bilinmiyor'}" + (f"\n{mons}" if mons else "")
