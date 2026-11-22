# Step 5 — Multi-mission scheduler and sub-agents (design)

> Date 2026-11-22. Status: design, no code. Source of the requirement: `docs/ERAY_VIZYON_VE_KARARLAR.md` §2.15
> (Eray 2026-11-21: "paralel işleri yönetebilmeli … çağ atlatır" (she must manage parallel jobs … a leap)). Recorded in
> ADR-055 (step 5) by step-5 Task 15. Inputs: `.superpowers/sdd/2026-11-21-adim5/{multimission-research,preflight,
> progress}.md`, step-5 plan Tasks 2/7/9. Gemini digest claims were re-checked against the code (see §1).

## 0. Goal and what Eray experiences

Lucy runs several jobs at once and stays one voice. Eray says "şu konuyu araştır, bir de şu klasördeki CSV'den grafik
çıkar" (research this, and also make a chart from the CSV in that folder): both start, Lucy keeps chatting. "Araştırma ne
durumda?" (how is the research going?) gets a true answer from the job record. "İkinciyi durdur" (stop the second one)
stops the right one; "bunu bitirince şunu yap" (when this is done, do that) chains; "önce şunu bitir" (finish that one
first) reorders. A failure or a question that blocks a job reaches him right away and names the job; a normal finish is
told at a fitting moment; if he is away it waits in the absence report. Approval questions come one at a time, each
naming its job. A restart does not lose jobs. Nothing grabs his mouse/keyboard/focus while he is working. Lucy never
says "three jobs are running" unless the job registry shows three verified running jobs.

What it unlocks (ADR-035): concurrent Eray missions, a big divisible job split into sub-agents, and Lucy's own work
running beside Eray's without colliding. Behind **`task_engine.enabled`** (OFF, G-SEC) — no `task_engine.paralel.v1`
legacy flag, no legacy one-thread-per-mission fallback, and no flag-off twin tests (Eray 2026-11-21: `"mantıklı olan
neyse onu yap"` [do whatever makes sense]). Risk tier: the scheduler itself is R0 (it only orders work); every action
stays gated by `red_line`.

## 1. Verified current state (what blocks concurrency)

| # | Fact (verified) | Consequence |
|---|---|---|
| F1 | `Engine.start` (`core/task_engine/engine.py:195-212`) spawns one unbounded daemon thread per mission; `_live/_ctx/_threads` written outside `_lock`, never pruned. | No cap, no queue, no priority. |
| F2 | `Engine.voice` is one `VoicePolicy`; `said_visible` is shared by all missions (`voice.py:19-30`). | Mission B's "visible result" is muted by A. |
| F3 | `Engine._sor` builds a fresh `soran` closure per question, so `tool_guard.approval_channel` (`tool_guard.py:131`) makes a NEW `RLock` each time. | No cross-mission serialization of approvals. |
| F4 | `commitments.begin` (`core/mind/commitments.py:226-250`) marks every RUNNING non-`lucy` item STOPPED on each new user turn. | Eray's background missions would be shown "durduruldu" (stopped) after his next sentence. |
| F5 | K17 (`brain_exec._k17_bekle`, `_k17_bekler` :252-281) applies only to `lucy_hedefi`; HAND-class effects = `K17_ETKILERI = {"gui","gezinme"}` + detached `proje_calistir`. | Eray's background job can still steal focus; no lock between two missions' GUI calls. |
| F6 | `Engine.run` `finally` kills child processes on any non-`tamamlandı` exit (:787-793); `run` always re-plans (`_plan`) on entry. | Preemption must not exit `run`; park by blocking, not by returning. |
| F7 | `_wait_pause` blocks the thread (0.2 s poll) holding nothing (:608-617). | Pausing is safe; it just needs to release the active slot. |
| F8 | Arbiter `soz` options pass only if `s.kanal in d.olgun` (`core/mind/arbiter.py:411-417`): a ripe urge channel is required. `urges.CHANNELS` has no "something to tell" channel. | Routine result reporting through Y1 needs a channel (Y1 owns `urges.py`). |
| F9 | `tools/browser.py:_LAST_DOM` (:93-101) and `Jarvis._recent_tool_sigs` (`brain.py:298`) are process-global. | DOM of mission A can feed mission B's GUI check if they alternate on the browser. |
| F10 | `MissionStore.restart_scan` (`mission.py:259-271`) turns every active mission except parked `onay_bekliyor` into `yarıda_kaldı`. | No queued/paused survival. |
| F11 | Understanding already carries `DurumDegisikligi.is_id` for `vazgec` only (`schema.py` v7, `_is_id` :260); `beklet`/`devam_et` exist without a target; `SCHEMA_VERSION = 10`; context lists `acik_isler` from `commitments.open_jobs()` (newest first, max 8). | Job reference resolution has a base; ordinals ("ikinci") need a stable, labelled order. |

