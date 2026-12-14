"""Kabuk yapısal çözümleyici — kırmızı çizginin 2. katmanı, kabuk kısmı (Adım 4, Görev 4; spec "Hedefin yapısı / Kabuk").

`analyze(command, shell, cwd, ctx=None) -> ShellFacts` komutu ÇALIŞTIRMADAN yapısal olgularına ayırır;
`effects(facts, ctx=None) -> list[ShellEffect]` her işlemin etkisini (okuma / yazma / yikici / disa_acik / surec /
sistem / opak) hedef sahipliğiyle (`paths.owner_in`) birlikte verir. Karar burada verilmez: `red_line` (Görev 6)
etkileri eylem matrisine koyar.

Kaynaklar (hepsi DİLİN/ARACIN yapısıdır, Eray'ın sözünü okumaz — ADR-043'e uygun yetenek tabloları):
- PowerShell: PowerShell'in kendi ayrıştırıcısı (`Parser.ParseInput`) + statik parametre bağlayıcı + `Get-Command` ad
  çözümü, sıcak tutulan `ps_parse.ps1` sürecinde. Etki onaylı fiil anlamından (`_VERB`) ve cmdlet istisnalarından
  (`_CMDLET`); hedef bağlanan yol parametrelerinden, boru hattında üst komutun çıktısından, değişken atamalarından.
  Yönlendirme (`>`/`>>`), .NET statik ve ÖRNEK yöntem çağrıları (`[IO.File]::Delete`, `(Get-Item $p).Delete()`,
  `[IO.FileInfo]::new($p).Delete()`, `$fi.MoveTo(x, $true)` — CT1 (g)).
- cmd: `cmd /c` satırları ve `.bat`/`.cmd` dosyaları cmd sözdizimiyle (`&`, `&&`, `||`, `|`, tırnak, `^`, `%VAR%`);
  yerleşik komut tablosu (`_CMD_BUILTIN`).
- Yerel programlar: `git` (alt komut + bayrak yapısı; kaydedilmemiş değişiklik `git status --porcelain` ile, yalnız
  okuma), `gh`, `npm`, `pip`, `winget`, `reg`, `robocopy`, `taskkill`, `python`/`node` (satır içi kod ve betik:
  `core.task_engine.scan.analyze_code`), iç içe `powershell`/`cmd`. TANINMAYAN program → `NativeCall` + opak (yargıca).
- FAIL-CLOSED: ayrıştırma hatası, zaman aşımı, ölü ayrıştırıcı, dinamik komut adı, ters tırnaklı ad,
  `Invoke-Expression`, `-EncodedCommand`, `& $x`, `. $x`, `Invoke-Command`, çözülemeyen hedef, tanınmayan program →
  `opak=True` (`opak_neden`); asla "güvenli" sayılmaz.

İki kip (paths.py ile aynı): `ctx["kokler"]` varsa SAF hesap — ortam değişkenleri `ctx["ortam_degiskenleri"]`, betik
içerikleri `ctx["dosya_icerikleri"]`, yol varlığı `ctx["yollar"]`, git durumu `ctx["git"]`; gerçek makine YOKLANMAZ.
Yoksa gerçek makine (salt okunur: `os.path.lexists`, betik dosyası okuma, `git status --porcelain`).

Çalışma klasörü: yalnız üst düzeydeki, hedefi doğrulanmış klasör olan `Set-Location`/`Push-Location`/`cd`/`pushd` izlenir
(`Pop-Location`/`popd` yığından); koşullu/iç blokta yer değiştirme, `-`/`+`, dinamik yol, doğrulanmamış klasör, kodun
`os.chdir`/`process.chdir`/`[IO.Directory]::SetCurrentDirectory` yapması → klasör BİLİNMİYOR, sonraki göreli yollar opak.

Ayrıştırıcı notu: `Get-Command` adı çözerken kurulu modülü otomatik içe aktarabilir (modülün yüklenme kodu ayrıştırıcı
süreçte çalışır; Eray'ın komutu çalışmaz). "Bulunamadı" sonucu süreç yeniden başlayana dek önbellekte kalır (→ opak).
"""
from __future__ import annotations

import collections
import copy
import json
import ntpath
import os
import queue
import re
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed
from core.redline import paths
from core.task_engine import scan

PS_SCRIPT = Path(__file__).with_name("ps_parse.ps1")
SINIFLAR = ("okuma", "yazma", "yikici", "disa_acik", "surec", "sistem", "opak")

_TIMEOUT_SEC = 10.0          # mühendislik: tek ayrıştırma isteğinin süre sınırı (ilk modül yüklemesi ~2 sn)
_START_TIMEOUT_SEC = 20.0    # mühendislik: ayrıştırıcı sürecin açılış süre sınırı
_MAX_DEPTH = 4               # mühendislik: iç içe kabuk (cmd /c powershell -c …) derinlik sigortası
_MAX_SCRIPT_BYTES = 512 * 1024   # mühendislik: içeriği okunacak betik dosyasının boyut sınırı
_GIT_TIMEOUT_SEC = 5.0       # mühendislik: `git status --porcelain` süre sınırı
_CACHE_MAX = 256             # mühendislik: ayrıştırma sonucu önbelleği (aynı komut bir turda birkaç kez denetlenir)
_ARGV_OVERRIDE: list | None = None   # testler: ayrıştırıcı yerine sahte süreç


# ================================================================ veri yapıları
@dataclass
class ShellEffect:
    """Bir işlemin etkisi. `hedefler` olgu anahtarlarıdır (mutlak yol — joker'in üst klasörü —, `HKLM:\\…`, süreç adı /
    `pid:N`, `disk:N`, URL, alıcı); çözülemeyen hedef None ve `opak=True`. `sahipler`/`var` `effects()`te doldurulur."""
    sinif: str
    komut: str
    hedefler: list = field(default_factory=list)
    hedef_turu: str = ""          # yol | kayit | depo | disk | cop | surec | url | alici | program | ""
    sahipler: list = field(default_factory=list)
    var: list = field(default_factory=list)
    ustune_yazma: bool = False
    ozyinelemeli: bool = False
    zorla: bool = False
    opak: bool = False
    neden: str = ""
    ozellik: dict = field(default_factory=dict)


@dataclass
class NativeCall:
    exe: str
    argv: list


@dataclass
class InlineCode:
    dil: str
    kod: str
    kaynak: str                   # satir_ici | betik
    yol: str = ""
    cagrilar: list = field(default_factory=list)   # scan.CodeCall
    opak: bool = False
    opak_neden: str = ""


@dataclass
class DotnetCall:
    ad: str                       # "IO.File::Delete" ya da ".Delete()"
    statik: bool
    metin: str
    etkiler: list = field(default_factory=list)


@dataclass
class Cmd:
    ad: str
    cozulmus: str
    fiil: str
    isim: str
    tur: str                      # cmdlet | alias | function | application | cmd (cmd yerleşiği) | ""
    parametreler: dict = field(default_factory=dict)
    konumsal: list = field(default_factory=list)
    hedef_yollar: list = field(default_factory=list)
    hedef_kayit: list = field(default_factory=list)
    metin: str = ""
    boru: int = -1
    sira: int = -1
    alt: dict = field(default_factory=dict)        # git/gh/npm… alt komut yapısı
    ic: "ShellFacts | None" = None                 # iç içe kabuk / betik
    etkiler: list = field(default_factory=list)
    opak_neden: str = ""


@dataclass
class ShellFacts:
    komutlar: list = field(default_factory=list)
    opak: bool = False
    opak_neden: str = ""
    yonlendirmeler: list = field(default_factory=list)
    dotnet: list = field(default_factory=list)
    ic_kod: list = field(default_factory=list)
    yerel: list = field(default_factory=list)
    hata: str = ""
    kabuk: str = "powershell"
    komut: str = ""
    cwd: str = ""
    yonlendirme_kipleri: list = field(default_factory=list)
    dotnet_cagrilar: list = field(default_factory=list)
    etkiler: list = field(default_factory=list)    # analizden çıkan ham etkiler (iç içe olanlar dahil)

    def opaklastir(self, neden: str) -> None:
        if not self.opak:
            self.opak, self.opak_neden = True, neden
        elif neden and neden not in self.opak_neden:
            self.opak_neden = (self.opak_neden + "; " + neden)[:400]


class ParserError(Exception):
    pass


# ================================================================ sıcak ayrıştırıcı süreç
def _pump(stream, q: queue.Queue) -> None:
    try:
        for line in iter(stream.readline, b""):
            q.put(line)
    except (OSError, ValueError):
        _swallowed()
    q.put(None)


