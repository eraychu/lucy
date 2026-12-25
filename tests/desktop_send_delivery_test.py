"""Masaüstü paneli: yazılan mesaj sunucudan kabul edilmeden balon olmaz, kaybolmaz ve tekrar gönderilmez.

Odak:
  * klasik erken submit koruması (modül yüklenemese bile sayfa yenilenmez, hiçbir şey göndermez),
  * panelin submit/ack davranışı (kabul edilene kadar girdi yerinde, ret halinde geri yükleme, mükerrer engeli),
  * avatar.js'in kalıcı komut kuyruğu / aynı kimlikle yeniden bağlanma davranışı (statik sözleşme).

Bağımsız çalışır: `python tests/desktop_send_delivery_test.py`
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"[OK] {name}")
    else:
        print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))
        FAILS.append(name)


def _extract_module(desk: str) -> str:
    m = re.search(r'<script type="module">\s*(.*?)\s*</script>', desk, re.S)
    assert m, "desktop.html içinde modül betiği bulunamadı"
    body = m.group(1)
    # Node'da doğrudan çalıştırmak için import satırlarını at; createAvatar/installGlobalLogging/hasToken dışarıdan verilir.
    body = re.sub(r"^\s*import\s+.*?;\s*$", "", body, flags=re.M)
    return body


NODE_HARNESS = r"""
const fs = require('fs');
const body = fs.readFileSync(0, 'utf8');
const guardScript = __GUARD_JSON__;

function makeEl(tag) {
  const el = {
    tag, listeners: {}, children: [], className: '', textContent: '', value: '',
    scrollTop: 0, scrollHeight: 1,
  };
  el.addEventListener = (type, fn) => { (el.listeners[type] = el.listeners[type] || []).push(fn); };
  el.appendChild = (c) => { el.children.push(c); };
  el.removeChild = (c) => { const i = el.children.indexOf(c); if (i >= 0) el.children.splice(i, 1); };
  Object.defineProperty(el, 'firstChild', { get: () => el.children[0] });
  return el;
}
const ids = ['log', 'status', 'state', 'send-state', 'stage', 'actions', 'composer', 'text', 'petbtn'];
const els = {};
for (const id of ids) els[id] = makeEl(id);
const document = {
  getElementById(id) { if (!els[id]) throw new Error('bilinmeyen öğe: ' + id); return els[id]; },
  createElement(tag) { return makeEl(tag); },
};

// Erken klasik koruma betiği gerçekten yalnızca varsayılan gönderimi durduruyor mu?
new Function('document', guardScript)(document);

let hasTokenNow = true;
const sent = [];
let commandSeq = 0;
let sendCapReached = false;
let onMessage = null;
const av = {
  state: 'idle',
  inject() {},
  sendCommand(text) {
    if (sendCapReached) return null;
    commandSeq += 1;
    const id = 'cmd-harness-' + commandSeq;
    sent.push({ id, text });
    return id;
  },
};
const env = {
  document,
  location: { href: '' },
  setInterval() { return 0; },
  clearInterval() {},
  fetch() { return Promise.resolve({ json() { return Promise.resolve({}); } }); },
  createAvatar(opts) { onMessage = opts.onMessage; return av; },
  installGlobalLogging() {},
  hasToken() { return hasTokenNow; },
};
new Function(...Object.keys(env), body)(...Object.values(env));

let fails = 0;
function assert(cond, msg) {
  if (!cond) { fails += 1; console.error('HARNESS FAIL: ' + msg); }
}
function typeText(value) {
  els.text.value = value;
  for (const fn of els.text.listeners.input || []) fn({ target: els.text });
}
function submit(value) {
  typeText(value);
  const ev = { prevented: false, preventDefault() { this.prevented = true; } };
  for (const fn of els.composer.listeners.submit || []) fn(ev);
  assert(ev.prevented, 'submit varsayılanı engellenmedi: ' + JSON.stringify(value));
}
function ack(obj) { onMessage({ type: 'command_ack', ...obj }); }
function bubbles(role) {
  return els.log.children.filter((c) => c.className === 'b ' + role).map((c) => c.textContent);
}
function status() { return els['send-state'].textContent; }

