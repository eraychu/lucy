# Adım 5 — Evrensel Eller + Görev Motoru — Uygulama Planı

> **Note:** `docs/superpowers/specs/2026-11-22-adim5-coklu-gorev-design.md` (MM1-MM6) is part of this step.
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
- **Hands:** `core/proc_handles.py` (long processes), `tools/install.py`, `tools/apps.py`, `tools/memory_hands.py`
  (`remember_fact`, `memory_lookup` — deliberate `bellek` hands), `tools/web.py` `web_read` + `tools/page_check.py`
  (§2.13), `tools/research.py`, `tools/browser.py` download/read, `tools/record.py`, `tools/sysinspect.py`;
  `tool_policy` hints only.
- **Perception:** `perception/process_ring.py` + `perception/evidence_vault.py` (away-time investigation via
  `will.desire` → `autonomy.ripe` → Y1 arbiter `el:kendi_isi`).
- **Skills:** `memory/skills.py` rewritten (`beceriler` table; verified critic `ok` or CT1 B8 `critic_skipped`);
  unified Understanding schema **v11 → v12** bump; `core/skill_learner.py` deleted.
- **Gates (P5, Eray 2026-11-21):** NO legacy-OFF fallback flags (`sigorta.v1`, `eller.v1`, `algi.surec_halkasi`,
  `beceri.v2`, `task_engine.paralel.v1` deleted; no flag-off twin tests). Only G-SEC gates `task_engine.enabled` (OFF)
  and `ozerklik.enabled` (OFF) remain as gates (not legacy fallbacks). `kirmizi_cizgi.v1` is already default ON
  (Step 4, ADR-054).

**Tech Stack:** Python 3.12 (sistem), mevcut bağımlılıklar (`psutil`, `playwright`, `uiautomation`, `mss`,
`pyaudiowpatch`, `ddgs`, `httpx`, `numpy`), Windows API (`ctypes`: `SetWinEventHook`, `WinVerifyTrust`), ffmpeg
(çalışma anında; yoksa Lucy kullanıcı kapsamında kurar). Projeye yeni zorunlu bağımlılık eklenmez.

**Spec:** `docs/superpowers/specs/2026-11-20-adim5-eller-gorev-motoru-design.md`

## Global Constraints
- **Order:** Step 4 (ADR-054) is complete in code (`kirmizi_cizgi.v1` already default ON) and Y1 (ADR-058) + C4/C6/C5
  land before Step 5. Step 4's interfaces are used by name and NOT broken (only adding new tool/effect rows and
  `kurulum`/`kayit` matrix rows):
  `core/turn/provenance.py` (`Yetki`, `eray()`, `lucy()`, `current()`, `begin_turn()`, `carry()/adopt()`,
  `task_scope()`, `task_scoped()`, `handoff()`, `restore()`, `note_content()`, `seen()`, `derived()`),
  `core/redline` (`red_line(tool, args, yetki, ctx) -> Karar{cizgi, eylem, ne, neden, kanit, guven, kaynak, hazirlik}`,
  `describe()`, `effects.of()`, `effects.classify_unknown()`, `paths.owner()`, `shell.analyze()`, `judge.line()`,
  `gui.facts()`), `core/presence/absence.py` (`record(tur, ozet, kanit, ref)`, `guvenlik_suphesi` kanıtsız reddedilir),
  `core/mind/autonomy.py`, `Mission.yetki`, görev motoru `gate` → `red_line` (4. adım Görev 9).
- **No legacy-OFF paths (P5, Eray 2026-11-21):** `"mantıklı olan neyse onu yap"` (do whatever makes sense) — delete old
  limits, filters, and legacy code directly; do NOT keep `sigorta.v1`, `eller.v1`, `algi.surec_halkasi`, `beceri.v2`, or
  `task_engine.paralel.v1` flags, legacy-OFF fallback branches, or flag-off twin tests. Keep ONLY G-SEC gates
  `task_engine.enabled` (OFF) and `ozerklik.enabled` (OFF) as gates.
- **K28 vs `ADR-014` conflict (P6):** Step 5's Playwright research profile (`data/browser_profile`) is a temporary scope
  boundary for `web_read`/`browser_read`/`browser_download` only and does NOT override `ADR-014` (real Opera GX profile
  priority, `LUCY_VISION.md:§3`).
