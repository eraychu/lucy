# Lucy — Canlı birlikte izleme, anlık ekran algısı, model bağımsızlığı ve Jarvis → Lucy adı

> **HISTORICAL (marked 2026-11-24):** a 2026-11-19 plan whose work is absorbed into the constitution roadmap
> (`docs/DEVELOPMENT_ROADMAP.md`, ADR-043…). Not an active plan; current direction: `AI_HANDOFF.md` §0.

> Plan belgesi — Eray onayladı 2026-11-19. Dilim 0 uygulandı (aşağıda "Uygulama durumu"). Kaynak: 2026-11-19 17:23–17:37 oturumunun `logs/system.log`'u, `memory/jarvis.db`
> (salt okunur), kod incelemesi. Vizyon: `docs/LUCY_VISION.md` §4, §5, §7, §8, §19; ADR-034, ADR-037.

## Bağlam

Eray dört şey istedi:
1. Video izlerken Lucy'nin her 40–50 sn'de bir zorunluymuş gibi konuşması bitsin. Lucy bir şeyi **fark ettiği an**
   konuşsun: bazen dakikalarca sussun, bazen arka arkaya iki şey söylesin. Beğensin, dalga geçsin, laf soksun.
   Bu tavır kendi isteğinden gelsin, saatten değil.
2. Ekranı gerçekten anlık izlesin. Bugün Eray videoya tıkladıktan 2–3 sn sonra Lucy "hâlâ ana sayfadasın" dedi.
3. Modüler olsun. Ana model DeepSeek ileride değiştirilebilsin; bunun bugün ne kadar mümkün olduğu ölçülsün.
4. Proje adı Jarvis'ten Lucy'ye geçsin; dosya/klasör adları da değişebilir.

**Eray kararları (2026-11-19):**
- **Sıra:** hemen, Dilim 0'dan. "Canlı test 3 bitmeden yeni özellik yok" kuralı bu plan için kaldırıldı. 3b kalanları
  (7 laf sokma, 8 10 dk yokluk, kalıcı silmede "yapma") canlı test 4'e katılır.
- **Ad:** tam değişiklik, klasör dahil (`C:\Users\Eraychu\Lucy`).
- **Bellek:** geçmiş olduğu gibi kalır + kalıcı kimlik bilgisi ("eski adın Jarvis'ti").
- **SMTC:** `winsdk` kurulur ve `requirements.lock`'a eklenir. Kurulamazsa başlık + ses + görsel yoluna düşülür.

**Geçici çözüm (kod değişmeden):** Lucy açıldıktan hemen sonra kısa bir "anlatmayı bırak" denirse
`core/narration.handle` kalıntı işi (id=8) kalıcı olarak iptal eder.

---

## 1. Bulgular (kanıtlı)

### A. "Her 42 sn'de bir konuşma" — kök neden: kalıcı bir zamanlayıcı işi

| # | Kanıt | Anlamı |
|---|---|---|
| A1 | `scheduled_jobs` id=8, "Video yorumu", `interval_sec=42`, **status=pending**. 2026-11-19 01:15'te (canlı test 3b, "devamlı anlat") kurulmuş. | Anlatım kipi SQLite'a kalıcı iş olarak yazılmış. `core/scheduler.py:_recover_missed` her açılışta bu işi sürdürüyor. 17:23 açılışından sonra 17:24:20'den itibaren her 42 sn'de bir T1…T19 çalıştı. **İş hâlâ bekliyor; bir sonraki açılışta yine başlayacak.** |
| A2 | 17:24–17:28 arası presence `away` iken (796 dk yokluk) 11 kez "Hâlâ oynayan bir video yok Eray" dedi. | `mind/dialog_loop.py:_drain_bg_events` arka plan bildirimlerini varlık (presence), inisiyatif ve VoiceGate kapılarından geçirmeden seslendiriyor. Vizyon §7'ye ("bildirim sistemi gibi davranmaz") aykırı. |
| A3 | 17:33:11 "Hem anlatmanı istemiyorum ki beraber izleyelim" → Lucy "Peki, anlatmam" dedi; T14–T19 sürdü. 17:33:30 "Videoyu bana anlatma…" da durdurmadı. | `core/narration.py:_STOP_RE` "anlatma**nı**"yı yakalamıyor (kelime sonu bakışı). İkinci cümle 10 kelimeden uzun (`MAX_WORDS=10`). Lucy de kapanmadığı halde "anlatmam" dedi: sahte söz, "komut başarı kanıtı değildir" kuralına aykırı. |
| A4 | Her yorum için zincir: zamanlayıcı → `core/tasks` arka plan görevi → beyin ajan döngüsü (2–3 deepseek çağrısı + `see_screen`) → bildirim kuyruğu → `summarize_for_speech` (deepseek-flash) → TTS. | Görülen an ile söylenen an arasında **5–20 sn** geçiyor; seslendirmeden önce tazelik kontrolü yok. Bu ağır yol bir "sohbet arkadaşı" için yanlış araç. |
| A5 | 17:33–17:37 arası video oynarken Omni hiç "ilginç an" bulmadı. | Doğal yol tıkalı. `perception/interest.py`, Eray son 90 sn'de Lucy'yle konuştuysa skoru ×0.3 yapıyor, eşik 0.6. Yani konuşarak izlerken doğal tepki **matematiksel olarak imkânsız** (en fazla 0.3). |
| A6 | `core/presence`: 180 sn klavye/fare girdisi yoksa `idle` → `allows_speech` kapalı. | Eray videoyu sessizce izlerken 3 dk sonra Lucy'nin kendiliğinden konuşması kapanıyor. Tersine, A2'de Eray yokken bildirim yolu konuşuyordu. |
| A7 | `core/watch_react.py`: sabit `react_min_gap_sec=30`, 10 dk'da en fazla 4, 25 sn sohbet kilidi, sırayla dönen `STYLES` listesi ("Merak et", "Espri yap"…). | Arka arkaya iki tepki imkânsız. Tavır Lucy'nin gerçek duygusundan değil, sıra numarasından geliyor. "Yapaylık yok" ilkesine aykırı. |

