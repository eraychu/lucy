"""A mission's GUI hands (12-16 long jobs): the same `ekranda_yap` Eray's live turn uses, inside a mission step.

Why: a long job ("open Blender and build this until I'm back", a job across Google and his apps) runs as a mission so it
survives a restart and is judged by evidence; its window work must be done by the same hands as a live turn.

- The worker sees `ekranda_yap` (the executor's own declaration) next to its other tools. A call runs the lean hands
  first, then the full executor: the same code as the live turn (`core/hands/executor.Executor`).
- Every driver call inside goes through the ENGINE's gate (`step_runner.execute_tool`: one red_line decision per call,
  resources, audit), never the live turn's gate: the hands' `brain` is a small adapter over the mission context. The
  `ekranda_yap` call itself is a container and passes no gate of its own (same as the live turn, `Turn.run`).
- Long mode: no 30-call / 300 s cap. The step's loop fuse (same call, same result) and the hands' stall rule end a
  stuck job; the mission's progress judge ends a fruitless step. Model calls go through `model_wait` (an outage waits).
- Success of a GUI step is not the hands' word: the step's `ekranda` check (`screen_judge`) looks at the window.
"""
from __future__ import annotations

from typing import Any, Callable

NAME = "ekranda_yap"
HAZIR_DEGIL = ("YAPILMADI — ekran ellerim (Cua Driver) şu an hazır değil; pencerede hiçbir şey yapılmadı. Bu adımı "
               "başka bir yolla (komut, dosya, tarayıcı aracı) yapabiliyorsan öyle yap; yapamıyorsan özetinde söyle.")


def _swallowed() -> None:
    from core.jarvis_log import swallowed

    swallowed()


def enabled() -> bool:
    """The hands are offered to a mission when her GUI hand is the executor on the Cua Driver backend (setting only;
    whether the driver is alive is checked at call time)."""
    try:
        from core.hands import computer_tool, cua

        return bool(computer_tool._executor_on()) and cua.backend() == "cua"
    except Exception:  # noqa: BLE001 - no hands module / config: no GUI tool in missions
        _swallowed()
        return False


def declaration() -> dict | None:
    if not enabled():
        return None
    try:
        from core.hands import executor

        return executor.declaration()
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


class _Beyin:
    """What `Turn` / `Executor` read from their `brain`, over a mission context: the tool list (for the shell), the
    stop event, the job id, and `_execute_tool` = the engine's gate + raw dispatch."""

    def __init__(self, ctx: Any, external: Callable[[str, dict], str] | None, tool_definitions: list | None):
        self._ctx = ctx
        self._external = external
        self.tool_definitions = list(tool_definitions or [])
        self.mcp_tool_names: tuple = ()
        self._turn_cancel = ctx.cancel_event
        self._agent_task_id = str(getattr(ctx.mission, "id", "") or "")

    def _execute_tool(self, name: str, args: dict, question: str = "", on_approval=None) -> str:
        from core.task_engine import step_runner

        return step_runner.execute_tool(str(name), dict(args or {}), self._ctx, self._external)


def _driver_ready() -> bool:
    try:
        from core.hands import cua

        return bool(cua.available())
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def run(ctx: Any, args: dict, *, external: Callable[[str, dict], str] | None = None,
        tool_definitions: list | None = None, fuse=None) -> str:
    """One `ekranda_yap` call of a mission step (long mode, outage-waiting model calls)."""
    if not enabled() or not _driver_ready():
        return HAZIR_DEGIL
    from core.hands import computer_tool, executor
    from core.task_engine import model_wait

    prev = computer_tool.current()
    turn = computer_tool.start_turn(_Beyin(ctx, external, tool_definitions), True)
    try:
        # create_eller: after a long model outage the retry carries a note that the screen may have changed.
        ex = executor.Executor(turn, create=model_wait.create_eller, uzun=True)
        return str(ex.run(args if isinstance(args, dict) else {}, fuse))
    finally:
        try:
            turn.close()        # no mouse button stays down; the pointer goes back if Eray did not touch it
        except Exception:  # noqa: BLE001 - the job's report stands
            _swallowed()
        computer_tool._TL.turn = prev
