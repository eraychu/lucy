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

## Long jobs (12-16 evening)
Eray: "Blender'ı aç, ben gelene kadar şu modeli yap" / a job across Google and his apps must keep going to the end; no
crashed or frozen Lucy when he is back; she stops only for something truly critical, and then writes to him. Not rules
added one by one: she judges, code gives her the means.
- **She chooses it.** The brain's ARKA PLAN line is now her judgement of the job's length (a long, many-step, multi-app
  job, or one he leaves her while he goes away, becomes a mission via `start_background_task`), not a trigger word.
- **GUI hands inside a mission** (`core/task_engine/gui.py`): the worker sees `ekranda_yap` (root missions only); a call
  runs the same lean hands + executor as a live turn, in long mode (`Executor(uzun=True)`: slices of 40 calls / 10 min
  instead of the live 30 / 300 s cap; a full slice reports "SÜRÜYOR" with her last note and the worker hands out the
  rest, so pause / stop / the crash marker / the progress judge run between slices; the loop fuse and the stall rule
  end a stuck job). Every driver call goes through the ENGINE's gate (`step_runner.execute_tool`, one red_line decision
  per call); `ekranda_yap` itself is a container (like `Turn.run`); a crash inside the hands is a "YAPILMADI" result
  she reads, and the hands' turn is closed after each call (no held button, pointer restored if Eray did not touch it).
- **Success from the screen** (`ekranda` check, `core/task_engine/screen_judge.py`): the window's element tree goes to
  ONE cheap-chain call (`ekran_yargic`) with the tree and the window picture (DeepSeek reads pictures; never the Bedrock
  `vision` purpose: Eray protects that credit), answering evet / hayir / belirsiz with its reason. Only "evet" is
  evidence. The planner splits window work into checked steps:
  every verified step is where a cut job resumes.
- **Crash / restart**: the cut step's in-flight marker (`Step.inflight`) is re-judged on the screen by the mission's own
  thread at the start of its run (`Engine._kesilenleri_yokla`, inside the outage scope; never on Eray's live reply);
  done -> not re-run, not done -> re-run with "a partial run happened". A start right after a crash still pays no model call at the
  greeting, but her backlog review runs once the process has lived `launch_guard.QUICK_SEC` (a crash loop never gets
  there); the review sees how many times the job was cut (`kesintiler`) and decides.
- **Model outages wait** (`core/task_engine/model_wait.py`): inside a mission every model call (planner, worker, hands,
  screen check) parks on a transient error (network, timeout, 429/5xx, no credit, no key) and retries the same request
  with a growing pause; the record shows "model bekleniyor". Only the error and its explicit causes are read (not an
  implicit `__context__`; a 403 is "no key" only when the provider says so). A credit / key wait re-opens the keys the
  gateway closed for "no balance" every retry from the 4th (`llm_gateway.billing_retry`), so a top-up is noticed; an
  overload / timeout of the same request gives up after ~3 h (`TEKRAR_SINIRI`) into the normal failure path. A hands
  retry after a 60 s+ wait carries a note that the screen may have changed. Eray is reached once per outage when only
  he can fix it (credit, key) or after 30 min. Outside a mission nothing waits (a live turn answers now).
- **Reaching Eray** (`core/task_engine/reach.py` via `ResultDesk`): while he is away, a finished / failed job, an
  approval wait (red line) and a `blocked` job go to his phone when a Telegram bot is paired (her words via
  `summarize_for_speech`, the plain status if her brain is the thing that is down); the absence record is written either
  way and is what he sees on return when no bot is paired. Only the production entry (`hooks.ensure`) gives the desk
  the phone, and an isolated copy (`JARVIS_DATA_ROOT`) is never paired: tests and dev copies never message him.
- **Liveness**: the hands declare themselves busy for the loop they run on (`liveness.busy_here`); a mission thread is
  judged by its own progress, not the watchdog.
- Proof: `tests/task_engine_long_job_test.py` - a 6-step fake window job in a child process is hard-killed mid-step 4;
  a fresh process (quiet start) resumes it after the stable review, re-runs only step 4, finishes verified; a network
  then credit outage waits, reaches Eray once, finishes.
