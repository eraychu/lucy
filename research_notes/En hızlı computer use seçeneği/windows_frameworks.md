# Open-source Windows desktop agent frameworks and drivers (as of 2026-12-15)

Scope: what a Python 3.12 app on Windows 11 can reuse to operate the PC fast and reliably. Repo stats were read from
the GitHub API on 2026-12-15. Paper numbers are from 2025 papers unless marked otherwise.

## Q1. How each one perceives, acts, avoids stealing mouse/focus, and batches actions

### Takeaway
The fast, non-intrusive designs share one pattern: read the UIA (and MSAA) tree, act through UIA patterns
(Invoke/Value/Toggle/ExpandCollapse) or window messages, capture covered windows with PrintWindow or
Windows.Graphics.Capture, and use real input (SendInput) only when a target ignores messages (Chromium content,
canvases, games, WPF drags). Only UFO2 (speculative multi-action) and the wwwort DeepSeek-harness plugin (a `steps`
array) run several actions per model round trip. Agent S3, UI-TARS and OmniParser-based agents read pixels and drive
the real mouse/keyboard.

### Cited Findings

**Microsoft UFO2 (UFO²) / UFO3 Galaxy**
- Each AppAgent combines three inputs: screenshots, UIA metadata (control type, label, hierarchy, enabled state) and
  Set-of-Mark labels drawn on the screenshot. These become one structured observation — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- Hybrid control detection merges UIA with OmniParser-v2 vision parsing. After merging, 27.9% (WAA) and 56.7%
  (OSWorld-W) of OmniParser-v2 detections are dropped as overlaps with UIA. OmniParser "recovers nonstandard or
  custom elements" — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- The "Puppeteer" executor chooses a GUI action or an app API call (for example COM APIs for Word, Excel and
  PowerPoint) for each step. Developers can register new APIs — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- Speculative multi-action runs in three stages. (1) One LLM query predicts several actions, each with a target
  control, an operation and a rationale. (2) Before each action, UIA checks preconditions (`is_enabled()`,
  `is_visible()`). (3) Actions run in order and stop early when a check fails, then the partial results are
  reported — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- Non-intrusion: the Picture-in-Picture (PiP) interface runs the agent in a separate session over Windows RDP
  loopback. Apps in it inherit the user's identity, credentials and settings, so the user's own mouse and keyboard are
  never taken — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- UFO³ "Galaxy" (released 2025-11) is a multi-device orchestrator built on DAG "TaskConstellation" workflows and
  MCP-enabled device agents. UFO² is still the single-Windows-agent path in the same repo —
  [microsoft/UFO README](https://github.com/microsoft/UFO)

**Cua Driver (trycua/cua)**
- Windows background computer use launched in 2026: a third-party write-up dates it 2026-03-21, and the official
  blog post is dated 2026-05-27. It covers Claude Code, Codex, Hermes and any MCP or CLI agent loop —
  [Cua blog](https://cua.ai/blog/inside-windows-computer-use); [DEV write-up](https://dev.to/gentic_news/cua-driver-brings-background-computer-use-to-windows-35pf)
- Perception:
  - Pixels: PrintWindow/GDI first. When UWP, WinUI or DirectComposition windows come back black, it falls back to
    Windows.Graphics.Capture, which reads a window's DWM frame even when the window is covered. Screen BitBlt is the
    last resort and is flagged when the window was occluded.
  - Tree: UIA with cache requests. For CoreWindow/UWP apps it walks from the desktop root and filters by PID. For
    VCL/SAL (LibreOffice) apps, whose UIA hangs, it uses MSAA (oleacc.dll).
  - [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- Action routing:
  - UIA Invoke/Toggle/Value/RangeValue/ExpandCollapse first.
  - A pixel click is first hit-tested with UIA and invoked through accessibility. On a canvas, video or WebGL surface
    it falls through to Win32 input.
  - Default dispatch is "background" (UIA + PostMessage). It returns `background_unavailable` rather than silently
    stealing the foreground, and the caller can choose `dispatch:"foreground"` for that one action.
  - Chromium coordinate clicks, GTK buttons, VCL accelerator keys and WPF drags need the system input queue
    (SendInput).
  - [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- It paints a separate synthetic cursor (a click-through layered window) with its own `cursor_id`, kept apart from
  the physical pointer. A daemon in the interactive session avoids Session-0 blindness —
  [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- Tool surface: there is no standalone screenshot tool. `get_window_state` returns tree + screenshot,
  `get_desktop_state` a full-display shot, and `zoom` a crop —
  [cua-driver README](https://github.com/trycua/cua/tree/main/libs/cua-driver)
- I found no multi-action batch tool in the cua-driver README or blog.

**wwwort/dsh-win-computer-use (DeepSeek Harness plugin)**
- One batch tool runs a whole find → click → type → wait → screenshot sequence in a single request. `find` with
  `as:"ref"` stores a control so later steps address the control, not pixels. The screenshot comes back inline in the
  same call — [repo README](https://github.com/wwwort/dsh-win-computer-use)
- Three input layers:
  - Layer 1 (no focus), UIA: click via Invoke/SelectionItem/Toggle/ExpandCollapse; type via `ValuePattern.SetValue`.
  - Layer 2 (no focus, legacy controls), Win32 messages: `BM_CLICK` or `WM_LBUTTONDOWN+UP`; `WM_SETTEXT`, verified by
    reading the control back.
  - Layer 3 (borrows the desktop), real input: `SetCursorPos` + `mouse_event`, `SendInput` per character, and
    `keybd_event`.
  - Screenshots use `PrintWindow(PW_RENDERFULLCONTENT)` and work on covered windows.
  - [repo README](https://github.com/wwwort/dsh-win-computer-use)
- `mode:"background"` refuses rather than taking the screen. After physical input it restores the previous
  foreground window and cursor position — [repo README](https://github.com/wwwort/dsh-win-computer-use)
- Known limits — [repo README](https://github.com/wwwort/dsh-win-computer-use):
  - `key` has no background implementation.
  - Chromium render widgets ignore `WM_SETTEXT`.
  - Chromium window activation does not give keyboard focus, so `type`/`key` take an x/y point and click it first.
- A warm background engine keeps the PowerShell/UIA setup alive and retires after 10 minutes idle —
  [repo README](https://github.com/wwwort/dsh-win-computer-use)

**xushengqiong-ship/dsh-computer-use (v1.4.0)**
- `computer_inspect` reads the UIA element tree (type, name, bounds, can-invoke, can-set-value, text) —
  [repo README](https://github.com/xushengqiong-ship/dsh-computer-use)
- Two channels. `computer_act` (background) uses UIA patterns and window messages: the cursor does not move, no focus
  is needed, and it cannot reach canvases or games. `computer_input` (foreground) uses real
  `mouse_event`/`keybd_event`: it moves the cursor and does reach canvases and games —
  [repo README](https://github.com/xushengqiong-ship/dsh-computer-use)
- Windows 10/11 is the only platform verified on real hardware, with occlusion-safe screenshots. The macOS and Linux
  providers are read-only by design. It is written in Node: `koffi`, `pngjs` —
  [repo README](https://github.com/xushengqiong-ship/dsh-computer-use)
- I found no batch tool. Each tool call is one action.

**988hj7tczd-oss/dsh-computer-use**
- A cross-platform plugin layered on cua-driver. It runs "observe → decide → guarded action", rejects actions
  without a fresh observation snapshot, and clicks with cua-driver's separate virtual cursor —
  [repo README](https://github.com/988hj7tczd-oss/dsh-computer-use)

**Windows-MCP (CursorTouch)**
- Perception: the accessibility tree, built on demand for each tool call. `Snapshot` returns interactive element ids
  and scrollable regions, with optional screenshots (`use_vision=True`) and DOM mode for Chrome, Edge and Firefox.
  Vision is optional and needs no CV or fine-tuned model —
  [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP)
- Actions: `Click` is "click on the screen at the given coordinates". `Move` moves the mouse pointer. Its gate
  modes call Click, Type, Scroll, Move and Shortcut "tools that require desktop ownership", which suggests real input
  — [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP)
- Partial batching: `MultiSelect` and `MultiEdit` fill or select several fields in one call, with "bulk
  label-to-coordinate resolution". There is no general multi-step batch —
  [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP)

**Agent S3 (Simular)**
- Screenshot-only perception: the README example passes `pyautogui.screenshot()` as the observation. `OSWorldACI`
  grounds actions with a grounding model (UI-TARS-1.5-7B recommended) and "translates agent actions into executable
  python code", which runs with `exec` (pyautogui), so it uses the real mouse and keyboard —
  [Agent S3 README](https://github.com/simular-ai/Agent-S/blob/main/gui_agents/s3/README.md)
- An optional local coding environment (`--enable_local_env`) lets the agent run Python or Bash instead of GUI
  steps. The paper describes a coding-agent inner loop for bulk operations —
  [Agent S3 README](https://github.com/simular-ai/Agent-S/blob/main/gui_agents/s3/README.md); [Agent S3 paper](https://arxiv.org/html/2510.02250v2)
- Behavior Best-of-N runs parallel rollouts. The paper says live-desktop runs without isolation break the
  independence assumption, so it needs VMs or snapshots — [Agent S3 paper](https://arxiv.org/html/2510.02250v2)
- Designed for a single monitor —
  [Agent S3 README](https://github.com/simular-ai/Agent-S/blob/main/gui_agents/s3/README.md)

**OmniParser v2 (Microsoft)**
- Pure-vision screen parser: icon detection plus captions turn a screenshot into a set of elements. OmniTool
  controls a Windows 11 VM with OmniParser plus a vision model of your choice —
  [OmniParser-v2.0 model card](https://huggingface.co/microsoft/OmniParser-v2.0)
- It is a perception component, not an actor.

**UI-TARS / UI-TARS-2 / UI-TARS-desktop (ByteDance)**
- A native end-to-end GUI model: screenshot in, action out. The desktop app's local operator package is
  `@ui-tars/operator-nut-js` (nut.js, real mouse and keyboard). It also offers remote computer and browser operators
  — [UI-TARS-desktop repo](https://github.com/bytedance/UI-TARS-desktop); [operator package.json](https://github.com/bytedance/UI-TARS-desktop/blob/main/packages/ui-tars/operators/nut-js/package.json)

**pywinauto / uiautomation / FlaUI**
- pywinauto: "Windows GUI Automation with Python (based on text properties)" —
  [pywinauto](https://github.com/pywinauto/pywinauto)
- yinkaisheng/Python-UIAutomation-for-Windows (`uiautomation`): a Python UIA wrapper —
  [repo](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows)
- FlaUI: a .NET (C#) UI automation library —
  [FlaUI](https://github.com/FlaUI/FlaUI)
- These are the building blocks: tree plus patterns. They have no LLM loop and no batching of their own.

**Microsoft first-party (Windows agentic platform)**
- "Agent workspace" is a separate, contained environment where agents work on apps and files in the background,
  under dedicated agent accounts. Copilot Actions (Copilot Labs, Windows Insiders) uses it. It is experimental —
  [Microsoft Support: Experimental agentic features](https://support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features)
- "Agent connectors" are MCP servers registered in the Windows On-Device Registry (ODR). An MCP proxy handles
  authentication and auditing. Built-in connectors for File Explorer and System Settings are in public preview, and
  the wider platform is in private preview —
  [Windows developer: agentic platform](https://developer.microsoft.com/sr-latn-rs/windows/agentic/); [Windows Experience blog, Ignite 2025](https://blogs.windows.com/windowsexperience/2025/11/18/ignite-2025-windows-at-the-frontier-of-work/)

### Inferences
- For "don't steal Eray's mouse", there are two proven designs. Per-action background routing (Cua Driver, the dsh
  plugins) works in his live session. A separate session (UFO2 PiP/RDP loopback, Windows agent workspace) isolates
  the agent completely, but the agent then cannot act on the windows Eray is looking at.
- Paint's drawing canvas exposes no UIA patterns, so drawing strokes almost certainly needs the foreground/SendInput
  path. Menus, the ribbon and the Save dialog can go through Invoke/Value in the background.

### Gaps
- I did not verify that Windows-MCP's Click/Type use SendInput/pyautogui (as opposed to UIA patterns); I inferred it
  from the README wording.
- I found no public source code or docs describing how Copilot Actions perceives and acts (UIA vs vision), and no
  2026 GA announcement.
- I did not check whether the UFO2 codebase exposes speculative multi-action as a config switch. The paper
  describes it; the code was not inspected.

## Q2. Measured results: WAA / OSWorld scores, step counts, latency

### Takeaway
UFO2's speculative multi-action keeps the success rate and cuts average steps by about 10% on WAA and up to ~51% on
OSWorld-W. LLM inference dominates its latency (~10 s per call, ~1 min per task). The strongest single measured
speedup in this set is the wwwort batch tool: an 8-action task in one model request and 1.4 s of engine time, with
40–100 ms per action. Accuracy leaders in 2026 are screenshot agents: Agent S3 at 50.2% on WAA (56.6% with
best-of-3), and secondary sources put the top WAA score at about 61%.

### Cited Findings
- **UFO2 Table 1** (success rate):

  | Agent | WAA | OSWorld-W |
  |---|---|---|
  | UFO2 + GPT-4o | 27.9% | 28.6% |
  | UFO2 + o1 | 30.5% | 32.7% |
  | UFO2-base + GPT-4o (UIA only, no extras) | 23.4% | 16.3% |
  | OpenAI Operator | 20.8% | 14.3% |
  | Agent S (GPT-4o) | 18.2% | 12.2% |

  — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- **UFO2 Table 7** (speculative vs single action; SR / average completion steps):

  | Model | Mode | WAA SR | WAA ACS | OSWorld-W SR | OSWorld-W ACS |
  |---|---|---|---|---|---|
  | GPT-4o | single | 23.4% | 10.00 | 22.4% | 13.30 |
  | GPT-4o | speculative | 23.4% | 8.78 | 24.5% | 7.40 |
  | o1 | single | 25.3% | 9.95 | 24.5% | 6.80 |
  | o1 | speculative | 24.7% | 8.85 | 26.5% | 3.30 |

  The authors summarise this as "cutting the average steps—by up to 10% on WAA and an impressive 51.5% on
  OSWorld-W" — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- UFO2 case study: center-aligning a Word heading (select text + click Center) took one LLM call instead of two —
  [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- **UFO2 Table 5** (27 Office tasks, 12 hand-written COM APIs):

  | Model | GUI-only SR / ACS | GUI+API SR / ACS |
  |---|---|---|
  | GPT-4o | 16.3% / 13.8 steps | 22.4% / 12.9 steps |
  | o1 | 16.3% / 16.0 steps | 24.5% / 6.6 steps |

  — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- UFO2 latency — [UFO2 paper](https://arxiv.org/html/2504.14603v2):
  - LLM inference averages "around 10 seconds per inference" and dominates.
  - Excluding inference, UFO2-base needs about 10 s per step. Hybrid detection (OmniParser-v2) adds about 1 s per
    step.
  - Tasks take "approximately 1 minute per task", and complex ones take 1–2 minutes.
- UFO2 hybrid detection (Table 3): UIA-only 25.3% vs hybrid 27.9% on WAA (o1). OmniParser-only did worse on
  OSWorld-W (14.3% vs 24.5% UIA-only, o1) — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- **wwwort dsh-win-computer-use** (the author's readings from DeepSeek Harness logs, not an independent benchmark) —
  [repo README](https://github.com/wwwort/dsh-win-computer-use):
  - An 8-action task needs 8+ model requests with one tool call per action, and 1 request with the batch tool.
  - That saves about 3.06M context tokens (88%).
  - Engine startup is ~800 ms per call unbatched (≈6.4 s for 8 calls). Batched it is ~800 ms once, then 40–100 ms
    per action.
  - Wall clock: "1 call, 1.4 s of engine time, target window never in the foreground".
  - Merging tools grew the schema from 4,149 to 6,977 characters. The author argues this is worth it because one
    avoided retry outweighs the larger prefix.
  - The same README also measured delegating to a subagent: 19% more costly than one direct batch call when the main
    agent can specify the task without looking.
- **Windows-MCP** claims 0.2–0.5 s between actions, excluding LLM inference —
  [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP). The mcp.so listing says 4–8 s; I found no
  explanation for the gap — [mcp.so](https://mcp.so/server/Windows-MCP/CursorTouch)
- **Agent S3 Table 2** (OSWorld, GPT-5, 100 steps) — [Agent S3 paper](https://arxiv.org/html/2510.02250v2):

  | Agent | SR | LLM calls/task | Time/task |
  |---|---|---|---|
  | Agent S2 | 48.8% | 73.62 | 2366.8 s |
  | Agent S3 | 62.6% | 35.12 (−52.3%) | 891.2 s (−62.4%) |

- Agent S3 on WAA (Table 6): 49.0% at 50 steps and 50.2% at 100 steps. bBoN (N=3) reaches 54.1% and 56.6%;
  UI-TARS-1.5 reaches 42.1% at 100 steps — [Agent S3 paper](https://arxiv.org/html/2510.02250v2)
- The newer README says S3 alone reaches 66% on OSWorld at 100 steps, and 72.6% with bBoN. The paper says 62.6% and
  69.9% — [Agent S3 README](https://github.com/simular-ai/Agent-S/blob/main/gui_agents/s3/README.md); [Agent S3 paper](https://arxiv.org/html/2510.02250v2)
- **UI-TARS-2** (2025-09): 47.5% OSWorld, 50.6% WAA, 73.3% AndroidWorld, 88.2% Online-Mind2Web —
  [UI-TARS-2 report](https://arxiv.org/abs/2509.02544)
- **OmniParser v2**: 0.6 s/frame on A100 and 0.8 s on an RTX 4090 (60% faster than v1). 39.6% average on
  ScreenSpot Pro (with GPT-4o) — [OmniParser-v2.0 model card](https://huggingface.co/microsoft/OmniParser-v2.0)
- **WAA top score**: a secondary summary reports VLAA-GUI (Gemini 3 Flash) at 60.4% (50 steps) and 61.0% (100
  steps), against a human baseline of 74.5%. This was not verified against the paper —
  [EmergentMind WAA topic](https://www.emergentmind.com/topics/windowsagentarena-waa); [Benchmarklist WAA](https://benchmarklist.com/benchmarks/windows_agent_arena/)

### Inferences
- UFO2's step savings are modest on WAA (~10%) and large on OSWorld-W, where multi-step Office sequences are common.
  A Paint task is closer to the second case: a predictable sequence of tool select, drag, color pick and save.
- Agent S3's 62% time cut came from dropping hierarchical planning and adding a coding path, not from faster
  actions. At about 25 s per LLM call (891 s / 35 calls) it is far too slow for a live companion.

### Gaps
- I found no published per-step latency for Cua Driver, UI-TARS-desktop or Agent S3 on a local Windows desktop.
- I found no official, maintained WAA leaderboard for 2026. Benchmarklist lists only Navi and human.
- UFO2 has no published wall-clock comparison of speculative vs single mode, only step counts.

## Q3. License, maturity, Python usability, ease of embedding

### Takeaway
For a Python 3.12 app, the easiest strong pieces are:
- the Cua Driver Python SDK (`cua_driver`, in-process native bindings, MIT), or cua-driver as an MCP/CLI subprocess;
- direct UIA via `uiautomation`/`comtypes`, adopting the wwwort layered design and batch protocol as a pattern.

Windows-MCP needs Python 3.14+ and sends telemetry by default. UFO2 is a full multi-agent framework, not a library.
Agent S3 and UI-TARS are screenshot agents that need a grounding model.

### Cited Findings

| Project | License | Stars | Last push | Language |
|---|---|---|---|---|
| [microsoft/UFO](https://github.com/microsoft/UFO) | MIT | ~10.2k | 2026-10-30 | Python |
| [trycua/cua](https://github.com/trycua/cua) | MIT | ~35.9k | 2026-12-15 | Rust |
| [CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP) | MIT | ~13.0k | 2026-12-14 | Python |
| [simular-ai/Agent-S](https://github.com/simular-ai/Agent-S) | Apache-2.0 | ~13.2k | 2026-12-14 | (Swift listed as top language) |
| [bytedance/UI-TARS-desktop](https://github.com/bytedance/UI-TARS-desktop) | Apache-2.0 | ~39.6k | 2026-10-09 | TypeScript |
| [microsoft/OmniParser](https://github.com/microsoft/OmniParser) | CC-BY-4.0 on GitHub; README badge says MIT | ~25.7k | — | — |
| [pywinauto](https://github.com/pywinauto/pywinauto) | BSD-3 | ~6.5k | 2026-11-08 | Python |
| [yinkaisheng uiautomation](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows) | Apache-2.0 | ~3.6k | 2026-06-02 | Python |
| [FlaUI](https://github.com/FlaUI/FlaUI) | MIT | ~3.2k | — | C#/.NET |
| [wwwort/dsh-win-computer-use](https://github.com/wwwort/dsh-win-computer-use) | BSD-3 | 1 | created and last pushed 2026-09-19 | PowerShell |
| [xushengqiong-ship/dsh-computer-use](https://github.com/xushengqiong-ship/dsh-computer-use) | MIT | 2 | 2026-11-15 | JavaScript |
| [988hj7tczd-oss/dsh-computer-use](https://github.com/988hj7tczd-oss/dsh-computer-use) | MIT | 73 | 2026-12-14 | JavaScript |

Further details:
- UFO: the repo has moved its headline to UFO³ Galaxy, with UFO² as the Windows agent —
  [UFO README](https://github.com/microsoft/UFO)
- OmniParser: the newer icon detector is MIT; earlier Ultralytics-based detectors keep AGPL; caption models are MIT —
  [OmniParser README](https://github.com/microsoft/OmniParser)
- Cua Driver usage — [cua-driver README](https://github.com/trycua/cua/tree/main/libs/cua-driver):
  - Python apps `import cua_driver`, which calls the in-process native runtime through UniFFI bindings over a
    versioned C ABI. No daemon is needed for direct application use.
  - Agents use `cua-driver mcp` or `cua-driver call`.
  - Wheels ship with each Rust release.
- Cua Driver install is a PowerShell one-liner. `cua-driver doctor` and `status` check health —
  [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- Windows-MCP setup — [Windows-MCP README](https://github.com/CursorTouch/Windows-MCP):
  - Requires Python 3.14+; installs with `uvx windows-mcp`.
  - Anonymous PostHog telemetry is on by default (`ANONYMIZED_TELEMETRY=true`).
  - Stated limits: it cannot select parts of a paragraph's text and cannot play games.
- The trycua/cua repo flags its `cuabot` package as having known security issues —
  [trycua/cua](https://github.com/trycua/cua) (via search summary)
- Agent S is pip-installable (`gui-agents`). The S3 README now recommends "gpt-6.1-sol" plus UI-TARS-1.5-7B
  grounding served at a local HF endpoint — [gui-agents on PyPI](https://pypi.org/project/gui-agents);
  [Agent S3 README](https://github.com/simular-ai/Agent-S/blob/main/gui_agents/s3/README.md)
- The xushengqiong plugin is Node (`koffi`, `pngjs`) and installs as a DeepSeek Harness bundle. The wwwort plugin is
  a PowerShell/UIA engine —
  [xushengqiong README](https://github.com/xushengqiong-ship/dsh-computer-use); [wwwort README](https://github.com/wwwort/dsh-win-computer-use)

### Inferences
- The dsh plugins are tiny, young community projects (1–73 stars). They are good blueprints but risky dependencies.
  Their designs (layered input, ref-addressed steps, batch array, inline verify) port well to Python with
  `uiautomation`/`comtypes` plus `ctypes` for PostMessage, PrintWindow and SendInput.
- Windows-MCP cannot be imported into a Python 3.12 process because it needs 3.14+. It can run as a separate MCP
  server via uvx.
- UFO2 is MIT and Python, but embedding it means adopting its HostAgent/AppAgent framework and config. Lifting the
  ideas (speculative validate-then-execute, COM APIs) is cheaper than lifting the code.

### Gaps
- I did not verify which Python versions the `cua_driver` wheels support (3.12 or not), or whether the Python SDK
  exposes the full Windows routing (background dispatch, WGC capture).
- No reliability or crash data was found for any of these drivers on real user desktops.

## Q4. Which pieces give the biggest speedup for an agent doing 13–18 screenshot→model→single-action rounds (~3 s each) on a simple Paint task

### Takeaway
The round trip is the cost, not the action. Today's run is ~40–54 s (13–18 × ~3 s). Measured evidence points to
three changes:
1. Batch many UIA-addressed steps into one model call: an 8-action task in 1 request and 1.4 s of engine time
   (wwwort).
2. Validate each step with cheap UIA state checks instead of a new screenshot and model call (UFO2's speculative
   execution).
3. Use high-level primitives or APIs where possible (UFO2 GUI+API: 16.0 → 6.6 steps with o1).

Together these could plausibly bring a simple Paint task to 2–4 model rounds. That is an inference, not a measured
result.

### Cited Findings
- Batching: "8+ model requests" becomes "1 model request". Per-action engine cost is 40–100 ms, and the screenshot
  is returned inline in the same call — [wwwort README](https://github.com/wwwort/dsh-win-computer-use)
- Speculative multi-action with UIA precondition checks and early exit keeps the success rate while cutting steps by
  up to 51.5% (OSWorld-W) — [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- API actions collapse GUI sequences: o1 went from 16.0 to 6.6 average steps on Office tasks —
  [UFO2 paper](https://arxiv.org/html/2504.14603v2)
- Addressing controls by UIA ref instead of pixel coordinates removes the screenshot needed to compute positions —
  [wwwort README](https://github.com/wwwort/dsh-win-computer-use)
- Canvases, video and WebGL surfaces fall through to Win32/SendInput input. Background PostMessage is dropped by
  some targets — [Cua blog](https://cua.ai/blog/inside-windows-computer-use)
- Vision parsing costs ~0.6–0.8 s per frame on a big GPU (OmniParser v2). UFO2 measured that it adds ~1 s per step —
  [OmniParser-v2.0 card](https://huggingface.co/microsoft/OmniParser-v2.0); [UFO2 paper](https://arxiv.org/html/2504.14603v2)

### Inferences
Ranked by expected gain for a Python 3.12 companion agent:
1. **A batch "steps" tool**, modelled on wwwort and extended with UFO2-style per-step UIA validation and early exit.
   The model plans the whole Paint sequence from one tree/screenshot read; the driver runs it locally and returns one
   final screenshot plus a per-step status. This attacks the round count directly (13–18 → ~2–4).
2. **UIA-first actions** (Invoke/Value/Toggle/ExpandCollapse via `uiautomation`/`comtypes`) for the ribbon, menus and
   the Save dialog. These run in the background and need no coordinates. Use SendInput only for canvas strokes,
   via a single `drag path` primitive that draws a whole shape in one step.
3. **Covered-window capture** (PrintWindow → Windows.Graphics.Capture fallback), so verification needs no foreground
   swap and is cheap enough to run only at the end of a batch.
4. **Program paths instead of GUI** where the end state allows it, for example generating the image with code and
   opening it in Paint. This is the Agent S3 coding-agent idea and UFO2's API path.
5. Skip OmniParser and other vision parsers on the hot path: they add ≥0.6–1 s per frame and need a GPU. Keep them as
   a fallback for UIA-blind custom UIs.
6. Cua Driver is the most complete ready-made router: UIA/MSAA/PostMessage/SendInput, WGC capture, a synthetic
   cursor, MIT license and a Python SDK. Reusing it instead of hand-rolling the routing would save the most
   engineering, but it does not batch actions. The batch layer would still be ours.

### Gaps
- None of these projects reports measurements on MS Paint specifically. I found no data on whether Windows 11
  Paint's canvas accepts PostMessage mouse input in the background.
- The UFO2 and wwwort speedups were measured on different tasks and models. No head-to-head benchmark of batching vs
  single-step on the same Windows tasks exists in these sources.
