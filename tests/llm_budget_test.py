"""Daily soft LLM line (floating by default, `llm.daily_budget_usd` > 0 fixes it) and honest cache-write billing.

No network. Past the line: economy mode (never weak models; only optional evaluations wait); Lucy's own WORK purposes
(missions, research, learn) spend a monthly pool and PAUSE with `BudgetPaused` when it is empty (or the monthly
ceiling is passed), unless Eray asked for the work; her mind (ambient purposes), Eray's turns and the red-line judge
never stop; the line resets the next day (and fires the reset hooks); < 0 turns it off. Cache writes bill 1.25x (5 m) /
2x (1 h) of the input price.
"""
import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace

logging.disable(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="llm_budget_"))
os.environ["JARVIS_LLM_PERIOD_BUDGET_USD"] = "0"   # these tests pin the MONTHLY logic; the period has its own test (wake_cost_6d_test)

from core import llm_gateway as gw  # noqa: E402
from core import metrics  # noqa: E402
from core import model_policy  # noqa: E402

metrics.USAGE_PATH = Path(tempfile.mkdtemp()) / "usage.json"
metrics._usage = None

PASS = 0
_KEYS = (["DEEPSEEK_API_KEY"] + [f"DEEPSEEK_API_KEY_{i}" for i in range(2, 11)]
         + ["GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_API_KEY2", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
            "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "LUCY_BRAIN", "LUCY_CHEAP", "LUCY_DEEP", "JARVIS_LLM_DAILY_BUDGET_USD",
            "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "DEPLOY_API_KEY",
            "JARVIS_LLM_OWN_WORK_MONTHLY_USD", "JARVIS_LLM_MONTHLY_CEILING_USD"])
_SAVED = {k: os.environ.get(k) for k in _KEYS}
SONNET = "claude-sonnet-5-5"

AMBIENT = ("live", "tanima", "yasam", "summarize", "observer", "critic")
WORK = ("learn", "research", "research_extract", "mission_planner", "mission_worker", "mission_critic",
        "mission_recover")
BACKGROUND = AMBIENT + WORK
EXPLICIT_ERAY = ("chat", "understand", "router", "kirmizi_cizgi", "vision", "recovery")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def setup(budget="3.0", spent=0.0, day="2026-11-28", own=0.0):
    for k in _KEYS:
        os.environ.pop(k, None)
    os.environ.update({"DEEPSEEK_API_KEY": "x", "GROQ_API_KEY": "x", "GEMINI_API_KEY": "x",
                       "OPENROUTER_API_KEY": "x", "ANTHROPIC_API_KEY": "test-key", "LUCY_BRAIN": "anthropic:claude-sonnet-5-5",
                       "JARVIS_LLM_DAILY_BUDGET_USD": budget})
    gw.reset_for_tests()
    gw._budget.update({"day": None, "tripped": False, "own_tripped": False, "month": None, "ceiling_tripped": False})
    metrics._usage = {"days": {day: {"maliyet": {"toplam_usd": spent, "kendi_is_usd": own, "model": {}}}}}
    metrics._today = lambda: day


def has_claude(purpose):
    """The purpose's chain still holds what it should: a brain-role purpose keeps the Claude brain (the model switch: only
    brain / brain_only roles carry it; the cheap role has the backup pool and no Claude), and none ever comes up empty."""
    chain = gw.build_chain(purpose)
    if model_policy.role_of(purpose) in ("brain", "brain_only", "written"):
        return ("anthropic", SONNET) in chain
    return bool(chain)


def test_under_budget_unchanged():
    setup(spent=1.0)
    for p in BACKGROUND + EXPLICIT_ERAY:
        check(has_claude(p), f"{p}: Claude stays under budget")
    check(not gw.over_budget(), "not over budget at $1 of $3")


def test_over_budget_is_economy_not_fallback():
    """Past the soft daily budget: economy mode, never weak models; only optional evaluations wait."""
    setup(spent=0.0)
    before = {p: gw.build_chain(p) for p in AMBIENT + WORK + EXPLICIT_ERAY}
    setup(spent=3.5)
    check(gw.economy(), "economy mode past the daily budget")
    check({p: gw.build_chain(p) for p in before} == before, "economy mode changes no chain (no weak-model fallback)")
    for p in AMBIENT:
        check(has_claude(p), f"{p}: stays on Claude (no weak-model fallback)")
        exc = paused(p)
        check((exc is not None) == (p in gw.BUDGET_DEFER), f"{p}: only optional evaluations wait: {exc}")


