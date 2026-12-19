# Deploy 1214 paired repeat — 2026-12-19

Repeat of the 44-row paired synthetic task benchmark (`old` vs `new`) on the existing runner. The repeat reproduces the earlier direction: `new` is faster on answer, verified, and first-tool latency; the remaining strict failure is again the voice P2 unexpected read on the `old` arm.

## Arms and SDK flags

Only the eager/lazy SDK import flag differs between the two arms; the synthetic `PAIR_*` environment flags are shared pair/ingress settings, not SDK flags.

| Arm | `LUCY_REDLINE_EAGER_SDK_IMPORTS` | SDK import path |
|---|---|---|
| `old` | `1` (set) | Eager legacy path: importing `core/redline/judge.py` imports `openai`, `anthropic`, and `httpx` at import time to construct redline-judge provider exception types. |
| `new` | unset (default) | Lazy path: provider exception types are resolved on demand from already-loaded `sys.modules` in `_call_errors()` while handling a call error; no eager SDK imports. |

Both arms still fail closed on provider errors. The aggregate task benchmark measures whole-task latency under the two import paths, not isolated SDK import time; observed task-latency deltas should not be attributed solely to import timing.

## Run metadata

- Runner: `python tools/task_latency_ab.py --run --out reports/task_latency_repeat_dec19.json`
- Environment: `LUCY_DEV_PAID=1`, `JARVIS_ALLOWED_PROVIDERS=deploy`; only Deploy was called.
- Window: `2026-12-19T03:22:06Z` to `2026-12-19T03:41:52Z` (~19m46s), 44 rows, timeout 180s/row.
- Model: `deploy:deepseek-ai/deepseek-v4.1-flash-1214` for 244/244 calls. No other provider or model appears.
- Result: `AB_DONE rows=44 ok=43`; runner exit code 1 because row 16 failed its strict marker check.
- Artifacts: `reports/task_latency_repeat_dec19.json` (this run), `docs/task_repeat_dec19.md` (this note). Prior run: `reports/task_latency_ab_rows.json`, `docs/task_performance.md`.
- Method: fresh isolated synthetic subprocess per row; balanced old/new order; 22 rows per arm. Cold = P1–P4 typed/voice (8 rows per channel per arm), warm = P1 typed/voice (2 rows per arm), interrupt = P1 voice (2 rows per arm). All rows stayed on the synthetic task allowlist.

## Medians by cohort (ms)

`n` is rows per arm; `ok` is strict success. `first_tool` is the time to the first tool call; `done` is the full row duration. Typed rows have no STT metric.

| Cohort | Arm | n/ok | Answer | Verified | First tool | STT | Done |
|---|---|---:|---:|---:|---:|---:|---:|
| cold/typed | old | 8/8 | 9172.5 | 6320.5 | 5133.0 | — | 9172.5 |
| cold/typed | new | 8/8 | 6609.5 | 3680.0 | 2515.5 | — | 6609.5 |
| cold/voice | old | 8/7 | 12601.5 | 10453.0 | 8585.5 | 3093.5 | 22679.5 |
| cold/voice | new | 8/8 | 11274.0 | 9703.5 | 6446.0 | 3524.0 | 23234.5 |
| warm/typed | old | 2/2 | 7672.0 | 4117.0 | 4086.0 | — | 7672.0 |
| warm/typed | new | 2/2 | 5031.5 | 1852.0 | 1820.0 | — | 5031.5 |
| warm/voice | old | 2/2 | 10773.5 | 8828.0 | 8797.0 | 3289.0 | 18383.0 |
| warm/voice | new | 2/2 | 7210.5 | 5632.5 | 5601.5 | 3101.5 | 14804.5 |
| interrupt/voice | old | 2/2 | 8820.5 | 7570.5 | 7547.0 | 2367.0 | 17992.0 |
| interrupt/voice | new | 2/2 | 6875.5 | 5344.0 | 5320.5 | 2641.0 | 15594.0 |

- New minus old medians: cold/typed answer −2563.0, verified −2640.5, first tool −2617.5; cold/voice answer −1327.5, verified −749.5, first tool −2139.5, STT +430.5, done +555.0; warm/typed answer −2640.5, verified −2265.0, first tool −2266.0; warm/voice answer −3563.0, verified −3195.5, first tool −3195.5, STT −187.5, done −3578.5; interrupt/voice answer −1945.0, verified −2226.5, first tool −2226.5, STT +274.0, done −2398.0.
- Diagnostic `tool_s` (24 voice rows, app metrics): median 2.7s on `old` vs 0.1s on `new` (cold/voice 2.9 vs 0.1; warm/voice 2.7 vs 0.1; interrupt/voice 2.5 vs 0.1). Typed rows do not emit this metric.
- Overall (all channels): answer 9969.5 → 7648.5, verified 8141.0 → 5344.0, first tool 7547.0 → 5008.0, done 17375.0 → 14422.0. STT is mixed: overall 3093.5 → 3421.5.

## Strict success and paired cells