Conflict flagged (CLAUDE.md "stop and explain"): F4 contradicts §2.15 concurrent jobs. Resolution in this design:
mission items (`kind="gorev"`) are exempt from the auto-stop; the foreground interrupt semantics (CT1 B5) stay as is.

## 2. Components and their single authority

| Component (new file) | Sole authority over | Persisted where |
|---|---|---|
| **Mission registry** = existing `Engine` + `MissionStore` | mission phase, steps, evidence, grants, `koken` | `data/missions/<id>.json` (fields added, §4) |
| **`MissionScheduler`** (`core/task_engine/scheduler.py`) | admission (who holds an *active slot*), queue order, dependency waits, preemption requests | nothing of its own — order derived from Mission fields (`oncelik`, `sira_t`, `depends_on`) at startup |
| **`ResourceCoordinator`** (`core/task_engine/resources.py`) | who holds HAND (screen/mouse/keyboard/focus/clipboard) and which paths are read/write-locked | memory only (never persisted) |
| **`ApprovalBroker`** (`core/task_engine/approval_broker.py`) | which approval question is open to Eray, per channel (`ses` voice / `metin` text) | the open one mirrors into `core/mind/pending` (`kind="onay"`, `details.mission_id/is_id`) |
| **`ResultDesk`** (`core/task_engine/report.py`) | which mission outcomes are still untold and how they reach Eray | `Mission.anlatildi`; absence records via `absence.record` (desk is their only writer for Eray missions) |
| Ledger `core/mind/commitments.py` (existing) | the conversational job identity `is_id` ↔ `gorev_id` | `data/commitments.json`; job *status* is read from the registry at read time, not copied |

Lucy's own missions keep `core/mind/autonomy.py` as their lifecycle owner (`_bitir` already writes absence/activity/
ledger); the desk skips `lucy_hedefi` finishes (preflight D2). `autonomy.py` is not edited (Y1 rule 7):
`autonomy.start` calls `Engine.start(...)` unchanged and gets scheduling transparently.

## 3. Public APIs and plug points

**Scheduler** (one instance, owned by `Engine`; `Engine.scheduler`):
- `submit(m: Mission) -> None` — called by `Engine.start` directly (no `paralel.v1` legacy thread-per-mission path).
  Tier from `m.oncelik` (§5). Cycle check on `depends_on`. Dependents with unfinished parents stay phase `sırada`.
- `acquire(mid, cancel_event) -> bool` / `release(mid)` — the *active slot* (engineering cap
  `task_engine.max_concurrent`, `# engineering limit (ADR-044)`: API rate, CPU; not a behaviour quota). Thread per
  admitted mission (not pooled — no reused `provenance._LOCAL.box`; `finally: provenance.adopt(None)`).
- `yield_slot(mid)` context manager — wraps every wait: approval (`_sor`), K17 wait (`_gorsel_bekle`), pause
  (`_wait_pause`), child wait, fuse back-off. Slot is returned during the wait and re-acquired after.
- `preempt_check(mid) -> bool` — called at step safepoints (top of `Engine._execute` loop, top of each
  `step_runner.run_step` round). True → the engine pauses itself with reason `öncelik` (blocks in `_wait_pause`, slot
  released, processes kept — F6).
- `set_priority(mid, tier)`, `chain(mid, after_mid)`, `list() -> list[dict]` (for context/status), `recover()`.
- Publishes bus topic `GOREV` (registered by step-5 Task 2): `{mid, is_id, durum, kind, oncelik, parent_id}`.

**Resources:**
- `need(name, args) -> Need(hand: bool, reads: frozenset, writes: frozenset)` — HAND from the same facts K17 uses
  (`effects.of(...) in K17_ETKILERI or _pencere_acar`, plus clipboard-using `type_into_ui_element`); paths from a new
  read-only helper `core/redline/__init__.py: hedefler(name, args) -> (reads, writes)` that reuses the target
  extraction `_yerel_yazma/_silme/_komut` already do (one source of truth); canonical form via a public
  `core/redline/paths.py: canon(p)` wrapper of `_canon`. Unparseable mutating shell → `writes={"*"}` (exclusive).
  Paths inside the mission's own workspace are not locked (owned by it).
