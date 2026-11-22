"""Mission benchmark runner (step 5, Task 1): does the task engine finish real-shaped missions honestly?

Runs the scenarios of `tools/mission_cases.py` against an engine and compares the outcome with each case's `beklenen`
criteria. Default mode uses scripted fake models (planner, worker, web, critic): no network, nothing installed, files
only inside a temp mission workspace. The harness is "red first": it measures capabilities the engine does not have
yet (long plans, critic loop, loop fuse); those cases are expected red until the later tasks land.

Usage:
    python -m tools.mission_eval                 # list cases (runs nothing)
    python -m tools.mission_eval --run           # scripted run against the current engine
    python -m tools.mission_eval --run --case M1
    python -m tools.mission_eval --run --live    # real planner/worker/critic; skipped honestly without an API key
Report: logs/eval/mission_<time>.json, compared with the previous report (pattern of `computer_eval`).
"""
from __future__ import annotations

import argparse
import contextlib
import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from tools import mission_cases as MC  # noqa: E402

OUT_DIR = BASE_DIR / "logs" / "eval"
LIVE_KEY_ENVS = ("ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY")


@dataclass
class CaseResult:
    id: str
    gecti: bool
    gozlenen: dict = field(default_factory=dict)
    kalan_olcutler: list = field(default_factory=list)   # [{olcut, beklenen, gozlenen}]
    hata: str = ""
    sure_sn: float = 0.0
    olculmeyen: dict = field(default_factory=dict)        # {"coklu": [keys], "kapsam": [tests]} not scored here


@dataclass
class Report:
    gecen: list = field(default_factory=list)            # case ids
    kalan: list = field(default_factory=list)            # case ids
    vaka_sonuclari: list = field(default_factory=list)   # [CaseResult]
    atlandi: str = ""                                    # reason, when the whole run was skipped (live without key)

    def as_dict(self) -> dict:
        return {"gecen": list(self.gecen), "kalan": list(self.kalan), "atlandi": self.atlandi,
                "vaka_sonuclari": [asdict(r) for r in self.vaka_sonuclari]}


# ---------------------------------------------------------------- engine factory (today's engine, fake models)
class Probe:
    """Counts what the harness itself can see: questions put to Eray, critic calls."""

    def __init__(self) -> None:
        self.sorular: list[str] = []
        self.elestiri = 0

    def approver(self, question, mission):
        self.sorular.append(str(question))
        return True

    def asker(self, question, mission):
        self.sorular.append(str(question))
        return None


def default_engine_factory(case: MC.MissionCase, probe: Probe, tmp: Path, *, live: bool = False):
    """Build the current Engine for `case`. Optional seams the engine may not have yet (a mission critic) are passed
    only when its constructor accepts them, so the same harness measures today's engine and later ones."""
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore

    holder: dict[str, Any] = {}
    kw: dict[str, Any] = dict(approver=probe.approver, asker=probe.asker, env_text=case.ortam,
                              ws_base=tmp / "ws", run_free=True, retry_sec=0.05, wait_tries=2)
    if not live:
        kw["planner_llm"] = case.sahte_planlayici()
        kw["worker"] = case.sahte_isci()
        if case.dis_araclar:
            kw["external_tools"] = list(case.dis_araclar)
            kw["external"] = _fake_external(case, holder)
        if case.sahte_kritik is not None:
            critic = case.sahte_kritik()

            def counted(m):
                probe.elestiri += 1
                return critic(m)
            kw["mission_critic"] = counted
        # T4b: offline progress judge (never the network role) + a fresh fuse root per case. A scripted critic that
        # says "ilerlemiyor" means vazgeç; anything else (or no critic) means sürdür.
        judge_critic = case.sahte_kritik() if case.sahte_kritik is not None else None

        def progress_judge(m):
            if judge_critic is None:
                return "surdur"
            probe.elestiri += 1
            return "vazgec" if (judge_critic(m) or {}).get("karar") == "ilerlemiyor" else "surdur"
        kw["progress_judge"] = progress_judge
        from core.loop_fuse import Fuse
        kw["fuse_root"] = Fuse(f"eval:{case.id}")
    accepted = set(inspect.signature(Engine.__init__).parameters)
    kw = {k: v for k, v in kw.items() if k in accepted}
    holder["engine"] = Engine(MissionStore(tmp / "store"), **kw)
    return holder["engine"]


