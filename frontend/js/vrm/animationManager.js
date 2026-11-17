import * as THREE from 'three';
import { rand } from '../anim_util.js';

/**
 * AnimationManager — Riko'nun client/animation/animationManager.js dosyasının
 * BİREBİR portu (yalnızca baş/boyun/göz/blink üst gövde katmanı).
 *
 * Gövde/bacak/kol animasyonu MovementController'ın mixer'ındadır. Bu sınıf her
 * karede neck rotasyonunu (ve göz lookAt hedefini) mixer'ın üzerine yazar; Riko
 * da tam olarak böyle çalışır: gövde klipten, baş/göz prosedürel.
 *
 * Durum davranışları (idle/listening/thinking/talking) ve fizik tabanlı baş
 * hareketi Riko'nun kaynak değerleriyle aynıdır.
 */
const STATE_ALIAS = { speaking: 'talking', watching: 'idle', acting: 'idle' };

export class AnimationManager {
  constructor(vrm) {
    this.vrm = vrm;
    this.state = 'idle';
    this.previousState = 'idle';
    this.stateTimer = 0;

    // Geçiş / hareket kilidi
    this.isTransitioning = false;
    this.transitionTimer = 0;
    this.movementLocked = false;
    this.movementLockTimer = 0;
    this.transitionLockDuration = 0.5;

    // Baş (radyan) + hız
    this.headTimer = 0;
    this.eyeTimer = 0;
    this.eyeLeadTimer = 0;
    this._pendingHeadTarget = null;
    this.headTgt = { x: 0, y: 0, z: 0 };
    this.headCur = { x: 0, y: 0, z: 0 };
    this.headVelocity = { x: 0, y: 0, z: 0 };

    // Durum alt-durumları
    this.idleLookingAtUser = false;
    this.idleLookAtUserTimer = 0;
    this.listeningSideLook = false;
    this.listeningSideLookTimer = 0;
    this.listeningSideDirection = 1;
    this.thinkingLookingAtUser = false;
    this.thinkingLookAtUserTimer = 0;
    this.talkingNodPhase = 0;
    this.talkingCurrentNodFreq = 2.0;
    this.talkingCurrentNodIntensity = 0.2;
    this.talkingNextNodChange = 0;

    // Göz kırpma
    this.blinkTimer = 0;
    this.nextBlink = 0;
    this.blinkVal = 0;

    // Harici klip / lip-sync bayrakları
    this.isVRMAPlaying = false;
    this.isMixamoPlaying = false;
    this.isPlaying = false;

    // Bakış
    this.eyeTgtPos = new THREE.Vector3(0, 0, 5);
    this.eyeLookAtTarget = null;
    this.eyeBaseY = 1.35;
    this._eyeTmp = new THREE.Vector3();
    this.mouse = { x: 0, y: 0 };
    // Harici bakış (GazeController): imleç takibi + doğal gecikme.
    this.gazeX = 0;
    this.gazeY = 0;
    this.gazeWeight = 0;
    this._gazeHead = null;

    // Riko config'i (birebir)
    this.config = {
      headNod: 0.2,
      headTurn: 0.13,
      headTilt: 0.15,
      blinkMin: 0.5, blinkMax: 3.0, blinkSpeed: 8.0,
      transitionLockDuration: 0.5,
      transitionEaseSpeed: 0.08,
      headAcceleration: 0.005,
      headDamping: 0.88,
      stateAcceleration: { idle: 1.0, listening: 5.0, thinking: 1.8, talking: 1.5 },
      stateConfig: {
        idle: {
          lookDuration: 3.0, lookChangeChance: 0.3,
          headRangeX: 0.25, headRangeY: 0.75, headRangeZ: 0.18,
          eyeRange: 7.0,
          lookAtUserChance: 0.35, lookAtUserDurationMin: 1.5, lookAtUserDurationMax: 3.5,
          lookAtUserEyeReset: true,
        },
        listening: {
          nodIntensity: 0.15, nodCount: 2, nodDuration: 2.0, nodsChance: 0.3,
          eyeRange: 5.0,
          sideLookChance: 0.15, sideLookDurationMin: 1.0, sideLookDurationMax: 3.0,
          sideLookHeadTurn: 0.15, sideLookEyeRange: 4.0, focusOnUser: true,
        },
        thinking: {
          lookDuration: 1.5, lookChangeChance: 0.35,
          headRangeX: 0.12, headRangeY: 0.25, headRangeZ: 0.12,
          eyeRange: 6.0, lookUpBias: 0.6,
          eyeLeadTime: 0.1, eyeLeadAmount: 1.1, eyeHeadSync: 0.8,
          lookAtUserChance: 0.3, lookAtUserDurationMin: 1.0, lookAtUserDurationMax: 2.0,
        },
        talking: {
          nodIntensity: 0.4, nodFrequency: 1.4, nodVariation: 0.6,
          occasionalTurn: 0.2, eyeRange: 6.0,
          nodIntensityVariation: 0.1, nodFrequencyVariation: 0.1, nodChangeInterval: 1.5,
          tiltChance: 0.25, tiltIntensity: 0.08, tiltDuration: 1.2,
        },
      },
    };

    this._setupNeck();
    this._setupEye();
  }