- `hold(mid, tier, need, cancel_event)` context manager — acquires sorted path locks all-at-once (no hold-and-wait:
  failure releases all and waits), then HAND. Plug point: `step_runner._tek_karar_yurut`, between the passed gate and
  `spec.handler/external` (gate decides permission; `hold` only orders contention). After acquiring HAND the K17 fact
  is re-read (`bx.k17`); if it now applies, release and return the K17 note (no TOCTOU).
- Foreground: `brain_exec` dispatch of HAND-class tools takes `hold(holder="tur", tier=P0)`; it revokes sticky leases
  and waits at most for one in-flight background action.
- Sticky HAND lease: a mission keeps HAND across its own consecutive HAND calls in one step (see-then-click pairs),
  never across approval/K17/pause/child waits; revoked when a higher tier asks (the holder's next HAND call
  re-acquires and gets a note "ekran değişmiş olabilir, yeniden bak" (the screen may have changed, look again));
  engineering watchdog `el.yapiskan_sn` frees an idle lease. Holder change calls `browser.forget_dom()` (F9).

**ApprovalBroker:**
- `request(mid, title, name, istek: OnayIstegi, *, kanal, tier, cancel_event) -> ApprovalResult | None` — used as the
  mission `approver` (built in `hooks.build`). Queues by tier then FIFO; one open question per channel; the question
  is `approval.converse(..., prefix="«<iş adı>» için: ")` (runtime Turkish, job named). Dedup key `(root_mid, arac,
  Karar.ne)`: siblings asking the same thing get one question, answer fanned out. Unanswered (pending TTL) or Eray
  away → `None` → existing F12 `ertele` path (`bekleyen_onaylar`, mission continues other steps / parks).
- `channel_lock(kanal)` — `tool_guard.approval_channel` uses it when the callable has no `_one_at_a_time` (fixes F3;
  foreground turn questions share the same one-at-a-time channel, at tier P0).
- `ApprovalResult.extra` (CT1 B6) is routed to the named mission (`Engine.add_note`), never to the foreground box.
  Post-"yes" re-decision stays in `Engine._tek_kapi` (ADR-049) — unchanged.

