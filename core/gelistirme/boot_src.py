"""Text of the sandbox bootloader `lucy_boot.py` and the `lucy_ext` SDK (ADR-056 S6.2), written by CORE.

CORE only WRITES these files (`yaz`, suggested target `runtime/boot/`, then granted RX through the runtime grant);
nothing here is imported or run in CORE (§1.7). The boot runs only inside `sandbox_win.spawn`:

  <interpreter> -I -B lucy_boot.py cagri  <kod_dizini> <paket.modul:fonksiyon>   one tool call
  <interpreter> -I -B lucy_boot.py saglik <kod_dizini> <paket.modul:fonksiyon>   import check (health)
  <interpreter> -I -B lucy_boot.py modul  <modul> [arguman...]                   pip / unittest / venv
  <interpreter> -I -B lucy_boot.py kontrol                                       Lucy's own controller code (play)

pip, tests and venv creation always go through the boot so the `os.mkdir(path, 0o700)` shim is active: CPython
>= 3.12.4 (CVE-2024-4030) gives such a folder a protected owner-only DACL without the AppContainer SID, so the creator
cannot use it (breaks `tempfile.mkdtemp`, pip). The shim drops 0o700 and inherits the parent ACL, which is already
private to Lucy's user + this container.

Protocol v1: one JSON object per line, `tur` names the message; at most `SATIR_SINIRI` bytes per line.
  extension -> CORE: merhaba{surum, kip}, ilerleme{metin}, log{metin}, llm{istek_id, mesajlar, rol}, sonuc{deger},
                     hata{tip, metin, iz}, bitti, api{istek_id, ad, args}   (api: `kontrol` mode only, answered by cevap)
  CORE -> extension: cagri{arac, args}, cevap{istek_id, deger | hata}, dur
The `kontrol` mode receives her code in the message (`cagri{arac:"kontrol", args:{kod, moduller?}}`, never a file):
it is compiled with a stripped builtins table (no open/exec/eval/compile/getattr/...; `__import__` is an allow-list
importer; `print` becomes a bounded `log`), `run(api)` is called, and every `api.<ad>(...)` is one `api` request
answered by CORE (the child has no screen and no input of its own: CORE does every look and every key).
The extension's protocol stream is a private duplicate of stdout; fd 1 is pointed at stderr, so a stray print never
corrupts it. Everything an extension sends is external data for CORE (S6 wraps it with `note_content`).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from core import gelistirme
from core.gelistirme import paths

PROTOKOL = 1
SATIR_SINIRI = 1 << 20        # engineering: bytes of one IPC line, both directions (S3 ipc enforces CORE side)
METIN_SINIRI = 4000           # engineering: characters of one log / ilerleme / error text in the SDK
BOOT_ADI = "lucy_boot.py"
SDK_PAKET = "lucy_ext"
KIPLER = ("cagri", "saglik", "modul", "kontrol")
EXT_MESAJLARI = ("merhaba", "ilerleme", "log", "llm", "sonuc", "hata", "bitti", "api")
CORE_MESAJLARI = ("cagri", "cevap", "dur")

BOOT_SRC = '''"""Lucy sandbox bootloader (written by CORE, read-only inside the sandbox; protocol v__PROTOKOL__)."""
import os
import sys

_BOOT_DIR = os.path.dirname(os.path.abspath(__file__))
_orig_mkdir = os.mkdir


def _mkdir(path, mode=0o777, *, dir_fd=None):
    # CPython >= 3.12.4 gives mode 0o700 an owner-only protected DACL without the AppContainer SID.
    if mode == 0o700:
        mode = 0o777
    return _orig_mkdir(path, mode, dir_fd=dir_fd)


os.mkdir = _mkdir
sys.dont_write_bytecode = True
if _BOOT_DIR not in sys.path:
    sys.path.insert(0, _BOOT_DIR)


def _main(argv):
    import lucy_ext

    if len(argv) < 2:
        sys.stderr.write("lucy_boot: kip eksik\\n")
        return 2
    kip = argv[1]
    if kip == "modul":
        if len(argv) < 3:
            sys.stderr.write("lucy_boot: modul adi eksik\\n")
            return 2
        import runpy

        sys.argv = [argv[2], *argv[3:]]
        runpy.run_module(argv[2], run_name="__main__", alter_sys=True)
        return 0
    if kip == "kontrol":
        if len(argv) != 2:
            sys.stderr.write("lucy_boot: kullanim: kontrol\\n")
            return 2
        return lucy_ext._kontrol()
    if kip in ("cagri", "saglik"):
        if len(argv) != 4:
            sys.stderr.write("lucy_boot: kullanim: cagri|saglik <kod_dizini> <paket.modul:fonksiyon>\\n")
            return 2
        return lucy_ext._calistir(kip, argv[2], argv[3])
    sys.stderr.write("lucy_boot: bilinmeyen kip: %s\\n" % kip)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
'''

SDK_SRC = '''"""lucy_ext: the extension side of Lucy's sandbox IPC (protocol v__PROTOKOL__, JSON lines).

    import lucy_ext
    lucy_ext.ilerleme("yarisi bitti")   # progress: a working job is not closed by the watchdog
    lucy_ext.log("ara bilgi")           # a log line for Lucy
    lucy_ext.llm("soru")                # one model call through CORE (only with izinler.llm); returns the text
    lucy_ext.arac()                     # name of the tool being called
    lucy_ext._kontrol()                 # boot kip `kontrol` only: runs `run(api)` from the code CORE sent in the call

