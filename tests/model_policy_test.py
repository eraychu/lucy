"""6i model policy map (2026-11-29): the purpose -> model table, the group switches, the economy-mode Haiku switch for
pure spoken conversation, and the planner-stated mission difficulty. No network."""
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

logging.disable(logging.WARNING)
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="mpol_"))

# The model switch (2026-12-15): Haiku / Opus swaps act on first-party `anthropic` pairs only. To exercise them the brain AND
# the cheap model are set to first-party Sonnet here (the shipped defaults, Bedrock + Deploy, make the swaps a no-op:
# `test_swaps_are_noop_without_anthropic`).
_CLAUDE = "anthropic:claude-sonnet-5-5"
os.environ["LUCY_BRAIN"] = _CLAUDE
os.environ["LUCY_CHEAP"] = _CLAUDE

from core import model_policy as mp  # noqa: E402

S, O, H = mp.CLAUDE_SONNET, mp.CLAUDE_OPUS, mp.CLAUDE_HAIKU
FAILED: list[str] = []


def check(name: str, cond) -> None:
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILED.append(name)


def first(purpose: str):
    return mp.chain_for(purpose)[0]


class _Cfg:
    """Temporarily replace the loaded agents.json (the policy reads it through `_load_config`)."""

    def __init__(self, **over):
        self.over = over

    def __enter__(self):
        self.orig = mp._load_config
        base = dict(self.orig())
        for k, v in self.over.items():
            base[k] = v
        mp._load_config = lambda: base
        return self

    def __exit__(self, *a):
        mp._load_config = self.orig


def test_map() -> None:
    A = "anthropic"
    for p in ("understand", "kirmizi_cizgi", "critic", "observer", "summarize", "learn", "mission_planner",
              "mission_critic", "mission_recover", "mission_worker", "kendi_plani", "gunluk", "vision", "chat", "live",
              "yasam", "planner", "recovery", "research", "advisor", "research_routine", "research_extract", "ext",
              "mission_planner_deep", "mission_critic_deep"):
        check(f"{p} chain starts on Sonnet (speech paths drop to Haiku per call, not in the chain)",
              first(p) == (A, S))
    check("tanima is on Haiku (background group), Sonnet right behind it",
          mp.chain_for("tanima")[:2] == [(A, H), (A, S)])
    # One model for everything now (the brain / cheap setting): Opus only where a group or `llm.deep_model` puts it.
    check("no purpose is on Opus by default", all(first(p)[1] != O for p in (
        "mission_planner_deep", "mission_critic_deep", "research", "advisor", "recovery", "planner", "mission_planner")))
    check("the roles: brain / brain_only / cheap / written", [mp.role_of(p) for p in ("chat", "vision", "understand", "kirmizi_cizgi")]
          == ["brain", "brain_only", "cheap", "written"])
    check("mission_planner_deep has an agents entry (timeout / tokens)",
          mp.agent_settings("mission_planner_deep")["max_tokens"] >= 16000)


def test_swaps_are_noop_without_anthropic() -> None:
    """With the shipped defaults (Bedrock brain, Deploy cheap model) no chain carries a first-party Claude pair: the
    group / speech swaps change nothing."""
    saved = {k: os.environ.pop(k, None) for k in ("LUCY_BRAIN", "LUCY_CHEAP")}
    try:
        check("default brain is Bedrock", mp.brain_primary()[0] == "bedrock")
        with _Cfg(model_groups={"understand": "haiku", "learn": "opus", "deep_missions": "opus"},
                  speech_models={"chat": "haiku", "live": "haiku", "yasam": "haiku"}):
            pure = {"messages": [{"role": "user", "content": "selam"}]}
            for p in ("understand", "learn", "mission_planner_deep", "chat", "live", "yasam"):
                ch = mp.chain_for(p)
                check(f"{p}: no anthropic pair, group / speech swap is a no-op",
                      all(pr != "anthropic" for pr, _m in ch) and mp.speech_adjust(p, ch, pure) == ch)
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def test_groups() -> None:
    with _Cfg(model_groups={"understand": "haiku"}):
        check("group understand=haiku -> Haiku first, Sonnet fallback",
              mp.chain_for("understand")[:2] == [("anthropic", H), ("anthropic", S)])
    with _Cfg(model_groups={"background": "default", "learn": "haiku"}):
        check("background=default -> tanima on its written Sonnet", first("tanima") == ("anthropic", S))
        check("learn=haiku switches learn", first("learn") == ("anthropic", H))
    with _Cfg(model_groups={"deep_missions": "opus"}):
        check("deep_missions=opus puts the Opus half on Opus (Sonnet is its default now)",
              first("mission_planner_deep") == ("anthropic", O) and first("mission_critic_deep") == ("anthropic", O)
              and first("mission_planner") == ("anthropic", S))
    with _Cfg(model_groups={"understand": "haiku", "kirmizi_cizgi": "haiku"}):
        check("kirmizi_cizgi is never touched by a group", first("kirmizi_cizgi") == ("anthropic", S))


