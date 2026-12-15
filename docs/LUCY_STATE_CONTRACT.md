# Lucy State & Interaction Contract (Phase 1)

> **2026-12-15 check (code vs this document):** state keys of §1 (`lucy_state.json`: version, rev, updated_at, pose, pose_locked, modes.*, rule, quiet_hours, veto) re-grepped in `core/state_manager.py`: all present. All `data/*.json` names in this file have a writer in code except `lucy_accounts.json` (module removed). Identifiers and `JARVIS_*` env names re-grepped: missing/stale were `core/redline/accounts.py` + `JARVIS_LUCY_ACCOUNTS_FILE` (§10 row struck), the whole life engine of §11 (rewritten; arbiter, `tools/life_sim.py`, hobby/experience/encounter keys deleted by ADR-065), `initiative._motion_step` (§8 row). Not re-verified: field-by-field shapes of §7, §9, §12-§15 (only names/paths), and every "not live-tested" label (as of its own date). Runtime `data/` files were not opened. `yasam.v1` and `prompt.lean` code defaults are OFF (launcher env turns `prompt.lean` on).

This document defines the behavior/permission/pose contract between the Python
backend and the transparent web UI. The single source of truth is `data/lucy_state.json`,
and only `core/state_manager.py` writes it.

## 1. `lucy_state.json` (v1)

```json
{
  "version": 1,
  "rev": 42,
  "updated_at": 1763400000.0,
  "pose": "standing",
  "pose_locked": false,
  "modes": {
    "screen_comments": true,
    "autonomous_movement": true,
    "proactive_chat": true,
    "pet_interactions": true,
    "quiet_mode": false,
    "override_lock": false
  },
  "rule": {"text": "", "source": "", "created_at": null, "expires_at": null},
  "quiet_hours": {"enabled": false, "start": "23:30", "end": "08:00"},
  "veto": {"used": false, "used_at": null, "reason": "", "anger_at": 0.0}
}
```

### Modes

| Mode | When disabled |
|---|---|
| `screen_comments` | `watch_react`, VLM frame comments, and video commentary work stop |
| `autonomous_movement` | `_maybe_roam` and autonomous walking stop |
| `proactive_chat` | Spontaneous chat/curiosity initiation stops |
| `pet_interactions` | Poke/headpat reactions go silent (logging continues) |
| `quiet_mode` | Screen comments + proactive chat off; answering direct questions allowed |
| `override_lock` | Automatically `true` when at least one proactive mode is disabled |

`quiet_hours` only disables proactive actions; answering user questions is not
blocked. Ranges crossing midnight are supported (`23:30` → `08:00`).

## 2. `can(action)` contract

| action | mode |
|---|---|
| `watch`, `screen_comment` | `screen_comments` |
| `roam`, `movement` | `autonomous_movement` |
| `proactive`, `chat` | `proactive_chat` |
| `pet`, `interaction` | `pet_interactions` |
| unknown | always `true` (critical operations are not blocked by this gate) |

## 3. WebSocket messages

Existing messages are preserved: `state`, `emotion`, `action`, `lip_sync`, `chat`,
`status`, `tts`, `tts_stop`.

### Server → client

```json
{"type":"lucy_state","version":1,"rev":42,"pose":"sitting","modes":{...}}
{"type":"lucy_event","kind":"poke_ack","text":"Aa! Kafama vurma.","emotion":"surprised","region":"head","intensity":0.6}
{"type":"pose","value":"lying_side"}
```

### Client → server

```json
{"type":"interaction","kind":"poke","region":"head","intensity":0.6,"ts":1763400000.0}
{"type":"poke","region":"head"}
```

`poke` is backward-compatible; the server handles it like `interaction`. Headpat
arrives via `physical.kind="headpat"` inside `POST /api/character-state`.

## 4. REST

- `GET /api/lucy/state` → full state
- `POST /api/lucy/mode` → `{modes?, pose?, pose_locked?, quiet_hours?}`
- `GET/POST /api/character-state` → existing physical telemetry (preserved)

## 5. Poses and base clips

| Pose | Clip | groundSnap |
|---|---|---|
| `standing` | `Idle.vrma` | no |
| `sitting` | `Sitting_idle.vrma` | yes |
| `lying_side` | `Laying Sleeping.vrma` | yes |
| `sleeping` | `Laying Sleeping.vrma` (0.6x) | yes |
| `sulking` | `Sad Idle.vrma` | yes |
| `grabbed` / `falling` / `landing` | physics pose | no |

groundSnap: the lowest point of the model is aligned to the bottom edge of the window
(the ledge top when sitting on top of a window); feet do not float in mid-air.

**Sitting alignment (Phase 2.1):** `Sitting_idle.vrma` is a chair-sitting pose (hips
≈0.52 m above the feet). When sitting on a ledge, the window is shifted down by
`seat_drop = 29%·height` (≈130 px) → **hips sit on the ledge line, lower legs hang down**.
`follow_ledge(..., seat_drop=...)`; on standing up, `_restore_ledge_drop()` reverts it.

## 6. Phase 2 — Multi-axis emotion, veto, and repair contract

### 6.1 Single source of truth

The single source of truth for emotional state is `data/mood.json` (only `soul/mood.py` writes it).
The `affection`/`annoyance`/`mood` fields in `data/character_state.json` are
**read-only** telemetry; the frontend no longer writes them
(`interactionController.report` only sends `physical`).

`axes` inside `mood.json`:

```json
{
  "anger": 0.0, "hurt": 0.0, "flustered": 0.0,
  "playful": 0.0, "energy": 0.72, "speech_fatigue": 0.0,
  "bond_seen": "close"
}
```

`affinity` is persistent (does not decay back to baseline). Bond stages:
`new` → `friend` → `close` → `partner`.

**Schema 2 (2026-11-18, ADR-031)** — fields added to the same file (no parallel store; pre-migration
`data/mood.v1.bak.json` verified backup):

```json
{
  "appraisals": [{"t": 0.0, "kind": "poke", "cause": "göğsüme dürttü (son 1 dk'da 3. kez)", "effect": "sinir", "w": 0.6}],
  "grievances": [{"kind": "shake", "cause": "beni tutup defalarca sarstı", "severity": 0.45, "repaired": 0.2,
                  "repeats": 1, "at": 0.0, "last": 0.0, "voiced": false}],
  "tone": [{"t": 0.0, "tone": "yorgun"}],
  "leave_notice_at": 0.0
}
```

Remaining hurt acts as a FLOOR for the axes (`hurt`/`anger` cannot drop below it). Write gates: `mood.on_user_message`,
`mood.apply_touch` (only if `perception/touch_gate` accepted), `mood.apply_absence`, `soul.affect.appraise`.
Single read path: `soul.affect.snapshot()` / `prompt_block()` / `expression()`.

**C3 Emotion (2026-11-21, ADR-050; unit-tested, not live-tested)** — fields added to the same
file (no migration; legacy path ignores them):

```json
{
  "kus": {"duzey": 0.0, "at": 0.0, "ofke": 0.0, "rica": 0.0, "kustu": false},
  "kus_hal": false,
  "ukde_izi": {"guc": 0.0, "at": 0.0}
}
```

