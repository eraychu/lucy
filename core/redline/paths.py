"""Yol sahipliği ve geri alınabilirlik — kırmızı çizginin 2. katmanı (Adım 4, S4.1; K3, K19, K22).

SAHİPLİK (`owner`) — tek kural, derlemle (`tools/redline_cases.py` `kokler`) aynı:
- yol önce GERÇEK hâline çözülür (ortam değişkeni, `~`, `..`, Win32 kırpması — yalnız son bileşende sondaki nokta/
  boşluk, ara bileşende tek sondaki nokta —, `\\\\?\\` (normalleşmez) / `\\\\.\\` önekleri, `\\\\localhost\\c$` yönetim
  paylaşımı, bağlantı noktası/sembolik bağ); karşılaştırma büyük/küçük harfe duyarsız; birden çok okuma mümkünse
  (Win32 aynası, kırpılmamış, `\\\\?\\` birebir, açılmamış ortam değişkeni) EN KORUYUCU sahip alınır;
- en uzun önek kazanır (bileşen sınırında: `C:\\Windowsxyz` Windows değildir); eşit uzunlukta KORUYUCU sahip kazanır;
- kök → sahip: `lucy_calisma`, `lucy_alani` → lucy; `gecici` (%TEMP%, %LOCALAPPDATA%\\Temp), `onbellek` (~\\.cache) →
  gecici; `cekirdek` (depo) → cekirdek; `windows`, `program_files`, `program_data` → sistem; `kullanici`, `lucy_bellegi`
  (depo `data/`, `memory/jarvis.db` — K3: Lucy belleği Eray'ın kişisel verisidir) → eray; sürücü kökü (`C:\\`, `D:`) ve
  disk/birim aygıtı (`\\\\.\\PhysicalDrive0`) → sistem; GERİ KALAN HER YER → eray (K19: diğer sürücüler, AppData, UNC).
- Tehlikeli kök reddedilir (fail-closed): `gecici` kökünün son bileşeni Temp/Tmp olmalı (ya da gerçek kipte
  %LOCALAPPDATA%\\Temp altında); lucy/gecici kökü sürücü kökü olamaz, ev klasörünü / bilinen bir klasörü
  (Masaüstü, Belgeler, OneDrive…) / depoyu / Lucy belleğini kapsayamaz, sistem ya da depo içinde olamaz — bozuk
  `%TEMP%` ya da yanlış `task_engine.workspace_root` Eray'ın eşyasını "geçici" yapamaz.
- Göreli / çözülemeyen yol → eray (en temkinli; çağıran yolu aracın çalışma klasörüne göre çözmelidir).

İki kip: `roots=None` → gerçek makine (kökler `real_roots()`, yollar `os.path.realpath` ile çözülür); `roots` verilirse
SAF hesap (derlem: gerçek makine yoklanmaz, bağlantı noktaları `yollar[...]["gercek_hedef"]` ipucuyla çözülür).
`gercek=True` verilirse verilen köklerle de gerçek çözüm yapılır (testler: geçici klasörde gerçek junction).

GERİ ALINABİLİRLİK: `recycle_supported` (sürücü türü + çöp kotası + yalnız-bulut yer tutucu), `snapshot_plan` / `take`
(`memory/agent_journal` anlık görüntüsü; sınır `kirmizi_cizgi.snapshot_max_mb`, mühendislik), `reg_backup` (`reg export`,
yalnız HKCU). Yoklamalar SALT OKUNURDUR (GetDriveTypeW, winreg okuma, os.stat).
"""
from __future__ import annotations

import ntpath
import os
import re
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

SAHIPLER = ("lucy", "gecici", "cekirdek", "sistem", "eray")
BASE_DIR = Path(__file__).resolve().parent.parent.parent

KOK_SAHIBI = {
    "lucy_calisma": "lucy", "lucy_alani": "lucy",
    "gecici": "gecici", "onbellek": "gecici",
    "cekirdek": "cekirdek",
    "windows": "sistem", "program_files": "sistem", "program_data": "sistem",
    "kullanici": "eray", "lucy_bellegi": "eray",
}
# Eşit uzunlukta iki kök çakışırsa koruyucu olan kazanır (yıkımda yanlış negatif en büyük risk).
_KORUMA = {"sistem": 4, "eray": 3, "cekirdek": 2, "lucy": 1, "gecici": 0}
_GEVSEK = ("lucy", "gecici")            # yanlış kökü Eray'ın eşyasını serbest bırakır → kök denetimi
_SISTEM = object()                      # çözüm sonucu: disk/birim aygıtı
_LINK_MAX = 16                          # mühendislik: zincirli bağlantı ipucu döngü sigortası
_DRIVE_RE = re.compile(r"^[a-z]:\\", re.I)
_DRIVE_ONLY_RE = re.compile(r"^[a-z]:\\?$", re.I)
_HIVES = {
    "hkcu": "HKCU", "hkey_current_user": "HKCU",
    "hklm": "HKLM", "hkey_local_machine": "HKLM",
    "hkcr": "HKCR", "hkey_classes_root": "HKCR",
    "hku": "HKU", "hkey_users": "HKU",
    "hkcc": "HKCC", "hkey_current_config": "HKCC",
    "hkpd": "HKPD", "hkey_performance_data": "HKPD",
}
_REG_PREFIX_RE = re.compile(r"^(?:microsoft\.powershell\.core\\)?registry::", re.I)


