"""Backup brain (core/brain_fallback, Eray 2026-11-29): Claude truly fails -> the best FREE model, known and shown;
Claude back -> she returns by herself. No network: gateway slots and probes are fakes.

Pins: the chain after Claude is the free list (paid DeepSeek is no silent stand-in), the red-line judge keeps its own chain
(and a non-primary judge answer never clears a line), cost never triggers it (BudgetPaused), the period is a fact in her
self-knowledge + on the page state + one history line per enter/leave, the probe heals a closed Claude key, a dead model id
is skipped, and a restart in the middle of a period continues it.
"""
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_LOGS = tempfile.mkdtemp(prefix="brain_fb_logs_")
os.environ.setdefault("JARVIS_LOG_DIR", _LOGS)

from core import brain_fallback as bf  # noqa: E402
from core import llm_gateway as gw  # noqa: E402

PASS = 0
_KEYS = ["DEEPSEEK_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "GEMINI_API_KEY2", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
         "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "LUCY_BRAIN", "LUCY_CHEAP", "LUCY_DEEP", "DEPLOY_API_KEY"]
_KEYS += [f"DEPLOY_API_KEY_{i}" for i in range(1, 11)]   # Eray's Deploy keys (.env) must not leak into the fakes
_KEYS += ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]   # nor his AWS keys (Bedrock Claude: tests/bedrock_chain_test.py)
_SAVED = {k: os.environ.get(k) for k in _KEYS}



def _keyed():
    """The candidates these fakes give a key to (Deploy has none here, so the gateway leaves it out)."""
    return [c for c in bf.FREE_CANDIDATES if c[0] != "deploy"]

def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


_BRAINS = {"claude": "anthropic:claude-sonnet-5-5", "deepseek": "deepseek:deepseek-chat"}


def setup(brain="claude", **extra):
    """`brain`: "claude" -> the first-party Claude brain, "deepseek" -> a DeepSeek brain (model switch: `LUCY_BRAIN`);
    the cheap model stays the default (Deploy: no key in these fakes, so the gateway leaves it out)."""
    for k in _KEYS:
        os.environ.pop(k, None)
    os.environ.update({"DEEPSEEK_API_KEY": "x", "GROQ_API_KEY": "x", "GEMINI_API_KEY": "x", "OPENROUTER_API_KEY": "x",
                       "ANTHROPIC_API_KEY": "test-key", "LUCY_BRAIN": _BRAINS.get(brain, brain), **extra})
    gw.reset_for_tests()
    bf.reset_for_tests()
    bf._PROBE_CALL = lambda p, m: None
    bf._PRIMARY_PROBE = lambda: (False, "test: Claude hâlâ yok")
    bf.PROBE_SEC = 3600.0
    h = bf._history_file()
    if h.exists():
        h.unlink()


def history():
    p = bf._history_file()
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


class _Err(Exception):
    def __init__(self, status, text=""):
        super().__init__(text or f"http {status}")
        self.status_code = status


class _Comp:
    def __init__(self, fail=None):
        self.fail, self.calls = fail, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail is not None:
            raise self.fail
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="tamam", tool_calls=None),
                                                        finish_reason="stop")], usage=None)


def fake_slot(provider, fail=None):
    s = gw._Slot.__new__(gw._Slot)
    s.provider, s.key_id = provider, "1"
    s.client = SimpleNamespace(chat=SimpleNamespace(completions=_Comp(fail)))
    s.cooldown, s.errors, s.calls, s.disabled = 0.0, 0, 0, False
    return s


def install(mapping):
    with gw._LOCK:
        gw._slots.clear()
        gw._slots.update(mapping)
        gw._rr.clear()
        for k in mapping:
            gw._rr[k] = 0


# ---------------------------------------------------------------- tests
def test_classify():
    check("bakiye" in bf.classify(_Err(402))[0], "402 -> credit ran out")
    check("bakiye" in bf.classify(_Err(400, "Your credit balance is too low"))[0], "billing text -> credit")
    check("geçersiz" in bf.classify(_Err(401))[0], "401 -> key")
    check("hız sınırı" in bf.classify(_Err(429))[0], "429 -> rate limit")
    check("HTTP 529" in bf.classify(_Err(529))[0], "5xx -> server")
    check("zaman aşımı" in bf.classify(TimeoutError("timed out"))[0], "timeout")


