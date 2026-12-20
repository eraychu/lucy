"""Model chain per purpose (provider, model) and agent settings.

The chains derive from two settings, the brain and the cheap model (`llm.brain_model` / `llm.cheap_model`, see "the
model switch" below); a purpose only names its role. Chain order = fallback order.
"""
import json
import os
import re
from pathlib import Path

from config.settings import DEEPSEEK_MODEL

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "agents.json"

# Not: bu adlar API'de gerçekten var olan modeller (15.11.2026'da /models ile doğrulandı).
# Groq'ta llama-3.3-70b yok; Gemini'de gemini-3.8-flash 503/zaman aşımı veriyor.
GROQ_CHAT_MODEL = os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
# 15.11.2026: OpenRouter canlı /models listesinde qwen3-235b YOK (eski varsayılan geçersizdi).
# Doğrulanmış, araç çağrısı destekli ve ucuz model (0.02 / 0.108 $ per 1M).
OPENROUTER_CHAT_MODEL = os.getenv("OPENROUTER_CHAT_MODEL", "deepseek/deepseek-v4.1-flash-1017")

# Provider default model (a written chain entry with a null model takes this).
DEFAULT_MODEL = {
    "deepseek": DEEPSEEK_MODEL,
    "gemini": GEMINI_CHAT_MODEL,
    "groq": GROQ_CHAT_MODEL,
    "openrouter": OPENROUTER_CHAT_MODEL,
}

# Claude tier names: the switchable groups and speech paths below put an `anthropic` pair on one of these (a no-op while
# no chain carries a first-party Claude pair).
CLAUDE_SONNET = "claude-sonnet-5-5"
CLAUDE_OPUS = "claude-opus-5-5"
CLAUDE_HAIKU = "claude-haiku-5-5"

# --------------------------------------------------------------------------- the model switch (Eray 2026-12-15)
# Switching the model is ONE setting, never code: `llm.brain_model` (env LUCY_BRAIN) and `llm.cheap_model` (env
# LUCY_CHEAP), each `provider:model`, comma-separated = fallback order. A purpose names a ROLE, never a model:
#   brain       what Eray hears and sees -> brain pairs, then the backup pool
#   brain_only  no weak model may stand in (her eyes, a game decision, the life-loop gate) -> brain pairs only
#   cheap       understanding, her background mind, every other / unknown purpose -> the backup pool
#   written     the chain written in config/agents.json `purposes` (the red-line judge: a security decision, measured
#               pair by pair, `core/redline/judge.py` _GUVENILIR; a model switch never makes an unmeasured judge trusted)
# Backup pool = the cheap pairs, then the free candidates (`brain_fallback`; keyed / dead / health order at call time).
# `config/agents.json` `roles` overrides a purpose's role; a purpose written in `purposes` is "written".
ROLES: dict[str, str] = {
    "chat": "brain", "live": "brain", "gunluk": "brain",
    "vision": "brain_only", "play": "brain_only", "spine": "brain_only", "yasam_kapi": "brain_only",
    # the hands executor runs on the cheap chain (DeepSeek 1214 -> 1017 ...): Eray 2026-12-16, her hands never spend her
    # talking brain's wallet (Bedrock Sonnet / AWS credit)
    "eller": "cheap", "eller_derin": "cheap",
}
DEFAULT_ROLE = "cheap"
_ROLE_NAMES = ("brain", "brain_only", "cheap", "written")
# The judge's written chain when config/agents.json has none (same pairs as the file).
_WRITTEN = {"kirmizi_cizgi": [("anthropic", CLAUDE_SONNET), ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214"),
                              ("deepseek", None), ("openrouter", "deepseek/deepseek-v4.1-flash-1017"),
                              ("groq", "openai/gpt-oss-120b")]}


def _known_provider(name: str) -> bool:
    try:
        from core import llm_gateway

        return name in llm_gateway._SPECS
    except ImportError:
        return name in ("anthropic", "bedrock", "deploy", "deepseek", "gemini", "groq", "openrouter")


def parse_pairs(text) -> list[tuple[str, str]]:
    """`"bedrock:eu.anthropic.claude-sonnet-4-6, deploy:deepseek-ai/..."` -> [(provider, model), ...]. A bare model id
    (no known provider before the first ':') gets its provider from the id (`infer_provider`); unparseable parts drop."""
    out: list[tuple[str, str]] = []
    for part in str(text or "").split(","):
        part = part.strip()
        if not part:
            continue
        prov, sep, model = part.partition(":")
        if not (sep and model.strip() and _known_provider(prov.strip())):
            prov, model = infer_provider(part) or "", part
        pair = (prov.strip(), model.strip())
        if pair[0] and pair[1] and pair not in out:
            out.append(pair)
    return out


