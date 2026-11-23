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
 *
 * C5 A2 (blend-snaps): weights are driven by our own eased envelopes instead of
 * three's linear fadeIn/fadeOut (which always restart from 1 or 0 and so jump on
 * a cancel or a re-target). Every retarget starts from the action's CURRENT
 * weight, all base actions share one schedule (their sum stays 1: no rest-pose
 * gap), and the upper layer blends against the base layer's live output (not a
 * pose frozen when the gesture started).
 */

const UPPER_FADE_MIN = 0.3;
const UPPER_FADE_MAX = 0.5;
const UPPER_FADE_DEFAULT = 0.4;
// Clamp for setBaseSpeed (W1 matches walk cadence to the commanded speed).
const BASE_SPEED_MIN = 0.5;
const BASE_SPEED_MAX = 2.0;

const ease = (u) => u * u * (3 - 2 * u);   // smoothstep: zero slope at both ends

export class MovementController {
  constructor(vrm, animationManager = null) {
    this.vrm = vrm;
    this.animationManager = animationManager;

    this.mixer = new THREE.AnimationMixer(vrm.scene);
    // Üst vücut jestleri AYRI mixer'da yaşar: taban duruş (oturma/yürüme)
    // hiç fade-out olmaz, yalnız omuz/kol/göğüs/baş track'leri üstüne biner.
    this.upperMixer = new THREE.AnimationMixer(vrm.scene);
    this._upperAction = null;
    this._upperClipCache = new Map();
    this._upperDone = new Map();   // upper action -> resolve() of its playUpperBodyOnce
    this._upperOut = new Map();    // upper action -> its fade-out duration

    this.baseUrl = null;
    this.baseAction = null;
    this._activeAction = null;
    this._external = null;
    this._externalGen = 0;
    this._externalBack = 0.3;      // fade back to base, started before the one-shot ends

    this._clipCache = new Map();   // url -> raw THREE.AnimationClip
    this._baseClipCache = new Map(); // url -> root-motion-stripped clip (one action per url)

    // Envelopes: action -> {from, to, t, dur}. Base actions live in _baseActs.
    this._baseFades = new Map();
    this._upperFades = new Map();
    this._baseActs = new Set();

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
    if (lockPosition) {
      // Cached so the same url maps to the same action: re-selecting the running
      // base keeps its time (no restart) and fades continue from its weight.
      let stripped = this._baseClipCache.get(url);
      if (!stripped) {
        stripped = stripRootMotionFromClip(clip, this.vrm);
        this._baseClipCache.set(url, stripped);
      }
      clip = stripped;
    }
    const action = this.mixer.clipAction(clip);
    action.loop = THREE.LoopRepeat;
    action.clampWhenFinished = false;
    action.setEffectiveTimeScale(speed);
    // Weight is left to the envelope (_fadeTo); forcing 1 here would jump an
    // action that is still fading.
    return action;
  }

  /** Base animasyonu (idle/walk/run) ayarla ve yumuşak geçiş yap. */
  async setBase(url, { fade = this.crossFadeDuration, speed = 1, lockPosition = false } = {}) {
    // Latest request wins: a clip that finishes loading after a newer setBase (a stop while the first walk clip
    // loads) must not become the base, or she walks in place while stopped (C5 R1).
    this._baseGen = (this._baseGen || 0) + 1;
    const gen = this._baseGen;
    const action = await this._loadBaseAction(url, speed, lockPosition);
    if (gen !== this._baseGen) return this.baseAction;
    this.baseUrl = url;
    this.baseAction = action;
    if (!this._external) this._fadeTo(action, fade, true);
    return action;
  }

  /**
   * Base loop playback rate (W1: walk cadence vs commanded speed). Clamped to
   * [0.5, 2.0]; returns the applied rate. setBase() sets its own `speed` again.
   */
  setBaseSpeed(k) {
    const n = Number(k);
    const v = Math.min(BASE_SPEED_MAX, Math.max(BASE_SPEED_MIN, Number.isFinite(n) ? n : 1));
    if (this.baseAction) this.baseAction.setEffectiveTimeScale(v);
    return v;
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

    this._fadeTo(action, fade, false, true);
    this._external = action;
    const gen = ++this._externalGen;
    this.animationManager?.setVRMAPlaying(true);

    return new Promise((resolve) => {
      const onFin = (e) => {
        if (e.action !== action) return;
        this.mixer.removeEventListener('finished', onFin);
        // Normally update() already started the return before the end.
        if (gen === this._externalGen && this._external === action) this._returnToBase();
        resolve(true);
      };
      this.mixer.addEventListener('finished', onFin);
    });
  }

