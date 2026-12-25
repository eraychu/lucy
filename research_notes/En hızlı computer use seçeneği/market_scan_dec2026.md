# Fast Windows computer use: market scan (as of 2026-12-15)

Context: Lucy (Python 3.12, own agent loop). Executor: DeepSeek V4.1 Flash 1214 over an OpenAI-compatible API. Backup:
Sonnet 4.6 on Bedrock. Goal: everyday tasks (WhatsApp message, toggle a setting, Notepad type+save, open an app,
change volume) done in seconds, ideally in one model call, without taking Eray's pointer or focus. Companion notes in
this folder: `windows_frameworks.md`, `frontier_agents.md`, `speed_and_models.md`. This file adds Nov-Dec 2026 news,
fresh repo stats and the ranking.

Repo stats come from the GitHub API and package versions from PyPI, both read on 2026-12-15.

## 1. Summary table

| Option | Model-facing surface | Calls/task (simple) | Background (no pointer/focus steal) | Windows maturity | DeepSeek 1214 fit | Python embedding | License | Activity |
|---|---|---|---|---|---|---|---|---|
| DSH cua-mcp (`cua_run_code`) | TypeScript program over `cua` app/window objects (code-as-action) | 1 program, often 1-2 model calls | Yes by default: UIA invoke/setValue + window messages. On Windows `typeText`/`paste`/`scroll` ALWAYS use system input | Windows provider is real (signed .NET 10 helper), but the cua-mcp profile is "not exercised" on Windows | Best: the trained surface | Stdio MCP subprocess (`dsh --profile cua-mcp`). Node install | MIT | Very high. 0.3.0-rc.2 on 12-14; cua moved to builtin on 12-12 |
| Cua Driver (trycua) | MCP tools + `run_steps` batch + `run_script` (sandboxed JS) | 1 `run_steps`/`run_script` | Best on Windows: "background" is the default and refuses with `background_unavailable` instead of stealing | Best: Windows CI e2e, signed exe, per-app ladder documented | Officially supported backend ("Trycua") | In-process `cua_driver` wheel (win_amd64, py>=3.10) or MCP | MIT | Extreme. Releases several times a day (0.76.x on 12-15) |
| Microsoft HCU (Hybrid Computer Use) | AX act batches (64 steps + wait steps) + GUI + shell | Few | No: completes actions with focused input as needed | C# UIA3 backend; measured on Windows Agent Arena | Not trained on it | Python SDK + MCP | MIT | v1.0.1 on 11-16; 111 stars |
| Windows-MCP (CursorTouch) | Single tools (Snapshot/Click/Type...) | Many | No: coordinate clicks with real input ("desktop ownership") | Mature, popular | Generic | Needs Python 3.14+, so MCP subprocess only | MIT | v0.9.1 on 12-02 |
| OpenAI Codex CU (Windows) | Codex-internal | n/a | No: foreground only on Windows | GA since 2026-05-29 in the ChatGPT desktop app | Works via Codex config | Not embeddable | Proprietary app | Skydive (12-15) is Mac-only |
| MS agent connectors / Copilot Actions / UFO2-3 | MCP connectors (Settings, File Explorer) / agent workspace / framework | — | Agent workspace = separate session | Preview; UFO last push 10-30 | None | Connectors: MCP via ODR proxy (preview) | — / MIT | Slow |
| Anthropic `computer_toolset_20260801` | 17 pixel/keyboard members, batched `tool_use` blocks | 1+ per step | Up to your executor | Yours to build | n/a (Claude only) | Your own loop | API | GA 2026-08-19 |
| Gemini CU | Built-in tool in Gemini 3.5 Flash API (pixels) | per step | Your executor | Windows app CU only in testing | n/a | API | API | Mac app CU shipped 11-19 |
| Community dsh plugins | Various | 1 batch (wwwort) to many | Mostly yes (UIA/messages) | Tiny | Built for DSH | PowerShell/Node/Python | MIT/BSD | 0-73 stars |

## 2. DeepSeek Harness cua-mcp / `cua_run_code` (DeepSeek's own surface)

**What it is**
- `dsh --profile cua-mcp` is a stdio MCP server exposing exactly three tools: `cua_get_api_reference`, `cua_run_code`
  and `cua_reset`. One connection owns one Agent, and programs keep app and window objects in memory between calls —
  [cua-mcp README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua-mcp/README.md).
- `cua_run_code` runs TypeScript as scoped REPL statements in a persistent Node environment, with a global `cua`
  object. It supports top-level `await`, and `inspect(...)` chooses which text and screenshots go back to the model —
  [cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md).
