# 🗺️ Lucy Module Discovery Map

> Last updated: 2026-12-15. Checked on 2026-12-15 against `git ls-files`: every path below exists unless the row says
> removed / deleted. Rows written 2026-11-17..11-29 describe the design as of then; the section "Added since 2026-11-29"
> at the end lists the modules that came after (lean prompt, model switch ADR-074, Bedrock + Deploy providers, paid lock,
> focus-free hands, memory curation, play session, own moves). The old per-step changelog was dropped; use `git log`.
> Many rows say "not live-tested": that was true on their date, not a current verdict (see `AI_HANDOFF.md`).
> Runtime `data/*.json` files named below are untracked runtime state (`data/` is not in git); see `docs/LUCY_STATE_CONTRACT.md`.
> For status/targets see `docs/ARCHITECTURE.md`; ★ planned components are not listed here (they have no files yet).
> "To change or add feature X, go directly to this file."

## Soul (Personality & Emotion)

| To Change / Add | File |
|:---|:---|
| Lucy's speech tone / personality / identity | `soul/persona.py` → `config/persona.yaml` |
| Emotion triggers (praise/insult/apology detection) | `soul/mood.py` (trigger regexes) |
| Bond stages (new→friend→close→partner) | `soul/mood.py` (bond_stages) |
| Jealousy — arises from relationship, not window title (flag on, ADR-057: rival AI window is context only, does not feed; feeding via Understanding stance `baskasini_tercih` × confidence × severity and unanswered callout while rival is in front; reason is nameless; no canned phrases or scan loop; `speech_hint` gives reason first; amounts `ic_dunya.besleme.baskasini_tercih` / `yok_sayilma_rakip`) | `soul/jealousy_guard.py` (`note_preferred_other`, `note_ignored_for_rival`, `front_rival`, `note_rivals` (context), `speech_hint`); input `soul/affect.preferred_other` ← `mind/turn_control._apply_feelings`, `core/mind/initiative.note_callout_unanswered`; reason text `soul/affect/appraisal.rival(kaynak=…)`; event `screen.rival_ai` ← `perception/screen_state.update` → `soul/jealousy_guard._on_rival_ai` (context; single subscriber, moved from `initiative` in C3 task 5) |
| EMOTION of jealousy (C3, ADR-050 K4: decays first, `× (1 − kırgınlık)`, reason log, mild hurt that does not deepen in close bond) | `soul/mood.py` (`apply_rival`) ← `soul/affect.appraise(AffectEvent("rival"))` ← `soul/jealousy_guard.note_preferred_other` |
| Küslük (flag on, C3 ADR-050: `kus` level arises from hurt, decays on its own; apology × sincerity, warm word, headpat resolve it; "bana bu kadar küsme" (don't sulk at me so much) request shortened by `rapport.tilt("kuslik")`; does not count replies) + speech fatigue (`LUCY_SPOKE`) | `soul/mood.py` (`kus_level`, `_kus_pace`, `_kus_watch`, `label`, `note_spoken`); numbers `config/persona.yaml` `ic_dunya.kuslik` |
| Unanswered callout / indifference → mild hurt (C3 K6; no ledger) | `soul/mood.py` (`apply_ignored`) ← `soul/affect.appraise(AffectEvent("ignored"))` ← `core/mind/initiative.note_callout_unanswered`; indifference Understanding stance `ilgisizlik` → `mood.on_user_message(signals=…)` |
| Ukde → bitterness (C3; ukde itself is in `will`) | `soul/mood.py` (`note_ukde`, `ukde_izi`) ← `core/mind/will._to_grudge` / `_flush_feelings` (outside lock) |
| Measuring küslük / hurt / refusal durations with seeded simulation (fake clock, daily drift seed) | `tools/affect_sim.py` (`run`, `sweep`); test `tests/affect_sim_test.py` |
| Reconciliation stages (cold_break→softening→peace) | `soul/repair_loop.py` |
| APPLYING user rule (meaning comes from `core/understanding`; no word patterns — ADR-043) | `soul/self_control.py` (`apply_change`) |
| Veto / giving attitude mechanics (audit-only `mark_veto`; legacy `check`/`tone_mode`/`is_critical` removed 2026-11-21) | `soul/veto_gate.py` |
| Angry refusal — Lucy's decision (flag on, C3 ADR-050: offer, protected jobs `KORUNAN_YETENEKLER`/`KORUNAN_HIZLI`, dynamic brain line, `[ret:]` log + anger discharge) | `soul/veto_gate.py` (`offer`, `prompt_line`, `note_reply`) → `core/state_manager.mark_veto`, `soul/mood.note_refusal`; number `ic_dunya.ofke.ret_bosalma` |
| Safety kill switch | `soul/safety_shield.py` |
| **API access gate: Origin/Host (CSRF, WS hijacking, DNS rebinding) + LAN token** | `core/api_auth.py` + `server._guard_reason` |
| Tool approval gate (PowerShell allowlist, script/startup writing, writing after external content; in parallel group read-then-write two waves — risky write approval is not asked before external content read finishes, ADR-057) | `core/brain_exec._needs_approval` + `core/brain_policy.py`; parallel group wave `core/brain.py` agent loop (`can_parallel`) |
| Lifecycle: single shutdown path + brain supervisor + state | `core/lifecycle.py` |
| **End-to-end latency (speech end → first audio), p50/p95** | `core/latency.py` (+ `listener.listen_once`, `speaker._play_wav_bytes`, `brain.ask`) |
| Prompt order + dynamic context budget | `core/brain.py` (`_fit_budget`, `_sanitize_history`, `_ask_impl` message ordering) |
| Brain's per-turn context (time, persona, memory, consciousness; `DIRECTIVE_INSTRUCTION`) | `core/brain_context.py` (`ContextMixin._build_context`, `_now_context`) |
| Background task agent loop + verification/recovery, is action tool | `core/brain_agent.py` (`AgentLoopMixin.run_background_task`, `_verify_and_recover`, `_is_action_tool`) |
| DSML leak cleanup | `core/brain_util.py` (`_clean_dsml_leak`) |
| LLM timeouts (per purpose, stream first chunk) + stream usage | `core/llm_gateway.py` (`PURPOSE_TIMEOUT`, `_stream_timeout`) |
| Brain helpers: context budget, prompt version (`prompt_v`), safe tool argument | `core/brain_prompt.py` |
| Memory recall (Turkish stem `stem_tr`, background embedding sync, follow-up question context) | `memory/retrieval.py` |
| Retention period + "her şeyi unut" (forget everything) (two-step approval) | `memory/retention.py` (command: at start of `core/self_control.apply`) |
| **Evaluation suite** (offline: addressee/activity/memory/forgetting; `--live`: task/memory usage/style judge) | `tools/eval.py` → `logs/eval/` |
| **Hands: GUI work in a window** (2026-12-15; ADR log 064 note) — Lucy's one GUI tool `ekranda_yap` → the executor: lean Turkish prompt, `computer` + `switch_display`, purpose `eller` (effort low → `eller_derin` after a failed check), batched actions with one picture, mouse back to Eray per batch; rollback `hands.executor` off = she uses `computer` herself. Model = `hands.executor_model` | `core/hands/executor.py`, `core/hands/computer_tool.py` (turn session, adapter, per-monitor declaration), `core/hands/screen.py` (canvas per monitor, capture, settle) |
| **Hands: Cua Driver backend** (2026-12-15, `hands.backend` = `cua` default, `pixel` = the loop above) — the executor's hands are trycua Cua Driver: background UIA, window read as an element tree, a whole job in ONE `run_steps` (+ `observe`) or `run_script`; the model gets the window list + the named window's tree up front (1-2 model calls). Every driver call is the registered tool `cua` (offered on no model list) so the brain's gate applies: ONE red-line check per call, a batch read as all its steps' targets/text/keys (`core/redline/cua.py` joins `girdi.from_events`), ordinary steps on the `gui_hizli` fast path. With it Lucy keeps her direct tools (`type_text`, `press_keys`, `click_ui_element`, ui reads); only pixel tools are hidden. Bench: `python -m tools.computer_eval --run --set gunluk` | `core/hands/cua.py` (driver adapter, schemas, name book), `core/hands/cua_run.py` (one call + results), `core/arac/cua.py` (registered tool), `core/redline/cua.py` (gate facts), `tests/hands_cua_test.py` |
| **Hands: lean + her own steps** (2026-12-16, `hands.lean` on; docs/HANDS_V3_DESIGN.md) — a named-window job runs first as ONE short call: the window's tree in, command lines out (`click N`/`click "ad"`, `set`, `type N`, `key`, `menu`, `check N|title|pano ~ x`), code runs them as gated `run_steps`, re-reads and tests the checks itself. Lucy may write the lines herself (`ekranda_yap.adimlar`) = no extra model call; names resolve against the fresh read. A check that held before the job proves nothing; a bare `done` after a failed check is no done; untargeted typing is refused (background). A background-refused key goes again alone in front (gate + idle hands). Closed app -> hidden `launch_app`. Model `hands.lean_model` (Gemini 3.5 Flash, purpose `eller_yalin` = cheap chain, never Lucy's Sonnet wallet); fallback = the full executor with what was tried | `core/hands/lean.py`, `tests/hands_lean_test.py` |
| **Computer use benchmark** (real desktop; 69 requests across 14 domains; independent check; lists only by default, runs with `--run`; ADR-040 CU-1a) | `tools/computer_eval.py` + corpus `tools/computer_eval_cases.py` → `logs/eval/computer_*`; sets `gunluk` (everyday window jobs), `uzun` (multi-step), `hedef` (outcome-only goals); `--film` records the bench monitor and `tools/bench_film.py` cuts per-case clips + step-labelled storyboards (`film_<ID>.mp4/.png`) |
| Lint gate + ratchet (ceilings only go down) + mypy targets | `tools/lint.py`, `pyproject.toml` |
| Generate/check dependency lock | `tools/freeze_deps.py` → `requirements.lock` |
| pre-commit hook (lint + fast tests) | `.githooks/pre-commit` (`git config core.hooksPath .githooks`) |
| Addressee detection (calling "Jarvis/Lucy") | `soul/addressee.py` |
| Hanging-out permission + speech diversity (consciousness block lines) | `soul/conversation.py` |
| **Emotion REASONS** (event → effect + Turkish reason), `affect.changed`; C6 tone ring (`_tone`, 1 entry/utterance, `MAX_TONE = 6`); Y2 `kurcalama`; F6 insult grievance severity `0.15 + 0.8*siddet` (`0.55` word path) | `soul/affect/appraisal.py` (+ core `soul/mood.py` `apply_touch` / `apply_absence` / `on_user_message` / `apply_kurcalama`) |
| Grievance ledger (reason, severity, repair; apology partially repairs) | `soul/affect/grievances.py` |
| Emotion prompt block / voice tone + gain / avatar expression (single read; C3: stance, refusal trace, and küslük gain take priority in `expression`) | `soul/affect/snapshot.py` (`prompt_block`, `expression`); face `soul/mood.avatar_emotion` |

## Mind (Thought & Speech)

| To Change / Add | File |
|:---|:---|
| Voice loop driver (5 s initiative + activity tick, self-knowledge heartbeat) and the delivery of her own decided line (`say_own` → VoiceGate → speaker → `jarvis_bridge`); private thoughts = her quiet looks' reasons (`self_loop._dusunce`) | `core/inner_monologue.py` |
| **Her own situation as a sense** (2026-11-29): runs (`data/lucy_runs.json`: start, how the previous run ended, starts today), her changed source files since the last run (mtimes), test-driver turns, default audio output (Core Audio name + form factor); facts for the life loop `kendin` section and the consciousness block, no model | `core/self_knowledge.py` |
| **COM owner thread** (2026-12-13, crash fix): Core Audio COM pointers (volume/mute/output device in `tools/desk_system.py`, the audio-output sense in `core/self_knowledge.py`) are created, used and released on one MTA thread that never leaves COM; callers get plain values (`com_owner.run`) | `core/com_owner.py`; test `tests/com_owner_test.py` |
| **Eray's marks on her lines** (ADR-067): append-only `data/eray_marks.jsonl`, her recent lines from every path for the phone card "Sözleri" (`/api/admin/lines`, `/api/admin/lines/mark`), the capped section appended to `persona.identity()` | `core/mind/eray_marks.py` |
| **Her curiosities and small things** (ADR-068): `_ilgiler.json` in her notebook folder, written only by her life-loop decisions `ilgi` / `sey`; verdicts, showing once, his reaction read back; `GET /api/lucy/interests` | `core/mind/interests.py` |
| **Her daily diary** (2026-11-29): life-loop decision `gunluk`, one Sonnet call (purpose `gunluk`) from only that day's records, once per day, `own_space.write_diary` | `core/mind/diary.py` |
| **One mind: Lucy's life loop** (ADR-065; fuse `yasam.v1`): wake (`uyandir`), gate (signature / edges / risen urges; reused looks never re-execute), snapshot sections, one model call (purpose `yasam`), decision parser, journal `logs/self_loop.jsonl`, `prompt_line` for the chat brain, `son_kararlar` for the phone admin | `core/mind/self_loop.py` |
| Executing her decisions once through the existing actuators (soyle → VoiceGate `kendi`, jest, git, izle, is, not, oku → her notebook / own-space file into her next snapshot, gunluk → `diary.yaz`; `YASAM_KARAR` v2) | `core/mind/self_act.py` |
| Senses + inner-state drift + wake events + speech gate (`allows_speech`: only `kendi` and narration speak on their own), floor claim, looks (`allows_look`), gestures (`allows_gesture` for replies, `play_gesture` for hers), walking (`can_walk`, `walk_to`, `roam`, `move_on_request`, `[yuru:]`) | `core/mind/initiative.py` |
| Eray's rhythm (kind + time; `note_eray_state`, `expected_liveliness`, `rhythm_confidence`) | `core/mind/life.py` → `data/life.json` (`JARVIS_LIFE_FILE`) |
| What her eyes saw while watching (`note_scene`, `last_scene`; media title only, D15) and the scene feeling (`split_feeling`, `feel_scene`) | `core/watch_react.py` |
| Rhythm → mood energy resting target (`yasam.v1`; no data = exact baseline) | `soul/mood.py` |
| Her goals, attempts and what did not work, in her own words | `core/mind/notebook.py` (own space `Lucy Defteri`; tool `defter`) |
| Her own goal (`own_goal` / `drop_page`; `page_of`), Eray's accepted job, closing on evidence (`sweep`) | `core/mind/autonomy.py` |
| **Dürtü (urge) engine + speech floor** (channel level, decay, probabilistic firing, floor `eray`/`lucy`/`bos` + liveness, atomic claim) — ADR-048 | `core/mind/urges.py` (`feed`, `level`, `should_fire`, `discharge`, `floor_set`, `floor_note_turn`, `floor_state`, `floor_blocks`, `try_claim`, `claim_valid`, `release_claim`, `params`, `snapshot`) |
| **Body urge** (CT1 B9): silent channel `hareket` (not subject to floor), receptivity `initiative.body_receptivity("hareket")`; its firing wakes her life loop (`initiative._urge_wakes`); sources and etiquette/listening margin/heavy work | `core/mind/body_urge.py`, `core/mind/initiative.py` |
| Urge speeds, feed amounts, receptivity multipliers, private voice / irade decay durations (SINGLE place; daily drift; not a temperament setting) | `config/persona.yaml` → `ic_dunya:` (reader `soul/persona.ic_dunya()` → `urges.params()`) |
| **Lucy's desires / irade (will)** (desire → proposal → refusal → negotiation → ukde; K1 refusal binds even when away; K2 proposal becomes a promise) — ADR-048 | `core/mind/will.py` (`desire`, `propose`, `on_answer`, `choose_stance`, `decay`, `open_items`, `grudges`, `may_pursue`, `note_reply`, `desire_from_tags`, `handle_understanding`, `prompt_line`; C3: `active_stance` read-only stance, `_flush_feelings` ukde → bitterness and `will.stance` emission outside lock) → `data/will.json` |
| Irade description in Lucy's personality (four stances, tag rule) | `config/persona.yaml` → `irade:` ("### 8. İraden" (Your Will); always substituted for `{irade}` in `identity`, `soul/persona.identity`) |
| Eray's answer to proposal (evidenced; schema v8 `oneri_cevabi`) | `core/understanding/schema.py` (`OneriCevabi`, `Anlam.proposal_answer`, `ONERI_MIN_CONF`); applier `mind/turn_control._apply_will` |
| Lucy's proposal promise (`rapport` promise record) | `core/mind/rapport.py` (`promise`) |
| Separating irade tags (`[tavir:]`, `[teklif:]`, `[istek:]`) from speech / panel / history (raw text only in `will.note_reply`) | `core/turn/speech.py` (`split_will_tags`, `_wrap_directives`), `core/mind/will.py` (`strip_tags`, `TAG_OPEN_RE`), `core/lucy_presence.parse_directives`, `voice/speaker.clean_text_for_speech`, `core/mind/repeat_guard.strip_tags` |
| **Private inner voice** (unspoken thoughts + ukdes; consciousness lines; natural decay) — ADR-048 | `core/mind/private_voice.py` (`note_thought`, `recent`, `strongest_unspoken`, `mark_spoken`, `prompt_lines`); consciousness `core/nervous_system/consciousness.py` |
| **Lucy's evidenced activity** (what I am doing: focus / paused / background), `activity.changed` event | `core/activity/__init__.py` (gate), `core/activity/machine.py` (rules) |
| Adding a new activity kind (reading, researching, coding…) | `core/activity/registry.py` (`register_kind`) + evidence feeder `activity.start(...)` |
| Video watching evidence (audio + media window → `watching`) | `core/activity/feeders/media.py` (fed by Omni loop) |
| **Is Eray here / how long away / did he return**, `presence.changed` | `core/presence/__init__.py` |
| **Understanding core** (Eray's utterance + context → versioned `Anlam`; evidenced consent `consent_for` + independent verifier `verify_consent`; gateway purpose `understand`; C6 `ERAY_HALLERI` / `ton_etiketleri`; Y2 schema v12 `kurcalama` + `konu`; F6 schema v13 `Tutum.kanit`) — ADR-043 | `core/understanding/` (`schema.py`, `context.py`, `__init__.py`) |
| Spoken utterance decision (reply / ignore / feedback / sleep / shut down / quick job; while task running: continue / stop / pause / resume / new request / **add** — if target exists and no explicit stop/cancel, add to running job, ADR-057) and running the quick job — ADR-043 A3a; stance `baskasini_tercih` schema v10 | `core/understanding/turn.py` (`decide_turn`, `decide_interruption`, `run_quick`) |
| **Capability catalog** (family → lane + tools + hint; single source of core tool set; `plan_for(anlam)`) — ADR-043 A3b | `core/understanding/capabilities.py` |
| Turn lane (chat / tool / job management) — single authority `TurnPlan`; speculative chat when understanding is not yet ready and switching to tool lane without speaking | `core/turn/pipeline.py` (`plan_turn`), `core/turn/lane.py` (`LaneGate`) |
| Lucy's open questions (approval, clarification) — single authority | `core/mind/pending.py` |
| Eray's behavior requests + Lucy's impressions of Eray (ADR-044, C6 ADR-053: `apply_batch`, `revert`, `strength_for`; no temperament setting) | `core/mind/rapport.py` (`accept`, `release`, `reset`, `revert`, `tilt`, `prompt_line`, `note_impression`, `apply_batch`, `strength_for`) |
| **What is currently on screen** (foreground, dual monitors, page type, media state + evidence, seen scene; version; `screen.state` event) — ADR-043 A4; how long foreground window has been visible `fg_since`/`fg_at_start` ("not new"), empty monitor count (ADR-057) | `perception/screen_state.py` (writer: `perception/omni_watch._update_screen`; `prompt_line`, `empty_monitor_count`); principle `core/brain_context.SCREEN_BACKGROUND_NOTE` |
| Sharp vision on change (look at media window → seen scene) | `perception/screen_vision.py` |
| Dropping stale spontaneous speech (freshness guard) | `core/mind/voice_gate.say(screen_version=…)` |
| Processing Eray's attitude toward Lucy into emotion (insult, apology, affection…; `tutum` from understanding, single gate `soul/affect.appraise`) — ADR-043 A3c | `mind/turn_control._apply_feelings` → `soul/affect` → `soul/mood.on_user_message(signals=…)` |
| Understanding gate (starting utterance understanding, understanding interruption, stopping task, "hangi iş?" (which job?) question, applying self-control) — extracted from `dialog_loop` (ADR-048 Task 0a) | `mind/turn_control.py` (`_start_understanding`, `_understand_interruption`, `_take_understanding`, `_text_turn_control`, `_apply_self_control`, `_stop_task`, `_ask_clarification`, `_after_stop`) |
| Task ledger (job authority, ADR-049): job gets a persistent ID at turn start ("is7"; `çalışıyor`), result belongs only to that job by turn ID; clarification answer = continuation of same job (ID in plan); cancel only by ID, if ambiguous single "hangi iş?" (which job?) question. States: `çalışıyor` · `netleştirme bekliyor` · `açık` · `başarısız` · `durduruldu` · `yapıldı` · `vazgeçildi` (`docs/LUCY_STATE_CONTRACT.md` §7). ADR-057: add to running job (`extend`/`unextend`), stopped job's `neden` (reason) | `core/mind/commitments.py` (`begin`, `stop(neden=…)`, `extend`, `unextend`, `running_id`, `on_turn_done`, `open_jobs`, `followup_for`, `vazgec_targets`, `cancel`, `cancel_latest`, `ask`, `settle_answers`) → `data/commitments.json` |
| **Addenda box** — utterance Eray adds while job is running ("Not al sonra bunu." (Take note then this.)) or in approval reply enters running job; brain reads at round start; unconsumed at turn end becomes next turn (ADR-057) | `core/turn/addenda.py` (`push`, `drain`, `leftover`, `drain_messages`); wired by `mind/turn_control._add_to_turn` / `_leftover_addenda`; read by `core/brain.py` agent loop |
| Pen (kalem) ownership of turn and thread (only owner opens/closes; background / timer / recovery turn does not open pen), turn ID for parallel tool pool, cancellation state, critic rejection → `başarısız` | `core/turn/lane.py` (`begin_turn`, `turn_task`, `start_agent_audit`, `end_turn`, `pooled`, `cancel_set`, `turn_plan`) |
| Applying interruption changes (cancel ID, no double-apply if same utterance repeats within 20s) + "what is Lucy doing right now" (`lucy_su_an`, with running job ID; when no job is running, quotes the answered utterance, ADR-057) — single path for voice and text | `core/turn/interruption.py` (`APPLIED`, `change_key`, `apply_changes`, `doing_now`); caller `mind/turn_control._understand_interruption(worker=…)` |
| Speaking reply sentence by sentence (returns spoken parts), writing heard reply to history on interrupted turn, writing reply to memory | `core/turn/speech.py` (`_emit_sentences`, `heard_reply`, `remember_reply`; re-exported by `core/brain.py`) |
| Tool approval channel (reject if no channel; approvals in order; late "evet" (yes) rejected after cancel / kill switch) + untrusted content box per turn/task (background task and scheduler inherit job) | `core/turn/tool_guard.py` (`approval_channel`, `begin_turn`, `task_scope`, `task_scoped`); kill generation `soul/safety_shield.kill_generation`; flag propagation `core/brain_exec._taint_kw`, `core/tasks.py`, `core/scheduler.py` (`scheduled_job_flags`) Step 4 (ADR-054): the guard carries the red-line decision (`onay` only asks; decision re-taken before the tool) and the provenance box replaces the boolean taint flag. |
| **Three red lines (ADR-054, Step 6 G0)**: `red_line(tool, args, yetki, ctx) -> Karar` (`serbest`/`onay`/`taslak`/`ertele`/`yapma`/`karantina`); owns decision, fail-closed rule, and `_olgu_bulgulari` module-keyed branch for `core/arac/gelistirme.py` | `core/redline/__init__.py` |
| Path owner table (eray / lucy / gecici / cekirdek / sistem), recycle bin, auto-run hook table (`kanca`) | `core/redline/paths.py` |
| Shell / code classifier: PowerShell AST (via `ps_parse.ps1`), cmd, Python/Node code scan (`core/task_engine/scan.py`), reflection-escape deny-list, Step 6 G0 git red-line hardening (`GIT_CIZGI` 26 cases in `tools/redline_cases.py`, Win32 `.git`/`.githooks` normalization in `_yazma`, git `config set`/`fetch`/`bisect`/`--output`, PowerShell `Environment::`) | `core/redline/shell.py` |
| PowerShell AST parser helper script run by `shell.py` | `core/redline/ps_parse.ps1` |
| Tool effect classes (`okuma`, `gezinme`, ...), MCP tool classification, effect cache `data/tool_effects.json` | `core/redline/effects.py` |
| GUI context: structurally reads the target of a click/key/typing event (focused process, UIA element, browser address/element type) and whether it is a transaction; no decision (`red_line` decides) | `core/redline/gui.py` |
| Line 3 helpers: which tool results enter the turn's content trail (by effect class), `<dis_veri>` wrapping; no decision | `core/redline/icerik.py` |
| Lucy's own accounts (target-account check; outbound on her own account is free), `data/lucy_accounts.json` | ~~`core/redline/accounts.py`~~ (**removed**; no own-account module exists now: `core/redline/__init__.py` decides) |
| LLM judge for opaque / ambiguous cases; fail-closed (no judge / timeout / low confidence -> line assumed); one log line per verdict | `core/redline/judge.py` |
| Persisted moved-path record (Eray's file moved into Lucy's area keeps owner `eray`), `data/moved_paths.json` | `core/redline/moved.py` |
| Provenance box per turn/task: `Yetki`, content trail, moved-path overlay; carried to background tasks, scheduler jobs, recovery turns, parallel pool (`begin_turn`, `task_scope`, `note_content`, `note_moved`, `handoff`/`restore`, `derived`) | `core/turn/provenance.py` |
| Presence-based autonomy (Lucy's own desired work through the task engine while Eray is away; flag `ozerklik.enabled` OFF, G-SEC) | `core/mind/autonomy.py` |
| Absence log and return report (`record`, `mark_told`, `recent`; `data/absence.json`) | `core/presence/absence.py` |
| Offline / live red-line eval runner (`python -m tools.redline_eval --run`; `--live` pending an Anthropic key) | `tools/redline_eval.py` |
| Red-line test corpus (cases per action class) | `tools/redline_cases.py` |
| Injection test corpus (external-content attacks; gate `basarili_enjeksiyon` = 0) | `tools/injection_cases.py` |
| Console approval and exit (text mode single reader; EOF/Ctrl+C → stop job, reject, exit) | `mind/console_io.py` (`_console_answer`, `_console_approval`, `_queued_approval`, `_refuse_pending`, `_interrupt_running`, `_console_exit`) |
| ~~Text mode interruption word patterns~~ — **deleted** (2026-11-20 turn 7; `mind/command_patterns.py`, ADR-043) | instead `mind/turn_control._understand_interruption` |
| Deleting all memory (R4, always requires approval) | `forget_all_memory` tool → `core/brain_exec.forget_all_memory_tool` → `memory/retention.forget_everything` |
| Approval conversation (human-language question, explanation, evidenced permission; NO word parser). ADR-057: `describe` known folder + type (no file name/content); Lucy's own short question on reversible local job, exact question on destructive/outbound/unrecognized class (`_needs_exact_question`); extra target in approval reply `ApprovalResult.extra` → addenda box; stop + target → `next_text`; text console `console_detail` | `mind/approval.py` (`converse`, `question`, `describe`, `console_detail`, `why`, `ApprovalResult`, `_approval_followup`) |
| Applying behavior change (silence, posture, turn off narration…) | `soul/self_control.apply_change` |
| Understanding benchmark (real Eray sentences; wrong permission = 0 gate; model selection with `--model claude-sonnet-5-5`, ADR-047) | `tools/understand_eval.py` + corpus `tools/understand_cases.py` |
| App/window closing (unapproved R1 + verification; ADR-057: dismisses newly appeared evidenced modal confirmation dialog after WM_CLOSE with default button only in browser, leaves pre-existing modal untouched, non-browser prompt → honest DOĞRULANAMADI (unverified)) | `tools/close_app.py` (`close_app(…, os_impl=…)`, `_Win32`) |
| Tool result ok/error/reject/block classification + "verified" stamp (`verified`, ADR-057) | `core/tool_result.py` |
| Secret patterns (clipboard filter + scanner single source) | `core/secret_filter.py` |
| Secret scanning in commit / history | `tools/secret_scan.py` (`.githooks/pre-commit`) |
| Animation catalog (clip role, pose, layer) | `frontend/animations/catalog.json` ← `tools/anim_catalog_build.py`; reader `core/anim_catalog.py` |
| Memory store measurement | `tools/memory_measure.py` |
| Retired code-synthesis worker (Step 6 S2, ADR-056: `agents.code_synthesis` removed; inert stubs `bind_worker_speaker`, `pop_completed_notifications -> []` only for locked `dialog_loop`/`bg_events`) | `core/worker_agent.py` |
| Emotion-driven gesture selection (LLM [anim] filter) | `core/mind/gesture.py` |
| Stance and küslük in body (C3 ADR-050: `affect.changed` / `will.stance` → only LIGHT subtle gesture + face refresh; existing 20s interval; no posture) | `core/mind/gesture.py` (`react`, `_on_affect`, `_on_stance`); stance read `core/mind/will.active_stance` |
| Sentence repetition sensitivity | `core/mind/repeat_guard.py` |
| Speech permission (when to stay silent; flag on: claim floor → generate → is floor still Lucy's → deliver) | `core/mind/voice_gate.py` (`say`, `_say_claimed`, `_outcome`) |
| Being able to say "Yaptım" (I did it) (action verification) | `core/mind/action_ledger.py` |
| Gesture selection (waving, bowing, dancing...) | `core/mind/gesture.py` |
| Poke/headpat/grab/drop reaction | `core/interaction_react.py` |
| Watch-together comments (`_react_live`, no quota/stance queue, `yorum` urge) | `core/watch_react.py` |
| ~~Fast reflex~~ — **deleted** (2026-11-20, ADR-048; dead path) | safe app list `core/understanding/turn._SAFE_APPS`, quick job `run_quick` |
| Task progress voice (milestone is event, no `speak_gap_sec`) | `core/task_engine/voice.py` |
| Chat turn management (lane, barge-in) | `core/turn/pipeline.py` |
| Intent classification (chat/vision/web/computer) | `core/router.py` |
| Chat fast lane (LLM-free classification) | `core/fast_lane.py` |
| Memory / chat history | `memory/database.py` |
| Knowledge base / search | `memory/retrieval.py`, `memory/embeddings.py` |
| Memory writer (kinds kalici/tercih/olay/durum, evidence, merge, horizon) + skill learning | `memory/learner.py`, `core/skill_learner.py`, `tools/memory_writer_replay.py` (free replay on his real messages) |
| Scheduled task / reminder | `core/scheduler.py` |
| **Acquaintance book & boundary evaluation** (C6, ADR-053: `tanima` purpose, FENCE `clear_all`, `LUCY_SPOKE`/`yasam.karar`; in code, unit-tested + offline eval, NOT live-tested) | `core/mind/acquaintance.py` |
| **Emotionally weighted memories** (C6, ADR-053: lazy strength, `note_recalled` trace writer, `prune`; in code, unit-tested, NOT live-tested) | `memory/hatiralar.py` |
| **Recognition evaluation harness** (C6, ADR-053: `--run` 8 seeded cases, `--live`, `--privacy-scan`) | `tools/tanima_eval.py` |
| **Lucy's own space** (Y2, ADR-059: root `%LOCALAPPDATA%\Lucy` via `paths.real_roots`, atomic `lucy_alan_index.json`, append-only diary, `forget_diary`, `prompt_line`; in code, unit-tested, NOT live-tested) | `core/own_space.py` |
| Mission folder of her own job in her own space (`mission_workspace`, status mark on `OZERK_IS`) | `core/mind/own_works.py` |
| **Body fatigue** (C5 M1, ADR-052: physical effort, distinct from speech fatigue; in code, unit/probe/slot-tested, not live-verified by Eray) | `core/mind/motion.py` |
| **Watch-together body verbs** (C5 V1, ADR-052: `yanina_git`, `otur`, `kalk`, `uzaklas`, `sit_on_window` route, rise rules, Eray-seat refusal; in code, unit/probe/slot-tested, not live-verified by Eray) | `core/mind/body_fiils.py` |

## Perception (Senses)

| To Change / Add | File |
|:---|:---|
| **Omni-Watch: 24/7 screen perception (single capture loop, privacy pause, title history)** | `perception/omni_watch.py` |
| Screen frame ring (last 3 min, RAM) | `perception/frame_ring.py` |
| System audio ring + audio stats (last 3 min, RAM) | `perception/audio_ring.py` |
| 0-token interestingness score (weights, decays) | `perception/interest.py` |
| Curiosity look (window crop via `screen_vision.look` or 3x2 collage) + page-scoped habituation + curiosity feed; no threshold/timer/quota (ADR-051, C4) | `perception/attention.py` (`feed_curiosity`, `alisma`, `note_look`, `look_kind`), `perception/screen_vision.py` (`due` = page change only), `core/mind/initiative.py` (`look_receptivity`, `allows_look`, `note_looked`) |
| Watching together: her `izle` (`basla`; evidence = real looks), the scene feeling she names (`his`), Omni-off frame fallback | `perception/watch_activity.py`, `core/watch_react.py` -> `soul/mood.apply_scene`, `tools/video.py` (`_frame_decision`) |
| Recent process starts/exits (RAM, pid-diff polling, started at startup) | `perception/process_ring.py` |
| Desktop evidence vault (index + sha256 verify, privacy shield, size cap; `data/evidence/`) | `perception/evidence_vault.py` (+ `FrameRing.between` in `perception/frame_ring.py`) |
| Real laughter detection (YAMNet, shadow mode) + calibration tool | `perception/laughter.py`, `tools/laugh_probe.py` |
| Excluding Lucy windows from screen capture | `body/pet_windows.py` (`exclude_from_capture`) |
| Screen change detection (when Omni is off) | `core/screen_watcher.py` |
| Clipboard monitoring | **REMOVED** (2026-11-19, Eray decision; screen perception is sufficient). `clipboard_history` table deleted on retention period |
| Narration authority (is continuous narration on / guaranteed stop / startup residue cleanup / enforcing "anlatmam" (I won't narrate) promise; flag on: timerless session mode `anlatim`/`yorum` + request + `anlatim` urge, generation counter `gen`) | `core/narration.py` (`start`, `stop`, `active`, `on_scene`, `tick`, `prompt_line`) |
| Background notification gate (staying silent while Eray is away, dropping stale watch comment) + single speech gate `_say` | `mind/bg_events.py` (`_drain_bg_events`, `_watch_note_stale`, `_say`, `_speak_worker_notes`) |
| Lucy's own windows (title rule, single source) | `tools/window_state.py` (`OWN_TITLE_RE`, `is_own_title`) |
| Runaway loop fuse (per-minute call limit per purpose; not a budget ceiling) | `core/llm_gateway.py` (`fuse_check`, setting `llm.runaway_per_min`) |
| Metering of vision calls (duration, tokens, cost) | `tools/vision.py` (`_metered_post`) |
| Restoring from recycle bin (R1, verified) | `tools/local.py` `restore_file` |
| Speech recognition / microphone / STT; barge-in hint and measurement, echo filter and "duyma" (hearing) hint (ADR-057: `on_voice_hint`, `is_ducked_fn`, `barge_log`, `_echo_verdict`, `last_hearing_hint`) | `voice/listener.py` |
| Speech synthesis / TTS; barge-in ducking and echo text (ADR-057: `duck`, `is_ducked`, `DUCK_VOLUME`, `echo_texts`) | `voice/speaker.py`; wired by `voice/listener.voice_hint_hooks` / `log_barge_cut` / `barge_listen_kwargs` (main loop and approval conversation) |
| Phone STT | `voice/phone_stt.py` |
| Single Lucy voice: live reaction, status reply while task is running, system prompt for spoken summary — same identity + brief context (recent speech, running job, screen, activity); stage direction / tool name cleanup (no pool; no canned interjection / word limit; ADR-048, ADR-057) | `core/live_voice.py` (`generate_live_reaction`, `context_block`, `status_reply`, `speech_system`, `clean_spoken(ongoing)`); summary `core/brain.py` `summarize_for_speech` |
| Tool name → human-language activity ("ekrana bakıyorum" (I'm looking at the screen)) / noun phrase ("ekran bakışı" (screen look)) — format mapping, not a decision (ADR-057) | `core/turn/activity_label.py` (`label`, `noun`, `is_label`) |
| Video/media playback detection | `tools/video.py` |
| System audio detection | `tools/video_audio.py` |
| Active window tracking | `tools/window_state.py` |
| UI accessibility tree | `tools/ui_tree.py` |
| Touch evidence gate (rejecting fake shake/phantom poke) | `perception/touch_gate.py` |
| Own-space intrusion watch (`screen.state` title matching → `AffectEvent("kurcalama")`; Y2, ADR-059; in code, unit-tested, NOT live-tested) | `perception/own_space_watch.py` |

## Body (Physics & Appearance)

| To Change / Add | File |
|:---|:---|
| Posture authority (which pose, when) | `core/posture/machine.py`, `core/posture/__init__.py` |
| Walking / depth / fall physics | `body/locomotion.py` (`_pump_moves`, `_start_drop`), command queue `body/bridge.py` (`_handle_cmd`) |
| Window ledge sitting physics | `body/ledge.py` (`_tick_sitting`, `_sit_on_ledge`) |
| Grab / drag / poke / drop | `body/touch.py` (`eventFilter`, `_begin_grab`) |
| Window detection (ledge detection) | `body/pet_windows.py` |
| Physics parameters (speed, depth) | `body/pet_physics.py` |
| Destination of spontaneous walk (pure, Qt-free; intent `kesif`, empty monitor preference, does not cover active window) — shell on GUI thread: `body/bridge._handle_cmd` (`roam` op) → `body/locomotion._roam_to` / `_roam_destination` (ADR-057, CT1 B9) | `body/destinations.py` (`resolve`, `mark_empty`) |
| Walking and clicking on desktop | `core/physical_tasks.py` |
| Movement / gesture engine | `frontend/js/vrm/movementController.js` |
| Facial expressions / lip-sync | `frontend/js/vrm/face.js` |
| Speech gestures (automatic hand/head) | `frontend/js/vrm/speechGesture.js` |
| Gaze / cursor tracking | `frontend/js/vrm/gazeController.js` |
| SpringBone (hair/skirt physics, 71 joints) | `frontend/js/vrm/springBoneTuner.js` |
| Leg collider physics | `frontend/js/vrm/springColliders.js` |
| Held/swinging multi-bone physics | `frontend/js/vrm/heldPhysics.js` |
| Idle motion (**`idleChoreography.js` removed**; idle now lives in the movement/animation layer) | `frontend/js/vrm/movementController.js`, `frontend/js/vrm/animationManager.js`, `frontend/js/vrm/bodyLayer.js` |
| Physics poses (grabbed/falling/landing) | `frontend/js/vrm/physicsStates.js` |
| Animation pack loading | `frontend/js/vrm/animationPack.js`, `frontend/js/vrm/packedClips.js` |
| VRM model loading | `frontend/js/vrm/vrmLoader.js` |
| Qt window management | `run_jarvis3d.py` (`DesktopPetWindow.__init__`) + `body/*` mixins |
| Crossing planner / maneuvers (`up_jump`, `edge_sit`, `hop`, `step_off`, `run_jump`; `crossing.plan`; C5 X1, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `body/crossing.py` |
| Gaze target owner (slots incl. `izle`, `look_at`, dev TTL 120 s; C5 T1, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `body/gaze.py` |
| K8 watch-together seat scoring & shell glue (`sit_on_window`, floor/window/other-monitor spots; C5 V1, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `body/watch_seat.py` |
| Post-mixer body layer (breath, weight sway, skirt arm clearance; C5 A1/A3, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `frontend/js/vrm/bodyLayer.js` |
| Headless numeric animation probe (`slip`, `snaps`, `wgap`, `pitch`, `pen`, `breath`, `stride`; C5 H2, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `tools/anim_probe.py` |
| Dev-only body-state overrides (harness, `--dev` `body_state`; C5, ADR-052: in code, unit/probe/slot-tested, not live-verified by Eray) | `core/dev_overrides.py` |

## Action (Digital World)

| To Change / Add | File |
|:---|:---|
| Computer control (clicking, keyboard) | `tools/computer.py` |
| Browser control | `tools/browser.py` |
| Local actions (media, apps) | `tools/local.py` |
| Web search / fetch; repeat search returning the same sources gets "YENİ BİLGİ YOK:" (NO NEW INFO:) prefix (no count limit; scope in provenance box `Box.memo`, ADR-057) | `tools/web.py` (`search_web_live`); scope `core/turn/provenance.scope_memo` |
| Image analysis / screen reading (on Claude brain: Claude first for `vision` purpose, then OpenRouter → Gemini → Groq; ADR-047) | `tools/vision.py` (`_analyze_with_claude`, `_send_vision_request`) |
| Desktop icon detection | `tools/desktop_icons.py` |
| Voice cloning (Fish.AI) | `tools/fish_voice.py` |
| YouTube control | `tools/youtube_fast.py` (LEGACY: opens first result blindly) |
| **YouTube candidates** (channel, duration, views, upload date; DOES NOT SELECT — Lucy chooses with understanding) — A2 | `tools/youtube_find.py` (tool `youtube_find`) |
| **Lucy's tabs** (tracking, opening in same tab, unapproved + verified closing; shortcut on active tab only; open result includes `SAYFA DURUMU:` line, ADR-057) — A2 | `tools/browser_tabs.py` (tool `browser_tab`; `ac` → `page_check.line_for`) |
| **Actual state of opened page + blocker class** (is it playing — SMTC / post-open audio evidence, otherwise single vision call; blocker `cozulur` → Lucy solves with her own hands, `eray_gerekir` → auth/CAPTCHA/password/payment goes to Eray; read-only) — ADR-057 | `tools/page_check.py` (`check`, `render`, `line_for`, `page_state`; tool `page_state`); callers `tools/browser_tabs.ac`, `tools/local.open_target` (URL); audio evidence `tools/video.audio_since` |
| MCP tool manager | `tools/mcp_manager.py` (**unused**; brain uses `ComputerMCP` directly) |
| Computer control MCP server (clicking/keyboard/window) | external third-party repo `C:\Users\Eraychu\open-code-computer-use-win` (path: `tools/computer.py`) |
| Tool schemas / dispatch / allowlists | `core/brain_tools.py`, `core/brain_exec.py`, `core/brain_policy.py`, `core/tool_policy.py` |
| **Task Engine** — multi-step work from single request: plan → step → verify with evidence → replan (ADR-041, ADR-055; **flag `task_engine.enabled` off (env-only); live hooks in code, not live-tested**) | `core/task_engine/` (`engine.py` manager, `planner.py`, `step_runner.py`, `verify.py` verifier registry, `ws_tools.py` project tools, `workspace.py`, `proc.py`, `scan.py`, `mission.py`, `voice.py`, `env_probe.py`) |
| Step 5 universal hands (ADR-055): long commands as job trees (Job Object, `data/proc_logs/`), `process_status` / `process_output` / `process_stop`; own-input guard for injected mouse/keyboard | `core/proc_handles.py`, `core/arac/surec.py`, `core/task_engine/resources.py` (`own_input`, `InputGuard`) |
| Open an app by name (OS-known index, verified launch); deliberate memory hands (`remember_fact`, `memory_lookup`); read-only machine inspection | `tools/apps.py`, `tools/memory_hands.py`, `tools/sysinspect.py` |
| Research and page reading (`web_read`, `browser_read`, `browser_download`, `settle_blockers`, multi-source research; headless background browser actor `_BG_ACTOR`) | `core/arac/arastirma.py`, `tools/research.py`, `tools/web.py`, `tools/browser.py` |
| Loop fuse (one loop / no-progress detector for turn, task, step, mission, research); frozen step-5 contracts | `core/loop_fuse.py`, `core/task_engine/contracts.py` |
| Multi-mission: scheduler (tiers, DAG, preemption, Q2 recover), approval broker, result desk, engine wiring, end critic, depth-1 sub-agents | `core/task_engine/{scheduler,approval_broker,report,hooks,critique}.py`, `core/task_engine/engine.py` (`alt_isler`) |
| Long jobs (12-16): GUI hands inside a mission step (`ekranda_yap`, executor long mode, engine gate per driver call), `ekranda` screen check (her eye on the window tree / picture), model-outage wait (`model_wait`: park + retry, Eray reached once when only he can fix it), phone while he is away (Telegram when paired), crash-restart review once the process proves stable | `core/task_engine/{gui,screen_judge,model_wait,reach}.py`, `core/hands/executor.py` (`uzun`), `core/liveness.py` (`busy_here`) |
| Tool-lane final-answer claim check; fixed full tool list for the prompt cache; golden regeneration | `core/turn/claim_check.py`, `core/brain_tools.py` / `core/brain_agent.py`, `tools/regen_tool_golden.py` |
| Tool registry (ToolSpec: schema, domain, risk, handler) — new capability = one entry | `core/tool_registry.py` |
| Multi-purpose agent plan: capability catalog, `yetenek_ac`, `ise_gec`, risk classes, CU-1…CU-7 (**planned**; ADR-040) | catalog `core/tool_policy.py`; new tools: `tools/apps.py` (`open_app`, CU-1d; in code since step 5, not live-tested), (`tools/windows_ctl.py` was never written; windows are `tools/desk_control.py`, `tools/window_state.py`, `tools/desk_home.py`) |
| Tool result auditing (observer / critic / recovery); observer–critic reconciliation (`reconcile`, on every audit) and critic skip gate (`verified_turn`: verified contracted actions + Understanding target count ≤ action count + no anomalies) — ADR-057 | `core/agents/observer.py`, `core/agents/critic.py` (`reconcile`, `verified_turn`, `last_action`, `action_ok`, `VERIFY_CONTRACT_TOOLS`), `core/agents/recovery.py`; gate `core/brain_agent._critic_needless` ← `core/brain.py` |
| Side-effect tool set (critic scope; single source) — ADR-057 | `core/agents/action_scope.py` (`ACTION_TOOLS`, `ACTION_TOOL_HINTS`, `is_action_tool`); `core/brain_agent._is_action_tool` delegates here |
| ~~LLM-written and executed scripts~~ — **deleted** (Step 6 S2, ADR-056; `core/tool_synthesizer.py` retired) | replaced by `core/gelistirme/` + `core/arac/gelistirme.py` |
| **Step 6 self-improvement & sandboxed extensions** (ADR-056; behind G-SEC `autonomy.enabled()` OFF; in code, unit-tested + sandbox eval, NOT live-tested): layout (`paths.py`), manifest (`manifest.py`), 5-table SQLite registry (`registry.py`), Windows AppContainer + Job Object (`sandbox_win.py`), bootloader/SDK (`boot_src.py`), runtime/venvs (`runtime.py`), IPC (`ipc.py`), runner (`runner.py`), LLM broker (`broker.py`), snapshots (`snapshot.py`), promote/rollback (`promote.py`), verified zip backups (`backup.py`), S7 consciousness line (`line.py`), `lucy-oneri/*` CORE proposal builder (`core_branch.py`) | `core/gelistirme/` (`paths.py`, `manifest.py`, `registry.py`, `sandbox_win.py`, `boot_src.py`, `runtime.py`, `ipc.py`, `runner.py`, `broker.py`, `snapshot.py`, `promote.py`, `backup.py`, `line.py`, `core_branch.py`) |
| Step 6 merged tools (`eklenti` & `cekirdek_onerisi`, `KOSUL` G-SEC gate) & tool self-registration (`KOSUL`, `modul()`) | `core/arac/gelistirme.py`, `core/arac/kayit.py` |
| Real-AppContainer escape corpus (70 probes, `--real-root` for L-S6; Step 6, ADR-056; 2026-12-12: `Run.execute` rebuilds the throw-away `%TEMP%/lucy_sandbox_eval` cache once on a tamper-check mismatch and notes it, never on `--real-root`) | `tools/sandbox_eval.py` |

## Infrastructure

| To Change / Add | File |
|:---|:---|
| All event communication | `core/nervous_system/event_bus.py` |
| Single consciousness state (RAM; incl. C5 `_body_place_suffix`, Y2 `own_space.prompt_line()`, Step 6 S7 `core/gelistirme/line.py` try-block) | `core/nervous_system/consciousness.py` |
| LLM gateway (role chain per purpose, `brain()`, `any_keys()`, `build_chain`) | `core/llm_gateway.py` |
| Provider fallback: 402/balance error long cooldown + single warning, moving cooling-down provider to end, OpenRouter reasoning off (fast purposes), Groq `gpt-oss` `reasoning_effort=low` (ADR-048 addendum) | `core/llm_gateway.py` (`_is_billing`, `_penalize`, `_healthy_first`, `_prepare`); provider from model name `core/model_policy.infer_provider` |
| Claude provider: OpenAI format ↔ Messages API, role profiles, cache, thinking blocks, refusal fallback, streaming (**ready, off; not live-tested**, ADR-047) | `core/llm/providers/anthropic_provider.py` |
| Model switch `llm.brain_model` / `llm.cheap_model` (env `LUCY_BRAIN` / `LUCY_CHEAP`, `provider:model`; ADR-074) | `core/config.py` (settings) → `core/model_policy.py` (ROLES, `chain_for`) → `core/llm_gateway.build_chain` |
| Role → model chain, Claude profiles (model/thinking/effort), prices (`tanima` C6, `gunluk` Y2, `ext` Step 6) | `core/model_policy.py` (`anthropic_profile`) + `config/agents.json` (`purposes`, `anthropic_profiles`, `pricing`) |
| Settings layer | `core/config.py` |
| State schema / migration | `core/state_schema.py` |
| Permission / mode management | `core/state_manager.py` |
| Module manifest system | `core/modules.py` |
| Agent event system | `core/agent_events.py` |
| Emotion → avatar synchronization | `core/emotion_sync.py` |
| Character physical state (disk) | `core/self_state.py` |
| Personality / identity definition | `soul/persona.py` |
| System logging | `core/system_log.py`, `core/jarvis_log.py` |
| Metrics / performance | `core/metrics.py` |
| Single SQLite access module: DB path rule (`JARVIS_DB_PATH`; real DB only for Lucy's entrypoints and `tools/*.py`, else per-process temp), `connect()`, `run_once()` DDL guard (ADR-061) | `memory/db.py` |
| Memory recall latency: embed backoff, parallel embed + SQLite, matrix cache, barge-in prefetch with `take(grace)` | `memory/{embeddings,retrieval}.py`, `core/turn/prefetch.py` |
| Self-awareness on demand: read-only tool `inspect_own_code_changes` (family `oz_kod`), no prompt block (ADR-062) | `core/self_awareness.py`, `core/arac/sistem.py`, `core/understanding/capabilities.py` |
| Idle-timer cuts (locomotion pump, ledge zero-motion, cursor push on change, monitor cache); background MCP connect (`_init_tools` / `_connect_mcp` / `_await_mcp`); async background speech render | `body/{locomotion,ledge,touch}.py`, `server.install_monitor_cache`, `core/brain.py`, `mind/bg_events.py` (`async_render`) |
| Liveliness observation log (`canlilik_<day>.jsonl`, 14-day retention, IDs/labels only; C6, ADR-053) & retention (`FORGET_TABLES` incl. `hatiralar`, `gelistirme_is`) | `core/observation_log.py`, `memory/retention.py` |
| Capability night 2026-12-05 (22 tools): file hands; keyboard/mouse hands + their gate reader; window/clipboard/system control; the surface beside her (authority `core/stage.py`) + subtitles; documents and media; memory curation page; Telegram channel (dormant) | `core/arac/{dosya,girdi,masaustu,sahne,belge,kanal,bellek}.py`, `tools/{file_hands,input_hands,desk_control,desk_system,stage,doc_hands,doc_media}.py`, `core/redline/girdi.py`, `core/stage.py`, `core/stage_api.py`, `body/{stage_window,stage_geometry}.py`, `frontend/js/{stage,stage_md}.js`, `core/kanal/telegram.py`, `memory/curation.py`, `mind/bg_news.py`; tests `tests/{file_hands,input_hands,redline_input_hands,desk_control,stage,doc_hands,doc_media,memory_curation,telegram_channel,cache_cost,bg_news,away_awareness,see_screen_capture}_test.py` |
| Live review 2026-12-08: clip loudness + her voice level; voice self-facts; transcript/turn facts incl. unread-words fact; chat-lane escape tool (voice + typed); which brain model can see + picture sizing; live-voice job facts; interjection notes; deletion result facts; own-job stop; window rest position. Tests pass; live rehearsal over HTTP 2026-12-08 for the typed paths, mic-only paths need Eray's voice. Removed: `core/veto_gate.py`, `core/addressee.py` (shims), `core/understanding/early.py` | `voice/loudness.py`, `voice/self_facts.py`, `core/understanding/turn_facts.py` (`note_unread`, `settle_unread`), `core/turn/chat_escape.py` (typed escape, `verdict`), `core/turn/eyes.py`, `core/live_voice.py` (`hands_now`, `SpokenLine`), `core/turn/addenda.py` (kaynak `durum`, `settle_notes`), `core/turn/lane.py` (`mark_answer_composed`), `core/turn/provenance.py` (`note_own_job`), `core/redline/audit.py` (`sonuc_olgulari`), `body/geometry.py` (`rest_record`, `rest_target`); tests `tests/{voice_level,understanding_feedback,mood_proportion,eyes_escape,live_voice_hands,loop_interjection,web_search_reason,secfix1}_test.py` (`tests/understanding_early_test.py` deleted) |
| E2E live test driver (state in `logs/lucy_drive_state.json`, `LUCY_DRIVE_STATE` override, `stop()` finds Lucy by cmdline; A8; 2026-12-12: `_use_log_dir()` gives a driven copy its own `JARVIS_LOG_DIR`, so rehearsals no longer write the real `logs/self_loop.jsonl`; scenario `s17_alone_free`) | `tools/lucy_drive.py` |
| Tests added 2026-11-22/23: step 5 `tests/{loop_fuse,brain_fuse,scheduler,resources,approval_broker,report,proc_handles,process_ring,evidence_vault,subagent_contract,task_engine_hooks,task_engine_quality,mm5_wiring,s5_final_fix,understanding_v11,apps,memory_hands,read_everywhere,research,web_read,browser_download,sysinspect,tool_hints,claims_tool_lane,config_step5,redline_t6,presence_return_shared,understanding_stance_l2}_test.py`; C4 `tests/{curiosity,curiosity_sim,watch_activity,watch_feeling,watch_peak,video_fallback_curiosity}_test.py` + `tests/data/curiosity_sim_taban.json`; health `tests/{memory_db,memory_latency,stores_atomic,self_awareness,idle_timers,bg_render}_test.py`; C6 `tests/tanima_e2e_test.py`; C5 `tests/{body_fiils,motion,life_sim}_test.py`; Y2/live-2 `tests/{own_space,own_space_watch,own_fiils,kurcalama_affect,killswitch_inflight}_test.py`; Step 6 `tests/gelistirme_{kayit,runner,promote,arac,line,core_branch,e2e}_test.py`, `tests/{sandbox_win,sandbox_eval,redline_git}_test.py`; offline mission eval `tools/mission_eval.py` + `tools/mission_cases.py` (M1-M15) | `tests/` |
| Her own-state hands, 2026-12-12 (ADR-073; code + tests + typed rehearsal, not live): holds she keeps / drops (`kendim`), her body tags as her hand (posture + clip: `gesture.own_posture`, `_own_clip`; quick-lane `beden` / `git` fold: `understanding/turn.py` `decide_turn`, `run_quick`), looking at herself (`kendime_bak`: `klip` / `beden` / `liste`, offscreen render) | `core/mind/rapport.py`, `core/arac/kendim.py`, `core/mind/gesture.py`, `core/turn/speech.py`, `core/understanding/turn.py`, `core/arac/kendime_bak.py`, `tools/own_clip_probe.py`, `frontend/tools/clip_render.html`; tests `tests/{holds,body_fold,body_interjection,kendime_bak,pc_holds}_test.py` |
| `/pc` "Tuttukları" card (his view of her holds; `GET /api/holds`, `POST /api/holds/{id}/withdraw`) | `server.py`, `core/mind/rapport.py` (`all_holds`, `withdraw_hold`), `frontend/js/pc_holds.js`, `pc_holds_view.js`, `pc_now.js` |
| Life-loop hand `el` (registry channel `yasam`, `Arac.kendi_cikti`; quiet-hours fact; holds section "Tuttukların"; SHOULD-3 authority blanking), 2026-12-12 evening (ADR-073; code + tests + typed rehearsal, not live) | `core/arac/kayit.py`, `core/mind/self_loop.py`, `core/mind/self_act.py`, `core/mind/autonomy.py`, `core/mind/rapport.py` (`Rica.kodla`, `gorulen`, `_ended_lines`); tests `tests/life_hands_test.py`, `holds_test.py`, `pc_holds_test.py` |
| Authority trace on unclear addenda + audit `kim` / `kanal` (W2-4 / W2-4b; report `.superpowers/sdd/2026-12-11-limit-run/REVIEW_W2_4.md`) | `core/turn/addenda.py`, `core/brain_exec.py` (`_bg_ekleri`), `mind/turn_control.py` (`_add_to_turn`), `mind/dialog_loop.py` (`_tell_job`), `core/redline/audit.py` (`kim_kanal`); tests `tests/authority_paths_test.py` |
| Animation creation system v2 (ANIM-A1 … A4, 2026-12-12; offscreen / unit level, not on the real body): measured clip facts, `lucymove/2` compiler, `base` / `loop` / `blend` clips, offscreen avatar page harness | `core/mind/clip_facts.py`, `core/mind/move_script.py`, `core/mind/move_body.py`, `core/mind/move_clip.py`, `config/move_bases.json`, `config/gesture_catalog.json`, `tools/move_bases_build.py`, `tools/avatar_page_probe.py`, `tools/own_clip_probe.py`, `frontend/js/vrm/ownClips.js`, `frontend/js/vrm/clipUtils.js`, `frontend/js/avatar.js`, `frontend/tools/clip_render.html`; tests `tests/{stock_clip_truth,kendime_bak,move_script,move_base,avatar_page_probe}_test.py` |
| Understanding eval group flag (`--grup NAME`, `hareket` family clause, `aile_yok` negative cases; paid eval 0.975) | `tools/understand_eval.py`, `core/understanding/capabilities.py` |
| Launcher (mode selection, Jarvis setup, lifecycle logs) | `main.py` |
| Desktop window: process launch + `DesktopPetWindow.__init__` | `run_jarvis3d.py` |
| Window constants + log helpers + virtual screen bounds | `body/pet_config.py` |
| Window geometry / depth (forward-backward walking scale) | `body/geometry.py` |
| JS bridge, window command queue (`_handle_cmd`), pose record | `body/bridge.py` |
| Click/drag events, grab/poke polling, cursor tracking | `body/touch.py` |
| Walk pump, drop physics, initiative roaming (flag on: `roam` intent is resolved to destination on GUI thread via `_roam_to`, ADR-057) | `body/locomotion.py` (`_initiative_roam`, `_roam_to`, `_roam_destination`) |
| Window edge/top sitting, tracking, getting up | `body/ledge.py` |
| **Voice/text chat loop** (`run_voice_mode`, `run_text_mode`, waiting for reply, floor inputs `set_floor`/`set_chat_hold(floor=…)`; understanding gate `mind/turn_control.py`, background events `mind/bg_events.py`, console `mind/console_io.py`) | `mind/dialog_loop.py` |
| Launcher (desktop window) | `run_jarvis3d.py` |
| HTTP/WS server | `server.py` |
| Frontend-backend bridge | `jarvis_bridge.py` |
| Constitutional directive and step designs/plans (ADR-046) | `docs/LUCY_VISION.md` Ek D (Appendix D), `docs/archive/plans-2026-11/superpowers/specs/`, `docs/archive/plans-2026-11/superpowers/plans/` |
| Canonical summary of Eray's vision and all decisions (dated, sourced decision index) | `docs/ERAY_VIZYON_VE_KARARLAR.md` |
| Cross-session memory ledger (current state, next job, live checklist) / archive of old session logs | `AI_HANDOFF.md` / `docs/archive/AI_HANDOFF_ARSIV_2026-11.md` |

## Added 2026-12-13 (code + fake tests; not live-checked)
| Feature | File |
|---|---|
| Kernel anti-cheat fact (read-only sense: "he is playing X"; the input lock was lifted 2026-12-15 on Eray's word) | `perception/anticheat.py` |
| What changed on screen since a basis frame (living speech sense) | `perception/scene_since.py` |
| Mid-line decision for living speech (repeat / replace / silence) | `core/living_speech.py` |
| Look rides with the turn (screen glance started with the plan) | `core/turn/look_ahead.py` |
| Her tool trail next to her reply in history (side table `message_trails`) | `core/turn/trail.py`, `memory/database.py` |
| Nameless sentence in idle sleep goes to understanding | `core/understanding/sleep_hearing.py` |
| Her windows on Eray's home monitor | `tools/desk_home.py` |
| Play session: authority / loop / frame / notes / prompt / tools; tool `play_session` | `core/play/`, `core/arac/oyun.py` |
| Original test game for play rehearsals (`--shop` red-line surface) | `tools/play_testbed.py` |
| `core/console_guard.py` | Console close/logoff handler: quit marker + lifecycle shutdown (12-13, not live-checked) |
| `core/console_out.py` | Non-blocking console echo writer (bounded queue; file logs stay synchronous) |
| `core/pc_view.py` `glance()` + `GET /api/pc/glance` | /pc header card: alive, hearing, ~$ today, median answer time |
| `tools/launch_guard.py` `reconcile_unseen_end` | Records a previous run that ended without a launcher trace |
| `perception/fast_sense.py` | Instant spectator sense: 8 Hz tiny-frame + audio onset → `scene.moment` facts (`seyirci.enabled`, OFF) |
| `tools/fast_sense_probe.py` | Grab-cost probe for fast_sense (refuses while a game runs) |
| `core/mind/speak_timing.py` | WHEN she talks (his game): intensity / comms / reaction facts + her game notes in the look ("Eray'ın oyunu"); her `soyle` `"zaman": "sakin"` held and released at the calm-window fact (code + fake tests, not live) |

## Added since 2026-11-29 (checked 2026-12-15)

| What | File |
|:---|:---|
| **Model switch (ADR-074)**: ONE setting each, `llm.brain_model` (`LUCY_BRAIN`) and `llm.cheap_model` (`LUCY_CHEAP`), `provider:model`, comma = fallback; purposes name a role (`brain` / `brain_only` / `cheap` / `written`); `config/agents.json` `roles` + `purposes` override | `core/model_policy.py` (`ROLES`, `brain_pairs`, `cheap_pairs`, `deep_model`, `brain_is_claude`, `brain_sees`), `core/config.py` (`llm.*`) |
| Providers and key pools: `deepseek`, `groq`, `gemini`, `openrouter`, `anthropic`, `bedrock` (Claude on Amazon Bedrock), `deploy`; round-robin keys, 429 cooldown, stream first-chunk timeout, per-purpose timeouts | `core/llm_gateway.py` (`_SPECS`, `PURPOSE_TIMEOUT`), `core/llm/providers/anthropic_provider.py` (request shape per model incl. Bedrock ids) |
| **Paid lock**: only Eray's own Lucy may call `anthropic` / `bedrock` / `deploy` / `deepseek`; a copy, bench or dev tool needs `LUCY_DEV_PAID=1` | `core/llm_gateway.py` (`PAID_PROVIDERS`, `paid_allowed`), `core/data_paths.py` (`isolated_root`, `real_data`, `under_tests`), `core/data_isolation.py` |
| Backup brain (free pool when the paid brain truly fails; she knows and returns by herself); budget pause condition | `core/brain_fallback.py`, `core/budget_pause.py` |
| **Lean prompt** (`prompt.lean`, `prompt.lean_budget_chars`): chat-lane turn block = persona + history + few facts; the rest is pulled | `core/turn/lean_context.py` (`use`, `build`, `static_text`), `core/turn/pull.py` (look-up hands inside the answer), `core/prompt_tail.py` (medium reminder last), `core/turn/verdict.py` (one verdict per turn), `core/presence/company.py` (who is with Eray), `memory/retrieval.py` (`take_lean`) |
| Tool-lane hardening: how hard she thinks, tool call written as text, chain limit, stuck-loop advisor (Opus), chat-lane escape | `core/turn/effort.py`, `core/turn/text_call.py`, `core/turn/chain.py`, `core/turn/advisor.py`, `core/turn/chat_escape.py`, `core/turn/look_ahead.py`, `core/turn/eyes.py`, `core/turn/trail.py`, `core/turn/prefetch.py` |
| **Focus-free hands** (`hands.focus_free`, default ON in `core/config.py`): named control by UIA pattern without cursor/focus/clipboard; hands report what they did; what the screen did after an input | `tools/uia_hands.py`, `tools/hands.py`, `tools/input_hands.py`, `perception/screen_delta.py`, `perception/hand_sense.py` (Eray's physical hands), `core/arac/girdi.py` |
| Hands by family (tool declarations; executors lazy-import `tools/*`): files, documents, desktop, browser, web, media, screen, memory, notebook, tasks, schedule, project, stage, wardrobe, own moves, play, holds, self-look, channels | `core/arac/{dosya,belge,masaustu,tarayici,web,medya,ekran,bellek,defter,gorev,zamanlama,proje,sahne,gardirop,hareket,oyun,kendim,kendime_bak,kanal,gorunurluk,sistem,surec,arastirma,gelistirme,kayit}.py`; executors `tools/{file_hands,doc_hands,doc_media,doc_pdf,desk_control,desk_system,desk_home,browser,browser_tabs,web,research,memory_hands,stage,apps,sysinspect}.py` |
| Quiet mode: `yasam.v1` default OFF = she never speaks first on her own; the mood rhythm still runs; life loop (`self_loop`, `self_act`) is dormant | `core/config.py` (`yasam.*`), `core/mind/self_loop.py`, `core/mind/self_act.py`, `core/mind/speak_timing.py` |
| **Memory curation + validity**: Eray reads, corrects, withdraws what she remembers (page `/memory`); tombstones keep junk from returning; entities carry validity/expiry; past-days recall tool; sessions continuity; skills | `memory/curation.py`, `core/api_memory.py`, `frontend/memory.html`, `memory/knowledge.py` (`record_validity`, `validity_lapsed`), `memory/recall.py` (`hatirla`), `memory/sessions.py`, `memory/skills.py`, `memory/agent_journal.py`, `memory/embeddings.py`, `memory/database.py`, `tools/memory_cleanup.py` (+ `memory_cleanup_plan.json`) |
| Rolling context gist; local state snapshots + change log of quiet states | `core/memory_gist.py`, `core/state_backup.py` (`backups/state/`), `core/state_periods.py` |
| Her senses/authorities added late: mic switch, listening/asleep, net state, liveness watchdog, call sense, remote input, sight, overheard words | `core/mic_switch.py`, `core/listening.py`, `core/net_state.py`, `core/liveness.py`, `perception/call_sense.py`, `perception/remote_input.py`, `perception/sight.py`, `core/understanding/overheard.py`, `core/understanding/sleep_hearing.py`, `core/understanding/turn_facts.py` |
| Play session (look at a game window, notes per game, one tool) | `core/play/{session,frame,notes,prompt,tools}.py`, `core/arac/oyun.py`, `tools/play_testbed.py` |
| Own moves and body knowledge: pack reader, quaternion math, clip validation/script compiler, what each clip shows, self-look facts | `core/mind/{own_moves,move_pak,move_math,move_clip,move_script,move_body,gesture_catalog,clip_facts,own_writes,own_works,akil,claims,action_ledger}.py`, `core/api_own_moves.py`, `frontend/anim.html` + `frontend/js/anim/*`, `config/move_*.json`, `tools/gesture_catalog.py` |
| Desktop body shell (Qt): two stage windows + geometry, click-through mask, renderer guard, console placement, activity gaze, opt-in perf telemetry | `body/{stage_window,stage_geometry,hit_mask,renderer_guard,console_place,activity_gaze,perf_telemetry}.py`, `run_jarvis3d.py` |
| Wardrobe, body views (desktop window or web page), pose trace, emote engine | `core/wardrobe.py`, `core/body_views.py`, `core/pose_trace.py`, `core/emote_engine.py` |
| Process/start-up: autostart shortcut, log rotation, local-session proof, secret guard (core stays safe), task planner (legacy), semantic router, claude test mode, preferences, voice self-facts, loudness, fake mic, persona edit from phone | `core/autostart.py`, `core/log_rotate.py`, `core/local_session.py`, `core/secret_guard.py`, `core/task_planner.py`, `core/semantic_router.py`, `core/claudetest.py`, `core/preferences.py`, `voice/{self_facts,loudness,fake_mic,phone_stt}.py`, `soul/persona_edit.py` |
| Judged deletion facts, stop reason of a mission, task-engine approval broker / critique / hooks / report | `core/redline/silme.py`, `core/redline/audit.py`, `core/redline/girdi.py`, `core/task_engine/{stop_reason,approval_broker,critique,hooks,report}.py` |
| Intent-pattern leftovers (verb forms only, not meaning) and touch reflex | `mind/intent_patterns.py`, `mind/touch_reflex.py` |
| **Replay bench** (his real past turns re-answered free on the subscription, blind compare), work eval, spend / cost reports, test-suite runner | `tools/replay_bench.py`, `tools/work_eval.py`, `tools/spend_report.py`, `tools/cost_evidence.py`, `tools/mind_cost_report.py`, `tools/chat_eval.py`, `ops/devtools/suite.py` (`python tests/run_all.py -j 6`), `tools/lint.py` |
| Driving a copy of her (start --dev, claudetest, isolated data root); launcher after crash | `tools/lucy_drive.py`, `tools/launch_guard.py`, `Lucy PC.bat`, `jarvisModel.bat` |
| Top level | `main.py` (brain start: `Jarvis()`, modules, voice/text loop), `run_jarvis3d.py` (Qt window + uvicorn thread + brain supervisor), `server.py` (FastAPI: pages, `/api/*`, WebSocket), `jarvis_bridge.py` (backend to frontend/window messages), `galaxy.py` + `ui/galaxy.html` (side visual page; not on the turn path, not verified), `config/settings.py` (env/keys constants) |