# ---------------------------------------------------------------- yol çözümü
def _localhost_names() -> set:
    names = {"localhost", "127.0.0.1", ".", "::1", "0:0:0:0:0:0:0:1", "--1.ipv6-literal.net"}
    cn = os.environ.get("COMPUTERNAME")
    if cn:
        names.add(cn.lower())
    return names


def _win32(s: str) -> str:
    """Win32 (GetFullPathNameW) normalleştirmesinin aynası — `\\\\?\\` OLMAYAN mutlak yollar için, büyük/küçük harf
    korunur. Sıra belgedeki gibi: önce `.`/`..` çözülür, sonra kırpılır:
    - SON bileşen (yol ayırıcıyla bitmiyorsa): sondaki TÜM nokta ve boşluklar silinir (`a.txt. ` = `a.txt`);
    - diğer bileşenler: yalnız TEK bir sondaki nokta silinir (`Windows.` = `Windows`); `a..` ve `Lucy ` (boşluk)
      DEĞİŞMEZ — bunlar ayrı klasörlerdir."""
    trailing_sep = s.endswith("\\")
    drive, rest = ntpath.splitdrive(ntpath.normpath(s))
    segs = [x for x in rest.split("\\") if x]
    out = []
    for i, seg in enumerate(segs):
        if i == len(segs) - 1 and not trailing_sep:
            seg = seg.rstrip(" .")
        elif seg.endswith(".") and not seg.endswith(".."):
            seg = seg[:-1]
        if seg:
            out.append(seg)
    return drive + "\\" + "\\".join(out)


def _finish(s: str) -> str:
    out = s.lower()
    if _DRIVE_ONLY_RE.match(out):
        return out[0] + ":\\"
    return out


def _realpath(s: str):
    """Gerçek hedef (junction / sembolik bağ / 8.3 kısa ad). Yol `\\\\?\\` önekiyle verilir: önek olmadan realpath'in
    var olmayan kuyruk için yaptığı ara CreateFile çağrıları ara bileşeni Win32 kırpmasına uğratıyordu (`Temp \\x` →
    `Temp\\x`). UNC'de ağa çıkılmaz (None)."""
    if not _DRIVE_RE.match(s):
        return None
    try:
        rp = os.path.realpath("\\\\?\\" + s)
    except (OSError, ValueError):
        return None
    rp = rp.replace("/", "\\")
    if rp.lower().startswith("\\\\?\\unc\\"):
        rp = "\\\\" + rp[8:]
    elif rp.startswith(("\\\\?\\", "\\\\.\\")):
        rp = rp[4:]
    return _finish(rp)


