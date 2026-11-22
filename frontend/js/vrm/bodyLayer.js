/**
 * BodyLayer (C5 A3 + A1) - additive post-mixer body layer: breathing, a small asymmetric weight sway and arm
 * clearance from the flared skirt.
 *
 * Runs after the mixer / behavior layers and before physics. Rate and depth are physiological: they follow
 * `beden_durum` {fatigue, effort} from the backend (core/mind/motion.py). Effort pulses add exertion that
 * relaxes back exponentially; fatigue lifts the baseline a little. No timers or quotas decide anything here.
 *
 * Arm clearance (A1): the skirt's spring chains (hip-rooted bones named *skirt*) describe a bell around the hips
 * axis. Its radius at a given height / azimuth is interpolated from the chains as they hang this frame. When a
 * forearm, wrist or hand point is inside that bell, the upper arm rotates about the shoulder (mostly abduction,
 * the minimal rotation that moves the point radially out) and the wrist bends the fingers onto the cloth. Pure
 * geometry: nothing fires unless a hand is actually at the skirt; a skirt that does not hang (flying) or a lap
 * (thighs lifted: sitting) switches it off.
 */
import * as THREE from 'three';
import { damp } from '../anim_util.js';

const REST_HZ = 0.27;          // resting rate (~16 breaths/min)
const EXERT_TAU = 7.0;         // s, exertion relaxes with this time constant
const EFFORT_GAIN = 5.0;       // backend effort pulse -> exertion
// Per-bone breath rotation (rad, x pitch = chest rising) at rest depth; shoulders lift via z.
const CHEST = [['spine', 0.008], ['chest', 0.026], ['upperChest', 0.026]];
const SHOULDER = 0.014;
const SWAY_HZ = 0.07;          // slow weight transfer; incommensurate with the breath so it never locks in
const SWAY_HIPS = 0.012;       // rad
const SWAY_SPINE = 0.008;      // counter-lean up the spine

// --- Arm clearance (geometry, metres / radians) ---
const SKIRT_RE = /skirt|etek/i;
const HIP_ROOT_RE = /hips|upperleg/i;   // the bell hangs from hips + thighs; lower-leg coat tails are not part of it
const CLOTH_R = 0.022;         // skirt bone hit radius (spring joint hitRadius) = cloth thickness proxy
const MARGIN_SOFT = 0.012;     // target clearance of the smoothed correction (keeps the residual solve idle)
const MARGIN_HARD = 0.003;     // residual: never inside, even while the smoothed correction lags
const HANG_LO = 0.55;          // chain drop / length: below = not hanging (sitting, flying) -> no bell
const HANG_HI = 0.8;
const THIGH_LO = 0.5;          // thigh drop / length: a lifted thigh (sitting) makes a lap, not a bell
const THIGH_HI = 0.75;
const ARM_STEP = 0.35;         // max upper-arm rotation per solver step
const ARM_MAX = 0.9;           // total upper-arm correction cap
const HAND_MAX = 0.7;          // wrist bend cap (fingers onto the cloth)
const RISE_K = 28;             // correction grows quickly (contact) ...
const RELEASE_K = 5;           // ... and relaxes back slowly (the arm rests, then follows the clip again)
const HELD_OFF_K = 20;         // held: the held pose owns the arms (physicsStates blends on top) -> hand over fast
const HELD_ON_K = 6;
// Sample points: [from, to, t, radius]. Upper-arm stage: forearm + wrist; hand stage: palm + finger.
const ARM_PTS = [['LowerArm', 'Hand', 0.4, 0.035], ['LowerArm', 'Hand', 0.7, 0.035], ['Hand', 'Hand', 0, 0.045]];
const HAND_PTS = [['Hand', 'MiddleProximal', 0.6, 0.035], ['MiddleDistal', 'MiddleDistal', 0, 0.015]];

const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const angWrap = (a) => { while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; };