// 1) Anahtar yokken: gitmez, kullanıcı balonu yok, sistem uyarısı var, yazılan silinmez.
hasTokenNow = false;
submit('   ');
assert(sent.length === 0, 'boş mesaj gönderildi');
assert(bubbles('system').length === 0, 'boş mesaj için uyarı çıktı');
assert(els.text.value === '   ', 'boş mesaj girdiyi değiştirdi');
submit('gizli');
assert(sent.length === 0, 'anahtarsız mesaj sendCommand çağırdı');
assert(bubbles('system').length === 1 && bubbles('system')[0].includes('anahtar yok'), 'anahtar yok uyarısı yok');
assert(bubbles('user').length === 0, 'anahtarsız mesaj kullanıcı balonu çıkardı');
assert(els.text.value === 'gizli', 'anahtarsız mesaj girdiyi sildi');
assert(status() === '', 'anahtarsız mesaj gönderim durumu bıraktı: ' + JSON.stringify(status()));

// 2) Kabul edilene kadar balon yok, girdi silinmez; aynı metin ikinci kez yollanmaz.
els.log.children.length = 0;
hasTokenNow = true;
submit('birinci');
assert(sent.length === 1 && sent[0].text === 'birinci', 'birinci gönderilmedi');
assert(bubbles('user').length === 0, 'ack gelmeden kullanıcı balonu çıktı');
assert(els.text.value === 'birinci', 'ack gelmeden girdi silindi');
assert(status() === 'Gönderiliyor…', 'birinci gönderim durumu: ' + JSON.stringify(status()));

submit('  birinci  ');
assert(sent.length === 1, 'aynı bekleyen metin tekrar gönderildi');
assert(status() === 'Bu mesaj zaten gönderiliyor…', 'mükerrer durumu: ' + JSON.stringify(status()));
assert(bubbles('user').length === 0, 'mükerrer submit balon çıkardı');

submit('ikinci');
assert(sent.length === 2 && sent[1].text === 'ikinci', 'ikinci gönderilmedi');
assert(sent[0].id !== sent[1].id, 'iki komut aynı kimliği aldı');
assert(status() === 'Gönderiliyor…', 'iki bekleyen varken durum: ' + JSON.stringify(status()));

// 3) Bilinmeyen / bozuk / tekrar ack yeni balon ya da girdi değişikliği yapmaz.
ack({ id: 'cmd-yok', accepted: true });
ack({ id: 123, accepted: true });
ack({ id: sent[0].id, accepted: true });
assert(bubbles('user').length === 1 && bubbles('user')[0] === 'birinci', 'kabul balonu birinci değil');
assert(els.text.value === 'ikinci', 'birinci kabulü ikinci taslağı sildi');
assert(status() === 'Gönderiliyor…', 'birinci kabulünden sonra durum: ' + JSON.stringify(status()));
ack({ id: sent[0].id, accepted: true });
assert(bubbles('user').length === 1, 'tekrar ack ikinci balon çıkardı');
assert(els.text.value === 'ikinci', 'tekrar ack girdiyi değiştirdi');

// 4) Ret: balon yok, yeni taslak ezilmez; önceki metin görünür kalır; tekrar yok.
typeText('yeni taslak');
ack({ id: sent[1].id, accepted: false, reason: 'invalid_id' });
assert(bubbles('user').length === 1, 'ret kullanıcı balonu çıkardı');
assert(els.text.value === 'yeni taslak', 'ret dolu taslağı ezdi');
assert(status().includes('Gönderilemedi: invalid_id') && status().includes('Önceki metin korunuyor: ikinci'), 'ret durumu/önceki metin: ' + JSON.stringify(status()));
assert(sent.length === 2, 'ret otomatik tekrar denedi');

submit('üçüncü');
assert(sent.length === 3, 'üçüncü gönderilmedi');
typeText('');
ack({ id: sent[2].id, accepted: false });
assert(bubbles('user').length === 1, 'ret edilen üçüncü balon çıkardı');
assert(els.text.value === '', 'ret yeni boş taslağı ezdi');
assert(status().includes('Gönderilemedi: reddedildi') && status().includes('Önceki metin korunuyor: üçüncü'), 'varsayılan ret durumu/önceki metin: ' + JSON.stringify(status()));
assert(sent.length === 3, 'ret sonrası tekrar gönderim yok');

// 5) Ret sonrası aynı metin yeniden denenebilir, yeni kimlik alır; kabul eşleşen girdiyi temizler.
submit('üçüncü');
assert(sent.length === 4 && sent[3].id !== sent[2].id, 'ret sonrası yeni deneme yok/aynı kimlik');
ack({ id: sent[3].id, accepted: true });
assert(bubbles('user').length === 2 && bubbles('user')[1] === 'üçüncü', 'kabul balonu üçüncü değil');
assert(els.text.value === '', 'kabul eşleşen girdiyi temizlemedi');
assert(status() === '', 'son kabulden sonra durum temizlenmedi: ' + JSON.stringify(status()));

