# DeepSeek Harness (DSH) computer use — deep dive (2026-12-15)

Sources read: repo `deepseek-ai/deepseek-harness` master @ 5cbf6b8 (2026-12-14), sparse-cloned docs; npm registry; PyPI;
GitHub Discussions (issues are disabled on the repo, bugs go to Discussions); api-docs.deepseek.com/guides/computer_use.
Not installed or run here, so every latency/behaviour claim below is from docs and reports, not our machine.

Key URLs
- Repo: https://github.com/deepseek-ai/deepseek-harness (MIT, ~296k stars, "developer preview ... THERE WILL BE COMPATIBILITY-BREAKING CHANGES")
- Subsystem doc: https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/computer-use.md
- User guide (MCP): https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/computer-use-mcp.md
- User guide (in-DSH): https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/computer-use.md
- MCP server package: https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua-mcp/README.md
- Windows provider: https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/computer-use/cua-windows/README.md
- Windows guidance source: packages/computer-use/cua-windows/src/guidance.ts
- Expected MCP surface (test fixtures): apps/cli/tests/profiles/cua-mcp/expected/{tools.json,instructions.txt,reference.md}
- DeepSeek API guide: https://api-docs.deepseek.com/guides/computer_use
- Releases: https://github.com/deepseek-ai/deepseek-harness/releases (tags only, no assets)

## 1. Install on Windows 11 x64

- Versions: npm `@deepseek-ai/dsh` dist-tag `latest` = `0.3.0-rc.2`, published 2026-12-14T08:54Z (rc.1 2026-12-12).
  **Every GitHub release is marked prerelease**; tags dsh-v0.3.0-rc.2 (12-14), rc.1 (12-12), 0.3.0-alpha.1 (12-11),
  0.2.3-alpha.4 (12-05)... Cadence: a new build every 2-5 days.
- Node: `engines.node = "^24.22.3 || >=26.13.1"` (Eray has v26.13.1 -> OK).
- Binary: `dsh` (npm `bin: { dsh: lib/bin.js }`). Native helper: `dsh-cua-windows.exe`.
- .NET: none needed for npm/Desktop installs. Helper is shipped prebuilt and Authenticode-signed under
  `node_modules/@deepseek-ai/dsh-cua-windows/native/bin/win-x64/` (a .NET Framework 4.8 build per Discussion #15495;
  csproj has both `net48` and `net10.0-windows10.0.19041`). Only a source checkout needs the .NET 10 SDK on PATH.
- Install options:
  1. npm: `npx @deepseek-ai/dsh web` (README), or global `npm i -g @deepseek-ai/dsh@0.3.0-rc.2` then `dsh --version`.
     Avoid pnpm global install: helper fails with .NET MAX_PATH 260 error (`NATIVE_IO`) (Discussion #15694, Win11 26300, rc.2).
  2. Desktop app: https://download.deepseek.com/desktop/dsh-latest-windows-x64.exe — 312.6 MB (Content-Length 312603688,
     Last-Modified 2026-12-14). Then Application menu -> "Manage dsh Command..." -> Install (admin).
  3. Python wheel, no Node: `pip install deepseek-harness-runtime-bin==0.3.0rc2` (win_amd64 wheel 91.2 MB, 2026-12-15,
     requires Python >=3.10). Module `deepseek_harness_runtime`; `resolve_bundled_launch_args()` gives the command;
     requires non-empty `DSH_HOME` (never falls back to ~/.dsh). Note: PyPI `deepseek-harness` (0.3.1) is an UNRELATED
     third-party package (HenryZ838978).
- Sizes: `@deepseek-ai/dsh` unpacked 10.9 MB (+ ~30 @deepseek-ai deps); `@deepseek-ai/dsh-cua-windows` 0.3.0-rc.2 unpacked
  5.3 MB (86 files); `@deepseek-ai/dsh-cua-mcp` 141 KB.