export class BodyLayer {
  constructor(nodes) {
    this.nodes = nodes;
    this.fatigue = 0;
    this.exert = 0;
    this.rate = REST_HZ;
    this.depth = 1;
    this.phase = 0;
    this.swayPhase = 1.3;
    this.weight = 1;           // fades out while held / posture-driven
    this.armW = 1;             // arm clearance weight (hands the arms to the held pose quickly)
    this._st = new Map();
    this._frame = 0;
    this._q = new THREE.Quaternion();
    this._e = new THREE.Euler();
    // Arm clearance state.
    this._chains = null;       // [[Object3D...]] hip-rooted skirt chains, found lazily
    this._bell = [];           // per frame: [{phi, pts: [[h, rho]...]}] sorted by phi
    this._hang = 0;            // 0..1 how much the skirt hangs as a bell
    this._corr = { left: new THREE.Vector3(), right: new THREE.Vector3() };   // hips-local rotation vectors
    this._need = { left: 0, right: 0 };    // rad the clip pose needed this frame (0 = hand clear of the skirt)
    this._O = new THREE.Vector3(); this._U = new THREE.Vector3(); this._X = new THREE.Vector3(); this._Z = new THREE.Vector3();
    this._hq = new THREE.Quaternion();
    this._v = new THREE.Vector3(); this._w = new THREE.Vector3(); this._a = new THREE.Vector3(); this._r = new THREE.Vector3();
    this._qa = new THREE.Quaternion(); this._qb = new THREE.Quaternion(); this._qc = new THREE.Quaternion();
    this._acc = new THREE.Quaternion();
    this._hit = { d: 0, u: new THREE.Vector3() };
    this._sq = new THREE.Vector3(); this._bu = new THREE.Vector3(); this._bq = new THREE.Vector3();
    this._q0 = new THREE.Quaternion();
  }

  /** Backend `beden_durum`: fatigue 0..1 (level), effort = one exertion pulse in fatigue units. */
  setDurum(d) {
    if (!d) return;
    const f = Number(d.fatigue);
    if (Number.isFinite(f)) this.fatigue = Math.max(0, Math.min(1, f));
    const e = Number(d.effort);
    if (Number.isFinite(e) && e > 0) this.exert = Math.min(1, this.exert + e * EFFORT_GAIN);
  }

  getState() {
    return { fatigue: this.fatigue, exert: this.exert, rate: this.rate, depth: this.depth, phase: this.phase,
             skirtChains: this._chains ? this._chains.length : 0, skirtHang: this._hang,
             armCorr: { left: this._corr.left.length(), right: this._corr.right.length() },
             armNeed: { ...this._need } };
  }

  /** Start of this layer's work on a bone this frame: undo last frame's delta if the mixer left the bone alone. */
  _touch(name) {
    const n = this.nodes.get(name);
    if (!n) return null;
    let st = this._st.get(name);
    if (!st) { st = { before: new THREE.Quaternion(), after: new THREE.Quaternion(), on: false, frame: -1 }; this._st.set(name, st); }
    if (st.frame !== this._frame) {
      if (st.on && n.quaternion.equals(st.after)) n.quaternion.copy(st.before);
      st.before.copy(n.quaternion);
      st.frame = this._frame;
    }
    return n;
  }

  _commit(name) {
    const n = this.nodes.get(name), st = this._st.get(name);
    if (n && st) { st.after.copy(n.quaternion); st.on = true; }
  }

  _add(name, x, y, z) {
    const n = this._touch(name);
    if (!n) return;
    this._q.setFromEuler(this._e.set(x, y, z));
    n.quaternion.multiply(this._q);
    this._commit(name);
  }

  /** Layer off (held): take our last deltas back out of bones the mixer did not rewrite. */
  _releaseAll() {
    for (const [name, st] of this._st) {
      const n = this.nodes.get(name);
      if (n && st.on && n.quaternion.equals(st.after)) n.quaternion.copy(st.before);
      st.on = false;
    }
    this._corr.left.set(0, 0, 0); this._corr.right.set(0, 0, 0);
  }

