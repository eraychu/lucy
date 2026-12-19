# Computer Control Evidence Audit — 2026-12-19

Scope: read-only production-code audit and benchmark review. No tests, live runs, or web fetches were performed.
Only `docs/task_repeat_dec19.md` and `reports/task_latency_repeat_dec19.json` were used as benchmark inputs.
External design links below come from host research and were not re-fetched.

## 1. Vision cadence and freshness

- **Single screen authority:** `perception/screen_state.py` owns “what is on screen now” (ADR-043 A4). The
  single writer is the Omni tick (`perception/omni_watch.py::_update_screen`, 1 Hz); readers use `snapshot()`,
  `prompt_line()`, `media_line()`, and `stale()`. Zero-token channels are foreground title, visible windows on all
  monitors, system audio level, and the Windows SMTC media session (`winsdk` poller). Media states are
  `oynuyor` / `duraklatildi` / `bilinmiyor` / `gorunmuyor`; “unknown” is never treated as absent.
- **Freshness tokens:** `screen_state.version` increments on meaningful changes (including focus), while
  `page_version` increments only for media-page identity changes. On the main monitor `frame_stamp()` returns
  `page_version` (focus changes on a second monitor do not stale it); otherwise it returns `("view", view_version)`
  so leaving the media screen stales an observing speech. `set_visual(text, page_version, ...)` refuses the write
  if the page changed during the look, truncates to 600 chars, and stores `Gorsel(text, ts, page_version)`.
- **Prompt line:** `prompt_line()` presents `[EKRAN DURUMU]` with window title and age, explicitly stating that
  titles are not sight; screen content comes only from a look (`görülen sahne`). `_fg_age()` uses settled-time facts
  and never invents an unknown age.
- **Capture cadence:** Omni captures a small 512 px frame each tick, hashes/diffs thumbs, stores at most one JPEG
  per second in memory (`omni.frame_sec` 1.0, quality 60), never writes frames/audio to disk, and pauses on
  meeting/bank/2FA-sensitive titles. `perception/sight.py` gates capture through `before_capture()` (locked or
  secure desktop), backs off up to 30 s (`LOST_AFTER_FAILS=3`, `LOCKED_POLL_SEC=2.0`, `BACKOFF_MAX_SEC=30.0`),
  clears rings when blind, and tells consciousness not to invent a scene from stale info.
- **Looks are event/curiosity driven, not periodic:** `perception/screen_vision.py` does one look ~1.2 s after a
  qualifying media page settles (`SETTLE_SEC=1.2`; pages `youtube`, `youtube_ana`, `medya`), with **no periodic
  refresh timer** (ADR-051 C4). While playing, refresh is curiosity (`attention` → `initiative.allows_look` →
  `look("merak")`). A failed page look is not retried; it only feeds curiosity. It looks at the media window on
  whichever monitor (max width 1280), masks Lucy’s own windows, never substitutes the main monitor when the window
  is missing, and refuses a look while Eray is absent or a sensitive window is present. No budget ceiling; the
  gateway fuse remains. `perception/attention.py` runs a 0-token score each tick and can trigger one background
  crop/collage look, whose result always goes to Screen State; a look is not speech and does not take the floor.
- **Image budget:** `core/turn/eyes.py` passes screen pictures beside tool text only while the brain model accepts
  images (text fallback otherwise). One visual token is a 28×28 patch; `PATCH=28`, `STANDARD_TIER=(1568,1568)`,
  `HIGH_TIER=(2576,4784)`, `KEEP_PICTURES=2`; `fit_size()` preserves aspect ratio and never upscales. Pictures
  live only inside a turn; older ones are replaced by a one-line note.
- **Look-ahead:** `core/turn/look_ahead.py` takes one background look only when the structured understanding `Plan`
  says the request is about the screen (`ekran` family, tool lane), and places it in the first model call
  (bounded wait default 1.5 s). Failure or refusal falls back to an explicit `see_screen`.
