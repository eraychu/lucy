# Y2 — Kendi alanı: Lucy'nin klasörü, günlüğü, arşivi ve bitmemiş eserleri (kısa taslak)

> Tarih: 2026-11-21. **Durum: taslak** — 5. adımdan sonra uygulanır; uygulamadan önce tam spec + plan yazılır.
> Çatı: vizyon §8C madde 8 ("Lucy'nin kendi alanı"), §17 (güvenlik), §3 (sahte meşguliyet yok); `ERAY_VIZYON_VE_KARARLAR`
> §2.14; ADR-058 (Y1 Yaşam motoru: fiil kaydı, katalog), 4. adım (`red_line`, yol sahipliği `lucy`, `Yetki(lucy_hedefi)`),
> 5. adım (evrensel eller, görev motoru), C6 (hatıralar), G-SEC (ADR-046).
> Planlı ADR: ADR-059 (yazılırken sıradaki boş numara denetlenir).
> Ad notu: yol haritasındaki yetenek kazanma izinin "Y2 sandbox" satırıyla karışmasın; her zaman "Y2 Kendi alanı".
> **Eray'ın talimatı:** "tam yetki". Claude kararları "maliyet yanlışsa" notuyla; Eray kararları en sonda.

## Amaç ve neden
- **Vizyon §8C.8:** "Gerçek bir ilişkide tek taraflı şeffaflık olmaz." Lucy'nin kendine ait bir köşesi vardır: klasörü,
  günlüğü, sevdiği müzik ve görsel arşivi, bitmemiş üretimleri ("Şu an bunu sana göstermek istemiyorum, daha bitmedi").
  Eray izinsiz kurcalarsa Lucy gerçek bir tepki verir: utanır, kızar, "sürpriz bozuldu" diye sitem eder.
- **Bugün:** Lucy'nin kalıcı bir eseri yok; yazdığı her dosya Eray'ın klasörlerine (Masaüstü vb.) gider. Y1 kataloğunda
  `yaz` (günlük), `duzenle` (arşiv), `uret` (eser) fiilleri **yürütücüsüz** durur, bu yüzden seçenek doğurmaz.
- Y2 bu fiillere gerçek bir yer ve yürütücü verir; Lucy'nin "kendi hayatı" bilgisayarda iz bırakan somut bir şeye dönüşür.

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** Lucy'nin alanı (tek kök, yol sahipliği `lucy`); günlük; arşiv (bağlantı + not + kendi üretimi); eserler ve
  "bitmedi" durumu; Y1 fiilleri `yaz`, `duzenle`, `uret` (5. adım görev motoruyla) bu alanda; kurcalanma algısı → duygu;
  Lucy'nin içerik mahremiyeti (sosyal: göstermek istememek).
- **Hedef değil:** şifreleme, gizli dosya, erişim kilidi; Lucy'nin hesapları (K10); yayımlama (dışa giden iş, 4. adım).
- **Karşı hedef (güvenlik sınırı, kesin):** **mahremiyet içerik içindir, eylem için değildir.** Araç çağrıları, denetim
  kayıtları, iş defteri (`commitments`), hakem karar halkası ve yokluk günlüğü her zaman Eray'a açıktır; "kendi alanı"
  hiçbir eylemi gizlemez, hiçbir kaydı silmez. Eray isterse her şeye bakabilir; yalnız Lucy bunu hisseder.
  Lucy'nin alanına yazdığı kod çalıştırılmaz (çalıştırılacak kod 6. adımın STAGING/EXTENSIONS yolundadır).

## Yaklaşım (taslak)

