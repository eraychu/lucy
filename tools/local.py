import ctypes
from core.jarvis_log import swallowed as _swallowed
import os
import sys
import time
import re
import subprocess
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent

BLOCKED_NAME_PARTS = (".env", "jarvis.db", "id_rsa", "id_ed25519", "api_token")
BLOCKED_DIR_PARTS = {".git", ".venv", "__pycache__", "backups"}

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


def _resolve_path(raw_path: str) -> Path:
    raw = (raw_path or ".").strip()
    low = raw.lower().replace("\\", "/")
    # Gerçek bilinen klasörler (OneDrive yönlendirmesi dahil). Eskiden Path.home()/"Desktop" kullanılıyordu →
    # Eray'ın masaüstü OneDrive'dayken Lucy yanlış klasöre bakıp "dosya yok" diyordu (canlı test 2026-11-18).
    from tools.known_folders import known_folder, remap_legacy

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
            return (root / rest).resolve() if rest else root.resolve()

    expanded = os.path.expandvars(os.path.expanduser(raw))
    p = Path(expanded)
    if not p.is_absolute():
        p = BASE_DIR / p
    return remap_legacy(p.resolve())


def _is_protected_path(path: Path, write_mode: bool = False) -> bool:
    """Secrets (`.env`, memory DB, keys, API token) and repo internals: protected for reads AND writes. System
    folders (`C:\\Windows`, Program Files) only for writes: Lucy reads anywhere (spec S5.4 K3; T6/D9). This is the
    tool's own second guard (also on the task-engine path); the T4 shield and `red_line` decide first."""
    low = _norm_mixed(str(path))
    if any(part in low for part in BLOCKED_NAME_PARTS):
        return True
    if any(d in {p.lower() for p in path.parts} for d in (".git", ".venv", "__pycache__")):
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


def restore_file(name: str) -> str:
    """Geri Dönüşüm Kutusu'ndaki öğeyi ÖZGÜN yerine geri getirir (geri alınabilir → R1, onaysız) ve doğrular.

    Canlı test 3b (2026-11-19): "geri getirir misin" için araç yoktu; Lucy PowerShell COM komutu yazdı, onay sorusu
    komutu okudu, iki kez onay istedi. Ad (yol değil) ile çalışır; birden fazla eşleşmede tahmin etmez, sorar.
    """
    if sys.platform != "win32":
        return "HATA: Geri Dönüşüm Kutusu yalnız Windows'ta."
    want = re.split(r"[\\/]", str(name or "").strip().strip('"'))[-1]
    if not want:
        return "HATA: geri getirilecek öğenin adını ver (ör. 'api.txt')."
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


def write_file(path: str, content: str, mode: str = "overwrite") -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target, write_mode=True):
            return "HATA: Güvenlik nedeniyle korumalı dosyalara yazılamaz."
        if target.suffix.lower() in (".exe", ".dll", ".sys", ".bat", ".cmd"):
            return "HATA: Bu uzantıya doğrudan yazma güvenlik nedeniyle kapalı."

        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "append" and target.exists():
            with open(target, "a", encoding="utf-8") as f:
                f.write(content)
            if not _written(target, content, tail=True):
                return f"DOĞRULANAMADI: '{target}' sonuna ekleme geri okunamadı. 'Ekledim' deme."
            # Damga başta: olay önizlemesi ilk 140 karakterde kesilir (denetçi kapısı onu okur; CT1 B8).
            return f"Başarılı (doğrulandı): '{target}' sonuna {len(content)} karakter eklendi."

        target.write_text(content, encoding="utf-8")
        if not _written(target, content):
            return f"DOĞRULANAMADI: '{target}' yazıldı ama geri okunan içerik eşleşmiyor. 'Yazdım' deme."
        return f"Başarılı (doğrulandı): '{target}' yazıldı ({len(content)} karakter)."
    except Exception as exc:
        return f"DOSYA YAZMA HATASI: {exc}"


def _written(target: Path, content: str, tail: bool = False) -> bool:
    """Yazma doğrulaması (CT1 B8): dosya diskten geri okunur; baytlar (boyut + içerik) metin kipinin yazacağıyla
    (satır sonu `os.linesep`, UTF-8) eşleşir mi? Eklemede dosyanın sonu eklenen parçayla eşleşmeli."""
    want = str(content).replace("\n", os.linesep).encode("utf-8")
    try:
        if not target.is_file():
            return False
        back = target.read_bytes()
    except OSError:
        return False
    return back.endswith(want) if tail else back == want


