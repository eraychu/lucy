"""Registry ↔ legacy equivalence (arac_kaydi R2; spec 2026-11-22-arac-kaydi-design.md §7.8).

For every legacy tool (brain lists + task-engine project tools) the `core/arac` declaration equals the legacy entry:
schema bytes and slot (`grup`, `sira` = index x10), effect class over sample args (incl. `{}`), capability families
and CORE membership; the merged capability catalog equals the legacy one; R2 executors reach the single legacy
implementation; the golden fixture (`tests/fixtures/tool_defs_golden.json`, pre-migration bytes) stays an unchanged
prefix of every assembled list. No network, no LLM.
"""
from __future__ import annotations

import json
import os
os.environ["JARVIS_HANDS_FOCUS_FREE"] = "0"   # this test measures the plain (pointer) path; focus-free is on by default since 2026-12-15
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = tempfile.mkdtemp(prefix="jarvis_test_arac_esdeger_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(Path(_TMP) / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)

RESULTS: list[str] = []
FAILS: list[str] = []
ORNEK_ARGS = ({}, {"action": "now_playing"}, {"action": "play_pause"}, {"eylem": "durum"}, {"eylem": "ac"},
              {"open": False}, {"open": True}, {"path": "a.txt"})
_LEGACY_CATALOG = (
    "import json\n"
    "from core.arac import kayit\n"
    "kayit._modul_beyanlari = lambda: ([], [])\n"
    "from core.understanding import capabilities as c\n"
    "print(json.dumps({'core': sorted(c.CORE_TOOLS), 'cat': {k: (sorted(y.araclar) if y.araclar is not None else None)"
    " for k, y in c.CATALOG.items()}}))\n")


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _blob(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _legacy_catalog() -> dict:
    r = subprocess.run([sys.executable, "-c", _LEGACY_CATALOG], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout.strip().splitlines()[-1])


GOLDEN = ROOT / "tests" / "fixtures" / "tool_defs_golden.json"
_GOLDEN_CODE = (
    "import json,hashlib\n"
    "from core import brain_tools as bt\n"
    "from core.task_engine import ws_tools\n"
    "from core.tool_registry import REGISTRY\n"
    "bt.kur()\n"
    "L={'BUILTIN_TOOL_DEFINITIONS':bt.BUILTIN_TOOL_DEFINITIONS,'SEE_SCREEN_DEF':[bt.SEE_SCREEN_DEF],"
    "'EXTRA_AUTONOMOUS_DEFS':bt.EXTRA_AUTONOMOUS_DEFS,'gorev':REGISTRY.definitions()}\n"
    "print(json.dumps({k:[json.dumps(d,ensure_ascii=False) for d in v] for k,v in L.items()}))\n")


def _sha(x) -> str:
    import hashlib

    return hashlib.sha256(_blob(x).encode("utf-8")).hexdigest()


def _run_py(code: str) -> str:
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return r.stdout.strip().splitlines()[-1]


def test_golden() -> None:
    """Pre-migration bytes stay an unchanged prefix of every list; new tools are only appended (stable order)."""
    from core.arac import kayit

    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    from core import brain_tools as bt
    from core.tool_registry import REGISTRY

    bt.kur()
    now = {"BUILTIN_TOOL_DEFINITIONS": bt.BUILTIN_TOOL_DEFINITIONS, "SEE_SCREEN_DEF": [bt.SEE_SCREEN_DEF],
           "EXTRA_AUTONOMOUS_DEFS": bt.EXTRA_AUTONOMOUS_DEFS, "gorev": REGISTRY.definitions()}
    eklenen = 0
    for k, cur in now.items():
        g = golden["defs"][k] if isinstance(golden["defs"][k], list) else [golden["defs"][k]]
        eski = {d["function"]["name"] for d in g}
        ok = (len(cur) >= len(g) and [_blob(d) for d in cur[:len(g)]] == [_blob(d) for d in g]
              and not any(d["function"]["name"] in eski for d in cur[len(g):]))
        eklenen += len(cur) - len(g)
        check(f"golden: {k} eski baytlar değişmeden önek, yeniler yalnız sonda (+{len(cur) - len(g)})", ok)
    if eklenen == 0:   # R2: nothing added yet → whole lists byte-identical to the pre-migration hashes
        check("R2: tam bayt eşitliği (sha256)", all(_sha(v if k != "SEE_SCREEN_DEF" else v[0]) == golden["sha256"][k]
                                                    for k, v in now.items()))
    try:
        sub = json.loads(_run_py(_GOLDEN_CODE))
        same = all(sub[k] == [_blob(d) for d in v] for k, v in now.items())
    except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        same = False
        print(exc)
    check("yeni süreçte (ayrı içe aktarma sırası) aynı baytlar", same)
    check("beyin kanalı araçları kayıttan (43 eski araç)", len(kayit.gruplu()) >= 43, str(len(kayit.gruplu())))


def test_schemas_and_slots() -> None:
    from core import brain_tools as bt
    from core.arac import kayit
    from core.task_engine import ws_tools

    builtin, see, extra = bt._ESKI
    beklenen = [(d, "yerlesik", i * 10, "beyin") for i, d in enumerate(builtin)] + [(see, "ekran", 0, "beyin_tam")]
    beklenen += [(d, "otonom", i * 10, "beyin_tam") for i, d in enumerate(extra)]
    beklenen += [(s.definition(), "yerlesik", i * 10, "gorev") for i, s in enumerate(ws_tools.SPECS)]
    sorun = []
    for d, grup, sira, kanal in beklenen:
        ad = d["function"]["name"]
        k = kayit.topla().ad.get(ad)
        if k is None or _blob(k.tanim) != _blob(d) or k.arac.grup != grup or k.arac.sira != sira \
                or kanal not in k.arac.kanallar:
            sorun.append(ad)
    check(f"{len(beklenen)} eski araç: şema baytları + yuva + kanal aynı", not sorun, str(sorun))
    check("proje araçları çalışma alanına hapsedilmiş", all(
        "gorev_calisma_alani" in kayit.get(n).kanallar for n in ws_tools.TOOL_NAMES))


def test_effects() -> None:
    from core.arac import kayit
    from core.redline import effects

    sorun = []
    for ad in [n for n in kayit.adlar() if n in effects.KNOWN_TOOLS]:   # legacy tools (new ones have no legacy row)
        for a in ORNEK_ARGS:
            if kayit.etki_of(ad, a) != effects._legacy_of(ad, a) or effects.of(ad, a) != effects._legacy_of(ad, a):
                sorun.append((ad, a))
    check("etki sınıfı her örnek argümanda eski tabloyla aynı", not sorun, str(sorun[:8]))
    check("known_tools = KNOWN_TOOLS ∪ kayıt", effects.known_tools() == effects.KNOWN_TOOLS | set(kayit.adlar()))


def test_families() -> None:
    from core.arac import kayit
    from core.understanding import capabilities as c

    try:
        leg = _legacy_catalog()
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        check("eski katalog alt süreci", False, str(exc)[:300])
        return
    from core.redline import effects

    yeni = set(kayit.adlar()) - effects.KNOWN_TOOLS   # tools added after R2 may join families; legacy part unchanged
    cat = {k: (sorted(set(y.araclar) - yeni) if y.araclar is not None else None) for k, y in c.CATALOG.items()}
    check("birleşik katalog (eski araçlar) == eski katalog", cat == leg["cat"])
    check("birleşik CORE_TOOLS (eski araçlar) == eski", sorted(set(c.CORE_TOOLS) - yeni) == leg["core"])
    sorun = []
    for ad in [n for n in kayit.adlar() if n not in yeni]:
        a = kayit.get(ad)
        aile = sorted(f for f, ts in leg["cat"].items() if ts is not None and ad in ts)
        if sorted(a.aileler) != aile or a.cekirdek != (ad in leg["core"]):
            sorun.append(ad)
    check("her aracın aileleri ve çekirdek üyeliği eskiyle aynı", not sorun, str(sorun))


def test_executors() -> None:
    from dataclasses import replace

    from core.arac import kayit
    from core.task_engine import ws_tools
    from core.tool_registry import REGISTRY

    sorun = []
    for s in ws_tools.SPECS:
        a = kayit.get(s.name)
        rec: list = []
        ctx = SimpleNamespace(workspace=_TMP)
        target = next(n for n in dir(ws_tools) if getattr(ws_tools, n) is s.handler)
        # 1) the registered legacy handler is the single implementation (a re-registered handler applies)
        REGISTRY.register(replace(s, handler=lambda args, c, _r=rec: _r.append((args, c)) or "OK"))
        try:
            r = a.yurut({"path": "x"}, kayit.Baglam(gorev=ctx))
        finally:
            REGISTRY.register(s)
        if r != "OK" or rec != [({"path": "x"}, ctx)]:
            sorun.append((s.name, "kayitli"))
        # 2) without a registered legacy spec it falls back to the same ws_tools function
        rec2: list = []
        with patch.object(ws_tools, target, lambda args, c, _r=rec2: _r.append((args, c)) or "OK"),                 patch.object(REGISTRY, "eski_spec", lambda _n: None):
            r2 = a.yurut({"path": "y"}, kayit.Baglam(gorev=ctx))
        if r2 != "OK" or rec2 != [({"path": "y"}, ctx)]:
            sorun.append((s.name, target))
        if s.name != "proje_calistir" and a.eski_risk({}, None) != s.risk({}, None):
            sorun.append((s.name, "risk"))
    check("proje araçlarının yürütücüsü (eski kayıtlı işleyici) + eski riski ws_tools ile aynı", not sorun, str(sorun))


def main() -> int:
    for fn in (test_golden, test_schemas_and_slots, test_effects, test_families, test_executors):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, StopIteration,
                RuntimeError, AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
