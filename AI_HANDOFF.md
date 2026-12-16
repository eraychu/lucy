# AI_HANDOFF — the board

> Last updated: 2026-12-16 night (Bet 2: lean hands shipped). Board since 2026-12-15. Rewrite it once at session end; keep it one page.
> Full earlier logs: `docs/archive/AI_HANDOFF_2026-12-15.md` (day log), `docs/archive/AI_HANDOFF_2026-12-15_evening.md`
> (body details: Unity demo, physics bench, mocap).

## Opening move for the next session
Read his logs since 12-16 02:30: did he give her window jobs, and how did the lean hands feel? Fix what he felt first.
Then the biggest felt win left in Bet 2 is her BRAIN around the hands, not the hands: a 5-8 s window job is now ~1.6-2.2
understanding + 1.4-3.8 Sonnet first call + ~1-2 hands + 0.8-1.9 closing. Next move: the single-brain screen line
(`docs/HANDS_V3_DESIGN.md` "Next steps" 1) — locked core `brain.py`, so a critic agent reviews the design first.

## The board
Each bet: where it stands, what "great" looks like (the proof bar), the next big move.

### Bet 1 — She talks like someone who truly knows him
- **12-15 talk tuning (Eray: "gerçekten orada yaşayan birisi ... yapmacık istemiyorum"):** persona rewritten (warm
  under the tsundere, reaction first, no joke hunting, no closing extra sentence, inner notes never spoken as
  "kayıtlarımda"); lean static rules in human words, capability inventory out. 24 of his real chat turns, two blind
  judges: new 14-10 (Sonnet), 13-11 (Opus) over today's. Lessons: a quoted phrase in the persona ("sus ya") became a
  tic (7/24); few-shot examples were copied. Bench + judge sheets: `Jarvis-wt/bench/talk1215`. Built, **not verified**.
  Same day, on his "evet, temizle": memory 107 → 67 records through `memory.curation` (actor `claude`, every change
  undoable, log ids 213-269; backup `backups/memory/jarvis-pre-card-cleanup-2026-12-15.db`): junk (electricity, a
  swear-word note, username, monitors), dev-era feedback, one-off tasks and "right now" moments out; seven pet-name
  records merged into one; "şu anda" facts rewritten as dated ones; "küçük kız modeli" → her adult body. The writer
  that produced the junk is unchanged: it will come back until the memory-writer redesign lands.
- **Before that:** compact persona from his blind picks (17k → 4.5k chars), lean prompt, memory cleaned (backup
  `backups/memory/jarvis-pre-cleanup-2026-12-15.db`), quiet mode (`yasam.v1` off: she never speaks first; mood rhythm
  stays). All built, **not verified** in his use.
- **Great:** on a blind replay of his real turns she wins over bare Claude every time; a week of his logs has zero
  nonsense lines; she brings up the right past thing unprompted and it lands.
- **Next:** the memory writer (`memory/learner.py`, `memory/knowledge.py`) still turns passing remarks, misheard names
  and "right now" events into lasting facts — junk will return. Redesign it around validity/expiry and evidence, not
  patches. Then a replay-bench round on fresh turns.

### Bet 2 — She does his work
- **Now (12-16 night):** lean hands ON (`hands.lean`, `core/hands/lean.py`, design + measured tables in
  `docs/HANDS_V3_DESIGN.md`). A window job = the window's UIA tree in, short command lines out (DeepSeek 1214, no
  thinking, ~0.7 s), code runs them through the same gate and verifies; Lucy may write the lines herself
  (`ekranda_yap.adimlar`, zero hand calls). Falls back to the full executor (now on the cheap chain, never Sonnet).
  Live bench `--set gunluk` (her whole turn): Notepad append+save 90 s -> 7.4 s, Calculator 13.6 -> 5.6 s, Character
  Map fail -> 6.9 s, Settings 10 -> 7 s; old 3/4, lean 4/4. **Built and bench-verified, not yet seen in his use.**
- **Open:** Character Map varies by run (6.9 s via lean, or 93 s when the lean line misses and the executor takes
  over); Paint (pixel drag on a canvas) stays on the executor, 141 s pass / 150 s timeout; a newline written by `set`
  reached Notepad as nothing once in the bench while the same step through `cua_run.execute` keeps it (find the layer).
  Win11 Notepad restores a closed window's tabs: never close a test Notepad by window, close its tabs (the bench now
  does, `computer_eval._close_lucy_tabs`).
