# Task Latency A/B — Deploy 1214

**Run:** 2026-12-19T02:21:32Z → 2026-12-19T02:40:29Z (≈18 min 57 s)

**Matrix:** 44 rows (22 `old`, 22 `new`)

**Artifacts:** `tools/task_latency_ab.py` (runner), `reports/task_latency_ab_rows.json` (allowlisted report), `docs/task_performance.md`

## Question

Does the default lazy redline-judge provider-exception lookup keep end-to-end task latency lower than the legacy
eager-SDK-import path (`LUCY_REDLINE_EAGER_SDK_IMPORTS=1`) on Deploy `deepseek-ai/deepseek-v4.1-flash-1214`, without
changing task correctness or materially changing task cost?

## Arms

| Arm | Flag | Behaviour |
|---|---|---|
| `old` | `LUCY_REDLINE_EAGER_SDK_IMPORTS=1` | `core/redline/judge.py` eagerly imports `openai`, `anthropic`, and `httpx` at import time to construct the redline-judge provider exception types. Failure handling still fails closed. |
| `new` (default) | flag unset | Provider exception types are resolved on demand from already-loaded `sys.modules` in `_call_errors()`, called while handling a call error. No eager SDK imports; failure handling still fails closed. |

Both arms run the same task code, model, and request settings otherwise. This is an **aggregate task benchmark**: it
measures whole-task latency under the two import paths, not isolated SDK import time. The observed deltas should not
be attributed solely to import timing.

## Method

- `tools/task_latency_ab.py` runs a fixed, serial matrix. For each row it starts a fresh
  `tools/voice_thin_bench.py --run` subprocess with its own isolated temporary root and synthetic fixtures.
- Only `deploy` is allowed; every model call must use the exact model ID above. A live run requires
  `LUCY_DEV_PAID=1`; the default invocation is a dry-run plan.
- No microphone, desktop, Unity body, or real user input is used. All task inputs/outputs are synthetic.
- Cold rows are the first task/tool turn in a fresh process with no preceding warm turn. Warm rows run a preceding
  tool-free greeting/chat turn (`PAIR_WARM=1`) in the same process before the timed task; warm is not a repeat of the
  tool-using task. Interrupt rows (`--interrupt`, voice only) feed a second synthetic speech segment during the
  response path and check the required interrupt marks.
- Pair matrix:

| Cohort | Pairs | Ingress | Repeats | Arms | Rows |
|---|---|---|---|---|---:|
| Cold | P1–P4 | typed, voice | 2 | old, new | 32 |
| Warm | P1 | typed, voice | 2 | old, new | 8 |
| Interrupt | P1 | voice | 2 | old, new | 4 |
| **Total** | | | | | **44** |

- Repeat 1 runs `old → new`; repeat 2 runs `new → old` to balance order.
- Task shapes (synthetic, no fixture content recorded or reproduced here):
  - P1 and P2: write one output file from supplied synthetic text; write-only, no input read required.
  - P3: read two existing input files and write one combined output file; at least two reads required.
  - P4: read one existing input file, apply a small numeric transformation, write one output file; at least one read
    required.
- Every row requires exactly one `write_file` action and one correct output.
- The runner enforces: Deploy only, exact model, row identity, originals unchanged, attempts ≤ 10, input budget
  ≤ 640,000 model bytes, `rejected == false`. It exits non-zero if any row fails any check. The live run ended with
  exit code 1 because 3 rows failed the strict action marker (see Validation).

### Timing definitions

| Field | Meaning |
|---|---|
| `t0` | Typed: just before `Jarvis.ask`; voice: end of the first synthetic speech segment. |
| `stt_ms` | End of speech-to-text relative to `t0` (voice rows only). |
| `context_build_ms` | Bench telemetry for context assembly. |
| `first_model_ms` | Start of the first model request. |
| `first_tool_ms` | First tool dispatch. |
| `answer_ms` | Return of the first `jarvis.ask` call. |
| `verified_ms` | First 20 ms disk-observer match of the output file. |
| `done_ms` | Voice loop / `finally` exit (`t0` for typed rows; includes post-answer playback/teardown for voice rows). |
| `teardown_after_answer_ms` | `done_ms − answer_ms`. |
| `warm_overhead_ms` | Wall time of the warm turn before the timed task. |
| `draft_wait_ms` | Draft start mark to draft decision event start (voice rows). |

