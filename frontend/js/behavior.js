// Lucy davranış yönetmeni: hareket (yürü/koş), dönüş, takla, zıplama, dans,
// oturma, selam, poke tepkileri ve fizik (göğüs sallanması). Motion motorunun
// (avatar_motion.js) ÜSTÜNE toplamsal çalışır; üst gövde/ifade Motion'da kalır.
import { clamp, damp, rand, bell } from './anim_util.js';

const LEGS = [
  'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes',
  'rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes',
];

const easeInOut = (p) => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);

// Aksiyon süreleri (sn). Infinity = "dur" gelene kadar döngü.
const DUR = {
  turn_around: 0.7, face_front: 0.7,
  run_away: 2.2, come_back: 2.2,
  walk: Infinity, run: Infinity, dance: Infinity,
  jump: 0.9, flip_forward: 1.0, flip_back: 1.0, cartwheel: 1.0,
  sit: 1.0, wave: 2.0, bow: 1.6, celebrate: 1.6, stop: 0.4,
};

export class Behavior {
  constructor({ rootGroup, nodes }) {
    this.root = rootGroup;
    this.nodes = nodes;
    this.base = { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0, s: 1 };
    this.cur = { ...this.base };
    this.tgt = { ...this.base };
    this.action = null;
    this.flipping = false;
    this.gait = { on: false, speed: 1.1, amp: 0, phase: 0 };
    this.jump = { y: 0 };
    this.chest = { v: 0, x: 0 };   // göğüs yay (verlet)
    this.blush = 0;
    this.pokeFx = null;
    this.pat = null;
    this.done = null;
    this.t = 0;
    // CLIP modu: .vrma taban klipleri varken prosedürel bacak/kök yazımı kapalı.
    this.clipMode = false;
  }

  /** Paket klipleri aktifken prosedürel gait/aksiyon bacaklarını kapat. */
  setClipMode(on) {
    this.clipMode = !!on;
    if (this.clipMode) {
      this.gait.on = false;
      this.gait.amp = 0;
      this.action = null;
      this.flipping = false;
      this.jump.y = 0;
      this.tgt = { ...this.base };
      this.cur = { ...this.base };
    }
  }

  // Backend'den gelen aksiyon komutu.
  trigger(id, params = {}) {
    if (!DUR[id]) return;
    if (this.clipMode) {
      // Aksiyonlar MovementController kliplerinden oynar; burada bacak yazma.
      if (id === 'stop') {
        this.gait.on = false;
        this.tgt = { ...this.base };
      }
      return;
    }
    this.action = { id, t: 0, dur: DUR[id], params };
    this.flipping = false;
    if (id === 'stop') {
      this.gait.on = false;
      this.tgt = { ...this.base };
    }
    if (id === 'sit') this.tgt.y = -0.32;
    if (id === 'face_front') this.tgt.ry = 0;
  }

  // Tıklama/poke tepkisi.
  poke(region) {
    const r = region || 'other';
    this.pokeFx = { region: r, t: 0, dur: 1.2 };
    const blush = (r === 'ear' || r === 'cheek' || r === 'chest') ? 0.78
      : (r === 'waist' || r === 'legs' || r === 'shoulder') ? 0.5 : 0.4;
    this.blush = Math.max(this.blush, blush);
  }

  /** Baş okşama: gözler kapanır (interaction/apply), yanaklar hafif kızarır. */
  headpat(strength = 1) {
    const s = Math.max(0.2, Math.min(1, Number(strength) || 1));
    this.pat = { t: 0, dur: 0.65, strength: s };
    this.blush = Math.max(this.blush, 0.32 * s);
  }

  consumeDone() {
    const d = this.done;
    this.done = null;
    return d;
  }

  _finish(a) {
    if (this.action !== a) return;
    this.action = null;
    this.flipping = false;
    this.done = { id: a.id };
    if (a.id === 'sit') this.tgt.y = 0;
  }

  _setGait(on, speed, amp) {
    this.gait.on = on;
    if (on) { this.gait.speed = speed; this.gait.amp = amp; }
  }

  _tuck(setBones, k) {
    setBones.set('leftUpperLeg', [-1.2 * k, 0, 0]);
    setBones.set('leftLowerLeg', [-1.6 * k, 0, 0]);
    setBones.set('rightUpperLeg', [-1.2 * k, 0, 0]);
    setBones.set('rightLowerLeg', [-1.6 * k, 0, 0]);
  }

  _jumpArc(a, p) {
    if (p < 0.2) this.jump.y = -0.05 * (p / 0.2);
    else if (p < 0.8) this.jump.y = 0.35 * Math.sin(((p - 0.2) / 0.6) * Math.PI);
    else this.jump.y = -0.05 * (1 - (p - 0.8) / 0.2);
  }

