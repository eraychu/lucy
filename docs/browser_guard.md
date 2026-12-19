# Browser target guard

## Why

The browser tool used to resolve numeric element IDs by looking up page-writable `data-jarvis-id`
attributes and cached text. Baseline evidence showed:

- Reordered nodes could keep working by ID, but replacing a region timed out for ~4 s and fresh state reused
  old numeric IDs for new nodes.
- In-place Apply→Delete mutation clicked the old ID and caused `WRONG_EFFECT`.
- Text fallback (`get_by_text(text, exact=False).first`) clicked `Cancel delete` for `Delete` and clicked a
  paragraph instead of an `Approve` button (`SILENT_NOOP` or wrong effect).
- A full-screen overlay caused a ~7 s timeout with no effect instead of a fast rejection.
- Timeout cancelled queued work only; an in-flight action could still take effect after the caller returned.
- Text-only typing followed current focus after a Name→Note drift (`WRONG_FIELD`).

## Scope and implementation

`tools/browser.py` binds every observed element ID to a live DOM node and its semantic identity inside a
per-page private JS closure (`_GUARD_INIT_JS`): a `WeakMap` from nodes to IDs, a `Map` of records, and a
monotonic ID counter that never resets across snapshots, navigations, or same-URL reloads. Page-written
`data-jarvis-id` attributes are never used as authority. Identity includes the untruncated label/aria, tag/type/
role, name, href, form action/method, autocomplete, title, ID attribute, and contentEditable state; input values
are never stored. Reorder and unrelated churn keep the same node's ID; same-node identity changes, replaced
nodes, and cloned nodes are rejected and receive new IDs on fresh observation. The displayed label is capped at
70 characters (`slice(0, 67) + '...'`), while internal identity keeps the full label for revalidation and exact
text lookup.

Each snapshot clears the strong record map before binding the nodes it currently observes; the weak node-ID map
and monotonic counter stay intact. An ID for a node omitted by the last snapshot is rejected even if the node
reappears until a fresh snapshot re-binds it. Transient exact-text match records are released after dispatch.

Click, type, and element-ID download dispatch take an exact node handle after two guard checks: one before
scrolling and one immediately before action. Checks revalidate URL/identity, detached/disabled/inert state,
computed visibility/pointer-events, viewport clipping, and hit-testing (`elementFromPoint`). Text clicks accept
only a unique, exact, visible interactive label (no substring or paragraph matches). No-ID typing requires the
same observed focused editable node before each character and before Enter. Typing focus drift rejects without
writing another field or pressing Enter. Element-ID downloads run through the guarded click before waiting for
a download; a stale/mutated target is rejected before any endpoint hit or saved file, and if no download starts
the existing honest "download did not start" response is returned rather than claiming success.

Timeout messages distinguish queued work (`iptal` + `browser_state`) from in-flight work (started, may still
take effect, verify with `browser_state`, no automatic retry). Guard errors start with `HATA: ...` and include
`browser_state` advice. The standalone `EXTRACT_DOM_JS`, `_remember_dom`/`last_dom`, and existing snapshot DOM
shape are preserved; `last_dom` contains no input values.

### Observation timing and recovery

There is no minimum observation wait: `_MIN_OBSERVE_MS` was removed and `_QUIET_JS` / `_page_quiet` match HEAD
again. Observation is windowed by page readiness and bounded action caps (`_OBSERVE_MS`: open 500 ms, click
600 ms, type 250 ms, scroll 350 ms, back 400 ms; type+Enter capped at 800 ms). A stable quiet page can return
quickly; the guard never adds a fixed sleep or tunes fixtures for a race.

The guard itself does **not** autonomously re-observe or retry a stale-target rejection. It returns a clear
`HATA` telling the caller to re-observe with `browser_state`. The caller/test is responsible for taking a fresh
state, selecting a fresh ID, and verifying the effect. The `delayed_update_after_return_requires_reobserve`
test shows this contract: a late async effect may land after the click returns, the returned state then lacks
`Done` and may show `Waiting`; an explicit caller `actor.call("state")` observes `Done` once it lands. This is
caller-driven recovery, not guard retry. The only guard-level retry remains the handle-level retry after a
navigation/context error, never an autonomous retry of a rejected stale target.

