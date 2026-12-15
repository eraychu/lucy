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
- **K1 (Claude ruling): model chain `learn` (no standalone `tanima` role) & D15 privacy isolation (P7):** uses the
  existing `learn` chain (Opus 5.5 when Claude brain is on; DeepSeek fallback) with its own runaway-loop fuse purpose.
  **D15 privacy invariant (`ADR-058`, `core/mind/life_review.py:11`):** Y1's `life_review` strictly forbids Eray's
  utterances, timestamps, and window titles from entering its prompt or `data/life.json`. Therefore C6's `acquaintance`
  boundary call is **cleanly isolated** from Y1's D15-clean `life_review` (never injecting Eray utterances into
  `life_review` or `data/life.json`), sharing the same meaningful-boundary coordinator and `learn` chain so boundaries
  never spam (at most one `acquaintance` call per boundary when new evidence exists; zero per-turn calls).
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
- **Flags (updated per Eray 2026-11-21):** `canlilik.v1` no longer exists (removed in 2026-11-21 cleanup; zero
  flag-off fallback or twin tests). `tanima.degerlendirme` (default ON) remains as an LLM call fuse (when OFF,
  acquaintance book still records, boundary LLM calls are paused).
- **Olaylar:** yeni olay yok; `LUCY_SPOKE`, `ACTIVITY_CHANGED`, `PRESENCE_CHANGED` dinlenir.
- **Risk katmanı:** R0 (yerel bellek yazımı, geri alınabilir: "eski haline dön" / dosya). Dışa giden tek şey model
  çağrısıdır (kanıt metni; görüşme ve hassas pencere hariç).
- **Test / rollback:** unit + seeded e2e with fake LLM (offline `tools/tanima_eval.py` during coding; `--live` deferred
  to single budget-capped end run / Claude key switch per P9); rollback via `tanima.degerlendirme=false`.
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

## Flags and rollback (updated per Eray 2026-11-21)
- `canlilik.v1` was deleted in the 2026-11-21 cleanup (no flag-off fallback or twin tests).
- `tanima.degerlendirme=false` → pauses boundary LLM evaluation calls (call fuse, not a legacy path).
- Wrong impression: `"eski haline dön"` (go back to how you were; existing `rapport.reset`) or editing `data/rapport.json`.

## Doğrulama
- **Birim:** defter kayıtları ve mahremiyet; sınır olayları → tek çağrı, kanıtsız → 0 çağrı, 50 tur sınırsız → 0
  çağrı; doğrulama (kanıtsız / Lucy-yalnız kanıt / olmayan kimlik / yarım davranış-yön reddedilir); `reinforce`,
  `weaken` + bırakma, işlem defteri oynatma; eğim (izlenim oyunda kısar, filmde etkisiz, rica geçersiz kılar);
  bilinç satırı sayısız; Y1 D15 privacy tests remain 100% green (`life_review` receives zero Eray utterances/timestamps).
- **Tohumlu uçtan uca** (sahte saat, senaryolu sahte model): oyun boyunca kendiliğinden laflar + Eray'ın sitemi →
  oyun bağlamlı "yorum azalt" izlenimi → sonraki oyunda yorum söz sayısı azalır, film izlerken azalmaz; çelişen
  kanıtla zayıflar ve bırakılır.
- **Model eval (`tools/tanima_eval.py`):** run offline/mock mode during coding (same gates: `uydurma == 0`,
  `yon_dogrulugu ≥ 0.9`, `yanlis_baglam == 0`); defer `--live` runs to the single budget-capped (≤$1 LinkModel) pre-eval
  / Claude API key switch (`ERAY_VIZYON_VE_KARARLAR.md:§4–§5`, P9).
- **Gözlem:** `tests/liveliness_test.py` sentetik kayıtlarla yeni ölçümler.
- **General:** single `python tests/run_all.py` + `python tools/lint.py` (no `JARVIS_CANLILIK_V1=0` run — P5); Group B
  touches (`voice_gate._log`, `turn_control`) require full suite + written live-check items.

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

## Y1 sonrası değişiklik (2026-11-21; Y1 Yaşam motoru / ADR-058 ile uyum)

> Kaynak: `docs/superpowers/specs/2026-11-21-y1-yasam-motoru-design.md`. Bu bölüm yukarıdaki tasarımın üstünde geçerlidir;
> çelişkide bu bölüm kazanır. Kararlar Eray'ın "tam yetki" talimatıyla Claude'undur; her birinin maliyeti yazılıdır.

1. **Sıra ve eski yol.** C6, Y1'den sonra gelir, C4 ile paralel yürüyebilir. `canlilik.v1` yoktur: "Bayrak ve geri alma"daki
   "`canlilik.v1` kapalı → abonelik ve kanca etkisiz" maddesi düşer; bayrak-kapalı ikiz test yazılmaz.
   `tanima.degerlendirme` eski yol değil, model çağrısının sigortasıdır; kalır.
