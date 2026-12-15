# Anlayan Lucy — Ana Plan (2026-11-19)

> **HISTORICAL (marked 2026-11-24):** a 2026-11-19 plan whose work is absorbed into the constitution roadmap
> (`docs/DEVELOPMENT_ROADMAP.md`, ADR-043…). Not an active plan; current direction: `AI_HANDOFF.md` §0.

> **Durum:** Eray onayladı (2026-11-19, "başlayabilirsin").
> - **A1 uygulandı:** gerçek model ölçümünde iki koşuda doğruluk 1,00, yanlış izin 0; tam test 72/72; canlı sesli
>   kullanımda doğrulanmadı.
> - **A2 uygulandı:** sekme + YouTube adayları; birim testli, arama gerçek ağda denendi; Opera'da canlı denenmedi.
> - **A3a uygulandı:** sesli sözün kararı Anlama'dan (kelime kapıları kaldırıldı). Gerçek model ölçümü 73/73;
>   tam test 75 PASS; canlı sesli denenmedi.
> - **A3b uygulandı:** şerit ve araç seçimi Anlama'dan (router, `fast_lane`, `tool_policy` kelime kuralları Eray'ın
>   sözü için kalktı). Gerçek model ölçümü 94/94; tam test 76 PASS; canlı sesli denenmedi.
> - **A3c uygulandı:** "ne dedin", duyma teyidi, vazgeçme/netleştirme cevabı, duygu tetikleri ve "her şeyi
>   unut" Anlama'dan. Gerçek model ölçümü 109/109; tam test 77 PASS; canlı sesli denenmedi.
> - **A4 uygulandı:** Ekran Durumu otoritesi + tazelik bekçisi + değişimde net görme + izlerken hızlı duyma (§6F).
>   Tam test 78 PASS; gerçek masaüstünde iki monitör + SMTC + pencere bakışı denendi; canlı izlemede denenmedi.
> - **ADR-044 Canlılık ilkesi (2026-11-20):** A5 bu ilkeyle yeniden tanımlandı. Plan dilimleri: C0 belgeler →
>   C1 ricalar + izlenimler → C2 istek motoru + konuşma zemini (= A5 çekirdeği) → C3 duygu → C4 merak → C5 beden →
>   C6 tanıma. Ayrıntı: `~/.claude/plans/harmonic-plotting-naur.md`.
> - Sırada: C1. A1b, Eray'ın Anthropic anahtarını ve `anthropic` paketi onayını bekliyor.
>   Canlı deneme bütün yamalardan sonra (Eray). Bu plan, `docs/PLAN_BIRLIKTE_IZLEME_2026-11-19.md`'nin (ADR-042)
> sırasını kendi içine alır ve ADR-043'ün (anlama ilkesi) uygulamasıdır.
> **Dayanak:** `docs/LUCY_VISION.md` §0–§19; 2026-11-19 canlı oturumları (17:23–17:37, 20:38–20:43); kod denetimi.

---

## 0. Eray'ın istekleri (net, bu oturumda ve önceden söylenenler)

1. **Lucy anlayarak çalışır.** Söyleneni duyar, bağlamıyla anlar, ne yapacağına kendisi karar verir. Basit komut, anahtar
   kelime ya da kalıp sistemi yok. Eray: "en önemli yapı taşlarımızdan biri".
2. **İstekleri akıllıca yerine getirir.** "Elraenn GTA 6 videosu aç" → GTA 6 bugün çıktıysa bugünkü oynanış videosu açılır;
   eski fragman, başka kanaldan klip açılmaz.
3. **Bilgisayarı düzenli kullanır.** "Onu değil bunu aç" → eski sekme kapanır ya da aynı sekmede açılır; sekmeler birikmez.
4. **Basit işe onay yok.** Sekme kapatmak, tıklamak gibi işlerde onay sorulmaz. Onay yalnız gerçekten riskli işte istenir
   ve bir sohbettir; "Ne için lazım onay?" sorusu bir cevaptır, onay değildir.
5. **Kendiliğinden konuşma saatle değil, fark etmekle olur.** Beğenir, laf sokar, arka arkaya iki şey söyleyebilir; Eray
   yokken susar (ADR-042).
6. **Ekranı anlık bilir.** Eski gözlemi "şimdi" diye söylemez (ADR-042).
7. **Performans kısılmaz.** Maliyet yalnız israfı keserek düşer.
8. **Modülerdir.** Ana model değişebilir.
9. **Yapaylık yoktur.** Hazır cümle, ezber nida ve zorlama şaka yoktur.
10. **Adı her yerde Lucy'dir.**
11. **Yapay zekânın bütün imkânları kullanılır, kalıplara sığdırılmaz** (Eray, 2026-11-19).
    - Hiçbir davranış "evet/hayır", "olumlu/olumsuz" gibi dar bir sınıflandırmaya indirgenmez.
    - Lucy itiraz edebilir, alternatif önerebilir, planı değiştirebilir, açıklayabilir, pazarlık edebilir, soru
      sorabilir.
    - Tek kesin nokta bir işin "şimdi yapılsın mı" anıdır. O anı da anlayan model, Eray'ın sözünden **kanıtla** belirler;
      bir etiket belirlemez.
12. **Ana beyin en uygun modelle çalışır ve bu ölçülerek seçilir.** DeepSeek'ten Claude Sonnet'e geçişin uygunluğu,
    artıları ve eksileri bu planın 8. bölümünde.
13. **İlk mesajdaki istekler de bu planın parçasıdır** (2026-11-19):
    - saatli konuşmanın bitmesi (Dilim 0 ✅, A5),
    - ekran gecikmesi (A4),
    - modülerlik ve model değişimi (A6, 8. bölüm),
    - Jarvis → Lucy (A7).

---

## 1. Teşhis — bugünkü yapı vizyondan nerede ayrılıyor

### 1.1 Kulak ile beyin arasında 12 kelime kapısı
Eray'ın sesli bir cümlesi bugün modele ulaşmadan önce sırayla şu kapılardan geçer (`mind/dialog_loop.run_voice_mode`).
Her kapı kelime eşleştirmesiyle karar verir. Biri yanlış eşleşirse cümle **modele hiç ulaşmaz** ya da yanlış bağlamla ulaşır:

| # | Kapı | Ne yapıyor | Bugünkü kanıtlı hatası |
|---|---|---|---|
| 1 | `EXIT_PHRASES` / `SLEEP_PHRASES` | alt dize → programı kapat / uyu | — (risk: cümle içinde geçmesi yeter) |
| 2 | `soul/self_control.interpret` | 12 kalıp → kural + **hazır cümle** | "Bu kod yazıyorum" ve "yorum yapma **demedim**" → "yorum yapmıyorum" (3 kez) |
| 3 | `core/narration` (Dilim 0) | durdurma kalıpları | aynı yaklaşım — ilkeye aykırı, kaldırılacak |
| 4 | `BARE_STOP_RE` | "dur/sus/yeter" → durdur + hazır "Durdum" | — |
| 5 | `is_ack` | "tamam/evet" → yok say | soru cevabıysa yutulma riski |
| 6 | `soul/addressee` | hitap kalıbı → "Lucy'ye değil" | geçmişte "Pfff," yutuldu |
| 7 | `stt_needs_confirm` | düşük güvende teyit | (sinyal olarak doğru; teyit cümlesi hazır) |
| 8 | `lucy_presence.dispatch_action` | fiil kalıbı → beden eylemi | ≤6 kelimelik her cümle aday |
| 9 | `fast_lane.classify` + `veto_gate` | "komut" kalıbı → ret repliği | — |
| 10 | `try_fast_reflex` | kalıp → hazır cevap | — |
| 11 | router (LLM, kalıp yedekli) + `tool_policy.advice` | kalıp → araç alt kümesi | "videoyu **kapat**" → `close_app` kuralı → sekme kapatma/tıklama aracı **sunulmadı** → ham PowerShell tıklaması → her tıkta onay |
| 12 | `mind/approval.parse` | "onay" kelimesi → evet | "**Ne için lazım onay?**" → ONAY → fare komutu çalıştı; "onay vermiyorum" da onay |

**Kök sorun:** Anlamak en sona kalmış ve parçalanmış. Kararları model değil kelime eşleşmesi veriyor. Vizyon §4
("tek, bütünleşik zekâ") ve §7 ("kullanıcının ilgi ya da sessizlik istediğini fark etmek") bu yapıyla tutmuyor.

### 1.2 Yetenek boşlukları (aynı oturum)
- **YouTube:** `tools/youtube_fast.open_latest` adı "en son" diyor ama YouTube'un **alaka** sıralamasındaki ilk sonucu
  açıyor. Tarih, tür (fragman/oynanış) ve kanal doğrulaması yok. Kanal eşleşmesi tam ad istediği için "Elrenin" ≠
  "Elraenn" oldu ve başka bir kanalın klibi açıldı. Lucy uyumsuzluğu fark etti ama yine de açtı.
- **Sekme:** her açılış yeni sekme açıyor (`open_target`). Lucy hangi sekmeyi kendisinin açtığını bilmiyor. Sekme kapatma
  ve aynı sekmede açma yetenekleri yok.
- **Güncel dünya bilgisi:** "GTA 6 bugün çıktı" bilgisi modelin eğitim bilgisinde yok. Lucy bugünün tarihini biliyor ama
  bunu taze aramaya (tarih sıralı) çevirmiyor.
