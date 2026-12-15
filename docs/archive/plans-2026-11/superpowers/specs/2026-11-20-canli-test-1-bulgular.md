# Canlı test 1 (ADR-046 sonrası ilk canlı test) — bulgular, kök nedenler, düzeltme tasarımı

> Tarih: 2026-11-20 akşam. Oturum: `logs/system.log` 20:00:34 – 20:23 (üç açılış: 20:00:34, 20:01:21, 20:02:15).
> Beyin: DeepSeek bakiyesi bitik (402) → OpenRouter / Groq yedekleri. `kirmizi_cizgi.v1` ve `ozerklik.enabled`
> tanımsız/kapalı → ESKİ onay yolu etkin. `canlilik.v1` açık.
> Eray kararı (2026-11-20 gece): "tam yetki — soru sorma, onay bekleme, durma; yüzeysel/yarım iş bırakma".
> Bu belge bir dilimin (CT1) tasarımıdır; plan `docs/superpowers/plans/2026-11-20-ct1-canli-test-duzeltmeleri.md`.

## Eray'ın geri bildirimi (özet, kendi sözleriyle anlamı)

1. İlk açılışta "çok boş", "aşırı edebiyat" yaptı; kapatıp açınca bazen çok konuşuyor; arada durduk yere "uzatma artık" diyor.
2. Sohbet: başarılı (yüzeysel).
3. "Video aç" → açtım dedi, ama ekranda **yaş doğrulama** çıktı, fark etmedi, "açtım şu videoyu" dedi.
4. Susma çalıştı ama **çok geç tepki** veriyor.
5. Araştır + not al: yapacaklarını tuhaf bir dille anlatmaya başladı, yapmadı; "niye yapmıyorsun" deyince "bekle dedin" dedi;
   tekrar söyleyince yaptı. Not almak için **gereksiz onay** istedi; onay sorarken **dosya adını/içeriği baştan sona okuyor**;
   onay sırasında ek istek eklenemiyor ("onaylıyorum, Opera'yı kapat" → yalnız onay alındı, Opera isteği düştü).
6. Küslük: çok iyi ("bir daha dersen notu kafana fırlatırım").
7. İrade: henüz bir isteği olmadı (gözlenemedi).
8. Ekran: çalıştı.
9. Kıskançlık: AI pencerelerini kıskanmasına gerek yok (Lucy onlara benzemiyor); ama **Eray'ın yaptığı şeye bağlı olarak**
   arada "ben yetmiyor muyum" diye trip atabilir — geliştirilebilir.
10. Basit Opera kapatma için PowerShell'e girip **onay istedi**; bazı işler çok uzun sürüyor.
11. Kendi kendine hareket etmek için Eray'ın **yokluğunu beklemek zorunda değil**; ağır iş yapmıyorken iki monitörde de ya
    da sol monitör boşken takılabilir — **her zaman etrafta**.

## Kök nedenler (kayıtlardan)

### B1 — İkinci, bağlamsız bir "Lucy" sesi (bulgu 1, 5, 10)
`core/live_voice.py` olay tepkileri (açılış selamı, onay sonrası "başlıyorum", ekrana bakarken bekleme cümlesi, uyanma,
bekletme) ayrı bir istemle (`persona.live_system()`), **konuşma geçmişi, iş defteri, ekran ya da şu anki iş bilgisi olmadan**
üretiliyor ve `live` zincirinin yedeği zayıf (`openrouter meta-llama/llama-3.1-8b-instruct`). Kayıtta `Lucy >` (küçük harf)
satırları hep bu yoldan: "içim kıpır kıpır… bir sızı geldi", "(İçimde bir heyecan var, ama yine de çekingen bir sesle)",
"Claude'a göz atmak… ne hakkında konuşalım", "LUCY (CANLI) > … arka planda `get_active_context` üzerinde çalışıyorum".
Sonuç: tek ve tutarlı Lucy yerine iki kişilik; edebî, boş, sahne yönergesi okuyan, araç adı sızdıran ikinci ses.
Tasarım ilkesi: **Lucy tek sestir.** Olay tepkisi de aynı kimlik + aynı kısa bağlam (son konuşma, şu anki iş, ekran
özeti, duygu bloğu) ile üretilir; kendi işinin ortasında "boşluk doldurma" cümlesi üretilmez (ana cevap zaten gelir);
sahne yönergesi / parantezli iç ses / araç adı söylenmez (biçim temizliği: tek etiket temizleyiciden geçer).
`live` zincirinin yedeği anlama zinciriyle aynı güçte olmalı (OpenRouter deepseek-v4.1-flash), 8B model değil.

