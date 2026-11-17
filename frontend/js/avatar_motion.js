// Lucy hareket motoru: durum + duygu + konuşma enerjisinden kemik hedefleri üretir (Euler, normalize kemikler).
import { clamp, damp, rand, noise, bell } from './anim_util.js';

const SIDES = ['left', 'right'];
const sgn = (s) => (s === 'left' ? -1 : 1);   // sol kol z<0, sağ kol z>0 ile iner
const FINGERS = ['Index', 'Middle', 'Ring', 'Little'];

export class Motion {
  constructor() {
    this.pose = new Map();
    this.override = null;
    this.gaze = { x: 0, y: 0 };
    this.blink = 0;
    this.t = 0;
    this.gesture = null;
    this.nextGesture = 1.2;
    this.gestureCool = 0;
    this.prevAmp = 0;
    this.open = { left: 0, right: 0 };
    this.w = { front: 0, chin: 0 };       // yumuşak geçişli poz ağırlıkları
    this.idlePose = 0;
    this.idlePoseT = rand(9, 16);
    this.nodT = -1; this.nodAmp = 0.1; this.nextNod = rand(2, 4);
    this.sac = { x: 0, y: 0 }; this.sacNext = rand(0.8, 2.5);
    this.glanceT = 0; this.nextGlance = rand(5, 10);
    this.bT = 0; this.nextBlink = rand(2, 5); this.bDur = 0.16; this.bDouble = false;
    this.reactT = -1; this.reactKind = '';
  }

  react(kind) { this.reactKind = kind; this.reactT = 0; }

  _set(b, x, y, z) { this.pose.set(b, [x, y, z]); }
  _add(b, x, y, z) {
    const c = this.pose.get(b) || [0, 0, 0];
    c[0] += x; c[1] += y; c[2] += z;
    this.pose.set(b, c);
  }

  _base(t, breath, openL, openR) {
    for (const s of SIDES) {
      const g = sgn(s);
      this._set(`${s}UpperArm`, 0.06, 0, g * 1.17);
      this._set(`${s}LowerArm`, 0, g * 0.14, 0);
      this._set(`${s}Shoulder`, 0, 0, g * 0.03 + g * breath * 0.012);
      this._set(`${s}Hand`, 0.02, 0, -g * 0.05);
      const open = s === 'left' ? openL : openR;
      const k = 1 - 0.85 * open;
      for (let i = 0; i < FINGERS.length; i++) {
        const f = FINGERS[i];
        const c = (0.20 + i * 0.03 + noise(t * 0.3, i + (g > 0 ? 9 : 0)) * 0.02) * k;
        this._set(`${s}${f}Proximal`, 0, 0, g * c * 1.15);
        this._set(`${s}${f}Intermediate`, 0, 0, g * c * 1.5);
        this._set(`${s}${f}Distal`, 0, 0, g * c * 0.9);
      }
      this._set(`${s}ThumbProximal`, 0, g * 0.12, 0);
    }
  }