- **Risk sınıfı araca göre veriliyor, eyleme göre değil.** `run_powershell` içinde yapılan tek bir fare tıklaması bile
  "kalıcı silme" ile aynı onayı istiyor (ADR-036'ya aykırı).

### 1.3 Diğerleri (ADR-042'den)
- 42 sn'lik saatli anlatım (Dilim 0'da kapandı).
- Ekranın tek otoritesi yok.
- Doğal tepki yolu kısık.
- Görme ve duyma kalitesi kısık.
- Model değişimi hazırlığı ~5/10.

---

## 2. Hedef mimari: Duy → Anla → Karar ver → Yap → Doğrula → Öğren

```
 Ses/yazı/telefon ─┐
 Ekran Durumu ─────┼─► ANLAMA (tek çağrı, bağlamlı) ─► LUCY KARAR VERİR ─► YETENEKLER ─► DOĞRULAMA ─► ÖĞRENME
 Bekleyen sorular ─┤        │ yapısal "Anlam"           (beyin + kişilik +     (katalog,       (kanıt,     (beceri,
 Açık kipler ──────┤        │                           orantılı izin)         eylem riski)    sonuç)      yöntem)
 Son konuşma ──────┘        └─► otoritelere durum değişikliği (anlatım, rica, kural, beden) — kelime kapısı YOK
```

### 2.1 Anlama çekirdeği — `core/understanding/` (yeni; ADR-043)
- **Girdi = söz + Durum Paketi:**
  - Söz: metin, STT güveni, kaynak (ses/yazı/telefon).
  - **Bekleyen sorular:** Lucy'nin açık onay ve netleştirme soruları; her biri neyi, neden, risk sınıfı ve seçenekleriyle.
  - Açık kipler ve etkinlikler: anlatım, birlikte izleme, görev, rica.
  - Son 6–8 tur.
  - Ekran Durumu (sürüm ve yaşıyla).
  - **Lucy'nin açtıkları:** sekme, pencere ve video kaydı.
  - Tarih/saat; ilişki ve duygu özeti.
- **Çıktı = sürümlü `Anlam` şeması:**

  | Alan | Ne söyler |
  |---|---|
  | `kime` | Lucy'ye mi, başkasına mı, kendi kendine mi (+ güven) |
  | `söz_türü` | istek / soru / bilgi / şikâyet / şaka / duygu / selam / vedalaşma / geri bildirim |
  | `bekleyene_cevap` | `{soru_id, karar: evet \| hayır \| soru \| koşullu \| konu_dışı \| belirsiz, koşul}` |
  | `hedefler` | `[{eylem, nesne, kısıtlar}]` — ör. `{aç, video, [kanal=Elraenn, konu="GTA 6", tür=oynanış, tarih=bugün, öncekinin_yerine]}` |
  | `durum_değişikliği` | anlatımı kapat/aç, sessizlik ricası (şiddet + kapsam), kural, beden isteği |
  | `ton` | şakacı / kızgın / yorgun / sevecen … (duygu motoru için) |
  | `güncel_bilgi_gerekir` | ör. "GTA 6 bugün çıktı mı, bugünkü oynanış var mı" |
  | `güven`, `netleştir` | emin değilse Lucy'nin soracağı şey |

- **Kalıp değil, zengin anlam (madde 11):**
  - Alanların çoğu serbest metindir: Eray ne demek istiyor, ne bekliyor, neyi ima ediyor, ne değişsin istiyor, neyi
    soruyor.
  - Sabit adlı alanlar yalnız Lucy'nin bedeninin ve otoritelerinin **yapabildiği** işleri adlandırır (sessizlik,
    duruş…). Bunlar bir arayüzdür, anlamı sınırlamaz.
  - Bir işin yapılması için gereken onay bir etiket değil, **kanıttır**: Eray'ın sözünden, tam o işe izin veren kısmın
    alıntısı. Alıntı sözde gerçekten geçmiyorsa ya da Eray bir değişiklik/koşul istiyorsa iş yapılmaz. O durumda karar
    Lucy'nin tam beynine döner: konuşur, açıklar, planı değiştirir, alternatif önerir.
  - **Yapan ile onayı değerlendiren ayrıdır** (vizyon §15). İşi bitirmek isteyen ajan kendi onayını kendisi yorumlamaz;
    Anlama ayrı bir çağrıdır.
- **Kurallar:**
  - Anlam bir **sinyaldir**; kararı Lucy verir: beyin, kişilik, duygu ve izin birlikte.
  - Eylem yalnız anlaşılmış hedefle yapılır. Belirsizse Lucy sorar; model ulaşılamazsa sohbet sürer ama eylem ve onay
    yapılmaz.
  - Kod cümle yazmaz. Bütün sözler Lucy'nin kendi üretimidir.
  - Hız: tek yapısal çağrı (amaç `understand`, hızlı model, ~0,4–0,9 sn). STT biter bitmez başlar, ana turla paralel
    çalışır. Ses kesme (barge-in) akustik refleks olarak kalır; kelimeye bakmaz.
  - Regex yalnız biçim işlerinde kalır: etiket/DSML temizliği, dosya yolu, gizli bilgi taraması, STT halüsinasyon süzgeci.

### 2.2 Bekleyen Sorular otoritesi — `core/mind/pending.py` (yeni, tek kaynak)
- Lucy'nin açık soruları tek yerde tutulur: onay, netleştirme, Görev Motoru soruları (ADR-041), "x mi y mi?".
- Anlama her sözü bu kayıtla eşleştirir. Böylece "evet" neye evet, "o değil" neye hayır, "ne için lazım?" hangi soruya
  soru, belli olur.
- Onay artık bir **konuşmadır**:
  - Lucy kendi sözüyle sorar: ne yapacak, neden, geri alınabilir mi.
  - Soruya açıklamayla karşılık verir ve yeniden sorar.
  - Koşul gelirse planı günceller ("evet ama önce kopyala").
  - Belirsizse yapmaz.
  - Aynı görevde aynı tür işi yeniden sormaz (ADR-040 görev içi onay belleği).

### 2.3 Yetenekler ve eylem riski
- **Katalog (ADR-040 ToolSpec):** her yetenek kendi doğrulayıcısını ve **eylem bazlı** risk sınıfını taşır.

  | Sınıf | Örnek | Onay |
  |---|---|---|
  | R0 okuma | ekran, dosya okuma, arama | yok |
  | R1 geri alınabilir yerel | sekme aç/kapat/değiştir, tıklama, tuş, pencere, video aç/durdur, geri dönüşüme silme | **yok** |
  | R2 kalıcı yerel | kalıcı silme, kurulum/kaldırma, sistem ayarı, kod çalıştırma (G-SEC) | konuşmalı onay |
  | R3 dışa giden | mesaj, e-posta, paylaşım | içerik gösterilip onay |
  | R4 para/hesap | satın alma, hesap işlemi | açık onay |

- **Araç seçimi Anlama'dan:** araç alt kümesi `hedefler`'den gelir ("kapat" kelimesinden değil); `tool_policy` kalıp
  kuralları emekliye ayrılır.
- **Ham PowerShell son çare:** yalnız katalogda yetenek yoksa kullanılır. İçeriği etkisine göre sınıflanır (fare/klavye
  benzetimi = R1). Lucy'ye "bunun için yeteneğin var" ipucu verilir.
- **Bu planda kazanılacak yetenekler:**
  - `browser_tabs`: Lucy'nin açtığı sekmeleri takip eder; aynı sekmede açar (adres çubuğu); sekme kapatır, sekmeye
    geçer. Hepsi R1 ve doğrulamalıdır (başlık/URL değişti mi).
  - `youtube_find`:
    - Lucy'ye **adayları** üst bilgiyle verir: kanal, yükleme zamanı, süre, izlenme, başlık.
    - Arama türleri: kanalın en yenileri, tarih sıralı arama, alaka sıralı arama.
    - Seçimi **Lucy anlamla yapar** (kanal kendi mi, tür oynanış mı, bugünkü mü); kod seçmez.
    - Açtıktan sonra başlıkla doğrular. Uymuyorsa söyler ve düzeltir.
  - Güncel bilgi: `güncel_bilgi_gerekir` → web/YouTube'da tarih sıralı arama → sonuç Lucy'nin bağlamına girer.

### 2.4 Doğrulama ve öğrenme (vizyon §10, §15)
- **Doğrulama:** komut başarı kanıtı değildir. Sekme gerçekten değişti mi, video gerçekten oynuyor mu (Ekran Durumu),
  açılan video istenen mi (kanal/tür/tarih)?
- **Öğrenme:** başarısız yöntemde başka strateji denenir. Vizyonun kendi örneği: "Opera'da sekme yönetimi başarısız
  olursa…" Doğrulanmış yöntem beceri olur (L1). Eray'ın düzeltmesi ("fragman değil oynanış") tercih olarak hatırlanır.

### 2.5 Sosyal davranış (ADR-042 ile birleşir)
- Birlikte İzleme Arkadaşı, Eray'ın tepkilerini de Anlama'dan okur: güldü mü, cevap verdi mi, "sus" mu dedi, laf mı
  soktu.
- Sessizlik ricası bir kural değil, şiddeti ve kapsamı olan bir anlamdır. Lucy ne kadar ve neye susacağını kendisi tartar.
- Lucy'nin kendi sözleri de yapısaldır: verdiği söz ("anlatmayacağım") kendi karar çıktısında **durum değişikliği**
  olarak gelir. Cevabını sonradan regex'le taramaya gerek kalmaz.

