/**
 * Frame budget: how often her body is drawn follows what her body is doing (engineering, ADR-044: no behaviour here).
 *
 * Why: the render loop used to be an uncapped requestAnimationFrame, so a 144/240 Hz monitor drew a still, breathing
 * Lucy 144-240 times a second (idle cost ~38 % of a core in QtWebEngine plus the layered-window repaint in the shell
 * process; Eray plays VALORANT with her open). While she moves, walks, gestures, talks, is held or a camera/physics
 * transition settles, every vsync frame is drawn exactly as before. Once nothing has changed for a moment, the next
 * frame is simply drawn later: a lower rate, same pose maths (damp() is time-based, dt is clamped by the caller).
 *
 * Pure functions only (unit-tested through node: tests/frame_budget_test.py); avatar.js owns the signals and the timer.
 */

/** Rate while she is still (breathing, blinking, hair at rest). Engineering: <= 0.05 s dt clamp, reads as smooth. */
export const IDLE_FPS = 30;
/** After the last sign of activity the full rate is kept this long (spring bones / a poke / a blend settle). */
export const HOLD_MS = 2500;
/** A watched quantity (look, camera, crouch, amp ...) changing faster than this per second counts as moving. */
export const CHANGE_RATE_EPS = 0.03;
/** The rAF after a timer lands on the next vsync; aim a little early so the realised rate is not under the target. */
export const VSYNC_SLACK_MS = 4;

/**
 * Minimum gap (ms) between two drawn frames. 0 = draw on every vsync.
 * @param {{active: boolean, sinceActiveMs: number, idleFps?: number, holdMs?: number}} s
 */
export function minFrameGapMs(s) {
  const idleFps = Number.isFinite(s.idleFps) && s.idleFps > 0 ? s.idleFps : IDLE_FPS;
  const holdMs = Number.isFinite(s.holdMs) ? s.holdMs : HOLD_MS;
  if (s.active) return 0;
  if (!Number.isFinite(s.sinceActiveMs) || s.sinceActiveMs < holdMs) return 0;
  return 1000 / idleFps;
}

/** Target frames per second for the same input (Infinity = every vsync). Convenience for tests / telemetry. */
export function targetFps(s) {
  const g = minFrameGapMs(s);
  return g > 0 ? 1000 / g : Infinity;
}

/** How long to wait (ms) before asking for the next animation frame: 0 when no gap is wanted or it is already spent. */
export function nextDelayMs(gapMs, sinceFrameStartMs, slackMs = VSYNC_SLACK_MS) {
  if (!(gapMs > 0)) return 0;
  const since = Number.isFinite(sinceFrameStartMs) && sinceFrameStartMs > 0 ? sinceFrameStartMs : 0;
  return Math.max(0, gapMs - since - slackMs);
}

/** The physics/animation step: the real time since the last drawn frame, clamped so a long gap never explodes it. */
export function clampDt(rawDt, maxDt = 0.05) {
  if (!Number.isFinite(rawDt) || rawDt < 0) return 0;
  return rawDt > maxDt ? maxDt : rawDt;
}

/**
 * Did any watched value change faster than `eps` per second between two samples taken `dtSec` apart?
 * `prev`/`cur` are equal-length number arrays; a missing prev (first sample) counts as not changed.
 */
export function changedFast(prev, cur, dtSec, eps = CHANGE_RATE_EPS) {
  if (!prev || !cur || prev.length !== cur.length) return false;
  const dt = Math.max(1e-3, Number(dtSec) || 0);
  for (let i = 0; i < cur.length; i++) {
    const a = prev[i], b = cur[i];
    if (!Number.isFinite(a) || !Number.isFinite(b)) continue;
    if (Math.abs(b - a) / dt > eps) return true;
  }
  return false;
}
