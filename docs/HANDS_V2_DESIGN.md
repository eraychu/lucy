# Hands v2 — computer use at Claude's level

2026-12-15. Eray: "nihai şekilde ... en iyi şekilde bilgisayarı kullanabilecek Lucy" (the final form: the Lucy who uses
the computer best). Not a patch list: the end state, and the biggest step toward it this session.

## End state
Eray says any computer job aloud; she does it end to end, first try, the way Claude does computer use: she looks,
acts, looks again to verify, and ends on evidence. She takes the fastest reliable channel herself (code never routes):

1. **Shell / files / APIs** — PowerShell, winget, `ms-settings:` URIs, registry, config files. One call beats ten clicks.
2. **Browser DOM** — Playwright page tools (no OS input).
3. **UIA named controls** — invoke / set value / toggle by name; focus-free, the mouse never moves.
4. **Pixels** — the native Anthropic `computer` tool: screenshot, click, type, key, scroll, drag, zoom, with an automatic
   screenshot after every action. The universal fallback and the verifier.

Research basis (digest 12-15): Sonnet 4.6 = 72.5% OSWorld-Verified (human ≈72%); hybrid API + UIA + vision (UFO2)
roughly doubles GUI-only success on Windows; the top cause of missed clicks is sending native-size screenshots; step
count drives failure, so fewer steps = faster and more reliable.

## What was weak (mapped 12-15)
1. No native computer tool. She guessed desktop coordinates from grid labels 200–300 px apart on a downscaled picture;
   the grid also covers pixels. Never clicked in picture space.
2. No screenshot after an action: after acting she got text facts and had to call `see_screen` again (one extra round
   trip per step, or no verification at all).
3. ~107 overlapping tools (3 click kinds, 2 drags, 2 typings, MCP duplicates), all sent every tool turn.
4. One monitor per look; no zoom.
5. Bedrock path drops every beta, so the computer tool could not be declared at all.
6. Picture history: 2 kept, older replaced every step — rewrites the cached prefix each time.
7. GUI bench (`tools/computer_eval.py`) exists but is never run as a before/after gate.

## This session's step (Hands v2.0)
- **`core/hands/computer_tool.py`** — one adapter that owns the native tool:
  - Declaration by brain model: Claude ≤4.6 (Bedrock) → `computer_20251124` + beta `computer-use-2025-11-24`
    (Bedrock: body `anthropic_beta`), `enable_zoom: true`; Claude 5.x → `computer_toolset_20260801` (no beta, no size).
    Non-vision brain (DeepSeek backup) → no computer tool, old tools stay.
  - Display = one monitor (default: the monitor of the foreground window at turn start). Screenshot scaled to fit the
    model tier (4.6: ≤1568 long edge and ≤1.15 MP, aspect kept), no grid, Lucy's own windows masked.
    Coordinates: picture → desktop = `left + x / sx`, `top + y / sy` (same math as `core/play/frame.py`).
  - `switch_display(monitor)` custom tool to move to the other monitor (the declared size changes → one cache miss).
  - Actions execute through the existing hands (`input_hands` SendInput, VIRTUALDESK); xdotool key names
    (`ctrl+s`, `Return`, `super`) mapped to Windows keys. `zoom` crops the native-resolution grab.
  - After every non-screenshot action: short settle, then a fresh screenshot in the tool result.
  - Every click/type/drag passes the existing red-line gate at the mapped desktop point (`core/redline/gui.py`), K17,
    ESC and cancel — same safety as today, no new rules.
  - Shared desk: the cursor position at the start of pixel work is restored when the turn ends.
- **Tool diet** when the computer tool is active: hide `see_screen`, `screen_click`, `smooth_drag`, the `mouse` /
  `press_keys` / `type_text` / `input_sequence` tools and MCP `move` / `drag` / `scroll` / `type` / `press`. UIA, shell,
  files, browser stay. Filter by brain capability, not by keyword.
- **Picture history**: keep the newest 3 screenshots; replace older ones in batches (not every step) so the cached
  prefix stays byte-identical between batches.
- **Provider**: allow the computer-use beta through the Bedrock shape (`anthropic_beta` in the body); image
  `tool_result` blocks already work.
- **Prompt**: one short hands paragraph in Turkish: fastest channel first, pixels when nothing else reaches, verify the
  result on screen before saying done. No per-app rules.

## Critic corrections (12-15, verified in code) — these override the section above
- **Never execute as `computer`.** The adapter maps each action to an existing tool with desktop coordinates
  (`screen_click`, `type_text`, `press_keys`, `mouse`, `smooth_drag`) and runs it through `_execute_tool`, so the red
  line (`core/redline/effects.py`, `gui.py`), K17, provenance and audit apply unchanged. Screenshot / zoom are read-only.
- **One fixed canvas** for the whole run (16:9, ≤1568 / ≤1.15 MP); each monitor is letterboxed into it. Switching
  monitors changes only the mapping, never the tool declaration — a new size would rewrite the whole cached prefix.
- **One coordinate system.** With the computer tool on, `look_ahead` sends the canvas screenshot without grid; hints
  that name `see_screen` / grid follow the brain's capability (`tool_policy.py`, `capabilities.py`, `brain_prompts.py`,
  `brain_context.py`).
- **Provider:** `req["betas"] = ["computer-use-2025-11-24"]` in the Bedrock shape (the SDK moves it into the body),
  decided on the final tool list (closing requests re-send remembered tools). The gateway strips non-function tools
  for non-Claude providers (a Bedrock 400 falls through to DeepSeek with the same tools).
