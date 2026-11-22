/**
 * BodyLayer (C5 A3) - additive post-mixer body layer: breathing + a small asymmetric weight sway.
 *
 * Runs after the mixer / behavior layers and before physics. Rate and depth are physiological: they follow
 * `beden_durum` {fatigue, effort} from the backend (core/mind/motion.py). Effort pulses add exertion that
 * relaxes back exponentially; fatigue lifts the baseline a little. No timers or quotas decide anything here.
 * A1 (arms vs skirt) will extend this file.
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
    this._st = new Map();
    this._q = new THREE.Quaternion();
    this._e = new THREE.Euler();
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
    return { fatigue: this.fatigue, exert: this.exert, rate: this.rate, depth: this.depth, phase: this.phase };
  }

  _add(name, x, y, z) {
    const n = this.nodes.get(name);
    if (!n) return;
    let st = this._st.get(name);
    if (!st) { st = { before: new THREE.Quaternion(), after: new THREE.Quaternion(), on: false }; this._st.set(name, st); }
    // If the mixer did not rewrite the bone this frame, undo our previous delta first (no accumulation).
    if (st.on && n.quaternion.equals(st.after)) n.quaternion.copy(st.before);
    st.before.copy(n.quaternion);
    this._q.setFromEuler(this._e.set(x, y, z));
    n.quaternion.multiply(this._q);
    st.after.copy(n.quaternion);
    st.on = true;
  }

  update(dt, ctx = {}) {
    if (!(dt > 0)) return;
    this.exert *= Math.exp(-dt / EXERT_TAU);
    const rateT = REST_HZ + 0.32 * this.exert + 0.06 * this.fatigue;
    const depthT = 1 + 1.1 * this.exert + 0.3 * this.fatigue;
    this.rate = damp(this.rate, rateT, 1.2, dt);
    this.depth = damp(this.depth, depthT, 1.2, dt);
    this.weight = damp(this.weight, ctx.held ? 0 : 1, 5, dt);
    this.phase = (this.phase + 2 * Math.PI * this.rate * dt) % (2 * Math.PI);
    this.swayPhase = (this.swayPhase + 2 * Math.PI * SWAY_HZ * dt) % (2 * Math.PI);
    if (this.weight < 0.01) return;

    // Slightly asymmetric wave: quicker inhale, longer exhale.
    const p = this.phase;
    const b = (Math.sin(p) + 0.16 * Math.sin(2 * p - 0.7)) * this.depth * this.weight;
    for (const [name, amp] of CHEST) this._add(name, amp * b, 0, 0);
    for (const [name, sg] of [['leftShoulder', 1], ['rightShoulder', -1]]) this._add(name, 0, 0, sg * SHOULDER * b);

    // Weight transfer: hips roll one way, the spine leans back; the second harmonic makes it uneven.
    const s = (Math.sin(this.swayPhase) + 0.35 * Math.sin(2.7 * this.swayPhase + 0.9)) * this.weight;
    this._add('hips', 0, 0, SWAY_HIPS * s);
    this._add('spine', 0, 0, -SWAY_SPINE * s);
  }
}
