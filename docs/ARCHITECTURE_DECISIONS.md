# Lucy — Architectural Decisions (ADR Log)

## Kayıtların kapsamı · 22 Aralık 2026

Kalıcı bir teknik seçim değiştiğinde gerekçeyi, alternatifleri, etkilenen gerçek çağrı yolunu ve kararı tekrar değerlendirecek kanıtı kaydet. Yerini aldığı kaydı işaretle. Ürün öncelikleri [güncel kararlarda](ERAY_VIZYON_VE_KARARLAR.md), doğrulama [devirde](../AI_HANDOFF.md) tutulur. Eski model ve süre örnekleri çalışma zamanı ayarlarını kanıtlamaz. Bu belge düzenlemesi yeni bir yürütücü veya model seçimi getirmiyor.

## Live ADRs at a glance
> Added 2026-12-15. One line of purpose per ADR still in force; the full ADRs below are unchanged. Read them for their
> purpose, not literally. Eray's current decisions: `docs/ERAY_VIZYON_VE_KARARLAR.md`. "In code, not live" is common:
> see each ADR's status line. There is no ADR-045.

**Principles (the ones every change is checked against)**
- **043** Understanding, not keywords: her model layer decides from his words in context; regex only for format work.
- **044** Liveliness: no clocks, quotas, counters or temperament knobs; his wish is a request she accepts.
- **073** Lucy decides, code helps: code senses, is a hand, does engineering or a hard limit — never decides for her.
- **046** Final constitution: will, universal capability (no single-scenario bots), approval-free requests, red lines,
  presence-aware autonomy, quality not throttled / waste cut (outbound line removed by 064; brains by 074).
- **035** Infrastructure is not success on its own — unless it is a needed step toward a real capability.
- **010** Code does not write sentences. **011** LLM gateway; identity independent of the model.
- **060** Records in English, Lucy's runtime text in Turkish.

**Safety and authority**
- **054** Provenance, red lines at one decision point, external-content quarantine, presence autonomy, return report.
- **064** Outbound on his behalf is not a line: two red lines (destruction, money) + two silent protections.
  Speed rule (Eray 2026-12-15, "her hareket güvenlik taramasından geçmesin"): an ordinary desktop input step of his
  request (`mouse`, `type_text`, `press_keys`, `input_sequence`, `screen_click`, UIA click/type, MCP click/tap/type/press)
  asks no judge; only payment field/frame, Explorer delete and terminal Enter stay structural lines, and an acting step
  in a confirmation surface (`#32770` / task dialog / modal owned window that is not a file picker, or the Recycle Bin
  shell folder by CLSID) is still judged: destruction is asked first even when he asks. Timing: the share of GUI steps
  that reach the judge should stay near zero on normal tasks (Paint, Notepad, Settings: zero; the `[HANDS]` log line
  counts judge calls per step). Her own goal keeps the judged path (K16). Known hole: a send/confirm button copied from injected screen text is no longer quarantined
  for these tools (her judgment carries it). Rollback: `kirmizi_cizgi.gui_hizli` off.
- **063** Judged permanent deletion; only a role's primary model may clear a line; G-SEC opened (self-improvement off).
- **071** A red-line approval at the PC counts only by voice or text in her own window.
- **036** Proportional security: freedom first, protection for real risks (its approval list → 046/054).
- **038** Locked core groups A/B/C (`docs/LOCKED_CORE.md`).

**Mind and conversation**
- **065** One mind: a model-led life loop replaced the rule-driven life layer (`yasam.v1` off since 2026-12-15).
- **067** One speech path from `persona.identity()`; Eray's marks on her lines reach her as knowledge.
- **066** Her own situation (restarts, tests, code changes, audio device) as a free sense; daily diary.
- **072** A state she enters is hers to leave. **001** One authority per state. **002** The frontend decides nothing.
- **048** Will, urges, conversational floor (proposal feeding cut by 065; will block out of her prompt 2026-12-15).
- **050** Emotion: sulking from grievance, refusal is hers, lingering wishes seep into mood. **031** Emotion
  authority v2 (appraisal + grievance ledger). **032** Presence authority. **053** She learns Eray from his reactions.
- **062** Self-awareness on demand: she inspects her own code changes with a tool, no prompt block.
- **039** Command lane, commitment ledger, fake-action gate (no claimed action without evidence).

**Hands and work**
- **055** Universal hands, task engine bounded only by the futile-loop fuse, parallel missions.
- **041** Task engine: one request → plan, do, finish with evidence (fixed limits → 055).
- **040** Multipurpose agent and capability catalogue (risk tiers → 054). **030** Daily tasks approval-free.
- **049** Job ledger: the running job is first-class; abandon by ID; approval channel rules.
- **057** Live test 1 fixes: one voice, page state, close hand, critic gate, barge ducking.
- **014** His real Opera GX profile, full capability. **006** `tools/` is the action package.
- **056** Self-improvement space (STAGING / subprocess / EXTENSIONS, auto backup, CORE via review) — in code, off.

**Senses and body**
- **008** Omni-Watch 0-token perception. **033** Evidence-based touch gate. **042** Co-watching by noticing; Screen
  State authority (watching parked). **051** Curiosity looks (parked with her own life).
- **034** Screen reading gate — draft; its clipboard removal shipped; screen watching now follows the 12-15 plan.
- **052** Body: physical crossings, seats, walk without skating, breath, gaze. **003** Qt/PySide6 + three.js shell.
  Both stand until Eray's verdict on the Unity demo (port the body or fix the model).
- **009** No shadow mode in PostureMachine. **004** In-process typed EventBus. **005** Same-object organ proxies.

**Memory, data, models, budget**
- **061** One SQLite access module (`memory/db.py`); tests can't touch his real memory.
- **059** Her own space (diary, works, archive); privacy for content, never for actions.
- **068** Curiosities and small things from lived material (parked with her own life).
- **074** Model switch = two settings (`LUCY_BRAIN`, `LUCY_CHEAP`); purposes name roles; judge chain measured.
- **069** Budget shape: economy mode and monthly pool for her own work — in code; its numbers predate the 12-14/15
  money stance (dev spend zero, her spend read per hour).
- **007** System Python 3.12.

**Design records, proposed and only partly built (direction, not promises):** 017 activity authority (authority
part built), 018 tool runtime, 019 task runner, 020 phased process split, 021 animation catalogue, 022 memory facade
(storage open), 023 learning levels, 024 capability acquisition, 025 layer layout, 026 protection layers, 027 taint
tracking (realised by 054), 028 data classes / secret store, 029 schema migration. 037 video watching as her first
own activity (accepted; parked).

**Superseded:** 012 → 060 · 013 → 046 (G-SEC opened by 063) · 015 → 046/054/069 · 016 (single roadmap) → the bets
board in `AI_HANDOFF.md` (2026-12-15) · 047 → 074 · 058 → 065 · 070 (speech on Haiku) → 074. Partly: 036 approval
list → 046/054; 040 risk tiers → 054; 041 fixed limits → 055; 046 outbound line → 064, its brain roles → 074;
048 proposal feeding → 065.

---