  _gesture(input, dt) {
    this.gestureCool -= dt;
    this.nextGesture -= dt;
    this.open.left = damp(this.open.left, 0, 6, dt);
    this.open.right = damp(this.open.right, 0, 6, dt);
    const speaking = input.state === 'speaking';
    const rising = input.amp > 0.38 && this.prevAmp <= 0.38;
    this.prevAmp = input.amp;
    if (speaking && !this.gesture && this.gestureCool <= 0 && (rising || this.nextGesture <= 0)) {
      const r = Math.random();
      const type = r < 0.5 ? 'beat' : r < 0.78 ? 'open' : r < 0.92 ? 'tilt' : 'beat2';
      this.gesture = { type, side: Math.random() < 0.55 ? 'right' : 'left', t: 0, dur: rand(0.9, 1.7), amp: rand(0.65, 1.0) };
      this.nextGesture = rand(1.4, 3.2);
    }
    const g = this.gesture;
    if (!g) return;
    g.t += dt;
    const p = g.t / g.dur;
    if (p >= 1 || !speaking && p > 0.5) { this.gesture = null; this.gestureCool = rand(0.5, 1.6); return; }
    const e = bell(p) * g.amp;
    const osc = Math.sin(p * Math.PI * 4) * 0.5;
    if (g.type === 'beat' || g.type === 'beat2') {
      const sides = g.type === 'beat2' ? SIDES : [g.side];
      for (const s of sides) {
        const sg = sgn(s);
        this._add(`${s}UpperArm`, -0.55 * e - osc * 0.08 * e, 0, -sg * 0.20 * e);
        this._add(`${s}LowerArm`, 0, sg * (0.95 * e + osc * 0.12 * e), 0);
        this._add(`${s}Hand`, osc * 0.25 * e, 0, 0);
        this.open[s] = Math.max(this.open[s], e);
      }
    } else if (g.type === 'open') {
      for (const s of SIDES) {
        const sg = sgn(s);
        this._add(`${s}UpperArm`, -0.32 * e, 0, -sg * 0.34 * e);
        this._add(`${s}LowerArm`, 0, sg * 0.75 * e, 0);
        this.open[s] = Math.max(this.open[s], e);
      }
    } else if (g.type === 'tilt') {
      this._add('head', 0, 0, 0.12 * e * (g.side === 'left' ? -1 : 1));
      for (const s of SIDES) this._add(`${s}Shoulder`, 0, 0, -sgn(s) * 0.10 * e);
    }
  }

  _head(input, dt, t, speaking) {
    const st = input.state;
    let hx = noise(t * 0.5, 1) * 0.018, hy = noise(t * 0.33, 2) * 0.05, hz = noise(t * 0.4, 3) * 0.025;
    let gx = noise(t * 0.3, 4) * 0.05, gy = noise(t * 0.27, 5) * 0.03;
    if (st === 'listening') {
      hx += 0.05; hz += 0.075 + noise(t * 0.7, 6) * 0.015;
      this.nextNod -= dt;
      if (this.nodT < 0 && this.nextNod <= 0) { this.nodT = 0; this.nodAmp = rand(0.07, 0.13); this.nextNod = rand(2.2, 4.8); }
    } else if (speaking) {
      hx += -input.amp * 0.05 + noise(t * 1.6, 7) * 0.03;
      hy += noise(t * 0.9, 8) * 0.07;
      hz += noise(t * 1.1, 9) * 0.045;
      if (input.amp > 0.5 && this.prevAmp <= 0.5 && this.nodT < 0 && Math.random() < 0.5) { this.nodT = 0; this.nodAmp = rand(0.04, 0.08); }
    } else if (st === 'thinking') {
      hx += -0.05; hy -= 0.14; hz -= 0.08; gx = -0.32; gy = 0.28;
    } else if (st === 'watching') {
      hy += 0.30; hx += 0.02; gx = 0.7; gy = 0.0;
    }
    if (this.nodT >= 0) {
      this.nodT += dt;
      const p = this.nodT / 0.55;
      if (p >= 1) this.nodT = -1; else hx += Math.sin(p * Math.PI * 2) * this.nodAmp * (1 - p * 0.4);
    }
    if (this.reactT >= 0) {
      this.reactT += dt;
      const p = this.reactT / 0.9;
      if (p >= 1) this.reactT = -1;
      else if (this.reactKind === 'wake') { hx -= 0.07 * bell(p); gy += 0.1 * bell(p); }
      else if (this.reactKind === 'done') { hx += Math.sin(p * Math.PI * 2) * 0.09; }
    }
    return { hx, hy, hz, gx, gy };
  }

