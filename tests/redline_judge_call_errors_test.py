"""Regression: the red-line judge must not import SDKs at import time and must catch an already-loaded SDK exception
without caching; the env rollback flag restores the old eager import path."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_redline_judge_call_errors_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_DATA_ROOT"] = str(TMP)
os.environ.pop("LUCY_REDLINE_EAGER_SDK_IMPORTS", None)


def _child_env() -> dict:
    env = dict(os.environ)
    for key in list(env):
        if "_API_KEY" in key or key.startswith("AWS_"):
            env.pop(key, None)
    env["JARVIS_LOG_DIR"] = str(TMP / "child_logs")
    env["JARVIS_DATA_ROOT"] = str(TMP / "child_data")
    env.pop("LUCY_REDLINE_EAGER_SDK_IMPORTS", None)
    return env


def test_isolated_import_no_sdk() -> None:
    script = r"""
import sys

blocked = []


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"openai", "anthropic", "httpx"}:
            blocked.append(fullname)
            raise AssertionError(f"judge imported SDK: {fullname}")
        return None


sys.meta_path.insert(0, Blocker())
import core.redline.judge as J

assert not blocked, blocked
assert getattr(J, "_CALL_ERRORS", None) is None, "_CALL_ERRORS must stay lazy by default"
errs = J._call_errors()
for base in (TimeoutError, OSError, ValueError, TypeError, KeyError, LookupError, RuntimeError, AttributeError):
    assert base in errs, base
assert not any(getattr(e, "__module__", "").split(".")[0] in {"openai", "anthropic", "httpx"} for e in errs), errs
assert not blocked, blocked
print("OK")
"""
    proc = subprocess.run(
        [sys.executable, "-c", script], cwd=str(ROOT), env=_child_env(), capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    assert "OK" in proc.stdout, proc.stdout
    print("[PASS] isolated import of judge imports no SDK and keeps _CALL_ERRORS lazy")


def test_eager_env_rollback_imports_sdks_at_module_import() -> None:
    script = r"""
import builtins
import os

os.environ["LUCY_REDLINE_EAGER_SDK_IMPORTS"] = "1"
attempted = []
sdks = {"openai", "anthropic", "httpx"}
real_import = builtins.__import__


def spy(name, globals=None, locals=None, fromlist=(), level=0):
    if level == 0 and name.split(".")[0] in sdks:
        attempted.append(name)
        raise ImportError("blocked " + name)
    return real_import(name, globals, locals, fromlist, level)


builtins.__import__ = spy
import core.redline.judge as J

assert {name.split(".")[0] for name in attempted} == sdks, attempted
assert J._CALL_ERRORS is not None, "_CALL_ERRORS must be cached under the rollback flag"
assert not any(getattr(e, "__module__", "").split(".")[0] in sdks for e in J._CALL_ERRORS), J._CALL_ERRORS
print("OK")
"""
    env = _child_env()
    env["LUCY_REDLINE_EAGER_SDK_IMPORTS"] = "1"
    proc = subprocess.run(
        [sys.executable, "-c", script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    assert "OK" in proc.stdout, proc.stdout
    print("[PASS] rollback flag restores eager SDK imports at judge module import")


def test_loaded_sdk_exception_caught_and_not_cached() -> None:
    from core.redline import judge as J

    class OpenAIError(Exception):
        pass

    class AnthropicError(Exception):
        pass

    class HTTPError(Exception):
        pass

    openai = types.ModuleType("openai")
    openai.OpenAIError = OpenAIError
    anthropic = types.ModuleType("anthropic")
    anthropic.AnthropicError = AnthropicError
    httpx = types.ModuleType("httpx")
    httpx.HTTPError = HTTPError
    prev_call = J.set_call(None)
    try:
        with patch.dict(sys.modules, {"openai": openai, "anthropic": anthropic, "httpx": httpx}):
            errs = J._call_errors()
            assert OpenAIError in errs and AnthropicError in errs and HTTPError in errs, errs
            assert all(
                x in errs
                for x in (
                    TimeoutError,
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    LookupError,
                    RuntimeError,
                    AttributeError,
                )
            )
            for error_cls in (OpenAIError, AnthropicError, HTTPError):

                def raise_loaded_sdk(_messages, _timeout, cls=error_cls):
                    raise cls("already loaded sdk error")

                J.set_call(raise_loaded_sdk)
                assert J._ask([]) is None, f"{error_cls.__name__} must fail closed"
        errs_after = J._call_errors()
        assert OpenAIError not in errs_after and AnthropicError not in errs_after and HTTPError not in errs_after, (
            errs_after
        )
    finally:
        J.set_call(prev_call)
    print("[PASS] loaded SDK exceptions fail closed and the exception tuple is not cached")


def main() -> int:
    for fn in (
        test_isolated_import_no_sdk,
        test_eager_env_rollback_imports_sdks_at_module_import,
        test_loaded_sdk_exception_caught_and_not_cached,
    ):
        fn()
    print("3/3 geçti")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
