import { isOff, onPool } from './bodyOff.js';
import { clamp, damp } from '../anim_util.js';
import { clientLog } from '../systemLog.js';

/**
 * InteractionController — gerçek desktop pet etkileşim katmanı.
 *
 *  • Headpat: tıklamadan kafa/kulak bölgesinde sağa-sola yumuşak gezdirme.
 *    Gözler kapanır, baş ele doğru yaslanır, affection artar.
 *  • Poke: hızlı tek tıklama. Bölgeye göre irkilme / utanma / gülme / kızma.
 *  • Mood: tekrarlı poke ve sert sallama annoyance'ı, okşama affection'ı artırır.
 *  • Tüm olaylar `/api/character-state`'e anında yazılır (sohbet hafızası).
 *
 * Raycast 70 ms throttle + yalnızca imleç hareket ettiğinde çalışır; kare
 * başına ek raycast maliyeti yoktur (60 FPS hedefi).
 */
const HEAD_REGIONS = new Set(['head', 'ear', 'cheek', 'face']);
const HEADPAT_TRAVEL = 0.12;   // NDC toplam yatay yol
const HEADPAT_IDLE = 0.50;     // s hareket durunca bitiş
const QUICK_POKE_MS = 290;
const POKE_DEDUPE_MS = 140;

// Paketteki GERÇEK okşanma tepkisi klipleri (87 klip tarandı — tools/anim_pack_list.py).
// `happy hand gesture` bir el jestidir; okşanmayla ilgisi yok, havuzdan çıkarıldı.
const PET_POOL_LOVE = [
  'animations/vrma/headpat1.vrma',              // 3.7 s — baş okşama için üretilmiş
  'animations/vrma_xr/headpat_cover.vrma',      // 4.07 s — utançla başı koruma
  'animations/vrma_xr/touch_ears.vrma',         // 4.77 s — kulaklara dokunma
];
const PET_POOL_ANGRY = [
  'animations/vrma_xr/headpat_swat.vrma',       // 3.5 s — eli itme
  'animations/vrma_xr/stop_it.vrma',            // 2.8 s — "yapma"
];
// Affection yüksekken boşta oynayan memnuniyet jestleri.
const MOOD_HAPPY_POOL = [
  'animations/vrma_gen/mixamo/Happy.vrma',      // 10 s
  'animations/vrma_gen/mixamo/Bashful.vrma',    // 11 s
];
const PET_CLIP_COOLDOWN_MS = 6000;

export class InteractionController {
  constructor({ vrm, nodes, behavior, hitTest, getState, getHeld, getGrabbed, setEmotion, playClip, playUpperBodyClip, getPosture, reportState, isBusy }) {
    this.vrm = vrm;
    this.nodes = nodes;
    this.behavior = behavior;
    this.hitTest = hitTest || (() => null);
    this.getCharState = getState || (() => 'idle');
    this.getHeld = getHeld || (() => false);
    // Sallama yalnız GERÇEKTEN elde tutulurken (düşerken değil) sayılır.
    this.getGrabbed = getGrabbed || this.getHeld;
    this._grabbedSince = 0;
    this._flips = [];
    this.setEmotion = setEmotion || (() => {});
    this.playClip = playClip || null;
    this.playUpperBodyClip = playUpperBodyClip || null;
    this.getPosture = getPosture || (() => 'standing');
    this.reportState = reportState || (() => {});
    this.isBusy = isBusy || (() => false);

    this.pointer = { x: 0, y: 0, inside: false, pressed: false, lastMove: 0, downAt: 0, downX: 0, downY: 0 };
    this.hoverRegion = null;
    this._lastRay = 0;
    this._rayPos = { x: 9, y: 9 };
    this.pat = {
      active: false, t: 0, travel: 0, vertical: 0, lastX: 0, lastY: 0,
      dir: 0, dirChanges: 0, lastMoveAt: 0, lastHeadAt: 0, strength: 0, strokes: 0,
    };
    this.pokes = 0; this.headpats = 0; this.shakes = 0;
    this.affection = 0.5;
    this.annoyance = 0.0;
    this._pokeTimes = [];
    this._lastPokeAt = 0;
    this._lastReportAt = 0;
    this._lastShakeAt = 0;
    this._lastMoodGesture = 0;
    this._lastPetClip = 0;
    this._motion = { vx: 0, vy: 0, ax: 0, ay: 0, energy: 0 };
    this._prevVx = 0;
    this._hydrate();
  }