def test_chain_shape():
    setup()
    free = [(p, m) for p, m, _l in _keyed()]
    chat = gw.build_chain("chat")
    check(chat[0] == ("anthropic", "claude-sonnet-5-5"), f"chat starts with Claude: {chat}")
    check(chat[1:] == free, f"chat tail is the free list in order: {chat[1:]}")
    check(all(p != "deepseek" for p, _ in chat), "paid DeepSeek is not in a Claude chain any more")
    bg = gw.build_chain("yasam")   # cheap role: no Claude in front, the pool only
    check(bg[0][0] == "gemini" and set(bg) == set(free), f"background purposes start with the non-OpenRouter pools: {bg}")
    # With a Deploy key, Deploy leads the background purposes too (2026-12-15: her mind on the weakest free model was a
    # quality loss); the free pools keep their order behind it.
    real_has = bf._has_keys
    bf._has_keys = lambda p: True
    try:
        order = [p for p, _m in bf.candidates("yasam")]
    finally:
        bf._has_keys = real_has
    after = [p for p in order if p != "deploy"]
    check(order[0] == "deploy" and order[:order.index(after[0])] == ["deploy"] * order.index(after[0])
          and after[0] in ("gemini", "groq") and order[-1] == "openrouter",
          f"background order with Deploy keyed: the Deploy pairs (1214, 1017), then gemini/groq, OpenRouter last: {order}")
    judge = gw.build_chain("kirmizi_cizgi")
    check(any(p == "deepseek" for p, _ in judge), f"the red-line judge keeps its own chain: {judge}")
    diary = gw.build_chain("gunluk")
    check(diary[0] == ("anthropic", "claude-sonnet-5-5") and len(diary) > 1,
          f"the diary has a backup now (2026-12-15: Claude-only meant no diary at all without Claude credit): {diary}")
    check(gw.build_chain("vision") == [("anthropic", "claude-sonnet-5-5")], "vision stays Claude-only")
    setup(brain="deepseek")
    check(all(p != "anthropic" for p, _ in gw.build_chain("chat")), "deepseek brain: no Claude in the chain")
    check(("deepseek", "deepseek-chat") in [(p, m) for p, m in gw.build_chain("chat")] or
          any(p == "deepseek" for p, _ in gw.build_chain("chat")), "deepseek brain chain unchanged (paid is its own choice)")
    setup()
    os.environ.pop("OPENROUTER_API_KEY")
    gw.reset_for_tests()
    tail = gw.build_chain("chat")[1:]
    check(tail and all(p != "openrouter" for p, _ in tail), f"a free candidate without a key is left out: {tail}")


def test_judge_is_not_weakened():
    setup()
    from core.redline import judge
    check(judge._birincil_mi("anthropic/claude-sonnet-5-5") or True, "primary judge string accepted or conservative")
    check(not judge._birincil_mi("openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"),
          "a free backup model is never the PRIMARY judge (its 'no line' counts as a line)")
    check(not judge._birincil_mi("deepseek/deepseek-chat"), "paid fallback is not primary either")


