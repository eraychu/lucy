import * as THREE from 'three';
import { clamp, damp } from '../anim_util.js';
import { clientLog } from '../systemLog.js';

/**
 * GazeController — boştayken/dinlerken fare imlecini göz + baş ile takip eder.
 *
 * - `window.__setCursor(nx, ny, pressed, inside)` Python'dan 30 Hz gelir.
 * - Yakınlık: baş kemiğinin ekran NDC'si ile imleç arasındaki mesafe.
 * - Doğal gecikme: look hedefi λ≈4.5, karışım ağırlığı λ≈6 ile yumuşatılır.
 * - İmleç yüze çok yaklaşınca `shy` mikro-ifadesi: gözler kısılır, hafif blush.
 *
 * Kare başına yalnızca tek projeksiyon yapılır; raycast yok → 60 FPS güvenli.
 *
 * Gaze target (C5 T1): `window.__setGazeTarget(nx, ny | null)` from the shell (body/gaze.py owner), same
 * normalised space as the cursor. While set it is pinned (always fresh) and replaces the cursor for the gaze
 * only (interaction/anim keep the real cursor). The direction is geometric: the ray through the target's NDC
 * meets the desktop plane she stands in (z = head z); head + neck take the first ~20 deg, past that the body
 * yaws toward it while she stands (never while walking, sitting or held). Talking/listening blend the target
 * toward the camera (Eray). A soft head-pitch limiter caps chin-up in every upright state.
 */
// Anim head+neck yaw / pitch at |gaze| = 1, w = 1 (animationManager.update: 0.45 / 0.28 rad).
const HEAD_YAW = 0.45;
const HEAD_PITCH = 0.28;
const HEAD_SHARE = 0.8;                  // the head turns this much of its range before the body joins in
const BODY_YAW_MAX = 1.45;               // ~83 deg: up to profile, like the walking yaw
const PITCH_SOFT = 10 * Math.PI / 180;   // chin-up beyond this is compressed ...
const PITCH_MAX = 15 * Math.PI / 180;    // ... and never exceeds this (upright poses)
const PITCH_TGT_MAX = 20 * Math.PI / 180;    // looking up AT something may lift the chin a little more
const PITCH_TGT_SOFT = 16 * Math.PI / 180;   // knee start while a target is held
const PITCH_TGT_DOWN = 45 * Math.PI / 180;   // neck flexion toward a low target
const NECK_AIM_MAX = 0.7;                    // rad: neck correction cap per axis (on top of the anim's share)
const NO_PITCH_LIMIT = new Set(['grabbed', 'falling', 'lying_side', 'sleeping']);
const NO_BODY_YAW = new Set(['sitting', 'ledge_sitting', 'lying_side', 'sleeping', 'sulking', 'grabbed', 'falling',
  'landing', 'jumping', 'walking']);
// How much of the target survives per conversation state (the rest looks at the camera, i.e. Eray).
const TARGET_BLEND = { idle: 1, listening: 0.35, thinking: 0.7, speaking: 0.35, talking: 0.35 };

export class GazeController {
  constructor(vrm, nodes, anim, camera) {
    this.vrm = vrm;
    this.nodes = nodes;
    this.anim = anim;
    this.camera = camera;
    this.cursor = { x: 0, y: 0, inside: false, pressed: false, lastMove: 0 };
    this.look = { x: 0, y: 0 };
    this.weight = 0;
    this.proximity = 9;
    this.active = false;
    this.shy = 0;
    this._shyT = 0;
    this._wasShy = false;
    this._lastLog = 0;
    this._headPos = new THREE.Vector3();
    this._ndc = new THREE.Vector3();
    this.headNode = nodes.get('head') || null;
    this.neckNode = nodes.get('neck') || null;
    this.target = null;            // { x, y } normalised, or null = cursor follow
    this.targetYaw = 0;            // wanted head yaw relative to the body base (rad)
    this.targetPitch = 0;
    this.bodyYaw = 0;              // extra scene yaw toward the target (rad, damped)
    this._bodyYawApplied = 0;
    this._bodyCtx = null;
    this._ray = new THREE.Vector3();
    this._dir = new THREE.Vector3();
    this._q = new THREE.Quaternion();
    this._headSign = 0;
    this._pitchGate = 1;
    this._pitchCorr = 0;
    this._neckPrev = null;
    this.pitchHead = 0;
    this.pitchAim = 0;             // damped wanted head pitch toward the target (rad)
    this.yawAim = 0;               // damped wanted head yaw relative to the body base (rad)
    this.tgtW = 0;                 // damped 0..1 presence of the target (fades the pitch loop in/out)
  }

  /** avatar.js: () => ({ walking, posture, held }) so the body yaw never fights locomotion. */
  setBodyContext(fn) { this._bodyCtx = typeof fn === 'function' ? fn : null; }