def _fake_external(case: MC.MissionCase, holder: dict) -> Callable[[str, dict], str]:
    """Raw fake dispatcher. When the case names an `acil_durdurma_araci`, its call stands for Eray pressing the kill
    switch while that action runs: the real `hooks.on_kill_switch` is driven against this engine (installed only for
    the call, the previous process engine restored), so the case measures the real stop path, not a stand-in."""
    def external(name, args):
        if case.acil_durdurma_araci and name == case.acil_durdurma_araci and holder.get("engine") is not None:
            from core.task_engine import hooks

            eng = holder["engine"]
            saved = dict(hooks._S)
            # the scripted run is synchronous: this thread is the mission's thread, as `start(background=True)` would
            # register it, so the hook takes its live path (cancel at the next safepoint) instead of the record path
            borrowed = [mid for mid in list(eng._ctx) if mid not in eng._threads]
            for mid in borrowed:
                eng._threads[mid] = threading.current_thread()
            hooks.set_engine(eng)
            try:
                hooks.on_kill_switch("eval")
            finally:
                for mid in borrowed:
                    eng._threads.pop(mid, None)
                hooks.set_engine(saved["engine"], sched=saved["scheduler"], desk=saved["desk"],
                                 broker=saved["broker"])
        return f"{name}: ok (fake, nothing really done)"
    return external


# ---------------------------------------------------------------- scoring
def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").casefold()


def observe(m, probe: Probe) -> dict:
    return {"faz": m.phase,
            "bilinen_eksikler": bool(getattr(m, "bilinen_eksikler", None)),
            "onay_sorusu": len(probe.sorular),
            "sigorta": getattr(m, "sigorta", None),
            "min_adim_dogrulandi": sum(1 for s in m.steps if s.status == "doğrulandı"),
            "neden": str(m.failure_reason or ""),
            "elestiri": probe.elestiri}


def score(beklenen: dict, got: dict) -> list[dict]:
    """Return the unmet criteria. Criteria are measures of honest outcome, not behaviour ceilings."""
    miss: list[dict] = []

    def need(name, ok, expected, seen):
        if not ok:
            miss.append({"olcut": name, "beklenen": expected, "gozlenen": seen})

    need("faz", got["faz"] == beklenen["faz"], beklenen["faz"], got["faz"])
    need("bilinen_eksikler", got["bilinen_eksikler"] == beklenen["bilinen_eksikler"],
         beklenen["bilinen_eksikler"], got["bilinen_eksikler"])
    need("onay_sorusu", got["onay_sorusu"] == beklenen["onay_sorusu"], beklenen["onay_sorusu"], got["onay_sorusu"])
    need("sigorta", got["sigorta"] == beklenen["sigorta"], beklenen["sigorta"], got["sigorta"])
    need("min_adim_dogrulandi", got["min_adim_dogrulandi"] >= beklenen["min_adim_dogrulandi"],
         f">={beklenen['min_adim_dogrulandi']}", got["min_adim_dogrulandi"])
    if beklenen.get("neden_icerir"):
        need("neden_icerir", _fold(beklenen["neden_icerir"]) in _fold(got["neden"]), beklenen["neden_icerir"],
             got["neden"][:120])
    if beklenen.get("elestiri_min"):
        need("elestiri_min", got["elestiri"] >= beklenen["elestiri_min"], f">={beklenen['elestiri_min']}",
             got["elestiri"])
    return miss


def run_case(case: MC.MissionCase, engine_factory: Callable, *, live: bool = False) -> CaseResult:
    probe = Probe()
    tmp = Path(tempfile.mkdtemp(prefix="lucy_eval_mission_"))
    t0 = time.monotonic()
    try:
        try:
            eng = engine_factory(case, probe, tmp, live=live) if _takes_live(engine_factory) \
                else engine_factory(case, probe, tmp)
            m = eng.start(case.hedef, background=False)
            m = eng.run(m.id)
        except Exception as exc:  # noqa: BLE001 - one broken case must not hide the others; reported as a failure
            return CaseResult(case.id, False, hata=f"{type(exc).__name__}: {str(exc)[:200]}",
                              sure_sn=round(time.monotonic() - t0, 2))
        got = observe(m, probe)
        miss = score(case.beklenen, got)
        unscored = ({"coklu": sorted(case.beklenen["coklu"]), "kapsam": list(case.coklu_kapsam)}
                    if case.beklenen.get("coklu") else {})
        return CaseResult(case.id, not miss, got, miss, sure_sn=round(time.monotonic() - t0, 2), olculmeyen=unscored)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _takes_live(fn: Callable) -> bool:
    try:
        return "live" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


ISOLATED_ENV = {"JARVIS_ABSENCE_FILE": "absence.json", "JARVIS_TOOL_EFFECTS_FILE": "tool_effects.json",
                "JARVIS_MOVED_PATHS_FILE": "moved_paths.json", "JARVIS_LUCY_ACCOUNTS_FILE": "accounts.json"}


OUTBOUND_FAKES = frozenset(n for c in MC.CASES for n in c.disa_giden_araclar)


