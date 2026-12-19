# Task diagnosis — Session 1 (diagnosis only)

> Status (2026-12-19): Session 2 measurement report is [task_session2.md](task_session2.md); the Session 3 handoff prompt is [session3_prompt.md](session3_prompt.md). Session 1 numbers below are preserved as early evidence.

This source-level diagnosis maps Lucy's turn, tool, recovery, and verification path against [task_baseline.md](task_baseline.md). It establishes no production timing, latency win, GUI-state correctness, or data-loss event; code, evidence, and hypotheses are separated.

## Current turn path

`jarvisModel.bat:19-24` enables autonomy, the task engine, and lean prompting (`JARVIS_OZERKLIK_ENABLED=1`, `JARVIS_TASK_ENGINE_ENABLED=1`, `JARVIS_PROMPT_LEAN=1`); code defaults are off so bare tests may exercise a different product.

For text/console turns, `mind/dialog_loop.py:428` waits up to 8 s on `anlam_box["ev"]` before control/lane handling. `core/thin_core.py:29-45` excludes disabled thin core, hints, blank text, nonmatching channels, disabled understanding, active claudetest, sleep, overhearing, open pending jobs, open/running commitments, and open `gorev` missions. Speculative voice drafting applies only to live mic turns (`prepare_voice`, `core/thin_core.py:48-58`); direct ingress (`start_direct_turn`, `core/thin_core.py:61-69`) accepts only `qt`/`http` and bypasses normal classification.

The "tool-less direct turn" hypothesis is rejected: `core/brain.py:825` forces the direct path (`anlam_box["direct"]`, no `route_info`, not `skip_critic`) onto the tool route (`COMPUTER_TASK`, `needs_tools=True`). Before the first tool turn, `_await_mcp()` (`core/brain.py:283,477-486,1148`) waits at most 8 s for background MCP readiness and then proceeds without computer tools on timeout.

The voice listener segments sound, races a delayed local fallback against cloud transcription when configured, and passes final words to dialog_loop and turn_control. Meaning (addressee, corrections, goals) can overlap a draft. The lean path shares the verdict deadline. pipeline.plan_turn combines routing and optional memory retrieval. lean_context adds a bounded previous-session digest; retrieval can miss or return stale preferences. Screen context, look_ahead and explicit see_screen/desktop tools have different freshness. A visible title or earlier frame cannot establish that a later operation succeeded. Keep the target and fresh post-action observation together. After the tool loop and conditional review, speech goes through the sentence gate and speaker. Thin defers selected learning jobs until turn completion.

Voice drafting stays non-authoritative: strict `reusable()` (`core/turn/voice_draft.py:67-87`) requires unchanged hold/event state, no applied action, addressed-to-Lucy non-clarifying/no-state-change meaning, one goal, tool lane, non-continuation/prefetch, and one valid tool call with empty content and `tool_calls` finish reason. `stream()` (`voice_draft.py:90-122`) keeps the proposal local and buffers output until the stream returns, then releases normal sentences through the gate; execution authority remains in the tool loop.

For a tool batch, `tool_call_count += len(batch)` fires at admission (`core/brain.py:1467`), before results. The approval/redline path uses `_chain.mixed_results()` (`core/brain.py:1489`); `core/turn/chain.py` preserves call/result order, runs only adjacent free reads concurrently (max 4), never crosses a write/approval/unknown effect, and halts later state-changing calls after a failed step, even a read while allowing pure reads. `HALT` covers `error`, `denied`, `blocked`, `timeout`, `unverified`, and `deferred`. The legacy path (`core/brain.py:1468-1485`) can run batches of up to 4 when redlines are off and no call needs approval, ordering untrusted-source reads before risky calls. These are real parallel/barrier mechanisms, not proof of end-to-end speed.

After tools, the effort ladder runs `core/brain.py:1500-1504`. Claim review (`brain.py:1363`) checks `tool_call_count > _pre_calls`; critic/recovery applies only to side-effect calls (`brain.py:1516-1549`), while read/see-screen/watch/read/web-search turns bypass critic. The learning gate requires non-skip-critic, at least two used tools, no cancel/ESC, all tool statuses `ok`, `_verified is not False`, and zero claim-guard corrections. The critic gate/held voice (`brain.py:1370-1377`) holds speech only for turns actually selected for review.

All wait values are ceilings, not measured durations: console 8 s, MCP 8 s, memory 4 s, settle 8 s, speak 3 s, text 4 s (`mind/dialog_loop.py:428`, `core/brain.py:283`, `core/turn/lane.py`, `core/turn/pipeline.py`). A ceiling cannot explain observed latency without paired timing.

## Evidence versus hypotheses

Evidence: the pre-live gate recorded **407 PASS, 0 FAIL, 0 TIMEOUT, 1 SKIP, 408 total** (`prelive_gate.md`), and a prior synthetic median of **5094 ms (n=3)** (`prelive_voice.md`). Tests show offline regression safety, not production latency or effect correctness; n=3 is an early signal, not a sustained latency win.