  _setupNeck() {
    try {
      this.neck = this.vrm.humanoid?.getNormalizedBoneNode('neck') || null;
      const head = this.vrm.humanoid?.getNormalizedBoneNode('head');
      if (head) {
        const p = new THREE.Vector3();
        head.getWorldPosition(p);
        const local = this.vrm.scene.worldToLocal(p.clone());
        if (Number.isFinite(local.y) && local.y > 0.3) this.eyeBaseY = local.y;
      }
    } catch (e) {
      this.neck = this.vrm.humanoid?.getNormalizedBoneNode('neck') || null;
    }
  }

  _setupEye() {
    try {
      this.eyeLookAtTarget = new THREE.Object3D();
      this.eyeLookAtTarget.position.set(0, this.eyeBaseY, 5);
      this.vrm.scene.add(this.eyeLookAtTarget);
      if (this.vrm.lookAt) this.vrm.lookAt.target = this.eyeLookAtTarget;
    } catch (e) {
      this.eyeLookAtTarget = null;
    }
  }

  // ---------- dış API ----------
  setState(state) {
    const next = STATE_ALIAS[state] || state;
    if (!this.config.stateConfig[next] || next === this.state) return;
    this.previousState = this.state;
    this.state = next;
    this.stateTimer = 0;
    this.isTransitioning = true;
    this.transitionTimer = 0;
    this.listeningSideLook = false;
    this.idleLookingAtUser = false;
    this.thinkingLookingAtUser = false;
    this.talkingNextNodChange = 0;
    console.log(`[anim] durum: ${this.previousState} → ${next}`);
  }

  setMovementLockDuration(d) { this.transitionLockDuration = Math.max(0, d); }
  setVRMAPlaying(v) { this.isVRMAPlaying = !!v; }
  setMixamoPlaying(v) { this.isMixamoPlaying = !!v; }
  play() { this.isPlaying = true; }
  stop() { this.isPlaying = false; }
  setMouse(x, y) { this.mouse.x = x; this.mouse.y = y; }   // Riko başı fareyle sürmez; uyum için saklanır
  /** GazeController → imleç takibi (-1..1) ve karışım ağırlığı (0..1). */
  setGaze(x, y, w) {
    this.gazeX = Math.max(-1, Math.min(1, Number(x) || 0));
    this.gazeY = Math.max(-1, Math.min(1, Number(y) || 0));
    this.gazeWeight = Math.max(0, Math.min(1, Number(w) || 0));
  }
  get externalActive() { return this.isVRMAPlaying || this.isMixamoPlaying; }

  // ---------- fizik yardımcıları (Riko birebir) ----------
  smoothEase(current, target, velocity, acceleration, damping, deltaTime) {
    const diff = target - current;
    const force = diff * acceleration;
    const newVelocity = (velocity + force) * damping;
    const newValue = current + newVelocity * deltaTime * 60;
    return { value: newValue, velocity: newVelocity };
  }