  /** Shell gaze target in cursor-normalised space; null clears (cursor follow resumes). */
  setTarget(x, y) {
    if (x === null || x === undefined || !Number.isFinite(Number(x)) || !Number.isFinite(Number(y))) {
      if (this.target) clientLog('info', 'gaze', 'target off');
      this.target = null;
      return;
    }
    if (!this.target) clientLog('info', 'gaze', `target on (${Number(x).toFixed(2)},${Number(y).toFixed(2)})`);
    this.target = { x: clamp(Number(x), -8, 8), y: clamp(Number(y), -8, 8) };
  }

  setCursor(x, y, inside = true, pressed = false) {
    // Pencere dışı da gelir (|x|,|y| > 1): bakış ekranın her yerindeki imleci izler.
    const nx = Number.isFinite(Number(x)) ? clamp(Number(x), -8, 8) : 0;
    const ny = Number.isFinite(Number(y)) ? clamp(Number(y), -8, 8) : 0;
    // Tazelik GERÇEK harekete göre: Python 30 Hz aynı konumu gönderse de hareketsizlik sayılır.
    if (Math.abs(nx - this.cursor.x) > 0.004 || Math.abs(ny - this.cursor.y) > 0.004) {
      this.cursor.lastMove = performance.now();
    }
    this.cursor.x = nx;
    this.cursor.y = ny;
    this.cursor.inside = !!inside;
    this.cursor.pressed = !!pressed;
  }

  _ctx() {
    try { return (this._bodyCtx && this._bodyCtx()) || {}; } catch (e) { return {}; }
  }

  /** Wanted yaw (relative to the body base) / pitch (rad) toward the target on the desktop plane z = head z. */
  _aimTarget() {
    const cam = this.camera;
    this._ray.set(this.target.x, this.target.y, 0.5).unproject(cam).sub(cam.position).normalize();
    const rz = Math.abs(this._ray.z) > 1e-6 ? this._ray.z : 1e-6;
    const k = (this._headPos.z - cam.position.z) / rz;
    this._dir.copy(cam.position).addScaledVector(this._ray, k).sub(this._headPos);
    const len = this._dir.length();
    if (!(len > 1e-6)) return false;
    this._dir.multiplyScalar(1 / len);
    const base = (this.vrm && this.vrm.scene ? this.vrm.scene.rotation.y : 0) - this._bodyYawApplied;
    const yaw = Math.atan2(this._dir.x, this._dir.z) - base;
    this.targetYaw = Math.atan2(Math.sin(yaw), Math.cos(yaw));
    this.targetPitch = Math.asin(clamp(this._dir.y, -1, 1));
    return true;
  }