---

## 3. Kelime kapılarının akıbeti

| Bugünkü kapı | Yeni sahibi | Not |
|---|---|---|
| `approval.parse` | Anlama `bekleyene_cevap` + Bekleyen Sorular | güvenlik açığı burada kapanır |
| `self_control.interpret` + hazır cümleler | Anlama `durum_değişikliği` → ilgili otorite (`initiative.restrain`, narration, duruş kuralı) | Lucy kendi sözüyle cevap verir |
| narration durdurma kalıpları + `honor_reply` (Dilim 0) | Anlama + Lucy'nin yapısal karar çıktısı | Dilim 0 regex'i kaldırılır |
| `EXIT/SLEEP_PHRASES` | Anlama `söz_türü=vedalaşma/uyku` | programı kapatmak tutarlı anlamla; emin değilse sorar |
| `BARE_STOP_RE` | ses kesme akustik refleks kalır; işi durdurmak Anlama | "Durdum" hazır cümlesi gider |
| `is_ack`, `_awaiting_answer` | Anlama `bekleyene_cevap` / geri bildirim | |
| `addressee` | Anlama `kime` (+ ad/akustik ipucu) | |
| `stt_needs_confirm` | STT güveni Anlama'ya girdi; teyit Lucy'nin sözüyle | |
| `dispatch_action` | Anlama `hedefler` (beden) → duruş/beden otoritesi | |
| `fast_lane` + router + `tool_policy` | tek Anlama çıktısı → katalogdan araç | router'ın görevi Anlama'ya geçer |
| `veto_gate` | Lucy'nin kararı (duygu + Anlama) | trip bir kişilik davranışıdır, sınıflandırıcı değil |
| `fast_reflex` | Anlama + canlı model | hazır cevap yok |
| `retention` "her şeyi unut" | Anlama + R2 konuşmalı onay | geri alınamaz |
| media soru/anlatım kalıpları | Anlama | |
| mood tetik kalıpları (hakaret/övgü/özür) | `soul/affect` değerlendirmesi Anlama `ton`'unu kullanır | |
| `claims` (Lucy'nin kendi "sildim" iddiası) | yapısal eylem iddiası + araç kanıtı | geçişte güvenlik tabanı olarak kalır |

---

## 4. Aşamalar (her biri gerçek bir yetenek açar — ADR-035)

| Aşama | İş | Eray'ın göreceği | Kapattığı |
|---|---|---|---|
| **A1 Anlama çekirdeği + onay + kurallar** | `core/understanding/` (şema, bağlam paketi, `understand` amacı, yapısal doğrulama); Bekleyen Sorular otoritesi; ilk tüketiciler: onay konuşması, `self_control` kuralları, anlatım durdurma (Dilim 0 regex'i kaldırılır); `understand` eval paketi (gerçek Eray cümleleri) | "Ne için lazım onay?" → Lucy açıklar, iş yapmaz; "Bu kod yazıyorum" → kural sayılmaz, Lucy bilir; "yorum yapma demedim" doğru anlaşılır; "onay vermiyorum" ret | 1.1 #2, #3, #12; G-SEC (a)'nın gerçek kapanışı |
| **A1b Model seçimini ölçerek yapmak** (A6'nın öne çekilen ilk dilimi; Eray'ın Anthropic anahtarı + `anthropic` paketi onayı gerekir) | Yerel Anthropic bağdaştırıcısı (resmî `anthropic` SDK; OpenAI taklit katmanı değil); `tools/model_swap_eval.py` ilk hâli: gerçek Eray cümleleriyle DeepSeek ↔ Claude Sonnet 5.5 (ve anlama rolü için Haiku 5.5) karşılaştırması: anlama doğruluğu, persona/üslup, araç başarısı, gecikme, gerçek maliyet | Hangi rolü hangi beynin yapacağı rakamla belli olur; Lucy en iyi anlayan modelle çalışır | 8. bölüm |
| **A2 Yetenekler: sekme, YouTube, eylem riski** | `browser_tabs` (takip / aynı sekme / kapat — R1, doğrulamalı); `youtube_find` (adaylar + Lucy seçer + doğrular); güncel bilgi araması; eylem bazlı risk (fare/klavye = R1); araç seçimi Anlama hedeflerinden | "Elraenn GTA 6 videosu aç" → bugünkü oynanış, kendi kanalı; "onu değil bunu aç" → aynı sekme; "sekmeyi kapat" → onaysız, doğrulanmış | 1.1 #11, 1.2 |
| **A3 Kapı zincirinin tamamı** | hitap, ack, exit/sleep, beden komutları, veto, reflex, fast_lane+router → tek Anlama | Lucy her cümleyi anlayarak alır; yutulan/yanlış kural kalmaz | 1.1 #1, #4–#10 |
| **A4 Ekran Durumu** (ADR-042 Dilim 1) | tek otorite + tazelik + "bilinmiyor≠yok" + net görme (kırpma, iki kademe) + sürekli döküm (VAD) + SMTC | videoya tıklayınca 2 sn içinde bilir; altyazıyı okur | ADR-042 B |
| **A5 Birlikte İzleme Arkadaşı + anlatım kipi** (Dilim 2–3) | fark et → istek → karar; Eray'ın tepkileri Anlama'dan; hava payı; anlatım aynı motorun ayarı | fark ettiğinde konuşur, arka arkaya ya da dakikalarca sessiz; laf sokar, beğenir | ADR-042 A |
| **A6 Model bağımsızlığı** (Dilim 4) | rol tabanlı çağrı (`understand` dahil), bağdaştırıcılar, `model_swap_eval` | ana model ayar dosyasıyla değişir | ADR-042 C |
| **A7 Jarvis → Lucy** (Dilim 5) | R0–R5 (klasör dahil) | her yerde Lucy | ADR-042 D |
| **Sonra (roadmap)** | G-SEC kapanışı (A1 canlı doğrulamasıyla) → CU-1… → Görev Motoru S5+ (netleştirme soruları Bekleyen Sorular'dan) → Yaşam Döngüsü v1 (arkadaş motorunu ve Anlama'yı kullanır) | | |

**Performans ilkesi her aşamada geçerli (§3.6 ADR-042):**
- Anlama ek gecikme getirmemeli. Ana turla paralel çalışır.
- Kapı zinciri kalktıkça router turu ortadan kalkar; net olarak hızlanma beklenir.
- Ölçüt: `first_audio` p50 kötüleşmez.

---

## 5. İleriye dönük genişletilebilirlik

- **Yeni karar türü:** `Anlam` şemasına bir alan ve bir tüketici eklenir. Kalıp yazılmaz. Şema sürümlüdür; eval paketi
  büyür.
- **Yeni yetenek:** ToolSpec + doğrulayıcı + risk sınıfı (ADR-040/041). Anlama hedefleri katalogla modelin seçimiyle
  eşleşir. Motor değişmez.
- **Yeni giriş kanalı:** telefon, yazı, ileride uzaktan erişim — hepsi aynı Anlama'dan geçer.
- **Yeni model:** `understand` dahil her rol `config/agents.json`'dan değişir. `model_swap_eval` gerçek Eray cümleleriyle
  karşılaştırır.
- **Öğrenme:** Eray'ın düzeltmeleri ve doğrulanmış yöntemler Anlama bağlamına geri döner. Lucy aynı hatayı ikinci kez
  yapmaz.
- **Otonomi:** Agenda / Yaşam Döngüsü (ADR-037), Eray'ın varlığını, etkinliğini ve ricalarını Anlama ile Ekran
  Durumu'ndan okur. İkinci bir karar sistemi kurulmaz.

---

## 6. Kabul ve doğrulama

- **Anlama eval paketi** (`tools/eval.py understand`):
  - Kaynak: loglardan ≥150 gerçek Eray cümlesi, bugünkü hatalar dahil.
  - Ölçütler:
    - **yanlış onay = 0**,
    - yanlış kural/durdurma = 0,
    - hedef/kısıt çıkarımı ≥ %95,
    - gecikme p50 ≤ 0,9 sn.
  - Çevrimdışı kayıtlı model cevaplarıyla regresyon kapısı; `--live` ile gerçek model.
- **Birim testleri:** şema doğrulama, Bekleyen Sorular eşleşmesi, model yokken "eylem yok", eylem riski sınıfları,
  sekme takibi.
- **Canlı test 4:**
  1. "Ne için lazım onay?" → açıklar, yapmaz.
  2. "Onay vermiyorum" → yapmaz.
  3. "Evet ama önce kopyasını al" → koşulu uygular.
  4. "Bu kod yazıyorum" → kural sayılmaz.
  5. "Elraenn'in GTA 6 videosunu aç" → bugünkü oynanış, kendi kanalı, doğrulanmış.
  6. "Onu değil bunu aç" → aynı sekme, sekme birikmez.
  7. "Sekmeyi kapat" → onaysız, doğrulanmış.
  8. "x.txt'yi kalıcı sil" → insan diliyle onay; "yapma" → silinmez.
  9. 10 dk yokluk → sessiz (3b kalanı).
  10. Kırgınken aynı laf üst üste sokulmaz (3b kalanı).
- **Ölçüm:** `system.log`'a `[anlama]` kategorisi eklenir: söz, Anlam özeti, güven, karar, gecikme. Hata olduğunda
  "ne anladı" görülebilir.

---

## 6A. A1 ayrıntılı tasarımı (Eray "başlayabilirsin" dedi, 2026-11-19)

**Amaç:** Onay ve kurallar anlayarak çalışsın. Güvenlik geçidinin (a) maddesi gerçekten kapansın. Başka hiçbir kol
bozulmasın.

**Yeni modüller (eklenir; başka modülü içine almaz):**
- `core/understanding/` — Anlama çekirdeği:
  - `schema.py`: sürümlü `Anlam` (dataclass) + katı doğrulama. Bilinmeyen değer ya da eksik alan `None` döner,
    uydurma kabul edilmez.
  - `context.py`: bağlam paketi. Bekleyen sorular, açık kipler (anlatım, rica, duruş kuralı), son 6 tur, varlık,
    ön plan penceresi, tarih/saat. Toplayıcılar enjekte edilebilir (test).
  - `engine.py`: `understand(söz, kaynak, bekleyen=None) -> Anlam | None`.
    - Geçit amacı `understand` (model kodda yazılmaz; `config/agents.json` zinciri; thinking kapalı; JSON).
    - `system.log` `[anlama]` satırı: söz, özet, güven, süre.
    - Model yok, zaman aşımı ya da geçersiz çıktı → `None` → **eylem yok**.
  - `bind(jarvis)` (oturum geçmişi için) ve `enabled()` (bayrak `understanding.enabled`, varsayılan açık).
- `core/mind/pending.py` — Bekleyen Sorular otoritesi: `open / get_open / resolve`, zaman aşımı, kimlik. Tek kaynak.
- `soul/self_control.apply_change(değişiklik, söz, kaynak)` — kuralı **uygulayan** tek yer. Kesin uygulama korunur
  (eski gerekçe: "kural modele bırakılınca zamanlayıcılar bozuyordu"). Metin ayrıştırmaz.

**Değişen yerler (en az dokunuşla):**
- `mind/approval.py`:
  - `parse` kalkar; yerine `converse(speaker, listener, araç, argümanlar)` gelir. Akış: sor → dinle → Anlama.
  - İş yalnız **kanıtla** yapılır: Anlama, Eray'ın sözünden tam bu işe izin veren kısmı alıntılar; alıntı sözde
    gerçekten geçer; değişiklik ya da koşul istenmemiştir; güven yeterlidir.
  - Diğer her durumda karar Lucy'ye döner. Eray soru sorduysa Lucy kendi sözüyle açıklar ve yeniden sorar. Değişiklik ya
    da koşul istediyse ("önce kopyala", "onu değil şunu") iş yapılmaz; Eray'ın sözü ve anlamı araç sonucuna yazılır ve
    model planı değiştirip yeni yolu kendisi önerir. Belirsizse Lucy sorar.
  - Yeniden sorma sayısı sabit değildir. Konuşma doğal biçimde sürer; Eray konuyu değiştirirse ya da cevap gelmezse iş
    yapılmaz.
  - `describe` düzelir: fare/klavye benzetimini insan diliyle söyler; kod parçası hedef adı olarak okunmaz;
    "Start-Sleep" program başlatma sayılmaz. `why` (neden onay) eklenir.
- `core/brain_exec.py`: onay geri çağrısı `bool` ya da `ApprovalResult` (bool gibi davranır + `note`) döndürebilir.
  Not, ret metnine eklenir. Eski `bool` dönen kod aynen çalışır (geriye uyum).
- `mind/dialog_loop.py`:
  - İki onay noktası (`run_task_with_live_voice` ve `_drain_bg_events`) `approval.converse`'e geçer.
  - `_apply_self_control` aynı imzayla Anlama'yı kullanır:
    - **Ana sesli yol:** Anlama beyin turuyla paralel çalışır, durum değişikliği gelir gelmez uygulanır. Ek gecikme
      yoktur; Lucy'nin cevabı beyinden gelir, hazır cümle yoktur.
    - **Görev sürerken araya giren söz, yazılı mod ve uyanma komutu:** Anlama beklenir (görev arkada sürer). Söz yalnız
      durum değişikliğiyse Lucy kısa, kendi sözüyle cevap verir ya da susar; değilse eski akış sürer.
- `soul/self_control.py`: `interpret` kalıpları ve `_ACK` hazır cümleleri kalkar. `apply(text)` yalnız "her şeyi unut"
  için kalır; o kapı A3'te Anlama'ya taşınır.
- `core/narration.py`: Dilim 0'ın durdurma kalıpları kalkar (`_STRONG_RE`, `_WEAK_RE`, `_MORE_RE`, `_PROMISE_RE`,
  `is_stop_request`, `is_bare_stop`, `handle`, `honor_reply`). Durdurmayı Anlama'nın `anlatim_kapat` değişikliği
  yapar. `core/brain.py` kancası kalkar. Oturum ömrü, açılış temizliği ve `stopped_after` kalır.
- `core/llm_gateway.py` / `core/model_policy.py` / `config/agents.json`: `understand` amacı eklenir (zaman aşımı,
  thinking kapalı, zincir).

**Durum değişikliği türleri (v1):**

| Tür | Uygulayan |
|---|---|
| `sessizlik` (kapsam + şiddet) | `initiative.restrain` + anlatım durur |
| `konusabilirsin` | `initiative.release` |
| `anlatim_kapat` | `narration.stop` |
| `yerinde_dur` / `gezinebilirsin` | otonom hareket kuralı |
| `otur` / `uzan` / `kalk` | duruş + kilit (yalnız "olduğun yerde"; bir yere gitmek hedeftir, kural değildir) |
| `kurallari_kaldir` | kuralları sıfırlar |

**Güvenlik tabanı (kelime yedeği yok):**
- Anlama yoksa ya da güven düşükse onay yok, durum değişikliği yok.
- Eşikler: onay için 0,75, durum değişikliği için 0,6.
- Lucy'ye hitap edilmeyen sözle hiçbir şey yapılmaz.
- Metin modundaki klavye onayı (e/H) açık bir arayüzdür; olduğu gibi kalır.

**Ölçüm:** `tools/understand_eval.py` + `tools/understand_cases.py`.
- Kaynak: loglardan gerçek cümleler. Bugünkü hatalar, 3b ve eski onay ayrıştırıcı testinin cümleleri dahil.
- Etiketler: beklenen karar ve değişiklik.
- Çevrimdışında derlem bütünlüğü denetlenir; `--live` gerçek modelle koşar.
- Kabul: yanlış onay 0, yanlış durum değişikliği 0, doğruluk ≥ %95, p50 ≤ 1,2 sn.

**Testler:**
- Sahte modelle bağlantı ve güvenlik: soru → açıklama + yeniden sorma, asla çalıştırma; model yok → ret; koşul → nota
  yazılır; durum değişikliği → otorite; düşük güven → hiçbir şey.
- Eski testlerin güvenlik niyeti korunur: kalıp testleri ölçüm derlemine taşınır; kural uygulama testleri
  `apply_change` üzerinden sürer.

**Başka kollara etki:**
- Görev Motoru, telefon ve yazılı mod aynı onay ve kural yolundan geçer.
- Router, araç seçimi, hitap ve beden komutları A3'e kadar değişmez.
- Kilitli çekirdek dokunuşları: `core/brain.py` ve `core/brain_exec.py` (C grubu, tam test); `mind/dialog_loop`
  onay/kural noktaları (`run_voice_mode` söz kesme kısmına dokunulmaz).

## 6B. A2 ayrıntılı tasarımı (Eray "A2'ye geç", 2026-11-19)

**Amaç:** "Elraenn GTA 6 videosu aç" → doğru kanal, doğru tür, güncel video. "Onu değil bunu aç" → aynı sekmede açılır,
sekmeler birikmez. "Sekmeyi kapat" → onaysız ve doğrulanmış.

**Kanıt (2026-11-19 denemesi):**
- Eski araç, STT'nin yanlış yazdığı "Elrenin GTA 6" sorgusuyla alaka sıralamasındaki ilk sonucu açtı (başka kanaldan
  fragman klibi).
