/**
 * SpringColliders — etek/bacak clipping'ini önleyen RUNTIME SpringBone küreleri.
 *
 * Modelde collider tanımlı olmasa bile çalışma anında sol/sağ üst bacak
 * kemiklerine görünmez küresel collider'lar ekler ve etek joint'lerine bağlar.
 * Böylece yürürken, rüzgarda veya havada sallanırken etek bacakların içinden
 * geçmez.
 *
 * three-vrm API'si (vendor sürümünde doğrulandı):
 *   VRMSpringBoneColliderShapeSphere({ offset, radius, inside })
 *   VRMSpringBoneCollider(shape)  → Object3D, kemiğe child olarak eklenir
 *   joint.colliderGroups.push({ name, colliders: [...] })
 *   manager._isSortedJointsDirty = true → bağımlılık sırası yeniden kurulur
 */
import * as THREE from 'three';
import { VRMSpringBoneCollider, VRMSpringBoneColliderShapeSphere } from '@pixiv/three-vrm';
import { clientLog } from '../systemLog.js';

const SKIRT_RE = /skirt|etek/i;
const LEG_OFFSETS = [0.045, 0.125, 0.205];   // kemik boyunca (m) — üst bacak
// Yarıçap: etek joint'lerini öne iten fazla hacmi kaldır (0.050→0.042).
// Bacak collider'ları yalnız clipping'i önlemeli, eteği dışa savurmamalı.
const LEG_RADII = [0.042, 0.046, 0.042];
// Collider'ları hafifçe ARKAYA (-Z) kaydır: çömelmede bacaklar bükülünce
// eteği öne (+Z, kameraya) itmesinler; etek arkaya/aşağı doğal dökülsün.
const LEG_Z_OFFSET = -0.015;

export class SpringColliders {
  constructor(vrm) {
    this.vrm = vrm;
    this.groups = [];
    this.count = 0;
    this.skirtJoints = 0;
    this.installed = false;
    this.warned = false;
  }

  _rawBone(name) {
    try {
      const h = this.vrm && this.vrm.humanoid;
      const raw = h && typeof h.getRawBoneNode === 'function' ? h.getRawBoneNode(name) : null;
      if (raw) return raw;
    } catch (e) { /* yoksay */ }
    let found = null;
    try {
      this.vrm.scene.traverse((o) => {
        if (found || !o || !o.name) return;
        const n = o.name.toLowerCase();
        if (n.endsWith(name.toLowerCase()) || n === name.toLowerCase()) found = o;
      });
    } catch (e) { /* yoksay */ }
    return found;
  }

  /** Bir kez kur; tekrar çağrılırsa mevcut özeti döner. */
  install() {
    if (this.installed) return this.getState();
    const mgr = this.vrm && this.vrm.springBoneManager;
    if (!mgr || !mgr.joints) {
      if (!this.warned) {
        this.warned = true;
        clientLog('warning', 'collider', 'springBoneManager yok — runtime collider kurulamadı');
      }
      return this.getState();
    }
    let all = [];
    try {
      all = (typeof mgr.joints[Symbol.iterator] === 'function') ? [...mgr.joints] : Object.values(mgr.joints);
    } catch (e) { all = []; }
    const skirt = all.filter((j) => SKIRT_RE.test((j && j.bone && j.bone.name) || ''));
    this.skirtJoints = skirt.length;
    if (!skirt.length) {
      if (!this.warned) {
        this.warned = true;
        clientLog('warning', 'collider', 'etek joint bulunamadı — runtime collider atlandı');
      }
      return this.getState();
    }

    for (const side of ['left', 'right']) {
      const bone = this._rawBone(`${side}UpperLeg`);
      if (!bone) {
        clientLog('warning', 'collider', `${side}UpperLeg kemiği bulunamadı`);
        continue;
      }
      // Tekrar kurulumda çift ekleme olmasın.
      const existing = bone.children.filter((c) => c && c.userData && c.userData.lucyLegCollider);
      if (existing.length) {
        const group = existing[0].userData.lucyGroup;
        if (group) this.groups.push(group);
        this.count += existing.length;
        continue;
      }
      const colliders = [];
      for (let i = 0; i < LEG_OFFSETS.length; i++) {
        const shape = new VRMSpringBoneColliderShapeSphere({
          offset: new THREE.Vector3(0, LEG_OFFSETS[i], LEG_Z_OFFSET),
          radius: LEG_RADII[i],
          inside: false,
        });
        const col = new VRMSpringBoneCollider(shape);
        col.name = `lucy-${side}-leg-collar-${i}`;
        col.userData.lucyLegCollider = true;
        bone.add(col);
        colliders.push(col);
      }
      const group = { name: `lucy-${side}-leg`, colliders };
      for (const c of colliders) c.userData.lucyGroup = group;
      this.groups.push(group);
      this.count += colliders.length;
    }

    // Etek joint'lerine collider grubunu bağla.
    if (this.groups.length) {
      for (const joint of skirt) {
        if (!Array.isArray(joint.colliderGroups)) joint.colliderGroups = [];
        for (const g of this.groups) {
          if (!joint.colliderGroups.includes(g)) joint.colliderGroups.push(g);
        }
      }
      try { mgr._isSortedJointsDirty = true; } catch (e) { /* private alan yoksa yoksay */ }
      try { this.vrm.scene.updateMatrixWorld(true); } catch (e) { /* yoksay */ }
    }

    this.installed = true;
    clientLog('info', 'collider',
      `runtime collider: ${this.groups.length} grup / ${this.count} küre ` +
      `→ ${this.skirtJoints} etek joint (${this.groups.map((g) => g.name).join(', ')})`);
    return this.getState();
  }

  getState() {
    return {
      installed: this.installed,
      groups: this.groups.length,
      count: this.count,
      skirtJoints: this.skirtJoints,
      names: this.groups.map((g) => g.name),
    };
  }
}