- **Limits / proven-vs-open:** Code proves stale-token checks, masking, no-disk frames, and event-driven refresh by
  design. It does **not** prove that a look happens at a desired wall-clock cadence on a continuously changing
  page; that depends on curiosity/need. No live cadence test is claimed here.

## 2. UIA, keyboard, mouse, drag

- **Default hands path:** `core/hands/executor.py` exposes one GUI tool `ekranda_yap(gorev, pencere?, kabuk?)`
  to the main brain. `hands.backend="cua"` (default) uses the MIT `cua-driver` adapter (`core/hands/cua.py`):
  UIA reads a compact element tree (`get_window_state`), and the model writes one whole job as `run_steps` (or a
  single JS `run_script`); steps run in order, stop at the first failure, and `observe` reports what changed.
  Typical jobs take 1–2 model calls. If the driver is unavailable, PyAutoGUI-style pixel loop (`hands.backend="pixel"`)
  remains the fallback.
- **Action surface:** curated CUA tools include window/app listing and launch, `get_window_state`, `run_steps`,
  `run_script`, `invoke_menu`, `set_value`, `click`, `double_click`, `right_click`, `type_text`, `press_key`,
  `hotkey`, `scroll`, `drag`, `clipboard_read`, `bring_to_front`, `verify_state`, `zoom`, desktop/cursor queries.
  `kill_app`, browser download, clipboard write, and recording are deliberately excluded. Element names resolve
  through `NameBook` (`window_id` + snapshot token/index).
- **Every real driver call passes one gate:** `core/hands/cua_run.py` → registered tool `core/arac/cua.py` → red-line
  gate (`core/redline/cua.py`, batch judged once with all steps as facts). `run_steps` calls from `run_script` never
  pass the per-call input gate; scripts are a single gated call. Results are truncated to 12,000 chars; a failed
  `run_steps` reports `failed_step` and states earlier steps executed (no rollback). Sensitive window titles are
  shielded before content is sent to a model.
- **Input gate (`core/hands/cua_input.py`):** real mouse/keyboard is allowed whenever faster than UIA. UIA fast path
  keeps the pointer still; canvas/modern-shortcut cases may request `delivery_mode:"foreground"` or
  `bring_to_front`. Before real input, a collision guard waits up to `MAX_WAIT_SEC=2.0` s for Eray’s physical input
  to stay quiet for `IDLE_SEC=0.4` s (`_POLL=0.05`). If his hands keep moving, nothing is injected and a Turkish
  fact is returned for Lucy to decide what to say (code never decides speech). Pointer/front-window restoration
  only occurs if hand-sense saw his hands untouched during the call, and Cua real input has
  `RESTORE_AFTER=False` (restoring between steps broke the next step); the restore path remains gated.
- **Native pixel `computer` tool (Claude 4.6 family):** `core/hands/computer_tool.py` declares
  `computer_20251124` with zoom at the run’s fixed canvas; each action maps to existing desktop-coordinate tools
  (`mouse`, `input_sequence`, `smooth_drag`, `type_text`, `press_keys`), so red-line/audit apply. Supported actions:
  screenshot, click, double/triple click on desktop points, drag, type, key/hotkey, scroll, wait (max 10 s), zoom
  (native-resolution crop up to 2×), cursor_position, switch_display. `core/hands/screen.py` uses one fixed
  per-monitor canvas: `MAX_EDGE=1568`, `MAX_PIXELS=1_150_000`, aspect 16:9 reference, no upscaling; each monitor is
  letterboxed; black margins map to `None` (never clamped); coordinates are desktop pixels and mapping changes on
  `switch_display` without changing the cached declaration. Own Lucy windows are masked during capture.
- **Safety limits:** clicking Lucy’s own body is refused by a hit test; a desktop-wide shortcut is refused when the
  shared desk has other windows; waits poll for Esc/cancel every 50 ms; screenshots settle until two equal
  fingerprints; zoom is capped at 2×. `core/hands/lean.py` is a short-command fast path (one tree read → one line
  commands → one `run_steps`), with `MAX_ROUNDS=8` before the full executor takes over.
