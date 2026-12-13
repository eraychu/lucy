/**
 * Pure data model of the animation editor: the `lucyclip/1` JSON, its key operations, mirror, undo history.
 * No DOM and no three.js here (testable in node). Python (`core/mind/move_clip.py`) stays the ONE authority for limits,
 * easing and compiling; the small evaluator below only shows a slider value / seeds a new key and mirrors the
 * documented semantics: a key is a DELTA on the base pose (XYZ euler degrees or a quaternion), implicit identity key at
 * t = 0, an ease shapes the way from THIS key to the next.
 */

export const EASES = ['linear', 'smooth', 'in', 'out', 'hold'];
export const EASE_TR = { linear: 'doğrusal', smooth: 'yumuşak', in: 'yavaş başla', out: 'yavaş bitir', hold: 'sabit tut' };
export const EXPR_KEYS = ['happy', 'sad', 'angry', 'surprised', 'relaxed', 'blink'];
export const EXPR_TR = { happy: 'mutlu', sad: 'üzgün', angry: 'kızgın', surprised: 'şaşkın', relaxed: 'rahat', blink: 'göz kırpma' };
export const EMOTIONS = ['happy', 'sad', 'angry', 'surprised', 'relaxed', 'shy', 'smug', 'neutral'];
export const EMOTION_TR = { happy: 'mutlu', sad: 'üzgün', angry: 'kızgın', surprised: 'şaşkın', relaxed: 'rahat', shy: 'utangaç', smug: 'kendini beğenmiş', neutral: 'nötr' };
export const ID_RE = /^own_[a-z0-9_]{1,40}$/;
export const SCHEMA = 'lucyclip/1';
export const MIN_DUR = 0.3;
export const MAX_DUR = 12;
export const T_STEP = 0.01;           // keys are written on a 10 ms grid
export const KEY_SNAP = 0.02;         // a key within this of the scrub time counts as "the key here"
export const GIMBAL_DEG = 85;         // beyond this |y| the validator keeps a quaternion instead of euler

// ---------------------------------------------------------------------------------------------------------------
// Bones: Turkish names, groups, mirror partner

const PART_TR = {
  Shoulder: 'omuz', UpperArm: 'üst kol', LowerArm: 'ön kol (dirsek)', Hand: 'el',
  UpperLeg: 'uyluk', LowerLeg: 'alt bacak (diz)', Foot: 'ayak', Toes: 'ayak parmakları',
};
const SIDE_TR = { left: 'sol', right: 'sağ' };
const FINGER_TR = { Thumb: 'başparmak', Index: 'işaret', Middle: 'orta', Ring: 'yüzük', Little: 'serçe' };
const SEG_TR = { Metacarpal: 'kök', Proximal: 'alt boğum', Intermediate: 'orta boğum', Distal: 'uç boğum' };
const CENTER_TR = { hips: 'kalça', spine: 'bel', chest: 'göğüs', upperChest: 'üst göğüs', neck: 'boyun', head: 'baş' };

export function boneTr(bone) {
  if (CENTER_TR[bone]) return CENTER_TR[bone];
  const m = /^(left|right)(.+)$/.exec(bone);
  if (!m) return bone;
  const side = SIDE_TR[m[1]];
  if (PART_TR[m[2]]) return `${side} ${PART_TR[m[2]]}`;
  const f = /^(Thumb|Index|Middle|Ring|Little)(Metacarpal|Proximal|Intermediate|Distal)$/.exec(m[2]);
  if (f) return `${side} ${FINGER_TR[f[1]]} ${SEG_TR[f[2]]}`;
  return bone;
}

const FINGERS = (s) => ['Thumb', 'Index', 'Middle', 'Ring', 'Little'].flatMap((f) =>
  (f === 'Thumb' ? ['Metacarpal', 'Proximal', 'Distal'] : ['Proximal', 'Intermediate', 'Distal']).map((x) => `${s}${f}${x}`));

