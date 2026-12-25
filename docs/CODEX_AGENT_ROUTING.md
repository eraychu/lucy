# Codex ajan yönlendirmesi

Yetki, bütçe ve doğrulama için [Jarvis çalışma kuralları](../AGENTS.md) geçerlidir. Eray’ın ilgili görev için belirttiği model ve kapsamı koru.

- **Astra 6.3** hedefi, mimariyi ve zor teşhisi yönetir. Kritik değişiklikleri, entegrasyonu ve son kanıtı kendisi inceler. Astra küçük veya kritik değişiklikleri, odaklı kontrolleri ve devri daha pahalı işleri doğrudan yapabilir.
- **Ajan seçimi.** Önce kalite ve güvenilirliği, sonra bütçe ve kotayı, en son Eray’ın bekleme süresini gözet. DeepSeek 1214 ve Codex içi APIMaster Sol (`gpt-6.2-sol`) eşit yetkilidir. Beklenen kalite benzerse ayrı kotasıyla Codex kotasını koruyan DeepSeek’i tercih et. Sol belirgin kalite avantajı sağlıyorsa veya yeniden çalışma dahil toplam maliyeti düşürüyorsa doğrudan seç. Hız veya kullanım kolaylığı tek başına Sol seçmek için yeterli gerekçe değildir. Sabit oran ya da önce birini deneme şartı yok.
- Ajan çalışırken Astra kapsam içindeki bağımsız işlere devam etsin. Yalnızca ilerlemek için ajanın sonucuna ihtiyaç duyduğunda beklesin.
- **DeepSeek 1214** geniş araştırma, çok dosyalı tarama ve inceleme, log analizi, sınırları belirli uygulama, test, lint ve ölçüm için uygundur. Harness yolu `C:\Users\Eraychu\.codex\scripts\dsh_run.py`. Hedefi `--cwd`, UTF-8 iş tanımını `--prompt-file`, salt okunur taramayı `--read-only`, odaklı doğrulamayı `--verify` ile belirt.
- **APIMaster Sol** (`gpt-6.2-sol`) Codex içi alt ajan olarak sürekli yetkilidir. Özellikle zor teşhis ve bağımsız eleştirel incelemede beklenen katkısını değerlendir. Codex içi `deepseek-flash` rolünü kullanma.
- **AI Studio** büyük kaynakların incelenmesi ve alternatiflerin eleştirisi, **Gemini Pro** görsel, PDF ve kısa değişiklik kontrolü için uygundur. Kişisel kayıtları ve sırları dışarı aktarma.

Ayrılabilen, bağlamı büyüten işleri yarar sağlıyorsa uygun yardımcılara dağıt. Her birine hedefi, dosya sınırlarını, beklenen sonucu ve doğrulamayı ver. Çakışan düzenlemelerden kaçın. Aynı işi yalnız bağımsız karşılaştırma gerektiğinde tekrarlat. Sır erişimini, ödeme yapmayı, geri döndürülemez işlemleri ve `git push` görevini devretme. Zaman aşımında önce eldeki değişiklikleri ve çalışanın yazmayı bıraktığını doğrula. Aynı işi yeni bilgi olmadan tekrarlatma. Yalnız eksik kısmı devral veya devret.

## Alt ajan çıktısı

Kısa sonuç, kanıt, dosya ve satır referansları, ilk hata ve kalan riski iste. Ham araç protokolü, DSML, XML, araç çağrısı taklitleri, uzun dökümler veya özel düşünme kayıtları taşıma. Yanıt eksikse kaynaktan doğrula veya yetkili başka bir yöntemle devam et.
