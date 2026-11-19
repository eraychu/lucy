# 🤝 AI_HANDOFF — Kilo Code ↔ Claude Desktop Nöbet Değişimi

> Proje: Lucy (Nihai Yaşayan AI Companion)
> Son güncelleme: 2026-11-19 gece (Claude: canlı test 3b bulguları düzeltildi — Ctrl+C kopyalama kapanması, router Groq JSON, söz kesmede ses kaybı, insan diliyle onay sorusu, geri getirme aracı, anlatım otoritesi, çoklu monitör, pano kaldırıldı)
> Protokol: Bu dosya her değişiklikten sonra güncellenir. Devralan AI (Kilo Code veya Claude) önce bu dosyayı, sonra `CLAUDE.md`'deki okuma sırasını izler (`docs/LUCY_VISION.md` → `docs/ARCHITECTURE.md` → `docs/DEVELOPMENT_ROADMAP.md` → `docs/ARCHITECTURE_DECISIONS.md` → `docs/MODULE_MAP.md`).

---

## 1. 📌 ŞU ANKİ AKTİF FAZ VE DURUM

**2026-11-18 itibarıyla etkin plan `docs/DEVELOPMENT_ROADMAP.md` (ADR-016).** Aşama 0 (doğruluk kaynağı) ✅.
**Aşama 2a ✅ birim testli. Aşama 2b kısmen ✅ (duygu kopyaları + varlık + dokunma kapısı, ADR-030–033; CANLI DOĞRULAMA BEKLİYOR). Sıradaki: Eray'ın canlı testi 3 (aşağıda Bölüm 3), sonra 2b kalanı (poz, konuşma geçmişi, sessizlik bayrakları).** Aşama 1 (güvenlik borcu) Eray kararıyla
⏸ ertelendi; **G-SEC** geçidi (ADR-013) kapanmadan Aşama 7, Aşama 9 ve yetenek kazanmanın canlı adımları yapılamaz.
Aşağıdaki Faz 1 / Röntgen / Karakter kayıtları geçmiştir; kalan adımları roadmap'e dağıtıldı.

**Faz 1 — Anatomik Yeniden Yapılandırma: ✅ TAMAM (2026-11-18): A, B.1-B.4, C, D. Phase E `core/mind/initiative.py` ile karşılandı. Tüm işleri Claude yürütür; Kilo yalnız limit dolunca kaldığı yerden devam eder.**

> ⚠️ **Phase E notu:** "Otonom kalp atışı" hedefi büyük ölçüde `core/mind/initiative.py` ile karşılandı
> (etkinlik algısı + sıkılma + rica → tetik güdümlü konuşma/gezinme/kıpırdanma/laf atma). Phase E bunun
> ÜZERİNE kurulmalı; ikinci bir zamanlayıcı/otonomi sistemi yazılmamalı. `HEARTBEAT_TICK`/`AUTONOMOUS_IMPULSE`
> olayları kullanılacaksa `initiative.tick()` içinden yayınlanabilir.

- **Phase A (Nervous System)** ✅ TAMAM
- **Phase B (main.py decouple)** ✅ TAMAM: B.1-B.3 (Kilo), B.4 (Claude) — `main.py` 62 satır başlatıcı, döngüler `mind/dialog_loop.py`
- **Phase C (run_jarvis3d.py decouple)** ✅ TAMAM — `run_jarvis3d.py` 270 satır; pencere davranışları `body/` mixin'lerinde
- **Phase D (organ migration)** ✅ TAMAM — `soul/` (8 modül) + `body/pet_physics|pet_windows`; `action/` bilinçli yapılmadı (aşağıda)
- **Phase E (autonomous heartbeat)** ⏳ Beklemede.

---

## 2. ✅ SON TAMAMLANAN İŞLEMLER

### 📦 Sürüm notu — `lucy-2026-11-19` (git etiketi; yedek `Belgeler\LucyYedek\2026-11-19`)
- **İçerik:** canlı test 3 düzeltmeleri D1–D6 (komut şeridi, gerçek masaüstü + geri dönüşümlü silme, sahte eylem kapısı,
  görev defteri, dürüst görme, laf sokma ayarı) · canlı test 3b düzeltmeleri (çift Ctrl+C, router Groq, söz kesmede ses,
  insan diliyle onay sorusu, `restore_file`, anlatım otoritesi, çoklu monitör, pano kaldırıldı, sahte eylem sözlüğü,
  kapanış yarışı) · CU ölçümü (`tools/computer_eval.py`, taban %66) · Görev Motoru S1–S4 (`core/task_engine/`, KAPALI bayrak).
- **Canlıda doğrulanmadı:** 3b düzeltmeleri; Görev Motoru hiç canlıda değil.
- **Sıradaki:** 3b kalanları (7 laf sokma, 8 10 dk yokluk, kalıcı silmede "yapma") → G-SEC kapanışı → CU-1 → Görev Motoru
  S5–S8 → Yaşam Döngüsü v1. Ana plan: `docs/DEVELOPMENT_ROADMAP.md`, ADR-040, ADR-041.
- **Geri dönüş:** `git clone lucy-2026-11-19.bundle Jarvis`; `memory/jarvis.db`, `data/*.json`, `model/` yedekten kopyalanır;
  `.env` ve `data/api_token.txt` yedekte YOK (Eray ayrıca saklar).

### Claude oturumu — Canlı test 3b bulguları düzeltildi (2026-11-19 gece; birim testli, canlıda DOĞRULANMADI)
- **Eray'ın raporu:** (1) silme geçti ama geri getirirken onay sorusu saçmaladı; (3) kalıcı silmede saçmaladı (terminalde
  `[SESLİ KRİTİK ONAY] ... Remove-Item ...`); (2) benzerlerini sordu ✓; (5) ilk cevap "YouTube ızgarası", sonra
  "Claude'u öne almışsın, video arka planda" (Claude 2. monitörde, YouTube 1. monitörde); (6) "devamlı anlat" → "sık sık",
  "durmadan anlat" → "40 sn'de bir"; "tamam anlatma" ilk seferde SESSİZ cevap; "sus artık" dediği halde anlatım sürdü;
  (9) router satırını sessiz aradı (35 sn), teknik anlattı; Lucy kopyalarken kapanıyor gibi; pano gereksiz → kaldır.
- **Kök nedenler (system.log):** (a) kapanmalar = terminalden kopyalarken Ctrl+C (`kapanış istendi: Ctrl+C`, iki kez);
  (b) onay sorusu ham PowerShell komutunu ve tam yolu okuyordu; onaydan sonra canlı ses "İşlem tamam... sorunsuz
  ilerliyor" uyduruyordu (iş başlamamıştı); geri getirme aracı yoktu; (c) anlatım durdurma modele bırakılmıştı: araç hiç
  çağrılmadı ama "Kestim/sustum" dendi, sonunda inkâr; "sus" yalnız kendiliğinden konuşmayı kısıyordu; araç metni anlatımda
  bile "ilk yorum ~1 dk sonra" diyordu; (d) söz kesme Fish sentezini yarıda bırakınca Fish 60 sn kapanıyor → cevap
  anahtarsız Cartesia'ya düşüp sessiz kalıyordu; (e) bağlamda yalnız "ön plan penceresi"; (f) Groq router: gpt-oss
  düşünen model 80 belirteçte JSON'u yarım bırakıyordu → 400 "Failed to validate JSON" (15 Kasım'dan beri her çağrı).
- **Düzeltmeler:** `cfe33b3` çift Ctrl+C + router (reasoning_effort=low, 400 belirteç; canlı 0.3–0.7 sn) + söz kesmede ses
  · `80cfc91` insan diliyle onay sorusu (`mind/approval.describe`), onaydan sonra "bitti" yasağı (`live_voice.claims_done`,
  `forbid_done`), `restore_file` (R1, doğrulamalı; gerçek geri dönüşüm kutusunda denendi) · `62c2aba` `core/narration.py`
  anlatım otoritesi (garantili durdurma, "sessiz ol/sus artık" da durdurur, ~20 sn aralık, durdurmadan önce başlamış yorum
  söylenmez, bilinçte "Anlatım kipi AÇIK") · `ae2187e` pano kaldırıldı (tablo yerinde, saklama siler), çoklu monitör satırı,
  sade anlatım kuralı. Test: `tests/live3b_fixes_test.py` (54 kontrol); tam koşu 69/69 (+1 SKIP), lint (BLE001 tavanı 718).
- **G-SEC (a) yorumu:** soru aracın İNSAN dilindeki adını ("PowerShell komutuyla") + etkiyi + hedefin adını söyler; ham
  komut terminalde kalır. Eray onaylamalı.
- **Bilinmeyen:** 01:10:41 yeniden açılışından önce kapanış kaydı yok (Eray mı kapattı?); `crash.log`'daki COM kodları
  (0x8001010d/0x80010012) süreç devam ettiği için gürültü sayıldı. Kesilen söz sırasında STT "JARVIS 3D" duydu, Lucy
  anlamsız cevap verdi (küçük, ayrı iş). `core/brain.py:395` kapanışta `_learn_queue` None yarışı (küçük).

### Claude oturumu — Görev Motoru S1–S4 (ADR-041) + CU tabanı (2026-11-19; birim testli, KAPALI BAYRAK, canlıda yok)
- **Eray'ın hedefi:** "Basit bir satranç oyunu yap" gibi TEK bir görevden Lucy yöntemleri karşılaştırıp seçsin, VS Code'u
  açıp yazsın, çalıştırıp düzeltsin, kanıtla bitirsin; bu sırada iletişim kopmasın; yeni yetenek eklemek her şeyi baştan
  yazdırmasın. Plan onaylandı (S1–S4 canlı test 3b beklenmeden, yalnız yeni dosyalar + kapalı bayrak).