- Strict success: 43/44 (old 21/22, new 22/22). All rows passed exit 0, guard checks, disk match, answer presence, and original-file checks; 0 duplicate, stale, still-running, or rejected rows.
- Warm: 8/8 warm rows OK, 2 observed calls each. Interrupt: 4/4 OK. Attempts equal call count on 44/44 rows; max attempts 7; max model bytes 490,734.
- Paired cold cells (16): `new` was faster on answer 14/16, verified 14/16, first tool 15/16. The two slower answer/verified cells were both voice (P2 r1 and P3 r1); the prior run was also 14/16, 14/16, 16/16.
- Repeat vs prior answer medians (old → new): cold/typed 9843.5 → 6484.0 prior vs 9172.5 → 6609.5 repeat; cold/voice 12023.5 → 10390.5 vs 12601.5 → 11274.0; warm/typed 6922.0 → 5109.0 vs 7672.0 → 5031.5; warm/voice 9242.5 → 6070.5 vs 10773.5 → 7210.5; interrupt/voice 9414.0 → 7601.5 vs 8820.5 → 6875.5.

## Calls, tokens, and cost

Counts cover 244 calls (122 per arm); 7 calls ended `unfinished` (3 old, 4 new; 6 `learn`, 1 `understand`) and have no usage or cost fields. The totals below exclude those unfinished calls, so reported cost understates actual service cost slightly.

| Metric | old | new | total |
|---|---:|---:|---:|
| Rows / strict OK | 22 / 21 | 22 / 22 | 44 / 43 |
| Calls (unfinished) | 122 (3) | 122 (4) | 244 (7) |
| Prompt tokens | 2,203,665 | 2,220,650 | 4,424,315 |
| Completion tokens | 18,638 | 18,761 | 37,399 |
| Total tokens | 2,222,303 | 2,239,411 | 4,461,714 |
| Cache-read tokens | 1,599,744 | 1,581,312 | 3,181,056 |
| Cache-write tokens | 0 | 0 | 0 |
| Uncached tokens | 603,921 | 639,338 | 1,243,259 |
| Reported cost (USD) | 0.07171462 | 0.07524407 | 0.14695869 |
| Median row cost (USD) | 0.00319365 | 0.00326782 | — |

Reported cost was 4.9% higher for `new` (+$0.00352945) in this repeat; the prior run was +1.1%. This repeat therefore supports a latency win, not a cost win. The prior run was $0.14119980 total (246 calls).

### Median task calls and task tokens

Per-row task metrics count only calls with `phase == "turn"` and sum their `usage` token fields; warm-up calls (`phase == "warm"`) are excluded from these medians. Unfinished calls have no usage fields; they contribute 0 to these sums rather than being imputed (3 old rows and 4 new rows contain one such turn call).

| Per-row task metric (median) | old | new |
|---|---:|---:|
| Task calls | 5.0 | 5.0 |
| Prompt tokens | 83,456 | 78,105 |
| Completion tokens | 776.5 | 817 |
| Total task tokens | 84,306 | 78,875 |
| Cache-read tokens | 56,960 | 51,328 |
| Uncached tokens | 26,689.5 | 26,684.5 |

Across all 22 rows per arm, summed task-turn calls were 114 old and 114 new, and summed task-turn tokens were 2,178,470 old and 2,195,551 new (the all-call totals above also include warm-up calls).

**Halving requirement:** current `new` median task tokens are 78,875 per row, so halving requires a median of at most 39,437.5 tokens (integer count ≤39,437, a reduction of at least 39,438 tokens or just over 50%). Summed task-turn tokens must fall from 2,195,551 to at most 1,097,775 (a reduction of at least 1,097,776). Even against the `old` median of 84,306, the halved ceiling is 42,153 tokens per row. The current `new` vs `old` median difference is only −5,431 tokens (−6.4%), so this repeat is not near the halving target. These are token counts; request and schema byte sizes below are different units and cannot be substituted for or directly converted into this target.

## Request bytes and cache read

- Row medians of component bytes: schema 133,326; system 103,252; messages 111,309; request 244,919; memory 4,333; history 2,976.5. Schema is 60.7% of total request bytes (59.7% median per row). These are request-size byte counts, not token counts.
- Schema shapes: task `chat` 64,298 B / 84 tools (20 calls at 64,698 B / 85 tools); warm `chat` 4,730 B / 6 tools; 119 calls carried no schema.
- Overall prompt-cache read: 71.9% of prompt tokens (3,181,056 cache-read tokens out of 4,424,315 prompt tokens); cache writes are 0; 1,243,259 prompt tokens (28.1%) are uncached. As overall prompt-token shares, `old` is 72.6% and `new` is 71.2%.
- Cache read is reported only as an overall prompt-token share; this report does not attribute cache reads to the schema or any specific request component. No schema or cache change was tested in this repeat.

## Failures and caveats

- Strict failure (1): row 16 `cold/voice/p2/old/r2`, error `marker:unexpected_read` (`marker_issues=["unexpected_read"]`). It executed `write_file` and one extra `read_file` on a write-only P2 task. Guard, disk match, answer presence, and exit 0 all passed; only the pair-specific action marker failed. Prior run had the same failure family on P2 (3 rows).
- Unfinished calls (7, not strict failures): cold/typed p1 old r1 (`learn`), p2 old r2 (`learn`), p3 new r1 (`understand`), p3 new r2 (`learn`), p4 old r2 (`learn`), p4 new r2 (`learn`), warm/typed p1 new r2 (`learn`). They remain in the report as `status: unfinished` and explain the token/cost gap.
- No tracked files, browser code, prompts, fixture bodies, or secrets were changed or added by this benchmark run; only the two allowed artifacts were created.