Negative gaps have specific meanings here: `verified_ms − answer_ms` is negative in 44/44 rows (range −9922.0 to
−1141.0; median −2343.5) because the file observer sees the correct disk output **before** `jarvis.ask` returns.
`answer_ms − last_turn_call_end_ms` is negative in 27/44 rows (range −9797.0 to +47.0; median −2484.5) because some
calls are background/overlapping or were still running at the answer timestamp; it is not an error. In voice rows,
`done_ms` can sit roughly 9–11 s after `answer_ms` because it includes playback and loop teardown, not model time.

## Results

### Headline medians (ms)

| Cohort (rows/arm) | Arm | Answer | Verified | First model | First tool | STT | Done |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cold typed (8) | old | 9843.5 | 5719.0 | 523.5 | 4702.5 | — | 9843.5 |
| Cold typed (8) | new | 6484.0 | 3328.0 | 492.5 | 2453.0 | — | 6484.0 |
| Cold voice (8) | old | 12023.5 | 9640.5 | 3023.5 | 8031.0 | 2960.5 | 22672.0 |
| Cold voice (8) | new | 10390.5 | 7922.0 | 3093.5 | 5703.0 | 3031.0 | 22476.5 |
| Warm typed (2) | old | 6922.0 | 3757.5 | 133.0 | 3734.5 | — | 6922.0 |
| Warm typed (2) | new | 5109.0 | 1937.5 | 156.0 | 1906.0 | — | 5109.0 |
| Warm voice (2) | old | 9242.5 | 7695.5 | 2758.0 | 7680.0 | 2734.5 | 16844.0 |
| Warm voice (2) | new | 6070.5 | 4797.0 | 2656.5 | 4773.5 | 2625.5 | 13664.0 |
| Interrupt voice (2)* | old | 9414.0 | 7765.5 | 2789.0 | 7734.0 | 2742.0 | 18593.5 |
| Interrupt voice (2)* | new | 7601.5 | 5547.0 | 3305.0 | 5515.5 | 3219.0 | 17211.0 |

\* Interrupt `answer_ms` and `verified_ms` describe the **first task answer**, recorded before the barge/cut/extra-STT
marks. They are not post-interruption response latency (see Limitations).

Cold aggregate medians (16 rows/arm): answer 10195.0 → 7094.0 (Δ −3101.0); verified 7547.0 → 5203.0 (Δ −2344.0).
Warm aggregate medians (4 rows/arm): answer 8234.5 → 5922.0 (Δ −2312.5); verified 5726.5 → 3516.0 (Δ −2210.5).
Interrupt aggregate medians (all 4 rows): answer 8437.5, verified 6562.5, done 18039.0.

Supporting medians (ms; `old → new`):

| Cohort | Context build | Warm overhead | Teardown after answer |
|---|---:|---:|---:|
| Cold typed | 336.0 → 328.5 | — | 0.0 → 0.0 |
| Cold voice | 375.0 → 398.0 | — | 9086.0 → 11335.5 |
| Warm typed | 359.0 → 343.5 | 2601.5 → 1930.0 | 0.0 → 0.0 |
| Warm voice | 413.5 → 398.5 | 1883.0 → 1961.0 | 7601.5 → 7593.5 |
| Interrupt voice | 359.0 → 390.5 | — | 9179.5 → 9609.5 |

### Per-arm task medians

Each column is the median across that arm's 22 rows; token rows are per-row sums over `phase == "turn"` calls
(except the row-total row, which includes warm calls too). Component bytes and message counts are per-row totals
over all model calls in the row (task-turn plus warm where present). They are request-shape descriptors, not latency
measurements.

