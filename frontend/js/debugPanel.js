/**
 * Lucy Test / Debug Çekmecesi.
 *
 * Sağ altta küçük bir "⚙ Test" düğmesi; açılınca: durumlar, yüz ifadeleri,
 * aksiyonlar, Fizik/Rüzgar Testi, dudak kaydırıcısı ve paketteki tüm klipler.
 * Tüm eylemler avatar.js'in `av.debug` arayüzünü çağırır.
 */
import { pollRecent, clientLog } from './systemLog.js';

const EXPRESSIONS = ['neutral', 'happy', 'sad', 'angry', 'surprised', 'relaxed', 'shy', 'smug'];
const STATES = [['idle', 'İdle'], ['listening', 'Dinliyor'], ['thinking', 'Düşünüyor'], ['talking', 'Konuşuyor']];
const A = 'animations/vrma_gen/mixamo/';
const ACTIONS = [
  ['El salla', A + 'Waving.vrma'],
  ['Zıpla', A + 'female_locomotion_pack/jump.vrma'],
  ['Öne takla', A + 'Front Flip.vrma'],
  ['Ters takla', A + 'Backflip.vrma'],
  ['Yan takla', 'animations/vrma/Spin.vrma'],
  ['Dans', 'animations/vrma/Bling-Bang-Bang-Born.vrma'],
  ['Otur', A + 'Sitting_idle.vrma'],
  ['Eğil', 'animations/vrma/002_dogeza.vrma'],
  ['Kutla', A + 'Excited.vrma'],
  ['Dön', 'animations/vrma/Spin.vrma'],
  ['Yürü', A + 'Walking_inplace.vrma'],
  ['Koş', A + 'female_locomotion_pack/running.vrma'],
];

const CSS = `
#lucy-debug { position: fixed; right: 12px; bottom: 12px; z-index: 99999; font: 12px/1.35 system-ui, Segoe UI, Roboto, sans-serif; }
#lucy-debug-toggle { background: linear-gradient(135deg,#39e6ff,#4a7cff); color:#fff; border:0; border-radius: 16px; padding: 8px 12px; cursor:pointer; box-shadow:0 4px 14px rgba(0,0,0,.35); }
#lucy-debug-drawer { display:none; position:absolute; right:0; bottom:44px; width: 300px; max-height: 72vh; overflow-y:auto; background:rgba(14,18,32,.95); color:#e8ecff; border:1px solid #2a3560; border-radius:12px; padding:10px; box-shadow:0 10px 30px rgba(0,0,0,.5); }
#lucy-debug.open #lucy-debug-drawer { display:block; }
.ld-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }
.ld-head b { font-size:13px; letter-spacing:.5px; }
.ld-x { background:transparent; color:#8b95b8; border:0; cursor:pointer; font-size:16px; }
.ld-section { margin-bottom:8px; }
.ld-title { color:#8b95b8; font-size:11px; text-transform:uppercase; letter-spacing:.6px; margin:6px 0 4px; }
.ld-row { display:flex; flex-wrap:wrap; gap:5px; }
.ld-btn { background:#1b2440; color:#cfe0ff; border:1px solid #2a3560; border-radius:8px; padding:5px 8px; cursor:pointer; font-size:11px; }
.ld-btn:hover { background:#26325a; }
.ld-warn { background:#3a1b25; border-color:#7a2a44; color:#ffb3c6; }
.ld-slider { width:100%; }
.ld-note { color:#6f7aa0; font-size:10px; margin-top:4px; }
.ld-logbox { max-height:150px; overflow-y:auto; background:#0a0e1a; border:1px solid #2a3560; border-radius:8px; padding:6px; font:10px/1.35 ui-monospace, Consolas, monospace; margin-bottom:4px; }
.ld-logline { white-space:pre-wrap; word-break:break-word; }
.ld-logline.err { color:#ff6b81; }
.ld-logline.warn { color:#ffd166; }
.ld-logline.info { color:#9fb3d9; }
.ld-logline.dbg { color:#5c6b8a; }
`;