export const BONE_GROUPS = [
  { id: 'head', tr: 'Baş ve boyun', bones: ['head', 'neck'] },
  { id: 'torso', tr: 'Gövde', bones: ['upperChest', 'chest', 'spine', 'hips'] },
  { id: 'rarm', tr: 'Sağ kol', bones: ['rightShoulder', 'rightUpperArm', 'rightLowerArm', 'rightHand'] },
  { id: 'larm', tr: 'Sol kol', bones: ['leftShoulder', 'leftUpperArm', 'leftLowerArm', 'leftHand'] },
  { id: 'rfing', tr: 'Sağ el parmakları', bones: FINGERS('right') },
  { id: 'lfing', tr: 'Sol el parmakları', bones: FINGERS('left') },
  { id: 'legs', tr: 'Bacaklar', bones: ['rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes', 'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes'] },
];
export const ALL_BONES = BONE_GROUPS.flatMap((g) => g.bones);
const LOWER = new Set(['hips', ...BONE_GROUPS[6].bones]);
/** Bones an "upper" layer clip may not drive (the validator's `lower_body`; `limits` overrides when known). */
export function isLowerBody(bone, limits) {
  const e = limits && limits.bones && limits.bones[bone];
  return e && typeof e.lower_body === 'boolean' ? e.lower_body : LOWER.has(bone);
}

export function mirrorBone(bone) {
  if (bone.startsWith('left')) return 'right' + bone.slice(4);
  if (bone.startsWith('right')) return 'left' + bone.slice(5);
  return bone;
}
export const isCenterBone = (bone) => mirrorBone(bone) === bone;

// ---------------------------------------------------------------------------------------------------------------
// Quaternions ([x,y,z,w]) and XYZ euler degrees (three.js order, = core/mind/move_math)

const D2R = Math.PI / 180;
export const QID = [0, 0, 0, 1];
export const qmul = (a, b) => [
  a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
  a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
  a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]];
export const qconj = (a) => [-a[0], -a[1], -a[2], a[3]];
export function qnorm(a) {
  const n = Math.hypot(a[0], a[1], a[2], a[3]) || 1;
  return [a[0] / n, a[1] / n, a[2] / n, a[3] / n];
}
export const qdot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
export function qangleDeg(a, b) {
  const d = Math.min(1, Math.abs(qdot(a, b)));
  return 2 * Math.acos(d) / D2R;
}
export function slerp(a, b, u) {
  let d = qdot(a, b);
  let bb = b;
  if (d < 0) { d = -d; bb = [-b[0], -b[1], -b[2], -b[3]]; }
  if (d > 0.9995) return qnorm(a.map((v, i) => v + (bb[i] - v) * u));
  const th = Math.acos(d), s = Math.sin(th);
  const wa = Math.sin((1 - u) * th) / s, wb = Math.sin(u * th) / s;
  return qnorm(a.map((v, i) => v * wa + bb[i] * wb));
}
export function eulerToQuat(deg) {
  const [x, y, z] = deg.map((v) => v * D2R / 2);
  const c1 = Math.cos(x), c2 = Math.cos(y), c3 = Math.cos(z), s1 = Math.sin(x), s2 = Math.sin(y), s3 = Math.sin(z);
  return [s1 * c2 * c3 + c1 * s2 * s3, c1 * s2 * c3 - s1 * c2 * s3, c1 * c2 * s3 + s1 * s2 * c3, c1 * c2 * c3 - s1 * s2 * s3];
}
export function quatToEuler(q0) {
  const [x, y, z, w] = qnorm(q0);
  const m11 = 1 - 2 * (y * y + z * z), m12 = 2 * (x * y - z * w), m13 = 2 * (x * z + y * w);
  const m22 = 1 - 2 * (x * x + z * z), m23 = 2 * (y * z - x * w), m32 = 2 * (y * z + x * w), m33 = 1 - 2 * (x * x + y * y);
  const ey = Math.asin(Math.max(-1, Math.min(1, m13)));
  let ex, ez;
  if (Math.abs(m13) < 0.9999999) { ex = Math.atan2(-m23, m33); ez = Math.atan2(-m12, m11); } else { ex = Math.atan2(m32, m22); ez = 0; }
  return [ex / D2R, ey / D2R, ez / D2R];
}
/** Mirror across the body's mid plane (x -> -x) of a rotation: (x, y, z, w) -> (x, -y, -z, w); the same as euler (x, -y, -z). */
export const mirrorQuat = (q) => [q[0], -q[1], -q[2], q[3]];
export const mirrorEuler = (e) => [e[0], -e[1], -e[2]];

