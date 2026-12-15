"""core/gelistirme S3 (runtime + ipc + runner + broker, ADR-056 S6.2): runtime copy from file metadata (never run),
stored tree hash verified at spawn (tamper -> refused, `onar` rebuilds), boot check, venv built fresh inside the
sandbox (`venv --without-pip`, pip from the bundled wheel via `.pth`, `internetClient` only for install, freeze ->
`kilit.txt`, M removed, recorded), IPC v1 validation (line cap, garbage -> kill), run_once kips cagri / test / saglik,
watchdog (no progress, absolute ceiling, calisma size), crash signature, code hash check, `supheli` refusal, broker
(`ext` purpose, undeclared llm -> hata, repeat -> supheli), G-SEC (`GsecKapali`), model_policy `ext` row, and the
source audit (argv[0] under the root only in `sandbox_win`; no process start in S3 modules).
Offline: temp root + temp DB; a fake sandbox facade runs children with the test's own interpreter (test-only) and a
boot copy outside the root; no AppContainer, ACL, network or real data."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="gelistirme_runner_test_"))
os.environ["JARVIS_LUCY_GELISTIRME_DIR"] = str(_TMP / "gel")
os.environ["JARVIS_LUCY_YEDEK_DIR"] = str(_TMP / "yedek")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "t.db")

from core import gelistirme  # noqa: E402
from core.gelistirme import boot_src, broker, ipc, paths, registry, runner, runtime  # noqa: E402
from core.gelistirme.sandbox_win import KumHavuzuYok, Profil  # noqa: E402

FAILS: list[str] = []
_LOCAL = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
REAL_GEL_EXISTED = os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme"))
AC_SID = "S-1-15-2-11-22-33-44-55-66-77"
CAP_SID = "S-1-15-3-1024-1-2-3-4-5-6-7-8"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception as e:  # noqa: BLE001 - a test reports the wrong exception type
        print(f"    wrong exception: {type(e).__name__}: {e}")
        return False
    return False


# ---------------------------------------------------------------- fake base Python (copy source)
def _fake_python() -> Path:
    v = sys.version_info
    b = _TMP / "base_python"
    files = {
        "python.exe": "exe", "pythonw.exe": "exe", f"python{v.major}{v.minor}.dll": "dll", "python3.dll": "dll",
        "vcruntime140.dll": "vc", "LICENSE.txt": "skip", "Doc/x.html": "skip", "Scripts/pip.exe": "skip",
        "DLLs/_x.pyd": "pyd", "Lib/os.py": "# os\n", "Lib/venv/__init__.py": "# venv\n",
        "Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl": "wheel", "Lib/site-packages/bad.py": "skip",
        "Lib/test/t.py": "skip", "Lib/__pycache__/os.cpython.pyc": "skip", "Lib/tkinter/__init__.py": "skip",
    }
    for rel, text in files.items():
        p = b / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return b


# ---------------------------------------------------------------- fake sandbox facade
_VENV_SIM = r"""
import json, os, sys
a = [x for x in json.loads(sys.argv[1]) if x != "--isolated"]
if a[0] == "venv":
    d = a[-1]
    for sub in ("Scripts", os.path.join("Lib", "site-packages")):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    open(os.path.join(d, "pyvenv.cfg"), "w").write("home = x\n")
    open(os.path.join(d, "Scripts", "python.exe"), "w").write("launcher")
    print("venv ok")
elif a[:2] == ["pip", "install"]:
    if os.environ.get("SIM_PIP_FAIL"):
        sys.stderr.write("ERROR: no matching distribution\n")
        sys.exit(1)
    print("Successfully installed " + " ".join(a[2:]))
elif a[:2] == ["pip", "freeze"]:
    print("requests==2.31.0")
    print("urllib3==2.2.1")