**Özet:** Mekanik yol (saat) konuşuyor, doğal yol (fark etme) susturulmuş. Olması gereken bunun tam tersi.

### B. "Hâlâ ana sayfadasın" — ekran gecikmesinin zaman çizelgesi

```
17:32:42  T13 başladı → see_screen: "YouTube ana sayfası"         (17:32:49'da söylendi)
17:33:18  sistem sesi başladı → activity "watching" başladı        ← video OYNUYOR
17:33:24  T14 başladı: yalnız watch_context, TAZE KARE YOK
17:33:30  Eray: "beraber konuşarak izleyelim" → VISION şeridi, araç ÇAĞRILMADI
17:33:33  Lucy: "…önce bir video açman lazım, hâlâ ana sayfadasın"   ← geçmişteki eski anlatımdan
17:33:45  T14 sonucu söylendi: "medya oturumu yok… video görünmüyor" ← video 27 sn'dir oynuyordu
```

Kök nedenler:
- **B1 — Algı var ama zihne akmıyor.** Omni her saniye kare ve başlık topluyor (`perception/frame_ring.py`, RAM).
  Ama "ekranda şu an ne var" diye tek, zaman damgalı bir otorite yok. Sohbet turu yalnız ön plan başlığını görüyor.
  Geçmişteki eski gözlemler "şimdi" gibi duruyor. Aynı bilginin kopyaları dağınık: `tools/video._vision`,
  `_media_cache`, `perception/attention._state.last_scene`.
- **B2 — "Bilinmiyor" ile "yok" karışıyor.** `tools/video._media_line` → `media_control("now_playing")`, Windows medya
  oturumu (SMTC, `winsdk` kurulu değil) olmadığı için her zaman "medya oturumu yok" diyor. Lucy bunu "video
  oynamıyor" kanıtı sanıyor. Ayrıca `_cached_media` 45 sn önbellekte tutuluyor.
- **B3 — Taze kare yok.** Omni açıkken `tools/video._vision_worker` kapalı; `last_frame_desc()` boş ya da bayat.
- **B4 — Bedava sinyal kullanılmıyor.** YouTube ana sayfasından videoya geçişte pencere başlığı anında değişiyor
  ("YouTube" → "<video adı> - YouTube"). Hiçbir karar bunu "video açıldı" olarak kullanmıyor.
- **B5 — Bağlam kırpılıyor.** Her turda `dinamik bağlam ~12–15k → 9014 karakter (50–51 bölüm kısaltıldı)`. Taze
  ekran satırı da kırpılabilir.
- **B6 — Yalnız ana monitör görülüyor.** `_grab_screen` yalnız `monitors[1]`'i yakalıyor; ikinci (dikey) monitör görünmüyor.
- **B7 — `watching` düşüp kalkıyor.** Kanıt 20 sn'lik ses penceresine bağlı: 17:33:42'de düştü, 17:33:47'de yeniden başladı.

### C. DeepSeek'i değiştirme ölçümü — bugünkü hazırlık: **~5/10**

| Hazır | Engel |
|---|---|
| `core/llm_gateway.py`: OpenAI uyumlu çoklu sağlayıcı, anahtar havuzu, yedek zinciri, metrik, maliyet | **C1:** `build_chain` çağıranın verdiği `model=`'i zincirin başına koyuyor. `core/brain.py` 6 yerde `DEEPSEEK_MODEL/DEEPSEEK_FAST_MODEL`, `live_voice`, `task_planner`, `skill_learner`, `tool_synthesizer` `"deepseek-chat"` sabitliyor → `config/agents.json` değişse de **ana sohbet DeepSeek'te kalır** |
| `config/agents.json` amaç başına zincir (router, critic, observer bugün yalnız ayarla değişir) | **C2:** `Jarvis.__init__` `DEEPSEEK_API_KEY` yoksa çöküyor (`core/brain.py:333`) |
| Araç şemaları OpenAI biçiminde (çoğu sağlayıcıya taşınabilir) | **C3:** `memory/learner.py` geçidi atlayıp doğrudan DeepSeek'e bağlanıyor |
| Ölçüm altyapısı: `tools/eval.py --live`, `tools/liveliness.py`, `core/latency.py`, `tools/computer_eval.py` | **C4:** DeepSeek'e özgü davranışlar dağınık: DSML sızıntı süzgeci `core/brain.py` + `voice/speaker.py`'de; thinking ayarı geçitte (doğru yer) |
| | **C5:** Tasarruf modu yalnız `today_tokens(provider="deepseek")` sayıyor; `self_awareness` "Aktif model: DEEPSEEK_MODEL" diyor |
| | **C6:** OpenAI uyumlu olmayan sağlayıcı için bağdaştırıcı yok. `anthropic` `DEFAULT_MODEL`'de var ama `_SPECS`'te yok, kullanılamıyor. Yerel model (Ollama kurulu) zincirde yok |
| | **C7:** Model değişimi için kabul testi yok (persona/etiket sözleşmesi, araç çağırma, gecikme, üslup) |

### D. Jarvis → Lucy ayak izi

- Kodda 519 geçiş / 123 dosya; testlerde 186; belgelerde 71; 27 `JARVIS_*` ortam değişkeni.
- Dosyalar: `run_jarvis3d.py`, `jarvis_bridge.py`, `core/jarvis_log.py`, `jarvisModel.bat`, `memory/jarvis.db`,
  `logs/jarvis.log`. Sınıf: `class Jarvis` (`core/brain.py:318`).
- **Lucy kendi penceresini "Jarvis 3D" diye görüyor** (log: "odakta sadece Jarvis 3D penceresi var"). Konsol
  "JARVIS >", "JARVIS ONLINE". Kendi pencere kalıpları: `core/mind/initiative.py:51`, `tools/close_app.py:28`,
  `tools/window_state.py:102`, `core/watch_react.py:145`. Başlık değişip bu kalıplar güncellenmezse Lucy kendi
  penceresini Eray'ın etkinliği sanar ya da kendini kapatabilir.
