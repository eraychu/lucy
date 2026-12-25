# Lessons that cost us (never repeat)

## 22 Aralık 2026 · Sonucu doğru yorumlamak

- Düğme merkezindeki en büyük sapma 15,6 pikselden 0,4 piksele indi. İzole isabet iki koşulda da 3/3. Aynı uzun işi yardımsız bitirme ayrıca kanıtlanmalı.
- 435 saniye açık kalan araç bir süre kullanıcıyı bekledi. Hesaplama, sağlayıcı ve duraklamayı ayırmadan düşünme bütçesini azaltma.
- 51,67 saniyelik görev değişen inspect yolunu kullanmadı. Yama ile hız arasında nedensellik kurmadan önce gerçek çağrıyı göster.
- Girdi gönderilmiş olabilir. İkinci bir araçla yeniden denemeden önce hedefteki sonucu kontrol et. Rastgele piksel farkı ilerleme kanıtı değildir.

[Ölçüm bağlamı](spine_autonomy_plan.md) · [Güncel durum](../AI_HANDOFF.md)

## Önceki dersler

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
| 20 | Putting tool names in backticks (`` `run` ``, `` `inspect` ``) inside `core/understanding/capabilities.py` hints tricked `tool_policy.hint_block` regex into injecting `"Bu turda sunulmuyor"` (2026-12-20). | **Never backtick tool names inside capability hint strings** unless that exact tool is meant to be gated by `tool_policy`. |
| 21 | Live 2026-12-21 mic test: 3 live Turkish `ARA` redirects never reached `LiveSpine.update_goal()`; 3D `screen_changed` (`0.4%`) was fooled by leaf/hand sway (`1.6–3.1%`); `Stop-Process` bypassed `atexit` leaving `W`/`SPACE` held down. | **Wire live voice corrections directly to `update_goal()`, raise/mask 3D change detection against idle sway, and never rely on `atexit` alone to release held keys.** |
| 22 | Windows hides the mouse cursor while typing (`CAMERA_3D` false-triggered); `type_unicode` cursor re-show at `0.01s` dropped characters; Deploy DeepSeek `CURSOR` mode with `effort="low"` hit `19s / finish=length` (2026-12-20). | **Keep `type_unicode` cursor re-show at `0.018s` and use `effort="none"` (`2.1–4.5s`) for `CURSOR` mode.** |
| 23 | 2D `TemplateTracker+PidAim` continuously dragged the 3D camera off-target; parallel `live_voice.generate_live_reaction` calls during `LiveSpine` spiked Deploy TTFT to `3.06s`; `sira <= 1430` built-in order broke `arac_esdegerlik_test` (2026-12-20). | **Keep 2D tracker off in 3D (single `_smooth_turn`, `+pitch = UP`, rectilinear `atan`, bottom 22% HUD + right-hand `_FLOW_MASK`, `<=40–45 px/tick`), emit 0 `live_voice` calls while `is_live_spine_active()`, and append new tools after `sira 1430`.** |
| 24 | CTranslate2 4.9.0 sees 0 CUDA on AMD RX 6650 XT; Whisper `base` stalled `3.62s` on `"Dur"` and dropped words; `240ms` early decode triggered wasted decodes on `390ms` breaths (2026-12-17). | **Use `faster-whisper small CPU int8` (6 threads, beam 5) with `420–550ms` pause threshold; avoid `base`, `float32`, `beam 1` on this GPU.** |
| 25 | Pre-speech structured JSON header in the main brain call broke persona naturalness, added `1–2.5s` chat TTFA, and burned Bedrock on overheard speech (2026-12-17). | **Keep main brain calls header-free (Thin Core)**; never gate natural speech behind a pre-speech JSON preamble. |
| 26 | Browser actor launched Eray's Opera GX splash even with `headed=False`; DeepSeek visual grounding halved at `1000 px`; native DSH-format hands failed Paint (`56s`) and shorter understanding schema dropped accuracy to `93.9%` (2026-12-16/19). | **Use bundled headless Chromium + temp profile with no branded fallback in all tests/background runs, keep native window size for DeepSeek grounding, and keep rejected DSH-format/short-schema paths retired.** |
| 27 | `run_powershell` echoed `DİZİN: <Lucy's folder>` as tainted external content (blocking paths under `c:\users\eraychu`), and `computer_eval` ran without staged `eray_turn` authority so judges dropped every vote (2026-12-16). | **Keep `icerik.kendi_metni` exemption for tool working-dir echoes and always stage `eray_turn` in eval harnesses.** |
| 28 | Quoted catchphrases in persona (`"sus ya"`) became a `7/24`-turn tic and few-shot dialogue lines were copied verbatim; memory cleanup (`107 -> 67`) does not stop junk from returning until the writer is fixed (2026-12-15). | **Never put quoted catchphrases or verbatim few-shot lines in persona prompts**, and fix the memory writer rather than relying on one-off DB cleanups. |
| 29 | Screen/window mic icons lied about real microphone state (2026-12-18). | **Trust only actual `mic-state` telemetry for mic on/off reporting, never UI icons.** |
| 30 | Unity/Magica/VRM traps (`docs/UNITY_BODY_NOTES.md`): `SetApplyFootIK(true)` folded BN mocap legs to hips; Unity 6.6 reset transparent/click-through window style; UniVRM additive writes shut eyes; ZeroEGGS produced `NaN` roots on digital silence; building/rendering Unity while Eray played froze his match (2026-12-15/16). | **Keep FootIK off for BN clips, re-assert window style at 3s/5.5s, track written VRM blendshapes, feed faint room tone to ZeroEGGS, and never build/render Unity while Eray is in a game.** |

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