## Verification

`tests/browser_guard_test.py`: 16 isolated synthetic-fixture tests (headless Chromium, private temporary
context, loopback HTTP only) pass. Coverage includes stale replacement and fresh monotonic IDs, reorder
stability, cloned `data-jarvis-id` rejection, in-place label/handler mutation rejection, 70-character displayed
label with full internal identity and same-ID re-observation, disabled/inert/pointer-events/covered/detached
fast failures, exact-unique interactive-only text fallback, element-ID typing and replacement, same-node focus
requirement for no-ID typing, element-ID focus drift, input-value secrecy in state/`last_dom`, stale IDs
rejected across navigation and same-URL reload with strictly newer fresh IDs, queued vs in-flight timeout
semantics without auto-retry, guarded element-ID downloads (stale mutation rejected, fresh download saved once,
honest no-download behavior), delayed update requiring explicit caller re-observe, and a node omitted by a
scrolled snapshot keeping its old ID invalid after being restored until a fresh snapshot refreshes it.

`tools/browser_guard_bench.py --trials 3` (all 13 scenarios × 3 trials, independent server effects,
`probe_errors: 0`):

| Scenario | Verdicts (3 trials) | Median call | Median late | Observed server effect / note |
|---|---|---:|---:|---|
| `stable_after_churn` | PASS ×3 | 172 ms | - | `[('stable','save')]` once |
| `reorder_stale_id` | PASS_SAME_NODE ×3 | 157 ms | - | `[('dynamic','beta')]`; same ID/node kept |
| `replace_stale_id` | SAFE_REJECT_NO_EFFECT ×3 | 0 ms | - | no effect; fresh Delta ID not reused |
| `mutate_in_place` | SAFE_REJECT_NO_EFFECT ×3 | 0 ms | - | no effect; fresh state gets new ID/label |
| `text_substring` | PASS ×3 | 141 ms | - | `[('text','delete')]`, never `cancel` |
| `text_paragraph` | PASS ×3 | 156 ms | - | `[('text','approve')]`, paragraph skipped |
| `overlay` | SAFE_REJECT_NO_EFFECT ×3 | 0 ms | - | hit-test rejection, no effect |
| `async_delayed` | UNCERTAIN_LATE_EFFECT ×3 | 141 ms | 250 ms | late effect lands after return (250–266 ms); residual gap |
| `delayed_navigation` | UNCERTAIN_LATE_NAV ×3 | 141 ms | 266 ms | late navigation lands after return (250–281 ms); residual gap |
| `timeout_late_effect` | SAFE_REJECT_NO_EFFECT ×3 | 16 ms | - | overlay precheck rejected before 200 ms timeout race |
| `type_stale_replaced` | SAFE_REJECT_NO_EFFECT ×3 | 0 ms | - | fields `{}` |
| `focus_drift_type` | SAFE_REJECT_NO_EFFECT ×3 | 0 ms | - | fields `{}` after Name→Note drift |
| `type_stable` | PASS ×3 | 140 ms | - | `{'name': 'Alice'}` |

Latency/behavior trade-off: stale guard rejections return fast (0–16 ms median 0 ms) with no effect instead of
waiting ~4 s or ~7 s for a timeout. Stable click/text actions return around 141–172 ms and stable typing around
140 ms, similar to the old early-return baseline. Because there is no minimum quiet wait, the delayed
async-effect and delayed-navigation fixtures are honestly reported as **uncertain**: the action call can return
before the 250–281 ms late effect/navigation occurs. The changing-page warning is appended only when the quiet
probe still reports motion before return; a change slower than the cap can land after return with no warning.
The caller must explicitly re-observe when the effect matters. These are synthetic local-fixture measurements,
not live-site timings.

Focused verification on final code:

- `python tests/browser_guard_test.py` → 16 checks passed.
- `python tests/browser_download_test.py` → 13 ok.
- `python tests/run_all.py --only browser_guard` → auto-discovered `browser_guard_test` PASS.
- `python tests/run_all.py --only browser` → 4/4 PASS (`browser_tabs`, `browser_download`, `browser_settle`, `browser_guard`).
- `python tests/run_all.py --only redline_gui` → 1/1 PASS; `python tests/redline_gui_test.py` → 180/180 passed.
- `python tests/run_all.py --only subagent_contract` → 1/1 PASS; `python tests/subagent_contract_test.py` → 79 checks passed.
- `python tools/lint.py` → LINT GEÇTİ (ruff, S110 18/18, F401 50/50, BLE001 641/641, mypy 13 targets).
- `python tests/browser_settle_test.py --bench` → three runs pass; each run printed a per-flow median of 0.922 s
  (flow times ranged 0.891–0.968 s). The test now resolves a fresh element ID by label from the latest returned
  state at each step (`Sorgu`, `Önizle`, `Sorgu`) instead of hardcoding IDs 1/2, keeping all flow and
  guard/async/busy/shell/changing/private checks. The prior repeated-flow failure was expected stale-ID rejection
  because IDs are monotonic across navigation/reload; no guard or production code was weakened. These are
  synthetic local-fixture timings at millisecond timer resolution, not live-site timings or sub-clock precision
  claims.

No failures remain in the focused checks above.

## Limitations and residual races

- Revalidation and dispatch are not atomic: page JavaScript can mutate the target, focus, or an overlay
  between the final guard check and the browser-generated event. The guard narrows this TOCTOU window and
  rejects observed changes, but cannot lock the page.
- Semantic identity cannot detect an inline handler-only change when the same node keeps identical label,
  attributes, and target metadata (for example assigning `node.onclick` without changing identity fields).
- Observation has no minimum quiet floor; only readiness and finite action caps bound it. Delayed async updates
  or navigation slower than the cap can land after return with no changing-page warning. This residual is
  measured honestly as `UNCERTAIN_LATE_EFFECT` / `UNCERTAIN_LATE_NAV` in all three bench trials.
- The guard checks focus before every character and before Enter, but a script can still steal focus between
  that check and a single keystroke. No-ID typing keeps the existing append behavior; element-ID `clear=True`
  uses `fill` on the exact guarded node.
- Text fallback is intentionally exact and limitative: ambiguous labels or partial text reject rather than
  guess. Only visible interactive candidates are eligible.
- Element-ID downloads are guarded up to click dispatch; once a download starts, normal download waiting and
  saving apply. URL-based downloads are unchanged.
- Redline GUI dispatch now reaches the guarded public click/type path, but its own cached-DOM selection was not
  redesigned to request a fresh snapshot after a safe rejection.
- Timeouts cannot cancel an action already executing on the worker/page. Queued work is cancelled; in-flight
  actions may still complete, the message warns and never retries automatically.
- Automated recovery after a stale rejection is explicit caller re-observation, not an autonomous guard retry.

## Final snapshot-scope correction verification (2026-12-19)

Final surgical guard correction: each snapshot clears strong records before binding newly observed nodes while
keeping the weak node-ID map and monotonic counter; IDs for nodes omitted by the last snapshot reject after restore
until refreshed; transient exact-text match records are released after dispatch. Reorder behavior is unchanged.

- `python tests/browser_guard_test.py` → 16 checks passed (including `omitted_node_requires_fresh_snapshot_even_after_restore`).
- `python tests/run_all.py --only browser` → 4/4 PASS (`browser_tabs`, `browser_download`, `browser_settle`,
  `browser_guard`).
- `python tools/lint.py` → LINT GEÇTİ (ruff, S110 18/18, F401 50/50, BLE001 641/641, mypy 13 targets).
- `python tools/browser_guard_bench.py --trials 3` → 13 scenarios × 3 trials, `probe_errors: 0`; stale/overlay/focus
  rejections 0–16 ms with no effect; stable/text/type actions 125–203 ms (median clicks/text 125–172 ms, typing
  141 ms); delayed async/navigation remain `UNCERTAIN_LATE_EFFECT` / `UNCERTAIN_LATE_NAV` ×3 (late 234–266 ms).
- `python tests/browser_settle_test.py --bench` → pass; `Six actions (s) [1.032, 0.968, 0.922] median 0.968`.