  /** Açılışta fiziksel hafızayı character_state.json'dan geri yükle. */
  _hydrate() {
    try {
      fetch('/api/character-state', { cache: 'no-store' })
        .then((r) => r.json())
        .then((d) => {
          if (!d || typeof d !== 'object') return;
          if (Number.isFinite(Number(d.affection))) this.affection = clamp(Number(d.affection), 0, 1);
          if (Number.isFinite(Number(d.annoyance))) this.annoyance = clamp(Number(d.annoyance), 0, 1);
          const ph = d.physical || {};
          this.headpats = Math.max(0, Number(ph.headpats) || 0);
          this.pokes = Math.max(0, Number(ph.pokes) || 0);
          this.shakes = Math.max(0, Number(ph.shakes) || 0);
          clientLog('info', 'touch',
            `hydrate affection=${this.affection.toFixed(2)} annoyance=${this.annoyance.toFixed(2)} ` +
            `headpat=${this.headpats} poke=${this.pokes} mood=${this.moodLabel()}`);
        })
        .catch(() => {});
      // Faz 2: duygunun tek doğru kaynağı backend'dir (mood.json → lucy_emotion).
      fetch('/api/lucy/emotion', { cache: 'no-store' })
        .then((r) => r.json())
        .then((d) => {
          if (!d || typeof d !== 'object') return;
          if (Number.isFinite(Number(d.anger))) this.annoyance = clamp(Number(d.anger), 0, 1);
          const bondAff = { new: 0.15, friend: 0.35, close: 0.55, partner: 0.8 }[d.bond];
          if (Number.isFinite(bondAff)) this.affection = bondAff;
        })
        .catch(() => {});
    } catch (e) { /* yoksay */ }
  }

  // ---------- dış girdiler ----------
  setCursor(x, y, inside = true, pressed = false) {
    const nx = clamp(Number(x) || 0, -1, 1);
    const ny = clamp(Number(y) || 0, -1, 1);
    const now = performance.now();
    const wasPressed = this.pointer.pressed;
    const wasInside = this.pointer.inside;
    if (!wasInside && inside) {
      // Pencereye yeni giriş: teleport sıçraması headpat sayılmasın.
      this.pat.travel = 0;
      this.pat.vertical = 0;
      this.pat.dir = 0;
      this.pat.dirChanges = 0;
      this.pat.lastX = nx;
      this.pat.lastY = ny;
      this.pat.lastMoveAt = now;
    }
    this.pointer.x = nx;
    this.pointer.y = ny;
    this.pointer.inside = !!inside;
    this.pointer.pressed = !!pressed;
    if (inside) this.pointer.lastMove = now;
    if (!wasPressed && pressed) {
      this.pointer.downAt = now;
      this.pointer.downX = nx;
      this.pointer.downY = ny;
    } else if (wasPressed && !pressed) {
      const heldMs = now - this.pointer.downAt;
      const moved = Math.hypot(nx - this.pointer.downX, ny - this.pointer.downY);
      if (heldMs > 0 && heldMs <= QUICK_POKE_MS && moved < 0.035 && inside) this.pokeAt(nx, ny);
    }
  }

  setPointer(pressed) {
    const now = performance.now();
    if (pressed && !this.pointer.pressed) {
      this.pointer.downAt = now;
      this.pointer.downX = this.pointer.x;
      this.pointer.downY = this.pointer.y;
    }
    this.pointer.pressed = !!pressed;
  }

