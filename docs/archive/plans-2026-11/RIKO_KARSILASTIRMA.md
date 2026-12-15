# Riko ↔ Lucy/Jarvis Kıyaslama ve Animasyon Entegrasyon Raporu

> Bu belge, Riko referans projesinin animasyon/fizik/mimik motorunun Lucy'ye
> entegrasyonunu ve iki projenin karşılaştırmasını kaydeder. Sonraki aşamalarda
> (otonom duygu tetikleme, desktop pet geçişi) referans alınmak üzere yazıldı.

- **Kapsam**: `Project Riko Desktop/client/**` ve `server/**` kaynakları.
- **Hedef proje**: `c:\Users\Eraychu\Jarvis` (Lucy / Jarvis).
- **Teknoloji**: three.js r180, `@pixiv/three-vrm` 3.5.5, `@pixiv/three-vrm-animation` 3.4.1, `animations.pak` (RKAP, 87 klip).

---

## 1. Yönetici Özeti (bu aşamada yapılanlar)

1. Riko'nun **durum tabanlı prosedürel baş/göz/blink motoru** birebir port edildi.
2. **"Şiddetli kafa sallama" bug'ı** bulundu ve düzeltildi (aşağıda).
3. Konuşma sırasında **jest katmanı** eklendi (`speechGesture.js`).
4. **Idle koreografisi** eklendi (`idleChoreography.js`).
5. **Test/Debug çekmecesi** eklendi (`debugPanel.js`) — 87 klip + ifadeler + fizik testi.
6. SpringBone fiziği doğrulandı (Lucy modelinde **199 eklem**, hareket ediyor).

---

## 2. "Şiddetli Kafa Sallama" Bug'ı — Kök Neden ve Düzeltme

### Kök neden
Eski `animationManager.js` içindeki konuşma durumu şu formülü kullanıyordu:

```js
this.headTgt.x = Math.sin(phase) * cfg.nodIntensity + this.headTgt.x * 0.85; // HATALI
```

Bu bir IIR (birikimli) rezonanstır: `y[n] = 0.12·sin[n] + 0.85·y[n-1]`.
Genlik sürekli büyüyerek ~25–46°'ye ulaşıyordu → "şiddetle kafa sallama".

### Düzeltme
Riko'nun `updateTalkingState` fonksiyonu **mutlak atama + yumuşak sönüm** kullanır:

```js
this.headTgt.x = nodStrength * this.config.headNod;   // birikim yok
this.headTgt.y *= 0.95;   // dönüşü söndür
this.headTgt.z *= 0.94;   // eğmeyi söndür
```

Riko config değerleri: `nodIntensity 0.4`, `nodFrequency 1.4`, `nodVariation 0.6`,
`headNod 0.2`, `tiltIntensity 0.08`, `tiltChance 0.25`, `occasionalTurn 0.2`,
`nodChangeInterval 1.5` → **maks ~2.7°**.

### Ölçülen sonuç (gerçek tarayıcı)
| Metrik | Önce (hatalı) | Sonra (düzeltilmiş) |
|---|---|---|
| Maks kafa nodu (konuşurken) | ~0.45–0.80 rad (~25–46°) | **0.0134 rad (~0.77°)** |

---

## 3. Animasyon Mimarisi — Katman Karşılaştırması

Riko'nun canlılığı tek dosyada değil, sorumlulukların ayrılmasındadır:

| Katman | Riko | Lucy (bizim) | Durum |
|---|---|---|---|
| Gövde/bacak/kol klipleri | `MovementController` + `AnimationMixer` | `frontend/js/vrm/movementController.js` | ✅ Port edildi |
| Baş/göz/blink mikro-hareket | `AnimationManager` (state machine) | `frontend/js/vrm/animationManager.js` | ✅ **Birebir port** |
| Yüz ifadesi + dudak senkronu | `AudioManager` (Web Audio analiz) | `frontend/js/vrm/face.js` (sunucu RMS → visem) | ✅ Uyarlandı |
| Konuşma sırasında jest | LLM `<emote:>` etiketi → klip | `frontend/js/vrm/speechGesture.js` (ses onset + duygu) | ✅ Eklendi |
| Boşta koreografi | `WaitingMotion` (Look Around, 12s+) | `frontend/js/vrm/idleChoreography.js` | ✅ Eklendi |
| Fizik (saç/etek) | `vrm.update(dt)` → SpringBone | aynı (vrm.update) | ✅ Aktif (199 eklem) |
| Animasyon paketi | `animations.pak` (RKAP) | `frontend/animations/animations.pak` | ✅ Kopyalandı |

**Kritik teknik**: Riko'da `AnimationManager`, `AnimationMixer`'dan **sonra** çalışıp
`neck` rotasyonunu mixer'ın üzerine yazar. Böylece gövde gerçek klipten, baş/göz
ise prosedürel mikro-hareketten gelir. Biz de aynı sırayı kullanıyoruz:
`movement.update → anim.update → face.update → vrm.update`.

