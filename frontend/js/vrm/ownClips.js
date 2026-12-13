/**
 * Lucy's OWN moves (LucyClip) on the body, and the honest end-of-action evidence.
 *
 * Python validates and compiles a move (`core/mind/move_clip.py`); this module only PLAYS the compiled form, so there
 * is one authority for what a move may do. Compiled form (30 fps, flat arrays, VRM normalized space):
 *   { id, rev, duration_s, fps: 30, layer, bones: {<humanoid bone>: [x,y,z,w, x,y,z,w, ...]},
 *     [blend: 'additive' (bones are deltas on the live pose), base: 'sit'|'lie' (the posture it was written for, checked by
 *     Python before it is sent), loop: {cycle_s, cycles, until_stopped, max_s} (the repeats are already IN the arrays)],
 *     hips_y: [ABSOLUTE hips height in the pak's reference-model metres, ...] | null (layer 'full' only),
 *     expr: {<key>: [w0, w1, ...]} }
 *
 * `buildOwnClip` makes a THREE.AnimationClip whose tracks are named and mirrored exactly like the pak clips of
 * `packedClips.js`, so `MovementController.playOnce / playUpperBodyOnce` treat it like any pak clip (crossfades, return
 * to base, seated upper-only, stop / barge-in all come along). `createActionTracker` measures whether an action was
 * REALLY played (any pak or own clip) so `action_done` is evidence, not a claim.
 */
import * as THREE from 'three';

export const OWN_FPS = 30;
export const OWN_MIN_DURATION_S = 0.3;
export const OWN_MAX_DURATION_S = 12;
export const OWN_MAX_FRAMES = OWN_MAX_DURATION_S * OWN_FPS + 1;
const MAX_TOTAL_VALUES = 120000;      // every number of bones + hips_y + expr together (a full 12 s move is ~80k)
const HIPS_Y_MIN_M = 0.05, HIPS_Y_MAX_M = 1.5;   // sanity bounds for an absolute hips height
const FRAME_TOLERANCE = 2;            // |duration_s - (frames - 1) / fps| may differ by this many frames
const QUAT_LEN_MIN = 0.5, QUAT_LEN_MAX = 1.5;

// VRM 1.0 humanoid bone names (0.x names are mapped to these by three-vrm's normalized rig).
const HUMANOID_BONES = new Set([
  'hips', 'spine', 'chest', 'upperChest', 'neck', 'head', 'leftEye', 'rightEye', 'jaw',
  ...['left', 'right'].flatMap((s) => [
    `${s}UpperLeg`, `${s}LowerLeg`, `${s}Foot`, `${s}Toes`,
    `${s}Shoulder`, `${s}UpperArm`, `${s}LowerArm`, `${s}Hand`,
    `${s}ThumbMetacarpal`, `${s}ThumbProximal`, `${s}ThumbDistal`,
    ...['Index', 'Middle', 'Ring', 'Little'].flatMap((f) => [`${s}${f}Proximal`, `${s}${f}Intermediate`, `${s}${f}Distal`]),
  ]),
]);
// Mouth visemes are NOT allowed (lip-sync owns the mouth); `blink` only when the move asks for it.
export const OWN_EXPR_KEYS = ['happy', 'sad', 'angry', 'surprised', 'relaxed', 'blink'];

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const asList = (a) => (Array.isArray(a) || ArrayBuffer.isView(a)) ? a : null;

/**
 * Structural re-check of a compiled move (Python already validated; this keeps one bad payload from reaching the frame
 * loop). Returns `{ frames, fps, duration }`; throws a clear Error otherwise.
 */
