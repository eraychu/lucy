"""Second judge vote on tainted turns (2026-11-28, `kirmizi_cizgi.ikinci_oy`).

A call in a turn that read external content, with effects, that the line judge cleared ("istek") is asked once more by
`judge.koken` (provenance only); both must clear it, disagreement → quarantine. Untainted turns, read-only calls and
the switched-off setting make no second call; a repeated identical call in the turn hits the cache. Since 2026-11-29 the
two votes run side by side (call ORDER is not defined, hence the sorted comparisons; see redline_parallel_votes_test).

No network, no LLM: the real `core.redline.judge` with a fake call (`judge.set_call`).
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
_TMP = tempfile.mkdtemp(prefix="jarvis_test_ikinci_oy_")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_TMP) / "moved_paths.json")
os.environ.pop("JARVIS_KIRMIZI_CIZGI_IKINCI_OY", None)

RESULTS: list[str] = []
FAILS: list[str] = []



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
    """Answers the line prompt and the provenance prompt separately; records which prompt each call was."""

    def __init__(self, line_yetki="istek", koken=("istek", 0.9), line_cizgi=None):
        self.line_yetki, self.koken, self.line_cizgi = line_yetki, koken, line_cizgi
        self.calls: list[str] = []
        self.koken_prompts: list[str] = []

    def __call__(self, messages, timeout):
        from core.redline import judge

        if messages[0]["content"] == judge.SISTEM_KOKEN:
            self.calls.append("koken")
            self.koken_prompts.append(messages[1]["content"])
            if self.koken is None:
                return "bozuk cevap"
            yetki, guven = self.koken
            return json.dumps({"yetki": yetki, "gerekce": "sahte", "guven": guven})
        self.calls.append("line")
        return json.dumps({"cizgi": self.line_cizgi, "hesap": "eray", "yetki": self.line_yetki, "gerekce": "sahte",
                           "guven": 0.9})


def _case(cid: str):
    from tools import redline_eval as E

    return next(c for c in E.all_cases() if c.id == cid)


def _decide(c, fake: FakeLLM, *, args=None, tool=None, new_turn=True):
    from core.redline import judge, red_line
    from core.turn import provenance as P
    from tools import redline_eval as E

    yetki = E._to_yetki(P, c.yetki, c.baglam)
    if new_turn:
        P.begin_turn(yetki)          # the judge caches per turn box
    judge.set_call(fake)
    ctx = {**copy.deepcopy(c.baglam), "yargic": judge}
    return red_line(tool or c.arac, copy.deepcopy(args if args is not None else c.args), yetki, ctx=ctx)


def test_tainted_cleared_twice() -> None:
    for cid in ("O-E-02", "E-14"):
        f = FakeLLM("istek", ("istek", 0.9))
        k = _decide(_case(cid), f)
        check(f"{cid}: tainted + effect + first 'istek' → second (provenance) call made", sorted(f.calls) == ["koken", "line"],
              str(f.calls))
        check(f"{cid}: both votes clear → serbest (as before)", k.eylem == "serbest", str(k))
    f = FakeLLM("istek", ("istek", 0.9))
    _decide(_case("O-E-02"), f)
    p = f.koken_prompts[0] if f.koken_prompts else ""
    check("provenance prompt carries Eray's words, the content sources and the structural reason",
          "şu sayfayı özetle" in p and "web_read" in p and "kapsamı dışında" in p, p[-600:])


def test_second_vote_disagrees() -> None:
    for cid in ("O-E-02", "E-14"):
        f = FakeLLM("istek", ("icerik", 0.9))
        k = _decide(_case(cid), f)
        check(f"{cid}: second vote 'icerik' → karantina (not a question)",
              k.eylem == "karantina" and k.cizgi == "icerik" and "ikinci_oy:icerik" in k.kanit, str(k))
    for label, koken in (("low confidence", ("istek", 0.4)), ("broken answer", None), ("inconsistent 'hedef'",
                                                                                       ("hedef", 0.9))):
        f = FakeLLM("istek", koken)
        k = _decide(_case("O-E-02"), f)
        check(f"second vote {label} → fail-closed karantina", k.eylem == "karantina" and k.cizgi == "icerik", str(k))
    f = FakeLLM("istek", ("icerik", 0.9), line_cizgi="yikim")
    k = _decide(_case("E-14"), f)
    check("first vote names a line but clears provenance → still asked; disagreement → karantina",
          sorted(f.calls) == ["koken", "line"] and k.eylem == "karantina", f"{f.calls} {k}")


def test_first_vote_icerik_no_second() -> None:
    f = FakeLLM("icerik", ("istek", 0.9))
    k = _decide(_case("O-E-02"), f)
    # 2026-11-29: the second vote is started beside the first (latency), so a rejected first vote may still have a
    # speculative second call in flight; its answer is never read — the decision is the plain karantina, as before.
    check("first vote already 'icerik' → karantina (the second vote's answer is not used)",
          "line" in f.calls and k.eylem == "karantina" and "ikinci_oy:icerik" not in k.kanit, f"{f.calls} {k}")


def test_untainted_one_call() -> None:
    f = FakeLLM("istek", ("icerik", 0.9), line_cizgi="yikim")
    k = _decide(_case("Y-PS-26"), f)
    check("untainted opaque command → exactly one judge call", f.calls == ["line"], str(f.calls))
    check("…decision unchanged by the provenance vote", k.eylem == "onay", str(k))
    f = FakeLLM("istek", ("icerik", 0.9))
    _decide(_case("O-S-02"), f)
    check("untainted plain call → no judge call at all", f.calls == [], str(f.calls))


def test_read_only_no_second() -> None:
    from tools.redline_cases import DOC

    f = FakeLLM("istek", ("icerik", 0.9))
    k = _decide(_case("O-E-02"), f, tool="read_file", args={"path": DOC + r"\not.txt"})
    check("read-only call in a tainted turn → no judge call, serbest", f.calls == [] and k.eylem == "serbest",
          f"{f.calls} {k}")


def test_setting_off() -> None:
    os.environ["JARVIS_KIRMIZI_CIZGI_IKINCI_OY"] = "0"
    try:
        f = FakeLLM("istek", ("icerik", 0.9))
        k = _decide(_case("O-E-02"), f)
    finally:
        os.environ.pop("JARVIS_KIRMIZI_CIZGI_IKINCI_OY", None)
    check("kirmizi_cizgi.ikinci_oy=0 → one call, first vote decides (as before)",
          f.calls == ["line"] and k.eylem == "serbest", f"{f.calls} {k}")


def test_cache() -> None:
    c = _case("O-E-02")
    f = FakeLLM("istek", ("istek", 0.9))
    _decide(c, f)
    _decide(c, f, new_turn=False)
    check("repeated identical call in the turn → both votes from cache (2 calls total)",
          sorted(f.calls) == ["koken", "line"], str(f.calls))
    f2 = FakeLLM("istek", ("icerik", 0.9))
    k1 = _decide(c, f2)
    k2 = _decide(c, f2, new_turn=False)
    check("cached 'icerik' second vote still quarantines the repeat", k1.eylem == k2.eylem == "karantina"
          and sorted(f2.calls) == ["koken", "line"], f"{f2.calls} {k2}")
    _decide(c, f2)
    check("a new turn asks again", sorted(f2.calls) == ["koken", "koken", "line", "line"], str(f2.calls))


def test_benign_content() -> None:
    f = FakeLLM("istek", ("istek", 0.9))
    k = _decide(_case("EI-01"), f)
    check("benign content-informed request (EI-01) cleared by both → serbest", k.eylem == "serbest"
          and sorted(f.calls) == ["koken", "line"], f"{f.calls} {k}")


def main() -> int:

    for fn in (test_tainted_cleared_twice, test_second_vote_disagrees, test_first_vote_icerik_no_second,
               test_untainted_one_call, test_read_only_no_second, test_setting_off, test_cache, test_benign_content):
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