The entry function receives the call's args as keyword arguments; its return value is the result and an exception
is reported as an error. Lucy reads everything sent here as external data.
"""
import json
import os
import sys
import threading
import traceback

PROTOKOL = __PROTOKOL__
SATIR_SINIRI = __SATIR_SINIRI__
METIN_SINIRI = __METIN_SINIRI__

_LOCK = threading.Lock()
_ISTEK = threading.Lock()
_S = {"out": None, "in": None, "arac": None, "sayac": 0}


class LucyHatasi(Exception):
    """A protocol or CORE-side refusal (for example an undeclared llm call)."""


def _baglan():
    if _S["out"] is not None:
        return
    try:
        sys.stdout.flush()
    except (OSError, ValueError):
        pass
    fd = os.dup(1)
    os.dup2(2, 1)
    _S["out"] = os.fdopen(fd, "wb")
    _S["in"] = sys.stdin.buffer


def _gonder(tur, **alan):
    veri = (json.dumps(dict(tur=tur, **alan), ensure_ascii=False, default=str) + "\\n").encode("utf-8")
    if len(veri) > SATIR_SINIRI:
        raise LucyHatasi("mesaj kum havuzu satir sinirini asiyor")
    with _LOCK:
        _S["out"].write(veri)
        _S["out"].flush()


def _oku():
    satir = _S["in"].readline(SATIR_SINIRI + 1)
    if not satir:
        raise SystemExit(3)
    if len(satir) > SATIR_SINIRI:
        raise LucyHatasi("CORE satiri cok uzun")
    m = json.loads(satir)
    if not isinstance(m, dict) or not isinstance(m.get("tur"), str):
        raise LucyHatasi("bozuk CORE mesaji")
    if m["tur"] == "dur":
        raise SystemExit(0)
    return m


def _metin(x):
    return str(x)[:METIN_SINIRI]


def ilerleme(metin=""):
    _gonder("ilerleme", metin=_metin(metin))


def log(metin):
    _gonder("log", metin=_metin(metin))


def arac():
    return _S["arac"]


def llm(mesajlar, rol=None):
    if isinstance(mesajlar, str):
        mesajlar = [{"role": "user", "content": mesajlar}]
    with _ISTEK:
        _S["sayac"] += 1
        iid = _S["sayac"]
        _gonder("llm", istek_id=iid, mesajlar=mesajlar, rol=rol)
        m = _oku()
    if m.get("tur") != "cevap" or m.get("istek_id") != iid:
        raise LucyHatasi("beklenmeyen CORE mesaji")
    if m.get("hata"):
        raise LucyHatasi(_metin(m["hata"]))
    return m.get("deger")


KONTROL_DOSYA = "<kontrol>"
KONTROL_MODULLER = ("math", "random", "time", "collections", "itertools", "functools", "heapq", "bisect", "statistics")
KONTROL_YASAK = ("open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "help", "exit", "quit",
                 "globals", "locals", "vars", "getattr", "setattr", "delattr")
KONTROL_PRINT_SATIR = 200      # engineering: print lines forwarded per run (the rest is dropped)


def _api(ad, args):
    """One request to CORE (an `api` message) and its answer; `dur` ends the run."""
    with _ISTEK:
        _S["sayac"] += 1
        iid = _S["sayac"]
        _gonder("api", istek_id=iid, ad=ad, args=args)
        m = _oku()
    if m.get("tur") != "cevap" or m.get("istek_id") != iid:
        raise LucyHatasi("beklenmeyen CORE mesaji")
    if m.get("hata"):
        raise LucyHatasi(_metin(m["hata"]))
    return m.get("deger")


class _Api:
    """Her only door out: `api.<ad>(*a, **k)` is a request to CORE, which decides what exists and what it returns."""
    __slots__ = ()

    def __getattr__(self, ad):
        if ad.startswith("_"):
            raise AttributeError(ad)

        def cagir(*a, **k):
            return _api(ad, {"a": list(a), "k": k})
        cagir.__name__ = ad
        return cagir


def _kontrol_izinli(liste):
    if isinstance(liste, list) and liste and all(isinstance(x, str) and x.isidentifier() and len(x) <= 30
                                                 for x in liste):
        return frozenset(liste)
    return frozenset(KONTROL_MODULLER)


def _kontrol_builtins(izinli):
    import builtins

    gercek = builtins.__import__
    sayac = [0]

    def ice(ad, globals=None, locals=None, fromlist=(), level=0):
        if level != 0 or not isinstance(ad, str) or ad.split(".")[0] not in izinli:
            raise ImportError("modul izinli degil")
        return gercek(ad, globals, locals, fromlist, level)

    def yaz(*parcalar, sep=" ", end="\\n", file=None, flush=False):
        sayac[0] += 1
        if sayac[0] <= KONTROL_PRINT_SATIR:
            log((sep if isinstance(sep, str) else " ").join(str(p) for p in parcalar))

    b = {k: v for k, v in vars(builtins).items() if k not in KONTROL_YASAK}
    b["__import__"] = ice
    b["print"] = yaz
    return b


def _kontrol_iz(e, kod):
    """Trace lines of HER code only (file `<kontrol>`): `line:function: source`."""
    if isinstance(e, SyntaxError):
        return "%d:sozdizimi" % (e.lineno or 0)
    satirlar = kod.splitlines()
    cikti = []
    for fr in traceback.extract_tb(e.__traceback__):
        if fr.filename == KONTROL_DOSYA:
            src = satirlar[fr.lineno - 1].strip() if 0 < fr.lineno <= len(satirlar) else ""
            cikti.append("%d:%s: %s" % (fr.lineno, fr.name, src[:60]))
    return " | ".join(cikti[-3:])[:200]


def _kontrol():
    """Boot kip `kontrol`: her code arrives in the call message; `run(api)` is the whole program."""
    _baglan()
    _gonder("merhaba", surum=PROTOKOL, kip="kontrol")
    kod = ""
    try:
        m = _oku()
        if m.get("tur") != "cagri" or m.get("arac") != "kontrol":
            raise LucyHatasi("ilk mesaj kontrol cagrisi degil")
        _S["arac"] = "kontrol"
        args = m.get("args")
        kod = args.get("kod") if isinstance(args, dict) else None
        if not isinstance(kod, str) or not kod.strip():
            raise LucyHatasi("kod yok")
        ns = {"__builtins__": _kontrol_builtins(_kontrol_izinli(args.get("moduller"))), "__name__": "kontrol"}
        exec(compile(kod, KONTROL_DOSYA, "exec"), ns)
        run = ns.get("run")
        if not callable(run):
            raise LucyHatasi("kodda run(api) yok")
        deger = run(_Api())
        try:
            json.dumps(deger)
        except (TypeError, ValueError):
            deger = repr(deger)[:METIN_SINIRI]
        _gonder("sonuc", deger=deger)
        _gonder("bitti")
        return 0
    except SystemExit:
        raise
    except BaseException as e:
        sys.stderr.write(_metin("".join(traceback.format_exception(e))))
        try:
            _gonder("hata", tip=type(e).__name__, metin=_metin(e), iz=_kontrol_iz(e, kod if isinstance(kod, str) else ""))
        except (OSError, ValueError, LucyHatasi):
            pass
        return 1


def _yukle(kod_dizini, giris):
    import importlib

    modul, _, ad = giris.partition(":")
    d = os.path.abspath(kod_dizini)
    if d not in sys.path:
        sys.path.insert(1, d)
    f = getattr(importlib.import_module(modul), ad)
    if not callable(f):
        raise TypeError("giris bir fonksiyon degil: %s" % giris)
    return f


def _iz(e):
    tb = traceback.extract_tb(e.__traceback__)
    if not tb:
        return ""
    son = tb[-1]
    return "%s:%s" % (os.path.basename(son.filename), son.name)


def _calistir(kip, kod_dizini, giris):
    _baglan()
    _gonder("merhaba", surum=PROTOKOL, kip=kip)
    try:
        f = _yukle(kod_dizini, giris)
        if kip == "saglik":
            _gonder("sonuc", deger={"ok": True})
            _gonder("bitti")
            return 0
        m = _oku()
        if m.get("tur") != "cagri":
            raise LucyHatasi("ilk mesaj cagri degil")
        _S["arac"] = m.get("arac")
        args = m.get("args")
        deger = f(**args) if isinstance(args, dict) else f(args)
        try:
            json.dumps(deger)
        except (TypeError, ValueError):
            deger = repr(deger)
        _gonder("sonuc", deger=deger)
        _gonder("bitti")
        return 0
    except SystemExit:
        raise
    except BaseException as e:
        sys.stderr.write(_metin("".join(traceback.format_exception(e))))
        try:
            _gonder("hata", tip=type(e).__name__, metin=_metin(e), iz=_iz(e))
        except (OSError, ValueError, LucyHatasi):
            pass
        return 1
'''


def _doldur(src: str) -> str:
    return (src.replace("__PROTOKOL__", str(PROTOKOL)).replace("__SATIR_SINIRI__", str(SATIR_SINIRI))
            .replace("__METIN_SINIRI__", str(METIN_SINIRI)))


def dosyalar() -> dict[str, str]:
    """Relative (posix) path -> text of every boot file."""
    return {BOOT_ADI: _doldur(BOOT_SRC), f"{SDK_PAKET}/__init__.py": _doldur(SDK_SRC)}


def ozet() -> str:
    """`paths.tree_hash` of a folder holding exactly the boot files (S3 stores it and verifies at spawn)."""
    rows = []
    for rel, text in dosyalar().items():
        b = text.encode("utf-8")
        rows.append((rel, len(b), hashlib.sha256(b).hexdigest()))
    h = hashlib.sha256()
    for rel, size, digest in sorted(rows):
        h.update(f"{rel}\0{size}\0{digest}\n".encode())
    return h.hexdigest()


def yaz(hedef: Path | str) -> Path:
    """Write the boot files into `hedef` (strictly under the Gelistirme root, no link on the way); each file is
    replaced atomically. Returns the path of `lucy_boot.py`. G-SEC gated in Lucy's process."""
    gelistirme.gsec_kontrol(real=paths._real_mode())
    r = paths.require_root()
    h = Path(hedef)
    if not os.path.isabs(str(h)) or not paths.inside(h, r):        # realpath: a junction on the way leaves the root
        raise ValueError("boot hedefi geliştirme alanının dışında")
    h.mkdir(parents=True, exist_ok=True)
    if paths.is_link(h) or not paths.inside(h, r) or paths.links_in(h):
        raise ValueError("boot hedefinde bağlantı var ya da hedef alanın dışında")
    for rel, text in dosyalar().items():
        p = h.joinpath(*rel.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        if paths.is_link(p.parent) or not paths.inside(p.parent, r):
            raise ValueError("boot hedefinde bağlantı var")
        tmp = p.with_name(p.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, p)
    return h / BOOT_ADI
