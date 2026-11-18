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
- **Açık:** maliyet tavanının miktarı (Açık karar 4).
- **Durum:** Kabul.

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
- **Durum:** Kabul + uygulandı (`ecef462`), bayrak `perception.touch_gate`. Yeni ilke 16 (ARCHITECTURE §10).

---

## Açık kararlar

Sonraki oturumlarda küçük gruplar halinde Eray'a sorulur. Karar verilince ilgili ADR güncellenir ve madde buradan
çıkar.

| # | Konu | İlgili | Öneri |
|---|---|---|---|
| 1 | Persona [KİMLİK KURALI] "yapay zekasın" sözünü her zaman şakaya vurduruyor; vizyon ise dürüstlüğü ve duyguların "öznel his iddiası olmadığını" söylüyor. Eray içtenlikle sorarsa ne olacak? | `config/persona.yaml`, vizyon §1, §8 | Oyunu koru; içten/ciddi soruda dürüst ve karakterli cevap |
| 2 | Lucy'nin kendi etkinlikleri ekranda nerede görünecek (2. monitör mü, aktif ekran mı)? | ADR-017 | — |
| 3 | Yeni animasyon kliplerinin kaynağı (Mixamo, VRoid, elle, satın alma) | ADR-021 | — |
| 4 | Günlük LLM maliyet tavanı miktarı | ADR-015 | — |
| 5 | Core/Shell süreç ayrımının zamanlaması | ADR-020 | Aşama 4 sonunda |
| 6 | Güvenlik borcunun (Aşama 1) geri açılma zamanı | ADR-013 | En geç Aşama 7'den önce (G-SEC zaten zorunlu kılar) |
| 7 | Sessiz mod ("Sus artık") açıkken sessiz etkinliklere (sesi kapalı izleme, araştırma) izin var mı? | ADR-015, 017 | — |
| 8 | Bellek depolama yerleşimi (tek / çoklu SQLite, hassas veri ayrı mı) | ADR-022 | Ölçümden sonra |
| 9 | EXTENSIONS ayrı git deposu mu? | ADR-025 | Ayrı |
| 10 | Makine dışı yedek hedefi (harici disk / bulut eşitleme klasörü) ve şifreleme yöntemi | ADR-026 | — |
| 11 | Gizli bilgi deposu: Credential Manager mı, DPAPI dosyası mı? | ADR-028 | — |
| 12 | Yetenek kazanmanın canlı adımlarının G-SEC kapsamına alınması yorumu | ADR-013 | Kapsamda |
| 13 | **Açık çelişki:** canlı `tool_synthesizer` yolu G-SEC'i ihlal ediyor; ertelemeye rağmen bayrakla kapatılsın mı? | ADR-013 | Evet, küçük ve geri alınabilir bir değişiklik |
| 14 | `data/preferences.json` git'te mi kalsın (ayar) yoksa DATA'ya mı geçsin? | ADR-025 | — |
| 15 | `voice/studio/*.wav` ses örnekleri özel GitHub deposuna gitsin mi (lisans / kişisel ses)? | ADR-026 | — |
