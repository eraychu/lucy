# Adım 2 — Claude beyni (kısa tasarım)

> Tarih: 2026-11-20. Çatı: ADR-046, vizyon §19/§19A, Ek D §6–§7. Planlı ADR: ADR-047.

## Amaç ve neden
- Lucy'nin beyni DeepSeek'ten Claude'a geçmeye hazır olur:
  - Sonnet 5.5: sohbet, anlama, canlı ses, ekrana bakma, özet.
  - Opus 5.5: plan, görev, öz-eleştiri, öğrenme, kurtarma.
  - DeepSeek ve ötekiler yalnız yedektir.
- **Eray'ın kararı:** Geçişi kendisi yapacak; API anahtarını yaklaşık 1 hafta sonra alacak. O güne kadar Lucy
  bugünkü gibi çalışır. Kod hazır, testli ve tek ayarla açılabilir olmalı.

## Hedefler / hedef olmayanlar
- **Hedef:**
  - resmî `anthropic` SDK'sıyla bağdaştırıcı,
  - rol tabanlı model seçimi,
  - geçiş anahtarı `llm.brain`,
  - DeepSeek zorlamalarının kalkması,
  - görme yolunun bağlanması,
  - anahtarsız testler,
  - anahtar gelince ölçüm aracı.
- **Hedef değil:**
  - canlı Claude çağrısı (anahtar yok),
  - beynin istem yapısını yeniden yazmak (önek sırası A1/A6 işi),
  - irade, onay ve görev motoru (3–6. adımlar).
- **Karşı hedef:**
  - anahtar `.env`'e girince Lucy'nin kendiliğinden geçmesi,
  - Lucy'nin bugünkü DeepSeek davranışının bozulması,
  - kaliteyi düşüren ayarlar (kota, kısıtlı düşünme; §19A).

## Yaklaşımlar
- **A (seçildi):** OpenAI biçimini Claude Messages API'sine çeviren bir bağdaştırıcı, ağ geçidine (`core/llm_gateway.py`) bir
  sağlayıcı olarak takılır. Çağıranlar OpenAI biçiminde kalır.
- **B:** Bütün çağıranlar tarafsız bir iç biçime taşınır. Kilitli `brain.py`'de büyük yeniden yazım gerektirir; şimdi
  gerekmiyor.
- **C:** Anthropic'in OpenAI uyumlu kapısı. Önbellek ve düşünme denetimi kaybolur; kılavuz da reddediyor.

## Kararlar
- **Paket:** `anthropic==2.11.0` (Eray "her şey serbest" dedi, 2026-11-20). Bağımlılıkları: `httpx2`, `jiter`,
  `docstring-parser`, `opentelemetry-api`.
- **Geçiş anahtarı:** `llm.brain` ayarı.
  - `"deepseek"` (varsayılan): `anthropic` zincirlerden çıkarılır. Tek istisna: çağıran açıkça bir `claude-*` modeli
    isterse (ölçüm aracı).
  - `"claude"`: rol zincirinin başında Claude olur.
- **Rol profilleri** (`config/agents.json` → `anthropic_profiles`):

  | Amaç | Model | `thinking` | `effort` |
  |---|---|---|---|
  | `understand`, `live`, `router`, `observer` | `claude-sonnet-5-5` | `between_tools` | `low` |
  | `chat`, `summarize`, `vision` | `claude-sonnet-5-5` | `between_tools` | `medium` |
  | `planner`, `mission_planner`, `mission_worker`, `critic`, `learn`, `recovery` | `claude-opus-5-5` | `adaptive` | `high` |

  - Opus 5.5'te düşünme kapatılamaz; `between_tools` ve `disabled` gönderilmez.
  - Sonnet'te düşünme kapalı olmasının nedeni gecikme, maliyet değil (§19).
- **Güvenlik reddine yedek:** beta `server-side-fallback-2026-07-01` + `fallbacks: "default"`. Kılavuzun varsayılanıdır;
  Eray'a bildirildi.
- **Düşünme blokları:**
  - Araç döngüsünde değiştirilmeden geri gönderilir. Bağdaştırıcı ham asistan içeriğini `tool_call` kimliğiyle saklar.
  - Turlar arası istem değişirse `adaptive` profilde `block_binding.prefix_mismatch_behavior: "drop_block"` + beta
    `thinking-binding-controls-2026-08-01` kullanılır. 400 almaz; uyumsuz blok düşer.
- **İstem önbelleği:** üç kesme noktası:
  - son araç tanımı,
  - ilk sistem bloğu,
  - üst düzey otomatik önbellek.

  İsabet oranı anahtar gelince `usage.cache_read_input_tokens` ile ölçülür.
- **Gönderilmeyenler:** `temperature`, `top_p`, `presence/frequency_penalty`, `stream_options`, DeepSeek'e özgü
  `extra_body`. Zorunlu `tool_choice` (`required` ya da belirli araç) `auto` olur, çünkü bu modellerde 400 verir.
- **JSON:**
  - `response_format: json_object`: sisteme tek cümlelik bir talimat eklenir ve çıktıdaki çit (```) temizlenir.
  - `json_schema`: `output_config.format` kullanılır.
- **Ret:** `stop_reason == "refusal"` → `finish_reason "content_filter"`, boş içerik. Ağ geçidi bunu hata saymaz; çağıran
  boş cevabı mevcut yoluyla ele alır.

## Doğrulama
- Gerçek SDK sahte HTTP taşıyıcıyla çalıştırılır; anahtar ve ücret gerekmez:
  - istek gövdesi,
  - cevap çevirisi,
  - akış,
  - araç döngüsü,
  - düşünme bloğunun geri gönderilmesi.
- Ağ geçidi: `llm.brain` iki konumda zincir testi; anahtar yokken Claude atlanır.
- `brain.py` kilitli C grubunda olduğu için tam test + lint.
- **Canlı ölçüm (anahtar gelince):** `python -m tools.understand_eval --live --model claude-sonnet-5-5`, ardından
  `llm.brain: "claude"`.