  _landImpulse() {
    this.chest.v += 2.6;   // inişte göğüs sallanması
  }

  _runAction(dt, setBones) {
    const a = this.action;
    if (!a) return;
    a.t += dt;
    const p = a.dur === Infinity ? 0 : clamp(a.t / a.dur, 0, 1);
    const e = easeInOut(p);
    switch (a.id) {
      case 'turn_around':
        this.tgt.ry = Math.PI * e;
        if (p >= 1) this._finish(a);
        break;
      case 'face_front':
        this.tgt.ry = Math.PI * (1 - e);
        if (p >= 1) this._finish(a);
        break;
      case 'run_away':
        if (a.t < 0.5) { this.tgt.ry = Math.PI * easeInOut(a.t / 0.5); }
        else {
          this.tgt.ry = Math.PI;
          this._setGait(true, 2.2, 1);
          const q = easeInOut((a.t - 0.5) / 1.7);
          this.tgt.x = -0.55 * q;
          this.tgt.s = 1 - 0.25 * q;
        }
        if (p >= 1) { this._setGait(false); this._finish(a); }
        break;
      case 'come_back':
        if (a.t < 0.5) { this.tgt.ry = Math.PI * (1 - easeInOut(a.t / 0.5)); }
        else {
          this.tgt.ry = 0;
          this._setGait(true, 2.2, 1);
          const q = easeInOut((a.t - 0.5) / 1.7);
          this.tgt.x = -0.55 * (1 - q);
          this.tgt.s = 0.75 + 0.25 * q;
        }
        if (p >= 1) { this._setGait(false); this._finish(a); }
        break;
      case 'walk':
        this._setGait(true, 1.1, 0.7);
        this.tgt.x = clamp(this.tgt.x + dt * 0.15, -0.5, 0.5);
        break;
      case 'run':
        this._setGait(true, 2.2, 1);
        this.tgt.x = clamp(this.tgt.x + dt * 0.35, -0.6, 0.6);
        break;
      case 'dance':
        this._setGait(true, 1.6, 0.5);
        this.tgt.ry = Math.sin(this.t * 3.0) * 0.18;
        break;
      case 'jump':
        this._jumpArc(a, p);
        if (p >= 1) { this.jump.y = 0; this._landImpulse(); this._finish(a); }
        break;
      case 'flip_forward':
        this.flipping = true;
        this._jumpArc(a, p);
        this.cur.rx = Math.PI * 2 * e;
        if (p > 0.3 && p < 0.7) this._tuck(setBones, 1);
        if (p >= 1) { this.cur.rx = 0; this.jump.y = 0; this._landImpulse(); this._finish(a); }
        break;
      case 'flip_back':
        this.flipping = true;
        this._jumpArc(a, p);
        this.cur.rx = -Math.PI * 2 * e;
        if (p > 0.3 && p < 0.7) this._tuck(setBones, 1);
        if (p >= 1) { this.cur.rx = 0; this.jump.y = 0; this._landImpulse(); this._finish(a); }
        break;
      case 'cartwheel':
        this.flipping = true;
        this._jumpArc(a, p);
        this.cur.rz = Math.PI * 2 * e;
        if (p >= 1) { this.cur.rz = 0; this.jump.y = 0; this._landImpulse(); this._finish(a); }
        break;
      case 'sit':
        this.tgt.y = -0.32 * e;
        setBones.set('leftUpperLeg', [-1.3 * e, 0, 0]);
        setBones.set('leftLowerLeg', [-1.5 * e, 0, 0]);
        setBones.set('rightUpperLeg', [-1.3 * e, 0, 0]);
        setBones.set('rightLowerLeg', [-1.5 * e, 0, 0]);
        if (p >= 1) this._finish(a);
        break;
      case 'wave': {
        const w = Math.sin(a.t * 9) * 0.35 * bell(clamp(a.t / a.dur, 0, 1));
        setBones.set('rightUpperArm', [-0.9, 0, -0.5]);
        setBones.set('rightLowerArm', [0, -2.3, 0]);
        setBones.set('rightHand', [0, w, 0]);
        if (p >= 1) this._finish(a);
        break;
      }
      case 'bow':
        setBones.set('spine', [0.35 * bell(p), 0, 0]);
        setBones.set('chest', [0.2 * bell(p), 0, 0]);
        if (p >= 1) this._finish(a);
        break;
      case 'celebrate':
        this._jumpArc(a, p);
        setBones.set('leftUpperArm', [-1.0 * bell(p), 0, 0.4 * bell(p)]);
        setBones.set('rightUpperArm', [-1.0 * bell(p), 0, -0.4 * bell(p)]);
        if (p >= 1) { this.jump.y = 0; this._landImpulse(); this._finish(a); }
        break;
      case 'stop':
        this.gait.on = false;
        if (p >= 1) this._finish(a);
        break;
      default:
        this._finish(a);
    }
  }

