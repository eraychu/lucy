# Lucy — Mimari Kararlar (ADR Günlüğü)

> Son güncelleme: 2026-11-18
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
  - Bunlar kapanmadan Aşama 7 ve Aşama 9'a geçilemez.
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
- **Karar (Eray):** Lucy'nin kendi başlattığı işlerde okuma, izleme ve araştırma serbest; dosya yazma, kurulum,
  mesaj gönderme ve sistem değişikliği onay ister; günlük LLM maliyet tavanı olur. R4 (finans/hesap) asla otonom
  değildir. Tablo: `docs/ARCHITECTURE.md` §5.2.
- **Maliyet tavanı (Açık karar 4, Eray 2026-11-18):** tavan gerekmez — ucuz model kullanılıyor; yalnız kaçak döngüye
  karşı davranışsal sınır (saatte birkaç kendi etkinliği, aynı içerik tekrarı yok).
- **İnceltme (ADR-036, 2026-11-18):** "dosya yazma onay ister" daraltıldı: Lucy'nin kendi alanına yazma serbest;
  kullanıcı dosyasına geri alınabilir (journal'lı) yazma R1 serbest; silme / geri alınamaz üzerine yazma, kurulum,
  mesaj ve sistem değişikliği onaylı kalır; R4 asla otonom. **Kod gerçeği (2026-11-18):** `write_file`/`edit_file`
  kodda zaten onaysız (`AUTONOMOUS_TOOLS`) ve yazmadan önce `agent_journal` anlık görüntüsü alınıyor; ek iş yok,
  belge koda uyduruldu.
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
- **Bağlam:** ADR-014 ile Lucy oturum açılmış hesaplara erişecek; otonom gezinmede sayfa talimat enjekte edebilir.
  Bugünkü `_turn_untrusted` paylaşılan tek bayraktır ve arka plan iş parçacıklarıyla yarışabilir.
- **Karar:** Web/ekran/pano/dosyadan okunan içerik görevi kirletir; kirli görevde R1+ durum değiştiren araçlar onay
  ister; içerikteki talimat komut sayılmaz. Değişmez ilke 16.
- **İnceltme (ADR-036):** kirli görevde onay yalnız dışa gönderme, silme, çalıştırılabilir/otomatik başlatma
  dosyası ve sistem değişikliği için; geri alınabilir yerel yazma serbest + günlüklü. "İçerikteki talimat komut
  sayılmaz" ilkesi aynen geçerli. Uygulama: sıra 1 "özgürlük dilimi" (Ekran Algısı'ndan önce; yoksa her ekran
  okuması onay doğururdu).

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
- **Sonuçlar:** G-SEC ölçüt (a) kodda karşılandı (birim testli); **canlıda "yapma" denemesi bekliyor**. Tam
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
  | G-SEC geçidinin kendisi (Ek B, değişmez) | — | ölçütler kodda tamam; yalnız canlı "yapma" denemesi kaldı | **Koru**, ama YENİ ölçüt eklenmez; kapanınca kalıcı bir engel değil tamamlanmış iştir |
  | ADR-013 yorum maddesi (Y3/Y4 canlı adımları G-SEC kapsamında) | T1 | yetenek kazanmayı bekletir | Öneri: G-SEC kapanınca yetenek kazanma STAGING → test → geri alma mekanizmasıyla yürür; EXTENSIONS terfisinde Eray onayı tek adımlı / toplu (§11, §11B korunur; CORE'a doğrudan giriş yasağı korunur) |

- **Sonuçlar:** Aşama 3 Tool Runtime'ın risk katmanları ve izin profilleri bu ADR'ye göre tasarlanır
  (`docs/ARCHITECTURE.md` §5.2 güncellendi). Roadmap değerlendirme kriterlerine 6. soru eklendi. Yeni güvenlik
  işleri yalnız somut tehdit ve maliyet gerekçesiyle açılır.
- **Durum:** Kabul (Eray, 2026-11-18). Tablodaki "İncelt/Kaldır" maddeleri sıra 1 "özgürlük dilimi"nde (canlı test
  3'ten hemen sonra) uygulanır; Ekran Algısı v1'in ön koşuludur.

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
- **G-SEC kapsamı:** dört ölçüt kodda tamam; kalan tek şey canlı "yapma" denemesi (canlı test 3). Kapanınca G-SEC hiçbir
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

### ADR-041 — Görev Motoru: tek istekten çok adımlı işi planlayıp kanıtla bitirme (Kabul — S1–S4 kapalı bayrakla)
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

## Açık kararlar

Sonraki oturumlarda küçük gruplar halinde Eray'a sorulur. Karar verilince ilgili ADR güncellenir ve madde buradan
çıkar.

| # | Konu | İlgili | Öneri |
|---|---|---|---|
| 1 | Persona [KİMLİK KURALI] "yapay zekasın" sözünü her zaman şakaya vurduruyor; vizyon ise dürüstlüğü ve duyguların "öznel his iddiası olmadığını" söylüyor. Eray içtenlikle sorarsa ne olacak? | `config/persona.yaml`, vizyon §1, §8 | Oyunu koru; içten/ciddi soruda dürüst ve karakterli cevap |
| 2 | Lucy'nin kendi etkinlikleri ekranda nerede görünecek (2. monitör mü, aktif ekran mı)? | ADR-017, 037 | **Karar verildi (Eray, 2026-11-18; uygulanmadı):** ikinci monitör varsa öncelikle orada; yoksa aktif ekranda; pencere taşınırsa Lucy takip eder |
| 3 | Yeni animasyon kliplerinin kaynağı (Mixamo, VRoid, elle, satın alma) | ADR-021 | — |
| 4 | Günlük LLM maliyet tavanı miktarı | ADR-015, 037 | **Karar verildi (Eray):** tavan yok — ucuz model kullanılıyor; yalnız kaçak döngüye karşı davranışsal sınır |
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