export const round = (v, n = 2) => { const f = 10 ** n; return Math.round(v * f) / f; };
export const snapT = (t) => round(Math.round(t / T_STEP) * T_STEP, 3);

export function keyQuat(k) {
  if (Array.isArray(k.euler_deg)) return eulerToQuat(k.euler_deg);
  if (Array.isArray(k.quat)) return qnorm(k.quat);
  return QID;
}
export function keyEuler(k) { return Array.isArray(k.euler_deg) ? k.euler_deg.slice() : quatToEuler(keyQuat(k)); }

/** The key value as the best representation: euler when it is away from gimbal, else a quaternion (as the validator does). */
export function deltaKey(t, q, ease = 'smooth') {
  const e = quatToEuler(q);
  if (Math.abs(e[1]) < GIMBAL_DEG) return { t, euler_deg: e.map((v) => round(v, 2)), ease };
  return { t, quat: qnorm(q).map((v) => round(v, 5)), ease };
}

export function easeU(u, kind) {
  if (kind === 'linear') return u;
  if (kind === 'in') return u * u;
  if (kind === 'out') return 1 - (1 - u) * (1 - u);
  if (kind === 'hold') return 0;
  return u * u * (3 - 2 * u);
}

/** Display evaluator: the delta of a rotation track at `t` (identity before the first key, last value held). */
export function evalRot(keys, t) {
  const ks = (keys || []).slice();
  if (!ks.length) return QID;
  if (ks[0].t > 1e-9) ks.unshift({ t: 0, euler_deg: [0, 0, 0], ease: 'smooth' });
  if (t >= ks[ks.length - 1].t) return keyQuat(ks[ks.length - 1]);
  if (t <= ks[0].t) return keyQuat(ks[0]);
  let i = 0;
  while (i + 1 < ks.length && ks[i + 1].t <= t) i++;
  const span = ks[i + 1].t - ks[i].t;
  const u = span > 1e-12 ? (t - ks[i].t) / span : 1;
  const e = easeU(u, ks[i].ease || 'smooth');
  if (e <= 0) return keyQuat(ks[i]);
  return slerp(keyQuat(ks[i]), keyQuat(ks[i + 1]), e);
}
export function evalScalar(keys, t, field) {
  const ks = (keys || []).slice();
  if (!ks.length) return 0;
  if (ks[0].t > 1e-9) ks.unshift({ t: 0, [field]: 0, ease: 'smooth' });
  if (t >= ks[ks.length - 1].t) return ks[ks.length - 1][field];
  if (t <= ks[0].t) return ks[0][field];
  let i = 0;
  while (i + 1 < ks.length && ks[i + 1].t <= t) i++;
  const span = ks[i + 1].t - ks[i].t;
  const e = easeU(span > 1e-12 ? (t - ks[i].t) / span : 1, ks[i].ease || 'smooth');
  return e <= 0 ? ks[i][field] : ks[i][field] + (ks[i + 1][field] - ks[i][field]) * e;
}

// ---------------------------------------------------------------------------------------------------------------
// The clip

export function newClip(id, author = 'eray') {
  return {
    schema: SCHEMA, id, rev: 1, author, created: Math.floor(Date.now() / 1000), title: 'Yeni hareket',
    meaning: { does: '', short: '', you_did: '', feelings: [], fit: {}, kind: 'jest', quiet_desk: false },
    duration_s: 2, loop: 'once', layer: 'upper', blend: 'override', base: 'rest', tracks: { bones: {}, expr: {} },
  };
}
export const cloneClip = (c) => JSON.parse(JSON.stringify(c));

