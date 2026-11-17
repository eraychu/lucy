import * as THREE from 'three';
import { clamp, damp } from '../anim_util.js';
import { clientLog } from '../systemLog.js';

/**
 * GazeController — boştayken/dinlerken fare imlecini göz + baş ile takip eder.
 *
 * - `window.__setCursor(nx, ny, pressed, inside)` Python'dan 30 Hz gelir.
 * - Yakınlık: baş kemiğinin ekran NDC'si ile imleç arasındaki mesafe.
 * - Doğal gecikme: look hedefi λ≈4.5, karışım ağırlığı λ≈6 ile yumuşatılır.
 * - İmleç yüze çok yaklaşınca `shy` mikro-ifadesi: gözler kısılır, hafif blush.
 *
 * Kare başına yalnızca tek projeksiyon yapılır; raycast yok → 60 FPS güvenli.
 */
export class GazeController {
  constructor(vrm, nodes, anim, camera) {
    this.vrm = vrm;
    this.nodes = nodes;
    this.anim = anim;
    this.camera = camera;
    this.cursor = { x: 0, y: 0, inside: false, pressed: false, lastMove: 0 };
    this.look = { x: 0, y: 0 };
    this.weight = 0;
    this.proximity = 9;
    this.active = false;
    this.shy = 0;
    this._shyT = 0;
    this._wasShy = false;
    this._lastLog = 0;
    this._headPos = new THREE.Vector3();
    this._ndc = new THREE.Vector3();
    this.headNode = nodes.get('head') || null;
  }

  setCursor(x, y, inside = true, pressed = false) {
    // Pencere dışı da gelir (|x|,|y| > 1): bakış ekranın her yerindeki imleci izler.
    const nx = Number.isFinite(Number(x)) ? clamp(Number(x), -8, 8) : 0;
    const ny = Number.isFinite(Number(y)) ? clamp(Number(y), -8, 8) : 0;
    // Tazelik GERÇEK harekete göre: Python 30 Hz aynı konumu gönderse de hareketsizlik sayılır.
    if (Math.abs(nx - this.cursor.x) > 0.004 || Math.abs(ny - this.cursor.y) > 0.004) {
      this.cursor.lastMove = performance.now();
    }
    this.cursor.x = nx;
    this.cursor.y = ny;
    this.cursor.inside = !!inside;
    this.cursor.pressed = !!pressed;
  }

  /** anim.update'ten ÖNCE: hedefi ve ağırlığı hazırla. */
  preUpdate(dt, ctx = {}) {
    const state = ctx.state || 'idle';
    const held = !!ctx.held;
    // Boşta/dinlerken tam; düşünürken/konuşurken yarım ağırlık (göz teması), tutulurken yok.
    const stateW = held ? 0 : (state === 'idle' || state === 'listening') ? 1
      : (state === 'thinking' || state === 'speaking' || state === 'talking') ? 0.55 : 0.4;
    const fresh = (performance.now() - this.cursor.lastMove) < 6000;
    const head = this.headNode || this.nodes.get('head');
    if (!head) return;

    // Başın ekran NDC'si (kamera matrisleri önceki kareden güncel).
    try {
      head.getWorldPosition(this._headPos);
      this._ndc.copy(this._headPos).project(this.camera);
      this.proximity = Math.hypot(this.cursor.x - this._ndc.x, this.cursor.y - this._ndc.y);
    } catch (e) { this.proximity = 9; }

    // Eskiden yalnız imleç PENCERE İÇİNDE ve başa yakınken (prox<1.15) bakıyordu.
    const want = stateW > 0 && fresh;
    this.weight = damp(this.weight, want ? stateW : 0, want ? 6 : 2.5, dt);
    this.active = this.weight > 0.05;

    // Yön: imlecin BAŞA göre konumu (pencere NDC birimi), yumuşak doygunluk (tanh).
    // Ekranın uzak köşesi ≈ tam dönüş; yüze yakın küçük hareketler ince ama görünür.
    const tx = Math.tanh((this.cursor.x - this._ndc.x) * 0.85);
    const ty = Math.tanh((this.cursor.y - this._ndc.y) * 0.85);
    this.look.x = damp(this.look.x, want ? tx : 0, want ? 5 : 2, dt);
    this.look.y = damp(this.look.y, want ? ty : 0, want ? 5 : 2, dt);

    // Yüze çok yakın (pencere içinde) → utanma / göz kısma mikro-ifadesi.
    const shyNow = want && this.cursor.inside && this.proximity < 0.45;
    this._shyT = shyNow ? (this._shyT + dt) : Math.max(0, this._shyT - dt * 2.0);
    this.shy = damp(this.shy, this._shyT > 0.35 ? 1 : 0, 3.0, dt);

    if (this.anim && typeof this.anim.setGaze === 'function') {
      this.anim.setGaze(this.look.x, this.look.y, this.weight * (1 - this.shy * 0.15));
    }

    const now = performance.now();
    if (this.active && now - this._lastLog > 3000) {
      this._lastLog = now;
      clientLog('debug', 'gaze', `w=${this.weight.toFixed(2)} look=(${this.look.x.toFixed(2)},${this.look.y.toFixed(2)}) `
        + `cursor=(${this.cursor.x.toFixed(2)},${this.cursor.y.toFixed(2)}) inside=${this.cursor.inside}`);
    }
    if (this.shy > 0.5 && !this._wasShy) {
      this._wasShy = true;
      clientLog('info', 'gaze', `shy micro-expression prox=${this.proximity.toFixed(2)}`);
    } else if (this.shy < 0.2 && this._wasShy) {
      this._wasShy = false;
    }
  }

  /** anim + physics SONRASI: göz kısma / blush ifadelerini uygula. */
  postUpdate(dt) {
    if (!this.vrm || !this.vrm.expressionManager || this.shy < 0.01) return;
    const em = this.vrm.expressionManager;
    try {
      const cur = (k) => {
        try { return Number(em.getValue(k)) || 0; } catch (e) { return 0; }
      };
      em.setValue('blink', Math.max(cur('blink'), 0.58 * this.shy));
      em.setValue('blush', Math.max(cur('blush'), 0.38 * this.shy));
      em.setValue('happy', Math.max(cur('happy'), 0.16 * this.shy));
      em.setValue('relaxed', Math.max(cur('relaxed'), 0.12 * this.shy));
    } catch (e) { /* ifade yoksa yoksay */ }
  }

  getState() {
    return {
      active: this.active,
      weight: +this.weight.toFixed(3),
      proximity: +this.proximity.toFixed(3),
      shy: +this.shy.toFixed(3),
      look: { x: +this.look.x.toFixed(3), y: +this.look.y.toFixed(3) },
      cursor: { x: +this.cursor.x.toFixed(3), y: +this.cursor.y.toFixed(3), inside: this.cursor.inside },
    };
  }
}