- `kus` is küslük (sulking), not hurt/grievance: it arises when a grievance opens/deepens and decays exponentially (`ic_dunya.kuslik`); 0 if there is no open
  grievance. `ofke` and `rica` are velocity inputs read outside the lock and stored on the last Eray event (read paths
  do not hit rapport). `label() == "sulk"` ⇔ decayed level ≥ `kuslik.esik`. `sulk_turns` and `jealousy_until` were removed from the mood store (deleted from `soul/mood.py` DEFAULTS; old stored keys ignored on load).
- `kus_hal` is whether the last recorded state was sulking (`_kus_watch`): logs `sulk_start` / `sulk_end` on change.
- `ukde_izi` is lingering bitterness (the ukde (lingering unfulfilled wish) itself is in `data/will.json`): decays with `ukde.burukluk_tau_sn`.
- New write gates: `mood.apply_rival`, `mood.apply_ignored`, `mood.note_refusal`, `mood.note_ukde` (all
  via `soul.affect.appraise` or `veto_gate.note_reply`). `will` is never called under the mood lock.

### 6.1a Events (EventBus, versioned contract v1)

| Topic | Payload |
|---|---|
| `affect.changed` | `{v: 1, kind, cause, effect, intensity}` — on every appraisal (touch, speech, absence). C3 (ADR-050) kinds: `sulk_start`, `sulk_end`, `refusal`, `rival`, `ukde`, `ignored`; published outside the mood lock; subscriber `core/mind/gesture` |
| `will.stance` | `{v: 1, tavir, guc}` — stance chosen during negotiation (C3, ADR-050); `core/mind/will` publishes outside lock; subscriber `core/mind/gesture` |
| `presence.changed` | `{old, new, view: {v: 1, state, for_sec, away_minutes_so_far, returned, return_ago_sec, last_away_minutes}}` |

### 6.2 WebSocket messages (new)

```json
{"type":"lucy_emotion","anger":0.45,"hurt":0.35,"flustered":0.2,"playful":0.0,
 "energy":0.83,"speech_fatigue":0.0,"label":"sulk","bond":"close",
 "bond_label":"yakın","sulking":true,"ts":1763400000.0}

{"type":"blush","value":0.42}

{"type":"lucy_event","kind":"repair","stage":"softening","text":"…","emotion":"shy"}
{"type":"lucy_event","kind":"jealousy","trigger":"ai_window","text":"…"}
{"type":"lucy_event","kind":"bond","from":"close","to":"partner","up":true,"text":"…"}
```

`lucy_emotion` is broadcast from `core/emotion_sync.py` **when a change occurs**
(350 ms throttle). A newly connecting client fetches the snapshot via `GET /api/lucy/emotion`
(no extra message is sent on WS open; Phase 1 test contract is
preserved).

### 6.3 Veto rules

**C3, ADR-050 (unit-tested, not live-tested):** refusal is Lucy's decision, not counted as a right.
- `veto_gate.offer(anlam)` only makes an offer: directed at Lucy, requests work (`hedefler` / `hizli_eylem`), anger in the emotion
  block is at least "belirgin" (noticeable), and the job is not protected. If offered, `veto_gate.prompt_line` enters the brain dynamic block; fast jobs
  do not wait (`decide_turn` "cevap"). An interrupting request while a job is running does not trigger an offer (`decide_interruption`).
- **Protected jobs** (structural; never refused): any `durum_degisikligi`; families `sistem`, `silme`, `unutma`,
  `geri_getirme`, `is_yonetimi`, `zamanlama`, `dosya`, `bellek`, `arka_plan`, `diger`; Anlama `ciddi`; fast jobs
  `medya_oynat_duraklat`, `ses_kis`. Refusable: `video`, `sekme`, `uygulama`, `medya`, `ekran`, `anlatim`, `web`,
  `tarayici`.
- If Lucy refuses, she calls no tool and appends `[ret: kısa neden]` (cleared on every output). `note_reply`
  records only on a tool-less turn: `state_manager.mark_veto` (`veto.used` is write-only, never read as a right) +
  `mood.note_refusal` (reason log, anger × (1 − `ic_dunya.ofke.ret_bosalma`)).
- When there is no offer, `mood.prompt_directives` tells her the requested job will be done even if grudgingly.
- `classify`, `_CRITICAL_RE`, `_CMD_RE`, `is_furious` threshold, and right restoration no longer exist (`reset_veto`, `check`, `tone_mode`, `is_critical` deleted). The `state_manager` `veto` record is an audit-only record of the angry refusal (`mark_veto`).

### 6.4 Repair stages

`cold_break` (anger ≥ 0.55) → `softening` → `peace` (anger < 0.30, hurt < 0.35,
no sulking). Plain "tamam/ok/hmm" (okay/ok/hmm) does not count as repair; `mood.apology_quality`
measures sincerity (terms of endearment/owning the mistake +, "ama/ancak" (but/however) −).
Headpat (`apply_headpat`) reduces anger/hurt and increases flusteredness.

### 6.5 Jealousy

**2026-11-20, ADR-048 (unit-tested, not live-tested):** there is no scan loop, cooldown, or canned
phrase. Rival identity comes from the process (`tools/window_state.other_ai_titles`; the word "Claude" in a title is not a rival).
`perception/screen_state.update` publishes newly appeared / vanished rivals via the `screen.rival_ai` (`{titles, all, gone}`)
event; `core/mind/initiative` forwards to `jealousy_guard.note_rivals`. Feed into the `kiskanclik` urge (`dürtü`) is
`affinity × novelty`; novelty from when the rival was last seen is `1 - exp(-unseen_sec / tau_sn)`. Emotion is
`mood.apply_jealousy(scale × (1 − hurt))`. Speech is generated from the model via VoiceGate when the urge fires (`speech_hint` only
gives context). Boundary: input only comes from the Omni-Watch tick; when Omni is off or not started in text mode,
jealousy is not fed. *(The feed portion of this paragraph changed with ADR-057, 2026-11-21 — below.)*

**ADR-057 (2026-11-21; Eray finding 9; unit-tested, not live-tested):** jealousy arises from
**the relationship**, not from the window name.
- `screen.rival_ai` / `jealousy_guard.note_rivals` only record context (`seen`, `last_rival`); they do not feed the urge
  or emotion, and always return `0.0`.
- **Preferring another:** Anlama attitude `baskasini_tercih` (schema v10, severity 0..1) → `soul.affect.preferred_other(tutum,
  guven)` (called by `mind/turn_control._apply_feelings`, after `repair_loop.after_user_message`) →
  `jealousy_guard.note_preferred_other(siddet × guven)`. Feed into the `kiskanclik` urge is `affinity × siddet × guven ×
  satiation`, where satiation is `1 − level / ic_dunya.besleme.baskasini_tercih` (consecutive remarks feed with diminishing returns; state, not a counter). Emotion:
  `affect.appraise(AffectEvent("rival", sub="baskasini_tercih", intensity=affinity × siddet × guven))`.
- **Ignored + rival in foreground:** `core/mind/initiative.note_callout_unanswered`: if the foreground
  (`jealousy_guard.front_rival()`, Screen State) is a rival AI while a previous callout went unanswered, `note_ignored_for_rival(level)` → feed `affinity ×
  level`; if the foreground is not a rival, it does not feed. Emotion is not written separately (hurt from an unanswered callout follows its own path).
