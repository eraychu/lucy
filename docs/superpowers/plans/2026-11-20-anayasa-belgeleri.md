# Anayasa Belgeleri — Uygulama Planı (Adım 1/6)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eray'ın nihai anayasa direktifini Lucy'nin kalıcı belgelerine çelişkisiz işlemek.

**Architecture:**
- Direktif `docs/LUCY_VISION.md`'ye birebir Ek D olarak girer.
- İlkeleri vizyonun ilgili bölümlerine sade Türkçeyle işlenir.
- `CLAUDE.md`, tek çatı ADR (ADR-046), `ARCHITECTURE.md` §10, yol haritası ve handoff bu metinle hizalanır.
- Kod, bayrak ya da test değişmez.

**Tech Stack:** Markdown.

**Spec:** `docs/superpowers/specs/2026-11-20-anayasa-belgeleri-design.md`. Direktifin birebir metni:
`docs/superpowers/specs/2026-11-20-anayasa-direktifi-birebir.md`.

## Global Constraints
- **Değişen dosyalar:** yalnız `.md`. `CLAUDE.md` kuralı: belge değişikliğinde test ve lint ÇALIŞTIRILMAZ.
- **Commit/push yok** (Eray isteyince). `data/preferences.json` hiçbir zaman commit'e girmez.
- **Dil ve biçim:** Türkçe, sade cümleler.
  - Yeni ilke metinleri madde listesi ya da kısa paragraf olarak yazılır.
  - Eski karar silinmez. Değişen her eski karar "(ADR-046 ile değişti, 2026-11-20)" notuyla kalır.
- **Ek D:** `2026-11-20-anayasa-direktifi-birebir.md`'nin başlık satırı hariç tamamı, karakteri karakterine aynı.
- **Eray'ın kararları (birebir uygulanır):**
  - G-SEC: Otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalıdır. Canlı testte iki şey
    doğrulanınca açılır:
    - Eray'ın isteği onaysız çalışıyor.
    - Üç kırmızı çizgi çalışıyor (yıkım/para, dış veri komut değil, çekirdek güvende).
  - Eray adına dışa giden işler onaylıdır. Kapsam: Eray'ın hesabından e-posta ya da mesaj, Eray adına paylaşım,
    Eray'ın hesap ayarları. Bu ayrı bir çizgi değildir, 1. kırmızı çizginin parçasıdır (gönderilen geri alınamaz).
  - Lucy'nin kendi hesapları ve içerikleri serbesttir.
  - Sıra: 1 belgeler → 2 Claude beyni (`anthropic` paketi + `ANTHROPIC_API_KEY` kurulumu dahil) → 3 irade/pazarlık
    (C2 istek motoruyla birleşik) → 4 onaylar ve özerklik → 5 evrensel eller + görev motoru → 6 kendini geliştirme
    alanı. Canlı test en sonda.
- **Claude kararı (spec'te işaretli):**
  - Lucy'nin kendi eklentileri ve ajanları onaysız kurulur: STAGING ya da alt süreç → test → otomatik yedek →
    EXTENSIONS.
  - CORE'u değiştiren kod ayrı dalda Eray'ın incelemesini bekler.
- **Model kimlikleri:**
  - Sonnet 5.5 = `claude-sonnet-5-5`.
  - Opus 5.5 = `claude-opus-5-5`.
  - DeepSeek yalnız yedek zincirinde.
- **ADR numaraları:** ADR-045 "Lucy adı" için ayrılmış. Bu plan **ADR-046** kullanır.
- **Bütün vizyonda geçerli kurallar** (ADR-043/044 ile uyum):
  - Sayaç, kota ya da "N kez" yazılmaz.
  - Davranış iç durumdan doğar.
  - Anlama modeldedir.

## Review Focus
1. **Eski §17 maddesi:** "Dış mesajlar, satın almalar … açık onay ister" maddesi yeni §17 ile yan yana çelişkili
   biçimde kalmamalı. Beklenen: tek bir güncel liste; eskisi "ADR-046 ile değişti" notuyla.
2. **G-SEC'in eski açılış ölçütü:** "canlıda 'yapma' denenmiş" dört yerde yazılı (vizyon §17, `ARCHITECTURE.md`
   §10 madde 15, roadmap "Geçit: G-SEC", ADR-013). Hepsi yeni ölçüte işaret etmeli.
3. **Lucy'nin kodu:** `CLAUDE.md` "Lucy'nin ürettiği kod CORE'a doğrudan girmez: STAGING → test → onay" satırı
   yeni kararla çelişmemeli. Beklenen: eklenti onaysız, CORE değişikliği Eray incelemesi.
