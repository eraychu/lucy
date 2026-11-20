# Claude Beyni — Uygulama Planı (Adım 2/6)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lucy'nin model ağ geçidine resmî `anthropic` SDK'sıyla Claude sağlayıcısını eklemek. Sonnet 5.5 ve Opus
5.5'i role göre seçilir yapmak. DeepSeek zorlamalarını kaldırmak. Bütün bunlar `llm.brain` ayarı `"claude"` olana kadar
bugünkü davranışı değiştirmemeli.

**Architecture:**
- OpenAI biçimindeki istek ve cevabı Claude Messages API'sine çeviren bir bağdaştırıcı yazılır:
  `core/llm/providers/anthropic_provider.py`.
- Ağ geçidi (`core/llm_gateway.py`) onu bir slot istemcisi olarak kullanır.
- Zincirleri `core/model_policy.py` ve `config/agents.json` verir.
- Geçişi `core/config.py` içindeki `llm.brain` yönetir.

**Tech Stack:**
- Python 3.12 (sistem, `.venv` yok),
- `anthropic==2.11.0` (Messages API; `client.beta.messages.create/stream` + `betas`),
- `httpx2.MockTransport` (testlerde).

**Spec:** `docs/superpowers/specs/2026-11-20-claude-beyni-design.md`

## Global Constraints
- **Bugünkü davranış korunur:** `llm.brain` varsayılanı `"deepseek"`. Bu konumda Lucy'nin çağrıları bugünküyle aynı
  sağlayıcı ve model sırasıyla gider. Tek istisna: açıkça `claude-*` model isteyen çağrı.
- **Model kimlikleri tam olarak:** `claude-sonnet-5-5`, `claude-opus-5-5`. Tarih soneki yok.
- **Opus 5.5:** `thinking` her zaman `{"type":"adaptive", ...}` olur; `between_tools` ya da `disabled` ASLA gönderilmez.
  `output_config.effort` açıkça verilir.
- **Sonnet 5.5:** düşük gecikme profili `{"type":"between_tools"}` (başka alan yok); `effort` en çok `high` olur.
- **Gönderilmez:** `temperature`, `top_p`, `top_k`, `presence_penalty`, `frequency_penalty`, `stream_options`, `n`,
  `seed`, `logprobs`, DeepSeek `extra_body` alanları (`thinking`, `reasoning_effort`).
- **`tool_choice`:** `"required"` ya da `{"type":"function",...}` → `{"type":"auto"}`; `"none"` → `{"type":"none"}`.
- **Betalar:** `["server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01"]`, `fallbacks="default"`.
  `adaptive` profilde `thinking.block_binding = {"prefix_mismatch_behavior": "drop_block"}`.
- **İstem önbelleği:** son araç tanımına + ilk sistem bloğuna `cache_control: {"type":"ephemeral"}`, ayrıca üst düzey
  `cache_control={"type":"ephemeral"}`.
- **Kurallar:**
  - Gizli bilgi koda ya da teste girmez. Testlerde anahtar `"test-key"` gibi sahte bir değerdir.
  - Ağ erişimi yok: testler gerçek API'yi ASLA çağırmaz.