- **Denetim bulguları:** gerçek görev motoru yoktu (`task_planner` ilk hatada duruyor, başarıyı modelin cümlesinden
  tahmin ediyor, her onayı reddediyor); arka plan görevleri ilerleme söyleyemiyor/ek talimat alamıyor; çıkış kodu ≠ 0
  "başarılı" sayılıyordu; göreli yollar Jarvis deposuna çözülüyor (CORE kuralı kodda yok — S5'te kapanacak).
- **Yapılan:** `core/task_engine/` — `mission.py` (durum makinesi, `data/missions/<id>.json`, görev içi onay/ret belleği,
  not kuyruğu, ilerleme satırı), `workspace.py` (`Belgeler\LucyProjeleri`, klasör dışı reddi, `is_core_path`), `proc.py`
  (süreç AĞACINI öldürme, TAMAM/BAŞARISIZ önekleri), `verify.py` (doğrulayıcı kaydı: başarının tek kaynağı),
  `env_probe.py`, `planner.py` (`mission_planner` = deepseek-v4-pro; ≤3 yöntem + seçim + neden, varsayım/engelleyici soru,
  her adım ≥1 doğrulayıcı, şema denetimi + onarım), `scan.py`, `ws_tools.py` (proje araçları; paket YALNIZ projeye
  `.lucy/pkgs`), `step_runner.py`, `engine.py` (2. deneme → yöntem değiştirerek yeniden plan ≤2; çalıştırma onayı görev
  başına bir kez; Eray yokken bekler; onay kanalı yoksa ret), `voice.py` (kilometre taşları, 60 sn aralık);
  `core/tool_registry.py` (ToolSpec — ADR-040 kataloğunun ilk parçası). Bayraklar `task_engine.*` (KAPALI).
- **CU ölçüm tabanı:** %66 (2. koşu `logs/eval/computer_20261119_000906.json`); ölçüm aracı düzeltmeleri (`9b45490`).
- **Testler:** tam koşu 68/68 (+1 canlı SKIP), lint (mypy 11 hedef), eval 6 paket 1.00. Yeni: `task_engine_mission_test`,
  `task_engine_planner_test`, `task_engine_tools_test`, `task_engine_engine_test` (sahte model, gerçek dosya/süreç).
- **Commitler:** `9b45490` ölçüm düzeltmeleri, `419c641` S0 belgeler, `bf3591b` S1, `2df3113` S2, `65d7006` S3, `004ce83` S4.
- **Bilinen sınırlar:** canlı yol bağlı DEĞİL (S5); gerçek modelle hiç denenmedi; `core/brain.py:395` kapanışta
  `_learn_queue` None yarışı (küçük, ayrı iş); ses %100'de bulundu (ilk koşudan önce %78'di — Eray'a söylendi).

### Claude oturumu — Çok amaçlı ajan planı (ADR-040) + CU-1a ölçüm aracı (2026-11-18 gece; birim testli, CANLI KOŞULMADI)
- **Eray'ın hedefi:** Lucy yalnız sohbet değil, "her isteğimi yerine getirebilen multitool agent". Plan onaylandı:
  iki katman (özel araçlar + evrensel eller: kabuk, betik, arayüz, tarayıcı), 14 alanlı yetenek kataloğu +
  `yetenek_ac`, sohbetten işe geçiş `ise_gec`, doğrulama, yöntem merdiveni, R0–R4 risk sınıfları, görev içi onay belleği.
  Aşamalar CU-1…CU-7; sıra tablosuna "b" satırlarıyla eklendi (mevcut sıra numaraları korunarak).
- **Denetim bulguları (kod + 15–18 Kasım logları):** turların %6'sı araç şeridine gitti; araç çıktılarının %20'si hata ama
  "ok" kaydedildi; MCP arayüz/OCR/pencere araçları hiç çağrılmadı (modele sunulmuyor); `run_powershell` onayı satır sonuyla
  atlanabiliyor (güvenlik, CU-1f'de kapanacak); `type_into_ui_element` belgeyi siliyor; tekrar koruması tur başında
  sıfırlanmıyor; MCP zaman aşımında yeniden deniyor; beceri sonuca bakılmadan kaydediliyor.
- **Yapılan (CU-1a):** `tools/computer_eval.py` (gerçek masaüstünde ölçüm; varsayılan yalnız listeler, `--run` ile çalışır;
  Lucy uygulaması açıksa ya da `lucy_eval*` kalıntısı varsa durur; R2/R3/R4 onayları her zaman ret; bellek/sohbet/ruh hali/
  görev defteri geçici kopyada; tema/ses/pencereler geri yüklenir) + `tools/computer_eval_cases.py` (14 alanda 69 istek,
  bağımsız kontroller) + `tests/computer_eval_test.py` (434 kontrol). Yalnız okuyan yoklamalar bu makinede denendi: ses
  (Core Audio, comtypes), tema, 2 monitör, kurulu uygulamalar çalışıyor; pil/Wi-Fi/Spotify yok → o vakalar atlanır.
- **Belgeler:** ADR-040 + Açık karar 22 (belge paketleri) ve 23 (iletişimde gönderimi kim yapar); roadmap sıra 1 = CU-1
  (özgürlük dilimi + pano dahil), 1b CU-2, 3b CU-3, 5b CU-4, 8 CU-5 (= Y2), 8b CU-6, 9 Tool Runtime kalanı, 14 CU-7;
  yeni bölüm "Bilgisayar kullanımı (CU)"; `docs/MODULE_MAP.md`.
- **Bekleyen:** taban ölçümü (`python -m tools.computer_eval --run`; ~1 saat masaüstü meşgul; Eray'ın onayıyla), sonra
  canlı test 3b, sonra CU-1b–g.

### Claude oturumu — Canlı test 3 bulguları düzeltildi (2026-11-18 gece; birim testli, canlıda DOĞRULANMADI)
- **Bulgular (Eray):** silme hiç gerçekleşmedi; adı anlamayınca sordu ama netleştirmeden sonra işi unuttu; "buldum,
  siliyorum… Silindi" diye uydurdu; GTA6 videosunda sahne uydurdu; "devamlı anlat" 3–4 cümlede bitti; kırgınlığı tuttu
  (iyi) ama "dürtme"yi 5 cevap art arda açtı.
- **Kök nedenler (loglar):** Groq yönlendirici 15 Kasım'dan beri %100 başarısız + Gemini süreye sığmıyor → komutlar
  sohbete düşüyordu; gerçek masaüstü OneDrive'da, Lucy eski klasöre bakıyordu; araçsız eylem iddiası seslendirilip
  geçmişe yazılıyordu; görev hiçbir yerde tutulmuyordu; "GTA – YouTube" oyun sanılıyordu.
- **Düzeltmeler:** D1 `49844cd` gerçek klasörler + `delete_file` (geri dönüşüm, R1, doğrulamalı); D2 `97db34a` komut
  şeridi + yönlendirici devre kesicisi; D3 `9a70b6c` sahte eylem kapısı (+ `_wrap_directives` → `core/turn/speech.py`,
  ADR-038 C); D4 `6a011ea` görev ve söz defteri; D5 `9e5c15f` dürüst görme + sürekli anlatım + GTA; D6 `32c3d3f` laf
  sokma ayarı. ADR-039.
- **Testler:** tam koşu 63/63 (+1 canlı SKIP), lint geçti, eval 6 paket 1.00. Yeni: `known_folders_test`,
  `command_lane_test`, `claims_gate_test`, `commitments_test`, `honest_watch_test`, `jab_pacing_test`.
- **Bilinen sınırlar:** Groq'un neden çöktüğü henüz bilinmiyor (artık günlükte görünecek); STT güven düzeyine göre sorma
  yapılmadı (STT güveni akışa bağlı değil); sürekli anlatım her ~40 sn'de görme modeli çağırır (maliyet sorun değil,
  karar 4).

### Claude oturumu — NİHAİ PLAN (2026-11-18 gece, KOD DEĞİŞMEDİ)
- **Eray kararları:** (4) maliyet tavanı yok (ucuz model), yalnız kaçak döngü sınırı; (7) "Sus artık" yalnız konuşma ve
  paylaşmayı susturur, sessiz etkinlik serbest; (18) videoya bakış için bakış dosyasına vizyon gerektirdiğinden
  dokunulur, çalışan davranış bozulmaz; (19) ADR-038 kilit grupları kabul → Bölüm 5 ve `CLAUDE.md` özeti güncellendi;
  (20) G-SEC'te değişiklik yok, Claude kendi inisiyatifindeki her adımda vizyon uygunluğunu kontrol eder; (21) etkinlik
  penceresi taşınınca yeniden yerleşme için `_tick_sitting`'e dokunulur. 7, 18 ve 21 **uygulanmadı**.
- Yaşam Döngüsü v1 uygulama dilimleri (L1–L8) roadmap'e yazıldı; ADR-037 ve ADR-038 Kabul.
- Değişen belgeler: `docs/DEVELOPMENT_ROADMAP.md`, `docs/ARCHITECTURE_DECISIONS.md`, bu dosya, `CLAUDE.md` (yalnız
  "Kilitli çekirdek" özeti — karar 19'un uygulanması).

### Claude oturumu — Eray kararları plana işlendi (2026-11-18 gece, KOD DEĞİŞMEDİ)
- **Karar verildi, UYGULANMADI:** Lucy ilgi alanlarını kendisi geliştirir (Eray veto eder); ikinci monitör önceliği ve
  etkinlik penceresini her monitörde takip, taşınınca gidip yeniden oturma; video etkinliğini Eray boştayken ya da başka
  şey izlerken başlatma (oyun/görüşme/odaklı işte asla), Eray dikkatini Lucy'ye yöneltince duraklama; zamanla favoriler ve
  gerçek ilgiden doğan birlikte izleme isteği (zorunlu/tekrar eden kalıp değil).
- **Teknik bağımlılık bulgusu:** içerik takibi sistem sesi dökümüne dayandığı için "Eray başka şey izlerken" başlatma sesleri
  karıştırır → v1 Eray boştayken; "başka şey izlerken" v1.1'de sessiz oynatma + altyazı metniyle (sıra 4). Pencere taşınınca
  yeniden yerleşme kilitli `_tick_sitting`'e dokunur (Açık karar 21).
- **Kilit/G-SEC değerlendirmesi (ADR-038, öneri):** JS fizik/bakış/kadraj kilitleri kalsın (testi yok, ince ayar); duruş,
  konuşma kapısı, tekrar koruması, kenar/yürüme → "test + canlı kontrol" kapısı; `brain*` → tam test kapısı, satır
  korkuluğu ayrıştırma tetikleyicisi. G-SEC'te değişiklik gerekmiyor (önceki R0/R1 önerisi geri çekildi). Karar Eray'ın.
  Bölüm 5'teki kilit listesinin yolları eski (bkz. not orada); liste politikası değiştirilmedi.
- Değişen belgeler: `docs/DEVELOPMENT_ROADMAP.md` (çerçeve maddeleri, sıra 0–14, v1/v1.1 bölümleri), `docs/ARCHITECTURE_DECISIONS.md`
  (ADR-037 güncel, ADR-038 yeni, Açık kararlar 2/16/17/19/20 güncel, 21 yeni), bu dosya.

### Claude oturumu — Nihai değerlendirme: dijital yaşam önceliği (2026-11-18 gece, KOD DEĞİŞMEDİ)
- Eray yönü kabul etti: ilk otonom etkinlik (Yaşam Döngüsü v1 — Lucy kendi seçtiği videoyu gerçekten izler, anlar,
  düşünür, hisseder, uygun anda paylaşır, hatırlar; zincirin tamamı doğrulanınca başarılı) yalnız canlı test 3'e dayanır.
- **Düzeltmeler (önceki plana göre):** Ekran Algısı v1 ve Tool Runtime ilk etkinliğin ön koşulu DEĞİL (önceki planda
  yanlışlıkla öyle yazılmıştı) → arkasına alındı. Özgürlük inceltmeleri Aşama 3'ten sıra 1'e çekildi. ADR-015'teki
  "dosya yazma onaylı" belgede vardı ama kodda yoktu (`write_file`/`edit_file` zaten onaysız + journal'lı) → belge
  düzeltildi. Y2'nin Task Runner bağımlılığı kaldırıldı (B3 + asgari çalışma klasörü yeter).
- Yeni ilkeler: dijital yaşam çerçevesi (roadmap), dürüst deneyim (takip etmediği içerik için "izledim" yok; kayıtlar
  kapsama + güven taşır), genişletilebilir Agenda, ilk etkinlik sonrası öncelik deneyim değerlendirmesi.
- Değişen belgeler: `docs/DEVELOPMENT_ROADMAP.md`, `docs/ARCHITECTURE_DECISIONS.md` (ADR-037; ADR-034/036/015/027
  notları; Açık kararlar 2, 4, 7, 12, 13 + yeni 16–20), bu dosya.

### Claude oturumu — Orantılı güvenlik ilkesi (2026-11-18 gece, KOD DEĞİŞMEDİ)
- Eray: hedef maksimum güvenlik değil maksimum özgürlük; Lucy tek kullanıcılı kişisel dijital yaşam.
- ADR-036: tehdit modeli (T1 kendi hatası, T2 dış içerik talimatı, T3 dışa giden işlem, T4 gizli bilgi sızması,
  T5 ağ erişimi), kurallar ve mevcut korumaların değerlendirmesi. **Korunanlar:** onay ayrıştırıcı, ToolResult,
  gizli bilgi taraması, kill switch, gizlilik duraklaması, API token, sistem dizini koruması, çalıştırılabilir/otomatik
  başlatma yazma onayı, R3/R4. **İnceltilecekler (Aşama 3):** ADR-015 dosya yazma onayı, ADR-027 kirli görev onayı,
  `run_powershell` olumlu listesi. **Geçici:** kod sentezi kapalılığı → Y2 sandbox (roadmap 7b).
- G-SEC: yeni ölçüt eklenmez; kapanınca tamamlanmış iş sayılır. Ek B ve vizyon §17 ile çelişki yok.
- Belgeler: `docs/ARCHITECTURE_DECISIONS.md` (ADR-036; ADR-013/015/027 notları; ADR-033 ilke no düzeltmesi),
  `docs/ARCHITECTURE.md` (§5.2 risk tablosu R1/R2, ilke 22; çift "16" → 21 düzeltildi), `docs/DEVELOPMENT_ROADMAP.md`
  (ilke bölümü, 6. soru, G-SEC notu, o günkü sıra 3 ve 7b — numaralandırma sonra değişti), `CLAUDE.md` (şablon soruları + iki değişmez kural), bu dosya.

### Claude oturumu — Bütün sistem değerlendirmesi + geliştirme ilkesi (2026-11-18 gece, KOD DEĞİŞMEDİ)
- Değerlendirme: tek gerçeklik omurgası doğru yönde (yeniden yazım yok); en büyük borç canlı doğrulama; en büyük
  yetenek eksikleri ekran okuma, eylem doğrulama, kendi etkinlik. Ayrıntı: roadmap "Önerilen sıra".
- Eray kararları: pano özelliği kaldırılacak (ekran algısı yerini alacak); değerlendirme ve yeni sıra onaylandı;
  kalıcı geliştirme ilkesi (ADR-035); ilk otonom etkinlik ilk büyük hedeflerden.
- Değişen belgeler: `docs/DEVELOPMENT_ROADMAP.md` (ilke bölümü, G-SEC durumu, yeni sıra + ilk etkinliğe en kısa yol),
  `docs/ARCHITECTURE_DECISIONS.md` (ADR-034 Ekran Algısı v1 taslağı, ADR-035 ilke), bu dosya.

### Claude oturumu — Test beklerken çakışmasız işler ✅ (2026-11-18 gece; birim testli)

Eray canlı test 2'nin düzeltmelerini (`ecef462`…`4714b29`) henüz denemedi; bu işler o dosyalara dokunmadan yapıldı
(istisnalar: `core/config.py`'ye yalnız yeni ayar satırı; `core/tool_policy.py`'de Faz E'nin kendi hatasının
düzeltmesi).

| İş | Commit | Ne |
|---|---|---|
| G-SEC (b) | `a3fdb79` | `agents.code_synthesis` varsayılan KAPALI: "arka planda betik yaz" işçi ajanı başlatmaz, istek beyne gider; `synthesize_and_run` kapalı-güvenli; arka plan görevinde onay kanalı yoksa RET (görünmez konsol `input()` yok); arka plan ajanı `run_multistep_plan` zincirleyemez. ADR-013 açık çelişkisi giderildi. |
| G-SEC (c) | `26632c9` | `core/secret_filter.py` (anahtar, token, özel anahtar, IBAN mod-97, kart Luhn, TC, parola sezgisi); pano: kısa gizli içerik DB/RAM'e girmez, uzun metinde sansür, parola yöneticisi/banka penceresi öndeyken okunmaz; `clipboard_get` gizliyi LLM'e vermez. |
| G-SEC (d) | `4ef45ed` | `core/tool_result.py` tek sınıflandırıcı; "X HATASI"/onay reddi/kill-switch/sandbox artık başarı sayılmaz; arka plan ajanı `tool_finished` üretir; reddedilen adım B planıyla dolanılmaz; `fast_reflex` "AÇMA HATASI"nda "açtım" demez. |
| B1 | `fc93d31` | `tools/secret_scan.py` + pre-commit staged taraması; tüm git geçmişi TEMİZ. |
| Hijyen | `123fb77` | Kabuk heredoc'u regex `\b`'yi 0x08'e çevirmişti (`tool_policy` "kapa" kalıbı ölü) → düzeltildi; `tests/source_hygiene_test.py`. **Ders: regex içeren kod düzenlemelerini heredoc ile değil Edit/Write ya da betik dosyasıyla yap.** |
| 5a | `8f24df7` | Animasyon kataloğu (salt okunur): 87 klip, 46'sı kullanılmıyor, 5 kopya şüphesi grubu; `core/anim_catalog.py`. Davranış değişmedi. |
| 6 | `07c798c` | `tools/memory_measure.py` (salt okunur). Ölçek küçük (1.1 MB); geri çağırma gecikmesi ölçülmüyor; clipboard_history'de süzgeç öncesinden kalma anahtar/parola kalıpları var (7 gün saklama siler). |

**Testler:** 57/57 (+1 canlı SKIP), lint geçti, eval 6 paket 1.00. **G-SEC:** dört ölçüt kodda; kapanış için Eray'ın
canlı "yapma" denemesi gerekiyor (ADR-013 "Ölçüt durumu").

**Eray'a soruldu:** clipboard_history'deki eski gizli kayıtlar elle silinsin mi (geri alınamaz; aksi halde 7 günde
kendiliğinden silinir)?

### Claude oturumu — Canlı test 2: algı, varlık ve duygu otoritesi ✅ (2026-11-18 akşam; birim testli, canlıda DOĞRULANMADI)

**Eray'ın bulguları:** otururken "beni sallayıp durma"; yüz okşanınca "yanağım yanıyor"; göğse dürtmede "pokenin anlamı
ne"; Opera'yı kapatmak için onay + "Onaylıyorum" ret sayıldı; PC başından kalkınca sesli söylendi, tek özürle barıştı;
video izlerken "sana bakıyorum"; ayak bilekten kesik; şefkatli ses yüksek. İstek: tüm parametrelere bakan, başka
işlerde de kullanılacak ayrıntılı **duygu takip modülü**.

**Kök nedenler (loglar):** frontend her tutuşun ilk hız sıçramasını / düşüşü / oturmayı "sert sallama" sayıyordu;
sürükleme sonrası `click` hayalet dürtme; kafa bölgesi dinlenme pozundaki model kutusuna göre → oturunca hep "cheek";
**12:18 sallaması `run_all` → `pet_visual_test`'in canlı Lucy'ye bağlanmasından**; prompta ham dict + İngilizce bölge +
ömür boyu sayaç sızıyordu; duygu nedensiz, dokunma öfkesi/ihmal kırgınlık bırakmıyordu; `patience or 0.68`;
`initiative` Eray yokken konuşuyordu; Omni açıkken `watching` hiç başlamıyordu; kapatma aracı yoktu; onay ayrıştırıcı
alt dize; three.js `Box3` SkinnedMesh kutusunu önbellekliyordu.

| Faz | Commit | Ne |
|---|---|---|
| A | `ecef462` | `perception/touch_gate.py` (ADR-033) + prompt hijyeni + frontend sallama/hayalet dürtme/kafa bölgesi + canlı testler yalnız `--live` |
| B | `352bd84` | `core/presence/` (ADR-032): Eray idle/away → kendiliğinden sesli konuşma yok; dönüş kaydı |
| C | `942ae62` | `soul/affect/` (ADR-031): nedenli değerlendirme, kırgınlık defteri, sayısız prompt bloğu, şefkatte yumuşak+kısık ses; mood şema 2 + göç yedeği; `character_state` duygu aynası salt okunur |
| D | `b30260f` | `core/activity/feeders/media.py`: ses + medya penceresi → `watching`; sohbet sesli videoyu ezmez |
| E | `930e97a` | `tools/close_app.py` (ADR-030, R1 onaysız + doğrulama), `mind/approval.py` (ret kazanır; G-SEC (a) kodda), arka plan onayı 120 sn zaman aşımı. **Kilitli `core/brain_*` dosyalarına Eray'ın onayladığı plan kapsamında dokunuldu.** |
| F | `4714b29` | `avatar.js` kenarda %8 kaldırma + kemik tabanlı zemin; `LEDGE_SIT_DROP_RATIO` 0.29 → 0.37 (kalça kenarda kalır) |

**Bayraklar (hepsi varsayılan açık, `data/preferences.json` ile kapatılabilir):** `perception.touch_gate`,
`presence.enabled`, `affect.v2`. **Testler:** `touch_gate_test`, `presence_test`, `affect_test`, `media_feeder_test`,
`approval_tools_test`, `ledge_feet_test` (+ güncellenen eski testler); tam koşu 50/50 (+1 canlı SKIP), lint geçti,
eval 6 paket 1.00 (yeni `affect`).

**Bilinen sınırlar:** söz değerlendirmesi hâlâ regex; frontend `interactionController` yerel görsel duygu tahmini
(backend `lucy_emotion` ile eziliyor) kaldı; SMTC (Windows medya oturumu) kanıtı yok (`winsdk` kurulumu Eray onayı);
ayak payı %8 tahmini — canlıda bakılmalı; Cartesia/ElevenLabs yolları eski anahtar kelime tonunu kullanıyor (Fish
varsayılan yol yeni ifade eşlemesinde).

**Kayıt — Tepki projesi (çözülmedi, roadmap 5e):** art arda gerçekten sallanınca sinirleniyor ama bedenle karşılık
vermiyor (eli itme, uzaklaşma, sırt dönme). Girdi `AFFECT_CHANGED` + `expression()`; karar Body Director'da.

### Claude oturumu — K2 gerçek gülme algısı: GÖLGE MOD ✅ (2026-11-18, commit YOK — Eray isteyince)

**Model:** Eray onayıyla indirildi.
- Kaynak: Qualcomm AI Hub YamNet v0.66.0, float ONNX, MIT lisans. Resmî `huggingface.co/qualcomm/YamNet` manifesti → Qualcomm S3 (`yamnet-onnx-float.zip`, 13,893,349 bayt, sha256 `cf08212c…abd309`).
- Yer: `model/yamnet/` (`yamnet.onnx`, `yamnet.data`, `labels.txt`, `metadata.json`); git dışı.
- Girdi [1,1,96,64] log-mel, çıktı [1,521] **ham logit** (sigmoid kodda uygulanır).

**Büyük iş şablonu:**
- Okuduğu otorite: yalnız mikrofon parçası (dinleyici). Yazdığı: yalnız kendi RAM halkası + `system.log` `laughter`.
- Bayrak: `laughter.enabled` (kapalı doğar), `laughter.threshold` (0.35, kalibre edilecek).
- Olay: yok. `event_bus.py`'de başka oturumun commit'lenmemiş işi olduğu için LAUGHTER konusu eklenmedi; K3'te eklenecek.
- Risk: R0, yerel algı, davranış değiştirmez.
- Kapatma: bayrak kapalı ya da `model/yamnet` silinir.

| Dosya | Ne |
|:---|:---|
| `perception/laughter.py` (yeni) | YAMNet log-mel ön işlemesi numpy ile (16 kHz, 25/10 ms, 64 mel, 125–7500 Hz, log+0.001, 96/48 yama). `analyze()` → gülme/konuşma olasılığı, süre, en güçlü sınıf. `observe()` arka planda puanlar + loglar (gölge mod), `recent()` |
| `voice/listener.py` | `listen_once`: STT'den sonra hem ATILAN ("Altyazı M.K.") hem kabul edilen parça `_observe_laughter` ile gözlenir (bayrak kapalıyken hiçbir şey yapmaz) |
| `core/config.py` | `laughter.enabled`, `laughter.threshold` |
| `tools/laugh_probe.py` (yeni) | Kalibrasyon: N gülme + N konuşma kaydı → puan tablosu → yanlış pozitif ≤ %5 veren en iyi eşik; kayıtlar `data/laugh_samples/` (git dışı, `.gitignore`) |
| `tests/laughter_test.py` (yeni) | 25 kontrol: ön işleme biçimleri, model akıl sağlığı (sessizlik→Silence, 1 kHz→Beep/Sine, gürültü→White noise, hiçbiri gülme değil), gölge mod, bağlantı |

**Doğrulama:** `tests/laughter_test.py` 25/25; `python tests/run_all.py` 44/44; lint GEÇTİ (mypy 10 hedef). Model CPU'da ~5 ms/yama.
**CANLI / GERÇEK GÜLME İLE DOĞRULANMADI.** Sıradaki adımlar:
1. Eray: `python -m tools.laugh_probe` → 6 gerçek gülme + 6 konuşma; önerilen eşik raporlanır.
2. Eşik iyiyse `data/preferences.json` → `"laughter": {"enabled": true, "threshold": X}` → birkaç gün gölge modda `system.log` `laughter` satırları izlenir.
3. Sonra K3: LAUGHTER olayı → ruh hali + şaka defteri. Lucy konuşurken gülmeyi de yakala; gülme barge-in sayılmasın.


### Claude oturumu — Aşama 2a: etkinlik otoritesi ✅ (2026-11-18)

Lucy'nin "şu an ne yapıyorum" kaydı artık TEK yerde ve yalnız kanıtla (ADR-017 güncellemesi). Kilitli dosyaya dokunulmadı.

| Dosya | Ne |
|:---|:---|
| `core/activity/registry.py` (yeni) | Tür kaydı (`register_kind`): focus/background katmanı, öncelik, kanıt süresi. Besleyicili: conversing, watching, working; tanımlı ama besleyicisiz: reading, researching, browsing, coding, listening_music, sleeping |
| `core/activity/machine.py` (yeni) | Saf makine: kanıtsız etkinlik yok; eşzamanlı etkinlikler (odak/duraklatılan/arka plan, türetilmiş); bayat kanıt kaynağına sorulur (probe), doğrulanamazsa biter; olay sözleşmesi v1 |
| `core/activity/__init__.py` (yeni) | Kapı: kalıcılık `data/activity.json` (`JARVIS_ACTIVITY_FILE`, gecikmeli tek yazım), `activity.changed` yayını, `user.activity`/`lucy.spoke` bağları, `prompt_line()` (ayar `activity.prompt_line`), `describe()` |
| `core/nervous_system/event_bus.py` | `ACTIVITY_CHANGED` konusu |
| `core/state_schema.py` | `activity` şeması v1 |
| `tools/video.py` | `is_playing()` (dinleme + son 20 sn gerçek ses), `_note_audio` besleyicisi, YouTube etiketi yalnız başlıkta görülünce, dinleme bitince `end` |
| `core/tasks.py` | Görev başlayınca `working` (probe = gerçek durum), bitince `end(outcome=status)` |
| `core/inner_monologue.py` | Döngü adımında `activity.tick()` (kanıt kontrolü) |
| `core/nervous_system/consciousness.py` | `lucy_activity` alanı + "Şu an yaptığın (kanıtlı): …" satırı |
| `server.py`, `frontend/js/debugPanel.js` | Sağlık → `-- Etkinlik: … --` |
| `tests/activity_test.py` (yeni), `tests/run_all.py`, `tools/lint.py` | 50 test; testler üretim `data/activity.json`'a yazmaz; mypy hedefine `core.activity` |

**Test:** `tests/activity_test.py` 50/50; `python tests/run_all.py` 42 PASS + 1 SKIP (görsel, sunucu kapalı); `python tools/lint.py` GEÇTİ (mypy 10 hedef); `node tools/js_check.mjs` 0 hata.
**Canlı deneme (kısmi, 2026-11-18 11:42–11:46; Claude, `run_jarvis3d.py` + `/api/command` + `/api/debug/health`):**
- ✅ Açılış: kayıt boş (odak yok = "Dinleniyorum"); önceki oturumdan diriltilen etkinlik yok.
- ✅ Yazılı mesaj ("Lucy, şu an ne yapıyorsun?") → `conversing` odak, kanıt `user.activity`.
- ✅ Lucy'nin cevabı kayıtla uyumlu: "Seninle konuşuyorum ya…" (uydurma etkinlik yok).
- ✅ 150 sn sessizlik → `ended conversing (kanıt süresi doldu)`.
- ⏳ Video (watching + YouTube etiketi + sohbetle duraklatma/geri gelme + kapatınca düşme) ve görev (`working`) canlıda
  DENENMEDİ: gerçek video sesi ve Eray'ın "birlikte izleyelim" demesi gerekiyor.
**Bilinen sınır:** video kanıtı sistem sesi; müzik çalıyorsa da "Bir video izliyorum" denir (gerçek oynatma doğrulayıcısı Aşama 3). `activity.changed`'in henüz dinleyicisi yok (hedef: kişilik, Body Director, Agenda, bellek). `worker_agent._TASKS` besleyici değil.

### Claude oturumu — Ana vizyon, envanter ve kalıcı belgeler ✅ (2026-11-18, KOD DEĞİŞMEDİ)

Eray'ın "Lucy master vision" direktifi + aynı gün verdiği 5 ek talimat (yetenek kazanma, CORE/EXTENSIONS/STAGING/DATA
ayrımı, git/GitHub/bağımsız yedek, G-SEC geçidi, bellek depolama kararının açık bırakılması) belgelere işlendi.

| Dosya | Ne |
|:---|:---|
| `docs/LUCY_VISION.md` (yeni) | Vizyonun Türkçe tam aktarımı + Ek A özgün İngilizce direktif (birebir) + Ek B ek talimatlar (birebir) |
| `docs/ARCHITECTURE.md` (yeniden) | Gerçek süreç yapısı, gerçek bus kablolaması, 41 satırlık envanter (etiketli), yetenek haritası, hedef mimari (★ = Planlı), yetenek kazanma, katman yerleşimi, veri sınıfları, koruma katmanları, 5 veri akışı, 20 değişmez ilke |
| `docs/ARCHITECTURE_DECISIONS.md` (yeni) | ADR-001…029 + 15 açık karar |
| `docs/DEVELOPMENT_ROADMAP.md` (yeni) | Tek etkin plan: Aşama 0–9 + K/B/D/Y izleri + G-SEC + önerilen sıra |
| `CLAUDE.md`, `.kilo/rules/handoff-protocol.md` | Yollar düzeldi (`docs/`), okuma sırası, bütün-sistem kuralı, değişmez kurallar |
| `docs/MODULE_MAP.md`, `docs/PET_FIZIK.md`, `docs/YOL_HARITASI.md`, `docs/LUCY_KARAKTER_PLANI.md` | Bayat satırlar düzeldi; YOL_HARITASI "tarihî" işaretlendi |

**Kanıtlı yeni bulgular** (ayrıntı `docs/ARCHITECTURE.md` §3–4, §8):
- Sesli onayda "yapma" / "devam etme" ONAY sayılıyor (`mind/dialog_loop.py:244`, `:990`, alt-dize eşleşmesi).
- `core/worker_agent.py:77 → tool_synthesizer` LLM'in yazdığı Python'u onaysız çalıştırıyor → **G-SEC açık çelişki** (ADR-013).
- Uzak git deposu yok; `memory/jarvis.db`, `data/*.json`, `model/` hiçbir düzenli yedekte değil. Avatarın tek kopyası 3 günlük, aynı diskte, eksik (`lucyHome.vrm` yok).
- `.env` ve `data/api_token.txt` geçmişte hiç commit edilmemiş ✔.
- 6 bus topic'i ölü, 3'ü dinleyicisiz; Lucy'nin "ne yapıyorum" kaydı yok; avatar gerçek etkinliği yansıtmıyor.
- Click-through yok; görev çubuğu algısı yok; animasyonların üst bilgisi yok.

**Eray kararları:** belge dili Türkçe; güvenlik borcu ertelendi + G-SEC değişmez; tarayıcı = Eray'ın gerçek Opera'sı, tam erişim (yetenek ≠ izin); otonom profil: okuma/izleme serbest, gerisi onaylı, günlük maliyet tavanı.
**Sıradaki:** Aşama 2 (roadmap). Açık kararlar `docs/ARCHITECTURE_DECISIONS.md` sonunda (15 madde; en acili #13: canlı `tool_synthesizer` yolu).

### Claude oturumu — KARAKTER PLANI Adım 1: karakter çekirdeği ✅ (2026-11-18)

**Yeni yön belgesi:** `docs/LUCY_KARAKTER_PLANI.md`. Eray'ın şartı: SIFIR YAPAYLIK.
- Hız için hazır cümle, önceden üretilmiş nida ya da sabit replik YOK.
- Ortak şakalar ancak Eray GERÇEKTEN gülünce doğar.
- Lucy yeri gelince Eray'ı (sevgiyle) zorbalar.
- Kod cümle yazmaz; yalnız durum ve izin bildirir.

Adım sırası: 1 karakter çekirdeği → 2 gerçek gülme algısı (YAMNet, **indirme izni gerekir**) → 3 kendiliğinden ortak şakalar → 4 ortak anılar/ilişki → 5 özel iç ses + benlik dosyası → 6 gerçek hız (dolgusuz).

| Konu | Ne değişti | Dosya |
|:---|:---|:---|
| **Persona** | §1–7 yeniden yazıldı. Asistan değil, kendi benliği olan biri. Kuru/gözlemci mizah (ezber espri yok). Sevgiyle zorbalık + sınırları. Kademeli kırgınlık. Her cevap soru değil, susmak da cevap. "Aynı turda yumuşarsın" KALDIRILDI. Yetenek/kimlik/görünüş bölümleri aynı. | `config/persona.yaml` |
| **Kademeli barışma** | Tatlı hitap küslüğü bitirmez. Samimi özür (≥0.35) bir tur kısaltır. Barışma: çok samimi özür (≥0.6) + özürden ÖNCEKİ öfke <0.20. Hakaretin hemen ardından tek özür barıştırmaz. Aynı kırılma 24 saatte tekrarlanırsa +1/+2 tur, kırgınlık artar, isteme "bu kırılma ilk değil" girer. `[RUH HALİ]` satırına `repair_loop` aşaması eklenir ("SOĞUK", "NAZLI/YUMUŞUYOR"). "Aynı turda yumuşa" ve "çabuk yumuşa" talimatları kaldırıldı. | `soul/mood.py` |
| **Konuşma durumu** | Yeni `soul/conversation.py`. `[TAKILMA İZNİ]` açık/ölçülü/kapalı + gerekçe (Eray'ın son mesajında yorgunluk/üzüntü/hastalık → kapalı; acil iş → ölçülü; Lucy çok kızgın → ölçülü; bağ yakın/arkadaş → açık; gece 2–6 → açık). `[KONUŞMA ÇEŞİTLİLİĞİ]`: Lucy'nin kendi son 5 cümlesinden soru oranı, tekrar eden açılış, tekrar eden 3'lü kalıp (yalnız gerekiyorsa). İkisi de bilinç bloğunda, kurallarla birlikte. | `soul/conversation.py`, `core/nervous_system/consciousness.py` |

**Test:** `tests/character_step1_test.py` 28/28. `tests/features_test.py` yeni sözleşmeye güncellendi (ilk özür barıştırmaz, birkaç samimi turda barışır). Tam koşu yeşil, lint GEÇTİ.
**Canlı bakılacak:**
- Kırdıktan sonra "özür dilerim" → hemen barışmamalı, 2–3 samimi adımda yumuşamalı.
- Saçma bir şey yap → takılmalı / dalga geçmeli.
- "Çok yoruldum" de → şefkatli olmalı, dalga geçmemeli.
- `python -m tools.liveliness --since 2026-11-18` → soru oranı < 0.30, en sık açılış payı < 0.08.

**Sıradaki: Adım 2 (gerçek gülme algısı).** YAMNet ONNX (~15 MB) indirilecek → Eray'dan izin al. Sonra `tools/laugh_probe.py` ile Eray'ın 10 gülme + 10 konuşma kaydında isabet ölç (yanlış pozitif < %5).

### Claude oturumu — Canlı test (04:12–04:17) düzeltmeleri ✅ (2026-11-18)

Eray'ın canlı testi (Adım 1/2/3a sonrası): cevaplar daha hızlı. `first_audio` p50 4.1 sn: STT 1.66 → ilk token 3.28 → ilk cümle 3.58 → ilk ses 4.14 sn (n=5).
Bulunan sorunlar ve çözümleri, her biri AYRI commit:

| Commit | Sorun | Kök neden | Düzeltme |
|:---|:---|:---|:---|
| `79e478f` (A) | Okşama/dürtme/sallama/oturmaya HİÇ sesli tepki yok | **Kilo B.3 regresyonu (`0453e2c`)**: eski `main._bind_interaction_reactor` `interaction_react.set_brain/set_busy_fns` çağırıyordu; `mind/touch_reflex` yalnız kendi kopyasını tuttu → `interaction_react._brain is None` → iç ses `""` | `touch_reflex.set_brain/set_busy_fns` `interaction_react`'i de bağlar; pencereye oturunca `"sit"` olayı; iç ses sözlüğüne shake/harsh_shake/sit. Test `roentgen_fix_a_test.py` gerçek bağlama yolunu kullanır (düzeltmesiz kırmızı olduğu doğrulandı). |
| `e913546` (B) | "Operayı kapatır mısın", "sekmesini kapatır mısın" çalışmadı; "kapatıyorum" dedi; Opera'yı adı sandı | `fast_lane._CMD_WORD_RE` yalnız çıplak kökü (`\bkapat\b`) yakalıyordu → kibar istek ≤72 karakter "chat" → araçsız tur → uydurma | Kök + kibar istek ekleri (`-ır mısın`, `-ar mısın`, `-abilir`, `-sana`, `-ıver`, `kaydeder`). `-ın/-in` bilerek yok ("yazın" = mevsim). Eval'de yeni çevrimdışı `lane` paketi (17 vaka, kapı 1.00). |
| `98d39f7` (C) | Pencere kenarına oturma çok dar (yalnız ayak bilekleri kenardayken) | `pick_ledge` ayak tabanını üst kenara ±70 px istiyordu | `pick_ledge/find_ledge` isteğe bağlı `tol_above/tol_below` (verilmezse eski ±tol). Bırakmada ayak üst kenarın 70 px üstünden pencere boyunun %45 altına kadar (`LEDGE_DROP_BELOW_RATIO`). |

**E — Havada tutunca düşmeye devam ediyor (Eray, aynı gün):**
- Kök neden: tutma başlayınca `_dropping` kapanmıyordu. `_pump_moves` her karede yerçekimini sürdürdü; fare durunca Lucy elden kayıyordu.
- Ayrıca sürükleme ancak fare 6 px kıpırdayınca başlıyordu; havada basıp fareyi sabit tutunca tutma hiç başlamıyordu.
- Düzeltme (`body/touch.py`): tutma başlangıcı tek yerde, `_begin_grab`. Düşüşü anında bitirir. Lucy düşerken basılırsa 6 px beklenmeden hemen yakalanır.
- Düzeltme (`body/locomotion.py`): `_pump_moves` sürüklenirken yerçekimi uygulamaz (emniyet).
- Test: `tests/pet_window_test.py` 10b — düşerken yakala, 1 sn fare sabit → konum değişmez; tutarken düşme bayrağı açılsa bile yerçekimi yok. 31/31.
- Ekransız Qt duman testi (`tools/pet_qt_smoke.py`) PASS.

**D — Oturunca ayak kesilmesi: YENİDEN ÜRETİLEMEDİ, kod değişmedi.** Ölçümler:
- Frontend yalnız sunucuyla yerleşik tarayıcıda 300×450 açıldı, `ledge_sitting` (Sitting_idle) pozunda 6 sn örneklendi.
- En alçak nokta `rightToes` y=0.028 m: alt kenarın ~7 px ÜSTÜNDE.
- Kalça y=0.559 m = model boyunun %32'si; kabuk kaydırması `LEDGE_SIT_DROP_RATIO` 0.29 ile uyumlu.
- `groundState` hedef 0 (kutu ayakta duruşla aynı alt noktayı veriyor; bu pozda zararsız).
- Pencere `WindowStaysOnTopHint` ile açılıyor, maske (`setMask`) yok.
- Bugünkü oturma logu tutarlı: `top=245 pet y=-75 h=450 drop=130`.

Sonraki adım: Eray'dan kesilmenin ekran görüntüsü. Şunu ayırt etmek lazım:
- (a) parmaklar Lucy penceresinin alt kenarında mı kesiliyor,
- (b) bacaklar oturduğu pencerenin arkasında mı kalıyor,
- (c) ekranın/görev çubuğunun altına mı taşıyor.

Not: WebGL tuvali saydam olduğu için tarayıcı ekran görüntüsü siyah çıkıyor; Qt'de `tools/pet_ledge_probe.py` kullanılmalı.

**Kapsam dışı, sıradaki:**
- Sohbet şeridinde `turn_plan` 0.44–0.59 sn (bellek geri çağırma).
- Anında affetme ("bu seferlik unutuyorum") → Adım 4.
- Frontend `interactionController` kendi `annoyance=1.00` değerini tutuyor → Adım 3b.
- Canlılık ölçümü artık `python -m tools.liveliness --since 2026-11-18` ile yapılmalı (200 satırlık pencere çoğunlukla eski satırlar).

**Test:** `python tests/run_all.py` → 40/40 (+1 SKIP görsel). Lint GEÇTİ. `python -m tools.eval` → tüm paketler 1.00.
**Canlı bakılacak:**
- Okşa, dürt, salla → kısa sesli tepki (`system.log` `speech`/`initiative` satırları).
- Pencereye bırak → geniş aralıkta oturur, oturunca tepki verir.
- "Operayı kapatır mısın" → `[ROUTER]` araç şeridi, pencere gerçekten kapanır.

### Claude oturumu — Röntgen Adım 3a: tek duygu kaynağı (prompt tarafı) ✅ (2026-11-18)

Ayrı commit. Canlıda ayırt etme: Lucy'nin kendi duygusundan bahsederken tutarlı olması, sallamaya gerçekten kızması, canlı tepkilerin ruh haline uyması.

| Konu | Ne değişti | Dosya |
|:---|:---|:---|
| **Tek duygu kaynağı** | Bilinç bloğu, iç ses ve snapshot duyguyu YALNIZ `soul/mood`'dan alır (`mood.status()`); `affection/annoyance` artık mood'dan türetilir (`consciousness.mood_feelings`). `character_state.emotion` yalnız `avatar_expression` alanında. `self_state.snippet()` ruh hali satırını ve "TEK DOĞRU KAYNAK" başlığını bıraktı → "BEDEN VE EYLEM KAYDIN". | `core/nervous_system/consciousness.py`, `core/self_state.py` |
| **Sallama → öfke** | Sallama artık `anger +0.10·i`, `hurt +0.03·i` da üretir (eskiden yalnız sabır → "öfkesiz furious"). Baş okşama sabrı `+0.06·i` toparlar. `note()` ve `apply_headpat()` önce zaman sönümünü uygular (dokunmada da zaman akar). | `server.py`, `soul/mood.py` |
| **"Asistan" çelişkisi** | `persona.yaml` `live_system` ve `live_voice` yedek sistemi "asistan" demez. | `config/persona.yaml`, `core/live_voice.py` |
| **Canlı tepki ruh hali** | `live_voice` sistemine o anki `[RUH HALİ]` satırı eklenir; önbellek cümleleri üretildiği ruh haliyle etiketlenir, ruh hali değişince atılır (keyifliyken üretilen cümle küskünken söylenmez). | `core/live_voice.py` |

**Test:** `tests/roentgen_step3a_test.py` 16/16; `tests/pet_state_test.py` yeni sözleşmeye güncellendi (snippet ruh hali YAZMAZ). Tam koşu yeşil, lint GEÇTİ.

### Claude oturumu — Röntgen Adım 2: gecikme ✅ (2026-11-18)

Eray'ın kararı: birbirinden kolay ayrılan adımlar üst üste yapılır, canlı test toplu yapılır. **Her adım AYRI commit** —
canlıda sorun çıkarsa `git revert <adım commit'i>` ile kaynak ayrılır. Log kategorileri: Adım 1 → `speech`, Adım 2 → `prefetch`.

| Konu | Ne değişti | Dosya |
|:---|:---|:---|
| **Bellek ön-getirme** | Sesli modda router çağrılmadan ÖNCE `jarvis.prefetch_memory(text)` bellek geri çağırmayı başlatır; `ask` aynı mesaj için hazır sonucu alır (≤4 sn bekler, aşarsa bağlamsız). Eskiden router + bellek SERİ bekleniyordu. Genel modül: `core/turn/prefetch.py` (`start/take`, hata/zaman aşımı → `system.log` `prefetch`). | `core/turn/prefetch.py` (yeni), `core/brain.py` (`prefetch_memory`, `_prev_user_text`, `MEMORY_PREFETCH_WAIT`), `mind/dialog_loop.py` |
| **plan_turn sınırlı** | Router ≤8 sn (aşarsa `router.fallback_route` yerel rota), bellek ≤4 sn; havuz `shutdown(wait=False)` (eskiden `with` yavaş belleği bekliyordu). Not `plan.notes`'a düşer. | `core/turn/pipeline.py`, `core/router.py` (`fallback_route` ayrıldı) |
| **Ruh hali yazımı** | `mood._save` RAM'i anında günceller, diske 1 sn sonra TEK yazım (tur başına 2-3 senkron yazım vardı). `mood.flush()`; `atexit` + `lifecycle.register("mood", mood.flush)`. | `soul/mood.py`, `main.py` |
| **Panel modu** | `/api/lucy/mode` disk yazan `state_manager` işini `asyncio.to_thread(_apply_lucy_mode)` ile olay döngüsü DIŞINDA yapar. | `server.py` |

**Bilinçli YAPILMADI:** bus handler'larını arka plana almak (`USER_ACTIVITY` → inner_monologue/initiative). Handler'lar hafif; sıralama varsayımlarını bozma riski kazançtan büyük. Canlı `latency` verisinde görünürse ayrı iş.
**Test:** `tests/roentgen_step2_test.py` 22/22. `python tests/run_all.py` → **37/37** (+1 SKIP görsel). Lint GEÇTİ.
**Canlı bakılacak:** araçlı sesli komutlarda (`router` çağrılan turlar) `python -m core.latency` → `llm_first_*` ve `first_audio` düşmeli; `system.log` `prefetch` uyarısı sık çıkıyorsa bellek yavaş. Kapatıp açınca ruh hali korunmalı (flush).

### Claude oturumu — Röntgen Adım 1: kanama durdurma ✅ (2026-11-18, Eray "tam yetki" verdi — kilitli dosyalar dahil)

| Konu | Ne değişti | Dosya |
|:---|:---|:---|
| **Ruh hali sözlüğü** | `_hits` kelime BAŞINDAN eşleşir (ekler serbest: "aptalsın" eşleşir, "başka"daki "şaka" eşleşmez). "kapat" hakaret listesinden çıktı. "canım sıkıldı/yandı/çıktı…" deyimleri sevgi sayılmaz (`_IDIOMS_RE`). | `soul/mood.py` |
| **Küslük sayacı** | Sohbet (akış) şeridi de `on_lucy_reply` çağırır; ortak yardımcı `brain._after_lucy_reply`. Sesli sohbette küslük artık bitiyor. | `core/brain.py` |
| **Etiket hijyeni** | Tek temizleyici `repeat_guard.strip_tags` (sınır 24 → 80 karakter). Asistan geçmişi (`_sanitize_history`, eski DB satırları dahil), gist (yazarken + okurken), tekrar hafızası, watch_react, iç ses temizlenir. "[Arka Plan Özeti]" de geçmişten silinir. | `core/mind/repeat_guard.py`, `core/brain.py`, `core/memory_gist.py`, `core/watch_react.py`, `core/consciousness.py` |
| **Bilinç bloğu** | "Tekrar etme" listesi EN YENİ 10 cümle, en yeni önce (`recent_block()`); kurallar (beden, inisiyatif, yapamadığın eylemler, self_state) önce, uzun listeler sonda → 2400 sınırı yalnız listeyi kısaltır. | `core/nervous_system/consciousness.py` |
| **Ses kapısı** | `dialog_loop._say`: refleks, veto, eylem onayı, canlı durum, ana cevap ve uyanma yolu söylenemezse `_DEFERRED_SPEECH`'e ertelenir + `system.log` `speech` uyarısı. Uyanma yolu artık `send_chat` yapar ve `summarize_for_speech` kullanır. | `mind/dialog_loop.py` |
| **İptal cümlesi** | "Tamam, işlemi durdurdum." → `brain.CANCEL_LINE`; geçmişe/tekrar hafızasına/ruh haline YAZILMAZ (15 kez kayda girip kalıp olmuştu). | `core/brain.py` |
| **LLM jesti** | `[anim]` → kullanıcı istediyse `source="user"`, değilse `"speech"` (taban pozu değiştiremez). `gesture.WHY_REQUESTED` sabiti. | `core/brain.py`, `core/mind/gesture.py` |
| **Kenara oturma** | `_set_pose("ledge_sitting") is False` ise `_sitting` geri alınır, dosyaya yazılmaz. | `body/ledge.py` |
| **Tek iniş saati** | Kabuk kaydı `LANDING_SEC*1000+60` ms (eskiden 750 < 900), JS `LANDING_MS = 900` (eskiden 700). `posture.current()/snapshot()` landing→standing geçişini `POSTURE_CHANGED` ile yayınlar. | `body/locomotion.py`, `frontend/js/avatar.js`, `core/posture/__init__.py` |
| **Yerde otururken yürüme** | `body.bridge._may_walk`: oturuyor/yatıyorsa önce makineye `standing` sorulur (`source` yoksa "user"); otomatik istek reddedilir. | `body/bridge.py` |

**Zaten çözülmüş çıktı (kod değişmedi):** `behavior.poke is not a function` (son görülme 11-16 22:31; fonksiyon 11-17 taban commit'inde var), `_maybe_roam` (kodda başvuru kalmadı), `walk_dir='zipla'` (bir testin bilinmeyen yön kontrolüydü; Adım 0'dan beri test logları ayrı).
**Test:** `tests/roentgen_step1_test.py` 41/41. `python tests/run_all.py` → **36/36** (+1 SKIP görsel). `python tools/lint.py` GEÇTİ (BLE001 724, artış yok).
**Canlı deneme YAPILMADI.** Bakılacaklar: "pencereyi kapat" sonrası Lucy kırılmamalı; sesli sohbette küslük birkaç turda bitmeli; Eray konuşurken gelen cevap kaybolmadan sonra okunmalı (`system.log` `speech` kategorisi); cevaplar "[anim: eğil, ifade: utangaç] [pause]" kalıbına sıkışmamalı; ardından `python -m tools.liveliness` (tag_rate, question_end_rate tabana göre düşmeli).

### Claude oturumu — Röntgen Adım 0: ölçüm tabanı ✅ (2026-11-18)

| Konu | Ne değişti |
|:---|:---|
| **Test logları ayrıldı** | `tests/run_all.py` alt süreçlere `JARVIS_LOG_DIR=logs/test` verir. `core/latency.py` ve `core/metrics.py` artık `JARVIS_LOG_DIR`'e uyuyor (eskiden sabit `logs/`). Üretim `logs/system.log`, `latency_*`, `metrics.jsonl`, `agents.jsonl`, `events.jsonl` test gürültüsünden arındı. Doğrulandı: tam koşudan sonra üretim `latency_2026-11-18.jsonl` 14 satırda kaldı. |
| **`tools/liveliness.py` (yeni)** | `memory/jarvis.db`'yi SALT-OKUNUR açar, hiçbir şey yazmaz. Metrikler: açılış çeşitliliği, en sık açılışın payı, `?` ile bitme oranı, etiket oranı, hitap ("canım"…) oranı, birebir tekrar, 3-gram tekrarı, kalıp cümleler, sızıntılar (markdown/DSML/"asistanım"/"dil modeli"), "niye cevap vermedin" şikâyetleri, cevapsız kullanıcı satırları, gerçek sesli turlardan `first_audio`. Rapor `logs/eval/liveliness_<zaman>.json` dosyasına yazılır, önceki raporla ✓/✗ okla karşılaştırılır. Çalıştırma: `python -m tools.liveliness [--last N] [--since YYYY-MM-DD]`. |
| **Taban çizgisi** (son 200 satır, 11-15 → 11-17) | açılış çeşitliliği 0.505, en sık açılış "tamam" (pay 0.14), `?` oranı **0.485**, etiket oranı **0.43**, hitap oranı 0.24, birebir tekrar 0.03, 3-gram tekrarı 0.065, kalıp cümleler 0.05, sızıntı 0.0, şikâyet 3, cevapsız 1. En çok tekrarlanan 3-gram «bir şey mi» ×25. Kayıt: `logs/eval/liveliness_20261118_033318.json`. |
| **first_audio** | Ölçüm yolu yerinde (`voice/listener.py:602` turu başlatır, `voice/speaker.py:500` ilk sesi işaretler). Dalga 3'ten beri **canlı sesli tur hiç kaydedilmedi**; eldeki `latency_*` satırları test kaynaklıydı. İlk canlı sesli denemeden sonra `python -m tools.liveliness` p50/p95 değerlerini gösterecek. |
| **Lint** | F401 tavanı 66'dan 65'e düşürüldü (gerçek sayı 65). |

**Test:** `tests/liveliness_test.py` 22/22. `python tests/run_all.py` → **35/35** (+1 SKIP: `pet_visual_test`, sunucu kapalıydı). `python tools/lint.py` GEÇTİ.
**Not:** Testler hâlâ `data/usage.json` gibi üretim veri dosyalarına yazabilir; bu Adım 0'ın kapsamı dışında kaldı (yalnız loglar ayrıldı).
**Sıradaki:** Adım 1 (kanama durdurma). Kilitli çekirdeğe dokunduğu için Eray'ın onayı gerekli. Her alt düzeltmeden sonra `python -m tools.liveliness` ile tabanla karşılaştır.

### Claude oturumu — Derin röntgen raporu (2026-11-18, KOD DEĞİŞMEDİ) 🔍

Tam rapor: **`docs/LUCY_ROENTGEN_2026-11-18.md`** (5 bölüm: kişilik/log analizi, güçlü yanlar, çürümeler, öncelikli özellikler, Adım 0-7 yol haritası).
Kaynak: `memory/jarvis.db` (778 Lucy satırı), `logs/*`, `data/mood.json|character_state.json|lucy_state.json`, persona/soul/mind/body/frontend.

**Kanıtlı en kritik bulgular (elle doğrulananlar ✔):**

| # | Bulgu | Yer |
|:--|:---|:---|
| 1 | ✔ "kapat" `_INSULT`'ta + alt-dize eşleşmesi → "pencereyi kapat" = hakaret; "canım sıkıldı" = sevgi | `soul/mood.py:113`, `:233` |
| 2 | ✔ "Tekrar etme" listesi en ESKİ 10 cümleyi veriyor (`recent(20)` eskiden yeniye, blok `[:10]`) | `core/nervous_system/consciousness.py:52,85`, `core/mind/repeat_guard.py:80` |
| 3 | ✔ `mood.on_lucy_reply` yalnız araç şeridinde → sesli sohbette küslük sayacı hiç azalmıyor | `core/brain.py:1291` (akış `:985-995` erken döner) |
| 4 | Etiket temizleme regex'i ≤24 kr → `[anim: eğil, ifade: utangaç]` geçmişe/gist'e ham yazılıyor, model kalıbı kopyalıyor | `repeat_guard.py:22`, `consciousness.py:51` |
| 5 | 7 ayrı duygu deposu; prompt'ta iki "TEK DOĞRU KAYNAK" bloğu farklı değer veriyor | `mood.json` vs `character_state.json` vs `interactionController.js:64` |
| 6 | 5 sessiz cevap yutulma noktası (`speaker.speak` False dönüşü yok sayılıyor) | `mind/dialog_loop.py:1059,1287,1313,1325,1380` |
| 7 | Sesli modda router seri → `plan_turn` paralel havuzu hiç çalışmıyor; tur p50 3.4 sn / p95 11.7 sn | `dialog_loop.py:799`, `core/turn/pipeline.py:84-97` |
| 8 | LLM `[anim]` `source="rule"` → zeminde taban pozu değiştirebiliyor; `_sit_on_ledge` gate sonucunu yok sayıyor; iniş zamanı 3 yerde (0.9 sn / 700 ms / 750 ms) | `brain.py:179`, `body/ledge.py:120-134`, `machine.py:39`, `avatar.js:970` |
| 9 | 14 bus topic'inden 6'sı ölü; ARCHITECTURE.md olmayan kablolamayı anlatıyor | `core/nervous_system/event_bus.py` |
| 10 | Testler üretim `system.log`'una yazıyor ("beyin çöktü" ×126 test kaynaklı) | `tests/security_resilience_test.py:140` |

**Loglardaki kişilik kokuları:** "Tamam, işlemi durdurdum." ×15 (barge-in kalıbı yanlış yerde), "canım" %18 satırda, son dönem cevapların %47'si soruyla bitiyor, `[pause]` %43, tek hitap kelimesiyle anında affetme, id 1527 "oturdum işte" (gerçekte tutuluyordu), "…seviyorum seni" cevapsız kaldı.

### Phase A — Nervous System (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `core/nervous_system/event_bus.py` (14 event) | 7 mevcut + 7 yeni topic (HEARTBEAT_TICK, AUTONOMOUS_IMPULSE, USER_GAZE, AUDIO_SPIKE, BOND_CHANGED, RECONCILIATION, AFFECTION_PULSE) |
| Kilo Code | `core/bus.py` → import proxy | Tüm mevcut `from core.bus import` çağrıları çalışıyor |
| Kilo Code | `core/nervous_system/consciousness.py` | `ConsciousnessSnapshot` dataclass (12 alan) + `prompt_block()` + `inner_voice_context()` |
| Kilo Code | `core/consciousness.py` → import proxy | `snapshot()` dict döner; `note_line()`/`recent_lines()`/`too_similar()` delegate |
| Kilo Code | `docs/ARCHITECTURE.md` | 7 organ haritası, veri akışı, 14 olay kataloğu, 10 değişmez ilke |
| Kilo Code | `docs/MODULE_MAP.md` | 7 bölüm, 80+ "X özelliği → dosya" eşlemesi |

### Phase B.1 — Command/Intent Patterns (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `mind/command_patterns.py` | EXIT/SLEEP phrases + BARE_STOP/PAUSE/RESUME/STOP regex'leri |
| Kilo Code | `mind/intent_patterns.py` | ACK/FILLER/QUESTION/COMMAND detection + `_is_valid_speech` + `stt_needs_confirm` |
| Kilo Code | `main.py` küçüldü | Pattern tanımları `mind/` modüllerine taşındı (~79 satır çıkarıldı) |

### Phase B.2 — Bridge + Perception (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `core/nervous_system/frontend_bridge.py` | 4 fonksiyon: `set_state`, `publish_screen_change`, `set_chat_hold`, `send_chat` |
| Kilo Code | `perception/remote_input.py` | `pop_remote_command` — telefon/web komut kuyruğu |
| Kilo Code | `main.py` küçüldü | ~40 satır çıkarıldı; 5 bridge wrapper kaldırıldı, 22 call site güncellendi |

### Phase B.3 — Touch Reflex (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `mind/touch_reflex.py` | `handle_physical_contact` + `set_brain` + `set_busy_fns` |
| Kilo Code | `main.py` küçüldü | `_bind_interaction_reactor`: 50 satır → 14 satır thin wrapper |

### Phase B.4 — Dialog Loop Extraction ✅ (Claude, 2026-11-18)

| İşlem | Detay |
|:---|:---|
| `mind/dialog_loop.py` (yeni) | main.py'deki 14 fonksiyon + modül değişkenleri (`_DEFERRED_SPEECH`, `ANSWER_WINDOW_SEC`, `_JEALOUSY_THREAD`) + import'lar **BİREBİR** taşındı. Doğrulama: 41 üst düzey düğümün `ast.dump`'ı eski main.py ile aynı; `main()` aynı. Davranış değişikliği yok. |
| `main.py` 1427 → 62 satır | Başlatıcı: uyarı/ortam, `main()` (lifecycle + retention kayıtları), `__main__`. Geriye uyumluluk: `main._awaiting_answer`, `main._drain_bg_events` yeniden dışa verilir. |
| Öksüzler silindi | `mind/dialog_utils.py`, `mind/answer_detector.py` (hiçbir yer import etmiyordu). |
| Testler | main.py metnini okuyan 6 kontrol artık `main.py + mind/dialog_loop.py` birleşik kaynağını okuyor (anlam aynı). |

### Claude oturumu — 2026-11-17 akşam (canlı oturum hataları) ✅

Kullanıcının canlı denemesinde (17:06–17:13 logları) bulunan hatalar düzeltildi. Kilo'nun
commit edilmemiş Phase A + B.1–B.3 işi ayrı commit olarak kaydedildi (`0453e2c`), dokunulmadı.
**B.4'e bu oturumda başlanmadı — hâlâ açık (aşağıdaki Bölüm 3 planı geçerli).**

| Commit | Ne | Dosyalar |
|:---|:---|:---|
| `5c77acb` | Dokunma her zaman sesli tepki (VoiceGate `reactive`), Qt dürtme/sallama da tetikler; hitap filtresi ("Pfff,", "Alkış," yutuluyordu); bayat iniş zamanlayıcısı; sohbete tekrar-etme listesi; kulaklık sorusu kaydedilir | `core/mind/voice_gate.py`, `core/interaction_react.py`, `server.py`, `core/addressee.py`, `run_jarvis3d.py`, `core/brain.py`, `main.py` |
| `02c2f32` | **İnisiyatif motoru** `core/mind/initiative.py`: katı sessiz mod KALDIRILDI. Etkinlik (pencere/tam ekran/ses/girdi) + sıkılma + kullanıcı ricası → konuşma/gezinme/kıpırdanma/laf atma; rastgele/sabit zamanlayıcı yok, yalnız tetiklerde | `core/mind/initiative.py` (yeni), `core/inner_monologue.py`, `core/watch_react.py`, `core/jealousy_guard.py`, `core/self_control.py`, `core/state_manager.py` (`restraint`, `set_restraint`, `can()` süre hatası), `core/state_schema.py` (lucy_state v3), `run_jarvis3d.py` (`_initiative_roam`) |
| `adf309a` | **Duyguya bağlı jest** `core/mind/gesture.py`: LLM `[anim]` yalnız öneri; secde/takla/dans yalnız yerinde ya da istenince, 20 sn aralık | `core/mind/gesture.py` (yeni), `core/brain.py` (`_wrap_directives`, `DIRECTIVE_INSTRUCTION`), `core/lucy_presence.py`, `frontend/js/avatar.js` (Bashful/nod/greet), `main.py` (fidget kaydı) |
| `106e40a` | Testler yeni sözleşmeye; hitap ince ayarı (iyelikli hitap yalnız virgülle) | `tests/*`, `core/addressee.py` |
| `8d53370` | **Fare takibi**: pencere dışında da çalışır, ~30° baş+boyun, hareketsizlikte ortalanır | `run_jarvis3d.py` (`_push_cursor`), `frontend/js/vrm/gazeController.js`, `frontend/js/vrm/animationManager.js` (`applyGazeHead`), `frontend/js/avatar.js`, `tools/gaze_probe.py` |
| `8ec78ad` | **Pencereye oturma** eylemi (ses/LLM) + `ActionLedger.fail` + bilinç bloğunda "yapamadığın eylemler" | `core/pet_windows.py` (`choose_seat_window`), `run_jarvis3d.py` (`_sit_on_window`, op `sit_on_window`), `jarvis_bridge.py`, `core/mind/action_ledger.py`, `core/nervous_system/consciousness.py` (1 blok), `core/self_control.py`, `core/lucy_presence.py`, `core/mind/gesture.py`, `tests/live_session_fixes_test.py` |

**Kilitli çekirdek notu (Bölüm 5):** Kullanıcı onayıyla bu oturumda şu "kilitli" dosyalar değişti:
`frontend/js/vrm/gazeController.js`, `run_jarvis3d.py`, `core/mind/voice_gate.py`, `core/brain.py`,
`main.py` (yalnız fidget kaydı + daha önceki commit'ler). Phase C/B.4 planlarken bu değişiklikleri koru:
`_push_cursor` (QCursor, ±8), `_initiative_roam`, `_sit_on_window`, `_record_pose_if_settled`.

**Yeni otoriteler (MODULE_MAP'e eklenmeli):**
- Kendiliğinden davranış kararı → `core/mind/initiative.py` (`allows_speech`, `allows_motion`, `tick`, `restrain/release`)
- Jest seçimi → `core/mind/gesture.py` (`choose`, `idle_fidget`)
- "sus/yorum yapma" → artık bayrak değil `initiative.restrain`; `modes.quiet_mode` KULLANILMIYOR

**Test durumu:** `python tests/run_all.py` → **31/31 yeşil** (görsel test dahil, sunucu açıkken).
**Canlı (Qt) deneme YAPILMADI:** dürtme tepkisi, inisiyatif kararları, pencereye oturma ve fare takibi
yalnız birim testleri + headless tarayıcıda doğrulandı. Sıradaki canlı denemede bakılacaklar:
debugPanel "Sağlık" kutusu → `inisiyatif:` satırı ve `SÖYLEDİ/SUSTU` kararları; `system.log` → `initiative`, `gesture`, `gaze` kategorileri.

### Claude oturumu — Omni-Watch (Algı organı) ✅

Vizyonun Algı ayağı. Kod `perception/` organında; Kilo'nun dosyalarına dokunulmadı (yalnız `main.py`'de
`start_screen_watcher` çağrı yerleri: Omni açıksa onun yerine `perception.omni_watch.start`).

| Commit | Ne |
|:---|:---|
| `80ae7a5` | Sınırlı ses/kare halkaları (RAM), tek yakalama döngüsü (1 Hz), gizlilik duraklaması, `WDA_EXCLUDEFROMCAPTURE`, `tools/omni_probe.py`; `LoopbackRecorder` sızıntısı giderildi (take() çağrılmazsa saatte ~230 MB) |
| `597e0d8` | 0 token ilginçlik (`perception/interest.py`), dikkat + kapılı 3x2 kolaj VLM (`perception/attention.py`), `AUDIO_SPIKE` ilk yayıncı, inisiyatife "ilginç an" + "ne zamandır aynı pencerede", sağlık paneli |

**Durum:** `omni.enabled` kapalı doğdu (ilke 5); **kullanıcı onayıyla 2026-11-17'de AÇILDI** (`data/preferences.json`). Açmak: `data/preferences.json` → `"omni": {"enabled": true}`
ya da `JARVIS_OMNI_ENABLED=1`. Kapalıyken her şey eski yoldan çalışır.
**Ölçüm:** CPU %2,8 (tek çekirdek), kare halkası ~6 MB / 3 dk, ses halkası 11,5 MB sabit, sakin ekranda 0 LLM çağrısı.
**Test:** `tests/omni_watch_test.py` 36/36; `python tests/run_all.py` → **32/32**.
**Canlı deneme YAPILMADI.** Açınca bakılacaklar: debugPanel "Sağlık" → `Omni:` satırı (ilginçlik nedenleri, son kolaj,
atlanma nedeni); `system.log` → `omni` kategorisi. Ayar: `omni.interest_threshold` (0.6), `omni.collage_per_hour` (30).
**Phase C/D notu:** `perception/` artık gerçek Algı organı; `core/screen_watcher.py`, `tools/video.py` (izleme),
`tools/video_audio.py` taşınırken Omni'nin kullandığı `_grab_screen`, `_thumb`, `_own_window_active`,
`compute_frame_diff`, `record_change` ve `video._auto["recorder"]` paylaşımı korunmalı.

### Claude oturumu — Faz 8 / Dalga 1-2: güvenlik + dayanıklılık ✅

Genel inceleme planı: `~/.claude/plans/nerde-kalm-t-k-lively-gizmo.md` (Dalga 1-6). Bu turda Dalga 1 + Dalga 2'nin 1, 2, 4, 5. maddeleri.

| Konu | Ne değişti |
|:---|:---|
| **CSRF / WS ele geçirme** | Tarayıcıda açık HERHANGİ bir site 127.0.0.1:8765'e komut gönderebiliyordu (CORS `*` + localhost muafiyeti). Artık `/api/*` ve `/ws` için Origin/Sec-Fetch-Site aynı kaynak olmalı, Host bizim adresimiz olmalı (`api_auth.browser_ok/host_ok`). CORS middleware kaldırıldı. |
| **Varsayılan korumalı** | Uzak istemci her `/api` ucunda token ister (yalnız `PUBLIC_API=("/api/status",)` açık). Telefon için `frontend/js/auth.js` kendi kaynağımıza giden `/api` fetch'lerine token ekler. |
| **Bind** | `server.lan` ayarı (prefs, varsayılan AÇIK — telefon kullanılıyor). Kapalıysa yalnız 127.0.0.1. |
| **PowerShell** | Kara liste yerine olumlu liste: `is_safe_readonly_powershell` dışı her komut onay ister; `(`, `[`, `@`, `&` engelli. |
| **Yazma / kod** | Betik uzantıları (.ps1/.py/.vbs/.lnk…) ve Başlangıç klasörü onay ister. `start_background_task` (model kodu çalıştırır) otonom değil. Web/ekran/dosya/pano okunan turda (`_turn_untrusted`) yazma/zamanlama/kod onay ister. |
| **Süpervizör** | `run_jarvis3d.start_jarvis` → `lifecycle.supervise`: çökerse 2→60 sn geri çekilmeyle yeniden başlatır, saatte >5 çökmede bırakır; vedalaşmada ("görüşürüz") uygulamayı kapatır (eskiden pencere beyinsiz kalıyordu). debugPanel "Sağlık" → `beyin:` satırı. |
| **Kapanış** | Qt `aboutToQuit` + Ctrl+C → `lifecycle.shutdown(3 sn)`; kayıtlı: omni, modules, brain. |
| **Tek örnek** | `Local\LucyJarvisDesktop` mutex (port yoklaması yarışa açıktı). |
| **Küçük** | `brain._safe_tool_args` (bozuk araç JSON'u turu düşürüyordu), upload yazımı `asyncio.to_thread`. |
| **Hijyen** | `.kilo/worktrees/` ignore; `data/custom_skills.json` + `data/synthesized_tools.json` git'ten çıkarıldı (diskte duruyor). |

**Test:** `tests/security_resilience_test.py` 46/46 (TestClient davranış testleri); `python tests/run_all.py` → **33/33**.
**Kilo için not:** yeni `/api` ucu eklerken bir şey yapmana gerek yok (varsayılan korumalı); uzaktan token'sız açık olmalıysa `server.PUBLIC_API`'ye ekle. Yeni uzun ömürlü thread/kaynak → `lifecycle.register(ad, durdurucu)`.
**Sıradaki (plan):** Dalga 2.3 thread kaydı + kalp atışı, 2.6 tek ekran algısı girişi; Dalga 3 gecikme ölçümü + prompt sırası + token bütçesi.

### Claude oturumu — Faz 8 / Dalga 3: gecikme + maliyet ✅

| Konu | Ne değişti |
|:---|:---|
| **Gecikme ölçümü** | `core/latency.py` yeniden yazıldı. Saat kullanıcının SUSTUĞU an başlar (`listener._last_voice_end`); işaretler: `stt_done`, `llm_first_token` (sohbet akışı), `llm_first_done` (araç şeridi), `first_sentence`, `first_audio` (speaker), `answer_done`. Kayıt ilk ses gelince yazılır; `logs/latency_<gün>.jsonl` + debugPanel "Sağlık" → `gecikme` satırı (p50/p95). Okuma: `python -m core.latency`. |
| **ask sarmalayıcı** | `Jarvis.ask` artık ince sarmalayıcı (saat + `finish`), iş `_ask_impl`'de. Düzeltme turu `_ask_impl`'i çağırır (tur erken kapanmasın). |
| **Prompt sırası** | statik sistem → geçmiş → dinamik sistem → son kullanıcı mesajı (DeepSeek prefix cache geçmişi yakalasın). Araç politikası ipucu `_dyn_idx` ile aynı mesajı günceller. |
| **Bütçe** | Dinamik bağlam toplam 9000 / bölüm 3000 karakter (`prompt.*` ayarları); bölüm atılmaz, kuyruğu kısaltılır, `DIRECTIVE_INSTRUCTION` korunur; kısaltma olursa `system.log` `prompt`. Eski geçmiş mesajı ≤2000 karakter. |
| **Maliyet** | Akış çağrılarında `stream_options.include_usage` (deepseek/openrouter/groq): ana sohbetin token/maliyeti artık metriklerde. |
| **Geri düşüş** | Amaç başına zaman aşımı (`chat` 40, `router` 6, `live` 12 …; eskiden hepsi 60). Akışta ilk parça/parçalar arası 12 sn (`llm.stream_read_timeout`) → sıradaki sağlayıcı. `skill_learner`, `tool_synthesizer`, `memory/learner` artık geçitten (yedek zincir + metrik). `core/router.py` bilerek kendi sıkı bütçeli istemcisinde. |

**Bilinçli olarak YAPILMADI:**
- Ses modunda `max_tokens` düşürme: sohbet şeridinde DeepSeek thinking açık ve bütçeyi akıl yürütme yiyor → boş cevap riski.
- Araç şeridinde son turu akışla alma: thinking + araç çağrısında `reasoning_content` geri gönderilmeli; akışta parça toplamak riskli. Önce `llm_first_done` / `first_audio` verisine bak; araç şeridi gerçekten yavaşsa yapılacak.

**Test:** `tests/latency_prompt_test.py` 26/26; `python tests/run_all.py` → **34/34**.
**Sıradaki:** Canlı deneme sonrası `python -m core.latency` ile darboğazı gör. Plan: Dalga 2.3 (thread kaydı + kalp atışı), Dalga 4 (bellek retrieval + eval), Dalga 5 (pyproject/ruff, venv'li başlatıcı).

### Claude oturumu — Faz 8 / Dalga 4: bellek + kalite ölçümü ✅

| Konu | Ne değişti |
|:---|:---|
| **Retrieval bloklamıyor** | Eksik embedding varken sohbet turunun İÇİNDE toplu ağ çağrısı (15 sn'ye kadar) yapılıyordu, başarısızsa her tur tekrar. Artık `schedule_embedding_sync` arka planda, tek iş, başarısızlıkta 60 sn→30 dk geri çekilme. |
| **Türkçe kök** | `stem_tr`: "kedimin"→"kedi", "annemin"→"anne" (embedding yokken leksikal recall 0.75 → 1.00). |
| **Devam sorusu** | Kısa soruda (≤6 kelime) önceki kullanıcı mesajı yalnız anlamsal sorguya eklenir ("peki ne zaman?"). |
| **Prompt sürümü** | Statik sistem prompt'unun 8 haneli hash'i her gecikme kaydında `prompt_v`; yeni sürüm ilk görülünce `system.log` `prompt`. |
| **Saklama** | Açılışta: ÖZETLENMİŞ ham mesajlar `memory.retention_days` (180) günden eskiyse, pano geçmişi `memory.clipboard_retention_days` (7) günden eskiyse silinir. Bilgi grafiği süreyle silinmez. |
| **Her şeyi unut** | "Lucy her şeyi unut" → ne silineceğini söyler; 45 sn içinde "evet, hepsini unut" → sohbet + özet + pano + bilgi grafiği + gist. Hatırlatmalar/rutinler/ayarlar kalır. LLM'e gitmez (`self_control.apply`). |
| **Eval** | `python -m tools.eval` (çevrimdışı, ~1 sn) + `--live` (görev, bellek kullanımı, LLM hakemli üslup). Sonuçlar `logs/eval/`, öncekiyle kıyas. Çevrimdışı paketler `tests/memory_quality_test.py`'de regresyon kapısı (hepsi 1.00 olmalı). |
| **Eval'in bulduğu hata** | Tam ekran + sesli oyun (VALORANT) "izliyor" (bölünebilirlik 0.3) sayılıyordu → oyunda Lucy fazla konuşabilirdi. `initiative.GAME_RE` eklendi. |
| **Boyut** | `brain.py` 1600 satır korkuluğu için yardımcılar `core/brain_prompt.py`'ye taşındı (brain yeniden dışa verir). |

**Test:** `tests/memory_quality_test.py` 26/26; `python tests/run_all.py` → **35/35**.
**Bilinen:** "benim adım ne" leksikal sıralamada "Max Agent Round ayarı" (açıklamada "adım"=step) üstte; canlıda embedding ayırıyor — eval'e eşanlamlı vaka eklenebilir.
**Sıradaki:** `python -m tools.eval --live` ile ilk canlı taban çizgisi; Dalga 5 (pyproject/ruff, venv'li başlatıcı, sessiz hatalar) veya Dalga 2.3 (thread kaydı + kalp atışı).

### Claude oturumu — Faz 8 / Dalga 5: mühendislik hijyeni ✅

| Konu | Ne değişti |
|:---|:---|
| **Ortam gerçeği** | Lucy SİSTEM Python 3.12 ile çalışır. `.venv` EKSİK bir eski ortam (PySide6/fastapi/pyaudiowpatch yok) — kullanma. `tests/run_all.py` belgesi düzeltildi. |
| **Başlatıcı** | `jarvisModel.bat`: `py -3.12` (yoksa `python`), sürüm + kritik paket kontrolü; eksikse kurulum komutunu söyler. |
| **Bağımlılıklar** | `requirements.txt` aralıklı (test edilen ≤ x < sonraki ana); `requirements.lock` = 74 paketin tam sürümü (yalnız Lucy ağacı, marker'lar `packaging` ile). `python tools/freeze_deps.py --check` ortam/kilit farkını gösterir. `requirements-dev.txt`: ruff, mypy. |
| **pyproject.toml** | `requires-python >=3.12,<3.13`; ruff KAPI kuralları (E9/F63/F7/F82/F541/F811/F841 — temiz); mypy ayarları. |
| **tools/lint.py** | Kapı + DİŞLİ (S110 19, F401 66, BLE001 732 — yalnız aşağı; yeni borç = lint düşer) + mypy 8 hedef (`core.mind`, `core.turn`, `perception`, lifecycle, latency, api_auth, retention, brain_prompt — temiz). |
| **Sessiz hatalar** | 158 `except Exception: pass` → `_swallowed()` (51 dosya; sayılır, dakikada bir loglanır, debugPanel "Sağlık"ta görünür). Kalan 19 S110 bilinçli dar türler. Loglama altyapısı ve testler hariç. |
| **Tipler** | Karışık durum sözlükleri `dict[str, Any]` (omni_watch, attention, gesture, lifecycle, video._auto). |
| **pre-commit** | `.githooks/pre-commit` (repoda): `tools/lint.py --fast` + `tests/run_all.py --quick` (10 çekirdek test, ~30 sn). Bu depoda `core.hooksPath=.githooks` AYARLANDI. Kilo da commit atarken çalışır. Acil: `--no-verify`, sonra mutlaka tam kontrol. |

**Test:** `python tests/run_all.py` → **35/35**; `python tools/lint.py` → GEÇTİ.
**Sıradaki:** Dalga 2.3 (thread kaydı + kalp atışı), Dalga 2.6 (tek ekran algısı girişi), dişli tavanlarını düşürme (F401 temizliği dikkatle: yeniden dışa vermeler), Dalga 6 (ses: Silero VAD, yerel uyanma sözcüğü, akışlı TTS).

### Altyapı / Dosyalar

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `AI_HANDOFF.md` | Bu dosya — 6 bölüm |
| Kilo Code | `CLAUDE.md` | Claude Desktop bağlam dosyası |
| Kilo Code | `.kilo/rules/handoff-protocol.md` | Kilo Code kural dosyası |
| Kilo Code | `.clineignore` silindi | Kullanılmayan Cline dosyası |
| Kilo Code | `.cursor/rules/` temizlendi | Eski cursor kuralları |

---

## 3. 🚧 YARIM KALAN / SIRADAKİ İŞ

### ▶️ SIRADAKİ: Eray'ın 3b düzeltme kontrolü (aşağıdaki liste; KALAN: 7 kırgınlık laf sokma, 8 10 dk yokluk, kalıcı silmede "yapma" — Ctrl+C ile yarıda kaldı) → G-SEC kapanışı → sıra 1 CU-1 → Görev Motoru S5–S8 → sıra 2 ★ Yaşam Döngüsü v1

> **Kalıcı geliştirme ilkesi (ADR-035):** her aşamadan önce beş soru yazılı cevaplanır (gerçek dünyada yeni ne yapıyor / yalnız altyapı mı / gerekli mi / daha sade yol var mı / Eray'ın deneyiminde ne değişecek). Altyapı kendi başına başarı değildir. İlk otonom etkinlik (Lucy'nin kendi seçtiği videoyu izleyip tepki vermesi) koşullar sağlanınca ertelenmez.
>
> **Kalıcı güvenlik ilkesi (ADR-036):** maksimum özgürlük, orantılı güvenlik. Somut tehdit (T1–T5) yoksa yeni onay/kısıtlama eklenmez; geri alınabilir yerel işler serbest; korumalar arka planda. Mevcut korumaların koru/incelt/geçici tablosu ADR-036'da.
>
> **Kural:** canlı test 3 bitmeden yeni özellik / kod değişikliği YOK (Eray, 2026-11-18). İstisnalar (Eray'ın onaylı planları): CU-1a ölçüm aracı ve Görev Motoru S1–S4 — çalışan koda dokunmadıkları (yalnız yeni dosyalar + kapalı bayrak) için yapıldı. Pano özelliği kaldırılacak (Eray kararı) — sıra 1 CU-1 içinde, canlı testten hemen sonra.

Canlı test 3b kontrol listesi (2026-11-19 düzeltmeleri; Lucy'yi yeniden başlat):
(1) "masaüstündeki x.txt'yi sil" → geri dönüşüme, onaysız; "geri getirir misin" → ONAYSIZ geri gelir, Lucy doğrulanmış
sonucu söyler; (2) "x.txt'yi kalıcı olarak sil" → soru insan diliyle ("…'x.txt' öğesini KALICI olarak sileceğim; geri
alınamaz. Onaylıyor musun?"); "yapma" → silinmez; "onaylıyorum" → Lucy iş bitmeden "bitti" DEMEZ; (3) terminalden yazı
kopyala (Ctrl+C) → Lucy kapanmaz, uyarı yazar; (4) iki monitörde video + başka pencere → "arka planda" demez; (5) "devamlı
anlat" → birkaç sn içinde başlar, ~20 sn'de bir; "anlatmayı bırak" ya da "sus artık" → GERÇEKTEN durur, cevabı sesli
duyulur; (6) router: `system.log`'da `[router] groq başarısız` satırı kalmamalı; (7) KALAN: kırgınken aynı lafı üst üste
sokmaz; (8) KALAN: 10 dk bilgisayardan kalk → sessiz, dönünce fark eder; (9) "system.log'daki son hatayı anlat" → önce
kısa bir söz, sonra sade açıklama, ham satırı okumaz.

Aşağıdaki Röntgen tablosu tarihî kayıttır; kalan adımlar (3b, 4–7) roadmap'e dağıtıldı (3b → Aşama 2).

### (Tarihî) Röntgen yol haritası (`docs/LUCY_ROENTGEN_2026-11-18.md` Bölüm 5)

| Adım | İş | Durum |
|:--|:---|:---|
| **0** | Ölçüm tabanı: testler ayrı log dizinine; `tools/liveliness.py` canlılık metrikleri; gerçek `first_audio` | ✅ (aşağıda) |
| **1** | Kanama durdurma: tek ses kapısı + yutulma kuyruğu, etiket hijyeni, `recent_lines[-10:]`, bilinç bloğu sırası (kurallar başa), mood `\b` eşleşmesi + "kapat" çıkar, `on_lucy_reply` akışta, `[anim]`→`speech`, `_sit_on_ledge` gate'e uysun, tek iniş zamanlayıcısı, `behavior.poke` | ✅ (aşağıda) |
| **2** | Gecikme: router paralel/sohbette atla, debounced mood/state yazımı, bus handler'ları arka plana | ✅ (aşağıda) |
| **3a** | Tek duygu kaynağı — prompt/iç ses/canlı tepki tarafı, sallama→öfke, persona "asistan" | ✅ (aşağıda) |
| **3b** | Frontend `interactionController` kendi affection/annoyance'ını bırakıp backend'den hidrate olsun; `self_state.record_batch` duygu yazmasın; `mood.py` bölünmesi (`soul/affect/`); kalıp havuzları (`_GRUDGING_*`, `_ACK`, `_VETO_LINES`) → ruh haline duyarlı üretim | ⏭️ sıradaki |
| 4 | İlişki + kırgınlık hafızası + epizodik ortak anılar | ⏳ |
| 5 | Tekil bilinç + appraisal + ölü bus topic'lerinin kablolanması | ⏳ |
| 6 | İki vitesli beyin + özel iç ses (+ `run_voice_mode` → `VoiceSession`) | ⏳ |
| 7 | Yenilikçi katman: alt metin, biyolojik saat, Lucy'nin günlüğü, ritüeller, kişilik kayması, beden-duygu overlay | ⏳ |

> ⚠️ Adım 1 kilitli çekirdeğe dokunur (`brain.py`, `voice_gate.py`, `repeat_guard.py`, `run_voice_mode` barge-in) → Eray'ın onayı gerekir.

### ✅ B.4 bitti — ayrıntı Bölüm 2. Sonraki (ayrı iş): `run_voice_mode` (~730 satır, `mind/dialog_loop.py`) → `VoiceSession` (dinle / tur / boşalt).

### Phase C — run_jarvis3d.py decouple ✅ (2026-11-18)

| Dosya | İçerik |
|:---|:---|
| `run_jarvis3d.py` 1257 → 270 satır | Süreç başlatma (FastAPI, beyin süpervizörü, tek örnek, telefon URL) + `DesktopPetWindow(GeometryMixin, BridgeMixin, TouchMixin, LocomotionMixin, LedgeMixin, QMainWindow)` — yalnız `__init__`. Sabitler geriye uyumluluk için yeniden dışa verilir (`rj.DEPTH_*`, `rj._virtual_bounds`). |
| `body/pet_config.py` | 29 sabit + `_POINT`, `_virtual_bounds`, `_walk_log/_hold_log/_ledge_log/_touch_log` |
| `body/geometry.py` | `GeometryMixin`: geometri, ekran sınırları, derinlik (10 metot) |
| `body/bridge.py` | `BridgeMixin`: JS köprüsü, komut kuyruğu (`_handle_cmd`), poz kaydı, sayfa yükleme (13) |
| `body/touch.py` | `TouchMixin`: `eventFilter`, tutma/dürtme yoklaması, imleç (6) |
| `body/locomotion.py` | `LocomotionMixin`: `_pump_moves`, `_start_drop`, `_initiative_roam` (3) |
| `body/ledge.py` | `LedgeMixin`: oturma/takip/kalkma/düşme, `_tick_sitting` (9) |

Doğrulama: 42 metot + 13 yardımcı + 29 sabitin `ast.dump`'ı birebir aynı (davranış değişikliği yok); offscreen gerçek Qt
penceresinde Qt sanal `eventFilter`'ı mixin'den çağırıyor (yoklama 616 çağrı), `tools/pet_qt_smoke.py` derinlik yürüyüşü PASS.
**Test notu:** pencere metotları global adları (`time`, `QTimer`, `pet_windows`, `_virtual_bounds`) artık `body/*` modüllerinden
çözer → `pet_window_test`/`pet_ledge_logic_test` sahteyi `_set_global()` ile hepsine koyar. Yeni testte de böyle yap.
**Sonraki (ayrı iş):** mixin'ler için ortak `Protocol` (self alanları) → `body` paketini mypy hedeflerine almak (şu an 61 attr-defined).

### Phase D — Organ Migration ✅ (2026-11-18)

| Hedef | Taşınan |
|:---|:---|
| `soul/` | `mood`, `persona`, `jealousy_guard`, `repair_loop`, `self_control`, `veto_gate`, `safety_shield`, `addressee` |
| `body/` | `pet_physics`, `pet_windows` (+ Phase C mixin'leri) |
| `core/posture/` | Kilitli çekirdek: yerinde kaldı |

**Vekil türü (önemli):** `core/X.py` artık `sys.modules[__name__] = soul.X` yapan AYNI-NESNE vekili. Kilo'nun planındaki
`from soul.X import *` kopyası KULLANILMADI: o durumda `patch("core.mood.f")` gerçek modülü değil kopyayı yamalardı
(testler sessizce yanlış şeyi doğrulardı). Doğrulandı: 10 modülde `core.X is soul.X/body.X`, `patch("core.mood…")` gerçeği etkiler.
**Importlar:** depodaki 84 eski import kanonik yola çevrildi (`from soul import mood`, `from body import pet_windows`);
vekiller yalnız geriye uyumluluk / eski `patch("core.X…")` dizeleri için. Yeni kod `soul.*` / `body.*` kullansın
(mypy vekilin içini göremez — kanonik yol şart).
**`action/` YAPILMADI (bilinçli):** `tools/` zaten tutarlı eylem paketi; 20+ dosyayı taşımak fayda getirmeden karmaşa üretir.
Gerekirse önce geliştirici betikleri (`lint`, `eval`, `*_probe`, `doctor`, `freeze_deps`) `devtools/`'a ayrılmalı.
**Gözlem:** Phase D sonrası ilk tam koşuda bir test 180 sn zaman aşımına düştü (hangisi yakalanamadı); ardışık 3 koşu 35/35.
Tekrar ederse `python tests/run_all.py -v` ile adını yakala.


## 4. 🐛 BİLİNEN HATALAR VE CANLI TEST DURUMU

| Durum | Detay |
|:---|:---|
| **Test baseline** | Son tam koşu (2026-11-18, canlı test düzeltmeleri sonrası): 40/40 + 1 SKIP görsel (bkz. Bölüm 2). Eski "22/30" satırı bayattı. |
| **Güvenlik borcu (ERTELENDİ, ADR-013)** | Sesli onayda "yapma"/"devam etme" onay sayılıyor (`mind/dialog_loop.py:244`, `:990`); `worker_agent → tool_synthesizer` onaysız kod çalıştırıyor (**G-SEC açık çelişki**); `run_multistep_plan` görünmez konsol onayı; pano gizli bilgi saklıyor; araç başarısı metin önekinden tahmin ediliyor. Roadmap Aşama 1. |
| **Yedek / uzak depo** | Uzak git deposu yok. Kişisel veri ve `model/` (avatar) düzenli yedekte değil. Roadmap B1–B3. |
| **Canlı test** | ⚠️ **HENÜZ YAPILMADI.** Dizin yapısı değişmeden önce Eray'ın canlı test yapması önerilir. |
| **Bilinen bug** | `agents_test.py` kırmızı — Faz 0'dan beri böyle, kritik değil. |
| **Canlı log hataları (11-16/17)** | ~~`behavior.poke is not a function` ×76~~, ~~`_maybe_roam` ×9~~, ~~`walk_dir='zipla'` ×63~~ (üçü de Adım 1'de doğrulandı: çözülmüş/test gürültüsü), `vision.py:304 ReadTimeout` ×7, cevaplarda ham `<｜DSML｜ invoke>` ×3 ve "[Arka plan özeti]" ×11 sesli okundu. Ayrıntı: `docs/LUCY_ROENTGEN_2026-11-18.md` §1.1, §3.3. |
| **Görsel test** | `pet_visual_test.py` ve `pet_ledge_logic_test.py` — sunucu açıkken çalıştırılmalı. |

---

## 5. 🔒 KİLİTLİ ÇEKİRDEK (Eray kararı 2026-11-18 — ADR-038)

Kilitler "yasak" değil, **dokunuş kuralıdır**. Her dokunuş bu dosyada (Bölüm 2) görünür.

| Grup | Dosyalar | Neyi korur | Dokunuş kuralı |
|:---|:---|:---|:---|
| **A — ince ayarlı, otomatik testi yok** | `frontend/js/vrm/springBoneTuner.js`, `springColliders.js`, `heldPhysics.js`, `physicsStates.js`, `gazeController.js`, `movementController.js`; `frontend/js/avatar.js` içindeki `placeCamera()` | Elle ayarlanmış his: saç/etek fiziği, tutulma sallanması, bakış, kadraj | Yalnız vizyon gerektirdiğinde; değişiklik öncesi ve sonrası **canlı görsel kontrol**; çalışan davranış bozulmaz |
| **B — davranış sözleşmesi, testli** | `core/posture/*`, `core/mind/voice_gate.py`, `core/mind/repeat_guard.py`, `body/ledge.py` (`_tick_sitting`), `body/locomotion.py` (`_pump_moves`), `body/pet_windows.py`, `body/pet_physics.py`, `mind/dialog_loop.py` `run_voice_mode` barge-in | Tek duruş otoritesi, yapaylık/tekrar kuralı, kenar takibi, monitörler arası yürüme, söz kesme | **Tam test koşusu yeşil** + ilgili **canlı kontrol maddesi** handoff'a yazılmadan dokunulmaz |
| **C — sık değişen, iyi testli** | `core/brain.py`, `core/brain_*.py` | Beyin akışı | **Tam test koşusu yeşil**; 1600 satır korkuluğu planlı ayrıştırma (TurnPipeline'a taşıma) tetikleyicisidir, geçici çözüm nedeni değildir |

(Eski liste Faz 1 dönemi içindi ve yolları eskimişti: `core/pet_windows.py` → `body/pet_windows.py`, `core/pet_physics.py`
→ `body/pet_physics.py`, `run_jarvis3d.py _pump_moves/_tick_sitting` → `body/locomotion.py` / `body/ledge.py`, `main.py
run_voice_mode` → `mind/dialog_loop.py`.)

---

## 6. 🧠 Geçmişte Çözülen Kritik Buglar ve Dersler (Asla Tekrarlama)

| # | Bug / Hata | Ders |
|:--|:---|:---|
| 1 | Otururken konuşma/jest/durum mesajı Lucy'yi ayağa kaldırıyordu (`ledge_sitting → sitting → standing`). | **Her durumun TEK otoritesi olmalı.** WS mesajları doğrudan poz değiştiremez; PostureMachine kurulana kadar `ws:lucy_state` ve `ws:pose` poz bozuyordu. |
| 2 | `addressee.py` virgülden önceki HER kelimeyi isim sandı — "Pfff,", "Alkış,", "Yo," yutulup Lucy sessiz kalıyordu. | **Regex filtreleri canlı konuşma testiyle doğrulanmadan güvenilmez.** Sadece cümle başı hitap + bilinen isimler filtrelenmeli. |
| 3 | `brain.py` ayrıştırması (Faz 5) metin modunda `last_interrupt` NameError yaptı; değişken scope dışı kaldı. | **Ayrıştırma sonrası HER kod yolunu test et.** Hem sesli hem yazılı modun kendi kod yolları var; biri çalışırken diğeri çökebilir. |
| 4 | İniş zamanlayıcısı (750ms sonra) bayat poz yazıyordu — o sırada Lucy tekrar tutulmuşsa "standing" kaydediliyordu. | **Gecikmeli callback'lerde durumu callback anında TEKRAR oku.** Eski snapshot'ı kaydetme; `posture.current()` ile canlı oku. |
| 5 | `_sitting['drop']` ve `self._ledge_drop` aynı veriyi iki yerde tutuyordu; biri güncellenince diğeri bayatladı. | **Her verinin TEK KAYNAĞI (Single Source of Truth) olmalı.** Kopya/alias/takma ad yasak. Faz 1'de `_ledge_drop` tek alan yapıldı. |
| 6 | Akışlı (stream) sohbet cevapları RepeatGuard'a yazılmıyordu → Lucy aynı cümleleri tekrarlıyordu. | **Her ses çıkışı (stream dahil) tekrar hafızasına girmeli.** `on_sentence` callback'i bile `mind.remember()` çağırmalı. |
| 7 | Bilinmeyen `walk_dir` yönü sessizce "right" (sağa yürü) olarak yorumlanıyordu. | **Hatalı girdi sessizce varsayılan davranışa düşmemeli.** Logla (`[locomotion]` uyarısı) ve yoksay. |
| 8 | Qt tıklaması WS + POST olarak çift geliyordu → aynı poke/headpat iki kez işleniyordu. | **Fiziksel olaylarda debounce şart.** 0.8 sn içinde aynı tür olay ikinci kez gelirse yoksay (`_last_interaction`). |
| 9 | `core.addressee.py` dosyada iki kopya halinde bulunuyordu; biri güncel diğeri bayattı. | **Çift kopya dosya/import yasak.** Refaktör sonrası eski kopyayı SIL; Grep ile kontrol et. |
| 10 | 20 px marj yüzünden ayaklar görev çubuğuna tam değmiyor, boşluk kalıyordu. | **Görsel hizalama piksel-hassas olmalı.** `availableGeometry().bottom()` ile tam hizala; sihirli sabit marj ekleme. |
| 11 | `state_manager` açılışta kendi kaydettiği pozu PostureMachine'i atlayarak doğrudan uyguluyordu. | **Tüm poz değişiklikleri PostureMachine'den geçmeli.** `state_manager` sadece kullanıcı kuralını saklar; açılışta `posture.gate()` ile makineye sor. |
| 12 | LLM sessiz modda cevap üretip çöpe atıyor, ama sonraki turda "az önce dediğim gibi" diyerek halüsinasyon yapıyordu. | **Sessiz modda üretilen ama söylenmeyen cevap tekrar havuzuna girmemeli.** VoiceGate sessiz çıktıyı `remember()`'a yazmaz. |