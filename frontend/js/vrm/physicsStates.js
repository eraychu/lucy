/**
 * PhysicsStates — tutulma (grabbed), düşme (falling), iniş (landing) ve
 * pencere kenarı oturma (sitting) pozları.
 *
 * Tutulma pozu `HeldPhysics`'ten gelir: çoklu kemik sarkaç zinciri, tutma
 * bölgesine göre ağırlıklandırma ve 60 Hz hız/ivme girdisi. Ağırlık (`weight`)
 * ile mixer'ın üzerine yumuşakça karışır; T-pozuna sıçrama olmaz.
 *
 * İniş artık zamanlayıcı değil, DARBE ŞİDDETİNE bağlı sönümlü bir yaydır:
 * yere ne kadar hızlı çarparsa dizler o kadar bükülür ve yay geri toparlanır.
 */
import { HeldPhysics } from './heldPhysics.js';

const LAND_TIME = 0.7;
const LAND_OMEGA = 14.0;
const LAND_ZETA = 0.52;

// Yerde oturma/uzanma/uyku/trip + pencere kenarı oturma pozları: held fiziği
// kapalı kalır, poz klipten gelir; landing yayı bacakları ezmez.
const POSTURE_POSES = new Set(['sitting', 'ledge_sitting', 'lying_side', 'sleeping', 'sulking']);

/** @param {number} v @param {number} lo @param {number} hi @returns {number} */
function clamp01(v, lo, hi) {
  const x = Number(v);
  if (!Number.isFinite(x)) return lo;
  return x < lo ? lo : x > hi ? hi : x;
}

export class PhysicsStates {
  /** @param {any} vrm @param {Map<string, any>} nodes */
  constructor(vrm, nodes) {
    this.vrm = vrm;
    this.nodes = nodes || new Map();
    this.pose = 'standing';
    this._land = { x: 0, v: 0, w: LAND_OMEGA, z: LAND_ZETA };
    this._landTime = 0;
    this._impact = 0;
    this.held = new HeldPhysics();
    this.last = { weight: 0, applied: 0, held: this.held.getState(), landing: 0 };
  }

  /** @param {string} p @returns {string} */
  setPose(p) {
    const next = String(p || 'standing');
    this.pose = next;
    if (next === 'landing') {
      // Darbe şiddeti daha önce setLandingImpact ile geldiyse onu kullan.
      const impact = clamp01(this._impact > 0 ? this._impact : 0.55, 0.25, 1.2);
      this._land.x = -impact;
      this._land.v = 0;
      this._landTime = LAND_TIME;
      this.held.setMode('off');
      this.held.kick(-0.8);
    } else if (next === 'grabbed') {
      this._land.x = 0; this._land.v = 0; this._landTime = 0;
      this.held.setMode('held');
      this.held.kick(0.75);
    } else if (next === 'falling') {
      this._land.x = 0; this._land.v = 0; this._landTime = 0;
      this.held.setMode('falling');
      this.held.kick(-0.4);
    } else {
      this.held.setMode('off');
    }
    // Oturma/uzanma taban pozu: önceki iniş yayı kalıntısı bacak yazmasın.
    if (POSTURE_POSES.has(next)) {
      this._land.x = 0;
      this._land.v = 0;
      this._landTime = 0;
      this._impact = 0;
    }
    return next;
  }

  /** Tutma bölgesi (head/shoulder/chest/waist/legs) → sarkaç ağırlıkları. */
  /** @param {string} region */
  setGrabRegion(region) { return this.held.setGrabRegion(region); }

  /** Pencere düşme hızı (px/s). 0..1.2 aralığına normalize edilir. */
  /** @param {number} impact @returns {number} */
  setLandingImpact(impact) {
    this._impact = clamp01(Number(impact) / 5000, 0.25, 1.2);
    return this._impact;
  }