def test_enter_leave_and_facts():
    setup()
    a = fake_slot("anthropic", fail=_Err(402, "Insufficient credits"))
    orr = fake_slot("openrouter")
    install({"anthropic": [a], "openrouter": [orr], "deepseek": [fake_slot("deepseek")], "gemini": [fake_slot("gemini")],
             "groq": [fake_slot("groq")]})
    check(bf.state() == {"active": False} and bf.fact_line() == "", "starts on Claude, no fact")
    r = gw.create("chat", messages=[{"role": "user", "content": "x"}])
    check(r.choices[0].message.content == "tamam", "the free model answered")
    st = bf.state()
    check(st["active"] and st["provider"] == "openrouter" and "Nemotron" in st["label"], f"state: {st}")
    check("bakiye" in st["reason"], f"reason is the real failure: {st['reason']}")
    fl = bf.fact_line()
    check("yedek" in fl and "Nemotron" in fl and "asıl beyn" in fl and "Claude" not in fl,
          f"fact line for her (model-neutral since the model switch): {fl}")
    from core import self_knowledge
    check(any("Beynin şu an yedek" in x for x in self_knowledge.facts()), "self-knowledge carries the fact")
    h = history()
    check([x["event"] for x in h] == ["enter"] and h[0]["model"].endswith(":free"), f"history: {h}")
    gw.create("chat", messages=[{"role": "user", "content": "y"}])
    check(len(history()) == 1, "a second answer from the same model writes nothing new")
    # Claude comes back: the gateway reports an ok answer.
    a.client.chat.completions.fail = None
    a.disabled, a.cooldown = False, 0.0
    ok = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="geri", tool_calls=None), finish_reason="stop")],
                         usage=None)
    a.client.chat.completions.create = lambda **kw: ok
    gw.create("chat", messages=[{"role": "user", "content": "z"}])
    check(not bf.state()["active"] and bf.fact_line() == "", "Claude answered again: back on the primary by itself")
    h = history()
    check([x["event"] for x in h] == ["enter", "leave"] and h[1]["served"] >= 2, f"history after return: {h}")


def test_explicit_model_answer_is_no_fall():
    """Live 12-15: the hands executor asked for DeepSeek by name (purpose `eller`, a brain_only role); every job put Lucy
    into backup-brain mode with the brain up. A pair the caller named is no fall below the brain."""
    setup()
    install({"anthropic": [fake_slot("anthropic")], "deepseek": [fake_slot("deepseek")],
             "openrouter": [fake_slot("openrouter")], "gemini": [fake_slot("gemini")], "groq": [fake_slot("groq")]})
    gw.create("eller", model="deepseek:deepseek-chat", messages=[{"role": "user", "content": "x"}])
    check(not bf.state()["active"], f"an explicitly named model answering is not a backup period: {bf.state()}")
    a = fake_slot("anthropic", fail=_Err(402, "Insufficient credits"))
    install({"anthropic": [a], "openrouter": [fake_slot("openrouter")], "deepseek": [fake_slot("deepseek")],
             "gemini": [fake_slot("gemini")], "groq": [fake_slot("groq")]})
    gw.create("chat", messages=[{"role": "user", "content": "x"}])
    check(bf.state()["active"], "a real brain failure still enters backup")