export function checkCompiled(c) {
  const fail = (msg) => { throw new Error(`own clip: ${msg}`); };
  if (!c || typeof c !== 'object') fail('not an object');
  const tag = typeof c.id === 'string' ? c.id : '?';
  const fps = c.fps === undefined ? OWN_FPS : c.fps;
  if (fps !== OWN_FPS) fail(`${tag}: fps must be ${OWN_FPS}`);
  if (!isNum(c.duration_s) || c.duration_s < OWN_MIN_DURATION_S || c.duration_s > OWN_MAX_DURATION_S) {
    fail(`${tag}: duration_s must be ${OWN_MIN_DURATION_S}..${OWN_MAX_DURATION_S}`);
  }
  const bones = c.bones;
  if (!bones || typeof bones !== 'object' || Array.isArray(bones)) fail(`${tag}: bones missing`);
  const names = Object.keys(bones);
  if (!names.length) fail(`${tag}: no bone track`);
  let frames = -1, total = 0;
  for (const name of names) {
    if (!HUMANOID_BONES.has(name)) fail(`${tag}: unknown bone "${name}"`);
    const a = asList(bones[name]);
    if (!a) fail(`${tag}: ${name} is not an array`);
    if (a.length % 4 !== 0) fail(`${tag}: ${name} length ${a.length} is not frames x 4`);
    const n = a.length / 4;
    if (frames < 0) frames = n;
    else if (n !== frames) fail(`${tag}: ${name} has ${n} frames, expected ${frames}`);
    if (n < 2 || n > OWN_MAX_FRAMES) fail(`${tag}: ${name} has ${n} frames (2..${OWN_MAX_FRAMES})`);
    total += a.length;
    if (total > MAX_TOTAL_VALUES) fail(`${tag}: too large`);
    for (let i = 0; i < a.length; i += 4) {
      const x = a[i], y = a[i + 1], z = a[i + 2], w = a[i + 3];
      if (!isNum(x) || !isNum(y) || !isNum(z) || !isNum(w)) fail(`${tag}: ${name} frame ${i / 4} not finite`);
      const len = Math.hypot(x, y, z, w);
      if (len < QUAT_LEN_MIN || len > QUAT_LEN_MAX) fail(`${tag}: ${name} frame ${i / 4} is not a unit quaternion`);
    }
  }
  const last = (frames - 1) / fps;
  if (Math.abs(last - c.duration_s) > FRAME_TOLERANCE / fps) {
    fail(`${tag}: ${frames} frames do not match duration_s ${c.duration_s}`);
  }
  if (c.hips_y !== null && c.hips_y !== undefined) {
    const h = asList(c.hips_y);
    if (!h || h.length !== frames) fail(`${tag}: hips_y needs ${frames} values`);
    total += h.length;
    for (let i = 0; i < h.length; i++) {
      if (!isNum(h[i]) || h[i] < HIPS_Y_MIN_M || h[i] > HIPS_Y_MAX_M) fail(`${tag}: hips_y[${i}] out of range`);
    }
  }
  if (c.expr !== null && c.expr !== undefined) {
    if (typeof c.expr !== 'object' || Array.isArray(c.expr)) fail(`${tag}: expr must be an object`);
    for (const [k, v] of Object.entries(c.expr)) {
      if (!OWN_EXPR_KEYS.includes(k)) fail(`${tag}: expression "${k}" is not allowed`);
      const a = asList(v);
      if (!a || a.length < 2 || a.length > OWN_MAX_FRAMES) fail(`${tag}: expr ${k} needs 2..${OWN_MAX_FRAMES} values`);
      total += a.length;
      if (total > MAX_TOTAL_VALUES) fail(`${tag}: too large`);
      for (let i = 0; i < a.length; i++) if (!isNum(a[i])) fail(`${tag}: expr ${k}[${i}] not finite`);
    }
  }
  return { frames, fps, duration: last };
}

/**
 * Compiled move -> THREE.AnimationClip for `vrm`. Built the way `packedClip` builds pak clips: quaternion tracks named
 * `${node.name}.quaternion` on the normalized bone nodes, the VRM 0.x x/z mirror, a hips position track. Bones the
 * model lacks are skipped (as for pak clips); a clip that ends with no track at all is an error.
 * `hipsHeight` = the pak's reference-model hips height (`pack.hipsHeight`): hips_y is rescaled to this model exactly like
 * packedClips.js rescales a pak hips track; without it the heights are used as they are.
 */
