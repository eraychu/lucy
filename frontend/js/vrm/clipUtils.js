import * as THREE from 'three';

/**
 * Strips the clip's ROOT MOTION (net horizontal travel of the hips) and keeps its in-place sway.
 *
 * The hips X/Z become `value - start - net * u` (u = 0..1 over the clip): the clip starts at the origin, ends at the
 * origin (a loop stays seamless), and every sway the animator put in the pelvis over planted feet stays. The old
 * version zeroed X/Z outright, which pinned the pelvis and let the feet skate by the whole sway (pack scan
 * 2026-11-29: Bashful 34 cm, Happy 23 cm, Angry 21 cm, Look Around 20 cm, weight shift 15 cm, Sad Idle 12 cm).
 * Y is kept (a jump or a crouch must read as one).
 */
export function stripRootMotionFromClip(clip, vrm) {
  const hipsNodeName = vrm.humanoid?.getNormalizedBoneNode('hips')?.name;
  if (!hipsNodeName) return clip;

  const newTracks = [];

  for (const track of clip.tracks) {
    if (track.name.includes(hipsNodeName) && track.name.includes('.position')) {
      const newValues = new Float32Array(track.values.length);
      const stride = track.getValueSize();
      const v = track.values;
      const times = track.times;
      const last = v.length - stride;
      const t0 = times[0];
      const span = times[times.length - 1] - t0;
      const netX = v[last] - v[0];
      const netZ = v[last + 2] - v[2];

      for (let i = 0, k = 0; i < v.length; i += stride, k += 1) {
        const u = span > 0 ? (times[k] - t0) / span : 0;
        newValues[i] = v[i] - v[0] - netX * u;               // X: sway kept, travel removed
        newValues[i + 1] = v[i + 1];                         // Y: kept
        newValues[i + 2] = v[i + 2] - v[2] - netZ * u;       // Z: sway kept, travel removed
      }

      newTracks.push(new track.constructor(track.name, track.times, newValues));
    } else {
      newTracks.push(track);
    }
  }

  return new THREE.AnimationClip(clip.name + '_locked', clip.duration, newTracks);
}

/** Alt vücut kemikleri: üst vücut jestlerinde taban duruşu ezmemeli. */
const LOWER_BODY_BONES = [
  'hips',
  'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes',
  'rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes',
];

/**
 * Bir AnimationClip'ten alt vücut (hips + bacaklar) track'lerini çıkarır.
 * Üst vücut jestleri artık taban klipin üzerine ayrı mixer'da biner; böylece
 * otururken/yürürken konuşma jesti karakteri ayağa kaldırmaz.
 */
export function stripLowerBodyFromClip(clip, vrm) {
  const lower = new Set(LOWER_BODY_BONES);
  const nodeNames = new Set();
  for (const bone of LOWER_BODY_BONES) {
    const node = vrm?.humanoid?.getNormalizedBoneNode?.(bone);
    if (node?.name) nodeNames.add(node.name);
  }
  const tracks = clip.tracks.filter((track) => {
    const node = String(track.name || '').split('.')[0];
    if (nodeNames.has(node)) return false;
    // Normalize isimle gelen klip formatı için yedek kontrol.
    if (lower.has(node)) return false;
    return true;
  });
  if (!tracks.length) return null;
  // blendMode is carried over: an additive own move stays additive (a pak clip is NormalAnimationBlendMode: unchanged).
  return new THREE.AnimationClip(`${clip.name || 'clip'}_upper`, clip.duration, tracks, clip.blendMode);
}

/** Hips izinin ilk ve son keyframe'i arasındaki konum farkını döndürür. */
export function getAnimationEndPosition(clip, vrm) {
  const hipsNodeName = vrm.humanoid?.getNormalizedBoneNode('hips')?.name;
  if (!hipsNodeName) return null;

  for (const track of clip.tracks) {
    if (track.name.includes(hipsNodeName) && track.name.includes('.position')) {
      const stride = track.getValueSize();
      const lastIndex = track.values.length - stride;
      const startX = track.values[0];
      const startZ = track.values[2];
      const endX = track.values[lastIndex];
      const endZ = track.values[lastIndex + 2];
      return new THREE.Vector3(endX - startX, 0, endZ - startZ);
    }
  }
  return null;
}

/** Konum farkını VRM sahne köküne uygular. */
export function applyAnimationEndPosition(vrm, positionDelta) {
  if (!positionDelta) return;
  vrm.scene.position.x += positionDelta.x;
  vrm.scene.position.z += positionDelta.z;
}

/** Mevcut hips dünya konumu. */
export function getHipsWorldPosition(vrm) {
  const hipsNode = vrm.humanoid?.getNormalizedBoneNode('hips');
  if (!hipsNode) return null;
  const worldPos = new THREE.Vector3();
  hipsNode.getWorldPosition(worldPos);
  return worldPos;
}

/** Bir AnimationClip'i [startTime, endTime] aralığına kırpar. */
export function trimAnimationClip(clip, startTime, endTime) {
  startTime = Math.max(0, startTime || 0);
  const fullDuration = clip.duration;
  endTime = (typeof endTime === 'number' && endTime >= 0)
    ? Math.min(fullDuration, endTime)
    : fullDuration;

  if (endTime <= startTime) {
    console.warn('trimAnimationClip: geçersiz aralık', { startTime, endTime, duration: fullDuration });
    return null;
  }

  const newTracks = [];
  for (const track of clip.tracks) {
    const times = track.times;
    const values = track.values;
    const stride = track.getValueSize();
    const keptTimes = [];
    const keptValues = [];

    for (let i = 0; i < times.length; i++) {
      const t = times[i];
      if (t >= startTime && t <= endTime) {
        keptTimes.push(t - startTime);
        const baseIndex = i * stride;
        for (let s = 0; s < stride; s++) keptValues.push(values[baseIndex + s]);
      }
    }

    if (keptTimes.length > 0) {
      const newTimes = new Float32Array(keptTimes);
      const newValues = new Float32Array(keptValues);
      let newTrack;
      try {
        newTrack = new track.constructor(
          track.name, newTimes, newValues,
          track.getInterpolation ? track.getInterpolation() : undefined,
        );
      } catch {
        newTrack = new track.constructor(track.name, newTimes, newValues);
      }
      newTracks.push(newTrack);
    }
  }

  const newDuration = endTime - startTime;
  const newName = `${clip.name || 'vrma_clip'}_trimmed_${startTime.toFixed(3)}-${endTime.toFixed(3)}`;
  return new THREE.AnimationClip(newName, newDuration, newTracks);
}
