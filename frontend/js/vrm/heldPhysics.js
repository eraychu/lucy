/**
 * HeldPhysics — Lucy "tutulmuş / taşınan" çoklu kemik sarkaç fiziği.
 *
 * Eski sürüm tüm gövdeyi TEK bir `lean` kanalından türetiyordu; bu yüzden
 * karakter tek bir noktadan katlanıyor ve 30 Hz + ağır EMA yüzünden geç tepki
 * veriyordu. Bu sürüm:
 *
 *   1. Pencere hızını (vx, vy) ve ivmesini (ax, ay) her karede deltaTime ile
 *      hesaplar (60 Hz girdiyle).
 *   2. Omurga (hips/spine/chest/upperChest), boyun, kollar ve bacaklar için
 *      AYRI sönümlü yaylar çalıştırır. Bacaklar gövdeye TERS yönde savrulur.
 *   3. Tutma noktasına göre (head/shoulder/chest/waist/legs) ağırlıkları
 *      değiştirir: kafadan tutunca bacaklar daha çok sarkar/savrulur,
 *      belden tutunca üst gövde daha çok salınır.
 *   4. Yön değişimlerinde yaylara jerk impulsu verir → "hantal" his biter.
 *
 * `boneTargets()` mutlak Euler hedefleri döner ve mixer'ın ÜSTÜNE `weight`
 * ile karıştırılır. Kök (rootGroup) döndürülmez; tüm eğilme kemik seviyesinde.
 *
 * EKSEN KALİBRASYONU (tools/pet_bone_probe.py ile ölçüldü):
 *   • upperArm.z = ∓1.57 → kollar aşağı sarkar.
 *   • upperLeg.z = +δ → iki ayak da +X; upperLeg.x = öne/geri.
 *   • lowerLeg.x = +0.38 → diz bükülür.
 *   • hips.z = +0.2 → baş -0.097 X (gövde -X'e yatar).
 */
import { damp } from '../anim_util.js';

const LEAN_MAX = 0.34;      // rad — gövde yanal salınım sınırı
const PITCH_MAX = 0.26;     // rad — öne/arkaya
const IDLE_SWAY = 0.012;    // tutulurken hareketsizken hafif canlılık

// Tutma noktası → kemik ağırlıkları. `leg` büyükse bacaklar daha çok savrulur.
const ANCHORS = {
  head:      { spine: 0.42, chest: 0.55, neck: 0.22, arm: 0.80, leg: 1.38, knee: 0.24, foot: 0.12 },
  ear:       { spine: 0.42, chest: 0.55, neck: 0.22, arm: 0.80, leg: 1.38, knee: 0.24, foot: 0.12 },
  cheek:     { spine: 0.48, chest: 0.58, neck: 0.28, arm: 0.85, leg: 1.32, knee: 0.25, foot: 0.12 },
  shoulder:  { spine: 0.82, chest: 0.74, neck: 0.55, arm: 1.00, leg: 1.02, knee: 0.30, foot: 0.12 },
  chest:     { spine: 1.00, chest: 0.86, neck: 0.68, arm: 1.08, leg: 0.82, knee: 0.34, foot: 0.12 },
  waist:     { spine: 1.10, chest: 0.92, neck: 0.78, arm: 1.05, leg: 0.72, knee: 0.40, foot: 0.13 },
  body:      { spine: 1.00, chest: 0.86, neck: 0.68, arm: 1.00, leg: 0.88, knee: 0.36, foot: 0.12 },
  legs:      { spine: 0.80, chest: 0.62, neck: 0.58, arm: 0.85, leg: 0.50, knee: 0.46, foot: 0.16 },
};

function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }

function makeSpring(w, z) { return { x: 0, v: 0, w, z }; }