---

## 4. Riko'nun Bizden İyi Yaptıkları (Kıyaslama)

### Animasyon & Doğallık
- **Birebir port edilen mikro-motor**: fizik tabanlı baş hareketi (`smoothEase`:
  `acceleration 0.005`, `damping 0.88`, duruma göre çarpan). ✅ Alındı.
- **Konuşma davranışı**: değişken frekans/genlik, %15 mikro-duraklama, eğme/dönüş. ✅ Alındı.
- **Konuşma jestleri**: `<emote:>` semantiği ile klip tetikleme. ⮕ Bizde ses onset + duygu ile basitleştirildi (`speechGesture.js`).
- **Idle koreografi**: boşta Look Around. ✅ Alındı (`idleChoreography.js`).
- **AnimationMixer crossfade** + additive jest katmanı + kök hareket yönetimi. ✅ Alındı (FAZ A).
- **Animasyon paket formatı (RKAP)**: tek binary, int16 kuantize quaternion (asset koruma + tek dosya). ✅ Kullanılıyor.

### Ses & Dudak Senkronu
- Riko **tarayıcıda** canlı 5-fonem visem (RMS + spektral centroid) hesaplar.
- Bizde ses Python tarafında çalındığı için (pygame/sounddevice) tarayıcı sesi göremez;
  sunucu **RMS zarfı** gönderir, `face.js` bunu viseme dağıtır. İşlevsel eşdeğer,
  ama Riko'nun spektral ayrımı daha isabetli fonem üretir.
- ⮕ **Öneri (FAZ B)**: TTS'ten gelen dalga üzerinden sunucuda hafif bir spektral
  centroid de hesaplanıp `lip_sync` mesajına `shape` alanı eklenebilir.

### Gecikme (Latency)
- Riko: `server/latency.py` — tur başına JSONL stopwatch (`asr_ms`, `llm_r1_connect_ms`,
  `first_audio_at_ms`, `tts_first_ms`), soğuk/ılık medyan raporu.
- Riko: **LLM stall guard** (httpx read-timeout + retry, sessiz akışı 15–62s → ~9s).
- Bizde: `core/metrics.py` var ama bu kadar hedefli değil; stall guard yok.
- ⮕ **Öneri (FAZ B)**: `latency.py` benzeri tur-loglama + `llm_gateway`'e stall guard.

### Ses İşleme (ASR/TTS)
- Riko: Groq Whisper (ASR), GPT-SoVITS/Fish (TTS), per-karakter TTS backend seçimi.
- Riko: `OrderedPlaybackWorker` — ses + ifade + jest için tek FIFO kuyruk; `EMOTE→TEXT`
  ve `EMOTE→EMOTE` arasında 0.1s "stylistic pause"; kuyruk boşalınca idle reset.
- Bizde: `speaker.py` akışı + RMS zarfı; animasyon ayrı bir kanal.
- ⮕ **Öneri (FAZ B)**: `OrderedPlaybackWorker` benzeri bir kuyruk; ses ve
  animasyon komutlarını tek sıraya koyarak yarış koşullarını azaltır.

### Hafıza
- Riko: FAISS + MiniLM embedding ile uzun-dönem hafıza, kayan pencere **gist** özeti,
  dedup eşiği, benzerlik eşiği.
- Bizde: `memory/` ve `core/` modülleri var; Riko kadar modüler değil.
- ⮕ **Öneri (FAZ B)**: gist (kayan özet) + embedding tabanlı hatırlama.

### Arayüz / UI
- Riko: modüler "shell" (tokens.css, theme, viewport, settings, library, memories),
  ayrı Photo Studio, altyazı overlay, fps metre, VAD.
- Bizde: minimal `index.html` + mobil `mobile.html`.
- Bu aşamada **test çekmecesi** eklendi (114 buton) — hızlı görsel doğrulama için.

### Sağlamlık / Dayanıklılık
- Riko: WS exponential backoff, `webglcontextlost` → reload, pixel ratio cap + maxFps,
  mobil ısı optimizasyonu. ✅ WS backoff + context-lost bizde de var.
- ⮕ **Öneri**: `pixelRatioCap`/`maxFps` mobil için (FAZ B).

### Kod Mimarisi
- Riko: her modül docstring + `__main__` self-check + coverage raporu; test edilebilir.
- Bizde: modüller açıklamalı; `node --check` + gerçek tarayıcı duman testleriyle doğrulandı.

---

## 5. Bizim Daha İyi Olduğumuz Yönler (adil kıyas)

