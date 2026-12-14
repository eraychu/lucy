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