/** Sönümlü yayın kapalı-form adımı; hedef her karede değişebilir. */
function stepSpring(s, dt, target) {
  if (dt <= 0) return;
  const x0 = s.x - target;
  const v0 = s.v;
  const w = Math.max(1e-3, s.w);
  const z = clamp(s.z, 0.02, 0.98);
  const e = Math.exp(-z * w * dt);
  const wd = w * Math.sqrt(1 - z * z);
  if (wd < 1e-4) {
    const b = v0 + w * x0;
    s.x = target + (x0 + b * dt) * e;
    s.v = (v0 - w * b * dt) * e;
    return;
  }
  const c = Math.cos(wd * dt);
  const sn = Math.sin(wd * dt);
  const B = (v0 + z * w * x0) / wd;
  const C = (w * w * x0 + z * w * v0) / wd;
  s.x = target + e * (x0 * c + B * sn);
  s.v = e * (v0 * c - C * sn);
}

export class HeldPhysics {
  constructor() {
    this.mode = 'off';          // 'off' | 'held' | 'falling'
    this.weight = 0;            // 0..1 poz karışım ağırlığı
    this.t = 0;
    this.grab = { region: 'waist', anchor: ANCHORS.waist, t: 0 };
    this.mv = { x: 0, y: 0 };   // yumuşatılmış pencere hızı (px/s, +y yukarı)
    this._raw = { x: 0, y: 0 }; // son gelen ham hız
    this._prevRaw = { x: 0, y: 0 };
    this._prevVx = 0;
    this.accel = { x: 0, y: 0 };      // kumaş için sözde kuvvet (= -ivme)
    this.accelRaw = { x: 0, y: 0 };   // gövde yayları için ham ivme
    this.energy = 0;            // 0..1 hareket enerjisi
    this.accelEnergy = 0;
    this._kickImp = 0;
    this._jerkCooldown = 0;

    // Her kemik için bağımsız sönümlü yay. Düşük ζ = canlı salınım,
    // yüksek ω = gecikmesiz dönüş. Bacaklar torso'dan daha yavaş.
    this.ch = {
      hips: makeSpring(8.0, 0.44),
      spine: makeSpring(7.2, 0.32),
      chest: makeSpring(6.4, 0.29),
      upperChest: makeSpring(5.8, 0.26),
      neck: makeSpring(9.2, 0.48),
      pitch: makeSpring(6.8, 0.36),
      armL: makeSpring(5.2, 0.26),
      armR: makeSpring(5.2, 0.26),
      upperLegL: makeSpring(4.6, 0.20),
      upperLegR: makeSpring(4.6, 0.20),
      lowerLegL: makeSpring(3.8, 0.17),
      lowerLegR: makeSpring(3.8, 0.17),
      footL: makeSpring(3.4, 0.18),
      footR: makeSpring(3.4, 0.18),
    };
    this._bones = new Map();
    this.lastTgt = { lean: 0, pitch: 0 };
  }

  get active() { return this.mode !== 'off'; }

  setMode(mode) {
    const next = (mode === 'held' || mode === 'falling') ? mode : 'off';
    if (next === this.mode) return;
    const was = this.active;
    this.mode = next;
    if (!was && this.active) this.kick(0.75);
  }

  /** Tutma bölgesi: kafa/omuz/bel/bacak ağırlıklandırması. */
  setGrabRegion(region) {
    const key = String(region || '').toLowerCase();
    const anchor = ANCHORS[key] || ANCHORS.body;
    const name = ANCHORS[key] ? key : 'body';
    if (this.grab.region !== name) {
      this.grab = { region: name, anchor, t: 0 };
      this.kick(0.35);
    }
    return this.grab.region;
  }

  /** Pencere hızı (px/s, +y YUKARI). 60 Hz'de çağrılır. */
  setMotion(vx, vy) {
    const x = Number(vx) || 0;
    const y = Number(vy) || 0;
    this._raw.x = clamp(x, -6000, 6000);
    this._raw.y = clamp(y, -6000, 6000);
  }

