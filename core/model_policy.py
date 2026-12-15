"""Görev türüne göre model zinciri (sağlayıcı, model) ve ajan ayarları.

Öncelik: config/agents.json -> yoksa koddaki varsayılanlar.
Zincirdeki sıra aynı zamanda fallback sırasıdır: ilk sağlayıcı hata verirse sonrakine geçilir.
"""
import json
import os
import re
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
    "bedrock": os.getenv("BEDROCK_MODEL", "eu.anthropic.claude-sonnet-4-6"),   # Claude on Amazon Bedrock (explicit use only)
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
    "critic": [_SONNET, ("gemini", None), ("openrouter", OPENROUTER_REVIEW_MODEL), ("groq", None), ("deepseek", None)],
    # Gözlemci yalnızca anomali şüphesinde çağrılır: en ucuz/hızlı sağlayıcı.
    "observer": [_SONNET, ("groq", None), ("gemini", None)],
    "planner": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "summarize": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # 6i (2026-11-29, cost review): `learn` (Eray's knowledge graph; archive/delete judgement, no eval) Opus -> Sonnet.
    "learn": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # C6 T3 (tanima): boundary evaluation of the acquaintance book; a copy of the learn chain with its own fuse,
    # timeout and usage line (a shared `learn` purpose would trip brain learning and hide C6 cost).
    # 6i: Sonnet baseline (was Opus); the `background` group (below) puts it on Haiku (live eval 8/8, 0 fabrication).
    "tanima": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # One mind (ADR-065): the life loop's single decision per meaningful moment (`core/mind/self_loop.py`); own
    # purpose = own runaway fuse and cost line; a background purpose for the daily budget.
    "yasam": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # Optional cheap gate before her life loop's Sonnet wake (`yasam.kapi_haiku`, OFF by default): a yes/no "anything
    # worth her attention here?" on Haiku. Haiku only, no fallback: a failed gate means "yes" (the wake runs as usual).
    "yasam_kapi": [_HAIKU],
    # One mind (ADR-065): the plan of her OWN small goal (she already stated goal, success criterion, first step):
    # Sonnet, not the Opus mission planner; own purpose = own fuse, a WORK purpose for the daily budget.
    "kendi_plani": [_SONNET, ("deepseek", None), ("openrouter", None)],
    # Her daily diary (`core/mind/diary.py`): one call a day in her own voice. Claude only: no weak-model fallback
    # writes her diary (if Claude is unreachable, nothing is written that day and she knows why).
    "gunluk": [_SONNET],
    # Canlı kısa tepkiler: en hızlı model (OpenRouter son yedek, gecikme eklemesin).
    "live": [_SONNET, ("deepseek", "deepseek-chat"), ("groq", None), ("openrouter", OPENROUTER_REVIEW_MODEL)],
    # Anlama (ADR-043): Eray'ın sözü + bağlam → yapısal anlam. Onayın kanıtı buradan çıktığı için zayıf/küçük modele
    # DÜŞMEZ; model A1b ölçümüyle seçilir (Claude dahil) — burada yalnız varsayılan zincir.
    "understand": [_SONNET, ("deepseek", None), ("openrouter", None), ("groq", None)],
    "recovery": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    # 6i: a mission's difficulty is stated by its planner (`difficulty`: routine | hard), not fixed by role. The
    # first plan, the progress judge and the end critic run on Sonnet (`mission_planner`, `mission_critic`); a mission
    # the planner calls `hard` gets the Opus re-plan / critic (`*_deep`). Group `deep_missions` switches the Opus half.
    "mission_planner": [_SONNET, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "mission_planner_deep": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    # Step 3 of "one set of hands": one Opus consultation when the chat tool loop is stuck (core/turn/advisor.py).
    "advisor": [_OPUS, ("deepseek", None), ("openrouter", None)],
    # Ekrana bakma (görme): yalnız Claude denemesi. Yedek (görebilen OpenRouter modeli, hızlı/ağır seçimiyle)
    # tools/vision.py `_send_vision_request` bugünkü yolunda; geçit içinde ağır modele düşüp onu atlamasın.
    "vision": [_SONNET],
    # Oyun oturumu (core/play/session.py): her adımda tek karar çağrısı, kareyle birlikte; yalnız Claude (zayıf modelle oynanmaz).
    "play": [_SONNET],
    # Step 5 T7a: multi-source research. `research` = query planning + synthesis + "enough?" verdict (Opus);
    # `research_extract` = question-focused extract of one page (Haiku; own purpose = own runaway fuse).
    "research": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    # Research difficulty is stated by its own plan (`difficulty`: routine | hard, like a mission): the first plan and
    # the synthesis/verdict of a `routine` research run on Sonnet (`research_routine`); a plan that says `hard` gets the
    # Opus re-plan and Opus synthesis (`research`). Own purpose = own runaway fuse.
    "research_routine": [_SONNET, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "research_extract": [_HAIKU, ("deepseek", None), ("openrouter", None)],
    # Step 5 T4b: `mission_critic` = self-critique of a mission (progress judge "sürdür/vazgeç", T10 quality critic;
    # Opus per ADR-046); `mission_recover` = ONE batched Q2 judgement over all unfinished missions after a restart
    # (MM2; Sonnet-class, plan v3 P3).
    "mission_critic": [_SONNET, ("deepseek", None), ("openrouter", None), ("gemini", None)],
    "mission_critic_deep": [_OPUS, ("deepseek", None), ("openrouter", None), ("gemini", None)],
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
# Chat + its tool loop: adaptive thinking; the per-turn level comes from understanding as a per-message effort
# (core/turn/effort.py), this top-level value stays fixed so the cache prefix never changes with it.
_CHAT = {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "medium"}
# Haiku 5.5 takes adaptive thinking only (no `between_tools`); low effort for short extracts.
_EXTRACT = {"model": CLAUDE_HAIKU, "thinking": {"type": "adaptive"}, "effort": "low"}
# Q2 recovery judgement (one batched JSON verdict, no tools): Sonnet with adaptive thinking, medium effort.
_ANTHROPIC_PROFILES: dict[str, dict] = {
    **{p: _LOW_LATENCY for p in ("understand", "live", "router", "observer", "yasam")},
    **{p: _CONVERSE for p in ("summarize", "vision")},
    "chat": _CHAT,
    **{p: _DEEP for p in ("planner", "mission_planner_deep", "recovery", "research", "mission_critic_deep",
                              "advisor")},
    # 2026-11-29 evening: the mid-turn advisor kept Lucy silent ~17 s at high effort -> medium (same model).
    "advisor": {**_DEEP, "effort": "medium"},
    # 6i: Sonnet where Opus was the habit (adaptive thinking kept; Haiku renders adaptive too).
    **{p: {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "high"}
       for p in ("mission_planner", "mission_critic")},
    **{p: {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "medium"}
       for p in ("learn", "tanima")},
    # The critic sits in the user-facing chat path (blocks the reply after action turns): Sonnet, not a deep Opus.
    "critic": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "high"},   # D8 2026-12-13: it reasons
    "research_extract": _EXTRACT,
    "research_routine": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "high"},
    "ext": _EXTRACT,
    "yasam_kapi": _EXTRACT,
    "mission_recover": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "medium"},
    # Sonnet for the long worker loop (2026-11-28, budget): deep adaptive thinking, high effort.
    "mission_worker": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "high"},
    "kendi_plani": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "high"},
    "gunluk": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "medium"},
    # Oyun kararı: adaptive; adımdaki derinlik çağrı başına `_lucy_effort` işaretiyle gelir (Lucy'nin kendi `derinlik`
    # seçimi, yoksa `play.effort`; yalnız adaptive düşünmede çalışır). Gecikme `between_tools`'u isterse
    # config/agents.json anthropic_profiles.play ile değişir.
    "play": {"model": CLAUDE_SONNET, "thinking": {"type": "adaptive"}, "effort": "low"},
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
        from core import brain_fallback, llm_gateway, metrics

        if brain_fallback.state().get("active") or llm_gateway.brain() != "claude" or not llm_gateway.has_keys("anthropic"):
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
                if zincir and zincir[0][0] == "anthropic":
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
# "a Claude model" asks this; a site that means Eray's Anthropic ACCOUNT (billing memory, ANTHROPIC key, `llm.brain`,
# the backup-brain bookkeeping) compares with "anthropic" itself.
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