  /** Pencere hız/ivmesi → sert sallama annoyance'ı. */
  setMotion(vx, vy, ax, ay, energy) {
    this._motion.vx = Number(vx) || 0;
    this._motion.vy = Number(vy) || 0;
    this._motion.ax = Number(ax) || 0;
    this._motion.ay = Number(ay) || 0;
    this._motion.energy = Number(energy) || 0;
    const now = performance.now();
    // Tutma başlangıcındaki tek hız sıçraması (0 → sürükleme hızı) ve düşüş/iniş sallama DEĞİLDİR
    // (canlı test 2026-11-18: her tutuş "harsh shake" sayılıyordu). Şart: gerçekten tutuluyor,
    // ilk 400 ms geçti, 1.2 sn içinde en az 3 hızlı yön değişimi.
    if (!this.getGrabbed()) { this._grabbedSince = 0; this._flips.length = 0; return; }
    if (!this._grabbedSince) this._grabbedSince = now;
    const a = Math.hypot(this._motion.ax, this._motion.ay);
    const flip = Math.sign(this._motion.vx) !== 0 && Math.sign(this._prevVx) !== 0
      && Math.sign(this._motion.vx) !== Math.sign(this._prevVx);
    this._prevVx = this._motion.vx;
    if (now - this._grabbedSince < 400) return;
    if (flip && Math.abs(this._motion.vx) > 600) this._flips.push(now);
    while (this._flips.length && now - this._flips[0] > 1200) this._flips.shift();
    if (now - this._lastShakeAt > 1100 && this._flips.length >= 3) {
      this._lastShakeAt = now;
      this._flips.length = 0;
      this.shakes++;
      const add = clamp(0.05 + a / 60000, 0.05, 0.16);
      this.annoyance = clamp(this.annoyance + add, 0, 1);
      clientLog('info', 'mood',
        `harsh shake |a|=${a.toFixed(0)} vx=${this._motion.vx.toFixed(0)} ` +
        `annoyance=${this.annoyance.toFixed(2)} mood=${this.moodLabel()}`);
      this.report('shake', 'body', clamp(a / 9000, 0.2, 1));
    }
  }

// ---------- kare başına ----------
  tick(dt, ctx = {}) {
    const state = ctx.state || this.getCharState();
    const held = ctx.held !== undefined ? !!ctx.held : !!this.getHeld();
    const posture = ctx.posture !== undefined ? !!ctx.posture : !!ctx.sitting;
    const now = performance.now();

    if (held) {
      if (this.pat.active) this._endHeadpat('held');
      this._decay(dt);
      return;
    }

    // Raycast yalnızca imleç içeride + hareket ettiyse, en fazla ~11 Hz.
    // (70 ms → 90 ms: okşama sırasında CPU'yu rahatlatır, algı fark edilmez.)
    if (this.pointer.inside && (now - this._lastRay) > 90) {
      const moved = Math.hypot(this.pointer.x - this._rayPos.x, this.pointer.y - this._rayPos.y);
      if (moved > 0.0035) {
        this._lastRay = now;
        this._rayPos.x = this.pointer.x;
        this._rayPos.y = this.pointer.y;
        let hit = null;
        try { hit = this.hitTest(this.pointer.x, this.pointer.y); } catch (e) { hit = null; }
        this.hoverRegion = hit && hit.region ? hit.region : null;
      }
    } else if (!this.pointer.inside) {
      this.hoverRegion = null;
    }

    this._headpat(dt, state, held);
    this._decay(dt);
    this._moodGesture(now, state, held, !!ctx.sitting);
  }

  _headpat(dt, state, held) {
    const p = this.pat;
    const now = performance.now();
    const onHead = this.hoverRegion && HEAD_REGIONS.has(this.hoverRegion);
    const canPat = onHead && !this.pointer.pressed && !held
      && (state === 'idle' || state === 'listening');

    if (canPat) {
      p.lastHeadAt = now;
      const dx = this.pointer.x - p.lastX;
      const dy = this.pointer.y - p.lastY;
      if (Math.abs(dx) > 0.0015) {
        p.travel += Math.abs(dx);
        p.vertical += Math.abs(dy);
        const dir = Math.sign(dx);
        if (dir !== 0 && p.dir !== 0 && dir !== p.dir && Math.abs(dx) > 0.004) {
          p.dirChanges++;
          p.strokes++;
        }
        if (dir !== 0) p.dir = dir;
        p.lastMoveAt = now;
      }
      p.lastX = this.pointer.x;
      p.lastY = this.pointer.y;
      if (!p.active) {
        const horizontal = p.travel > HEADPAT_TRAVEL && p.dirChanges >= 1
          && p.travel > p.vertical * 1.15;
        if (horizontal) this._startHeadpat();
      }
    } else if (p.active && (now - p.lastHeadAt) > 250) {
      this._endHeadpat('leave');
    }

    if (p.active) {
      p.t += dt;
      p.strength = clamp(p.travel / 0.42, 0.35, 1);
      if (now - p.lastMoveAt > HEADPAT_IDLE * 1000) this._endHeadpat('idle');
      else if (this.behavior && typeof this.behavior.headpat === 'function') {
        this.behavior.headpat(p.strength);
      }
      if (p.t > 0.5 && Math.floor(p.t * 2) !== Math.floor((p.t - dt) * 2)) {
        this.affection = clamp(this.affection + 0.012, 0, 1);
        this.annoyance = clamp(this.annoyance - 0.006, 0, 1);
      }
    }

    // Baş bölgesi dışına çıkınca birikimi yavaşça sıfırla.
    if (!p.active && !onHead) {
      p.travel = Math.max(0, p.travel - dt * 0.35);
      p.vertical = Math.max(0, p.vertical - dt * 0.35);
      if (p.travel < 0.02) { p.dir = 0; p.dirChanges = 0; p.strokes = 0; }
    }
  }