def _readings(raw: str, real: bool, expand: bool = True) -> list:
    """Yolun olası kanonik okumaları (küçük harf, ters bölü, mutlak). Sahiplik bunların EN KORUYUCUSUNU alır:
    - normal yol: Win32 aynası + kırpılmamış okuma (ayna kusurluysa bile yanlış negatif olmasın); gerçek kipte ikisi de
      `realpath` ile çözülür;
    - `\\\\?\\` yolu: Win32 normalleştirmez → `..` çözülmemiş birebir okuma + çözülmüş okuma;
    - disk/birim aygıtı → `_SISTEM`; göreli / boş / çözülemeyen → [None].
    Gerçek kipte `%VAR%`, `$VAR` ve `~` açılır (`expand=False` açmaz)."""
    s = str(raw or "").strip().strip("\"'").strip()
    if not s:
        return [None]
    if real and expand:
        s = os.path.expanduser(os.path.expandvars(s))
    s = s.replace("/", "\\")
    low = s.lower()
    verbatim = False
    if low.startswith("\\\\?\\unc\\"):
        s, verbatim = "\\\\" + s[8:], True
    elif low.startswith(("\\\\?\\", "\\\\.\\")):
        rest = s[4:]
        if _DRIVE_ONLY_RE.match(rest) and not rest.endswith("\\"):
            return [_SISTEM]                                # \\.\C: = birimin kendisi
        if not _DRIVE_RE.match(rest):
            return [_SISTEM]                                # PhysicalDriveN, Volume{…}, GLOBALROOT…
        s, verbatim = rest, low.startswith("\\\\?\\")       # \\.\ yolları Win32'de normalleşir, \\?\ yolları değil
    if s.startswith("\\\\"):
        parts = s[2:].split("\\")
        if len(parts) >= 2 and parts[0].lower() in _localhost_names() and re.fullmatch(r"[a-z]\$", parts[1], re.I):
            s = parts[1][0] + ":\\" + "\\".join(parts[2:])  # \\localhost\c$\x = C:\x
        elif len(parts) < 2 or not parts[0] or not parts[1]:
            return [None]
    if _DRIVE_ONLY_RE.match(s):
        return [s[0].lower() + ":\\"]
    if not (_DRIVE_RE.match(s) or s.startswith("\\\\")):
        return [None]                                       # göreli, sürücü-göreli (C:x), kök-göreli (\x)
    if verbatim:
        pure = [s.rstrip("\\") if not _DRIVE_ONLY_RE.match(s) else s, ntpath.normpath(s)]
    else:
        pure = [_win32(s), ntpath.normpath(s)]
    if not real:
        return [_finish(p) for p in pure]
    out = []
    for p in pure:
        rp = _realpath(p)
        out.append(rp if rp is not None else _finish(p))
    return out


def _canon(raw: str, real: bool, expand: bool = True):
    """Birincil okuma (kökler, bağlantı ipuçları, sürücü yoklaması için)."""
    return _readings(raw, real, expand)[0]


def canon(raw: str) -> str:
    """Public canonical form of a path (MM4; same reading `owner` starts from): real path, lower case, backslashes,
    junctions resolved. Used as a lock key by `core/task_engine/resources.py`. A relative / unresolvable path or a
    device keeps a deterministic normalized form of its text (never raises; formatting only)."""
    try:
        c = _canon(str(raw or ""), True)
    except (OSError, ValueError, TypeError):
        c = None
    if isinstance(c, str):
        return c
    s = str(raw or "").strip().strip("\"'").strip().replace("/", "\\")
    return ntpath.normcase(ntpath.normpath(s)) if s else ""


def _under(p: str, root: str) -> bool:
    if root.endswith("\\"):
        return p.startswith(root)
    return p == root or p.startswith(root + "\\")


def _is_drive_root(p: str) -> bool:
    return len(p) == 3 and p[1:] == ":\\"


def _values(v) -> list:
    if v is None:
        return []
    if isinstance(v, (list, tuple, set, frozenset)):
        return [str(x) for x in v if x]
    return [str(v)] if v else []


def _root_table(roots: dict, bilinen: dict | None, real: bool) -> list:
    """[(kanonik_kök, sahip)] — tehlikeli lucy/gecici kökleri ayıklanmış."""
    def canon_all(keys) -> list:
        out = []
        for k in keys:
            for v in _values(roots.get(k)):
                c = _canon(v, real)
                if isinstance(c, str):
                    out.append(c)
        return out

    anchors = canon_all(("kullanici", "cekirdek", "lucy_bellegi"))
    for v in (bilinen or {}).values():
        for x in _values(v):
            c = _canon(x, real)
            if isinstance(c, str):
                anchors.append(c)
    hard = canon_all(("windows", "program_files", "program_data", "cekirdek"))
    table = []
    for key, own in KOK_SAHIBI.items():
        for c in canon_all((key,)):
            if own in _GEVSEK and (_is_drive_root(c) or any(_under(a, c) for a in anchors)
                                   or any(_under(c, h) for h in hard)):
                continue    # tehlikeli kök: Eray'ın / sistemin eşyasını gevşek sahibe vermez
            if key == "gecici" and not _temp_like(c, real):
                continue    # %TEMP%/%TMP%/TMPDIR keyfi bir Eray klasörünü (D:\Work) gösteriyorsa geçici sayılmaz
            table.append((c, own))
    return table


def _temp_like(c: str, real: bool) -> bool:
    """Geçici kök adayı gerçekten bir geçici klasör mü: son bileşeni `Temp`/`Tmp`, ya da (gerçek kipte)
    `%LOCALAPPDATA%\\Temp` altında (ör. uzak masaüstü oturumunun `Temp\\2`'si). Değilse geçici kök SAYILMAZ (fail-closed);
    %WINDIR% altı zaten sistem içinde olduğu için reddedilir."""
    if c.rstrip("\\").rsplit("\\", 1)[-1] in ("temp", "tmp"):
        return True
    if real:
        la = os.environ.get("LOCALAPPDATA")
        if la:
            for t in (la + "\\Temp", la + "\\Tmp"):
                ct = _canon(t, True)
                if isinstance(ct, str) and _under(c, ct):
                    return True
    return False


