"""Regenerate tests/fixtures/tool_defs_golden.json from the current tool definitions.

Run ONLY when a change intentionally alters the bytes of existing tool definitions (a description edit, a removed
tool). The golden guards the prompt-cache prefix: normal tool additions are appended and need no regeneration.
The merge gate (Jarvis-wt/suite.py --gate --regen-golden) runs this after a rebase so two tasks never fight over the
fixture; the regenerated diff is part of the merge and is checked in the slice review.

Usage: python tools/regen_tool_golden.py [--check]   (--check: exit 1 if the fixture would change, write nothing)
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
GOLDEN = ROOT / "tests" / "fixtures" / "tool_defs_golden.json"


def _blob(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _sha(x) -> str:
    return hashlib.sha256(_blob(x).encode("utf-8")).hexdigest()


def build() -> dict:
    import config.settings  # noqa: F401  — same import order as the test (loads .env first)
    from core import brain_tools as bt
    from core.arac import kayit  # noqa: F401  — registry auto-collect
    from core.tool_registry import REGISTRY

    bt.kur()
    defs = {"BUILTIN_TOOL_DEFINITIONS": bt.BUILTIN_TOOL_DEFINITIONS, "SEE_SCREEN_DEF": bt.SEE_SCREEN_DEF,
            "EXTRA_AUTONOMOUS_DEFS": bt.EXTRA_AUTONOMOUS_DEFS, "gorev": REGISTRY.definitions()}
    old = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
    return {"_doc": old.get("_doc", "Tool definition bytes; regenerate with tools/regen_tool_golden.py"),
            "sha256": {k: _sha(v) for k, v in defs.items()}, "defs": defs}


def main() -> int:
    new = build()
    old = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else None
    if old == json.loads(json.dumps(new, ensure_ascii=False)):
        print("golden unchanged")
        return 0
    if "--check" in sys.argv:
        print("golden would change")
        return 1
    GOLDEN.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"golden regenerated: {GOLDEN}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
