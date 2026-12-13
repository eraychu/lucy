// Telefon mikrofonu: basılı tut-konuş + eller serbest (sesle araya girme). Kayıt WAV olarak PC'ye gider.
const PRE_FRAMES = 10;        // konuşma başlamadan önceki ~0,4 sn de kayda eklenir (ilk hece kaybolmasın)
const HIT_FRAMES = 3;         // ~130 ms üst üste yüksek ses = konuşma başladı
const END_SILENCE_MS = 1100;  // bu kadar sessizlikte cümle bitti sayılır
const MIN_VOICED_MS = 350;    // bundan kısa "konuşma" gürültü sayılıp atılır
const MAX_MS = 30000;

function toWav16k(frames, sr) {
  let n = 0;
  for (const f of frames) n += f.length;
  const all = new Float32Array(n);
  let o = 0;
  for (const f of frames) { all.set(f, o); o += f.length; }
  const ratio = sr / 16000;
  const outLen = Math.floor(all.length / ratio);
  const pcm = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const a = Math.floor(i * ratio), b = Math.min(all.length, Math.floor((i + 1) * ratio));
    let s = 0;
    for (let j = a; j < b; j++) s += all[j];
    const v = Math.max(-1, Math.min(1, s / Math.max(1, b - a)));
    pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const dv = new DataView(buf);
  const w = (off, str) => { for (let i = 0; i < str.length; i++) dv.setUint8(off + i, str.charCodeAt(i)); };
  w(0, 'RIFF'); dv.setUint32(4, 36 + pcm.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, 16000, true); dv.setUint32(28, 32000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
  w(36, 'data'); dv.setUint32(40, pcm.length * 2, true);
  new Int16Array(buf, 44).set(pcm);
  return new Blob([buf], { type: 'audio/wav' });
}

export function micAvailable() {
  return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.isSecureContext);
}

export function createVoice({ getContext, onSegment, onState, isPlaying, onBarge }) {
  let stream = null, src = null, proc = null, sink = null, sr = 48000;
  let mode = 'off';  // 'off' | 'hands' | 'ptt'
  let floor = 0.01, hits = 0, recording = false, frames = [], pre = [];
  let lastVoice = 0, voicedMs = 0, startAt = 0, pttHeld = false;

  async function open() {
    if (stream) return;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    const ctx = getContext();
    try { await ctx.resume(); } catch (e) { /* yoksay */ }
    sr = ctx.sampleRate;
    src = ctx.createMediaStreamSource(stream);
    proc = ctx.createScriptProcessor(2048, 1, 1);
    sink = ctx.createGain();
    sink.gain.value = 0;
    proc.onaudioprocess = onFrame;
    src.connect(proc);
    proc.connect(sink);
    sink.connect(ctx.destination);
  }

  function closeMic() {
    try { if (proc) { proc.onaudioprocess = null; proc.disconnect(); } } catch (e) { /* yoksay */ }
    try { if (src) src.disconnect(); } catch (e) { /* yoksay */ }
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = src = proc = sink = null;
    recording = false; frames = []; pre = [];
  }

  function beginRec(now) {
    recording = true;
    frames = pre.slice();
    pre = [];
    startAt = lastVoice = now;
    voicedMs = 0;
    hits = 0;
    onState('rec');
  }

  // wasPtt: basılı tut-konuş ile mi bitti? (Orada kullanıcı bilerek konuştu; yalnızca çok kısa basışlar atılır.)
  function finish(wasPtt) {
    recording = false;
    const f = frames;
    frames = [];
    onState('idle');
    const durMs = (f.reduce((a, x) => a + x.length, 0) / sr) * 1000;
    const ok = wasPtt ? durMs >= 600 : voicedMs >= MIN_VOICED_MS;
    if (ok) onSegment(toWav16k(f, sr));
  }

  function onFrame(e) {
    if (mode === 'off') return;
    const d = e.inputBuffer.getChannelData(0);
    let s = 0;
    for (let i = 0; i < d.length; i++) s += d[i] * d[i];
    const rms = Math.sqrt(s / d.length);
    const copy = new Float32Array(d);
    const now = performance.now();
    const frameMs = (d.length / sr) * 1000;
    const playing = isPlaying();
    // Lucy konuşurken hoparlör sızıntısı konuşma sanılmasın diye eşik yükseltilir.
    const thr = Math.max(0.02, floor * 3.2) * (playing ? 1.8 : 1);
    const loud = rms > thr;
    if (!recording) {
      if (!loud) floor = floor * 0.95 + rms * 0.05;
      pre.push(copy);
      if (pre.length > PRE_FRAMES) pre.shift();
      if (mode === 'hands') {
        hits = loud ? hits + 1 : 0;
        if (hits >= HIT_FRAMES) { beginRec(now); if (playing) onBarge(); }
      }
      return;
    }
    frames.push(copy);
    if (loud) { lastVoice = now; voicedMs += frameMs; }
    if (mode === 'hands' && (now - lastVoice > END_SILENCE_MS || now - startAt > MAX_MS)) finish(false);
    else if (mode === 'ptt' && now - startAt > MAX_MS) finish(true);
  }

  return {
    async startHands() { await open(); mode = 'hands'; onState('hands'); },
    stopHands() { if (recording) finish(false); mode = 'off'; closeMic(); onState('idle'); },
    // Eray's microphone switch went off: let go of the device at once and throw away anything recorded (nothing is sent).
    kill() { pttHeld = false; mode = 'off'; closeMic(); onState('idle'); },
    async pttStart() {
      if (mode === 'hands') return;  // eller serbest zaten dinliyor
      pttHeld = true;
      await open();
      if (!pttHeld) { if (mode === 'off') closeMic(); return; }  // parmak kalktı (ya da mikrofon anahtarı kapandı): aygıtı bırak
      mode = 'ptt';
      beginRec(performance.now());
      if (isPlaying()) onBarge();  // konuşmak için basınca Lucy sussun
    },
    pttEnd() {
      pttHeld = false;
      if (mode !== 'ptt') return;
      if (recording) finish(true);
      mode = 'off';
      closeMic();  // basılı tut-konuş bitince mikrofon kapanır (gizlilik: sürekli dinlemez)
    },
    get mode() { return mode; },
  };
}