// 6) Birden çok bekleyen komut sıra dışı ack ile de tamamlanır.
submit('dört');
submit('beş');
assert(sent.length === 6, 'çoklu gönderimler eksik');
assert(els.text.value === 'beş', 'ikinci taslak girdide değil');
ack({ id: sent[5].id, accepted: true });
assert(bubbles('user').length === 3 && bubbles('user')[2] === 'beş', 'sıra dışı ilk kabul balonu yok');
assert(els.text.value === '', 'sıra dışı kabul eşleşen girdiyi temizlemedi');
assert(status() === 'Gönderiliyor…', 'hâlâ bekleyen varken durum: ' + JSON.stringify(status()));
ack({ id: sent[4].id, accepted: true });
assert(bubbles('user').length === 4 && bubbles('user')[3] === 'dört', 'ikinci kabul balonu yok');
assert(status() === '', 'son kabulden sonra durum: ' + JSON.stringify(status()));

// 7) Eşit metnin kullanıcı tarafından yeniden yazılmış hali de ack gelince korunur.
submit('altı');
typeText('  altı  ');
ack({ id: sent[6].id, accepted: true });
assert(bubbles('user').length === 5 && bubbles('user')[4] === 'altı', 'boşluklu kabul balonu yok');
assert(els.text.value === '  altı  ', 'ack daha yeni, eşit girdiyi sildi');

// 8) Teslim belirsizliği: bekleyen kayıt düşer, kullanıcının yeni taslağı korunur, kayıp/kabul denmez.
submit('belirsiz');
assert(sent.length === 8 && els.text.value === 'belirsiz', 'belirsiz gönderimi kurulamadı');
typeText('kullanıcının yeni taslağı');
const userBeforeUncertain = bubbles('user').length;
const systemBeforeUncertain = bubbles('system').length;
onMessage({ type: 'command_delivery_uncertain', id: 'cmd-yok' });
assert(bubbles('system').length === systemBeforeUncertain, 'bilinmeyen belirsizlik sistem balonu çıkardı');
onMessage({ type: 'command_delivery_uncertain', id: sent[7].id });
const uncertainBubble = bubbles('system')[bubbles('system').length - 1] || '';
assert(bubbles('system').length === systemBeforeUncertain + 1, 'belirsizlik sistem balonu yok');
assert(uncertainBubble.includes('ulaşmış olabilir') && uncertainBubble.includes('sohbette kontrol'), 'belirsizlik metni yönlendirmiyor: ' + JSON.stringify(uncertainBubble));
assert(uncertainBubble.includes('belirsiz'), 'belirsizlik uyarısı önceki metni göstermiyor: ' + JSON.stringify(uncertainBubble));
assert(!/kaybol|kabul/i.test(uncertainBubble), 'belirsizlik uyarısı kayıp/kabul iddia ediyor: ' + JSON.stringify(uncertainBubble));
assert(els.text.value === 'kullanıcının yeni taslağı', 'belirsizlik yeni taslağı değiştirdi');
assert(bubbles('user').length === userBeforeUncertain, 'belirsizlik kullanıcı balonu çıkardı');
assert(status() === '', 'belirsizlik sonrası durum temizlenmedi: ' + JSON.stringify(status()));
assert(sent.length === 8, 'belirsizlik otomatik yeniden gönderim yaptı');
submit('belirsiz');
assert(sent.length === 9 && sent[8].id !== sent[7].id, 'belirsizlik sonrası elle yeniden gönderim engellendi');
ack({ id: sent[8].id, accepted: true });

