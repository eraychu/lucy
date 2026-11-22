"""Görev türüne göre model zinciri (sağlayıcı, model) ve ajan ayarları.

Öncelik: config/agents.json -> yoksa koddaki varsayılanlar.
Zincirdeki sıra aynı zamanda fallback sırasıdır: ilk sağlayıcı hata verirse sonrakine geçilir.
"""
import json
import os
from pathlib import Path

from config.settings import DEEPSEEK_MODEL, GEMINI_MODEL, OPENROUTER_VISION_MODEL

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "agents.json"

# Not: bu adlar API'de gerçekten var olan modeller (15.11.2026'da /models ile doğrulandı).
# Groq'ta llama-3.3-70b yok; Gemini'de gemini-3.8-flash 503/zaman aşımı veriyor.
GROQ_CHAT_MODEL = os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
# 15.11.2026: OpenRouter canlı /models listesinde qwen3-235b YOK (eski varsayılan geçersizdi).
# Doğrulanmış, araç çağrısı destekli ve ucuz model (0.02 / 0.108 $ per 1M).
OPENROUTER_CHAT_MODEL = os.getenv("OPENROUTER_CHAT_MODEL", "deepseek/deepseek-v4.1-flash-1017")
# Denetçi/gözlemci için: worker'dan FARKLI aile, ucuz, JSON çıktısına uygun (0.02 / 0.04 $ per 1M).
OPENROUTER_REVIEW_MODEL = os.getenv("OPENROUTER_REVIEW_MODEL", "meta-llama/llama-3.1-8b-instruct")

# Sağlayıcı başına varsayılan model (zincirde model null bırakılırsa bunlar kullanılır).
DEFAULT_MODEL = {
    "deepseek": DEEPSEEK_MODEL,
    "gemini": GEMINI_CHAT_MODEL,
    "groq": GROQ_CHAT_MODEL,
    "openrouter": OPENROUTER_CHAT_MODEL,
    "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
    "vision": OPENROUTER_VISION_MODEL,
}

# Claude beyni (Adım 2, ADR-046/047): rol tabanlı model. Sonnet 5.5 = sohbet/anlama/canlı/görme/özet;
# Opus 5.5 = plan/görev/öz-eleştiri/öğrenme/kurtarma. Zincirlerin başında durur ama `llm.brain = "deepseek"`
# (varsayılan) iken ağ geçidi `build_chain` anthropic çiftlerini çıkarır: bugünkü sıra aynen kalır.
CLAUDE_SONNET = "claude-sonnet-5-5"
CLAUDE_OPUS = "claude-opus-5-5"
# Haiku 5.5: cheap bulk page extracts only (step 5 T7a, plan v2.2); never chat/understanding/approval.
CLAUDE_HAIKU = "claude-haiku-5-5"
_SONNET = ("anthropic", CLAUDE_SONNET)
_OPUS = ("anthropic", CLAUDE_OPUS)
_HAIKU = ("anthropic", CLAUDE_HAIKU)

