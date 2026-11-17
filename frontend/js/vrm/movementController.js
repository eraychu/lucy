import * as THREE from 'three';
import { packedClip } from './packedClips.js';
import { stripLowerBodyFromClip, stripRootMotionFromClip, trimAnimationClip } from './clipUtils.js';

/**
 * MovementController — tüm VRM gövde animasyonunun tek `AnimationMixer` evi.
 *
 * Riko'nun client/animation/movementController.js dosyasının, paket (.pak)
 * kaynağına ve bizim avatar.js'imize uyarlanmış, sadeleştirilmiş portu.
 *
 * Her eylem (`idle`/`walk`/`run` döngüleri, tek seferlik jestler) aynı mixer
 * üzerinde yaşar; böylece her geçiş, iki action'ın ağırlıklarının ~1.0'a
 * toplandığı yerel bir Three.js crossfade olur. Bu, yarım ağırlığın aynı
 * kemikleri kapsayan başka bir action olmayan bir mixer'a düşmesiyle oluşan
 * T-pose (rest-pose) geçişini önleyen şeydir.
 *
 * Sıra: mixer.update() kemikleri yazar → animationManager.update() baş/boyun
 * üzerine yazar → vrm.update() spring bone/lookAt/ifadeleri uygular.
 */
export class MovementController {
  constructor(vrm, animationManager = null) {
    this.vrm = vrm;
    this.animationManager = animationManager;

    this.mixer = new THREE.AnimationMixer(vrm.scene);
    // Üst vücut jestleri AYRI mixer'da yaşar: taban duruş (oturma/yürüme)
    // hiç fade-out olmaz, yalnız omuz/kol/göğüs/baş track'leri üstüne biner.
    this.upperMixer = new THREE.AnimationMixer(vrm.scene);
    this._upperAction = null;
    this._upperGen = 0;
    this._upperStopToken = 0;
    this._upperClipCache = new Map();

    this.baseUrl = null;
    this.baseAction = null;
    this._activeAction = null;
    this._external = null;
    this._externalGen = 0;

    this._clipCache = new Map();   // url -> raw THREE.AnimationClip

    this.crossFadeDuration = 0.35;   // base -> base (idle ↔ walk)
    this.externalFadeDuration = 0.5; // tek seferlik harici içeren her geçiş

    this.debug = false;
  }

  get hasBase() { return !!this.baseAction; }
  get isExternalPlaying() { return !!this._external; }
  get isUpperPlaying() { return !!this._upperAction; }

  /** URL'yi bir klibe çözer (paketten); sonucu önbelleğe alır. */
  async _getClip(url) {
    if (!this._clipCache.has(url)) {
      this._clipCache.set(url, await packedClip(url, this.vrm));
    }
    return this._clipCache.get(url);
  }

  /** Pakette bu URL var mı? */
  async has(url) {
    return !!(await this._getClip(url));
  }

  /** Yeni bir base action yükle (henüz oynatma). lockPosition: hips X/Z'yi sıfırlar (yerinde). */
  async _loadBaseAction(url, speed = 1, lockPosition = false) {
    let clip = await this._getClip(url);
    if (!clip) throw new Error(`klip bulunamadı: ${url}`);
    if (lockPosition) clip = stripRootMotionFromClip(clip, this.vrm);
    const action = this.mixer.clipAction(clip);
    action.loop = THREE.LoopRepeat;
    action.clampWhenFinished = false;
    action.enabled = true;
    action.setEffectiveTimeScale(speed);
    action.setEffectiveWeight(1);
    return action;
  }

  /** Base animasyonu (idle/walk/run) ayarla ve yumuşak geçiş yap. */
  async setBase(url, { fade = this.crossFadeDuration, speed = 1, lockPosition = false } = {}) {
    const action = await this._loadBaseAction(url, speed, lockPosition);
    this.baseUrl = url;
    this.baseAction = action;
    if (!this._external) this._fadeTo(action, fade, true);
    return action;
  }

  /**
   * Tek seferlik bir jest oynat (paket klibinden). Bitince base'e döner.
   * @returns {Promise<boolean>} klip bulunup oynatıldıysa true (bitişte resolve).
   */
  async playOnce(url, {
    lockPosition = false,
    cropStart = 0,
    cropEnd = 0,
    fade = this.externalFadeDuration,
  } = {}) {
    this.stopUpper();
    let clip = await this._getClip(url);
    if (!clip) {
      console.warn(`[move] pakette klip yok: ${url}`);
      return false;
    }
    if (lockPosition) clip = stripRootMotionFromClip(clip, this.vrm);
    if (cropEnd > cropStart) {
      const trimmed = trimAnimationClip(clip, cropStart, cropEnd);
      if (trimmed) clip = trimmed;
    }

    const action = this.mixer.clipAction(clip);
    action.reset();
    action.loop = THREE.LoopOnce;
    action.clampWhenFinished = true;
    action.setEffectiveTimeScale(1);
    action.enabled = true;

    this._fadeTo(action, fade, false);
    this._external = action;
    const gen = ++this._externalGen;
    this.animationManager?.setVRMAPlaying(true);

    return new Promise((resolve) => {
      const onFin = (e) => {
        if (e.action !== action) return;
        this.mixer.removeEventListener('finished', onFin);
        if (gen === this._externalGen && this._external === action) {
          this._external = null;
          this.animationManager?.setVRMAPlaying(false);
          if (this.baseAction) this._fadeTo(this.baseAction, 0.3, true);
        }
        resolve(true);
      };
      this.mixer.addEventListener('finished', onFin);
    });
  }