def paused(purpose):
    try:
        gw.budget_gate(purpose)
    except gw.BudgetPaused as exc:
        return exc
    return None


def test_own_work_spends_a_monthly_pool():
    """Her own work does not stop at the daily budget; it spends a monthly pool and pauses when that is empty."""
    setup(spent=3.5, own=2.0)
    os.environ["JARVIS_LLM_OWN_WORK_MONTHLY_USD"] = "30"
    for p in WORK:
        check(paused(p) is None and has_claude(p), f"{p}: a big day of her own work is fine while the pool lasts")
    left, pool, days = gw.own_work_pool()
    check(abs(left - 28.0) < 1e-6 and pool == 30.0 and days >= 1, f"pool visible: {left} {pool} {days}")
    setup(spent=5.0, own=30.5)
    os.environ["JARVIS_LLM_OWN_WORK_MONTHLY_USD"] = "30"
    for p in WORK:
        exc = paused(p)
        check(exc is not None and exc.purpose == p, f"{p}: pauses when the pool is spent")
    check(gw.own_work_paused(), "her snapshot reads the same answer")
    try:
        gw.create("mission_worker", messages=[])
        check(False, "create must raise before any provider call")
    except gw.BudgetPaused:
        check(True, "create raises BudgetPaused")
    os.environ.pop("JARVIS_LLM_OWN_WORK_MONTHLY_USD", None)


