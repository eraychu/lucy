# AI_HANDOFF — one page between sessions

> Last updated: 2026-12-15. Keep this file one page: status, the plan, blockers, open questions. Details go to
> `.superpowers/sdd/<work>/`; finished history goes to `docs/archive/`. The full previous logbook (up to 2026-12-14
> morning) is `docs/archive/AI_HANDOFF_ARSIV_2026-12.md`; older archives sit next to it.

## 1. Where we are
- Branch `lucy/anayasa-2026-11-20`, not pushed; no remote and no off-machine backup yet (ask Eray).
- Last code commit `20cbea2` (12-14): thinking on chat streams, Opus on deep tool turns, [HAFIZA] 12k, history 40–60,
  Natsuki-flavoured temperament, loudness curve, VALORANT watching, side talk as episodes. Suite 368/0 + lint.
  Built, NOT verified in Eray's real use.
- **Anthropic API credit is empty** (12-14 01:12; Eray cannot top up now). Since `b5ab976` Lucy falls back first to
  DeepSeek V4.1 Flash on Deploy (keys `DEPLOY_API_KEY_1..4` in `.env`, ~$1 each, $0.10/$0.35 per 1M); understanding
  eval on it 1.000 (`--sample 40`). Development tests still run free on the bench.
- Real use costs ~$2.55 per talk hour (`python tools/spend_report.py`); eval/rehearsal copies now journal their spend
  (`c01dbd6`; before that most dev spend was unrecorded).
- **Subscription CLI sign-in** (used by the free bench, `claude -p`) expires 2026-12-18..21: Eray runs
  `claude auth login` before then.

## 2. Diagnosis 2026-12-14 (Eray agreed with every point)
Why development stalled: work did not reach his experience (huge uncommitted waves, nothing live), order drifted to
what we could build without him, heavy docs/rules, the credit went to our own tests, and we measured evals instead of
him. What he wants most: real conversation + an assistant that does his work. Blind test on five of his real 12-08
turns: today's full prompt won none; persona-only and a bare persona won; the worst lines came from wrong addressee
(a guest's side talk answered as if to her) and stale memories. Details: `docs/LESSONS.md`, memory note
`blind-test-1214-lean-wins`. Bench scripts (prototype): scratchpad `abl/capture.py`, `abl/variants.py` of session
c55692d4 (to be moved into `tools/`).

## 3. The plan until credit returns (Eray: "başla", 2026-12-14)
1. **Process reset** — DONE 12-14: one-page `CLAUDE.md` (old: `docs/archive/CLAUDE_MD_2026-12-14.md`), this page,
   `docs/LOCKED_CORE.md`, `docs/LESSONS.md`, decisions in `ERAY_VIZYON_VE_KARARLAR.md` §2.22.
2. **Free replay bench** — DONE `ff11449`: `tools/replay_bench.py` (sessions / run / sheet / reveal). Instruction
   cleanup for agents (memory 38→17 notes, AGENTS/GEMINI, critic, docs) — DONE `23133b0`.
3. **Lean context + turn flow** — design `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` (local). Slice 1 (lean
   per-turn block, switch `prompt.lean` / `JARVIS_PROMPT_LEAN`, default OFF, re-stream skipped) DONE `748b18e`, suite
   370/0. Slice 2 (read-only pull hands inline in chat: memory_lookup, hatirla, defter/kendim read, new `durumum`) DONE
   `44209cb`, suite 371/0; seen: a late understanding can still escalate a pulled turn to the tool lane. Slice 3 (`2870b63`: call sense via Core Audio sessions, `core/presence/company.py`, understanding schema v14 `yaninda`, eval 1.000; live Discord check open) DONE. Slice 4 (`1b9f164`: one `core/turn/verdict.py` TurnVerdict — one clock/kind/late flag read by LaneGate, dialog_loop `_gate`/`_late_*`, chat_escape; a late recall verdict no longer redoes her inline answer; suite 373/0, live check open: spoken recall question with a late understanding stays chat, a real file/web request still reaches the tool lane).
   Original scope: per-turn prompt = persona + history + few facts; memories, diary, holds,
   past sessions pulled by her hands; fix addressee (who is Eray talking to); remove the double 3 s gate and the
   re-stream. Behind a switch, old path kept until Eray has used the new one. Measured on the bench first.
   Lean test coverage (2026-12-14): a full suite under `JARVIS_PROMPT_LEAN=1` found 10 failures, all test expectations (fake streams without `pull=`, chat-lane tool list/line, screen-note placement), no lost protection; fixed. `tests/lean_lanes_test.py` now runs 10 lane-sensitive tests again with lean ON inside every suite run (`LEAN_PASS`; add new lane tests there) and pins `lane.lean_recall`: under lean a memory-only (`bellek`) plan goes to the chat lane with pull hands (write = `need_hands`, scope kept), off path unchanged.
4. **Spend ledger** — DONE `c01dbd6`. Research answered: Lucy's own chat may NOT run on the Max subscription (consumer
   terms: automated access only via API key; apps must use API keys) — not built.
