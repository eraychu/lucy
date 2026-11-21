# Y1 — Life engine: Lucy chooses by utility, not dice; she has her own likes, habits and goals (design)

> Date: 2026-11-21.
> Frame: vision §8C (**the source of this slice**), §6, §7, §8, §8A, §8B, §9, §17; `docs/ERAY_VIZYON_VE_KARARLAR.md` §2.2,
> §2.3, §2.7, §2.14; ADR-044 (aliveness: no clock/quota/counter/temperament), ADR-048 (urge engine + floor + will),
> ADR-050 (C3 emotion), ADR-057 (CT1: `hareket` silent channel, `body_urge`, `destinations`), ADR-037 (Life Cycle v1:
> Agenda + interest model — accepted, not implemented), ADR-017 (Agenda / Body Director — proposed), ADR-046 (G-SEC,
> universal capability, three red lines), step 4 design (`autonomy`, `red_line`, `Yetki`).
> Planned ADR: **ADR-058** (its draft is at the end of this document; it is written into
> `docs/ARCHITECTURE_DECISIONS.md` once the step 4 agent finishes its work).
> Name note: "Y1 Life engine" (Turkish "Yaşam motoru") must not be confused with the "Y1 map / Y2 sandbox" rows of the
> capability acquisition track in the roadmap; in documents it is always referred to by its full name ("Y1 Life engine",
> "Y2 Own space").
> **Eray's instruction (2026-11-20 night, 2026-11-21):** "tam yetki — soru sorma, onay bekleme, durma; yarım iş
> bırakma." (full authority — don't ask questions, don't wait for approval, don't stop; don't leave work half-done.)
> The "Claude decision" items below are Claude's under this authority and are written in ADR-058 as reversible. Each of
> them carries a "cost if wrong" note. Only the decisions that Eray alone can make are at the very end, with their
> defaults.

## Goal and why

- **Eray (2026-11-21):** "Olasılıklar rastgele gerçekleşirse doğal olmaz. Oyunlardaki Utility AI gibi bir şey şart; daha
  iyisi varsa onu kullan." (If the possibilities happen at random, it won't be natural. Something like the Utility AI in
  games is a must; if there is something better, use that.) Daily routine and goals should be sprinkled in; Lucy should
  have small activities she likes according to her personality, which change, grow and shrink over time. **These are
  examples, not rules; the possibilities must be unlimited.**
