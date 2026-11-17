/**
 * Riko animasyon paketinin okuyucusu (RKAP formatı).
 *
 * Tek bir opak binary dosya (frontend/animations/animations.pak) içinde tüm
 * klipler durur. Kaynak: Riko projesi client/animation/animationPack.mjs.
 * Layout:
 *   0   'RKAP'                 magic
 *   4   u16 version
 *   6   u16 flags (0)
 *   8   u32 index byte length
 *   12  index JSON (utf8), 4-byte hizalı
 *   ..  payload — her blok 4-byte hizalı
 *
 * Rotasyonlar int16 kuantize quaternion (hata ~2e-5). Hips translasyonu float32.
 */
const MAGIC = 0x50414b52;           // 'RKAP' little-endian
const VERSION = 1;
const QUANT = 32767;

const align4 = (n) => (n + 3) & ~3;

/**
 * @param {Map<string, object>} clips
 * @param {number} hipsHeight
 */
export function packAnimations(clips, hipsHeight) {
  const blocks = [];
  let cursor = 0;
  const put = (typed) => {
    const offset = cursor;
    blocks.push(typed);
    cursor = align4(cursor + typed.byteLength);
    return offset;
  };

  const index = { version: VERSION, hipsHeight, clips: {} };
  for (const [key, clip] of clips) {
    const times = clip.times.map((t) => [put(Float32Array.from(t)), t.length]);
    const rot = {};
    for (const [bone, track] of clip.rot) {
      const q = new Int16Array(track.values.length);
      for (let i = 0; i < q.length; i++) {
        q[i] = Math.round(Math.max(-1, Math.min(1, track.values[i])) * QUANT);
      }
      rot[bone] = [track.timesIndex, put(q)];
    }
    const pos = clip.pos
      ? [clip.pos.timesIndex, put(Float32Array.from(clip.pos.values))]
      : null;
    index.clips[key] = { n: clip.name, d: clip.duration, t: times, r: rot, p: pos };
  }

  const json = new TextEncoder().encode(JSON.stringify(index));
  const headerLength = align4(12 + json.length);
  const out = new Uint8Array(headerLength + cursor);
  const view = new DataView(out.buffer);
  view.setUint32(0, MAGIC, true);
  view.setUint16(4, VERSION, true);
  view.setUint16(6, 0, true);
  view.setUint32(8, json.length, true);
  out.set(json, 12);

  let at = headerLength;
  for (const block of blocks) {
    out.set(new Uint8Array(block.buffer, block.byteOffset, block.byteLength), at);
    at = headerLength + align4(at - headerLength + block.byteLength);
  }
  return out;
}

/**
 * Başlığı okur. `{ hipsHeight, keys, track }` döndürür; `track(key)` bir klibin
 * düz dizilerini verir — burada three.js yok, bu yüzden Node'da test edilebilir
 * ve tarayıcıda değişmeden çalışır.
 */
export function unpackAnimations(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (view.getUint32(0, true) !== MAGIC) throw new Error('not an animation pack');
  const version = view.getUint16(4, true);
  if (version !== VERSION) throw new Error(`pack version ${version}, expected ${VERSION}`);
  const jsonLength = view.getUint32(8, true);
  const index = JSON.parse(new TextDecoder().decode(bytes.subarray(12, 12 + jsonLength)));
  const base = bytes.byteOffset + align4(12 + jsonLength);

  const times = ([offset, count]) => new Float32Array(bytes.buffer, base + offset, count);

  function track(key) {
    const entry = index.clips[key];
    if (!entry) return null;
    const timeArrays = entry.t.map(times);
    const rot = new Map();
    for (const [bone, [timesIndex, offset]] of Object.entries(entry.r)) {
      const count = timeArrays[timesIndex].length * 4;
      const q = new Int16Array(bytes.buffer, base + offset, count);
      const values = new Float32Array(count);
      for (let i = 0; i < count; i++) values[i] = q[i] / QUANT;
      rot.set(bone, { times: timeArrays[timesIndex], values });
    }
    const pos = entry.p && {
      times: timeArrays[entry.p[0]],
      values: new Float32Array(bytes.buffer, base + entry.p[1],
        timeArrays[entry.p[0]].length * 3).slice(),
    };
    return { name: entry.n, duration: entry.d, rot, pos };
  }

  return { hipsHeight: index.hipsHeight, keys: Object.keys(index.clips), track };
}
