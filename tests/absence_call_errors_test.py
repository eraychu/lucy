"""Regression: absence must not import SDKs at import time, and must catch an already-loaded SDK exception without caching."""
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

TMP = Path(tempfile.mkdtemp(prefix="lucy_absence_call_errors_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_ABSENCE_FILE"] = str(TMP / "absence.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")


def test_isolated_import_no_sdk() -> None:
    script = r"""
import sys

blocked = []


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"openai", "anthropic", "httpx"}:
            blocked.append(fullname)
            raise AssertionError(f"absence imported SDK: {fullname}")
        return None


sys.meta_path.insert(0, Blocker())
import core.presence.absence as A

assert not blocked, blocked
assert not hasattr(A, "_CALL_ERRORS"), "_CALL_ERRORS must not exist on the module"
errs = A._call_errors()
for base in (TimeoutError, OSError, ValueError, TypeError, KeyError, LookupError, RuntimeError, AttributeError):
    assert base in errs, base
assert not any(getattr(e, "__module__", "").split(".")[0] in {"openai", "anthropic", "httpx"} for e in errs), errs
print("OK")
"""
    env = dict(os.environ)
    for key in list(env):
        if "_API_KEY" in key or key.startswith("AWS_"):
            env.pop(key, None)
    env["JARVIS_LOG_DIR"] = str(TMP / "child_logs")
    env["JARVIS_ABSENCE_FILE"] = str(TMP / "child_absence.json")
    proc = subprocess.run([sys.executable, "-c", script], cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    assert "OK" in proc.stdout, proc.stdout
    print("[PASS] isolated fresh import of absence imports no SDK and has no _CALL_ERRORS")


def test_loaded_sdk_exception_caught() -> None:
    from core.presence import absence as A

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
    with patch.dict(sys.modules, {"openai": openai, "anthropic": anthropic, "httpx": httpx}):
        errs = A._call_errors()
        assert OpenAIError in errs and AnthropicError in errs and HTTPError in errs, errs
        assert all(x in errs for x in (TimeoutError, OSError, ValueError, TypeError, KeyError,
                                       LookupError, RuntimeError, AttributeError))

        def raise_loaded_sdk(_items):
            raise OpenAIError("already loaded sdk error")

        batch = [{"id": "y-1", "tur": "is_sonucu", "ozet": "iş", "kanit": [], "basarili": False}]
        out = A._decide(batch, raise_loaded_sdk)
        assert len(out) == 1 and out[0]["id"] == "y-1" and out[0]["kaynak"] == "yedek", out
        assert out[0]["karar"] == "anlat", out
        print("[PASS] mocked already-loaded SDK exception is caught and falls back")
    errs_after = A._call_errors()
    assert OpenAIError not in errs_after and AnthropicError not in errs_after and HTTPError not in errs_after, errs_after
    print("[PASS] SDK exception tuple is not cached across calls")


def main() -> int:
    for fn in (test_isolated_import_no_sdk, test_loaded_sdk_exception_caught):
        fn()
    print("2/2 geçti")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