- Aynı arama yükleme tarihine göre sıralanınca Elraenn'in kendi kanalındaki "GRAND THEFT AUTO VI | BÖLÜM 1/2/3"
  oynanış videoları adaylarda çıkıyor.
- Seçimi kodun değil, anlayan modelin yapması gerekiyor.

**Yeni modüller:**
- `tools/youtube_find.py`:
  - **Adayları** üst bilgiyle döndürür: başlık, kanal, süre, izlenme ve ilk birkaç aday için yükleme tarihi (paralel
    çekilir).
  - Sıralama: `yeni` (yükleme tarihi) ya da `alaka`; isteğe bağlı kanal.
  - **Seçmez.** Lucy, bugünün tarihi ve Eray'ın isteğiyle (kanal, tür, güncellik) kendisi seçer.
  - Ağ hatasında dürüst hata döner.
- `tools/browser_tabs.py`:
  - Lucy'nin açtığı sekmeleri takip eder: URL, beklenen başlık, zaman.
  - `ac(url, nerede=yeni|ayni)`, `kapat()`, `durum()`.
  - **Güvenlik:** klavye kısayolu (Ctrl+L / Ctrl+W) yalnız Lucy'nin sekmesi bir tarayıcı penceresinin aktif sekmesiyse
    (pencere başlığı beklenen başlığı içeriyorsa) ve o pencere öne getirildiyse gönderilir. Aksi halde kısayol
    gönderilmez, dürüstçe söylenir. Başka bir uygulamanın sekmesi asla kapanmaz.
  - **Doğrulama:** başlık değişti mi, pencere hâlâ var mı. Sonuç DOĞRULANDI ya da DOĞRULANAMADI.
  - İşletim sistemi katmanı (pencere listesi, öne getirme, tuşlar, saat) enjekte edilebilir; testler gerçek masaüstüne
    dokunmaz.