- **Kilitli çekirdek C (`core/brain*.py`):** 1600 satır altında kalır; görev sonunda `python tests/run_all.py` yeşil.
- **Çalışma biçimi:**
  - Commit yok (Eray isteyince).
  - Ters bölülü yamalar bash heredoc ile yazılmaz (Write/Edit kullanılır).
  - `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `backups` listelenmez.
- **Yeni test dosyaları:** `tests/run_all.py`'nin keşif yöntemine uyar (dosyayı okuyup aynı kalıbı izle).

## Review Focus
1. **Akış parça biçimi:** `core/brain.py:_stream_completion` ve `core/llm_gateway._stream_iter`
   `chunk.choices[0].delta.content` ve `chunk.usage` okur. Son usage parçasında `choices == []` olmalı; araç çağrısı
   parçaları OpenAI `delta.tool_calls[i].index/id/function.name/arguments` biçiminde gelmeli.
2. **Zaman aşımı nesnesi:** ağ geçidi `_stream_timeout()` ile bir OpenAI/httpx zaman aşımı nesnesi geçirebilir.
   Bağdaştırıcı float ya da nesne almalı ve `anthropic`'e float (ya da `httpx2.Timeout`) vermeli; çökmemeli.
3. **Mesaj sırası:**
   - Ardışık `tool` mesajları tek `user` mesajında birden çok `tool_result` olur.
   - İlk sistem dışı mesaj `assistant` ise önüne kısa bir `user` mesajı eklenir.
   - Boş metin bloğu gönderilmez.
4. **Ret ve boş cevap:** `stop_reason "refusal"` ya da yalnız `thinking` bloğu varsa `message.content == ""` olur ve
   ağ geçidi bunu başarılı sayar.
5. **Hata yolu:** `anthropic.RateLimitError` / `APIStatusError` ağ geçidinin `_retry_after` / `_penalize` yolunda
   çökmeden ele alınır (`exc.response.headers` var).

---

### Task 1: Anthropic bağdaştırıcısı

**Files:**
- Create: `core/llm/__init__.py` (boş), `core/llm/providers/__init__.py` (boş)
- Create: `core/llm/providers/anthropic_provider.py`
- Test: `tests/anthropic_provider_test.py` (+ `tests/run_all.py` kaydı)

**Interfaces — Produces:**
- `class AnthropicChatAdapter(api_key: str, base_url: str | None = None, client: anthropic.Anthropic | None = None)`
  - `.chat.completions.create(**kw)` OpenAI `chat.completions.create` biçimidir. Alanlar: `model`, `messages`, `tools`,
    `tool_choice`, `max_tokens`, `stream`, `timeout`, `response_format` ve gönderilmeyenler listesi.
  - Özel anahtar `_lucy_purpose: str` alır ve profili seçer. İstekten çıkarılır.
  - Akışsız dönüş: `.choices[0].message.content: str`, `.choices[0].message.tool_calls: list | None` (her biri
    `.id`, `.type == "function"`, `.function.name`, `.function.arguments` JSON dizesi), `.choices[0].finish_reason`
    (`"stop"|"tool_calls"|"length"|"content_filter"`), `.model`, `.usage`.
  - `.usage` alanları: `prompt_tokens` = input + cache_read + cache_creation; `completion_tokens`;
    `prompt_cache_hit_tokens` = cache_read; `total_tokens`.
  - `stream=True` dönüşü chunk yineleyicisidir: `.choices[0].delta.content`, `.choices[0].delta.tool_calls`,
    `.choices[0].finish_reason`. Son parça `choices=[]` ve `.usage` taşır.
- `profile_for(purpose: str, model: str) -> dict`: `{"thinking": {...}, "effort": str}`. Kaynak:
  `core.model_policy.anthropic_profile(purpose)` (Task 2 yazar). Task 1'de bu çağrı `try/except ImportError` ile
  yerleşik varsayılan tabloya düşer. Tablo spec'teki tablonun aynısıdır.
- `remember_assistant_blocks(tool_call_ids, blocks)` / modül içi LRU (en çok 256 giriş): araç çağrısı kimliği → ham
  asistan içerik blokları (`to_dict()` ile). Sonraki istekte aynı kimlikli asistan mesajı ham bloklarla yeniden kurulur.
  Düşünme blokları değişmeden gider.

- [ ] **Step 1: Failing tests yaz.** Her test gerçek `anthropic.Anthropic(api_key="test-key", max_retries=0,
  http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))` kullanır. Handler istek gövdesini
  (JSON) yakalar ve hazır cevap döner. Testler:
  - `istek_cevirisi`: sistem + kullanıcı + araç tanımı → gövdede `system` blokları; ilk blokta `cache_control`; son
    araçta `cache_control`; `tools[0].input_schema == parameters`. `temperature` yok, `tool_choice` `required` →
    `{"type":"auto"}`, `fallbacks == "default"`, `anthropic-beta` başlığı iki betayı içerir, `model` doğru.
  - `profil_sonnet`: `_lucy_purpose="understand"`, model `claude-sonnet-5-5` → `thinking == {"type":"between_tools"}`,
    `output_config.effort == "low"`.
  - `profil_opus`: `_lucy_purpose="planner"`, model `claude-opus-5-5` → `thinking.type == "adaptive"`,
    `block_binding.prefix_mismatch_behavior == "drop_block"`, effort `"high"`. Opus'a `between_tools` gitmez
    (Sonnet profili isteyen amaç + Opus modeli de adaptive olur).
  - `cevap_metin`: text bloğu → `message.content`, `finish_reason "stop"`. Usage eşlemesi:
    `prompt_tokens = input + cache_read + cache_creation`, `prompt_cache_hit_tokens = cache_read`.
  - `cevap_arac`: `tool_use` → `tool_calls[0].function.arguments` JSON dizesi; `finish_reason "tool_calls"`.
  - `arac_dongusu_dusunme_korunur`: 1. çağrı thinking + tool_use döner. 2. çağrıda OpenAI biçimli asistan mesajı
    (`tool_calls` aynı id) + `tool` mesajı gönderilir. Gövdedeki asistan içeriğinde thinking bloğu ilk sırada ve imzası
    aynıdır; `tool_result` doğru `tool_use_id` ile `user` mesajındadır.
  - `ardisik_tool_mesajlari`: iki `tool` mesajı → tek `user` mesajında iki `tool_result`.
  - `gorsel`: `image_url` data URI → `{"type":"image","source":{"type":"base64","media_type":"image/png",...}}`.
  - `json_object`: `response_format={"type":"json_object"}` → sistemde JSON talimatı. Cevaptaki ```json çiti temizlenir.
  - `ret`: `stop_reason "refusal"` → `content == ""`, `finish_reason "content_filter"`.
  - `akis_metin_ve_arac`: SSE olayları (`message_start`, `content_block_start/delta/stop` text ve tool_use
    `input_json_delta`, `message_delta`, `message_stop`) → chunk'lardan birleştirilen metin ve `tool_calls`
    (index 0, id, name, arguments) doğru. Son chunk `choices == []` ve `usage` taşır.
  - `zaman_asimi_nesnesi`: `timeout=httpx.Timeout(10.0)` (openai'nin httpx'i) verilince çökmez.