- **Proven-vs-open:** Code proves gating, masking, coordinate mapping, and action wiring. No end-to-end accuracy
  benchmark across arbitrary third-party UIA trees is claimed here; UIA blind surfaces still require pixel/foreground
  actions and may fail visibly.

## 3. User takeover and stop

- **Physical Esc:** `core/brain.py` starts a watcher thread per tool turn (50 ms poll) and checks `_is_esc_pressed()`
  before admitting calls and inside waits/batches. An triggered Esc sets `esc_triggered` and returns
  `ACİL DURDURMA (ESC)` without dispatching unrun calls; `_cancelled()` is checked before tool rounds. Tools skipped
  for stale/cancel/Esc are recorded by `core/turn/effect_verify.py::note_skipped` without touching the tool.
- **Turn control:** pause/cancel events are checked between model rounds and inside tool dispatch; a held draft or
  voice hold uses `hold.wait(cancel_event, pause_event)` and revision comparison (`STALE` if the user’s new speech
  changed the turn). Real `ekranda_yap` batches stop on cancel/surprise; the executor marks unrun steps
  `ATLANDI —` and never injects them.
- **Injected-input guard:** a physical takeover is respected before input through the 0.4 s quiet window (up to
  2 s wait); unknown hand state is fail-closed busy. If Eray keeps using the mouse, Lucy’s action is refused rather
  than fighting him. Window/pointer restoration is skipped if he touched them; Cua real input has restoration
  disabled.
- **Held input:** `computer_tool` releases a held mouse button at turn end/cancel/error and restores the cursor only
  when it owns the movement; a thread-local turn state prevents leaks.
- **Voice stop:** `voice/speaker.py::stop()` increments `_epoch`, sets the stop event, drops the text/audio queues,
  resets ducking/mixer volume, and records unplayed pending sentences in `_last_interrupt` when a real cut occurs.
  `get_epoch()` lets pending live reactions be discarded if stop/mute happened while their LLM call was in flight.
  `voice/listener.py` always releases the duck hint when capture exits.

## 4. Voice overlap, interruption, steering, and task concurrency

- **One speech path:** `core/live_voice.py` generates event reactions with the same identity/context; no canned
  phrase pools, no fallback line if generation fails (`[SESSIZ]` or silence). Context includes latest
  conversation, own lines, running work, screen line, activity, and true hand state. `_composed_answer` hides a
  composed-but-unspoken final answer so an interruption does not recite half-delivered results.
- **Barge-in (`voice/listener.py`):** while Lucy speaks, sub-trigger speech lowers voice as a reversible *hint*
  (`speaker.duck(True)`, `DUCK_VOLUME`), not a cut. A candidate buffer accumulates; only a sustained trigger cuts
  speech; if the candidate ends untriggered, ducking reopens and sufficiently active short speech (e.g. “sus”) still
  goes to STT for the understanding layer (`CT1 B4 I3`). Constants: `DUCK_ECHO_FACTOR=0.5`, `HINT_RELEASE_SEC=0.6`,
  `HINT_MAX_SEC=4.0`, `CAND_MIN_FRAMES=8`, `CAND_POST_FRAMES=2`, `DUCK_SETTLE_SEC=0.25`. Speaker-echo rejection for
  untriggered speech drops STT text matching **≥3 consecutive words** of currently playing/recently spoken text;
  queued-but-unspoken sentences are not included in the echo snapshot.
- **Speaker controls:** `speak(..., interrupt=False)` never cuts current speech and returns False if Lucy or Eray is
  speaking (no overlap); sentence streaming (`living`) splits even short text when enabled, otherwise short text is
  one clip. `stop()` records what was cut; `resume_interrupted(extra)` resumes only the saved remainder when
  explicitly called. `speak_cached()` stops current audio and clears `_last_interrupt` so a cut notification cannot
  resurrect an old answer. `echo_texts()` returns only what is actually playing plus recent spoken text.
