# AI_HANDOFF — one page between sessions

> Last updated: 2026-12-14. Keep this file one page: status, the plan, blockers, open questions. Details go to
> `.superpowers/sdd/<work>/`; finished history goes to `docs/archive/`. The full previous logbook (up to 2026-12-14
> morning) is `docs/archive/AI_HANDOFF_ARSIV_2026-12.md`; older archives sit next to it.

## 1. Where we are
- Branch `lucy/anayasa-2026-11-20`, not pushed; no remote and no off-machine backup yet (ask Eray).
- Last code commit `20cbea2` (12-14): thinking on chat streams, Opus on deep tool turns, [HAFIZA] 12k, history 40–60,
  Natsuki-flavoured temperament, loudness curve, VALORANT watching, side talk as episodes. Suite 368/0 + lint.
  Built, NOT verified in Eray's real use.
- **Blocker:** Anthropic API credit ran out 12-14 01:12; Eray cannot top up right now. Lucy falls back to weaker
  models until then. Work until credit returns must spend no API credit.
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
2. **Free replay bench** in `tools/`: capture her exact chat request for a real past turn (no network), run variants on
   the subscription, blind sheet for Eray. Test set = his real conversations (`memory/jarvis.db` `messages`).
3. **Lean context + turn flow** (together): per-turn prompt = persona + history + few facts; memories, diary, holds,
   past sessions pulled by her hands; fix addressee (who is Eray talking to); remove the double 3 s gate and the
   re-stream. Behind a switch, old path kept until Eray has used the new one. Measured on the bench first.
4. **Spend ledger**: every call of every copy in one ledger; dollars per hour of real use. Open research: may Lucy's
   own chat use Eray's Max subscription (terms of use, latency)?
When credit returns: Eray uses the lean Lucy freely; we read his real logs.

## 4. Open questions for Eray
- Off-machine backup: a private GitHub repo or a disk copy?
- Older open items (guest voice authority, money approvals typed-only, downloads list, persona line 126) are listed in
  the archive §0/§3A; not urgent.

## 5. Owed live checks (only from his free use, no checklist for him)
Loudness by ear; Natsuki lines; first greeting without "X gün kapalıydım"; a guest's speech not answered as if to her.
