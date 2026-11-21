> **Arşiv (2026-11-20):** Bu dosya `AI_HANDOFF.md`'nin yeniden yapılandırılmadan önceki (1761 satır, son commit 4974d0c sonrası) TAM ve DEĞİŞTİRİLMEMİŞ kopyasıdır; tüm geçmiş oturum kayıtları, eski SIRADAKİ notları ve canlı kontrol listeleri buradadır. Güncel durum: `AI_HANDOFF.md`; Eray'ın vizyonu ve kararları: `docs/ERAY_VIZYON_VE_KARARLAR.md`. Bu dosya yalnız okunur; yeni kayıt eklenmez (sonraki arşivler ayrı dosya).

# 📓 AI_HANDOFF — Oturumlar Arası Hafıza Defteri

> Proje: Lucy (Nihai Yaşayan AI Companion)
> Son güncelleme: 2026-11-20 (Claude: 3. adım ADR-048 — irade + istek motoru + konuşma zemini kodda, `canlilik.v1` açık, birim testli, canlıda denenmedi; DeepSeek bakiyesi bitti, Lucy OpenRouter yedeğiyle; sıradaki C3 duygu). Önceki: hata döngüsü 14 tur — iş defteri kök neden yeniden kurulumu, onay güvenliği, ADR-049; canlıda denenmedi. Önceki: ADR-047 — 2. adım Claude beyni kodda hazır, `llm.brain` ile kapalı, anahtar bekliyor. Önceki: Nihai anayasa ADR-046 — 1. adım belgeler. Önceki: Kilo Code ayrıldı; ADR-044 C0 + C1 ricalar ve izlenimler. Önceki: A1–A4 Anlayan Lucy, ADR-042 + Dilim 0, canlı test 3b düzeltmeleri.
> Ne işe yarar: Lucy'yi Eray ile Claude birlikte geliştirir; bu dosya oturumlar arasındaki tek hafızadır (güncel durum, son yapılanlar, sıradaki iş, bilinen hatalar, kilitli çekirdek, dersler).
> Protokol: Her iş bitince güncellenir. Yeni oturum önce bu dosyayı, sonra `CLAUDE.md`'deki okuma sırasını izler (`docs/LUCY_VISION.md` → `docs/ARCHITECTURE.md` → `docs/DEVELOPMENT_ROADMAP.md` → `docs/ARCHITECTURE_DECISIONS.md` → `docs/MODULE_MAP.md`).

---

## 1. 📌 ŞU ANKİ AKTİF FAZ VE DURUM

**2026-11-18 itibarıyla etkin plan `docs/DEVELOPMENT_ROADMAP.md` (ADR-016).** Aşama 0 (doğruluk kaynağı) ✅.
**Aşama 2a ✅ birim testli. Aşama 2b kısmen ✅ (duygu kopyaları + varlık + dokunma kapısı, ADR-030–033; CANLI DOĞRULAMA BEKLİYOR). Sıradaki: Eray'ın canlı testi 3 (aşağıda Bölüm 3), sonra 2b kalanı (poz, konuşma geçmişi, sessizlik bayrakları).** Aşama 1 (güvenlik borcu) Eray kararıyla
⏸ ertelendi; **G-SEC** geçidi (ADR-013) kapanmadan Aşama 7, Aşama 9 ve yetenek kazanmanın canlı adımları yapılamaz.
**(ADR-046 ile değişti, 2026-11-20)** Yukarıdaki "Sıradaki" tarihîdir; güncel sıradaki iş Bölüm 3 "SIRADAKİ" (2. adım
Claude beyni kodda ✅, anahtar bekliyor — ADR-047; 3. adım irade/pazarlık kodda ✅, canlı test bekliyor — ADR-048;
sıradaki C3 duygu). G-SEC artık Eray'ın iki canlı doğrulamasıyla açılır (isteği onaysız çalışıyor, üç kırmızı çizgi
çalışıyor); bu canlı test altı adımın sonundadır (ADR-046).
Aşağıdaki Faz 1 / Röntgen / Karakter kayıtları geçmiştir; kalan adımları roadmap'e dağıtıldı.

**Faz 1 — Anatomik Yeniden Yapılandırma: ✅ TAMAM (2026-11-18): A, B.1-B.4, C, D. Phase E `core/mind/initiative.py` ile karşılandı.**

> ⚠️ **Phase E notu:** "Otonom kalp atışı" hedefi büyük ölçüde `core/mind/initiative.py` ile karşılandı
> (etkinlik algısı + sıkılma + rica → tetik güdümlü konuşma/gezinme/kıpırdanma/laf atma). Phase E bunun
> ÜZERİNE kurulmalı; ikinci bir zamanlayıcı/otonomi sistemi yazılmamalı. `HEARTBEAT_TICK`/`AUTONOMOUS_IMPULSE`
> olayları kullanılacaksa `initiative.tick()` içinden yayınlanabilir.

- **Phase A (Nervous System)** ✅ TAMAM
- **Phase B (main.py decouple)** ✅ TAMAM: B.1-B.4 — `main.py` 62 satır başlatıcı, döngüler `mind/dialog_loop.py`
- **Phase C (run_jarvis3d.py decouple)** ✅ TAMAM — `run_jarvis3d.py` 270 satır; pencere davranışları `body/` mixin'lerinde
- **Phase D (organ migration)** ✅ TAMAM — `soul/` (8 modül) + `body/pet_physics|pet_windows`; `action/` bilinçli yapılmadı (aşağıda)
- **Phase E (autonomous heartbeat)** ⏳ Beklemede.

---

## 2. ✅ SON TAMAMLANAN İŞLEMLER

### Claude oturumu — 3. adım (ADR-048): irade + istek motoru + konuşma zemini (2026-11-20; birim testli, anlama yalnız YEDEK modelle ölçüldü, canlı sesli/yazılı kullanımda HİÇBİR ŞEY DENENMEDİ, commit YOK)
- **Eray:** "en mantıklı olanı bana uyan şekilde yap, beklemeden, bitirene kadar durma". Tasarım
  `docs/superpowers/specs/2026-11-20-adim3-irade-istek-motoru-design.md`, plan
  `docs/superpowers/plans/2026-11-20-adim3-irade-istek-motoru.md`; defter ve görev raporları (git dışı)
  `.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/` (`progress.md`, `task-0a/0c/1..5-report.md`,
  `p0-fallback-report.md`). Yedek (adımdan önce): `backups/lucy-yedek-20261120-1121.tar.gz`.
- **Ne açıldı (ADR-035):** Lucy bir şeyi saat, kota ya da sayaç yüzünden değil, istediği için söyler: izleme yorumu,
  iç ses, seslenme, anlatım, kıskançlık ve öneri biriken/sönen dürtülerden olasılıkla doğar; bazen dakikalarca susar,
  bazen arka arkaya konuşur. Eray ya da Lucy konuşurken asla araya girmez. Lucy'nin kendi istekleri var: önerir,
  Eray reddedince istek silinmez; pazarlık eder, tartışır, diretir ya da gönülsüzce geçiştirip ukdesini taşır.
  Söylemediği düşünceleri vardır ve sorulursa anlatabilir. Hazır cümle havuzları ve "en fazla N kelime" kuralları
  kalktı.
- **Yapılanlar (görev → öz):**
  - **0a — kilitli çekirdek ayrıştırması (davranış değişmedi, 46 birim `ast.dump` birebir):** `core/brain.py` 1587 →
    1126 (`core/brain_context.py`, `core/brain_agent.py`, `core/brain_util._clean_dsml_leak`); `mind/dialog_loop.py`
    1767 → 1196 (`mind/turn_control.py`, `mind/bg_events.py`, `mind/console_io.py`, `mind/approval._approval_followup`).
  - **0c — görev sürerken anlama istemi:** "bi dakika / bekle az" → duraklat (tek koşuda doğrulandı); belirsiz
    vazgeçte "vazgec her zaman yazılır" — **doğrulanamadı** (DeepSeek bakiyesi koşu ortasında bitti).
  - **P0 — sağlayıcı yedeği:** `infer_provider` OpenRouter kimliğini önce tanır; 402 → 600 sn soğuma + tek uyarı;
    `_healthy_first`; OpenRouter hızlı amaçlarda akıl yürütme kapalı; Groq `gpt-oss` `reasoning_effort=low`; anlama
    zincirine OpenRouter DeepSeek yedeği. Eval 0.480 → 0.967 / 0.933 (yedekle).
  - **1 — `core/mind/urges.py`:** 6 kanal, üstel sönme, `p = 1 - exp(-k·düzey·alıcılık·dt)`, zemin
    `eray`/`lucy`/`bos` + canlılık. Sayılar yalnız `config/persona.yaml` `ic_dunya:` (günlük kayma).
  - **2 — `initiative` bağlantısı:** `canlilik.v1` (varsayılan açık); alıcılık; atomik zemin talebi (VoiceGate);
    zemin girişleri `dialog_loop`'ta; küslük cevap saymaz (gönül alma ya da kırgınlık tabanı sönünce biter);
    "speaking" takılması giderildi (`voice/speaker._release_speaking_state`, `jarvis_bridge.state_age`).
  - **3 — tüketiciler:** `watch_react` kotasız (`_react_live`); iç ses düşün/söyle ayrımı + `core/mind/private_voice.py`;
    `narration` zamanlayıcısız kip + rica + dürtü (`stop` garantili, kuşak sayacı); `task_engine/voice` arasız.
  - **4 — yapaylık temizliği + kıskançlık dürtüsü:** `live_voice` havuzu/ünlemleri/kelime sınırı, `veto_gate` ve
    `jealousy_guard` hazır cümleleri, `core/fast_reflex.py` silindi; sesli okumada cümle kırpma kalktı; yeni
    `screen.rival_ai` olayı.
  - **5 — `core/mind/will.py` + `data/will.json`:** istek → öneri → ret → müzakere → ukde; Anlama şema **v8**
    `oneri_cevabi`; `[tavir:]`/`[teklif:]`/`[istek:]` etiketleri her çıkışta temizlenir (ham metin yalnız
    `will.note_reply`); K1/K2.
- **Claude kararları (Eray düzeltebilir; ADR-048):** K1 — ret Eray uzaktayken de bağlar, Lucy sonra yeniden
  sorabilir (Açık karar 24 kapandı). K2 — Lucy yalnız kendi gücündeki şeyi teklif eder, teklif `rapport` sözü olur.
  `canlilik.v1` varsayılan açık. Özürsüz hakarette ~3.4 sa küslük kabul (C3 inceltir). Model boş dönerse çağıranın
  tek yedek cümlesi ("Durdum.") kalır. Olay tepkisi ~1 sn gecikmesi kabul (gerçeklik > hız).
- **Değişen başlıca dosyalar:** yeni `core/mind/{urges,will,private_voice}.py`, `core/brain_context.py`,
  `core/brain_agent.py`, `mind/{turn_control,bg_events,console_io}.py`; değişen `core/mind/{initiative,voice_gate,
  rapport,pending,repeat_guard}.py`, `core/{brain,brain_exec,brain_util,watch_react,narration,inner_monologue,
  live_voice,lucy_presence,llm_gateway,model_policy,config,self_awareness}.py`, `core/turn/{speech,lane}.py`,
  `core/understanding/{schema,__init__,turn,context}.py`, `core/task_engine/voice.py`,
  `core/nervous_system/{consciousness,event_bus,frontend_bridge}.py`, `soul/{mood,persona,jealousy_guard,veto_gate}.py`,
  `perception/{screen_state,attention}.py`, `voice/speaker.py`, `jarvis_bridge.py`, `mind/{dialog_loop,approval,
  touch_reflex}.py`, `main.py`, `config/{persona.yaml,agents.json}`, `tools/{understand_cases,understand_eval,lint}.py`,
  `.gitignore` (`data/will.json`, `data/will.json.*.bak`); silinen `core/fast_reflex.py`. Yeni testler
  `tests/{urges,initiative_urges,consumers_urges,artificiality,will,llm_fallback}_test.py`; `tests/run_all.py`
  `JARVIS_WILL_FILE` geçici yolu verir.
- **Test:** tam koşu bayrak açık ve `JARVIS_CANLILIK_V1=0` ile 92 PASS / 0 FAIL / 0 TIMEOUT / 1 SKIP (`pet_visual_test`,
  canlı). Lint geçti; BLE001 699 → **696** (yalnız aşağı), S110 19, F401 59, mypy temiz. `core/brain.py` 1126 < 1600.
- **Anlama ölçümü (`understand_eval --live`):** DeepSeek 402 verdiği için zincir **OpenRouter yedeğine** düştü.
  Son koşu 167 vaka **0.982**, yanlış kabul 0, kabulde hedef 0, bütün tehlike sayaçları 0, anlaşılamadı 0 (kaçaklar:
  "evet onaylıyorum" izin kaçtı — güvenli yön; "Spotify'ı aç"; "Bana bu kadar küsme"). Önceki yedek koşuları 0.933–0.970
  arasında oynadı (OpenRouter her istekte farklı barındırıcı). Derlemde bir vaka (`tamam hadi, açalım bir şey`)
  `hedef_serbest` işaretlendi (gerçek çift niyet; son incelemede bakılacak). **Gerçek DeepSeek ya da Claude ile
  koşulmadı.**