**ResultDesk:**
- `on_finished(m)` / `on_milestone(m, kind, text)` — wired as `Engine.on_finished` / `notifier` in `hooks.build`.
- Route by fact, not timer: away → `absence.record("is_sonucu", ...)` (Eray missions only); present + `failed` /
  `need_input` / dependency failed → urgent: existing notifier → `mind/bg_events` → VoiceGate (floor respected);
  present + routine `done` → feed urge channel `haber` (strength from the mission's importance, F8) and register the
  arbiter advertiser `gorevler` (`arbiter.register` in `hooks.build`; no `arbiter.py` edit) offering a `soz` option
  whose `yap` asks Lucy to tell the result in her own voice. `yasam.v1` OFF or channel missing → the notifier path.
- The result text enters Lucy's turn as data: `provenance.note_content("gorev_sonucu", ...)` with the mission's
  `koken` absorbed, so later "o dosyayı sil" (delete that file) is judged with the right taint.
- `untold() -> list[dict]` for the context block; `mark_told(mid)` from `absence.note_spoken`/VoiceGate outcome.

## 4. Mission record changes (`mission.py`, `SCHEMA_VERSION` 1 → 2, `from_dict` defaults)

New fields: `kind: "gorev"|"alt"`, `parent_id`, `alt_isler: list[str]`, `oncelik: "hemen"|"normal"|"kendi"`,
`sira_t` (queue time), `depends_on: list[str]`, `on_dep_fail: "sor"|"iptal"` (default `sor`), `fuse: dict` (Task 2
`Fuse.state()`), `anlatildi: bool`. New phase `sırada` (queued): → `planlanıyor`, `vazgeçildi`, `başarısız` (parent
failed + `iptal`), `yarıda_kaldı`. The engineering deadline counts only active (slot-holding) time.

## 5. Priority, preemption, chaining

Tiers: **P0** the live foreground turn (not a mission; HAND and approvals only) > **P1** Eray mission with
`oncelik="hemen"` > **P2** Eray mission > **P3** Lucy's own (`lucy_hedefi`). Sub-agents inherit the root's tier.
FIFO by `sira_t` inside a tier. No aging numbers: lower tiers wait for higher ones by design (Eray first); equal tiers
are fair by FIFO and by not renewing a sticky lease while a same-tier waiter exists.

Preemption is cooperative, only at safepoints, never mid-write/mid-keystroke, and only downward: P1/P2 arrival with
all slots busy pauses the newest P3 mission (`öncelik`); P1 arrival with only P2 running does NOT pause Eray's other
job — it heads the queue, and Lucy says it is queued (true, from the registry); Eray can say "ötekini beklet" (pause
the other). Paused-by-preemption resumes automatically when a slot frees; paused-by-Eray resumes only on his word.

Chaining: `depends_on` (DAG, cycle rejected at submit). A dependent is admitted when every parent is `tamamlandı`
with evidence; it receives the parents' summaries + output paths in its first planning notes and absorbs their
`koken`. Parent `başarısız`/`vazgeçildi` → `on_dep_fail="sor"`: the desk raises it as urgent, Lucy asks whether to run
the next job anyway (understood answer → `devam_et`/`vazgec` on the dependent).

## 6. Sub-agent contract (`kind="alt"`)

When: the planner (model understanding, no keywords) may emit a fan-out step `{"tur": "dagit", "alt_isler":
[{baslik, hedef, basari_olcutleri}]}` for genuinely divisible work (planner prompt + `planner.validate`). Small jobs
never fan out (prompt rule; ADR-043). Depth is 1 (a sub-agent cannot fan out) — structural, not a quota.

1. **No speech.** `Engine._notify` for `kind="alt"` writes to the parent's inbox as an internal event; never the
   notifier/voice. Child `asker` = none; clarifications become a child failure the parent handles.
2. **No emotion, no Lucy state.** `on_finished` for `alt` runs no affect/activity/absence/ledger/skills hooks. Child
   tool set = parent's external set minus Lucy-state writers (memory, behaviour mode, scheduling, background start,
   video commentary, `run_multistep_plan`), listed in `hooks.py` next to Task 9's exclusion set; a test enumerates the
   state-writing tools and asserts exclusion.
3. **Results only.** Child returns summary, evidence, output paths in its own record; the parent step reads them
   from the registry (`AltSonuc`) and the step's checks verify the merged output.
4. **Taint handoff.** Child starts with the parent's `provenance.handoff(parent_box)`; on finish the parent absorbs the
   child's `koken` via a new public `provenance.absorb(box, record)` (wraps `restore` + `Box._absorb`). Taint never
   drops on the way back.
5. **`red_line` per action.** Same `Engine._tek_kapi` with the root's `yetki` (a child of Lucy's job is `lucy_hedefi`,
   K17 applies). No new gate, no double gate (raw `_dispatch_tool`, preflight D1).
6. **Approvals** go through the broker named after the root job; the sub-agent never talks to Eray.
7. **Loop fuse.** `Fuse(f"alt:{cid}", parent=<root mission fuse>)`; mission fuses have `parent=ROOT` (total fuse).
8. **Cancel cascade.** Cancel/fail of the parent cancels children and `kill_tree`s their processes. Parent waits for
   children inside `yield_slot` (else N parents waiting on children = deadlock).
9. **Claims.** The context line "alt işler: 3 çalışıyor" (sub-jobs: 3 running) is computed from children whose
   history shows a verified start (thread started + first step `çalışıyor`); a persona/prompt rule forbids claiming
   parallel work not in that line.

## 7. Resolving Eray's references (understanding, not regex)

Context (`core/understanding/context.py`, from `commitments.open_jobs()` + `scheduler.list()`): each open job gets
a stable label in START order — `{is_id, sira_no: 1.., is, kim: "Eray"|"Lucy", durum: <mission.progress_line>,
oncelik, sonra: <is_id>|null, alt: <verified running count>}`. The model resolves "ikinciyi", "araştırmayı", "bunu"
against this list together with the recent conversation (ADR-043). Batched into the single unified **schema v12** bump
(C6 takes v11; unified Step 5 Tasks 9/14 + MM5 + Y2 `kurcalama` + Step 6 `core_branch.mark` share v12, P9):
- `DurumDegisikligi.is_id` allowed for `beklet`, `devam_et`, `vazgec`, and new `oncele` (prioritize) — validated
  against listed ids only (`_is_id`); invalid → `is_id_gecersiz` (no action).