- Bellek (`memory/jarvis.db`): 82 mesaj, 132 varlık, 8 ilişki "jarvis" içeriyor. Lucy bugün "JARVIS benim evim"
  dedi; Eray "senin eski adın Jarvis'ti" dedi. Bu tarihtir, silinmemeli.
- Klasör adı değişirse etkilenenler: git worktree'leri, masaüstü kısayolları
  (`jarvisModel.bat - Kısayol.lnk`, `JARVIS 3D.bat`, `jarvisim.lnk`), Claude Code bellek klasörü
  (`~/.claude/projects/C--Users-Eraychu-Jarvis/memory`), handoff'taki geri dönüş komutu.

### E. Tasarruf için kısılan yerler (Eray sorusu, 2026-11-19)

**Durum:**
- Tasarruf modu kapalı: `metrics.daily_token_budget = 0`; hiçbir şey bütçe dolduğu için kapanmadı.
- Gerçek harcama 15–19 Kasım'da günde **0,06–0,17 $** (`data/usage.json`).
- Görme çağrıları geçidi atlıyor (`tools/vision.py` doğrudan HTTP), bu yüzden **görme maliyeti hiç ölçülmüyor**.
- Eray'ın 4 numaralı kararı: maliyet tavanı yok, yalnız kaçak döngü sınırı. Aşağıdaki kısıtların çoğu bu karardan
  önce konmuş ve artık onunla çelişiyor.

| # | Kısıt | Yer | Bugünkü etkisi | Neden kısılmış | Öneri |
|---|---|---|---|---|---|
| E1 | Görme kalitesi: kare 512 px q60, kolaj karosu 256×144, kolaj cevabı 90 token, hızlı görme 32 token ("tek cümle"), en ucuz model qwen3-vl-8b | `perception/omni_watch.py` `_grab_screen(512)`, `perception/attention.py` `COLLAGE_TILE`, `tools/vision.py:236-330`, `core/config.py:57` | Altyazı/yazı okunmuyor, sahne yüzeysel → Lucy videoda ne olduğunu bilmiyor | 15.11 ölçümü: "en ucuz-hızlı" (maliyet + gecikme) | Betimleme karesi 1280 px, 150–250 token, daha güçlü model; 8b yalnız "değişti mi" kapısında |
| E2 | Ekranı anlama kapısı: Omni modele yalnız ilginçlik ≥0.6 + 20 sn + saatte 30 kolaj + inisiyatif izniyle bakıyor; Omni açıkken kare başı görme kapalı | `perception/attention._consider`, `tools/video.py:322` | Lucy ekranı çoğu zaman "görmüyor" (B1, B3, A5) | Omni hedefi "sakin ekranda 0 LLM çağrısı" | **Anlamak** ile **konuşmak** ayrılır: her değişimde bakılır (§3.1), konuşma kararı ayrı (§3.3) |
| E3 | Duyma: Omni'de sürekli ses dökümü yok (yalnız ilginçlik ≥2'de son 15 sn); video yolunda 14 sn'lik parça; sessiz parça atlanıyor | `attention._transcribe_recent`, `tools/video.CHUNK_SEC` | Videoda konuşulanı çoğu zaman duymuyor; duyunca 14+ sn geç | "Groq Whisper ücreti" yorumu | Birlikte izlerken 5–6 sn'lik, örtüşmeli sürekli döküm |
| E4 | Dinamik bağlam 9000 karakter, bölüm başına 3000 | `core/config.py:45-46`, `core/brain_prompt._fit_budget` | Her turda 12–15k → 9k, 50–51 bölüm kırpılıyor: bellek, ekran, görev satırları kısalıyor | Faz 8 Dalga 3: gecikme + maliyet + DeepSeek önek önbelleği | 16000 / 4000 + koruma sırası (ekran, etkinlik, duygu). Fark ≈ +1,7k token ≈ tur başına ~0,0003 $ |
| E5 | Kendiliğinden tepki bağlamı: tek mesaj, 80 token, thinking kapalı; sohbet geçmişi, ilişki ve ortak şaka yok | `core/live_voice.py` (`_system`, `max_tokens=80`) | Tepkiler genel, sohbetle bağsız, "yapay" | Hız (~1 sn) | Son 6–8 sohbet satırı + ilişki/ortak şaka özeti + izlenen içeriğin kısa geçmişi; 120 token (~+0,2 sn) |
| E6 | Seslendirilen bazı metinler daha zayıf modelden geçiyor (`summarize_for_speech`, deepseek-flash) | `core/brain.py:533,552` | Kişilik/üslup kayması riski | Maliyet/hız | Seslendirilen her şey ana model; flash yalnız arka plan özetinde |
| E7 | Konuşma sıklık sınırları: izleme yorumu 25 sn / 10 dk'da 6 / saatte 90; iç ses 45 sn / saatte 12 | `data/preferences.json` `watch.*`, `core/inner_monologue.py:33-37` | Arka arkaya söz imkânsız | Maliyet değil, spam önleme | §3.3 istek modeli bunların yerini alır; yalnız LLM kaçak döngü sigortası kalır (söz sayısı sınırı YOK, ADR-044) |
| E8 | Kural dışı işte modele yalnız 4 araç + çekirdek | `core/brain.py:1047`, `:1486` | Arayüz/OCR araçları hiç sunulmuyor | Token + model karışıklığı | CU-1 yetenek kataloğunda (zaten planlı); bu planda yok |
| E9 | Denetçi zayıf modelde (flash-lite / llama-8b); video yorumunda kapalı | `config/agents.json` critic, `core/brain.py:1526` | Doğrulama kalitesi düşük | Hız | Görev Motoru / G-SEC tarafında; bu planda yok |
| E10 | Geçmiş: son 20 mesaj, eski mesaj başına 2000 karakter | `core/brain.py:174`, `:995` | Orta; oturum özetleri telafi ediyor | Gecikme/maliyet | Şimdilik kalsın; M5 ölçümüyle modele göre ayarlanır |

**Kısılmayanlar:**
- Ana sohbet DeepSeek tam kapasite (thinking açık, 3072 token).
- Ses Fish drama-3 (pahalı model).
- Görev token bütçeleri 40k / 150k kaçak döngü sınırıdır; kalmalı.