- Windows support status: docs say "Computer use supports macOS 14 or later and Windows 11 x64" (ARM64 needs own helper
  build + `helperPath`; WSL not supported). Not behind an "experimental" flag any more: v0.3.0-rc.1 moved it from
  `packages/experimental/` to `packages/computer-use/` as a built-in plugin (off by default in the Web/Desktop UI:
  Plugins -> Built-in plugin settings -> Computer use). The MCP profile needs no toggle.
  **But cua-mcp README: "no client has driven a Windows desktop through this profile"** — MCP clients were only
  exercised on macOS (Claude Code, dsh-mcp-client, Codex 0.153.2 / 0.166.0-alpha).
- Windows needs no system permission grant; desktop must stay unlocked; elevated (admin) apps and UAC prompts block it.

## 2. MCP server mode

- Command: `dsh --profile cua-mcp` (stdio). On Windows docs use `cmd /c dsh --profile cua-mcp`. From source:
  `node <checkout>/apps/cli/lib/bin.js --profile cua-mcp`. First start creates profile `cua-mcp` under `$DSH_HOME`
  (default `%USERPROFILE%\.dsh`) from a template; no network/registry access.
- Transport: stdio only. One connection = one Agent; program state (vars, app/window objects) persists across calls;
  process exits when the client closes stdin.
- **No model, no API key**: "The profile is this bundle alone: no model adapter, prompt-side tool, or telemetry row loads"
  / "runs no model turn". The connected client owns the model. No DeepSeek account needed.
- Tools (exact, from expected/tools.json):
  - `cua_get_api_reference` — no params. Annotations readOnly/idempotent. Returns the `cua` API reference
    (~13,000 chars ≈ 3,300 tokens on macOS). Instructions ask the model to call it at the start of every conversation.
  - `cua_run_code` — params: `code` (string, required, TypeScript program), `description` (string, required, 5-10 words),
    `timeoutMs` (number, default 120000, max 600000). Annotations: destructiveHint true, openWorldHint true.
    Returns text blocks + inline images of whatever the program passes to `inspect(...)`; else a completion notice.
    Failure -> `isError: true`. Tool description ≈ 3,200 chars of REPL rules (strict mode, no console, no require,
    top-level await ok, declarations copied to later programs, process.env empty, 64 MiB output cap, no result bounding).
    Programs run one at a time per connection, in arrival order.
  - `cua_reset` — no params. Kills the program process (vars/apps/windows gone), keeps consent grants.
- Server instructions (initialize): "DeepSeek Harness Computer Use: observe and operate desktop applications on this
  machine. Start every conversation by calling cua_get_api_reference ... Then call cua_run_code with a TypeScript program
  that uses the global cua object ... Call cua_reset to discard program state."
- Env vars: `DSH_HOME`; `DSH_CUA_CONSENT` = `elicit` (default; forwards each app/pointer consent to the client as an MCP
  form elicitation with answers "Always allow" / "Always deny" / "Allow for this session" / "Deny") or `allow` (grant every
  app and pointer request for the session, no human); `DSH_CUA_WORKSPACE` (absolute, default `$DSH_HOME/cua-mcp/workspace`);
  `DSH_PERMISSION_MODE` = `workspace-write` (default) | `read-only` | `danger-full-access` (file sandbox of programs).
- Unattended: `DSH_CUA_CONSENT=allow`. Required for clients without elicitation, for Claude Code print mode, and for any
  client negotiating MCP revision 2026-07-28 (elicitation implemented on the 2025 request model -> error).
- Config file: `$DSH_HOME/profiles/cua-mcp/cordis.patch.yml`; Windows provider row id `cua-mcp-provider-windows`
  (defaults `agentPreset: ptc`, `screenshotTarget: { longEdge: 2048, maxBytes: 2097152 }`, optional `helperPath`).
  A patch replaces the whole row config, so restate fields. Windows provider tunables: `inputGap`, `recentActivityWindowMs`,
  `maxDiffNotifications`, `maxAppMatches`, `maxClickHoldMs` (must be >0), `buildTimeoutMs` 300000, `connectTimeoutMs`
  600000, `pollIntervalMs` 25.
- Windows "Always allow/deny" decisions persist per profile.
- Client config examples (official): Claude Code `claude mcp add-json dsh_cua "{...\"command\":\"cmd\",\"args\":[\"/c\",\"dsh\",\"--profile\",\"cua-mcp\"],\"env\":{\"DSH_CUA_CONSENT\":\"elicit\"},\"timeout\":600000,\"alwaysLoad\":true}"`;
  Codex `[mcp_servers.dsh_cua]` with `required=true`, `startup_timeout_sec=120`, `tool_timeout_sec=600`,
  `output_token_limit=25000` for cua_run_code; `codex exec` additionally needs `approval_mode = "approve"`.