  /** Kısa süreli sarsıntı (iniş / tutma başlangıcı). */
  kick(amount = 1) {
    this._kickImp = clamp(this._kickImp + (Number(amount) || 0), -3, 3);
  }

/**
   * Kare başına: hız → ivme → yay hedefleri.
   * Ağır çekim hissini kaldırmak için yumuşatma sabitleri yüksek (λ 14–24).
   */
  update(dt) {
    if (!(dt > 0)) return;
    this.t += dt;
    this.grab.t += dt;
    if (this._jerkCooldown > 0) this._jerkCooldown = Math.max(0, this._jerkCooldown - dt);

    // --- ivme: son ölçümden bu yana hız değişimi / dt ---
    const ax = clamp((this._raw.x - this._prevRaw.x) / dt, -14000, 14000);
    const ay = clamp((this._raw.y - this._prevRaw.y) / dt, -14000, 14000);
    this._prevRaw.x = this._raw.x;
    this._prevRaw.y = this._raw.y;

    // Hız gecikmesiz sayılabilecek kadar hızlı; ivme biraz daha yumuşak.
    this.mv.x = damp(this.mv.x, this._raw.x, 24, dt);
    this.mv.y = damp(this.mv.y, this._raw.y, 24, dt);
    this.accelRaw.x = damp(this.accelRaw.x, clamp(ax / 6000, -2, 2), 16, dt);
    this.accelRaw.y = damp(this.accelRaw.y, clamp(ay / 6000, -2, 2), 16, dt);
    // Kumaş/saç: sözde kuvvet = -ivme (pencere aşağı hızlanırsa saç YUKARI savrulur)
    this.accel.x = damp(this.accel.x, clamp(-ax / 2600, -1.4, 1.4), 13, dt);
    this.accel.y = damp(this.accel.y, clamp(-ay / 2600, -1.6, 1.6), 13, dt);

    const speed = Math.hypot(this.mv.x, this.mv.y);
    const aSpeed = Math.hypot(ax, ay);
    this.energy = damp(this.energy, clamp(speed / 1300, 0, 1), 14, dt);
    this.accelEnergy = damp(this.accelEnergy, clamp(aSpeed / 9000, 0, 1), 16, dt);

    // --- jerk: ani yön değişiminde yaylara impuls (hantallığı bitirir) ---
    if (this._jerkCooldown <= 0 && speed > 250) {
      const signNow = Math.sign(this._raw.x);
      const signPrev = Math.sign(this._prevVx);
      if (signNow !== 0 && signPrev !== 0 && signNow !== signPrev) {
        const imp = clamp(Math.abs(this.mv.x) / 1600, 0.15, 1.15);
        this.ch.spine.v += signNow * imp * 1.15;
        this.ch.chest.v += signNow * imp * 0.85;
        this.ch.upperLegL.v -= signNow * imp * 0.95;
        this.ch.upperLegR.v -= signNow * imp * 0.95;
        this.ch.armL.v += signNow * imp * 0.55;
        this.ch.armR.v += signNow * imp * 0.55;
        this._jerkCooldown = 0.10;
      }
    }
    this._prevVx = this._raw.x;

    if (this.active) {
      const g = this.grab.anchor;
      const sway = IDLE_SWAY * Math.sin(this.t * 2.1);
      const swayP = IDLE_SWAY * 0.7 * Math.sin(this.t * 1.37 + 1.2);
      const nx = clamp(this.mv.x / 1000, -1.7, 1.7);
      const ny = clamp(this.mv.y / 1000, -1.7, 1.7);
      // +X ivmelenmede gövde -X'e yatar (pozitif z) → ham ivme ile aynı işaret.
      const leanTgt = clamp(nx * 0.24 + this.accelRaw.x * 0.10 + sway, -LEAN_MAX, LEAN_MAX);
      const pitchTgt = clamp(-ny * 0.15 + this.accelRaw.y * 0.07 + swayP, -PITCH_MAX, PITCH_MAX);
      this.lastTgt = { lean: leanTgt, pitch: pitchTgt };

      // Kademeli hedefler: distal kemikler daha büyük genlik + gecikme.
      stepSpring(this.ch.hips, dt, leanTgt * 0.20);
      stepSpring(this.ch.spine, dt, leanTgt * 0.58 * g.spine);
      stepSpring(this.ch.chest, dt, leanTgt * 0.46 * g.chest);
      stepSpring(this.ch.upperChest, dt, leanTgt * 0.32 * g.chest);
      stepSpring(this.ch.neck, dt, leanTgt * 0.20 * g.neck);
      stepSpring(this.ch.pitch, dt, pitchTgt);
      stepSpring(this.ch.armL, dt, leanTgt * 0.42 * g.arm);
      stepSpring(this.ch.armR, dt, leanTgt * 0.42 * g.arm);
      // TERS YÖN: gövde +X'e giderse bacaklar geride (-X) kalır.
      stepSpring(this.ch.upperLegL, dt, -leanTgt * 0.95 * g.leg);
      stepSpring(this.ch.upperLegR, dt, -leanTgt * 0.95 * g.leg);
      stepSpring(this.ch.lowerLegL, dt, -leanTgt * 0.52 * g.leg);
      stepSpring(this.ch.lowerLegR, dt, -leanTgt * 0.52 * g.leg);
      stepSpring(this.ch.footL, dt, -leanTgt * 0.30 * g.leg);
      stepSpring(this.ch.footR, dt, -leanTgt * 0.30 * g.leg);
    }

if (this._kickImp !== 0) {
      const k = this._kickImp;
      this.ch.spine.v += k * 0.9;
      this.ch.chest.v += k * 0.65;
      this.ch.upperLegL.v -= k * 0.85;
      this.ch.upperLegR.v -= k * 0.85;
      this.ch.lowerLegL.v -= k * 0.45;
      this.ch.lowerLegR.v -= k * 0.45;
      this.ch.armL.v -= k * 0.45;
      this.ch.armR.v -= k * 0.45;
      this.ch.neck.v += k * 0.35;
      this._kickImp = 0;
    }

    this.weight = damp(this.weight, this.active ? 1 : 0, this.active ? 12 : 7, dt);
  }

