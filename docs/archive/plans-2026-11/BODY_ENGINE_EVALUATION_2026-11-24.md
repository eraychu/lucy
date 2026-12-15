# Body engine evaluation — three.js vs Unity vs Godot (2026-11-24)

Status: **proposal, decision after the spike** (Eray). Principle: best end-state first (`ERAY_VIZYON` §2.19) — decide
the body's foundation before investing more in it. Sources: research digest (web, URLs below) + code inventory.

## Problem
Feet skate in idle and walk (Mixamo→VRM clips with root motion stripped, no foot IK/contact locking), arms clip into
the skirt, transitions look robotic (`.superpowers/sdd/animation/findings-2026-11-22.md`). These are not one bug: the
current body has no humanoid animation system — every layer (IK, cloth, blending) would be hand-written.

## What the body is today (migration scope)
- **JS (~7,500 lines, locked core A):** `avatar.js` 1502 (render loop, pose machine, `window.__lucy` API, flight/
  brace/seat), mixer `movementController.js` 399, head/eye `animationManager.js` 498, gaze 319, body layer 344, spring
  tuner+colliders 419, held/physics states 499, interaction/hit-test 513, face/lip-sync, idle/speech gestures.
  87 clips in a custom `animations.pak` (57 Mixamo, 21 VRMA, 9 XR; 46 unused). Source `.vrma` files are not in repo.
- **Python shell (~4,800 lines):** Qt-bound: `run_jarvis3d.py`, `bridge.py`, `touch.py`, `geometry.py`,
  `locomotion.py` 1123, `ledge.py` 462. Pure logic that survives any swap: `pet_physics`, `crossing`, `destinations`,
  `gaze`, `pet_windows` (Win32), `watch_seat`.
- **Protocol is small and one-way:** ~12 `__lucy.*` calls (setLocomotion, setPose, setMotion, brace, flight, unseat,
  setLanding, setGrabRegion, depth info, cursor/gaze; 2 with return values: hitTest, pokeAt) + ~8 WS messages
  (state, emotion, lucy_emotion, blush, beden_durum, lip_sync, action, posture) + events back (action_done, poke).
  Python already owns pose/posture/geometry; JS "draws, doesn't decide" — this makes a renderer swap feasible.
- Phone UI (`mobile.html`) reuses `avatar.js`.

## Options
| | Unity 6 | Godot 4.6 | three.js (stay) |
|---|---|---|---|
| VRM 1.0 / VRMA | UniVRM — reference impl, mature | godot-vrm (V-Sekai), community grade | three-vrm — reference, in use |
| Foot sliding | Mecanim Humanoid + root motion + **Foot IK** built in; Animation Rigging two-bone IK | IK back in 4.6 (`TwoBoneIK3D`), young; foot locking hand-written | all hand-written (IK solver, contact phases) |
| Skirt/cloth | VRM spring colliders; Magica Cloth 2 (paid asset → not bought, red line money) | spring bones only | spring colliders (tuning) |
| Transparent desktop window | UniWindowController (MIT): alpha, click-through, move; build-only; Unity 6 flip-model swapchain pitfall; multi-monitor unverified | works, but reported 3D background + passthrough bugs on Windows | Qt does it today, proven |
| Precedents | Mate Engine, uDesktopMascot, Warudo/VNyan (VRM desktop/VTuber apps) | small 2D pets only | — |
| Licence | Personal free (< $200k), runtime fee cancelled | MIT | MIT |
| Port effort | ~3k lines of tuned procedural layers → C#; AI agents strong in Unity C# | same + weaker tooling/training data | none |

Unreal: overkill (size, thin VRM/transparent-window support). Bevy: promising, too immature.

## Recommendation
**Unity is the likely end-state for the body** (humanoid animation system, foot IK, layering, ecosystem built for
exactly this). Godot gives no advantage over three.js for our hardest problem. But Unity's real risk is the desktop
window, not the animation — so we prove that first, and **we do not invest in three.js animation fixes until the
spike decides** (the cheap JS idle-clock guard already merged is the only exception).