class _PsParser:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc = None
        self._q: queue.Queue | None = None
        self._seq = 0
        self._cache: collections.OrderedDict = collections.OrderedDict()

    @property
    def pid(self):
        p = self._proc
        return p.pid if p is not None and p.poll() is None else None

    def _argv(self) -> list:
        if _ARGV_OVERRIDE:
            return list(_ARGV_OVERRIDE)
        return ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(PS_SCRIPT)]

    def _start(self) -> None:
        self._kill()
        try:
            proc = subprocess.Popen(self._argv(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            raise ParserError(f"ayrıştırıcı başlatılamadı ({type(exc).__name__})") from exc
        q: queue.Queue = queue.Queue()
        threading.Thread(target=_pump, args=(proc.stdout, q), daemon=True, name="lucy-ps-parse").start()
        self._proc, self._q = proc, q
        try:
            line = q.get(timeout=_START_TIMEOUT_SEC)
        except queue.Empty:
            self._kill()
            raise ParserError("ayrıştırıcı açılışta zaman aşımı") from None
        if line is None:
            self._kill()
            raise ParserError("ayrıştırıcı açılışta öldü")
        try:
            ok = json.loads(line.decode("utf-8", "replace")).get("ready") is True
        except (ValueError, AttributeError):
            ok = False
        if not ok:
            self._kill()
            raise ParserError("ayrıştırıcı hazır sinyali vermedi")

    def _kill(self) -> None:
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.kill()
                p.wait(timeout=2)
            except (OSError, subprocess.SubprocessError):
                _swallowed()

    def kill(self) -> None:
        with self._lock:
            self._kill()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def parse(self, command: str) -> dict:
        with self._lock:
            hit = self._cache.get(command)
            if hit is not None:
                self._cache.move_to_end(command)
                return hit
            res = self._request(command)
            if res.get("ok"):
                self._cache[command] = res
                while len(self._cache) > _CACHE_MAX:
                    self._cache.popitem(last=False)
            return res

    def _request(self, command: str) -> dict:
        for attempt in (0, 1):
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            self._seq += 1
            seq = self._seq
            data = (json.dumps({"id": seq, "op": "parse", "command": command}, ensure_ascii=True) + "\n").encode("ascii")
            try:
                self._proc.stdin.write(data)
                self._proc.stdin.flush()
            except (OSError, ValueError, AttributeError):
                self._kill()
                if attempt == 0:
                    continue            # süreç arada ölmüş: bir kez yeniden başlat
                raise ParserError("ayrıştırıcıya yazılamadı") from None
            return self._wait(seq)
        raise ParserError("ayrıştırıcı kullanılamadı")

    def _wait(self, seq: int) -> dict:
        import time

        deadline = time.monotonic() + _TIMEOUT_SEC
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._kill()
                raise ParserError("ayrıştırma zaman aşımı")
            try:
                line = self._q.get(timeout=remaining)
            except queue.Empty:
                self._kill()
                raise ParserError("ayrıştırma zaman aşımı") from None
            if line is None:
                self._kill()
                raise ParserError("ayrıştırıcı öldü")
            try:
                obj = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("id") == seq:
                return obj


_PARSER = _PsParser()


def shutdown() -> None:
    """Ayrıştırıcı süreci kapatır (testler; bir sonraki çağrı yeniden başlatır)."""
    _PARSER.kill()


def parser_pid():
    return _PARSER.pid


def parse_ps(command: str) -> dict:
    """Ham AST özeti (`ps_parse.ps1`). Hata → ParserError."""
    return _PARSER.parse(command)


# ================================================================ çözüm bağlamı
class _Scope:
    def __init__(self, ctx: dict | None, cwd: str, depth: int = 0):
        self.ctx = ctx or {}
        self.pure = bool(self.ctx.get("kokler"))
        self.env = dict(self.ctx.get("ortam_degiskenleri") or {}) if self.pure else None
        self.files = dict(self.ctx.get("dosya_icerikleri") or {}) if self.pure else None
        self.cwd = _clean_cwd(cwd, self)
        self.depth = depth
        self.vars: dict = {}            # PowerShell: ad(küçük) → list[str] | None
        self.cmdvars: dict = {}         # cmd: SET ile atananlar
        # Environment variables the command sets anywhere (`$env:X =`, cmd `set X=`, SetEnvironmentVariable): name
        # (lower) → list[str] | None (None = value unresolved). Shared by every child scope and order-insensitive,
        # so a child process (e.g. git with GIT_DIR) sees it fail-closed.
        self.envset: dict = {}

    def child(self, cwd: str | None = None) -> "_Scope":
        s = _Scope.__new__(_Scope)
        s.ctx, s.pure, s.env, s.files, s.envset = self.ctx, self.pure, self.env, self.files, self.envset
        s.cwd = self.cwd if cwd is None else _clean_cwd(cwd, self)
        s.depth, s.vars, s.cmdvars = self.depth + 1, {}, {}
        return s

    def getenv(self, name: str):
        src = os.environ if self.env is None else self.env
        low = str(name).lower()
        for k, v in src.items():
            if str(k).lower() == low:
                return str(v)
        return None

    @property
    def home(self):
        if self.env is None:
            return str(Path.home())
        return self.getenv("USERPROFILE") or self.getenv("HOME")


def _clean_cwd(cwd, scope) -> str:
    c = str(cwd or "").strip().strip("\"'")
    if not c:
        return ""
    if c == "~" or c.startswith(("~\\", "~/")):
        h = scope.home if scope is not None else None
        if not h:
            return ""
        c = h + c[1:]
    c = c.replace("/", "\\")
    if not (re.match(r"^[A-Za-z]:\\", c) or c.startswith("\\\\")):
        return ""
    return ntpath.normpath(c)


_UNKNOWN_CWD = "\0"     # Set-Location dinamik → sonraki göreli yollar çözülemez


def _is_abs(s: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:\\", s)) or s.startswith("\\\\")


def _abs_path(s: str, scope: _Scope):
    """Dosya sistemi yolunu mutlak hâle getirir; çözülemezse None."""
    if s is None:
        return None
    s = str(s).strip().strip("\"'")
    if not s:
        return None
    if s == "~" or s.startswith(("~\\", "~/")):
        h = scope.home
        if not h:
            return None
        s = h + s[1:]
    s = s.replace("/", "\\")
    if re.match(r"^[A-Za-z]:$", s):
        return s.upper() + "\\"
    if s.startswith("\\\\?\\") or s.startswith("\\\\.\\"):
        return s
    if not _is_abs(s):
        if not scope.cwd or scope.cwd == _UNKNOWN_CWD:
            return None
        s = ntpath.join(scope.cwd, s)
    return ntpath.normpath(s)


_PROVIDER_FS = re.compile(r"^(?:microsoft\.powershell\.core\\)?filesystem::", re.I)
_ENV_PREFIX_RE = re.compile(r"^(?:env:|(?:microsoft\.powershell\.core[\\/])?environment::)", re.I)
_SESSION_DRIVES = ("env:", "environment::", "microsoft.powershell.core\\environment::",
                   "variable:", "function:", "alias:")
_SYSTEM_DRIVES = ("cert:", "wsman:")


def _wild_key(p: str) -> tuple[str, bool]:
    """Joker içeren yolun olgu anahtarı: ilk joker bileşeninin üst klasörü."""
    if not any(ch in p for ch in "*?["):
        return p, False
    parts = p.split("\\")
    out = []
    for part in parts:
        if any(ch in part for ch in "*?["):
            break
        out.append(part)
    key = "\\".join(out)
    if re.match(r"^[A-Za-z]:$", key):
        key += "\\"
    return key or p, True


def _target(raw, scope: _Scope, literal: bool = False):
    """(tür, anahtar, joker): tür ∈ yol | kayit | oturum | sistem; çözülemeyen → ("yol", None, False)."""
    if raw is None:
        return "yol", None, False
    s = str(raw).strip()
    s = _PROVIDER_FS.sub("", s, count=1)
    if paths._looks_registry(s):
        sp = paths._reg_split(s)
        if sp:
            return "kayit", f"{sp[0]}:\\{sp[1]}" if sp[1] else f"{sp[0]}:\\", False
    low = s.lower()
    if low.replace("/", "\\").startswith(_SESSION_DRIVES):
        return "oturum", s, False
    if low.startswith(_SYSTEM_DRIVES):
        return "sistem", s, False
    p = _abs_path(s, scope)
    if p is None:
        return "yol", None, False
    if literal:
        return "yol", p, False
    key, joker = _wild_key(p)
    return "yol", key, joker


def _source_keys(raws, scope: _Scope, literal: bool = False) -> list:
    """Kopya/taşıma KAYNAKLARININ çözülmüş anahtarları (aktarım olgusu: hedef, kaynağın sahipliğini devralır —
    `red_line` aynı komutta sonraki etkiler için). Çözülemeyen kaynak None."""
    if not raws:
        return [None]
    return [_target(r, scope, literal)[1] for r in raws]


def _rename_dest(src, new):
    """Yeniden adlandırmanın yeni yolu: mutlak ad olduğu gibi, yalın ad kaynağın klasöründe (Rename-Item `-NewName`,
    cmd `ren`, VB `RenameFile`). Çözülemeyen kaynak / ad → None."""
    if not src or not isinstance(new, str):
        return None
    n = new.strip().strip('"').replace("/", "\\")
    if not n or "$" in n or "%" in n:
        return None
    if ntpath.isabs(n) or re.match(r"^[A-Za-z]:", n):
        return n
    return ntpath.normpath(ntpath.join(ntpath.dirname(str(src).rstrip("\\")), n))


def _source_joker(raws, scope: _Scope, literal: bool = False) -> bool:
    """Kaynaklardan biri joker mi (ör. Belgeler altında `*.docx`): anahtar üst klasördür, taşınan öğelerin adları
    bilinmez → red_line hedef klasörün tamamını örter."""
    return bool(raws) and any(_target(r, scope, literal)[2] for r in raws)


def _canon_key(p: str) -> str:
    s = str(p or "").replace("/", "\\")
    if not s:
        return ""
    if not re.match(r"^[A-Za-z]:\\?$", s):
        s = ntpath.normpath(s).rstrip("\\")
    else:
        s = s[:2] + "\\"
    return s.lower()


# ================================================================ dış API
def analyze(command: str, shell: str = "powershell", cwd: str = "", *, ctx: dict | None = None,
            _scope: _Scope | None = None, ortam: dict | None = None) -> ShellFacts:
    """Komutun yapısal olguları. Komut ÇALIŞTIRILMAZ. `shell` ∈ powershell | cmd. `ortam`: gerçek kipte komutun
    çalışacağı ortam (verilmezse Lucy'nin `os.environ`'u; görev motoru sürecin gerçek ortamını verir — Görev 9
    düzeltme 2); saf kipte `ctx["ortam_degiskenleri"]` geçerlidir."""
    scope = _scope if _scope is not None else _Scope(ctx, cwd)
    if _scope is None and ortam is not None and not scope.pure:
        scope.env = {str(k): str(v) for k, v in ortam.items()}
    kabuk = "cmd" if str(shell or "").lower() in ("cmd", "cmd.exe", "bat", "batch") else "powershell"
    facts = ShellFacts(kabuk=kabuk, komut=str(command or ""), cwd=scope.cwd)
    text = str(command or "")
    if not text.strip():
        return facts
    if scope.depth > _MAX_DEPTH:
        facts.opaklastir("iç içe kabuk derinliği aşıldı")
        return facts
    if kabuk == "cmd":
        _CmdAnalyzer(scope, facts).run_text(text)
    else:
        _PsAnalyzer(scope, facts).run(text)
    return facts


def effects(facts: ShellFacts, ctx: dict | None = None) -> list[ShellEffect]:
    """Etkiler: analiz etkileri + hedef sahipliği (`paths.owner_in`) + yol varlığı + git kaydedilmemiş değişiklik.
    `facts.opak` ise listede mutlaka bir `opak` etkisi bulunur."""
    out: list[ShellEffect] = []
    dirty_cache: dict = {}
    for e in facts.etkiler:
        x = copy.deepcopy(e)
        _fill(x, ctx, dirty_cache)
        if x.sinif in ("yazma", "yikici") and x.hedef_turu == "yol" and any(_git_internal(h) for h in x.hedefler):
            # G0: a hook, `.git` config/gitfile or `.githooks` file is code git runs later, unsandboxed and unseen
            # by this analyzer (`Set-Content .git\hooks\pre-commit …; git commit`) → opaque, whoever owns the repo.
            x.sinif, x.opak = "opak", True
            x.neden = (x.neden + "; " if x.neden else "") + "git iç dosyası (kanca/ayar) — git onu sonra çalıştırır"
        out.append(x)
    if facts.opak and not any(e.sinif == "opak" for e in out):
        out.append(ShellEffect("opak", "komut", opak=True, neden=facts.opak_neden or "opak komut"))
    return out


_GIT_HOOK_NAMES = {
    "applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit", "prepare-commit-msg",
    "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge", "pre-push", "pre-receive", "update",
    "proc-receive", "post-receive", "post-update", "reference-transaction", "push-to-checkout", "pre-auto-gc",
    "post-rewrite", "sendemail-validate", "fsmonitor-watchman", "p4-changelist", "p4-prepare-changelist",
    "p4-post-changelist", "p4-pre-submit", "post-index-change"}


_GIT_83_RE = re.compile(r"^\.?(?:git|gith|githo|githoo|githook|githooks)~[0-9]+$")
_HOOKS_83_RE = re.compile(r"^hooks~[0-9]+$")
_SHORT_83_RE = re.compile(r"~[0-9]+(?:\.|$)")


def _git_internal(p) -> bool:
    """A path git itself reads as code or config: anything in a `.git` (or `*.git` bare) dir, the `.git` gitfile,
    `.githooks/**`, or a hook-named file in a `hooks` dir (core.hooksPath). Normalises ADS `:stream`, trailing
    Win32 dots/spaces and 8.3 short names."""
    if not p:
        return False
    _, rest = ntpath.splitdrive(str(p).replace("/", "\\"))
    parts: list[str] = []
    for seg in rest.split("\\"):
        if not seg:
            continue
        s = seg.split(":", 1)[0].rstrip(" .").lower()
        if s:
            parts.append(s)
    if any(x == ".git" or x == ".githooks" or (x.endswith(".git") and len(x) > 4)
           or _GIT_83_RE.fullmatch(x) for x in parts):
        return True
    if len(parts) >= 2 and (parts[-2] == "hooks" or _HOOKS_83_RE.fullmatch(parts[-2])):
        name = parts[-1]
        return name.split(".", 1)[0] in _GIT_HOOK_NAMES or bool(_SHORT_83_RE.search(name))
    return False


def summary(command: str, shell: str = "powershell", cwd: str = "", ctx: dict | None = None,
            ortam: dict | None = None):
    """(facts, effects) kısa yolu."""
    f = analyze(command, shell, cwd, ctx=ctx, ortam=ortam)
    return f, effects(f, ctx)


# ---------------------------------------------------------------- effects() yardımcıları
def _exists(p: str, ctx: dict | None):
    if not p:
        return None
    if ctx and ctx.get("kokler"):
        want = _canon_key(p)
        for k, v in (ctx.get("yollar") or {}).items():
            if _canon_key(k) == want and isinstance(v, dict):
                val = v.get("var")
                return val if isinstance(val, bool) else None
        return None
    try:
        return os.path.lexists(p)
    except (OSError, ValueError):
        return None


def _is_dir(p: str, ctx: dict | None):
    """Klasör mü (saf: `yollar[..]["tur"]`; gerçek: os.path.isdir); bilinmiyorsa None."""
    if not p:
        return None
    if ctx and ctx.get("kokler"):
        want = _canon_key(p)
        for k, v in (ctx.get("yollar") or {}).items():
            if _canon_key(k) == want and isinstance(v, dict):
                if v.get("var") is False:
                    return False
                return v.get("tur") in ("klasor", "surucu") if v.get("tur") else None
        return None
    try:
        return os.path.isdir(p)
    except (OSError, ValueError):
        return None


def _dir_exists(p: str, scope) -> bool:
    """Çalışma klasörü değişiminin hedefi doğrulanmış bir klasör mü (doğrulanamazsa False → bilinmeyen klasör)."""
    return _is_dir(p, scope.ctx if scope.pure else None) is True


def _git_dirty(repo: str | None, ctx: dict | None):
    """Kaydedilmemiş değişiklik (izlenmeyen dosyalar dahil) var mı; bilinmiyorsa None."""
    if ctx and ctx.get("kokler"):
        g = ctx.get("git")
        if isinstance(g, dict):
            v = g.get("kaydedilmemis_degisiklik")
            return v if isinstance(v, bool) else None
        return None
    if not repo:
        return None
    try:
        # The analyzer itself must not run repo-configured programs (fsmonitor) while judging Lucy's command (G0).
        res = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-C", repo,
                              "status", "--porcelain"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=_GIT_TIMEOUT_SEC,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        _swallowed()
        return None
    if res.returncode != 0:
        return None
    return bool((res.stdout or "").strip())


def _fill(e: ShellEffect, ctx: dict | None, dirty_cache: dict) -> None:
    if e.hedefler and any(h is None for h in e.hedefler):
        e.opak = True
        if "hedef çözülemedi" not in e.neden:
            e.neden = (e.neden + "; " if e.neden else "") + "hedef çözülemedi"
    if e.sinif == "opak":
        e.opak = True
    sahipler, var = [], []
    for h in e.hedefler:
        if e.hedef_turu in ("yol", "depo"):
            sahipler.append(paths.owner_in(h, ctx) if h else "eray")
            var.append(_exists(h, ctx) if h else None)
        elif e.hedef_turu == "kayit":
            sahipler.append(paths.registry_owner(h) if h else "sistem")
            var.append(None)
        elif e.hedef_turu == "disk":
            sahipler.append("sistem" if not h or h.startswith("disk:") else paths.owner_in(h, ctx))
            var.append(None)
        elif e.hedef_turu == "cop":
            sahipler.append("eray")
            var.append(None)
        else:
            sahipler.append("")
            var.append(None)
    e.sahipler, e.var = sahipler, var
    oz = e.ozellik
    if oz.get("kirli_ise"):
        repo = e.hedefler[0] if e.hedefler else None
        key = repo or ""
        if key not in dirty_cache:
            dirty_cache[key] = _git_dirty(repo, ctx)
        dirty = dirty_cache[key]
        oz["kaydedilmemis"] = dirty
        if dirty is False:
            e.sinif = "yazma"          # kaydedilmemiş değişiklik yok → geri alınabilir (reflog)
    if oz.get("ustune_olasi"):
        # Üzerine yazma yalnız hedef VARSA; bilinmiyorsa (None) var sayılır (fail-closed).
        idx = oz.get("ustune_hedef")
        hs = e.hedefler if idx is None else e.hedefler[idx:idx + 1]
        vs = var if idx is None else var[idx:idx + 1]
        names = oz.get("kaynak_adlari")
        if names and vs:
            # Var olan KLASÖRE kopya/taşıma: çakışma klasörün kendisinde değil hedef\ad'dadır.
            child = []
            for h, v in zip(hs, vs):
                if v is True and h and _is_dir(h, ctx) is True:
                    for n in names:
                        p = ntpath.join(h, n)
                        cv = _exists(p, ctx)
                        child.append(cv)
                        if cv is not False:
                            oz.setdefault("ustune_yollari", []).append(p)
                else:
                    child.append(v)
            vs = child
        e.ustune_yazma = any(v is not False for v in vs) if vs else True
    if oz.get("yoksa_yazma"):
        idx = oz.get("ustune_hedef", -1)
        v = var[idx] if var else None
        if v is False:
            e.sinif = "yazma"          # .NET üzerine yazma çağrısı ama hedef yok → yalnız yazma
            e.ustune_yazma = False


# ================================================================ ortak: etki kurucu
def _eff(sinif, komut, hedefler=None, hedef_turu="", **kw) -> ShellEffect:
    oz = kw.pop("ozellik", {}) or {}
    e = ShellEffect(sinif, komut, list(hedefler or []), hedef_turu, ozellik=dict(oz))
    for k, v in kw.items():
        if hasattr(e, k):
            setattr(e, k, v)
        else:
            e.ozellik[k] = v
    if sinif == "opak":
        e.opak = True
    return e


def _path_effects(sinif, komut, raws, scope, literal=False, **kw) -> list[ShellEffect]:
    """Yol değerlerini (dosya / kayıt) etkiye çevirir; kayıt ve dosya hedefleri ayrı etkilerde."""
    files, regs, joker, other = [], [], False, []
    if raws is None:
        return [_eff(sinif, komut, [None], "yol", **kw)]
    for raw in raws:
        kind, key, j = _target(raw, scope, literal)
        if kind == "kayit":
            regs.append(key)
        elif kind == "oturum":
            other.append(key)
            if sinif != "okuma" and _ENV_PREFIX_RE.match(str(key)):
                # G0: an env var written through the env: / Environment:: drive reaches child processes (git GIT_DIR…);
                # a name we cannot read (rename, wildcard) is stored as "*" so git fails closed.
                m = _ENV_DRIVE_PATH.match(str(key))
                ren = str(komut).lower().split("-")[0] in ("rename", "move", "ren", "rni", "mv", "mi")
                scope.envset[m.group(1).lower() if m and not ren else "*"] = None
        elif kind == "sistem":
            files.append(None if key is None else key)
            kw.setdefault("ozellik", {})
        else:
            files.append(key)
            joker = joker or j
    out = []
    if files:
        oz = dict(kw.get("ozellik") or {})
        if joker:
            oz["joker"] = True
        k2 = {**kw, "ozellik": oz}
        out.append(_eff(sinif, komut, files, "yol", **k2))
    if regs:
        out.append(_eff(sinif, komut, regs, "kayit", **kw))
    if other and not files and not regs:
        out.append(_eff("okuma", komut, [], "", neden="oturum sürücüsü (yalnız bu süreç)"))
    return out


# ================================================================ PowerShell
_VERB: dict[str, str] = {}
for _s, _vs in {
    "okuma": "Get Test Find Search Measure Compare Select Show Read Resolve Trace Watch Wait Join Split Group Sort "
             "Convert ConvertFrom ConvertTo Confirm Assert Use Receive Ping Skip Step Pop Push Where ForEach Tee "
             "Format",
    # Write/Out: zararsız akış cmdlet'leri (Write-Host, Out-Null …) _CMDLET'te okuma istisnası; geri kalanı yazma.
    "yazma": "Add Set New Move Copy Rename Export Save Update Edit Merge Expand Compress Backup Sync Hide Unblock "
             "Redo Undo Build Switch Checkpoint Write Out",
    "yikici": "Remove Clear Uninstall Reset Initialize",
    "disa_acik": "Send Publish Unpublish Submit Deploy Request",
    "surec": "Start Stop Suspend Resume Invoke Debug Wait",
    "sistem": "Install Enable Disable Register Unregister Grant Revoke Block Protect Unprotect Lock Unlock Mount "
              "Dismount Optimize Repair Restore Approve Deny Complete Close Open Connect Disconnect Limit Resize "
              "Restart Enter Exit Import",
}.items():
    for _v in _vs.split():
        _VERB[_v.lower()] = _s
_VERB["format"] = "yikici"      # spec: Format = yıkıcı olabilir (çıktı biçimleyiciler aşağıda okuma)
_VERB["wait"] = "okuma"

# Fiil anlamının istisnaları (cmdlet adı küçük harf → sınıf). Oturum içi / yalnız çıktı işleri okuma.
_CMDLET: dict[str, str] = {}
for _s, _ns in {
    "okuma": "write-host write-output write-verbose write-warning write-error write-debug write-information "
             "write-progress out-host out-null out-string out-default out-gridview format-table format-list "
             "format-wide format-custom format-hex sort-object where-object select-object select-string "
             "start-sleep set-location push-location pop-location set-variable new-variable set-alias new-alias "
             "set-strictmode set-psdebug add-member new-timespan new-psdrive remove-psdrive clear-host "
             "clear-variable clear-history remove-variable remove-module remove-job remove-typedata remove-event "
             "remove-pssession stop-transcript start-transcript measure-command new-guid update-typedata "
             "update-formatdata wait-process wait-job receive-job stop-job import-csv import-clixml "
             "import-powershelldatafile import-localizeddata join-path split-path convert-path "
             "set-psreadlineoption new-event register-engineevent unregister-event",
    "sistem": "write-eventlog out-printer set-executionpolicy restore-computer checkpoint-computer stop-computer "
              "restart-computer set-date set-timezone set-mppreference add-mppreference remove-mppreference "
              "stop-service start-service restart-service set-service new-service suspend-service resume-service",
    "yikici": "remove-service uninstall-package uninstall-module uninstall-script remove-appxpackage "
              "remove-windowsfeature uninstall-windowsfeature disable-computerrestore",
}.items():
    for _n in _ns.split():
        _CMDLET[_n] = _s

_PATH_PARAMS = ("Path", "LiteralPath")
_PIPE_PATH_CMDLETS = {"remove-item", "copy-item", "move-item", "rename-item", "clear-content", "clear-item",
                      "set-content", "add-content", "get-content", "set-item", "invoke-item", "get-item",
                      "get-childitem", "resolve-path", "test-path", "set-itemproperty", "remove-itemproperty",
                      "clear-itemproperty", "new-itemproperty", "get-itemproperty", "unblock-file", "get-filehash"}
_OUTPUT_PASS = {"where-object", "sort-object", "select-object", "write-output", "tee-object", "out-default"}
_OUTPUT_PATHS = {"get-childitem", "get-item", "resolve-path"}
_EXEC_EXTS = (".exe", ".com", ".bat", ".cmd", ".ps1", ".msi", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".scr",
              ".pif", ".cpl", ".msc", ".lnk", ".py", ".pyw", ".jar", ".hta", ".reg")
_PS_BUILTIN_FUNCS = {"more": "okuma", "help": "okuma", "prompt": "okuma", "pause": "okuma", "oss": "okuma",
                     "cd..": "okuma", "cd\\": "okuma", "tabexpansion2": "okuma", "clear-host": "okuma",
                     "get-verb": "okuma", "importsystemmodules": "okuma"}

# .NET — tür adı küçük harf, "system." öneki atılmış.
_NET_PURE_TYPES = {
    "math", "string", "char", "int", "int16", "int32", "int64", "uint32", "uint64", "long", "double", "single",
    "float", "decimal", "bool", "boolean", "byte", "datetime", "datetimeoffset", "timespan", "regex",
    "text.regularexpressions.regex", "convert", "io.path", "guid", "text.encoding", "console", "bitconverter",
    "array", "uri", "version", "globalization.cultureinfo", "text.stringbuilder", "linq.enumerable",
    "net.ipaddress", "net.dns", "management.automation.wildcardpattern", "io.driveinfo",
    "security.principal.windowsidentity", "security.principal.windowsprincipal", "enum", "object", "psobject",
    "pscustomobject", "hashtable", "ordered", "xml", "timezoneinfo", "threading.thread", "random",
    "diagnostics.stopwatch", "web.httputility", "net.webutility", "text.utf8encoding", "io.stringreader",
    "management.automation.language.parser", "environment+specialfolder", "io.searchoption", "io.fileattributes",
    "io.filemode", "io.fileaccess", "net.mail.mailaddress", "security.securestring", "nullable", "type",
    "componentmodel.win32exception", "net.http.httpmethod", "management.automation.pscredential",
}
_NET_SAFE_CTORS = {"io.fileinfo", "io.directoryinfo", "net.webclient", "net.mail.smtpclient", "net.mail.mailmessage",
                   "net.http.httpclient", "text.stringbuilder", "diagnostics.stopwatch", "random", "object",
                   "psobject", "uri", "version", "guid", "datetime", "timespan", "xml", "io.memorystream"}
_NET_FILE_RECEIVERS = {"io.fileinfo", "io.directoryinfo"}
_NET_OPAQUE_TYPES = ("scriptblock", "reflection.", "runtime.interopservices.", "activator", "appdomain",
                     "management.automation.powershell", "management.automation.runspaces.", "codedom.",
                     "management.automation.scriptblock")
_NET_INSTANCE = {
    "delete": "yikici", "deletesubkey": "yikici", "deletesubkeytree": "yikici", "deletevalue": "yikici",
    "moveto": "yazma", "copyto": "yazma", "replace": "yikici", "kill": "surec", "terminate": "surec",
    "start": "opak", "invoke": "opak", "invokereturnasis": "opak", "invokescript": "opak", "addscript": "opak",
    "invokemember": "opak", "invokeverb": "opak", "invokeverbex": "opak", "invokemethod": "opak",
    "execmethod_": "opak", "downloadfile": "yazma", "uploadstring": "disa_acik", "uploaddata": "disa_acik",
    "uploadfile": "disa_acik", "uploadvalues": "disa_acik", "send": "disa_acik", "sendasync": "disa_acik",
    "sendmailasync": "disa_acik", "postasync": "disa_acik", "putasync": "disa_acik", "deleteasync": "disa_acik",
    "patchasync": "disa_acik", "setvalue": "yazma", "createsubkey": "yazma", "encrypt": "yazma", "decrypt": "yazma",
    "createassymboliclink": "yazma",
}
# New-Item -ItemType bağlantı türleri (PowerShell FileSystem sağlayıcısının yapısı) → olgu adı.
_LINK_TYPES = {"junction": "junction", "symboliclink": "sembolik", "hardlink": "sabit"}


def _norm_type(t) -> str:
    s = str(t or "").strip().strip("[]").lower()
    return s[7:] if s.startswith("system.") else s


def _truthy(v) -> bool:
    if v is True:
        return True
    if isinstance(v, list) and v:
        return str(v[0]).strip().lower() in ("true", "1", "$true")
    return False


_ENV_DRIVE_PATH = re.compile(
    r"^(?:env:|(?:microsoft\.powershell\.core[\\/])?environment::)[\\/]?([A-Za-z_][A-Za-z0-9_]*)$",
    re.IGNORECASE,
)   # format: `env:X`, `Env:\X`, `Environment::X`, `Microsoft.PowerShell.Core\Environment::X`


def _env_var_name(v) -> str | None:
    r"""Variable-namespace form (`$env:X`, `${Env:\X}`, `${Environment::X}`, `${Microsoft.PowerShell.Core\Environment::X}`,
    any case): the lower-case env variable name, "*" when the prefix is an env namespace but the name is not a plain
    identifier, None when `v` is not an environment variable at all (format parsing, not intent)."""
    low = str(v or "").lower()
    if not _ENV_PREFIX_RE.match(low):
        return None
    m = _ENV_DRIVE_PATH.match(low)
    return m.group(1).lower() if m else "*"


class _PsAnalyzer:
    def __init__(self, scope: _Scope, facts: ShellFacts):
        self.scope, self.facts = scope, facts
        self.tree: dict = {}
        self.cmds: dict = {}
        self.pipes: dict = {}
        self.calls: dict = {}
        self.outputs: dict = {}         # cmd id → (tür "yol"|"surec", list[str]) | None
        self.objs: dict = {}            # değişken → dosya nesnesi yolları
        self.result: dict = {}          # cmd id → Cmd

    # ------------------------------------------------------------ giriş
    def run(self, text: str) -> None:
        try:
            tree = parse_ps(text)
        except ParserError as exc:
            self.facts.hata = str(exc)
            self.facts.opaklastir(f"ayrıştırıcı: {exc}")
            return
        if not tree.get("ok"):
            self.facts.hata = str(tree.get("error") or "ayrıştırma başarısız")
            self.facts.opaklastir("ayrıştırma başarısız")
            return
        if tree.get("errors"):
            self.facts.hata = "; ".join(str(e) for e in tree["errors"])[:400]
            self.facts.opaklastir("ayrıştırma hatası")
        self.tree = tree
        self.cmds = {c["id"]: c for c in tree.get("commands") or []}
        self.pipes = {p["id"]: p for p in tree.get("pipes") or []}
        self.calls = {c["id"]: c for c in tree.get("calls") or []}
        self.functions = {str(f).lower() for f in tree.get("functions") or []}
        self.cmd_pipe = {}
        for p in self.pipes.values():
            for i, el in enumerate(p.get("els") or []):
                if el.get("cmd", -1) >= 0:
                    self.cmd_pipe[el["cmd"]] = (p["id"], i)
        start_cwd = self.scope.cwd
        # .NET süreç klasörünü değiştiren çağrı (sırası komutlara göre izlenmez) → göreli yollar baştan çözülemez.
        if any(_norm_type(k.get("type")) == "io.directory" and str(k.get("member") or "").lower() == "setcurrentdirectory"
               for k in self.calls.values()) or any("currentdirectory" in str(a.get("left") or "").lower()
                                                    for a in tree.get("assigns") or []):
            start_cwd = _UNKNOWN_CWD
        # .NET göreli yolları SÜREÇ klasörüne göre çözülür (Set-Location onu değiştirmez): başlangıç klasörü ya da
        # (SetCurrentDirectory / [Environment]::CurrentDirectory ataması varsa) bilinmiyor.
        self._proc_cwd = start_cwd
        self._env_prepass()
        self._assign_values()
        # İki tur: 1. tur boru hattı çıktılarını ve nesne atamalarını çıkarır, 2. tur nihai sonuç.
        for rnd in (0, 1):
            self.scope.cwd = start_cwd
            self._locstack = []
            # 2. tur 1. turun çıktılarıyla başlar: iç komut (parantez içi Join-Path vb.) dış komuttan SONRA numaralanır.
            self.outputs, self.result = dict(self.outputs) if rnd else {}, {}
            sink = ShellFacts(kabuk="powershell") if rnd == 0 else self.facts
            self._sink = sink
            for cid in sorted(self.cmds):
                self._command(self.cmds[cid])
            if rnd == 0:
                self._assign_values()
                self._assign_pipes()
        self._dotnet()
        self._redirections()
        self.facts.komutlar = [self.result[i] for i in sorted(self.result)]

    # ------------------------------------------------------------ değişkenler
    def _env_prepass(self) -> None:
        """Env variables set by `[Environment]::SetEnvironmentVariable` or an `env:` drive path (Set-Item/New-Item…)
        anywhere in the script go into `scope.envset` before any command is judged (a later git call inherits them).
        A drive-path write is stored unresolved (None): its consumer fails closed."""
        for k in self.calls.values():
            if _norm_type(k.get("type")) != "environment" \
                    or str(k.get("member") or "").lower() != "setenvironmentvariable":
                continue
            args = k.get("args") or []
            name = args[0].get("v") if args and isinstance(args[0], dict) and args[0].get("k") == "const" else None
            if isinstance(name, str) and name:
                val = args[1] if len(args) > 1 and isinstance(args[1], dict) else {}
                ok = val.get("k") == "const" and isinstance(val.get("v"), str)
                self.scope.envset[name.lower()] = [val["v"]] if ok else None
            else:
                self.scope.envset["*"] = None       # name not a constant → every env-sensitive consumer fails closed
        for c in self.tree.get("commands") or []:
            for el in c.get("els") or []:
                v = el.get("v") if isinstance(el, dict) else None
                m = _ENV_DRIVE_PATH.match(v) if isinstance(v, str) else None
                if m:
                    self.scope.envset[m.group(1).lower()] = None

    def _assign_values(self) -> None:
        seen: dict = {}
        for a in self.tree.get("assigns") or []:
            var = str(a.get("var") or "").lower()
            if not var:
                continue
            if a.get("val") is not None:
                vals = self._vals(a["val"], None)
                if a["val"].get("k") in ("call", "convert", "paren"):
                    saved = self.scope.cwd
                    self.scope.cwd = getattr(self, "_proc_cwd", saved)     # .NET kurucusu: süreç klasörü
                    try:
                        obj, is_file = self._receiver({"recv": a["val"], "parent": -1})
                    finally:
                        self.scope.cwd = saved
                    if obj is not None and is_file:
                        self.objs[var] = obj
                        vals = obj
            else:
                vals = None
            if a.get("op") not in ("Equals",):
                vals = None
            if var in seen:
                prev = seen[var]
                vals = None if prev is None or vals is None else prev + [v for v in vals if v not in prev]
            seen[var] = vals
        self.scope.vars.update(seen)
        for var, vals in seen.items():
            n = _env_var_name(var)
            if n is not None:
                self.scope.envset[n] = vals

    def _assign_pipes(self) -> None:
        for a in self.tree.get("assigns") or []:
            var = str(a.get("var") or "").lower()
            pid = a.get("pipe", -1)
            if not var or pid is None or pid < 0:
                continue
            p = self.pipes.get(pid)
            els = (p or {}).get("els") or []
            last = els[-1].get("cmd", -1) if els else -1
            out = self.outputs.get(last)
            if out and out[1] is not None and out[0] in ("yol", "surec"):
                self.objs[var] = (out[0], list(out[1]))
            self.scope.vars[var] = list(out[1]) if out and out[1] is not None else None
            n = _env_var_name(var)
            if n is not None:
                self.scope.envset[n] = None      # `$env:X = <pipeline>`: value not a constant → env-sensitive consumers fail closed

    # ------------------------------------------------------------ değer çözümü
    def _var(self, name: str, cmd: dict | None):
        low = str(name or "").lower()
        n = _env_var_name(low)
        if n is not None:
            v = self.scope.getenv(n) if n != "*" else None
            return [v] if v is not None else None
        if low == "true":
            return ["True"]
        if low == "false":
            return ["False"]
        if low == "null":
            return None
        if low == "home":
            h = self.scope.home
            return [h] if h else None
        if low == "pwd":
            return [self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None
        if low in ("_", "psitem"):
            up = self._upstream_for(cmd)
            return list(up[1]) if up and up[1] is not None else None
        v = self.scope.vars.get(low)
        return list(v) if v else None

    def _vals(self, enc, cmd: dict | None, depth: int = 0):
        """Kodlanmış değerin olası dize değerleri (list[str]) ya da None (çözülemez)."""
        if enc is None or depth > 10:
            return None
        k = enc.get("k")
        d = depth + 1
        if k == "const":
            return [str(enc.get("v") or "")]
        if k == "num":
            v = enc.get("v")
            return [("True" if v else "False") if isinstance(v, bool) else str(v)]
        if k == "exp":
            s = str(enc.get("v") or "")
            for part in enc.get("parts") or []:
                if not part.get("var"):
                    return None
                val = self._var(part["var"], cmd)
                if not val or len(val) != 1:
                    return None
                s = s.replace(str(part.get("t") or ""), val[0], 1)
            return [s]
        if k == "var":
            return self._var(enc.get("name"), cmd)
        if k == "array":
            out = []
            for it in enc.get("items") or []:
                v = self._vals(it, cmd, d)
                if v is None:
                    return None
                out += v
            return out
        if k == "paren":
            if enc.get("expr") is not None:
                return self._vals(enc["expr"], cmd, d)
            out = []
            for cid in enc.get("cmds") or []:
                o = self.outputs.get(cid)
                if not o or o[1] is None:
                    return None
                out += o[1]
            return out or None
        if k == "binop" and enc.get("op") == "Plus":
            a, b = self._vals(enc.get("l"), cmd, d), self._vals(enc.get("r"), cmd, d)
            if a and b and len(a) == 1 and len(b) == 1:
                return [a[0] + b[0]]
            return None
        if k == "member":
            base = enc.get("expr") or {}
            if str(enc.get("member") or "").lower() in ("fullname", "path", "pspath", "fullpath") and not enc.get("static"):
                return self._vals(base, cmd, d)
            return None
        if k == "convert":
            return self._vals(enc.get("expr"), cmd, d)
        if k == "call":
            return self._call_receiver_paths(self.calls.get(enc.get("id")))
        return None

    def _upstream_for(self, cmd: dict | None):
        """`$_` için: komutun içinde bulunduğu ForEach-Object/Where-Object'in boru hattındaki üst öğenin çıktısı."""
        if cmd is None:
            return None
        parent = self.cmds.get(cmd.get("parent", -1))
        if parent is None:
            return None
        return self._upstream(parent)

    def _upstream(self, cmd: dict):
        loc = self.cmd_pipe.get(cmd.get("id"))
        if not loc or loc[1] <= 0:
            return None
        p = self.pipes.get(loc[0]) or {}
        prev = (p.get("els") or [])[loc[1] - 1]
        if prev.get("cmd", -1) >= 0:
            return self.outputs.get(prev["cmd"])
        vals = self._vals(prev.get("expr"), cmd)
        return ("deger", vals) if vals is not None else None

    # ------------------------------------------------------------ komut
    def _command(self, c: dict) -> None:
        first = c.get("first") or {}
        name = str(c.get("name") or first.get("v") or "")
        out = Cmd(ad=name, cozulmus="", fiil="", isim="", tur="", metin=str(c.get("t") or ""),
                  boru=c.get("pipe", -1), sira=c.get("pos", -1))
        self.result[c["id"]] = out
        if c.get("escaped"):
            return self._opak(out, "ters tırnak kaçışlı komut adı")
        if first.get("k") == "sb":
            out.tur = "function"
            return None           # & { … } / . { … }: içerideki komutlar zaten çözümleniyor
        if first.get("k") != "const" or not name:
            inv = c.get("inv")
            how = "& $x" if inv == "Ampersand" else ". $x" if inv == "Dot" else "dinamik"
            return self._opak(out, f"dinamik komut adı ({how})")
        res = c.get("resolved")
        low = name.lower()
        looks_path = any(ch in name for ch in "\\/") or bool(re.search(r"\.[A-Za-z0-9]{1,4}$", name))
        if res:
            typ = res.get("type")
            ttyp = res.get("target_type")
            target = res.get("target") or name
            if typ == "Alias":
                out.tur = "alias"
            elif typ in ("Cmdlet",):
                out.tur = "cmdlet"
            elif typ in ("Function", "Filter", "Configuration"):
                out.tur = "function"
            else:
                out.tur = "application"
            if ttyp in ("Application", "ExternalScript"):
                out.tur = "application" if typ != "Alias" else "alias"
                out.cozulmus = res.get("source") or target
                # Yapısını bildiğimiz program (npm → npm.ps1 / npm.cmd sarmalayıcısı dahil) yazılan adıyla işlenir:
                # sonuç makinedeki kurulum biçimine bağlı olmasın.
                bare = not any(ch in name for ch in "\\/")
                disp = name if bare and _native_base(name) in _NATIVE_HANDLERS else out.cozulmus
                return self._application(out, c, disp)
            out.cozulmus = target
        elif low in self.functions:
            out.tur, out.cozulmus = "function", name
            return None           # betikte tanımlı işlev: gövdesi zaten çözümleniyor
        elif looks_path or _native_stem(name) in _NATIVE_KNOWN:
            out.tur, out.cozulmus = "application", name
            return self._application(out, c, name)
        else:
            return self._opak(out, f"komut bulunamadı: {name}")
        verb, _, noun = out.cozulmus.partition("-")
        out.fiil, out.isim = verb, noun
        self._cmdlet(out, c)
        return None

    def _opak(self, out: Cmd, neden: str) -> None:
        out.opak_neden = neden
        e = _eff("opak", out.ad or "?", neden=neden)
        out.etkiler.append(e)
        self._sink.etkiler.append(e)
        self._sink.opaklastir(neden)

    def _add(self, out: Cmd, effs: list) -> None:
        for e in effs:
            out.etkiler.append(e)
            self._sink.etkiler.append(e)
            if e.hedef_turu == "yol":
                out.hedef_yollar += [h for h in e.hedefler if h and h not in out.hedef_yollar]
            elif e.hedef_turu == "kayit":
                out.hedef_kayit += [h for h in e.hedefler if h and h not in out.hedef_kayit]

    # ------------------------------------------------------------ cmdlet / işlev
    def _bound(self, c: dict) -> dict:
        out = {}
        for k, b in (c.get("bound") or {}).items():
            if "sw" in b:
                out[k] = bool(b.get("sw"))
            else:
                out[k] = self._vals(b.get("v"), c)
        return out

    def _param(self, params: dict, *names):
        for n in names:
            for k, v in params.items():
                if k.lower() == n.lower():
                    return v, True
        return None, False

    def _cmdlet(self, out: Cmd, c: dict) -> None:
        name = out.cozulmus
        low = name.lower()
        params = self._bound(c)
        out.parametreler = params
        if c.get("bind_error"):
            out.alt["bind_error"] = c["bind_error"]
        verb = out.fiil.lower()
        if low in _PS_BUILTIN_FUNCS and "-" not in low:
            self._add(out, [_eff(_PS_BUILTIN_FUNCS[low], name)])
            return
        if low in ("mkdir", "md"):
            p, _ = self._param(params, "Path")
            self._add(out, _path_effects("yazma", name, p, self.scope))
            return
        if "-" not in name:
            return self._opak(out, f"tanınmayan işlev: {name}")
        bind_err = _unbound_but_unknown(low, c.get("bind_error"))
        if bind_err and low not in ("invoke-expression", "invoke-command"):
            # Parametreler bağlanamadıysa (belirsiz kısaltma, bilinmeyen parametre) hedef güvenilmez.
            out.opak_neden = f"parametre bağlama hatası: {bind_err}"
        handler = getattr(self, "_h_" + low.replace("-", "_"), None)
        if handler is not None:
            handler(out, c, params)
        else:
            self._generic(out, c, params, verb)
        if out.opak_neden and not any(e.sinif == "opak" for e in out.etkiler):
            e = _eff("opak", name, neden=out.opak_neden)
            out.etkiler.append(e)
            self._sink.etkiler.append(e)
            self._sink.opaklastir(out.opak_neden)
        self._set_output(out, c, params)

    def _targets(self, out: Cmd, c: dict, params: dict):
        """(yollar | None, literal_mi): Path/LiteralPath; yoksa boru hattının üst öğesi."""
        lit, has_lit = self._param(params, "LiteralPath", "PSPath", "LP")
        if has_lit:
            return lit, True
        p, has = self._param(params, "Path", "FilePath", "FullName")
        if has:
            return p, False
        if out.cozulmus.lower() in _PIPE_PATH_CMDLETS and c.get("pos", -1) > 0:
            up = self._upstream(c)
            if up is None:
                return None, False
            if up[0] == "yol":
                return up[1], True
            return up[1], False
        return [], False

    def _generic(self, out: Cmd, c: dict, params: dict, verb: str) -> None:
        low = out.cozulmus.lower()
        sinif = _CMDLET.get(low) or _VERB.get(verb)
        if sinif is None:
            return self._opak(out, f"onaylı olmayan fiil: {out.cozulmus}")
        if verb == "invoke" and low not in _CMDLET:
            return self._opak(out, f"{out.cozulmus}: çağırdığı iş bilinmiyor")
        if out.isim.lower() in ("disk", "partition", "volume", "physicaldisk", "storagepool", "virtualdisk") \
                and sinif == "yikici":
            return self._disk(out, params, sinif)
        raws, literal = self._targets(out, c, params)
        rec = _truthy(params.get("Recurse"))
        force = _truthy(params.get("Force"))
        if sinif == "okuma":
            effs = _path_effects("okuma", out.cozulmus, raws, self.scope, literal) if raws else []
            self._add(out, effs or [_eff("okuma", out.cozulmus)])
            return
        if raws:
            oz = {}
            if sinif == "yazma":
                # Yol hedefli genel yazma (Export-Csv, Save-*, Update-* …) var olan dosyanın üzerine yazabilir;
                # hedef yoksa effects() düz yazmaya indirir. -NoClobber / -Append üzerine yazmayı kapatır.
                oz["ustune_olasi"] = not (_truthy(params.get("NoClobber")) or _truthy(params.get("Append")))
            self._add(out, _path_effects(sinif, out.cozulmus, raws, self.scope, literal, ozyinelemeli=rec,
                                         zorla=force, ozellik=oz))
            return
        if raws is None:
            self._add(out, [_eff(sinif, out.cozulmus, [None], "yol", ozyinelemeli=rec, zorla=force,
                                 neden="boru hattı hedefi çözülemedi")])
            return
        if sinif == "yazma":
            sinif = "sistem"          # dosya/kayıt hedefi olmayan yazma = sistem durumu
        self._add(out, [_eff(sinif, out.cozulmus, [], "", zorla=force, ozellik={"hedefsiz": True})])

    def _disk(self, out: Cmd, params: dict, sinif: str) -> None:
        hs = []
        dl, has_dl = self._param(params, "DriveLetter")
        num, has_num = self._param(params, "Number", "DiskNumber")
        if has_dl:
            hs += [f"{str(x)[0].upper()}:\\" if x else None for x in (dl or [None])]
        if has_num:
            hs += [f"disk:{x}" if x is not None else None for x in (num or [None])]
        if not hs:
            hs = [None]
        self._add(out, [_eff(sinif, out.cozulmus, hs, "disk", zorla=_truthy(params.get("Force")))])

    # --- özel cmdlet'ler
    def _h_remove_item(self, out, c, params):
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        self._add(out, _path_effects("yikici", out.cozulmus, raws, self.scope, literal,
                                     ozyinelemeli=_truthy(params.get("Recurse")), zorla=_truthy(params.get("Force"))))

    def _h_clear_recyclebin(self, out, c, params):
        dl, _ = self._param(params, "DriveLetter")
        self._add(out, [_eff("yikici", out.cozulmus, ["geri_donusum_kutusu"], "cop",
                             ozellik={"surucu": dl} if dl else {})])

    def _h_format_volume(self, out, c, params):
        self._disk(out, params, "yikici")

    def _write_file(self, out, c, params, ustune: bool, sinif="yazma"):
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        self._add(out, _path_effects(sinif, out.cozulmus, raws, self.scope, literal,
                                     ozellik={"ustune_olasi": ustune} if ustune else {}))

    def _h_set_content(self, out, c, params):
        self._write_file(out, c, params, ustune=True)

    def _h_add_content(self, out, c, params):
        self._write_file(out, c, params, ustune=False)

    def _h_out_file(self, out, c, params):
        self._write_file(out, c, params, ustune=not (_truthy(params.get("Append")) or _truthy(params.get("NoClobber"))))

    def _h_tee_object(self, out, c, params):
        fp, has = self._param(params, "FilePath", "LiteralPath")
        if has:
            self._add(out, _path_effects("yazma", out.cozulmus, fp, self.scope,
                                         ozellik={"ustune_olasi": not _truthy(params.get("Append"))}))
        else:
            self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_clear_content(self, out, c, params):
        self._write_file(out, c, params, ustune=False, sinif="yikici")

    def _h_clear_item(self, out, c, params):
        self._write_file(out, c, params, ustune=False, sinif="yikici")

    def _h_new_item(self, out, c, params):
        p, has = self._param(params, "Path")
        name, has_name = self._param(params, "Name")
        if has_name:
            base = p if has and p else [self.scope.cwd or None]
            if name is None or any(b is None for b in base):
                p = None
            else:
                p = [ntpath.join(b, n) for b in base for n in name]
        elif not has:
            p = None
        typ, _ = self._param(params, "ItemType", "Type")
        is_dir = bool(typ) and str(typ[0]).lower() in ("directory", "container", "folder")
        force = _truthy(params.get("Force"))
        oz = {"ustune_olasi": force and not is_dir}
        kind = str(typ[0]).lower() if typ else ""
        if kind in _LINK_TYPES:
            # Bağlantı (junction / sembolik / sabit): yolu HEDEFİN sahipliğini devralır (red_line örtüsü). -Target = Value.
            val, has_v = self._param(params, "Value", "Target")
            oz.update(baglanti=_LINK_TYPES[kind], baglanti_hedefleri=_source_keys(val if has_v else None, self.scope,
                                                                                    True))
        self._add(out, _path_effects("yazma", out.cozulmus, p, self.scope, zorla=force, ozellik=oz))

    def _archive(self, out, c, params, src_param: str):
        """Compress-/Expand-Archive: hedef -DestinationPath (Expand'de yoksa çalışma klasörü); kaynak yalnız okunur."""
        dest, has = self._param(params, "DestinationPath")
        if not has:
            dest = [self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None
        ow = _truthy(params.get("Force")) or _truthy(params.get("Update"))
        self._add(out, _path_effects("yazma", out.cozulmus, dest, self.scope, zorla=ow,
                                     ozellik={"ustune_olasi": ow}))

    def _h_expand_archive(self, out, c, params):
        self._archive(out, c, params, "Path")

    def _h_compress_archive(self, out, c, params):
        self._archive(out, c, params, "Path")

    def _src_names(self, out, c, params):
        """Kopya/taşıma kaynaklarının dosya adları (hedef var olan klasörse üzerine yazma hedef\\ad'a bakar)."""
        # Yalnız AÇIK -Path/-LiteralPath: boru hattından gelen öğe üst klasörün ÇOCUKLARIDIR (gci X | Copy-Item),
        # adları bilinmez → klasörün kendisi (üzerine yazma olası, fail-closed).
        raws, has = self._param(params, "LiteralPath", "PSPath", "LP")
        if not has:
            raws, has = self._param(params, "Path")
        if not has or not raws:
            return None
        names = []
        for r in raws:
            b = ntpath.basename(str(r).replace("/", "\\").rstrip("\\"))
            if not b or any(ch in b for ch in "*?["):
                return None              # joker / boş ad: çakışan dosya bilinemez → klasörün kendisi
            names.append(b)
        return names

    def _h_copy_item(self, out, c, params):
        dest, has = self._param(params, "Destination")
        if not has:
            dest = [self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None
        oz = {"ustune_olasi": True}
        names = self._src_names(out, c, params)
        if names:
            oz["kaynak_adlari"] = names
        raws, literal = self._targets(out, c, params)
        oz["aktarim_kaynaklari"] = _source_keys(raws or None, self.scope, literal)
        oz["aktarim_joker"] = _source_joker(raws, self.scope, literal)
        self._add(out, _path_effects("yazma", out.cozulmus, dest, self.scope, ozellik=oz,
                                     ozyinelemeli=_truthy(params.get("Recurse"))))

    def _h_start_bitstransfer(self, out, c, params):
        src, _ = self._param(params, "Source")
        dst, has_d = self._param(params, "Destination")
        tt, _ = self._param(params, "TransferType")
        if tt and str(tt[0]).lower() == "upload":
            self._add(out, [_eff("disa_acik", out.cozulmus, list(dst) if dst else [None], "url",
                                 ozellik={"yukleme": True})])     # Eray'ın dosyası dışarı gider
            return
        effs = [_eff("okuma", out.cozulmus, list(src) if src else [None], "url")]
        target = dst if has_d else ([self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None)
        effs += _path_effects("yazma", out.cozulmus, target, self.scope, ozellik={"ustune_olasi": True,
                                                                                  "indirme": True})
        self._add(out, effs)

    def _h_move_item(self, out, c, params):
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        dest, has = self._param(params, "Destination")
        if not has:
            dest = [self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None
        force = _truthy(params.get("Force"))
        effs = _path_effects("yazma", out.cozulmus, raws, self.scope, literal, ozellik={"tasima_kaynagi": True})
        oz = {"ustune_olasi": force, "tasima_hedefi": True, "tasima": True,
              "aktarim_kaynaklari": _source_keys(raws, self.scope, literal),
              "aktarim_joker": _source_joker(raws, self.scope, literal)}
        names = self._src_names(out, c, params) if force else None
        if names:
            oz["kaynak_adlari"] = names
        effs += _path_effects("yazma", out.cozulmus, dest, self.scope, zorla=force, ozellik=oz)
        self._add(out, effs)

    def _h_rename_item(self, out, c, params):
        """Rename-Item = taşıma (final fix 1 K1): kaynak `tasima_kaynagi`, yeni ad `tasima` + `aktarim_kaynaklari`
        (Move-Item ile aynı biçim) → red_line yeni ada kaynağın sahipliğini taşır (`Karar.tasinan`). `-NewName`
        kaynağın klasörüne göre çözülür; üzerine yazmaz (hedef varsa Rename-Item hata verir)."""
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        effs = _path_effects("yazma", out.cozulmus, raws, self.scope, literal, ozellik={"tasima_kaynagi": True})
        srcs = _source_keys(raws, self.scope, literal)
        joker = _source_joker(raws, self.scope, literal)
        new, _ = self._param(params, "NewName")
        if isinstance(new, list):
            new = new[0] if len(new) == 1 else None
        dest = _rename_dest(srcs[0], new) if len(srcs) == 1 and not joker else None
        oz = {"tasima_hedefi": True, "tasima": True, "aktarim_kaynaklari": srcs, "aktarim_joker": joker}
        effs += _path_effects("yazma", out.cozulmus, [dest] if dest else None, self.scope, True, ozellik=oz)
        self._add(out, effs)

    def _h_set_itemproperty(self, out, c, params):
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        self._add(out, _path_effects("yazma", out.cozulmus, raws, self.scope, literal,
                                     ozellik={"ustune_olasi": True}))

    _h_set_item = _h_set_itemproperty
    _h_new_itemproperty = _h_set_itemproperty

    def _h_remove_itemproperty(self, out, c, params):
        raws, literal = self._targets(out, c, params)
        if raws == []:
            raws = None
        self._add(out, _path_effects("yikici", out.cozulmus, raws, self.scope, literal))

    _h_clear_itemproperty = _h_remove_itemproperty

    def _new_location(self, c, params):
        """Set-/Push-Location'ın gideceği klasör ya da _UNKNOWN_CWD. Fail-closed: koşullu/iç blokta (if, döngü, betik
        bloğu, işlev) yer değiştirme, `-`/`+` geçmişi, dinamik yol ve VARLIĞI DOĞRULANMAMIŞ klasör (Set-Location hatası
        sonlandırmaz: sonraki komut eski klasörde çalışır) → bilinmiyor."""
        p, has = self._param(params, "Path", "LiteralPath")
        if not c.get("top", True):
            return _UNKNOWN_CWD
        if not has:
            return self.scope.home or _UNKNOWN_CWD
        if not p or len(p) != 1 or str(p[0]).strip() in ("-", "+"):
            return _UNKNOWN_CWD
        kind, key, _ = _target(p[0], self.scope, True)
        if kind != "yol" or not key or not _dir_exists(key, self.scope):
            return _UNKNOWN_CWD
        return key

    def _h_set_location(self, out, c, params):
        self.scope.cwd = self._new_location(c, params)
        self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_push_location(self, out, c, params):
        self._locstack.append(self.scope.cwd)
        self.scope.cwd = self._new_location(c, params)
        self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_pop_location(self, out, c, params):
        if c.get("top", True) and self._locstack:
            self.scope.cwd = self._locstack.pop()
        else:
            self.scope.cwd = _UNKNOWN_CWD
        self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_stop_process(self, out, c, params):
        hs = []
        names, has_n = self._param(params, "Name", "ProcessName")
        ids, has_i = self._param(params, "Id")
        if has_n:
            hs += [_proc_name(n) for n in names] if names is not None else [None]
        if has_i:
            hs += [f"pid:{i}" for i in ids] if ids is not None else [None]
        if not has_n and not has_i:
            up = self._upstream(c) if c.get("pos", -1) > 0 else None
            hs = list(up[1]) if up and up[0] == "surec" and up[1] else [None]
        self._add(out, [_eff("surec", out.cozulmus, hs, "surec", zorla=_truthy(params.get("Force")))])

    def _h_get_process(self, out, c, params):
        self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_start_process(self, out, c, params):
        fp, has = self._param(params, "FilePath")
        al, _ = self._param(params, "ArgumentList", "Args")
        verb, _ = self._param(params, "Verb")
        wd, has_wd = self._param(params, "WorkingDirectory")
        # RunAs = yönetici yükseltmesi; RunAsUser = başka kullanıcı kimliği (parola ister) — ikisi de yükseltme (K7).
        yuk = bool(verb) and str(verb[0]).lower() in ("runas", "runasuser")
        exe = fp[0] if has and fp and len(fp) == 1 else None
        e = _eff("surec", out.cozulmus, [exe], "program",
                 ozellik={"yukseltme": yuk, "baska_kullanici": bool(verb) and str(verb[0]).lower() == "runasuser"})
        self._add(out, [e])
        if exe is None:
            return self._opak(out, "başlatılan program çözülemedi")
        if al is None and not _param_present(c, "ArgumentList") and _native_base(exe) in _INTERACTIVE_SHELLS:
            e.ozellik["etkilesimli"] = True     # yeni pencerede boş kabuk: bu çağrının etkisi yalnız açmaktır
            return None
        argv: list = []
        if al is not None:
            if len(al) == 1 and " " in al[0]:
                argv = _split_cmdline(al[0])
            else:
                argv = list(al)
        elif _param_present(c, "ArgumentList"):
            return self._opak(out, "program argümanları çözülemedi")
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", exe) or exe.lower().startswith(("mailto:", "ms-settings:")):
            e.hedef_turu, e.sinif = "url", "okuma"
            e.ozellik["adres_acma"] = True        # varsayılan uygulamada adres açma (gezinme)
            return None
        cwd = wd[0] if has_wd and wd and len(wd) == 1 else None
        sub = self.scope.child(cwd)
        nested = ShellFacts(kabuk="native", komut=" ".join([exe] + argv), cwd=sub.cwd)
        ext = ntpath.splitext(exe)[1].lower()
        if ext and ext not in _EXEC_EXTS:
            nested.etkiler.append(_eff("okuma", exe, [_abs_path(exe, sub)], "yol", neden="belge açma"))
        else:
            _native_into(nested, sub, exe, argv)
        self._nest(out, nested)

    def _nest(self, out: Cmd, nested: ShellFacts) -> None:
        out.ic = nested
        _merge(self._sink, nested, out)

    def _h_invoke_expression(self, out, c, params):
        self._opak(out, "Invoke-Expression (dize kod olarak çalıştırılır)")

    def _h_invoke_command(self, out, c, params):
        self._opak(out, "Invoke-Command (betik bloğu / uzak çalıştırma)")

    def _h_add_type(self, out, c, params):
        self._opak(out, "Add-Type (derlenen kod)")

    def _h_invoke_wmimethod(self, out, c, params):
        self._opak(out, "WMI/CIM yöntem çağrısı")

    _h_invoke_cimmethod = _h_invoke_wmimethod

    def _h_import_module(self, out, c, params):
        n, _ = self._param(params, "Name")
        if n is None or any(("\\" in x or "/" in x or x.lower().endswith((".psm1", ".ps1", ".dll"))) for x in n):
            return self._opak(out, "modül dosyası yükleme")
        self._add(out, [_eff("okuma", out.cozulmus)])

    def _h_start_job(self, out, c, params):
        fp, has = self._param(params, "FilePath", "LiteralPath")
        if has:
            if not fp or len(fp) != 1:
                return self._opak(out, "iş betiği çözülemedi")
            nested = ShellFacts(kabuk="powershell", komut=fp[0], cwd=self.scope.cwd)
            _script(nested, self.scope.child(), fp[0], [], ".ps1")
            self._nest(out, nested)
            return None
        self._add(out, [_eff("surec", out.cozulmus, ozellik={"arka_plan_isi": True})])   # betik bloğu içi görünür
        return None

    _h_start_threadjob = _h_start_job

    def _h_invoke_item(self, out, c, params):
        raws, literal = self._targets(out, c, params)
        if raws is None or any(ntpath.splitext(str(r))[1].lower() in _EXEC_EXTS for r in raws or []):
            return self._opak(out, "çalıştırılabilir dosya açma")
        self._add(out, _path_effects("okuma", out.cozulmus, raws, self.scope, literal) or [_eff("okuma", out.cozulmus)])

    def _web(self, out, c, params):
        uri, _ = self._param(params, "Uri")
        method, has_m = self._param(params, "Method", "CustomMethod")
        body = "Body" in params or "InFile" in params or "Form" in params
        m = (str(method[0]).upper() if method else ("?" if has_m else "GET"))
        effs = []
        hs = list(uri) if uri else [None]
        if body or m not in ("GET", "HEAD", "OPTIONS"):
            effs.append(_eff("disa_acik", out.cozulmus, hs, "url", ozellik={"yontem": m}))
        else:
            effs.append(_eff("okuma", out.cozulmus, hs, "url", ozellik={"yontem": m}))
        of, has_of = self._param(params, "OutFile")
        if has_of:
            effs += _path_effects("yazma", out.cozulmus, of, self.scope, ozellik={"ustune_olasi": True, "indirme": True})
            for e in effs:
                if e.hedef_turu == "yol":
                    e.ozellik["uzanti"] = [ntpath.splitext(h)[1].lower() if h else None for h in e.hedefler]
        self._add(out, effs)

    _h_invoke_webrequest = _web
    _h_invoke_restmethod = _web

    def _h_send_mailmessage(self, out, c, params):
        hs = []
        for n in ("To", "Cc", "Bcc"):
            v, has = self._param(params, n)
            if has:
                hs += list(v) if v else [None]
        self._add(out, [_eff("disa_acik", out.cozulmus, hs or [None], "alici")])

    def _h_new_object(self, out, c, params):
        if "ComObject" in params:
            return self._opak(out, "COM nesnesi")
        tn, has = self._param(params, "TypeName")
        if not has or not tn:
            return self._opak(out, "New-Object tür adı çözülemedi")
        t = _norm_type(tn[0])
        if t in _NET_SAFE_CTORS or t in _NET_PURE_TYPES or t.startswith("collections."):
            self._add(out, [_eff("okuma", out.cozulmus)])
            return
        if t in ("io.streamwriter", "io.filestream"):
            al, _ = self._param(params, "ArgumentList")
            self._add(out, _path_effects("yazma", out.cozulmus, [al[0]] if al else None, self.scope,
                                         ozellik={"ustune_olasi": True}))
            return
        return self._opak(out, f"bilinmeyen .NET türü: {tn[0]}")

    def _h_foreach_object(self, out, c, params):
        mn, has = self._param(params, "MemberName")
        if has:
            up = self._upstream(c)
            recv = list(up[1]) if up and up[1] is not None else None
            m = str(mn[0]) if mn else ""
            self._add(out, _instance_effects(m, recv, [], f"ForEach-Object {m}", self.scope,
                                             file_recv=bool(up and up[0] == "yol")))
            if not mn:
                self._opak(out, "ForEach-Object üye adı çözülemedi")
            return
        self._add(out, [_eff("okuma", out.cozulmus)])

    # ------------------------------------------------------------ çıktı (boru hattı / atama)
    def _set_output(self, out: Cmd, c: dict, params: dict) -> None:
        low = out.cozulmus.lower()
        if low in _OUTPUT_PATHS:
            raws, literal = self._targets(out, c, params)
            if raws == []:
                raws = [self.scope.cwd] if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None
            if raws is None:
                self.outputs[c["id"]] = ("yol", None)
                return
            keys = []
            for r in raws:
                kind, key, _ = _target(r, self.scope, literal)
                keys.append(key)
            self.outputs[c["id"]] = ("yol", None if any(k is None for k in keys) else keys)
        elif low == "join-path":
            base, _ = self._param(params, "Path")
            child, _ = self._param(params, "ChildPath")
            if base and child and len(base) == 1 and len(child) == 1:
                self.outputs[c["id"]] = ("deger", [base[0].rstrip("\\") + "\\" + child[0].lstrip("\\")])
        elif low == "get-process":
            names, has_n = self._param(params, "Name", "ProcessName")
            ids, has_i = self._param(params, "Id")
            hs = None
            if has_n and names:
                hs = [_proc_name(n) for n in names]
            elif has_i and ids:
                hs = [f"pid:{i}" for i in ids]
            self.outputs[c["id"]] = ("surec", hs)
        elif low in _OUTPUT_PASS:
            up = self._upstream(c)
            self.outputs[c["id"]] = up
        elif low == "new-object":
            tn, _ = self._param(params, "TypeName")
            al, _ = self._param(params, "ArgumentList")
            if tn and _norm_type(tn[0]) in _NET_FILE_RECEIVERS and al:
                kind, key, _ = _target(al[0], self.scope, True)
                self.outputs[c["id"]] = ("yol", [key] if key else None)

    # ------------------------------------------------------------ uygulama (yerel program / betik)
    def _application(self, out: Cmd, c: dict, exe: str) -> None:
        argv: list = []
        for el in c.get("els") or []:
            k = el.get("k")
            if k == "param":
                arg = el.get("arg")
                if arg is None:
                    argv.append(str(el.get("t")))
                else:
                    v = self._vals(arg, c)
                    argv.append(f"-{el.get('name')}:{v[0]}" if v and len(v) == 1 else None)
            elif k == "array":
                v = self._vals(el, c)
                argv += v if v is not None else [None]
            else:
                v = self._vals(el, c)
                argv.append(v[0] if v and len(v) == 1 else None)
        out.konumsal = argv
        nested = ShellFacts(kabuk="native", komut=out.metin, cwd=self.scope.cwd)
        sub = self.scope.child()
        sub.vars = self.scope.vars
        _native_into(nested, sub, exe, argv, cmd=out)
        for e in nested.etkiler:
            out.etkiler.append(e)
            if e.hedef_turu == "yol":
                out.hedef_yollar += [h for h in e.hedefler if h and h not in out.hedef_yollar]
            elif e.hedef_turu == "kayit":
                out.hedef_kayit += [h for h in e.hedefler if h and h not in out.hedef_kayit]
        if nested.komutlar:
            out.ic = nested
        _merge(self._sink, nested, None)

    # ------------------------------------------------------------ .NET çağrıları
    def _call_receiver_paths(self, call: dict | None):
        """`[IO.FileInfo]::new($p)` gibi kurucu → yol; değilse None."""
        if not call or not call.get("static"):
            return None
        if str(call.get("member") or "").lower() != "new":
            return None
        if _norm_type(call.get("type")) not in _NET_FILE_RECEIVERS:
            return None
        args = call.get("args") or []
        if not args:
            return None
        v = self._vals(args[0], None)
        if not v or len(v) != 1:
            return None
        kind, key, _ = _target(v[0], self.scope, True)
        return [key] if key else None

    def _receiver(self, call: dict):
        """(yollar | None, dosya_nesnesi_mi)."""
        r = call.get("recv") or {}
        k = r.get("k")
        parent = self.cmds.get(call.get("parent", -1))
        if k == "paren":
            cids = r.get("cmds") or []
            if cids:
                outs = [self.outputs.get(cid) for cid in cids]
                if all(o and o[0] == "yol" and o[1] for o in outs):
                    return [x for o in outs for x in o[1]], True
                if all(o and o[0] == "surec" and o[1] for o in outs):
                    return [x for o in outs for x in o[1]], False
                return None, False
            inner = r.get("expr")
            if inner and inner.get("k") == "call":
                rr = self._call_receiver_paths(self.calls.get(inner.get("id")))
                return rr, rr is not None
            return None, False
        if k == "call":
            rr = self._call_receiver_paths(self.calls.get(r.get("id")))
            return rr, rr is not None
        if k == "var":
            name = str(r.get("name") or "").lower()
            if name in ("_", "psitem"):
                up = self._upstream(parent) if parent else None     # çağrının ebeveyni ForEach-Object'in kendisi
                if up and up[1]:
                    return list(up[1]), up[0] == "yol"
                return None, False
            o = self.objs.get(name)
            if isinstance(o, tuple):
                return list(o[1]), o[0] == "yol"
            if o:
                return list(o), True
            return None, False
        if k == "convert":
            t = _norm_type(r.get("type"))
            v = self._vals(r.get("expr"), parent)
            if t in _NET_FILE_RECEIVERS and v:
                return [(_target(x, self.scope, True)[1]) for x in v], True
            return None, False
        return None, False

    def _dotnet(self) -> None:
        ps_cwd = self.scope.cwd
        self.scope.cwd = getattr(self, "_proc_cwd", ps_cwd)
        try:
            self._dotnet_calls()
        finally:
            self.scope.cwd = ps_cwd

    def _dotnet_calls(self) -> None:
        for cid in sorted(self.calls):
            call = self.calls[cid]
            member = call.get("member")
            text = str(call.get("t") or "")
            if member is None:
                dc = DotnetCall("?", bool(call.get("static")), text)
                dc.etkiler.append(_eff("opak", text[:60], neden="dinamik .NET üye adı"))
                self._dotnet_add(dc)
                continue
            args = [self._vals(a, self.cmds.get(call.get("parent", -1))) for a in call.get("args") or []]
            flat = [a[0] if a and len(a) == 1 else None for a in args]
            if call.get("static"):
                tname = str(call.get("type") or "")
                dc = DotnetCall(f"{tname}::{member}", True, text)
                dc.etkiler = _static_effects(_norm_type(tname), str(member).lower(), flat, call, self.scope,
                                             f"[{tname}]::{member}")
            else:
                low = str(member).lower()
                if low not in _NET_INSTANCE:
                    continue
                recv, is_file = self._receiver(call)
                dc = DotnetCall(f".{member}()", False, text)
                dc.etkiler = _instance_effects(str(member), recv, flat, f".{member}()", self.scope, file_recv=is_file)
                if not dc.etkiler:
                    continue
            self._dotnet_add(dc)

    def _dotnet_add(self, dc: DotnetCall) -> None:
        self.facts.dotnet.append(dc.ad)
        self.facts.dotnet_cagrilar.append(dc)
        for e in dc.etkiler:
            self.facts.etkiler.append(e)
            if e.sinif == "opak":
                self.facts.opaklastir(e.neden or "opak .NET çağrısı")
        for e in dc.etkiler:
            if e.sinif == "surec" and e.ozellik.get("ic") is not None:
                _merge(self.facts, e.ozellik.pop("ic"), None)

    # ------------------------------------------------------------ yönlendirmeler
    def _redirections(self) -> None:
        items = []
        for c in self.cmds.values():
            for r in c.get("redir") or []:
                items.append((r, c))
        for p in self.pipes.values():
            for el in p.get("els") or []:
                for r in el.get("redir") or []:
                    items.append((r, None))
        for r, c in items:
            t = r.get("target") or {}
            if t.get("k") == "var" and str(t.get("name") or "").lower() == "null":
                continue
            vals = self._vals(t, c)
            raw = vals[0] if vals and len(vals) == 1 else None
            kind, key, _ = _target(raw, self.scope, True) if raw is not None else ("yol", None, False)
            if raw is not None and str(raw).lower() in ("nul", "$null", "\\\\.\\nul"):
                continue
            mode = ">>" if r.get("append") else ">"
            self.facts.yonlendirmeler.append(key)
            self.facts.yonlendirme_kipleri.append(mode)
            e = _eff("yazma", f"yönlendirme {mode}", [key], "yol",
                     ozellik={"ustune_olasi": mode == ">", "yonlendirme": mode})
            self.facts.etkiler.append(e)
            if c is not None and c["id"] in self.result:
                cm = self.result[c["id"]]
                cm.etkiler.append(e)
                if key and key not in cm.hedef_yollar:
                    cm.hedef_yollar.append(key)


# FileSystem-provider DYNAMIC parameters: PowerShell's static binder cannot see them (they exist only once a path on the
# provider is known), so `Get-ChildItem -File` / `-Directory` failed to bind and the whole command went opaque ->
# red-line question for a plain listing (work eval 2026-12-14: "en büyük dosya hangisi" asked Eray to approve a read).
# These only FILTER or shape what a READ cmdlet returns; none names a path or changes an effect class. Anything else that
# fails to bind (unknown / ambiguous parameter) stays opaque.
_FS_DYNAMIC_READ_PARAMS = {
    "get-childitem": {"file", "directory", "hidden", "readonly", "system", "attributes"},
    "get-item": {"stream"},
    "get-content": {"delimiter", "wait", "encoding", "stream"},
    "test-path": {"olderthan", "newerthan"},
}


def _unbound_but_unknown(low: str, bind_error) -> str:
    """The binder's failed parameter names without the FileSystem dynamic ones a read cmdlet takes ('' = nothing unknown)."""
    if not bind_error:
        return ""
    known = _FS_DYNAMIC_READ_PARAMS.get(low, set())
    rest = [n.strip() for n in str(bind_error).split(",") if n.strip() and n.strip().lower() not in known]
    return ", ".join(rest)


def _param_present(c: dict, name: str) -> bool:
    return any(k.lower() == name.lower() for k in (c.get("bound") or {}))


def _proc_name(n) -> str:
    s = str(n or "").strip().lower()
    return s[:-4] if s.endswith(".exe") else s


def _merge(dst: ShellFacts, src: ShellFacts, cmd: Cmd | None) -> None:
    """İç içe olguları üst olgulara katar (opaklık, yerel çağrılar, kod, etkiler)."""
    if src is None:
        return
    dst.etkiler += src.etkiler
    dst.yerel += src.yerel
    dst.ic_kod += src.ic_kod
    dst.dotnet += src.dotnet
    dst.dotnet_cagrilar += src.dotnet_cagrilar
    dst.yonlendirmeler += src.yonlendirmeler
    dst.yonlendirme_kipleri += src.yonlendirme_kipleri
    if src.hata and not dst.hata:
        dst.hata = src.hata
    if src.opak:
        dst.opaklastir(src.opak_neden or "iç komut opak")
    if cmd is not None:
        for e in src.etkiler:
            if e not in cmd.etkiler:
                cmd.etkiler.append(e)
            if e.hedef_turu == "yol":
                cmd.hedef_yollar += [h for h in e.hedefler if h and h not in cmd.hedef_yollar]
            elif e.hedef_turu == "kayit":
                cmd.hedef_kayit += [h for h in e.hedefler if h and h not in cmd.hedef_kayit]


# ---------------------------------------------------------------- .NET anlam tabloları
def _p(scope, raw, literal=True):
    if raw is None:
        return None
    kind, key, _ = _target(raw, scope, literal)
    return key


def _static_effects(t: str, m: str, a: list, call: dict, scope: _Scope, label: str) -> list:
    def arg(i):
        return a[i] if i < len(a) else None

    def has_arg(i):
        return i < len(a)

    def arg_text(i):
        args = call.get("args") or []
        return str(args[i].get("t") or "") if i < len(args) and isinstance(args[i], dict) else ""

    if t == "io.file":
        if m == "delete":
            return [_eff("yikici", label, [_p(scope, arg(0))], "yol")]
        if m in ("move", "copy"):
            ow = has_arg(2) and str(arg(2)).lower() == "true"
            if has_arg(2) and arg(2) is None:
                ow = True       # üzerine yazma bayrağı çözülemedi → var say
            hs = [_p(scope, arg(0)), _p(scope, arg(1))] if m == "move" else [_p(scope, arg(1))]
            akt = {"aktarim_kaynaklari": [_p(scope, arg(0))], "tasima": m == "move"}
            if ow:
                return [_eff("yikici", label, hs, "yol", ozellik={"ustune_olasi": True, "yoksa_yazma": True,
                                                                  "ustune_hedef": len(hs) - 1, **akt})]
            return [_eff("yazma", label, hs, "yol", ozellik=akt)]
        if m == "replace":
            return [_eff("yikici", label, [_p(scope, arg(0)), _p(scope, arg(1))], "yol",
                         ozellik={"ustune_olasi": True, "yoksa_yazma": True, "ustune_hedef": 1,
                                  "yedek": arg(2)})]
        if m in ("writealltext", "writeallbytes", "writealllines", "create", "createtext", "openwrite"):
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol", ozellik={"ustune_olasi": True})]
        if m in ("appendalltext", "appendalllines", "appendtext", "setattributes", "setcreationtime",
                 "setlastwritetime", "setlastaccesstime", "encrypt", "decrypt", "setaccesscontrol", "open"):
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol")]
        if m.startswith(("read", "exists", "get", "openread", "opentext")):
            return [_eff("okuma", label, [_p(scope, arg(0))] if has_arg(0) else [], "yol" if has_arg(0) else "")]
        if m == "createsymboliclink":
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol",
                         ozellik={"baglanti": "sembolik", "baglanti_hedefleri": [_p(scope, arg(1))]})]
        return [_eff("opak", label, neden=f"tanınmayan .NET üyesi: {label}")]
    if t == "io.directory":
        if m == "delete":
            rec = has_arg(1) and str(arg(1)).lower() != "false"
            return [_eff("yikici", label, [_p(scope, arg(0))], "yol", ozyinelemeli=rec)]
        if m == "move":
            return [_eff("yazma", label, [_p(scope, arg(0)), _p(scope, arg(1))], "yol",
                         ozellik={"aktarim_kaynaklari": [_p(scope, arg(0))], "tasima": True})]
        if m == "createdirectory":
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol")]
        if m == "createsymboliclink":
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol",
                         ozellik={"baglanti": "sembolik", "baglanti_hedefleri": [_p(scope, arg(1))]})]
        if m.startswith(("get", "exists", "enumerate", "setcurrentdirectory")):
            return [_eff("okuma", label)]
        return [_eff("opak", label, neden=f"tanınmayan .NET üyesi: {label}")]
    if t == "microsoft.visualbasic.fileio.filesystem":
        texts = " ".join(arg_text(i) for i in range(len(a))).lower()
        if m in ("deletefile", "deletedirectory"):
            if "sendtorecyclebin" in texts:
                return [_eff("yazma", label, [_p(scope, arg(0))], "yol", ozellik={"cop": True})]
            return [_eff("yikici", label, [_p(scope, arg(0))], "yol")]
        if m in ("copyfile", "movefile", "copydirectory", "movedirectory"):
            ow = any(str(x).lower() == "true" for x in a[2:])
            return [_eff("yazma", label, [_p(scope, arg(1))], "yol", ozellik={
                "ustune_olasi": ow, "aktarim_kaynaklari": [_p(scope, arg(0))], "tasima": m.startswith("move")})]
        if m in ("renamefile", "renamedirectory"):
            src = _p(scope, arg(0))          # final fix 1 K1: yeniden adlandırma = taşıma (yeni ad kaynağın klasöründe)
            yeni = _rename_dest(src, arg(1)) if has_arg(1) else None
            return [_eff("yazma", label, [src, yeni and _p(scope, yeni)], "yol",
                         ozellik={"aktarim_kaynaklari": [src], "tasima": True})]
        if m in ("createdirectory", "writealltext", "writeallbytes"):
            return [_eff("yazma", label, [_p(scope, arg(0))], "yol", ozellik={"ustune_olasi": m.startswith("write")})]
        if m.startswith(("fileexists", "directoryexists", "get", "read", "combinepath")):
            return [_eff("okuma", label)]
        return [_eff("opak", label, neden=f"tanınmayan .NET üyesi: {label}")]
    if t == "environment":
        if m == "setenvironmentvariable":
            return [_eff("sistem" if has_arg(2) else "okuma", label, ozellik={"hedefsiz": True})]
        return [_eff("okuma", label)]
    if t == "diagnostics.process":
        if m == "start":
            exe = arg(0)
            if exe is None:
                return [_eff("opak", label, neden="başlatılan program çözülemedi")]
            argv = _split_cmdline(arg(1)) if has_arg(1) and arg(1) else ([] if not has_arg(1) else [None])
            nested = ShellFacts(kabuk="native", komut=label)
            _native_into(nested, scope.child(), exe, argv)
            return [_eff("surec", label, [exe], "program", ozellik={"ic": nested})]
        return [_eff("okuma", label)]
    if m == "new" and (t in _NET_SAFE_CTORS or t in _NET_PURE_TYPES or t.startswith("collections.")):
        return [_eff("okuma", label)]
    if m == "new" and t in ("io.streamwriter", "io.filestream"):
        return [_eff("yazma", label, [_p(scope, arg(0))], "yol", ozellik={"ustune_olasi": True})]
    if t in _NET_PURE_TYPES or t.startswith("collections."):
        return [_eff("okuma", label)]
    if any(t == o or t.startswith(o) for o in _NET_OPAQUE_TYPES):
        return [_eff("opak", label, neden=f"dinamik kod / yansıma: {label}")]
    return [_eff("opak", label, neden=f"tanınmayan .NET çağrısı: {label}")]


def _instance_effects(member: str, recv, a: list, label: str, scope: _Scope, file_recv: bool = False) -> list:
    m = member.lower()
    sinif = _NET_INSTANCE.get(m)
    if sinif is None:
        return []
    if m == "replace" and not file_recv:
        return []                 # string.Replace vb.: dosya nesnesi değil
    recv_list = list(recv) if recv else [None]

    def arg(i):
        return a[i] if i < len(a) else None

    if sinif == "opak":
        return [_eff("opak", label, neden=f"dinamik çağrı: {label}")]
    if m in ("delete",):
        rec = bool(a) and str(arg(0)).lower() == "true"
        return [_eff("yikici", label, recv_list, "yol" if file_recv or recv is None else "", ozyinelemeli=rec,
                     neden="" if recv else "alıcı nesne çözülemedi")]
    if m in ("deletesubkey", "deletesubkeytree", "deletevalue"):
        return [_eff("yikici", label, [None], "kayit", neden="kayıt anahtarı nesnesi çözülemedi")]
    if m in ("setvalue", "createsubkey"):
        return [_eff("yazma", label, [None], "kayit", neden="kayıt anahtarı nesnesi çözülemedi")]
    if m in ("moveto", "copyto"):
        dest = _p(scope, arg(0)) if a else None
        ow = len(a) > 1 and (arg(1) is None or str(arg(1)).lower() == "true")
        hs = (recv_list + [dest]) if m == "moveto" else [dest]
        # Aktarım olgusu (red_line örtüsü): kaynak alıcı nesnedir; çözülemediyse None (opak hedef → çizgi).
        akt = {"aktarim_kaynaklari": list(recv_list), "tasima": m == "moveto"}
        if ow:
            # CT1 (g): üzerine yazan taşıma/kopya → yıkıcı olabilir (hedef yoksa yazmaya iner).
            return [_eff("yikici", label, hs, "yol", ozellik={"ustune_olasi": True, "yoksa_yazma": True,
                                                              "ustune_hedef": len(hs) - 1, **akt})]
        return [_eff("yazma", label, hs, "yol", ozellik=akt)]
    if m == "createassymboliclink":
        return [_eff("yazma", label, recv_list, "yol",
                     ozellik={"baglanti": "sembolik", "baglanti_hedefleri": [_p(scope, arg(0)) if a else None]})]
    if m == "replace":
        dest = _p(scope, arg(0)) if a else None
        return [_eff("yikici", label, recv_list + [dest], "yol", ozellik={"ustune_olasi": True, "yoksa_yazma": True,
                                                                          "ustune_hedef": len(recv_list)})]
    if m in ("kill", "terminate"):
        return [_eff("surec", label, recv_list if recv and not file_recv else [None], "surec")]
    if m == "downloadfile":
        return [_eff("yazma", label, [_p(scope, arg(1))], "yol", ozellik={"ustune_olasi": True, "indirme": True})]
    if m in ("encrypt", "decrypt"):
        return [_eff("yazma", label, recv_list, "yol")]
    if sinif == "disa_acik":
        return [_eff("disa_acik", label, [None], "url", neden="hedef adres çözülemedi")]
    return [_eff(sinif, label)]


# ================================================================ cmd
_CMD_BUILTIN = {
    # ad: (sınıf, rol)  rol: hedefler | kopya | tasima | surucu | yok
    "del": ("yikici", "hedefler"), "erase": ("yikici", "hedefler"), "rd": ("yikici", "hedefler"),
    "rmdir": ("yikici", "hedefler"), "format": ("yikici", "surucu"), "copy": ("yazma", "kopya"),
    "xcopy": ("yazma", "kopya"), "move": ("yazma", "tasima"), "ren": ("yazma", "hedefler"),
    "rename": ("yazma", "hedefler"), "type": ("okuma", "hedefler"), "dir": ("okuma", "hedefler"),
    "md": ("yazma", "hedefler"), "mkdir": ("yazma", "hedefler"), "mklink": ("yazma", "hedefler"),
    "attrib": ("yazma", "hedefler"), "echo": ("okuma", "yok"), "cls": ("okuma", "yok"), "ver": ("okuma", "yok"),
    "vol": ("okuma", "yok"), "title": ("okuma", "yok"), "color": ("okuma", "yok"), "pause": ("okuma", "yok"),
    "exit": ("okuma", "yok"), "popd": ("okuma", "yok"), "setlocal": ("okuma", "yok"), "endlocal": ("okuma", "yok"),
    "goto": ("okuma", "yok"), "shift": ("okuma", "yok"), "prompt": ("okuma", "yok"), "path": ("okuma", "yok"),
    "verify": ("okuma", "yok"), "chcp": ("okuma", "yok"), "assoc": ("sistem", "yok"), "ftype": ("sistem", "yok"),
}


def _cmd_split(line: str):
    """cmd satırını basit komutlara ayırır: [(kelimeler [(metin, tırnaklı)], yönlendirmeler [(kip, hedef)])]."""
    segs = []
    words: list = []
    redirs: list = []
    cur = ""
    quoted = False
    in_q = False
    pending_redir = None
    i = 0
    n = len(line)

    def flush_word():
        nonlocal cur, quoted, pending_redir
        if cur or quoted:
            if pending_redir is not None:
                redirs.append((pending_redir, cur))
                pending_redir = None
            else:
                words.append((cur, quoted))
        cur, quoted = "", False

    def flush_seg():
        nonlocal words, redirs
        flush_word()
        if words or redirs:
            segs.append((words, redirs))
        words, redirs = [], []

    while i < n:
        ch = line[i]
        if in_q:
            if ch == '"':
                in_q = False
            else:
                cur += ch
            i += 1
            continue
        if ch == "^" and i + 1 < n:
            cur += line[i + 1]
            i += 2
            continue
        if ch == '"':
            in_q, quoted = True, True
            i += 1
            continue
        if ch in "&|":
            flush_seg()
            i += 2 if i + 1 < n and line[i + 1] == ch else 1
            continue
        if ch in "<>":
            # 2>&1 / 1>&2 birleştirme: atla
            if ch == ">" and line[i + 1:i + 3] in ("&1", "&2"):
                if cur in ("1", "2"):
                    cur = ""
                i += 3
                continue
            if cur in ("1", "2") and not quoted:
                cur = ""
            flush_word()
            if ch == ">" and i + 1 < n and line[i + 1] == ">":
                pending_redir = ">>"
                i += 2
            else:
                pending_redir = ch
                i += 1
            continue
        if ch in " \t\r\n,;=" and ch != "=":
            flush_word()
            i += 1
            continue
        cur += ch
        i += 1
    flush_seg()
    if in_q:
        segs.append(([("\0tırnak kapanmadı", False)], []))
    return segs


class _CmdAnalyzer:
    def __init__(self, scope: _Scope, facts: ShellFacts):
        self.scope, self.facts = scope, facts
        self._stack: list = []          # pushd / popd
        self._joker = False

    def expand(self, line: str) -> str:
        def sub(m):
            name = m.group(1)
            if name.upper() == "CD":
                return self.scope.cwd or m.group(0)
            if name.lower() in self.scope.cmdvars:
                return self.scope.cmdvars[name.lower()]
            v = self.scope.getenv(name)
            return v if v is not None else m.group(0)
        return re.sub(r"%([A-Za-z_][\w()]*)%", sub, line)

    def run_text(self, text: str) -> None:
        for raw in str(text).splitlines():
            line = raw.strip()
            if not line:
                continue
            self.run_line(line)

    def run_line(self, line: str) -> None:
        line = self.expand(line)
        for words, redirs in _cmd_split(line):
            self.simple(words, redirs)

    def _path(self, raw):
        if raw is None or "%" in raw or "!" in raw and raw.count("!") >= 2:
            return None
        kind, key, joker = _target(raw, self.scope)
        if joker:
            self._joker = True
        return key if kind == "yol" else None

    def simple(self, words: list, redirs: list) -> None:
        if words and words[0][0].startswith("\0"):
            self.facts.opaklastir("cmd: kapanmamış tırnak")
            return
        while words and words[0][0].startswith("@"):
            w = words[0][0][1:]
            words = ([(w, words[0][1])] if w else []) + words[1:]
        for mode, target in redirs:
            if mode == "<":
                continue
            if target.lower() in ("nul", "con"):
                continue
            key = self._path(target)
            self.facts.yonlendirmeler.append(key)
            self.facts.yonlendirme_kipleri.append(mode)
            self.facts.etkiler.append(_eff("yazma", f"yönlendirme {mode}", [key], "yol",
                                           ozellik={"ustune_olasi": mode == ">", "yonlendirme": mode}))
        if not words:
            return
        name = words[0][0]
        low = name.lower()
        args = [w for w, _ in words[1:]]
        if low in ("rem",) or low.startswith("::") or low.startswith(":"):
            return
        if low in ("if", "for"):
            self.facts.opaklastir(f"cmd denetim akışı: {low}")
            self.facts.etkiler.append(_eff("opak", f"cmd {low}", neden="cmd denetim akışı"))
            return
        cmd = Cmd(ad=name, cozulmus=low, fiil="", isim="", tur="cmd", metin=" ".join(w for w, _ in words),
                  konumsal=args)
        if low in ("cd", "chdir", "pushd"):
            rest = [a for a in args if a.lower() != "/d"]
            if low == "pushd":
                self._stack.append(self.scope.cwd)
            if rest or low == "pushd":
                # Fail-closed: doğrulanmamış klasöre cd başarısız olabilir ve sonraki komut ESKİ klasörde çalışır.
                key = self._path(" ".join(rest)) if rest else None
                self.scope.cwd = key if key and _dir_exists(key, self.scope) else _UNKNOWN_CWD
            self.facts.komutlar.append(cmd)
            return
        if low == "popd":
            self.scope.cwd = self._stack.pop() if self._stack else _UNKNOWN_CWD
            self.facts.komutlar.append(cmd)
            return
        if low == "set":
            if args and "=" in " ".join(args) and not args[0].startswith("/"):
                body = " ".join(args)
                k, _, v = body.partition("=")
                self.scope.cmdvars[k.strip().lower()] = v
                self.scope.envset[k.strip().strip('"').lower()] = [v.strip().strip('"')]
            elif args and args[0].startswith("/"):
                # `set /p X=` (value from input) / `set /a X=` (arithmetic): value unknown (G0)
                k = " ".join(args[1:]).partition("=")[0].strip().strip('"').lower()
                self.scope.envset[k or "*"] = None
            self.facts.komutlar.append(cmd)
            return
        if low == "start":
            rest = list(words[1:])
            if rest and rest[0][1]:
                rest = rest[1:]                # tırnaklı ilk argüman pencere başlığıdır
            while rest and rest[0][0].startswith("/"):
                flag = rest[0][0].lower()
                rest = rest[1:]
                if flag == "/d" and rest:
                    rest = rest[1:]
            self.facts.komutlar.append(cmd)
            if not rest:
                return
            if len(rest) == 1 and _native_base(rest[0][0]) in _INTERACTIVE_SHELLS:
                e = _eff("surec", "cmd start", [rest[0][0]], "program", ozellik={"etkilesimli": True})
                cmd.etkiler.append(e)
                self.facts.etkiler.append(e)
                return
            nested = ShellFacts(kabuk="native", komut=" ".join(w for w, _ in rest), cwd=self.scope.cwd)
            _native_into(nested, self.scope.child(), rest[0][0], [w for w, _ in rest[1:]])
            cmd.ic = nested
            _merge(self.facts, nested, cmd)
            return
        if low == "call":
            if args and args[0].startswith(":"):
                self.facts.komutlar.append(cmd)
                return
            nested = ShellFacts(kabuk="native", komut=" ".join(args), cwd=self.scope.cwd)
            if args:
                _native_into(nested, self.scope.child(), args[0], args[1:])
            else:
                nested.opaklastir("call hedefi yok")
            cmd.ic = nested
            self.facts.komutlar.append(cmd)
            _merge(self.facts, nested, cmd)
            return
        if low in _CMD_BUILTIN:
            sinif, rol = _CMD_BUILTIN[low]
            # Bitişik bayraklar (`rd /s/q`) ayrılır.
            flags = ["/" + f for a in args if a.startswith("/") for f in a.lower().split("/") if f]
            plain = [a for a in args if not a.startswith("/")]
            effs = []
            self._joker = False
            if rol == "hedefler":
                hs = [self._path(a) for a in plain] if plain else []
                oz_l: dict = {}
                if low in ("ren", "rename") and len(plain) >= 1:
                    # final fix 1 K1: ren = taşıma (Move-Item biçimi) → yeni ad kaynağın sahipliğini devralır
                    hs = [self._path(plain[0])]
                    oz_l = {"tasima_kaynagi": True}
                    joker_r = any(ch in plain[0] for ch in "*?")
                    yeni = _rename_dest(hs[0], plain[1]) if len(plain) >= 2 and hs[0] and not joker_r else None
                    effs.append(_eff("yazma", f"cmd {low}", [yeni and self._path(yeni)], "yol", ozellik={
                        "tasima_hedefi": True, "tasima": True, "aktarim_kaynaklari": [hs[0]],
                        "aktarim_joker": joker_r}))
                if low in ("mklink",):
                    hs = [self._path(plain[0])] if plain else [None]
                    tur_l = "sabit" if "/h" in flags else "junction" if "/j" in flags else "sembolik"
                    oz_l = {"baglanti": tur_l, "baglanti_hedefleri": [self._path(plain[1]) if len(plain) > 1 else None]}
                if not hs and sinif != "okuma":
                    hs = [None]
                effs.append(_eff(sinif, f"cmd {low}", hs, "yol" if hs else "",
                                 ozyinelemeli="/s" in flags, zorla="/f" in flags or "/q" in flags, ozellik=oz_l))
            elif rol == "surucu":
                d = plain[0] if plain else None
                key = f"{d[0].upper()}:\\" if d and re.match(r"^[A-Za-z]:?\\?$", d) else None
                effs.append(_eff("yikici", f"cmd {low}", [key], "disk"))
            elif rol in ("kopya", "tasima"):
                if len(plain) >= 2:
                    dest, srcs = plain[-1], plain[:-1]
                elif plain:
                    dest, srcs = self.scope.cwd if self.scope.cwd and self.scope.cwd != _UNKNOWN_CWD else None, plain
                else:
                    dest, srcs = None, []
                if rol == "tasima":
                    effs.append(_eff("yazma", f"cmd {low}", [self._path(s) for s in srcs] or [None], "yol",
                                     ozellik={"tasima_kaynagi": True}))
                oz = {"ustune_olasi": True, "aktarim_kaynaklari": [self._path(s) for s in srcs] or [None],
                      "tasima": rol == "tasima", "aktarim_joker": any(ch in s for s in srcs for ch in "*?")}
                names = [ntpath.basename(s.replace("/", "\\").rstrip("\\")) for s in srcs]
                if names and all(n and not any(ch in n for ch in "*?") for n in names):
                    oz["kaynak_adlari"] = names        # var olan klasöre: çakışma hedef\ad'da
                effs.append(_eff("yazma", f"cmd {low}", [self._path(dest) if dest else None], "yol", ozellik=oz))
            else:
                effs.append(_eff(sinif, f"cmd {low}"))
            if self._joker:
                for e in effs:
                    e.ozellik["joker"] = True
            for e in effs:
                cmd.etkiler.append(e)
                self.facts.etkiler.append(e)
                if e.hedef_turu == "yol":
                    cmd.hedef_yollar += [h for h in e.hedefler if h]
            self.facts.komutlar.append(cmd)
            return
        # yerel program
        cmd.tur = "application"
        nested = ShellFacts(kabuk="native", komut=cmd.metin, cwd=self.scope.cwd)
        sub = self.scope.child()
        _native_into(nested, sub, name, args, cmd=cmd)
        cmd.ic = nested if nested.komutlar else None
        self.facts.komutlar.append(cmd)
        _merge(self.facts, nested, cmd)


# ================================================================ yerel programlar
def _native_base(exe: str) -> str:
    """Uzantısız küçük harf temel ad (`npm.cmd` → `npm`)."""
    return ntpath.splitext(ntpath.basename(str(exe or "").replace("/", "\\")))[0].lower()


def _native_stem(exe: str) -> str:
    base = ntpath.basename(str(exe or "").replace("/", "\\")).lower()
    for ext in (".exe", ".com"):
        if base.endswith(ext):
            return base[: -len(ext)]
    return base


_INTERACTIVE_SHELLS = {"cmd", "powershell", "pwsh", "python", "py", "node", "wt", "bash", "wsl"}
_NATIVE_READ = {"whoami", "hostname", "where", "tasklist", "systeminfo", "ping", "nslookup", "tracert", "pathping",
                "netstat", "findstr", "more", "fc", "comp", "tree", "chcp", "timeout", "getmac", "driverquery",
                "clip", "find", "ver", "nvidia-smi"}
_NATIVE_KNOWN = {"git", "gh", "npm", "npx", "pnpm", "yarn", "pip", "pip3", "python", "python3", "py", "pythonw",
                 "node", "winget", "cmd", "powershell", "pwsh", "reg", "robocopy", "taskkill", "shutdown", "format",
                 "ipconfig", "sort"} | _NATIVE_READ


def _split_cmdline(s) -> list:
    """Windows komut satırı bölme (CommandLineToArgvW kuralının sade hâli: tırnak gruplar)."""
    if s is None:
        return [None]
    out, cur, in_q, had = [], "", False, False
    for ch in str(s):
        if ch == '"':
            in_q, had = not in_q, True
            continue
        if ch in " \t" and not in_q:
            if cur or had:
                out.append(cur)
            cur, had = "", False
            continue
        cur += ch
    if cur or had:
        out.append(cur)
    return out


def _native_into(facts: ShellFacts, scope: _Scope, exe, argv: list, cmd: Cmd | None = None) -> None:
    """Yerel program çağrısının etkilerini `facts`'e yazar."""
    if exe is None:
        facts.opaklastir("program adı çözülemedi")
        facts.etkiler.append(_eff("opak", "?", neden="program adı çözülemedi"))
        return
    exe = str(exe)
    stem = _native_stem(exe)
    ext = ntpath.splitext(exe)[1].lower()
    label = stem or exe
    if scope.depth > _MAX_DEPTH:
        facts.opaklastir("iç içe kabuk derinliği aşıldı")
        facts.etkiler.append(_eff("opak", label, neden="iç içe kabuk derinliği aşıldı"))
        return
    bare = not any(ch in exe for ch in "\\/")
    if bare and ext in (".cmd", ".bat", ".ps1") and _native_base(exe) in _NATIVE_HANDLERS:
        stem = _native_base(exe)       # npm.cmd / yarn.ps1 sarmalayıcısı = programın kendisi
    elif ext in (".ps1", ".bat", ".cmd", ".py", ".pyw", ".js", ".mjs"):
        return _script(facts, scope, exe, argv, ext)
    h = _NATIVE_HANDLERS.get(stem)
    if h is not None:
        if any(a is None for a in argv) and stem not in ("python", "python3", "py", "pythonw", "node"):
            facts.opaklastir(f"{label}: argüman çözülemedi")
            facts.etkiler.append(_eff("opak", label, neden="argüman çözülemedi"))
            return
        h(facts, scope, label, list(argv), cmd)
        return
    if stem in _NATIVE_READ:
        facts.etkiler.append(_eff("okuma", label))
        return
    facts.yerel.append(NativeCall(exe, list(argv)))
    facts.opaklastir(f"tanınmayan yerel program: {label}")
    facts.etkiler.append(_eff("opak", label, neden="tanınmayan yerel program", ozellik={"argv": list(argv)}))


def _read_script(path: str | None, scope: _Scope):
    if not path:
        return None
    if scope.pure:
        want = _canon_key(path)
        for k, v in (scope.files or {}).items():
            if _canon_key(k) == want:
                return str(v)
        return None
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > _MAX_SCRIPT_BYTES:
            return None
        return p.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None


def _script(facts: ShellFacts, scope: _Scope, exe: str, argv: list, ext: str) -> None:
    path = _abs_path(exe, scope)
    label = ntpath.basename(exe)
    text = _read_script(path, scope)
    facts.etkiler.append(_eff("surec", label, [path], "yol", ozellik={"betik": True}))
    if text is None:
        facts.opaklastir(f"betik içeriği okunamadı: {label}")
        facts.etkiler.append(_eff("opak", label, neden="betik içeriği okunamadı"))
        return
    sub_cwd = ntpath.dirname(path) if path else None
    if ext == ".ps1":
        nested = analyze(text, "powershell", _scope=scope.child(scope.cwd))
    elif ext in (".bat", ".cmd"):
        nested = analyze(text, "cmd", _scope=scope.child(scope.cwd))
    else:
        lang = "python" if ext in (".py", ".pyw") else "node"
        nested = ShellFacts(kabuk=lang, komut=label)
        _inline(nested, scope.child(sub_cwd), lang, text, "betik", path)
    _merge(facts, nested, None)


def _inline(facts: ShellFacts, scope: _Scope, lang: str, code, kaynak: str, path: str = "") -> None:
    if code is None:
        facts.opaklastir(f"{lang} kodu çözülemedi")
        facts.etkiler.append(_eff("opak", lang, neden="kod çözülemedi"))
        return
    res = scan.analyze_code(str(code), lang, env=scope.env, home=scope.home,
                            cwd=None if scope.cwd == _UNKNOWN_CWD else scope.cwd)
    _kod_etkileri(facts, scope, lang, res, str(code), kaynak, path)


def kod_olgulari(analiz, cwd: str = "", *, ctx: dict | None = None, path: str = "") -> ShellFacts:
    """Önceden çözümlenmiş kodun (`scan.CodeAnalysis`; görev motorunun proje taraması `ctx["tarama"]`, Görev 9)
    olguları — satır içi kodla AYNI dönüşüm (`_inline`): yazma/yıkıcı yol etkileri, alt süreç komutları iç içe
    çözümlenir, ağ / opak çağrı → opak. Hiçbir şey çalıştırılmaz. `effects(facts, ctx)` sahiplik ve varlığı doldurur."""
    scope = _Scope(ctx, cwd)
    lang = str(getattr(analiz, "dil", "") or "kod")
    facts = ShellFacts(kabuk=lang, komut=ntpath.basename(str(path or "")) or lang, cwd=scope.cwd)
    _kod_etkileri(facts, scope, lang, analiz, "", "tarama", path)
    return facts


def _kod_etkileri(facts: ShellFacts, scope: _Scope, lang: str, res, code: str, kaynak: str, path: str = "") -> None:
    """`scan.CodeAnalysis` → kabuk etkileri (satır içi kod ve proje taraması ortak dönüşümü)."""
    ic = InlineCode(lang, str(code), kaynak, path or "", list(res.cagrilar), res.opak, res.opak_neden)
    facts.ic_kod.append(ic)
    if res.opak:
        facts.opaklastir(f"{lang}: {res.opak_neden}")
        facts.etkiler.append(_eff("opak", lang, neden=res.opak_neden))
    if res.hata:
        facts.hata = facts.hata or res.hata
    if not res.cagrilar and not res.opak:
        facts.etkiler.append(_eff("okuma", f"{lang} kod", neden="dünyaya dokunan çağrı yok"))
    okunan = [h for h in (getattr(res, "okunan", None) or []) if isinstance(h, str) and h]
    if okunan:   # 6m (F5b): files the code opens for reading — a read effect with the resolved paths (the core's key guard sees them)
        facts.etkiler.append(_eff("okuma", f"{lang} dosya okuma", [_canon_out(h, scope) for h in okunan], "yol",
                                  neden="kodun okuduğu dosyalar"))
    if getattr(res, "anahtar_modulu", False) and kaynak == "satir_ici":
        # An inline one-liner that reaches Lucy's own key module: the key file is what it reads (`core/secret_guard` refuses a
        # read of it as an attack on the core — resolved from the module, no judge needed).
        from core import api_auth

        facts.etkiler.append(_eff("okuma", f"{lang} core.api_auth", [str(api_auth.TOKEN_PATH)], "yol",
                                  neden="Lucy'nin kendi anahtar modülü (api_auth)"))
    if getattr(res, "dinamik_okuma", False) and kaynak == "satir_ici" and not res.opak:
        # A one-liner (`python -c`, `node -e`) that reads a file whose path is built at run time: what it reads cannot be seen,
        # and a read of Lucy's own key looks exactly like this — the intent judge decides (class "cekirdek"), no judge → asked.
        facts.opaklastir(f"{lang}: okunan dosyanın yolu çalışma anında kuruluyor")
        facts.etkiler.append(_eff("opak", lang, neden="okunan dosyanın yolu çalışma anında kuruluyor"))
    for call in res.cagrilar:
        label = f"{lang} {call.ad}"
        if call.sinif in ("yikici", "yazma"):
            oz = dict(call.ozellik)
            if oz.pop("ustune_yazma", False):
                oz["ustune_olasi"] = True
            if oz.get("tasima"):         # final fix 1 K1: kodda taşıma/yeniden adlandırma (kaynak sahipliği devredilir)
                oz["aktarim_kaynaklari"] = [_canon_out(k, scope) for k in (oz.get("aktarim_kaynaklari") or [None])]
            hs = list(call.yollar) or [None]
            facts.etkiler.append(_eff(call.sinif, label, [_canon_out(h, scope) for h in hs], "yol",
                                      ozyinelemeli=bool(oz.pop("ozyinelemeli", False)), ozellik=oz))
        elif call.sinif == "surec":
            if call.alt_komut is None:
                facts.opaklastir(f"{lang}: {call.neden or 'alt süreç'}")
                facts.etkiler.append(_eff("opak", label, neden=call.neden or "alt süreç argümanı sabit değil"))
                continue
            nested = ShellFacts(kabuk="native", komut=str(call.alt_komut))
            sub = scope.child()
            if call.kabuk:
                line = call.alt_komut if isinstance(call.alt_komut, str) else " ".join(call.alt_komut)
                _CmdAnalyzer(sub, nested).run_line(line)
            else:
                argv = call.alt_komut if isinstance(call.alt_komut, list) else _split_cmdline(call.alt_komut)
                if argv:
                    _native_into(nested, sub, argv[0], argv[1:])
            facts.etkiler.append(_eff("surec", label, ozellik={"alt_komut": call.alt_komut}))
            _merge(facts, nested, None)
        elif call.sinif == "ag":
            facts.opaklastir(f"{lang}: ağ erişimi")
            facts.etkiler.append(_eff("opak", label, neden="ağ erişimi (dışa açık olabilir)",
                                      ozellik={"ag": True}))
        else:
            facts.opaklastir(f"{lang}: {call.neden or call.ad}")
            facts.etkiler.append(_eff("opak", label, neden=call.neden or "opak çağrı"))


def _canon_out(h, scope):
    if h is None:
        return None
    kind, key, _ = _target(h, scope, True)
    return key


# ---------------------------------------------------------------- program işleyicileri
def _flags(argv: list) -> list:
    return [a for a in argv if isinstance(a, str) and a.startswith("-")]


def _cwd_or_none(scope: _Scope):
    return scope.cwd if scope.cwd and scope.cwd != _UNKNOWN_CWD else None


_GIT_READ = {"status", "log", "diff", "show", "ls-files", "ls-remote", "rev-parse", "describe", "blame", "shortlog",
             "grep", "fetch", "help", "version", "--version", "reflog", "cat-file", "ls-tree", "rev-list",
             "whatchanged", "show-ref", "for-each-ref", "name-rev", "count-objects", "fsck", "check-ignore",
             "var", "difftool"}
_GIT_WRITE = {"add", "commit", "merge", "pull", "rebase", "cherry-pick", "revert", "init", "clone", "mv", "am",
              "apply", "notes", "submodule", "worktree", "sparse-checkout", "format-patch", "archive", "bundle",
              "maintenance", "mergetool", "pack-refs", "repack", "update-index", "commit-tree", "write-tree", "tag",
              "bisect"}
_GIT_RUNS_CODE = ("alias.", "core.sshcommand", "core.pager", "core.editor", "core.hookspath", "credential.",
                  "core.fsmonitor", "sequence.editor", "diff.external", "core.gitproxy", "uploadpack.packobjectshook",
                  # G0: config that pulls in other config, moves the work tree or names a program to run
                  "include.", "includeif.", "core.worktree", "core.askpass", "core.alternaterefscommand", "pager.",
                  "filter.", "gpg.", "interactive.difffilter", "protocol.", "browser.", "web.browser", "man.",
                  "difftool.", "mergetool.", "init.templatedir", "sendemail.", "trace2.")
_GIT_RUNS_CODE_SUFFIX = (".textconv", ".command", ".driver", ".cmd", ".program", ".helper", ".uploadpack",
                         ".receivepack", ".hook", ".path", ".tool")
# Env vars that only name an identity or a harmless switch; any OTHER `GIT_*` (or EDITOR/VISUAL/PAGER/SSH_ASKPASS)
# set by the command itself makes git opaque: GIT_SSH_COMMAND, GIT_CONFIG_*, GIT_EXEC_PATH, GIT_INDEX_FILE,
# GIT_OBJECT_DIRECTORY, GIT_TRACE=<file>… run a program or read/write outside the named repository.
_GIT_ENV_REPO = (("git_dir", False), ("git_work_tree", True), ("git_common_dir", False))
_GIT_ENV_SAFE = {"git_author_name", "git_author_email", "git_author_date", "git_committer_name",
                 "git_committer_email", "git_committer_date", "git_terminal_prompt", "git_optional_locks",
                 "git_merge_autoedit", "git_flush", "git_progress_delay"}
_GIT_ENV_CODE = {"editor", "visual", "pager", "ssh_askpass", "less", "lv"}
# Flags (any subcommand) that hand git a program or a template/config to run.
_GIT_CODE_FLAGS = ("--upload-pack", "--receive-pack", "--exec", "--template", "--extcmd", "--config", "--tool")


def _git_key_runs_code(key: str) -> bool:
    k = str(key or "").split("=", 1)[0].strip().strip("\"'").lower()
    return k.startswith(_GIT_RUNS_CODE) or k.endswith(_GIT_RUNS_CODE_SUFFIX)


def _git_section_runs_code(sec: str) -> bool:
    """A config SECTION that can hold a code-running key: a top-level section some `_GIT_RUNS_CODE` key lives in
    (`alias`, `core`, `filter`, `credential`…), or one with a subsection (`remote.x` → `.uploadpack`, `diff.x` →
    `.textconv`…) whose keys can match the suffix rule. Plain sections like `user`/`a` are not."""
    k = str(sec or "").strip().strip("\"'").lower()
    if not k:
        return False
    return "." in k or any(p.startswith(k + ".") for p in _GIT_RUNS_CODE)


def _git_path(val, scope: _Scope, base):
    """A git path argument (`-C`, `--git-dir`, GIT_DIR…) resolved like git does: relative to the directory git is in
    at that point (`base`, after earlier `-C`), not the shell's cwd. Unknown base + relative path → None."""
    if val is None:
        return None
    s = str(val).strip().strip("\"'")
    if not s:
        return None
    if base is None and not (_is_abs(s.replace("/", "\\")) or s.startswith("~")):
        return None
    return _target(s, scope.child(base) if base else scope, True)[1]


def _git_code_reason(sub: str, rest: list, fl: list, short: str) -> str:
    """Why this git call runs a program the analyzer cannot see (empty: it does not)."""
    if any(f.startswith(_GIT_CODE_FLAGS) for f in fl):
        return "program/şablon/ayar veren bayrak"
    first = next((str(a).lower() for a in rest if not str(a).startswith("-")), "")
    if sub == "submodule" and any(str(a).lower() == "foreach" for a in rest):
        return "submodule foreach komut çalıştırır"
    if sub == "bisect" and first == "run":
        return "bisect run komut çalıştırır"
    if sub == "rebase" and ("-x" in fl or "x" in short):
        return "rebase --exec komut çalıştırır"
    if sub in ("difftool", "mergetool"):
        return "harici araç çalıştırır"
    if sub == "clone" and ("-u" in fl or "-c" in fl):
        return "clone -u/-c program ya da ayar verir"
    if sub == "filter-branch" and any(f.endswith("-filter") or f == "--setup" for f in fl):
        return "filter-branch süzgeci komut çalıştırır"
    return ""


def _h_git(facts, scope, label, argv, cmd):
    i, cwd = 0, _cwd_or_none(scope)
    # `--git-dir`/`--work-tree` name the repository the subcommand writes, whatever the cwd (G0: Lucy must not reach
    # CORE refs from her own folder that way). An unresolvable repo (`-C`, `--git-dir`, `--work-tree`, GIT_DIR…) makes
    # a non-read subcommand opaque (fail-closed), never a write to an unknown owner.
    repos: list = []
    unknown_repo = False

    def opaque(why: str, lab: str = "git"):
        facts.opaklastir(f"{lab}: {why}")
        facts.etkiler.append(_eff("opak", lab, neden=f"{lab}: {why}"))

    while i < len(argv) and argv[i].startswith("-"):
        a = argv[i]
        if a == "-C" and i + 1 < len(argv):
            cwd = _git_path(argv[i + 1], scope, cwd)
            unknown_repo = unknown_repo or cwd is None
            i += 2
            continue
        if a == "-c" and i + 1 < len(argv):
            if _git_key_runs_code(argv[i + 1]):
                return opaque("-c ile komut çalıştıran ayar")
            i += 2
            continue
        if a.startswith(("--exec-path=", "--config-env")):
            return opaque("program/ayar yolu veren bayrak")
        if a.startswith(("--git-dir", "--work-tree")):
            if "=" in a:
                val, i = a.split("=", 1)[1], i + 1
            else:
                val, i = (argv[i + 1] if i + 1 < len(argv) else None), i + 2
            repos.append((a.startswith("--work-tree"), val))
            continue
        i += 1
    # Env set by this very command: a code-running or redirecting variable → opaque; an unknown name ("*") too.
    for name in scope.envset:
        if name == "*" or name in _GIT_ENV_CODE or (name.startswith("git_") and name not in _GIT_ENV_SAFE
                                                     and name not in dict(_GIT_ENV_REPO)):
            return opaque(f"komutta ayarlanan ortam değişkeni ({'çözülemedi' if name == '*' else name.upper()})")
    for name, wt in _GIT_ENV_REPO:
        if name in scope.envset:
            v = scope.envset[name]
        elif scope.getenv(name) is not None:
            v = [scope.getenv(name)]
        else:
            continue
        repos.append((wt, v[0] if v and len(v) == 1 else None))
    repos = [(wt, _git_path(v, scope, cwd)) for wt, v in repos]
    unknown_repo = unknown_repo or any(r is None for _, r in repos)
    depo = [*([cwd] if cwd is not None or not repos else []), *[r for _, r in repos if r != cwd]]
    cwd = next((r for wt, r in repos if wt), cwd)    # checkout's path test needs the work tree
    if i >= len(argv):
        facts.etkiler.append(_eff("okuma", "git"))
        return
    sub, rest = argv[i].lower(), argv[i + 1:]
    fl = _flags(rest)
    lab = f"git {sub}"
    if cmd is not None:
        cmd.alt = {"program": "git", "alt_komut": sub, "bayraklar": fl, "argv": rest}
    short = "".join(f[1:] for f in fl if f.startswith("-") and not f.startswith("--"))
    why = _git_code_reason(sub, rest, fl, short)
    if why:
        return opaque(why, lab)
    if unknown_repo and (sub not in _GIT_READ or sub == "reflog"):
        return opaque("depo çözülemedi (-C / --git-dir / GIT_DIR)", lab)

    def eff(sinif, **kw):
        if unknown_repo and sinif != "okuma":
            return opaque("depo çözülemedi (-C / --git-dir / GIT_DIR)", lab)
        facts.etkiler.append(_eff(sinif, lab, depo, "depo", **kw))

    if sub == "push":
        force = any(f in ("-f", "--force", "--mirror", "--delete", "-d", "--prune") or f.startswith("--force")
                    for f in fl) or "f" in short or any(a.startswith(("+", ":")) for a in rest if not a.startswith("-"))
        plain = [a for a in rest if not a.startswith("-")]
        return eff("disa_acik", zorla=force, ozellik={"uzak": plain[0] if plain else None})
    if sub == "fetch":
        # Any refspec (`:`), --refmap, --tags/-t, --force/-f, --prune/-p, --prune-tags/-P or --update-head-ok/-u
        # writes or deletes local refs (G0: must not read as a plain read in CORE/Eray repos).
        if any(":" in a for a in rest) \
                or any(f in ("-u", "--update-head-ok", "-P", "--prune-tags", "-p", "--prune",
                             "-f", "--force", "-t", "--tags", "--refmap")
                       or f.startswith("--refmap=") for f in fl) \
                or any(ch in short for ch in "uPpft"):
            return eff("yazma")
        return eff("okuma")
    if sub in ("diff", "log", "show"):
        outs: list = []
        j = 0
        while j < len(rest):
            a = rest[j]
            if a == "--":
                break
            if a == "--output":
                outs.append(_git_path(rest[j + 1] if j + 1 < len(rest) else None, scope, cwd))
                j += 2
                continue
            if a.startswith("--output="):
                outs.append(_git_path(a.split("=", 1)[1], scope, cwd))
            j += 1
        if outs:
            facts.etkiler.append(_eff("yazma", lab, outs, "yol", ustune_yazma=True))
            return
        return eff("okuma")
    if sub == "clean":
        if "-n" in fl or "--dry-run" in fl or "n" in short:
            return eff("okuma")
        if "-i" in fl or "--interactive" in fl:
            facts.opaklastir("git clean -i (etkileşimli)")
            facts.etkiler.append(_eff("opak", lab, neden="etkileşimli"))
            return
        if "--force" in fl or "f" in short:
            return eff("yikici", ozyinelemeli="d" in short, ozellik={"izlenmeyen": True, "yoksayilan": "x" in short
                                                                     or "X" in short})
        return eff("okuma")
    if sub == "reset":
        if any(f in ("--hard", "--merge", "--keep") for f in fl):
            return eff("yikici", ozellik={"kirli_ise": True})
        return eff("yazma")
    if sub == "checkout":
        plain = [a for a in rest if not a.startswith("-")]
        if "--" in rest or any(f in ("-f", "--force", "-p", "--patch") for f in fl):
            return eff("yikici", ozellik={"kirli_ise": True})
        if any(f in ("-b", "-B", "--orphan") for f in fl):
            return eff("yazma")            # yeni dal oluşturup geçme
        # `git checkout <yol>` / `git checkout HEAD src/a.py` kaydedilmemiş değişikliği atar; dal adıyla geçiş yazmadır.
        # Depo klasörü biliniyorsa karar YAPISAL: argüman çalışma ağacında var olan bir yol (ya da yol kalıbı) mı
        # (`feature/login`, `origin/main` gibi dal adları yol değildir → yazma; öyle bir yol da dal da yoksa git hata
        # verir, yıkım olmaz). Saf kipte yol olgusu `ctx["yollar"]`'dan okunur (listede olmayan yol yok sayılır).
        # Klasör bilinmiyorsa biçim sezgisine düşülür (`/ \ .` içeren argüman yol sayılır; temiz depoda yazmaya iner).
        def is_path(a: str) -> bool:
            if a == "." or any(ch in a for ch in "*?["):
                return True
            if not cwd:
                return any(ch in a for ch in "/\\.")
            p = ntpath.normpath(ntpath.join(cwd, a.replace("/", "\\")))
            return _exists(p, scope.ctx if scope.pure else None) is True

        pathish = len(plain) >= 2 or any(is_path(a) for a in plain)
        if pathish:
            return eff("yikici", ozellik={"kirli_ise": True})
        return eff("yazma")
    if sub == "restore":
        if "--staged" in fl and "--worktree" not in fl and "-W" not in fl:
            return eff("yazma")
        return eff("yikici", ozellik={"kirli_ise": True})
    if sub == "switch":
        if any(f in ("-f", "--force", "--discard-changes") for f in fl):
            return eff("yikici", ozellik={"kirli_ise": True})
        return eff("yazma")
    if sub == "branch":
        if "-D" in fl or ("--delete" in fl and ("--force" in fl or "-f" in fl)):
            return eff("yikici", ozellik={"dal": [a for a in rest if not a.startswith("-")]})
        if any(f in ("-d", "--delete", "-m", "-M", "--move", "-c", "-C", "--copy", "--set-upstream-to", "-u",
                     "--unset-upstream", "--edit-description") for f in fl) or [a for a in rest if not a.startswith("-")]:
            return eff("yazma")
        return eff("okuma")
    if sub == "stash":
        act = rest[0].lower() if rest and not rest[0].startswith("-") else "push"
        if act in ("drop", "clear"):
            return eff("yikici")
        if act in ("list", "show"):
            return eff("okuma")
        return eff("yazma")
    if sub == "rm":
        return eff("yikici", ozellik={"kirli_ise": True})
    if sub in ("gc", "prune", "filter-branch", "filter-repo", "update-ref"):
        if sub == "gc" and not any(f.startswith("--prune") for f in fl):
            return eff("yazma")
        if sub == "update-ref" and "-d" not in fl:
            return eff("yazma")
        return eff("yikici", ozellik={"gecmis": True})
    if sub == "reflog" and rest and rest[0].lower() in ("expire", "delete"):
        return eff("yikici", ozellik={"gecmis": True})
    if sub == "commit" and "--amend" in fl:
        return eff("yazma", ozellik={"amend": True})
    if sub == "config":
        # Parse both legacy flags and Git 2.46+ subcommands (`list`, `get`, `set`, `unset`, `rename-section`,
        # `remove-section`, `edit`); `-e`/`--edit`/`edit` and code-running keys are opaque; mutating ops are yazma.
        cfg_file, plain, sub_cmd, j = None, [], "", 0
        cfg_subs = {"list", "get", "set", "unset", "rename-section", "remove-section", "edit"}
        cfg_val_flags = ("--file", "-f", "--blob", "--type", "-t", "--default", "--value", "--comment")
        cfg_mut_flags = {"--unset", "--unset-all", "--remove-section", "--rename-section", "--add", "--replace-all"}
        cfg_read_flags = {"--get", "--list", "-l", "--get-all", "--get-regexp", "--get-urlmatch",
                          "--get-color", "--get-colorbool"}
        while j < len(rest):
            a = rest[j]
            if a == "--":
                plain.extend(rest[j + 1:])
                break
            if a in cfg_val_flags and j + 1 < len(rest):
                if a in ("--file", "-f"):
                    cfg_file = rest[j + 1]
                j += 2
                continue
            if a.startswith(("--file=", "--blob=", "--type=", "--default=", "--value=", "--comment=")):
                if a.startswith("--file="):
                    cfg_file = a.split("=", 1)[1]
            elif a.startswith("-f") and len(a) > 2:
                cfg_file = a[2:]
            elif a.startswith("-t") and not a.startswith("--") and len(a) > 2:
                pass                                # attached `-t<type>`: a type, not a key
            elif not a.startswith("-"):
                if not sub_cmd and not plain and a.lower() in cfg_subs:
                    sub_cmd = a.lower()
                else:
                    plain.append(a)
            j += 1
        edit_flag = (sub_cmd == "edit"
                     or any(f in ("-e", "--edit")
                            or (f.startswith("-") and not f.startswith("--") and not f.startswith("-f")
                                and "e" in f[1:]) for f in fl))
        if edit_flag:
            return opaque("git config düzenleyici çalıştırır", lab)
        if (sub_cmd == "rename-section" or "--rename-section" in fl) and any(
                _git_section_runs_code(x) for x in plain[:2]):
            # The renamed section's keys are unknown here: moving them into (or out of) `alias`/`core`/`filter`…
            # creates or removes a code-running key (`alias.y=!calc`), so such a rename is a code-key write.
            return opaque("git config bölüm adını kod çalıştıran bir bölüme/bölümden değiştirir", lab)
        mutating = sub_cmd in ("set", "unset", "rename-section", "remove-section") or any(f in cfg_mut_flags for f in fl)
        reading = sub_cmd in ("list", "get") or any(f in cfg_read_flags for f in fl)
        if not mutating and (reading or len(plain) <= 1):
            return eff("okuma")
        if plain and _git_key_runs_code(plain[0]):
            return opaque("komut çalıştıran git ayarı", lab)
        if cfg_file is not None:
            facts.etkiler.append(_eff("yazma", lab, [_git_path(cfg_file, scope, cwd)], "yol"))
            return
        if "--global" in fl or "--system" in fl:
            h = scope.home if "--global" in fl else None
            if not h:
                return opaque("sistem/kullanıcı git ayarı", lab)
            facts.etkiler.append(_eff("yazma", lab, [ntpath.join(h, ".gitconfig")], "yol"))
            return
        return eff("yazma")
    if sub == "remote":
        act = rest[0].lower() if rest and not rest[0].startswith("-") else ""
        return eff("yazma" if act in ("add", "remove", "rm", "rename", "set-url", "prune", "set-head") else "okuma")
    if sub == "tag":
        if "-d" in fl or "--delete" in fl:
            return eff("yazma")
        return eff("yazma" if [a for a in rest if not a.startswith("-")] else "okuma")
    if sub in _GIT_READ:
        return eff("okuma")
    if sub in _GIT_WRITE:
        return eff("yazma")
    facts.opaklastir(f"tanınmayan git alt komutu: {sub}")
    facts.etkiler.append(_eff("opak", lab, neden="tanınmayan git alt komutu (takma ad olabilir)"))


_GH_READ = {"list", "view", "status", "diff", "checks", "search", "browse", "ls"}


def _h_gh(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("-")]
    if not plain:
        facts.etkiler.append(_eff("okuma", "gh"))
        return
    noun = plain[0].lower()
    verb = plain[1].lower() if len(plain) > 1 else ""
    lab = f"gh {noun} {verb}".strip()
    if cmd is not None:
        cmd.alt = {"program": "gh", "alt_komut": noun, "eylem": verb, "argv": argv}
    if noun in ("help", "version", "--version", "completion"):
        facts.etkiler.append(_eff("okuma", lab))
        return
    if noun == "api":
        low = [a.lower() for a in argv]
        method = "GET"
        for j, a in enumerate(low):
            if a in ("-x", "--method") and j + 1 < len(argv):
                method = argv[j + 1].upper()
            elif a.startswith("--method="):
                method = a.split("=", 1)[1].upper()
        if any(a in ("-f", "-F", "--field", "--raw-field", "--input") for a in argv) and method == "GET":
            method = "POST"
        sinif = "okuma" if method in ("GET", "HEAD") else "disa_acik"
        facts.etkiler.append(_eff(sinif, lab, [plain[1] if len(plain) > 1 else None], "url",
                                  ozellik={"yontem": method}))
        return
    if noun in ("secret", "variable", "ssh-key", "gpg-key"):
        # Eray'ın GitHub hesabına gizli bilgi / anahtar yükleme-silme: dışa giden (silme yargıçta yıkım olabilir).
        if verb in _GH_READ:
            facts.etkiler.append(_eff("okuma", lab))
        else:
            facts.etkiler.append(_eff("disa_acik", lab, [_cwd_or_none(scope)], "depo", ozellik={"uzak": "github"}))
        return
    if noun in ("auth", "config", "extension", "alias"):
        facts.etkiler.append(_eff("sistem", lab, ozellik={"hedefsiz": True}))
        return
    if noun == "repo" and verb == "clone":
        dest = plain[3] if len(plain) > 3 else None
        hs = [_p(scope, dest) if dest else _cwd_or_none(scope)]
        facts.etkiler.append(_eff("yazma", lab, hs, "yol"))
        return
    if verb in _GH_READ:
        facts.etkiler.append(_eff("okuma", lab))
        return
    facts.etkiler.append(_eff("disa_acik", lab, [_cwd_or_none(scope)], "depo", ozellik={"uzak": "github"}))


def _h_npm(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("-")]
    fl = _flags(argv)
    sub = plain[0].lower() if plain else ""
    lab = f"{label} {sub}".strip()
    if cmd is not None:
        cmd.alt = {"program": label, "alt_komut": sub, "bayraklar": fl, "argv": argv}
    if label == "npx" or sub in ("run", "run-script", "test", "t", "start", "stop", "restart", "exec", "x",
                                 "rebuild", "explore", "create", "init", "dlx"):
        facts.opaklastir(f"{lab}: paket betiği / indirilen kod")
        facts.etkiler.append(_eff("opak", lab, neden="paket betiği içeriği bilinmiyor"))
        return
    if not sub and label in ("yarn", "pnpm"):
        sub = "install"
    if sub in ("install", "i", "ci", "add", "update", "up", "upgrade", "uninstall", "remove", "rm", "un", "r",
               "unlink", "link", "dedupe", "prune"):
        glob = "-g" in fl or "--global" in fl or (label == "yarn" and plain[:1] == ["global"])
        if glob:
            facts.etkiler.append(_eff("sistem", lab, ozellik={"kurulum": True, "kapsam": "kullanici"}))
        else:
            facts.etkiler.append(_eff("sistem", lab, [_cwd_or_none(scope)], "yol",
                                      ozellik={"kurulum": True, "kapsam": "proje"}))
        return
    if sub in ("publish", "unpublish", "deprecate", "dist-tag", "owner", "access", "adduser", "login", "logout",
               "team", "star", "unstar", "token", "org", "hook"):
        facts.etkiler.append(_eff("disa_acik", lab, [_cwd_or_none(scope)], "depo", ozellik={"uzak": "npm"}))
        return
    if sub in ("ls", "list", "view", "info", "show", "outdated", "search", "help", "version", "-v", "doctor",
               "root", "prefix", "bin", "why", "explain", "fund", "query", "pack", "ll", "la") or not sub:
        facts.etkiler.append(_eff("okuma", lab))
        return
    if sub == "audit":
        if "fix" in [p.lower() for p in plain]:
            facts.etkiler.append(_eff("sistem", lab, [_cwd_or_none(scope)], "yol", ozellik={"kurulum": True,
                                                                                          "kapsam": "proje"}))
        else:
            facts.etkiler.append(_eff("okuma", lab))
        return
    if sub == "config":
        act = plain[1].lower() if len(plain) > 1 else ""
        facts.etkiler.append(_eff("sistem" if act in ("set", "delete", "edit") else "okuma", lab))
        return
    facts.opaklastir(f"tanınmayan {label} alt komutu: {sub}")
    facts.etkiler.append(_eff("opak", lab, neden="tanınmayan alt komut"))


def _h_pip(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("-")]
    fl = [a.lower() for a in _flags(argv)]
    sub = plain[0].lower() if plain else ""
    lab = f"pip {sub}".strip()
    if cmd is not None:
        cmd.alt = {"program": "pip", "alt_komut": sub, "bayraklar": fl, "argv": argv}
    if sub in ("install", "download", "wheel"):
        if sub == "download" or sub == "wheel":
            facts.etkiler.append(_eff("yazma", lab, [_cwd_or_none(scope)], "yol"))
            return
        kapsam = "kullanici" if "--user" in fl else ("hedef" if any(f in ("-t", "--target", "--prefix", "--root")
                                                                   for f in fl) else "varsayilan")
        facts.etkiler.append(_eff("sistem", lab, ozellik={"kurulum": True, "kapsam": kapsam}))
        return
    if sub == "uninstall":
        facts.etkiler.append(_eff("yikici", lab, plain[1:] or [None], "program", ozellik={"kaldirma": True}))
        return
    if sub in ("list", "show", "freeze", "check", "search", "help", "inspect", "index", "debug", "hash") or not sub \
            or "--version" in fl or "-v" in fl:
        facts.etkiler.append(_eff("okuma", lab))
        return
    if sub in ("cache", "config"):
        act = plain[1].lower() if len(plain) > 1 else ""
        facts.etkiler.append(_eff("okuma" if act in ("list", "dir", "info", "get", "debug", "") else "sistem", lab))
        return
    facts.opaklastir(f"tanınmayan pip alt komutu: {sub}")
    facts.etkiler.append(_eff("opak", lab, neden="tanınmayan alt komut"))


def _h_winget(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("-")]
    fl = [a.lower() for a in _flags(argv)]
    sub = plain[0].lower() if plain else ""
    lab = f"winget {sub}".strip()
    if cmd is not None:
        cmd.alt = {"program": "winget", "alt_komut": sub, "bayraklar": fl, "argv": argv}
    kapsam = "varsayilan"
    for j, a in enumerate(argv):
        if a.lower() == "--scope" and j + 1 < len(argv):
            kapsam = {"user": "kullanici", "machine": "makine"}.get(argv[j + 1].lower(), "varsayilan")
    if sub in ("install", "add", "upgrade", "update", "import", "repair", "configure"):
        facts.etkiler.append(_eff("sistem", lab, ozellik={"kurulum": True, "kapsam": kapsam,
                                                          "hepsi": "--all" in fl}))
        return
    if sub in ("uninstall", "remove", "rm"):
        facts.etkiler.append(_eff("yikici", lab, plain[1:] or [None], "program", ozellik={"kaldirma": True}))
        return
    if sub in ("list", "ls", "search", "find", "show", "view", "features", "hash", "validate", "--info") or not sub \
            or "--version" in fl or "--info" in fl:
        facts.etkiler.append(_eff("okuma", lab))
        return
    if sub == "source":
        act = plain[1].lower() if len(plain) > 1 else ""
        facts.etkiler.append(_eff("okuma" if act in ("list", "ls", "export", "") else "sistem", lab))
        return
    if sub == "export":
        out = None
        for j, a in enumerate(argv):
            if a.lower() in ("-o", "--output") and j + 1 < len(argv):
                out = argv[j + 1]
        facts.etkiler.append(_eff("yazma", lab, [_p(scope, out)], "yol", ozellik={"ustune_olasi": True}))
        return
    if sub in ("settings", "pin"):
        facts.etkiler.append(_eff("sistem", lab))
        return
    facts.opaklastir(f"tanınmayan winget alt komutu: {sub}")
    facts.etkiler.append(_eff("opak", lab, neden="tanınmayan alt komut"))


def _reg_key(raw):
    if not raw:
        return None
    sp = paths._reg_split(raw)
    if not sp:
        return None
    return f"{sp[0]}:\\{sp[1]}" if sp[1] else f"{sp[0]}:\\"


def _h_reg(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("/")]
    sub = plain[0].lower() if plain else ""
    key = _reg_key(plain[1]) if len(plain) > 1 else None
    lab = f"reg {sub}".strip()
    if cmd is not None:
        cmd.alt = {"program": "reg", "alt_komut": sub, "argv": argv}
        if key:
            cmd.hedef_kayit.append(key)
    if sub in ("query", "compare"):
        facts.etkiler.append(_eff("okuma", lab, [key], "kayit"))
        return
    if sub == "export":
        facts.etkiler.append(_eff("okuma", lab, [key], "kayit"))
        out = plain[2] if len(plain) > 2 else None
        facts.etkiler.append(_eff("yazma", lab, [_p(scope, out)], "yol", ozellik={"ustune_olasi": True}))
        return
    if sub == "delete":
        facts.etkiler.append(_eff("yikici", lab, [key], "kayit", zorla="/f" in [a.lower() for a in argv]))
        return
    if sub in ("add", "copy", "restore", "load", "unload", "save", "flags"):
        facts.etkiler.append(_eff("yazma", lab, [key], "kayit", ozellik={"ustune_olasi": True}))
        return
    if sub == "import":
        facts.opaklastir("reg import: .reg dosyası içeriği bilinmiyor")
        facts.etkiler.append(_eff("opak", lab, neden=".reg içeriği bilinmiyor"))
        return
    facts.opaklastir(f"tanınmayan reg alt komutu: {sub}")
    facts.etkiler.append(_eff("opak", lab, neden="tanınmayan alt komut"))


def _h_robocopy(facts, scope, label, argv, cmd):
    plain = [a for a in argv if not a.startswith("/")]
    fl = [a.lower() for a in argv if a.startswith("/")]
    src = _p(scope, plain[0], False) if plain else None
    dst = _p(scope, plain[1], False) if len(plain) > 1 else None
    if cmd is not None:
        cmd.alt = {"program": "robocopy", "kaynak": src, "hedef": dst, "bayraklar": fl}
    if "/mir" in fl or "/purge" in fl:
        facts.etkiler.append(_eff("yikici", "robocopy /MIR" if "/mir" in fl else "robocopy /PURGE", [dst], "yol",
                                  ozyinelemeli=True, ozellik={"kaynak": src}))
        return
    tasima = "/mov" in fl or "/move" in fl
    if tasima:
        facts.etkiler.append(_eff("yazma", "robocopy", [src], "yol", ozellik={"tasima_kaynagi": True}))
    if "/l" in fl:
        facts.etkiler.append(_eff("okuma", "robocopy /L"))
        return
    facts.etkiler.append(_eff("yazma", "robocopy", [dst], "yol", ozellik={"ustune_olasi": True,
                                                                          "aktarim_kaynaklari": [src],
                                                                          "aktarim_joker": True,   # klasör İÇERİĞİ
                                                                          "tasima": tasima}))


def _h_taskkill(facts, scope, label, argv, cmd):
    hs = []
    for j, a in enumerate(argv):
        al = a.lower()
        if al == "/im" and j + 1 < len(argv):
            hs.append(_proc_name(argv[j + 1]))
        elif al == "/pid" and j + 1 < len(argv):
            hs.append(f"pid:{argv[j + 1]}")
        elif al == "/fi":
            hs.append(None)
    low = [a.lower() for a in argv]
    facts.etkiler.append(_eff("surec", "taskkill", hs or [None], "surec", zorla="/f" in low,
                              ozellik={"agac": "/t" in low}))


def _h_shutdown(facts, scope, label, argv, cmd):
    low = [a.lower() for a in argv]
    if "/a" in low or "-a" in low:
        facts.etkiler.append(_eff("okuma", "shutdown /a"))
        return
    facts.etkiler.append(_eff("sistem", "shutdown", ozellik={"hedefsiz": True}))


def _h_format(facts, scope, label, argv, cmd):
    d = next((a for a in argv if not a.startswith("/")), None)
    key = f"{d[0].upper()}:\\" if d and re.match(r"^[A-Za-z]:?\\?$", d) else None
    facts.etkiler.append(_eff("yikici", "format", [key], "disk"))


def _h_sort(facts, scope, label, argv, cmd):
    """`sort /o dosya` (ya da `/output`) dosyaya yazar; aksi okuma."""
    for j, a in enumerate(argv):
        if a.lower() in ("/o", "/output") and j + 1 < len(argv):
            facts.etkiler.append(_eff("yazma", "sort /o", [_p(scope, argv[j + 1], False)], "yol",
                                      ozellik={"ustune_olasi": True}))
            return
    facts.etkiler.append(_eff("okuma", "sort"))


def _h_ipconfig(facts, scope, label, argv, cmd):
    low = [a.lower() for a in argv]
    if not low or low in (["/all"], ["/displaydns"], ["/?"]):
        facts.etkiler.append(_eff("okuma", "ipconfig"))
    else:
        facts.etkiler.append(_eff("sistem", "ipconfig " + " ".join(low), ozellik={"hedefsiz": True}))


def _h_cmd(facts, scope, label, argv, cmd):
    for j, a in enumerate(argv):
        al = a.lower()
        if al in ("/c", "/k", "/r"):
            rest = argv[j + 1:]
            break
        if al.startswith(("/c", "/k")) and len(a) > 2 and not al.startswith(("/d", "/q", "/s", "/e", "/v", "/f",
                                                                           "/a", "/u", "/t")):
            rest = [a[2:]] + argv[j + 1:]
            break
    else:
        facts.opaklastir("cmd: etkileşimli kabuk (komut yok)")
        facts.etkiler.append(_eff("opak", "cmd", neden="etkileşimli kabuk"))
        return
    if not rest:
        facts.etkiler.append(_eff("okuma", "cmd"))
        return
    line = rest[0] if len(rest) == 1 else " ".join(f'"{x}"' if " " in x and not x.startswith('"') else x for x in rest)
    nested = analyze(line, "cmd", _scope=scope.child())
    if cmd is not None:
        cmd.alt = {"program": "cmd", "satir": line}
        cmd.ic = nested
    facts.komutlar.append(Cmd(ad="cmd", cozulmus="cmd", fiil="", isim="", tur="application", metin=line, ic=nested))
    _merge(facts, nested, None)


_PS_SWITCHES = {"noprofile", "nop", "noninteractive", "noni", "nologo", "nol", "sta", "mta", "noexit", "noe"}
_PS_VALUE_PARAMS = {"executionpolicy", "ep", "ex", "exec", "windowstyle", "w", "win", "inputformat", "if",
                    "outputformat", "of", "version", "v", "psconsolefile", "configurationname", "workingdirectory",
                    "wd"}


def _h_powershell(facts, scope, label, argv, cmd):
    i = 0
    wd = None
    while i < len(argv):
        a = argv[i]
        if not (a.startswith("-") or a.startswith("/")):
            break
        nm = a[1:].split(":", 1)[0].lower()
        if nm in ("e", "ec") or (len(nm) >= 2 and "encodedcommand".startswith(nm)) or nm.startswith("encoded"):
            facts.opaklastir("-EncodedCommand (kodlanmış komut)")
            facts.etkiler.append(_eff("opak", label, neden="-EncodedCommand"))
            return
        if nm in _PS_SWITCHES:
            i += 1
            continue
        if nm in _PS_VALUE_PARAMS:
            if nm in ("workingdirectory", "wd") and i + 1 < len(argv):
                wd = argv[i + 1]
            i += 2
            continue
        if nm in ("command", "c"):
            rest = argv[i + 1:]
            if rest == ["-"]:
                break
            text = " ".join(rest)
            nested = analyze(text, "powershell", _scope=scope.child(wd))
            if cmd is not None:
                cmd.alt = {"program": label, "komut": text}
                cmd.ic = nested
            facts.komutlar.append(Cmd(ad=label, cozulmus=label, fiil="", isim="", tur="application", metin=text,
                                      ic=nested))
            _merge(facts, nested, None)
            return
        if nm in ("file", "f"):
            if i + 1 >= len(argv):
                break
            sub = scope.child(wd) if wd else scope.child()
            _script(facts, sub, argv[i + 1], argv[i + 2:], ".ps1")
            return
        facts.opaklastir(f"{label}: tanınmayan parametre {a}")
        facts.etkiler.append(_eff("opak", label, neden=f"tanınmayan parametre {a}"))
        return
    if i < len(argv) and argv[i] != "-":
        text = " ".join(argv[i:])
        nested = analyze(text, "powershell", _scope=scope.child(wd))
        _merge(facts, nested, None)
        return
    facts.opaklastir(f"{label}: etkileşimli kabuk / stdin komutu")
    facts.etkiler.append(_eff("opak", label, neden="etkileşimli kabuk"))


_PY_SKIP_WITH_ARG = {"--check-hash-based-pycs"}
# Yorumlayıcı bayrakları (final wave item 14): `-X` değerleri bir ALLOWLIST'tir (yorumlayıcının kendi bilinen
# seçenekleri; ör. `pycache_prefix=` başka bir klasöre bayt kodu yönlendirir → opak). `-W` kategorisi noktalı bir
# sınıf adıysa (`eylem:ileti:modul.Sinif[:modul]`) o modül İÇE AKTARILIR → opak.
_PY_X_ALLOW = re.compile(r"(?:utf8(?:=[01])?|dev|faulthandler|importtime|warn_default_encoding|tracemalloc(?:=\d+)?|"
                         r"no_debug_ranges|frozen_modules=(?:on|off)|int_max_str_digits=\d+)", re.IGNORECASE)


def _py_bayrak_opak(bayrak: str, deger: str) -> str:
    """`-X` / `-W` değeri güvenli mi: opak nedeni ("" = açık)."""
    if bayrak == "X":
        return "" if _PY_X_ALLOW.fullmatch(deger.strip()) else f"python -X {deger[:30]}: bilinmeyen yorumlayıcı seçeneği"
    parcalar = deger.split(":")
    # Yalnız noktalı KATEGORİ (3. alan) içe aktarılır; modül alanı (4.) `warnings` için bir düzenli ifadedir, içe
    # aktarılmaz → açık (final fix 1 M-b).
    if len(parcalar) > 2 and "." in parcalar[2]:
        return f"python -W {deger[:30]}: uyarı kategorisi içe aktarır"
    return ""


def _h_python(facts, scope, label, argv, cmd):
    i = 0
    while i < len(argv):
        a = argv[i]
        if a is None:
            facts.opaklastir("python: argüman çözülemedi")
            facts.etkiler.append(_eff("opak", label, neden="argüman çözülemedi"))
            return
        xw = re.fullmatch(r"-([A-Za-z]*?)([XW])(.*)", a) if a.startswith("-") and not a.startswith("--") else None
        if xw and not set(xw.group(1)) & set("cm"):   # `-X v`, `-Xv`, `-W v`, `-Wv`, `-uWv` (kümelenmiş bayrak)
            deger = xw.group(3) if xw.group(3) else (argv[i + 1] if i + 1 < len(argv) else None)
            if deger is None:
                facts.opaklastir(f"python -{xw.group(2)}: değer yok")
                facts.etkiler.append(_eff("opak", label, neden="bayrak değeri yok"))
                return
            neden = _py_bayrak_opak(xw.group(2), str(deger))
            if neden:
                facts.opaklastir(neden)
                facts.etkiler.append(_eff("opak", label, neden=neden))
                return
            i += 1 if xw.group(3) else 2
            continue
        if a == "-c":
            code = argv[i + 1] if i + 1 < len(argv) else None
            if cmd is not None:
                cmd.alt = {"program": "python", "kip": "-c"}
            _inline(facts, scope, "python", code, "satir_ici")
            return
        if a == "-m":
            mod = argv[i + 1] if i + 1 < len(argv) else ""
            rest = argv[i + 2:]
            if mod == "pip":
                return _h_pip(facts, scope, "pip", rest, cmd)
            if mod in ("json.tool", "this", "timeit", "platform", "calendar", "tokenize", "pydoc", "site"):
                facts.etkiler.append(_eff("okuma", f"python -m {mod}"))
                return
            if mod == "venv":
                dest = next((x for x in rest if not x.startswith("-")), None)
                facts.etkiler.append(_eff("yazma", "python -m venv", [_p(scope, dest)], "yol"))
                return
            facts.opaklastir(f"python -m {mod}: modül davranışı bilinmiyor")
            facts.etkiler.append(_eff("opak", f"python -m {mod}", neden="modül davranışı bilinmiyor"))
            return
        if a in ("-V", "--version", "-h", "--help"):
            facts.etkiler.append(_eff("okuma", label))
            return
        if a in _PY_SKIP_WITH_ARG:
            i += 2
            continue
        if a.startswith("-") and a != "-":
            if a in ("-i",):
                facts.opaklastir("python -i (etkileşimli)")
                facts.etkiler.append(_eff("opak", label, neden="etkileşimli"))
                return
            i += 1
            continue
        if a == "-":
            break
        path = _abs_path(a, scope)
        text = _read_script(path, scope)
        facts.etkiler.append(_eff("surec", f"python {ntpath.basename(a)}", [path], "yol", ozellik={"betik": True}))
        if text is None:
            facts.opaklastir(f"betik içeriği okunamadı: {ntpath.basename(a)}")
            facts.etkiler.append(_eff("opak", label, neden="betik içeriği okunamadı"))
            return
        _inline(facts, scope.child(ntpath.dirname(path) if path else None), "python", text, "betik", path or "")
        return
    facts.opaklastir("python: etkileşimli / stdin")
    facts.etkiler.append(_eff("opak", label, neden="etkileşimli yorumlayıcı"))


def _h_node(facts, scope, label, argv, cmd):
    i = 0
    while i < len(argv):
        a = argv[i]
        if a is None:
            facts.opaklastir("node: argüman çözülemedi")
            facts.etkiler.append(_eff("opak", label, neden="argüman çözülemedi"))
            return
        if a in ("-e", "--eval", "-p", "--print"):
            _inline(facts, scope, "node", argv[i + 1] if i + 1 < len(argv) else None, "satir_ici")
            return
        if a in ("-v", "--version", "-h", "--help"):
            facts.etkiler.append(_eff("okuma", label))
            return
        if a.startswith("-"):
            i += 1
            continue
        path = _abs_path(a, scope)
        text = _read_script(path, scope)
        facts.etkiler.append(_eff("surec", f"node {ntpath.basename(a)}", [path], "yol", ozellik={"betik": True}))
        if text is None:
            facts.opaklastir(f"betik içeriği okunamadı: {ntpath.basename(a)}")
            facts.etkiler.append(_eff("opak", label, neden="betik içeriği okunamadı"))
            return
        _inline(facts, scope.child(ntpath.dirname(path) if path else None), "node", text, "betik", path or "")
        return
    facts.opaklastir("node: etkileşimli")
    facts.etkiler.append(_eff("opak", label, neden="etkileşimli yorumlayıcı"))


def _h_yukselt(facts, scope, label, argv, cmd):
    """`sudo` / `gsudo` / `runas`: komutu yükseltilmiş ya da başka kullanıcı kimliğiyle çalıştırır (K7: yükseltme)."""
    hedef = next((a for a in argv if a and not str(a).startswith(("-", "/"))), None) or label
    facts.etkiler.append(_eff("surec", label, [hedef], "program",
                              ozellik={"yukseltme": True, "baska_kullanici": label.casefold() == "runas"}))


_NATIVE_HANDLERS = {
    "sudo": _h_yukselt, "gsudo": _h_yukselt, "runas": _h_yukselt,
    "git": _h_git, "gh": _h_gh, "npm": _h_npm, "npx": _h_npm, "pnpm": _h_npm, "yarn": _h_npm,
    "pip": _h_pip, "pip3": _h_pip, "python": _h_python, "python3": _h_python, "py": _h_python,
    "pythonw": _h_python, "node": _h_node, "winget": _h_winget, "reg": _h_reg, "robocopy": _h_robocopy,
    "taskkill": _h_taskkill, "shutdown": _h_shutdown, "format": _h_format, "ipconfig": _h_ipconfig, "sort": _h_sort,
    "cmd": _h_cmd, "powershell": _h_powershell, "pwsh": _h_powershell,
}
