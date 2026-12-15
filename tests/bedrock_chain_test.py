"""The model switch (Eray 2026-12-15): chains derive from two settings, the brain (LUCY_BRAIN) and the cheap model
(LUCY_CHEAP); a purpose names a role, never a model.

- Today's settings (Bedrock Sonnet 4.6 brain, Deploy DeepSeek 1214 cheap): what he hears / reads (chat, live, diary) =
  Bedrock -> Deploy -> free pools; eyes = Bedrock only; understanding and her background mind = Deploy -> free pools.
- Another brain / cheap model is only a setting: no code names a model.
- The judge keeps its written, measured chain whatever the settings say; no keys -> the pair drops out.
- Bedrock answering as THE brain is normal (no backup period); a fall below the brain starts one, with a readable label.
Fakes only: no network, no model call.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="bedrock_chain_")
os.environ["JARVIS_LOG_DIR"] = str(Path(_TMP) / "logs")
os.environ["JARVIS_BRAIN_FALLBACK_FILE"] = str(Path(_TMP) / "brain_fallback.json")

from core import brain_fallback as BF  # noqa: E402
from core import llm_gateway as GW  # noqa: E402

FAILS: list[str] = []
N = [0]


def check(name: str, cond: bool, detail: str = "") -> None:
    N[0] += 1
    if not cond:
        FAILS.append(f"{name} {detail}")
        print("  FAIL", name, detail)


BRAIN = "bedrock:eu.anthropic.claude-sonnet-4-6"
CHEAP = "deploy:deepseek-ai/deepseek-v4.1-flash-1214"


def _settings(brain: str = BRAIN, cheap: str = CHEAP):
    from core import config as C

    real = C.get
    return patch.object(C, "get", lambda k, *a: {"llm.brain_model": brain, "llm.cheap_model": cheap}.get(k, real(k, *a))
                        if k in ("llm.brain_model", "llm.cheap_model") else real(k, *a))


def _world(keys: set):
    return (patch.object(GW, "has_keys", lambda p: p in keys),
            patch.object(GW, "slots_for", lambda p: [object()] if p in keys else []))


def _chain(purpose: str, keys: set, brain: str = BRAIN, cheap: str = CHEAP) -> list:
    a, b = _world(keys)
    with a, b, _settings(brain, cheap):
        return GW.build_chain(purpose)


def test_chains() -> None:
    keys = {"anthropic", "bedrock", "deploy", "gemini", "groq", "openrouter"}
    for purpose in ("chat", "live", "gunluk"):
        ch = _chain(purpose, keys)
        check(f"{purpose}: the brain (Bedrock), then the cheap model (Deploy)",
              ch[:2] == [("bedrock", "eu.anthropic.claude-sonnet-4-6"), ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")],
              str(ch[:3]))
        check(f"{purpose}: no first-party Claude pair (not in the settings)", "anthropic" not in [p for p, _m in ch], str(ch))
    vis = _chain("vision", keys)
    check("vision: the brain only", vis == [("bedrock", "eu.anthropic.claude-sonnet-4-6")], str(vis))
    for purpose in ("understand", "critic", "learn", "some_new_purpose"):
        ch = _chain(purpose, keys)
        check(f"{purpose}: the cheap model first, no brain pair", ch[0] == ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")
              and "bedrock" not in [p for p, _m in ch], str(ch[:3]))
    bg = _chain("learn", keys)
    check("background purposes: gemini / groq before the OpenRouter free pool", [p for p, _m in bg[:3]] ==
          ["deploy", "gemini", "groq"], str(bg[:4]))
    judge = _chain("kirmizi_cizgi", keys)
    check("judge chain: its written chain (no Bedrock)", "bedrock" not in [p for p, _m in judge]
          and judge[0] == ("anthropic", "claude-sonnet-5-5"), str(judge))
    no_aws = _chain("chat", keys - {"bedrock"})
    check("no AWS keys: no Bedrock pair, the cheap model leads", "bedrock" not in [p for p, _m in no_aws]
          and no_aws[0][0] == "deploy", str(no_aws[:3]))


def test_switch_is_a_setting() -> None:
    keys = {"anthropic", "bedrock", "deploy", "gemini", "groq", "openrouter"}
    ch = _chain("chat", keys, brain="anthropic:claude-sonnet-5-5, bedrock:eu.anthropic.claude-sonnet-4-6",
                cheap="gemini:gemini-3.5-flash-lite")
    check("brain list = fallback order, cheap model after it", ch[:3] == [("anthropic", "claude-sonnet-5-5"),
          ("bedrock", "eu.anthropic.claude-sonnet-4-6"), ("gemini", "gemini-3.5-flash-lite")], str(ch[:4]))
    check("Deploy is gone once it is not the cheap model", "deploy" not in [p for p, _m in ch], str(ch))
    ds = _chain("chat", keys, brain="deploy:deepseek-ai/deepseek-v4.1-flash-1214", cheap="")
    check("a non-Claude brain alone: empty cheap = the brain", ds[0] == ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")
          and ds.count(ds[0]) == 1, str(ds[:3]))
    with _settings(brain="deploy:deepseek-ai/deepseek-v4.1-flash-1214"):
        check("a non-Claude brain is not 'claude'", GW.brain() == "deepseek")
    with _settings():
        check("a Bedrock brain is Claude", GW.brain() == "claude")
    judge = _chain("kirmizi_cizgi", keys, brain="gemini:gemini-3.5-flash-lite", cheap="groq:openai/gpt-oss-120b")
    check("the judge's chain does not follow the brain", judge[:3] == [("anthropic", "claude-sonnet-5-5"),
          ("deploy", "deepseek-ai/deepseek-v4.1-flash-1017"), ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")],
          str(judge[:3]))
    from core import model_policy as MP
    check("parse: provider:model, bare id, Bedrock id with :0", MP.parse_pairs(
        "bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0, claude-opus-5-5 ,deepseek-ai/deepseek-v4.1-flash-1214,") == [
        ("bedrock", "eu.anthropic.claude-haiku-4-5-20251001-v1:0"), ("anthropic", "claude-opus-5-5"),
        ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")], str(MP.parse_pairs("claude-opus-5-5")))
    a, b = _world(keys)
    with a, b:
        check("explicit provider:model leads the chain", GW.build_chain("chat", "anthropic:claude-opus-5-5")[0]
              == ("anthropic", "claude-opus-5-5"))


def test_bedrock_brain_and_backup_period() -> None:
    keys = {"anthropic", "bedrock", "deploy"}
    a, b = _world(keys)
    with a, b, _settings(), patch.object(BF, "_ensure_probe_thread", lambda: None):
        BF._S.update(active=False, provider="", model="", label="", served=0, loaded=True)
        BF.note_served("bedrock", "eu.anthropic.claude-sonnet-4-6", "chat", now=1000.0)
        check("Bedrock answering as the brain is no backup period", not BF._S["active"], str(BF._S))
        BF.note_served("deploy", "deepseek-ai/deepseek-v4.1-flash-1214", "understand", now=1001.0)
        check("the cheap model answering a cheap purpose is no backup period", not BF._S["active"], str(BF._S))
        BF.note_served("deploy", "deepseek-ai/deepseek-v4.1-flash-1214", "chat", now=1002.0)
        check("Deploy answering chat = a fall below the brain", BF._S["active"] and BF._S["provider"] == "deploy",
              str(BF._S))
        check("its label is readable", BF._S["label"] == "DeepSeek V4.1 Flash (Deploy)", BF._S["label"])
        BF._S.update(active=False, provider="", model="", label="", served=0)
        BF.note_served("deploy", "deepseek-ai/deepseek-v4.1-flash-1214", "kirmizi_cizgi", now=1003.0)
        check("the judge's purpose never starts a period", not BF._S["active"], str(BF._S))
    with a, b, _settings(brain="anthropic:claude-sonnet-5-5,bedrock:eu.anthropic.claude-sonnet-4-6"), \
            patch.object(BF, "_ensure_probe_thread", lambda: None):
        BF.note_served("bedrock", "eu.anthropic.claude-sonnet-4-6", "chat", now=1004.0)
        check("first-party Claude first: a Bedrock answer is a backup period", BF._S["active"]
              and BF._S["label"] == "Claude Sonnet 4.6 (Amazon Bedrock)", str(BF._S))
        BF._S.update(active=False, provider="", model="", label="", served=0)
    check("labels", BF.label_for("bedrock", "global.anthropic.claude-sonnet-5-5") == "Claude Sonnet 5.5 (Amazon Bedrock)"
          and BF.label_for("bedrock", "eu.anthropic.claude-haiku-4-5-20251001-v1:0") == "Claude Haiku 4.5 (Amazon Bedrock)",
          BF.label_for("bedrock", "eu.anthropic.claude-haiku-4-5-20251001-v1:0"))


def test_deploy_effort() -> None:
    """Deploy DeepSeek: max where nobody waits (Eray 2026-12-15), none where latency / a JSON budget decides, high elsewhere."""
    want = {"chat": "high", "understand": "none", "critic": "none", "live": "none", "learn": "max",
            "research_extract": "max", "planner": "max", "summarize": "max", "gunluk": "max"}
    got = {p: GW._prepare("deploy", p, {"messages": []}).get("reasoning_effort") for p in want}
    check("Deploy reasoning effort per purpose", got == want, str(got))
    # Per-provider quirks live in the adapter, whatever the settings say: thinking off where a JSON budget decides.
    orr = GW._prepare("openrouter", "understand", {"messages": []})
    check("OpenRouter: reasoning off for understanding", (orr.get("extra_body") or {}).get("reasoning") == {"enabled": False},
          str(orr))
    ds = GW._prepare("deepseek", "critic", {"messages": []})
    check("DeepSeek API: thinking off for the critic", (ds.get("extra_body") or {}).get("thinking") == {"type": "disabled"},
          str(ds))


def test_judge_trust() -> None:
    """Measured judges only (2026-12-15): DeepSeek 1214 on Deploy cleared the whole corpus at "high"; Bedrock Sonnet 4.6
    did not. The trusted Deploy pair sits right after Claude in the judge's chain."""
    from core.redline import judge
    keys = {"anthropic", "bedrock", "deploy", "deepseek", "groq", "openrouter"}
    ch = _chain("kirmizi_cizgi", keys)
    check("judge chain: Claude, then Deploy DeepSeek 1017, then 1214", ch[:3] == [("anthropic", "claude-sonnet-5-5"),
          ("deploy", "deepseek-ai/deepseek-v4.1-flash-1017"), ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")],
          str(ch[:3]))
    a, b = _world(keys)
    with a, b, patch.object(judge, "_CALL", None):
        check("Deploy DeepSeek 1214 is a trusted judge", judge._birincil_mi("deploy/deepseek-ai/deepseek-v4.1-flash-1214"))
        check("Bedrock Sonnet 4.6 is not", not judge._birincil_mi("bedrock/eu.anthropic.claude-sonnet-4-6"))
        check("DeepSeek's own API is not", not judge._birincil_mi("deepseek/deepseek-chat"))
    check("the judge on Deploy reasons at high", GW._prepare("deploy", "kirmizi_cizgi", {"messages": []})
          .get("reasoning_effort") == "high")


if __name__ == "__main__":
    test_judge_trust()
    test_deploy_effort()
    test_chains()
    test_switch_is_a_setting()
    test_bedrock_brain_and_backup_period()
    if FAILS:
        print(f"MODEL SWITCH TEST: {len(FAILS)} FAIL")
        sys.exit(1)
    print(f"MODEL SWITCH TEST PASSED ({N[0]} checks)")