  _body(input, t, breath, speaking, h) {
    const st = input.state;
    const lean = st === 'listening' ? -0.03 : 0;
    this._set('hips', 0, noise(t * 0.25, 11) * 0.03 + this.shift * 0.035, this.shift * 0.028);
    this._set('spine', breath * 0.012 + (speaking ? input.amp * 0.02 : 0), -this.shift * 0.02, -this.shift * 0.012);
    this._set('chest', breath * 0.02 + lean, noise(t * 0.3, 12) * 0.02, 0);
    this._set('upperChest', breath * 0.015, 0, 0);
    this._set('neck', h.hx * 0.35, h.hy * 0.35, h.hz * 0.35);
    this._set('head', h.hx * 0.65, h.hy * 0.65, h.hz * 0.65);
  }

  _emotionPose(emo, t) {
    switch (emo) {
      case 'sad': this._add('head', 0.12, 0, 0); this._add('chest', 0.04, 0, 0);
        this._add('leftShoulder', 0, 0, 0.05); this._add('rightShoulder', 0, 0, -0.05); break;
      case 'shy': this._add('head', 0.07, -0.12, 0.13);
        this._add('leftShoulder', 0, 0, -0.07); this._add('rightShoulder', 0, 0, 0.07);
        this._add('leftUpperArm', -0.15, 0, 0.12); this._add('rightUpperArm', -0.15, 0, -0.12); break;
      case 'angry': this._add('head', -0.04, 0, 0); this._add('chest', 0.03, 0, 0); break;
      case 'surprised': this._add('chest', -0.05, 0, 0); this._add('head', -0.07, 0, 0); break;
      case 'smug': this._add('head', -0.06, 0.06, 0.07); break;
      case 'happy': this._add('hips', 0, 0, Math.sin(t * 2.4) * 0.012); break;
      default: break;
    }
  }

  _smooth(dt) {
    this.cur = this.cur || new Map();
    for (const [bone, target] of this.pose) {
      const cur = this.cur.get(bone) || [target[0], target[1], target[2]];
      const lam = /Proximal|Intermediate|Distal|Metacarpal/.test(bone) ? 14
        : /UpperArm|LowerArm|Hand|Shoulder/.test(bone) ? 9
        : /head|neck/.test(bone) ? 8 : 5;
      cur[0] = damp(cur[0], target[0], lam, dt);
      cur[1] = damp(cur[1], target[1], lam, dt);
      cur[2] = damp(cur[2], target[2], lam, dt);
      this.cur.set(bone, cur);
    }
  }

  _eyes(input, dt, h) {
    const st = input.state;
    this.sacNext -= dt;
    if (this.sacNext <= 0) { this.sac = { x: rand(-0.06, 0.06), y: rand(-0.04, 0.04) }; this.sacNext = rand(0.6, 2.6); }
    this.nextGlance -= dt;
    if (this.nextGlance <= 0 && (st === 'idle' || st === 'listening')) {
      this.glanceT = rand(0.7, 1.4); this.glanceDir = Math.random() < 0.5 ? -1 : 1; this.nextGlance = rand(6, 12);
    }
    let glx = 0, gly = 0;
    if (this.glanceT > 0) { this.glanceT -= dt; glx = this.glanceDir * 0.35; gly = -0.08; }
    const follow = (st === 'idle' || st === 'listening') ? 1 : 0.15;
    const tx = h.gx + this.sac.x + glx + (input.mouse ? input.mouse.x * 0.3 * follow : 0);
    const ty = h.gy + this.sac.y + gly + (input.mouse ? input.mouse.y * 0.18 * follow : 0);
    this.gaze.x = damp(this.gaze.x, tx, 14, dt);
    this.gaze.y = damp(this.gaze.y, ty, 14, dt);

    this.bT += dt;
    let v = 0;
    if (this.bT > this.nextBlink) {
      const p = (this.bT - this.nextBlink) / this.bDur;
      if (p <= 1) v = Math.sin(p * Math.PI);
      else if (this.bDouble && p < 2.2) v = p > 1.25 ? Math.sin(Math.min(1, (p - 1.25) / 0.8) * Math.PI) : 0;
      else { this.bT = 0; this.nextBlink = rand(2.2, 5.5); this.bDur = rand(0.13, 0.2); this.bDouble = Math.random() < 0.18; }
    }
    this.blink = v;
  }