  update(dt, ctx = {}) {
    if (!(dt > 0)) return;
    this._frame++;
    this.exert *= Math.exp(-dt / EXERT_TAU);
    const rateT = REST_HZ + 0.32 * this.exert + 0.06 * this.fatigue;
    const depthT = 1 + 1.1 * this.exert + 0.3 * this.fatigue;
    this.rate = damp(this.rate, rateT, 1.2, dt);
    this.depth = damp(this.depth, depthT, 1.2, dt);
    this.weight = damp(this.weight, ctx.held ? 0 : 1, 5, dt);
    this.armW = damp(this.armW, ctx.held ? 0 : 1, ctx.held ? HELD_OFF_K : HELD_ON_K, dt);
    this.phase = (this.phase + 2 * Math.PI * this.rate * dt) % (2 * Math.PI);
    this.swayPhase = (this.swayPhase + 2 * Math.PI * SWAY_HZ * dt) % (2 * Math.PI);
    if (this.weight < 0.01) { this._releaseAll(); return; }

    // Slightly asymmetric wave: quicker inhale, longer exhale.
    const p = this.phase;
    const b = (Math.sin(p) + 0.16 * Math.sin(2 * p - 0.7)) * this.depth * this.weight;
    for (const [name, amp] of CHEST) this._add(name, amp * b, 0, 0);
    for (const [name, sg] of [['leftShoulder', 1], ['rightShoulder', -1]]) this._add(name, 0, 0, sg * SHOULDER * b);

    // Weight transfer: hips roll one way, the spine leans back; the second harmonic makes it uneven.
    const s = (Math.sin(this.swayPhase) + 0.35 * Math.sin(2.7 * this.swayPhase + 0.9)) * this.weight;
    this._add('hips', 0, 0, SWAY_HIPS * s);
    this._add('spine', 0, 0, -SWAY_SPINE * s);

    this._armsClear(dt);
  }

  // ---------------------------------------------------------------- arm clearance

  _findChains() {
    this._chains = [];
    const hips = this.nodes.get('hips');
    const root = hips && hips.parent && hips.parent.parent;   // normalized rig -> vrm.scene
    if (!root) return;
    const seen = new Set();
    root.traverse((o) => {
      const par = o.parent;
      if (!o.name || !SKIRT_RE.test(o.name) || !par || SKIRT_RE.test(par.name || '') || !HIP_ROOT_RE.test(par.name || '')) return;
      const key = o.name.replace(/_\d+$/, '');   // the model repeats each chain per cloth layer
      if (seen.has(key)) return;
      seen.add(key);
      const chain = [];
      for (let n = o; n; n = n.children.find((c) => SKIRT_RE.test(c.name || ''))) chain.push(n);
      if (chain.length >= 3) this._chains.push(chain);
    });
  }

  /** Bell of the skirt in the current hips frame (chain positions are last frame's, ~1 frame lag). */
  _sampleBell() {
    const hips = this.nodes.get('hips');
    hips.updateWorldMatrix(true, false);
    hips.matrixWorld.decompose(this._O, this._hq, this._v);
    this._U.set(0, 1, 0).applyQuaternion(this._hq);
    this._X.set(1, 0, 0).applyQuaternion(this._hq);
    this._Z.set(0, 0, 1).applyQuaternion(this._hq);
    const bell = [];
    let hang = 1;
    for (const chain of this._chains) {
      const pts = [];
      let len = 0, prev = null, mx = 0, mz = 0;
      for (const n of chain) {
        const w = this._w.setFromMatrixPosition(n.matrixWorld).sub(this._O);
        const h = w.dot(this._U), x = w.dot(this._X), z = w.dot(this._Z);
        if (prev) len += Math.hypot(h - prev[0], x - prev[1], z - prev[2]);
        prev = [h, x, z];
        pts.push([h, Math.hypot(x, z)]);
        mx += x; mz += z;
      }
      const drop = pts[0][0] - pts[pts.length - 1][0];
      hang = Math.min(hang, len > 1e-4 ? smooth(HANG_LO, HANG_HI, drop / len) : 0);
      bell.push({ phi: Math.atan2(mx, mz), pts });
    }
    // Hands on a lap rest on the cloth by design: with a thigh lifted toward horizontal the bell model ends.
    for (const side of ['left', 'right']) {
      const ul = this.nodes.get(side + 'UpperLeg'), ll = this.nodes.get(side + 'LowerLeg');
      if (!ul || !ll) continue;
      ll.updateWorldMatrix(true, false);
      const t = this._w.setFromMatrixPosition(ll.matrixWorld).sub(this._v.setFromMatrixPosition(ul.matrixWorld));
      const len = t.length();
      hang = Math.min(hang, len > 1e-4 ? smooth(THIGH_LO, THIGH_HI, -t.dot(this._U) / len) : 1);
    }
    bell.sort((a, b) => a.phi - b.phi);
    this._bell = bell;
    this._hang = hang;
  }