4. **Sabit sınırlar:** Görev motorunun sabit sınırları (`MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2`, `MAX_STEPS=10`,
   `MAX_AGENT_ROUNDS=36`, `MAX_TOOL_CALLS=55`) belgelerde hedef gibi anlatılmamalı. Beklenen: "5. adımda yalnız
   kısır döngü sigortasına iner" notu.
5. **Model:** "DeepSeek ana model" anlamına gelen güncel bir cümle kalmamalı. Tarihî kayıtlar ve Ek A/B/C birebir
   metinleri değişmez.

Bu plandaki her görevin doğrulaması, ilgili maddenin `grep` taramasını içerir.

---

### Task 1: Vizyon — Ek D ve yeni/yeniden yazılan bölümler

**Files:**
- Modify: `docs/LUCY_VISION.md`. Yerleri:
  - §1–§3: satır 30–99,
  - §5: satır 119,
  - §8 sonrası: satır 197–227,
  - §10–§11B: satır 250–316,
  - §17: satır 379–396,
  - §19: satır 440–450,
  - Ek C sonrası: dosya sonu.
- Read-only kaynak: `docs/superpowers/specs/2026-11-20-anayasa-direktifi-birebir.md`

**Interfaces:**
- Produces (sonraki görevler bu adları kullanır): §5A "Evrensel yetenekler", §8B "İrade: istek, pazarlık,
  tartışma", §10A "İş kalitesi", §17 "Güvenlik, onay ve özerklik", §19A "Zekâ önceliği ve israf yasağı",
  "Ek D — Eray'ın nihai anayasa direktifi (2026-11-20, Türkçe, birebir)".

- [ ] **Step 1: Ek D'yi ekle.**
  - Yer: dosyanın sonu, Ek C'den sonra.
  - Başlık: `## Ek D — Eray'ın nihai anayasa direktifi (2026-11-20, Türkçe, birebir)`.
  - Gövde: kaynak dosyanın ilk satırı (`# 🌌 …` başlığı) hariç tamamı. Kaynağın `##` başlıkları vizyonda
    `###`'e indirilir; başka hiçbir karakter değişmez.
  - Başa bir not satırı: `> Not: Vizyon bölümleri bu metni yorumlar; çelişki olursa bu metin geçerlidir.`
- [ ] **Step 2: §1–§3'e "Sıfır yapaylık" alt maddesini ekle.**
  - Yer: §3'ün sonu.
  - Yasaklar: ezber replik listesi; "ben bir yapay zekâyım" sızıntısı; her cümleyi soruyla bitirme refleksi;
    geçmişe ham `[anim/ifade]` etiketi; sesli cevabın sessizce yutulması.
  - Olumlu karşılığı: tepkiler tekil bilinçten, iç sesten, duygu ve ilişki hafızasından anlık doğar.
  - Bedensel kimlik cümlesi: SpringBone; `BasePosture` / `UpperOverlay` / `Face & Gaze` katmanları; pencere
    kenarına oturma.
- [ ] **Step 3: §5A "Evrensel yetenekler"i yaz.**
  - Yer: §5'ten sonra.
  - Tekil özellik ya da bot yasağı; kuralın kendisi: "dar senaryo için kod yazılmaz, temel yetenek genişletilir".
  - Üç temel parça:
    - **Duyular:** sıfır-token algı + süreç/pencere yaşam döngüsü + olay tetikli kare kasası.
    - **Eller:** vision, UI ağacı, fare/klavye, terminal/PowerShell, dosya, tarayıcı, web, ses/ekran kaydı,
      bellek; önlerinde yapay kategori engeli yok.
    - **Görev motoru:** yalnız kısır döngü sigortasıyla sınırlı; beceri hafızasıyla birlikte.
  - Üç örnek "hedef senaryo; özellik değil" başlığıyla, kısaltılmadan.
  - Not: "Görev motorundaki sabit sınırlar (ADR-041) 5. adımda kısır döngü sigortasına iner."
- [ ] **Step 4: §8B "İrade"yi yaz.**
  - Yer: §8A'dan sonra.
  - `istek_siddeti`; reddedilince hedef silinmez ve müzakere durumu doğar.
  - Dört tavır: yağ çekme/pazarlık, tartışma, diretme, gönülsüz geçiştirme (ukde iç seste ve ruh halinde kalır).
  - Tavır şunlardan doğar: istek şiddeti + duygu eksenleri + izlenimler (`core/mind/rapport.py`). Beden dili ve ses
    tonu eşlik eder.
  - Sayaç yasağı. İstisna: gerçek acil durum ve kritik sınırda oyunbaz inat yok.
  - Not: "Uygulama 3. adımda, ADR-044 istek motoruyla (C2) birlikte."