**Ters yönde israf:** YouTube açıldıktan sonra sıradan sohbet cümleleri bile router'da `COMPUTER_TASK | Araçlar: AÇIK`
oldu. Her tura araç şemaları eklendi, tur başına 10–22k token gitti (log 17:31–17:37). Bu maliyetten çok gecikme ve
dikkat dağınıklığı yaratıyor; router işi ayrı.

**Plana etkisi:**
- E1–E5, E6 ve E7 Dilim 1–2'ye girer.
- Görme çağrıları geçide (`vision_fast` / `vision` amaçları) taşınır; maliyet ölçülür hâle gelir. Böylece gevşetmenin
  gerçek bedeli rakamla görülür; önceden kesin rakam verilmez.
- Eray'ın yönü: **performans kısılmaz.** Maliyet, aynı kaliteyi daha az israfla vererek düşürülür (bkz. §3.6).

### Yan bulgular (bu planın dışında, ayrı iş)
- Groq yönlendirici 17:32:00'de yine "Failed to generate JSON" verdi, Gemini zaman aşımına düştü; 3b düzeltmesi tam tutmamış.
- Dinamik bağlam her turda %30–40 kırpılıyor; bütçe kronik olarak aşılıyor.

---

## 2. Hedef deneyim

- Lucy video izlerken bir şeyi **fark ettiği an** konuşur. Sabit aralık yoktur: bazen 3 dk susar, bazen iki cümleyi art arda söyler.
- Lucy anlatıcı değil, izleme arkadaşıdır. Eray'ın zaten gördüğünü anlatmaz; fikir, tepki, şaka, laf sokma söyler.
  Tavrı gerçek duygu durumundan ve ilgilerinden gelir.
- Lucy ekranda olanı ≤1–2 sn gecikmeyle bilir. Eski bir gözlemi "şimdi" diye söylemez. Bilmediğini "yok" diye söylemez.
- Eray yoksa Lucy sesli konuşmaz. Eray videoyu sessizce izliyorsa Lucy "yok" saymaz.
- Model değiştirmek = ayar dosyası + kabul ölçümü; kod değişmez.

---

## 3. Mimari çözüm — tek otoriteler

### 3.1 Ekran Durumu otoritesi — `perception/screen_state.py` (ADR-034'ün ilk, canlı dilimi)
- **Yazan tek yer:** Omni tick'i (`perception/omni_watch._tick`).
  - Normal: 1 Hz.
  - Birlikte izlerken: 2–4 Hz ucuz kare farkı.
  - Kanallar: ön plan başlığı + görünür pencere başlıkları (iki monitör), ses seviyesi, SMTC (`winsdk`, Eray
    onayladı; oynatma/duraklatma/başlık anında), UI Automation ile tarayıcı sekme başlığı/URL'si (`tools/ui_tree.py`,
    0 token).
- **Durum alanları:** `{version, ts, pencere, monitör, uygulama, sayfa_türü (youtube_home | youtube_watch | …),
  medya: {oynuyor: evet|hayır|bilinmiyor, başlık, kanıt}, görsel: {metin, ts}, duyulan: [(ts, metin)], güven}`.
- **Olay:** `screen.changed` (yeni bus konusu). Türler: `title_changed`, `page_changed`, `playback_started`,
  `playback_paused`, `scene_cut`, `audio_spike`.
- **Görsel özet:**
  - Sayfa/başlık değişiminde ya da büyük sahne kesmesinde en yeni kareden tek kare hızlı VLM çağrısı
    (`tools/vision.analyze_frame_fast`, ~1–1.5 sn).
  - Birlikte izlerken tazelik kuralı: sahne aynı kalsa da 10–15 sn'de bir yenilenir.
  - Maliyet tavanı yok (karar 4); yalnız kaçak döngü sınırı.
- **Duyulan ses:** birlikte izlerken Whisper parçası 14 sn yerine 5–6 sn (örtüşmeli). Kaynak `perception/audio_ring`.
- **"Bilinmiyor ≠ yok":** SMTC yoksa medya alanı "bilinmiyor" olur. Başlık + ses + görsel birlikte "oynuyor"
  kanıtı sayılır (B2, B7 kapanır).
- **Tüketiciler (kopya yasak):** bilinç bloğu, `core/activity/feeders/media.py`, `perception/attention.py`, izleme
  arkadaşı (3.3), anlatım (3.4), `watch_context` aracı. `tools/video._vision`, `_media_cache` ve
  `attention._state.last_scene` bu otoriteye taşınır.
- **Bilinç satırı:** "Ekranda şu an (N sn önce doğrulandı): …". Kırpma bütçesinden **muaf** (B5).

### 3.2 Tazelik bekçisi
- Her kendiliğinden söz, dayandığı `screen_state.version`'ı taşır.
- Seslendirmeden hemen önce (`core/mind/voice_gate.say` teslim adımı) sayfa/başlık değiştiyse söz **atılır**.
  Önemliyse taze bağlamla bir kez yeniden üretilir.
- Sohbet geçmişine giren eski ekran gözlemleri "[N sn önce]" damgası taşır.
- Prompt kuralı: ekranla ilgili cevapta otoritedeki taze satır, geçmişteki eski gözlemi her zaman ezer.

### 3.3 Birlikte İzleme Arkadaşı — `core/mind/companion.py` (`core/watch_react.py`'nin yerini alır)
Saat yok; her şey olay güdümlü. Akış: **fark et → istek → karar → üret → tazelik → konuş**.
- **Fark etme:** girdiler `screen.changed` olayları, Omni ilginçlik skoru, yeni transkript parçası, Lucy'nin ilgi
  alanı eşleşmesi (ADR-037 ilgi modeli kurulunca). Her fark edilen anın bir "Lucy için ağırlığı" var:
  ilginçlik × kişisel ilgi × o anki duygu yoğunluğu (`soul/affect/snapshot`).