  _startHeadpat() {
    const p = this.pat;
    if (p.active) return;
    p.active = true;
    p.t = 0;
    p.strokes = 0;
    p.dirChanges = 0;
    p.lastMoveAt = performance.now();
    p.lastHeadAt = p.lastMoveAt;
    this.headpats++;
    this.affection = clamp(this.affection + 0.06, 0, 1);
    this.setEmotion('relaxed', 2400);
    if (this.behavior && typeof this.behavior.headpat === 'function') this.behavior.headpat(0.8);
    this._pettingClip();
    clientLog('info', 'touch',
      `headpat start region=${this.hoverRegion} travel=${p.travel.toFixed(2)} ` +
      `affection=${this.affection.toFixed(2)} mood=${this.moodLabel()}`);
    this.report('headpat', this.hoverRegion || 'head', 0.6);
  }

  _endHeadpat(reason) {
    const p = this.pat;
    if (!p.active) return;
    p.active = false;
    this.affection = clamp(this.affection + 0.04, 0, 1);
    clientLog('info', 'touch',
      `headpat end reason=${reason} strokes=${p.strokes + p.dirChanges} ` +
      `affection=${this.affection.toFixed(2)} mood=${this.moodLabel()}`);
    this.report('headpat_end', this.hoverRegion || 'head', 1.0);
    p.travel = 0;
    p.vertical = 0;
    p.dir = 0;
    p.dirChanges = 0;
    p.strokes = 0;
  }

  /**
   * Okşanmaya GERÇEK tepki klibi oynat (paketteki headpat* klipleri).
   * Eskiden `happy hand gesture` (el jesti) oynuyordu; artık baş eğme/utanma/
   * kulak klipleri seçilir. 6 sn cooldown ile her okşamada klip spam'i olmaz.
   */
  _pettingClip() {
    if ((!this.playClip && !this.playUpperBodyClip) || this.isBusy()) return;
    const now = performance.now();
    if (now - this._lastPetClip < PET_CLIP_COOLDOWN_MS) return;
    this._lastPetClip = now;
    const pool = onPool(this.annoyance > 0.55 ? PET_POOL_ANGRY : PET_POOL_LOVE);   // config/body_off.json
    if (!pool.length) return;
    const url = pool[Math.floor(Math.random() * pool.length)];
    const seated = ['sitting', 'ledge_sitting', 'lying_side', 'sleeping', 'sulking']
      .includes(String(this.getPosture?.() || ''));
    const play = seated && this.playUpperBodyClip ? this.playUpperBodyClip : this.playClip;
    clientLog('info', 'touch',
      `petting clip → ${url.split('/').pop()} (posture=${this.getPosture?.() || '?'} ` +
      `affection=${this.affection.toFixed(2)} annoyance=${this.annoyance.toFixed(2)})`);
    try { Promise.resolve(play(url)).catch(() => {}); } catch (e) { /* yoksay */ }
  }

// ---------- poke ----------
  pokeAt(nx, ny) {
    let hit = null;
    try { hit = this.hitTest(nx, ny); } catch (e) { hit = null; }
    if (!hit || !hit.region) return null;
    return this.poke(hit.region);
  }