/** Fill the fields the editor relies on (a clip from the server, an import or a pasted JSON may lack some). */
export function normalizeClip(c) {
  const o = cloneClip(c);
  o.schema = o.schema || SCHEMA;
  o.meaning = Object.assign({ does: '', short: '', you_did: '', feelings: [], fit: {}, kind: 'jest', quiet_desk: false }, o.meaning || {});
  if (!Array.isArray(o.meaning.feelings)) o.meaning.feelings = [];
  if (!o.meaning.fit || typeof o.meaning.fit !== 'object') o.meaning.fit = {};
  o.tracks = o.tracks && typeof o.tracks === 'object' ? o.tracks : {};
  if (!o.tracks.bones || typeof o.tracks.bones !== 'object') o.tracks.bones = {};
  if (o.tracks.expr !== undefined && (o.tracks.expr === null || typeof o.tracks.expr !== 'object')) o.tracks.expr = {};
  if (!o.tracks.expr) o.tracks.expr = {};
  o.layer = o.layer || 'upper';
  o.base = o.base || 'rest';
  return o;
}
/** A copy without the empty containers (what is sent to the server / shown as JSON). */
export function exportClip(c) {
  const o = cloneClip(c);
  const tr = o.tracks || {};
  if (tr.expr && !Object.keys(tr.expr).length) delete tr.expr;
  if (tr.hips_y && !tr.hips_y.length) delete tr.hips_y;
  return o;
}

export function trackOf(clip, kind, name) {
  const tr = clip.tracks || {};
  if (kind === 'bone') return (tr.bones || {})[name] || null;
  if (kind === 'expr') return (tr.expr || {})[name] || null;
  if (kind === 'hips') return tr.hips_y || null;
  return null;
}
function ensureTrack(clip, kind, name) {
  clip.tracks = clip.tracks || {};
  if (kind === 'bone') { clip.tracks.bones = clip.tracks.bones || {}; return (clip.tracks.bones[name] ||= []); }
  if (kind === 'expr') { clip.tracks.expr = clip.tracks.expr || {}; return (clip.tracks.expr[name] ||= []); }
  return (clip.tracks.hips_y ||= []);
}
function dropIfEmpty(clip, kind, name) {
  const tr = clip.tracks || {};
  if (kind === 'bone' && tr.bones && tr.bones[name] && !tr.bones[name].length) delete tr.bones[name];
  if (kind === 'expr' && tr.expr && tr.expr[name] && !tr.expr[name].length) delete tr.expr[name];
  if (kind === 'hips' && tr.hips_y && !tr.hips_y.length) delete tr.hips_y;
}

/** Index of the key at about `t` (within `tol`), or -1. */
export function keyIndexAt(keys, t, tol = KEY_SNAP) {
  let best = -1, bd = tol + 1e-9;
  (keys || []).forEach((k, i) => { const d = Math.abs(k.t - t); if (d < bd) { bd = d; best = i; } });
  return best;
}

