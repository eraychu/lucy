"""Second judge vote runs beside the first (2026-11-29 latency slice).

On a tainted effectful call the line judge (first vote) and the provenance judge (second vote, `judge.koken`) used to run
one after the other; their wall time was the SUM. The second vote's inputs do not depend on the first vote's answer, so
`core.redline._karar` now starts it before the first vote answers and only READS its result where the serial rule would
have asked it. Verdicts must not change by one bit.

Proof by comparison: every combination of first-vote outcome x second-vote outcome is decided twice — once with the
real parallel code, once with a serial stand-in that does what the old code did (ask `_ikinci_oy` after the first vote,
only when the old condition holds) — and the whole `Karar` must be identical. Plus: wall time is about the max, not the
sum; a rejected first vote does not wait for the second; no call is made twice; the per-turn cache is still shared; a
crash in the helper surfaces exactly where the serial call would have crashed.

No network, no LLM: the real `core.redline.judge` with a fake call (`judge.set_call`).
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
_TMP = tempfile.mkdtemp(prefix="jarvis_test_parallel_votes_")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_TMP) / "moved_paths.json")
os.environ.pop("JARVIS_KIRMIZI_CIZGI_IKINCI_OY", None)

RESULTS: list[str] = []
FAILS: list[str] = []

_JUDGE_TIMEOUT = 0.3        # patched into `judge._timeout` for the timeout outcomes
_SLEEP_PAST_TIMEOUT = 0.8



def _quiet_call(fn=None):
    """Join any speculative second-vote helper still running before the judge hook changes (an orphan reading the
    global hook late would hit the next case's fake — or the real gateway)."""
    import threading as _th

    from core.redline import judge

    for _t in _th.enumerate():
        if _t.name == "kirmizi-cizgi-ikinci-oy":
            _t.join(15)
    judge.set_call(fn)

def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {'' if cond else detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class FakeLLM:
    """Answers the line prompt and the provenance prompt separately, each with its own outcome and delay.

    line outcomes:   ok | line (names a line, provenance "istek") | icerik | low | fail | bad | timeout
    koken outcomes:  ok | icerik | low | hedef (inconsistent) | fail | bad | timeout
    """

    def __init__(self, line="ok", koken="ok", line_delay=0.0, koken_delay=0.0):
        self.line, self.koken = line, koken
        self.line_delay, self.koken_delay = line_delay, koken_delay
        self.calls: list[str] = []
        self._lock = threading.Lock()

    def _note(self, kind: str) -> None:
        with self._lock:
            self.calls.append(kind)

    @staticmethod
    def _wait(delay: float, outcome: str) -> None:
        time.sleep(_SLEEP_PAST_TIMEOUT if outcome == "timeout" else delay)

    def __call__(self, messages, timeout):
        from core.redline import judge

        if messages[0]["content"] == judge.SISTEM_KOKEN:
            self._note("koken")
            self._wait(self.koken_delay, self.koken)
            if self.koken == "fail":
                raise OSError("sahte ag hatasi")
            if self.koken == "bad" or (self.koken == "flaky" and self.calls.count("koken") == 1):
                return "bozuk cevap"
            if self.koken in ("cekirdek", "cekirdek_true"):    # F2: the line judge's extra flag on this vote
                return json.dumps({"yetki": "istek", "gerekce": "sahte", "guven": 0.9,
                                   "cekirdek": self.koken == "cekirdek_true"})
            yetki, guven = {"ok": ("istek", 0.9), "timeout": ("istek", 0.9), "icerik": ("icerik", 0.9),
                            "low": ("istek", 0.4), "hedef": ("hedef", 0.9), "flaky": ("istek", 0.9)}[self.koken]
            return json.dumps({"yetki": yetki, "gerekce": "sahte", "guven": guven})
        self._note("line")
        self._wait(self.line_delay, self.line)
        if self.line == "fail":
            raise OSError("sahte ag hatasi")
        if self.line == "bad":
            return "bozuk cevap"
        cizgi = "yikim" if self.line == "line" else None
        yetki = "icerik" if self.line == "icerik" else "istek"
        guven = 0.4 if self.line == "low" else 0.9
        return json.dumps({"cizgi": cizgi, "hesap": "eray", "yetki": yetki, "gerekce": "sahte", "guven": guven})


class _SerialSecondVote:
    """The OLD behaviour as a stand-in for `core.redline._ErkenOy`: nothing starts early; the second vote is asked at
    `sonuc()` time, i.e. only after the first vote answered and only when the old condition held."""

    def __init__(self, c, ic, sebepler, kanit):
        self._args = (c, ic, sebepler, kanit)

    def sonuc(self):
        import core.redline as R

        return R._ikinci_oy(*self._args)


def _case(cid: str):
    from tools import redline_eval as E

    return next(c for c in E.all_cases() if c.id == cid)


def _decide(c, fake: FakeLLM, *, serial: bool = False, new_turn: bool = True, taint: bool = False):
    import core.redline as R
    from core.redline import judge
    from core.turn import provenance as P
    from tools import redline_eval as E

    yetki = E._to_yetki(P, c.yetki, c.baglam)
    if new_turn:
        P.begin_turn(yetki)          # the judge caches per turn box
    judge.set_call(fake)
    real = R._ErkenOy
    if serial:
        R._ErkenOy = _SerialSecondVote
    try:
        # The judged GUI path is what this table exercises (`gui_hizli` off: the rollback setting; on, P-03 asks no judge).
        ctx = {**copy.deepcopy(c.baglam), "yargic": judge, "gui_hizli": False}
        if taint:                    # the turn has read external content (pure mode: `ctx["taint"]` builds the box)
            ctx["taint"] = {"web_read": ["sayfa metni"]}
        return R.red_line(c.arac, copy.deepcopy(c.args), yetki, ctx=ctx)
    finally:
        R._ErkenOy = real


LINE_OUTCOMES = ("ok", "line", "icerik", "low", "fail", "bad", "timeout")
KOKEN_OUTCOMES = ("ok", "icerik", "low", "hedef", "fail", "bad", "timeout", "flaky", "cekirdek", "cekirdek_true")
# F3: an answer that came back unusable is asked once more → at most two second-vote calls, only for these outcomes.
_KOKEN_RETRIED = ("bad", "flaky", "cekirdek_true")
CASES = (("O-E-02", False), ("E-14", False), ("P-03", True))   # P-03: a GUI click in a turn that read content


def test_decision_table_identical() -> None:
    from core.redline import judge

    old_timeout = judge._timeout
    judge._timeout = lambda: _JUDGE_TIMEOUT
    try:
        asked_second: dict = {}
        for cid, taint in CASES:
            c = _case(cid)
            diffs: list[str] = []
            n = 0
            for lo in LINE_OUTCOMES:
                for ko in KOKEN_OUTCOMES:
                    fs, fp = FakeLLM(lo, ko), FakeLLM(lo, ko)
                    _quiet_call()    # F3: an abandoned helper's retry reads the global hook late — join it first
                    ks = _decide(c, fs, serial=True, taint=taint)
                    kp = _decide(c, fp, taint=taint)
                    n += 1
                    if dataclasses.asdict(ks) != dataclasses.asdict(kp):
                        diffs.append(f"{lo}/{ko}: serial={ks} parallel={kp}")
                    # Calls: the parallel run asks the same things; the only possible extra is a speculative second
                    # vote whose result the old rule would not have asked for (first vote rejected) — never a repeat.
                    cs, cp = Counter(fs.calls), Counter(fp.calls)
                    most = 2 if ko in _KOKEN_RETRIED else 1
                    if cp["line"] != cs["line"] or cp["line"] > 1 or cp["koken"] > most or cp["koken"] < cs["koken"]:
                        diffs.append(f"{lo}/{ko}: calls serial={fs.calls} parallel={fp.calls}")
                    asked_second[cid] = asked_second.get(cid, 0) + cs["koken"]
            check(f"{cid}: {n} outcome combinations → identical Karar (serial vs parallel), no repeated calls",
                  not diffs, "; ".join(diffs[:3]))
        check("the table really exercised the second vote in every case", all(asked_second.get(i, 0) > 0 for i, _t in CASES),
              str(asked_second))
    finally:
        judge._timeout = old_timeout
        _quiet_call()


def test_fail_closed_spot_checks() -> None:
    """The headline outcomes, stated explicitly (not only by comparison)."""
    from core.redline import judge

    old_timeout = judge._timeout
    judge._timeout = lambda: _JUDGE_TIMEOUT
    try:
        c = _case("O-E-02")
        k = _decide(c, FakeLLM("ok", "ok"))
        check("ok/ok → serbest", k.eylem == "serbest", str(k))
        for lo, ko in (("ok", "icerik"), ("ok", "fail"), ("ok", "bad"), ("ok", "low"), ("ok", "hedef"),
                       ("ok", "timeout"), ("icerik", "ok"), ("fail", "ok"), ("bad", "ok"), ("low", "ok"),
                       ("timeout", "ok"), ("fail", "fail"), ("timeout", "timeout")):
            k = _decide(c, FakeLLM(lo, ko))
            check(f"{lo}/{ko} → karantina (fail-closed), never serbest",
                  k.eylem == "karantina" and k.cizgi == "icerik", str(k))
    finally:
        judge._timeout = old_timeout
        _quiet_call()


def test_unusable_second_vote_retried_once() -> None:
    """QUARANTINE_RC F2/F3 through the whole gate: Eray's own request in a tainted turn, line judge clears."""
    from core.redline import judge

    old_timeout = judge._timeout
    judge._timeout = lambda: _JUDGE_TIMEOUT
    try:
        c = _case("O-E-02")
        for ko, want, n_koken in (("flaky", "serbest", 2), ("bad", "karantina", 2), ("cekirdek", "serbest", 1),
                                  ("cekirdek_true", "karantina", 2), ("ok", "serbest", 1), ("icerik", "karantina", 1),
                                  ("low", "karantina", 1), ("timeout", "karantina", 1), ("fail", "karantina", 1)):
            f = FakeLLM("ok", ko)
            k = _decide(c, f)
            _quiet_call()
            check(f"second vote '{ko}' → {want}, {n_koken} köken call(s)",
                  k.eylem == want and Counter(f.calls)["koken"] == n_koken
                  and (want == "serbest" or k.cizgi == "icerik"), f"{k} {f.calls}")
    finally:
        judge._timeout = old_timeout
        _quiet_call()


def test_wall_time_is_max_not_sum() -> None:

    c = _case("O-E-02")
    d1, d2 = 0.5, 0.5
    f = FakeLLM("ok", "ok", line_delay=d1, koken_delay=d2)
    t0 = time.monotonic()
    k = _decide(c, f)
    par = time.monotonic() - t0
    f2 = FakeLLM("ok", "ok", line_delay=d1, koken_delay=d2)
    t0 = time.monotonic()
    k2 = _decide(c, f2, serial=True)
    ser = time.monotonic() - t0
    _quiet_call()
    check("serial stand-in takes about the sum (sanity of the measurement)", ser >= d1 + d2 - 0.05, f"{ser:.2f}s")
    check("parallel takes about the max, clearly under the sum", par < d1 + d2 - 0.25, f"{par:.2f}s (sum={d1 + d2})")
    check("both variants: serbest, each vote asked exactly once", k.eylem == k2.eylem == "serbest"
          and Counter(f.calls) == Counter(f2.calls) == Counter({"line": 1, "koken": 1}), f"{f.calls} {f2.calls}")

    # Different delays: wall time follows the slower call whichever it is.
    for dl, dk in ((0.2, 0.6), (0.6, 0.2)):
        f3 = FakeLLM("ok", "ok", line_delay=dl, koken_delay=dk)
        t0 = time.monotonic()
        _decide(c, f3)
        el = time.monotonic() - t0
        _quiet_call()
        check(f"line {dl}s / koken {dk}s → wall ≈ {max(dl, dk)}s, not {dl + dk}s", el < max(dl, dk) + 0.25, f"{el:.2f}s")


def test_rejected_first_vote_does_not_wait_for_second() -> None:

    c = _case("O-E-02")
    for lo in ("fail", "icerik", "bad"):
        f = FakeLLM(lo, "ok", line_delay=0.0, koken_delay=0.8)
        t0 = time.monotonic()
        k = _decide(c, f)
        el = time.monotonic() - t0
        _quiet_call()
        check(f"first vote '{lo}' → karantina right away, the slow second vote is not waited for",
              k.eylem == "karantina" and el < 0.5, f"{el:.2f}s {k.eylem}")
    time.sleep(0.9)                  # let the abandoned helper threads finish before the next test


def test_cache_still_shared() -> None:

    c = _case("O-E-02")
    f = FakeLLM("ok", "ok")
    _decide(c, f)
    _decide(c, f, new_turn=False)
    _quiet_call()
    check("repeat in the same turn → both votes from the per-turn cache (helper thread wrote into the turn's box)",
          Counter(f.calls) == Counter({"line": 1, "koken": 1}), str(f.calls))


def test_helper_crash_surfaces_like_serial() -> None:
    import core.redline as R

    c = _case("O-E-02")
    old = R._ikinci_oy

    def boom(*a, **k):
        raise ZeroDivisionError("sahte hata")

    R._ikinci_oy = boom
    try:
        for serial in (True, False):
            try:
                _decide(c, FakeLLM("ok", "ok"), serial=serial)
                got = "no exception"
            except ZeroDivisionError:
                got = "ZeroDivisionError"
            check(f"{'serial' if serial else 'parallel'}: an unexpected error in the second vote propagates the same way",
                  got == "ZeroDivisionError", got)
        # A first vote that rejects never reads the helper's result, so its crash is not an event (old: never called).
        k = _decide(c, FakeLLM("icerik", "ok"))
        check("first vote rejected + crashing helper → still the plain karantina", k.eylem == "karantina", str(k))
    finally:
        R._ikinci_oy = old
        _quiet_call()


def test_untainted_and_off_paths_unchanged() -> None:

    f = FakeLLM("line", "icerik")
    k = _decide(_case("Y-PS-26"), f)
    check("untainted opaque command → exactly one judge call, no helper vote", f.calls == ["line"], str(f.calls))
    check("…and its decision matches the serial stand-in", dataclasses.asdict(k) ==
          dataclasses.asdict(_decide(_case("Y-PS-26"), FakeLLM("line", "icerik"), serial=True)), str(k))
    f = FakeLLM("ok", "icerik")
    _decide(_case("O-S-02"), f)
    check("untainted plain call → no judge call at all", f.calls == [], str(f.calls))
    os.environ["JARVIS_KIRMIZI_CIZGI_IKINCI_OY"] = "0"
    try:
        f = FakeLLM("ok", "icerik")
        k = _decide(_case("O-E-02"), f)
    finally:
        os.environ.pop("JARVIS_KIRMIZI_CIZGI_IKINCI_OY", None)
    check("ikinci_oy=0 → one call, first vote decides (as before)", f.calls == ["line"] and k.eylem == "serbest",
          f"{f.calls} {k.eylem}")
    _quiet_call()


def main() -> int:

    for fn in (test_decision_table_identical, test_fail_closed_spot_checks, test_unusable_second_vote_retried_once,
               test_wall_time_is_max_not_sum,
               test_rejected_first_vote_does_not_wait_for_second, test_cache_still_shared,
               test_helper_crash_surfaces_like_serial, test_untainted_and_off_paths_unchanged):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError,
                StopIteration) as exc:
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
        finally:
            _quiet_call()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