  updateHeadWithPhysics(deltaTime) {
    const stateMultiplier = this.config.stateAcceleration[this.state] || 1.0;
    const acc = this.config.headAcceleration * stateMultiplier;
    const damping = this.config.headDamping;
    const x = this.smoothEase(this.headCur.x, this.headTgt.x, this.headVelocity.x, acc, damping, deltaTime);
    const y = this.smoothEase(this.headCur.y, this.headTgt.y, this.headVelocity.y, acc, damping, deltaTime);
    const z = this.smoothEase(this.headCur.z, this.headTgt.z, this.headVelocity.z, acc, damping, deltaTime);
    this.headCur.x = x.value; this.headCur.y = y.value; this.headCur.z = z.value;
    this.headVelocity.x = x.velocity; this.headVelocity.y = y.velocity; this.headVelocity.z = z.velocity;
  }

  centerHead(deltaTime, easeSpeed = 0.04) {
    this.headCur.x += (0 - this.headCur.x) * easeSpeed;
    this.headCur.y += (0 - this.headCur.y) * easeSpeed;
    this.headCur.z += (0 - this.headCur.z) * easeSpeed;
    this.headVelocity.x *= 0.9;
    this.headVelocity.y *= 0.9;
    this.headVelocity.z *= 0.9;
    this.eyeTgtPos.set(0, 0, 5);
    this._applyEyeLerp(easeSpeed * 1.5);
    const threshold = 0.02;
    return Math.abs(this.headCur.x) < threshold
      && Math.abs(this.headCur.y) < threshold
      && Math.abs(this.headCur.z) < threshold;
  }

  /** Bakışın baş kemiği payı: tüm katmanlar yazdıktan sonra (vrm.update öncesi) EKLENİR. */
  applyGazeHead(head) {
    if (!head) return;
    const r = head.rotation;
    // Bu kare hiçbir katman başı yeniden yazmadıysa önceki karenin payı hâlâ üstündedir:
    // önce onu geri al ki ekleme birikip baş giderek dönmesin.
    const prev = this._gazeHeadPrev;
    if (prev && Math.abs(r.x - prev.rx) < 1e-6 && Math.abs(r.y - prev.ry) < 1e-6 && Math.abs(r.z - prev.rz) < 1e-6) {
      r.x -= prev.gx; r.y -= prev.gy; r.z -= prev.gz;
    }
    const g = this._gazeHeadBone;
    if (!g) { this._gazeHeadPrev = null; return; }
    r.x += g.x; r.y += g.y; r.z += g.z;
    this._gazeHeadPrev = { rx: r.x, ry: r.y, rz: r.z, gx: g.x, gy: g.y, gz: g.z };
  }

  _applyEyeLerp(factor) {
    if (!this.eyeLookAtTarget) return;
    this._eyeTmp.set(this.eyeTgtPos.x, this.eyeBaseY + this.eyeTgtPos.y, this.eyeTgtPos.z);
    this.eyeLookAtTarget.position.lerp(this._eyeTmp, factor);
  }

  // ---------- IDLE ----------
  updateIdleState(deltaTime, cfg) {
    this.headTimer += deltaTime;
    this.eyeTimer += deltaTime;

    if (this.idleLookingAtUser) {
      this.idleLookAtUserTimer -= deltaTime;
      if (this.idleLookAtUserTimer <= 0) { this.idleLookingAtUser = false; this.headTimer = 0; }
    } else if (this.headTimer > cfg.lookDuration) {
      if (Math.random() < cfg.lookAtUserChance) {
        this.idleLookingAtUser = true;
        this.idleLookAtUserTimer = rand(cfg.lookAtUserDurationMin, cfg.lookAtUserDurationMax);
        this.headTgt.x = 0; this.headTgt.y = 0; this.headTgt.z = 0;
        if (cfg.lookAtUserEyeReset) this.eyeTgtPos.set(0, 0, 5);
        this.headTimer = 0;
      } else if (Math.random() < cfg.lookChangeChance) {
        const angle = Math.random() * Math.PI * 2;
        const rm = 0.6 + Math.random() * 0.4;
        this.headTgt.x = Math.sin(angle) * cfg.headRangeX * rm;
        this.headTgt.y = Math.cos(angle) * cfg.headRangeY * rm;
        this.headTgt.z = rand(-cfg.headRangeZ, cfg.headRangeZ) * rm;
        this.eyeTgtPos.x = Math.sin(angle) * cfg.eyeRange;
        this.eyeTgtPos.y = Math.cos(angle) * cfg.eyeRange * 0.4;
        this.eyeTgtPos.z = 5 + Math.cos(angle) * 1.5;
        this.headTimer = 0;
      }
    }

    this.updateHeadWithPhysics(deltaTime);
    this._applyEyeLerp(0.025);
  }