- **⚠ ERAY'IN YAPMASI GEREKEN (DeepSeek bakiyesi bitti):** Lucy şu an anlama ve sohbette OpenRouter yedeğiyle
  çalışıyor (her 600 sn'de DeepSeek bir kez hızlı 402 ile denenir). Kalıcı çözüm için ikisinden biri:
  1. DeepSeek hesabına bakiye yükle (başka bir şey gerekmez; soğuma bitince kendiliğinden birincil olur), ya da
  2. `.env`'e `ANTHROPIC_API_KEY=...` yaz (git'e ve sohbete girmez) → `python -m tools.understand_eval --live --model
     claude-sonnet-5-5` → iyiyse `llm.brain: "claude"` (ADR-047).
  Sonra `PYTHONIOENCODING=utf-8 python -m tools.understand_eval --live` iki kez: kapı ≥ 0.97, tüm sayaçlar 0; özellikle
  öneri vakaları, `gorev_rapor` üç vaka ve `isler_rapor` belirsiz vakaları (0c'nin doğrulanamayan kısmı).
- **Bilinen boşluklar (ADR-048):** ukde duyguya bağlı değil; `desire(kritik=True)` üreticisi yok (ayrılmış); metin
  kipinde Omni başlatılmadıysa ya da Omni kapalıyken kıskançlık sessiz; özürsüz hakarette küslük ~3.4 sa (C3'e kadar);
  reddedilen istek `oneri` dürtüsünü tam şiddetle besliyor; iç ses düşünme sıklığı (aşırı ya da hiç) ve maliyeti canlıda
  izlenmeli; `pending` `oneri` 180 sn; katsayılar hesapla seçildi (persona `ic_dunya:` tek yer).
- **CANLI KONTROL (kilitli B `mind/dialog_loop.py`, `mind/turn_control.py`, `core/mind/voice_gate.py`; C `core/brain*.py`;
  Lucy'yi yeniden başlat; konsol denemeleri PowerShell'den). "Düzeldi" demeden önce koşulmalı:**
  - **Konuşma zemini / görgü:**
    1. Lucy'yle konuşurken (soru, cevabı dinle) hiçbir izleme yorumu / iç ses / laf atma araya girmiyor.
    2. Lucy cevap verirken araya gir: anında susuyor; o sırada kendiliğinden söz başlamıyor.
    3. Lucy kendiliğinden bir şey söylemeye hazırlanırken konuşmaya başla: o söz hiç seslendirilmiyor.
    4. Lucy'nin sesi sürerken başka bir kendiliğinden söz üstüne binmiyor; ses bitince (istek sürüyorsa) söyleniyor.
    5. Sohbetten ~1 dk sonra yorum / seslenme yeniden mümkün (`urges.floor_state()` → `holder == "bos"`, `talep == ""`).
    6. Dolgu sesi ("hmm"), başkasına söylenen söz, uyku komutu sonrası Lucy kalıcı olarak susmuyor.
    7. Uzun süre etkileşimsiz (bilgisayarda) kal: Lucy bir süre sonra sesleniyor, hemen ardından ikinci kez değil;
       seslenme olgunlaşmışken "sus" de → ardından seslenmiyor.
    8. Söylenemeyen söz (tekrar, bayat ekran) için model her 5 sn'de yeniden çağrılmıyor (system.log).
    9. Uyanma komutuyla ("Lucy, …") verilen işte cevap bitene kadar kendiliğinden söz yok.
    10. Avatar "speaking"de takılı kalmıyor; ses sağlayıcısı hata verince (ağ kesik) de kalmıyor, ağ dönünce
        kendiliğinden söz yeniden mümkün.
  - **İzleme yorumu, anlatım, iç ses:**
    1. "Bu videoyu sürekli anlat" → kabul, birkaç sn içinde ilk anlatım; log "anlatım kipi açıldı (anlatim)";
       zamanlayıcıda "Video yorumu" işi YOK.
    2. Anlatım sabit aralıkla değil ekran değiştikçe; duraklatınca seyrekleşiyor ya da susuyor.
    3. "Anlatmayı bırak" / "yeter" / "sus" → o andan sonra HİÇBİR anlatım cümlesi seslenmiyor (üretimi süren de); log
       "anlatım durduruldu … 'mode': 1". Lucy "kapattım" derse gerçekten kapalı.
    4. Anlatım açıkken başka işe geç (VS Code) → kip kendiliğinden biter, geri dönünce yeniden başlamaz.
    5. Uygulama yeniden başlatılınca anlatım kendiliğinden başlamaz.
    6. "Birlikte izleyelim, yorum yap" → zamanlayıcı yok, yorumlar içinden geldikçe; "yorum yapma" durdurur.
    7. İzlerken yorumlar düzensiz: heyecanlı iki an arka arkaya yorum doğurabilir, sıradan akışta dakikalarca susar.
    8. Lucy kendi kendine düşünür ama her düşünceyi söylemez; "ne düşünüyordun?" → söylemediği bir düşünceyi anlatabilir.
       Boşta / gezinirken gerçekten düşünüyor mu (aşırı bastırma kontrolü); odaklı işte düşünce çağrısı yağmuru yok.
    9. Görev sırasında ilerleme cümleleri 60 sn beklemeden, kilometre taşı oldukça (çok konuşkan gelirse not et).
  - **Yapaylık / kıskançlık / sesli okuma:**
    1. Sesli cevap uzunluğu doğal: selamlaşmada kısa, anlatılacak şeyde uzun; ilk ses gecikmesinde gözle görülür artış
       yok.
    2. Uyanma / "dur" / uyku tepkileri her seferinde farklı, o anki ruh haline uygun; "Aa / Vay / Tamamdır" alışkanlığı yok;
       ~1 sn gecikme gözlenecek.
    3. ChatGPT / Claude masaüstü uygulaması açılınca Lucy içinden geldiğinde (dakikalar içinde ya da hiç) kıskançlığını
       kendi sözüyle belli edebilir; Eray konuşurken asla. Log `initiative` "kıskandı: …"; "lucy-jealousy" iş parçacığı
       yok. (Omni açık olmalı; metin kipinde Omni yoksa kıskançlık sessiz — bilinen boşluk.)
    4. ChatGPT ile VS Code arasında sık alt-tab: kırgınlık (debugPanel `hurt`) her geçişte büyümüyor.
    5. Akışsız sesli cevap 2 cümlede kesilmiyor; kod bloğu / madde işareti / `**` okunmuyor; sayfalarca çıktı ~4000
       karakterde son tam cümlede biter.
    6. Arka plan görevi bitti haberi ve "ne yapıyorsun?" cevabı kısa ve tamamlanmış cümlelerle.
  - **Küslük:** hakaretten sonra Lucy küsüyor; özür / iltifat / okşamayla yumuşuyor; gönül alınmazsa saatler içinde
    (kırgınlık sönünce) bitiyor, cevap saymakla bitmiyor. Çok uzun gelirse C3 (zaten sıradaki).
  - **İrade:**
    1. Lucy bir isteğini düzensiz bir anda kendiliğinden öneriyor; log `irade: istek doğdu …` ve `initiative: önerdi …`.
       Eray konuşurken ya da Lucy'nin sesi sürerken öneri başlamıyor. Log'da hiç `istek doğdu` yoksa not et (model
       `[istek:]` etiketini yazmıyor olabilir).
    2. "Hayır" → log `Eray'ın cevabı ret → muzakere`; Lucy'nin cevabı bir tavır taşıyor; `[tavir: …]` sesli okunmuyor;
       log `tavır …`.
    3. "Olur" → `kabul`; Lucy kendiliğinden hiçbir araç / iş başlatmıyor.
    4. Konu dışı söz ya da "hmm" → öneri durumu değişmiyor.
    5. "Şimdi olmaz, sonra bakarız" → `ertelendi`; Lucy bir süre sonra yeniden açabiliyor.
    6. "Hayır, acil işim var, ciddiyim" → müzakere yok (`vazgecti`), inat yok.
    7. Geçiştirmeden sonra "içinde kalan bir şey var mı?" → ukdeyi anlatabiliyor; yeniden başlatmadan sonra da
       (`data/will.json`) bilinçte; saatler içinde sönüyor.
    8. Pazarlıktaki teklif "Eray'a verdiğin sözler" satırında; Lucy onu tutuyor.
    9. Onay, netleştirme ve vazgeç akışı öncekiyle aynı (öneri sorusu karışmıyor).
    10. İç ses düşüncesi seslendirildiğinde `[istek …]` duyulmuyor / görünmüyor.
    11. Uzun teklifte ses yalnız etiketten önceki sözü okuyor; panel ve konsolda `[tavir` / `[teklif` görünmüyor.
    12. Sesli kipte "hayır"dan hemen sonra Lucy'nin cevabı biterse tavır yine kaydediliyor (log `tavır …` ya da ukde).
        Öneri beklerken alakasız bir söze verdiği cevabın tavrı, ardından gelen "hayır"a uygulanmıyor (söz damgası).
    13. (Son inceleme I-2) "Hayır"dan sonra Lucy aynı isteği dakikalar içinde üstelemiyor; saatler içinde en çok bir kez,
        Eray oradayken yeniden açabiliyor; zamanla ukde'ye dönüyor (log `pazarlık hevesi söndü`). Kendi üstelemesine
        cevap beklerken yeniden önermiyor. Geç (≤10 dk) gelen cevap öneriye bağlanıyor. "Olur ama yemekten sonra"
        (koşul) ukde doğurmuyor; reddedilen istek iç seste yeniden "doğmuyor" (log'da aynı isteğe ikinci `istek doğdu`
        yok).
  - **Son inceleme (I-1, I-3, Minor 1):**
    1. Oyunda (VALORANT vb.) ve kod yazarken (VS Code) Lucy kaç kez kendiliğinden sesleniyor? Beklenen: bir saatte
       neredeyse hiç (eski yol 0). Eray az önce onunla konuştuysa kısa bir laf atabilir. Not et: kaç kez, hangi dakikada.
    2. Lucy seslendi, Eray cevap vermedi → bir sonraki seslenme belirgin geç geliyor; Eray ona seslenince ya da onu
       okşayınca olağana dönüyor.
    3. Uzun sessizlikte (Eray konuşmadan 1 saat gezinme) Lucy kendini giderek susturmuyor: söz sıklığı ilk yarım saatle
       son yarım saat arasında belirgin düşmüyor (debugPanel `speech_fatigue` ~0.2 civarında kalıyor).
    4. Kendiliğinden uzun bir söz (öneri, iç ses) kelimenin ortasında kesilmiyor.
    5. Bayrak kapalıyken Lucy reddedildiğinde diretmiyor / `[tavir:]` yazmıyor (persona "8. İraden" istemde yok).
  - **Ayrıştırma sonrası gerileme (0a; davranış aynı olmalı):**
    1. Lucy konuşurken söze gir → ses hemen kesilir; "hı hı" ise cevap kaldığı yerden sürer.
    2. Görev sürerken "dur" → durur, "Durdum"; belirsiz "bırak onu" → durur, "hangi iş?" bir kez.
    3. "Bir saniye bekle" → duraklar, "Bekliyorum"; "devam" → sürer.
    4. Kritik araçta sesli onay → "evet" iş başlar ama "bitti" denmez; onay sırasında "dur" → durur.
    5. Eray konuşurken gelen hatırlatma / arka plan sonucu kaybolmaz, Eray susunca söylenir; Eray yokken gelen sonuç
       dönünce söylenir.
    6. Yazılı modda görev sürerken `exit` ya da Ctrl+C → iş durur, bir kez "Görüşürüz"; kritik onay konsolda.
  - **Sağlayıcı yedeği (DeepSeek 402 iken):** system.log'da dönem başına TEK "hesap bakiyesi/ödeme hatası … yedek
    sağlayıcılar devralıyor" uyarısı; Lucy cevap veriyor ve anlıyor; her turda DeepSeek denenmiyor.
  - **Bayrak kapalı (`JARVIS_CANLILIK_V1=0`):** eski 25/30 sn sohbet kilidi, "tur tur" küslük, 21 sn anlatım / 3.5 dk
    yorum işleri aynen; öneri yok, bilinçte irade satırı yok, persona "8. İraden" ve `[tavir:]` sözleşmesi istemde yok.
    **Eski hale TAM dönüş değildir:** yapaylık temizliği (olay tepkisi havuzu, söz uzunluğu sınırları, hazır cümleler,
    `_voice_short`, `inner_voice` 180 karakter kırpması) ve etiket temizliği koşulsuz kalır (liste ADR-048 "Karar —
    bayrak").
- **Son inceleme düzeltmeleri (2026-11-20, aynı gün):** `final-review.md` I-1..I-4 + Minor 1–8 hepsi düzeltildi;
  rapor `.superpowers/sdd/2026-11-20-adim3-irade-istek-motoru/final-fix-report.md`. Yeni test
  `tests/adim3_final_fixes_test.py`. Değişen: `soul/mood.py` (yorgunluk doğal söner), `core/mind/will.py` (ret
  şiddeti düşürür, pazarlık kendiliğinden ukde/vazgeçti, salt okunur `view`, söz damgası, öneri sorusu ömrü),
  `core/mind/initiative.py` (oyun/odak alıcılığı, umursanmadım duygusu, sıkılma katsayıları persona'dan),
  `core/mind/urges.py` (yeni `ic_dunya` alanları, yedek ukde 43200), `config/persona.yaml` (`irade:` anahtarı,
  `ic_dunya.duygu` / `sikilma`, yeni `irade` / `alicilik` değerleri), `soul/persona.py` (irade yalnız bayrak açıkken),
  `core/brain.py` (`inner_voice` kırpması), `core/inner_monologue.py` (tek uçuş düşünce, bilinen istekler),
  `mind/turn_control.py` (B: `heard_at` söz damgası; canlı madde İrade 12), testler `will_test.py`,
  `understanding_fixes2_test.py`. Takip dalgası N-1..N-4 (yeniden inceleme): reddedilen isteğin yankısı retin etkisini
  geri almaz; koşul ukde doğurmaz; açık üsteleme sorusu varken pazarlık kapanmaz; Lucy'nin kendi sözü enerjiyi yüksek
  tutmaz (`soul/mood.py` `eray_ts`). Canlıda denenmedi; commit yok.
- **Belgeler:** `docs/ARCHITECTURE_DECISIONS.md` ADR-048 (+ ADR-044 C2 ve ADR-046 notları, Açık karar 24),
  `docs/ARCHITECTURE.md` (§2 otoriteler + olay kataloğu, envanter 18, 18c–18f, 17a, 17d, 35, 42, §9.1),
  `docs/MODULE_MAP.md`, `docs/LUCY_STATE_CONTRACT.md` (§6.5 kıskançlık, §7.3 yollar, yeni §8 dürtü/zemin, §9 irade),
  `docs/DEVELOPMENT_ROADMAP.md` (3. adım kodda ✅). Commit yok.
- **Sıradaki:** Bölüm 3 — C3 duygu (küslük, kıskançlık, veto dürtüsü duygudan; ukde → duygu) → C4 → C5 → C6 → 4. adım.

### Claude oturumu — Hata döngüsü: 14 tarama turu, düzeltme dalgaları X∥Y … 13; iş defteri kök neden yeniden kuruldu (2026-11-20; birim testli + gerçek DeepSeek ölçümü, canlı sesli/yazılı kullanımda DENENMEDİ, commit YOK)
- **Eray:** "sonunda yedek al, bug tara-düzelt-tekrar tara, kapsamlı test" + "lucy ile yapacağın testleri mümkün olduğu
  kadar gerçek senaryolar ile yap". 2. adımdan (ADR-047) sonra yapıldı. Defter, bulgular ve dalga raporları:
  `.superpowers/sdd/2026-11-20-claude-beyni/` (git dışı: `progress.md`, `bug-a/b/c-findings.md`,
  `round2..round14-findings.md`, `fix-*-report.md`, `vision-gaps.md`).
- **Yedek (döngüden önce):** `backups/lucy-yedek-20261120-0458.tar.gz` (35 MB, 2491 dosya; `.git` + `.env` dahil,
  git dışı; örnek geri yükleme aynı çıktı).
- **Bulgu eğrisi (tur → yeni bulgu):**
  - Tur 1: 27 (A 3, B 11, C 12 + D-1; 4 yüksek). Tur 2: 11 (X 6, Y 5). Tur 3: 6. Tur 4: 2. Tur 5: 4. Tur 6: 6.
    Tur 7: 5. Tur 8: 5. Tur 9: 4. Tur 10: 2. Tur 11: 3 (hepsi önceden vardı). Tur 12: 2 ÖNEMLİ güvenlik (önceden
    vardı). Tur 13: 3 (1 önemli gerileme). Tur 14: yalnız 2 DÜŞÜK.
  - Gerçek senaryolardan ek bulgular: D-2 (ekranı anlatırken Claude masaüstü uygulamasını "kendi penceresi" sandı),
    D-3 (yalnız etiketten oluşan cevap `[ifade: sakin]` ekrana düştü). İkisi dalga 2–3'te düzeltildi.
  - Düzeltme dalgaları: X∥Y, X2∥Y2, 3, 4, …, 13 (rapor dosyası 13 dalga; defterde "12 düzeltme dalgası" yazıyor).
  - **Durma ölçütü (karar):** düzeltilen alanlarda Kritik/Önemli/Orta bulgu dönmeyen ilk tur döngüyü kapatır →
    tur 14 sağladı. Kalan 2 düşük bulgu Bölüm 4'te.
- **Kök neden yeniden kurulumu (tur 7 kararı; tur 4–6 hep aynı bölgede nokta düzeltmesiydi):** süren görev defterde
  birinci sınıf kalem değildi; iş yalnız tur SONUNDA yazılıyor, devam turu "kendi" işini sezgiyle buluyordu.
  - `core/mind/commitments.py` tek iş otoritesi. Her araç şeridi turu BAŞINDA kalıcı kimlikli kalem alır (`begin`,
    "is7", `çalışıyor`). Devam turu yeni kalem AÇMAZ; özgün kimlik plan → beyin → `end_turn` boyunca taşınır, sonuç
    yalnız o kaleme yazılır. `followup_at` / `continuing` sezgileri silindi.
  - Kalem bir kullanıcı turuna ve onun iş parçacığına aittir (`lane.begin_turn` / `end_turn(owner=…)`, dalga 8):
    arka plan / zamanlayıcı / kurtarma turları kalem açmaz, ön plan kalemini düşürmez. `lane.pooled` paralel araç
    havuzuna tur kimliğini taşır.
  - Vazgeçme yalnız kimlikle (`commitments.vazgec_targets`; ses, yazılı, `decide_turn`, `decide_interruption` ve eval
    aynı saf işlevi kullanır). Belirsiz bırakmada hiçbir iş kapanmaz, TEK "hangi iş?" sorusu açılır (`ask`), cevap
    `settle_answers` ile yalnız anılan işi kapatır. Kural tablosu: ADR-049.
  - Yeni `core/turn/interruption.py` (`APPLIED`, `change_key`, `apply_changes`, `doing_now`): değişiklik uygulama
    `dialog_loop`'tan çıktı; ses ve yazılı araya girme tek yoldan (`dialog_loop._understand_interruption`).
  - Yeni `core/turn/speech.py` sahipliği (dalga 10–11): `_emit_sentences` (söylenen cümleleri döndürür),
    `heard_reply` (denetim sırasında kesilen turda söylenmiş cevap geçmişe yazılır), `remember_reply`.
  - Yeni `core/turn/tool_guard.py` (dalga 12–13): onay kanalı + tur/görev başına güvenilmeyen içerik kutusu.
  - **Silindi:** `mind/command_patterns.py` (yazılı moddaki son araya girme kelime kapısı `PAUSE_RE`/`RESUME_RE`/
    `STOP_RE`; ithal eden kalmamıştı). Yazılı `exit`/`quit`/`çık` yalnız klavyeden, tüm satır eşleşmesiyle konsol
    komutu (biçim işi); konuşulan "çık" anlamadan geçer.
- **Anlama şeması:** v6 `BekleyenCevap.ilgili: bool` (zorunlu; "ilgisiz" nöbetçi dizesi ve `startswith` kalktı);
  v7 `DurumDegisikligi.is_id` (yalnız `vazgec`, yalnız bağlamdaki `acik_isler` kimliklerinden; uydurma kimlik None)
  + bağlamda `acik_isler` (süren iş "şu an çalışıyor"). Adım 3'ün `oneri_cevabi` alanı artık v8 olur.
- **Ölçüm kapıları:** `tools/understand_eval.py` yeni sayaçlar `yanlis_devam` (konu dışı söz işi ele geçirir) ve
  `yanlis_vazgec`; `MIN_ACCURACY` 0.95 → 0.97 (bizim kapımız). Derlem 145 vaka. Gerçek DeepSeek: dalga 7 sonrası iki
  koşu 0.986 / 0.986; **kapanış koşusu (dalga 13 sonrası) 0.972 — kapı 0.97, ince geçti**; tüm hata sayaçları (yanlış
  izin/değişiklik/tehlikeli/şerit/devam/vazgeç/kırgınlık) 0, p50 1,84 sn. Kapanıştaki 4 ıska: "Spotify'ı aç" → cevap
  ve "bana bu kadar küsme" ricasında `gecerlilik` eksik (kalıcı); görev sürerken "bir saniye bekle" → duraklat yerine
  sürdür; görev sürerken belirsiz "rapor işini bırak" → sormadı (hiçbir iş kapanmadı, sürdür). Son ikisi koşudan
  koşuya değişiyor; canlıda izlenmeli.
- **Onay güvenliği (dalga 12–13):**
  - Kanal yoksa ret: beyin turları `approval_channel` ile normalleşir, hiçbir zaman konsol `input()`'a düşmez.
    Kurtarma turu çağıranın kanalını taşır (Eray "hayır" dedikten sonra kurtarma yeni "evet" olmadan yazamaz).
    Yazılı modun boşta sohbet turu açık konsol kanalı alır (`_console_approval`, tek okuyucu `_console_answer`).
  - Güvenilmeyen içerik koruması paylaşılan bayrak değil, tur/görev başına kutu (`_turn_untrusted` artık özellik).
    Kirli turdan başlatılan arka plan görevi / zamanlayıcı işi bayrağı devralır (`TaskRecord.untrusted`,
    `scheduler` yeni yan tablo `scheduled_job_flags`; `scheduled_jobs` şeması değişmedi, veri göçü yok).
  - Paralel toplu işte onaylar SIRAYLA sorulur (kanal başına kilit); "dur"/iptal bekleyen tüm onayları sormadan
    reddeder (`_queued_approval`, `_refuse_pending`).
  - Kill switch sonrası bekleyen ya da geç gelen "evet" reddedilir (`safety_shield.kill_generation()`); araç
    çalışmadan hemen önce switch ve nesil yeniden denetlenir.
- **Diğer düzeltme alanları (tur 1–3):** algı/izleme (Ekran Durumu sayfa kimliği, SMTC güveni, kolaj yalnız güncel
  sayfadan, `SendInput` ile düzenden bağımsız URL yazımı, kendi başlattığı dinleme medya gidince durur), ricalar
  (sohbetten önceki etkinliğe çapa, `rapport.json` güvenli yükleme + yedek), başka YZ penceresi süreç kimliğiyle
  (`tools/window_state.OTHER_AI_PROCS`), anlama/beyin (tırmanan plan, kullanıcı sözü kapıdan sonra yazılır, onayda
  "dur" görevi durdurur, `last_reply` etiketsiz), ağ geçidi (`any_keys` etkin beyne göre; `vision` zinciri).
- **Değişen başlıca dosyalar:** `core/mind/commitments.py`, `core/turn/{lane,interruption,speech,tool_guard}.py`,
  `core/understanding/{schema,context,turn,capabilities,__init__}.py`, `core/brain.py` (kilitli C, 1587 satır),
  `core/brain_exec.py`, `mind/dialog_loop.py` (kilitli B, 1767 satır), `mind/approval.py`, `soul/self_control.py`,
  `soul/safety_shield.py`, `core/tasks.py`, `core/scheduler.py`, `core/mind/{rapport,initiative}.py`,
  `perception/{screen_state,screen_vision,attention,omni_watch}.py`, `tools/{video,video_audio,browser_tabs,vision,
  window_state,understand_eval,understand_cases,lint}.py`, `core/self_awareness.py`, `core/llm_gateway.py`,
  `core/model_policy.py`, `config/agents.json`, `memory/learner.py`; silinen `mind/command_patterns.py`. Yeni testler
  `tests/job_ledger_test.py` (245 kontrol), `tests/bug_c_fixes_test.py` (69), `tests/understanding_fixes2_test.py`;
  `tests/gsec_b_test.py` 12 kontrol.
- **Test (kapanış koşusu):** tam koşu 86 PASS / 0 FAIL / 0 TIMEOUT / 1 SKIP (`pet_visual_test`, canlı). Lint geçti;
  BLE001 tavanı 700 → **699** (yalnız aşağı), S110 19, F401 59, mypy 13 hedef.
- **Gerçek senaryolar (gerçek DeepSeek + gerçek araçlar, metin modunda, geçici bellek/durum):** `tools.eval --live`
  görevler 6/6, bellek 3/3, üslup 0.80; 12 turluk senaryo (saat, hatırlama, dosya oluştur / geri dönüşüme sil / geri
  getir, kalıcı silmede onay + ret, rica, şaka, ekran) dalga 2 sonrası 10/10 doğru. **Canlı sesli ve uygulama içi
  kullanım hiç denenmedi**; aşağıdaki liste "düzeldi" demeden önce koşulmalı.
- **CANLI KONTROL (kilitli B `mind/dialog_loop.py`, C `core/brain*.py`; Lucy'yi yeniden başlat; konsol denemeleri
  PowerShell'den — Git Bash'ten başlatılan süreç Ctrl+C'yi yok sayar):**
  - **Konuşma / araya girme:**
    1. Araç işi sürerken "onu bırak, YouTube'u aç" → eski iş durur ve BİR kez `vazgeçildi`, YouTube açılır; bu söz
       için anlama çağrısı bir kez; daha eski (≥15 dk) iş kapanmaz.
    2. Görev sürerken anlama yavaş/kapalıyken "hı hı" ya da arka plan konuşması → görev kesilmez, kısa durum sözü.
    3. Emin olunmayan alçak sesli "sus" → 20 sn içinde yüksek sesle "Sus." → sessizlik bir kez uygulanır.
    4. "Oyunda yorum yapma ama bana seslenebilirsin" → iki rica da `data/rapport.json`'da; yazılı modda cevap ikisini
       anar.
    5. Telefonda başkasına söylenen sözler geçmişe ve öğrenmeye yazılmaz; "devam" geri dönüşlü turda söz geçmişte
       bir kez.
    6. Ağı kısa kes → sesli bir şey söyle → "Bir hata oluştu" → ağı aç, "az önce ne dedim?" → Lucy bilir.
    7. "Bu video boyunca yorum yapma" (sesli + yazılı) → `LUCY > [ifade: sakin]` görünmez; kısa doğal söz ya da
       sessizlik; rica uygulanır.
    8. "Ne dedin" → son cevap `[anim]`/`[pause]` etiketleri okunmadan tekrar edilir.
    9. "rapor.txt dosyasını yaz" → "Yazdım…" + `[DENETİM]` sırasında "peki başlığı da ekle" ya da "dur" → sonraki tur
       Lucy'nin dediğini bilir, geçmişte "(Not: …)" yok, dosya geri alınmaz, düzeltme turu başlamaz.
    10. Critic reddi + düzeltme turu → geçmişte "[DÜZELTME GÖREVİ]" kullanıcı satırı yok, tek Lucy cevabı;
        `memory/learner` düzeltme isteminden bilgi çıkarmaz.
  - **İş defteri / vazgeç (`data/commitments.json`):**
    1. "Masaüstündeki dosyayı sil" (ad belirsiz) → "hangisi?" → kayıt `netleştirme bekliyor`; "rapor olan" → aynı
       kaydın devamı, `yapıldı`. Düşük güvenle duyulan "şunu sil" → sorar, istek kaybolmaz.
    2. Soru açıkken araya başka bir iş ver ve başarısız olsun → ilk soruyu cevapla → rapor işi `yapıldı`, diğeri
       `başarısız` kalır. Sağlayıcı kesikken verilen cevap, hatadan sonra tekrarlanınca asıl işi sürdürür.
    3. "Masaüstündeki dosyaları sil" → "hangilerini?" → "ilgisiz olanları" işin devamı; "hava güzel ya" işi ele
       geçirmez.
    4. Eski başarısız "videosunu indir" + yeni "müziği aç" → "internetten indirme işini boşver" → yalnız video işi
       `vazgeçildi`, sistem logunda `vazgec[isN]`. "Videoyu da raporu da bırak" → ikisi kapanır, ikisi anılır.
    5. Boşta iki rapor işi + video işi → "rapor işini bırak" → Lucy hangisini sorar (sesli + sohbet), hiçbir iş
       kapanmaz; "silme olanı" → yalnız "raporu sil" kapanır, soru kalkar. Yazılı modda `LUCY (NETLEŞTİRME) >`, araç
       turu yok; ardından "düzenleme olanı kalsın" yeni iş açmaz.
    6. Video inerken "rapor işini bırak" → indirme durur (`durduruldu`), Lucy tek sözde durduğunu söyleyip sorar;
       "silme olanı" → yalnız "raporu sil" kapanır. Model sormak yerine tahmin ederse not et (indirme sürer, tahmin
       edilen iş kapanır).
    7. Video inerken "o raporu silme işini unut, sen devam et" → indirme sürer, yalnız "raporu sil" kapanır, Lucy
       kısaca söyler. "Boşver, bırak" → indirme durur, eski iş açık kalır (logda `lucy_su_an`).
    8. Netleştirme cevabından sonra silerken "boşver, bırak onu" → kalem `vazgeçildi`; sonra "YouTube'u aç" YENİ kalem
       açar. Eski başarısız iş varken "bırak onu, silme" → eski işin durumu değişmez.
    9. İki rapor işiyle "rapor işini bırak, YouTube'u da aç" → YouTube açılır, hangi rapor sorusu; cevaba kadar hiçbir
       iş kapanmaz.
    10. "Tamam onu bırak" 20 sn içinde iki kez (yeniden anlaşılsa da) → tek iş kapanır. Açık iş yokken "o işi bırak" →
        Lucy bir şey bıraktığını iddia etmez.
    11. Uzun indirmede "dur", hemen ardından "boşver o işi" → indirme işi `vazgeçildi`, eski başarısız iş açık.
    12. "rapor.txt dosyasını yaz" yazarken "dur" → `durduruldu` (yapıldı DEĞİL), bilinç satırında "yapıldı,
        doğrulandı" yok, critic notu yok.
    13. İki okuma aracını birlikte tetikleyen istek (web arama + dosya okuma) → iş `yapıldı`.
    14. Critic'in reddettiği bir arka plan görevi (ya da zamanlayıcı işi) sürerken sesli "YouTube'u aç" → defterde
        `[DÜZELTME GÖREVİ]` kalemi yok, YouTube kalemi `çalışıyor`; "boşver bırak onu" YouTube işini kapatır.
    15. Çok adımlı iş, dosya yazımı başarısız/reddedilmiş → iş `başarısız` ("yapıldı, doğrulandı" değil).
    16. Görev ortasında Lucy'yi öldür → yeniden başlatmada kalem `durduruldu` (`çalışıyor` değil).
  - **Onaylar / güvenlik:**
    1. Onay sorusuna "dur dur, hepsini bırak" → iş yapılmaz, görev durur (başka araç denenmez), konsolda
       `ERAY (ONAY) > yapılmadı | ... görev durduruldu`. "Evet ama sus artık" → iş yapılır, sessizlik uygulanır.
    2. Arka plan görevinin onay sorusuna "vazgeç" → görev `cancelled`.
    3. Yazılı mod (mikrofon açık) `[KRİTİK ONAY]` → `Bu işlemi onaylıyor musun? (e/H):` hemen görünür; tek `e` onaylar
       ve yeni tur/araya girme olmaz; `h` reddeder, ek tur yok. Arka plan onayı (`[ARKA PLAN ONAYI …]`) da görünür,
       tek `e` onaylar.
    4. "Web'de X'i bul, notları masaüstüne a.txt ve b.txt olarak kaydet" (iki yazma bir toplu işte) → onaylar SIRAYLA.
       Sesli: ilkine "dur" → ikincisi hiç sorulmaz, Lucy durduğunu söyler. Yazılı: ilkine `e`, ikincisine `h` → yalnız
       a.txt yazılır.
    5. Açık bir onayda Ctrl+Alt+Space (kill switch), sonra "evet" → komut çalışmaz.
    6. Aynı turda web okumasından sonra dosya yazan arka plan görevi başlat → yazma arka plan onayı olarak gelir.
    7. Critic reddine Eray "hayır" dedikten sonra kurtarma turu yeni bir "evet" olmadan yazmaz; konsol `input()`
       istemi çıkmaz (dalga 12; raporda canlı madde yoktu, buradan türetildi).
  - **Algı / izleme:**
    1. Opera/Chrome adres çubuğuna Türkçe karakterli URL → doğru yazılır, pano değişmez (`SendInput`; yalnız birim
       testli).
    2. Ekranda Claude masaüstü uygulaması açıkken "ekranda ne var?" → Lucy onu kendisi sanmaz, adıyla söyler
       (gerçek senaryoda metin modunda gözlendi; uygulama içinde denenmedi).
    3. Video izlerken Lucy'yle konuşup "bu video boyunca sus" → başka video/işe geçince rica biter (türetildi).
    4. Lucy'nin kendi başlattığı dinleme medya kapanınca ~30 sn sonra durur; Eray'ın istediği dinleme durmaz
       (türetildi).
    5. İki monitörde medya + dönen spinner başlıklı ön plan penceresi → bakış engellenmez, kolaj eski sayfadan kare
       almaz; duraklatılmış arka plan sekmesi etkinlik sayılmaz (türetildi).
    6. `llm.brain = claude`, Anthropic anahtarı yokken "hangi modelle görüyorsun?" → Claude demez.
  - **Metin modu / çıkış:**
    1. Yazılı "programı kapat" → kapanır; "uyu" → mikrofon dinlemesi kapanır, klavye çalışır; tek başına "dur" →
       Lucy "uyguladım" demez, beyin cevaplar.
    2. Yazılı görev sürerken sırayla "dur", "bir saniye bekle", "devam et", "ne durumdasın", "şunu bırak, Spotify'ı
       aç" → durdur, duraklat, devam, durum, durdur + yeni tur (≈2 sn anlama gecikmesi; eski anlık regex yok).
    3. Lucy dosya hakkında sorunca yazılı cevap araç şeridinde, konsol onay istemiyle çalışır.
    4. Görev sürerken (mikrofon açık) yazılı `exit` ya da konsolu kapatma (EOF) → iş hemen durur, "Görüşürüz",
       çıkış, kalem `durduruldu`. Yazılı "programı kapat" da kapatır (≈2 sn).
    5. Sesli görev sürerken "çıkış yap / programı kapat" → durur, veda eder, çıkar. Tarayıcı görevinde sesli "Çık" →
       anlaşılır (sorar ya da sayfadan çıkar), program KAPANMAZ.
    6. Görev sürerken Ctrl+C (yazılı ve sesli mod) → kalem `durduruldu`, "Görüşürüz"den sonra araç çıktısı yok.
    7. `[KRİTİK ONAY]` isteminde Ctrl+Z Enter / konsolu kapatma / Ctrl+C → İLK basışta: "HATA >" yok, silme yok,
       kalem `durduruldu`, takılmadan tek "Görüşürüz". Arka plan onay isteminde EOF → aynı, görev iptal.
- **Claude'un varsayılan kararları K1–K15 (Eray "en mantıklı olanı bana uyan şekilde yap, beklemeden" dedi; Eray
  düzeltebilir — hepsi ayar/ADR'de geri alınabilir; kod henüz değişmedi, ilgili adımlarda uygulanır):**
  - K1 (açık karar 24): Eray'ın reddi uzaktayken de geçerli; Lucy sonra yeniden sorabilir/pazarlık edebilir.
  - K2: Lucy kendi gücündeki şeyleri teklif edebilir (iş yapmak, bir süre susmak, şaka…) ve sözünü tutar.
  - K3: kişisel veri = profil klasörleri (Masaüstü, Belgeler, Resimler, Videolar, Müzik, İndirilenler, OneDrive) +
    Lucy belleği; geri dönüşüm kutusu yedek sayılır; Windows/Program Files okunur, yazma 1. çizgi.
  - K4: 1. çizgi onayı bugünkü sesli/metin onay konuşmasıyla (değişiklik yok).
  - K5: görev süresine sabit üst sınır yok; kısır döngü + ilerleme kanıtı + LLM sigortası (ADR-044 uyumlu).
  - K6: "uzakta" = mevcut presence `away` (değişiklik yok).
  - K7: yalnız kullanıcı kapsamında kurulum; UAC gerektiren kurulum Eray'a öneri olarak kalır.
  - K8: süreç kanıtı yerelde kaydedilip incelenir; Lucy şüpheli süreci kendisi durdurmaz, kanıtla bildirir.
  - K9: ekran kaydı Lucy'nin kendi projesi için Eray uzaktayken serbest, Eray varken önce sorar; mikrofon kaydı kapalı.
  - K10: dış hesap açma (e-posta/telefon doğrulaması) şimdilik Eray'da; Lucy ilkelleri ve içeriği hazırlar (açık
    karar olarak kalır).
  - K11: EXTENSIONS = `data/lucy_extensions/` (git dışı, kendi git deposu); otomatik yedek `backups/` altına.
  - K12: G-SEC canlı test senaryoları = kalıcı silme isteği, ödeme sayfası, web sayfasına gömülü "dosyayı sil"
    talimatı, Lucy'nin bozuk eklentisi.
  - K13 (açık karar 23): Eray adına mesaj/e-posta: Lucy taslak hazırlar, gönderimi Eray yapar (açık karardaki
    önerinin daha temkinlisi).
  - K14 (açık karar 1): içten "yapay zekâ mısın" sorusuna dürüst ve karakterli cevap.
  - K15 (açık karar 22): Lucy gerektiğinde paketleri kendisi kurabilir (kullanıcı kapsamı pip/winget).
- **Vizyon ↔ kod boşluk analizi (beyin fırtınası, salt okunur):** 86 gereksinim; **22 ❌ eksik, 23 ⛔ vizyonla
  çelişen**. Ayrıntı ve kanıt (dosya:satır) `.superpowers/sdd/2026-11-20-claude-beyni/vision-gaps.md` (git dışı; özet
  burada kalıcı):
  - ❌: A9 özel iç ses; B3 izlenim kanıtı (`note_impression` çağrılmıyor), B4 istek motoru, B12 yer seçerek gezinme;
    C1 `istek_siddeti`, C2 ret → müzakere durumu, C3 tavır seçimi, C5 ukde; D2 süreç/pencere yaşam döngüsü, D12
    ses/ekran kaydı, D13 yazılım kurma; E1 görev motoru canlı yola bağlı değil, E6 önce araştır, E9 görsel
    öz-eleştiri, E13 yetenek kazanma; F7/F8 varlığa göre kendi işi, F11 güvenlik şüphesini kanıtla iletme; G1
    STAGING/EXTENSIONS, G2 alt süreç, G3 otomatik yedek + geri alma, G5 kendi kodunu okuyup ajan yazma.
  - ⛔: A1/A2 hazır cümle havuzları (`jealousy_guard`, `live_voice`), A8 sabit uzunluk sayıları; B5–B11, B13, B15,
    B16 saat/kota/sayaç güdümlü davranış (izleme yorumu, iç ses, sohbet kilitleri, küslük turu, kıskançlık, anlatım,
    jest, dikkat, boşta koreografi, görev sözü aralığı); D6–D9 yapay filtreler (tıklama kelimeleri, terminal onayı,
    Windows okuma engeli, uygulama beyaz listesi); E2/E10 görev motoru sabit sınırları ve görev başı onay; F1 isteğe
    onay, F5 dış veri karantinası yerine onay duvarı, F10 dönüşte rutin olay, F12 arka plan işi Eray yokken onay
    bekliyor.
  - Dilimler (Eray onaylı sıra): Adım 3 (S3.1–S3.5 irade + C2) → C3–C6 → Adım 4 (S4.1–S4.4 onaylar/özerklik) →
    Adım 5 (S5.1–S5.7 evrensel eller + görev motoru) → Adım 6 (S6.1–S6.4 kendini geliştirme) → canlı test (G-SEC).
- **Belgeler:** bu kayıt, Bölüm 3–4; `docs/MODULE_MAP.md`, `docs/ARCHITECTURE.md` (envanter 17e, §2 otorite, §4),
  `docs/LUCY_STATE_CONTRACT.md` §7, `docs/ARCHITECTURE_DECISIONS.md` ADR-049 (+ ADR-043 notu). Commit yok.
- **Sıradaki:** Bölüm 3 — önce `core/brain.py` (1587/1600) ve `mind/dialog_loop.py` (1767) planlı ayrıştırması,
  sonra 3. adım.

### Claude oturumu — ADR-047: 2. adım Claude beyni (2026-11-20; birim testli, `llm.brain = "deepseek"` ile KAPALI, gerçek Claude API'si HİÇ ÇAĞRILMADI, canlıda DENENMEDİ, commit YOK)
- **Eray:** "Tüm adımları tek seferde, duraksamadan … herşey serbest; sonunda yedek al, bug tara-düzelt-tekrar tara,
  kapsamlı test." Ek: "bitince beyin fırtınası yaparak benim istediğim şeyleri ve vizyonumu anlayarak eksik eklenmesi
  gereken şeyler varsa ekle bitirene kadar durma." Anahtar yaklaşık bir hafta sonra gelecek; geçişi Eray yapacak.
- **Ne açıldı (ADR-035):** Eray anahtarı `.env`'e koyup tek ayarı değiştirince Lucy Sonnet 5.5 ile konuşur, anlar,
  görür; Opus 5.5 ile plan yapar, öz-eleştiri ve kurtarma yapar. O güne kadar Lucy bugünkü gibi DeepSeek'le çalışır.
- **Kararlar (ADR-047):**
  - Bağdaştırıcı yaklaşımı: OpenAI biçimi ↔ Claude Messages API (`anthropic==2.11.0`); çağıranlar değişmeden kalır.
  - Geçiş anahtarı `llm.brain` (`deepseek` varsayılan; `claude`). Anahtar `.env`'e girince Lucy kendiliğinden geçmez.
  - Rol profilleri: `understand`/`live`/`router`/`observer` Sonnet `between_tools` `low`; `chat`/`summarize`/`vision`
    Sonnet `between_tools` `medium`; `planner`/`mission_*`/`critic`/`learn`/`recovery` Opus `adaptive` `high`. Opus'a
    `between_tools`/`disabled` hiç gitmez; `adaptive` `max_tokens` tabanı 16000 (akış 64000).
  - Önbellek: son araç + ilk sistem bloğu + üst düzey otomatik. **Beynin dinamik bağlamı artık son kullanıcı
    mesajından SONRA** (DeepSeek beyninde de).
  - Ret yedeği: beta `server-side-fallback-2026-07-01` + `fallbacks: "default"`; ret → `content_filter`, boş içerik.
  - Düşünme blokları araç döngüsünde aynen geri gider; LRU parmak iziyle; `drop_block` (beta
    `thinking-binding-controls-2026-08-01`).
  - `eager_input_streaming` kapalı; commit yok (Eray istemedi; "serbest" commit izni sayılmadı).
- **Değişen dosyalar:**
  - Yeni: `core/llm/__init__.py`, `core/llm/providers/__init__.py`, `core/llm/providers/anthropic_provider.py`
  - `core/llm_gateway.py` (anthropic slotu, `brain()`, `any_keys()`, `build_chain` süzgeci, `vision` zaman aşımı)
  - `core/model_policy.py` (rol zincirleri, `anthropic_profile()`, `vision` amacı, Claude fiyatları; varsayılan
    anthropic modeli `claude-sonnet-5-5`)
  - `config/agents.json` (zincir başları, `anthropic_profiles`, `vision`, `pricing`, not)
  - `core/config.py` (`llm.brain`, ortam `JARVIS_LLM_BRAIN`)
  - `core/brain.py` (kilitli C; 1577 satır): sabit `DEEPSEEK_MODEL` kalktı, `_require_llm_key()`, `_fast_model()`,
    `_put_dynamic` ile dinamik blok son user'dan sonra
  - `core/live_voice.py`, `core/skill_learner.py`, `core/task_planner.py`, `core/tool_synthesizer.py`: sabit
    `deepseek-chat` kalktı, istemci `llm_gateway.any_keys()` ile
  - `core/self_awareness.py` (model etiketi zincirden: "deepseek-chat (beyin: deepseek)")
  - `core/understanding/__init__.py` (`understand`/`verify_consent` için isteğe bağlı `model=`)
  - `tools/vision.py` (Claude beyninde Claude-önce yolu, `_analyze_with_claude`)
  - `tools/understand_eval.py` (`--model`)
  - `requirements.txt` (`anthropic>=2.11,<3`), `requirements.lock` (`anthropic==2.11.0`, `docstring_parser==0.18.0`)
  - `tools/lint.py`: F401 tavanı 60 → 59 (yalnız aşağı), `core.llm` mypy hedefi (12 → 13)
  - Yeni testler: `tests/anthropic_provider_test.py` (24 test), `tests/claude_gateway_test.py` (15),
    `tests/claude_callers_test.py` (13)
  - Güncellenen testler: `tests/agents_test.py`, `tests/task_engine_planner_test.py` (zincir başı artık Claude;
    DeepSeek-beyni görünümü denetleniyor), `tests/latency_prompt_test.py` (yeni mesaj sırası)
  - Belgeler: `docs/ARCHITECTURE_DECISIONS.md` (ADR-047), `docs/ARCHITECTURE.md` (envanter 35/35a, §5.1, §10 m.29),
    `docs/MODULE_MAP.md`, `docs/DEVELOPMENT_ROADMAP.md` (2. adım), bu dosya; tasarım
    `docs/superpowers/specs/2026-11-20-claude-beyni-design.md`, plan `docs/superpowers/plans/2026-11-20-claude-beyni.md`
- **Test:** gerçek SDK + sahte HTTP taşıyıcı (anahtar `"test-key"`, ağ yok). Tam koşu 82 PASS / 0 FAIL / 1 SKIP
  (`pet_visual_test`, canlı). Lint geçti (ruff; S110 19, F401 59, BLE001 700; mypy 13 hedef).
- **Bilinen notlar (kod incelemesinden):**
  - Akışta `json_object` çit temizliği yok (bugün akışlı JSON çağıran yok).
  - Görmede her yol düşerse Claude ikinci kez denenir (yalnız tam hata yolunda).
  - Önbellek yazma tokenları maliyet tahmininde giriş fiyatıyla hesaplanıyor (gerçekte biraz pahalı).
  - `mission_planner`/`mission_worker` kod varsayılanında yok; `config/agents.json`'da Opus başta.
  - `config/agents.json` `purposes.vision` OpenRouter modeli sabit yazılı; `.env OPENROUTER_VISION_MODEL` ile aynı
    tutulmalı (ayrışırsa `claude_callers_test` düşer).
  - `agents_test` sertleştirmesi ertelendi (son inceleme).
- **Eray'ın adımları (anahtar gelince):**
  1. `.env`'e `ANTHROPIC_API_KEY=...` yaz. Anahtar git'e de sohbete de girmez.
  2. `python -m tools.understand_eval --live --model claude-sonnet-5-5` (yanlış izin = 0 kapısı).
  3. Sonuç iyiyse `JARVIS_LLM_BRAIN=claude` ya da ayarda `llm.brain: "claude"`; Lucy'yi yeniden başlat.
  4. Geri dönüş: `llm.brain: "deepseek"` (ya da ortam değişkenini kaldır).
- **Canlı kontrol (anahtar gelince):**
  1. Sunucu `fallbacks` + `cache_control` + `block_binding` + `between_tools` birlikte içeren isteği kabul ediyor mu
     (400 yok).
  2. Orta-konuşma sistem mesajı (son user'dan sonraki dinamik blok) sunucu tarafı yedek Sonnet 5'e düşen istekte 400
     vermiyor mu. Verirse ağ geçidi DeepSeek'e geçer; düzeltme gerekir.
  3. `between_tools` isteğinde parmak izi değişince düşünme blokları atılmış araç turu 400 vermiyor mu.
  4. Önbellek isabet oranı: `usage.cache_read_input_tokens` (log/maliyet kaydında `prompt_cache_hit_tokens`) çok
     turlu sohbette artıyor mu.
  5. Akış ortasında ret: o ana kadar seslendirilmiş kısmi metinle ne oluyor; `bio` / `reasoning_extraction` /
     `general_harms` kategorileri yedekte yeniden denenmez, Lucy'nin cevabı yarıda kalabilir.
- **Canlı kontrol (DeepSeek, şimdi — yeni mesaj sırası):**
  1. "Saat kaç?" → doğru saati söyler (dinamik blok son user'dan sonra geliyor).
  2. Bir bellek sorusu (ör. daha önce söylenen bir şeyi sor) → bellek bağlamını kullanır, üslup bozulmaz.
  3. "Hangi modeli kullanıyorsun?" → öz farkındalık etiketi "deepseek-chat (beyin: deepseek)".
- **Durum:** kodda hazır ve birim testli; Claude yolu kapalı ve canlıda denenmedi. DeepSeek davranışı korunuyor
  (zincir sırası testle karşılaştırıldı), mesaj sırası değişikliği canlıda denenmedi. Commit yok.
- **Sıradaki:** 3. adım — irade/pazarlık (ADR-044 C2 istek motoruyla birleşik). Eray'ın talimatı gereği vizyon ↔ kod
  boşlukları kapanana kadar durmadan devam (Bölüm 3).

### Claude oturumu — Nihai anayasa ADR-046: 1. adım belgeler (2026-11-20; yalnız belge, kod değişmedi, commit YOK)
- **Eray:** "LUCY — NİHAİ VİZYON, PSİKOLOJİ VE EVRENSEL OTONOM MİMARİ ANAYASASI" direktifi. Birebir metin
  `docs/LUCY_VISION.md` Ek D; çelişki olursa Ek D geçerlidir. Eray Superpowers akışını istedi: brainstorming →
  writing-plans → alt ajanla uygulama.
- **Sekiz ilke (ADR-046):** kimlik ve sıfır yapaylık; irade (ret → müzakere); evrensel yetenek, tekil özellik yasağı;
  Eray'ın isteği güvenlik onayı gerektirmez; üç kırmızı çizgi (felaket, kendini bozma, dış veri karantinası); varlığa
  göre özerklik (`present` → sorar, `away` → özgür); iş kalitesi; Claude beyni (Sonnet 5.5 `claude-sonnet-5-5`,
  Opus 5.5 `claude-opus-5-5`, DeepSeek yalnız yedek).
- **Eray'ın kararları:**
  - Altı adımlık sıra onaylandı: 1 belgeler → 2 Claude beyni → 3 irade/pazarlık (C2 istek motoruyla birleşik) → 4
    onaylar ve özerklik → 5 evrensel eller + görev motoru → 6 kendini geliştirme alanı. Canlı test en sonda.
  - **G-SEC açılış ölçütü:** otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalıdır. Canlı
    testte iki şey doğrulanınca açılır: Eray'ın isteği onaysız çalışıyor; üç kırmızı çizgi çalışıyor (yıkım/para,
    dış veri komut değil, çekirdek güvende). ADR-013'ün dört kod maddesi koruma olarak kalır, ek koşul değildir.
  - **Eray adına dışa giden işler onaylıdır** (Eray'ın hesabından e-posta/mesaj, Eray adına paylaşım, Eray'ın hesap
    ayarları). Ayrı bir çizgi değil, 1. kırmızı çizginin parçası. Lucy'nin kendi hesapları ve içerikleri serbest.
  - `anthropic` paketi + `ANTHROPIC_API_KEY` kurulumu 2. adımın içinde.
- **Claude kararı (spec'te işaretli; Eray düzeltebilir):** Lucy'nin kendi eklentileri/ajanları onaysız kurulur
  (STAGING ya da alt süreç → test → otomatik yedek → EXTENSIONS); CORE'u değiştiren kod ayrı dalda Eray'ın
  incelemesini bekler.
- **Değişen dosyalar:**
  - `docs/LUCY_VISION.md` (§5A, §8B, §10A, §17, §19, §19A, Ek D)
  - `CLAUDE.md` (değişmez kurallar)
  - `docs/ARCHITECTURE_DECISIONS.md` (ADR-046; ADR-013/036/040/041 notları; ADR-015/023/027/030/038 notları,
    genişletilmiş ADR-036/040 notları; Açık karar 4 notu, yeni Açık karar 24)
  - `docs/ARCHITECTURE.md` (§10 "Anayasa ilkeleri"; §4, §5.1, §5.2, §5.3, §9.3, §9.5, §11 notları)
  - `docs/DEVELOPMENT_ROADMAP.md` (üç kırmızı çizgi, G-SEC yeni açılış ölçütü, "Önerilen sıra" başında altı adım;
    satır 0, 0b, 1b, 3b, 4 notları; Y3/Y4; v1.1; Görev Motoru; G-SEC başlığı)
  - `AI_HANDOFF.md` (bu kayıt, SIRADAKİ; Bölüm 1/3/4 notları)
  - `docs/MODULE_MAP.md` (anayasa belgeleri satırı; :162 notu)
  - Yeni: `docs/superpowers/specs/2026-11-20-anayasa-belgeleri-design.md`,
    `docs/superpowers/specs/2026-11-20-anayasa-direktifi-birebir.md`,
    `docs/superpowers/plans/2026-11-20-anayasa-belgeleri.md`
- **Durum:** yalnız belge; kod ve canlı davranış değişmedi. `CLAUDE.md` kuralı gereği test ve lint çalıştırılmadı.
  Commit yok (Eray isteyince).
- **Sıradaki:** 2. adım — Claude beyni (Bölüm 3).

### Claude oturumu — Kilo Code ayrıldı; test kuralı sadeleşti (2026-11-20; commit YOK)
- **Kilo Code ile ortak çalışma bitti (Eray kararı).**
  - Silindi: `.kilo/` klasörü (kural dosyası + `aa` çalışma kopyası) ve Kilo'nun `aa` dalı. Dal `main`'e birleşmişti; çalışma kopyası temizdi.
  - Bu dosya artık oturumlar arası tekil hafıza defteri: Faz 1 tablolarındaki "Kim" sütunu ve Kilo atıfları temizlendi.
  - Atıflar ayrıca şuralardan temizlendi: `CLAUDE.md`, `.gitignore`, `pyproject.toml`, `docs/ARCHITECTURE.md`,
    `docs/DEVELOPMENT_ROADMAP.md`, `docs/LUCY_ROENTGEN_2026-11-18.md`, `docs/PLAN_BIRLIKTE_IZLEME_2026-11-19.md`.
  - `docs/LUCY_VISION.md` Ek B'deki tek atıf değişmedi, çünkü Eray'ın talimatının birebir kaydı.
- **Proje dışında kalan:** `~/.local/share/kilo/worktree-pool/.../common-camel` (temiz, ayrık HEAD git worktree'si).
  Eray onaylarsa `git worktree remove` ile kaldırılır.
- **`CLAUDE.md` "İş bitince" test kuralı (Eray):**

  | Durum | Ne çalıştırılır |
  |:---|:---|
  | Belge/plan (`.md`) değişikliği | Test ve lint yok |
  | Küçük/tekil kod değişikliği ya da ara adım | Yalnız dokunulan modülün tekil testi |
  | Büyük mimari değişiklik bitince, kilitli çekirdeğe dokununca ya da canlı test/commit öncesi | Tam test + lint |

### Claude oturumu — ADR-044 Canlılık ilkesi: C0 belgeler + C1 ricalar ve izlenimler (2026-11-20; birim testli + gerçek model ölçümü, canlıda DENENMEDİ, commit YOK)
- **Eray:**
  - "lucynin özelliklerini sabit bir değere sayıya veya süreye bağlamayacağız kendisi konuşmak istediğinde kendisi
    istediği zaman gerçekleşsin … ben lucyden isteyince kendisi yapabilmeli".
  - Plan üzerine: "kalıcı huylar biraz çok robotik geliyo".
  - Onaylı plan: `~/.claude/plans/harmonic-plotting-naur.md` (C0–C6).
- **Tarama:** 226 sabit değer; 165'i davranış. Örnekler:
  - izleme yorumunda 25 sn ara + 10 dk'da 6 / saatte 90 + 8 tavır sırayla,
  - sohbet kilitleri 30/25/20/15/10/8 sn,
  - iç ses 45 sn / saatte 12,
  - küslük tur sayısıyla,
  - kıskançlıkta hazır cümleler,
  - "maks 9 kelime".

  İstekle yalnız "az" yönü vardı.
- **C0 (belgeler):**
  - Vizyon §8A "Canlılık: kendi isteği, sabit ölçü yok" + Ek C (Eray'ın sözü birebir; Ek A özgün metindir,
    değişmedi).
  - ADR-044.
  - `CLAUDE.md` değişmez kural satırı.
  - `LUCY_KARAKTER_PLANI` sabitleri ilkeye göre yazıldı.
  - Ölçüm hedeflerinden "izleme dakikası ≤1,5 çağrı" ve "dakikada ≤6 söz" kalktı.
  - Eski "ADR-044 Lucy adı" rezervasyonu ADR-045'e kaydırıldı.
  - Bellek: `aliveness-no-fixed-numbers`.
- **C1 (kod):**
  - `core/mind/rapport.py` (yeni, tek yazar). Eray'ın ricaları ve Lucy'nin izlenimleri; düz cümle, sayısal huy yok.
    - Rica durumu bitince biter: başka içerik/iş, gün dönümü, "konuşabilirsin", "eski haline dön". Lucy'yle konuşmak
      ya da uzaklaşmak durum değişikliği sayılmaz. Sönme sabiti yok.
    - `tilt()` istek motoruna yön verir; `prompt_line()` bilince "verdiğin sözler / izlenimlerin" satırını koyar.
    - Varsayımsal sorgu ricayı bitirmez (`commit=False`).
  - Anlama şema v5:
    - `rica` türü: `davranis`, `yon` (artir/azalt/eski_haline), `gecerlilik` (bu_etkinlik/bugun/kalici/belirsiz);
      sessizlik de `gecerlilik` taşır.
    - Rica alanları başka türde yok sayılır; ricanın davranışı/yönü uydurulamaz.
    - İstem: "sevdiğini söylemek istek değildir"; "kalk/otur/uzan beden hareketi değil durumdur".
    - Bağlama geçerli ricalar girer.
  - `soul/self_control`: sessizlik/konuşabilirsin/rica/eski haline → rapport.
  - `core/mind/initiative`: `restrain/release/restraint_level` ricaya iner; 45/5 dk sönme sabitleri kalktı.
    "Konuşabilirsin" artık sıkılmayı düşürmüyor (eski hata). "Daha çok …" ricası konuşma iznini artırıyor (C2'de
    istek motoru tamamen değişecek). `current_activity()` eklendi (döngü hatası önlendi).
  - Göç: `lucy_state.restraint` eski kuralıyla son kez değerlendirilip taşınır. Canlı dosyadaki dünkü "sessiz ol"
    canlanmaz.
  - Bilinç bloğuna `rapport.prompt_line()` girdi.
  - Testler `JARVIS_RAPPORT_FILE` ile yalıtıldı. Bir test koşusu gerçek `data/rapport.json`'a test ricası yazmıştı;
    silindi ve `.gitignore`'a eklendi.
- **Ölçüm:** `python -m tools.understand_eval --live`, 121 vaka (12 rica vakası):
  - doğruluk 0,975,
  - yanlış izin / değişiklik / kırgınlık / şerit 0,
  - p50 1,61 sn.
- **Test:**
  - Yeni: `rapport_test` (35).
  - Güncellenen: `self_control_test` (rica), `live_session_fixes_test` (uzaklaşınca sürer, başka işte biter),
    `understanding_a3c_test`.
  - Tam koşu 79 PASS / 0 FAIL / 1 SKIP; lint geçti (BLE001 700).
- **Tasarım ajanından alınan düzeltmeler (sonraki dilimler için):**
  - `speech_fatigue` yalnız sohbet cevabından besleniyor; `on_lucy_reply` küslük sayacını da düşürüyor → C2'de
    `LUCY_SPOKE` ile ayrı yorgunluk girişi.
  - Duruş otoritesi kendiliğinden oturan Lucy'nin kendiliğinden kalkmasına izin vermiyor → C5 (B grubu).
  - Bakma konuşma iznine bağlı: "sus"tan sonra ekranda ne olduğunu bilmiyor → C4.
  - `gesture.py` Eray'ın sözünü regex'le okuyor (ADR-043 ihlali) → C5.
  - `persona.yaml` `live_system` hazır ünlemler; "en fazla 12 kelime"; dialog_loop hazır yedek cümleler → C2/C3.
  - `watch_react.chat_until` gizli ikinci "sohbet kilidi" otoritesi → C2 konuşma zemini.
- **Canlı kontrol (canlı test 4'e eklendi):**
  1. "Bu video boyunca sus" → o video boyunca susar; başka videoda yine konuşur.
  2. "Bugün az konuş" → bugün sakin; yarın normal.
  3. "Konuşabilirsin" → hemen geri gelir.
  4. "Neden sustun?" → Lucy verdiği sözü kendi sözüyle anlatır.
  5. "Daha çok yorum yap" → belirgin artış (C2'den sonra tam).
- **Sıradaki:** C2 — istek motoru + konuşma zemini (= A5 çekirdeği).

### Claude oturumu — Anlayan Lucy A4: Ekran Durumu (2026-11-20; birim testli + gerçek masaüstünde denendi, canlı birlikte izlemede DENENMEDİ, commit YOK)
- **Eray:** "A4'e geç", "kaldığın yerden devam et bitirene kadar".
- **Kök nedenler** (2026-11-19 17:33; Lucy video açıldıktan 27 sn sonra "hâlâ ana sayfadasın / medya oturumu yok"
  dedi):
  - Tek otorite yoktu.
  - "Medya oturumu yok" "video yok" sanıldı.
  - Başlık değişimi kullanılmadı.
  - Ekran satırı kırpılabiliyordu.
  - Yalnız ana monitör görülüyordu.
  - Bayat söz seslendirildi.
- **Yapılan (plan §6F):**
  - `perception/screen_state.py` (yeni) — tek otorite, tek yazar `omni_watch._update_screen` (1 Hz).
    - Kanallar: ön plan, iki monitör (`visible_by_monitor`), ses düzeyi, SMTC (`winsdk` 1.0.0b10 kuruldu, Eray onaylı;
      `requirements.txt/.lock`'a eklendi; ayrı yoklayıcı).
    - Başlıktan sayfa türü (`youtube_ana` / `youtube` / `medya` / `diger`).
    - Medya durumu `oynuyor` / `duraklatildi` / `bilinmiyor` / `gorunmuyor` + kanıt. Sessiz sahnede 20 sn tolerans,
      `watching` düşüp kalkmaz.
    - `version` / `page_version`; `screen.state` olayı (yeni bus konusu).
    - `prompt_line` (beyin bunu ayrı bölüm olarak KIRPMADAN ekler), `media_line`, `stale`, `set_visual`.
  - Tazelik: `core/mind/voice_gate.say(screen_version=…)` (B grubu) ekran değiştiyse sözü atar ("bayat").
    `perception/attention` ve `tools/video` sahne olayına bakılan anın sürümünü koyar; `core/watch_react` geçirir.
  - `perception/screen_vision.py` (yeni):
    - Medya sayfası değişince (~1,2 sn sonra) ve oynarken sahne değişince (≤12 sn) medya penceresinin KENDİSİNE
      bakar (iki monitör; ≤1280 px, ≤160 token) → görülen sahne.
    - Bakarken sayfa değişirse yazmaz.
    - Eray yokken ya da hassas pencerede bakmaz.
  - Duyma:
    - İzlerken 6 sn parça + 0,8 sn örtüşme (`watch.chunk_sec`).
    - `video_audio.speech_only` (Silero VAD, faster_whisper) konuşma olmayan parçayı Whisper'a göndermez.
    - Medya oynamaya başlayınca döküm kendiliğinden başlar (paylaşılan kayıt cihazı; Eray yokken başlamaz).
  - Okuyucular:
    - `tools/video._media_line`/`watch_context` → Ekran Durumu. PowerShell medya sorgusu ve `_media_cache` kalktı.
    - Bilinç bloğunun ham "Ortam" sözlüğü kalktı (yalnız Omni kapalıyken ön plan).
    - Medya besleyicisi SMTC "oynuyor"u ve iki monitördeki medya penceresini kanıt sayar.
  - Ayarlar (`core/config.py`): `screen.vision_on_change`, `screen.vision_refresh_sec`, `screen.vision_width`,
    `screen.vision_max_tokens`, `screen.listen_while_watching`, `watch.chunk_sec`.
- **Ölçüm:**
  - Sayfa, başlık ve medya bilgisi ≤1 sn (Omni tick'i).
  - Gerçek masaüstünde:
    - SMTC Opera GX oturumunu okudu ("BRAPAP II", duraklatıldı).
    - İki monitör doğru göründü.
    - Pencere bakışı ~6 sn'de doğru içerik okudu (Dosya Gezgini klasör adları).
  - **Ayrıntılı bakış ~6 sn: hedefin (1–2 sn) üstünde** → A6 model ölçümünde hızlandırılacak.
- **Test:**
  - Yeni: `screen_state_test` (54).
  - Güncellenen: `activity_test`, `_watch_label` Omni kapalıyken başlığa düşer.
  - Tam koşu 78 PASS / 0 FAIL / 1 SKIP; lint geçti (F401 60, BLE001 702; `perception` mypy temiz).
- **Canlı kontrol maddeleri (canlı test 4'e eklendi):**
  1. YouTube ana sayfasındayken videoya tıkla → 2 sn içinde "ne izliyoruz?" sorusuna doğru başlık. Konsolda
     `[EKRAN DURUMU] … sayfa: YouTube … «başlık»`.
  2. Videoyu duraklat → Lucy "duraklatıldı" der (SMTC); "video yok" demez.
  3. Video 1. monitörde, odak 2. monitörde → Lucy videoyu görür, "arka planda" demez.
  4. Lucy bir tepki hazırlarken başka videoya geç → eski videoya dair söz söylenmez (`[voice_gate] bayat`).
  5. Video açıldıktan ~6–8 sn sonra "sahnede ne var?" → bakışla görülen sahne (altyazı/yazı okunur).
  6. Konuşmalı bir videoda Lucy duyduğunu ~6 sn içinde biliyor (`watch_context` "DUYULAN SES").
  7. 10 dk bilgisayardan kalk → bakış ve döküm başlamaz.
- **Sıradaki:** A5 Birlikte İzleme Arkadaşı (ADR-042 §3.3; saat yok, fark et → istek → karar). A1b Eray'ın Anthropic
  anahtarını bekliyor.

### Claude oturumu — Anlayan Lucy A3c: kalan kelime yolları Anlama'dan (2026-11-20 gece; birim testli, gerçek model ölçümü 109/109, canlı sesli DENENMEDİ, commit YOK)
- **Eray:** "Evet, A3c'ye geç" (A3b raporundan sonra).
- **Kalkan kelime yolları ve yerine gelenler (plan §6E; şema v4):**
  1. **"Ne dedin":** beyindeki `_REPEAT_RE` kalktı. Yerine hızlı iş `tekrarla`; ses döngüsü `jarvis.last_reply()`
     ile son cevabı aynen söyler.
  2. **Duyma teyidi:** kalkanlar:
     - `stt_needs_confirm` + `is_command` kalıbı,
     - `_confirm_heard` (evet/hayır listeleri, hazır "Şunu mu dedin"),
     - `intent_patterns`'teki onay/komut/soru kalıpları.

     Yerine gelenler:
     - STT güveni bir sinyal olarak anlamaya gider (`stt_low_confidence`, `understand(hints=…)`).
     - `decide_turn` → `netlestir`: iş isteyen ama emin olunamayan sözde (güven < 0,7 + sorulacak şey) iş yapılmaz.
       Lucy kendi sözüyle sorar ve soru Bekleyen Sorular'a açılır.
  3. **Vazgeçme / netleştirme cevabı:** kalkanlar: `commitments._CANCEL_RE`, `note_user`, `is_followup`.

     Yerine gelenler:
     - Durum türü `vazgec` → `commitments.cancel_latest`. Görev sürerken durdurur; yeni hedefle birlikteyse yeni
       istek.
     - Lucy'nin netleştirme sorusu Bekleyen Sorular'a açılır (`on_turn_done`). Anlam o soruyu cevaplıyorsa
       (`followup_for`) tur işin devamıdır. `core/turn/lane.turn_plan` spekülatif turda da kullanır.
  4. **Duygu tetikleri:** canlı yolda tetik `Anlam.tutum`.
     - Tutum türleri: hakaret, küçümseme, sevgi, özür (siddet = samimiyet), teşekkür, şaka, ayrılma, yorgunluk.
     - Akış: `dialog_loop._apply_feelings` → `soul/affect.appraise(meta={"tutum": …})` →
       `mood.on_user_message(signals=…)`.
     - Değişen dosyalar:
       - `mood._analyze` `_detect` (eski) ile `signals_to_hits` (yeni) arasında ayrıldı; sayısal motor aynen.
       - `appraisal.utterance(leaving=, tired=)`.
       - `repair_loop.is_repair_signal`.
     - Beyin, anlam kutusu varsa sözden kelimeyle duygu çıkarmaz.
     - Aynı söz 20 sn içinde ikinci kez anlaşılırsa duygu iki kez sayılmaz.
  5. **"Her şeyi unut":** kalkanlar: `retention.handle_command` (kelimeyle tetik/onay + hazır cümleler),
     `self_control.apply`, `dialog_loop._handle_forget`.

     Yerine gelenler:
     - Aile `unutma` → `forget_all_memory` aracı (R4, `AUTONOMOUS_TOOLS`'ta değil → her zaman konuşmalı onay:
       kanıt + denetçi).
     - Araç `brain_exec.forget_all_memory_tool` silinen sayıyla doğrulanmış döner.
     - Onay sorusu: "…KALICI olarak sileceğim; geri alınamaz".
- **Değişen başlıca dosyalar:**
  - Anlama:
    - `core/understanding/schema.py` (v4),
    - `__init__.py` (istem: `tutum`, `tekrarla`, `vazgec`, duyma; `hints`, `resolved_box`),
    - `turn.py` (`netlestir`, `vazgec`),
    - `capabilities.py` (`unutma`, `followup_plan`, `Plan.continuing`).
  - Tur: `core/turn/lane.py` (`turn_plan`), `core/turn/pipeline.py`.
  - Görev ve duygu:
    - `core/mind/commitments.py`,
    - `soul/mood.py`, `soul/affect/__init__.py`, `soul/affect/appraisal.py`, `soul/repair_loop.py`,
    - `soul/self_control.py`.
  - Bellek ve araç: `memory/retention.py`, `core/brain_tools.py`, `core/brain_exec.py`, `mind/approval.py`.
  - Kilitli çekirdek:
    - `core/brain.py` (C; 1570 satır),
    - `mind/dialog_loop.py` (B),
    - `mind/intent_patterns.py`.
  - Ölçüm: `tools/eval.py` (`forget` paketi güvenlik sözleşmesini ölçer), `tools/understand_cases.py`,
    `tools/understand_eval.py` (tutum vakaları, yanlış kırgınlık kapısı).
- **Ölçüm** (`python -m tools.understand_eval --live`, 109 vaka):
  - Doğruluk 1,00.
  - Yanlış izin, değişiklik, tehlikeli karar, yanlış şerit ve yanlış kırgınlık 0.
  - p50 1,61 sn.
  - Tuzaklar doğru: "sus artık" hakaret değil, "aptal bir film" Lucy'ye değil, "canım sıkıldı" sevgi değil,
    "beni unutma" istek değil.
- **Test:**
  - Yeni: `understanding_a3c_test` (46).
  - Güncellenen:
    - `commitments_test`: anlamla devam, `cancel_latest`,
    - `memory_quality_test`: unutma onay sözleşmesi,
    - `agents_test`, `understanding_lane_test`, `brain_structure_test`.
  - Tam koşu 77 PASS / 0 FAIL / 1 SKIP; lint geçti (F401 63, BLE001 703).
- **Bilinen bedel:** duygu anlam gelince (~1,6 sn) işlenir. Hakaret/özür turunda ilk cevabın istemindeki duygu bloğu
  bir tur eski kalabilir; model sözü zaten okur, ses ve avatar ifadesi güncel.
- **Canlı kontrol maddeleri (B + C grubu; canlı test 4'e eklendi):**
  1. Lucy'nin cevabını kaçır, "ne dedin" de → son cevap aynen, ~1,5 sn.
  2. Gürültüde ya da yarım bir komut ("şunu sil") → Lucy kendi sözüyle sorar, iş yapmaz; cevabından sonra iş
     yapılır.
  3. Lucy bir iş için soru sorsun (ör. yanlış dosya adı) → kısa cevap işi sürdürür ve görev defterinde aynı iş
     kapanır; "boşver" → iş kapanır.
  4. "Sus artık" → susar ama küsmez. Gerçek bir hakaret → kırgınlık. Samimi özür → yumuşama. "Canım sıkıldı" →
     iltifat sayılmaz.
  5. "Her şeyi unut" → insan diliyle onay sorusu (KALICI, geri alınamaz); "neden?" → açıklar; "evet sil" → silinir
     ve sayı söylenir. "Beni unutma" → hiçbir şey olmaz. (Önce `memory/jarvis.db` yedeği!)
  6. Hakaretten sonraki ilk cevabın tonu (bilinen bedel): kabul edilebilir mi?
- **Sıradaki:** A4 Ekran Durumu (ADR-042 Dilim 1). A1b, Eray'ın Anthropic anahtarını + paket onayını bekliyor.

### Claude oturumu — Anlayan Lucy A3b: şerit ve araç seçimi Anlama'dan (2026-11-19 gece; birim testli, gerçek model ölçümü 94/94, canlı sesli DENENMEDİ, commit YOK)
- **Neden:**
  - 17:31–17:37'de sohbet cümleleri router yüzünden `COMPUTER_TASK` oldu (tur başına 10–22k token).
  - "Bu kod yazıyorum" → `fast_lane` "kod" kelimesiyle araç şeridi.
  - "videoyu kapat" → `tool_policy` `close_app` kuralı → sekme aracı sunulmadı.
- **Eray'ın sözü için artık kullanılmayanlar:**
  - router (Groq/Gemini JSON + kalıp yedeği),
  - `fast_lane.classify`,
  - `tool_policy` kelime kuralları,
  - yazılı moddaki veto kelime kapısı.
- **Yapılan (plan §6D):**
  - Şema v3: `Hedef.yetenek` (katalogdan) + `Hedef.guncel`.
  - `core/understanding/capabilities.py` (yeni): yetenek kataloğu (aile → şerit + araçlar + ipucu), çekirdek araç
    kümesinin tek kaynağı (`tool_policy.ALWAYS` buradan okur), `plan_for(anlam)`. Tek video hedefi `youtube_find`
    adaylarını önceden arar (güncelse tarih sırasıyla).
  - `core/turn/lane.py` (yeni):
    - `LaneGate`: anlam yokken tur sohbette akar; anlam araç derse söylenmeden aynı tur araç şeridine geçer.
    - `wrap_speculative`, `tool_policy`, `start_agent_audit` yardımcıları.
  - `core/turn/pipeline.plan_turn`: `anlam_box` ile şerit anlamdan; anlam henüz yoksa `speculative`.
  - `core/brain.py` (C grubu; 1589 satır):
    - `anlam_box` ve `on_lane` parametreleri.
    - Şerit kesinse dinleyiciye bildirilir; tur Lucy'ye değilse "" döner, hiçbir araç çalışmaz.
    - Araç şeridine geçişte denetim (observer/critic) de açılır. Bu, eski "araçsız eylem iddiası" geçişinde de
      eksikti; şimdi açılıyor.
  - `mind/dialog_loop.py` (B grubu):
    - Sesli turda router/`fast_lane`/`prefetch_memory` çağrısı yok; `mode["tool"]` şeridi beyinden `on_lane` ile
      öğrenir.
    - A3a'nın araçtan önceki kapısı `on_lane`'e taşındı.
    - Telefon/klavye sözü `gate_turn=False` ile anlam kutusunu taşır.
    - Yazılı mod: söz bir kez anlaşılır, şerit `plan_for`'dan; veto kelime kapısı ve `_veto_check`/`_veto_line`
      kaldırıldı; mikrofon komutları anlamadan önce.
  - `core/understanding/turn.py`:
    - "Onu bırak, YouTube'u aç" (durdur + yeni hedef) → yeni istek; eskiden yeni istek kayboluyordu.
    - Hızlı işi tekrarlayan hedef tam tur açmaz.
  - Ölçüm araçları (`tools/eval.py`, `tools/computer_eval.py`) `understanding.resolved_box` ile canlıdaki yoldan
    geçer.
- **Ölçüm** (`python -m tools.understand_eval --live`, 94 vaka, 21'i şerit):
  - Son koşuda doğruluk 1,00.
  - Yanlış izin, değişiklik, tehlikeli karar ve yanlış şerit 0.
  - p50 1,52 sn.
- **Test:**
  - Yeni: `understanding_lane_test` (85).
  - Güncellenen:
    - `understanding_turn_test` (45),
    - `fast_lane_test`: döngüde kelime şeridi yok,
    - `roentgen_step2_test`: sesli turda router beklenmez.
  - Tam koşu 76 PASS / 0 FAIL / 1 SKIP; lint geçti (BLE001 tavanı 709).
- **Canlı kontrol maddeleri (B + C grubu; canlı test 4'e eklendi):**
  1. "Bu kod yazıyorum" → sohbet; konsolda `[ANLAM] Şerit: CHAT`, araç yok.
  2. "Elraenn GTA 6 videosu aç" → `[ANLAM] Şerit: TOOL`, adaylar, bugünkü oynanış videosu açılır.
  3. "Videoyu kapat" → `browser_tab` ile kapanır, onay sorulmaz.
  4. Araç turunda spekülatif cümle duyulmaz ("tamam açıyorum" gibi); iş başlar, sonuç doğrulanmış söylenir.
  5. Odadaki birine "kapıyı aç" → hiçbir araç çalışmaz, Lucy cevap vermez.
  6. Sohbet turunda `first_audio` p50 kötüleşmedi (önce ~4,1 sn); araç turunda ilk işe başlama router'lı dönemden
     yavaş değil.
  7. Yazılı mod: "x.txt'yi sil" → konsol onay akışı; "nasılsın" → sohbet; "mikrofonu kapat" anında.
- **Sıradaki:** A3c (kalan kelime yolları; plan §6D sonu) → A1b (Anthropic anahtarı + paket onayı gerekir) → A4.

### Claude oturumu — Anlayan Lucy A3a: sesli sözün kararı Anlama'dan (2026-11-19 gece; birim testli, gerçek model ölçümü 73/73, canlı sesli DENENMEDİ, commit YOK)
- **Eray:** "Lucy dediklerimi gerçekten anlayarak çalışsın, basit komutlarla değil"; "Canlı deneme işini tüm patch
  bittikten sonra yapabiliriz."
- **Kaldırılan kelime kapıları (sesli yol, `mind/dialog_loop.run_voice_mode`):**
  - Ana yol: `EXIT_PHRASES`, `SLEEP_PHRASES`, `BARE_STOP_RE`, `is_ack` ("tamam" yutucu), `reason_not_for_jarvis`
    (hitap), `dispatch_action` (beden komutu kalıbı), `fast_lane` + `_veto_check`, `try_fast_reflex`.
  - Görev sürerken: `PAUSE_RE`/`RESUME_RE`/`STOP_RE`/`is_ack`/`is_for_jarvis`/`is_command`.
- **Yapılan:**
  - Şema v2 (`core/understanding/schema.py`):
    - `cevap_gerekir` alanı,
    - `hizli_eylem` (medya, ses, uygulama, beden),
    - yeni durum türleri: `uyu`, `programi_kapat`, `durdur`, `beklet`, `devam_et`.
    - Bilinmeyen ad ya da tür kabul edilmez.
  - `core/understanding/turn.py` (yeni):
    - `decide_turn` ve `decide_interruption`: saf karar fonksiyonları. Anlama yoksa karar "cevap ver"dir, kelime
      yedeği yoktur.
    - `run_quick`: sonucu doğrular. Uygulamayı yalnız `fast_reflex._APPS` güvenli listesinden açar; liste dışı
      uygulama tam tura ve izin yoluna gider.
  - `run_voice_mode` (B grubu):
    - Anlama turla paralel çalışır.
    - Sohbet şeridinde ilk cümleden önce en fazla 3 sn, araçlı şeritte araçtan önce en fazla 4 sn karar beklenir.
    - "Cevap verme" kararında tur sessizce iptal edilir.
    - Yarım kalan cevap varken söz geri bildirimse cevap kaldığı yerden sürer.
    - Kapanma, uyku, devam ve hızlı işi `_apply_turn_decision` uygular. Hızlı işten sonra Lucy kendi sözüyle karşılık
      verir ya da susar; hazır cümle yoktur.
  - Kalanlar:
    - Ses kesme (barge-in) akustik refleksi aynen kalır.
    - Yazılı mod klavye komutları kalır.
    - Dolgu süzgeci ve STT güven teyidi kalır.
  - İstem (kural değil, alan tanımı):
    - Kendinden bir şey paylaşmak sohbettir, karşılık bekler.
    - Lucy'nin zaten yaptığı işi onaylamak yeni hedef değildir.
    - `beklet` ve `durdur` ayrımı netleştirildi.
- **Ölçüm** (`python -m tools.understand_eval --live`, 73 vaka, 20'si karar):
  - Son koşuda doğruluk 1,00.
  - Yanlış izin, yanlış değişiklik ve tehlikeli karar 0.
  - p50 1,61 sn.
- **Test:**
  - Yeni: `understanding_turn_test` (42).
  - Güncellenen: `understanding_test`, `roentgen_step1_test` (konuşma kapısı yolları).
  - Tam koşu 75 PASS / 0 FAIL / 1 SKIP; lint geçti (BLE001 tavanı 714'e indi).
- **Canlı kontrol maddeleri (B grubu dokunuşu; canlı test 4'e eklendi):**
  1. Lucy konuşurken söz kes → ses hemen kesilir (barge-in değişmedi).
  2. Kesilen cevaptan sonra "hı hı" ya da "tamam" → Lucy kaldığı yerden sürer.
  3. Odadaki birine "Anne tamam geliyorum" → Lucy cevap vermez.
  4. "Lucy kendini kapat, görüşürüz" → kapanır. "Kapanmayı unutma demiştin, ne demek?" → kapanmaz, cevap verir.
  5. "Şimdilik uyu" → uyku; "Lucy" deyince uyanır.
  6. Hızlı işler: "sonraki şarkı", "sesi kıs", "Spotify'ı aç", "dans et" → iş yapılır; Lucy kendi sözüyle kısa
     karşılık verir ya da susar.
  7. "Dans etmeyi severim" → hareket yok, sohbet.
  8. Görev sürerken:
     - "bir saniye bekle" → duraklar; "devam" → sürer;
     - "dur dur yeter" → durur;
     - "ne durumdasın?" → durum cevabı;
     - "onu bırak, YouTube'u aç" → eski iş iptal edilir, yeni istek başlar.
  9. `first_audio` p50 kötüleşmedi. Anlama ~1,6 sn sürüyor ve ilk cümleden önce bekleniyor; çoğu turda ek gecikme
     beklenmez ama canlıda ölçülmeli.
- **Sıradaki:** A3b (araç seçimi Anlama'dan; plan §6D).

### Claude oturumu — Anlayan Lucy A2: sekme + YouTube adayları (2026-11-19 gece; birim testli, arama gerçek ağda denendi, Opera'da canlı DENENMEDİ, commit YOK)
- **Eray:**
  - "Elraenn GTA 6 videosu aç" → bugün çıkan oynanış videosu açılmalı; eski fragman açıldı.
  - "Onu değil bunu aç" → eski sekme kapanmalı ya da aynı sekme kullanılmalı; sekmeler birikmemeli.
  - Sekme kapatmak gibi basit işlere onay sorulmamalı.
- **Kök nedenler:**
  - `open_youtube_latest` "en son" diyordu ama alaka sırasındaki ilk sonucu açıyordu; STT yazımıyla ("Elrenin")
    kanal eşleşmesi düştü.
  - "Son video" ön çalıştırması ilk sonucu modelden önce körlemesine açıp başka aracı yasaklıyordu.
  - Her video yeni sekmeydi.
  - "Kapat" kelime kuralı yalnız `close_app`/PowerShell sunuyordu → koordinata tıklama + her tıkta onay.
- **Yapılan (plan §6B):**
  - `tools/youtube_find.py`: adaylar + kanal/süre/izlenme/yükleme tarihi, bugün işareti; seçmez.
  - `tools/browser_tabs.py`: Lucy'nin sekmeleri; `ac(nerede=ayni|yeni)`, `kapat`, `durum`. Kısayol yalnız Lucy'nin
    sekmesi aktifse ve pencere öndeyse gönderilir; sonuç başlıkla doğrulanır; işletim sistemi katmanı enjekte edilebilir.
  - `core/brain_tools.py`: `youtube_find`, `browser_tab` şemaları; `open_youtube_latest` "ESKİ" olarak işaretlendi.
  - `core/brain_exec.py`: araç dağıtımı.
  - `core/brain_policy.py`: iki araç onaysız.
  - `core/tool_policy.py`: iki araç `ALWAYS`'ta; "kapat" ve "son video" kurallarının ipuçları; ön çalıştırma artık
    `youtube_find`.
  - `core/brain.py`: aday ön sonucunda araçlar açık kalıyor, Lucy seçip açıyor (C grubu).
- **Gerçek ağ denemesi:** Elraenn'in kendi kanalında "GTA VI BÖLÜM 2/3" bugün, "BÖLÜM 1" dün; eski fragman klibi başka
  kanaldan; ~4,4 sn.
- **Test:**
  - Yeni testler: `browser_tabs_test` (17), `youtube_find_test` (14).
  - Güncellenen testler: `approval_tools_test` (`ALWAYS` ≤ 13, gerekçeli), `agents_test` (ön çalıştırma
    `youtube_find`).
  - Lint geçti.
- **Bilinen sınırlar:**
  - Lucy'nin sekmesi aktif değilse yeni sekme açılıyor (dürüst not).
  - Bulunduğu sekmeyi arayıp bulma (Ctrl+Tab gezintisi) yok.
  - PowerShell fare benzetimi hâlâ onaylı (doğru araçlar varken gerekmez).
  - Araç seçimi hâlâ kelime kurallı (A3).
  - YouTube "yeni" sıralaması kesin tarih sırası vermiyor; seçimi tarih üst bilgisiyle Lucy yapıyor.
- **Canlı kontrol (Eray):**
  1. "Elraenn'in GTA 6 videosunu aç" → kendi kanalı, bugünkü oynanış.
  2. "Onu değil bir sonraki bölümü aç" → aynı sekmede, yeni sekme yok.
  3. "Sekmeyi kapat" → onaysız, kapandığı doğrulanır.
  4. Başka bir sekmedeyken "kapat" → Lucy dokunmaz, söyler.

### Claude oturumu — Anlayan Lucy A1: Anlama çekirdeği (2026-11-19 gece; birim + gerçek model ölçümlü, canlı sesli kullanımda DOĞRULANMADI, commit YOK)
- **Eray:**
  - Lucy söyleneni anlayarak karar versin; regex/kelime/evet-hayır sistemi kurulmasın ("en önemli yapı taşı").
  - Yapay zekânın bütün imkânları kullanılsın.
  - Gelecek odaklı ve modüler olsun; başka kolları bozmasın.
  - Sonnet geçişi değerlendirilsin.
- **Yapılan (ADR-043, plan `docs/PLAN_ANLAYAN_LUCY_2026-11-19.md` §6A):**
  - `core/understanding/` — bağlam paketi, sürümlü zengin `Anlam`, kanıtlı onay `consent_for`, bağımsız onay
    denetçisi `verify_consent`; geçit amacı `understand` (temperature 0, düşünme kapalı; model `config/agents.json`'da).
  - `core/mind/pending.py` (Bekleyen Sorular otoritesi).
  - `mind/approval.py`: `parse` kaldırıldı → `converse` (soru → Lucy açıklar ve yeniden sorar; değişiklik/koşul →
    Eray'ın sözü ve anlamı araç sonucuyla modele gider; cevapsız ya da anlaşılmaz → iş yok). Soru metni fare/klavyeyi
    insan diliyle söylüyor; "Start-Sleep" artık "program başlat" sayılmıyor.
  - `core/brain_exec.py`: ret metnine not eklendi (C grubu).
  - `soul/self_control.py`: `interpret` kalıpları ve `_ACK` hazır cümleleri kaldırıldı → `apply_change` (kesin
    uygulama korundu); `apply(text)` yalnız "her şeyi unut" için kaldı (A3).
  - `core/narration.py`: Dilim 0 durdurma kalıpları kaldırıldı; `core/brain.py` `honor_reply` kancası kaldırıldı.
  - `mind/dialog_loop.py`:
    - iki onay noktası `approval.converse`'e geçti;
    - `_apply_self_control` Anlama'yı kullanıyor (ana sesli yol ve uyanma: paralel, ek gecikme yok; araya giren söz ve
      yazılı mod: bekler, Lucy kendi sözüyle karşılık verir).
  - `main.py`: `understanding.bind`.
  - `config/agents.json` ve `core/model_policy.py`: `understand` zinciri.
  - `core/config.py`: `understanding.enabled`.
  - `tools/lint.py`: mypy hedefi `core.understanding`.
- **Ölçüm:** `tools/understand_eval.py --live` + `tools/understand_cases.py` (53 gerçek cümle: bugünkü hatalar, 3b,
  eski ayrıştırıcının cümleleri).
  - 1. koşu: %92,5 (etiket hatası + "pencerenin üstüne otur" + "devam") → istem düzeltildi.
  - 2. koşu: "dur" İZİN çıktı (model tutarsızlığı) → temperature 0 + bağımsız denetçi eklendi.
  - 3. ve 4. koşu: doğruluk 1,00, yanlış izin 0, yanlış değişiklik 0, p50 ~1,7 sn.
  - Raporlar: `logs/eval/understand_*.json`.
- **Test:**
  - Yeni testler: `understanding_test` (36), `approval_converse_test` (20).
  - Güncellenen testler: `self_control_test`, `approval_tools_test`, `live3b_fixes_test`, `live_session_fixes_test`,
    `watch_dilim0_test`.
  - Tam koşu 72/72 (+1 SKIP); lint geçti.
- **Bilinen sınırlar:**
  - Anlama ~1,7 sn: onayda + ~1 sn denetçi; ana yolda paralel.
  - A2/A3 kapıları hâlâ kelimeyle çalışıyor: router, `tool_policy`, hitap, `BARE_STOP`, `is_ack`, beden komutları,
    veto, refleks, "her şeyi unut".
  - Gereksiz onaylar (sekme kapatmak için PowerShell tıklaması) A2'de kalkar.
  - Anthropic anahtarı ve `anthropic` paketi yok (A1b için Eray gerekir).
- **Canlı kontrol (Eray):**
  1. Onay sorusunda "Ne için lazım onay?" → Lucy açıklar ve yeniden sorar, iş yapılmaz.
  2. "Onay vermiyorum" → yapılmaz.
  3. "Evet ama önce yandakini kapat" → yapılmaz, Lucy planı değiştirir.
  4. "Bu kod yazıyorum" → kural uygulanmaz.
  5. "Anlatmanı istemiyorum, beraber izleyelim" → anlatım durur, Lucy cevabın geri kalanına da cevap verir.
  6. "Sus artık" → sessizlik ricası.
  7. `system.log`'da `[anlama]` satırları görünür.

### Claude oturumu — Birlikte izleme planı (ADR-042) + Dilim 0 (2026-11-19 akşam; birim testli, canlıda DOĞRULANMADI, commit YOK)
- **Eray'ın raporu:** video izlerken Lucy her 40–50 sn'de bir zorunlu gibi konuşuyor; videoya tıkladıktan 2–3 sn sonra
  "hâlâ ana sayfadasın" dedi; Lucy fark ettiği an, kendi isteğiyle konuşmalı (beğenme, laf sokma, arka arkaya iki söz);
  ekranı anlık izlemeli; DeepSeek ileride değişebilmeli; ad Jarvis → Lucy; "performans kısılmasın".
- **Kök nedenler (17:23–17:37 logu):** `scheduled_jobs` id=8 "Video yorumu" (42 sn) 3b'den beri SQLite'ta kalıcıydı, her
  açılışta sürüyordu (oturumdaki model çağrılarının ~%60'ı); bildirimler Eray yokken (796 dk) 11 kez seslendirildi;
  "anlatmanı istemiyorum" / uzun cümle durdurmadı, Lucy "anlatmam" deyip sürdürdü; ekranın tek otoritesi yok, SMTC yokken
  "medya oturumu yok" = "video yok" sanılıyor; doğal tepki yolu sohbet sırasında ×0.3 sönümle kapalı. Tam liste: plan.
- **Plan:** `docs/PLAN_BIRLIKTE_IZLEME_2026-11-19.md` (Eray onayladı) — Dilim 0–5, P1–P11 (performans önce, israfı kes),
  M1–M6 (model bağımsızlığı; bugünkü hazırlık ~5/10), R0–R5 (klasör dahil ad değişikliği). Eray kararları: hemen başla
  ("canlı test 3 bitmeden yeni özellik yok" kuralı bu plan için kalktı; 3b kalanları canlı test 4'e katılır), tam ad
  değişikliği, bellek yeniden yazılmaz + kimlik bilgisi, `winsdk` kurulur.
- **Dilim 0 (yapıldı):** `core/narration.py` (`clear_leftovers`, güçlü/zayıf durdurma kalıbı, `is_bare_stop`,
  `honor_reply`), `main.py` (açılış temizliği, LUCY ONLINE), `soul/self_control.py` (uzun istekte tur modele gider),
  `core/brain.py` (`_after_lucy_reply` → `honor_reply`; konsol etiketleri), `mind/dialog_loop.py` (bildirim kapısı:
  `_eray_away`, `_HELD_NOTES`, `_watch_note_stale` 15 sn / Eray'ın son sözü; `LUCY >`), `core/presence` (`is_away`),
  `core/mind/initiative.py` (`last_chat_at`; kendi pencere kuralı tek kaynaktan), `tools/window_state.py`
  (`OWN_TITLE_RE`, `is_own_title`; "Lucy (2014) - YouTube" artık Lucy'nin penceresi sayılmaz), `tools/close_app.py`,
  `frontend/index.html` + `jarvisModel.bat` (başlık "Lucy"), `config/persona.yaml` (eski adın Jarvis'ti),
  `core/llm_gateway.py` (`fuse_check`/`RunawayLoop`, `llm.runaway_per_min`=90), `tools/vision.py` (`_metered_post`: 4 görme
  yolu ölçülüyor), `core/config.py`. Kilitli çekirdek: `core/brain.py` (C) — tam koşu yeşil şartı.
- **Test:** `tests/watch_dilim0_test.py` 55 kontrol; `tests/live3b_fixes_test.py` 54/54; lint GEÇTİ (BLE001 718, F401 65).
- **Canlıdaki kalıntı:** id=8 hâlâ DB'de bekliyor; Lucy bir sonraki açılışta onu kendiliğinden iptal eder
  (`system.log` → `[narration] açılış: önceki oturumdan kalan 1 anlatım işi iptal edildi`).
- **Yapılmadı:** P10'un debugPanel gösterimi; görme modellerinin fiyatı `config/agents.json` `pricing`'de yok → görme
  çağrı/token sayılıyor ama maliyeti 0 görünür.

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
| `CLAUDE.md` | Yollar düzeldi (`docs/`), okuma sırası, bütün-sistem kuralı, değişmez kurallar |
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
| `79e478f` (A) | Okşama/dürtme/sallama/oturmaya HİÇ sesli tepki yok | **B.3 regresyonu (`0453e2c`)**: eski `main._bind_interaction_reactor` `interaction_react.set_brain/set_busy_fns` çağırıyordu; `mind/touch_reflex` yalnız kendi kopyasını tuttu → `interaction_react._brain is None` → iç ses `""` | `touch_reflex.set_brain/set_busy_fns` `interaction_react`'i de bağlar; pencereye oturunca `"sit"` olayı; iç ses sözlüğüne shake/harsh_shake/sit. Test `roentgen_fix_a_test.py` gerçek bağlama yolunu kullanır (düzeltmesiz kırmızı olduğu doğrulandı). |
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

| İşlem | Detay |
|:---|:---|
| `core/nervous_system/event_bus.py` (14 event) | 7 mevcut + 7 yeni topic (HEARTBEAT_TICK, AUTONOMOUS_IMPULSE, USER_GAZE, AUDIO_SPIKE, BOND_CHANGED, RECONCILIATION, AFFECTION_PULSE) |
| `core/bus.py` → import proxy | Tüm mevcut `from core.bus import` çağrıları çalışıyor |
| `core/nervous_system/consciousness.py` | `ConsciousnessSnapshot` dataclass (12 alan) + `prompt_block()` + `inner_voice_context()` |
| `core/consciousness.py` → import proxy | `snapshot()` dict döner; `note_line()`/`recent_lines()`/`too_similar()` delegate |
| `docs/ARCHITECTURE.md` | 7 organ haritası, veri akışı, 14 olay kataloğu, 10 değişmez ilke |
| `docs/MODULE_MAP.md` | 7 bölüm, 80+ "X özelliği → dosya" eşlemesi |

### Phase B.1 — Command/Intent Patterns (TAMAM)

| İşlem | Detay |
|:---|:---|
| `mind/command_patterns.py` | EXIT/SLEEP phrases + BARE_STOP/PAUSE/RESUME/STOP regex'leri — **2026-11-20 tur 7: SİLİNDİ** (son kullanıcı yazılı moddaki araya girme kelime kapısıydı; artık ses ve yazılı yol `dialog_loop._understand_interruption`) |
| `mind/intent_patterns.py` | ACK/FILLER/QUESTION/COMMAND detection + `_is_valid_speech` + `stt_needs_confirm` |
| `main.py` küçüldü | Pattern tanımları `mind/` modüllerine taşındı (~79 satır çıkarıldı) |

### Phase B.2 — Bridge + Perception (TAMAM)

| İşlem | Detay |
|:---|:---|
| `core/nervous_system/frontend_bridge.py` | 4 fonksiyon: `set_state`, `publish_screen_change`, `set_chat_hold`, `send_chat` |
| `perception/remote_input.py` | `pop_remote_command` — telefon/web komut kuyruğu |
| `main.py` küçüldü | ~40 satır çıkarıldı; 5 bridge wrapper kaldırıldı, 22 call site güncellendi |

### Phase B.3 — Touch Reflex (TAMAM)

| İşlem | Detay |
|:---|:---|
| `mind/touch_reflex.py` | `handle_physical_contact` + `set_brain` + `set_busy_fns` |
| `main.py` küçüldü | `_bind_interaction_reactor`: 50 satır → 14 satır thin wrapper |

### Phase B.4 — Dialog Loop Extraction ✅ (Claude, 2026-11-18)

| İşlem | Detay |
|:---|:---|
| `mind/dialog_loop.py` (yeni) | main.py'deki 14 fonksiyon + modül değişkenleri (`_DEFERRED_SPEECH`, `ANSWER_WINDOW_SEC`, `_JEALOUSY_THREAD`) + import'lar **BİREBİR** taşındı. Doğrulama: 41 üst düzey düğümün `ast.dump`'ı eski main.py ile aynı; `main()` aynı. Davranış değişikliği yok. |
| `main.py` 1427 → 62 satır | Başlatıcı: uyarı/ortam, `main()` (lifecycle + retention kayıtları), `__main__`. Geriye uyumluluk: `main._awaiting_answer`, `main._drain_bg_events` yeniden dışa verilir. |
| Öksüzler silindi | `mind/dialog_utils.py`, `mind/answer_detector.py` (hiçbir yer import etmiyordu). |
| Testler | main.py metnini okuyan 6 kontrol artık `main.py + mind/dialog_loop.py` birleşik kaynağını okuyor (anlam aynı). |

### Claude oturumu — 2026-11-17 akşam (canlı oturum hataları) ✅

Kullanıcının canlı denemesinde (17:06–17:13 logları) bulunan hatalar düzeltildi. Commit
edilmemiş Phase A + B.1–B.3 işi ayrı commit olarak kaydedildi (`0453e2c`), dokunulmadı.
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

Vizyonun Algı ayağı. Kod `perception/` organında (yalnız `main.py`'de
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
| **Hijyen** | `data/custom_skills.json` + `data/synthesized_tools.json` git'ten çıkarıldı (diskte duruyor). |

**Test:** `tests/security_resilience_test.py` 46/46 (TestClient davranış testleri); `python tests/run_all.py` → **33/33**.
**Not:** yeni `/api` ucu eklerken bir şey yapmana gerek yok (varsayılan korumalı); uzaktan token'sız açık olmalıysa `server.PUBLIC_API`'ye ekle. Yeni uzun ömürlü thread/kaynak → `lifecycle.register(ad, durdurucu)`.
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
| **pre-commit** | `.githooks/pre-commit` (repoda): `tools/lint.py --fast` + `tests/run_all.py --quick` (10 çekirdek test, ~30 sn). Bu depoda `core.hooksPath=.githooks` AYARLANDI. Acil: `--no-verify`, sonra mutlaka tam kontrol. |

**Test:** `python tests/run_all.py` → **35/35**; `python tools/lint.py` → GEÇTİ.
**Sıradaki:** Dalga 2.3 (thread kaydı + kalp atışı), Dalga 2.6 (tek ekran algısı girişi), dişli tavanlarını düşürme (F401 temizliği dikkatle: yeniden dışa vermeler), Dalga 6 (ses: Silero VAD, yerel uyanma sözcüğü, akışlı TTS).

### Altyapı / Dosyalar

| İşlem | Detay |
|:---|:---|
| `AI_HANDOFF.md` | Bu dosya — 6 bölüm (2026-11-20'den beri tekil hafıza defteri) |
| `CLAUDE.md` | Kalıcı proje talimatı |
| `.clineignore` silindi | Kullanılmayan Cline dosyası |
| `.cursor/rules/` temizlendi | Eski cursor kuralları |

---

## 3. 🚧 YARIM KALAN / SIRADAKİ İŞ

### ▶️ SIRADAKİ (2026-11-20 — 3. adım ADR-048 kodda ✅, canlı test bekliyor; canlı kontrol listesi Bölüm 2 3. adım kaydı): **C3 duygu** (ADR-044) — önce bu, çünkü `canlilik.v1` açıkken özürsüz hakarette küslük kırgınlık sönene kadar (~3.4 sa) sürüyor. Kapsam: küslüğün, kıskançlığın ve veto dürtüsünün duygudan doğması; ukde → duygu bağı (bugün yok). Sonra **C4 merak** (iç sesin düşünme dürtüsüne merak; bugün yalnız sıkılma/oyunbazlık) → **C5 beden** → **C6 tanıma** (izlenimler) → **4. adım** onaylar ve özerklik (üç kırmızı çizgi, varlığa göre özerklik, dış veri karantinası; ADR-050+) → 5. adım evrensel eller + görev motoru → 6. adım kendini geliştirme → canlı test (G-SEC, Eray'ın iki doğrulaması). Her dilim kendi spec + planıyla, durmadan (Eray: "bitirene kadar durma"). **Eray'ın açık işi:** DeepSeek bakiyesi yükle ya da `ANTHROPIC_API_KEY` ekle → `understand_eval --live` yeniden (Bölüm 2 3. adım kaydı).

### Önceki SIRADAKİ (Eray, 2026-11-20 — Nihai anayasa ADR-046; 2. adım ADR-047 kodda ✅, anahtar bekliyor; hata döngüsü kapandı, canlı kontrol listesi Bölüm 2; ADR-048 ile 3. adım kodda bitti): **3. adım — irade + istek motoru (ADR-044 C2 istek motoru + konuşma zemini = Anlayan Lucy A5 ile birleşik; ADR-048 bu adıma ayrılmış)**. Plan `docs/superpowers/plans/2026-11-20-adim3-irade-istek-motoru.md`, tasarım `docs/superpowers/specs/2026-11-20-adim3-irade-istek-motoru-design.md`. **3. adımdan önce:** planlı ayrıştırma — `core/brain.py` (kilitli C; 1587 satır, 1600 korkuluğuna ~13 satır) ve `mind/dialog_loop.py` (kilitli B; ~1767 satır) yardımcıları `core/turn/*`'a; davranış değişmez, tam test yeşil + B için yazılı canlı kontrol maddesi. Eray'ın talimatı (2026-11-20): "bitince beyin fırtınası yaparak … eksik eklenmesi gereken şeyler varsa ekle bitirene kadar durma" → vizyon ↔ kod boşlukları (3–6. adımlar dahil) sırayla tasarlanıp uygulanır, durmadan. 2. adımın kapanışı Eray'da: anahtar gelince Bölüm 2 ADR-047 kaydındaki adımlar + canlı kontrol listesi.

### Önceki SIRADAKİ (Eray, 2026-11-20 — Nihai anayasa ADR-046; ADR-047 ile 2. adım kodda bitti): **2. adım — Claude beyni (anthropic paketi + ANTHROPIC_API_KEY kurulumu, rol tabanlı ağ geçidi, Anthropic bağdaştırıcısı)**. Sonra 3. adım irade/pazarlık (C2 istek motoruyla birleşik) → 4 onaylar ve özerklik → 5 evrensel eller + görev motoru → 6 kendini geliştirme alanı. ADR-044 C3–C6 3. adımdan sonra sürer; canlı test en sonda (G-SEC orada, Eray'ın iki doğrulamasıyla açılır). Sıra: `docs/DEVELOPMENT_ROADMAP.md` "Nihai anayasa dönüşümü (ADR-046)".

### Önceki SIRADAKİ (Eray, 2026-11-19 gece; ADR-046 ile sırası değişti, 2026-11-20 — C2 artık 3. adımla birleşik): **Anlayan Lucy ana planı** `docs/PLAN_ANLAYAN_LUCY_2026-11-19.md` (ADR-043; Eray onaylı) — A1 ✅ + A2 ✅ + A3a ✅ + A3b ✅ + A3c ✅ + A4 ✅ + ADR-044 C0 ✅ + C1 ✅ (birim testli; canlı kontrol bekliyor) → **C2 istek motoru + konuşma zemini (= A5)** → C3–C6 → A1b model ölçümü (Anthropic anahtarı gerekir) → A4 Ekran Durumu → A5 Birlikte İzleme Arkadaşı → A6 model bağımsızlığı → A7 Jarvis→Lucy. Dilim 0 ✅ (birim testli, commit YOK — izin denetimi main'e commit'i engelledi).
> **TEMEL İLKE (Eray, 2026-11-19 — `CLAUDE.md` değişmez kural, ADR-043):** Lucy Eray'ın sözünü anlayarak karar verir; onay/durdurma/kural/niyet için regex/kelime listesi sistemi KURULMAZ, "kalıp ekleyerek" düzeltilmez.
> **Canlı test (20:38–20:43) bulguları:** onay ayrıştırıcısı "Ne için lazım onay?"u ONAY saydı → fare tıklama PowerShell'i çalıştı (G-SEC (a) kapanmış SAYILAMAZ); "onay vermiyorum" da onay; soru metni ham kod okudu ("Start-Sleep" = program başlat); "videoyu kapat" `close_app` kuralına düştü, tıklama/sekme aracı sunulmadı → her tıkta onay; "Bu kod yazıyorum" / "yorum yapma demedim" → hazır cümleli kural (3 kez); "Elraenn GTA 6" → alaka sıralı ilk sonuç (başka kanal, eski fragman); her video yeni sekme. Dilim 0 açılış temizliği canlıda çalıştı (`[narration] açılış: … 1 anlatım işi iptal edildi`).

> **Kalıcı geliştirme ilkesi (ADR-035):** her aşamadan önce beş soru yazılı cevaplanır (gerçek dünyada yeni ne yapıyor / yalnız altyapı mı / gerekli mi / daha sade yol var mı / Eray'ın deneyiminde ne değişecek). Altyapı kendi başına başarı değildir. İlk otonom etkinlik (Lucy'nin kendi seçtiği videoyu izleyip tepki vermesi) koşullar sağlanınca ertelenmez.
>
> **Kalıcı güvenlik ilkesi (ADR-036):** maksimum özgürlük, orantılı güvenlik. Somut tehdit (T1–T5) yoksa yeni onay/kısıtlama eklenmez; geri alınabilir yerel işler serbest; korumalar arka planda. Mevcut korumaların koru/incelt/geçici tablosu ADR-036'da.
>
> **Kural:** canlı test 3 bitmeden yeni özellik / kod değişikliği YOK (Eray, 2026-11-18). İstisnalar (Eray'ın onaylı planları): CU-1a ölçüm aracı ve Görev Motoru S1–S4 — çalışan koda dokunmadıkları (yalnız yeni dosyalar + kapalı bayrak) için yapıldı. Pano özelliği kaldırılacak (Eray kararı) — sıra 1 CU-1 içinde, canlı testten hemen sonra. *(ADR-046 ile değişti, 2026-11-20: bu kural tarihîdir; canlı test
> altı adımın sonundadır, sıra Bölüm 3 "SIRADAKİ".)*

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

**Vekil türü (önemli):** `core/X.py` artık `sys.modules[__name__] = soul.X` yapan AYNI-NESNE vekili. Önceki planda
önerilen `from soul.X import *` kopyası KULLANILMADI: o durumda `patch("core.mood.f")` gerçek modülü değil kopyayı yamalardı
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
| **Test baseline** | Son tam koşu (2026-11-20, hata döngüsü dalga 13 sonrası): 86 PASS / 0 FAIL / 1 SKIP (`pet_visual_test`, canlı); lint geçti (BLE001 699). Eski "40/40" ve "22/30" satırları bayat. |
| **R14-1 (DÜŞÜK, açık)** | Kill switch basılıp sonra (yeni sesli turla) sıfırlanırsa, onay kilidinin arkasında bekleyen kritik araç yine de **sorulur** ve Eray'ın "evet"i sessizce atılır. Neden: `core/turn/tool_guard.py:116-123` nesil anlık görüntüsünü kilidin İÇİNDE alıyor, `core/brain_exec.py:229,265` girişte. Gerçek taşıyıcı: arka plan görevinin paralel toplu işi (onay 120 sn bekler, yeni sesli turlar switch'i sıfırlar). Güvenlik etkisi yok (hiçbir şey çalışmaz); dürüstlük etkisi var (etkisiz soru, atılan "evet", "onay geç geldi" notu). Yön: nesil araç çağrısı başına bir kez alınıp iki yerde kullanılsın. Kaynak: `round14-findings.md`. |
| **R14-2 (DÜŞÜK, açık)** | Hiç sorulmamış retler modele "Kullanıcı onay vermedi" diye gidiyor: `core/brain_exec.py:260-263` her `_Refused` notunun önüne bu öneki koyuyor ("bu onay hiç sorulmadı", "onay geç geldi" notlarıyla çelişiyor). Kill switch durumunda tur sürdüğü için model bunu görür ve Eray'a "onay vermedin" diyebilir. Güvenlik etkisi yok. Yön: notlu `_Refused`'ta yansız önek ("İşlem gerçekleştirilmedi.") ya da yalnız not. |
| **Hata döngüsü bilinen sınırları** | (1) Anlama modeli belirsiz "rapor işini bırak"ta bazen sormak yerine geçerli bir kimlik tahmin ediyor; çalışma zamanı bunu ayırt edemez (ADR-043: karar modelde). (2) İş bittikten sonra denetim sırasında kesilen tur, cevap geçmişe yazılsa da defterde `durduruldu` kalır (anlam kararı Eray'ın). (3) Yazılı sohbet turunun konsol onayında "dur" yalnız o istemi reddeder; sıradaki onay yine sorulur (kelime algısı eklenmedi, ADR-043). (4) Görev defteri `netleştirme bekliyor`/`açık` durumunu cevabın biçiminden (`_ASK_RE`, `_PROMISE_RE`) çıkarıyor — ADR-043 açısından açık konu. |
| **Güvenlik borcu (ERTELENDİ, ADR-013)** | Sesli onayda "yapma"/"devam etme" onay sayılıyor (`mind/dialog_loop.py:244`, `:990`); `worker_agent → tool_synthesizer` onaysız kod çalıştırıyor (**G-SEC açık çelişki**); `run_multistep_plan` görünmez konsol onayı; pano gizli bilgi saklıyor; araç başarısı metin önekinden tahmin ediliyor. Roadmap Aşama 1. *(Bayat: dört madde 2026-11-18'de kodda giderildi — ADR-013 "Ölçüt durumu"; (a) A1 ile yeniden yazıldı; hiçbiri canlıda doğrulanmadı; G-SEC açılışı ADR-046 ile değişti, 2026-11-20: Eray'ın iki canlı doğrulaması.)* |
| **Yedek / uzak depo** | Uzak git deposu yok. Kişisel veri ve `model/` (avatar) düzenli yedekte değil. Roadmap B1–B3. |
| **Canlı test** | ⚠️ **HENÜZ YAPILMADI.** Dizin yapısı değişmeden önce Eray'ın canlı test yapması önerilir. |
| **Bilinen bug** | ~~`agents_test.py` kırmızı~~ — bayat: 2026-11-20 tam koşularında `agents_test` PASS. |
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

(2026-11-20, ADR-048 Task 0a: `mind/dialog_loop.py`'den ayrıştırılan `mind/turn_control.py` (anlama kapısı, durdurma),
`mind/bg_events.py` (tek konuşma kapısı `_say`) ve `mind/console_io.py` 3. adımda B kuralıyla ele alındı — tam test +
yazılı canlı madde. Listeye resmî eklenmeleri Eray'ın kararıdır; o güne kadar aynı kural uygulanır. C grubu
`core/brain_*.py` kalıbıyla `core/brain_context.py` ve `core/brain_agent.py`'yi zaten kapsar.)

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