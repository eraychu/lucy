# AI_HANDOFF — one page between sessions

> Last updated: 2026-12-15 08:00. Keep this file one page: status, order of work, owed checks. Details go to
> `.superpowers/sdd/<work>/`; history to `docs/archive/` (the full day 12-14/15 logbook: `AI_HANDOFF_2026-12-15.md`).

## 1. Where we are
- Branch `lucy/anayasa-2026-11-20`. Private GitHub repo `eraychu/lucy` (origin) holds up to `0dff469`; the last 4
  commits are local. Push only on Eray's word.
- Last commits: `a7b2739` compact persona (identity 17k → 4.5k chars, from his blind picks; will block out of the
  prompt; she does what he asks, red lines asked first), own life off; `d943510` model switch merged; `b03015f` paid
  lock. Suite 380/1 (sandbox_eval's positive controls fail while the desktop holds cursor/clipboard), lint green.
- **Built, NOT verified in his real use:** compact persona, clean memory, eyes on Bedrock Sonnet, quiet mode.
- **Brains (ADR-074, change = a setting, no code):** `LUCY_BRAIN` default `bedrock:eu.anthropic.claude-sonnet-4-6`
  (chat, live, diary, vision, play); `LUCY_CHEAP` default `deploy:deepseek-ai/deepseek-v4.1-flash-1214`
  (understanding, background max effort, backup). Judge: written chain in `config/agents.json`; trusted pairs in
  `judge._GUVENILIR` (Deploy 1214 measured trusted; Bedrock Sonnet 4.6 not). Sonnet 5.x on Bedrock waits on his AWS
  support case.
- **Money:** Anthropic credit empty — console CSV: ~$20 his use, ~$80 MY dev copies/evals (12-12/13 alone $58; copies
  write their own ledgers, so `data/usage.json` hid it). Left: AWS $100 (Bedrock), Deploy $104. **Paid lock**
  (`llm_gateway.paid_allowed()`): only his own Lucy builds paid keys; copies, benches, dev tools need
  `LUCY_DEV_PAID=1`, set only after telling him the cost. `claude -p` benches eat his Max plan (62% weekly used,
  resets 12-19). His CLI sign-in for `claude -p` expires 12-18..21 (`claude auth login`).
- **Quiet mode:** `yasam.v1` off (env `JARVIS_YASAM_V1`): she never speaks first, no own-life loop, no curiosity
  looks; job news and his narration mode still speak; mood and its daily rhythm stay. Eray: "Sessiz kalsın". If he
  misses her speaking up when he is quiet, turn on only that part.
- **Memory cleaned** via `memory.curation` (reversible, logged): 83 knowledge rows (tests, old dev notes, stale "right
  now" events, misheard names), all 75 skills, 53 November summaries; the fox row is his nickname for Lucy (his pet is
  a cat). Backup `backups/memory/jarvis-pre-cleanup-2026-12-15.db`. 36 memories, impressions, messages untouched.
  **Root cause still open:** the learner writes passing remarks, misheard names and "right now" events as lasting
  facts, so junk will come back.

- **Body (12-15 evening, Eray: animation before use):** the 11-25 Unity spike was never shown or decided; now a 42 s
  "alive Lucy" demo in `C:\Users\Eraychu\LucyUnitySpike` (outside git): `Assets/Scripts/Demo/LucyPerformer.cs`
  (breathing, gaze + saccades, blinks, speech-driven nods/lips/expressions/hands, carried dangle), `HairPhysics.cs`
  (hair was stiffness 0.70 / gravity 0), `DemoDirector.cs`; skirt cloth fix: self-collision 0.024 → 0.008 (black
  shards). Run: `bash tools/demo_run.sh` then `python tools/encode_demo.py`. Unity Personal licence re-activated
  (CLI `unity auth login` + `license activate`). **Waiting on his verdict** → port the body to Unity or fix the model.
  Round 2 after his "videoyu izlemedin mi" (hands in chest, open-hand pointing, jelly skirt): two-bone IK hands
  with torso/bust keep-out (0 frames inside), finger poses in muscle space (fist/point/open/soft, wagging index),
  cloth 1.0/0.8/0.35 (settles in ~0.5 s vs 13 wobbles), hair 0.5→0.15 stiffness. Physics bench: `-physics` +
  `tools/phys_variant.sh`. He said "ne gerekiyorsa yap" toward VTuber physics: next is Magica Cloth 2 (Asset Store,
  he buys it; I import) for skirt + hair. Model is VRoid Studio 2.16 with preset outfit parts (stacked thin skirt
  shells). `-testskirt` (generated single-layer skirt) twirls with real hem waves but reads flat/cheap without a
  designed outfit: the look needs a well-made outfit + Magica, not only solver settings. Motion plan: Bandai Namco mocap
  (downloaded to LucyUnitySpike/External, 3077 BVH, CC BY-NC; `tools/bvh_to_json.py` retargets onto Lucy, `-preview`
  plays BN_* clips; no-name paid packs rejected by Eray) + performer layer, then
  text-to-motion with cache (his GPU is AMD RX 6650 XT 8 GB: no official Windows PyTorch; test in cloud first).

## 2. Order of work (Eray 12-15)
1. **He uses her; we read his real logs** (`logs/jarvis.log`, `data/usage.json`, her lines) and fix what he felt.
   First open: check the boot log for errors; eyes on a real screen; DSML leaks; judge-reason lines.
2. **Memory writer** (`memory/learner.py`, `memory/knowledge.py`): validity / expiry for transient events, no person
   from a single misheard name, no dev chatter as facts.
3. **Assistant work** from his real daily requests (he asks these constantly): internet info, files/folders,
   game/settings help. Build a small bench from his own requests, measure done / not done, then fix. Then a
   **"pencere düzenle" skill**: arrange windows his usual way (right = main monitor, left = vertical).
4. Later: screen watching like Gemini Live (memory note `screen-watching-plan`), working beside him while he uses the
   mouse (background control first, then her own desktop), thin core (one model call with tools; drop the separate
   understanding call, ~35% of tokens), selling-readiness.
- Parked: animation (own session), her own life, watching/playing together.

## 3. Owed / open
- Live checks (from his free use, no checklist): Discord call with a friend → she stays out; spoken "geçen sefer ne
  konuşmuştuk" → answered inline; loudness by ear; first greeting without "X gün kapalıydım".
- Tools: `tools/replay_bench.py` (his real turns, blind sheets), `tools/work_eval.py`, `tools/spend_report.py`,
  `tools/memory_cleanup.py` (built, unused: curation did the cleanup).
- Side session "Kod temizliği: model seçimi tek ayara" is done and merged; its worktree `Jarvis-wt/modelswitch` can go.
- Older open items (guest voice authority, money approvals typed-only, downloads list) are in the archive.

## 4. Lessons from 12-15
- Money questions: read the provider console, never `data/usage.json` alone. Say what a bench costs, plan % too.
- Speak to Eray like a friend, honest about small effects; he judges her lines, not our evals.
- A firm-limit change (money) goes into code, not only into a note.
