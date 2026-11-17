import * as THREE from 'three';
import { clientLog } from '../systemLog.js';

/**
 * SpringBoneTuner — Lucy'nin saç/etek/kol SpringBone'larını runtime'da "canlandırır".
 *
 * Teşhis: Lucy modelinde etek/kol/bust joint'lerinde `gravityPower = 0` ve
 * `dragForce = 0.05` idi; saçta da gravity ~0. Yani kemikler ağırlıksızdı ve
 * yerçekimi olmadığı için doğal salınım oluşmuyordu. Riko'nun değerleri de
 * neredeyse aynıydı; fark, modelin görünür parçalarında (kuyruk/palto) ve
 * hareket girdisindeydi.
 *
 * Bu sınıf, `vrm.springBoneManager.joints` içindeki kemikleri isimlerine göre
 * (Skirt / Hair / Sleeve / Bust / Tail / Cloth) sınıflandırıp stiffness /
 * gravityPower / dragForce değerlerini doğal aralıklara çeker; ayrıca her karede
 * gravityDir'e yatay bir "rüzgar" bileşeni ekleyerek sürekli salınım sağlar.
 *
 * three-vrm güncelleme denklemi (kaynak):
 *   tail = cur + (cur-prev)*(1-dragForce) + boneAxis*stiffness*dt + gravityDir*gravityPower*dt
 * → gravityPower'ı artırmak ağırlık/hang; dragForce'u artırmak daha "tok" sönüm verir.
 */
const PRESETS = [
  // Etek: ağır kumaş. gravityPower yüksek → çömelmede/oturmada aşağı dökülür;
  // drag biraz daha tok, stiffness collider itmesine direnecek kadar yüksek.
  // Etek: stiffness collider itmesine direnecek kadar yüksek tutuldu (0.48→0.55);
  // gravityPower artırıldı (0.38→0.45) → daha tok aşağı döküm, donuk görünmez.
  { re: /skirt|etek/i, cat: 'Skirt', stiffness: 0.55, gravityPower: 0.45, dragForce: 0.42 },
  { re: /hair|sa[çc]/i, cat: 'Hair', stiffness: 0.45, gravityPower: 0.12, dragForce: 0.45 },
  { re: /sleeve|kol/i, cat: 'Sleeve', stiffness: 0.40, gravityPower: 0.15, dragForce: 0.35 },
  { re: /bust|breast|g[öo][ğg]üs/i, cat: 'Bust', stiffness: 0.60, gravityPower: 0.10, dragForce: 0.30 },
  { re: /tail|kuyruk/i, cat: 'Tail', stiffness: 0.50, gravityPower: 0.18, dragForce: 0.40 },
  { re: /hood|coat|cape|ribbon|cloth|cloak/i, cat: 'Cloth', stiffness: 0.42, gravityPower: 0.20, dragForce: 0.35 },
];

export class SpringBoneTuner {
  constructor(vrm) {
    this.vrm = vrm;
    this.wind = 0;
    this.profile = 'normal';   // 'normal' | 'held'
    this._prof = { stiffness: 1, gravity: 1, drag: 1 };
    this._profTgt = { stiffness: 1, gravity: 1, drag: 1 };
    // Taşınma ivmesi: gravityDir'e eklenir (dünya uzayında).
    this._ext = { x: 0, y: 0, z: 0 };
    this._extTgt = { x: 0, y: 0, z: 0 };
    this.joints = [];      // { joint, cat, name, before, preset }
    this.summary = {};     // cat -> count
    this._tmp = new THREE.Vector3();
    this._tmpSkirt = new THREE.Vector3();
    this._t = 0;
    this._warned = false;
    this._logged = false;
    this._tries = 0;
    // Dinamik canlılık: sürükleme/ani hareket sırasında drag düşer, savrulma artar.
    this.energy = 0;           // 0..1 (hız)
    this.accelEnergy = 0;      // 0..1 (ivme)
    this.fast = 0;             // 0..1 harmanlanmış dinamiklik
    this.sway = 1;             // savrulma çarpanı
    // Çömelme/oturma: 0 = ayakta, 1 = tam çömelik. Etek öne açılmasın diye
    // gravityDir'e arkaya (-Z) bileşen eklenir; değer yumuşak geçer.
    this.crouch = 0;
    this._crouchTgt = 0;
    this._energyTgt = 0;
    this._accelTgt = 0;
    this.colliders = null;     // opsiyonel SpringColliders referansı
    this._lastDynLog = 0;
    this._lastBucket = '';
    this._sampleSkirt = null;
    this._scan();
  }