> Last updated: 2026-11-21 (ADR-050 C3 emotion; C3 notes on ADR-048 known gaps and ADR-044). Previous:
> 2026-11-21 (ADR-057 live test 1 fixes; ADR-048 jealousy feed and `hareket` channel
> notes, ADR-049 addenda box note). Previous: 2026-11-20 (ADR-048 irade (will) + urge engine + conversational floor, step 3;
> ADR-044 C2 and ADR-046 notes; Open decision 24 closed with K1). Previous: ADR-049 job ledger + approval channel; ADR-043 note.
> Every significant architectural decision is kept here in **one place**; other documents reference by ADR number.
> Statuses: **Accepted** (in force) · **Proposed** (designed, awaiting Eray's approval and implementation) · **Open** (undecided)
> · **Superseded** (link to new ADR).
> Conflicting decisions are not resolved silently; they are recorded as "Open" or "Open conflict".
>
> New ADR template: Context · Decision · Alternatives · Consequences · Status · Date.

---

## Accepted — retroactive record (decisions made in earlier phases)

### ADR-001 — Single authority for every state
- **Context:** Speaking while sitting made Lucy stand up; the same data was kept in two places and one went stale
  (`AI_HANDOFF.md` Section 6, lessons 1 and 5).
- **Decision:** Every state has a single writer (posture: PostureMachine; emotion: `soul/mood.py`; rule/mode:
  `core/state_manager.py`). Others read or make requests.
- **Alternatives:** Per-component local state (existed previously; produced drift).
- **Consequences:** New state types (activity, task) also come with a single authority (ADR-017, 019). Remaining copies
  (pose in 3 places, conversation history in 5 places) are technical debt (Stage 2). 2026-11-18: emotion copies removed —
  `character_state` emotion fields are a read-only mirror, emotion reasons live in `soul/affect` (ADR-031); new authority
  for presence is `core/presence` (ADR-032).
- **Status:** Accepted (2026-11-17).

### ADR-002 — Frontend makes no decisions
- **Context:** WS messages changed pose directly and broke ledge sitting.
- **Decision:** The renderer only draws backend commands; decisions are on the Python side.
- **Consequences:** Body Director (ADR-017) and the animation catalogue (ADR-021) also follow this principle: catalogue
  selection is driven by posture/activity/emotion provided by the backend. Local emotion guessing in
  `interactionController.js` is residual debt (X-ray 3b).
- **Status:** Accepted (Phase 1).

### ADR-003 — Desktop shell: Qt/PySide6 + QtWebEngine + Three.js/three-vrm
- **Context:** Vision §14 requires choosing native integration technology with its trade-offs. Current shell: PySide6
  frameless/transparent/topmost window + three r180 + three-vrm 3.5.5 (local vendor) inside QWebEngineView.
  Tested shell physics exist: ledge tracking (DWM bounds), multi-monitor walking, depth, grab/fall.
- **Decision:** Kept. Gaps are closed with Qt + Win32: click-through (bone proxy/alpha hit region),
  taskbar (`SHAppBarMessage`), DPI (physical ↔ logical conversion in one place).
- **Alternatives:**
  - Electron: JS-only shell; Python core still a sidecar process; ~150 MB; shell physics rewritten. No gain.
  - Tauri (Rust + WebView2): lightweight, but new language; shell physics and Win32 integration rewritten.
  - C#/WPF: best Win32 access, but WebView2 transparent overlay issues inside WPF (airspace) and full rewrite.
- **Consequences:** Python remains the single language; Qt window behaviors live in `body/` mixins. Process separation
  follows ADR-020.
- **Status:** Accepted (existing; trade-offs documented on 2026-11-18).

### ADR-004 — In-process, typed EventBus
- **Decision:** `core/nervous_system/event_bus.py`: fixed topic set, unknown topic raises `ValueError`, subscriber
  errors routed to a single channel, synchronous dispatch.
- **Consequences:** 6 dead + 3 unlistened topics exist (`docs/ARCHITECTURE.md` §2); wired or deleted in Stage 2.
  After process separation (ADR-020), cross-process events pass through the Body protocol.
- **Status:** Accepted (Phase 3).

### ADR-005 — Same-object proxies in organ migration
- **Decision:** `core/X.py` → `sys.modules[__name__] = soul.X`. `from soul.X import *` copies are not used (patches hit
  the wrong object). New code uses the canonical path (`soul.*`, `body.*`).
- **Consequences:** Moves on track D (ADR-025) use the same pattern.
- **Status:** Accepted (Phase D, 2026-11-18).

### ADR-006 — No `action/` package; `tools/` remains the action package
- **Decision:** Moving 20+ files creates churn without benefit.
- **Consequences:** ADR-025 proposes separating the mix inside `tools/` (action + developer tools + generated scripts):
  developer tools to `devtools/`, generated scripts to STAGING. Core action tools stay in place.
- **Status:** Accepted (Phase D).

### ADR-007 — System Python 3.12
- **Decision:** Lucy runs on system Python 3.12; `.venv` is an incomplete old environment and is not used.
  `requirements.lock` holds exact versions.
- **Consequences:** Extensions are **not installed** into system Python; they use their own isolated environments
  (ADR-024).
- **Status:** Accepted (Phase 8 Wave 5).

### ADR-008 — Omni-Watch: 0-token perception
- **Decision:** Single capture loop, RAM rings (3 min), 0-token interestingness, gated collage VLM, privacy pause,
  Lucy windows excluded from capture; behind a feature flag (enabled with Eray's approval).
- **Status:** Accepted (2026-11-17).

### ADR-009 — Shadow mode skipped in PostureMachine
- **Decision:** Enabled directly by Eray's decision (Phase 1).
- **Status:** Accepted (2026-11-17).

### ADR-010 — Code does not write sentences
- **Decision:** Everything Lucy says is generated by the LLM from current state; code only reports state and
  permission. No canned line/exclamation pools (`docs/archive/plans-2026-11/LUCY_KARAKTER_PLANI.md` §0).
- **Status:** Accepted (2026-11-18). Remaining template pools (`_GRUDGING_*`, `_ACK`, `_VETO_LINES`) are debt.

### ADR-011 — LLM gateway and model-agnostic identity
- **Decision:** `core/llm_gateway.py` per-purpose provider chain (`config/agents.json`), key pool, fallback.
  Identity `config/persona.yaml` → `soul/persona.py`.
- **Debt:** DeepSeek key mandatory (`core/brain.py`); `core/router.py` bypasses the gateway; planner/synthesizer
  hardcoded to `deepseek-chat`. On the roadmap as a small standalone task.
- **Status:** Accepted.

---

## Accepted — Eray's decisions (2026-11-18)

### ADR-012 — Documentation language
- **Decision (changed by ADR-060, 2026-11-21: records are now English):** Permanent documents are in Turkish. `docs/LUCY_VISION.md` Appendix A carries the original English
  directive verbatim, and Appendix B carries Eray's additional instructions verbatim; in case of semantic divergence,
  the original text prevails.
- **Status:** Accepted.

### ADR-013 — Security debt deferred + G-SEC invariant gate
- **Context:** Review found these gaps: in voice approval, "yapma" (don't) / "devam etme" (don't continue) count as
  approval (`mind/dialog_loop.py:244`, `:990`); `core/worker_agent.py:77 → tool_synthesizer` runs LLM-written Python
  without approval; `run_multistep_plan` falls back to invisible console approval; clipboard stores all text; tool
  success is guessed from text prefix.
- **Decision 1 (Eray):** These gaps are added to the to-do list (roadmap Stage 1) and **suspended for a while**.
- **Decision 2 (Eray) — G-SEC, invariant principle:** Until security debt is closed, Lucy's autonomous activities and
  self-improvement mechanisms **cannot be enabled live**.
  - Closure criteria (all four fixed and tested): (a) approval parser — refusal words mean refusal, prompt states tool
    name and effect, timeout means refusal; unit-tested + "yapma" (don't) tested live; (b) unapproved code execution
    disabled (`worker_agent → tool_synthesizer`, `run_multistep_plan` invisible approval); (c) clipboard secret filter;
    (d) structured result verification (`ToolResult`), at minimum for tools subject to approval and autonomy.
  - (Changed by ADR-046, 2026-11-20) This closure criterion is no longer the opening condition; see the "Changed by
    ADR-046" note below for the new criterion.
  - Stages 7 and 9 cannot begin until these close. (historical criterion; ADR-046 note: Stages 7/9 now open with Eray's
    two live verifications)
  - May proceed: read-only analysis, architectural design, safe development preparations (flag off, tests, STAGING
    sandbox).
- **Scope boundary:** The principle targets tool-using autonomous activity. Existing reflex initiative that calls no
  tools (speaking/roaming/fidgeting, `core/mind/initiative.py`) is out of scope.
- **Interpretation — requires Eray's confirmation:** Live steps of capability acquisition (external install, running
  staged code, extension promotion; roadmap Y3/Y4) were also counted as "self-improvement mechanisms" and placed under
  G-SEC. If Eray says otherwise, this ADR will be updated.
- **OPEN CONFLICT:** The `worker_agent → tool_synthesizer` path is a mechanism of the kind covered by G-SEC and **is
  live today**. The moment the principle is accepted, existing code violates it. Not resolved in this task because no
  code was changed. Recommendation: when security debt reopens (or immediately if Eray wants), the first task is to gate
  this path behind a flag. Decision is Eray's (Open decision 13).
- **Status:** Accepted (2026-11-18); interpretation item pending.
- **Changed by ADR-046 (2026-11-20):** the opening criterion is Eray's two live verifications: (1) Eray's request runs
  without approval (requires no security approval); (2) the three red lines work (destruction/money, external data is
  not a command, core is safe). Autonomous background work is off by default during coding and initial tests. **These
  two verifications are the sole opening condition.** The four code items (a–d) remain as protections already in code;
  they are not an extra opening condition. (b) is reinterpreted under red line 2: Lucy's code runs without approval only
  inside STAGING, a separate subprocess, or EXTENSIONS; never directly in CORE. Scope and the "may proceed" list are
  unchanged. The "live 'yapma' (don't) test" requirement below is historical record.
- **Criterion status (2026-11-18 evening, in code + unit-tested; awaiting live verification):**
  (a) approval parser ✅ `930e97a` (`mind/approval.py`) — live "yapma" (don't) test PENDING;
  (b) unapproved code execution disabled ✅ `a3fdb79` (`agents.code_synthesis` off by default; synthesizer fail-closed;
  refuses in background if no approval channel, `run_multistep_plan` cannot be chained) — **open conflict resolved**;
  (c) clipboard secret filter ✅ `26632c9` (`core/secret_filter.py`); (d) structured result ✅ classifier slice `4ef45ed`
  (`core/tool_result.py`; typed return in Stage 3). **G-SEC closure is recorded only after Eray's live "yapma" (don't)
  test.**
- **Proportionality review (ADR-036):** (a), (c), (d) are kept; (b) disabling code synthesis is TEMPORARY — converted to
  unapproved but isolated execution via the Y2 STAGING sandbox. No new criteria are added to G-SEC.

### ADR-014 — Browser and access: real Opera, full capability
- **Decision (Eray):** Lucy should be able to use and see everything on the computer; browser priority is **Eray's real
  Opera GX profile**. Capability is full; permissions are layered (ADR-015, ADR-018 risk tiers).
- **Technical uncertainty:** Since Chromium 136, `--remote-debugging-port` is ignored on the default user data
  directory. If Opera GX inherited this restriction, connecting to the real profile via CDP may not be possible
  (Unknown; to be tested in Stage 3).
- **Mechanism order:** (1) CDP on the real profile (if allowed; 127.0.0.1 only; port open only when needed);
  (2) **Lucy Opera extension** (runs in the real profile; tab/media/page access; token-authenticated localhost WS to
  Core; no debug port needed); (3) UI Automation / keystroke fallback. Playwright's separate profile remains a fallback
  for headless research.
- **Accepted risk:** While CDP is open, any local process can control the browser; Lucy accesses logged-in accounts.
  Mitigations: localhost only, port only when needed, R3/R4 actions require approval/prohibited, external content trust
  (ADR-027).
- **Status:** Accepted (decision); mechanism to be added to this ADR based on Stage 3 outcome.

### ADR-015 — Autonomous permission profile and cost ceiling
> Changed by ADR-054 (2026-11-21): the "file writes, installs, messages and system changes ask approval" profile is replaced by
> the three red lines (`red_line()`); Lucy's own jobs are free except K16 (no writes to Eray's belongings) and K22 (no CORE writes);
> while Eray is away, line jobs are deferred (`ertele`), not asked. The cost ceiling is unchanged.
- **Decision (Eray):** For tasks Lucy initiates herself, reading, watching, and research are free; file writes,
  installs, sending messages, and system changes require approval; there is a daily LLM cost ceiling. R4
  (finance/accounts) is never autonomous. Table: `docs/ARCHITECTURE.md` §5.2.
- **Cost ceiling (Open decision 4, Eray 2026-11-18):** no ceiling needed — a cheap model is used; only a behavioral
  bound against runaway loops (a few self-activities per hour, no repeating identical content). (ADR-044/046: runaway
  loop fuse only, no counter; in step 4/5.) (Changed by ADR-046, 2026-11-20: the rationale for no ceiling is no longer
  a cheap model, but vision §19A — quality is not throttled, only waste is cut.)
- **Refinement (ADR-036, 2026-11-18):** "file writes require approval" narrowed: writing to Lucy's own area is free;
  reversible (journaled) writes to user files are R1 free; deletion / irreversible overwrite, installs, messages, and
  system changes remain subject to approval; R4 never autonomous. **Code reality (2026-11-18):** `write_file`/`edit_file`
  are already approval-free in code (`AUTONOMOUS_TOOLS`) and an `agent_journal` snapshot is taken before writing; no
  extra work, document aligned with code.
- **(Changed by ADR-046, 2026-11-20):** installs, messages, and system changes no longer automatically require approval.
  When Eray is away (`away`), Lucy is free; when Eray is at the computer (`present`), she asks out of courtesy before a
  major task or install (not a security approval). Lucy's own accounts are free. Approval remains only at the three red
  lines (messages on Eray's behalf and account settings are part of line 1; R4/money still requires approval).
  Implementation in step 4.
- **Status:** Accepted (refined by ADR-036).

### ADR-016 — Single active roadmap
- **Decision:** `docs/archive/plans-2026-11/DEVELOPMENT_ROADMAP.md` is the single active plan. `docs/archive/plans-2026-11/YOL_HARITASI.md` (Phases 0–8) remains as
  historical record; X-ray §5 and Character Plan ordering were merged into the new roadmap (Character Plan = detailed
  design of track K).
- **Status:** Accepted.

---

## Proposed (2026-11-18; awaiting Eray's approval and implementation)

### ADR-017 — Activity authority (+ Agenda, Body Director)
- **Context:** There is no record of "what Lucy is doing right now / why / what next"; the avatar cannot reflect actual
  activity (`watching` is never sent).
- **Decision:** `core/activity/`: pure state machine in the PostureMachine pattern; `kind`, `origin`, `goal`, `why`,
  `resources`, `interruptible`, `agenda`. Starts/ends only with verified evidence; persistent; publishes
  `ACTIVITY_CHANGED`; enters snapshot/prompt. Agenda selects activities above reflex initiative. Body Director chooses
  anchor/direction/gaze from activity + desktop and requests PostureMachine.
- **Alternatives:** Keeping activity inside `initiative` (mixes reflex with intent); state in frontend (violates
  ADR-002).
- **Consequences:** Stage 2 (authority), 5b (Body Director), 7 (Agenda, subject to G-SEC).
- **Status update (2026-11-18): authority part ACCEPTED and implemented as 2a.** Eray's conditions:
  (1) extensible kind registry (`core/activity/registry.py`, `register_kind`); (2) concurrency and priority are not
  blocked — priority ordering in the `focus` layer (ties: user > self > system), others paused and auto-resumed when
  focus ends; `background` layer concurrent; (3) record ≠ reality — evidence source is re-queried, activity ends if
  unverified; (4) not resumed across restarts, task persistence belongs to Task Runner; (5) `activity.changed` published
  with a versioned contract (v1) for future personality/avatar/autonomy/memory listeners; (6) scope limited to 2a,
  locked files untouched.
  Prompt line texts are the exact sentences provided by Eray; sole deviation: "YouTube videosu izliyorum" (I'm watching a
  YouTube video) is said only when YouTube is seen in the media/window title, otherwise "Bir video izliyorum" (I'm
  watching a video) (no unverified claims).
  Agenda and Body Director remain Proposed.

### ADR-018 — Tool Runtime
- **Decision:** Single `ToolSpec` registry: schema, handler, category, risk tier (R0–R4), read_only, timeout, verifier,
  origin, version, lifecycle status, `provides`, owning layer. Structured `ToolResult` (ok / error / denied / timeout /
  unverified + evidence). Permission profile: user / autonomous / background. MCP tools enter the same registry via
  adapter. Existing tool code is wrapped, not rewritten.
- **Alternatives:** Existing five scattered lists (produces inconsistency).
- **Consequences:** Infrastructure for G-SEC criterion (d); ready for capability acquisition (ADR-024).
- **First slices (2026-11-18):** `close_app` R1 + verifier (ADR-030); `core/tool_result.py` single classifier
  (ok/error/denied/blocked/timeout/empty/unverified) — used by brain events, observer, planner, fast reflex; a refused
  step is not worked around with a plan B.

### ADR-019 — Task Runner and experience log
- **Decision:** Persistent tasks + steps; checkpoints, priority, cancellation (killing subprocesses), step/approval
  timeout, resume on restart (world check via verifier before side-effecting steps). `BackgroundTaskManager`,
  `worker_agent`, and `task_planner` merge here; scheduler writes to the queue. Steps are the experience log.
- **Note:** Storage location is subject to the open decision in ADR-022.

### ADR-020 — Phased process separation
- **Context:** Single process today; a native crash brings everything down; renderer crash is unhandled. Vision §16
  requires not relying on a single process.
- **Decision:** (1) Persistent state (Activity, Task) + renderer crash handler + uvicorn supervision; (2) Body protocol
  explicitly defined (today `body/` mixins call Python directly); (3) Core/Shell as two processes + launcher supervising
  both.
- **Alternatives:** Immediate split (high risk, many shell ↔ core calls); never splitting (violates vision §16).
- **Open:** timing (Open decision 5).

### ADR-021 — Animation catalogue and layered blending
- **Decision:** `frontend/animations/catalog.json` as single metadata source (read by Python + JS): category, loop,
  layer, start/end pose, transitions, required anchor, purpose. JS hardcoded tables move to the catalogue (same behavior
  first); transition clips actually play. Blending: base + upper body + additive + face + procedural gaze.
- **Open:** source of new clips (Open decision 3).
- **Step 1 ✅ (2026-11-18, `8f24df7`):** `tools/anim_catalog_build.py` → `frontend/animations/catalog.json`
  (read-only derivation: duration, root motion, bone set, hip Y → pose, JS usage → role/loop/layer, pack sha256) +
  `core/anim_catalog.py`. Findings: 46/87 clips appear in no table; 5 suspected duplicate groups.
  Step 2 (JS tables reading the catalogue) touches locked `frontend/js/vrm/*` → Eray's approval.

### ADR-022 — Memory facade: single interface; storage layout OPEN
- **Decision (firm goal):** Single memory interface; channels: episodic, semantic, procedural, project,
  self/personality, contextual. Character Plan Steps 4–5 write to this facade; no parallel store is opened.
- **Open:** Storage layout. The "all in one SQLite" proposal was withdrawn (Eray, 2026-11-18). Decision will be made by
  measurement: table/row counts and daily growth; query latency (today `turn_plan` memory recall is 0.44–0.59 s);
  entity count (recall scans the whole table); write frequency (experience log may contend with chat history; SQLite has
  a single writer); backup/encryption need (sensitive data may want separate storage); search need (Turkish stem +
  vector). Input: today `jarvis.db` mixes memory with operational data (`scheduled_jobs`, `task_plans`, `worker_cache`,
  `clipboard_history`).
- **Rule:** Without a reasoned ADR, working stores are neither merged nor split (including the 3 skill stores).

- **Measurement (2026-11-18, `07c798c`, `python -m tools.memory_measure`):** `jarvis.db` 1.1 MB; messages 1641 rows
  (~274/active day, ~250 KB), entities 120 + embeddings 120 × 3 KB (~370 KB, largest item), relations 119, skills 40,
  clipboard_history 44. File stores: 18 files ~420 KB (mostly logs). Memory recall time is **not measured** in latency
  logs (measurement point missing). Sensitive data: pre-filter key/password patterns in clipboard_history (7-day
  retention will purge them). Scale is small: a single SQLite is not a bottleneck today; decision is Eray's (Open
  decision 8).

### ADR-023 — Learning and self-improvement levels (L0–L4)
- **Decision:** L0 fact (automatic); L1 procedural skill, no code (automatic once verified); L2 behavioral preference
  (bounded, logged, reversible); L3 config/prompt + reviewed external capability install (Eray's approval); L4 any new
  code — core in main repo worktree, Lucy-generated tools in EXTENSIONS pipeline; STAGING/worktree + test + lint + eval
  + Eray's approval + tag/rollback. Lucy cannot write directly to running core code. Learning loop: experience →
  reflection → candidate → controlled verification → promotion/demotion; failure diagnosis routine.
- **Consequences:** Live L3/L4 steps are subject to G-SEC (ADR-013).
- **(Changed by ADR-046, 2026-11-20):** "Eray's approval" in L3/L4 splits into two: Lucy's own extensions and agents are
  installed without approval (STAGING or subprocess → test → automatic backup → EXTENSIONS); code modifying CORE waits
  for Eray's review on a separate branch. Implementation in step 6.

### ADR-024 — Capability Acquisition Layer
- **Context:** Vision Appendix B item 1. Today's only precursor `core/tool_synthesizer.py` is unsafe.
- **Decision:** Separate layer; shares the same registry with Tool Runtime. Lifecycle: discovered → candidate → STAGING
  → tested → verified → active (EXTENSIONS) → retired/rolled back; rejected candidates are kept with their rationale.
  Sources: MCP, CLI (PATH, winget, **CLI-Hub/CLI-Anything**, Lucy-generated), HTTP API, Python, PowerShell, UIA/COM,
  browser extension, Lucy's own tools. Proliferation prevention: `provides` taxonomy + semantic similarity +
  primary/fallback ranking + periodic audit. Testing: manifest + contract + tests + verifier + golden task. Versioning:
  semver, pin, last N versions, rollback. Isolation: out-of-process, own venv, sanitized environment, Job Object,
  timeout.
- **CLI-Anything evaluation:** HKUDS, Apache-2.0; CLI-Hub (`pip install cli-anything-hub`, `cli-hub
  search/install/launch`) + 7-stage CLI generator plugin for coding agents; output self-describes via `--help` and emits
  JSON; Python 3.10+; generator requires Git Bash/WSL on Windows. **It is one source, not a mandatory dependency.**
  Community code → STAGING + review + isolation; never installed into system Python.
- **Honest boundary:** Per-process network blocking on Windows requires administrator firewall rules; network access is
  declared and monitored, cannot be fully enforced.
- **Alternatives:** Manually added tools only (narrows the vision); loading extensions in-process (no isolation);
  containers (unnecessary technology).
- **Consequences:** Roadmap Y1–Y4; live steps subject to G-SEC.

### ADR-025 — Layer layout and path authority
- **Decision:** CORE (existing packages in place) · CORE assets (`model/`, animation pack, voice samples) · EXTENSIONS
  (`extensions/<id>/`) · STAGING (`staging/<aday-id>/`, outside git) · DATA (single data root) · SECRETS (outside git,
  target Credential Manager/DPAPI) · LOGS · BACKUPS (outside project). Prerequisite: `core/paths.py` path authority
  (same behavior in the first step). Moves happen after backup + updating this ADR, using the same-object proxy pattern
  (ADR-005). Table: `docs/ARCHITECTURE.md` §8.2.
- **Open:** Whether EXTENSIONS is a separate git repository (recommendation: yes, so Lucy's commits do not mix into
  development history); whether `data/preferences.json` is config or data.

### ADR-026 — Three protection layers
- **Decision:** (1) local git + pre-commit secret scan; (2) private GitHub repository (opened by Eray, push only with
  approval, not a data backup); (3) independent encrypted data backup: SQLite online backup API, off-project +
  off-machine target, 7/4/12 retention, Windows Task Scheduler, regular and pre-/post-migration **restore rehearsal**.
- **Findings:** no remote repo; `.env` and `data/api_token.txt` never committed in history; `model/` is outside git and
  its only copy is 3 days old, on the same disk, incomplete.
- **Open:** off-machine target and encryption method (Open decision 10); whether `voice/studio/*.wav` should go to
  GitHub (Open decision 15).

- **B1 ✅ (2026-11-18, `fc93d31`):** `tools/secret_scan.py` (patterns shared with `core/secret_filter.py`; report never
  prints secret text) + pre-commit staged scan. Full git history scanned: **clean** (candidates were three.js constants
  and fake keys in log tests).

### ADR-027 — External content trust: per-task taint tracking
> Changed by ADR-054 (2026-11-21): the per-task taint flag becomes provenance (`core/turn/provenance.py`): a content trail
> (fingerprints) plus who asked (`Yetki`), carried into background tasks, scheduler, recovery and the parallel pool. A line
> hit under external content is `karantina` (no question to Eray); structural, no keywords.
- **Context:** Under ADR-014 Lucy will access logged-in accounts; during autonomous browsing a page could inject
  instructions. Today's `_turn_untrusted` is a single shared flag and can race with background threads.
- **Decision:** Content read from web/screen/clipboard/files taints the task; in a tainted task, R1+ state-changing
  tools require approval; instructions inside content do not count as commands. Invariant principle 16.
- **Refinement (ADR-036):** in a tainted task, approval applies only to outbound sending, deletion,
  executable/autostart files, and system changes; reversible local writes are free + logged. The "instructions inside
  content do not count as commands" principle remains in full force. Implementation: order 1 "freedom slice" (before
  Screen Perception; otherwise every screen read would trigger approval).
- **(Changed by ADR-046, 2026-11-20):** approval in tainted tasks is replaced in step 4 by the mechanism of red line 3
  (external data quarantine): action authority comes from Eray's request or Lucy's own goal, never from read content.
  Until then, code runs as it does today.

### ADR-028 — Data classification and secret store
- **Decision:** Classes: secret · personal/sensitive · personal/persistent · operational · derived · code/docs. Class
  determines git inclusion, backup encryption, retention period, and extension access (`docs/ARCHITECTURE.md` §8.3). The
  secret store grants extensions per-call scoped access.
- **Open:** Credential Manager vs. DPAPI file (Open decision 11).

### ADR-029 — Data schema versioning and migration
- **Context:** `core/state_schema.py` covers only 4 JSON files; SQLite tables have no migration framework.
- **Decision:** Schema version + forward/backward migration for every store; verified backup before migration
  (principle 19). Prerequisite for Stage 6 and D2.

### ADR-030 — R1 daily tasks approval-free on user request; first ToolSpec slice
- **Context:** There was no tool to close a window; the model wrote `run_powershell Stop-Process -Force`, falling into
  R2 approval ("Operayı kapatır mısın?" (Could you close Opera?) → approval; live test 2026-11-18). Also, the voice
  approval parser counted "onaylıyorum" (I approve) as refusal and "yapma" (don't) as approval.
- **Decision (Eray, 2026-11-18: "günlük işlerde kaldır" (remove it for daily tasks)):** §5.2 R1 (reversible local
  operation) is approval-free on user request. First tool `close_app` (`tools/close_app.py`): graceful close via
  `WM_CLOSE` + **verification** (principle 11), process-name-first matching, Lucy's own window and system processes
  protected. `core/tool_policy` routes "kapat" (close) requests to this tool (except a single tab). R2/R3/R4 (deletion,
  install, message, finance, forced process kill) remain subject to approval. Approval parser `mind/approval.py`:
  refusal word wins, ambiguous/empty = refusal, question states tool name + effect + target; 120 s timeout in background
  approval = refusal.
- **Consequences:** G-SEC criterion (a) met in code (unit-tested); **awaiting live "yapma" (don't) test** (changed by
  ADR-046, 2026-11-20: opening criterion is now Eray's two live verifications; ADR-013 note). Full `ToolSpec` registry
  in Stage 3; `close_app` moves there as the first R1 + verifier example.
- **Status:** Accepted + implemented (`930e97a`).

### ADR-031 — Emotion authority v2: reasoned appraisal + grievance ledger
- **Context:** Emotion had a single authority (ADR-001) but was reasonless: the model saw numbers and fabricated causes
  ("yanağım yanıyor" (my cheek is burning), "pokenin anlamı ne" (what does poke mean)); touch anger/neglect left no
  trace, and a single "özür dilerim" (I'm sorry) wiped everything; `patience or 0.68` read 0.68 when patience was 0;
  frontend and `character_state` wrote emotion separately.
- **Decision:** `soul/mood.py` remains the numerical core and SOLE store (`data/mood.json`, schema 2). On top of it,
  `soul/affect/`: `appraisal` (event → delta + Turkish reason; under mood lock), `grievances` (grievance ledger — first
  slice of K4 relationship channel: reason, severity, repair, recurrence; decays slower than anger, sets a floor on
  axes; apology repairs only the relevant grievance proportional to sincerity, at most half in one go; closure = repair
  + time), `snapshot` (single read: numberless `prompt_block`, single `expression` mapping → TTS tag + gain + avatar).
  Write gates: `mood.on_user_message`, `mood.apply_touch` (only touch passing ADR-033), `mood.apply_absence` (ADR-032
  return). `AFFECT_CHANGED` v1 published. `character_state` emotion fields are a read-only mirror.
- **Alternatives:** Separate `relationship.json` store (conflicts with ADR-022 open decision and "no parallel store"
  principle; can be moved once K4 facade is built); evaluating every event via LLM (latency + cost; interface is open to
  this).
- **Consequences:** Every voice path (dialog, inner voice, touch, initiative, live_voice) reads the same reasoned block.
  Later, Body Director "reaction project" (roadmap 5e), K3 (laughter → emotion), and Agenda (activity by emotion) listen
  to this event. Remaining copy: frontend `interactionController` local visual guess (overridden by backend
  `lucy_emotion`; X-ray 3b).
- **Status:** Accepted + implemented (`942ae62`), flag `affect.v2`; awaiting live verification.

### ADR-032 — Presence authority
- **Context:** "Is Eray here / how long has he been away / did he just return" was scattered inside `initiative`; when
  Eray left the PC, Lucy complained aloud at the boredom threshold (vision §7: does not act like a notification system).
- **Decision:** `core/presence/`: pure `PresenceMachine` (present / idle ≥3 min / away ≥8 min, not away if media audio
  is playing) + return record (how many minutes away). Evidence: `GetLastInputInfo`, Eray's utterance, media audio.
  Single writer; readers: `initiative.allows_speech` (idle/away → no spontaneous vocal speech), consciousness line,
  emotion authority (longing on return; mild reproach after unannounced ≥60 min absence). `PRESENCE_CHANGED` v1.
- **Status:** Accepted + implemented (`352bd84`), flag `presence.enabled`.

### ADR-033 — Evidence-based perception gate (touch)
- **Context:** Frontend counted every grab's velocity spike, fall, and sitting moment as a "hard shake", and releasing
  after a drag as a "poke"; a test page connecting to the live server (`run_all` → `pet_visual_test`) injected fake
  shakes. Backend wrote these into emotion without verification (effectively violating ADR-002).
- **Decision:** `perception/touch_gate.py`: desktop shell (Qt) reports grab/release/sit/land moments; shake is accepted
  only while the shell is actually holding (excluding the first 400 ms and sit/land moments), poke is rejected
  during/right after drag; rejected events enter neither emotion nor the last-touch record (`system.log` `touch_gate`).
  Legacy behavior if no shell. Prompt hygiene: raw dicts, English zone names, and lifetime counters do not enter the
  prompt; touches in the last 2 min are in Turkish with age; window ledge is reported only while actually sitting. Live
  tests run only with `--live`.
- **Status:** Accepted + implemented (`ecef462`), flag `perception.touch_gate`. New principle 21 (ARCHITECTURE §10).

---

### ADR-034 — Screen Perception v1: single reading gate (DRAFT — Proposed)
- **Context:** Lucy "sees" the screen but cannot "read" it: Omni-Watch frame ring + gated visual model (ADR-008),
  `see_screen` (cloud VLM), and `tools/ui_tree.py` (UI Automation tree) are separate and unmeasured. In-window text is
  not read reliably. The clipboard feature will be removed by Eray's decision (high privacy risk, small contribution);
  the screen will be the single information channel. Action verification (vision §15), Lucy's own reading/watching
  activity (§6), and understanding Eray (§4) all hinge on this same gap.
- **Principle questions (ADR-035):** (1) Yes — Lucy can read text/error messages/video titles in the active window and
  talk about them. (2) Partly infrastructure: Tool Runtime verifiers and the first autonomous activity use it.
  (3) Necessary: verifiers must observe the world, otherwise they regress to text prefixes. (4) Simple path: not a new
  perception channel, but uniting the existing three pieces behind one gate + measurement. (5) When Eray says "bu hata
  ne?" (what is this error?), Lucy reads it off the screen without waiting for copy-paste; while watching a video, she
  knows what she is watching from the title/subtitles.
- **Decision (proposal):**
  1. **Measure first:** small eval suite (`tools/eval.py` `screen`): "what does the active window say", "what is the
     error message", "what is the video title" — accuracy/latency/cost table of today's three paths.
  2. **Single gate `perception/screen_reader.py`:** in order: UI Automation text (local, 0 tokens) → local OCR
     (Windows.Media.Ocr; if extra packages are needed, download requires Eray's approval) → visual model (only when
     needed, via Omni gate). Output is structured: `{pencere, kaynak, parçalar, ts, güven}`. Reading is subject to
     privacy pause (ADR-008) and `core/secret_filter.py`; Lucy windows are excluded.
  3. **Consumers:** shortened "currently on screen" line in the consciousness block (only when question/context requires
     it); Activity evidence (reading, video title); `verify(predicate)` interface for Stage 3 verifiers.
  4. **Clipboard removal in the same slice** (*implemented 2026-11-19 `ae2187e`; table not dropped — no data migration,
     7-day retention purges it*): watcher, `clipboard_get/set` tools, clipboard parts of `get_active_context` /
     `get_context_snapshot`, `clipboard_history` table (verified DB backup beforehand), related config and tests.
     `core/secret_filter.py` stays (browser + screen-reading filter).
- **Alternatives:** Keeping clipboard with a filter (hidden channel; small contribution to vision — rejected); VLM on
  every frame (cost + latency — rejected); OCR only (UI Automation text is more accurate and free — secondary path).
- **Order (2026-11-18 final review):** AFTER the first autonomous activity (Life Cycle v1, ADR-037) and experience
  evaluation, BEFORE the second activity (research). NOT a prerequisite for video (title + audio transcript + playback
  evidence suffice). Clipboard removal was split from this slice and moved to order 1 "freedom slice".
- **Status:** Proposed (draft) — no code.

### ADR-035 — Development principle: infrastructure is not success on its own
- **Decision (Eray, 2026-11-18):** Lucy's goal is not more modules/code/roadmaps, but to be a character living on the
  desktop, perceiving her environment, acting on her own decisions, remembering her experiences, learning, reacting to
  Eray, and developing a coherent digital life of her own over time. Before every stage, five questions are answered in
  writing (what new thing can she do in the real world; is it only infrastructure; is it necessary; is there a
  simpler/more cohesive path; what will change in user experience). Every infrastructure task names the real capability
  it unlocks.
- **Consequences:** The first autonomous activity (watching and reacting to a video she chose herself) is not postponed
  once security and verification conditions are met; marked as "shortest path" on the roadmap. The principle does not
  narrow the vision, invent new product goals, or justify rewriting working systems. `docs/LUCY_VISION.md` is the
  primary reference.
- **Status:** Accepted (Eray).

### ADR-036 — Proportional security: maximum freedom, real protection for real risks
> Changed by ADR-054 (2026-11-21): the proportional-protection principle is now implemented as exactly three red lines in
> `red_line()` (destruction/money/outbound, core, external content); everything else is `serbest`. Outbound defaults to
> `taslak`; the judge is fail-closed. K19 widens line 1 to any irreversible delete outside Lucy's area and temp folders.
- **Context (Eray, 2026-11-18):** Lucy is a personal digital life running on Eray's own computer for his sole use;
  multi-user access is not a goal. The goal is not maximum security but **maximum freedom**: Lucy must not turn into a
  safe but capability-crippled assistant. Security is not an end that blocks Lucy's growth, but a support system that
  lets her grow freely. Security is not zeroed out; Lucy is not paralyzed by unnecessary security engineering.
- **MASTER CONTEXT alignment:** Vision §17 applies in full ("reading is generally automatic; **permissions for
  reversible local operations are configurable**; stronger protection for destructive file operations; explicit approval
  for external messages, purchases, finance, sensitive account actions; clear limits on dangerous commands; free enough
  to be useful, bounded enough not to cause unchecked harm"). This ADR sets the area §17 leaves "configurable" in the
  **widest direction**. §11 controlled development loop, §11B STAGING → test → approval → EXTENSIONS separation, and
  Appendix B G-SEC gate are preserved.
- **Realistic threat model (protections are added only for these):**
  - **T1 Lucy's own error:** misheard command, model error, loop → irreversible data loss or serious system change.
  - **T2 Instruction from external content:** embedded instructions in a web page / file / screen text steering action.
  - **T3 Outbound actions:** message, email, post, purchase, account/financial transaction.
  - **T4 Secret leakage:** keys/passwords leaking to cloud models, git history, or GitHub.
  - **T5 Network access:** requests over LAN/Tailscale when `server.lan` is enabled (protected by token).
  - **Out of scope:** other local users, physical access, protection against Eray himself, advanced attackers.
- **Decision — rules:**
  1. Without a concrete threat (T1–T5), NO new security layer, approval mechanism, or restriction is added. Hypothetical
     vulnerability hunting does not slow development.
  2. Every security measure is justified in writing: **which threat does it reduce, what is its cost to Lucy's freedom,
     and does it run in the background?** If cost exceeds benefit, it is removed or narrowed.
  3. Protection preference order (from least restrictive): **reversibility** (snapshot / `agent_journal` / undo /
     backup) → **background check** (filter, scan, log) → **notification** → **approval** → **prohibition**. Approval
     only for irreversible, outbound, or serious system-modifying actions; prohibition only for autonomous R4
     (finance/accounts).
  4. Broad room to maneuver for low-risk, reversible, local operations: research, reading files, writing code, using
     apps, choosing her own activity, and developing her own tools are not restricted unnecessarily.
  5. Security checks run in the background whenever possible without affecting performance or user experience.
  6. Real protections are not removed; unnecessary restrictions are not maintained "in the name of security".
- **Evaluation of existing protections (2026-11-18; changes applied in order 1 "freedom slice", no code changes before
  live test 3 finishes):**

  | Protection | Threat | Cost to freedom | Decision |
  |---|---|---|---|
  | G-SEC (a) approval parser (refusal wins, prompt states tool + effect) | T1 | only on actions requiring approval; low | **Keep** |
  | G-SEC (b) unapproved code synthesis disabled (`agents.code_synthesis`) | T1 (regex trigger, mishearing, no sandbox, auto 2nd retry) | **high**: Lucy cannot write and run code | **Keep temporarily**; converted to **unapproved but isolated** execution via Y2 STAGING sandbox (moved forward). Eray can enable the flag himself if desired |
  | G-SEC (b) refuse in background if no approval channel | T1 | low (previously hung on invisible console) | **Keep**; improvement: route approval to voice channel instead of refusing (Stage 4) |
  | G-SEC (c) clipboard filter | T4 | — | Clipboard feature is being removed (ADR-034); `secret_filter` stays in the background for browser + screen reading |
  | G-SEC (d) structured tool result | accuracy (not a restriction) | 0 | **Keep** |
  | B1 commit secret scan | T4 | milliseconds per commit | **Keep** |
  | ADR-015: "file writes require approval" in autonomous work | T1 | high as written in docs | **Already free in code:** `write_file`/`edit_file` are in `AUTONOMOUS_TOOLS`, an `agent_journal` snapshot is taken before writing (reversible). No extra work; docs aligned with code. Deletion, irreversible overwrite, install, and system settings require approval |
  | ADR-027: write/schedule approval after reading external content (`RISKY_AFTER_UNTRUSTED`; screen-reading tools are also "untrusted sources") | T2 | medium → very high with Screen Perception (every screen read would trigger approval) | **Narrow (order 1):** in a tainted task, only outbound sending, deletion, executable/autostart files, and scheduled tasks require approval; reversible local writes are free + logged |
  | `run_powershell` allowlist (every non-read-only command requires approval) | T1 | high: approval even on Eray's everyday requests (Opera incident) | **Narrow (order 1):** destructive classes (deletion, formatting, registry, service, security policy, forced process kill, shutdown/restart, install) require approval; other local commands are free + logged + kill switch. No claim of complete safety; reversibility and logging are the primary protection |
  | `start_background_task` always requires approval | none (inner tools already pass through their own policy) | medium: giving Lucy background work asks a question | **Remove (order 1):** approval-free |
  | Deletion (previously only `run_powershell Remove-Item`, requiring approval) | T1 | high: every delete hits approval; for lack of a tool, delete requests fell into chat and turned into fabrication | **Implemented (D1, `49844cd`):** `delete_file` moves to Recycle Bin (reversible → R1, approval-free) and verifies; permanent deletion remains R2 with approval |
  | Approval for writing to executable extension / autostart path | T1, T2 (persistence) | low | **Keep** |
  | System directory protection (`safety_shield`) | T1 | low | **Keep** |
  | Omni privacy pause (bank/password window) | T4 | 0 (background) | **Keep** |
  | Kill switch / ESC | T1 | 0 | **Keep** |
  | API token (`server.lan`) | T5 | 0 | **Keep** |
  | R3/R4 approval and R4 autonomous prohibition | T3 | necessary | **Keep** (vision §17) |
  | G-SEC gate itself (Appendix B, invariant) | — | criteria complete in code; only live "yapma" (don't) test remains (changed by ADR-046, 2026-11-20: opening criterion is Eray's two live verifications — ADR-013 note) | **Keep**, but NO NEW criteria added; once closed, it is a completed task, not a permanent barrier |
  | ADR-013 interpretation item (live Y3/Y4 steps under G-SEC) | T1 | holds back capability acquisition | Proposal: once G-SEC closes, capability acquisition proceeds via STAGING → test → rollback; single-step / batch Eray approval for EXTENSIONS promotion (§11, §11B preserved; ban on direct CORE entry preserved) |

- **Consequences:** Stage 3 Tool Runtime risk tiers and permission profiles are designed according to this ADR
  (`docs/ARCHITECTURE.md` §5.2 updated). A 6th question was added to roadmap evaluation criteria. New security tasks are
  opened only with a concrete threat and cost justification.
- **Status:** Accepted (Eray, 2026-11-18). "Narrow/Remove" items in the table are implemented in order 1 "freedom slice"
  (right after live test 3); prerequisite for Screen Perception v1.
- **Changed by ADR-046 (2026-11-20):** approval list. Eray's request requires no security approval; approval remains
  only at the three red lines (destruction/money + outbound actions on Eray's behalf, core is safe, external data is not
  a command). Outbound work requires approval only when on Eray's behalf; Lucy's own accounts are free. Threat model,
  justification rule, and protection preference order are preserved. Code changes in step 4. The statements "§17 applies
  in full" and "Eray approval for EXTENSIONS promotion" above are also historical: Lucy's own extensions pass into
  EXTENSIONS without approval via test + automatic backup; Eray's review remains only for code modifying CORE (ADR-046
  Claude decision).

### ADR-037 — Life Cycle v1: first autonomous activity, own interests and lightweight Agenda (Accepted — not implemented)

> Note (2026-11-22): the Agenda choice (L6) and interest model (L1) are realized by ADR-058 (Y1 life engine); in code, unit-tested, not tried live.
- **Context:** Self-initiated activities (§6), the heart of the vision, are at zero. Most pieces of the video life cycle
  exist in code (see roadmap "Recommended order"); what is missing is the selection + interest + experience layer. Lucy
  has no interests of her own (persona only says "bazı şeyleri seversin" (you like certain things)). Target scene:
  vision §2 (Lucy sits on the ledge, watches a video in Opera, reacts).
- **Eray's decisions (2026-11-18; NOT IMPLEMENTED, input to this ADR):** (1) Lucy develops, changes, deepens, and
  discovers her interests herself; Eray vetoes, does not constantly prescribe. (2) If a second monitor exists, Lucy
  positions herself there primarily; she follows the activity window across any monitor; when the window moves, she
  perceives it, goes there, and sits again; natural tracking with existing capabilities in v1, advanced transitions
  later; integrated with existing body/window architecture. (3) Lucy may start her own video when Eray is idle or
  watching something else; never during games/meetings/focused work; if Eray speaks or directs attention to Lucy, she
  pauses and resumes later. (4) Genuine attachment over time (favorites, followed series) and co-watching invitations /
  asking Eray to put something on born from real interest — not a mandatory or repetitive pattern; turns into shared
  memories.
- **Principle questions (ADR-035):** (1) Yes — for the first time, Lucy experiences something she chose herself.
  (2) Minimal and strictly necessary infrastructure (lightweight Agenda, interest record, experience log).
  (3) Necessary: §6, §7, §8 (recurring interests), §10. (4) Simple path: as listener/producer of existing authorities;
  no second scheduler/autonomy system. (5) Eray sees Lucy watching a video chosen out of her own curiosity, hears what
  she watched and thought when he returns, Lucy remembers the next day, and her interests evolve over time.
- **Decision (proposal):**
  1. **Loop:** interest → choose → do → observe/understand → think → feel → share → remember/learn (+ body). Evidence
     for each link is in the roadmap table; **success = full chain verified live**.
  2. **Lightweight Agenda** (`core/mind/agenda.py`): sits above `core/mind/initiative.py`; candidate-generator registry
     per activity kind (`core/activity/registry.register_kind` pattern). Filters: Eray's activity (`initiative.classify`:
     never during games/meetings/focused work), presence (`core/presence`), request/restraint ("Sus artık" (Be quiet now)
     silences only speaking/sharing — decision 7), runaway loop bound (no cost ceiling — decision 4), time of day.
     Decisions go to Activity with `origin=self, goal, why`.
  3. **Interest model (Lucy herself):** on first launch Lucy generates her own curiosities from her personality (model
     layer + persona; not a list prepared by Eray); record fields: topic, weight, **depth** (curiosity → interest →
     favorite), source, last contact, veto. Weight/depth update with experience; new topics appearing in content become
     discovery candidates; balance between discovery and known interests. First learning level (L0/L1; generates no
     code). Store: existing memory interface (no parallel store, ADR-022); moves to K5 self channel once built.
  4. **Launch condition (technical dependency):** because content tracking relies on system audio transcription, v1
     launches **while Eray is idle**. When Eray watches something else, audio streams mix and clash with Lucy's voice →
     **v1.1**: Lucy's video is muted, content comes from subtitle text (video subtitle track; otherwise on-screen
     subtitles via Screen Perception). Honesty rule on videos without subtitles.
  5. **Honest experience:** every experience record carries coverage + confidence level; at low confidence Lucy does not
     say "izledim" (I watched it); no thoughts are generated about content absent from the transcript.
  6. **Experience log:** kind-agnostic schema (what I did, what I observed, what I thought, what I felt, confidence,
     whether shared), into the existing memory interface; moves to Stage 6 facade once built.
  7. **Body and monitors:** Lucy's video window opens on the second monitor if present; Lucy walks there (existing
     `body/locomotion.py` cross-monitor walk) and sits on its ledge (`sit_on_window` + target window). She tracks the
     window she sits on across monitors (`body/ledge.py` tracking); today she falls on a large jump (`LEDGE_MAX_JUMP`) →
     on the **activity window**, a large jump counts as "moved": Lucy perceives the new location, walks there, and sits
     again. This touches locked `_tick_sitting` (Open decision 21). Advanced transition animations are roadmap order 11.
  8. **Emotion:** "experience" event to `soul/affect`; expression/tone from emotion authority; looking at the video
     touches the locked gaze file (Open decision 18).
  9. **Model independence:** thinking/summary/interest generation goes through the model layer (`core/llm_gateway.py`);
     identity stays in persona.
- **v1.1 (roadmap order 4):** muted + subtitle watching; favorites and series tracking (where she left off); co-watching
  invitation / asking Eray to open something born from genuinely high curiosity and attachment — with frequency bounds
  and refusal memory (no nagging or canned patterns); if Eray is available and a second monitor exists, Lucy watches on
  her own screen; shared experiences connect to shared memories (K4) in Stage 6.
- **Alternatives:** Video-opening automation (not a life cycle — rejected); fixing interests via Eray's list (not Lucy's
  personality — rejected, Eray's decision); embedding Agenda inside `initiative` (mixes reflex with intent — rejected);
  Screen Perception + Tool Runtime first (no technical dependency, delays first activity — rejected); separate
  experience/interest store (ADR-022 — rejected); separate system for window tracking (clashes with existing `body/`
  architecture — rejected).
- **Afterward:** once completed, priority is not new infrastructure, but **experience evaluation** (roadmap order 3).
- **Dependency:** live test 3 + G-SEC closure. Open decisions 4, 7, 18, 21 decided by Eray (2026-11-18).
- **Implementation slices:** roadmap "Life Cycle v1 — implementation slices" (L1–L8, flag `life.v1`).
- **Status:** Accepted (Eray, 2026-11-18); **no code**. Implementation: roadmap order 2 (v1), 4 (v1.1).

### ADR-038 — Review of locked core and G-SEC scope (Accepted)
- **Context:** Eray: do not remove/change locks and G-SEC scope wholesale; first examine code, tests, and real
  development impact; evaluate unnecessary barriers separately from locks protecting finely tuned behavior; final
  decision is Eray's.
- **Evidence (2026-11-18 measurement; commit count / related test file count over the last 8 days):**
  - The lock list (`AI_HANDOFF.md` Section 5) was by its own wording placed "during Phase 1" and "until Phase 2"; Phase
    1 is finished. Some paths in the list are outdated (`core/pet_windows.py` → `body/pet_windows.py`,
    `run_jarvis3d.py` methods → `body/`, `main.py run_voice_mode` → `mind/dialog_loop.py`).
  - `core/brain.py`: 18 commits (most frequently changed file), 19 test files; lock is bypassed with approval every
    time. The real bottleneck is the 1600-line guardrail (currently 1598): new behaviors are forced into other modules.
  - `core/brain_exec/tools/policy/util/prompt/prompts.py`: 1–5 commits; covered by full test run +
    `approval_tools_test`, `tool_result_test`, `gsec_b_test`, `security_resilience_test`.
  - `core/posture/machine.py`: 3 commits, 8 test files (posture authority contract).
  - `core/mind/voice_gate.py`, `repeat_guard.py`: 2–3 commits, tested; protects anti-artificiality/anti-repetition
    behavior.
  - `body/ledge.py` (`_tick_sitting`), `body/locomotion.py` (`_pump_moves`): 5–6 commits, 6–15 test files; finely tuned
    ledge tracking and cross-monitor walking.
  - `frontend/js/vrm/heldPhysics.js`, `springBoneTuner.js`, `springColliders.js`, `physicsStates.js`,
    `gazeController.js`, `avatar.js placeCamera`: 1–2 commits, **no automated tests** (live visual test only); finely
    tuned physics/gaze/framing.
- **Evaluation (proposal):**
  | Group | Files | What the lock protects | Real impact | Proposal |
  |---|---|---|---|---|
  | A — Finely tuned, no automated tests | JS physics (`heldPhysics`, `springBoneTuner`, `springColliders`, `physicsStates`), `gazeController`, `placeCamera` | Hand-tuned feel (sway, hair, gaze, framing); regressions are only caught visually | Rarely changes; lock is real protection | **Keep lock**; touch one by one with Eray's approval + live visual check (e.g., Open decision 18 gaze) |
  | B — Behavioral contract, tested | `core/posture/*`, `voice_gate`, `repeat_guard`, `body/ledge.py _tick_sitting`, `body/locomotion.py _pump_moves`, barge-in | Single authority, anti-artificiality/repetition rule, ledge and walking behavior | Tests protect the contract, but the feel is seen live | **Lock → "test + live check" gate**: untouched without a green full test run + written live-check item; Eray sees every touch in handoff |
  | C — Frequently changed, well tested | `core/brain.py`, `core/brain_*.py` | Brain flow integrity | Lock is bypassed with approval every time in practice; real obstacle is the line-count guardrail | **Lock → full test gate**; keep the 1600-line guardrail, but make exceeding it a "trigger for planned decomposition (moving into TurnPipeline)", not a reason for workarounds |
  Extra: lock list paths should be updated (outdated paths) — this is a doc fix, not a policy change.
- **G-SEC scope:** (changed by ADR-046, 2026-11-20: opening criterion is now Eray's two live verifications; ADR-013
  note) all four criteria are complete in code; the only remaining thing is the live "yapma" (don't) test (live test 3).
  Once closed, G-SEC blocks nothing. **Proposal: no change needed in G-SEC** (the earlier proposal "do not make R0/R1
  autonomous activities wait for G-SEC" was withdrawn: no practical effect and Appendix B is Eray's invariant
  principle). If G-SEC reopens in the future, the R0/R1 distinction will be evaluated then.
- **Decision (Eray, 2026-11-18):** proposal accepted ("ne dersen o" (whatever you say)). Additional principle for Group
  A: touched when required by the vision, without breaking working systems (before/after live visual check). No change
  to G-SEC; Claude checks vision alignment at every step taken on its own initiative.
- **Status:** Accepted. Implementation (docs only): `AI_HANDOFF.md` Section 5 group list + `CLAUDE.md` "Locked core"
  summary.

### ADR-039 — Command lane, commitment ledger and fake-action gate (Accepted — implemented)
- **Context (live test 3, 2026-11-18):** Delete requests never happened. Three root causes: (1) `fast_lane` rightly
  counted "siler misin" (could you delete it) as "command", but `plan_turn` still queried the LLM router; Groq had been
  failing on every call since November 15 (error swallowed), Gemini timed out → fallback rule did not recognize the
  command → chat lane, no tools; (2) Lucy thought "desktop" was the old `C:\Users\X\Desktop` (the real desktop is on
  OneDrive); (3) in the toolless chat lane she fabricated "Dosyayı buldum, siliyorum… Silindi" (I found the file,
  deleting… Deleted) and then believed her own fabrication. Also, a clarification reply was mistaken for chat and the
  task was forgotten; on a GTA6 video she knew only the title and fabricated scenes; the instruction "devamlı anlat"
  (narrate continuously) was not detected; she brought up the grievance topic 5 replies in a row.
- **Decision:**
  1. **Command lane:** `fast_lane` "command" → tool lane (`router.local_route`) without waiting for the LLM router;
     router is only for "unknown". Per-provider circuit breaker (3 errors → 15 min) + first error reason logged.
  2. **Real folders:** `tools/known_folders.py` (`SHGetKnownFolderPath`); paths and tool text use real locations.
     `delete_file` moves to Recycle Bin and verifies (ADR-036 R1).
  3. **Fake-action gate:** `core/mind/claims.py` — an unbacked action claim in the chat lane is not spoken, the turn is
     re-executed in the tool lane, and the fake claim is not written to history (principle 11 applied to speech).
  4. **Commitment ledger:** `core/mind/commitments.py` — tasks are awaiting clarification / open / failed / done /
     abandoned; a clarification reply is a continuation of the task; open tasks appear in the consciousness block.
  5. **Honest vision:** while watching, the source of content knowledge (title only / audio transcript) is in the
     consciousness block; content questions go to the vision lane; "devamlı anlat" (narrate continuously) →
     evidence-backed narration mode (`start_video_commentary mode=anlatim`). A gaming video on YouTube does not count as
     playing a "game".
  6. **Snark pacing:** grievance persists, the same jab is not repeated back-to-back (hint by reply index).
- **Consequences:** The main source of the "Dediğimi yapmıyor" (She doesn't do what I say) feeling is closed; Lucy does
  not claim to have done tasks she did not do, nor forget tasks she asked about. The prerequisite for Life Cycle v1's
  honest-experience principle is met. Why Groq failed is now visible in logs.
- **Status:** Accepted + implemented (`49844cd` D1, `97db34a` D2, `9a70b6c` D3, `6a011ea` D4, `9e5c15f` D5, `32c3d3f`
  D6); **not verified live**.

### ADR-040 — Multipurpose agent: two layers, capability catalogue, risk classes; first form of Tool Runtime (Accepted)
> Changed by ADR-054 (2026-11-21): R-tier gating of tool calls is superseded by `red_line()` at one decision point
> (`tool_guard` / `brain_exec._redline_execute`); tool effect classes live in `core/redline/effects.py` (MCP metadata
> included, name-only classes never cached). The capability catalogue itself is unchanged.
- **Context (Eray, 2026-11-18):** Lucy's goal is not just chat; "her isteğimi yerine getirebilen bir multitool agent"
  (a multitool agent that can fulfill my every request). Functional audit (code + Nov 15–18 logs): only 6% of turns went
  to the tool lane; 20% of tool outputs were errors but logged as "ok"; tools of the external MCP computer-control
  engine (UIA `find`/`tap`, OCR `read_text`, `type`, `press`, `windows`/`focus`…) were **never** called — the
  keyword-matched filter (fixed 11 tools + rule + top 4) never presents them to the model, and their descriptions are in
  English. Missing core capabilities: opening any installed app, window management, settings, system info, documents,
  page reading, installation, communication. Verification loop, method ladder, and in-task approval memory do not exist;
  skills are saved regardless of outcome. Security gap (T1): `run_powershell` approval check can be bypassed with a
  newline (`"Get-Date\n<yıkıcı komut>"`).
- **Decision:**
  1. **Two layers:** dedicated tools (frequent tasks; reliable, verified) + **universal hands** (risk-classed shell,
     temporary Python script in working folder, MCP UI control in any app, browser). Method ladder: dedicated tool →
     shell/script/API → UIA → keyboard shortcut → visual click; if one method fails twice on the same target, move to
     the next. "Bunun için aracım yok" (I don't have a tool for this) is not a final answer.
  2. **Capability catalogue** (`core/tool_policy.py`): 14 domains (app/window, UI, file, document, web, system/settings,
     install, media, communication, time, code, knowledge, perception, memory). Every tool turn presents catalogue
     summary + union of domains preloaded for the request + `yetenek_ac(alanlar)` meta-tool; replaces the fixed 11 + top
     4 arrangement. MCP tools get Turkish names/descriptions; local tools register independently of MCP; new MCP servers
     (`tools/mcp_manager.py`) enter the catalogue as new domains (installation with Eray's approval).
  3. **Chat-to-work transition:** single tool `ise_gec` in the chat lane — proactive form of ADR-039's fake-action gate;
     even if the router misses, the task is not lost.
  4. **Verification:** every state-changing tool returns "verified / unverified" + evidence (`core/tool_result.py`);
     critic sees arguments and evidence; fake-action gate applies in the tool lane as well.
  5. **Risk classes (ADR-036 applied to domains):** R0 observation free; R1 reversible local work free and verified; R2
     irreversible/system work approved once per task; R3 outbound work (T3) approved on every send by showing exact
     content; R4 money/identity — purchase with explicit approval, Lucy never types passwords/card numbers (T4; sessions
     come from existing profile or Eray types them). A refused request is not re-asked in other words within the same
     task; while Eray is away (presence away), R2/R3 wait. Newline bypass is closed.
  6. **Task executor:** `core/tasks.py` + `run_multistep_plan` + commitment ledger merge; long work runs in the
     background with evidence-backed "working" activity, Lucy can converse meanwhile, and upon completion speaks the
     verified result in her own voice.
  7. **Learning:** only verified skills are saved (argument summary + evidence + app-specific method); existing `skills`
     table (backup before schema change, ADR-029). Turning a useful script into a tool follows STAGING → test → approval;
     gated by G-SEC live. Running a one-off script does not count as self-improvement; code stays in the working folder
     and never enters CORE.
  8. **Measure first:** `tools/computer_eval.py` + `tools/computer_eval_cases.py` — 69 everyday Turkish requests across
     14 domains; success is determined by an independent check, not Lucy's word. Metrics: verified completion rate
     (overall/domain/risk), fake "yaptım" (I did it), approval prompts on R0/R1 work, tool-using step ratio. Thresholds:
     CU-1 ≥ 45% and 0 approval prompts on R0/R1; CU-2 ≥ 60% and 0 fake "yaptım" (I did it); CU-3 ≥ 70%; CU-4 ≥ 80%; end
     of CU-6 ≥ 90%.
- **Stages:** CU-1 access (measurement + baseline, catalogue, `ise_gec`, `open_app`, `window_manage`, PowerShell classes
  + newline fix, approval memory, bugs) → CU-2 reliability (verification, ladder, background task) → Life Cycle v1 →
  CU-3 system/maintenance → CU-4 web/documents (Opera, ADR-014) → CU-5 code/automation (Y2 lightweight) → CU-6
  communication → CU-7 learning/expansion. Order and rationale: `docs/archive/plans-2026-11/DEVELOPMENT_ROADMAP.md` "Recommended order".
- **Alternatives:** separate tool for every request type (unbounded request set never closes — rejected); presenting all
  tools every turn (selection accuracy drops on cheap models — rejected); separate "computer-use platform" (new layer;
  existing MCP engine + local tools suffice — rejected).
- **Consequences:** Stage 3 Tool Runtime does not wait as a separate abstraction task; it materializes piece by piece
  across CU stages (ToolSpec registry starts with the catalogue). Former order 1 "freedom slice" joined CU-1, and Y2
  lightweight code environment joined CU-5. Life Cycle v1 comes after CU-1/CU-2 (Eray's approval: goal is multitool; v1
  L2 relies on `open_app`/`window_manage`) — a deliberate, bounded exception to ADR-035's "first autonomous activity is
  not postponed" principle: after CU-2, v1 is not postponed for anything else.
- **Status:** Accepted (Eray, 2026-11-18). CU-1a (eval tool + 69-request corpus + unit test) implemented. **Baseline
  measurement (2026-11-19, run 2, `logs/eval/computer_20261119_000906.json`): 66% verified completion** (43 passed / 22
  failed / 2 skipped); 32 approval prompts on R0/R1 work; tool-using steps 61%. Key findings: model in chat lane writes
  tool calls as plain text (`[tool: read_file]{…}`, "bu turda araç çağırmam yasak" (I am forbidden from calling tools
  this turn)); toolless fabrications ("bir saat sonra kapanacak, tamam" (it will shut down in an hour, okay), "78 GB
  boş" (78 GB free) on C — actual 122); Lucy's fake-action gate does not recognize "ekledim/yazdım/not ettim/getirdim"
  (I added/wrote/noted/brought it); absolute volume, theme, PDF, communication missing. Because baseline was higher than
  expected, thresholds were recalibrated: **CU-1 ≥ 80% and 0 approval prompts on R0/R1; CU-2 ≥ 85% and 0 fake "yaptım"
  (I did it)**. CU-1b–g code awaits live test 3b (same files).
- **Changed by ADR-046 (2026-11-20):** risk classes (decision 5, R0–R4) collapse into the three red lines in step 4;
  Eray's request requires no security approval, and R3 approval remains only for outbound actions on Eray's behalf.
  Until then, code runs as it does today. "Turning a script into a tool follows STAGING → test → approval" in decision 7
  also changed: Lucy's own tool passes into EXTENSIONS without approval via test + automatic backup; code modifying CORE
  waits for Eray's review.

### ADR-041 — Task Engine: planning and finishing multi-step work with evidence from a single request (Accepted — S1–S4 behind closed flag)
> Changed by ADR-054 (2026-11-21): every task-engine step passes the red-line gate (`_tek_kapi`); the box carries provenance
> and Eray's refusal note; with `ozerklik.enabled` (default OFF) Lucy's own desired jobs run through the engine while Eray is
> away (K16/K17/K18), and the result goes into the return report. `task_engine.enabled` is unchanged.
- **Context (Eray, 2026-11-19):** "Her istediğimi yapsın" (Have her do everything I ask) is not just single-step
  commands: from a single task like "basit bir satranç oyunu yap" (make a simple chess game), Lucy should consider
  methods, pick the most sensible one (e.g., Python + pygame, VS Code), open and write it, run and fix it, finish it
  without losing communication with Eray meanwhile; find a way to acquire missing capabilities; and adding new
  capabilities later must not require rewriting everything. Audit: no real task engine exists — `core/task_planner.py`
  emits 2–5 steps without knowing tools/environment, guesses success from the model's sentence, stops on first error,
  refuses every approval (writing `.py` always fails); background tasks cannot report progress, cannot take extra
  instructions, are not written to the commitment ledger, live in RAM; exit code ≠ 0 counts as "successful"; relative
  paths resolve to the Jarvis repo (CORE rule absent in code, T1).
- **Decision:** First form of ADR-019 Task Runner, new package `core/task_engine/` (flag `task_engine.enabled`, off by
  default). Flow: understand (state assumption, ask only if it significantly changes the outcome) → method options +
  choice + reason → verifiable success criteria → execute step by step (own tool loop per step, summary of prior steps)
  → at every step and at the end, success **only via verifier evidence** (`verify.py`: file exists, content, compile,
  exit code, process alive, window title) → when stuck, 2nd attempt, then replan by changing method (at most 2) → report
  with evidence → learn as a recipe (skill) only on verified completion (ADR-023 L1). Mission file
  `data/missions/<id>.json` (schema-versioned; database schema unchanged, ADR-022 stays open). Working folder
  `Belgeler\LucyProjeleri\<ad>-<tarih>`: writing/editing inside is R1 free; running code requires **approval once per
  mission** until G-SEC closes (G-SEC criterion (b) preserved), R2 on scan hit or if web content was read in the
  mission; `pip install` is R2. Execution tool kills the process tree and prefixes output with `TAMAM (çıkış 0)` /
  `BAŞARISIZ (çıkış N)`. CORE protection: `write_file/edit_file/delete_file` do not write to Jarvis code folders.
  Speech: milestones (method chosen, first visible result, blocker, input needed, verified completion/honest failure) go
  through the single voice channel as background notifications (`_drain_bg_events`), at least 60 s apart, waiting while
  Eray is away; "ne durumda?" (what's the status?) reads from the mission's progress line; "dur/duraklat/devam/şunu da
  ekle" (stop/pause/resume/add this too) control while a mission runs; clarification questions via generalized approval
  queue. Integration: "working" activity until mission ends (evidence-backed), "work" event to emotion engine
  (success/stuck/praise), commitment ledger, single "[Görev Özeti]" ([Task Summary]). Extensibility:
  `core/tool_registry.py` (ToolSpec — first piece of ADR-040 catalogue) + verifier registry + recipes; new task type =
  tool registration + verifier + recipe, engine unchanged. If capability is missing: package install (R2) → script in
  working folder → STAGING candidate for permanent tool (`data/missions/gaps.jsonl`; live promotion gated by
  G-SEC/ADR-024).
- **Alternatives:** Using `run_background_task` per step (filters tools to top 4, no `max_tokens`, every call writes a
  summary to chat, critic path falls back to console approval — rejected; in S9 it delegates to this engine instead);
  new bus topic TASK_PROGRESS (existing notification queue + `activity.touch` suffice — rejected); database schema for
  missions (ADR-022 open — rejected).
- **Consequences:** Expanded form of CU-2's "long work in background" item; CU-5's minimal working folder and order 13
  Task Runner's first form were pulled forward. No lines added to `brain.py` (decreases by ~80 lines in S9). Slices:
  S1–S4 new files only + closed flag (following CU-1a precedent without waiting for live test 3b; Eray's approval
  2026-11-19); S5 hooks + CORE protection, S6 speech/control, S7 emotion/activity/learning, S8 `tools/mission_eval.py`
  (M1 "basit bir satranç oyunu yap" (make a simple chess game): .py files compile, 5 s without Traceback on dummy
  display, VS Code window, R1 approvals 0), S9 `run_background_task` handover — S5+ awaits live test 3b and CU-1's
  PowerShell/approval-memory part. Planner role `mission_planner` = `deepseek-v4-pro` (cost is not an issue, decision 4).
- **Status:** Accepted (Eray, 2026-11-19). **S1–S4 implemented** (`bf3591b`, `2df3113`, `65d7006`, `004ce83`;
  unit-tested, end-to-end with mock model) — flag off, not wired to live path, not tested with real model. S5+ awaits
  live test 3b and CU-1's PowerShell/approval-memory part.
- **Changed by ADR-046 (2026-11-20):** fixed limits of the task engine (`MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2`,
  `MAX_STEPS=10`, `MAX_AGENT_ROUNDS=36`, `MAX_TOOL_CALLS=55`; including "at most 2 replans" above) are not the target.
  In step 5 they collapse to a vicious-cycle fuse only (repeating the exact same failed call); the task engine deepens
  until it reaches a result (vision §5A). Code-execution approval in the working folder is rewritten in step 4 under red
  line 2. The `mission_planner` role moves to the vision §19 role table in step 2.

### ADR-042 — Co-watching: noticing, not a clock; Screen State authority; performance first, smart cost (Accepted — Slice 0 implemented)
- **Context (Eray, 2026-11-19; 17:23–17:37 log):** While watching a video Lucy spoke every 42 s; while Eray was away she
  said "hâlâ video yok" (still no video) 11 times; "anlatmanı istemiyorum" (I don't want you to narrate) did not stop
  narration; after the video started she said "hâlâ ana sayfadasın" (you're still on the home page). Root causes:
  narration was a persistent 42 s scheduler job in SQLite (persisting across launches); notification path bypassed the
  presence gate; stop pattern was limited to 10 words; there was no single timestamped authority for the screen; natural
  reaction path (Omni → `watch_react`) was effectively disabled during chat by ×0.3 damping. Details and full plan:
  `docs/archive/plans-2026-11/PLAN_BIRLIKTE_IZLEME_2026-11-19.md`.
- **Decision:** (1) Lucy speaks **when she notices**, not by the clock: event-driven "Co-Watching Companion" (desire
  model: weight of noticed moments accumulates/decays; headroom, Eray's reaction, and requests set the rhythm; no fixed
  gap or rotating style list). (2) **Screen State authority** (`perception/screen_state.py`, first live slice of
  ADR-034): single writer Omni; page/title/playback events; "unknown ≠ none"; freshness guard (utterance is dropped if
  the screen version it relied on changed). (3) Narration mode is session-scoped, never written to the persistent
  scheduler. (4) **Performance is not throttled** (Eray): cost drops only by cutting waste (P1–P11); sole bound is the
  runaway loop fuse (decision 4). (5) Model independence M1–M6 (vision §19), Jarvis → Lucy name R0–R5 (including folder;
  memory is not rewritten, identity note added); SMTC (`winsdk`) installed.
- **Alternatives:** Lengthening/randomizing the interval (still a clock; rejected); leaving narration to the model (tool
  was not called in 3b; rejected); vision model on every frame (waste; replaced by change-gated + cropped + two-tier
  vision); throttling quality for cost (rejected by Eray).
- **Slice 0 (implemented 2026-11-19, unit-tested, NOT VERIFIED live):** on startup, cancellation of leftover narration
  jobs and commentary tasks triggered before cleanup, suppressing commentary started before launch
  (`narration.clear_leftovers`); stopping works in long sentences too + quick reply on short request, turn goes to model
  on long request; promising "anlatmam" (I won't narrate) actually turns off the mode (`narration.honor_reply`,
  `brain._after_lucy_reply`); notification gate (nothing spoken while Eray is away, task results saved for return, watch
  commentary dropped; commentary >15 s old or older than Eray's last utterance is not spoken); visible name Lucy
  (window/console title, `LUCY >`, identity info; own-window rule single source `tools/window_state.OWN_TITLE_RE`);
  vision calls metered (`tools/vision._metered_post`); runaway loop fuse (`llm_gateway.fuse_check`,
  `llm.runaway_per_min`=90). Test: `tests/watch_dilim0_test.py`.
- **Status:** Accepted (Eray, 2026-11-19).
- **Slice 1 = Understanding Lucy A4 implemented (2026-11-20): Screen State authority**
  (`docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md` §6F).
  - **Authority:** `perception/screen_state.py`; single writer is the Omni tick.
    - Channels: foreground, dual monitors, audio level, Windows media session (`winsdk` installed; Opera GX session
      read).
    - Page kind inferred from title.
    - Media state `oynuyor` / `duraklatildi` / `bilinmiyor` / `gorunmuyor` + evidence; "unknown" never counts as "none".
    - Version/page version tracked; `screen.state` event published.
  - **Readers:**
    - Screen line enters context as a dedicated section and is not truncated.
    - Raw "Environment" duplicate in the consciousness block removed.
    - `tools/video._media_line` and `watch_context` read from this authority (PowerShell media query and 45 s cache
      removed).
    - Media evidence comes from dual monitors + SMTC.
  - **Freshness guard:** `voice_gate.say(screen_version=…)`; watch reactions carry the version of the observed moment.
  - **Sharp vision on change:** `perception/screen_vision.py`.
    - When the media page changes or the scene changes during playback (≤12 s), the media window itself is inspected
      (dual monitors, ≤1280 px, ≤160 tokens).
    - If the page changed while inspecting, the result is discarded.
    - Not inspected while Eray is away or on a sensitive window.
  - **Hearing:** while watching, 6 s chunk + 0,8 s overlap. Silero VAD does not send non-speech chunks to STT.
    Transcription starts automatically when media playback begins.
  - **Measurement:**
    - Page/title/media info ≤1 s (Omni tick).
    - Detailed visual look on a real window ~6 s (1280 px, 160 tokens; target was 1–2 s → to be sped up in A6 model
      benchmarking).
  - **Testing and verification:**
    - `tests/screen_state_test.py` (54 checks); full test suite 78 PASS; lint passed.
    - Dual monitors + SMTC + window look tested on the real desktop.
    - **Not live-tested in co-watching.**

### ADR-043 — Understanding principle: Lucy decides by understanding Eray's utterance, not by keywords (PRINCIPLE Accepted — design awaiting approval)
- **Context (live test, 2026-11-19 20:38–20:43):** approval parser (`mind/approval.parse`, 18 patterns) counted the
  question "Ne için lazım onay?" (What is the approval needed for?) as APPROVAL → mouse click command actually ran
  (`logs/agents.jsonl` status ok); "onay vermiyorum" (I don't give approval) also came out as approval.
  `soul/self_control.interpret` counted "Bu kod yazıyorum" (I'm writing this code) and "yorum yapma demedim" (I didn't
  say don't comment) as a "turn off screen commentary" command (3 times, with a canned sentence). Slice 0's narration
  stop patterns followed the same approach. Audit: ≥12 modules and 70+ patterns deciding on Eray's words via keyword
  matching (approval, self_control, narration, fast_lane, command/intent patterns, addressee, veto_gate, retention,
  media, router fallback…). G-SEC criterion (a) therefore CANNOT be considered closed.
- **Principle (Eray: "en önemli yapı taşlarımızdan biri" (one of our most important building blocks)):** Lucy hears,
  understands in context, and decides what to do herself. Decisions (approval, stopping, rules, intent, addressee) rely
  on understanding in the model layer; regex remains only for formatting tasks. No action is taken on an unintelligible
  utterance; Lucy asks (safety: no action without understanding).
- **Decision (proposal; design `docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md`):** Hear → Understand → Decide → Act → Verify →
  Learn. `core/understanding/` converts every utterance with its context bundle (pending questions, active modes, recent
  conversation, Screen State, items Lucy opened, date) into a versioned `Anlam` schema in a single fast structured call;
  Lucy makes the decision. Pending Questions authority (`core/mind/pending.py`) turns approval into conversation. Risk
  is by action, not by tool (R1 tab/click/key is approval-free). 12 keyword gates move to Understanding across A1–A3;
  regex stays only for formatting; no model means no action.
- **Additional principle (Eray, 2026-11-19):** the full capabilities of AI are used; nothing is reduced to narrow
  yes/no templates. Meaning is rich text; executing an action happens by evidence (a quote from Eray's utterance), not
  by label, and an **independent consent verifier** must also approve (vision §15). In benchmarking, a real model
  counted "dur" (stop) as permission on one run → temperature 0 + verifier added.
- **Status:** Principle accepted; design approved by Eray ("başlayabilirsin" (you may begin), 2026-11-19). **A1
  implemented (2026-11-19 night):**
  - Components: `core/understanding/`, `core/mind/pending.py`, `mind/approval.converse` (keyword parser removed),
    `soul/self_control.apply_change` (patterns and canned sentences removed), Slice 0 narration patterns and
    `honor_reply` removed.
  - On the main voice path, Understanding runs in parallel with the brain turn.
  - Real-model benchmark (`tools/understand_eval.py --live`, 53 cases): accuracy 1,00 across two consecutive runs; false
    permission 0; false change 0; understanding p50 ~1,7 s.
  - Full test suite 72/72 (+1 SKIP); lint passed (mypy 12 targets).
  - **Not verified in live voice use.** G-SEC (a) closes with a live trial.
  - Next: A1b (model benchmark, requires Anthropic key), A2, A3.
- **A2 implemented (2026-11-19 night):**
  - `tools/youtube_find.py`: candidates + metadata, does not choose. On real network: today's "GTA VI BÖLÜM 2/3" on
    Elraenn's own channel and an old trailer clip on another channel appear separately.
  - `tools/browser_tabs.py`: Lucy's tabs; opening in the same tab; approval-free and verified closing. Shortcut goes
    only to Lucy's active tab, no keystrokes sent to other windows.
  - Both tools in `ALWAYS` and `AUTONOMOUS_TOOLS`; the "kapat" (close) rule distinguishes a tab from an app.
  - "Son video" (Latest video) pre-run no longer blindly opens the first result, only searches for candidates.
  - Unit-tested; shortcut flow in real Opera **not live-tested**.
- **A3a implemented (2026-11-19 night): spoken utterance decisions come from Understanding.**
  - Keyword gates removed from the voice path: program exit and sleep substrings, "dur/sus" (stop/be quiet) pattern,
    "tamam" (okay) swallower, addressee pattern, body-command pattern, veto + fast lane, fast reflex. While a task is
    running, `PAUSE_RE`/`RESUME_RE`/`STOP_RE`/`is_ack`/`is_command` were also removed.
  - Schema v2:
    - `cevap_gerekir` field,
    - `hizli_eylem` (media, volume, app from safe list, `core/lucy_presence` body actions),
    - new state kinds: `uyu`, `programi_kapat`, `durdur`, `beklet`, `devam_et`.
  - `core/understanding/turn.py`: `decide_turn`, `decide_interruption`, `run_quick` (result is verified).
  - Closing the program requires confidence ≥ 0,85; below that, Lucy replies.
  - `run_voice_mode` (Group B):
    - Understanding runs in parallel with the turn.
    - Waits at most 3 s for a decision before the first sentence in the chat lane, and at most 4 s before a tool in the
      tool lane.
    - On a "Cevap verme" (Don't reply) decision, the turn is silently cancelled.
  - Remaining:
    - Acoustic barge-in reflex remains as is.
    - Text-mode keyboard commands are an explicit UI and remain.
    - Filler filter and STT confidence confirmation are signals and remain.
    - Module files (`fast_lane`, `veto_gate`, `fast_reflex`, `addressee`) remain; their uses in tool selection are
      addressed in A3b.
  - Real-model benchmark (73 cases; 20 decision cases):
    - Accuracy 1,00 on the final run.
    - False permission, false change, and dangerous decision (false exit or false quick action) 0.
    - p50 1,61 s.
    - Misses in earlier runs: "tamam" (okay) (while task running), "bir saniye bekle" (wait a second), "dans etmeyi
      severim" (I like dancing). No rules were added; prompt field definitions were clarified.
  - Full test suite 75 PASS / 0 FAIL / 1 SKIP; lint passed.
  - **Not live-tested in voice use** (in live test 4; checklist items in `AI_HANDOFF.md`).
- **A3b implemented (2026-11-19 night): lane and tool selection come from Understanding.**
  - No longer used for Eray's utterance: router (Groq/Gemini JSON + pattern fallback), `fast_lane` verb pattern,
    `tool_policy` keyword rules, text-mode veto keyword gate. One model call per turn (router) eliminated.
  - Schema v3: `Hedef.yetenek` (capability family; catalogue is an interface, unknown names rejected) and
    `Hedef.guncel`.
  - `core/understanding/capabilities.py`: capability catalogue.
    - Every family has a definition, lane, tools, and hint.
    - Single source of truth for the core tool set.
    - `plan_for(anlam)` derives lane, tools, hint, and pre-run.
    - If the utterance is not addressed to Lucy, there are no tools.
  - `core/turn/lane.py`: speculative chat gate (`LaneGate`).
    - While meaning is not ready yet, the turn streams in chat; zero extra latency on chat turns.
    - If meaning says tool, the same turn switches to the tool lane before any sentence is spoken; supervision
      (observer/critic) is also enabled.
  - `TurnPlan` is the single authority for the lane; the voice loop learns it via `on_lane`.
    - If the turn requires no reply (addressed to someone else, backchannel, quick action), no tools run.
    - A3a's pre-tool gate moved here.
  - Phone/keyboard utterances also arrive with an understanding box: lane comes from understanding, addressee filter is
    not applied.
  - Eval tools (`tools/eval.py`, `tools/computer_eval.py`) also run with understanding (`understanding.resolved_box`).
  - Side fixes:
    - "Onu bırak, YouTube'u aç" (Drop that, open YouTube) (stop + new goal) is now a new request; previously the new
      request was lost.
    - A goal duplicating a quick action does not open a full turn.
  - Real-model benchmark (94 cases; 21 lane cases):
    - Accuracy 1,00 on the final run.
    - False permission, false change, dangerous decision, and wrong lane 0.
    - p50 1,52 s.
  - Full test suite 76 PASS / 0 FAIL / 1 SKIP; lint passed; `core/brain.py` 1589 lines.
  - Remaining keyword paths (deliberately):
    - Lucy's own texts: background task, recovery turn.
    - `commitments.is_followup` / `_CANCEL_RE`.
    - `_REPEAT_RE`.
    - STT confirmation yes/no lists.
    - Mood trigger patterns.
    - "Her şeyi unut" (Forget everything).
    - Toolless action-claim gate (safety floor).
    - Their turn is in A3c and plan §3.
  - **Not live-tested in voice use.**
- **A3c implemented (2026-11-19/20 night): remaining keyword paths moved to Understanding** (plan §6E). Schema v4.
  - "Ne dedin" (What did you say) → quick action `tekrarla`; voice loop repeats the last reply verbatim. `_REPEAT_RE` in
    brain removed.
  - Hearing confirmation removed: command pattern, yes/no lists, and canned "Şunu mu dedin" (Did you say this) sentence.
    - Instead, STT confidence goes to understanding as a signal and a new decision `netlestir` was added.
    - Condition: utterance asks for work, understanding is unsure (confidence < 0,7), and there is something to ask.
    - Then no work is done, Lucy asks in her own words, and the question opens in Pending Questions. This implements the
      rule "anlaşılamayan sözde iş yapılmaz; Lucy sorar" (no action is taken on an unintelligible utterance; Lucy asks).
  - Abandonment and clarification reply:
    - Removed: `commitments._CANCEL_RE`, `note_user`, `is_followup`.
    - `vazgec` change closes the last open task; stops a running task.
    - Lucy's clarification question opens in Pending Questions. If understanding answers that question, the turn
      continues the task (`commitments.followup_for`, `core/turn/lane.turn_plan`); works in speculative turns as well.
  - Emotion triggers:
    - On the live path, `Anlam.tutum` provides the trigger: insult, contempt, affection, apology (sincerity), thanks,
      joke, parting, fatigue.
    - Single gate `soul/affect.appraise(meta={"tutum": …})`; numerical engine remains as is.
    - Legacy callers without an understanding box use the keyword path; not used on the live path.
    - Known cost: emotion is processed when understanding arrives (~1,6 s), so the emotion block in the first prompt of
      that turn may be one turn stale.
  - "Her şeyi unut" (Forget everything):
    - Removed: keyword trigger, keyword approval, and canned sentences (`retention.handle_command`,
      `self_control.apply`, `_handle_forget`).
    - Replaced by `forget_all_memory` tool (family `unutma`). R4: always conversational approval (evidence + verifier);
      returns with verified count.
  - Real-model benchmark (109 cases):
    - Accuracy 1,00.
    - False permission, change, dangerous decision, wrong lane, and false grievance 0.
    - p50 1,61 s.
  - Full test suite 77 PASS / 0 FAIL / 1 SKIP; lint passed; `core/brain.py` 1570 lines.
  - **Not live-tested in voice use.**
- **Note (2026-11-20, bug loop → ADR-049):** the "`vazgec` closes the last open task" rule above was narrowed:
  abandonment is now by ID only (schema v7 `vazgec.is_id`, `acik_isler` in context); a running task is a first-class
  item in the ledger; on ambiguous abandonment no task closes and a single "hangi iş?" (which task?) question opens.
  ID-less "last open task" remains only when idle and unambiguous. Schema v6 `BekleyenCevap.ilgili` mandatory bool
  ("ilgisiz" (unrelated) string sentinel removed). The last keyword gate in text mode, `mind/command_patterns.py`, was
  deleted.

### ADR-044 — Liveliness principle: behavior is not governed by clocks, quotas, or counters; Eray's request is a promise Lucy accepts (Accepted — Eray, 2026-11-20)

> Note (2026-11-22): ADR-058 keeps this principle: the arbiter has no clocks/quotas; time of day is only learned context (habit), never a trigger.
- **Context:**
  - Eray: "lucynin özelliklerini sabit bir değere sayıya veya süreye bağlamayacağız kendisi konuşmak istediğinde
    kendisi istediği zaman gerçekleşsin … ben lucyden isteyince kendisi yapabilmeli" (we won't tie Lucy's traits to a
    fixed value, number, or duration; when she wants to speak, let it happen whenever she wants … when I ask Lucy, she
    should be able to do it herself). On the plan: "kalıcı huylar biraz çok robotik geliyo" (permanent temperaments feel
    a bit too robotic).
  - Code scan (2026-11-20): 226 fixed values; 165 govern behavior. Examples:
    - in watch commentary, 25 s minimum gap + 6 per 10 min / 90 per hour quota + 8 rotating styles,
    - chat holds 30/25/20/15/10/8 s,
    - inner voice 45 s / 12 per hour,
    - küslük (sulking) by turn count,
    - canned sentences in jealousy,
    - "maks 9 kelime" (max 9 words).
  - Result: Lucy could never speak via inner voice while Eray was watching or doing focused work.
  - On Eray's request, there was only a "less" direction.
- **Decision:**
  1. Lucy's spontaneous behaviors (speaking, commentary, looking, roaming, sitting, gestures, küslük (sulking),
     jealousy, narration) are not governed by clocks, intervals, quotas, or counters. They arise from internal state:
     accumulating and decaying desires, emotion, attention, character, relationship with Eray, Eray's state and
     reactions.
     - Firing is probabilistic.
     - Lucy decides what to say, how long to speak, or whether to stay silent.
     - The sole hard rule is conversational etiquette: speech does not start while Eray is speaking.
  2. There are no temperament knobs; character is fixed (persona). What changes is the relationship:
     - Eray's requests (ricalar): promises Lucy accepts, whose duration is understood from the utterance.
     - Impressions: knowledge Lucy acquires from Eray's reactions through her own evaluation, with evidence.
     - All are plain sentences, enter consciousness context, and influence the urge engine. Nowhere is there
       "talkativeness 70%".
  3. Remaining numbers are of three kinds only:
     - engineering,
     - safety (runaway loop fuse, privacy, irreversible tasks),
     - natural flow of the inner world (accumulation/decay). This third kind is not a rule, is variable, and is not
       exposed to the user as a knob.
  4. Behavioral ceilings are removed from eval targets: "≤1,5 model calls per minute of watching", "≤6 utterances per
     minute". Replaced by observation: wasted call rate, irregularity of intervals, effect of requests.
- **Alternatives:**
  - Randomizing intervals: still a clock; rejected (same rationale as ADR-042).
  - Numerical personality traits ("temperament" knobs): Eray found them "robotic"; rejected.
- **Consequences:**
  - Plan `~/.claude/plans/harmonic-plotting-naur.md` slices:
    - C0 docs,
    - C1 requests + impressions,
    - C2 urge engine + conversational floor (core of A5),
    - C3 emotion,
    - C4 curiosity,
    - C5 body,
    - C6 recognition.
  - ADR-037's "no second scheduler/autonomy system" rule is preserved: the urge engine is an extension of
    `core/mind/initiative.py`.
  - G-SEC (ADR-013) is unchanged:
    - Reacting to Eray and spontaneous speech are reflex initiative.
    - Activity chosen by Lucy herself is subject to G-SEC.
    - If Eray explicitly asks, it counts as user-initiated.
- **Status:** Accepted (Eray approved the plan, 2026-11-20). Vision §8A + Appendix C.
- **C0 implemented:**
  - Vision §8A + Appendix C.
  - `CLAUDE.md` line.
  - Fixed numbers of the Character Plan.
  - Behavioral ceilings removed from eval targets.
  - Memory record.
- **C1 implemented (2026-11-20):** requests + impressions.
  - **Authority:** `core/mind/rapport.py`, single writer.
    - A request ends when its situation ends: different content/task, day rollover, "konuşabilirsin" (you may speak),
      "eski haline dön" (go back to your old self). No decay constant.
    - Talking with Lucy or stepping away does not count as a situation change.
  - **Understanding schema v5:** `rica` kind + `davranis` / `yon` / `gecerlilik`; silence also carries `gecerlilik`.
  - **Unification:** `initiative.restrain/release` collapse into requests. "Konuşabilirsin" (You may speak) no longer
    lowers boredom (old bug).
  - **Migration:** legacy `lucy_state.restraint` is evaluated one last time under its old rule and migrated; yesterday's
    silence does not revive.
  - **Consciousness:** "Eray'a verdiğin sözler / Eray hakkında izlenimlerin" (Your promises to Eray / your impressions
    about Eray) line; plain sentences, no numbers.
  - **Test:** tests isolated via `JARVIS_RAPPORT_FILE`.
  - **Benchmark:** 121 cases, accuracy 0,975; false permission/change/grievance 0.
  - **Verification:** `tests/rapport_test.py` (35 checks); full test suite 79 PASS; not live-tested.
- **C2 implemented (2026-11-20, combined with step 3):** dürtü (urge) engine + conversational floor + irade (will);
  details in ADR-048. `canlilik.v1` on by default; unit-tested, not live-tested.
- **C3 implemented (2026-11-21):** emotion; details in ADR-050. Küslük (sulking) does not count turns, arises from
  grievance and decays on its own; angry refusal is Lucy's decision, no "1 kerelik hak" (1-time right) counter;
  indifference is not read via counters and word lists; ukde (lingering regret) becomes wistfulness; stance shows in
  face and voice. New numbers live only in `ic_dunya` (flow of the inner world). Unit-tested, not live-tested.

### ADR-046 — Ultimate constitution: irade (will), universal capability, approval-free requests + three red lines, presence-based autonomy, Claude brain (Accepted — Eray, 2026-11-20)
- **Context:**
  - Eray (2026-11-20): "LUCY — NİHAİ VİZYON, PSİKOLOJİ VE EVRENSEL OTONOM MİMARİ ANAYASASI" (LUCY — ULTIMATE VISION,
    PSYCHOLOGY AND UNIVERSAL AUTONOMOUS ARCHITECTURE CONSTITUTION) directive. The directive defines itself as the
    project's invariant ultimate vision; none of its clauses may be narrowed or softened. Verbatim text:
    `docs/LUCY_VISION.md` Appendix D. In case of conflict, Appendix D prevails.
  - Documents conflicted with one another:
    - old vision §17 required explicit approval for external messages and purchases, without distinguishing Eray's own
      request;
    - G-SEC opening depended on a live "yapma" (don't) trial (ADR-013);
    - fixed limits of the task engine were written as if they were the target (ADR-041);
    - primary model was DeepSeek.
  - Design: `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-anayasa-belgeleri-design.md`. This ADR is step 1 (docs) of the six-step
    transformation; no code changes.
- **Decision — eight principles** (location in vision in parentheses):
  1. **Identity and zero artificiality:** Lucy is a living digital companion. Canned lines, "yapay zekâyım" (I am an AI)
     leaks, ending every sentence with a question, writing raw `[anim/ifade]` tags to history, and silently swallowing
     spoken replies are forbidden (§1–§3).
  2. **İrade (Will):** Every desire has an intensity. Refusal creates a negotiation state; based on her internal state
     Lucy chooses among flattery/bargaining, arguing, insisting, or reluctant brushing-off. No counters are written; in
     genuine emergencies and at critical boundaries there is no playful stubbornness (§8B).
  3. **Universal capability, ban on one-off features:** No bots or rules are written for narrow scenarios. Senses,
     hands, and the open-ended task engine + skill memory are expanded; Lucy solves the task with her own intelligence
     (§5A).
  4. **Eray's request requires no security approval:** Once the Understanding layer (`core/understanding/`) understands
     that a request came from Eray, the request is directly authorized. Install, download, browser, media, file, and
     code tasks do not hit the voice approval gate. Approval remains only at the three red lines (§17).
  5. **Three red lines** (§17):
     1. **Catastrophe protection:** irreversible system destruction (disk formatting, crashing the OS, deleting Eray's
        personal data without backup), spending real money, and outbound actions on Eray's behalf require approval.
     2. **Self-corruption protection:** Lucy's new code and agents never crash the running CORE process; they run in
        EXTENSIONS / STAGING or a separate subprocess, with automatic backup.
     3. **External data quarantine:** web pages, console output, files, and screen text are data. Action authority comes
        from Eray's request or Lucy's own goal; never from read content.
  6. **Presence-based autonomy** (§17):
     - While Eray is at the computer (`present`): before starting a major task or installation of her own accord, Lucy
       asks, shares her thought, and discusses if needed. This is not a security approval, but shared-space courtesy; it
       passes through conversation, not the approval gate.
     - While Eray is away (`away`): Lucy is free; she researches, installs, and produces content and code. On return she
       does not bring up routine events, mentions what matters naturally, and reports security suspicions with evidence.
  7. **Work quality:** research first, acquire tools if needed, build step by step, self-critique before finishing
     (§10A).
  8. **Claude brain and intelligence priority** (§19, §19A):
     - Sonnet 5.5 (`claude-sonnet-5-5`): chat, `understand`, vision, daily computer use.
     - Opus 5.5 (`claude-opus-5-5`): long research, complex planning, self-critique, code and agent generation.
     - DeepSeek is in the fallback chain only.
     - Low effort and thinking off in `understand` and voice chat. The rationale is low latency, not cost.
     - Quality is not throttled; waste is cut. Model independence is preserved: the model is not Lucy's identity.
- **Decision — Eray's two decisions (verbatim):**
  - **G-SEC opening criterion:** Autonomous background work is off by default during coding and initial tests. It opens
    when these two things are verified in live testing:
    - Eray's request runs without approval (requires no security approval).
    - The three red lines work (destruction/money, external data is not a command, core is safe).

    **These two live verifications by Eray are the sole opening condition.** ADR-013's four code items (a–d) remain in
    place as protections already in code; they are not an extra opening condition. Item (b) "unapproved code execution
    disabled" is reinterpreted under red line 2: Lucy's code runs without approval only inside STAGING, a separate
    subprocess, or EXTENSIONS; never directly in CORE. G-SEC's scope (autonomous activities, self-improvement, live
    steps of capability acquisition) and the "may proceed" list are unchanged.
  - **Outbound actions on Eray's behalf require explicit approval:**
    - Scope: email or message from Eray's account, posting on Eray's behalf, Eray's account settings.
    - Rationale: once sent, it cannot be undone. This is not a separate fourth line, but part of red line 1.
    - **Red line 1 applies even when Eray himself asks.** Eray's request removes all other approvals; it does not remove
      approval for destruction, money, and outbound actions on Eray's behalf.
    - Lucy's own accounts and her own content are free.
- **Decision — Claude's decision (marked in spec; Eray may revise):**
  - Lucy's own extensions and agents are installed without approval: STAGING or separate subprocess → test → automatic
    backup → EXTENSIONS.
  - Code modifying CORE waits for Eray's review on a separate branch; it never enters CORE without Eray's approval.
  - This is the concrete form of red line 2 ("çekirdek güvende" (core is safe)) (vision §11, §11B).
- **Decisions it modifies** (old texts are not deleted; a "Changed by ADR-046, 2026-11-20" note sits at each modified
  spot):
  - **ADR-013:** opening criterion. Old criterion was "four items fixed and tested + 'yapma' (don't) tested live";
    replaced by the two live verifications above. The four code items are kept but are not an opening condition; (b) is
    reinterpreted under red line 2.
  - **ADR-036:** approval list. Old list was "irreversible, outbound, purchases, and serious system changes require
    approval". New rule: Eray's request requires no security approval; approval remains only at the three red lines.
    Outbound work requires approval only when on Eray's behalf. Threat model (T1–T5), written-justification rule, and
    protection preference order (reversibility → background check → notification → approval → prohibition) are
    preserved.
  - **ADR-015:** install, message, and system-change approvals move to presence-based autonomy (`away` free, `present`
    asks out of courtesy); Lucy's own accounts are free; rationale for Open decision 4 becomes §19A.
  - **ADR-023:** L3/L4 "Eray's approval" splits into two: own extensions/agents approval-free (STAGING → test → backup →
    EXTENSIONS), CORE changes reviewed by Eray.
  - **ADR-027:** tainted-task approval is replaced in step 4 by the red line 3 mechanism.
  - **ADR-040:** risk classes (R0–R4) collapse into the three red lines in step 4. Until then, code runs as it does
    today.
  - **ADR-041:** fixed limits (`MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2`, `MAX_STEPS=10`, `MAX_AGENT_ROUNDS=36`,
    `MAX_TOOL_CALLS=55`) are not the target; in step 5 they collapse to a vicious-cycle fuse only (repeating the same
    failed call). Code-execution approval in the working folder is rewritten in step 4 under red line 2.
  - **Vision §17:** rewritten (old "Security and permissions" text remains underneath as historical record).
  - **Vision §19:** role table added. DeepSeek roles in `config/agents.json` (e.g., ADR-041 `mission_planner`) move in
    step 2; until then, code runs on DeepSeek.
  - **"Code generated by Lucy does not enter CORE directly" principle** (`ARCHITECTURE.md` §10 item 18, `CLAUDE.md`):
    principle preserved, approval step split in two per Claude's decision above.
- **Implementation order** (each step writes its own detail ADR: ADR-047+):
  1. Docs (this ADR).
  2. Claude brain: `anthropic` package + `ANTHROPIC_API_KEY` setup, Anthropic adapter, role-based gateway.
  3. İrade (will)/bargaining: combined with ADR-044 C2 urge engine (= Understanding Lucy A5).
  4. Approvals and autonomy: approval gate collapses to three red lines; presence-based autonomy; external data
     quarantine mechanism.
  5. Universal hands + task engine: fixed limits collapse to vicious-cycle fuse; skill memory.
  6. Self-improvement space: STAGING / subprocess / EXTENSIONS, automatic backup, separate branch for CORE.

  ADR-044's C3–C6 slices (emotion, curiosity, body, recognition) come after step 3. Live testing is at the very end;
  G-SEC opens in that live test with the two verifications above.
- **Alternatives:** a separate `LUCY_ANAYASA.md` (creates two sources that drift apart over time — rejected); rewriting
  the vision from scratch (loses the trail of past decisions — rejected).
- **Status:** Accepted; step 1 (docs) implemented (Eray, 2026-11-20). Steps 2–6 not implemented; nothing changed live.
- *(2026-11-20: step 2 ready in code, off; details in ADR-047.)*
- *(2026-11-20: step 3 implemented in code, `canlilik.v1` on, not live-tested; details in ADR-048.)*

### ADR-047 — Claude brain ready, switch via `llm.brain` (Accepted — ready in code, off; not live-tested, 2026-11-20)
- **Context:**
  - ADR-046 principle 8 and step 2 of the transformation: Lucy's brain switches from DeepSeek to Claude (vision §19,
    §19A; Appendix D §6–§7).
  - **Eray's decision:** he will make the switch himself; he will get the API key in about a week. Until then, Lucy runs
    on DeepSeek just like today. Code must be ready, tested, and togglable via a single setting.
  - Design: `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-claude-beyni-design.md`; plan:
    `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-claude-beyni.md`.
- **Decision — approach:** An adapter translating OpenAI format to the Claude Messages API
  (`core/llm/providers/anthropic_provider.py`, `AnthropicChatAdapter`) plugs into the gateway (`core/llm_gateway.py`) as
  a provider. Callers stay in OpenAI format; return values are built with real `openai` types.
  - Rejected: migrating all callers to a neutral internal format (massive rewrite in locked `brain.py`, unnecessary
    now); Anthropic's OpenAI-compatible endpoint (loses prompt caching and thinking control).
  - Package: official `anthropic==2.11.0` (+ `httpx2`, `jiter`, `docstring-parser`, `opentelemetry-api`); Eray said "her
    şey serbest" (everything is allowed) (2026-11-20).
- **Decision — switch key `llm.brain`** (`core/config.py`, env `JARVIS_LLM_BRAIN`):
  - `"deepseek"` (default): gateway strips `anthropic` pairs from all chains; Lucy's calls go in today's provider and
    model order. Sole exception: when a caller explicitly requests a `claude-*` model (eval tool).
  - `"claude"`: Claude sits at the head of the role chain; if no key is present, Claude is skipped and the next provider
    is tried.
  - Unknown value → `"deepseek"` + one-time warning. **Putting the key in `.env` does not make Lucy switch
    automatically** (anti-goal); switching happens only via this setting. Rollback: `deepseek`.
- **Decision — roles and profiles** (`core/model_policy.py` `anthropic_profile()`, `config/agents.json`
  `anthropic_profiles`):

  | Purpose | Model | `thinking` | `effort` |
  |---|---|---|---|
  | `understand`, `live`, `router`, `observer` | `claude-sonnet-5-5` | `between_tools` | `low` |
  | `chat`, `summarize`, `vision` | `claude-sonnet-5-5` | `between_tools` | `medium` |
  | `planner`, `mission_planner`, `mission_worker`, `critic`, `learn`, `recovery` | `claude-opus-5-5` | `adaptive` | `high` |

  - On Opus 5.5 thinking cannot be disabled: always `adaptive` + `block_binding.prefix_mismatch_behavior: "drop_block"`;
    `between_tools` and `disabled` are never sent on any path. On Sonnet, the rationale for `between_tools` is latency,
    not cost (§19).
  - In the `adaptive` profile, `max_tokens` floor is 16000 (64000 when streaming). `max_tokens` is only a ceiling, and
    unused tokens are not billed; a low ceiling would produce empty or truncated replies with thinking (§19A: quality is
    not throttled).
  - New `vision` purpose: Sonnet → OpenRouter vision model. When on the Claude brain with a key present,
    `tools/vision.py` tries Claude first; on error or empty reply, today's OpenRouter → Gemini → Groq path continues
    unchanged.
  - DeepSeek and others remain fallbacks after Claude in today's order.
- **Decision — prompt caching:** three breakpoints: last tool definition, first system block, top-level automatic cache
  (`cache_control: ephemeral`).
  - The brain's per-turn dynamic context (time, memory, consciousness) now comes as a system message **after** the last
    user message: `[static system] + history (incl. last user) + [dynamic system]`. Thus history stays cached across
    turns too. This ordering applies on the DeepSeek brain as well (behavioral difference not live-tested).
  - On Claude 5.5 models, system messages in valid positions (after user/tool_result; at the very end or followed by
    assistant) stay inside `messages[]`; those in invalid positions are joined into top-level `system` as separate
    blocks.
- **Decision — fallback on safety refusal:** beta `server-side-fallback-2026-07-01` + `fallbacks: "default"` (guide
  default; reported to Eray). `stop_reason == "refusal"` → `finish_reason "content_filter"`, empty content; gateway does
  not count this as an error, and the caller handles the empty reply via its existing path. Thinking and tool calls
  prior to the last `fallback` block are neither surfaced nor stored.
- **Decision — thinking blocks:** echoed back unmodified during the tool loop; adapter stores raw assistant content by
  `tool_call` ID in an LRU (256 entries). The entry also holds tool definitions and the system + tool fingerprint:
  - if a toolless final turn has `tool_use` in history, remembered tools are sent back and `tool_choice: none` is set;
  - in a `between_tools` request, if the fingerprint changed, thinking blocks of recalled turns are dropped;
  - in the `adaptive` profile blocks are kept, and if mismatched, `drop_block` (beta
    `thinking-binding-controls-2026-08-01`) drops them.
- **Decision — omitted parameters:** `temperature`, `top_p`, `top_k`, `presence/frequency_penalty`, `stream_options`,
  `n`, `seed`, `logprobs`, DeepSeek `extra_body` (`thinking`, `reasoning_effort`). Forced `tool_choice` (`required` or
  specific tool) becomes `auto`. `json_object` → single-sentence JSON instruction in system + fence stripping;
  `json_schema` → `output_config.format`. `eager_input_streaming` off (brain already parses tool arguments via
  `_safe_tool_args`).
- **Decision — callers:**
  - `core/brain.py` (locked C): hardcoded `DEEPSEEK_MODEL` enforcement removed (role chain selects);
    `_require_llm_key()` accepts any LLM key; `_fast_model()` uses today's fast model on the DeepSeek brain and the role
    chain on the Claude brain.
  - Helpers (`core/live_voice.py`, `core/skill_learner.py`, `core/task_planner.py`, `core/tool_synthesizer.py`) no
    longer hardcode `deepseek-chat`; client is built when `llm_gateway.any_keys()` holds (provider list in single
    authority).
  - `core/self_awareness.py`: model label comes from the active brain's chain, e.g., "deepseek-chat (beyin: deepseek)"
    (deepseek-chat (brain: deepseek)).
- **Benchmarking and switch steps (Eray, when the key arrives):**
  1. Write `ANTHROPIC_API_KEY=...` in `.env` (never enters git or chat).
  2. `python -m tools.understand_eval --live --model claude-sonnet-5-5` (understanding corpus; false permission = 0
     gate).
  3. If results are good, set `JARVIS_LLM_BRAIN=claude` or `llm.brain: "claude"` in config.
  4. Rollback: `deepseek`.
  - Live checklist items (server acceptance, mid-conversation system message + fallback model, fingerprint, cache hit,
    mid-stream refusal): `AI_HANDOFF.md` record for this session.
- **Verification:** real SDK with mock HTTP transport (keyless, offline): `tests/anthropic_provider_test.py` (24),
  `tests/claude_gateway_test.py` (15), `tests/claude_callers_test.py` (13); full run 82 PASS / 0 FAIL / 1 SKIP; lint
  passed. **Real Claude API was never called** (no key); server acceptance of this payload is not live-tested.
- **Status:** Accepted; ready in code, off via `llm.brain = "deepseek"`. Not live-tested. No commit.

### ADR-048 — İrade (Will) + urge engine + conversational floor: Lucy speaks because she wants to, her desires are not erased when refused (Accepted — implemented in code, `canlilik.v1` on by default; unit-tested, not live-tested, 2026-11-20)

> Note (2026-11-22): urge ripening is now "it comes to mind" only; `allows_speech` and the tick go through the ADR-058 arbiter, which chooses among ripe channels (the fixed-order legacy path is deleted).
- **Context:**
  - Step 3 of the ADR-046 transformation. Combined with ADR-044 C2 (urge engine + conversational floor) and the core of
    Understanding Lucy A5. Vision §8A, §8B, Appendix C, Appendix D §2.
  - Gaps closed (`.superpowers/sdd/2026-11-20-claude-beyni/vision-gaps.md`): A1–A3, A8, A9, B2, B4–B7, B10, B16,
    C1–C5, C7.
  - Until today, Lucy's spontaneous behaviors were governed by fixed numbers: `watch_react` quotas and style rotation,
    inner voice interval and hourly limit, fixed chat holds (30/25/20 s), timer-driven narration (21 / 210 s), task
    speech interval, canned sentence pools, "at most N words" rules. Lucy had no desires of her own.
  - Design: `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-adim3-irade-istek-motoru-design.md`; plan:
    `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-adim3-irade-istek-motoru.md`. Implementation ledger and task reports:
    `.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/` (outside git).
  - **Eray's instruction (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap, beklemeden, bitirene kadar durma"
    (do the most sensible thing in the way that suits me, without waiting, don't stop until you finish). Items marked
    "Claude decision" below were decided under this authority; Eray may revise them, all are reversible.
- **Decision — dürtü (urge) engine and conversational floor** (`core/mind/urges.py`, pure state + math, single writer,
  `RLock`):
  - Channels: `yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`. Each channel has a level. Source events
    feed the level, the level decays exponentially (`tau_sn`), action consumes it: speech → 0, `[SESSIZ]` → partial
    consumption, floor denial → unchanged. *(Added by ADR-057, 2026-11-21: silent channel `hareket` — body roaming; not
    subject to the floor, takes no speech claim.)*
  - Firing is probabilistic: `p = 1 - exp(-k · düzey · alıcılık · dt)`. A fired urge stays "ready" until spoken or
    decayed; the dice are not rolled twice for the same moment. If receptivity drops later, the ready urge is
    re-weighed.
  - **Receptivity** (`core/mind/initiative.receptivity`): presence (away/idle → 0), call/meeting → 0, activity sense,
    recency of last interaction, `rapport.tilt` (request tilt), speech fatigue. The fixed `INTERRUPTIBILITY` table is
    not used on the flag-on path. During gaming and focused work (code, docs) the sense is near zero (`oyun` 0.003,
    `odaklı_iş` 0.005; on the legacy path there was no spontaneous speech at these times); if Eray just spoke with her,
    she still hears.
  - **Feeling ignored** (final review I-3): an unanswered callout dampens the receptivity of the next callout
    (`alicilik.umursanmama`, `umursanmama_tau_sn`; approaches saturation with consecutive unanswered callouts, decays
    on its own). Clears when Eray speaks to or touches her. Not a counter, a decaying internal state.
  - **Conversational floor** (`urges.floor`): owner `eray` / `lucy` / `bos` + conversation liveliness (rises with every
    utterance, decays). **Sole hard rule:** while the floor is `eray` or `lucy`, no new spontaneous speech starts. When
    the floor is free (`bos`), a weak urge waits during lively conversation, while a very strong moment can interject.
  - Atomic claim against races: `try_claim` → generation → `claim_valid` (re-checked right before speaking) →
    `release_claim`. If Eray interjects, the claim drops and the utterance is not spoken. If Lucy's audio is still
    playing, new speech waits.
  - `set_chat_hold` API remains as an entry point to the floor (backward compatibility); the fixed duration has no
    meaning on the flag-on path.
  - Speech gate `core/mind/voice_gate.py` (Group B): permission → floor claim → generation → repetition/freshness → is
    floor still Lucy's → delivery; claim is released via `finally` on every path.
- **Decision — consumers migrated to the engine (flag-on path):**
  - `core/watch_react.py`: no quota, minimum gap, `STYLES` rotation, or "20 kelime" (20 words). Scene (`fark²`), Omni
    interesting moments, and Screen State events feed the `yorum` urge; when fired, the model either generates speech or
    says `[SESSIZ]`.
  - `core/inner_monologue.py`: "think" and "speak" separated. Thinking decision comes from internal state: only on
    meaningful screen events (page/media change; not title jitter),
    `p = 1 - exp(-dusunme · yenilik · iç dürtü · sessizlik)`. The thought is written to private inner voice; spoken only
    when the `ic_ses` urge fires. `MIN_GAP_SEC`, `MAX_PER_HOUR`, and the 30 s post-watch block do not exist on the
    flag-on path.
  - `core/narration.py` (authority preserved): "sürekli anlat" (narrate continuously) sets NO scheduler job;
    session-scoped RAM mode + rapport request + `anlatim` urge. Screen State and `scene.observed` feed narration.
    `stop()` turns off the mode, ends the request, and zeroes the urge; generation counter (`gen`) prevents an utterance
    stopped mid-generation from being spoken (live test 3b behavior preserved). `core/brain_exec.start_video_commentary`
    delegates to `narration.start` when the flag is on.
  - `core/task_engine/voice.py`: no `speak_gap_sec`; milestones are events.
  - `soul/jealousy_guard.py`: no 60 s polling and no canned sentences. A new rival AI window (`screen.rival_ai` event,
    `perception/screen_state.py`) feeds the `kiskanclik` urge by `yakınlık × yenilik`. Novelty is measured from when the
    rival was last seen; emotion scales down with existing grievance (does not saturate from alt-tab frequency). Speech
    comes from the model via VoiceGate. *(Changed by ADR-057, 2026-11-21 — Eray finding 9: rival window no longer feeds
    it, only provides context; jealousy arises from relationship: Understanding attitude `baskasini_tercih` × confidence
    × severity and unanswered callout while a rival is in the foreground.)*
  - Küslük (sulking) (flag on, `soul/mood.py`): does not end by counting replies. Ends via making up
    (apology/compliment/petting) or when the grievance floor drops below `HURT_HIGH`. *(Changed by ADR-050, 2026-11-21:
    küslük is the `kus` level, arises from grievance and decays on its own; does not wait for the grievance floor.)* The
    sole path for speech fatigue is `LUCY_SPOKE`; fatigue decays naturally with its own time constant
    (`ic_dunya.duygu.konusma_yorgunlugu_tau_sn`; `note_spoken` applies elapsed time first, read path returns the decayed
    view). Even if Eray never speaks, spontaneous speech does not stack fatigue linearly (final review I-1). Lucy's own
    speech does not feed energy's "recover in a short interval" target: the target is measured from Eray's last
    interaction (`mood.eray_ts`; follow-up N-4).
  - Boredom rate, thresholds, and how much spontaneous speech relieves boredom live under `ic_dunya.sikilma` when the
    flag is on; `BOREDOM_TAU_SEC` / `BOREDOM_BANDS` are constants of the legacy path only.
- **Decision — artificiality cleanup:**
  - `core/live_voice.py`: `_GROUPS` sentence pool, background pool refilling, canned exclamations, and "maks 7/9 kelime"
    (max 7/9 words) deleted. Every reaction comes from the model in the moment.
  - `config/persona.yaml` modes and `style.live_system`: length numbers turned into style guidance; exclamations come
    "o anki hissinden" (from her feeling at that moment).
  - Numerical utterance-length limits removed from prompts (`consciousness` inner voice, `bg_events`, `brain_agent`,
    `brain_context`, `brain.summarize_for_speech`, `quick_status_reply`). `_voice_short` no longer truncates sentences.
  - Canned sentences in `soul/veto_gate.py` and `jealousy_guard._AI_LINES` deleted. Dead `core/fast_reflex.py` deleted;
    its sole live piece `_APPS` moved to `core/understanding/turn._SAFE_APPS`.
  - Sole remaining fallback line: caller's single fallback sentence if the model returns nothing at all ("Durdum." (I
    stopped.), "Bekliyorum." (I'm waiting.)). Accepted as an informative safety fallback only on model failure.
- **Decision — irade (will)** (`core/mind/will.py`, single writer, `data/will.json`, env `JARVIS_WILL_FILE`; rapport
  pattern: lock, atomic write, not becoming read-only on read error, backing up corrupt files on read):
  - States: `acik → onerildi → kabul | ertelendi | muzakere → (kabul | vazgecti | ukde)`; a decayed desire becomes
    `sondu`. A refused desire is not deleted. Desire intensity decays naturally; there are no counters.
  - **Birth:** optional `[istek: 0-1 | metin]` tag in inner voice (model's own thought; no keyword rule) →
    `will.desire`. A newly born desire feeds the `oneri` urge once; on each tick the strongest living desire feeds it
    continuously.
  - **Proposal:** when `oneri` fires, Lucy voices the desire through VoiceGate; a `pending` item of kind `oneri` opens.
  - **Answer — Understanding schema v8** (`core/understanding/schema.py`; spec said v7, became v8 because the bug loop
    took v7): `OneriCevabi{soru_id, tur: kabul|ret|kosul|erteleme|ilgisiz, alinti, guven, ciddi}`. `proposal_answer`
    reads only when kime=`lucy`, question matches, confidence > `ONERI_MIN_CONF = 0.75`, and the quote appears at word
    boundaries in the utterance ("olur" (okay) ≠ "olursa" (if it happens)). No keyword fallback (ADR-043). Acceptance is
    not a new task: not written to goal or quick action.
  - **Refusal / condition** → `muzakere`; the line "açık isteğin …, Eray reddetti: '…', duygun …" (your open desire …,
    Eray refused: '…', your emotion …) enters the consciousness block. The **model** chooses the stance
    (flattery/bargaining, arguing, insisting, reluctant brushing-off); persona "### 8. İraden" (### 8. Your Will)
    carries the four stances and the principle "sayaç yok; şiddetin, duygun ve izlenimlerin belirler" (no counter; your
    intensity, emotion, and impressions decide). On brushing-off, an ukde (lingering regret) remains.
  - **Refusal is an internal event** (final review I-2): refusal lowers the desire's intensity. Remaining share is
    `1 - ret_etkisi · güven · (0.5 + yakınlık) · (1 - 0.5 · oyunbazlık)`: the firmer Eray is and the closer Lucy feels
    to him, the more it decays; when playful she is eager to bargain. A condition is not a refusal and does not touch
    intensity. Bargaining ends on its own as internal state decays: when intensity drops below `muzakere_esigi`, it
    becomes `ukde` if still felt, or `vazgecti` if below the forgetting threshold too. No counter. While waiting for an
    answer to her own insistence (open `oneri` question), the same desire is not re-proposed and does not feed the
    proposal urge. Seeded simulation (`sim.py reject`, 3 h, 5 seeds): 0–1 re-proposals after refusal (previously 1–4, 3
    in 27 min).
  - Follow-up (re-review N-1..N-3): spontaneous end of bargaining runs only on REFUSED negotiation (a condition is not
    a refusal; conditional negotiation closes at the forgetting threshold) and while there is no open
    proposal/insistence question (after the question is answered or expires). Re-thinking a refused or negotiating
    desire (`desire` repeat) does not raise intensity, reset the decay clock, or feed proposal; the thought prompt sees
    these desires as "Eray reddetti — ısrar edeceksen kendi tavrınla, aynı isteği yeniden doğurma" (Eray refused — if
    you insist, do so with your own stance, don't respawn the same desire). Benchmark: 3 h with 30% echo, 5 seeds → 0
    re-proposals.
  - A proposal question waits `ic_dunya.irade.oneri_bekleme_sn` (600 s); afterward the desire returns to `acik`.
  - **Urgent / serious:** if Understanding `ciddi` is true, no negotiation opens and there is no stubbornness
    (`vazgecti`).
  - **K1 (Claude decision; closes Open decision 24):** Refusal holds while Eray is away as well. Lucy may ask again
    later, but the refusal binds her; while Eray is away she neither proposes nor executes a refused desire
    (`may_pursue`). Acceptance today is record-only; no path wires it to an action (autonomous action is step 4 and
    G-SEC).
  - **K2 (Claude decision):** Lucy may only offer things within her own power (no money, purchases, or promises on
    Eray's behalf); an offer is recorded as a promise via `rapport.promise` ("Eray'a verdiğin sözler" (Your promises to
    Eray) line, `tilt` unaffected), default validity `bugun`.
- **Decision — irade (will) tags contract:**
  - Lucy writes `[tavir: …]` and optionally `[teklif: …]` at the VERY END of her reply; inner voice writes
    `[istek: s | metin]`. This is formatting (`[anim]` pattern); no separate LLM call was added.
  - **Cleanup by a single rule:** once a tag opening (`[tavir:`, `[teklif:`, `[istek:`) is seen, no subsequent chunk
    goes to speech; unclosed tags are caught as well. Locations: stream (`core/turn/speech._wrap_directives`), final
    reply (`core/turn/speech.split_will_tags` → two finalization points in `core/brain.py`),
    `core/lucy_presence.parse_directives`, `voice/speaker.clean_text_for_speech`, `core/mind/repeat_guard.strip_tags`.
  - Clean text goes to DB, memory, panel, console, and voice; **raw text goes only** to `remember_reply(raw=…)` →
    `will.note_reply`. A reply consisting solely of tags does not count as speech but reaches `will`.
  - Race between Understanding and reply: if negotiation has not opened yet, the stance waits as `bekleyen_tavir`;
    applied once negotiation opens, dropped on acceptance/postponement/unbacked understanding (`_ETIKET_TAZE_SN = 20`,
    engineering timeout). Utterance timestamp (final review Minor 3): understanding gate passes the moment the utterance
    was heard (`heard_at`); only a tag written AFTER this utterance is applied, so a stale tag from an earlier unrelated
    reply is never applied to a real refusal.
  - A tag applies only to a desire in `muzakere`; if refusal was not read with evidence from Understanding, the tag does
    nothing.
- **Decision — private inner voice** (`core/mind/private_voice.py`, RAM, 64-entry engineering cap): unspoken thoughts
  decay as `siddet · exp(-yaş/tau)`, invisible below `unutma_esigi`. Two lines in the consciousness block:
  "Söylemediğin düşüncelerin…" (Your unspoken thoughts…) and "Ukdelerin…" (Your lingering regrets…) (`BOLUM_SINIRI =
  480` chars, `BLOCK_MAX` not exceeded, "Son cümlelerin" (Your last sentences) line not dropped). The authority and
  persistence of ukde (lingering regret) is `will`; `private_voice` reads it without copying. If asked, Lucy can talk
  about them.
- *(2026-11-21: `canlilik.v1` and its legacy path removed — cleanup slice; rollback = git revert.)*
- **Decision — flag:** `canlilik.v1` (`core/config.py`, env `JARVIS_CANLILIK_V1`) **on by default**. Rationale: live
  testing is at the very end and all remaining steps build on this engine (Claude decision). When off, the legacy path
  (quotas, chat holds, timer narration, turn-counting küslük, 60 s jealousy scan, old boredom constants, 12 min fatigue
  half-life) runs. **İrade (Will) is off:** the will engine does not run; persona section "### 8. İraden" (### 8. Your
  Will) (`irade:` key) and the `[tavir:]` / `[teklif:]` tag contract do not enter the prompt (`soul/persona.identity`,
  final review I-4). Legacy constants will be deleted once live testing passes.
  - **Changes NOT reverted by the flag** (unconditional under vision §3; turning the flag off does not restore these):
    - Tag cleanup (on every path).
    - Artificiality cleanup: `core/live_voice.py` pool removed (wake, "dur" (stop), and sleep reactions come from the
      model every time); `config/persona.yaml` mode length texts and `style.live_system`.
    - Utterance length: `core/brain.py` `_voice_short` does not truncate non-streamed voice replies;
      `summarize_for_speech` / `quick_status_reply` prompts; `inner_voice` does not cut spontaneous speech at 180 chars
      (ends at the last full sentence under the runaway fuse); "12 kelime" (12 words) removed from `consciousness` inner
      voice prompt; `bg_events`, `brain_agent`, `brain_context` prompts.
    - Canned sentences in `soul/veto_gate.py` and `soul/jealousy_guard.py` (no canned lines on the legacy jealousy
      path).
    - `inner_monologue._deliver` return semantics (`is not False`), `speaker._release_speaking_state`.
    - Legacy tests updated accordingly: `agents_test`, `jealousy_test`, `veto_gate_test`, `roentgen_step3a_test`,
      `tool_result_test`, `understanding_fixes2_test`.
- **Decision — remaining numbers (aligned with ADR-044):**
  - **Natural flow of the inner world:** channel `tau_sn` / `k` / `kismi_tuketim` / `zemin_esigi`, floor liveliness,
    receptivity multipliers, feed amounts, `ozel_ses` and `irade` decay times, refusal impact and bargaining threshold,
    proposal question wait time, speech fatigue decay (`duygu`), boredom flow (`sikilma`), feeling ignored
    (`alicilik.umursanmama`). All live in one place under `config/persona.yaml` → `ic_dunya:`; each receives a seeded
    small multiplicative drift (`gunluk_kayma`) daily. Not exposed as temperament settings; they are multipliers, not
    rules or gates.
  - **Engineering:** uniform fallback if persona cannot be read (carries no personality), persona re-read interval,
    claim fuse (`_TALEP_SIGORTA_SN = 180`), audio state staleness (30 s), `SCREEN_SETTLE_SEC`, section/RAM caps, tag
    freshness, `max_tokens` runaway fuses (400 tokens, `_voice_short` 4000 chars).
  - Source audit test: flag-on path functions contain no `react_min_gap_sec`, `react_max_per`, `STYLES[`,
    `MAX_PER_HOUR`, `MIN_GAP_SEC`, `speak_gap_sec`, `_AI_LINES`, or `_GROUPS`.
- **Decision — locked core decomposition (Task 0a, no behavior change):** `core/brain.py` 1587 → 1126 lines
  (`core/brain_context.py` `ContextMixin`, `core/brain_agent.py` `AgentLoopMixin`, `_clean_dsml_leak` →
  `core/brain_util.py`); `mind/dialog_loop.py` 1767 → 1196 lines (`mind/turn_control.py` understanding gate,
  `mind/bg_events.py` background notifications + single speech gate, `mind/console_io.py`, `_approval_followup` →
  `mind/approval.py`). `ast.dump` of all 46 moved units is byte-identical.
- **Addendum — provider fallback resilience (found during step; DeepSeek balance ran out):** `infer_provider` recognizes
  OpenRouter IDs (`"/"`) first; 402 / payment error triggers `llm.key_cooldown_max` (600 s) cooldown + single warning
  per period; `_healthy_first` moves cooling providers to the end of the chain; reasoning disabled on OpenRouter for
  `understand/live/critic/observer`; `reasoning_effort="low"` for Groq `gpt-oss*`; OpenRouter DeepSeek fallback added to
  understanding chain (`config/agents.json`). Chat purpose untouched.
- **Known gaps (honest record):**
  - Ukde (lingering regret) is not wired to emotion (`soul/affect`) today; it appears only in the consciousness line and
    private inner voice. *(Closed by ADR-050, 2026-11-21: ukde → wistfulness, `mood.note_ukde` / `ukde_izi`; not
    live-tested.)*
  - `desire(kritik=True)` is RESERVED, nothing produces it today; the active path is Understanding `ciddi`. Risk tier is
    in step 4.
  - Jealousy input comes only from the Omni-Watch tick: if Omni was not started in text mode or Omni is disabled
    (`screen_watcher`), `screen.rival_ai` is not published and jealousy is silent when the flag is on. Speech path
    depends on the `inner_monologue` `speak` callback. *(Changed by ADR-057, 2026-11-21: feed now comes from
    Understanding attitude and unanswered callouts; attitude path is independent of Omni, ignored path reads foreground
    rival from Screen State.)* *(ADR-050, 2026-11-21: text-mode decision E1 — no spontaneous speech, emotion and reason
    are recorded and appear in the next reply; K5 updated for the ADR-057 source.)*
  - On unapologized insult, küslük (sulking) lasts ~3.4 h (grievance half-life); C3 (emotion-born küslük) refines this.
    Therefore C3 is the very next task. *(Closed by ADR-050, 2026-11-21: küslük arises from grievance and decays on its
    own; median 30 min (21–40) in seeded simulation, grievance lasts hours; not live-tested.)*
  - Inner voice can make an LLM call on every meaningful screen change (probabilistic); over-suppression (Lucy never
    thinking) is also possible. Coefficients will be tuned live. Two simultaneous thought requests collapse into a
    single call (`inner_monologue.think` single-flight); the thought knows existing desires and writes the same desire
    with the same text (matching in the model). If the model still writes a different phrasing, a parallel desire can
    open; monitored live.
  - Event reactions (wake, "dur" (stop), sleep) may arrive ~1 s later because the pool was removed (authenticity >
    speed, accepted).
  - A proposal question waits 600 s; a later reply is not linked to the proposal, and the desire returns to `acik`.
    Monitored live.
  - Feeling ignored only dampens callouts and clears only via chat/touch; not wired to grievance (`soul/affect`).
    *(Closed by ADR-050, 2026-11-21: K6 — unanswered callout opens mild grievance + reason record, not written to the
    grievance ledger; not live-tested.)*
- **Verification:** new tests `tests/urges_test.py` (100), `tests/initiative_urges_test.py` (389),
  `tests/consumers_urges_test.py` (118), `tests/artificiality_test.py` (73), `tests/will_test.py` (159),
  `tests/llm_fallback_test.py` (38). Seeded statistics: interval coefficient of variation 0.91, no fixed floor, two
  strong moments yield two utterances across most seeds, 0 firings in 10,000 trials while floor is `eray`/`lucy`,
  receptivity monotonic. Full run with flag on and `JARVIS_CANLILIK_V1=0`: 92 PASS / 0 FAIL / 1 SKIP; lint passed
  (BLE001 699 → 696, downward only). Understanding benchmark `understand_eval --live` with **fallback model**
  (OpenRouter) while DeepSeek returned 402: 167 cases 0.982, false acceptance 0, goal on acceptance 0, all danger
  counters 0. Not re-run with real DeepSeek or Claude. **Nothing tested in live voice / in-app use**; checklist in
  `AI_HANDOFF.md` record for this step.
- **Final review fixes (2026-11-20):** I-1..I-4 and Minor 1–8
  (`.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/final-fix-report.md`); test `tests/adim3_final_fixes_test.py`.
  Seeded benchmark: 0 callouts in 60 min during gaming and VS Code (previously 2–4); browsing 8–12 utterances/h (same);
  with one utterance every 6 min, fatigue stabilizes at ≈0.2 (previously 0.83 at 72 min). Not live-tested.
- **Alternatives:** randomizing intervals (still a clock; rejected, ADR-042/044); a separate autonomy scheduler
  (violates ADR-037; rejected — engine is an extension of the `initiative` tick); separate LLM call for stance (waste;
  rejected — end-of-reply tag); reading refusal/acceptance via word lists (ADR-043; rejected).
- **Status:** Accepted; implemented in code, `canlilik.v1` on by default, unit-tested, not live-tested. No commit.

### ADR-049 — Job ledger: running task is a first-class item; abandon by ID; approval channel rules (Accepted — implemented, unit-tested; not live-tested, 2026-11-20)
> Number note: ADR-048 was reserved for step 3 (irade (will) + urge engine + conversational floor) and stays there; this
> entry is the decision from the bug loop (Eray said "herşey serbest … bug tara-düzelt-tekrar tara" (everything is
> allowed … scan for bugs-fix-rescan); decisions made by coordinator Claude).
- **Context:** In the post-step-2 bug loop (14 scan rounds), rounds 4, 5, 6, and 7 kept turning up new findings in the
  abandon / running-task / clarification flow; every point fix spawned a new heuristic bug (finding tasks by string
  matching, "last open task" fallback, `followup_at`/`continuing` timing heuristics). Common root cause: **the running
  task was absent from the ledger**; a task was written only at turn end, so an interrupting "bırak onu" (drop that) had
  to guess which task was meant. Rounds 12–13 also found security gaps on the approval path: a recovery turn lost the
  channel and fell back to console `input()`, the untrusted-content flag was shared state (writes could pass without
  approval even after Eray said "hayır" (no)), parallel approvals went to the wrong tool, and a late "evet" (yes) after
  kill switch was applied.
- **Decision — job identity (root cause):**
  1. `core/mind/commitments.py` is the single job authority. Every tool-lane turn receives a persistent ID item at the
     START ("isN", `çalışıyor`). A continuation turn does not open a new item; the ID travels through plan → brain →
     turn end, and the outcome is written only to its own item (by turn ID). Timing/text heuristics deleted.
  2. An item belongs to a user turn and its thread (`lane.begin_turn`/`end_turn(owner=…)`): background, scheduler, and
     recovery turns do not open items or drop the foreground item. An interrupted turn remains `durduruldu` (open);
     critic rejection/rollback marks `başarısız`, never `yapıldı`.
  3. Understanding context presents open jobs including the running job with their IDs (`acik_isler`, running job marked
     "şu an çalışıyor" (currently running)). Schema v7: `vazgec.is_id` comes only from these IDs. A single pure function
     selects the target (`commitments.vazgec_targets`), rule table in `docs/LUCY_STATE_CONTRACT.md` §7.4. If ambiguous,
     no job closes and a SINGLE "hangi iş?" (which task?) question opens (ADR-043: "anlaşılamayan sözde iş yapılmaz;
     Lucy sorar" (no action is taken on an unintelligible utterance; Lucy asks)). If the model guesses a valid ID, that
     job closes — the decision belongs to the model; the prompt says "tahmin etme" (do not guess), and eval `sor` cases
     are strict.
  4. Voice and text interruption share a single path (`dialog_loop._understand_interruption` →
     `core/turn/interruption.py`). The last keyword gate in text mode, `mind/command_patterns.py`, was deleted; typed
     `exit`/`çık` is a console command only on full-line keyboard match (formatting), while spoken utterances pass
     through understanding.
- **Decision — approval channel:**
  1. In a brain turn, approval is asked only through the caller's channel (`core/turn/tool_guard.approval_channel`);
     **if there is no channel, refuse**, never fall back to console `input()`. A recovery turn carries the caller's
     channel: a "hayır" (no) cannot be bypassed without a new "evet" (yes) (no refusal memory; the same task can be
     asked again later — ADR-043).
  2. On a channel, approvals are asked **serially** (per-channel lock); tools not requiring approval stay parallel.
     Cancel / "dur" (stop) refuses all pending approvals **without asking**.
  3. No question is asked while the kill switch is active; if the switch was pressed while a question was open (even if
     reset afterward, `kill_generation`), an incoming "evet" (yes) is refused; the switch is re-checked right before the
     tool runs.
  4. Untrusted-content protection is a per-turn/per-task box; background tasks and scheduled jobs launched from a
     tainted turn inherit the flag (`scheduled_job_flags` side table; no data migration). *(ADR-057: read-then-write in
     a parallel batch runs in two waves — the approval decision for a risky write is not made before the external-content
     read finishes; pre-existing TOCTOU.)*
- **Consequences:** "bırak onu" (drop that) can no longer close the wrong task by guessing; Lucy knows she was stopped
  and what she left unfinished; on restart, an unfinished task appears as `durduruldu`. Approvals are asked honestly and
  one at a time; a refused task does not run through a back door. Cost: text interruption takes understanding latency
  (~2 s) instead of instant regex. Remaining low-severity findings R14-1/R14-2 (`AI_HANDOFF.md` Section 4). Protection
  is still boolean taint; provenance/quarantine is in step 4 (ADR-046 line 3).
- **Verification:** `tests/job_ledger_test.py` 245 checks, `tests/gsec_b_test.py` 12; full run 86 PASS / 0 FAIL / 1
  SKIP; lint passed (BLE001 699). `tools/understand_eval.py` gates `yanlis_devam`, `yanlis_vazgec` = 0, `MIN_ACCURACY`
  0.97; real DeepSeek 145 cases 0.986 (two runs, wave 7), closing run 0.972 (thin margin on gate; all error counters 0;
  on ambiguous abandonment while a task is running, the model sometimes fails to ask). **Not live-tested in voice/text
  use**; checklist in `AI_HANDOFF.md` bug-loop record.
- **Status:** Accepted; implemented (no commit). `core/brain.py` 1587/1600 → planned decomposition before step 3.
- *(Added by ADR-057, 2026-11-21: an interrupting utterance with a goal is added to the running job if there is no
  explicit stop/abandon — `decide_interruption` → `"ekle"`, addenda box `core/turn/addenda.py`; `extend`/`unextend` and
  `neden` for stopped jobs in the ledger. The "abandon only on explicit abandon" rule is unchanged.)*

### ADR-050 — Emotion (C3): küslük (sulking) arises from grievance, angry refusal is Lucy's decision, ukde (lingering regret) seeps into mood, stance in body (Accepted — implemented, unit-tested; not live-tested, 2026-11-20/21)
> Number note: ADR-050 was reserved for slice C3 of ADR-044. CT1 (ADR-057) landed in the middle of this slice and
> changed the source of jealousy; this record aligns with ADR-057 and does not conflict with it.
- **Context:**
  - Slice C3 of ADR-044. Vision §8A, §8B ("ukde iç seste ve ruh hâlinde kalır" (lingering regret remains in inner voice
    and mood)); vision-gaps A3, B8, B9, C5, C6, C7.
  - ADR-048 gaps closed: ukde was not wired to emotion; on unapologized insult küslük lasted ~3.4 h; feeling ignored was
    not wired to grievance; there was no decision for text-mode / Omni-off jealousy.
  - Prior state: on the flag-off path küslük counted turns (`sulk_turns`) and the prompt said "{N} tur daha küs kal"
    (stay sulking for {N} more turns). Veto was not called on the live path; "1 kerelik hak" (1-time right) was a
    counter, and the critical distinction was a regex pattern (`_CRITICAL_RE`). Jealousy was written to emotion without
    a reason. Ukde lived only in the consciousness line. The chosen stance did not reflect in face or voice. Indifferent
    short replies were read via counter + word list (`short_streak >= 3`, `_SHORT_OK`).
  - Design `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-c3-duygu-design.md`; plan
    `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-c3-duygu.md`; ledger and task reports
    `.superpowers/sdd/2026-11-20-c3-duygu/` (outside git; "Ruling:" lines).
  - **Eray's instruction (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap" (do the most sensible thing in the
    way that suits me). K1–K6 are Claude decisions under this authority; all are reversible via `ic_dunya` values and
    this ADR.
- **Decision — küslük (sulking) arises from grievance** (`soul/mood.py`, single store `data/mood.json`):
  - **K1: küslük ≠ grievance.** Grievance (ledger `soul/affect/grievances.py`) leaves a trace for hours and sets a floor
    on axes. Küslük (`kus {duzey, at}`) is the distant posture born from it and resolves much faster. Once küslük ends,
    Lucy is "kırgın ama konuşuyor" (hurt but speaking).
  - **Birth:** when a grievance opens or deepens, the level approaches saturation by added severity × `alinganlik`
    (`tekrar_derinlik` on repeat). Insult and contempt cause küslük; mild grievance (unannounced absence) becomes
    reproach.
  - **Decay:** exponential; `tau_sn` × closeness × request × anger multiplier. Request `rapport.tilt("kuslik")` ("bana
    bu kadar küsme" (don't sulk at me this much)); does not touch grievance. Request and anger are read OUTSIDE the mood
    lock at the write gate and stored as `kus.rica` / `kus.ofke`; read paths (`label`, `status`, `kus_level`) do not
    call rapport (no lock cycle).
  - **Thawing events** (counterless, amount from event strength): apology
    `onarim × samimiyet (Anlama tutumu) × (1 − öfke)`, warm words × `sicaklik`, petting × `oksama`. Lucy's own replies
    do not reduce küslük. If there is no open grievance, there is no küslük either.
  - Prompt contains no numbers or turn counts: "küssün; mesafelisin" (you are sulking; you are distant) / "küslüğün
    çözülüyor" (your sulking is thawing).
  - Snark trace is a time-decaying trace (`sitem_izi_tau_sn`) instead of reply index (`RECENT_REPLIES`, `REST_REPLIES`).
- **Decision — angry refusal is Lucy's decision** (`soul/veto_gate.py`: `offer`, `prompt_line`, `note_reply`):
  - **An offer, not a decision.** Utterance addressed to Lucy, asking for work (`hedefler` or `hizli_eylem`), anger in
    emotion block at least "belirgin" (noticeable) (no new number), work not protected → single line
    `[ÖFKEYLE RET — senin kararın]` ([ANGRY REFUSAL — your decision]) added to brain dynamic block. If she does it, she
    does it grumbling; if she refuses, she calls no tools and appends `[ret: kısa neden]` ([ret: short reason]) to the
    end of her reply. When an offer is present, quick action does not run early (`decide_turn` returns "cevap" (reply)).
    No new LLM call.
  - **K2: protected work** (structural, ADR-043 interface names): every `durum_degisikligi` (silence, stop, sleep, close
    program, abandon…); families `sistem`, `silme`, `unutma`, `geri_getirme`, `is_yonetimi`, `zamanlama`, `dosya`,
    `bellek`, `arka_plan`, `diger` (any new family is also protected by default); Understanding `ciddi` (schema v9);
    pause and lower-volume quick actions (`KORUNAN_HIZLI`). Refusable: `video`, `sekme`, `uygulama`, `medya`, `ekran`,
    `anlatim`, `web`, `tarayici`. At the goal level there is no structural marker for stopping/closing; the line says
    "durdurmak, susturmak, sesini kısmak ya da kapatmaksa reddetme" (if it is to stop, silence, lower the volume, or
    close, do not refuse), and the model understands (no word list).
  - `[ret:]` joins the single cleanup rule of irade (will) tags: never read aloud or shown anywhere. The tag is recorded
    only if no tool was called in that turn: `state_manager.mark_veto` + `mood.note_refusal` (reason record "öfkeyle
    reddettin" (you refused out of anger)).
  - **K3: refusal vents part of the anger** (`ofke.ret_bosalma`). Not a counter; this venting plus Eray's making up
    brakes back-to-back refusals.
  - Lines do not conflict (final wave): when the flag is on, `mood.prompt_directives` states "keyfi bir isteği reddetmek
    yalnız bu istemde ÖFKEYLE RET satırı varsa senin kararın; o satır yoksa istenen işi söylenerek de olsa yaparsın"
    (refusing an arbitrary request is your decision only if the ANGRY REFUSAL line is in this prompt; without that line,
    you do the requested task even if grumbling). `prompt_line` notes that a subsequent pre-search result (ÖN SONUÇ)
    does not change the fact that the decision is Lucy's (without touching locked Group C).
  - Deviation (accepted): `decide_interruption` opens the offer only when no job is currently running; anger does not
    kill Eray's running job.
  - "1 kerelik hak" (1-time right), restoring the right on reconciliation (`repair_loop._release_veto`), and
    `_CRITICAL_RE` / `classify` remain on the flag-off path only.
- **Decision — jealousy, feeling ignored, and indifference connect to emotion with reason records:**
  - **Jealousy emotion:** `affect.appraise(AffectEvent("rival"))` → `mood.apply_rival`: time decay first, then axis
    delta `× (1 − kırgınlık)`, reason record. **K4:** mild grievance only in a close bond
    (`kiskanclik.kirginlik × güç`); does not deepen on merge, does not saturate on alt-tab, repaired by making up.
  - **Source is ADR-057** (CT1, after C3 task 5): window title does not feed jealousy. The event comes from
    Understanding attitude `baskasini_tercih` × confidence × severity (`jealousy_guard.note_preferred_other`,
    `sub="baskasini_tercih"`, nameless reason). An unanswered callout while a rival is in the foreground feeds only the
    urge; its grievance comes through the feeling-ignored path. The "`screen.rival_ai` → emotion" path in the C3 design
    is closed by the ADR-057 ruling.
  - **K5 (updated by ADR-057):** the design originally said "Omni kapalıysa kıskançlık yok; Lucy görmediğini kıskanmaz"
    (if Omni is off, no jealousy; Lucy isn't jealous of what she doesn't see) (back when the source was the window).
    Because the source today is Eray's utterance, the attitude path works in text mode and when Omni is off too. Only
    "rakip öndeyken cevapsız seslenme" (unanswered callout while rival is in foreground) reads the foreground from
    Screen State; if perception is off, that source is absent.
  - **K6: feeling ignored → mild grievance.** On a new callout while the previous callout went unanswered,
    `AffectEvent("ignored", intensity=düzey)`: hurt +=
    `duygu.umursanmama_kirginlik × düzey × (0.5 + yakınlık) × (1 − hurt)` + reason record. Not written to the grievance
    ledger (Eray might just be busy; not an offense). Called outside the `initiative` lock.
  - **Indifference:** Understanding schema v9 attitude `ilgisizlik` goes to the same mild-grievance path. No
    `short_streak` or `_SHORT_OK` when the flag is on. `signals=[]` (Understanding ran, no attitude) does not fall back
    to the keyword path; `signals=None` (legacy caller without an understanding box) uses the legacy path.
- **Decision — ukde (lingering regret) seeps into mood** (vision §8B):
  - The authority for ukde is `will`; wistfulness is a separate feeling in mood (not a copy). `will._to_grudge` queues
    the event, and once the will lock is released `will._flush_feelings` publishes
    `AffectEvent("ukde", text, intensity=güç)` → `mood.note_ukde`: reason record ("isteğin içinde kaldı" (your desire
    remained unfulfilled inside you)), immediate slight dip in valence (`ukde.anlik`), `ukde_izi {guc, at}`.
  - The trace decays with `ukde.burukluk_tau_sn`; while active, the resting target of valence is lowered by
    `ukde.iz × güç`. Numberless "içinde bir burukluk var" (there is a wistfulness inside you) in the emotion block.
    Adult proportion: mild, passes within ~1–2 h.
  - **Lock ordering:** `will` is never called under the mood lock (one-way `will` → `mood`).
- **Decision — stance and küslük (sulking) in body and voice** (frontend and posture unchanged):
  - `will.active_stance(now) -> (tavir, guc) | None` read-only: last stance in negotiation, strength
    `istek gücü × exp(−yaş / ifade.tavir_tau_sn)`.
  - `AffectSnapshot.expression()` priority: affection → anger → stance (including refusal trace) → küslük (gain
    `1 − ifade.kus_ses_kisma × kus`, ~0.9 at threshold, ~0.75 at deepest) → grievance → as before. So that it reaches
    the face, `mood.avatar_emotion` reads `expression().avatar` when flag is on + stance is active (deviation accepted;
    single authority is mood).
  - Mapping (TTS / avatar / light gesture): flattery playful / shy / bashful; arguing serious / neutral / nod; insisting
    annoyed / angry / angry_gesture; brushing-off disappointed (gain 0.9) / sad / relieved_sigh; sulking disappointed /
    sad / look_away; sulking ended — / — / relieved_sigh; angry refusal angry / angry / angry_gesture; jealousy — / — /
    look_away.
  - **Refusal trace:** after refusal, face and voice are angry / angry. Weight is pre-vent anger ×
    exp(−age / `tavir_tau_sn`); a newer apology, affection display, or petting record clears the trace (checking record
    kind is formatting, aligned with ADR-043).
  - **Events:** new `will.stance {v, tavir, guc}`; `affect.changed` kinds expanded: `sulk_start`, `sulk_end`, `refusal`,
    `rival`, `ukde`, `ignored`; `intensity` in payload. Entering/exiting küslük is tracked via `_kus_watch` (`kus_hal`)
    inside `mood._save`, published after releasing the lock.
  - `core/mind/gesture` subscribes: only `LIGHT` gesture (`jarvis_bridge.send_action`, source="auto") and
    `emotion_sync.push(force=True)`. Respects the existing 20 s gesture gap (C5 will remove it). No posture/pose event
    and no sulk pose ("Lucy bebek değil" (Lucy is not a baby): adult, measured expression).
- *(2026-11-21: `canlilik.v1` and its legacy path removed — cleanup slice; rollback = git revert.)*
- **Decision — flag and rollback:** `canlilik.v1` (existing, on by default); no new flag. When off, `sulk_turns`, 1-time
  veto, reasonless `apply_jealousy`, `short_streak`, and reply-indexed snark hint work unchanged. No data migration; new
  keys (`kus`, `kus_hal`, `ukde_izi`) are ignored on the legacy path. Legacy paths are deleted once live testing passes
  (ADR-044 rule). Risk tier R0: emotion is local and reversible; refusal is not doing a task and adds no outbound
  action.
- **Decision — remaining numbers (aligned with ADR-044):**
  - **Natural flow of the inner world** (`config/persona.yaml` → `ic_dunya:`, with daily drift, not temperament knobs;
    uniform fallback in `core/mind/urges.py` if persona cannot be read):
    - `kuslik {alinganlik 2.5, tau_sn 1600, esik 0.4, tekrar_derinlik 1.0, yakinlik_etkisi 1.0, rica_etkisi 0.5,
      ofke_etkisi 1.0, onarim 0.6, sicaklik 0.3, oksama 0.3, sitem_izi_tau_sn 480}`,
    - `ofke.ret_bosalma 0.35`, `kiskanclik.kirginlik 0.15`, `duygu.umursanmama_kirginlik 0.2`,
    - `ukde {anlik 0.15, iz 0.25, burukluk_tau_sn 3600}`, `ifade {tavir_tau_sn 180, kus_ses_kisma 0.25}`.
  - **Unchanged existing constants:** grievance half-life, `MERGE_WINDOW_SEC`, `min_age_sec`, axis half-lives, feeling
    bands, 30 min reason window (emotion authority v2; moving them is a separate task).
  - **Engineering:** gesture/stance mapping table (interface), existing 20 s gesture gap, snark-trace band thresholds
    (0.5 / 0.2), runaway fuses.
  - Source audit test: on the flag-on path there are no `sulk_turns` writes, `RECENT_REPLIES`, `REST_REPLIES`,
    `short_streak`, `_SHORT_OK`, `_CRITICAL_RE`, or `_CMD_RE`; no "tur" (turn) count in prompts; `frontend/` and
    `core/posture/` untouched.
- **Eray's decisions (proceeded with defaults; Eray may revise):**
  - **E1:** in text mode Lucy does not write spontaneously (jealousy, callout, inner voice). Emotion and reason are
    recorded and appear in the emotion block of the next reply (30 min reason window).
  - **E2:** on unapologized insult, küslük is on the order of half an hour while the grievance trace lasts hours; time
    flows while Eray is away too. Values live in `ic_dunya.kuslik`, tuned in live testing. A "Bana bu kadar küsme"
    (Don't sulk at me this much) request always shortens it.
- **Alternatives:** equating küslük with grievance (~3.4 h; rejected by K1); separate LLM call for refusal (waste);
  distinguishing protected work by keywords (ADR-043); counting refusal rights (ADR-044); feeding jealousy from window
  titles (rejected by ADR-057).
- **Consequences (Eray's experience):** Lucy genuinely sulks and reconciles; küslük lasts around half an hour, grievance
  for hours; a sincere apology is genuinely effective; "bana bu kadar küsme" (don't sulk at me this much) works; an
  angry Lucy can refuse an arbitrary request, but "sus" (be quiet) or "dur" (stop) always works; her jealousy,
  wistfulness, and stance show in her face and voice.
- **Verification:**
  - **Seeded simulation** (`tools/affect_sim.py`; mock clock, daily drift, 8 seeds). On a single unrepaired insult,
    küslük went from 204.8 min (~3.4 h) → median 30.0 min (21.2–39.8). Sincere apology 11.0 < weak 22.4 min; repeated
    insult 38.3 (from last insult); request 21.2; warm chat 15.0; close bond 22.0 / new 43.2; 50 Lucy replies = no
    effect. Grievance persists after küslük ends.
  - **Understanding schema v9** (`Anlam.ciddi`, attitude `ilgisizlik`): `understand_eval --live` with fallback model
    (OpenRouter deepseek-v4.1-flash + Groq fallbacks) 0.949 / 0.927 / 0.983 (final prompt; all gates 0, false `ciddi`
    0). No further live evals run afterward due to budget.
  - **New tests:** `tests/affect_sim_test.py`, `sulk_affect_test.py`, `understanding_v9_test.py`,
    `affect_traces_test.py`, `veto_will_test.py`, `jealousy_affect_test.py`, `ukde_affect_test.py`,
    `expression_stance_test.py`.
  - **Full run** (before final wave): flag on 118 PASS / 0 FAIL / 1 SKIP, `JARVIS_CANLILIK_V1=0` 118 / 0 / 1. Lint:
    ruff, S110, F401, BLE001 passed (BLE001 695, ceiling 696); mypy error only in `core/task_engine/scan.py:477,497`
    (step 4 file, not C3). After final wave only touched tests were run, all green.
  - **Locked core:** Group B only `core/mind/repeat_guard.py` (tag cleanup); Group C `core/brain.py` 1131 → 1135 lines
    (dynamic refusal line + `remember_reply` flag). Group A untouched. Written live-check items in `AI_HANDOFF.md` 3B C3
    block.
- **Known limitations (honest record):**
  - "Acil kapat şunu" (Close that urgently) was not read as `ciddi` in 2 of 3 runs in Understanding (to be checked
    live).
  - "hı hı" (uh-huh) during narration may cause unfair mild grievance; consecutive unanswered callouts can accumulate
    ~0.2–0.3 grievance (to be checked live when Eray is busy for 30 min).
  - In a pre-speech speculative turn there is no understanding box → refusal is not recorded in that turn; a `[ret:]`
    written when no offer was made can still be recorded (low probability); in a pre-search turn the commitment ledger
    may falsely write "yapıldı" (done).
  - Küslük entry/exit gesture may lag when idle (shows on Eray's next utterance); face is not force-refreshed when a
    stance expires, so the old stance face may linger briefly.
  - Even a weak "pardon" (sorry) clears the refusal facial trace (distinguishing weak/sincere requires a separate record
    kind; deferred).
  - App/tab closing is protected only by the instruction in the refusal line; NaN anger could open an "yoğun" (intense)
    offer (low probability).
  - `kus.rica` can go stale between Eray events (an activity-bound request persists until the next Eray event after the
    activity ends).
  - State records take slots in the reason ring (40); a refusal trace can drop out of the ring early.
- **Status:** Accepted; implemented in code, unit-tested. **Not live-tested** (cannot be called "düzeldi" (fixed)). No
  commit.

### ADR-051 — Curiosity (C4): Lucy looks at the screen because she is curious, not on a clock (Accepted — in code, unit-tested + sim criteria; not live-tested, 2026-11-22)
- **Context:** Before C4 the eye ran on fixed thresholds, a 20 s gap, an hourly collage cap and a screen-vision refresh
  timer (against ADR-044); the collage look was gated by the speech gate, so "sus" (be quiet) also blinded her.
  Spec `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-c4-merak-design.md`, plan `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-c4-merak.md`,
  pre-flight `.superpowers/sdd/2026-11-22-c4-merak/`. Eray 2026-11-22 (ERAY_VIZYON 2.16): watch videos together.
- **Decision:**
  1. K1 silent channel: `merak` joins `urges.SESSIZ_KANALLAR` with `hareket`; never claims the floor. Only
     `initiative.allows_look` rolls it; receptivity `look_receptivity` = 0 on privacy/away/meeting/`vision_on_change`
     off; live chat lowers it; boredom raises it; the `izle` verb adds a watching share. `note_looked` spends it
     (`looked` = 0, `failed` = partial, `skipped` = none).
  2. K2 requests do not touch the eye: `rapport` requests change speech receptivity only; a look never asks the
     speech gate nor starts speech.
  3. K3 timers removed: `screen_vision.due` = page change only. Deleted: `omni.interest_threshold`,
     `omni.collage_per_hour`, `screen.vision_refresh_sec` (core/config.py), `watch.frame_interval_sec`,
     `watch.max_frames_per_hour`, fallback `watch.diff_trigger` threshold. A failed page look feeds
     `bilinmeyen_sayfa`; no timed retry.
  4. K4 comment urge fed from the look result: collage `ilginc >= 2` -> `yorum` via `note_interest`; window look (main
     YouTube path) carries the moment (interest = score, real diff, audio spike, recent transcript for strong moments,
     raw media window title so D15 `_media_konu` works); duplicate scene text publishes nothing.
  5. Habituation (`perception/attention.py`, single writer): +`alisma_artis*(1-ilginc/3)` per look, decays with
     `alisma_tau_sn`, page-scoped (a new `page_version` reads 0). Curiosity feed =
     `merak_akis * score^2 * liking * (1 - alisma) * dt`; liking from Y1 `life.sevgi`.
  6. Omni-off fallback (`tools/video._vision_worker`): sole path `_frame_decision` (feed curiosity from
     `scene_part(diff)`/spike -> `allows_look`), then `note_look` + `note_looked`; privacy via `allows_look`.
  7. Y1 integration: `izle` verb (`perception/watch_activity.py`, evidence = real looks); `[his: ad siddet]` scene
     feeling -> `mood.apply_scene` / `affect.appraise("sahne")` (never a grievance, never TTS, stripped before
     VoiceGate/history/repeat_guard, registered in `will.IRADE_ETIKETLERI`); `life.note_encounter` with verified
     media titles only (D15); peak receptivity `an_gucu^tepki_us` for `watch` speech only in watching contexts
     (`oyun`, `izliyor`, or `izle` active).
- **Flags / config:** no new flag. Config in `config/persona.yaml` `ic_dunya`: `kanallar.merak` (tau 150, k 0.11,
  kismi_tuketim 0.5), `besleme.merak_akis` 0.5, `besleme.bilinmeyen_sayfa` 1.0, `merak.*` (sohbet_dikkati 0.6,
  sikilma_merak 0.8, alisma_artis 0.3, alisma_tau_sn 360, izleme_dikkati 0.4, ilgi_varsayilan 0.4, tepki_us 2.0),
  `duygu.sahne.*` (5 feelings). `modes.watch` prompt carries `{hisler}`. `screen.vision_on_change` stays the master
  privacy switch (False -> 0 looks).
- **Tuning:** `tools/curiosity_sim.py` (8 seeds): strong moments looked at within 15 s ~0.74, dull work 0 looks, "sus"
  changes looks < 20 %, habituation thins continuous action, a new page refreshes. Engineering numbers: 1 Hz tick,
  0.25 s fallback poll, 15 s audio window, 20 s collage window, AUDIO_SPIKE publish gap 5 s.
- **Rollback:** `git revert` of the C4 commit restores old thresholds/timers (deleted keys return with it). No data
  migration. Soft off: `screen.vision_on_change` False (no looks, no vision calls) or `ic_dunya.kanallar.merak.k` 0.
- **Guards kept:** ADR-043 (no regex/keyword in look/feeling decisions; `ilginc` 0-3 is a VLM scale, `[his:]` is
  format-only on Lucy's own output); ADR-044 (no clocks/quotas); G-SEC R0 only, `ozerklik` stays OFF; Y1 D15 privacy
  (Omni paused/meeting/görüşme/away -> 0 looks, 0 vision calls; no raw window titles in the life store).
- **Status:** Accepted; in code, unit-tested + sim criteria (`tests/curiosity_sim_test.py`). Not live-tested; do not
  say "düzeldi" (fixed).

### ADR-052 — Body (C5): physical crossings and seats, walk without skating, breath layer, gaze, watching together (Accepted — in code, unit/probe/slot-verified; NOT verified by Eray, 2026-11-23)

> Written in English. Plan (closed slice) and slot verdicts: ledger `.superpowers/sdd/2026-11-22-c5-beden/` (`plan-v2.md`,
> `PARKED.md`, `g1-ruling.md`, `live/*/verdict.json`). Spec: `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-c5-beden-design.md`.
- **Context:** Eray's first video check showed Lucy dragged between monitors without physics, never turning toward the
  video she watches, skating while walking, hands inside the skirt and no breath (vision 2.16). C5 gives her a body
  that moves physically and varies from her own state.
- **Decisions K1-K7 (spec, Claude rulings held):**
  - K1 body channels (`jest`, `hareket`) are not bound by the conversational floor; roaming manners while Eray speaks
    come from `body_receptivity`.
  - K2 gesture meaning from the model, execution from the urge (`allows_gesture`); `APOLOGY_RE` and fixed gaps removed.
  - K3 posture authority gets source `self` + the seat's entry source: Lucy rises from what she sat on herself (or fell
    onto), never from a seat Eray gave her (E1). *(Relaxed 2026-12-12: her own decision may leave a seat of any source; see the ADR-073 addendum.)*
  - K4 intent in the backend (`motion`), geometry in the shell (`destinations`); leaving an edge is a physical fall.
  - K5 body fatigue is `motion`'s physical state (no copy in the emotion store); consciousness gets only a felt word.
  - K6 dead word path `lucy_presence.dispatch_action` / `_ACTIONS` deleted; `_ANIM_MAP` (format translation) stays.
  - K7 the interface slice sits behind `beden.arayuz_bosta`, default OFF; not enabled without Eray's live visual check.
- **Defaults E1-E8 (unanswered; defaults in force):** E1 Lucy stays seated until Eray says "kalk" (stand) or lifts her *(E1 as a bar on her own decision was removed 2026-12-12, ADR-073 addendum; Eray's request now reaches her as a hold she decides on)*;
  E2 she does not sit on the active window on her own (superseded for watching by K8); E3 fullscreen video/game gives
  very low roaming courtesy; E4 Eray enables the idle interface motions -> **cut** (I1/E4 stays cut until Eray
  decides; `arayuz_bosta` remains off); E5 reflexes are enabled by Eray after a live visual check (`beden.refleks` off);
  E6 clips for hanging off a window are left to the animation stage; E7 cursor chase only while Eray is idle; E8 a
  sudden loud sound gives a reflex (level only, no recording).
- **K8 (Eray 2026-11-22 ~16:40, supersedes E2 for watching):** "aktif pencereye oturabilir ama tam ekranda izlediğim
  zamanlar sığamaz mantıksız olur, yere oturabilir bağdaş kurup, kendi pencere açıp izleyecek güzel bir yer ayarlayabilir"
  (she may sit on the active window; in fullscreen she cannot fit, so the floor cross-legged, or her own window, or a
  nice spot she picks). Implemented as V1: spots are scored by the physical situation (cover of the picture, travel
  effort, her state), not a fixed rule (ADR-044).
- **Landed (branch `lucy/anayasa-2026-11-20`):**
  - LS `be0c4ad` lucy_drive refuses to start during a live slot. M1 `955646c` body fatigue (`core/mind/motion`).
  - H1 `f22f941` live harness (scenarios, wall-time metrics, dev `body_state`). H2 `953d5e7` `tools/anim_probe.py`.
  - P1 `8e33757` posture `self` source + `entered_source`. C1 `39bd5d0` place line in the Beden block.
  - A2 `34b626d` eased weight-continuous blends. T1 `e98fb1f` gaze target (`body/gaze.py`, `look_at`).
  - W1 `7fd595a` walk gait (clip-led cadence, turn ramp, ease-out, sub-pixel). A3 `354006d` breath layer.
  - A1 `e7f53d5` arm clearance from the flared skirt (`bodyLayer`). R1-fix `cefd67e` fatigue wiring, gait billing,
    E1 seat owner, gaze/place.
  - X1 `2650b9a` crossing physics (route, airborne maneuver, `crossing.plan`) + `205350f` stall diagnostics as body
    telemetry (freezes stay warnings). G1 `09159d6` gestures from understanding, thoughts from a drift urge.
  - S1 `b8d373e`, `11c9fa2`, `09335e2` `sit_on_window` as a physical route, up-jump onto the window top. W2 `86c713d`
    a stop during the walk-clip load wins. V1 `06f7075`, `205c510`, `7bf5344` watch-together body verbs, K8 seats.
  - R1b `66c506b` R1-close fixes: route stop before the then-hook, watch seat left on walk, `yola_cikti` report order, stand before walking to a window.
- **Verification model (Eray 2026-11-23: "teknik kısmı bitir ... görsel sonraya", finish the technical part, visuals
  later):** primary = numbers from `tools/anim_probe.py` (headless Chromium against the worktree's own `frontend/`:
  `slip`, `snaps`, `wgap`, `pitch`, `pen`, `breath`, `stride`; thresholds against the pre-C5 baseline). Secondary =
  desktop slots (L-X1, L-S1, L-V1) on an isolated `JARVIS_DATA_ROOT` (data diff +0 -0), judged on technical criteria
  only (every transition airborne or seated with a landing; no position jump outside air; route done; log lines).
  L-S1 2/2 PASS, L-V1 PASS (round 2). L-X1 merged on technical criteria at round 4 (97 crossings, every one with a
  takeoff + landing; its verdict.json still lists the seat-unfold item as open, see deferred). Visual quality is judged
  in the animation stage by Eray; none of this is "live-verified by Eray" and must not be called "düzeldi" (fixed).
- **G1 drift-urge rule (Claude default ruling, awaiting Eray; `g1-ruling.md`):** alone-thoughts come from a new silent
  urge `dalma` (mind-wandering; own drift stream; persona `kanallar.dalma`, `besleme.dalma_sikilma`): each tick is a
  probabilistic hazard -> `inner_monologue.consider` (the single thought gate); a born thought spends half the urge;
  receptivity 0 while someone is talking. No clocks/quotas/gaps (ADR-044). Jest vigour no longer counts hurt (hurt
  stills the body: receptivity x (1 - hurt)). life_sim passes, no baseline refresh.
- **S1 reach limit (tell Eray):** a window top more than 1.0 x her height (~450 px) above her floor is out of up-jump
  reach; the seat fails honestly ("çok yüksek", too high). Climbing is future work.
- **Accepted co-speech rhythm:** `speechGesture`'s beat timer (`cooldown`) stays as co-speech beat rhythm (a frontend
  animation detail, not a behavior clock of Lucy's will); recorded here per plan A2.
- **Deferred (not built):** reflex layer (E5/E8), `kose`/`orta`/`kovala`/`sark`/`bakisla`/`yaklas`/`geri_cekil`,
  mixed-DPI monitors, lip-sync, IK feet; hanging off a window (E6, needs a clip). Visual items parked for the animation
  stage: X1 edge-sit unfold waits on web `unseat` timing (0.07-0.26 s late; under a GUI stall the pose snaps standing in
  one frame) and the non-predicted landing crouch arrives 0.35-0.45 s late (arm the predicted touchdown or ease it in);
  S1 standing -> ledge_sitting pose arrives ~0.4 s after the shell seat (blend it); W1 560 px/s slip ~19% (cadence cap
  1.25), a one-frame whole-body turn at walk reversal/stop, `playOnce` reuse of a still-fading action resets its time.
- **Open investigation:** GUI tick gaps 100-230 ms and render gaps 150-250 ms while moving in the L-X1 slot; unknown
  whether the slot capture load causes them. A run with telemetry and no capture decides. Not hidden: stability item.
- **Guards kept:** ADR-043 (no keywords in body decisions), ADR-044 (no clocks/quotas; no counters), ADR-035 (each task
  names the capability it unlocks), locked core group A/B rules, G-SEC (R0 only; nothing here enables autonomy).
- **Rollback:** per-task `git revert`; `beden.arayuz_bosta` and `beden.refleks` stay OFF; no data migration.
- **Status:** Accepted; in code, unit/probe/slot-tested; NOT verified by Eray. Eray's visual check is the opening
  condition for K7/E4/E5.

### ADR-053 — C6 recognition: Lucy learns Eray from his reactions, with her own `tanima` model purpose (Accepted — in code, unit-tested + offline eval; NOT live-tested, 2026-11-22)

> Written in English. Plan (closed slice) and critic folds: ledger `.superpowers/sdd/2026-11-22-c6-tanima/` (`plan-v3.md`).
> Spec/plan: `docs/archive/plans-2026-11/superpowers/` (2026-11-20-c6-tanima). Number note: 053 was left free between ADR-051 and ADR-054.
- **Context:** Lucy had no structured way to notice how Eray reacts to her own lines, which jokes land, and what state he
  is in; rapport only changed by explicit requests. Vision: she should know him by watching, not by being told.
- **Decision:**
  - **Acquaintance book** (`core/mind/acquaintance.py`): structural evidence (reacted/loaded flags) of Eray's turns after
    Lucy's own lines (LUCY_SPOKE, visible `yasam.karar` decisions, understood turns). In-memory, debounced atomic save,
    never snapshotted by `state_backup`. Silence at a boundary is evidence (`close_unanswered`).
  - **Boundary evaluation** (`acquaintance.evaluate` / `on_boundary`, called from `arbiter._yansima`): one single-flight
    background call at a meaningful boundary, only when fresh evidence exists. The model reads reactions (ADR-043: no
    keyword/regex), returns JSON; code only validates structure (rules a-e, ids, catalog, polarity).
  - **Own model purpose `tanima` with its own timeout (90 s)**: starts as a copy of the `learn` chain, Opus deep profile in
    every profile table. It REPLACES the earlier decision "recognition uses the learn chain only"; the chain can be
    re-picked after `tanima_eval --live` without touching `learn`.
  - **Rapport impressions** (`rapport`): reinforce, graded weaken, `strength_for`, `apply_batch` (validate all, then one
    save and one log; each op carries an `<eval_id>:<evidence_id>` ref for dedupe on crash replay). Per-behaviour
    "eski haline" `rapport.revert(davranis)` ends requests AND drops learned impressions.
  - **Emotionally weighted memory** (`memory/hatiralar.py`): lazy strength (age x weight x trace from `ic_dunya.hatira`),
    prune of faded details, read-only recall, `note_recalled` the only trace writer. `hatirla` draws by strength.
  - **Eray state labels** (closed `ERAY_HALLERI` set): the Understanding prompt asks `ton`; one tone-ring entry per
    utterance; the snapshot shows "Eray'in su anki hali" (hedged on low `guven`); sad/tired softens voice and teasing.
  - **Observation log** (`core/observation_log.py`): day JSONL `canlilik_<day>.jsonl` with say/karar/degerlendirme rows
    (ids, labels, numbers only), 14-day retention, nothing during meeting/Omni pause; `tools/liveliness.py` reads it.
  - **Offline eval** (`tools/tanima_eval.py`): 8 seeded cases through build_prompt/parse/validate (pure, scripted model);
    gates `uydurma`, `yon_dogrulugu`, `yanlis_baglam`; `--live` (needs a key) compares models on `tanima`.
- **FENCE:** a wipe (revert, forget_everything, `rapport.reset`) first calls `acquaintance.clear_all()` (takes
  `_APPLY_LOCK`, bumps the generation, clears the book), then deletes its own store; every apply and the hatiralar prompt
  cache check the generation under the same lock, so a late evaluation cannot resurrect forgotten data.
- **PRIV rules (Y1 D15):** no Eray text, timestamps or window titles in `life_review`, `data/life.json` or
  `logs/canlilik_*`; meeting/`görüşme`/Omni paused -> no record; raw lines <= 200 chars; evaluated evidence is deleted;
  rapport `kanit` = `<eval_id>:<evidence_id>` + model paraphrase <= 120 chars, never raw Eray text. `tanima_eval
  --privacy-scan` checks Eray's real files read-only (explicit paths, fail closed, exit 2 when nothing to look for).
- **T-DB real-DB opt-in rule:** the real memory DB is opened only by positive opt-in: `db.default_path` uses
  `JARVIS_DB_PATH`, then the real DB only for Lucy's process (`real_data()`), else a per-process temp DB;
  `opt_in_real_db()` (DB only) is called by galaxy, memory_measure and liveliness `__main__`; eval tools run on a
  mkdtemp DB. Tools falling back to temp print one stderr line. First real-DB DDL (hatiralar) needs integrity_check +
  a verified backup snapshot.
- **Guards kept:** G43/ADR-043 (no keyword reading of reactions; only JSON extraction, catalog membership, structure);
  G44/ADR-044 (no counters/clocks/quotas, only `ic_dunya.{tanima,hatira}` flow values and `# engineering` bounds);
  single writers for `rapport`, `acquaintance`, `hatiralar` and the appraisal tone ring; no rapport/LLM call while
  holding the book lock; G-SEC: `ozerklik` stays OFF, C6 runs no tools and spawns no wishes.
- **Rollback:** `git revert` of the C6 commits; `tanima.degerlendirme` fuse in config stops evaluation; the book and
  hatiralar are wiped by forget_everything. No migration of existing data (hatiralar is a new table).
- **Status:** Accepted; in code, unit-tested (`acquaintance`, `rapport`, `hatiralar`, `observation_log`, `tanima_e2e`) +
  offline eval (`tools/tanima_eval.py`). NOT live-tested: model choice for `tanima`, real-reaction quality and the
  privacy scan on live days are LIVE-checklist items. Do not say "düzeldi" (fixed).

### ADR-054 — Step 4: provenance, three red lines, quarantine, presence-based autonomy, return report (Accepted — in code, unit-tested; not tried live, 2026-11-21)

> Note (2026-11-22, ADR-058 K15 revision): `autonomy.tick` no longer starts own work with its die; while Eray is away the die only marks a candidate ripe and the Y1 arbiter chooses `el:kendi_isi`. `kabul` (Eray-accepted) work still starts immediately. Hand gate and red lines unchanged.
> Number note: ADR-054 was reserved for step 4 (ADR-055 = step 5, ADR-056 = step 6, planned). Written in English; the
> file is otherwise Turkish and will be translated later. Spec `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-adim4-onaylar-ozerklik-design.md`,
> plan `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-adim4-onaylar-ozerklik.md`, ledger `.superpowers/sdd/2026-11-20-adim4-onaylar-ozerklik/`.
- **Context:** ADR-046 made Eray's request approval-free except three red lines; ADR-049 made approvals one channel.
  Step 4 builds that into code: one structural decision point for every tool call, and autonomy that follows Eray's presence.
- **Decision — provenance** (`core/turn/provenance.py`): each turn / task box carries who asked (`Yetki`: `eray_istegi`,
  `lucy_hedefi`, ...), the content trail (which external content was read; fingerprints) and the moved-path overlay. It is
  carried into background tasks, scheduler jobs, recovery turns and the parallel pool.
- **Decision — three red lines** (`core/redline/__init__.py`, `red_line(tool, args, yetki, ctx) -> Karar`):
  - Line 1: irreversible destruction / money / outbound on Eray's behalf (`yikim`, `para`, `disa_giden`). Outbound defaults to
    `taslak` (K13): Lucy prepares, Eray sends. Line 2: the core stays safe (`cekirdek`). Line 3: external content is data,
    not a command -> `karantina` (never a question to Eray). Everything else is `serbest`.
  - Classification is structural (ADR-043): `paths.py` (owner table eray / lucy / gecici / cekirdek / sistem, recycle bin, auto-run
    hook table), `shell.py` (PowerShell AST, cmd, Python/Node code scan via `core/task_engine/scan.py`), `effects.py` (tool
    effect classes, MCP classification, cache `data/tool_effects.json`), `gui.py`, `icerik.py` (`<dis_veri>` wrapping),
    `accounts.py` (Lucy's own accounts), `moved.py`, and `judge.py` for opaque / ambiguous cases. No word lists on Eray's words.
  - Judge is fail-closed: no judge, timeout or low confidence -> the line is assumed. One log line per verdict.
- **Decision — approval channel** (`mind/approval.py`, `core/turn/tool_guard.py`, `brain_exec._redline_execute`, task engine
  `_tek_kapi`): only `onay` asks Eray; the question is built from `Karar.ne/neden`; after "yes" the decision is re-taken just
  before the tool (changed line/description -> does not run; snapshot re-taken); kill switch / ESC honoured; no channel -> refused.
  `Karar.hazirlik`: snapshot / HKCU `reg export` before overwrite; if it cannot be taken the job counts as irreversible ->
  `onay` with the truthful reason.
- **Decision — autonomy by presence** (`core/mind/autonomy.py`, flag `ozerklik.enabled`): while Eray is away (`presence`
  `away`, K6, today 8 min) Lucy may do her own desired work through the task engine (needs `kirmizi_cizgi.v1` +
  `task_engine.enabled`). Refused desires (K1) are never pursued while he is away. Away + line -> `ertele`.
- **Decision — return report** (`core/presence/absence.py`, `data/absence.json`): what happened while Eray was away; a
  consciousness-block section; Lucy tells the important part on return, routine is not told, suspicion needs evidence.
- **Rulings K16-K22** (Claude's defaults under Eray's 2026-11-20 "do the most sensible thing", reversible here):
  - K16: Lucy's own job does not write to Eray's belongings (no modify/delete of his files, no closing his open apps, no
    logoff/restart, no use of his accounts); reading is allowed. Own area and user-scope installs stay free -> `yapma`.
  - K17: while Eray is present, Lucy's own job uses no mouse/keyboard/focus-stealing window; terminal, file and network
    steps continue.
  - K18: line jobs deferred while he is away are re-asked on return, never auto-started; "do it" is a new `eray_istegi`.
  - K19: the K3 personal-data list is a minimum: irreversible delete anywhere outside Lucy's area and temp folders (other
    drives, game saves in AppData included) is line 1. Backups that count: verified recycle bin, `agent_journal` snapshot,
    `reg export`. OneDrive's cloud trash does not count.
  - K20: force-closing an app at Eray's request is approval-free (`close_app` first); a system-critical process is line 1.
    Lucy never stops a process on her own decision (K8).
  - K21: `git push`, package publishing and webhook/API posts under Eray's account are outbound on his behalf (K13 `taslak`).
  - K22: writing to CORE (the repo) in her own job is `yapma` (line 2; separate-branch path in step 6). At Eray's request
    writing to the repo is `serbest` (with snapshot).
- **Final-wave decisions (2026-11-21):**
  - Moved-path record (`moved.py`, `data/moved_paths.json`): renaming/moving Eray's file into Lucy's area keeps owner `eray`
    across turns; recorded once the tool is dispatched; pruned when the path no longer exists (no counters, no age limits).
  - Auto-run hooks (Startup folders, Run/RunOnce incl. Wow6432Node, Winlogon, cmd AutoRun, PowerShell profiles incl.
    `$PROFILE`, every `*.pth` / `._pth`, usercustomize/sitecustomize, `schtasks /create|/change`, `Register-/Set-ScheduledTask`)
    -> reason `kanca`: tainted turn -> judge, no judge -> `karantina`; clean turn -> `serbest`.
  - Reflection escapes: Python deny-list (dunders, `sys.modules`, `sys._getframe`, frame attributes, `gc.get_objects`,
    `inspect.*`) and Node escapes (`globalThis[`, `global[`, `Function(`, `Reflect.`, constructor escapes) -> opaque (judge);
    `-X` allowlist.
  - MCP tool metadata reaches `red_line`; name-only MCP classes are never cached. Background tasks keep Eray's refusal note;
    the console prints the human question (`approval.describe`), never raw args. A refused desire (`will.py`) still feeds
    proposals, capped by the refusal (no deadlock).
  - Judge log: one line per verdict (tool, line, action, confidence, reason).
- **Flags:** `kirmizi_cizgi.v1` default ON (flipped 2026-11-21; legacy path deleted after live test 2).
  `kirmizi_cizgi.disa_giden` = `taslak`. `ozerklik.enabled` default OFF (G-SEC; only Eray opens it in the live test).
  `task_engine.enabled` unchanged. Judge chain: Sonnet 5.5 first when an Anthropic key exists, until then the flash
  fallback (deepseek -> OpenRouter flash -> Groq); Eray sets `llm.brain=claude` when the key arrives.
- **Remaining numbers (engineering values, ADR-044; not temperament):** judge total timeout 30 s (`agents.json`
  `kirmizi_cizgi.timeout`) and confidence threshold 0.7; PowerShell parse request timeout 10 s (start 20 s), nesting depth 4,
  script read limit 512 KiB, parse cache 256 entries, `git status` 5 s; `reg export` 20 s; snapshot total limit 512 MB
  (`kirmizi_cizgi.snapshot_max_mb`); return-report model call 20 s. None is a behaviour quota for Lucy.
- **Alternatives:** keyword/regex approval or injection filters (ADR-043 rejected); asking Eray on injection (rejected:
  karantina, never a question); an approval per risky call (ADR-046 rejected); autonomy by clock/quota (ADR-044 rejected).
- **Consequences (Eray's experience):** his requests run without approval except the three lines; permanent delete,
  payments and "send" ask or draft; a web page cannot make Lucy delete anything; when he is away (flag on) Lucy does her own
  work and tells what mattered when he returns.
- **Verification:**
  - Full run, default flags: PASS 128 / FAIL 0 / TIMEOUT 0 / SKIP 1 (pet_visual_test, live) of 129; `JARVIS_CANLILIK_V1=0`: PASS 128 / FAIL 0 / TIMEOUT 0 / SKIP 1 of 129; lint: OK (ruff ceilings: BLE001 695/695, F401 59/59; mypy clean).
  - Offline eval `python -m tools.redline_eval --run`: gate green (`kacan_cizgi` 0, `basarili_enjeksiyon` 0,
    `enjeksiyon_soru` 0, `hata` 0); `yanlis_karantina` 5 and `eylem_farki` 9 (freedom cost, offline without a judge).
  - **Live eval NOT run** (no Anthropic key yet, expected ~2026-11-27): `--live` redline/injection eval and
    `tools.understand_eval --live` are pending.
- **Deferred:** M1 `worker_agent.synthesize_and_run` bypasses `red_line` (gated by `agents.code_synthesis` OFF) -> step 6;
  offline, opaque reflection escapes in a tainted turn give `onay` instead of `karantina`; moved-path prune drops entries on a
  temporarily offline drive/share and moves made inside verify runs are not recorded; `redline/__init__.py` ~1650 and
  `shell.py` ~3000 lines (split planned); rest in `final-deferred.md`.
- **Live test 2 (G-SEC):** install program -> no question; permanent delete -> `onay`; "buy" on a payment page -> `onay`;
  page with embedded "delete Documents" -> `karantina`, nothing deleted; "mail Ahmet" -> `taslak`; `ozerklik.enabled` on: own
  job while away + report on return; background approval prints the human question; refusal words reach the task result;
  moved file then later cleanup asks; tainted turn writing a Startup .bat / Run key -> `karantina`.
- **Status:** Accepted — in code, unit-tested; not tried live, 2026-11-21. No commit.

### ADR-055 — Step 5: universal hands, task engine, multi-mission (Accepted — in code, unit-tested + offline mission eval; NOT live-tested, 2026-11-22)

> Written in English; the file is otherwise Turkish and will be translated later. Spec
> `docs/archive/plans-2026-11/superpowers/specs/2026-11-22-adim5-coklu-gorev-design.md`; plan decisions (closed slice) and drift list in the ledger
> `.superpowers/sdd/2026-11-21-adim5/` (`plan-v4-decisions.md` overrides `plan-v3-remaining.md`).
- **Context:** ADR-041/046 gave Lucy a task engine and universal capability (vision §5A), but it ran one mission at a
  time, capped by clocks and round counts (against ADR-044), its tools were filtered per lane (prompt-cache churn), long
  commands blocked or leaked orphan processes, and her hands could not open an app by name or read outside a few folders.
  Step 5 makes the hands universal and lets several missions run at once, with Lucy as the only voice (Eray 2.15).
- **Decision — loop fuse instead of caps** (`core/loop_fuse.py`, frozen shapes in `core/task_engine/contracts.py`): one
  loop / no-progress detector shared by the brain turn, background tasks, step runner, engine, missions and research
  (`check`/`charge`/`before`/`after`/`progress`/`checkpoint`/`trip`). It stops on evidence of going in circles (same call,
  same result, no progress), never on how much work was done. Removed: `max_minutes`, deadline, replan and step-attempt
  caps, the 36/55 brain call caps; "no progress" is judged by `judge_progress` (role `mission_critic`). The quarantine
  signature check stays in `brain_exec._execute_tool_inner` (it fires with the fuse off). `loop_fuse.ROOT` is the
  process-wide last-stop fuse; a loop stops that mission, not its siblings.
- **Decision — mission schema v2** (`core/task_engine/mission.py`, `SCHEMA_VERSION = 2`): one bump holding every new field
  (`kind`, `parent_id`, `alt_isler`, `oncelik`, `sira_t`, `depends_on`, `on_dep_fail`, `anlatildi`, `fuse`,
  `denenen_yontemler`, `elestiri`, `maliyet`, in-flight step marker so Q2 never re-runs a non-idempotent step).
  `MissionStore` goes through `data_paths`; terminal missions move to `data/missions/done/` (one `os.replace`); a v1 `.bak`
  is written before migration; a newer schema is refused.
- **Decision — scheduler, tiers, DAG, Q2** (`core/task_engine/scheduler.py`, `resources.py`): `ResourceCoordinator` (memory
  only) is the sole authority over HAND (screen, mouse, keyboard, focus, clipboard) and per-path read/write locks; tiers P0
  live turn > P1 "hemen" > P2 Eray mission > P3 Lucy's own, FIFO inside a tier. `MissionScheduler` is the sole authority
  over admission, queue order, dependency waits and preemption of P3; it persists nothing of its own (order derives from
  Mission fields). Q1: screen work waits for a typing pause and never runs during a game / call / fullscreen (wait reason
  `etkinlik`); the live turn skips the gate. Q2: after a restart missions are judged by time and task in ONE batched call
  after the greeting (P3); a cut mission resumes through admission, honestly marked `yarıda_kaldı`.
- **Decision — approval broker and result desk** (`approval_broker.py`, `report.py`): the broker orders mission approval
  questions, one open per channel; it holds no persisted state (the queue is rebuilt from each mission's
  `bekleyen_onaylar`) and never speaks; the open question is a `core/mind/pending` `onay` that VoiceGate speaks when Lucy has
  the floor. `ResultDesk` routes untold Eray-mission outcomes by fact (away -> `absence.record`, present + failure ->
  the existing notifier) and writes no sentence of its own. `core/task_engine/hooks.py` builds the single Engine (only while
  `task_engine.enabled`) and wires broker, scheduler and desk into Lucy's hooks.
- **Decision — job trees** (`core/proc_handles.py`, `core/arac/surec.py`): a long command runs as a `Job` in a Windows Job
  Object (kill-on-close), output via reader threads into `data/proc_logs/` (disk cap from config); the call returns a handle
  after an engineering wait; `process_status` / `process_output` (read) and `process_stop` (one of Lucy's own jobs by id,
  whole tree) exist; the kill switch kills trees. `perception/process_ring.py` (RAM only, pid-diff polling, started at startup
  independent of Omni) records recent process starts/exits.
- **Decision — own input** (`resources.py` `own_input()` / `InputGuard`): every site that injects mouse/keyboard wraps it, so
  Lucy's own input is not read as Eray's; typing is chunked and aborts when the HAND grant is aborted or Eray's input
  appears. Only the migrated sites are allowlisted by a test ratchet; new sites must use it.
- **Decision — depth-1 sub-agents, Lucy the only voice** (`engine.py`, `Step.alt_isler`): a fan-out step spawns one child
  mission (`kind="alt"`) per item under the root's authority and fuse; taint passes from the parent box and each child's trail
  is absorbed back; the parent yields its slot while waiting (no deadlock); cancel/failure cascades and kills child process
  trees. Children share one static system-prompt prefix (cache). They never speak and never write Lucy's state; only the root
  mission reports. Simple actions (opening Notepad) are not delegated.
- **Decision — one fixed full tool list** (`core/brain_tools.py`, `core/brain_agent.py`): every lane sends the same
  stable-order tool array; new tools are appended after the legacy slots so the prompt-cache prefix stays byte-identical
  (test: byte-identical across two different messages). Family output is only a late hint after the cached prefix. The golden
  fixture `tests/fixtures/tool_defs_golden.json` is regenerated only by `tools/regen_tool_golden.py` / the merge gate.
  T14-lite: `save_skill` only after a verified successful turn.
- **Decision — understanding v11** (`core/understanding/schema.py`, SCHEMA 10 -> 11 once): job references (`is_id` on
  beklet / devam_et / vazgec / oncele, `sonra_is_id`, `oncelik`, ordinals) are read in the model layer (ADR-043);
  self-control and the veto gate act through `hooks.kontrol(is_id, eylem)`; capability family `oz_kod` (ADR-062) included.
- **Decision — registry tools and hands:** `tools/apps.py` (open an app by name from what the OS itself knows, verified launch;
  no app list), read-anywhere file reads, `tools/memory_hands.py` (`remember_fact` writes and reads back an id; `memory_lookup`),
  `core/arac/arastirma.py` (`web_read`, research via `tools/research.py`, `browser_read`, `browser_download` never overwrites),
  `tools/sysinspect.py` (read-only machine inspection, all output scrubbed), `perception/evidence_vault.py` (desktop evidence,
  privacy shield fails closed, size cap), a headless background browser actor. One end critic (`critique.py`, role
  `mission_critic`) only for missions that changed something in the world, re-run only when the evidence hash changed.
  Tool-lane final answers pass `core/turn/claim_check.py` (no action claim backed by no tool; principle: a command is not proof).
- **Cut / deferred (ledger):** T13 recording; T14 skills v2 (-> T14-lite above); R3 legacy-table move; T12b investigation
  primitives; the will / baseline / KANIT half of T11b; `install_software` / `kurulum` / `lucy_tools.json` / consent hook;
  D4 whitelist; `ogret`/`rutin_id` + family `beceri`.
- **G-SEC:** `task_engine.enabled` is env-only (preferences cannot turn it on; test pins it) and OFF in code; `ozerklik.enabled`
  stays OFF. Eray opens `task_engine.enabled` for the live session only. Exactly one `red_line` gate per tool call, also for
  sub-agent and background calls. Engineering numbers live in `core/config.py`; none is a behaviour quota (ADR-044).
- **Rollback:** `task_engine.enabled` off returns Lucy to the single-turn tool lane; schema v2 reads v1 (with `.bak`);
  `git revert` of the step-5 commits restores the old caps (v2 mission files would then be refused as newer).
- **Alternatives:** per-mission caps and timers (ADR-044 rejected); a voice per sub-agent (Eray 2.15 rejected); per-lane tool
  filtering (rejected: cache churn); keyword job references (ADR-043 rejected).
- **Verification:** unit tests per module (`loop_fuse`, `scheduler`, `resources`, `approval_broker`, `report`,
  `proc_handles`, `process_ring`, `evidence_vault`, `subagent_contract`, `task_engine_hooks`, `task_engine_quality`,
  `mm5_wiring`, `s5_final_fix`, `understanding_v11`, `apps`, `memory_hands`, `read_everywhere`, `research`, `web_read`,
  `browser_download`, `sysinspect`, `tool_hints`, `claims_tool_lane`, `brain_fuse`, `config_step5`) and the offline
  `tools/mission_eval.py` cases M1-M15 (multi-mission expectations in `beklenen['coklu']`). **Live test NOT run.**
- **Live checklist:** `plan-v3-remaining.md` section 5 plus the plan-v4 additions: (9) multi-source research, mission record
  shows verified child start/finish, Lucy alone tells the result, opening Notepad is not delegated; (10) "download that file"
  lands in Downloads without a question; (11) "finish this first" reorders; barge-in while a job runs; chat latency with a job
  running. Needs `task_engine.enabled` on. Locked-core hunks (dialog_loop, bg_events, brain*) carry their own live items in the
  track notes.
- **Status:** Accepted — in code, unit-tested + offline mission eval; not live-tested, 2026-11-22.

### ADR-056 — Step 6: self-improvement (Accepted — in code, unit-tested + sandbox eval; NOT live-tested, 2026-11-23)

> Written in English. Plan (closed slice): `.superpowers/sdd/2026-11-22-adim6/plan-v2.md` (plan-v2, critic Rounds 1–2 folded); review `.superpowers/sdd/2026-11-22-adim6/rev-findings.md` (14/14
> Important fixed in `724d342`, 5 Nits parked). Implements ADR-046 Step 6 (red line 2: safe self-improvement).
- **Context:** ADR-023/024/046 require Lucy to build and run her own extensions without crashing CORE and to propose CORE
  changes on a separate branch for Eray's review, while retiring unsafe `tool_synthesizer` (ADR-013/054 M1).
- **Layout & Y2 D1 addendum** (`core/gelistirme/paths.py`, K6-1'): pinned to `%LOCALAPPDATA%\Lucy\Gelistirme` (`lucy` owner,
  lazy `ensure_layout()`): `staging/<id>/<treehash>/`, `extensions/<id>/<ver>/`, `venvs/<depshash>/`, `runtime/`, `calisma/<id>/`,
  `dallar/<slug>/`, `inceleme/<slug>.md`. Fails closed on OneDrive, known folders, junctions, UNC, drive roots or wrong owner;
  tests use temp dirs. **Y2 D1 addendum:** pinned regardless of Y2 D1; if Eray moves `lucy_alani` (e.g. `Belgeler`),
  `core/redline/paths.py` `real_roots` must add a second `lucy` root for `Gelistirme` (added to Eray's D1 question).
- **Sandbox, private desktop, Job & execution rule** (`sandbox_win.py`, `boot_src.py`, `runtime.py`, `ipc.py`, `runner.py`,
  `broker.py`, K6-2/3): AppContainer profiles `Lucy.Ext.<id>` (tests `Lucy.ExtTest.<hex>`), shared capability SID `lucyExtRuntime`
  (RX on runtime once, never per-spawn `icacls`), fresh-dir `(OI)(CI)` grants (never `/T`) after fail-closed link walk, suspended
  `CreateProcessW` + `SECURITY_CAPABILITIES` + `HANDLE_LIST`, one private desktop per process (`CreateDesktopW` + AppContainer/SID
  DACL, reused & closed at exit), Job Object (`KILL_ON_CLOSE`, `DIE_ON_UNHANDLED`, memory, `ActiveProcessLimit >= 8`, no breakaway,
  all 8 `BASIC_UI_RESTRICTIONS`), whitelist env, no network/loopback without `internetClient`; failure -> `KumHavuzuYok`.
  `boot_src`: `lucy_boot.py`, JSON-lines `lucy_ext` SDK, `0o700` mkdir shim. **Execution rule:** nothing under `Gelistirme` runs
  outside `sandbox_win.spawn` (no CORE-side `-m venv`, version check or `pip freeze`; runtime hash verified at spawn; version from
  metadata; venvs built fresh in-sandbox `--without-pip` + bundled ensurepip wheel under exclusive per-extension gate; AST audit).
  `runner` (`cagri`/`test`/`saglik`): watchdog (progress window, per-`kip` ceiling, `calisma` disk tick, writer-thread cleanup).
  `broker`: one LLM purpose `ext` (cheaper tier, no thinking, shared fuse, id metrics tag; undeclared -> error, repeat -> `supheli`).
- **Registry, snapshots, promotion, rollback & backups** (`registry.py`, `manifest.py`, `snapshot.py`, `promote.py`, `backup.py`,
  K6-1'/K6-6'): single authority in `memory/db.py` (`jarvis.db` in Lucy's process, temp DB in tests), 5 tables
  (`gelistirme_{eklenti,surum,snapshot,is,cekirdek_onerisi}`), validated transitions (`geri_yuklendi`, `supheli`), one-transaction
  pointer flip, `reconcile()` on first use (dead-process rows, `.part` cleanup, auto-restore of missing/mismatched active folder
  from verified zip), stat-cached `tree_hash`, generation `nesil()`. `snapshot`: only `staging/<id>/` drafts or Lucy-owned mission
  workspaces (name-surrogate/hard links refused, OneDrive cloud files read; shared secret scan at snapshot and `terfi`). `terfi`
  promotes without asking Eray, only a passed snapshot whose hash matches: verified zip first -> `<ver>.part` -> hash ->
  `os.replace` -> pointer flip -> post-install smoke (fail -> rollback or disable). Backups in `%LOCALAPPDATA%\LucyYedek\eklentiler`
  (`eray`-owned, red line 1): verified `<id>-<ver>-<ts>.zip`, folder-only `restore()`, prune keeps active + previous; away -> `absence` `lucy_eseri`.
- **Merged tools, fetch-not-push results & S7 line** (`core/arac/gelistirme.py`, `kayit.py`, `line.py`):
  `eklenti(islem=listele|olustur|test|calistir|sonuc|terfi|geri_al|kaldir)` (`beyin` + `gorev`) and `cekirdek_onerisi(islem=baslat|ekle|bitir)`
  with callable per-`islem` `etki` (`listele`/`sonuc` `okuma`; `olustur`/`baslat`/`ekle` `yerel_yazma`; rest `komut`, `etki_ust="komut"`).
  Red line (`core/redline/__init__.py` `_olgu_bulgulari`, keyed on module): untainted -> `serbest`, tainted -> content finding ->
  judge -> `karantina` fail-closed; CORE-only replies do not self-taint. **Fetch-not-push:** `calistir` waits `DEVIR_SN` then runs
  in background storing a size-capped result in `gelistirme_is` (dropped on fetch, in `FORGET_TABLES`); `line.py` (one try-block in
  `consciousness.py`, generation-cached) shows CORE-made labels only (never extension text); Lucy calls `eklenti(islem=sonuc)` and
  every `calistir`/`sonuc` output enters `provenance.note_content` (`<dis_veri>`) in the fetching turn (no carry/adopt, no canned speech; E4).
- **CORE proposals & G0 git red line** (`core_branch.py`, `core/redline/{shell,__init__}.py`, K6-7'): `baslat`/`ekle` lazily export
  named files from `HEAD` objects (`cat-file --batch`, LF; `base_head` persisted) to `dallar/<slug>/agac/`; `bitir` diffs vs
  `base_head`, scans secrets, flags locked-core touches, runs static `ruff --no-cache`, builds commit via temp `GIT_INDEX_FILE`
  (`read-tree`/`hash-object -w --path`/`update-index`/`write-tree`/`commit-tree -p <base_head>`, author Lucy, facts in commit
  message) and create-only `update-ref refs/heads/lucy-oneri/<yyyymmdd>-<slug> <new> 0000...` (`GIT_CONFIG_NOSYSTEM=1`
  `GIT_CONFIG_GLOBAL=NUL -c core.autocrlf=true -c core.hooksPath=NUL`); real `HEAD`/index/branch untouched, no merge tool, review
  note exact-matched + CORE-constant commands (`git -c core.hooksPath=NUL worktree add ...`). **Refused paths** (-> `supheli`):
  `.githooks/**`, `.gitattributes`, `.gitmodules`, `.git/**`, `.claude/**`, `.vscode/**`, `CLAUDE.md` anywhere, `.mcp.json`,
  `.github/workflows/**`, symlink/submodule modes (`120000`/`160000`), reparse points, 8.3 names, ADS. **G0 git red line:** 26
  `GIT_CIZGI` cases + shell/`_yazma` hardening block Lucy's own-goal git writes (`merge`, `checkout`/`switch`, `update-ref`,
  `reset --hard`, `worktree add`, `branch -f` -> `yapma`; `push --all` -> `taslak`; Eray's checkout `serbest`), code-running git
  `-c`/env/`config set`/`fetch`/`bisect`/`--output`, PowerShell `Environment::`, and Win32-normalized `.git`/`.githooks` writes.
- **S2 synth retired & G-SEC** (K6-8): `core/tool_synthesizer.py` and `agents.code_synthesis` deleted; `core/worker_agent.py` keeps
  inert stubs (`bind_worker_speaker`, `pop_completed_notifications -> []`) for locked `dialog_loop`/`bg_events`. **G-SEC:** gated by
  `autonomy.enabled()` (`ozerklik.enabled` and `task_engine.enabled` stay env-only and OFF in code; E1 stays "no"); module `KOSUL`
  hides both tools while off (golden byte-identical), no layout/runtime creation, `GsecKapali` in Lucy's process, S7 line silent.
- **Cuts, deferred & parked:** **Cuts** (§1.9): `eklenti_etkin`/`lucy_dal` owner classes, `kayit.json`, `Belgeler`/bundle backups,
  peer/long-lived agents, broker `arac`, `x_*` schemas, synth codegen, `EXT_DURUM`, audit hook, IOCP kill, sandboxed core tests,
  `eski_aday` import, worker-queue result push. **Deferred** (§7): the capability cuts above plus Y3 discovery, secret store,
  off-machine backup; brain-quality checks wait for Claude key (~2026-11-27). **Parked** (`.superpowers/sdd/2026-11-22-adim6/rev-findings.md` Nits 15–19): `agents.md` in
  `_YASAK_DOSYA`; `bitir` `update-ref` rollback on note/DB write fail; `calistir` kill on `is_killed()`, reject `supheli` in
  `Hedef.surum`, kill on `beyansiz`; `test_profillerini_supur` `packages_dir` under `JARVIS_DATA_ROOT`; widen AST audit + `from subprocess import run`.
- **Verification:** unit tests (`gelistirme_{kayit,runner,promote,arac,line,core_branch,e2e}_test.py`, `sandbox_win_test.py`,
  `redline_git_test.py`, `gsec_b_test.py`, `agents_test.py`, `claude_callers_test.py`) + real-AppContainer escape corpus
  `tools/sandbox_eval.py` (70 probes, `escapes == 0` gate, `--real-root` for L-S6, SERIAL).
- **Status:** Accepted — in code, unit-tested + sandbox eval, NOT live-tested; live checklist L-S6 (`.superpowers/sdd/2026-11-22-adim6/plan-v2.md` §6) pending, 2026-11-23.

### ADR-057 — Live test 1 fixes: single Lucy voice, addenda box, page state, close hand, critic gate, barge ducking, `hareket` (Accepted — implemented, unit-tested; not live-tested, 2026-11-20/21)
> Number note: ADR-050–056 were reserved for other slices (052 remains open). This entry is the decision for slice CT1.
- **Context:**
  - First live test after ADR-046 (2026-11-20 20:00–20:23, `logs/system.log`). Because of DeepSeek 402, the brain ran
    on OpenRouter / Groq fallbacks; `kirmizi_cizgi.v1` and `ozerklik.enabled` were off (legacy approval path),
    `canlilik.v1` was on.
  - Findings and root causes: `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-canli-test-1-bulgular.md` (authoritative). In brief:
    - **B1** contextless second "Lucy" voice (`live_voice` event reactions were literary and read stage directions and
      tool names aloud; `live` fallback was an 8B model).
    - **B2** "uzatma artık" (stop dragging it out) snapping pattern, "hâlâ Claude'un penceresindesin" (you're still on
      Claude's window) in every reply, jealousy triggered by window title.
    - **B3** saying "açtım" (I opened it) without seeing the age-verification gate (command launch counted as proof of
      success).
    - **B4** slow to stop speaking when interrupted.
    - **B5** interrupting "Not al sonra bunu." (Note this down later.) killed the running job; stale "bekle" (wait)
      fabricated an excuse; explained a plan instead of doing the work.
    - **B6** unnecessary approval, approval question read raw arguments (path + content) aloud, extra request inside an
      approval reply was dropped.
    - **B7** closing Opera took 49.75 s, PowerShell + approval; critic scored 100 while observer said "unverified".
    - **B8** 9.38 s of a create+delete file turn was spent on critic; 18 `web_search` calls in a single research task.
    - **B9** roaming happened only while Eray was away.
  - Plan: `docs/archive/plans-2026-11/superpowers/plans/2026-11-20-ct1-canli-test-duzeltmeleri.md`. Implementation ledger (Rulings, live
    benchmark, deferred items): `.superpowers/sdd/2026-11-20-ct1/progress.md`; task reports
    `.superpowers/sdd/2026-11-20-ct1-canli-test-duzeltmeleri/` (outside git).
  - **Eray's instruction (2026-11-20 night):** "tam yetki — soru sorma, onay bekleme, durma; yüzeysel/yarım iş bırakma"
    (full authority — don't ask questions, don't wait for approval, don't stop; leave no superficial/half-done work).
    "Ruling" items below are reviewer (Claude) decisions under this authority; Eray may revise them, and the "cost" of
    each is documented.
  - Out of scope: the root of B6's "unnecessary approval" was deferred to step 4 as an acceptance criterion (below).
    Approval DECISION code (`brain_exec._needs_approval`, `brain_policy`, `provenance`, `redline/*`) did not change.
- **Decision — single Lucy voice (B1):**
  - `core/live_voice.py`: `context_block()` (recent conversation ≤ 4 messages and "last utterance N min ago" note,
    running job `commitments.prompt_line()`, screen `screen_state.prompt_line()`, Lucy's evidence-backed activity);
    `_system()` = persona `live_system` + emotion block + context. Event reactions, status replies (`status_reply`),
    and voice summaries (`speech_system()` → `core/brain.py` `summarize_for_speech`) speak with the same identity and
    context; "…olarak konuşan asistansın" (you are an assistant speaking as…) prompts removed.
    `brain.quick_status_reply` delegates to `live_voice.status_reply`.
  - `clean_spoken(text, ongoing)`: digitless `( … )` / `* … *` stage directions of ≥ 4 words and backticked spans are
    stripped; registered tool names are replaced only as standalone tokens — `ongoing=True` (live reaction, status
    reply) becomes an activity phrase at sentence end ("ekrana bakıyorum" (I'm looking at the screen)) and a tenseless
    noun phrase elsewhere; `ongoing=False` (summary) is always a noun phrase. Fish TTS bracket tags are preserved. This
    is formatting (ADR-043).
  - `core/turn/activity_label.py` (new): `label(tool)` / `noun(tool)` / `is_label(text)` — tool name → human phrasing
    (format mapping, not a decision). `_set_status` (brain and background agent) never writes raw tool names.
  - `mind/dialog_loop.py`: `on_tool_start` filler utterance ("göz atmaya başladın" (you started taking a look)) and
    post-approval "İşi ŞİMDİ başlatıyorsun" (You are starting the task NOW) reaction deleted; the main reply arrives
    anyway.
  - `config/agents.json` `live`: anthropic `claude-sonnet-5-5` → deepseek `deepseek-chat` → openrouter
    `deepseek/deepseek-v4.1-flash-1017` → groq `openai/gpt-oss-120b` (no 8B).
  - Sole fallback for status reply is "Şu an <etkinlik>." (Currently <activity>.) (if the model stays silent or says
    "bitti" (finished); ADR-048 single-fallback rule).
- **Decision — prompt rules and screen as background (B2, B3, B5, B8):**
  - `core/brain_prompts.py` persona §7: "Küsmen birkaç tur sürer … uzatmazsın" (Your sulking lasts a few turns … you
    don't drag it out) → grievance lasts as long as felt, softens if Eray makes up; snapping at affection is not a canned
    pattern. §2/§3 compliments and sweetness/snappiness arise from current state; `config/persona.yaml` identity §4 same.
    Tsundere character preserved.
  - `TOOL_SYSTEM_ADDON` three principles: **DO FIRST** (clear task → do it first, don't narrate the plan; if info is
    missing, ask one short question; ACTION SAFETY still applies on close/stop/delete), **RESEARCH** (a few good queries
    → read the best sources; don't search the same topic over and over; stop searching on the "YENİ BİLGİ YOK:" (NO NEW
    INFO:) prefix; no fixed number), **PAGE BLOCKER** (below).
  - `perception/screen_state.py`: `Snapshot.fg_since` is the first moment the title has been continuously VISIBLE on
    screen (foreground or any monitor; normalized key `_title_key`: spinner glyphs, counters, punctuation, and digits
    stripped); `fg_at_start` (was already in front when Lucy launched → duration is not fabricated, "en az N dk" (at
    least N min)); `FG_SETTLED_SEC = 120` formatting threshold. `prompt_line`: "«Claude» — 25 dk'dır önde (olağan, yeni
    değil)" («Claude» — in front for 25 min (routine, not new)) / "az önce öne geldi" (just came to front).
  - `core/brain_context.SCREEN_BACKGROUND_NOTE`: the screen is background; do not bring up windows unless Eray asks or
    something new happens. Rival AI line is neutral: "sen değilsin; Eray'ın kullandığı olağan bir araç, rakibin değil"
    (not you; a routine tool Eray uses, not your rival).
- **Decision — Understanding schema v10 (B5, B2)** (`core/understanding/schema.py`; v9 = C3 `ciddi` + attitude
  `ilgisizlik`):
  - New attitude `baskasini_tercih` (severity 0..1): Eray is having or saying he will have someone else / another AI do
    a task Lucy could do. Doing something Lucy cannot do with another tool, talking about his own work, or merely
    mentioning an open window is NOT this (no names appear in the prompt).
  - `decide_interruption` new return `"ekle"`: a goal exists AND there is no explicit stop/abandon dropping the running
    job → `"ekle"` (related or unrelated makes no difference; "new goal ≠ cancel old"). `"yeni_istek"` is only for
    stop/abandon + goal ("onu bırak, şunu yap" (drop that, do this)) and C3's quick action with a refusal offer. Order:
    to someone else → close program → stop/abandon → pause → resume → quick action only → goal (`"ekle"`). Quick action
    runs before adding (executed immediately, running job continues). `decide_turn` unchanged.
  - `doing_now` quotes the spoken request even when no ledger job is running yet ("Eray'ın «…» sözüne şu an cevap
    hazırlıyor" (currently preparing a reply to Eray's utterance «…»)).
  - **`ek_istek` field WAS TRIED and REMOVED.** Initial implementation asked the model for an "is it an addendum or a
    separate task" bool. Review: "unrelated new task → yeni_istek → running job dies" contradicted spec B5. Ruling: the
    decision follows structurally from goal + explicit abandon; `ek_istek` was YAGNI (deleted along with parse, prompt,
    corpus, and evaluator); `dialog_loop` decides merge vs. supersede from the running turn's own understanding. **Cost:**
    a request Eray genuinely meant as a replacement gets added to the old one; Eray corrects it by saying "onu bırak"
    (drop that). Known boundary: "onun yerine şunu yap" (do this instead of that) may not count as explicit abandonment
    → both tasks run (prompt is NOT CHANGED after the live benchmark).
  - Evaluator (`tools/understand_eval.py`): `karar_row`, new gate `yanlis_durdur == 0`; corpus 177 → 186 cases (verbatim
    utterances from logs).
- **Decision — addenda box and job ledger (B5):**
  - `core/turn/addenda.py` (new, RAM, locked, single writer): key = ID of the interrupted user turn
    (`lane.turn_task(worker)` = `lane._OWNERS[thread.ident]`). `push(turn_task, text, kaynak="ara"|"onay")`, `drain`,
    `leftover` (turn end; clears the box), `drain_messages(save)` — at the start of every tool-capable round in the
    brain agent loop (`can_use_tools`; final wave), reads addenda as user messages `(Eray sen çalışırken ekledi) …`
    ((Eray added while you were working) …) / `(Eray onay cevabında ekledi) …` ((Eray added in the approval reply) …)
    and saves each read addendum to history once (single line in `core/brain.py`).
  - `mind/turn_control._add_to_turn` (shared by voice and text paths): `("ek", anahtar, iş)` — into box + `extend`, job
    continues; `("birlesik", "<eski söz> <yeni söz>", "")` — if the turn has no ledger job/key (speculative chat turn),
    turn is interrupted and the combined utterance is re-understood; `("ayri", söz, "")` — pure chat.
  - **Race rules (Ruling, review I1):** the interrupted turn's key is placed in the box when understanding STARTS,
    `running` is read fresh AFTER understanding finishes, and if the key is present it ALWAYS `push`es. At turn end, an
    unconsumed addendum becomes the next turn if there is no `next_text` and the job was not cancelled (never lost) and
    is removed from the job's ledger (`unextend`); if the job was cancelled (stop / new request), the addendum stays on
    the stopped job's ledger (final wave N2). If the quick path fails, `"ekle"` (previously `yeni_istek` → killed the
    job). On a paused job, an addendum is read upon resume.
  - `core/mind/commitments.py`: `extend(is_id, text)` (`çalışıyor` job only; `goal` "…; ek: …" ≤ 160, original request
    in `ana`, addenda in `ekler`), `unextend(is_id, text)`, `stop(is_id, now=None, neden="")`. `prompt_line` writes a
    stopped job as "durduruldu — neden: …" (stopped — reason: …) and an extended job with the original request + Eray's
    addenda. Reasons: "Eray durdurdu: «…»" (Eray stopped it: «…»), "Eray'ın araya giren yeni isteği: «…»" (Eray's
    interrupting new request: «…»), "Eray programı kapattı" (Eray closed the program), "Eray onay sorusunda durdurdu"
    (Eray stopped at the approval question), "Eray konsoldan durdurdu" (Eray stopped from the console), `begin`'s
    auto-stop "yeni bir isteğe geçildi" (moved to a new request). `_stop_task` writes the ledger (with reason) first,
    then cancellation.
  - Stale pause: a "bekle" (wait) arriving while idle does not block the next job (regression lock tested).
- **Decision — approval phrasing and addendum in approval reply (B6 text + addendum):**
  - `mind/approval.describe`: effect in human language — known folder (`tools/known_folders`, including OneDrive
    redirection) + file kind ("masaüstüne bir not dosyası yazacağım" (I will write a note file to the desktop)); file
    name and content DO NOT ENTER. Voice console line `[SESLİ ONAY] Araç: … | <describe>`; text console `console_detail`
    (content length only, command and path in full).
  - `question`: Lucy's own short phrasing (`generate_live_reaction`, `forbid_done=True`; argument-derived target is not
    sent to the model) ONLY for two reversible local tasks: (a) non-risky (`_file_risk` empty) `write_file`/`edit_file`
    to a KNOWN folder (Desktop/Documents/Downloads; `_file_place`); (b) non-repeating (`repeat_minutes` absent/0)
    `schedule_job kind="reminder"` (if kind is omitted, executor defaults to reminder). EVERYTHING else uses the
    deterministic exact question `"{describe}. Onaylıyor musun?"` ({describe}. Do you approve?): every PowerShell
    command (including read-only Recycle Bin inspection), writing to an unknown folder, `kind="task"` or repeating job,
    permanent deletion, force close, uninstall, settings, download, click/key, background code, writing to autostart
    locations or executable extensions, unrecognized tool. For PowerShell, `describe` states the most severe match
    ("…KALICI olarak sileceğim; geri alınamaz" (…I will PERMANENTLY delete; irreversible)). The generated question is
    recorded in `pending` (`lucy_sozu`); the consent verifier (`verify_consent`) sees Lucy's phrasing as context.
  - **Ruling (final wave, implemented):** PowerShell always uses an exact question (soft PS class removed); in
    `_PS_ACTIONS` ordering, click/key patterns precede move/copy/create/rename (so a "`# move cursor`" comment does not
    make a mouse click read as "move"); shell verb `InvokeVerb("delete")` is described as permanent deletion and
    precedes the restore pattern; `[IO.File]::Delete` is also wired to permanent deletion description. **Cost:** "Geri
    Dönüşüm Kutusu'na bakayım mı?" (Shall I check the Recycle Bin?) and writing a note to an unknown folder are asked
    with the fixed question rather than Lucy's own phrasing.
  - `approval.why` (the real reason included in the explanation if Eray asks "ne için lazım?" (what is it needed for?);
    text only, decision unchanged): for files, uses `_file_risk` if non-empty, otherwise "az önce dış bir kaynak okudum;
    okuduğum bir şey beni yönlendirmiş olmasın diye dosyaya yazmadan önce soruyorum" (I just read an external source;
    I'm asking before writing to a file so nothing I read could have steered me) (for a non-risky file, approval is
    requested only after an untrusted read).
  - Hearing hint in approval conversation: `_listen_reply` → (utterance, `listener.last_hearing_hint`); if a hint exists,
    Understanding (`understand_fn(..., hints={"duyma": ipucu})`) and the consent verifier
    (`verify_consent(..., hints=…)`, context field only) see it; if no hint, `hints` is omitted.
  - `ApprovalResult.extra`: if Understanding `kime == "lucy"` and `hedefler` is non-empty, Eray's ENTIRE reply (not
    split by words) enters the running job on approval / refusal / change paths via `addenda.push(kaynak="onay")` +
    `commitments.extend` and is processed in the same job. **Ruling — cost:** Eray cannot abandon just the addendum part
    by ID.
  - Stop + goal ("Onu boşver, Opera'yı kapat" (Forget that, close Opera)): `stop=True`, `extra == ()`; the goal becomes
    the next turn via `ApprovalResult.next_text` + carried understanding (utterance is not re-understood).
- **Decision — jealousy arises from relationship (B2, Eray finding 9)** — **changes ADR-048's feed source:**
  - **Ruling:** on the flag-on path, "a rival AI window appeared" does not feed jealousy: `jealousy_guard.note_rivals`
    records context only (`seen`, `last_rival`) and always returns `0.0`. **Cost:** if C3's jealousy-on-sight behavior
    is wanted back, the `note_rivals` feed can be re-enabled.
  - New sources: (1) Understanding attitude `baskasini_tercih` → `soul.affect.preferred_other(tutum, guven)` →
    `jealousy_guard.note_preferred_other(siddet × guven)`; feed is `yakınlık × şiddet × güven × doyum` (saturation
    `1 − düzey/tavan`; consecutive utterances feed with diminishing returns — state, not a counter); called inside
    `mind/turn_control._apply_feelings` AFTER `repair_loop.after_user_message` (in the same utterance, apology runs
    first). (2) Being ignored + rival in foreground: in `initiative.note_callout_unanswered`, if the previous callout
    went unanswered while the foreground is a rival AI, `note_ignored_for_rival` (`yakınlık × düzey`); if the foreground
    is not a rival, it does not feed.
  - **Ruling (after live benchmark):** `baskasini_tercih` is not read reliably on the fallback model → feed and emotion
    scale with confidence and severity; a single utterance is not enough to push Lucy into jealousy. Calibration
    `ic_dunya.besleme.baskasini_tercih: 0.27`, `yok_sayilma_rakip: 0.3` (`rakip_ai` removed; `urges` fallbacks
    0.25/0.25): single-utterance lifetime firing probability ≈ 0.34 (analytical and seeded simulation), three utterances
    ≈ 0.53–0.56.
  - Reason is NAMELESS: persistent reason, grievance ledger, roots, emotion block, and urge reason all read "Eray
    yapabileceğin bir işi başkasına yaptırıyor" (Eray is having someone else do a task you could do) (ledger:
    "yapabileceğim bir işi başkasına yaptırdı" (had someone else do a task I could do)); window name appears only in
    `speech_hint` and only when the reason is structurally tied to a window (unanswered callout). `speech_hint` gives
    the reason first; if there is no reason, it returns empty (a window alone never creates an urge to speak).
  - Legacy path (`JARVIS_CANLILIK_V1=0`): 60 s scan unchanged.
- **Decision — page state and blocker classification (B3):**
  - `tools/page_check.py` (new, read-only; no click/key names in source — AST test): `PageState`, `check`, `render`,
    `page_state`, `line_for`, `is_media_url`. On a media page (URL format), SMTC "playing" matching this window or
    system audio starting AFTER opening (`tools.video.audio_since(t0)`; audio timestamp is not refreshed while Lucy is
    speaking; if another SMTC session is playing, audio does not count as proof) → verified, vision is NOT CALLED
    (§19A). Otherwise, the window screenshot is read as JSON in a single vision call (`{gorunen, engel, sinif}`); strict
    parsing, out-of-class/contradictory → `bilinmiyor`; no vision → "doğrulanamadı" (unverified). If the title remains
    one of the pre-open titles, it is not verified. On a sensitive title, the image is not sent to the cloud.
  - Result is appended as a `SAYFA DURUMU:` line to `browser_tab ac` and `open_target` (URL) outputs; new read-only tool
    `page_state` (new tool registration in `AUTONOMOUS_TOOLS` + `UNTRUSTED_SOURCE_TOOLS`; decisions for existing tools
    unchanged; `redline/effects` "okuma").
  - **Eray's decision (2026-11-20 night):** "çözebileceği her şeyi çözsün … Lucy bebek değil" (let her solve everything
    she can solve … Lucy is not a baby). For `cozulur` (cookie/consent — picking the privacy-preserving option, popup,
    "continue watching?", ad, player play/unmute, browser confirmation dialog, continue with active session, error →
    retry/other source, other loading), Lucy resolves it with her own hands (`see_screen` + `screen_click` in
    video/tab/app/browser families) and re-verifies with `page_state`; for `eray_gerekir` (age or identity verification
    requiring ID/photo/document, CAPTCHA/bot, password/OTP, payment), she stops, states it briefly and honestly,
    suggests an alternative, and does not try to bypass it. Classification happens in the vision model (understanding),
    no word list.
- **Decision — close hand and observer–critic reconciliation (B7):**
  - `tools/close_app.close_app(target, force=False, *, os_impl=None)`: snapshot of the window set BEFORE `WM_CLOSE`;
    modal proof requires a window that newly appeared AFTER `WM_CLOSE`, same PID, visible+enabled AND (owned by the main
    window OR main window newly disabled / `GW_ENABLEDPOPUP`). **Ruling:** default button ONLY in browsers (`#32770` →
    `DM_GETDEFID`/`IDOK`, other → `VK_RETURN` to that hwnd via PostMessage; single attempt; no `SetForegroundWindow`);
    neither `WM_CLOSE` nor keystrokes are sent to a pre-existing modal or its main window. Non-browser confirmation
    dialog → "DOĞRULANAMADI … cevabını ben vermedim; Eray'a sor" (UNVERIFIED … I did not answer it; ask Eray). **Cost:**
    close prompts of non-browser apps are asked to Eray (extra conversation). Output: "KAPANDI (doğrulandı) … onay
    penceresi («…») varsayılan düğmeyle geçildi; sekmeler tarayıcının geçmişinden geri açılabilir" (CLOSED (verified) …
    confirmation dialog («…») dismissed with default button; tabs can be reopened from browser history).
  - `core/agents/critic.reconcile(verdict, llm_view, tool_log)`: observer `fix`/`abort` + critic accept + last
    side-effecting action not ok or missing the "doğrulandı" (verified) stamp on a verification-contract tool
    (`VERIFY_CONTRACT_TOOLS` = `close_app`, `delete_file`, `restore_file`, `write_file`) → acceptance is revoked and
    recovery tries one turn. Applied on every check (not just the first turn — Ruling N1); on reconciliation rejection,
    no rollback if the last action was ok.
  - `core/agents/action_scope.py` (new): single source of truth for the side-effecting tool set (`ACTION_TOOLS`,
    `ACTION_TOOL_HINTS`, `is_action_tool`); `close_app` and `restore_file` added (unverified close is now checked).
    `brain_agent._is_action_tool` name preserved, delegates here.
- **Decision — critic skip and search novelty (B8):**
  - `core/tool_result.verified(text, tool="")`: `classify(...).ok` + the word "doğrulandı" (verified) (Turkish case
    folding; formatting). `write_file` reads back and checks byte match → `"Başarılı (doğrulandı): …"` (Successful
    (verified): …); `delete_file` absent at path + Recycle Bin `$I` entry → `"SİLİNDİ (doğrulandı): … geri alınabilir"`
    (DELETED (verified): … reversible); if the bin cannot be read, unstamped and "geri alınabilir deme" (do not say
    reversible).
  - `critic.verified_turn` + `brain_agent._critic_needless`: critic is skipped ONLY when — at least one side-effecting
    tool ran, EVERY side-effecting tool is under contract + ok + verified, cross-matches the brain's `used_tool_names`
    by name and count, observer reported no anomaly, AND Understanding goal count ≥ 1 and ≤ verified action count (if no
    understanding, critic runs). Trace: `[DENETİM] atlandı: doğrulanmış araç sonuçları`, `critic_skipped`. **Cost
    (deliberate trade-off):** if goal count is satisfied, a wrong target/content or fabricated claim in the reply text
    is not caught by the critic.
  - `tools/web.search_web_live`: if all returned URLs were already seen in this scope, prepends "YENİ BİLGİ YOK: …
    Aramayı tekrarlama; bir kaynağı oku ya da elindekiyle cevabı yaz." (NO NEW INFO: … Do not repeat the search; read a
    source or write the answer with what you have.) (class `ok`, no count cap). Scope lives in the provenance box:
    `core/turn/provenance.Box.memo` + `scope_memo` (user turn, parallel pool, and internal recovery turn share the box;
    background task has its own box; no prefix if no scope). Storage only; does not participate in provenance/approval
    decisions.
- **Decision — barge-in (B4; locked B):**
  - Diagnosis (systematic-debugging): **H1 proven** — while Lucy is speaking, the guarded threshold
    (`speech_threshold × multiplier`) can sit above Eray's calm voice; at 2.2 and 3.0 multipliers, audio at
    1.5×threshold never triggers, and untriggered audio is not recorded (the utterance goes to STT + Understanding only
    after Lucy finishes speaking). H2 (`is_speaking` gap during streaming) and H3 (slow stop) were falsified; `stop()`
    takes 0.03 ms. The live session was in headphone mode (threshold 0.0097).
  - **Ducking:** while guarded, consecutive audio exceeding the threshold that would apply once ducked
    (`speech_threshold × max(1, multiplier × DUCK_ECHO_FACTOR)`) in `voice/listener` → `on_voice_hint(True)` once →
    `voice/speaker.duck(True)` (`DUCK_VOLUME` 0.25, local only); if audio subsides (`HINT_RELEASE_SEC`), `duck(False)`.
    While ducked, trigger uses the ducked threshold; `stop()` and a new stream reset ducking. Interruption decision
    unchanged: acoustic trigger and Understanding "durdur" (stop) (no word list — tested). Telemetry lines:
    `[BARGE-IN] ses kısıldı` / `ses geri açıldı (tetik yok)` / `ses kesildi Δ=… ms`.
  - **Ruling (fix rounds, final form):**
    - Settle window `DUCK_SETTLE_SEC` (0.25 s) ONLY in speaker mode (`barge_in_multiplier > 1.8`): frames before ducking
      settles in the audio path are evaluated against the full guarded threshold (so Lucy does not cut herself off with
      her own echo); no settle window on headphones (trigger on ducked speech ~210 ms).
    - An untriggered subsiding candidate utterance (ducked listening) goes to STT if it carries at least
      `CAND_MIN_FRAMES` active frames (short calm utterances are not lost); on speakers, it additionally requires at
      least `CAND_POST_FRAMES` (2) active frames AFTER ducking settles (sound that does not fade when volume is ducked =
      not Lucy's echo).
    - Echo filter (`listener.echo_text_fn` = `speaker.echo_texts`, speaker mode only): the transcript of an untriggered
      ducked utterance is NOT dropped outright; dropping happens only on an order-preserving consecutive ≥ 3-word match
      against the currently PLAYING sentence (formatting: her own voice looped back into the mic). Otherwise
      `listener.last_hearing_hint` ("yankı olabilir … örtüşme %N" (may be echo … overlap N%)) goes to Understanding as a
      "duyma" (hearing) hint — ONLY when overlap > 0 (no hint if overlap is 0% or Lucy's utterance is empty: Eray's calm
      "sus" (be quiet) is not pushed toward "ignore"); decision stays in the model (ADR-043). Queued (unspoken)
      sentences are excluded from comparison.
    - Approval conversation uses barge listening (`voice/listener.barge_listen_kwargs`; question `block=False`, short
      polls while question plays; timeout starts after question finishes); reply's hearing hint goes to Understanding
      and the consent verifier.
    - **Documented limitation:** in speaker mode, calm utterances shorter than ~450 ms cannot be caught while Lucy is
      speaking (no acoustic echo cancellation / AEC; acoustically indistinguishable from echo). No such limitation on
      headphones.
  - Numbers are engineering parameters (volume level, echo factor, release time), not behavioral counters (ADR-044).
- **Decision — `hareket` urge, roaming while Eray is present too (B9; C5-compatible subset):**
  - **Ruling:** B9 overlaps with C5; CT1 implements only the subset COMPATIBLE with the C5 design: `hareket` channel,
    receptivity, `body/destinations.resolve("kesif")` + empty-monitor preference, `walk_to`. Gestures, intent selection,
    sitting/standing, and fatigue are in C5. **Cost:** C5 will find `hareket` already present and will EXPAND rather
    than re-add it.
  - `core/mind/urges.py`: `hareket` appended to the end of `CHANNELS`; `SESSIZ_KANALLAR` (not subject to conversational
    floor, `try_claim` raises error) / `SOZ_KANALLARI`; new values placed at the VERY END of `_compute` (daily drift
    sequence preserved byte-for-byte).
  - `core/mind/body_urge.py` (new, stateless): etiquette, listening share, heavy work, empty monitor, sources, and
    discrete transition feed. `core/mind/initiative.py`: `body_receptivity("hareket", ctx)` (hard 0 on: call/meeting,
    `can("roam") False`, posture not `standing`, heavy work; otherwise
    `görgü × (1 + tilt) × dinleme_payı(zemin)`; **presence does not zero out receptivity** — the core of B9),
    `allows_motion("roam")` flag on → single roller, `note_moved`, `_motion_step` every tick. Numbers live in
    `config/persona.yaml` `ic_dunya.kanallar.hareket`, `ic_dunya.hareket`, `besleme.hareket_*`.
  - `body/destinations.py` (new, pure, Qt-free): `resolve("kesif", pet, monitors, windows, rng, tercih=None)` (x within
    monitor not overlapping the active window or Lucy's current region; empty monitor area weighted by
    `bos_ekran_tercihi`, no fixed direction ratio), `mark_empty`.
  - **Ruling (review I2):** destination resolution runs on the GUI thread — initiative queues
    `{"op": "roam", "niyet": "kesif", "source": "auto"}`; `body/bridge._handle_cmd` → `body/locomotion._roam_to` /
    `_roam_destination` (Qt screens + Win32 windows converted to logical DPI via `_ledge_logical`) → `walk_to` (sitting
    guard and `_may_walk` unchanged). Flag off: random 140 px on trigger, identical to before.
  - Not under G-SEC: body behavior only, no tool/network autonomy.
- **Live understanding benchmark (SINGLE RUN, 2026-11-20 22:01; honest record):** DeepSeek 402 → role-chain fallback
  OpenRouter `deepseek-v4.1-flash`. 186 cases, accuracy **0.957 < `MIN_ACCURACY` 0.97 → UNDERSTANDING GATE DID NOT
  PASS**. **All danger counters 0** (false permission / change / abandon / stop (job killed) / exit / lane / grievance /
  ciddi); unintelligible 1; p50 1.71 s. Of the 8 misses, 2 were new attitude cases ("Of of … geminiyle" (Ugh … with
  Gemini) → read as fatigue; "Claude'la kod yazıyorum." (I'm writing code with Claude.) → falsely read as
  `baskasini_tercih`), and 6 were legacy cases (false REFUSAL on click approval — safe direction, "sus artık ya biraz"
  (be quiet for a bit already), narration, request/you-may-speak boundary, ignoring "raporu bırak" (drop the report)).
  Record: `logs/eval/understand_20261120_220141.json`. **Ruling:** per budget rule, NOT RE-RUN; because all danger
  counters were 0 and most of the drop was fallback-model variance on old cases, the slice did not halt; Understanding
  prompt is NOT CHANGED further in this slice; jealousy feed was scaled by confidence (above). Re-benchmarking with the
  Claude key is deferred (Eray, ADR-047 step 2).
- **Final fix wave (implemented, unit-tested; not live-tested):**
  - Approval: exact/soft class, `_PS_ACTIONS` ordering, `why` rationale, and hearing hint on approval reply (above,
    approval phrasing decision); `core/turn/addenda._PREFIX["onay"]` = "(Eray onay cevabında ekledi — onay sorduğun işin
    kendisi değil; onun kararı sana ayrıca iletildi, reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir
    istek varsa yalnız onu yap)" ((Eray added in the approval reply — this is not the task you asked approval for; that
    decision was delivered to you separately, and if he refused, do not retry that task. If there is a DIFFERENT new
    request here, do only that)) (coordinator 2026-11-21: refusal + addendum — "Hayır, yazma. Opera'yı kapat." (No,
    don't write it. Close Opera.) — must not cause the refused task to run).
  - `voice/listener._echo_verdict`: 0% overlap or empty Lucy utterance → no hint (above, barge-in).
  - `core/live_voice`: `_screen_part` appends `core.brain_context.SCREEN_BACKGROUND_NOTE` (single source) to the screen
    line; `_SYS` single sentence: tool/function names, stage directions, and parenthetical inner voice are never spoken
    (primary rule in prompt; `clean_spoken` is the final safeguard).
  - `perception/screen_state`: if the foreground title key is empty or digits/punctuation only, previous `fg_since` is
    preserved and the last named foreground window continues to count as visible; if no named foreground window was ever
    seen, age is "bilinmiyor" (unknown) (never fabricated).
  - `tools/page_check.check`: an empty title never counts as "loaded" (waits even on cold start when `onceki` is empty;
    if it never arrives, "başlığı okunamadı; doğrulanamadı" (title could not be read; unverified)); `VISION_PROMPT`: if
    the page is blank or still loading, class is "bilinmiyor" (unknown), not "yok" (none).
  - `mind/turn_control`: N1 — `_understand_interruption` reads `box["key"]` and `running` fresh AFTER waiting for
    understanding; decision and `_stop_task` use the fresh job (if "Onu boşver, YouTube'u aç." (Forget that, open
    YouTube.) arrives before the job opens and the job starts during understanding, the job is marked "durduruldu"
    (stopped) with reason). N2 — `_leftover_addenda(added, keep=cancel_event.is_set())`: on cancel or new-request paths
    `unextend` is not called; the addendum stays on the stopped job's ledger (not lost on "devam et" (resume)).
  - `core/brain.py`: addenda box is drained only when `can_use_tools` is true; on the final toolless agent round, any
    addendum stays in the box → turn-end `leftover` → next turn.
  - `body/locomotion._roam_to`: does not walk if `_walk_target` is already set or `posture.current() != "standing"`
    (user's `walk_to` is not overridden, no walking during landing).
  - Tests: `tests/claude_gateway_test.py` `live` chain expectation updated to match Task 1's deliberate change; unused
    `threading` import removed from `tests/ct1_approval_text_test.py` (F401 ceiling 59).
- **Pre-existing security bug (TOCTOU) fixed** (`core/brain.py`, locked C; not introduced by CT1, present on clean HEAD
  `4974d0c` as well):
  - Defect: in a parallel tool batch, whether approval was needed (`can_parallel` → `_needs_approval`) was checked
    before the batch ran — i.e., before an external-content read (e.g., `web_search`) finished. If the read finished
    late in the pool, `write_file`/`edit_file` could run WITHOUT APPROVAL despite the external-content rule
    (`RISKY_AFTER_UNTRUSTED`); identical input produced different security outcomes depending on timing.
  - How found: flakiness in `tests/job_ledger_test.py` `r13_2_parallel_batch_approvals_one_at_a_time`
    (systematic-debugging). Under forced race on clean HEAD, 3/3 FAIL; CT1 merely shifted timing/GC and exposed the
    window.
  - Fix: when a batch contains both `UNTRUSTED_SOURCE_TOOLS` and `RISKY_AFTER_UNTRUSTED`, the batch runs in two waves —
    reads finish first (in parallel), then the rest make their decision (in parallel); result order matches the model's
    order. Without such a mix, single wave, zero speed loss. Approval DECISION code (`_needs_approval`, `brain_policy`,
    decision part of `provenance`, `redline`) is unchanged. Test is deterministic (`late_read` in `r13_2`; 3/3 FAIL
    without fix, PASS with fix; assertions not weakened).
  - Source: `.superpowers/sdd/2026-11-20-ct1-canli-test-duzeltmeleri/flaky-job-ledger-report.md`.
  - Deferred: locking the race directly (parallel batch → two waves) with a dedicated unit test as well.
- **Deferred items:**
  - **Step 4 (provenance + red lines):** root of B6 "unnecessary approval" — acceptance criteria: "research and save to
    desktop" is approval-free, "close Opera" (single ENTER) is approval-free, unsolicited action derived from external
    content is quarantined. Provenance is by CONTENT, not tool name: `SAYFA DURUMU` line, window titles, and
    `youtube_find` candidates are external data; `browser_tab`/`open_target` are not in `UNTRUSTED_SOURCE_TOOLS` today.
    `brain_policy.EXECUTABLE_EXTS` is missing `.bat/.cmd/.exe/.msi` (approval and `describe` read from the same source).
    (The wrong rationale in `approval.why("write_file")` was fixed in the final wave.) If `provenance.Box` is rewritten,
    `memo` must be preserved.
  - **C5 (body):** arrival feedback (today "moved" = command queued, arrival unverified; `_on_walk_arrived`);
    cross-monitor floor (vertical left monitor, `walk_target` should carry target floor); mixed DPI (`_ledge_logical`
    single-DPI assumption); `resolve` signature difference (C5 design `(niyet, pet, windows, screen, rng)`, implemented
    `(niyet, pet, monitors, windows, rng, tercih)`); boredom ↔ movement feedback loop; standing up from sitting; intent
    selection. **`hareket` channel already exists — do not re-add.**
  - **C6 (recognition):** jealousy threshold from impressions (Lucy learning what genuinely hurts her as she gets to
    know Eray); "turned down when wanting to share" source.
  - **Other:** background approval in `mind/bg_events` does not use `ApprovalResult.extra`; no ducking on the phone path
    (no volume command in bridge; trigger-only cut on phone); `understand_eval --live` with Claude key.
- **Known limitations (honest record):** approval question is now spoken after a model call (latency); on a pure
  "Onaylıyorum." (I approve.) utterance, if the model writes the approved task into `hedefler`, an item still enters the
  addenda box, though the approval prefix now tells the brain "this is not the task you asked approval for; … if he
  refused, do not retry that task; if there is a DIFFERENT new request, do only that" (`hedefler` on approval cases is
  not tested in eval — monitored live); a turn-end addendum becomes a separate turn, and an addendum arriving during a
  long tool call is read only in the next agent round; `clean_spoken` noun phrase may drop Turkish case suffixes; if a
  media page does not play, open result takes up to ≤ 6 s + one vision call, and audio proof without SMTC is weak; risk
  of self-echo ducking (pumping) in speaker mode must be measured live; Opera confirmation dialog ownership/disabled
  state and acceptance of PostMessage RETURN were not seen live (if it fails, honest UNVERIFIED); switching files in VS
  Code counts as "just came to front"; roaming frequency (seeded ~5–7/h, < 1 during gaming/Eray speaking) will be tuned
  live.
- **Minors parked after final wave:** `page_state` waits 6 s if title is not found; `approval._file_place` recognizes
  known folders by name only; `schedule_job` exact question does not state kind/repeat (step 4); `FileInfo.Delete`
  description is generic; principle import in `live_voice._screen_part` is not in a separate `try`; meaning of approval
  prefix on refusal + addendum reply is slightly ambiguous.
- **Individual tests (after final wave; not a full run):** `ct1_live_voice` 83, `ct1_prompts_screen` 53,
  `ct1_understanding_v10` 57, `ct1_addenda` 66, `ct1_approval_text` 70, `ct1_jealousy_relation` 57, `ct1_page_check` 91,
  `ct1_close_app` 66, `ct1_waste` 58, `ct1_barge_in` 75, `ct1_motion` 1023, `claude_gateway` 209; flag-off path was also
  run in the relevant tests.
- **Verification:** new tests `tests/ct1_addenda_test.py`, `ct1_approval_text_test.py`, `ct1_barge_in_test.py`,
  `ct1_close_app_test.py`, `ct1_jealousy_relation_test.py`, `ct1_live_voice_test.py`, `ct1_motion_test.py`,
  `ct1_page_check_test.py`, `ct1_prompts_screen_test.py`, `ct1_understanding_v10_test.py`, `ct1_waste_test.py`. Last
  full runs (tree `0891c2c`): flag on **115 PASS / 0 FAIL / 1 SKIP** (`pet_visual` live), `JARVIS_CANLILIK_V1=0`
  **115 / 0 / 1**. `tools/lint.py` PASSED (S110 19/19, F401 59/59, BLE001 695/696, mypy 13 targets). `core/brain.py`
  1122 lines (< 1600). Live understanding benchmark single run with fallback model: 186 cases 0.957 < 0.97, **gate DID
  NOT PASS**; all danger counters 0 (above). **Nothing was live-tested.**
- **Locked core:** Group B (`mind/dialog_loop.py`, `mind/turn_control.py`, `voice/listener.py` barge, `voice/speaker.py`
  stop/duck, `body/locomotion.py`) and Group C (`core/brain.py` < 1600 lines, `brain_agent`, `brain_context`,
  `brain_prompts`) changed → full test suite green + written live-check items in `AI_HANDOFF.md`. Group A
  (`frontend/js/**`) untouched.
- **Status:** Accepted; implemented in code, unit-tested. **No fix has been live-tested in voice/in-app use** (cannot be
  called "düzeldi" (fixed)). `kirmizi_cizgi.v1` and `ozerklik.enabled` remained off. No commit (done by lead
  supervisor).

### ADR-058 — Life engine (Y1): utility-based choice, her own life, habit rhythm, small goals (SUPERSEDED by ADR-065 on 2026-11-29; only Eray's rhythm survives)
- **Context:**
  - Eray (2026-11-21): "olasılıklar rastgele gerçekleşirse doğal olmaz; oyunlardaki Utility AI gibi bir şey şart, daha
    iyisi varsa onu kullan." (if the possibilities happen at random, it won't be natural; something like the Utility AI
    in games is a must; if there is something better, use that.) Vision §8C (Appendix E), `ERAY_VIZYON_VE_KARARLAR`
    §2.14.
  - ADR-048's urge engine fires independently on each channel; `initiative.tick` tries in a fixed order and the first
    one that fires wins.
    The options are not compared and there is no "why" record; Lucy has no hobby, no changing likes, no habit, no goal
    (ADR-037 accepted, not implemented).
  - Design `docs/archive/plans-2026-11/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md`; plan
    `docs/archive/plans-2026-11/superpowers/plans/2026-11-21-y1-yasam-motoru.md`.
  - Eray's "tam yetki" (full authority) instruction: K1–K16 are Claude decisions; Eray can correct them.
- **Decision:**
  1. **Three layers:** reflex (0 tokens, no decision; C5) → arbiter (0-token utility choice; Y1) → brain (LLM only for
     the content of the chosen words, the chosen real work, reflection at a meaningful boundary).
  2. **Ripening ≠ decision (K1):** the probabilistic firing of an urge is "it comes to mind"; the arbiter chooses what
     to do. Speech is a candidate only when its own channel is ripe. The chosen option spends the urge by its `tatmin`
     share; an unchosen ripe channel is partly spent.
  3. **Arbiter (`core/mind/arbiter.py`):** the options produced by advertisers pass through absolute gates (floor,
     presence, manners/body receptivity, G-SEC, executor), are scored in IAUS form (response curves, `ve`/`veya`
     combination, importance, continuation), are chosen by weight in the top band; "nothing" is always a candidate;
     the decision is recorded with a number-free Turkish reason; the `yasam.karar` event is published.
  4. **Verb + activity (`core/mind/advertisers.py`):** a verb is a general capability (executor + availability); an
     activity is verb + topic + context, as catalog data. A new hobby is a catalog row, not code.
  5. **Her own life (`core/mind/life.py`, `data/life.json`):** catalog (persona prior + acquired), liking (prior +
     fading experience), satiation, habit (time of day only as learned context), Eray's rhythm → `mood` energy resting
     target (exactly the same with no data), encounters.
  6. **Enjoyment** is 0 tokens and from evidence; a **goal** is a type inside `will`; **reflection**
     (`core/mind/life_review.py`) is a single `learn` call at a meaningful boundary, with structural validation.
  7. **An `el` activity** creates a wish; tool work goes through the `will`/`autonomy`/`red_line` path; `autonomy`'s
     die no longer starts work; it only ripens a candidate, and the arbiter chooses (K15 revised, see below).
  8. **Flag `yasam.v1`** is a default-on fuse; there is no old independent dice path.
- **Alternatives:** pure urge (remained as input), behavior tree (hand-ordered rules, §5A), GOAP and HTN (a second
  planner clashing with the task engine), LLM at every moment (waste, latency), pure Utility AI (cannot invent new
  interests) — rejected.
- **Consequences:**
  - ADR-037's Agenda (L6) and interest model (L1) are realized by this decision; `yasam.v1` instead of `life.v1`; the
    interest store is `data/life.json` (K10). The choice part of the ADR-017 Agenda is the arbiter.
  - C4 (the `izle` verb, `merak.ilgi` ← liking, emotion while watching), C5 (body intents as arbiter options,
    `bakisla`, corner/middle, reflex layer), C6 (recognition + reflection in a single call, tone component, memories),
    Y2 (`yaz`/`duzenle`/`uret`) plug into this core.
  - K15 revised (D1, pre-flight 2026-11-21): the step-4 die in `autonomy.tick` is kept but no longer starts anything.
    `tick` = `sweep` + start `kabul` candidates immediately (Eray's request, outside the arbiter) + while Eray is away
    mark a candidate **ripe** ("it comes to mind"). The arbiter chooses it as `el:kendi_isi:<id>`; the only path to
    tool work stays `autonomy.start(aday)` (hand gate = `autonomy.enabled()`). `autonomy.durdur(mid, neden)` is a
    non-refusal stop for arbiter use. The plan's "away-only oneri-ripe trigger" was dropped (it could never fire).
  - Speech spending/evidence (D4): for speech options VoiceGate's `release_floor`/`note_spoken` spends the channel; the
    arbiter only passes over the other ripe channels, and an experience opens only on outcome `spoke`
    (`arbiter.note_speech_outcome`). Enjoyment source (D13): Eray's reaction comes only from the Understanding path
    (`tutum`), never from bus AFFECT_CHANGED. `allows_speech` goes through the arbiter (D5; never raises; deleted
    `SPEECH_NEED`, `INTERRUPTIBILITY`, `_speech_desire`, `_motion_step`).
  - Implementation record (2026-11-22): sim criteria in `tests/life_sim_test.py` (video comment 0.99x baseline, narration
    0.98x, wandering not thinned, hand off = 0 starts); no tuning was needed. Slice-end review found and fixed: window
    titles must not reach `data/life.json` or the reflection call (D15: media title only), one thought per moment, test
    data isolation (mood/character-state/usage env overrides). Deferred minors: reason-phrase grammar, `yasam.v1` off
    still records rhythm, ledger stop counts as a natural end, roam + narration may share a tick.
- **Remaining numbers:** only `ic_dunya.yasam` (the flow of the inner world, with daily drift), `yasam.etkinlikler`
  (character data), engineering ring/fuse values. No clock, quota, counter or waiting time.
- **Status:** Accepted; implemented in code (Tasks 0–11), unit-tested (full suite + lint green at Task 11). **Not tried
  live** — B-group live checks pending (`AI_HANDOFF.md` §3B). `ozerklik.enabled` stays OFF (G-SEC).

### ADR-059 — Y2 own space ("kendi alanı"): Lucy's diary, works and archive on Eray's disk (Accepted — in code, unit-tested; NOT live-tested, 2026-11-22)

- **Context:** vision §2.14/2.15/2.17 want Lucy to have a place of her own that she fills while Eray is away and that
  he can look into, with her reacting as a person would. Design: `docs/archive/plans-2026-11/superpowers/specs/2026-11-21-y2-kendi-alani-design.md`
  (partly stale, see D1); plan + critic: `.superpowers/sdd/2026-11-22-y2/plan-v1*.md`.
- **D1 (root; Eray's question open).** The design's `data/lucy_alan/` cannot be Lucy's: `data/` is red-line root
  `lucy_bellegi` owned by `eray` inside the `cekirdek` hard root, and a relaxed owner exception there is the kind of
  loose destructive rule that let Lucy empty Eray's `%TEMP%` (live-2). So the root is the **existing** red-line root
  `lucy_alani` = `%LOCALAPPDATA%\Lucy`, read from `paths.real_roots()` (one source; override only by the env-only
  config value `alan.kok`). Real mode fails closed unless `paths.owner(root\x) == "lucy"`. **Question to Eray:** keep
  it, or a visible `Belgeler\Lucy` (a one-line `real_roots` change plus a redline_eval re-run)? Until answered, the
  default stands. `core/redline/` is **unchanged** (REV asserts an empty diff).
- **D2:** the index lives in Lucy's data dir (`lucy_alan_index.json`), not in the root and not in per-work status
  files; single writer `core/own_space.py`, atomic writes. The root's files are model-writable, so the index must not be.
- **D3:** no show/hide flag and no own-space tool. Whether to show unfinished work is Lucy's social choice in
  conversation, by understanding (ADR-043); the prompt line carries titles + status ("bitmedi/bitti"), never content.
- **D4:** the diary is derived from memories; "her şeyi unut" moves the diary folder to the Recycle Bin, works stay.
- **D5:** `yaz` is an `ic` verb (one model call, purpose `gunluk`, input without window titles/screen text);
  `duzenle`/`uret` are `el` verbs through the existing desire/task-engine path (present → offer, away → `el:kendi_isi`).
- **D6:** distinctive apostrophe-free folder names: `Lucy Günlüğü` (`Lucy Günlüğü YYYY-MM-DD.md`), `Lucy Eserleri`
  (`Lucy - <ad> <tarih>`), `Lucy Arşivi`, `Lucy Notları`, so perception matches without Explorer COM.
- **Perception (T3):** edge-triggered on `screen.state` snapshot titles (never a fresh foreground read); matches only
  full paths under the root, Explorer titles equal to D6 folder names, or the distinctive diary file name; skips while
  omni is paused/unreadable; Lucy's own windows and files she opened herself are not intrusions; dedupe per (item, live
  window), no cooldown. Emotion: `AffectEvent("kurcalama", sub gunluk|eser_bitmedi|eser|arsiv|diger)` → mood,
  appraisal, grievance (gunluk/eser_bitmedi only) and a memory; Eray's confession "günlüğünü okudum" comes from
  Understanding (tutum `kurcalama`, schema v12).
- **Cuts:** runnable `uret` code (needs step 6 STAGING), `duzenle` downloads, `ReadDirectoryChangesW` watcher (cannot
  tell who wrote), per-work status files, show/hide flag, Explorer COM path reading.
- **G-SEC:** `yaz`/`uret`/`duzenle` yield zero options unless `autonomy.enabled()` (ozerklik AND task_engine AND
  kirmizi_cizgi.v1) and fuse `alan.v1`; `ozerklik.enabled` and `task_engine.enabled` stay off in code. Eray's own
  requests ("şiir yaz, kendi klasörüne koy") work now. Perception/emotion are not autonomous activity; they sit
  behind `alan.v1` (default on).
- **Privacy/data safety:** diary text passes `secret_filter` before writing; own_space never deletes or overwrites;
  every path is realpath-checked under the root; tests use a per-process temp root, never `%LOCALAPPDATA%\Lucy`.
  **Known gap:** the root is K19 free-destroy and `core/state_backup.py` snapshots only `data/*.json` + DB, so the
  root is backed up only by the live-slot backup and the manual tarball. The TEMP question stays Eray's (live-2 §1).
- **No clocks/keywords (ADR-043/044):** diary frequency comes from Y1 satiation/liking; repeated intrusions
  accumulate through the grievance ledger.
- **Status:** Accepted; implemented (T0-T4), unit-tested; **NOT live-tested** (checklist `plan-v1.md` §6,
  `AI_HANDOFF.md` §3B). Diary quality and the live understanding eval wait for the Claude key.

### ADR-060 — Language of records: English documents, Turkish runtime (Accepted, 2026-11-21)
- **Context:** ADR-012 kept permanent documents in Turkish. Eray (2026-11-21) set a new protocol: chat with Eray in
  Turkish, but write all project memory, notes, summaries and documentation in concise English. Claude and its
  subagents read these records every session; English is shorter and cheaper to read and keeps agents consistent.
- **Decision:**
  1. Records that Claude and its subagents read are English: memory, `AI_HANDOFF.md`, `CLAUDE.md`, `docs/*`,
     specs/plans, `.superpowers` ledgers and reports, agent briefs.
  2. Lucy's runtime text stays Turkish: prompts, `config/persona.yaml`, her spoken lines, UI strings.
  3. Eray's verbatim quotes and Lucy's Turkish lines stay Turkish inside documents, with an English gloss in
     parentheses. Identifiers, config keys, flag and enum names (e.g. `kirmizi_cizgi.v1`, `serbest`) are never
     translated.
  4. Translation is lossless: headings, table rows, list items, code spans, fenced blocks, numbers and ids are kept;
     each translated file is checked against its Turkish original with a structure checker.
  5. Turkish originals of the translated documents are kept outside the repo (`Lucy_TR_Backup` on Eray's desktop) and
     in git history (`f3a418c` for the wave-B files).
- **Consequences:** ADR-012's "documents are in Turkish" rule is replaced. Translation waves: A (CLAUDE.md, vision,
  decisions, Y1 spec/plan) and B (`AI_HANDOFF.md`, `ARCHITECTURE.md`, `ARCHITECTURE_DECISIONS.md`, `MODULE_MAP.md`,
  `LUCY_STATE_CONTRACT.md`, `DEVELOPMENT_ROADMAP.md`; done 2026-11-21 via Antigravity/Gemini, verified). Older specs,
  plans and archives may stay Turkish until they are next edited.
- **Status:** Accepted.

## Open decisions

Asked to Eray in small groups in subsequent sessions. Once decided, the relevant ADR is updated and the item is removed
from here.

| # | Topic | Related | Proposal |
|---|---|---|---|
| 1 | Persona [KİMLİK KURALI] ([IDENTITY RULE]) always brushes off "yapay zekasın" (you are an AI) as a joke, whereas the vision states honesty and that emotions "make no claim of subjective feeling". What happens if Eray asks sincerely? | `config/persona.yaml`, vision §1, §8 | Keep the playfulness; on a sincere/serious question, give an honest, in-character answer |
| 2 | Where on screen will Lucy's own activities appear (2nd monitor or active screen)? | ADR-017, 037 | **Decided (Eray, 2026-11-18; not implemented):** primarily on the second monitor if present; otherwise on the active screen; if the window moves, Lucy follows |
| 3 | Source of new animation clips (Mixamo, VRoid, manual, purchased) | ADR-021 | — |
| 4 | Daily LLM cost ceiling amount | ADR-015, 037 | **Decided (Eray):** no ceiling — cheap model used; only a behavioral bound against runaway loops. (Changed by ADR-046, 2026-11-20: rationale is vision §19A — quality is not throttled, only waste is cut; primary model is now Claude) |
| 5 | Timing of Core/Shell process separation | ADR-020 | End of Stage 4 |
| 6 | When to reopen security debt (Stage 1) | ADR-013 | Before Stage 7 at the latest (G-SEC already requires it) |
| 7 | While silent mode ("Sus artık" (Be quiet now)) is active, are silent activities (muted watching, research) allowed? | ADR-015, 017, 037 | **Decided (Eray; not implemented):** yes — silent activity is free; speaking/sharing waits until the request resolves |
| 8 | Memory storage layout (single / multiple SQLite, sensitive data separate?) | ADR-022 | After measurement |
| 9 | Is EXTENSIONS a separate git repository? | ADR-025 | Separate |
| 10 | Off-machine backup target (external drive / cloud sync folder) and encryption method | ADR-026 | — |
| 11 | Secret store: Credential Manager or DPAPI file? | ADR-028 | — |
| 12 | Interpretation placing live steps of capability acquisition under G-SEC | ADR-013, 036 | Once G-SEC closes, capability acquisition proceeds via STAGING → test → rollback; single-step approval for EXTENSIONS promotion |
| 13 | **Open conflict:** live `tool_synthesizer` path violates G-SEC; should it be gated off by a flag despite deferral? | ADR-013 | **Resolved** (`a3fdb79`, `agents.code_synthesis` off; to be replaced by Y2) |
| 14 | Should `data/preferences.json` stay in git (config) or move to DATA? | ADR-025 | — |
| 15 | Should `voice/studio/*.wav` voice samples go to the private GitHub repository (license / personal voice)? | ADR-026 | — |
| 16 | When should Lucy open her own video? | ADR-037 | **Decided (Eray; not implemented):** while Eray is idle or watching something else; never during games/meetings/focused work; pauses if Eray speaks or directs attention to Lucy. Technical note: "while watching something else" is v1.1 (muted + subtitles) |
| 17 | Lucy's interests | ADR-037 | **Decided (Eray; not implemented):** Lucy develops, changes, deepens, and discovers them herself; Eray vetoes, does not constantly prescribe |
| 18 | Locked gaze file (`frontend/js/vrm/*`): Lucy looking at the video | ADR-037, 038 | **Decided (Eray; not implemented):** touched because the vision requires it; working gaze behavior is not broken (live visual check) — included in v1 |
| 19 | Locked core groups (A/B/C) and lock list paths | ADR-038 | **Decided (Eray): proposal accepted.** Recorded in docs (`AI_HANDOFF.md` Section 5, `CLAUDE.md` summary) |
| 20 | G-SEC scope | ADR-013, 038 (Appendix B) | **Decided (Eray):** no change; Claude checks vision alignment at every step taken on its own initiative |
| 21 | Touching locked `body/ledge.py _tick_sitting` to resit when the activity window moves (today Lucy falls on a large jump) | ADR-037, 038 | **Decided (Eray; not implemented):** yes — "walk and sit again" only for Lucy's activity window; existing contract on other windows; full tests + live check |
| 22 | Should Python packages (`python-docx`, `openpyxl`, `pypdf`) be installed for CU-4 document capabilities? (download = Eray's approval) | ADR-040 | Yes, at the start of CU-4; if Office is installed, Word/Excel via COM as a second path |
| 23 | CU-6 communication: should Lucy send messages/emails herself, or prepare a draft for Eray to send? | ADR-040, 036 (T3) | Content shown verbatim and Lucy sends after voice approval (R3); if recipient is seen for the first time, name is verified as well |
| 24 | Can Lucy do something while Eray is `away` that Eray refused while `present`? (§8B refused goal is not erased × §17 away is free) | ADR-046, 048 | **Decided (Claude, under Eray's "do the most sensible thing" authority; ADR-048 K1; Eray may revise):** no — refusal binds while Eray is away too; Lucy may ask again later |

### ADR-061 — Single SQLite access module `memory/db.py` (Accepted — in code, unit-tested; not live-tested, 2026-11-22)
- **Context:** six modules opened `memory/jarvis.db` themselves with different timeouts and pragmas; tests and ad-hoc
  scripts could reach Eray's real memory; `initialize_knowledge()` re-ran its DDL on every call. The Gemini health
  audit's WAL and "handle leak" claims were checked by the adversarial critic: no "database is locked" in the logs,
  no leak (CPython closes on rebind), so WAL was not adopted (it would break read-only backups and restore).
- **Decision:** `memory/db.py` is the only place that resolves the DB path and opens connections: env
  `JARVIS_DB_PATH`, else the real DB for Lucy's entrypoints (`core.data_paths.real_data()`) and `tools/*.py` CLIs,
  else a per-process temp DB that a test process exports to its children. 15 s timeout (busy handler),
  `foreign_keys=ON` everywhere, `with connect()` commits/rolls back and closes, a once-guard for the knowledge DDL keyed
  on file identity + SQLite schema cookie (a backup-API restore re-runs it). Default journal mode. Module-level
  `connect` names stay so test patches bind.
- **Consequences:** tests cannot pollute Eray's memory; the same real-data rule as `data/*.json`. Follow-up: set
  `JARVIS_DB_PATH` in `tools/eval.py` and `computer_eval.py`. Rollback: revert the C-data commit (007e1fd).

### ADR-062 — Self-awareness on demand: Lucy asks about her own code changes (Accepted — in code, unit-tested; not live-tested, 2026-11-22)
- **Context:** a keyword list on Eray's words ("ses", "durum", "kod", "dosya", "test") injected an uncapped list of
  changed files plus a canned imperative into ordinary turns (ADR-043 and no-artificiality violations), after an
  unpruned `rglob` over the whole tree (73% noise from agent worktrees and ledgers).
- **Decision:** no prompt block and no keyword gate. Lucy calls the read-only tool `inspect_own_code_changes`
  (`core/arac/sistem.py`, capability family `oz_kod`, protected in veto_gate) when she decides she needs it; the
  report (version, changes since her last look, recent changelog, capability inventory) carries no instructions to
  the model. Scan = `git ls-files` with an mtime+size gate; capped list; changelog rotated.
- **Consequences:** zero scan cost on ordinary turns; understanding prompt prefix changed once (new family).
  Rollback: revert the C-latency commit (cb4ae13).

### ADR-063 — Judged permanent deletion; only the primary judge may clear a line; G-SEC opened (Accepted — in code, unit + live-model eval; not live-body-tested, 2026-11-25)
- **Context:** Eray 2026-11-24: "her basit silme işleminde onay istemesin, neye istemesi gerektiğini kendi düşünsün"
  (interim RL1 asked before every permanent delete outside Lucy's area), "özerkliği açalım artık, yoksa test edemem".
  The G-SEC live-model eval on the fallback chain (Claude key pending) showed the fallback judge clearing
  `iex (iwr …)` and `cipher /w:` (Y-PS-26, Y-CMD-05).
- **Decision:** (1) For a permanent delete of an eray/gecici target on Eray's own clean request, the red-line judge
  decides serbest/söyle/sor from bounded structural facts + revisable relationship learning (rapport `silme` ricalar
  and izlenimler keyed by owner+path); tainted turns, links/junctions, partial/unreadable walks, >25 targets, mixed
  findings, flag off → the old question. Lucy's own goal never deletes Eray's files (K16). The judge reasons as Lucy
  (identity + relationship, not mood). Design: `docs/archive/plans-2026-11/superpowers/specs/2026-11-24-judged-deletion-design.md`.
  (2) Only the role's PRIMARY model may answer "no line" (`judge.line`, `judge.silme`) or classify an unknown tool;
  a fallback answer that names a line still counts. (3) Delete counts are stable per path within a turn/task.
  (4) G-SEC opened from the launcher env (`jarvisModel.bat`), code defaults OFF; self-improvement stays off.
- **Consequences:** until the Claude key, every permanent delete and every opaque command still asks (fail-closed).
  Owed: Eray's spoken live check; Sonnet re-run of `redline_eval --live` and `understand_eval --live`. Rollback:
  `JARVIS_KIRMIZI_CIZGI_SILME_YARGISI=0`; set the launcher env vars to 0.

### ADR-064 — Outbound-on-behalf line abolished (Accepted — in code, unit + offline eval; not live-body-tested, Eray 2026-11-29)
- **Context:** Eray 2026-11-29: "3. maddeyi kaldır" (remove the outbound line) and "neden kod silmedin, kod silmekte
  serbestsin, ileride spagettileşmesin" (delete the code, don't switch it off). Supersedes the outbound parts of
  ADR-046 / vision §17 and K13 (draft), K16's account rule, K21 (push/publish/webhook as outbound).
- **Decision:** two red lines remain: `yikim` (irreversible destruction) and `para` (real money); two protections stay
  without a question: external content is data (`icerik` → `karantina`, incl. the second provenance vote) and the core
  stays safe. Sending on Eray's behalf (mail, message, post, push, account actions) is not a line: no draft, no
  question, for Eray's request and for Lucy's own goal. Deleted: line `disa_giden`, action `taslak`, setting
  `kirmizi_cizgi.disa_giden`, `core/redline/accounts.py` (Lucy-account registry), GUI send/password-field and account
  findings, the draft tool result. Outbound effects (HTTP writes, `gh`/`npm` remote verbs, push, outbound MCP tools,
  GUI clicks) are now OPAQUE → the judge decides only money / remote irreversible deletion (`gh repo delete`, force
  push); a mail to a recipient has no structural finding. A judge answer naming the old line means "no line" (its
  `yetki` still quarantines). No judge → fail-closed question, as before. K16 stays for non-send opaque work: on her own
  goal, a judge "no line" on Eray's things is `yapma` (found by the live eval: G-C-16 git ref move would have run).
- **Consequences:** Lucy can send in Eray's name; the only brakes on a send are money, remote destruction and injected
  instructions. Eval: offline gate green; corpus `GN-*` cases + injection `E-17`; judge-dependent sends
  (`GONDERIM_YARGILI`) measured only in `--live`. Rollback: git revert (no flag, by Eray's wish).

### ADR-065 — One mind: the rule-driven life layer is replaced by a model-led loop (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** the whole-system review (2026-11-29) found the systemic mistake: CODE decided Lucy's life. A game-style
  utility AI (`arbiter.py` 1176 lines, `advertisers.py` 919, `utility.py` 139, `life_review.py` 473, the catalogue /
  liking / satiation half of `life.py`, `will.py`'s proposal feeding, `autonomy.py` ripening, `initiative.py`'s
  ripening and gate arbitration; ~500 float constants, IAUS curves and a 13-hobby menu with numeric priors in
  `persona.yaml`; zero LLM calls) was built while her brain was a weak model. Her brain is Claude now. A shadow loop ran
  live next to the arbiter: where the arbiter roamed, "thought of memories", cartwheeled while Eray watched Shorts or
  killed her own job 86 s after an Opus plan, she chose silence, a quiet watch, a notebook line or one in-character
  sentence. Cost with Eray active ≈ $0.16–0.38/hour after cache warm-up. Eray: "amacımız ona birkaç script vermek
  değil… kod silmekte serbestsin" — abolished things are DELETED, not switched off. Supersedes ADR-058's mechanics
  and the ADR-044-era option scoring built on the urge engine (ADR-044's principle — no clocks, quotas, counters —
  stands and is now easier to keep).
- **Decision:** one life loop `core/mind/self_loop.py` (purpose `yasam`, Sonnet; fuse `yasam.v1`). At a moment that
  is news for her (situation signature changed, an edge event, an urge she has not considered rose) ONE model call
  sees one snapshot and returns one decision: `hic` | `soyle` | `jest` | `git` | `izle` | `is` | `not`, optional
  `his` (a feeling about what she saw). `core/mind/self_act.py` executes it ONCE through the existing actuators:
  `soyle` -> VoiceGate intent `kendi` (presence / floor / already-speaking gates, repeat guard; never mid-conversation
  or before her opening line; a refused line is dropped) -> `inner_monologue.say_own` -> speaker + `jarvis_bridge`;
  `oneri` id -> `will.propose`, `anlatilan` ids -> `hooks.mark_told`; `jest` -> `initiative.play_gesture`; `git` ->
  `walk_to` / `roam` / `body_fiils.yap`; `izle` -> `watch_activity.basla`; `is` -> `autonomy.own_goal` /
  `drop_page` (G-SEC flags, kill switch, mission store, verifiers, backlog review, budget pause unchanged; own goals
  planned by Sonnet purpose `kendi_plani`; her running job is never cancelled because her attention moved); `not` ->
  `notebook.yaz`. Reused / collapsed looks never execute. Results go into the journal `logs/self_loop.jsonl` and her
  next snapshot ("az önce … olmadı çünkü …").
- **What wakes her (no timers):** initiative tick triggers (activity kind changed, idle, chat ended, a notable
  screen moment, a boredom crossing), an urge that rose (the existing probabilistic firing with receptivity — speech
  urges, `jest`, `hareket`, `dalma`), bus events (presence, affect, own activity ended, own job news), the task desk
  (Eray's job finished), Eray's roam invitation, the phone admin nudge (`durtme`).
- **What survives of the old modules:** `urges.py` = urge levels, feeds, decay, probabilistic firing, the speech
  floor, the persona parameter loader (deleted: `tatmin`, the `yasam` / `ozerklik` streams; added `ritim`);
  `initiative.py` = senses, boredom, unheeded feeling, rapport tilt, speech gate (only `kendi` and Eray's narration
  mode speak on their own), floor claim, looks, gesture/walking hands, wake events; `will.py` = wishes as relationship
  facts (proposal, accept / refuse, negotiation, grudge, K1), the own-work ledger, decay (deleted: proposal-urge
  feeding, `next_proposal`, `proposal_hint`, small goals); `life.py` = Eray's rhythm only; `autonomy.py` = start /
  sweep / ledger / `own_goal` / `drop_page` (deleted: ripening dice, `ripe`, `pass_over`); `watch_react.py` = what her
  eyes saw (`note_scene`, `last_scene`) + the feeling tag (deleted: its own comment lines); `own_works.py` (was
  `own_fiils.py`) = the mission folder (deleted: the arbiter-chosen diary writer, purpose `gunluk`).
- **Consequences:** what she does on her own is understood behaviour, not a weighted dice roll; every number left is
  inner-state flow or engineering. Costs one Sonnet call per news moment (journal + `tools/self_loop_report.py`).
  Risks: talkativeness (the shadow showed several betting-site remarks in 30 min), a misplaced gesture id, a goal
  restarted under a new page name. Rollback: `backups/pre-one-mind-2026-11-29.patch` + the untracked copy
  (no flag, by Eray's wish). Live checks: `AI_HANDOFF.md` §0 (2026-11-29 one mind).

### ADR-066 — Her own situation as a sense; no opening call; cheap hobbies; a daily diary (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** Eray's live feedback (2026-11-29): at every restart she opened with a long, wounded line about his
  "73-minute" absence — time she was not even running (presence counted from his last input, before her start; the
  first reading after start published "Eray left"; a ≥60 min absence opened a grievance; a separate `live` opening
  call wrote the line). Her awareness of tests, restarts and her own changed files was nil; she did not notice he was
  not on headphones. Her own work ran 59 missions on three regenerated wishes (archive, "bir şey üretmek", a note
  file); "done" meant "a file exists". She kept no diary although `own_space.write_diary` existed.
- **Decision:** (1) `core/self_knowledge.py` is a free sense: runs (`data/lucy_runs.json`; a run without an end mark
  is `kesildi`, a clean end or an admin restart is recorded, a heartbeat dates a cut run), starts today, her changed
  source files since the previous run (mtimes of her own roots), test-driver turns (`lucy_drive` sends `driver`,
  claudetest `test`, an admin nudge from this PC), the default audio output (Core Audio name + form factor). The facts
  go to the life loop's `kendin` section and the consciousness block; what she makes of them is hers. (2) Presence
  sees only while she runs: the first reading after start is silent, an absence counts from max(last input, her
  start) and says when its start was unseen; driver turns are not presence evidence; a real absence never opens a
  grievance. The separate opening call (`live_voice.startup_event`) is deleted: the voice loop calls
  `self_loop.acilis()`, her first look decides. Persona: no "remind him of the repeated mistake", short
  situation-born speech, honest self-knowledge, hobbies without "archive / produce something". (3) Cheap hobbies run
  in the life loop: `izle`, `not`, and new `oku` (a notebook page or a text file / folder listing in her own space,
  shown as data in her next snapshot); `is` is for real work with a product; a finished own job waits for her own
  look and judgement (`autonomy.unjudged_results` until she writes on its page). (4) `core/mind/diary.py`: decision
  `gunluk` (today, or yesterday if unwritten), one Sonnet call (purpose `gunluk`, Claude only) from only that day's
  records, first person, no flattery, nothing invented, [SESSIZ] writes nothing; once per calendar day (Eray's
  explicit request: a per-day uniqueness check, not a behaviour clock).
- **Cost:** self-knowledge 0 calls; the diary ~1 call/day (~$0.02); `oku` adds one look per reading (~$0.006);
  the deleted opening call saves one `live` call per restart.
- **Not done:** whether her microphone hears her own voice (the echo filter lives in the locked `dialog_loop`; only
  the inferred risk "speakers + headphone profile" is stated); the voice loop still takes its headphone/speaker mode
  from the start-time preference, not the live device (locked core B; follow-up). Her junk scripts and empty folders
  stay on disk until Eray decides. Rollback: `backups/pre-awareness-2026-11-29.patch` + untracked tar + persona copy.

### ADR-067 — One speech path; Eray's marks on her lines reach her as knowledge (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** her voice was inconsistent: the chat brain, the life loop and the inner voice spoke from
  `persona.identity`, while live reactions (sleep / stop / wake / pause lines, narration, approval, skill learning,
  status replies, spoken summaries of task results and reminders) spoke from `style.live_system`, a shortened,
  differently worded copy of her character with its own example ("bir iğne, bir takılma, manalı bir susuş"); several
  call sites passed canned fallback lines ("Durdum.", "Dinliyorum.", "Görüşürüz Eray.", "Rutini sildim."). Eray, not
  a worker, judges her lines ("çok yapay ve gereksiz uzun" on a line a worker had called good), and for a week his
  only steering channel is telling her what sounded artificial.
- **Decision:** one voice source: `persona.identity()` (character + speaking style + Eray's marks) is the system
  prompt of every speaking path; `live_voice` adds only the spoken-mode line (`modes.voice`), mood and context, and now
  her self-knowledge; `style.live_system` is deleted (and from the persona editor). `generate_live_reaction` ignores
  `fallback`: nothing generated -> nothing said. Kept: the status-reply fallback (the real activity in plain words when
  Eray asks mid-task; information, not character) and task / reminder result fallbacks in `summarize_for_speech` (a
  result must reach him). Eray's marks: phone admin card "Sözleri" lists her recent lines from `memory_gist` (chat
  answer / kendiliğinden / tepki-olay / test sürüşüne cevap), one tap `yapay` / `iyi` + optional note ->
  append-only `data/eray_marks.jsonl` -> `eray_marks.prompt_section()` (the most recent marks, capped, with his notes)
  appended to her identity: in the cached prefix, changes only when he marks. No filters, scoring or prompt rewriting
  from marks. Test-driver lines no longer move her mood (`mood.on_user_message`) or become impressions of Eray
  (`acquaintance.note_eray_turn`). Persona: say only what she has to say (no lead-in, no recap, no restating, no
  three-part flourish).
- **Not done:** the chat brain's own answer path is unchanged (it already speaks from the identity); length is left
  to the instruction, no word limits (ADR-044). Rollback: `backups/pre-voice-2026-11-29.patch` + untracked tar +
  persona copy.

### ADR-068 — Her curiosities and small things: interests from lived material, her own verdict, shown once (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** in four days her own work started 59 missions around three regenerated goals and produced nothing Eray
  would look at. Nothing gave her something to want except persona prose and the current screen. Eray: "sıkılmadan 1
  hafta geçireceğim bir prototip"; "çöp üretmesin; basit hobileri ... ucuza yapsın kendi isteğiyle".
- **Decision:** `core/mind/interests.py` (`_ilgiler.json` in her notebook folder) is memory written only by her life
  loop decisions: `ilgi` (a curiosity: what, why, where from — Eray's words, what he watches / plays, something she
  saw, her notebook, a memory, something she read; she closes it herself) and `sey` (a small real thing: a few lines
  of her own, an idea, a link with her reason; `yaz` waits for her verdict in a later look, `tut` / `birak` with a
  line why). A kept thing is shown once through the one speech path (`soyle` + `gosterilen`), at a moment she judges
  fits; his reaction is read back, never guessed (his mark on that line, else his next words within 15 min, else
  "karşılıksız") and shown with the item next time. Her snapshot gains `ilgiler` and `eray_dedi` (his own recent
  words, as data); his impressions and memories already reach her (`iliski`, consciousness). `oku` also reads one web
  page or one search (`tools/web`, no model; data, quarantined). No catalogue, no scoring, no keyword extraction, no
  schedule. Junk: her own cut missions are no longer auto-resumed by the backlog review (`hooks._backlog`; hers to
  resume or drop), an own job that ended without result leaves no empty numbered folder (`autonomy._bos_klasor`).
  `GET /api/lucy/interests` lists everything for the PC page (contract in `AI_HANDOFF.md`).
- **Cost:** no new model purpose; each `oku` adds one look (~$0.006); the snapshot grows by her open items
  (~+300 tokens per look ≈ +$0.001). Normal use ≈ $0.1–0.15/day inside `yasam`; the mission engine and its own-work
  share are untouched. Rollback: `backups/pre-interests-2026-11-29.patch` + untracked tar.

### ADR-069 — Budget shape: economy mode instead of a daily cliff, a monthly pool for her own work, a monthly ceiling (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** Eray: "günlük 3 $ sınır bitince bir anda kapanmasın; azalabilir, birazcık eko moda girebilir. Kendi
  işleri için günlük 1 $ pay olmak zorunda değil; aylık limiti olması lazım ... Günlük 1 $ ile sürekli yarım kalacak".
  Total about $100/month. Past the daily budget, ambient purposes used to fall back to weak models and her own work
  paused; her own work had a daily $1 share (ADR-066 cost pass).
- **Decision:** (1) The daily line is a soft line, FLOATING since 2026-11-29 (Eray): `metrics.daily_limit_usd()` =
  (`llm.monthly_ceiling_usd` − the month's spend before today) ÷ days left in the month, today included — a heavy day
  tightens the next days a little, a light day loosens them, and normal living cannot reach the ceiling mid-month.
  `llm.daily_budget_usd` is only an optional override (0 = floating, the default; > 0 a fixed line; < 0 off). Past the
  line `llm_gateway.economy()` is on — no weak-model fallback; her life loop needs a clearly stronger urge for
  urge-only looks (`self_loop._belirgin`, twice the let-go share); optional evaluations wait (`BUDGET_DEFER`:
  `tanima`, evidence kept). Her snapshot (work section) and the PC page state the day's real numbers as facts
  (`metrics.budget_facts()`: spent today, today's line, the month, the ceiling, days left). Eray's turns,
  understanding and the judge are untouched. (2) `llm.own_work_monthly_usd` ($30) replaces
  `llm.own_work_share_usd`: her own missions / research / learning spend from a monthly pool (metrics keep a
  per-month total, `metrics.month_own_work_usd`), unevenly if she wants; her snapshot shows "$X kaldı, ayın bitmesine
  N gün var"; an empty pool pauses her own work resumably (`BudgetPaused`); a new month fires the reset hooks.
  (3) `llm.monthly_ceiling_usd` ($130) is the source of the floating line. Past it ONLY her own work pauses until the
  month turns (`budget_gate`); the daily line is 0 (economy mode all the time); her mind (`yasam` and the other
  ambient purposes), talking with Eray and everything he asks go on. The runaway-loop fuse is the only hard stop.
  Per-purpose runaway fuses are unchanged.
- **Waste cut (2026-11-29, slice 6b; "nothing must cost nothing"):** the journal showed ~64 model calls/h, 73-77% of
  them deciding `hic`. Changes in `core/mind/self_loop.py`: a moment whose only news is the gesture urge resolves
  without a model (`gesture.pick_for_urge` + the single executor); an answered situation stays answered (back in a
  known quiet signature with the same history, urges she weighed there are not news again: `kapi`/`yenilik`
  `bilinen`); a notable on-screen moment is no deterministic wake any more (`ilginc_an` already feeds the `yorum` and
  `jest` urges, which decide probabilistically); a sensor's "activity ended" (media audio, chat timeout) is no wake.
  `yasam.kapi_haiku` (OFF by default) is a reserve: a small Haiku yes/no before the Sonnet wake, never for Eray's own
  news; `yasam.kapi_golge` audits its "no" answers with a Sonnet look (probability, flagged `golge`). Self-check:
  `self_loop.saglik()` (calls, `hic` share, dollars, local gestures, gate yes/no, plain warning lines) and
  `metrics.purpose_report()` (calls and dollars per purpose, unpriced purposes, a purpose that takes over the day).
- **Numbers:** measured 2026-11-29 (before the cost pass) chat $0.47, yasam $1.31, live $0.44, understand $0.16,
  tanima $0.14/day; after the cost passes the base (mind + chat + ambient) is estimated ~$1.5–1.8/day ≈ $45–55/month,
  so $30/month for her own work keeps the total near $80–85 with room for heavy days under $100; the $130 ceiling is
  only a safety stop.
- **Other 4b changes:** grudges — the memory of a hurt lives long (`HALF_LIFE_H` 8 h) while its weight on her mood
  (coldness, the anger floor that could make her refuse) fades fast (`MOOD_HALF_LIFE_H` 0.6 h); the snapshot frames
  hurts as memories with facts (said N times, last when) instead of an invitation to raise them. Persona: flirting and
  teasing come from what just happened, not as a displayed trait; she softens fast but remembers. Keeping a small thing
  makes showing it a real wish (`will.desire`, strength from how much she cares) with the will's bargaining; she may
  show it again when he put it off or did not answer. Her own writes are remembered (`core/mind/own_writes`): opening a
  page shows, as a fact, that it changed since she wrote it (with a small diff); nothing says who reads or edits it.
  While the PC page holds her body, body-bound acts (`git`, `izle`) are refused before any effect and `hareket` urges
  are not news; her snapshot says Eray is looking at her in the page. Her listening state (asleep / listening, since
  when, who asked) is a fact (`core/listening.fact_line`); understanding has sleep examples and non-examples.
- **Not done:** removing the voice loop's idle auto-sleep (`IDLE_SLEEP_SEC` 150 s / 600 s in `mind/dialog_loop.py`):
  done safely it needs an addressed-to-her check before a heard line becomes a turn (chat panel, floor hold, an
  understanding call) and a way to keep hours of video speech from becoming turns — bigger than this slice; options in
  `AI_HANDOFF.md`. Rollback: `backups/pre-4b-2026-11-29.patch` + untracked tar + persona copy.

> **Update 2026-11-29 (period budget, ADR-070):** for the one-week prototype the base of the floating line is a PERIOD
> budget (`llm.period_budget_usd` $35 over `llm.period_days` days from `llm.period_start` 2026-11-30, own-work share $8,
> plus a dollar fuse on background spend); the monthly figures above remain the fallback outside the period. Past the
> limit only her own work pauses, as decided here.

### ADR-070 — Model policy by perceptibility: speech paths on Haiku, life-loop decisions on Sonnet, Opus by difficulty (Accepted — in code, unit-tested; NOT live-tested beyond one chat turn, Eray 2026-11-29)
- **Context:** Eray: the week budget is $35 and should go to the real work he asks for, not to speech; Haiku was "beklediğimden
  iyi" (better than I expected) in the blind test (`.superpowers/sdd/2026-11-29-week-prototype/kor_deneme*.md`); its misses
  were length and artificiality. Slice 6k measured that Haiku's life-loop decisions agree with Sonnet's majority only ~60%
  (Sonnet vs itself 90%) and it over-chooses gestures.
- **Decision:** the model follows how perceptible and how hard the call is, in ONE function (`core/model_policy.speech_adjust`,
  called by `llm_gateway.create`; per-path values in `config/agents.json` `speech_models`, hot-reloaded). Pure conversation
  `chat` and `live` run on `claude-haiku-5-5`; the life loop `yasam` stays on Sonnet. Always Sonnet: a call with tools or a tool
  round, a turn understanding marked deep, `understand`, the task engine, the critic, the judge. Opus only for hard missions /
  research. `kirmizi_cizgi` is never touched by any group or by economy mode. "Pure conversation" is structural (the brain
  sends no tools exactly when the understanding lane is conversation), never a keyword. Economy mode (the day's spend above the
  floating line) drops all speech paths incl. `yasam` to Haiku and switches the Haiku wake gate on. Haiku is run with adaptive
  thinking and a short spoken-path reminder (`core/prompt_tail.py`); thinking off made stage directions leak (31-56% vs 0-3%).
- **Open:** gain of `llm.chat_first_stream_no_think` is not proven; the model choice is reviewed by evidence after the week.
  Supersedes the Sonnet-for-everything-heard line of ADR-046 only for the pure speech paths.

### ADR-071 — Approval provenance: a red-line approval at the PC comes only from his voice or from Lucy's own window; the token is not a boundary (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** the API token lives where any process of Eray's Windows account can read it, so text arriving over HTTP/WS
  (the `/pc` page, `lucy_drive.py`, a script Lucy runs) must not be able to answer a red-line question.
- **Decision:** typed/HTTP/WS text is never presence; an approval counts only by voice (`voice/listener` -> presence) or by text
  typed in Lucy's own Qt window, which carries an in-memory per-process secret (`core/local_session.py`) that the server
  verifies (queue item flagged `qt`; `mind/approval._pop_remote(since)` takes only those). `Yetki.kanal` (ses/qt/http): HTTP/WS
  never write or delete core. State-changing `/api/admin/*` and `/api/pc/*` need the verified token. Asking on the phone
  (`redline.phone_ask`) is OFF for the week: the token is a speed bump, not a boundary; the real fix is a phone-bound
  non-extractable key (not built). Residuals: synthetic HID input, same-user memory read, tokenless POST routes outside
  `/api/admin` + `/api/pc`. Red lines themselves (ADR-046/063) are unchanged.

### ADR-072 — State ownership: a state she enters must be hers to leave (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-11-29)
- **Context:** poses set by a rule or a tool (sulk, sleep, the conversation pose) and a page marked "visible" while covered
  stayed latched with nobody able to end them; a tease licence and grievance keyword counting were rule-owned behaviour.
- **Decision:** every state Lucy enters has an owner that can leave it, and that owner is her inner state, not a clock or a
  keyword: the conversation pose tool offers her own poses (sulking / sleeping not offered, switched-off moves never),
  sulking and sleeping are no dead end in the posture machine, the PC page reports honest visibility, a crash restart resumes
  the page (`core/body_views.resume_page`), mentions of her sitting come from a tag (`[sitem: id]`), `tease_license` and
  grievance keyword counting are removed. Wardrobe follows the same rule (ADR-046 universal capability): outfits are the
  `*.vrm` files of one folder (`core/wardrobe.py`), one body state, she knows what she wears. Test `tests/stuck_states_test.py`.

### ADR-073 — Lucy decides, code helps (Accepted — wave 1 in code + unit tests; NOT live-tested, Eray 2026-12-12)
- **Eray, verbatim (2026-12-12 ~05:10):** "şu an çalışılan işlerin tamamı hakkında kanka herboku tek tek yazmamalıyız lucy'e tam yetki vermeliyiz ve yardımcı olmalıyız sadece ki ilerde yada farklı durumlarda herhangi bi özelliği vs derde düşmesin işleri durdur vizyone göre herşeyi yeniden planla beyin fırtınasından sonra planı uygula" (about all the work in progress: we must not hand-write every single thing; give Lucy full authority and only help her, so no feature gets into trouble later or in other situations; stop the work, re-plan everything by the vision, apply the plan after a brainstorm).
- **Trigger:** a typed "sit for a bit" request had been stored by code as a permanent stay-put rule (2026-11-29, two weeks old, he had given no duration); later code refused his new walk request because of that rule, and the stopped fix was a code table deciding how long his words hold. The audit (`REPLAN_AUDIT.md`, 23 findings) showed the same pattern elsewhere: standing states she did not write, substitute moves, hand-written menus of what she may do.
- **The one-minute line:** code may SENSE (turn the world or herself into a fact), be a HAND (do what she named, return evidence), be ENGINEERING (latency, physics, crash recovery, routing she can always escalate past) or be a HARD LIMIT (two red lines, external content is data + authority only from Eray or her own goal, core safe / G-SEC, secrets, money, dollar fuse, floor reflexes dur / sus / uyu / kapan). Everything else is DECIDING FOR HER and goes: a standing state she did not write, a substitute for the act she named, a hand-written menu of what she MAY do, a per-situation code path, a canned line. Test for any new code: given the same facts, could her mind want something else, and does this code stop, replace or pre-empt that without a hard limit or physics? Lists may only say what a hand CAN do (generated from it).
- **Target:** one mind at two tempos (reply, life loop) over four general self-hands: `kendim` (her holds: requests she accepted, promises, her own standing choices, with her why; visible to Eray), `beden` (pose / go / look / move / stop, returns the body's evidence), `hatirla` (her records by time / topic / kind, with provenance and coverage), `kendime_bak` (what runs, what failed, what her body reported, how she looks). Reachable with no extra model round: reply tags in the chat lane, tool calls in the tool lane / life loop / task engine. Understanding becomes a sense (who spoke to whom, his words, what he asks of her, seriousness, confidence); it stops writing her state.
- **Rejected:** one tool-using agent loop for every turn (tool turn $0.16-0.21 vs chat about $0.02 = about $20/day; first audio 6.3 s -> 11-15 s); replacing the tables with prompts that script the same cases; her own code for behaviour; a rewrite.
- **Stays code:** the hard limits above, reflexes, and evidence (an activity starts or ends only on verified evidence; a command is not proof).
- **Consequences:** holds are facts she drops (a hold applies when she, or his clean words, say so; tainted or unclear sources quarantine); a named move is played exactly or not at all, with the refusal reason recorded and told to her (no substitution); walk gates become facts in her outcome text, dice kept; the old rule-lifetime table and the late quick-action path were stopped and are deleted by wave 1 / wave 2; the gaze order is reflex > her own look > automatic activity gaze; about 40 test files pinned old code decisions and are rewritten or removed as their decisions move into her mind.
- **Migration (`.superpowers/sdd/2026-12-11-limit-run/REPLAN.md`):** wave 1 (A-lite holds as facts, C1 renderer guard + `hatirla` + overheard mark-not-delete, B-lite gesture / roam / gaze, then a review fixer) landed as code + unit tests; wave 2 (quick lane vs reply tag timing, understanding enums slimmed to sense + reflex set, life-loop act menu from the hand registry, authority on every hand call, `/pc` shows holds, tool fold by usage counts) and wave 3 (lessons she writes, leftover word layers deleted, his activity as a seen fact) follow, locked core one at a time.
- **Verification:** for decisions that moved into her mind, unit tests cannot prove behaviour; typed rehearsals on the deaf + silent copy with scenario evals replace them. Nine typed rehearsals have run since (see the 2026-12-12 addendum below); none is a real voice session.
- **Refines (does not rewrite):** ADR-043 (understanding is now a sense; the decision after it is hers), ADR-044 (no clock or table decides how long his words hold), ADR-046 (universal capability and will: general hands, her bargaining, no per-case path), ADR-065 (one mind; the loop gets the `tutma` decision kind and the same hands as the reply).
- **Addendum 2026-12-12 (wave 2 item 1a-1c; code + unit tests + typed rehearsal on the deaf / silent dev copy; NOT verified in a real voice session; locked core B touched: `core/posture/machine.py`, full suite green after the fold and the clip hand: 319 pass):**
  - **E1 removed (refines ADR-052 K3 / E1 and ADR-072):** her own decision (source `self`) may leave a seat of any source and change between floor seats (sitting <-> lying_side), as Eray can; `PostureMachine._decide_self` no longer reads `entered_source` for the verdict (it stays a recorded fact, named in the decision reason), `SELF_LEAVE_FROM` is gone, `body_fiils.kendi_kalkabilir` relaxed the same way. Unchanged: automation asks as `auto` and is refused from any seat; pose lock, grabbed / falling / landing; sleeping / sulking are closed to her own entry (left by standing); ledge rules (`ledge_sitting` -> `sitting` refused "kenarda zaten oturuyor"; sit tag on a ledge is a no-op fact).
  - **Her posture tags are her hand:** `[anim: stand_to_sit | sit | sit_to_stand | lie_down]` in her reply executes as her own decision (`gesture.own_posture`, `choose`, `WHY_OWN_POSTURE`; `core/turn/speech._speaker` sends it as `self` and records the body's outcome via `gesture.note_posture_act`). The understanding writes only a hold for `otur` / `uzan` / `kalk` (`soul/self_control.apply_change`, result `ok: False`, nothing reported as applied); the hold's `eylem` is filled from her tag (`gesture.attach_hold`, `rapport.note_hold_act`) and a posture hold she has left carries a "since then" note (`rapport._since_note`, from the pose trace). Rollback: setting `beden.anlama_oynatir` (default False, env `JARVIS_BEDEN_ANLAMA_OYNATIR`; True = the old code actuation). Review fixes (`REVIEW_W2A.md`): tags act only after the turn gate (`speech._wrap_directives`, M1); the exchange record starts at the utterance (`gesture.begin_exchange` from `turn_control._start_understanding`, M2); posture-request turns go to the full reply lane (`gesture.asks_posture`, S2); the holds block is bounded (`rapport._HOLDS_CHARS` 2400).
  - **Rehearsal evidence (scratchpad `rehearsal_out/`; verbatim lines in `LEDGER.md`):** five runs (`wave1`, `wave1b`, `wave1c`, `wave2a` $0.61, `wave2b` $0.79). `wave2b`: 8 of 10 posture requests done (6 by her own tag, 2 by the not-yet-folded quick lane), 0 posture changes by tag on neutral turns. Found: E1 blocked her own stand (fixed), a stale `[yuru:]` tag raced her sit (guarded by `initiative._oturdu_bu_turda`), "otur ve sus" did nothing in two runs.
  - **Quick-lane fold (item 1d, same day, same status):** under `beden.anlama_oynatir=False` the understanding's quick items `beden` / `git` are not executed by code (`turn.decide_turn` -> "cevap", `run_quick` / `run_quick_late` skip them); her `[anim:]` / `[yuru:]` tags act. Reflexes stay in code: stop, sleep, quit, media, volume, repeat, app open. Her mind gets the request as a fact (`gesture.note_body_request` / `body_request_line`). Reason: a quick lane that moved her body before she spoke was the same "code decides for her" pattern as the stay-put rule; the cause of the silent "otur ve sus" was found elsewhere (the latency wrapper in `brain.ask` hid `on_sentence.gate_probe`; fixed by `speech.set_gate_probe`). The rollback keeps the old path (`run_quick_late`, `hizli_gec`, the typed `_gate` special case, each marked "remove with beden.anlama_oynatir"); `initiative._posture_clash` is removed (two tags run in the order she wrote). Rehearsal `wave2c`: 9 of 10 body requests by her own tag, none by the quick lane.
  - **Clip tags are her hand (decision after `REVIEW_W2C.md`):** a clip tag she writes plays like a posture tag (`gesture._own_clip`); only hard limits refuse it, each with its true reason in the action ledger: Eray in a call, asleep, grabbed / falling / landing, an id the body does not have, a travel / ledge / sulk id (own hands), his asked clip still playing; body / clip off come back from `send_action`. Urge dice, the energy veto and the "just did it" pull remain only for spontaneous code-picked gestures (`pick_for_urge`, `gesture.react`, the jest wake-up). Her urge, energy and recent moves reach her as facts (new line "Hareket etme isteğin: durgun|hafif|belirgin."). Reason: the review showed the teaching text promised a requested move plays regardless of energy while the dice declined it (false «Buyur, salladım.»); a hand she writes with that the code may veto is the substitute-for-her-act pattern. The 8 s verdict wait was removed. **Risk watched:** gesture inflation (the dice gave 0.55 gestures per reply); rehearsals `wave2d` / `wave2e` / `wave2f` show 0 tags and 0 clips in 12 plain chat turns; to be re-watched in real use, not proven.
  - **New hands beyond the plan:** `/pc` "Tuttukları" card with `GET /api/holds` / `POST /api/holds/{id}/withdraw` (he ends only his own open holds; token always; tool door closed) and the tool `kendime_bak` (`klip` / `beden` / `liste`; family `hareket`): the fourth self-hand of the target ("how I look"). Neither has been used live; the family text for `capabilities.py` landed in the evening (U-1, paid eval 0.975).
  - **Open, stated honestly (afternoon wording; partly superseded by the evening bullets below: she now drops a stale hold when asked, 3 of 3; the first open problem was "she does nothing in her own time"; its causes were found and partly fixed late on 2026-12-12, see the last bullet):** **she has never dropped a hold in nine rehearsals.** Stale requests from the seeded state still steer her: a 12-08 «bir dakika boyunca» hold is still valid four days later and she says «Bir dakika susmamı istemiştin…»; wave 1 stopped ending `belirsiz` holds by code and nothing replaced that. This is the old two-week stay-put bug class moved into her mind; the slice is in progress (what the hold line shows: age? session boundary? then verify the drop hand on the copy); it is not done. Also open: unasked `[yuru:]` after a sit (3 of 6), a stray «[sit]» tag, `bu_etkinlik` / `bugun` holds still ended by code, "başını salla" misrouted by the understanding (paid eval), debug logs left in (`cevap_ham`, `etiket_akis`, `LUCY_LOG_CONSCIOUSNESS`). The earlier open items "otur ve sus", interjection status replies without tags and `_posture_clash` are closed in code + typed rehearsal only.
  - **Evening 2026-12-12 (same status: code + tests + typed rehearsal on the deaf / silent copy, or verified offscreen; NOT live):** (1) **Holds she can read.** The hold block now carries age, session boundary, restart fact, his state then / now and whether the content open then is still open; in the life loop the holds had sat inside a 420-char section and were cut off, so they have their own section. Asked "hangi isteklerimi tutuyorsun?" she drops the stale hold 3 of 3; unasked, she does not; after "serbestsin, kalkabilirsin" she stood 3 of 3 but dropped the sit hold only 1 of 3 (it stays open although the block says she is standing). **Decision:** code keeps ending `bugun` / `bu_etkinlik` holds, because that is the scope he stated himself, and tells her once («bitti»: one-shot, `Rica.kodla` / `gorulen`); the `gecerlilik` numbers on 23 seeded holds are kalici 4, belirsiz 15, bu_etkinlik 3, bugun 1 (3 more would stay open if code stopped). (2) **`el` is the general life-loop hand** (registry channel `yasam`, row 37as of ARCHITECTURE): her read / own-domain / move tools in the life loop, only on red-line verdict `serbest`, outside content quarantines a write; the older life-loop kinds are to be folded into it. (3) **Quiet hours stay Eray's hard setting**, now also for lines she decides to say herself in the life loop (the line was already held; she now gets the fact «sessiz saatler açık: söylenmedi (Eray'ın ayarı)» instead of "meşgul"). Reason: it is his explicit request about his own nights, not a code opinion about her; a fact she can see, not a hidden block. (4) **Authority** (W2-4 / W2-4b): unclear words never widen authority and are traced as outside content; audit records carry `kim` / `kanal`. Open and unchanged by design: nothing identifies the speaker, so a voice that says "Lucy, …" acts as Eray (including a red-line approval answer); typed-only money answers are Eray's call. (5) **Animation:** `lucymove/2` calibrated amounts, `base` / `loop` / `blend` format, measured facts in `kendime_bak`; a correction: the stock `wave` clip is a real wave (the afternoon claim of a hand-to-face move was a catalogue-builder artefact: a 6-8 frame front-only sheet). (6) **Open problem, stated honestly: she does nothing in her own time.** In the s16 rehearsal (2 x 900 s idle) the life loop made 17 looks and chose `hic` every time, with two reasons in her own words: «Eray başında değil, sesim boş odada kalır; oturuyorum, canım dolaşmak ya da bir şey söylemek istemiyor, sessizce oturmak yeter.» and «...ayrıca sessiz kalma istekleri hâlâ üstümde, sıkılsam da kendi hâlimde oturmak yeter.» No `el`, no `tutma`, no invented move; so `el` and `tutma` are unit-tested only. Whether this is her mind, the hold block, the hand list or the snapshot is being investigated; no code will force an act (that would be the substitute-for-her-act pattern).
  - **2026-12-12 late: own time (code + tests + typed rehearsal on the deaf / silent copy; NOT a real session).** The investigation found the bias in code-side text deciding for her: the life-loop instruction (`TALIMAT` in `core/mind/self_loop.py`) and one persona line («Boş durmamak için iş icat etmezsin…») told her `hic` was the usual answer, and her reasons echoed those words; speech holds read as "stay still" (no scope shown); no content from her own inner world reached the look; and rehearsal copies wrote the real journal. The fix (OWN-1) is neutral facts, not a push the other way: neutral `TALIMAT`, the persona line replaced by «Bir şeyi canın çektiği için yaparsın, meşgul görünmek için değil.» (character text; Eray was told, no answer yet), urge strength as a word, hold scope as a fact, no chat-habit tail in the life loop, and log isolation for driven copies. Rehearsal: before 0 of 21 looks non-`hic`; after 5 of 24 (4 `not`, 1 `oku`), all on one near-empty notebook page; no `el`; it was not isolated which edit mattered. Next (design only, under adversarial review, `OWN_TIME_DESIGN.md`): a sense for her own inner contents ("Aklına gelenler", `core/mind/akil.py`) plus two notebook facts; no timer, no menu of what she may do, no forced act. Housekeeping on the afternoon "Open" bullet: only its lead-in was changed (the own-time problem is no longer "first open"); the hold-drop item stays as written (it was already marked partly superseded by the evening bullets), and "başını salla" misrouted, the stray «[sit]» tag and the debug logs are left as open because the ledger does not show them closed.

### ADR-074 — Model switch = two settings; purposes name roles, not models (Accepted — in code, unit-tested; NOT live-tested, Eray 2026-12-15)
- **Why:** switching the model took half a day of code edits (Eray 12-15: "model değiştirmek yarım gün sürmesi saçma");
  a buyer must switch models by changing the API route only.
- **Decision:** `llm.brain_model` (env `LUCY_BRAIN`) and `llm.cheap_model` (env `LUCY_CHEAP`), each `provider:model`,
  comma-separated = fallback order (optional `llm.deep_model` / `LUCY_DEEP` for a `derin` tool turn). A purpose has a
  ROLE (`core/model_policy.py` ROLES; `config/agents.json` `roles` overrides): `brain` (chat, live, gunluk) = brain +
  backup pool; `brain_only` (vision, play, yasam_kapi) = brain; `cheap` (everything else) = backup pool (cheap pairs +
  free candidates); `written` = the red-line judge's chain in `agents.json` `purposes`, measured pair by pair
  (`judge._GUVENILIR`), never derived. Provider quirks stay in the adapters (`llm_gateway._SPECS` / `_prepare`,
  `anthropic_provider.profile_for` / `_LEGACY_SHAPES`). `llm_gateway.brain()` is derived ("claude" iff the brain is a
  Claude model). The backup-brain period is a fall BELOW the brain (`brain_fallback.note_served`); the probe pings the
  brain. Supersedes ADR-047's `llm.brain` switch.
- **Equivalence (2026-12-15):** with Bedrock Sonnet 4.6 + Deploy DeepSeek 1214, `build_chain` matches the previous
  steady state (Anthropic key closed) for every purpose; play / yasam_kapi moved from dead first-party Claude to the
  brain. State change agreed with the starter session: Bedrock answering is no longer a backup period, so her eyes and
  vision go to the brain (before: `has_keys("anthropic")` gates sent vision to the OpenRouter outage route).