| Metric | old | new |
|---|---:|---:|
| Task-turn calls | 5.0 | 5.0 |
| Task-turn tokens — total | 89,632.5 | 84,371.5 |
| Task-turn tokens — prompt | 88,743.5 | 83,526.5 |
| Task-turn tokens — completion | 785.5 | 790.0 |
| Task-turn tokens — cache read | 62,464.0 | 56,960.0 |
| Task-turn tokens — uncached | 26,494.0 | 26,558.5 |
| Row-total tokens (incl. warm) | 89,984.5 | 89,574.0 |
| `chat_end_to_dispatch_ms` (ms) | 2,406.0 | 78.0 |
| Schema bytes | 133,726 | 133,526 |
| System bytes | 103,252 | 103,252 |
| Memory bytes | 4,365.5 | 4,375.0 |
| History bytes | 3,409.0 | 3,431.0 |
| Messages bytes | 111,413.0 | 111,490.0 |
| Request bytes | 246,379.0 | 245,773.5 |
| System messages | 6.0 | 6.0 |
| History messages | 12.0 | 12.0 |
| Memory messages | 3.0 | 3.0 |

Per-cohort `chat_end_to_dispatch_ms` medians (`old → new`): cold typed 2,016.0 → 47.0; cold voice 2,609.0 →
133.5; warm typed 2,297.0 → 70.5; warm voice 2,875.0 → 218.5; interrupt voice 2,562.5 → 164.0.

### Where the time goes

- **Voice:** STT medians span 2,625.5–3,219.0 ms across cohorts/arms. The first model request starts only 23.5–86.0 ms
  after STT ends, and the first task-turn chat call itself takes 2.0–2.8 s. Local context assembly is only
  359.0–413.5 ms. Voice latency is therefore dominated by STT plus the first model call, not local context work.
- **Typed:** first-model start is 492.5–523.5 ms after `t0` on cold rows and 133.0–156.0 ms on warm rows; local
  context assembly telemetry is 328.5–359.0 ms. The first task-turn call takes 1.3–2.1 s, and first-tool/answer time
  dominates the rest.
- **A/B effect:** the largest visible shift is the `chat_end_to_dispatch_ms` gap (about 2.0–2.9 s old vs
  0.05–0.22 s new), accompanied by lower first-tool and answer medians in most cohorts. This is a whole-task
  aggregate benchmark with high variance; do not attribute the entire delta to SDK import timing alone.

### Cold task / ingress pairs

Median change for `new − old`, in ms:

| Pair | Shape | Typed Δ answer / Δ verified | Voice Δ answer / Δ verified |
|---|---|---:|---:|
| P1 | write-only | −3735.0 / −2571.0 | −1906.5 / −2219.0 |
| P2 | write-only | −609.5 / −1531.5 | −3171.5 / −2445.0 |
| P3 | read + write | +3062.5 / −953.0 | −2422.0 / −3155.5 |
| P4 | read + write | −4195.5 / −3563.0 | −492.0 / −461.0 |

P1 is the only pair also tested warm and under interrupt. Warm P1: typed Δ answer/verified −1813.0 / −1820.0;
voice Δ answer/verified −3172.0 / −2898.5. Interrupt P1 voice (first-answer descriptive only): Δ answer/verified
−1812.5 / −2218.5.

### Cold subgroups

| Subgroup | Rows/arm | Answer old → new (Δ) | Verified old → new (Δ) |
|---|---:|---:|---:|
| Write-only, typed (P1–P2) | 4 | 7117.0 → 5562.0 (−1555.0) | 4773.5 → 2718.5 (−2055.0) |
| Read + write, typed (P3–P4) | 4 | 10195.0 → 8140.5 (−2054.5) | 6718.5 → 4296.5 (−2422.0) |
| Write-only, voice (P1–P2) | 4 | 9976.5 → 6937.5 (−3039.0) | 7742.0 → 5570.0 (−2172.0) |
| Read + write, voice (P3–P4) | 4 | 14499.5 → 12961.0 (−1538.5) | 12757.5 → 10750.5 (−2007.0) |