**Architecture idea that cuts the risk:** Python keeps owning the window. Unity renders into its own transparent
window; Python moves that HWND with Win32 `SetWindowPos` (it already uses ctypes/Win32 in `pet_windows`), so
`locomotion` / `ledge` / `crossing` stay in Python with `self.move` swapped for an HWND mover. Unity gets the same
command protocol over the local WebSocket (a C# `LucyBody` endpoint mirroring `__lucy.*`). Python decides, Unity
draws — same rule as today.

**Refinement (2026-11-24, root motion):** feet only plant if the window moves in the *same frame* as the rendered
root motion. Today Python moves the window on its own 60 Hz clock while the walk clip's cadence is pushed separately
(`_push_speed`) — a likely walking-slide source. So the spike compares (a) Python moves the window (today) vs (b) the
renderer moves its own window from root motion each frame, Python giving only intent/target/geometry decisions
(still "Python decides, body draws": the decision stays in Python, per-frame motion is the body's).
Eray 2026-11-24: Lucy really grabs/drags/resizes windows and climbs on them, instantly — the body core is real-time
physics + IK against real window edges (Python already knows them), not generated clips.

## Spike (1–2 days, throw-away project outside the repo, e.g. `C:\Users\Eraychu\LucyUnitySpike`)
Pass criteria, each measured:
1. **Window:** `lucy.vrm` in a transparent, frameless, always-on-top window; per-pixel click-through; works on both
   monitors; 60 fps; GPU/RAM/CPU vs today.
2. **Feet:** idle + walk with Humanoid root motion + Foot IK: stance-foot world drift ≤ ~1 cm (script measure) + video.
3. **Python moves it:** Python drives the Unity HWND at 60 Hz with `SetWindowPos` — `tools/walk_sampler.py` shows
   cadence/jitter no worse than today (61/s, p99 32 ms).
4. **Protocol:** Python → Unity WS `setLocomotion`, `setPose`, `lip_sync`, `emotion`; round-trip latency.
5. **Skirt (optional):** VRM spring colliders on arms vs skirt.
Out: porting behaviors, gaze, held physics, phone UI. **Gate:** side-by-side video three.js vs Unity → Eray decides →
then an ADR and a migration plan (incremental: renderer first behind a flag, three.js kept until parity).

## Unlimited animation (Eray: "sınırsız animasyon istiyorum")
Research digest 2026-11-24 (unverified items flagged in the agent report):
- **Text-to-motion:** strongest current models — Tencent HY-Motion 1.0/Lite (FBX export, 24–26 GB VRAM, licence
  "Other" — read before use), NVIDIA Kimodo (SOMA rig, ~17 GB, ~5 GB 4-bit community fork, Open Model License,
  commercial OK; SMPL-X weights research-only), MotionLCM (~30 ms/sequence, small — CPU/ONNX plausible, unproven),
  MoMask (BVH, MIT code). All need CUDA → **not on the RX 6650 XT**; options are a rented cloud GPU or hosted APIs
  (DeepMotion SayMotion $9–39/mo; Meshy credits) — money → Eray decides.
- **Nobody ships LLM → generated motion on a desktop companion** (AIRI, Open-LLM-VTuber, ChatdollKit all map tags to
  fixed clips) — this would be new.
- **Real-time variety without latency:** motion matching in Unity 6 (JLPM22/MotionMatching, MIT) over a large clip
  pool (CMU free; Mixamo royalty-free in apps, not for redistribution/ML), plus procedural layers.
- **Layered target:** (1) real-time Unity layer: Humanoid + motion matching + procedural (breath/gaze/weight) + Foot
  IK; (2) Lucy's brain emits a structured motion intent → retrieve from library by embedding; (3) on a miss, a
  bridging motion plays while a background generator makes 3–5 s; (4) retarget → foot-contact/root/jitter clean-up
  → added to the library, so the library grows with her. Risks: GPU/licence cost, anime-proportion retarget quality,
  generation latency (generation is enrichment, never blocking).
- **Spike consequence:** Unity's Humanoid retarget is the common entry for every source, so the spike builds one
  general importer (our `animations.pak` → Humanoid clip) instead of downloading fixed clips.

## Needs Eray
- Install Unity Hub + Unity 6 LTS (~10–15 GB download; 89 GB free) — download approval; Unity account sign-in is his.
- UniVRM + UniWindowController (open source, GitHub releases) — download approval.
- No paid assets (Magica Cloth 2, Final IK) without his explicit decision.

## Risks
1. Window behaviors (mixed-DPI multi-monitor, title-bar seats, hit-testing, drag) may need custom Win32 work.
2. Re-porting ~3k lines of tuned procedural motion takes time; incremental migration behind a flag limits it.
3. Cloth on VRM 1.0 in Unity may still need custom collider work.
4. Phone UI stays on three.js (or later a Unity WebGL build).

Sources: github.com/vrm-c/UniVRM, vrm.dev/en/vrma, github.com/V-Sekai/godot-vrm,
godotengine.org/article/inverse-kinematics-returns-to-godot-4-6, github.com/kirurobo/UniWindowController,
unity.com/blog/unity-is-canceling-the-runtime-fee, github.com/shinyflvre/Mate-Engine, github.com/pixiv/three-vrm.

## Spike run 1 (2026-11-25, Unity 6.3 LTS, Eray licensed)
- **Works:** UniVRM imports `lucy.vrm` as Humanoid (local sparse UniVRM packages — the GitHub UPM fetch broke with
  curl 18); transparent, frameless, topmost window over the real desktop (Lucy drawn over YouTube, no background);
  Lucy's own pak clips → Humanoid `.anim` (Idle/Walking/Look Around/weight shift) play; walk turns her to profile.
- **Window cadence:** (a) Python SetWindowPos: 60 moves/s, even 1/2/3–4 px steps (same as today). (b) Unity moves its
  own window from root motion: ~145–160 moves/s (uncapped fps), mostly 1 px steps, same frame as render.
- **Feet (screen speed of the slower foot while walking 200 px/s):** (a) median 6.5 px/s but the foot jumps with each
  60 Hz window step; (b) median 190 px/s ≈ window speed → feet slide. Cause: the pak clips' baked root motion does not
  match their stride (pak = root-motion-stripped/rescaled data; HumanPoseHandler bake), not Unity itself.
- **Spike bugs found:** FootDrift stance threshold never splits phases (use the slower-foot screen speed metric);
  unity-mode speed clamp `anim.speed >= 0.3` ignores slow commands — and a ~1.5 m character walking 120 px/s needs a
  shorter stride (slow-walk clip / blend tree), not slow motion.
- **Next:** test with properly authored Humanoid clips imported natively (original Mixamo FBX "Idle"/"Walking"
  without "In Place", or Unity Starter Assets) — that is the fair test of Unity's root motion + Foot IK; cap 60 fps
  (vsync) for a fair comparison; then a side-by-side video.

## Spike run 2 (2026-11-25 ~05:30, Unity-chan clips)
- Eray added Unity-Chan! Model (free, UCL) + Tools for Magica Cloth 2 (free helper) to My Assets; Magica Cloth 2 itself
  not owned. Unity-chan imported via Package Manager (GUI); project now opened with Eray's Hub editor 6000.6.10f1.
- `Assets/Editor/UnityChanClips.cs`: Idle=WAIT00, Walk=WALK00_F, gestures WAIT01/02 (Humanoid, XZ root motion, Foot IK),
  vSync 60. **Visual:** idle and walk on Lucy look natural (anime-girl gait, heels, skirt swing) — clearly better than
  the pak clips.
- **Regression:** the 6.6 build shows a normal framed window with a white background (UniWindowController 0.9.8
  transparency not applied; `-force-d3d11` does not help; same scene worked on 6.3). Foot numbers from this run are
  invalid until the window mode works. Next: build with the 6.3 editor again (or debug UWC on 6.6), re-run feet.

## Spike run 3 (2026-11-25 ~06:30, Unity 6.6, monitor 2) — feet solved
- **Transparency on 6.6 fixed:** Unity 6.6 re-applies its own window style after `Screen.SetResolution`; re-asserting
  UniWindowController (`isTransparent`/`isTopmost` toggled once after the window settles) gives a frameless,
  transparent, topmost window again (`Evidence/transparent_66.png`).
- **Multi-monitor:** the mover clamped to the primary monitor (`minX = 0`) and kept a stale start → now uses the
  window's own monitor bounds (monitor 2 is at negative x) and re-reads the real window position at walk start.
- **Root motion alone still slid** (~60 px/s backwards at 150 px/s): Unity-chan's root speed is scaled for her
  proportions, Lucy's legs differ. **Foot-locked locomotion fixes it by construction:** each frame (LateUpdate,
  after animation/IK, before render) the window moves by minus the planted foot's displacement, so the stance foot
  stays on the same screen pixel. Contact sheet (12 frames, 1 s, 150 px/s): the planted heel stays on the same grid
  line in every frame (`Evidence/feet_unity_footlock.png`). Python-moved windows (today's model) cannot do this —
  Python does not know the foot pose in the frame being rendered.
- **Architecture consequence:** per-frame body motion belongs to the renderer (Unity); Python keeps intent, targets,
  geometry decisions (where to walk, which window to sit on), as already proposed.
- **Skirt:** Eray: no money for Magica Cloth 2 → best free path next (VRM spring bones + leg capsule colliders, and
  test Unity's built-in Cloth on the skirt).

## Spike run 4 (2026-11-25) — render quality
Eray: "ten rengi yok, kalite çok pikselli". Causes found: (1) project in **Gamma** colour space (UniVRM/MToon expect
Linear) → light skin washed to white; (2) **no mipmaps** on UniVRM-imported textures (`mips=1`, 2048 px textures in a
~400 px window → shimmer/pixelation); (3) camera `allowMSAA=false`. Fix: Linear colour space, MSAA 8x, runtime
mipmapped trilinear/anisotropic copies of every material texture (`Assets/Scripts/TextureQuality.cs`, 25 textures).
Result: skin tone, blush, soft hair shading, smooth edges; transparency intact (`Evidence/quality_after.png`,
`quality_face_zoom.png`). Remaining size limit is the window itself (~400×570 px); supersampling is an option.
- **2x supersampling with alpha** (`Assets/Scripts/Supersample.cs`): scene camera → 2x RenderTexture (MSAA 8) →
  present camera downsamples 2:1 (box) into the window; UniWindowController reads the present camera, so the
  transparent background and opacity hit test keep working (`Evidence/quality_ssaa.png`, `quality_ssaa_face.png`).
  FootDrift's screen coordinates are now in 2x RT pixels (measurement tool only).

## Spike run 5 (2026-11-25) — skirt, free path
- Imported skirt: 30 spring chains × 4 joints, **gravity 0**, drag 0.05, colliders = thigh spheres only (no knee,
  shin, hip, forearm, hand) → floating, jelly-like hem, arms/shins pass through.
- `Assets/Scripts/SkirtTuner.cs` (runtime; `-noskirt` disables): capsules thigh→knee, shin→ankle, hip capsule,
  forearm→wrist, hand spheres; every Skirt chain collides with them; joint values waist→hem stiffness 1.0→0.42,
  gravity 0.10→0.32, drag 0.45→0.55. Comparison (`Evidence/skirt_compare.png`): hem drapes over the knee and hangs
  with gravity — a real but modest improvement. Spring chains cannot behave like a cloth surface (no surface, no
  self/neighbour collision).
- **Best free next step:** real cloth simulation with Unity's built-in `Cloth` on a skirt mesh split from the
  outfit by bone weights (vertices skinned to `J_Sec_*Skirt*`), max-distance constraints growing waist→hem, capsule
  colliders on legs/hips/hands. Bigger job (split mesh + constraints), free, much closer to Magica-level drape.

## Spike run 6 (2026-11-25) — real cloth, natural gait, residual slip
Eray (watching): "yürüme aşırı yavaş ve cansız, etek hala havada, ayak hafif geri kayıyor".
- **Cloth skirt** (`Assets/Scripts/SkirtCloth.cs`, free Unity `Cloth`): skirt triangles split from the outfit by skirt
  bone weight (any weight → cloth; seam vertices shared with the body are pinned, original weights kept so no
  cracks); skirt spring chains removed (75→45 springs); max distance grows waist→hem (0.34 m × skirt weight),
  low bending; capsule pairs thigh–knee, knee–ankle, hip seat, hand spheres. First version (re-skin to hips, >0.5
  threshold) tore at the seam — fixed. The VRoid skirt is a low-poly flared cone, so cloth alone cannot drape it;
  the rest pose is tailored (each skirt chain root tilted 50% toward hanging) → skirt hangs toward the legs
  (`Evidence/cloth_idle_droop.png`).
- **Gait:** the walk clip was slowed to ~0.46× to hit 150 px/s (slow motion). With foot-lock the clip now plays at
  its natural pace and the window speed follows the stride (~1.36 m/s).
- **Residual slip:** measured by tracking the red shoes in screen captures: the planted shoe slid back 14–19 px/s
  because the OS shows a window move one frame after the rendered content. The camera now leads by one frame of
  foot motion (`lagCompFrames = 1`): drift −3…+8 px/s (noise level).

## Spike run 7 (2026-11-25) — layers and hands
Eray: "eteğin siyah kısmı kırmızının içine geçiyor, baya bozuk; eli de içine geçiyor".
- Layers: both skirt layers live in one Cloth → **self-collision** on the 417 skirt particles (distance 12 mm).
- Hands: `Assets/Scripts/ArmSkirtClearance.cs` (Animator IK pass): measures the cloth's real radius at the hand's
  height (skirt particles only — the cloth mesh also holds the pinned body, which first gave 0.54 m and spread the
  arms) and pushes a hand inside it to the surface + 3.5 cm, elbow hint outward; forearm capsules added to the cloth.
- Result (`Evidence/skirt_hands_fixed*.png`, 4 s of idle): black petticoat stays inside the red overskirt, arms
  hang naturally with the hands resting on the skirt surface.
- **Holes fixed (2026-11-25):** two black hexagonal "patches" on the red overskirt were holes: the overskirt flap is
  skinned to `J_Sec_*CoatSkirt*` bones, which the cloth filter had excluded — they stayed on springs while the skirt
  drooped, so the panels separated. CoatSkirt now counts as skirt (springs 75→39, 36 chains drooped); clean in
  `Evidence/patch_fixed.png`. Drooped skirt: chain roots 80 % toward hanging + hem curl 35 %.
- Video: `Evidence/lucy_walk_demo.mp4` (60 fps, monitor 2, `tools/record_demo.py`); `demo.bat` for live viewing.
  The python mover's pre-positioning used primary-screen bounds and threw Lucy onto monitor 1 — fixed.
- **Hang by reshaping (2026-11-25):** Eray: "siyah parça ve etek sarkmak yerine havada duruyor" even after the bone
  droop (vertices only partly weighted to skirt bones follow a bone tilt partly). Now the skirt vertices themselves are
  reshaped in bind space (`HangShape`): pulled toward the hips axis horizontally by up to 42 % at the hem, scaled by
  skirt weight; same factor at the same height for both layers, so the petticoat stays inside. Bone droop reduced to
  0.25. Result: dress hangs toward the legs at idle and while walking (`Evidence/hang_idle.png`, video).
- **Hang from the waist (2026-11-25):** Eray: "daha yukarıdan sarkmaya başlasın". `HangShape` now removes the
  modelled flare right below the waist band (smoothstep over 12 % of the skirt length), keeping 22 % of it plus a
  3 cm A-line at the hem; radii mapped monotonically per height (layer order kept); bone droop off. Waist radius
  0.134 m. Result: dress falls from the band (`Evidence/hang_waist_idle.png`, video). Tunables: `flareKeep`,
  `bandRamp`, `aLine` on `SkirtCloth`.
- **"Anime eteği ama realistic" (2026-11-25):** flareKeep 0.45, bandRamp 0.22, aLine 5.5 cm (volume, cute A-line,
  still falling from the band); cloth livelier: damping 0.05, bending 0.06, world velocity 0.85 / acceleration 1.0,
  hem freedom 0.30 m (`Evidence/anime_real_idle.png`, video).
- **Subdivided cloth + variants (2026-11-25):** the skirt cloth mesh is subdivided 1→4 (`Subdivide`, 9 658 verts) so
  the cloth can fold and flow; launch arg `-skirt flare=..,ramp=..,aline=..,sub=..,hem=..,damp=..,bend=..`.
  `tools/skirt_variants.py` → `Evidence/skirt_variants.png` (A volume 0.7, B 0.5, C drape 0.35, D original shape).
  Walking now flows like fabric, but dark streaks show while walking (layers crossing / red backfaces) — open.
- **Never on the gaming screen (Eray, playing LoL):** launchers pass `-monitor 2` (`Lucy.bat`, demo, record,
  variants) and `SpikeBootstrap` moves the window to the non-primary monitor before the first scene loads (no
  activation). Not built/tested yet — no launches or builds while Eray is gaming (focus steal / CPU).
- **Between A and B, layers fixed (2026-11-25):** flareKeep 0.6, aLine 7 cm. Petticoat detected as the skirt
  submeshes with smaller mean radius (1 and 6; tightening to 6 alone left big black patches — 1 is petticoat too),
  inset to 88 % and 40 % of the freedom; self-collision 24 mm; bending 0.14; solver 300 Hz. Walking frames clean
  (`Evidence/skirt_v7_walk_zoom.png`), video re-recorded.
- **Never on the primary screen — verified:** `-monitor 2 -screen-width 420 -screen-height 570` + no SetResolution
  when already sized + the mover adopts its current position (it used to centre on the primary) + a 4 s guard. Polled
  every 10 ms for 12 s after `Lucy.bat`: 0 visible samples on the primary monitor.