  _face(input, dt, t, speaking) {
    const emo = input.emotion || 'neutral';
    const st = input.state;
    const want = { happy: 0, sad: 0, angry: 0, surprised: 0, relaxed: 0 };
    if (emo === 'happy') want.happy = 0.55;
    else if (emo === 'sad') want.sad = 0.6;
    else if (emo === 'angry') want.angry = 0.45;
    else if (emo === 'surprised') want.surprised = 0.7;
    else if (emo === 'shy') { want.happy = 0.25; want.relaxed = 0.25; }
    else if (emo === 'smug') { want.happy = 0.3; want.relaxed = 0.15; }
    else if (emo === 'relaxed') want.relaxed = 0.5;
    else want.happy = speaking ? 0.14 : 0.08;
    if (st === 'thinking') want.relaxed = Math.max(want.relaxed, 0.2);
    this.expr = this.expr || { happy: 0, sad: 0, angry: 0, surprised: 0, relaxed: 0, aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
    const m = this.expr;
    for (const k of Object.keys(want)) m[k] = damp(m[k], want[k], 5, dt);

    // Genlik -> ağız açıklığı; ağız şekli yavaş değişen karışımla çeşitlenir (a / o / u / e / i)
    const open = speaking ? clamp(input.amp, 0, 1) * 1.05 : 0;
    const lam = open > m.aa ? 38 : 16;           // hızlı aç, yumuşak kapa
    const ph = t * 5.2;
    const mixO = 0.5 + 0.5 * Math.sin(ph);
    const mixE = 0.5 + 0.5 * Math.sin(ph * 0.73 + 2);
    const mixU = 0.5 + 0.5 * Math.sin(ph * 0.51 + 4);
    m.aa = damp(m.aa, open * (0.55 + 0.45 * (1 - mixO)), lam, dt);
    m.oh = damp(m.oh, open * 0.55 * mixO, lam, dt);
    m.ou = damp(m.ou, open * 0.4 * mixU * (1 - mixE), lam, dt);
    m.ee = damp(m.ee, open * 0.3 * mixE, lam, dt);
    m.ih = damp(m.ih, open * 0.22 * (1 - mixU), lam, dt);
  }

  update(input, dt) {
    dt = Math.min(dt, 0.05);
    this.t += dt;
    const t = this.t;
    const st = input.state;
    const speaking = st === 'speaking';
    const breath = Math.sin(t * 1.9);

    this.idlePoseT -= dt;
    if (this.idlePoseT <= 0) { this.idlePose = this.idlePose ? 0 : 1; this.idlePoseT = rand(9, 17); }
    this.shift = damp(this.shift || 0, this.idlePose ? 1 : -1, 1.6, dt);

    this.pose.clear();
    this._base(t, breath, this.open.left, this.open.right);
    const h = this._head(input, dt, t, speaking);
    this._gesture(input, dt);
    this._body(input, t, breath, speaking, h);

    // Düşünme: sağ el çeneye
    this.w.chin = damp(this.w.chin, st === 'thinking' ? 1 : 0, 3.2, dt);
    const c = this.w.chin;
    if (c > 0.01) {
      // Görsel taramayla doğrulandı: el çene/boyun hizasında (taban poz + bu fark = üst kol[-0.25,0.2,1.1], alt kol y=2.3)
      this._add('rightUpperArm', -0.31 * c, 0.2 * c, -0.07 * c);
      this._add('rightLowerArm', 0, 2.16 * c, 0);
      this._add('rightHand', -0.22 * c, 0, 0.05 * c);
      this.open.right = Math.max(this.open.right, 0.4 * c);
    }

    this._emotionPose(input.emotion || 'neutral', t);
    if (this.override) for (const [b, v] of Object.entries(this.override)) this.pose.set(b, v);  // test/ayar kancası
    this._smooth(dt);
    this._eyes(input, dt, h);
    this._face(input, dt, t, speaking);
    return { bones: this.cur, gaze: this.gaze, blink: this.blink, expr: this.expr };
  }
}

