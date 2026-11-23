# AGENTS.md — entry point for any AI assistant (Codex, Gemini/agy, Cursor, Claude, …)

Lucy is a persistent digital companion on Eray's Windows desktop (Python 3.12 + a JS/WebGL VRM body). The rules are
the same for every assistant; they live in these files, read in this order:

1. `CLAUDE.md` — permanent project instructions (language protocol, invariant rules, tests/lint policy, red lines).
   It is written for Claude Code but binds every assistant. Claude-only tooling (Workflow tool, subagents, memory)
   has a manual equivalent below.
2. `AI_HANDOFF.md` §0 — current status and the "START HERE" note (the newest dated block at the top of §0).
3. The slice ledger the START HERE note names (`.superpowers/sdd/<date-slice>/SUMMARY.md`; gitignored, local only).
   Open `docs/` files only for the section a task needs (`docs/MODULE_MAP.md` = which file holds what).

Hard limits (Eray, firm): G-SEC stays off (`ozerklik.enabled` false); secrets never in git (`.env`,
`data/api_token.txt`, keys); never commit `data/preferences.json`, `jarvis.db`, `.claude/settings.local.json`; no
push; no money/payments; destructive live tests only on a throw-away folder (see AI_HANDOFF "Operating lessons").
Chat with Eray in Turkish; write records in concise English; Lucy's runtime text stays Turkish.

Working without Claude Code's tools:
- Each task in its own worktree outside the repo: `python C:/Users/Eraychu/Jarvis-wt/suite.py --new-wt <slug>`, work
  in `C:/Users/Eraychu/Jarvis-wt/<slug>`, `git add`, then merge only through
  `python C:/Users/Eraychu/Jarvis-wt/suite.py --gate C:/Users/Eraychu/Jarvis-wt/<slug> -m <message-file>`
  (red = fix and gate again), then `--rm-wt <slug>`. Commits on main also go through the lock:
  `suite.py --exec C:/Users/Eraychu/Jarvis -- git commit ...`. Script copies: `ops/devtools/`.
- Tests: the dedicated test of the module you touched; the full `python tests/run_all.py -j 6` + `python tools/lint.py`
  run inside the gate. Never run Lucy (`run_jarvis3d.py`) from a worktree; live runs only from main under the lock.
- Technical live tests without personality pushback: `python tools/lucy_drive.py claudetest "<command>" [wait_s]`
  (Lucy started with `lucy_drive.py start --dev`; localhost channel flag, not text). Will/affect/relationship memory
  are skipped for that turn; red lines, G-SEC, quarantine and secrets are not. Personality tests use plain `say`.
- Claude Code "Workflow" scripts (under `~/.claude/projects/...`) are just dependency-ordered task lists; follow the
  ledger plan by hand instead.
