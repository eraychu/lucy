# Lucy yazılı yanıtı ne zaman hazırlıyor?

25 Aralık 2026 · Deploy DeepSeek 1214 · [Önceki normal pencere](lucy_yazili_degerlendirme_20261225.md) · [Ölçüm satırları](lucy_yazili_sira_20261225.json)

## İlk kopuş

Önceki normal pencerede 19 ilk cevap isteğinin tamamı anlama tamamlanmadan gönderildi. Dokuz turda bir daha üretim yapıldı. Bu, ilk taslağın hangi bilgiyle yazıldığına dair güçlü kanıt. 19 son yanıtın tümünün yanlış olduğu sonucunu vermiyor.

Normal pencere metni de cümle cümle teslim ediyordu. `core/brain.py` içinde cümle alıcısının varlığı beklemeyi sıfırlıyordu. Sonradan cümleyi bekletmek gönderilmiş isteğin bağlamını değiştirmiyordu. Şaka örneğinde Lucy’nin doğru okuması ilk yanıta yetişmedi. Verilen ters karşılığın bilinçli bir şaka olup olmadığı açık.

Yazılı giriş artık kendi kanalına göre planlanıyor. Anlama ve bellek aynı anda çalışıyor. Anlama, görev kontrolleri ve duygu güncellemesi hazır olunca ilk istek yollanabiliyor. Mevcut dört saniyelik yazı sınırı girişten sayılıyor, beklerken iptal edilebiliyor. Sınır aşılırsa erken taslak hâlâ mümkün. Geç kaynak, iş düzeltmesi ve araç isteği için önceki denetim sürüyor. Geç gelen her tahmin otomatik olarak ikinci çağrı açmıyor. Sesli girişin zamanlaması aynı.

İkinci kayıp, doğrulanmış konuşma alıntısının serbest anlam özetini düşürmesiydi. İlk aday yedi örnekte de bekledi ama yalnız üç özeti taşıdı. Yazıda özgün alıntı ve yanılabilir yorum birlikte gösteriliyor. Yorum izin vermiyor. Kaynak, özet, beklenti ve görev düzeltmesi ayrı izleniyor.

## İzole karşılaştırma

Aynı yedi sentetik mesaj ve geçmiş, boş kişisel bellek, gerçek anlama ve sohbet modeli. Eski zamanlama ile ara adayın sırası dönüşümlü. Son aday daha sonra ayrı koştu. Eski kol eski zamanlamayı taklit ediyor ve revize anlama istemini kullanıyor. Üretim planlaması ve sohbet geçidi kullanıldı. Akış yerine tam yanıt alındı. Araç önerileri yürütülmedi. Ara adayda bir bellek araması önerisi vardı, bitmiş bir cevap sayılamaz.

| Ölçü | Eski zamanlama | İlk aday | Son aday |
|---|---:|---:|---:|
| İlk istekte anlama hazır | 0/7 | 7/7 | 7/7 |
| İlk istekte özet | 0/7 | 3/7 | 7/7 |
| Yanıt çağrısı | 12 | 7 | 7 |
| Ortanca deney süresi | 2,734 sn | 2,969 sn | 2,266 sn |
| Ortanca anlama süresi | 1,641 sn | 1,641 sn | 1,344 sn |
| Tur başına toplam sohbet çağrı süresinin ortancası | 2,436 sn | 1,328 sn | 0,922 sn |

Anlama ölçümü iş parçacığı başlatma ve çözümlemeyi, sohbet çağrısı istemci ve sağlayıcıyı içeriyor. Paralel süreler toplanamaz. JSON'daki `outside_s` bu aralıkların dışında kalan süredir. Saat çözünürlüğünde sıfıra yuvarlanabiliyor. Yerel işlemin gerçek maliyeti bu sayıdan çıkarılamaz. Efor, model çıktısı ve sağlayıcı süreleri de değişti. Örneklem küçük. Normal pencerede ilk anlamlı balonun hızlandığı henüz gösterilmedi.

### Yanıt kalitesi

