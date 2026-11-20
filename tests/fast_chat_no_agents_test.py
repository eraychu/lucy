"""brain.ask(fast_lane=True) ağır ajan katmanlarını çağırmamalı."""
from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import brain as B
from core import brain_context as BC   # istem kurulumu (Task 0 ayrıştırması)

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def make_fake():
    j = object.__new__(B.Jarvis)
    j._agent_local = threading.local()
    j._session_min_id = 0
    j._learn_queue = queue.Queue()
    j.available_tools = []
    j.mcp_tool_names = set()
    j.tool_definitions = []
    j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
    j.tasks = SimpleNamespace(list_tasks=lambda: [])
    j._wants_job_management = lambda message: False
    j._stream_completion = lambda *a, **k: "fast cevap"
    return j


def main() -> int:
    j = make_fake()
    with patch.object(B, "get_history", return_value=[]), \
         patch.object(B, "save_message"), \
         patch.object(B, "format_memory_context", return_value=""), \
         patch.object(BC, "format_self_awareness_context", return_value=""), \
         patch.object(BC, "get_runtime_summary", return_value=""), \
         patch.object(B._mood, "tick_turn"), \
         patch.object(B._mood, "on_user_message", return_value={}), \
         patch.object(B._mood, "emotion_axes", return_value={}), \
         patch.object(B._mood, "on_lucy_reply"), \
         patch("core.emotion_sync.push"), \
         patch("core.jealousy_guard.mark_activity"), \
         patch("core.inner_monologue.note_user_activity"), \
         patch("core.repair_loop.after_user_message") as repair, \
         patch("core.agents.critic.evaluate") as critic, \
         patch("core.agents.recovery.should_retry") as recovery, \
         patch("core.agents.observer.attach") as attach, \
         patch("core.agent_events.emit") as emit:
        out = j.ask("selam canım", on_sentence=lambda s: None, fast_lane=True)

    check("cevap döndü", out == "fast cevap", str(out))
    check("repair_loop çağrıldı (gönül alma her şeritte, LLM'siz)", repair.call_count == 1)
    check("critic çağrılmadı", critic.call_count == 0)
    check("recovery çağrılmadı", recovery.call_count == 0)
    check("observer attach çağrılmadı", attach.call_count == 0)
    check("task_started yayınlanmadı", emit.call_count == 0)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAST CHAT AJAN BYPASS TESTİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
