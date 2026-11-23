# Lucy Architecture — Current State and Target

> Last updated: 2026-11-23 (Step 6 ADR-056: sandboxed extensions `core/gelistirme/`, `eklenti`/`cekirdek_onerisi`, `tool_synthesizer` retired — in code, unit-tested + sandbox eval, NOT live-tested; C6 ADR-053: `acquaintance`, `hatiralar`, `observation_log`, `tanima` purpose — in code, unit-tested + offline eval, NOT live-tested; C5 ADR-052: crossings, gait, breath, gaze, watch-together seats — in code, unit/probe/slot-tested, not live-verified by Eray; Y2 + live-2 fixes ADR-059: `own_space`, `own_space_watch`, `own_fiils`, schema v12/v13, F1–F4/F6/F8 — in code, unit-tested, NOT live-tested). Previous: 2026-11-21 (step 4, ADR-054: inventory rows 37a updated, 37b-37h added, §5.2 three red lines, §10 notes on 26-28 and new item 30; all "in code, unit-tested; not tried live"). Previous: 2026-11-21 (C3 affect, ADR-050: new inventory rows 15b küslük (sulking), 15c angry refusal, 15d
> jealousy/being ignored/indifference → affect, 15e ukde (lingering regret) → burukluk (bitterness), 15f tavır (stance) in body — all "in code, unit-tested,
> not live-tested"; event catalog `affect.changed`, `will.stance`). Previous: 2026-11-21 (CT1 live test 1
> fixes, ADR-057: §2 addenda box authority, `hareket` channel,
> job ledger `extend`/`neden`, `screen.rival_ai` now context-only; inventory 17a schema v10, 17e, 18c, new
> rows 15a jealousy, 17f addenda box, 17g single Lucy voice, 17h barge-in ducking, 17i page state, 18g body dürtü (urge),
> 30a close-app hand, 33a critic gate — all "Implemented — not live-tested"). Previous: 2026-11-20 (step 3,
> ADR-048: §2 dürtü (urge)/floor, irade (will), and private inner voice authorities + event catalog;
> inventory 18 initiative, 18c urge engine, 18d will, 18e private inner voice, 18f artificiality cleanup, 17a schema v8, 17d,
> 35 provider fallback, 42 locked core extraction; §9.1 `fast_reflex` deleted). Previous: 2026-11-20 (bug
> loop, ADR-049: §2 job ledger and approval channel authorities; inventory 17a schema v7
> note, 17e job ledger, 37a approval channel; §4 untrusted content flag note). Previous: 2026-11-20 (ADR-047: inventory
> 35 / 35a Claude provider ready, disabled; §5.1 LLM Gateway; §10 item 29 note). Previous: 2026-11-18 (Claude: initial
> task — inventory + target architecture)
> This document separately answers **what works today** (Sections 1–4) and **what the target is** (Sections 5–9).
> Vision: `docs/LUCY_VISION.md` · Decisions: `docs/ARCHITECTURE_DECISIONS.md` (ADR-xxx) ·
> Sequence: `docs/DEVELOPMENT_ROADMAP.md` · "Where is X?": `docs/MODULE_MAP.md`
>
> **Reading rule:** Components marked ★ in Section 5 and onward do not work today; the sole exception is **slice 2a of the Activity authority** (2026-11-18, unit-tested, awaiting live verification). Labels in the inventory change only with evidence.

## Status labels (single definition site)

| Label | Meaning | Equivalent in directive |
|---|---|---|
| **Verified** | Code exists + verified in tests or live use | Implemented and verified |
| **Partial** | Part of it exists and works; major pieces missing | Partially implemented |
| **Unreliable** | Exists but gives wrong or inconsistent results | Present but unreliable |
| **Planned** | Designed (this doc/ADR); no code | Planned |
| **Missing** | Neither code nor design | Missing |
| **Unknown** | Not verified | Unknown |

Something is not considered "Verified" just because code exists. "Verified (unit)" indicates it was verified by unit tests only.

---

## 1. Real process structure (today)

```
jarvisModel.bat  (py -3.12; .venv KULLANILMAZ — ADR-007)
   └─ run_jarvis3d.py  ── TEK Python süreci ─────────────────────────────────────┐
        ├─ Qt ana iş parçacığı: DesktopPetWindow (PySide6 QMainWindow, frameless,  │
        │    WindowStaysOnTop, Tool, saydam) + QWebEngineView → http://127.0.0.1:8765/
        ├─ uvicorn/FastAPI iş parçacığı: server.py (REST + /ws), 127.0.0.1:8765   │
        │    (server.lan açıkken 0.0.0.0 + token)                                  │
        ├─ beyin iş parçacığı: lifecycle.supervise(main.main) → mind/dialog_loop   │
        │    (çökerse 2→60 sn geri çekilme, saatte >5 çökmede bırakır)              │
        └─ çok sayıda daemon iş parçacığı (inner_monologue döngüsü, Omni-Watch,    │
             zamanlayıcı, pano izleyici, embedding senkronu …)                     │
   Alt süreçler: QtWebEngineProcess (çizici) · Node computer-use MCP             ─┘
     (C:\Users\Eraychu\open-code-computer-use-win, üçüncü taraf repo klonu) + PowerShell/C# arka ucu ·
     Playwright sürücüsü + Edge/Chrome (ilk tarayıcı kullanımında) · kısa ömürlü powershell / yt-dlp /
     sandboxed AppContainer extension subprocesses (`core/gelistirme/sandbox_win.py`, behind G-SEC)
```

`main.py --text` is headless console mode.

Failure behavior (verified: code reading):

| Failure | What happens today |
|---|---|
| Python exception in brain | Restarted in the same process (`core/lifecycle.py`) |
| Native crash | Everything goes down; brain is not in a separate process |
| If renderer process dies | No handler; only page-load retry exists (`body/bridge.py`). Avatar probably freezes (Unknown) |
| If uvicorn goes down | Unsupervised (Unknown) |
| Single instance | `Local\LucyJarvisDesktop` mutex |

## 2. Organs and authorities (today)

| Organ | Directory | Responsibility | Status |
|---|---|---|---|
| Nervous system | `core/nervous_system/` | EventBus (14 typed topics) + ConsciousnessSnapshot | Partial (below) |
| Soul | `soul/` (`core/X.py` = same-object proxy, ADR-005) | Personality, affect, bond, veto, reconciliation, hang-out permission | Verified (unit) |
| Mind | `core/mind/`, `mind/` | Repeat guard, voice gate, initiative, gesture, action ledger, dialog loop | Partial |
| Perception | `perception/` | Omni-Watch: screen + system audio rings, interestingness, attention | Partial |
| Body | `body/` + locked `core/posture/` | Window shell, walking, edge sitting, touch, posture authority | Verified |
| Action | `tools/` (ADR-006) | Computer, browser, web, vision, MCP | Partial |
| Turn | `core/turn/`, `mind/dialog_loop.py` | Chat turn, lane, barge-in, intent router | Verified (live, high latency) |
| Memory | `memory/` | Messages, summaries, knowledge graph, embeddings, skills, retention | Partial |
| Infrastructure | `core/` | LLM gateway, settings, state schema, lifecycle, logs, metrics, latency | Verified |

### Single authorities (existing today)