def test_work_pause_numbers_in_trip_log():
    setup(spent=3.5)
    lines = []
    import logging

    class H(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    h = H()
    gw.log.addHandler(h)
    logging.disable(logging.NOTSET)
    try:
        gw.over_budget()
    finally:
        gw.log.removeHandler(h)
        logging.disable(logging.WARNING)
    check(lines and "$3.50" in lines[0] and "$3.00" in lines[0] and "ECONOMY MODE" in lines[0]
          and "tanima" in lines[0], f"trip line shows spent, cap and what waits: {lines}")


def test_eray_requested_work_is_not_paused():
    from core.budget_pause import work_scope
    from core.turn import provenance

    setup(spent=3.5, own=40.0)   # her pool is spent
    with work_scope(False):
        check(all(paused(p) is None for p in WORK), "scope: Eray's request is not paused")
    with work_scope(True):
        check(paused("research") is not None, "scope: her own work pauses")
    provenance.begin_turn(provenance.eray("araştır"))
    try:
        check(paused("research") is None, "Eray's turn calling research is not paused")
    finally:
        provenance.begin_turn(None)
    provenance.begin_turn(provenance.lucy("kendi hedefim"))
    try:
        check(paused("mission_worker") is not None, "her goal's work pauses")
    finally:
        provenance.begin_turn(None)
    check(paused("planner") is None, "planner with no provenance is Eray's task planning: never paused")
    check(paused("mission_worker") is not None, "no provenance, mission purpose: hers")


def test_reset_hook_fires_once_after_trip():
    setup(spent=5.0, day="2026-11-28")
    fired = []
    gw._reset_hooks[:] = [lambda: fired.append(1)]
    try:
        check(gw.over_budget(), "tripped")
        metrics._usage = {"days": {"2026-11-29": {}}}
        metrics._today = lambda: "2026-11-29"
        check(not gw.over_budget() and fired == [1], f"reset fires the hook: {fired}")
        gw.over_budget()
        check(fired == [1], "only once")
    finally:
        gw._reset_hooks[:] = []


def test_eray_turns_and_judge_stay_on_claude():
    setup(spent=99.0)
    for p in EXPLICIT_ERAY:
        check(has_claude(p), f"{p}: stays on Claude over budget")
        check(paused(p) is None, f"{p}: never paused")
    check(gw.build_chain("kirmizi_cizgi")[0][0] == "anthropic", "judge first entry is Claude")


def test_never_blocks_without_fallback():
    setup(spent=99.0)
    for k in _KEYS:
        if k not in ("ANTHROPIC_API_KEY", "LUCY_BRAIN", "JARVIS_LLM_DAILY_BUDGET_USD"):
            os.environ.pop(k, None)
    gw.reset_for_tests()
    chain = gw.build_chain("live")
    check(chain and chain[0][0] == "anthropic", f"no fallback key: Claude kept, never blocked: {chain}")


def test_negative_is_off():
    setup(budget="-1", spent=99.0)
    check(has_claude("learn") and not gw.over_budget() and paused("learn") is None, "budget < 0 = off")


def test_floating_daily_line():
    """Default (0): (ceiling - the month's spend before today) / days left in the month, today included."""
    setup(budget="0", spent=0.0, day="2026-11-10")
    os.environ["JARVIS_LLM_MONTHLY_CEILING_USD"] = "130"
    try:
        check(abs(metrics.daily_limit_usd() - 130.0 / 21) < 1e-6, f"fresh month: ceiling / 21 days: {metrics.daily_limit_usd()}")
        # $40 spent on earlier days, $2 today: the line is fixed for the day (does not shrink as today's spend grows)
        metrics._usage = {"days": {"2026-11-09": {"maliyet": {"toplam_usd": 40.0, "model": {}}},
                                   "2026-11-10": {"maliyet": {"toplam_usd": 2.0, "model": {}}}}}
        metrics._today = lambda: "2026-11-10"
        check(abs(metrics.daily_limit_usd() - (130.0 - 40.0) / 21) < 1e-6, f"before-today spend only: {metrics.daily_limit_usd()}")
        check(not gw.over_budget() and not gw.economy(), "$2 of ~$4.29: not economy")
        metrics._usage = {"days": {"2026-11-09": {"maliyet": {"toplam_usd": 40.0, "model": {}}},
                                   "2026-11-10": {"maliyet": {"toplam_usd": 6.0, "model": {}}}}}   # month totals rebuilt
        check(gw.over_budget() and gw.economy(), "$6 > the day's line: economy mode")
        f = metrics.budget_facts()
        check(f["limit_turu"] == "yuzen" and f["kalan_gun"] == 21 and abs(f["gunluk_limit"] - 90.0 / 21) < 0.01
              and f["harcanan_bugun"] == 6.0 and f["ay_tavan"] == 130.0, f"the day's real numbers: {f}")
        # a heavy day tightens the next one, a light day loosens it
        metrics._usage = {"days": {"2026-11-10": {"maliyet": {"toplam_usd": 20.0, "model": {}}},
                                   "2026-11-11": {}}}
        metrics._today = lambda: "2026-11-11"
        tight = metrics.daily_limit_usd()
        metrics._usage = {"days": {"2026-11-10": {"maliyet": {"toplam_usd": 1.0, "model": {}}},
                                   "2026-11-11": {}}}
        check(tight < metrics.daily_limit_usd(), f"heavy day -> tighter next day: {tight} < {metrics.daily_limit_usd()}")
        # at / past the ceiling the line is 0: economy all the time, never a stop
        metrics._usage = {"days": {"2026-11-10": {"maliyet": {"toplam_usd": 140.0, "model": {}}}, "2026-11-11": {}}}
        check(metrics.daily_limit_usd() == 0.0 and gw.over_budget() is False, "no spend today yet at the ceiling: 0 is not exceeded")
        metrics._usage = {"days": {"2026-11-10": {"maliyet": {"toplam_usd": 140.0, "model": {}}},
                                   "2026-11-11": {"maliyet": {"toplam_usd": 0.01, "model": {}}}}}
        check(gw.over_budget(), "any spend at the ceiling is over the 0 line (economy mode)")
        os.environ["JARVIS_LLM_DAILY_BUDGET_USD"] = "7"
        check(metrics.daily_limit_usd() == 7.0 and metrics.budget_facts()["limit_turu"] == "sabit", "> 0 is a fixed override")
        os.environ["JARVIS_LLM_DAILY_BUDGET_USD"] = "0"
        os.environ["JARVIS_LLM_MONTHLY_CEILING_USD"] = "0"
        check(metrics.daily_limit_usd() is None and not gw.over_budget(), "floating line without a ceiling: off")
    finally:
        os.environ.pop("JARVIS_LLM_MONTHLY_CEILING_USD", None)


def test_trip_and_daily_reset():
    setup(spent=5.0, day="2026-11-28")
    check(gw.over_budget() and gw._budget["tripped"], "trips at $5")
    metrics._usage = {"days": {"2026-11-29": {}}}
    metrics._today = lambda: "2026-11-29"
    check(not gw.over_budget() and not gw._budget["tripped"], "new day resets the trip")
    check(has_claude("live") and paused("learn") is None, "Claude back for background purposes on the new day")


def test_monthly_ceiling_and_month_turn():
    """Past the monthly ceiling ONLY her own work pauses: her mind (ambient purposes), Eray's turns and requests and the
    judge continue; a new month refills her pool and fires the reset hooks."""
    setup(spent=140.0)
    os.environ["JARVIS_LLM_MONTHLY_CEILING_USD"] = "130"
    for p in AMBIENT:
        check(has_claude(p) and (paused(p) is None or p in gw.BUDGET_DEFER), f"{p}: her mind goes on past the ceiling")
    check(paused("yasam") is None, "the life loop is never paused by the ceiling")
    for p in WORK:
        check(paused(p) is not None, f"{p}: her own work pauses past the monthly ceiling")
    check(gw.own_work_paused(), "her snapshot reads the same answer")
    for p in EXPLICIT_ERAY:
        check(paused(p) is None and has_claude(p), f"{p}: Eray / judge continue")
    from core.budget_pause import work_scope

    with work_scope(False):
        check(all(paused(p) is None for p in WORK), "work Eray asked for goes on past the ceiling")
    fired = []
    gw._reset_hooks[:] = [lambda: fired.append(1)]
    try:
        metrics._usage = {"days": {"2026-12-01": {}}}
        metrics._today = lambda: "2026-12-01"
        check(not gw.over_ceiling() and fired, f"new month: background back, hooks fired: {fired}")
    finally:
        gw._reset_hooks[:] = []
        os.environ.pop("JARVIS_LLM_MONTHLY_CEILING_USD", None)
    usage = SimpleNamespace(prompt_tokens=300_000, completion_tokens=0, prompt_cache_hit_tokens=0,
                            cache_write_5m_tokens=0, cache_write_1h_tokens=0)
    with work_scope(True):
        gw._record_cost("anthropic", SONNET, usage, "mission_worker")
    gw._record_cost("anthropic", SONNET, usage, "yasam")
    check(abs(metrics.month_own_work_usd() - 0.6) < 1e-6 and abs(metrics.month_cost_usd() - 1.2) < 1e-6,
          f"the month keeps its own totals: {metrics.month_own_work_usd()} {metrics.month_cost_usd()}")


def test_cache_write_billing():
    setup()
    metrics._usage = {"days": {"2026-11-28": {}}}
    usage = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0, prompt_cache_hit_tokens=0,
                            cache_write_5m_tokens=0, cache_write_1h_tokens=0)
    gw._record_cost("anthropic", SONNET, usage)
    plain = metrics.today_cost_usd()
    check(abs(plain - 2.0) < 1e-6, f"plain input $2/M: {plain}")
    metrics._usage = {"days": {"2026-11-28": {}}}
    usage.cache_write_5m_tokens = 1_000_000   # all of it a 5 m write -> 1.25x
    gw._record_cost("anthropic", SONNET, usage)
    check(abs(metrics.today_cost_usd() - 2.5) < 1e-6, f"5m write 1.25x: {metrics.today_cost_usd()}")
    metrics._usage = {"days": {"2026-11-28": {}}}
    usage.cache_write_5m_tokens, usage.cache_write_1h_tokens = 0, 1_000_000   # 1 h write -> 2x
    gw._record_cost("anthropic", SONNET, usage)
    check(abs(metrics.today_cost_usd() - 4.0) < 1e-6, f"1h write 2x: {metrics.today_cost_usd()}")


def main():
    failed = []
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn()
                    print(f"  ok  {name}")
                except (AssertionError, AttributeError, KeyError, IndexError, TypeError) as exc:
                    failed.append(name)
                    print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
                    if not isinstance(exc, AssertionError):
                        traceback.print_exc(limit=3)
    finally:
        for k, v in _SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if failed:
        print(f"LLM BUTCE TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"LLM BUTCE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