  /** Mutlak Euler hedefleri (kalibrasyonlu eksenlerle). */
  boneTargets() {
    const g = this.grab.anchor;
    const l = clamp(this.ch.spine.x, -0.40, 0.40);
    const p = clamp(this.ch.pitch.x, -0.30, 0.30);
    const hip = clamp(this.ch.hips.x, -0.24, 0.24);
    const ch = clamp(this.ch.chest.x, -0.42, 0.42);
    const up = clamp(this.ch.upperChest.x, -0.38, 0.38);
    const nk = clamp(this.ch.neck.x, -0.34, 0.34);
    const armL = clamp(this.ch.armL.x, -0.36, 0.36);
    const armR = clamp(this.ch.armR.x, -0.36, 0.36);
    const legL = clamp(this.ch.upperLegL.x, -0.42, 0.42);
    const legR = clamp(this.ch.upperLegR.x, -0.42, 0.42);
    const lowL = clamp(this.ch.lowerLegL.x, -0.34, 0.34);
    const lowR = clamp(this.ch.lowerLegR.x, -0.34, 0.34);
    const footL = clamp(this.ch.footL.x, -0.26, 0.26);
    const footR = clamp(this.ch.footR.x, -0.26, 0.26);
    const falling = this.mode === 'falling';
    const armDown = falling ? 1.18 : 1.52;      // düşerken kollar hafif yukarı
    const kneeBend = falling ? 0.16 : (0.26 + g.knee * 0.22);
    const footX = falling ? 0.24 : g.foot;

    const out = this._bones;
    out.clear();
    // Gövde: kalça/omurga ayrı yaylardan; kök döndürülmez.
    out.set('hips', [0.04 + p * 0.22, 0, hip * 0.22]);
    out.set('spine', [0.10 + p * 0.44, 0, l * 0.62]);
    out.set('chest', [0.07 + p * 0.36, 0, ch * 0.48]);
    out.set('upperChest', [0.03 + p * 0.20, 0, up * 0.30]);
    out.set('neck', [0.10 + p * 0.14 - nk * 0.16, l * 0.15, -nk * 0.40]);
    out.set('leftShoulder', [0, 0, 0.06]);
    out.set('rightShoulder', [0, 0, -0.06]);
    // Kollar aşağı sarkar; gövde hareketinin tersine (geride) savrulur.
    out.set('leftUpperArm', [-0.10 + p * 0.38, 0, -armDown - armL * 0.52]);
    out.set('rightUpperArm', [-0.10 + p * 0.38, 0, armDown - armR * 0.52]);
    out.set('leftLowerArm', [0, -0.40 - Math.abs(armL) * 0.12, 0]);
    out.set('rightLowerArm', [0, 0.40 + Math.abs(armR) * 0.12, 0]);
    // Bacaklar: gövde +X'e giderse -X'e savrulur (z negatif), diz bükülür.
    out.set('leftUpperLeg', [0.14 - p * 0.40, 0, -0.04 + legL * 0.78]);
    out.set('rightUpperLeg', [0.14 - p * 0.40, 0, 0.04 + legR * 0.78]);
    out.set('leftLowerLeg', [kneeBend + lowL * 0.34 + Math.abs(legL) * 0.16, 0, 0]);
    out.set('rightLowerLeg', [kneeBend + lowR * 0.34 + Math.abs(legR) * 0.16, 0, 0]);
    out.set('leftFoot', [footX + footL * 0.35, 0, -legL * 0.10]);
    out.set('rightFoot', [footX + footR * 0.35, 0, -legR * 0.10]);
    return out;
  }

/** Test/debug paneli için sayısal durum (eski alan adları korunur). */
  getState() {
    return {
      mode: this.mode,
      weight: +this.weight.toFixed(3),
      lean: +this.ch.spine.x.toFixed(4),
      pitch: +this.ch.pitch.x.toFixed(4),
      arm: +this.ch.armL.x.toFixed(4),
      leg: +this.ch.upperLegL.x.toFixed(4),
      neck: +this.ch.neck.x.toFixed(4),
      energy: +this.energy.toFixed(3),
      accelEnergy: +this.accelEnergy.toFixed(3),
      grab: { region: this.grab.region, knee: this.grab.anchor.knee, leg: this.grab.anchor.leg },
      vx: +this.mv.x.toFixed(1),
      vy: +this.mv.y.toFixed(1),
      tgt: {
        lean: +(this.lastTgt.lean || 0).toFixed(4),
        pitch: +(this.lastTgt.pitch || 0).toFixed(4),
      },
      accel: { x: +this.accel.x.toFixed(3), y: +this.accel.y.toFixed(3) },
      bones: {
        hips: +this.ch.hips.x.toFixed(3),
        spine: +this.ch.spine.x.toFixed(3),
        chest: +this.ch.chest.x.toFixed(3),
        upperChest: +this.ch.upperChest.x.toFixed(3),
        neck: +this.ch.neck.x.toFixed(3),
        armL: +this.ch.armL.x.toFixed(3),
        armR: +this.ch.armR.x.toFixed(3),
        upperLegL: +this.ch.upperLegL.x.toFixed(3),
        upperLegR: +this.ch.upperLegR.x.toFixed(3),
        lowerLegL: +this.ch.lowerLegL.x.toFixed(3),
        lowerLegR: +this.ch.lowerLegR.x.toFixed(3),
        footL: +this.ch.footL.x.toFixed(3),
        footR: +this.ch.footR.x.toFixed(3),
      },
    };
  }
}