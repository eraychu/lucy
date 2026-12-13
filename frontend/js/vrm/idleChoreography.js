/**
 * IdleChoreography — boştayken ara sıra "Look Around" oynatır.
 *
 * Riko'nun WaitingMotion (client/animation/waitingMotion.js) katmanının sade
 * karşılığı: konuşma/kullanıcı girdisi/patlamış bir jest yokken, en az ~14 sn
 * boşluktan sonra tek bir "etrafa bakınma" klibi oynatır. Her durum değişiminde
 * `interrupt()` ile kesilebilir, yani asla konuşmanın üstüne binmez.
 */
/**
 * IdleChoreography — boştayken kendi kendine doğal mikro davranışlar.
 *
 * Riko'nun WaitingMotion fikrinin genişletilmiş hâli: konuşma/girdi/patlamış jest
 * yokken, rastgele aralıklarla şunlardan birini yapar:
 *   - etrafa bakınma (Look Around)
 *   - hafif ağırlık kaydırma / yer değiştirme (weight shift)
 *   - rahatlama (relieved sigh)
 *   - hafif gülümseme (kısa süreli mutlu ifade)
 * Her durum değişiminde kesilebilir; asla konuşmanın üstüne binmez.
 */
import { onPool } from './bodyOff.js';

const A = 'animations/vrma_gen/mixamo/';
const G = 'animations/vrma_gen/mixamo/Gestures Pack Basic/';
const BEHAVIORS = [
  { kind: 'clip', url: A + 'Look Around.vrma' },
  { kind: 'clip', url: G + 'weight shift.vrma' },
  { kind: 'clip', url: G + 'relieved sigh.vrma' },
  { kind: 'smile', ms: 2600 },
];

export class IdleChoreography {
  constructor(movement, options = {}) {
    const { getState, setEmotion, onFire } = options;
    this.onFire = onFire || (() => {});
    this.movement = movement;
    this.getState = getState || (() => 'idle');
    this.setEmotion = setEmotion || (() => {});
    this.timer = 0;
    this.playing = false;
    this.minIdle = 12;
  }

  update(dt) {
    if (this.getState() !== 'idle') { this.timer = 0; return; }
    if (this.playing || this.movement.isExternalPlaying) return;
    this.timer += dt;
    if (this.timer > this.minIdle) this._doRandom();
  }

  _doRandom() {
    this.timer = 0;
    this.minIdle = 12 + Math.random() * 8;
    const pool = onPool(BEHAVIORS, (x) => x.url);   // config/body_off.json
    const b = pool[Math.floor(Math.random() * pool.length)];
    try { this.onFire(b); } catch { /* yoksay */ }
    if (b.kind === 'smile') {
      try { this.setEmotion('happy', b.ms); } catch (e) { /* yoksay */ }
      return;
    }
    this.playing = true;
    Promise.resolve(this.movement.playOnce(b.url, { lockPosition: true }))
      .then(() => { this.playing = false; this.timer = 0; })
      .catch(() => { this.playing = false; });
  }

  interrupt() {
    if (this.playing) {
      this.playing = false;
      try { this.movement.stop(); } catch { /* yoksay */ }
    }
    this.timer = 0;
  }
}