When credit returns: Eray uses the lean Lucy freely; we read his real logs.

## 3B. Overnight run 2026-12-14 → 15 (Eray asleep; done, suite 376/0 off, lean pass 35, lint green)
- Lean slices 3 (`2870b63` call sense + company store + schema v14 `yaninda`), 4 (`1b9f164` one TurnVerdict; a pulled
  recall turn is not escalated late), lean test pass (`bebe31a`), lean ON in `jarvisModel.bat` (`8db3141`).
- Assistant work: `tools/work_eval.py` 14/14 true on Deploy (`7111fa0` critic full results, Get-ChildItem read);
  tool lane lean too (`c7fa611`, 45k→34k system chars, latency unchanged ~13 s median: rounds dominate).
- Tool definitions (87, ~62-78k chars, ~70% of a request): measured in `.superpowers/sdd/.../TOOLDEFS.md` — Deploy
  cache hits; pruning saves only ~0.4-0.8 s/call warm. Recommendation: keep ADR-043 T8 on Claude; optional hybrid
  (core + family + `need_more_tools`) on the backup brain only; low priority. Next speed lever = fewer rounds.
- Where tool-turn time goes (round accounting, `work_eval.py --timeline`, 12-15): ~34% waiting for the understanding (3-6 s,
  300-460 output tokens, before the first tool round), ~52% model rounds (~2.2 s each, 38 rounds/14 turns, the model takes one
  call per round), ~4% critic, ~5% tool latency; code overhead ~0. Prompt line "you may chain calls" measured: no win, not
  shipped. Shipped: held-back chain steps (`core/turn/chain.py`). Levers left: speculative first round while the
  understanding runs (read-only first calls only), pruned tool list (TOOLDEFS.md), critic tail (Gemini 8-11 s twice).
- "Beynim yedekte" said once then quiet (`bd08607`); learner stores validity/private, no keyword gate (`2465607`).
- Memory cleanup ready, NOT applied: `python tools/memory_cleanup.py show` / `dry-run` / `apply --groups ...`
  (`e9917d4`; verified backup, archive tables, `restore`). Groups D1 X1 M1-5 T1-10 R1; sensitive S1-S12 and cat-or-fox
  Q1/Q2 one by one. Waits Eray's yes per group.
- Blind sheet for Eray: `.superpowers/sdd/2026-12-14-lean-context/BLIND_SHEET_1215.md` (10 turns, A/B/C = original,
  full, lean; key in `Jarvis-wt/bench/night_1214_sheet`, `replay_bench.py reveal`).
- Live checks open (need Eray): Discord call with a friend → she stays out; spoken "geçen sefer ne konuşmuştuk" →
  answered inline; shell/app/screen hands untested on the backup brain.
- Deploy spend: the ledger booked $3.79 of backup-brain dev spend on 12-14 (evals/agents) at full input price because
  OpenAI-shaped cache hits were not read (fixed `94c599a`); real spend is lower but unknown — Eray reads the balance at
  portal.deploy.com. All 4 keys answered at the end of the night. No more paid dev runs until he has seen it: Lucy's
  own use comes first on that credit. (12-15: $105 added; see §3C.)

## 3C. Day 2026-12-15 (Eray awake; he uses her after this)
- Eray put $105 on one Deploy account. Paid dev runs: zero by default, at most one at a day's end (cost stated).
- Body: code-picked moves removed (`42da493`: idle fidget clock, mood-gesture clock, urge-alone gesture). Eray:
  "sürekli saçma animasyonlar devreye giriyor durduk yere".
- Backup-brain losses fixed: Anthropic "credit balance is too low" = billing, key off (`4a79824`); Deploy leads her
  background purposes, diary has a backup, laughter sensing ON in the launcher (shadow: measure first) (`317d13a`).
- Kernel anti-cheat input lock lifted on Eray's word; the game is a fact only (`e00cf0b`); no game-specific rules.
- Bench on the brain she runs: `replay_bench.py run --runner deploy` (`c528fc2`). 20 real turns lean on DeepSeek:
  $0.014, competent but flatter / less tsundere than Claude lean (agent read). Blind sheet for Eray (original / lean
  Claude / lean DeepSeek): `.superpowers/sdd/2026-12-14-lean-context/BLIND_SHEET_DEEPSEEK_1215.md`, key in
  `Jarvis-wt/bench/deepseek_1215/sheet_key.json`. If DeepSeek loses: persona/example tuning for DeepSeek first, then a
  stronger chat model, then Claude credit for chat only — his call.