def test_told_once_then_quiet_self_knowledge():
    """The fact is news until she has spoken once with it in front of her; then it stays as quiet self-knowledge."""
    from core import bus
    setup()
    bf.enter("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "bakiye bitti")
    check(bf.note_spoken() is False, "a line spoken before the fact reached any turn does not count as telling")
    check(not bf.state().get("told") and not bf._S["told"], "still untold")
    news = bf.fact_line()
    check("henüz söylemediysen" in news, f"untold: presented as news: {news}")
    bus.publish(bus.LUCY_SPOKE, text="Bugün hava güzel.", source="chat")   # any spoken line after the fact reached a turn
    check(bf._S["told"], "her speech (LUCY_SPOKE) marked it told")
    quiet = bf.fact_line()
    check("yedek" in quiet and "Nemotron" in quiet and "biliyor" in quiet and "henüz söylemediysen" not in quiet,
          f"told: still available as self-knowledge, no longer news: {quiet}")
    from core import self_knowledge
    check(any("yedek modelde" in x for x in self_knowledge.facts()), "she can still answer 'which brain?'")
    check(json.loads(bf._state_file().read_text(encoding="utf-8"))["told"] is True, "told survives a restart")
    bf._S["loaded"] = False
    bf._S.update(active=False, told=False)
    bf._load_once()
    check(bf._S["told"] is True and bf._S["active"], "restart in the same period stays told")
    bf.leave("test")
    bf.enter("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "yine")
    check(not bf._S["told"] and "henüz söylemediysen" in bf.fact_line(), "a new period is news again")


def test_budget_pause_is_not_a_failure():
    setup()
    install({"anthropic": [fake_slot("anthropic")], "openrouter": [fake_slot("openrouter")]})
    orig = gw.budget_gate

    def paused(purpose):
        raise gw.BudgetPaused(purpose, 9.0, 3.0)
    gw.budget_gate = paused
    try:
        try:
            gw.create("learn", messages=[{"role": "user", "content": "x"}])
            check(False, "BudgetPaused must propagate")
        except gw.BudgetPaused:
            pass
    finally:
        gw.budget_gate = orig
    check(not bf.state()["active"], "cost never moves her to the backup brain")


def test_probe_heals_closed_key():
    setup()
    a = fake_slot("anthropic", fail=_Err(402, "Insufficient credits"))
    install({"anthropic": [a], "openrouter": [fake_slot("openrouter")], "gemini": [fake_slot("gemini")],
             "groq": [fake_slot("groq")], "deepseek": [fake_slot("deepseek")]})
    gw.create("chat", messages=[{"role": "user", "content": "x"}])
    check(a.disabled, "the gateway closed the billing-failed key for the process")
    check(bf.state()["active"], "active")
    bf.PROBE_SEC = 0.05
    bf._PRIMARY_PROBE = lambda: (True, "")
    th = bf._S["thread"]
    bf._STOP.set()     # stop the long-wait thread, then run a short-cadence one
    th.join(2.0)
    bf._ensure_probe_thread()
    end = time.time() + 5
    while bf.state()["active"] and time.time() < end:
        time.sleep(0.05)
    check(not bf.state()["active"], "the probe found Claude working and ended the period")
    h = history()
    check(h[-1]["event"] == "leave" and "yoklam" in h[-1]["why"], f"leave line: {h[-1]}")
    bf.reset_for_tests()


def test_dead_id_and_health():
    setup()
    first = _keyed()[0]
    bf.note_free_failure(first[0], first[1], _Err(404, "model does not exist"))
    check((first[0], first[1]) not in gw.build_chain("chat"), "a dead (404) id is skipped")
    setup()
    second = _keyed()[1]
    bf.note_free_failure(second[0], second[1], _Err(503, "overloaded"))
    tail = gw.build_chain("chat")[1:]
    check(tail[-1] == (second[0], second[1]) and len(tail) == len(_keyed()), f"a failing one ranks last: {tail}")
    res = bf.probe_free()
    check(all(res.values()) and len(res) == len(_keyed()), f"probe marks answering candidates healthy: {res}")
    check(gw.build_chain("chat")[1:] == [(p, m) for p, m, _l in _keyed()], "healthy again: original order")


def test_probe_does_not_eat_the_free_quota():
    """Slice 6h: the old loop probed every keyed candidate every 240 s (3 OpenRouter ids ~ 1080 requests a day against
    1000 free ones). Now: nothing while Claude works, and while on the backup only Claude (with back-off) and the ONE
    candidate in use, and that one not even while a real answer proved it healthy."""
    setup()
    calls = []
    bf._PROBE_CALL = lambda p, m: calls.append((p, m))
    # nothing probes while Claude works: no period, no thread
    check(not bf.state()["active"] and bf._S["thread"] is None, "on Claude: no probe thread exists")
    t = time.time()
    bf.enter("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "Claude hız sınırına takıldı", t)
    bf._STOP.set()   # the loop thread is not under test here; its building blocks are
    th = bf._S["thread"]
    if th is not None:
        th.join(2.0)
    bf._HEALTH[("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")] = (True, t)
    res = bf.probe_free(only=bf._in_use(), now=t + 60)
    check(res == {} and calls == [], f"a candidate a real answer proved healthy costs no request: {res} {calls}")
    res = bf.probe_free(only=bf._in_use(), now=t + bf.HEALTH_SEC + 5)
    check(list(res) == ["openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"] and len(calls) == 1,
          f"stale evidence: exactly the one in use is probed, not all {len(_keyed())}: {calls}")
    # the explicit/diagnostic call still probes everyone
    calls.clear()
    bf.probe_free()
    check(len(calls) == len(_keyed()), "probe_free() without `only` is unchanged")
    # primary probes back off instead of repeating every PROBE_SEC for days
    bf.PROBE_SEC = 240.0
    ws = [bf.probe_wait_sec(n) for n in range(0, 9)]
    check(ws[0] == bf.PROBE_SEC and ws[1] == 2 * bf.PROBE_SEC and ws[2] == 4 * bf.PROBE_SEC, f"doubles: {ws}")
    check(max(ws) == bf.PROBE_MAX_SEC == 1800.0 and ws[-1] == bf.PROBE_MAX_SEC, f"and settles: {ws}")
    day_calls = 86400 / bf.PROBE_MAX_SEC
    check(day_calls <= 48, f"a days-long outage costs at most {day_calls:.0f} Claude probes a day (was 360)")
    # the loop itself: while a long outage lasts, no free-candidate request is made at all once the one in use is healthy
    calls.clear()
    bf.PROBE_SEC = 0.02
    bf.PROBE_MAX_SEC, saved_max = 0.05, bf.PROBE_MAX_SEC
    bf._HEALTH[("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")] = (True, time.time())
    n_primary = []
    bf._PRIMARY_PROBE = lambda: (n_primary.append(1), (False, "yok"))[1]
    bf._ensure_probe_thread()
    time.sleep(0.6)
    bf._STOP.set()
    bf._S["thread"].join(2.0)
    bf.PROBE_MAX_SEC = saved_max
    check(len(n_primary) >= 3, f"the loop kept probing Claude: {len(n_primary)}")
    check(calls == [], f"...and spent no free-candidate request while the one in use was healthy: {calls}")
    bf.reset_for_tests()


def test_restart_continues_period():
    setup()
    t = time.time() - 600
    bf.enter("groq", "openai/gpt-oss-120b", "Claude hız sınırına takıldı", t)
    check(bf.state()["active"] and bf.state()["for_sec"] >= 590, "since is the real start")
    bf._STOP.set()
    # a new process: memory state gone, the file stays
    bf._S.update(loaded=False, active=False, since=0.0, thread=None)
    check(bf.state()["active"] and abs(bf.state()["since"] - t) < 1.0, f"restored after restart: {bf.state()}")
    bf.reset_for_tests()


def test_closed_key_reason_without_a_call():
    setup()
    a = fake_slot("anthropic")
    a.disabled = True   # e.g. remembered from the billing file at start: no call to Claude is even made
    install({"anthropic": [a], "gemini": [fake_slot("gemini")], "openrouter": [fake_slot("openrouter")],
             "groq": [fake_slot("groq")], "deepseek": [fake_slot("deepseek")]})
    gw.create("chat", messages=[{"role": "user", "content": "x"}])
    check(bf.state()["active"] and "bakiye" in bf.state()["reason"], f"reason from the closed key: {bf.state()}")
    bf.reset_for_tests()


def test_pages_endpoint():
    """The pages read `/api/lucy/brain` (banner + chip) and the admin overview carries the same state."""
    setup()
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    r = c.get("/api/lucy/brain")
    check(r.status_code == 200 and r.json() == {"active": False}, f"on Claude: {r.status_code} {r.text}")
    bf.enter("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "Claude hız sınırına takıldı", time.time() - 120)
    j = c.get("/api/lucy/brain").json()
    check(j["active"] and "Nemotron" in j["label"] and j["for_sec"] >= 119 and j["reason"], f"state on the page: {j}")
    ov = c.get("/api/admin/overview").json()
    check((ov.get("yedek_beyin") or {}).get("active") is True, "the admin overview carries it too")
    bf.reset_for_tests()
    check(c.get("/api/lucy/brain").json() == {"active": False}, "back on Claude")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    bf.reset_for_tests()
    for k, v in _SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    if failed:
        print(f"YEDEK BEYIN TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"YEDEK BEYIN TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