  poke(region) {
    const now = performance.now();
    if (now - this._lastPokeAt < POKE_DEDUPE_MS) return null;
    this._lastPokeAt = now;
    const r = String(region || 'other');
    this._pokeTimes.push(now);
    while (this._pokeTimes.length && now - this._pokeTimes[0] > 3000) this._pokeTimes.shift();
    const streak = this._pokeTimes.length;
    this.pokes++;

    this.annoyance = clamp(this.annoyance + 0.045 + Math.max(0, streak - 1) * 0.045, 0, 1);
    this.affection = clamp(this.affection - 0.006, 0, 1);
    if (streak >= 3) this.annoyance = clamp(this.annoyance + 0.10, 0, 1);

    if (this.behavior && typeof this.behavior.poke === 'function') this.behavior.poke(r);
    let emo = 'happy';
    if (r === 'head') emo = 'surprised';
    else if (r === 'ear') emo = 'shy';
    else if (r === 'cheek') emo = 'shy';
    else if (r === 'chest') emo = this.annoyance > 0.55 ? 'angry' : 'surprised';
    else if (r === 'shoulder') emo = this.annoyance > 0.5 ? 'angry' : 'smug';
    else if (r === 'waist' || r === 'legs') emo = this.annoyance > 0.7 ? 'angry' : 'happy';
    if (this.annoyance > 0.72) emo = 'angry';
    this.setEmotion(emo, streak >= 3 ? 2800 : 1800);

    clientLog('info', 'touch',
      `poke region=${r} streak=${streak} annoyance=${this.annoyance.toFixed(2)} ` +
      `affection=${this.affection.toFixed(2)} mood=${this.moodLabel()} emotion=${emo}`);
    this.report('poke', r, clamp(0.4 + streak * 0.15, 0.4, 1));
    return { region: r, emotion: emo, annoyance: this.annoyance, streak };
  }

  _decay(dt) {
    this.affection = damp(this.affection, 0.5, 0.012, dt);
    this.annoyance = damp(this.annoyance, 0.0, 0.018, dt);
  }

  _moodGesture(now, state, held, sitting = false) {
    // A passive view (not the lead, core/body_views) mirrors the lead's mood gestures instead of picking its own.
    if (this.passive || !this.playClip || held || sitting || state !== 'idle' || this.pat.active) return;
    if (this.isBusy()) return;
    if (now - this._lastMoodGesture < 12000) return;
    if (this.annoyance > 0.62) {
      const base = 'animations/vrma_gen/mixamo/Gestures Pack Basic/';
      this._lastMoodGesture = now;
      const url = base + (Math.random() < 0.5 ? 'being cocky.vrma' : 'annoyed head shake.vrma');
      if (isOff(url)) return;   // config/body_off.json
      clientLog('info', 'mood', `annoyed posture gesture → ${url.split('/').pop()} (annoyance=${this.annoyance.toFixed(2)})`);
      try { Promise.resolve(this.playClip(url)).catch(() => {}); } catch (e) { /* yoksay */ }
    } else if (this.affection > 0.72) {
      // `happy hand gesture` el sallamadır; okşanma/memnuniyet için Happy/Bashful.
      this._lastMoodGesture = now;
      const pool = onPool(MOOD_HAPPY_POOL);   // config/body_off.json
      if (!pool.length) return;
      const url = pool[Math.floor(Math.random() * pool.length)];
      clientLog('info', 'mood', `affection gesture → ${url.split('/').pop()} (affection=${this.affection.toFixed(2)})`);
      try { Promise.resolve(this.playClip(url)).catch(() => {}); } catch (e) { /* yoksay */ }
    }
  }

// ---------- physics SONRASI eklemeler ----------
  apply(dt) {
    const neck = this.nodes && this.nodes.get('neck');
    const head = this.nodes && this.nodes.get('head');
    const p = this.pat;
    if (neck) {
      if (p.active) {
        const sx = clamp(this.pointer.x, -1, 1);
        const sy = clamp(this.pointer.y, -1, 1);
        neck.rotation.z += -sx * 0.20 * p.strength;   // başını ele doğru yasla
        neck.rotation.y += sx * 0.26 * p.strength;
        neck.rotation.x += (sy - 0.15) * 0.06 * p.strength;
      } else if (this.annoyance > 0.45) {
        const a = (this.annoyance - 0.45) / 0.55;
        neck.rotation.z += 0.055 * a;                 // hafif smug/huysuz tavır
        neck.rotation.x -= 0.035 * a;
      }
    }
    if (head && p.active) {
      head.rotation.z += -clamp(this.pointer.x, -1, 1) * 0.05 * p.strength;
      head.rotation.y += clamp(this.pointer.x, -1, 1) * 0.07 * p.strength;
    }

    if (p.active && this.vrm && this.vrm.expressionManager) {
      const em = this.vrm.expressionManager;
      try {
        const cur = (k) => { try { return Number(em.getValue(k)) || 0; } catch (e) { return 0; } };
        em.setValue('blink', Math.max(cur('blink'), 0.88 * p.strength));
        em.setValue('blush', Math.max(cur('blush'), 0.24 * p.strength));
        em.setValue('happy', Math.max(cur('happy'), 0.22 * p.strength));
        em.setValue('relaxed', Math.max(cur('relaxed'), 0.26 * p.strength));
      } catch (e) { /* yoksay */ }
    }
  }