  /** anim.update'ten ÖNCE: hedefi ve ağırlığı hazırla. */
  preUpdate(dt, ctx = {}) {
    const state = ctx.state || 'idle';
    const held = !!ctx.held;
    // Boşta/dinlerken tam; düşünürken/konuşurken yarım ağırlık (göz teması), tutulurken yok.
    const stateW = held ? 0 : (state === 'idle' || state === 'listening') ? 1
      : (state === 'thinking' || state === 'speaking' || state === 'talking') ? 0.55 : 0.4;
    const hasTarget = !!this.target;
    const fresh = hasTarget || (performance.now() - this.cursor.lastMove) < 6000;
    const head = this.headNode || this.nodes.get('head');
    if (!head) return;

    // Başın ekran NDC'si (kamera matrisleri önceki kareden güncel).
    try {
      head.getWorldPosition(this._headPos);
      this._ndc.copy(this._headPos).project(this.camera);
      this.proximity = Math.hypot(this.cursor.x - this._ndc.x, this.cursor.y - this._ndc.y);
    } catch (e) { this.proximity = 9; }

    // Eskiden yalnız imleç PENCERE İÇİNDE ve başa yakınken (prox<1.15) bakıyordu.
    const want = stateW > 0 && fresh;
    this.weight = damp(this.weight, want ? stateW : 0, want ? 6 : 2.5, dt);
    this.active = this.weight > 0.05;

    // Yön: imlecin BAŞA göre konumu (pencere NDC birimi), yumuşak doygunluk (tanh).
    // Ekranın uzak köşesi ≈ tam dönüş; yüze yakın küçük hareketler ince ama görünür.
    let tx = Math.tanh((this.cursor.x - this._ndc.x) * 0.85);
    let ty = Math.tanh((this.cursor.y - this._ndc.y) * 0.85);
    let bodyTgt = 0;
    if (hasTarget && want && this._aimTarget()) {
      const blend = TARGET_BLEND[state] ?? 0.6;
      const yaw = this.targetYaw * blend;
      const bctx = this._ctx();
      const bodyOk = !held && !bctx.held && !bctx.walking && !NO_BODY_YAW.has(String(bctx.posture || 'standing'));
      const spare = Math.abs(yaw) - HEAD_SHARE * HEAD_YAW;
      if (bodyOk && spare > 0) bodyTgt = Math.sign(yaw) * Math.min(BODY_YAW_MAX, spare);
      // The head aims at what the body has not turned yet (the body lags, the head covers the gap).
      tx = clamp((yaw - this.bodyYaw) / HEAD_YAW, -1, 1);
      ty = clamp((this.targetPitch * blend) / HEAD_PITCH, -1, PITCH_SOFT / HEAD_PITCH);
    }
    // The body follows slower than the head; without a target (or walking) it eases back to the locomotion yaw.
    this.bodyYaw = damp(this.bodyYaw, bodyTgt, bodyTgt !== 0 ? 2.2 : 4, dt);
    if (bodyTgt === 0 && Math.abs(this.bodyYaw) < 1e-4) this.bodyYaw = 0;
    this.look.x = damp(this.look.x, want ? tx : 0, want ? 5 : 2, dt);
    this.look.y = damp(this.look.y, want ? ty : 0, want ? 5 : 2, dt);
    const aimOn = hasTarget && want;
    this.tgtW = damp(this.tgtW, aimOn ? 1 : 0, aimOn ? 4 : 3, dt);
    if (aimOn) {
      const blend = TARGET_BLEND[state] ?? 0.6;
      this.pitchAim = damp(this.pitchAim, clamp(this.targetPitch * blend, -PITCH_TGT_DOWN, PITCH_TGT_MAX), 5, dt);
      this.yawAim = damp(this.yawAim, this.targetYaw * blend, 5, dt);
    }

    // Yüze çok yakın (pencere içinde) → utanma / göz kısma mikro-ifadesi.
    const shyNow = want && !hasTarget && this.cursor.inside && this.proximity < 0.45;
    this._shyT = shyNow ? (this._shyT + dt) : Math.max(0, this._shyT - dt * 2.0);
    this.shy = damp(this.shy, this._shyT > 0.35 ? 1 : 0, 3.0, dt);

    if (this.anim && typeof this.anim.setGaze === 'function') {
      this.anim.setGaze(this.look.x, this.look.y, this.weight * (1 - this.shy * 0.15));
    }

    const now = performance.now();
    if (this.active && now - this._lastLog > 3000) {
      this._lastLog = now;
      clientLog('debug', 'gaze', `w=${this.weight.toFixed(2)} look=(${this.look.x.toFixed(2)},${this.look.y.toFixed(2)}) `
        + `cursor=(${this.cursor.x.toFixed(2)},${this.cursor.y.toFixed(2)}) inside=${this.cursor.inside}`
        + (hasTarget ? ` target=(${this.target.x.toFixed(2)},${this.target.y.toFixed(2)}) body=${this.bodyYaw.toFixed(2)}` : ''));
    }
    if (this.shy > 0.5 && !this._wasShy) {
      this._wasShy = true;
      clientLog('info', 'gaze', `shy micro-expression prox=${this.proximity.toFixed(2)}`);
    } else if (this.shy < 0.2 && this._wasShy) {
      this._wasShy = false;
    }
  }

  /** anim + physics SONRASI: body yaw toward the target, chin-up limiter, göz kısma / blush. */
  postUpdate(dt) {
    const ctx = this._ctx();
    this._applyBodyYaw();
    this._limitPitch(dt, ctx);
    this._applyShy();
  }

  _applyBodyYaw() {
    const sc = this.vrm && this.vrm.scene;
    if (!sc) return;
    // avatar.js rewrites scene.rotation.y = facing every frame before this, so the offset never accumulates.
    sc.rotation.y += this.bodyYaw;
    this._bodyYawApplied = this.bodyYaw;
  }

  /**
   * Head forward (world) of the normalised head bone from this frame's local rotations; false if unavailable.
   * The ancestor quaternions are multiplied by hand: updateWorldMatrix() mid-frame would hand fresh parent
   * matrices to the later layers (arm/skirt corrections) and change their result.
   */
  _headForward(head) {
    try {
      this._q.identity();
      for (let o = head; o; o = o.parent) this._q.premultiply(o.quaternion);
      if (!this._headSign) {
        this._dir.set(0, 0, 1).applyQuaternion(this._q);
        this._headSign = this._dir.z >= 0 ? 1 : -1;
      }
      this._dir.set(0, 0, this._headSign).applyQuaternion(this._q);
      return true;
    } catch (e) { return false; }
  }