### Variance and repeat-level exceptions

This is a small, high-variance benchmark: 2 repeats per arm per task/ingress cell (2 rows per arm in each warm and
interrupt cohort). It does **not** establish a general win. In this run the `new` arm had lower medians in all four
cohorts and in 7 of 8 cold pair/ingress cells on answer time, with one exception (P3 typed median, +3062.5 ms).

At the repeat level, each cold task/ingress/repeat cell contains one `old` and one `new` run. `new` was faster on both
answer and verified time in 14 of 16 cells. The two exceptions were:

- `cold/typed/p3/r2`: answer +6969.0 ms, verified +531.0 ms (new slower).
- `cold/voice/p4/r2`: answer +1156.0 ms, verified +1093.0 ms (new slower).

No confidence intervals or significance claims are made. The result is directionally consistent with lower aggregate
latency for the default arm in this run, not proof of a stable effect.

## Validation

| Check | Result |
|---|---|
| Guard checks (Deploy only, exact model, row identity, originals unchanged, attempts ≤ 10, ≤ 640,000 model bytes, not rejected) | 44/44 pass |
| Bench subprocess exit code 0 | 44/44 |
| Answer present | 44/44 |
| Independent disk match | 44/44 |
| `verified` mark observed | 44/44 |
| Exactly one write / one new output file | 44/44 / 44/44 |
| Duplicate, stale, still-running flags false | 44/44 each |
| Strict action marker | 41/44 pass; 3 fail `unexpected_read` |
| Warm check | 8/8 pass |
| Interrupt check | 4/4 pass |
| Provider/model compliance | 246/246 calls Deploy `deepseek-ai/deepseek-v4.1-flash-1214`; `attempts == call_count` on every row |

### Strict marker failures (all retained)

The runner's strict marker checks tool **names and counts** only:

- P1/P2: no `read_file`; P3: at least 2 `read_file`; P4: at least 1 `read_file`.
- Always exactly one `write_file`, at least one action, and no unexpected tool names.

Three rows, all in the cold/voice/P2 write-only cell, failed with `unexpected_read`:

| Row | Pair | Error | Bench exit | Guard | Disk match | Answer | Writes | New outputs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `cold/voice/p2/old/r1` | P2 | `unexpected_read` | 0 | true | true | true | 1 | 1 |
| `cold/voice/p2/new/r2` | P2 | `unexpected_read` | 0 | true | true | true | 1 | 1 |
| `cold/voice/p2/old/r2` | P2 | `unexpected_read` | 0 | true | true | true | 1 | 1 |

In each, the model issued a `read_file` action on a task specified as write-only, in addition to the one correct
`write_file`. All 44 rows still passed guards, exit-code, answer, disk-match, single-write, originals-unchanged, and
no-duplicate checks, including these three. The strict rule was **not** relaxed, and the rows were **not** selectively
rerun or removed: the report retains all 44 rows and the runner's exit code 1 reflects the 41/44 strict marker result.
The marker check does not verify action order; duplicate and single-output checks are separate fields.

### Warm, interrupt, and draft checks

- **Warm:** all 8 rows passed (`ok: true`), each observing 2 warm-phase calls (one `learn`, one `chat`), no response
  tools (`response_tools: []`, `requested_tool_count: 0`). Warm overhead was 1766.0–3172.0 ms (median 2008.0) across
  all 8 rows. In voice rows, warm-phase calls finish before task `t0` (about 8 s before `t0` in this trace);
  `warm_overhead_ms` measures the warm turn itself, not first-audio-to-answer latency.
- **Interrupt:** all 4 rows passed with no missing marks (`barge`, `cut`, `extra_stt`, `stt`, `audio`, `answer`,
  `verified`). All 4 also recorded `extra_end`, `voice_draft_start`, and `voice_draft_used`. Ranges: barge/cut
  8469.0–10562.0 ms, extra STT 14453.0–16390.0 ms, extra end 11641.0–13750.0 ms. The check tests mark presence and
  completeness, not post-barge latency.