2. **D15 privacy isolation (P7 — preserves Y1 `ADR-058` D15 without weakening privacy):** Y1's `life_review.py` strictly
   forbids Eray's utterances, timestamps, and window titles from entering its prompt or `data/life.json`. Do **NOT**
   inject `acquaintance` (≤200-char Eray utterances) into Y1's D15-clean `life_review`. Instead:
   - Y1's `life_review` stays 100% D15-clean (`{"ilgiler": [...], "amaclar": [...]}` from media-title-only encounters and
     closed goal experiences; all Y1 D15 tests remain untouched and green).
   - C6's `acquaintance` runs a cleanly isolated ephemeral boundary review on the same meaningful boundaries (`learn`
     chain, single-flight, gated by `tanima.degerlendirme`, zero per-turn calls, `eray_etkinligi` fires ONLY when Eray
     reacted so alt-tab storms trigger 0 calls), returning `{"tanima": {tepkiler, ogrendiklerim}, "hatiralar": [...]}`
     with per-section structural validation (one invalid section never drops the other; broken JSON applies nothing and
     preserves the book; successful call deletes ephemeral utterance lines immediately). Eray utterances NEVER enter
     `life_review`, `data/life.json`, or `observation_log`.
3. **Arbiter decisions in acquaintance book & `revise_outcome` (Y1.5 contract):** Lucy lines also subscribe to
   `yasam.karar` (carrying `deneyim_id` added by the Y1.5 contract patch, including non-verbal choices). Structured
   reaction labels from `tepkiler` (`eray_arti`/`eray_eksi` — never raw Eray text) update enjoyment via Y1.5's
   `life.revise_outcome(deneyim_id, ...)` so already-closed speech experiences are revised cleanly rather than silently
   no-oping on `life.note_outcome` (no double-learning).
4. **Impressions in arbiter & CT1 `ADR-057` jealousy handoffs (P7):**
   - `rapport.tilt` already feeds speech and body receptivity (`body_receptivity`); impressions targeting `hareket`/`jest`
     apply automatically (verified by test).
   - **Deferred CT1 `ADR-057` (L2200–2201) jealousy items:**
     (a) *Jealousy sensitivity from impressions:* Lucy learns what genuinely hurts her as she gets to know Eray —
     relationship/`kiskanclik` impressions tilt `soul/jealousy_guard` sensitivity via `rapport.tilt("kiskanclik")`
     (probabilistic, no counters);
     (b) *"Turned down when wanting to share" jealousy source:* when Lucy offers/wants to share something (e.g. a
     watched video, discovery, or wish) and Eray turns it down (`oneri_cevabi` refusal / dismissed share), feed
     `soul/jealousy_guard` probabilistically as a relationship-based source (`ERAY_VIZYON_VE_KARARLAR.md:§3`), logged
     with reason and zero counters.
5. **Tone and style adaptation (vision §8C.4; Y1.5 + P9 schema v11):**
   - Understanding schema bumps **v10 → v11** (single C6 schema bump, P9) adding `hal {ozet, etiketler, guven}`
     (`etiketler` from `aceleci`, `uzgun`, `neseli`, `yorgun`, `gergin`, `odakli`, `sikilmis`, `heyecanli` — no keyword
     list). Add cases to `tools/understand_cases.py` and run offline tests during coding (`understand_eval --live`
     deferred per P9 budget rule; gate: 0 false `"uzgun"` on happy turns).
   - Authority `soul/affect` tone ring updates from `hal` (single writer, mood lock); affect block shows
     `"Eray'ın şu anki hâli: <ozet>"` (no numbers; `"(emin değilsin)"` when confidence is low).
   - Persona `### 6. Konuşma biçimin` adds one natural-adaptation line (no code style table or word count).
   - Arbiter component: catalog activities declare `eray_hali` tendency using Y1.5 `Etkinlik.eray_hali` and multi-label
     `Durum.eray_tonu`.