  _scan() {
    this.joints = [];
    this.summary = {};
    const mgr = this.vrm && this.vrm.springBoneManager;
    if (!mgr || !mgr.joints) {
      if (!this._warned) { this._warned = true; clientLog('warning', 'spring', 'springBoneManager yok — fizik ayarı yapılamadı'); }
      return;
    }
    const all = (typeof mgr.joints[Symbol.iterator] === 'function') ? [...mgr.joints] : Object.values(mgr.joints);

    for (const joint of all) {
      const name = (joint && joint.bone && joint.bone.name) || '';
      const preset = PRESETS.find((p) => p.re.test(name));
      if (!preset) continue;
      const s = joint.settings;
      if (!s) continue;

      const before = {
        stiffness: s.stiffness,
        gravityPower: s.gravityPower,
        dragForce: s.dragForce,
      };
      s.stiffness = preset.stiffness;
      s.gravityPower = preset.gravityPower;
      s.dragForce = preset.dragForce;
      // Etek joint'lerinin çarpışma yarıçapı: runtime bacak collider'ları için.
      if (preset.cat === 'Skirt' && !(Number(s.hitRadius) > 0)) s.hitRadius = 0.02;
      if (!s.gravityDir || !s.gravityDir.isVector3) s.gravityDir = new THREE.Vector3(0, -1, 0);
      else s.gravityDir.set(0, -1, 0);

      if (!this._sampleSkirt && preset.cat === 'Skirt') this._sampleSkirt = joint;

      this.joints.push({
        joint, cat: preset.cat, name, before,
        preset: {
          stiffness: preset.stiffness,
          gravityPower: preset.gravityPower,
          dragForce: preset.dragForce,
        },
      });
      this.summary[preset.cat] = (this.summary[preset.cat] || 0) + 1;
    }

    // Henüz joint hazır değilse sessizce bekle; update() tekrar dener.
    if (!this.joints.length) return;
    if (this._logged) return;
    this._logged = true;

    // Kategori bazında özet + örnek isimler (system.log + konsol)
    for (const cat of Object.keys(this.summary)) {
      const rows = this.joints.filter((j) => j.cat === cat);
      const sample = rows.slice(0, 3).map((j) => j.name).join(', ');
      const b = rows[0].before;
      const p = PRESETS.find((x) => x.cat === cat);
      const msg = `${cat}: ${rows.length} joint | önce st/gp/df=${b.stiffness}/${b.gravityPower}/${b.dragForce}`
        + ` → yeni ${p.stiffness}/${p.gravityPower}/${p.dragForce} | örn: ${sample}`;
      console.log('[spring]', msg);
      clientLog('info', 'spring', msg);
    }
    // Tam liste (kısaltılmış)
    const allNames = this.joints.map((j) => `${j.cat}:${j.name}`).join(', ');
    clientLog('debug', 'spring', `TÜM JOINT (${this.joints.length}): ${allNames.slice(0, 1900)}`);
    clientLog('info', 'spring', `toplam ${this.joints.length} joint canlandırıldı; ${JSON.stringify(this.summary)}`);
  }

  /** 0..1 rüzgar şiddeti. 0 = sadece yerçekimi (aşağı). */
  setWind(v) {
    this.wind = Math.max(0, Math.min(1, Number(v) || 0));
    clientLog('info', 'spring', 'wind=' + this.wind.toFixed(2));
    return this.wind;
  }

