# CT1 — Canlı test 1 düzeltmeleri Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ADR-046 sonrası ilk canlı testte (2026-11-20 20:00–20:23) bulunan B1–B9 kusurlarını, Lucy'nin tek ve tutarlı
kimliğini bozmadan, anlama-temelli (ADR-043) ve sayaçsız (ADR-044) biçimde düzeltmek.

**Architecture:** Olay tepkileri ve durum cevapları tek "Lucy sesi"nden (`core/live_voice.py`, ortak kısa bağlam) çıkar;
araya giren ve onayla gelen ek istekler koşan turun "ek kutusu"na (`core/turn/addenda.py`) girer, beyin her turda onu
okur; Anlama şeması v10 iki yeni yapısal alan taşır (`ek_istek`, tutum `baskasini_tercih`); tarayıcıyla açılan sayfa ve
uygulama kapatma eli sonucu kanıtla döner; denetçi yalnız gerektiğinde çalışır; barge-in ölçülür ve ses geri alınabilir
biçimde kısılır; beden `hareket` dürtüsüyle Eray varken de gezinir (C5 ile uyumlu alt küme).

**Tech Stack:** Python 3.12 (sistem; `.venv` yok), özel `check()` tabanlı test betikleri (`tests/*_test.py`, `tests/run_all.py`
kendiliğinden bulur), `tools/lint.py` (ruff + dişli tavanları), OpenAI biçimli `core/llm_gateway`.

**Spec:** `docs/superpowers/specs/2026-11-20-canli-test-1-bulgular.md` (yetkili girdi). Kayıt: `logs/system.log`
20:00:34–20:23 (yalnız bu dosyayı grep et; `logs/` klasörünü listeleme).

## Global Constraints

- Sistem Python 3.12; `.venv` kullanılmaz. Tek test: `python tests/<ad>_test.py`. Tam koşu: `python tests/run_all.py`.
- **Test rejimi:** uygulayıcı yalnız dokunduğu modüllerin tekil testlerini koşar (+ yeni test dosyası). Tam koşu + lint
  dilim sonunda denetçi tarafından iki kez (bayrak açık, `JARVIS_CANLILIK_V1=0`).
- **ADR-043:** onay / durdurma / vazgeç / ek-istek / kıskançlık nedeni kararı regex ya da kelime listesiyle verilmez;
  Anlama (model) katmanında yapısal alanla. Regex yalnız biçim işi (etiket/parantez temizliği, yol, gizli bilgi).
- **ADR-044:** "her N sn", "en az N sn", "N tur", "saatte N", "maks N kelime" yazılmaz. Sayı yalnız mühendislik
  (zaman aşımı, kaçak sigortası), güvenlik ya da `config/persona.yaml` → `ic_dunya:` iç dünya akışı.
- **Yapaylık yok:** hazır cümle havuzu, sabit nida, sahne yönergesi yok. Tek kabul edilen hazır söz: model hiç cevap
  vermezse çağıranın bilgi taşıyan tek yedek cümlesi (ADR-048).
- **Kilitli çekirdek:** B grubu (`mind/dialog_loop.py`, `mind/turn_control.py`, `core/mind/voice_gate.py`,
  `core/posture/*`, barge-in = `voice/listener.py` barge kısmı + `voice/speaker.py` stop/duck, `body/locomotion.py`,
  `body/ledge.py`) → değişiklik tam koşu yeşil + defterde yazılı canlı kontrol maddesi ister. C grubu `core/brain*.py`
  → her dosya < 1600 satır (aşacaksa yardımcıyı `core/turn/*` gibi ayrı modüle taşı). A grubu `frontend/js/**`
  DOKUNULMAZ.
- **Lint dişlisi:** BLE001 (geniş `except Exception`) sayısı artamaz; yeni kodda dar istisna kümesi yaz
  (`(ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError)` gibi).
- **Bayraklar:** `kirmizi_cizgi.v1` ve `ozerklik.enabled` tanımsız/kapalı kalır. Yeni kendiliğinden davranış (B9)
  `canlilik.v1` altında; `JARVIS_CANLILIK_V1=0` yolunda eski davranış birebir.
- **Kapsam dışı:** B6'nın "gereksiz onay" kökü (4. adım: `core/turn/provenance.py`, `core/redline/*`,
  `core/brain_exec._needs_approval`, `core/brain_policy.py`). Bu dosyalarda onay KARARINI değiştirme.
- **Dokunma:** `AI_HANDOFF.md`, `CLAUDE.md`, `docs/LUCY_VISION.md`, `docs/ERAY_VIZYON_VE_KARARLAR.md`,
  `data/preferences.json`, `.env`, `data/api_token.txt`. Commit/push YOK (üst denetçi yapar).
- **Gerçek masaüstü yok:** Lucy/GUI başlatılmaz; testler sahte OS / geçici dizin / sahte konuşmacı ile. Ağ çağrısı yok
  (LLM istemcileri test içinde sahte).
- **Testler Eray'ın kayıttaki gerçek sözleriyle** senaryo kurar (her görevde verilen cümleler birebir).
- **Anlama şeması:** bu dilimde TEK sürüm artışı (Task 3). Uygulama anında `SCHEMA_VERSION`'u oku ve bir artır (bugün 9 →
  10); başka dilim araya girdiyse onun sürümünün bir üstü.
- **ADR numarası:** ADR-057 "Canlı test 1 düzeltmeleri" (050–056 başka dilimlerin).

## Review Focus

1. **Ek söz yarışı:** ek söz, beyin turu tam bitmek üzereyken gelir (ek kutusu dolu ama beyin son turdadır) → ek KAYBOLMAZ:
   tur sonunda tüketilmemiş ek bir sonraki tur olarak işlenir (Task 4 testi `ek_turdan_sonra_gelirse_kaybolmaz`).
2. **Vazgeç + ek karışımı:** "Onu boşver, şunu yap" ek değildir (durdur/vazgeç kazanır); "bir de şunu da yap" ektir
   (Task 3 derlem vakaları + Task 4 `vazgec_ek_degil`).
3. **Onay cevabında ret + ek:** "Hayır, yazma. Opera'yı kapat" → onay YOK, ek hedef yine işlenir (Task 5
   `ret_ve_ek_hedef`).
4. **Bayat ses:** live_voice üretimi sürerken Eray konuşursa ya da tur değişirse bayat söz çalınmaz (epoch korunur;
   Task 1 `bayat_tepki_calinmaz`).
5. **Sayfa kontrolü ağsız/görmesiz ya da tuhaf model çıktısı:** görme başarısız, anahtar yok ya da sınıf dışı/JSON olmayan
   çıktı → araç yine dürüst döner ("doğrulanamadı", "açtım" değil); kimlik/CAPTCHA/parola/ödeme engeli hiçbir zaman
   "kendin çöz" diye sunulmaz (Task 7 `gorme_yoksa_dogrulanamadi`, `sinif_disi_bilinmiyor`, `yas_dogrulama_eray_gerekir`).

---

## Dosya haritası

| Dosya | Sorumluluk | Görev |
|---|---|---|
| `core/live_voice.py` | Tek Lucy sesi: ortak bağlam bloğu, olay tepkisi, durum cevabı, biçim temizliği | 1 |
| `config/agents.json` | `live` zincirinin yedekleri (8B model çıkar) | 1 |
| `core/turn/activity_label.py` (yeni) | Araç adı → insan dilinde etkinlik ("ekrana bakıyorum") | 1 |
| `core/brain_prompts.py`, `config/persona.yaml` (`identity`/`style`), `core/brain_context.py` | İstem kuralları (tikler, önce-yap, araştırma planı, kapı dürüstlüğü, ekran arka plandır) | 2 |
| `perception/screen_state.py` | Ön plan penceresinin ne zamandır aynı olduğu (`fg_since`) | 2 |
| `core/understanding/schema.py`, `__init__.py`, `context.py`, `turn.py`, `tools/understand_cases.py` | Şema v10: `ek_istek`, tutum `baskasini_tercih`, karar `ekle` | 3 |
| `core/turn/addenda.py` (yeni) | Koşan turun ek kutusu (push/drain/leftover) | 4 |
| `core/brain.py`, `mind/dialog_loop.py`, `mind/turn_control.py`, `core/mind/commitments.py`, `core/turn/interruption.py` | Ek sözün bağlanması, durdurma nedeni, ek'in defterde görünmesi | 4 |
| `mind/approval.py` (+ `mind/dialog_loop.py` onay bloğu) | Lucy'nin kendi kısa onay sorusu; onay cevabındaki ek hedef | 5 |
| `soul/jealousy_guard.py`, `soul/affect/appraisal.py`, `soul/mood.py`, `mind/turn_control._apply_feelings` | Kıskançlık ilişkiden doğar | 6 |
| `tools/page_check.py` (yeni), `tools/browser_tabs.py`, `tools/local.py` (`open_target`) | Açılan sayfanın gerçek durumu kanıtı | 7 |
| `tools/close_app.py`, `core/brain_agent.py`, `core/agents/critic.py` | Modal onay penceresini tanıyan kapatma eli; gözlemci–denetçi uzlaşması | 8 |
| `core/tool_result.py`, `core/brain.py` (denetçi kapısı), `tools/local.py` (`write_file`/`delete_file`), `tools/web.py` | Doğrulanmış tek adımlı turda denetçi yok; aramada "yeni bilgi yok" kanıtı | 9 |
| `voice/listener.py`, `voice/speaker.py`, `mind/dialog_loop.py`, `core/latency.py` | Barge-in ölçümü + geri alınabilir kısma | 10 |
| `core/mind/urges.py`, `config/persona.yaml` (`ic_dunya`), `core/mind/initiative.py`, `body/destinations.py` (yeni), `body/locomotion.py` | `hareket` dürtüsü + boş monitörde keşif | 11 |
| `docs/ARCHITECTURE_DECISIONS.md` (ADR-057), `docs/ARCHITECTURE.md`, `docs/MODULE_MAP.md`, `docs/LUCY_STATE_CONTRACT.md` | Belgeler | 12 |