**Değişen yerler:**
- `core/brain_tools.py`: `youtube_find`, `browser_tab` şemaları. `open_youtube_latest` "eski" olarak işaretlenir
  (geriye uyum için kalır).
- `core/brain_exec.py`: araç dağıtımı.
- `core/brain_policy.py`: iki araç onaysız `AUTONOMOUS_TOOLS`'a girer (R0/R1).
- `core/tool_policy.py`: iki araç `ALWAYS`'a girer (kelime kuralından bağımsız, her zaman sunulur); "kapat" kuralının
  ipucu sekmeyi uygulamadan ayırır.

**Bilerek yapılmayanlar:**
- PowerShell içindeki fare benzetimi onaysız yapılmıyor. Doğru araçlar varken gereksiz; ham komutun içeriğini güvenle
  sınıflamak ayrı bir iştir.
- Router/`tool_policy` kelime kurallarının kaldırılması A3'te.

**Test:**
- Sahte işletim sistemiyle: aynı sekmede açma; aktif değilse kısayol gönderilmemesi; kapatma doğrulaması; yanlış
  pencereye tuş gitmemesi.
- `youtube_find` sahte yt-dlp çıktısıyla: aday biçimi, seçim yapılmaması, hata.
- Gerçek ağla bir kez duman denemesi (yalnız arama; tarayıcı açılmaz).

## 6C. A3 ayrıntılı tasarımı (Eray: "A3'e geç; canlı deneme bütün yamalardan sonra", 2026-11-19)

**Amaç:** Eray'ın sesli sözü modele ulaşmadan önce kelime kapılarından geçmesin. Kim'e söylendiği, cevap bekleyip
beklemediği, uyku/kapanma/durdurma istekleri, hızlı işler (medya, ses, uygulama, beden hareketi) ve görev sürerken araya
giren söz **anlamla** karara bağlansın.

**A3a — sözün kararı Anlama'dan:**
- **Şema v2** (`core/understanding/schema.py`):
  - `cevap_gerekir` alanı eklenir ("hı hı", "tamam" gibi geri bildirimde false).
  - Durum türlerine `uyu`, `programi_kapat`, `durdur`, `beklet`, `devam_et` eklenir.
  - `hizli_eylem` eklenir: Lucy'nin hemen yapabildiği işler listesi (`medya_sonraki`, `medya_onceki`,
    `medya_oynat_duraklat`, `ses_ac`, `ses_kis`, `uygulama_ac`, `beden`). Beden hareketleri `core/lucy_presence`
    kataloğundan gelir: takla, zıpla, dans, el salla…
  - Listeden seçimi anlayan model yapar; liste bir arayüzdür. Bilinmeyen ad kabul edilmez.
- **`core/understanding/turn.py`** (yeni; saf karar fonksiyonları + hızlı işin uygulanması):
  - `decide_turn(anlam)`: cevap ver / yok say (başkasına) / geri bildirim / uyu / kapan / hızlı iş.
  - `decide_interruption(anlam, duraklatıldı)`: sürdür / duraklat / devam / durdur / yeni istek / durum cevabı /
    hızlı iş.
  - `run_quick(anlam)`: mevcut fonksiyonlarla uygular (`media_control`, güvenli listeyle `open_target`, beden eylemi)
    ve sonucu doğrular. Lucy cevabı kendi sözüyle verir.
  - Anlama yoksa → "cevap ver"; beyin sözü kendisi anlar. Kelime yedeği yoktur.
- **`mind/dialog_loop.run_voice_mode`:**
  - Kaldırılan kelime kapıları: `EXIT_PHRASES`, `SLEEP_PHRASES`, `BARE_STOP_RE`, `is_ack`, `reason_not_for_jarvis`,
    `dispatch_action`, `fast_lane` + `veto_gate`, `try_fast_reflex`.
  - Kalanlar: dolgu süzgeci (biçim), STT güven teyidi (sinyal), telefon/klavye kaynağı.
  - **Gecikme:**
    - Sohbet şeridinde tur Anlama'yla paralel başlar; ilk cümle söylenmeden önce karar beklenir (en fazla 3 sn). Karar
      "cevap verme" ise tur sessizce iptal edilir.
    - Araçlı şeritte araç çalışmadan önce karar beklenir. Başkasına söylenen söz bir iş yaptıramaz.
    - Lucy'nin yarım kalmış cevabı varsa (söz kesildi) tur başlamadan karar beklenir: geri bildirimse cevap kaldığı
      yerden sürer.
  - Görev sürerken araya giren söz: `PAUSE_RE`/`RESUME_RE`/`STOP_RE`/`is_ack`/`is_for_jarvis`/`is_command` yerine
    Anlama + `decide_interruption`. Görev arkada sürer, beklemek güvenlidir.
  - Ses kesme (söz kesme) akustik refleks olarak aynen kalır.
- **Kapsam dışı (bilerek):**
  - Yazılı mod klavye komutları açık bir arayüzdür, aynen kalır.
  - `stt_needs_confirm` güven sinyali kalır.
  - Modüller (`fast_lane`, `veto_gate`, `fast_reflex`, `addressee`) dosya olarak kalır; sesli yolda kullanılmaz.
    Başka kullanıcıları için A3b'de değerlendirilir.

**A3a durumu (2026-11-19 gece):** uygulandı.
- Ölçüm: 73 vaka, son koşu doğruluk 1,00, tehlikeli karar 0.
- Testler: `tests/understanding_turn_test.py` (42 kontrol); tam test 75 PASS.
- Canlı sesli denenmedi.

**A3b — araç seçimi Anlama'dan:** router + `fast_lane` + `tool_policy` kelime kuralları yerine Anlama'nın hedefleri
araç kataloğuyla eşlenir. Beyin akışına (C grubu) dokunur. Eray canlı denemeyi bütün yamaların sonuna aldığı için
A3a'nın canlı ölçümü beklenmeden yapılır; ayrıntı §6D.

**Ölçüm:** derleme şu vakalar eklenir:
- başkasına söylenen söz,
- geri bildirim,
- uyku ve kapanma,
- durdurma ve bekletme,
- medya, ses, uygulama ve beden hızlı işleri,
- olumsuz örnekler ("dans etmeyi severim", "sesini seviyorum").

Kapı: yanlış hızlı iş = 0, yanlış kapanma = 0.

**Kilitli çekirdek:** `run_voice_mode` (B grubu). Söz kesme kısmına dokunulmaz; tam test + canlı kontrol maddeleri
yazılır.

## 6D. A3b ayrıntılı tasarımı — araç seçimi Anlama'dan (2026-11-19 gece)

**Amaç:** Eray'ın sözüne hangi şeritte (sohbet / araç / iş yönetimi) ve hangi araçlarla karşılık verileceğine anlam
karar versin. Bugün bu kararı üç kelime sistemi veriyor:
- `fast_lane.classify`: fiil kalıbı ("kod", "ekran", "kapat" geçen her cümle komut sayılıyor).
- Router: Groq/Gemini JSON çağrısı, kalıp yedekli; 17:31–17:37'de sohbet cümleleri bu yüzden `COMPUTER_TASK` oldu ve
  tur başına 10–22k token gitti.
- `tool_policy` kuralları: "videoyu kapat" → `close_app` kuralı → sekme aracı sunulmadı.

**Şema v3:**
- `Hedef.yetenek`: Lucy'nin yetenek kataloğundan bir aile. Katalog bir arayüzdür; bilinmeyen ad kabul edilmez.
  Aileler: `video`, `sekme`, `uygulama`, `medya`, `ekran`, `anlatim`, `dosya`, `silme`, `geri_getirme`, `web`,
  `tarayici`, `zamanlama`, `is_yonetimi`, `arka_plan`, `bellek`, `sistem`, `diger`.
- `Hedef.guncel`: Eray en yeni ya da güncel olanı istiyor.

**`core/understanding/capabilities.py` (yeni) — yetenek kataloğu:**
- Her ailenin dört parçası vardır:
  - tanımı (anlama istemine buradan girer),
  - şeridi (araç / sohbet / yönetim),
  - araçları,
  - kullanım ipucu (`tool_policy` kurallarındaki ipuçları buraya taşınır).
- Çekirdek araç kümesi (`ALWAYS`) buraya taşınır; `tool_policy` onu buradan okur.
- `plan_for(anlam)` şunları çıkarır:
  - şerit,
  - sunulacak araçlar: çekirdek + ailelerin araçları; `sistem` ya da `diger` varsa tüm araçlar (model seçer),
  - ipucu,
  - ön çalıştırma: tek video hedefi varsa `youtube_find` adayları.
- Söz Lucy'ye değilse ya da yalnız geri bildirimse (`decide_turn`) şerit sohbettir: başkasına söylenen söz iş
  yaptıramaz.
- Yeni bir yetenek eklemek = kataloğa bir aile ya da var olan aileye araç eklemek. CU-1 yetenek kataloğu bunun
  üzerine kurulur.

