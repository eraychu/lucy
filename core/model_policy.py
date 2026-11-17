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
    "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
    "vision": OPENROUTER_VISION_MODEL,
}

# Görev türü -> [(sağlayıcı, model|None), ...]
_DEFAULTS = {
    # Ana sohbet/araç döngüsü: DeepSeek birincil (mevcut davranış), diğerleri yedek.
    # OpenRouter ikinci: DeepSeek çökerse farklı altyapı devralır (gerçek yedeklilik).
    "chat": [("deepseek", None), ("openrouter", None), ("gemini", None), ("groq", None)],
    # Niyet sınıflandırma zaten hızlı sağlayıcılarla çalışıyor.
    "router": [("groq", None), ("gemini", None)],
    # Denetçi, işçiden farklı aile: Gemini -> OpenRouter (Llama) -> Groq -> DeepSeek.
    "critic": [("gemini", None), ("openrouter", OPENROUTER_REVIEW_MODEL), ("groq", None), ("deepseek", None)],
    # Gözlemci yalnızca anomali şüphesinde çağrılır: en ucuz/hızlı sağlayıcı.
    "observer": [("groq", None), ("gemini", None)],
    "planner": [("deepseek", None), ("openrouter", None), ("gemini", None)],
    "summarize": [("deepseek", None), ("openrouter", None)],
    "learn": [("deepseek", None), ("openrouter", None)],
    # Canlı kısa tepkiler: en hızlı model (OpenRouter son yedek, gecikme eklemesin).
    "live": [("deepseek", "deepseek-chat"), ("groq", None), ("openrouter", OPENROUTER_REVIEW_MODEL)],
    "recovery": [("deepseek", None), ("openrouter", None), ("gemini", None)],
}

_cache = {"path": None, "data": None}


def _load_config() -> dict:
    try:
        st = CONFIG_PATH.stat()
        sig = (st.st_mtime, st.st_size)
    except Exception:
        return {}
    if _cache["path"] == str(CONFIG_PATH) and _cache["data"] is not None:
        if _cache.get("sig") == sig:
            return _cache["data"]
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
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
    if low.startswith("deepseek"):
        return "deepseek"
    if low.startswith("gemini"):
        return "gemini"
    if "/" in low:
        return "openrouter"
    if low.startswith(("llama", "mixtral", "gemma", "qwen-2.5", "whisper")):
        return "groq"
    if low.startswith("claude"):
        return "anthropic"
    return None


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