- [ ] **Step 5: §10A "İş kalitesi"ni yaz.**
  - Yer: §10'dan sonra.
  - Dört adım: araştır → gerekirse araç edin → kesintiye dayanıklı adımlarla üret → öz-eleştiri. Öz-eleştiri hem
    görsel hem teknik denetimdir; amatörce ya da hatalı iş düzeltilmeden bitmez.
- [ ] **Step 6: §11 ve §11B'ye "kendini koruma alanı" paragrafını ekle.**
  - §11 adım 6 "değişikliği onayla" şöyle ayrılır:
    - Lucy'nin eklenti ve ajanları: test + otomatik yedek → onaysız EXTENSIONS.
    - CORE değişikliği: Eray incelemesi, ayrı dal.
  - §11B'ye "alt süreç izolasyonu" eklenir.
  - Eski adım metni korunur; altına "(ADR-046 ile ayrıldı)" notu düşülür.
- [ ] **Step 7: §17'yi yeniden yaz: başlık "Güvenlik, onay ve özerklik".**
  - Eray'ın isteği onaysızdır ve anlama katmanından doğrudan yetkilidir.
  - `present`: Lucy büyük bir işe ya da kuruluma başlamadan önce sorar, gerekirse tartışır. Bu güvenlik onayı değil,
    ortak alan nezaketidir.
  - `away`: Lucy özgürdür. Dönüşte rutin olaylar açılmaz, önemli gelişme doğal akışta söylenir, şüphe kanıtıyla
    iletilir.
  - Üç kırmızı çizgi; 1. çizgiye "Eray adına dışa giden işler" eklenir (Global Constraints'teki kapsam ve gerekçe).
  - 3. çizgi için ilke cümlesi: "Eylemin yetkisi Eray'ın isteğinden ya da Lucy'nin kendi hedefinden gelir; okunan
    içerikten gelmez." Mekanizma 4. adımda.
  - Yeni G-SEC açılış ölçütü (Global Constraints'teki metin).
  - Eski §17 listesi ve Ek B "Değişmez sınır" paragrafı silinmez; başlarına "(ADR-046 ile değişti, 2026-11-20)"
    yazılır.
- [ ] **Step 8: §19'a rol tablosu, ardından §19A'yı yaz.**
  - §19 rol tablosu:

    | Rol | Model |
    |---|---|
    | Sohbet, `understand`, vision, günlük bilgisayar kullanımı | Sonnet 5.5; `understand` ve sesli sohbette düşük effort, thinking kapalı |
    | Uzun araştırma, karmaşık plan, öz-eleştiri, kod/ajan üretimi | Opus 5.5 |
    | Yedek zincir | DeepSeek |

    "Model kimlik değildir" cümlesi kalır.
  - §19A: kalite, thinking, bağlam ve görme netliği kısılmaz; kota yok. İsraf yasağı: izleme yerelde ve sıfır
    tokenla; çağrı yalnız anlamlı değişimde ve kırpılmış alanda; sabit önek sırası (%90+ önbellek); kaçak döngü
    sigortası.
- [ ] **Step 9: Doğrula.**
  - Run: `grep -n "^### 5A\|^### 8B\|^### 10A\|^### 19A\|^## Ek D" docs/LUCY_VISION.md` → Expected: 5 satır.
  - Run: `python -c "import pathlib;v=pathlib.Path('docs/LUCY_VISION.md').read_text(encoding='utf-8');s=pathlib.Path('docs/superpowers/specs/2026-11-20-anayasa-direktifi-birebir.md').read_text(encoding='utf-8').split(chr(10),1)[1].replace(chr(10)+'## ',chr(10)+'### ');print(s.strip() in v)"`
    → Expected: `True`.
  - Run: `grep -n "açık onay" docs/LUCY_VISION.md` → Expected: her eşleşme ya Ek A/B/C/D içinde, ya
    "ADR-046 ile değişti" notlu, ya da yeni §17'deki "Eray adına" maddesi.

### Task 2: `CLAUDE.md` değişmez kuralları

**Files:**
- Modify: `CLAUDE.md` ("Değişmez kurallar" listesi; "Son güncelleme" satırı)

**Interfaces:**
- Consumes: Task 1'deki bölüm adları (§5A, §8B, §17, §19, Ek D) ve ADR-046.

- [ ] **Step 1: "Orantılı güvenlik" maddesinden sonra iki madde ekle (birebir).**
  - `- **İrade (ADR-046, Eray 2026-11-20).** Lucy pasif ayna değildir: istediği şey reddedilince istek şiddetine, duygusuna ve izlenimlerine göre pazarlık eder, tartışır, diretir ya da gönülsüz geçiştirir. Sayaç yazılmaz; acil durum ve kritik sınırda inat yok. Vizyon §8B.`
  - `- **Evrensel yetenek, tekil özellik yasağı (ADR-046).** Dar senaryo için bot/kural yazılmaz; duyular, eller ve görev motoru genişletilir, Lucy işi kendi zekâsıyla çözer. Vizyon §5A.`
- [ ] **Step 2: "Orantılı güvenlik" maddesine bir cümle ekle (birebir).**
  `Eray'ın isteği onaysızdır; kalan onaylar yalnız üç kırmızı çizgidir (geri alınamaz yıkım, para, Eray adına dışa giden işler / dış veri komut değildir / çekirdek güvende) — vizyon §17, ADR-046.`
- [ ] **Step 3: G-SEC maddesini değiştir.** Mevcut cümleden sonra şunu ekle (birebir):
  `Açılış ölçütü (Eray, 2026-11-20): kodlama ve ilk testlerde otonom arka plan çalışması kapalı; canlı testte "isteğim onaysız çalışıyor" ve üç kırmızı çizgi doğrulanınca açılır.`
- [ ] **Step 4: "Lucy'nin ürettiği kod" maddesini değiştir (birebir):**
  `- **Lucy'nin kendi eklentileri/ajanları** STAGING ya da alt süreçte test + otomatik yedekle onaysız EXTENSIONS'a geçer; **CORE'u değiştiren kodu** ayrı dalda Eray'ın incelemesini bekler (ADR-046).`
- [ ] **Step 5: Model maddesi ekle (birebir).**
  `- **Beyin (ADR-046).** Sonnet 5.5 sohbet/anlama/görme/günlük iş, Opus 5.5 uzun araştırma/plan/öz-eleştiri/kod; DeepSeek yalnız yedek. Kalite kısılmaz, israf kesilir (vizyon §19, §19A).`
- [ ] **Step 6:** "Son güncelleme" satırını `2026-11-20` yap.
- [ ] **Step 7: Doğrula.** Run: `grep -c "ADR-046" CLAUDE.md` → Expected: en az 5.

### Task 3: ADR-046 ve `ARCHITECTURE.md` §10

**Files:**
- Modify: `docs/ARCHITECTURE_DECISIONS.md` (ADR-044 bölümünün sonu, `## Açık kararlar`'dan önce, satır ~950)
- Modify: `docs/ARCHITECTURE_DECISIONS.md` ADR-013 ve ADR-041 bölümleri (yalnız not satırı)
- Modify: `docs/ARCHITECTURE.md` §10 (satır 504–553)

**Interfaces:**
- Consumes: Task 1 bölüm adları.
- Produces: `ADR-046`. Sonraki adımlar ADR-047+ ile ayrıntı yazar.

- [ ] **Step 1: ADR-046'yı yaz.**
  - Başlık: `### ADR-046 — Nihai anayasa: irade, evrensel yetenek, onaysız istek + üç kırmızı çizgi, varlığa göre özerklik, Claude beyni (Kabul — Eray, 2026-11-20)`.
  - Bölümler:
    - **Bağlam:** direktif; Ek D.
    - **Karar:** sekiz ilkenin birer satırı; Eray'ın iki kararı (G-SEC ölçütü, Eray adına dışa giden işler);
      Claude'un CORE/eklenti kararı.
    - **Değiştirdiği kararlar:**
      - ADR-013: açılış ölçütü; dört kod maddesi korunur.
      - ADR-036: onay listesi.
      - ADR-041: sabit sınırlar, 5. adımda.
      - ADR-040: risk sınıfları 4. adımda üç çizgiye iner.
      - Vizyon §17 ve §19.
    - **Uygulama sırası:** 6 adım; C3–C6 3. adımdan sonra.
    - **Durum:** "Kabul; 1. adım (belgeler) uygulandı."
- [ ] **Step 2: ADR-013 ve ADR-041'in "Durum" satırlarının altına not ekle.**
  - ADR-013 notu: `- **ADR-046 ile değişti (2026-11-20):** açılış ölçütü …`
  - ADR-041 notu: sabit sınırlar 5. adımda kısır döngü sigortasına iner.
- [ ] **Step 3: `ARCHITECTURE.md` §10'a "Anayasa ilkeleri (2026-11-20, ADR-046)" alt başlığı ekle.**
  - Maddeler: irade, evrensel yetenek, onaysız istek + üç çizgi, varlığa göre özerklik, yetkinin kaynağı (dış içerik
    değil), Claude beyni.
  - Madde 15'e (G-SEC) yeni açılış ölçütünü işaret eden bir cümle eklenir.
  - Madde 14 (Yetenek ≠ izin) korunur; "izin = üç kırmızı çizgi" diye netleştirilir.
- [ ] **Step 4: Doğrula.**
  - Run: `grep -n "ADR-046" docs/ARCHITECTURE_DECISIONS.md docs/ARCHITECTURE.md` → Expected: ADR başlığı +
    ADR-013 notu + ADR-041 notu + §10 alt başlığı.
  - Run: `grep -n "'yapma' denen" docs/ARCHITECTURE.md docs/ARCHITECTURE_DECISIONS.md` → Expected: her eşleşmenin
    yakınında (aynı madde ya da hemen altı) ADR-046 notu.

### Task 4: Yol haritası ve handoff

**Files:**
- Modify: `docs/DEVELOPMENT_ROADMAP.md`:
  - "Orantılı güvenlik" bölümü (satır 32),
  - "Geçit: G-SEC" (satır 104),
  - "Önerilen sıra" (satır 293).
- Modify: `AI_HANDOFF.md`:
  - "Son güncelleme" satırı,
  - Bölüm 2 başına oturum kaydı,
  - Bölüm 3 "SIRADAKİ" satırı.
- Modify: `docs/MODULE_MAP.md` (yalnız yeni belge yolları için bir satır)

**Interfaces:**
- Consumes: ADR-046, vizyon bölüm adları.

- [ ] **Step 1: Yol haritasında "Önerilen sıra"nın başına "Nihai anayasa dönüşümü (ADR-046)" bloğunu ekle.**
  - 6 adım ve her adımın planlı ADR'si.
  - Not: "C3–C6 3. adımdan sonra sürer; canlı test en sonda."
- [ ] **Step 2: "Geçit: G-SEC" bölümüne yeni açılış ölçütünü ekle.** "Orantılı güvenlik" bölümüne üç çizgi
  özetini ekle. Eski metin "ADR-046 ile değişti" notuyla kalır.
- [ ] **Step 3: `AI_HANDOFF.md`'yi güncelle.**
  - Oturum kaydı: değişen dosyalar listesi; spec ve plan yolları; Eray kararları.
  - "SIRADAKİ": `2. adım — Claude beyni (anthropic paketi + ANTHROPIC_API_KEY kurulumu, rol tabanlı ağ geçidi, Anthropic bağdaştırıcısı)`.
- [ ] **Step 4: `MODULE_MAP.md`'ye satır ekle.**
  `| Anayasa direktifi ve adım tasarımları/planları | docs/LUCY_VISION.md Ek D, docs/superpowers/specs/, docs/superpowers/plans/ |`
- [ ] **Step 5: Doğrula.** Run: `grep -n "ADR-046" docs/DEVELOPMENT_ROADMAP.md AI_HANDOFF.md docs/MODULE_MAP.md`
  → Expected: her dosyada en az 1.

### Task 5: Çelişki taraması (son görev)

**Files:** salt okunur. Bulunan çelişki ilgili görevin dosyasında düzeltilir.

- [ ] **Step 1: Taramayı çalıştır.**
  Run: `grep -n -i "açık onay\|deepseek\|MAX_REPLANS\|'yapma' denen\|dış mesaj\|CORE'a doğrudan" CLAUDE.md docs/LUCY_VISION.md docs/ARCHITECTURE.md docs/ARCHITECTURE_DECISIONS.md docs/DEVELOPMENT_ROADMAP.md`
- [ ] **Step 2: Her eşleşmeyi sınıflandır.**
  - (a) Ek A/B/C/D birebir metni ya da tarihî kayıt → dokunma.
  - (b) "ADR-046 ile değişti" notlu → tamam.
  - (c) Güncel ve çelişkili → düzelt.

  Expected: (c) sınıfında 0 eşleşme kalır.
- [ ] **Step 3: Review Focus'un 5 maddesini tek tek işaretle.** Her madde için kanıt olarak dosya:satır yaz.
- [ ] **Step 4: Bitti.** Test ve lint çalıştırılmaz (yalnız `.md`). Commit yok; Eray'a değişen dosyalar listesi
  sunulur.