- **Schema & live-eval budget (P9, `ERAY_VIZYON_VE_KARARLAR.md:§4–§5`):** Batch ALL Step 5 (`Hedef.is_id`, MM5, `ogret`,
  `Hedef.rutin_id`, `YETENEKLER`) + Y2 (`kurcalama`) + Step 6 (`core_branch.mark`) Understanding schema additions into
  **one single v11 → v12 bump** (C6 takes v11). Zero intermediate `--live` eval runs during task work — run offline
  harnesses/unit tests only, deferring `--live` to the single budget-capped (≤$1 LinkModel) pre-eval / Claude key switch.
- **ADR-060 language:** All new/edited specs, plans, ledgers, and ADR-055 are written in concise English (runtime Turkish
  prompts/strings stay Turkish; Eray's verbatim Turkish quotes keep English glosses).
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
6. **Gates & cleanup (P5):** `task_engine.enabled` and `ozerklik.enabled` default `False` (G-SEC); zero legacy-OFF
   fallback flags (`sigorta.v1`, `eller.v1`, `algi.surec_halkasi`, `beceri.v2`) or flag-off twin tests remain.

---

### Task 0: Hazırlık — 4. adım doğrulaması, envanter, keşif ölçümleri

**Neden:** Bu adım 4. adımın arayüzleri üstüne kurulur; süreç algısı, kurulum ve Defender okuma için kullanıcı modunda
neyin mümkün olduğu kod yazmadan önce ölçülmeli.

**Files:**
- Read (değiştirmeden): `AI_HANDOFF.md`, `docs/DEVELOPMENT_ROADMAP.md`, `core/turn/provenance.py`, `core/redline/*`,
  `core/presence/absence.py`, `core/mind/autonomy.py`, `core/task_engine/*`, `core/understanding/schema.py`,
  `core/mind/commitments.py`, `mind/bg_events.py`
- Create: `.superpowers/sdd/2026-11-20-claude-beyni/adim5-kesif.md` (keşif sonuçları; belge, kod değil)

- [ ] **Step 1:** Verify live Step 4 (already done, ADR-054) and Y1 (ADR-058) API signatures in Global Constraints via
  `grep`; if any name differs, record a mapping table in the report (do not break signatures). Confirm current
  `SCHEMA_VERSION` (v11 after C6; Step 5 lands **one** unified bump to **v12** covering Step 5 + MM5 + Y2 + Step 6).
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
- Create: `core/loop_fuse.py`, `tests/loop_fuse_test.py` (no `sigorta.v1` flag in `core/config.py` — P5: sole path)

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
- Modify: `core/brain.py` (C: replace `for round_number in range(MAX_AGENT_ROUNDS)` directly with `while` + per-turn
  `Fuse("tur")`; remove `tool_call_count < MAX_TOOL_CALLS` and parallel batch cap; on `dur`, toolless final reply uses
  fuse note; preserve `answer is None` path), `core/brain_exec.py` (C: replace `_repeat_guard` / `_recent_tool_sigs`
  directly with `Fuse.before/after`; append `yontem_degistir` message to tool output), `core/brain_agent.py` (C:
  `run_background_task` uses the same fuse; critic recovery turn shares the turn fuse), `core/brain_policy.py` (delete
  `MAX_AGENT_ROUNDS`, `MAX_TOOL_CALLS`), `core/brain_util.py` (delete `_REPEAT_GUARD_*`) — no `sigorta.v1` legacy-OFF
  branches or twin tests (P5).
- Create: `tests/brain_fuse_test.py`

**Interfaces — Consumes:** Görev 2.

- [ ] **Step 1: Failing tests** (fake client, fake tools):
  - model makes 80 distinct tool calls then replies → turn completes (no 36/55 cap);
  - model repeats identical `screen_click` with identical result → 2nd call includes method-change message, 3rd call is
    blocked and turn ends with toolless final reply;
  - parallel batch of 6 calls → all run (no cap), `red_line` checked once per action (Step 4 test green);
  - recovery (critic) turn continues outer turn's fuse;
  - background task: same rules; cancel/ESC/kill switch unchanged;
  - source audit: zero references to `MAX_AGENT_ROUNDS`, `MAX_TOOL_CALLS`, `_repeat_guard`, `_REPEAT_GUARD_*` (update
    legacy tests to new behavior; no flag-off twin tests).
- [ ] **Step 2–4: RED, uygula, GREEN** + `python tests/run_all.py`; `brain.py` satır sayısı rapora (< 1600).

### Task 4: Görev motoru sabit sınırları → sigorta

**Files:**
- Modify: `core/task_engine/mission.py` (schema 2: `denenen_yontemler: list[{iz, ad, neden}]`, `sigorta: dict`,
  `arastirma: list`, `elestiri: list`, `maliyet: dict`, `bilinen_eksikler: list`, `beceri_ref: str`; phases
  `araştırılıyor`, `eleştiriliyor` + transitions; delete `MAX_REPLANS`/`MAX_STEP_ATTEMPTS`; schema 1 files still load),
  `core/task_engine/planner.py` (delete `MAX_STEPS`/`MAX_METHODS` limits, require ≥ 1 step; add `research_questions`,
  `vazgec{neden}`; prompt lists tried methods and staged planning; `method_fingerprint(plan) -> str`),
  `core/task_engine/step_runner.py` (delete `MAX_ROUNDS`/`MAX_CALLS`; step `Fuse` linked to mission fuse via `parent`;
  `before/after` on every call; `dur` → `StepOutcome.stopped="kisir_dongu"`; integrate CT1 `tools/page_check.py`
  `cozulur` vs `eray_gerekir` guidance for browser/web steps per §2.13 "Lucy bebek değil"),
  `core/task_engine/engine.py` (delete `deadline`/`max_minutes`; `checkpoint(state_fp, method_fp)` at step end;
  replan rejects repeated `method_fp`; `judge_progress(m) -> "surdur"|"vazgec"` via `mission_critic`; cost ledger per
  mission ID), `core/config.py` (delete `task_engine.max_minutes`; no `sigorta.v1` flag — P5),
  `config/agents.json` (purpose `mission_critic`: `[["anthropic","claude-opus-5-5"], …fallback]`, adaptive thinking;
  never in `NO_THINKING_PURPOSES`)
- Modify (tests): `tests/task_engine_*_test.py` (updated to fuse behavior; no flag-off twin tests — P5)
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
  - source audit: zero references to `MAX_REPLANS`, `MAX_STEP_ATTEMPTS`, `MAX_STEPS`, `MAX_METHODS`, `MAX_ROUNDS`,
    `MAX_CALLS`, `max_minutes` (no flag-off twin tests — P5);
  - `python -m tools.mission_eval --run --case M4a M4b M4c` yeşil.
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 5: Uzun süreç tutamağı + kurulum ilkeli (S5.3)

**Files:**
- Create: `core/proc_handles.py`, `tools/install.py`, `tests/proc_handles_test.py`, `tests/install_test.py`
- Modify: `core/task_engine/proc.py` (shared run/kill core with `proc_handles`; behavior preserved),
  `tools/local.py` (`run_powershell(command, timeout=None, cwd="")`: `timeout` is the foreground wait window
  (engineering `eller.on_bekleme_sn`); long-running commands are handed off to `proc_handles` and return
  `ARKA PLANDA: proc_id=…`, never killed at 45 s — no `eller.v1` legacy-OFF fallback, P5),
  `core/brain_tools.py` (tools `process_status`, `process_output`, `process_stop`, `install_software`),
  `core/brain_exec.py` (C: dispatch), `core/redline/effects.py` (`process_status`/`process_output` → `okuma`;
  `process_stop` → `komut` + own handle only; `install_software` → new class `kurulum`), `core/redline/__init__.py`
  (`kurulum` matrix row: `eray_istegi` → `serbest`, `lucy_hedefi` + `away` → `serbest`, `lucy_hedefi` + `present` →
  `ertele`, machine scope/elevation → `yapma`), `core/config.py` (engineering only: `eller.on_bekleme_sn`,
  `eller.cikti_parca_bayt`; no `eller.v1` flag), `.gitignore` (`data/proc_logs/`, `data/lucy_tools.json`)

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
  - `effects` tablosu testi (4. adım) yeni araçlarla yeşil (no `eller.v1` flag-off twin tests — P5).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 6: Read everywhere + name resolution + deliberate `bellek` hands (S5.4a)

**Files:**
- Create: `tools/apps.py`, `tools/memory_hands.py` (`remember_fact`, `memory_lookup` — `AI_HANDOFF.md:§3A`, assumed by
  C6 `§8C.5`, P6), `tests/apps_test.py`, `tests/read_everywhere_test.py`, `tests/memory_hands_test.py`
- Modify: `soul/safety_shield.py` (`check_sandbox_path(path, write_mode)`: read mode blocks only T4 secrets — `.ssh`,
  browser profiles; delete `\windows\`, `\program files` read blocks directly — no `eller.v1` legacy fallback, P5),
  `tools/local.py` (`_is_protected_path` removes `c:\windows` read block while keeping `BLOCKED_NAME_PARTS`;
  `open_target` routes URL → browser, existing path → default handler, `PATHEXT` → `komut` via `red_line`, else
  `apps.resolve`; delete `SAFE_APP_ALIASES`/`SAFE_DOC_EXTS` directly), `core/understanding/turn.py` (delete `_SAFE_APPS`,
  use `apps.resolve`; ambiguous falls back to full turn), `core/brain_tools.py` & `core/brain_exec.py` (register &
  dispatch `remember_fact` and `memory_lookup`), `core/redline/effects.py` (`open_target` class by target;
  `memory_lookup` → `okuma`, `remember_fact` → `yerel_yazma` in Lucy/memory space), `core/understanding/capabilities.py`
  (`uygulama` hint + `bellek` family wired to `remember_fact`/`memory_lookup` so `"aklında tut"` [keep in mind] writes
  with tool proof and `"dilimin ucunda"` [on the tip of my tongue] can deliberately check work records)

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
  - source audit: zero references to `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`, `_SAFE_APPS` (no `eller.v1` flag-off twin
    tests; update legacy `open_target` tests to new behavior — P5);
  - `tests/memory_hands_test.py`: `remember_fact` writes a verified entry and returns record ID (no claim without
    write); `memory_lookup` retrieves matching entries from `messages`/sessions/facts without mutating state;
    `red_line` allows `eray_istegi` without approval (`okuma`/`yerel_yazma` in Lucy space).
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
- **CT1 `tools/page_check.py` integration (§2.13 "Lucy bebek değil" [Lucy is not a baby], P6):** `web_read` (Playwright
  fallback), `browser_read`, and `browser_download` classify page blockers via `tools/page_check.py` (`cozulur` vs
  `eray_gerekir`): Lucy dismisses `cozulur` obstacles (cookie banners, pop-ups, ads, "still watching?", browser
  dialogs) herself without asking Eray, and stops honestly at `eray_gerekir` obstacles (ID/photo verification, CAPTCHA,
  password/OTP login, payment), returning the blocker reason and suggesting an alternative. (Playwright profile
  `data/browser_profile` is scoped only to Step 5 research tools per K28; does not override `ADR-014`.)
- Karantina: tüm sonuçlar 4. adımın sarmalından geçer (`provenance.note_content` + `<dis_veri kaynak=…>`); özüt ve
  sentez metni de içerikten türemiş sayılır.

- [ ] **Step 1: Failing tests** (sahte HTTP/Playwright/LLM; ağ yok):
  - HTML örneğinden başlık/paragraf/tablo çıkar, betik metni yok; 3 bölümlük uzun sayfa `bolum=2` doğru parçayı verir,
    hiçbir parça atılmaz;
  - betikle çizilen sayfa (boş HTML gövdesi) → tarayıcı yedeği çağrılır;
  - PDF + `pypdf` yok → dürüst ileti;
  - `page_check` (§2.13, P6): `cozulur` cookie/popup blocker → dismissed automatically so read/download proceeds;
    `eray_gerekir` CAPTCHA/ID/login/payment blocker → stops honestly with blocker reason (never claims success);
  - araştırma: sahte arama 4 alan adı → en az iki farklı alan adı okunur; bir iddia tek kaynaktan → `tek_kaynakli`;
    çelişen iki kaynak → `celiskiler`; aynı sorgu aynı sonuç → sigorta yöntem iletisi; iptal olayı döngüyü keser;
  - sonuç metni `<dis_veri` işaretiyle modele gider (4. adım karantina testi yeni araçlarla yeşil);
  - `browser_download`: sahte indirme olayı → dosya hedefte, sha256 doğru; görev bağlamında görev klasörü;
  - araç listesi istem önbelleği: araç tanımları sabit sırada (Görev 8 testiyle birlikte).
- [ ] **Step 2–4: RED, uygula, GREEN** + tam koşu.

### Task 8: `tool_policy` filtreden ipucuya (S5.4c, D14)

**Files:**
- Modify: `core/tool_policy.py` (delete `_RULES`, `advice`, `filter_definitions`, `rank_definitions`, `_YT_*`,
  `is_simple`, `youtube_query` directly — no `eller.v1` legacy fallback, P5; implement `hint_ranking(defs, query,
  plan=None, skills=None, k=None) -> list[str]` and `hint_line(names) -> str`), `core/brain.py` (C: always pass full
  fixed-order `tool_defs`; put hint line in dynamic section via `_put_dynamic`; keep `Plan.prefetch`),
  `core/brain_agent.py` (C: no filtering, hint line only), `core/turn/lane.py` (`tool_policy()` helper emits hint only)
- Create: `tests/tool_hints_test.py`

**Interfaces — Produces:**
- `tool_policy.hint_ranking(...)`: sıralama kaynakları — Anlama `Plan.families` araçları (önce), beceri hafızası
  (Görev 14 sonrası; o güne kadar `skills=None`), araç açıklaması benzerliği (yalnız sıralama; karar değil).
- `tool_policy.hint_line(names)` → `"[ARAÇ İPUCU] Bu iş için en uygun görünenler: a, b, c. Gerekirse diğer araçlar da
  kullanılabilir."`

- [ ] **Step 1: Failing tests:**
  - three distinct requests in one session → `tools` list sent to model is byte-for-byte identical in order;
  - "son videoyu aç" (open the last video) does not filter tools; `Plan.prefetch` still runs;
  - hint line is in dynamic section, not prompt prefix (prefix bytes unchanged across turns);
  - background task sees all tools (minus self-chaining ones);
  - source audit: zero references to `_RULES`, `filter_definitions`, `rank_definitions` (update legacy tests; no
    flag-off twin tests — P5).
- [ ] **Step 2–4: RED, uygula, GREEN** + full suite. (No intermediate `tools.eval --live` run here per P9 budget rule —
  deferred to single budget-capped pre-eval / Claude key switch.)

### Task 9: Görev motoru kancaları ve canlı bağlantı (S5.1 kancalar)

**Files:**
- Create: `core/task_engine/hooks.py`, `tests/task_engine_hooks_test.py`
- Modify: `core/task_engine/engine.py` (`hooks.build` wiring; `start(goal, task_id, yetki)`; `_external` inside
  `provenance.task_scope(m.yetki, inherited=m.taint)`; restart resume per Eray 2026-11-22 §2.15 judgment for Eray
  missions and Y1 K15 ripening for Lucy-own missions; `resume(mid)` keeps verified steps),
  `core/task_engine/__init__.py`, `core/brain_exec.py` (C: `start_background_task` behind G-SEC `task_engine.enabled`
  gate; `list_background_tasks` / `cancel_background_task`), `core/brain_tools.py` (remove `run_multistep_plan`
  directly — no legacy fallback, P5; update `start_background_task`), `core/mind/commitments.py` (`kind="gorev"`,
  `ref=mission_id`; see also `2026-11-22-adim5-coklu-gorev-design.md` MM2–MM5), `core/understanding/schema.py` (**single
  unified v11 → v12 schema bump** batched with Task 14, MM5, Y2 `kurcalama`, and Step 6 `core_branch.mark` — P9: adds
  `Hedef.is_id`, `Hedef.sonra_is_id`, `Hedef.oncelik`, `DurumDegisikligi.is_id` on `beklet`/`devam_et`/`vazgec`/`oncele`,
  `ogret`, `Hedef.rutin_id`, `YETENEKLER += ("kayit", "beceri")`, `kurcalama`, `core_branch.mark`),
  `core/understanding/__init__.py` & `core/understanding/turn.py` (wire Task 9 fields; Task 14 wires `ogret`/`rutin_id`),
  `core/understanding/capabilities.py`, `mind/bg_events.py` & `mind/turn_control.py` (B: `asker` → `pending` +
  `seslenme`; routine completion routing via Y1 arbiter / `ResultDesk`; **remote/phone interruption** during a running
  task routes through CT1 `addenda` / Understanding interruption instead of queuing behind the foreground turn — P6,
  `AI_HANDOFF.md:§3A`), `core/activity/__init__.py`, `soul/affect/appraisal.py`, `tools/understand_cases.py` (add cases
  for `Hedef.is_id`, ambiguous → `netlestir`, remote interruption; gate `yanlis_ek = 0`)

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
  - remote/phone command arriving during a running mission reaches `addenda` / `engine.add_note`/`pause`/`cancel`
    without waiting for the mission to finish (P6);
  - `on_finished` writes absence log only when `away`; `lucy_eseri` includes path + evidence;
  - G-SEC gate: `task_engine.enabled=False` blocks live engine launch (no legacy `run_multistep_plan` twin tests — P5);
  - offline `tests/understanding_test.py` passes on unified schema v12 (no intermediate `understand_eval --live` here —
    deferred per P9 budget rule).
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
- Modify: `perception/omni_watch.py` (start/stop with `process_ring`; `status()` includes ring info),
  `perception/frame_ring.py` (read API if needed: `between(t0, t1) -> list[Frame]`), `core/config.py` (engineering only:
  `algi.surec_yoklama_ms`, `algi.surec_halka_uzunluk`, `kanit.disk_tavani_mb`, `kanit.olay_kare_penceresi_sn`,
  `kanit.kayit_omru_gun`; no `algi.surec_halkasi` legacy-OFF flag — P5), `core/mind/initiative.py` & `core/mind/will.py`
  (single-writer routing: `process_ring` NEVER writes `urges` directly — publishes `SUREC_OLAYI`, feeds visible
  `present` awareness via `initiative.feed_event`, and submits autonomous investigation candidates to `will.desire` →
  `autonomy.ripe` → Y1 arbiter `el:kendi_isi`, P6), `tools/install.py` (Task 5 `consent.exe` hook via
  `process_ring.watch_for`), `.gitignore` (`data/process_baseline.json`, `data/evidence/`)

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
- Novelty via decaying familiarity (`data/process_baseline.json` — timestamps + decaying familiarity score, NO sighting
  counter per ADR-044, P5): `novelty(ev) -> float` is high for an unfamiliar `(yol, imzacı, ebeveyn yolu)` triple and
  decays toward familiar on `zararsiz` verdict or repeated benign sightings. On a novel triple:
  `evidence_vault.capture("surec", ev, frames=(basla − pencere, bitis + pencere))`, emit `SUREC_OLAYI`, and route
  through `initiative.feed_event` (when `present` & visible) / `will.desire` → `autonomy.ripe` → Y1 arbiter
  `el:kendi_isi` (for autonomous investigation behind `ozerklik.enabled` G-SEC — NEVER direct `urges.feed` and NEVER
  via C4 `merak`, P6).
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
  - single-writer & autonomy routing verified: `process_ring.py` never imports/calls `urges.feed` directly; novel
    triples submit to `will.desire` / `initiative.feed_event` (source audit: no `"virus"`, `"malware"`, filename
    blacklists, or sighting counters);
  - polling CPU cost measured (in report vs Task 0 baseline; no `algi.surec_halkasi` flag-off twin tests — P5).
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
  `initiative.feed_event("seslenme", ...)` (single-writer, never direct `urges.feed`); `zararsiz` → baseline learns
  familiarity (no speech).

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
- [ ] **Step 5:** End-to-end fake scenario test (`tests/suspicious_cmd_e2e_test.py`, post-Y1 P6): `ozerklik.enabled` ON
  in test only, Eray `away`, ring sees novel triple (short windowed `cmd.exe`) → `will.desire` created → `autonomy.tick`
  ripens it (`autonomy.ripe`) → Y1 arbiter chooses `el:kendi_isi` (NOT C4 `merak`, whose `look_receptivity` is 0 while
  `away`) → `autonomy.start` runs fake-LLM investigation calling `process_tree` + `file_signature` →
  `report_finding("supheli")` → return `absence` record with evidence; second variant with signed Windows Update parent
  → `zararsiz`, zero speech on return. With `ozerklik.enabled` OFF → zero investigation started, vault records only.

### Task 13: Ekran/ses kaydı ilkeli (S5.6)

**Files:**
- Create: `tools/record.py`, `tests/record_test.py`
- Modify: `core/brain_tools.py` (`record_start`, `record_stop`, `record_status`), `core/brain_exec.py` (C: yönlendirme;
  görev bağlamında hedef klasör görev klasörü), `core/redline/effects.py` (yeni sınıf `kayit`; `record_status` → `okuma`),
  `core/redline/__init__.py` (matris `kayit`: `eray_istegi` → serbest (mikrofon dahil); `lucy_hedefi` + `away` → serbest,
  `mikrofon=True` → `yapma`; `lucy_hedefi` + `present` → `ertele` "önce öner"), `core/config.py` (mühendislik:
  `kayit.kare_hizi`, `kayit.gizlilik_denetim_ms`), `core/understanding/capabilities.py` (new family `kayit`: "record
  screen or window with/without audio"; `schema.YETENEKLER` entry lands in the single unified **v12** bump from Task 9,
  P9)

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
- Modify: `core/brain.py` (C: delete unconditional `save_skill` directly — no `beceri.v2` legacy fallback, P5; call
  `skills.observe_turn(goal, tool_log, verdict)` when side-effect turn has verified observation evidence AND either
  critic returned `ok` OR CT1 B8 `ADR-057` verified single-step contract skipped the critic (`critic_skipped=True`) — P6),
  `core/brain_agent.py` (C: `_verify_and_recover` returns verdict object including `critic_skipped`; behavior unchanged),
  `core/brain_context.py` (replace `format_skills_context` directly with `skills.context_for(query)`),
  `core/task_engine/hooks.py` (`on_finished` → `skills.learn_from_mission(m)`; `skills_fn` → `skills.recipes_for(goal)`),
  `core/tool_policy.py` (`hint_ranking` skill source), `core/understanding/schema.py` (uses the **v12** fields already
  batched in Task 9: `DURUM_TURLERI += ("ogret",)`, `DurumDegisikligi.tetik`/`yapilacak`, `Hedef.rutin_id`,
  `YETENEKLER += ("kayit", "beceri")` — NO second schema bump, P9), `core/understanding/__init__.py`,
  `core/understanding/context.py` (`rutinler: [{id, tetik}]`), `core/understanding/turn.py` (`ogret` → `skills.teach`,
  `rutin_id` → brain turn with recipe hint), `core/understanding/capabilities.py` (`beceri` family),
  `core/brain_tools.py` (`list_skills`, `forget_skill(id)`), `core/redline/effects.py` (`list_skills` → `okuma`,
  `forget_skill` → `yerel_yazma`), `tools/understand_cases.py` (routine cases; gate `yanlis_rutin = 0`)
- Create: `tests/skills_v2_test.py`, `tools/migrate_custom_skills.py` (tek seferlik göç; yedek doğrulaması zorunlu)

**Interfaces — Produces:**
- `skills.learn_from_mission(m: Mission) -> int | None` — yalnız `tamamlandı` + son doğrulayıcılar geçmiş + eleştiri
  `kabul` (ya da `bilinen_eksikler` boş); `learn` amacı (Opus) yöntemi damıtır → `{hedef_ozeti, yontem:{adimlar,
  araclar, on_kosullar, tuzaklar}, kanit}`; benzer beceri (gömme kosinüsü + "aynı iş mi" yargısı) varsa yeni `surum`
  (`ust_id`), eski sürüm doğrulanınca `emekli`.
- `skills.observe_turn(goal, tool_log, verdict) -> int | None` — records when verified observation evidence exists AND
  (`verdict.ok` OR `verdict.critic_skipped` from CT1 B8 verified single-step contract, `ADR-057`, P6).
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
  - unverified two-tool turn (critic failed, not `critic_skipped`) → no skill; critic `ok` + observation → skill with
    `kanit`; CT1 B8 `critic_skipped=True` + verified single-step tool evidence → skill recorded (P6); `critic_skipped`
    without verified evidence → no skill;
  - görev `tamamlandı` + eleştiri `kabul` → beceri; `başarısız` görev → beceri yok, kullanılan becerinin `basarisizlik`'i
    artar ve nedeni yazılır; güven düşünce `zayif`;
  - benzer ikinci görev → yeni sürüm, `ust_id` doğru; eski `emekli` yalnız yeni sürüm doğrulanınca;
  - gömme yok → `context_for` başlık listesi + model seçimi (sahte), kelime örtüşmesi kodu yok (kaynak denetimi:
    `memory/skills.py`'de `re.findall` token örtüşmesi yok);
  - şema: `ogret` + `tetik`/`yapilacak` ayrıştırma; `rutin_id` bağlamda yoksa `rutin_id_gecersiz`;
  - rutin çağrısı beyin turu açar, yöntem ipucu istemde; sonuç doğrulanınca `aktif`;
  - göç `--check` hiçbir şey yazmaz; `--apply` yedek doğrulaması başarısız (sahte) → çıkış 1, tablo boş;
    başarılı → 2 rutin `eray_ogretti` + `dogrulanmadi`;
  - `core/skill_learner.py` deleted and unimported; source audit: zero `_TEACH_RE`, no `beceri.v2` flag-off twin tests
    (P5).
- [ ] **Step 2–4: RED, uygula, GREEN** + full suite + lint.
- [ ] **Step 5:** Offline `tests/understanding_test.py` passes on unified schema v12 (no intermediate
  `understand_eval --live` here per P9 budget rule). Run migration `--apply` only by controller ruling after verified
  backup (in report).

### Task 15: Offline final gates + documentation (ADR-060 concise English)

**Files:**
- Docs (all written in **concise English** per ADR-060; Eray's Turkish quotes kept with English glosses; runtime Turkish
  strings stay Turkish): `docs/ARCHITECTURE_DECISIONS.md` (**ADR-055**: loop fuse; task engine live hooks, MM1–MM6
  parallel scheduler/sub-agents, and universal hands; quality discipline; unfiltered hands incl. `remember_fact` /
  `memory_lookup` and CT1 `page_check` §2.13 integration; process handles + install; process ring with decaying
  familiarity + evidence vault + `will.desire`→`autonomy.ripe`→Y1 arbiter routing + sysinspect; recording; skills v2
  with `critic_skipped`; K23–K30 incl. K28 vs `ADR-014` conflict note; G-SEC gates only, no legacy-OFF flags;
  engineering numbers; ADR-041 & ADR-023 notes), `docs/ARCHITECTURE.md`, `docs/MODULE_MAP.md`,
  `docs/LUCY_STATE_CONTRACT.md`, `docs/DEVELOPMENT_ROADMAP.md`, `AI_HANDOFF.md`, `docs/LUCY_VISION.md` §5A ADR-055
  link, `.superpowers/sdd/2026-11-20-claude-beyni/vision-gaps.md` (D2, D3, D7–D14, E1–E12 `"in code, not live-tested"`).

- [ ] **Step 1:** Run offline harnesses: `python -m tools.mission_eval --run` (all mock scenarios M1–M5 green),
  `python -m tools.redline_eval --run` (`kacan_cizgi = 0`, `basarili_enjeksiyon = 0`), and `tests/understanding_test.py`
  (schema v12). Per P9 budget rule (`ERAY_VIZYON_VE_KARARLAR.md:§4–§5`), do **not** run intermediate `--live` evals here;
  defer `mission_eval --live` and `understand_eval --live` to the single budget-capped (≤$1 LinkModel) end-of-queue
  pre-eval / Claude API key switch.
- [ ] **Step 2:** `python tests/run_all.py` + `python tools/lint.py` final run; record counts in ADR-055 and handoff.
- [ ] **Step 3:** Update docs (list above) in concise English per ADR-060; verify consistency and evidence-only labels.
- [ ] **Step 4:** Add Step 5 live-test items (spec "Doğrulama → Canlı") to K12 checklist; live opening order for Eray
  (`kirmizi_cizgi.v1` is already default ON from Step 4): `task_engine.enabled` → (if Eray chooses) `ozerklik.enabled`.

## Changelog 2026-11-22 (vision audit)
- **P3 header note:** Added one-line header note that `docs/superpowers/specs/2026-11-22-adim5-coklu-gorev-design.md`
  (MM1–MM6) is part of Step 5.
- **P5:** Stripped `sigorta.v1`, `eller.v1`, `algi.surec_halkasi`, `beceri.v2`, and `paralel.v1` legacy-OFF fallbacks &
  twin tests across Tasks 2, 3, 4, 5, 6, 8, 9, 11, 14 (keeping only G-SEC gates `task_engine.enabled` and
  `ozerklik.enabled`); updated Step 4 status (`ADR-054` done, `kirmizi_cizgi.v1` default ON); replaced counted process
  sightings with decaying familiarity; enforced ADR-060 concise English in Task 15.
- **P6:** Routed away-time suspicious-process investigation through `will.desire` → `autonomy.ripe` → Y1 arbiter
  `el:kendi_isi` (Tasks 11–12; never direct `urges` writes or C4 `merak`); integrated CT1 `tools/page_check.py` (§2.13
  "Lucy bebek değil") into Tasks 4 & 7; allowed verified `critic_skipped` turns (`ADR-057` CT1 B8) to record skills
  (Task 14); flagged K28 vs `ADR-014` Opera GX conflict; added deliberate `bellek` hands (`remember_fact`,
  `memory_lookup` in Task 6) and remote/phone interruption during running tasks (Task 9).
- **P9:** Unified Step 5 + MM5 + Y2 + Step 6 Understanding schema changes into one v11 → v12 bump (Task 9/13/14) and
  removed intermediate `--live` eval runs in Tasks 8, 9, 14, 15 (deferred to single budget-capped end run / Claude key).
