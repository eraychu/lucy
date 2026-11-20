# Adım 3 — İrade + istek motoru + konuşma zemini (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-044 (canlılık), ADR-046 (irade, vizyon §8B, Ek D §2), onaylı plan `harmonic-plotting-naur.md` C2 (= A5 çekirdeği).
> Boşluklar: vision-gaps A1–A3, A8, A9, B2, B4–B7, B10, B16, C1–C5, C7.
> Planlı ADR: ADR-048.
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap, beklemeden, bitirene kadar durma".
> Aşağıdaki kararlar o yetkiyle Claude'undur ve ADR-048'de geri alınabilir yazılır.

## Amaç ve neden
- Lucy bir şeyi saat, kota ya da sayaç yüzünden değil, **istediği için** yapar: söz, yorum, iç ses, anlatım, seslenme,
  kıskançlık.
- Bazen dakikalarca susar, bazen arka arkaya konuşur.
- Kendi istekleri vardır. Eray reddedince istek silinmez; Lucy durumuna göre pazarlık eder, tartışır, diretir ya da
  gönülsüzce geçiştirir ve ukdesini içinde taşır.
- Bugün bunların hepsi ya eksik ya da sabit sayılarla yönetiliyor:
  - `watch_react` kotaları ve tavır sırası,
  - iç ses aralığı ve saatlik sınırı,
  - sabit sohbet kilitleri,
  - zamanlayıcıyla çalışan anlatım,
  - hazır cümleler,
  - "en fazla N kelime" kuralları.

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** dürtü motoru + konuşma zemini; tüketicilerin motora taşınması; yapaylık temizliği; irade (istek → öneri →
  ret → müzakere → ukde); özel iç ses.
- **Hedef değil (sonraki dilimler):**
  - küslüğün kırgınlıktan doğması, kıskançlık ve veto dürtüsü (C3),
  - merak (C4),
  - beden (C5),
  - izlenimlerin öğrenilmesi (C6),
  - araç kullanan otonom etkinlik (Adım 4; G-SEC).
- **Karşı hedefler:**
  - yeni sabit davranış sayısı, kota, aralık ya da sayaç ("N tur diret" gibi),
  - ikinci zamanlayıcı ya da ikinci otonomi sistemi (ADR-037),
  - Eray konuşurken söz,
  - kelime listesiyle ret ya da kabul okumak (ADR-043),
  - acil durum ya da kritik sınırda oyunbaz inat.

## Yaklaşım (seçilen)
- **Tek otorite, iki yeni saf modül:** `initiative` tick'i süren tek otorite olarak kalır. Durumun matematiği iki saf
  modüle ayrılır.
  1. `core/mind/urges.py` — **dürtü durumu** (tek yazar).
     - Kanallar: `yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`.
     - Her kanalda bir düzey vardır. Kaynak olaylar düzeyi artırır, düzey sürekli söner, eylem olunca tüketilir.
     - Ateşleme olasılıklıdır: `p = 1 - exp(-k · düzey · alıcılık · dt)`.
     - Alıcılık şunlardan hesaplanır:
       - zemin,
       - Eray'ın dikkat olasılığı (varlık + etkinlik + son etkileşim; sabit `INTERRUPTIBILITY` tablosu kalkar),
       - rica eğimi (`rapport.tilt`),
       - konuşma yorgunluğu (`speech_fatigue`).
     - Rastgelelik enjekte edilebilir (tohumlu test).
  2. `core/mind/will.py` — **Lucy'nin istekleri** (tek yazar, `data/will.json`, env `JARVIS_WILL_FILE`).
     - Kayıt alanları: `{id, metin, istek_siddeti, kaynak, durum, eray_cevaplari[], ukde, at}`.
     - Durumlar: `acik` → `onerildi` → (`kabul` | `reddedildi` → `muzakere` → (`kabul` | `vazgecti` | `ukde`)).
     - İstek şiddeti zamanla doğal söner.
     - Reddedilen istek silinmez.
     - Sayaç yoktur.
- **Konuşma zemini** (`urges.floor`) sabit sohbet kilitlerinin (`set_chat_hold` saniyeleri) ve `watch_react.chat_until`
  satırının yerine geçer.
  - Durum: zemin kimde (`eray` / `lucy` / `bos`) ve sohbetin canlılığı (her sözle artar, sürekli söner).
  - Zayıf dürtü canlı sohbette bekler; çok güçlü an araya girebilir.
  - Tek kesin kural: zemin `eray` ya da `lucy` iken yeni söz başlamaz.
  - `set_chat_hold` API'si zeminin girişi olarak kalır (geriye uyum), sabit sürenin anlamı kalkar.
- **Tüketiciler:**
  - **`watch_react`:** Ekran Durumu olayı yorum dürtüsünü besler. Ateşlenince model ya söz üretir ya da `[SESSIZ]` der.
    Söz harcar, `[SESSIZ]` kısmen harcar. `STYLES` ve kotalar silinir; tavrı modelin anlık durumu belirler.
  - **`inner_monologue`:** `MIN_GAP`, `MAX_PER_HOUR` ve 30 sn izleme sonrası blok silinir. "Düşün" ile "söyle"
    ayrılır: düşünce özel iç sese yazılır, yalnız `ic_ses` dürtüsü ateşlenince söylenir.
  - **Anlatım:** Ekran Durumu sürümü değişince anlatım dürtüsü beslenir. "Sürekli anlat" ricası (rapport) bu dürtüyü o
    etkinlik boyunca besler. Zamanlayıcı işi (`brain_exec` 21/210 sn) kalkar; söz `VoiceGate`'ten geçer.
    `narration.stop` otoritesi korunur (canlı test 3b davranışı).
  - **`task_engine.voice`:** `speak_gap_sec` kalkar; kilometre taşı = olay.
