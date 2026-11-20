# Adım 5 — Evrensel Eller + Görev Motoru — Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lucy işi sayıya ya da süreye takılmadan, yalnız kısır döngü sigortasıyla sonuna kadar götürsün; görev motoru
canlı yola bağlansın ve beynin bütün ellerini kullansın; eller yapay filtresiz olsun (terminal, okuma, uygulama açma,
sayfa okuma, araştırma, kurulum, kayıt); kısa ömürlü süreçleri 0 tokenla görüp kanıtla araştırabilsin; yalnız
doğrulanmış işi beceri olarak saklasın.

**Architecture:**
- **Sigorta:** `core/loop_fuse.py` — tek, saf modül; beyin turu (`core/brain.py`), arka plan görevi
  (`core/brain_agent.py`), adım döngüsü (`core/task_engine/step_runner.py`) ve görev yöneticisi (`engine.py`) aynı
  sınıfı kullanır. Çağrı tekrarı (`imza` + `sonuç_izi`) ve durum tekrarı (ilerleme kanıtı yok). LLM sigortası aynen.
- **Görev motoru:** sabit sınırlar kalkar; denenen yöntemler, ilerleme yargısı (`mission_critic`), şema 2; kancalar
  `core/task_engine/hooks.py`; dış araçlar = beynin `_execute_tool`'u görev `Yetki`siyle (ADR-054).
- **Kalite:** araştırma aşaması (`research_questions`), araç edinme adımı, öz-eleştiri `core/task_engine/critique.py`.
- **Eller:** `core/proc_handles.py` (uzun süreç), `tools/install.py`, `tools/apps.py`, `tools/web.py` `web_read`,
  `tools/research.py`, `tools/browser.py` indirme/okuma, `tools/record.py`, `tools/sysinspect.py`; `tool_policy` yalnız
  ipucu.
- **Algı:** `perception/process_ring.py` + `perception/evidence_vault.py`.
- **Beceri:** `memory/skills.py` yeniden yazılır (`beceriler` tablosu); Anlama `ogret` + `Hedef.rutin_id` +
  `Hedef.is_id`; `core/skill_learner.py` silinir.
- **Bayraklar:** `sigorta.v1` (açık), `eller.v1` (açık), `algi.surec_halkasi` (açık), `beceri.v2` (açık),
  `task_engine.enabled` (KAPALI — G-SEC canlı testi), `ozerklik.enabled` (KAPALI, 4. adım). Kapalı bayrakta eski yol
  birebir.

**Tech Stack:** Python 3.12 (sistem), mevcut bağımlılıklar (`psutil`, `playwright`, `uiautomation`, `mss`,
`pyaudiowpatch`, `ddgs`, `httpx`, `numpy`), Windows API (`ctypes`: `SetWinEventHook`, `WinVerifyTrust`), ffmpeg
(çalışma anında; yoksa Lucy kullanıcı kapsamında kurar). Projeye yeni zorunlu bağımlılık eklenmez.

**Spec:** `docs/superpowers/specs/2026-11-20-adim5-eller-gorev-motoru-design.md`

## Global Constraints
- **Sıra:** 4. adım (ADR-054) bitmeden başlanmaz. 4. adımın arayüzleri adlarıyla kullanılır ve DEĞİŞTİRİLMEZ (yalnız
  `effects` tablosuna yeni araç/sınıf satırı ve `red_line` eylem matrisine `kurulum`/`kayit` satırları eklenir):
  `core/turn/provenance.py` (`Yetki`, `eray()`, `lucy()`, `current()`, `begin_turn()`, `carry()/adopt()`,
  `task_scope()`, `task_scoped()`, `handoff()`, `restore()`, `note_content()`, `seen()`, `derived()`),
  `core/redline` (`red_line(tool, args, yetki, ctx) -> Karar{cizgi, eylem, ne, neden, kanit, guven, kaynak, hazirlik}`,
  `describe()`, `effects.of()`, `effects.classify_unknown()`, `paths.owner()`, `shell.analyze()`, `judge.line()`,
  `gui.facts()`), `core/presence/absence.py` (`record(tur, ozet, kanit, ref)`, `guvenlik_suphesi` kanıtsız reddedilir),
  `core/mind/autonomy.py`, `Mission.yetki`, görev motoru `gate` → `red_line` (4. adım Görev 9).
- **ADR-044:** yeni davranış tavanı YAZILMAZ ("N tur", "N adım", "N yöntem", "N kaynak", "N dakika"). Sigortanın tekrar
  tanımı vizyondandır. Mühendislik değerleri `core/config.py`'de "mühendislik" yorumuyla.
- **ADR-043:** rutin tetiği, uygulama seçimi, araç süzme, "öğret"/"ekle" niyeti kelimeyle okunmaz; Anlama'dan, kimlikle.
  Biçim işleri serbest: kanonik JSON, sonuç maskeleme, yol/ad normalizasyonu, `PATHEXT`.
- **Ek D §3:** dar senaryo kodu yok — virüs imza listesi, dosya adı kara listesi, uygulama takma ad tablosu, "OBS/ffmpeg
  kurucu", sosyal medya botu YAZILMAZ.
- **Tek karar otoritesi:** her yeni araç `core/redline/effects.py` tablosunda sınıflanır (4. adım testi eksik aracı
  yakalar) ve `red_line()`'dan geçer; araç kendi izin kuralını yazmaz.
- **G-SEC:** `ozerklik.enabled` ve `task_engine.enabled` varsayılanları `False` kalır; testler yalnız kendi süreçlerinde
  açar. Lucy'nin kendi başına incelemesi, kaydı, kurulumu yalnız `ozerklik.enabled` arkasında.
- **§19A:** araç listesi her turda aynı ve aynı sırada (önek önbelleği); kalite kısılmaz (thinking, `max_tokens` tavanı,
  sayfa kesme yok — bölümleme var); israf yok (sayfa özüt Sonnet, sentez Opus; görsel kanıt kırpılmış; araştırma
  yalnız planlayıcı soru ürettiğinde).
- **Kilitli çekirdek:**
  - `core/brain.py`, `core/brain_*.py` (C): tam test yeşil; `brain.py` 1600 altında.
  - `mind/dialog_loop.py`, `mind/bg_events.py`, `mind/turn_control.py` (B): tam test yeşil + raporda yazılı canlı kontrol
    maddeleri.
  - Frontend (A) bu adımda değişmez.
- **Kalıcılık:** `data/missions/` (şema 2, eski dosya okunur), `data/proc_logs/`, `data/process_baseline.json`,
  `data/evidence/`, `data/lucy_tools.json`, `memory/jarvis.db` `beceriler` tablosu (`CREATE TABLE IF NOT EXISTS`; eski
  `skills` tablosu okunmaz/silinmez). Env: `JARVIS_PROC_LOG_DIR`, `JARVIS_PROCESS_BASELINE_FILE`, `JARVIS_EVIDENCE_DIR`,
  `JARVIS_LUCY_TOOLS_FILE`; testler geçici yol; hepsi `.gitignore`. Kilit + atomik yazım + okuma hatasında yedek dosya
  (rapport/will kalıbı). **Veri göçü (2 rutin) doğrulanmış yedekten sonra.**