def _setting(key: str) -> str:
    try:
        from core import config

        return str(config.get(key) or "")
    except Exception:  # noqa: BLE001 - a config problem leaves the setting empty
        return ""


def brain_pairs() -> list[tuple[str, str]]:
    """The brain (`llm.brain_model` / LUCY_BRAIN), in fallback order."""
    return parse_pairs(_setting("llm.brain_model"))


def cheap_pairs() -> list[tuple[str, str]]:
    """The cheap model (`llm.cheap_model` / LUCY_CHEAP); empty -> the brain."""
    return parse_pairs(_setting("llm.cheap_model")) or brain_pairs()


def deep_model() -> str | None:
    """The `provider:model` of a `derin` tool turn (`llm.deep_model` / LUCY_DEEP), None when unset (the gateway takes
    `provider:model` as an explicit model)."""
    pairs = parse_pairs(_setting("llm.deep_model"))
    return f"{pairs[0][0]}:{pairs[0][1]}" if pairs else None


def brain_primary() -> tuple[str, str] | None:
    pairs = brain_pairs()
    return pairs[0] if pairs else None


def brain_is_claude() -> bool:
    """The brain's first pair is a Claude model (first-party API or Bedrock)."""
    first = brain_primary()
    return bool(first) and is_claude_provider(first[0])


def brain_sees() -> bool:
    """The brain takes pictures (Claude or a verified vision model via `llm_gateway.model_sees`) and its key is usable."""
    first = brain_primary()
    if not first:
        return False
    prov, model = first
    try:
        from core import llm_gateway

        if not (is_claude_provider(prov) or llm_gateway.model_sees(prov, model)):
            return False
        return llm_gateway.has_keys(prov)
    except Exception:  # noqa: BLE001
        return False


def role_of(purpose: str) -> str:
    cfg = _load_config()
    written = cfg.get("purposes")
    if isinstance(written, dict) and isinstance(written.get(purpose), list) and written.get(purpose):
        return "written"
    roles = cfg.get("roles")
    role = roles.get(purpose) if isinstance(roles, dict) else None
    if role in _ROLE_NAMES and role != "written":
        return role
    if purpose in _WRITTEN:
        return "written"
    return ROLES.get(purpose, DEFAULT_ROLE)


def backup_pool() -> list[tuple[str, str]]:
    """Cheap pairs, then the free candidates (static: no key / health filter; the gateway orders it per call)."""
    pool = list(cheap_pairs())
    try:
        from core import brain_fallback

        free = [(p, m) for p, m, _l in brain_fallback._candidate_list()]
    except Exception:  # noqa: BLE001 - config trouble must not remove the safety net
        free = []
    return pool + [pm for pm in free if pm not in pool]


