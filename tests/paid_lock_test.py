"""Paid-model lock (Eray 2026-12-15): only his own Lucy spends money; copies, benches and dev tools need LUCY_DEV_PAID=1."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:
    os.environ.pop(_k, None)

FAILS: list[str] = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def main():
    from core import data_paths, llm_gateway as G

    os.environ["DEPLOY_API_KEY"] = "fake-deploy"
    os.environ["DEEPSEEK_API_KEY"] = "fake-deepseek"
    os.environ.pop("LUCY_DEV_PAID", None)

    def built(provider, *, tests, root, real):
        with patch.object(data_paths, "under_tests", return_value=tests), \
             patch.object(data_paths, "isolated_root", return_value=Path(root) if root else None), \
             patch.object(data_paths, "real_data", return_value=real):
            return min(1, len(G._build(provider))), G.paid_allowed()   # 1 = some key built (core.router may load .env)

    check(built("deploy", tests=False, root=None, real=True) == (1, True), "Eray's Lucy builds paid keys")
    check(built("deploy", tests=False, root="C:/slot", real=True) == (0, False),
          "a copy with its own data root gets no paid key (even via main.py)")
    check(built("deepseek", tests=False, root=None, real=False) == (0, False), "a dev tool gets no paid key")
    check(built("deploy", tests=True, root="C:/slot", real=False) == (1, True), "offline tests keep their fake keys")
    os.environ["DEPLOY_API_KEY"] = "fake-deploy"
    with patch.dict(os.environ, {"LUCY_DEV_PAID": "1"}):
        check(built("deploy", tests=False, root="C:/slot", real=False) == (1, True), "LUCY_DEV_PAID=1 opens it on purpose")
    check(G.PAID_PROVIDERS >= {"anthropic", "bedrock", "deploy", "deepseek"}, "every paying provider is locked")
    os.environ["GROQ_API_KEY"] = "fake-groq"
    check(built("groq", tests=False, root="C:/slot", real=False)[0] == 1, "free providers are not affected")
    print(f"\npaid_lock_test: {'PASS' if not FAILS else 'FAIL'} ({len(FAILS)} fail)")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