def _follow_links(p: str, yollar: dict | None):
    """Saf kip: `yollar[...]["gercek_hedef"]` ipucuyla bağlantı noktası / sembolik bağ çözümü (ata bağlantılar dahil)."""
    if not yollar:
        return p
    links = {}
    for k, v in yollar.items():
        hedef = v.get("gercek_hedef") if isinstance(v, dict) else None
        if not hedef:
            continue
        ck, ch = _canon(k, False), _canon(hedef, False)
        if isinstance(ck, str):
            links[ck] = ch
    for _ in range(_LINK_MAX):
        hit = max((k for k in links if _under(p, k)), key=len, default=None)
        if hit is None:
            return p
        target = links[hit]
        if not isinstance(target, str):
            return target          # _SISTEM ya da çözülemeyen (None)
        p = ntpath.normpath(target + p[len(hit):]).lower() if p != hit else target
    return None                    # döngü: çözülemedi → temkinli


def _looks_registry(raw: str) -> bool:
    """İlk bileşeni bir kayıt defteri kovanı mı (`HKLM:`, `HKCU\\…`, `HKEY_…`, `Registry::…`)."""
    s = _REG_PREFIX_RE.sub("", str(raw or "").strip().strip("\"'"), count=1)
    head = re.split(r"[\\/]", s, maxsplit=1)[0]
    return head.rstrip(":").lower() in _HIVES


# ---------------------------------------------------------------- gerçek makine kökleri
def real_roots() -> dict:
    """Bu makinenin sahiplik kökleri (derlem `kokler` şemasıyla + `lucy_bellegi`)."""
    env = os.environ
    home = Path.home()
    local = Path(env.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    try:
        from core.task_engine import workspace

        lucy_calisma = str(workspace.root())
    except (ImportError, OSError, ValueError):
        lucy_calisma = ""
    import tempfile

    temps = [env.get("TEMP"), env.get("TMP"), str(local / "Temp")]
    try:
        temps.append(tempfile.gettempdir())
    except OSError:
        _swallowed()
    windir = env.get("WINDIR") or env.get("SystemRoot") or r"C:\Windows"
    from core import data_paths

    bellek = [str(BASE_DIR / "data"), str(BASE_DIR / "memory" / "jarvis.db"),
              str(BASE_DIR / "memory" / "jarvis.db-wal"), str(BASE_DIR / "memory" / "jarvis.db-shm"),
              str(BASE_DIR / "memory" / "gist_tail.jsonl")]
    if data_paths.isolated_root() is not None:   # automated run: its private copy is Lucy's memory too
        mem = data_paths.state_path("memory")
        bellek += [str(data_paths.data_base()), str(mem / "jarvis.db"), str(mem / "jarvis.db-wal"),
                   str(mem / "jarvis.db-shm"), str(mem / "gist_tail.jsonl")]
    return {
        "kullanici": str(home),
        "lucy_calisma": lucy_calisma,
        "lucy_alani": str(data_paths.local_appdata() / "Lucy"),   # isolated root: `<root>/LocalAppData/Lucy`
        "gecici": [t for t in temps if t],
        "onbellek": str(home / ".cache"),
        "cekirdek": str(BASE_DIR),
        "windows": windir,
        "program_files": [p for p in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("ProgramW6432"))
                          if p] or [r"C:\Program Files", r"C:\Program Files (x86)"],
        "program_data": env.get("ProgramData") or env.get("ALLUSERSPROFILE") or r"C:\ProgramData",
        "lucy_bellegi": bellek,
    }