  /** Poz profili: tutulurken kumaş canlı/savruk olur (yumuşak geçiş). */
  setProfile(name) {
    const next = (name === 'held') ? 'held' : 'normal';
    if (next === this.profile) return this.profile;
    this.profile = next;
    clientLog('info', 'spring', 'profile=' + next);
    return next;
  }

  /** Pencere hızı/ivmesi → dinamik drag düşüşü ve savrulma çarpanı. */
  setMotionEnergy(speedPx, accelPx) {
    const sp = Math.abs(Number(speedPx) || 0);
    const ac = Math.abs(Number(accelPx) || 0);
    this._energyTgt = Math.max(0, Math.min(1, sp / 1200));
    this._accelTgt = Math.max(0, Math.min(1, ac / 9000));
  }

  /** Opsiyonel collider referansı (özet/log için). */
  setColliders(ref) { this.colliders = ref || null; }

  /** Çömelme/oturma oranı (0..1): eteğin öne açılmasını engelleyen arka bias. */
  setCrouch(v) {
    this._crouchTgt = Math.max(0, Math.min(1, Number(v) || 0));
    return this._crouchTgt;
  }

  /** Dış ivme (pencere hareketinden): gravityDir'e eklenir, ±1.2 güvenli. */
  setExternalAccel(x, y, z) {
    const c = (v, m) => Math.max(-m, Math.min(m, Number(v) || 0));
    this._extTgt.x = c(x, 1.2);
    this._extTgt.y = c(y, 1.4);
    this._extTgt.z = c(z, 1.2);
  }