- **Speech gate:** `core/turn/voice_gate.py` orders silent-mode → atomic floor claim → production → repeat guard →
  freshness (`screen_state.stale`) → floor-still-mine check → delivery → memory/event. User-reactive speech
  (`reactive=True`) bypasses the spontaneous-speech constraint; spontaneous speech checks `initiative.allows_speech`
  and claims the floor. Freshness drops speech whose screen basis changed.
- **Steering:** `core/turn/voice_draft.py` can prepare one native call while listening; `SpeechHold` blocks dispatch
  until the draft is settled/unchanged (`may_dispatch` checks cancel, pause, and revision). Cancel targets are
  selected by **job identity** (`core/mind/commitments.py`), not text matching; an identity-less cancel closes the
  running job, an ambiguous cancel closes nothing and asks one “which job?” question. Already-applied changes are
  deduplicated within `REPEAT_WINDOW_SEC=20.0` (new changes in the same utterance still apply).
  `chat_escape.need_hands` lets the chat lane request the tool lane in the same turn
  through one static tool, preserving cache-stable prefix.
- **Concurrency:** `core/tasks.py::BackgroundTaskManager` runs daemon workers with cancel events; unanswered
  background approval auto-declines after 120 s; `cancel()` is cooperative and does not join. The mission engine
  (`core/task_engine/`) admits by scheduler tiers P0 foreground turn > P1 Eray “hemen” > P2 Eray > P3 Lucy-owned,
  FIFO within tier; default 2 concurrent missions (`ESZAMANLI_VARSAYILAN=2`) and 2 background LLM calls; lower
  priority work yields cooperatively at safepoints and keeps its processes. Every wait (approval/K17/pause) yields
  the slot. Hands declare busy to the liveness watchdog.

## 5. Multi-app planning, recovery, and skills

- **Planning with verifiers:** `core/task_engine/planner.py` (`mission_planner` role) reads environment, tools,
  registered verifiers, similar verified recipes, notes, and replan failure reasons; it emits a schema-validated
  plan with success criteria as verifier calls. Any step must have ≥1 verifier; `validate()` rejects unknown
  verifiers/signatures against `verify.VERIFIERS` (examples registered in `core/task_engine/verify.py`:
  file existence/content, Python compile, command exit, process survival, window title, and `_ekranda` screen fact).
  GUI work is split into independently verifiable steps. There is **no step/method ceiling**; long work gets long
  plans (ADR-044 T4b). Fan-out `{"tur":"dagit","alt_isler":[...]}` creates depth-1 sub-agents sharing a static
  prompt prefix; child first plan reuses the parent item without a model call.
- **Engine limits are loop/progress based:** `core/task_engine/engine.py` uses `core/loop_fuse.Fuse` per mission and
  step plus a progress judge (`judge_progress` on `mission_critic`, default “sürdür” on failure so a blip does not
  end a long job; returns “vazgeç” only on repeated lack of verified progress). No clock or attempt cap ends a
  mission. Every wait yields the scheduler slot; a P3 job paused for priority keeps processes and resumes when a
  slot frees. The K17 wait has no timer and ends only when Eray leaves or cancels.
- **Recovery identity and claims:** `core/brain_agent.py` preserves an outer `task_id` only inside an actual nested
  recovery retry (`_RECOVERY_SCOPE`/contextvar), so recovery attempts stay attributable to the same job; telemetry
  records attempts and dispatch outcomes. `core/turn/effect_verify.py` marks file effects verified only after a real
  readback (`write_file`/`edit_file`), otherwise `unverified`; read-only calls are `not_applicable`. The critic and
  `core/agents/recovery.py` bound retries; `core/turn/claim_check.py` prevents a final answer claiming an action no
  tool performed this turn. Startup recovery (`scheduler.recover`) sorts unfinished missions without a model call
  and asks Lucy once over all open work (resume, rerun, reroute, leave, or ask) after greeting/return/parent failure;
  resume re-verifies the cut step and reruns pass red-line again. Lucy-owned missions are admitted only with
  autonomy enabled and the kill switch off.