- **Red-line false positive fixed (12-16, bench T05 "read PC facts, write them to a desktop note"):** (1)
  `run_powershell`'s own header `DİZİN: <Lucy's folder>` was traced as content, so `c:\users\eraychu` looked derived
  in every later path under his profile; the folder a call ran in is now its own echo (`icerik.kendi_metni(args,
  arac)`, `tools.local.calisma_klasoru`), the output stays content. (2) `computer_eval` asked with no staged authority:
  bench turns were origin-less, the judges were told no request existed and every `istek` vote was dropped as
  "yargıç yok". It now stages `eray_turn` like the live loop. Test `tests/redline_local_facts_test.py`; offline corpus
  unchanged (gates 0). Bench re-run of T05 not done. Seen: no first-party Sonnet 5.5 judge tokens on 12-15/16
  (`data/usage.json`), every verdict came from Deploy 1017.
- **Great:** ≥90% of his real spoken requests done end to end on the first try, each faster than he would do it by hand
  ("benden hızlı"), reported in one line.
- **Next:** (1) single-brain screen line: pre-read the target window while he speaks (act only after his sentence
  ends), her first call holds the tree, she writes the lines, each line runs as it streams, understanding off the
  critical path; (2) muscle memory: the `skills` table learns only verified jobs, replays with zero model calls;
  (3) canvas jobs (Paint) in her own seat (Windows child session) or a drag command with element-relative coordinates.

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
  6.6.0. `Assets/Scripts/Demo/LucyMagica.cs` builds it at runtime. **Round 4 (default, sent
  `Evidence/lucy_magica_r4.mp4` + `_r4_vs_r3.mp4`), after his round-3 verdict (twirl opened flat, seated skirt did
  not sag, arm jittered, "eli değil eteği düzelt" - the body leads, the cloth yields):** skirt = MeshCloth on its real
  surface (cut out of Body, 3.5 cm waist band pinned, shell weld 0.03), double-sided copies of its materials; its rest
  shape is skinned to the hips (skirt + body seam row), not the thigh-parented skirt bones, so seated it drops between
  the knees; no skirt centrifugal force (0.3 made the flat disc); thigh capsules 0.11 (real leg 0.092: coarse cloth
  chords cut into the leg at 0.085/0.10); arm collider = one capsule elbow -> fingertip (`ArmPad`), which thins where
  the hand comes closer to the real thigh/hips than the cloth is thick (Magica averages opposite pushes to zero and the
  pinched cloth ended inside the leg). Nothing moves the hand for the cloth (the IK push was removed). Dead ends:
  one-sided arm pads (-mcpad: black lining folds out), two separate cloth layers (petticoat drifts through), hand-only
  colliders (pinch holes), subdivision (tears). Known: the walk clip's hand hangs inside the bell, so the cloth drapes
  over the hand; better arm motion fixes it. Hair: back AutomaticMesh, bangs FrontHair. Breeze: MagicaWindZone 2.
  `DemoLook`: key light 35,145 + soft shadows. Flags: `-mcbone`, `-nomagica`, `-mcskirtbones`, `-mcnohands`,
  `-mcthigh`, `-mcfreq`, `-mc key=val`. Benches: `bash tools/mc_bench.sh <tag> [args]` (`-physics`; `-sit`),
  `tools/mc_diag.py`, `tools/mc_strip.py`, short takes via `LucyDemo.exe -length 3.6 -out <dir>`. Eray after round 3:
  "şimdilik idare eder ... başka işlere geçeceğiz". **Next (body):** curated Bandai Namco clips. First fix the
  BN conversion: in `-preview` every BN clip folds the legs up to the hips (feet log at hip height), so the 12-15
  walk swap was reverted. Ready for it: `Assets/Editor/WalkLoop.cs` cuts a seamless loop from a one-shot mocap walk
  (best muscle match in the steady middle, body-facing root); `DemoDirector.walkClip` swaps the walk at runtime
  (`-oldwalk`), unassigned in `DemoSetup` until the legs are right; `-footdiag` logs feet. A parallel session builds
  `lucy_v2.vrm` (3D ribbon) / `lucy_v2_ink.vrm` in the same Unity project (`tools/v2_run.sh`, `LUCY_MODEL`): check no
  Unity.exe runs before a batch build.
- **Ribbons (12-15):** Eray "10 üzerinden 9". The planks were a build bug (`tail_ribbon` skinned every vertex to the
  LAST chain bone); now real weights, bow tails 15 cm / 6 bones, nape 6 bones, chain points collide with the simulated
  skirt (Magica `syncPartner`, skirt `clothMass` 1). Bench: `bash tools/ribbon_bench.sh <tag>`.
- **Animation system (12-15, Eray: "tamamen sana bırakıyorum, muazzam bir iş istiyorum"; downloads approved):**
  real human motion as the base, her own gestures on top. Round 1 (`lucy_animasyon_eski_yeni.mp4`, BEAT gestures
  picked by voice rhythm): Eray "yüzü çok daha iyi ... akıcı ama yanlış jestler, vücut dili yanlış" - a stranger's
  English gestures never mean her words. Round 2 sent (`Evidence/lucy_animasyon_v2.mp4`): mocap is only the calm base
  (`beat_lib semtalk ... tools/plans/calm.json`: rhythm + small hands + still legs), and her meaningful gestures are
  authored in `LucyPerformer.Gestures.cs` (point_you, self_chest, present, hair_touch, wag_no, arms_cross, shy: palm
  centre + finger/palm direction in her chest/head frame, elbow pole, easeOutBack attack / hold / release, fingers via
  muscle read-back), cued on the stressed word by `Resources/LucyDemo/gestures.json`. Her arms reach only 0.41 m.
  Round 3 (`Evidence/lucy_animasyon_v3.mp4`) after Eray "sonda saçmalıyor ... dinozor elleri; ellerini birleştirdiği
  an güzel": arms_cross -> `hands_hips` (crossed arms read as dinosaur hands on her short arms); outside her line a
  `rest` overlay (hands loosely joined in front, 0.92 weight; ZeroEGGS idles held the arms out like carrying a box).
  Round 4 (`Evidence/lucy_animasyon_v4.mp4`) after Eray "animasyondan animasyona çok hızlı atlıyor ... eller eteğin
  içine girmiş ... göğüsleri fırladı ... omuz çekik": every hand rides second-order springs (wrist offset over the
  mocap, rotation, elbow pole; pre-filtered target, trip speed scaled by distance and per-gesture `speed`); a
  half-weight `talk` home between gestures; held keys drift (Perlin) so holds live; lean/twist/shrug sprung toward
  the key being travelled to; skirt keep-out (rest-shape radius table of the cloth skirt, hands pushed outside);
  shoulders relaxed toward bind, raised only by `shrug` / huff; IK soft reach (no dead stop at full extension).
  The 20 s "bust jump" was a mixer bug: a reused input slot kept weight 1 for one frame and the body jumped 1 m -
  fixed, plus eased crossfades and one return-to-idle cut. BEAT single-frame capture pops removed by
  `tools/clip_clean.py` (median + light Gaussian; raw takes in `LucyAnimRaw/`). Measured with
  `tools/motion_meter.py Logs/<run>.log` on a `-handlog` render: no hand accel > 14 m/s2, chest > 3, bust > 6.
  Round 5 (`Evidence/lucy_bir_dakika.mp4`, Eray after v4: "çok büyük gelişme ... her an, tepkiler, her şeye uyarla,
  tutarlı"): an actor layer for every moment (`LucyPerformer.Actor.cs`): states idle / listen / think / speak and
  reactions laugh / surprised / shy / annoyed / happy / sad / smug, all sprung, driven by JSON commands
  (`{"cmd":"state|say|react|nod|cue|mood"}`) through `LucyBodyServer` (`{"cmd":"actor","a":{...}}`) or a scenario
  (`-scenario scenario_day`, `Resources/LucyDemo/<name>.json`). `say` takes ANY wav: `LucySpeech.cs` analyses it at
  runtime (envelope, accent-weighted beats, phrases, a vowel per 10 ms from the spectrum) and the body talks from a
  matched conversational mocap pool (`beat_lib talklib`: 7 x 14 s `BT_talklib_*_talk`, cut within the pool for any
  length); speakers' gaze leaves at phrase starts and returns. Head-frame keys: the head bone sits at jaw level
  (mouth ~+0.03). A line clears a reaction's held hands. Video: `tools/encode_scenario.py` (voice at the logged times,
  his lines as captions from the scenario file). Live link (12-15, f64e44e): `body/unity_link.py` - `jarvis_bridge._send`
  mirrors avatar payloads (listening/thinking/idle -> listen/think/hush+nod, sentence emotion -> mood, her [anim:]
  -> reactions) and `speaker._play_wav_bytes` hands each levelled clip to the body as it plays. Unity: `LucyDemo.exe
  -live -motion` (`python tools/unity_body.py`), a separate window for now. Verified: bridge-level drive of the live
  body (listen, think, say + talk pool, hush, react); not yet on his real use. Body swap (12-16, f7aa060, Eray "geç"): Lucy
  launches the Unity body with her shell (`unity_link.launch`); `LucyDesktopWindow.cs` = UniWindowController
  transparency + topmost + click-through (re-asserted at 3 s and 5.5 s: Unity 6.6 resets the style), placed on the
  shell's Win32 rect each tick, framed like avatar.js placeCamera. It draws her only while she wears outfit `lucy_v2_ink`
  (b7e0f15: `model/lucy_v2_ink.vrm`, her choice) and stands still in the pet window; walk / drag / fall / sit / panel hand back to the web avatar (canvas opacity 0 otherwise, still
  rendering, so hit mask / touch / drag are unchanged). Keepalive: the body quits 15 s after her shell goes quiet.
  Copies never drive it (JARVIS_DATA_ROOT) unless LUCY_UNITY_BODY=1. Verified on a dev copy: transparent over the
  desktop, show/hide on movement, auto start/stop. Walk + postures (12-16, 7445e71): the shell tick sends
  `_shell_pose` / `_walk_dir` (they never pass `_send`); Unity walks in place (`BN_walk_inplace`, WalkLoop.MakeInPlace,
  cadence from window speed, turns to the walk direction), holds `PS_sit` / `PS_lie` / `PS_sulk` (pak clips Sitting_idle,
  Laying Sleeping, Sad Idle), ledge lift 8% like avatar.js, lying turned +90 deg and framed head-to-feet (the web avatar
  shows her soles there), sleeping closes her eyes. Only grabbed / falling / landing / climbs go to the web avatar.
  Fixed: a window left of the main monitor (x < 0) was never placed. Verified on a dev copy: walk, climb hand-over,
  return. Not yet: stand-up / sit-down transitions (crossfade now), her gesture cues inside a line, touch reactions.
  Waiting for his verdict. Tools: `tools/gesture_sheet.py`, `tools/beat_peek.py` (stick-figure sheet of BEAT
  semantic gestures; BEAT `.txt` labels deictic/metaphoric per word). Run: `Build/DemoV2Ink/LucyDemo.exe -talk -motion`.
  - `LucyMotion.cs` (`-motion`): Playables mixer, idle cuts by pose-feature matching (`Resources/LucyMotion/
    features.json`), `Speak(clip)`, `Action(clip)`. **The "BN leg fold" was foot IK**: clips have no IK goal curves,
    so `SetApplyFootIK(true)` pulled both feet to the hips (knee 180). Off now; legs straight.
  - `LucyPerformer` in mocap mode: grounding (lowest sole to the floor via hips offset), gaze added on the mocap head,
    arm keep-out (forearm points vs torso/bust spheres, re-solved IK), face/blink. `-probe a b` logs bones per frame.
  - `LucyFace.cs`: the speaker's real ARKit face (brows, squints, real blinks, smile) onto VRoid `Fcl_*`, additive
    over UniVRM (track what we wrote: UniVRM only rewrites changed shapes - adding onto our own write shut her eyes).
  - BEAT speaker 6 Carla (`External/BEAT/6_carla`, CC BY-NC, personal use): `tools/beat_lib.py index|legs|talk|idles`.
    `talk <wav> <speech.json> <name>` cuts her line at her pauses, covers each chunk with a real stretch whose
    loudness rhythm correlates (Pearson), emotion fits, first pose continues the last, and legs stay still (steps
    whipped the skirt); slerp-stitched + face track. Only set-0 takes (set 1 = reading: head down at a script).
  - ZeroEGGS (`External/ZeroEGGS`, CPU, ~2x realtime): `bash tools/zeggs_gen.sh <wav> <Style> <out.bvh>`. Idles
    `ZG_{relaxed,neutral,happy}_idle` from 40 s of faint room tone (digital silence gives NaN roots).
  - `tools/bvh_to_json.py`: `retarget()` + `write_json()`, mixamo/BEAT/ZeroEGGS names, BEAT foot = ForeFoot rotation.
    `tools/encode_sbs.py <left> <right> <out.mp4> --at 3.0` = side-by-side with her voice.
  - Next: his verdict; live wiring (her real replies -> `beat_lib talk` or ZeroEGGS per line, cached), idle hands
    (ZeroEGGS neutral holds palms out), BN actions via `Action()`, tune blink/saccade numbers. Never render or build
    while he is in a game (froze his match 12-15).
- **Model v2 (12-15):** `bash tools/model/build_v2.sh` (Blender 5.3 + VRM add-on, scripted from the untouched
  `model/lucy.vrm`; backups `backups/model_2026-12-15/`) -> `model/lucy_v2/lucy_v2.vrm` (3D satin bows with folds +
  V-cut tails on VRM springs, spiral roses, pearls/crystals, chest bow, black nape bow, fishbone clip, paw band-aid,
  scar through the left brow) and `lucy_v2_ink.vrm` (+ lace garter thigh tattoo, cyber x sensual right-shoulder piece
  drawn flat in `design_shoulder.py` and projected per texel, ankle paws, ear + cat-ear piercings, neon emissive).
  Unity: `LUCY_MODEL=v2|v2ink`, `bash tools/v2_run.sh` (Build/DemoV2*), `tools/strips.py`. Eray on the ink version:
  "Cook. You have cooked … 10 numara". Cat tail rejected. Known: in the fast twirl the bow-tail ends poke under the
  lifted skirt. Not yet her daily body (`lucy.vrm` unchanged) — the next step is swapping it in.
- **Great:** a body that reads as a real character on his desktop; motion from mocap + a performer layer, later
  text-to-motion (his GPU is AMD RX 6650 XT 8 GB: test in cloud first).
- **Rule:** check dense frame strips of every action before sending him a video.

### Bet 5 — Fast and cheap to run
- **Now:** brains are two settings (ADR-074): `LUCY_BRAIN` = Bedrock Sonnet 4.6 (chat, live, diary, vision, play),
  `LUCY_CHEAP` = Deploy DeepSeek V4.1 Flash **1214, then 1017** (Eray 12-16: "1214 daha hızlıysa onu kullanalım";
  understanding 1.6 s p50 / 95.1 % vs 1017 2.5 s / 94.3 % on the 263-case corpus). Hands: purpose `eller_yalin` (no
  thinking) and `eller`/`eller_derin` (low) on the cheap chain. Judge chain in `config/agents.json`.
- **Great:** one thin core — a single model call with tools (drop the separate understanding call); replies start in
  under a second; spend read as dollars per hour of real use.
- **Next:** the single-brain screen line (Bet 2 next 1) is the first slice of the thin core.

### Parked (Eray unparks)
Watching / playing together, her own life, self-improvement, selling-readiness. Details: memory `parked-wishes`.

## Live facts
- Branch `lucy/anayasa-2026-11-20`; origin `eraychu/lucy` is behind the local branch; push only on his word.
- Suite 383/3 on 12-16 (roentgen_step3a, net_state, tone_adapt fail on HEAD before the lean commit too: not the
  hands); lint green.
- **Money:** Anthropic API credit empty. Left: AWS $100 (Bedrock; whether it covers Claude Marketplace use is not yet
  confirmed in Billing; Sonnet 5.x waits on his AWS support case), Deploy ~$104. `claude -p` benches use his Max plan
  (62% weekly by 12-15, resets 12-19); his CLI sign-in expires 12-18..21 (`claude auth login`).
- Live checks owed from his free use (no checklist for him): Discord call with a friend → she stays out; "geçen sefer
  ne konuşmuştuk" answered inline; loudness by ear; first greeting without "X gün kapalıydım".
- Cleanup: worktree `Jarvis-wt/modelswitch` is merged and can go.