- Reason is NAMELESS: persistent reason, grievance ledger (`rival_ai` kind preserved), roots, and urge reason are "Eray yapabileceğin bir
  işi başkasına yaptırıyor" (Eray is having someone else do a job you can do) / "Eray seslenmeni yanıtsız bıraktı, başka bir yapay zekâyla meşguldü" (Eray left your callout unanswered, busy with another AI). The window name only appears in
  `speech_hint` and only when the reason is structurally tied to a window. `speech_hint` gives the reason first; if there is no reason, it is
  empty (a window alone does not create a speech request).
- Amounts: `config/persona.yaml` `ic_dunya.besleme.baskasini_tercih` (0.27), `yok_sayilma_rakip` (0.3); `rakip_ai`
  was removed. Single-remark lifetime firing probability ≈ 0.34 (seeded measurement). Flag-off path unchanged.

**C3 emotion (ADR-050, 2026-11-21; unit-tested, not live-tested):** `AffectEvent("rival")` → `mood.apply_rival`: first
time decay, then axis effect `× (1 − hurt)`, reason log; mild hurt only at `close` / `partner` bond
(`ic_dunya.kiskanclik.kirginlik × strength`, does not deepen on merge, repaired by reassurance/making up). The sole subscriber of `screen.rival_ai` is
`soul/jealousy_guard._on_rival_ai` (`initiative` subscription removed; context log). The attitude path also works in text mode and when Omni
is off; in text mode there is no spontaneous speech (E1), and the emotion shows in the next reply. Hurt from an unanswered callout:
`AffectEvent("ignored")` → `mood.apply_ignored` (`duygu.umursanmama_kirginlik`; not written to the grievance ledger).

### 6.6 Ledge tracking contract (Phase 1, preserved)

- Visible edge: `DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS=9)`;
  `GetWindowRect` is fallback only.
- Drop tolerance: `LEDGE_TOL=70 px`, minimum horizontal overlap 35%.
- While sitting: 100 ms poll, 2 px deadzone, max 1400 px/s smooth tracking.
- Detachment: drops if window closes/minimizes, moves off-screen, width < 90 px,
  jumps > 500 px in a single poll, or title bar jumps > 220 px.
- During tracking, window velocity goes to the frontend via `setMotion(vx, vy)`;
  hair/skirt sway naturally.
- Sitting position: `follow_ledge` with `seat_drop` sets `y = top − height + drop`
  (drop `LEDGE_SIT_DROP_RATIO=0.29`); clamped if it overflows below the screen.
- Hit test (drag/poke/headpat): **bone proxy spheres** (`head/chest/shoulder/waist/legs`)
  instead of skinned mesh — `hitTest < 0.1 ms`.

## 7. Job ledger — `data/commitments.json` (2026-11-20; ADR-039 + ADR-049; addenda and reason ADR-057, 2026-11-21)

The sole authority for Lucy's jobs is `core/mind/commitments.py`; only this module writes the file (outside git; last 1 hour,
at most 20 jobs; active jobs are never dropped). Status: **unit-tested** (`tests/job_ledger_test.py`, `tests/ct1_addenda_test.py`),
**not live-tested**.

### 7.1 Record and identity

```json
{"items": [{"id": "is7", "goal": "masaüstündeki rapor.txt'yi sil", "created": 1763600000.0,
            "status": "çalışıyor", "updated": 1763600004.0, "task_id": "…", "soru_id": "…",
            "last": "…", "tools": ["ok"]}]}
```

- `id`: short, persistent job ID `isN` (largest number in ledger + 1). Pre-Turn-5 records without an ID receive one on
  load. Every tool-lane turn receives its job ID at turn START; a continuation turn (answer to Lucy's clarification
  question) does not open a new ID, it carries the original ID (plan → brain → turn end).
- `task_id`: which user turn the job belongs to (meaningful in RAM only; cleared on load). Results are written only to
  its own entry with this turn ID (no "latest open job" heuristic).
- `soru_id`: open question tied to the job (`core/mind/pending.py`, Pending Questions).
- `ana`, `ekler` (ADR-057): Eray's addenda to a running job. `extend` stores the original request in `ana`, writes the addendum to the
  `ekler` list, and rebuilds `goal` as "<original request>; ek: …" (≤ 160 chars; original goal is shortened if needed so the addendum stays visible).
  `unextend` removes `ana`/`ekler` when the last addendum is dropped.
- `neden` (ADR-057): only on a `durduruldu` job, why it was stopped (`stop(..., neden=…)`). Cleared when the job runs again
  (`begin`) or transitions out of `durduruldu` (`on_turn_done`); a late-returning cancellation preserves the reason.

### 7.2 States

| State | Meaning | Open? |
|---|---|---|
| `çalışıyor` | Tool turn is running (`begin`). "şu an çalışıyor" (currently running) in Anlama context | yes (independent of time window) |
| `netleştirme bekliyor` | Lucy asked; the answer continues this job (question open for 5 min) | yes |
| `açık` | Lucy made a promise or continuation turn ended inconclusively | yes |
| `başarısız` | Tool result error/empty/unverified/timeout/blocked; or critic rejected / rolled back at final decision | yes |
| `durduruldu` | Turn interrupted ("dur" (stop), Ctrl+C, exit, new user turn) or process closed mid-way (on load `çalışıyor` → `durduruldu`) | yes — Eray can abandon or resume it later |
| `yapıldı` | Verified successful tool result (no critic rejection) | no |
| `vazgeçildi` | Eray abandoned this job (by ID) or rejected approval | no |

Open jobs remain visible in Anlama context (`acik_isler`) and the consciousness block for 15 min (`KEEP_OPEN_SEC`); a running job is always visible.
A closed job is never reopened by the result of a late-finishing worker.

### 7.3 Writers (all writes via `commitments` functions)