/** Write (or overwrite) a rotation key at `t`; returns its index. `value` = a key body ({euler_deg} or {quat}). */
export function upsertKey(clip, kind, name, t, body) {
  const keys = ensureTrack(clip, kind, name);
  const i = keyIndexAt(keys, t);
  if (i >= 0) {
    const old = keys[i];
    const nk = { t: old.t, ...body, ease: body.ease || old.ease || 'smooth' };
    keys[i] = nk;
    return i;
  }
  const nk = { t: snapT(t), ...body, ease: body.ease || 'smooth' };
  keys.push(nk);
  keys.sort((a, b) => a.t - b.t);
  return keys.indexOf(nk);
}
export function setBoneDelta(clip, bone, t, q, ease) {
  const k = deltaKey(snapT(t), q, ease);
  delete k.t;
  return upsertKey(clip, 'bone', bone, t, k);
}
export function deleteKeyAt(clip, kind, name, i) {
  const keys = trackOf(clip, kind, name);
  if (!keys || i < 0 || i >= keys.length) return false;
  keys.splice(i, 1);
  dropIfEmpty(clip, kind, name);
  return true;
}
export function deleteTrack(clip, kind, name) {
  const tr = clip.tracks || {};
  if (kind === 'bone' && tr.bones) delete tr.bones[name];
  if (kind === 'expr' && tr.expr) delete tr.expr[name];
  if (kind === 'hips') delete tr.hips_y;
}
/** Move key `i` to time `t` (kept strictly between its neighbours); returns the new index. */
export function moveKey(clip, kind, name, i, t, duration) {
  const keys = trackOf(clip, kind, name);
  if (!keys || !keys[i]) return i;
  const lo = i > 0 ? keys[i - 1].t + T_STEP : 0;
  const hi = i + 1 < keys.length ? keys[i + 1].t - T_STEP : duration;
  keys[i].t = round(Math.min(Math.max(snapT(t), lo), Math.max(lo, hi)), 3);
  return i;
}
export function setEase(clip, kind, name, i, ease) {
  const keys = trackOf(clip, kind, name);
  if (keys && keys[i] && EASES.includes(ease)) { keys[i].ease = ease; return true; }
  return false;
}

/** Every track as {kind, name, keys}, in a stable display order. */
export function listTracks(clip) {
  const out = [];
  const tr = clip.tracks || {};
  for (const b of ALL_BONES) if (tr.bones && tr.bones[b]) out.push({ kind: 'bone', name: b, keys: tr.bones[b] });
  for (const b of Object.keys(tr.bones || {})) if (!ALL_BONES.includes(b)) out.push({ kind: 'bone', name: b, keys: tr.bones[b] });
  if (tr.hips_y) out.push({ kind: 'hips', name: 'hips_y', keys: tr.hips_y });
  for (const e of EXPR_KEYS) if (tr.expr && tr.expr[e]) out.push({ kind: 'expr', name: e, keys: tr.expr[e] });
  return out;
}
export function allKeyTimes(clip) {
  const s = new Set();
  for (const t of listTracks(clip)) for (const k of t.keys) s.add(round(k.t, 3));
  return [...s].sort((a, b) => a - b);
}
export function lastKeyTime(clip) {
  const ts = allKeyTimes(clip);
  return ts.length ? ts[ts.length - 1] : 0;
}
export function neighbours(keys, t) {
  let prev = null, next = null;
  for (const k of keys || []) {
    if (k.t < t - 1e-6) prev = k;
    else if (k.t > t + 1e-6 && !next) next = k;
  }
  return { prev, next };
}
export function trackLabel(kind, name) {
  if (kind === 'bone') return boneTr(name);
  if (kind === 'expr') return 'ifade: ' + (EXPR_TR[name] || name);
  return 'kalça yüksekliği';
}

// ---------------------------------------------------------------------------------------------------------------
// Mirror (left <-> right). A delta lives in the bone's own local frame: mirrored it keeps x and negates y, z.

export function mirrorKeyBody(k) {
  const o = { t: k.t, ease: k.ease || 'smooth' };
  if (Array.isArray(k.euler_deg)) o.euler_deg = mirrorEuler(k.euler_deg).map((v) => round(v, 2) + 0);   // + 0 turns -0 into 0
  else if (Array.isArray(k.quat)) o.quat = mirrorQuat(k.quat).map((v) => round(v, 5));
  return o;
}
export function mirrorClip(clip) {
  const o = cloneClip(clip);
  const bones = {};
  for (const [b, keys] of Object.entries(clip.tracks?.bones || {})) bones[mirrorBone(b)] = keys.map(mirrorKeyBody);
  o.tracks.bones = bones;
  return o;
}
/** Copy the key of `bone` at index `i` onto the opposite bone (same time, mirrored value). Central bones mirror in place. */
export function mirrorKeyToOpposite(clip, bone, i) {
  const keys = trackOf(clip, 'bone', bone);
  if (!keys || !keys[i]) return null;
  const m = mirrorKeyBody(keys[i]);
  const target = mirrorBone(bone);
  const t = m.t;
  delete m.t;
  const idx = upsertKey(clip, 'bone', target, t, m);
  return { bone: target, i: idx };
}

