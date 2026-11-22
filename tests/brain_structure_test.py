"""Faz 5: brain.py ayrıştırması + TurnState."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def method_sizes(path: Path, cls: str) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    c = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    return {m.name: m.end_lineno - m.lineno + 1 for m in c.body if isinstance(m, ast.FunctionDef)}


def main() -> int:
    import core.brain as b

    brain_lines = len((ROOT / "core/brain.py").read_text(encoding="utf-8").splitlines())
    check("brain.py küçüldü (< 1600 satır)", brain_lines < 1600, str(brain_lines))
    sizes = method_sizes(ROOT / "core/brain.py", "Jarvis")
    check("ask < 500 satır", sizes.get("ask", 9999) < 500, str(sizes.get("ask")))
    # Task 0 (2026-11-20): istem kurulumu ContextMixin'de, arka plan ajanı + denetim AgentLoopMixin'de.
    ctx_sizes = method_sizes(ROOT / "core/brain_context.py", "ContextMixin")
    check("istem kurulumu ayrı metot (mixin'de)", "_build_context" in ctx_sizes and "_build_context" not in sizes
          and hasattr(b.Jarvis, "_build_context"))
    agent_sizes = method_sizes(ROOT / "core/brain_agent.py", "AgentLoopMixin")
    check("arka plan ajanı + denetim mixin'de", {"run_background_task", "_verify_and_recover"} <= set(agent_sizes)
          and hasattr(b.Jarvis, "run_background_task") and hasattr(b.Jarvis, "_verify_and_recover"))
    check("araç çalıştırıcı mixin'de", "_execute_tool_inner" not in sizes and hasattr(b.Jarvis, "_execute_tool_inner"))
    for name in ("BASE_SYSTEM_PROMPT", "BUILTIN_TOOL_DEFINITIONS", "AUTONOMOUS_TOOLS", "MAX_TOOL_RESULT_CHARS",
                 "_SENTENCE_SPLIT_RE", "_is_action_tool", "_voice_short", "_parse_local_dt"):
        check(f"geriye uyum: core.brain.{name}", hasattr(b, name))

    from core.turn.state import TurnState

    t = TurnState()
    t.halt("kullanıcı araya girdi")
    check("TurnState: halt", t.halted)
    t.resume("onay")
    check("TurnState: resume", not t.halted and len(t.history) == 2 and t.history[-1][3] == "onay")
    t.clear()
    check("TurnState: aynı durum geçmişe yazılmaz", len(t.history) == 2)
    main_src = ((ROOT / "main.py").read_text(encoding="utf-8") + (ROOT / "mind/dialog_loop.py").read_text(encoding="utf-8"))
    check("main: sözlük bayrağı kalmadı", 'barge_state["halted"]' not in main_src and "TurnState()" in main_src)
    text_mode = main_src[main_src.index("def run_text_mode"):main_src.index("def run_voice_mode")]
    check("main: metin modunda last_interrupt tanımlı", "last_interrupt = [None]" in text_mode)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAZ 5 TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