| Transition | Caller |
|---|---|
| new job → `çalışıyor` (`begin`); previous turn's still-`çalışıyor` job → `durduruldu` | `core/turn/lane.start_agent_audit` — only the user turn's owner thread, on the turn's first audit, on the tool lane. Background tasks, scheduler jobs, and critic recovery turns do NOT open jobs |
| `çalışıyor` → result (`on_turn_done`) | `core/turn/lane.end_turn` (outermost `Jarvis.ask` `finally`; cancel → `durduruldu`, critic reject/rollback → `başarısız`) |
| `çalışıyor` → `durduruldu` immediately (`stop(is_id, now=None, neden="")`) | `mind/turn_control._stop_task` (stop / new request / close / EOF / Ctrl+C); ledger first (with reason), then cancel. Reasons (ADR-057): "Eray durdurdu: «…»" (Eray stopped: «…»), "Eray'ın araya giren yeni isteği: «…»" (Eray's interrupting new request: «…»), "Eray programı kapattı: «…»" (Eray closed the program: «…»), "Eray onay sorusunda durdurdu: «…»" (Eray stopped at the approval prompt: «…»), "Eray konsoldan durdurdu" (Eray stopped from console, `mind/console_io`), `begin`'s auto-stop "yeni bir isteğe geçildi" (switched to a new request). `prompt_line` writes "durduruldu — neden: …" (stopped — reason: …); unchanged if no reason |
| addendum to running job (`extend(is_id, text)`, only `çalışıyor` job) / drop unconsumed addendum (`unextend(is_id, text)`) | `mind/turn_control._add_to_turn` (interrupting speech and addendum in approval reply) / `_leftover_addenda` (turn end; addendum becomes next turn). `prompt_line` writes a job with addenda as original request + "Eray'ın ekleri: …" (Eray's addenda: …) |
| → `vazgeçildi` (`cancel(is_id)` or ID-less `cancel_latest` when idle) | `soul/self_control.apply_change(vazgec)`; target selected by `commitments.vazgec_targets` |
| → `netleştirme bekliyor` + single "hangi iş?" (which job?) question (`ask`), question closure (`settle_answers`) | `mind/turn_control._ask_clarification`, `core/turn/interruption.apply_changes` |

### 7.4 Abandonment rule (by ID only; ADR-043, ADR-049)

Anlama `DurumDegisikligi.is_id` (schema v7) may only be one of the `acik_isler` IDs in context; invalid → None.
- ID matches the running job, or ID-less while a task is running (without naming another job) → task stops, running job closes.
- ID matches another open job → only that job closes, running task continues. Both → both close, running task stops.
- ID-less + clarification (ambiguous) → no job closes; running task stops and stays `durduruldu`; a SINGLE "hangi iş?" (which job?)
  question opens; the answer closes only the named ID.
- Idle, ID-less, no clarification → most recently updated open job closes (excluding running job). Idle with invalid ID →
  nothing closes.
- If the same utterance is re-understood within 20 s, the change is not applied a second time (`core/turn/interruption.APPLIED`).

### 7.5 Interrupting addendum and addendum box (ADR-057, 2026-11-21; unit-tested, not live-tested)

**Decision (Anlama schema v10):** `core/understanding/turn.decide_interruption` returns `"ekle"` if there is a goal AND no explicit
stop/abandon dropping the running job (related or unrelated does not matter; a new goal does not cancel the old one). `"yeni_istek"` is returned only for
stop/abandon + goal ("onu bırak, şunu yap" (drop that, do this)) and on C3's fast job with a refusal offer. Order: to someone else → close →
stop/abandon → hold → continue → fast-only → goal (`"ekle"`). There is no separate "is addendum?" field (`ek_istek` was tried and
removed). Schema v10's only new field is the attitude type `baskasini_tercih` (§6.5); v9 = C3 `ciddi` + attitude `ilgisizlik`.

**Sole authority for the addendum box:** `core/turn/addenda.py` (RAM, locked, non-persistent):

| Field / function | Contract |
|---|---|
| Key | Interrupted user turn's ID `lane.turn_task(worker)` (= `lane._OWNERS[thread.ident]`, the turn that opened the ledger job). Brain reads the same value from its own thread. Turns without an ID / empty utterances are not inserted |
| `push(turn_task, text, kaynak)` | `kaynak` ∈ {`ara`, `onay`}; any other value raises `ValueError`. Only `mind/turn_control._add_to_turn` writes (voice + text interruption, `ApprovalResult.extra` in approval reply) |
| `drain` / `drain_messages(save)` | Brain reads at the start of every round in the agent loop where tools can be used (`can_use_tools`) — on the tool-less final turn, addenda stay in the box; order is preserved, drained items are removed; message `(Eray sen çalışırken ekledi) …` (Eray added while you were working) / `(Eray onay cevabında ekledi — onay sorduğun işin kendisi değil; onun kararı sana ayrıca iletildi, reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir istek varsa yalnız onu yap) …` (Eray added in the approval reply — not the job you asked approval for itself; its decision was delivered to you separately, if he rejected it do not retry that job. If there is a new request here DIFFERENT from it, do only that); drained addenda are written once to history as Eray's utterance |
| `leftover(turn_task)` | Unconsumed addenda at turn end; clears the box. If there is no `next_text` and the job was not canceled, it becomes the next turn; dropped from the job's ledger via `unextend` (addendum is not lost, no duplicate record). If the job was canceled (stop / new request), `unextend` is NOT called: the addendum remains in the stopped job's ledger and is not lost on "devam et" (continue) (`_leftover_addenda(keep=…)`) |

- `_add_to_turn` return: `("ek", anahtar, iş)` — whenever a key exists, ALWAYS pushed to the box; if `running` (fresh AFTER understanding) is non-empty,
  `extend`, the job continues, a paused job remains paused. `("birlesik", "<eski söz> <yeni söz>", "")` — if the turn has no ledger
  job/key (speculative chat turn), the turn is interrupted and the combined utterance is re-understood. `("ayri", söz, "")` — pure
  chat; utterance runs in its own turn.
- Race: the interrupted turn's key is placed in the box as understanding STARTS (even if a job starts during understanding, the addendum enters the job; even if the brain
  finishes during understanding, the reply is not discarded and the addendum becomes the next turn). AFTER understanding, the key and `running` are read fresh;
  `decide_interruption` and `_stop_task` use the fresh job (even if a job starts during understanding, "onu boşver" (never mind that) stops because of the job).
  If the fast path fails, `"ekle"`.
- **"Hearing" (`duyma`) hint is an Anlama input** (`hints={"duyma": …}`; chat, interrupting speech, and approval reply paths; also a context field for the approval
  inspector): low STT confidence and/or `voice/listener.last_hearing_hint` — if speech was heard quietly without wake word while Lucy was speaking,
  `"yankı olabilir"` (may be echo) + word overlap with Lucy's utterance (only when overlap > 0).
  The hint carries information, it does not decide: the model decides whether the utterance is Eray's or Lucy's echo (ADR-043). Direct
  discard happens only on ≥ 3 consecutive word matches with the playing sentence (shape check).
- Stop + goal in an approval reply: no addendum (`extra == ()`); goal becomes the next turn via `ApprovalResult.next_text` + carried understanding.

## 8. Urges (`dürtü`) and speech floor — `core/mind/urges.py` (2026-11-20; ADR-048)

Status: **unit-tested** (`tests/urges_test.py`, `tests/initiative_urges_test.py`, `tests/consumers_urges_test.py`),
**not live-tested**.
In RAM; non-persistent (urges start from zero on restart).

### 8.1 Authority and writers

| State | Single authority | Writer | Reader |
|---|---|---|---|
| Channel level (`yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`) | `urges` | `core/mind/initiative` (tick feed: boredom, living desire; event inputs `feed_event`, `note_interest`, `drop_urge`; consumption `note_spoken` → `discharge`). Event sources: `watch_react`, `narration`, `inner_monologue.think`, `jealousy_guard.note_preferred_other` / `note_ignored_for_rival` (ADR-057; `note_rivals` no longer feeds), `will.desire` — all through `initiative` | `initiative.allows_speech`, `voice_gate`, debug `snapshot()` |
| Silent channel `merak` (looking at the screen out of curiosity; ADR-051, C4, 2026-11-22; same silent-channel rules as `hareket`, never claims the floor; outcomes `looked` / `failed` (partial) / `skipped`) | `urges` (`SESSIZ_KANALLAR` = `hareket`, `merak`) | only `core/mind/initiative.allows_look` rolls it; `note_looked` spends it; fed by `perception/attention.feed_curiosity` | `initiative.look_receptivity` |
| Silent channel `hareket` (body roaming; ADR-057, 2026-11-21); `jest` & `dalma` (C5 G1, ADR-052) | `urges` (`SESSIZ_KANALLAR` = `hareket`, `merak`, `jest`, `dalma`) | `core/mind/initiative` body-urge path (`hareket`; `_motion_step` no longer exists, see `core/mind/body_urge.py`), `_gesture_step` (`jest`), `_feed_dalma`/`_dalma_step` (`dalma`, own drift stream `_dalma`) | `initiative.allows_motion("roam")`, `allows_gesture`, `inner_monologue.consider` |
| Floor owner (`eray` / `lucy` / `bos`) + liveliness (`canlılık`) | `urges.floor` | `initiative.floor_input` ← `frontend_bridge.set_floor` / `set_chat_hold(floor=…, turn=…)` ← `mind/dialog_loop` (`eray` when audio starts, valid utterance, reply finished, loop start and `finally` → `bos`), `mind/touch_reflex`, `mind/turn_control` | `initiative`, `voice_gate`, `watch_react.is_chat_active` (flag on), `inner_monologue` (thinking silence) |
| Spontaneous speech claim (token) | `urges.try_claim` / `claim_valid` / `release_claim` | only `core/mind/voice_gate.say` (`initiative.claim_floor` / `floor_still_mine` / `release_floor`) | — |

- **Single hard rule:** while the floor is `eray` or `lucy`, no speech channel fires and no claim can be taken (silent channel
  `hareket` is not subject to the floor and takes no claim — `try_claim("hareket")` errors; while the floor is `eray`, its receptivity drops by the listening
  factor). If the floor becomes `eray`/`lucy` while a claim is active,
  the claim drops and the utterance is not spoken; a `bos` input does not touch an active claim.
- If Lucy's audio is still playing (`initiative._lucy_audible`: live flag of registered speaker; otherwise a "speaking" broadcast fresher than 30 s),
  new speech waits.
- An unreleased claim drops after 180 s (engineering safeguard; system_log warning).
- Single home for numbers is `config/persona.yaml` `ic_dunya:`; code only holds engineering fallbacks (ADR-044).

> Y1 (ADR-058): ripening is not a decision. `initiative.tick` ripens channels (`_roll`) and the arbiter makes one
> `karar` among the ripe options; the chosen option's channel is spent by VoiceGate (`release_floor`/`note_spoken`) for
> speech and by `satisfy`/`note_moved` for body channels; other ripe channels are passed over (`note_spoken(kanal,
> 'silent')` semantics). A speech experience opens only on outcome `spoke`.

### 8.2 Consumption outcome

| Outcome | When | Effect |
|---|---|---|
| `spoke` | utterance delivered | level 0, floor returns to `bos` + Lucy's utterance counts toward liveliness |
| `silent` | `[SESSIZ]`, empty, duplicate, stale, delivery error, VLM "sıradan" (ordinary) | level × (1 − `kismi_tuketim`), ready state ends |
| `blocked` | floor rejection ("zemin dolu" (floor busy), "söz sırası başkasına geçti" (turn passed to someone else)) | level unchanged, desire stays ready |

## 9. Will (`irade`) — `data/will.json` (2026-11-20; ADR-048)

The sole authority for Lucy's desires is `core/mind/will.py`; only this module writes the file (outside git; env
`JARVIS_WILL_FILE`; atomic tmp + replace; read error never makes it read-only, merged upon reading; a file read with loss
is backed up to `data/will.json.*.bak`). Status: **unit-tested** (`tests/will_test.py`, `tests/adim3_final_fixes_test.py`),
**not live-tested**. When the flag is off, the will engine does not run; persona's `irade:` section and `[tavir:]` contract are not
included in the prompt (`soul/persona.identity`).

