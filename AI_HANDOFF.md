# AI_HANDOFF — one page between sessions

> Last updated: 2026-12-14. Keep this file one page: status, the plan, blockers, open questions. Details go to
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

## 3B. Overnight run 2026-12-14 (Eray asleep: "ben uyanana kadar çalışmaya devam et"; after each task step back, look at
the big picture, plan the next move, continue; don't ask at each step — memory `dont-ask-each-step`)
Order: (1) slice 3 presence/addressee (agent running, commits itself) → (2) slice 4 one verdict + no late escalation of
a pulled turn → (3) turn `prompt.lean` ON for his use in the launcher (`jarvisModel.bat` env `JARVIS_PROMPT_LEAN=1`;
one line back to undo) → (4) priority 2 "assistant that does his work": check the tool lane on the Deploy backup brain
on an isolated copy (open/close app, file task, web lookup; no destructive ops, no input while a game runs) and fix
what breaks → (5) bench: run lean vs full on ~20 of his real turns (free, `tools/replay_bench.py`), prepare a blind
sheet for when he wakes (no checklist; one short sheet) → (6) Eray-card time-bound facts and stale memories: propose,
do not delete his data. Limits: no real Lucy with an open mic; Deploy spend only (cents); full suite + lint before each
commit touching locked core; record each step here.
Step 4 DONE 12-14: `tools/work_eval.py` (14 file/doc/web/reminder/system turns on the Deploy backup brain, throw-away home, ground-truth
checks; table in `.superpowers/sdd/2026-12-14-lean-context/WORK_EVAL.md`): before 12 true / 2 weak, after 14 true, ~190 s and ~$0.19
per run. Fixed: the critic judged from 110-char result previews (false rejection -> re-run -> invented confession), and
`Get-ChildItem -File/-Directory` went opaque in the red-line shell parser (approval for a listing). Open: tool lane is slow
(8-23 s, ~45k system chars per call, no lean block), "yedek beyin" said in ~4/14 answers, shell/app/screen hands untested.

Slice 5 DONE 12-14 (lean tool lane, not live-verified): under `prompt.lean` the tool lane gets `lean_context.build_tool` (chat-lane lean block + tool facts, 5 memory records) instead of the 17.6k full block: system chars per tool call 45.4k -> 34.0k, work eval still 14/14 true, $0.188 -> $0.174, latency within noise (a call is ~2.4 s either way). Biggest remaining per-round weight: the 88 tool definitions (78k chars, fixed list by T8/ADR-043) — pruning by family is Eray's call. Details: `WORK_EVAL.md` "Slice 5".
Fix 12-14 "yedek beyin" nag: `brain_fallback.told` is now set structurally (`note_spoken` on `LUCY_SPOKE`: the first line she says after the news form of the fact reached a turn); told -> `fact_line` becomes quiet self-knowledge (still answers "hangi beyin?", no longer news). Test `tests/brain_fallback_test.py::test_told_once_then_quiet_self_knowledge`; not live-verified.
Fix 12-14 memory learner (spec: `.superpowers/sdd/2026-12-14-lean-context/MEMORY_PROPOSAL.md` §1/4/5): no keyword gate (model decides, format filter only); prompt without "HEDEF MESAJ"/JARVIS, refuses one-off names, moods, jokes, swear words, her own dev chatter; new records carry `validity` kalici/simdilik/o_gun + `valid_on` + `confidence` (+ `private`) in `metadata_json` (old rows = unknown, never aged); private is stored only when he asked (`explicit`); `profile_entities`/`profile_card` skip private and lapsed records (simdilik > 14 days, o_gun not today); the learner sees the 30 records most like the message + 10 newest; source excerpt = his own words. Test `tests/memory_learner_test.py`. Live probe on an isolated copy (Gemini backup brain, cents): junk dropped, twins updated, private respected mostly (a friend's breakup first stored unflagged, prompt tightened). Eray's data NOT touched: the clean-up (2a-2e, section 3) still waits his yes.

## 4. Open questions for Eray
- Off-machine backup: a private GitHub repo or a disk copy?
- Older open items (guest voice authority, money approvals typed-only, downloads list, persona line 126) are listed in
  the archive §0/§3A; not urgent.

## 5. Owed live checks (only from his free use, no checklist for him)
Loudness by ear; Natsuki lines; first greeting without "X gün kapalıydım"; a guest's speech not answered as if to her.