- **İstek modeli (konuşma dürtüsü):**
  - Ağırlıklar birikir ve zamanla söner; eşik geçilince Lucy konuşur.
  - Sabit 30 sn boşluk yok. Lucy konuştuktan hemen sonra güçlü yeni bir an gelirse kısa bir takip cümlesi serbest
    (arka arkaya iki söz).
  - Doğal ritmi üç şey belirler:
    - **Hava payı:** Lucy'nin son 5 dk'daki konuşma süresi payı. Çok konuştuysa eşik yükselir.
    - **Eray'ın tepkisi:** cevap verdi ya da güldüyse (K2 gülme algısı) eşik düşer; görmezden geldiyse ya da
      "sus" dediyse yükselir.
    - **Rica/kısıt:** mevcut `initiative.restrain` aynen kullanılır.
- **Tavır:** `STYLES` döngüsü kaldırılır. Üretim isteğine Lucy'nin gerçek durumu girer: neyi fark ettiği, duygu
  anlık görüntüsü, takılma izni (`soul/conversation.py`), ilgi eşleşmesi, beğendi/beğenmedi. Model `[SESSIZ]`
  diyebilir; söyleyecek bir şeyi yoksa susar. Kod cümle yazmaz.
- **Üretim:** tek "live" çağrısı (`core/live_voice.generate_live_reaction`, ~1 sn) + `voice_gate.say`
  (tekrar koruması, kayıt). Beyin ajan döngüsü, arka plan görevi ve bildirim kuyruğu **kullanılmaz**.
- **Sohbetle birlikte yaşar:**
  - ×0.3 sohbet sönümü ve 25 sn sohbet kilidi kaldırılır.
  - Yerine yalnız iki kural: Eray şu an konuşuyor mu (`listener.is_user_speaking`); Lucy son 3–4 sn içinde
    cevap verdi mi.
  - Söz kesme (barge-in) aynen kalır.
- **Varlık:** `core/presence` "birlikte izliyor" durumunu tanır. Ekranda medya oynuyorsa ve Eray son birkaç dakikada
  konuştu ya da etkileşti ise Eray `present` sayılır; 3 dk girdi yok diye Lucy susmaz. `away` ise hiç sesli
  konuşmaz (A2, A6 kapanır).
- **Kapsam:** Eray'ın izlediği video/yayın. Genel ekran laf atmaları aynı motoru `initiative.INTERRUPTIBILITY`
  eşikleriyle kullanır. Oyun ve görüşmede asla (mevcut kural).

### 3.4 Anlatım kipi ("devamlı anlat") — aynı motorun bir ayarı
- **Kalıcı zamanlayıcıya yazılmaz.** Durumu RAM'de `core/narration.py` tutar; oturum ömürlüdür; yeniden
  başlatmada kapalı açılır (A1 kapanır).
- **Olay güdümlüdür:** sahne/konuşma değişince anlatır; sabit 42 sn yok. "Ne oldu" kipinde eşik düşüktür.
- **Durdurma iki katmanlı:** modele de regex'e de bırakılmaz.
  - **(1) Genişletilmiş kural süzgeci:** "anlatma" + tüm ekleri, "anlatmanı istemiyorum", "yorum yapma",
    "kes şunu". Uzun cümlede de çalışır.
  - **(2) Niyet sınıflandırması:** anlatım açıkken Eray'ın her cümlesi hızlı sınıflandırmadan geçer
    (`narration_stop | narration_on | diğer`, router amacı, ≤0.5 sn).
- **Söz–durum çelişki kapısı:** Lucy "anlatmam/sustum" der de kip hâlâ açıksa, önce kip kapatılır, söz sonra
  söylenir (`claims_gate` deseni; A3 kapanır).
- **Araç:** `start_video_commentary`/`stop_video_commentary` yalnız kipi açar/kapatır; zamanlayıcı yolu
  (`core/brain_exec.py:352-384`) kaldırılır.
- **Açılış temizliği:** zamanlayıcıda "Video yorumu" kalıntısı varsa, doğrulanmış DB yedeğinden sonra iptal edilir.

### 3.5 Bildirim yolu kapısı — `mind/dialog_loop._drain_bg_events`
- Arka plan bildirimleri presence kapısından geçer. Eray yoksa bekletilir; dönünce kısa özet söylenir. Hatırlatmalar
  bekler, yorumlar atılır.
- Ekran/yorum türü bildirimler tazelik bekçisinden geçer; N sn'den eskiyse söylenmez.

### 3.6 Performans önce, akıllı maliyet (Eray kararı 2026-11-19: "performans kısılmasın")

**İlke:**
- Kaliteyi ya da hızı düşüren hiçbir tasarruf yapılmaz.
- Maliyet yalnız **israfı keserek** düşer: tekrar eden, gereksiz, yanlış yere giden çağrılar.
- Tek sınır kaçak döngü sigortasıdır (karar 4); bütçe tavanı yoktur.
- Her optimizasyon, kalite kapısından (M5 ölçümü + canlı kontrol) geçmeden kalıcı olmaz.

**Bugünkü israf (17:23–17:37 oturumu, 14 dk):**
- ~105 model çağrısının **~64'ü (%60)** 42 sn'lik anlatım döngüsüne gitti: 19 görev × 2–3 sohbet çağrısı +
  19 `summarize`.
- Her kullanıcı turu ortalama **10.5k token** gönderdi; sohbet turlarına bile araç şemaları eklendi.
- Önek önbelleği isabeti %76. Sabit sistem istemi oturumda 3 kez değişti (c1add415 / 3a52bb84 / ea066e18): şerit
  değişince sabit önek değişiyor, önbellek kaçıyor.

