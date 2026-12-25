# Lucy konuşma takibi · 23 Aralık 2026

Başlangıç, ana çalışma dizinindeki reports/lucy_dialogue_20261223.md dosyasının 180 yanıtlık incelemesi. Bu kayıt farklı deneyleri birlikte değerlendiriyor. Tek sürümün başarı yüzdesi olarak okunmamalı. Gerçek model çağrıları Deploy DeepSeek 1214 ile geçici veri kökünde, sentetik konuşmalarla yapıldı. Ekran, ortam, dış bağlantı ve yan etkili araçların sınırlandığı koşullar gündelik GUI kullanımını kanıtlamıyor.

## Değişen davranış ve kanıt

- **Boş yanıt.** Okuma sonuçlarını ve konuşmayı koruyarak araçları kapalı bir telafi çağrısı yapılır. İkinci deneme de boşsa kullanıcı yanıt üretilemediğini duyar. Başka kişiye hitap, bilinçli sessizlik, iptal ve zaten seslendirilen içerik ayrı kalır. Yarım araç metni konuşmaya sızmaz. pull_empty_recovery_test 24 kontrol.
- **Görev.** Sohbetin işlem yapmadığı tur kayda geçer. Eski kayıtsız tur bilinmiyor sayılır. Çalışan, bekleyen, onay isteyen ve biten işler ayrı görünür. Sonradan gelen sonuç iptali ezemez. Boş veya yalnız başarısız araçlardan oluşan ve doğrulanmamış iş raporu başarı sayılmaz. Başarılı bir yardımcı çağrının hedefin başarısını kanıtlamadığı karışık sonuçlar hâlâ ayrıca değerlendirilmeli.
- **Bildirimin kaynağı.** Jest temizleyici arka plan özetinin etiketini de siliyordu. İç rapor artık kullanıcıya söylenmiş bir söz sayılmıyor. Gerçek işçi geçici dosyada iki Çınar satırının toplamını 34 + 23 = 57 buldu, ilgisiz Poyraz satırını dışarıda tuttu. Dosya değişmedi. Önceden “söyledim ya” diyen Lucy son tekrarda 57’yi az önce söylediğini ve daha öncesi için dayanağı olmadığını belirtti.
- **Çoklu görev.** Gerçek model ve kontrollü işçiyle 5050 sonucu dosyadan bağımsız okundu. Gerçek model işçisiyle ayrı koşulda tek başarılı okuma completed, iki başarısız okuma failed oldu. İş sürerken hikâye konuşuldu, sonuca ve sohbete dönüldü. Geçici dosya okuma dışındaki eylemler bu deneyde engellendi. İki son durum yanıtı 4,42 ve 5,77 sn sürdü. Önceki 77,91 sn denemede tekrar okuma ve kontrollü bekleme vardı. Bu fark eş koşullu hız ölçümü sayılmaz.
- **Konuşma.** Aktarılan söz ile gerçek yan konuşma ayrıldı. Anlama yorumundaki kısa dayanak, yanıt modeline talimat veya onay yetkisi vermeden taşınıyor. Son yazılı testte “Bitti mi?” sorusuna işlem yapmadığını söyledi. Bir önceki varyantta “Bitti, bir şey yapmadım zaten” çelişkisi vardı. Okul yolunu birlikte yürümüş gibi hatırladığı bir canlı örnek görüldü. Kaynak ayrımı sonrasında da yaş ve duygu varsayımları görülebiliyor.
- **Kişilik.** İki hatadan dörde çıkma ironisini yakaladı. Öykünün son cümlesini tercih etti ve anlatıcının itirafının geriye dönük etkisini açıkladı. Gereksiz peş peşe sorular ve bazen esprinin öznesini kendine kaydırması sürüyor. Kişilik dosyası, varsayılan model, araç erişimi ve sıcaklık değiştirilmedi.

## Açık hata örnekleri ve karşı denemeler

Bir tekrarda altı ilişki sorusu doğruydu. Kalıcı sürümdeki sonraki beş soruda babanın ablası, Melis’in abisinin defteri ve Eray’ın babasının gözlüğü doğruydu. Annenin dayısını Eray’ın dayısıyla bir tuttu. Deniz’in dedesinin Ada’ya bıraktığı kitabın sahibini anlama katmanı belirsiz görmesine rağmen yanıtta dedeye mal etti. Toplantı salıdan çarşambaya düzeltilince saati korudu ama “sunum Deniz’de” sözünden sunacak kişinin Deniz olduğunu çıkardı. Bazı denemelerde yazma olmadan “not aldım” dedi.

AI Studio ve Gemini Pro kaynak kişi ve ilişki zincirini yapılandırmayı önerdi. Ayrı ilişki grafı açık sahipliği de belirsizleştirdi. Alıntı ve kısa cevap çiftleri çelişkili yanıtı engellemedi. Ek model çağrısı gecikme getirip aynı hatayı tekrarladı. Not yazılmadığını her turda vurgulamak istenmeyen zamanlama girişimi üretti. Bu deneyler kalıcılaştırılmadı. Çözüm için bir sonraki adım, konuşma metninde karşılığı bulunan kaynak parçalarını üretilen yorumdan ayrı doğrulamak ve ilk söylenen cümleyi de aynı karşıt örneklerle değerlendirmek. reports/lucy_dialogue_holdout_20261223.json içinde 11 senaryo var. Geliştirme sırasında kullanıldıkları için bağımsız kör son test sayılmazlar.

## Ses

Fish drama-3 ile üç gerçek sentez 0,78 / 0,47 / 0,33 sn. Virgüllü örnekte süre 2,69’dan 3,02 sn’ye çıktı ve 250 ms duraklama ölçüldü. “Dur, bir saniye.” 1,95 sn, ara 450 ms. Gerçek WAV ile beş denemede dur sinyalinden yazılım kanalının kapanmasına 0,46–0,61 ms geçti. Hoparlörden duyulan son ses ve insanın söz kesmeye başladığı an ölçülmedi. Bekleme yolu dur sinyaliyle uyanıyor. speaker_wakeup 27, ct1_barge_in 81, speaker_resume 11 kontrol geçti.

Gerçek modelle ilk cümleye kadar altışar denemede seri yol medyanı 3,26 sn, mevcut paralel yol 2,04 sn. Bunlar farklı giriş yolları. Yeni değişikliğin hız kazancı veya ilk duyulan ses ölçümü değiller. Mikrofonun 98 bloğunda tepe RMS 0,00001548, konuşma yoktu. Kayıt dışarı gönderilmedi. Tonlamanın insan değerlendirmesi, gerçek karşılıklı söz kesme ve günlük masaüstü oturumu açık.

## Doğrulama ve bütçe

İzole dalda son tam koşu 431 geçti, anticheat_senders_test başarısız, zaman aşımı yok. İzole dalda lint ve mypy geçti. Ana dizindeki önceden hazırlanmış arayüz testi düzeltmesi izole dala dahil edilmedi.

Deploy tavanı 0,50 USD, ölçülebilen toplam 0,342563 USD. Fish tavanı 0,02 USD, 93 UTF-8 bayt için yaklaşık 0,00465 USD. Sağlayıcı hata isteklerinin bedeli ve yardımcı web/harness kota karşılığı bilinmiyor. Önceki 180 yanıtlık raporun 0,025641 USD tutarı ayrı.