- API: `cua.findApps`, `cua.getApp(id)` (consent, then a background launch), `app.getWindows()`, `window.getAccessibilityTree({showDiff})`,
  `window.getScreenshot()`, `invoke(id)`, `setValue`, `performAction`, `selectText`, `click`, `typeText`, `paste`,
  `pressKey`, `scroll`, `drag`, `launchApp`, and `getActionSchema(action)` — [protocol.ts](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/src/protocol.ts).
- Python hook: the cua-mcp README shows `from deepseek_harness_runtime import resolve_bundled_launch_args` ("the
  Python runtime wheel"). I did not find that wheel on PyPI. PyPI `deepseek-harness` 0.3.1 is an unrelated
  third-party client.

**Disruption ladder** — [cua README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua/README.md)
- Level 4: background, with no restore, no focus and no system input. Prefer `invoke(id)`, which "never moves the
  pointer".
- Level 3: `window.show()`.
- Level 2: `app.activate()`.
- Level 1: `useSystemInput:true`.
- "Allow requests to use the system mouse and keyboard" is OFF by default. While it is off, the model never even sees
  the option.

**Windows specifics** — [cua-windows README](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua-windows/README.md)
- The helper is a .NET 10 exe. The npm package ships an Authenticode-signed win-x64 build.
- Accessibility reads default to 2000 nodes and depth 25. The helper polls every 25 ms.
- `showDiff:true` returns UIA change notifications instead of the full tree, which saves tokens on re-reads.
- Default input posts window messages without changing the foreground.
- **`typeText`, `paste` and `scroll` always send system input on Windows.**
- Background input has known gaps:
  - UWP keyboard does not work.
  - UWP/WPF/WinUI mouse (mouse-in-pointer) does not work.
  - Chromium-based apps "are known to work".
- Input-gap policy: system input first waits for the user to be quiet (`useSystemInput` waits 500 ms of quiet, max
  1000 ms, all events; `activate` waits 1000/4000 ms, keyboard). Otherwise the call fails with `USER_ACTIVE` or
  `INPUT_GAP_TIMEOUT`. This is safe while Eray games, but typing fails or waits rather than going through.
- Recent-activity watch: if the user touches a window the agent observed, the next model request gets a
  `<system-reminder>` saying so.

**Caveats**
- cua-mcp README: the Claude Code, dsh-mcp-client and Codex entries were "exercised against a real macOS desktop ...
  no client has driven a Windows desktop through this profile". The tested Windows route is the DSH Desktop app.
- Unattended use needs `DSH_CUA_CONSENT=allow`. `codex exec` refuses `cua_run_code` unless `approval_mode="approve"`.
- DeepSeek guide limits: Windows 11 x64 only (no WSL); a locked screen or UAC prompt blocks the agent; some system
  apps are not supported — [DeepSeek CU guide](https://api-docs.deepseek.com/guides/computer_use/).
- Release state: `dsh-v0.3.0-rc.2` (2026-12-14). Commit "move cua from experimental to builtin list" (#10309) landed
  2026-12-12, and a `cua-windows` fix (held system mouse release) on 12-14 —
  [releases](https://github.com/deepseek-ai/deepseek-harness/releases).
- Repo: MIT, about 295.5k stars, created 2026-08-13, last push 2026-12-14.

## 3. trycua Cua Driver

**What it is**
- "Background computer-use driver for any agents". It runs on macOS 14+, Windows and Linux.
- Install on Windows: `irm https://cua.ai/driver/install.ps1 | iex`.
- Python apps `import cua_driver`: in-process, Rust-backed through a UniFFI C ABI, no daemon needed.
- Agents use `cua-driver mcp` (optionally `--text-only`) —
  [cua-driver README](https://github.com/trycua/cua/tree/main/libs/cua-driver).
- PyPI `cua-driver` 0.73.7 (uploaded 2026-12-14), requires Python >=3.10, ships `win_amd64` and `win_arm64` wheels —
  [PyPI](https://pypi.org/project/cua-driver/).

**Batching and code-as-action (new since Oct-Nov 2026)** — [CHANGELOG](https://github.com/trycua/cua/blob/main/libs/cua-driver/rust/CHANGELOG.md), [SKILL.md](https://github.com/trycua/cua/blob/main/libs/cua-driver/rust/Skills/cua-driver/SKILL.md), [WORKFLOW.md](https://github.com/trycua/cua/blob/main/libs/cua-driver/rust/Skills/cua-driver/WORKFLOW.md)
- `run_steps({steps:[...], observe:{}})` runs a batch, stops at the first failure and returns only what changed. The
  skill says it is "the default way to act". It was renamed from `run_actions` in 0.35.0 (2026-10-12).
- `run_script({script})` runs sandboxed QuickJS JavaScript over the driver's `cua` API in one call, for loops,
  branches and retries.
  - On by default on macOS, Windows and Linux since 0.35.0 (2026-10-12).
  - Limits: wall time 30 s by default (max 120 s), 100 driver calls by default (max 500), 32 MiB heap.
- 0.45.0 (11-08): after two single actions in a row, the driver nudges the model with a ready-made `run_steps` call.
  0.48.0 (11-13) and 0.75.3 (12-11) refined window targeting.
- A `measure-batching.py` script counts how much of a recorded run used or could have used batching. Its input is the
  public "Scale AgentEnv dataset for Cua Driver Bench".

**Windows routing** — [WINDOWS.md skill](https://github.com/trycua/cua/blob/main/libs/cua-driver/rust/Skills/cua-driver/WINDOWS.md); [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- `delivery_mode:"background"` is the default and "never fronts and never raises/restacks".
  - A pixel click is first UIA hit-tested and Invoked. This works on UWP, WinUI3, Win11 Notepad and Calculator.
  - Otherwise it uses PostMessage.
- `"foreground"` means SendInput with a brief `SetForegroundWindow` and then a restore (about 40 ms of flash
  measured on Calculator).
  - The agent must choose it explicitly after a `background_unavailable` error.
  - It is needed for occluded targets, Chromium DOM content, WPF drag, terminals and canvases.
- The silent `dispatch:"auto"` fallback was removed to keep the no-foreground contract.
- `type_text` does a UIA read-back after typing.
- WebView2 inside a non-browser host (WhatsApp Desktop is such a host) is not treated like Edge. Typed browser
  mutation needs an exact binding; otherwise the action falls back to the UIA/pixel route or a refusal.
- Repo: MIT, about 35.9k stars, last push 2026-12-15.
  - Releases cua-driver-rs 0.76.1-0.76.3 on 12-15; 0.76.4 was merged 12-15.
  - Fixes landed 12-14/15, including "retry a missed lookup sooner" for `run_steps`/`run_script`.
  - It also contains a `cuabot` package flagged with known security issues (do not use).
- DeepSeek: "DeepSeek-V4.1-Flash-1214 works out of the box in other apps with built-in computer use, such as Codex and
  Cua Driver" — [DeepSeek CU guide](https://api-docs.deepseek.com/guides/computer_use/).

## 4. Microsoft Hybrid Computer Use (HCU): new, Oct-Nov 2026

- Paper [arXiv 2610.41432](https://arxiv.org/html/2610.41432v1) (2026-10-30); code at [microsoft/Hybrid-Computer-Use](https://github.com/microsoft/Hybrid-Computer-Use)
  (MIT, 111 stars, v1.0.0 on 10-30, v1.0.1 on 11-16, last push 11-26); docs at [site](https://microsoft.github.io/Hybrid-Computer-Use/).
- Three channels:
  - programmatic: shell and code;
  - AX: `apps`/`observe`/`find`/`act`;
  - GUI: one screenshot or zoom.
- `act` runs up to 64 ordered actions and wait steps in one call. It stops at the first failure and returns per-target
  effects and a diff.
- Windows backend: C# with UIA3 and Win32, behind a shared Go service.
- Entry points: an MCP stdio server, a CLI and a Python SDK.
- **Focus policy:** "CUA Driver prioritizes best-effort background input ... HCU prioritizes completing the requested
  action, using native AX operations or focused input as needed." This fails Lucy's no-focus-steal goal.
- **The only cross-surface comparison found.** Windows Agent Arena, 111 tasks, GPT-5.4 in Codex, Table 7:

  | Metric | Cua Driver | HCU |
  |---|---|---|
  | Score | 71.89% | 80.86% |
  | Mean steps | 24.45 | 17.35 |
  | Mean time | 344 s | 220 s |
  | Cost per task | $0.664 | $0.325 |

  - On OSWorld 1.0, an AX+programmatic-only HCU beat Cua Driver by 3.79 points with 21% fewer steps.
  - Models tested: GPT-5.4, Opus 5.5, Gemini 3.8 Flash and Grok 4.7. **No DeepSeek.**
- A lesson that carries over: batching plus in-call wait/verify plus a programmatic channel is what cuts steps.

## 5. Other candidates

**Windows-MCP (CursorTouch)**
- MIT, about 12.95k stars, v0.9.1 on 2026-12-02 (screenshot cap config, security fixes) and v0.9.0 on 11-22 —
  [releases](https://github.com/CursorTouch/Windows-MCP/releases).
- Requires Python >=3.14 ([PyPI](https://pypi.org/project/windows-mcp/)) and has PostHog telemetry on by default.
- Click and Type act at coordinates. The project's gate modes call them "tools that require desktop ownership", and
  v0.8.9 added "deliberate mouse takeover".
- Its only batching is MultiSelect/MultiEdit; there is no general batch.

**OpenAI Codex computer use**
- Windows since 2026-05-29 (app v26.527), foreground only: it "cannot run in the background" on Windows. Not in the
  EEA, UK or Switzerland at launch —
  [Kingy AI](https://kingy.ai/news/openai-just-brought-codex-computer-use-to-windows-what-pc-users-get-now/), [TechTimes](https://www.techtimes.com/articles/317531/20260601/openai-codex-computer-use-now-windows-foreground-takeover-europe-excluded.htm), [ChatGPT docs](https://learn.chatgpt.com/docs/computer-use).
- It lives in the ChatGPT desktop app and cannot be embedded.
- Known Windows bug: discovery fails with 0x80070003 — [forum](https://community.openai.com/t/computer-use-on-windows-fails-during-app-window-discovery-with-0x80070003/1389444).
- Skydive (2026-12-15) is ChatGPT voice-driven computer use, "5x faster", and starts acting while you are still
  talking. Mac only; Windows is "soon" —
  [madrobot](https://madrobot.blog/2026/12/15/openai-skydive-chatgpt-computer-use/).
- Community wrappers drive `codex-computer-use.exe` from DSH:
  - [gxpppp/dsh-computer-use](https://github.com/gxpppp/dsh-computer-use): 2 stars, last push 09-30.
  - [Aruir/dsh-pc-use](https://github.com/Aruir/dsh-pc-use): 0 stars, last push 10-26.
  - Both reuse a proprietary binary, so they are fragile.

**Microsoft first-party**
- Agent connectors (MCP servers in the On-Device Registry, behind an MCP proxy) and the built-in File Explorer and
  System Settings connectors were in public preview from Ignite 2025.
- Copilot Actions runs in a separate "agent workspace", Insider/Labs only. I found no GA in 2026 —
  [MS support](https://support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features), [dev page](https://developer.microsoft.com/sr-latn-rs/windows/agentic/).
- UFO (UFO2/UFO3 Galaxy): MIT, about 10.2k stars, last push 2026-10-30. It is a framework, not a library.

**Anthropic `computer_toolset_20260801`**
- GA on 2026-08-19 with 17 members; several `tool_use` blocks come back per response; no beta header —
  [docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool).
- It is mandatory for the 5.5-generation models on the Claude API. **Sonnet 4.6 (the Bedrock backup) still uses
  `computer_20251124` with the beta header** (see `frontier_agents.md` §5).
- It is a pixel/keyboard contract: background operation depends entirely on your executor.

**Gemini**
- Computer use is a built-in tool in the Gemini 3.5 Flash API (June 2026, pixels) —
  [Google blog](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-computer-use-gemini-3-5-flash/).
- Gemini Mac app computer use rolled out on 2026-11-19 — [9to5Google](https://9to5google.com/2026/11/19/gemini-mac-computer-use/).
- The Windows app (2026-09-11) has computer use only in tester builds.

**Community DSH / Windows MCPs** (stats 2026-12-15)

| Repo | Stars | Last push | Notes |
|---|---|---|---|
| [wwwort/dsh-win-computer-use](https://github.com/wwwort/dsh-win-computer-use) | 1 | 09-19 | `steps` batch, 3 input layers |
| [xushengqiong-ship/dsh-computer-use](https://github.com/xushengqiong-ship/dsh-computer-use) | 2 | 11-15 | |
| [988hj7tczd-oss/dsh-computer-use](https://github.com/988hj7tczd-oss/dsh-computer-use) | 73 | 12-14 | Built on cua-driver |
| [Hutusion/dsh-cua](https://github.com/Hutusion/dsh-cua) | 9 | 11-21 | Python, `uvx dsh-cua`, 19 tools, UIA first; a cross-session arbiter "yields while you are actually using the computer" |
| [shanselman/FlaUI-MCP](https://github.com/shanselman/FlaUI-MCP) | 122 | 12-01 | |
| [iFurySt/open-computer-use](https://github.com/iFurySt/open-computer-use) | 3.3k | 12-13 | Open alternative to Codex CU; macOS, Linux and Windows |

These are good blueprints but risky dependencies.

## 6. Has anyone benchmarked DeepSeek 1214 across surfaces?

**No.** I found no public comparison of 1214 on DSH CUA vs Cua Driver vs pixel tools.

What exists:
- DeepSeek's own number: OSWorld V2.1 offline subset (82 tasks) = **83.3**, up from 74.9 for 1017. Opus 5.5 scores
  87.2 and GPT-6.2 Sol 75.5 in the same table. The harness used for OSWorld is **not stated**; coding benchmarks used
  the Claude Code harness —
  [HF model card](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214), [table via Aleinikov](https://www.alekseialeinikov.com/en/blog/topics/ai/deepseek-v4-1-flash-1214-computer-use-benchmarks-pricing), [madrobot](https://madrobot.blog/2026/12/14/deepseek-v4-1-flash-1214-computer-use/).
- The 1214 release note says 1214 "can operate the computer in the background". It lists the DeepSeek Harness, Codex,
  Claude Code and OpenCode frameworks and the DSH CUA, Trycua and Codex CUA backends. It stresses parallel tool calls
  that cut round trips — [DeepSeek updates](https://api-docs.deepseek.com/updates/).
- Vals CUA-bench Work (snapshot 12-02) has only **1017** (5.00%, last of 7); 1214 is not yet listed —
  [Vals](https://www.vals.ai/benchmarks/cua_work).
- A third-party blog warns to expect 15-35 observation turns on multi-window office/browser flows, with about $0.10
  per 30-step loop off-peak. That is an estimate, not a measurement.
- The HCU paper (section 4) is the only surface-vs-surface study, and it used no DeepSeek.

## 7. Fit for Lucy's five everyday tasks (inference)

**Volume, open app, Settings toggle**
- Programmatic channel first: Core Audio (pycaw), `ms-settings:` URIs, launching by AUMID.
- Then a UIA Toggle/Invoke in the background. Both DSH (`invoke`) and Cua Driver (background UIA) do this without
  focus.
- HCU's data shows the programmatic channel cuts steps the most.

**Notepad type + save**
- Cua Driver: background `type_text` works on Win11 Notepad, with read-back.
- DSH: `typeText` is always system input on Windows. Either use `setValue` (if the RichEdit document exposes
  ValuePattern) or accept foreground plus the quiet-gap wait.

**WhatsApp Desktop (WebView2)**
- The hardest case on every surface: Chromium DOM keyboard input generally needs foreground (Cua Driver docs).
- Expect a brief foreground flash. Alternatively, prefill with the `whatsapp://send?phone=…&text=…` URI and then do
  one Enter or Send invoke.

**One model call**
- Realistic only with code-as-action (`cua_run_code` or `run_script`) or a batch (`run_steps`) that includes an
  in-call verify. Plan on 1 call plus 0-1 verification calls.

## 8. Verdict

1. **DSH cua-mcp `cua_run_code`**, mounted from Python as a stdio MCP subprocess.
   - It is the surface 1214 was trained on, and it is code-as-action, so a whole task fits in one program.
   - It is UIA-first and background by default; keep system input OFF so it can never take his mouse.
   - It is MIT and DeepSeek-maintained, with daily commits.
   - Risks:
     - Windows via cua-mcp is untested by DeepSeek.
     - typeText/paste/scroll on Windows need the foreground.
     - It needs Node + `@deepseek-ai/dsh` (RC).
   - Prove it on his five tasks before switching over.
2. **Runner-up: Cua Driver.**
   - The strongest Windows background engineering.
   - In-process Python wheel.
   - `run_steps` and `run_script` (JS code-as-action).
   - Officially works with 1214.
   - Pick it if DSH on Windows breaks.
   - Also the better choice if the Sonnet backup needs a single shared driver.
3. Ideas to borrow, not adopt: HCU-style wait/verify steps inside a batch, plus a programmatic channel.
4. Avoid:
   - Codex CU: foreground-only and not embeddable.
   - Windows-MCP: Python 3.14, real input.
   - Copilot Actions / connectors: preview only.
   - Gemini desktop CU: not on Windows.
   - UFO2/3: a framework, stale.
   - Codex-helper wrappers.
   - Tiny dsh plugins as dependencies.
