# AI_OPERATOR_NOTES — working knowledge shared by every assistant

> Created 2026-11-24 as the shared copy of Claude's private memory; slimmed 2026-12-14 to match the one-page
> `CLAUDE.md` (the previous version is in git history). These are facts and context, not a rulebook: priorities and
> firm limits live in `CLAUDE.md`, status in `AI_HANDOFF.md`, Eray's decisions in `docs/ERAY_VIZYON_VE_KARARLAR.md`.
> Eray's quotes stay Turkish with an English gloss.

## 1. Goals behind Lucy's design (read for purpose; better methods welcome)
- **Lucy decides, code helps (ADR-043/044/073).** Her understanding and inner state decide what she says and does;
  code senses, acts as her hand, or enforces a hard limit. Why: 2026-11-19 a regex approval parser took the question
  "Ne için lazım onay?" as a yes and a click ran; fixed numbers felt "robotik"; on 2026-12-12 Eray stopped a batch of
  per-case slices ("herboku tek tek yazmamalıyız"). Word lists, quotas and per-scenario rules are the usual smell.
- **No artificiality.** Canned lines, fillers and scripted reactions feel fake to him ("yapay cümleler duymak
  istemiyorum"); show him her lines and let him judge.
- **Quality is not throttled; waste is cut.** On 2026-12-14 a blind test on his real turns showed a lean prompt
  (persona + history + few facts) beat the full prompt — trimming waste improved her.

## 2. Working with Eray
- He wants a partner: ideas beyond the task, open disagreement, decisions where the vision answers, questions only
  on what is truly his (taste, his experience, money, red lines) — asked all at once. His remarks are input, not
  orders, unless he says "kesinlikle" (2026-11-29).
- Fix causes, not symptoms; anything (prompts, persona, ADRs, architecture) may change to reach the goal; delete
  replaced code instead of leaving switches behind.
- What counts is what he experiences next time he opens her; he gets no test checklists — we read his real logs.
- Pending reminders he asked for: remove the legacy `kirmizi_cizgi.v1` approval path once verified (still in `core/`);
  present the ~40 default rulings (K1–K30, E-rulings; §8 of the decisions doc) as one grouped page; old live-test-3b
  leftovers (repeat-jab, 10-min absence, "yapma" on permanent deletion).

## 3. Testing Lucy
- First choice: the free replay bench (his real past turns, `claude -p` on the subscription, blind picks when it
  matters). Paid runs state their cost first.
- Live copy: `tools/lucy_drive.py start --dev` (isolated data root under `Jarvis-wt/live/slots/`, mic off by
  default), then `say`, `claudetest` (dev-channel flag that skips her will for technical checks; red lines,
  quarantine and secrets still apply), `tail`, `shot`, `state`, `stop`. The copy shares port 8765 and his `/pc` tab
  and speaks on his speakers — tell him first. Barge-in/voice paths can't be tested remotely.
- Destructive tests only on a throw-away folder (firm limit): 2026-11-22 Lucy wiped 54,466 entries of his `%TEMP%`
  because an unconfirmed default ruling (K19) relaxed it. The slot isolates data, not the disk.
- Her windows are excluded from screen capture by design (`WDA_EXCLUDEFROMCAPTURE`, `body/pet_windows.py`); for video
  set `JARVIS_ALLOW_SELF_CAPTURE=1` and use `tools/lucy_video.py`.
- VALORANT (Vanguard): no synthetic input or heavy suites while it runs (ban risk; firm limit).

## 4. Environment and tooling gotchas
- System Python 3.12 (no `.venv`). Tests `python tests/run_all.py -j 6` (foreground), lint `python tools/lint.py`.
- Bash heredocs collapse `\\` to `\`: files containing backslashes are safer via a file-write tool.
- Worktrees live in `C:/Users/Eraychu/Jarvis-wt/` (nested ones break ruff). Commits on the branch go through
  `suite.py --exec` (an unlocked commit once broke a gate's fast-forward). After changing shared test infra, run the
  tests that import it.
- Orphans: dead sessions leave `watchdog.sh` / `agy-job list | awk` loops and an AI Studio Camoufox proxy (~1.4 GB)
  running. A process with no live `claude-code\…\claude.exe` ancestor is an orphan; the Claude app, Opera, terminal
  tabs and live MCP servers are not.
- Never put remove/uninstall/delete commands in a runnable `powershell` block in a reply — Eray clicks Run buttons.

## 5. Free text pools (non-secret work only; check their output)
- **Gemini app (AI Pro):** `C:\Users\Eraychu\gemini-app\` (needs a fresh Firefox cookie export by Eray; never read or
  send `cookies.txt`, `cookies.json`, `cookie_cache/`).
- **AI Studio proxy:** `C:\Users\Eraychu\aistudio-proxy-src\` (`http://127.0.0.1:2048/v1`, starts on first use, stops
  when idle). Sometimes empty/503 — retry or switch.
- **OpenRouter free:** `C:\Users\Eraychu\openrouter-free\or_ask.py`; refuses ids not ending in `:free` (paid credit
  on the account — money limit).
- **Antigravity (agy):** Gemini shared pool (Neon = workhorse); Argon and the in-agy Claude pool are small. `/usage`
  in agy shows quota.
- Never send `.env`, `data/`, keys, `jarvis.db` or cookies to any external model.

## 6. Lucy's own brain (runtime)
- ADR-046: Claude Sonnet 5.5 for chat/understanding/vision, Opus 5.5 for deep work; other providers as fallback. On
  2026-12-14 the Anthropic API credit ran out and she falls back to weaker models until Eray tops up (see
  `AI_HANDOFF.md`).