// 9) Bekleyen kapasitesi dolunca: sendCommand null, gönderim yok, sistem uyarısı var, yazılan kalır.
sendCapReached = true;
const sentBeforeCap = sent.length;
const userBeforeCap = bubbles('user').length;
const systemBeforeCap = bubbles('system').length;
submit('sınırda kalan');
assert(sent.length === sentBeforeCap, 'kapasite doluyken mesaj gönderildi');
assert(els.text.value === 'sınırda kalan', 'kapasite uyarısı yazılan metni sildi');
assert(bubbles('user').length === userBeforeCap, 'kapasite reddi kullanıcı balonu çıkardı');
assert(bubbles('system').length === systemBeforeCap + 1, 'kapasite dolunca sistem uyarısı yok');
const capBubble = bubbles('system')[bubbles('system').length - 1] || '';
assert(capBubble.includes('sınırı dolu') && capBubble.includes('korunuyor'), 'kapasite uyarısı yeterli değil: ' + JSON.stringify(capBubble));
assert(status().includes('sınırı dolu'), 'kapasite durumu yok: ' + JSON.stringify(status()));
sendCapReached = false;
submit('sınırda kalan');
assert(sent.length === sentBeforeCap + 1 && sent[sent.length - 1].text === 'sınırda kalan', 'kapasite sonrası yeniden deneme gitmedi');
assert(!sent.slice(0, -1).some((x) => x.text === 'sınırda kalan'), 'kapasite reddi pendingSends kaydı bıraktı');
ack({ id: sent[sent.length - 1].id, accepted: true });
assert(els.text.value === '', 'kapasite sonrası kabul taslağı temizlemedi');