- **Kod içi prosedürel aksiyon yedeği**: paket yoksa eski `Motion`/`Behavior` motoru
  devreye girer (Riko'da bu kadar net bir yedek yok). ✅ Doğrulandı.
- **Global imleç takibi + şeffaf her-zaman-üstte pencere + Poke/raycast**.
- **Telefon köprüsü**: `broadcast_audio`, 24kHz resample, barge-in `stop`.
- **Türkçe duygu sözlüğü** (`infer_emotion`) ve mood entegrasyonu.

---

## 6. Entegrasyon Haritası (dosyalar)

| Dosya | Görev |
|---|---|
| `frontend/animations/animations.pak` | 87 kliplik RKAP paketi (8.6MB) |
| `frontend/vendor/three-vrm-animation/…min.js` | VRMA animasyon eklentisi |
| `frontend/js/vrm/vrmLoader.js` | VRM + animasyon pluginleri + optimizasyon |
| `frontend/js/vrm/movementController.js` | AnimationMixer + klip + crossfade + `playOnce`/`stop` |
| `frontend/js/vrm/animationManager.js` | **Riko birebir** baş/göz/blink + durum makinesi + fizik |
| `frontend/js/vrm/face.js` | Dudak visemleri + duygu→VRM ifadesi |
| `frontend/js/vrm/speechGesture.js` | Konuşma sırasında jest tetikleyici |
| `frontend/js/vrm/idleChoreography.js` | Boşta Look Around |
| `frontend/js/vrm/packedClips.js` · `animationPack.js` · `clipUtils.js` | Paket çözücü + klip üretici |
| `frontend/js/avatar.js` | Orkestrasyon + `av.debug` API + sarsıntı testi |
| `frontend/js/debugPanel.js` | **Test/Debug çekmecesi** (114 buton) |
| `frontend/index.html` | importmap + panel bağlama |

### Test/Debug paneli içeriği
- **Durumlar**: idle / listening / thinking / talking / Durdur
- **Yüz ifadeleri**: neutral, happy, sad, angry, surprised, relaxed, shy, smug
- **Aksiyonlar**: el salla, zıpla, öne/ters/yan takla, dans, otur, eğil, kutla, dön, yürü, koş
- **Fizik / Rüzgar Testi**: "Salla" → kökü söndürülmüş salınımla sarsar, saç/etek SpringBone dalgalanır
- **Dudak**: 0..1 ağız açıklığı kaydırıcısı
- **Tüm klipler**: paketteki 87 klip, klasörlere göre gruplu

---

## 7. Mevcut Boşluklar / FAZ B (sıradaki işler)

1. **Semantik emote/ifade eşleme** (MiniLM + `sentence-transformers` + `faiss` + ~90MB model):
   LLM'in `<emote:>` üretip doğru klibe eşlenmesi. (Ağır bağımlılık; ayrı onay.)
2. **OrderedPlaybackWorker**: sunucuda ses+ifade+jest FIFO kuyruğu.
3. **Latency JSONL + LLM stall guard**.
4. **MToon tuner + Bokeh (alan derinliği)** — görsel kalite.
5. **pixelRatioCap / maxFps** — mobil ısı.
6. **Spektral fonem** (sunucuda centroid → `lip_sync.shape`).

---

## 8. Sonraki Aşamalar İçin Notlar

### Otonom duygu tetikleme
- Duygu şu an `jarvis_bridge.infer_emotion` (anahtar kelime) + `mood.bias_emotion`.
- `speechGesture.js` zaten duyguya göre jest havuzu seçiyor; otonom duygu motoru
  bağlandığında jestler de otomatik çeşitlenecek.
- `face.js` duygu→ifade eşlemesini damp ile yumuşatıyor; ani duygu sıçramaları yumuşak.

### Desktop pet geçişi
- Pencere zaten şeffaf + her zaman üstte (PySide6). Yeni motor `rootGroup` dönüşümüyle
  sarsıntı/salınım yapabildiğinden, pet modunda sürükleme/yer değiştirme için aynı kanal kullanılabilir.
- `idleChoreography.js` pet modunda "boşta bakınma" davranışını sağlar.
- SpringBone (199 eklem) sürükleme sırasında doğal saç/etek tepkisi verecek.

---

## 9. Doğrulama Sonuçları (gerçek headless Chromium)

| Test | Sonuç |
|---|---|
| `engine.useClips` + VRM yükleme | ✅ True, base=`Idle.vrma`, **0 sayfa hatası** |
| Konuşma maks kafa nodu | ✅ **0.0134 rad (~0.77°)** — şiddetli sallama yok |
| Panel + buton sayısı | ✅ panel var, **114 buton**, **87 klip** |
| Yüz ifadesi (happy) | ✅ `happy=0.49` |
| Jest (Waving) | ✅ oynadı → bitti |
| SpringBone | ✅ **199 eklem**, sarsıntıda **0.0176** hareket |
| Paket engellenince | ✅ `useClips=False`, yedek motor, 0 hata |
| Gerçek `server.app` servisi | ✅ tüm yeni JS'ler `text/javascript`, paket 200 |

> Not: Bu sayılar `docs` ile birlikte kaydedildi; sonraki değişikliklerde regresyon
> kontrolü için yeniden çalıştırılabilir.


