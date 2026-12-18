# Lessons that cost us (never repeat)

Moved verbatim from AI_HANDOFF.md §6 on 2026-12-14. Process lessons from 2026-12-14 at the end.

| # | Bug / Error | Lesson |
|:--|:---|:---|
| 1 | Speech/gesture/status message while sitting stood Lucy up (`ledge_sitting → sitting → standing`). | **Every state must have a SINGLE authority.** WS messages cannot change pose directly; use PostureMachine. |
| 2 | `addressee.py` mistook every word before a comma ("Pfff,", "Alkış,", "Yo,") for a name and silenced Lucy. | **Never trust regex filters without live speech testing.** Filter only sentence-initial address + known names. |
| 3 | `brain.py` extraction caused `last_interrupt` NameError in text mode. | **Test EVERY code path after extraction.** Voice and text modes diverge; one can crash while the other works. |
| 4 | 750 ms landing timer wrote stale "standing" pose after Lucy was held again. | **Re-read state at callback time in delayed callbacks.** Read live via `posture.current()`, never a saved snapshot. |
| 5 | `_sitting['drop']` and `self._ledge_drop` duplicated the same field and drifted. | **Single Source of Truth for every piece of data.** Copies/aliases forbidden (`_ledge_drop` is the sole field). |
| 6 | Streamed chat replies skipped RepeatGuard, causing repeated sentences. | **Every audio output (including stream) must enter repeat memory.** `on_sentence` must call `mind.remember()`. |
| 7 | Unknown `walk_dir` silently defaulted to walking right. | **Invalid input must not silently fall back.** Log a `[locomotion]` warning and ignore. |
| 8 | Qt click arrived twice as WS + POST, doubling poke/headpat reactions. | **Debounce physical events.** Ignore a duplicate event type within 0.8 s (`_last_interaction`). |
| 9 | Two copies of `core.addressee.py` coexisted (one stale). | **Duplicate files/imports forbidden.** Delete the old copy after refactor and verify with Grep. |
| 10 | 20 px margin left a visible gap between Lucy's feet and the taskbar. | **Visual alignment must be pixel-accurate.** Align to `availableGeometry().bottom()`; no magic margins. |
| 11 | `state_manager` applied saved pose directly on startup, bypassing PostureMachine. | **All pose changes go through PostureMachine.** `state_manager` stores only user rules; ask via `posture.gate()`. |
| 12 | Quiet-mode LLM reply entered repeat memory, causing "az önce dediğim gibi" hallucinations. | **Unsaid quiet-mode replies must not enter repeat memory.** VoiceGate skips `remember()` when quiet. |
| 13 | Injecting the foreground window title into Whisper `prompt` made Groq Whisper hallucinate Discord channels/servers (`🎮Masa-1🎮`, `Yaratıcı Bir İsim`, `Dissord`, `Dicord, ...`) as Eray's speech (live 2026-12-18). | **Never feed raw window titles or screen text into Whisper's `prompt`.** Keep `WHISPER_PROMPT` minimal (`Lucy, Eray, JARVIS.`), pass screen context only to Understanding, and drop severe low-logprob (`< -1.25`) + 3× repeated-token hallucinations. |
| 14 | `list_background_tasks` had effect `okuma` and tainted the turn as external content, quarantining Lucy's own `cancel_background_task` / `start_background_task` 4× in a row (live 2026-12-18). | **Lucy's own internal state reads are not external data.** Keep `list_background_tasks`, `list_scheduled_jobs`, `durumum`, `list_moves`, `run_self_diagnosis` exempt in `core/redline/icerik.py` (`_KENDI_IC_OKUMA`). |
| 15 | Deploy DeepSeek 1214 ran `mission_planner` / `mission_planner_deep` at `reasoning_effort="max"`, burning all 16k tokens on thinking and returning empty `finish=length` 10+ times (M47 stuck 15 min, live 2026-12-18). | **Never default structured JSON planners to `effort="max"` on Deploy DeepSeek.** Use bounded effort (`low`/`medium`), escalate empty `finish=length` retries `low -> none`, and skip `_deepen` when both planner roles resolve to the identical `(provider, model)`. |
| 16 | `start_mic_hotkey()` was wired only in text-mode `_ensure_background_watchers()`, never in `run_voice_loop()`, so Numpad `+` did nothing in voice mode; adding `winsound` broke `silent_output_test` (live 2026-12-18). | **Wire global hotkeys in BOTH text and voice loops, and never write to audio devices outside `voice/speaker.py`.** |
| 17 | Opening `/pc` without `?code=` served GETs as 200 OK while `POST /api/admin/act` failed 13× with 401 and generic toast `"Olmadı: hata"` (live 2026-12-18). | **Surface 401 token errors explicitly in the UI.** Check `hasToken()` and `r.status === 401` in admin/PC `postJson` so Eray sees `"Lucy PC.bat ile aç"` instead of thinking actions are broken. |
| 18 | `apps.clear_choice` failed on `open_target('mspaint')` because both `mspaint [app_paths]` and `ms-paint [protokol]` scored `1.0`; `browser_tab` ignored explicit browser requests (live 2026-12-18). | **Prefer a single non-protocol app over a same-name URI protocol on `1.0` ties**, and forward explicit `tarayici`/`browser` through `browser_tabs.ac` -> `open_url`. |
| 19 | `Takla atar mısın?` requested `flip_forward`, Lucy wrote `[anim: flip_back]`, exact-set check dropped `WHY_REQUESTED` to `source="speech"`, and `body_off.json` silently skipped it (empty turn, live 2026-12-18). | **Match requested body moves by action family** (`flip_forward`/`flip_back`/`cartwheel`) so explicit user requests keep `source="user"`. Also keep `tekrarla` strictly for repeating Lucy's last line, never hypothetical "can you repeat what I say?" questions. |

## Process lessons (2026-12-14 diagnosis with Eray)
- 18 days of uncommitted work (+145k lines) never reached Eray's experience; he opened her ~6 days in three weeks and
  his eagerness faded. Small committed slices that he uses beat big unverified waves.
- Work order drifts to what can be built without him (inner architecture, own-time life, animation). Rank by what he
  will feel next time he opens her.
- The API credit was drained by our rehearsals and evals, not his use (his real December spend: $4.63). Test on the
  subscription bench; paid runs state their cost first.
- Every feature added a per-turn prompt block (~17k chars dynamic + ~21k persona). In a blind test on his real turns
  the full prompt won nothing; persona-only and a bare persona won. The blocks made her flat, not smarter.
- Her worst lines came from wrong context (a guest's side talk answered as if to her; a stale memory "Gold 1"), not
  from the model's intelligence.

- 2026-12-14 night: many small "cents per run" eval runs by parallel agents added up to dollars on a $4 backup credit.
  A paid budget is per night, not per run; the main thread sums the ledger after each paid agent and stops at the
  budget. Check that the ledger reads the provider's cache field before trusting its dollars.