  // ---------- LISTENING ----------
  updateListeningState(deltaTime, cfg) {
    this.headTimer += deltaTime;
    this.eyeTimer += deltaTime;

    if (this.listeningSideLook) {
      this.listeningSideLookTimer -= deltaTime;
      if (this.listeningSideLookTimer <= 0) {
        this.listeningSideLook = false;
        this.headTgt.y = 0;
        this.eyeTgtPos.set(0, 0, 5);
      }
    } else if (Math.random() < cfg.sideLookChance * deltaTime) {
      this.listeningSideLook = true;
      this.listeningSideLookTimer = rand(cfg.sideLookDurationMin, cfg.sideLookDurationMax);
      this.listeningSideDirection = Math.random() < 0.5 ? -1 : 1;
      this.headTgt.y = cfg.sideLookHeadTurn * this.listeningSideDirection;
      this.eyeTgtPos.x = cfg.sideLookEyeRange * this.listeningSideDirection;
      this.eyeTgtPos.y = 0;
      this.eyeTgtPos.z = 5;
    }

    const nodCycleDuration = 2.5;
    const nodActivePortion = 0.4;
    const cyclePhase = (this.stateTimer % nodCycleDuration) / nodCycleDuration;
    if (!this.listeningSideLook) {
      if (cyclePhase < nodActivePortion) {
        const nodProgress = cyclePhase / nodActivePortion;
        const nodPhase = nodProgress * Math.PI * 2 * cfg.nodCount;
        this.headTgt.x = Math.sin(nodPhase) * this.config.headNod * cfg.nodIntensity;
      } else {
        this.headTgt.x *= 0.9;
      }
      if (cfg.focusOnUser && this.eyeTimer > 2.0) {
        this.eyeTgtPos.x = rand(-1, 1);
        this.eyeTgtPos.y = rand(-0.5, 0.5);
        this.eyeTgtPos.z = 5;
        this.eyeTimer = 0;
      }
    }

    this.updateHeadWithPhysics(deltaTime);
    this._applyEyeLerp(0.03);
  }

  // ---------- THINKING ----------
  updateThinkingState(deltaTime, cfg) {
    this.headTimer += deltaTime;
    this.eyeTimer += deltaTime;
    this.eyeLeadTimer += deltaTime;

    if (this.thinkingLookingAtUser) {
      this.thinkingLookAtUserTimer -= deltaTime;
      if (this.thinkingLookAtUserTimer <= 0) { this.thinkingLookingAtUser = false; this.headTimer = 0; }
    } else if (this.headTimer > cfg.lookDuration) {
      if (Math.random() < cfg.lookAtUserChance) {
        this.thinkingLookingAtUser = true;
        this.thinkingLookAtUserTimer = rand(cfg.lookAtUserDurationMin, cfg.lookAtUserDurationMax);
        this.eyeTgtPos.set(0, 0, 5);
        this._pendingHeadTarget = { x: 0, y: 0, z: 0 };
        this.eyeLeadTimer = 0;
        this.headTimer = 0;
      } else if (Math.random() < cfg.lookChangeChance) {
        const angle = (Math.random() * Math.PI * 1.6) - (Math.PI * 0.3);
        const upBias = cfg.lookUpBias * 0.25;
        const newHeadX = (Math.sin(angle) * cfg.headRangeX) + upBias;
        const newHeadY = Math.cos(angle) * cfg.headRangeY;
        const newHeadZ = rand(-cfg.headRangeZ, cfg.headRangeZ);
        const eyeSync = Math.random() < cfg.eyeHeadSync;
        if (eyeSync) {
          this.eyeTgtPos.x = Math.sin(angle) * cfg.eyeRange * cfg.eyeLeadAmount;
          this.eyeTgtPos.y = (cfg.eyeRange * 0.6 + upBias * 10) * cfg.eyeLeadAmount;
          this.eyeTgtPos.z = 4;
        } else {
          const divergeAngle = Math.random() * Math.PI * 2;
          this.eyeTgtPos.x = Math.sin(divergeAngle) * cfg.eyeRange * 0.6;
          this.eyeTgtPos.y = cfg.eyeRange * 0.4;
          this.eyeTgtPos.z = 5;
        }
        this._pendingHeadTarget = { x: newHeadX, y: newHeadY, z: newHeadZ };
        this.eyeLeadTimer = 0;
        this.headTimer = 0;
      }
    }

    if (this._pendingHeadTarget && this.eyeLeadTimer >= cfg.eyeLeadTime) {
      this.headTgt.x = this._pendingHeadTarget.x;
      this.headTgt.y = this._pendingHeadTarget.y;
      this.headTgt.z = this._pendingHeadTarget.z;
      this._pendingHeadTarget = null;
    }

    this.updateHeadWithPhysics(deltaTime);
    this._applyEyeLerp(0.04);
  }

