"""Direct `ekranda_yap` plans from fresh foreground pre-read evidence (preread + executor + lean) with fake
drivers and windows: no model call, no real window, no synthetic input.

Pins: matching Calculator evidence skips all discovery and needs no model call; non-matching/empty plans keep the
ordinary flow and do not consume the evidence; changed focus/dialog, identity, sensitivity and stale evidence refuse
before any driver call or model call; a focus/sensitivity change between claim and the first action is refused by the
immediate recheck; sensitive windows are never captured; Turkish folding and app matching.
"""
from __future__ import annotations

import contextlib
import dataclasses
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests import hands_preread_test as PT  # noqa: E402

os.environ["JARVIS_HANDS_BACKEND"] = "cua"
os.environ["JARVIS_HANDS_LEAN"] = "1"

from core.hands import cua  # noqa: E402
from core.hands import cua_run  # noqa: E402
from core.hands import executor as EX  # noqa: E402
from core.hands import lean as L  # noqa: E402
from core.hands import preread as P  # noqa: E402
from tests import hands_cua_test as CT  # noqa: E402
from tests import hands_lean_test as LT  # noqa: E402

PASS = 0
PLAN = ('click "Yedi"\nclick "Çarpı"\nclick "Üç"\nclick "Eşittir"\n'
        'check "Görüntülenen değer" ~ 21')


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def focus_sandbox(env=None):
    """PT.sandbox with a complete Calculator snapshot and a fresh `_TAKEN` slot; restores all module patch points."""
    env = env or PT.FakeEnv()
    env.hwnd = 88
    env.pid = 7
    env.driver.tree = LT.CALC_TREE
    with P._LOCK:
        saved_taken = P._TAKEN
        P._TAKEN = None
    saved_lean = L.enabled
    saved_title = cua_run.window_title
    saved_sensitive = cua_run._sensitive
    try:
        with PT.sandbox(env) as e:
            L.enabled = lambda: e.lean_enabled
            cua_run.window_title = lambda hwnd: e.title
            cua_run._sensitive = lambda title: any(
                s.casefold() in str(title or "").casefold() for s in e.sensitive_titles)
            yield e
    finally:
        with P._LOCK:
            P._TAKEN = saved_taken
        L.enabled = saved_lean
        cua_run.window_title = saved_title
        cua_run._sensitive = saved_sensitive


def capture():
    P._worker()
    check(P._SNAP is not None, "worker stored a complete snapshot")
    check(P._SNAP.pid == 7 and P._SNAP.app == "CalculatorApp.exe" and P._SNAP.tree == LT.CALC_TREE,
          f"identity/tree kept: {P._SNAP}")
    hint = P.take_hint()
    check(bool(hint) and "Button \"Yedi\"" in hint, f"actionable hint offered: {hint!r}")
    check(P._SNAP is None and P._TAKEN is not None, "hint consumed the snapshot into taken evidence")
    return P._TAKEN


@contextlib.contextmanager
def calc_executor(model_answer="done böyle"):
    saved_gate = LT._quiet_gate()
    d, fake, old = CT.fresh_driver(LT.CalcDrv())
    try:
        t, brain, env = CT._setup()
        model = LT._text_model(model_answer)
        yield t, model, fake
    finally:
        cua.set_driver(old)
        d.close()
        LT._restore_gate(saved_gate)


def direct_plan(**extra):
    args = {"gorev": "7 çarpı 3", "pencere": "Hesap Makinesi", "adimlar": PLAN}
    args.update(extra)
    return args


def test_direct_calculator_uses_fresh_evidence_without_discovery():
    with focus_sandbox():
        snap = capture()
        with calc_executor() as (turn, model, fake):
            res = EX.Executor(turn, create=model).run(direct_plan(), None)
        check(len(model.requests) == 0, f"fresh direct plan needs no model call: {len(model.requests)}")
        check(res.startswith("[ekranda_yap]") and "YAPILMADI" not in res, f"report: {res}")
        names = [name for name, _ in fake.calls]
        check("list_windows" not in names and "list_apps" not in names and "launch_app" not in names,
              f"no window/app discovery: {names}")
        check(names and names[0] == "run_steps", f"first driver call is the action: {names}")
        first_action = names.index("run_steps")
        check("get_window_state" not in names[:first_action], f"no read before beyond pre-read: {names}")
        check(P.take_hint() == "" and P._TAKEN is None, "evidence consumed and not re-offered")
        check(snap is not None, "claimed snapshot existed")


def test_nonmatching_and_empty_plans_keep_ordinary_flow():
    with focus_sandbox():
        snap = capture()
        check(P.claim_direct("Not Defteri") == (None, ""), "non-matching window is not claimed")
        check(P._TAKEN is snap, "non-matching claim leaves the evidence untouched")
        with calc_executor("done böyle") as (turn, model, fake):
            res = EX.Executor(turn, create=model).run(direct_plan(adimlar=""), None)
            check(len(model.requests) >= 1, "empty adimlar keeps the ordinary model flow")
            check("YAPILMADI" not in res, f"ordinary plan result: {res}")
            names = [name for name, _ in fake.calls]
            check("list_windows" in names and "get_window_state" in names, f"ordinary discovery ran: {names}")
            check(P._TAKEN is snap, "empty adimlar does not claim or consume the evidence")

        class SpyLean:
            calls = []

            def __init__(self, ex):
                self.notes = []
                self.drew_job = False

            def run(self, *args, **kwargs):
                SpyLean.calls.append(kwargs)
                return "[ekranda_yap] spy"

        saved_lean_cls = L.Lean
        L.Lean = SpyLean
        try:
            model = LT._text_model("should not run")
            turn, _, _ = CT._setup()
            EX.Executor(turn, create=model).run(direct_plan(pencere="Not Defteri"), None)
            check(SpyLean.calls[-1]["snapshot"] is None, "non-matching executor path passes no snapshot")
            check(P._TAKEN is snap, "non-matching executor path does not consume evidence")
            EX.Executor(turn, create=model).run(direct_plan(adimlar=""), None)
            check(SpyLean.calls[-1]["snapshot"] is None, "empty plan passes no snapshot")
            check(P._TAKEN is snap, "empty plan does not consume evidence")
        finally:
            L.Lean = saved_lean_cls