| # | Optimizasyon | Kalite/hız etkisi | Maliyet etkisi | Yer |
|---|---|---|---|---|
| P1 | Anlatım döngüsünün kaldırılması: yorum başına 3–4 çağrı → arkadaş motorunda **1** canlı çağrı; konuşma kararı 0 token (istek modeli), model yalnız eşik geçince çağrılır | Daha hızlı (5–20 sn → ~1–2 sn), daha doğru | Bugünkü çağrıların ~%60'ı gider | §3.3, §3.4 (Dilim 0–2) |
| P2 | Önek önbelleğini korumak: tek sabit sistem istemi (şerit farkı dinamik bloğa); araç şemaları sabit ve tam sıralı tek blok, filtreleme yalnız ipucuyla; değişen her şey geçmişin arkasında | İlk token daha erken | Önbellek isabeti %76 → hedef %90+ (önbellekli giriş ~50 kat ucuz) | `core/brain.py` istem dizilimi, `core/tool_policy.py` |
| P3 | Router düzeltmesi: sıradan sohbet cümlesi `COMPUTER_TASK` sayılmaz (son tur sohbetse ve eylem fiili yoksa sohbet; hızlı şerit + konuşma durumu) | Tur 1–2 sn hızlanır, model dikkati dağılmaz | Tur başına ~10k token gereksiz şema kalkar | `core/fast_lane.py`, `core/router.py` |
| P4 | Bağlamda **kırpma yerine seçme:** 51 bölümü orantılı kesmek yerine tura ilgili bölümler tam verilir, ilgisizler hiç girmez; ekran/etkinlik/duygu korumalı. Bütçe 16k'ya çıkar ama çoğu tur daha azını kullanır | Bilgi kaybı biter | Nötr ya da düşüş | `core/brain_prompt._fit_budget` → seçici |
| P5 | Akıllı görme: (a) değişim kapısı: kare dHash'i aynıysa önceki betim yeniden kullanılır; (b) **kırpma:** tam ekran yerine etkin pencere/video bölgesi (daha az piksel, daha yüksek etkin çözünürlük); (c) iki kademe: ucuz 8b "anlam değişti mi?" kapısı, güçlü model yalnız betim gerektiğinde | Daha net görüntü, altyazı okunur | Aynı kareye ikinci çağrı yok; piksel başına maliyet düşer | §3.1, `tools/vision.py`, `perception/` |
| P6 | Konuşma algılamalı ses dökümü (Silero VAD): yalnız konuşma bölümleri Whisper'a gider; müzik/sessizlik gitmez; parçalar 5–6 sn | Duyma gecikmesi 14 sn → ~5 sn | Gereksiz STT kalkar | `tools/video_audio.py`, `perception/audio_ring.py` |
| P7 | Öğrenmeyi toplu yapmak: her turdan sonra `learn` (oturumda 14 kez, 9–12 sn) yerine sohbet arası/boşta toplu | Sohbet sırasında arka plan yükü kalkar | Çağrı sayısı ~1/4 | `memory/learner.py`, `core/brain.py` öğrenme kuyruğu |
| P8 | Gereksiz yeniden yazımı kaldırmak: Lucy'nin kendi ağzından üretilmiş metin `summarize_for_speech`'ten geçmez; geçmesi gereken ana modelle geçer (E6) | Üslup tutarlı, ~2 sn hızlanma | Flash çağrısı kalkar | `mind/dialog_loop._drain_bg_events` |
| P9 | Akışlı seslendirme: canlı tepkide ilk cümle gelince TTS başlar | İlk ses daha erken | — | `core/live_voice.py`, `voice/speaker.py` |
| P10 | Ölçülebilirlik + sigorta: görme, STT ve TTS dahil her çağrı geçitten/metrikten geçer; özellik etiketi (`companion`, `chat`, `learn`, `vision`…) ile günlük maliyet ve gecikme debugPanel "Sağlık"ta görünür. **Kaçak döngü sigortası:** bir özellik dakikada N çağrıyı aşarsa devre kesilir + log (bütçe tavanı değil) | Görünürlük | Gerçek bedel rakamla bilinir | `core/llm_gateway.py`, `core/metrics.py`, `tools/vision.py` |
| P11 | Rol bazlı model seçimini ölçümle yapmak (M5): kalite eşitse hızlı/ucuz model, fark varsa güçlü model. Karar rakamla verilir, tahminle değil | Kalite korunur | Rol başına en verimli model | §4 M5 |

**Kalite kapısı:**
- P2–P8 her biri M5 ölçümünden geçer: üslup, görev başarısı, gecikme p50/p95 ve `tools/liveliness.py`.
- Herhangi bir metrik kötüleşirse optimizasyon geri alınır.
- Kalite artıran gevşetmeler (E1–E7) kalite kapısına tabi değildir; yalnız P10 ile ölçülür.

### Büyük iş şablonu (CLAUDE.md)
- **Okuduğu otoriteler:** Omni halkaları, activity, presence, affect, initiative (rica), narration, `screen_state`.
- **Yazdığı otoriteler:** `screen_state` (tek yazar Omni), ses (yalnız VoiceGate üzerinden), activity (medya kanıtı).
- **Bayraklar (varsayılan açık):**
  - `perception.screen_state`
  - `companion.v1`: kapalıysa eski `watch_react` yolu çalışır.
  - `narration.ephemeral`
- **Olaylar:** `screen.changed` (yeni), `SCENE_OBSERVED` (geriye uyum için sürer), `LUCY_SPOKE`.
- **Risk:** R0 (yerel algı + konuşma); dışa giden işlem yok.
- **Geri alma:** bayrak kapatma.
- **ADR-035:**
  - (1) Lucy gerçekten birlikte izler: doğru zamanda, doğru içerikle tepki verir.
  - (2) Yeni altyapı az; mevcut parçalar birleşiyor.
  - (3) Gerekli: vizyon §4, §7, §8.
  - (4) Daha sade yol: yeni zamanlayıcı/otonomi sistemi yok; `initiative` + Omni + VoiceGate üzerine kurulur.
  - (5) Eray'ın deneyimi: Lucy saatle değil, fark ettiğinde konuşur ve yanlış ekran bilgisi vermez.
- **ADR-036:** yeni kısıtlama yok.
- **G-SEC:** Eray'ın etkinliğine tepkidir, Lucy'nin kendi otonom etkinliği değildir → kapsam dışı. Lucy'nin kendi
  video seçmesi (Yaşam Döngüsü v1) G-SEC'e bağlı kalır ve bu motoru yeniden kullanır.
- **Kilitli çekirdek dokunuşları:**
  - `core/mind/voice_gate.py` (B grubu): tam test + canlı kontrol maddesi.
  - `core/brain.py` (C grubu): tam test.
  - `mind/dialog_loop.py`'de yalnız `_drain_bg_events`; `run_voice_mode` söz kesme kısmına dokunulmaz.