- `Hedef.is_id` (Task 9: addition to an open job), `Hedef.sonra_is_id` (chain after), `Hedef.oncelik: "hemen"|null`.
- Status questions need no field: the brain answers from the same verified list (and `list_background_tasks`).
- Two plausible targets → the existing `netlestir` path ("hangisini?" (which one?)); never a guess.
Execution: `soul/self_control.apply_change` (beklet/devam_et/oncele with `is_id` → `hooks.pause/resume/set_priority`);
`commitments.cancel` → `_kendi_isi_kapandi` extended to `kind="gorev"` Eray items → `hooks.cancel`; `Hedef.sonra_is_id`
/ `oncelik` → `hooks.start(goal, yetki, after=..., oncelik=...)`. Foreground interruption stays on CT1 `addenda`.

## 8. Persistence and resume

`recover()` at startup (replaces the blanket `restart_scan` directly — no `paralel.v1` legacy fallback): `sırada` →
re-queued (no side
effect happened yet; Lucy-own ones re-checked against `autonomy.enabled()`/G-SEC and kill switch at admission);
`duraklatıldı` by Eray → stays paused; `onay_bekliyor` → stays parked (F12); in-flight (`planlanıyor`/`yürütülüyor`/
`doğrulanıyor`) → `yarıda_kaldı`, then per open question Q2 (default: Eray missions resume from the last verified step
— `Engine.resume` reload from Task 9 — the interrupted step re-runs through `red_line` again; Lucy-own stay
`yarıda_kaldı` for autonomy to decide). Kill switch active → nothing resumes. Ledger items are not copied: status is
read from the registry.

## 9. Failure modes and guards

| Risk | Guard |
|---|---|
| Deadlock | Lock order scheduler `_lock` (never held while calling out) → sorted path locks (all-or-nothing) → HAND. No lock or slot held across approval, K17, pause, dependency or child waits (`yield_slot`). DAG cycle check. Sub-agent depth 1. HAND watchdog. |
| Starvation | Strict tiers by design; FIFO in tier; sticky lease not renewed with a same-tier waiter; foreground waits ≤ one in-flight action. |
| Focus stealing (K17) | Lucy-own: existing K17 gate + re-check after HAND acquire. Eray's background job: HAND only at an input lull (`presence.input_idle_seconds()` perception fact) and never during game/call/fullscreen (`eray_etkinlik`); planner/worker prefer headless tools (HTTP read/search, no window) — Q1. Clipboard writers need HAND. |
| Double approvals / misattribution | One open question per channel; job named in the question; dedup key; `pending.details.mission_id`; late "yes" refused by `approval_channel`; "no" remembered per mission (`remember_grant`). |
| Taint mixing | Per-mission box in its own unpooled thread; `adopt(None)` in `finally`; child→parent and parent→dependent via `absorb`; result text noted as content; `_LAST_DOM` cleared on HAND holder change; karantina memo is per box (`scope_memo`). |
| Runaway / one job looping | Per-mission `Fuse` isolates the job (siblings run); ROOT fuse sees cross-mission identical loops; gateway `RunawayLoop` in a mission → that mission backs off inside `yield_slot`, others continue. |
| Ledger auto-stop (F4) | `kind="gorev"` exempt in `begin`/`running_id`. |
| Shared voice policy (F2) | `VoicePolicy` per `MissionContext`. |
| Workspace race | `workspace.create` uses `mkdir(exist_ok=False)` + suffix retry. |
| Fake busyness | Context counts only verified starts; "done" only with final evidence (unchanged). |

## 10. Test plan

Unit (fakes, temp `JARVIS_DATA_DIR`, no network): `tests/scheduler_test.py` (cap, tiers, FIFO, preempt only P3,
`yield_slot` frees slot, DAG cycle reject, dependent admission, `recover` phases); `tests/resources_test.py` (HAND
mutual exclusion under 8 threads, sticky lease revoke by P0, watchdog, path RW semantics, sorted all-or-nothing, `*`
exclusive, workspace paths unlocked, K17 re-check after acquire); `tests/approval_broker_test.py` (one open per
channel, tier order, job-named prefix, dedup fan-out, None when away, `extra` → mission note); `tests/report_test.py`
(away → absence once; urgent → notifier; routine → `haber` feed + advertiser option; `lucy_hedefi` skipped);
`tests/subagent_contract_test.py` (no notifier/affect/absence/ledger calls from `alt`, tool exclusion, taint absorbed,
cancel cascade); source audit: no `MAX_`/`per_hour`/cooldown behaviour constants in new modules (no flag-off twin tests
per Eray 2026-11-21). Understanding: `tools/understand_cases.py` cases for ordinals, "bunu bitirince", "önce şunu",
ambiguous → netlestir; gate `yanlis_hedef = 0`.

