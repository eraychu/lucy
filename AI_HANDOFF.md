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
   `44209cb`, suite 371/0; seen: a late understanding can still escalate a pulled turn to the tool lane. Next: slice 3 presence/addressee (call sense, `yaninda`), slice 4 one verdict.
   Original scope: per-turn prompt = persona + history + few facts; memories, diary, holds,
   past sessions pulled by her hands; fix addressee (who is Eray talking to); remove the double 3 s gate and the
   re-stream. Behind a switch, old path kept until Eray has used the new one. Measured on the bench first.
4. **Spend ledger** — DONE `c01dbd6`. Research answered: Lucy's own chat may NOT run on the Max subscription (consumer
   terms: automated access only via API key; apps must use API keys) — not built.
When credit returns: Eray uses the lean Lucy freely; we read his real logs.

## 4. Open questions for Eray
- Off-machine backup: a private GitHub repo or a disk copy?
- Older open items (guest voice authority, money approvals typed-only, downloads list, persona line 126) are listed in
  the archive §0/§3A; not urgent.

## 5. Owed live checks (only from his free use, no checklist for him)
Loudness by ear; Natsuki lines; first greeting without "X gün kapalıydım"; a guest's speech not answered as if to her.