  // ---------- TALKING (şiddetli kafa sallama düzeltmesi) ----------
  updateTalkingState(deltaTime, cfg) {
    this.headTimer += deltaTime;
    this.eyeTimer += deltaTime;
    this.talkingNodPhase += deltaTime;

    // Nod parametrelerini periyodik olarak rastgele değiştir (doğal çeşitlilik)
    if (this.stateTimer > this.talkingNextNodChange) {
      const freqVariation = 1 + (Math.random() * 2 - 1) * cfg.nodFrequencyVariation;
      this.talkingCurrentNodFreq = cfg.nodFrequency * freqVariation;
      const intensityVariation = 1 + (Math.random() * 2 - 1) * cfg.nodIntensityVariation;
      this.talkingCurrentNodIntensity = cfg.nodIntensity * intensityVariation;
      this.talkingNextNodChange = this.stateTimer + cfg.nodChangeInterval * (0.7 + Math.random() * 0.6);
    }

    // Mutlak atama + mikro duraklama (birikim YOK — eski rezonans bug'ı buradaydı)
    const nodActive = Math.random() > 0.15;
    if (nodActive) {
      const nodPhase = (this.talkingNodPhase * this.talkingCurrentNodFreq * Math.PI * 2) % (Math.PI * 2);
      const rawNod = Math.sin(nodPhase);
      const nodVariation = rawNod * (0.7 + Math.random() * 0.3);
      const nodStrength = nodVariation * this.talkingCurrentNodIntensity * cfg.nodVariation;
      this.headTgt.x = nodStrength * this.config.headNod;
    } else {
      this.headTgt.x *= 0.9;
    }

    // Vurgu için kafa eğmeleri
    if (Math.random() < cfg.tiltChance * deltaTime) {
      const tiltDirection = Math.random() < 0.5 ? -1 : 1;
      this.headTgt.z = cfg.tiltIntensity * tiltDirection * (0.6 + Math.random() * 0.4);
    }
    // Ara sıra vurgu dönüşleri
    if (Math.random() < cfg.occasionalTurn * deltaTime * 0.5) {
      this.headTgt.y = rand(-this.config.headTurn * 0.15, this.config.headTurn * 0.15);
    }
    // Dönüş/eğmeyi yavaşça merkeze söndür
    this.headTgt.y *= 0.95;
    this.headTgt.z *= 0.94;

    // Göz bakışı: çoğunlukla kullanıcıda, hafif kaymalar
    if (this.eyeTimer > 2.5) {
      const eyeShift = Math.random() * 0.4 - 0.2;
      this.eyeTgtPos.x = Math.sin(eyeShift) * cfg.eyeRange * 0.3;
      this.eyeTgtPos.y = rand(-1, 1);
      this.eyeTgtPos.z = 5;
      this.eyeTimer = 0;
    }

    this.updateHeadWithPhysics(deltaTime);
    this._applyEyeLerp(0.025);
  }

