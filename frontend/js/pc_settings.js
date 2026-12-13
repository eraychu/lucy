/**
 * "Ayarlar": the real settings that already exist in the backend, grouped and said in plain Turkish — what each one
 * changes for Eray. Sources: Lucy's modes (state_manager, POST /api/lucy/mode), user preferences of the settings
 * registry (core/config via /api/admin/settings + /api/admin/setting; only those the registry marks editable), the
 * body switch-off list (config/body_off.json via /api/pc/body-off). Launcher-only flags, the budget and the keys are
 * shown read-only with why. No personality sliders: her temperament is not a setting.
 */
import { esc, getJson, postJson } from '/static/js/pc_util.js';

const MODES = [
  ['proactive_chat', 'Kendiliğinden konuşma', 'Sen bir şey sormadan da bazen kendisi söze girer.'],
  ['screen_comments', 'Ekrandakine yorum', 'Ekranında gördüğü bir şeye ara sıra bir şey söyler.'],
  ['autonomous_movement', 'Kendi kendine dolaşma', 'Masaüstündeyken kendi isteğiyle yürür, yer değiştirir.'],
  ['pet_interactions', 'Dokunma tepkileri', 'Başını okşadığında ya da dürttüğünde bedeniyle tepki verir.'],
  ['quiet_mode', 'Sessiz mod', 'Açıkken kendiliğinden konuşmaz, yorum yapmaz, dolaşmaz; yalnız sen konuşunca cevap verir.'],
];
const PREFS = {
  'Ekran ve izleme': [
    ['watch.react', 'Birlikte izlerken yorum', 'Bir video izlerken ara sıra ne düşündüğünü söyler.'],
    ['screen.vision_on_change', 'Medya sayfasına bakma', 'Video ya da medya sayfası değişince ekrana bakıp ne olduğunu anlar.'],
    ['screen.listen_while_watching', 'Videonun sesini dinleme', 'Medya oynarken sesi yazıya çevirip ne konuşulduğunu bilir.'],
    ['omni.enabled', 'Sürekli ekran algısı', 'Ekranı sürekli izler, bir şey değişince fark eder (daha çok işlem gücü).'],
  ],
  'Sen ve varlığın': [
    ['presence.enabled', 'Yokluğunu fark etme', 'Sen yokken ya da boştayken kendiliğinden sesli konuşmaz; döndüğünü fark eder.'],
    ['addressee.other_names', 'Başkasına söylenen isimler', 'Cümlenin başında bu isimlerden biri geçerse sözün ona değil başkasına olduğunu anlar (virgülle ayır).'],
  ],
  'Hafıza': [
    ['memory.retention_days', 'Ham sohbetler kaç gün saklansın', 'Özetlendikten sonra ham mesajlar bu kadar gün tutulur (0 = hep).'],
    ['memory.clipboard_retention_days', 'Pano geçmişi kaç gün saklansın', 'Kopyaladıklarının geçmişi bu kadar gün tutulur (0 = hep).'],
  ],
};
const READONLY = [
  ['llm.daily_budget_usd', 'Günlük çizgi için sabit değer ($)', '0 = ayın kalanından kendiliğinden hesaplanır (aylık tavan ÷ kalan gün). Aşılınca Lucy daha seyrek bakar (ekonomi modu); seninle sohbeti etkilemez.'],
  ['llm.own_work_monthly_usd', 'Kendi işlerinin aylık havuzu ($)', 'Bu dolunca (ya da aylık tavan aşılınca) yalnız kendi işleri ay dönene kadar durur; aklı ve sohbet sürer.'],
  ['ozerklik.enabled', 'Kendi işlerini yapabilme', 'Sen yokken kendi işlerine bakabilmesi.'],
  ['task_engine.enabled', 'Çok adımlı işler', 'Bir isteği planlayıp adım adım bitirebilmesi.'],
  ['server.lan', 'Telefondan bağlanma', 'Ev ağından (telefondan) bu sayfalara erişim. Bu bilgisayarda sayfayı 127.0.0.1 yerine ağ adresiyle açarsan Lucy onu telefon sayar.'],
];