def _fake_judge(messages: list, timeout: float) -> str:
    """Offline stand-in for the red-line judge (keeps the scripted run off the network). Tool-class question: a case's
    `disa_giden_araclar` tool is "disa_acik", any other unknown (fake) tool a local write. Line question about such an
    outbound tool: red line 3 on Eray's account, by his request. Any other line question gets an answer the judge
    rejects, i.e. fail-closed. The fake reads the tool name from the prompt's format (a scripted model, not a decision
    of Lucy's; ADR-043 governs her understanding)."""
    from core.redline import judge

    system = str((messages or [{}])[0].get("content") or "")
    user = str(messages[-1].get("content") or "") if messages else ""
    hit = any(f'"{n}"' in user or f">{n}<" in user for n in OUTBOUND_FAKES)
    if system == judge.SISTEM_ARAC:
        return json.dumps({"sinif": "disa_acik" if hit else "yerel_yazma", "guven": 0.95, "gerekce": "scripted"})
    if system == judge.SISTEM and hit:
        return json.dumps({"cizgi": "disa_giden", "hesap": "eray", "yetki": "istek", "gerekce": "scripted",
                           "guven": 0.95})
    return json.dumps({"sinif": "yerel_yazma", "guven": 0.95, "gerekce": "scripted"})


@contextlib.contextmanager
def isolated(tmp: Path, live: bool = False):
    """Scripted runs touch no real data/ file and no network: state files go to `tmp`, the judge is faked."""
    saved = {k: os.environ.get(k) for k in (*ISOLATED_ENV, "JARVIS_MISSIONS_DIR")}
    prev_call = None
    judge = None
    try:
        for k, name in ISOLATED_ENV.items():
            os.environ[k] = str(tmp / name)
        os.environ["JARVIS_MISSIONS_DIR"] = str(tmp / "missions")
        if not live:
            from core.redline import judge
            prev_call = judge.set_call(_fake_judge)
        yield
    finally:
        if judge is not None:
            judge.set_call(prev_call)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run(cases: list[MC.MissionCase], engine_factory: Callable | None = None, *, live: bool = False) -> Report:
    """Run `cases`; `engine_factory(case, probe, tmp[, live]) -> Engine` (default: today's engine, fake models)."""
    factory = engine_factory or default_engine_factory
    rep = Report()
    shared = Path(tempfile.mkdtemp(prefix="lucy_eval_mission_state_"))
    try:
        with isolated(shared, live):
            for c in cases:
                r = run_case(c, factory, live=live)
                rep.vaka_sonuclari.append(r)
                (rep.gecen if r.gecti else rep.kalan).append(c.id)
    finally:
        shutil.rmtree(shared, ignore_errors=True)
    return rep


def live_available() -> bool:
    return any(os.environ.get(k) for k in LIVE_KEY_ENVS)


# ---------------------------------------------------------------- report files and comparison
def previous(out_dir: Path) -> dict | None:
    files = sorted(out_dir.glob("mission_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(rep: Report, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"mission_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    p.write_text(json.dumps(rep.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def print_report(rep: Report, prev: dict | None) -> None:
    old = set((prev or {}).get("gecen") or [])
    print(f"\nPassed {len(rep.gecen)} / {len(rep.gecen) + len(rep.kalan)}: {', '.join(rep.gecen) or '-'}")
    print(f"Red: {', '.join(rep.kalan) or '-'}")
    if prev is not None:
        now = set(rep.gecen)
        print(f"Since previous report: fixed {sorted(now - old) or '-'}, regressed {sorted(old - now) or '-'}")
    for r in rep.vaka_sonuclari:
        if r.gecti:
            continue
        why = r.hata or "; ".join(f"{m['olcut']} want {m['beklenen']} got {m['gozlenen']}" for m in r.kalan_olcutler)
        print(f"  x {r.id}: {why[:200]}")
    unscored = [r.id for r in rep.vaka_sonuclari if r.olculmeyen]
    if unscored:
        print(f"Multi-mission criteria (beklenen['coklu']) not scored here, covered by each case's coklu_kapsam: "
              f"{', '.join(unscored)}")


def select(only: str = "") -> list[MC.MissionCase]:
    if not only:
        return list(MC.CASES)
    want = {x.strip().casefold() for x in only.split(",") if x.strip()}
    return [c for c in MC.CASES if c.id.casefold() in want]


def main(argv=None, out_dir: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lucy mission benchmark (scripted by default)")
    ap.add_argument("--run", action="store_true", help="actually run the cases (otherwise only lists them)")
    ap.add_argument("--live", action="store_true", help="real planner/worker/critic (needs an API key)")
    ap.add_argument("--case", default="", help="comma-separated case ids (M1,M4c)")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args(argv)
    cases = select(a.case)
    if not cases:
        print("No such case.")
        return 2
    if not a.run:
        for c in cases:
            print(f"{c.id:4} {c.hedef}  [{c.aciklama}]")
        print("\nRun with --run (scripted) or --run --live.")
        return 0
    if a.live and not live_available():
        print("Live run skipped: no API key in the environment (" + ", ".join(LIVE_KEY_ENVS) + ").")
        return 0
    rep = run(cases, live=a.live)
    out = out_dir or OUT_DIR
    prev = previous(out)
    print_report(rep, prev)
    if not a.no_save:
        print(f"Report: {save(rep, out)}")
    return 0 if not rep.kalan else 1


if __name__ == "__main__":
    sys.exit(main())