  /** Kare başına: gravityDir = normalize(rüzgar + dış ivme); dinamik profil. */
  update(dt, t) {
    if (!this.joints.length) {
      if (this._tries < 30) { this._tries++; this._scan(); }
      if (!this.joints.length) return;
    }
    this._t = (typeof t === 'number') ? t : (this._t + dt);
    const kd = Math.max(0, dt);

    // Dinamiklik: hız + ivme. Drag düşer, stiffness/gravity/savrulma artar.
    this.energy += (this._energyTgt - this.energy) * (1 - Math.exp(-kd * 14));
    this.accelEnergy += (this._accelTgt - this.accelEnergy) * (1 - Math.exp(-kd * 16));
    const fastTgt = Math.max(this.energy, this.accelEnergy * 0.88);
    this.fast += (fastTgt - this.fast) * (1 - Math.exp(-kd * (fastTgt > this.fast ? 16 : 7)));
    this.sway = 1 + 0.80 * this.fast;
    const held = this.profile === 'held';
    if (held) {
      this._profTgt.stiffness = 1.06 + 0.18 * this.fast;
      this._profTgt.gravity = 0.95 - 0.35 * this.fast;
      this._profTgt.drag = 0.62 - 0.22 * this.fast;
    } else {
      this._profTgt.stiffness = 1.00 + 0.06 * this.fast;
      this._profTgt.gravity = 1.00;
      this._profTgt.drag = 1.00 - 0.16 * this.fast;
    }

    const w = this.wind;
    // Rüzgar yönü: aşağı (-1 y) + yatay salınım. w=0 iken düz aşağı.
    const gust = 1 + 0.25 * Math.sin(this._t * 0.7);
    const wx = Math.sin(this._t * 2.2) * w * 2.6 * gust * this.sway;
    const wz = Math.cos(this._t * 1.3) * w * 1.6 * gust * this.sway;

    // Çömelme/oturma: etek bacak collider'larına binerse öne (+Z) açılıyordu.
    // gravityDir'e arkaya (-Z) bias ekle → etek bacakların üstüne/arkasına dökülür.
    this.crouch += (this._crouchTgt - this.crouch) * (1 - Math.exp(-kd * 9));
    // Bias -0.55 → -1.2: çömelmede/otururken eteği kameraya (+Z) iten kuvveti
    // tamamen söndürüp aşağı + arkaya (-Z) doğal döküm sağlar.
    const crouchBias = -1.2 * this.crouch;

    // Profil ve dış ivmeyi yumuşakça yaklaştır (pop yok); tutulurken daha hızlı.
    const k = 1 - Math.exp(-kd * (held ? 14 : 8));
    const p = this._prof;
    p.stiffness += (this._profTgt.stiffness - p.stiffness) * k;
    p.gravity += (this._profTgt.gravity - p.gravity) * k;
    p.drag += (this._profTgt.drag - p.drag) * k;
    const ke = 1 - Math.exp(-kd * 16);
    const gain = 1 + 0.85 * this.fast;
    this._ext.x += (this._extTgt.x * gain - this._ext.x) * ke;
    this._ext.y += (this._extTgt.y * gain - this._ext.y) * ke;
    this._ext.z += (this._extTgt.z * gain - this._ext.z) * ke;

    this._tmp.set(wx + this._ext.x, -1 + this._ext.y, wz + this._ext.z).normalize();
    // Bias yalnız etek joint'lerine: saç/kol doğal yerçekiminde kalır.
    // Çömelmede Z bileşeni en fazla -0.3*crouch (yani geriye) olacak şekilde
    // clamp'lenir → rüzgar/ivme Z'yi + (kameraya) çekse bile etek öne açılmaz.
    const zSkirtRaw = wz + this._ext.z + crouchBias;
    const zSkirt = this.crouch > 0.01 ? Math.min(zSkirtRaw, -0.3 * this.crouch) : zSkirtRaw;
    this._tmpSkirt.set(wx + this._ext.x, -1 + this._ext.y, zSkirt).normalize();
    for (const { joint, preset } of this.joints) {
      const s = joint && joint.settings;
      if (!s) continue;
      s.stiffness = preset.stiffness * p.stiffness;
      s.gravityPower = preset.gravityPower * p.gravity;
      s.dragForce = Math.min(0.95, Math.max(0.06, preset.dragForce * p.drag));
      if (s.gravityDir) s.gravityDir.copy(preset.cat === 'Skirt' ? this._tmpSkirt : this._tmp);
    }

    // Kanıt logu: profil/savrulma eşik değişimlerinde (0.75 s throttle).
    const bucket = held ? (this.fast > 0.55 ? 'fast' : this.fast > 0.2 ? 'medium' : 'slow') : 'normal';
    if (bucket !== this._lastBucket && (this._t - this._lastDynLog) > 0.75) {
      this._lastBucket = bucket;
      this._lastDynLog = this._t;
      const sample = this._sampleSkirt && this._sampleSkirt.settings;
      const sampleDrag = sample ? sample.dragForce : 0;
      clientLog('info', 'spring',
        `dynamic profile=${this.profile}/${bucket} fast=${this.fast.toFixed(2)} ` +
        `drag=x${p.drag.toFixed(2)} stiff=x${p.stiffness.toFixed(2)} ` +
        `gravity=x${p.gravity.toFixed(2)} sway=x${this.sway.toFixed(2)} ` +
        `skirtDrag=${sampleDrag.toFixed(3)} colliders=${this.colliders ? this.colliders.count : 0}`);
    }
  }

  /** Test/debug paneli için özet. */
  getSummary() {
    const sample = this._sampleSkirt && this._sampleSkirt.settings;
    return {
      total: this.joints.length,
      cats: { ...this.summary },
      wind: this.wind,
      profile: this.profile,
      fast: +this.fast.toFixed(3),
      energy: +this.energy.toFixed(3),
      sway: +this.sway.toFixed(2),
      crouch: +this.crouch.toFixed(2),
      drag: +this._prof.drag.toFixed(2),
      stiffness: +this._prof.stiffness.toFixed(2),
      skirtDrag: sample ? +sample.dragForce.toFixed(3) : null,
      colliders: this.colliders ? this.colliders.count : 0,
      ext: { x: +this._ext.x.toFixed(3), y: +this._ext.y.toFixed(3), z: +this._ext.z.toFixed(3) },
      examples: this.joints.slice(0, 6).map((j) => j.name),
    };
  }
}
