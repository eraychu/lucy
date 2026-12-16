# Hands v3 — faster than Eray

2026-12-16. Eray: "benden hızlı kullansın ... amacımız eskisini düzeltmek değil ... mümkün olan en iyi, en hızlı bilgisayar
kullanma ... benim bilmediğim noktalar olabilir". Not a patch of v2: the end state, measured, and the first big step.

## Where the seconds go today (measured 12-16, `logs/eval/computer_20261216_001944`)
| job | spoken → done | parts |
|---|---|---|
| Calculator 37×12 | 13.6 s | understanding 2.6 + brain 2.5 + executor 4.8 (2 model calls) + closing ~1.5 |
| Notepad append + save | 90 s | executor 75 s: 11 model calls fighting stale element tokens and a refused background Ctrl+S |
| Character Map Ω | 137 s, fail | owner-drawn grid not in UIA, disabled button, pixel fallback |

One model decision costs ~2.5 s at best whatever the model (probe 12-16 on the real executor request: DeepSeek 1017 warm
2.4 s / cold 8.4 s, 1214 3.4 / 7.7, Groq gpt-oss-120b 2.6 s then rate-limited, Bedrock Sonnet 4.6 2.8 s). A human does
these jobs in 3-6 s. So speed = **fewer model calls**, not faster ones.

## What the field knows (research digests 12-16)
- cua-speedrun (arXiv 2609.40284): fast agents win by fewer generated tokens and calls; batching 183 → 127 s; instant
  screenshots without a settle wait made agents slower. OSWorld-Human: planner/reflection calls are 75-94% of latency.
- Replay of compiled successful runs ("muscle memory"): PreAct 8.5-13x faster warm replays, verify before trusting;
  EchoPath ~60% less time, 91% replay success; Stagehand / Simular self-healing caches. The only credible way past human
  speed: zero model calls on repeated jobs, one batched call on new ones.
