# Telegram kurulumu (Lucy sana PC'nin başında değilken ulaşsın)

Lucy'nin Telegram kanalı hazır ama **kapalı**: bot anahtarı olmadan hiçbir şey çalışmaz, ağa hiç çıkmaz. Açmak için bir bot
oluşturup iki değeri `.env` dosyasına yazman yeterli. Ekstra telefon numarası gerekmez, yeni paket de gerekmez.

## 1. Botu oluştur (BotFather)
1. Telegram'da **@BotFather**'ı aç (mavi tikli resmî hesap), `/newbot` yaz.
2. Bota bir ad (ör. `Lucy`) ve `bot` ile biten benzersiz bir kullanıcı adı ver (ör. `eray_lucy_bot`).
3. BotFather sana bir **anahtar** (token) verir: `123456789:AA...` gibi uzun bir yazı. Bu bir paroladır: kimseyle paylaşma,
   Lucy'ye de yazma. (Sızarsa BotFather'da `/revoke` ile yenilersin.)

## 2. Anahtarı `.env` dosyasına yaz
Lucy'nin klasöründeki `.env` dosyasına (diğer anahtarların yanına) şu satırı ekle:

```
TELEGRAM_BOT_TOKEN=123456789:AA...buraya_kendi_anahtarın
```

Lucy'yi yeniden başlat. Artık kanal "eşleşme bekliyor" durumunda: anahtar var ama kimin sohbetine yazacağını henüz bilmiyor ve
**kimseden mesaj kabul etmiyor**.

## 3. Sohbet numaranı bul (eşleşme: bilgisayarın başında yapılır)
1. Telegram'da yeni botunu bul (kullanıcı adıyla ara), **Başlat**'a bas ya da `/start` yaz.
2. Bot sana 6 haneli bir **kod** yazar. Aynı kod, **bilgisayarda** Lucy'nin günlüğünde (konsol penceresi / `system.log`)
   şu biçimde görünür:
   `[telegram] eşleşme isteği: sohbet numarası 123456789, kod 483920 ...`
3. İki kod aynıysa sohbet numarası (yukarıdaki örnekte `123456789`) senindir. Başka biri botuna `/start` yazsa bile onun kodu
   ve numarası farklı olur; sen kendi kodunu eşleştirirsin. Eşleşmeyi yalnız bilgisayarın başındaki kişi tamamlayabilir.
4. `.env` dosyasına ikinci satırı ekle:

```
TELEGRAM_CHAT_ID=123456789
```

5. Lucy'yi yeniden başlat. Bundan sonra **yalnız bu sohbetten** gelen mesajlar kabul edilir; başkasından gelen her şey
   içeriği kaydedilmeden düşürülür (günlükte yalnız "yabancı sohbetten mesaj düşürüldü" yazar).

## Nasıl kullanılır
- **Sen yazarsan:** Telegram'dan Lucy'ye yazdığın her mesaj, telefon sayfasından yazmış gibi onun sohbetine girer; cevabı
  Telegram'a geri gelir. Fotoğraf ya da dosya da gönderebilirsin (telefondan yüklemeyle aynı klasöre iner, Lucy'ye haber
  verilir). Ses notu, video, çıkartma gibi türleri **henüz okuyamaz**; böyle bir şey gönderirsen bot sana `[sistem]` etiketiyle
  bunu söyler. Telegram'dan yazman, bilgisayarın başına döndüğün anlamına gelmez (Lucy sana "uzakta ama ulaşılabilir"
  olarak bakar).
- **Lucy yazarsa:** Sana ulaşmak istediğinde `message_eray` aracıyla yazar; istersen dosya, fotoğraf ya da o anki ekran
  görüntüsünü de ekler. Alıcı her zaman senin sohbetindir, bir mesajın içeriği bunu değiştiremez.
- Onay soruları (kırmızı çizgiler) Telegram'dan **cevaplanmaz**: onlar yalnız Lucy'nin kendi penceresinden, sesle ya da
  telefon sayfasından cevaplanır.

## Güvenlik notları
- Anahtar yalnız `.env` dosyasında durur; günlüklere ve hata mesajlarına girmez (Telegram'ın adresinde geçtiği için her hata
  metninden silinir). `.env` git'e girmez.
- Kanal kapatmak için `TELEGRAM_BOT_TOKEN` satırını sil (ya da `#` ile yorum yap) ve Lucy'yi yeniden başlat.
- Lucy'nin kendi anahtar dosyaları (`.env`, `data/api_token.txt`) `message_eray` ile gönderilemez.

## Sorun giderme
- Bot cevap vermiyor: Lucy açık mı? Telegram mesajları Lucy kapalıyken Telegram'da bekler; Lucy açılınca okunur.
- `/start` yazdım ama kod gelmiyor: `.env`'deki anahtar doğru mu, internet var mı? Günlükte `telegram` satırlarına bak.
- Lucy "kanal kapalı" ya da "eşleşme yok" diyorsa: yukarıdaki 2. ya da 3. adım eksik demektir.