- **How Lucy decides today (the code was read):**
  - Each urge channel (`core/mind/urges.py`: `yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`, the silent
    `hareket`) carries its own level and rolls its dice **independently**: `p = 1 − exp(−k · düzey · alıcılık · dt)`.
  - `core/mind/initiative.py` `tick()` tries in a fixed order: seslenme (calling out) → kıskançlık (jealousy) → iç ses
    (inner voice) → öneri (suggestion) → anlatım (storytelling) → gezinme (wandering) (`_motion_step`); **the first one
    that fires wins**. The watch comment comes through its own event path from `core/watch_react.py`, the gesture from
    `core/mind/gesture.py` at a 20 s interval.
  - Result: the options are **not compared** with each other. When Lucy is bored while Eray is writing code, the "call
    out" die and the "wander" die know nothing of each other; a more suitable option such as "withdraw to a corner and
    watch", "raise an eyebrow and look" or "do nothing" cannot be weighed. The order itself is a hidden priority table.
    The question "Neden yürüdün?" (Why did you walk?) has no recorded answer.
  - Lucy has no hobby of her own, no changing likes, no habit, no goal (inventory #16 "Personality evolution — None",
    #20 "Lucy's own activities — None"; the persona only says "bazı şeyleri seversin" (you like some things)). ADR-037
    proposed an interest model and a light Agenda; it has no code.
- **Target scene (vision §8C, examples):** Lucy gets bored; if Eray is writing code, instead of interrupting him she
  walks to the empty left screen or thinks about one of her memories; if Eray is idle, she teases him. If asked, she
  says "sıkılmıştım, sol ekran da boştu" (I was bored, and the left screen was empty too). If she likes messing with Eray
  and Eray laughs, this liking grows; if Eray snaps at her every time, it fades. In the evenings, when Eray opens a game,
  Lucy's energy has gone up; because this is a habit, not a clock. If she has decided to learn something, this goal
  affects her choices.

## Goals / non-goals / anti-goals

- **Goal:**
  - **H1 utility arbiter:** every action Lucy takes on her own (words, body, expression, drifting into her memories, her
    own work, nothing) is scored and chosen in a single place, on the same scale. The urge engine is an input; it is not
    thrown away. Perceptual looking and inner thinking are processes parallel to the action; they are inputs to the
    choice (K2).
  - **H2 explainability:** every spontaneous decision has a recorded, number-free, Turkish reason; Lucy tells it when
    asked.
  - **H3 continuation and "nothing":** she does not drop what she is doing halfway and jump; "doing nothing" is a real
    option.
  - **H4 variety among close scores:** she does not always do the same thing in the same situation, but a distant,
    low-scoring option is never chosen.
  - **H5 her own life:** an extensible activity catalog that arises from the persona; likes that grow/shrink with
    experience; acquiring new interests; daily rhythm as habit (energy follows Eray's day); small goals.
  - **H6 extensibility:** C4 (looking, watching), C5 (corner/middle, chasing the cursor, hanging over, eyebrow), steps
    4–5 (her own work, hands), Y2 (her own space) plug in by registering new **verbs** and **options**; the arbiter core
    does not change.
- **Non-goal:**
  - new body geometry, new animation, frontend changes (C5);
  - perceptual looking at the screen itself (C4; the `merak` channel and `allows_look` are there);
  - turning on Lucy's own tool-using work live (G-SEC; `ozerklik.enabled` stays off until Eray's live test);
  - her own space (folder, diary, archive — Y2);
  - learning impressions from Eray's reaction (C6), emotionally weighted memory (C6).
- **Anti-goals (if this happens the work has failed, even if it works):**
  - clock, quota, counter, "every N s", "at least N s apart", "at most N per hour", waiting time (cooldown), numeric
    temperament setting;
  - the time of day being a trigger ("it's 21:00 → watch a game");
  - ready-made sentences, ready-made reason text, pre-generated filler;
  - fake busyness: a "done" without evidence, choosing an activity that has no executor;
  - a bot or narrow rule written for a single scenario (code like "if Eray is writing code, go to the left screen");
  - a second timer/autonomy system (ADR-037/044: the arbiter is an extension of the `initiative` tick);
  - breaking the conversation floor (starting to speak while Eray is talking), bypassing the VoiceGate;
  - calling the LLM at every moment to ask "what should I do now" (the choice is local, 0 tokens).

## Approaches (considered)

| Approach | How it works | Plus for Lucy | Minus for Lucy | Result |
|---|---|---|---|---|
| **Pure urge (today)** | each channel an independent die; fixed trial order | simple, measured rhythm (ADR-048 seeded statistics) | options are not compared; hidden priority order; no "why"; no hobby/goal | **stays as input** |
| **Behavior tree (BT)** | a designer-written priority tree, condition nodes | predictable, easy to debug | behavior is hand-ordered rules (ADR-044); every new hobby needs a tree edit (§5A single-rule ban); "variety among close options" is not natural | rejected |
| **GOAP** | planner search with a goal + precondition/effect actions | finds a path to a multi-step goal | heavy for an instant "what now" choice; in multi-step work it clashes with the task engine (ADR-041, step 5; LLM planner) → a second planner authority | rejected (multi-step lives in the task engine) |
| **HTN** | hand-written task decomposition methods | structured multi-step work | the methods are scenario scripts (§5A); the same clash with the task engine | rejected |
| **Ask the LLM at every moment** | the model looks at the context and chooses what to do | looks the most "intelligent" | every decision is a call + latency (§19A waste ban; "10x tokens for 1%"); the rhythm is left to the model's whim; not measurable | rejected (LLM only for content and reflection) |
| **Utility AI (needs-based, IAUS)** | each option is scored by the **response curves** of components normalized from inner state; needs (Sims) and "smart object advertisements" generate options; weighted choice in the top band; continuation bonus; a "nothing" option | comparison, explainability, extensibility (new option = new advertisement), 0 tokens, can be built without counters | on its own it **cannot invent** a new interest; it does not plan multi-step work | **core of the chosen approach** |
| **Chosen: hybrid** | Utility AI arbiter (urges are inputs) + a general **verb** registry and an **activity** catalog (advertisements) + a single LLM **reflection** at a meaningful boundary (new interest, goal) + the task engine for multi-step work | each layer does its own job: timing from urges (natural rhythm), choice from the arbiter (0 tokens, explainable), learning and creativity from the model (rarely), work from the task engine | more parts; the curves and coefficients need tuning with seeded simulation | **chosen** |

**Why the hybrid is "better":** Pure Utility AI in games works on a fixed list of actions written by the designer;
Lucy's interests must be unlimited. In the hybrid, the options the arbiter weighs are not a fixed list: they grow as
general verbs (wander, tease, think, watch, dig into, write…) × open-ended topics (new interests acquired by reflection).
The urge engine provides the timing (ADR-048's measured, irregular rhythm is kept), the arbiter makes the choice, the
model brings novelty.

## Approach (chosen)

### 1. Three layers and their responsibilities

| Layer | What it does | Cost | Where |
|---|---|---|---|
| **Reflex** | from perception straight to the body (flinch, squint, head turn); no decision | 0 tokens, shell/perception | C5 (this slice only reserves the interface) |
| **Arbiter** | inner state + urges → option scores → choice → executor; explanation | 0 tokens, local | **Y1** (`core/mind/arbiter.py`) |
| **Brain** | the content of the chosen words; the plan of the chosen real work (task engine); reflection at a meaningful boundary | LLM | existing paths + Y1 `life_review` |

The choice is local. The model is called only (a) when producing the content of a chosen utterance, (b) when executing
a chosen real job (task engine) and (c) at a meaningful boundary, if there is new experience, in reflection.

### 2. Ripening is separate from deciding — the urge engine is an input

- **Claude decision K1 (Eray's full authority):** from now on, the probabilistic firing of an urge (`urges.should_fire`)
  is the moment of **"it comes to mind"** (a wish has ripened); **what to do** is decided by the arbiter. The urge
  engine, its math and its seeded statistics stay exactly as they are.
  - A speech option (`soz:<kanal>`) becomes a candidate only **when its own channel is ripe**: Lucy does not talk
    without something to say, and the frequency of spontaneous speech cannot exceed today's; but a ripened wish to speak
    can be met with a non-verbal option (expression, approaching, "nothing").
  - Body, expression, inner and own-work options become candidates on their own triggers (see §4 "trigger").
  - **Cost if wrong:** Lucy never talks "without wanting to"; if Eray wants her to talk more, the existing request path
    (`rapport.tilt`, "daha çok yorum yap" (comment more)) already raises the urge's receptivity. If the rule is loosened,
    spontaneous speech increases and the ADR-048 measurements are redone.
- **Decision moments (no clock):**
  1. One or more urges ripened in this step (the `initiative` tick or the VoiceGate's permission path).
  2. An event dropped into the queue: Eray's activity changed, the chat ended, Eray became idle, boredom was noticed
     inside (today's `_triggers`), presence changed (`presence.changed`), emotion changed (`affect.changed`), Lucy's
     ongoing own activity ended or its executor reported a result.
  3. If there is none, there is no decision either; Lucy keeps doing what she is doing or rests. The polling interval of
     the `initiative` tick is engineering (as today), not behavior.
- **Urges after the decision:** the urges satisfied by the chosen option are spent by their `tatmin` share (new
  `urges.tatmin(kanal, pay)`; speech `1.0` = today's `spoke`). Channels that ripened but were not chosen are partly spent
  with today's `[SESSIZ]` meaning (`kismi_tuketim`; "it crossed her mind, she did something else / chose not to do
  anything") and their ready state ends.
  If no decision could be made at all (arbiter busy, fuse off), no urge is spent (today's `blocked`).

### 3. The arbiter (`core/mind/arbiter.py`, new; single writer: the decision ring and the ongoing activity)

- **State snapshot:** each decision is made once, on a single `Durum` read without holding a lock (no lock-ordering
  problem and no re-reading): ripe channels, events, channel levels, speech receptivities (`initiative.receptivity`),
  body receptivity (`initiative.body_receptivity`), floor (`urges.floor_state`), presence, emotion axes
  (`mood.emotion_axes`), boredom, energy, conversation fatigue, Eray's activity and latest tone (`soul/affect`), Lucy's
  ongoing own activity, the view of her own life (`life.view`: liking, satiation, habit), goals (`will.goals`), G-SEC
  state (`ozerklik.enabled`, `task_engine.enabled`), the source of the decision (`tick` | `kapi:<niyet>`).
- **Option gathering:** every registered **advertiser** (`register(ad, reklamci)`) looks at the `Durum` and produces
  options (the Sims' "smart object advertisement"). The built-in advertisers are in §4; later slices register their own
  advertisers.
- **Gates (not scores; absolute):** an option is weighed only if all its gates are open:
  - speech: the floor is not `eray`/`lucy` (**the only absolute rule**, ADR-044), Eray can hear (`presence.audible_ok`),
    Lucy's voice is not playing right now, the channel is ripe;
  - body: body receptivity > 0 (meeting, "stay put", physical flow, heavy work → 0; CT1), the shell can make that kind
    of movement, the ongoing body work can be interrupted;
  - hand: `ozerklik.enabled` and `task_engine.enabled` are on, `will.may_pursue`/K1 (a refusal binds), step 4 rules;
  - every type: its executor is registered (if there is no capability there is no option — no fake busyness).
- **Score (IAUS form):**
  `skor(o) = önem(o) · birleşim(eğri_b(x_b) : b gerekli) · Π(1 + eğri_c(x_c) : c katkı) · (1 + sürdürme(o))`
  - Each component is a normalized 0..1 input (`x`); by its name, from a single place (`ic_dunya.yasam.egriler`), it
    is turned into a 0..1 utility with a **response curve**: linear, power, logistic, inverse logistic.
  - **Required** components (wish, receptivity, manners, liking, satiation, emotion/energy fit) are combined;
    **contributing** components (habit, goal, free space) only raise: their absence is not a penalty (an activity
    without a habit does not fall back).
  - **Combination:** `ve` = geometric mean (if one component is 0 the option is 0; the number of components does not
    penalize); `veya` = `1 − Π(1 − u)` ("at least one is enough"; the "nothing" option works like this).
  - `önem`: the option's weight in the character (in the catalog, the persona prior; for built-ins
    `ic_dunya.yasam.onem`).
  - **Continuation (momentum):** only for her own activity that is ongoing right now: `sürdürme = momentum · dalma`, `dalma = sevgi ·
    (1 − doyma)`. Lucy does not easily break away from something she likes and is not yet sated with; as she becomes
    sated she breaks away on her own. There is no duration limit.
- **Choice (variety margin):** the best score is `E`. Among the options inside the band (`skor ≥ E · (1 − bant)`), a
  seedable die weighted by `skor^keskinlik`. `bant = taban_bant · (1 + kararsizlik · oyunbazlık)`, `bant ≤ 0.5`
  (engineering fuse). An option outside the band is **never** chosen: Lucy does not always do the same thing in the
  same situation, but she does not do anything meaningless either.
- **Single flight:** one decision at a time (non-blocking lock). If busy, the decision returns "could not be made", and
  urges are not spent (Claude decision K14; cost if wrong: of two ripenings arriving from two paths at the same time,
  one is left to the next step).
- **Execution and result (`yurut`):** the option's executor returns a result: `yapildi` (with evidence), `basladi`
  (ongoing work started; the evidence is in the executor), `engellendi` (shell/posture/floor refused — not spent),
  `bos` (the executor produced nothing, e.g. the model returned empty — partial spending). **A command is not proof of
  success:** when a wander command enters the queue the result is `basladi`; arrival verification is in C5. The reason
  line is written accordingly ("yürümeye başladın" (you started walking)).
- **Ongoing activity:** `surer` options (resting, chasing the cursor, watching, her own work…) become `simdiki()`; the
  executor reports the natural end (`bitti`). If another option beats even the continuation bonus, the arbiter lets go
  of the ongoing work through its executor's `bitir` call; work that cannot be interrupted (while walking) closes the
  gate on options of the same type. Among Y1's own verbs the only ongoing work is `kendi_isi` (step 4 + G-SEC);
  continuation shows up mainly with the C4 (`izle`) and C5 (`otur`, `kovala`) verbs.
  In this slice the mechanism is tested with a fake ongoing verb in the simulation.
- **Explanation:** the decision record `{id, at, secilen, tur, skor, bileşen değerleri, ikinci, ikincinin engeli, tetikler,
  neden_tr}`. `neden_tr` contains no numbers: the reason phrases of the two components that contributed most to the
  chosen option + the weakest component of the runner-up ("sıkılmıştın; sol ekran boştu — konuşmak da istedin ama Eray
  kod yazıyordu" (you were bored; the left screen was empty — you also wanted to talk, but Eray was writing code)). The
  reason phrases are **state statements** given by the advertiser (ADR-010: code does not write sentences; these are not
  Lucy's words but facts for the model to read).
  Only the latest spontaneous behavior and its reason enter the consciousness block (`arbiter.prompt_line`); when asked,
  Lucy tells it in her own words (Claude decision K13; E4).
- **Event:** new bus topic `yasam.karar` `{v, secenek, tur, etkinlik, neden, kaynak}` (published outside the lock).
  Listeners: `life_review` (boundary), the C6 observation record.
- **Event queue:** bus listeners (`presence.changed`, `affect.changed`, `activity.changed`) and the `initiative`
  triggers only write the event type into the arbiter's RAM queue (`olay_bildir(tur)`; its length is engineering); the
  `initiative` tick empties the queue and turns it into a decision. The listener itself does not decide (the
  publisher's thread stays light).

### 3a. Which path ripens which channel; the contract with the VoiceGate

- **The `initiative` tick** runs the feeders at every step as today (boredom → `seslenme`, wishes → `oneri`,
  body → `hareket`) and rolls these channels: `seslenme`, `kiskanclik`, `ic_ses`, `oneri` (with speech receptivity),
  `hareket` (with body receptivity). With the ripened ones + the queued events it makes **a single** decision (source
  `tick`).
- **Event-driven speech paths** go through their own ripening at the gate: the watch comment (`watch_react` → VoiceGate
  → `initiative.allows_speech("watch")`, channel `yorum`) and narration (`narration` → `allows_speech("narration")`,
  channel `anlatim`). These channels are tied to the scene; the tick does not roll them.
- **Permission = ready state (existing mechanism):** today `_roll` marks the fired urge as "ready" (`_S.ready`) and no
  second die is rolled for the same trial. Y1 uses this as the arbiter's permission:
  - In a tick decision, the channel of the chosen `konus:<kanal>` / `takil` / `oner` option stays ready; the executor
    calls today's `speak` path; the VoiceGate `allows_speech` sees the ready state and passes without rolling again.
  - If a **new** ripening happens on the gate path (inside `allows_speech`), the arbiter decides at that moment (source
    `kapi:<niyet>`).
    If the chosen one is that channel's speech option, `allows_speech` returns True (the utterance is already being
    produced; the executor is "giving permission"). If another option was chosen, the arbiter executes it, the
    channel's ready state ends, partial spending happens and `allows_speech` returns False with the reason "başka bir
    şey seçti: …" (chose something else: …). A wish that was already ready (chosen) is not weighed again.
  - The ready state of ripe channels that were not chosen ends (`clear_ready`) and they are partly spent.
  - The floor, presence and "Lucy's voice is playing" checks are still done in `allows_speech` right before speaking;
    the VoiceGate (group B) and the floor claim (`claim_floor` → `floor_still_mine` → `release_floor`) **do not
    change**.
- **Closing a spoken experience:** once the words are spoken the experience stays open and closes at Eray's next
  utterance (that turn's Understanding stance → enjoyment). If the next spontaneous decision comes without Eray
  speaking, the experience closes as "cevapsız" (unanswered) (a small minus enjoyment; the same event as today's
  "umursanmadım" (I was ignored) record). There is no clock window.

### 4. Options, verbs and activities (`core/mind/advertisers.py`, new)

- **Verb = general capability** (§5A universal capability): the executor and capability of something Lucy can really
  do. `register_fiil(ad, tur, uygun(durum) -> bool, yap(secim) -> Sonuc, tetik)` — `uygun` is whether the capability
  exists right now (a gate, not a component). New capability = new verb registration.
- **Activity = verb + topic (+ context)** — it is catalog data, not code. "Eray'ın Valorant oynamasını izlemek"
  (watching Eray play Valorant) = `izle` + "Eray'ın oyunu" (Eray's game) + context `oyun`. New hobby = new catalog row
  (persona or reflection); the code does not change.
  No single-purpose bot is written.
- **Verbs that exist in Y1 (whose executor is in the code today):**

  | Verb | Type | What it does (executor) | Trigger | Evidence |
  |---|---|---|---|---|
  | `konus:<kanal>` | speech | `seslenme`, `yorum`, `ic_ses`, `anlatim`, `kiskanclik` utterance — the existing `speak` path → VoiceGate | channel ripe | VoiceGate `spoke` |
  | `takil` | speech | an utterance teasing Eray (`speak("callout")` + teasing hint; content from the model) | `seslenme` ripe | VoiceGate `spoke` |
  | `oner` | speech | proposes her strongest wish (`will.next_proposal` → `speak("proposal")` → `will.propose`) | `oneri` ripe | utterance + `pending` `oneri` |
  | `gez` | body | walks to an empty spot (`roam` `{"niyet": "kesif"}`, CT1) | `hareket` ripe | `basladi` (arrival C5) |
  | `hatirla` | inner | thinks about an old memory for a while (passing time): `inner_monologue.think` + a real session summary seed (`memory/sessions.get_recent_summaries`; memories after C6) | event (activity changed, chat ended, became idle, boredom noticed) | a thought in the private inner voice + the ID of the source summary |
  | `kendi_isi` | hand | step 4's autonomous work (`autonomy` candidate + start) | `oneri` ripe and Eray away | task ledger entry + activity record |
  | `hic` | none | does nothing; stays where she is, as she is | every decision | — |

- **Verbs of later slices (unregistered in this slice → no option either):** `izle` (C4: attentively watches the
  thing on Eray's screen), `otur`/`dinlen`, `kose`, `orta`, `kovala` (cursor), `sark`, `bakisla` (raising an eyebrow,
  turning to look) (C5), `kurcala` (digs into a topic on the web), `dinle` (music), `uret` (step 5 + G-SEC), `yaz`
  (diary), `duzenle` (archive) (Y2 + G-SEC), `izle_kendi` (her own video; ADR-037 + G-SEC).
- **Thinking is not an action (an extension of K2):** the inner voice's "thinking" (`consider` on a trigger,
  `inner_monologue` on a screen event) is an inner process parallel to the action; a human also thinks while walking.
  Today's path stays exactly as it is; the arbiter does not choose it. The inner option the arbiter chooses is
  `hatirla`: Lucy drifting into her memories as **the thing she is doing** at that moment (instead of wandering or
  teasing).
- **The catalog and built-in options do not clash:** the option of a verb that has a counterpart in the catalog arises
  from the catalog (it carries liking, satiation, habit; e.g. `gez` → "gezinmek" (wandering), `takil` → "Eray'la
  uğraşmak" (messing with Eray), `hatirla` → "anılarını düşünmek" (thinking about her memories)). If it has no
  counterpart, a built-in fallback option arises (the liking component is neutral). `konus:<kanal>`, `oner`, `hic` are
  not hobbies; they are always built-in.
- **The `hatirla` seed is real:** the memory given to the thought is a real session summary in `memory` (`hatiralar`
  after C6); among those most relevant to the current context (Eray's activity, the latest conversation topic), the
  one not recalled recently (the recall trace is in `life`). There are no invented memories; if there is no summary,
  `hatirla` is not available.
- **Built-in advertisers:**
  - `soz`: for every ripe speech channel `konus:<kanal>`; for `oneri`, `oner`. Components: `istek` (channel level),
    `alicilik` (how open Eray is to hearing — today's `receptivity`, including the request tilt and conversation
    fatigue), `enerji`.
  - `katalog`: one option for every activity whose verb is available (`hobi:<anahtar>`). Components: `istek` (the
    triggering channel/event), `sevgi`, `doyma` (inverse), `aliskanlik`, `duygu_uyumu` (the activity's emotion
    tendency in the catalog × the current emotion), `enerji_uyumu` (the activity's effort × energy), `amac` (a
    contribution to an active goal), depending on its type `alicilik` or `gorgu`.
  - `beden`: `gez` (components `istek(hareket)`, `gorgu`, `bos_alan` — whether there is an empty monitor, `enerji`).
  - `ic`: `hatirla` comes from the catalog (the components are the catalog's + `sessizlik` — Eray's input silence).
  - `el`: `kendi_isi` — from step 4's `autonomy.candidates()` candidates; components `istek` (desire intensity),
    `sevgi` (of the related activity), `amac`. While Eray is `present` this option does not exist; `oner` is there
    instead (shared-space courtesy; step 4 S4.3 contract unchanged).
  - `hic`: in every decision; combination `veya`: `huzur` (low need pressure), `gorgu_baskisi` (Eray busy/talking),
    `yorgunluk`.
- **"Her own work" and liked hand activities do not call tools directly (Claude decision K9):** if an activity of
  type `el` in the catalog is chosen, its executor **creates a wish** with
  `will.desire(metin, şiddet, kaynak="yasam", is_tanimi=…)`; while Eray is there the wish turns into words via today's
  proposal path (courtesy); while Eray is away and G-SEC is on, it is weighed in the next decision as the `kendi_isi`
  option. The source of authority is Lucy's own goal (`Yetki(lucy_hedefi, ref=will_id)`); every tool call passes
  step 4's `red_line`. The arbiter does not set up a new permission authority. **Cost if wrong:** while Eray is away,
  Lucy starting her own work is delayed by one decision (the wish arises first, then is weighed); if a faster start is
  wanted, the `kendi_isi` advertiser can be fed directly from the catalog.
- **Step 4's `autonomy` (Claude decision K15):** `autonomy.tick`'s own probability die is removed; the `kendi_isi`
  option takes its place. Candidate selection, the `present`/`away` rules, K1, K17 ("if Eray returns, visual steps
  wait"), task start and the absence log stay in `autonomy`; the arbiter only answers the question "now, or something
  else". The implementer first reads the final state of step 4; if the interface names differ they adapt them, without
  changing the contract. **Cost if wrong:** `autonomy` goes back to its own die and the arbiter stays unaware of it
  (two decision places — an ADR-037 violation).

### 5. Her own life store (`core/mind/life.py`, new; single writer; `data/life.json`)

- **Catalog:** persona `yasam.etkinlikler` (the character's prior; not a rule list written by Eray, but examples) +
  activities acquired by reflection (`kaynak = "edinilen"`). Record: `{anahtar, ad, fiil, konu, baglam, onsel, kaynak,
  ihtiyac, efor, duygu, edinme_at, durum}`.
- **Liking (affinity) — grows/shrinks with experience (Claude decision K4):**
  - Every activity she does opens an **experience** record; when the result arrives (`keyif ∈ [−1, 1]`, §6) the record
    closes.
  - `sevgi = (önsel · n0 + Σ w_i · k_i) / (n0 + Σ w_i)`, `k_i = (keyif_i + 1) / 2`, `w_i = exp(−yaş_i / unutma_tau)`.
    It grows the more she enjoys it and shrinks when it goes badly; when she does not do it, the experience's weight
    fades and the liking returns to the prior.
  - The persona prior is not deleted (the character is fixed, ADR-044); the prior of an acquired interest also fades
    (`önsel_edinilen · exp(−yaş / edinilen_tau)`) and once it drops below the forgetting threshold it falls out of the
    catalog ("ilgisi söndü" (her interest faded)).
  - **Cost if wrong:** a persona hobby is never completely forgotten; if Eray does not want this he can veto it (E1),
    and reflection can drop only acquired ones.
- **Satiation:** with every doing `doyma += doyma_artis · (1 − doyma)`; it fades on its own (`doyma_tau_sn`). It is not a
  waiting time: a strong wish or high liking can still get it chosen while sated; satiation only softly lowers the
  appeal.
- **Habit (daily rhythm, not a timer; Claude decision K5):**
  `alışkanlık(e, şimdi) = 1 − exp(−Σ_i max(0, keyif_i) · K(Δgün_saati_i) · M(Eray_etkinliği_i, şimdi) ·
  exp(−yaş_i / aliskanlik_tau))`.
  - `K`: a circular, soft kernel over the time of day (its width is `ritim_genislik_sa`); no boundary, no band, no
    "morning = 6–11".
  - `M`: 1 for the same Eray activity, `etkinlik_benzerlik` if different.
  - It gets stronger the more she does it (and the more she enjoys it), and fades when she does not. **The time of day
    is never a trigger**: when a decision moment has already come, it affects the score only if there is a learned
    habit. **With no history its effect is exactly zero** (test).
  - **Cost if wrong:** if it is decided that clock information must not be used at all, `K` becomes a constant 1; habit
    is tied only to Eray's activity (the rhythm is lost).
- **Eray's rhythm and energy (Claude decisions K6, K16):**
  - `life` keeps Eray's activity and presence changes only as **type + time** (no window title) in a bounded ring
    (retention is engineering, ~two weeks).
  - `expected_liveliness(şimdi)` = with the same kernel, "how lively Eray usually is around these hours" (games, chatting
    with Lucy high; focused work medium; idle/absent low). `None` if there is no data.
  - `soul/mood` blends the resting target of energy with this: `hedef = bugünkü_hedef + ritim_payı · güven · (alt +
    (üst − alt) · beklenen − bugünkü_hedef)`; `güven` grows with accumulated data. **With no data the target is exactly
    the same as today's** (golden test). Result: if Eray plays games at night, Lucy is eager toward those hours and calm
    in the morning; because she knows him, not because she set a clock.
  - Lock order is one-way: `mood` → reading `life`; `life` does not write to another authority under its own lock and
    does not call `mood`.
- **Encounters (new interest candidates):** `note_encounter(konu, tur, guc, kanit)` — something Lucy reacted to strongly
  (in Y1: a watch comment voiced with strong interest; in C4: the look result + watching emotion). It is not an interest
  itself; it is an input to reflection.
- **Persistence:** `data/life.json` (env `JARVIS_LIFE_FILE`; outside git); the `rapport`/`will` pattern: a lock, atomic
  writing, not going read-only on a read error, a file read with loss is backed up. Rings and record limits are
  engineering.
- **Store decision (Claude decision K10):** ADR-037 had proposed putting the interest record "into the existing memory
  interface (`memory/knowledge.py`, type `lucy_interest`)". That table is the semantic knowledge graph about Eray; the
  learner and retrieval read it as Eray facts, and every arbiter decision also needs a fast 0-token read. That is why
  Lucy's own life is in its own JSON authority, like `rapport`/`will`/`mood`. **Cost if wrong:** once the memory facade
  (ADR-022) is built, `life.json` moves there; the schema is versioned.

### 6. Enjoyment — how an activity went (0 tokens, with evidence)

- `keyif` is computed from the experience's own evidence (Claude decision K12):
  - the drop in boredom (did her interest really drift while doing it),
  - the emotion difference (change in valence/playfulness during the activity; with the `soul/affect` reason records),
  - in a social activity, Eray's reaction: that turn's Understanding stance (joke/affection/laughter → +; "sus" (shut
    up), indifference, insult → −), a call-out left unanswered → − (the `initiative` "umursanmadım" (I was ignored)
    record),
  - Eray cutting it off with "dur" (stop)/"sus" (shut up) → −; a natural end → small +.
- If there is no evidence, no enjoyment is written and the liking does not change (no invented experience). The weights
  are under `ic_dunya.yasam.keyif`. After C6, Eray's reaction comes from the reaction labels of the recognition
  assessment (C6 update).

### 7. Small goals (`core/mind/will.py` extends; Claude decision K7)

- What Lucy wants is in a single authority: a goal is a type of `will` record (`tur = "amac"`; old records `istek`).
  Fields: `ilgili` (catalog keys), `ilerleme` (`{at, not, kanit}`); it fades much more slowly than wishes
  (`ic_dunya.irade.amac_tau_sn`).
- A goal is **not proposed** on its own and does not feed the `oneri` urge; it carries weight in the choice: the `amac`
  component of related activities. A concrete wish arising from a goal (the inner voice's `[istek:]` tag) is proposed
  through today's path.
- Its birth and closing come from reflection (§8). Progress is written only from an executor result with evidence.
- Multi-step goals run through the task engine (step 5; `kendi_isi`, G-SEC).
- **Cost if wrong:** goals move to a separate store; the `will` schema returns to its old form (new fields have
  defaults).

### 8. Reflection — new interests and goals (`core/mind/life_review.py`, new; Claude decision K8)

- **Boundaries (events; no clock):** Lucy's ongoing own activity ended (`activity.changed` `ended`, or the arbiter closed
  the ongoing option), the chat ended (arbiter event), Eray went away (`presence.changed` → `away`). Eray's frequent
  switching between windows is not a boundary (an alt-tab storm must not cause calls).
- **The liking update does not wait for reflection:** the enjoyment of every experience is processed into liking
  locally, with 0 tokens (§5–6). The input of reflection is only what the model can understand: unreviewed
  **encounters** (new interest candidates) and **goal-related experiences** (progress / completion). If there is none of
  these, there is no call.
- Only if this input exists and no other reflection is running, **a single call** in the background. No call per turn;
  ordinary wandering and calling out do not cause a call on their own; no call at shutdown (the inputs are persistent and
  are reviewed at the next boundary).
- Model role `yasam_yansima` → the `learn` chain (Opus 5.5 when the Claude brain is on); its own runaway loop fuse.
  Quality is not cut (§19A); the cost saving comes from the boundary.
- **Prompt:** a fixed prefix (Lucy's point of view, rules, output schema; the ADR-047 cache) + a variable part: the
  persona's likes, the catalog (liking in words), goals, experiences with IDs and encounters. Rules for the model: rely
  only on what she lived; do not derive a general interest from a single moment (write a weak curiosity or write
  nothing); an interest can only be tied to an existing **verb**; if you are not sure, do not write.
- **Output (single-line JSON):** `{"ilgiler": [{islem: yeni|guclendir|zayiflat|birak, anahtar?, ad, fiil, konu, baglam,
  merak: zayif|orta|guclu, kanit: [kimlik]}], "amaclar": [{islem: yeni|ilerle|bitti|birak, amac_id?, metin, ilgili,
  kanit}]}`; an empty list is a valid result.
- **Structural validation (the kind ADR-043 permits; no words):** evidence IDs must exist; `fiil` must be in the verb
  registry (if it has no executor today, the interest is written but no option arises — it opens when the capability
  arrives); a persona activity cannot be `zayiflat/birak`'ed (the prior is character; only experience changes it); an
  invalid item is dropped on its own and logged; broken JSON → nothing is applied, the experiences stay unreviewed.
- **Privacy:** there are no experience/encounter records from meeting and sensitive-window (Omni pause) moments; the
  experience evidence is a short state summary, and Eray's words are not stored raw.
- **Merging with C6:** C6's recognition assessment uses the same boundaries; when C6 arrives, the two assessments merge
  **into a single call** (C6 update). No separate second call is opened.

### 9. Consciousness and persona

- The consciousness block (`core/nervous_system/consciousness.py`, after the private inner voice; the section limit is
  engineering):
  - `arbiter.prompt_line()`: "Az önce kendiliğinden yaptığın: boş sol ekrana yürümeye başladın (sıkılmıştın; sol ekran
    boştu)." (What you just did on your own: you started walking to the empty left screen (you were bored; the left
    screen was empty).) — only the latest spontaneous behavior; no numbers; its age in human language ("az önce" (just
    now), "biraz önce" (a little while ago)).
  - `life.prompt_line()`: "Sevdiğin şeyler: Eray'la uğraşmak, boş ekranda gezinmek … (son zamanlarda Eray'la uğraşmayı
    daha çok seviyorsun; yeni merakın: …)" (Things you like: messing with Eray, wandering on an empty screen … (lately
    you like messing with Eray more; your new curiosity: …)) — only taste information, not a claim of work done.
  - `will.prompt_line()` adds the goals: "Amaçların: …" (Your goals: …).
- A new short section in the persona `identity`, "### 9. Kendi hayatın" (Your own life): the things you like are your
  taste and change as you live; you talk about them honestly and do not say you did something you did not do; if asked
  why you did something, you tell it in your own words from the "Az önce kendiliğinden yaptığın" (What you just did on
  your own) line in the consciousness; you do not offer explanations on your own.
- Her likes and goals enter the inner voice's wish context (`inner_monologue._desire_context`): the wishes that cross
  Lucy's mind ("Eray'la şu oyunu birlikte izlemek istiyorum" (I want to watch that game together with Eray)) rest on her
  likes and goals.

## Big-work template (CLAUDE.md)

- **Authorities it reads:** `urges` (levels, floor, ripening — via `initiative`), `initiative` (receptivity, body
  receptivity, boredom, activity, triggers), `presence`, `soul/mood` + `soul/affect` (axes, tone), `will` (wishes,
  goals, `may_pursue`), `autonomy` (candidates; step 4), `rapport` (`tilt` — inside the receptivity), `screen_state`
  (empty monitor, Eray's activity), `core/activity` (Lucy's activity with evidence), `memory` (session summaries — the
  `hatirla` seed), `config` (`ozerklik.enabled`, `task_engine.enabled`, `yasam.v1`).
- **Authorities it writes:** the arbiter decision ring and the ongoing activity (`arbiter`, RAM), her own life (`life`,
  `data/life.json`), `urges` (only the `initiative` API: `tatmin`, `discharge`), `will` (only the API: `desire`, `goal`,
  `goal_progress`, `goal_close`), `soul/mood` (only the `life` read inside the computation of the energy's resting
  target).
- **Flag:** `yasam.v1` (default on; only a fuse). The old path is not kept (Eray 2026-11-21).
- **Events:** new `yasam.karar`; listened to: `activity.changed`, `presence.changed`, `affect.changed`.
- **Risk tier:** R0 — local, 0-token decision; no new outbound action. `el` options go only through `will`/`autonomy`
  and the step 4 `red_line` (the line decision is made there; `kendi_isi` depends on G-SEC). The only new outbound
  thing is the reflection call (experience summaries; meetings/sensitive windows excluded).
- **Test:** pure curve/choice units; store, arbiter, advertiser units; `initiative` integration; seeded life
  simulation (`tools/life_sim.py`); reflection with a fake LLM; source audit. The implementer runs only the test of the
  module they touch; the full run + lint once at the end of the slice.
- **Rollback:** `yasam.v1 = false` (Lucy starts nothing on her own); if `data/life.json` is deleted, Lucy starts again
  with the persona prior; the new `will` fields have defaults (the old file is read without migration).
- **ADR-035/036 questions:**
  - **What new thing does she do in the real world:** when Lucy gets bored she weighs the situation: if Eray is focused
    she does not interrupt him, she wanders or thinks about one of her memories; if Eray is idle she teases him; when
    asked why she did it, she says; she has likes, and they change with Eray's reaction; her energy rises toward Eray's
    game hours; while Eray is away (once G-SEC is opened) she chooses work she likes on her own.
  - **Is it only infrastructure:** no. Visible on the first day: comparative choice (wandering/thinking/nothing instead
    of words), the answer to "neden yürüdün?" (why did you walk?), her own likes in conversation and the
    wishes/proposals based on them. The first own activity is not postponed: `gez`, `takil`, `hatirla`, `oner` are on
    the live path in this slice.
  - **Simpler path:** the urge engine, `receptivity`, `body_receptivity`, VoiceGate, `will`, `autonomy`, `think` are
    reused; the five new modules (math, arbiter, advertisers, store, reflection) are a separation of responsibilities.
    Replacing the fixed order with probabilities (simpler) gives neither comparison nor explanation.
  - **Eray's experience:** Lucy is less "random", more consistent; where she would talk she sometimes looks or walks;
    she changes as she gets to know him; she explains herself when asked.
  - **Restriction:** no new restriction. The gates are existing rules (floor, presence, manners, G-SEC). The cost to
    Lucy's freedom: words arise only from a ripened wish (K1) — today's rule.

## Remaining numbers (in line with ADR-044)

- **The natural flow of the inner world** (`config/persona.yaml` → `ic_dunya.yasam`, with daily drift, added at the VERY
  END of `_compute`; the existing drift sequence is kept exactly; not presented as a temperament setting):
  - `egriler.<bileşen> {tur, a, b}` — response curves;
  - `onem.<yerleşik seçenek>`, `momentum`, `taban_bant`, `kararsizlik`, `keskinlik`;
  - `sevgi {n0, unutma_tau_sn, edinilen_tau_sn, unutma_esigi}`, `doyma {artis, tau_sn}`;
  - `aliskanlik {tau_sn, ritim_genislik_sa, etkinlik_benzerlik}`, `ritim {pay, alt, ust, guven_tau_gun}`;
  - `keyif {sikilma, duygu, eray, kesilme, dogal_bitis}`;
  - `irade.amac_tau_sn`; in reflection, the `merak {zayif, orta, guclu}` → prior mapping.
- **Character data** (`config/persona.yaml` → `yasam.etkinlikler`): the activities' prior liking, needs, effort, emotion
  tendency — like C4's `merak.ilgi` and CT1's `hareket.gorgu` tables, it is personality; not a rule; experience changes
  it. The reader is `soul/persona.yasam()` (new; if the persona cannot be read, an empty catalog and only built-in
  options). The `ic_dunya.yasam` values are read from a single place via `urges.params()["yasam"]`.
- **Engineering:** the decision ring, the sizes of the experience/rhythm rings, the rhythm retention period, section
  limits, the band fuse (`≤ 0.5`), the single-flight lock, reflection's `max_tokens` and runaway fuse, the `initiative`
  polling interval (today's).
- **Source audit:** in the arbiter, advertisers, store and reflection paths there is no `per_hour`, `min_gap`,
  `cooldown`, `MAX_`, `interval`, `time.sleep`, or clock comparison (`.hour ==`, `.hour <`).

## Flag and rollback

- **`yasam.v1`** (`core/config.py`, default **on**; Claude decision K11): it is only a fuse. While off, the arbiter
  chooses no spontaneous option (decision "could not be made"; urges are not spent and they fade), reflection does not
  run and the energy rhythm is not applied. Replies, Eray's requests, touch reactions and reflexes (C5) are not affected.
  The old independent dice path **does not exist** (the old `canlilik.v1` path is deleted before this slice). No
  flag-off twin test is written; a single test verifies that nothing spontaneous happens while it is off.
  - **Cost if wrong:** if Eray turns the fuse off in the live test, Lucy goes completely quiet (she only replies);
    there is no in-between path.
- `ozerklik.enabled`, `task_engine.enabled`: unchanged (G-SEC); while they are off no `el` option arises.

## Verification

- **Seeded life simulation** (`tools/life_sim.py`; fake clock, fake shell/VoiceGate/LLM, real `urges`/`initiative`/
  `arbiter`/`life`, 8 seeds; scenarios: idle, chatting with Lucy, writing code, game, video, Eray absent, Eray
  talking, meeting, multi-day rhythm). The criteria are ranges, not rules:
  - the number of spontaneous utterances in each scenario is at most 1.0 times the Task 0 baseline; in idle and with
    Lucy at least 0.5 times;
  - wandering in idle and with Lucy is at least 0.8 times the baseline (Eray had said "dolaşmayı görmedim" (I didn't see
    the wandering); it does not become rarer);
  - inner voice thinking (`consider` on triggers) has the same distribution as the baseline (its path did not change;
    wish birth and proposals do not dry up);
  - in games/focused work speech ≈ 0 (like the baseline); while the floor is `eray`/`lucy`, 0 utterances in 10,000
    decisions;
  - in a meeting 0 speech, 0 body; while `ozerklik` is off, 0 `el` in all scenarios;
  - "nothing" is > 0 in every scenario, and the most frequent choice in games;
  - when the same state repeats, the distribution among the options inside the band does not collapse to a single
    option; an out-of-band option is 0 in 10,000 decisions;
  - continuation: while a liked activity is ongoing, the frequency of switching type is lower than for its
    no-continuation twin;
  - every spontaneous decision has a `neden_tr` and it contains no digits;
  - over 14 simulated days: the liking of `takil` that gets positive reactions grows, the one that gets negative
    reactions shrinks; an activity not done returns to the prior; an acquired interest that is not used falls out of
    the catalog;
  - for an activity done with enjoyment at a similar hour every day, the habit at that hour is higher than at another
    hour; with no history the effect of the hour is exactly zero;
  - rhythm: over 14 days with games played in the evening, the energy resting target in the evening is higher than in
    the morning; with no data the target is exactly the same as today's.
- **Unit:** curves and combination (NaN, bounds), choice (band, sharpness, seed), arbiter gates (floor, presence, G-SEC,
  no option without an executor), satisfaction and partial spending, single flight, explanation, result contract
  (`basladi` ≠ `yapildi`), store (liking formula, satiation, habit kernel, persistence, read-only protection),
  reflection (fake LLM: validation, broken JSON, a persona activity cannot be dropped, no interest without evidence, a
  single call per boundary, 0 calls per turn), `will` goal fields (old file without migration), `mood` energy golden
  test.
- **Live (to the live test 2 list; Claude's E2E trial with `tools/lucy_drive.py` first):** when Lucy gets bored while
  Eray is writing code, does she walk or stay silent instead of talking; does she tease Eray when he is idle; "neden
  yürüdün?" (why did you walk?) → from the reason in the consciousness, in her own words; "ne yapmayı seversin?" (what
  do you like to do?) → an honest answer from the catalog, she does not say she did something she did not do; after a
  few days, have her likings changed (`data/life.json`); the `yasam` lines in `system.log`.
- **General:** full test (`python tests/run_all.py`) + `python tools/lint.py` once at the end of the slice; ceilings
  are not raised. No touching the locked core: the A, B (`voice_gate`, `repeat_guard`, `posture`, `dialog_loop`…) and C
  (`core/brain*.py`) files do not change; the `initiative.allows_speech` contract used by the VoiceGate stays the same.

## Relation to C4, C5, C6 and Y2 (summary; details in the "Y1 sonrası değişiklik" (changes after this slice) sections of the related specs)

- **C4 curiosity:** perceptual looking (looking at the screen) is not an **action** choice of the arbiter; it is an
  attention trace and runs in parallel with the action (Claude decision K2: a human also looks while walking). C4's
  `allows_look` remains the only roller of curiosity. Added to the arbiter: the `izle` verb (attentively watching
  something on Eray's screen — a liked activity), reading the `merak.ilgi` table from `life` liking, a real emotional
  reaction while watching (`[his:]` → emotion), the encounter record.
- **C5 body:** intent selection (`motion.choose_intent`) moves to the arbiter: every intent is a body option.
  Corner/middle, chasing the cursor, hanging over a window, raising an eyebrow/turning to look (`bakisla`) are arbiter
  options; the eyebrow and the look compete with words.
  The 0-token reflex layer is **below** the arbiter (not a decision).
- **C6 recognition:** the recognition assessment and reflection merge into a single call; Eray's reaction feeds
  enjoyment; Eray's state (tone matching) enters the arbiter as a component; emotionally weighted memory becomes the
  seed of the `hatirla` verb.
- **Y2 own space:** the `yaz`, `duzenle`, `uret` verbs work in Lucy's own folder; they depend on G-SEC.
- **ADR-037 (Life Cycle v1):** Y1 realizes ADR-037's light Agenda (L6: "a candidate generator registry per activity
  type") as the arbiter + advertisers, and its interest model (L1: topic, weight, depth, source, last contact, veto) as
  the `life` catalog + liking. The remaining links of the video watching loop (L2 activity window, L3 watching notes, L4
  thinking, L5 experience record, L7 body) come later as the executor of the `izle_kendi` verb; the flag is `yasam.v1` +
  `ozerklik.enabled` instead of `life.v1`. ADR-037's "a few own activities per hour" limit had already been removed by
  ADR-044/046.
- **ADR-017 (Agenda / Body Director):** the arbiter is the choice part of the Agenda; the Body Director's "where/what
  posture" choice is, in C5, the arbiter's body options; geometry stays in the shell (C5 K4).

## Claude decisions (summary; reversible in ADR-058)

- **K1** ripening ≠ decision; speech is a candidate only when its own channel is ripe (cost: speech frequency cannot
  exceed today's).
- **K2** perceptual looking and inner thinking are outside the arbiter, parallel to the action (attention/inner
  process); expression (eyebrow, turning to look) and "drifting into her memories" (`hatirla`) are inside the arbiter
  (cost: no utility comparison between looking/thinking and action; if needed, the attention trace is also brought into
  the arbiter in C4).
- **K3** a single action per decision; a gesture that comes with words (`[anim]`, emotion gesture) is an accompaniment,
  outside the arbiter (cost: a compound behavior like "hang over and tease" is defined as a compound option in C5).
- **K4** liking = persona prior + fading experience; the persona prior is not deleted, an acquired interest fades and
  drops out.
- **K5** habit uses the time of day only as learned context; with no history its effect is zero.
- **K6** the energy rhythm is blended into the `mood` resting target; with no data the target is exactly the same.
- **K7** a goal is a type inside `will`; it is not proposed on its own.
- **K8** reflection is a single call at a meaningful boundary (the `learn` chain), only when there is unreviewed
  experience; it merges with C6.
- **K9** an `el` activity creates a wish; tool work only through the `will`/`autonomy`/`red_line` path.
- **K10** the store is `data/life.json` (instead of ADR-037's memory interface proposal; reason in §5).
- **K11** `yasam.v1` is a default-on fuse; off = nothing spontaneous; no old path.
- **K12** enjoyment is 0 tokens and from evidence; an experience without evidence produces no learning.
- **K13** the explanation is number-free and only when asked; no spontaneous explanation.
- **K14** the arbiter is single-flight; if busy, the decision could not be made and no urge is spent.
- **K15** `autonomy`'s own die is removed and it becomes an arbiter option; the step 4 contract is unchanged.
- **K16** Eray's rhythm is only type + time (no title), local, with engineering retention.

## ADR-058 draft (to be added to `docs/ARCHITECTURE_DECISIONS.md` once the step 4 agent finishes)

### ADR-058 — Life engine (Y1): utility-based choice, her own life, habit rhythm, small goals (Accepted — design; no code, 2026-11-21)
- **Context:**
  - Eray (2026-11-21): "olasılıklar rastgele gerçekleşirse doğal olmaz; oyunlardaki Utility AI gibi bir şey şart, daha
    iyisi varsa onu kullan." (if the possibilities happen at random, it won't be natural; something like the Utility AI
    in games is a must; if there is something better, use that.) Vision §8C (Appendix E), `ERAY_VIZYON_VE_KARARLAR`
    §2.14.
  - ADR-048's urge engine fires independently on each channel; `initiative.tick` tries in a fixed order and the first
    one that fires wins.
    The options are not compared and there is no "why" record; Lucy has no hobby, no changing likes, no habit, no goal
    (ADR-037 accepted, not implemented).
  - Design `docs/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md`; plan
    `docs/superpowers/plans/2026-11-21-y1-yasam-motoru.md`.
  - Eray's "tam yetki" (full authority) instruction: K1–K16 are Claude decisions; Eray can correct them.
- **Decision:**
  1. **Three layers:** reflex (0 tokens, no decision; C5) → arbiter (0-token utility choice; Y1) → brain (LLM only for
     the content of the chosen words, the chosen real work, reflection at a meaningful boundary).
  2. **Ripening ≠ decision (K1):** the probabilistic firing of an urge is "it comes to mind"; the arbiter chooses what
     to do. Speech is a candidate only when its own channel is ripe. The chosen option spends the urge by its `tatmin`
     share; an unchosen ripe channel is partly spent.
  3. **Arbiter (`core/mind/arbiter.py`):** the options produced by advertisers pass through absolute gates (floor,
     presence, manners/body receptivity, G-SEC, executor), are scored in IAUS form (response curves, `ve`/`veya`
     combination, importance, continuation), are chosen by weight in the top band; "nothing" is always a candidate;
     the decision is recorded with a number-free Turkish reason; the `yasam.karar` event is published.
  4. **Verb + activity (`core/mind/advertisers.py`):** a verb is a general capability (executor + availability); an
     activity is verb + topic + context, as catalog data. A new hobby is a catalog row, not code.
  5. **Her own life (`core/mind/life.py`, `data/life.json`):** catalog (persona prior + acquired), liking (prior +
     fading experience), satiation, habit (time of day only as learned context), Eray's rhythm → `mood` energy resting
     target (exactly the same with no data), encounters.
  6. **Enjoyment** is 0 tokens and from evidence; a **goal** is a type inside `will`; **reflection**
     (`core/mind/life_review.py`) is a single `learn` call at a meaningful boundary, with structural validation.
  7. **An `el` activity** creates a wish; tool work goes through the `will`/`autonomy`/`red_line` path; `autonomy`'s
     die becomes an arbiter option (K15).
  8. **Flag `yasam.v1`** is a default-on fuse; there is no old independent dice path.
- **Alternatives:** pure urge (remained as input), behavior tree (hand-ordered rules, §5A), GOAP and HTN (a second
  planner clashing with the task engine), LLM at every moment (waste, latency), pure Utility AI (cannot invent new
  interests) — rejected.
- **Consequences:**
  - ADR-037's Agenda (L6) and interest model (L1) are realized by this decision; `yasam.v1` instead of `life.v1`; the
    interest store is `data/life.json` (K10). The choice part of the ADR-017 Agenda is the arbiter.
  - C4 (the `izle` verb, `merak.ilgi` ← liking, emotion while watching), C5 (body intents as arbiter options,
    `bakisla`, corner/middle, reflex layer), C6 (recognition + reflection in a single call, tone component, memories),
    Y2 (`yaz`/`duzenle`/`uret`) plug into this core.
  - Step 4's `autonomy.tick` die is removed (K15).
- **Remaining numbers:** only `ic_dunya.yasam` (the flow of the inner world, with daily drift), `yasam.etkinlikler`
  (character data), engineering ring/fuse values. No clock, quota, counter or waiting time.
- **Status:** Accepted — design; no code. Implementation after the cleanup of the old `canlilik.v1` path.

## Decisions only Eray can make (work proceeds with the defaults)

- **E1:** "Is the starting list of things Lucy likes suitable?"
  - **Default:** the example list Claude derived from the personality (`yasam.etkinlikler`): messing with Eray,
    wandering on empty screens, thinking about her memories, watching Eray's game and what he watches, chasing the
    cursor, sitting on a window edge swinging her legs, digging into a topic, listening to music, organizing her
    music/image archive, keeping a diary, making something, watching her own video. Lucy changes it as she lives; you
    can veto something (ADR-037 decision 1).
- **E2:** "Should Lucy keep locally what kind of work you do at which hours (type only: game/work/watching/none; no
  window name), so that she can learn your daily rhythm?"
  - **Default: yes**, in `data/life.json`, roughly the last two weeks.
- **E3:** "Should Lucy's energy follow your day (eager toward the hours you play games, calm in your calm hours)?"
  - **Default: yes**, gradually as data accumulates.
- **E4:** "Should Lucy explain the reason for something she did on her own only when asked?"
  - **Default: only when asked**; she does not offer explanations on her own.
- **E5:** "Should Lucy tell you when she picks up a new interest or sets a goal?"
  - **Default:** she does not announce it on her own; she tells it if it comes up naturally in conversation or if you
    ask.
- **E6:** "Should the life engine's fuse (`yasam.v1`) start on?"
  - **Default: on.** If you turn it off, Lucy starts nothing on her own; she only replies.
