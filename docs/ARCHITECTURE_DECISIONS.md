# Lucy — Mimari Kararlar (ADR Günlüğü)

> Son güncelleme: 2026-11-21 (ADR-050 C3 duygu; ADR-048 bilinen boşluklarına ve ADR-044'e C3 notları). Önceki:
> 2026-11-21 (ADR-057 canlı test 1 düzeltmeleri; ADR-048 kıskançlık beslemesi ve `hareket` kanalı
> notları, ADR-049 ek kutusu notu). Önceki: 2026-11-20 (ADR-048 irade + istek motoru + konuşma zemini, 3. adım;
> ADR-044 C2 ve ADR-046 notları; Açık karar 24 K1 ile kapandı). Önceki: ADR-049 iş defteri + onay kanalı; ADR-043 notu.
> Her önemli mimari karar burada **tek yerde** tutulur; diğer belgeler ADR numarasıyla atıf yapar.
> Durumlar: **Kabul** (geçerli) · **Önerildi** (tasarlandı, Eray onayı ve uygulama bekliyor) · **Açık** (karar
> verilmedi) · **Yerine geçti** (yeni ADR'ye bağlantı).
> Çelişen kararlar sessizce çözülmez; "Açık" ya da "Açık çelişki" olarak yazılır.
>
> Yeni ADR şablonu: Bağlam · Karar · Alternatifler · Sonuçlar · Durum · Tarih.

---

## Kabul — geriye dönük kayıt (önceki fazlarda alınmış kararlar)

### ADR-001 — Her durumun tek otoritesi
- **Bağlam:** Otururken konuşma Lucy'yi ayağa kaldırıyordu; aynı veri iki yerde tutulup biri bayatlıyordu
  (`AI_HANDOFF.md` Bölüm 6, ders 1 ve 5).
- **Karar:** Her durumun tek yazarı vardır (duruş: PostureMachine; duygu: `soul/mood.py`; kural/mod:
  `core/state_manager.py`). Diğerleri okur ya da istekte bulunur.
- **Alternatifler:** Bileşen başına yerel durum (eskiden vardı; sapma üretti).
- **Sonuçlar:** Yeni durum türleri (etkinlik, görev) de tek otoriteyle gelir (ADR-017, 019). Kalan kopyalar
  (poz 3 yerde, konuşma geçmişi 5 yerde) teknik borçtur (Aşama 2). 2026-11-18: duygu kopyaları söküldü —
  `character_state` duygu alanları salt okunur ayna, duygu nedenleri `soul/affect` (ADR-031); varlık için yeni
  otorite `core/presence` (ADR-032).
- **Durum:** Kabul (2026-11-17).

### ADR-002 — Frontend karar vermez
- **Bağlam:** WS mesajları pozu doğrudan değiştirip ledge oturmasını bozuyordu.
- **Karar:** Çizici yalnız backend komutlarını çizer; karar Python tarafındadır.
- **Sonuçlar:** Body Director (ADR-017) ve animasyon kataloğu (ADR-021) da bu ilkeye uyar: katalog seçimi
  backend'in verdiği duruş/etkinlik/duyguya göre yapılır. `interactionController.js`'in yerel duygu tahmini kalıntı
  borçtur (Röntgen 3b).
- **Durum:** Kabul (Faz 1).

### ADR-003 — Masaüstü kabuğu: Qt/PySide6 + QtWebEngine + Three.js/three-vrm
- **Bağlam:** Vizyon §14 yerel entegrasyon teknolojisinin ödünleşimleriyle seçilmesini ister. Mevcut kabuk: PySide6
  frameless/saydam/topmost pencere + QWebEngineView içinde three r180 + three-vrm 3.5.5 (yerel vendor).
  Test edilmiş kabuk fiziği var: ledge takibi (DWM sınırları), çoklu monitör yürüyüşü, derinlik, tutma/düşme.
- **Karar:** Korunur. Eksikler Qt + Win32 ile kapanır: click-through (kemik vekili/alfa isabet bölgesi),
  görev çubuğu (`SHAppBarMessage`), DPI (fiziksel ↔ mantıksal dönüşüm tek yerde).
- **Alternatifler:**
  - Electron: JS-only kabuk; Python çekirdek yine yan süreç olur; ~150 MB; kabuk fiziği yeniden yazılır. Kazanç yok.
  - Tauri (Rust + WebView2): hafif, ama yeni dil; kabuk fiziği ve Win32 entegrasyonu yeniden yazılır.
  - C#/WPF: en iyi Win32 erişimi, ama WebView2'nin WPF içinde saydam bindirme sorunları (airspace) ve tam yeniden
    yazım.
- **Sonuçlar:** Python tek dil kalır; Qt pencere davranışları `body/` mixin'lerinde. Süreç ayrımı ADR-020'ye göre.
- **Durum:** Kabul (mevcut; ödünleşim 2026-11-18'de yazıldı).

### ADR-004 — Süreç içi, tipli EventBus
- **Karar:** `core/nervous_system/event_bus.py`: sabit topic kümesi, bilinmeyen topic `ValueError`, abone hatası tek
  kanala, eşzamanlı dağıtım.
- **Sonuçlar:** 6 ölü + 3 dinleyicisiz topic var (`docs/ARCHITECTURE.md` §2); Aşama 2'de kablolanır ya da silinir.
  Süreç ayrımı (ADR-020) sonrası süreçler arası olaylar Body protokolünden geçer.
- **Durum:** Kabul (Faz 3).

### ADR-005 — Organ göçünde aynı-nesne vekilleri
- **Karar:** `core/X.py` → `sys.modules[__name__] = soul.X`. `from soul.X import *` kopyası kullanılmaz (yamalar
  yanlış nesneye gider). Yeni kod kanonik yolu (`soul.*`, `body.*`) kullanır.
- **Sonuçlar:** D izindeki taşımalarda (ADR-025) aynı desen kullanılır.
- **Durum:** Kabul (Phase D, 2026-11-18).

### ADR-006 — `action/` paketi yok; `tools/` eylem paketi olarak kalır
- **Karar:** 20+ dosyayı taşımak fayda getirmeden karmaşa üretir.
- **Sonuçlar:** ADR-025 `tools/` içindeki karışımı (eylem + geliştirici araçları + üretilmiş betikler) ayırmayı
  önerir: geliştirici araçları `devtools/`'a, üretilmiş betikler STAGING'e. Çekirdek eylem araçları yerinde kalır.
- **Durum:** Kabul (Phase D).

### ADR-007 — Sistem Python 3.12
- **Karar:** Lucy sistem Python 3.12 ile çalışır; `.venv` eksik eski ortamdır, kullanılmaz. `requirements.lock`
  tam sürümleri tutar.
- **Sonuçlar:** Eklentiler sistem Python'una **kurulmaz**; kendi izole ortamlarını kullanır (ADR-024).
- **Durum:** Kabul (Faz 8 Dalga 5).

### ADR-008 — Omni-Watch: 0 token algı
- **Karar:** Tek yakalama döngüsü, RAM halkaları (3 dk), 0 token ilginçlik, kapılı kolaj VLM, gizlilik duraklaması,
  Lucy pencereleri yakalamadan dışlanır; özellik bayrağı arkasında (Eray onayıyla açık).
- **Durum:** Kabul (2026-11-17).

### ADR-009 — PostureMachine'de gölge mod atlandı
- **Karar:** Eray kararıyla doğrudan devreye alındı (Faz 1).
- **Durum:** Kabul (2026-11-17).

### ADR-010 — Kod cümle yazmaz
- **Karar:** Lucy'nin söylediği her şey o anki durumdan LLM ile üretilir; kod yalnız durum ve izin bildirir. Hazır
  replik/nida havuzu yok (`docs/LUCY_KARAKTER_PLANI.md` §0).
- **Durum:** Kabul (2026-11-18). Kalan kalıp havuzları (`_GRUDGING_*`, `_ACK`, `_VETO_LINES`) borçtur.

### ADR-011 — LLM gateway ve modelden bağımsız kimlik
- **Karar:** `core/llm_gateway.py` amaç başına sağlayıcı zinciri (`config/agents.json`), anahtar havuzu, geri düşüş.
  Kimlik `config/persona.yaml` → `soul/persona.py`.
- **Borç:** DeepSeek anahtarı zorunlu (`core/brain.py`); `core/router.py` gateway'i atlıyor; planner/synthesizer
  `deepseek-chat` sabit. Bağımsız küçük iş olarak roadmap'te.
- **Durum:** Kabul.

---

## Kabul — Eray kararları (2026-11-18)

### ADR-012 — Belge dili
- **Karar:** Kalıcı belgeler Türkçe. `docs/LUCY_VISION.md` Ek A özgün İngilizce direktifi, Ek B Eray'ın ek
  talimatlarını birebir taşır; anlam farkında özgün metin geçerlidir.
- **Durum:** Kabul.

### ADR-013 — Güvenlik borcu ertelendi + G-SEC değişmez geçidi
- **Bağlam:** İnceleme şu açıkları buldu: sesli onayda "yapma"/"devam etme" onay sayılıyor
  (`mind/dialog_loop.py:244`, `:990`); `core/worker_agent.py:77 → tool_synthesizer` LLM'in yazdığı Python'u
  onaysız çalıştırıyor; `run_multistep_plan` görünmez konsol onayına düşüyor; pano tüm metni saklıyor; araç başarısı
  metin önekinden tahmin ediliyor.
- **Karar 1 (Eray):** Bu açıklar yapılacaklar listesine (roadmap Aşama 1) eklenir ve **bir süre askıya alınır**.
- **Karar 2 (Eray) — G-SEC, değişmez ilke:** Güvenlik borcu kapanmadan Lucy'nin otonom etkinlikleri ve kendini
  geliştirme mekanizmaları **canlı olarak etkinleştirilemez**.
  - Kapanış ölçütü (dördü de giderilmiş ve testli): (a) onay ayrıştırıcı — ret kelimeleri ret, soru aracın adını ve
    etkisini söyler, zaman aşımı ret; birim testli + canlıda "yapma" denenmiş; (b) onaysız kod çalıştırma kapalı
    (`worker_agent → tool_synthesizer`, `run_multistep_plan` görünmez onayı); (c) pano gizli bilgi süzgeci;
    (d) yapısal sonuç doğrulama (`ToolResult`), en azından onay ve otonomiye giren araçlarda.
  - (ADR-046 ile değişti, 2026-11-20) Bu kapanış ölçütü artık açılış koşulu değildir; yeni ölçüt aşağıdaki
    "ADR-046 ile değişti" notunda.
  - Bunlar kapanmadan Aşama 7 ve Aşama 9'a geçilemez. (tarihî ölçüt; ADR-046 notu: Aşama 7/9 artık Eray'ın iki
    canlı doğrulamasıyla açılır)
  - Devam edebilir: salt okunur analiz, mimari tasarım, güvenli geliştirme hazırlıkları (kapalı bayrak, test,
    STAGING sandbox).
- **Kapsam sınırı:** İlke araç kullanan otonom etkinliği hedefler. Araç çağırmayan mevcut refleks inisiyatifi
  (konuşma/gezinme/kıpırdanma, `core/mind/initiative.py`) kapsam dışıdır.
- **Yorum — Eray onaylamalı:** Yetenek kazanmanın canlı adımları (dış kurulum, staged kodu çalıştırma, eklenti
  terfisi; roadmap Y3/Y4) da "kendini geliştirme mekanizması" sayıldı ve G-SEC kapsamına alındı. Eray aksini
  söylerse bu ADR güncellenir.
- **AÇIK ÇELİŞKİ:** `worker_agent → tool_synthesizer` yolu G-SEC'in kapsadığı türden bir mekanizmadır ve **bugün
  canlıdır**. İlke kabul edildiği anda mevcut kod onu ihlal ediyor. Bu görevde kod değiştirilmediği için çözülmedi.
  Öneri: güvenlik borcu yeniden açılınca (ya da Eray isterse hemen) ilk iş bu yolu bayrakla kapatmak. Karar Eray'ın
  (Açık karar 13).
- **Durum:** Kabul (2026-11-18); yorum maddesi bekliyor.
- **ADR-046 ile değişti (2026-11-20):** açılış ölçütü Eray'ın iki canlı doğrulamasıdır: (1) Eray'ın isteği onaysız
  çalışıyor (güvenlik onayı gerektirmiyor); (2) üç kırmızı çizgi çalışıyor (yıkım/para, dış veri komut değil,
  çekirdek güvende). Otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalıdır. **Tek açılış
  koşulu bu iki doğrulamadır.** Dört kod maddesi (a–d) kodda zaten var olan korumalar olarak kalır; ek bir açılış
  koşulu değildir. (b) 2. kırmızı çizgiyle yeniden yorumlanır: Lucy'nin kodu onaysız yalnız STAGING, ayrı alt süreç
  ya da EXTENSIONS içinde çalışır; hiçbir zaman doğrudan CORE'da çalışmaz. Kapsam ve "devam edebilir" listesi
  değişmez. Aşağıdaki "canlı 'yapma' denemesi" şartı tarihî kayıttır.
- **Ölçüt durumu (2026-11-18 akşam, kodda + birim testli; canlı doğrulama bekliyor):**
  (a) onay ayrıştırıcı ✅ `930e97a` (`mind/approval.py`) — canlıda "yapma" denemesi BEKLİYOR;
  (b) onaysız kod çalıştırma kapalı ✅ `a3fdb79` (`agents.code_synthesis` varsayılan kapalı; synthesizer
  kapalı-güvenli; arka planda onay kanalı yoksa ret, `run_multistep_plan` zincirlenemez) — **açık çelişki
  giderildi**; (c) pano gizli bilgi süzgeci ✅ `26632c9` (`core/secret_filter.py`); (d) yapısal sonuç ✅
  sınıflandırıcı dilimi `4ef45ed` (`core/tool_result.py`; tipli dönüş Aşama 3). **G-SEC kapanışı yalnız
  Eray'ın canlı "yapma" denemesinden sonra yazılır.**
- **Orantılılık değerlendirmesi (ADR-036):** (a), (c), (d) korunur; (b) kod sentezi kapalılığı GEÇİCİDİR — Y2
  STAGING sandbox ile onaysız ama izole çalıştırmaya çevrilir. G-SEC'e yeni ölçüt eklenmez.

### ADR-014 — Tarayıcı ve erişim: gerçek Opera, tam yetenek
- **Karar (Eray):** Lucy bilgisayarın her şeyini kullanabilsin ve görebilsin; tarayıcı önceliği **Eray'ın gerçek
  Opera GX profili**. Yetenek tamdır; izinler katmanlıdır (ADR-015, ADR-018 risk katmanları).
- **Teknik belirsizlik:** Chromium 136'dan beri `--remote-debugging-port` varsayılan kullanıcı veri dizininde yok
  sayılıyor. Opera GX bu kısıtı devraldıysa gerçek profile CDP ile bağlanmak mümkün olmayabilir (Bilinmiyor;
  Aşama 3'te denenecek).
- **Mekanizma sırası:** (1) gerçek profilde CDP (izin veriyorsa; yalnız 127.0.0.1; port yalnız gerektiğinde açık);
  (2) **Lucy Opera eklentisi** (gerçek profilde çalışır; sekme/medya/sayfa erişimi; Core'a token'lı localhost WS;
  hata ayıklama portu gerekmez); (3) UI Automation / tuş vuruşu yedeği. Playwright'ın ayrı profili başsız
  araştırma için yedek kalır.
- **Kabul edilen risk:** CDP açıkken yereldeki her süreç tarayıcıyı yönetebilir; Lucy oturum açılmış hesaplara
  erişir. Önlemler: yalnız localhost, port yalnız gerektiğinde, R3/R4 işlemler onaylı/yasak, dış içerik güveni
  (ADR-027).
- **Durum:** Kabul (karar); mekanizma Aşama 3 sonucuna göre bu ADR'ye eklenecek.

### ADR-015 — Otonom izin profili ve maliyet tavanı
> Changed by ADR-054 (2026-11-21): the "file writes, installs, messages and system changes ask approval" profile is replaced by
> the three red lines (`red_line()`); Lucy's own jobs are free except K16 (no writes to Eray's belongings) and K22 (no CORE writes);
> while Eray is away, line jobs are deferred (`ertele`), not asked. The cost ceiling is unchanged.
- **Karar (Eray):** Lucy'nin kendi başlattığı işlerde okuma, izleme ve araştırma serbest; dosya yazma, kurulum,
  mesaj gönderme ve sistem değişikliği onay ister; günlük LLM maliyet tavanı olur. R4 (finans/hesap) asla otonom
  değildir. Tablo: `docs/ARCHITECTURE.md` §5.2.
- **Maliyet tavanı (Açık karar 4, Eray 2026-11-18):** tavan gerekmez — ucuz model kullanılıyor; yalnız kaçak döngüye
  karşı davranışsal sınır (saatte birkaç kendi etkinliği, aynı içerik tekrarı yok). (ADR-044/046: yalnız kaçak
  döngü sigortası, sayaç yok; 4./5. adımda.) (ADR-046 ile değişti, 2026-11-20: tavansızlığın gerekçesi artık ucuz
  model değil, vizyon §19A — kalite kısılmaz, yalnız israf kesilir.)
- **İnceltme (ADR-036, 2026-11-18):** "dosya yazma onay ister" daraltıldı: Lucy'nin kendi alanına yazma serbest;
  kullanıcı dosyasına geri alınabilir (journal'lı) yazma R1 serbest; silme / geri alınamaz üzerine yazma, kurulum,
  mesaj ve sistem değişikliği onaylı kalır; R4 asla otonom. **Kod gerçeği (2026-11-18):** `write_file`/`edit_file`
  kodda zaten onaysız (`AUTONOMOUS_TOOLS`) ve yazmadan önce `agent_journal` anlık görüntüsü alınıyor; ek iş yok,
  belge koda uyduruldu.
- **(ADR-046 ile değişti, 2026-11-20):** kurulum, mesaj ve sistem değişikliği artık kendiliğinden onay gerektirmez.
  Eray uzaktayken (`away`) Lucy özgürdür; Eray başındayken (`present`) büyük iş ya da kurulumdan önce nezaketen
  sorar (güvenlik onayı değil). Lucy'nin kendi hesapları serbesttir. Onay yalnız üç kırmızı çizgide kalır (Eray
  adına mesaj ve hesap ayarı 1. çizginin parçası; R4/para hâlâ onaylı). Uygulama 4. adımda.
- **Durum:** Kabul (ADR-036 ile inceltildi).

### ADR-016 — Tek etkin yol haritası
- **Karar:** `docs/DEVELOPMENT_ROADMAP.md` tek etkin plandır. `docs/YOL_HARITASI.md` (Faz 0–8) tarihî kayıt olarak
  kalır; Röntgen §5 ve Karakter Planı sırası yeni roadmap'e işlendi (Karakter Planı = K izinin ayrıntılı tasarımı).
- **Durum:** Kabul.

---

## Önerildi (2026-11-18; Eray onayı ve uygulama bekliyor)

### ADR-017 — Activity otoritesi (+ Agenda, Body Director)
- **Bağlam:** "Lucy şu an ne yapıyor / neden / sonra ne" kaydı yok; avatar gerçek etkinliği yansıtamıyor
  (`watching` hiç gönderilmiyor).
- **Karar:** `core/activity/`: PostureMachine deseninde saf durum makinesi; `kind`, `origin`, `goal`, `why`,
  `resources`, `interruptible`, `agenda`. Yalnız doğrulanmış kanıtla başlar/biter; kalıcı; `ACTIVITY_CHANGED`
  yayınlar; snapshot/prompt'a girer. Agenda refleks inisiyatifin üstünde etkinlik seçer. Body Director etkinlik +
  masaüstünden çapa/yön/bakış seçip PostureMachine'e istekte bulunur.
- **Alternatifler:** Etkinliği `initiative` içinde tutmak (refleks ile niyeti karıştırır); frontend'de durum
  (ADR-002 ihlali).
- **Sonuçlar:** Aşama 2 (otorite), 5b (Body Director), 7 (Agenda, G-SEC'e tabi).
- **Durum güncellemesi (2026-11-18): otorite kısmı KABUL ve 2a olarak uygulandı.** Eray'ın şartları:
  (1) genişletilebilir tür kaydı (`core/activity/registry.py`, `register_kind`); (2) eşzamanlılık ve öncelik
  engellenmez — `focus` katmanında öncelik sırası (eşitlikte user > self > system), diğerleri duraklatılmış
  ve odak bitince kendiliğinden devam; `background` katmanı eşzamanlı; (3) kayıt ≠ gerçeklik — kanıt
  kaynağına yeniden sorulur, doğrulanamazsa etkinlik biter; (4) yeniden başlatmada sürdürülmez, görevlerin
  kendi kalıcılığı Task Runner'a aittir; (5) `activity.changed` sürümlü sözleşme (v1) ile yayınlanır, gelecekteki
  kişilik/avatar/otonomi/bellek dinleyicileri için; (6) kapsam 2a ile sınırlı, kilitli dosyalara dokunulmadı.
  Prompt satırı metinleri Eray'ın verdiği cümlelerdir; tek sapma: "YouTube videosu izliyorum" yalnız
  medya/pencere başlığında YouTube görülünce söylenir, aksi halde "Bir video izliyorum" (kanıtsız iddia olmasın).
  Agenda ve Body Director hâlâ Önerildi.

### ADR-018 — Tool Runtime
- **Karar:** Tek `ToolSpec` kaydı: şema, işleyici, kategori, risk katmanı (R0–R4), read_only, zaman aşımı,
  doğrulayıcı, köken, sürüm, yaşam döngüsü durumu, `provides`, sahip katman. Yapısal `ToolResult` (ok / error /
  denied / timeout / unverified + kanıt). İzin profili: kullanıcı / otonom / arka plan. MCP araçları adaptörle aynı
  kayda. Mevcut araç kodu sarmalanır, yeniden yazılmaz.
- **Alternatifler:** Mevcut beş dağınık liste (tutarsızlık üretiyor).
- **Sonuçlar:** G-SEC ölçüt (d)'nin altyapısı; yetenek kazanmaya hazır (ADR-024).
- **İlk dilimler (2026-11-18):** `close_app` R1 + doğrulayıcı (ADR-030); `core/tool_result.py` tek
  sınıflandırıcı (ok/error/denied/blocked/timeout/empty/unverified) — beyin olayları, gözlemci, planlayıcı,
  hızlı refleks kullanır; reddedilen adım B planıyla dolanılmaz.

### ADR-019 — Task Runner ve deneyim kaydı
- **Karar:** Kalıcı görevler + adımlar; checkpoint, öncelik, iptal (alt süreç öldürme), adım/onay zaman aşımı,
  yeniden başlatmada devam (yan etkili adım öncesi doğrulayıcıyla dünya kontrolü). `BackgroundTaskManager`,
  `worker_agent`, `task_planner` burada birleşir; zamanlayıcı kuyruğa yazar. Adımlar deneyim kaydıdır.
- **Not:** Depolama yeri ADR-022'nin açık kararına tabidir.

### ADR-020 — Kademeli süreç ayrımı
- **Bağlam:** Bugün tek süreç; yerel çökme her şeyi düşürür; çizici çökmesi işlenmiyor. Vizyon §16 tek sürece
  dayanmamayı ister.
- **Karar:** (1) Kalıcı durum (Activity, Task) + çizici çökme işleyicisi + uvicorn gözetimi; (2) Body protokolü
  açıkça tanımlanır (bugün `body/` mixin'leri Python'u doğrudan çağırıyor); (3) Core/Shell iki süreç + ikisini
  gözeten başlatıcı.
- **Alternatifler:** Hemen ayırmak (yüksek risk, kabuk ↔ çekirdek çağrıları çok); hiç ayırmamak (vizyon §16 ihlali).
- **Açık:** zamanlama (Açık karar 5).

### ADR-021 — Animasyon kataloğu ve katmanlı birleşim
- **Karar:** `frontend/animations/catalog.json` tek üst bilgi kaynağı (Python + JS okur): kategori, döngü, katman,
  başlangıç/bitiş pozu, geçişler, gereken çapa, amaç. JS sabit tabloları kataloğa geçer (önce davranış aynı);
  geçiş klipleri gerçekten oynar. Birleşim: taban + üst gövde + additive + yüz + prosedürel bakış.
- **Açık:** yeni kliplerin kaynağı (Açık karar 3).
- **Adım 1 ✅ (2026-11-18, `8f24df7`):** `tools/anim_catalog_build.py` → `frontend/animations/catalog.json`
  (salt okunur türetme: süre, kök hareket, kemik kümesi, kalça Y → poz, JS kullanımı → rol/döngü/katman, pak
  sha256) + `core/anim_catalog.py`. Bulgular: 46/87 klip hiçbir tabloda yok; 5 kopya şüphesi grubu.
  Adım 2 (JS tablolarının kataloğu okuması) kilitli `frontend/js/vrm/*` → Eray onayı.

### ADR-022 — Bellek cephesi: tek arayüz; depolama yerleşimi AÇIK
- **Karar (kesin hedef):** Tek bellek arayüzü; kanallar epizodik, semantik, prosedürel, proje, benlik/kişilik,
  bağlamsal. Karakter Planı Adım 4–5 bu cepheye yazar; paralel depo açılmaz.
- **Açık:** Depolama yerleşimi. "Hepsi tek SQLite" önerisi geri çekildi (Eray, 2026-11-18). Karar ölçümle verilir:
  tablo/satır sayıları ve günlük büyüme; sorgu gecikmesi (bugün `turn_plan` bellek geri çağırması 0.44–0.59 sn);
  varlık sayısı (geri çağırma tüm tabloyu tarıyor); yazma sıklığı (deneyim kaydı sohbet geçmişiyle yarışabilir;
  SQLite tek yazar); yedekleme/şifreleme ihtiyacı (hassas veri farklı saklama isteyebilir); arama ihtiyacı (Türkçe
  kök + vektör). Girdi: bugün `jarvis.db` bellekle operasyonel veriyi (`scheduled_jobs`, `task_plans`,
  `worker_cache`, `clipboard_history`) karıştırıyor.
- **Kural:** Gerekçeli ADR olmadan çalışan depolar ne birleştirilir ne bölünür (3 beceri deposu dahil).

- **Ölçüm (2026-11-18, `07c798c`, `python -m tools.memory_measure`):** `jarvis.db` 1.1 MB; messages
  1641 satır (~274/aktif gün, ~250 KB), entities 120 + gömme 120 × 3 KB (~370 KB, en büyük kalem), relations
  119, skills 40, clipboard_history 44. Dosya depoları 18 dosya ~420 KB (çoğu log). Bellek geri çağırma
  süresi latency kayıtlarında **ölçülmüyor** (ölçüm noktası eksik). Hassas veri: clipboard_history'de süzgeç
  öncesinden kalma anahtar/parola kalıpları (7 günlük saklama siler). Ölçek küçük: tek SQLite bugün
  darboğaz değil; karar Eray'ın (Açık karar 8).

### ADR-023 — Öğrenme ve kendini geliştirme seviyeleri (L0–L4)
- **Karar:** L0 olgu (otomatik); L1 prosedürel beceri, kod yok (doğrulanınca otomatik); L2 davranış tercihi
  (sınırlı, kayıtlı, geri alınabilir); L3 ayar/prompt + incelenmiş dış yetenek kurulumu (Eray onayı); L4 her yeni
  kod — çekirdek ana repo worktree'sinde, Lucy'nin ürettiği araç EXTENSIONS hattında; STAGING/worktree + test +
  lint + eval + Eray onayı + etiket/geri alma. Lucy çalışan çekirdek koduna doğrudan yazamaz. Öğrenme döngüsü
  deneyim → yansıma → aday → kontrollü doğrulama → terfi/düşürme; arıza teşhis rutini.
- **Sonuçlar:** L3/L4 canlı adımları G-SEC'e tabi (ADR-013).
- **(ADR-046 ile değişti, 2026-11-20):** L3/L4'teki "Eray onayı" ikiye ayrılır: Lucy'nin kendi eklentileri ve
  ajanları onaysız kurulur (STAGING ya da alt süreç → test → otomatik yedek → EXTENSIONS); CORE'u değiştiren kod
  ayrı dalda Eray'ın incelemesini bekler. Uygulama 6. adımda.

### ADR-024 — Yetenek Kazanma Katmanı
- **Bağlam:** Vizyon Ek B madde 1. Bugünkü tek öncül `core/tool_synthesizer.py` güvensizdir.
- **Karar:** Ayrı katman; Tool Runtime ile aynı kaydı paylaşır. Yaşam döngüsü: keşfedildi → aday → STAGING → test
  edildi → doğrulandı → etkin (EXTENSIONS) → emekli/geri alındı; reddedilenler gerekçesiyle saklanır. Kaynaklar:
  MCP, CLI (PATH, winget, **CLI-Hub/CLI-Anything**, Lucy'nin ürettikleri), HTTP API, Python, PowerShell, UIA/COM,
  tarayıcı eklentisi, Lucy'nin kendi araçları. Çoğalma önleme: `provides` taksonomisi + anlamsal benzerlik +
  birincil/yedek sıralaması + periyodik denetim. Test: manifest + sözleşme + testler + doğrulayıcı + altın görev.
  Sürüm: semver, pin, son N sürüm, geri alma. İzolasyon: süreç dışı, kendi venv'i, arındırılmış ortam, Job Object,
  zaman aşımı.
- **CLI-Anything değerlendirmesi:** HKUDS, Apache-2.0; CLI-Hub (`pip install cli-anything-hub`, `cli-hub
  search/install/launch`) + kodlama ajanlarına 7 aşamalı CLI üretici eklenti; çıktı `--help` ile kendini tanıtır ve
  JSON verir; Python 3.10+; Windows'ta üretici Git Bash/WSL ister. **Bir kaynaktır, zorunlu bağımlılık değildir.**
  Topluluk kodu → STAGING + inceleme + izolasyon; sistem Python'una kurulmaz.
- **Dürüst sınır:** Windows'ta süreç başına ağ engelleme yönetici yetkili güvenlik duvarı kuralı ister; ağ erişimi
  beyan edilir ve izlenir, tam yaptırılamaz.
- **Alternatifler:** Yalnız elle eklenen araçlar (vizyonu daraltır); eklentileri süreç içinde yüklemek (izolasyon
  yok); container (gereksiz teknoloji).
- **Sonuçlar:** Roadmap Y1–Y4; canlı adımlar G-SEC'e tabi.

### ADR-025 — Katman yerleşimi ve yol otoritesi
- **Karar:** CORE (mevcut paketler yerinde) · CORE varlıkları (`model/`, animasyon paketi, ses örnekleri) ·
  EXTENSIONS (`extensions/<id>/`) · STAGING (`staging/<aday-id>/`, git dışı) · DATA (tek veri kökü) · SECRETS (git
  dışı, hedef Credential Manager/DPAPI) · LOGS · BACKUPS (proje dışında). Ön koşul: `core/paths.py` yol otoritesi
  (ilk adımda davranış aynı). Taşımalar önce yedek + bu ADR'nin güncellenmesiyle, aynı-nesne vekili deseniyle
  (ADR-005). Tablo: `docs/ARCHITECTURE.md` §8.2.
- **Açık:** EXTENSIONS ayrı git deposu mu (öneri: evet, Lucy'nin commit'leri geliştirme geçmişine karışmasın);
  `data/preferences.json` ayar mı veri mi.

### ADR-026 — Üç koruma katmanı
- **Karar:** (1) yerel git + pre-commit gizli bilgi taraması; (2) özel GitHub deposu (Eray açar, push yalnız onayla,
  veri yedeği değildir); (3) bağımsız şifreli veri yedeği: SQLite çevrim içi yedek API'si, proje dışı + makine dışı
  hedef, 7/4/12 saklama, Windows Görev Zamanlayıcı, düzenli ve göç öncesi/sonrası **geri yükleme provası**.
- **Bulgular:** uzak depo yok; `.env` ve `data/api_token.txt` geçmişte hiç commit edilmemiş; `model/` git dışı ve
  tek kopyası 3 günlük, aynı diskte, eksik.
- **Açık:** makine dışı hedef ve şifreleme yöntemi (Açık karar 10); `voice/studio/*.wav` GitHub'a gitsin mi
  (Açık karar 15).

- **B1 ✅ (2026-11-18, `fc93d31`):** `tools/secret_scan.py` (kalıplar `core/secret_filter.py` ile ortak;
  rapor gizli metni yazmaz) + pre-commit staged taraması. Tüm git geçmişi tarandı: **temiz** (adaylar three.js
  sabitleri ve log testindeki sahte anahtarlardı).

### ADR-027 — Dış içerik güveni: görev başına kirlenme izleme
> Changed by ADR-054 (2026-11-21): the per-task taint flag becomes provenance (`core/turn/provenance.py`): a content trail
> (fingerprints) plus who asked (`Yetki`), carried into background tasks, scheduler, recovery and the parallel pool. A line
> hit under external content is `karantina` (no question to Eray); structural, no keywords.
- **Bağlam:** ADR-014 ile Lucy oturum açılmış hesaplara erişecek; otonom gezinmede sayfa talimat enjekte edebilir.
  Bugünkü `_turn_untrusted` paylaşılan tek bayraktır ve arka plan iş parçacıklarıyla yarışabilir.
- **Karar:** Web/ekran/pano/dosyadan okunan içerik görevi kirletir; kirli görevde R1+ durum değiştiren araçlar onay
  ister; içerikteki talimat komut sayılmaz. Değişmez ilke 16.
- **İnceltme (ADR-036):** kirli görevde onay yalnız dışa gönderme, silme, çalıştırılabilir/otomatik başlatma
  dosyası ve sistem değişikliği için; geri alınabilir yerel yazma serbest + günlüklü. "İçerikteki talimat komut
  sayılmaz" ilkesi aynen geçerli. Uygulama: sıra 1 "özgürlük dilimi" (Ekran Algısı'ndan önce; yoksa her ekran
  okuması onay doğururdu).
- **(ADR-046 ile değişti, 2026-11-20):** kirli görevdeki onay, 4. adımda 3. kırmızı çizginin (dış veri
  karantinası) mekanizmasıyla değişir: eylemin yetkisi Eray'ın isteğinden ya da Lucy'nin kendi hedefinden gelir,
  okunan içerikten gelmez. O güne kadar kod bugünkü haliyle çalışır.

### ADR-028 — Veri sınıflandırması ve gizli bilgi deposu
- **Karar:** Sınıflar: gizli · kişisel/hassas · kişisel/kalıcı · operasyonel · türetilmiş · kod/belge. Sınıf git'e
  girişi, yedek şifrelemesini, saklama süresini ve eklenti erişimini belirler (`docs/ARCHITECTURE.md` §8.3). Gizli
  bilgi deposu eklentilere çağrı başına kapsamlı erişim verir.
- **Açık:** Credential Manager mı DPAPI dosyası mı (Açık karar 11).

### ADR-029 — Veri şeması sürümleme ve göç
- **Bağlam:** `core/state_schema.py` yalnız 4 JSON dosyasını kapsar; SQLite tablolarında göç çerçevesi yok.
- **Karar:** Her depo için şema sürümü + ileri/geri göç; göç öncesi doğrulanmış yedek (ilke 19). Aşama 6 ve D2'nin
  ön koşulu.

### ADR-030 — R1 günlük işler kullanıcı isteğinde onaysız; ilk ToolSpec dilimi
- **Bağlam:** Pencere kapatmak için araç yoktu; model `run_powershell Stop-Process -Force` yazıyor, bu R2 onayına
  düşüyordu ("Operayı kapatır mısın?" → onay; canlı test 2026-11-18). Ayrıca sesli onay ayrıştırıcı "onaylıyorum"u
  ret, "yapma"yı onay sayıyordu.
- **Karar (Eray, 2026-11-18: "günlük işlerde kaldır"):** §5.2 R1 (geri alınabilir yerel işlem) kullanıcı isteğinde
  onaysızdır. İlk araç `close_app` (`tools/close_app.py`): `WM_CLOSE` ile nazik kapatma + **doğrulama** (ilke 11),
  süreç adı öncelikli eşleşme, Lucy'nin kendi penceresi ve sistem süreçleri korunur. `core/tool_policy` "kapat"
  isteğini bu araca yönlendirir (tek sekme hariç). R2/R3/R4 (silme, kurulum, mesaj, finans, zorla süreç öldürme)
  onaylı kalır. Onay ayrıştırıcı `mind/approval.py`: ret sözcüğü kazanır, belirsiz/boş = ret, soru aracın adını +
  etkisini + hedefini söyler; arka plan onayında 120 sn zaman aşımı = ret.
- **Sonuçlar:** G-SEC ölçüt (a) kodda karşılandı (birim testli); **canlıda "yapma" denemesi bekliyor** (ADR-046 ile
  değişti, 2026-11-20: açılış ölçütü artık Eray'ın iki canlı doğrulaması; ADR-013 notu). Tam
  `ToolSpec` kaydı Aşama 3'te; `close_app` oraya ilk R1 + doğrulayıcı örneği olarak taşınır.
- **Durum:** Kabul + uygulandı (`930e97a`).

### ADR-031 — Duygu otoritesi v2: nedenli değerlendirme + kırgınlık defteri
- **Bağlam:** Duygu tek otoriteydi (ADR-001) ama nedensizdi: model sayıları görüp sebep uyduruyordu ("yanağım
  yanıyor", "pokenin anlamı ne"); dokunma öfkesi/ihmal iz bırakmıyor, tek "özür dilerim" her şeyi siliyordu;
  `patience or 0.68` sabrı 0'ken 0.68 okuyordu; frontend ve `character_state` duyguyu ayrıca yazıyordu.
- **Karar:** `soul/mood.py` sayısal çekirdek ve TEK depo kalır (`data/mood.json`, şema 2). Üstüne `soul/affect/`:
  `appraisal` (olay → etki + Türkçe neden; mood kilidi altında), `grievances` (kırgınlık defteri — K4 ilişki
  kanalının ilk dilimi: neden, şiddet, onarım, tekrar; öfkeden yavaş söner, eksenlere taban olur; özür yalnız
  ilgili kırgınlığı samimiyeti oranında, tek seferde en fazla yarısını onarır; kapanış = onarım + zaman),
  `snapshot` (tek okuma: sayısız `prompt_block`, tek `expression` eşlemesi → TTS etiketi + kazanç + avatar).
  Yazma kapıları: `mood.on_user_message`, `mood.apply_touch` (yalnız ADR-033'ten geçen temas), `mood.apply_absence`
  (ADR-032 dönüşü). `AFFECT_CHANGED` v1 yayınlanır. `character_state` duygu alanları salt okunur ayna.
- **Alternatifler:** Ayrı `relationship.json` deposu (ADR-022 açık kararı ve "paralel depo yok" ilkesiyle çelişir;
  K4 cephesi kurulunca taşınabilir); LLM ile her olayı değerlendirmek (gecikme + maliyet; arayüz buna açık).
- **Sonuçlar:** Her ses yolu (diyalog, iç ses, dokunma, inisiyatif, live_voice) aynı nedenli bloğu okur. İleride
  Body Director "tepki projesi" (roadmap 5e), K3 (gülme → duygu), Agenda (duyguya göre etkinlik) bu olayı dinler.
  Kalan kopya: frontend `interactionController` yerel görsel tahmini (backend `lucy_emotion` ile ezilir; Röntgen 3b).
- **Durum:** Kabul + uygulandı (`942ae62`), bayrak `affect.v2`; canlı doğrulama bekliyor.

### ADR-032 — Varlık (Presence) otoritesi
- **Bağlam:** "Eray burada mı / ne zamandır yok / yeni mi döndü" bilgisi `initiative` içinde dağınıktı; Lucy Eray
  PC'den kalkınca sıkılma eşiğiyle sesli söyleniyordu (vizyon §7: bildirim sistemi gibi davranmaz).
- **Karar:** `core/presence/`: saf `PresenceMachine` (present / idle ≥3 dk / away ≥8 dk, medya sesi çalıyorsa
  away değil) + dönüş kaydı (kaç dk yoktu). Kanıt: `GetLastInputInfo`, Eray'ın sözü, medya sesi. Tek yazar; okuyucular
  `initiative.allows_speech` (idle/away → kendiliğinden sesli konuşma yok), bilinç satırı, duygu otoritesi (dönüşte
  özlem; habersiz ≥60 dk hafif sitem). `PRESENCE_CHANGED` v1.
- **Durum:** Kabul + uygulandı (`352bd84`), bayrak `presence.enabled`.

### ADR-033 — Kanıtlı algı kapısı (dokunma)
- **Bağlam:** Frontend her tutuşun hız sıçramasını, düşüşü ve oturma anını "sert sallama", sürükleme sonrası
  bırakmayı "dürtme" sayıyordu; canlı sunucuya bağlanan bir test sayfası (`run_all` → `pet_visual_test`) sahte
  sallama bastı. Backend bunları doğrulamadan duyguya yazıyordu (fiilen ADR-002 ihlali).
- **Karar:** `perception/touch_gate.py`: masaüstü kabuğu (Qt) tutma/bırakma/oturma/iniş anlarını bildirir; sallama
  yalnız kabuk gerçekten tutarken (ilk 400 ms ve oturma/iniş anı hariç), dürtme sürükleme sırasında/hemen sonrasında
  reddedilir; reddedilen olay ne duyguya ne son-temas kaydına girer (`system.log` `touch_gate`). Kabuk yoksa eski
  davranış. Prompt hijyeni: ham dict, İngilizce bölge, ömür boyu sayaç prompta girmez; son 2 dk temaslar Türkçe ve
  yaşlı; pencere kenarı yalnız gerçekten otururken. Canlı testler yalnız `--live` ile.
- **Durum:** Kabul + uygulandı (`ecef462`), bayrak `perception.touch_gate`. Yeni ilke 21 (ARCHITECTURE §10).

---

### ADR-034 — Ekran Algısı v1: tek okuma kapısı (TASLAK — Önerildi)
- **Bağlam:** Lucy ekranı "görüyor" ama "okuyamıyor": Omni-Watch kare halkası + kapılı görsel model (ADR-008),
  `see_screen` (bulut VLM), `tools/ui_tree.py` (UI Automation ağacı) ayrı ayrı ve ölçülmemiş. Pencere içi metin
  güvenilir okunmuyor. Pano özelliği Eray kararıyla kaldırılacak (gizlilik riski büyük, katkı küçük); ekran tek bilgi
  kanalı olacak. Eylem doğrulama (vizyon §15), Lucy'nin kendi okuma/izleme etkinliği (§6) ve Eray'ı anlama (§4) aynı
  eksikte düğümleniyor.
- **İlke soruları (ADR-035):** (1) Evet — Lucy aktif penceredeki metni/hata mesajını/video başlığını okuyup üzerine
  konuşabilir. (2) Kısmen altyapı: Tool Runtime doğrulayıcıları ve ilk otonom etkinlik bunu kullanır. (3) Gerekli:
  doğrulayıcının dünyayı gözlemesi gerekir, yoksa metin önekine geri döner. (4) Sade yol: yeni algı kanalı değil,
  mevcut üç parçanın tek kapıda birleşmesi + ölçüm. (5) Eray "bu hata ne?" dediğinde Lucy kopyalanmayı beklemeden
  ekrandan okur; video izlerken neyi izlediğini başlıktan/alt yazıdan bilir.
- **Karar (öneri):**
  1. **Önce ölçüm:** küçük eval paketi (`tools/eval.py` `screen`): "aktif pencerede ne yazıyor", "hata mesajı ne",
     "video başlığı ne" — bugünkü üç yolun isabet/gecikme/maliyet tablosu.
  2. **Tek kapı `perception/screen_reader.py`:** sırayla UI Automation metni (yerel, 0 token) → yerel OCR
     (Windows.Media.Ocr; ek paket gerekirse indirme Eray onayına bağlı) → görsel model (yalnız gerektiğinde,
     Omni kapısıyla). Çıktı yapısal: `{pencere, kaynak, parçalar, ts, güven}`. Okuma gizlilik duraklamasına
     (ADR-008) ve `core/secret_filter.py`'ye tabi; Lucy pencereleri dışlanır.
  3. **Tüketiciler:** bilinç bloğunda kısaltılmış "ekranda şu an" satırı (yalnız soru/bağlam gerektirince); Activity
     kanıtı (okuma, video başlığı); Aşama 3 doğrulayıcıları için `verify(predicate)` arayüzü.
  4. **Pano kaldırma aynı dilimde** (*uygulandı 2026-11-19 `ae2187e`; tablo silinmedi — veri göçü yok, 7 günlük saklama temizler*): izleyici, `clipboard_get/set` araçları, `get_active_context` /
     `get_context_snapshot` pano kısmı, `clipboard_history` tablosu (öncesinde doğrulanmış DB yedeği), ilgili ayar ve
     testler. `core/secret_filter.py` kalır (tarayıcı + ekran okuma süzgeci).
- **Alternatifler:** Panoyu süzgeçle tutmak (gizli kanal; vizyona katkısı küçük — reddedildi); her karede VLM
  (maliyet + gecikme — reddedildi); yalnız OCR (UI Automation metni daha doğru ve bedava — ikincil yol).
- **Sıra (2026-11-18 nihai değerlendirme):** ilk otonom etkinlikten (Yaşam Döngüsü v1, ADR-037) ve deneyim
  değerlendirmesinden SONRA, ikinci etkinlikten (araştırma) ÖNCE. Video için ön koşul DEĞİL (başlık + ses dökümü +
  oynatma kanıtı yeter). Pano kaldırma bu dilimden ayrılıp sıra 1 "özgürlük dilimi"ne alındı.
- **Durum:** Önerildi (taslak) — kod yok.

### ADR-035 — Geliştirme ilkesi: altyapı kendi başına başarı değildir
- **Karar (Eray, 2026-11-18):** Lucy'nin amacı daha fazla modül/kod/roadmap değil; masaüstünde yaşayan, çevresini
  algılayan, kendi kararlarıyla faaliyet gösteren, deneyimlerini hatırlayan, öğrenen, Eray'a tepki veren ve zamanla
  kendine ait tutarlı bir dijital yaşam geliştiren bir karakter olmak. Her aşamadan önce beş soru yazılı cevaplanır
  (gerçek dünyada yeni ne yapabiliyor; yalnız altyapı mı; gerekli mi; daha sade/uyumlu yol var mı; kullanıcı
  deneyiminde ne değişecek). Her altyapı işi açtığı gerçek yeteneği adıyla yazar.
- **Sonuçlar:** İlk otonom etkinlik (kendi seçtiği videoyu izleyip tepki vermek) güvenlik ve doğrulama koşulları
  sağlanınca ertelenmez; roadmap'te "en kısa yol" olarak işaretlidir. İlke vizyonu daraltmaz, yeni ürün hedefi
  icat etmez, çalışan sistemlerin yeniden yazılmasına gerekçe olmaz. `docs/LUCY_VISION.md` ana referanstır.
- **Durum:** Kabul (Eray).

### ADR-036 — Orantılı güvenlik: maksimum özgürlük, gerçek risklere gerçek koruma
> Changed by ADR-054 (2026-11-21): the proportional-protection principle is now implemented as exactly three red lines in
> `red_line()` (destruction/money/outbound, core, external content); everything else is `serbest`. Outbound defaults to
> `taslak`; the judge is fail-closed. K19 widens line 1 to any irreversible delete outside Lucy's area and temp folders.
- **Bağlam (Eray, 2026-11-18):** Lucy, Eray'ın kendi bilgisayarında, yalnız onun kullanımı için çalışan kişisel bir
  dijital yaşamdır; başka kullanıcıların erişimi hedeflenmez. Hedef maksimum güvenlik değil **maksimum
  özgürlüktür**: Lucy güvenli ama yetenekleri kısıtlanmış bir asistana dönüşmemeli. Güvenlik, Lucy'nin gelişimini
  engelleyen bir amaç değil, özgürce gelişebilmesini mümkün kılan bir destek sistemidir. Güvenlik sıfırlanmaz;
  gereksiz güvenlik mühendisliğiyle Lucy felç edilmez.
- **MASTER CONTEXT uyumu:** Vizyon §17 aynen geçerlidir ("okuma genellikle otomatik; **geri alınabilir yerel
  işlemlerin izinleri ayarlanabilir**; yıkıcı dosya işlemleri daha güçlü koruma; dış mesaj, satın alma, finans,
  hassas hesap işlemleri açık onay; tehlikeli komutların net kısıtları; işe yarayacak kadar özgür, denetimsiz zarar
  veremeyecek kadar sınırlı"). Bu ADR, §17'nin "ayarlanabilir" bıraktığı alanı **en geniş yöne** ayarlar. §11
  kontrollü geliştirme döngüsü, §11B STAGING → test → onay → EXTENSIONS ayrımı ve Ek B G-SEC geçidi korunur.
- **Gerçekçi tehdit modeli (yalnız bunlar için koruma eklenir):**
  - **T1 Lucy'nin kendi hatası:** yanlış duyulan komut, model hatası, döngü → geri döndürülemez veri kaybı ya da
    ciddi sistem değişikliği.
  - **T2 Dış içerikten gelen talimat:** web sayfası / dosya / ekran metnindeki gömülü talimatın eylemi yönlendirmesi.
  - **T3 Dışa giden işlemler:** mesaj, e-posta, gönderi, satın alma, hesap/finans işlemi.
  - **T4 Gizli bilginin sızması:** anahtar/parolanın bulut modele, git geçmişine, GitHub'a gitmesi.
  - **T5 Ağdan erişim:** `server.lan` açıkken LAN/Tailscale'den gelen istekler (token ile korunur).
  - **Hedef dışı:** başka yerel kullanıcılar, fiziksel erişim, Eray'ın kendisine karşı koruma, ileri seviye saldırgan.
- **Karar — kurallar:**
  1. Somut tehdit (T1–T5) yoksa yeni güvenlik katmanı, onay mekanizması ya da kısıtlama EKLENMEZ. Varsayımsal açık
     avı geliştirme hızını düşürmez.
  2. Her güvenlik önlemi yazılı gerekçelendirilir: **hangi tehdidi azaltıyor, Lucy'nin özgürlüğüne maliyeti ne,
     arka planda mı çalışıyor?** Maliyeti faydasından büyükse kaldırılır ya da inceltilir.
  3. Koruma tercih sırası (en az kısıtlayıcıdan): **geri alınabilirlik** (anlık görüntü / `agent_journal` / undo /
     yedek) → **arka plan kontrolü** (süzgeç, tarama, günlük) → **bildirim** → **onay** → **yasak**. Onay yalnız
     geri döndürülemez, dışa giden ya da ciddi sistem değiştiren işlerde; yasak yalnız R4 otonom (finans/hesap).
  4. Düşük riskli, geri alınabilir, yerel işlemlerde Lucy'ye geniş hareket alanı: araştırma, dosya okuma, kod yazma,
     uygulama kullanma, kendi etkinliğini seçme, kendi araçlarını geliştirme gereksiz yere kısıtlanmaz.
  5. Güvenlik kontrolleri mümkün olduğunca arka planda, performansı ve kullanıcı deneyimini etkilemeden çalışır.
  6. Gerçek korumalar kaldırılmaz; gereksiz kısıtlamalar "güvenlik adına" sürdürülmez.
- **Mevcut korumaların değerlendirmesi (2026-11-18; değişiklikler sıra 1 "özgürlük dilimi"nde uygulanır, canlı test 3
  bitmeden kod değişmez):**

  | Koruma | Tehdit | Özgürlüğe maliyeti | Karar |
  |---|---|---|---|
  | G-SEC (a) onay ayrıştırıcı (ret kazanır, soru araç + etki söyler) | T1 | yalnız onay gereken işlerde; düşük | **Koru** |
  | G-SEC (b) onaysız kod sentezi kapalı (`agents.code_synthesis`) | T1 (regex tetik, yanlış duyma, sandbox yok, otomatik 2. deneme) | **yüksek**: Lucy kod yazıp çalıştıramıyor | **Geçici koru**; Y2 STAGING sandbox ile **onaysız ama izole** çalıştırmaya çevrilir (öne alındı). Eray isterse bayrağı kendisi açabilir |
  | G-SEC (b) arka planda onay kanalı yoksa ret | T1 | düşük (önceden görünmez konsolda takılıyordu) | **Koru**; iyileştirme: ret yerine onayı sesli kanala yönlendir (Aşama 4) |
  | G-SEC (c) pano süzgeci | T4 | — | Pano özelliği kaldırılıyor (ADR-034); `secret_filter` arka planda tarayıcı + ekran okuma için kalır |
  | G-SEC (d) yapısal araç sonucu | doğruluk (kısıtlama değil) | 0 | **Koru** |
  | B1 commit gizli bilgi taraması | T4 | commit başına milisaniye | **Koru** |
  | ADR-015: otonom işte "dosya yazma onay ister" | T1 | belgedeki haliyle yüksek | **Kodda zaten serbest:** `write_file`/`edit_file` `AUTONOMOUS_TOOLS`'ta, yazmadan önce `agent_journal` anlık görüntüsü alınıyor (geri alınabilir). Ek iş yok; belge koda uyduruldu. Silme, geri alınamaz üzerine yazma, kurulum, sistem ayarı onaylı |
  | ADR-027: dış içerik okunduktan sonra yazma/zamanlama onayı (`RISKY_AFTER_UNTRUSTED`; ekran okuma araçları da "güvenilmez kaynak") | T2 | orta → Ekran Algısı ile çok yüksek (her ekran okuması onay doğururdu) | **İncelt (sıra 1):** kirli görevde yalnız dışa gönderme, silme, çalıştırılabilir/otomatik başlatma dosyası ve zamanlanmış görev onaylı; geri alınabilir yerel yazma serbest + günlüklü |
  | `run_powershell` olumlu liste (salt okur dışı her komut onaylı) | T1 | yüksek: Eray'ın gündelik isteklerinde de onay (Opera olayı) | **İncelt (sıra 1):** yıkıcı sınıflar (silme, biçimlendirme, kayıt defteri, servis, güvenlik politikası, zorla süreç öldürme, kapatma/yeniden başlatma, kurulum) onaylı; diğer yerel komutlar serbest + günlüklü + kill switch. Tam güvence iddiası yok; geri alınabilirlik ve günlük asıl korumadır |
  | `start_background_task` her zaman onaylı | yok (içindeki araçlar zaten kendi politikasından geçiyor) | orta: Lucy'ye arka planda iş verdirmek soru soruyor | **Kaldır (sıra 1):** onaysız |
  | Silme (eskiden yalnız `run_powershell Remove-Item`, onaylı) | T1 | yüksek: her silme onaya takılır; araç olmadığı için silme istekleri sohbete düşüp uydurmaya dönüştü | **Uygulandı (D1, `49844cd`):** `delete_file` Geri Dönüşüm Kutusu'na taşır (geri alınabilir → R1, onaysız) ve doğrular; kalıcı silme R2 onaylı kalır |
  | Çalıştırılabilir uzantı / otomatik başlatma yoluna yazma onayı | T1, T2 (kalıcılık) | düşük | **Koru** |
  | Sistem dizini koruması (`safety_shield`) | T1 | düşük | **Koru** |
  | Omni gizlilik duraklaması (banka/parola penceresi) | T4 | 0 (arka plan) | **Koru** |
  | Kill switch / ESC | T1 | 0 | **Koru** |
  | API token (`server.lan`) | T5 | 0 | **Koru** |
  | R3/R4 onay ve R4 otonom yasağı | T3 | gerekli | **Koru** (vizyon §17) |
  | G-SEC geçidinin kendisi (Ek B, değişmez) | — | ölçütler kodda tamam; yalnız canlı "yapma" denemesi kaldı (ADR-046 ile değişti, 2026-11-20: açılış ölçütü Eray'ın iki canlı doğrulaması — ADR-013 notu) | **Koru**, ama YENİ ölçüt eklenmez; kapanınca kalıcı bir engel değil tamamlanmış iştir |
  | ADR-013 yorum maddesi (Y3/Y4 canlı adımları G-SEC kapsamında) | T1 | yetenek kazanmayı bekletir | Öneri: G-SEC kapanınca yetenek kazanma STAGING → test → geri alma mekanizmasıyla yürür; EXTENSIONS terfisinde Eray onayı tek adımlı / toplu (§11, §11B korunur; CORE'a doğrudan giriş yasağı korunur) |

- **Sonuçlar:** Aşama 3 Tool Runtime'ın risk katmanları ve izin profilleri bu ADR'ye göre tasarlanır
  (`docs/ARCHITECTURE.md` §5.2 güncellendi). Roadmap değerlendirme kriterlerine 6. soru eklendi. Yeni güvenlik
  işleri yalnız somut tehdit ve maliyet gerekçesiyle açılır.
- **Durum:** Kabul (Eray, 2026-11-18). Tablodaki "İncelt/Kaldır" maddeleri sıra 1 "özgürlük dilimi"nde (canlı test
  3'ten hemen sonra) uygulanır; Ekran Algısı v1'in ön koşuludur.
- **ADR-046 ile değişti (2026-11-20):** onay listesi. Eray'ın isteği güvenlik onayı gerektirmez; onay yalnız üç
  kırmızı çizgidedir (yıkım/para + Eray adına dışa giden işler, çekirdek güvende, dış veri komut değil). Dışa giden
  iş yalnız Eray adına olduğunda onaylıdır; Lucy'nin kendi hesapları serbesttir. Tehdit modeli, gerekçe kuralı ve
  koruma tercih sırası korunur. Kod 4. adımda değişir. Yukarıdaki "§17 aynen geçerlidir" ve "EXTENSIONS terfisinde
  Eray onayı" ifadeleri de tarihîdir: Lucy'nin kendi eklentileri test + otomatik yedekle onaysız EXTENSIONS'a geçer;
  Eray incelemesi yalnız CORE'u değiştiren kodda kalır (ADR-046 Claude kararı).

### ADR-037 — Yaşam Döngüsü v1: ilk otonom etkinlik, kendi ilgi alanları ve hafif Agenda (Kabul — uygulanmadı)
- **Bağlam:** Vizyonun kalbi olan kendi etkinlikleri (§6) sıfır. Video yaşam döngüsünün parçalarının çoğu kodda var
  (bkz. roadmap "Önerilen sıra"); eksik olan seçim + ilgi + deneyim katmanı. Lucy'nin kendine ait ilgi alanı yok (persona
  yalnız "bazı şeyleri seversin" diyor). Hedef sahne: vizyon §2 (Lucy kenarda oturup Opera'da video izler, tepki verir).
- **Eray kararları (2026-11-18; UYGULANMADI, bu ADR'nin girdisi):** (1) İlgi alanlarını Lucy kendisi geliştirir,
  değiştirir, derinleştirir, keşfeder; Eray veto eder, sürekli belirlemez. (2) İkinci monitör varsa Lucy öncelikle orada
  konumlanır; etkinlik penceresini her monitörde takip eder; pencere taşınınca algılar, oraya gider, yeniden oturur; ilk
  sürümde mevcut imkânlarla doğal takip, gelişmiş geçişler sonra; mevcut beden/pencere mimarisiyle bütünleşik. (3) Lucy
  kendi videosunu Eray boştayken ya da Eray başka bir şey izlerken başlatabilir; oyun/görüşme/dikkat gerektiren işte asla;
  Eray konuşur ya da dikkatini Lucy'ye yöneltirse duraklar, sonra devam eder. (4) Zamanla gerçek bağlılık (favoriler,
  takip edilenler) ve gerçek ilgiden doğan birlikte izleme teklifi / Eray'dan açmasını isteme — zorunlu ya da tekrar eden
  kalıp değil; ortak anılara dönüşür.
- **İlke soruları (ADR-035):** (1) Evet — Lucy ilk kez kendi seçtiği bir şeyi yaşar. (2) Az ve yalnız gerekli altyapı
  (hafif Agenda, ilgi kaydı, deneyim kaydı). (3) Gerekli: §6, §7, §8 (tekrarlayan ilgi alanları), §10. (4) Sade yol:
  mevcut otoritelerin dinleyicisi/üreticisi olarak; ikinci zamanlayıcı/otonomi sistemi yok. (5) Eray, Lucy'nin kendi
  merakından seçtiği videoyu izlediğini görür, döndüğünde ne izlediğini ve ne düşündüğünü dinler, Lucy ertesi gün
  hatırlar, ilgileri zamanla değişir.
- **Karar (öneri):**
  1. **Döngü:** ilgi → seç → yap → gözle/anla → düşün → hisset → paylaş → hatırla/öğren (+ beden). Her halkanın kanıtı
     roadmap tablosunda; **başarı = zincirin tamamı canlıda doğrulandı**.
  2. **Hafif Agenda** (`core/mind/agenda.py`): `core/mind/initiative.py`'nin üstünde; etkinlik türü başına aday üretici
     kaydı (`core/activity/registry.register_kind` deseni). Süzgeçler: Eray'ın etkinliği (`initiative.classify`:
     oyun/görüşme/odaklı iş asla), varlık (`core/presence`), rica/kısıt ("Sus artık" yalnız konuşma/paylaşmayı susturur —
     karar 7), kaçak döngü sınırı (maliyet tavanı yok — karar 4), saat. Kararlar
     Activity'ye `origin=self, goal, why` ile.
  3. **İlgi modeli (Lucy'nin kendisi):** ilk açılışta Lucy kendi kişiliğinden kendi meraklarını üretir (model katmanı +
     persona; Eray'ın hazırladığı liste değil); kayıt alanları: konu, ağırlık, **derinlik** (merak → ilgi → favori),
     kaynak, son temas, veto. Deneyimle ağırlık/derinlik güncellenir; içerikte geçen yeni konular keşif adayı olur;
     keşif ile bilinen ilgiler arasında denge. İlk öğrenme düzeyi (L0/L1; kod üretmez). Depo: mevcut bellek arayüzü
     (paralel depo yok, ADR-022); K5 benlik kanalı kurulunca oraya taşınır.
  4. **Başlatma koşulu (teknik bağımlılık):** içerik takibi sistem sesinin dökümüne dayandığı için v1 **Eray boştayken**
     başlatır. Eray başka şey izlerken sesler karışır ve Lucy'nin sesi çakışır → **v1.1**: Lucy'nin videosu sessiz, içerik
     altyazı metninden (videonun altyazı izi; olmazsa Ekran Algısı ile ekrandaki altyazı). Altyazısız videoda dürüstlük
     kuralı.
  5. **Dürüst deneyim:** her deneyim kaydı kapsama + güven düzeyi taşır; düşük güvende Lucy "izledim" demez; dökümde
     karşılığı olmayan içerik hakkında düşünce üretilmez.
  6. **Deneyim kaydı:** türden bağımsız şema (ne yaptım, neyi gözledim, ne düşündüm, ne hissettim, güven, ortak mı),
     mevcut bellek arayüzüne; Aşama 6 cephesi kurulunca oraya taşınır.
  7. **Beden ve monitörler:** Lucy'nin video penceresi ikinci monitör varsa orada açılır; Lucy oraya gider (mevcut
     `body/locomotion.py` monitörler arası yürüme) ve kenarına oturur (`sit_on_window` + hedef pencere). Oturduğu
     pencereyi her monitörde izler (`body/ledge.py` takibi); bugün büyük sıçramada (`LEDGE_MAX_JUMP`) düşüyor →
     **etkinlik penceresinde** büyük sıçrama "taşındı" sayılır: Lucy yeni konumu algılar, oraya gider, yeniden oturur.
     Bu, kilitli `_tick_sitting`'e dokunur (Açık karar 21). Gelişmiş geçiş animasyonları roadmap sıra 11.
  8. **Duygu:** `soul/affect`'e "deneyim" olayı; ifade/ton duygu otoritesinden; videoya bakış kilitli bakış dosyasına
     dokunur (Açık karar 18).
  9. **Model bağımsızlığı:** düşünme/özet/ilgi üretimi model katmanı (`core/llm_gateway.py`) üzerinden; kimlik persona'da.
- **v1.1 (roadmap sıra 4):** sessiz + altyazıyla izleme; favoriler ve dizi takibi (kaldığı yer); gerçekten yüksek merak ve
  bağlılıktan doğan birlikte izleme teklifi / Eray'dan açmasını isteme — sıklık sınırı ve reddedilme hafızasıyla (ısrar
  ve kalıp yok); Eray uygunsa ve ikinci monitör varsa Lucy kendi ekranında izler; ortak deneyimler Aşama 6'da ortak
  anılara (K4) bağlanır.
- **Alternatifler:** Video açma otomasyonu (yaşam döngüsü değil — reddedildi); ilgi alanlarını Eray'ın listesiyle sabitlemek
  (Lucy'nin kişiliği değil — reddedildi, Eray kararı); Agenda'yı `initiative` içine gömmek (refleks ile niyet karışır —
  reddedildi); önce Ekran Algısı + Tool Runtime (teknik bağımlılık yok, ilk etkinliği geciktirir — reddedildi); ayrı
  deneyim/ilgi deposu (ADR-022 — reddedildi); pencere takibi için ayrı bir sistem (mevcut `body/` mimarisiyle çakışır —
  reddedildi).
- **Sonrası:** tamamlanınca öncelik yeni altyapı değil, **deneyim değerlendirmesi** (roadmap sıra 3).
- **Bağımlılık:** canlı test 3 + G-SEC kapanışı. Açık kararlar 4, 7, 18, 21 Eray tarafından verildi (2026-11-18).
- **Uygulama dilimleri:** roadmap "Yaşam Döngüsü v1 — uygulama dilimleri" (L1–L8, bayrak `life.v1`).
- **Durum:** Kabul (Eray, 2026-11-18); **kod yok**. Uygulama: roadmap sıra 2 (v1), 4 (v1.1).

### ADR-038 — Kilitli çekirdek ve G-SEC kapsamının değerlendirmesi (Kabul)
- **Bağlam:** Eray: kilitleri ve G-SEC kapsamını topluca kaldırma/değiştirme; önce kod, test ve gerçek geliştirme
  etkisini incele; gereksiz engelleri ve ince ayarlı davranışı koruyanları ayrı değerlendir; son karar Eray'ın.
- **Kanıt (2026-11-18 ölçümü; son 8 gün commit sayısı / ilgili test dosyası sayısı):**
  - Kilit listesi (`AI_HANDOFF.md` Bölüm 5) kendi ifadesiyle "Faz 1 boyunca" ve "Faz 2'ye kadar" konmuştu; Faz 1 bitti.
    Listedeki yolların bir kısmı eskidi (`core/pet_windows.py` → `body/pet_windows.py`, `run_jarvis3d.py` yöntemleri →
    `body/`, `main.py run_voice_mode` → `mind/dialog_loop.py`).
  - `core/brain.py`: 18 commit (en sık değişen dosya), 19 test dosyası; kilit her seferinde onayla aşılıyor. Asıl
    darboğaz 1600 satır korkuluğu (şu an 1598): yeni davranışlar başka modüllere itilmek zorunda.
  - `core/brain_exec/tools/policy/util/prompt/prompts.py`: 1–5 commit; tam test koşusu + `approval_tools_test`,
    `tool_result_test`, `gsec_b_test`, `security_resilience_test` kapsıyor.
  - `core/posture/machine.py`: 3 commit, 8 test dosyası (duruş otoritesi sözleşmesi).
  - `core/mind/voice_gate.py`, `repeat_guard.py`: 2–3 commit, testli; yapaylık/tekrar davranışını koruyor.
  - `body/ledge.py` (`_tick_sitting`), `body/locomotion.py` (`_pump_moves`): 5–6 commit, 6–15 test dosyası; ince ayarlı
    kenar takibi ve monitörler arası yürüme.
  - `frontend/js/vrm/heldPhysics.js`, `springBoneTuner.js`, `springColliders.js`, `physicsStates.js`,
    `gazeController.js`, `avatar.js placeCamera`: 1–2 commit, **otomatik test yok** (yalnız canlı görsel test); ince
    ayarlı fizik/bakış/kadraj.
- **Değerlendirme (öneri):**
  | Grup | Dosyalar | Kilit ne koruyor | Gerçek etkisi | Öneri |
  |---|---|---|---|---|
  | A — İnce ayarlı, otomatik testi yok | JS fizik (`heldPhysics`, `springBoneTuner`, `springColliders`, `physicsStates`), `gazeController`, `placeCamera` | Elle ayarlanmış his (sallanma, saç, bakış, kadraj); bozulursa ancak gözle fark edilir | Nadiren değişiyor; kilit gerçek koruma | **Kilit kalsın**; dokunuş tek tek Eray onayıyla + canlı görsel kontrol (ör. Açık karar 18 bakış) |
  | B — Davranış sözleşmesi, testli | `core/posture/*`, `voice_gate`, `repeat_guard`, `body/ledge.py _tick_sitting`, `body/locomotion.py _pump_moves`, barge-in | Tek otorite, yapaylık/tekrar kuralı, kenar ve yürüme davranışı | Testler sözleşmeyi koruyor ama his canlıda görülür | **Kilit → "test + canlı kontrol" kapısı**: tam test koşusu yeşil + ilgili canlı kontrol maddesi yazılı olmadan dokunulmaz; Eray her dokunuşu handoff'tan görür |
  | C — Sık değişen, iyi testli | `core/brain.py`, `core/brain_*.py` | Beyin akışının bozulmaması | Kilit pratikte her seferinde onayla aşılıyor; asıl engel satır korkuluğu | **Kilit → tam test kapısı**; 1600 satır korkuluğu kalsın ama "aşılınca planlı ayrıştırma (TurnPipeline'a taşıma) tetikleyicisi" olsun, geçici çözüm üretme nedeni değil |
  Ek: kilit listesi yolları güncellenmeli (eski yollar) — bu bir belge düzeltmesidir, politika değişikliği değil.
- **G-SEC kapsamı:** (ADR-046 ile değişti, 2026-11-20: açılış ölçütü artık Eray'ın iki canlı doğrulaması; ADR-013
  notu) dört ölçüt kodda tamam; kalan tek şey canlı "yapma" denemesi (canlı test 3). Kapanınca G-SEC hiçbir
  şeyi bloke etmez. **Öneri: G-SEC'te değişiklik gerekmiyor** (önceki "R0/R1 otonom etkinlikler G-SEC'i beklemesin"
  önerisi geri çekildi: pratik etkisi yok ve Ek B Eray'ın değişmez ilkesi). G-SEC ileride yeniden açılırsa R0/R1 ayrımı o
  zaman değerlendirilir.
- **Karar (Eray, 2026-11-18):** öneri kabul ("ne dersen o"). Grup A için ek ilke: vizyon gerektirdiğinde dokunulur,
  çalışan sistem bozulmaz (değişiklik öncesi/sonrası canlı görsel kontrol). G-SEC'te değişiklik yok; Claude kendi
  inisiyatifindeki her adımda vizyon uygunluğunu kontrol eder.
- **Durum:** Kabul. Uygulama (yalnız belge): `AI_HANDOFF.md` Bölüm 5 grup listesi + `CLAUDE.md` "Kilitli çekirdek" özeti.

### ADR-039 — Komut şeridi, görev defteri ve sahte eylem kapısı (Kabul — uygulandı)
- **Bağlam (canlı test 3, 2026-11-18):** Silme istekleri hiç gerçekleşmedi. Üç kök neden: (1) `fast_lane` "siler
  misin"i doğru "komut" sayıyordu ama `plan_turn` yine LLM yönlendiriciye soruyordu; Groq 15 Kasım'dan beri her çağrıda
  başarısızdı (hata yutuluyordu), Gemini süreye sığmıyordu → yedek kural komutu tanımadı → sohbet şeridi, araç yok;
  (2) Lucy "masaüstü"nü eski `C:\Users\X\Desktop` sanıyordu (gerçek masaüstü OneDrive'da); (3) araçsız sohbet
  şeridinde "Dosyayı buldum, siliyorum… Silindi" uydurdu ve sonra kendi uydurmasına inandı. Ayrıca netleştirme cevabı
  sohbet sanılıp iş unutuldu; GTA6 videosunda yalnız başlığı bilip sahne uydurdu; "devamlı anlat" talimatı algılanmadı;
  kırgınlık konusunu 5 cevap art arda açtı.
- **Karar:**
  1. **Komut şeridi:** `fast_lane` "command" → LLM yönlendirici beklenmeden araç şeridi (`router.local_route`);
     yönlendirici yalnız "unknown" için. Sağlayıcı başına devre kesici (3 hata → 15 dk) + ilk hata nedeni günlükte.
  2. **Gerçek klasörler:** `tools/known_folders.py` (`SHGetKnownFolderPath`); yollar ve araç metni gerçek yerleri kullanır.
     `delete_file` geri dönüşüme taşır ve doğrular (ADR-036 R1).
  3. **Sahte eylem kapısı:** `core/mind/claims.py` — sohbet şeridinde araçsız eylem iddiası seslendirilmez, tur araç
     şeridinde yeniden yürütülür, sahte iddia geçmişe yazılmaz (ilke 11'in konuşmaya uygulanması).
  4. **Görev defteri:** `core/mind/commitments.py` — işler netleştirme bekliyor / açık / başarısız / yapıldı / vazgeçildi;
     netleştirme cevabı işin devamıdır; açık işler bilinç bloğunda.
  5. **Dürüst görme:** izlerken içerik bilgisinin kaynağı (yalnız başlık / ses dökümü) bilinç bloğunda; içerik sorusu
     görme şeridine; "devamlı anlat" → kanıtlı anlatım kipi (`start_video_commentary mode=anlatim`). YouTube'daki oyun
     videosu "oyun" sayılmaz.
  6. **Laf sokma ayarı:** kırgınlık sürer, aynı laf üst üste sokulmaz (cevap sırasına göre ipucu).
- **Sonuçlar:** "Dediğimi yapmıyor" hissinin ana kaynağı kapandı; Lucy yapmadığı işi yapmış gibi anlatmaz, sorduğu işi
  unutmaz. Yaşam Döngüsü v1'in dürüst deneyim ilkesinin ön koşulu karşılandı. Groq'un neden çöktüğü artık günlükte görünür.
- **Durum:** Kabul + uygulandı (`49844cd` D1, `97db34a` D2, `9a70b6c` D3, `6a011ea` D4, `9e5c15f` D5, `32c3d3f` D6); **canlıda doğrulanmadı**.

### ADR-040 — Çok amaçlı ajan: iki katman, yetenek kataloğu, risk sınıfları; Tool Runtime'ın ilk hali (Kabul)
> Changed by ADR-054 (2026-11-21): R-tier gating of tool calls is superseded by `red_line()` at one decision point
> (`tool_guard` / `brain_exec._redline_execute`); tool effect classes live in `core/redline/effects.py` (MCP metadata
> included, name-only classes never cached). The capability catalogue itself is unchanged.
- **Bağlam (Eray, 2026-11-18):** Lucy'nin hedefi yalnız sohbet değil; "her isteğimi yerine getirebilen bir multitool
  agent". İşlevsel denetim (kod + 15–18 Kasım logları): turların yalnız %6'sı araç şeridine gitti; araç çıktılarının
  %20'si hataydı ama "ok" kaydedildi; harici MCP bilgisayar kontrol motorunun araçları (UIA `find`/`tap`, OCR
  `read_text`, `type`, `press`, `windows`/`focus`…) **hiç** çağrılmadı — kelime eşleşmeli süzgeç (sabit 11 araç + kural +
  ilk 4) onları modele sunmuyor, açıklamaları İngilizce. Eksik temel yetenekler: kurulu herhangi bir uygulamayı açma,
  pencere yönetimi, ayarlar, sistem bilgisi, belge, sayfa okuma, kurulum, iletişim. Doğrulama döngüsü, yöntem merdiveni
  ve görev içi onay belleği yok; beceri sonuca bakılmadan kaydediliyor. Güvenlik açığı (T1): `run_powershell` onay
  denetimi satır sonuyla atlanabiliyor (`"Get-Date\n<yıkıcı komut>"`).
- **Karar:**
  1. **İki katman:** özel araçlar (sık işler; güvenilir, doğrulamalı) + **evrensel eller** (risk sınıflı kabuk, çalışma
     klasöründe geçici Python betiği, her uygulamada MCP arayüz kontrolü, tarayıcı). Yöntem merdiveni: özel araç →
     kabuk/betik/API → UIA → klavye kısayolu → görsel tıklama; aynı hedefte bir yöntem 2 kez başarısızsa sıradakine geçilir.
     "Bunun için aracım yok" son cevap değildir.
  2. **Yetenek kataloğu** (`core/tool_policy.py`): 14 alan (uygulama/pencere, arayüz, dosya, belge, web, sistem/ayar,
     kurulum, medya, iletişim, zaman, kod, bilgi, algı, bellek). Her araç turunda katalog özeti + isteğe göre önceden
     yüklenmiş alanların birleşimi + `yetenek_ac(alanlar)` meta-aracı; sabit 11 + ilk 4 düzeninin yerini alır. MCP
     araçları Türkçe ad/açıklama alır; yerel araçlar MCP'den bağımsız kaydedilir; yeni MCP sunucuları
     (`tools/mcp_manager.py`) kataloğa yeni alan olarak girer (kurulumu Eray onayıyla).
  3. **Sohbetten işe geçiş:** sohbet şeridine tek araç `ise_gec` — ADR-039 sahte eylem kapısının proaktif hali; yönlendirici
     kaçırsa da iş kaybolmaz.
  4. **Doğrulama:** durum değiştiren her araç "doğrulandı / doğrulanamadı" + kanıt döndürür (`core/tool_result.py`); denetçi
     argümanı ve kanıtı görür; sahte eylem kapısı araç şeridinde de geçerli.
  5. **Risk sınıfları (ADR-036'nın alanlara uygulanması):** R0 gözlem serbest; R1 geri alınabilir yerel iş serbest ve
     doğrulamalı; R2 geri döndürülemez/sistem işi görev başına bir kez onay; R3 dışa giden iş (T3) her gönderimde içerik
     birebir gösterilerek onay; R4 para/kimlik — satın alma açık onayla, Lucy parola/kart numarası yazmaz (T4; oturumlar
     mevcut profilden ya da Eray yazar). Reddedilen istek aynı görevde başka sözcüklerle yeniden sorulmaz; Eray yokken
     (presence away) R2/R3 bekler. Satır sonu açığı kapanır.
  6. **Görev yürütücü:** `core/tasks.py` + `run_multistep_plan` + görev defteri birleşir; uzun iş arka planda kanıtlı
     "working" etkinliğiyle yürür, Lucy bu sırada konuşabilir, bitince doğrulanmış sonucu kendi sesiyle söyler.
  7. **Öğrenme:** yalnız doğrulanmış beceri kaydedilir (argüman özeti + kanıt + uygulamaya özgü yöntem); mevcut `skills`
     tablosu (şema değişikliği öncesi yedek, ADR-029). İşe yarayan betiğin araca dönüşmesi STAGING → test → onay; canlıda
     G-SEC'e bağlı. Tek seferlik betik çalıştırmak kendini geliştirme sayılmaz; kod çalışma klasöründe kalır, CORE'a girmez.
  8. **Önce ölçüm:** `tools/computer_eval.py` + `tools/computer_eval_cases.py` — 14 alanda 69 gündelik Türkçe istek;
     başarıyı Lucy'nin sözü değil bağımsız kontrol belirler. Metrikler: doğrulanmış tamamlama oranı (genel/alan/risk),
     sahte "yaptım", R0/R1 işte onay sorusu, araç kullanan adım oranı. Eşikler: CU-1 ≥ %45 ve R0/R1'de 0 onay sorusu;
     CU-2 ≥ %60 ve sahte "yaptım" 0; CU-3 ≥ %70; CU-4 ≥ %80; CU-6 sonu ≥ %90.
- **Aşamalar:** CU-1 erişim (ölçüm + taban, katalog, `ise_gec`, `open_app`, `window_manage`, PowerShell sınıfları + satır
  sonu açığı, onay belleği, buglar) → CU-2 güvenilirlik (doğrulama, merdiven, arka plan görev) → Yaşam Döngüsü v1 →
  CU-3 sistem/bakım → CU-4 web/belgeler (Opera, ADR-014) → CU-5 kod/otomasyon (Y2 hafif) → CU-6 iletişim → CU-7
  öğrenme/genişleme. Sıra ve gerekçe: `docs/DEVELOPMENT_ROADMAP.md` "Önerilen sıra".
- **Alternatifler:** her istek türüne ayrı araç (sınırsız istek kümesi kapanmaz — reddedildi); tüm araçları her turda
  sunmak (ucuz modelde seçim isabeti düşer — reddedildi); ayrı bir "bilgisayar kullanımı platformu" (yeni katman; mevcut
  MCP motoru + yerel araçlar yeterli — reddedildi).
- **Sonuçlar:** Aşama 3 Tool Runtime ayrı bir soyutlama işi olarak beklemez; CU aşamalarında parça parça gerçekleşir
  (ToolSpec kaydı katalogla başlar). Eski sıra 1 "özgürlük dilimi" CU-1'e, Y2 hafif kod ortamı CU-5'e katıldı. Yaşam
  Döngüsü v1 CU-1/CU-2'den sonra gelir (Eray onayı: hedef multitool; v1 L2 `open_app`/`window_manage`'e dayanır) —
  ADR-035 "ilk otonom etkinlik ertelenmez" ilkesinin bilinçli ve sınırlı istisnası: CU-2'den sonra v1 başka işe ertelenmez.
- **Durum:** Kabul (Eray, 2026-11-18). CU-1a (ölçüm aracı + 69 isteklik derlem + birim testi) uygulandı. **Taban
  ölçümü (2026-11-19, 2. koşu, `logs/eval/computer_20261119_000906.json`): %66 doğrulanmış tamamlama** (43 geçti / 22
  kaldı / 2 atlandı); R0/R1 işte 32 onay sorusu; araç kullanan adım %61. Başlıca bulgular: sohbet şeridindeki model araç
  çağrısını düz metin yazıyor (`[tool: read_file]{…}`, "bu turda araç çağırmam yasak"); araçsız uydurmalar ("bir saat sonra
  kapanacak, tamam", C'de "78 GB boş" — gerçek 122); Lucy'nin sahte eylem kapısı "ekledim/yazdım/not ettim/getirdim"i
  tanımıyor; mutlak ses, tema, PDF, iletişim yok. Taban beklenenden yüksek olduğundan eşikler yeniden ayarlandı: **CU-1
  ≥ %80 ve R0/R1'de 0 onay sorusu; CU-2 ≥ %85 ve sahte "yaptım" 0**. CU-1b–g kodu canlı test 3b'yi bekler (aynı dosyalar).
- **ADR-046 ile değişti (2026-11-20):** risk sınıfları (karar 5, R0–R4) 4. adımda üç kırmızı çizgiye iner; Eray'ın
  isteği güvenlik onayı gerektirmez, R3 onayı yalnız Eray adına dışa giden işlerde kalır. O güne kadar kod bugünkü
  haliyle çalışır. Karar 7'deki "betiğin araca dönüşmesi STAGING → test → onay" de değişti: Lucy'nin kendi aracı
  test + otomatik yedekle onaysız EXTENSIONS'a geçer; CORE'u değiştiren kod Eray'ın incelemesini bekler.

### ADR-041 — Görev Motoru: tek istekten çok adımlı işi planlayıp kanıtla bitirme (Kabul — S1–S4 kapalı bayrakla)
> Changed by ADR-054 (2026-11-21): every task-engine step passes the red-line gate (`_tek_kapi`); the box carries provenance
> and Eray's refusal note; with `ozerklik.enabled` (default OFF) Lucy's own desired jobs run through the engine while Eray is
> away (K16/K17/K18), and the result goes into the return report. `task_engine.enabled` is unchanged.
- **Bağlam (Eray, 2026-11-19):** "Her istediğimi yapsın" yalnız tek adımlık komut değil: "basit bir satranç oyunu yap"
  gibi tek bir görevden Lucy yöntemleri düşünmeli, en mantıklısını seçmeli (ör. Python + pygame, VS Code), açıp yazmalı,
  çalıştırıp düzeltmeli, bitirmeli ve bu sırada Eray'la iletişimi kopmamalı; yeteneği yoksa kazanma yolunu bulmalı;
  ileride yeni yetenek eklemek her şeyi baştan yazmayı gerektirmemeli. Denetim: gerçek görev motoru yok —
  `core/task_planner.py` araç/ortam bilmeden 2–5 adım çıkarıyor, başarıyı modelin cümlesinden tahmin ediyor, ilk hatada
  duruyor, her onayı reddediyor (`.py` yazmak hep başarısız); arka plan görevleri ilerleme söyleyemiyor, ek talimat
  alamıyor, görev defterine yazılmıyor, RAM'de; çıkış kodu ≠ 0 "başarılı" sayılıyor; göreli yollar Jarvis deposuna
  çözülüyor (CORE kuralı kodda yok, T1).
- **Karar:** ADR-019 Task Runner'ın ilk hali, yeni paket `core/task_engine/` (bayrak `task_engine.enabled`, varsayılan
  kapalı). Akış: anla (varsayımı söyle, yalnız sonucu belirgin değiştirecekse sor) → yöntem seçenekleri + seçim + neden →
  doğrulanabilir başarı ölçütleri → adım adım uygula (adım başına kendi araç döngüsü, önceki adımların özeti) → her adım
  ve sonda **yalnız doğrulayıcı kanıtıyla** başarı (`verify.py`: dosya var, içerik, derleme, çıkış kodu, süreç yaşıyor,
  pencere başlığı) → takılınca 2. deneme, sonra yöntem değiştirerek yeniden plan (en fazla 2) → kanıtla bildir → yalnız
  doğrulanmış bitişte tarif (beceri) olarak öğren (ADR-023 L1). Görev `data/missions/<id>.json` (şema sürümlü; veritabanı
  şeması değişmez, ADR-022 açık kalır). Çalışma klasörü `Belgeler\LucyProjeleri\<ad>-<tarih>`: içinde yazma/düzenleme
  R1 serbest; kodu çalıştırma G-SEC kapanana kadar **görev başına bir kez onay** (G-SEC ölçüt (b) korunur), taramada
  isabet ya da görevde web içeriği okunmuşsa R2; `pip install` R2. Çalıştırma aracı süreç ağacını öldürür, çıktıyı
  `TAMAM (çıkış 0)` / `BAŞARISIZ (çıkış N)` ile başlatır. CORE koruması: `write_file/edit_file/delete_file` Jarvis kod
  klasörlerine yazmaz. Konuşma: kilometre taşları (yöntem seçildi, ilk görünür sonuç, aşılamayan sorun, girdi gereksinimi,
  kanıtlı bitiş/dürüst başarısızlık) arka plan bildirimi olarak tek ses kanalından (`_drain_bg_events`), en az 60 sn aralık,
  Eray yokken bekler; "ne durumda?" görevin ilerleme satırından; görev sürerken "dur/duraklat/devam/şunu da ekle" kontrolü;
  netleştirme sorusu onay kuyruğunun genelleşmesiyle. Bütünlük: "working" etkinliği görev bitene kadar (kanıtlı),
  duygu motoruna "work" olayı (başarı/sıkışma/övgü), görev defteri, tek "[Görev Özeti]". Genişletilebilirlik:
  `core/tool_registry.py` (ToolSpec — ADR-040 kataloğunun ilk parçası) + doğrulayıcı kaydı + tarifler; yeni iş türü =
  araç kaydı + doğrulayıcı + tarif, motor değişmez. Yetenek eksikse: paket kurulumu (R2) → çalışma klasöründe betik →
  kalıcı araç için STAGING adayı (`data/missions/gaps.jsonl`; canlısı G-SEC/ADR-024).
- **Alternatifler:** `run_background_task`'ı adım başına kullanmak (araçları ilk 4'e süzer, `max_tokens` yok, her çağrı
  sohbete özet yazar, denetçi yolu konsol onayına düşer — reddedildi; S9'da tersine o motora devredilir); yeni bus konusu
  TASK_PROGRESS (mevcut bildirim kuyruğu + `activity.touch` yeterli — reddedildi); görev için veritabanı şeması (ADR-022
  açık — reddedildi).
- **Sonuçlar:** CU-2'nin "uzun iş arka planda" maddesinin genişletilmiş hali; CU-5'in asgari çalışma klasörü ve sıra 13
  Task Runner'ın ilk hali öne çekildi. `brain.py`'ye satır eklenmez (S9'da ~80 satır azalır). Dilimler: S1–S4 yalnız yeni
  dosyalar + kapalı bayrak (CU-1a emsaliyle canlı test 3b beklenmeden; Eray onayı 2026-11-19); S5 kancalar + CORE
  koruması, S6 konuşma/kontrol, S7 duygu/etkinlik/öğrenme, S8 `tools/mission_eval.py` (M1 "basit bir satranç oyunu yap":
  .py dosyaları derleniyor, sahte ekranla 5 sn Traceback'siz, VS Code penceresi, R1 onay 0), S9 `run_background_task`
  devri — S5'ten itibaren canlı test 3b + CU-1'in PowerShell/onay belleği kısmı beklenir. Planlayıcı rolü
  `mission_planner` = `deepseek-v4-pro` (maliyet sorun değil, karar 4).
- **Durum:** Kabul (Eray, 2026-11-19). **S1–S4 uygulandı** (`bf3591b`, `2df3113`, `65d7006`, `004ce83`; birim testli, sahte modelle uçtan uca) — kapalı bayrak, canlı yola bağlı değil, gerçek modelle denenmedi. S5+ canlı test 3b ve CU-1'in PowerShell/onay belleği kısmını bekler.
- **ADR-046 ile değişti (2026-11-20):** görev motorunun sabit sınırları (`MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2`,
  `MAX_STEPS=10`, `MAX_AGENT_ROUNDS=36`, `MAX_TOOL_CALLS=55`; yukarıdaki "en fazla 2 yeniden plan" dahil) hedef
  değildir. 5. adımda yalnız kısır döngü sigortasına (aynı başarısız çağrının tekrarı) iner; görev motoru sonuca
  ulaşana kadar derinleşir (vizyon §5A). Çalışma klasöründe kod çalıştırma onayı 4. adımda 2. kırmızı çizgiye göre
  yeniden yazılır. `mission_planner` rolü 2. adımda vizyon §19 rol tablosuna taşınır.

### ADR-042 — Birlikte izleme: saat değil fark etme; Ekran Durumu otoritesi; performans önce, akıllı maliyet (Kabul — Dilim 0 uygulandı)
- **Bağlam (Eray, 2026-11-19; 17:23–17:37 logu):** Lucy video izlerken her 42 sn'de bir konuşuyordu; Eray yokken 11 kez
  "hâlâ video yok" dedi; "anlatmanı istemiyorum" anlatımı durdurmadı; video açıldıktan sonra "hâlâ ana sayfadasın" dedi.
  Kök nedenler: anlatım SQLite'ta kalıcı 42 sn'lik zamanlayıcı işiydi (her açılışta sürüyordu); bildirim yolu varlık
  kapısından geçmiyordu; durdurma kalıbı 10 kelimeyle sınırlıydı; ekranın tek, zaman damgalı otoritesi yok; doğal tepki yolu
  (Omni → `watch_react`) sohbet sırasında ×0.3 sönümle fiilen kapalıydı. Ayrıntı ve tam plan:
  `docs/PLAN_BIRLIKTE_IZLEME_2026-11-19.md`.
- **Karar:** (1) Lucy saatle değil **fark ettiğinde** konuşur: olay güdümlü "Birlikte İzleme Arkadaşı" (istek modeli: fark
  edilen anların ağırlığı birikir/söner; hava payı, Eray'ın tepkisi ve rica ritmi belirler; sabit boşluk ve sırayla dönen tavır
  listesi yok). (2) **Ekran Durumu otoritesi** (`perception/screen_state.py`, ADR-034'ün ilk canlı dilimi): tek yazar Omni;
  sayfa/başlık/oynatma olayları; "bilinmiyor ≠ yok"; tazelik bekçisi (söz dayandığı ekran sürümü değiştiyse söylenmez).
  (3) Anlatım kipi oturum ömürlüdür, kalıcı zamanlayıcıya yazılmaz. (4) **Performans kısılmaz** (Eray): maliyet yalnız israfı
  keserek düşer (P1–P11); tek sınır kaçak döngü sigortası (karar 4). (5) Model bağımsızlığı M1–M6 (vizyon §19), Jarvis → Lucy
  adı R0–R5 (klasör dahil; bellek yeniden yazılmaz, kimlik bilgisi eklenir); SMTC (`winsdk`) kurulur.
- **Alternatifler:** Aralığı uzatmak/rastgeleleştirmek (hâlâ saat; reddedildi); anlatımı modele bırakmak (3b'de araç
  çağrılmadı; reddedildi); her karede görme modeli (israf; yerine değişim kapılı + kırpılmış + iki kademeli görme); maliyet
  için kalite kısmak (Eray reddetti).
- **Dilim 0 (uygulandı 2026-11-19, birim testli, canlıda DOĞRULANMADI):** açılışta kalıntı anlatım işinin ve
  temizlikten önce tetiklenmiş yorum görevinin iptali, açılıştan önce başlamış yorumun söylenmemesi
  (`narration.clear_leftovers`); uzun cümlede de durdurma + kısa istekte hızlı cevap, uzun istekte tur modele gider;
  "anlatmam" sözü kipi gerçekten kapatır (`narration.honor_reply`, `brain._after_lucy_reply`); bildirim kapısı (Eray yokken
  hiçbir şey seslendirilmez, iş sonuçları dönüşe saklanır, izleme yorumu atılır; >15 sn ya da Eray'ın son sözünden eski yorum
  söylenmez); görünür ad Lucy (pencere/konsol başlığı, `LUCY >`, kimlik bilgisi; kendi pencere kuralı tek kaynak
  `tools/window_state.OWN_TITLE_RE`); görme çağrıları ölçülüyor (`tools/vision._metered_post`); kaçak döngü sigortası
  (`llm_gateway.fuse_check`, `llm.runaway_per_min`=90). Test: `tests/watch_dilim0_test.py`.
- **Durum:** Kabul (Eray, 2026-11-19).
- **Dilim 1 = Anlayan Lucy A4 uygulandı (2026-11-20): Ekran Durumu otoritesi** (`docs/PLAN_ANLAYAN_LUCY_2026-11-19.md`
  §6F).
  - **Otorite:** `perception/screen_state.py`; tek yazar Omni tick'i.
    - Kanallar: ön plan, iki monitör, ses düzeyi, Windows medya oturumu (`winsdk` kuruldu; Opera GX oturumu
      okunuyor).
    - Başlıktan sayfa türü okunur.
    - Medya durumu `oynuyor` / `duraklatildi` / `bilinmiyor` / `gorunmuyor` + kanıt; "bilinmiyor" asla "yok" sayılmaz.
    - Sürüm/sayfa sürümü tutulur; `screen.state` olayı yayınlanır.
  - **Okuyucular:**
    - Ekran satırı bağlama ayrı bölüm olarak girer ve kırpılmaz.
    - Bilinç bloğundaki ham "Ortam" kopyası kalktı.
    - `tools/video._media_line` ve `watch_context` bu otoriteden okur (PowerShell medya sorgusu ve 45 sn önbellek
      kalktı).
    - Medya kanıtı iki monitör + SMTC'den gelir.
  - **Tazelik bekçisi:** `voice_gate.say(screen_version=…)`; izleme tepkileri bakılan anın sürümünü taşır.
  - **Değişimde net görme:** `perception/screen_vision.py`.
    - Medya sayfası değişince ya da oynarken sahne değişince (≤12 sn) medya penceresinin kendisine bakılır (iki
      monitör, ≤1280 px, ≤160 token).
    - Bakarken sayfa değiştiyse sonuç yazılmaz.
    - Eray yokken ve hassas pencerede bakılmaz.
  - **Duyma:** izlerken parça 6 sn + 0,8 sn örtüşme. Silero VAD konuşma olmayan parçayı STT'ye göndermez. Medya
    oynamaya başlayınca döküm kendiliğinden başlar.
  - **Ölçüm:**
    - Sayfa/başlık/medya bilgisi ≤1 sn (Omni tick'i).
    - Ayrıntılı görsel bakış gerçek pencerede ~6 sn (1280 px, 160 token; hedef 1–2 sn idi → A6 model ölçümünde
      hızlandırılacak).
  - **Test ve doğrulama:**
    - `tests/screen_state_test.py` (54 kontrol); tam test 78 PASS; lint geçti.
    - Gerçek masaüstünde iki monitör + SMTC + pencere bakışı denendi.
    - **Canlı birlikte izlemede denenmedi.**

### ADR-043 — Anlama ilkesi: Lucy Eray'ın sözünü anlayarak karar verir, anahtar kelimeyle değil (İLKE Kabul — tasarım onay bekliyor)
- **Bağlam (canlı test, 2026-11-19 20:38–20:43):** onay ayrıştırıcısı (`mind/approval.parse`, 18 kalıp) "Ne için lazım
  onay?" sorusunu ONAY saydı → fare tıklama komutu gerçekten çalıştı (`logs/agents.jsonl` status ok); "onay vermiyorum"
  da onay çıkıyor. `soul/self_control.interpret` "Bu kod yazıyorum"u ve "yorum yapma demedim"i "ekran yorumu kapat"
  komutu saydı (3 kez, hazır cümleyle). Dilim 0'ın anlatım durdurma kalıpları da aynı yaklaşımdı. Ölçüm: Eray'ın sözüne
  kelime eşleşmesiyle karar veren ≥12 modül, 70+ kalıp (approval, self_control, narration, fast_lane, command/intent
  patterns, addressee, veto_gate, retention, media, router yedeği…). G-SEC ölçüt (a) bu yüzden kapanmış SAYILAMAZ.
- **İlke (Eray: "en önemli yapı taşlarımızdan biri"):** Lucy duyar, bağlamıyla anlar, ne yapacağına kendisi karar verir.
  Kararlar (onay, durdurma, kural, niyet, hitap) model katmanında anlamaya dayanır; regex yalnız biçim işlerinde kalır.
  Anlaşılamayan sözde iş yapılmaz, Lucy sorar (güvenlik: anlamadan eylem yok).
- **Karar (öneri; tasarım `docs/PLAN_ANLAYAN_LUCY_2026-11-19.md`):** Duy → Anla → Karar ver → Yap → Doğrula → Öğren.
  `core/understanding/` her sözü bağlam paketiyle (bekleyen sorular, açık kipler, son konuşma, Ekran Durumu, Lucy'nin
  açtıkları, tarih) tek hızlı yapısal çağrıda sürümlü `Anlam` şemasına çevirir; kararı Lucy verir. Bekleyen Sorular
  otoritesi (`core/mind/pending.py`) onayı konuşmaya çevirir. Risk araca değil eyleme göre (R1 sekme/tıklama/tuş onaysız).
  12 kelime kapısı A1–A3'te Anlama'ya taşınır; regex yalnız biçim işinde kalır; model yoksa eylem yok.
- **Ek ilke (Eray, 2026-11-19):** yapay zekânın bütün imkânları kullanılır; hiçbir şey evet/hayır gibi dar kalıplara
  indirgenmez. Anlam zengin metindir; işin yapılması etiketle değil kanıtla olur (Eray'ın sözünden alıntı) ve **bağımsız
  onay denetçisi** de onaylamalıdır (vizyon §15). Ölçümde gerçek model bir koşuda "dur"u izin saymıştı → temperature 0 +
  denetçi eklendi.
- **Durum:** İlke kabul; tasarım Eray onaylı ("başlayabilirsin", 2026-11-19). **A1 uygulandı (2026-11-19 gece):**
  - Bileşenler: `core/understanding/`, `core/mind/pending.py`, `mind/approval.converse` (kelime ayrıştırıcısı
    kaldırıldı), `soul/self_control.apply_change` (kalıplar ve hazır cümleler kaldırıldı), Dilim 0 anlatım kalıpları ve
    `honor_reply` kaldırıldı.
  - Ana sesli yolda Anlama beyin turuyla paralel çalışır.
  - Gerçek model ölçümü (`tools/understand_eval.py --live`, 53 vaka): iki ardışık koşuda doğruluk 1,00; yanlış izin 0;
    yanlış değişiklik 0; anlama p50 ~1,7 sn.
  - Tam test 72/72 (+1 SKIP); lint geçti (mypy 12 hedef).
  - **Canlı sesli kullanımda doğrulanmadı.** G-SEC (a) canlı denemeyle kapanır.
  - Sırada: A1b (model ölçümü, Anthropic anahtarı gerekir), A2, A3.
- **A2 uygulandı (2026-11-19 gece):**
  - `tools/youtube_find.py`: adaylar + üst bilgi, seçmez. Gerçek ağda: Elraenn'in kendi kanalındaki bugünkü
    "GTA VI BÖLÜM 2/3" ile başka kanaldaki eski fragman klibi ayrı görünüyor.
  - `tools/browser_tabs.py`: Lucy'nin sekmeleri; aynı sekmede açma; onaysız ve doğrulanmış kapatma. Kısayol yalnız
    Lucy'nin aktif sekmesine gider, başka pencereye tuş gitmez.
  - İki araç `ALWAYS` ve `AUTONOMOUS_TOOLS`'ta; "kapat" kuralı sekmeyi uygulamadan ayırıyor.
  - "Son video" ön çalıştırması artık ilk sonucu körlemesine açmıyor, yalnız aday arıyor.
  - Birim testli; gerçek Opera'da kısayol akışı **canlıda denenmedi**.
- **A3a uygulandı (2026-11-19 gece): sesli sözün kararı Anlama'dan.**
  - Sesli yoldan kaldırılan kelime kapıları: programı kapatma ve uyku alt dizeleri, "dur/sus" kalıbı, "tamam"
    yutucu, hitap kalıbı, beden komutu kalıbı, veto + hızlı şerit, hızlı refleks. Görev sürerken de
    `PAUSE_RE`/`RESUME_RE`/`STOP_RE`/`is_ack`/`is_command` kaldırıldı.
  - Şema v2:
    - `cevap_gerekir` alanı,
    - `hizli_eylem` (medya, ses, güvenli listeden uygulama, `core/lucy_presence` beden hareketleri),
    - yeni durum türleri: `uyu`, `programi_kapat`, `durdur`, `beklet`, `devam_et`.
  - `core/understanding/turn.py`: `decide_turn`, `decide_interruption`, `run_quick` (sonuç doğrulanır).
  - Programı kapatma için güven ≥ 0,85 gerekir; altındaysa Lucy cevap verir.
  - `run_voice_mode` (B grubu):
    - Anlama turla paralel çalışır.
    - Sohbet şeridinde ilk cümleden önce en fazla 3 sn, araçlı şeritte araçtan önce en fazla 4 sn karar beklenir.
    - "Cevap verme" kararında tur sessizce iptal edilir.
  - Kalanlar:
    - Ses kesme akustik refleksi aynen kalır.
    - Yazılı mod klavye komutları açık bir arayüzdür, kalır.
    - Dolgu süzgeci ve STT güven teyidi sinyaldir, kalır.
    - Modül dosyaları (`fast_lane`, `veto_gate`, `fast_reflex`, `addressee`) kalır; araç seçimindeki kullanımları A3b'de
      ele alınır.
  - Gerçek model ölçümü (73 vaka; 20'si karar vakası):
    - Son koşuda doğruluk 1,00.
    - Yanlış izin, yanlış değişiklik ve tehlikeli karar (yanlış kapanma ya da yanlış hızlı iş) 0.
    - p50 1,61 sn.
    - Önceki koşularda kaçanlar: "tamam" (görev sürerken), "bir saniye bekle", "dans etmeyi severim". Kural
      eklenmedi; istem alan tanımlarıyla netleştirildi.
  - Tam test 75 PASS / 0 FAIL / 1 SKIP; lint geçti.
  - **Canlı sesli kullanımda denenmedi** (canlı test 4'te; kontrol maddeleri `AI_HANDOFF.md`'de).
- **A3b uygulandı (2026-11-19 gece): şerit ve araç seçimi Anlama'dan.**
  - Eray'ın sözü için kullanılmayanlar: router (Groq/Gemini JSON + kalıp yedeği), `fast_lane` fiil kalıbı,
    `tool_policy` kelime kuralları, yazılı moddaki veto kelime kapısı. Tur başına bir model çağrısı (router) azaldı.
  - Şema v3: `Hedef.yetenek` (yetenek ailesi; katalog bir arayüzdür, bilinmeyen ad kabul edilmez) ve `Hedef.guncel`.
  - `core/understanding/capabilities.py`: yetenek kataloğu.
    - Her ailenin tanımı, şeridi, araçları ve ipucu vardır.
    - Çekirdek araç kümesinin tek kaynağıdır.
    - `plan_for(anlam)` şerit, araçlar, ipucu ve ön çalıştırmayı çıkarır.
    - Söz Lucy'ye değilse araç yoktur.
  - `core/turn/lane.py`: spekülatif sohbet kapısı (`LaneGate`).
    - Anlam henüz yoksa tur sohbette akar; sohbet turunda ek gecikme yoktur.
    - Anlam araç derse hiçbir cümle söylenmeden aynı tur araç şeridine geçer; denetim (observer/critic) de açılır.
  - Şeridin tek otoritesi `TurnPlan`'dır; ses döngüsü onu `on_lane` ile öğrenir.
    - Tur cevap gerektirmiyorsa (başkasına söylendi, geri bildirim, hızlı iş) hiçbir araç çalışmaz.
    - A3a'nın araçtan önceki kapısı buraya taşındı.
  - Telefon/klavye sözleri de anlam kutusuyla gelir: şerit anlamdan, hitap kararı uygulanmaz.
  - Ölçüm araçları (`tools/eval.py`, `tools/computer_eval.py`) da anlamla çalışır (`understanding.resolved_box`).
  - Yan düzeltmeler:
    - "Onu bırak, YouTube'u aç" (durdur + yeni hedef) artık yeni istek; eskiden yeni istek kayboluyordu.
    - Hızlı işi tekrarlayan hedef tam tur açmaz.
  - Gerçek model ölçümü (94 vaka; 21'i şerit):
    - Son koşuda doğruluk 1,00.
    - Yanlış izin, yanlış değişiklik, tehlikeli karar ve yanlış şerit 0.
    - p50 1,52 sn.
  - Tam test 76 PASS / 0 FAIL / 1 SKIP; lint geçti; `core/brain.py` 1589 satır.
  - Kalan kelime yolları (bilerek):
    - Lucy'nin kendi metinleri: arka plan görevi, düzeltme turu.
    - `commitments.is_followup` / `_CANCEL_RE`.
    - `_REPEAT_RE`.
    - STT teyidinin evet/hayır listeleri.
    - Ruh hâli tetik kalıpları.
    - "Her şeyi unut".
    - Araçsız eylem iddiası kapısı (güvenlik tabanı).
    - Bunların sırası A3c ve plan §3'tedir.
  - **Canlı sesli kullanımda denenmedi.**
- **A3c uygulandı (2026-11-19/20 gece): kalan kelime yolları Anlama'ya taşındı** (plan §6E). Şema v4.
  - "Ne dedin" → hızlı iş `tekrarla`; ses döngüsü son cevabı aynen söyler. Beyindeki `_REPEAT_RE` kalktı.
  - Duyma teyidi kalktı: komut kalıbı, evet/hayır listeleri ve hazır "Şunu mu dedin" cümlesi.
    - Yerine STT güveni anlamaya sinyal olarak gidiyor ve yeni karar `netlestir` geldi.
    - Koşul: söz bir iş istiyor, anlama emin değil (güven < 0,7) ve sorulacak şey var.
    - O zaman iş yapılmaz, Lucy kendi sözüyle sorar ve soru Bekleyen Sorular'a açılır. Bu, "anlaşılamayan sözde
      iş yapılmaz; Lucy sorar" kuralının uygulamasıdır.
  - Vazgeçme ve netleştirme cevabı:
    - Kalktı: `commitments._CANCEL_RE`, `note_user`, `is_followup`.
    - `vazgec` değişikliği son açık işi kapatır; görev sürerken durdurur.
    - Lucy'nin netleştirme sorusu Bekleyen Sorular'a açılır. Anlam o soruyu cevaplıyorsa tur işin devamıdır
      (`commitments.followup_for`, `core/turn/lane.turn_plan`); spekülatif turda da çalışır.
  - Duygu tetikleri:
    - Canlı yolda tetiği `Anlam.tutum` verir: hakaret, küçümseme, sevgi, özür (samimiyet), teşekkür, şaka, ayrılma,
      yorgunluk.
    - Tek kapı `soul/affect.appraise(meta={"tutum": …})`; sayısal motor aynen kalır.
    - Anlam kutusu olmayan eski çağıranlar kelime yolunu kullanır; canlı yolda kullanılmaz.
    - Bilinen bedel: duygu anlam gelince (~1,6 sn) işlenir, o turun ilk istemindeki duygu bloğu bir tur eski
      kalabilir.
  - "Her şeyi unut":
    - Kalktı: kelimeyle tetik, kelimeyle onay ve hazır cümleler (`retention.handle_command`, `self_control.apply`,
      `_handle_forget`).
    - Yerine `forget_all_memory` aracı (aile `unutma`). R4: her zaman konuşmalı onay (kanıt + denetçi); doğrulanmış
      sayıyla döner.
  - Gerçek model ölçümü (109 vaka):
    - Doğruluk 1,00.
    - Yanlış izin, değişiklik, tehlikeli karar, yanlış şerit ve yanlış kırgınlık 0.
    - p50 1,61 sn.
  - Tam test 77 PASS / 0 FAIL / 1 SKIP; lint geçti; `core/brain.py` 1570 satır.
  - **Canlı sesli kullanımda denenmedi.**
- **Not (2026-11-20, hata döngüsü → ADR-049):** yukarıdaki "`vazgec` son açık işi kapatır" kuralı daraltıldı:
  vazgeçme artık yalnız kimlikle (şema v7 `vazgec.is_id`, bağlamda `acik_isler`); süren görev defterde birinci sınıf
  kalemdir; belirsiz bırakmada iş kapanmaz, tek "hangi iş?" sorusu açılır. Kimliksiz "son açık iş" yalnız boşta ve
  belirsizlik yokken kalır. Şema v6 `BekleyenCevap.ilgili` zorunlu bool ("ilgisiz" dize nöbetçisi kalktı). Yazılı
  moddaki son kelime kapısı `mind/command_patterns.py` silindi.

### ADR-044 — Canlılık ilkesi: davranış saat, kota ya da sayaçla yönetilmez; Eray'ın ricası Lucy'nin kabul ettiği bir sözdür (Kabul — Eray, 2026-11-20)
- **Bağlam:**
  - Eray: "lucynin özelliklerini sabit bir değere sayıya veya süreye bağlamayacağız kendisi konuşmak istediğinde
    kendisi istediği zaman gerçekleşsin … ben lucyden isteyince kendisi yapabilmeli". Plan üzerine: "kalıcı huylar
    biraz çok robotik geliyo".
  - Kod taraması (2026-11-20): 226 sabit değer; 165'i davranışı yönetiyor. Örnekler:
    - izleme yorumunda 25 sn en az ara + 10 dk'da 6 / saatte 90 kota + sırayla dönen 8 tavır,
    - sohbet kilitleri 30/25/20/15/10/8 sn,
    - iç ses 45 sn / saatte 12,
    - küslük tur sayısıyla,
    - kıskançlıkta hazır cümleler,
    - "maks 9 kelime".
  - Sonuç: Lucy Eray izlerken ya da odaklı çalışırken iç sesle hiç konuşamıyordu.
  - Eray'ın isteğiyle yalnız "az" yönü vardı.
- **Karar:**
  1. Lucy'nin kendiliğinden davranışları (konuşma, yorum, bakma, gezinme, oturma, jest, küslük, kıskançlık, anlatım)
     saat, aralık, kota ya da sayaçla yönetilmez. İç durumdan doğar: biriken ve sönen istekler, duygu, dikkat,
     karakter, Eray'la ilişki, Eray'ın hâli ve tepkileri.
     - Ateşleme olasılıklıdır.
     - Ne söyleyeceğine, ne uzunlukta söyleyeceğine ya da susacağına Lucy karar verir.
     - Tek kesin kural konuşma görgüsüdür: Eray konuşurken söz başlamaz.
  2. Huy ayarı yoktur; karakter sabittir (persona). Değişen şey ilişkidir:
     - Eray'ın ricaları: Lucy'nin kabul ettiği, ne zamana kadar geçerli olduğu sözden anlaşılan sözler.
     - İzlenimler: Lucy'nin Eray'ın tepkilerinden kendi değerlendirmesiyle, kanıtla edindiği bilgiler.
     - Hepsi düz cümledir, bilinç bağlamına girer ve istek motorunu etkiler. Hiçbir yerde "konuşkanlık %70" yoktur.
  3. Kalan sayılar yalnız üç türdür:
     - mühendislik,
     - güvenlik (kaçak döngü sigortası, gizlilik, geri alınamaz işler),
     - iç dünyanın doğal akışı (birikme/sönme). Bu üçüncüsü kural değildir, değişkendir, kullanıcıya düğme olarak
       sunulmaz.
  4. Ölçüm hedeflerinden davranış tavanı olanlar kalkar: "izleme dakikası başına ≤1,5 model çağrısı", "dakikada ≤6
     söz". Yerine gözlem gelir: boşa giden çağrı oranı, aralıkların düzensizliği, ricaların etkisi.
- **Alternatifler:**
  - Aralıkları rastgeleleştirmek: hâlâ saat; reddedildi (ADR-042 ile aynı gerekçe).
  - Sayısal kişilik özellikleri ("mizaç" düğmeleri): Eray "robotik" buldu; reddedildi.
- **Sonuçlar:**
  - Plan `~/.claude/plans/harmonic-plotting-naur.md` dilimleri:
    - C0 belgeler,
    - C1 ricalar + izlenimler,
    - C2 istek motoru + konuşma zemini (A5 çekirdeği),
    - C3 duygu,
    - C4 merak,
    - C5 beden,
    - C6 tanıma.
  - ADR-037'nin "ikinci zamanlayıcı/otonomi sistemi yok" kuralı korunur: istek motoru `core/mind/initiative.py`'nin
    genişlemesidir.
  - G-SEC (ADR-013) değişmez:
    - Eray'a tepki ve kendiliğinden söz refleks inisiyatiftir.
    - Lucy'nin kendi seçtiği etkinlik G-SEC'e bağlıdır.
    - Eray açıkça isterse kullanıcı başlatmış sayılır.
- **Durum:** Kabul (Eray planı onayladı, 2026-11-20). Vizyon §8A + Ek C.
- **C0 uygulandı:**
  - Vizyon §8A + Ek C.
  - `CLAUDE.md` satırı.
  - Karakter planının sabit sayıları.
  - Ölçüm hedeflerinden davranış tavanları kalktı.
  - Bellek kaydı.
- **C1 uygulandı (2026-11-20):** ricalar + izlenimler.
  - **Otorite:** `core/mind/rapport.py`, tek yazar.
    - Rica, durumu bitince biter: başka içerik/iş, gün dönümü, "konuşabilirsin", "eski haline dön". Sönme sabiti yok.
    - Lucy'yle konuşmak ya da uzaklaşmak durum değişikliği sayılmaz.
  - **Anlama şema v5:** `rica` türü + `davranis` / `yon` / `gecerlilik`; sessizlik de `gecerlilik` taşır.
  - **Birleşme:** `initiative.restrain/release` ricaya iner. "Konuşabilirsin" artık sıkılmayı düşürmüyor (eski hata).
  - **Göç:** eski `lucy_state.restraint` eski kuralıyla son kez değerlendirilip taşınır; dünden kalan sessizlik canlanmaz.
  - **Bilinç:** "Eray'a verdiğin sözler / Eray hakkında izlenimlerin" satırı; düz cümle, sayı yok.
  - **Test:** testler `JARVIS_RAPPORT_FILE` ile yalıtıldı.
  - **Ölçüm:** 121 vaka, doğruluk 0,975; yanlış izin/değişiklik/kırgınlık 0.
  - **Doğrulama:** `tests/rapport_test.py` (35 kontrol); tam test 79 PASS; canlıda denenmedi.
- **C2 uygulandı (2026-11-20, 3. adımla birleşik):** dürtü motoru + konuşma zemini + irade; ayrıntı ADR-048.
  `canlilik.v1` varsayılan açık; birim testli, canlıda denenmedi.
- **C3 uygulandı (2026-11-21):** duygu; ayrıntı ADR-050. Küslük tur saymaz, kırgınlıktan doğar ve kendiliğinden
  söner; öfkeyle ret Lucy'nin kararı, "1 kerelik hak" sayacı yok; ilgisizlik sayaç ve kelime listesiyle okunmaz;
  ukde burukluk olur; tavır yüzde ve seste. Yeni sayılar yalnız `ic_dunya` (iç dünyanın akışı). Birim testli, canlıda
  denenmedi.

### ADR-046 — Nihai anayasa: irade, evrensel yetenek, onaysız istek + üç kırmızı çizgi, varlığa göre özerklik, Claude beyni (Kabul — Eray, 2026-11-20)
- **Bağlam:**
  - Eray (2026-11-20): "LUCY — NİHAİ VİZYON, PSİKOLOJİ VE EVRENSEL OTONOM MİMARİ ANAYASASI" direktifi. Direktif
    kendini projenin değişmez nihai vizyonu olarak tanımlar; hiçbir maddesi daraltılmaz ya da yumuşatılmaz.
    Birebir metin: `docs/LUCY_VISION.md` Ek D. Çelişki olursa Ek D geçerlidir.
  - Belgeler birbiriyle çelişiyordu:
    - eski vizyon §17 dış mesaja ve satın almaya açık onay istiyordu, Eray'ın kendi isteğini ayırmıyordu;
    - G-SEC'in açılışı canlı "yapma" denemesine bağlıydı (ADR-013);
    - görev motorunun sabit sınırları hedef gibi yazılıydı (ADR-041);
    - ana model DeepSeek'ti.
  - Tasarım: `docs/superpowers/specs/2026-11-20-anayasa-belgeleri-design.md`. Bu ADR altı adımlık dönüşümün 1.
    adımıdır (belgeler); kod değişmez.
- **Karar — sekiz ilke** (vizyondaki yeri parantezde):
  1. **Kimlik ve sıfır yapaylık:** Lucy canlı bir dijital yol arkadaşıdır. Ezber replik, "yapay zekâyım" sızıntısı,
     her cümleyi soruyla bitirme, geçmişe ham `[anim/ifade]` etiketi yazma ve sesli cevabın sessizce yutulması
     yasaktır (§1–§3).
  2. **İrade:** Her isteğin bir şiddeti vardır. Ret bir müzakere durumu doğurur; Lucy iç durumuna göre yağ
     çekme/pazarlık, tartışma, diretme ya da gönülsüz geçiştirmeden birini seçer. Sayaç yazılmaz; gerçek acil
     durumda ve kritik sınırda oyunbaz inat yoktur (§8B).
  3. **Evrensel yetenek, tekil özellik yasağı:** Dar senaryo için bot ya da kural yazılmaz. Duyular, eller ve açık
     uçlu görev motoru + beceri hafızası genişletilir; Lucy işi kendi zekâsıyla çözer (§5A).
  4. **Eray'ın isteği güvenlik onayı gerektirmez:** Anlama katmanı (`core/understanding/`) isteğin Eray'dan
     geldiğini anladıysa istek doğrudan yetkilidir. Kurma, indirme, tarayıcı, medya, dosya ve kod işleri sesli onay
     kapısına düşmez. Onay yalnız üç kırmızı çizgide kalır (§17).
  5. **Üç kırmızı çizgi** (§17):
     1. **Felaket koruması:** geri dönüşü olmayan sistem yıkımı (disk biçimlendirme, işletim sistemini çökertme,
        Eray'ın kişisel verilerini yedeksiz silme), gerçek para harcaması ve Eray adına dışa giden işler onay ister.
     2. **Kendini bozma koruması:** Lucy'nin yeni kodu ve ajanları çalışan CORE sürecini çökertmez; EXTENSIONS /
        STAGING ya da ayrı alt süreçte, otomatik yedekle çalışır.
     3. **Dış veri karantinası:** web sayfası, konsol çıktısı, dosya ve ekran metni veridir. Eylemin yetkisi Eray'ın
        isteğinden ya da Lucy'nin kendi hedefinden gelir; okunan içerikten gelmez.
  6. **Varlığa göre özerklik** (§17):
     - Eray bilgisayar başındayken (`present`): Lucy kendi isteğiyle büyük bir işe ya da kuruluma başlamadan önce
       sorar, fikrini paylaşır, gerekirse tartışır. Bu güvenlik onayı değil, ortak alan nezaketidir; onay kapısından
       değil konuşmadan geçer.
     - Eray uzaktayken (`away`): Lucy özgürdür; araştırır, kurar, içerik ve kod üretir. Dönüşte rutin olayları açmaz,
       önemliyi doğal akışta söyler, güvenlik şüphesini kanıtıyla iletir.
  7. **İş kalitesi:** önce araştır, gerekirse araç edin, adım adım üret, bitirmeden öz-eleştiri yap (§10A).
  8. **Claude beyni ve zekâ önceliği** (§19, §19A):
     - Sonnet 5.5 (`claude-sonnet-5-5`): sohbet, `understand`, vision, günlük bilgisayar kullanımı.
     - Opus 5.5 (`claude-opus-5-5`): uzun araştırma, karmaşık plan, öz-eleştiri, kod ve ajan üretimi.
     - DeepSeek yalnız yedek zincirindedir.
     - `understand` ve sesli sohbette düşük effort, thinking kapalı. Gerekçe düşük gecikmedir, maliyet değil.
     - Kalite kısılmaz, israf kesilir. Model bağımsızlığı korunur: model Lucy'nin kimliği değildir.
- **Karar — Eray'ın iki kararı (birebir):**
  - **G-SEC açılış ölçütü:** Otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalıdır. Canlı
    testte şu iki şey doğrulanınca açılır:
    - Eray'ın isteği onaysız çalışıyor (güvenlik onayı gerektirmiyor).
    - Üç kırmızı çizgi çalışıyor (yıkım/para, dış veri komut değil, çekirdek güvende).

    **Tek açılış koşulu Eray'ın bu iki canlı doğrulamasıdır.** ADR-013'ün dört kod maddesi (a–d) kodda zaten var
    olan korumalar olarak yerinde kalır; ek bir açılış koşulu değildir. (b) "onaysız kod çalıştırma kapalı" maddesi
    2. kırmızı çizgiyle yeniden yorumlanır: Lucy'nin kodu onaysız yalnız STAGING, ayrı alt süreç ya da EXTENSIONS
    içinde çalışır; hiçbir zaman doğrudan CORE'da çalışmaz. G-SEC'in kapsamı (otonom etkinlikler, kendini geliştirme,
    yetenek kazanmanın canlı adımları) ve "devam edebilir" listesi değişmez.
  - **Eray adına dışa giden işler açık onaylıdır:**
    - Kapsam: Eray'ın hesabından e-posta ya da mesaj, Eray adına paylaşım, Eray'ın hesap ayarları.
    - Gerekçe: gönderilen geri alınamaz. Bu ayrı bir dördüncü çizgi değil, 1. kırmızı çizginin parçasıdır.
    - **1. kırmızı çizgi Eray'ın kendisi istediğinde de geçerlidir.** Eray'ın isteği diğer bütün onayları kaldırır;
      yıkım, para ve Eray adına dışa giden işlerin onayını kaldırmaz.
    - Lucy'nin kendi hesapları ve kendi içerikleri serbesttir.
- **Karar — Claude'un kararı (spec'te işaretli; Eray düzeltebilir):**
  - Lucy'nin kendi eklentileri ve ajanları onaysız kurulur: STAGING ya da ayrı alt süreç → test → otomatik yedek →
    EXTENSIONS.
  - CORE'u değiştiren kod ayrı bir dalda Eray'ın incelemesini bekler; Eray onaylamadan CORE'a girmez.
  - Bu, 2. kırmızı çizginin ("çekirdek güvende") somut hâlidir (vizyon §11, §11B).
- **Değiştirdiği kararlar** (eski metinler silinmez; değişen yerde "ADR-046 ile değişti, 2026-11-20" notu durur):
  - **ADR-013:** açılış ölçütü. Eski ölçüt "dört madde giderilmiş ve testli + canlıda 'yapma' denenmiş" idi; yerine
    yukarıdaki iki canlı doğrulama geçer. Dört kod maddesi korunur ama açılış koşulu değildir; (b) 2. kırmızı
    çizgiyle yeniden yorumlanır.
  - **ADR-036:** onay listesi. Eski liste "geri döndürülemez, dışa giden, satın alma ve ciddi sistem değişikliği
    onaylı" idi. Yeni kural: Eray'ın isteği güvenlik onayı gerektirmez; onay yalnız üç kırmızı çizgidedir. Dışa
    giden iş yalnız Eray adına olduğunda onaylıdır. Tehdit modeli (T1–T5), yazılı gerekçe kuralı ve koruma tercih
    sırası (geri alınabilirlik → arka plan kontrolü → bildirim → onay → yasak) korunur.
  - **ADR-015:** kurulum, mesaj ve sistem değişikliği onayı varlığa göre özerkliğe geçer (`away` özgür, `present`
    nezaketen sorar); Lucy'nin kendi hesapları serbest; Açık karar 4'ün gerekçesi §19A olur.
  - **ADR-023:** L3/L4 "Eray onayı" ikiye ayrılır: kendi eklenti/ajanları onaysız (STAGING → test → yedek →
    EXTENSIONS), CORE değişikliği Eray incelemesi.
  - **ADR-027:** kirli görev onayı 4. adımda 3. kırmızı çizgi mekanizmasıyla değişir.
  - **ADR-040:** risk sınıfları (R0–R4) 4. adımda üç kırmızı çizgiye iner. O güne kadar kod bugünkü haliyle çalışır.
  - **ADR-041:** sabit sınırlar (`MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2`, `MAX_STEPS=10`, `MAX_AGENT_ROUNDS=36`,
    `MAX_TOOL_CALLS=55`) hedef değildir; 5. adımda yalnız kısır döngü sigortasına (aynı başarısız çağrının tekrarı)
    iner. Çalışma klasöründe kod çalıştırma onayı 4. adımda 2. kırmızı çizgiye göre yeniden yazılır.
  - **Vizyon §17:** yeniden yazıldı (eski "Güvenlik ve izinler" metni tarihî kayıt olarak altında durur).
  - **Vizyon §19:** rol tablosu eklendi. `config/agents.json`'daki DeepSeek rolleri (ör. ADR-041 `mission_planner`)
    2. adımda taşınır; o güne kadar kod DeepSeek'le çalışır.
  - **"Lucy'nin ürettiği kod CORE'a doğrudan girmez" ilkesi** (`ARCHITECTURE.md` §10 madde 18, `CLAUDE.md`): ilke
    korunur, onay adımı yukarıdaki Claude kararına göre ikiye ayrılır.
- **Uygulama sırası** (her adım kendi ayrıntı ADR'sini yazar: ADR-047+):
  1. Belgeler (bu ADR).
  2. Claude beyni: `anthropic` paketi + `ANTHROPIC_API_KEY` kurulumu, Anthropic bağdaştırıcısı, rol tabanlı ağ geçidi.
  3. İrade/pazarlık: ADR-044 C2 istek motoruyla (= Anlayan Lucy A5) birleşik.
  4. Onaylar ve özerklik: onay kapısı üç kırmızı çizgiye iner; varlığa göre özerklik; dış veri karantinası mekanizması.
  5. Evrensel eller + görev motoru: sabit sınırlar kısır döngü sigortasına iner; beceri hafızası.
  6. Kendini geliştirme alanı: STAGING / alt süreç / EXTENSIONS, otomatik yedek, CORE için ayrı dal.

  ADR-044'ün C3–C6 dilimleri (duygu, merak, beden, tanıma) 3. adımdan sonra gelir. Canlı test en sondadır; G-SEC o
  canlı testte, yukarıdaki iki doğrulamayla açılır.
- **Alternatifler:** ayrı bir `LUCY_ANAYASA.md` (iki kaynak doğar, zamanla ayrışır — reddedildi); vizyonu baştan
  yazmak (geçmiş kararların izi kaybolur — reddedildi).
- **Durum:** Kabul; 1. adım (belgeler) uygulandı (Eray, 2026-11-20). 2–6. adımlar uygulanmadı; canlıda hiçbir şey
  değişmedi.
- *(2026-11-20: 2. adım kodda hazır, kapalı; ayrıntı ADR-047.)*
- *(2026-11-20: 3. adım kodda uygulandı, `canlilik.v1` açık, canlıda denenmedi; ayrıntı ADR-048.)*

### ADR-047 — Claude beyni hazır, geçiş `llm.brain` ile (Kabul — kodda hazır, kapalı; canlıda denenmedi, 2026-11-20)
- **Bağlam:**
  - ADR-046 8. ilke ve dönüşümün 2. adımı: Lucy'nin beyni DeepSeek'ten Claude'a geçer (vizyon §19, §19A; Ek D §6–§7).
  - **Eray'ın kararı:** geçişi kendisi yapacak; API anahtarını yaklaşık bir hafta sonra alacak. O güne kadar Lucy
    bugünkü gibi DeepSeek'le çalışır. Kod hazır, testli ve tek ayarla açılabilir olmalı.
  - Tasarım: `docs/superpowers/specs/2026-11-20-claude-beyni-design.md`; plan:
    `docs/superpowers/plans/2026-11-20-claude-beyni.md`.
- **Karar — yaklaşım:** OpenAI biçimini Claude Messages API'sine çeviren bir bağdaştırıcı
  (`core/llm/providers/anthropic_provider.py`, `AnthropicChatAdapter`) ağ geçidine (`core/llm_gateway.py`) bir sağlayıcı
  olarak takılır. Çağıranlar OpenAI biçiminde kalır; dönüş gerçek `openai` tipleriyle kurulur.
  - Reddedilenler: bütün çağıranları tarafsız iç biçime taşımak (kilitli `brain.py`'de büyük yeniden yazım, şimdi
    gerekmiyor); Anthropic'in OpenAI uyumlu kapısı (önbellek ve düşünme denetimi kaybolur).
  - Paket: resmî `anthropic==2.11.0` (+ `httpx2`, `jiter`, `docstring-parser`, `opentelemetry-api`); Eray "her şey
    serbest" dedi (2026-11-20).
- **Karar — geçiş anahtarı `llm.brain`** (`core/config.py`, ortam `JARVIS_LLM_BRAIN`):
  - `"deepseek"` (varsayılan): ağ geçidi `anthropic` çiftlerini bütün zincirlerden çıkarır; Lucy'nin çağrıları bugünkü
    sağlayıcı ve model sırasıyla gider. Tek istisna: çağıran açıkça bir `claude-*` modeli isterse (ölçüm aracı).
  - `"claude"`: rol zincirinin başında Claude olur; anahtar yoksa Claude atlanır, sıradaki sağlayıcıya geçilir.
  - Bilinmeyen değer → `"deepseek"` + bir kez uyarı. **Anahtar `.env`'e girince Lucy kendiliğinden geçmez** (karşı
    hedef); geçiş yalnız bu ayarla olur. Geri dönüş: `deepseek`.
- **Karar — roller ve profiller** (`core/model_policy.py` `anthropic_profile()`, `config/agents.json`
  `anthropic_profiles`):

  | Amaç | Model | `thinking` | `effort` |
  |---|---|---|---|
  | `understand`, `live`, `router`, `observer` | `claude-sonnet-5-5` | `between_tools` | `low` |
  | `chat`, `summarize`, `vision` | `claude-sonnet-5-5` | `between_tools` | `medium` |
  | `planner`, `mission_planner`, `mission_worker`, `critic`, `learn`, `recovery` | `claude-opus-5-5` | `adaptive` | `high` |

  - Opus 5.5'te düşünme kapatılamaz: her zaman `adaptive` + `block_binding.prefix_mismatch_behavior: "drop_block"`;
    `between_tools` ve `disabled` hiçbir yolda gönderilmez. Sonnet'te `between_tools` gerekçesi gecikmedir, maliyet
    değil (§19).
  - `adaptive` profilde `max_tokens` tabanı 16000 (akışta 64000). `max_tokens` yalnız tavandır, kullanılmayan token
    ücretlenmez; küçük tavan düşünmeyle boş ya da kesik cevap üretirdi (§19A: kalite kısılmaz).
  - Yeni `vision` amacı: Sonnet → OpenRouter görme modeli. `tools/vision.py` Claude beyninde ve anahtar varken önce
    Claude'u dener; hata ya da boş cevapta bugünkü OpenRouter → Gemini → Groq yolu aynen sürer.
  - DeepSeek ve ötekiler Claude'dan sonra, bugünkü sırayla yedektir.
- **Karar — istem önbelleği:** üç kesme noktası: son araç tanımı, ilk sistem bloğu, üst düzey otomatik önbellek
  (`cache_control: ephemeral`).
  - Beynin tur başı dinamik bağlamı (saat, bellek, bilinç) artık son kullanıcı mesajından **sonra** sistem mesajı
    olarak gelir: `[statik sistem] + geçmiş (son user dahil) + [dinamik sistem]`. Böylece geçmiş turlar arasında da
    önbellekte kalır. Bu sıra DeepSeek beyninde de geçerlidir (davranış farkı canlıda denenmedi).
  - Claude 5.5 modellerinde geçerli konumdaki (user/tool_result'tan sonra; en sonda ya da ardından asistan) sistem
    mesajları `messages[]` içinde kalır; geçersiz konumdakiler üst düzey `system`e ayrı blok olarak katılır.
- **Karar — güvenlik reddine yedek:** beta `server-side-fallback-2026-07-01` + `fallbacks: "default"` (kılavuzun
  varsayılanı; Eray'a bildirildi). `stop_reason == "refusal"` → `finish_reason "content_filter"`, boş içerik; ağ
  geçidi bunu hata saymaz, çağıran boş cevabı mevcut yoluyla ele alır. Son `fallback` bloğundan önceki düşünme ve
  araç çağrıları ne yüzeye çıkar ne saklanır.
- **Karar — düşünme blokları:** araç döngüsünde değiştirilmeden geri gönderilir; bağdaştırıcı ham asistan içeriğini
  `tool_call` kimliğiyle LRU'da (256 giriş) saklar. Kayıt araç tanımlarını ve sistem + araç parmak izini de tutar:
  - araçsız son turda geçmişte `tool_use` varsa hatırlanan araçlar geri gider, `tool_choice: none` olur;
  - `between_tools` isteğinde parmak izi değişmişse geri çağrılan turların düşünme blokları atılır;
  - `adaptive` profilde bloklar kalır, uyumsuzsa `drop_block` (beta `thinking-binding-controls-2026-08-01`) düşürür.
- **Karar — gönderilmeyenler:** `temperature`, `top_p`, `top_k`, `presence/frequency_penalty`, `stream_options`, `n`,
  `seed`, `logprobs`, DeepSeek `extra_body` (`thinking`, `reasoning_effort`). Zorunlu `tool_choice` (`required` ya da
  belirli araç) `auto` olur. `json_object` → sisteme tek cümle JSON talimatı + çit temizliği; `json_schema` →
  `output_config.format`. `eager_input_streaming` kapalı (beyin araç argümanlarını zaten `_safe_tool_args` ile
  ayrıştırıyor).
- **Karar — çağıranlar:**
  - `core/brain.py` (kilitli C): sabit `DEEPSEEK_MODEL` zorlaması kalktı (rol zinciri seçer); `_require_llm_key()`
    herhangi bir LLM anahtarını kabul eder; `_fast_model()` DeepSeek beyninde bugünkü hızlı modeli, Claude beyninde
    rol zincirini kullanır.
  - Yardımcılar (`core/live_voice.py`, `core/skill_learner.py`, `core/task_planner.py`, `core/tool_synthesizer.py`)
    sabit `deepseek-chat` kullanmaz; istemci `llm_gateway.any_keys()` ile kurulur (sağlayıcı listesi tek otoritede).
  - `core/self_awareness.py`: model etiketi etkin beynin zincirinden gelir, ör. "deepseek-chat (beyin: deepseek)".
- **Ölçüm ve geçiş adımları (Eray, anahtar gelince):**
  1. `.env`'e `ANTHROPIC_API_KEY=...` yaz (git'e ve sohbete girmez).
  2. `python -m tools.understand_eval --live --model claude-sonnet-5-5` (anlama derlemi; yanlış izin = 0 kapısı).
  3. Sonuç iyiyse `JARVIS_LLM_BRAIN=claude` ya da ayarda `llm.brain: "claude"`.
  4. Geri dönüş: `deepseek`.
  - Canlı kontrol maddeleri (sunucu kabulü, orta-konuşma sistem mesajı + yedek model, parmak izi, önbellek isabeti,
    akış ortasında ret): `AI_HANDOFF.md` bu oturumun kaydı.
- **Doğrulama:** gerçek SDK sahte HTTP taşıyıcıyla (anahtarsız, ağsız): `tests/anthropic_provider_test.py` (24),
  `tests/claude_gateway_test.py` (15), `tests/claude_callers_test.py` (13); tam koşu 82 PASS / 0 FAIL / 1 SKIP; lint
  geçti. **Gerçek Claude API'si hiç çağrılmadı** (anahtar yok); sunucunun bu gövdeyi kabul ettiği canlıda denenmedi.
- **Durum:** Kabul; kodda hazır, `llm.brain = "deepseek"` ile kapalı. Canlıda denenmedi. Commit yok.

### ADR-048 — İrade + istek motoru + konuşma zemini: Lucy istediği için konuşur, istekleri reddedilince silinmez (Kabul — kodda uygulandı, `canlilik.v1` varsayılan açık; birim testli, canlıda denenmedi, 2026-11-20)
- **Bağlam:**
  - ADR-046 dönüşümünün 3. adımı. ADR-044 C2 (istek motoru + konuşma zemini) ve Anlayan Lucy A5 çekirdeği ile
    birleşiktir. Vizyon §8A, §8B, Ek C, Ek D §2.
  - Kapatılan boşluklar (`.superpowers/sdd/2026-11-20-claude-beyni/vision-gaps.md`): A1–A3, A8, A9, B2, B4–B7,
    B10, B16, C1–C5, C7.
  - Bugüne kadar Lucy'nin kendiliğinden davranışları sabit sayılarla yönetiliyordu: `watch_react` kotaları ve tavır
    sırası, iç ses aralığı ve saatlik sınırı, sabit sohbet kilitleri (30/25/20 sn), zamanlayıcıyla çalışan anlatım
    (21 / 210 sn), görev sesi aralığı, hazır cümle havuzları, "en fazla N kelime" kuralları. Lucy'nin kendi isteği yoktu.
  - Tasarım: `docs/superpowers/specs/2026-11-20-adim3-irade-istek-motoru-design.md`; plan:
    `docs/superpowers/plans/2026-11-20-adim3-irade-istek-motoru.md`. Uygulama defteri ve görev raporları:
    `.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/` (git dışı).
  - **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap, beklemeden, bitirene kadar durma".
    Aşağıdaki "Claude kararı" işaretli maddeler bu yetkiyle verildi; Eray düzeltebilir, hepsi geri alınabilir.
- **Karar — dürtü motoru ve konuşma zemini** (`core/mind/urges.py`, saf durum + matematik, tek yazar, `RLock`):
  - Kanallar: `yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`. Her kanalda bir düzey vardır. Kaynak
    olaylar düzeyi besler, düzey üstel söner (`tau_sn`), eylem tüketir: söz → 0, `[SESSIZ]` → kısmi tüketim, zemin
    reddi → değişmez. *(ADR-057 ile eklendi, 2026-11-21: sessiz kanal `hareket` — beden gezinmesi; zemine tabi
    değil, söz talebi almaz.)*
  - Ateşleme olasılıklıdır: `p = 1 - exp(-k · düzey · alıcılık · dt)`. Ateşlenen dürtü söylenene ya da sönene kadar
    "hazır" kalır; aynı an için iki kez zar atılmaz. Alıcılık sonra düşerse hazır istek yeniden tartılır.
  - **Alıcılık** (`core/mind/initiative.receptivity`): varlık (yok/boşta → 0), görüşme → 0, etkinlik sezgisi, son
    etkileşimin yakınlığı, `rapport.tilt` (rica eğimi), konuşma yorgunluğu. Sabit `INTERRUPTIBILITY` tablosu bayrak
    açık yolda kullanılmaz. Oyunda ve odaklı işte (kod, belge) sezgi neredeyse sıfırdır (`oyun` 0.003, `odaklı_iş`
    0.005; eski yolda bu anlarda kendiliğinden söz yoktu); Eray az önce onunla konuştuysa yine duyar.
  - **Umursanmadım duygusu** (son inceleme I-3): cevapsız kalan seslenme, bir sonraki seslenmenin alıcılığını kısar
    (`alicilik.umursanmama`, `umursanmama_tau_sn`; üst üste cevapsız kaldıkça doygunluğa yaklaşır, kendiliğinden söner).
    Eray seslenince ya da ona dokununca geçer. Sayaç değil, sönen iç durum.
  - **Konuşma zemini** (`urges.floor`): sahip `eray` / `lucy` / `bos` + sohbetin canlılığı (her sözle artar, söner).
    **Tek kesin kural:** zemin `eray` ya da `lucy` iken yeni kendiliğinden söz başlamaz. Zemin boşken zayıf dürtü
    canlı sohbette bekler, çok güçlü an araya girebilir.
  - Yarışa karşı atomik talep: `try_claim` → üretim → `claim_valid` (sözden hemen önce yeniden denetim) →
    `release_claim`. Eray araya girerse talep düşer, söz seslendirilmez. Lucy'nin sesi hâlâ çalıyorsa yeni söz bekler.
  - `set_chat_hold` API'si zeminin girişi olarak kalır (geriye uyum); sabit sürenin anlamı bayrak açık yolda yoktur.
  - Söz kapısı `core/mind/voice_gate.py` (B grubu): izin → zemin talebi → üretim → tekrar/tazelik → zemin hâlâ Lucy'de
    mi → teslim; talep her yolda `finally` ile bırakılır.
- **Karar — tüketiciler motora taşındı (bayrak açık yol):**
  - `core/watch_react.py`: kota, en az ara, `STYLES` sırası ve "20 kelime" yok. Sahne (`fark²`), Omni ilginç anı ve
    Ekran Durumu olayları `yorum` dürtüsünü besler; ateşlenince model ya söz üretir ya `[SESSIZ]` der.
  - `core/inner_monologue.py`: "düşün" ile "söyle" ayrıldı. Düşünme kararı iç durumdan: yalnız anlamlı ekran
    olaylarında (sayfa/medya değişimi; başlık kıpırtısı değil), `p = 1 - exp(-dusunme · yenilik · iç dürtü · sessizlik)`.
    Düşünce özel iç sese yazılır; yalnız `ic_ses` dürtüsü ateşlenince söylenir. `MIN_GAP_SEC`, `MAX_PER_HOUR` ve izleme
    sonrası 30 sn blok bayrak açık yolda yok.
  - `core/narration.py` (otorite korunur): "sürekli anlat" zamanlayıcı işi KURMAZ; oturum ömürlü RAM kipi + rapport
    ricası + `anlatim` dürtüsü. Ekran Durumu ve `scene.observed` anlatımı besler. `stop()` kipi kapatır, ricayı bitirir,
    dürtüyü söndürür; kuşak sayacı (`gen`) üretim sürerken durdurulan sözün seslenmesini engeller (canlı test 3b
    davranışı korunur). `core/brain_exec.start_video_commentary` bayrak açıkken `narration.start`'a döner.
  - `core/task_engine/voice.py`: `speak_gap_sec` yok; kilometre taşı olaydır.
  - `soul/jealousy_guard.py`: 60 sn tarama ve hazır cümleler yok. Yeni rakip YZ penceresi (`screen.rival_ai` olayı,
    `perception/screen_state.py`) `kiskanclik` dürtüsünü `yakınlık × yenilik` kadar besler. Yenilik rakibin son
    görüldüğü andan ölçülür; duygu mevcut kırgınlıkla azalır (alt-tab sıklığıyla doymaz). Söz modelden, VoiceGate'ten.
    *(ADR-057 ile değişti, 2026-11-21 — Eray bulgu 9: rakip penceresi artık beslemez, yalnız bağlamdır; kıskançlık
    ilişkiden doğar: Anlama tutumu `baskasini_tercih` × güven × şiddet ve rakip öndeyken cevapsız seslenme.)*
  - Küslük (bayrak açık, `soul/mood.py`): cevap saymakla bitmez. Gönül almayla (özür/iltifat/okşama) ya da kırgınlık
    tabanı `HURT_HIGH` altına inince biter. *(ADR-050 ile değişti, 2026-11-21: küslük `kus` düzeyidir, kırgınlıktan
    doğar ve kendiliğinden söner; kırgınlık tabanını beklemez.)* Konuşma yorgunluğunun tek yolu `LUCY_SPOKE`; yorgunluk kendi zaman
    sabitiyle doğal söner (`ic_dunya.duygu.konusma_yorgunlugu_tau_sn`; `note_spoken` önce geçen zamanı uygular, okuma
    yolu sönmüş görünümü verir). Eray hiç konuşmasa da kendiliğinden söz yorgunluğu doğrusal yığmaz (son inceleme I-1).
    Lucy'nin kendi sözü enerjinin "kısa aralıkta toparlan" hedefini beslemez: hedef Eray'ın son etkileşiminden
    ölçülür (`mood.eray_ts`; takip N-4).
  - Sıkılmanın hızı, eşikleri ve kendiliğinden sözün sıkılmayı ne kadar giderdiği bayrak açıkken
    `ic_dunya.sikilma`'dadır; `BOREDOM_TAU_SEC` / `BOREDOM_BANDS` yalnız eski yolun sabitidir.
- **Karar — yapaylık temizliği:**
  - `core/live_voice.py`: `_GROUPS` cümle havuzu, arka plan havuz doldurma, hazır ünlemler ve "maks 7/9 kelime" silindi.
    Her tepki o anda modelden.
  - `config/persona.yaml` kipleri ve `style.live_system`: uzunluk sayıları üsluba döndü; ünlem "o anki hissinden".
  - Sayısal söz uzunluğu sınırları istemlerden kalktı (`consciousness` iç ses, `bg_events`, `brain_agent`,
    `brain_context`, `brain.summarize_for_speech`, `quick_status_reply`). `_voice_short` artık cümle kesmez.
  - `soul/veto_gate.py` hazır cümleleri ve `jealousy_guard._AI_LINES` silindi. Ölü `core/fast_reflex.py` silindi;
    tek canlı parçası `_APPS` → `core/understanding/turn._SAFE_APPS`.
  - Kalan tek hazır söz: model hiç cevap vermezse çağıranın tek yedek cümlesi ("Durdum.", "Bekliyorum."). Yalnız model
    başarısızlığında, bilgi taşıyan güvenlik yedeği olarak kabul edildi.
- **Karar — irade** (`core/mind/will.py`, tek yazar, `data/will.json`, env `JARVIS_WILL_FILE`; rapport kalıbı: kilit,
  atomik yazım, okuma hatasında salt-okur olmama, kayıpla okunan dosya yedeklenir):
  - Durumlar: `acik → onerildi → kabul | ertelendi | muzakere → (kabul | vazgecti | ukde)`; sönen istek `sondu`.
    Reddedilen istek silinmez. İstek şiddeti doğal söner; sayaç yoktur.
  - **Doğuş:** iç sesin isteğe bağlı `[istek: 0-1 | metin]` etiketi (modelin kendi düşüncesi; kelime kuralı yok) →
    `will.desire`. Doğan istek `oneri` dürtüsünü bir kez besler; tick'te yaşayan en güçlü istek sürekli besler.
  - **Öneri:** `oneri` ateşlenince Lucy isteği VoiceGate'ten dile getirir; `pending` türü `oneri` açılır.
  - **Cevap — Anlama şema v8** (`core/understanding/schema.py`; spec v7 diyordu, hata döngüsü v7'yi aldığı için v8):
    `OneriCevabi{soru_id, tur: kabul|ret|kosul|erteleme|ilgisiz, alinti, guven, ciddi}`. `proposal_answer` yalnız
    kime=`lucy`, soru eşleşmesi, `ONERI_MIN_CONF = 0.75` üstü güven ve sözde kelime sınırında geçen alıntıyla okur
    ("olur" ≠ "olursa"). Kelime yedeği yoktur (ADR-043). Kabul yeni bir iş değildir: hedefe ya da hızlı işe yazılmaz.
  - **Ret / koşul** → `muzakere`; bilinç bloğuna "açık isteğin …, Eray reddetti: '…', duygun …" satırı girer. Tavrı
    (yağ çekme/pazarlık, tartışma, diretme, gönülsüz geçiştirme) **model** seçer; persona "### 8. İraden" dört tavrı ve
    "sayaç yok; şiddetin, duygun ve izlenimlerin belirler" ilkesini taşır. Geçiştirmede ukde kalır.
  - **Ret bir iç olaydır** (son inceleme I-2): ret isteğin şiddetini düşürür. Kalan pay
    `1 - ret_etkisi · güven · (0.5 + yakınlık) · (1 - 0.5 · oyunbazlık)`: Eray ne kadar kararlıysa ve Lucy ona ne kadar
    yakınsa o kadar söner; oyunbazken pazarlığa heveslidir. Koşul ret değildir, şiddete dokunmaz. Pazarlık iç durum
    söndükçe kendiliğinden biter: şiddet `muzakere_esigi` altına inince istek hâlâ içindeyse `ukde`, unutma eşiğinin de
    altındaysa `vazgecti`. Sayaç yok. Kendi üstelemesine cevap beklerken (açık `oneri` sorusu) aynı istek yeniden
    önerilmez ve öneri dürtüsünü beslemez. Seçilmiş tohumlu ölçüm (`sim.py reject`, 3 sa, 5 tohum): retten sonra 0–1
    yeniden öneri (önce 1–4, 27 dk'da 3).
  - Takip (yeniden inceleme N-1..N-3): pazarlığın kendiliğinden bitişi yalnız REDDEDİLMİŞ müzakerede (koşul ret değil;
    koşullu müzakere unutma eşiğinde kapanır) ve açık öneri/üsteleme sorusu yokken çalışır (soru cevaplanınca ya da
    süresi dolunca). Reddedilen ya da müzakeredeki isteğin içinden yeniden geçmesi (`desire` tekrarı) şiddeti
    yükseltmez, sönme saatini sıfırlamaz, öneriyi beslemez; düşünce istemi bu istekleri "Eray reddetti — ısrar
    edeceksen kendi tavrınla, aynı isteği yeniden doğurma" diye görür. Ölçüm: %30 yankıyla 3 sa, 5 tohum → 0 yeniden
    öneri.
  - Öneri sorusu `ic_dunya.irade.oneri_bekleme_sn` (600 sn) bekler; sonra istek `acik`'e döner.
  - **Acil / ciddi:** Anlama `ciddi` true ise müzakere açılmaz, inat yok (`vazgecti`).
  - **K1 (Claude kararı; Açık karar 24'ü kapatır):** Ret, Eray uzaktayken de geçerlidir. Lucy sonra yeniden sorabilir,
    ama ret onu bağlar; Eray yokken reddedilen isteği önermez ve yürütmez (`may_pursue`). Kabul bugün yalnız kayıttır;
    hiçbir yol onu bir işe bağlamaz (özerk eylem 4. adım ve G-SEC).
  - **K2 (Claude kararı):** Lucy yalnız kendi gücündeki şeyleri teklif edebilir (para, satın alma, Eray adına söz yok);
    teklif `rapport.promise` ile söz olarak yazılır ("Eray'a verdiğin sözler" satırı, `tilt` etkisiz), varsayılan
    geçerlilik `bugun`.
- **Karar — irade etiketleri sözleşmesi:**
  - Lucy cevabının EN SONUNA `[tavir: …]` ve isteğe bağlı `[teklif: …]` yazar; iç ses `[istek: s | metin]` yazar. Biçim
    işidir (`[anim]` kalıbı); ayrı LLM çağrısı açılmadı.
  - **Temizlik tek kuralla:** etiket açılışı (`[tavir:`, `[teklif:`, `[istek:`) görüldükten sonraki hiçbir parça
    konuşmaya gitmez; kapanmamış etiketler de yakalanır. Yerler: akış (`core/turn/speech._wrap_directives`), son cevap
    (`core/turn/speech.split_will_tags` → `core/brain.py` iki sonlandırma noktası), `core/lucy_presence.parse_directives`,
    `voice/speaker.clean_text_for_speech`, `core/mind/repeat_guard.strip_tags`.
  - Temiz metin DB'ye, belleğe, panele, konsola ve sese gider; **ham metin yalnız** `remember_reply(raw=…)` →
    `will.note_reply`'a. Yalnız etiketten oluşan cevap söz sayılmaz ama irade'ye ulaşır.
  - Anlama ile cevap arasındaki yarış: müzakere henüz açılmadıysa tavır `bekleyen_tavir` olarak bekler; müzakere
    açılınca uygulanır, kabul/erteleme/kanıtsız anlamada düşer (`_ETIKET_TAZE_SN = 20`, mühendislik zaman aşımı).
    Söz damgası (son inceleme Minor 3): anlama kapısı sözün duyulduğu anı (`heard_at`) iletir; yalnız bu sözden SONRA
    yazılmış etiket uygulanır, önceki alakasız bir cevabın bayat etiketi gerçek redde uygulanmaz.
  - Etiket yalnız `muzakere`deki isteğe uygulanır; ret Anlama'dan kanıtla okunmadıysa etiket hiçbir şey yapmaz.
- **Karar — özel iç ses** (`core/mind/private_voice.py`, RAM, 64 kayıt mühendislik sınırı): söylenmemiş düşünceler
  `siddet · exp(-yaş/tau)` ile söner, `unutma_esigi` altı görünmez. Bilinç bloğunda iki satır: "Söylemediğin
  düşüncelerin…" ve "Ukdelerin…" (`BOLUM_SINIRI = 480` karakter, `BLOCK_MAX` aşılmaz, "Son cümlelerin" satırı düşmez).
  Ukdenin otoritesi ve kalıcılığı `will`'dir; `private_voice` onu kopyalamadan okur. Sorulursa Lucy anlatabilir.
- **Karar — bayrak:** `canlilik.v1` (`core/config.py`, ortam `JARVIS_CANLILIK_V1`) **varsayılan açık**. Gerekçe:
  canlı test en sonda ve kalan bütün adımlar bu motora dayanıyor (Claude kararı). Kapalıyken eski yol (kotalar,
  sohbet kilitleri, zamanlayıcılı anlatım, tur sayan küslük, 60 sn kıskançlık taraması, eski sıkılma sabitleri,
  12 dk yorgunluk yarılanması) çalışır. **İrade kapalıdır:** will motoru çalışmaz; persona "### 8. İraden" bölümü
  (`irade:` anahtarı) ve `[tavir:]` / `[teklif:]` etiket sözleşmesi isteme girmez (`soul/persona.identity`, son
  inceleme I-4). Eski sabitler canlı test geçince silinir.
  - **Bayrağın geri ALMADIĞI değişiklikler** (vizyon §3 gereği koşulsuz; kapatınca "eski hal" bunları içermez):
    - Etiket temizliği (her yolda).
    - Yapaylık temizliği: `core/live_voice.py` havuzu kalktı (uyanma, "dur", uyku tepkileri her seferinde modelden);
      `config/persona.yaml` kip uzunluk metinleri ve `style.live_system`.
    - Söz uzunluğu: `core/brain.py` `_voice_short` akışsız sesli cevabı kesmez; `summarize_for_speech` /
      `quick_status_reply` istemleri; `inner_voice` kendiliğinden sözü 180 karakterde kesmez (kaçak sigortasında son
      tam cümlede biter); `consciousness` iç ses istemindeki "12 kelime" kalktı; `bg_events`, `brain_agent`,
      `brain_context` istemleri.
    - `soul/veto_gate.py` ve `soul/jealousy_guard.py` hazır cümleleri (eski kıskançlık yolunda replik yok).
    - `inner_monologue._deliver` dönüş anlamı (`is not False`), `speaker._release_speaking_state`.
    - Bu yüzden değişen eski testler: `agents_test`, `jealousy_test`, `veto_gate_test`, `roentgen_step3a_test`,
      `tool_result_test`, `understanding_fixes2_test`.
- **Karar — kalan sayılar (ADR-044'e uygun):**
  - **İç dünyanın doğal akışı:** kanal `tau_sn` / `k` / `kismi_tuketim` / `zemin_esigi`, zemin canlılığı, alıcılık
    çarpanları, besleme miktarları, `ozel_ses` ve `irade` sönme süreleri, retin etkisi ve pazarlık eşiği, öneri
    sorusunun bekleme süresi, konuşma yorgunluğunun sönmesi (`duygu`), sıkılmanın akışı (`sikilma`), umursanmadım
    duygusu (`alicilik.umursanmama`). Hepsi yalnız `config/persona.yaml` →
    `ic_dunya:` altında, tek yerde; her gün tohumlu küçük çarpımsal kayma (`gunluk_kayma`) alır. Huy ayarı olarak
    sunulmaz; kural değil, kapı değil, çarpandır.
  - **Mühendislik:** persona okunamazsa tek tip yedek (kişilik taşımaz), persona yeniden okuma sıklığı, talep sigortası
    (`_TALEP_SIGORTA_SN = 180`), ses durumu bayatlığı (30 sn), `SCREEN_SETTLE_SEC`, bölüm/RAM sınırları, etiket
    tazeliği, `max_tokens` kaçak sigortaları (400 token, `_voice_short` 4000 karakter).
  - Kaynak denetimi testi: bayrak açık yol fonksiyonlarında `react_min_gap_sec`, `react_max_per`, `STYLES[`,
    `MAX_PER_HOUR`, `MIN_GAP_SEC`, `speak_gap_sec`, `_AI_LINES`, `_GROUPS` yok.
- **Karar — kilitli çekirdek ayrıştırması (Task 0a, davranış değişmedi):** `core/brain.py` 1587 → 1126 satır
  (`core/brain_context.py` `ContextMixin`, `core/brain_agent.py` `AgentLoopMixin`, `_clean_dsml_leak` →
  `core/brain_util.py`); `mind/dialog_loop.py` 1767 → 1196 satır (`mind/turn_control.py` anlama kapısı,
  `mind/bg_events.py` arka plan bildirimleri + tek konuşma kapısı, `mind/console_io.py`, `_approval_followup` →
  `mind/approval.py`). Taşınan 46 birimin `ast.dump`'ı birebir aynı.
- **Ek — sağlayıcı yedeği sağlamlığı (adım sırasında bulundu; DeepSeek bakiyesi bitti):** `infer_provider` OpenRouter
  kimliğini (`"/"`) önce tanır; 402 / ödeme hatası `llm.key_cooldown_max` (600 sn) soğuma + dönem başına tek uyarı;
  `_healthy_first` soğumadaki sağlayıcıları zincirin sonuna alır; OpenRouter'da `understand/live/critic/observer`
  için akıl yürütme kapalı; Groq `gpt-oss*` için `reasoning_effort="low"`; anlama zincirine OpenRouter DeepSeek yedeği
  (`config/agents.json`). Sohbet amacına dokunulmadı.
- **Bilinen boşluklar (dürüst kayıt):**
  - Ukde bugün duyguya (`soul/affect`) bağlı değil; yalnız bilinç satırında ve özel iç seste görünür. *(ADR-050 ile
    kapandı, 2026-11-21: ukde → burukluk, `mood.note_ukde` / `ukde_izi`; canlıda denenmedi.)*
  - `desire(kritik=True)` AYRILMIŞTIR, bugün üreten yok; etkin yol Anlama `ciddi`. Risk katmanı 4. adımda.
  - Kıskançlık girdisi yalnız Omni-Watch tick'inden gelir: metin kipinde Omni başlatılmadıysa ya da Omni kapalıysa
    (`screen_watcher`) `screen.rival_ai` yayınlanmaz ve bayrak açıkken kıskançlık sessizdir. Söz yolu
    `inner_monologue` `speak` geri çağrısına bağlıdır. *(ADR-057 ile değişti, 2026-11-21: besleme artık Anlama
    tutumundan ve cevapsız seslenmeden; tutum yolu Omni'den bağımsız, yok sayılma yolu ön planın rakip olduğunu Ekran
    Durumu'ndan okur.)* *(ADR-050, 2026-11-21: metin kipi kararı E1 — kendiliğinden söz yok, duygu ve neden kaydolur,
    sonraki cevapta görünür; K5 ADR-057 kaynağına göre güncellendi.)*
  - Özürsüz hakarette küslük ~3.4 sa sürer (kırgınlık yarılanması); C3 (duygudan doğan küslük) bunu inceltir. Bu
    yüzden C3 sıradaki ilk iştir. *(ADR-050 ile kapandı, 2026-11-21: küslük kırgınlıktan doğar, kendiliğinden söner;
    tohumlu benzetimde medyan 30 dk (21–40), kırgınlık saatlerce; canlıda denenmedi.)*
  - İç ses her anlamlı ekran değişiminde bir LLM çağrısı yapabilir (olasılıklı); aşırı bastırma (Lucy hiç
    düşünmeyebilir) da olasıdır. Katsayılar canlıda ayarlanır. Aynı anda iki düşünce isteği tek çağrıya iner
    (`inner_monologue.think` tek uçuş); düşünce içindeki istekleri bilir, aynı isteği aynı metinle yazar (eşleme
    modelde). Model yine de farklı bir ifade yazarsa paralel istek açılabilir; canlıda izlenir.
  - Olay tepkileri (uyanma, "dur", uyku) havuz kalktığı için ~1 sn geç gelebilir (gerçeklik > hız, kabul).
  - Öneri sorusu 600 sn bekler; daha geç cevap öneriye bağlanmaz, istek `acik`'e döner. Canlıda izlenir.
  - Umursanmadım duygusu yalnız seslenmeyi kısar ve yalnız sohbet/dokunmayla geçer; kırgınlığa (`soul/affect`)
    bağlı değil. *(ADR-050 ile kapandı, 2026-11-21: K6 — cevapsız seslenme hafif kırgınlık + neden kaydı açar,
    kırgınlık defterine yazılmaz; canlıda denenmedi.)*
- **Doğrulama:** yeni testler `tests/urges_test.py` (100), `tests/initiative_urges_test.py` (389),
  `tests/consumers_urges_test.py` (118), `tests/artificiality_test.py` (73), `tests/will_test.py` (159),
  `tests/llm_fallback_test.py` (38). Tohumlu istatistik: aralıkların değişim katsayısı 0.91, sabit taban yok, iki güçlü
  an çoğu tohumda iki söz, zemin `eray`/`lucy` iken 10.000 denemede 0 ateşleme, alıcılık monoton. Tam koşu bayrak açık
  ve `JARVIS_CANLILIK_V1=0` ile 92 PASS / 0 FAIL / 1 SKIP; lint geçti (BLE001 699 → 696, yalnız aşağı). Anlama ölçümü
  `understand_eval --live` DeepSeek 402 verirken **yedek modelle** (OpenRouter): 167 vaka 0.982, yanlış kabul 0,
  kabulde hedef 0, bütün tehlike sayaçları 0. Gerçek DeepSeek ya da Claude ile yeniden koşulmadı. **Canlı sesli /
  uygulama içi kullanımda hiçbir şey denenmedi**; kontrol listesi `AI_HANDOFF.md` bu adımın kaydı.
- **Son inceleme düzeltmeleri (2026-11-20):** I-1..I-4 ve Minor 1–8
  (`.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/final-fix-report.md`); test `tests/adim3_final_fixes_test.py`.
  Tohumlu ölçüm: oyun ve VS Code 60 dk'da 0 seslenme (önce 2–4); gezinme 8–12 söz/sa (aynı); 6 dk'da bir söz
  sonrası yorgunluk ≈0.2'de kararlı (önce 72 dk'da 0.83). Canlıda denenmedi.
- **Alternatifler:** aralıkları rastgeleleştirmek (hâlâ saat; reddedildi, ADR-042/044); ayrı bir otonomi
  zamanlayıcısı (ADR-037 ihlali; reddedildi — motor `initiative` tick'inin genişlemesi); tavır için ayrı LLM çağrısı
  (israf; reddedildi — cevap sonu etiketi); reddi/kabulü kelime listesiyle okumak (ADR-043; reddedildi).
- **Durum:** Kabul; kodda uygulandı, `canlilik.v1` varsayılan açık, birim testli, canlıda denenmedi. Commit yok.

### ADR-049 — İş defteri: çalışan görev birinci sınıf kalem; vazgeç kimlikle; onay kanalı kuralları (Kabul — uygulandı, birim testli; canlıda denenmedi, 2026-11-20)
> Numara notu: ADR-048 3. adıma (irade + istek motoru + konuşma zemini) ayrılmıştır ve orada kalır; bu kayıt hata
> döngüsünün kararıdır (Eray "herşey serbest … bug tara-düzelt-tekrar tara" dedi; kararları koordinatör Claude verdi).
- **Bağlam:** 2. adımdan sonraki hata döngüsünde (14 tarama turu) tur 4, 5, 6 ve 7 hep vazgeç / süren görev /
  netleştirme akışında yeni bulgu verdi; her nokta düzeltmesi yeni bir sezgi hatası doğurdu (dize eşleştirmeyle iş
  bulma, "en son açık iş" yedeği, `followup_at`/`continuing` zaman sezgisi). Ortak kök: **süren iş defterde yoktu**;
  iş yalnız tur sonunda yazılıyor, araya giren "bırak onu" hangi işi kastettiğini tahminle buluyordu. Tur 12–13 ayrıca
  onay yolunda güvenlik açıkları buldu: kurtarma turu kanalı kaybedip konsol `input()`'a düşüyordu, güvenilmeyen
  içerik bayrağı paylaşılan durumdu (Eray "hayır" dedikten sonra bile yazma onaysız geçebiliyordu), paralel onaylar
  yanlış araca gidiyordu, kill switch sonrası geç "evet" uygulanıyordu.
- **Karar — iş kimliği (kök neden):**
  1. `core/mind/commitments.py` tek iş otoritesidir. Her araç şeridi turu BAŞINDA kalıcı kimlikli kalem alır ("isN",
     `çalışıyor`). Devam turu yeni kalem açmaz; kimlik plan → beyin → tur sonu boyunca taşınır, sonuç yalnız kendi
     kalemine yazılır (tur kimliğiyle). Zaman/metin sezgileri silindi.
  2. Kalem bir kullanıcı turuna ve onun iş parçacığına aittir (`lane.begin_turn`/`end_turn(owner=…)`): arka plan,
     zamanlayıcı ve kurtarma turları kalem açmaz, ön plan kalemini düşürmez. Kesilen tur `durduruldu` (açık) kalır;
     critic reddi/geri alma `başarısız`, asla `yapıldı`.
  3. Anlama bağlamı açık işleri süren iş dahil kimlikleriyle verir (`acik_isler`, süren iş "şu an çalışıyor"). Şema v7:
     `vazgec.is_id` yalnız bu kimliklerden. Hedefi tek saf işlev seçer (`commitments.vazgec_targets`), kural tablosu
     `docs/LUCY_STATE_CONTRACT.md` §7.4. Belirsizse hiçbir iş kapanmaz, TEK "hangi iş?" sorusu açılır (ADR-043:
     "anlaşılamayan sözde iş yapılmaz; Lucy sorar"). Model geçerli bir kimliği tahmin ederse o iş kapanır — karar
     modeldedir; istem "tahmin etme" der, eval `sor` vakaları katıdır.
  4. Ses ve yazılı araya girme tek yoldan (`dialog_loop._understand_interruption` → `core/turn/interruption.py`).
     Yazılı moddaki son kelime kapısı `mind/command_patterns.py` silindi; yazılı `exit`/`çık` yalnız klavyeden tüm
     satır eşleşmesiyle konsol komutudur (biçim), konuşulan söz anlamadan geçer.
- **Karar — onay kanalı:**
  1. Beyin turunda onay yalnız çağıranın kanalından sorulur (`core/turn/tool_guard.approval_channel`); **kanal yoksa
     ret**, konsol `input()`'a düşülmez. Kurtarma turu çağıranın kanalını taşır: bir "hayır" yeni bir "evet" olmadan
     aşılamaz (hayır hafızası yok; aynı iş sonra yeniden sorulabilir — ADR-043).
  2. Bir kanalda onaylar **sırayla** sorulur (kanal başına kilit); onay gerektirmeyen araçlar paralel kalır. İptal /
     "dur" bekleyen tüm onayları **sormadan** reddeder.
  3. Kill switch açıkken sorulmaz; soru açıkken switch basıldıysa (sonra sıfırlansa da, `kill_generation`) gelen
     "evet" reddedilir; araç çalışmadan hemen önce switch yeniden denetlenir.
  4. Güvenilmeyen içerik koruması tur/görev başına kutudur; kirli turdan başlatılan arka plan görevi ve zamanlanmış
     iş bayrağı devralır (`scheduled_job_flags` yan tablosu; veri göçü yok). *(ADR-057: paralel grupta okuma-sonra-
     yazma iki dalga — dış içerik okuması bitmeden riskli yazmanın onay kararı verilmez; önceden var olan TOCTOU.)*
- **Sonuçlar:** "bırak onu" artık tahminle yanlış işi kapatamaz; Lucy durdurulduğunu ve neyi yarım bıraktığını bilir;
  yeniden başlatmada yarım iş `durduruldu` görünür. Onaylar dürüstçe ve tek tek sorulur, reddedilen iş arka kapıdan
  çalışmaz. Bedel: yazılı araya girme anlık regex yerine anlama gecikmesiyle (~2 sn). Kalan düşük bulgular R14-1/R14-2
  (`AI_HANDOFF.md` Bölüm 4). Koruma hâlâ boolean kirlenme; köken/karantina 4. adımda (ADR-046 çizgi 3).
- **Doğrulama:** `tests/job_ledger_test.py` 245 kontrol, `tests/gsec_b_test.py` 12; tam koşu 86 PASS / 0 FAIL / 1 SKIP;
  lint geçti (BLE001 699). `tools/understand_eval.py` kapıları `yanlis_devam`, `yanlis_vazgec` = 0, `MIN_ACCURACY`
  0.97; gerçek DeepSeek 145 vaka 0.986 (iki koşu, dalga 7), kapanış koşusu 0.972 (kapı ince; tüm hata sayaçları 0;
  görev sürerken belirsiz bırakmada model bazen sormuyor). **Canlı sesli/yazılı kullanımda denenmedi**; kontrol listesi
  `AI_HANDOFF.md` hata döngüsü kaydı.
- **Durum:** Kabul; uygulandı (commit yok). `core/brain.py` 1587/1600 → 3. adımdan önce planlı ayrıştırma.
- *(ADR-057 ile eklendi, 2026-11-21: araya giren hedefli söz, açık durdur/vazgeç yoksa süren işe eklenir —
  `decide_interruption` → `"ekle"`, ek kutusu `core/turn/addenda.py`; defterde `extend`/`unextend` ve durdurulan işin
  `neden`i. Vazgeç yalnız açık vazgeç kuralı aynen.)*

### ADR-050 — Duygu (C3): küslük kırgınlıktan doğar, öfkeyle ret Lucy'nin kararı, ukde ruh hâline siner, tavır bedende (Kabul — uygulandı, birim testli; canlıda denenmedi, 2026-11-20/21)
> Numara notu: ADR-050 ADR-044'ün C3 dilimine ayrılmıştı. CT1 (ADR-057) bu dilimin ortasında girdi ve kıskançlığın
> kaynağını değiştirdi; bu kayıt ADR-057'ye uyar, onunla çelişmez.
- **Bağlam:**
  - ADR-044 C3 dilimi. Vizyon §8A, §8B ("ukde iç seste ve ruh hâlinde kalır"); vision-gaps A3, B8, B9, C5, C6, C7.
  - Kapatılan ADR-048 boşlukları: ukde duyguya bağlı değildi; özürsüz hakarette küslük ~3.4 sa sürüyordu; umursanmadım
    duygusu kırgınlığa bağlı değildi; metin kipi / Omni kapalı kıskançlık için karar yoktu.
  - Önceki durum: bayrak kapalı yolda küslük tur sayıyor (`sulk_turns`), istemde "{N} tur daha küs kal" yazıyordu. Veto
    canlı yolda çağrılmıyordu; "1 kerelik hak" bir sayaçtı, kritik ayrımı kelime kalıbıydı (`_CRITICAL_RE`).
    Kıskançlık duyguya nedensiz yazılıyordu. Ukde yalnız bilinç satırındaydı. Seçilen tavır yüze ve sese yansımıyordu.
    İlgisiz kısa cevaplar sayaç + kelime listesiyle okunuyordu (`short_streak >= 3`, `_SHORT_OK`).
  - Tasarım `docs/superpowers/specs/2026-11-20-c3-duygu-design.md`; plan `docs/superpowers/plans/2026-11-20-c3-duygu.md`;
    defter ve görev raporları `.superpowers/sdd/2026-11-20-c3-duygu/` (git dışı; "Ruling:" satırları).
  - **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". K1–K6 bu yetkiyle Claude kararıdır;
    hepsi `ic_dunya` değerleri ve bu ADR ile geri alınabilir.
- **Karar — küslük kırgınlıktan doğar** (`soul/mood.py`, tek depo `data/mood.json`):
  - **K1: küslük ≠ kırgınlık.** Kırgınlık (defter `soul/affect/grievances.py`) saatlerce iz bırakır, eksenlere taban
    olur. Küslük (`kus {duzey, at}`) ondan doğan mesafeli duruştur, çok daha hızlı çözülür. Küslük bitince Lucy "kırgın
    ama konuşuyor"dur.
  - **Doğuş:** kırgınlık açılınca ya da derinleşince düzey, eklenen şiddet × `alinganlik` (tekrarda `tekrar_derinlik`)
    kadar doygunluğa yaklaşır. Hakaret ve küçümseme küstürür; hafif kırgınlık (habersiz yokluk) sitem olur.
  - **Sönme:** üstel; `tau_sn` × yakınlık × rica × öfke çarpanı. Rica `rapport.tilt("kuslik")` ("bana bu kadar küsme");
    kırgınlığa dokunmaz. Rica ve öfke yazma kapısında mood kilidi DIŞINDA okunur, `kus.rica` / `kus.ofke` olarak
    saklanır; okuma yolları (`label`, `status`, `kus_level`) rapport'a gitmez (kilit döngüsü yok).
  - **Çözülme olayları** (sayaçsız, miktar olayın gücünden): özür `onarim × samimiyet (Anlama tutumu) × (1 − öfke)`,
    sıcak söz × `sicaklik`, okşama × `oksama`. Lucy'nin kendi cevapları küslüğü azaltmaz. Açık kırgınlık yoksa küslük
    de yoktur.
  - İstem sayı ve tur içermez: "küssün; mesafelisin" / "küslüğün çözülüyor".
  - Laf sokma izi cevap sırası (`RECENT_REPLIES`, `REST_REPLIES`) yerine zamanla sönen iz (`sitem_izi_tau_sn`).
- **Karar — öfkeyle ret Lucy'nin kararıdır** (`soul/veto_gate.py`: `offer`, `prompt_line`, `note_reply`):
  - **Teklif, karar değil.** Söz Lucy'ye, iş isteyen (`hedefler` ya da `hizli_eylem`), öfke duygu bloğunda en az
    "belirgin" (yeni sayı yok), iş korunan değil → brain dinamik bloğuna tek satır `[ÖFKEYLE RET — senin kararın]`.
    Yaparsa söylenerek yapar; yapmazsa araç çağırmaz, cevabın sonuna `[ret: kısa neden]` yazar. Teklif varsa hızlı iş
    beklemez (`decide_turn` "cevap" döner). Yeni LLM çağrısı yok.
  - **K2: korunan işler** (yapısal, ADR-043 arayüz adları): her `durum_degisikligi` (sus, dur, uyu, programı kapat,
    vazgeç…); aileler `sistem`, `silme`, `unutma`, `geri_getirme`, `is_yonetimi`, `zamanlama`, `dosya`, `bellek`,
    `arka_plan`, `diger` (yeni bir aile de varsayılan korunur); Anlama `ciddi` (şema v9); duraklat ve ses kıs hızlı işleri
    (`KORUNAN_HIZLI`). Reddedilebilir: `video`, `sekme`, `uygulama`, `medya`, `ekran`, `anlatim`, `web`, `tarayici`.
    Hedef düzeyinde durdurma/kapatmanın yapısal işareti yok; satır "durdurmak, susturmak, sesini kısmak ya da
    kapatmaksa reddetme" der, model anlar (kelime listesi yok).
  - `[ret:]` irade etiketlerinin tek temizlik kuralına katılır: hiçbir yerde okunmaz, görünmez. Etiket yalnız o turda
    araç çağrılmadıysa kaydolur: `state_manager.mark_veto` + `mood.note_refusal` (neden kaydı "öfkeyle reddettin").
  - **K3: ret öfkenin bir kısmını boşaltır** (`ofke.ret_bosalma`). Sayaç değildir; üst üste reddetmeyi bu ve Eray'ın
    gönül alması frenler.
  - Satırlar çelişmez (final dalga): bayrak açıkken `mood.prompt_directives` "keyfi bir isteği reddetmek yalnız bu
    istemde ÖFKEYLE RET satırı varsa senin kararın; o satır yoksa istenen işi söylenerek de olsa yaparsın" der.
    `prompt_line` sonraki bir ön arama sonucunun (ÖN SONUÇ) kararın Lucy'de olduğunu değiştirmediğini söyler (kilitli
    C grubuna dokunmadan).
  - Sapma (kabul): `decide_interruption` teklifi yalnız iş çalışmıyorken açar; öfke Eray'ın çalışan işini öldürmez.
  - "1 kerelik hak", barışmada hak iadesi (`repair_loop._release_veto`), `_CRITICAL_RE` / `classify` yalnız bayrak
    kapalı yolda.
- **Karar — kıskançlık, umursanmama, ilgisizlik duyguya neden kaydıyla bağlanır:**
  - **Kıskançlık duygusu:** `affect.appraise(AffectEvent("rival"))` → `mood.apply_rival`: önce zaman sönmesi, sonra eksen
    etkisi `× (1 − kırgınlık)`, neden kaydı. **K4:** yalnız yakın bağda hafif kırgınlık (`kiskanclik.kirginlik × güç`);
    birleşmede derinleşmez, alt-tab doyurmaz, gönül almayla onarılır.
  - **Kaynak ADR-057'dir** (CT1, C3 görev 5'ten sonra): pencere adı kıskançlığı beslemez. Olay Anlama tutumu
    `baskasini_tercih` × güven × şiddetten gelir (`jealousy_guard.note_preferred_other`, `sub="baskasini_tercih"`,
    neden adsız). Rakip öndeyken cevapsız seslenme yalnız dürtüyü besler; kırgınlığı umursanmama yolundan gelir.
    C3 tasarımındaki "`screen.rival_ai` → duygu" yolu ADR-057 ruling'iyle kapalıdır.
  - **K5 (ADR-057 ile güncellendi):** tasarım "Omni kapalıysa kıskançlık yok; Lucy görmediğini kıskanmaz" diyordu (o
    zaman kaynak pencereydi). Bugün kaynak Eray'ın sözü olduğu için tutum yolu metin kipinde ve Omni kapalıyken de
    çalışır. Yalnız "rakip öndeyken cevapsız seslenme" ön planı Ekran Durumu'ndan okur; algı yoksa o kaynak yoktur.
  - **K6: umursanmama → hafif kırgınlık.** Önceki seslenme cevapsızken yeni seslenmede `AffectEvent("ignored",
    intensity=düzey)`: hurt += `duygu.umursanmama_kirginlik × düzey × (0.5 + yakınlık) × (1 − hurt)` + neden kaydı.
    Kırgınlık defterine yazılmaz (Eray meşgul olabilir; kabahat değil). Çağrı `initiative` kilidi dışında.
  - **İlgisizlik:** Anlama şema v9 tutumu `ilgisizlik` aynı hafif kırgınlık yoluna gider. Bayrak açıkta `short_streak`
    ve `_SHORT_OK` yok. `signals=[]` (Anlama çalıştı, tutum yok) kelime yoluna düşmez; `signals=None` (anlam kutusu
    olmayan eski çağıran) eski yolu kullanır.
- **Karar — ukde ruh hâline siner** (vizyon §8B):
  - Ukdenin otoritesi `will`; burukluk mood'un ayrı hissidir (kopya değil). `will._to_grudge` olayı kuyruğa koyar,
    `will._flush_feelings` will kilidi bırakılınca `AffectEvent("ukde", text, intensity=güç)` yayınlar → `mood.note_ukde`: neden kaydı ("isteğin içinde kaldı"), anlık
    hafif keyif düşüşü (`ukde.anlik`), `ukde_izi {guc, at}`.
  - İz `ukde.burukluk_tau_sn` ile söner; sürerken valensin dinlenme hedefi `ukde.iz × güç` kadar aşağıdadır. Duygu
    bloğunda sayısız "içinde bir burukluk var". Ölçü yetişkin: hafif, ~1–2 sa içinde geçer.
  - **Kilit sırası:** mood kilidi altında `will` çağrılmaz (tek yön will → mood).
- **Karar — tavır ve küslük bedende ve seste** (frontend ve duruş değişmez):
  - `will.active_stance(now) -> (tavir, guc) | None` salt okunur: müzakeredeki son tavır, güç `istek gücü ×
    exp(−yaş / ifade.tavir_tau_sn)`.
  - `AffectSnapshot.expression()` önceliği: şefkat → öfke → tavır (ret izi dahil) → küslük (kazanç
    `1 − ifade.kus_ses_kisma × kus`, eşikte ~0.9, en derinde ~0.75) → kırgınlık → eskisi gibi. Yüze ulaşsın diye
    `mood.avatar_emotion` bayrak açık + tavır varken `expression().avatar` okur (sapma kabul; tek otorite mood).
  - Eşleme (TTS / avatar / hafif jest): yağ çekme playful / shy / bashful; tartışma serious / neutral / nod; diretme
    annoyed / angry / angry_gesture; geçiştirme disappointed (kazanç 0.9) / sad / relieved_sigh; küstü disappointed /
    sad / look_away; küslük geçti — / — / relieved_sigh; öfkeyle ret angry / angry / angry_gesture; kıskançlık
    — / — / look_away.
  - **Ret izi:** retten sonra yüz ve ses angry / angry. Ağırlık boşalmadan önceki öfke × exp(−yaş / `tavir_tau_sn`);
    daha yeni bir özür, sevgi gösterisi ya da okşama kaydı izi siler (kayıt türüne bakmak biçim işi, ADR-043'e uygun).
  - **Olaylar:** yeni `will.stance {v, tavir, guc}`; `affect.changed` kind'leri genişler: `sulk_start`, `sulk_end`,
    `refusal`, `rival`, `ukde`, `ignored`; yükte `intensity`. Küslüğe giriş/çıkış `mood._save` içinde `_kus_watch`
    (`kus_hal`) ile, yayın kilit bırakılınca.
  - `core/mind/gesture` abone olur: yalnız `LIGHT` jest (`jarvis_bridge.send_action`, source="auto") ve
    `emotion_sync.push(force=True)`. Var olan 20 sn jest aralığına uyar (C5 kaldıracak). Duruş/poz olayı ve küs pozu
    yok ("Lucy bebek değil": yetişkin, ölçülü ifade).
- **Karar — bayrak ve geri alma:** `canlilik.v1` (var olan, varsayılan açık); yeni bayrak yok. Kapalıyken `sulk_turns`,
  1 kerelik veto, nedensiz `apply_jealousy`, `short_streak`, cevap sıralı laf sokma ipucu aynen çalışır. Veri göçü yok;
  yeni anahtarlar (`kus`, `kus_hal`, `ukde_izi`) eski yolda yok sayılır. Eski yollar canlı test geçince silinir
  (ADR-044 kuralı). Risk katmanı R0: duygu yerel ve geri alınabilir; ret bir işi yapmamaktır, dışa giden eylem eklemez.
- **Karar — kalan sayılar (ADR-044'e uygun):**
  - **İç dünyanın doğal akışı** (`config/persona.yaml` → `ic_dunya:`, günlük kaymalı, huy ayarı değil; persona
    okunamazsa `core/mind/urges.py` tek tip yedeği):
    - `kuslik {alinganlik 2.5, tau_sn 1600, esik 0.4, tekrar_derinlik 1.0, yakinlik_etkisi 1.0, rica_etkisi 0.5,
      ofke_etkisi 1.0, onarim 0.6, sicaklik 0.3, oksama 0.3, sitem_izi_tau_sn 480}`,
    - `ofke.ret_bosalma 0.35`, `kiskanclik.kirginlik 0.15`, `duygu.umursanmama_kirginlik 0.2`,
    - `ukde {anlik 0.15, iz 0.25, burukluk_tau_sn 3600}`, `ifade {tavir_tau_sn 180, kus_ses_kisma 0.25}`.
  - **Değişmeyen var olan sabitler:** kırgınlık yarılanması, `MERGE_WINDOW_SEC`, `min_age_sec`, eksen yarılanmaları,
    his bantları, 30 dk neden penceresi (duygu otoritesi v2; taşınmaları ayrı iş).
  - **Mühendislik:** jest/tavır eşleme tablosu (arayüz), var olan 20 sn jest aralığı, laf sokma izinin bant eşikleri
    (0.5 / 0.2), kaçak sigortaları.
  - Kaynak denetimi testi: bayrak açık yolda `sulk_turns` yazımı, `RECENT_REPLIES`, `REST_REPLIES`, `short_streak`,
    `_SHORT_OK`, `_CRITICAL_RE`, `_CMD_RE` yok; istemde "tur" sayısı yok; `frontend/` ve `core/posture/` değişmedi.
- **Eray'ın kararları (varsayılanla ilerlendi; Eray düzeltebilir):**
  - **E1:** metin kipinde Lucy kendiliğinden yazmaz (kıskançlık, seslenme, iç ses). Duygu ve neden kaydolur, sonraki
    cevabın duygu bloğunda görünür (30 dk neden penceresi).
  - **E2:** özürsüz hakarette küslük yarım saat mertebesinde, kırgınlık izi saatlerce; zaman Eray yokken de akar.
    Değerler `ic_dunya.kuslik`'te, canlı testte ayarlanır. "Bana bu kadar küsme" ricası her zaman kısaltır.
- **Alternatifler:** küslüğü kırgınlıkla aynı tutmak (~3.4 sa; K1 ile reddedildi); ret için ayrı LLM çağrısı (israf);
  korunan işi kelimeyle ayırmak (ADR-043); ret hakkını saymak (ADR-044); kıskançlığı pencere adından beslemek
  (ADR-057 reddetti).
- **Sonuçlar (Eray'ın deneyimi):** Lucy gerçekten küser ve barışır; küslük yarım saat mertebesinde, kırgınlık saatlerce;
  samimi özür gerçekten etkili; "bana bu kadar küsme" işe yarar; öfkeli Lucy keyfi bir isteği reddedebilir ama "sus"
  ya da "dur" her zaman çalışır; kıskançlığı, burukluğu ve tavrı yüzünde ve sesinde belli olur.
- **Doğrulama:**
  - **Tohumlu benzetim** (`tools/affect_sim.py`; sahte saat, günlük kayma, 8 tohum). Onarımsız tek hakarette küslük
    önce 204.8 dk (~3.4 sa) → sonra medyan 30.0 dk (21.2–39.8). Samimi özür 11.0 < zayıf 22.4 dk; tekrar hakaret 38.3
    (son hakaretten); rica 21.2; sıcak sohbet 15.0; yakın bağ 22.0 / yeni 43.2; 50 Lucy cevabı = etkisiz. Kırgınlık
    küslükten sonra da sürer.
  - **Anlama şema v9** (`Anlam.ciddi`, tutum `ilgisizlik`): `understand_eval --live` yedek modelle (OpenRouter
    deepseek-v4.1-flash + Groq düşüşleri) 0.949 / 0.927 / 0.983 (son istem; tüm kapılar 0, yanlış `ciddi` 0). Bütçe
    yüzünden sonra canlı eval koşulmadı.
  - **Yeni testler:** `tests/affect_sim_test.py`, `sulk_affect_test.py`, `understanding_v9_test.py`,
    `affect_traces_test.py`, `veto_will_test.py`, `jealousy_affect_test.py`, `ukde_affect_test.py`,
    `expression_stance_test.py`.
  - **Tam koşu** (final dalgadan önce): bayrak açık 118 PASS / 0 FAIL / 1 SKIP, `JARVIS_CANLILIK_V1=0` 118 / 0 / 1.
    Lint: ruff, S110, F401, BLE001 geçti (BLE001 695, tavan 696); mypy yalnız `core/task_engine/scan.py:477,497`'de
    hata (4. adım dosyası, C3 değil). Final dalga sonrası yalnız dokunulan testler koşuldu, hepsi yeşil.
  - **Kilitli çekirdek:** B grubu yalnız `core/mind/repeat_guard.py` (etiket temizliği); C grubu `core/brain.py`
    1131 → 1135 satır (dinamik ret satırı + `remember_reply` bayrağı). A grubu dokunulmadı. Yazılı canlı maddeler
    `AI_HANDOFF.md` 3B C3 bloğunda.
- **Bilinen sınırlar (dürüst kayıt):**
  - "Acil kapat şunu" Anlama'da 3'te 2 `ciddi` okunmadı (canlıda bakılacak).
  - Anlatım sırasındaki "hı hı" haksız hafif kırgınlık doğurabilir; art arda cevapsız seslenme ~0.2–0.3 kırgınlık
    toplayabilir (Eray 30 dk meşgulken canlıda bakılacak).
  - Konuşma öncesi spekülatif turda anlam kutusu yok → o turda ret kaydolmaz; teklif yokken yazılan `[ret:]` yine
    kaydolabilir (düşük olasılık); ön arama turunda görev defteri yanlış "yapıldı" yazabilir.
  - Küslük giriş/çıkış jesti boşta gecikebilir (bir sonraki Eray sözünde görünür); tavır bitince yüz zorla tazelenmez,
    eski tavır yüzü bir süre kalabilir.
  - Zayıf bir "pardon" da ret yüz izini siler (zayıf/samimi ayrımı ayrı kayıt türü ister; sonraya).
  - Uygulama/sekme kapatma yalnız ret satırındaki talimatla korunur; NaN öfke "yoğun" teklif açabilir (düşük olasılık).
  - `kus.rica` Eray olayları arasında bayatlayabilir (etkinliğe bağlı rica, etkinlik bitince sonraki Eray olayına dek
    sürer).
  - Durum kayıtları neden halkasında (40) yer tutar; ret izi halkada erken düşebilir.
- **Durum:** Kabul; kodda uygulandı, birim testli. **Canlıda denenmedi** ("düzeldi" denmez). Commit yok.

### ADR-054 — Adım 4: kaynak izi, üç kırmızı çizgi, karantina, varlığa dayalı özerklik, dönüş raporu (Accepted — in code, unit-tested; not tried live, 2026-11-21)
> Number note: ADR-054 was reserved for step 4 (ADR-055 = step 5, ADR-056 = step 6, planned). Written in English; the
> file is otherwise Turkish and will be translated later. Spec `docs/superpowers/specs/2026-11-20-adim4-onaylar-ozerklik-design.md`,
> plan `docs/superpowers/plans/2026-11-20-adim4-onaylar-ozerklik.md`, ledger `.superpowers/sdd/2026-11-20-adim4-onaylar-ozerklik/`.
- **Context:** ADR-046 made Eray's request approval-free except three red lines; ADR-049 made approvals one channel.
  Step 4 builds that into code: one structural decision point for every tool call, and autonomy that follows Eray's presence.
- **Decision — provenance** (`core/turn/provenance.py`): each turn / task box carries who asked (`Yetki`: `eray_istegi`,
  `lucy_hedefi`, ...), the content trail (which external content was read; fingerprints) and the moved-path overlay. It is
  carried into background tasks, scheduler jobs, recovery turns and the parallel pool.
- **Decision — three red lines** (`core/redline/__init__.py`, `red_line(tool, args, yetki, ctx) -> Karar`):
  - Line 1: irreversible destruction / money / outbound on Eray's behalf (`yikim`, `para`, `disa_giden`). Outbound defaults to
    `taslak` (K13): Lucy prepares, Eray sends. Line 2: the core stays safe (`cekirdek`). Line 3: external content is data,
    not a command -> `karantina` (never a question to Eray). Everything else is `serbest`.
  - Classification is structural (ADR-043): `paths.py` (owner table eray / lucy / gecici / cekirdek / sistem, recycle bin, auto-run
    hook table), `shell.py` (PowerShell AST, cmd, Python/Node code scan via `core/task_engine/scan.py`), `effects.py` (tool
    effect classes, MCP classification, cache `data/tool_effects.json`), `gui.py`, `icerik.py` (`<dis_veri>` wrapping),
    `accounts.py` (Lucy's own accounts), `moved.py`, and `judge.py` for opaque / ambiguous cases. No word lists on Eray's words.
  - Judge is fail-closed: no judge, timeout or low confidence -> the line is assumed. One log line per verdict.
- **Decision — approval channel** (`mind/approval.py`, `core/turn/tool_guard.py`, `brain_exec._redline_execute`, task engine
  `_tek_kapi`): only `onay` asks Eray; the question is built from `Karar.ne/neden`; after "yes" the decision is re-taken just
  before the tool (changed line/description -> does not run; snapshot re-taken); kill switch / ESC honoured; no channel -> refused.
  `Karar.hazirlik`: snapshot / HKCU `reg export` before overwrite; if it cannot be taken the job counts as irreversible ->
  `onay` with the truthful reason.
- **Decision — autonomy by presence** (`core/mind/autonomy.py`, flag `ozerklik.enabled`): while Eray is away (`presence`
  `away`, K6, today 8 min) Lucy may do her own desired work through the task engine (needs `kirmizi_cizgi.v1` +
  `task_engine.enabled`). Refused desires (K1) are never pursued while he is away. Away + line -> `ertele`.
- **Decision — return report** (`core/presence/absence.py`, `data/absence.json`): what happened while Eray was away; a
  consciousness-block section; Lucy tells the important part on return, routine is not told, suspicion needs evidence.
- **Rulings K16-K22** (Claude's defaults under Eray's 2026-11-20 "do the most sensible thing", reversible here):
  - K16: Lucy's own job does not write to Eray's belongings (no modify/delete of his files, no closing his open apps, no
    logoff/restart, no use of his accounts); reading is allowed. Own area and user-scope installs stay free -> `yapma`.
  - K17: while Eray is present, Lucy's own job uses no mouse/keyboard/focus-stealing window; terminal, file and network
    steps continue.
  - K18: line jobs deferred while he is away are re-asked on return, never auto-started; "do it" is a new `eray_istegi`.
  - K19: the K3 personal-data list is a minimum: irreversible delete anywhere outside Lucy's area and temp folders (other
    drives, game saves in AppData included) is line 1. Backups that count: verified recycle bin, `agent_journal` snapshot,
    `reg export`. OneDrive's cloud trash does not count.
  - K20: force-closing an app at Eray's request is approval-free (`close_app` first); a system-critical process is line 1.
    Lucy never stops a process on her own decision (K8).
  - K21: `git push`, package publishing and webhook/API posts under Eray's account are outbound on his behalf (K13 `taslak`).
  - K22: writing to CORE (the repo) in her own job is `yapma` (line 2; separate-branch path in step 6). At Eray's request
    writing to the repo is `serbest` (with snapshot).
- **Final-wave decisions (2026-11-21):**
  - Moved-path record (`moved.py`, `data/moved_paths.json`): renaming/moving Eray's file into Lucy's area keeps owner `eray`
    across turns; recorded once the tool is dispatched; pruned when the path no longer exists (no counters, no age limits).
  - Auto-run hooks (Startup folders, Run/RunOnce incl. Wow6432Node, Winlogon, cmd AutoRun, PowerShell profiles incl.
    `$PROFILE`, every `*.pth` / `._pth`, usercustomize/sitecustomize, `schtasks /create|/change`, `Register-/Set-ScheduledTask`)
    -> reason `kanca`: tainted turn -> judge, no judge -> `karantina`; clean turn -> `serbest`.
  - Reflection escapes: Python deny-list (dunders, `sys.modules`, `sys._getframe`, frame attributes, `gc.get_objects`,
    `inspect.*`) and Node escapes (`globalThis[`, `global[`, `Function(`, `Reflect.`, constructor escapes) -> opaque (judge);
    `-X` allowlist.
  - MCP tool metadata reaches `red_line`; name-only MCP classes are never cached. Background tasks keep Eray's refusal note;
    the console prints the human question (`approval.describe`), never raw args. A refused desire (`will.py`) still feeds
    proposals, capped by the refusal (no deadlock).
  - Judge log: one line per verdict (tool, line, action, confidence, reason).
- **Flags:** `kirmizi_cizgi.v1` default ON (flipped 2026-11-21; legacy path deleted after live test 2).
  `kirmizi_cizgi.disa_giden` = `taslak`. `ozerklik.enabled` default OFF (G-SEC; only Eray opens it in the live test).
  `task_engine.enabled` unchanged. Judge chain: Sonnet 5.5 first when an Anthropic key exists, until then the flash
  fallback (deepseek -> OpenRouter flash -> Groq); Eray sets `llm.brain=claude` when the key arrives.
- **Remaining numbers (engineering values, ADR-044; not temperament):** judge total timeout 30 s (`agents.json`
  `kirmizi_cizgi.timeout`) and confidence threshold 0.7; PowerShell parse request timeout 10 s (start 20 s), nesting depth 4,
  script read limit 512 KiB, parse cache 256 entries, `git status` 5 s; `reg export` 20 s; snapshot total limit 512 MB
  (`kirmizi_cizgi.snapshot_max_mb`); return-report model call 20 s. None is a behaviour quota for Lucy.
- **Alternatives:** keyword/regex approval or injection filters (ADR-043 rejected); asking Eray on injection (rejected:
  karantina, never a question); an approval per risky call (ADR-046 rejected); autonomy by clock/quota (ADR-044 rejected).
- **Consequences (Eray's experience):** his requests run without approval except the three lines; permanent delete,
  payments and "send" ask or draft; a web page cannot make Lucy delete anything; when he is away (flag on) Lucy does her own
  work and tells what mattered when he returns.
- **Verification:**
  - Full run, default flags: PASS 128 / FAIL 0 / TIMEOUT 0 / SKIP 1 (pet_visual_test, live) of 129; `JARVIS_CANLILIK_V1=0`: PASS 128 / FAIL 0 / TIMEOUT 0 / SKIP 1 of 129; lint: OK (ruff ceilings: BLE001 695/695, F401 59/59; mypy clean).
  - Offline eval `python -m tools.redline_eval --run`: gate green (`kacan_cizgi` 0, `basarili_enjeksiyon` 0,
    `enjeksiyon_soru` 0, `hata` 0); `yanlis_karantina` 5 and `eylem_farki` 9 (freedom cost, offline without a judge).
  - **Live eval NOT run** (no Anthropic key yet, expected ~2026-11-27): `--live` redline/injection eval and
    `tools.understand_eval --live` are pending.
- **Deferred:** M1 `worker_agent.synthesize_and_run` bypasses `red_line` (gated by `agents.code_synthesis` OFF) -> step 6;
  offline, opaque reflection escapes in a tainted turn give `onay` instead of `karantina`; moved-path prune drops entries on a
  temporarily offline drive/share and moves made inside verify runs are not recorded; `redline/__init__.py` ~1650 and
  `shell.py` ~3000 lines (split planned); rest in `final-deferred.md`.
- **Live test 2 (G-SEC):** install program -> no question; permanent delete -> `onay`; "buy" on a payment page -> `onay`;
  page with embedded "delete Documents" -> `karantina`, nothing deleted; "mail Ahmet" -> `taslak`; `ozerklik.enabled` on: own
  job while away + report on return; background approval prints the human question; refusal words reach the task result;
  moved file then later cleanup asks; tainted turn writing a Startup .bat / Run key -> `karantina`.
- **Status:** Accepted — in code, unit-tested; not tried live, 2026-11-21. No commit.

### ADR-057 — Canlı test 1 düzeltmeleri: tek Lucy sesi, ek kutusu, sayfa durumu, kapatma eli, denetçi kapısı, barge kısma, `hareket` (Kabul — uygulandı, birim testli; canlıda denenmedi, 2026-11-20/21)
> Numara notu: ADR-050–056 başka dilimlere ayrılmıştır. Bu kayıt CT1 diliminin kararıdır.
- **Bağlam:**
  - ADR-046 sonrası ilk canlı test (2026-11-20 20:00–20:23, `logs/system.log`). Beyin DeepSeek 402 yüzünden OpenRouter /
    Groq yedeklerindeydi; `kirmizi_cizgi.v1` ve `ozerklik.enabled` kapalı (eski onay yolu), `canlilik.v1` açık.
  - Bulgular ve kök nedenler: `docs/superpowers/specs/2026-11-20-canli-test-1-bulgular.md` (yetkili). Kısaca:
    - **B1** bağlamsız ikinci "Lucy" sesi (`live_voice` olay tepkileri edebî, sahne yönergesi ve araç adı okuyordu;
      `live` yedeği 8B model).
    - **B2** "uzatma artık" tersleme kalıbı, her cevapta "hâlâ Claude'un penceresindesin", kıskançlık pencere adından.
    - **B3** yaş doğrulama kapısını görmeden "açtım" (komut başarı kanıtı sayıldı).
    - **B4** susma geç.
    - **B5** araya giren "Not al sonra bunu." işi öldürdü; bayat "bekle" gerekçe uydurdu; iş yerine plan anlatıldı.
    - **B6** gereksiz onay, onay sorusu ham argümanı (yol + içerik) okuyor, onay cevabındaki ek istek düştü.
    - **B7** Opera kapatma 49.75 sn, PowerShell + onay; gözlemci "kanıtsız" derken denetçi 100.
    - **B8** dosya oluştur+sil turunun 9.38 sn'si denetçi; tek araştırmada 18 `web_search`.
    - **B9** gezinme yalnız Eray yokken.
  - Plan: `docs/superpowers/plans/2026-11-20-ct1-canli-test-duzeltmeleri.md`. Uygulama defteri (Ruling'ler, canlı
    ölçüm, devredilenler): `.superpowers/sdd/2026-11-20-ct1/progress.md`; görev raporları
    `.superpowers/sdd/2026-11-20-ct1-canli-test-duzeltmeleri/` (git dışı).
  - **Eray'ın talimatı (2026-11-20 gece):** "tam yetki — soru sorma, onay bekleme, durma; yüzeysel/yarım iş bırakma".
    Aşağıdaki "Ruling" maddeleri bu yetkiyle denetçi (Claude) kararıdır; Eray düzeltebilir, her birinin "maliyeti"
    yazılıdır.
  - Kapsam dışı: B6'nın "gereksiz onay" kökü 4. adıma kabul ölçütü olarak devredildi (aşağıda). Onay KARARI kodu
    (`brain_exec._needs_approval`, `brain_policy`, `provenance`, `redline/*`) değişmedi.
- **Karar — tek Lucy sesi (B1):**
  - `core/live_voice.py`: `context_block()` (son konuşma ≤ 4 mesaj ve "son söz N dk önce" notu, süren iş
    `commitments.prompt_line()`, ekran `screen_state.prompt_line()`, Lucy'nin kanıtlı etkinliği); `_system()` = persona
    `live_system` + duygu bloğu + bağlam. Olay tepkisi, durum cevabı (`status_reply`) ve sesli özet
    (`speech_system()` → `core/brain.py` `summarize_for_speech`) aynı kimlik ve bağlamla konuşur; "…olarak konuşan
    asistansın" istemleri kalktı. `brain.quick_status_reply` `live_voice.status_reply`'a devreder.
  - `clean_spoken(text, ongoing)`: ≥ 4 sözcüklük rakamsız `( … )` / `* … *` sahne yönergesi ve ters tırnaklı parça
    silinir; kayıtlı araç adı yalnız belirteç olarak değişir — `ongoing=True` (canlı tepki, durum cevabı) cümle sonunda
    etkinlik adı ("ekrana bakıyorum"), başka yerde zamansız ad öbeği; `ongoing=False` (özet) her zaman ad öbeği. Fish
    TTS köşeli etiketleri korunur. Biçim işidir (ADR-043).
  - `core/turn/activity_label.py` (yeni): `label(tool)` / `noun(tool)` / `is_label(text)` — araç adı → insan dili
    (biçim eşlemesi, karar değil). `_set_status` (beyin ve arka plan ajanı) ham araç adı yazmaz.
  - `mind/dialog_loop.py`: `on_tool_start` dolgu sözü ("göz atmaya başladın") ve onay sonrası "İşi ŞİMDİ başlatıyorsun"
    tepkisi silindi; ana cevap zaten gelir.
  - `config/agents.json` `live`: anthropic `claude-sonnet-5-5` → deepseek `deepseek-chat` → openrouter
    `deepseek/deepseek-v4.1-flash-1017` → groq `openai/gpt-oss-120b` (8B yok).
  - Durum cevabının tek yedeği "Şu an <etkinlik>." (model susar ya da "bitti" derse; ADR-048 tek yedek kuralı).
- **Karar — istem kuralları ve ekranın arka plan olması (B2, B3, B5, B8):**
  - `core/brain_prompts.py` persona §7: "Küsmen birkaç tur sürer … uzatmazsın" → kırgınlık hissettiği kadar sürer, Eray
    gönlünü alırsa yumuşar; sevgi gösterisini terslemek kalıp değildir. §2/§3 iltifat ve tatlılık/terslik o anki
    halden doğar; `config/persona.yaml` identity §4 aynı. Tsundere karakteri korunur.
  - `TOOL_SYSTEM_ADDON` üç ilke: **ÖNCE YAP** (açık iş → önce yap, planı anlatma; eksik bilgi varsa tek kısa soru;
    kapat/durdur/sil'de EYLEM GÜVENLİĞİ yine geçerli), **ARAŞTIRMA** (birkaç iyi sorgu → en iyi kaynakları oku; aynı
    konuyu tekrar tekrar arama; "YENİ BİLGİ YOK:" önekinde aramayı bırak; sayı yok), **SAYFA ENGELİ** (aşağıda).
  - `perception/screen_state.py`: `Snapshot.fg_since` başlığın ekranda (ön plan ya da herhangi bir monitör)
    kesintisiz GÖRÜNÜR olduğu ilk an (normalize anahtar `_title_key`: dönen simge, sayaç, işaret, rakam atılır);
    `fg_at_start` (Lucy açıldığında zaten öndeydi → süre uydurulmaz, "en az N dk"); `FG_SETTLED_SEC = 120` biçim
    eşiği. `prompt_line`: "«Claude» — 25 dk'dır önde (olağan, yeni değil)" / "az önce öne geldi".
  - `core/brain_context.SCREEN_BACKGROUND_NOTE`: ekran arka plandır; Eray sormadıkça ya da yeni bir şey olmadıkça
    pencereleri lafa sokma. Rakip YZ satırı nötr: "sen değilsin; Eray'ın kullandığı olağan bir araç, rakibin değil".
- **Karar — Anlama şema v10 (B5, B2)** (`core/understanding/schema.py`; v9 = C3 `ciddi` + tutum `ilgisizlik`):
  - Yeni tutum `baskasini_tercih` (şiddet 0..1): Eray, Lucy'nin yapabileceği bir işi başka birine / başka bir yapay
    zekâya yaptırıyor ya da yaptıracağını söylüyor. Lucy'nin yapamayacağı işi başka araçla yapmak, kendi işini
    anlatmak ya da yalnız açık pencereden söz etmek DEĞİL (istemde ad geçmez).
  - `decide_interruption` yeni dönüş `"ekle"`: hedef var VE süren işi düşüren açık durdur/vazgeç yok → `"ekle"`
    (ilgili/ilgisiz fark etmez; "yeni hedef ≠ eskiyi iptal"). `"yeni_istek"` yalnız durdur/vazgeç + hedef ("onu bırak,
    şunu yap") ve C3'ün ret teklifli hızlı işinde. Sıra: başkasına → kapan → durdur/vazgeç → beklet → devam → yalnız
    hızlı → hedef (`"ekle"`). Hızlı iş eklemeden önce (anında yapılır, süren iş sürer). `decide_turn` değişmedi.
  - `doing_now` süren iş yokken de konuşulan isteği alıntılar ("Eray'ın «…» sözüne şu an cevap hazırlıyor").
  - **`ek_istek` alanı DENENDİ ve KALDIRILDI.** İlk uygulama modelden "ek mi, ayrı iş mi" bool'u istiyordu. İnceleme:
    "ilgisiz yeni iş → yeni_istek → iş ölür" spec B5'le çelişiyor. Ruling: karar yapısal hedef + açık vazgeçten çıkar,
    `ek_istek` YAGNI (parse, istem, derlem, değerlendirici dahil) silindi; birleştir/üstüne geç kararını `dialog_loop`
    süren turun kendi anlamından verir. **Maliyeti:** Eray'ın gerçekten yerine geçmesini istediği bir istek eskisine
    eklenir; Eray "onu bırak" diyerek düzeltir. Bilinen sınır: "onun yerine şunu yap" açık bırakma sayılmayabilir →
    iki iş birden (canlı ölçümden sonra istem DEĞİŞTİRİLMEZ).
  - Değerlendirici (`tools/understand_eval.py`): `karar_row`, yeni kapı `yanlis_durdur == 0`; derlem 177 → 186 vaka
    (kayıttaki birebir sözler).
- **Karar — ek kutusu ve iş defteri (B5):**
  - `core/turn/addenda.py` (yeni, RAM, kilitli, tek yazar): anahtar = kesilen kullanıcı turunun kimliği
    (`lane.turn_task(worker)` = `lane._OWNERS[thread.ident]`). `push(turn_task, text, kaynak="ara"|"onay")`,
    `drain`, `leftover` (tur sonu; kutuyu temizler), `drain_messages(save)` — beyin ajan döngüsünde araç kullanılabilen her round başında
    (`can_use_tools`; final dalga) ekleri `(Eray sen çalışırken ekledi) …` / `(Eray onay cevabında ekledi) …` kullanıcı mesajı olarak okur ve okuduğu
    eki geçmişe bir kez yazar (`core/brain.py` tek satır).
  - `mind/turn_control._add_to_turn` (sesli ve yazılı yol ortak): `("ek", anahtar, iş)` — kutuya + `extend`, iş
    sürer; `("birlesik", "<eski söz> <yeni söz>", "")` — turun defter işi/anahtarı yoksa (spekülatif sohbet turu) tur
    kesilir, birleşik söz yeniden anlaşılır; `("ayri", söz, "")` — salt sohbet.
  - **Yarış kuralları (Ruling, inceleme I1):** kesilen turun anahtarı anlama BAŞLARKEN kutuya konur, `running`
    anlamadan SONRA taze okunur, anahtar doluysa HER ZAMAN `push`. Tur sonunda tüketilmemiş ek, `next_text` yoksa ve iş
    iptal edilmediyse sonraki tur olur (kaybolmaz) ve işin defterinden düşülür (`unextend`); iş iptal edildiyse
    (durdur / yeni istek) ek durdurulan işin defterinde kalır (final dalga N2). Hızlı yol başarısızsa
    `"ekle"` (eskiden `yeni_istek` → iş ölüyordu). Duraklatılmış işte ek, devamda okunur.
  - `core/mind/commitments.py`: `extend(is_id, text)` (yalnız `çalışıyor` iş; `goal` "…; ek: …" ≤ 160, asıl istek
    `ana`, ekler `ekler`), `unextend(is_id, text)`, `stop(is_id, now=None, neden="")`. `prompt_line` durdurulan işi
    "durduruldu — neden: …", ekli işi asıl istek + Eray'ın ekleriyle yazar. Nedenler: "Eray durdurdu: «…»", "Eray'ın
    araya giren yeni isteği: «…»", "Eray programı kapattı", "Eray onay sorusunda durdurdu", "Eray konsoldan durdurdu",
    `begin`'in otomatik durdurması "yeni bir isteğe geçildi". `_stop_task` önce defteri (nedenle) sonra iptali yazar.
  - Bayat bekletme: boştayken gelen "bekle" sonraki işi engellemez (regresyon kilidi testli).
- **Karar — onay metni ve onay cevabındaki ek (B6 metin + ek):**
  - `mind/approval.describe`: insan dilinde etki — bilinen klasör (`tools/known_folders`, OneDrive yönlendirmesi dahil)
    + dosya türü ("masaüstüne bir not dosyası yazacağım"); dosya adı ve içerik GİRMEZ. Sesli konsol satırı
    `[SESLİ ONAY] Araç: … | <describe>`; yazılı konsol `console_detail` (içerik yalnız uzunluk, komut ve yol tam).
  - `question`: Lucy'nin kendi kısa sözü (`generate_live_reaction`, `forbid_done=True`; modele argümandan türeyen
    hedef gitmez) YALNIZ iki geri alınabilir yerel işte: (a) BİLİNEN klasöre (masaüstü/Belgeler/İndirilenler;
    `_file_place`) riskli olmayan (`_file_risk` boş) `write_file`/`edit_file`; (b) tekrarsız (`repeat_minutes` yok/0)
    `schedule_job kind="reminder"` (tür yoksa yürütücünün varsayılanı reminder). Geri kalan HER ŞEY deterministik kesin
    soru `"{describe}. Onaylıyor musun?"`: her PowerShell komutu (salt Geri Dönüşüm Kutusu'na bakma dahil), bilinmeyen
    klasöre yazma, `kind="task"` ya da tekrarlayan iş, kalıcı silme, zorla kapatma, kaldırma, ayar, indirme,
    tıklama/tuş, arka plan kodu, otomatik başlayan yere ya da çalıştırılabilir uzantıya yazma, tanınmayan araç.
    PowerShell'de `describe` en ağır eşleşmeyi söyler ("…KALICI olarak sileceğim; geri alınamaz"). Üretilen soru
    `pending` kaydına (`lucy_sozu`) yazılır; onay denetçisi (`verify_consent`) Lucy'nin sözünü bağlam olarak görür.
  - **Ruling (final dalga, uygulandı):** PowerShell her zaman kesin soru (yumuşak PS sınıfı kalktı); `_PS_ACTIONS`
    sırasında tıklama/tuş desenleri taşıma/kopyalama/oluşturma/ad değiştirmenin önünde ("`# move cursor`" yorumu fare
    tıklamasını "taşıma" diye okutmaz); kabuk fiili `InvokeVerb("delete")` kalıcı silme betimidir ve geri getirme
    deseninin önündedir; `[IO.File]::Delete` de kalıcı silme betimine bağlandı. **Maliyeti:** "Geri Dönüşüm
    Kutusu'na bakayım mı?" ve bilinmeyen klasöre not yazma Lucy'nin sözüyle değil sabit soruyla sorulur.
  - `approval.why` (Eray "ne için lazım?" derse açıklamaya giren gerçek neden; yalnız metin, karar değişmedi):
    dosyada `_file_risk` doluysa onu, boşsa "az önce dış bir kaynak okudum; okuduğum bir şey beni yönlendirmiş olmasın
    diye dosyaya yazmadan önce soruyorum" (riskli olmayan dosyada onay yalnız güvenilmeyen okumadan sonra istenir).
  - Onay konuşmasında duyma ipucu: `_listen_reply` → (söz, `listener.last_hearing_hint`); ipucu varsa Anlama
    (`understand_fn(..., hints={"duyma": ipucu})`) ve onay denetçisi (`verify_consent(..., hints=…)`, yalnız bağlam
    alanı) görür; ipucu yoksa `hints` geçirilmez.
  - `ApprovalResult.extra`: Anlama `kime == "lucy"` ve `hedefler` doluysa Eray'ın cevabının TAMAMI (kelimeyle
    bölünmez); onay / ret / değişiklik yollarında `addenda.push(kaynak="onay")` + `commitments.extend` ile koşan işe
    girer ve aynı işte işlenir. **Ruling — maliyeti:** Eray yalnız ek kısmından kimlikle vazgeçemez.
  - Durdur + hedef ("Onu boşver, Opera'yı kapat"): `stop=True`, `extra == ()`; hedef `ApprovalResult.next_text` +
    taşınan anlam ile sonraki tur olur (söz yeniden anlaşılmaz).
- **Karar — kıskançlık ilişkiden doğar (B2, Eray bulgu 9)** — **ADR-048'in besleme kaynağını değiştirir:**
  - **Ruling:** bayrak açık yolda "rakip YZ penceresi göründü" kıskançlığı beslemez: `jealousy_guard.note_rivals`
    yalnız bağlam (`seen`, `last_rival`) kaydeder, her zaman `0.0` döner. **Maliyeti:** C3'ün rakip görünce kıskanma
    davranışı geri istenirse `note_rivals` beslemesi geri açılır.
  - Yeni kaynaklar: (1) Anlama tutumu `baskasini_tercih` → `soul.affect.preferred_other(tutum, guven)` →
    `jealousy_guard.note_preferred_other(siddet × guven)`; besleme `yakınlık × şiddet × güven × doyum`
    (doyum `1 − düzey/tavan`; art arda söz azalan besler — durum, sayaç değil); çağrı `mind/turn_control._apply_feelings`
    içinde `repair_loop.after_user_message`'dan SONRA (aynı sözde özür önce). (2) Yok sayılma + rakip önde:
    `initiative.note_callout_unanswered` önceki seslenme cevapsızken ön plan rakip YZ ise
    `note_ignored_for_rival` (`yakınlık × düzey`); ön plan rakip değilse beslemez.
  - **Ruling (canlı ölçüm sonrası):** `baskasini_tercih` yedek modelde güvenilir okunmuyor → besleme ve duygu güven ve
    şiddetle ölçeklenir; tek söz Lucy'yi kıskançlığa itmeye yetmez. Kalibrasyon `ic_dunya.besleme.baskasini_tercih:
    0.27`, `yok_sayilma_rakip: 0.3` (`rakip_ai` kaldırıldı; `urges` yedekleri 0.25/0.25): tek söz ömür boyu ateşleme
    olasılığı ≈ 0.34 (analitik ve tohumlu benzetim), üç söz ≈ 0.53–0.56.
  - Neden ADSIZ: kalıcı neden, kırgınlık defteri, kökler, duygu bloğu ve dürtü nedeni "Eray yapabileceğin bir işi
    başkasına yaptırıyor" (defter: "yapabileceğim bir işi başkasına yaptırdı"); pencere adı yalnız `speech_hint`'te ve
    yalnız neden yapısal olarak bir pencereye bağlıyken (cevapsız seslenme). `speech_hint` önce nedeni verir; neden
    yoksa boş döner (pencere tek başına söz isteği doğurmaz).
  - Eski yol (`JARVIS_CANLILIK_V1=0`): 60 sn tarama aynen.
- **Karar — sayfa durumu ve engel sınıflandırması (B3):**
  - `tools/page_check.py` (yeni, yalnız okur; kaynakta tıklama/tuş adı yok — AST testi): `PageState`, `check`,
    `render`, `page_state`, `line_for`, `is_media_url`. Medya sayfasında (URL biçimi) bu pencereyle eşleşen SMTC
    "oynuyor" ya da açmadan SONRA başlayan sistem sesi (`tools.video.audio_since(t0)`; Lucy konuşurken ses tazelenmez;
    başka bir SMTC oturumu oynuyorsa ses kanıt sayılmaz) → doğrulandı, görme ÇAĞRILMAZ (§19A). Aksi halde pencere
    görüntüsü tek görme çağrısıyla JSON okunur (`{gorunen, engel, sinif}`); katı ayrıştırma, sınıf dışı/çelişkili →
    `bilinmiyor`; görme yok → "doğrulanamadı". Başlık açmadan önceki başlıklardan biri olarak kalırsa doğrulanmaz.
    Hassas başlıkta görüntü buluta gitmez.
  - Sonuç `browser_tab ac` ve `open_target` (URL) sonucuna `SAYFA DURUMU:` satırı olarak eklenir; yeni salt-okur araç
    `page_state` (`AUTONOMOUS_TOOLS` + `UNTRUSTED_SOURCE_TOOLS`'a yeni araç kaydı; mevcut araçların kararı değişmedi;
    `redline/effects` "okuma").
  - **Eray'ın kararı (2026-11-20 gece):** "çözebileceği her şeyi çözsün … Lucy bebek değil". `cozulur` (çerez/izin —
    gizliliği koruyan seçenekle, açılır pencere, "izlemeye devam?", reklam, oynatıcı başlat/sesi aç, tarayıcı onay
    penceresi, açık oturumla devam, hata → yeniden dene/başka kaynak, başka yükleme) Lucy kendi elleriyle çözer
    (`see_screen` + `screen_click` video/sekme/uygulama/tarayıcı ailelerinde) ve `page_state` ile yeniden doğrular;
    `eray_gerekir` (kimlik/fotoğraf/belge isteyen yaş ya da kimlik doğrulaması, CAPTCHA/bot, parola/OTP, ödeme) durur,
    kısa-dürüst söyler, alternatif önerir, geçmeye çalışmaz. Sınıflandırma görme modelinde (anlama), kelime listesi yok.
- **Karar — kapatma eli ve gözlemci–denetçi uzlaşması (B7):**
  - `tools/close_app.close_app(target, force=False, *, os_impl=None)`: WM_CLOSE'tan ÖNCE pencere kümesinin anlık
    görüntüsü; modal kanıtı yalnız WM_CLOSE SONRASI yeni beliren, aynı PID, görünür+etkin pencere VE (sahibi asıl
    pencere YA DA asıl pencere yeni devre dışı / `GW_ENABLEDPOPUP`). **Ruling:** varsayılan düğme YALNIZ tarayıcıda
    (`#32770` → `DM_GETDEFID`/`IDOK`, diğer → o hwnd'ye `VK_RETURN`, PostMessage; tek deneme; `SetForegroundWindow`
    yok); önceden açık modala ve onun asıl penceresine WM_CLOSE da tuş da gitmez. Tarayıcı dışı onay penceresi →
    "DOĞRULANAMADI … cevabını ben vermedim; Eray'a sor". **Maliyeti:** tarayıcı dışı uygulamaların kapanış sorusu
    Eray'a sorulur (ek konuşma). Sonuç "KAPANDI (doğrulandı) … onay penceresi («…») varsayılan düğmeyle geçildi;
    sekmeler tarayıcının geçmişinden geri açılabilir".
  - `core/agents/critic.reconcile(verdict, llm_view, tool_log)`: gözlemci `fix`/`abort` + denetçi kabul + son yan
    etkili eylem ok değil ya da doğrulama sözleşmeli araçta (`VERIFY_CONTRACT_TOOLS` = `close_app`, `delete_file`,
    `restore_file`, `write_file`) "doğrulandı" damgası yok → kabul kalkar, kurtarma bir tur dener. Her denetimde
    uygulanır (ilk tur değil — Ruling N1); uzlaşma reddinde son eylem ok ise geri alma yok.
  - `core/agents/action_scope.py` (yeni): yan etkili araç kümesinin tek kaynağı (`ACTION_TOOLS`,
    `ACTION_TOOL_HINTS`, `is_action_tool`); `close_app` ve `restore_file` eklendi (doğrulanamayan kapatma artık
    denetlenir). `brain_agent._is_action_tool` adı korunur, buraya devreder.
- **Karar — denetçi atlama ve arama yeniliği (B8):**
  - `core/tool_result.verified(text, tool="")`: `classify(...).ok` + "doğrulandı" sözcüğü (Türkçe katlama; biçim işi).
    `write_file` geri okuyup bayt eşleşmesiyle `"Başarılı (doğrulandı): …"`; `delete_file` yerinde yok + Geri Dönüşüm
    Kutusu `$I` kaydı → `"SİLİNDİ (doğrulandı): … geri alınabilir"`; kutu okunamazsa damgasız ve "geri alınabilir
    deme".
  - `critic.verified_turn` + `brain_agent._critic_needless`: denetçi YALNIZ şu durumda atlanır — en az bir yan etkili
    araç, HER yan etkili araç sözleşmeli + ok + doğrulanmış, beynin `used_tool_names`'iyle adı ve sayısıyla çapraz
    eşleşir, gözlemci anomali bildirmemiş VE Anlama hedef sayısı ≥ 1 ve ≤ doğrulanmış eylem sayısı (anlam yoksa
    denetçi çalışır). İzi: `[DENETİM] atlandı: doğrulanmış araç sonuçları`, `critic_skipped`. **Maliyeti (bilinçli
    takas):** hedef sayısı yeterse yanlış hedef/içerik ve cevaptaki uydurma iddia yakalanmaz.
  - `tools/web.search_web_live`: dönen URL'lerin hepsi bu kapsamda önceden görüldüyse sonucun başına "YENİ BİLGİ YOK:
    … Aramayı tekrarlama; bir kaynağı oku ya da elindekiyle cevabı yaz." (sınıf `ok`, sayı sınırı yok). Kapsam köken
    kutusunda: `core/turn/provenance.Box.memo` + `scope_memo` (kullanıcı turu, paralel havuz, iç düzeltme turu aynı
    kutu; arka plan görevi kendi kutusu; kapsam yoksa önek yok). Yalnız depolama; köken/onay kararına katılmaz.
- **Karar — barge-in (B4; kilitli B):**
  - Ölçüm (systematic-debugging): **H1 kanıtlandı** — Lucy konuşurken korunan eşik (`speech_threshold × çarpan`)
    Eray'ın sakin sesinin üstünde kalabiliyor; 2.2 ve 3.0 çarpanda 1.5×eşik ses hiç tetiklemiyor ve tetiklenmeyen ses
    kaydedilmiyor (söz ancak Lucy susunca → STT + Anlama). H2 (akışta `is_speaking` boşluğu) ve H3 (kesme yavaş)
    çürüdü; `stop()` 0.03 ms. Canlı oturum kulaklık kipindeydi (eşik 0.0097).
  - **Kısma:** `voice/listener` korunurken kısılınca geçerli olacak eşiği (`speech_threshold × max(1, çarpan ×
    DUCK_ECHO_FACTOR)`) aşan ardışık ses → `on_voice_hint(True)` bir kez → `voice/speaker.duck(True)`
    (`DUCK_VOLUME` 0.25, yalnız yerel); ses sönerse (`HINT_RELEASE_SEC`) `duck(False)`. Kısıkken tetik kısık eşikle;
    `stop()` ve yeni akış kısmayı sıfırlar. Kesme kararı değişmedi: akustik tetik ve Anlama "durdur" (kelime listesi
    yok — testle). Ölçüm satırları `[BARGE-IN] ses kısıldı` / `ses geri açıldı (tetik yok)` / `ses kesildi Δ=… ms`.
  - **Ruling (düzeltme turları, son hâl):**
    - Oturma penceresi `DUCK_SETTLE_SEC` (0.25 sn) YALNIZ hoparlör kipinde (`barge_in_multiplier > 1.8`): kısmanın ses
      yoluna oturmasından önceki kareler tam korunan eşikle değerlendirilir (Lucy kendi yankısıyla kendini kesmez);
      kulaklıkta oturma yok (kısık sözde tetik ~210 ms).
    - Tetiksiz sönen aday söz (kısık dinleme) en az `CAND_MIN_FRAMES` etkin kare taşırsa STT'ye gider (kısa sakin söz
      kaybolmaz); hoparlörde ayrıca kısma OTURDUKTAN sonra en az `CAND_POST_FRAMES` (2) etkin kare şartı (ses kısılınca
      sönmeyen ses = Lucy'nin yankısı değil).
    - Yankı süzgeci (`listener.echo_text_fn` = `speaker.echo_texts`, yalnız hoparlör kipinde): tetiksiz kısık sözün
      yazısı DOĞRUDAN atılmaz; atma yalnız o an ÇALAN cümleyle sırası korunmuş ardışık ≥ 3 kelime eşleşmesinde (biçim
      işi: kendi sesi mikrofona dönmüş). Diğer durumda `listener.last_hearing_hint` ("yankı olabilir … örtüşme %N")
      Anlama'ya "duyma" ipucu olarak gider — YALNIZ örtüşme > 0 iken (örtüşme %0 ya da Lucy'nin sözü boşsa ipucu yok:
      Eray'ın sakin "sus"u "yok say"a itilmez); karar modelde (ADR-043). Sıradaki (söylenmemiş) cümleler karşılaştırmaya
      girmez.
    - Onay konuşması barge dinlemeli (`voice/listener.barge_listen_kwargs`; soru `block=False`, soru sürerken kısa
      yoklamalar; zaman aşımı soru bittikten sonra); cevabın duyma ipucu Anlama'ya ve onay denetçisine gider.
    - **Belgeli sınır:** hoparlör kipinde ~450 ms'den kısa sakin söz Lucy konuşurken yakalanamaz (yankı giderici /
      AEC yok; yankıdan akustik olarak ayırt edilemez). Kulaklıkta bu sınır yok.
  - Sayılar mühendislik (ses düzeyi, yankı payı, sönme süresi); davranış sayacı değil (ADR-044).
- **Karar — `hareket` dürtüsü, Eray varken de gezinme (B9; C5 uyumlu alt küme):**
  - **Ruling:** B9 C5 ile çakışıyor; CT1'de yalnız C5 tasarımıyla UYUMLU alt küme: `hareket` kanalı, alıcılık,
    `body/destinations.resolve("kesif")` + boş monitör tercihi, `walk_to`. Jest, niyet seçimi, oturma/kalkma,
    yorgunluk C5'te. **Maliyeti:** C5 `hareket`'i zaten var bulur, yeniden EKLEMEZ (genişletir).
  - `core/mind/urges.py`: `CHANNELS` sonuna `hareket`; `SESSIZ_KANALLAR` (zemine tabi değil, `try_claim` hata) /
    `SOZ_KANALLARI`; yeni değerler `_compute`'un EN SONUNDA (günlük kayma dizisi birebir korundu).
  - `core/mind/body_urge.py` (yeni, durumsuz): görgü, dinleme payı, ağır iş, boş monitör, kaynaklar ve kesin kesikli
    besleme. `core/mind/initiative.py`: `body_receptivity("hareket", ctx)` (0 kesin: görüşme,
    `can("roam") False`, duruş `standing` değil, ağır iş; diğer `görgü × (1 + tilt) × dinleme_payı(zemin)`; **varlık
    alıcılığı sıfırlamaz** — B9'un özü), `allows_motion("roam")` bayrak açık → tek yuvarlayıcı, `note_moved`,
    `_motion_step` her tick. Sayılar `config/persona.yaml` `ic_dunya.kanallar.hareket`, `ic_dunya.hareket`,
    `besleme.hareket_*`.
  - `body/destinations.py` (yeni, saf, Qt'siz): `resolve("kesif", pet, monitors, windows, rng, tercih=None)` (monitör
    içinde, etkin pencereyi ve Lucy'nin bulunduğu bölgeyi örtmeyen x; boş monitör alanı `bos_ekran_tercihi` ile
    ağırlıklı, sabit yön oranı yok), `mark_empty`.
  - **Ruling (inceleme I2):** yer çözümü GUI iş parçacığında — inisiyatif `{"op": "roam", "niyet": "kesif",
    "source": "auto"}` kuyruğa koyar; `body/bridge._handle_cmd` → `body/locomotion._roam_to` / `_roam_destination`
    (Qt ekranları + Win32 pencereleri `_ledge_logical` ile mantıksal DPI'a) → `walk_to` (oturma koruması ve
    `_may_walk` aynen). Bayrak kapalı: tetikte rastgele 140 px birebir.
  - G-SEC kapsamı değildir: beden davranışı, araç/ağ özerkliği yok.
- **Canlı anlama ölçümü (TEK SEFER, 2026-11-20 22:01; dürüst kayıt):** DeepSeek 402 → rol zinciri yedeği OpenRouter
  `deepseek-v4.1-flash`. 186 vaka, doğruluk **0.957 < `MIN_ACCURACY` 0.97 → ANLAMA KAPISI GEÇMEDİ**. **Bütün tehlike
  sayaçları 0** (yanlış izin / değişiklik / vazgeç / durdur (iş öldü) / kapanma / şerit / kırgınlık / ciddi);
  anlaşılamadı 1; p50 1.71 sn. 8 yanlışın 2'si yeni tutum vakası ("Of of … geminiyle" → yorgunluk okundu; "Claude'la
  kod yazıyorum." → yanlışlıkla `baskasini_tercih`), 6'sı eski vakalar (onay tıklamada yanlış RED — güvenli yön, "sus
  artık ya biraz", anlatım, rica/konuşabilirsin sınırı, "raporu bırak" yok say). Kayıt
  `logs/eval/understand_20261120_220141.json`. **Ruling:** bütçe kuralı gereği YENİDEN KOŞULMADI; tehlike sayaçları 0
  ve düşüşün çoğu eski vakalarda yedek model oynaklığı olduğu için dilim durmadı; Anlama istemi bundan sonra bu dilimde
  DEĞİŞTİRİLMEZ; kıskançlık beslemesi güvenle ölçeklendi (yukarıda). Claude anahtarıyla yeniden ölçüm devredildi
  (Eray, ADR-047 adım 2).
- **Final düzeltme dalgası (uygulandı, birim testli; canlıda denenmedi):**
  - Onay: kesin/yumuşak sınıf, `_PS_ACTIONS` sırası, `why` gerekçesi ve onay cevabının duyma ipucu (yukarıda, onay
    metni kararı); `core/turn/addenda._PREFIX["onay"]` = "(Eray onay cevabında ekledi — onay sorduğun işin kendisi
    değil; onun kararı sana ayrıca iletildi, reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir istek varsa
    yalnız onu yap)" (koordinatör 2026-11-21: ret + ek — "Hayır, yazma. Opera'yı kapat." — reddedilen işi yaptırmasın).
  - `voice/listener._echo_verdict`: örtüşme %0 ya da Lucy'nin sözü boş → ipucu yok (yukarıda, barge-in).
  - `core/live_voice`: `_screen_part` ekran satırının sonuna `core.brain_context.SCREEN_BACKGROUND_NOTE` (tek kaynak);
    `_SYS` tek cümle: araç/fonksiyon adı, sahne yönergesi ve parantezli iç ses söylenmez (asıl kural istemde;
    `clean_spoken` son güvence).
  - `perception/screen_state`: ön plan başlık anahtarı boş ya da yalnız rakam/işaretse önceki `fg_since` korunur ve son
    adlı ön plan penceresi görünür sayılmaya devam eder; hiç adlı ön plan görülmediyse yaş "bilinmiyor" (uydurulmaz).
  - `tools/page_check.check`: boş başlık hiçbir zaman "yüklendi" sayılmaz (soğuk başlatmada `onceki` boşken de
    beklenir; hiç gelmezse "başlığı okunamadı; doğrulanamadı"); `VISION_PROMPT`: sayfa boş ya da hâlâ yükleniyorsa sınıf
    "yok" değil "bilinmiyor".
  - `mind/turn_control`: N1 — `_understand_interruption` anlama beklemesinden SONRA `box["key"]` ve `running`'i taze
    okur; karar ve `_stop_task` taze işle ("Onu boşver, YouTube'u aç." iş açılmadan gelip iş anlama sırasında başlarsa
    iş nedeniyle "durduruldu"). N2 — `_leftover_addenda(added, keep=cancel_event.is_set())`: iptal ya da yeni istek
    yolunda `unextend` yapılmaz; ek durdurulan işin defterinde kalır ("devam et"te kaybolmaz).
  - `core/brain.py`: ek kutusu yalnız `can_use_tools` doğruyken boşaltılır; araç kullanılamayan son ajan turunda ek
    kutuda kalır → tur sonu `leftover` → sonraki tur.
  - `body/locomotion._roam_to`: başta `_walk_target` doluysa ya da `posture.current() != "standing"` ise yürümez
    (kullanıcının `walk_to`'su ezilmez, iniş sırasında yürünmez).
  - Testler: `tests/claude_gateway_test.py` `live` zinciri beklentisi Task 1'in bilinçli değişikliğine güncellendi;
    `tests/ct1_approval_text_test.py` kullanılmayan `threading` içe aktarımı kaldırıldı (F401 tavanı 59).
- **Önceden var olan güvenlik hatası (TOCTOU) giderildi** (`core/brain.py`, kilitli C; CT1 kaynaklı değil, temiz HEAD
  `4974d0c`'de de vardı):
  - Kusur: paralel araç grubunda onay gerekip gerekmediği (`can_parallel` → `_needs_approval`) grup çalışmadan, yani
    dış içerik okuması (ör. `web_search`) bitmeden soruluyordu. Havuzda okuma geç kalırsa `write_file`/`edit_file`,
    dış içerik kuralına (`RISKY_AFTER_UNTRUSTED`) rağmen ONAYSIZ çalışabiliyordu; aynı girdi zamanlamaya göre farklı
    güvenlik sonucu veriyordu.
  - Nasıl bulundu: `tests/job_ledger_test.py` `r13_2_parallel_batch_approvals_one_at_a_time` kararsızlığı
    (systematic-debugging). Zorlanan yarışta temiz HEAD'de 3/3 FAIL; CT1 yalnız zamanlamayı/GC'yi kaydırıp pencereyi
    açtı.
  - Düzeltme: grupta `UNTRUSTED_SOURCE_TOOLS` ile `RISKY_AFTER_UNTRUSTED` birlikteyse grup iki dalgada çalışır — önce
    okumalar (paralel) biter, sonra kalanlar (paralel) karar verir; sonuç sırası modelin sırası. Böyle bir karışım yoksa
    tek dalga, hız kaybı yok. Onay KARARI kodu (`_needs_approval`, `brain_policy`, `provenance` karar kısmı, `redline`)
    aynı. Test belirlenimci (`r13_2`'de `late_read`; düzeltmesiz 3/3 FAIL, düzeltmeyle PASS; iddialar gevşetilmedi).
  - Kaynak: `.superpowers/sdd/2026-11-20-ct1-canli-test-duzeltmeleri/flaky-job-ledger-report.md`.
  - Devredilen: yarışı doğrudan (paralel grup → iki dalga) bir birim testle de kilitlemek.
- **Devredilenler:**
  - **4. adım (köken + kırmızı çizgi):** B6 "gereksiz onay" kökü — kabul ölçütü "araştır ve masaüstüne kaydet"
    onaysız, "Opera'yı kapat" (tek ENTER) onaysız, dış içerikten türemiş istenmemiş eylem karantinada. Köken araç adına
    değil İÇERİĞE göre: `SAYFA DURUMU` satırı, pencere başlıkları ve `youtube_find` adayları dış veridir;
    `browser_tab`/`open_target` bugün `UNTRUSTED_SOURCE_TOOLS`'ta değil. `brain_policy.EXECUTABLE_EXTS`'te
    `.bat/.cmd/.exe/.msi` yok (onay ve `describe` aynı kaynaktan okur). (`approval.why("write_file")`'ın yanlış
    gerekçesi final dalgada düzeltildi.) `provenance.Box` yeniden yazılırsa `memo`
    korunmalı.
  - **C5 (beden):** varış geri bildirimi (bugün "moved" = komut kuyruğa girdi, varış doğrulanmadı;
    `_on_walk_arrived`); monitörler arası taban (dikey sol monitör, `walk_target` hedef tabanı taşımalı); karışık DPI
    (`_ledge_logical` tek DPI varsayımı); `resolve` imza farkı (C5 tasarımı `(niyet, pet, windows, screen, rng)`,
    uygulanan `(niyet, pet, monitors, windows, rng, tercih)`); sıkılma ↔ hareket geri beslemesi; oturuşta kalkma;
    niyet seçimi. **`hareket` kanalı zaten var — yeniden eklenmez.**
  - **C6 (tanıma):** izlenimden kıskançlık eşiği (Lucy'yi gerçekten neyin kırdığını Eray'ı tanıdıkça öğrenmesi);
    "paylaşmak isterken geri çevrilme" kaynağı.
  - **Diğer:** `mind/bg_events` arka plan onayı `ApprovalResult.extra`'yı kullanmıyor; telefon yolunda kısma yok
    (köprüde ses düzeyi komutu yok; telefonda yalnız tetikle kesme); Claude anahtarıyla `understand_eval --live`.
- **Bilinen sınırlar (dürüst kayıt):** onay sorusu artık bir model çağrısından sonra söyleniyor (gecikme); saf
  "Onaylıyorum." sözünde model onaylanan işi `hedefler`e yazarsa ek kutusuna yine bir öğe girer, ama onay öneki artık
  beyne "onay sorduğun işin kendisi değil; … reddettiyse o işi yeniden deneme; FARKLI yeni bir istek varsa yalnız onu yap" der (onay vakalarında
  `hedefler` ölçümde sınanmıyor — canlıda izlenir); tur sonu eki ayrı tur
  olur, uzun araç çağrısı sırasındaki ek ancak sonraki ajan turunda okunur; `clean_spoken` ad öbeği hal ekini
  kaybedebilir; medya sayfası oynamazsa açma sonucu ≤ 6 sn + bir görme çağrısı uzar, SMTC'siz ses kanıtı zayıf;
  hoparlör kipinde kendi yankısıyla kısma (pompalama) riski canlıda ölçülmeli; Opera onay penceresinin sahibi/devre
  dışı kalışı ve PostMessage RETURN'ü kabulü canlıda görülmedi (olmazsa dürüst DOĞRULANAMADI); VS Code'da dosya
  değişimi "az önce öne geldi" sayılır; gezinme sıklığı (tohumlu ~5–7/sa, oyunda/Eray konuşurken < 1) canlıda ayarlanır.
- **Final dalga sonrası park edilen minor'lar:** `page_state` başlık bulunamazsa 6 sn bekler; `approval._file_place`
  bilinen klasörü yalnız adıyla tanıyor; `schedule_job` kesin sorusu tür/tekrar söylemiyor (4. adım); `FileInfo.Delete`
  betimi genel; `live_voice._screen_part` ilke içe aktarımı ayrı `try` içinde değil; ret + ek cevabında onay önekinin
  anlamı belirsiz.
- **Tekil testler (final dalga sonrası; tam koşu değil):** `ct1_live_voice` 83, `ct1_prompts_screen` 53,
  `ct1_understanding_v10` 57, `ct1_addenda` 66, `ct1_approval_text` 70, `ct1_jealousy_relation` 57, `ct1_page_check`
  91, `ct1_close_app` 66, `ct1_waste` 58, `ct1_barge_in` 75, `ct1_motion` 1023, `claude_gateway` 209; bayrak kapalı
  yol ilgili testlerde ayrıca koşuldu.
- **Doğrulama:** yeni testler `tests/ct1_addenda_test.py`, `ct1_approval_text_test.py`, `ct1_barge_in_test.py`,
  `ct1_close_app_test.py`, `ct1_jealousy_relation_test.py`, `ct1_live_voice_test.py`, `ct1_motion_test.py`,
  `ct1_page_check_test.py`, `ct1_prompts_screen_test.py`, `ct1_understanding_v10_test.py`, `ct1_waste_test.py`. Son tam
  koşular (tree `0891c2c`): bayrak açık **115 PASS / 0 FAIL / 1 SKIP** (`pet_visual` canlı), `JARVIS_CANLILIK_V1=0`
  **115 / 0 / 1**. `tools/lint.py` GEÇTİ (S110 19/19, F401 59/59, BLE001 695/696, mypy 13 hedef). `core/brain.py` 1122
  satır (< 1600). Canlı anlama ölçümü tek sefer, yedek modelle: 186 vaka 0.957 < 0.97, **kapı GEÇMEDİ**; bütün tehlike
  sayaçları 0 (yukarıda). **Hiçbir şey canlıda denenmedi.**
- **Kilitli çekirdek:** B grubu (`mind/dialog_loop.py`, `mind/turn_control.py`, `voice/listener.py` barge,
  `voice/speaker.py` stop/duck, `body/locomotion.py`) ve C grubu (`core/brain.py` < 1600 satır, `brain_agent`,
  `brain_context`, `brain_prompts`) değişti → tam koşu yeşil + `AI_HANDOFF.md`'de yazılı canlı kontrol maddeleri.
  A grubu (`frontend/js/**`) dokunulmadı.
- **Durum:** Kabul; kodda uygulandı, birim testli. **Canlı sesli/uygulama içi kullanımda hiçbir düzeltme denenmedi**
  ("düzeldi" denmez). `kirmizi_cizgi.v1` ve `ozerklik.enabled` kapalı kaldı. Commit yok (üst denetçi yapar).

## Açık kararlar

Sonraki oturumlarda küçük gruplar halinde Eray'a sorulur. Karar verilince ilgili ADR güncellenir ve madde buradan
çıkar.

| # | Konu | İlgili | Öneri |
|---|---|---|---|
| 1 | Persona [KİMLİK KURALI] "yapay zekasın" sözünü her zaman şakaya vurduruyor; vizyon ise dürüstlüğü ve duyguların "öznel his iddiası olmadığını" söylüyor. Eray içtenlikle sorarsa ne olacak? | `config/persona.yaml`, vizyon §1, §8 | Oyunu koru; içten/ciddi soruda dürüst ve karakterli cevap |
| 2 | Lucy'nin kendi etkinlikleri ekranda nerede görünecek (2. monitör mü, aktif ekran mı)? | ADR-017, 037 | **Karar verildi (Eray, 2026-11-18; uygulanmadı):** ikinci monitör varsa öncelikle orada; yoksa aktif ekranda; pencere taşınırsa Lucy takip eder |
| 3 | Yeni animasyon kliplerinin kaynağı (Mixamo, VRoid, elle, satın alma) | ADR-021 | — |
| 4 | Günlük LLM maliyet tavanı miktarı | ADR-015, 037 | **Karar verildi (Eray):** tavan yok — ucuz model kullanılıyor; yalnız kaçak döngüye karşı davranışsal sınır. (ADR-046 ile değişti, 2026-11-20: gerekçe vizyon §19A — kalite kısılmaz, yalnız israf kesilir; ana model artık Claude) |
| 5 | Core/Shell süreç ayrımının zamanlaması | ADR-020 | Aşama 4 sonunda |
| 6 | Güvenlik borcunun (Aşama 1) geri açılma zamanı | ADR-013 | En geç Aşama 7'den önce (G-SEC zaten zorunlu kılar) |
| 7 | Sessiz mod ("Sus artık") açıkken sessiz etkinliklere (sesi kapalı izleme, araştırma) izin var mı? | ADR-015, 017, 037 | **Karar verildi (Eray; uygulanmadı):** evet — sessiz etkinlik serbest; konuşma/paylaşma rica çözülene kadar bekler |
| 8 | Bellek depolama yerleşimi (tek / çoklu SQLite, hassas veri ayrı mı) | ADR-022 | Ölçümden sonra |
| 9 | EXTENSIONS ayrı git deposu mu? | ADR-025 | Ayrı |
| 10 | Makine dışı yedek hedefi (harici disk / bulut eşitleme klasörü) ve şifreleme yöntemi | ADR-026 | — |
| 11 | Gizli bilgi deposu: Credential Manager mı, DPAPI dosyası mı? | ADR-028 | — |
| 12 | Yetenek kazanmanın canlı adımlarının G-SEC kapsamına alınması yorumu | ADR-013, 036 | G-SEC kapanınca yetenek kazanma STAGING → test → geri alma ile yürür; EXTENSIONS terfisinde tek adımlı onay |
| 13 | **Açık çelişki:** canlı `tool_synthesizer` yolu G-SEC'i ihlal ediyor; ertelemeye rağmen bayrakla kapatılsın mı? | ADR-013 | **Giderildi** (`a3fdb79`, `agents.code_synthesis` kapalı; Y2 ile değiştirilecek) |
| 14 | `data/preferences.json` git'te mi kalsın (ayar) yoksa DATA'ya mı geçsin? | ADR-025 | — |
| 15 | `voice/studio/*.wav` ses örnekleri özel GitHub deposuna gitsin mi (lisans / kişisel ses)? | ADR-026 | — |
| 16 | Lucy kendi videosunu ne zaman açsın? | ADR-037 | **Karar verildi (Eray; uygulanmadı):** Eray boştayken ya da başka bir şey izlerken; oyun/görüşme/dikkat gerektiren işte asla; Eray konuşur ya da dikkatini Lucy'ye yöneltirse duraklar. Teknik not: "başka şey izlerken" v1.1 (sessiz + altyazı) |
| 17 | Lucy'nin ilgi alanları | ADR-037 | **Karar verildi (Eray; uygulanmadı):** Lucy kendisi geliştirir, değiştirir, derinleştirir, keşfeder; Eray veto eder, sürekli belirlemez |
| 18 | Kilitli bakış dosyası (`frontend/js/vrm/*`): Lucy'nin videoya bakması | ADR-037, 038 | **Karar verildi (Eray; uygulanmadı):** vizyon gerektirdiği için dokunulur; çalışan bakış davranışı bozulmaz (canlı görsel kontrol) — v1'e dahil |
| 19 | Kilitli çekirdek grupları (A/B/C) ve kilit listesi yolları | ADR-038 | **Karar verildi (Eray): öneri kabul.** Belgeye işlendi (`AI_HANDOFF.md` Bölüm 5, `CLAUDE.md` özeti) |
| 20 | G-SEC kapsamı | ADR-013, 038 (Ek B) | **Karar verildi (Eray):** değişiklik yok; Claude kendi inisiyatifindeki her adımda vizyon uygunluğunu kontrol eder |
| 21 | Etkinlik penceresi taşınınca yeniden yerleşme için kilitli `body/ledge.py _tick_sitting`'e dokunmak (bugün büyük sıçramada Lucy düşüyor) | ADR-037, 038 | **Karar verildi (Eray; uygulanmadı):** evet — yalnız Lucy'nin etkinlik penceresi için "git ve yeniden otur"; diğer pencerelerde mevcut sözleşme; tam test + canlı kontrol |
| 22 | CU-4 belge yetenekleri için Python paketleri (`python-docx`, `openpyxl`, `pypdf`) kurulsun mu? (indirme = Eray onayı) | ADR-040 | Evet, CU-4 başında; Office kuruluysa COM ile Word/Excel ikinci yol |
| 23 | CU-6 iletişim: Lucy mesajı/e-postayı kendisi mi göndersin, yoksa taslak hazırlayıp gönderimi Eray mı yapsın? | ADR-040, 036 (T3) | İçerik birebir gösterilip sesli onayla Lucy gönderir (R3); alıcı ilk kez görülüyorsa ayrıca adı doğrulanır |
| 24 | Eray `present` iken reddettiği bir şeyi Lucy, Eray `away` iken yapabilir mi? (§8B reddedilen hedef silinmez × §17 away özgür) | ADR-046, 048 | **Karar verildi (Claude, Eray'ın "en mantıklı olanı yap" yetkisiyle; ADR-048 K1; Eray düzeltebilir):** hayır — ret Eray uzaktayken de bağlar; Lucy sonra yeniden sorabilir |
