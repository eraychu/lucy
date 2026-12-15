"""Claude on Amazon Bedrock in her chains (Eray 2026-12-15: his Anthropic credit is empty, AWS and Deploy have credit).

- What he hears / reads (chat, live, diary, eyes): first-party Claude -> Bedrock Claude -> Deploy DeepSeek -> free pools.
- Understanding and her background mind: no Bedrock (Deploy first; cheap and fast).
- The judge's chain is never reshaped; no AWS keys -> no Bedrock pair anywhere.
- A Bedrock answer for a Claude-first purpose updates her backup-brain fact with a readable label.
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


def _world(keys: set):
    return (patch.object(GW, "brain", lambda: "claude"),
            patch.object(GW, "has_keys", lambda p: p in keys),
            patch.object(GW, "slots_for", lambda p: [object()] if p in keys else []))


def _chain(purpose: str, keys: set) -> list:
    a, b, c = _world(keys)
    with a, b, c:
        return GW.build_chain(purpose)


def test_chains() -> None:
    keys = {"anthropic", "bedrock", "deploy", "gemini", "groq", "openrouter"}
    for purpose in ("chat", "live", "gunluk"):
        ch = _chain(purpose, keys)
        check(f"{purpose}: Claude, then Bedrock Claude, then Deploy",
              [p for p, _m in ch[:3]] == ["anthropic", "bedrock", "deploy"], str(ch[:3]))
        check(f"{purpose}: the Bedrock model is the configured one", ch[1][1] == GW.model_policy_default_bedrock()
              if hasattr(GW, "model_policy_default_bedrock") else ch[1][1].startswith(("eu.", "global.", "us.", "anthropic.")),
              ch[1][1])
    vis = _chain("vision", keys)
    check("vision: a Claude-only chain gets the Bedrock Claude after it", [p for p, _m in vis] == ["anthropic", "bedrock"],
          str(vis))
    for purpose in ("understand", "critic", "learn"):
        ch = _chain(purpose, keys)
        check(f"{purpose}: no Bedrock, Deploy right after Claude", "bedrock" not in [p for p, _m in ch]
              and ch[1][0] == "deploy", str(ch[:3]))
    judge = _chain("kirmizi_cizgi", keys)
    check("judge chain untouched (no Bedrock)", "bedrock" not in [p for p, _m in judge], str(judge))
    no_aws = _chain("chat", keys - {"bedrock"})
    check("no AWS keys: no Bedrock pair", "bedrock" not in [p for p, _m in no_aws] and no_aws[1][0] == "deploy",
          str(no_aws[:3]))


def test_bedrock_answer_updates_the_backup_fact() -> None:
    keys = {"anthropic", "bedrock", "deploy"}
    a, b, c = _world(keys)
    with a, b, c, patch.object(BF, "_ensure_probe_thread", lambda: None):
        BF._S.update(active=False, provider="", model="", label="", served=0, loaded=True)
        BF.note_served("bedrock", "eu.anthropic.claude-sonnet-4-6", "chat", now=1000.0)
        check("a Bedrock answer for chat starts a backup period on it", BF._S["active"]
              and BF._S["provider"] == "bedrock", str(BF._S))
        check("its label is readable", BF._S["label"] == "Claude Sonnet 4.6 (Amazon Bedrock)", BF._S["label"])
        BF.note_served("deploy", "deepseek-ai/deepseek-v4.1-flash-1214", "chat", now=1001.0)
        check("a later Deploy answer switches the fact to it", BF._S["provider"] == "deploy", str(BF._S))
        BF._S.update(active=False, provider="", model="", label="", served=0)
        BF.note_served("bedrock", "eu.anthropic.claude-sonnet-4-6", "kirmizi_cizgi", now=1002.0)
        check("the judge's purpose never starts a period", not BF._S["active"], str(BF._S))
    check("labels", BF.label_for("bedrock", "global.anthropic.claude-sonnet-5-5") == "Claude Sonnet 5.5 (Amazon Bedrock)"
          and BF.label_for("bedrock", "eu.anthropic.claude-haiku-4-5-20251001-v1:0") == "Claude Haiku 4.5 (Amazon Bedrock)",
          BF.label_for("bedrock", "eu.anthropic.claude-haiku-4-5-20251001-v1:0"))


def test_deploy_effort() -> None:
    """Deploy DeepSeek: max where nobody waits (Eray 2026-12-15), none where latency / a JSON budget decides, high elsewhere."""
    want = {"chat": "high", "understand": "none", "critic": "none", "live": "none", "learn": "max",
            "research_extract": "max", "planner": "max", "summarize": "max", "gunluk": "max"}
    got = {p: GW._prepare("deploy", p, {"messages": []}).get("reasoning_effort") for p in want}
    check("Deploy reasoning effort per purpose", got == want, str(got))


def test_judge_trust() -> None:
    """Measured judges only (2026-12-15): DeepSeek 1214 on Deploy cleared the whole corpus at "high"; Bedrock Sonnet 4.6
    did not. The trusted Deploy pair sits right after Claude in the judge's chain."""
    from core.redline import judge
    keys = {"anthropic", "bedrock", "deploy", "deepseek", "groq", "openrouter"}
    ch = _chain("kirmizi_cizgi", keys)
    check("judge chain: Claude, then Deploy DeepSeek 1214", ch[:2] == [("anthropic", "claude-sonnet-5-5"),
          ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")], str(ch[:3]))
    a, b, c = _world(keys)
    with a, b, c, patch.object(judge, "_CALL", None):
        check("Deploy DeepSeek 1214 is a trusted judge", judge._birincil_mi("deploy/deepseek-ai/deepseek-v4.1-flash-1214"))
        check("Bedrock Sonnet 4.6 is not", not judge._birincil_mi("bedrock/eu.anthropic.claude-sonnet-4-6"))
        check("DeepSeek's own API is not", not judge._birincil_mi("deepseek/deepseek-chat"))
    check("the judge on Deploy reasons at high", GW._prepare("deploy", "kirmizi_cizgi", {"messages": []})
          .get("reasoning_effort") == "high")


if __name__ == "__main__":
    test_judge_trust()
    test_deploy_effort()
    test_chains()
    test_bedrock_answer_updates_the_backup_fact()
    if FAILS:
        print(f"BEDROCK CHAIN TEST: {len(FAILS)} FAIL")
        sys.exit(1)
    print(f"BEDROCK CHAIN TEST PASSED ({N[0]} checks)")