---

## 4. Model bağımsızlığı (M dilimleri)

- **M1 — Rol tabanlı çağrı.** Çağıranlar yalnız amaç/rol verir (`chat`, `live`, `summarize`, `learn`, `planner`,
  `vision_fast`…); model politikadan gelir.
  - `core/brain.py`, `core/live_voice.py`, `core/task_planner.py`, `core/skill_learner.py`,
    `core/tool_synthesizer.py`, `memory/learner.py` içindeki `model=` sabitleri kaldırılır.
  - `build_chain`'de açık model yalnız bilinçli `model_override` ile verilebilir (C1, C3).
- **M2 — Başlatma.** "DeepSeek anahtarı zorunlu" yerine "her amaç zincirinde en az bir kullanılabilir sağlayıcı" (C2).
- **M3 — Sağlayıcı bağdaştırıcıları:** `core/llm/providers/` (`core/llm_gateway.py` cephesi aynı kalır).
  - Bağdaştırıcılar: OpenAI uyumlu (deepseek, openrouter, groq, gemini, openai, **yerel Ollama**); Anthropic yerel
    bağdaştırıcısı (araç kullanımı + istem önbelleği).
  - Her bağdaştırıcının sorumlulukları:
    - istek hazırlığı (thinking/reasoning ayarları),
    - çıktı temizliği (DSML süzgeci DeepSeek bağdaştırıcısına taşınır),
    - yetenek bayrakları (araç, görsel, JSON, akış usage, önek önbelleği) (C4, C6).
- **M4 — Sağlayıcıdan bağımsız ekonomi ve öz farkındalık.**
  - Tasarruf modu toplam maliyet/çağrıya bakar.
  - "Aktif model" gerçek zincirden okunur (C5).
- **M5 — Model değişim kabul ölçümü:** `tools/model_swap_eval.py`.
  - Aday modeli rol bazında mevcut modelle karşılaştırır: `tools/eval.py --live` (görev, bellek, üslup hakemi),
    `tools/liveliness.py`, `core/latency` p50/p95, araç çağırma alt kümesi, persona/etiket sözleşme testleri.
  - Rapor `logs/eval/`'e yazılır.
  - Kabul: üslup ≥ mevcut, gecikme p50 ≤ +%20, araç başarısı ≥ mevcut, sözleşme %100 (C7).
- **M6 — Prompt sözleşmesi.** `[ifade:…]`, `[anim:…]` etiketleri ve `[SESSIZ]` tek sözleşme modülünde tanımlanır;
  her modelde sözleşme testi çalışır.
- **Hedef:** ana modeli değiştirmek = `config/agents.json` + M5 raporu.

---

## 5. Jarvis → Lucy (R dilimleri)

- **R0 — Yedek.** git etiketi + bundle + `memory/jarvis.db`, `data/`, `model/` kopyası; doğrulanmış.
- **R1 — Görünür kimlik (ucuz, değerli; ilk dilimle birlikte).**
  - Pencere başlığı "Lucy", sunucu başlığı, konsol "LUCY >", "LUCY ONLINE".
  - Kendi pencere kalıpları geçiş döneminde eski ve yeni adı birlikte tanır.
  - Tek örnek mutex'i eski + yeni adı birlikte denetler.
  - Persona'ya kimlik bilgisi eklenir: "Eski adın Jarvis'ti; proje önceden JARVIS adıyla geliştirildi."
    Bellek yeniden yazılmaz (Eray kararı).
- **R2 — Kod içi adlar.**
  - Dosyalar: `run_jarvis3d.py`→`run_lucy.py`, `jarvis_bridge.py`→`lucy_bridge.py`,
    `core/jarvis_log.py`→`core/lucy_log.py`, `jarvisModel.bat`→`Lucy.bat`.
  - Sınıf: `class Jarvis`→`class Lucy`.
  - Eski modül adları Phase D'deki aynı-nesne vekil deseniyle (`sys.modules[__name__] = …`) bir süre kalır.
  - `JARVIS_*` → `LUCY_*`; eski adlar `core/config.py`'de okunmaya devam eder.
  - Testler ve `patch("…")` dizeleri güncellenir.
- **R3 — Veri.** `memory/jarvis.db`→`memory/lucy.db` (yedek → kopya → `PRAGMA integrity_check` → yol değişimi;
  eski dosya bir süre saklanır). `logs/jarvis.log`→`logs/lucy.log`.
- **R4 — Klasör.** `C:\Users\Eraychu\Jarvis` → `C:\Users\Eraychu\Lucy`. Lucy ve Claude oturumları kapalıyken
  yapılır.
  - `git worktree repair`.
  - Masaüstü kısayolları.
  - Claude Code bellek klasörünün taşınması.
  - Handoff geri dönüş komutu.
  - Sonra test + lint + canlı açılış.
- **R5 — Belgeler.** Tarihî kayıtlar olduğu gibi kalır; etkin belgeler (`CLAUDE.md`, `docs/MODULE_MAP.md`,
  `docs/ARCHITECTURE.md`) yeni yolları kullanır.

---

## 6. Sıra (önerilen)

| Dilim | İş | Kapattığı |
|---|---|---|
| **0** | Kalıntı işin iptali (DB yedeği sonrası), anlatımın kalıcı zamanlayıcıdan çıkması (3.4 ilk yarı), bildirim kapısı (3.5), durdurma süzgeci + çelişki kapısı, **R1**, **P10** (önce ölç: sonraki dilimlerin etkisi rakamla görülsün) | A1, A2, A3, D (görünür), ölçüm tabanı |
| **1** | Ekran Durumu otoritesi + tazelik bekçisi + "bilinmiyor≠yok" + kırpılmaz bilinç satırı + iki monitör + görme kalitesi ve sürekli döküm (E1–E3, P5, P6) + seçici bağlam (E4, P4) + önek önbelleği (P2) + router (P3) | B1–B7, E1–E4, P2–P6 |
| **2** | Birlikte İzleme Arkadaşı + presence "birlikte izliyor" + ilginçlik sönümlerinin düzeltilmesi + zengin tepki bağlamı (E5) + seslendirmenin ana modelde kalması (E6, P8) + sıklık sınırlarının istek modeline devri (E7) + akışlı seslendirme (P9) + toplu öğrenme (P7) | A4–A7, E5–E7, P1, P7–P9 |
| **3** | Anlatım kipinin aynı motora taşınması (3.4 ikinci yarı) | A3 kalıntısı |
| **4** | M1–M6 + P11 (rol bazlı model seçimi ölçümle) | C1–C7 |
| **5** | R0, R2–R5 (sessiz bir anda, tek oturumda) | D |