def test_speech() -> None:
    pure = {"messages": [{"role": "user", "content": "selam"}]}
    tools = {"messages": [{"role": "user", "content": "x"}], "tools": [{"type": "function"}]}
    toolround = {"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "tool_calls": [{"id": "1"}]},
                              {"role": "tool", "content": "r"}]}
    deep = {"messages": [{"role": "system", "content": "d", "_lucy_effort": "high"}, {"role": "user", "content": "x"}]}
    mid = {"messages": [{"role": "system", "content": "d", "_lucy_effort": "medium"}, {"role": "user", "content": "x"}]}
    orig_on, orig_flag = mp.economy_on, mp.economy_haiku_enabled
    HS = [("anthropic", H), ("anthropic", S)]
    try:
        mp.economy_on, mp.economy_haiku_enabled = (lambda: False), (lambda: True)
        out = mp.speech_adjust("live", mp.chain_for("live"), pure)
        # D4 (audit 2026-12-13): `live` answers Eray (status, approvals, critic rewording, narration) -> Sonnet.
        check("default: pure live is Sonnet (what she says to Eray is never Haiku)",
              out == mp.chain_for("live") and out[0] == ("anthropic", S))
        check("a missing speech_models entry defaults to Sonnet, never Haiku",
              mp.speech_setting("live") == "sonnet" and mp.SPEECH_DEFAULT == "sonnet")
        with _Cfg(speech_models={}):
            check("no speech_models at all: live stays Sonnet", mp.speech_adjust("live", mp.chain_for("live"), pure)
                  == mp.chain_for("live"))
        # Eray, live 2026-11-29 evening: Haiku chat lost the thread ("çok mal, anlamıyor") -> conversation is Sonnet.
        check("default: chat stays on Sonnet", mp.speech_adjust("chat", mp.chain_for("chat"), pure)
              == mp.chain_for("chat"))
        # Slice 6k measurement (2026-11-29): Haiku's life-loop DECISIONS diverge from Sonnet's (60% agreement vs 90%
        # self-agreement), so the life loop stays on Sonnet by default; it is still one config value away.
        check("default: yasam stays on Sonnet", mp.speech_adjust("yasam", mp.chain_for("yasam"), pure)
              == mp.chain_for("yasam"))
        c = mp.chain_for("chat")
        check("tools offered: Sonnet", mp.speech_adjust("chat", c, tools) == c)
        check("tool round in history (escalated turn): Sonnet", mp.speech_adjust("chat", c, toolround) == c)
        check("turn marked deep by understanding (effort high): Sonnet", mp.speech_adjust("chat", c, deep) == c)
        with _Cfg(speech_models={"chat": "sonnet", "live": "haiku", "yasam": "sonnet"}):
            check("medium effort mark is still conversation: Haiku (live explicitly set to haiku)",
                  mp.speech_adjust("live", mp.chain_for("live"), mid)[:2] == HS)
        for p in ("understand", "kirmizi_cizgi", "critic", "mission_worker", "mission_planner", "kendi_plani", "gunluk"):
            ch = mp.chain_for(p)
            check(f"{p} untouched by the speech switch", mp.speech_adjust(p, ch, pure) == ch)
        with _Cfg(speech_models={"chat": "sonnet", "live": "haiku", "yasam": "sonnet"}):
            check("chat put back on Sonnet: unchanged", mp.speech_adjust("chat", c, pure) == c)
            check("yasam put back on Sonnet: unchanged", mp.speech_adjust("yasam", mp.chain_for("yasam"), pure)
                  == mp.chain_for("yasam"))
            check("live stays Haiku independently", mp.speech_adjust("live", mp.chain_for("live"), pure)[:2] == HS)
            mp.economy_on = lambda: True
            check("economy on: a path put back on Sonnet goes to Haiku by itself",
                  mp.speech_adjust("yasam", mp.chain_for("yasam"), pure)[:2] == HS)
            check("economy on: conversation with Eray is never downgraded", mp.speech_adjust("chat", c, pure) == c)
        with _Cfg(speech_models={"chat": "sonnet", "live": "sonnet", "yasam": "sonnet"}):
            mp.economy_on = lambda: True
            check("economy on: live (spoken to Eray) is never downgraded either",
                  mp.speech_adjust("live", mp.chain_for("live"), pure) == mp.chain_for("live"))
            mp.economy_on = lambda: False
        with _Cfg(speech_models={"chat": "sonnet", "live": "haiku", "yasam": "sonnet"}):
            mp.economy_on = lambda: True
            check("economy on: tools still Sonnet", mp.speech_adjust("chat", c, tools) == c)
            mp.economy_haiku_enabled = lambda: False
            check("llm.economy_haiku off: the Sonnet choice stays Sonnet in economy mode",
                  mp.speech_adjust("chat", c, pure) == c)
            mp.economy_on, mp.economy_haiku_enabled = (lambda: False), (lambda: True)
        with _Cfg(speech_models={"chat": "opus"}):
            check("a path can be moved up too", mp.speech_adjust("chat", c, pure)[0] == ("anthropic", O))
        with _Cfg(speech_models={"chat": "sonnet", "live": "haiku", "yasam": "sonnet"}):
            check("speech note names Haiku", "Haiku" in mp.speech_note())
        with _Cfg(speech_models={"chat": "sonnet", "live": "sonnet", "yasam": "sonnet"}):
            check("speech note empty when nothing runs on Haiku", mp.speech_note() == "")
    finally:
        mp.economy_on, mp.economy_haiku_enabled = orig_on, orig_flag
    from core import config

    check("config key llm.economy_haiku exists, default on", config.get("llm.economy_haiku") is True)


