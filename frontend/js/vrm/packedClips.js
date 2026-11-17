/**
 * Animasyonları gevşek dosyalar yerine gönderilen paketten oynatır.
 *
 * Paket (`/static/animations/animations.pak`) her klibi tek opak binary'de
 * tutar. Varsa bir URL'yi buradan çözeriz; yoksa çağıranlar dosya yoluna düşer,
 * yani gevşek klasörlerle çalışan bir ağaç eskisi gibi davranır.
 *
 * Matematik, `createVRMAnimationClip`'i birebir yansıtır — VRM 0.x eksen aynası
 * ve hips yükseklik ölçeklemesi — çünkü paket bu fonksiyonun VRM 1.0 referans
 * modeli için ürettiği değerleri saklar.
 *
 * Kaynak: Riko projesi client/animation/packedClips.js
 */
import * as THREE from 'three';
import { unpackAnimations } from './animationPack.js';

// FastAPI/StaticFiles frontend/ klasörünü /static altına bağlar.
const PACK_URL = '/static/animations/animations.pak';

let packPromise = null;

/** Bazı çağrı yerlerinin kullandığı `./` önekini siler ve meşru URL'lerin
 *  taşıdığı yüzde kodlamayı çözer; böylece bir yolun tek yazımı tek klip bulur. */
function normalizeKey(url) {
  let key = url.replace(/^\.\//, '');
  try { key = decodeURIComponent(key); } catch { /* zaten çözülmüş */ }
  return key;
}

/** Paketi bir kez getir. Paketin olmaması hata değildir — bu yapı gevşek
 *  animasyon klasörlerini gönderiyor demektir; null döneriz ve tüm çağıranlar
 *  kendi mevcut yoluna gider. */
export function loadAnimationPack(url = PACK_URL) {
  if (!packPromise) {
    packPromise = fetch(url)
      .then(async (response) => {
        if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
        const pack = unpackAnimations(new Uint8Array(await response.arrayBuffer()));
        console.log(`📦 animasyon paketi: ${pack.keys.length} klip`);
        return pack;
      })
      .catch((err) => {
        console.log(`📦 animasyon paketi yok (${err.message}) — gevşek dosyalar kullanılacak`);
        return null;
      });
  }
  return packPromise;
}

/** `url` için `vrm`e uygun bir AnimationClip, pakette o klip yoksa (veya paket
 *  yoksa) null. Çağıranlar sonraki işlemlerini (kök hareket, additive, kırpma)
 *  dosyadan yüklemiş gibi kendileri yapar. */
export async function packedClip(url, vrm) {
  const pack = await loadAnimationPack();
  if (!pack) return null;
  const entry = pack.track(normalizeKey(url));
  if (!entry) return null;

  const mirror = vrm.meta?.metaVersion === '0';
  const tracks = [];
  for (const [bone, track] of entry.rot) {
    const node = vrm.humanoid?.getNormalizedBoneNode(bone);
    if (!node) continue;
    const values = mirror
      ? track.values.map((v, i) => (i % 2 === 0 ? -v : v))   // VRM 0.x'te x ve z ters
      : track.values;
    tracks.push(new THREE.QuaternionKeyframeTrack(
      `${node.name}.quaternion`, track.times, values));
  }
  if (entry.pos) {
    const node = vrm.humanoid?.getNormalizedBoneNode('hips');
    if (node) {
      // Hips translasyonu referans modelin ölçeğinde saklandı; oynatan model
      // için yeniden ölçekle, tıpkı VRMA yükleyicisinin yaptığı gibi.
      const scale = vrm.humanoid.normalizedRestPose.hips.position[1] / pack.hipsHeight;
      const values = entry.pos.values.map(
        (v, i) => (mirror && i % 3 !== 1 ? -v : v) * scale);
      tracks.push(new THREE.VectorKeyframeTrack(
        `${node.name}.position`, entry.pos.times, values));
    }
  }
  return new THREE.AnimationClip(entry.name, entry.duration, tracks);
}

/** Pakette belirli bir klip var mı? (i18n/uzantı sorunlarını önceden görmek için.) */
export function packHasKey(url) {
  return loadAnimationPack().then((pack) => !!pack && !!pack.track(normalizeKey(url)));
}