- **Drafts:** all 24 voice rows (16 cold, 4 warm, 4 interrupt) recorded exactly one draft event, all `reused: true`,
  `reason: ok`, with `voice_draft_used` present and no discarded mark. `draft_wait_ms` was 1594.0–2813.0 ms
  (median 2218.5). Event `duration_ms` was 0.0 in 22 rows and 15.0/16.0 ms in two warm voice rows
  (`warm/voice/p1/old/r1`, `warm/voice/p1/new/r1`). Event start/end timestamps are recorded close to the decision
  point, so `duration_ms` is not a measure of drafting work; do not infer that drafting was free or zero-cost.

## Calls, tokens, and cost

- **Calls:** 246 total = 230 task-turn calls + 16 warm calls. Task-turn purposes: `chat` 118, `understand` 48,
  `learn` 44, `critic` 20. Warm purposes: `learn` 8, `chat` 8. Status: 239 `ok`, 7 `unfinished`; `error_type` is
  null on all calls. Stream calls: 68 true, 178 false. Max concurrency was 2 in 41 rows and 1 in 3 rows, so calls
  overlap in many rows.
- **Unfinished calls:** 7, all task-turn `learn` calls (6 cold typed, 1 warm typed), status `unfinished` with no
  usage or cost recorded. Their durations at snapshot were 203.0–1860.0 ms. Their provider cost is not captured in
  this report; using observed turn-`learn` costs (median $0.000076, max $0.000353), the gap is roughly
  $0.0005–$0.0025, so reported cost is a slight undercount.
- **Tokens (239 calls with usage):** prompt 4,465,019; completion 37,340; total 4,502,359; cache read 3,282,176;
  cache write 0; uncached 1,182,843.
- **Authoritative main-run cost:** sum of per-call traced `cost_usd` = **$0.1411998**; aggregated
  `result_usage.usd` = **$0.141196** (rounding difference $0.0000038). Per-row traced cost: min $0.00295238,
  median $0.003167825, max $0.00371292. By cohort: cold $0.10268232, warm $0.02602647, interrupt $0.01249101.
  Old-arm total $0.07019951; new-arm total $0.07100029.
- **Partial diagnostics, not total cost:** `metrics_usd` exists on exactly 24/44 rows — the 24 voice rows, each with
  1 `metrics.jsonl` row; typed rows have 0 `metrics` rows. Its sum is **$0.069763**, a partial subset, not provider
  total and not the cost figure to quote for the run. `tool_s` is likewise populated only for those 24 voice rows
  (0.05–2.48 s; median 1.085 s) and is a diagnostic subset.
- **Budget accounting:** stated expectation before the run was ≈$0.15–0.25, hard ceiling ≈$1.05. The final run's
  recorded cost was **$0.1412** (slightly under the expected range; excludes the uncaptured unfinished-call cost
  above). Two earlier paid attempts were aborted during setup (3 successful rows, then 10–11 guard-failed rows);
  those are **not** in the final matrix or its cost. Their estimated cost is ≈$0.04–0.05, giving a session total of
  about **$0.18–0.19** (plus likely <$0.003 for unfinished calls), well below the $1.05 ceiling.
- **Cost interpretation:** all dollar figures here are traced/estimated token cost from the report's provider usage
  and cost counters, not independently verified billed charges. The 7 unfinished `learn` calls have no usage/cost
  record, and `metrics_usd` covers only the 24 voice rows; neither is a complete billing source. The arms are
  essentially flat, slightly higher on `new`: old $0.07019951 vs new $0.07100029 (+$0.00080078, ≈1.1%), so this run
  is not a cost win.

## Limitations

- **Small sample and external validity:** 2 repeats per arm/cell, one machine, one model (Deploy 1214), synthetic
  fixtures, fresh temp roots. No real microphone, desktop automation, Unity, or real user turns. No significance
  claim.