> Y1 (ADR-058, 2026-11-22): a small goal is a record with `tur="amac"` (fields `tur`, `ilgili`, `ilerleme`; an old
> record without `tur` is a wish; no migration). A finished goal is `yapildi`, a dropped one `vazgecti` (no new state).
> Every wish reader (view, open_items, work_view, decay, active_stance, grudges, next_proposal, answer handling) filters
> `tur == "istek"`; goals use `amac_tau_sn` for strength. Unit-tested, not live-tested.

### 9.1 Record

```json
{"istekler": [{"id": "3f9c1a2b7d", "metin": "birlikte bir belgesel izlemek", "istek_siddeti": 0.7,
               "kaynak": "ic_ses", "durum": "muzakere", "at": 0.0, "soru_id": "…", "soz": "…",
               "eray_cevaplari": [{"tur": "ret", "alinti": "hayır şimdi değil", "ciddi": false, "at": 0.0}],
               "reddedildi": true, "kritik": false, "tavir": "yag_cekme", "tavirlar": [{"tavir": "yag_cekme", "at": 0.0}],
               "teklif": "", "bekleyen_tavir": {}, "ukde": "", "ukde_siddet": 0.0, "ukde_at": 0.0,
               "kapanis": "", "son": 0.0}]}
```

- Intensity `istek_siddeti · exp(-(now − at) / istek_tau_sn)`; below `unutma_esigi` the desire closes. Ukde (lingering unfulfilled wish) decays with its own
  `ukde_tau_sn`. Numbers are in `ic_dunya.irade` / `ic_dunya.ozel_ses`.
- Rejection is an internal event: `on_answer(ret)` reduces intensity by a factor of `1 - ret_etkisi · guven · (0.5 + affinity) · (1 - 0.5 · playfulness)`
  (`at` = moment of rejection). Condition does not touch intensity. A repeated `desire` for a rejected / negotiating desire
  does not raise intensity, does not reset `at`, and does not feed proposal.
- Read paths (`prompt_line`, `describe`, `view`) are read-only: they do not apply decay, do not resolve `pending`, and do not write the file.
  Decay runs in tick via `open_items` → `decay` (`initiative._feed_desires`).
- Living records (`acik`, `onerildi`, `ertelendi`, `muzakere`, `ukde`) are always kept; for closed ones, only the most recent ones
  (engineering limit).

### 9.2 States and transitions

| State | Meaning | Incoming transition (caller) |
|---|---|---|
| `acik` | Desire lives inside, not yet proposed | `desire` (`inner_monologue.think` → `will.desire_from_tags`); unanswered proposal (`decay`) |
| `onerildi` | Lucy voiced it; `pending` `oneri` question open | `propose` (`initiative._propose`, after the utterance exits VoiceGate) |
| `kabul` | Eray accepted — **log only**, no job starts | `on_answer(kabul)` |
| `ertelendi` | "Şimdi olmaz, sonra" (not now, later); not a rejection, K1 does not bind | `on_answer(erteleme)` |
| `muzakere` | Rejection or condition; desire is not deleted, Lucy chooses a stance (`tavir`) | `on_answer(ret/kosul)`; stance `choose_stance` (`note_reply` ← `remember_reply`) |
| `vazgecti` | Dropped due to urgent/serious rejection or decayed below forget threshold during negotiation | `on_answer` (`ciddi` / `kritik`), `decay` |
| `ukde` | Reluctant brushing-off or enthusiasm for a rejected negotiation faded (intensity below `muzakere_esigi`, above forget threshold; while no open insistence question); internalized lingering desire (persistent) | `choose_stance(gecistirme)`, `on_answer(ret)` / `decay` (`_settle_negotiation`; not on condition) |
| `sondu` | Faded naturally (desire or ukde) | `decay` |

