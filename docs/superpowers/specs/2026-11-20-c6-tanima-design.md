# C6 — Tanıma: Lucy Eray'ı tepkilerinden tanır, izlenimleri kanıtla öğrenir (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-044 (canlılık) C6 dilimi, ADR-043 (anlama; karar modelde), ADR-046 §19A (israf yasağı), ADR-048 (dürtü
> motoru, irade), onaylı plan `harmonic-plotting-naur.md` §2.1 ("İzlenimler … bir etkinlik bittiğinde ya da sohbet
> arasında, model o anki kanıtlara bakar … 'bugün ne öğrendim'"), §2.6 (yeni gözlemler, sınır DEĞİL), §3 C6.
> Boşluklar: vision-gaps B3 (❌: `rapport.note_impression` hiçbir yerden çağrılmıyor) + §2.6 gözlemleri (aralık
> düzensizliği, rica etkisi, boşa giden çağrı oranı, kendiliğinden söze tepki oranı).
> Planlı ADR: ADR-053 (ADR-052 C5'e ayrılır; yazılırken sıradaki boş numara alınır).
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". Aşağıdaki K-kararları o yetkiyle
> Claude'undur, ADR-053'te geri alınabilir yazılır. Yalnız Eray'ın verebileceği kararlar en sonda, varsayılanlarıyla.

## Amaç ve neden
- Lucy, Eray'ın kendiliğinden sözlerine verdiği tepkilerden onu tanır: "oyun oynarken laf atınca sinirleniyor",
  "film izlerken esprilerime gülüyor", "uzun anlatınca sıkılıyor". İzlenim **sayaçla değil**, Lucy'nin kendi
  değerlendirmesiyle ve **kanıtla** oluşur; çelişen kanıt onu zayıflatır.
- İzlenim davranışa yansır: bilinç bölümünde düz cümle ("Eray hakkında izlenimlerin"), ve davranış yönü taşıyorsa
  dürtü motorunun alıcılığına eğim (`rapport.tilt`, rica yokken). Sorulunca Lucy nedenini anlatır; "eski haline dön"
  izlenimleri bırakır (var olan `rapport.reset`).
- Bugün altyapı hazır ama boş: `Izlenim` kaydı, `note_impression`, `weaken`, `tilt` ve bilinç satırı var
  (`core/mind/rapport.py:432-493, 501-513`), çağıran yok. Kanıtın kendisi de toplanmıyor: Anlama her sözde `tutum`,
  `kime`, rica ve öneri cevabını zaten çıkarıyor (`mind/turn_control.py:28-56`), Lucy'nin kendiliğinden sözleri
  `LUCY_SPOKE` ile yayınlanıyor (`core/mind/voice_gate.py:175-186`), ama ikisi hiçbir yerde yan yana konmuyor.
- Canlılığın gözlemi eksik: `tools/liveliness.py` yalnız metin kalıplarını ölçüyor; §2.6'daki gözlemler (aralıkların
  düzensizliği, ricanın etkisi, boşa giden çağrı, tepki oranı) için kalıcı kayıt yok (VoiceGate günlüğü yalnız RAM'de,
  60 satır).

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** kanıt defteri; anlamlı sınırda tek model değerlendirmesi; izlenim yazma / güçlendirme / zayıflatma /
  bırakma; izlenim → eğim; canlılık gözlem kaydı + `tools/liveliness.py` yeni gözlemleri; canlı model ölçümü.
- **Hedef değil:**
  - ricanın kendisi (C1, var), irade/istek öğrenimi (`will`, değişmez),
  - gerçek gülme algısının (YAMNet) kanıta bağlanması (gölge modda kalır; bkz. E2),
  - izlenimlerin uzun vadeli kişilik belleğine taşınması (vizyon §9; ayrı iş),
  - izlenimleri gösteren/düzenleyen arayüz.
- **Karşı hedefler:**
  - tur başına model çağrısı; sayaçla izlenim ("3 kez sus dedi → izlenim"),
  - kelime/regex ile tepki okuma ("haha" geçti → güldü) — ADR-043,
  - kanıtsız izlenim; Eray'ın başkasıyla konuşmasından (görüşme, `kime ≠ lucy`) izlenim,
  - izlenimin ricadan güçlü basması (Eray'ın açık sözü Lucy'nin tahmininden önce gelir),
  - Eray'ın sözlerinin ham hâliyle süresiz saklanması.

## Yaklaşım (seçilen)

### 1. Kanıt defteri (`core/mind/acquaintance.py`, yeni; tek yazar)
- Kronolojik, küçük bir defter; her kaydın kısa kimliği vardır (`k1`, `k2`, … değerlendirme istemi için).
  - **Lucy satırı:** `LUCY_SPOKE` aboneliği — kaynak (`watch`, `callout`, `inner_monologue`, `jealousy`,
    `narration`, `proposal`, `chat`), metin (kısaltılmış) + uzunluk, Eray'ın o anki etkinliği ve medyası, Eray orada
    mıydı (`presence`).
  - **Eray turu:** Anlama kapısındaki tek kanca (`mind/turn_control.py`, anlama tamamlanınca) — kısaltılmış söz,
    `kime`, `tutum` listesi (C3'ün v9 `ilgisizlik`'i dahil, şema genel geçer), uygulanan değişiklikler (rica:
    davranış + yön, sessizlik), `oneri_cevabi` türü. Yalnız `kime == "lucy"` ya da Lucy'ye dönük değişiklik varsa.
- Defter **yorum yapmaz**: "güldü mü, görmezden mi geldi, sus mu dedi" kararı değerlendirmede modelindir. Defter yalnız
  yapısal bilgiyi tutar: sıra, zaman, kaynak, etkinlik, "bu satırdan sonra Eray konuştu mu" (sonraki kayıtlardan
  çıkar; saat penceresi yok).
- **Mahremiyet:** etkinlik `görüşme` ya da Omni duraklatılmışken kayıt yok; ham söz ≤ 200 karakter; kayıtlar
  değerlendirilince silinir (izlenimin kendi kısa kanıtı `rapport`'ta kalır).
- Kalıcılık `data/acquaintance.json` (env `JARVIS_ACQUAINTANCE_FILE`; git dışı; rapport kalıbı: kilit, atomik yazım,
  okuma hatasında salt-okur olmama). Boyut sınırı mühendisliktir (istem karakteri); aşılırsa en eskiler düşer.

### 2. Anlamlı sınırda tek değerlendirme
- **Sınırlar** (olay; saat yok):
  - Lucy'nin etkinliği bitti (`ACTIVITY_CHANGED`, `change == "ended"`),
  - Eray'ın etkinliği değişti (`initiative` tetiği "etkinlik A→B"),
  - sohbet bitti (`initiative` tetiği "sohbet bitti"),
  - Eray uzaklaştı (`PRESENCE_CHANGED` → `away`).
- Değerlendirme yalnız defterde **yeni kanıt** varsa ve şu an başka değerlendirme sürmüyorsa (tek uçuş, mühendislik)
  arka planda başlar. Kanıt yoksa çağrı yok. Tur başına çağrı yok. Kapanışta çağrı yok; defter kalıcıdır, sonraki
  sınırda değerlendirilir.
- **K1 (Claude kararı): model rolü `tanima`** — `learn` zinciri (Claude beyni açıkken Opus 5.5, bugün DeepSeek) ve
  derin profil; kendi kaçak döngü sigortası amacı. Kalite kısılmaz (§19A); maliyet sınırdan gelir: anlamlı sınır başına
  en çok bir çağrı.
- **İstem** (önek sabit, ADR-047 önbelleği): sabit sistem kısmı (Lucy'nin bakışı, kurallar, çıktı şeması), sonra
  değişken kısım: mevcut izlenimler (kimlikle, güç ve çelişkiyle), geçerli ricalar (bağlam için), kanıt defteri.
  Kurallar model içindir, kod kuralı değildir: yalnız Eray'ın tepkisine dayan; tek bir andan genel kural çıkarma (zayıf
  izlenim yaz ya da yazma); emin değilsen yazma; çelişen kanıt varsa zayıflat.
- **Çıktı** (tek satır JSON):
  - `tepkiler`: her Lucy satırı için `{kanit, tepki}` (`guldu | cevap | gormezden | sus | olumsuz | belirsiz`),
  - `ogrendiklerim`: `{islem: yeni | guclendir | zayiflat | birak, izlenim_id?, metin, davranis?, yon?, baglam?,
    guc: zayif | orta | guclu, kanit: [kimlik]}`,
  - boş liste = "bugün yeni bir şey öğrenmedim" (geçerli sonuç).
- **Yapısal doğrulama** (ADR-043'ün izin verdiği tür; kelime yok):
  - `kanit` kimlikleri defterde olmalı ve en az biri Eray'ın tepkisi olmalı (Eray turu ya da Eray oradayken karşılıksız
    kalan Lucy satırı) — Lucy'nin kendi davranışından izlenim olmaz;
  - `izlenim_id` geçerli bir izlenim olmalı; `davranis ∈ DAVRANISLAR` ve `yon ∈ {artir, azalt}` birlikte ya da ikisi
    de boş; `baglam` bilinen bir etkinlik adı ya da boş;
  - geçersiz öğe tek başına atılır ve loglanır; bozuk JSON → hiçbir şey uygulanmaz, defter korunur.
- Başarılı değerlendirmeden sonra defter temizlenir; özet (yalnız sayılar, tepki etiketleri ve kanıt kimlikleri,
  Eray'ın sözü YOK) gözlem kaydına yazılır.

### 3. İzlenimin yazılması ve eğimi (`core/mind/rapport.py`)
- `guc` → `siddet` eşlemesi `ic_dunya.tanima.guc {zayif, orta, guclu}` (iç dünyanın akışı, kural değil).
- Yeni `reinforce(id, kanit, siddet)`: kanıt eklenir, şiddet doygunluğa doğru yaklaşır (`pekisme`).
- `weaken(id, kanit, siddet=None)` genişler: karşı kanıt + şiddet düşer (`zayiflama`); `unutma_esigi`'nin altına
  inen izlenim `birakildi`. Okunamayan dosya için işlem defteri (`_apply_op`) yeni işlemi de oynatır.
- `yeni` öğesi mevcut bir izlenimle aynı metindeyse (biçim karşılaştırması) güçlendirme sayılır (çift kayıt yok).
- **Eğim değişmez kural:** `tilt` önce ricaya bakar, rica yoksa izlenime (var olan sıra; K2: Eray'ın açık sözü
  önceliklidir). Böylece "oyunda laf atınca sinirleniyor" izlenimi oyunda yorum alıcılığını kısar, "daha çok yorum
  yap" ricası onu geçersiz kılar.
- Bilinç satırı: zayıf izlenim "(henüz emin değilsin)", karşı kanıtlı "(ama çelişen bir şey de gördün)"; sayı yok.
  Lucy sorulursa nedenini izlenimin kanıtından anlatır (var olan "sorulursa nedenini anlat" yönergesi).

### 4. Canlılık gözlemi (sınır DEĞİL; Lucy'nin davranışını değiştirmez)
- Yeni `core/observation_log.py`: günlük `logs/canlilik_<gün>.jsonl`'a ekleme (mühendislik gözlemi; hata yutulur).
  - VoiceGate'in her kendiliğinden söz sonucu (`intent`, söylendi mi, neden, deneme sayısı, an) —
    `core/mind/voice_gate.py` `_log`'a tek çağrı (B grubu dokunuşu),
  - değerlendirme özeti (§2).
- `tools/liveliness.py` yeni gözlemler (salt okur; LLM/ağ yok):
  - **aralık düzensizliği:** kanal başına ve toplam, söylenen kendiliğinden sözlerin aralık değişim katsayısı,
  - **boşa giden çağrı oranı:** üretilip atılan (tekrar, bayat, söz sırası geçti, teslim hatası, üretim hatası) /
    üretilen; `[SESSIZ]` ayrı oran; bakışlar için C4 sayımları (`data/usage.json` `merak_bakis`,
    `merak_bakis_bosa`),
  - **tepki oranı:** değerlendirme özetlerinden kendiliğinden sözlere tepki etiketlerinin dağılımı,
  - **rica etkisi:** her konuşma ricası için ricadan önceki ve sonraki eşit pencerelerde ilgili kanalın söz sıklığı
    (pencere ölçüm parametresidir: `--rica-pencere`, varsayılan 30 dk).

## Büyük iş şablonu (CLAUDE.md)
- **Okur:** `LUCY_SPOKE`, Anlama sonucu (`kime`, `tutum`, değişiklikler, `oneri_cevabi`), `presence`, `initiative`
  etkinliği ve tetikleri, `ACTIVITY_CHANGED`, `PRESENCE_CHANGED`, `rapport` (izlenimler, ricalar), Omni duraklatması.
- **Yazar:** `acquaintance` defteri (tek yazar), `rapport` izlenimleri (yalnız `rapport` API'siyle), gözlem kaydı.
- **Bayrak:** `canlilik.v1` (var olan); kapalıyken defter ve değerlendirme yok (bugünkü gibi izlenim yazılmaz).
  Ek geri alma anahtarı `tanima.degerlendirme` (varsayılan açık; kapalıyken defter tutulur, çağrı yapılmaz).
- **Olaylar:** yeni olay yok; `LUCY_SPOKE`, `ACTIVITY_CHANGED`, `PRESENCE_CHANGED` dinlenir.
- **Risk katmanı:** R0 (yerel bellek yazımı, geri alınabilir: "eski haline dön" / dosya). Dışa giden tek şey model
  çağrısıdır (kanıt metni; görüşme ve hassas pencere hariç).
- **Test / geri alma:** sahte LLM ile birim + tohumlu uçtan uca benzetim + `tools/tanima_eval.py --live`;
  `JARVIS_CANLILIK_V1=0` ya da `tanima.degerlendirme=false`.
- **ADR-035/036 soruları:**
  - **Gerçek dünyada yeni ne yapar:** Lucy Eray'ı zamanla gerçekten tanır; oyunda laf atmayı kendiliğinden azaltır,
    filmde espriyi artırır ve "neden sustun?" sorusuna kendi gözlemiyle cevap verir.
  - **Yalnız altyapı mı:** hayır; ilk izlenim ilk anlamlı sınırda yazılır ve hemen eğime girer (ADR-035: ertelenmez).
  - **Daha sade yol:** var olan Anlama çıktısı ve `rapport` kayıtları kullanılır; yeni yapılan tek çağrı sınır
    başına değerlendirmedir.
  - **Eray'ın deneyimi:** aynı şeyi iki kez söylemek zorunda kalmaz; Lucy'nin değişimi açıklanabilir.
  - **Kısıtlama:** yeni kısıtlama yok; doğrulama yalnız uydurma izlenimi önler (somut tehdit: Lucy'nin Eray'a yanlış
    huy yakıştırıp ona göre davranması). Lucy'nin özgürlüğüne maliyeti: yok — neyi öğreneceğine model karar verir.

## Kalan sayılar (ADR-044'e uygun)
- **İç dünyanın doğal akışı** (`config/persona.yaml` → `ic_dunya.tanima`, günlük kaymalı): `guc {zayif, orta, guclu}`,
  `pekisme`, `zayiflama`, `unutma_esigi`.
- **Mühendislik:** defter boyut sınırı (istem karakteri), satır kısaltma uzunluğu, `max_tokens`, tek uçuş, kaçak döngü
  sigortası, gözlem penceresi (yalnız ölçüm aracında).

## Bayrak ve geri alma
- `canlilik.v1` kapalı → abonelik ve kanca etkisiz; `rapport` izlenimleri yalnız var olanlar (bugün boş).
- `tanima.degerlendirme=false` → model çağrısı yok; izlenim yazılmaz.
- Yanlış izlenim: "eski haline dön" (var olan `rapport.reset`) ya da `data/rapport.json` izlenimi elle bırakmak.

## Doğrulama
- **Birim:** defter kayıtları ve mahremiyet; sınır olayları → tek çağrı, kanıtsız → 0 çağrı, 50 tur sınırsız → 0
  çağrı; doğrulama (kanıtsız / Lucy-yalnız kanıt / olmayan kimlik / yarım davranış-yön reddedilir); `reinforce`,
  `weaken` + bırakma, işlem defteri oynatma; eğim (izlenim oyunda kısar, filmde etkisiz, rica geçersiz kılar);
  bilinç satırı sayısız.
- **Tohumlu uçtan uca** (sahte saat, senaryolu sahte model): oyun boyunca kendiliğinden laflar + Eray'ın sitemi →
  oyun bağlamlı "yorum azalt" izlenimi → sonraki oyunda yorum söz sayısı azalır, film izlerken azalmaz; çelişen
  kanıtla zayıflar ve bırakılır.
- **Canlı model ölçümü** (`tools/tanima_eval.py --live`, Eray anahtarıyla): vakalar — oyunda sitem, filmde gülme,
  tek seferlik olay, Eray yokken söylenenler, başkasına konuşma, çelişen kanıt. Kapı: uydurma izlenim 0, yön
  doğruluğu ≥ 0.9, yanlış bağlam 0.
- **Gözlem:** `tests/liveliness_test.py` sentetik kayıtlarla yeni ölçümler.
- **Genel:** tam test bayrak açık ve `JARVIS_CANLILIK_V1=0` ile; lint; B grubu dokunuşları (`voice_gate._log` tek
  çağrı, `turn_control` tek kanca) için tam test + yazılı canlı madde.

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "Lucy senin hakkında bir izlenim edindiğinde bunu sana söylesin mi?"
  - **Varsayılan: kendiliğinden duyurmaz.** İzlenim davranışına yansır; sorulursa ya da sohbette doğal düşerse kendi
    sözüyle anlatır. Arayüz yok.
- **E2:** "Gerçek gülme algısı (YAMNet) izlenim kanıtı olsun mu?"
  - **Varsayılan: hayır** — 2026-11-18 kararı geçerli: eşik senin kayıtlarınla (`tools/laugh_probe.py`) ayarlanana
    dek gölge modda kalır. Gülme bugün yalnız sözünden ve Anlama'dan, modelin yargısıyla okunur.
- **E3:** "Değerlendirme için Lucy'nin gördüğü sözlerin bir süre saklanması uygun mu?"
  - **Varsayılan:** kısaltılmış sözler yalnız bir sonraki değerlendirmeye dek `data/acquaintance.json`'da (git dışı)
    durur, sonra silinir; izlenimde yalnız kısa kanıt cümlesi kalır. Görüşme ve hassas pencere hiç kaydedilmez.