  /**
   * Üst vücut jesti oynat: alt vücut track'leri filtrelenir, taban action
   * (Sitting_idle / Walking / Idle) bozulmadan kalır. Otururken konuşunca
   * karakterin ayağa kalkmasını engelleyen ana kilit budur.
   */
  async playUpperBodyOnce(url, { fade = 0.3 } = {}) {
    let clip = this._upperClipCache.get(url);
    if (!clip) {
      const raw = await this._getClip(url);
      if (!raw) return false;
      clip = stripLowerBodyFromClip(raw, this.vrm);
      if (!clip) return false;
      this._upperClipCache.set(url, clip);
    }
    const action = this.upperMixer.clipAction(clip);
    const stopToken = ++this._upperStopToken;
    action.reset();
    action.loop = THREE.LoopOnce;
    action.clampWhenFinished = true;
    action.enabled = true;
    action.setEffectiveTimeScale(1);
    action.setEffectiveWeight(1);
    const prev = this._upperAction;
    if (prev && prev !== action) {
      try { prev.fadeOut(fade); } catch { /* yoksay */ }
    }
    action.play();
    try { action.fadeIn(fade); } catch { action.setEffectiveWeight(1); }
    this._upperAction = action;
    const gen = ++this._upperGen;
    return new Promise((resolve) => {
      const onFin = (e) => {
        if (e.action !== action) return;
        this.upperMixer.removeEventListener('finished', onFin);
        // LoopOnce + clamp son kareyi tutmasın: yumuşakça base'e dön.
        try { action.fadeOut(0.2); } catch { /* yoksay */ }
        setTimeout(() => {
          if (stopToken !== this._upperStopToken) return;
          try { action.stop(); } catch { /* yoksay */ }
        }, 220);
        if (gen === this._upperGen && this._upperAction === action) {
          this._upperAction = null;
        }
        resolve(true);
      };
      this.upperMixer.addEventListener('finished', onFin);
    });
  }

  /** Oynayan üst vücut jestini kes (base action'a dokunmaz). */
  stopUpper() {
    if (this._upperAction) {
      const action = this._upperAction;
      this._upperAction = null;
      this._upperGen++;
      this._upperStopToken++;
      try { action.fadeOut(0.2); } catch { /* yoksay */ }
    }
  }

  /** Oynayan tek-seferlik jesti kes ve base'e dön (dur/barge-in). */
  stop() {
    this.stopUpper();
    if (this._external) {
      const a = this._external;
      this._external = null;
      this._externalGen++;
      this.animationManager?.setVRMAPlaying(false);
      try { a.fadeOut(0.2); } catch { /* yoksay */ }
    }
    if (this.baseAction) this._fadeTo(this.baseAction, 0.3, true);
  }

  /**
   * Yürümeyi KESİN bitir: harici jest varsa sustur, yürüme klibini crossfade ile
   * kapat, verilen idle tabanına dön. Hedefe varış/iptal/durdur her zaman bunu çağırır.
   */
  async stopWalk(idleUrl, { fade = 0.28 } = {}) {
    this.stopUpper();
    if (this._external) {
      const a = this._external;
      this._external = null;
      this._externalGen++;
      this.animationManager?.setVRMAPlaying(false);
      try { a.fadeOut(0.2); } catch { /* yoksay */ }
    }
    if (idleUrl) {
      try { await this.setBase(idleUrl, { fade, lockPosition: true }); } catch { /* yoksay */ }
    } else if (this.baseAction) {
      this._fadeTo(this.baseAction, fade, true);
    }
    return true;
  }

  /** Ağırlıklı crossfade. `loop` false ise tek seferliktir. */
  _fadeTo(next, dur, loop) {
    if (!next) return;
    const prev = this._activeAction;
    if (prev === next) {
      // Aynı action ise sadece yeniden başlatma yap.
      if (!loop) { next.reset(); next.setEffectiveWeight(1); next.play(); }
      return;
    }

    next.reset();
    next.enabled = true;
    next.setEffectiveTimeScale(loop ? next.getEffectiveTimeScale() : 1);
    next.setEffectiveWeight(1);
    next.play();

    if (prev && prev !== next) {
      try { prev.fadeOut(dur); } catch { /* yoksay */ }
      try { next.fadeIn(dur); } catch { next.setEffectiveWeight(1); }
    } else {
      next.setEffectiveWeight(1);
    }
    this._activeAction = next;
  }

  // ---------- kare başına tick ----------
  update(deltaTime) {
    this.mixer.update(deltaTime);
    // Base'ten SONRA: yalnız üst vücut track'lerini yazar.
    this.upperMixer.update(deltaTime);
  }
}