`tools/mission_eval` parallel cases: **M6** two Eray missions overlap in time, both verified, no cross-workspace
writes; **M7** two missions + fake GUI tool → max one inside HAND, foreground preempts sticky lease; **M8** same
external path from two missions → serialized, both effects present; **M9** chain B after A, and A fails → B not
started, urgent "sor"; **M10** approvals from two missions → asked one at a time, named, bound to the right mission,
sibling dedup; **M11** fan-out 3 sub-agents, merge verified, one reads external content → parent `koken.seen`;
**M12** cap=1, Lucy-own preempted by Eray mission, resumes, no step re-run; **M13** one looping mission fused, sibling
completes; **M14** simulated restart with queued/paused/parked/in-flight → §8 phases; **M15** kill switch → all stop,
processes killed, HAND freed.

## 11. Implementation tasks

| Task | Owns (files) | Order | Disjoint? |
|---|---|---|---|
| **MM1** Resource coordinator | `core/task_engine/resources.py`, `tests/resources_test.py` (target/canon/K17 facts injected as callables) | anytime | yes |
| **MM2** Scheduler + record | `core/task_engine/scheduler.py`, `core/task_engine/mission.py` (v2 fields, `sırada`, `recover`), `core/task_engine/workspace.py`, `tests/scheduler_test.py` | after Task 2 (Fuse state API); before Task 9 (Task 9 edits `mission.py`) | yes vs T3–T8 |
| **MM3** Broker + desk | `core/task_engine/approval_broker.py`, `core/task_engine/report.py`, `tests/approval_broker_test.py`, `tests/report_test.py` | after Task 2 (`GOREV` topic) | yes |
| **MM4** Engine integration + sub-agents | `core/task_engine/{engine,step_runner,planner,voice}.py`, `core/turn/provenance.py` (`absorb`), `core/redline/__init__.py` (`hedefler`), `core/redline/paths.py` (`canon`), `tools/browser.py` (`forget_dom`), `tests/subagent_contract_test.py` | after Tasks 4 and 9 (same engine files); solo wave | no (engine hub) |
| **MM5** Conversation + live wiring | `core/task_engine/hooks.py`, `core/understanding/{schema,__init__,context}.py`, `core/mind/commitments.py`, `soul/self_control.py`, `core/turn/tool_guard.py`, `core/brain_exec.py` (P0 HAND hold), `mind/bg_events.py`, `core/mind/urges.py` (`haber` channel — only after Y1 W6), `tools/understand_cases.py` | after MM4 and Task 9, before the T7b+T10b wave; locked core B/C → full test run | no |
| **MM6** Parallel eval cases | `tools/mission_cases.py`, `tests/mission_eval_test.py` (M6–M15, expected-red until MM4/MM5) | anytime after Task 1 is merged | yes |

MM1, MM3, MM6 can run in parallel now (file-disjoint, behind no flag needed). Task 7's `research.arastir` may read
sources in parallel threads (each in its own `provenance.task_scope`); that is parallel tool calls, not sub-agents,
and needs no scheduler. Headless per-mission browser contexts are out of scope (follow-up if live tests show need).

## 12. Open questions (Eray's choice)

- **Q1.** When a job *you* asked for needs the screen while you are working or gaming: Lucy waits for a pause in
  your typing and never during a game/call (default), or asks you first, or just goes?
- **Q2.** After a restart, a job of yours that was mid-way: Lucy continues it from the last verified step on her own
  (default), or asks you first?

## Changelog 2026-11-22 (vision audit)
- **P5:** Removed `task_engine.paralel.v1` legacy flag, one-thread-per-mission fallback, and flag-off twin tests
  (`task_engine.enabled` OFF remains the sole G-SEC gate per Eray 2026-11-21).
- **P9:** Aligned Understanding schema additions with the single unified **v12** bump (C6 = v11; Step 5 + MM5 + Y2 +
  Step 6 = v12). *(Multi-mission plan merge and Q1/Q2 §2.15 reconciliation are handled in P3 elsewhere.)*