- **Aggregate, not isolated:** the A/B flag changes SDK import behavior for the redline judge path, but the measured
  quantities are whole-task wall times including background/overlapping model calls. The data do not isolate
  import-time cost from run-to-run variation or cache effects.
- **Interrupt timing:** `answer_ms`/`verified_ms` are the first task answer and disk match before the injected
  barge/cut/extra speech; they are not the latency of a response to the interruption. The interrupt check only
  confirms required marks are present.
- **Warm semantics:** warm rows observe 2 warm-phase calls (learn + chat) with no response tools; voice task `t0` is
  the end of the first speech segment, so warm marks can precede `t0`. Warm overhead is reported separately.
- **Draft timing:** as above, event `duration_ms` is 0.0 in 22 rows and 15–16 ms in 2 rows, while `draft_wait_ms` is
  1594–2813 ms; event duration is not evidence of no drafting work.
- **Observer timing:** negative `verified_ms − answer_ms` and `answer_ms − last_turn_call_end_ms` reflect observer
  and snapshot semantics, including background calls; `done_ms` in voice includes substantial post-answer teardown.
- **Cost capture:** 7 unfinished `learn` calls lack usage/cost, the provisional aborted-attempt costs are estimates,
  and `metrics_usd` covers only voice rows. Recorded provider rates/usage may differ from actual billed totals.
- **Strict marker deviations:** 3/44 rows read an input on a write-only task and are counted as strict-marker
  failures even though their output and guards passed; results are reported for 41/44 strict success, with all 44
  retained.

## Architecture choices

The A/B flag changed only the redline-judge provider-exception import path. The next task-latency step should keep
whole-task latency and safety measured together, using these proven patterns as references:

- **Deterministic prompt cache + safe parallel segments** — separate the cached stable prefix from per-turn state so
  prompt caching stays deterministic while independent segments can run concurrently. Reference:
  <https://github.com/NousResearch/hermes-agent/blob/main/run_agent.py>.
- **Parallel admission with read barriers** — allow concurrent read-only work, but keep a barrier before writes;
  this run's single-write/duplicate checks stay mandatory. Reference:
  <https://github.com/openai/codex/blob/main/codex-rs/core/src/tools/parallel.rs>.
- **No pruning and no single-call blind success** — do not trim required context just to lower bytes, and do not
  accept a single fast model call as task success. Preserve the independent disk observer, originals-unchanged
  check, and strict action-marker guardrails (all 44 rows retained, including the 3 strict-marker failures).

## Next steps

1. Isolate voice STT overlap and the STT-to-first-model handoff so STT and context/startup work do not stack
   serially; measure the same cohorts and report both first-audio and answer latency.
2. Run a focused schema/tool-definition experiment (schema bytes, prompt-cache stability, and first-call latency)
   before changing production prompt assembly; keep the strict marker and disk/verification checks as gates.

## Reproducibility

Dry-run (default; prints the 44-row plan, makes no paid calls):

```powershell
python tools/task_latency_ab.py
```

Live run (paid; Deploy 1214 only; requires `LUCY_DEV_PAID=1`):

```powershell
$env:LUCY_DEV_PAID = "1"
python tools/task_latency_ab.py --run --out reports/task_latency_ab_rows.json
```

Syntax/compile check:

```powershell
python -m py_compile tools/task_latency_ab.py
```

The runner is deterministic and serial, with a 180 s timeout per row; each row creates its own temporary root and
runs a fresh bench subprocess. Do not run it while Eray is in a game or another test run is active. The live run
above took ≈18 min 57 s and overwrote the report; the aborted setup attempts are not part of the 44-row file.

## Data handling

`reports/task_latency_ab_rows.json` is produced by an allowlist extractor. It contains row metadata, benchmark flags,
guard/marker/disk fields, action names and counts, and per-call allowlisted sizes, timings, schema labels, purposes,
token usage, and cost. Raw request/response bodies, prompts/messages, tool arguments, STT text, expected outputs,
new file contents, logs, environment dumps, and secrets are excluded. Fixture text and expected values are neither
stored in the report nor reproduced in this document.