export function initSettings({ el, toast }) {
  el.innerHTML = `
    <div class="card"><h3>Kıyafet</h3>
      <div class="note">Her .vrm dosyası (model/ klasörü) bir kıyafettir; ad vermek için config/wardrobe.json. Senin seçimin hemen uygulanır; Lucy de kendi isteğiyle değiştirebilir. Değişince tüm görünümler (masaüstü, bu sayfa, telefon) modeli yeniden yükler; konuşma ve konum korunur.</div>
      <div id="stWard"></div></div>
    <div class="card"><h3>Bilgisayarla birlikte</h3><div id="stAuto"></div></div>
    <div class="card"><h3>Konuşma ve tepkiler</h3><div id="stModes"></div></div>
    <div class="card" id="stPrefs"><h3>Algı ve hafıza</h3><div class="body"></div></div>
    <div class="card"><h3>Beden hareketleri</h3>
      <div class="note">Kapalı listedeki hareketleri ne kendisi seçer ne de sayfalar kendiliğinden oynatır. Şüpheli liste yalnız senin notun; o hareketler açıktır.</div>
      <div id="stBody"></div></div>
    <div class="card"><h3>Kendi hayatı, bütçe ve bağlantı</h3>
      <div class="note">Bunlar başlatıcıdan ya da dosyadan belirlenir; burada yalnız görünür. Beyin ve anahtarlar "Gün ve yönetim" bölümündedir.</div>
      <div id="stRead"></div></div>`;
  const $ = (id) => el.querySelector('#' + id);
  let settings = [];
  let lucy = {};

  const sw = (on, attrs, dis = false) => `<button type="button" class="sw ${on ? 'on' : ''}" ${attrs} ${dis ? 'disabled' : ''}></button>`;
  const rowT = (t, d, ctl) => `<div class="set"><div class="t">${esc(t)}<small>${esc(d)}</small></div>${ctl}</div>`;

  function render() {
    const modes = lucy.modes || {};
    const qh = lucy.quiet_hours || {};
    $('stModes').innerHTML = MODES.map(([k, t, d]) => rowT(t, d, sw(!!modes[k], `data-mode="${k}"`))).join('')
      + rowT('Sessiz saatler', `Her gece ${qh.start || '23:30'}–${qh.end || '08:00'} arası kendiliğinden konuşmaz.`, sw(!!qh.enabled, 'data-qh="1"'));
    const by = new Map(settings.map((s) => [s.key, s]));
    $('stPrefs').querySelector('.body').innerHTML = Object.entries(PREFS).map(([g, items]) => `<div class="grp">${esc(g)}</div>`
      + items.map(([k, t, d]) => {
        const s = by.get(k);
        if (!s) return '';
        const dis = !s.editable;
        const extra = dis ? ' (başlatıcı belirliyor; buradan değişmez)' : '';
        if (s.type === 'bool') return rowT(t, d + extra, sw(!!s.value, `data-key="${k}"`, dis));
        return rowT(t, d + extra, `<input class="inp" data-key="${k}" value="${esc(s.value)}" ${dis ? 'disabled' : ''} />`);
      }).join('')).join('');
    $('stRead').innerHTML = READONLY.map(([k, t, d]) => {
      const s = by.get(k);
      const v = s ? (s.type === 'bool' ? (s.value ? 'açık' : 'kapalı') : String(s.value)) : '—';
      return rowT(t, d, `<span class="pill">${esc(v)}</span>`);
    }).join('');
  }

  async function renderBody() {
    let r;
    try { r = await getJson('/api/pc/body-off'); } catch (e) { $('stBody').textContent = 'Okunamadı: ' + e.message; return; }
    const item = (x, to, label) => `<div class="it"><b>${esc(x.ad)}</b>${x.ne ? ' — ' + esc(x.ne) : ''}
      <small>${esc(x.neden)}</small><div class="seg" style="margin:5px 0 0"><button type="button" class="chip" data-move="${esc(x.id)}" data-to="${to}">${label}</button></div></div>`;
    $('stBody').innerHTML = `<div class="grp">Kapalı</div><div class="list">${(r.kapali || []).map((x) => item(x, 'suphe', 'Aç (şüpheliye taşı)')).join('') || '<div class="note">Kapalı hareket yok.</div>'}</div>
      <div class="grp" style="margin-top:10px">Şüpheli (açık)</div><div class="list">${(r.suphe || []).map((x) => item(x, 'kapali', 'Kapat')).join('') || '<div class="note">—</div>'}</div>`;
  }

  async function renderWardrobe(msg = '') {
    let r;
    try { r = await getJson('/api/wardrobe'); } catch (e) { $('stWard').textContent = 'Okunamadı: ' + e.message; return; }
    const rows = r.outfits || [];
    if (!rows.length) { $('stWard').innerHTML = '<div class="note">model/ klasöründe .vrm dosyası yok.</div>'; return; }
    const err = r.error ? `<div class="note">Son deneme olmadı: ${esc(r.error.reason || '?')} — önceki kıyafet kaldı.</div>` : '';
    $('stWard').innerHTML = (msg ? `<div class="note">${esc(msg)}</div>` : '') + err + `<div class="chips">${rows.map((o) =>
      `<button type="button" class="chip ${o.current ? 'on' : ''}" data-outfit="${esc(o.id)}" ${o.ok ? '' : 'disabled'}
        title="${esc(o.ok ? (o.about || o.file) : o.file + ' — ' + o.detail)}">${esc(o.name)}${o.current ? ' (üzerinde)' : ''}${o.pending ? ' …' : ''}${o.ok ? '' : ' (kullanılamıyor)'}</button>`).join('')}</div>`;
  }

  async function renderAuto() {
    let on = false;
    try { on = !!(await getJson('/api/pc/autostart')).enabled; } catch { /* shown off */ }
    $('stAuto').innerHTML = rowT('Windows açılınca Lucy de başlasın',
      'Açıkken bilgisayarını açıp oturum açtığında Lucy kendiliğinden başlar (senin Başlangıç klasörüne bir kısayol konur; kapatınca kaldırılır).',
      sw(on, 'data-auto="1"'));
  }

  async function refresh() {
    renderAuto();
    renderWardrobe();
    try {
      const [s, ov] = await Promise.all([getJson('/api/admin/settings'), getJson('/api/admin/overview')]);
      settings = Array.isArray(s) ? s : [];
      lucy = ov.lucy || {};
      render();
    } catch (e) { $('stModes').textContent = 'Okunamadı: ' + e.message; }
    renderBody();
  }

  el.addEventListener('click', async (e) => {
    const t = e.target.closest('button');
    if (!t || t.disabled) return;
    try {
      if (t.dataset.mode) {
        await postJson('/api/lucy/mode', { modes: { [t.dataset.mode]: !t.classList.contains('on') } });
        toast('Güncellendi'); refresh();
      } else if (t.dataset.qh) {
        await postJson('/api/lucy/mode', { quiet_hours: { enabled: !t.classList.contains('on') } });
        toast('Güncellendi'); refresh();
      } else if (t.dataset.key) {
        const r = await postJson('/api/admin/setting', { key: t.dataset.key, value: !t.classList.contains('on') });
        toast(r.ok ? 'Kaydedildi' : (r.detail || 'Olmadı')); refresh();
      } else if (t.dataset.outfit) {
        t.disabled = true;
        toast('Kıyafet değişiyor…');
        const r = await postJson('/api/wardrobe', { id: t.dataset.outfit });   // answers after the views loaded it
        toast(r.durum === 'degisti' ? 'Kıyafet değişti' : (r.durum === 'zaten' ? 'Zaten üzerinde' : 'Olmadı'));
        renderWardrobe(r.say || r.detail || '');
      } else if (t.dataset.auto) {
        const r = await postJson('/api/pc/autostart', { on: !t.classList.contains('on') });
        toast(r.detail || (r.ok ? 'Tamam' : 'Olmadı')); renderAuto();
      } else if (t.dataset.move) {
        const r = await postJson('/api/pc/body-off', { id: t.dataset.move, to: t.dataset.to });
        toast(r.ok ? 'Liste güncellendi; yeni seçimlerde geçerli' : (r.detail || 'Olmadı')); renderBody();
      }
    } catch { toast('Bağlantı hatası'); }
  });
  el.addEventListener('change', async (e) => {
    const t = e.target;
    if (!t.dataset || !t.dataset.key || t.tagName !== 'INPUT') return;
    try {
      const r = await postJson('/api/admin/setting', { key: t.dataset.key, value: t.value });
      toast(r.ok ? 'Kaydedildi' : (r.detail || 'Olmadı'));
    } catch { toast('Bağlantı hatası'); }
  });
  return { refresh };
}