function injectStyles() {
  if (document.getElementById('lucy-debug-style')) return;
  const st = document.createElement('style');
  st.id = 'lucy-debug-style';
  st.textContent = CSS;
  document.head.appendChild(st);
}

function groupName(k) {
  if (k.includes('/Gestures Pack Basic/')) return 'Gesture Pack (kısa jestler)';
  if (k.includes('female_locomotion_pack')) return 'Locomotion (yürü/koş/zıpla)';
  if (k.startsWith('animations/vrma_xr/')) return 'VR (vrma_xr)';
  if (k.startsWith('animations/vrma_gen/mixamo/')) return 'Mixamo';
  return 'El yapımı (vrma)';
}
function shortName(k) { return k.split('/').pop().replace(/\.vrma$/i, ''); }

export function createDebugPanel(av) {
  if (!av || !av.debug) { console.warn('[debug] av.debug yok, panel kurulmadı'); return; }
  injectStyles();

  const root = document.createElement('div');
  root.id = 'lucy-debug';
  const toggle = document.createElement('button');
  toggle.id = 'lucy-debug-toggle';
  toggle.textContent = '⚙ Test';
  const drawer = document.createElement('div');
  drawer.id = 'lucy-debug-drawer';
  root.append(toggle, drawer);
  document.body.appendChild(root);

  const head = document.createElement('div');
  head.className = 'ld-head';
  head.innerHTML = '<b>Lucy • Animasyon Test</b>';
  const x = document.createElement('button');
  x.className = 'ld-x'; x.textContent = '×';
  head.appendChild(x);
  drawer.appendChild(head);

  toggle.addEventListener('click', () => root.classList.toggle('open'));
  x.addEventListener('click', () => root.classList.remove('open'));

  const body = document.createElement('div');
  drawer.appendChild(body);

  // 📋 Canlı SystemLog (en üst bölüm)
  const logRow = section('📋 Canlı SystemLog');
  const logBox = document.createElement('pre');
  logBox.className = 'ld-logbox';
  logBox.textContent = '(yükleniyor…)';
  logRow.parentNode.appendChild(logBox);

  const logBtnRow = document.createElement('div');
  logBtnRow.className = 'ld-row';
  logRow.parentNode.appendChild(logBtnRow);
  const copyBtn = document.createElement('button');
  copyBtn.className = 'ld-btn';
  copyBtn.textContent = 'Logları Kopyala (Bugfix İçin)';
  copyBtn.addEventListener('click', () => copyAll());
  logBtnRow.appendChild(copyBtn);

  const panelBtn = document.createElement('button');
  panelBtn.className = 'ld-btn';
  panelBtn.textContent = 'Panel Modu';
  panelBtn.addEventListener('click', () => { location.href = '/desktop'; });
  logBtnRow.appendChild(panelBtn);

  async function refreshLogs() {
    try {
      const data = await pollRecent(50);
      const lines = (data && data.lines) || [];
      if (!lines.length) { logBox.textContent = '(henüz log yok)'; return; }
      logBox.innerHTML = '';
      for (const line of lines) {
        const div = document.createElement('div');
        const cls = /\[(ERROR|CRITICAL)\]/.test(line) ? 'err'
          : /\[WARNING\]/.test(line) ? 'warn'
            : /\[DEBUG\]/.test(line) ? 'dbg' : 'info';
        div.className = 'ld-logline ' + cls;
        div.textContent = line;
        logBox.appendChild(div);
      }
      logBox.scrollTop = logBox.scrollHeight;
    } catch (e) { /* yoksay */ }
  }

  function stateSummary() {
    try {
      const e = (av.engine) || {};
      const m = e.movement || {};
      const a = e.anim || {};
      let spring = 0;
      try {
        const s = m.vrm && m.vrm.springBoneManager;
        if (s && s.joints) {
          spring = (typeof s.joints[Symbol.iterator] === 'function')
            ? [...s.joints].length : Object.keys(s.joints).length;
        }
      } catch (x) { /* yoksay */ }
      return [
        'time: ' + new Date().toISOString(),
        'url: ' + location.href,
        'state: ' + av.state,
        'useClips: ' + e.useClips,
        'baseUrl: ' + (m.baseUrl || '-'),
        'isExternalPlaying: ' + !!m.isExternalPlaying,
        'anim.state: ' + (a.state || '-'),
        'springBones: ' + spring,
        'wind: ' + ((e.springTuner && e.springTuner.wind) || 0),
        'springCats: ' + JSON.stringify((e.springTuner && e.springTuner.summary) || {}),
        'ua: ' + navigator.userAgent,
      ].join('\n');
    } catch (err) { return 'state summary error: ' + err; }
  }

  async function copyAll() {
    let lines = [];
    try { const d = await pollRecent(50); lines = (d && d.lines) || []; } catch (e) { /* yoksay */ }
    const text = '===== Lucy SystemLog (son 50) =====\n' + lines.join('\n')
      + '\n\n===== Durum Özeti =====\n' + stateSummary()
      + '\n\n===== Sağlık / Poz İzi =====\n' + (lastHealth || '-');
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) { /* fallback */ }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); ok = true;
      } catch (e) { /* yoksay */ }
    }
    copyBtn.textContent = ok ? 'Kopyalandı ✓' : 'Kopyalanamadı';
    setTimeout(() => { copyBtn.textContent = 'Logları Kopyala (Bugfix İçin)'; }, 1500);
    clientLog('info', 'debug', ok ? 'loglar kopyalandı' : 'kopyalama başarısız');
  }

  setInterval(refreshLogs, 1000);
  refreshLogs();

  // 🩺 Faz 0: yutulan hata sayacı + poz izi (Python + JS)
  const healthRow = section('🩺 Sağlık: yutulan hata + poz izi');
  const healthBox = document.createElement('pre');
  healthBox.className = 'ld-logbox';
  healthBox.textContent = '(yükleniyor…)';
  healthRow.parentNode.appendChild(healthBox);
  let lastHealth = '';

  async function refreshHealth() {
    if (!root.classList.contains('open')) return;
    const out = [];
    try {
      const r = await fetch('/api/debug/health', { cache: 'no-store' });
      const d = await r.json();
      const sw = d.swallowed || {};
      out.push(`_swallowed toplam: ${sw.total ?? '?'}`);
      for (const t of sw.top || []) out.push(`  ${t.count}× ${t.where}`);
      const bs = d.bus || {};
      out.push(`-- olay yolu: ${bs.error_count ?? 0} hata | modüller: ${(d.modules || []).map(m => m.name + (m.enabled ? '' : '(kapalı)')).join(', ') || '-'} --`);
      for (const e of (bs.errors || []).slice(-3)) out.push(`BUS HATA ${e.module} <- ${e.topic}: ${e.error}`);
      for (const v of (d.voice || []).slice(-3)) {
        out.push(`${v.spoken ? 'SÖYLEDİ' : 'SUSTU'} [${v.intent}] ${v.text || ''} ${v.reason ? '(' + v.reason + ')' : ''}`);
      }
      const br = (d.lifecycle || {}).brain;
      if (br) {
        const bad = br.state === 'down' || br.state === 'gave_up';
        out.push(`${bad ? 'BEYİN ÇÖKTÜ' : '-- beyin'}: ${br.state} (${br.for_sec} sn) | yeniden başlatma ${br.restarts}`
          + `${br.last_error ? ' | son hata: ' + br.last_error : ''}${bad ? '' : ' --'}`);
      }
      const lt = d.latency || {};
      if (lt.turns) {
        const f = (k, label) => (lt[k] ? `${label} ${lt[k].p50}/${lt[k].p95}` : '');
        out.push(`-- gecikme (ms, p50/p95, ${lt.turns} tur): `
          + [f('first_audio', 'ilk ses'), f('first_sentence', 'ilk cümle'), f('llm_first_token', 'ilk token'),
             f('llm_first_done', 'araç LLM'), f('stt_done', 'STT')].filter(Boolean).join(' | ') + ' --');
      }
      const om = d.omni || {};
      if (om.enabled) {
        const at = om.attention || {};
        out.push(`-- Omni: ${om.running ? (om.paused ? 'DURDU (' + om.paused + ')' : 'açık') : 'kapalı'} | `
          + `kare ${om.frames} (${om.frames_mb} MB) | ${om.tick_ms} ms | ilginçlik ${at.score ?? '-'} `
          + `| kolaj ${at.collages_hour ?? 0}/saat --`);
        if ((at.reasons || []).length) out.push(`  neden: ${at.reasons.join(', ')}`);
        if (at.last_result) out.push(`  son kolaj: ${at.last_result}`);
        if (at.skipped) out.push(`  atlandı: ${at.skipped}`);
      }
      const ini = d.initiative || {};
      if (ini.activity) {
        out.push(`-- inisiyatif: ${ini.activity} | sıkılma ${ini.boredom} | rica ${ini.restraint} --`);
        for (const x of (ini.decisions || []).slice(-3)) out.push(`  ${x.kind}: ${x.text}`);
      }
      const act = d.activity || {};
      if (act.count !== undefined) {
        // Lucy'nin KANITLI etkinliği (core/activity): odak, duraklatılan, arka plan, son değişiklikler.
        const fmt = (x) => `${x.kind}${x.goal ? ' "' + x.goal + '"' : ''} [${x.origin}, kanıt ${x.evidence?.source} ${x.evidence?.age_sec}s]`;
        out.push(`-- Etkinlik: ${act.focus ? fmt(act.focus) : 'dinleniyor (kanıtlı etkinlik yok)'} --`);
        for (const x of act.paused || []) out.push(`  duraklatıldı: ${fmt(x)}`);
        for (const x of act.background || []) out.push(`  arka plan: ${fmt(x)}`);
        for (const h of (act.recent || []).slice(-3)) out.push(`  ${h.change}: ${h.kind}${h.outcome ? ' (' + h.outcome + ')' : ''}`);
      }
      const ac = d.actions || {};
      if ((ac.unconfirmed || []).length) out.push(`doğrulanmayan aksiyon: ${ac.unconfirmed.join(', ')}`);
      const ps = d.posture || {};
      out.push(`-- PostureMachine: ${ps.base ?? '?'}${ps.locked ? ' (kilitli)' : ''} --`);
      for (const v of (ps.decisions || []).slice(-5)) {
        out.push(`${v.accepted ? '✓' : '✗'} ${v.source} ${v.old}->${v.requested}: ${v.why}`);
      }
      out.push('-- poz izi (Python) --');
      for (const e of (d.pose_trace || []).slice(-8)) {
        out.push(`${e.source} | ${e.old} ${e.ignored ? '-x>' : '->'} ${e.new} | ${e.reason || '-'}`);
      }
    } catch (e) { out.push('(sağlık uç noktası yok: ' + (e?.message || e) + ')'); }
    out.push('-- poz izi (JS) --');
    try {
      for (const e of ((av.debug && av.debug.poseTrace && av.debug.poseTrace()) || []).slice(-8)) {
        out.push(`${e.source} | ${e.from} ${e.ignored ? '-x>' : '->'} ${e.to}`);
      }
    } catch (e) { /* yoksay */ }
    lastHealth = out.join('\n');
    healthBox.textContent = lastHealth;
  }
  setInterval(refreshHealth, 2000);
  toggle.addEventListener('click', () => refreshHealth());

  function section(title) {
    const s = document.createElement('div');
    s.className = 'ld-section';
    const t = document.createElement('div');
    t.className = 'ld-title'; t.textContent = title;
    const row = document.createElement('div');
    row.className = 'ld-row';
    s.append(t, row);
    body.appendChild(s);
    return row;
  }
  function btn(row, label, onClick, cls) {
    const b = document.createElement('button');
    b.className = 'ld-btn' + (cls ? ' ' + cls : '');
    b.textContent = label;
    b.addEventListener('click', onClick);
    row.appendChild(b);
    return b;
  }

  // Durumlar
  const stRow = section('Durumlar');
  for (const [id, label] of STATES) btn(stRow, label, () => av.debug.setState(id));
  btn(stRow, 'Durdur / İdle', () => av.debug.stop(), 'ld-warn');

  // Yüz ifadeleri
  const exRow = section('Yüz İfadeleri');
  for (const e of EXPRESSIONS) btn(exRow, e, () => av.debug.setExpression(e));

  // Aksiyonlar
  const acRow = section('Aksiyonlar / Jestler');
  for (const [label, url] of ACTIONS) btn(acRow, label, () => av.debug.playClip(url));

  // Fizik / rüzgar testi
  const phRow = section('Fizik / Rüzgar Testi');
  btn(phRow, 'Salla (saç/etek dalgalansın)', () => av.debug.shake());

  const windWrap = document.createElement('div');
  windWrap.className = 'ld-row';
  windWrap.style.width = '100%';
  windWrap.style.marginTop = '4px';
  const windLabel = document.createElement('span');
  windLabel.className = 'ld-note';
  windLabel.textContent = 'Rüzgar: 0.00';
  const windSlider = document.createElement('input');
  windSlider.type = 'range'; windSlider.min = '0'; windSlider.max = '1'; windSlider.step = '0.05'; windSlider.value = '0';
  windSlider.className = 'ld-slider';
  windSlider.addEventListener('input', () => {
    const v = parseFloat(windSlider.value);
    av.debug.setWind(v);
    windLabel.textContent = 'Rüzgar: ' + v.toFixed(2);
    // Rüzgarı gerçek duruma yaz (character_state.json 'wind' alanı).
    try { av.reportState({ wind: v }); } catch (e) { /* yoksay */ }
  });
  windWrap.appendChild(windLabel);
  windWrap.appendChild(windSlider);
  phRow.parentNode.appendChild(windWrap);
  btn(phRow, 'Rüzgarı Sıfırla', () => { windSlider.value = '0'; av.debug.setWind(0); windLabel.textContent = 'Rüzgar: 0.00'; });

  // Yürüme / derinlik: pencere yüksekliği değişir → karakter büyür/küçülür.
  const wRow = section('Yürüme / Derinlik');
  btn(wRow, 'Yaklaş (büyü)', () => av.debug.walk('forward'));
  btn(wRow, 'Uzaklaş (küçül)', () => av.debug.walk('back'));
  btn(wRow, 'Sola', () => av.debug.walk('left'));
  btn(wRow, 'Sağa', () => av.debug.walk('right'));
  btn(wRow, 'Dur', () => av.debug.walk('stop'), 'ld-warn');

  // Tutma fiziği testi + canlı ölçümler (kadraj/sallanma/kumaş).
  const hRow = section('Tutma / Sallanma');
  btn(hRow, 'Tutma Testi (salla + bırak)', () => av.debug.holdTest());
  const metrics = document.createElement('pre');
  metrics.className = 'ld-logbox';
  metrics.style.marginTop = '6px';
  metrics.textContent = '(ölçüm yok)';
  hRow.parentNode.appendChild(metrics);
  setInterval(() => {
    try {
      const fm = av.debug.frameMetrics() || {};
      const hs = av.debug.holdState() || {};
      const ch = hs.channels || {};
      const e = av.engine || {};
      const sp = (e.springTuner && e.springTuner.getSummary && e.springTuner.getSummary()) || {};
      const ext = sp.ext || {};
      metrics.textContent = [
        `kadraj: feet=${fm.feetGapPx}px head=${fm.headGapPx}px px=${fm.charPxHeight}/${fm.expectedPxHeight}`,
        `pencere: ${fm.w}x${fm.h} aspect=${fm.aspect} depth=${fm.depth} winH=${fm.winH}`,
        `kamera: dist=${fm.dist} distScale=${fm.distScale} lift=${fm.liftPx}px`,
        `poz: ${hs.pose} held=${hs.held} w=${ch.weight} lean=${ch.lean} leg=${ch.leg}`,
        `hareket: vx=${ch.vx} vy=${ch.vy} accel=(${ch.accel ? ch.accel.x : '-'},${ch.accel ? ch.accel.y : '-'})`,
        `spring: ${sp.total} joint profile=${sp.profile} fast=${sp.fast} drag=${sp.drag} sway=${sp.sway} colliders=${sp.colliders}`,
        `göz: aktif=${(av.debug.gazeState() || {}).active} shy=${(av.debug.gazeState() || {}).shy} prox=${(av.debug.gazeState() || {}).proximity}`,
      ].join('\n');
    } catch (e) { /* yoksay */ }
  }, 500);

  // Etkileşim / ruh hali: headpat, poke, mood, collider.
  const iRow = section('Etkileşim / Ruh Hali');
  btn(iRow, 'Baş Okşama Testi', () => av.debug.headpatTest(1600));
  btn(iRow, 'Poke: Kafa', () => av.debug.poke('head'));
  btn(iRow, 'Poke: Göğüs', () => av.debug.poke('chest'));
  btn(iRow, 'Poke: Karın', () => av.debug.poke('waist'));
  btn(iRow, 'Otur (ledge)', () => av.setPose('sitting'));
  const moodBox = document.createElement('pre');
  moodBox.className = 'ld-logbox';
  moodBox.style.marginTop = '6px';
  moodBox.textContent = '(etkileşim ölçümü yok)';
  iRow.parentNode.appendChild(moodBox);
  setInterval(() => {
    try {
      const it = av.debug.interactionState() || {};
      const pat = it.pat || {};
      const gz = av.debug.gazeState() || {};
      const col = av.debug.colliders() || {};
      moodBox.textContent = [
        `ruh: affection=${it.affection} annoyance=${it.annoyance} mood=${it.mood}`,
        `headpat=${it.headpats} poke=${it.pokes} shake=${it.shakes} pat=${pat.active ? 'OKŞANIYOR' : 'yok'} strokes=${pat.strokes}`,
        `hover=${it.hoverRegion} imleç=(${it.pointer ? it.pointer.x : '-'},${it.pointer ? it.pointer.y : '-'}) ${it.pointer && it.pointer.pressed ? 'BASILI' : ''}`,
        `göz: ${gz.active ? 'TAKİP' : 'pasif'} prox=${gz.proximity} shy=${gz.shy}`,
        `collider: ${col.count || 0} küre / ${col.skirtJoints || 0} etek joint`,
      ].join('\n');
    } catch (e) { /* yoksay */ }
  }, 500);

  // Dudak senkronu
  const lipRow = section('Dudak Senkronu (ağız açıklığı)');
  const slider = document.createElement('input');
  slider.type = 'range'; slider.min = '0'; slider.max = '1'; slider.step = '0.05'; slider.value = '0';
  slider.className = 'ld-slider';
  slider.addEventListener('input', () => av.debug.setMouth(parseFloat(slider.value)));
  lipRow.appendChild(slider);
  btn(lipRow, 'Kapat', () => { slider.value = '0'; av.debug.setMouth(0); });

  // Tüm klipler (paketten dinamik)
  const allRow = section('Tüm Klipler (paket)');
  const note = document.createElement('div');
  note.className = 'ld-note';
  note.textContent = 'Yükleniyor…';
  allRow.parentNode.appendChild(note);

  av.debug.listClips().then((keys) => {
    note.textContent = keys.length ? `${keys.length} klip yüklü` : 'Klip bulunamadı (paket yok)';
    const byGroup = {};
    for (const k of keys) (byGroup[groupName(k)] ||= []).push(k);
    for (const [g, list] of Object.entries(byGroup)) {
      const row = section(`${g} (${list.length})`);
      for (const k of list.sort()) btn(row, shortName(k), () => av.debug.playClip(k));
    }
  }).catch(() => { note.textContent = 'Klip listesi alınamadı'; });
}