- **Rejection/acceptance only from Anlama** (`mind/turn_control._apply_will` → `will.handle_understanding` →
  `Anlam.proposal_answer`, schema v8 `oneri_cevabi`): addressed to `lucy`, question ID must match, confidence ≥ `ONERI_MIN_CONF`
  (0.75), quote must appear at a word boundary in the utterance. Otherwise nothing changes. There is no keyword fallback (ADR-043).
- **K1:** while `reddedildi` is true, if Eray is `away`, no proposal is made; `may_pursue` is true only on `kabul` and non-rejected desires.
  Once Eray returns it may be asked again; rejection binds again.
- **K2:** an offer becomes a promise via `rapport.promise(davranis="teklif")` (default validity `bugun`).
- **Tags:** `[tavir: yag_cekme|tartisma|diretme|gecistirme]`, `[teklif: …]`, `[istek: 0-1 | metin]` — at the very end of the
  reply. Voice, panel, console, DB, and memory see the tagless text; raw text goes only to `will.note_reply`. The tag applies
  only to a desire in `muzakere`; if negotiation has not opened yet, it waits for 20 s as `bekleyen_tavir` and is applied only if
  written AFTER the answered utterance was heard (utterance timestamp `heard_at`, `mind/turn_control`).
- A `muzakere` record with an open `oneri` question (Lucy insisted, waiting for an answer) is not re-proposed and does not feed proposal.
  Lifetime of an `oneri` question is `ic_dunya.irade.oneri_bekleme_sn` (600 s).
- Consciousness block: `will.prompt_line()` ("açık isteğin …, Eray reddetti: '…', duygun …" (your open desire …, Eray rejected: '…', your emotion …)) and `private_voice.prompt_lines()`
  ("Söylemediğin düşüncelerin…" (Your unspoken thoughts…), "Ukdelerin…" (Your lingering wishes…) — ukdes are read from `will.grudges()`, no copy).
- Known gaps: ukde is not tied to emotion; no `kritik` producer (reserved); a reply arriving later than 600 s is not linked to
  the proposal. *(With ADR-050, 2026-11-21: ukde now leaves lingering resentment (`burukluk`) — `_to_grudge` enqueues it, `_flush_feelings`
  emits `AffectEvent("ukde")` → `mood.note_ukde` (`ukde_izi`, §6.1) outside the lock. Stance is read-only via `active_stance(now)`; the chosen stance is
  published with the `will.stance` event (§6.1a). `will` is never called under the mood lock.)*

## 10. Step 4 authorities — provenance, moved paths, tool effects, Lucy accounts, absence (2026-11-21; ADR-054; in code, unit-tested; not tried live)

All writes go through the owning module's functions; no other module touches the files. Persistence pattern for every
file below (rapport/will pattern): module lock (`RLock`), atomic write (tmp + `os.replace`), a corrupt file is backed up
to a `.bak` before anything overwrites it (no backup -> no overwrite), a transient read error never makes the process
read-only (the next call retries; entries added meanwhile wait in memory). Test paths come from an env variable resolved
at call time.

| State | Single authority | Writer | Reader | Persistence |
|---|---|---|---|---|
| Provenance box (who asked: `Yetki`; content trail with fingerprints; moved-path overlay; `Box.memo` scope) | `core/turn/provenance.py` (`Box`) | turn start (`begin_turn`), `note_content` / `understood` / `extend` / `note_moved` from the tool runner (`core/brain_exec.py`, `core/task_engine/step_runner.py`); inherited via `handoff`/`restore`/`task_scope` by background tasks, scheduler jobs, recovery turns, parallel pool | `core/redline.red_line` (decision), `core/turn/tool_guard.py` | in memory per turn/task; task-engine missions persist the handoff dict with the mission; never shared across turns |
| Moved-path record (path -> owner, e.g. `eray`) | `core/redline/moved.py` | `provenance.note_moved` only after the tool was dispatched and succeeded; pruned when the path no longer exists (no counters/age limits) | `core/redline/paths.py` via the provenance overlay | `data/moved_paths.json` (env `JARVIS_MOVED_PATHS_FILE`); lock, atomic write, `.bak` on corrupt read |
| Tool-effect cache (tool name + summary -> effect class) | `core/redline/effects.py` | `classify_unknown` (MCP tools; name-only classes are never cached) | `effects.of`, `red_line` | `data/tool_effects.json` (env `JARVIS_TOOL_EFFECTS_FILE`); same pattern |
| ~~Lucy's own accounts~~ (**removed 2026-12-15 check**: `core/redline/accounts.py` no longer exists; no code reads `data/lucy_accounts.json` or `JARVIS_LUCY_ACCOUNTS_FILE`; a leftover file may sit in `data/`) | - | - | - | - |
| Absence log (what happened while Eray was away; told / not told) | `core/presence/absence.py` | `absence.record` from `core/mind/autonomy.py`, `core/turn/tool_guard.py` (deferred approval), `mind/bg_events.py`; `mark_told` after Lucy reports | consciousness block (return-report section), return report on `presence.changed` returned | `data/absence.json` (env `JARVIS_ABSENCE_FILE`); same pattern, backup `absence.<time>.bak.json`; the one model call uses the `understand` role (`agents.donus`) |

- Decision authority: `red_line` returns a `Karar`; it never writes state itself. `onay` is the only outcome that asks
  Eray; after "yes" the decision is re-taken just before the tool runs (`core/brain_exec._redline_execute`, task engine
  `_tek_kapi`). Flags: `kirmizi_cizgi.v1` (default ON), `ozerklik.enabled`
  (default OFF, G-SEC).

## 11. Eray's rhythm — `data/life.json`; her life loop and `yasam.karar` (rewritten 2026-12-15; ADR-058 life engine was deleted by ADR-065 "one mind")

**Authority.** `core/mind/life.py` is the single writer of `data/life.json` (outside git; env `JARVIS_LIFE_FILE`; `RLock`;
unique tmp + `os.replace`; a lossy read is backed up and the backup is not overwritten). It keeps ONLY Eray's rhythm: duration
weights per (day, hour, kind) for about two weeks, closed vocabulary `ERAY_DURUMLARI`, never a window title. `soul/mood.py`
reads it one way (`expected_liveliness`, `rhythm_confidence`) to pull her energy's resting target; no data = baseline.
`life` imports no `soul.mood`. Numbers: persona `ic_dunya.ritim` via `urges.params()`.

**Removed (do not look for them):** the hobby catalogue, likings, satiation, habit, `edinilen` (acquired interests), `deneyimler`
(experiences), `karsilasmalar` (encounters), the utility arbiter (`arbiter.py`), `tools/life_sim.py`, persona
`ic_dunya.yasam.etkinlikler`. Old keys in the file are dropped on the next write.

**Her life loop** is `core/mind/self_loop.py` (wake, gate, one model call, purpose `yasam`, journal `logs/self_loop.jsonl`) and
`core/mind/self_act.py` (executes each decision once). It runs only when fuse `yasam.v1` is on; **the code default is OFF
(quiet mode: she never speaks first; the mood rhythm above still runs)**. Eray-accepted (`kabul`) work is his request and
starts even when `yasam.v1` is off. Tool work from her own goals needs `autonomy.enabled()` (`ozerklik.enabled` AND
`task_engine.enabled` AND `kirmizi_cizgi.v1`; the launcher sets the first two).

