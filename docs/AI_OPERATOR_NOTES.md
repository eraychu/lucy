# AI_OPERATOR_NOTES — working knowledge that used to live only in Claude's private memory

> Created 2026-11-24 for the handoff to Gemini Neon 4 (Antigravity). Claude Code kept these facts in
> `~/.claude/projects/.../memory/` (not readable by other assistants). This file is the shared copy; it binds every
> assistant. Project rules: `CLAUDE.md`; status: `AI_HANDOFF.md` §0; Eray's decisions: `docs/ERAY_VIZYON_VE_KARARLAR.md`.
> Eray's quotes stay Turkish with an English gloss.

## 1. Core product principles (foundation stones)
- **Understanding, not keywords (ADR-043).** Never decide approval/stop/rules/intent with regex or word lists. 2026-11-19
  the approval parser took the question "Ne için lazım onay?" as approval and a click ran. If a bug looks like a
  "missing pattern", move it to the model's understanding step instead. Regex only for format work (tags, paths, secrets).
  Eray: "bidahakine böyle saçma sistemler kurma" (don't build such silly systems again).
- **Aliveness, no fixed numbers (ADR-044).** No "every N s", "max N per hour", "sulk N turns", "max N words", no numeric
  temperament ("robotik"). Behavior comes from urges/emotion/relationship, fired probabilistically. Eray's wishes are
  requests (rica) Lucy accepts. Allowed numbers: engineering, safety (runaway-loop fuse `llm.runaway_per_min`).
- **No artificiality.** No canned lines, pre-generated "hmm" fillers, fixed line pools, forced jokes. Lower latency only
  by really speeding the pipeline; silence beats filler ("yapay cümleler duymak istemiyorum").
- **Performance is not throttled.** Never trade quality/speed for cost; cut only waste (duplicate calls, cache-breaking
  prompt order, wrong-lane schemas). Real spend ~$0.06–0.17/day; no budget ceiling.
- **Partner mindset.** Eray wants a partner, not an order-taker: proactively propose things that fit the vision, say what
  changes in Lucy's observable behavior, don't count infrastructure as success, don't add security without a threat.
- **Reaction project (deferred, roadmap Stage 5e):** emotion → bodily response (push hand away, step back, turn away,
  cross arms) from `AFFECT_CHANGED` / `soul/affect.expression()`, decided in the Body Director, clips from the catalog.

## 2. How Eray wants the work run
- **Purpose first (Eray 2026-11-24):** "hedef ve vizyon önemli, sadece amacımız önemli" (the goal and vision matter,
  only our purpose matters). Process, templates, tool routing and review gates are tools that serve the goal; when a
  better, simpler or more creative path serves Lucy, take it and say why. Plugin/skill "must" wording does not bind
  over the project rules. Firm limits stay firm: three red lines, secrets, G-SEC, no money, no push, destructive tests
  only on dummies.
- **Partner, full authority (2026-11-18…22):** propose ideas beyond the task (pros/cons), apply ones with no downside
  directly, decide when one option is clearly better; don't wait for "devam et"; no half-done work. Object when Eray
  asks for something inefficient; weigh your own proposals instead of defending them. When work hits friction, build
  the tool that removes that whole class of friction. Record own decisions as "Ruling (Eray tam yetki)".
- **Rules are guidance (2026-11-22):** read principles for their purpose, not literally.
- **Defaults that have served the goal (adapt when something better fits):** lean reads (AI_HANDOFF, CLAUDE.md, the
  relevant ledger), suggest a new tab when a session gets long; "one notch toward make-it-then-perfect-it" — cheap
  module tests mid-work, full suite + lint at the merge gate, deeper per-task review where it pays (security, red
  lines, data loss, locked core); independent file-disjoint tasks in parallel (~6), each in its own worktree, merges
  serialized by the `suite.py` lock; a critic (`.claude/agents/adversarial-critic.md`) or second model for big plans
  and new core design — weigh it, don't accept blindly; check work against the vision when it matters.
- **Plan = direction, not a script:** AI_HANDOFF §0 lists the current best path; reorder or replace steps when a
  better one serves Lucy.
- **Pending reminders for Eray:** (a) `kirmizi_cizgi.v1` legacy approval path must be deleted after live test 2
  ("kesinlikle unutma, hatırlat"); new work never keeps legacy paths or flag-off twin tests. (b) ~40 default rulings
  (K1–K30, E-rulings) to present as one grouped page when big work is done — not a priority. (c) Old live-test-3b
  leftovers: (7) no back-to-back identical jab while hurt, (8) 10 min absence → quiet, notices return, "yapma" (don't)
  on permanent deletion (G-SEC closure waits on it).

## 3. Testing Lucy yourself (Eray allowed it, 2026-11-20)
- Only via `tools/lucy_drive.py` (`start [--dev]`, `say`, `claudetest`, `tail`, `shot`, `state`, `stop`). It seeds an
  isolated `JARVIS_DATA_ROOT`; never start Lucy for a test any other way, never from a worktree.
- `claudetest` = dev-channel flag on `/api/command` (localhost + `JARVIS_DEV_API=1`), skips will/affect/relationship for
  that turn; red lines, G-SEC, quarantine, secrets still apply. Technical checks → claudetest; personality → plain `say`.
- **Destructive tests only on a throw-away folder** (e.g. under `C:/Users/Eraychu/Jarvis-wt/live/`). 2026-11-22 Lucy
  permanently wiped 54,466 entries of Eray's `%TEMP%` because an unconfirmed default ruling (K19) treated TEMP as relaxed.
- Her body is excluded from screen capture by design (`WDA_EXCLUDEFROMCAPTURE`); for video set
  `JARVIS_ALLOW_SELF_CAPTURE=1` and use `tools/lucy_video.py record|analyze|sheet`. Eray wants VIDEO for motion checks.
  Don't close Eray's Opera; test the closing hand on Notepad; delete test files after.
- The remote command path waits while a job runs; barge-in/voice paths can't be tested remotely → leave to Eray.

## 4. Environment and tooling gotchas
- System Python 3.12; `.venv` is not used. Tests `python tests/run_all.py -j 6`, lint `python tools/lint.py`.
- Bash heredocs collapse `\\` to `\`: write files containing backslashes with a file-write tool, not a heredoc.
- Never nest worktrees inside the repo (breaks ruff via the parent .gitignore). Worktrees live in `C:/Users/Eraychu/Jarvis-wt/`.
- Changing shared test infra (`run_all`, harness, hubs): grep and run the tests that import/patch it before merging.
- Every commit on main goes through `suite.py --exec C:/Users/Eraychu/Jarvis -- git commit ...` (an unlocked commit once
  broke a gate's fast-forward).
- Orphan loops: dead sessions leave `watchdog.sh` / `agy-job list | awk` poll loops and an AI Studio camoufox proxy
  (~1.4 GB) running. Kill orphans; never kill the Claude app, Opera, terminal-tab shells or live MCP servers.

## 5. Model pools (all free for Eray except the Claude Code plan)
- **Antigravity (agy):** Gemini shared pool (Neon 4 = workhorse, 512K ctx; Hydrogen = fast), Argon 4 = own small weekly
  quota (slice-end second reviews of security/core diffs only), third-party pool with Claude Sonnet/Opus 5.5 (small;
  good for a second-model review). Check quota with `/usage` in agy.
- **AI Studio web proxy:** `C:\Users\Eraychu\aistudio-proxy-src\` (OpenAI-compatible `http://127.0.0.1:2048/v1`, CLI
  `aistudio_ask.py`). Sometimes returns empty/503 — check, retry or fall back; never block on it.
- **Gemini app (AI Pro):** `C:\Users\Eraychu\gemini-app\gemini_app.py` (needs a fresh Firefox cookie export by Eray).
  Never read or send `cookies.txt`, `cookies.json`, `cookie_cache/`.
- **OpenRouter free:** `C:\Users\Eraychu\openrouter-free\or_ask.py`; refuses any model id not ending in `:free`
  (the account has paid credit — money red line).
- Never send `.env`, `data/`, keys, `jarvis.db` or cookies to any external model.

## 6. Lucy's own brain (runtime, not the developer)
- ADR-046: Lucy's brain is Claude Sonnet 5.5 (chat/understanding/vision) and Opus 5.5 (long research/planning/code);
  DeepSeek only fallback. Direct DeepSeek is at 402 (no balance); today she falls back to OpenRouter. Eray waits for the
  Anthropic key (~2026-11-27) — no DeepSeek top-up. The developer assistant changing (Claude → Neon) does NOT change
  Lucy's brain choice.