- **Physical Escape only** cancels (`perception/hand_sense.py` tells physical from injected); her own Escape key must
  not cancel her turn.
- **Loop fuse:** a changed screenshot fingerprint reports progress; an unchanged screen after an action stays a real
  no-progress signal.
- **Capture:** mask only her windows that are not already excluded from capture; refuse (fact) a click on her own
  opaque body; same privacy shield and OCR provenance as `see_screen`; grab, rects and input inside the per-monitor
  DPI context; settle by two equal fingerprints (cap ~1.5 s), not a fixed sleep. Reuse `core/play/frame.py` mapping.
- **Default monitor:** that of the last foreground window that is not hers. **Cursor restore** only if Eray did not move
  the mouse since.
- **Per-request only:** the computer tool and the diet live inside `_ask_impl`; `self.tool_definitions` stays shared
  and unchanged for the background agent, task engine and play.
- **History:** keep 3 (look-ahead included), trim only past 3 + a batch of 3.
- **Each action result** carries one line of UIA facts the gate already read (front window, focused element).
- **Bench:** add pixel-only cases to `tools/computer_eval.py`; count judge calls per step in the baseline.

## Proof
- Unit: coordinate mapping (negative origins, vertical monitor), scaling limits, key mapping, declaration per model,
  history batching, tool diet by capability.
- Real: `tools/computer_eval.py` before vs after on the same cases (paid, Bedrock; cost stated before the run).
- His real use: next time he asks her to do something on screen.

## Later (not this session)
- Drop the lane gate: one thin core where the brain always holds its hands (Bet 5).
- Non-intrusive long GUI jobs on a second session (RDP loopback / Windows Agent Workspace) so he keeps his mouse.
- Skill memory: successful action paths per app replayed first.
- Speculative batches checked by UIA between steps; local grounding model if dense UIs still miss.
- Move to `computer_toolset_20260801` when the brain moves to a 5.x model (config switch, adapter ready).

## Cua backend (12-15 evening) — the fast hands
**Why.** Eray: "pıt pıt pıt". Measured on the screenshot executor: 10-18 model calls per everyday job at ~3 s each (88% of
the time is model wait), 0 of 99 calls batched, 2-4 of 5 daily jobs passing. Research (`reports/En hızlı computer use
seçeneği.md`) chose trycua **Cua Driver** (pip `cua-driver`, MIT): background UIA actions that take neither his mouse nor
his focus, `run_steps` (many actions in ONE call, stops at the first failure, `observe` = what changed) and `run_script`.

**Design.**
- `core/hands/cua.py`: one embedded `CuaDriver` on a private asyncio loop thread behind a sync facade, lazy, graceful
  absence (`available()` False -> the old pixel loop). The model sees the driver's OWN schemas (`list_tools_json`) for 11
  tools, compacted (~16k chars); the action tools (click, type_text, press_key, hotkey, set_value, drag, scroll) live inside
  `run_steps` and the system prompt carries their argument forms. A name book (`BOOK`) keeps element names of window reads.
- `ekranda_yap` is unchanged for Lucy. Executor v3 (`hands.backend` = `cua`, default; `pixel` = rollback): the first
  message already holds the window list and the named window's element tree (Lucy's `pencere` argument), so the model
  writes the WHOLE job as one `run_steps` (+ `observe`) and verifies from structured facts (`*` gone from the title,
  value read back). Loop guards, cancel, the done/next note, the result line and an evidence picture are kept.
  `hands.executor_model` defaults to DeepSeek V4.1 Flash 1214 (Sonnet comes from the gateway chain).
- **Red line.** Every driver call is the registered tool `cua` (`core/arac/cua.py`, offered on no model list), run by
  the brain's `_execute_tool`: kill switch, Esc, loop guards, audit, red line unchanged. ONE check per call: a `run_steps`
  batch is read as all its steps (`core/redline/cua.py` builds the same primitive events the input hands use, and joins
  `girdi.from_events`). Ordinary steps ride `kirmizi_cizgi.gui_hizli`; a payment field, an Explorer delete, a terminal
  line and any acting step in a confirmation surface (`#32770` dialog / modal) are still judged. No keyword rules.
  Note: Win32 apps built as dialogs (Character Map) count as confirmation surfaces structurally, so their acting steps are
  judged (one judge call per driver call) - that is the existing reading, not a new rule.
- Lucy keeps her direct structured tools with the driver hands (`type_text`, `press_keys`, `click_ui_element`, ui reads);
  only `screen_click`, `smooth_drag`, `mouse`, `input_sequence` (+ MCP `move`/`drag`) are hidden. Her paragraph: direct tool
  when one call does it, `ekranda_yap` for multi-step work inside a window.
- Bench: `python -m tools.computer_eval --run --set gunluk --monitor 2` (B21 Notepad line + save, B22 Calculator 37x12,
  B23 Character Map copy, B24 Paint circle, B25 Settings read). `LUCY_HANDS_TRACE=1` writes each executor job's whole
  conversation to the run's `logs/hands_trace_*.json`.

**Measured on the driver (this PC, 12-15):** launch_app 3.7 s, list_windows 0.01 s, get_window_state 0.26-0.31 s,
run_steps (type 18 chars via UIA ValuePattern + Ctrl+S) 0.22 s with the file content verified. Win11 Notepad refuses a
background Ctrl+S; `foreground_fallback:true` (one SendInput, no focus fight) fixes it - the prompt teaches the retry.

