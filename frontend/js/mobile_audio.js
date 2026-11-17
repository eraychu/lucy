// Telefonda cevap sesi: sunucudan gelen WAV parçalarını sırayla çalar ve ses seviyesinden dudak hareketi üretir.
export function createPlayer({ onAmp, onPlayingChange }) {
  let actx = null, master = null, analyser = null;
  let nextAt = 0, enabled = false, gen = 0, wasPlaying = false;
  const sources = new Set();
  const buf = new Uint8Array(512);

  function ctx() {
    if (!actx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      actx = new AC();
      analyser = actx.createAnalyser();
      analyser.fftSize = 512;
      master = actx.createGain();
      master.connect(analyser);
      analyser.connect(actx.destination);
      requestAnimationFrame(loop);
    }
    return actx;
  }

  // Tarayıcı otomatik oynatmayı yalnızca kullanıcı dokunuşundan sonra açar: düğmeye basınca çağrılır.
  async function unlock() {
    const c = ctx();
    if (c.state !== 'running') { try { await c.resume(); } catch (e) { /* yoksay */ } }
    try {
      const s = c.createBufferSource();
      s.buffer = c.createBuffer(1, 1, 22050);
      s.connect(c.destination);
      s.start(0);
    } catch (e) { /* yoksay */ }
    return c.state === 'running';
  }

  function isPlaying() {
    return !!actx && sources.size > 0 && actx.currentTime < nextAt;
  }

  function loop() {
    requestAnimationFrame(loop);
    const p = isPlaying();
    if (p) {
      analyser.getByteTimeDomainData(buf);
      let s = 0;
      for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; }
      onAmp(Math.min(1, Math.sqrt(s / buf.length) * 4.8));
    } else if (wasPlaying) {
      onAmp(0);
    }
    if (p !== wasPlaying) { wasPlaying = p; onPlayingChange(p); }
  }

  function stop() {
    gen++;
    for (const s of sources) { try { s.stop(); } catch (e) { /* zaten bitmiş */ } }
    sources.clear();
    nextAt = 0;
  }

  async function enqueue(b64) {
    if (!enabled || !b64) return;
    const myGen = gen;
    const c = ctx();
    try {
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const audio = await c.decodeAudioData(bytes.buffer);
      if (!enabled || myGen !== gen) return;  // bu arada kesildi (barge-in)
      const src = c.createBufferSource();
      src.buffer = audio;
      src.connect(master);
      const at = Math.max(c.currentTime + 0.05, nextAt);
      src.start(at);
      nextAt = at + audio.duration;
      sources.add(src);
      src.onended = () => sources.delete(src);
    } catch (e) {
      console.warn('ses çözülemedi', e);
    }
  }

  function setEnabled(on) {
    enabled = !!on;
    if (!enabled) stop();
  }

  return { ctx, unlock, enqueue, stop, setEnabled, isPlaying, get enabled() { return enabled; } };
}