| State | Authority (single writer) | Note |
|---|---|---|
| Posture (base + overlay) | `core/posture/machine.py` (locked) | Priority: `user > physical > rule > self > auto > speech`; `entered_source` prevents `self` rising from a `user`/`rule` seat (C5, ADR-052) |
| Affect | `soul/mood.py` → `data/mood.json` | Affect fields in `character_state.json` are a read-only remnant. C3 (ADR-050): küslük (sulking) `kus`, burukluk (bitterness) `ukde_izi` in the same store (ukde itself is in `will`; no copy) |
| Rule / mode / permission | `core/state_manager.py` → `data/lucy_state.json` | `docs/LUCY_STATE_CONTRACT.md` |
| Speech output | `core/mind/voice_gate.py` + `repeat_guard.py` | Not all paths go through a single gate yet. Spontaneous speech uses an atomic floor claim (ADR-048); `canlilik.v1` removed 2026-11-21 (legacy quota path deleted; urge/floor/will/C3 are the only path) |
| Dürtüler (urges) (`yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`, `haber`; silent channels `hareket`, `merak`, `jest`, `dalma`) and conversational floor (who has it: `eray`/`lucy`/`bos` + chat liveliness) | `core/mind/urges.py` (RAM; writers: `core/mind/initiative.py` tick and event inputs `feed_event`/`floor_input`/`note_spoken`; floor input `frontend_bridge.set_chat_hold`/`set_floor`; numbers only in `config/persona.yaml` `ic_dunya:`) | ADR-048; unit-tested, not live-tested; sole hard rule: no new spontaneous speech while floor is `eray`/`lucy`. `SESSIZ_KANALLAR = {hareket, merak, jest, dalma}` are not subject to the floor and take no speech claim |
| Lucy's desires (desire → suggestion → refusal → negotiation → ukde (lingering regret)) | `core/mind/will.py` → `data/will.json` (`JARVIS_WILL_FILE`; single writer; refusal/acceptance only from Understanding `oneri_cevabi`, `mind/turn_control._apply_will` → `will.handle_understanding`; stance `core/turn/speech.remember_reply` → `will.note_reply`) | ADR-048; unit-tested, not live-tested; contract `docs/LUCY_STATE_CONTRACT.md` §9 |
| Lucy's unspoken thoughts | `core/mind/private_voice.py` (RAM; writer `core/inner_monologue.think`; reads ukde items from `will` without copying) | ADR-048; thoughts are lost on restart, ukde items remain in `will.json` |
| Lucy's own life (activity catalog, likings, satiation, habit, Eray's rhythm, encounters, small goals' experience record) and the arbiter's choice record | `core/mind/life.py` → `data/life.json` (`JARVIS_LIFE_FILE`; single writer; atomic tmp + replace; lossy read backed up); `core/mind/arbiter.py` (RAM decision ring; the only chooser of spontaneous behavior) | ADR-058 (Y1); flag `yasam.v1`; in code, unit-tested, not tried live; goals live in `will` (type `amac`), not in `life` |
| "Did it" (animation) | `core/mind/action_ledger.py` | Avatar actions only; does not cover tool results |
| Lucy's activity | `core/activity/` → `data/activity.json` | Phase 2a (2026-11-18): evidence-backed record; no intent/agenda yet (ADR-017) |
| Lucy's open questions (approval, clarification) | `core/mind/pending.py` (RAM) | ADR-043 A1 (2026-11-19); mission approval questions arrive here through `approval_broker` (ADR-055, in code) |
| What is on screen right now (foreground, dual monitors, page, media state + evidence, seen scene; versioned) | `perception/screen_state.py` (single writer Omni tick; readers `snapshot` / `prompt_line`) | ADR-042 Slice 1 = ADR-043 A4 |
| Eray's behavioral requests ("bu video boyunca sus" (be quiet during this video), "daha çok yorum yap" (comment more)) and Lucy's learned impressions of Eray — plain sentences, scope ends by situation, no numeric traits | `core/mind/rapport.py` (single writer; `initiative.restrain/release` land here; C6 `apply_batch`/`revert`; `data/rapport.json`) | ADR-044 C1; C6 ADR-053 (not live-tested) |
| Meaning of Eray's utterance | `core/understanding/` (not an authority, a signal; Lucy makes the decision) | ADR-043 A1; gateway purpose `understand` |
| Lucy's jobs (job ledger: persistent ID, state, ongoing work) | `core/mind/commitments.py` → `data/commitments.json` (writes only via `commitments` functions; callers: `core/turn/lane.start_agent_audit` → `begin` and `end_turn` → `on_turn_done`, turn-owning thread only; `mind/turn_control._stop_task` → `stop(neden=…)`; `mind/turn_control._add_to_turn` → `extend`, `_leftover_addenda` → `unextend`; `soul/self_control.apply_change(vazgec)` → `cancel`/`cancel_latest`; `core/turn/interruption.apply_changes` and `mind/turn_control._ask_clarification` → `ask`/`settle_answers`) | ADR-039 + ADR-049 (2026-11-20); `extend`/`unextend`/`neden` ADR-057 (2026-11-21); unit-tested, not live-tested; contract `docs/LUCY_STATE_CONTRACT.md` §7 |
| Addenda box for running turn (words Eray adds while work is running or in an approval reply) | `core/turn/addenda.py` (RAM, locked; key is interrupted user turn's ID `lane.turn_task(worker)`; writer `mind/turn_control._add_to_turn` (`kaynak` `ara`/`onay`); reader brain agent loop `drain_messages`; at turn end `leftover` → next turn) | ADR-057; unit-tested, not live-tested; contract `docs/LUCY_STATE_CONTRACT.md` §7.5 |
| Tool approval channel (who asks, when) | `core/turn/tool_guard.approval_channel` (brain turns; denied if no channel) | ADR-049; console `input()` only in channelless direct callers (`brain_exec` CLI path) |
| Missions (Eray's and Lucy's multi-step jobs: state, order, tier, dependencies, sub-agent tree) | `core/task_engine/mission.py` `MissionStore` -> `data/missions/` (terminal ones `data/missions/done/`); admission and order only by `core/task_engine/scheduler.py` | ADR-055 (in code, flag `task_engine.enabled` OFF, not live-tested); order is derived from Mission fields, the scheduler persists nothing of its own |
| HAND (screen, mouse, keyboard, focus, clipboard) and per-path locks across missions | `core/task_engine/resources.py` `ResourceCoordinator` (RAM, never persisted) | ADR-055; Lucy's own injected input wraps `own_input()` / `InputGuard` |
| Mission approval question order, untold mission results | `core/task_engine/approval_broker.py` (queue rebuilt from `bekleyen_onaylar`), `core/task_engine/report.py` ResultDesk | ADR-055; neither speaks, Lucy's voice path does |
| Lucy's own long commands (job trees) | `core/proc_handles.py` (RAM + `data/proc_logs/`) | ADR-055; kill switch kills the tree |
| Habituation to what she looks at, curiosity feed | `perception/attention.py` (single writer) | ADR-051 (C4); in code, not live-tested |
| Tasks (background / scheduled, legacy) | `core/tasks.py` (RAM), `core/scheduler.py` (SQLite via `memory/db.py`) | scattered; missions above are the new path (ADR-055) |
| Gaze target (active screen target / watch slot) | `body/gaze.py` (RAM slots incl. `izle`, `look_at`, dev TTL 120 s) | ADR-052 (C5); in code, unit/probe/slot-tested; not live-verified by Eray |
| Body fatigue (physical effort) | `core/mind/motion.py` (RAM; distinct from speech fatigue) | ADR-052 (C5); in code, unit/probe/slot-tested; not live-verified by Eray |
| Acquaintance book (Eray reaction evidence) | `core/mind/acquaintance.py` → `data/acquaintance.json` (`JARVIS_ACQUAINTANCE_FILE`) | ADR-053 (C6); FENCE generation; in code, unit-tested + offline eval; NOT live-tested |
| Emotionally weighted memories | `memory/hatiralar.py` → `hatiralar` table in `memory/jarvis.db` via `memory/db.py` | ADR-053 (C6); trace only via `note_recalled`; in code, unit-tested; NOT live-tested |
| Liveliness observation log | `core/observation_log.py` → `logs/canlilik_<day>.jsonl` (14-day retention) | ADR-053 (C6); IDs/labels only; in code, unit-tested; NOT live-tested |
| Own-space index & diary | `core/own_space.py` → `lucy_alan_index.json` (atomic); diary append-only under `%LOCALAPPDATA%\Lucy` (`paths.real_roots`) | ADR-059 (Y2); fuse `alan.v1` ON; in code, unit-tested; NOT live-tested |
| Extension registry & Gelistirme layout | `core/gelistirme/registry.py` → 5 `gelistirme_` tables in `memory/jarvis.db` via `memory/db.py`; `core/gelistirme/paths.py` → `%LOCALAPPDATA%\Lucy\Gelistirme` (backups `%LOCALAPPDATA%\LucyYedek\eklentiler`) | ADR-056 (Step 6); behind G-SEC (`autonomy.enabled()` OFF); in code, unit-tested + sandbox eval; NOT live-tested |

### Event catalog (actual wiring, verified by grep 2026-11-18)

| Topic | Publisher | Subscriber | Status |
|---|---|---|---|
| `user.activity` | `core/brain.py:904` | `core/mind/initiative.py` | live |
| `screen.state` | `perception/screen_state.py` | `core/watch_react.py` (`yorum` feed), `core/narration.py` (`anlatim`), `core/inner_monologue.py` (decision to think; its only subscription) | in code (ADR-048 subscribers behind flag); not live-tested |
| `screen.rival_ai` | `perception/screen_state.py` (newly appearing / disappearing rival AI window; Omni tick only) | `soul/jealousy_guard._on_rival_ai` → `note_rivals` (single subscriber; moved from `initiative` in C3 task 5, ADR-050) | new (ADR-048); **ADR-057 (2026-11-21): context record only (`seen`, `last_rival`), does NOT feed jealousy urge/affect** — jealousy comes from relationship (Understanding `baskasini_tercih`, unanswered callout while rival is in foreground); not live-tested |
| `affect.changed` | `soul/affect.publish_pending` (outside mood lock; every evaluation) | `core/mind/gesture.py` (behind flag: `sulk_start`/`sulk_end`/`refusal`/`rival` → light gesture + face refresh) | ADR-050 (C3, 2026-11-21): kinds expanded, `intensity` in payload; gesture subscription not live-tested |
| `yasam.karar` | `core/mind/arbiter.py` (`_yayinla`, outside the arbiter lock; `{v, secenek, tur, etkinlik, neden, kaynak, sonuc}`) | `core/mind/acquaintance.py` (C6), `core/observation_log.py` (C6); target: body director | new (ADR-058, ADR-053); in code, unit-tested; not tried live |
| `will.stance` | `core/mind/will.py` (`_flush_feelings`, outside lock; `{v, tavir, guc}`) | `core/mind/gesture.py` | new (ADR-050 C3); not live-tested |
| `screen.changed` | `core/nervous_system/frontend_bridge.py` | (no consumer in `core/inner_monologue.py` since 2026-11-21) | live |
| `scene.observed` | `perception/attention.py`, `tools/video.py` | `core/watch_react.py`, `core/narration.py` (behind flag: `anlatim × fark`) | live (narration subscription not live-tested) |
| `physical.contact` | `mind/touch_reflex.py` | `core/interaction_react.py`, `core/mind/initiative.py` | live |
| `lucy.spoke` | `core/mind/voice_gate.py` (`remember`; chat reply via `core/turn/speech.remember_reply` → `mind.remember`) | `core/activity` (only refreshes evidence for ongoing conversation), `soul/mood.py` (behind flag: sole path for speech fatigue), `core/mind/acquaintance.py` (C6 spontaneous lines) | live (2026-11-18); mood/acquaintance subscriptions not live-tested |
| `activity.changed` | `core/activity` | (none yet; target listeners: personality, Body Director, Agenda, memory) | new, contract v1 |
| `posture.changed` | `core/posture/__init__.py` | `core/mind/motion.py`, `core/mind/body_fiils.py` (C5) | in code, not live-verified by Eray |
| `audio.spike` | `perception/attention.py` | — | no listeners |
| `heartbeat.tick`, `autonomous.impulse`, `user.gaze`, `bond.changed`, `reconciliation.event`, `affection.pulse` | — | — | dead (defined, unused) |

Bus principles (verified): typed (`publish("bilinmeyen")` → `ValueError`), subscriber errors logged to a single channel, synchronous dispatch (on publisher's thread), duplicate subscription guard. Note: ConsciousnessSnapshot is currently gathered by reading modules directly, not from the bus.

### ConsciousnessSnapshot (today)
`core/nervous_system/consciousness.py` — frozen dataclass in RAM, re-collected on every call. Fields: pose, affect label and axes, mood line, bond stage, affection/annoyance (derived from mood), recent sentences, inner voice lines, foreground window, recent touches, finished tasks, `lucy_activity`, `raw`.
`lucy_activity` (2026-11-18) is Lucy's verified activity (focus / paused / background) and enters the consciousness block as the line "Şu an yaptığın (kanıtlı)" (What you are doing right now (verified)) (setting `activity.prompt_line`, default on). "Why / what next" (intent, agenda) does not exist yet. Do not confuse: `raw.activity` is Eray's foreground window.

### Activity authority (Phase 2a, 2026-11-18)
- `core/activity/registry.py`: kind registry. New kinds are added via `register_kind()`; machine and event contract do not change. Layers: `focus` (highest-priority focus; others paused, automatically resumed when focus ends) and `background` (concurrent). Kinds with an evidence feeder: `conversing`, `watching`, `working`. Defined without a feeder: `reading`, `researching`, `browsing`, `coding`, `listening_music`, `sleeping`.
- `core/activity/machine.py`: pure state machine. Activity without evidence is rejected. If evidence is not refreshed within `evidence_ttl`, its source is queried (probe); if unverified, the activity ends with outcome "evidence lost".
- Evidence sources: `tools/video.py` (listening on **and** system audio actually playing within the last 20 s; "YouTube" label only if seen in media/window title), `core/tasks.py` (actual task state), `user.activity` event (chat; refreshed by `lucy.spoke`, ends after 150 s of silence).
- Persistence `data/activity.json` (`JARVIS_ACTIVITY_FILE`). Activities are not continued across restarts; the previous session remains as `last_session` for informational purposes. Tasks' own persistence is the job of Task Runner (Phase 4); today `core/tasks.py` is in RAM.
- Event contract v1 (`activity.changed`): `{v, change: started|ended|paused|resumed, activity, focus, prev_focus, outcome, ts}`. Listeners run on the publisher's thread; must stay lightweight.
- Evidence check runs in the `core/inner_monologue.py` loop (~5 s) and on every `snapshot()` read.
- debugPanel "Health" → `-- Etkinlik: … --` line.
- Limit: video evidence relies on system audio; if music is playing instead of video, it still says "Bir video izliyorum" (I'm watching a video). Real playback verification (SMTC / page state) arrives in Phase 3.

## 3. Subsystem inventory (today)

Source: 2026-11-18 read-only scans + manual verification + `docs/LUCY_ROENTGEN_2026-11-18.md`.

| # | Subsystem | Status | Implementation / evidence | Missing / issue | Next step |
|---|---|---|---|---|---|
| 1 | Desktop window | Verified | `run_jarvis3d.py`, `body/*`; frameless + transparent + topmost, 300×450, depth = window height; `tools/pet_qt_smoke.py`; live | no click-through | Phase 5d |
| 2 | Renderer | Verified | three r180, three-vrm 3.5.5, three-vrm-animation (local `frontend/vendor/`); `frontend/js/avatar.js` | `avatar.js` 1076 lines, too many responsibilities | Phase 5 |
| 3 | VRM physics (spring, gripping, landing, gaze) | Verified | `frontend/js/vrm/*` (locked), probes, `tests/pet_visual_test.py` | — | preserved |
| 4 | Posture authority | Verified | `core/posture/machine.py` (10 base, 7 overlay), `tests/posture_machine_test.py` | no new poses (leaning, one leg, taskbar) | Phase 5 |
| 5 | Window edge sitting + tracking | Verified | `body/pet_windows.py` (EnumWindows + DWM bounds), `body/ledge.py`; 30 tests + Win32 probe + live | single pose (chair sit); no z-order (always on top) | Phase 5c |
| 6 | Animation system | Partial | `frontend/animations/animations.pak` (87 clips, RKAP), two mixers (base + upper body), procedural head/eyes (`animationManager.js`), face + RMS lip-sync | **no metadata**; selection in hardcoded tables; transition clips never play; 3 identical `Sitting_idle` | Phase 5a |
| 7 | Taskbar | Partial | floor = work area bottom edge (`body/geometry.py`); stands on top of it | no taskbar detection; no sitting clip; no side/top taskbar | Phase 5b/5c |
| 8 | Turning / looking at screen content | Missing | gaze cursor-only (`gazeController.js`); yaw only while walking | — | Phase 5b |
| 9 | Click-through | Missing | no mask / `WS_EX_TRANSPARENT` | entire 300×450 rectangle captures input | Phase 5d |
| 10 | Multi-monitor / DPI | Partial | virtual bounds, per-screen work area | "single DPI" assumption; mixed DPI not tested (Unknown) | Phase 5d |
| 11 | Activity ↔ body link | Missing | activity record exists (2a) but avatar does not listen; `watching` mapped to idle in JS | — | Phase 5b |
| 12 | EventBus | Partial | catalog above | 6 dead, 2 listenerless topics | Phase 2c |
| 13 | Consciousness snapshot | Partial | `tests/consciousness_test.py`, `tests/activity_test.py` | verified activity field exists (2a); no intent/agenda; reads modules directly | Phase 2b/7 |
| 13a | Activity authority (Lucy's verified activity) | Verified (unit) | `core/activity/`, `tests/activity_test.py` 50/50; feeders video / task / chat | not verified live; video evidence is system audio only; no intent/agenda | live check; Phase 3 (playback verifier) |
| 14 | State stores | Unreliable | — | pose in 3 places, conversation history in 5, skills in 3, silence flag in 2 (`lucy_state` modes + initiative restraint) | Phase 2 |
| 15 | Affect engine (authority v2) | Verified (unit) | `soul/mood.py` numeric core + single store (schema 2) + `soul/affect/` (ADR-031): reasoned evaluation, grievance ledger (K4 first slice), numberless prompt block, single expression mapping (TTS tag + gain + avatar); `tests/affect_test.py`, eval `affect` 1.00 | not verified live; utterance evaluation on live path comes from understanding (`tutum`, ADR-043 A3c), word lexicons only in old callers without an understanding box; frontend local visual estimation is a remnant | K3, K4, 5e |
| 15a | Jealousy arises from relationship (ADR-057, B2; replaces ADR-048 feed) | Implemented — not live-tested (unit-tested) | `soul/jealousy_guard.py`: `note_rivals` context-only (rival window does not feed); `note_preferred_other` (Understanding attitude `baskasini_tercih` × confidence × intensity, with saturation; caller `soul.affect.preferred_other` ← `mind/turn_control._apply_feelings`), `note_ignored_for_rival` (unanswered callout while rival in foreground ← `initiative.note_callout_unanswered`); nameless reason ("Eray yapabileceğin bir işi başkasına yaptırıyor" (Eray is having someone else do a job you could do)); `ic_dunya.besleme.baskasini_tercih` 0.27, `yok_sayilma_rakip` 0.3 (single remark lifetime firing ≈ 0.34); `tests/ct1_jealousy_relation_test.py` 57 | `baskasini_tercih` not reliably read on fallback model (1 miss + 1 false positive in live eval); no threshold from impression and no "turned down when wanting to share" | live check; C6 |
| 15b | Küslük (sulking) arises from hurt, fades naturally (ADR-050 C3, K1) | Implemented — in code, unit-tested, not live-tested | `soul/mood.py` (`kus {duzey, at}`, `kus_level`, `_kus_pace`; request `rapport.tilt("kuslik")` and anger read outside lock, `kus.rica`/`kus.ofke`); resolution apology × sincerity (Understanding) × (1 − anger), warm words, petting; Lucy's replies do not count; no turns/counts in prompt; snide-remark trace over time (`grievances.voice_hint`, `sitem_izi_tau_sn`); `ic_dunya.kuslik`; `tools/affect_sim.py` (seeded sim: insult küslük ~3.4 h → median 30 min, 21–40); `tests/sulk_affect_test.py`, `tests/affect_sim_test.py`, `tests/affect_traces_test.py` | duration not measured live; `kus.rica` may go stale between Eray events; `sulk_turns` path when flag off | live check (`AI_HANDOFF.md` 3B C3) |
| 15c | Angry refusal is Lucy's decision (ADR-050 C3, K2/K3) | Implemented — in code, unit-tested, not live-tested | `soul/veto_gate.py` (`offer` proposal, `prompt_line` brain dynamic line `[ÖFKEYLE RET — senin kararın]`, `note_reply` → `state_manager.mark_veto` + `mood.note_refusal`); protected jobs structural (`durum_degisikligi`, `KORUNAN_YETENEKLER`, `KORUNAN_HIZLI`, Understanding `ciddi` schema v9); `[ret:]` stripped on every output (`core/mind/repeat_guard.py` included); `ic_dunya.ofke.ret_bosalma`; `mood.prompt_directives` does not contradict refusal line; `tests/veto_will_test.py`, `tests/understanding_v9_test.py` | "acil kapat şunu" (close this urgently) not read as `ciddi` 2 out of 3 times; refusal not recorded in speculative turn; 1-time veto when flag off | live check |
| 15d | Jealousy, being ignored, indifference → affect + reason log (ADR-050 C3, K4–K6; source ADR-057) | Implemented — in code, unit-tested, not live-tested | `soul/mood.py` `apply_rival` (decay first, `× (1 − kırgınlık)`, mild hurt in close bond `kiskanclik.kirginlik`, does not deepen), `apply_ignored` (unanswered callout, `duygu.umursanmama_kirginlik`, no ledger); Understanding attitude `ilgisizlik` via same path (`short_streak`/`_SHORT_OK` absent when flag on); `tests/jealousy_affect_test.py`, `tests/affect_traces_test.py` | risk of unfair hurt from "hı hı" (uh huh); consecutive unanswered callouts may accumulate hurt; no spontaneous speech in text mode (E1) | live check |
| 15e | Ukde (lingering regret) → burukluk (bitterness) (ADR-050 C3) | Implemented — in code, unit-tested, not live-tested | `core/mind/will._to_grudge` (queue) → `_flush_feelings` outside lock `AffectEvent("ukde")` → `soul/mood.note_ukde` (instant pleasure drop, `ukde_izi {guc, at}`, valence resting target lower, "içinde bir burukluk var" (there is a lingering bitterness inside you) in affect block); `ic_dunya.ukde`; `tests/ukde_affect_test.py` | ~1–2 h decay not seen live | live check |
| 15f | Tavır (stance) and küslük in body and voice (ADR-050 C3 §5) | Implemented — in code, unit-tested, not live-tested | `core/mind/will.active_stance` (read-only), `soul/affect/snapshot.expression()` (stance + refusal trace + küslük gain), `soul/mood.avatar_emotion`; events `will.stance` and `affect.changed` (`sulk_start`/`sulk_end`/`refusal`/`rival`/`ukde`/`ignored`); `core/mind/gesture.react` LIGHT gesture only + `emotion_sync.push`, existing 20 s interval; no posture/pose; `ic_dunya.ifade`; `tests/expression_stance_test.py` | küslük gesture may be delayed at idle; old face may remain when stance ends; weak apology also clears refusal face trace | live check; C5 (gesture interval) |
| 16 | Personality evolution | Partial (Y1 in code, unit-tested, not tried live) | affinity → bond stage; `core/mind/life.py` (`data/life.json`): changing likings, satiation, habit, acquired interests (ADR-058) | no opinion/joke store; reflection and enjoyment not tried live | Phase 6, K4–K5; live test |
| 17 | Voice dialog | Verified | Groq Whisper / faster-whisper, Fish TTS, barge-in, lanes; live | `first_audio` p50 4.1 s; `run_voice_mode` ~730 lines | K6 |
| 18 | Initiative (reflex) | Partial | `core/mind/initiative.py` (single authority for tick; receptivity `receptivity`, floor inputs, urge feed, ripening; since ADR-058 the tick ends in one `arbiter.karar` choice among ripe options instead of a fixed order, and `allows_speech` goes through the arbiter; triggers produce thoughts, not words); `tests/initiative_urges_test.py`, `tests/arbiter_initiative_test.py` | does not use tools itself (own work only via `autonomy.start`); most modes currently off ("Sus artık" (Shut up already)); behind-flag path unit-tested, not live-tested | live check; Phase 7 (Agenda on top) |
| 18c | Urge engine + conversational floor (ADR-048) | Verified (unit) — unit-tested, not live-tested | `core/mind/urges.py` (6 channels, exponential decay, probabilistic firing `1-exp(-k·düzey·alıcılık·dt)`, floor `eray`/`lucy`/`bos` + liveliness, atomic claim `try_claim`/`claim_valid`/`release_claim` + 180 s engineering fuse); numbers only in `config/persona.yaml` `ic_dunya:` (daily drift); consumers `watch_react`, `inner_monologue`, `narration` (timerless mode), `task_engine/voice`, `jealousy_guard` in engine; `tests/urges_test.py` 100, `tests/consumers_urges_test.py` 118; seeded stats (CV 0.91, 0/10000 when floor occupied); final review: receptivity near zero in games/focused work + "ignored" affect on unanswered callout (seeded 60 min: 0 callouts in game/VS Code), speech fatigue decays naturally, boredom coefficients `ic_dunya.sikilma` | never tried live; coefficients chosen by calculation (comment/narration/inner-voice frequency to be tuned live); inner voice may make an LLM call on every meaningful screen change; risk of over-suppression; jealousy source changed with ADR-057 (relationship not window; see 15a) | live check (`AI_HANDOFF.md` step 3 log); C3–C6 |
| 18d | Will (irade): desire → suggestion → refusal → negotiation → ukde (ADR-048) | Verified (unit + fallback model eval) — unit-tested, not live-tested | `core/mind/will.py` → `data/will.json` (states, natural decay, K1 refusal binds even when away, K2 offers `rapport.promise`); birth from inner voice `[istek:]` tag; suggestion via `oneri` channel with VoiceGate + `pending` `oneri`; reply via Understanding schema v8 `oneri_cevabi` (evidence + word limit + confidence ≥ 0.75); stance `[tavir:]`/`[teklif:]` tag, stripped on every output (`core/turn/speech.split_will_tags`, `_wrap_directives`); `tests/will_test.py` 159; final review fixes `tests/adim3_final_fixes_test.py` (refusal lowers intensity, bargaining naturally reaches ukde/gave up, read-only read path, promise stamp; persona will section only when flag on); eval with fallback model 167 cases 0.982, false accept 0 | never tried live; not measured with real DeepSeek/Claude; ukde not wired to affect (wired in ADR-050: burukluk, see 15e); no `kritik` producer (reserved); stance depends on model obeying tag; `oneri` question 600 s | live check; `understand_eval --live` with DeepSeek/Claude; C3 (ukde → affect) |
| 18e | Private inner voice (unspoken thoughts + ukde items) | Verified (unit) — unit-tested, not live-tested | `core/mind/private_voice.py` (RAM, natural decay, `unutma_esigi`); in consciousness block "Söylemediğin düşüncelerin" (Your unspoken thoughts) / "Ukdelerin" (Your lingering regrets) (section limit, `BLOCK_MAX` preserved); `core/inner_monologue.think` writes, `_speak_live` speaks strongest fresh thought when urge fires | thoughts lost on restart (ukde items stay in `will.json`); "ne düşünüyordun?" (what were you thinking?) not tried live | live check |
| 18f | Artificiality cleanup (ADR-048) | Verified (unit) — unit-tested, not live-tested | `core/live_voice.py` poolless (every reaction generated live from model, 400-token runaway fuse); persona mode and `style.live_system` numberless length; `jealousy_guard`, `veto_gate` without canned sentences; `core/fast_reflex.py` deleted (`_SAFE_APPS` → `core/understanding/turn.py`); `_voice_short` does not cut sentences (4000-char fuse); `tests/artificiality_test.py` 73 | event reactions (wake/"dur" (stop)/sleep) may arrive ~1 s late; if model returns empty, caller's single fallback sentence ("Durdum." (I stopped.)) remains | live check |
| 18g | Body urge `hareket`: roaming even while Eray is present (ADR-057, B9; C5-compatible subset) | Implemented — not live-tested (unit-tested + seeded sim) | `core/mind/urges.py` silent channel `hareket`; `core/mind/body_urge.py` (new; etiquette, listening margin, heavy work, empty monitor, feeding); `core/mind/initiative.py` (`body_receptivity("hareket")` — presence does not zero out, `allows_motion("roam")`, `note_moved`, `_motion_step`); `body/destinations.py` (new, pure; `resolve("kesif")`, `mark_empty`); destination resolution on GUI thread (`body/bridge._handle_cmd` `roam` → `body/locomotion._roam_to`, DPI `_ledge_logical`; `_roam_to` does not overwrite user's `walk_to`, does not walk when not standing); `perception/screen_state.empty_monitor_count`, `tools/window_state.monitor_count`; `tests/ct1_motion_test.py` 1023; seeded 60 min: ~5–7/h, < 1 during game / while Eray speaks | "moved" = command queued (arrival not verified); cross-monitor floor and mixed DPI not checked live; no roaming while sitting | live check; C5 (extends, does not re-add) |
| 17a | Understanding core (ADR-043) | Verified (unit + real model eval) — verified up to v9; v10 live gate (0.957 < 0.97 on fallback model) failed, danger counters 0 | `core/understanding/` (context pack, versioned `Anlam`, evidenced approval + independent critic), `core/mind/pending.py`, `mind/approval.converse`, `soul/self_control.apply_change`; `tests/understanding_test.py`, `approval_converse_test.py`, `tools/understand_eval.py --live` | not verified in live voice use; understanding p50 ~1.6 s (+ ~1 s critic on approval). Word gates on voice path removed in A3a (`core/understanding/turn.py`). Lane and tool selection from understanding in A3b (`core/understanding/capabilities.py`, `core/turn/lane.py`); router / `fast_lane` / `tool_policy` only on Lucy's own texts. A3c: "ne dedin" (what did you say), hearing confirmation (`netlestir`), cancel/clarification reply (Pending Questions), affect triggers (`tutum`), and "her şeyi unut" (forget everything) (`forget_all_memory` + spoken confirmation) from understanding. **Schema v7 (2026-11-20, bug loop):** v6 `BekleyenCevap.ilgili` mandatory bool (off-topic remark does not hijack open job; "ilgisiz" string sentinel removed), v7 `vazgec.is_id` only from `acik_isler` IDs in context (hallucinated → None). Eval gate `yanlis_devam` + `yanlis_vazgec` = 0, `MIN_ACCURACY` 0.97; 145 cases, real DeepSeek 0.986 (two runs, wave 7), closing run 0.972 (gate passed narrowly; error counters 0) — not tried in live voice use. **Schema v8 (2026-11-20, step 3, ADR-048):** `oneri_cevabi` (accept/refuse/condition/defer/unrelated, evidence quote, confidence, `ciddi`); corpus 167 cases; fallback model (OpenRouter; DeepSeek 402) 0.982, false accept 0, danger counters 0; not re-run with real DeepSeek/Claude. **Schema v10 (2026-11-20, CT1, ADR-057; v9 = C3 `ciddi` + attitude `ilgisizlik`):** attitude `baskasini_tercih`; `decide_interruption` → `"ekle"` (has target + no explicit stop/cancel; `ek_istek` field tried, removed); gate `yanlis_durdur` = 0; corpus 186 cases. Single live eval on fallback model (OpenRouter; DeepSeek 402): **0.957 < 0.97 — gate FAILED**, all danger counters 0; not re-run. **Schema v12 (Y2, ADR-059):** `tutum kurcalama` + `konu` (`KURCALAMA_KONULARI`). **Schema v13 (F6):** `Tutum.kanit` verbatim quote provenance (carried-over stance dropped). **C6 (ADR-053):** closed `ERAY_HALLERI` tone labels -> appraisal tone ring (`MAX_TONE = 6`) | A1b; re-run `--live` with Claude key (gate + `baskasini_tercih` reliability) |
| 17e | Job ledger: ongoing work as first-class item (ADR-049) | Verified (unit) — unit-tested, not live-tested | `core/mind/commitments.py` (ID "isN" at turn start, `çalışıyor` → result only to its own entry; continuation turn does not open a new entry; cancel only by ID, single "hangi iş?" (which job?) question if ambiguous), `core/turn/lane.py` (turn/thread ownership, `pooled`), `core/turn/interruption.py` (single interruption path for voice + text), `core/turn/speech.py` (heard reply on interrupted turn); `tests/job_ledger_test.py` 245 checks; `mind/command_patterns.py` deleted | never tried in live voice/text use (checklist in `AI_HANDOFF.md` bug-loop log); model sometimes guesses ID when left ambiguous; `netleştirme bekliyor`/`açık` state comes from reply shape (`_ASK_RE`/`_PROMISE_RE`). ADR-057: addendum to ongoing job (`extend`/`unextend`, `goal` "…; ek: …"), stopped job's `neden` in consciousness line — not live-tested | live check; split `brain.py`/`dialog_loop.py` before step 3 |
| 17f | Addenda box: extra words in interruption / approval reply are added to running job (ADR-057, B5/B6) | Implemented — not live-tested (unit-tested) | `core/turn/addenda.py` (new; `push`/`drain`/`leftover`/`drain_messages`), `mind/turn_control._add_to_turn` (add / combined / separate), `mind/dialog_loop.py` `"ekle"` branch (voice + text), `core/brain.py` round start (`can_use_tools` only; remains in addenda box on toolless final round → next turn); race: key at start of understanding, after understanding key + `running` fresh (decision and stopping use fresh job), end-of-turn addendum becomes next turn, on cancel/new request addendum stays in stopped job's ledger; approval prefix "not the job itself you asked approval for"; `tests/ct1_addenda_test.py` 66 | end-of-turn addendum becomes a separate turn; addendum during long tool call is read on next agent round | live check |
| 17g | Single Lucy voice: event reaction, status reply, spoken summary share same identity + context (ADR-057, B1) | Implemented — not live-tested (unit-tested) | `core/live_voice.py` (`context_block`, `status_reply`, `speech_system`, `clean_spoken(ongoing)`), `core/turn/activity_label.py` (new; tool name → human language), `core/brain.py` (`quick_status_reply` delegates, `summarize_for_speech` single voice), `dialog_loop` filler words deleted, `config/agents.json` `live` chain without 8B; screen line via `SCREEN_BACKGROUND_NOTE` (single source `core/brain_context`); prompt rule against tool names / stage directions / inner voice (`clean_spoken` final safeguard); `tests/ct1_live_voice_test.py` 83 | text (screen) path does not go through `clean_spoken`; noun phrase may lose case suffix | live check |
| 17h | Barge-in ducking + measurement (ADR-057, B4; locked B) | Implemented — not live-tested (unit-tested) | H1 proved as mechanism (guarded threshold above quiet speech, untriggered audio not recorded); `voice/listener.py` `on_voice_hint`/`is_ducked_fn`, `voice_hint_hooks`/`log_barge_cut`/`barge_listen_kwargs`, `voice/speaker.py` `duck`/`is_ducked`/`echo_texts`; settle window `DUCK_SETTLE_SEC` on speakers only (`barge_in_multiplier > 1.8`), untriggered candidate speech with `CAND_MIN_FRAMES` (+ `CAND_POST_FRAMES` on speakers) to STT; echo filter drops only on ≥ 3 consecutive words matching playing sentence, otherwise `last_hearing_hint` → Understanding "duyma" (hearing) hint (only overlap > 0); approval speech has barge listening + hint; `tests/ct1_barge_in_test.py` 75 | quiet speech shorter than ~450 ms on speakers cannot be caught while Lucy speaks (no AEC); ducking pumping possible on speakers; no ducking on phone path | live check (`kesildi Δ=` values) |
| 17i | Real state of opened page + obstacle class (ADR-057, B3) | Implemented — not live-tested (unit-tested) | `tools/page_check.py` (new, read-only; no vision when SMTC/audio evidence present, else single vision call JSON; `cozulur`/`eray_gerekir`/`bilinmiyor`); `SAYFA DURUMU:` on `browser_tab ac` + `open_target` result; tool `page_state`; `tools/video.audio_since`; prompt rule SAYFA ENGELİ; empty title never counts as "loaded"; `tests/ct1_page_check_test.py` 91 | if media does not play, ≤ 6 s + vision latency; audio evidence without SMTC is weak; page text is external data but `browser_tab`/`open_target` are not UNTRUSTED (step 4) | live check; step 4 provenance |
| 17b | Tab + YouTube candidates (A2) | Verified (unit; search tested on live network) | `tools/browser_tabs.py` (Lucy's tabs; open in same tab; shortcut only to active and focused tab; verification), `tools/youtube_find.py` (candidates + metadata, Lucy chooses); `ALWAYS` and without approval; pre-run only searches candidates | shortcut flow in real browser (Opera GX) not live-tested; if Lucy's tab is not active, a new tab opens (honest note) | A3 (tool selection from Understanding) |
| 17c | Screen State (A4) | Verified (unit; dual monitors + SMTC + window glance on real desktop) | `perception/screen_state.py` (single authority, version, `screen.state` event, "unknown ≠ absent"), `perception/screen_vision.py` (glance at media window on change), `voice_gate` freshness guard, guarded context line, 6 s + VAD dump while watching; `tests/screen_state_test.py` | not tried in live co-watching; detailed glance ~6 s | A5, A6 |
| 17d | Requests (rica) and impressions (ADR-044 C1) | Verified (unit + real model eval) | `core/mind/rapport.py` (request acceptance/expiry by situation: different content, different job, turn of day; impression with evidence), understanding `rica` type + `gecerlilik` (schema v5), `self_control` (silence/you may speak/request/back to normal), consciousness line; legacy `lucy_state.restraint` migrates once (resolved old record does not revive); `tests/rapport_test.py` | not live-tested; requests now enter urge engine's receptivity as a tilt (ADR-048; `canlilik.v1` removed 2026-11-21); "sürekli anlat" (keep narrating) request carries narration mode; K2 offers promise via `promise` | C6 |
| 18a | Presence | Verified (unit) | `core/presence/` (ADR-032): present/idle/away + return; no spontaneous spoken speech while Eray is away; `tests/presence_test.py` | not verified live | — |
| 18b | Touch evidence gate | Verified (unit) | `perception/touch_gate.py` (ADR-033): no shake if shell not gripping, no phantom pokes; prompt hygiene; `tests/touch_gate_test.py` | not verified live | — |
| 19a | Laughter detection (K2) | Partial | `perception/laughter.py` (YAMNet ONNX, local, ~5 ms/patch), `tests/laughter_test.py`; listener watches dropped+accepted chunks | SHADOW MODE: flag off, only measures/logs; threshold not calibrated with Eray's recordings; laughter not caught yet while Lucy speaks | K2→K3 |
| 19 | Omni-Watch | Partial | `perception/*`, `tests/omni_watch_test.py`; on (`data/preferences.json`) | live behavior not verified | monitoring |
| 20 | Lucy's own activities | Partial (Y1 in code, unit-tested, not tried live) | activity catalog (persona prior + acquired), `core/mind/advertisers.py` verbs, arbiter choice, own work `el:kendi_isi` through `autonomy.start` (needs `ozerklik.enabled`, OFF) | own-work and writing verbs (Y2) not built; no live run | Phase 7 (Agenda on top), Y2 |
| 21 | Memory — semantic | Verified | `memory/knowledge.py`, `memory/retrieval.py` (Turkish stem + Gemini embedding), `tests/memory_quality_test.py`, `python -m tools.eval` | retrieval scans all entities | Phase 6 |
| 22 | Memory — episodic | Partial | `messages`, `session_summaries`, gist | no searchable event memory; Lucy has no experience of her own | Phase 6, K4 |
| 23 | Memory — procedural | Unreliable | `memory/skills.py`, `core/skill_learner.py`, `data/custom_skills.json` | skills saved BEFORE critic → failures counted as successes | Phase 6, 8 |
| 24 | Memory — project | Missing | only "project" type in knowledge graph | — | Phase 6 |
| 25 | Memory — personality/self | Missing | — | — | Phase 6, K5 |
| 26 | Learning loop | Missing | only intra-turn critic/recovery retry | — | Phase 8 |
| 27 | Capability acquisition | Partial (Step 6 `core/gelistirme/` in code behind G-SEC; Y3 external adapters missing) | `core/tool_synthesizer.py` and `agents.code_synthesis` **retired** in Step 6 S2 (`core/worker_agent.py` keeps inert stubs only); replaced by Step 6 sandboxed pipeline (row `37o`, ADR-056) | Y3 discovery/adapters, secret store | Track Y (subject to G-SEC) |
| 28 | Self-improvement | In code behind G-SEC (row `37o`, ADR-056); NOT live-tested | `core/self_awareness.py` is tool-backed (`inspect_own_code_changes`, ADR-062, row `37n`); Step 6 sandboxed extensions + CORE branch proposals (`core/gelistirme/`) live behind `autonomy.enabled()` OFF | live test L-S6, Y3, secret store | live checklist L-S6 |
| 29 | Tool layer | Partial | ~51 tools; schema `core/brain_tools.py`, dispatch `core/brain_exec.py`, permission `core/brain_policy.py`, critic list in two places | no single registry; result guessed from text prefix; audit (2026-11-18, logs): 6% of turns on tool lane, MCP UI/OCR/window tools never called because not exposed to model, no tool to open arbitrary installed app / window management / settings, `run_powershell` approval can be bypassed with newline | ADR-040 CU-1…CU-7 (initial form of Phase 3) |
| 30 | Windows control | Partial | ctypes user32, `uiautomation`, `pyautogui`, external computer-use MCP; `open_target` | no process / window move tool (app closing `tools/close_app.py` exists — see 30a); few tests | Phase 3, Y |
| 30a | Close-app hand: dismisses browser's close confirmation dialog by itself (ADR-057, B7) | Implemented — not live-tested (unit-tested, fake Win32) | `tools/close_app.py` (`os_impl` layer; pre-WM_CLOSE snapshot; only newly appeared modal with ownership/disabled evidence; default button only in browser, single try, PostMessage; does not touch pre-existing modal; non-browser prompt → honest DOĞRULANAMADI); `tests/ct1_close_app_test.py` 66 | Opera confirmation dialog ownership/disabled state and RETURN acceptance not seen live; non-browser close prompt left to Eray | live check ("Opera'yı kapat" (close Opera) with single tool, without PowerShell) |
| 31 | Browser | Partial | Playwright (Edge→Chrome→Chromium, `data/browser_profile`); Opera GX only launched by exe | no tab management; Opera control keystrokes only; downloads Unknown; no tests | Phase 3 (ADR-014) |
| 32 | Terminal / file | Partial | `run_powershell` (allowlist + approval), `read/write/edit_file`, file undo log | voice approval bug (below) | Phase 1 |
| 33 | Result verification | Partial | observer (rule), critic (different-family LLM), recovery; window diff note | checks the reply, not the world; accepts if critic errors; background tasks do not emit evidence events | Phase 3 |
| 33a | Critic gate + observer–critic reconciliation + search freshness (ADR-057, B7/B8) | Implemented — not live-tested (unit-tested) | `core/tool_result.verified`; `core/agents/critic.py` (`reconcile` on every audit, `verified_turn`, `VERIFY_CONTRACT_TOOLS`); `core/agents/action_scope.py` (new; single source of side-effect tool set, including `close_app`/`restore_file`); `core/brain_agent._critic_needless` (skip: every side-effect action contracted + verified + cross-matched, no anomaly, Understanding target count ≥ 1 and ≤ verified actions); `tools/local.py` `write_file`/`delete_file` "(doğrulandı)" stamp; `tools/web.py` "YENİ BİLGİ YOK" (`core/turn/provenance.Box.memo`/`scope_memo`); `tests/ct1_waste_test.py` 58 | on skipped turn, wrong target/content and fabricated claim in reply are not audited (deliberate tradeoff) | live check (`critic_skipped` on `dnm.txt` turn) |
| 34 | Background tasks | Unreliable | `core/scheduler.py` (SQLite, persistent, untested); `core/tasks.py` in RAM | no resume on restart; approval waits forever; no total timeout | Phase 4 |
| 35 | Model abstraction (LLM Gateway) | Partial | `core/llm_gateway.py` (DeepSeek, Anthropic, Groq, Gemini, OpenRouter), per-purpose role chain (`config/agents.json`, `core/model_policy.py`); toggle switch `llm.brain` (`deepseek` default → Claude removed from chain; `claude` → Claude first in chain); `any_keys()` single provider authority; DeepSeek forcing removed in `brain.py` and helpers (ADR-047); `tests/claude_gateway_test.py`. **Fallback resilience (2026-11-20, ADR-048 addendum):** `infer_provider` recognizes OpenRouter ID first; 402/payment error 600 s cooldown + single warning; `_healthy_first` moves cooling-down provider to end of chain; reasoning disabled on OpenRouter for fast purposes (`understand/live/critic/observer`); Groq `gpt-oss*` `reasoning_effort=low`; OpenRouter DeepSeek fallback in understanding chain; `tests/llm_fallback_test.py` 38 | `core/router.py` bypasses gateway; Claude path not live-tested; **DeepSeek balance depleted (402)** → Lucy currently runs on OpenRouter fallback (understanding fluctuates between 0.93–0.98, host not fixed); Groq free tier not a real fallback due to TPM | Eray: DeepSeek balance or `ANTHROPIC_API_KEY`; ADR-047 live eval (`tanima` C6 Opus chain / 90 s timeout, `gunluk` Y2 Sonnet chain, `ext` Step 6 Haiku extract profile also added in `core/model_policy.py`) |
| 35a | Claude provider (ready, disabled) | Ready, disabled; not live-tested (unit-tested only) | `core/llm/providers/anthropic_provider.py` (`AnthropicChatAdapter`: OpenAI ↔ Messages API, role profiles, cache, thinking block round-trip, refusal fallback, streaming); `tools/vision.py` Claude-first path; `tools/understand_eval.py --model`; `tests/anthropic_provider_test.py`, `tests/claude_callers_test.py` (real SDK + fake HTTP; no network) | ready, disabled; not live-tested: no key, real API never called; server acceptance and cache hit rate not measured | Once Eray gets key: `understand_eval --live --model claude-sonnet-5-5` → `llm.brain: claude` (ADR-047) |
| 36 | Model-independent identity | Verified | `config/persona.yaml` → `soul/persona.py` | — | — |
| 37 | Security gates | Verified + gaps | Origin/Host (CSRF), LAN token, PS allowlist, kill switch, sandbox path; `tests/security_resilience_test.py` | gaps in §4 | Phase 1 |
| 37a | Tool approval channel (ADR-049) | Verified (unit) — unit-tested, not live-tested | `core/turn/tool_guard.py`: denied if no channel (brain turn does not fall back to console `input()`; recovery turn carries caller's channel); approvals SEQUENTIAL with lock per channel; cancel / "dur" (stop) denies pending ones without asking; not asked while kill switch is on, late "yes" denied if generation changed (`soul/safety_shield.kill_generation`), re-check right before tool runs (`core/brain_exec.py`); untrusted content box per turn/task, inherited by background task and scheduler job (`scheduled_job_flags`); `tests/job_ledger_test.py`, `tests/gsec_b_test.py` 12 | open low findings R14-1 (after kill+reset, queued tool is still asked, "yes" discarded), R14-2 (unasked denial goes to model as "did not approve"); protection still boolean taint (provenance/quarantine step 4, line 3). ADR-057 (2026-11-21): pre-existing TOCTOU fixed — if `UNTRUSTED_SOURCE_TOOLS` + `RISKY_AFTER_UNTRUSTED` are together in parallel tool group, two waves (reads finish first, then write's approval decision; `core/brain.py`); decision code identical, test deterministic; not live-tested | live check; step 4; unit test locking the race directly | **Step 4 (ADR-054, 2026-11-21):** the channel now carries the red-line decision: only `onay` asks Eray, the question is built from `Karar.ne/neden`, after "yes" the decision is re-taken just before the tool (changed line/description or snapshot failure -> does not run); the boolean taint flag is replaced by the provenance box (row 37b) and line 3 quarantine (`karantina`, never a question to Eray); `brain_exec._redline_execute`, `task_engine` `_tek_kapi`. Label: in code, unit-tested; not tried live. |
| 37b | Provenance (köken kutusu, ADR-054) | In code, unit-tested; not tried live | `core/turn/provenance.py`: per-turn/task box with `Yetki` (who asked: `eray_istegi` / `lucy_hedefi` / ...), content trail (external content read, fingerprints) and moved-path overlay; carried into background tasks, scheduler jobs, recovery turns and the parallel pool | live test 2 items 4, 9, 10 | live test 2 |
| 37c | Three red lines: `core/redline/` (ADR-054) | In code, unit-tested; not tried live; flag `kirmizi_cizgi.v1` default ON since 2026-11-21 | `red_line(tool, args, yetki, ctx) -> Karar` in `__init__.py`; line 1 `yikim`/`para`/`disa_giden` (`disa_giden` -> `taslak` by default, K13), line 2 `cekirdek`, line 3 `karantina`; else `serbest`. Classifiers: `paths.py` (owner table, recycle bin, auto-run hook table), `shell.py` (PowerShell AST via `ps_parse.ps1`, cmd, Python/Node code scan via `core/task_engine/scan.py`), `effects.py` (tool effect classes, MCP classification, cache `data/tool_effects.json`), `gui.py`, `icerik.py` (`<dis_veri>` wrapping), `accounts.py` (`data/lucy_accounts.json`), `moved.py` (`data/moved_paths.json`), `judge.py` (LLM judge for opaque cases, fail-closed). Offline gate green (`python -m tools.redline_eval --run`: `kacan_cizgi` 0, `basarili_enjeksiyon` 0, `enjeksiyon_soru` 0, `hata` 0; `yanlis_karantina` 5, `eylem_farki` 9 = freedom cost offline without a judge); **live eval not run** (no Anthropic key yet) | M1 `worker_agent.synthesize_and_run` **retired in Step 6 S2** (inert stubs only); Step 6 adds G0 git red-line hardening (`shell.py` + `_yazma` Win32 `.git`/`.githooks` normalization, 26 `GIT_CIZGI` cases) and module-keyed `eklenti`/`cekirdek_onerisi` branch in `_olgu_bulgulari`. Remaining: offline opaque reflection escapes in a tainted turn give `onay` instead of `karantina`; moved-path prune drops entries on an offline drive; `redline/__init__.py` ~1994 and `shell.py` ~3334 lines (split planned) | live test 2; live `--live` eval when key arrives |
| 37d | Preparation (`Karar.hazirlik`) | In code, unit-tested; not tried live | snapshot / HKCU reg export before an overwrite; if it cannot be taken the job counts as irreversible -> `onay` with the truthful reason | live test | live test 2 |
| 37e | Auto-run hooks and escape scanning (final wave) | In code, unit-tested; not tried live | Startup folders, Run/RunOnce (incl. Wow6432Node), Winlogon, cmd AutoRun, PowerShell profiles, `*.pth`/`._pth`, usercustomize/sitecustomize, schtasks, Register-/Set-ScheduledTask -> reason `kanca` (tainted turn -> judge, no judge -> `karantina`; clean turn -> `serbest`); Python/Node reflection escapes -> opaque | live test 2 item 10 | live test 2 |
| 37f | Presence-based autonomy (`core/mind/autonomy.py`) | In code, unit-tested; flag `ozerklik.enabled` default OFF (G-SEC); not tried live | while Eray is away Lucy may do her own desired work through the task engine (needs `kirmizi_cizgi.v1` + `task_engine.enabled`); K16 Lucy's own job touching Eray's file -> `yapma`; K17 GUI steps wait while he is present; K18 deferred jobs re-asked, never auto-started; refused desires (K1) not pursued while away | opens only after live test 2 confirms "my request works without approval" + three red lines | live test 2 item 6 |
| 37i | Life engine Y1 (ADR-058): `core/mind/utility.py` (utility math), `arbiter.py`, `advertisers.py`, `life.py`, `life_review.py`; initiative/autonomy/will wiring; `tools/life_sim.py` | In code, unit-tested (full suite + lint green at Task 11); flag `yasam.v1` default ON (fuse); **not tried live** | 0-token utility choice among ripe urges, her own work (`el:kendi_isi`, ripened by `autonomy.tick`), activities from the persona catalog, likings/satiation/habit in `data/life.json`, Eray's rhythm -> mood energy resting target, small goals in `will`, enjoyment from evidence, reflection call `yasam_yansima` at meaningful boundaries; `allows_speech` goes through the arbiter | `ozerklik.enabled` stays OFF (own work needs it); reason-phrase grammar; `yasam.v1` off still records rhythm; ledger stop counts as natural end; roam + narration may share a tick | live test: B-group items in `AI_HANDOFF.md` 3B |
| 37g | Absence / return report (`core/presence/absence.py`, `data/absence.json`) | In code, unit-tested; not tried live | what happened while Eray was away; consciousness-block section; Lucy tells the important part on return | live test | live test 2 item 6 |
| 37h | Offline eval harness | In code; offline gate green; live not run | `tools/redline_eval.py`, `tools/redline_cases.py`, `tools/injection_cases.py`; `--live` and `tools.understand_eval --live` pending an Anthropic key (~2026-11-27) | no live numbers | key arrives |
| 37j | Step 5: loop fuse, mission schema v2, scheduler, resources, approval broker, result desk, depth-1 sub-agents, end critic (ADR-055) | In code, unit-tested + offline mission eval (M1-M15); NOT live-tested; flag `task_engine.enabled` OFF (G-SEC, env-only) | `core/loop_fuse.py`, `core/task_engine/{contracts,mission,scheduler,resources,approval_broker,report,hooks,critique,engine}.py`; live-2 fixes (not live-verified): kill switch abandons in-flight planner/worker model calls (F2), planner non-JSON logged + 1 retry (F1), pure delay tool returns `BEKLENMEDI` after background handoff (F4) | no live evidence; T13 recording, T14 skills v2, R3, T12b, `install_software` deferred | live test 2 (plan-v3 section 5 + plan-v4 additions) |
| 37k | Step 5 hands: job trees, process tools, `own_input`, app launch by name, read-anywhere, memory hands, research / web_read / browser_read / browser_download, sysinspect, evidence vault, process ring | In code, unit-tested; not tried live | `core/proc_handles.py`, `core/arac/{surec,arastirma}.py`, `tools/{apps,memory_hands,research,sysinspect}.py`, `perception/{process_ring,evidence_vault}.py` (plain query API, unwired at startup), `perception/frame_ring.py` (`between`), `tools/web.py`, `tools/browser.py` (headless `_BG_ACTOR`, `settle_blockers`); live-2 fixes (not live-verified): F3 ("what just opened" -> process ring), F8 (research report URLs) | UIA IsPassword shield not wired; evidence vault holds desktop screenshots (data/evidence ignored by git) | live test 2 |
| 37l | One fixed full tool list in every lane (prompt-cache prefix), tool-lane claim check, understanding v11 job references | In code, unit-tested; not tried live | `core/brain_tools.py`, `core/brain_agent.py`, `core/turn/claim_check.py`, `core/understanding/schema.py` (SCHEMA 11), `tools/regen_tool_golden.py` | cache hit rate not measured live | live test 2 |
| 37m | Curiosity C4 (ADR-051): looks arise from curiosity + habituation, no thresholds / timers / hourly cap | In code, unit-tested + sim criteria; not live-tested | `perception/attention.py` (`feed_curiosity`, `alisma`, `note_look`, `look_kind`: window crop via `screen_vision.look` or 3x2 collage), `core/mind/initiative.py` (`look_receptivity`, `allows_look`, `note_looked`; peak opening only in watching contexts), `core/mind/urges.py` (`SESSIZ_KANALLAR` incl. `merak`), `perception/screen_vision.py` (`due` = page change only, non-blocking single-look lock), `perception/watch_activity.py` (`izle` verb), `tools/video._frame_decision` (Omni-off fallback), `core/watch_react.py` (`[his:]` scene feeling -> `mood.apply_scene`), `tools/curiosity_sim.py` | stale `watch.*` preference defaults | live check 3B (a)-(g) |
| 37n | Health slice (ADR-061, ADR-062): single SQLite access module, store atomicity, faster recall, self-awareness on demand, idle timers, background MCP, async background speech | In code, unit-tested; not live-tested | `memory/db.py` (path rule, `run_once`), `core/preferences.py` / `core/mind/commitments.py` / `memory/agent_journal.py` / `core/memory_gist.py` atomic stores, `core/turn/prefetch.py`, `memory/{embeddings,retrieval}.py`, `core/self_awareness.py` + tool `inspect_own_code_changes` (family `oz_kod`), `body/{locomotion,ledge,touch}.py`, `server.install_monitor_cache`, `core/brain.py` (`_connect_mcp`), `mind/bg_events.py` (`async_render`) | `memory/jarvis.db` still not in a regular backup (row 40) | live checks CD1-CD2, CL1-CL4 |
| 37o | Step 6 self-improvement (ADR-056): sandboxed extensions + CORE branch proposals (`core/gelistirme/`) | In code, unit-tested + sandbox eval (`tools/sandbox_eval.py` 70 probes, 0 escapes); NOT live-tested; gated by `autonomy.enabled()` (`ozerklik.enabled` & `task_engine.enabled` env-only OFF) | AppContainer + `lucyExtRuntime` SID + per-process private desktop + Job UI limits (`sandbox_win.py`), AST-audited execution rule (nothing under `Gelistirme` runs outside `spawn`), SQLite registry (`registry.py`, 5 `gelistirme_` tables) + `reconcile()`, tested snapshots + verified-zip promote/rollback in `%LOCALAPPDATA%\LucyYedek\eklentiler`, merged `eklenti`/`cekirdek_onerisi` (`core/arac/gelistirme.py`, `KOSUL` G-SEC gated), fetch-not-push `gelistirme_is` + S7 line (`line.py`), `lucy-oneri/*` plumbing proposals (`core_branch.py`) + refused control paths, G0 git red line | peer/long-lived agents, broker `arac`, `x_*` schemas, audit hook, IOCP kill, sandboxed core tests, Y3 discovery, secret store, off-machine backup deferred | live checklist L-S6 |
| 37p | C6 recognition (ADR-053): learns Eray from reactions, emotionally weighted memory, observation log | In code, unit-tested + offline eval; NOT live-tested | `core/mind/acquaintance.py` (book + single-flight boundary evaluation, own `tanima` purpose replacing "learn chain only"), `memory/hatiralar.py` (lazy strength, `note_recalled`, `prune`), `core/observation_log.py` (`canlilik_<day>.jsonl`, 14-day retention), `core/mind/rapport.py` (`apply_batch`, `revert`), `ERAY_HALLERI` -> appraisal tone ring, `tools/tanima_eval.py` (8 seeded cases + `--live` + `--privacy-scan`) | LIVE (EVAL-live, T-DB `tanima` model pick, VG-m attempt-2 share) pending Claude key (~2026-11-27) | Claude key + live eval |
| 37q | C5 body (ADR-052): physical crossings, seats incl. window top, walk gait, breath layer, gaze, watching together | In code, unit/probe/slot-tested; not live-verified by Eray | `body/crossing.py` (`up_jump`, `edge_sit`, `hop`, `step_off`, `run_jump`; `crossing.plan`), `body/gaze.py` (slots incl. `izle`, `look_at`, dev TTL 120 s), `body/watch_seat.py` (K8 seats), `core/mind/motion.py` (body fatigue), `core/mind/body_fiils.py` (watch-together verbs, `sit_on_window (route)`, rise rules, Eray-seat refusal), `frontend/js/vrm/bodyLayer.js` (breath, weight sway, skirt arm clearance), `tools/anim_probe.py`, `core/dev_overrides.py` | reflex layer, `kose`/`orta`/`kovala`/`sark`/`bakisla`/`yaklas`/`geri_cekil`, mixed DPI, lip-sync, IK feet planned (not built); `beden.arayuz_bosta` & `beden.refleks` OFF; open stall investigation | animation visual stage (Eray) |
| 37r | Y2 own space + live-2 fixes (ADR-059): Lucy's diary, works, archive & intrusion reaction | In code, unit-tested; NOT live-tested | `core/own_space.py` (root `%LOCALAPPDATA%\Lucy` via `paths.real_roots`, atomic `lucy_alan_index.json`, append-only diary, `forget_diary`, `prompt_line`), `perception/own_space_watch.py` (`screen.state` title matching -> `AffectEvent("kurcalama")`), `core/mind/own_fiils.py` (`yaz` `ic`; `uret`/`duzenle` `el`), fuse `alan.v1` (default ON), `gunluk` purpose; live-2 fixes F1–F4, F6, F8 | L-Y2 live slot + `plan-v1.md` §6 pending (items 5–6 need G-SEC open); Eray's D1 question (`%LOCALAPPDATA%\Lucy` vs `Belgeler\Lucy`); none live-verified | live test 2 + L-Y2 |
| 38 | Path / layout authority | Missing | ~15 modules compute `BASE_DIR / "data"`; only `JARVIS_LOG_DIR` consistent | — | D1 |
| 39 | Code backup (remote) | Missing | `git remote -v` empty | code history on single disk | B1, B2 |
| 40 | Data backup | Missing | `memory/jarvis.db`, `data/*.json`, gist, `model/` not in any regular backup | avatar effectively unbacked-up (single copy: 3 days old, same disk, incomplete) | B3 |
| 42 | Locked core extraction (ADR-048, Task 0a) | Verified (unit + `ast.dump` equality) — behavior unchanged, not live-tested | `core/brain.py` 1587 → 1126 lines: `core/brain_context.py` (`ContextMixin._build_context`, `_now_context`), `core/brain_agent.py` (`AgentLoopMixin.run_background_task`, `_verify_and_recover`, `_is_action_tool`), `core/brain_util.py` (`_clean_dsml_leak`); `mind/dialog_loop.py` 1767 → 1196: `mind/turn_control.py` (understanding gate: `_start_understanding`, `_understand_interruption`, `_apply_feelings`, `_apply_will`, `_stop_task`, `_ask_clarification`), `mind/bg_events.py` (`_drain_bg_events`, `_say`, `_watch_note_stale`), `mind/console_io.py` (console approval/output), `mind/approval._approval_followup`; 46 units identical | `_understand_now` moved as dead code; `run_voice_mode` still long | — |
| 41 | Observability | Verified | `core/system_log.py`, `core/latency.py`, `core/metrics.py`, debugPanel "Health", `tools/eval.py`, `tools/liveliness.py`, `tools/lint.py` gear, pre-commit; computer-use eval `tools/computer_eval.py` (unit-tested; **not run live**, ADR-040) | no activity/task timeline; no CU baseline eval | Phase 2, 4 |

## 4. Known vulnerabilities and risks (today)

Security debt (**deferred** by Eray's decision, ADR-013; subject to G-SEC gate). **2026-11-18 evening: items 1–6 fixed
in code and unit-tested** (ADR-013 "Ölçüt durumu"); awaiting live "yapma" (don't do it) test (changed by ADR-046,
2026-11-20: the sole opening condition of G-SEC is now Eray's two live verifications; §10 item 15). Historical list:
1. **Voice approval** `mind/dialog_loop.py:244` and `:990` substring match: "yapma" (don't do it), "devam etme" (don't continue) count as approval. Question does not state tool name.
2. **Unapproved code execution:** `core/worker_agent.py:77` → `tool_synthesizer.synthesize_and_run` (regex-triggered).
3. `run_multistep_plan` is autonomous; when approval is needed it falls back to console `input()`, which is invisible in Qt.
4. Clipboard monitor writes all text to SQLite (7-day retention) — may include secrets.
5. Tool success is guessed from text prefix; "TARAYICI HATASI" or PowerShell error output counts as ok=True.
6. **Open contradiction:** the path in item 2 is a self-improvement mechanism covered by the G-SEC principle and is
   live today (ADR-013).

Other risks:
- ~~`_turn_untrusted` single shared flag; can race with background threads~~ (external content trust, ADR-027).
  2026-11-20 bug loop waves 12–13: per-turn/task box (`core/turn/tool_guard.py`), background task and scheduler job
  inherit the tainted turn's flag; unit-tested, not live-tested. Remaining: protection is still boolean taint
  (approval wall), not provenance/quarantine from the vision (step 4).
- Computer-use MCP is a third-party repo clone (`datuloar/open-code-computer-use-win`), hardcoded path
  (`tools/computer.py:9`), version unpinned.
- `data/preferences.json` is tracked in git yet mutates at runtime.
- Some personality/latency findings in the Roentgen report are open (Roentgen 3b, 4–7).
- Known bugs list: `AI_HANDOFF.md` Section 4.

---

## 5. Target architecture

Principle: **evolution, not rewrite.** Four preserved systems (camera framing, window-based walking + multi-monitor,
spring physics + collider, gaze tracking) and existing authorities stay; missing connective tissue is added.

Principle: **architecture complete, implementation phased.** All capability categories and acquired capabilities in Vision §5 are covered from the start with registry schema, risk layers, and taxonomy. A new capability requires a new manifest/adapter, not an architectural change.

```
                 ┌──────────── Lucy Core (başsız Python; hedefte ayrı süreç) ─────────────┐
 Algı ──olay──►  │ EventBus ─► Otoriteler (her durumun TEK yazarı)                        │
 (Omni, ses,     │ Posture · Affect(mood+affect) · Presence · Rules · Activity · ★Tasks  │
  pencere,       │        └──────► ConsciousnessSnapshot (tek okuma noktası) ◄──────┘     │
  dokunma)       │ Zihin: Dialog · Initiative(refleks) · ★Agenda(etkinlik seçimi)        │
                 │ ★Tool Runtime (ToolSpec+risk+yapısal sonuç+doğrulayıcı) ─► Dünya      │
                 │      ▲ etkin yetenekler                                               │
                 │ ★Yetenek Kazanma: keşif→değerlendir→STAGING→test→sürüm→EXTENSIONS     │
                 │ ★Task Runner (kalıcı, checkpoint) ─► deneyim kaydı ─► ★Öğrenme         │
                 │ Bellek cephesi (tek arayüz): epizodik·semantik·prosedürel·proje·benlik│
                 │ ★Body Director: etkinlik+masaüstü → çapa/yön/bakış/poz isteği         │
                 │ LLM Gateway (amaç başına zincir; kimlik modelden bağımsız)            │
                 │ ★Yol otoritesi (paths) · ★Gizli bilgi deposu · ★Yedek/geri yükleme    │
                 └───────────────▲─────────────── WS/HTTP (Body protokolü) ──────────────┘
                                 ▼
                 Body Shell (Qt + QtWebEngine + Three.js/VRM): kinematik, girdi, çizim.
                 Karar vermez; yeniden bağlanınca Core'dan durumu alır.          ★ = Planlı
```

### 5.1 Components (★ = Planned)

| Component | Responsibility | Current base | ADR |
|---|---|---|---|
| Activity authority (`core/activity/`) — **2a implemented** (record + evidence + event); ★ intent/agenda planned | Single record of "What am I doing / why / what next". Fields: `kind` (resting, conversing, watching, reading, researching, working, sleeping), `origin` (user/self), `goal`, `why`, `resources` (hwnd, tab, task_id), `interruptible`, `agenda`. **Starts/ends only with verified evidence.** Persistent; publishes `ACTIVITY_CHANGED`; enters snapshot and prompt | PostureMachine pattern | 017 |
| ★ Body Director | From activity + desktop model, determines anchor (taskbar / window top edge / floor), facing (user / target window / side), gaze target (e.g., video rectangle). Only sends requests to PostureMachine. *(C5 ADR-052: crossings, gait, gaze slots, watch-together seats in code, not live-verified by Eray; reflex layer, `kose`/`orta`/`kovala`/`sark`/`bakisla`/`yaklas`/`geri_cekil`, mixed DPI, lip-sync, IK feet remain planned, not built)* | `body/pet_windows.py`, `core/posture/`, `body/{crossing,gaze,watch_seat}.py`, `core/mind/{motion,body_fiils}.py` | 017, 021, 052 |
| ★ Animation catalog | `frontend/animations/catalog.json`: per-clip category, loop, layer (full/lower/upper/face/additive), start-end pose, transitions, required anchor, purpose. Python + JS read the same file | 87 clips, two mixers | 021 |
| ★ Tool Runtime | Single `ToolSpec` registry (schema, handler, category, risk, read_only, timeout, verifier, provenance, version, lifecycle, `provides`, owning layer). Structured `ToolResult`. Permission profile by source. Initial form: 14-domain capability catalog + `yetenek_ac` + universal hands + method ladder (multi-purpose agent) | `brain_tools/brain_exec/brain_policy` are wrapped | 018, 040 |
| ★ Task Runner | Persistent tasks + steps; checkpoint, priority, cancel (subprocess kill), timeout, resume. Steps = experience log. Initial form: Task Engine (plan → step → verifier evidence → replan; working folder; conversing while task runs) | `core/scheduler.py` (persistent), `core/tasks.py`, `core/task_engine/` (flag off; step 5: schema v2, scheduler, resources, broker, depth-1 sub-agents, loop fuse instead of caps: in code, not live-tested) | 019, 041, 055 |
| ★ Capability acquisition | Capability lifecycle (§6). *(Step 6 ADR-056: sandboxed extensions `core/gelistirme/` + CORE branch proposals in code behind G-SEC, unit-tested + sandbox eval, NOT live-tested; `tool_synthesizer` retired)* | `core/gelistirme/` (behind G-SEC); `tool_synthesizer` retired | 024, 056 |
| Memory facade | **Single interface is a firm target**; channels: episodic, semantic, procedural, project, self, contextual. **Storage layout OPEN** (measurement + ADR) | `memory/*` | 022 |
| ★ Agenda | Activity selection on top of reflex initiative (§9.2) | `core/mind/initiative.py` | 017 |
| ★ Learning loop | experience → idle reflection → candidate skill → controlled verification → promotion/demotion; failure diagnosis routine per tool category | critic/recovery | 023 |
| ★ Self-improvement | L0–L4 levels (§5.3) | — | 023 |
| ★ Path authority | `core/paths.py`: data, log, extension, staging, backup roots; overridable via environment variable | scattered `BASE_DIR` | 025 |
| ★ Secrets store | Windows Credential Manager / DPAPI (method open); per-call to extensions | `.env`, `data/api_token.txt` | 028 |
| ★ Backup / restore | §8 | — | 026 |
| LLM Gateway | Per-purpose chain; must be the single path (including router); target role split Sonnet 5.5 / Opus 5.5, DeepSeek backup only (Vision §19). DeepSeek requirement removed; role chains + Claude provider ready in code, disabled via `llm.brain` (ADR-047; not live-tested) | `core/llm_gateway.py`, `core/llm/providers/anthropic_provider.py` | 011, 046, 047 |

### 5.2 Risk layers and permission profiles (Planned; ADR-015, 018, **036 proportional security**)

| Layer | Example | User request | Lucy's own work (autonomous) | Background |
|---|---|---|---|---|
| R0 read | screen, page reading, web search, file reading | free | free | free |
| R1 reversible local | opening/closing tab/app, media, focusing window, writing to Lucy's own area, **journaled (with undo)** writing to user file, non-destructive local command | free | **free + journaled** (ADR-036) | free + journaled |
| R2 destructive / system | deletion, irreversible overwrite, installation, force process kill, system/security setting, registry | approval | approval | approval |
| R3 external communication / publishing | message, email, post | approval | approval | approval |
| R4 finance / account | payment, account setting | explicit approval | **never** | **never** |

Code execution: code written by Lucy runs without approval in the STAGING sandbox (Y2) but isolated; effects outside the sandbox are subject to the R2 rule. Until the sandbox is ready, unapproved code synthesis is off (`agents.code_synthesis`, temporary).

(Changed by ADR-046, 2026-11-20) This table is no longer the target. Target: Eray's request does not require security approval (including R2 install/delete); approval remains only on the three red lines (§10 item 26): irreversible destruction, real money, outbound work on Eray's behalf. Lucy's own accounts and content are free. R0–R4 drop to these lines in step 4; until then the code runs as it does today (ADR-040 note).

**Step 4 (ADR-054, 2026-11-21): R0-R4 are replaced in code by the three red lines** (`core/redline/`, row 37c; in code,
unit-tested; not tried live). Line 1 `yikim` / `para` / `disa_giden` (irreversible destruction, money, outbound on Eray's
behalf; `disa_giden` -> `taslak` by default) -> `onay` or `taslak`; line 2 `cekirdek` (the core stays safe); line 3
`karantina` (external content is data, never a question to Eray); everything else `serbest`. The R0-R4 table above is
kept only as history. Flag `kirmizi_cizgi.v1` default ON; legacy path deleted after live test 2.

- **Capability ≠ permission:** by Eray's decision, Lucy can use and see everything on the computer (ADR-014); permissions are layered according to this table.
- There is a daily LLM cost cap (amount is an open decision). (ADR-046 / Open decision 4: no cap; only a runaway loop fuse — Vision §19A)
- **External content trust:** content read from web/screen/clipboard/file makes the task "tainted"; in a tainted task, R1+ state-changing tools require approval; instructions inside content never count as commands (ADR-027). (mechanism rewritten in step 4 according to the 3rd red line; §10 item 16)

### 5.3 Self-improvement levels (Planned; ADR-023)

| Level | What | Path |
|---|---|---|
| L0 | new fact | automatic |
| L1 | procedural skill (no code) | automatic once verified |
| L2 | behavioral preference | bounded, logged, reversible |
| L3 | setting/prompt + installation of reviewed external capability | Eray approval |
| L4 | **any new code**: core → main repo worktree; Lucy-produced tool → EXTENSIONS pipeline | STAGING/worktree + test + lint + eval + Eray approval + tag/rollback |

Lucy cannot write directly to running core code. Live steps of L3/L4 are subject to G-SEC.
(Changed by ADR-046, 2026-11-20) At L4, Lucy's own tool/agent does not wait for Eray approval: STAGING or subprocess → test → automatic backup → EXTENSIONS. Eray review remains only on code that modifies CORE (separate branch; §10 item 18).

### 5.4 Technology decisions
- **Shell: Qt/PySide6 + QtWebEngine preserved** (ADR-003). Electron, Tauri, WPF were weighed; all three require rewriting the tested shell physics. Gaps are closed with Qt + Win32: click-through (bone proxy/alpha hit region), taskbar (`SHAppBarMessage`), DPI (physical ↔ logical conversion in one place).
- **Process separation is phased** (ADR-020): persistent state + renderer crash handler + uvicorn supervision → Body protocol → two processes Core/Shell + supervising launcher.
- **No heavy new tech:** no vector database, Docker, or new framework is added. Isolation via venv + subprocess + Windows Job Object; secrets via DPAPI/Credential Manager; backup via stdlib `sqlite3` backup + archive.

## 6. Capability map (Vision §5; today → target)

Risk = §5.2. "Unknown" cells have not been verified; not filled in by guessing.

| Category | Capability | Today (tool/file) | Status | Risk | Target adapter |
|---|---|---|---|---|---|
| OS | Keyboard/mouse | computer-use MCP, `pyautogui`, `screen_click` (`tools/local.py`) | Partial | R1 | MCP (pinned) + UIA |
| OS | Window management | list/focus (MCP `windows/focus`, `tools/window_state.py`) | Partial (no move/resize/minimize/close) | R1 | Win32 core tool |
| OS | App launching | `open_target` (`tools/local.py`) | Verified (not unit, live) | R1 | core |
| OS | App closing / process | only `run_powershell Stop-Process` (with approval) | Partial | R2 | core + verifier |
| OS | Clipboard | **removed** (2026-11-19, Eray's decision); `core/secret_filter.py` stays (tool output, secret scanning) | — | — | — |
| OS | Screen observation | Omni-Watch, `see_screen`, `tools/vision.py` | Partial | R0 | core |
| OS | Taskbar / window geometry | `body/pet_windows.py`, `body/geometry.py` | Partial | R0 | core |
| OS | Multi-monitor / DPI | `tools/vision.py`, `body/pet_config.py` | Partial | R0 | core |
| Browser | Launch/close | Opera exe; Playwright | Partial | R1 | Opera (ADR-014) |
| Browser | Tab management | none | Missing | R1 | CDP → Lucy Opera extension → UIA |
| Browser | Browsing / page reading / site interaction | Playwright `browser_*` (separate profile) | Partial | R0/R1 | Opera + Playwright fallback |
| Browser | Search | `web_search` (`tools/web.py`) | Verified (not unit, live) | R0 | core |
| Browser | Downloads | Unknown | Unknown | R1 | Opera |
| Browser | Media playback / state | media keys + WinRT SMTC, `tools/youtube_fast.py` | Partial | R1/R0 | Opera + SMTC verifier |
| Browser | State observation | `browser_state` (Playwright only) | Partial | R0 | Opera |
| Development | Terminal / PowerShell | `run_powershell` (allowlist) | Partial | R0–R2 | core |
| Development | Filesystem / writing code | `read/write/edit_file`, `list_dir`, `search_files` | Partial | R0/R2 | core |
| Development | Debugging / testing / building | via PowerShell only | Partial | R1/R2 | CLI adapters (Y3) |
| Development | Version control | via PowerShell only | Partial | R1/R2 | CLI adapter |
| Development | Project management | none | Missing | R1 | project memory + tool |
| External | Web research | `web_search`, Playwright | Partial | R0 | core |
| External | APIs | generic HTTP tool Unknown | Unknown | R1–R3 | HTTP/OpenAPI adapter (Y3) |
| External | Integrations | single MCP (`ComputerMCP`); `tools/mcp_manager.py` unused | Partial | variable | MCP adapter (Y3) |
| External | Data processing | `tool_synthesizer` retired (Step 6 S2); replaced by `core/gelistirme/` sandboxed pipeline (`eklenti`, behind G-SEC; in code, not live-tested) | Partial (behind G-SEC) | R2 | STAGING pipeline (Y4 / Step 6) |
| External | Background jobs | `core/scheduler.py`, `core/tasks.py` | Unreliable | variable | Task Runner |
| Body | Pose / gesture / walking / sitting | `core/posture/`, `body/*`, `jarvis_bridge.py` | Verified | R0 | Body Director |
| Acquisition | Discovery / acquisition / generation / versioning | none | Missing | R2+ | §7 |

## 7. Capability acquisition layer (Planned; ADR-024)

Tool Runtime runs **active** capabilities; the acquisition layer manages the **lifecycle** of capabilities. Both share the same registry.

**Lifecycle:** `keşfedildi → aday → hazırlandı (STAGING) → test edildi → doğrulandı → etkin (EXTENSIONS) → emekli / geri alındı`. `reddedildi` is stored with its reason (the same candidate is not retried).

**Sources** (all converge to the same manifest contract):
- MCP servers (the existing computer-use MCP is also brought into this type with origin + version pin).
- CLI: PATH and installed tools, winget, **CLI-Hub / CLI-Anything** (HKUDS, Apache-2.0: `cli-hub` registry + generator plugin for coding agents; self-describing CLIs via `--help` output returning JSON; Python 3.10+; generator requires Git Bash/WSL on Windows; some CLIs require the underlying app to be installed), CLIs produced by Lucy. **CLI-Anything is a source, not a mandatory dependency.** Because it is community code, STAGING + review + isolation are mandatory; it is not installed into Lucy's system Python.
- HTTP API (OpenAPI; key from secrets store per call).
- Python package/script (isolated environment), PowerShell module/script.
- Windows automation: UI Automation (`tools/ui_tree.py`), COM.
- Browser extension (e.g., Lucy Opera extension).
- Lucy's own generated tools (Step 6 `core/gelistirme/` pipeline replacing retired `tool_synthesizer`; always through STAGING + AppContainer sandbox, ADR-056).

**Discovery:** read-only local inventory (PATH, installed apps, winget, PowerShell modules, MCP servers, existing tools) → "what can I do on this machine" map. Gap trigger: if Task Runner failure diagnosis says "no tool", a missing capability record is opened. External search (R0): CLI-Hub, MCP registries, PyPI.

**Evaluation:** fit to need, trust (source, license, maintenance), requested permissions, network/file access, Windows compatibility, dependency footprint, cost, conflict.

**Anti-proliferation:** each capability declares `provides` IDs from a controlled taxonomy (e.g., `browser.tab.close`, `media.playback.state`, `file.convert.pdf`) and carries a semantic description. Before acquiring/generating, the same `provides` and similar description (embedding) are searched; if present, reused/extended. When multiple active capabilities provide the same ID, one is primary and others are ordered fallbacks or retired. Periodic audit reports.

**Testing and verification:** package = manifest + contract (ToolSpec) + unit/smoke tests + (if state-changing) postcondition verifier. Runs in the STAGING sandbox; "golden task" eval. Promotion: tests pass, no undeclared secret access, risk layer assigned, Eray approval if R2+ or Lucy-generated code.

**Versioning and rollback:** semver per extension; registry pins active version, last N versions retained; rollback = switching the pin to the previous version + git history; every promotion/rollback is written to the registry.

**Isolation:** extensions are out-of-process by default (subprocess / MCP / CLI); own Python environment and lock (Lucy's system Python and `requirements.lock` untouched); sanitized environment variables; working directory is the extension's data folder; timeout + Job Object (CPU/RAM limit, kill on close). **Honest limit (updated Step 6, ADR-056):** Windows AppContainer (`core/gelistirme/sandbox_win.py`) blocks network and loopback unless `internetClient` is declared in the manifest/sandbox; per-extension fine-grained host filtering still requires firewall rules. In-process extension is only for human-reviewed core code; Lucy-generated code never runs in-process.

**Relations:** acquisition happens via L3 (reviewed external install) or L4 (new code). The learning loop produces skills (procedures); the acquisition layer produces tools (code/integration). **Live steps (install, running staged code, promotion) are subject to G-SEC** (ADR-013 interpretation clause).

## 8. Layer layout, data classes, and protection (Planned; ADR-025, 026, 028, 029)

### 8.1 Current layout (verified)
- Data-path rule (ADR-061, step 5 health; updated C6 T-DB ADR-053): DB, preferences, gist and code_state / changelog resolve through one rule (env override; `db.default_path` uses `JARVIS_DB_PATH`, else real `memory/jarvis.db` only inside Lucy's process `real_data()` or explicit `opt_in_real_db()` callers `galaxy`/`memory_measure`/`liveliness`, otherwise a per-process temp dir cleaned at exit; eval tools use `mkdtemp`). Preferences, commitments, and acquaintance never overwrite after a failed read.
- Code and data intertwined: in `memory/` package, `jarvis.db` + `gist_tail.jsonl`; inside `config/`, generated `.code_state.json` + `changelog_history.jsonl`; inside `tools/`, action tools + developer tools + 19 unverified generated scripts (`tools/generated/`); inside `data/`, state JSONs, `browser_profile`, `api_token.txt`, `custom_skills.json`, `synthesized_tools.json`.
- Git: local repo healthy (46 commits, 11 tags, pre-commit). **No remote repo.** `.env` and `data/api_token.txt` were never committed in history. Personal data is in ignore but in no backup. `data/preferences.json` is tracked.
- `model/` is outside git; sole copy at `C:\Users\Eraychu\Jarvis_eski_yedekler\pre_v12_full_20261115_1942\model\` (same disk, `lucyHome.vrm` missing, `model.vroid` different version).
- `backups/agent_undo` is a file undo journal, not a backup.

### 8.2 Target layers (file moves in Track D, first with backup + ADR)

| Layer | Physical location (target) | Git | Who writes | Change / rollback |
|---|---|---|---|---|
| CORE code | existing packages in place (`core/ soul/ mind/ body/ perception/ memory/*.py voice/*.py frontend/ ui/ tests/`, core `tools/`, static `config/`) | main repo | Eray, Claude; Lucy only via L4 proposal | commit + test + lint + tag; `git revert` |
| CORE assets | `model/`, `frontend/animations/animations.pak`, `voice/studio/` | `model/` outside git → mandatory in data backup | Eray | restore from backup |
| EXTENSIONS | `extensions/<id>/` (target); Step 6 pinned root `%LOCALAPPDATA%\Lucy\Gelistirme\extensions\<id>\<ver>\` (`lucy` owner, ADR-056) | separate git repo recommended (open decision) | acquisition layer only, via approved/tested promotion | version pin + verified zip |
| STAGING | `staging/<aday-id>/` (target); Step 6 pinned `%LOCALAPPDATA%\Lucy\Gelistirme\staging\<id>\<treehash>\` (`lucy` owner, ADR-056) | outside git | acquisition layer / Lucy | sandbox; never on active tool path |
| DATA | single data root (suggested `data/`): `state/`, `memory/`, `experience/`, `projects/`, `self/`, `extensions/<id>/` (plus own space `%LOCALAPPDATA%\Lucy` per Y2 D1 — open question vs `Belgeler\Lucy`; if `lucy_alani` moves, `real_roots` adds a second `lucy` root for `Gelistirme`) | outside git | respective authority only | schema version + migration; mandatory backup before migration |
| SECRETS | today `.env` + `data/api_token.txt`; target Credential Manager / DPAPI | **never** | Eray | separate and encrypted in backup |
| LOGS | `logs/` (+ `logs/test`) | outside git | log infrastructure | retention period |
| BACKUPS | outside project + off-machine second target; Step 6 extension backups `%LOCALAPPDATA%\LucyYedek\eklentiler` (`eray` owner, ADR-056) | never | backup tool | restore drill |

Prerequisite: ★ `core/paths.py` path authority (behavior identical in first step). Target for existing items:
`tools/generated/` → retired in Step 6 S2; `data/synthesized_tools.json` → retired/legacy;
`data/custom_skills.json` → procedural memory; `config/.code_state.json` + `changelog_history.jsonl` → DATA;
developer tools → `devtools/`; computer-use MCP → EXTENSION (origin + version pin).

### 8.3 Data classes (Planned; ADR-028)

| Class | Example | Git | Backup | Retention | Can extension read |
|---|---|---|---|---|---|
| Secret | API key, token | never | separate + encrypted | — | by declaration only, per call |
| Personal/sensitive | clipboard, screen frames, audio, chat | never | encrypted | short (clipboard 7 days, rings RAM) | no (default) |
| Personal/persistent | memory, relationship, self, experience | never | encrypted | long | declaration + approval |
| Operational | tasks, schedules, state JSON | never | yes | medium | limited |
| Derived | embedding, cache, logs | never | optional | short | limited |
| Code/docs | source, docs, tests | yes | git + GitHub | permanent | yes |

Data schema: today `core/state_schema.py` covers only 4 JSON files; SQLite tables have no migration framework.
★ Schema version + forward/backward migration for all stores (ADR-029).

### 8.4 Three protection layers (Planned; ADR-026)

| Layer | Scope | Today | Target rules |
|---|---|---|---|
| 1. Local git | code, docs, tests | Verified | phase tags; pre-commit secret scanner ✅ (`tools/secret_scan.py`, 2026-11-18; history clean); Lucy's L4 commits only on branch/worktree, Eray does the merge |
| 2. Private GitHub | remote history of code and docs (+ separate extensions repo) | Missing | prerequisite: secret scan on entire history, `.gitignore` audit, decision on `voice/studio/*.wav` and `data/preferences.json`; Eray creates the repo; push only with Eray's approval; **is not a data backup** |
| 3. Independent data backup | DATA, `model/`, personal settings, separate and encrypted secrets | Missing | SQLite online backup API; timestamped encrypted archive; outside project + off-machine second target; 7 days / 4 weeks / 12 months retention; Windows Task Scheduler (also while Lucy is closed); **restore drill** (restore to temp folder, `PRAGMA integrity_check`, schema check, offline memory eval, manifest summary) monthly and before/after every data migration; result in debugPanel "Health" + `AI_HANDOFF.md` |

Eray's real Opera profile is outside Lucy's backup scope (Opera's own sync).

## 9. Data flows (target)

### 9.1 Voice turn (working flow today + differences in target)
```
mikrofon → voice/listener.py (STT) → filtreler (dolgu, hitap, kural, onay) → lucy_presence (beden komutu)
 → veto_gate → anlama (mind/turn_control; hızlı iş core/understanding/turn) → jarvis.ask (core/brain.py)
   (fast_reflex 2026-11-20 silindi, ADR-048)
     ├ plan_turn: fast_lane | router ∥ bellek ön-getirme
     ├ mood tick + repair + emotion_sync
     ├ _build_context: persona + bellek + özetler + ★Activity + snapshot + bütçe
     └ sohbet şeridi (akış → cümle → Fish TTS) | araç şeridi (araç döngüsü → critic → kayıt)
 → irade etiketleri temizlenir (ham metin yalnız will.note_reply'a) → voice_gate/repeat_guard → speaker → avatar
   (lip-sync, jest)
 Kendiliğinden söz: initiative tick → urges.should_fire → zemin talebi → voice_gate → speaker
Hedef farklar: araç çağrıları ★Tool Runtime'dan (risk + kirlenme + yapısal sonuç + doğrulayıcı);
"ne yapıyorsun?" ★Activity kaydından cevaplanır.
```

### 9.2 Lucy's own activity — Vision scene: "sitting on the taskbar and watching YouTube in Opera" (target)
```
★Agenda tetiği (Eray odakta ve bölünemez, Lucy sıkılmış; ilgi alanında yeni video)
 → süzgeçler: G-SEC kapalı mı? izin profili (R1 izleme serbest) · modlar / sessiz saat · ses çakışması
   (Eray oyunda/görüşmede mi) · kaçak döngü sigortası (maliyet tavanı yok — Açık karar 4, vizyon §19A) · ekran yeri (açık karar)
 → ★Activity.request(watching, origin=self, goal, why)   [henüz "aday"]
 → ★Task Runner: Opera'yı aç/sekme (★Tool Runtime, ADR-014 mekanizması) → oynat
 → doğrulayıcı: SMTC/sayfa "oynuyor" der → Activity "watching" BAŞLAR (kanıt yoksa başlamaz)
 → ★Body Director: hedef pencere dikdörtgeni → çapa (görev çubuğu ya da pencere üst kenarı) → posture.request
   (ledge/taskbar sit) → yön: pencereye dön (sırt kullanıcıya) → bakış: video alanı
 → ★katalog: oturma döngüsü + additive bacak sallama + göz kırpma + baş takibi
 → algı: tools/video.py transkript / attention → izlerken tepki (voice_gate, bölünebilirlik)
 → Eray konuşursa: Activity.interruptible → video duraklat (doğrulanır) → kullanıcıya dön → sohbet → devam
 → bitiş: oynatma durdu (kanıt) → Activity biter → epizot kaydı ("ne izledim, ne düşündüm") → ilgi gücü güncellenir
   → paylaşmaya değerse "keşif" kuyruğu
```
This flow cannot be enabled live before G-SEC is closed (ADR-013).

### 9.3 Tool → verification → learning (target)
```
niyet → ★ToolSpec seçimi (provides + risk + izin profili + kirlenme)
 → onay gerekiyorsa (yalnız üç kırmızı çizgi): araç adı + etki söylenir; cevap anlama katmanında anlaşılır
   (ADR-043); belirsiz/zaman aşımı ret
 → yürütme (zaman aşımı, iptal) → ★ToolResult {ok|error|denied|timeout|unverified, kanıt}
 → ★doğrulayıcı: dünyayı gözle (sekme gerçekten kapandı mı? dosya var mı? video oynuyor mu?)
 → başarısızsa arıza teşhisi (tarayıcı yanıt veriyor mu, pencere erişilebilir mi, arayüz değişti mi,
   izin eksik mi, yöntem güvenilmez mi, başka yol var mı) → strateji değişikliği (aynı komut körlemesine değil)
 → deneyim kaydı (Task Runner adımı) → boşta yansıma → aday beceri → kontrollü doğrulama → terfi (L1)
```

### 9.4 Crash → recovery (target)
```
Çizici çöker → Shell sayfayı yeniden yükler → Core'dan duruş/duygu/etkinlik hidrasyonu; bellek ve görevler etkilenmez
Core çöker → başlatıcı yeniden başlatır → Activity + Task Runner kalıcı kayıtları okunur → checkpoint'ten devam
  (yan etkili adım yeniden yapılmadan önce doğrulayıcıyla dünya kontrol edilir)
Veri bozulması → geri yükleme provasıyla doğrulanmış son yedekten geri yükleme
```

### 9.5 Missing capability → acquisition → rollback (target)
```
görev başarısız: "bu iş için araç yok" → eksik yetenek kaydı (provides: x.y.z)
 → kayıtta aynı provides / benzer açıklama var mı? → varsa yeniden kullan
 → yoksa keşif: yerel envanter → CLI-Hub / MCP kaydı / PyPI → (yoksa) Lucy kendi aracını üretir (L4)
 → değerlendirme → STAGING (izole ortam, sandbox) → testler + altın görev
 → terfi isteği (Eray onayı; G-SEC kapalıysa durur) → EXTENSIONS'ta etkin, sürüm pinli
 → sorun çıkarsa: pin önceki sürüme → kayıt geçmişine yazılır
```
(Changed by ADR-046, 2026-11-20) Promotion of Lucy's own tool does not wait for Eray approval: with tests + automatic backup, it moves to EXTENSIONS. Code that modifies CORE awaits Eray's review on a separate branch (§10 item 18; details in step 6).

## 10. Invariant principles

Existing principles (since Phase 1):
1. **Every state has a single authority.** PostureMachine is the single writer of posture, `mood.py` of affect, `state_manager` of rule/mode. `core/activity` is the single writer of activity (2a); ★ Task Runner will be the single writer of tasks.
2. **Organs cannot access each other's internal code.** They communicate via EventBus and public API.
3. **Frontend makes no decisions.** It only renders backend commands.
4. **Every voice output goes through RepeatGuard.** Including streaming.
5. **New features are born off.** Behind a flag, opened by testing.
6. **In delayed callbacks, state is re-read at callback time.**
7. **Every piece of data has a single source.** Copies/aliases forbidden.
8. **Debounce is mandatory for physical events** (0.8 s).
9. **Duplicate files/imports forbidden.**
10. **Invalid input does not silently fall back to default.** Log and ignore.

New principles (2026-11-18):

11. **A command is not proof of success.** Execution and verification are separate; a tool response does not count as evidence of the outcome the user will see.
12. **Activity starts and ends only with evidence.** The avatar reflects actual activity; there is no fake busyness.
13. **The model is not identity.** Identity, personality, memory, tools, and state are model-independent.
14. **Capability ≠ permission.** Lucy's capability may be full; every call goes through the risk layer and permission profile.
    (Clarified by ADR-046, 2026-11-20) Permission = three red lines (item 26). Eray's request does not require security approval; the approval gate operates only on these lines. Risk layers drop to these lines in step 4.
15. **G-SEC — security gate (invariant).** Until security debt is closed, Lucy's autonomous activities and self-improvement mechanisms **cannot be enabled live**. Closing criteria — all four resolved and tested:
    (a) approval parser: refusal words reject, prompt states tool name and effect, timeout rejects; unit-tested + "yapma" (don't do it) tried live; (b) unapproved code execution off (`worker_agent → tool_synthesizer`, `run_multistep_plan` invisible console approval); (c) clipboard secret filter; (d) structured result verification (`ToolResult`), at least on tools entering approval and autonomy. Until these are closed, **Phase 7 and Phase 9 cannot be entered** (historical criterion; ADR-046 note below). Interpretation (for Eray to confirm): live steps of capability acquisition (external install, running staged code, extension promotion) are also covered. Out of scope: reflex initiative that does not call tools. Can continue: read-only analysis, design, safe preparation inside closed flag/test/sandbox. **Open contradiction:** `tool_synthesizer` is live today (ADR-013).
    **(Changed by ADR-046, 2026-11-20)** The closing criteria above (including "'yapma' (don't do it) tried live") are no longer an opening condition. Autonomous background work is off by default during coding and initial tests; it opens once two things are verified in live testing: Eray's request runs without approval (requires no security approval) and the three red lines work. This is the sole opening condition. (a)–(d) remain as existing protections in code; (b) is reinterpreted via the 2nd red line: Lucy's code runs unapproved only inside STAGING, a separate subprocess, or EXTENSIONS, never directly in CORE. Open contradiction resolved with `a3fdb79` (ADR-013 "Ölçüt durumu").
16. **External content is data, not a command.** Content read from web/screen/clipboard/file taints the task; in a tainted task, R1+ state-changing tools require approval (ADR-027). (ADR-046, 2026-11-20) This principle is the 3rd red line (external data quarantine); its mechanism is rewritten in step 4 (items 26–28).
17. **Secrets do not enter git.** Pre-commit scanning is the gate; GitHub does not count as a data backup.
18. **Code produced by Lucy does not enter CORE directly.** STAGING → test → approval → EXTENSIONS (or L4 worktree).
    (Changed by ADR-046, 2026-11-20) The principle is preserved, the approval step splits in two: Lucy's own extensions and agents pass to EXTENSIONS without approval after testing in STAGING or a separate subprocess + automatic backup; code that modifies CORE awaits Eray's review on a separate branch. *(Step 6, ADR-056, 2026-11-23: implemented in code in `core/gelistirme/` + `eklenti`/`cekirdek_onerisi`, unit-tested + 70-probe sandbox eval, NOT live-tested; behind G-SEC `autonomy.enabled()` OFF.)*
19. **Verified backup before data migration.** Restore drill before and after migration.
20. **Working stores are not merged/split without a reasoned ADR.**
21. **Perception is accepted with evidence.** Perceptions such as touch enter affect only after cross-verification with the evidence source (desktop shell); the frontend only suggests (ADR-033). Affect is never written without a reason; every effect's Turkish reason is recorded (ADR-031).
22. **Proportional security — maximum freedom (ADR-036).** Protection is added only against a concrete threat (T1–T5) and with its cost justified in writing; preference order is reversibility → background check → notification → approval → prohibition. In reversible local work Lucy is free; irreversible, outbound, purchases, and serious system changes require approval; R4 never autonomous. (Changed by ADR-046, 2026-11-20) The approval list is now the three red lines (item 26); Eray's request does not require security approval; outbound work requires approval only when on Eray's behalf. Threat model and preference order are preserved.
23. **Lucy works by understanding, not by keywords (ADR-043; Eray 2026-11-19, foundational building block).** Decisions depending on Eray's words are made via `core/understanding` (contextual, rich meaning). Patterns, word lists, and yes/no tags are not used. Doing a job requires evidence: quote from the utterance + independent critic. Regex remains only for formatting tasks. No action is taken on an ununderstood utterance.

Constitutional principles (2026-11-20, ADR-046; verbatim text Vision Appendix D):

24. **Will (irade).** Lucy is not a passive mirror. When what she wants is refused, depending on the strength of her desire, her affect, and her impressions of Eray, she bargains, argues, insists, or reluctantly brushes it off. Stance is chosen at the model layer; no counters are written. In real emergencies and at critical boundaries there is no playful stubbornness (Vision §8B).
25. **Universal capability, ban on single-case features.** No bots or rules are written for narrow scenarios. Senses, hands, and the open-ended task engine + skill memory are extended; the task engine is bounded only by a vicious-loop fuse (Vision §5A; fixed limits drop in step 5, ADR-041 note).
26. **Eray's request does not require security approval; approval is only on the three red lines** (Vision §17):
    1. disaster protection: irreversible system destruction, real money, and outbound work on Eray's behalf (email/message from Eray's account, posting on Eray's behalf, Eray's account settings). This line applies even when Eray himself asks for it; Lucy's own accounts and content are free;
    2. self-corruption protection: core stays safe (item 18);
    3. external data quarantine (items 16, 28).
    *(Step 4, ADR-054: mechanism in `core/redline/`, `red_line(...) -> Karar` with `serbest`/`onay`/`taslak`/`ertele`/`yapma`/`karantina`; line 3 quarantine is never a question to Eray. In code, unit-tested; not tried live.)*
27. **Autonomy by presence.** While Eray is at the computer (`present`), Lucy asks and if needed argues before starting her own big job or installation; this is shared-space etiquette, not security approval. While Eray is away (`away`), Lucy is free; on return she mentions what matters in natural flow, and security suspicions with evidence. Enabling live depends on G-SEC (item 15).
    *(Step 4, ADR-054: `core/mind/autonomy.py`, flag `ozerklik.enabled` default OFF (G-SEC); return report `core/presence/absence.py`. In code, unit-tested; not tried live.)*
28. **Source of authority.** An action's authority comes from Eray's request or from Lucy's own goal; not from read content (web, console, file, screen). The mechanism is written in step 4.
    *(Step 4, ADR-054: written as the provenance box `core/turn/provenance.py` with `Yetki`; replaces the boolean taint flag. In code, unit-tested; not tried live.)*
29. **Claude brain.** Sonnet 5.5 (`claude-sonnet-5-5`) for chat, `understand`, vision, and daily work; Opus 5.5 (`claude-opus-5-5`) for long research, complex plans, self-criticism, code and agent generation; DeepSeek backup only. Thinking is off in `understand` and voice chat: the reason is low latency, not cost. Quality is not cut, waste is cut; the model is not identity (item 13; Vision §19, §19A). Today the code still runs on DeepSeek; the switch is in step 2.
    *(2026-11-20, ADR-047: Claude brain ready in code, disabled with `llm.brain = "deepseek"`; once Eray gets the key, he measures and enables with `llm.brain: "claude"`. Not live-tested.)*

30. **(Step 4, ADR-054) Three red lines, one decision function, quarantine.** Every tool call passes `red_line(tool,
    args, yetki, ctx) -> Karar`; only `onay` asks Eray (question built from `Karar.ne/neden`, decision re-taken just
    before the tool); external content never becomes a question to Eray (`karantina`); no judge / timeout / low
    confidence -> the line is assumed (fail-closed). Autonomy by presence stays behind G-SEC (`ozerklik.enabled` OFF).

## 11. Known limits and open risks (summary)

- Security debt items were resolved in code (§4); (a) was rewritten with A1; none has been verified live. The `tool_synthesizer` open contradiction was resolved with `a3fdb79` (ADR-013 "Ölçüt durumu"). Opening G-SEC awaits Eray's two live verifications (§10 item 15; changed by ADR-046, 2026-11-20).
- Avatar and personal data have no backup; no remote code repo (Track B).
- Whether Opera GX allows CDP on the real profile is Unknown (Chromium 136+ restriction; ADR-014).
- Per-extension network blocking on Windows cannot be fully enforced (ADR-024).
- Mixed DPI behavior has not been tested.
- Open decision between Persona [KİMLİK KURALI] and the Vision's honesty principle (ADR "Açık kararlar").
- Full list of open decisions: `docs/ARCHITECTURE_DECISIONS.md`.