Hypotheses, not observed events:

1. **False spoken completion** may occur when completion signals derive from admitted calls or model text rather than independently observed effects. The admission-time counter (`brain.py:1467`), stale/irrelevant draft results, and critic timing make this measurable, but no false voiced completion is proven.
2. **Recovery journal rollback gap:** `core/brain_agent.py:255-301` runs recovery with `skip_critic=True`, refreshes `tid = getattr(self, "_agent_task_id", tid)` after the new answer, and rolls back `agent_journal.touched(tid)` on rejection/observer abort. If `tid` changes, rollback may target a different task's journal entries. No data loss is observed or proven; this needs instrumentation before redesign.
3. **Parallel batches hide completion order:** ordered results/statuses are surfaced, but wall-clock and side-effect timing across the batch are not attributed to individual attempts.

## Hermes comparison (pinned commit)

Reference: [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent/tree/a16b96b1cbf3d5d3e17df083e3662f199db22e34), upstream HEAD at inspection. Static comparison only. The [MIT license](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/LICENSE) and standard-library imports make the Retry-After parser a direct reuse candidate with attribution if it beats core/llm_gateway.py::_retry_after on date, header and nested error cases. Avoid adding another retry layer. No source copied.

Hermes [background review](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/background_review.py#L550-L600) can refine existing skills after reading them. Lucy saves a sequence of tool names, which lacks preconditions, target identity and success checks. Build those locally. Keep Lucy's live interruption and address checks, Turkish continuity, and action-specific evidence. These fit a shared desktop better than giving multiple workers control of one foreground window. Consider parallel workers only for isolated research or processing. Compare archived context stubs against Lucy's bounded memory using retrieval accuracy and input cost before adopting compression.

- [conversation_loop.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/conversation_loop.py#L1746-L1795) uses explicit iteration phases, assigns per-iteration `request_id = turn_id:api:call_count`, and keeps turn-scoped `RouteAttemptTally` separate from per-attempt `TurnRetryState` ([turn_retry_state.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/turn_retry_state.py#L9-L34)). [retry_utils.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/retry_utils.py#L222-L243) parses provider `Retry-After` and caps live waits.
- [tool_executor.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/tool_executor.py#L1955-L1992) executes ordered `(kind, calls)` segments with preserved result order and barrier boundaries; interrupts stop later segments with one skipped result per call, and batch finalization runs once. This is the closest analogue to Lucy's `chain.mixed_results`/`HALT` guard.
- [delegate_task_tool.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/tools/delegate_task_tool.py#L20-L42) derives schema limits from configured concurrency/depth. Defaults are flat depth 1 and max 10 concurrent children ([subagents/config.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/subagents/config.py#L19-L24)).
- [context_compressor_prune.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/agent/context_compressor_prune.py#L186-L225) deterministically prunes old tool results, protects the running turn/tail, never splits a parallel result step, and archives originals before stubbing.
- [skill_manager_tool.py](https://github.com/NousResearch/hermes-agent/blob/a16b96b1cbf3d5d3e17df083e3662f199db22e34/tools/skill_manager_tool.py#L820-L879) stages skill writes behind an approval gate (`L705-L724`), supports atomic operation batches with rollback on any failure, and captures audit-ledger before/after state inside a stable-name lock.

Adopt: explicit request/attempt identity, independent effect status, and batch barrier invariants. Adapt: Lucy keeps one local desktop, her Turkish voice/persona, redline/approval barriers, local journal, and existing `HALT` semantics; Hermes background-child behavior and card/approval staging cannot be copied unchanged.

## Independent review and decision

DeepSeek 1214 highlighted standby waits, narrow learning and repeated draft calls. Its default-off warning applies to bare starts, not the batch launcher. Gemini 4 Hydrogen correctly spotted buffering and whole-batch failure propagation. Its direct-chat prediction misses the route override. Gemini 4 Neon identified the counter and journal risks above. Reproduce a failed read followed by a skipped write and a spoken success claim, then a rejected edit A and retry edit B with a second rejection. Assert silence on unsupported claims and inspect both originals. A changed ID alone proves neither failure. Try a concurrent foreground cancellation during background recovery too.

Prioritize wrong/duplicate effects, then long chains and latency to the first useful effect. Compare draft on/off, record reuse and discard reasons, model time and cost including late work. Keep the final speech and authority checks. Test cold MCP only against requests requiring it. Change one variable per arm, alternating order with the same model. Require no false completions, no duplicate writes and no correctness loss before accepting a faster variant. Retain the old path if differences fall within run variation. Use verified successes to learn candidate procedures and retest them after UI changes. For holdouts, use a local page with duplicate labels and a delayed state change, an interrupted folder copy, and an unfamiliar table format with missing values. Verify selected row, persisted state after reload, file hashes and untouched neighbors independently.

## Ranked four-session plan

1. **Session 2 — architecture/performance first:** unified root/attempt telemetry plus independent effect verification; paired variants for pending, cold, warm, and interruptions under safety gates. This closes the attribution gap before tuning.
2. **Session 3 — recovery/skills:** resolve/test the recovery `tid` rollback invariant and journal safety; improve skill recovery and atomic, preflighted skill updates.
3. **Session 4 — real validation:** validate in the real desktop with browser GUI state and unseen holdout examples, comparing against the predeclared baseline.

## Session 2 prompt (copyable, English)

```text
Session 2 of 4 — architecture/performance first.
Read docs/TASK_DIAGNOSIS.md and docs/task_baseline.md first. Preserve Lucy's single-desktop
architecture, Turkish runtime voice/persona, local persistent state, journal, redline/approval
barriers, HALT semantics, and ADR-043/044/073 (no keyword rules, clocks, quotas, or counters
deciding her behavior). Do not use private data, real transcripts, secrets, or destructive live
actions; use synthetic or approved sanitized fixtures.

Implement:
1. Unified local telemetry keyed by root turn and per-attempt ID across console/thin-core,
   route/MCP wait, voice draft, tool batch admission, individual tool dispatch/result,
   critic/recovery, and effect completion. Record wait ceilings and actual durations separately.
   Do not expose secrets or external content as instructions.
2. Independent effect verification: after side-effect tools, verify observable desktop/browser/
   filesystem state (postconditions) rather than trusting model text or admitted call counts.
   Track intent, admitted, attempted, returned, effect-verified, interrupted/stale, and failed
   separately; stop counting admitted batch size as proof that an effect happened. Keep ordered
   results and barriers intact, and never allow duplicate side effects on retry/interrupt.
3. Paired benchmark variants using the same fixtures and predeclared checks: pending job, cold
   start, warm start, and interruptions (barge-in/ESC/cancel). Alternate order, report raw paired
   samples, medians, and tail behavior; do not claim a win from n=3 or from wait ceilings.
4. Optimize the dominant measured wait or repeated call. Compare voice draft enabled/disabled,
   reuse versus discard and cold tool readiness. Keep controls and conversational quality intact.
5. Focused regression tests for the touched modules and safety gates: approval/redline ordering,
   HALT blocking after failed writes, pure reads still allowed, stale voice drafts never voiced,
   interrupted batches produce one clear result per call and no duplicate writes, journal
   identifiers remain consistent. Capture evidence for the Session 3 rollback hypothesis without
   redesigning skills in this session.

Deliver code, focused tests, and a concise evidence report stating what was measured, what was
not, and every remaining hypothesis. Do not run the full heavy suite without coordination.
```

## Local aggregate (host only)
Read-only snapshot on 2026-12-18. Only aggregates retained. Across 383 December metrics rows, 73 nonempty message labels uniquely matched a stored user-message prefix within 120 s of the metric timestamp (local UTC+3 vs database UTC). These are candidate real turns on Dec 5, 8 and 18, biased toward persisted, identifiable messages. All 24 with recorded tools also matched exactly one voice task start by prefix and time. Historical provider mix across 73 turns was 88 Anthropic, 77 Bedrock and 10 Deploy call records. Do not compare their prices or times directly with the new isolated run.

| Historical group | n | Turn seconds median / max | Median calls | Median logged USD |
|---|---:|---:|---:|---:|
| Tools | 24 | 13.63 / 87.84 | 3.5 | 0.070 |
| No recorded tools | 49 | 3.91 / 18.42 | 1 | 0.017 |

Tool turns totaled 116 logged calls and USD 2.759. Median sum of tool durations was 2.09 s. Stage spans overlap and the timer is not microphone-to-effect. Three of 24 first attempts had explicit non-OK tool results. No independent historical end-state or reliable user intervention count exists. The other 21 cannot be scored as successful.

- Search/edit, 87.84 s and 12 calls. Search error, subsequent critic acceptance. Search alone took 11.69 s across calls.
- Background work, 86.77 s and 21 calls including 12 chat and 5 live. Two cancellations and two starts blocked. Rejection, 11.2 s recovery, then acceptance under a different ID. Whether blocks were justified remains open.
- Launch and GUI fallback, 47.62 s and 8 calls. Empty launch result and 30.01 s in desktop execution. Video/browser, 38.08 s and 6 calls, including 11.56 s search and 10.91 s browser tab.
- Across the full agent log all 13 recovery starts differed in task ID from the next recovery finish. This and the code confirm an attribution gap. They do not demonstrate lost edits.

Dec 18 voice timeline had 46 records and 40 distinct voice IDs. Keeping the last row per ID gave 16 tool-lane turns (lane does not imply tool execution). Median elapsed marks in seconds were STT 1.55, model call 4.30, first model completion 8.84, answer done 11.51. Median paired gaps were 2.78, 3.95 and 3.38 s respectively. Last gap reached 79.20 s. Median context build was 0.113 s. First audio 12.03 s and synthesis 0.562 s each had only 13 observations. Audio attribution remains uncertain. Excluding all repeated IDs still gives 11.44 s median answer completion for 13 tool-lane turns versus 5.84 s for 8 chats. These observations predate the latest changes and do not identify a single cause.