  /** Test: gerçek headpat algısını kafanın üzerinde sentetik vuruşlarla tetikler. */
  headpatTest(ms = 1500) {
    // Kafanın en geniş olduğu NDC noktasını bul (gerçek raycast ile).
    let best = null;
    let bestCount = -1;
    for (let y = 0.86; y >= 0.50; y -= 0.03) {
      for (const cx of [0, -0.04, 0.04]) {
        let count = 0;
        for (let dx = -0.09; dx <= 0.091; dx += 0.03) {
          let hit = null;
          try { hit = this.hitTest(cx + dx, y); } catch (e) { hit = null; }
          if (hit && HEAD_REGIONS.has(hit.region)) count++;
        }
        if (count > bestCount) { best = { x: cx, y }; bestCount = count; }
      }
    }
    if (!best || bestCount < 3) {
      clientLog('warning', 'touch', 'headpat test: kafa bölgesi bulunamadı');
      return false;
    }
    const t0 = performance.now();
    this.pointer.inside = true;
    const step = () => {
      const t = (performance.now() - t0) / 1000;
      if (t * 1000 >= ms) {
        this.setCursor(best.x, best.y, true, false);
        return;
      }
      const x = best.x + Math.sin(t * Math.PI * 2 * 1.5) * 0.07;
      const y = best.y + Math.sin(t * Math.PI * 2 * 0.75) * 0.01;
      this.setCursor(x, y, true, false);
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    clientLog('info', 'touch', `headpat test başladı (${best.x.toFixed(2)},${best.y.toFixed(2)}) hits=${bestCount}`);
    return true;
  }

  // ---------- raporlama ----------
  moodLabel() {
    if (this.annoyance >= 0.75) return 'angry';
    if (this.annoyance >= 0.50) return 'annoyed';
    if (this.affection >= 0.72 && this.annoyance < 0.30) return 'happy';
    if (this.affection >= 0.62) return 'shy';
    return 'neutral';
  }

  report(kind, region, intensity) {
    try {
      this.reportState({
        physical: { kind: String(kind), region: String(region || '?'), intensity: Number((Number(intensity) || 0).toFixed(2)) },
        // Faz 2: affection/annoyance/mood artık YALNIZ backend (mood.json) tarafından
        // yönetilir; frontend tek doğru kaynağı ezmez (çelişki önlenir).
      });
    } catch (e) { /* yoksay */ }
  }

  getState() {
    return {
      hoverRegion: this.hoverRegion,
      pointer: { x: +this.pointer.x.toFixed(3), y: +this.pointer.y.toFixed(3), inside: this.pointer.inside, pressed: this.pointer.pressed },
      pat: {
        active: this.pat.active,
        strength: +this.pat.strength.toFixed(2),
        travel: +this.pat.travel.toFixed(3),
        strokes: this.pat.strokes + this.pat.dirChanges,
      },
      affection: +this.affection.toFixed(3),
      annoyance: +this.annoyance.toFixed(3),
      mood: this.moodLabel(),
      pokes: this.pokes,
      headpats: this.headpats,
      shakes: this.shakes,
      motion: {
        vx: +this._motion.vx.toFixed(0),
        vy: +this._motion.vy.toFixed(0),
        ax: +this._motion.ax.toFixed(0),
        ay: +this._motion.ay.toFixed(0),
        energy: +this._motion.energy.toFixed(3),
      },
    };
  }
}