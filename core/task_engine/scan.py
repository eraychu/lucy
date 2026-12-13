"""Çalıştırılacak proje kodunun statik risk taraması (ADR-041; ADR-036 orantılı güvenlik).

Amaç kötü niyetli kodu kesin yakalamak değil (o G-SEC/Y2 kum havuzunun işi); Lucy'nin kendi hatası (T1) ya da dış
içerikten gelen talimatın (T2) çalışma klasörü dışına dokunan bir şeyi onaysız çalıştırmasını önlemek. İsabet varsa
çalıştırma R2 olur: Eray'a NEDENİYLE sorulur. Oyun/uygulama kodunun olağan hali (pygame döngüsü, dosyaya skor yazma)
isabet vermez.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

_RISKY_IMPORTS = {
    "socket": "ağ soketi", "ctypes": "Windows API (ctypes)", "winreg": "kayıt defteri", "_winreg": "kayıt defteri",
    "subprocess": "başka program çalıştırma", "requests": "ağ erişimi", "urllib": "ağ erişimi", "http": "ağ erişimi",
    "ftplib": "ağ erişimi", "smtplib": "e-posta gönderme", "paramiko": "uzak bağlantı", "win32api": "Windows API",
}
# Yalnız `os.`/`shutil.` üzerinde riskli (list.remove, platform.system oyun kodunda olağan → isabet sayılmaz).
_OS_CALLS = {
    "remove": "dosya silme", "unlink": "dosya silme", "rmdir": "klasör silme", "removedirs": "klasör silme",
    "rmtree": "klasör silme", "system": "kabuk komutu", "popen": "kabuk komutu", "startfile": "program/dosya açma",
    "chmod": "izin değiştirme", "kill": "süreç öldürme", "move": "dosya taşıma",
}
_ANY_ATTR_CALLS = {"rmtree": "klasör silme", "unlink": "dosya silme", "startfile": "program/dosya açma"}
_NAME_CALLS = {"eval": "dinamik kod", "exec": "dinamik kod", "__import__": "dinamik içe aktarma"}
_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/])")
_JS_RISKS = [(re.compile(r"child_process|require\(['\"]fs['\"]\)\.(?:unlink|rm)|\bexecSync\b"), "sistem erişimi (JS)"),
             (re.compile(r"\bfetch\(|XMLHttpRequest|WebSocket\("), "ağ erişimi (JS)")]
CODE_EXTS = (".py", ".pyw", ".js", ".mjs", ".ps1", ".bat", ".cmd")
# Yalnız proje kodunu çalıştıran / derleyen `python -m` modülleri (yetenek tablosu; tek kaynak: kum havuzu
# `ws_tools._argv_problem` ve kırmızı çizginin proje biçimi `core/redline._proje_betigi`, Görev 9). `doctest` YOK
# (düzeltme 1): metin dosyalarındaki / belge dizgelerindeki örnekleri çalıştırır, tarama onları görmez — kum havuzu
# izin verse de kırmızı çizgi onu kabukta (opak) değerlendirir.
# (düzeltme 2 notu: `pytest` de YOK — üçüncü kişi koşucudur: eklentiler, ini `addopts`, `pytest_plugins`.)
PROJE_MODULLERI = frozenset({"py_compile", "compileall", "unittest"})
KUM_HAVUZU_MODULLERI = PROJE_MODULLERI | {"doctest", "pytest"}   # `ws_tools`'un izin verdiği -m modülleri (eski küme)
_SKIP_DIRS = {".lucy", "__pycache__", "node_modules", ".git", "venv", ".venv"}


def scan_python(text: str) -> list[str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []   # derlenmeyen kod zaten çalışmaz; doğrulayıcı yakalar
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0]
                if root in _RISKY_IMPORTS:
                    hits.append(f"{_RISKY_IMPORTS[root]} ({a.name})")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _RISKY_IMPORTS:
                hits.append(f"{_RISKY_IMPORTS[root]} ({node.module})")
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute):
                base = fn.value.id if isinstance(fn.value, ast.Name) else ""
                if base in ("os", "shutil") and fn.attr in _OS_CALLS:
                    hits.append(f"{_OS_CALLS[fn.attr]} ({base}.{fn.attr})")
                elif fn.attr in _ANY_ATTR_CALLS:
                    hits.append(f"{_ANY_ATTR_CALLS[fn.attr]} ({fn.attr})")
            elif isinstance(fn, ast.Name) and fn.id in _NAME_CALLS:
                hits.append(f"{_NAME_CALLS[fn.id]} ({fn.id})")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and _ABS_PATH.match(node.value):
            hits.append(f"çalışma klasörü dışı mutlak yol ({node.value[:40]})")
    return sorted(set(hits))


def scan_text(text: str, filename: str) -> list[str]:
    ext = Path(filename).suffix.lower()
    if ext in (".py", ".pyw"):
        return scan_python(text)
    if ext in (".js", ".mjs"):
        return sorted({why for rx, why in _JS_RISKS if rx.search(text)})
    if ext in (".ps1", ".bat", ".cmd"):
        return ["kabuk betiği"]
    return []


def scan_workspace(ws: str | Path) -> dict[str, list[str]]:
    """{göreli dosya: [isabet]} — yalnız isabetli dosyalar."""
    ws = Path(ws)
    out: dict[str, list[str]] = {}
    for p in ws.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in CODE_EXTS or set(p.relative_to(ws).parts) & _SKIP_DIRS:
            continue
        try:
            hits = scan_text(p.read_text(encoding="utf-8", errors="replace"), p.name)
        except OSError:
            continue
        if hits:
            out[str(p.relative_to(ws))] = hits
    return out


def reason(hits: dict[str, list[str]]) -> str:
    return "; ".join(f"{f}: {', '.join(h[:3])}" for f, h in list(hits.items())[:3])


# ================================================================ yapısal kod çözümlemesi (genel API, Adım 4 Görev 4)
# Yukarıdaki `scan_*` işlevleri isabet METNİ üretir (görev motorunun R2 sorusu; davranış korunur). Aşağıdaki
# `analyze_code` aynı taramanın YAPISAL hâlidir: kırmızı çizgi (`core/redline/shell.py`, Görev 9 `ctx["tarama"]`) için
# çağrı adı + etki sınıfı + çözülmüş yol argümanları. Tablolar dilin/kütüphanenin yetenek tablosudur (Python `ast` çağrı
# adları, Node `fs` yöntemleri); Eray'ın sözünü okumaz (ADR-043). Çözülemeyen hedef ya da tanınmayan modül → opak
# (fail-closed: karar yargıca/çizgiye).

from dataclasses import dataclass, field  # noqa: E402

# Etki sınıfları: okuma | yazma | yikici | surec | sistem | ag | opak
_PY_PATH_CALLS: dict[str, tuple[str, tuple[int, ...], dict]] = {
    # ad: (sınıf, yol argümanı sıraları, özellik)
    "shutil.rmtree": ("yikici", (0,), {"ozyinelemeli": True}),
    "os.remove": ("yikici", (0,), {}), "os.unlink": ("yikici", (0,), {}), "os.rmdir": ("yikici", (0,), {}),
    "os.removedirs": ("yikici", (0,), {}),
    "os.truncate": ("yazma", (0,), {"ustune_yazma": True}),
    # final fix 1 K1: taşıma / yeniden adlandırma `tasima` (kaynak = 0. argüman): yeni yol kaynağın sahipliğini devralır
    "shutil.move": ("yazma", (0, 1), {"ustune_yazma": True, "ustune_hedef": 1, "tasima": True}),
    "shutil.copy": ("yazma", (1,), {"ustune_yazma": True}),
    "shutil.copy2": ("yazma", (1,), {"ustune_yazma": True}), "shutil.copyfile": ("yazma", (1,), {"ustune_yazma": True}),
    "shutil.copytree": ("yazma", (1,), {}), "os.rename": ("yazma", (0, 1), {"tasima": True}),
    "os.renames": ("yazma", (0, 1), {"tasima": True}),
    "os.replace": ("yazma", (0, 1), {"ustune_yazma": True, "ustune_hedef": 1, "tasima": True}), "os.makedirs": ("yazma", (0,), {}),
    "os.mkdir": ("yazma", (0,), {}), "os.chmod": ("yazma", (0,), {}),
    "send2trash.send2trash": ("yazma", (0,), {"cop": True}),
}
_PY_PATH_METHODS: dict[str, tuple[str, dict]] = {   # pathlib.Path yöntemleri (alıcı = yol)
    "unlink": ("yikici", {}), "rmdir": ("yikici", {}),
    "write_text": ("yazma", {"ustune_yazma": True}), "write_bytes": ("yazma", {"ustune_yazma": True}),
    "touch": ("yazma", {}), "mkdir": ("yazma", {}), "rename": ("yazma", {"tasima": True}),
    "replace": ("yazma", {"ustune_yazma": True, "ustune_hedef": 1, "tasima": True}),
    "chmod": ("yazma", {}),
    # Görev 9 düzeltme 1: bağlantı oluşturma (bağın yolu hedefin sahipliğini devralır — kırmızı çizgi `baglanti_hedefleri`)
    "symlink_to": ("yazma", {"baglanti": True}), "hardlink_to": ("yazma", {"baglanti": True}),
}
_PY_ANY_DESTRUCTIVE = ("unlink", "rmdir", "rmtree")     # alıcısı bilinmeyen nesnede de yıkıcı olabilir
_PY_PROC = {"subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output",
            "subprocess.Popen", "subprocess.getoutput", "subprocess.getstatusoutput", "os.system", "os.popen",
            "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell"}
_PY_PROC_PREFIX = ("os.spawn", "os.exec", "os.startfile", "os.kill", "os.posix_spawn")
_PY_OPAQUE = {"eval", "exec", "compile", "__import__", "importlib.import_module", "runpy.run_path", "runpy.run_module",
              # dolaylı ad erişimi: hangi işlevin çağrıldığı yapısal görünmez
              "getattr", "setattr", "vars", "globals", "locals", "operator.attrgetter", "operator.methodcaller",
              "builtins.getattr", "builtins.vars", "builtins.globals", "builtins.locals", "builtins.__import__",
              "inspect.getmembers", "inspect.getmembers_static", "inspect.getattr_static"}   # yansıma (final wave 13)
_PY_OPAQUE_PREFIX = ("importlib.", "runpy.", "logging.config.")   # logging.config: yapılandırmadan dosya işleyicileri
# Dosya AÇAN kitaplık çağrıları (Görev 9 düzeltme 1; `open()` ile aynı kural — kip yazma/ekleme ise hedef yola yazma):
# ad: (yol argümanı sırası, kip argümanı sırası ya da None, varsayılan kip, üzerine yazma her zaman mı). Yol anahtar
# sözcükle de verilebilir (`_ACAN_YOL_ANAHTARLARI`). Yetenek tablosu (kitaplığın kendi imzası).
_PY_ACAN: dict[str, tuple[int, int | None, str, bool]] = {
    "gzip.open": (0, 1, "rb", False), "gzip.GzipFile": (0, 1, "rb", False),
    "bz2.open": (0, 1, "rb", False), "bz2.BZ2File": (0, 1, "r", False),
    "lzma.open": (0, 1, "rb", False), "lzma.LZMAFile": (0, 1, "r", False),
    "io.FileIO": (0, 1, "r", False),
    "logging.FileHandler": (0, 1, "a", False), "logging.handlers.WatchedFileHandler": (0, 1, "a", False),
    "logging.handlers.RotatingFileHandler": (0, 1, "a", True),       # döndürme eski dosyaları yeniden adlandırır/siler
    "logging.handlers.TimedRotatingFileHandler": (0, None, "a", True),
    "sqlite3.connect": (0, None, "w", True),                           # veritabanı dosyasını oluşturur/değiştirir
}
_ACAN_YOL_ANAHTARLARI = ("filename", "database", "file", "name")
_PY_TEMP_DIR = {"tempfile.mkstemp": 2, "tempfile.mkdtemp": 2, "tempfile.NamedTemporaryFile": None,
                "tempfile.TemporaryFile": None, "tempfile.SpooledTemporaryFile": None,
                "tempfile.TemporaryDirectory": 2}   # `dir=` (ya da konumsal sıra): yeni dosya/klasör o klasörde
_XML_AGAC = ("xml.etree.ElementTree.ElementTree", "xml.etree.ElementTree.parse", "xml.etree.cElementTree.ElementTree",
             "xml.etree.cElementTree.parse")
# Dinamik erişim yerleşikleri: ada her başvuru (takma ad dahil) opaktır.
_PY_DYNAMIC_BUILTINS = {"eval", "exec", "compile", "getattr", "setattr", "delattr", "__import__", "globals", "locals",
                        "vars", "breakpoint", "__builtins__"}
# Yansıma kaçışı dunder'ları (final wave item 13: kara liste). Yalnız bunlar (ad, öznitelik ya da dize sabiti olarak)
# opaktır; sıradan kod (`type(x).__class__.__name__`, '__pycache__', `__slots__`, `super().__eq__(o)`, `__file__`) açıktır.
_PY_REFLECT_ESCAPES = frozenset({
    "__dict__", "__getattribute__", "__getattr__", "__setattr__", "__delattr__", "__globals__", "__builtins__",
    "__subclasses__", "__bases__", "__base__", "__mro__", "__code__", "__closure__", "__func__", "__self__",
    "__loader__", "__spec__", "__import__", "__reduce__", "__reduce_ex__", "__init_subclass__",
    # final fix 1 K2: frame / traceback reflection (a frame's globals reach `os` without naming it)
    "_getframe", "_current_frames", "f_globals", "f_locals", "f_builtins", "f_back", "gi_frame", "cr_frame",
    "ag_frame", "tb_frame", "__traceback__"})
# final fix 1 K2: module-table / object-graph reflection (`sys.modules['os'].system(...)`, gc referrers). Referencing
# the `sys` / `gc` module object itself other than as an attribute base (`s = sys; s.modules`) is opaque as well.
_PY_REFLECT_QUAL = frozenset({"sys.modules", "sys._getframe", "sys._current_frames", "gc.get_objects",
                              "gc.get_referrers", "gc.get_referents"})
_PY_REFLECT_MODULES = frozenset({"sys", "gc"})
_PY_CHDIR = {"os.chdir", "os.fchdir", "contextlib.chdir"}
_PY_NET_MODULES = {"socket", "requests", "urllib", "http", "ftplib", "smtplib", "paramiko", "aiohttp", "httpx",
                   "telnetlib", "poplib", "imaplib", "xmlrpc", "websocket", "websockets"}
_PY_SYSTEM_MODULES = {"ctypes", "winreg", "_winreg", "win32api", "win32file", "win32con", "pywintypes", "msvcrt",
                      "_winapi", "multiprocessing", "signal"}
# Bilinen, kendi başına dünyaya dokunmayan modüller (yan etkili yolları yukarıdaki tablolarda: os, shutil, pathlib,
# subprocess, io, open). Listede olmayan modül → opak (ne yaptığı bilinmiyor).
_PY_KNOWN_MODULES = {
    "os", "sys", "shutil", "pathlib", "subprocess", "io", "math", "cmath", "json", "re", "random", "statistics",
    "itertools", "functools", "operator", "collections", "string", "textwrap", "decimal", "fractions", "datetime",
    "time", "calendar", "platform", "locale", "unicodedata", "hashlib", "hmac", "base64", "binascii", "uuid", "pprint",
    "typing", "dataclasses", "enum", "heapq", "bisect", "array", "struct", "copy", "numbers", "glob", "fnmatch",
    "tempfile", "shlex", "argparse", "html", "difflib", "secrets", "zlib", "gzip", "bz2", "lzma", "csv", "abc",
    "contextlib", "traceback", "warnings", "inspect", "keyword", "token", "tokenize", "ast", "codecs", "getpass",
    "colorsys", "graphlib", "zoneinfo", "ipaddress", "string", "builtins", "send2trash", "asyncio", "threading",
    "queue", "logging", "configparser", "tomllib", "sqlite3", "xml", "email",
}
_OS_READ = {"getcwd", "listdir", "scandir", "walk", "stat", "lstat", "getenv", "getpid", "cpu_count", "urandom",
            "getlogin", "get_terminal_size", "fspath", "access", "fsencode", "fsdecode", "sep", "linesep", "name",
            "environ", "path", "getppid", "devnull", "pathsep", "curdir", "pardir", "times", "umask", "chdir",
            "fchdir"}
_SHUTIL_READ = {"disk_usage", "which", "get_terminal_size"}

_JS_FS_METHODS: dict[str, tuple[str, dict]] = {
    "rmSync": ("yikici", {"ozyinelemeli": True}), "rm": ("yikici", {"ozyinelemeli": True}),
    "rmdirSync": ("yikici", {}), "rmdir": ("yikici", {}), "unlinkSync": ("yikici", {}), "unlink": ("yikici", {}),
    "writeFileSync": ("yazma", {"ustune_yazma": True}), "writeFile": ("yazma", {"ustune_yazma": True}),
    "appendFileSync": ("yazma", {}), "appendFile": ("yazma", {}), "truncateSync": ("yazma", {"ustune_yazma": True}),
    "truncate": ("yazma", {"ustune_yazma": True}), "mkdirSync": ("yazma", {}), "mkdir": ("yazma", {}),
    "renameSync": ("yazma", {"tasima": True}), "rename": ("yazma", {"tasima": True}),   # final fix 1 K1
    "copyFileSync": ("yazma", {"ustune_yazma": True, "arg": 1}),
    "copyFile": ("yazma", {"ustune_yazma": True, "arg": 1}), "cpSync": ("yazma", {"ustune_yazma": True, "arg": 1}),
    "cp": ("yazma", {"ustune_yazma": True, "arg": 1}),
}
_JS_FS_IMPORT = re.compile(r"""(?:const|let|var)\s+(\{[^}]*\}|\w+)\s*=\s*require\(\s*['"](?:node:)?fs(?:/promises)?['"]\s*\)"""
                           r"""|import\s+(?:\*\s+as\s+(\w+)|(\w+)|(\{[^}]*\}))\s+from\s+['"](?:node:)?fs(?:/promises)?['"]""")
_JS_STR = r"""(['"`])((?:\\.|(?!\1).)*)\1"""
_JS_OPAQUE = re.compile(r"\bchild_process\b|\beval\s*\(|\bexecSync\s*\(|\bspawnSync\s*\(|"
                        r"\bexecFile\w*\s*\(|\bprocess\.binding\s*\("
                        # final fix 1 K3: the Function constructor with or without `new` (`Function('return this')()`)
                        # and Reflect (`Reflect.get(globalThis, 'pro'+'cess')`) reach any global without naming it
                        r"|\b(?:Async|AsyncGenerator|Generator)?Function\s*\(|\bReflect\s*\.")
# Node: tanınan çekirdek modüller (dünyaya dokunan yolları yukarıdaki fs tablosunda / ağ ve alt süreç ayrıca). Bunun
# dışındaki her require/import (fs-extra, rimraf, del …) ne yaptığı bilinmeyen koddur → opak.
_JS_KNOWN_MODULES = {"fs", "fs/promises", "path", "os", "util", "url", "events", "stream", "buffer", "crypto", "assert",
                     "querystring", "string_decoder", "timers", "readline", "zlib", "http", "https", "net", "dgram",
                     "tls", "process", "console", "perf_hooks", "worker_threads"}
# require('x') / import … from 'x' / import 'x' / import('x'): modül adı sabit mi, hangisi (grup 2/4 = ad; boş
# eşleşen son grup = sabit olmayan argüman).
_JS_REQUIRE = re.compile(r"""\brequire\s*\(\s*(?:(['"])([^'"`]*)\1\s*\)|())""")
_JS_IMPORT = re.compile(r"""\bimport\s*(?:[\w*{}\s,$]+?\s*from\s*)?(['"])([^'"]*)\1|\bimport\s*\(\s*(?:(['"])([^'"]*)\3\s*\)|())""")
_JS_REQUIRE_LITERAL = re.compile(r"""require\s*\(\s*(['"])[^'"`]*\1\s*\)""")
_JS_LOADER_ACCESS = re.compile(r"\bprocess\s*\.\s*(?:mainModule|binding|dlopen|_linkedBinding)\b|\bmodule\s*\.\s*"
                               r"(?:require|constructor)\b|\bcreateRequire\b"
                               # final wave item 13: computed global access (globalThis['req'+'uire']) and the
                               # Function-constructor escape (`(()=>{}).constructor("code")()`). Final fix 1 M-d:
                               # only real escapes — `.constructor.constructor`, computed `['constructor']`, a call
                               # with a string argument, a call with arguments on anything but `this`, and the
                               # constructor value leaking into a variable/argument. `this.constructor()`,
                               # `new this.constructor(a)`, `obj.constructor.name`, `x.constructor === F` stay clear.
                               r"|(?<![\w$.])(?:globalThis|global)\s*\["
                               r"|\.\s*constructor\s*\.\s*constructor\b"
                               r"|\[\s*(['\"`])constructor\1\s*\]"
                               r"|\.\s*constructor\s*\(\s*['\"`]"
                               r"|(?<!\bthis)\.\s*constructor\s*\(\s*[^)\s]"
                               r"|\.\s*constructor\s*(?=[;,)\]}]|$)", re.M)
_JS_CHDIR = re.compile(r"\bprocess\s*\.\s*chdir\s*\(")
_JS_NET = re.compile(r"\bfetch\s*\(|XMLHttpRequest|WebSocket\s*\(|\brequire\(\s*['\"](?:node:)?(?:https?|net|dgram|tls)['\"]")


@dataclass
class CodeCall:
    """Kodda dünyaya dokunan bir çağrı. `yollar` çözülmüş yol argümanları (çözülemeyen → None öğesi)."""
    ad: str
    sinif: str
    yollar: list = field(default_factory=list)
    ozellik: dict = field(default_factory=dict)
    satir: int = 0
    alt_komut: object = None      # subprocess / os.system sabit argümanı: list[str] (argv) ya da str (kabuk satırı)
    kabuk: bool = False           # alt_komut kabuk satırı mı (shell=True / os.system)
    neden: str = ""

    @property
    def cozuldu(self) -> bool:
        return all(isinstance(y, str) and y for y in self.yollar)


@dataclass
class CodeAnalysis:
    dil: str
    cagrilar: list = field(default_factory=list)
    opak: bool = False
    opak_neden: str = ""
    hata: str = ""
    # 6m (F5b): files the code OPENS FOR READING. `okunan` = the resolved paths (the shell analysis turns them into a read
    # effect so `core/secret_guard` sees a token path built at run time from constants); `dinamik_okuma` = at least one read
    # whose path the analysis cannot resolve (inline code treats that as opaque: the intent judge decides).
    okunan: list = field(default_factory=list)
    dinamik_okuma: bool = False
    # 6m (F5b fallback): the code names Lucy's own key module (`core.api_auth`) — a resolved module reference (import /
    # attribute chain), not a word match. Inline code that does is a read of the key (`core/secret_guard`).
    anahtar_modulu: bool = False


def _lang_of(lang_or_filename: str) -> str:
    s = str(lang_or_filename or "").lower()
    if s in ("python", "py", ".py", ".pyw") or s.endswith((".py", ".pyw")):
        return "python"
    if s in ("node", "js", "javascript", ".js", ".mjs", ".cjs") or s.endswith((".js", ".mjs", ".cjs")):
        return "node"
    return s


@dataclass(frozen=True)
class YerelModuller:
    """Çalışma klasörünün KENDİ modülleri (Görev 9): içe aktarılan yerel modülün kodu AYNI taramada ayrıca çözümlenir,
    bu yüzden "bilinmeyen modül" (opak) sayılmaz. Yalnız `analyze_workspace` kurar (tek başına satır içi kodda yok →
    fail-closed). `py`: Python modül/paket adları (kod dosyası kökleri + kod içeren klasör adları); `js`: Node göreli
    modüllerinin uzantısız mutlak yolları (casefold; `index.js` için klasörün kendisi). Yapı tablosudur, söz okumaz."""
    py: frozenset = frozenset()
    js: frozenset = frozenset()


def analyze_code(text: str, lang_or_filename: str, *, env: dict | None = None, home: str | None = None,
                 cwd: str = "", yerel: YerelModuller | None = None, dosya: str = "") -> CodeAnalysis:
    """Satır içi kodun ya da betik dosyasının YAPISAL çözümlemesi (çalıştırılmaz). `env` ortam değişkenleri (derlem:
    `ortam_degiskenleri`; None → gerçek `os.environ`), `home` `~` açılımı. Python → `ast`; Node → `fs` yöntem yapısı.
    Başka dil → opak. `yerel` + `dosya` (çözümlenen dosyanın yolu; Node göreli modülü için): çalışma klasörünün kendi
    modülleri bilinmeyen sayılmaz (yalnız `analyze_workspace`)."""
    lang = _lang_of(lang_or_filename)
    if lang == "python":
        return _analyze_python(text or "", env, home, cwd, yerel)
    if lang == "node":
        return _analyze_js(text or "", env, home, cwd, yerel, dosya)
    return CodeAnalysis(lang, opak=True, opak_neden=f"desteklenmeyen dil: {lang or '?'}")


_KOD_UZANTILARI = (".py", ".pyw", ".js", ".mjs", ".cjs")
# Python'un her çalıştırmada KENDİLİĞİNDEN yüklediği başlangıç kancaları (yorumlayıcının yetenek tablosu): içe aktarma
# yolundaki bir klasörde bulunurlarsa betik içe aktarmasa da çalışırlar.
_BASLANGIC_ADLARI = frozenset({"sitecustomize.py", "usercustomize.py"})


def _kod_dosyalari(ws: Path) -> tuple[list[Path], tuple[str, ...]]:
    """Çalışma klasörünün Python/Node dosyaları (sıralı) + dolaşılmayan, nokta ile başlamayan kod klasörlerinin göreli
    yolları (`venv`, `node_modules`; test keşfi bunlara inebilir). `_SKIP_DIRS` (kurulan paketler `.lucy/pkgs`,
    `node_modules`, sanal ortam…) dolaşılmaz: içleri üçüncü kişi kodudur, yerel sayılmaz ve TARANMAZ — oradaki bir betik
    proje biçiminde çalıştırılamaz (kırmızı çizgi onu kabukta okur; Görev 9 düzeltme 1)."""
    import os

    out: list[Path] = []
    atlanan: list[str] = []
    for root, dirs, files in os.walk(ws):
        for d in dirs:
            if d in _SKIP_DIRS and _kesfe_acik(Path(root) / d):
                atlanan.append(str((Path(root) / d).relative_to(ws)))
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        out.extend(Path(root) / f for f in sorted(files) if f.lower().endswith(_KOD_UZANTILARI))
    return out, tuple(sorted(atlanan))


def _kesfe_acik(d: Path) -> bool:
    """Dolaşılmayan klasöre test keşfi (`unittest`: `__init__.py`'li her klasörü paket olarak içe aktarır) taranmamış
    kod bulabilir mi (Görev 9 düzeltme 2, N3). Noktasız `venv`/`node_modules` her zaman; `__pycache__` içinde `.py`
    varsa (Python'un kendisi oraya yalnız `.pyc` yazar); nokta ile başlayanlar `__init__.py` varsa. Ucuz: yalnız o
    klasörün kendi listesi, içine inilmez."""
    if d.name == "__pycache__":
        try:
            return any(f.name.lower().endswith((".py", ".pyw")) for f in d.iterdir())
        except OSError:
            return True          # okunamadı → bilinmiyor (fail-closed)
    if d.name.startswith("."):
        return (d / "__init__.py").exists()
    return True


def _kurulu(ad: str, arama_yolu: list[str]) -> bool:
    """`ad` modülü/paketi projenin DIŞINDA (projenin paket klasörü, standart kitaplık, site-packages) bulunuyor mu.
    Yalnız dosya sistemi araması (`PathFinder.find_spec`; hiçbir şey içe aktarılmaz). Bulunursa projenin isim alanı
    (namespace) klasörü onu gölgeleyemez: çalışma anında kurulu olan yüklenir."""
    import importlib.machinery
    import sys

    if ad in sys.builtin_module_names:
        return True
    try:
        return importlib.machinery.PathFinder.find_spec(ad, arama_yolu) is not None
    except (ImportError, OSError, ValueError, AttributeError):
        return True              # bilinemedi → kurulu say (yerel sayılmaz → opak; fail-closed)


def _yerel_moduller(ws: Path, files: list[Path], betik_klasoru: Path, arama_yolu: list[str]) -> YerelModuller:
    """Çalışma ANINDA projeden yüklenecek modüller (Görev 9 düzeltme 1: koçan dosya kurulu paketi maskelemesin).
    Python içe aktarma yolunun başı çalışan betiğin klasörüdür (`sys.path[0]`; `-m` biçiminde çalışma klasörü): yerel
    yalnız o klasördeki taranan `<ad>.py`, `__init__.py`'li paket ve — aynı adlı modül/paket başka yerde (`.lucy/pkgs`,
    standart kitaplık, site-packages) BULUNMUYORSA — isim alanı klasörüdür. Başka alt klasördeki koçan (`yardim/psutil.py`)
    yerel DEĞİLDİR (`import psutil` kurulu psutil'i yükler → opak). Node: göreli modül dosyaya göre çözülür (yalnız
    taranan dosyalar)."""
    import ntpath
    import sys

    py: set[str] = set()
    js: set[str] = set()
    kok = ntpath.normcase(str(betik_klasoru))
    paketler: set[str] = set()
    isim_alani: set[str] = set()
    for p in files:
        if p.suffix.lower() in (".py", ".pyw"):
            if ntpath.normcase(str(p.parent)) == kok:
                py.add(p.stem)
            else:
                # betik klasörünün doğrudan alt klasörü (paket adayı)
                try:
                    alt = p.relative_to(betik_klasoru).parts
                except ValueError:
                    continue
                if len(alt) >= 2:
                    (paketler if (betik_klasoru / alt[0] / "__init__.py").is_file() else isim_alani).add(alt[0])
        else:
            js.add(ntpath.normpath(str(p.with_suffix(""))).casefold())
            if p.stem.lower() == "index":
                js.add(ntpath.normpath(str(p.parent)).casefold())
    py |= paketler
    py |= {ad for ad in isim_alani - paketler if not _kurulu(ad, arama_yolu)}
    return YerelModuller(frozenset(a for a in py if a not in sys.builtin_module_names), frozenset(js))


class Tarama(dict):
    """`analyze_workspace` sonucu: `{göreli dosya: CodeAnalysis}` (yalnız etkili/opak dosyalar) + taramanın kendisi
    hakkında olgular (Görev 9 düzeltme 1; kırmızı çizginin proje biçimi bunlara bakar):
    - `dosyalar`: TARANAN kod dosyalarının göreli yolları (casefold) — proje biçiminde yalnız bunlar çalıştırılabilir;
    - `atlanan_klasorler`: dolaşılmayan kod klasörleri (`venv`, `node_modules`; test keşfi bunlara inebilir);
    - `betik_klasoru`: yerel modül kümesinin kurulduğu içe aktarma yolu başı;
    - `icin(klasor)`: çalışan betiğin klasörü farklıysa aynı ayarlarla yeniden tarama (salt okuma)."""

    def __init__(self, *args, ayar: dict | None = None, dosyalar=(), atlanan=(), betik_klasoru: str = ""):
        super().__init__(*args)
        self.ayar = dict(ayar or {})
        self.dosyalar = frozenset(dosyalar)
        self.atlanan_klasorler = tuple(atlanan)
        self.betik_klasoru = str(betik_klasoru)

    def icin(self, betik_klasoru: str | Path) -> "Tarama":
        import ntpath

        if ntpath.normcase(str(betik_klasoru)) == ntpath.normcase(self.betik_klasoru):
            return self
        return analyze_workspace(**{**self.ayar, "betik_klasoru": betik_klasoru})


def analyze_workspace(ws: str | Path, *, env: dict | None = None, home: str | None = None,
                      cwd: str | None = None, betik_klasoru: str | Path | None = None,
                      baslangic_klasorleri=()) -> Tarama:
    """{göreli dosya: CodeAnalysis} — çalışma klasöründeki Python/Node dosyaları (yalnız çağrısı ya da opaklığı olanlar).
    Görev 9 (`red_line` `ctx["tarama"]`): projenin kendi modülleri bilinmeyen sayılmaz (hepsi bu sonuçta çözümlenir);
    `cwd` verilirse göreli yollar her dosyada SÜRECİN çalışma klasörüne göre çözülür (görev motoru kodu proje kökünde
    çalıştırır); verilmezse her dosyanın kendi klasörü (eski davranış). `betik_klasoru`: çalışan betiğin klasörü
    (`sys.path[0]`; varsayılan çalışma klasörü). `baslangic_klasorleri`: çalıştırmanın içe aktarma yolundaki öteki
    klasörler (projenin paket klasörü `.lucy/pkgs` — `PYTHONPATH`): oradaki başlangıç kancası (`sitecustomize.py`,
    `usercustomize.py`, `*.pth`) taranmaz → OPAK kayıt (her çalıştırmada kendiliğinden yüklenir)."""
    import sys

    ws = Path(ws)
    kok = Path(betik_klasoru) if betik_klasoru else ws
    files, atlanan = _kod_dosyalari(ws)
    baslangic = [str(b) for b in (baslangic_klasorleri or ())]
    yerel = _yerel_moduller(ws, files, kok, baslangic + [p for p in sys.path if p])
    out = Tarama(ayar={"ws": ws, "env": env, "home": home, "cwd": cwd, "baslangic_klasorleri": tuple(baslangic)},
                 dosyalar={str(p.relative_to(ws)).casefold() for p in files}, atlanan=atlanan, betik_klasoru=str(kok))
    for p in files:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        res = analyze_code(text, p.name, env=env, home=home, cwd=str(p.parent) if cwd is None else cwd,
                           yerel=yerel, dosya=str(p))
        if res.cagrilar or res.opak:
            out[str(p.relative_to(ws))] = res
    for b in baslangic:
        bp = Path(b)
        try:
            kancalar = [q for q in bp.iterdir() if q.is_file()
                        and (q.name.lower() in _BASLANGIC_ADLARI or q.suffix.lower() == ".pth")] if bp.is_dir() else []
        except OSError:
            kancalar = [bp]      # okunamadı → bilinmiyor (fail-closed)
        for q in kancalar:
            try:
                ad = str(q.relative_to(ws))
            except ValueError:
                ad = str(q)
            out[ad] = CodeAnalysis("python", opak=True,
                                   opak_neden=f"her çalıştırmada kendiliğinden yüklenen başlangıç kodu: {q.name}")
    return out


# ---------------------------------------------------------------- yol çözümü (ortak)
def _env_get(env: dict | None, name: str):
    import os

    src = os.environ if env is None else env
    low = name.lower()
    for k, v in src.items():
        if str(k).lower() == low:
            return str(v)
    return None


def _home(env: dict | None, home: str | None):
    if home:
        return home
    if env is None:
        return str(Path.home())
    return _env_get(env, "USERPROFILE") or _env_get(env, "HOME")


def _norm_path(s: str, env: dict | None, home: str | None, cwd: str | None = ""):
    """Yol dizesini mutlak Windows biçimine çevirir (`~`, `%VAR%`, `/`); çözülemezse None. `cwd=""` → göreli yol göreli
    kalır (çağıran kendi çalışma klasörüyle çözer); `cwd=None` → çalışma klasörü BİLİNMİYOR (kod chdir yaptı): göreli
    yol çözülemez (None)."""
    if cwd is None and isinstance(s, str) and s.strip() and not (
            re.match(r"^[A-Za-z]:[\\/]", s.strip()) or s.strip().startswith(("\\\\", "//", "~"))):
        return None
    import ntpath

    if not isinstance(s, str) or not s.strip():
        return None
    s = s.strip()
    if s == "~" or s.startswith(("~/", "~\\")):
        h = _home(env, home)
        if not h:
            return None
        s = h + s[1:]
    if "%" in s:
        def sub(m):
            v = _env_get(env, m.group(1))
            return v if v is not None else m.group(0)
        s = re.sub(r"%([^%]+)%", sub, s)
        if re.search(r"%[^%]+%", s):
            return None
    s = s.replace("/", "\\")
    if not (re.match(r"^[A-Za-z]:\\", s) or s.startswith("\\\\")):
        if re.match(r"^[A-Za-z]:$", s):
            return s + "\\"
        if cwd:
            s = ntpath.join(cwd, s)
        else:
            return ntpath.normpath(s)
    return ntpath.normpath(s)


# ---------------------------------------------------------------- Python
class _PyResolver:
    def __init__(self, tree, env, home, cwd):
        self.env, self.home, self.cwd = env, home, cwd
        self.alias: dict[str, str] = {}
        self.assign: dict[str, list] = {}
        self.modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.modules.add(a.name.split(".")[0])
                    if a.asname:
                        self.alias[a.asname] = a.name
                    else:
                        self.alias.setdefault(a.name.split(".")[0], a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.modules.add(mod.split(".")[0])
                for a in node.names:
                    self.alias[a.asname or a.name] = f"{mod}.{a.name}" if mod else a.name
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                self.assign.setdefault(node.targets[0].id, []).append(node.value)

    def qual(self, fn) -> str:
        if isinstance(fn, ast.Name):
            return self.alias.get(fn.id, fn.id)
        if isinstance(fn, ast.Attribute):
            base = self.qual(fn.value)
            return f"{base}.{fn.attr}" if base else ""
        return ""

    def path(self, node, depth: int = 0):
        """Yol ifadesinin değeri (str) ya da None."""
        if depth > 12 or node is None:
            return None
        d = depth + 1
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            vals = self.assign.get(node.id) or []
            if len(vals) == 1:
                return self.path(vals[0], d)
            return None
        if isinstance(node, ast.JoinedStr):
            out = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    out.append(str(v.value))
                elif isinstance(v, ast.FormattedValue) and v.format_spec is None:
                    x = self.path(v.value, d)
                    if x is None:
                        return None
                    out.append(x)
                else:
                    return None
            return "".join(out)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
            a, b = self.path(node.left, d), self.path(node.right, d)
            if a is None or b is None:
                return None
            return (a.rstrip("\\/") + "\\" + b.lstrip("\\/")) if isinstance(node.op, ast.Div) else a + b
        if isinstance(node, ast.Subscript):
            q = self.qual(node.value)
            if q == "os.environ" and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                return _env_get(self.env, node.slice.value)
            return None
        if isinstance(node, ast.Call):
            q = self.qual(node.func)
            args = node.args
            if q in ("os.path.expanduser", "os.path.expandvars", "os.path.abspath", "os.path.realpath",
                     "os.path.normpath", "str", "os.fspath", "pathlib.Path", "pathlib.PurePath",
                     "pathlib.WindowsPath", "pathlib.PureWindowsPath", "Path") or q.endswith(".Path"):
                if not args:
                    return (self.cwd or None) if q.endswith("Path") else None
                parts = [self.path(a, d) for a in args]
                if any(p is None for p in parts):
                    return None
                s = "\\".join(p.strip("\\/") if i else p.rstrip("\\/") for i, p in enumerate(parts))
                if q == "os.path.expanduser" or s.startswith("~"):
                    h = _home(self.env, self.home)
                    if s.startswith("~") and not h:
                        return None
                    if s.startswith("~"):
                        s = h + s[1:]
                return s
            if q == "os.path.join":
                parts = [self.path(a, d) for a in args]
                if not parts or any(p is None for p in parts):
                    return None
                return "\\".join(p.strip("\\/") if i else p.rstrip("\\/") for i, p in enumerate(parts))
            if q in ("os.getenv", "os.environ.get") and args and isinstance(args[0], ast.Constant):
                return _env_get(self.env, str(args[0].value))
            if q in ("pathlib.Path.home", "Path.home", "os.path.expanduser") or q.endswith(".home"):
                return _home(self.env, self.home)
            if q in ("os.getcwd", "pathlib.Path.cwd") or q.endswith(".cwd"):
                return self.cwd or None     # chdir yapılmışsa self.cwd None
            if q in ("tempfile.gettempdir",):
                return _env_get(self.env, "TEMP")
            if isinstance(node.func, ast.Attribute) and node.func.attr in ("expanduser", "resolve", "absolute"):
                s = self.path(node.func.value, d)
                if s is not None and s.startswith("~"):
                    h = _home(self.env, self.home)
                    return (h + s[1:]) if h else None
                return s
        return None

    def norm(self, s):
        return _norm_path(s, self.env, self.home, self.cwd) if isinstance(s, str) else None


def _literal_command(node):
    """subprocess argümanı sabit mi: list[str] ya da str; değilse None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str)
                                                       for e in node.elts):
        return [e.value for e in node.elts]
    return None


_ACAN_ADLAR = ("open", "io.open", "builtins.open", "codecs.open")


def _kip(node, sira: int | None, varsayilan: str, anahtar: str = "mode") -> str:
    """Çağrının dosya kipi: konumsal sıra / anahtar sözcük sabitse o, sabit değilse "w" (bilinmiyor → yazma sayılır)."""
    mode = varsayilan
    if sira is not None and len(node.args) > sira:
        a = node.args[sira]
        mode = str(a.value) if isinstance(a, ast.Constant) else "w"
    for k in node.keywords:
        if k.arg == anahtar:
            mode = str(k.value.value) if isinstance(k.value, ast.Constant) else "w"
    return mode


def _acan_cagri(r: "_PyResolver", node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    q = r.qual(node.func)
    return q in _ACAN_ADLAR or q in _PY_ACAN or (isinstance(node.func, ast.Attribute) and node.func.attr == "open")


def _acik_dosyalar(tree, r: "_PyResolver") -> set:
    """Dosya NESNESİ tutan adlar (`f = open(…)`, `with open(…) as f`): onlara yazma hedefi yol değildir (açılış ayrıca
    sayıldı)."""
    out: set = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for it in n.items:
                if isinstance(it.optional_vars, ast.Name) and _acan_cagri(r, it.context_expr):
                    out.add(it.optional_vars.id)
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and _acan_cagri(r, n.value):
            out.add(n.targets[0].id)
    return out


def _dosya_nesnesi(r: "_PyResolver", node, acik: set) -> bool:
    if isinstance(node, ast.Name):
        return node.id in acik
    if isinstance(node, ast.Call):
        return _acan_cagri(r, node) or r.qual(node.func) in ("io.BytesIO", "io.StringIO")
    return isinstance(node, ast.Attribute) and r.qual(node) in ("sys.stdout", "sys.stderr", "sys.stdout.buffer")


def _yol_benzeri(r: "_PyResolver", recv) -> bool:
    """Alıcı bir yol nesnesi mi (`Path(...)`, `Path.home() / x`, tekil atamayla yol) — `pathlib` yöntemleri için."""
    if isinstance(recv, ast.BinOp):
        return True
    if isinstance(recv, ast.Call):
        q = r.qual(recv.func)
        return q.endswith("Path") or q.endswith((".home", ".cwd"))
    if isinstance(recv, ast.Name):
        vals = r.assign.get(recv.id) or []
        return len(vals) == 1 and isinstance(vals[0], (ast.Call, ast.BinOp)) and not _acan_cagri(r, vals[0])
    return False


def _xml_agaci(r: "_PyResolver", recv) -> bool:
    """Alıcı bir ElementTree ağacı mı (`ET.ElementTree(...)`, `ET.parse(...)`, tekil atamayla)."""
    if isinstance(recv, ast.Name):
        vals = r.assign.get(recv.id) or []
        recv = vals[0] if len(vals) == 1 else None
    return isinstance(recv, ast.Call) and r.qual(recv.func) in _XML_AGAC


def _acan(res: CodeAnalysis, r: "_PyResolver", node, q: str, line: int, acik: set) -> None:
    """Dosya açan kitaplık çağrısı (`_PY_ACAN`, `logging.basicConfig(filename=…)`): yazma/ekleme kipinde hedef yola
    yazma (`open()` ile aynı). Dosya nesnesi verilirse (açılışı ayrıca sayıldı) ya da yol yoksa etki yok."""
    kw = {k.arg: k.value for k in node.keywords if k.arg}
    if q == "logging.basicConfig":
        hedef = kw.get("filename")
        mode, ustune = _kip(node, None, "a", "filemode"), False
    else:
        yi, mi, mdef, ustune = _PY_ACAN[q]
        hedef = node.args[yi] if len(node.args) > yi else next(
            (kw[k] for k in _ACAN_YOL_ANAHTARLARI if k in kw), None)
        mode = mdef if mi is None else _kip(node, mi, mdef)
    if hedef is None or _dosya_nesnesi(r, hedef, acik):
        return
    if q == "sqlite3.connect" and isinstance(hedef, ast.Constant) and hedef.value == ":memory:":
        return
    if any(ch in mode for ch in "wax+"):
        res.cagrilar.append(CodeCall(q, "yazma", [r.norm(r.path(hedef))], {"ustune_yazma": ustune or "w" in mode},
                                     line))


_ANAHTAR_MODULU = "core.api_auth"


def _anahtar_modulu_mu(tree, r: "_PyResolver") -> bool:
    """The code imports or reaches `core.api_auth` (`import core.api_auth`, `from core import api_auth`, `from core.api_auth
    import token`, `core.api_auth.token()` through any alias)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name == _ANAHTAR_MODULU or a.name.startswith(_ANAHTAR_MODULU + ".") for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == _ANAHTAR_MODULU or mod.startswith(_ANAHTAR_MODULU + "."):
                return True
            if mod == "core" and any(a.name == "api_auth" for a in node.names):
                return True
        elif isinstance(node, (ast.Name, ast.Attribute)):
            q = r.qual(node)
            if q == _ANAHTAR_MODULU or q.startswith(_ANAHTAR_MODULU + "."):
                return True
    return False


def _okuma_notu(res: CodeAnalysis, yol) -> None:
    """6m: a file opened for reading — its resolved path is recorded, an unresolvable one is flagged."""
    if isinstance(yol, str) and yol:
        res.okunan.append(yol)
    else:
        res.dinamik_okuma = True


def _analyze_python(text: str, env, home, cwd, yerel: YerelModuller | None = None) -> CodeAnalysis:
    res = CodeAnalysis("python")
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError) as exc:
        res.hata = f"SyntaxError: {exc}"
        res.opak, res.opak_neden = True, "Python kodu ayrıştırılamadı"
        return res
    r = _PyResolver(tree, env, home, cwd)
    res.anahtar_modulu = _anahtar_modulu_mu(tree, r)
    acik = _acik_dosyalar(tree, r)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    if any(r.qual(n.func) in _PY_CHDIR for n in calls):
        r.cwd = None        # çalışma klasörü değişti (nerede/ne zaman yapısal izlenmez) → göreli yollar çözülemez
    # Güvenlik ağı: yan etkili bir işleve DOĞRUDAN çağrı dışında başvuru (f = shutil.rmtree; map(os.remove, …);
    # callback olarak p.unlink) → hangi argümanla çağrılacağı görünmez → opak.
    func_ids = {id(n.func) for n in calls}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Name, ast.Attribute)) or id(node) in func_ids:
            continue
        q = r.qual(node)
        hit = q in _PY_PATH_CALLS or q in _PY_PROC or q.startswith(_PY_PROC_PREFIX) or q in _PY_CHDIR \
            or q in ("open", "io.open", "builtins.open", "codecs.open") or q in _PY_ACAN or q == "logging.basicConfig" \
            or (q in _PY_OPAQUE and q not in ("vars", "globals", "locals") and isinstance(node, ast.Attribute)) \
            or (isinstance(node, ast.Attribute) and node.attr in _PY_ANY_DESTRUCTIVE)
        if hit:
            res.cagrilar.append(CodeCall(q or getattr(node, "attr", "?"), "opak", satir=getattr(node, "lineno", 0),
                                         neden=f"yan etkili işleve dolaylı başvuru: {q or getattr(node, 'attr', '?')}"))
    # Sınıf kuralı (takma ad / yansıma): dinamik erişim yerleşiklerine HER başvuru (çağrı olsun olmasın: g = getattr,
    # e = eval) ve yansıma kaçışı dunder'ları (`_PY_REFLECT_ESCAPES` kara listesi: __dict__, __getattribute__,
    # __builtins__, __subclasses__ …) → hangi işlevin çalışacağı yapısal görünmez → opak. Listede olmayan dunder
    # (`__class__.__name__`, `__slots__`, `super().__eq__`, `__file__`) sıradan koddur.
    attr_bases = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for node in ast.walk(tree):
        name = None
        if isinstance(node, (ast.Name, ast.Attribute)) and r.qual(node) in _PY_REFLECT_QUAL:
            name = r.qual(node)
        elif isinstance(node, ast.Name) and r.qual(node) in _PY_REFLECT_MODULES and r.qual(node) in r.modules \
                and id(node) not in attr_bases:
            name = r.qual(node)         # modül nesnesine takma ad (s = sys) → tablosu dolaylı erişilebilir
        elif isinstance(node, ast.Name):
            if node.id in _PY_DYNAMIC_BUILTINS or node.id in _PY_REFLECT_ESCAPES:
                name = node.id
        elif isinstance(node, ast.Attribute):
            if node.attr in _PY_REFLECT_ESCAPES:
                name = node.attr
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in _PY_REFLECT_ESCAPES:
            name = node.value           # vars(x)['__dict__'] / getattr(o, '__globals__') gibi dize ile erişim
        if name is not None:
            res.cagrilar.append(CodeCall(name, "opak", satir=getattr(node, "lineno", 0),
                                         neden=f"dinamik / yansıtıcı erişim: {name}"))
    yerel_py = yerel.py if yerel is not None else frozenset()   # projenin kendi modülleri (kodları ayrıca çözümlenir)
    unknown = sorted(m for m in r.modules if m and m not in _PY_KNOWN_MODULES and m not in _PY_NET_MODULES
                     and m not in _PY_SYSTEM_MODULES and m != "__future__" and m not in yerel_py)
    if unknown:
        res.opak, res.opak_neden = True, f"bilinmeyen modül: {', '.join(unknown[:3])}"
    for m in sorted(r.modules & _PY_NET_MODULES):
        res.cagrilar.append(CodeCall(f"import {m}", "ag", neden="ağ erişimi"))
    for m in sorted(r.modules & _PY_SYSTEM_MODULES):
        res.cagrilar.append(CodeCall(f"import {m}", "opak", neden="Windows API / süreç denetimi"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        q = r.qual(node.func)
        line = getattr(node, "lineno", 0)
        if q in _PY_OPAQUE or q in ("builtins.eval", "builtins.exec") or q.startswith(_PY_OPAQUE_PREFIX):
            res.cagrilar.append(CodeCall(q, "opak", satir=line, neden="dinamik kod / dolaylı ad erişimi"))
            continue
        if q in _PY_CHDIR:
            continue            # yukarıda: göreli yollar çözülemez
        if q in _PY_ACAN or q == "logging.basicConfig":
            _acan(res, r, node, q, line, acik)
            continue
        if q in _PY_TEMP_DIR:
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            sira = _PY_TEMP_DIR[q]
            d = kw.get("dir") if "dir" in kw else (node.args[sira] if sira is not None and sira < len(node.args)
                                                  else None)
            if d is not None and not (isinstance(d, ast.Constant) and d.value is None):
                res.cagrilar.append(CodeCall(q, "yazma", [r.norm(r.path(d))], {}, line))   # yeni dosya/klasör orada
            continue
        if q in _PY_PATH_CALLS:
            sinif, idx, oz = _PY_PATH_CALLS[q]
            ys = [r.norm(r.path(node.args[i])) if i < len(node.args) else None for i in idx]
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            oz = dict(oz)
            dirs_ok = kw.get("dirs_exist_ok")
            if q == "shutil.copytree" and isinstance(dirs_ok, ast.Constant) and dirs_ok.value:
                oz["ustune_yazma"] = True
            if oz.get("tasima"):
                oz["aktarim_kaynaklari"] = [ys[0]]
            res.cagrilar.append(CodeCall(q, sinif, ys, oz, line))
            continue
        if q in ("open", "io.open", "builtins.open", "codecs.open"):
            mode = "r"
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                mode = str(node.args[1].value)
            for k in node.keywords:
                if k.arg == "mode":
                    mode = str(k.value.value) if isinstance(k.value, ast.Constant) else "w"
            if any(c in mode for c in "wax+"):
                y = r.norm(r.path(node.args[0])) if node.args else None
                res.cagrilar.append(CodeCall(q, "yazma", [y], {"ustune_yazma": "w" in mode}, line))
            elif node.args:
                _okuma_notu(res, r.norm(r.path(node.args[0])))
            continue
        if q in _PY_PROC or q.startswith(_PY_PROC_PREFIX):
            cmd = _literal_command(node.args[0]) if node.args else None
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            shell_kw = kw.get("shell")
            shell = q in ("os.system", "os.popen", "asyncio.create_subprocess_shell", "subprocess.getoutput",
                          "subprocess.getstatusoutput") or (isinstance(shell_kw, ast.Constant)
                                                            and bool(shell_kw.value))
            if q.startswith("os.kill"):
                res.cagrilar.append(CodeCall(q, "surec", satir=line, neden="süreç sonlandırma"))
                continue
            if q.startswith(("os.startfile",)):
                y = r.norm(r.path(node.args[0])) if node.args else None
                res.cagrilar.append(CodeCall(q, "surec", [y], {}, line, neden="dosya/program açma"))
                continue
            res.cagrilar.append(CodeCall(q, "surec", satir=line, alt_komut=cmd, kabuk=shell,
                                         neden="" if cmd is not None else "alt süreç argümanı sabit değil"))
            continue
        if isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            base_q = r.qual(node.func.value)
            root = base_q.split(".")[0] if base_q else ""
            if root == "os" and base_q == "os" and attr not in _OS_READ and q not in _PY_PATH_CALLS:
                res.cagrilar.append(CodeCall(q, "opak", satir=line, neden=f"tanınmayan os çağrısı: {attr}"))
                continue
            if base_q == "shutil" and attr not in _SHUTIL_READ:
                res.cagrilar.append(CodeCall(q, "opak", satir=line, neden=f"tanınmayan shutil çağrısı: {attr}"))
                continue
            if root in _PY_NET_MODULES or root in _PY_SYSTEM_MODULES:
                continue        # modül düzeyinde zaten kaydedildi
            recv = node.func.value
            if attr == "open" and _yol_benzeri(r, recv):
                # Görev 9 düzeltme 1: `Path(x).open("w")` — `open()` ile aynı kural
                mode = _kip(node, 0, "r")
                if any(ch in mode for ch in "wax+"):
                    res.cagrilar.append(CodeCall("pathlib.Path.open", "yazma", [r.norm(r.path(recv))],
                                                 {"ustune_yazma": "w" in mode}, line))
                else:
                    _okuma_notu(res, r.norm(r.path(recv)))
                continue
            if attr in ("read_text", "read_bytes") and _yol_benzeri(r, recv):
                _okuma_notu(res, r.norm(r.path(recv)))
                continue
            if attr == "write" and _xml_agaci(r, recv):
                # ElementTree.write(dosya_adı): verilen yola yazar (dosya nesnesine yazma zaten `open` ile sayıldı)
                hedef = node.args[0] if node.args else next(
                    (k.value for k in node.keywords if k.arg in ("file_or_filename", "file")), None)
                if hedef is not None and not _dosya_nesnesi(r, hedef, acik):
                    res.cagrilar.append(CodeCall("xml.etree.ElementTree.write", "yazma", [r.norm(r.path(hedef))],
                                                 {"ustune_yazma": True}, line))
                continue
            if attr in _PY_PATH_METHODS:
                if _yol_benzeri(r, recv) or attr in _PY_ANY_DESTRUCTIVE:
                    sinif, oz = _PY_PATH_METHODS[attr]
                    oz = dict(oz)
                    y = r.norm(r.path(recv))
                    ys = [y]
                    if attr in ("rename", "replace"):
                        ys.append(r.norm(r.path(node.args[0])) if node.args else None)
                        oz["aktarim_kaynaklari"] = [y]
                    if oz.pop("baglanti", False):
                        oz["baglanti_hedefleri"] = [r.norm(r.path(node.args[0])) if node.args else None]
                    res.cagrilar.append(CodeCall(f"pathlib.Path.{attr}", sinif, ys, oz, line))
                continue
            if attr in _PY_ANY_DESTRUCTIVE:
                res.cagrilar.append(CodeCall(attr, "yikici", [None], {}, line))
    return res


# ---------------------------------------------------------------- Node
def _yerel_js(spec: str, yerel: YerelModuller | None, dosya: str) -> bool:
    """Göreli Node modülü (`./x`, `../lib/y`) çalışma klasörünün kendi dosyası mı (kodu aynı taramada çözümlenir)."""
    import ntpath

    if yerel is None or not yerel.js or not dosya or not spec.startswith("."):
        return False
    low = ntpath.normpath(ntpath.join(ntpath.dirname(dosya), spec.replace("/", "\\"))).casefold()
    for ext in (".js", ".mjs", ".cjs"):
        if low.endswith(ext):
            low = low[:-len(ext)]
            break
    return low in yerel.js


def _analyze_js(text: str, env, home, cwd, yerel: YerelModuller | None = None, dosya: str = "") -> CodeAnalysis:
    res = CodeAnalysis("node")
    if _JS_OPAQUE.search(text):
        res.opak, res.opak_neden = True, "alt süreç / dinamik kod (JS)"
    if _JS_CHDIR.search(text):
        cwd = None          # process.chdir → göreli yollar çözülemez
    mods, dynamic = [], False
    for m in _JS_REQUIRE.finditer(text):
        if m.group(1):
            mods.append(m.group(2))
        else:
            dynamic = True
    for m in _JS_IMPORT.finditer(text):
        if m.group(1):
            mods.append(m.group(2))
        elif m.group(3):
            mods.append(m.group(4))
        elif "import(" in m.group(0).replace(" ", ""):
            dynamic = True
    unknown = sorted({x for x in mods if (x[5:] if x.startswith("node:") else x) not in _JS_KNOWN_MODULES
                      and not _yerel_js(x, yerel, dosya)})
    # Sınıf kuralı (takma ad): `require` adı yalnız `require('sabit')` biçiminde geçebilir; başka her geçiş
    # (`const r = require`, `require.call(…)`, `module.require`, `require[x]`) yükleyiciye dolaylı erişimdir → opak.
    for m in re.finditer(r"(?<![\w$])require(?![\w$])", text):
        before = text[:m.start()].rstrip()
        if before.endswith(".") or not _JS_REQUIRE_LITERAL.match(text, m.start()):
            dynamic = True
    if _JS_LOADER_ACCESS.search(text):
        dynamic = True
    if dynamic and not res.opak:
        res.opak, res.opak_neden = True, "sabit olmayan modül yükleme (JS)"
    elif unknown and not res.opak:
        res.opak, res.opak_neden = True, f"bilinmeyen modül (JS): {', '.join(unknown[:3])}"
    if _JS_NET.search(text):
        res.cagrilar.append(CodeCall("ağ", "ag", neden="ağ erişimi (JS)"))
    names: list[str] = [r"require\(\s*['\"](?:node:)?fs(?:/promises)?['\"]\s*\)", r"\bfs"]
    direct: set[str] = set()
    for m in _JS_FS_IMPORT.finditer(text):
        binding = m.group(1) or m.group(2) or m.group(3) or m.group(4) or ""
        if binding.startswith("{"):
            for part in binding.strip("{}").split(","):
                nm = part.split(":")[-1].split(" as ")[-1].strip()
                if nm:
                    direct.add(nm)
        elif binding:
            names.append(r"\b" + re.escape(binding))
    matched = 0
    recv = "(?:" + "|".join(names) + r")\s*(?:\.\s*promises\s*)?\.\s*(\w+)\s*\("
    calls = [(m.group(1), m.end()) for m in re.finditer(recv, text)]
    for nm in direct:
        calls += [(nm, m.end()) for m in re.finditer(r"(?<![\w.])" + re.escape(nm) + r"\s*\(", text)]
    for method, end in calls:
        if method not in _JS_FS_METHODS:
            continue
        matched += 1
        sinif, oz = _JS_FS_METHODS[method]
        oz = dict(oz)
        argi = oz.pop("arg", 0)
        rest = text[end:]
        ys = []
        lit = re.match(r"\s*" + _JS_STR, rest)
        if argi == 0:
            val = lit.group(2) if lit and "${" not in lit.group(2) else None
            ys.append(_norm_path(val.replace("\\\\", "\\"), env, home, cwd) if val else None)
            if method in ("rename", "renameSync") and lit:
                second = re.match(r"\s*,\s*" + _JS_STR, rest[lit.end():])
                ys.append(_norm_path(second.group(2), env, home, cwd) if second and "${" not in second.group(2)
                          else None)
        else:
            second = re.match(r"\s*" + _JS_STR + r"\s*,\s*" + _JS_STR, rest)
            val = second.group(4) if second and "${" not in second.group(4) else None
            ys.append(_norm_path(val, env, home, cwd) if val else None)
        if oz.get("tasima"):
            if len(ys) < 2:
                ys.append(None)          # yeni ad çözülemedi
            oz["aktarim_kaynaklari"] = [ys[0]]
        res.cagrilar.append(CodeCall(f"fs.{method}", sinif, ys, oz, text.count("\n", 0, end) + 1))
    # Güvenlik ağı: tablodaki bir fs yöntem adı yapısal yakalanmadan geçiyorsa (takma ad, dolaylı çağrı) → opak.
    total = sum(1 for m in re.finditer(r"(?<![\w$])(" + "|".join(_JS_FS_METHODS) + r")\s*\(", text))
    if total > matched and not res.opak:
        res.opak, res.opak_neden = True, "dosya sistemi çağrısı yapısal çözülemedi (JS)"
    return res