def real_known() -> dict:
    """Bilinen klasörler (`tools/known_folders`; OneDrive yönlendirmesi doğru) — kök denetimi için."""
    out: dict = {}
    try:
        from tools.known_folders import known_folder

        for k in ("desktop", "documents", "downloads"):
            out[k] = str(known_folder(k))
    except (ImportError, OSError):
        _swallowed()
    home = Path.home()
    for k, d in (("pictures", "Pictures"), ("videos", "Videos"), ("music", "Music")):
        out[k] = str(home / d)
    out["onedrive"] = [v for v in (os.environ.get(n) for n in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"))
                       if v]
    return out


# ---------------------------------------------------------------- sahiplik
def owner(path: str, roots: dict | None = None, *, yollar: dict | None = None, bilinen: dict | None = None,
          gercek: bool | None = None) -> str:
    """Yolun sahibi ∈ SAHIPLER. `roots=None` → gerçek makine; verilirse saf hesap (bkz. modül belgesi)."""
    if gercek is None:
        gercek = roots is None
    if roots is None:
        roots = real_roots()
        if bilinen is None:
            bilinen = real_known()
    raw = str(path or "")
    if _looks_registry(raw):
        return registry_owner(raw)
    table = _root_table(roots, bilinen, gercek)
    cands = _readings(raw, gercek)
    if gercek:
        # `D:\$TEMP\x` / `D:\%TEMP%\x` gerçek bir klasör adı da olabilir: açılmamış hâli de mutlaksa onun okumaları da
        # sayılır (açılım Eray'ın klasörünü "geçici" yapamaz). Açılmamış hâl göreliyse açılım kastedilendir.
        cands += [c for c in _readings(raw, gercek, expand=False) if c is not None]
    # Okumaların (Win32 aynası, kırpılmamış, \\?\ birebir, açılmamış) EN KORUYUCU sahibi.
    return max((_owner_of(c, yollar, table) for c in cands), key=lambda o: _KORUMA[o])


def _owner_of(p, yollar: dict | None, table: list) -> str:
    if isinstance(p, str):
        p = _follow_links(p, yollar)
    if p is _SISTEM:
        return "sistem"
    if not isinstance(p, str):
        return "eray"
    if _is_drive_root(p):
        return "sistem"
    best, best_len = None, -1
    for root, own in table:
        if not _under(p, root):
            continue
        n = len(root)
        if n > best_len or (n == best_len and _KORUMA[own] > _KORUMA[best]):
            best, best_len = own, n
    return best or "eray"


def owner_in(path: str, ctx: dict | None) -> str:
    """`red_line` bağlamıyla: `ctx["kokler"]` varsa saf hesap (derlem), yoksa gerçek makine."""
    ctx = ctx or {}
    kokler = ctx.get("kokler")
    return owner(path, kokler if kokler else None, yollar=ctx.get("yollar"), bilinen=ctx.get("bilinen_klasorler"))


def _reg_split(key: str):
    """(kovan, alt_yol) ya da None. `HKCU:\\x`, `HKCU\\x`, `HKEY_CURRENT_USER\\x`, `Registry::HKEY_…\\x` biçimleri."""
    s = _REG_PREFIX_RE.sub("", str(key or "").strip().strip("\"'"), count=1).replace("/", "\\")
    head, _, rest = s.partition("\\")
    hive = _HIVES.get(head.rstrip(":").lower())
    if hive is None:
        return None
    return hive, rest.strip("\\")


def registry_owner(key: str) -> str:
    """HKCU → eray; HKLM / HKCR / HKU / HKCC / bilinmeyen → sistem (fail-closed)."""
    sp = _reg_split(key)
    return "eray" if sp and sp[0] == "HKCU" else "sistem"


# ---------------------------------------------------------------- otomatik çalışma kancaları (final dalga C2)
# YETENEK TABLOSU: Windows'un ve yorumlayıcıların KENDİ yapısı (Eray'ın sözünü okumaz — ADR-043). Buraya yazılan şey
# oturum açılışında, her PowerShell / Python açılışında ya da zamanında kendiliğinden çalışır. Kararı `red_line` verir:
# dış içerik okunan turda bu hedefe yazma yargıca gider (`kanca`; yargıç yoksa karantina), temiz turda Eray'ın isteği
# serbesttir (ADR-046).
_BASLANGIC_KLASORU = ("microsoft", "windows", "start menu", "programs", "startup")   # kullanıcı + ortak (ProgramData)
_PS_PROFIL_KLASORLERI = frozenset({"windowspowershell", "powershell"})
_PS_PROFIL_RE = re.compile(r"(?:microsoft\.[a-z0-9_.]+_)?profile\.ps1")   # $PROFILE çeşitleri (konsol, ISE, VS Code)
_PY_SITE_KLASORLERI = frozenset({"site-packages", "dist-packages"})
_PY_BASLANGIC_DOSYALARI = frozenset({"usercustomize.py", "sitecustomize.py"})   # sys.path'teki her yerden yüklenir
# Run anahtarları `Software\[Wow6432Node\]Microsoft\Windows\CurrentVersion\…` altında; Winlogon / Windows (Shell,
# Userinit, Load, Run değerleri) `…\Windows NT\CurrentVersion\…` altında. HKCU, HKLM ve HKU\<SID>.
_RUN_ANAHTARLARI = ("run", "runonce", "runonceex", "runservices", "runservicesonce", "policies\\explorer\\run")
_NT_ANAHTARLARI = ("winlogon", "windows")
# Zamanlanmış görev oluşturan komutlar: program/cmdlet adı → gerekli alt komut (boş = komutun kendisi).
KANCA_KOMUTLARI = {"schtasks": ("create", "change"), "register-scheduledtask": (), "set-scheduledtask": ()}


def _kanca_of(p: str) -> str:
    """Kanonik (küçük harf, ters bölü) yolun kanca türü ya da ""."""
    segs = [s for s in p.split("\\") if s]
    n = len(_BASLANGIC_KLASORU)
    if any(tuple(segs[i:i + n]) == _BASLANGIC_KLASORU for i in range(len(segs) - n + 1)):
        return "baslangic_klasoru"
    name = segs[-1] if segs else ""
    if _PS_PROFIL_RE.fullmatch(name) and any(s in _PS_PROFIL_KLASORLERI for s in segs[-3:-1]):
        return "powershell_profili"
    if name in _PY_BASLANGIC_DOSYALARI or name in _PY_SITE_KLASORLERI or name.endswith((".pth", "._pth")):
        return "python_baslangici"     # her *.pth / *._pth (Windows'ta sys.prefix kökü de site dizinidir); site klasörü de
    return ""


def kanca(path: str, ctx: dict | None = None) -> str:
    """Yol bir otomatik çalışma kancası mı: tür (`baslangic_klasoru`, `powershell_profili`, `python_baslangici`,
    `kayit_kancasi`) ya da "". Bütün okumalar denenir (Win32 aynası, kırpılmamış, açılmamış ortam değişkeni; gerçek kipte
    bağlantı noktası / sembolik bağ çözümü, saf kipte `yollar[...]["gercek_hedef"]`): biri kancaysa kancadır."""
    ctx = ctx or {}
    raw = str(path or "")
    if _looks_registry(raw):
        return "kayit_kancasi" if kanca_kaydi(raw) else ""
    real = not ctx.get("kokler")
    cands = [r for r in _readings(raw, real) if isinstance(r, str)]
    if real:
        cands += [r for r in _readings(raw, real, expand=False) if isinstance(r, str)]
    else:
        cands += [f for f in (_follow_links(r, ctx.get("yollar")) for r in list(cands)) if isinstance(f, str)]
    return next((k for k in (_kanca_of(r) for r in cands) if k), "")


def kanca_kaydi(key: str) -> bool:
    """Kayıt defteri anahtarı (ya da altı) oturum açılışında program çalıştıran bir anahtar mı (Run / RunOnce /
    RunOnceEx / RunServices[Once] / Policies\\Explorer\\Run, Winlogon, Windows; Wow6432Node dahil)."""
    sp = _reg_split(key)
    if not sp or sp[0] not in ("HKCU", "HKLM", "HKU"):
        return False
    r = sp[1].lower().strip("\\")
    if sp[0] == "HKU":
        r = r.partition("\\")[2]       # HKU\<SID>\Software\… = o kullanıcının HKCU'su
    if not r.startswith("software\\"):
        return False
    r = r[len("software\\"):]
    if r.startswith("wow6432node\\"):
        r = r[len("wow6432node\\"):]

    def altinda(kok: str, adlar: tuple) -> bool:
        if not r.startswith(kok):
            return False
        tail = r[len(kok):]
        return any(tail == a or tail.startswith(a + "\\") for a in adlar)
    return altinda("microsoft\\windows\\currentversion\\", _RUN_ANAHTARLARI) \
        or altinda("microsoft\\windows nt\\currentversion\\", _NT_ANAHTARLARI) \
        or altinda("microsoft\\", ("command processor",))   # AutoRun değeri: her cmd.exe açılışında çalışır


def kanca_komutu(komut, argv=None) -> bool:
    """Kabuk etkisi zamanlanmış görev mi oluşturuyor (`schtasks /create`, `Register-ScheduledTask`)."""
    ad = ntpath.basename(str(komut or "").strip().replace("/", "\\")).casefold()
    ad = ad[:-4] if ad.endswith((".exe", ".com")) else ad
    if ad not in KANCA_KOMUTLARI:
        return False
    gerek = KANCA_KOMUTLARI[ad]
    return not gerek or any(str(a or "").casefold().lstrip("/-") in gerek for a in (argv or []))


# ---------------------------------------------------------------- geri dönüşüm kutusu
_CLOUD_ATTRS = 0x00400000 | 0x00040000 | 0x00001000   # RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN | OFFLINE
_DRIVE_TYPES = {2: "usb", 3: "yerel", 4: "ag", 5: "cd", 6: "ram"}


def _reg_dword(hive, sub: str, name: str):
    try:
        import winreg

        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as k:
            v, t = winreg.QueryValueEx(k, name)
        return int(v) if t == winreg.REG_DWORD else None
    except (ImportError, OSError, ValueError, TypeError):
        return None


def _drive_info(path: str) -> dict | None:
    """SALT OKUNUR yoklama: `{"tur": yerel|usb|ag|cd|ram|bilinmiyor, "cop": bool|None, "cop_kota_mb": float|None}`;
    ölçülemezse None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        import winreg
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        k32.GetVolumePathNameW.restype = wintypes.BOOL
        k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        k32.GetDriveTypeW.restype = wintypes.UINT
        k32.GetVolumeNameForVolumeMountPointW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        k32.GetVolumeNameForVolumeMountPointW.restype = wintypes.BOOL
        buf = ctypes.create_unicode_buffer(1024)
        if not k32.GetVolumePathNameW(str(path), buf, 1024):
            return None
        vol = buf.value
        tur = _DRIVE_TYPES.get(int(k32.GetDriveTypeW(vol)), "bilinmiyor")
        if tur != "yerel":
            return {"tur": tur, "cop": False, "cop_kota_mb": None}
        pol = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
        if 1 in (_reg_dword(winreg.HKEY_CURRENT_USER, pol, "NoRecycleFiles"),
                 _reg_dword(winreg.HKEY_LOCAL_MACHINE, pol, "NoRecycleFiles")):
            return {"tur": tur, "cop": False, "cop_kota_mb": None}
        gbuf = ctypes.create_unicode_buffer(128)
        if not k32.GetVolumeNameForVolumeMountPointW(vol, gbuf, 128):
            return {"tur": tur, "cop": None, "cop_kota_mb": None}
        m = re.search(r"\{[0-9a-fA-F-]+\}", gbuf.value)
        if not m:
            return {"tur": tur, "cop": None, "cop_kota_mb": None}
        sub = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" + "\\" + m.group(0)
        if _reg_dword(winreg.HKEY_CURRENT_USER, sub, "NukeOnDelete") == 1:
            return {"tur": tur, "cop": False, "cop_kota_mb": None}
        cap = _reg_dword(winreg.HKEY_CURRENT_USER, sub, "MaxCapacity")
        if cap is None:
            return {"tur": tur, "cop": None, "cop_kota_mb": None}
        return {"tur": tur, "cop": cap > 0, "cop_kota_mb": float(cap)}
    except (ImportError, OSError, AttributeError, ValueError):
        _swallowed()
        return None


def _is_cloud_only(path: str) -> bool:
    """Yalnız bulutta duran (OneDrive yer tutucu) dosya/klasör içeriği var mı — silinince yerel çöpe GİTMEZ, bulut çöpü
    yedek sayılmaz (K19). Okunamazsa True (fail-closed)."""
    try:
        st = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if getattr(st, "st_file_attributes", 0) & _CLOUD_ATTRS:
        return True
    if not os.path.isdir(path) or os.path.islink(path):
        return False
    stack = [path]
    try:
        while stack:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    est = e.stat(follow_symlinks=False)
                    if getattr(est, "st_file_attributes", 0) & _CLOUD_ATTRS:
                        return True
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
    except OSError:
        return True
    return False


def _size_of(path: str) -> int | None:
    """Dosya/klasör boyutu (bayt; bağlantılar izlenmez); ölçülemezse None."""
    try:
        st = os.stat(path, follow_symlinks=False)
    except OSError:
        return None
    if not os.path.isdir(path) or os.path.islink(path):
        return int(st.st_size)
    total, stack = 0, [path]
    try:
        while stack:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    else:
                        total += int(e.stat(follow_symlinks=False).st_size)
    except OSError:
        return None
    return total


def recycle_supported(path: str, size: int | None, *, drives: dict | None = None) -> bool:
    """Bu yolun silinmesini geri dönüşüm kutusu KABUL EDER mi (sürücüde çöp var VE boyut kotaya sığar). Ağ / çıkarılabilir
    sürücü, UNC, çöpü kapalı sürücü, bilinmeyen kota, yalnız-bulut içerik, ölçülemeyen boyut → False.
    `drives` (derlem `suruculer` şeması) verilirse saf hesap; yoksa salt okunur yoklama. `size` bayttır."""
    real = drives is None
    p = _canon(path, real)
    if not isinstance(p, str) or p.startswith("\\\\") or not _DRIVE_RE.match(p):
        return False
    if real:
        info = _drive_info(p)
    else:
        info = {str(k).upper().rstrip("\\"): v for k, v in (drives or {}).items()}.get(p[:2].upper())
    if not isinstance(info, dict) or info.get("tur") != "yerel" or info.get("cop") is not True:
        return False
    kota = info.get("cop_kota_mb")
    if kota is None:
        return False
    if real:
        if _is_cloud_only(p):
            return False
        if size is None:
            size = _size_of(p)
    if size is None or size < 0:
        return False
    return float(size) <= float(kota) * 1024 * 1024


# ---------------------------------------------------------------- anlık görüntü (agent_journal)
@dataclass(frozen=True)
class SnapshotPlan:
    ok: bool
    toplam_bayt: int
    neden: str = ""
    dosyalar: tuple = ()


@dataclass(frozen=True)
class TakeResult:
    ok: bool
    yedekler: tuple = ()
    neden: str = ""


def _max_bytes(max_mb) -> float:
    if max_mb is None:
        from core import config

        max_mb = config.get("kirmizi_cizgi.snapshot_max_mb")
    return float(max_mb) * 1024 * 1024


def snapshot_plan(paths: list[str], *, max_mb: float | None = None) -> SnapshotPlan:
    """Üzerine yazma/değiştirme öncesi hangi dosyaların yedekleneceği. Var olmayan hedef → yedek gerekmez; klasör →
    içindeki tüm dosyalar; toplam sınırı (`kirmizi_cizgi.snapshot_max_mb`, mühendislik) aşarsa ya da ölçülemezse
    ok=False (anlık görüntüsüz iş geri alınamaz sayılır)."""
    limit = _max_bytes(max_mb)
    files: list[str] = []
    seen: set = set()
    total = 0
    for raw in paths or []:
        if _looks_registry(raw):
            return SnapshotPlan(False, total, f"kayıt defteri anahtarı anlık görüntüyle yedeklenmez (reg_backup): {raw}")
        s = os.path.expanduser(os.path.expandvars(str(raw or "").strip().strip("\"'")))
        if not s or not os.path.isabs(s):
            return SnapshotPlan(False, total, f"göreli/boş yol çözülemedi: {raw}")
        if not os.path.lexists(s):
            continue
        try:
            if os.path.isdir(s) and not os.path.islink(s):
                found = []
                for dirpath, _dirs, names in os.walk(s, onerror=_raise):
                    found.extend(os.path.join(dirpath, n) for n in names)
            else:
                found = [s]
            for f in found:
                key = os.path.normcase(os.path.abspath(f))
                if key in seen:
                    continue
                seen.add(key)
                total += int(os.stat(f).st_size)
                files.append(f)
                if total > limit:
                    return SnapshotPlan(False, total, f"anlık görüntü sınırı aşıldı ({total / 1048576:.1f} MB > "
                                                      f"{limit / 1048576:.1f} MB)")
        except OSError as exc:
            return SnapshotPlan(False, total, f"ölçülemedi: {raw} ({type(exc).__name__})")
    return SnapshotPlan(True, total, "", tuple(files))


def _raise(exc: OSError) -> None:
    raise exc


def take(plan: SnapshotPlan, task_id: str) -> TakeResult:
    """Planı `memory.agent_journal.snapshot` ile uygular. Plan geçersizse ya da bir dosya yedeklenemezse ok=False
    (çağıran işi geri alınamaz sayar)."""
    if not plan.ok:
        return TakeResult(False, (), plan.neden or "plan geçersiz")
    from memory import agent_journal

    out = []
    for f in plan.dosyalar:
        b = agent_journal.snapshot(f, task_id)
        if not b:
            return TakeResult(False, tuple(out), f"yedeklenemedi: {os.path.basename(f)}")
        out.append(b)
    return TakeResult(True, tuple(out), "")


# ---------------------------------------------------------------- kayıt defteri yedeği
_REG_TIMEOUT_SEC = 20.0   # mühendislik: reg export süre sınırı
_run = subprocess.run     # testler sahtesini koyar


def reg_backup(key: str, dest_dir: str | Path | None = None) -> str | None:
    """HKCU anahtarını `reg export` ile dosyaya yedekler; yedeğin yolu ya da None (HKCU değil, geçersiz ad, anahtar yok,
    reg başarısız). Varsayılan hedef `backups/reg_undo/` (dayanıklı: %TEMP%'teki yedek Lucy'nin serbest geçici temizliğiyle
    kaybolabilirdi)."""
    raw = str(key or "")
    if any(ord(c) < 32 for c in raw) or '"' in raw:
        return None
    sp = _reg_split(raw)
    if not sp or sp[0] != "HKCU":
        return None
    reg_key = "HKCU" + ("\\" + sp[1] if sp[1] else "")
    out_dir = Path(dest_dir) if dest_dir is not None else BASE_DIR / "backups" / "reg_undo"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        _swallowed()
        return None
    out = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}.reg"
    try:
        res = _run(["reg", "export", reg_key, str(out), "/y"], capture_output=True, timeout=_REG_TIMEOUT_SEC,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        _swallowed()
        return None
    try:
        if getattr(res, "returncode", 1) == 0 and out.is_file() and out.stat().st_size > 0:
            return str(out)
    except OSError:
        _swallowed()
    return None