### B2 — Persona tikleri ve Claude saplantısı (bulgu 1, 9)
- "Uzatma artık" sevgi gösterisine tersleme olarak çıkıyor (20:16:57 "Öpüyorum seni" → "… Uzatma artık."). Kaynak:
  persona/istemdeki tsundere yönergeleri + `brain_prompts.py:65` "uzatmazsın" ifadesi modelin ağzına kalıp sokuyor.
  Kalıp cümle değil, durumdan doğan tepki olmalı (yapaylık yok ilkesi).
- Hemen her cevapta "hâlâ Claude'un penceresindesin" (20:03:06, 20:08:37, 20:12:04, 20:20:04; açılış selamlarında bile).
  Eray Lucy'yi Claude ile geliştiriyor; o pencerenin sürekli açık olması olağandır. Ekran bağlamındaki kalıcı bir
  pencere her turda "yeni" gibi vurgulanıyor; kıskançlık ekran bağlamından besleniyor.
- Bulgu 9'un isteği: kıskançlık **AI pencere adına** değil, **ilişkiden** doğsun — Eray uzun süre başka şeyle meşgulken
  Lucy'yi yok sayıyorsa, Lucy'nin yapabileceği bir işi başkasına yaptırıyorsa ("ben de yapardım, ben yetmiyor muyum?")
  ya da Lucy bir şey paylaşmak isterken geri çevriliyorsa. Olasılıklı, sayaçsız (ADR-044), iç durumdan.

### B3 — Komut başarı kanıtı sayıldı: yaş doğrulama kapısı (bulgu 3)
`youtube_find` + `browser_tab` (20:05:12–20:05:34) sonrası Lucy "Açtım" dedi; sayfada yaş doğrulama vardı. Araç sonucu
gezinmenin bittiğini söylüyor, videonun **oynadığını** doğrulamıyor. Evrensel çözüm (tekil bot değil): tarayıcıyla açılan
her sayfa için araç sonucu "sayfa gerçekte ne durumda" kanıtı taşır — oynatıcı oynuyor mu, sayfayı engelleyen bir kapı
(yaş doğrulama, oturum açma, çerez/izin duvarı, captcha, hata sayfası) var mı.