process.exit(fails ? 1 : 0);
"""


def main() -> int:
    desk = (ROOT / "frontend" / "desktop.html").read_text(encoding="utf-8")
    av = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")

    # ---- desktop.html: erken koruma betiği ----
    guard_m = re.search(r"<script>\s*(.*?)\s*</script>", desk, re.S)
    module_m = re.search(r'<script type="module">', desk)
    check("erken klasik koruma betiği var ve modülden önce geliyor",
          bool(guard_m) and bool(module_m) and guard_m.start() < module_m.start())
    guard = guard_m.group(1) if guard_m else ""
    check("erken betik composer submit'ini dinliyor ve yalnızca preventDefault çağırıyor",
          "getElementById('composer')" in guard and "addEventListener('submit'" in guard
          and "preventDefault()" in guard and "e.preventDefault();" in guard)
    active_re = re.compile(
        r"\b(fetch|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|"
        r"sendCommand|import|eval|Function)\b|\.send\s*\("
    )
    check("erken betik hiçbir gönderim/ağ/depolama çağrısı içermiyor", not active_re.search(guard), guard)
    check("erken betik yalnızca tek preventDefault ifadesi taşıyor",
          guard.count("preventDefault") == 1 and guard.count("addEventListener") == 1)

    # ---- desktop.html: mevcut sözleşmeler korunuyor ----
    check("anahtar yok uyarısı korunuyor ve sendCommand'dan önce geliyor",
          "hasToken()" in desk and "anahtar yok" in desk
          and desk.index("anahtar yok") < desk.index("av.sendCommand(v)"))
    check("approval_note işleme korunuyor", "approval_note" in desk)
    check("send-state öğesi ve stili var",
          '<div id="send-state"></div>' in desk and "#send-state" in desk
          and desk.index("</form>") < desk.index('<div id="send-state"></div>'))

    # Submit bloğu (composer listener'dan petbtn listener'ına kadar).
    submit_start = desk.find("document.getElementById('composer').addEventListener('submit'", module_m.start())
    pet_start = desk.find("document.getElementById('petbtn')")
    submit_block = desk[submit_start:pet_start] if submit_start >= 0 and pet_start > submit_start else ""
    check("composer submit bloğu bulundu", bool(submit_block) and "av.sendCommand(v)" in submit_block)
    check("submit anında kullanıcı balonu çıkarılmıyor", "bubble('user'" not in submit_block)
    check("submit anında girdi temizlenmiyor",
          ".value = ''" not in submit_block and '.value = ""' not in submit_block)
    check("submit mükerrer bekleyeni sendCommand'dan önce engelliyor",
          "for (const item of pendingSends.values())" in submit_block
          and submit_block.index("item.text === v") < submit_block.index("av.sendCommand(v)")
          and "Bu mesaj zaten gönderiliyor" in submit_block)
    check("gönderilen kimlik pendingSends'e submit içinde kaydediliyor",
          "const id = av.sendCommand(v);" in submit_block and "pendingSends.set(id" in submit_block
          and submit_block.index("av.sendCommand(v)") < submit_block.index("pendingSends.set(id"))
    check("submit sendCommand null dönünce Türkçe uyarı verip taslağı koruyor",
          "if (!id) {" in submit_block
          and submit_block.index("if (!id) {") < submit_block.index("pendingSends.set(id")
          and "sınırı dolu" in submit_block and "korunuyor" in submit_block
          and "bubble('system', warning);" in submit_block)

    # handleCommandAck bloğu.
    ack_start = desk.find("function handleCommandAck(d)")
    ack_end = desk.find("function handleCommandUncertain", ack_start)
    if ack_end < 0:
        ack_end = desk.find("const av = createAvatar", ack_start)
    ack_block = desk[ack_start:ack_end] if ack_start >= 0 and ack_end > ack_start else ""
    check("handleCommandAck bilinmeyen/tekrar ack'i erken yok sayıyor",
          bool(ack_block) and "if (!item) return;" in ack_block
          and ack_block.index("if (!item) return;") < ack_block.index("pendingSends.delete(id)"))
    check("handleCommandAck kabulde yalnızca eşleşen girdiyi temizleyip balonu burada çıkarıyor",
          "bubble('user', item.text);" in ack_block
          and "inputRevision === item.inputRevision" in ack_block
          and "(inp.value || '').trim() === item.text" in ack_block
          and "inp.value = '';" in ack_block)
    reject_branch = ack_block.split("} else {", 1)[1] if "} else {" in ack_block else ""
    check("ret dalı balon/sendCommand/tekrar deneme içermiyor",
          bool(reject_branch) and "bubble(" not in reject_branch and "sendCommand" not in reject_branch
          and "editedWhilePending" in reject_branch
          and "Önceki metin korunuyor" in reject_branch
          and "inp.value = item.text;" in reject_branch)
    check("onMessage command_ack'i erken yakalayıp döndürüyor",
          "if (d.type === 'command_ack') { handleCommandAck(d); return; }" in desk)
    uncertain_start = desk.find("function handleCommandUncertain(d)")
    uncertain_end = desk.find("const av = createAvatar", uncertain_start)
    uncertain_block = desk[uncertain_start:uncertain_end] if uncertain_start >= 0 and uncertain_end > uncertain_start else ""
    check("command_delivery_uncertain bilinmeyen kimliği yok sayıp pendingSends'i taslaksız siliyor",
          "if (d.type === 'command_delivery_uncertain') { handleCommandUncertain(d); return; }" in desk
          and bool(uncertain_block) and "if (!item) return;" in uncertain_block
          and "pendingSends.delete(id);" in uncertain_block
          and "inp.value" not in uncertain_block and "inputRevision" not in uncertain_block
          and "bubble('system'" in uncertain_block
          and "ulaşmış olabilir" in uncertain_block and "sohbette kontrol" in uncertain_block)

    # ---- avatar.js: kalıcı komut kuyruğu / yeniden bağlanma ----
    check("avatar komut kuyruğu ve sayaç tanımlı",
          "const pendingCommands = new Map();" in av and "let commandSeq = 0;" in av)
    check("yeni komut kimliği crypto.randomUUID ve regex-güvenli yedek üretiyor",
          "crypto.randomUUID()" in av
          and "'cmd-' + Date.now().toString(36) + '-' + commandSeq.toString(36)" in av
          and ".slice(2, 10)" in av)
    check("sendCommand kimlik ve qt: s yükünü kuyruğa koyup hemen gönderiyor",
          "sendCommand(text) {" in av and "const id = newCommandId();" in av
          and "const s = qtSecret();" in av
          and "const payload = s ? { type: 'command', id, text, qt: s } : { type: 'command', id, text };" in av
          and "const item = { id, text, payload, sentOn: null, createdAt: Date.now(), expiryTimer: null };" in av
          and "pendingCommands.set(id, item);" in av
          and "schedulePendingExpiry(item);" in av
          and "sendPendingCommands();" in av)
    pending_fn_start = av.find("function sendPendingCommands()")
    pending_fn_end = av.find("let bodyReady", pending_fn_start)
    pending_fn = av[pending_fn_start:pending_fn_end] if pending_fn_start >= 0 and pending_fn_end > pending_fn_start else ""
    if not pending_fn:
        pending_fn = av[pending_fn_start:pending_fn_start + 900] if pending_fn_start >= 0 else ""
    check("sendPendingCommands aynı sokette ikinci kez yollamıyor, başarısız gönderimi tekrar denenecek şekilde bırakıyor",
          bool(pending_fn) and "item.sentOn === socket" in pending_fn
          and "socket.send(JSON.stringify(item.payload))" in pending_fn
          and "item.sentOn = socket" in pending_fn
          and pending_fn.index("item.sentOn === socket") < pending_fn.index("socket.send(")
          and pending_fn.index("socket.send(") < pending_fn.index("item.sentOn = socket"))
    win_m = re.search(r"const\s+COMMAND_RETRY_WINDOW_MS\s*=\s*(\d+)\s*;", av)
    win_ms = int(win_m.group(1)) if win_m else 0
    check("avatar komut yeniden deneme penceresi 240000 ms ve sunucu 300000 ms altında",
          win_ms == 240000 and win_ms < 300000
          and "_COMMAND_DEDUP_TTL = 300000 ms" in av and "300 sn" in av and "60 sn" in av)
    check("sendPendingCommands yeniden bağlanmada göndermeden önce süresi dolanları temizliyor",
          bool(pending_fn) and "expireDuePendingCommands();" in pending_fn
          and pending_fn.index("expireDuePendingCommands();") < pending_fn.index("for (const item of pendingCommands.values())")
          and "now - item.createdAt >= COMMAND_RETRY_WINDOW_MS" in av
          and "expirePendingCommand(id);" in av)
    check("avatar bekleyen komutları 64 ile sınırlayıp dolunca null dönüyor",
          "const MAX_PENDING_COMMANDS = 64;" in av
          and "if (pendingCommands.size >= MAX_PENDING_COMMANDS) return null;" in av)
    check("avatar her bekleyen için tek zamanlayıcı kurup expiry/ack'te temizliyor",
          "item.expiryTimer = setTimeout(" in av
          and "clearTimeout(item.expiryTimer);" in av
          and "function expirePendingCommand(id)" in av
          and "clearPendingCommandTimer(item);" in av
          and "pendingCommands.delete(id);" in av
          and "{ type: 'command_delivery_uncertain', id }" in av)
    av_ack_start = av.find("if (d.type === 'command_ack') {")
    av_ack_end = av.find("if (!bodyReady)", av_ack_start)
    av_ack_block = av[av_ack_start:av_ack_end] if av_ack_start >= 0 and av_ack_end > av_ack_start else ""
    check("avatar command_ack bekleyen komutun zamanlayıcısını temizleyip siliyor",
          bool(av_ack_block) and "clearPendingCommandTimer(pendingCommands.get(id));" in av_ack_block
          and "pendingCommands.delete(id);" in av_ack_block
          and av_ack_block.index("clearPendingCommandTimer") < av_ack_block.index("pendingCommands.delete(id)"))
    check("avatar command_ack'i bodyReady kontrolünden önce yakalayıp bekleyeni siliyor",
          "if (d.type === 'command_ack') {" in av
          and av.index("if (d.type === 'command_ack') {") < av.index("if (!bodyReady)")
          and "pendingCommands.delete(id)" in av
          and "if (onMessage) onMessage(d);" in av)
    check("avatar onopen bekleyen komutları yeni sokette gönderiyor",
          "sendOutfitReport();" in av and "sendPendingCommands();" in av
          and av.index("sendOutfitReport();", av.index("function connect()"))
          < av.index("sendPendingCommands();", av.index("function connect()")))
    check("avatar onclose yalnızca o sokete bağlı bekleyenlerin işaretini sıfırlıyor",
          "if (item.sentOn === socket) item.sentOn = null;" in av)
    check("avatar eski soket olaylarını yeni bağlantıya karıştırmıyor",
          "if (ws !== socket) { try { socket.close(); } catch { /* yoksay */ } return; }" in av
          and "if (ws !== socket) return;" in av
          and "if (ws === socket) { try { socket.close(); } catch { /* yoksay */ } }" in av)
    check("api.send eski davranışını koruyor",
          "send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); }," in av)
    check("avatar qt: s ifadesi korunuyor", "qtSecret()" in av and "qt: s" in av)

    # ---- panel davranışı (Node) ----
    node = shutil.which("node")
    if not node:
        check("Node davranış testi (node bulunamadı)", False, "node PATH'te yok")
    else:
        module_body = _extract_module(desk)
        harness = NODE_HARNESS.replace("__GUARD_JSON__", json.dumps(guard))
        proc = subprocess.run(
            [node, "-e", harness],
            input=module_body,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        check("panel davranış testi (Node) geçti", proc.returncode == 0,
              (proc.stderr or proc.stdout or "").strip()[:800])

    if FAILS:
        print(f"\n{len(FAILS)} kontrol başarısız:")
        for f in FAILS:
            print(" -", f)
        return 1
    print("\nTüm masaüstü gönderim kontrolleri geçti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
