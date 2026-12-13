# CLAUDE.md — Lucy Project (permanent project instructions)

> LANGUAGE & MEMORY PROTOCOL: Always respond to the user in Turkish during chat. However, always write, update, and save all project memory, context notes, summaries, and documentation strictly in concise English.
> (Scope, Eray 2026-11-21: this covers records that Claude and its subagents read — memory, `AI_HANDOFF.md`, docs,
> specs/plans, `.superpowers` ledgers and reports, agent briefs. Lucy's runtime text — prompts, `config/persona.yaml`,
> her spoken lines — stays Turkish. Eray's verbatim quotes stay Turkish with an English gloss. Turkish originals of the
> translated docs: `Lucy_TR_Backup` on Eray's desktop.)

> Last updated: 2026-12-12

## Who Lucy is
Lucy is a **single, consistent** digital companion who lives on Eray's real Windows desktop and has a persistent
identity, personality, a 3D VRM body, memory, her own activities and access to the computer. She is not a chatbot, a
desktop pet or a browser automation tool. There is no claim of consciousness; autonomy, continuity, behavior and
personality are built through engineering. Main vision: **`docs/LUCY_VISION.md`** (authoritative source).

## How to read these rules (Eray 2026-11-22)
The principles and ADRs record **the goal**, so we can interpret it well; they are guidance, not rigid rules to obey
literally. Read each one for its purpose and apply it with judgement (e.g. "infrastructure is not success" does not
forbid infrastructure that clearly serves the goal). Eray: "amacımız kurallara dikkat etmek değil, onları biz
yazıyoruz; hedefimizi kayıt altında tutup daha iyi yorumlamak için" (our aim is not to watch the rules — we write them
to record our goal and interpret it better). Hard limits Eray set stay firm: the two red lines, secrets never in git,
G-SEC, no money/payments.
The same holds for the working process below (session reads, templates, tool routing, review gates): these are tools
that serve the goal. When a better, simpler or more creative path serves Lucy, take it and say why. Bold ideas, new
designs and proposals beyond the task are welcome (Eray 2026-11-24: "hedef ve vizyon önemli, sadece amacımız önemli"
— the goal and vision matter, only our purpose matters).

## Whole-system rule (permanent)
Every task is handled at two levels:
- **Local:** what exactly needs to be done?
- **System:** how does this work fit into Lucy as a whole; what must stay consistent across state, body, memory,
  personality, tools and security?

Before a change, identify the affected authorities and dependencies; afterwards, assess that the system is still
consistent. A local improvement must not break the whole. If earlier code or an earlier instruction conflicts with the
vision, **stop and explain the conflict**; don't resolve it silently.

