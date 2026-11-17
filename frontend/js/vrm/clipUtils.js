import * as THREE from 'three';

/**
 * Bir AnimationClip'ten kök hareketi (hips X/Z konumu) soyar.
 * Dikey hareketi (zıplama, çömelme) korumak için Y bırakılır.
 * Kaynak: Riko projesi client/animation/clipUtils.js
 */
export function stripRootMotionFromClip(clip, vrm) {
  const hipsNodeName = vrm.humanoid?.getNormalizedBoneNode('hips')?.name;
  if (!hipsNodeName) return clip;

  const newTracks = [];

  for (const track of clip.tracks) {
    if (track.name.includes(hipsNodeName) && track.name.includes('.position')) {
      const newValues = new Float32Array(track.values.length);
      const stride = track.getValueSize();

      for (let i = 0; i < track.values.length; i += stride) {
        newValues[i] = 0;                      // X - sıfırla
        newValues[i + 1] = track.values[i + 1]; // Y - koru
        newValues[i + 2] = 0;                   // Z - sıfırla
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
  return new THREE.AnimationClip(`${clip.name || 'clip'}_upper`, clip.duration, tracks);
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