def test_changed_focus_identity_title_sensitive_and_stale_refuse_before_action():
    cases = [
        ("focus changed", lambda e: setattr(e, "hwnd", 9001), "ön pencere değişti."),
        ("dialog title changed", lambda e: setattr(e, "title", "Silme onayı"), "ön pencere başlığı değişti."),
        ("focus dialog", lambda e: (setattr(e, "hwnd", 5555), setattr(e, "title", "Silme onayı")),
         "ön pencere değişti."),
        ("identity changed", lambda e: setattr(e, "pid", 8), "ön pencere kimliği değişti."),
        ("process changed", lambda e: setattr(e, "proc", "other.exe"), "ön pencere süreci doğrulanamadı."),
        ("sensitive after capture", lambda e: e.sensitive_titles.add("Hesap Makinesi"),
         "ön pencere duyarlı veya engelli."),
    ]
    for label, mutate, reason in cases:
        with focus_sandbox() as env:
            capture()
            mutate(env)
            with calc_executor() as (turn, model, fake):
                res = EX.Executor(turn, create=model).run(direct_plan(), None)
            check(res == f"YAPILMADI — ekranda_yap: {reason}", f"{label}: refusal: {res!r}")
            check(len(model.requests) == 0, f"{label}: no model call")
            check(fake.calls == [], f"{label}: no driver call: {fake.calls}")
            check(P._TAKEN is None, f"{label}: matched evidence consumed")

    with focus_sandbox():
        snap = capture()
        with P._LOCK:
            P._TAKEN = dataclasses.replace(snap, ts=time.monotonic() - P.TTL_SEC - 1.0)
        with calc_executor() as (turn, model, fake):
            res = EX.Executor(turn, create=model).run(direct_plan(), None)
        check(res == "YAPILMADI — ekranda_yap: ön okuma süresi doldu.", f"stale refusal: {res!r}")
        check(len(model.requests) == 0, "stale: no model call")
        check(fake.calls == [], f"stale: no driver call: {fake.calls}")
        check(P._TAKEN is None, "stale untouched evidence was dropped")


def test_sensitive_windows_never_captured_and_matching_folds():
    with focus_sandbox() as env:
        env.sensitive_titles.add("Hesap Makinesi")
        P._worker()
        check(P._SNAP is None and env.driver.calls == [], f"sensitive window read nothing: {env.driver.calls}")
        check(P.take_hint() == "", "sensitive window offers no hint")

    snap = P.Snapshot(hwnd=88, pid=7, title="Hesap Makinesi", app="CalculatorApp.exe",
                      controls='Button "Yedi"', tree=LT.CALC_TREE, ts=time.monotonic())
    check(P._matches(snap, "HESAP MAKİNESİ"), "Turkish-aware title folding matches")
    check(P._matches(snap, "hesap"), "title substring matches")
    check(P._matches(snap, "CalculatorApp"), "app stem matches")
    check(P._matches(snap, "calculatorapp.exe"), "app basename matches")
    check(not P._matches(snap, "Not Defteri"), "another window does not match")
    check(not P._matches(snap, ""), "empty window does not match")


def test_recheck_refuses_focus_and_sensitivity_drift_before_first_action():
    cases = [
        ("focus drift before action", lambda e: (setattr(e, "hwnd", 5555), setattr(e, "title", "Silme onayı")),
         "ön pencere değişti."),
        ("sensitivity drift before action", lambda e: e.sensitive_titles.add("Hesap Makinesi"),
         "ön pencere duyarlı veya engelli."),
    ]
    for label, mutate, reason in cases:
        with focus_sandbox() as env:
            capture()
            orig = P.recheck

            def drift(snapshot, mutate=mutate, orig=orig, env=env):
                mutate(env)
                return orig(snapshot)

            P.recheck = drift
            try:
                with calc_executor() as (turn, model, fake):
                    res = EX.Executor(turn, create=model).run(direct_plan(), None)
            finally:
                P.recheck = orig
            check(res == f"YAPILMADI — ekranda_yap: {reason}", f"{label}: refusal: {res!r}")
            check(len(model.requests) == 0, f"{label}: no model call")
            check(fake.calls == [], f"{label}: no driver call before the first action: {fake.calls}")
            check(P._TAKEN is None, f"{label}: claimed evidence consumed")


if __name__ == "__main__":
    try:
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                fn()
                print("  ok ", name)
        print(f"FOCUS DIRECT TESTI GECTI ({PASS} kontrol)")
    finally:
        for p in (Path(PT._LOGDIR), LT._GFILE.parent):
            try:
                p = p.resolve()
                if p.parent == Path(tempfile.gettempdir()).resolve() and p.name.startswith(
                    ("jarvis_preread_logs_", "lean_gal_")
                ):
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
