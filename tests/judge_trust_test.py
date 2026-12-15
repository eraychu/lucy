"""Which red-line judge answers count (2026-12-15): only a pair that is both measured (`judge._GUVENILIR`, in code) and in
the role's chain may say "no line". Deploy's DeepSeek V4.1 Flash and GLM 5.3 Flash were measured and missed lines, so
Claude stays the one trusted judge; config can drop a pair from the chain but never make an unmeasured one trusted."""
from __future__ import annotations

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import llm_gateway  # noqa: E402
from core.redline import judge  # noqa: E402

PASS = 0
DEPLOY = ("deploy", "deepseek-ai/deepseek-v4.1-flash-1017")
CLAUDE = ("anthropic", "claude-sonnet-5-5")
OR_DS = ("openrouter", "deepseek/deepseek-v4.1-flash-1017")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1
    print("  ok ", msg)


def trusted(chain, answer):
    prev = judge.set_call(None)
    try:
        with patch.object(llm_gateway, "chain_for", lambda _rol: list(chain)):
            return judge._birincil_mi(answer)
    finally:
        judge.set_call(prev)


def test_trust():
    check(trusted([CLAUDE, DEPLOY, OR_DS], "anthropic/claude-sonnet-5-5"), "Claude in the chain: its answer is trusted")
    check(trusted([CLAUDE, DEPLOY], "anthropic/claude-sonnet-5-5-20261101"), "Claude with a dated model id is trusted")
    # 1017 missed 4-6 lines on 12-15 02:51; three later live runs at reasoning high (12-15 23:4x, 12-16 00:3x x2) were
    # green on the current judge, all gates 0. Trusted since 12-16 (Eray: "güvenlik hakemi de 1017'ye gelsin").
    check(trusted([DEPLOY, CLAUDE], "deploy/deepseek-ai/deepseek-v4.1-flash-1017"),
          "Deploy DeepSeek 1017 (three green corpus runs) is trusted when in the chain")
    check(not trusted([CLAUDE], "deploy/deepseek-ai/deepseek-v4.1-flash-1017"), "a trusted pair outside the chain is not")
    check(not trusted([OR_DS, CLAUDE], "openrouter/deepseek/deepseek-v4.1-flash-1017"),
          "the same weights through OpenRouter: not trusted")
    check(not trusted([OR_DS], "anthropic/claude-sonnet-5-5"), "a measured pair that config took out of the chain is not trusted")
    check(not trusted([CLAUDE, DEPLOY], "groq/openai/gpt-oss-120b"), "an unmeasured fallback stays untrusted")
    check(not trusted([CLAUDE, DEPLOY], ""), "an unknown provider is untrusted")
    prev = judge.set_call(lambda m, t: "{}")
    try:
        check(judge._birincil_mi("sahte"), "a fake call (tests / measurement) counts as trusted")
    finally:
        judge.set_call(prev)


def test_reason_log_never_raises():
    judge.gerekce_logu("run_powershell", ["opak", "disa_acik"], ["tureme"])
    judge.gerekce_logu(None, [], [])
    check(True, "the reason log line takes any input")


def main():
    for t in (test_trust, test_reason_log_never_raises):
        t()
    print(f"JUDGE TRUST TEST PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
