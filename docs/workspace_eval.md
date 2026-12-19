# Workspace evaluation

## What it measures

`tools/workspace_eval.py` runs 15 Turkish synthetic workspace tasks against a local read-only fixture server.
The model may open the case page, click source links and inspect pages through the existing browser tools.
Each case reports two separate scores: `response_ok` (strict exact string match against the expected answer)
and `sources_ok` (every fixture source page was actually read). The harness uses the pinned stock Chromium
headless `EvalActor`; it never launches Opera, an installed browser, a visible window or the desktop.

## Repeatable commands

From the repository root in Windows PowerShell:

```powershell
python -m py_compile tools/workspace_eval.py tools/workspace_eval_cases.py
python -m ruff check tools/workspace_eval.py tools/workspace_eval_cases.py
python tools/workspace_eval.py --smoke

# Paired arms (paid Deploy 1214 demo key; requires LUCY_DEV_PAID=1)
$env:LUCY_DEV_PAID = '1'
python tools/workspace_eval.py --run *> "$env:TEMP\lucy_workspace_baseline_pinned.jsonl"
python tools/workspace_eval.py --run --explicit-format --cost-cap 0.03 *> "$env:TEMP\lucy_workspace_format_pinned.jsonl"
```

The baseline command omits `--explicit-format`; that path keeps the original prompt and defaults unchanged.
The baseline arm was not rerun for this comparison; its existing JSONL proof is preserved alongside the
candidate proof at `%TEMP%\lucy_workspace_baseline_pinned.jsonl` and
`%TEMP%\lucy_workspace_format_pinned.jsonl`.

## Results (pinned headless Chromium, 15 cases)

| Arm | Exact (`response_ok`) | Source (`sources_ok`) | Median elapsed | Total elapsed | Calls | Cached / total tokens | Cost bound |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (no flag) | 6/15 | 14/15 | 5.266 s | 89.500 s | 47 | 30,464 / 48,971 | $0.015622 |
| Explicit format (`--explicit-format`, cap $0.03) | 13/15 | 14/15 | 5.578 s | 87.125 s | 47 | 28,672 / 49,614 | $0.015849 |

Only the explicit output format instruction changed in the candidate arm: same goals, same tools, same
fixtures and same pinned actor. The format strings contain placeholders and formatting only, with no answer
values and no tool hints.

## Caveats

- Fixtures are synthetic and read-only; this is a constrained harness, not full Lucy runtime behavior.
- No desktop, voice or Opera test is covered; only stock Chromium headless fixtures run.
- Most tasks need one source page; there are no verified side effects and no verified 10-step chain.
- Strict exact-string equality is not semantic success, and `sources_ok` only confirms source pages were hit.
- The long-chain user prompt contains fictional numbers that also appear in its source page; this leak was
  already present in the common baseline, so the prompt is kept intact for the paired run and should be fixed
  only in a later cohort.
- Launch splashes from an earlier aborted run were stopped; pinned headless mode is now enforced.
- The older 18% token figure in `docs/browser_guard.md` is a distinct browser-recovery experiment; it is not
  this workspace evaluation, and no causal comparison should be inferred.