# Görev türü -> [(sağlayıcı, model|None), ...]
_DEFAULTS = {
    # Ana sohbet/araç döngüsü: DeepSeek birincil (mevcut davranış), diğerleri yedek.
    # OpenRouter ikinci: DeepSeek çökerse farklı altyapı devralır (gerçek yedeklilik).
    "chat": [_SONNET, ("deepseek", None), ("openrouter", None), ("gemini", None), ("groq", None)],
    # Niyet sınıflandırma zaten hızlı sağlayıcılarla çalışıyor.
    "router": [_SONNET, ("groq", None), ("gemini", None)],
    # Denetçi, işçiden farklı aile: Gemini -> OpenRouter (Llama) -> Groq -> DeepSeek.
    "critic": [_OPUS, ("gemini", None), ("openrouter", OPENROUTER_REVIEW_MODEL), ("groq", None), ("deepseek", None)],
    # Gözlemci yalnızca anomali şüphesinde çağrılır: en ucuz/hızlı sağlayıcı.
    "observer": [_SONNET, ("groq", None), ("gemini", None)],
    "planner": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "summarize": [_SONNET, ("deepseek", None), ("openrouter", None)],
    "learn": [_OPUS, ("deepseek", None), ("openrouter", None)],
    # Yansıma (Y1, ADR-058 §8): learn zincirinin kopyası; ayrı amaç = kendi kaçak döngü sigortası.
    "yasam_yansima": [_OPUS, ("deepseek", None), ("openrouter", None)],
    # C6 T3 (tanima): boundary evaluation of the acquaintance book; a copy of the learn chain with its own fuse,
    # timeout and usage line (a shared `learn` purpose would trip brain learning and hide C6 cost).
    "tanima": [_OPUS, ("deepseek", None), ("openrouter", None)],
    # Y2 T4 (own space): Lucy's diary entry, one call in her own voice (Sonnet; own purpose = own runaway fuse).
    "gunluk": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # Canlı kısa tepkiler: en hızlı model (OpenRouter son yedek, gecikme eklemesin).
    "live": [_SONNET, ("deepseek", "deepseek-chat"), ("groq", None), ("openrouter", OPENROUTER_REVIEW_MODEL)],
    # Anlama (ADR-043): Eray'ın sözü + bağlam → yapısal anlam. Onayın kanıtı buradan çıktığı için zayıf/küçük modele
    # DÜŞMEZ; model A1b ölçümüyle seçilir (Claude dahil) — burada yalnız varsayılan zincir.
    "understand": [_SONNET, ("deepseek", None), ("openrouter", None), ("groq", None)],
    "recovery": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    # Ekrana bakma (görme): yalnız Claude denemesi. Yedek (görebilen OpenRouter modeli, hızlı/ağır seçimiyle)
    # tools/vision.py `_send_vision_request` bugünkü yolunda; geçit içinde ağır modele düşüp onu atlamasın.
    "vision": [_SONNET],
    # Step 5 T7a: multi-source research. `research` = query planning + synthesis + "enough?" verdict (Opus);
    # `research_extract` = question-focused extract of one page (Haiku; own purpose = own runaway fuse).
    "research": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "research_extract": [_HAIKU, ("deepseek", None), ("openrouter", None)],
    # Step 5 T4b: `mission_critic` = self-critique of a mission (progress judge "sürdür/vazgeç", T10 quality critic;
    # Opus per ADR-046); `mission_recover` = ONE batched Q2 judgement over all unfinished missions after a restart
    # (MM2; Sonnet-class, plan v3 P3).
    "mission_critic": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "mission_recover": [_SONNET, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    # Step 6 S3: an extension's `llm` request through the CORE broker. ONE purpose for all extensions (one shared
    # runaway fuse; the id is a metrics unit tag), cheapest tier with the extract profile (Haiku, low effort).
    "ext": [_HAIKU, ("deepseek", None), ("openrouter", None)],
}

# Rol profilleri (spec tablosu; config/agents.json → anthropic_profiles önceliklidir). Opus 5.5'te düşünme
# kapatılamaz: her zaman `adaptive`. Sonnet'te `between_tools` gecikme içindir, maliyet için değil (§19).
_LOW_LATENCY = {"model": CLAUDE_SONNET, "thinking": {"type": "between_tools"}, "effort": "low"}
_CONVERSE = {"model": CLAUDE_SONNET, "thinking": {"type": "between_tools"}, "effort": "medium"}
_DEEP = {"model": CLAUDE_OPUS, "thinking": {"type": "adaptive"}, "effort": "high"}
# Haiku 5.5 takes adaptive thinking only (no `between_tools`); low effort for short extracts.
_EXTRACT = {"model": CLAUDE_HAIKU, "thinking": {"type": "adaptive"}, "effort": "low"}
# Q2 recovery judgement (one batched JSON verdict, no tools): Sonnet with adaptive thinking, medium effort.
_RECOVER = {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "medium"}
_ANTHROPIC_PROFILES: dict[str, dict] = {
    **{p: _LOW_LATENCY for p in ("understand", "live", "router", "observer")},
    **{p: _CONVERSE for p in ("chat", "summarize", "vision", "gunluk")},
    **{p: _DEEP for p in ("planner", "mission_planner", "mission_worker", "critic", "learn", "yasam_yansima",
                              "tanima", "recovery", "research", "mission_critic")},
    "research_extract": _EXTRACT,
    "ext": _EXTRACT,
    "mission_recover": _RECOVER,
}

_cache = {"path": None, "data": None}


def _load_config() -> dict:
    try:
        st = CONFIG_PATH.stat()
        sig = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if _cache["path"] == str(CONFIG_PATH) and _cache["data"] is not None:
        if _cache.get("sig") == sig:
            return _cache["data"]
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _cache.update(path=str(CONFIG_PATH), data=data, sig=sig)
    return data


def _resolve(provider: str, model):
    return model or DEFAULT_MODEL.get(provider) or DEFAULT_MODEL["deepseek"]


def chain_for(purpose: str) -> list[tuple[str, str]]:
    """Bir görev türü için denenecek (sağlayıcı, model) sırası."""
    cfg = _load_config()
    raw = (cfg.get("purposes") or {}).get(purpose)
    if not isinstance(raw, list) or not raw:
        raw = _DEFAULTS.get(purpose) or _DEFAULTS["chat"]
    chain = []
    for item in raw:
        if isinstance(item, str):
            provider, model = item, None
        elif isinstance(item, (list, tuple)) and item:
            provider = str(item[0])
            model = item[1] if len(item) > 1 else None
        else:
            continue
        pair = (provider, _resolve(provider, model))
        if pair not in chain:
            chain.append(pair)
    return chain


def infer_provider(model: str | None) -> str | None:
    """Model adından sağlayıcı tahmini (geriye dönük uyumluluk için)."""
    if not model:
        return None
    low = model.lower()
    # "sağlayıcı/model" biçimi OpenRouter kimliğidir ve önce bakılır: "deepseek/deepseek-v4.1-flash-1017" DeepSeek
    # API'sine gidiyordu (P0 2026-11-20: bakiye bitince açık OpenRouter isteği de 402 alıyordu).
    if "/" in low:
        return "openrouter"
    if low.startswith("deepseek"):
        return "deepseek"
    if low.startswith("gemini"):
        return "gemini"
    if low.startswith(("llama", "mixtral", "gemma", "qwen-2.5", "whisper")):
        return "groq"
    if low.startswith("claude"):
        return "anthropic"
    return None


def anthropic_profile(purpose: str) -> dict:
    """Amaç → Claude rol profili `{"model", "thinking": {"type": ...}, "effort"}` (kopya).

    Öncelik: `config/agents.json` → `anthropic_profiles[amaç]` (kod tablosunun üstüne yazılır), yoksa koddaki tablo.
    Bilinmeyen amaç `chat` profilini alır. API'ye gidecek son biçimi (Opus'ta adaptive zorunluluğu, block_binding)
    bağdaştırıcının `profile_for`'u kurar.
    """
    base = _ANTHROPIC_PROFILES.get(purpose) or _ANTHROPIC_PROFILES["chat"]
    prof = json.loads(json.dumps(base))
    table = _load_config().get("anthropic_profiles")
    user = table.get(purpose) if isinstance(table, dict) else None
    if isinstance(user, dict):
        prof.update({k: json.loads(json.dumps(v)) for k, v in user.items() if v is not None})
    return prof


def agent_settings(name: str) -> dict:
    """Ajan ayarları (Faz 3'te kullanılacak): model zinciri, sıcaklık, max_tokens, timeout."""
    cfg = _load_config()
    agents = cfg.get("agents") or {}
    base = {
        "model_chain": chain_for(name),
        "temperature": 0.2,
        "max_tokens": 600,
        "timeout": 45.0,
    }
    user = agents.get(name) or {}
    if isinstance(user, dict):
        base.update({k: v for k, v in user.items() if v is not None})
        if "purpose" in user:
            base["model_chain"] = chain_for(str(user["purpose"]))
    return base


def scope_settings() -> dict:
    """Kapsam eşikleri ve bütçeler (Faz 2-4)."""
    cfg = _load_config()
    scope = cfg.get("scope") or {}
    base = {
        "standard_max_attempts": 1,
        "full_max_attempts": 2,
        "standard_deadline_sec": 120,
        "full_deadline_sec": 600,
        "standard_token_budget": 40000,
        "full_token_budget": 150000,
        "critic_enabled": True,
        "observer_llm": "full_only",
        "tool_policy": {"enabled": True},
    }
    if isinstance(scope, dict):
        base.update({k: v for k, v in scope.items() if v is not None})
    return base


# --------------------------------------------------------------------------- maliyet (token fiyatları)
# 1M token başına $: (giriş_cache_miss, çıkış, giriş_cache_hit).
# Kaynak: DeepSeek "Models & Pricing" (off-peak fiyatları; peak saatlerde 2 katı) ve
# OpenRouter /api/v1/models (15.11.2026'da canlı sorgulandı). Ücretsiz katman = None.
_PRICING = {
    "deepseek-flash": (0.15, 0.6, 0.003),
    "deepseek-chat": (0.15, 0.6, 0.003),  # eski ad, flash fiyatına faturalanıyor
    "deepseek-v4-pro": (0.66, 1.98, 0.022),
    "deepseek/deepseek-v4.1-flash-1017": (0.02, 0.108, 0.02),
    "meta-llama/llama-3.1-8b-instruct": (0.02, 0.04, 0.02),
    "meta-llama/llama-3.3-70b-instruct": (0.71, 0.71, 0.71),
    "z-ai/glm-5.2": (0.007, 6.8, 0.007),
    "openrouter:openai/gpt-oss-120b": (0.15, 0.6, 0.15),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


def price_for(provider: str, model: str | None):
    """(giriş, çıkış, cache_hit) $/1M token; bilinmiyorsa/ücretsizse None.

    Öncelik: `config/agents.json` -> `pricing` bölümü ("sağlayıcı:model", sonra "model"),
    yoksa koddaki `_PRICING`. 0/0 = ücretsiz katman (maliyet kaydı yapılmaz).
    """
    if not model:
        return None
    table = _load_config().get("pricing")
    if isinstance(table, dict):
        for key in (f"{provider}:{model}", model):
            val = table.get(key)
            if isinstance(val, (list, tuple)) and len(val) >= 2:
                try:
                    p_in, p_out = float(val[0]), float(val[1])
                    p_hit = float(val[2]) if len(val) > 2 else p_in
                except (TypeError, ValueError):
                    continue
                if p_in <= 0 and p_out <= 0:
                    return None
                return (p_in, p_out, p_hit)
    val = _PRICING.get(f"{provider}:{model}") or _PRICING.get(model)
    if not val or (val[0] <= 0 and val[1] <= 0):
        return None
    return val