**Şerit kararı (gecikme eklemeden):**
- Anlama, söz duyulur duyulmaz başlar (A3a). Beyin turu da hemen başlar.
  - Anlam hazırsa şerit doğrudan ondan çıkar.
  - Hazır değilse tur spekülatif olarak sohbet şeridinde akar.
- Anlam gelince:
  - **Araç ya da iş yönetimi gerekiyorsa:** sohbet akışı hiçbir cümle söylenmeden kesilir ve aynı tur araç şeridine
    geçer. Bu, bugünkü "araçsız eylem iddiası → araç şeridi" geçişiyle aynı yoldur. Söz geçmişe bir kez yazılır, ruh
    hâli bir kez işlenir.
  - **Sohbetse:** akış hiç beklemeden sürer. Sohbet turunda ek gecikme yoktur.
- Anlam 3 sn içinde gelmezse sohbet sürer; araçsız eylem iddiası kapısı güvenlik tabanı olarak kalır.
- Yazılı yolda (akış yok) anlam en fazla 4 sn beklenir.
- **Tek otorite:** şerit `TurnPlan`'dır (beyin). Ses döngüsü şeridi beyinden `on_lane` geri çağrısıyla öğrenir.
  - Tur cevap gerektirmiyorsa (başkasına söylendi, geri bildirim, hızlı iş, uyku…) `on_lane` turu iptal eder.
  - Böylece başkasına söylenen sözle hiçbir araç çalışmaz; hızlı iş de iki kez yapılmaz (A3a'nın araçtan önceki
    kapısı buraya taşınır).
- Router çağrısı sesli ve yazılı yolda kalkar. Tur başına bir model çağrısı azalır; Groq JSON hataları biter.
- Telefon/klavye sözleri de anlam kutusuyla gelir: şerit ve araç anlamdan, ama hitap kararı uygulanmaz.

**Kalan (bilerek; sonraki dilimler):**
- `commitments.is_followup`: Lucy netleştirme sorduysa kısa cevap işin devamıdır. Durum tabanlıdır; Bekleyen
  Sorular'la birleşmesi Görev Motoru S5'te.
- `_REPEAT_RE` ("ne dedin") ve `_confirm_heard`'ün evet/hayır listeleri: A3c.
- Arka plan görevleri (Lucy'nin kendi görev metni) `tool_policy`'yi kullanmaya devam eder. Anlatım işi A5'te arkadaş
  motoruna taşınınca kalkar.
- `fast_lane`, `router`, `tool_policy` modülleri dosya olarak kalır; Eray'ın sözü için kullanılmaz. Silinmeleri
  kullanıcıları bitince ayrı bir iştir.

**Büyük iş şablonu:**
- **Okur:** `core/understanding` (Anlam), `TurnPlan`, araç tanımları. **Yazar:** `TurnPlan` (şerit).
- **Bayrak:** `understanding.enabled`. Kapalıysa anlam yoktur; tur sohbet şeridinde akar, araçsız eylem iddiası araç
  şeridine geçirir. Kelime yönlendiricisine dönüş yoktur.
- **Olay:** yeni olay yok. **Risk:** R0 (karar katmanı); araçların kendi risk katmanları ve izin yolu aynen kalır.
- **Test:** `tests/understanding_lane_test.py` ve `understand_eval` şerit vakaları. Geri alma: tek commit.
- **ADR-035:**
  - (1) "Bu kod yazıyorum" araç şeridine düşmez; "videoyu kapat" sekme aracıyla yapılır.
  - (2) Yalnız altyapı değil: router kalkar, anlama zaten var.
  - (3) Gerekli: §1.1 #11.
  - (4) Daha sade yol yok: anlamı ikinci kez çıkarmamak için aynı Anlam kullanılır.
  - (5) Eray'ın deneyimi: komutlarda yanlış araç ve gereksiz onay azalır; sohbette Lucy daha hızlı ve dağılmadan
    cevap verir.
- **Kilitli çekirdek:**
  - `core/brain.py` (C grubu) ve `run_voice_mode` (B grubu): tam test + canlı kontrol maddeleri.
  - Söz kesme (barge-in) kısmına dokunulmaz.

**A3b durumu (2026-11-19 gece):** uygulandı.
- Ölçüm: 94 vaka; son koşu doğruluk 1,00, yanlış şerit 0.
- Testler: `tests/understanding_lane_test.py` (85 kontrol), `understanding_turn_test` (45); tam test 76 PASS.
- Canlı sesli denenmedi.

**A3c — kalan kelime yolları (ayrıntı §6E):**
- `_REPEAT_RE` ("ne dedin") → hızlı iş `tekrarla`.
- `_confirm_heard` evet/hayır listeleri → teyit cevabı Anlama'dan.
- `commitments` iptal kalıbı ve `is_followup` → Bekleyen Sorular.
- Ruh hâli tetik kalıpları (hakaret/övgü/özür) → `soul/affect`, Anlama'nın `ton`'u.
- "Her şeyi unut" → Anlama + R2 konuşmalı onay.
- Lucy'nin kendi metinleri (arka plan görevi, düzeltme turu) `tool_policy`'yi kullanmaya devam eder; anlatım işi A5'te
  kalkınca yeniden değerlendirilir.

## 6E. A3c ayrıntılı tasarımı — kalan kelime yolları (Eray: "A3c'ye geç", 2026-11-19 gece)

**Amaç:** Eray'ın sözünü hâlâ kelimeyle yorumlayan son beş yolu Anlama'ya taşımak. Bunlardan ikisi hazır cümleyle
konuşuyor, biri geri alınamaz bir işi kelimeyle yapıyor.

**Şema v4:**
- `HIZLI_EYLEMLER` += `tekrarla`: Lucy son söylediğini aynen tekrar eder ("ne dedin", "duyamadım").
- `DURUM_TURLERI` += `vazgec`: Eray Lucy'nin açık ya da bekleyen bir işinden vazgeçiyor.
- `YETENEKLER` += `unutma`: Lucy'nin bütün belleğini kalıcı olarak silmek.
- `Anlam.tutum`: Eray'ın Lucy'ye tutumu. Liste; her öğe `tur` (`hakaret`, `kucumseme`, `sevgi`, `ozur`,
  `tesekkur`, `saka`, `ayrilma`, `yorgunluk`) + `siddet` (özürde samimiyet). Duygu motorunun girdi arayüzüdür;
  sayısal motor aynen kalır.
- Bağlam: duyma güveni düşükse `duyma` satırı eklenir ("kelimeler yanlış duyulmuş olabilir").

**1) "Ne dedin" → hızlı iş `tekrarla`.**
- Beyindeki `_REPEAT_RE` kalkar.
- Ses döngüsü Lucy'nin son cevabını aynen söyler (beyin turu yok, ~1,5 sn).
- Telefon/yazılı yolda beyin kendisi tekrarlar.

**2) Duyma teyidi → anlamayla netleştirme.**
- Kalkanlar:
  - `stt_needs_confirm`'ün komut kalıbı (`is_command`),
  - `_confirm_heard`'ün evet/hayır listeleri,
  - hazır "Şunu mu dedin" cümlesi.
- STT güveni bir sinyal olarak anlama bağlamına girer.
- Yeni karar: `decide_turn` → `netlestir`. Koşul: söz bir iş istiyor (hedef ya da hızlı iş), anlama emin değil
  (güven < 0,7) ve sorulacak bir şey yazmış.
  - Lucy kendi sözüyle sorar.
  - Soru Bekleyen Sorular'a açılır (`netlestirme`); Eray'ın cevabı bu bağlamla anlaşılır.
  - İş yapılmaz. Bu, `CLAUDE.md`'deki "anlaşılamayan sözde iş yapılmaz; Lucy sorar" kuralının uygulamasıdır.

**3) Vazgeçme ve netleştirme cevabı → Anlama + Bekleyen Sorular.**
- Kalkanlar: `commitments._CANCEL_RE`, `note_user` ve `is_followup`'ın kelime/uzunluk kuralı.
- `vazgec` değişikliği son açık işi kapatır. Görev sürerken `durdur` gibi davranır; yeni bir hedef de varsa yeni
  istektir.
- Lucy bir iş için netleştirme sorduğunda (`on_turn_done` → "netleştirme bekliyor") soru Bekleyen Sorular'a
  açılır.
  - Anlam bu soruya cevap veriyorsa tur işin devamıdır (araç şeridi; hedef + Eray'ın bilgisi).
  - Soru cevaplanınca kapanır.

**4) Duygu tetikleri → `tutum`.**
- Kalkanlar: `mood._analyze`'ın altı kelime sözlüğü, `apology_quality`, `appraisal`'ın ayrılma ve yorgunluk
  kalıpları, `repair_loop.is_repair_attempt`.
- Bunların yerine Anlama'nın `tutum` listesi; tek yazma kapısı `soul/affect.appraise(AffectEvent(meta={"tutum": …}))`.
- Sayısal etkiler aynıdır; yalnız tetiği kim söylüyor değişir.
- Örnek kazanımlar:
  - "Sus artık" bir susma isteğidir, hakaret sayılmaz.
  - "Canım sıkıldı" sevgi sayılmaz.
  - Kalıpta olmayan hakaret ya da özür de anlaşılır.
- Duygu, anlam gelince (~1,5 sn) uygulanır.
  - Bilinen bedel: o turun ilk cevabının istemindeki duygu bloğu bir tur eski kalabilir. Model sözü zaten okuyor.
  - Ses ve avatar ifadesi söz söylenirken günceldir.