# Claude request profile per purpose: thinking kind + effort, for whatever Claude model the chain gives (the adapter
# shapes it per model family: `anthropic_provider.profile_for` / `_LEGACY_SHAPES`). config/agents.json
# `anthropic_profiles` overrides. `between_tools` is for latency, not cost (§19).
_LOW_LATENCY = {"thinking": {"type": "between_tools"}, "effort": "low"}
_CONVERSE = {"thinking": {"type": "between_tools"}, "effort": "medium"}
_DEEP = {"thinking": {"type": "adaptive"}, "effort": "high"}
# Chat + its tool loop: adaptive thinking; the per-turn level comes from understanding as a per-message effort
# (core/turn/effort.py), this top-level value stays fixed so the cache prefix never changes with it.
_CHAT = {"thinking": {"type": "adaptive"}, "effort": "medium"}
# Short extracts: adaptive thinking, low effort.
_EXTRACT = {"thinking": {"type": "adaptive"}, "effort": "low"}
_ANTHROPIC_PROFILES: dict[str, dict] = {
    **{p: _LOW_LATENCY for p in ("understand", "live", "router", "observer", "yasam")},
    **{p: _CONVERSE for p in ("summarize", "vision")},
    "chat": _CHAT,
    **{p: _DEEP for p in ("planner", "mission_planner_deep", "recovery", "research", "mission_critic_deep",
                              "advisor")},
    # 2026-11-29 evening: the mid-turn advisor kept Lucy silent ~17 s at high effort -> medium (same model).
    "advisor": {**_DEEP, "effort": "medium"},
    # 6i: high effort where deep (Opus) was the habit.
    **{p: {"thinking": {"type": "adaptive"}, "effort": "high"}
       for p in ("mission_planner", "mission_critic")},
    **{p: {"thinking": {"type": "adaptive"}, "effort": "medium"}
       for p in ("learn", "tanima")},
    # The critic sits in the user-facing chat path (blocks the reply after action turns).
    "critic": {"thinking": {"type": "adaptive"}, "effort": "high"},   # D8 2026-12-13: it reasons
    "research_extract": _EXTRACT,
    "research_routine": {"thinking": {"type": "adaptive"}, "effort": "high"},
    "ext": _EXTRACT,
    "yasam_kapi": _EXTRACT,
    "mission_recover": {"thinking": {"type": "adaptive"}, "effort": "medium"},
    # The long worker loop (2026-11-28): adaptive thinking, high effort.
    "mission_worker": {"thinking": {"type": "adaptive"}, "effort": "high"},
    "kendi_plani": {"thinking": {"type": "adaptive"}, "effort": "high"},
    "gunluk": {"thinking": {"type": "adaptive"}, "effort": "medium"},
    # Oyun kararı: adaptive; adımdaki derinlik çağrı başına `_lucy_effort` işaretiyle gelir (Lucy'nin kendi `derinlik`
    # seçimi, yoksa `play.effort`; yalnız adaptive düşünmede çalışır). Gecikme `between_tools`'u isterse
    # config/agents.json anthropic_profiles.play ile değişir.
    "play": {"thinking": {"type": "adaptive"}, "effort": "low"},
    "spine": _LOW_LATENCY,
    # The hands executor (core/hands/executor.py): low effort (computer use: low beats thinking-off on tokens and
    # latency); after a failed check it switches to `eller_derin` for the rest of the job.
    "eller": {"thinking": {"type": "adaptive"}, "effort": "low"},
    "eller_derin": {"thinking": {"type": "adaptive"}, "effort": "medium"},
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


def _written(purpose: str) -> list[tuple[str, str]]:
    raw = (_load_config().get("purposes") or {}).get(purpose)
    if not isinstance(raw, list) or not raw:
        raw = _WRITTEN.get(purpose) or []
    chain = []
    for item in raw:
        if isinstance(item, str):
            provider, model = item, None
        elif isinstance(item, (list, tuple)) and item:
            provider = str(item[0])
            model = item[1] if len(item) > 1 else None
        else:
            continue
        chain.append((provider, _resolve(provider, model)))
    return chain


def chain_for(purpose: str, backup: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """The (provider, model) order tried for a purpose, derived from its role (see ROLES). `backup`: the backup pool as
    the gateway orders it for this call (keyed, dead ids skipped, health); default the static pool."""
    role = role_of(purpose)
    if role == "written":
        raw = _written(purpose)
    elif role == "brain_only":
        raw = brain_pairs()
    else:
        pool = backup or backup_pool()
        raw = (brain_pairs() + pool) if role == "brain" else pool
    chain: list[tuple[str, str]] = []
    for pair in raw:
        if pair not in chain:
            chain.append(pair)
    return _apply_group(purpose, chain)


# --------------------------------------------------------------------------- switchable groups (6i, 2026-11-29)
# One config value per group (`config/agents.json` -> `model_groups`): "default" = the chain as written above/in
# `purposes`; "haiku" | "sonnet" | "opus" (or a full claude-* id) puts the group's Claude entry on that model. A model
# cheaper than the written one keeps the written one right behind it as the fallback (a failed Haiku call tries
# Sonnet before any weak model). Revert = set the value back to "default" (or "sonnet").
GROUPS: dict[str, tuple[str, ...]] = {
    "understand": ("understand",),     # what Eray's words mean (approval / stop / deletion): measured before any change
    "background": ("tanima",),         # acquaintance book evaluation: nobody hears it; structurally validated output
    "learn": ("learn",),               # Eray's knowledge graph (archive / delete judgement): Sonnet, never silently weaker
    "deep_missions": ("mission_planner_deep", "mission_critic_deep"),   # the Opus half of the mission engine
}
GROUP_DEFAULTS: dict[str, str] = {"understand": "default",
                                  "background": "haiku", "learn": "default", "deep_missions": "default"}
# Security: the red-line judge's chain is never touched by any group or by economy mode.
PROTECTED = frozenset({"kirmizi_cizgi"})
_TIER_MODEL = {"haiku": CLAUDE_HAIKU, "sonnet": CLAUDE_SONNET, "opus": CLAUDE_OPUS}
_TIER_RANK = {CLAUDE_HAIKU: 0, CLAUDE_SONNET: 1, CLAUDE_OPUS: 2}
_GROUP_OF = {p: g for g, ps in GROUPS.items() for p in ps}


def group_setting(group: str) -> str:
    """The group's configured value: config/agents.json `model_groups[group]`, else the code default."""
    table = _load_config().get("model_groups")
    val = table.get(group) if isinstance(table, dict) else None
    val = str(val if val is not None else GROUP_DEFAULTS.get(group, "default")).strip().lower()
    return val or "default"


def _tier_model(value: str) -> str | None:
    if value in _TIER_MODEL:
        return _TIER_MODEL[value]
    return value if value.startswith("claude-") else None


def _swap_claude(chain: list[tuple[str, str]], target: str) -> list[tuple[str, str]]:
    """Every anthropic entry becomes `target`; a cheaper target keeps the written model behind it as the fallback."""
    out: list[tuple[str, str]] = []
    for prov, model in chain:
        if prov != "anthropic":
            out.append((prov, model))
            continue
        for m in (target, model if _TIER_RANK.get(model, 1) > _TIER_RANK.get(target, 1) else None):
            if m and ("anthropic", m) not in out:
                out.append(("anthropic", m))
    return out


def _apply_group(purpose: str, chain: list[tuple[str, str]]) -> list[tuple[str, str]]:
    group = _GROUP_OF.get(purpose)
    if group is None or purpose in PROTECTED:
        return chain
    target = _tier_model(group_setting(group))
    if target is None or not any(p == "anthropic" for p, _m in chain):
        return chain
    return _swap_claude(chain, target)


# --------------------------------------------------------------------------- speech paths (Eray 2026-11-29)
# One model per speech path: pure-conversation `chat`, `live` and the life loop `yasam`. One value per path in
# `config/agents.json` -> `speech_models` ("sonnet" default | "haiku" | "opus"), hot-reloaded. 2026-11-29 he started the
# week with them on Haiku to save budget; since 2026-12-13 (intelligence audit D4) all three are on Sonnet because what
# she says to him must not come from a smaller model.
# Stays on Sonnet whatever the value: a call that carries tools or a tool round (the tool lane, the agent/task paths, a
# chat turn that escalated to tools), a turn understanding marked deep (its per-message effort mark is high or more:
# the turn that is redone with more effort), `understand`, the task engine, the critic and the judge (`kirmizi_cizgi`
# is never touched). "Pure" is structural: the brain sends no tools exactly when the understanding layer's lane is
# conversation; no keywords. This is the ONE function that decides the model per call: `speech_adjust`, called by
# `llm_gateway.create` for every call (the chain it gets is already the group/purpose chain).
SPEECH_PATHS = ("chat", "live", "yasam")
SPEECH_DEFAULT = "sonnet"   # a missing/unreadable config value must never put Haiku on what she says to Eray (D4)
ECONOMY_SPOKEN = frozenset(SPEECH_PATHS)
_DEEP_EFFORTS = ("high", "xhigh", "max")


def speech_setting(path: str) -> str:
    table = _load_config().get("speech_models")
    val = table.get(path) if isinstance(table, dict) else None
    return (str(val).strip().lower() if val is not None else SPEECH_DEFAULT) or SPEECH_DEFAULT


def economy_haiku_enabled() -> bool:
    """`llm.economy_haiku` (default on): when a speech path was put back on Sonnet, economy mode (today's spend passed
    the floating daily line) still moves it to Haiku by itself and back when the line resets. The one key to stop that."""
    try:
        from core import config

        return bool(config.get("llm.economy_haiku"))
    except Exception:  # noqa: BLE001 - a config problem never changes a chain
        return False


def pure_conversation(kw: dict | None) -> bool:
    """No tools offered and no tool round in the history: the plain conversation lane. The chat lane's one escape tool
    (`need_hands`, core/turn/chat_escape.py) is a signal, not a tool the model works with: a request whose ONLY tool is
    that escape is still the plain conversation lane (it used to be, before the escape existed). The same holds for the lean
    chat lane's read-only pull hands (`core/turn/pull.py`) on the FIRST round; once a pull round is in the history the request
    is no longer the plain conversation (the tool round check below)."""
    kw = kw or {}
    if kw.get("tools"):
        from core.turn import chat_escape

        if not chat_escape.chat_lane_only(kw["tools"]):
            return False
    for raw in kw.get("messages") or []:
        m = raw if isinstance(raw, dict) else getattr(raw, "__dict__", {})
        if m.get("role") == "tool" or m.get("tool_calls"):
            return False
    return True


def deep_turn(kw: dict | None) -> bool:
    """Understanding marked this turn deep: a per-message effort mark of high or more (core/turn/effort.py)."""
    for raw in (kw or {}).get("messages") or []:
        m = raw if isinstance(raw, dict) else getattr(raw, "__dict__", {})
        if m.get("_lucy_effort") in _DEEP_EFFORTS:
            return True
    return False


def economy_on() -> bool:
    try:
        from core import llm_gateway

        return bool(llm_gateway.economy())
    except Exception:  # noqa: BLE001
        return False


def speech_adjust(purpose: str, chain: list[tuple[str, str]], kw: dict | None = None) -> list[tuple[str, str]]:
    """The per-call model decision for the speech paths (see the block comment above); anything else is returned
    unchanged. A cheaper target keeps the written model right behind it as the fallback."""
    if purpose not in SPEECH_PATHS or purpose in PROTECTED or not chain:
        return chain
    if not pure_conversation(kw) or deep_turn(kw):
        return chain
    tier = speech_setting(purpose)
    # Conversation with Eray is never downgraded by economy mode (Eray, live 2026-11-29 evening: Haiku chat "çok mal,
    # anlamıyor, sohbet edemiyoruz" — it lost the thread of what he had just said). Economy still moves live/yasam.
    # `live` is what she says TO Eray (status, approvals, post-critic rewording, narration): same rule as `chat` (audit
    # 2026-12-13 D4). Only her own life loop (`yasam`) still follows economy mode.
    if tier in ("sonnet", "default") and purpose not in ("chat", "live") and economy_haiku_enabled() and economy_on():
        tier = "haiku"   # back on Sonnet by choice, but the day's line is passed: Haiku until the line resets
    target = _tier_model(tier)
    if target is None or not any(p == "anthropic" for p, _m in chain):
        return chain
    return _swap_claude(chain, target)


_YOL_ADI = {"chat": "sohbet", "live": "canlı tepkiler", "yasam": "yaşam döngün"}


def model_fact_line(now: float | None = None) -> str:
    """Her self-knowledge line about the brain model her turns run on (rehearsal 2026-12-08: asked "Şu an hangi modeli
    kullanıyorsun?" she had no fact and said only "Claude"). Read from what the gateway really served today per spoken path
    (`metrics.spoken_model_last`); before the first call of the day, from the path's configured model (the same decision
    `speech_adjust` makes for a plain conversation turn). Empty while a free backup model thinks (`brain_fallback`'s own line
    names it), when the brain is not Claude, or when nothing is known."""
    import time

    from core.jarvis_log import swallowed as _swallowed

    try:
        from core import brain_fallback, metrics

        if brain_fallback.state().get("active") or not brain_is_claude():
            return ""
        t = time.time() if now is None else float(now)
        served = metrics.spoken_model_last()
        parcalar = []
        for yol in SPEECH_PATHS:
            if yol in served:
                model, son = served[yol]
                parcalar.append(f"{_YOL_ADI[yol]} {model} (en son {max(0, round((t - son) / 60))} dk önce)")
            else:
                zincir = speech_adjust(yol, chain_for(yol))
                if zincir and is_claude_provider(zincir[0][0]):
                    parcalar.append(f"{_YOL_ADI[yol]} {zincir[0][1]} (bugün henüz çağrı yok, ayara göre)")
        if not parcalar:
            return ""
        return "Şu an konuşmaların şu modellerle yürüyor: " + "; ".join(parcalar) + "."
    except (ImportError, AttributeError, KeyError, OSError, ValueError, TypeError):
        _swallowed()
        return ""


def speech_note() -> str:
    """One sentence for her snapshot (a fact she knows): which speech paths run on Haiku right now."""
    paths = [p for p in SPEECH_PATHS if _tier_model(speech_setting(p)) == CLAUDE_HAIKU]
    if not paths and not (economy_haiku_enabled() and economy_on()):
        return ""
    return (" Düz konuşma turların (sohbet, canlı tepkiler, yaşam sözün) Haiku ile konuşulur; araç/görev gerektiren ve "
            "derin turlar Sonnet'te kalır.")


def infer_provider(model: str | None) -> str | None:
    """Model adından sağlayıcı tahmini (geriye dönük uyumluluk için)."""
    if not model:
        return None
    low = model.lower()
    # "sağlayıcı/model" biçimi OpenRouter kimliğidir ve önce bakılır: "deepseek/deepseek-v4.1-flash-1017" DeepSeek
    # API'sine gidiyordu (P0 2026-11-20: bakiye bitince açık OpenRouter isteği de 402 alıyordu).
    if low.startswith(("deepseek-ai/", "zai-org/")):   # Deploy's model ids (docs.deploy.com/models-and-pricing)
        return "deploy"
    if "/" in low:
        return "openrouter"
    if low.startswith("deepseek"):
        return "deepseek"
    if low.startswith("gemini"):
        return "gemini"
    if low.startswith(("llama", "mixtral", "gemma", "qwen-2.5", "whisper")):
        return "groq"
    if low.startswith(BEDROCK_PREFIXES):   # Amazon Bedrock model / inference-profile ids
        return "bedrock"
    if low.startswith("claude"):
        return "anthropic"
    return None


# Claude behind the Claude adapter: the first-party API ("anthropic") and Amazon Bedrock ("bedrock"). A site that means
# "a Claude model" asks this; a site that means Eray's Anthropic ACCOUNT (billing memory, ANTHROPIC key) compares with "anthropic" itself.
CLAUDE_PROVIDERS = ("anthropic", "bedrock")
BEDROCK_PREFIXES = ("anthropic.", "eu.anthropic.", "us.anthropic.", "global.anthropic.", "apac.anthropic.")
_BEDROCK_ID = re.compile(r"^(?:[a-z]+\.)?anthropic\.|-v\d+(?::\d+)?$")


def is_claude_provider(provider: str | None) -> bool:
    return provider in CLAUDE_PROVIDERS


def claude_family(model: str | None) -> str:
    """The first-party spelling of a Claude id: `eu.anthropic.claude-sonnet-4-6` and `claude-sonnet-4-6` -> the latter
    (Bedrock answers with the short id; also strips its `-v1:0` suffix)."""
    return _BEDROCK_ID.sub("", str(model or ""))


def anthropic_profile(purpose: str) -> dict:
    """Amaç → Claude rol profili `{"thinking": {"type": ...}, "effort"}` (kopya).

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
        "standard_max_attempts": 2,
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
    "deepseek-ai/deepseek-v4.1-flash-1017": (0.10, 0.35, 0.003),   # Deploy, docs.deploy.com/models-and-pricing 2026-12-14
    "deepseek-ai/deepseek-v4.1-flash-1214": (0.10, 0.35, 0.003),   # Deploy, same page 2026-12-15 (same price as 1017)
    "meta-llama/llama-3.1-8b-instruct": (0.02, 0.04, 0.02),
    "meta-llama/llama-3.3-70b-instruct": (0.71, 0.71, 0.71),
    "z-ai/glm-5.2": (0.007, 6.8, 0.007),
    "openrouter:openai/gpt-oss-120b": (0.15, 0.6, 0.15),
    # OpenRouter vision models (OpenRouter /api/v1/models, 2026-11-29): priced so a paid success never shows $0.00 (the
    # account has no credit now: those calls fail with 402 and a failed call is $0).
    "google/gemini-3.5-flash-lite": (0.30, 2.5, 0.03),
    "qwen/qwen3-vl-8b-instruct": (0.25, 0.75, 0.12),
    "qwen/qwen3-vl-30b-a3b-instruct": (0.15, 0.6, 0.15),
    # Claude 5.5 family: verified 2026-11-29 against the claude-api skill's price table (input / output / cache READ;
    # cache writes are billed 1.25x (5 m) and 2x (1 h) of the input price in `llm_gateway._record_cost`). Haiku's cache
    # read is NOT in that table (kept at 0.1x base).
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    # Claude on Amazon Bedrock, on-demand (2026-12-15): input / output / cache read (0.1x input); cache writes are billed
    # 1.25x (5 m) / 2x (1 h) of the input price in `llm_gateway._record_cost`, as for the first-party API.
    "eu.anthropic.claude-sonnet-4-6": (3.0, 15.0, 0.30),
    "global.anthropic.claude-sonnet-4-6": (3.0, 15.0, 0.30),
    "eu.anthropic.claude-opus-4-6-v1": (5.0, 25.0, 0.50),
    "eu.anthropic.claude-haiku-4-5-20251001-v1:0": (1.0, 5.0, 0.10),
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
