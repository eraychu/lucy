import { clamp, damp } from '../anim_util.js';

/**
 * Face — yüz ifadesi ve dudak senkronu (visem) katmanı.
 *
 * Eski avatar_motion.js'teki `_face` mantığının bağımsız portu. Sunucu,
 * speaker.py'de hesaplanan RMS zarfını `lip_sync` (0..1) olarak gönderir; burada
 * o genlik, yavaş değişen karışımlarla 5 ağız şekline (aa/oh/ou/ee/ih) dağıtılır
 * (Riko'nun fonem-visem yaklaşımının, sunucu-ses kaynağına uyarlanmış hâli).
 *
 * Ayrıca duygu sözcüğünü 6 VRM ifadesine eşler (neutral/happy/sad/angry/
 * surprised/relaxed). 'shy'/'smug'/'thinking' gibi Lucy duyguları karışımla
 * temsil edilir.
 */
const EXPR_KEYS = ['happy', 'sad', 'angry', 'surprised', 'relaxed'];
const MOUTH_KEYS = ['aa', 'ih', 'ou', 'ee', 'oh'];

export class Face {
  constructor() {
    this.expr = { happy: 0, sad: 0, angry: 0, surprised: 0, relaxed: 0, aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
    this.blush = 0;   // Faz 2: flustered ekseninden gelen kızarma (0..1)
  }

  _want(emotion, speaking) {
    const w = { happy: 0, sad: 0, angry: 0, surprised: 0, relaxed: 0 };
    switch (emotion) {
      case 'happy': w.happy = 0.55; break;
      case 'sad': w.sad = 0.6; break;
      case 'angry': w.angry = 0.45; break;
      case 'surprised': w.surprised = 0.7; break;
      case 'shy': w.happy = 0.25; w.relaxed = 0.25; break;
      case 'smug': w.happy = 0.3; w.relaxed = 0.15; break;
      case 'relaxed': w.relaxed = 0.5; break;
      default: w.happy = speaking ? 0.14 : 0.08; break;
    }
    return w;
  }

  /** @param {any} vrm @param {{emotion?:string,state?:string,amp?:number,t?:number,blink?:number,blush?:number}} ctx @param {number} dt */
  update(vrm, ctx, dt) {
    const em = vrm.expressionManager;
    if (!em) return;
    const { emotion = 'neutral', state = 'idle', amp = 0, blush = 0, tone = null } = ctx;
    const speaking = state === 'speaking' || state === 'talking';

    // --- ifade ---
    const want = this._want(emotion, speaking);
    if (state === 'thinking') want.relaxed = Math.max(want.relaxed, 0.2);
    const m = this.expr;
    for (const k of EXPR_KEYS) m[k] = damp(m[k], want[k], 5, dt);
    for (const k of EXPR_KEYS) {
      const v = m[k];
      if (v > 0.001) { try { em.setValue(k, v); } catch { /* ifade yoksa yoksay */ } }
      else { try { em.setValue(k, 0); } catch { /* yoksay */ } }
    }
    // The rest face is all expressions at 0. Lucy's `neutral` preset (VRoid Fcl_ALL_Neutral) parts the lips: driven
    // at 1.0 whenever she was calm and silent, it kept her mouth slightly open all the time (Eray 2026-11-29;
    // headless close-up: rest = closed, neutral 1.0 = teeth line). Kept at 0, never driven.
    try { em.setValue('neutral', 0); } catch { /* yoksay */ }

    // --- kızarma (blush): flustered ekseni; VRM'de varsa yumuşak artar ---
    const wantBlush = clamp(Number(blush) || 0, 0, 1) * 0.75;
    this.blush = damp(this.blush, wantBlush, wantBlush > this.blush ? 8 : 2.5, dt);
    try {
      if (this.blush > 0.005) em.setValue('blush', this.blush);
      else em.setValue('blush', 0);
    } catch { /* blush ifadesi olmayan modellerde yoksay */ }

    // --- dudak senkronu (visemler) ---
    // The mouth follows the REAL sound only (2026-11-29: it used to cycle o/e/u shapes on a sine of time, out of
    // step with the words in any language). Opening = the energy envelope (silence gated to 0 by the server);
    // shape = how bright the sound is (spectral centroid `tone`): dark -> rounded o/u, bright -> spread e/i, middle
    // -> a. Without a tone (phone's local player) it is a plain `aa` opening.
    const raw = speaking ? clamp(amp, 0, 1) : 0;
    const open = raw < 0.05 ? 0 : raw * 1.05;       // a whisper of noise is still a closed mouth
    const lam = open > m.aa ? 45 : 24;              // quick open, short close: pauses read as pauses
    const b = tone === null || tone === undefined ? 0.5 : clamp(Number(tone) || 0, 0, 1);
    const mid = 1 - Math.abs(2 * b - 1);            // 1 at a middle tone, 0 at the ends
    m.aa = damp(m.aa, open * (0.45 + 0.4 * mid), lam, dt);
    m.oh = damp(m.oh, open * 0.5 * Math.max(0, 1 - 2 * b), lam, dt);
    m.ou = damp(m.ou, open * 0.35 * Math.max(0, 1 - 2.5 * b), lam, dt);
    m.ee = damp(m.ee, open * 0.4 * Math.max(0, 2 * b - 1), lam, dt);
    m.ih = damp(m.ih, open * 0.3 * Math.max(0, 2.5 * b - 1.5), lam, dt);
    for (const k of MOUTH_KEYS) {
      if (open === 0 && m[k] < 0.01) m[k] = 0;      // rest is exactly closed
      try { em.setValue(k, this.expr[k]); } catch { /* visem yoksa yoksay */ }
    }
  }
}