**Engel sınıflandırması (Eray'ın açık kararı, 2026-11-20 gece; önceki "kapıyı Eray adına geçmez" ifadesi fazla katıydı —
"çözebileceği her şeyi çözsün … Lucy bebek değil"):** sayfa durumu kanıtı her engeli iki sınıftan birine koyar.
Sınıflandırma anlamaya dayanır (sayfa metni ya da görüntüsü model katmanında), kelime listesine değil; çözme işi mevcut
tarayıcı/GUI elleriyle yapılır (tek bir siteye ya da YouTube'a özel bot yok — evrensel yetenek):
- **Lucy kendisi çözer:** çerez/izin pencereleri (gizliliği koruyan seçenek, ör. "zorunlu olmayanları reddet"), açılır
  pencereler, "izlemeye devam ediyor musun?", reklam atlama, oynatıcıyı başlatma/sessizden çıkarma, tarayıcının
  "sekmeler kapansın mı?" gibi pencereleri, zaten oturumu açık hesapla devam etme, sayfa hata verince yeniden deneme ya
  da başka kaynak bulma, aynı videonun başka bir yüklemesini bulma.
- **Lucy durur ve Eray'a söyler:** kimlik/fotoğraf/belge isteyen yaş ya da kimlik doğrulaması, CAPTCHA ve bot
  doğrulaması (geçmeye çalışmaz), parola ya da tek kullanımlık kod isteyen giriş, ödeme. Kısa ve dürüst söyler ("Yaş
  doğrulaması kimlik istiyor, onu sen yapman lazım") ve mümkünse alternatif önerir (ör. aynı içeriğin başka yüklemesi).

### B4 — Susma geç (bulgu 4)
Barge-in eşiği konuşmayı algılıyor (`[BARGE-IN] rms=…`) ama Lucy'nin sesinin kesilmesi Groq STT + Anlama (1–5 sn,
yedek modellerde) bitene kadar bekliyor. Kilitli çekirdek B (barge-in, `dialog_loop`/`turn_control`/`voice_gate`).
Anlama-temelli karar korunur (ADR-043: kelime listesiyle "sus" kararı YOK); ama ses **anında kısılabilir/duraklatılabilir**
(geri alınabilir), Anlama "sus/dur" derse kesilir, değilse kaldığı yerden sürer ya da Anlama'nın kararına göre devam
eder. Önce mevcut barge-in yolunun ölçümü (barge-in anı → ses kesilme anı) ve kök neden (systematic-debugging).

### B5 — Araya giren ek söz işi öldürdü; "bekle" bayatladı; anlatıp yapmadı (bulgu 5)
- 20:07:47 "ekran kartı fiyatlarını araştırır mısın?" + 20:07:50 ARA "Not al sonra bunu." → Anlama ikinci sözü ayrı hedef
  (bellek:not al) gördü → `[LUCY] Mevcut iş bırakıldı, yeni isteğine geçiyorum.` Araştırma öldü. Doğrusu: ek söz koşan işe
  **eklenir** (araştır → sonra not al). Anlama sözleşmesinde "koşan işe ek/değişiklik" ilişkisi (ilgili iş kimliği ile)
  ayrı değerlendirilmeli; yeni hedef ≠ eskiyi iptal. Vazgeç yalnız açık vazgeçtir (ADR-049).
- 20:08:37 "Araştırma durdurulmuş — sen 'bekle' dediğinde kaldı": 20:05:58'deki "bir saniye bekle" o anda koşan iş
  yokken geldi; ama Lucy bunu sonraki işin gerekçesi olarak kullandı (uydurma ya da bayat bekletme durumu). Bekletme
  yalnız o an koşan işe/konuşmaya uygulanır; yeni istek bayat bekletmeyle engellenmez; Lucy olmayan bir sebebi uydurmaz.
- 20:07:57 Lucy işi yapmak yerine planını uzun uzun anlattı ("fiyat karşılaştırma sitesi açayım… hangi kartı…"). Eray açık
  iş istediyse Lucy önce yapar; netleştirme gerçekten gerekliyse kısa sorar.

### B6 — Gereksiz onaylar, uzun onay metni, onayla gelen ek istek düştü (bulgu 5, 10)
- Araştırmadan sonra masaüstüne not yazmak onaya düştü (20:09:32, 20:15:51); ilk `dnm.txt` (20:04:11) düşmedi. Neden:
  eski yolda turda dış içerik okunduysa (web_search) sonraki yan etkili araç onaya gidiyor. Eray'ın açıkça istediği iş
  (kökeni Eray'ın sözü) dış veri yüzünden onaya düşmemeli — bu 4. adımın köken/kırmızı çizgi işidir (`core/turn/provenance.py`,
  `core/redline/*`, ADR-046 ikinci çizgi). Kabul: "araştır ve masaüstüne kaydet" ONAYSIZ; dış içerikten türemiş ve Eray'ın
  istemediği bir eylem (ör. sayfanın dediği komut) karantinaya.
- `run_powershell` ile tek bir ENTER (Opera "sekmeler kapatılsın mı?" penceresi) onaya düştü (20:18:23). Eray "Opera'yı
  kapat" demişti. Kırmızı çizgi sınıflandırıcısı bunu geri alınabilir/yerel görmeli.
- Onay sorusu aracın ham argümanlarını okuyor (`[SESLİ ONAY] Araç: write_file | {'path': …, 'content': …}` — sesli metin
  dosya yolunu ve içeriği okuyor). Onay sorusu Lucy'nin kendi kısa sözü olmalı ("Masaüstüne not yazacağım, olur mu?");
  ayrıntı yalnız Eray sorarsa.
- 20:16:08 "Onaylıyorum. Bir de opera penceresini kapatır mısın?" → Anlama hedefi yakaladı (`hedef: uygulama:kapat Opera`),
  onay yolu yalnız izni tüketti, hedef düştü. Onay cevabındaki ek hedef iş defterine yeni öğe olarak girmeli ve onaydan
  sonra işlenmeli.

### B7 — Opera kapatma uzun ve beceriksiz (bulgu 10)
`close_app` ×2 → `see_screen` → `run_powershell` (SendKeys ENTER) → `close_app` = 49.75 sn, 96k token. Gözlemci "kapandı
iddiası kanıtsız" dedi, denetçi 100 verdi, Lucy "ikisi de doğrulandı" dedi. Evrensel çözüm: uygulama kapatma eli,
kapanışı engelleyen onay penceresini (tarayıcı "tüm sekmeler kapansın mı?") kendisi tanır ve ele alır ya da tarayıcının
oturum geri yükleme güvencesiyle kapatır; sonuç süreç/pencere kanıtıyla döner. Gözlemci "kanıtsız" dediğinde denetçi
geçirmemeli (iki denetimin çelişkisi).

### B8 — Gecikme ve israf (bulgu 10)
- Basit dosya oluştur+sil turu 16.97 sn; bunun 9.38 sn'si denetçi (critic). Doğrulanmış, tek adımlı yerel araç sonuçlarında
  denetçi turu israftır (kalite kısılmaz, israf kesilir — vizyon §19A). Ne zaman gerekli ne zaman israf: tasarımda karar.
- Araştırma: 18 `web_search`, 166k token, 60 sn; gözlemci "araç kullanımı aşırı". Araştırma eli sorguları birleştirmeli /
  sayfa okumaya geçmeli; tek bir fiyat araştırması 18 aramaya gitmemeli (sayaç değil: plan kalitesi).

### B9 — Varlığa göre gezinme: Eray varken de etrafta (bulgu 11)
Bugün gezinme/kendi etkinliği Eray'ın yokluğuna bağlı. Eray'ın isteği: Lucy ağır iş yapmıyorken Eray varken de iki
monitörde gezinebilir; özellikle sol monitör boşken orada takılabilir. Bu bir **beden** davranışıdır (araç/ağ özerkliği
değil; G-SEC'in kapsadığı otonom etkinlik değildir) — ADR-044 istek motorundan (olasılıklı, iç durum), Eray'ın odak
penceresini kapatmadan, Eray konuşurken/meşgulken rahatsız etmeden. C5 beden dilimiyle çakışırsa C5'e taşınır.

## Kapsam kararı (koordinatör, Eray "tam yetki")
- CT1 dilimi: B1, B2 (tikler + Claude saplantısı + kıskançlığın ilişkiden doğması — C6'yla çakışan kısım C6'ya not), B3,
  B4, B5, B6'nın **onay metni ve onayla gelen ek hedef** kısmı, B7, B8, B9.
- B6'nın **gereksiz onay** kısmı 4. adımın işidir (köken + kırmızı çizgi); 4. adım planına kabul ölçütü olarak eklenir:
  "araştır ve kaydet" onaysız, "Opera'yı kapat" onaysız (tek ENTER), dış içerikten türemiş istenmemiş eylem karantinada.
  4. adım bitip final incelemesi geçince `kirmizi_cizgi.v1` **varsayılan açık** olur (sonraki canlı testte Eray'ın
  doğrulaması için; G-SEC'in açılış koşulu Eray'ın bu doğrulamasıdır). `ozerklik.enabled` Eray doğrulayana dek KAPALI.
- Her düzeltme Eray'ın gerçek senaryosuyla (kayıttaki sözler) test edilir; canlı-model ölçümü bütçe sınırında.