  /**
   * Neck correction on top of the anim layers: brings the measured head direction onto the target aim
   * (weight-faded, closed loop, three passes) and softly caps chin-up in every upright pose. Includes the head
   * share applyGazeHead adds later this frame.
   */
  _limitPitch(dt, ctx) {
    const neck = this.neckNode;
    const head = this.headNode || this.nodes.get('head');
    if (!neck || !head) return;
    const r = neck.rotation;
    // If no layer rewrote the neck this frame, take our previous correction back off first.
    const prev = this._neckPrev;
    if (prev && Math.abs(r.x - prev.x) < 1e-6 && Math.abs(r.y - prev.y) < 1e-6 && Math.abs(r.z - prev.z) < 1e-6) {
      r.x -= prev.cx; r.y -= prev.cy;
    }
    this._neckPrev = null;
    const off = NO_PITCH_LIMIT.has(String(ctx.posture || 'standing')) || !!ctx.held;
    this._pitchGate = damp(this._pitchGate, off ? 0 : 1, 4, dt);
    if (this._pitchGate < 0.01) { this._pitchCorr = 0; return; }
    const g = this.anim && this.anim._gazeHeadBone;
    const kAim = this.tgtW * this.weight * this._pitchGate;
    const pmax = PITCH_MAX + (PITCH_TGT_MAX - PITCH_MAX) * this.tgtW;
    const psoft = PITCH_SOFT + (PITCH_TGT_SOFT - PITCH_SOFT) * this.tgtW;
    const sc = this.vrm && this.vrm.scene;
    const yawWant = (sc ? sc.rotation.y - this._bodyYawApplied : 0) + this.yawAim;
    let cx = 0, cy = 0;
    for (let pass = 0; pass < 3; pass++) {
      if (!this._headForward(head)) break;
      // rotation.x < 0 on a bone is chin up, + rotation.y turns toward +x.
      const p = Math.asin(clamp(this._dir.y, -1, 1)) - (g ? g.x : 0);
      const yaw = Math.atan2(this._dir.x, this._dir.z) + (g ? g.y : 0);
      if (pass === 0) this.pitchHead = p;
      let want = kAim > 0.001 ? p + (this.pitchAim - p) * kAim : p;
      if (want > psoft) {
        const span = pmax - psoft;
        want = psoft + span * Math.tanh((want - psoft) / span);
      }
      const dx = p - want;
      let dy = 0;
      if (kAim > 0.001) {
        const e = yawWant - yaw;
        dy = Math.atan2(Math.sin(e), Math.cos(e)) * kAim;
      }
      if (Math.abs(dx) < 1e-5 && Math.abs(dy) < 1e-5) break;
      const nx = clamp(cx + dx, -NECK_AIM_MAX, NECK_AIM_MAX) - cx;
      const ny = clamp(cy + dy, -NECK_AIM_MAX, NECK_AIM_MAX) - cy;
      r.x += nx; r.y += ny; cx += nx; cy += ny;
    }
    this._pitchCorr = cx;
    if (Math.abs(cx) > 1e-5 || Math.abs(cy) > 1e-5) this._neckPrev = { x: r.x, y: r.y, z: r.z, cx, cy };
  }

  _applyShy() {
    if (!this.vrm || !this.vrm.expressionManager || this.shy < 0.01) return;
    const em = this.vrm.expressionManager;
    try {
      const cur = (k) => {
        try { return Number(em.getValue(k)) || 0; } catch (e) { return 0; }
      };
      em.setValue('blink', Math.max(cur('blink'), 0.58 * this.shy));
      em.setValue('blush', Math.max(cur('blush'), 0.38 * this.shy));
      em.setValue('happy', Math.max(cur('happy'), 0.16 * this.shy));
      em.setValue('relaxed', Math.max(cur('relaxed'), 0.12 * this.shy));
    } catch (e) { /* ifade yoksa yoksay */ }
  }

  getState() {
    return {
      active: this.active,
      weight: +this.weight.toFixed(3),
      proximity: +this.proximity.toFixed(3),
      shy: +this.shy.toFixed(3),
      look: { x: +this.look.x.toFixed(3), y: +this.look.y.toFixed(3) },
      cursor: { x: +this.cursor.x.toFixed(3), y: +this.cursor.y.toFixed(3), inside: this.cursor.inside },
      target: this.target ? { x: +this.target.x.toFixed(3), y: +this.target.y.toFixed(3) } : null,
      targetYawDeg: +(this.targetYaw * 180 / Math.PI).toFixed(1),
      targetPitchDeg: +(this.targetPitch * 180 / Math.PI).toFixed(1),
      bodyYawDeg: +(this.bodyYaw * 180 / Math.PI).toFixed(1),
      pitchDeg: +(this.pitchHead * 180 / Math.PI).toFixed(1),
      pitchCorrDeg: +(this._pitchCorr * 180 / Math.PI).toFixed(2),
    };
  }
}