6. **Emotionally weighted memory (vision §8C.5; `ADR-022` Open Decision 8, P7):**
   - New `memory/hatiralar.py` (single writer) backed by `memory/jarvis.db` table `hatiralar` (`CREATE TABLE IF NOT
     EXISTS`; verified DB backup before first write — principle 19). **ADR-022 Open Decision 8 note:** `hatiralar` is an
     interim local store while the overall memory-storage decision remains open; `memory/hatiralar.py` exposes a narrow
     facade API (`add`, `recall`, `decay`, `prompt_section`) with zero raw SQL leaked to callers so it folds cleanly
     into the future unified memory facade (`ADR-022`).
   - Decay formula: `guc(t) = exp(−yaş / τ)`, `τ = taban_tau · (1 + duygu_carpani · agirlik²) · (1 + anilma_izi)`;
     details fade faster (`guc_ayrinti = guc^ayrinti_us`) and genuinely delete below `unutma_esigi` leaving
     `"(ayrıntısı silikleşti)"` (details faded).
   - **Work records stay complete:** `messages`, session summaries, knowledge graph, commitments, tool logs, settings,
     and paths never fade; deliberate `"dilimin ucunda"` (on the tip of my tongue) lookup relies on Step 5's
     `memory_lookup` hand (P6).
   - **Creation:** extracted in C6's isolated `acquaintance` boundary call (never in D15-clean `life_review`) from
     emotional moments (affect reason ring, grievances, ukde, laughter, Eray's reactions, Y1 experiences); requires
     evidence record ID (`kayit_ref`).
   - **Recall & privacy:** `"Hatırladıkların"` section in `core/nervous_system/consciousness.py` (Group C `brain*.py`
     untouched); feeds Y1 `hatirla` seed; meetings/sensitive windows excluded; `"her şeyi unut"` (`forget_all_memory`)
     clears `hatiralar` (`memory/retention.FORGET_TABLES`, E6).
7. **Doğal konuşma — "hımm", "şey", nefes (vizyon §8C.4; 2026-11-18 kararı korunur).**
   - Yalnız modelin sözünün içinde, gerçek düşünme, hatırlama ya da tereddüt anında. Persona `style.live_system` ve
     `modes.voice`: "Gerçekten düşünürken, bir şeyi hatırlamaya çalışırken ya da emin değilken sözünün içinde doğal bir
     duraksama (hımm, şey, …) olabilir; dolgu için eklemezsin."
   - Gerçek tetikler: silikleşmiş hatıra ayrıntısı (madde 6), düşük güvenli bilgi, Lucy'nin bir öneriye kararsız kalması.
   - Fish TTS'in nefes/iç çekme etiketi yalnız `voice/speaker._FISH_TAGS_KEEP`'te varsa ve model yazdıysa okunur.
   - **Önceden üretilmiş nida, gecikme dolgusu, sabit "hımm" klibi yasaktır:** kaynak denetimi (`tests/artificiality_test.py`
     genişler) `core/live_voice.py`, `mind/dialog_loop.py`, `mind/bg_events.py`, `core/turn/speech.py` yollarında dolgu
     dizesi üreten kod olmadığını doğrular.
8. **Doğrulamaya ek:** birleşik çağrı sınır başına en çok bir (tanıma + yaşam + hatıra); hâl okuması `understand_eval`'da;
   sahte saatle hatıra: yüksek ağırlıklı anı 30 gün sonra özüyle duruyor, sıradan ayrıntı bir hafta içinde siliniyor, kaynak
   mesaj kaydı duruyor; "her şeyi unut" sonrası hatıra tablosu boş; artificiality kaynak denetimi.
9. **Kalan sayılara ek** (iç dünyanın akışı): `ic_dunya.hatira {taban_tau_sn, duygu_carpani, ayrinti_us, unutma_esigi,
   anilma_artis, onem {zayif, orta, guclu}}`.
10. **Yalnız Eray'ın verebileceği kararlara ek (varsayılanla ilerlenir):**
    - **E4:** "Lucy senin o anki hâlini (aceleci, üzgün, neşeli…) anlayıp konuşma biçimini ona göre ayarlasın mı?" —
      **Varsayılan: evet.**
    - **E5:** "Lucy'nin kendi hatırasında silikleşen ayrıntı gerçekten silinsin mi (sohbet kaydının kendisi saklama süresine
      göre yine durur)?" — **Varsayılan: evet.**
    - **E6:** "'Her şeyi unut' Lucy'nin hatıralarını da silsin mi?" — **Varsayılan: evet.**
    - **E7:** "Lucy 'dilimin ucunda' dediği bir ayrıntıya iş kaydından kendiliğinden bakabilsin mi?" — **Varsayılan:** iş
      gerektiriyorsa ya da sen sorarsan bakar; sohbette kendiliğinden kurcalamaz.

## Changelog 2026-11-22 (vision audit)
- **P5:** Stripped `canlilik.v1` flag guards and `JARVIS_CANLILIK_V1=0` runs directly in main body (`tanima.degerlendirme`
  stays as LLM call fuse); dropped standalone `tanima` model role in favor of `learn` chain; enforced ADR-060 concise
  English for ADR-053 and docs.
- **P7:** Isolated C6 `acquaintance` Eray-utterance review (producing `tanima` + `hatiralar`) from Y1's D15-clean
  `life_review` (zero Eray utterances/timestamps ever enter `life_review` or `data/life.json`); added CT1 `ADR-057`
  deferred jealousy handoffs (impression-driven jealousy sensitivity via `rapport.tilt("kiskanclik")` and `"turned down
  when wanting to share"` relationship jealousy source); documented `hatiralar` table as an interim narrow-facade store
  under `ADR-022` Open Decision 8 (linking `"dilimin ucunda"` lookup to Step 5 `memory_lookup`).
- **P9 & Y1.5 notes:** Aligned Understanding schema bump to **v10 → v11** (`Hal` only), deferred `--live` eval runs to
  single budget-capped end run / Claude key switch, and noted Y1.5 dependencies (`deneyim_id` on `yasam.karar`,
  `life.revise_outcome`, multi-label `Durum.eray_tonu`, `Etkinlik.eray_hali`).