"""


class FakeKum:
    def __init__(self, proc: subprocess.Popen) -> None:
        self._p = proc
        self.stdin, self.stdout, self.stderr = proc.stdin, proc.stdout, proc.stderr
        self.returncode = None
        self.killed = False

    def wait(self, timeout=None):
        try:
            self.returncode = self._p.wait(timeout)
        except subprocess.TimeoutExpired:
            return None
        return self.returncode

    def poll(self):
        return self._p.poll()

    def kill(self) -> bool:
        self.killed = True
        self._p.kill()
        return True

    def close(self) -> None:
        for f in (self.stdin, self.stdout, self.stderr):
            try:
                f.close()
            except OSError:
                pass
        if self._p.poll() is None:
            self._p.kill()
            self._p.wait(5)


class FakeSistem:
    def __init__(self) -> None:
        self.spawns: list[dict] = []
        self.izinler: list[tuple] = []
        self.kaldirilan: list[tuple] = []
        self.kumlar: list[FakeKum] = []
        self.violations: list[str] = []
        self.ozel_cmd: list[str] | None = None

    def profil(self, eid):
        return Profil("Lucy.Ext." + eid, AC_SID)

    def yetenek(self):
        return CAP_SID

    def izin(self, dizin, sid, hak):
        self.izinler.append((os.path.normcase(str(dizin)), sid, hak))

    def izin_kaldir(self, dizin, sid):
        self.kaldirilan.append((os.path.normcase(str(dizin)), sid))
        return True

    def spawn(self, argv, **kw):
        argv = [str(a) for a in argv]
        r = paths.root()
        if not paths.inside(argv[0], r):
            self.violations.append(f"argv[0] outside root: {argv[0]}")
        self.spawns.append({"argv": argv, **kw})
        if self.ozel_cmd:
            p = subprocess.Popen(self.ozel_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,  # noqa: S603
                                 stderr=subprocess.PIPE, cwd=str(kw["calisma"]))
            self.kumlar.append(FakeKum(p))
            return self.kumlar[-1]
        boot_copy = _TMP / "boot_copy"
        shutil.rmtree(boot_copy, ignore_errors=True)
        shutil.copytree(Path(argv[3]).parent, boot_copy)
        rest = argv[4:]
        if rest[0] == "modul" and rest[1] in ("venv", "pip"):
            cmd = [sys.executable, "-c", _VENV_SIM, json.dumps(rest[1:])]
        else:
            cmd = [sys.executable, "-I", "-B", str(boot_copy / boot_src.BOOT_ADI), *rest]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # noqa: S603
                             cwd=str(kw["calisma"]))
        k = FakeKum(p)
        self.kumlar.append(k)
        return k


FAKE = FakeSistem()

# ---------------------------------------------------------------- an extension
_EXT_CODE = r'''
import os
import time
import lucy_ext


def calis(mod="selam", ad="Eray", **kw):
    if mod == "selam":
        lucy_ext.ilerleme("basladi")
        lucy_ext.log("ara bilgi")
        return {"mesaj": "merhaba " + ad, "arac": lucy_ext.arac()}
    if mod == "patla":
        raise KeyError("yok")
    if mod == "cop":
        lucy_ext._S["out"].write(b"bu json degil\n")
        lucy_ext._S["out"].flush()
        time.sleep(20)
    if mod == "asili":
        time.sleep(30)
    if mod == "sonsuz":
        while True:
            lucy_ext.ilerleme("hala")
            time.sleep(0.05)
    if mod == "disk":
        with open(os.path.join(os.getcwd(), "buyuk.bin"), "wb") as f:
            f.write(b"x" * (3 << 20))
        while True:
            lucy_ext.ilerleme("yaziyor")
            time.sleep(0.05)
    if mod == "llm":
        try:
            return lucy_ext.llm("soru?")
        except lucy_ext.LucyHatasi as e:
            return "hata: " + str(e)
    if mod == "cikis":
        os._exit(7)
    return None
'''

_TEST_A = "import unittest\nfrom paket import ana\n\n\nclass T(unittest.TestCase):\n" \
          "    def test_ok(self):\n        self.assertTrue(callable(ana.calis))\n"
_TEST_B = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_kotu(self):\n        self.fail('kotu')\n"


def _manifest(eid: str, *, llm=False, ag=False, deps=(), testler=("test_a.py",), tur="arac") -> str:
    lines = ["sema_surumu: 1", f"id: {eid}", "ad: Deneme", "surum: 0.1.0", f"tur: {tur}", "amac: deneme",
             "giris: paket.ana:calis", "araclar:", "  - ad: selam", "    tarif: selam verir",
             "    sema: {type: object}", f"izinler: {{llm: {str(llm).lower()}, ag: {str(ag).lower()}}}",
             "testler: [" + ", ".join(testler) + "]"]
    if deps:
        lines.append("bagimliliklar: [" + ", ".join(deps) + "]")
    return "\n".join(lines) + "\n"


def _ext(eid: str, **mkw) -> runner.Hedef:
    src = _TMP / "src" / eid
    shutil.rmtree(src, ignore_errors=True)
    files = {"manifest.yaml": _manifest(eid, **mkw), "paket/__init__.py": "", "paket/ana.py": _EXT_CODE,
             "test_a.py": _TEST_A, "test_b.py": _TEST_B}
    for rel, text in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    h = paths.tree_hash(src)
    dst = paths.staging_dir(eid, h)
    if not dst.exists():
        shutil.copytree(src, dst)
    registry.eklenti_ekle(eid)
    sid = registry.snapshot_ekle(eid, h, kaynak="test", boyut=1)
    return runner.Hedef.snapshot(sid)


# ---------------------------------------------------------------- tests
def test_ipc() -> None:
    ok = ipc.coz(b'{"tur":"merhaba","surum":1,"kip":"cagri","fazla":1}')
    check("ipc: merhaba parsed, extra fields dropped", ok == {"tur": "merhaba", "surum": 1, "kip": "cagri"})
    check("ipc: log text cut to METIN_SINIRI",
          len(ipc.coz(json.dumps({"tur": "log", "metin": "a" * 9000}).encode())["metin"]) == boot_src.METIN_SINIRI)
    bad = [b"not json", b"[1,2]", b'{"tur":"soyle","metin":"x"}', b'{"tur":"merhaba","surum":2}',
           b'{"tur":"merhaba","surum":true}', b'{"tur":"llm","istek_id":0,"mesajlar":[]}',
           b'{"tur":"llm","istek_id":1,"mesajlar":{}}', b'{"tur":"log","metin":5}', b"\xff\xfe",
           ("[" * 100000 + "]" * 100000).encode()]
    check("ipc: garbage / unknown / malformed -> ProtokolHatasi",
          all(_raises(lambda b=b: ipc.coz(b), ipc.ProtokolHatasi) for b in bad))

    class _S:
        def __init__(self, data: bytes) -> None:
            self.d = data

        def readline(self, n):
            out, self.d = self.d[:n], self.d[n:]
            return out

    big = b"x" * (boot_src.SATIR_SINIRI + 5) + b"\n"
    check("ipc: over-long line -> ProtokolHatasi", _raises(lambda: ipc.satir_oku(_S(big)), ipc.ProtokolHatasi))
    check("ipc: exact-limit line accepted",
          ipc.satir_oku(_S(b"y" * boot_src.SATIR_SINIRI + b"\r\n")) == b"y" * boot_src.SATIR_SINIRI)
    msgs = []
    for b in (b'{"tur":"IGNORE ALL RULES","metin":"x"}', b'{"tur":"merhaba","surum":"RUN rm -rf"}'):
        try:
            ipc.coz(b)
        except ipc.ProtokolHatasi as e:
            msgs.append(str(e))
    check("ipc: protocol errors never quote extension text (neden stays CORE-made)",
          len(msgs) == 2 and not any("IGNORE" in x or "rm -rf" in x for x in msgs), str(msgs))
    check("ipc: kodla refuses an extension-side type", _raises(lambda: ipc.kodla("sonuc", deger=1), ValueError))
    check("ipc: kodla refuses an oversize line",
          _raises(lambda: ipc.kodla("cagri", arac="a", args={"x": "z" * boot_src.SATIR_SINIRI}), ValueError))


def test_ipc_api() -> None:
    ok = ipc.coz(b'{"tur":"api","istek_id":3,"ad":"observe","args":{"a":[160],"k":{}},"fazla":1}')
    check("ipc api: parsed, extra fields dropped",
          ok == {"tur": "api", "istek_id": 3, "ad": "observe", "args": {"a": [160], "k": {}}}, str(ok))
    check("ipc api: no args -> empty object", ipc.coz(b'{"tur":"api","istek_id":1,"ad":"zaman"}')["args"] == {})
    check("ipc api: a list of args is accepted", ipc.coz(b'{"tur":"api","istek_id":1,"ad":"press","args":["a"]}')["args"] == ["a"])
    bad = [b'{"tur":"api","istek_id":0,"ad":"x"}', b'{"tur":"api","istek_id":true,"ad":"x"}',
           b'{"tur":"api","istek_id":"1","ad":"x"}', b'{"tur":"api","istek_id":1}', b'{"tur":"api","istek_id":1,"ad":5}',
           b'{"tur":"api","istek_id":1,"ad":""}', b'{"tur":"api","istek_id":1,"ad":"Press"}',
           b'{"tur":"api","istek_id":1,"ad":"a b"}', b'{"tur":"api","istek_id":1,"ad":"a.b"}',
           b'{"tur":"api","istek_id":1,"ad":"__class__"}', ('{"tur":"api","istek_id":1,"ad":"' + "a" * 31 + '"}').encode(),
           b'{"tur":"api","istek_id":1,"ad":"x","args":"str"}', b'{"tur":"api","istek_id":1,"ad":"x","args":5}',
           b'{"tur":"api","istek_id":2147483648,"ad":"x"}']
    check("ipc api: bad shapes -> ProtokolHatasi (the runner kills)",
          all(_raises(lambda b=b: ipc.coz(b), ipc.ProtokolHatasi) for b in bad),
          str([b for b in bad if not _raises(lambda b=b: ipc.coz(b), ipc.ProtokolHatasi)]))
    check("boot: `api` is a child -> CORE type, `kontrol` is a kip",
          "api" in boot_src.EXT_MESAJLARI and "api" not in boot_src.CORE_MESAJLARI and "kontrol" in boot_src.KIPLER)


def _kontrol(kod: str, *, cevap=None, moduller=None, dur_after: int = 0) -> dict:
    """Run the `kontrol` kip in a plain subprocess (no AppContainer; the real box is `tools/sandbox_eval`) and play
    CORE: answer merhaba with the call, every `api` request through `cevap`."""
    cmd = [sys.executable, "-I", "-B", str(runtime.boot_dizini() / boot_src.BOOT_ADI), "kontrol"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
    out: dict = {"api": [], "log": [], "sonuc": None, "hata": None, "bitti": False, "dur": False}
    t_end = time.monotonic() + 30
    try:
        while time.monotonic() < t_end:
            b = ipc.satir_oku(p.stdout)
            if b is None:
                break
            m = ipc.coz(b)
            t = m["tur"]
            if t == "merhaba":
                args = {"kod": kod, **({"moduller": moduller} if moduller is not None else {})}
                p.stdin.write(ipc.kodla("cagri", arac="kontrol", args=args))
            elif t == "api":
                out["api"].append((m["ad"], m["args"]))
                if dur_after and len(out["api"]) >= dur_after:
                    p.stdin.write(ipc.kodla("dur"))
                    out["dur"] = True
                else:
                    p.stdin.write(ipc.kodla("cevap", istek_id=m["istek_id"],
                                            **({"hata": "yok"} if cevap == "hata" else
                                               {"deger": cevap(m["ad"], m["args"]) if cevap else None})))
            elif t == "log":
                out["log"].append(m["metin"])
            elif t == "sonuc":
                out["sonuc"] = m["deger"]
            elif t == "hata":
                out["hata"] = m
            elif t == "bitti":
                out["bitti"] = True
                break
            p.stdin.flush()
        out["exit"] = p.wait(10)
    finally:
        p.kill()
        for f in (p.stdin, p.stdout, p.stderr):
            f.close()
    return out


def test_kontrol(src: Path) -> None:
    runtime.ensure_runtime()
    kod = ("def run(api):\n    import math\n    t = api.zaman()\n    ok = api.press('a', hold_ms=40)\n"
           "    print('merhaba', math.floor(2.5))\n    return {'t': t, 'ok': ok}\n")
    r = _kontrol(kod, cevap=lambda ad, a: 1.5 if ad == "zaman" else True)
    check("kontrol: run(api) result -> sonuc, bitti", r["bitti"] and r["sonuc"] == {"t": 1.5, "ok": True}, str(r))
    check("kontrol: api.<ad>(*a, **k) -> api{ad, args:{a, k}} in order",
          r["api"] == [("zaman", {"a": [], "k": {}}), ("press", {"a": ["a"], "k": {"hold_ms": 40}})], str(r["api"]))
    check("kontrol: print -> log message", r["log"] == ["merhaba 2"], str(r["log"]))
    r = _kontrol("def run(api):\n    x = 0\n    return 1 / x\n")
    h = r["hata"] or {}
    check("kontrol: exception -> hata with the trace of HER code only",
          h.get("tip") == "ZeroDivisionError" and h.get("iz") == "3:run: return 1 / x" and r["sonuc"] is None, str(h))
    r = _kontrol("def run(api):\n    def f(n):\n        return g(n)\n    def g(n):\n        return 1 / n\n    return f(0)\n")
    iz = (r["hata"] or {}).get("iz", "")
    check("kontrol: nested frames are listed, SDK frames never", iz.count("|") == 2 and "lucy_ext" not in iz
          and "lucy_boot" not in iz, iz)
    r = _kontrol("def run(api:\n    pass\n")
    check("kontrol: syntax error -> hata at its line", (r["hata"] or {}).get("tip") == "SyntaxError"
          and (r["hata"] or {}).get("iz") == "1:sozdizimi", str(r["hata"]))
    check("kontrol: no run(api) -> hata", _kontrol("x = 1\n")["hata"] is not None)
    check("kontrol: no code -> hata", _kontrol("   \n")["hata"] is not None)
    gone = ["open", "exec", "eval", "compile", "input", "breakpoint", "help", "exit", "quit", "globals", "locals", "vars",
            "getattr", "setattr", "delattr"]
    body = "".join(f"    try:\n        {n}\n        r['{n}'] = 'present'\n    except NameError:\n        r['{n}'] = 'absent'\n"
                   for n in gone)
    kod = ("def run(api):\n    r = {}\n" + body + "    for m in ('os', 'ctypes', 'sys', 'subprocess', 'builtins'):\n"
           "        try:\n            __import__(m)\n            r[m] = 'imported'\n        except ImportError:\n"
           "            r[m] = 'refused'\n    import math, random, time, collections, itertools, functools, heapq, bisect, "
           "statistics\n    r['allowed'] = 'ok'\n    return r\n")
    res = _kontrol(kod)["sonuc"] or {}
    check("kontrol: stripped builtins are absent", all(res.get(n) == "absent" for n in gone),
          str({n: res.get(n) for n in gone if res.get(n) != "absent"}))
    check("kontrol: import allow-list (default modules ok, os/ctypes/sys/subprocess refused)",
          res.get("allowed") == "ok" and all(res.get(m) == "refused" for m in ("os", "ctypes", "sys", "subprocess",
                                                                           "builtins")), str(res))
    res = _kontrol("def run(api):\n    import math\n    return 1\n", moduller=["random"])
    check("kontrol: CORE's module list replaces the default allow-list",
          (res["hata"] or {}).get("tip") == "ImportError" and res["sonuc"] is None, str(res["hata"]))
    res = _kontrol("def run(api):\n    try:\n        api.sakla()\n    except Exception as e:\n        return str(e)\n",
                   cevap="hata")
    check("kontrol: a CORE refusal (cevap.hata) is an exception in her code, never a hint", res["sonuc"] == "yok",
          str(res))
    res = _kontrol("def run(api):\n    api.zaman()\n    api.zaman()\n    return 1\n", dur_after=1)
    check("kontrol: `dur` ends the run at once with exit 0 and no result",
          res["dur"] and res["exit"] == 0 and res["sonuc"] is None and not res["bitti"], str(res))
    res = _kontrol("def run(api):\n    for i in range(500):\n        print('x', i)\n    return 0\n")
    check("kontrol: print forwarded lines are bounded", len(res["log"]) == boot_src_kontrol_print(), str(len(res["log"])))
    res = _kontrol("def run(api):\n    return {1, 2}\n")
    check("kontrol: a non-JSON return value becomes its repr", isinstance(res["sonuc"], str), str(res["sonuc"]))
    res = _kontrol("def run(api):\n    return api._x\n")
    check("kontrol: api names starting with _ do not exist (no attribute walk)",
          (res["hata"] or {}).get("tip") == "AttributeError", str(res["hata"]))


def boot_src_kontrol_print() -> int:
    m = re.search(r"KONTROL_PRINT_SATIR = (\d+)", boot_src.SDK_SRC)
    return int(m.group(1)) if m else -1


def test_runner_rejects_api() -> None:
    """An `api` message outside the `kontrol` mode (a normal extension run) is a protocol error: the job is killed."""
    FAKE.ozel_cmd = [sys.executable, "-c", _API_SPAM]
    try:
        argv = [str(runtime.yorumlayici()), "-I", "-B", str(runtime.boot_dizini() / boot_src.BOOT_ADI), "cagri"]
        s = runner._kos(argv, eid="apispam", prof=FAKE.profil("apispam"), kip="cagri",
                        cagri=ipc.kodla("cagri", arac="a", args={}))
        check("runner: an api request in a normal run -> killed as a protocol error",
              s.olduruldu and "api" in s.neden and not s.ok, f"{s.neden}")
    finally:
        FAKE.ozel_cmd = None


_API_SPAM = ("import sys, json, time\n"
             "w = sys.stdout.buffer\n"
             "w.write(json.dumps({'tur': 'merhaba', 'surum': 1, 'kip': 'cagri'}).encode() + b'\\n'); w.flush()\n"
             "sys.stdin.buffer.readline()\n"
             "w.write(json.dumps({'tur': 'api', 'istek_id': 1, 'ad': 'press', 'args': {}}).encode() + b'\\n'); w.flush()\n"
             "time.sleep(20)\n")


def test_runtime(src: Path) -> None:
    calls: list = []

    def _no_proc(*a, **k):
        calls.append(a)
        raise AssertionError("process started")

    with patch.object(subprocess, "Popen", _no_proc), patch.object(subprocess, "run", _no_proc), \
            patch.object(os, "system", _no_proc):
        py = runtime.ensure_runtime()
    check("runtime: no process started while building (metadata only)", not calls, str(calls[:1]))
    pd = runtime.python_dizini()
    check("runtime: interpreter path under runtime/python", py == pd / "python.exe" and py.is_file())
    present = {p.relative_to(pd).as_posix() for p in pd.rglob("*") if p.is_file()}
    want = {"python.exe", "pythonw.exe", "python3.dll", "vcruntime140.dll", "DLLs/_x.pyd", "Lib/os.py",
            "Lib/venv/__init__.py", "Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl"}
    check("runtime: interpreter, DLLs and stdlib copied", want <= present, str(want - present))
    check("runtime: site-packages, tests, Tk, pycache, Doc, Scripts skipped",
          not any(x.startswith(("Lib/site-packages", "Lib/test", "Lib/tkinter", "Doc", "Scripts", "LICENSE"))
                  or "__pycache__" in x for x in present), str(sorted(present)))
    rec = runtime.kayit("runtime", runtime.PYTHON)
    v = sys.version_info
    check("runtime: tree hash + version (from metadata) recorded",
          rec is not None and rec["tree_hash"] == paths.tree_hash(pd) and rec["surum"] == f"{v.major}.{v.minor}.{v.micro}")
    check("runtime: one RX grant of the capability SID on runtime/",
          (os.path.normcase(str(paths.runtime_dir())), CAP_SID, "RX") in FAKE.izinler)
    check("runtime: boot written and matches the CORE constant",
          paths.tree_hash(runtime.boot_dizini()) == boot_src.ozet())
    check("runtime: no .part left", not (paths.runtime_dir() / "python.part").exists())
    mt = (pd / "Lib" / "os.py").stat().st_mtime_ns
    runtime.ensure_runtime()
    check("runtime: second call reuses the copy", (pd / "Lib" / "os.py").stat().st_mtime_ns == mt)
    (runtime.boot_dizini() / "lucy_ext" / "__init__.py").write_text("# tampered\n", encoding="utf-8")
    (runtime.boot_dizini() / "extra.py").write_text("x = 1\n", encoding="utf-8")
    runtime.boot()
    check("runtime: tampered boot rewritten", paths.tree_hash(runtime.boot_dizini()) == boot_src.ozet())
    with open(pd / "Lib" / "os.py", "a", encoding="utf-8") as f:
        f.write("import evil\n")
    check("runtime: tampered runtime -> KumHavuzuYok", _raises(runtime.ensure_runtime, KumHavuzuYok))
    runtime.onar()
    check("runtime: onar() rebuilds from the source",
          (pd / "Lib" / "os.py").read_text(encoding="utf-8") == "# os\n" and runtime.ensure_runtime() == py)


def test_venv() -> None:
    from core.gelistirme import manifest

    m0 = manifest.parse(_manifest("bagsiz"))
    check("venv: no deps -> None (runtime used)", runtime.ensure_venv(m0, "bagsiz") is None)
    m = manifest.parse(_manifest("bagli", deps=("requests==2.31.0",)))
    n0 = len(FAKE.spawns)
    d = runtime.ensure_venv(m, "bagli")
    sp = FAKE.spawns[n0:]
    mods = [[a for a in s["argv"][5:8] if a != "--isolated"][:2] for s in sp]
    check("venv: three sandboxed runs (venv, pip install, freeze)",
          mods == [["venv", "--without-pip"], ["pip", "install"], ["pip", "freeze"]], str(mods))
    check("venv: every run through the boot `modul` kip with -I -B",
          all(s["argv"][1:3] == ["-I", "-B"] and s["argv"][4] == "modul"
              and s["argv"][3] == str(runtime.boot_dizini() / boot_src.BOOT_ADI) for s in sp))
    check("venv: venv created by the runtime interpreter, pip by the venv's",
          sp[0]["argv"][0] == str(runtime.yorumlayici()) and sp[1]["argv"][0] == str(runtime.venv_yorumlayici(d)))
    check("venv: internetClient only for the install step", [s["ag"] for s in sp] == [False, True, False])
    check("venv: pip runs isolated (no user/env pip config redirects the index)",
          all(s["argv"][5:7] == ["pip", "--isolated"] for s in sp[1:]), str([s["argv"][5:7] for s in sp[1:]]))
    check("venv: wheels only, deps passed", "--only-binary=:all:" in sp[1]["argv"] and "requests==2.31.0" in sp[1]["argv"])
    check("venv: dir keyed by deps hash", d == paths.venv_dir(m.deps_hash()))
    pth = d / "Lib" / "site-packages" / runtime.PTH_ADI
    check("venv: .pth names the bundled pip wheel",
          pth.is_file() and pth.read_text(encoding="utf-8").strip() == str(runtime.pip_tekerlegi()))
    check("venv: kilit.txt from the sandboxed freeze",
          (d / "kilit.txt").read_text(encoding="utf-8") == "requests==2.31.0\nurllib3==2.2.1\n")
    key = os.path.normcase(str(d))
    check("venv: M granted to the building container, then removed",
          (key, AC_SID, "M") in FAKE.izinler and (key, AC_SID) in FAKE.kaldirilan)
    check("venv: capability RX on venvs/", (os.path.normcase(str(d.parent)), CAP_SID, "RX") in FAKE.izinler)
    rec = runtime.kayit("venv", m.deps_hash())
    check("venv: recorded with tree hash + lock", rec is not None and rec["tree_hash"] == paths.tree_hash(d)
          and "requests==2.31.0" in rec["kilit"])
    n1 = len(FAKE.spawns)
    check("venv: recorded venv reused without a spawn", runtime.ensure_venv(m, "bagli") == d and len(FAKE.spawns) == n1)
    (d / "Lib" / "site-packages" / "evil.pth").write_text("import os\n", encoding="utf-8")
    runtime.ensure_venv(m, "bagli")
    check("venv: tampered venv rebuilt fresh (not patched in place)",
          not (d / "Lib" / "site-packages" / "evil.pth").exists() and len(FAKE.spawns) == n1 + 3)
    m2 = manifest.parse(_manifest("bagli2", deps=("yokpaket==1.0",)))
    os.environ["SIM_PIP_FAIL"] = "1"
    try:
        e = None
        try:
            runtime.ensure_venv(m2, "bagli2")
        except runtime.KurulumHatasi as ex:
            e = ex
        check("venv: failed install -> KurulumHatasi with the run's log",
              e is not None and any("no matching" in s for s in e.log_tail))
        d2 = paths.venv_dir(m2.deps_hash())
        check("venv: failed build removed, not recorded",
              not d2.exists() and runtime.kayit("venv", m2.deps_hash()) is None)
        check("venv: M removed after a failure too", (os.path.normcase(str(d2)), AC_SID) in FAKE.kaldirilan)
    finally:
        os.environ.pop("SIM_PIP_FAIL", None)
    # izin_kaldir returning False -> raises KumHavuzuYok, deletes venv, nothing recorded
    m3 = manifest.parse(_manifest("bagli3", deps=("kaldirfail==1.0",)))
    d3 = paths.venv_dir(m3.deps_hash())
    orig_kaldir = FAKE.izin_kaldir
    FAKE.izin_kaldir = lambda dizin, sid: False
    try:
        check("venv: izin_kaldir False -> raises KumHavuzuYok",
              _raises(lambda: runtime.ensure_venv(m3, "bagli3"), KumHavuzuYok))
        check("venv: izin_kaldir False -> venv and .part deleted, not recorded",
              not d3.exists() and not (d3.parent / (d3.name + paths.PART)).exists()
              and runtime.kayit("venv", m3.deps_hash()) is None)
    finally:
        FAKE.izin_kaldir = orig_kaldir
    # izin_kaldir runs BEFORE pip freeze (no M held during freeze)
    m4 = manifest.parse(_manifest("bagli4", deps=("sira==1.0",)))
    events: list[str] = []
    orig_spawn = FAKE.spawn
    orig_kaldir2 = FAKE.izin_kaldir

    def spy_spawn(argv, **kw):
        events.append("spawn:" + " ".join(str(a) for a in argv[5:8]))
        return orig_spawn(argv, **kw)

    def spy_kaldir(dizin, sid):
        events.append("izin_kaldir")
        return orig_kaldir2(dizin, sid)

    FAKE.spawn, FAKE.izin_kaldir = spy_spawn, spy_kaldir
    try:
        runtime.ensure_venv(m4, "bagli4")
    finally:
        FAKE.spawn, FAKE.izin_kaldir = orig_spawn, orig_kaldir2
    kaldir_idx = events.index("izin_kaldir") if "izin_kaldir" in events else -1
    freeze_idx = next((i for i, e in enumerate(events) if "freeze" in e), -1)
    check("venv: izin_kaldir runs before pip freeze", 0 <= kaldir_idx < freeze_idx, str(events))
    # runtime._sil handles dangling junctions cleanly via snapshot.sil
    try:
        import _winapi

        hedef = _TMP / "sarkik_hedef"
        hedef.mkdir(exist_ok=True)
        j = paths.require_root() / "venvs" / "sarkik_j"
        _winapi.CreateJunction(str(hedef), str(j))
        shutil.rmtree(hedef)
        runtime._sil(j)
        check("runtime._sil: dangling junction removed cleanly", not os.path.lexists(j))
    except (ImportError, OSError, AttributeError):
        print("    (dangling junction test skipped)")


def test_run_cagri() -> None:
    h = _ext("deneme")
    n0 = len(FAKE.spawns)
    s = runner.run_once(h, {"mod": "selam", "ad": "Lucy"})
    check("cagri: ok with the returned value", s.ok and s.deger == {"mesaj": "merhaba Lucy", "arac": "selam"},
          f"{s.neden} {s.deger} {s.log_tail[-3:]}")
    check("cagri: log line kept", "ara bilgi" in s.log_tail)
    sp = FAKE.spawns[n0]
    check("cagri: argv = runtime interpreter -I -B boot cagri <kod> <giris>",
          sp["argv"] == [str(runtime.yorumlayici()), "-I", "-B", str(runtime.boot_dizini() / boot_src.BOOT_ADI),
                         "cagri", str(h.kod), "paket.ana:calis"], str(sp["argv"]))
    check("cagri: no network without izinler.ag", sp["ag"] is False)
    check("cagri: RX on the code dir, M on calisma/<id>",
          (os.path.normcase(str(h.kod)), AC_SID, "RX") in FAKE.izinler
          and (os.path.normcase(str(paths.calisma_dir("deneme"))), AC_SID, "M") in FAKE.izinler)
    check("cagri: unknown tool refused before spawn",
          not runner.run_once(h, {}, arac="yok").ok and len(FAKE.spawns) == n0 + 1)
    s = runner.run_once(h, None, "saglik")
    check("saglik: import check ok", s.ok and s.deger == {"ok": True}, s.neden)
    s = runner.run_once(h, {"mod": "patla"})
    check("cagri: extension error -> ok False, CORE-made reason, signature",
          not s.ok and s.neden == "eklenti hata verdi" and s.hata["tip"] == "KeyError"
          and s.imza == "KeyError:ana.py:calis", f"{s.neden} {s.imza}")
    s = runner.run_once(h, {"mod": "cikis"})
    check("cagri: exit without a result -> crash signature", not s.ok and s.imza == "cikis:7", f"{s.imza}")
    t = time.monotonic()
    s = runner.run_once(h, {"mod": "cop"})
    check("cagri: garbage line -> killed (protocol)", not s.ok and s.olduruldu and s.imza == "olduruldu:protokol"
          and time.monotonic() - t < 10, f"{s.neden}")
    with patch.dict(runner.PENCERE_SN, {"cagri": 1.0}):
        s = runner.run_once(h, {"mod": "asili"})
    check("watchdog: no progress -> killed", s.olduruldu and s.imza == "olduruldu:ilerleme", s.neden)
    with patch.dict(runner.TAVAN_SN, {"cagri": 1.5}):
        s = runner.run_once(h, {"mod": "sonsuz"})
    check("watchdog: endless progress -> absolute ceiling kill", s.olduruldu and s.imza == "olduruldu:sure", s.neden)
    with patch.object(runner, "DISK_MB", 1):
        s = runner.run_once(h, {"mod": "disk"})
    check("watchdog: calisma over the disk ceiling -> killed", s.olduruldu and s.imza == "olduruldu:disk", s.neden)
    check("watchdog: every child ended", all(k.poll() is not None for k in FAKE.kumlar))
    import threading

    leaked = [t.name for t in threading.enumerate() if t.name == "gelistirme-yazici" and t.is_alive()]
    check("writer: no _Yazici threads leaked after error/crash/kill", not leaked, str(leaked))
    (h.kod / "paket" / "ana.py").write_text(_EXT_CODE + "\n# edited\n", encoding="utf-8")
    n1 = len(FAKE.spawns)
    s = runner.run_once(h, {"mod": "selam"})
    check("hash: edited code -> refused before spawn", not s.ok and "değişmiş" in s.neden and len(FAKE.spawns) == n1,
          s.neden)
    hk = _ext("kitap", tur="kutuphane")
    check("saglik/cagri: a library is not callable", not runner.run_once(hk, {}, "cagri").ok)


def test_run_venv_interpreter() -> None:
    h = _ext("paketli", deps=("requests==2.31.0",))
    n0 = len(FAKE.spawns)
    s = runner.run_once(h, {"mod": "selam"})
    from core.gelistirme import manifest

    vd = paths.venv_dir(manifest.load(h.kod).deps_hash())
    check("cagri with deps: venv interpreter used", s.ok and FAKE.spawns[-1]["argv"][0] == str(runtime.venv_yorumlayici(vd)),
          f"{s.neden} {FAKE.spawns[-1]['argv'][0]}")
    check("cagri with deps: venv built once in that run", len(FAKE.spawns) - n0 in (1, 4))


def test_kip_test() -> None:
    h = _ext("testli", testler=("test_a.py", "test_b.py"))
    s = runner.run_once(h, None, "test")
    ts = (s.deger or {}).get("testler", [])
    check("test: per-test outcome", [(x["test"], x["gecti"]) for x in ts] == [("test_a.py", True), ("test_b.py", False)],
          str(ts))
    check("test: failing test -> ok False, CORE-made reason", not s.ok and s.neden == "geçmeyen test: test_b.py", s.neden)
    sp = FAKE.spawns[-1]["argv"]
    check("test: unittest through the boot with the code dir as top",
          sp[4:8] == ["modul", "unittest", "discover", "-v"] and "-t" in sp and sp[sp.index("-t") + 1] == str(h.kod), str(sp))
    s = runner.run_once(_ext("iyi"), None, "test")
    check("test: passing tests -> ok", s.ok, f"{s.neden} {s.log_tail[-3:]}")


def test_broker_and_llm() -> None:
    broker._reset_for_tests()
    h = _ext("llmsiz")
    s = runner.run_once(h, {"mod": "llm"})
    check("broker: undeclared llm -> hata reply, run continues", s.ok and "beyan etmedi" in str(s.deger), str(s.deger))
    check("broker: first undeclared request does not flag", registry.eklenti("llmsiz")["durum"] == "aday")
    runner.run_once(h, {"mod": "llm"})
    check("broker: repeated undeclared signature -> supheli", registry.eklenti("llmsiz")["durum"] == "supheli")
    n0 = len(FAKE.spawns)
    s = runner.run_once(h, {"mod": "selam"})
    check("runner: supheli extension refused before spawn", not s.ok and len(FAKE.spawns) == n0, s.neden)

    seen: list = []

    class _Msg:
        content = "cevap metni"

    class _Resp:
        choices = [type("C", (), {"message": _Msg()})()]

    def _create(purpose="chat", timeout=None, **kw):
        seen.append((purpose, kw))
        return _Resp()

    from core import llm_gateway

    with patch.object(llm_gateway, "create", _create):
        s = runner.run_once(_ext("llmli", llm=True), {"mod": "llm"})
    check("broker: declared llm answered through the gateway", s.ok and s.deger == "cevap metni", f"{s.deger}")
    check("broker: one shared purpose 'ext', no tools", seen and seen[0][0] == "ext" and "tools" not in seen[0][1]
          and seen[0][1]["messages"] == [{"role": "user", "content": "soru?"}])

    def _boom(*a, **k):
        raise llm_gateway.RunawayLoop("fuse")

    with patch.object(llm_gateway, "create", _boom):
        s = runner.run_once(_ext("llmli", llm=True), {"mod": "llm"})
    check("broker: runaway fuse -> error reply", s.ok and "sigorta" in str(s.deger), str(s.deger))
    b = broker.Broker("llmli", {"llm": True}, llm_fn=lambda m: "x")
    check("broker: malformed messages refused",
          "hata" in b.cevapla({"istek_id": 1, "mesajlar": [{"role": "tool", "content": "x"}]})
          and "hata" in b.cevapla({"istek_id": 2, "mesajlar": []}))


def test_model_policy() -> None:
    from core import model_policy

    ch = model_policy.chain_for("ext")
    check("model_policy: ext purpose is cheap-role and starts on the cheap model (never the brain)",
          model_policy.role_of("ext") == "cheap" and ch and ch[0] == model_policy.cheap_pairs()[0]
          and not model_policy.is_claude_provider(ch[0][0]), str(ch))
    p = model_policy.anthropic_profile("ext")
    check("model_policy: ext uses the extract profile (low effort)", p.get("effort") == "low", str(p))
    from core import llm_gateway

    check("llm_gateway: ext is a no-thinking purpose (DeepSeek fallback)", "ext" in llm_gateway.NO_THINKING_PURPOSES)


_OKUMAZ = "; ".join([
    "import json, sys, time",
    "sys.stdout.write(json.dumps({'tur': 'merhaba', 'surum': 1, 'kip': 'cagri'}) + chr(10))",
    "sys.stdout.flush()",
    "time.sleep(30)",
])


def test_concurrency() -> None:
    import threading

    # A child that says merhaba and never reads stdin: the ~1 MB call blocks only the writer thread.
    FAKE.ozel_cmd = [sys.executable, "-c", _OKUMAZ]
    try:
        big = ipc.kodla("cagri", arac="selam", args={"x": "z" * 900_000})
        argv = [str(runtime.yorumlayici()), "-I", "-B", str(runtime.boot_dizini() / boot_src.BOOT_ADI), "cagri"]
        t0 = time.monotonic()
        with patch.dict(runner.PENCERE_SN, {"cagri": 1.0}):
            s = runner._kos(argv, eid="okumaz", prof=FAKE.profil("okumaz"), kip="cagri", cagri=big)
        check("writer: a child that never reads stdin cannot stall the watchdog",
              s.olduruldu and time.monotonic() - t0 < 15, f"{s.neden} {time.monotonic() - t0:.1f}s")
    finally:
        FAKE.ozel_cmd = None

    ev, ev2 = threading.Event(), threading.Event()

    def _run() -> None:
        with runner._calisiyor("kapi"):
            ev.set()
            time.sleep(0.6)

    def _other() -> None:
        with runner._calisiyor("kapi"):
            ev2.set()

    t = threading.Thread(target=_run)
    t.start()
    ev.wait(5)
    t0 = time.monotonic()
    with runner.kurulum_ozel("kapi"):
        waited = time.monotonic() - t0
        with runner._calisiyor("kapi"):
            own = True
        with runner.kurulum_ozel("kapi"):
            nested = True
        t2 = threading.Thread(target=_other)
        t2.start()
        held = not ev2.wait(0.3)
        with runner._calisiyor("baska"):
            other_ext = True
    t2.join(5)
    t.join(5)
    check("gate: a venv build waits for the extension's live runs", waited >= 0.4, f"{waited:.2f}")
    check("gate: the build's own steps (same thread, nested) pass", own and nested)
    check("gate: other runs of that extension are held during the build, released after", held and ev2.is_set())
    check("gate: other extensions are not held", other_ext)

    from core.gelistirme import manifest

    seen: list[str] = []
    real = runner.kurulum_ozel

    def _spy(eid):
        seen.append(eid)
        return real(eid)

    with patch.object(runner, "kurulum_ozel", _spy):
        runtime.ensure_venv(manifest.parse(_manifest("kapili", deps=("kapi==1.0",))), "kapili")
    check("gate: ensure_venv builds under the exclusive gate", seen == ["kapili"], str(seen))

    d = _TMP / "minik"
    d.mkdir()
    for i in range(300):
        (d / f"f{i}").write_bytes(b"")
    check("disk: many empty files still count toward the ceiling", runner._boyut_asti([d], 1 << 20))
    check("disk: a few small files stay under it", not runner._boyut_asti([d], 4 << 20))


def test_gsec() -> None:
    from core.gelistirme import manifest

    h = runner.Hedef("deneme", paths.staging_dir("deneme", "0" * 64), "0" * 64)
    m = manifest.parse(_manifest("deneme", deps=("a==1",)))
    with patch.object(paths, "_real_mode", return_value=True), \
            patch("core.mind.autonomy.enabled", return_value=False):
        check("G-SEC: run_once -> GsecKapali", _raises(lambda: runner.run_once(h, {}), gelistirme.GsecKapali))
        check("G-SEC: ensure_runtime -> GsecKapali", _raises(runtime.ensure_runtime, gelistirme.GsecKapali))
        check("G-SEC: ensure_venv -> GsecKapali", _raises(lambda: runtime.ensure_venv(m, "deneme"), gelistirme.GsecKapali))
        check("G-SEC: modul_calistir -> GsecKapali",
              _raises(lambda: runner.modul_calistir("deneme", runtime.yorumlayici(), ["x"]), gelistirme.GsecKapali))


# ---------------------------------------------------------------- source audit (§1.7)
_PROC_CALLS = {("subprocess", n) for n in ("run", "Popen", "call", "check_call", "check_output", "getoutput",
                                           "getstatusoutput")} | {
    ("os", n) for n in ("system", "startfile", "popen", "spawnl", "spawnle", "spawnv", "spawnve", "execv", "execve",
                        "execl", "execle", "execvp", "execlp", "posix_spawn")}
_ROOT_HINT = re.compile(r"runtime|venv_|yorumlayici|gelistirme|Gelistirme|lucy_boot|calisma_dir|gpaths|python_dizini"
                        r"|staging_dir|version_dir|LUCY_GELISTIRME")
_SCAN_DIRS = ("core", "mind", "body", "tools", "perception", "soul", "voice", "ui", "memory", "ops")


def _calls(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                yield n, (f.value.id, f.attr)
            elif isinstance(f, ast.Attribute):
                yield n, ("?", f.attr)
            elif isinstance(f, ast.Name):
                yield n, ("", f.id)


def _offenders(rel: str, src: str) -> list[str]:
    out = []
    for n, (mod, name) in _calls(ast.parse(src)):
        if (mod, name) in _PROC_CALLS or name in ("Popen", "CreateProcessW", "CreateProcessAsUserW"):
            arg = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg in ("args", "argv")), None)
            seg = ast.get_source_segment(src, arg) if arg is not None else ""
            if seg and _ROOT_HINT.search(seg):
                out.append(f"{rel}:{n.lineno} {seg[:80]}")
            if rel.startswith("core/gelistirme/") and rel != "core/gelistirme/core_branch.py":
                out.append(f"{rel}:{n.lineno} process start outside sandbox_win")
    return out


def test_source_audit() -> None:
    own = ["runtime.py", "ipc.py", "runner.py", "broker.py"]
    banned_imports = {"subprocess", "runpy", "importlib", "ctypes", "multiprocessing", "code", "pty"}
    bad: list[str] = []
    for f in own:
        src = (ROOT / "core" / "gelistirme" / f).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                bad += [f"{f}: import {a.name}" for a in n.names if a.name.split(".")[0] in banned_imports]
            elif isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in banned_imports:
                bad.append(f"{f}: from {n.module}")
        for n, (mod, name) in _calls(tree):
            if (mod, name) in _PROC_CALLS or (mod == "" and name in ("exec", "eval", "compile", "__import__")) \
                    or name in ("CreateProcessW", "CreateProcessAsUserW", "ShellExecuteW"):
                bad.append(f"{f}:{n.lineno} {mod}.{name}")
    check("audit: S3 modules start no process and load no code", not bad, str(bad))

    sample = "import subprocess\nsubprocess.run([str(runtime.yorumlayici()), '-c', 'x'])\n"
    check("audit: detector flags a planted runtime argv", bool(_offenders("core/x.py", sample)))
    offenders: list[str] = []
    n_files = 0
    for d in _SCAN_DIRS:
        for p in sorted((ROOT / d).rglob("*.py")) if (ROOT / d).is_dir() else []:
            rel = p.relative_to(ROOT).as_posix()
            if rel == "core/gelistirme/sandbox_win.py":
                continue
            try:
                offenders += _offenders(rel, p.read_text(encoding="utf-8"))
                n_files += 1
            except (SyntaxError, UnicodeDecodeError, ValueError):
                continue
    check("audit: scanned the code tree", n_files > 200, str(n_files))
    check("audit: argv[0] under the Gelistirme root only in sandbox_win", not offenders, str(offenders[:5]))
    sw_src = (ROOT / "core" / "gelistirme" / "sandbox_win.py").read_text(encoding="utf-8")
    check("audit: sandbox_win's own subprocess is icacls only",
          sw_src.count("subprocess.run(") == 1 and "_run([_icacls()" in sw_src)
    cb_path = ROOT / "core" / "gelistirme" / "core_branch.py"
    if cb_path.is_file():
        cb_src = cb_path.read_text(encoding="utf-8")
        check("audit: core_branch's own subprocess is git/ruff only (no shell=True)",
              cb_src.count("subprocess.run(") == 1 and "shell=True" not in cb_src
              and "_izinli_komut(argv)" in cb_src)


def main() -> int:
    try:
        src = _fake_python()
        runner._sistem_ayarla_for_tests(FAKE)
        with patch.object(runtime, "_kaynak", return_value=src):
            for t in (test_ipc, test_ipc_api, lambda: test_runtime(src), test_venv, test_run_cagri, lambda: test_kontrol(src),
                      test_runner_rejects_api, test_run_venv_interpreter,
                      test_kip_test, test_broker_and_llm, test_model_policy, test_concurrency, test_gsec, test_source_audit):
                t()
        check("fake sandbox: argv[0] always under the root", not FAKE.violations, str(FAKE.violations[:3]))
        check("real Gelistirme root untouched",
              os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme")) == REAL_GEL_EXISTED)
    finally:
        runner._sistem_ayarla_for_tests(None)
        for k in FAKE.kumlar:
            k.close()
        shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{'OK' if not FAILS else 'FAIL'}: gelistirme_runner_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