def edit_file(path: str, old_text: str, new_text: str) -> str:
    try:
        target = _resolve_path(path)
        if _is_protected_path(target, write_mode=True):
            return "HATA: Güvenlik nedeniyle korumalı dosyalar düzenlenemez."
        if not target.is_file():
            return f"HATA: Dosya bulunamadı: {target}"
        if not old_text:
            return "HATA: Değiştirilecek eski metin (old_text) boş olamaz."

        content = target.read_text(encoding="utf-8", errors="replace")
        count = content.count(old_text)
        if count == 0:
            return "HATA: Belirtilen old_text dosya içinde bulunamadı. Önce read_file ile içeriği doğrula."
        if count > 1:
            return f"HATA: old_text dosyada {count} kez geçiyor; benzersiz olması için çevresinden birkaç satır daha ekle."

        updated = content.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return f"Başarılı: '{target}' içinde belirtilen blok güncellendi."
    except Exception as exc:
        return f"DOSYA DÜZENLEME HATASI: {exc}"


def search_files(pattern: str, path: str = ".", file_glob: str = "*", max_matches: int = 50) -> str:
    try:
        root = _resolve_path(path)
        if _is_protected_path(root):
            return "HATA: Korumalı dizinde arama yapılamaz."
        if not root.exists():
            return f"HATA: Yol bulunamadı: {root}"

        regex = re.compile(pattern, re.IGNORECASE)
        matches = []
        for fpath in root.rglob(file_glob or "*"):
            if not fpath.is_file():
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


def _launch_browser(name: str, url: str = "", explicit: bool = False) -> str:
    """Tarayıcıyı exe ile açar; tercihi/alışkanlığı günceller. Başarısızsa ""."""
    try:
        from core import preferences
    except Exception:
        return ""
    exe = browser_exe(name)
    if not exe:
        return ""
    try:
        subprocess.Popen([exe] + ([url] if url else []), close_fds=True)
    except Exception as exc:
        return f"TARAYICI AÇMA HATASI: {exc}"
    note = preferences.note_explicit_browser(name) if explicit else preferences.remember_browser(name)
    label = preferences.DISPLAY.get(name, name)
    head = f"{label} açıldı: {url}" if url else f"{label} başlatıldı."
    return head + (f" {note}" if note else "")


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
    os.startfile(raw)
    return f"Varsayılan tarayıcıda açıldı: {raw}"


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
            os.startfile(raw)
            return f"Açıldı: {raw}"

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
                os.startfile(str(p))
                return f"Klasör açıldı: {p}"
            if p.is_file():
                if apps.executable_target(str(p)):
                    # Runs a program: `red_line` already judged it as `komut` (core/arac/sistem.py `_open_etki`).
                    return apps.launch_verified(apps.Aday(p.stem, "path", str(p)))
                os.startfile(str(p))   # any document type: the OS default handler (no extension list; T6)
                return f"Dosya açıldı: {p}"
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


def run_powershell(command: str, timeout: int = 45, cwd: str = "") -> str:
    cmd = (command or "").strip()
    if not cmd:
        return "HATA: Boş komut."
    low = _norm_mixed(cmd)
    if any(part in low for part in BLOCKED_NAME_PARTS):
        return "HATA: Korumalı dosyalara (.env / jarvis.db) PowerShell üzerinden erişilemez."

    work_dir = _resolve_path(cwd) if cwd else BASE_DIR
    if not work_dir.is_dir():
        work_dir = BASE_DIR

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
        so_far = job.tail("out", 1500).strip()
        return (f"[SÜRÜYOR: iş {job.id} | PID {job.pid} | DİZİN: {work_dir}]\n"
                f"Komut {timeout} sn içinde bitmedi; öldürülmedi, arka planda çalışmaya devam ediyor. Bittiğini "
                f"söylemeden önce process_status / process_output ile ('{job.id}') doğrula; gerekirse process_stop."
                + (f"\n[şu ana kadarki çıktı]\n{so_far}" if so_far else ""))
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

        u32 = ctypes.windll.user32
        with own_input():   # Lucy's injected input: not counted as Eray's activity
            u32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
            u32.keybd_event(vk, 0, 2, 0)
        return f"Medya komutu gönderildi: {key}"
    except Exception as exc:
        return f"MEDYA HATASI: {exc}"


def screen_click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    if sys.platform != "win32":
        return "HATA: Yalnızca Windows desteklenir."
    try:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            _swallowed()
        from core.task_engine.resources import own_input

        u32 = ctypes.windll.user32
        ix, iy = int(x), int(y)
        btn = (button or "left").strip().lower()
        down_flag, up_flag = (0x0008, 0x0010) if btn == "right" else (0x0002, 0x0004)
        clicks = 2 if double else 1
        with own_input():   # Lucy's injected input: not counted as Eray's activity
            u32.SetCursorPos(ix, iy)
            time.sleep(0.04)
            for _ in range(clicks):
                u32.mouse_event(down_flag, 0, 0, 0, 0)
                time.sleep(0.02)
                u32.mouse_event(up_flag, 0, 0, 0, 0)
                if double:
                    time.sleep(0.06)
        return f"Tıklandı: ({ix}, {iy}) [{btn}{', çift' if double else ''}]"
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