  /** The one-shot is over (or ending): hand the body back to the base loop. */
  _returnToBase(fade = this._externalBack) {
    this._external = null;
    this.animationManager?.setVRMAPlaying(false);
    if (this.baseAction) this._fadeTo(this.baseAction, fade, true);
  }

  /**
   * Üst vücut jesti oynat: alt vücut track'leri filtrelenir, taban action
   * (Sitting_idle / Walking / Idle) bozulmadan kalır. Otururken konuşunca
   * karakterin ayağa kalkmasını engelleyen ana kilit budur.
   * Fades in and out (0.3-0.5 s, eased) over the base's live pose; the fade-out
   * starts before the clip ends so the motion never freezes on its last frame.
   */
  async playUpperBodyOnce(url, { fade = UPPER_FADE_DEFAULT } = {}) {
    let clip = this._upperClipCache.get(url);
    if (!clip) {
      const raw = await this._getClip(url);
      if (!raw) return false;
      clip = stripLowerBodyFromClip(raw, this.vrm);
      if (!clip) return false;
      this._upperClipCache.set(url, clip);
    }
    const action = this.upperMixer.clipAction(clip);
    // No restart: the same gesture already on screen keeps going; if it is still
    // fading out, resetting it would jump its time, so skip this one.
    if (this._upperDone.has(action)) return false;

    const f = Math.min(UPPER_FADE_MAX, Math.max(UPPER_FADE_MIN, Number(fade) || UPPER_FADE_DEFAULT));
    const dur = clip.duration || 0;
    const fin = dur > 0 ? Math.min(f, dur / 3) : f;

    const prev = this._upperAction;
    if (prev && prev !== action) this._retarget(this._upperFades, prev, 0, this._upperOut.get(prev) || fin);

    action.reset();
    action.loop = THREE.LoopOnce;
    action.clampWhenFinished = true;
    action.enabled = true;
    action.setEffectiveTimeScale(1);
    action.setEffectiveWeight(0);
    action.play();
    this._retarget(this._upperFades, action, 1, fin);
    this._upperAction = action;
    this._upperOut.set(action, fin);
    return new Promise((resolve) => { this._upperDone.set(action, resolve); });
  }

  /** Oynayan üst vücut jestini kes (base action'a dokunmaz). */
  stopUpper(fade = UPPER_FADE_MIN) {
    if (this._upperAction) {
      const action = this._upperAction;
      this._upperAction = null;
      this._retarget(this._upperFades, action, 0, fade);
    }
  }

  /** Oynayan tek-seferlik jesti kes ve base'e dön (dur/barge-in). */
  stop() {
    this.stopUpper();
    if (this._external) {
      this._externalGen++;
      if (this.baseAction) this._returnToBase(0.3);
      else {
        const a = this._external;
        this._external = null;
        this.animationManager?.setVRMAPlaying(false);
        this._retarget(this._baseFades, a, 0, 0.3);
      }
    }
  }

  /**
   * Yürümeyi KESİN bitir: harici jest varsa sustur, yürüme klibini crossfade ile
   * kapat, verilen idle tabanına dön. Hedefe varış/iptal/durdur her zaman bunu çağırır.
   */
  async stopWalk(idleUrl, { fade = 0.28 } = {}) {
    this.stopUpper();
    if (this._external) {
      this._externalGen++;
      // Back to the current base right away (no gap while the idle clip loads).
      this._returnToBase(fade);
    }
    if (idleUrl) {
      try { await this.setBase(idleUrl, { fade, lockPosition: true }); } catch { /* yoksay */ }
    } else if (this.baseAction) {
      this._fadeTo(this.baseAction, fade, true);
    }
    return true;
  }

  // ---------- weight envelopes ----------

  /** Current contribution of an action (0 when it is not scheduled). */
  _weightOf(action) {
    return action.isScheduled() && action.enabled ? action.getEffectiveWeight() : 0;
  }

  /** Move an action's weight to `to` over `dur`, starting from where it is now. */
  _retarget(fades, action, to, dur) {
    const from = this._weightOf(action);
    if (!(dur > 0) || Math.abs(from - to) < 1e-4) {
      fades.delete(action);
      this._settle(fades, action, to);
      return;
    }
    fades.set(action, { from, to, t: 0, dur });
  }