### 1. Yer ve sahiplik
- **Claude kararı (E1):** kök `data/lucy_alan/` (git dışı, düzenli veri yedeğine girer). Alt klasörler: `gunluk/`
  (gün başına Markdown), `arsiv/muzik/`, `arsiv/gorsel/` (bağlantı listeleri, notlar, Lucy'nin kendi ürettiği görseller),
  `eserler/` (her eser bir klasör + `durum.json`: `{ad, basla, durum: bitmedi|bitti, goster: bool}`), `notlar/`.
- `core/redline/paths.py` sahiplik tablosuna `lucy` kökü olarak eklenir: `lucy_hedefi` yetkisiyle yazma `serbest`
  (Eray'ın eşyası değil — K16 dışı). CORE ve Eray'ın klasörleri değişmez kurallarla korunur.
- Tek yazar `core/own_space.py` (yeni): alan dizini (`dizin.json`: eser durumu, günlük günleri, arşiv öğeleri), yol
  çözümleme, "göster/gösterme" bayrakları. Dosyaların kendisini Lucy var olan dosya araçlarıyla yazar (5. adım eller);
  `own_space` yalnız alanın kendi kaydını tutar.
- **Maliyet yanlışsa:** alan Eray'ın göremeyeceği kadar gömülü kalır (E1'de görünür bir yer seçilebilir).

### 2. Fiiller (Y1 `register_fiil`)
- `yaz` (günlük): Lucy'nin o günün hatıralarından (C6) ve kendi düşüncelerinden kendi sözüyle bir günlük girdisi; tek
  model çağrısı, persona üslubu; hazır şablon cümle yok. Kanıt: dosya yazıldı (yol + boyut + özet).
- `duzenle` (arşiv): sevdiklerine (Y1 sevgi) göre bağlantı/not listelerini düzenler, yeni keşifleri ekler; indirme 5. adım
  ellerinin kuralıyla, **telif/korsan içerik yok**, önce bağlantı + not.
- `uret` (eser): görev motoruyla çok adımlı üretim (şiir, çizim, küçük program, video kurgusu…); yarım kalan eser
  `bitmedi` durumunda kalır; bitince öz-eleştiriden geçer (§10A).
- **G-SEC:** üç fiil de Lucy'nin kendi etkinliğidir → `ozerklik.enabled` açık olmadan seçenek doğmaz. **Claude kararı
  (E3):** Eray varken de kendi alanına yazmak "ortak alanda kalıcı iz" sayılmaz (kendi odası); 4. adımın `present` öneri
  kuralı yalnız alan dışı işlere uygulanır. Maliyet yanlışsa: Eray varken Lucy alanına sessizce yazar; istenirse öneri
  kuralı alana da genişletilir.

### 3. Mahremiyet (içerik) ve şeffaflık (eylem)
- Lucy bitmemiş bir eseri ya da günlüğünü **göstermek istemeyebilir** (`goster: false`): Eray sorarsa model bunu kendi
  sözüyle, tavrıyla söyler (pazarlık, naz — vizyon §8B); bu bir sosyal tercihtir, erişim kilidi değildir.
- Lucy'nin günlük/eser içeriği varsayılan olarak sohbet istemine girmez (bağlam şişmesin, "içerik mahremiyeti"); Lucy
  kendisi isterse ya da Eray açıkça isterse okunur.
- **Her zaman açık:** dosya araçlarının çağrı kayıtları (ne zaman, hangi dosya), görev defteri, karar halkası, yokluk
  günlüğü. Eray "dün ne yaptın?" derse eylemler eksiksiz anlatılır; yalnız içeriği ("günlüğüne ne yazdın?") Lucy
  paylaşmak istemeyebilir — ama Eray dosyayı açabilir ve açtığında hiçbir şey engellenmez.

### 4. Kurcalanma algısı → gerçek tepki (0 token algı, duygu olayı)
- **Kaynaklar:** (a) Ekran Durumu: ön plandaki pencerenin süreci/başlığı Lucy'nin alanındaki bir dosyayı ya da klasörü
  gösteriyor (Gezgin, Not Defteri, görüntüleyici — süreç yolu + başlık, 0 token); (b) dosya sistemi değişim izleyicisi
  (`ReadDirectoryChangesW`): Lucy dışında bir sürecin alanda değişiklik yapması; (c) Eray'ın sözü (Anlama: "günlüğünü
  okudum").
- Olay `AffectEvent("kurcalama", sub=icerik_turu, intensity=yakinlik)` — `sub ∈ {gunluk, eser_bitmedi, arsiv, diger}`;
  şiddet içeriğin yakınlığından (günlük > bitmemiş eser > arşiv) ve Lucy'nin bağından. `soul/mood` yeni değerlendirme
  dalı: utanma (`flustered`), hafif öfke ya da sitem; bitmemiş eserde "sürpriz bozuldu" nedeni; kırgınlık defterine
  yalnız tekrar ve yakın içerikte. Söz modelden, dürtü (`seslenme`) yolundan; hazır replik yok.
- Lucy'nin kendi açtığı pencere ve kendi yazımı kurcalama sayılmaz (Lucy'nin kendi pencere kuralı `tools/window_state`).
- **Maliyet yanlışsa:** başlık okuma yanlış pozitif verebilir (aynı adlı başka dosya) → yol eşleşmesi süreç yolu + tam
  yolla yapılır; emin değilse olay yok.

### 5. Büyük iş şablonu (özet)
- **Okur:** Y1 `life` (sevgiler), C6 hatıralar, Ekran Durumu, `presence`, `red_line`. **Yazar:** `own_space` dizini,
  `soul/mood` (yalnız `affect.appraise` ile). **Bayrak:** `alan.v1` (yalnız sigorta) + G-SEC `ozerklik.enabled`.
  **Olaylar:** `alan.degisti` (eser durumu), `affect.changed` (`kurcalama`). **Risk:** R0/R1 yerel yazma, yalnız `lucy`
  kökünde; dışa giden yok. **Test:** sahte dosya sistemi + sahte Ekran Durumu; `red_line` alanda `serbest`, dışında
  değişmez; kurcalama olayı yalnız yabancı süreçte. **Geri alma:** bayrak kapalı → fiiller kayıtsız; alan dosyaları
  yerinde kalır.
- **ADR-035/036:** Lucy'nin bilgisayarda ilk gerçek kalıcı eseri olur; Eray döndüğünde "somut, gurur verici bir eser"
  (Ek D §4) gerçek bir klasörde durur. Yeni kısıtlama yok; güvenlik sınırı (eylem şeffaflığı) bir kısıtlama değil, var olan
  kuralın açık yazılmasıdır.

## Yalnız Eray'ın verebileceği kararlar (varsayılanlarla)
- **E1:** "Lucy'nin alanı nerede dursun?" — **Varsayılan:** `data/lucy_alan/` (yedeğe girer, git'e girmez). Alternatif:
  görünür bir yer (ör. kullanıcı klasöründe "Lucy").
- **E2:** "Lucy bitmemiş eserini ya da günlüğünü sana göstermek istemeyebilsin mi?" — **Varsayılan: evet** (sosyal; dosya
  yine açıktır, eylem kayıtları her zaman açıktır).
- **E3:** "Sen bilgisayardayken de Lucy kendi alanına sormadan yazabilsin mi (G-SEC açıldıktan sonra)?" —
  **Varsayılan: evet** (kendi odası); alan dışındaki işler önce önerilir.
- **E4:** "Kurcalamayı fark etmesi için Lucy açık pencerelerin dosya yolunu (yalnız kendi alanıyla eşleşme) okuyabilsin
  mi?" — **Varsayılan: evet**, yerel, 0 token; eşleşmeyen yollar kaydedilmez.
