/**
 * Static knowledge the editor shows next to the sliders: the pose guide (what +x / +y / +z does per bone, Turkish), the
 * validator's per-bone ranges (used ONLY to size the sliders: the validator itself stays the authority), the rest pose
 * and the pak clips' catalogue meanings. They come from `GET /api/own-moves/guide` (generated config files); without it
 * the page still works: the rest pose is read from the animation pack (Idle at t = 0, as the validator defines it).
 */
import { loadAnimationPack } from '../vrm/packedClips.js';
import { api } from './api.js';
import { slerp, QID } from './clipModel.js';

export const REST_CLIP = 'animations/vrma_gen/mixamo/Idle.vrma';
const AXES = ['x', 'y', 'z'];

export async function loadGuide() {
  const r = await api.guide();
  const d = r.ok && r.data && typeof r.data === 'object' ? r.data : null;
  const ok = !!(d && (d.pose_guide || d.limits || d.rest_pose || d.catalog));
  return { ok, status: r.status, G: ok ? d : {} };
}

function sampleTrack(tr, t) {
  const { times, values } = tr;
  const n = times.length;
  const q = (i) => [values[i * 4], values[i * 4 + 1], values[i * 4 + 2], values[i * 4 + 3]];
  if (t <= times[0]) return q(0);
  if (t >= times[n - 1]) return q(n - 1);
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (times[m] <= t) lo = m; else hi = m; }
  return slerp(q(lo), q(hi), (t - times[lo]) / ((times[hi] - times[lo]) || 1));
}

/** Absolute pose ({bone: quat}, clip space) of pak clip `key` at `t` seconds; null when the clip is not in the pack. */
export function pakPoseAt(pack, key, t) {
  const e = pack && pack.track(key);
  if (!e) return null;
  const out = {};
  for (const [bone, tr] of e.rot) out[bone] = sampleTrack(tr, t);
  return out;
}
export function pakDuration(pack, key) { const e = pack && pack.track(key); return e ? e.duration : 0; }

/** The rest pose the validator uses: the guide's file when served, else the idle clip's first frame from the pack. */
export function restPose(G, pack) {
  const r = G && G.rest_pose && G.rest_pose.bones;
  if (r && Object.keys(r).length) return r;
  return pakPoseAt(pack, REST_CLIP, 0) || {};
}

export function pakLabel(G, key) {
  const c = G && G.catalog && G.catalog[key];
  const base = key.split('/').pop().replace(/\.vrma$/i, '');
  return { name: base, short: (c && c.short) || '', does: (c && c.does) || '', duration: (c && c.duration) || null };
}

/** Slider window for one axis of a bone's DELTA: the validator's absolute range minus the rest angle (a guide, not a rule). */
export function sliderRange(G, bone, ax) {
  const e = G && G.limits && G.limits.bones && G.limits.bones[bone];
  if (!e) return [-180, 180];
  const rest = (e.rest_deg && e.rest_deg[ax]) || 0;
  const [lo, hi] = e.range_deg[ax];
  return [Math.min(0, Math.floor(lo - rest)), Math.max(0, Math.ceil(hi - rest))];
}
export function absRangeText(G, bone, ax) {
  const e = G && G.limits && G.limits.bones && G.limits.bones[bone];
  return e ? `${Math.round(e.range_deg[ax][0])}° .. ${Math.round(e.range_deg[ax][1])}°` : '';
}

/** [plus text, minus text] for axis `ax` of `bone` from the pose guide (fingers: from their group), or ['', '']. */
export function axisHints(G, bone, ax) {
  const pg = G && G.pose_guide;
  if (!pg) return ['', ''];
  const b = pg.bones && pg.bones[bone];
  if (b && b[ax + '+']) return [b[ax + '+'], b[ax + '-'] || ''];
  for (const g of Object.values(pg.groups || {})) {
    if ((g.bones || []).includes(bone)) return ax === 'z' ? [g['z+'] || '', g['z-'] || ''] : ['', ''];
  }
  return ['', ''];
}
export { AXES, QID };