- **Skills today:** `core/skill_learner.py` stores `data/custom_skills.json` entries taught by regex/keyword triggers
  (`_TEACH_RE` etc.) parsed by a cheap model into fixed action types: `open_app` (seven-app whitelist), `open_url`,
  `media` (play/pause/next/prev/volume/mute), and `speak`. Matching is exact/prefix/suffix reflex. It has **no
  multi-step GUI skill synthesis, no screenshot/click plan learning, and no feedback-driven learning loop**; that
  legacy keyword rule path is not an ADR-043-safe general skill system. Cua/lean handle ad-hoc GUI jobs per turn
  rather than learning reusable GUI macros. Lesson: “VERIFIED” hands jobs come from executor success, not from a
  persistent learned skill library yet.

## 6. Tokens, tools, and measured task latency/cost

### Benchmark facts (allowlisted inputs only)

- 44 rows: 22 old / 22 new, 244 calls, deploy `deepseek-ai/deepseek-v4.1-flash-1214`,
  2026-12-19T03:22:06Z–03:41:52Z (~19m46s), `LUCY_DEV_PAID=1`, provider deploy only.
- Strict OK 43/44: old 21/22, new 22/22; failure row 16 `cold/voice/p2/old/r2` marker `unexpected_read`
  (write-only P2 performed `write_file` plus an extra `read_file`). 7 calls `unfinished` were excluded from
  usage/cost (3 old, 4 new; 6 learn, 1 understand).
- Median latency old→new (ms): cold/typed answer 9172.5→6609.5, verified 6320.5→3680.0, first tool
  5133.0→2515.5; cold/voice answer 12601.5→11274.0, verified 10453.0→9703.5, first tool 8585.5→6446.0, STT
  3093.5→3524.0, done 22679.5→23234.5 (+555); warm/typed answer 7672.0→5031.5, verified 4117.0→1852.0, first
  tool 4086.0→1820.0; warm/voice answer 10773.5→7210.5, verified 8828.0→5632.5, first tool 8797.0→5601.5, STT
  3289.0→3101.5, done 18383.0→14804.5 (−3578.5); interrupt/voice answer 8820.5→6875.5, verified 7570.5→5344.0,
  first tool 7547.0→5320.5, STT 2367.0→2641.0, done 17992.0→15594.0 (−2398). Overall answer 9969.5→7648.5,
  verified 8141.0→5344.0, first tool 7547.0→5008.0, done 17375.0→14422.0, STT 3093.5→3421.5. Paired cold cells
  (16): new faster on answer 14/16, verified 14/16, first tool 15/16. Diagnostic `tool_s` on 24 voice rows: median
  2.7 s old vs 0.1 s new (typed rows do not emit it).
- Usage/cost old/new: calls 122 (3 unfinished) / 122 (4); prompt tokens 2,203,665 / 2,220,650 (total 4,424,315);
  completion 18,638 / 18,761 (37,399); total tokens 2,222,303 / 2,239,411 (4,461,714); cache-read 1,599,744 /
  1,581,312 (3,181,056); cache-write 0/0; uncached 603,921 / 639,338 (1,243,259); reported cost
  $0.07171462 / $0.07524407 (total $0.14695869; +4.9% for new; prior run $0.14119980 with 246 calls); median row
  cost $0.00319365 / $0.00326782.
- **Distinctions:** byte sizes measure **request shape** (schema/system/messages payload), cache-read tokens are
  provider-reported prompt-token hits, and token totals are usage counts. They are not interchangeable. No
  schema/cache change was tested in this repeat, so the latency win is **not** a demonstrated cost win: the new run
  cost ~4.9% more while getting faster. The repeat summary reports cache-read share ~71.9% and uncached 28.1% of
  prompt tokens (task turn 71.6%, warm 85.0%; derived arithmetic from prompt totals: old 72.6%, new 71.2%, overall
  71.9% — arithmetic only, not a benchmark). Cache-write is 0 (no cache-write tokens reported).