export function buildOwnClip(compiled, vrm, { hipsHeight = 0 } = {}) {
  const { frames, fps, duration } = checkCompiled(compiled);
  const humanoid = vrm && vrm.humanoid;
  if (!humanoid) throw new Error('own clip: model has no humanoid');
  const mirror = vrm.meta?.metaVersion === '0';
  const times = new Float32Array(frames);
  for (let i = 0; i < frames; i++) times[i] = i / fps;

  const tracks = [];
  for (const [bone, src] of Object.entries(compiled.bones)) {
    const node = humanoid.getNormalizedBoneNode(bone);
    if (!node) continue;
    const values = new Float32Array(frames * 4);
    for (let i = 0; i < frames; i++) {
      const x = src[i * 4], y = src[i * 4 + 1], z = src[i * 4 + 2], w = src[i * 4 + 3];
      const inv = 1 / Math.hypot(x, y, z, w);
      // Same mirror as packedClips.js: x and z flip on a VRM 0.x model.
      values[i * 4] = (mirror ? -x : x) * inv;
      values[i * 4 + 1] = y * inv;
      values[i * 4 + 2] = (mirror ? -z : z) * inv;
      values[i * 4 + 3] = w * inv;
    }
    tracks.push(new THREE.QuaternionKeyframeTrack(`${node.name}.quaternion`, times, values));
  }
  if (!tracks.length) throw new Error(`own clip: ${compiled.id}: no bone of it exists on this model`);

  if (compiled.hips_y) {
    const node = humanoid.getNormalizedBoneNode('hips');
    const restY = humanoid.normalizedRestPose?.hips?.position?.[1];
    if (node && restY) {
      // Vertical only (x/z stay 0): the same rescale as a pak hips track (this model's rest height / the reference's).
      const scale = hipsHeight > 0 ? restY / hipsHeight : 1;
      const values = new Float32Array(frames * 3);
      for (let i = 0; i < frames; i++) values[i * 3 + 1] = compiled.hips_y[i] * scale;
      tracks.push(new THREE.VectorKeyframeTrack(`${node.name}.position`, times, values));
    }
  }
  const clip = new THREE.AnimationClip(`own:${compiled.id}@${compiled.rev ?? 0}`, duration, tracks);
  // `blend: "additive"` (compiled by move_clip.py): the bones are DELTAS on the pose the body has at that moment. three
  // applies an additive clip on top of the live pose (base x delta, the same convention as the lucyclip delta). A clip
  // without the field is a normal clip, exactly as before.
  if (compiled.blend === 'additive') clip.blendMode = THREE.AdditiveAnimationBlendMode;
  return clip;
}

/**
 * Expression sampler of a compiled move: `(tSeconds) => { happy: w, ... }` with only the keys the move drives
 * (`fn.keys`; empty when it has none). Weights are linearly interpolated at the move's frame rate and clamped 0..1.
 */
export function exprTrack(compiled) {
  const fps = Number(compiled && compiled.fps) || OWN_FPS;
  const src = compiled && compiled.expr && typeof compiled.expr === 'object' ? compiled.expr : {};
  const keys = Object.keys(src).filter((k) => OWN_EXPR_KEYS.includes(k) && asList(src[k]) && src[k].length > 0);
  const fn = (t) => {
    const out = {};
    const f = Math.max(0, Number(t) || 0) * fps;
    for (const k of keys) {
      const a = src[k];
      const i = Math.min(a.length - 1, Math.floor(f));
      const j = Math.min(a.length - 1, i + 1);
      const u = i === j ? 0 : Math.min(1, f - i);
      const v = a[i] + (a[j] - a[i]) * u;
      out[k] = Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
    }
    return out;
  };
  fn.keys = keys;
  fn.duration = Number(compiled && compiled.duration_s) || 0;
  return fn;
}

// ---------------------------------------------------------------------------------------------------------------
// Honest completion: did the body REALLY play the clip?

const ACTIVE_W = 0.5;            // an action counts as "playing" while its effective weight is at least this
const MIN_STRONG_RATIO = 0.8;    // ... for at least this share of the time the controller meant it to be strong
const RELEASE_SLACK_S = 0.15;    // natural end: the controller released it within this of its own fade-out start
const START_TIMEOUT_S = 8;       // never became the active one-shot (clip load + a stalled frame are far below this)
const AFTER_END_S = 0.6;         // after the release, wait at most this beyond the fade-out for the weight to settle

/**
 * Per-frame evidence for actions played through MovementController.playOnce ('full') / playUpperBodyOnce ('upper').
 *
 * The weight of the clip's mixer action is read each frame. MovementController keeps its current one-shot in the
 * non-public `_external` (full) / `_upperAction` (upper) fields and the one-shot clip is a fresh object per call
 * (stripRootMotion), so `mixer.existingAction(clip)` cannot find it; the two fields are only READ, never written (the
 * controller is locked core). If a future controller drops them the tracker falls back to the promise result alone.
 *
 * `ok` = the clip was found and played to its end (not cut by stop / another gesture) and its effective weight was
 * >= 0.5 for >= 80 % of the time the controller itself intends it to be strong. That time is the clip duration minus
 * half of each of its own fade ramps (a smoothstep ramp crosses 0.5 in the middle); a clip that plays normally scores
 * ~1.0, a clip that is registered but drowned, cut or never played scores low.
 *
 * `onDone(id, { ok, played_s, aborted, reason, detail })` fires exactly once per tracked action.
 */