  _gait(dt, setBones) {
    // CLIP modunda alt vücut yalnız mixer'dan gelir.
    if (this.clipMode) return;
    // Bacak genliğini yumuşak aç/kapa.
    this.gait.amp = damp(this.gait.amp, this.gait.on ? 1 : 0, 6, dt);
    if (this.gait.amp < 0.01) {
      // Aktif bir aksiyon bacakları kontrol ediyorsa (otur/takla tuck) dokunma.
      if (!this.action) for (const b of LEGS) if (this.nodes.has(b)) setBones.set(b, [0, 0, 0]);
      return;
    }
    this.gait.phase += dt * this.gait.speed * Math.PI * 2;
    const p = this.gait.phase;
    const amp = this.gait.amp;
    const sL = Math.sin(p), sR = Math.sin(p + Math.PI);
    const set = (b, x) => { if (this.nodes.has(b)) setBones.set(b, [x, 0, 0]); };
    set('leftUpperLeg', sL * 0.45 * amp);
    set('leftLowerLeg', Math.max(0, -sL) * 0.7 * amp);
    set('leftFoot', Math.max(0, sL) * 0.25 * amp);
    set('rightUpperLeg', sR * 0.45 * amp);
    set('rightLowerLeg', Math.max(0, -sR) * 0.7 * amp);
    set('rightFoot', Math.max(0, sR) * 0.25 * amp);
  }

  _physics(dt, addBones) {
    const k = 60, c = 8;
    this.chest.v += (-k * this.chest.x - c * this.chest.v) * dt;
    this.chest.x += this.chest.v * dt;
    if (Math.abs(this.chest.x) > 0.0004) addBones.set('chest', [this.chest.x, 0, 0]);
  }

  _poke(dt, addBones) {
    if (!this.pokeFx) return;
    this.pokeFx.t += dt;
    const p = this.pokeFx.t / this.pokeFx.dur;
    if (p >= 1) { this.pokeFx = null; return; }
    const e = bell(p);
    const r = this.pokeFx.region;
    if (r === 'head') addBones.set('head', [0.12 * e, 0, 0.1 * e]);
    else if (r === 'ear') { addBones.set('head', [0.06 * e, 0.16 * e, 0.18 * e]); addBones.set('neck', [0, -0.08 * e, 0]); }
    else if (r === 'cheek') addBones.set('head', [0.05 * e, -0.12 * e, 0.12 * e]);
    else if (r === 'chest') { addBones.set('chest', [-0.08 * e, 0, 0]); addBones.set('head', [0.05 * e, 0, 0]); }
    else if (r === 'shoulder') { addBones.set('leftShoulder', [0, 0, 0.1 * e]); addBones.set('rightShoulder', [0, 0, -0.1 * e]); }
    else if (r === 'waist' || r === 'legs') { addBones.set('spine', [0.06 * e, 0, 0.08 * e]); addBones.set('head', [0.04 * e, 0.08 * e, 0]); }
    else addBones.set('head', [0, 0.1 * e, 0]);
  }

  _applyRoot(dt) {
    this.cur.x = damp(this.cur.x, this.tgt.x, 6, dt);
    this.cur.y = damp(this.cur.y, this.tgt.y, 8, dt);
    this.cur.z = damp(this.cur.z, this.tgt.z, 6, dt);
    this.cur.s = damp(this.cur.s, this.tgt.s, 6, dt);
    this.cur.ry = damp(this.cur.ry, this.tgt.ry, 8, dt);
    if (!this.flipping) {
      this.cur.rx = damp(this.cur.rx, 0, 10, dt);
      this.cur.rz = damp(this.cur.rz, 0, 10, dt);
    }
    if (this.root) {
      this.root.position.set(this.cur.x, this.cur.y + this.jump.y, this.cur.z);
      this.root.rotation.set(this.cur.rx, this.cur.ry, this.cur.rz);
      this.root.scale.setScalar(this.cur.s);
    }
  }

  update(input, dt) {
    this.t += dt;
    const setBones = new Map();
    const addBones = new Map();
    if (!this.clipMode) {
      this._runAction(dt, setBones);
      this._gait(dt, setBones);
      this._applyRoot(dt);
    }
    // Üst vücut mikro-FX'leri (göğüs yayı, poke, blush) her modda çalışır.
    this._physics(dt, addBones);
    this._poke(dt, addBones);
    if (this.pat) { this.pat.t += dt; if (this.pat.t > this.pat.dur) this.pat = null; }
    this.blush = damp(this.blush, 0, 0.8, dt);
    return { setBones, addBones, expr: { blush: this.blush } };
  }
}