def test_gateway_hook() -> None:
    """`create` applies the speech switch per call: which model the (fake) slot actually receives."""
    from types import SimpleNamespace

    from core import llm_gateway as gw

    got: list[str] = []

    class _Comp:
        def create(self, **kw):
            got.append(kw["model"])
            return SimpleNamespace(usage=None, model=kw["model"], choices=[])

    slot = SimpleNamespace(provider="anthropic", client=SimpleNamespace(chat=SimpleNamespace(completions=_Comp())),
                           calls=0, key_id="1", disabled=False, cooldown=0.0)
    orig = (gw.build_chain, gw._pick, gw._record, gw._prepare)
    try:
        gw.build_chain = lambda purpose, model=None: [("anthropic", S), ("deepseek", "d")]
        gw._pick = lambda prov: slot
        gw._record = lambda *a, **k: None
        gw._prepare = lambda prov, purpose, kw: dict(kw)
        with _Cfg(speech_models={"chat": "sonnet", "live": "haiku", "yasam": "sonnet"}):   # live put on Haiku on purpose
            gw.create("live", messages=[{"role": "user", "content": "selam"}])
        gw.create("live", messages=[{"role": "user", "content": "selam"}])   # shipped default: Sonnet
        gw.create("chat", messages=[{"role": "user", "content": "x"}], tools=[{"type": "function"}])
        gw.create("understand", messages=[{"role": "user", "content": "x"}])
        gw.create("chat", messages=[{"role": "user", "content": "x"}], model=S)
        gw.create("kirmizi_cizgi", messages=[{"role": "user", "content": "x"}])
        check("gateway: live Haiku only when set so (default Sonnet); tool chat, understand, explicit model, judge Sonnet",
              got == [H, S, S, S, S, S])
    finally:
        gw.build_chain, gw._pick, gw._record, gw._prepare = orig