  /** An envelope reached its end. */
  _settle(fades, action, w) {
    action.setEffectiveWeight(w);
    if (w > 0) return;
    action.stop();   // frees the bindings; the upper layer's origin is the live base pose
    if (fades === this._baseFades) {
      this._baseActs.delete(action);
    } else {
      this._upperOut.delete(action);
      const done = this._upperDone.get(action);
      this._upperDone.delete(action);
      if (this._upperAction === action) this._upperAction = null;
      if (done) done(true);
    }
  }

  _stepFades(fades, dt) {
    for (const [action, f] of fades) {
      f.t += dt;
      const u = Math.min(1, f.t / f.dur);
      const w = f.from + (f.to - f.from) * ease(u);
      if (u >= 1) {
        fades.delete(action);
        this._settle(fades, action, f.to);
      } else {
        action.setEffectiveWeight(w);
      }
    }
  }

  /**
   * Base crossfade: `next` goes to 1 and every other base action to 0 on one
   * shared eased schedule, each from its current weight, so the sum stays 1.
   * `fresh`: the caller already reset a one-shot; otherwise a loop that is still
   * contributing keeps its time (no restart).
   */
  _fadeTo(next, dur, loop, fresh = false) {
    if (!next) return;
    const contributing = this._weightOf(next) > 0;
    if (!contributing && !fresh) next.reset();
    if (!contributing) next.setEffectiveWeight(0);
    next.enabled = true;
    if (!loop) next.setEffectiveTimeScale(1);
    next.play();
    this._baseActs.add(next);
    for (const a of [...this._baseActs]) {
      if (a !== next) this._retarget(this._baseFades, a, 0, dur);
    }
    this._retarget(this._baseFades, next, 1, dur);
    this._activeAction = next;
  }

  /**
   * Make the upper layer blend against the base layer's output of THIS frame.
   * three's PropertyMixer mixes (1 - weight) of its saved "original" value, which
   * for a second mixer is the pose frozen when the gesture started; we copy the
   * base mixer's latest accumulated value into it instead. The upper binding is
   * also forced to write (its change check would otherwise skip a frame where the
   * base moved but the blend did not). Relies on three r180 mixer internals;
   * without them the old behaviour stays.
   */
  _syncUpperOrigins() {
    const um = this.upperMixer, bm = this.mixer;
    const n = um._nActiveBindings | 0;
    const byRoot = bm._bindingsByRootAndName;
    if (!n || !um._bindings || !byRoot) return;
    const bAccu = bm._accuIndex | 0;
    const uOther = um._accuIndex | 0;   // upper writes into accu (this ^ 1) next update
    for (let i = 0; i < n; i++) {
      const u = um._bindings[i];
      const pb = u && u.binding;
      if (!pb || !pb.rootNode || !pb.path) continue;
      const map = byRoot[pb.rootNode.uuid];
      const b = map && map[pb.path];
      if (!b || b._cacheIndex === null || b._cacheIndex >= bm._nActiveBindings) continue;
      const s = u.valueSize;
      if (b.valueSize !== s) continue;
      const ub = u.buffer, bb = b.buffer;
      const src = (bAccu + 1) * s, dst = u._origIndex * s, oth = (uOther + 1) * s;
      for (let k = 0; k < s; k++) {
        ub[dst + k] = bb[src + k];
        ub[oth + k] = NaN;
      }
    }
  }

  // ---------- kare başına tick ----------
  update(deltaTime) {
    const dt = Math.max(0, deltaTime || 0);
    const ex = this._external;
    if (ex && ex.loop === THREE.LoopOnce) {
      const ts = Math.abs(ex.getEffectiveTimeScale()) || 1;
      const rem = (ex.getClip().duration - ex.time) / ts;
      if (rem <= this._externalBack) this._returnToBase();
    }
    const up = this._upperAction;
    if (up) {
      const out = this._upperOut.get(up) || UPPER_FADE_MIN;
      if (up.getClip().duration - up.time <= out) this.stopUpper(out);
    }
    this._stepFades(this._baseFades, dt);
    this.mixer.update(dt);
    // Base'ten SONRA: yalnız üst vücut track'lerini yazar.
    try { this._syncUpperOrigins(); } catch { /* old blending */ }
    this._stepFades(this._upperFades, dt);
    this.upperMixer.update(dt);
  }
}
