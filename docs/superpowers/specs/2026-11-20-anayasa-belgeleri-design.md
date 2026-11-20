# Adım 1 — Anayasa belgeleri (kısa tasarım)

> Tarih: 2026-11-20. Kaynak: Eray'ın "LUCY — NİHAİ VİZYON, PSİKOLOJİ VE EVRENSEL OTONOM MİMARİ ANAYASASI" direktifi.
> Bu, altı adımlık dönüşümün ilk adımıdır:
> 1. anayasa belgeleri,
> 2. Claude beyni,
> 3. irade/pazarlık (C2 istek motoruyla birleşik),
> 4. onaylar ve özerklik,
> 5. evrensel eller ve görev motoru,
> 6. kendini geliştirme alanı.
>
> Yalnız belge değişir; kod değişmez.

## Amaç ve neden
- **Amaç:** Direktif, Lucy'nin değişmez nihai vizyonu olarak kalıcı belgelere girer. Sonraki beş adım bu metne
  dayanarak tasarlanır.
- **Neden:** Belgeler çelişirse her oturum farklı kurala göre çalışır. Örneğin eski §17 dış mesaja onay ister, G-SEC
  yalnız "yapma" testine bakar, görev motorunun sabit sınırları ADR-041'de yazılıdır.

## Hedefler / hedef olmayanlar
- **Hedef:** Direktifin her maddesi vizyonda yer bulur. `CLAUDE.md`, ADR'ler, mimari, yol haritası ve handoff
  birbiriyle çelişmez.
- **Hedef değil:** kod, bayrak, test. Model, onay ve görev motoru değişiklikleri 2–6. adımlarda yapılır.
- **Karşı hedef:**
  - Direktifi daraltmak ya da yumuşatmak.
  - Eski kararları sessizce silmek. Değişen her eski karar adıyla anılır.

## Yaklaşımlar
- **A (seçildi):** Direktif vizyona birebir **Ek D** olarak girer; ilkeler sade Türkçeyle ilgili bölümlere işlenir.
  Ek B ve Ek C de böyle girmişti. Vizyon tek yetkili kaynak kalır.
- **B:** Ayrı bir `LUCY_ANAYASA.md`. İki kaynak doğar ve zamanla ayrışır; bu yüzden elendi.
- **C:** Vizyonu baştan yazmak. Geçmiş kararların izi kaybolur; bu yüzden elendi.

## Kararlar
### Eray'ın kararları
1. Altı adımlık sıra onaylı.
2. **G-SEC:** Otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalı kalır. Canlıda açılması
   için canlı testte şu iki şeyin doğrulanması gerekir:
   - Eray'ın isteği onaysız çalışıyor.
   - Üç kırmızı çizgi çalışıyor (yıkım/para, dış veri komut değil, çekirdek güvende).

   Bu ölçüt ADR-013'teki eski açılış ölçütünün yerine geçer; ADR-013'ün dört kod maddesi korunur.
3. **Eray adına dışa giden işler onaylı kalır:**
   - Kapsam: Eray'ın hesabından e-posta ya da mesaj, Eray adına paylaşım, Eray'ın hesap ayarları.
   - Gerekçe: Gönderilen geri alınamaz. Bu yüzden ayrı bir dördüncü çizgi değil, 1. kırmızı çizginin parçasıdır.
   - Lucy'nin kendi hesapları ve kendi içerikleri serbesttir.
4. `anthropic` paketi ve `ANTHROPIC_API_KEY` kurulumu 2. adımın planına girer.

### Claude'un kararı (Eray düzeltebilir)
- **Lucy'nin kendi eklentileri ve ajanları onaysız kurulur.** Yol: STAGING ya da ayrı alt süreç → test → otomatik
  yedek → EXTENSIONS.
- **CORE'u değiştiren kod ayrı bir dalda Eray'ın incelemesini bekler.** "Çekirdek güvende" çizgisi böyle
  somutlaşır.

## Belge değişiklikleri
| Belge | Değişiklik |
|---|---|
| `docs/LUCY_VISION.md` | Ek D (birebir). §1–§3'e sıfır yapaylık yasak listesi. Yeni §5A Evrensel yetenekler (tekil özellik yasağı; duyular, eller, açık uçlu görev motoru + beceri hafızası; üç örnek "hedef senaryo"). Yeni §8B İrade (istek şiddeti, dört tavır, sayaç yasağı, acil durum/kritik sınır istisnası). Yeni §10A İş kalitesi (araştır, araç edin, adım adım üret, öz-eleştiri). §11/§11B kendini geliştirme (yukarıdaki karar). §17 yeniden: isteğe onay yok, varlığa göre özerklik, üç kırmızı çizgi + Eray adına dışa giden işler, yeni G-SEC ölçütü. §19 rol tablosu (Sonnet 5.5 / Opus 5.5 / DeepSeek yedek; model bağımsızlığı korunur). Yeni §19A Zekâ önceliği ve israf yasağı. |
| `CLAUDE.md` | Değişmez kurallara İrade ve Evrensel yetenek satırları. Orantılı güvenlik, G-SEC, "Lucy'nin kodu" ve model satırları güncellenir. Kısa kalır. |
| `docs/ARCHITECTURE_DECISIONS.md` | **ADR-046 Nihai anayasa.** Değiştirdiği kararlar: ADR-013 açılış ölçütü, ADR-036 onaylar, ADR-041 sabit sınırları (uygulama 5. adımda), vizyon §19 modelleri. Ayrıntı ADR'leri her adımda yazılır. |
| `docs/ARCHITECTURE.md` §10 | Değişmez ilkeler ADR-046 ile hizalanır. |
| `docs/DEVELOPMENT_ROADMAP.md` | Altı adımlık sıra; C3–C6'nın yeri; G-SEC yeni ölçütü. |
| `AI_HANDOFF.md` | Oturum kaydı + sıradaki iş. |

## Doğrulama
- Test ve lint yok (yalnız `.md`; `CLAUDE.md` kuralı).
- Kontrol, okumayla yapılır:
  - Direktifin 8 bölümünün her biri vizyonda bir yere bağlanıyor.
  - Eski kuralların hiçbiri çelişkili biçimde kalmıyor. Tarama: `grep` ile "açık onay", "G-SEC", "MAX_REPLANS",
    "DeepSeek" ve "dış mesaj" geçen yerler.
  - Ek D birebir.

## Builder'a kalan
Bölüm numaralandırmasının ayrıntısı, cümle düzeyi Türkçe ifade ve ADR metninin biçimi.
