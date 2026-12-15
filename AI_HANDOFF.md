# AI_HANDOFF — the board

> Last updated: 2026-12-15 (rebuilt as a bets board on Eray's word). Rewrite it once at session end; keep it one page.
> Full earlier logs: `docs/archive/AI_HANDOFF_2026-12-15.md` (day log), `docs/archive/AI_HANDOFF_2026-12-15_evening.md`
> (body details: Unity demo, physics bench, mocap).

## Opening move for the next session
Read his logs since 12-15. If he used her: fix what he felt, first. Otherwise go straight at **Bet 2** (build the bench
from his real requests and push the done-rate up) and **Bet 1's memory writer** in parallel — both need nothing from him.

## The board
Each bet: where it stands, what "great" looks like (the proof bar), the next big move.

### Bet 1 — She talks like someone who truly knows him
- **Now:** compact persona from his blind picks (17k → 4.5k chars), lean prompt, memory cleaned (backup
  `backups/memory/jarvis-pre-cleanup-2026-12-15.db`), quiet mode (`yasam.v1` off: she never speaks first; mood rhythm
  stays). All built, **not verified** in his use.
- **Great:** on a blind replay of his real turns she wins over bare Claude every time; a week of his logs has zero
  nonsense lines; she brings up the right past thing unprompted and it lands.
- **Next:** the memory writer (`memory/learner.py`, `memory/knowledge.py`) still turns passing remarks, misheard names
  and "right now" events into lasting facts — junk will return. Redesign it around validity/expiry and evidence, not
  patches. Then a replay-bench round on fresh turns.

### Bet 2 — She does his work
- **Now:** focus-free named-control hands on by default; tool lane lean; `tools/work_eval.py` exists (paid — runs on
  Deploy; at most one per day, cost stated).
- **Great:** ≥90% of his real spoken requests (web info, files/folders, installs, settings, game settings, window
  layout) done end to end on the first try, reported in one line.
- **Next:** mine his real requests from logs into a free bench; measure done / not done; kill the biggest failure class.
  Then the "pencere düzenle" skill: windows his usual way (right = main monitor, left = vertical monitor).

### Bet 3 — She sees
- **Now:** eyes on Bedrock Sonnet 4.6; plan in memory note `screen-watching-plan` (change gate + cheap eye + Sonnet on
  demand, Gemini-Live-like; free tiers OK).
- **Great:** she follows what is on his screen live and speaks only when it is worth it.
- **Next:** prototype the change gate + cheap eye; measure cost per hour of real use.

### Bet 4 — She is alive on screen
- **Order (Eray 12-15):** "Paralel gitsin" — runs side by side with Bets 1–2, not before them.
- **Now:** Unity "alive Lucy" demo in `C:\Users\Eraychu\LucyUnitySpike` (outside git): breathing, gaze, blinks,
  speech-driven gestures, IK hands, finger poses, hair/cloth tuned; Bandai Namco mocap retargets onto her
  (`tools/bvh_to_json.py`, CC BY-NC). Run: `bash tools/demo_run.sh` then `python tools/encode_demo.py`.
- **Magica Cloth 2 (12-15, his bar: "VTuber'lar kıskansın", 10x a VTuber):** v2.18.3 from his zip (non-Store
  packaging, code scanned clean; a sold build needs a Store licence), examples left out, `com.unity.collections`
  6.6.0. `Assets/Scripts/Demo/LucyMagica.cs` builds at runtime. **Round 2 (default):** skirt = MeshCloth on the real
  surface: skirt triangles cut out of Body into their own renderer, 3.5 cm waist band pinned, proxy weld 0.05 m
  (0.015 left the 5 shells apart = black shards), SoftSkirt + damping 0.2 + centrifugal 0.3. Back hair AutomaticMesh
  (angle 0.01, bend 0.3, gravity 2, damping 0.05, centrifugal 0.25; 0.5+ tore the tips), bangs FrontHair. CoatSkirt
  chains skin no vertices (left alone). Round 1 bone ring: `-mcbone`; old Unity Cloth: `-nomagica`.
  Eray on round 1: pointed and bone-like, "oturduğu zaman havada duracak"; the `-physics -sit` bench proved it
  (bone skirt tents up when seated, mesh skirt drapes on the lap). Bench: `bash tools/mc_bench.sh <tag> [args]`,
  `python tools/mc_diag.py <tags>` (`-mcdiag`), `tools/mc_strip.py`. Sent `Evidence/lucy_magica_r2.mp4` +
  `lucy_magica_r2_vs_r1.mp4`; waiting on his eye. Open: a little drape into the gap between the thighs when seated
  (underwear shows a bit from the front); skirt mesh is low-poly (346 verts). **Next:** 40-60 curated Bandai Namco
  clips into the main demo. The look also needs a designed outfit, not only solver settings.
- **Great:** a body that reads as a real character on his desktop; motion from mocap + a performer layer, later
  text-to-motion (his GPU is AMD RX 6650 XT 8 GB: test in cloud first).
- **Rule:** check dense frame strips of every action before sending him a video.

### Bet 5 — Fast and cheap to run
- **Now:** brains are two settings (ADR-074): `LUCY_BRAIN` = Bedrock Sonnet 4.6 (chat, live, diary, vision, play),
  `LUCY_CHEAP` = Deploy DeepSeek V4.1 Flash 1214 (understanding, background, backup). Judge chain in
  `config/agents.json`; trusted pairs in `judge._GUVENILIR`.
- **Great:** one thin core — a single model call with tools (drop the separate understanding call, ~35% of tokens);
  replies start in under a second; spend read as dollars per hour of real use.
- **Next:** design the thin core with a critic agent; prototype on a copy; compare on the replay bench.

### Parked (Eray unparks)
Watching / playing together, her own life, self-improvement, selling-readiness. Details: memory `parked-wishes`.

## Live facts
- Branch `lucy/anayasa-2026-11-20`; origin `eraychu/lucy` is behind the local branch; push only on his word.
- Suite 380/1 (sandbox_eval positive controls fail while the desktop holds cursor/clipboard); lint green.
- **Money:** Anthropic API credit empty. Left: AWS $100 (Bedrock; whether it covers Claude Marketplace use is not yet
  confirmed in Billing; Sonnet 5.x waits on his AWS support case), Deploy ~$104. `claude -p` benches use his Max plan
  (62% weekly by 12-15, resets 12-19); his CLI sign-in expires 12-18..21 (`claude auth login`).
- Live checks owed from his free use (no checklist for him): Discord call with a friend → she stays out; "geçen sefer
  ne konuşmuştuk" answered inline; loudness by ear; first greeting without "X gün kapalıydım".
- Cleanup: worktree `Jarvis-wt/modelswitch` is merged and can go.