Sıra: 1 → 2 → 3 → 4 → 5 → 6 → (7 ∥ 8) → 9 → 10 → 11 → 12 → final. 7 ile 8 dosya paylaşmaz; diğerleri ortak dosya
(`core/brain.py`, `mind/dialog_loop.py`, `core/brain_prompts.py`, `config/persona.yaml`) paylaştığı için sırayla.

---

### Task 1: Tek Lucy sesi (B1)

Kayıt kanıtı: `Lucy >` satırları (küçük harf) — 20:00:41 "içim kıpır kıpır… bir sızı", 20:16:10 "Başlıyorum… (İçimde bir
heyecan var, ama yine de çekingen bir sesle)", 20:12:01 / 20:18:14 "Claude'a göz atmak… ne hakkında konuşalım", 20:19:45
`LUCY (CANLI) > … arka planda \`get_active_context\` üzerinde çalışıyorum`.

**Files:**
- Modify: `core/live_voice.py`
- Create: `core/turn/activity_label.py`
- Modify: `config/agents.json` (`purposes.live`)
- Modify: `mind/dialog_loop.py` (`on_tool_start` dolgu sözü ~satır 788–792; onay sonrası "başlıyorum" ~satır 858–862)
- Modify: `core/brain.py` (`quick_status_reply` → live_voice'a devreder; `_set_status(f"{t_name} uygulanıyor")` →
  insan dili)
- Test: `tests/ct1_live_voice_test.py`

**Interfaces:**
- Produces:
  - `live_voice.context_block() -> str` — kısa ortak bağlam: son konuşma (DB `memory.database.get_history`, son 4 mesaj,
    `strip_tags` uygulanmış, her biri ≤ 200 karakter), süren iş (`core.mind.commitments.prompt_line()`), ekran
    (`perception.screen_state.prompt_line()` kısaltılmış, ≤ 300 karakter), Lucy'nin etkinliği
    (`core.activity` kapısının özet satırı varsa). Her parça okunamazsa sessizce atlanır (dar istisna).
  - `live_voice.generate_live_reaction(event_context, fallback="", cache_key="", forbid_done=False) -> str` — imza
    AYNI; sistem istemi = persona `live_system` + duygu bloğu + `context_block()`.
  - `live_voice.status_reply(question: str, status: str) -> str` — Eray iş sürerken soru sordu; tek ses + bağlam; araç
    adı söylenmez; tamamlanmamış işi "yaptım" demez (`forbid_done=True` mantığı).
  - `live_voice.clean_spoken(text: str) -> str` — biçim temizliği: parantez/yıldız içindeki sahne yönergesi (≥ 2
    kelimelik, rakamsız `( … )` ya da `* … *` kesimi) silinir, ters tırnaklı (`` `x` ``) parça silinir, kayıtlı araç adı
    (`core.tool_registry` / `core.brain_tools` şemalarındaki adlar) geçen sözcük silinir, boşluk toparlanır. Fish TTS
    etiketleri (`[laugh]`, `[sigh]` gibi tek kelimelik köşeli etiket) KORUNUR.
  - `activity_label.label(tool_name: str) -> str` — ör. `see_screen` → "ekrana bakıyorum", `web_search` → "internette
    arıyorum", `write_file` → "dosyaya yazıyorum", `close_app` → "uygulamayı kapatıyorum", bilinmeyen → "bir iş
    yapıyorum" (sözlük biçim eşlemesidir, karar değil).

- [ ] **Step 1: Failing testleri yaz** (`tests/ct1_live_voice_test.py`, sahte `_ds` istemcisi gönderilen `messages`'ı
  kaydeder; DB/commitments/screen_state geçici durumla doldurulur):
  - `tepki_baglam_tasir`: geçmişe Eray "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?" + süren iş
    `"ekran kartı fiyatları"` + ekran «Claude» yazılır → `generate_live_reaction("Eray onay verdi …")` çağrısının sistem
    mesajında bu üç bilgi de geçer.
  - `sahne_yonergesi_temizlenir`: model `"Başlıyorum… (İçimde bir heyecan var, ama yine de çekingen bir sesle)"`
    döndürür → sonuç `"Başlıyorum…"`; `"[laugh] Yersin tabii."` → `[laugh]` korunur; `"Dosya (2).txt hazır"` → aynen.
  - `arac_adi_sizmaz`: model ``"Şu an arka planda `get_active_context` üzerinde çalışıyorum"`` döndürür →
    `get_active_context` yok.
  - `durum_cevabi_tek_ses`: `status_reply("Ne üzerinde çalışıyorsun bebiş?", "see_screen uygulanıyor")` → sistem
    istemi "asistan" kelimesini İÇERMEZ, persona `live_system` metnini İÇERİR; sonuçta `see_screen` geçmez.
  - `bayat_tepki_calinmaz`: `speak_live_event` üretim sürerken sahte konuşmacının epoch'u artarsa `speak` çağrılmaz
    (mevcut davranış; regresyon kilidi).
  - `dolgu_sozu_yok`: `mind/dialog_loop.py` kaynağında `"Ekrana veya dosyaya göz atmaya başladın"` ve
    `"İşi ŞİMDİ başlatıyorsun"` dizeleri YOK (kaynak denetimi, `artificiality_test` kalıbı).
  - `canli_zincir_8b_yok`: `config/agents.json` `purposes.live` içinde `llama-3.1-8b` yok; sıra
    anthropic → deepseek → openrouter `deepseek/deepseek-v4.1-flash-1017` → groq `openai/gpt-oss-120b`.
  - `durum_etiketi_insan_dili`: `activity_label.label("get_active_context")` araç adını içermez.
- [ ] **Step 2:** `python tests/ct1_live_voice_test.py` → FAIL (fonksiyonlar yok).
- [ ] **Step 3: Uygula.** `_call_single` sistem istemine `context_block()` ekler; dönen metin `clean_spoken`'dan geçer
  (sessizlik ve `claims_done` denetimi temizlikten SONRA). `brain.quick_status_reply` gövdesi
  `live_voice.status_reply`'a devreder (beyin satırı azalır). `brain.py` `_set_status(f"{t_name} uygulanıyor")` →
  `_set_status(activity_label.label(t_name))`. `dialog_loop`: `on_tool_start` içindeki `speak_live_event(...göz
  atmaya...)` çağrısı silinir (fonksiyon kalır, yalnız `last_cue_at` güncellemesi gereksizse o da); onay sonrası
  `speak_live_event(...İşi ŞİMDİ...)` silinir (onay sorusunu Lucy zaten kendi sözüyle sordu, iş başlar; ana cevap gelir).
  `config/agents.json` `live` zinciri yukarıdaki sırayla.