Her dilim ayrı commit + handoff kaydı. Belgeler:
- ADR-042: Ekran Durumu + Birlikte İzleme Arkadaşı; ADR-034'ün ilk dilimi olarak bağlanır.
- ADR-043: model bağdaştırıcı katmanı.
- Lucy adı: ADR-045 (ADR-044 numarası 2026-11-20'de Canlılık ilkesine verildi).
- Ayrıca `docs/ARCHITECTURE.md` envanteri, `docs/MODULE_MAP.md`, roadmap sırası ve `AI_HANDOFF.md`.

---

## 7. Doğrulama

**Birim testleri** (sahte model, gerçek saf fonksiyonlar):
- `screen_state` geçişleri:
  - "YouTube - Opera" → "X - YouTube - Opera" → `page_changed` + `youtube_watch`.
  - SMTC yok → `oynuyor=bilinmiyor`, asla "hayır".
- Tazelik bekçisi: sürüm değişince söz atılır.
- İstek modeli:
  - art arda iki güçlü anda iki söz;
  - sıradan sahnelerde dakikalarca sessizlik;
  - hava payı sınırı;
  - Eray konuşurken asla.
- Durdurma: 30+ Türkçe kalıp ("anlatmanı istemiyorum", "videoyu bana anlatma …" uzun cümle, "yorum yapma") + yanlış
  pozitif listesi.
- Presence: medya + yakın sohbet → `present`; `away` → hiç konuşma.
- Bildirim kapısı: `away`'de yorum atılır, hatırlatma bekler.
- Zamanlayıcıda anlatım işi oluşmaz; açılışta kalıntı iptal edilir.
- **Kayıt tekrarı testi:** 17:32–17:34 olay dizisi sentetik olarak yeniden oynatılır; başlık değiştikten sonra "ana
  sayfa" sözü üretilmemeli.
- M1–M6: sahte sağlayıcıyla `agents.json` değişince ana sohbet modelinin gerçekten değiştiği; DeepSeek anahtarı
  olmadan açılış; DSML süzgecinin yalnız DeepSeek bağdaştırıcısında olduğu.
- R2: eski modül adları aynı nesneye çözülüyor; `patch("core.jarvis_log…")` gerçeği etkiliyor.

**Kapılar:**
```
python tests/run_all.py
```
```
python tools/lint.py
```
```
python -m tools.eval
```

**Canlı test 4 (Eray):**
1. Lucy'yi yeniden başlat → kendiliğinden anlatım yok.
2. YouTube ana sayfa → videoya tıkla → 2 sn içinde "ne izliyoruz?" sorusuna doğru cevap.
3. 10 dk video + sohbet: konuşmalar düzensiz aralıklı; bazen arka arkaya, bazen dakikalarca sessiz. Log'dan aralıkların
   değişkenlik katsayısı > 0.5; Eray konuşurken 0 yorum.
4. "Anlatmanı istemiyorum, beraber izleyelim" → anlatım durur, arkadaş tepkileri sürer.
5. 10 dk bilgisayardan kalk → tamamen sessiz.
6. Girdi olmadan 5 dk sessiz izle → Lucy yine tepki verebilir.
7. İkinci monitörde video → doğru görür.
8. Model: `agents.json`'da ana sohbeti başka modele çevir → Lucy çalışır; `tools/model_swap_eval.py` raporu.
9. R4 sonrası: kısayoldan açılış, bellek ("eski adın neydi?" → Jarvis, doğal).

**Ölçüm:** `system.log`'a yeni `[companion]` kategorisi: fark edilen an, istek düzeyi, karar, atılan bayat söz.
`tools/liveliness.py`'a kendiliğinden söz aralığı dağılımı eklenir.

**Performans ve maliyet (§3.6), Dilim 0'daki P10 tabanına karşı:**
- Tur başına token: 10.5k → hedef ≤6k sohbet turunda.
- Önek önbelleği isabeti: %76 → %90+.
- ~~İzleme dakikası başına model çağrısı ≤1,5~~ — KALKTI (ADR-044: fiilen konuşma sıklığı tavanı). Yerine gözlem: boşa giden çağrı oranı (üretildi ama atıldı: bayat, tekrar, çözümlenemedi).
- Ekran değişiminden Lucy'nin bilgisine: ≤2 sn.
- Duyma gecikmesi: ≤6 sn.
- `first_audio` p50 kötüleşmez (bugün ~4,1 sn).
- Görme/STT/TTS dahil günlük maliyet debugPanel'de görünür.
- Kaçak döngü sigortası test edilir (sahte döngü → devre kesilir, log).

---

## Uygulama durumu

| Dilim | Durum |
|---|---|
| 0 | ✅ 2026-11-19 — birim testli (`tests/watch_dilim0_test.py`, 55 kontrol), lint geçti; **canlıda doğrulanmadı**. P10'un debugPanel gösterimi yapılmadı (veri `data/usage.json`'da: `çağrılar`, `amaç_çağrı`, `modeller` altında `vision`). |
| 1–5 | ⏳ sırası değişti: `docs/PLAN_ANLAYAN_LUCY_2026-11-19.md` içinde A4 (Dilim 1), A5 (Dilim 2–3), A6 (Dilim 4), A7 (Dilim 5); önce A1–A3 Anlama. Dilim 0'ın anlatım durdurma kalıpları ve `honor_reply` A1'de Anlama'ya taşınır (ADR-043). |