  /** İniş/zıplama sarsıntısı (kısa süreli çömelme). */
  kick(impact = 0.6) {
    this._impact = clamp01(Number(impact) / 5000, 0.25, 1.2);
    this._land.x = -this._impact;
    this._land.v = 0;
    this._landTime = LAND_TIME;
    this.held.kick(-1.0);
  }

  get isHeld() { return this.pose === 'grabbed' || this.pose === 'falling'; }

  get isPosture() { return POSTURE_POSES.has(this.pose); }

  /** Pencere hızı (px/s, +y yukarı) — taşınma salınımı için. */
  /** @param {number} vx @param {number} vy */
  setMotion(vx, vy) { this.held.setMotion(vx, vy); }

  getMotionState() { return this.held.getState(); }

  get accel() { return this.held.accel; }

  get energy() { return this.held.energy; }

  /** @param {string} name @param {[number,number,number]} target @param {number} w @returns {boolean} */
  _blend(name, target, w) {
    const nd = this.nodes.get(name);
    if (!nd || w <= 0.0005) return false;
    nd.rotation.x += (target[0] - nd.rotation.x) * w;
    nd.rotation.y += (target[1] - nd.rotation.y) * w;
    nd.rotation.z += (target[2] - nd.rotation.z) * w;
    return true;
  }

  /** İniş yayını kapalı-form adımla güncelle. @param {number} dt */
  _stepLand(dt) {
    const s = this._land;
    const x0 = s.x;
    const v0 = s.v;
    const w = s.w;
    const z = s.z;
    const e = Math.exp(-z * w * dt);
    const wd = w * Math.sqrt(1 - z * z);
    const c = Math.cos(wd * dt);
    const sn = Math.sin(wd * dt);
    const B = (v0 + z * w * x0) / wd;
    const C = (w * w * x0 + z * w * v0) / wd;
    s.x = e * (x0 * c + B * sn);
    s.v = e * (v0 * c - C * sn);
  }

  /** Kare sonunda (mixer + animManager'dan SONRA) kemiklere uygula. */
  /** @param {number} dt @returns {{weight:number,applied:number,held:any,landing:number}} */
  apply(dt) {
    this.held.update(dt);
    const hw = Math.min(1, Math.max(0, this.held.weight));
    let applied = 0;

    if (hw > 0.002) {
      for (const [name, r] of this.held.boneTargets()) {
        if (this._blend(name, r, hw)) applied++;
      }
    }

    // İniş yayı: dizler/omurga üzerinden squash + recovery. Taban duruş
    // oturma/uzanma ise yay tamamen kapalıdır (konuşurken ayağa kalkma yok).
    if (this._landTime > 0 && !POSTURE_POSES.has(this.pose)) {
      this._landTime = Math.max(0, this._landTime - dt);
      this._stepLand(dt);
      const crouch = Math.max(0, -this._land.x);
      if (crouch > 0.004) {
        // Uyluk açısı 0.58→0.44: çömelmede bacaklar eteği öne itmesin.
        this._blend('leftUpperLeg', [-0.44 * crouch, 0, 0], 1);
        this._blend('rightUpperLeg', [-0.44 * crouch, 0, 0], 1);
        this._blend('leftLowerLeg', [-0.92 * crouch, 0, 0], 1);
        this._blend('rightLowerLeg', [-0.92 * crouch, 0, 0], 1);
        this._blend('hips', [0.16 * crouch, 0, 0], 1);
        this._blend('spine', [0.20 * crouch, 0, 0], 1);
        this._blend('chest', [0.12 * crouch, 0, 0], 1);
        applied += 7;
      }
      if (this._landTime === 0 && Math.abs(this._land.x) < 0.004 && Math.abs(this._land.v) < 0.02) {
        this._land.x = 0; this._land.v = 0;
      }
    }

    this.last = {
      weight: +hw.toFixed(3),
      applied,
      held: this.held.getState(),
      landing: +Math.max(0, -this._land.x).toFixed(3),
    };
    return this.last;
  }
}