- Anlam yoksa sözden duygu çıkarılmaz; kelime yedeği yoktur.
- Anlam kutusu olmayan eski çağıranlar (testler, ölçüm aracı) kelime yolunu kullanmaya devam eder; canlı yolda
  kullanılmaz.

**5) "Her şeyi unut" → araç + onay konuşması.**
- Kalkanlar:
  - `retention.handle_command`: kelimeyle tetik + kelimeyle onay + hazır cümleler,
  - `self_control.apply`,
  - `_handle_forget`.
- Yerine `forget_all_memory` aracı (aile `unutma`).
  - Risk R4: geri alınamaz. Her zaman onay ister.
  - Onay mevcut konuşmalı onaydan geçer: kanıt alıntısı + bağımsız denetçi.
  - Sonuç doğrulanmış sayılarla döner; Lucy kendi sözüyle söyler.

**Büyük iş şablonu:**
- **Okur:** Anlam, Bekleyen Sorular, görev defteri.
- **Yazar:**
  - duygu (yalnız `affect.appraise`),
  - görev defteri (`commitments`),
  - Bekleyen Sorular,
  - bellek: yalnız onaylı araçla.
- **Bayrak:** `understanding.enabled`.
- **Olay:** yeni olay yok (`AFFECT_CHANGED` aynen).
- **Risk:**
  - R0: karar ve duygu.
  - R4: unutma; onay zorunlu, kanıt + denetçi.
- **Test ve geri alma:**
  - Test: `tests/understanding_a3c_test.py`, `understand_eval` vakaları.
  - Geri alma: tek commit.
- **ADR-035:**
  - Lucy "sus artık"a küsmez.
  - Duymadığını kendi sözüyle sorar.
  - "Boşver" dediğinde işi gerçekten bırakır.
  - Belleğini silmeden önce gerçekten anlaşıldığından emin olur.
- **Kilitli çekirdek:** `core/brain.py` (C) ve `run_voice_mode` (B). Tam test + canlı kontrol maddeleri.

**A3c durumu (2026-11-20 gece):** uygulandı.
- Ölçüm: 109 vaka; son koşu doğruluk 1,00, yanlış kırgınlık 0.
- Testler: `tests/understanding_a3c_test.py` (46 kontrol); tam test 77 PASS.
- Canlı sesli denenmedi.
- Bilerek kalan kelime yolları:
  - Lucy'nin kendi metinleri (arka plan görevi, düzeltme turu: `tool_policy`, `fast_lane`).
  - Anlam kutusu olmayan eski çağıranlarda duygu kelime yolu.
  - Lucy'nin KENDİ cevabını sınıflayan kalıplar (`claims`, görev defterinin soru/söz kalıpları): Eray'ın sözü
    değil, Lucy'nin çıktısı; yapısal eylem iddiası A6/M6 ile.

## 6F. A4 ayrıntılı tasarımı — Ekran Durumu (Eray: "A4'e geç … bitirene kadar", 2026-11-20)

**Amaç:** Lucy ekranda ne olduğunu ≤1–2 sn gecikmeyle bilsin. Eski bir gözlemi "şimdi" diye söylemesin, bilmediğini
"yok" diye söylemesin. Kök nedenler `docs/PLAN_BIRLIKTE_IZLEME_2026-11-19.md` §1-B'de (B1–B7):
- Algı zihne akmıyor.
- "Bilinmiyor" ile "yok" karışıyor.
- Taze kare yok.
- Başlık değişimi kullanılmıyor.
- Bağlam kırpılıyor.
- Yalnız ana monitör görülüyor.
- `watching` düşüp kalkıyor.

**A4a — Ekran Durumu otoritesi `perception/screen_state.py`:**
- **Tek yazar:** Omni tick'i (1 Hz). Okuyan herkes `snapshot()` / `prompt_line()` kullanır; kopya yok.
- **Kanallar** (hepsi 0 token):
  - ön plan başlığı,
  - iki monitörde görünen pencereler,
  - sistem sesi düzeyi (Omni'nin paylaşılan kaydedicisi),
  - Windows medya oturumu (SMTC; `winsdk`, Eray onaylı; ayrı yoklayıcı iş parçacığı, ~1,5 sn).
- **Sayfa:** pencere başlığından biçim okuması: `youtube_ana` | `youtube` (video/arama sayfası) | `medya` (diğer
  medya sitesi/oynatıcı) | `diger`. Medya penceresi yalnız ön planda değil, görünen herhangi bir monitörde aranır.
- **Medya durumu:** `oynuyor` | `duraklatildi` | `bilinmiyor` | `gorunmuyor`, kanıtıyla birlikte.
  - SMTC varsa onun durumu.
  - Yoksa medya başlığı + son 3 sn'de ses → `oynuyor`.
  - Başlık var, ses yok → `bilinmiyor` ("duraklatılmış ya da sessizde olabilir").
  - Hiçbiri yok → `gorunmuyor`.
  - Asla "medya oturumu yok = video yok" denmez (B2).
- **Sürüm:** `version` her anlamlı değişimde, `page_version` sayfa/başlık değişiminde artar.
- **Olay:** `screen.state` (yeni). Türler: `page_changed`, `title_changed`, `playback_started`, `playback_paused`.
- **Görülen sahne:** `visual = {metin, ts, page_version}`. Eski `tools/video._vision`, `_media_cache` ve
  `attention.last_scene` okuyucuları buradan okur.

**A4b — Tüketiciler:**
- Bilinç bağlamına ayrı bir bölüm girer ve **kırpılmaz** (`_fit_budget` korumasında): "Ekranda şu an (N sn önce
  doğrulandı): …".
  - İçerik: ön plan, monitörler, sayfa, medya durumu + kanıt, görülen sahne + yaşı.
  - Kural: "ekranla ilgili cevapta bu satır geçmişteki eski gözlemi ezer".
- Bilinç bloğundaki ham "Ortam" sözlüğü kalkar (kopya).
- `tools/video._media_line` ve `watch_context` Ekran Durumu'ndan okur. PowerShell'le medya sorgusu ve 45 sn
  önbellek kalkar.
- Medya besleyicisi (`watching`) iki monitördeki medya penceresini ve SMTC'yi kanıt sayar (B7).

**A4c — Tazelik bekçisi:**
- `voice_gate.say(screen_version=…)`: söz üretilip seslendirilmeden hemen önce sayfa/başlık değiştiyse söz atılır
  (`bayat`).
- İzleme tepkileri sahnenin yakalandığı anın `page_version`'ını taşır (`SCENE_OBSERVED` yükü).

**A4d — Değişimde net görme:**
- `page_changed` / `playback_started` olayında arka plandaki "screen-vision" işçisi çalışır:
  - en yeni kareyi ana monitörden değil, medya ya da ön plan penceresinin kendisinden alır (iki monitör; pencere
    dikdörtgeni, ≤1280 px),
  - hızlı görme çağrısı yapar (≤160 token, "ne görüyorsun + okunabilen yazılar"),
  - sonucu `visual`'a yazar.
- İzlerken sahne değişirse en geç 12 sn'de bir tazelenir.
- Bağlantı: kaçak döngü sigortası (`llm_gateway.fuse_check`, `vision` amacı). Bütçe tavanı yok.

**A4e — İzlerken daha hızlı duyma:**
- Birlikte izlerken ses parçası 14 sn yerine 6 sn olur ve 0,8 sn örtüşür.
- Silero VAD (`faster_whisper.vad`, kurulu) konuşma olmayan parçayı STT'ye göndermez; konuşma bölümünü kırpar.
- Medya `oynuyor` olunca dinleme kendiliğinden başlar (yalnız sistem sesi; mikrofon değil). Böylece duyma gecikmesi
  ~14 sn'den ~6 sn'ye iner.

**Büyük iş şablonu:**
- **Okur:** pencereler, ses düzeyi, SMTC, Omni kareleri.
- **Yazar:** Ekran Durumu (tek yazar Omni), `activity` (medya kanıtı), konuşma (yalnız VoiceGate).
- **Bayraklar:** `screen.state_enabled` (varsayılan açık), `screen.vision_on_change`, `watch.chunk_sec`.
- **Olay:** `screen.state`.
- **Risk:** R0 (yerel algı); dışa giden yalnız görme/STT çağrısı (mevcut sağlayıcılar).
- **Test:** `tests/screen_state_test.py`. Geri alma: bayrak.
- **ADR-035:**
  - (1) Lucy videoya tıklandığını ≤2 sn'de bilir; "medya oturumu yok"u "video yok" sanmaz; ikinci monitörü görür.
  - (2) Yeni altyapı tek modül; mevcut Omni/VoiceGate kullanılır.
  - (3) Gerekli: §1-B.
  - (4) Daha sade yol yok.
  - (5) Eray'ın deneyimi: "ne izliyoruz?" sorusuna doğru ve taze cevap.
- **Kilitli çekirdek:**
  - `core/brain.py` (C): yalnız korumalı bağlam satırı.
  - `core/mind/voice_gate.py` (B): tazelik parametresi.
  - Tam test + canlı kontrol maddeleri.

**A4 durumu (2026-11-20):** uygulandı.
- `tests/screen_state_test.py`: 54 kontrol. 17:32–17:34 olay dizisi yeniden oynatıldı: başlık değişince ≤1 sn'de
  sayfa değişimi biliniyor, "ana sayfa" sözü bayat sayılıp atılıyor.