  /** Bell radius of one chain at height h, and how far h lies beyond the chain's ends (0 = within). */
  static _chainAt(pts, h) {
    const top = pts[0], bot = pts[pts.length - 1];
    if (h >= top[0]) return [top[1], h - top[0]];
    if (h <= bot[0]) return [bot[1], bot[0] - h];
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      if (h <= a[0] && h >= b[0]) {
        const dh = a[0] - b[0];
        return [dh > 1e-5 ? a[1] + (b[1] - a[1]) * (a[0] - h) / dh : Math.max(a[1], b[1]), 0];
      }
    }
    return [bot[1], 0];
  }

  /** Penetration (m, > 0 = inside) of a sphere (world centre q, radius r) into the bell; push dir in this._hit.u. */
  _pen(q, r, margin) {
    const v = this._v.copy(q).sub(this._O);
    const h = v.dot(this._U), x = v.dot(this._X), z = v.dot(this._Z);
    const rho = Math.hypot(x, z), phi = Math.atan2(x, z);
    const bell = this._bell, n = bell.length;
    let i = n - 1;
    for (let k = 0; k < n; k++) if (bell[k].phi <= phi) i = k;
    const A = bell[i], B = bell[(i + 1) % n];
    let span = angWrap(B.phi - A.phi);
    if (span <= 1e-6) span += 2 * Math.PI;     // wrap-around pair, or a single chain
    let da = angWrap(phi - A.phi);
    if (da < 0) da += 2 * Math.PI;
    const t = Math.max(0, Math.min(1, da / span));
    const [ra, ea] = BodyLayer._chainAt(A.pts, h), [rb, eb] = BodyLayer._chainAt(B.pts, h);
    const R = ra + (rb - ra) * t, ext = ea + (eb - ea) * t;
    // Beyond the waist ring / hem the cloth ends: only the ring's own thickness counts (sphere cap), fading out
    // where the cap closes so the constraint never switches off with a jump.
    const rr = r + CLOTH_R + margin;
    const cap = ext < rr ? Math.sqrt(rr * rr - ext * ext) : 0;
    const w = (1 - smooth(0.7 * rr, rr, ext)) * this._hang;
    this._hit.d = w * (R + cap - rho);
    if (rho > 1e-5) this._hit.u.copy(this._X).multiplyScalar(x / rho).addScaledVector(this._Z, z / rho);
    else this._hit.u.copy(this._X);
    return this._hit.d;
  }

  _point(side, spec, out) {
    const a = this.nodes.get(side + spec[0]), b = this.nodes.get(side + spec[1]);
    if (!a || !b) return null;
    out.setFromMatrixPosition(a.matrixWorld);
    if (spec[2] > 0) out.lerp(this._r.setFromMatrixPosition(b.matrixWorld), spec[2]);
    return out;
  }

  /** Rotate `pivot` (world axis/angle) so the deepest sample point moves out of the bell; returns the total. */
  _solve(side, pivotName, specs, margin, cap, acc, gain = 1) {
    const pivot = this.nodes.get(side + pivotName);
    const q = this._sq, bu = this._bu, bq = this._bq;
    let total = 0;
    for (let it = 0; it < 3 && total < cap; it++) {
      pivot.updateWorldMatrix(true, true);
      let best = 0;
      for (const sp of specs) {
        if (!this._point(side, sp, q)) continue;
        const d = this._pen(q, sp[3], margin);
        if (d > best) { best = d; bu.copy(this._hit.u); bq.copy(q); }
      }
      if (!(best > 1e-4)) break;
      const pv = this._w.setFromMatrixPosition(pivot.matrixWorld);
      const r = bq.sub(pv);
      const axis = this._a.crossVectors(r, bu);
      const lever = axis.length();
      if (lever < 1e-3) break;
      const ang = Math.min(best / lever, ARM_STEP, cap - total) * gain;
      if (!(ang > 1e-5)) break;
      axis.multiplyScalar(1 / lever);
      this._rotWorld(pivot, axis, ang);
      if (acc) acc.premultiply(this._qa.setFromAxisAngle(axis, ang));
      total += ang;
    }
    return total;
  }

  /** node.local <- (Qparent^-1 * R(axis, ang) * Qparent) * node.local */
  _rotWorld(node, axis, ang) {
    node.parent.getWorldQuaternion(this._qb);
    this._qc.setFromAxisAngle(axis, ang);
    const qp = this._qb, inv = this._qa.copy(qp).invert();
    node.quaternion.premultiply(inv.multiply(this._qc).multiply(qp));
  }

  _armsClear(dt) {
    if (!this._chains) this._findChains();
    if (!this._chains.length || !this.nodes.get('hips')) return;
    this._sampleBell();
    const k = this.armW;   // the skirt's hang already weights every penetration (_pen)
    for (const side of ['left', 'right']) {
      const ua = this._touch(side + 'UpperArm'), hd = this._touch(side + 'Hand');
      if (!ua || !hd || !this.nodes.get(side + 'LowerArm')) continue;
      const c = this._corr[side];
      if (k < 0.01) { c.set(0, 0, 0); this._need[side] = 0; this._commit(side + 'UpperArm'); this._commit(side + 'Hand'); continue; }
      // 1) Exact target from the clip pose: hips-local rotation vector of the upper-arm fix.
      const q0 = this._q0.copy(ua.quaternion);
      this._acc.identity();
      this._solve(side, 'UpperArm', ARM_PTS, MARGIN_SOFT, ARM_MAX, this._acc);
      ua.quaternion.copy(q0);
      const loc = this._qc.copy(this._hq).invert().multiply(this._acc).multiply(this._hq);
      if (loc.w < 0) loc.set(-loc.x, -loc.y, -loc.z, -loc.w);
      const sh = Math.sqrt(Math.max(0, 1 - loc.w * loc.w));
      const angT = 2 * Math.acos(Math.min(1, loc.w));
      const tgt = this._r.set(loc.x, loc.y, loc.z).multiplyScalar(sh > 1e-6 ? angT / sh : 0);
      this._need[side] = tgt.length();
      // 2) Smoothed correction: quick to meet the skirt, slow to let go.
      const kk = 1 - Math.exp(-(tgt.length() > c.length() ? RISE_K : RELEASE_K) * dt);
      c.addScaledVector(tgt.sub(c), kk);
      const ang = c.length() * k;
      if (ang > 1e-5) this._rotWorld(ua, this._a.copy(c).normalize().applyQuaternion(this._hq), ang);
      // 3) Residual (lag / partial weight): never inside; 4) the wrist lays the fingers on the cloth.
      this._solve(side, 'UpperArm', ARM_PTS, MARGIN_HARD, ARM_MAX, null, k);
      this._solve(side, 'Hand', HAND_PTS, MARGIN_HARD, HAND_MAX, null, k);
      this._commit(side + 'UpperArm');
      this._commit(side + 'Hand');
    }
  }
}
