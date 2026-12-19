# Visual tracking benchmark

Synthetic, offline visual-tracking bench in `tools/visual_tracking_bench.py`.
It renders 320x180 RGB NumPy frames with OpenCV, uses `cv2.inRange` and
`connectedComponentsWithStats`, and tracks only pixel components. Ground-truth
target positions stay in the harness/scorer. No OS screen capture, synthetic
input, production integration, extra dependencies, or private data are used.

Scene: one tracked cyan 8 px target moves among distractors: a second cyan
disk (same-color moving distractor), a magenta disk crossing the target, and a
gray rectangle drawn last as an occluder. Only one target is tracked per run;
ground truth stays in the harness. The scene resets/jumps at 2 s (epoch change).
The tracker is seeded from the clicked target pixel RGB at each epoch start,
predicts with last position + velocity, bounds candidates by radius, and returns
`None` for ambiguity or absence. Stale/out-of-order timestamps and changed epochs
are refused until a reseed. A virtual pointer accepts only fresh confident
observations and moves before `revoke()`; `revoke()` stops all further moves.
Across the five rates the pointer positively moved (accepted 2, 23, 45, 67, 134
observations for 1, 10, 20, 30, 60 Hz) before stopping, accepted zero after
revoke, and refused a fresh confident observation from the previous epoch at
each epoch boundary; the tracker refused the previous-epoch update (1 per rate).

## Run

```powershell
python tools/visual_tracking_bench.py
python tools/lint.py
```

Latest run (Windows, Python 3.12, one run; timings vary by machine/load):

```text
rate(Hz) achieved samples coverage p50_px p95_px p50_ms p95_ms cpu_s cpu%
       1     1.00       4   75.00%   0.02   0.02   0.71  11.91 0.375   9.4
      10    10.00      40   92.50%   0.02   3.68   0.42   0.86 0.031   0.8
      20    20.00      80   93.75%   0.48   3.65   0.36   0.70 0.156   3.9
      30    30.00     120   94.17%   0.33   3.76   0.36   0.68 0.922  23.0
      60    60.00     240   93.75%   0.33   3.67   0.35   0.70 1.531  38.3
guards: OK stale=True out_of_order=True changed_epoch_refused=True reseed_ok=True pointer_revoked=True ambiguous_none=True absent_none=True
```

Lint: PASS (`ruff`, `S110`, `F401`, `BLE001`, `mypy` gates).

## Honest limits

- Synthetic flat colors and a single hard-edged occluder only; not real screen
  content, video compression, motion blur, lighting, or theme variation.
- Windows Graphics Capture (WGC) per-window capture is the future production
  boundary, recommended per-window after steering tests; this bench uses only
  offline synthetic RGB frames and no OS capture or input APIs.
- Coverage counts returned observations; missed samples are mostly target
  occlusion or ambiguous same-color proximity. At 1 Hz only 4 samples exist.
- Cadence/timing is machine-dependent: each rate is one 4 s run paced against
  `time.perf_counter()`, so achieved Hz, latency, and CPU vary with host load
  and scheduling; 1 Hz has only 4 samples (75% coverage, p95 latency 11.91 ms),
  while 60 Hz reached 60.00 Hz at 93.75% coverage and 38.3% process CPU.
- Partial occlusion can shift the component centroid: p50 error is sub-pixel
  mostly from pixel rounding, while p95 is about 3.7 px near occluder edges.
- Per-sample compute is Python + OpenCV call overhead; figures are not a
  production frame-pipeline budget.
- Process CPU includes whole-process work and varies with machine load; the
  4 s window and single run are too short for tight CPU claims.
- The bench checks the tracker, timestamp/epoch guards, ambiguity/absence, and
  virtual-pointer revocation; it does not test real input injection or desktop
  capture.