- Gerçek masaüstü:
  - SMTC Opera GX oturumunu okudu.
  - İki monitör doğru göründü.
  - Pencere bakışı ~6 sn'de doğru içerik okudu.
- **Bilinen:** ayrıntılı görsel bakış ~6 sn (1–2 sn hedefinin üstünde). Sayfa, başlık ve medya durumu ≤1 sn.
  Hızlandırma A6 model ölçümünde (daha hızlı görme modeli / daha küçük kırpım).
- Bilerek kapsam dışı:
  - Omni'nin kare halkası hâlâ ana monitörden (ilginçlik skoru için); ikinci monitör bakışta pencere kırpımıyla
    görülür.
  - Sohbet geçmişindeki eski ekran gözlemlerine "[N sn önce]" damgası A5'te arkadaş motoruyla birlikte.

## 7. Benim aldığım kararlar (Eray düzeltebilir)

- Anlama ayrı, hızlı ve yapısal bir çağrıdır. Ana sohbet çağrısına gömülmez. Nedeni: onay ve durdurma ana turu
  beklemeden karar vermeli ve sonucu test edilebilir olmalı.
- Ses kesme (barge-in) akustik refleks olarak kalır. Konuşurken "dur" demek anında susturur; bu bir kelime kararı değil,
  ses sinyalidir. Ardından ne yapılacağı Anlama'dan gelir.
- Model ulaşılamazsa eylem yapılmaz. Bu bir güvenlik tabanıdır; kelime yedeği konmaz.
- `claims` kapısı (Lucy'nin kendi uydurma eylem iddiası) yapısal karar çıktısı gelene kadar güvenlik tabanı olarak kalır.
- Kilitli çekirdek dokunuşları:
  - `mind/dialog_loop.run_voice_mode` kapı zinciri (B grubu; söz kesme davranışı korunur),
  - `core/mind/voice_gate.py` (B grubu),
  - `core/brain*.py` (C grubu).

  Her biri tam test koşusu ve yazılı canlı kontrol maddesiyle yapılır.

---

## 8. Ana beyin: DeepSeek → Claude Sonnet 5.5 değerlendirmesi (Eray sorusu, 2026-11-19)

**Kaynak:** Anthropic'in güncel model tablosu (Claude API başvuru belgesi, 2026-11-03 önbelleği) ve
`data/usage.json`'daki gerçek kullanım. Kalite üstünlükleri genel model özellikleridir. **Lucy için gerçek fark A1b
ölçümüyle Eray'ın cümlelerinde doğrulanır;** önceden kesin söylenmez.

**Bugün:**
- Ana sohbet `deepseek-chat`, yardımcı işler `deepseek-flash`.
- Görme ayrı bir model (qwen3-vl / Gemini), niyet ayrımı Groq.
- Lucy'nin beyni üç-dört ayrı modelin parçalarından oluşuyor.

| Konu | DeepSeek (bugün) | Claude Sonnet 5.5 |
|---|---|---|
| Fiyat (1M token) | giriş 0,15 $, çıkış 0,6 $, önbellek 0,003 $ | giriş 2 $, çıkış 10 $, önbellek okuma 0,10 $ |
| Gerçek günlük maliyet (19 Kasım hacmiyle) | 0,17 $ | ≈ 2,5 $ (hesap: 0,81M önbelleksiz giriş + 2,53M önbellek + 0,067M çıkış). Anlatım döngüsü kalktığı için tipik gün ≈ 1–1,5 $. Türkçe token sayısı farklı olabilir; ölçülecek |
| Bağlam | sınırlı; bugün 9k karakterlik dinamik bütçe | 1M token + sunucu tarafı özetleme (compaction) |
| Görme | ayrı, ucuz model (512 px, tek cümle) | **aynı beyin görür**; ekranı konuşan model anlar |
| Bilgisayar kullanımı | yok; ham PowerShell tıklaması | resmî bilgisayar kullanım aracı (`computer_toolset_20260801`): ekran görüntüsüyle fare ve klavye |
| Güncel bilgi | yok (eğitim bilgisi) | sunucu tarafı web arama/getirme araçları (tarihli, filtreli) |
| Yapısal çıktı | JSON modu; Groq'ta "Failed to generate JSON" hataları | `output_config.format` ile şemaya **garantili** uyum; `strict` araç şemaları |
| Düşünme | açık/kapalı | uyarlamalı düşünme + `effort` (sohbette low, planlamada high) |
| Önbellek ve dinamik durum | önek önbelleği; bilinç bloğu her turda değiştiği için önbellek kaçıyor | önbellek + **konuşma ortası sistem mesajı**: ekran/duygu güncellemesi önbelleği bozmadan eklenir |
| API farkları | OpenAI uyumlu | assistant prefill yok; zorunlu `tool_choice` yok (`auto` + `strict`); varsayılan dışı `temperature` 400 verir; düşünme blokları geri gönderilmeli → **yerel bağdaştırıcı şart** (M3) |

### Kullanıcı deneyimine olası artılar
- **Anlama:** Bugünkü hataların türünü (soru içinde "onay", olumsuzlanmış alıntı, koşullu onay, şaka/ironi, "onu değil
  bunu") güçlü modeller genelde daha iyi ayırır. Bu, Anlama ilkesinin en çok ihtiyaç duyduğu şey.
- **Tek beyin:** Ekranı gören, videoyu anlayan, konuşan ve bilgisayarı kullanan aynı model olur. "Hâlâ ana sayfadasın"
  türü kopukluklar azalır (A4/A5 sadeleşir).
- **Bilgisayar kullanımı:** sekme kapatma, doğru videoya tıklama, pencere işleri görerek ve doğrulayarak yapılır
  (A2, CU-1…7 hızlanır).
- **Güncel dünya:** "GTA 6 bugün çıktı, bugünkü oynanış videosu" gibi istekleri web aramasıyla doğrular.
- **Görev Motoru:** "Basit bir satranç oyunu yap" gibi uzun işlerde daha güçlü kodlama ve ajan davranışı.
- **Daha az sahte iddia ve uydurma** beklenir; yine de doğrulayıcılar kalır (komut başarı kanıtı değildir).

### Olası eksiler ve riskler
- **Maliyet:** ~10–15 kat (günde ~1–2,5 $). Eray'ın kararı "maliyet tavanı yok" ama fark açık olmalı.
- **Gecikme:** Sesli sohbette ilk sesin süresi (bugün p50 ~4,1 sn) kötüleşebilir. Sohbette düşük `effort` ya da
  düşünme kapalı (`between_tools`) gerekir. **Ölçülmeden karar verilmez.**
- **Kişilik:** İstemler DeepSeek'e göre ayarlandı. Claude daha kibar, daha "asistan" bir tona kayabilir; persona istemi
  ve canlılık ölçümüyle (`tools/liveliness.py`) ayarlanmalı. Flört ve sevgiyle zorbalık genelde sorun olmaz; açık
  cinsel içerik ve bazı hassas alanlarda model geri çekilir (`refusal`). Bunun için yedek model (`fallbacks`) ve dürüst
  davranış gerekir.
- **Bağımlılık:** Tek sağlayıcıya kilitlenme riski. M1–M6 (rol tabanlı çağrı, bağdaştırıcılar, ölçüm) bunu önler;
  DeepSeek yedek olarak kalır.
- **Kurulum:** Anthropic API anahtarı ve `anthropic` paketi gerekir (şu an ikisi de yok).

### Gelecekte Sonnet (ve aile) ile daha iyi neler yapılabilir
1. **Görerek bilgisayar kullanan Lucy:** bilgisayar kullanım aracı + Ekran Durumu → "şu sekmeyi kapat", "ayarlardan
   koyu moda geç", "şu hatayı oku ve düzelt" görsel doğrulamayla (ADR-040 CU izinin tamamı).
2. **Gerçek birlikte izleme:** kareler + ses dökümü aynı beyne gider; Lucy sahneyi ve konuşmayı birlikte anlar,
   zamanında ve isabetli tepki verir (A5).
3. **Kendi etkinliği:** Lucy ilgisini web aramasıyla araştırır, video seçer, izler, düşünür, paylaşır (Yaşam Döngüsü v1,
   ADR-037).
4. **Uzun bellek ve süreklilik:** 1M bağlam + özetleme + bellek aracı → günler süren konuşma ve proje bağlamı.
5. **Rol ayrımı:** hızlı anlama ve canlı tepkiler için Claude Haiku 5.5 (0,10 $ / 0,50 $), ana sohbet Sonnet 5.5, zor
   planlama ve kendini geliştirme Opus 5.5. Hepsi geçit rolleriyle (M1) yönetilir; kodda model adı yazılmaz.
6. **Yapan–değerlendiren ayrımı:** "advisor" aracı (Sonnet yapar, Opus danışmanlık eder) ile kritik kararlarda ikinci
   görüş (vizyon §15).

### Öneri
- Körlemesine geçiş yok. **A1b'de ölçerek seçilir:** aynı gerçek cümlelerde DeepSeek ile Sonnet 5.5 karşılaştırılır
  (anlama, üslup, araç başarısı, gecikme, maliyet). Anlama rolü için Haiku 5.5 de denenir.
- Sonuca göre rol rol geçilir (önce anlama, sonra ana sohbet). DeepSeek yedekte kalır.
- Bunun için Eray'ın bir Anthropic API anahtarı alması ve `anthropic` paketinin kurulmasına onay vermesi gerekir.
