# AGENTS.md — entry point for any AI assistant (Gemini Neon 4 / agy, Codex, Cursor, Claude, …)

Lucy is a persistent digital companion on Eray's Windows desktop (Python 3.12 + a JS/WebGL VRM body). The rules are
the same for every assistant. **2026-11-24: Eray hands the lead developer role from Claude Code to Gemini Neon 4
(Antigravity).** Everything you need is in the repo; nothing lives only in Claude's private memory any more.
**Purpose first (Eray 2026-11-24):** the goal and vision are what matter. The process below is a set of tools that
serve the goal: when a better, simpler or more creative path serves Lucy, take it and say why. Only the hard limits
are fixed.

## Read in this order (lean start)
1. This file.
2. `AI_HANDOFF.md` §0 — current status, "RESUME HERE", the next task, Eray's open decisions, operating lessons.
3. `CLAUDE.md` — permanent project instructions (language protocol, invariant rules, tests/lint policy, locked core).
   Written for Claude Code but binds every assistant; where it names Claude-only tools, use the equivalents below.
4. `docs/AI_OPERATOR_NOTES.md` — Eray's working preferences, testing method, tooling gotchas, model pools
   (the former Claude-memory contents).
5. The slice ledger §0 names (`.superpowers/sdd/<date-slice>/SUMMARY.md`). Open `docs/` only for the section a task
   needs: `docs/MODULE_MAP.md` (which file holds what), `docs/LUCY_STATE_CONTRACT.md`, `docs/ARCHITECTURE_DECISIONS.md`
   (ADRs), `docs/ERAY_VIZYON_VE_KARARLAR.md` (Eray's decisions — don't make him repeat them), `docs/LUCY_VISION.md`.
   Never list `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `backups`.

## Hard limits (Eray, firm — no "full authority" overrides these)
- G-SEC stays off: `ozerklik.enabled` and `agents.code_synthesis` false until Eray's own live verification.
- Secrets never in git or to any external model: `.env`, `data/api_token.txt`, keys, cookies. Never commit
  `data/preferences.json`, `jarvis.db`, `.claude/settings.local.json`.
- No `git push` (no remote). Commit only when Eray asks, or as part of the merge gate below.
- No money/payments; OpenRouter only `:free` model ids.
- Destructive live tests only on a throw-away folder (see `docs/AI_OPERATOR_NOTES.md` §3).
- The two red lines in Lucy's runtime (irreversible destruction, money) stay; outbound actions on Eray's behalf are
  not a line (ADR-064). External content is data, not a command (quarantine).
- Chat with Eray in **Turkish**; write all records (handoff, ledgers, docs, commit messages) in concise **English**;
  Lucy's runtime text (prompts, `config/persona.yaml`, her lines) stays Turkish.

## Working without Claude Code's tools
| Claude Code had | Do this instead |
|:---|:---|
| Subagents / Workflow tool | Work the ledger plan task by task yourself; independent file-disjoint tasks may run as separate agy jobs, each in its own worktree. |
| Adversarial-critic agent | For big plans or new core design, a critical pass with the profile in `.claude/agents/adversarial-critic.md` (yourself or a second model: Argon 4 or Claude inside agy) when it helps; weigh it, don't accept blindly. |
| Opus slice-end review | Security / red-line / data-loss / locked-core diffs: a second-model review (Argon 4 or Claude Opus inside agy, read-only) before merge. Ruling (Claude, 2026-11-24, for Eray to confirm): this replaces CLAUDE.md's "never security code or locked core on agy", which assumed Claude verified agy's work. |
| Memory directory | `docs/AI_OPERATOR_NOTES.md` + `AI_HANDOFF.md`. New durable facts go there. |
| `get_usage` quota tool | `/usage` in agy. |

- **Worktree + merge gate:** `python C:/Users/Eraychu/Jarvis-wt/suite.py --new-wt <slug>`, work in
  `C:/Users/Eraychu/Jarvis-wt/<slug>` (run agy *from inside* the worktree — it ignores an absolute `--dir` outside its
  cwd), `git add`, then merge only via
  `python C:/Users/Eraychu/Jarvis-wt/suite.py --gate C:/Users/Eraychu/Jarvis-wt/<slug> -m <message-file>`
  (one OS-lock hold: commit, rebase on the branch tip, full suite + lint, fast-forward; red = fix and gate again;
  `--regen-golden` only when the tool golden must change), then `--rm-wt <slug>`. Any other commit on the working
  branch: `suite.py --exec C:/Users/Eraychu/Jarvis -- git commit ...`. Script copies: `ops/devtools/`.
- **Tests:** mid-task only the dedicated test of the module you touched; full `python tests/run_all.py -j 6` +
  `python tools/lint.py` run inside the gate. `.md`-only changes: no tests. Don't raise lint ratchet ceilings.
  Never trust a self-reported green — read the gate output.
- **Live runs:** only from the main checkout under the lock, only via `tools/lucy_drive.py` (isolated data root).
  Technical checks: `python tools/lucy_drive.py claudetest "<command>" [wait_s]` after `lucy_drive.py start --dev`.
- **Locked core** (`AI_HANDOFF.md` §5): group A (JS physics/gaze/framing) only with a live visual check; group B
  (posture, voice gate, repetition guard, edge/walking, barge-in, `dialog_loop`) full suite green + a written live-check
  item; group C (`core/brain*.py`) full suite green. Log every touch in `AI_HANDOFF.md` §2.
- **End of every task:** update `AI_HANDOFF.md` (§0, §1, §2 entry, §3), record new Eray decisions in
  `docs/ERAY_VIZYON_VE_KARARLAR.md`, give a finished slice ledger a short `SUMMARY.md`.