- [ ] **Step 2: Çalıştır, kırmızı gör.** `python tests/anthropic_provider_test.py` → ImportError ya da FAIL.
- [ ] **Step 3: Uygula.** `client.beta.messages.create(...)` / `client.beta.messages.stream(...)` kullan. Tip adları
  `anthropic.types.beta` altındadır; tahmin etme, `python -c "import anthropic.types.beta as b; print(dir(b))"` ile bak.
  `max_tokens` yoksa varsayılan 16000 (akışta 64000). Yalnız `thinking` bloğu ya da boş metin → `""`.
- [ ] **Step 4: Yeşil.** `python tests/anthropic_provider_test.py` → hepsi PASS.

### Task 2: Ağ geçidi, model politikası, geçiş anahtarı

**Files:**
- Modify: `core/llm_gateway.py` (`_SPECS`/`_Slot`/`_build`, `_prepare`, `build_chain`, `PURPOSE_TIMEOUT` +`vision`)
- Modify: `core/model_policy.py`:
  - `DEFAULT_MODEL["anthropic"] = "claude-sonnet-5-5"`,
  - `_DEFAULTS` zincirleri (spec tablosundaki modeller, başa `("anthropic", model)`),
  - `"vision"` amacı,
  - fiyatlar: `claude-sonnet-5-5` (2.0, 10.0, 0.10), `claude-opus-5-5` (4.0, 20.0, 0.20),
  - yeni `anthropic_profile(purpose) -> dict`.
- Modify: `config/agents.json`:
  - `purposes` zincirlerinin başına aynı Claude girişleri,
  - `"vision"` amacı,
  - `anthropic_profiles` tablosu,
  - `pricing`.