- Claude Code 2.1.309 truncates tool descriptions/instructions at 4,096 chars (the reference travels as a tool result).

## 3. The `cua` API inside `cua_run_code` (reference fixture + Windows guidance)

General rules: all async; actions return `ActionResult = { dispatched: boolean, foregroundChanged?: boolean|null }` —
dispatch evidence, NOT verified effect; always re-observe. Four disruption levels: 1 system input (SendInput),
2 foreground focus (`app.activate()`), 3 background window restore (`show()`), 4 no interruption. Prefer `invoke(id)`.
`inspect(...values)` is the only output channel (no console).

Setup / discovery
- `cua.getCapabilities()` -> `{ platform, permissions:{accessibility,screenRecording}, appLevelAccessibility, systemInput,
  keyboard:('app'|'window')[], sessionLocked, methods[], coordinateSpace:'screenshot-pixels', browser:false }`.
  On Windows: `appLevelAccessibility:false`, `keyboard:['window']`, `systemInput:false` (observed in reports).
- `cua.listApps()` -> `CuaAppInfo[]` `{ id, displayName|name, identity:null (Windows), isRunning, pid? }` (running apps
  from visible top-level windows).
- `cua.findApps(query|null)` — substring over StartApps/AppsFolder catalog names, IDs, exe paths; or an absolute .exe;
  >20 matches -> `AMBIGUOUS_APP`.
- `cua.getState()` -> `{ apps, browsers: [] }`.
- `cua.getApp(selector)` -> App (asks consent; launches stopped apps through Explorer). Windows ID = AUMID or exe path;
  pass returned id verbatim. `app.appHandle` (opaque).
- `app.getWindows()` -> `{ windowId, appName, title, bounds{x,y,width,height}, isOnScreen, onCurrentSpace }[]`.
- `app.getWindow(windowId)` -> Window (`window.windowId`, opaque string, from HWND).
- `app.launch()`, `app.activate()` (foreground), `app.show()` / `window.show()` -> `{dispatched, windowId, foregroundChanged}`.

Accessibility (Windows: window level only)
- `getAccessibilityTree({ includeMenus?, details?, showDiff?, maxElements?, maxDepth? })` -> string tree.
  Defaults 2000 nodes / depth 25; Windows accepts maxElements 1-10000, maxDepth 1-100. Element IDs = UIA RuntimeIds as
  slash strings e.g. `"12/345/6"`. Each element lists supported patterns. Partial reads mark
  `[One child could not be read.]` / `[Child list incomplete.]`; root gone -> `STALE_SNAPSHOT`.
- `showDiff: true` on successive reads returns UIA structure/property/text change notifications instead of the full
  tree (first read and after option/window change return full tree; `maxDiffNotifications` default 50; if too large:
  "Diff too large. Showing the current tree instead.").
- `listActions(id)` -> e.g. `"Invoke.Invoke"`, `"Toggle.Toggle"`, `"ExpandCollapse.Expand"`; `getActionSchema(action)`;
  `invoke(id)`; `performAction(id, "Value.SetValue", "hello")`, `performAction(id, "Window.SetWindowVisualState", "Normal")`,
  `performAction(id, "Transform.Resize", {width:800,height:600})`; `setValue(id, value)`;
  `selectText(id, text, {prefix?, suffix?, selectionType?: 'text'|'cursor_before'|'cursor_after'})`.

Screenshots
- `window.getScreenshot()` -> Image `{ attachmentId, path, width, height }` (Windows Graphics Capture of that window).
  Only images passed to `inspect()` come back to the client (inline, up to longEdge 2048 / 2 MiB). Coordinates in text
  match that exact image. Window-level only; no full-desktop screenshot in the API.