export function createActionTracker(movement, onDone) {
  const entries = new Set();
  const handle = (kind) => (kind === 'upper' ? movement._upperAction : movement._external);

  function finish(e, ok, reason) {
    if (e.done) return;
    e.done = true;
    entries.delete(e);
    const expected = Math.max(0.1, e.dur - e.fadeIn / 2 - e.fadeOut / 2);
    const ratio = e.action ? e.strong / expected : 0;
    const played = Math.round(Math.min(e.maxT, e.dur || e.maxT) * 100) / 100;
    try {
      onDone(e.id, {
        ok: !!ok, played_s: played, aborted: reason === 'interrupted', reason: ok ? '' : (reason || 'weak'),
        detail: { kind: e.kind, dur: e.dur, ratio: Math.round(ratio * 100) / 100, strong_s: Math.round(e.strong * 100) / 100 },
      });
    } catch { /* the sender must never break the frame loop */ }
  }

  return {
    /** Call right BEFORE movement.playOnce / playUpperBodyOnce; pass the result to `attach`. */
    begin(id, kind, { fade = 0.3 } = {}) {
      const e = {
        id, kind, fade, prev: handle(kind), action: null, dur: 0, fadeIn: 0, fadeOut: 0,
        strong: 0, maxT: 0, wall: 0, released: false, releaseT: 0, settled: undefined, done: false,
        measurable: kind === 'upper' ? '_upperAction' in movement : '_external' in movement,
      };
      entries.add(e);
      return e;
    },
    attach(e, promise) {
      Promise.resolve(promise).then(
        (v) => { e.settled = v; if (!e.measurable && v !== false) finish(e, true, ''); },
        () => { e.settled = false; finish(e, false, 'error'); });
    },
    /** Once per frame, AFTER movement.update(dt). */
    tick(dt) {
      for (const e of [...entries]) {
        e.wall += dt;
        if (!e.action) {
          const cur = handle(e.kind);
          if (cur && cur !== e.prev) {
            e.action = cur;
            e.dur = cur.getClip().duration || 0;
            if (e.kind === 'upper') e.fadeIn = e.fadeOut = Math.min(e.fade, e.dur / 3);
            else { e.fadeIn = Number(movement.externalFadeDuration) || 0.5; e.fadeOut = Number(movement._externalBack) || 0.3; }
          } else if (e.settled === false) {
            finish(e, false, 'not_played');
            continue;
          } else if (e.wall > START_TIMEOUT_S) {
            finish(e, false, 'not_started');
            continue;
          } else continue;
        }
        const a = e.action;
        const live = a.isScheduled() && a.enabled;
        const w = live ? a.getEffectiveWeight() : 0;
        const t = live ? a.time : 0;                      // a stopped action's time resets to 0
        if (w >= ACTIVE_W) e.strong += dt;
        const isCur = handle(e.kind) === a;
        if (!e.released && !isCur) {
          // The controller let go of it: a natural end starts its fade-out about `fadeOut` before the clip end.
          e.released = true;
          e.releaseT = e.wall;
          const rem = e.dur - Math.max(e.maxT, t);
          if (rem > e.fadeOut + RELEASE_SLACK_S) { finish(e, false, 'interrupted'); continue; }
        }
        if (t > e.maxT) e.maxT = t;
        if (e.released) {
          const settledOut = !live || w < 0.02 || t < e.maxT - 0.05 || e.wall - e.releaseT > e.fadeOut + AFTER_END_S;
          if (settledOut) {
            const expected = Math.max(0.1, e.dur - e.fadeIn / 2 - e.fadeOut / 2);
            finish(e, e.strong / expected >= MIN_STRONG_RATIO, 'weak');
          }
        } else if (e.wall > e.dur + e.fadeIn + 4) {
          finish(e, false, 'timeout');
        }
      }
    },
    /** Number of actions still being measured. */
    get pending() { return entries.size; },
  };
}