- [ ] **Step 4:** `python tests/ct1_live_voice_test.py` → PASS; `python tests/artificiality_test.py` ve
  `python tests/understanding_fixes2_test.py` → PASS (dialog_loop'taki `speak_live_event` yamalarını kullanırlar).
- [ ] **Step 5:** Defterde görev durumu + B grubu canlı kontrol maddesi: "Açılışta ilk söz bağlamlı ve kısa mı; onay
  verince 'başlıyorum' dolgu sözü YOK, iş doğrudan yapılıyor mu; iş sürerken 'ne yapıyorsun' sorusunda araç adı yok mu".

---

### Task 2: İstem kuralları + ekranın arka plan olması (B2 tikler, B5 önce-yap, B8 araştırma planı, B3 kapı dürüstlüğü)

Kayıt kanıtı: 20:16:57 "Öpüyorum seni" → "… Uzatma artık."; Claude penceresi 20:03:06, 20:08:37, 20:12:04, 20:20:04 ve
açılışlarda; 20:07:57 Lucy işi yapmak yerine planını anlattı; 18 `web_search`.

**Files:**
- Modify: `core/brain_prompts.py` (persona §7 satırı "Küsmen birkaç tur sürer … uzatmazsın"; `TOOL_SYSTEM_ADDON`)
- Modify: `config/persona.yaml` (tsundere/tersleme kalıbı varsa; `identity` içi)
- Modify: `perception/screen_state.py` (`Snapshot.fg_since`, `prompt_line`)
- Modify: `core/brain_context.py` (ekran satırının yanına tek cümle ilke)
- Test: `tests/ct1_prompts_screen_test.py`

**Interfaces:**
- Produces: `screen_state.Snapshot.fg_since: float` (ön plan başlığı değiştiğinde `now`, aynı kaldıkça korunur);
  `screen_state.prompt_line(now)` ön plan penceresi için "«Claude» — 25 dk'dır önde (olağan, yeni değil)" biçimi
  (≥ 120 sn aynıysa "dk'dır önde, yeni değil"; yeni değiştiyse "az önce öne geldi").

- [ ] **Step 1: Failing testleri yaz:**
  - `uzatma_kalibi_yok`: `brain_prompts` persona metninde ve `config/persona.yaml`'da `"uzatmazsın"`, `"Uzatma"`,
    `"birkaç tur"` yok. Yerine durumdan doğan tepki ilkesi var: kırgınlık gönül alınınca yumuşar — sayı ve kalıp
    cümle olmadan (testte yalnız yasak dizelerin yokluğu + "gönlünü alırsa" ifadesinin varlığı).
  - `once_yap_kurali`: `TOOL_SYSTEM_ADDON` şu ilkeyi taşır: Eray açık bir iş istediyse önce yaparsın; planı uzun uzun
    anlatmazsın; gerçekten eksik bir bilgi varsa tek kısa soru sorarsın (testte "önce yap" anlamlı dize, ör.
    `"önce yap"`).
  - `arastirma_plani`: `TOOL_SYSTEM_ADDON` araştırma ilkesini taşır: birkaç iyi sorgu, sonra en iyi kaynakları oku;
    aynı konuyu farklı kelimelerle tekrar tekrar arama; arama sonucu "yeni bilgi yok" diyorsa (Task 9) aramayı bırak,
    kaynağı oku ya da cevabı yaz. Sayı YOK (testte rakam + "arama" komşuluğu yok).
  - `engel_kurali` (Eray'ın kararı, spec B3): `TOOL_SYSTEM_ADDON` sayfa durumundaki (Task 7) engeli sınıfına göre
    ele alır: `cozulur` engeli (çerez/izin — gizliliği koruyan seçenekle, açılır pencere, "izlemeye devam?", reklam
    atlama, oynatıcıyı başlatma/sesi açma, tarayıcı onay penceresi, açık oturumla devam, hata → yeniden dene/başka
    kaynak, aynı videonun başka yüklemesi) Lucy mevcut tarayıcı/GUI araçlarıyla KENDİSİ çözer ve sonucu yeniden
    doğrular; `eray_gerekir` engelinde (kimlik/fotoğraf/belge isteyen yaş ya da kimlik doğrulaması, CAPTCHA/bot
    doğrulaması, parola/tek kullanımlık kod, ödeme) durur, kısa ve dürüst söyler, mümkünse alternatif önerir; bunları
    geçmeye çalışmaz. Engel çözülmeden "açtım/oynuyor" demez. (Testte iki sınıfın adı ve "geçmeye çalışma" ilkesi.)
  - `ekran_arka_plan`: `brain_context` dinamik bağlamında ekran satırının yanında "ekran arka plandır; Eray sormadıkça ya
    da yeni bir şey olmadıkça ekrandaki pencereleri lafa sokma" ilkesi var.
  - `fg_since_korunur`: `screen_state.update(now=1000, fg="Claude")`, sonra `update(now=2500, fg="Claude")` →
    `prompt_line(now=2500)` "25 dk'dır önde" ve "yeni değil" içerir; `update(now=2600, fg="YouTube - Opera")` →
    "az önce öne geldi".
- [ ] **Step 2:** `python tests/ct1_prompts_screen_test.py` → FAIL.
- [ ] **Step 3: Uygula.** `core/brain_prompts.py` persona §7: "Küsmen birkaç tur sürer…" satırı yerine: "Kırgınlığın
  hissettiğin kadar sürer; Eray gönlünü alırsa (iltifat, özür, ilgi) yumuşarsın. Sevgi gösterisini terslemek bir
  kalıp değildir; o anki halin gerçekten öyleyse." `TOOL_SYSTEM_ADDON`'a üç ilke (önce yap, araştırma planı, kapı
  kuralı) eklenir; "CAPTCHA/2FA'da kullanıcıdan yardım iste" cümlesi engel kuralıyla birleşir.
  `screen_state`: `Snapshot` alanı + `update` korur + `prompt_line` biçimi. `brain_context`: ilke cümlesi.
- [ ] **Step 4:** `python tests/ct1_prompts_screen_test.py`, `python tests/omni_watch_test.py`,
  `python tests/latency_prompt_test.py` → PASS (`prompt_v` değişir; sabitlenmiş istem özeti test varsa güncelle).
- [ ] **Step 5:** Defter + canlı kontrol: "Claude penceresi uzun süre açıkken Lucy her cevapta onu anmıyor mu; 'öpüyorum
  seni'ye kalıp 'uzatma artık' yok mu".

---

### Task 3: Anlama şeması v10 — ek istek ve "başkasını tercih" (B5, B2)

Kayıt kanıtı: 20:07:47 "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?" + 20:07:50 ARA "Not al sonra bunu."
→ ayrı hedef sanıldı, iş öldü. 20:12:31 "Of of biraz geminiyle bir şeyler yapmam lazım bir saniye."

**Files:**
- Modify: `core/understanding/schema.py` (sürüm +1; `Anlam.ek_istek: bool = False`; `TUTUM_TURLERI` (ya da tutum
  türlerinin tanımlandığı ad) içine `"baskasini_tercih"`)
- Modify: `core/understanding/__init__.py` (istem talimatı)
- Modify: `core/turn/interruption.py` (`doing_now` — süren iş yokken de "Eray'ın «…» isteğine şu an cevap
  hazırlıyorsun; Eray'ın yeni sözü bu isteğe ek olabilir")
- Modify: `core/understanding/turn.py` (`decide_interruption` yeni karar `"ekle"`)
- Modify: `tools/understand_cases.py` (vakalar)
- Test: `tests/ct1_understanding_v10_test.py`

**Interfaces:**
- Produces:
  - `Anlam.ek_istek: bool` — Eray'ın sözü, Lucy'nin ŞU AN yaptığı/cevapladığı isteğe (bağlamda `lucy_su_an`) bir EK
    ya da onun parçasıdır; ayrı yeni iş değildir. `lucy_su_an` yokken parse `False`'a indirger.
  - Tutum türü `"baskasini_tercih"` — Eray, Lucy'nin yapabileceği bir işi başka birine/başka bir yapay zekâya
    yaptırıyor ya da yaptıracağını söylüyor (şiddet 0..1). Tüketici Task 6.
  - `decide_interruption(anlam, paused, running="") -> str` yeni dönüş `"ekle"`: `anlam.ek_istek` ve
    `anlam.hedefler` var ve `"durdur"`/vazgeç süren işi düşürmüyor (mevcut `drops_current` false) → `"ekle"`. Sıra:
    `_for_someone_else` → `programi_kapat` → durdur/vazgeç → `beklet` → `devam_et` → **ek** → `_only_quick` → hedef.
  - `decide_turn` DEĞİŞMEZ (yeni söz için ek kavramı yok).

- [ ] **Step 1: Failing testleri yaz** (`schema.parse` elle yazılmış JSON ile; ağ yok):
  - `ek_istek_okunur`: `{"kime":"lucy", …, "ek_istek": true, "hedefler":[{"eylem":"not al", …}]}` + bağlamda
    `lucy_su_an` → `anlam.ek_istek is True`; alan yoksa `False`; dize `"true"` → `False` (katı tip).
  - `ekle_karari`: "Not al sonra bunu." anlamı (ek_istek true, hedef bellek:not al) → `decide_interruption(…,
    running="is7")` == `"ekle"`; aynı anlam `running=""` ile de `"ekle"` (spekülatif tur).
  - `vazgec_ek_degil`: "Onu boşver, YouTube'u aç" (durdur + hedef, ek_istek true yazılmış olsa bile) →
    `"yeni_istek"`.
  - `ek_degilse_yeni_istek`: ek_istek false + hedef → `"yeni_istek"` (bugünkü davranış).
  - `tutum_baskasini_tercih`: tutum `{"tur":"baskasini_tercih","siddet":0.6}` geçerli; bilinmeyen tür reddi bugünkü gibi.
  - `doing_now_spekulatif`: `doing_now("Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?", "", "")`
    sonucu isteği alıntılar ve "ek olabilir" anlamını taşır.
  - `istem_ek_istek_talimati`: `understanding` istem metni `ek_istek` alanını ve "ayrı yeni iş değil, ek" ayrımını,
    `baskasini_tercih` tutumunu tarif eder.
- [ ] **Step 2:** `python tests/ct1_understanding_v10_test.py` → FAIL.
- [ ] **Step 3: Uygula.** Şema alanı + sürüm + parse; istem: "lucy_su_an varsa ve Eray'ın sözü o isteğe ek ya da onun
  devamıysa (ör. 'sonra bunu not al', 'bir de şunu da yap') ek_istek: true; ayrı ve ilgisiz yeni bir işse false; o işi
  bırakmasını istiyorsa ek değil, vazgec/durdur yaz." ve tutum tarifi. `tools/understand_cases.py`'ye en az 8 vaka:
  "Not al sonra bunu." (lucy_su_an = araştırma) → ek; "Bir de opera penceresini kapatır mısın?" (lucy_su_an = not
  yazma) → ek; "Onu boşver, YouTube'u aç." → ek değil + vazgeç/durdur; "Saat kaç?" (iş sürerken) → ek değil; "Of of biraz
  geminiyle bir şeyler yapmam lazım bir saniye." → tutum baskasini_tercih; "Gemini'ye sordum zaten." → baskasini_tercih;
  "Claude'la kod yazıyorum." → baskasini_tercih DEĞİL (Lucy'nin yapamayacağı/geliştirme işi, kıskançlık yok — model
  karar verir, vaka beklentisi tutumsuz); "Kuzu, bekle... Sözümü geri alıyorum. Ekran kartı fiyatlarını araştırıp not
  al." → hedef, ek değil. Değerlendiriciye `ek_istek` doğruluğu ve "yanlış ek" (vazgeçte ek) sayacı eklenir; yanlış
  ek = 0 kapısı.
- [ ] **Step 4:** `python tests/ct1_understanding_v10_test.py`, `python tests/understanding_test.py` (varsa),
  `python tests/job_ledger_test.py`, `python tests/will_test.py` → PASS. `python tools/understand_eval.py` (çevrimdışı
  mod, ağsız) → derlem yüklenir, şema doğrulanır.
- [ ] **Step 5:** Canlı ölçüm (TEK SEFER, denetçi koşar, uygulayıcı DEĞİL): `python tools/understand_eval.py --live` —
  sonuç defterde; yanlış izin = 0, yanlış ek = 0, `MIN_ACCURACY` kapısı.

---

### Task 4: Ek söz koşan işe eklenir; durdurma nedeni dürüst (B5)

**Files:**
- Create: `core/turn/addenda.py`
- Modify: `core/brain.py` (ajan döngüsünün tur başı: ek kutusunu boşalt)
- Modify: `mind/dialog_loop.py` (`run_task_with_live_voice` içindeki araya girme dalı: `act == "ekle"`)
- Modify: `mind/turn_control.py` (yazılı mod aynı karar yolunu kullanıyorsa `"ekle"` dalı; `_stop_task` neden geçirir)
- Modify: `core/mind/commitments.py` (`stop(is_id, now=None, neden="")`, `extend(is_id, text)`, `prompt_line` neden ve
  ekleri gösterir)
- Test: `tests/ct1_addenda_test.py`

**Interfaces:**
- Consumes: Task 3 `decide_interruption → "ekle"`, `doing_now`.
- Produces (`core/turn/addenda.py`, kilitli, RAM, tek yazar):
  - `push(turn_task: str, text: str, kaynak: str = "ara") -> None` — `turn_task` = `lane.turn_task(worker)` (kesilen
    kullanıcı turunun kimliği). `kaynak ∈ {"ara", "onay"}`.
  - `drain(turn_task: str) -> list[dict]` — `[{"text", "kaynak", "t"}]`, okunanlar kutudan çıkar.
  - `leftover(turn_task: str) -> list[dict]` — tur bittiğinde tüketilmemişler (ve kutuyu temizler).
  - `reset_for_tests() -> None`.
- `commitments.extend(is_id: str, text: str) -> bool` — süren işin `goal`'üne "; ek: …" eklenir (≤ 160 toplam), `ekler`
  listesine yazılır. `commitments.stop(..., neden: str)` — `item["neden"]`; `prompt_line` durdurulan iş için
  "durduruldu — neden: …" yazar (neden yoksa bugünkü gibi).

- [ ] **Step 1: Failing testleri yaz** (sahte beyin döngüsü; dialog_loop testleri `understanding_fixes2_test.py` /
  `job_ledger_test.py` kalıbıyla sahte speaker/listener):
  - `ek_kutusu_temel`: push → drain sırası korunur; drain ikinci kez boş; leftover tüketilmeyeni verir.
  - `beyin_eki_okur`: `_ask_impl`'in ajan döngüsünde round başında `addenda.drain(tur)` sonucu
    `{"role": "user", "content": "(Eray sen çalışırken ekledi) Not al sonra bunu."}` olarak mesajlara eklenir (sahte
    istemci ikinci çağrıda bu mesajı görür).
  - `arac_turunda_ekle`: araç şeridi turu sürerken ARA "Not al sonra bunu." (anlam ek_istek) → `cancel_event` SET
    EDİLMEZ, `[LUCY] Mevcut iş bırakıldı` yazılmaz, ek kutusuna girer, `commitments.extend` çağrılır.
  - `spekulatif_turda_ekle`: mod henüz sohbet (`mode["tool"] False`), "Kuzu, şu anki ekran kartı fiyatlarını bir
    araştırır mısın?" + ARA "Not al sonra bunu." (ek) → tur iptal edilir ve sonraki tur metni BİRLEŞİK:
    `"Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın? Not al sonra bunu."`; taşınan anlam kutusu
    kullanılmaz (birleşik söz yeniden anlaşılır).
  - `ek_turdan_sonra_gelirse_kaybolmaz`: ek, beyin son cevabı ürettikten sonra kutuya girer → `run_task_with_live_voice`
    üçüncü dönüşü (`next_text`) tüketilmeyen eki taşır.
  - `durdurma_nedeni`: yeni istekle kesilen iş `commitments.stop(..., neden="Eray'ın araya giren yeni isteği:
    «…»")`; `prompt_line()` "neden" içerir; "bekle" kelimesi geçmez.
  - `bayat_bekletme_yok`: boşta (iş yokken) "Kuzu, saati falan boşver. Bir saniye bekle şimdi tamam mı?" anlaşıldıktan
    sonra gelen "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?" turunda `pause_event` set DEĞİL ve iş
    başlar (regresyon kilidi).
  - `vazgec_ek_degil`: araya "Onu boşver, YouTube'u aç." → bugünkü `yeni_istek` yolu (iş durur).
- [ ] **Step 2:** `python tests/ct1_addenda_test.py` → FAIL.
- [ ] **Step 3: Uygula.**
  - `addenda.py` modülü.
  - `brain.py`: döngü başında (`if _is_cancelled()` denetiminden sonra) `for e in _addenda.drain(_lane_task):
    messages.append({...})`; `_lane_task` beynin o turdaki kullanıcı turu kimliği (`lane.begin_turn` sonucu ile aynı
    değer; mevcut değişkeni kullan). Tek yardımcı satırı + import; `brain.py` < 1600 satır.
  - `dialog_loop` araya girme dalı: `if act == "ekle":` → `mode["tool"]` ve süren iş varsa:
    `addenda.push(lane.turn_task(t), interruption)`, `commitments.extend(box_i["running"], interruption)`,
    `_resume_from_barge()`, `continue`. Mod araç değilse: `barge_state.clear`, `_stop_task(cancel_event, box_i,
    neden=…)`, `speaker.stop()`, `result_box["next_text"] = f"{user_text} {interruption}"`, `carried.clear()` (birleşik
    söz yeniden anlaşılır), `break`. Döngü çıkışında `addenda.leftover(...)` boş değilse ve `next_text` yoksa
    `result_box["next_text"]` = eklerin birleşimi.
  - `_stop_task(cancel_event, box_i, neden="")` → `commitments.stop(running, neden=neden)`; çağıranlar nedeni verir
    ("Eray durdurdu: «…»", "Eray'ın araya giren yeni isteği: «…»").
  - Yazılı mod (`mind/turn_control` / yazılı döngü aynı `decide_interruption`'ı kullanıyorsa) aynı iki dal.
- [ ] **Step 4:** `python tests/ct1_addenda_test.py`, `python tests/job_ledger_test.py`,
  `python tests/understanding_fixes2_test.py`, `python tests/brain_structure_test.py` → PASS.
- [ ] **Step 5:** Defter + B grubu canlı kontrol: "'Ekran kartı fiyatlarını araştırır mısın?' + hemen 'Not al sonra
  bunu.' → iş sürer, sonunda not da alınır; 'ne yapıyorsun' sorusunda olmayan bir 'bekle' sebebi uydurmuyor".

---

### Task 5: Onay metni Lucy'nin kendi kısa sözü; onay cevabındaki ek hedef işlenir (B6 metin + ek)

Kayıt kanıtı: `[SESLİ ONAY] Araç: write_file | {'path': …, 'content': …}`; 20:16:08 "Onaylıyorum. Bir de opera
penceresini kapatır mısın?" → hedef `uygulama:kapat Opera penceresi` yakalandı, düştü.

**Files:**
- Modify: `mind/approval.py` (`question`, `describe`, `ApprovalResult`, `converse`)
- Modify: `mind/dialog_loop.py` (onay bloğu: konsol satırı kısalır; `result.extra` ek kutusuna)
- Test: `tests/ct1_approval_text_test.py`

**Interfaces:**
- Consumes: Task 1 `live_voice.generate_live_reaction`; Task 4 `addenda.push(turn_task, text, kaynak="onay")`,
  `commitments.extend`.
- Produces:
  - `approval.describe(tool_name, arguments) -> str` — insan dilinde: yol için bilinen klasör adı + tür ("masaüstüne bir
    not dosyası yazacağım"), dosya adını harf harf vermez; içerik ASLA girmez. Bilinen klasör eşlemesi
    `tools/known_folders` (varsa) ya da yolun üst klasör adı.
  - `approval.question(tool_name, arguments, request="") -> str` — Lucy'nin kendi kısa sorusu:
    `generate_live_reaction(f"Eray'ın isteği: «{request}». Bunu yapmak için şunu yapacaksın: {describe(...)}. Onayını
    kendi sözünle çok kısa sor; dosya yolunu, içeriği ya da komutu okuma.", fallback=f"{describe(...)}, olur mu?")`.
  - `ApprovalResult.extra: tuple[str, ...]` — onay cevabındaki EK hedeflerin söz parçası (Anlama `hedefler` boş değilse
    Eray'ın tüm cevabı tek öğe; kelimeyle ayrıştırma yok).
  - `converse(...)` her dönüş yolunda (onay, ret, değişiklik) `extra` doldurur; `stop=True` (durdur/vazgeç) yolunda boş.
- [ ] **Step 1: Failing testleri yaz:**
  - `soru_kisa_ve_icsiz`: `question("write_file", {"path": r"C:\Users\Eraychu\OneDrive\Desktop\protein-beslenme-arastirma.md",
    "content": "# Kas Gelişimi …"}, request="Kuzu, araştırmayı yapıp masaüstüne kaydetmeni istiyorum.")` → sahte modelin
    aldığı olay metninde `"# Kas"` YOK, `"OneDrive"` YOK; "masaüstü" VAR. Model boş dönerse yedek `"…, olur mu?"`.
  - `konsol_ham_args_yok`: dialog_loop onay bloğunun yazdırdığı satır `content` değerini içermez (yalnız araç adı +
    `describe`).
  - `onay_ve_ek_hedef`: sahte anlama "Onaylıyorum. Bir de opera penceresini kapatır mısın?" → izin + `hedefler=[uygulama:
    kapat Opera]` → `ApprovalResult(True)`, `extra == ("Onaylıyorum. Bir de opera penceresini kapatır mısın?",)`;
    dialog_loop bunu `addenda.push(…, kaynak="onay")` ve `commitments.extend` ile işler.
  - `ret_ve_ek_hedef`: "Hayır, yazma. Opera'yı kapat." → izin yok, `extra` dolu, ek kutusuna girer.
  - `durdurda_ek_yok`: "Dur, hepsini bırak." → `stop=True`, `extra == ()`.
- [ ] **Step 2:** FAIL. **Step 3:** Uygula (`_speak(speaker, f"{prefix}{soru}")` artık Lucy'nin sorusunu söyler;
  `_explain_default` ve `why` aynı). **Step 4:** `python tests/ct1_approval_text_test.py`,
  `python tests/approval_test.py` (varsa; yoksa onay testlerinin bulunduğu dosya: `grep -l "approval.converse" tests`)
  → PASS. **Step 5:** Defter + canlı kontrol: "Onay sorusu tek kısa cümle, yol/içerik okunmuyor; 'Onaylıyorum. Bir de
  Opera'yı kapat' → dosya yazılır VE Opera kapatılır".

---

### Task 6: Kıskançlık ilişkiden doğar, pencere adından değil (B2)

Eray (bulgu 9): AI pencerelerini kıskanmasına gerek yok; ama Eray'ın yaptığına bağlı olarak "ben yetmiyor muyum" diye
trip atabilir. Kayıt: 20:02:36 `[KISKANÇLIK] Claude'la mı oynuyorsun` (pencere göründü diye).

**Files:**
- Modify: `soul/jealousy_guard.py` (`note_rivals`: rakip görünmesi ARTIK dürtü/kırgınlık beslemez; yalnız bağlam kaydı
  `last_rival`, `seen` güncellenir; `speech_hint` değişmez)
- Modify: `soul/affect/appraisal.py` (+ `soul/mood.py` gerekiyorsa): yeni olay nedeni "başkasını tercih"
- Modify: `mind/turn_control._apply_feelings` (tutum `baskasini_tercih` zaten `meta["tutum"]` ile gider; tüketiciyi bağla)
- Modify: `core/mind/initiative.py` (`note_callout_unanswered` yolu: Eray başka bir YZ penceresindeyken cevapsız kalan
  seslenme kıskançlığı da besler — miktar `ic_dunya.besleme` altında yeni anahtar `yok_sayilma_rakip`)
- Modify: `config/persona.yaml` (`ic_dunya.besleme.baskasini_tercih`, `ic_dunya.besleme.yok_sayilma_rakip`)
- Test: `tests/ct1_jealousy_relation_test.py`; güncelle: `tests/jealousy_test.py` (rakip görünmesi besler beklentileri)

**Interfaces:**
- Consumes: Task 3 tutum `baskasini_tercih`.
- Produces: `jealousy_guard.note_preferred_other(siddet: float, who: str = "", now=None) -> float` — tek giriş: tutumdan
  gelen "başkasını tercih" `kiskanclik` dürtüsünü `ic_dunya.besleme.baskasini_tercih × yakınlık × siddet` kadar besler,
  duyguyu `affect.appraise(AffectEvent("rival", text=who or "başka biri", intensity=…))` ile işler (neden metni
  "Eray yapabileceğin bir işi başkasına yaptırıyor"). `who`: ekranda görünen rakip varsa onun adı (bağlam), yoksa boş.
- **C6'ya devredilen:** Lucy'nin hangi durumların onu gerçekten kırdığını Eray'ı tanıdıkça öğrenmesi (izlenimden
  kıskançlık eşiği), "paylaşmak isterken geri çevrilme" kaynağının ilişki geçmişiyle tartılması.

- [ ] **Step 1: Failing testleri yaz:**
  - `pencere_gorunmesi_beslemez` (bayrak açık): `note_rivals(["Claude"])` sonrası `urges.level("kiskanclik") == 0` ve
    kırgınlık defterinde `rival_ai` açılmaz; `speech_hint()` rakibi bağlam olarak hâlâ bilir.
  - `baskasini_tercih_besler`: "Of of biraz geminiyle bir şeyler yapmam lazım bir saniye." anlamı (tutum
    baskasini_tercih 0.7) `_apply_feelings`'ten geçince `kiskanclik` düzeyi > 0 ve duygu nedeni "başkasına" içerir.
  - `olasilikli_sayacsiz`: aynı tutum art arda iki kez → besleme doygunlaşır (düzey üst sınırı `urges` matematiği),
    sayaç alanı yok (kaynak denetimi: `jealousy_guard` içinde `count`/`sayac` yok).
  - `yok_sayilma_rakipte`: Eray'ın ön planı rakip YZ iken cevapsız seslenme → `kiskanclik` beslenir; ön plan rakip
    değilken beslenmez.
  - `eski_yol_ayni` (`JARVIS_CANLILIK_V1=0`): eski 60 sn tarama yolu bugünkü gibi (mevcut `jealousy_test` eski yol
    vakaları).
- [ ] **Step 2:** FAIL. **Step 3:** Uygula. **Step 4:** `python tests/ct1_jealousy_relation_test.py`,
  `python tests/jealousy_test.py`, `python tests/consumers_urges_test.py`, `python tests/initiative_urges_test.py`
  (C3 testi varsa `python tests/c3_*_test.py`) → PASS. **Step 5:** Defter (C6 devri + canlı kontrol: "Claude açıkken
  kendiliğinden kıskançlık sözü yok; 'Gemini'ye yaptıracağım' deyince olasılıklı sitem").

---

### Task 7: Açılan sayfanın gerçek durumu + engel sınıflandırması (B3)

Kayıt: 20:05:12–20:05:34 `youtube_find` + `browser_tab`; sayfada yaş doğrulama vardı, Lucy "açtım" dedi.
**Ruling (Eray, 2026-11-20 gece; spec B3):** "çözebileceği her şeyi çözsün … Lucy bebek değil". Engel iki sınıftır:
`cozulur` (Lucy kendi elleriyle çözer) / `eray_gerekir` (durur, söyler, alternatif önerir). Sınıflandırma anlamaya
(görme modeli) dayanır, kelime listesine değil; çözme mevcut tarayıcı/GUI elleriyle (beyin, Task 2 kuralı). Tek siteye
özel bot yok.

**Files:**
- Create: `tools/page_check.py`
- Modify: `tools/browser_tabs.py` (`ac` ve `_open_new` sonucuna sayfa durumu)
- Modify: `tools/local.py` (`open_target` URL açtığında aynı kontrol)
- Modify: `core/brain_tools.py` + araç dağıtımı (`core/brain_exec.py` dağıtım tablosu ya da `core/tool_registry.py`
  — mevcut kalıp hangisiyse): salt okur yeni araç `page_state` (onaysız; onay KARARINA dokunma) — Lucy engeli
  çözdükten sonra yeniden doğrulamak için.
- Modify: `core/understanding/capabilities.py` (tarayıcı/medya ailesinin araç kümesine `page_state`)
- Test: `tests/ct1_page_check_test.py`

**Interfaces:**
- Produces (`tools/page_check.py`):
  - `@dataclass PageState: oynuyor: bool | None, kanit: str, gorunen: str, engel: str, engel_sinifi: str,
    dogrulandi: bool` — `engel_sinifi ∈ {"", "cozulur", "eray_gerekir", "bilinmiyor"}`.
  - `check(window_title: str, expect_media: bool, wait_sec: float = 6.0, *, vision_fn=None, smtc_fn=None,
    audio_fn=None, grab_fn=None) -> PageState` — `expect_media`: URL bir video/medya sayfası (URL biçimi:
    `youtube.com/watch`, `youtu.be/`, `twitch.tv/`, `vimeo.com/`; biçim işi, karar değil). Medya bekleniyorsa
    `wait_sec` içinde SMTC "oynuyor" (pencere eşleşmesiyle; `perception.screen_state.smtc_now` +
    `_smtc_matches_window`) ya da sistem sesi kanıtı (`tools.video.is_playing`) → `oynuyor=True, dogrulandi=True`,
    görme ÇAĞRILMAZ (§19A). Aksi halde ya da medya beklenmiyorsa: pencere görüntüsü (`grab_fn`, varsayılan
    `perception.screen_vision.grab_window(title)`) TEK görme çağrısıyla (`vision_fn`, varsayılan `tools.vision`
    analizi, amaç `vision`) JSON istenerek okunur: `{"gorunen": "...", "engel": "... ya da boş", "sinif":
    "cozulur|eray_gerekir|yok"}`. İstem iki sınıfı ANLAMIYLA tarif eder: `cozulur` = Lucy'nin tarayıcı elleriyle
    çözebileceği (çerez/izin penceresi, açılır pencere, "izlemeye devam?", reklam, oynatıcı durmuş/sessiz, tarayıcı
    onay penceresi, zaten açık oturumla devam, sayfa hatası/yeniden deneme); `eray_gerekir` = kimlik/fotoğraf/belge
    isteyen yaş ya da kimlik doğrulaması, CAPTCHA/bot doğrulaması, parola ya da tek kullanımlık kod, ödeme. Çıktı
    ayrıştırılamazsa `engel_sinifi="bilinmiyor"`; görme başarısız/anahtarsız → `gorunen=""`, `dogrulandi=False`,
    `engel_sinifi="bilinmiyor"`. Sınıf adı dışı değer → `"bilinmiyor"` (katı).
  - `render(state: PageState) -> str` — araç sonucuna eklenen satır:
    - doğrulandı: `"SAYFA DURUMU: video oynuyor (kanıt: …)"`;
    - `cozulur`: `"SAYFA DURUMU: oynatma doğrulanamadı — engel: «…» (kendin çözebilirsin: tarayıcı araçlarınla çöz,
      çerez/izinde gizliliği koruyan seçeneği seç, sonra page_state ile yeniden doğrula). Çözmeden 'açtım' deme."`;
    - `eray_gerekir`: `"SAYFA DURUMU: engel: «…» — bu Eray'ın yapması gereken bir şey (kimlik/CAPTCHA/parola/
      ödeme); geçmeye ÇALIŞMA. Eray'a kısa ve dürüst söyle, mümkünse alternatif öner (ör. aynı içeriğin başka
      yüklemesi)."`;
    - bilinmiyor/görme yok: `"SAYFA DURUMU: doğrulanamadı — sayfada görünen: «…». 'Açtım/oynuyor' deme."`.
  - `page_state(baslik: str = "") -> str` (araç işleyicisi): başlık verilmezse Lucy'nin son açtığı sekmenin başlığı
    (`browser_tabs` durumu) ya da ön plandaki tarayıcı penceresi; `render(check(...))` döner.
  - Modül yalnız OKUR: kaynakta `click`, `SendKeys`, `send_keys`, `press`, `type_` yok (çözme beyindeki ellerle).
- [ ] **Step 1: Failing testleri yaz** (sahte SMTC/ses/görüntü/görme; ağ yok):
  - `oynuyorsa_dogrulandi`: SMTC "oynuyor" + pencere eşleşir → `render` "video oynuyor"; `vision_fn` çağrılmadı.
  - `yas_dogrulama_eray_gerekir`: SMTC yok, ses yok, sahte görme `{"gorunen":"YouTube oynatıcısı","engel":"Bu video
    yaş kısıtlamalı; yaşını doğrulamak için kimlik ya da kredi kartı istiyor","sinif":"eray_gerekir"}` →
    `engel_sinifi == "eray_gerekir"`, `render` "geçmeye ÇALIŞMA" ve "alternatif" içerir.
  - `cerez_cozulur`: sahte görme `{"engel":"Çerez izni penceresi: Tümünü kabul et / Reddet","sinif":"cozulur"}` →
    `render` "kendin çözebilirsin" ve "gizliliği koruyan" içerir.
  - `sinif_disi_bilinmiyor`: `"sinif":"belki"` → `"bilinmiyor"`; JSON değil → `"bilinmiyor"`.
  - `gorme_yoksa_dogrulanamadi`: `vision_fn` istisna atar → `render` "doğrulanamadı", `dogrulandi False`.
  - `sadece_okur`: kaynak denetimi.
  - `browser_tab_sonucu_durum_tasir`: `browser_tabs.ac("https://www.youtube.com/watch?v=x", …)` (sahte OS,
    `reset_for_tests(os_impl=…)`, `page_check.check` sahte) sonucu `SAYFA DURUMU:` satırını içerir.
  - `medya_olmayan_sayfa`: `https://openrouter.ai` → medya beklenmez; görme tek kez çağrılır.
  - `page_state_araci_kayitli`: araç şemasında `page_state` var, onay listesinde yok (`core/brain_policy` ya da
    `_needs_approval` onu onaya göndermez — yalnız okuma).
- [ ] **Step 2:** FAIL. **Step 3:** Uygula (`ac`/`_open_new` sonuç metninin sonuna `"
" + render(check(...))`;
  `open_target` yalnız URL hedefinde). **Step 4:** `python tests/ct1_page_check_test.py`, browser_tabs testi (`grep -l
  browser_tabs tests`), `python tests/brain_structure_test.py` → PASS. **Step 5:** Defter + canlı kontrol: "Çerez
  pencereli bir sayfa aç → Lucy gizliliği koruyan seçenekle kendisi geçiyor ve doğruluyor; kimlik isteyen yaş
  doğrulamalı video → 'açtım' demiyor, 'kimlik istiyor, senin yapman lazım' diyor, alternatif öneriyor, tıklamıyor".

---

### Task 8: Uygulama kapatma eli onay penceresini tanır; gözlemci–denetçi uzlaşması (B7)

Kayıt: 20:18:01–20:18:47 `close_app` ×2 → `see_screen` → `run_powershell` (SendKeys ENTER, onaylı) → `close_app`
= 49.75 sn, 96k token; gözlemci "kanıtlarda pencere kapanmadı", denetçi 100.

**Files:**
- Modify: `tools/close_app.py`
- Modify: `core/brain_agent.py` (`_verify_and_recover`)
- Modify: `core/agents/critic.py` (gerekirse `reconcile` yardımcı)
- Test: `tests/ct1_close_app_test.py`

**Interfaces:**
- Produces:
  - `close_app.close_app(target, force=False, *, os_impl=None) -> str` (imza geriye uyumlu; `os_impl` test için).
    WM_CLOSE sonrası pencere duruyorsa **modal kanıtı** aranır: aynı süreçte (PID) yeni beliren, görünür ve etkin bir
    üst düzey pencere VE/VEYA asıl pencerenin `IsWindowEnabled == False` olması (Win32 modal göstergesi). Varsa: bu
    onay penceresi öne getirilir ve varsayılan düğmesi tetiklenir (o pencereye `WM_KEYDOWN/WM_KEYUP VK_RETURN` ya da
    `#32770` sınıfında `WM_COMMAND IDOK`) — yalnız bu pencereye, başka hiçbir uygulamaya tuş gitmez; sonra yeniden
    doğrulama. Sonuç metinleri: `"KAPANDI (doğrulandı): … — kapanış onay penceresi («başlık») varsayılan düğmeyle
    geçildi"` / `"DOĞRULANAMADI: … «başlık» onay penceresi açık kaldı; Eray'a sor"`. Tarayıcı sekme onayı (kapanırken
    sekmeler) geri alınabilir sayılır: tarayıcı oturumu geri yükler; sonuç metni bunu söyler ("sekmeler tarayıcının
    geçmişinden geri açılabilir").
  - `critic.reconcile(verdict, llm_view: dict | None, tool_log: list) -> Verdict` — gözlemci `fix`/`abort` dediyse ve
    denetçi kabul ettiyse: son yan etkili aracın sonucu `tool_result.classify(...).ok` VE "doğrulandı" kanıtı taşıyorsa
    kabul kalır; değilse `accepted=False`, `fix_hint` = gözlemcinin gerekçesi (kurtarma bir tur dener; mevcut
    `recovery.should_retry` sınırı).
  - `_verify_and_recover`: `verdict = critic.reconcile(critic.evaluate(...), llm_view, tools)`.
- [ ] **Step 1: Failing testleri yaz** (sahte Win32 katmanı; gerçek pencere yok):
  - `modal_onay_gecilir`: Opera penceresi WM_CLOSE sonrası kalır, aynı PID'de «Sekmeler kapatılsın mı?» penceresi
    belirir ve ana pencere `enabled=False` → `close_app("Opera")` onay penceresine RETURN gönderir, iki pencere de
    kapanır → sonuç "KAPANDI (doğrulandı)" + "onay penceresi" içerir; başka hwnd'ye tuş gitmez.
  - `modal_gecilemezse_durust`: onay penceresi tuşa rağmen kalır → "DOĞRULANAMADI" + başlık.
  - `koruma_aynen`: Lucy'nin kendi pencereleri ve `PROTECTED_PROCS` hâlâ kapatılmaz.
  - `uzlasma_kanitsiz_gecmez`: denetçi kabul (puan 100) + gözlemci `{"verdict":"fix","reason":"kanıtlarda pencere
    kapanmadı"}` + son `close_app` sonucu "DOĞRULANAMADI" → `reconcile` kabul ETMEZ.
  - `uzlasma_kanitliysa_gecer`: aynı, ama son `close_app` "KAPANDI (doğrulandı)" → kabul kalır.
- [ ] **Step 2:** FAIL. **Step 3:** Uygula (`os_impl` arayüzü: `windows()`, `pid_of(hwnd)`, `is_enabled(hwnd)`,
  `alive(hwnd)`, `post_close(hwnd)`, `press_default(hwnd)`; gerçek uygulama ctypes). **Step 4:**
  `python tests/ct1_close_app_test.py`, `python tests/agents_test.py` → PASS. **Step 5:** Defter + canlı kontrol:
  "Opera'yı kapat (birden çok sekme) → tek araçla, PowerShell'siz, onaysız kapanıyor; sonuç doğrulanmış".

---

### Task 9: Doğrulanmış tek adımda denetçi yok; aramada "yeni bilgi yok" kanıtı (B8)

Kayıt: 20:04:11–20:04:25 dosya oluştur+sil 16.97 sn, 9.38 sn denetçi; 20:08:53–20:09:28 18 `web_search`, 166k token.

**Files:**
- Modify: `core/tool_result.py` (`verified`)
- Modify: `tools/local.py` (`write_file`, `delete_file` sonuçları doğrulama kanıtı taşır)
- Modify: `core/brain.py` (denetçi kapısı ~satır 1086–1101)
- Modify: `tools/web.py` (`search_web_live` tur başına görülen kaynaklar)
- Test: `tests/ct1_waste_test.py`

**Interfaces:**
- Produces:
  - `tool_result.verified(text, tool="") -> bool` — `classify(...).ok` ve metin doğrulama kanıtı taşır: `"(doğrulandı)"`
    ya da `"doğrulandı"` sözcüğü (Türkçe katlamayla). Biçim işi.
  - `write_file` → yazdıktan sonra dosyayı okuyup boyut/özet eşleşmesini denetler, sonuca `"(doğrulandı)"` ekler;
    `delete_file` → hedefin yerinde olmadığını ve Geri Dönüşüm Kutusu'na gittiğini denetler (zaten doğruluyorsa yalnız
    metne `"(doğrulandı)"`).
  - Beyin kapısı: denetçi YALNIZ şu durumda atlanır — bu turdaki her yan etkili araç sonucu `verified` VE gözlemci bu
    görev için anomali bildirmemiş (`observer.summary(tid)` boş/anomalisiz) VE tur iptal değil. Aksi halde bugünkü
    gibi çalışır. Atlandığında `metrics.add_stage("critic_skipped", 0)` ve log satırı `"[DENETİM] atlandı: doğrulanmış
    araç sonuçları"`.
  - `web.search_web_live(query, max_results=4)`: aynı kullanıcı turunda (tur kimliği `core.turn.lane` /
    `tool_guard` kapsamından; yoksa süreç geneli son 10 dk) daha önce dönen URL'leri hatırlar; yeni sonuçların hiçbiri
    yeni değilse sonucun başına `"YENİ BİLGİ YOK: bu arama öncekilerle aynı kaynakları getirdi. Aramayı tekrarlama;
    bir kaynağı oku ya da elindekiyle cevabı yaz.\n"` eklenir (sınıflandırma `ok` kalır). Sayı sınırı YOK.
- [ ] **Step 1: Failing testleri yaz:**
  - `dnm_txt_denetcisiz`: "Kuzum, masa üstüne bir tane dnm.txt dosyası açıp onu siler misin sonra?" turu (sahte beyin:
    `write_file` + `delete_file`, ikisi de "(doğrulandı)") → `critic.evaluate` ÇAĞRILMAZ.
  - `dogrulanmamissa_denetci`: `close_app` "DOĞRULANAMADI" → denetçi çağrılır.
  - `anomali_varsa_denetci`: sonuçlar doğrulanmış ama `observer.summary` anomali (`error_pile`) → denetçi çağrılır.
  - `write_file_dogrular` / `delete_file_dogrular`: geçici dizinde gerçek yazma/silme (Geri Dönüşüm Kutusu çağrısı
    sahte) → "(doğrulandı)".
  - `ayni_kaynak_yeni_bilgi_yok`: sahte arama altyapısı aynı 4 URL'yi iki farklı sorguya döndürür → ikinci sonuç
    "YENİ BİLGİ YOK" ile başlar; farklı URL'lerde başlamaz.
- [ ] **Step 2:** FAIL. **Step 3:** Uygula. **Step 4:** `python tests/ct1_waste_test.py`, `python tests/tool_result_test.py`,
  `python tests/agents_test.py`, `python tests/brain_structure_test.py` → PASS. **Step 5:** Defter + canlı kontrol:
  "dnm.txt oluştur-sil turu denetçisiz (SÜRE satırında critic yok); fiyat araştırması makul sayıda aramayla bitiyor".

---

### Task 10: Barge-in ölçümü ve geri alınabilir kısma (B4) — `superpowers:systematic-debugging`

Kayıt: `[BARGE-IN]` satırları var, ama sesin kesildiği an kayıtta yok. Kod (`dialog_loop._stop_speaking_on_user_voice`)
tetik anında `speaker.stop()` çağırıyor; gecikmenin kaynağı tetiğin GEÇ gelmesi olabilir: Lucy konuşurken eşik
`speech_threshold × barge_in_multiplier` (varsayılan 2.2) ve 5 kare; Eray'ın sakin "sus"u bu eşiği aşmazsa söz Lucy
susana kadar hiç kaydedilmez, sonra STT + Anlama (1–5 sn) gelir.

**Files:**
- Modify: `voice/listener.py` (`_capture_segment`: yumuşak ses ipucu + ölçüm)
- Modify: `voice/speaker.py` (`duck(on: bool)`, `is_ducked()`)
- Modify: `mind/dialog_loop.py` (ipucu → kısma, kaydı bitmeyen ipucunda geri açma)
- Modify: `core/latency.py` (barge-in ölçüm alanları) — yalnız gerekiyorsa
- Test: `tests/ct1_barge_in_test.py`

**Interfaces:**
- Produces:
  - `listener._capture_segment(..., on_voice_hint=None)` / `listen_once(..., on_voice_hint=None)` — bot konuşurken
    (`guarded`) RMS normal eşiği (`speech_threshold`) aşan ama barge eşiğinin altında kalan sesler kaç kare sürerse
    sürsün değil, `needed_frames` kadar ardışık olursa `on_voice_hint(True)` BİR kez çağrılır; ses barge eşiğinin
    altında sönüp tetik oluşmazsa `on_voice_hint(False)`. Kısma etkinken (`is_ducked_fn()` True) korunan eşik
    `speech_threshold × max(1.0, barge_in_multiplier × duck_echo_factor)` olur (`duck_echo_factor` mühendislik:
    kısılan sesin yankı payı, `config/settings` ya da modül sabiti, ör. 0.5).
  - `speaker.duck(on: bool) -> None` — pygame kanal sesini `DUCK_VOLUME` (mühendislik, ör. 0.25) yapar / geri alır;
    telefon yolunda `jarvis_bridge` ses düzeyi komutu yoksa yalnız yerel. `stop()` ve yeni akış kısmayı sıfırlar.
  - Ölçüm: tetik anında `print(f"[BARGE-IN] ... kesildi Δ={ms} ms")` — ilk ses ipucu (ya da tetik) anı ile
    `speaker.stop()` dönüş anı arasındaki süre; kısma anında `"[BARGE-IN] ses kısıldı"`. `core/latency` varsa
    `barge_hint_at`, `barge_at`, `barge_stop_ms`.
  - Karar ADR-043'e uygun: kelime listesi yok; kısma geri alınabilir, kesme yine tetikte (`_stop_speaking_on_user_voice`)
    ve Anlama'nın "durdur"unda.
- [ ] **Step 1: Ölçüm ve kök neden** — sahte çerçeve kuyruğuyla (`listener._frame_q`'ya numpy kareleri) senaryolar:
  (a) Lucy konuşuyor + Eray `1.5 × speech_threshold` RMS'le 1 sn konuşuyor; (b) `3 × speech_threshold`; (c) Lucy
  konuşmuyor. Her biri için tetik anı ve `on_speech_start` çağrı anı ölçülür; bulgular defterde (`superpowers:
  systematic-debugging` disipliniyle: hipotez → kanıt). Kayıttaki `[BARGE-IN] rms=0.0119 eşik=0.0097` gibi
  satırlar bağlam.
- [ ] **Step 2: Failing testleri yaz:**
  - `yumusak_ses_kisar`: senaryo (a) → `on_voice_hint(True)` çağrılır; sahte speaker `duck(True)`.
  - `kisinca_tetik_gelir`: (a) + kısma etkin → aynı ses artık tetikler (`on_speech_start` çağrılır) ve kaydedilir.
  - `gurultu_geri_acar`: 3 kare ses sonra sessizlik → `on_voice_hint(False)` → `duck(False)`.
  - `guclu_ses_aninda_keser`: (b) → `on_speech_start` (mevcut davranış), Δ ölçümü yazılır.
  - `konusmuyorken_degisiklik_yok`: (c) → ipucu çağrılmaz.
  - `kelime_kapisi_yok`: `voice/listener.py` ve `mind/dialog_loop.py` kaynağında "sus"/"dur" kelime kalıbı eklenmemiş.
- [ ] **Step 3:** FAIL → **Step 4:** Uygula (dialog_loop her iki `listen_once` çağrısında `on_voice_hint=lambda on:
  speaker.duck(on)` ve `is_ducked_fn=speaker.is_ducked`). **Step 5:** `python tests/ct1_barge_in_test.py`,
  `python tests/voice_*_test.py` (varsa; `grep -l "listen_once\|barge" tests`) → PASS. **Step 6:** Defter + B grubu canlı
  kontrol: "Lucy konuşurken sakin bir 'sus' → ses hemen kısılıyor, Anlama'yla duruyor; öksürük/kısa ses → ses geri
  açılıyor; system.log'da `kesildi Δ=` değerleri".

---

### Task 11: Eray varken de gezinme — `hareket` dürtüsü + boş monitörde keşif (B9, C5 uyumlu alt küme)

Eray (bulgu 11): ağır iş yokken iki monitörde de, özellikle sol monitör boşken orada takılabilir; her zaman etrafta.
Bugün: gezinme yalnız `tick` tetiğinde (`trig`) ve sıkılma ≥ 0.35 + etkinlik beyaz listesinde, yön rastgele 140 px.

**Files:**
- Modify: `core/mind/urges.py` (`CHANNELS` sonuna `"hareket"`; zemine TABİ DEĞİL — `should_fire`/`try_claim`/
  `floor_blocks` yalnız söz kanallarını kapsar; günlük kayma dizisi korunur: yeni değerler `_compute`'un EN SONUNDA)
- Modify: `config/persona.yaml` (`ic_dunya.kanallar.hareket` — `tau_sn`, `k`, `kismi_tuketim`; `ic_dunya.hareket.gorgu`
  etkinlik tablosu; `ic_dunya.besleme.hareket_sikilma`, `hareket_bos_ekran`)
- Modify: `core/mind/initiative.py` (bayrak açık yolda `tick` her adımda `hareket` dürtüsünü besler ve yuvarlar;
  `body_receptivity("hareket", ctx)`; `allows_motion("roam")` bayrak açıkken bunu kullanır; eski yol aynen)
- Create: `body/destinations.py` (saf: `resolve(niyet, pet, monitors, windows, rng) -> Hedef | None`; bu dilimde yalnız
  `"kesif"` niyeti; boş monitör tercihi)
- Modify: `body/locomotion.py` (`_initiative_roam(hedef=None)` → hedef varsa `{"op": "walk_to", "x": …}`; yoksa bugünkü
  `walk_dir`)
- Modify: `perception/screen_state.py` gerekiyorsa (monitör başına "boş mu" bilgisi: monitörde görünen pencere yok ya da
  yalnız masaüstü/Lucy'nin kendi penceresi)
- Test: `tests/ct1_motion_test.py`

**Interfaces:**
- Produces:
  - `initiative.body_receptivity(kind: str, ctx) -> float` — `kind == "hareket"`: 0 kesin: etkinlik `görüşme`,
    `state_manager.can("roam") == False`, duruş fiziksel akışta/oturuyor (kabuk zaten reddeder), Lucy ağır iş yapıyor
    (`commitments.running_id()` boş değil ya da beyin turu sürüyor — `lane` durumu). Diğer:
    `görgü(etkinlik) × (1 + rapport.tilt("hareket")) × dinleme_payı(zemin)` — `görgü` `ic_dunya.hareket.gorgu`
    tablosundan (oyun, odaklı_iş, izleme düşük; boşta, diğer, geziniyor yüksek); `dinleme_payı`: zemin `eray` iken
    düşük (`ic_dunya.hareket.dinleme_payi`), diğer 1. Eray'ın varlığı alıcılığı SIFIRLAMAZ (B9'un özü).
  - `initiative.feed_event("hareket", kaynak, scale)` kaynakları: sıkılma (`hareket_sikilma × boredom`), boş monitör
    (`hareket_bos_ekran`, sol/öteki monitör boşken; `screen_state` monitör bilgisinden).
  - `destinations.resolve("kesif", pet: dict, monitors: list[dict], windows: list[dict], rng) -> dict | None` —
    `monitors`: `[{"ad", "geom": (x, y, w, h), "bos": bool}]`; boş bir monitör varsa ağırlıklı olarak orada (ağırlık
    `ic_dunya.hareket.bos_ekran_tercihi`, sabit yön oranı değil), yoksa Lucy'nin bulunmadığı bölgede rastgele bir x;
    Eray'ın etkin penceresini örtmeyen x. Dönüş `{"x": int, "monitor": str}`.
  - `locomotion._initiative_roam(hedef: dict | None = None) -> bool`.
  - C5 notu (defterin devredilen bölümüne): C5 bu kanalı ve `destinations` modülünü genişletir (`jest`, niyet seçimi,
    oturma, yorgunluk, `walk_target` op); `hareket` kanalını yeniden EKLEMEZ.
- [ ] **Step 1: Failing testleri yaz** (tohumlu RNG; sahte kabuk; Qt yok):
  - `eray_varken_gezinir`: varlık `present`, etkinlik `diğer`, iş yok, zemin boş, sıkılma orta → 60 dk tohumlu
    simülasyonda en az bir `roam` (5 tohumun hepsinde ≥ 1) ve gezinme aralıklarının değişim katsayısı > 0.5 (sabit
    saat yok).
  - `eray_konusurken_gezinmez`: zemin `eray` → simülasyonda `roam` sayısı, zemin boş durumdakinin altında (dinleme payı).
  - `agir_iste_gezinmez`: `commitments.begin(...)` ile süren iş → `body_receptivity == 0`.
  - `oyunda_kaba`: etkinlik `oyun` → alıcılık ≤ `görgü["oyun"]` (düşük).
  - `bos_monitor_tercihi`: iki monitör, sol `bos=True` → `resolve("kesif")` 200 çekilişte çoğunlukla sol monitörde.
  - `etkin_pencereyi_ortmez`: dönen x etkin pencerenin yatay aralığında değil.
  - `yerinde_dur_kurali`: `state_manager.can("roam") False` → 0.
  - `eski_yol_ayni` (`JARVIS_CANLILIK_V1=0`): `allows_motion("roam")` bugünkü formülle.
  - `kanal_zemine_tabi_degil`: `urges.should_fire("hareket", …)` zemin `lucy` iken de olasılıklı ateşleyebilir;
    `try_claim("hareket")` hata.
  - `gunluk_kayma_dizisi`: mevcut kanalların günlük kayma değerleri bu değişiklikten önceki tohumla AYNI (yeni değerler
    en sonda).
- [ ] **Step 2:** FAIL. **Step 3:** Uygula. **Step 4:** `python tests/ct1_motion_test.py`, `python tests/urges_test.py`,
  `python tests/initiative_urges_test.py`, `python tests/consumers_urges_test.py`, `python tests/mind_test.py` → PASS.
  **Step 5:** Defter + B grubu canlı kontrol: "Eray bilgisayar başında, ağır iş yok → Lucy arada kendi başına yürüyor;
  sol monitör boşken oraya gidiyor; Eray konuşurken ve oyunda gezinmiyor; 'yerinde dur' deyince duruyor".

---

### Task 12: Belgeler

**Files:**
- Modify: `docs/ARCHITECTURE_DECISIONS.md` — ADR-057 "Canlı test 1 düzeltmeleri" (bağlam: bulgular belgesi; kararlar:
  tek ses, ek kutusu, şema v10, sayfa durumu, kapatma eli + uzlaşma, denetçi kapısı, arama yeniliği, barge kısma,
  `hareket`; Ruling'ler; devredilenler; doğrulama sayıları; "canlıda denenmedi").
- Modify: `docs/ARCHITECTURE.md` envanteri (yeni modüller: `core/turn/addenda.py`, `core/turn/activity_label.py`,
  `tools/page_check.py`, `body/destinations.py`; etiket "Uygulandı — canlıda denenmedi").
- Modify: `docs/MODULE_MAP.md` (satırlar).
- Modify: `docs/LUCY_STATE_CONTRACT.md` (§7 iş defteri: `extend`, `neden`; ek kutusu otoritesi; şema v10 alanları).
- [ ] Belgeler birbiriyle çelişmez; test ve lint ÇALIŞTIRILMAZ (yalnız `.md`).

---

### Final

- [ ] Tam koşu ×2 (denetçi): `python tests/run_all.py` (bayrak açık) ve `JARVIS_CANLILIK_V1=0 python tests/run_all.py`;
  `python tools/lint.py`. Sayılar defterde.
- [ ] Bütün-dilim incelemesi (opus) → tek düzeltme dalgası → tek yeniden inceleme.
- [ ] Defter "HANDOFF GİRDİSİ": değişen dosyalar, düzelenler (canlıda denenmedi), Eray için yazılı canlı kontrol
  maddeleri (Task 1, 2, 4, 5, 6, 7, 8, 9, 10, 11 Step 5/6), devredilenler (4. adım, C5, C6).