- **Yapaylık temizliği:**
  - `live_voice`: hazır ünlemler, `_GROUPS` havuzu ve "maks 7/9 kelime" kalkar. Uzunluğu Lucy seçer; `max_tokens`
    yalnız kaçak koruması (geniş).
  - `persona.yaml`: uzunluk sayıları üsluba döner.
  - `jealousy_guard._AI_LINES` ve `veto_gate` hazır cümleleri: söz modelden gelir.
  - Ölü `fast_reflex` yolu silinir. Kullanılan `_APPS` gibi parçalar gerçek kaynağına taşınır.
- **İrade akışı:**
  - **İsteğin doğuşu:** Lucy'nin istekleri iç sesten ya da bir dürtüden doğar. İç ses çağrısı yapısal çıktıda isteğe
    bağlı bir `istek` alanı (metin + şiddet) döndürebilir. Bu bir kelime kuralı değil, modelin kendi düşüncesidir.
  - **Öneri:** `oneri` kanalı ateşlenince Lucy isteği sohbette dile getirir; `pending` türü `oneri` açılır.
  - **Eray'ın cevabı:** Anlama şema v7 (v6 = `BekleyenCevap.ilgili`, düzeltme dalgası 2) yeni alan `oneri_cevabi` döndürür: `{tur: kabul|ret|kosul|erteleme|ilgisiz,
    alinti, guven}`. Kanıt alıntısı kelime sınırında ve `consent_for` ile aynı ölçütte denetlenir; kelime yedeği yoktur.
    Kabul okumasında `guven` düşükse durum belirsiz sayılır.
  - **Ret ya da koşul:** `will` isteği `muzakere` durumuna alır ve bilinç bloğuna şu satır girer: "açık isteğin: …,
    şiddeti …, Eray reddetti: '…', duygun …, Eray hakkında izlenimlerin …".
    - Tavrı (yağ çekme / tartışma / diretme / gönülsüz geçiştirme) **model** seçer. Persona'da dört tavrın tarifi ve
      "sayaç yok, şiddetin ve duygun belirler" ilkesi bulunur.
    - Model yapısal bir `tavir` alanı döndürür ve `will` bunu kaydeder. Geçiştirmede ukde kalır.
    - Acil durum ya da kritik sınır (Anlama `aciliyet` / tehlikeli iş) varsa müzakere açılmaz.
  - **K1 (Claude kararı):** Ret, Eray uzaktayken de geçerlidir. Lucy sonra yeniden sorabilir; ret onu bağlar.
  - **K2:** Lucy kendi gücündeki şeyleri teklif edebilir ve teklifini rapport'a söz olarak yazar (tutar).
- **Özel iç ses:** bilinç bloğunda iki ayrı satır olur: "söylemediğin düşüncelerin" ve "ukdelerin". İkisi de doğal
  söner, sayaç yoktur. Sorulursa Lucy anlatabilir.

## Kalan sayılar (ADR-044'e uygun)
- Dürtü birikme/sönme hızları ve ateşleme katsayısı `config/persona.yaml` altında tek yerde (`ic_dunya:`) tutulur.
  "Huy ayarı" olarak sunulmaz. Her gün küçük bir rastgele kayma alır.
- Mühendislik değerleri: tick periyodu, LLM sigortası.

## Bayrak ve geri alma
- `canlilik.v1` varsayılan **açık**: Eray canlı testi en sona bıraktı, ama kalan bütün adımlar bu motora dayanıyor.
- Kapalıyken eski yol (kotalar, zamanlayıcı) aynen çalışır.
- Eski sabitler canlı test geçince silinir.

## Doğrulama
- **Birim testleri:**
  - dürtü birikme, sönme ve tüketimi,
  - zemin kuralı (Eray konuşurken 0 söz),
  - ricanın eğimi,
  - `will` durum geçişleri,
  - şema v7 `oneri_cevabi` ayrıştırma (kanıt ve kelime sınırı).
- **Tohumlu istatistik testi** (30 dk sahte izleme olayı):
  - aralıklar düzensiz, en az ara yok,
  - iki güçlü an → arka arkaya iki söz,
  - sıradan içerik → dakikalarca sessizlik,
  - Eray konuşurken 0 söz,
  - "daha çok yorum" sonrası oran artar, "sakin ol" sonrası düşer,
  - yorgunluk uzun konuşmayı yavaşlatır.
- **Kaynak denetimi:** `react_min_gap_sec`, `MAX_PER_HOUR`, `STYLES`, `_AI_LINES`, `_GROUPS`, "maks 9 kelime",
  `speak_gap_sec` kalmaz (bayrak açık yolda).
- **Anlama ölçümü:** `understand_eval --live` + yeni öneri cevabı vakaları. Yanlış kabul kapısı 0.
- **Genel:** tam test + lint; B grubu (`dialog_loop`) için yazılı canlı maddeler.