### Tool schemas, context budgets, and tool diet

- Row-median request component bytes: schema 133,326; system 103,252; messages 111,309; total request 244,919;
  memory 4,333; history 2,976.5. Schema is 60.7% of total request bytes (59.7% of median per-row request bytes).
  Schema shapes: task `chat` ~64,298 B / 84 tools (20 calls ~64,698 B / 85 tools); warm `chat` ~4,730 B / 6 tools;
  119 calls had no schema. Max model bytes per row 490,734 vs budget 640,000.
- `computer_tool` keeps per-turn declarations limited to the native computer tool (Claude 4.6) or Cua direct
  tools; pixel tools are hidden when Cua is active (`DIET`/`PIXEL_DIET`), while direct structured tools come back
  only for the Cua executor. Tool lists stay fixed-order for prefix caching; the chat lane carries the single
  `need_hands` escape in its static prefix. History windowing is anchored so consecutive requests share a prefix.
  Older screenshots are trimmed only past `KEEP_PICTURES+TRIM_BATCH` (3+3) padding to keep cached prefixes stable.
- **Deferral:** `afa20a1` made `core/redline/judge.py` stop eagerly importing provider SDKs at module import (it
  inspects `sys.modules`; `LUCY_REDLINE_EAGER_SDK_IMPORTS=1` restores old behavior), reducing first guarded-dispatch
  latency; `736830a` deferred SDK imports more broadly and added attempts/effects telemetry. The measured repeat
  shows first-tool and verified medians improved substantially, while total prompt-token cost stayed flat/slightly
  higher.
- **Remaining cost lever:** the uncached prompt share (28.1% / ~1.24M tokens across both runs) matters more than
  schema bytes alone for billable input; reducing schema bytes without reducing uncached tokens may not save cost.
  Unproven next experiment: measure schema trimming or cache-behavior changes independently in a paired benchmark;
  this audit makes no claim that a smaller schema saves money.

## 7. Machine hardware (read-only CIM/registry verification)

- **CPU:** AMD Ryzen 5 5600 6-Core Processor — 6 cores / 12 logical processors, 3501 MHz.
- **RAM:** 17,101,791,232 B total (~15.93 GiB); two 8,589,934,592 B (8 GB) modules at 3000 MT/s, part
  `BL8G30C15U4R.M8FE`.
- **GPU:** AMD Radeon RX 6650 XT (driver 32.0.21045.5002, PCI `0x73EF`) plus `SudoMaker Virtual Display Adapter`
  (1.10.9.289).
- **True dedicated VRAM:** registry class key
  `HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000` (AMD RX 6650 XT),
  `HardwareInformation.qwMemorySize` = **8,573,157,376 B (8 GiB)**. `HardwareInformation.MemorySize` =
  4,293,918,720 and WMI `AdapterRAM` ~4 GiB are truncated ~32-bit-field artifacts, not current usage. Virtual
  adapter memory values are null.

## 8. Evidenced design decisions from host research

Links are cited as supplied by the host research; this audit did not fetch them. Takeaways are limited to Lucy’s
local design and avoid cross-benchmark comparisons.

