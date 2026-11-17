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
    this.cursor.x = Number.isFinite(Number(x)) ? clamp(Number(x), -1, 1) : 0;
    this.cursor.y = Number.isFinite(Number(y)) ? clamp(Number(y), -1, 1) : 0;
    this.cursor.inside = !!inside;
    this.cursor.pressed = !!pressed;
    this.cursor.lastMove = performance.now();
  }

  /** anim.update'ten ÖNCE: hedefi ve ağırlığı hazırla. */
  preUpdate(dt, ctx = {}) {
    const state = ctx.state || 'idle';
    const held = !!ctx.held;
    const canLook = !held && (state === 'idle' || state === 'listening');
    const fresh = (performance.now() - this.cursor.lastMove) < 4000;
    const head = this.headNode || this.nodes.get('head');
    if (!head) return;

    // Başın ekran NDC'si (kamera matrisleri önceki kareden güncel).
    try {
      head.getWorldPosition(this._headPos);
      this._ndc.copy(this._headPos).project(this.camera);
      this.proximity = Math.hypot(this.cursor.x - this._ndc.x, this.cursor.y - this._ndc.y);
    } catch (e) { this.proximity = 9; }

    const near = this.cursor.inside && fresh && this.proximity < 1.15;
    const want = canLook && near;
    this.weight = damp(this.weight, want ? 1 : 0, want ? 6 : 4, dt);
    this.active = this.weight > 0.05;

    // İmleç göz hizasına göre yumuşak takip (doğal gecikme).
    const tx = clamp(this.cursor.x * 1.15, -1, 1);
    const ty = clamp((this.cursor.y - 0.15) * 0.95, -1, 1);
    this.look.x = damp(this.look.x, want ? tx : 0, 4.5, dt);
    this.look.y = damp(this.look.y, want ? ty : 0, 4.5, dt);

    // Yüze çok yakın → utanma/ göz kısma mikro-ifadesi.
    const shyNow = want && this.proximity < 0.45;
    this._shyT = shyNow ? (this._shyT + dt) : Math.max(0, this._shyT - dt * 2.0);
    this.shy = damp(this.shy, this._shyT > 0.35 ? 1 : 0, 3.0, dt);

    if (this.anim && typeof this.anim.setGaze === 'function') {
      this.anim.setGaze(this.look.x, this.look.y, this.weight * (1 - this.shy * 0.15));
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