  // ---------- kare başına ----------
  update(deltaTime) {
    if (!this.vrm) return;
    const dt = Math.min(deltaTime, 0.05);

    this._blink(dt);

    if (this.isTransitioning) {
      this.transitionTimer += dt;
      const centered = this.centerHead(dt, this.config.transitionEaseSpeed);
      if (centered && this.transitionTimer >= 0.4) {
        this.isTransitioning = false;
        this.movementLocked = true;
        this.movementLockTimer = 0;
        this.headVelocity = { x: 0, y: 0, z: 0 };
      }
    } else if (this.movementLocked) {
      this.movementLockTimer += dt;
      this.headTgt = { x: 0, y: 0, z: 0 };
      this.updateHeadWithPhysics(dt);
      this.eyeTgtPos.set(0, 0, 5);
      this._applyEyeLerp(0.05);
      if (this.movementLockTimer >= this.transitionLockDuration) this.movementLocked = false;
    } else {
      const cfg = this.config.stateConfig[this.state] || this.config.stateConfig.idle;
      if (this.state === 'idle') this.updateIdleState(dt, cfg);
      else if (this.state === 'listening') this.updateListeningState(dt, cfg);
      else if (this.state === 'thinking') this.updateThinkingState(dt, cfg);
      else if (this.state === 'talking') this.updateTalkingState(dt, cfg);
    }

    // Harici imleç takibi: göz + baş. gazeX/gazeY -1..1 = imlecin başa göre yönü (yumuşak doygun).
    // Göz: VRM lookAt girişi açı ister; hedefi gerçek açıya (yaw ≤ ~70°, pitch ≤ ~50°) koyarız ki
    // göz çıkışı (~10-14°) tam kullanılsın. Eskiden hedef ~25° → gözler yalnız 3-4° dönüyordu.
    let gh = null;
    const w = this.gazeWeight;
    if (w > 0.001) {
      const yaw = this.gazeX * 1.22;
      const pitch = this.gazeY * 0.87;
      const z = 4.6;
      this.eyeTgtPos.set(Math.tan(yaw) * z, Math.tan(pitch) * z, z);
      this._applyEyeLerp(0.25 + 0.25 * w);
      // Baş toplamı ≈ 26° yaw / 16° pitch; %40 boyun, %60 baş (baş payı applyGazeHead'de).
      const total = { x: -this.gazeY * 0.28 * w, y: this.gazeX * 0.45 * w, z: -this.gazeX * 0.06 * w };
      gh = { x: total.x * 0.4, y: total.y * 0.4, z: total.z * 0.4 };
      this._gazeHeadBone = { x: total.x * 0.6, y: total.y * 0.6, z: total.z * 0.6 };
    } else {
      this._gazeHeadBone = null;
    }
    this._gazeHead = gh;

    // Boyun rotasyonunu uygula (mixer'ın boyun yazımının üstüne). Bakarken boştaki rastgele
    // baş gezinmesi (±43°'ye kadar) bastırılır; yoksa bakışı yutuyordu.
    if (this.neck) {
      const keep = 1 - 0.75 * w;
      this.neck.rotation.set(
        this.headCur.x * keep + (gh ? gh.x : 0),
        this.headCur.y * keep + (gh ? gh.y : 0),
        this.headCur.z * keep + (gh ? gh.z : 0),
      );
    }

    this.stateTimer += dt;
  }

  _blink(dt) {
    const em = this.vrm.expressionManager;
    if (!em) return;
    this.blinkTimer += dt;
    if (this.blinkTimer > this.nextBlink) {
      const dur = 1 / (this.config.blinkSpeed || 8);
      const p = (this.blinkTimer - this.nextBlink) / dur;
      if (p <= 1) {
        this.blinkVal = Math.sin(p * Math.PI);
      } else {
        this.blinkTimer = 0;
        this.nextBlink = rand(2.0, 5.0);
        this.blinkVal = 0;
      }
    } else {
      this.blinkVal = 0;
    }
    try { em.setValue('blink', this.blinkVal); } catch { /* blink yoksa yoksay */ }
  }
}
