/**
 * SpeechGesture — konuşma sırasında kısa jest klipleri tetikler.
 *
 * Riko'nun LLM'den gelen `<emote:...>` etiketleriyle konuşma sırasında jest
 * klip(ler)i oynatma katmanının, sunucu-ses boru hattımıza uyarlanmış hâli.
 * Bizim LLM'imiz emote etiketi üretmediği için, bunu ses genliğinin "cümle
 * başlangıcı" (onset) kenarları ve duygu ile tetikliyoruz: konuşurken zaman
 * zaman el jesti / kafa onayı oynar → "gram doğallık yok" hissini kırar.
 *
 * Kısa klipler seçilir (1.5–3.3 sn); uzun "weight shift" gibi klipler hariç.
 */
const BASE = 'animations/vrma_gen/mixamo/Gestures Pack Basic/';
const G = (n) => BASE + n + '.vrma';

const POOLS = {
  happy: [G('happy hand gesture'), G('head nod yes'), G('hard head nod'), G('acknowledging')],
  neutral: [G('head nod yes'), G('acknowledging'), G('sarcastic head nod'), G('relieved sigh')],
  sad: [G('thoughtful head shake'), G('relieved sigh'), G('annoyed head shake')],
  angry: [G('angry gesture'), G('dismissing gesture'), G('shaking head no')],
  surprised: [G('hard head nod'), G('acknowledging'), G('lengthy head nod')],
  relaxed: [G('being cocky'), G('sarcastic head nod'), G('head nod yes')],
  shy: [G('look away gesture'), G('head nod yes'), G('shaking head no')],
  smug: [G('being cocky'), G('sarcastic head nod'), G('dismissing gesture')],
};

export class SpeechGesture {
  constructor(movement, { getState, getEmotion, getAmp }) {
    this.movement = movement;
    this.getState = getState;
    this.getEmotion = getEmotion;
    this.getAmp = getAmp;
    this.cooldown = 2.0;
    this.ampPrev = 0;
    this.speakingTime = 0;
  }

  reset() {
    this.cooldown = 2.0;
    this.ampPrev = 0;
    this.speakingTime = 0;
  }

  update(dt) {
    const speaking = this.getState() === 'speaking';
    if (!speaking) { this.reset(); return; }

    this.cooldown -= dt;
    this.speakingTime += dt;

    const amp = this.getAmp() || 0;
    const onset = amp > 0.22 && this.ampPrev <= 0.12;
    this.ampPrev = amp;

    // Bir jest (tam gövde veya üst vücut) zaten oynuyorsa bekle.
    if (this.movement.isExternalPlaying || this.movement.isUpperPlaying) return;
    if (this.cooldown > 0) return;

    // Cümle başlangıcında ya da uzun bir cümlede araya jest koy.
    if (onset || this.speakingTime > 4.5) this._fire();
  }

  _fire() {
    const emo = this.getEmotion() || 'neutral';
    const pool = POOLS[emo] || POOLS.neutral;
    const url = pool[Math.floor(Math.random() * pool.length)];
    // Co-speech beat rhythm (gap between beats while talking), accepted in ADR-052:
    // it paces hand beats to the speech envelope, it does not decide whether
    // Lucy gestures (that is G1's `allows_gesture` / jest urge in Python).
    this.cooldown = 2.6 + Math.random() * 2.4;
    this.speakingTime = 0;
    // Üst vücut mixer'ı: alt vücut taban klibi (oturma/yürüme) korunur.
    // 0.4 s eased fade in/out over the live base pose (C5 A2); the same clip is
    // never restarted while it is still on screen.
    Promise.resolve(this.movement.playUpperBodyOnce(url, { fade: 0.4 })).catch(() => {});
  }
}