- Judge (`b061790`): real use reaches it rarely; without Claude every judged call becomes a question. Deploy DeepSeek
  (6 missed lines on the corpus) and GLM 5.3 Flash (1/8 hard cases) measured NOT trustworthy; Claude stays the one
  trusted judge (`judge._GUVENILIR`, code). Every judged call now logs `yargıca gidiyor: ... bulgu=... icerik=...`.
  Option for Eray: a small Claude credit for the judge only (needs the judge chain kept on Claude while chat stays on
  DeepSeek).
- Focus-free hands (`hands.focus_free`): rehearsal still owed (design §5 in `.superpowers/sdd/2026-12-11-limit-run/
  FOCUS_FREE_HANDS_DESIGN.md`); needs no suite running and Eray off the mouse for 1-2 min.

- Later 12-15: persona "no tacked-on jab" (`e110660`); DeepSeek tool calls written as text now reach for her hands
  (`588bd1f`); Deploy model is DeepSeek Flash 1214 (`835342e`); focus-free hands ON after a live rehearsal (`fe6667a`).
- Brains now (`539dff0`, `fa404d1`): Anthropic credit empty. AWS ($100 credit, Paid plan, eu-central-1, SigV4 IAM user
  `lucy`; keys in `.env`) → Claude **Sonnet 4.6 on Bedrock** for chat / tool lane / live / diary / eyes; Deploy DeepSeek
  1214 ($104) for understanding, background (max effort where nobody waits) and backup. AWS keeps Sonnet 5.5 / Haiku 5.5
  / Opus 5.5 / GPT-6.2 Sol closed ("not available for this account"): Eray opened a support case + quota request; when
  open, set `BEDROCK_MODEL`. Judge: Deploy DeepSeek 1214 (high) is TRUSTED since `e05ab21` (whole corpus, every gate 0)
  after SISTEM_SILME stopped saying "Eray asked to delete permanently"; Bedrock Sonnet 4.6 not trusted (1/8 missed).
- Conversation tuned (this commit): compact persona (identity 17k → 4.5k chars) written from Eray's verbatim rubric and
  blind picks; blind Opus judge on 33 real turns: compact 114 / tuned 108 / old 104 (of 165), held-out 13 turns too.
  Will (irade) block no longer in her prompt ("bir şeyi asla geri çevirmemeli"; red lines stay). Own life `yasam.v1`
  OFF (env `JARVIS_YASAM_V1`), mood and its daily rhythm kept. Variant data: `Jarvis-wt/bench/tune_*`.
- Memory cleanup on Eray's per-group yes (data, not git): 83 knowledge rows (tests, old dev notes, stale "right now"
  events, misheard names), all 75 skills, 53 November session summaries withdrawn via `memory.curation` (reversible,
  logged); fox row corrected (his cat; "kuyruksuz tilki" is his nickname for Lucy). Verified backup
  `backups/memory/jarvis-pre-cleanup-2026-12-15.db`. Memories (36), impressions, messages untouched.
- Private GitHub repo `eraychu/lucy` (origin), history scanned clean first; push only on his word. `.venv` (unused),
  `.vscode`, `GEMINI.md`, `Microsoft/`, `run_2627/` removed (folders to the Recycle Bin).
- Model switch merged on Eray's word (`efba7c7`, ADR-074): `LUCY_BRAIN` / `LUCY_CHEAP` (provider:model, comma =
  fallback order), optional `LUCY_DEEP`; vision / eyes / play gate on `model_policy.brain_sees()`, so her eyes really go
  to Bedrock Sonnet 4.6 now (before: OpenRouter outage route). Backup-brain lines are model-neutral ("asıl beynin").
- Money (console CSV 12-15): the $100 Anthropic credit = his use ~$20 + MY dev copies/evals ~$80 (12-12/13 alone
  $58); copies write their own ledgers, so `data/usage.json` hid it. Lock since now: `llm_gateway.paid_allowed()` —
  only his own Lucy builds paid keys (anthropic, bedrock, deploy, deepseek); copies / benches / dev tools need
  `LUCY_DEV_PAID=1`, set only after telling him the cost. `claude -p` benches eat his Max plan (62% weekly by 12-15).
- Owed: his real use after restart (new persona + clean memory first; vision after the model-switch merge, DSML
  leaks, judge-reason lines, laughter shadow log). Next: assistant work from his real daily requests (internet info,
  files/folders, game/settings help), then a "pencere düzenle" skill: arrange windows his usual way.

## 4. Open questions for Eray
- Older open items (guest voice authority, money approvals typed-only, downloads list, persona line 126) are listed in
  the archive §0/§3A; not urgent.

## 5. Owed live checks (only from his free use, no checklist for him)
Loudness by ear; Natsuki lines; first greeting without "X gün kapalıydım"; a guest's speech not answered as if to her.
