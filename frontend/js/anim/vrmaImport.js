/**
 * `.vrma` import: the vendored GLTFLoader + VRMAnimationLoaderPlugin + createVRMAnimationClip on the editor's own VRM,
 * resampled at ~10 Hz into lucyclip keys as DELTAS from the rest pose, thinned (a key is dropped when the neighbours
 * reproduce it within a small angle), author "import". The result goes to the validator like everything else; an import
 * is never clamped, so a limit violation comes back as an error the page shows (by design).
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMAnimationLoaderPlugin, createVRMAnimationClip } from '@pixiv/three-vrm-animation';
import {
  ALL_BONES, QID, qmul, qconj, qdot, qangleDeg, slerp, deltaKey, isLowerBody, snapT, suggestId, newClip, MAX_DUR, MIN_DUR,
} from './clipModel.js';

const MOVE_EPS_DEG = 1.5;       // a bone that never leaves its rest pose by more than this is not written
const SIZE_BUDGET = 56000;      // bytes of JSON; the validator's file limit is 64 KB (its json.dumps uses spaces)
const TOLERANCES = [1, 1.6, 2.5, 4, 6];

/** Greedy thinning: keep first / last and every sample the slerp of the kept neighbours would miss by more than `tol`. */
export function thin(ts, qs, tol) {
  const keep = new Set([0, qs.length - 1]);
  const rec = (a, b) => {
    let worst = -1, wd = tol;
    for (let i = a + 1; i < b; i++) {
      const u = (ts[i] - ts[a]) / ((ts[b] - ts[a]) || 1);
      const d = qangleDeg(qs[i], slerp(qs[a], qs[b], u));
      if (d > wd) { wd = d; worst = i; }
    }
    if (worst >= 0) { keep.add(worst); rec(a, worst); rec(worst, b); }
  };
  rec(0, qs.length - 1);
  return [...keep].sort((a, b) => a - b);
}

export async function importVrma(file, vrm, rest, { hz = 20 } = {}) {
  const notes = [];
  const loader = new GLTFLoader();
  loader.register((p) => new VRMAnimationLoaderPlugin(p));
  let gltf;
  try {
    const buf = await file.arrayBuffer();
    gltf = await new Promise((res, rej) => loader.parse(buf, '', res, rej));
  } catch (e) {
    throw new Error('Dosya okunamadı; geçerli bir .vrma değil gibi görünüyor' + (e && e.message ? ` (${e.message})` : '') + '.');
  }
  const va = gltf.userData && gltf.userData.vrmAnimations && gltf.userData.vrmAnimations[0];
  if (!va) throw new Error('Bu dosyada VRM animasyonu (VRMC_vrm_animation) bulunamadı.');
  const clip = createVRMAnimationClip(va, vrm);
  const mirror = vrm.meta?.metaVersion === '0';
  const byNode = new Map();
  for (const b of ALL_BONES) { const n = vrm.humanoid.getNormalizedBoneNode(b); if (n) byNode.set(n.name, b); }

  let D = clip.duration;
  if (!(D > 0)) throw new Error('Animasyonun süresi yok.');
  if (D > MAX_DUR) { notes.push(`Klip ${D.toFixed(1)} sn; ilk ${MAX_DUR} sn alındı.`); D = MAX_DUR; }
  if (D < MIN_DUR) { notes.push(`Klip çok kısaydı; süre ${MIN_DUR} sn yapıldı.`); D = MIN_DUR; }
  const n = Math.max(2, Math.ceil(D * hz - 1e-9) + 1);
  const ts = Array.from({ length: n }, (_, i) => Math.min(D, i / hz));

  const series = {};
  for (const tr of clip.tracks) {
    if (!(tr instanceof THREE.QuaternionKeyframeTrack)) continue;
    const bone = byNode.get(tr.name.replace(/\.quaternion$/, ''));
    if (!bone) continue;
    const it = tr.createInterpolant();
    const r = rest[bone] || QID;
    const rc = qconj(r);
    let prev = null;
    series[bone] = ts.map((t) => {
      const v = it.evaluate(Math.min(t, tr.times[tr.times.length - 1]));
      let q = [v[0], v[1], v[2], v[3]];
      if (mirror) q = [-q[0], q[1], -q[2], q[3]];             // back to the clip's (VRM 1.0) space
      let d = qmul(rc, q);
      if (prev && qdot(prev, d) < 0) d = d.map((x) => -x);
      prev = d;
      return d;
    });
  }
  let layer = 'upper';
  const moving = {};
  for (const [bone, qs] of Object.entries(series)) {
    const peak = Math.max(...qs.map((q) => qangleDeg(q, QID)));
    if (peak < MOVE_EPS_DEG) continue;
    if (isLowerBody(bone) && peak > 3) layer = 'full';
    moving[bone] = qs;
  }
  if (layer === 'upper') {
    for (const b of Object.keys(moving)) if (isLowerBody(b)) delete moving[b];
  }
  if (!Object.keys(moving).length) throw new Error('Bu animasyonda dinlenme duruşundan ayrılan hiçbir kemik yok.');

  const base = file.name.replace(/\.[^.]+$/, '');
  const id = 'own_imp_' + suggestId(base).slice(4, 36);
  const out = newClip(id, 'import');
  out.title = base.slice(0, 60) || 'İçe aktarılan hareket';
  out.meaning.short = 'içe aktarılan hareket';
  out.meaning.does = `İçe aktarılan hareket (${file.name}); ne yaptığı henüz anlatılmadı.`;
  out.meaning.you_did = '';
  out.duration_s = snapT(D);
  out.layer = layer;
  let tol = TOLERANCES[0];
  for (const tl of TOLERANCES) {
    tol = tl;
    const bones = {};
    for (const [bone, qs] of Object.entries(moving)) {
      bones[bone] = thin(ts, qs, tl).map((i) => ({ ...deltaKey(snapT(ts[i]), qs[i], 'linear') }));
    }
    out.tracks = { bones, expr: {} };
    if (JSON.stringify(out).length <= SIZE_BUDGET) break;
  }
  if (tol > TOLERANCES[0]) notes.push(`Dosya büyük olduğu için anahtarlar ${tol}° toleransla sadeleştirildi.`);
  if (layer === 'full') notes.push('Alt beden hareket ediyor: katman "tüm beden" yapıldı (kalça yüksekliği içe aktarılmaz).');
  return { clip: out, notes };
}
