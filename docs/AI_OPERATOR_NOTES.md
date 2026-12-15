# AI_OPERATOR_NOTES — tooling facts and gotchas for every assistant

> Facts, not rules. Mission, role and firm limits: `CLAUDE.md` (or `AGENTS.md`). The live board: `AI_HANDOFF.md`.
> Eray's decisions: `docs/ERAY_VIZYON_VE_KARARLAR.md`. Updated 2026-12-15 (ambition-first rebuild).

## 1. Proving Lucy works (fastest first)
- **Replay bench** (`tools/replay_bench.py`): his real past turns, answered free via `claude -p` on his Max plan (say
  the plan % it costs), blind picks when it matters. Can also answer on Deploy DeepSeek (paid, locked).
- **Work bench** (`tools/work_eval.py`): tool-lane jobs, runs on a paid brain — at most one per day, cost stated first.
- **Live copy:** `tools/lucy_drive.py start --dev` (isolated data root under `Jarvis-wt/live/slots/`, mic off), then
  `say`, `claudetest` (dev flag that skips her will for technical checks; red lines, quarantine and secrets still
  apply), `tail`, `shot`, `state`, `stop`. It shares port 8765 and his `/pc` tab and speaks on his speakers — tell him.
- **His real use** is the final proof: `logs/jarvis.log`, her lines, `data/usage.json` (spend: read the provider
  console too — copies write their own ledgers).
- Her windows are excluded from capture (`WDA_EXCLUDEFROMCAPTURE`, `body/pet_windows.py`); for video set
  `JARVIS_ALLOW_SELF_CAPTURE=1` and use `tools/lucy_video.py`.
- Destructive tests only on a throw-away folder: on 2026-11-22 a relaxed ruling let her wipe 54,466 entries of his
  `%TEMP%`. A slot isolates data, not the disk.

## 2. Environment
- System Python 3.12, no `.venv`. Tests `python tests/run_all.py -j 6` (foreground), lint `python tools/lint.py`.
  The pre-commit hook runs a secret scan, lint and fast tests.
- Commit author in this repo: `Eraychu <eraychu@local>` (no global git identity is set; pass `-c user.name/-c
  user.email`).
- Worktrees live in `C:/Users/Eraychu/Jarvis-wt/` (nested ones break ruff). Parallel work: `python
  C:/Users/Eraychu/Jarvis-wt/suite.py --new-wt <slug>`, merge with `--gate <wt> -m <msg-file>`, `--rm-wt <slug>`;
  other commits on the branch via `suite.py --exec`. After changing shared test infra, run the tests that import it.
- Bash heredocs collapse `\\` to `\`: write such files with a file tool.
- Orphans: dead sessions leave `watchdog.sh` / `agy-job` loops and an AI Studio Camoufox proxy (~1.4 GB). A process
  with no live `claude.exe` ancestor is an orphan; the Claude app, Opera, terminal tabs and live MCP servers are not.
- Never put remove/uninstall/delete commands in a runnable `powershell` block in a reply — Eray clicks Run buttons.

## 3. Free text pools (non-secret work only; verify their output)
- **Gemini app (AI Pro):** `C:\Users\Eraychu\gemini-app\` (needs a fresh Firefox cookie export by Eray; never read or
  send `cookies.txt`, `cookies.json`, `cookie_cache/`).
- **AI Studio proxy:** `C:\Users\Eraychu\aistudio-proxy-src\` (`http://127.0.0.1:2048/v1`; sometimes empty/503 —
  retry or switch).
- **OpenRouter free:** `C:\Users\Eraychu\openrouter-free\or_ask.py`; only `:free` ids (the account has paid credit).
- **Antigravity (agy):** Gemini pool; `/usage` in agy shows quota.
- Never send `.env`, `data/`, keys, `jarvis.db` or cookies to any external model.

## 4. Lucy's own brains (runtime, ADR-074)
- Two settings, no code: `LUCY_BRAIN` (default Bedrock Sonnet 4.6: chat, live, diary, vision, play) and `LUCY_CHEAP`
  (default Deploy DeepSeek V4.1 Flash 1214: understanding, background, backup). Judge chain `config/agents.json`.
- Paid lock `llm_gateway.paid_allowed()`: only his own Lucy builds paid keys; copies, benches and dev tools need
  `LUCY_DEV_PAID=1`.

## 5. Reminders Eray asked for
- Remove the legacy `kirmizi_cizgi.v1` approval path once the new one is verified (still in `core/`).
- Present the ~40 default rulings Claude made for him as one grouped page (decisions doc).
- Old live-test-3b leftovers: repeat-jab, 10-min absence, "yapma" on permanent deletion.