- Modify: `core/config.py`: `"llm.brain": Setting(str, "deepseek", "...", env="JARVIS_LLM_BRAIN")`. Açıklamada
  geçerli değerler `deepseek` | `claude` yazılır.
- Test: `tests/claude_gateway_test.py` (+ `run_all` kaydı)

**Interfaces:**
- Consumes: `AnthropicChatAdapter` (Task 1).
- Produces:
  - `llm_gateway.brain() -> str` (`"deepseek"` | `"claude"`; bilinmeyen değer → `"deepseek"` + log uyarısı),
  - `model_policy.anthropic_profile(purpose: str) -> dict`.
- Slot: `provider == "anthropic"` ise `_Slot.client = AnthropicChatAdapter(api_key, base_url)`. Anahtar
  `ANTHROPIC_API_KEY` env'den, taban `ANTHROPIC_BASE_URL` ya da `None`.
- `_prepare("anthropic", purpose, kw)` → `kw["_lucy_purpose"] = purpose`. DeepSeek `extra_body` buraya hiç eklenmez.
- `build_chain(purpose, model)`: `brain() != "claude"` ise `provider == "anthropic"` çiftlerini çıkar. Tek istisna:
  `model` açıkça `claude-*` ise o çift başta kalır.

- [ ] **Step 1: Failing tests.** (env'i `monkeypatch`le; `ANTHROPIC_API_KEY="test-key"`, `DEEPSEEK_API_KEY="x"`)
  - `brain_varsayilan_deepseek`: `build_chain("chat")[0][0] == "deepseek"`; listede `anthropic` yok.
  - `brain_claude`: `llm.brain="claude"` → `build_chain("chat")[0] == ("anthropic","claude-sonnet-5-5")`,
    `build_chain("planner")[0] == ("anthropic","claude-opus-5-5")`.
  - `anahtar_yoksa_atlanir`: brain claude + anahtar yok → ilk çift `anthropic` değil.
  - `acik_model_istisnasi`: brain deepseek + `build_chain("understand", "claude-sonnet-5-5")[0][0] == "anthropic"`.
  - `slot_adaptor`: `slots_for("anthropic")[0].client` bir `AnthropicChatAdapter`.
  - `create_uctan_uca`: `MockTransport`'lu adaptörü slota enjekte et; `llm_gateway.create("understand",
    messages=[...], max_tokens=50, temperature=0)` → doğru içerik; gövdede `temperature` yok; `metrics`'e yazıldı.
  - `hata_yolu`: Mock 429 + `retry-after: 3` → ağ geçidi çökmeden sıradaki sağlayıcıya geçer, slot soğumaya girer.
  - `profil_tablosu`: `anthropic_profile("understand")["thinking"] == {"type":"between_tools"}`,
    `anthropic_profile("critic")["effort"] == "high"`.
- [ ] **Step 2: Kırmızı.**
- [ ] **Step 3: Uygula.**
- [ ] **Step 4: Yeşil + regresyon.** `python tests/claude_gateway_test.py`, ardından ağ geçidine dokunan mevcut testler
  (`grep -l llm_gateway tests/*.py` ile bul, hepsini koş).

### Task 3: Çağıranlar, görme, ölçüm aracı, bağımlılıklar

**Files:**
- Modify (kilitli C): `core/brain.py`.
  - `model=DEEPSEEK_MODEL` beş yerde kaldırılır; model rol zincirinden gelir.
  - `__init__`'teki `if not DEEPSEEK_API_KEY: raise` → herhangi bir LLM anahtarı yoksa raise
    (`llm_gateway.has_keys` ile `deepseek`/`anthropic`/`openrouter`/`gemini`/`groq`).
  - Kullanılmayan importlar temizlenir.
- Modify: `core/live_voice.py`, `core/skill_learner.py`, `core/task_planner.py`, `core/tool_synthesizer.py`.
  - Sabit `"deepseek-chat"` model argümanı kaldırılır.
  - `_ds = make_client(...) if DEEPSEEK_API_KEY else None` → anahtar koşulu herhangi bir sağlayıcıya genişler.
- Modify: `core/self_awareness.py`: "Chat: {DEEPSEEK_MODEL}" yerine aktif beyin + `chain_for("chat")[0]` modeli.
- Modify: `tools/vision.py`: `llm_gateway.brain() == "claude"` ve anahtar varsa ilk deneme
  `llm_gateway.create("vision", messages=[{"role":"user","content":[text, image_url]}], max_tokens=...)` olur.
  Hata olursa bugünkü yol (OpenRouter/Gemini/Groq) aynen sürer. `brain()=="deepseek"` iken davranış değişmez.
- Modify: `tools/understand_eval.py`: `--model <ad>` seçeneği → `understand()` çağrısına iletilecek yol. Gerekirse
  `core/understanding/__init__.py` `understand(..., model=None)` parametresi alır ve `llm_gateway.create`'e `model=`
  geçirir.
- Modify: `requirements.txt` (`anthropic>=2.11,<3`), `requirements.lock`. Lock'a `pip show` ile alınan kesin sürümler
  eklenir: `anthropic==2.11.0` + yeni bağımlılıklar (`httpx2`, `jiter`, `docstring-parser`, `opentelemetry-api` ve
  onların yeni gelenleri). Lock'ta zaten varsa dokunulmaz.
- Test: `tests/claude_callers_test.py` (+ `run_all` kaydı)

**Interfaces — Consumes:** `llm_gateway.brain()`, `llm_gateway.has_keys`, `model_policy.chain_for`.

- [ ] **Step 1: Failing tests.**
  - Kaynak denetimi: `core/brain.py`, `core/live_voice.py`, `core/skill_learner.py`, `core/task_planner.py`,
    `core/tool_synthesizer.py` içinde `"deepseek-chat"` ve `model=DEEPSEEK_MODEL` geçmez.
  - `vision_deepseek_degismez`: brain deepseek → `llm_gateway.create` çağrılmaz (patch ile say).
  - `vision_claude_ilk`: brain claude + anahtar → `create("vision", ...)` çağrılır ve sonucu döner. Hata verirse eski
    yola düşer.
  - `eval_model_secenegi`: `understand_eval` argüman ayrıştırıcısı `--model claude-sonnet-5-5`'i kabul eder ve
    `understand(..., model=...)`'a iletir (ağ yok, patch).
  - `brain_anahtar_kontrolu`: yalnız `ANTHROPIC_API_KEY` varken `Jarvis()` kurulumu "DeepSeek anahtarı yok" diye
    düşmez. Bunu kurucu ağır olduğu için fonksiyonu ayırarak test et.
- [ ] **Step 2: Kırmızı. Step 3: Uygula. Step 4: Yeşil** + `python tests/run_all.py` tam koşu (kilitli C) +
  `python tools/lint.py`.

### Task 4: Belgeler

**Files:**
- `docs/ARCHITECTURE_DECISIONS.md`: ADR-047 "Claude beyni hazır, geçiş `llm.brain` ile". Bölümler: karar, roller,
  profiller, önbellek, ret yedeği, düşünme blokları, ölçüm ve geçiş adımları.
- `docs/ARCHITECTURE.md`: envanter satırı "Claude sağlayıcısı (hazır, kapalı)" + LLM Gateway satırı.
- `docs/MODULE_MAP.md`: `core/llm/providers/anthropic_provider.py`, `llm.brain` satırı.
- `docs/DEVELOPMENT_ROADMAP.md`: 2. adım "kodda ✅, anahtar bekliyor".
- `AI_HANDOFF.md`: oturum kaydı + Eray'ın anahtar gelince yapacakları:
  1. `.env`'e `ANTHROPIC_API_KEY=...` yaz (git'e girmez).
  2. `python -m tools.understand_eval --live --model claude-sonnet-5-5`.
  3. Sonuç iyiyse `JARVIS_LLM_BRAIN=claude` ya da ayarda `llm.brain`.
  4. Geri dönüş: `deepseek`.
- [ ] Doğrulama: `grep -n "ADR-047" docs/*.md AI_HANDOFF.md`, her dosyada en az 1. Yalnız `.md` → test yok.