Pointer (window object)
- `mouseMove(target, {relative?})` -> `{dispatched, hoverRoute:'accessibility'|'system-pointer'|'window-message', systemPointerMoved}`
- `toggleMouse(button, 'down'|'up')`, `click(target, {mouseButton?, clickCount?:1|2, modifiers?, holdMs? (max 5000), relative?})`,
  `scroll({x, y, deltaLinesX, deltaLinesY, relative?})` (deltas -10..10), `drag(from, to, {mouseButton?, modifiers?, relative?})`.
  Target = element id string or `[x,y]` in latest screenshot pixels; `relative:true` = thousandths 0-999.
Keyboard (window object on Windows)
- `typeText(text)` (UTF-16 unit by unit), `paste(text, {format?:'text'|'html'})` (Windows: overwrites clipboard, does NOT
  restore, sends Ctrl+V), `pressKey(key, modifiers?)` e.g. `pressKey('Tab',['shift'])`, `sendKeyEvent(key,'down'|'up')`.
  Modifiers: ctrl/control, alt, shift; `win` only for click/drag.
Input routes on Windows
- `useSystemInput` omitted/false -> PostMessage window messages, no focus change (background).
- `useSystemInput: true` -> SendInput, needs target foreground; only visible if profile allows system input (the
  cua-mcp reference fixture says "System input is disabled ... you cannot request it").
- `typeText`, `paste`, `scroll` ALWAYS use the system-input route/policy on Windows; `scroll` uses the system pointer.
- Input-gap gate (defaults): `activate` 1000 ms keyboard-quiet, wait max 4000; `useSystemInput`/typeText/paste/scroll
  500 ms of NO input at all (keyboard+mouse), wait max 1000 ms; `show` off. Failure -> `USER_ACTIVE`,
  `DESKTOP_QUEUE_TIMEOUT`, `INPUT_GAP_TIMEOUT` (no desktop effect).
- Window-activity watch (30 s): a system-reminder tells the model if the user/another agent touched an observed window.
- Held keys/buttons persist across calls; a reminder lists them.
Errors to handle: `FOREGROUND_REQUIRED`, `WINDOW_OBSCURED`, `WINDOW_CHANGED`, `STALE_SNAPSHOT`, `SCREENSHOT_REQUIRED`,
`SESSION_LOCKED`, `WINDOW_NOT_FOUND`, `AMBIGUOUS_WINDOW`, `AMBIGUOUS_APP`, `PASTE_NOT_CONSUMED`, `USER_ACTIVE`.

## 4. Known Windows limitations + open reports

Documented (cua-windows README "Known Limitations"):
- Background (PostMessage) keyboard does not work for UWP; background mouse does not work for UWP/WPF/WinUI
  (EnableMouseInPointer); Chromium-based apps work. Modifier/multi-key combos via PostMessage unreliable.
- SendInput: input lost if user changes focus mid-op; raw-input games ignore SendInput.
- No app-level accessibility; window-level only. `getWindows()` can be empty after launch.
- Drag checks topmost window only at start point. Elevated apps uncontrollable; UAC/lock blocks.
- Only win-x64 helper shipped. Helper service: kill-on-close Job; `connectTimeoutMs` 600 s idle exit.
- No mention of multi-monitor/DPI handling beyond "capture again after a resize"; coordinates are per-window screenshot pixels.

Open community reports (Discussions, newest first; none marked fixed as of 12-15):
- #15776 (12-15) Win11 26300, 150% DPI, via `dsh --profile cua-mcp` from *pi coding agent 1.10.0*, CONSENT=allow:
  modal WinForms login dialog with WS_EX_TOOLWINDOW missing from getWindows(); only shadow overlay listed -> cannot operate.
- #15775 (12-15) Win11, Desktop rc.2: getScreenshot() of DSH's own window kills the DSH process.
- #15759/#15633/#15631/#15618/#15579/#15569/#15402/#14399/#15624: getScreenshot() always `WINDOW_CHANGED`
  (WGC size vs GetWindowRect/ContentSize strict equality; invisible 7 px borders). Reports are Windows 10 / VM / RDP;
  #15579 notes capture also runs inside OperationPrepare/WindowActivity and silently fails there. Whether native Win11
  bare metal is hit is unclear (docs claim Win11 support; Win10 is not supported).