- Şaka 1,844 → 2,906 sn. Eski yanıt raporu bütün gün dinlediğini ekledi. Yeni yanıt üç saniyelik çabasıyla dalga geçti. Bu yorum doğallık puanı sayılmaz.
- Ücret sorusu 5,578 → 3,140 sn. İki koşulda da Lucy gerekçeli bir seçenek sundu. Eşyanın sahibi ile taşıyan kişiyi de iki koşulda ayırdı.
- Kulaklık 2,015 → 2,188 sn. Son özet doğruydu, buna rağmen yanıt kullanıcının dün epey aradığını ekledi. Sunum örneğinde hiç uyumadığını varsaydı. Bu iki hata için sırayı düzeltmek yetmedi.
- Ayrı bir karşılaştırmada bilerek hatalı bir duygu yorumu eklenince iki yanıtta da üzüntü varsayıldı. Yorum verilmeden de desteksiz çıkarım görüldü. Modelin kapasitesi, persona ve talimatların payını tek başına bu test ayıramıyor. Önceki üslup deneyi uzunluğu ikiye katlayıp doğallık kazancı göstermediğinden persona korundu.

## Konuşma geçmişi, iş ve doğrulama

- Yazılı balonda bilinen ifade, ses ve hareket komutları ayrıldı. Avatar yolu özgün metni alıyor. Kullanıcı sözleri, kod, alıntı, bağlantı ve numaralar için çevrimdışı test var. Ayrı ara balonlar geçmişe ekleniyor. İç işçi raporu Lucy’nin söylediği söz olarak kullanılmıyor. Ekran algısı ve kişilik korunuyor. Canlı ekran takibi sınanmadı.
- Mikrofon kapalı dinleyicide gerçek bekleme işlevine beş farklı anda yerel kuyruk girdisi verildi. Gelişten uyanmaya ortanca 860 → 16 ms. Bu süre model ve arayüz süresini içermiyor.
- İki temsili iş açıkken model iki farklı düzeltmeyi doğru işe bağladı. Konu değişimi, durum sorusu ve alıntı iş hedefini değiştirmedi. Belirsizlikte soru sordu. Vazgeçme ayrı kontrol olarak kaldı.
- Çevrimdışı görev motorunda eski planın geçerli ve geçersiz dönmesi, kök ve alt işin bekleyen yazması sınandı. Dört durumda da yalnız yeni dosya oluştu. Hedef kimliği doğrulanıyor. Düzeltmeyi almak işi bitirmiş sayılmıyor. Önceden başlamış fiziksel etki geri alınamaz. Duraklatma adım sınırında işliyor. Onay ve netleştirme bekleyen işler kendi cevap kanallarını koruyor.
- QR aracı kaydedilmiş PNG’yi yerelde çözüp UTF-8 içeriği istenenle karşılaştırıyor. Çözüm yoksa veya farklıysa doğrulama vermiyor. Telefon kamerası başarısı ayrıca ölçülmedi.

## Çevrimdışı doğrulama

Tam pakette 455 test dosyası geçti, hata ve zaman aşımı yok. Canlı görsel test atlandı. Lint geçti. İlk koşuda ortak ses etiketi sözlüğünün eski dosyada aranması testi bozdu. Test artık kullanılan sözlüğe de bakıyor. Yazılı girişin gerçek beklemeye girdiğini ve ilk SDK isteğinde yorumla alıntının birlikte bulunduğunu denetleyen 20 testlik grup ayrıca geçti. Taşıyıcı sahte, ağ çağrısı yok.

## Harcama ve sonraki kontrol

İzole aşama için sınır 0,025 USD. Dört grubun bedeli 0,005919176 + 0,004581282 + 0,004564544 + 0,004055994 = **0,019120996 USD**. Açık rezerv yok. Gerçek SDK gönderim noktasında sahte taşıyıcıyla izin, ret ve sayaç sınandı. Normal pencere için ayrı başlatma onayı bekleniyor. Bu ölçümler yeni bir normal pencere denemesini kapsamıyor.

Sonraki kontrol normal yazışmada ilk gerçek gönderimi, özetin ulaşıp ulaşmadığını, ilk görünür yanıtı ve konuşma sürerken dosya sonucunu aynı turla eşleştirmek.
