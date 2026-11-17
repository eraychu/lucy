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
    const { emotion = 'neutral', state = 'idle', amp = 0, t = 0, blush = 0 } = ctx;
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
    try { em.setValue('neutral', (emotion === 'neutral' && !speaking) ? 1.0 : 0); } catch { /* yoksay */ }

    // --- kızarma (blush): flustered ekseni; VRM'de varsa yumuşak artar ---
    const wantBlush = clamp(Number(blush) || 0, 0, 1) * 0.75;
    this.blush = damp(this.blush, wantBlush, wantBlush > this.blush ? 8 : 2.5, dt);
    try {
      if (this.blush > 0.005) em.setValue('blush', this.blush);
      else em.setValue('blush', 0);
    } catch { /* blush ifadesi olmayan modellerde yoksay */ }

    // --- dudak senkronu (visemler) ---
    const open = speaking ? clamp(amp, 0, 1) * 1.05 : 0;
    const lam = open > m.aa ? 38 : 16;              // hızlı aç, yumuşak kapa
    const ph = t * 5.2;
    const mixO = 0.5 + 0.5 * Math.sin(ph);
    const mixE = 0.5 + 0.5 * Math.sin(ph * 0.73 + 2);
    const mixU = 0.5 + 0.5 * Math.sin(ph * 0.51 + 4);
    m.aa = damp(m.aa, open * (0.55 + 0.45 * (1 - mixO)), lam, dt);
    m.oh = damp(m.oh, open * 0.55 * mixO, lam, dt);
    m.ou = damp(m.ou, open * 0.4 * mixU * (1 - mixE), lam, dt);
    m.ee = damp(m.ee, open * 0.3 * mixE, lam, dt);
    m.ih = damp(m.ih, open * 0.22 * (1 - mixU), lam, dt);
    for (const k of MOUTH_KEYS) {
      try { em.setValue(k, this.expr[k]); } catch { /* visem yoksa yoksay */ }
    }
  }
}