- #15495 (12-13) Win11 Insider 29716: all screenshots fail `E_NOINTERFACE` (WGC class name).
- #15646 (12-14) rc.2: `typeText("A\nB")` silently types `AB` (newlines dropped), `dispatched:true`. Workaround: paste().
- #15694 (12-15) pnpm global install: helper MAX_PATH -> `NATIVE_IO`.
- #15469 (12-13) **Windows 11 build 26200 (same as Eray's)**: launching Electron apps via CUA crashes them ~30 ms after
  start (0x80000003); community analysis: shared Job has KILL_ON_JOB_CLOSE without BREAKAWAY_OK.
- #15213/#15371 helper `dsh-cua-windows.exe --shared-server` lingers 10 min after quit, blocks Desktop auto-update.
- #14126 (11-23, older experimental build): users wanted true background delivery; at that time input was SendInput +
  RequireForeground. Current README now documents a PostMessage background route (except typeText/paste/scroll).
  Community alternative mentioned: github.com/drscrewdriver/dsh-windows-parallel-mcp ("120 ms window switch").

## 5. Latency + client reports

- No published latency numbers per program or per action anywhere in the repo docs, design notes or Discussions
  (searched "latency", "slow", "seconds"). Structural costs: each `cua_run_code` = MCP round trip + TS REPL eval in a
  retained Node process + named-pipe round trips to the .NET helper per call; input-gap checks can add up to 1-4 s
  (or fail) when the user is active; window-activity watch + animations (animations not in cua-mcp profile).
  Upside: one model turn can batch many actions in one program (PTC style), which is the speed lever.
- `cua_get_api_reference` ≈ 3.3k tokens once per conversation; tool description ≈ 3.2k chars.
- Client reports: macOS exercised by DSH team with Claude Code, Codex. Windows: only #15776 (pi coding agent, works up to
  the WinForms dialog bug). No blog/X reports found of Claude Code or Codex driving Windows through `dsh_cua`.
  Web search mostly surfaces unrelated similarly named projects (Hutusion `dsh-cua` PyPI MCP server, `dsh-computer-use`
  npm community plugin, CursorTouch Windows-MCP, trycua Cua Driver).
- DeepSeek API guide: computer use is supported by `DeepSeek-V4.1-Flash-1214` and later (model id `deepseek-flash` on the
  DeepSeek platform; third-party hosts must serve 1214+). V4.1-Flash-1017 and V4-Pro "not specifically trained ... not
  recommended". Works "out of the box" with Codex (@computer) and Cua Driver (trycua) without DSH; Claude Code/Cursor
  get it through the DSH MCP server. DSH recommends PTC mode (= cua_run_code programs).

## 6. License
MIT ("Copyright (c) 2026 DeepSeek"); vendored Cordis etc. MIT; third-party notices in THIRD_PARTY_NOTICES.md.
SAFETY.md: executes model-generated code; sandboxing "do[es] not guarantee isolation".

## Integration sketch for Lucy (Python 3.12 MCP client)
1. Install pinned: `npm i -g @deepseek-ai/dsh@0.3.0-rc.2` (not pnpm), or `pip install deepseek-harness-runtime-bin==0.3.0rc2`.
2. Spawn with the Python `mcp` SDK `stdio_client(StdioServerParameters(command=node, args=[<abs>/lib/bin.js, "--profile",
   "cua-mcp"], env={DSH_HOME: <lucy data dir>, DSH_CUA_CONSENT: "allow", DSH_CUA_WORKSPACE: <abs>,
   DSH_PERMISSION_MODE: "workspace-write"}))` (absolute node path avoids `cmd /c`). Keep one long-lived session; give
   it its own DSH_HOME. Startup timeout ≥120 s first run; tool timeout 600 s.
3. At start call `cua_get_api_reference` once, cache it in the executor's system prompt (refresh on version change).
4. Expose `cua_run_code` (and `cua_reset`) to DeepSeek 1214 as OpenAI function tools using the server's inputSchema.
5. Map results: text blocks -> tool message; image blocks -> next user message as `image_url` (OpenAI tool messages
   generally can't carry images). Handle `isError`, `USER_ACTIVE` (retry after quiet), `WINDOW_CHANGED`.
6. Pin the version; the API changed shape several times in 0.2.x (upgrade guides) and will keep breaking.