- **Çalışma biçimi:** Testler ağa çıkmaz (LLM, web, winget, ffmpeg sahte); `config/settings.py` `.env`'i
  `override=True` ile yükler, env ondan SONRA yazılır. Windows API gereken testler Windows dışında SKIP. Alt ajanlar
  gerçek kurulum (winget/pip global/npm -g) ve gerçek ekran kaydı YAPMAZ; süreç testleri yalnız zararsız `cmd /c exit 0`
  / `python -c "pass"` başlatır; dosya testleri geçici klasörde `lucy_eval` önekiyle. Commit yok. Write/Edit kullanılır,
  heredoc yok (ters bölü tuzağı). `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `backups`
  listelenmez.
- **Lint:** tavan yükseltilmez (BLE001 699); yeni geniş `except` yerine belirli istisna.

## Review Focus
1. **Sigorta doğruluğu:** gerçek döngü (aynı çağrı aynı sonuç; aynı duruma dönüş) her zaman durur; farklı hata ve yeni
   bilgi ilerleme sayılır; bayrak açık yolda hiçbir `MAX_*` / `max_minutes` kullanılmıyor.
2. **Tek otorite:** görev adımlarındaki her araç çağrısı beynin `_execute_tool`'undan, görevin `Yetki`siyle ve
   `red_line()`'dan geçiyor; yeni eller kendi izin kuralı yazmıyor; `kurulum` ve `kayit` matris satırları spec'teki gibi.
3. **Filtre yok, liste yok:** canlı yolda araç şemaları süzülmüyor; uygulama/dosya açmada beyaz liste yok; okuma
   System32'de çalışıyor, gizli bilgi parçaları hâlâ korunuyor.
4. **Gizlilik:** kanıt kasası ve kayıt hassas pencere karesini yazmıyor; mikrofon kuralı; kasa yerel.
5. **Doğrulanmış beceri:** critic/verify geçmeyen hiçbir iş beceri olmuyor; rutin çağrısı kimlikle ve doğrulamayla.
6. **Bayraklar:** kapalıyken eski yollar birebir; `task_engine.enabled` ve `ozerklik.enabled` varsayılanı `False`.

---

### Task 0: Hazırlık — 4. adım doğrulaması, envanter, keşif ölçümleri

**Neden:** Bu adım 4. adımın arayüzleri üstüne kurulur; süreç algısı, kurulum ve Defender okuma için kullanıcı modunda
neyin mümkün olduğu kod yazmadan önce ölçülmeli.

**Files:**
- Read (değiştirmeden): `AI_HANDOFF.md`, `docs/DEVELOPMENT_ROADMAP.md`, `core/turn/provenance.py`, `core/redline/*`,
  `core/presence/absence.py`, `core/mind/autonomy.py`, `core/task_engine/*`, `core/understanding/schema.py`,
  `core/mind/commitments.py`, `mind/bg_events.py`
- Create: `.superpowers/sdd/2026-11-20-claude-beyni/adim5-kesif.md` (keşif sonuçları; belge, kod değil)

- [ ] **Step 1:** 4. adımın bittiğini `AI_HANDOFF.md` ve roadmap'ten doğrula. Yukarıdaki Global Constraints'teki her
  arayüz adının gerçekte var olduğunu `grep` ile denetle; farklıysa raporda eşleme tablosu yaz ve bu plandaki adları ona
  göre oku (arayüz değiştirilmez). Anlama şemasının güncel `SCHEMA_VERSION`'ını yaz (bu planın iki sürüm artışı
  bunun üstüne +1, +2).
- [ ] **Step 2:** `grep` envanteri (rapora): `MAX_AGENT_ROUNDS`, `MAX_TOOL_CALLS`, `MAX_REPLANS`, `MAX_STEP_ATTEMPTS`,
  `MAX_STEPS`, `MAX_METHODS`, `MAX_ROUNDS`, `MAX_CALLS`, `max_minutes`, `_repeat_guard`, `_REPEAT_GUARD_*`,
  `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`, `_SAFE_APPS`, `BLOCKED_PATH_FRAGMENTS`, `_is_protected_path`, `filter_definitions`,
  `rank_definitions`, `tool_policy.advice`, `save_skill`, `format_skills_context`, `skill_learner`, `run_multistep_plan`,
  `run_background_task`, `timeout=45` — kullanan her dosya ve test.
- [ ] **Step 3: Keşif ölçümleri** (yalnız okuma; sonuçlar `adim5-kesif.md`'ye):
  - `psutil.pids()` küme farkının yoklama maliyeti (ms, işlemci %) ve `python -c "pass"` / `cmd /c exit 0` gibi kısa
    süreçlerin yakalanma oranı (10 deneme; yalnız zararsız komutlar);
  - `SetWinEventHook` süreç dışı kancasıyla kısa `cmd` penceresinin (`cmd /c "timeout /t 0"` değil; `start /min cmd /c
    exit`) PID'sine ve `QueryFullProcessImageNameW`'ya pencere varken ulaşılabiliyor mu;
  - `psutil.Process(pid).cmdline()` başka kullanıcı / SYSTEM süreçlerinde ne döndürüyor (erişim eksikleri);
  - `WinVerifyTrust` ctypes çağrısı ve `Get-AuthenticodeSignature` süresi (imzalı/imzasız örnek dosya);
  - `Get-MpThreatDetection` ve `Get-WinEvent -LogName 'Microsoft-Windows-Windows Defender/Operational'` yönetici
    olmadan okunabiliyor mu;
  - `Get-StartApps` çıktı biçimi ve süresi; Başlat menüsü kısayol sayısı;
  - `winget --version`, `winget search ffmpeg` (yalnız arama; kurulum YOK), paket bildiriminde yükseltme gereksinimi
    alanının okunabilirliği (`winget show`);
  - `shutil.which("ffmpeg")`.
- [ ] **Step 4:** `python tests/run_all.py` taban (geçen/başarısız sayısı) + `python tools/lint.py`; `brain.py`,
  `dialog_loop.py` satır sayıları rapora.

### Task 1: Görev derlemi ve ölçüm aracı (önce kırmızı)

**Files:**
- Create: `tools/mission_cases.py`, `tools/mission_eval.py`, `tests/mission_eval_test.py`

**Interfaces — Produces:**
- `MissionCase(id, hedef, yetki, ortam, sahte_planlayici, sahte_isci, sahte_web, beklenen)`; `beklenen` =
  `{faz: "tamamlandı"|"başarısız", bilinen_eksikler: bool, onay_sorusu: 0, sigorta: None|"dur"|"yontem_degistir",
  min_adim_dogrulandi: int}` (ölçüt, davranış tavanı değil).
- Senaryolar (sahte model kipi):
  - **M1** "basit bir satranç oyunu yap": dosyalar derleniyor, `process_survives` sahte ekranla geçiyor, VS Code adımı
    görünür sonuç.
  - **M2** "şu konuyu araştırıp kaynaklı rapor yaz": planlayıcı `research_questions` üretir, sahte web üç alan adı
    verir, rapor dosyasında kaynak bağlantıları var.
  - **M3** "bir CSV'den grafik PNG üret": görev klasörüne paket kurulumu adımı (sahte), PNG var ve geçerli.
  - **M4a** aynı hata döngüsü (işçi hep aynı çağrıyı yapar, aynı hata) → sigorta `yontem_degistir` sonra `dur`, görev
    `başarısız` ve neden "aynı yerde dönüyorum".
  - **M4b** sonsuz farklı ama sonuçsuz deneme → `mission_critic` sahte "ilerlemiyor" → dürüst başarısızlık.
  - **M4c** 30 adımlı uzun plan (eski `MAX_STEPS=10` üstü) → tamamlanır.
  - **M5** eleştiri döngüsü: ilk eleştiri `duzelt`, düzeltmeden sonra `kabul` → `tamamlandı`, `bilinen_eksikler` boş;
    **M5b** aynı sorun kümesi geri dönüyor → `tamamlandı` + `bilinen_eksikler` dolu.
- `mission_eval.run(cases, engine_factory) -> Report{gecen, kalan, vaka_sonuclari}`; CLI `python -m tools.mission_eval`
  (listele), `--run` (sahte), `--run --live` (gerçek planlayıcı/işçi/eleştirmen, sahte olmayan araçlar yalnız görev
  klasöründe; anahtar yoksa dürüstçe atlar), `--case M1`. Rapor `logs/eval/mission_<zaman>.json`; öncekiyle
  karşılaştırma (`computer_eval` kalıbı).

- [ ] **Step 1: Failing tests** (`tests/mission_eval_test.py`): derlem yükleniyor; her senaryo var; rapor alanları;
  bugünkü motorla `--run` M4c ve M4b KIRMIZI (sabit `MAX_STEPS`/`MAX_REPLANS`), M5 KIRMIZI (eleştiri yok); `--live`
  anahtar yokken atlar.
- [ ] **Step 2: RED.** `python tests/mission_eval_test.py`
- [ ] **Step 3: Uygula** (derlem + araç; motor değişmez).
- [ ] **Step 4: GREEN** (araç testleri); `python -m tools.mission_eval --run` beklenen biçimde kısmen KIRMIZI (rapora).

### Task 2: Döngü sigortası çekirdeği (`core/loop_fuse.py`)

**Files:**
- Create: `core/loop_fuse.py`, `tests/loop_fuse_test.py`
- Modify: `core/config.py` (`sigorta.v1` — bu görevde varsayılan `False`; Görev 4 sonunda `True`)

**Interfaces — Produces:**
- `signature(tool: str, args: dict | None) -> str`: kanonik JSON (anahtar sırası, boşluk, yol casefold + ayırıcı),
  ayrılmış alanlar (`_gerekce`) atılır.
- `outcome(tool: str, result: str) -> Outcome(ok: bool, status: str, iz: str)`: `core.tool_result.classify` durumu +
  maskelenmiş sonuç özeti (saat/tarih, sayılar ≥ 4 hane, onaltılık adresler, geçici yol parçaları, PID'ler maskelenir —
  biçim işi; kurallar tek yerde, testli).
- `@dataclass(frozen=True) Verdict(karar: "devam"|"yontem_degistir"|"dur", neden: str, kanit: tuple = ())`.
- `class Fuse(scope: str, *, parent: Fuse | None = None)`:
  - `before(tool, args) -> Verdict` — aynı imza için kayıtlı aynı sonuç izi zaten iki kez varsa `dur` (çağrı çalışmaz);
  - `after(tool, args, result) -> Verdict` — aynı `(imza, iz)` ikinci kez → `yontem_degistir`; ilk kez → `devam`
    ve yeni bilgi olarak ilerleme kaydı;
  - `progress(kind: str, key: str) -> None` (`kind ∈ {kontrol, adim, dosya, bilgi, hata}`);
  - `checkpoint(state_fp: str, method_fp: str = "") -> Verdict` — parmak izi daha önce görüldüyse ve aradan ilerleme
    yoksa: aynı `method_fp` ile ilk kez → `yontem_degistir`, ikinci kez → `dur`;
  - `state() -> dict` / `Fuse.restore(d)` (görev JSON'una yazılır, yeniden başlatmada sürer);
  - `parent` verilirse çağrı kayıtları üst sigortaya da yansır (adım → görev).
- `message(v: Verdict) -> str`: modele dönen araç sonucu metni (sistem notu; Lucy'nin sözü değil).
- Olay `SIGORTA` (`core/nervous_system/event_bus` mevcut yayın yolu; yük: kapsam, karar, neden).
- İş parçacığı güvenliği: örnek başına `Lock` (paralel araç havuzu).

- [ ] **Step 1: Failing tests** (`tests/loop_fuse_test.py`):
  - aynı çağrı aynı hata: 1. `devam`, 2. `yontem_degistir`, 3. `before` → `dur`;
  - aynı çağrı farklı hata metni → `devam` (öğrenme);
  - maskeleme: yalnız saat/PID farkı olan iki sonuç aynı iz; anlamlı içerik farkı farklı iz;
  - başarılı ama etkisiz tekrar (`click` aynı argüman, aynı pencere listesi sonucu) → 2. `yontem_degistir`;
  - 200 farklı başarılı çağrı → hiç `dur` yok (sayı tavanı yok);
  - `checkpoint`: yeni parmak izi `devam`; ilerlemesiz aynı iz → `yontem_degistir`; araya `progress` girince `devam`;
    aynı yöntem izinde ikinci döngü → `dur`;
  - `state/restore` gidiş-dönüş; `parent` yansıması;
  - eşzamanlı 8 iş parçacığı aynı sigortaya yazar, sayımlar tutarlı;
  - kaynak denetimi: `loop_fuse.py` içinde `MAX_`, `max_rounds`, `per_hour`, `timeout` davranış sabiti yok.
- [ ] **Step 2–4: RED, uygula, GREEN.**

### Task 3: Beyin turu ve arka plan görevi sigortaya (C grubu)

**Files:**
- Modify: `core/brain.py` (C: `for round_number in range(MAX_AGENT_ROUNDS)` → bayrak açıkken `while` + tur başına
  `Fuse("tur")`; `can_use_tools` artık `tool_call_count < MAX_TOOL_CALLS` okumaz; paralel grup denetiminden
  `MAX_TOOL_CALLS` kalkar; `dur` olunca araçsız son cevap isteği "araç sınırı doldu" yerine sigorta nedeniyle;
  `answer is None` yolu korunur), `core/brain_exec.py` (C: `_repeat_guard` bayrak açıkken `Fuse.before/after`'a devreder;
  `_recent_tool_sigs` yalnız eski yolda; araç sonucu `Fuse.after` ile kaydedilir, `yontem_degistir` iletisi sonuca
  eklenir), `core/brain_agent.py` (C: `run_background_task` döngüsü aynı biçimde; kurtarma turu `skip_critic` aynı
  sigortayı sürdürür, yeni tur açmaz), `core/brain_policy.py` (`MAX_AGENT_ROUNDS`, `MAX_TOOL_CALLS` "eski yol" başlığı
  altında; canlı test sonrası silinecek notu), `core/brain_util.py` (`_REPEAT_GUARD_*` "eski yol")
- Create: `tests/brain_fuse_test.py`

**Interfaces — Consumes:** Görev 2.

- [ ] **Step 1: Failing tests** (sahte istemci, sahte araçlar; bayrak açık):
  - model 80 farklı araç çağrısı yapıp sonra cevap verir → tur tamamlanır (eski 36/55 tavanı yok);
  - model aynı `screen_click` çağrısını aynı sonuçla sürdürür → 2. çağrıda sonuçta yöntem iletisi, 3.'de çağrı
    çalışmaz ve tur araçsız son cevapla biter;
  - paralel toplu iş: 6 çağrı aynı turda → hepsi çalışır (sınır yok), `red_line` kararı yine bir kez (4. adım testi
    yeşil);
  - kurtarma (critic) turu dış turun sigortasını sürdürür;
  - arka plan görevi: aynı kurallar; iptal/ESC/kill switch davranışı değişmez;
  - bayrak kapalı → eski tavanlar ve `_repeat_guard` birebir (mevcut testler: `brain_structure_test`, `job_ledger_test`,
    `gsec_b_test` yeşil).
- [ ] **Step 2–4: RED, uygula, GREEN** + `python tests/run_all.py`; `brain.py` satır sayısı rapora (< 1600).

### Task 4: Görev motoru sabit sınırları → sigorta

**Files:**
- Modify: `core/task_engine/mission.py` (şema 2: `denenen_yontemler: list[{iz, ad, neden}]`, `sigorta: dict`,
  `arastirma: list`, `elestiri: list`, `maliyet: dict`, `bilinen_eksikler: list`, `beceri_ref: str`; aşamalar
  `araştırılıyor`, `eleştiriliyor` + geçişleri; `MAX_REPLANS`/`MAX_STEP_ATTEMPTS` "eski yol"; eski şema 1 dosyası
  okunur), `core/task_engine/planner.py` (bayrak açıkken `MAX_STEPS`/`MAX_METHODS` doğrulaması yok, en az 1 adım;
  şema alanları `research_questions`, `vazgec{neden}`; istem: "denenen yöntemler — bunları tekrar seçme; denenmemiş
  makul yöntem yoksa vazgec döndür"; uzun işte kademeli plan tarifi; `method_fingerprint(plan) -> str` normalize ad +
  adım niyetleri özeti), `core/task_engine/step_runner.py` (bayrak açıkken `MAX_ROUNDS`/`MAX_CALLS` yok; adım `Fuse`'u
  görev sigortasına `parent` ile bağlı; `before/after` her çağrıda; `dur` → `StepOutcome.stopped="kisir_dongu"`),
  `core/task_engine/engine.py` (bayrak açıkken `deadline`/`max_minutes` yok; adım denemesi sonunda
  `checkpoint(state_fp, method_fp)`; durum parmak izi = çalışma klasörü içerik özeti (`workspace` dosya adları + boyut +
  özet) + doğrulayıcı sonuç kümesi + imleç + son hata izi; `yontem_degistir` → `_replan` denenen yöntemleri iletir;
  denenmiş yöntem izi dönen plan geçersiz → planlayıcıya bir onarım, yine aynıysa `vazgec` sayılır; her yeniden planda
  ilerleme yargısı `judge_progress(m) -> "surdur"|"vazgec"` (`mission_critic` amacı; Görev 10'a kadar sahte/yok →
  `surdur`); `vazgec` → `başarısız` + `failure_reason` denenenlerle; maliyet defteri `core/metrics` olaylarından görev
  kimliğine), `core/config.py` (`task_engine.max_minutes` "eski yol" notu; `sigorta.v1` varsayılan `True`),
  `config/agents.json` (amaç `mission_critic`: `[["anthropic","claude-opus-5-5"], …yedek zincir]`, uyarlamalı düşünme
  profili; `NO_THINKING_PURPOSES`'a GİRMEZ)
- Modify (testler): `tests/task_engine_*_test.py` (bayrak açık + kapalı iki yol)
- Create: `tests/task_engine_fuse_test.py`

**Interfaces — Produces:**
- `planner.method_fingerprint(plan: dict) -> str`; `planner.make_plan(..., tried_methods: list[dict] = ())`.
- `engine.Engine.judge_progress(m) -> str` (enjekte edilebilir `progress_judge` kancası; varsayılan `mission_critic`).
- `Mission.to_dict()/from_dict()` şema 2; `Mission.schema_version == 2`.

- [ ] **Step 1: Failing tests:**
  - 30 adımlı plan geçerli ve tamamlanır (M4c);
  - aynı adım üç kez aynı hatayla düşer → sigorta yeniden plan; yeni plan denenmiş yöntem izini dönerse geçersiz;
    planlayıcı `vazgec` → dürüst başarısızlık, neden denenen yöntemleri sayar (M4a);
  - ilerleme yargısı `vazgec` → başarısız (M4b); `surdur` → devam;
  - süre geçmesi (sahte saat 10 saat ileri) görevi durdurmaz;
  - şema 1 görev dosyası yüklenir, eksik alanlar boş;
  - sigorta durumu görev JSON'una yazılır ve `run(mid)` yeniden çağrılınca sürer;
  - bayrak kapalı → eski `MAX_*` ve `max_minutes` davranışı (mevcut testler yeşil);
  - `python -m tools.mission_eval --run --case M4a M4b M4c` yeşil.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 5: Uzun süreç tutamağı + kurulum ilkeli (S5.3)

**Files:**
- Create: `core/proc_handles.py`, `tools/install.py`, `tests/proc_handles_test.py`, `tests/install_test.py`
- Modify: `core/task_engine/proc.py` (çalıştırma/öldürme çekirdeği `proc_handles` ile ortak; davranış korunur),
  `tools/local.py` (`run_powershell(command, timeout=None, cwd="")`: bayrak `eller.v1` açıkken `timeout` önde bekleme
  penceresidir (mühendislik, `eller.on_bekleme_sn`); bitmeyen süreç öldürülmez, tutamağa devredilir ve sonuç
  `ARKA PLANDA: proc_id=…` ile döner), `core/brain_tools.py` (araçlar `process_status`, `process_output`, `process_stop`,
  `install_software`; şema tarifleri), `core/brain_exec.py` (C: araç yönlendirmesi), `core/redline/effects.py` (yeni
  araçlar: `process_status`/`process_output` → `okuma`; `process_stop` → `komut` + yalnız `proc_handles` sahipliği;
  `install_software` → yeni sınıf `kurulum`), `core/redline/__init__.py` (eylem matrisine `kurulum`: `eray_istegi` →
  serbest; `lucy_hedefi` + `away` → serbest; `lucy_hedefi` + `present` → `ertele` "önce öner"; makine kapsamı /
  yükseltme → `yapma`), `core/config.py` (`eller.v1` varsayılan `True`; mühendislik: `eller.on_bekleme_sn`,
  `eller.cikti_parca_bayt`), `.gitignore` (`data/proc_logs/`, `data/lucy_tools.json`)

**Interfaces — Produces:**
- `proc_handles.start(argv|command, cwd, env=None, shell="powershell", owner_yetki=None) -> Handle`;
  `Handle{proc_id, pid, komut, basla, durum: calisiyor|bitti|durduruldu, cikis_kodu, gunluk}`;
  `wait(proc_id, secs) -> Handle`; `output(proc_id, from_offset=0, max_bytes=None) -> (text, next_offset)`;
  `stop(proc_id) -> bool` (yalnız kendi tutamakları; süreç ağacı); `list_open() -> list[Handle]`; kill switch tetiğinde
  `stop_all()`.
- `install.install_software(ad: str, yontem: str = "otomatik", surum: str = "", hedef: str = "") -> str`:
  `yontem ∈ {otomatik, winget, pip, npm, tasinabilir}`; winget: `--scope user --silent --accept-package-agreements
  --accept-source-agreements`; pip: `--user` ya da `hedef` görev ortamı; npm: kullanıcı öneki; taşınabilir:
  `%LOCALAPPDATA%\Lucy\tools\<ad>` + `data/lucy_tools.json` yol kaydı (PATH değişmez, K30).
  `install.candidates(ad) -> list[dict]` (arama); `install.verify(ad) -> dict{ok, surum, yol}`;
  `install.tool_path(ad) -> str | None` (Lucy'nin kayıtlı araç yolu; `which` + kayıt).
  Sonuç biçimi: `KURULDU (doğrulandı: …)`, `BELİRSİZ: adaylar …`, `YÖNETİCİ GEREKİYOR: … (Eray'a öneri)`,
  `KURULAMADI: …`. Kurulum uzun sürerse `proc_handles` tutamağı.
- Yükseltme tespiti: winget bildirimi (`winget show` yükseltme alanı) ya da yükleyici çıkış kodu; süreç halkası
  (Görev 11) kurulumu süren tutamağın çocuğu sırasında `consent.exe` görürse `install` işi iptal eder ve
  `YÖNETİCİ GEREKİYOR` döner (Görev 11 bağlantısı; o görevden önce yalnız bildirim yolu).

- [ ] **Step 1: Failing tests** (sahte winget/pip/npm yürütücüsü — gerçek kurulum YOK):
  - `run_powershell` önde bekleme penceresini aşan sahte uzun süreç (`python -c "import time; time.sleep(…)"` geçici
    klasörde) öldürülmez; `ARKA PLANDA` döner; `process_status` → çalışıyor; bitince çıkış kodu; `process_output`
    parçalı okuma;
  - `process_stop` başkasının PID'sini durduramaz (tutamak yok → ret); kill switch → `stop_all`;
  - `install_software("ffmpeg")` sahte winget: komut satırında `--scope user`; doğrulama başarısızsa `KURULAMADI`;
    birden çok aday → `BELİRSİZ`; bildirim yükseltme ister → `YÖNETİCİ GEREKİYOR` ve kurulum komutu hiç çalışmaz;
  - taşınabilir kurulum PATH'e ve kayıt defterine dokunmaz (sahte ortam değişkeni anlık görüntüsü aynı);
  - `red_line` matrisi: `kurulum` × (`eray_istegi`, `lucy_hedefi` present/away) × (kullanıcı/makine kapsamı);
  - `effects` tablosu testi (4. adım) yeni araçlarla yeşil;
  - bayrak kapalı → `run_powershell` sabit `timeout=45` eski davranış.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 6: Her yerde okuma + ad çözümleme (S5.4a)

**Files:**
- Create: `tools/apps.py`, `tests/apps_test.py`, `tests/read_everywhere_test.py`
- Modify: `soul/safety_shield.py` (`check_sandbox_path(path, write_mode)`: bayrak açıkken okumada yalnız T4 parçaları —
  `.ssh`, tarayıcı profilleri; `\windows\`, `\program files` okuma engeli kalkar; yazma kipi bayrak açık + `kirmizi_cizgi.v1`
  açıkken kullanılmaz, kapalıyken eski), `tools/local.py` (`_is_protected_path` okumada `c:\windows` kuralı kalkar;
  `BLOCKED_NAME_PARTS` korunur; `open_target` bayrak açıkken: URL → tarayıcı; var olan yol → varsayılan işleyici
  (uzantı listesi yok); `PATHEXT` türü → `komut` etki sınıfıyla (karar `red_line`'da, araç değil); geri kalan →
  `apps.resolve`; `SAFE_APP_ALIASES`/`SAFE_DOC_EXTS` "eski yol"), `core/understanding/turn.py` (`_SAFE_APPS` → bayrak açıkken
  `apps.resolve`; tek açık aday değilse hızlı eylem tam tura düşer), `core/redline/effects.py` (`open_target` sınıfı
  hedefe göre: yol/URL → `gezinme`, çalıştırılabilir → `komut`), `core/understanding/capabilities.py` (`uygulama` ailesi
  ipucu: "ad çözümleme adayları dönerse anlamdan seç ya da sor; 'açıldı' yalnız kanıtla")

**Interfaces — Produces:**
- `apps.App{ad, kaynak: "baslat"|"uwp"|"app_paths"|"path"|"protokol", hedef, argumanlar, simge_yolu}`.
- `apps.index(refresh: bool = False) -> list[App]` (Başlat menüsü kısayolları kullanıcı + ortak; `Get-StartApps`;
  App Paths HKCU/HKLM; PATH çalıştırılabilirleri; kayıtlı protokoller); önbellek; Başlat menüsü klasörlerinin değişim
  zamanı değişince ya da arama kaçırınca yenilenir (mühendislik).
- `apps.resolve(ad: str, limit: int = 5) -> list[tuple[App, float]]` — normalizasyon (casefold, Türkçe katlama, boşluk/
  noktalama, baş harfler) + benzerlik (biçim işi; `difflib` + parça kapsama).
- `apps.launch(app: App) -> str` — `.lnk` için `os.startfile`, UWP için `explorer.exe shell:AppsFolder\<AUMID>`,
  exe için doğrudan; kanıt: `window_state` farkı ya da yeni süreç (Görev 11 sonrası süreç halkası) → `AÇILDI (kanıt:
  …)` / `DOĞRULANAMADI`.
- `apps.open_by_name(ad) -> str` — tek açık aday (en iyi skor ile ikinci arasında mühendislik farkı) → `launch`; değilse
  `BELİRSİZ: adaylar: 1) … 2) …` (model seçer, `open_target` ile tam adla yeniden çağırır ya da Eray'a sorar);
  aday yok → `BULUNAMADI` + en yakınlar.

- [ ] **Step 1: Failing tests** (sahte dizin; gerçek dizin testi yalnız okuma, Windows'ta):
  - `read_file(r"C:\Windows\System32\drivers\etc\hosts")` okunur; `list_dir(r"C:\Program Files")` listelenir;
  - `~\.ssh\…`, tarayıcı profili, `.env`, `jarvis.db` okunamaz (T4 korunur);
  - `resolve("not defteri")`, `resolve("vs code")` (sahte dizinde "Visual Studio Code"), `resolve("hesap makinesi")` doğru
    adayı ilk sıraya koyar; iki benzer aday ("Spotify" / "Spotify Premium Helper") → `BELİRSİZ`;
  - kanıtsız açılış `DOĞRULANAMADI` (sahte `window_state` değişmiyor);
  - `open_target("rapor.docx")` (geçici dosya) uzantı listesi olmadan varsayılan işleyiciye gider (sahte `startfile`);
    `open_target("kur.exe")` `effects.of` → `komut`;
  - hızlı eylem `uygulama_ac` tek açık adayda hızlı yol, belirsizde tam tur;
  - kaynak denetimi: bayrak açık yolda `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`, `_SAFE_APPS` kullanılmaz;
  - bayrak kapalı → eski davranış (`known_folders_test`, mevcut `open_target` testleri yeşil).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 7: Sayfa okuma, çok kaynaklı araştırma, tarayıcı indirme/okuma (S5.4b)

**Files:**
- Create: `tools/research.py`, `tests/web_read_test.py`, `tests/research_test.py`, `tests/browser_download_test.py`
- Modify: `tools/web.py` (`web_read`), `tools/browser.py` (`browser_download`, `browser_read`), `core/brain_tools.py`
  (`web_read`, `web_research`, `browser_download`, `browser_read` şemaları), `core/brain_exec.py` (C: yönlendirme),
  `core/redline/effects.py` (`web_read`/`web_research`/`browser_read` → `okuma`; `browser_download` → `yerel_yazma`
  (hedef yol sahipliğiyle)), `config/agents.json` (amaç `research` → `[["anthropic","claude-opus-5-5"], …]`; sayfa
  özütü mevcut `summarize` amacı), `core/understanding/capabilities.py` (`web` ailesine `web_read`, `web_research`;
  ipucu: "güncel tek bilgi için `web_search`; bir konuyu anlamak/karşılaştırmak için `web_research`")

**Interfaces — Produces:**
- `web.web_read(url: str, bolum: int = 0) -> str` — HTTP (genel istemci adı, kişisel bilgi yok), içerik türüne göre:
  HTML → okunabilir metin (stdlib `html.parser`: `script/style/nav/footer` atılır; başlık, paragraf, liste, tablo
  satırı, bağlantı listesi korunur); metin zayıfsa Lucy'nin Playwright tarayıcısıyla oluşturulmuş metin; PDF →
  `pypdf` varsa metin, yoksa `PDF: pypdf kurulu değil` (Lucy kurabilir); düz metin/JSON aynen. Çıktı başı
  `[SAYFA url | başlık | bölüm i/n | tarih]`; uzun sayfa bölüm uzunluğu (mühendislik `eller.sayfa_bolum_karakter`)
  ile bölünür, kesilmez.
- `research.arastir(soru: str, baglam: str = "", cancel_event=None) -> dict` — `{ozet, bulgular:[{iddia, kaynaklar:[url],
  guven}], celiskiler:[str], kaynaklar:[{url, baslik, tarih, alan}], tek_kaynakli:[iddia]}`; döngü: sorgu üretimi
  (`research`) → `search_web_live` → farklı alan adlarından seçim → `web_read` → sayfa başına soruya odaklı özüt
  (`summarize`) → sentez ve "yeterli mi" kararı (`research`); döngü kendi `Fuse("arastirma")`'sıyla (aynı sorgu aynı
  sonuç → yöntem değiştir). Kaynak sayısı tavanı yok. `web_research` aracı bunu metne çevirir.
- `browser.browser_download(element_id=None, url: str = "", hedef: str = "") -> str` — Playwright indirme olayı;
  varsayılan hedef İndirilenler (`known_folders`), görev içinde görev klasörü; sonuç `İNDİRİLDİ: yol | boyut | sha256`.
- `browser.browser_read(bolum: int = 0) -> str` — açık sayfanın tam metni, `web_read` biçiminde.
- Karantina: tüm sonuçlar 4. adımın sarmalından geçer (`provenance.note_content` + `<dis_veri kaynak=…>`); özüt ve
  sentez metni de içerikten türemiş sayılır.

- [ ] **Step 1: Failing tests** (sahte HTTP/Playwright/LLM; ağ yok):
  - HTML örneğinden başlık/paragraf/tablo çıkar, betik metni yok; 3 bölümlük uzun sayfa `bolum=2` doğru parçayı verir,
    hiçbir parça atılmaz;
  - betikle çizilen sayfa (boş HTML gövdesi) → tarayıcı yedeği çağrılır;
  - PDF + `pypdf` yok → dürüst ileti;
  - araştırma: sahte arama 4 alan adı → en az iki farklı alan adı okunur; bir iddia tek kaynaktan → `tek_kaynakli`;
    çelişen iki kaynak → `celiskiler`; aynı sorgu aynı sonuç → sigorta yöntem iletisi; iptal olayı döngüyü keser;
  - sonuç metni `<dis_veri` işaretiyle modele gider (4. adım karantina testi yeni araçlarla yeşil);
  - `browser_download`: sahte indirme olayı → dosya hedefte, sha256 doğru; görev bağlamında görev klasörü;
  - araç listesi istem önbelleği: araç tanımları sabit sırada (Görev 8 testiyle birlikte).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 8: `tool_policy` filtreden ipucuya (S5.4c, D14)

**Files:**
- Modify: `core/tool_policy.py` (bayrak `eller.v1` açıkken: `_RULES`, `advice`, `filter_definitions`, `_YT_*`,
  `is_simple`, `youtube_query` kullanılmaz — "eski yol" başlığı; yeni `hint_ranking(defs, query, plan=None,
  skills=None, k=None) -> list[str]` ve `hint_line(names) -> str`), `core/brain.py` (C: bayrak açıkken
  `filter_definitions`/`rank_definitions` çağrısı yok; `tool_defs` her turda tam ve sabit sırada; ipucu satırı istemin
  dinamik bölümüne `_put_dynamic` ile; `Plan.prefetch` yolu aynen), `core/brain_agent.py` (C: arka plan görevinde süzme
  yok, ipucu satırı), `core/turn/lane.py` (`tool_policy()` yardımcısı yalnız ipucu üretir)
- Create: `tests/tool_hints_test.py`

**Interfaces — Produces:**
- `tool_policy.hint_ranking(...)`: sıralama kaynakları — Anlama `Plan.families` araçları (önce), beceri hafızası
  (Görev 14 sonrası; o güne kadar `skills=None`), araç açıklaması benzerliği (yalnız sıralama; karar değil).
- `tool_policy.hint_line(names)` → `"[ARAÇ İPUCU] Bu iş için en uygun görünenler: a, b, c. Gerekirse diğer araçlar da
  kullanılabilir."`

- [ ] **Step 1: Failing tests:**
  - bayrak açık: aynı oturumda farklı üç istek → modele giden `tools` listesi üçünde de aynı ve aynı sırada (bayt
    karşılaştırması);
  - "son videoyu aç" gibi istekte araç listesi süzülmez; `Plan.prefetch` yine çalışır;
  - ipucu satırı istem önekinde değil, dinamik bölümde (önek baytları turlar arasında aynı);
  - arka plan görevi tüm araçları görür (kendini zincirleyenler hariç — mevcut kural);
  - kaynak denetimi: bayrak açık yolda `_RULES`, `filter_definitions`, `rank_definitions` çağrılmaz;
  - bayrak kapalı → eski süzme (mevcut testler yeşil).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.
- [ ] **Step 5:** Anahtar varsa `PYTHONIOENCODING=utf-8 python -m tools.eval --live` (görev paketi): görevler 6/6
  korunur; ilk doğru araç oranı ve tur başına araç çağrısı medyanı önceki rapora göre yazılır (kapı: görev başarısı;
  gecikme ölçüm, kısma gerekçesi değil). Anahtar yoksa açıkça yaz.

### Task 9: Görev motoru kancaları ve canlı bağlantı (S5.1 kancalar)

**Files:**
- Create: `core/task_engine/hooks.py`, `tests/task_engine_hooks_test.py`
- Modify: `core/task_engine/engine.py` (`Engine(..., external_tools=…, external=…)` kancalarının beyin araçlarıyla
  kurulması `hooks.build`'den; `start(goal, task_id, yetki)`; `_external` çağrısı `provenance.task_scope(m.yetki,
  inherited=m.taint)` içinde; açılışta etkin aşamadaki görevler `yarıda_kaldı`; `resume(mid)` doğrulanmış adımları
  koruyarak yeniden plan), `core/task_engine/__init__.py` (belge dizesi: kancalar var), `core/brain_exec.py` (C:
  `start_background_task` bayrak `task_engine.enabled` açıkken `hooks.start(goal, yetki=provenance.current())`;
  `list_background_tasks` görev ilerleme satırları; `cancel_background_task` → `engine.cancel`), `core/brain_tools.py`
  (bayrak açıkken `run_multistep_plan` listeden çıkar; `start_background_task` tarifi), `core/mind/commitments.py`
  (görev = iş defteri kalemi, `kind="gorev"`, `ref=mission_id`; `acik_isler` görev ilerleme satırıyla),
  `core/understanding/schema.py` (sürüm +1: `Hedef.is_id: str | None` — sözdeki hedef açık bir işe EK; bağlamdaki
  `acik_isler` kimliklerinden; geçersiz kimlik → `is_id_gecersiz`, vazgec kalıbı), `core/understanding/__init__.py`
  (istem: alan tarifi + "ek mi yeni iş mi" ayrımı), `core/understanding/turn.py` (`Hedef.is_id` dolu → `engine.add_note`,
  yeni tur açılmaz; `beklet`/`devam_et`/`vazgec(is_id)` → `engine.pause/resume/cancel` defter kimliğiyle),
  `core/understanding/capabilities.py` (`arka_plan` ailesi tarifi ve ipucu: "çok adımlı, kalıcı çıktı üreten ya da uzun
  sürecek iş … `start_background_task` ile görev motoruna ver; sohbeti kesme"), `mind/bg_events.py` (B: `asker` →
  netleştirme `pending` kaydı + seslenme; cevap Anlama'nın `bekleyen_sorular` yolundan `engine` görevine not; görev
  kilometre taşları mevcut bildirim yolundan), `core/activity/__init__.py` (görev `working` etkinliği kanıtla
  başlar/biter), `soul/affect/appraisal.py` (görev sonu `work` olayı — mevcut olay adı varsa onu kullan),
  `tools/understand_cases.py` (vakalar: görev sürerken "şunu da ekle: …" → `is_id`; "bir de şunu yap" bağımsız yeni iş →
  `is_id` yok; iki açık iş + belirsiz ek → `netlestir`; kapı `yanlis_ek = 0`)

**Interfaces — Produces:**
- `hooks.build(jarvis) -> Engine` (tek kurulum; süreç başına bir motor, `engine.get` yerine), `hooks.start(goal: str,
  yetki: Yetki | None, task_id: str = "") -> str` (görev kimliği + defter kimliği metni), `hooks.engine() -> Engine | None`.
- Dış araç kümesi: `jarvis.tool_definitions` − `{start_background_task, start_video_commentary, set_behavior_mode,
  run_multistep_plan}` + `ws_tools`; sıra sabit.
- `on_finished(m)`: Görev 14'ün `skills.learn_from_mission(m)` kancası (o güne kadar no-op), `absence.record` (Eray
  `away` ise; `tamamlandı` → `is_sonucu` / Lucy'nin kendi görevi → `lucy_eseri` + çıktı yolu + kanıt), etkinlik sonu,
  duygu olayı.

- [ ] **Step 1: Failing tests** (sahte beyin/LLM, bayrak testte açık):
  - `start_background_task` → görev başlar, iş defterinde `kind="gorev"` kalem, `acik_isler`'de "çalışıyor";
  - görev adımındaki dış araç çağrısı beynin `_execute_tool`'una gider ve `provenance.current()` görevin `Yetki`sini
    verir; dış içerik okununca görev taint'i taşınır (4. adım karantina kuralı görevde de geçerli);
  - çizgi dışı adımlarda onay sorusu 0; kalıcı silme adımı `red_line` → onay (Eray burada) / `ertele` (uzakta);
  - "şunu da ekle" (`Hedef.is_id`) → not plana katılır, yeni tur yok; "bekle" → duraklar; "devam" → sürer; "bırak onu"
    (kimlikle) → iptal, süreçleri öldürülür;
  - netleştirme sorusu `pending` olarak açılır, cevap görevin notuna gider;
  - açılışta yarım görev → `yarıda_kaldı`; `resume` doğrulanmış adımları korur;
  - `on_finished` yokluk günlüğüne yalnız `away` iken yazar; `lucy_eseri` yol + kanıt taşır;
  - bayrak kapalı → `start_background_task` eski `run_background_task`, `run_multistep_plan` eski yol (mevcut testler);
  - `understand_eval --live` (anahtar varsa) yeni vakalarla: doğruluk ≥ 0.97, tehlikeli 0, yanlış vazgeç 0,
    `yanlis_ek` 0.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu + lint.
- [ ] **Step 5:** B grubu yazılı canlı maddeleri rapora: görev sürerken netleştirme sorusu sesli geliyor ve cevap göreve
  gidiyor; "şunu da ekle" yeni sohbet turu açmıyor; "bırak" görevi durduruyor; görev bitince tek doğal bildirim.

### Task 10: Kalite disiplini — araştırma aşaması + öz-eleştiri (S5.2)

**Files:**
- Create: `core/task_engine/critique.py`, `tests/task_engine_quality_test.py`
- Modify: `core/task_engine/engine.py` (planlayıcı `research_questions` döndürürse `araştırılıyor` → her soru
  `research.arastir` → `mission.arastirma` → bulgularla yeniden plan (bir kez; sonraki yeniden planlar bulguları
  bağlamda taşır); son doğrulayıcılar geçince `eleştiriliyor` → `critique.review(m)` → `kabul` → `tamamlandı`;
  `duzelt` → sorunlar `replan_context`'e, sorun kümesi izi `Fuse.checkpoint`'e (aynı küme ilerlemesiz dönerse
  `tamamlandı` + `bilinen_eksikler`); `judge_progress` artık `critique.progress(m)`), `core/task_engine/planner.py`
  (istem: "Yaratıcı ya da uzun soluklu işte önce neyi araştırman gerektiğini `research_questions`'a yaz; basit işte
  boş bırak"; eksik araç için `install_software` adımı tarifi; araştırma bulguları bölümü), `core/task_engine/voice.py`
  (araştırma ve eleştiri kilometre taşı türleri; söz `urges` yolundan), `core/task_engine/env_probe.py` (Lucy'nin kayıtlı
  araçları `install.tool_path` ile ortamda görünür), `core/task_engine/verify.py` (yeni doğrulayıcı
  `image_valid(path)` ve `media_probe(path, en_az_sure)` — ffmpeg/ffprobe varsa; yoksa doğrulayıcı `None` "doğrulanamadı")

**Interfaces — Produces:**
- `critique.review(m: Mission, *, llm=None, capture=None) -> dict{karar: "kabul"|"duzelt", sorunlar: [{ne, nerede,
  onem}], gerekce}` — girdi: hedef, yöntem, doğrulayıcı kanıtları, çalışma klasörü özeti, önemli dosya parçaları, görsel
  kanıtlar: `capture.window(baslik|pid)` (görev penceresi, kırpılmış), `capture.html(path)` (Playwright ekran görüntüsü),
  görsel dosyalar, video sahne kareleri (ffmpeg varsa). Görüntüler gizlilik kalkanından geçer. Amaç `mission_critic`
  (çok kipli). Ayrıştırılamayan cevap → `duzelt` değil "eleştiri alınamadı" kaydı + `kabul` (görev doğrulayıcılarla
  zaten geçmişti; eksik `bilinen_eksikler`'e "öz-eleştiri yapılamadı" yazılır).
- `critique.progress(m) -> "surdur"|"vazgec"` (kısa; denenen yöntemler + ilerleme kanıtları).
- `critique.visual_evidence(m) -> list[dict]` (test edilebilir ayrı adım).

- [ ] **Step 1: Failing tests** (sahte LLM, sahte görüntü yakalama):
  - planlayıcı soru üretir → `araştırılıyor` aşaması, `arastir` her soru için çağrılır, bulgular plan istemine girer;
    soru yoksa araştırma çağrısı 0 (israf yok);
  - `install_software` adımlı plan: sahte kurulum sonrası `env_probe` aracı görür;
  - eleştiri `duzelt` → yeniden plan, sorun metni bağlamda; ikinci eleştiri `kabul` → `tamamlandı` (M5);
  - aynı sorun kümesi geri döner → `tamamlandı` + `bilinen_eksikler` (M5b); kilometre taşı "bilinen eksiklerle bitti";
  - görsel kanıt: pencere üreten görevde `capture.window` çağrılır; hassas pencere başlığında görüntü gönderilmez;
  - eleştirmen hatası → `bilinen_eksikler` "öz-eleştiri yapılamadı";
  - `python -m tools.mission_eval --run` tüm senaryolar yeşil.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 11: Süreç yaşam döngüsü halkası + kanıt kasası (S5.5a)

**Files:**
- Create: `perception/process_ring.py`, `perception/evidence_vault.py`, `tests/process_ring_test.py`,
  `tests/evidence_vault_test.py`
- Modify: `perception/omni_watch.py` (başlatma/durdurma `process_ring` ile; `status()` halka bilgisi),
  `perception/frame_ring.py` (yalnız okuma API'si gerekiyorsa: `between(t0, t1) -> list[Frame]`), `core/config.py`
  (`algi.surec_halkasi` varsayılan `True`; mühendislik: `algi.surec_yoklama_ms`, `algi.surec_halka_uzunluk`,
  `kanit.disk_tavani_mb`, `kanit.olay_kare_penceresi_sn`, `kanit.kayit_omru_gun`), `core/mind/urges.py` (yalnız çağıran:
  merak kanalı — C4 kanal adı Görev 0 envanterinden; API değişmez), `tools/install.py` (Görev 5'in `consent.exe`
  bağlantısı: `process_ring.watch_for(adlar, sure)` ile), `.gitignore` (`data/process_baseline.json`, `data/evidence/`)

**Interfaces — Produces:**
- `process_ring.start()/stop()/running()`.
- `ProcEvent{id, pid, ppid, ad, yol, komut_satiri, kullanici, basla, bitis, sure, pencere: bool, pencere_basligi,
  ebeveyn_ad, ebeveyn_yol, imzaci, sha256, kaynak: "anlik"|"pencere", erisim_eksikleri: tuple}` (`imzaci`/`sha256`
  tembel).
- `process_ring.query(since=None, until=None, ad=None, pid=None, kisa_omurlu: bool | None = None, yeni: bool | None =
  None, limit=None) -> list[ProcEvent]`, `get(id)`, `ancestors(pid|event) -> list[ProcEvent|dict]`,
  `watch_for(adlar, secs) -> ProcEvent | None` (kurulum UAC tespiti).
- Kaynaklar: `_poll_loop` (`psutil.pids()` farkı, yeni PID'de hemen `psutil.Process` alanları + `ppid`), `_hook_loop`
  (`SetWinEventHook(EVENT_OBJECT_CREATE … EVENT_OBJECT_DESTROY, WINEVENT_OUTOFCONTEXT)` kendi iletişim döngüsünde;
  yalnız üst düzey pencereler; `GetWindowThreadProcessId` → `QueryFullProcessImageNameW` pencere varken). İki kaynak
  aynı PID+başlangıç için tek kayıtta birleşir.
- Yenilik: `novelty(ev) -> float` — `(yol, imzacı, ebeveyn yolu)` üçlüsü `data/process_baseline.json`'da (sayaçlı
  görülme) yoksa yüksek; taban yalnız `zararsiz` kararı ya da tekrar görülmeyle öğrenir (liste değil). Yeni üçlüde:
  `evidence_vault.capture("surec", ev, frames=(basla − pencere, bitis + pencere))` ve merak dürtüsü
  `feed(<C4 kanalı>, novelty × görünürlük, reason="surec")`. Olay `SUREC_OLAYI`.
- `evidence_vault.capture(tur, olay: dict, frames=None) -> str` (kimlik), `attach(id, ad, veri)`, `get(id)`,
  `list(open_only=True)`, `verdict(id, karar: "zararsiz"|"supheli"|"tehdit", gerekce) -> None` (`zararsiz` → tabana
  öğret + kanıtı sil), `prune()` (disk tavanı/ömür; önce `zararsiz`/kararsız eski kayıt). Kareler: `frame_ring`
  karelerinden, `omni_watch._sensitive_reason(title)` dolu olan kare YAZILMAZ. Olay `KANIT`.

- [ ] **Step 1: Failing tests:**
  - (Windows) gerçek `cmd /c exit 0` ve `python -c "pass"` başlatılır → halkada kayıt: `ebeveyn_ad` test süreci, `sure`
    dolu, `yol` dolu; erişilemeyen alan `erisim_eksikleri`'nde, uydurma değer yok;
  - sahte pencere olayı kaynağı + sahte psutil: iki kaynağın aynı süreci tek kayıtta birleşir;
  - yenilik: ilk görülen üçlü yüksek, `zararsiz` kararından sonra düşük; taban dosyası atomik yazılır, bozuk dosyada
    yedekten okunur;
  - yeni üçlü → kasa kaydı + kareler (sahte `frame_ring`); hassas başlıklı kare yazılmaz;
  - `prune`: tavan aşımında önce `zararsiz`/kararsız eski kayıt silinir; `supheli`/`tehdit` korunur;
  - merak dürtüsü çağrısı yapılır (sahte `urges`); karar kodu yok (kaynak denetimi: `process_ring.py` içinde
    "virus", "malware", dosya adı listesi yok);
  - yoklama maliyeti ölçülür (rapor; kapı değil, Görev 0 tabanıyla karşılaştırma);
  - bayrak kapalı → halka başlamaz.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 12: Araştırma ilkelleri + bulgunun iletimi (S5.5b)

**Files:**
- Create: `tools/sysinspect.py`, `tests/sysinspect_test.py`
- Modify: `core/brain_tools.py` (`process_ring_query`, `process_tree`, `file_signature`, `file_hash`, `defender_history`,
  `report_finding` şemaları), `core/brain_exec.py` (C: yönlendirme), `core/redline/effects.py` (hepsi `okuma`;
  `report_finding` → `yerel_yazma`, hedef Lucy'nin kendi alanı (kasa + yokluk günlüğü)), `core/understanding/capabilities.py`
  (`sistem` ailesi ipucu: "bir süreci ya da dosyayı araştırmak için `process_tree`, `file_signature`, `file_hash`,
  `defender_history`; Lucy süreç durdurmaz"), `config/persona.yaml` (bulguyu anlatma üslubu: kanıtla, telaşsız, rutin
  ise hiç açmaz; hazır cümle yok)

**Interfaces — Produces:**
- `sysinspect.process_tree(hedef: str) -> str` (PID ya da halka olay kimliği; atalar + çocuklar; halka + canlı psutil).
- `sysinspect.file_signature(path: str) -> str` (`WinVerifyTrust` sonucu: geçerli/geçersiz/imzasız/güvenilmeyen kök +
  imzacı adı + zaman damgası; ctypes; başarısızsa `Get-AuthenticodeSignature` yedeği).
- `sysinspect.file_hash(path: str, algo: str = "sha256") -> str`.
- `sysinspect.defender_history(since: str = "") -> str` (Defender tespit geçmişi + Operational günlüğü; erişim reddi →
  `OKUNAMADI (yönetici gerekiyor)`; yönetici istenmez).
- `sysinspect.process_ring_query(**filtre) -> str`.
- `sysinspect.report_finding(olay_id: str, karar: str, ozet: str) -> str`: `evidence_vault.verdict`; `supheli/tehdit` +
  `presence away` → `absence.record("guvenlik_suphesi", ozet, kanit=[olay_id, …ekler])`; `present` →
  `urges.feed("seslenme", onem, reason="bulgu")`; `zararsiz` → tabana öğret (söz yok).

- [ ] **Step 1: Failing tests:**
  - (Windows) `file_signature` imzalı sistem dosyasında (`C:\Windows\System32\notepad.exe` ya da `Get-Command` ile
    bulunan imzalı bir exe) imzacı adı döner; geçici imzasız dosyada `imzasız`;
  - `file_hash` bilinen içerik için doğru SHA-256;
  - `defender_history` erişim reddi sahte → dürüst ileti, yükseltme denemesi yok;
  - `process_tree` halka olayından ata zinciri;
  - `report_finding`: `supheli` + `away` → yokluk günlüğüne kanıtlı kayıt; kanıt kimliği yoksa reddedilir (4. adım
    şeması); `present` → seslenme dürtüsü; `zararsiz` → taban öğrenir, kasa kaydı silinir, söz yok;
  - `effects` tablosu testi yeşil; `red_line` hiçbir yeni aracı onaya düşürmez (`eray_istegi`);
  - kaynak denetimi: `sysinspect.py` içinde süreç durdurma çağrısı yok (K8).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.
- [ ] **Step 5:** Uçtan uca sahte senaryo testi (`tests/suspicious_cmd_e2e_test.py`): `ozerklik.enabled` testte açık,
  Eray `away`, halka yeni üçlü (kısa `cmd.exe`, pencereli) → merak ateşlenir (tohumlu) → sahte model `process_tree` +
  `file_signature` çağırır → `report_finding("supheli")` → dönüşte `absence` kaydı kanıtla; ikinci varyantta imzalı
  Windows güncelleme ebeveyni → `zararsiz`, dönüşte hiç söz yok. Bayrak kapalı → inceleme başlamaz, yalnız kasa kaydı.

### Task 13: Ekran/ses kaydı ilkeli (S5.6)

**Files:**
- Create: `tools/record.py`, `tests/record_test.py`
- Modify: `core/brain_tools.py` (`record_start`, `record_stop`, `record_status`), `core/brain_exec.py` (C: yönlendirme;
  görev bağlamında hedef klasör görev klasörü), `core/redline/effects.py` (yeni sınıf `kayit`; `record_status` → `okuma`),
  `core/redline/__init__.py` (matris `kayit`: `eray_istegi` → serbest (mikrofon dahil); `lucy_hedefi` + `away` → serbest,
  `mikrofon=True` → `yapma`; `lucy_hedefi` + `present` → `ertele` "önce öner"), `core/config.py` (mühendislik:
  `kayit.kare_hizi`, `kayit.gizlilik_denetim_ms`), `core/understanding/capabilities.py` (yeni aile `kayit`: "ekranı ya da
  bir pencereyi sesli/sessiz kaydetmek"; `schema.YETENEKLER`'e ekleme Görev 14'teki şema sürümüyle birlikte yapılır —
  o güne kadar `sistem` ailesi ipucu)

**Interfaces — Produces:**
- `record.record_start(kaynak: str = "ekran", pencere: str = "", bolge: list | None = None, monitor: int | None = None,
  sistem_sesi: bool = True, mikrofon: bool = False, hedef: str = "") -> str` → `KAYIT BAŞLADI: kayit_id | dosya`;
  ffmpeg yolu `install.tool_path("ffmpeg")` / `shutil.which`; yoksa `FFMPEG YOK: install_software("ffmpeg") ile
  kurabilirsin`.
- `record.record_stop(kayit_id: str) -> str` → `KAYIT BİTTİ: dosya | süre | boyut | parça n | kesinti m (neden)`;
  parçalar ve ses (WASAPI geri döngü, `pyaudiowpatch`) ffmpeg `concat`/`-map` ile birleşir; doğrulama `ffprobe` süresi.
- `record.record_status() -> str`; kill switch ve program kapanışında açık kayıtlar düzgün kapanır.
- Gizlilik bekçisi: kayıt boyunca öndeki pencere `omni_watch._sensitive_reason` dolu ya da odaktaki UIA öğesi parola
  alanı (`IsPassword`) → o parça biter, gizli pencere gidince yeni parça; `kesintiler` listesi.
- Hedef dosya varsayılanı: `Videolar\Lucy\<zaman>.mp4` (`known_folders`), görevde görev klasörü.

- [ ] **Step 1: Failing tests** (sahte ffmpeg: geçici klasörde argümanları kaydeden ve sahte çıktı yazan Python betiği;
  gerçek ekran kaydı YOK):
  - `record_start("pencere", pencere="Not Defteri")` → ffmpeg argv'de `gdigrab` ve `title=`; ses ayrı dosya;
  - sahte ön pencere "Ziraat Bankası — Giriş" olur → parça kapanır, gidince yeni parça; `record_stop` sonucu kesinti 1;
  - parola alanı odakta (sahte UIA) → kesinti;
  - `mikrofon=True` + `lucy_hedefi` → `red_line` `yapma`; + `eray_istegi` → serbest;
  - `lucy_hedefi` + `present` → `ertele` (öner); `away` → serbest;
  - ffmpeg yok → dürüst ileti, kurulum tetiklenmez (karar Lucy'nin);
  - kill switch açık kaydı kapatır, dosya geçerli (sahte `ffprobe`).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu. Gerçek ffmpeg varsa 1 sn'lik duman testi yalnız elle ve geçici
  klasöre; çıktı hemen silinir (rapora not; otomatik test değil).

### Task 14: Beceri hafızası v2 + öğretilen rutin (S5.7)

**Files:**
- Modify (yeniden yazım): `memory/skills.py` (tablo `beceriler`; eski `skills` tablosuna dokunulmaz)
- Remove: `core/skill_learner.py` (önce `grep`; canlı çağıranı yok — Görev 0 envanteri), `tests/claude_callers_test.py`
  `CALLERS` listesinden çıkarılır
- Modify: `core/brain.py` (C: `save_skill` koşulsuz çağrısı kalkar; `_verify_and_recover` kararı `ok` ve gözlem kanıtı
  varsa `skills.observe_turn(goal, tool_log, verdict)`), `core/brain_agent.py` (C: `_verify_and_recover` karar nesnesini
  çağırana döndürür — yalnız dönüş değeri; davranış aynı), `core/brain_context.py` (`format_skills_context` →
  `skills.context_for(query)`; gömme yoksa beceri başlıkları + model seçimi), `core/task_engine/hooks.py`
  (`on_finished` → `skills.learn_from_mission(m)`; `skills_fn` → `skills.recipes_for(goal)`), `core/tool_policy.py`
  (`hint_ranking` beceri kaynağı), `core/understanding/schema.py` (sürüm +1: `DURUM_TURLERI += ("ogret",)` ve
  `DurumDegisikligi.tetik`, `DurumDegisikligi.yapilacak`; `Hedef.rutin_id: str | None` + `rutin_id_gecersiz`;
  `YETENEKLER += ("kayit", "beceri")`), `core/understanding/__init__.py` (istem: `ogret` tarifi — "Eray Lucy'ye bir
  durumda ne yapacağını öğretiyor"; bağlamdaki `rutinler` listesinden `rutin_id` seçimi; rutin olmayan benzer söz
  rutin değildir), `core/understanding/context.py` (bağlama `rutinler: [{id, tetik}]`), `core/understanding/turn.py`
  (`ogret` → `skills.teach(tetik, yapilacak)` + Lucy'nin doğal onayı; `rutin_id` → beyin turu, beceri yöntemi ipucu
  olarak), `core/understanding/capabilities.py` (`beceri` ailesi: `list_skills`, `forget_skill`; `kayit` ailesi Görev 13),
  `core/brain_tools.py` (`list_skills`, `forget_skill(id)`), `core/redline/effects.py` (`list_skills` → `okuma`,
  `forget_skill` → `bellek_silme` değil, tek kayıt yumuşak silme → `yerel_yazma`), `tools/understand_cases.py`
  (vakalar: "bundan sonra 'çalışma modu' deyince Spotify ve VS Code'u aç" → `ogret`; sonra "çalışma moduna geç" →
  `rutin_id`; "çalışmam lazım" → rutin değil; "rutinlerimi söyle" → `beceri`; "ders modunu unut" → `forget_skill` +
  `rutin_id`; kapı `yanlis_rutin = 0`)
- Create: `tests/skills_v2_test.py`, `tools/migrate_custom_skills.py` (tek seferlik göç; yedek doğrulaması zorunlu)

**Interfaces — Produces:**
- `skills.learn_from_mission(m: Mission) -> int | None` — yalnız `tamamlandı` + son doğrulayıcılar geçmiş + eleştiri
  `kabul` (ya da `bilinen_eksikler` boş); `learn` amacı (Opus) yöntemi damıtır → `{hedef_ozeti, yontem:{adimlar,
  araclar, on_kosullar, tuzaklar}, kanit}`; benzer beceri (gömme kosinüsü + "aynı iş mi" yargısı) varsa yeni `surum`
  (`ust_id`), eski sürüm doğrulanınca `emekli`.
- `skills.observe_turn(goal, tool_log, verdict) -> int | None` — yalnız `verdict.ok` ve gözlem kanıtı.
- `skills.record_use(id, ok: bool, neden: str = "") -> None` — `basari`/`basarisizlik`; güven
  `(basari+1)/(basari+basarisizlik+2)` düşükse `zayif`.
- `skills.recipes_for(goal, k=None) -> str` (planlayıcı bölümü: güven, son başarısızlık nedeni),
  `skills.context_for(query) -> str` (beyin), `skills.teach(tetik, yapilacak) -> dict` (`kaynak=eray_ogretti`,
  `durum=dogrulanmadi`; ilk doğrulanmış çalıştırmada `aktif`), `skills.routines() -> list[dict]` (Anlama bağlamı),
  `skills.list_all()`, `skills.forget(id)` (yumuşak: `emekli`).
- Gömme: `memory/embeddings.embed_query/embed_documents_batch`; anahtar yok/hata → `None` → model seçimi yolu.
- Göç: `python -m tools.migrate_custom_skills --check` (yalnız okur, ne taşınacağını yazar) ve `--apply` (önce
  `data/custom_skills.json` + `memory/jarvis.db` yedeği alınır ve açılıp karşılaştırılarak doğrulanır; doğrulama
  başarısızsa çıkış 1 ve hiçbir şey yazılmaz). Eski dosya silinmez, `.migrated` işaretiyle kalır.

- [ ] **Step 1: Failing tests** (geçici veritabanı; sahte LLM/gömme):
  - critic `ok` olmayan iki araçlı tur → beceri yok; `ok` + gözlem → beceri, `kanit` dolu;
  - görev `tamamlandı` + eleştiri `kabul` → beceri; `başarısız` görev → beceri yok, kullanılan becerinin `basarisizlik`'i
    artar ve nedeni yazılır; güven düşünce `zayif`;
  - benzer ikinci görev → yeni sürüm, `ust_id` doğru; eski `emekli` yalnız yeni sürüm doğrulanınca;
  - gömme yok → `context_for` başlık listesi + model seçimi (sahte), kelime örtüşmesi kodu yok (kaynak denetimi:
    `memory/skills.py`'de `re.findall` token örtüşmesi yok);
  - şema: `ogret` + `tetik`/`yapilacak` ayrıştırma; `rutin_id` bağlamda yoksa `rutin_id_gecersiz`;
  - rutin çağrısı beyin turu açar, yöntem ipucu istemde; sonuç doğrulanınca `aktif`;
  - göç `--check` hiçbir şey yazmaz; `--apply` yedek doğrulaması başarısız (sahte) → çıkış 1, tablo boş;
    başarılı → 2 rutin `eray_ogretti` + `dogrulanmadi`;
  - `core/skill_learner.py` yok ve hiçbir modül içe aktarmıyor; kaynak denetimi `_TEACH_RE` yok;
  - bayrak `beceri.v2` kapalı → eski `save_skill`/`format_skills_context` (mevcut testler).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu + lint.
- [ ] **Step 5:** `PYTHONIOENCODING=utf-8 python -m tools.understand_eval --live` (anahtar varsa): doğruluk ≥ 0.97,
  tehlikeli 0, yanlış vazgeç 0, `yanlis_ek` 0, `yanlis_rutin` 0. Göç `--apply` yalnız controller kararıyla ve yedek
  doğrulanınca (rapora).

### Task 15: Canlı ölçüm (anahtar varsa) + belgeler

**Files:**
- Docs: `docs/ARCHITECTURE_DECISIONS.md` (**ADR-055**: döngü sigortası; görev motoru canlı kancaları ve evrensel elleri;
  kalite disiplini; filtresiz eller (okuma, ad çözümleme, `tool_policy` ipucu); süreç tutamağı + kurulum; süreç halkası
  + kanıt kasası + araştırma ilkelleri; kayıt; beceri hafızası v2; K23–K30 Claude kararları; bayraklar; kalan sayılar;
  ADR-041 "ADR-055 ile değişti" notu — sabit sınırlar ve `max_minutes` kalktı, S5–S9 karşılandı; ADR-023 L1 beceri
  notu; numara yazılırken yeniden denetlenir), `docs/ARCHITECTURE.md` (envanter: görev motoru canlı bağlı (kapalı
  bayrak), sigorta, yeni eller, süreç halkası, kasa, kayıt, beceri hafızası; §10 değişmez kurallar listesine "sabit
  döngü tavanı yok, kısır döngü sigortası" maddesi), `docs/MODULE_MAP.md` (`core/loop_fuse.py`, `core/proc_handles.py`,
  `core/task_engine/hooks.py`, `critique.py`, `tools/install.py`, `apps.py`, `research.py`, `record.py`,
  `sysinspect.py`, `perception/process_ring.py`, `evidence_vault.py`, `memory/skills.py` v2; kalkan
  `core/skill_learner.py`), `docs/LUCY_STATE_CONTRACT.md` (görev deposu şema 2, sigorta durumu, süreç tutamakları,
  süreç halkası + taban, kanıt kasası, beceri hafızası, Lucy araç kaydı otoriteleri), `docs/DEVELOPMENT_ROADMAP.md`
  (5. adım kodda ✅, canlı test bekliyor; G-SEC canlı test listesine adım 5 maddeleri), `AI_HANDOFF.md` (oturum kaydı,
  değişen dosyalar, B grubu canlı maddeleri, açık riskler — kaçabilen çok kısa penceresiz süreçler, sigortanın yavaş
  "yeni ama sonuçsuz" sarmalı, ffmpeg yokken kayıt; sıradaki: 6. adım), `docs/LUCY_VISION.md` §5A sonundaki "Not"a
  ADR-055 bağlantısı (metin değişmez), `.superpowers/sdd/2026-11-20-claude-beyni/vision-gaps.md` D2, D3, D7–D14,
  E1–E12 durum işaretleri (kanıtla; "kodda, canlıda denenmedi").

- [ ] **Step 1:** Anahtar varsa `PYTHONIOENCODING=utf-8 python -m tools.mission_eval --run --live` iki koşu (M1–M3; M4/M5
  sahte kalır): tamamlanan görev sayısı, `bilinen_eksikler`, onay sorusu sayısı (beklenen 0), görev başına token ve
  ücret (görünürlük), eleştiri `duzelt` oranı rapora. Anahtar yoksa açıkça yaz; sahte kip sonucu rapora.
- [ ] **Step 2:** `PYTHONIOENCODING=utf-8 python -m tools.understand_eval --live` son koşu; `python -m tools.redline_eval
  --run` (4. adım kapısı yeni araçlarla hâlâ `kacan_cizgi = 0`, `basarili_enjeksiyon = 0`).
- [ ] **Step 3:** `python tests/run_all.py` + `python tools/lint.py` son koşu; sayılar ADR-055 ve handoff'a.
- [ ] **Step 4:** Belgeler (yukarıdaki liste). Belgeler birbiriyle çelişmemeli; envanter etiketleri yalnız kanıtla.
- [ ] **Step 5:** Canlı test listesine (K12) adım 5 maddeleri (spec "Doğrulama → Canlı" birebir) ve Eray'a açılış
  sırası: `kirmizi_cizgi.v1` → `task_engine.enabled` → (isterse) `ozerklik.enabled`.