- Windows: Microsoft Research HCU (Oct 2026, MIT; refs bound before compression, stale-ref guard, 64-action batches, AX
  diffs) beat cua-driver on Windows Agent Arena 80.9% / 220 s vs 71.9% / 344 s — built for a desktop the agent owns.
  **Child sessions** (`WTSEnableChildSessions`, what Power Automate's picture-in-picture uses, Win11 Pro) give an agent its
  own input queue: real foreground input without touching Eray's mouse. Agent Workspace has no third-party API yet.
  Media: Windows SMTC API for play/pause/next with no auth. Character Map: type the character (KEYEVENTF_UNICODE) or put it
  on the clipboard instead of hunting the grid.

## End state
Eray says a job; it is done and verified before he could have reached for the mouse.
1. **Reflexes (muscle memory).** Every job her hands finish and verify is compiled in the background into a reflex: a
   named, parameterised step list with name-based targets (role + name, resolved against a fresh read at replay time) and
   a check of the result. She sees her reflexes in her hands tool and calls one by name with values: zero model calls,
   ~1 s. A reflex that fails hands the job to the executor in the same call (no extra hop for her); two failures drop it.
2. **One-shot executor for new jobs.** The first call already holds the window list and the target's tree; it writes the
   whole job as one batch. The driver layer heals itself inside the call: a stale element token is re-bound by its role +
   name; a step the background refused is re-sent in the foreground when Eray's hands are quiet. No model hop for either.
3. **Deterministic channels first** (shell, URIs, settings, SMTC media, clipboard) — her direct tools, unchanged.
4. **Her own seat** (later): a child session for long or focus-hungry jobs (installs, research, canvas work) so real
   foreground input never meets Eray's hands; HCU-style hands inside it.
5. **Thin core** (Bet 5): the understanding call and the closing call leave the critical path; the action decision rides
   the one brain call.

## What was built 12-16 (not reflexes yet)
- **Lean hands** (`core/hands/lean.py`, `hands.lean`): the target window's tree goes in, short command lines come out
  (`click N`, `set N metin`, `menu Dosya > Kaydet`, `check N ~ metin` ...); code runs them as `run_steps` through the
  same gate and verifies the checks. One model call per new job, zero when Lucy writes `adimlar` herself. Anything it
  cannot finish goes to the full executor with what it did (nothing is undone).
- **Rails learned on the live bench** (each one was a real failure 12-16):
  - no untargeted typing (background hands: text goes to a field or nowhere); `set` on a filled field must keep the
    whole old text (`set!` replaces on purpose; `set N ?` is refused);
  - a check true before the job proves nothing; a changed `?` read is reported as a READ for Lucy to judge, not as
    "doğrulandı"; a check that failed stays the bar in later rounds (the model may replace it, never drop it);
  - shortcuts do not reach modern apps in the background: save/copy go through the menu. `menu A > B` tries the driver's
    `invoke_menu`, and when it cannot (Win11 Notepad: "segment 1 was not found", returned as an ORDINARY result and with
    "Dosya" left open) the menu is walked by UIA Invoke from the deepest item already visible (0.3 s, no real input);
  - the read: a value with a line break spans physical lines (Notepad's document) and is joined; rows with no `[N]`
    (static texts) are kept read-only for checks; a number that is an automation id names that element; names resolve
    by name, then automation id ("3" -> `num3Button`);
  - the clipboard text is in the driver's structured data (`text` is only "Clipboard read succeeded"); an unchanged
    clipboard is never echoed (it is Eray's own).
- **Bench fixes** (`tools/computer_eval.py`): the clipboard check read PowerShell's console code page ("Ω" -> "?"), now
  UTF-8; the Notepad cleanup cleared the bench file with REAL keys (Ctrl+A Delete) and left an empty unsaved tab that
  Win11 Notepad restored every run ("Kaydedilmemiş değişiklikler saklansın mı?"): now the bench's own `lucy_*` tabs are
  closed unsaved through the driver in the background.
- **Speed knobs** (the 20-30 s "freezes" Eray felt were model thinking, not the computer):
  | call | before | after |
  |---|---|---|
  | lean hands line (real Calculator request) | Gemini 3.5 Flash, thinking on: 2.8-3.5 s (3-8 s live) | DeepSeek 1214, no thinking: 0.67 s |
  | executor after a failed check (`eller_derin`) | effort high: single calls 13-31 s (Paint) | effort low |
  | executor model | Bedrock Sonnet (her talking wallet) / 1017 | cheap chain, 1214 first (Eray: hands never spend Sonnet) |
  | understanding (11k in, ~300 out) | 1017: 2.4-3.6 s | 1214: 1.3-1.7 s; corpus 263 cases 95.1 % |
  Groq gpt-oss is 0.5 s but picked wrong buttons; Gemini Flash-Lite reversed operands.
- Bench `--set gunluk` (spoken -> answered, her whole turn; B24 Paint is pixel work and stays on the full executor):
  | job | old executor (12-16 00:19) | lean, final |
  |---|---|---|
  | B22 Calculator 37x12 | 13.6 s | 5.2-5.4 s (one 0.7 s hand call) |
  | B23 Character Map Ω | fail, 137 s | 6.9 s (one 0.6 s hand call) |
  | B21 Notepad append + save | 90 s | see AI_HANDOFF (last run) |
  | B25 Settings device name | 10 s | 7.9 s (direct tools) |
  | B24 Paint circle | fail | 141 s pass / 150 s fail (executor, pixel drag) |
  What is left of a turn is her brain: understanding ~1.6-2.2 s + Sonnet first call 1.4-3.8 s + closing 0.8-1.9 s.

## Goal set and bench films (12-16 afternoon)
Eray: "adımlarını söylemeyelim, şunu yap diyelim, o yolu kendi çizsin" and "ekran kaydı alıp o şekilde denesen daha
mantıklı". `--set hedef` (T01-T07) says only the outcome; `--film` records the bench monitor (`tools/lucy_video.py`,
dxcam, 4 fps) and `tools/bench_film.py` cuts per-case clips + storyboards labelled with each hand step (traces now carry
a wall time per step and the full executor's calls). What the films and traces showed, each fixed in code:
- **Paint**: the canvas has no UIA element (one big pane), so percent-of-pane drags fell off the image; posted drags draw
  nothing; the gate silently turned the executor's foreground requests back to background (20 steps, 88 s) until it
  smuggled real input through `run_script` (a gate hole: now refused). Lean `drag` finds the picture in the window shot,
  tries background once, and when the picture did not change marks the window and draws with real input (only while
  Eray's hands rest); multi-point paths; a changed canvas is the drawing's evidence ("Çizildi", shape not judged).
- **Blind lines after an opening click**: a click on an `expand` element (Paint's collapsed "Şekiller") ends the round;
  the lines after it are rewritten against the opened tree.
- **Lost newlines** (the open item of the morning): the model saw a multi-line value as several physical lines and wrote
  it back joined. The tree now shows breaks as `\n`, which `set` turns back into line breaks.
- **Digit grouping**: Calculator shows "65.536"; a "65536" check missed, the executor cleared a finished job (31 s).
- **Stale window**: Win11 Notepad does not reload a file changed on disk (probe), so `write_file` on a file open in
  Notepad leaves a stale view Eray could save over. Lucy is told the fact; the job text describes the outcome only
  (the tool's own example had taught her "Ctrl+S ile kaydet").
- **Not the hands**: the red-line provenance vote (Deploy 1017) quarantined "write the facts you read to a note" (T05,
  107 s, never written) - proposed as its own session.

## Next steps
0. Brain overhead around the hands: in the films her first hand step starts ~9 s after the request (understanding +
   Sonnet first call) - item 1 below.
1. **Single-brain screen line** (locked core `brain.py`, critic first): pre-read the target window while Eray speaks (act
   only after his sentence ends: he may change his mind), put its tree in her first call, she writes the lines, each line
   runs as it streams (Freefall's planner pattern, without its bugs: verified typing, no double sends, no repeat loops).
   The understanding call leaves the critical path for screen jobs.
2. **Muscle memory**: the existing `skills` table / skill_learner learns only verified jobs (it learned a failed Notepad
   turn once); a known job replays with zero model calls.
3. **Her own seat**: a Windows child session for long or focus-hungry jobs.

Skydive (OpenAI, 2026-12-14) is the speed reference: one realtime multimodal model, ~300 clicks/min, safety pauses before
send/delete. Freefall (open clone): planner over a `#N` element table, one command per line, each streamed line dispatched
at once; known bugs #214 (type reports ok without typing), #85 (double send), #95 (repeat loops), #71 (1 fps lag).