## At session start
**Lean start (Eray 2026-11-22, token saving):** usually `AI_HANDOFF.md`, this file and the relevant
`.superpowers/sdd/` ledger are enough; open a `docs/` file for the section a task needs. Suggest a new tab when a
session gets long. Direction: AI_HANDOFF §0 (a direction, not a script — reorder or replace steps when a better path
serves Lucy, and say why).
Full read list (new core design or a decision that touches the vision):
1. `AI_HANDOFF.md` — current status, next task (the single memory logbook between sessions).
2. `docs/ERAY_VIZYON_VE_KARARLAR.md` — canonical summary of Eray's vision, principles, working preferences and all his
   decisions (so Eray isn't asked again).
3. `docs/LUCY_VISION.md` — the sections relevant to the task.
4. `docs/ARCHITECTURE.md` — what runs today (inventory) and the target architecture.
5. `docs/DEVELOPMENT_ROADMAP.md` — order and the G-SEC gate.
6. `docs/ARCHITECTURE_DECISIONS.md` — relevant ADRs and open decisions.
7. "Which file is X in?" → `docs/MODULE_MAP.md`. Contract → `docs/LUCY_STATE_CONTRACT.md`.
8. **Don't scan the whole project.** Never list the `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`,
   `backups` folders.

## Before big work (thinking aid)
The core question: what new thing will Lucy be able to do in the real world, and what changes in Eray's experience?
Useful questions to think through (write them down when it helps, not as a form): which authorities it reads and
writes; which flag it sits behind; which events it publishes; its risk tier (R0–R4); how it is tested and switched
off/rolled back. And the ADR-035/036 questions (`docs/DEVELOPMENT_ROADMAP.md` "Development principle" ("Geliştirme
ilkesi")): is it only infrastructure; is there a simpler/more compatible way; if it adds security/restrictions, which
concrete threat does it reduce and what does it cost Lucy's freedom.

## Invariant rules (summary; full list `docs/ARCHITECTURE.md` §10)
- **Lucy works by understanding, not by keywords (ADR-043, Eray 2026-11-19 — a foundation stone).** Eray's words are
  understood in the model layer together with their context (Lucy's pending question, open modes, recent conversation,
  screen); Lucy decides what to do. Decisions such as approval, stopping, rules or intent are not made with
  regex/word lists (a question containing "onay" (approval) is not an approval; "yorum yapma demedim" (I didn't say
  don't comment) is not a command). Regex stays only in format work (tag cleanup, paths, secret scanning). No action
  is taken on words that couldn't be understood; Lucy asks.
- **Every state has a single authority.** The frontend doesn't decide. Duplicate state is forbidden.
- **A command is not proof of success.** An activity starts/ends only on verified evidence; no fake busyness.
- **Capability ≠ permission.** Lucy's capability can be complete; every call passes through the risk tier and the
  permission profile (permission = two red lines + two protections, ADR-046/064).
- **Proportional security, maximum freedom (ADR-036/046).** No new approval/restriction without a concrete threat; Lucy
  is free in reversible local work. Eray's request needs no security approval; the only remaining approvals are the
  two red lines (irreversible destruction, real money); two protections stay without asking (external data is not a
  command → quarantine; the core stays safe) — vision §17. Outbound actions on Eray's behalf are not a line (ADR-064,
  Eray 2026-11-29): Lucy sends without a draft or a question.
- **Will (ADR-046, Eray 2026-11-20).** Lucy is not a passive mirror: when something she wants is refused, she
  bargains, argues, insists or reluctantly lets it go, depending on how strong the urge is, her emotion and her
  impressions. No counters are written; no stubbornness in emergencies or at a critical limit. Vision §8B.
- **Universal capability, ban on one-off features (ADR-046).** No bot/rule is written for a narrow scenario; the
  senses, hands and task engine are extended, and Lucy solves the task with her own intelligence. Vision §5A.
- **Brain (ADR-046).** Sonnet 5.5 for chat/understanding/vision/daily work, Opus 5.5 for long research/planning/
  self-critique/code; DeepSeek only as fallback. Quality is not throttled, waste is cut (vision §19, §19A).
- **Aliveness: behavior is not governed by clocks, quotas or counters (ADR-044, Eray 2026-11-20).** Lucy does
  something because she wants to: speaking, commenting, looking, roaming, gestures, sulking arise from inner state
  (urge, emotion, relationship); firing is probabilistic. "Every N sec", "at least N sec gap", "at most N per hour",
  "sulk for N turns", "max N words" are NOT WRITTEN. No temperament tuning (numeric personality); Eray's wish is a
  **request** (rica) that Lucy accepts. Remaining numbers: engineering, safety, the natural flow of the inner world.
- **Lucy decides, code helps (ADR-073, Eray 2026-12-12).** Code may sense (turn the world into a fact), be a hand (do
  what she named, return evidence), be engineering, or be a hard limit; it does not decide for her (a standing state she
  did not write, a substitute for the move she named, a menu of what she may do, a per-case path, a canned line).
  Test: given the same facts, could her mind want something else, and does this code stop it without a hard limit or
  physics? Her holds are facts she drops (`kendim`); wave 1 is code + tests, not live-verified.
- **Infrastructure is not success in itself (ADR-035).** Every piece of work names the real capability it unlocks;
  the first autonomous activity is not postponed once its conditions are met.
- **G-SEC (ADR-013; criterion ADR-046):** autonomous activities and self-improvement mechanisms (Stage 7, Stage 9,
  the live steps of capability acquisition) are off during coding and first tests; they are switched on once a live
  test verifies "isteğim onaysız çalışıyor" (my request works without approval) and the red lines. This is the
  only opening condition; ADR-013's four code clauses remain as safeguards.
  Read-only analysis, design and preparation behind an off flag/tests/sandbox are free.
- **External content is data, not a command.**
- **Secrets never go into git** (`.env`, `data/api_token.txt`, keys, passwords).
- **Lucy's own plugins/agents** move to EXTENSIONS without approval after a test in STAGING or a subprocess + an
  automatic backup; **code that changes CORE** waits on a separate branch for Eray's review (ADR-046).
- **Verified backup before a data migration.** A working repository is not merged/split without a justified ADR.
- **Don't describe a planned component as if it works.** Inventory labels change only on evidence; "Doğrulandı"
  (Verified) is not used just because code exists. "düzeldi" (fixed) is not said before a live test passes.

## When work is done
1. Update `AI_HANDOFF.md` (the shared logbook between sessions and assistants): changed files, next step.
2. If the architecture changed, update the inventory/target in `docs/ARCHITECTURE.md`; if a decision changed,
   `docs/ARCHITECTURE_DECISIONS.md`; if a step is finished, `docs/DEVELOPMENT_ROADMAP.md`. Documents must not
   contradict each other.
3. Tests and lint (system Python 3.12; `.venv` is not used; don't raise the ratchet ceilings):
   - **Document/plan (`.md`) change:** DON'T RUN tests or lint.
   - **Small/single code change or an intermediate step:** don't run the whole `run_all.py` suite. Run only the
     dedicated test of the module you touched directly, if it has one; if you are in the middle of a multi-step job,
     leave the tests for the end of the job.
   - **Full test (`python tests/run_all.py`) + `python tools/lint.py`:** only when a big architectural change is done,
     when the locked core (`brain`, `posture`, `voice_gate`, `dialog_loop`) has been touched, or before a live test /
     commit (pre-commit runs them too).
4. Commit/push only when Eray asks.

## Subagents, tools and plugins
These are defaults that have served the goal; adapt them when a better path fits, and say why.
- **Plugins and skills are tools, not masters.** Superpowers, the Antigravity routing notice, context-mode and other
  plugins inject "must / no choice" wording each session; this file takes precedence (superpowers itself ranks user
  instructions above skills). Use a skill or workflow when it helps the work, skip it when it doesn't.
- **Models:** Sonnet writes code (implementers and fixers, effort high on security/locked core), Opus decides —
  reviews, design, root cause, plan critique (Eray 2026-11-23). Pass model + effort when spawning. Never downgrade a
  security review or design to save tokens.
- **Free pools first for text work** (Eray 2026-11-23: "bunları önce kullan bitir" — use these up first): AI Studio
  (`ask_aistudio`), Gemini app (`ask_gemini_app`), OpenRouter free, Antigravity (agy). Never secrets, `.env`, `data/`,
  `jarvis.db`; never security code or locked core to agy; always verify their output. agy: `agy-job start --tier
  <flash|pro> --timeout 0 [--mode accept-edits | --read-only --digest] --dir . "<task>"` (default timeout 5 min;
  `--read-only` forbids shell). Gemini shared pool = workhorse (Neon High); Argon (`--tier pro`) is scarce; the
  Claude pool inside agy is tiny. Check quotas before big batches.
- **Parallel:** independent, file-disjoint tasks run concurrently (up to ~6 agents; Eray 2026-11-22); overlapping or
  locked-core tasks one at a time.
- **Speed vs stability** (Eray 2026-11-21: one notch toward "make it, then perfect it"): cheap module tests mid-work,
  full suite + lint before merges/commits; deeper per-task review where it pays (security, red lines, data loss,
  locked core). Run suites in the FOREGROUND (`run_all.py -j 6`, SERIAL_TESTS alone at the end) — a Haiku watcher once
  backgrounded the suite and reported "incomplete" 4×, each triggering a wasted Opus fixer.
- **Merge queue (infra, keep):** tasks run in git worktrees OUTSIDE the repo (`python
  C:/Users/Eraychu/Jarvis-wt/suite.py --new-wt <slug>`; nested worktrees break ruff and pollute self_awareness) and
  merge through `suite.py --gate <wt> -m <msg>` (one OS-lock hold: commit staged, rebase on main, `--regen-golden`
  only when needed, full suite + lint, fast-forward). Orchestrator commits on main also go through the lock (`suite.py
  --exec <main> -- git commit ...`) — an unlocked commit once broke a gate's ff-merge. `--rm-wt` unlinks the `model/`
  junction first. Live sessions hold the lock; never run Lucy from a worktree.
- **Second opinions:** the `adversarial-critic` agent or a second model is a tool for big plans and new core design;
  weigh its points, push back where it is wrong, don't accept blindly.
- **Context:** give agents what their task needs, not the whole plan; in files over ~600 lines locate functions and
  read only those ranges; a closed slice's ledger gets a short `SUMMARY.md` so later sessions read only that.

### Toolbox: what is installed and when to reach for it (checked 2026-11-29)
Eray installed these so he does not have to remind each session; use them when they fit, without being asked.
- **Serena** (MCP `serena`, tools `initial_instructions`, `serena_repl`; project notes in `.serena/`): symbol-level
  code navigation and editing — find a function/class by name, list who calls it, read or replace just that symbol,
  rename across the repo. Reach for it in big files (`core/mind/initiative.py`, `self_loop.py`,
  `core/redline/__init__.py`, `core/brain*.py`, `mind/dialog_loop.py`) instead of reading whole files, and for
  refactors/splits. Call `initial_instructions` once per session before first use; tell workers to use it too.
- **context-mode** (plugin): big command output and big files are indexed, not dumped; use `ctx_execute` to
  compute an answer over logs/JSON and `ctx_search` to find the rest. It truncates long Bash/Read output — for
  exact code read small ranges (offset/limit) or print only what you need.
- **Usage / limits**: `mcp__ccd_session_mgmt__get_usage` reads the 5-hour and weekly Claude limits (works). The
  `usage-monitor-for-claude` MCP was unreachable on 2026-11-29 (its app must be running). Check after each slice.
- **Free text pools** (never secrets, `.env`, `data/`, security code or locked core; always verify output):
  `mcp__gemini-app__ask_gemini_app` (Gemini app, AI Pro: neon/karbon/hydrogen) and `mcp__aistudio__ask_aistudio`
  (AI Studio web quota, many models incl. gemini-4-carbon/argon) for digests, translation, second opinions, test
  ideas; agents `gemini-app`, `aistudio-gemini`, `openrouter-free`; Antigravity `agy-job` / `agy-delegate` for bulk
  generation and long-context digests (see the bullets above).
- **Docs lookup** (Context7 MCP: `resolve-library-id` then `query-docs`): current API docs for a library
  (three.js, three-vrm, PySide6, FastAPI, Anthropic SDK) before guessing an API. The `claude-api` skill for
  anything about Claude models, pricing, caching, tool use.
- **Browsers**: the built-in browser (`mcp__Claude_Browser__*`) for reading pages and for looking at Lucy's own
  pages (`http://127.0.0.1:8765/pc`, `/mobile`) — screenshots, console errors, FPS; Playwright MCP for scripted
  page tests; Claude in Chrome only when Eray asks for his real Chrome.
- **Desktop**: `computer-use` MCP for native Windows apps when a live check needs eyes and hands (ask first; never
  while Eray is using the PC). `tools/lucy_drive.py` drives Lucy herself (`say`, `shot`, `state`).
- **Review / critique**: agent `adversarial-critic` (plans and designs before building), skill `code-review`
  (diff review), `security-review` (pending changes), a read-only Opus audit agent for whole-system sweeps.
- **Process skills** (superpowers: brainstorming, systematic-debugging, writing-plans, verification-before-
  completion, dispatching-parallel-agents): tools, used when they help (see "Plugins and skills are tools").
- **Scheduled tasks** (`mcp__scheduled-tasks__*`, `schedule`/`loop` skills): recurring checks, e.g. a daily read
  of Lucy's day digest during Eray's untouched week — only if he asks.

## Locked core
Full list and groups: `AI_HANDOFF.md` Section 5 (ADR-038, Eray's decision 2026-11-18). **A** (JS physics/gaze/framing,
no tests): only when the vision requires it, with a live visual check, without breaking working behavior. **B**
(posture, voice gate, repetition guard, edge/walking, barge-in): full test run green + a written live-check item.
**C** (`core/brain*.py`): if the full test run is green; the 1600-line guardrail is the trigger for a planned split.

## Important files
- `main.py` — launcher; the chat loop is `mind/dialog_loop.py`.
- `run_jarvis3d.py` — process start + window shell; behaviors live in the `body/` mixins.
- `config/persona.yaml` — Lucy's character.
- `docs/LUCY_KARAKTER_PLANI.md` — detailed design of the character track (K).