- [OpenAI Skydive](https://openai.com/index/meet-skydive/): live desktop video during actions, streaming audio,
  and user takeover. Lucy direction: continuous Screen State with explicit take-back, not only one-off snapshots.
- [OpenAI computer-use tool](https://developers.openai.com/api/docs/guides/tools-computer-use/): action loop over
  screenshots/actions. Lucy direction: governed loop with fresh observation after actions and bounded waits.
- [Claude computer-use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool):
  zoom as a first-class action. Lucy direction: `zoom` crops native pixels up to 2× instead of resizing everything.
- [Google Mariner teach/repeat](https://blog.google/innovation-and-ai/technology/ai/io-2025-keynote/):
  demonstrated workflows can be taught and repeated. Lucy gap: `skill_learner` stores only fixed simple actions;
  no taught GUI replay exists yet.
- [OpenClaw DOM-bound refs](https://github.com/openclaw/openclaw/blob/main/docs/tools/browser-control.md):
  stable element references tied to page state. Lucy analogue: `NameBook` maps snapshot tokens to elements in the
  named window snapshot, avoiding raw-coordinate guessing.
- [Hermes `browser_exec`](https://github.com/NousResearch/hermes-agent/blob/main/tools/browser_use_cli.py):
  scripted browser execution as a single callable tool. Lucy analogue: `run_script`/`run_steps` execute a whole
  flow behind one red-line gate.
- [Browser Use history compaction](https://github.com/browser-use/browser-use/blob/main/browser_use/agent/service.py):
  compacting long histories for bounded context. Lucy analogue: anchored history window and keeping only the
  newest screenshots (`KEEP_PICTURES`) while preserving cache prefixes.
- [OpenHands pause/interrupt events](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py):
  explicit pause/interrupt control events. Lucy analogue: `pause_event`/`cancel_event`, voice `stop()` epoch, and
  barge-in cuts.
- [UI-TARS screenshot actions](https://arxiv.org/abs/2501.12326): screenshot-to-action agent loop. Lucy keeps a
  pixel backend (`computer`/fallback) for tree-blind surfaces while preferring UIA when available.
- [Qwen long horizons](https://arxiv.org/abs/2607.28227): long-horizon agent execution. Lucy direction: planner +
  verifier steps + loop fuse/progress judge rather than fixed call/clock ceilings.
- [Voyager skill feedback](https://voyager.minedojo.org/): skills persist and reuse from feedback in a loop. Lucy
  gap: no feedback-driven skill synthesis yet; only the fixed custom-skill DSL is persisted.
- [VPT native 20 Hz](https://openai.com/index/vpt/): native-rate control policies learned from human data. Lucy
  does not train 20 Hz policies; this remains a research direction separate from 1 Hz desktop sensing.
- [SIMA 2 generalization](https://deepmind.google/blog/sima-2-an-agent-that-plays-reasons-and-learns-with-you-in-virtual-3d-worlds/):
  generalizing an instructable agent across virtual worlds. Lucy scope: model-agnostic tool loop, no environment-
  specific keyword training, staying inside ADR-043/044 boundaries.
- [Real-time VLA chunking](https://www.pi.website/research/real_time_chunking): predicting/executing action chunks
  reduces per-step round trips. Lucy analogue: `run_steps`/lean command batches and multi-tool-use batches per
  response, with stop-on-surprise safety.

## 9. Host decision (backed by independent Gemini 4 Hydrogen review)

**Decision:** *local observed target preconditions first; separate cancellable short local control from the slow
planner; keep the action barrier until final speech.*

Recorded as a design constraint for Lucy (no external call made in this audit):

1. **Observed preconditions first:** choose/act only after reading the current target (foreground window, UIA tree/
   frame stamp, sensitive-window check, freshness token), never from a stale model memory.
2. **Short local control separate from slow planning:** Cua `run_steps`/lean local loops handle immediate short
   actions; `mission_planner` and replanning stay outside the action path. Local control is cancellable by Esc/cancel/
   pause and yields when Eray’s hands are active.
3. **Action barrier until final speech:** hold voice/draft dispatch (`SpeechHold` revision, critic-held final answer,
   `VoiceGate` freshness/floor) until the turn’s tool actions and verdict settle; never voice a composed draft
   before the action barrier clears.

**Suggested next measurements (not run):** paired cost/schema A/B; continuous-page look cadence vs stale-rate under
curiosity policy; multi-app Cua/lean success rate; and whether a verified GUI skill replay earns its complexity
once a feedback loop exists.
