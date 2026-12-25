# Frontier computer-use agents (Dec 2026): architecture and measured speed

Scope: OpenAI (Codex / ChatGPT Computer Use, ex-Sky), Anthropic (computer_toolset_20260801), DeepSeek V4.1 Flash 1214 + DeepSeek Harness CUA, Google Gemini computer use, Simular Agent S3, benchmark tables. Researched 2026-12-15. Items dated before 2026 are marked [OLD].

## 1. Per-step latency, end-to-end time, model calls per task

### Takeaway
No vendor publishes per-step latency or seconds-per-task for its Dec-2026 agent. The only hard speed numbers are relative (Anthropic: 20-40% fewer round trips from batching; one customer 32 -> 13 min), DeepSeek's qualitative "shorter end-to-end time via parallel tool calls", and older academic measurements (20-30 s per planning step, agents 1.4-2.7x more steps than humans). The dominant cost is the number of model round trips, not action execution.

### Cited Findings
- Anthropic GA (19-20 Aug 2026): batch actions mean "Early-access users reported 20-40% fewer round trips per task"; Asteroid's longest claims workflow went from 32 minutes to 13, cost per task fell ~30%, no prompt changes — [AlphaSignal](https://alphasignal.ai/news/anthropic-ships-claude-s-agent-stack-with-40-fewer-round-trips) (secondary source quoting Anthropic launch material).
- Old Anthropic loop described as one action per round trip (screenshot -> model call -> click -> model call -> type) — [AlphaSignal](https://alphasignal.ai/news/anthropic-ships-claude-s-agent-stack-with-40-fewer-round-trips).
- Screenshots cost roughly 1,000-1,800 input tokens each; >20 images in one request triggers a stricter per-side limit — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Toolset definition overhead: ~4,500 input tokens per request (~4,590 on Sonnet 5, ~4,520 on other models); disabling `zoom` saves ~410. Old `computer_20251124`/`20250124`: 466-499 system-prompt tokens + ~735 tokens per tool definition — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- DeepSeek-V4.1-Flash-1214: "With total output length similar to the previous version, the new model uses parallel tool calls to significantly reduce the number of waits for tool results and greatly shortens end-to-end task time"; also claims reduced task runtime and output length ("performance–cost Pareto optimum") — [DeepSeek API updates](https://api-docs.deepseek.com/updates). No seconds given.
- Codex computer use (Mac, Apr 2026): MacStories reviewer — "not as fast as a skilled human", but even "(kind of slow) GPT 5.4 is faster than Sky ever was"; fast mode or Cerebras-hosted GPT-5.3-Codex-Spark "yields dramatically faster performance"; Sky (2025) was slower "because it was running on Anthropic's Claude models" — [MacStories](https://www.macstories.net/notes/openais-new-codex-app-has-the-best-computer-use-feature-ive-ever-tested/) (qualitative, single reviewer).
- [OLD, Oct 2025] Gemini 2.5 Computer Use: Google chart showed ~70%+ accuracy at ~225 s latency on a browser-control benchmark, lowest latency among compared agents; "not yet optimized for desktop OS-level control" — [Google blog](https://blog.google/technology/google-deepmind/gemini-computer-use-model/) via search summary.
- [OLD, 2025 paper, MLSys 2026] OSWorld-Human: planning/reflection LLM calls are 75-94% of total agent latency; later steps take up to 3x longer than early ones (growing context); top OSWorld agents take 1.4-2.7x more steps than necessary; example task: agent 12 min vs human <30 s; typical planning prompt 10-15k uncached tokens -> 20-30 s per step — [arXiv 2506.16042](https://arxiv.org/html/2506.16042v1), [MLSys slides](https://mlsys.org/media/mlsys-2026/Slides/3865.pdf).

### Inferences
- With 1 action per call and ~2-5 s model latency for a fast model, a 5-10 step desktop task needs 5-10 calls (~15-50 s); batching (2-4 actions per call) plausibly cuts this to 2-5 calls. Not measured by any source — derived from the 20-40% round-trip reduction figure.
- Accumulating screenshots is the main driver of per-step slowdown (OSWorld-Human's 3x growth); keeping only the last ~3 screenshots and caching the prefix is the documented mitigation.

### Gaps
- No published per-step latency (ms) for Claude 5.x, GPT-5.x Codex CUA, Gemini 3.5/3.6 Flash or DeepSeek 1214 in Dec 2026.
- No 2026 leaderboard reporting wall-clock time per OSWorld task.
- Perplexity Comet / Personal Computer: not researched beyond one MacStories comparison (it used AppleScript and failed a Music-app step).

## 2. Pixels vs accessibility tree vs code-as-action; batching

### Takeaway
The field has split: Anthropic and Gemini remain pixel-only (screenshot + coordinates) but now allow several actions per model turn; OpenAI Codex (ex-Sky) is accessibility-tree-first with pixel fallback and background virtual cursors on Mac; DeepSeek Harness CUA is code-as-action (TypeScript program per call) over UIA element ids, with screenshots optional and background window-message input by default.

### Cited Findings
**Anthropic `computer_toolset_20260801`** (pixels, batched)
- One `{"type":"computer_toolset_20260801"}` entry gives 17 member tools; each call is a `tool_use` block whose `name` is the member, with `"toolset_name":"computer"` — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Members: `screenshot`, `zoom` (region [x0,y0,x1,y1] at full resolution), `left_click`/`right_click`/`middle_click`/`double_click`/`triple_click` (optional coordinate, optional modifier `text`), `left_click_drag`, `mouse_move`, `left_mouse_down`, `left_mouse_up`, `cursor_position`, `scroll` (direction, amount, optional coordinate/modifiers), `type`, `key` (with `repeat` 1-100), `hold_key` (≤300 s), `wait` (≤300 s) — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Batch action: "Claude can plan a short sequence of actions, such as click, type, and then take a screenshot, and return them together in one response"; client runs blocks in order, stops at first failure and answers the rest with `Not executed: an earlier computer action in this turn failed.`; only `screenshot`/`zoom` results need images, others can return `OK` — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- `tool_choice.disable_parallel_tool_use: true` limits Claude to one member call per turn — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Coordinates are in the pixel space of the returned screenshot; no `display_width_px`/`display_height_px` anymore; toolset rejects images exceeding model limits instead of downscaling. Recommended 1024x768 or 1280x720 for desktop; avoid >1920x1080 — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool), [AlphaSignal](https://alphasignal.ai/news/anthropic-ships-claude-s-agent-stack-with-40-fewer-round-trips).
- Sibling `browser_toolset_20260801` reads page structure plus pixels (element refs + coordinates) — but only for a browser the app hosts, not the desktop — [AlphaSignal](https://alphasignal.ai/news/anthropic-ships-claude-s-agent-stack-with-40-fewer-round-trips), [claude.com changelog](https://claude.com/changelog/browser-use-tool).

**OpenAI Codex / ChatGPT Computer Use** (AX-tree first, Sky lineage)
- Sky (Software Applications Inc., ex-Apple Shortcuts team, 12 people) acquired 23 Oct 2025 — [OpenAI](https://openai.com/index/openai-acquires-software-applications-incorporated/), [TechCrunch](https://techcrunch.com/2025/10/23/openai-buys-sky-an-ai-interface-for-mac/).
- Sky became the Codex Computer Use plugin (Apr 16, 2026, Mac): the plugin bundle contains `SkyComputerUseClient.app`; it reads the macOS accessibility hierarchy (AX tree) as the primary driver, with screenshots/AppleScript/virtual clicks as fallbacks; parallel virtual cursors operate apps in the background without bringing them to the foreground — [MacStories](https://www.macstories.net/notes/openais-new-codex-app-has-the-best-computer-use-feature-ive-ever-tested/), [9to5Mac](https://9to5mac.com/2026/04/16/openais-codex-app-adds-three-key-features-for-expanding-beyond-agentic-coding/).
- Third-party analysis attributes background multi-cursor to the private macOS SkyLight framework (unconfirmed by OpenAI) — [Cua blog](https://cua.ai/blog/inside-macos-window-internals).
- Windows (Codex app 26.527, 29 May 2026): "On Windows, Computer Use runs on the active desktop" / "works in the foreground"; it cannot work in the background while you use the same session; suggested workaround is a Windows VM; app approvals in `$CODEX_HOME/config.toml` `always_allowed_app_ids = ["mspaint.exe"]` — [OpenAI Codex docs](https://developers.openai.com/codex/app/computer-use), [ChatGPT Learn](https://learn.chatgpt.com/codex/computer-use), [Neowin](https://www.neowin.net/news/openai-rolls-out-major-codex-for-windows-update-with-computer-use-and-mobile-access/).
- On Mac it can operate after the Mac locks ("Locked use") — [ChatGPT Learn](https://learn.chatgpt.com/codex/computer-use), [MacRumors](https://www.macrumors.com/2026/05/22/codex-use-mac-apps-when-locked/).

**DeepSeek Harness (DSH) CUA** (code-as-action over UIA)
- Non-PTC agents get one tool, `cua_run_code`, which "runs TypeScript as scoped REPL statements in a separate persistent Node environment for each Agent"; a global `cua` object is preloaded; app/window objects persist across calls; results are shown to the model only via `inspect(...)` (model chooses which text/screenshots to return); PTC preset gets raw `tools.cua` inside its `run_code` — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- Object API: `cua.listApps()/findApps()/getApp(selector)`, `app.launch()/activate()/getWindows()/getWindow(id)`, `app|window.getAccessibilityTree({maxElements,maxDepth,showDiff})`, `window.getScreenshot()`, element ops by opaque element ID from the latest snapshot (`invoke(id)`, `setValue`, `performAction`), pointer ops `click/drag/mouseMove/toggleMouse/scroll`, keyboard `pressKey/sendKeyEvent/typeText/paste`, `getActionSchema(action)` — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- `getAccessibilityTree({ showDiff: true })` returns only changes since the previous observation (token saver) — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- Disruption ladder the model is told to follow: Level 4 background (no restore/focus/system input; prefer `invoke(id)` — "never moves the pointer"), Level 3 `window.show()` restore in background, Level 2 `app.activate()` foreground, Level 1 `useSystemInput: true` real mouse/keyboard (off by default, user-gated) — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- Coordinates: pixels of the latest window screenshot (window-relative), or `relative: true` integers 0-999 after an AX observation/screenshot; resize invalidates with `WINDOW_CHANGED` / `SCREENSHOT_REQUIRED` — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- Windows provider: inspects apps/windows via Windows UI Automation; background input = posted window messages; does not support UWP keyboard or mouse-in-pointer frameworks (UWP, WPF, WinUI) in background; "Chromium-based applications are known to work"; `typeText`, `paste` and `scroll` always send system input on Windows — [DSH cua-windows README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua-windows/README.md) (read via the repo; quoted lines from the indexed README).
- DeepSeek docs: "the agent simulates keystrokes and clicks in the background whenever possible"; PTC mode recommended; Windows 11 x64 and macOS 14+; locked screen / UAC block it — [DeepSeek Computer Use guide](https://api-docs.deepseek.com/guides/computer_use).

**Google Gemini computer use** (pixels, normalized grid)
- Computer use became a built-in tool of Gemini 3.5 Flash (24 Jun 2026), replacing the standalone 2.5 Computer Use model; browser, mobile and desktop environments — [Google blog](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-computer-use-gemini-3-5-flash/).
- API: `tools=[{type:"computer_use", environment:"browser"|...}]`; "Gemini 4 and Gemini 3.x models support three environments"; actions `click`, `double_click`, `triple_click`, `middle_click`, `right_click`, `mouse_down`, `mouse_up`, `move`, `type` (with `press_enter`), `drag_and_drop`, `wait`, `press_key`…; coordinates normalized 0-999 (client denormalizes to viewport); each action carries an `intent` string; parallel calls are possible (one `function_result` per call); optional `safety_decision` — [Gemini API docs](https://ai.google.dev/gemini-api/docs/computer-use).

**Simular Agent S3** [OLD, Oct-Dec 2025]
- Modular framework: GPT-5 main model + UI-TARS-1.5-7B grounding model; uses a coding action (marked "Coding action: Yes" on the leaderboard); Behavior Best-of-N runs N rollouts and a judge picks one — [Agent S README](https://raw.githubusercontent.com/simular-ai/Agent-S/main/README.md), [Yutori OSWorld-Verified](https://yutori.com/leaderboards/osworld-verified.md), [arXiv 2510.02250](https://arxiv.org/pdf/2510.02250v2).

### Inferences
- On Windows today, only DSH CUA documents background operation (UIA invoke + window messages). Codex on Windows is foreground-only; Anthropic/Gemini leave execution to the client, so background behaviour depends on the client implementation.
- Code-as-action (DSH, Agent S3, Yutori n2 "Coding action: Yes") gets its batching for free: one model call can run a whole observe-act-verify program with loops and waits, and returns only the selected `inspect` output.

### Gaps
- No official OpenAI documentation of the Codex CUA action schema or of whether Windows Codex uses UIA; only Mac internals are reported (by press).
- DeepSeek's chat API does not document a native computer-use tool schema for raw API callers; DeepSeek points API users to harnesses (DSH, Codex, Cua Driver) or to the `dsh_cua` MCP server. A DataCamp tutorial says built-in tool types like computer use are silently ignored in the V4.1 Flash Responses API — [DataCamp](https://www.datacamp.com/tutorial/deepseek-v4-1-api-tutorial) (secondary, not verified).

## 3. What makes them fast

### Takeaway
The documented speed levers are: fewer model round trips (action batching, parallel tool calls, code-as-action programs), smaller/faster models (Flash tiers, Codex-Spark on Cerebras, fast mode), fewer/cheaper images (AX tree first, diff trees, zoom instead of large screenshots, screenshot pruning + prompt caching), and background input so the agent never waits on focus changes. No vendor documents speculative execution.

### Cited Findings
- Batching: Anthropic batch actions (20-40% fewer round trips) — [AlphaSignal](https://alphasignal.ai/news/anthropic-ships-claude-s-agent-stack-with-40-fewer-round-trips); DeepSeek 1214 parallel tool calls shorten end-to-end time — [DeepSeek updates](https://api-docs.deepseek.com/updates).
- Smaller/faster models: Codex fast mode and Cerebras-hosted GPT-5.3-Codex-Spark "dramatically faster" — [MacStories](https://www.macstories.net/notes/openais-new-codex-app-has-the-best-computer-use-feature-ive-ever-tested/); DeepSeek V4.1 Flash is a 552B MoE with 8B active params for input / 16B for output — [search summary of The Neuron / Neowin](https://www.theneuron.ai/explainer-articles/deepseek-v41-flash-explained-how-it-cuts-ai-memory-8x/).
- Skipping screenshots: Anthropic batch members other than `screenshot`/`zoom` return text `OK`; the system prompt can ask to end each batch with one screenshot — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool). DSH: AX diff trees, model-selected `inspect` output, screenshots only on explicit windows — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md). Codex: AX tree primary — [MacStories](https://www.macstories.net/notes/openais-new-codex-app-has-the-best-computer-use-feature-ive-ever-tested/).
- Caching: Anthropic recommends one cache breakpoint after system+tools and up to three on recent tool_results; keep last 3 screenshots, prune every ~25 turns; but on Fable/Mythos 5.x and Opus/Sonnet/Haiku 5.5 avoid client-side pruning because removing an earlier screenshot invalidates later thinking blocks — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Prompt ordering for accuracy: put instruction text before the screenshot image — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Background/virtual cursor: Codex Mac parallel cursors — [MacStories](https://www.macstories.net/notes/openais-new-codex-app-has-the-best-computer-use-feature-ive-ever-tested/); DSH Level-4 background ops — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- Prefer APIs/plugins/MCP over GUI when available (OpenAI: "If the target app exposes a dedicated plugin or MCP server, prefer that") — [OpenAI Codex docs](https://developers.openai.com/codex/app/computer-use).

### Inferences
- For a Windows desktop companion, the fastest documented design combines DSH-style UIA element actions (no pointer, no screenshot) with occasional pixel fallback, and batches several actions per model call (Anthropic toolset or a code-as-action tool).

### Gaps
- No source quantifies the speed gain of AX-tree vs screenshot input or of code-as-action vs batched tool calls.
- Speculative execution: no evidence found in any vendor doc.

## 4. Benchmarks (OSWorld / OSWorld-Verified / WindowsAgentArena)

### Takeaway
OSWorld-Verified is saturated at ~83-86% for frontier general models (official workbook last updated 7 Aug 2026); OSWorld 2.0 (long-horizon) is the new frontier. DeepSeek reports 83.3% on an "OSWorld V2.1" offline subset — not comparable. No 2026 WindowsAgentArena numbers were found.

### Cited Findings
- OSWorld-Verified (Yutori tracker, updated 31 Aug 2026; official leaderboard not updated since 7 Aug 2026): claude-fable-5[1m] 86.0%; Yutori Navigator n2 85.3% (coding action); Kimi K3 84.8%; Claude Opus 4.8 83.4%; claude-opus-5 83.4%; GPT-5.6 Sol 83.0%; Gemini 3.6 Flash 83.0%; Coasty CUA v1 82.8%; Claude Sonnet 5 81.2%; GPT-5.5 78.7%; Gemini 3.5 Flash 78.4%; Gemini 3.5 Flash-Lite 74.0%; GPT-5.4 mini 72.1%; claude-sonnet-4-6 72.1% — [Yutori OSWorld-Verified](https://yutori.com/leaderboards/osworld-verified.md). Many rows are self-reported.
- Qwen3.8-Max 86.1% (self-reported, Steel tracker updated 11 Oct 2026) — [Steel leaderboard](https://leaderboard.steel.dev/leaderboards/osworld.md); BenchLM (29 Oct 2026) also lists Qwen3.8 Max first at 86.1% — [BenchLM](https://www.benchlm.ai/benchmarks/osworld-verified).
- OSWorld 2.0 (108 long-horizon workflows, 500-step track): Claude Fable 5.1 leads with 77.9% partial score (3 Sep 2026); not comparable with OSWorld-Verified — [Yutori leaderboards](https://yutori.com/leaderboards.md).
- DeepSeek-V4.1-Flash-1214: "OSWorld V2.1: 83.3*", * = official offline subset of 82 tasks without internet access — [DeepSeek updates](https://api-docs.deepseek.com/updates).
- [OLD] OpenAI computer-use-preview (Operator CUA): 26.0% (15 steps), 31.3% (50), 30.5% (100) on OSWorld-Verified; Operator 32.6% at 50 steps on OSWorld — [Yutori](https://yutori.com/leaderboards/osworld-verified.md), [Steel](https://leaderboard.steel.dev/leaderboards/osworld.md).
- [OLD] Simular Agent S3: 62.6% (N=1, GPT-5), 69.9% (bBoN N=10, GPT-5), 66.0% (N=1, Opus 4.5), 72.6% (Opus 4.5 + GPT-5 bBoN N=10, Dec 2025); WindowsAgentArena 50.2% single, 56.6% with 3 rollouts — [Yutori](https://yutori.com/leaderboards/osworld-verified.md), [Agent S README](https://raw.githubusercontent.com/simular-ai/Agent-S/main/README.md), [search summary](https://github.com/aasc77/Agent-S).
- Other other-framework results [OLD, late 2025]: UiPath Screen Agent w/ Opus 4.5 67.1%; GBOX Agent 64.2% at only 15 steps — [Yutori](https://yutori.com/leaderboards/osworld-verified.md).

### Inferences
- At the top, accuracy differences (≤3 points) are smaller than speed/cost differences, so speed and Windows background support should drive the choice.

### Gaps
- No Dec-2026 WindowsAgentArena results for Claude 5.x, GPT-5.x, Gemini 3.x or DeepSeek.
- No independent (maintainer-run) OSWorld-Verified figure for DeepSeek 1214 or Gemini 3.6 Flash.
- Simular Pro (commercial desktop product) status in 2026 not found.

## 5. Exact API surface: Anthropic computer_toolset_20260801 and DeepSeek 1214

### Takeaway
Anthropic: GA client toolset, no beta header, 17 members, batched `tool_use` blocks, mandatory on all 5.5-generation models on the Claude API. DeepSeek: no raw API tool schema; computer use is delivered via harness backends (DSH CUA `cua_run_code`, Codex CUA, Trycua Cua Driver) and a `dsh_cua` MCP server that Claude Code can mount.

### Cited Findings
**Anthropic**
- Models: Claude Fable 5.2, Mythos 5.2, Opus 5.5, Sonnet 5.5, Haiku 5.5 support computer use via `computer_toolset_20260801` and return 400 for other versions (e.g. `computer_20251124`) on the Claude API — [Anthropic docs (md)](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool.md). On Amazon Bedrock, Sonnet 5.5 still accepts `computer_20251124`; no platform accepts `computer_20250124` for it — local Claude API skill migration guide (claude-api skill, model-migration.md); [AWS Bedrock docs](https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-anthropic-claude-messages-tool-use.html).
- Earlier beta versions: `computer_20251124` (header `computer-use-2025-11-24`) for Fable/Mythos 5.1 and 5, Opus 5, Sonnet 5, Opus 4.8/4.7/4.6, Sonnet 4.6, Opus 4.5; `computer_20250124` for Sonnet 4.5, Haiku 4.5, Opus 4.1, Sonnet 4, Opus 4 — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Entry parameters: `type` (required), `configs` (per-member `enabled`, `defer_loading`), `cache_control`, `allowed_callers: ["direct"]`; rejects `name`, `display_width_px`, `display_height_px`, `display_number`, `enable_zoom`; cannot coexist with `computer_20251124` or another tool named `computer`; not available in Managed Agents; `fine-grained-tool-streaming-2025-05-14` header returns 400 (use `eager_input_streaming`) — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- Migration changes: dispatch on (`toolset_name`, `name`) not `input.action`; iterate every `tool_use` block; echo `"toolset_name":"computer"` on every result (text/image only); support `key.repeat` — [Anthropic docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- GA date 19/20 Aug 2026; SDK support from `@anthropic-ai/sdk` 0.132.0 / `anthropic` 1.12.0 (per third-party summaries) — [DevelopersDigest](https://www.developersdigest.tech/blog/claude-computer-use-toolset-ga), [ecorpit](https://ecorpit.com/claude-computer-use-toolset-20260801-migration-breaking-changes-2026/).

**DeepSeek 1214**
- "DeepSeek-V4.1-Flash-1214 and later models support Computer Use"; earlier 1017 and V4-Pro "not specifically trained for computer use" and not recommended; API model id stays `deepseek-flash` — [DeepSeek Computer Use guide](https://api-docs.deepseek.com/guides/computer_use).
- Works "out of the box" in apps with built-in computer use: Codex (type `@computer`, choose Computer) and Cua Driver (trycua); release note also lists Claude Code and OpenCode frameworks and backends DSH CUA, Trycua, Codex CUA — [DeepSeek guide](https://api-docs.deepseek.com/guides/computer_use), [DeepSeek updates](https://api-docs.deepseek.com/updates).
- Claude Code integration on Windows: `claude mcp add-json dsh_cua "{\"type\":\"stdio\",\"command\":\"cmd\",\"args\":[\"/c\",\"dsh\",\"--profile\",\"cua-mcp\"],\"env\":{\"DSH_CUA_CONSENT\":\"elicit\"},\"timeout\":600000,\"alwaysLoad\":true}"`; `DSH_CUA_CONSENT=allow` auto-approves all app access for unattended runs (`claude -p`) — [DeepSeek guide](https://api-docs.deepseek.com/guides/computer_use).
- DSH exposes `cua_run_code` (TypeScript program) to non-PTC agents, raw `cua` to the PTC preset; `getActionSchema(action)` returns each operation's JSON Schema; schema authority is `src/protocol.ts` — [DSH cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- DSH repo: MIT, created 13 Aug 2026, last push 14 Dec 2026 — [GitHub API](https://api.github.com/repos/deepseek-ai/deepseek-harness).

### Inferences
- A Windows app that wants DeepSeek 1214's trained computer-use behaviour should reuse a harness surface the model was trained on (DSH `cua`/`cua_run_code` object API, Codex CUA, or Cua Driver) rather than invent its own schema; the doc does not say which surface the model saw most in training.

### Gaps
- No documented raw-API tool schema from DeepSeek for direct Chat/Messages/Responses callers.
- Which action set Codex CUA exposes on Windows (UIA ids vs pixels) is not documented.