// ---------------------------------------------------------------------------------------------------------------
// Undo / redo (snapshots; consecutive edits with the same coalesce tag inside a short window share one step)

export class History {
  constructor(limit = 200) { this.undoS = []; this.redoS = []; this.limit = limit; this.lastTag = ''; this.lastAt = 0; }
  reset() { this.undoS = []; this.redoS = []; this.lastTag = ''; this.lastAt = 0; }
  /** Call BEFORE a mutation with the clip as it is now. */
  record(clip, tag = '', now = Date.now(), windowMs = 700) {
    const same = tag && tag === this.lastTag && now - this.lastAt < windowMs;
    this.lastTag = tag; this.lastAt = now;
    this.redoS = [];
    if (same) return;
    this.undoS.push(JSON.stringify(clip));
    if (this.undoS.length > this.limit) this.undoS.shift();
  }
  get canUndo() { return this.undoS.length > 0; }
  get canRedo() { return this.redoS.length > 0; }
  undo(current) {
    if (!this.undoS.length) return null;
    this.redoS.push(JSON.stringify(current));
    this.lastTag = '';
    return JSON.parse(this.undoS.pop());
  }
  redo(current) {
    if (!this.redoS.length) return null;
    this.undoS.push(JSON.stringify(current));
    this.lastTag = '';
    return JSON.parse(this.redoS.pop());
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Validator messages: find the bone and time a Turkish sentence talks about ("sağ üst kol (rightUpperArm), 0.55 sn: ...")

export function parseMessage(msg, knownBones = ALL_BONES) {
  const out = { bone: null, expr: null, t: null };
  const m = /\(([A-Za-z]+)\)/.exec(msg);
  if (m && knownBones.includes(m[1])) out.bone = m[1];
  else {
    // "sağ ön kol başın içine ..." (no english tag): side + limb part
    const g = /(sağ|sol) (üst kol|ön kol|bilek|el|omuz|uyluk|alt bacak|ayak)(?![a-zçğıöşü])/.exec(msg);
    if (g) {
      const part = { 'üst kol': 'UpperArm', 'ön kol': 'LowerArm', bilek: 'Hand', el: 'Hand', omuz: 'Shoulder', uyluk: 'UpperLeg', 'alt bacak': 'LowerLeg', ayak: 'Foot' }[g[2]];
      const b = (g[1] === 'sağ' ? 'right' : 'left') + part;
      if (knownBones.includes(b)) out.bone = b;
    }
  }
  const e = /(?:expr\.|ifade )(happy|sad|angry|surprised|relaxed|blink)/.exec(msg);
  if (e) out.expr = e[1];
  const t = /(\d+(?:\.\d+)?) sn/.exec(msg);
  if (t) out.t = parseFloat(t[1]);
  return out;
}

/** Slug rule of the store: `own_` + [a-z0-9_]{1,40}; Turkish letters are folded. */
export function slugify(text) {
  const map = { ç: 'c', ğ: 'g', ı: 'i', ö: 'o', ş: 's', ü: 'u', Ç: 'c', Ğ: 'g', İ: 'i', I: 'i', Ö: 'o', Ş: 's', Ü: 'u' };
  const s = String(text || '').replace(/[çğıöşüÇĞİIÖŞÜ]/g, (c) => map[c]).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return s.slice(0, 40);
}
export function suggestId(text) {
  const s = slugify(text);
  return 'own_' + (s.startsWith('own_') ? s.slice(4) : s || 'hareket');
}
