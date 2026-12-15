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
  6.6.0. `Assets/Scripts/Demo/LucyMagica.cs` builds it at runtime. **Round 3 (default, sent
  `Evidence/lucy_magica_r3.mp4` + `_r3_vs_r2.mp4`):** skirt = MeshCloth on its real surface (triangles cut out of
  Body, 3.5 cm waist band pinned, shell weld 0.03: 0.015 = black shards, 0.05 = notches; `-mcsub 1` tore holes),
  double-sided copies of its materials; no hand colliders on the skirt (they pinched cloth against the thigh =
  holes); instead `LucyPerformer.SkirtClear` keeps each palm on last frame's simulated skirt surface
  (`LucyMagica.SkirtRadiusToward`), plus a thigh keep-out. Hair: back AutomaticMesh (angle 0.01, bend 0.3, gravity
  2, centrifugal 0.25), bangs FrontHair. Breeze: one MagicaWindZone, main 2. `DemoLook`: key light 35,145 + soft
  shadows (toon shade side; cast shadows barely show on MToon). CoatSkirt chains skin no vertices. Old paths:
  `-mcbone`, `-nomagica`. Benches: `bash tools/mc_bench.sh <tag> [args]` (`-physics`; `-sit` sits on a stool),
  `tools/mc_diag.py`, `tools/mc_strip.py`, short takes via `LucyDemo.exe -length 3.6 -out <dir>`. Eray: round 2
  "çok daha iyi", wants 10x more. Open: seated, cloth bridges between the thighs (pose has knees apart); skirt mesh
  low-poly (346 verts); the outfit itself (VRoid preset) caps the look. **Next:** curated Bandai Namco clips.
- **Model v2 (12-15):** `bash tools/model/build_v2.sh` (Blender 5.3 + VRM add-on, scripted from the untouched
  `model/lucy.vrm`; backups `backups/model_2026-12-15/`) -> `model/lucy_v2/lucy_v2.vrm` (3D satin bows with folds +
  V-cut tails on VRM springs, spiral roses, pearls/crystals, chest bow, black nape bow, fishbone clip, paw band-aid,
  scar through the left brow) and `lucy_v2_ink.vrm` (+ lace garter thigh tattoo, collarbone thorn vine, ankle paws, ear
  + cat-ear piercings). Unity: `LUCY_MODEL=v2|v2ink`, `bash tools/v2_run.sh` (Build/DemoV2*), `tools/strips.py`.
  Sent before/after sheets + both 42 s demos; waiting on his eye. Cat tail rejected. Known: in the fast twirl the
  bow-tail ends poke under the lifted skirt. Not yet in his daily body (`lucy.vrm` unchanged) — swap on his yes.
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
