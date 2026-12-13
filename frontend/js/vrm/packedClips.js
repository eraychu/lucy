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
import { buildOwnClip } from './ownClips.js';
import { authHeaders } from '../auth.js';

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
  // Lucy's own moves (`lucyclip:<id>@<rev>`, test form `lucyclip-inline:*`) are not in the pak.
  if (isOwnClipUrl(url)) return resolveOwnClip(String(url), vrm);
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

// ---- Lucy's own moves (LucyClip) ------------------------------------------------------------------------------
// `lucyclip:<id>@<rev>`: the compiled move is fetched from the server (the rev in the URL keeps the per-URL cache
// right: a new revision is a new URL). `lucyclip-inline:<tag>`: the compiled object is handed in with
// `registerInlineClip` (editor preview, headless tests); the tag must change with the content.
const OWN_URL = /^lucyclip:(own_[A-Za-z0-9_-]{1,64})@(\d{1,6})$/;
const INLINE_PREFIX = 'lucyclip-inline:';
const OWN_FETCH_TIMEOUT_MS = 8000;
const OWN_CACHE_MAX = 64;           // engineering: a move is a few KB; the cache only has to outlive a session's use
const inlineCompiled = new Map();   // url -> compiled object
const ownCompiled = new Map();      // url -> compiled object that was built (for the expression track)
const ownClips = new Map();         // `${vrm uuid}|${url}` -> THREE.AnimationClip
const ownInflight = new Map();      // `${vrm uuid}|${url}` -> Promise (one fetch/build per url at a time)

export function isOwnClipUrl(url) {
  const u = String(url || '');
  return u.startsWith(INLINE_PREFIX) || OWN_URL.test(u);
}

function capMap(m) { while (m.size > OWN_CACHE_MAX) m.delete(m.keys().next().value); }

/** Hand a compiled move to the `lucyclip-inline:` URL (replacing one drops its built clips). */
export function registerInlineClip(url, compiled) {
  const u = String(url || '');
  if (!u.startsWith(INLINE_PREFIX) || !compiled || typeof compiled !== 'object') return false;
  inlineCompiled.set(u, compiled);
  capMap(inlineCompiled);
  for (const k of [...ownClips.keys()]) if (k.endsWith('|' + u)) ownClips.delete(k);
  return true;
}

/** The compiled move behind an own-clip URL once it has been resolved (null before). */
export function compiledOf(url) { return ownCompiled.get(String(url)) || null; }

async function fetchCompiled(url) {
  const m = OWN_URL.exec(url);
  if (!m) throw new Error('bad own clip url');
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), OWN_FETCH_TIMEOUT_MS);
  try {
    const res = await fetch(`/api/own-moves/${m[1]}/compiled?rev=${m[2]}`, { headers: authHeaders(), signal: ctl.signal });
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    const c = await res.json();
    if (!c || c.id !== m[1] || (c.rev !== undefined && Number(c.rev) !== Number(m[2]))) throw new Error('compiled move does not match its url');
    return c;
  } finally { clearTimeout(timer); }
}

/** Own-clip URL -> AnimationClip for `vrm`, or null (fetch / validation / build failure: logged once, never thrown,
 *  never cached, so a later attempt retries). */
async function resolveOwnClip(url, vrm) {
  try {
    if (!vrm) return null;
    const key = `${vrm.scene?.uuid || 'vrm'}|${url}`;
    if (ownClips.has(key)) return ownClips.get(key);
    if (!ownInflight.has(key)) {
      ownInflight.set(key, (async () => {
        const compiled = url.startsWith(INLINE_PREFIX) ? inlineCompiled.get(url) : await fetchCompiled(url);
        if (!compiled) throw new Error('inline clip not registered');
        // A hips track is in the pak's reference-model metres: rescale it with the pak's hips height (packedClip does).
        const pack = compiled.hips_y ? await loadAnimationPack() : null;
        const clip = buildOwnClip(compiled, vrm, { hipsHeight: pack ? pack.hipsHeight : 0 });
        ownCompiled.set(url, compiled);
        capMap(ownCompiled);
        ownClips.set(key, clip);
        capMap(ownClips);
        return clip;
      })().finally(() => ownInflight.delete(key)));
    }
    return await ownInflight.get(key);
  } catch (err) {
    console.warn(`[clip] own clip ${url}: ${err && err.message ? err.message : err}`);
    return null;
  }
}

/** True once `url` resolves to a playable clip on `vrm` (the clip is built and cached as a side effect). */
export async function ownClipReady(url, vrm) { return !!(await resolveOwnClip(String(url), vrm)); }

/** Pakette belirli bir klip var mı? (i18n/uzantı sorunlarını önceden görmek için.) */
export function packHasKey(url) {
  return loadAnimationPack().then((pack) => !!pack && !!pack.track(normalizeKey(url)));
}