def test_difficulty() -> None:
    from core.task_engine import planner as pl
    from core.task_engine.mission import Mission

    def plan(diff):
        return {"difficulty": diff, "understanding": "u", "chosen": {"name": "n"},
                "success_criteria": [{"kind": "file_exists", "params": {"path": "a"}, "desc": "d"}],
                "steps": [{"title": "t", "intent": "i", "checks": [{"kind": "file_exists", "params": {"path": "a"}, "desc": "d"}]}]}

    calls = {"deep": 0}

    def light(_m):
        return json.dumps(plan(state["d"]))

    def deep(_m):
        calls["deep"] += 1
        return json.dumps(plan("hard"))

    state = {"d": "routine"}
    kw = dict(env_text="e", tools_text="t")
    r = pl.make_plan("g", llm=light, deep_llm=deep, **kw)
    check("routine plan: no deep call", r.plan is not None and calls["deep"] == 0 and not r.deepened
          and r.difficulty == "routine")
    state["d"] = "hard"
    r = pl.make_plan("g", llm=light, deep_llm=deep, **kw)
    check("hard plan: one deep re-plan", calls["deep"] == 1 and r.deepened and r.difficulty == "hard")
    check("difficulty has no keyword path: a plan without the field is not hard", pl.difficulty_of({"steps": []}) == "")
    r = pl.make_plan("g", llm=light, **kw)
    check("no deep planner injected (offline): hard plan stays as is", calls["deep"] == 1 and not r.deepened)

    def bad_deep(_m):
        raise RuntimeError("down")

    r = pl.make_plan("g", llm=light, deep_llm=bad_deep, **kw)
    check("a failing deep planner keeps the valid first plan", r.plan is not None and not r.deepened)
    m = Mission(id="M1", goal="g")
    pl.apply_plan(m, plan("hard"))
    check("apply_plan records the stated difficulty on the mission", m.zorluk == "hard")
    check("the Mission round-trips with the new field", Mission.from_dict(m.to_dict()).zorluk == "hard")
    check("an old mission file without the field loads", Mission.from_dict({"id": "M2", "goal": "x"}).zorluk == "")

    from core.task_engine import critique

    seen = []
    import core.llm_gateway as gw

    orig = gw.create

    class _R:
        class choices:
            pass

    def fake_create(purpose, **kw):
        seen.append(purpose)
        raise RuntimeError("stop")

    gw.create = fake_create
    try:
        for z in ("hard", "routine", ""):
            mm = Mission(id="M3", goal="g")
            mm.zorluk = z
            critique.critic_llm(mm)
    finally:
        gw.create = orig
    check("end critic: Opus only for a hard mission", seen == ["mission_critic_deep", "mission_critic", "mission_critic"])


def test_speaking_tally() -> None:
    from core import metrics

    metrics.USAGE_PATH = Path(tempfile.mkdtemp()) / "usage.json"
    metrics._usage = None
    metrics.note_spoken_model("chat", H)
    metrics.note_spoken_model("chat", H)
    row = metrics._day()["konusma_modeli"]["chat"][H]
    check("spoken-model tally counts calls and keeps first/last time", row["n"] == 2 and row["ilk"] <= row["son"])


def main() -> int:
    for t in (test_map, test_swaps_are_noop_without_anthropic, test_groups, test_speech, test_gateway_hook, test_difficulty, test_speaking_tally):
        try:
            t()
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{t.__name__} raised {type(exc).__name__}", False)
    print(f"\n{len(FAILED)} failed" if FAILED else "\nALL OK")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
