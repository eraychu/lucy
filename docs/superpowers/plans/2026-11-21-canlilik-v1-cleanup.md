# canlilik.v1 legacy cleanup — plan (2026-11-21)

Goal: delete the flag-OFF legacy branches of `canlilik.v1` (turn-count sulking, one-time veto, fixed chat-lock
intervals, watch-comment quotas/min gaps, old jealousy 60 s scan, old initiative score path, narration timer job …),
keep the flag-ON behaviour byte-for-byte, then remove the flag (config key in `core/config.py`; env
`JARVIS_CANLILIK_V1` is read generically via `config.env_name`, so it disappears with the key) and every helper
(`initiative.canlilik_acik`, `mood._canlilik`, local `_canlilik` / `_irade_on` / `narration.live`).
Out of scope: `kirmizi_cizgi.v1` legacy paths (stay until after live test 2), `ozerklik.enabled` (G-SEC gate),
persona roaming keys (`ic_dunya.kanallar.hareket.k`, `besleme.hareket_*`, `hareket_davet`), docs/*.md and
AI_HANDOFF.md (translation in progress → changes listed in the ledger `docs-todo.md`).

Feature template: reads/writes no new authority; removes a flag; publishes no new events; risk R0 (behaviour
unchanged with the flag ON, which is the default and was live-tested in CT1); rollback = git revert of the slice.
ADR-035: no new capability; it removes the doubled code/test cost (memory note "remind-remove-legacy-paths").

## Rules for every implementer
- Treat every flag check as constant True; delete the False branch and anything reachable only from it.
- Shared helpers `initiative.canlilik_acik` and `mood._canlilik` keep their `def` in wave 1 (other groups still
  call them); wave 2 deletes them + the config key. Local wrappers are deleted by their owner.
- Delete a legacy-only symbol only if `grep -rn` (code + tests) shows no caller outside the owned files; otherwise
  report it for wave 2.
- Tests: delete flag-off twins / sections forcing `JARVIS_CANLILIK_V1=0`, drop the env helper, keep flag-on asserts.
- No new counters/quotas/intervals. No dead imports (`ruff check <files>`). Run only the owned tests.

## Pre-flight table (file-disjoint → wave 1 runs in parallel)

| Group | Model | Owned code | Owned tests |
|:---|:---|:---|:---|
| G1 floor/narration (locked core) | Opus medium | mind/turn_control.py, core/mind/voice_gate.py, core/brain_exec.py, mind/dialog_loop.py, mind/touch_reflex.py, core/narration.py, core/turn/speech.py, core/nervous_system/frontend_bridge.py, core/nervous_system/consciousness.py | bus_modules, adim3_final_fixes, artificiality |
| G2 initiative/consumers | Sonnet medium | core/mind/initiative.py, core/inner_monologue.py, core/watch_react.py, core/task_engine/voice.py, perception/attention.py, body/locomotion.py | initiative_urges, consumers_urges, agents, live_session_fixes, task_engine_engine, ct1_motion, autonomy |
| G3 mood/affect | Sonnet medium | soul/mood.py, soul/affect/grievances.py, soul/affect/snapshot.py, soul/repair_loop.py, soul/persona.py, config/persona.yaml (legacy keys only), tools/affect_sim.py | features, sulk_affect, affect_traces, jab_pacing, ukde_affect, repair_loop, character_step1, emotion_engine, understanding_a3c |
| G4 will/stance/veto/jealousy | Sonnet medium | core/mind/will.py, core/mind/gesture.py, soul/veto_gate.py, soul/jealousy_guard.py | will, veto_will, expression_stance, ct1_jealousy_relation, jealousy_affect, jealousy |

Wave 2 (sequential, after wave 1): delete shared helpers + `canlilik.v1` config key + cross-group dead symbols
reported by wave 1; final grep `canlilik\.v1|CANLILIK_V1|canlilik_acik|_canlilik` = 0 in code/tests.
Then: Opus review (high) → one fix round → `python tests/run_all.py` + `python tools/lint.py` (Haiku).
