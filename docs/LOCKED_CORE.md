# Locked core (Eray 2026-11-18, ADR-038)

Moved verbatim from AI_HANDOFF.md §5 on 2026-12-14.

Locks are not "forbidden", they are **touch rules**: prove behaviour before and after. They guard hand-tuned feel
and tested contracts, not the design itself — replacing a whole group with something better (e.g. the Unity body for
group A, a thin core for group C) is welcome when the bet calls for it; the proof rule still applies.

| Group | Files | What it protects | Touch rule |
|:---|:---|:---|:---|
| **A — fine-tuned, no automated tests** | `frontend/js/vrm/springBoneTuner.js`, `springColliders.js`, `heldPhysics.js`, `physicsStates.js`, `gazeController.js`, `movementController.js`; `placeCamera()` inside `frontend/js/avatar.js` | Hand-tuned feel: hair/skirt physics, held sway, gaze, framing | Only when vision requires it; **live visual check** before and after change; working behavior is not broken |
| **B — behavioral contract, tested** | `core/posture/*`, `core/mind/voice_gate.py`, `core/mind/repeat_guard.py`, `body/ledge.py` (`_tick_sitting`), `body/locomotion.py` (`_pump_moves`), `body/pet_windows.py`, `body/pet_physics.py`, `mind/dialog_loop.py` `run_voice_mode` barge-in | Single posture authority, artificiality/repeat rule, ledge tracking, walking across monitors, barge-in | Untouched without **full test run green** + relevant **live check item** written to handoff |
| **C — frequently changing, well-tested** | `core/brain.py`, `core/brain_*.py` | Brain flow | **Full test run green**; 1600-line guardrail is a trigger for planned extraction (moving to TurnPipeline), not a reason for a workaround |

(Old Phase 1 paths replaced: `core/pet_windows.py` → `body/pet_windows.py`, `core/pet_physics.py` → `body/pet_physics.py`, `run_jarvis3d.py _pump_moves/_tick_sitting` → `body/locomotion.py` / `body/ledge.py`, `main.py run_voice_mode` → `mind/dialog_loop.py`.)

(2026-11-20, ADR-048 Task 0a: `mind/turn_control.py`, `mind/bg_events.py`, and `mind/console_io.py`, extracted from `mind/dialog_loop.py`, follow rule B until Eray officially adds them to the list. Group C covers `core/brain_context.py` and `core/brain_agent.py` via `core/brain_*.py`.)