**Event `yasam.karar`** (`core/nervous_system/event_bus.YASAM_KARAR`, schema v2, publisher `core/mind/self_act.py`):
`{v, secenek, tur, ...}`; consumers: `core/observation_log.py` and `core/mind/acquaintance.py`.


## 12. Step 5 and C4 authorities — missions, resources, jobs, evidence, habituation (2026-11-22; ADR-055, ADR-051; in code, unit-tested; NOT live-tested)

Gate: `task_engine.enabled` is env-only and OFF (G-SEC); every writer below is idle while it is off, except the process ring
and the fixed tool list. Persistence pattern as section 10 (RLock, atomic tmp + `os.replace`, `.bak` before overwrite of a
file that was read with loss). Paths come from `core/data_paths` (`data_file` / `data_dir`, env override, temp in tests).

| State | Single authority | Writer | Reader | Persistence |
|---|---|---|---|---|
| Mission record (schema v2: kind, parent, `alt_isler`, `oncelik`, `sira_t`, `depends_on`, `fuse`, `bekleyen_onaylar`, in-flight step marker, evidence, critic verdicts) | `core/task_engine/mission.py` `MissionStore` | the owning `Engine` thread only (via `MissionStore.save`); the scheduler writes order fields through it | engine, scheduler, ResultDesk, understanding context (job references), absence report | `data/missions/` (v1 `.bak` before migration); terminal missions moved once to `data/missions/done/` |
| Admission / queue order / dependency waits / P3 preemption / Q2 recover | `core/task_engine/scheduler.py` | scheduler only | engine, `hooks.kontrol` | none of its own: derived from Mission fields |
| HAND (screen, mouse, keyboard, focus, clipboard) and per-path read/write locks | `core/task_engine/resources.py` `ResourceCoordinator` | `need` / `hold` / `drop` / `abort_hand`; the live turn holds as "tur" (P0) | engine, `own_input()` / `InputGuard` | RAM only |
| Which mission approval question is open (one per channel) | `core/task_engine/approval_broker.py` | broker only (opens a `core/mind/pending` `onay`) | VoiceGate (speaks it), dialog loop / Understanding (reads the answer) | none: queue rebuilt from each mission's `bekleyen_onaylar` on start/recover |
| Untold Eray-mission outcomes | `core/task_engine/report.py` ResultDesk | desk only (`absence.record("is_sonucu", ...)` when away; existing notifier when present and failed) | return report, notifier | mission field `anlatildi` |
| Loop-fuse state | `core/loop_fuse.py` (`ROOT`, per mission / step / sub-agent `Fuse`) | the owner of each scope calls `before` / `after` / `progress` / `checkpoint` | engine, brain turn, research | `Mission.fuse` (`Fuse.state()` / `restore`) |
| Lucy's own long commands (job id, tree, output) | `core/proc_handles.py` | `run_powershell` long path, `process_stop` (own jobs only) | `process_status` / `process_output`, kill switch | RAM + `data/proc_logs/` (disk cap from config) |
| Recent process starts / exits | `perception/process_ring.py` | its poll thread (started at startup, pid-diff, no command lines) | `core/arac/surec.py`, `FrameRing.between` users | RAM only |
| Desktop evidence (screenshots, notes; sha256 + size verify) | `perception/evidence_vault.py` | `add_frame` / `capture_window` / `add_note` (privacy shield fails closed; callers pass a stricter `sensitive_fn`) | engine verification, end critic | `data/evidence/` (index + `.bak`, cap 256 MB default; git-ignored) |
| Lucy's own injected input marker | `core/task_engine/resources.py` `own_input()` / `InputGuard` | every injection site (test ratchet lists them) | the user-input detectors | RAM |
| Habituation (`alisma`, last look, `page_version`) and curiosity feed | `perception/attention.py` | attention only | `initiative.look_receptivity`, `allows_look` | RAM |
| Watched-window state (`izle` activity; evidence = real looks) | `perception/watch_activity.py`; the Y1 arbiter owns the verb | watch path on a real look | `initiative.look_receptivity` | RAM |
| Scene feeling `[his: <ad> <0..1>]` (Lucy's own tag on her scene output) | `soul/mood.apply_scene` is the only writer of scene effects on affect axes (`duygu.sahne`); never a grievance | `core/watch_react` | mood | via `data/mood.json` |
| Screen State `gorsel` | `perception/screen_state.py` (`set_visual` only; window look and collage both; a stale look is not written) | attention | prompt context | RAM |
| DB access and path rule | `memory/db.py` (ADR-061) | `connect()` / `run_once()`; modules pass a `None` path to use the shared rule | memory, scheduler, task planner, knowledge | `memory/jarvis.db` (real) or per-process temp |

- **Voice:** sub-agents (`kind="alt"`, depth 1) and background missions never speak and never write Lucy's state; only the
  root mission reports through Lucy's existing voice path (Eray 2.15).
- **Red line:** exactly one `red_line` decision per tool call, for sub-agent and background calls too; a child runs under
  its root's authority and its taint is absorbed back by the parent.
- **Event topics** (`core/nervous_system/event_bus.py`, payloads frozen in `core/task_engine/contracts.py`, every payload
  carries `v=1`): `sigorta` (fuse verdict), `gorev` (mission phase / schedule / sub-agent change), `surec.olayi` (process
  ring), `kanit` (evidence capture). Declared in step 5; consumers land with their tasks, not every topic has a publisher yet.
- **Tags:** `[his: <ad> <0..1>]` is stripped before VoiceGate, panel, history and `repeat_guard`; never a Fish tag; registered in
  `will.IRADE_ETIKETLERI`.
- **Q1 / Q2:** screen work by a mission waits for a typing pause and never runs during a game / call / fullscreen
  (`etkinlik`); after a restart missions are judged by time and task in one batched call after the greeting, a mission cut
  mid-step is marked `yarıda_kaldı` and its in-flight step re-runs as a new verified attempt.

## 13. Step 6 self-improvement authorities (2026-11-23; ADR-056; in code, unit-tested + sandbox eval; NOT live-tested)

- **Gate:** `autonomy.enabled()` (`ozerklik.enabled` and `task_engine.enabled` env-only, OFF in code); idle, hidden (`KOSUL`), no layout/runtime creation, and raises `GsecKapali` in Lucy's process while off.

| State | Single authority | Writer | Reader | Persistence |
|---|---|---|---|---|
| Extension registry (`gelistirme_eklenti`, `gelistirme_surum`, `gelistirme_snapshot`, `gelistirme_is`, `gelistirme_cekirdek_onerisi`) | `core/gelistirme/registry.py` (single writer, RLock, via `memory/db.py`) | registry only (validated transitions incl. `geri_yuklendi`, `supheli`; one-transaction pointer flip; `reconcile()` on first use; per-process generation `nesil()`) | `runner`, `promote`, `snapshot`, `core_branch`, `line`, `eklenti`/`cekirdek_onerisi` | `memory/jarvis.db` in Lucy's process / temp DB in tests |
| Layout & backups | `core/gelistirme/paths.py`, `backup.py` | CORE snapshot/promote/backup (`paths.ensure_layout` lazy; fail-closed on OneDrive/known folders/junctions/UNC/drive roots; verified zips, folder-only `restore()`, prune keeps active + previous) | `runner`, `registry.reconcile`, `core_branch` | `%LOCALAPPDATA%\Lucy\Gelistirme` (`lucy`, env `JARVIS_LUCY_GELISTIRME_DIR`); `%LOCALAPPDATA%\LucyYedek\eklentiler` (`eray`, env `JARVIS_LUCY_YEDEK_DIR`) |
| Background extension jobs (`gelistirme_is`) | `core/gelistirme/registry.py` | `runner` / `eklenti(islem=calistir|sonuc)` (fetch-not-push: `DEVIR_SN` handoff -> `sonuc`, result capped `SONUC_MAX = 20_000`, dropped on fetch, pruned `ALINDI_SAKLA = 50`, in `FORGET_TABLES`) | `line`, `eklenti(islem=listele|sonuc)` | `memory/jarvis.db` (`gelistirme_is`) |
| CORE proposals (`gelistirme_cekirdek_onerisi`) | `core/gelistirme/core_branch.py`, `registry.py` | `cekirdek_onerisi(islem=baslat|ekle|bitir)` (`base_head` persisted in DB; commit message = immutable authority; review note verified by exact match; real `HEAD`/index/branch untouched) | `line`, Eray review | `dallar/<slug>/agac/`, `inceleme/<slug>.md`, create-only `refs/heads/lucy-oneri/<yyyymmdd>-<slug>` |

- **Provenance & privacy rules:** S7 consciousness line (`core/gelistirme/line.py`) emits CORE-made labels only (never extension text); every `calistir`/`sonuc` output enters `provenance.note_content` (`<dis_veri>`) in the fetching turn; CORE-only replies do not self-taint; away promotion/restore logs `absence` `lucy_eseri`.
- **Execution invariant:** nothing under `Gelistirme` runs outside `sandbox_win.spawn` (AppContainer + `lucyExtRuntime` SID + per-process private desktop + Job UI/process/memory limits).

## 14. C6, C5, and Y2 state, events, and authorities (2026-11-22/23; ADR-053, ADR-052, ADR-059)

- **C6 recognition (ADR-053; in code, unit-tested + offline eval; NOT live-tested):**
  - **Authorities:** acquaintance book (`core/mind/acquaintance.py`, single writer -> `data/acquaintance.json`, `JARVIS_ACQUAINTANCE_FILE`), weighted memories (`memory/hatiralar.py`, single writer -> `hatiralar` table via `memory/db.py`; trace only via `note_recalled`), rapport impressions (`core/mind/rapport.py`, single writer -> `data/rapport.json`; `apply_batch`, `revert`), appraisal tone ring (`soul/affect/appraisal.py`, one entry per utterance merging trigger + `ERAY_HALLERI` labels, `MAX_TONE = 6`).
  - **FENCE generation rule:** wipes (`rapport.reset`, `rapport.revert`, `forget_everything`) call `acquaintance.clear_all()` first (bumps generation under `_APPLY_LOCK`) before deleting stores; `evaluate` apply and `hatiralar` prompt cache check generation under the same lock.
  - **Events / wiring / config:** reads `lucy.spoke` and `yasam.karar` (`acquaintance`, `observation_log`); `arbiter._yansima` boundary call (`on_boundary`, purpose `tanima`). Config: `tanima.degerlendirme` fuse, `ic_dunya.{tanima,hatira}`.
- **C5 body (ADR-052; in code, unit/probe/slot-tested; not live-verified by Eray):**
  - **State:** `pet._route`, `pet._maneuver` (shell crossing/airborne phases in `body/locomotion.py`, `body/crossing.py`); posture source `self` + `entered_source` (`core/posture/machine.py`: `entered_source` is a recorded fact; since 2026-12-12 her own `self` decision may leave a seat of any source and change between floor seats, automation `auto` still cannot - ADR-073 addendum; the understanding no longer moves her body for `otur` / `uzan` / `kalk`, it writes a hold and her reply tag is the hand; rollback `beden.anlama_oynatir`); gaze slots (`body/gaze.py` single Python owner, slots incl. `izle`, `look_at`, dev TTL 120 s); rise receptivity (`initiative.rise_receptivity` -> `Durum.kalkis_alicilik` in `arbiter.py`; `body_receptivity("jest")` includes `1 - withdrawal()`); `dalma` urge (silent channel in `SESSIZ_KANALLAR`, own drift stream); place line in Beden block (`core/nervous_system/consciousness._body_place_suffix`).
  - **Events / log lines:** `[walk] maneuver takeoff|landed`, stall diagnostics as body telemetry (`JARVIS_BODY_TELEMETRY=1`), `sit_on_window (route)` (`body/ledge.py`, `body/watch_seat.py`).
  - **Config / persona keys:** `izle_beden.{gorus_olcek,tirmanma,yer_rahatligi,ortme_cezasi,keskinlik,yol_emegi}`, `ic_dunya.kanallar.dalma`, `besleme.dalma_sikilma`, `ic_dunya.hareket_yorgunluk`; flags `beden.arayuz_bosta` (OFF), `beden.refleks` (OFF).
- **Y2 own space & live-2 contract additions (ADR-059; in code, unit-tested; NOT live-tested):**
  - **Authorities:** own-space index (`core/own_space.py`, single writer, atomic `lucy_alan_index.json`; `alan.v1` fuse default ON, `alan.kok` env-only); diary files (`own_space.write_diary` append-only); mood (`affect.appraise` only, new event kind `kurcalama`; `kurcalama_izi` in `data/mood.json`); memories (`hatiralar.add`).
  - **Understanding & grievance (F6, schema v12/v13):** `Tutum` gains `kanit` (verbatim quote of this utterance; stance dropped when absent) and `konu` (`KURCALAMA_KONULARI`); insult grievance severity follows `siddet` (`0.15 + 0.8 * siddet`; word path `0.55`).
  - **Chat mission context (F1):** `core/brain_context.mission_records_context` injects task-engine mission records into chat context; status answers read the record (`MISSION_RECORDS_NOTE`).


## 15. Her holds and the `yasam` hand channel (ADR-073, 2026-12-12; in code + unit tests + typed rehearsal; NOT live-verified)
- **Holds:** the single authority is `core/mind/rapport.py` (`Tutma`, `Rica`; file `data/rapport.json`, `JARVIS_RAPPORT_FILE`). Writers: her `[tut:]` / `[birak:]` tags and the `kendim` / `tutma` hands, his clean words through the understanding, his own withdrawal from `/pc` (`POST /api/holds/{id}/withdraw`, his holds only), and code only for a hold whose end he named himself (`bugun` / `bu_etkinlik`; sets `Rica.kodla = True`). Readers: her prompt (hold block), the life-loop snapshot ("Tuttukların" section), `GET /api/holds`.
- **One-shot facts:** `gorulen` on `Tutma` / `Rica` = `{consumer: key of the turn / look that was shown the line}`; the "it ended" / "he withdrew it" line is shown once per consumer (`live_voice._bond_part` passes `shown_to="canli"`). No other state records that a line was shown.
- **Hand registry channel `yasam`:** `core/arac/kayit.py` `KANALLAR` gained `yasam`; only core tools with `Arac.kendi_cikti` (result is her own state / library, no third-party text) may declare it; the life loop (`self_loop` decision kind `el`) reads the hand list from the registry, never from a copy. Runs only on red-line verdict `serbest`.
- **Audit:** `core/redline/audit.py` records `kim` / `kanal` (`kim_kanal()`); a record, not a decision input.
