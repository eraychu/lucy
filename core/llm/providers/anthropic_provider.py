"""Anthropic (Claude) bağdaştırıcısı: OpenAI `chat.completions` biçimi ↔ Claude Messages API (resmî `anthropic` SDK).

Ağ geçidi (`core/llm_gateway.py`) ve beyin OpenAI biçiminde konuşur; bu sınıf onlara OpenAI istemcisiyle aynı yüzü
gösterir (`adapter.chat.completions.create(**kw)`) ve dönüşü gerçek `openai` tipleriyle kurar (ChatCompletion /
ChatCompletionChunk; `model_dump`, `usage.prompt_cache_hit_tokens` dahil). Tasarım: docs/archive/plans-2026-11/superpowers/specs/
2026-11-20-claude-beyni-design.md.

Çeviri kuralları (Claude 5.5 API'sinin kısıtları):
- Gönderilmez: temperature, top_p, top_k, presence/frequency_penalty, stream_options, n, seed, logprobs, DeepSeek
  `extra_body` (thinking, reasoning_effort). Bilinmeyen anahtarlar da düşer.
- Zorunlu `tool_choice` (`required` ya da belirli araç) bu modellerde 400 verir → `{"type": "auto"}`.
- Düşünme ve effort amaca göre profilden gelir (`profile_for`). Opus 5.5'e `between_tools`/`disabled` ASLA gitmez.
  `adaptive` profilde `max_tokens` tabanı vardır (düşünme küçük bütçeyi yemesin).
- Araç döngüsünde düşünme blokları değiştirilmeden geri gönderilir: ham asistan blokları `tool_call` kimliğiyle
  küçük bir LRU'da (araç tanımları + sistem/araç parmak iziyle birlikte) saklanır, sonraki istekte aynı kimlikli
  asistan mesajı bu bloklarla yeniden kurulur. Geçmişte tool_use olup `tools` verilmeyen istek (brain'in son turları)
  hatırlanan araçlarla `tool_choice: none` gider.
- Sistem mesajları: baştakiler ve geçersiz konumdakiler üst düzey `system`e; 5.5 modellerinde geçerli konumdaki ara
  sistem mesajları (`user`/tool_result'tan sonra, ya en sonda ya da ardından asistan) `messages` içinde kalır.
- Asistan ön doldurması (prefill) yok: konuşma asistanla başlıyor ya da bitiyorsa kısa bir kullanıcı mesajı eklenir.
- İstem önbelleği: ilk sistem bloğu + son araç tanımı + üst düzey otomatik önbellek.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Generator

import anthropic
import httpx2
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from core.jarvis_log import get_logger
from core.model_policy import BEDROCK_PREFIXES, claude_family

log = get_logger("llm")

BETAS = ("server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01")
# Per-message effort (`output_config` on a `role: system` message); sent only when a request carries one.
MID_EFFORT_BETA = "mid-conversation-output-config-2026-07-01"
# Anthropic-defined tool type -> the beta it needs (Hands v2, core/hands/computer_tool.py). Decided on the FINAL tool list
# (a closing request re-sends remembered tools); on Bedrock the SDK moves `betas` into the body as `anthropic_beta`.
TOOL_BETAS = {"computer_20251124": "computer-use-2025-11-24"}
CACHE_MARK = "_lucy_cache"     # on a text part of a system message: "5m" / "1h" = a cache breakpoint ends this part


class _Cached(str):
    """A system text that ends a cache breakpoint (`ttl` "5m" / "1h"); a plain `str` everywhere else."""
    ttl = "5m"

    def __new__(cls, text: str, ttl: str = "5m"):
        o = super().__new__(cls, text)
        o.ttl = "1h" if ttl == "1h" else "5m"
        return o


def _pieces(content: Any) -> list[tuple[str, str]]:
    """A system message's text parts as (text, cache ttl or ""): a part may carry `CACHE_MARK`."""
    if isinstance(content, list):
        out = []
        for part in content:
            part = _as_dict(part) if not isinstance(part, str) else {"type": "text", "text": part}
            if part.get("type") == "text" and _has_text(part.get("text")):
                ttl = str(part.get(CACHE_MARK) or "")
                out.append((part["text"], ttl if ttl in ("5m", "1h") else ""))
        return out
    t = _text_of(content)
    return [(t, "")] if _has_text(t) else []


EFFORT_MARK = "_lucy_effort"   # core/turn/effort.MARK
NOCACHE_MARK = "_lucy_nocache"  # True on a user message: no history breakpoint is put on this request (it never recurs)
THINK_MARK = "_lucy_think"     # "off" on a message: this chat stream runs without up-front thinking (see `_think_off_effort`)
SONNET_55 = "claude-sonnet-5-5"
OPUS_55 = "claude-opus-5-5"
HAIKU_55 = "claude-haiku-5-5"
MODELS_55 = (SONNET_55, OPUS_55, HAIKU_55)   # konuşma içi `role: system` + mesaj-başına effort destekleyen hedef modeller
                                              # (Haiku 5.5 dahil: dinamik bağlam üst `system`e girerse her tur geçmiş önbelleği bozulur)
DEFAULT_MAX_TOKENS = 16000          # akışsız: SDK HTTP zaman aşımının altında kalır
DEFAULT_STREAM_MAX_TOKENS = 64000   # akışta zaman aşımı derdi yok; model kesilmesin
CONTINUE_TEXT = "(devam)"
JSON_INSTRUCTION = "Cevabın yalnız geçerli bir JSON nesnesi olsun; açıklama ya da kod çiti (```) yazma."
_EPHEMERAL = {"type": "ephemeral"}
# Stable prefix (tools + static system) lives 1 h so it survives idle gaps; the conversation-history breakpoint is
# a 5 m one (1 h breakpoints must come before 5 m ones in prefix order: tools -> system -> messages).
_EPHEMERAL_1H = {"type": "ephemeral", "ttl": "1h"}
# A tool turn's first request puts a breakpoint after its volatile block so round 2 reads it (see `_mark_dynamic_cached`).
DYN_BREAKPOINT = True
_VALID_EFFORT = ("low", "medium", "high", "xhigh", "max")
_BETWEEN_TOOLS_MAX_EFFORT = ("low", "medium", "high")   # Sonnet 5.5: between_tools yalnız effort ≤ high
_THINKING_TYPES = ("thinking", "redacted_thinking")

# ---- Haiku 5.5 speech paths (slice 6k). Measured 2026-11-29 on replayed real moments (docs: Haiku 5.5 thinks by
# default and thinking counts as output): the life loop's "long" Haiku answers were thinking tokens, not text.
# "off" = `thinking: disabled` for that purpose (the single-shot paths; chat only for the plain stream: no tools).
HAIKU_THINK = {"chat": "adaptive", "live": "adaptive", "yasam": "adaptive"}
HAIKU_EFFORT: dict[str, str] = {}   # purpose -> effort override for Haiku only (empty = the policy's profile)
# A short reminder of the medium right before the turn (core/prompt_tail.py); small models follow what is near the end.
HAIKU_TAIL = True

# Spec'teki rol profili tablosu. Yetkili kaynak `core.model_policy.anthropic_profile` (config/agents.json →
# anthropic_profiles); o yoksa (Task 2 öncesi) ya da amacı bilmiyorsa bu tablo kullanılır.
_LOW_LATENCY = {"thinking": {"type": "between_tools"}, "effort": "low"}
_CONVERSE = {"thinking": {"type": "between_tools"}, "effort": "medium"}
_DEEP = {"thinking": {"type": "adaptive"}, "effort": "high"}
_DEFAULT_PROFILES: dict[str, dict] = {
    **{p: _LOW_LATENCY for p in ("understand", "live", "router", "observer")},
    **{p: _CONVERSE for p in ("summarize", "vision")},
    # chat + its tool loop think adaptively; the turn's level is a per-message effort (core/turn/effort.py)
    "chat": {"thinking": {"type": "adaptive"}, "effort": "medium"},
    **{p: _DEEP for p in ("planner", "mission_planner", "mission_worker", "learn", "tanima", "recovery", "advisor")},
    # the judge of Eray's tool turns reasons before its verdict (audit 2026-12-13 D8; was between_tools)
    "critic": {"thinking": {"type": "adaptive"}, "effort": "high"},
}
_FALLBACK_PURPOSE = "chat"

_FINISH = {
    "end_turn": "stop", "stop_sequence": "stop", "pause_turn": "stop",
    "tool_use": "tool_calls",
    "max_tokens": "length", "model_context_window_exceeded": "length",
    "refusal": "content_filter",
}

_DATA_URI_RE = re.compile(r"^data:([^;,]+);base64,(.*)$", re.DOTALL)
_FENCE_RE = re.compile(r"^\s*```[A-Za-z0-9_-]*[ \t]*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


# ---------------------------------------------------------------- profil

def _raw_profile(purpose: str) -> dict:
    builtin = _DEFAULT_PROFILES.get(purpose) or _DEFAULT_PROFILES[_FALLBACK_PURPOSE]
    try:
        from core.model_policy import anthropic_profile  # yetkili kaynak; yoksa yerleşik tablo
    except ImportError:
        return builtin
    try:
        prof = anthropic_profile(purpose)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        log.debug(f"anthropic_profile({purpose}) okunamadı: {exc}")
        return builtin
    return prof if isinstance(prof, dict) and prof else builtin


def profile_for(purpose: str, model: str) -> dict:
    """Amaç + model → `{"thinking": {...}, "effort": str}` (API'ye gidecek hâliyle).

    - `between_tools` yalnız Sonnet 5.5'te geçerlidir ve başka alan almaz; effort en çok `high`.
    - Opus 5.5 (ve öteki modeller) düşünmeyi kapatamaz: her zaman `adaptive` + açık effort.
    - `adaptive` profilde `block_binding.prefix_mismatch_behavior = "drop_block"`: turlar arası istem değişirse
      uyumsuz düşünme bloğu 400 yerine sessizce düşer.
    """
    prof = _raw_profile(purpose or _FALLBACK_PURPOSE)
    thinking = prof.get("thinking")
    kind = thinking.get("type") if isinstance(thinking, dict) else thinking
    effort = prof.get("effort")
    if effort not in _VALID_EFFORT:
        effort = _DEFAULT_PROFILES.get(purpose, _DEFAULT_PROFILES[_FALLBACK_PURPOSE])["effort"]
    if _is_haiku(model) and HAIKU_EFFORT.get(purpose) in _VALID_EFFORT:
        effort = HAIKU_EFFORT[purpose]
    if kind == "between_tools" and str(model or "").startswith(SONNET_55):
        if effort not in _BETWEEN_TOOLS_MAX_EFFORT:
            effort = "high"
        return {"thinking": {"type": "between_tools"}, "effort": effort}
    if kind in ("between_tools", "disabled") and _is_haiku(model) and HAIKU_THINK.get(purpose) == "off":
        # Haiku 5.5 has no `between_tools`; a single-shot speech path that the policy runs without up-front thinking
        # runs `disabled` (accepted at effort low..high; per-message effort would 400, so none is sent).
        return {"thinking": {"type": "disabled"}, "effort": effort if effort in _BETWEEN_TOOLS_MAX_EFFORT else "low"}
    return {"thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
            "effort": effort}


# ---- Request shape per model (Amazon Bedrock, 2026-12-15). The code above is written for Claude 5.5 on the first-party
# API. A model below 5.5 (the Bedrock ids Lucy can reach today) and any Bedrock id differ: no first-party betas, no
# server-side `fallbacks`, no `block_binding`, no `between_tools`; effort levels and thinking forms vary by model.
# Keyed on the model FAMILY (`claude_family`: region prefix and `-v1:0` stripped), never on the provider.
#   thinking: "adaptive" (4.6) | "budget" (`enabled` + `budget_tokens`, Haiku 4.5)
#   max_effort: highest effort the model takes (`xhigh` does not exist below 5.5: it becomes `high`); None = no `effort` at all
#   version: the `anthropic_version` body field Bedrock takes for the model (the SDK's own default is for 4.7+)
_LEGACY_SHAPES: dict[str, dict] = {
    "claude-sonnet-4-6": {"thinking": "adaptive", "max_effort": "high", "version": "bedrock-2023-05-31"},
    "claude-opus-4-6": {"thinking": "adaptive", "max_effort": "max", "version": "bedrock-2023-05-31"},
    "claude-haiku-4-5": {"thinking": "budget", "max_effort": None, "version": "bedrock-2023-05-31"},
}
_GENERIC_BEDROCK_SHAPE = {"thinking": "adaptive", "max_effort": "high", "version": None}   # an unlisted Bedrock id
_BUDGET_FOR = {"low": 1024, "medium": 4096, "high": 8192}   # Haiku 4.5 `budget_tokens` by effort; the rest gets the top one
_BUDGET_TOP = 12000                                       # below the 16000 floor of `max_tokens` for thinking requests
_EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")


def _shape_for(model: Any) -> dict | None:
    """The reduced request shape of a model below 5.5 or on Bedrock, else None (first-party Claude 5.5: untouched)."""
    family = claude_family(model)
    for key, shape in _LEGACY_SHAPES.items():
        if family.startswith(key):
            return shape
    return _GENERIC_BEDROCK_SHAPE if str(model or "").lower().startswith(BEDROCK_PREFIXES) else None


def _shaped_profile(prof: dict, shape: dict, purpose: str) -> dict:
    """The profile (`thinking`, `effort`) in a reduced shape. The purpose's WRITTEN thinking kind decides (`profile_for`
    turns a `between_tools` profile into adaptive for every non-5.5 model): `between_tools` / `disabled` -> disabled,
    adaptive -> the model's form; effort clamped to the model's highest (None: no effort)."""
    raw = _raw_profile(purpose).get("thinking")
    kind = raw.get("type") if isinstance(raw, dict) else raw
    if kind in ("between_tools", "disabled"):
        kind = "disabled"
    effort = prof.get("effort")
    top = shape["max_effort"]
    if effort == "xhigh":   # a 5.5 level: the older models stop at high (max where they take it, but that is not "xhigh")
        effort = "high"
    if top is None:
        effort = None
    elif effort in _EFFORT_ORDER and _EFFORT_ORDER.index(effort) > _EFFORT_ORDER.index(top):
        effort = top
    if kind == "disabled":
        thinking: dict = {"type": "disabled"}
    elif shape["thinking"] == "budget":
        thinking = {"type": "enabled", "budget_tokens": _BUDGET_FOR.get(str(prof.get("effort")), _BUDGET_TOP)}
    else:
        thinking = {"type": "adaptive"}
    return {"thinking": thinking, "effort": effort}


def _is_haiku(model: Any) -> bool:
    return str(model or "").startswith(HAIKU_55)


def _escape_only(kw: dict) -> bool:
    """The request's whole tool list belongs to the chat lane (core/turn/chat_escape.py): the `need_hands` escape and, in the
    lean chat lane, its read-only pull hands: a plain spoken chat stream that may reach for its hands or look something up.
    It keeps the plain chat stream's cache and thinking behaviour (a request with a tool round in its history is no longer
    the plain stream: `_think_off_effort` checks that itself)."""
    from core.turn import chat_escape

    return chat_escape.chat_lane_only(kw.get("tools"))


def _think_off_effort(kw: dict, model: str, purpose: str) -> str | None:
    """Effort level for a spoken chat stream that runs with thinking OFF (voice latency, slice 6e), else None.

    Sonnet 5.5 has no `disabled`: thinking is turned off with `{"type": "between_tools"}` (docs: no other field, effort
    `high` or below, no per-message effort). Only the plain chat stream qualifies: purpose `chat`, a message carries
    `_lucy_think: "off"`, no tools (the chat lane's one `need_hands` escape does not count) and no tool round in the history (tool turns and the agent paths keep their adaptive
    profile exactly). Understanding's depth still decides: only a `low` turn (small talk, `az`, or no understanding yet)
    runs without thinking; an effort mark of `medium` or more (`orta` / `derin`, the stream redone or understanding
    already known) keeps adaptive thinking (audit 2026-12-13 D1: reasoning questions ran thinking-off). Returns `low`."""
    sonnet = str(model or "").startswith(SONNET_55)
    if purpose != "chat" or (kw.get("tools") and not _escape_only(kw))             or not (sonnet or (_is_haiku(model) and HAIKU_THINK.get("chat") == "off")):
        return None
    off, level = False, None
    for raw in kw.get("messages") or []:
        m = _as_dict(raw)
        if m.get("role") == "tool" or m.get("tool_calls"):
            return None
        if m.get(THINK_MARK) == "off":
            off = True
        if m.get(EFFORT_MARK) in _VALID_EFFORT:
            level = m[EFFORT_MARK]
    if not off or level not in (None, "low"):
        return None
    return "low"


# ---------------------------------------------------------------- ham asistan blokları (LRU)

_LRU_MAX = 256
_ASSISTANT_BLOCKS: OrderedDict[str, dict] = OrderedDict()   # tool_call_id → {"blocks", "tools", "fp"}
_LRU_LOCK = threading.Lock()


def remember_assistant_blocks(tool_call_ids, blocks, tools=None, fingerprint: str | None = None) -> None:
    """Araç çağrısı kimliği → ham asistan içerik blokları (düşünme dahil, `to_dict()` hâliyle).

    Yanında o isteğin (çevrilmiş) araç tanımları ve sistem+araç parmak izi saklanır: araçsız son turda araçlar
    yeniden gönderilir; `between_tools` isteğinde parmak izi değiştiyse geri çağrılan düşünme blokları atılır.
    """
    ids = [i for i in (tool_call_ids or []) if i]
    if not ids:
        return
    entry = {"blocks": [dict(b) for b in blocks], "tools": [dict(t) for t in (tools or [])], "fp": fingerprint}
    with _LRU_LOCK:
        for i in ids:
            _ASSISTANT_BLOCKS[i] = entry
            _ASSISTANT_BLOCKS.move_to_end(i)
        while len(_ASSISTANT_BLOCKS) > _LRU_MAX:
            _ASSISTANT_BLOCKS.popitem(last=False)


def _recall_assistant_entry(tool_call_ids: list[str]) -> dict | None:
    """Saklı kayıt yalnız tool_use kimlik kümesi mesajdakiyle birebir aynıysa kullanılır (eksik sonuç 400 verir).

    Boş metin blokları atılır; düşünme bloklarına dokunulmaz.
    """
    if not tool_call_ids:
        return None
    with _LRU_LOCK:
        entry = _ASSISTANT_BLOCKS.get(tool_call_ids[0])
        if entry is None:
            return None
        _ASSISTANT_BLOCKS.move_to_end(tool_call_ids[0])
    used = {b.get("id") for b in entry["blocks"] if b.get("type") == "tool_use"}
    if used != set(tool_call_ids):
        return None
    out = copy.deepcopy(entry)
    out["blocks"] = [b for b in out["blocks"] if not (b.get("type") == "text" and not _has_text(b.get("text")))]
    return out


# ---------------------------------------------------------------- istek çevirisi

def _as_dict(obj: Any) -> dict:
    if isinstance(obj, dict):
        return obj
    dump = getattr(obj, "model_dump", None)
    if callable(dump):
        return dump(exclude_none=True)
    return {}


def _has_text(text: Any) -> bool:
    return isinstance(text, str) and bool(text.strip())


def _text_of(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for part in content:
        part = _as_dict(part) if not isinstance(part, str) else {"type": "text", "text": part}
        if part.get("type") == "text" and _has_text(part.get("text")):
            parts.append(part["text"])
    return "\n".join(parts)


def _image_block(url: str) -> dict | None:
    m = _DATA_URI_RE.match(url or "")
    if m:
        return {"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}}
    if str(url).startswith(("http://", "https://")):
        return {"type": "image", "source": {"type": "url", "url": url}}
    return None


def _content_blocks(content: Any) -> list[dict]:
    """OpenAI içerik (dize ya da parça listesi) → Claude blokları. Boş metin bloğu üretilmez."""
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if _has_text(content) else []
    blocks: list[dict] = []
    for part in content:
        part = _as_dict(part) if not isinstance(part, str) else {"type": "text", "text": part}
        kind = part.get("type")
        if kind == "text":
            if _has_text(part.get("text")):
                blocks.append({"type": "text", "text": part["text"]})
        elif kind == "image_url":
            ref = part.get("image_url")
            url = ref.get("url") if isinstance(ref, dict) else ref
            img = _image_block(str(url or ""))
            if img:
                blocks.append(img)
        elif kind in ("image", "document"):   # zaten Claude biçimi
            blocks.append(dict(part))
    return blocks


def _parse_args(arguments: Any) -> dict:
    """Araç girdisi her zaman JSON nesnesi olarak gider (bozuksa boş nesne)."""
    if isinstance(arguments, dict):
        return arguments
    try:
        val = json.loads(arguments or "{}")
    except (TypeError, ValueError):
        return {}
    return val if isinstance(val, dict) else {}


def _assistant_blocks(msg: dict) -> tuple[list[dict], dict | None]:
    """Asistan mesajı → (bloklar, LRU kaydı ya da None)."""
    calls = [_as_dict(tc) for tc in (msg.get("tool_calls") or [])]
    ids = [str(tc["id"]) for tc in calls if tc.get("id")]
    entry = _recall_assistant_entry(ids)
    if entry is not None:
        return entry["blocks"], entry
    blocks = _content_blocks(msg.get("content"))
    for tc in calls:
        fn = _as_dict(tc.get("function") or {})
        blocks.append({"type": "tool_use", "id": tc.get("id") or "", "name": fn.get("name") or "",
                       "input": _parse_args(fn.get("arguments"))})
    return blocks, None


def _tool_result(msg: dict) -> dict:
    block: dict = {"type": "tool_result", "tool_use_id": msg.get("tool_call_id") or ""}
    content = msg.get("content")
    if isinstance(content, str):
        if content:
            block["content"] = content
    else:
        inner = _content_blocks(content)
        if inner:
            block["content"] = inner
    if msg.get("is_error") is True or (isinstance(content, str) and _failed_text(content)):
        block["is_error"] = True   # the tool did not do its job: Claude sees a failed tool_result, not a success
    return block


def _failed_text(content: str) -> bool:
    """Our tools mark failure with the shared prefixes `core/tool_result` classifies (ARAÇ HATASI, YAPILMADI, ...)."""
    from core import tool_result

    return tool_result.classify(content).status in _FAILED_STATUSES


_FAILED_STATUSES = frozenset({"error", "blocked", "timeout", "denied"})


def _append(out: list[dict], role: str, blocks: list[dict]) -> None:
    """Ardışık aynı rol tek mesajda birleşir (ör. ardışık `tool` mesajları → tek user, çok tool_result)."""
    if out and out[-1]["role"] == role:
        out[-1]["content"].extend(blocks)
    else:
        out.append({"role": role, "content": list(blocks)})


def _convert_messages(messages: list, model: str, effort_ok: bool = False) -> tuple[list[str], list[dict], list[dict]]:
    """OpenAI mesajları → (üst düzey sistem metinleri, Claude mesajları, geri çağrılan LRU kayıtları).

    Sistem mesajı yerleşimi: 5.5 modellerinde bir `user`/tool_result turundan sonra gelen ve ya en sonda duran ya da
    ardından asistan gelen sistem mesajı `messages` içinde `role: system` olarak kalır (geçmiş önbelleği bozulmaz).
    Baştakiler ve geçersiz konumdakiler üst düzey `system`e katılır.
    Per-message effort (`_lucy_effort` on a system message, core/turn/effort.py; `effort_ok` = adaptive thinking on a
    5.5 model): rendered as that in-place system message's `output_config.effort`; when the run goes to top level or
    has no text, a content-less effort message stands at its place (accepted anywhere). The top-level effort and the
    cached prefix never change with it.
    """
    # 1) Ham sıra: (rol, yük). Boşlar atılır; ardışık sistem mesajları bir dizi olarak birlikte yerleşir.
    seq: list[tuple[str, Any]] = []
    recalled: list[dict] = []
    for raw in messages or []:
        m = _as_dict(raw)
        role = m.get("role")
        if role in ("system", "developer"):
            pieces = _pieces(m.get("content"))
            effort = m.get(EFFORT_MARK) if effort_ok and m.get(EFFORT_MARK) in _VALID_EFFORT else None
            if not pieces and effort is None:
                continue
            if not (seq and seq[-1][0] == "system"):
                seq.append(("system", {"texts": [], "effort": None}))
            seq[-1][1]["texts"].extend(pieces)
            if effort is not None:
                seq[-1][1]["effort"] = effort   # the last level of a run wins
        elif role == "tool":
            seq.append(("user", [_tool_result(m)]))
        elif role == "assistant":
            blocks, entry = _assistant_blocks(m)
            if entry is not None:
                recalled.append(entry)
            if blocks:
                seq.append(("assistant", blocks))
        else:
            blocks = _content_blocks(m.get("content"))
            if blocks:
                seq.append(("user", blocks))

    # 2) Sistem mesajlarının yeri.
    in_place = str(model or "") in MODELS_55
    system: list[str] = []
    out: list[dict] = []
    for i, (role, payload) in enumerate(seq):
        if role != "system":
            _append(out, role, payload)
            continue
        nxt = seq[i + 1][0] if i + 1 < len(seq) else None
        pieces, effort = payload["texts"], payload["effort"]
        texts = [t for t, _ttl in pieces]
        valid = in_place and i > 0 and seq[i - 1][0] == "user" and nxt in (None, "assistant")
        if valid and texts:   # konuşma içi sistem mesajı sistemden sonra gelemez: dizi tek mesaj olur
            if any(ttl for _t, ttl in pieces):   # a cache breakpoint inside it (slow part | volatile part): blocks
                content: Any = [{"type": "text", "text": t, **({"cache_control": _cache_control(ttl)} if ttl else {})}
                                for t, ttl in pieces]
            else:
                content = "\n\n".join(texts)
            msg: dict = {"role": "system", "content": content}
            if effort:
                msg["output_config"] = {"effort": effort}
            out.append(msg)
            continue
        system.extend(_Cached(t, ttl) if ttl else t for t, ttl in pieces)  # üst düzeyde ayrı bloklar: ilk (statik, önbellekli) blok dinamik içerikle karışmaz
        if effort and out:    # an effort-only message is accepted anywhere (never first: the first is a user turn)
            out.append({"role": "system", "content": [], "output_config": {"effort": effort}})

    if not out or out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": CONTINUE_TEXT}]})
    if out[-1]["role"] == "assistant":   # prefill bu modellerde 400 verir
        out.append({"role": "user", "content": [{"type": "text", "text": CONTINUE_TEXT}]})
    return system, out, recalled


def _convert_tools(tools: Any) -> list[dict]:
    out: list[dict] = []
    for raw in tools or []:
        t = _as_dict(raw)
        if t.get("type") == "function" and isinstance(t.get("function"), dict):
            fn = t["function"]
            d: dict = {"name": fn.get("name") or "",
                       "input_schema": fn.get("parameters") or {"type": "object", "properties": {}}}
            if fn.get("description"):
                d["description"] = fn["description"]
            if fn.get("strict") is True:
                d["strict"] = True
            out.append(d)
        elif t.get("name") and ("input_schema" in t or t.get("type")):   # zaten Claude biçimi
            out.append(dict(t))
    return _mark_last_cached(out)


# ---- cache TTL per purpose, from the REAL gaps between that purpose's calls (slice 6d)
# A cache entry is refreshed by every read, so a 5 m entry lives while consecutive calls are < ~5 m apart and a 1 h one
# while they are < ~1 h apart. Per re-sent prefix token: not caching = 1.0; 5 m = 0.1 on a hit / 1.25 on a miss (the
# write); 1 h = 0.1 / 2.0. The cheapest of the three wins — a purpose called a few times a day (the red-line judge,
# critics) pays nothing for a cache it never reads; one called in bursts keeps a 5 m entry; one called every few
# minutes to an hour keeps the 1 h one. No history yet -> 5 m (the cheap write).
_CALL_T: dict[str, list[float]] = {}
_TTL_MIN_GAPS = 3


def note_call(purpose: str, now: float | None = None) -> None:
    t = time.time() if now is None else float(now)
    ts = _CALL_T.setdefault(str(purpose), [])
    ts.append(t)
    del ts[:-20]


def purpose_ttl(purpose: str) -> str:
    """"" (no breakpoint) / "5m" / "1h" for the stable prefix of this purpose's requests."""
    ts = _CALL_T.get(str(purpose)) or []
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    if len(gaps) < _TTL_MIN_GAPS:
        return "5m"
    p5 = sum(1 for g in gaps if g <= 285.0) / len(gaps)
    p60 = sum(1 for g in gaps if g <= 3500.0) / len(gaps)
    e5 = 0.1 * p5 + 1.25 * (1.0 - p5)
    e1 = 0.1 * p60 + 2.0 * (1.0 - p60)
    if min(e5, e1) >= 1.0:
        return ""
    return "5m" if e5 <= e1 else "1h"


def _cache_control(ttl: str) -> dict:
    return dict(_EPHEMERAL_1H) if ttl == "1h" else dict(_EPHEMERAL)


def _not_longer(ttl: str, prefix_ttl: str) -> str:
    """A segment's TTL never outlives the prefix before it (the API wants 1 h breakpoints first)."""
    return "5m" if ttl == "1h" and prefix_ttl != "1h" else ttl


def _set_prefix_ttl(tools: list[dict], ttl: str) -> None:
    """The tool list's breakpoint follows the purpose's TTL (none when this purpose is not worth caching)."""
    if tools:
        if ttl:
            tools[-1] = {**tools[-1], "cache_control": _cache_control(ttl)}
        else:
            tools[-1] = {k: v for k, v in tools[-1].items() if k != "cache_control"}


def _mark_last_cached(tools: list[dict]) -> list[dict]:
    if tools:
        tools[-1] = {**tools[-1], "cache_control": dict(_EPHEMERAL_1H)}
    return tools


def _mark_history_cached(messages: list[dict]) -> None:
    """Breakpoint at the end of the stable history: the last non-system message's last block. The volatile dynamic
    block (time, mood, memory, screen) is an in-place `role: system` message after it, so next turn's request reads
    everything up to here from cache instead of re-billing the whole history."""
    for msg in reversed(messages):
        if msg["role"] == "system":
            continue
        c = msg["content"]
        if isinstance(c, str):
            msg["content"] = c = [{"type": "text", "text": c}]
        if c and isinstance(c[-1], dict) and c[-1].get("type") not in _THINKING_TYPES:
            c[-1] = {**c[-1], "cache_control": dict(_EPHEMERAL)}
        return


def _mark_dynamic_cached(messages: list[dict]) -> None:
    """First request of a tool turn: the volatile block (~4.5k tokens: time, mood, memory, screen) sits right after the
    user turn, and the next round of the same turn re-sends it unchanged in front of its tool exchange. Without a
    breakpoint here round 1 bills it uncached (1x) and round 2 WRITES it (1.25x) for round 3 to read; with one, round 1
    writes it (1.25x) and round 2 already reads it (0.1x). The history breakpoint on the user turn stays: the NEXT turn
    reads up to there (the volatile block is never part of a next turn's prefix). Only a block that directly follows a
    plain user turn, and only when a tool turn is worth it: a single answer would pay the 0.25x extra for no read."""
    if len(messages) < 2 or messages[-1]["role"] != "system" or messages[-2]["role"] != "user":
        return
    prev = messages[-2]["content"]
    if isinstance(prev, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in prev):
        return
    last = messages[-1]
    c = last["content"]
    if isinstance(c, str):
        if not c.strip():
            return
        last["content"] = c = [{"type": "text", "text": c}]
    if isinstance(c, list) and c and isinstance(c[-1], dict) and c[-1].get("type") == "text":
        c[-1] = {**c[-1], "cache_control": dict(_EPHEMERAL)}


MAX_BREAKPOINTS = 4   # the API's limit on cache_control blocks in one request (docs: prompt-caching, API reference)


def _breakpoints(req: dict) -> list[tuple[str, list, int]]:
    """Every cache breakpoint of a built request in PREFIX order (tools -> system -> messages) as (kind, list, index)."""
    slots: list[tuple[str, list, int]] = []
    for i, t in enumerate(req.get("tools") or []):
        if isinstance(t, dict) and "cache_control" in t:
            slots.append(("tool", req["tools"], i))
    for i, b in enumerate(req.get("system") or []):
        if isinstance(b, dict) and "cache_control" in b:
            slots.append(("system", req["system"], i))
    for m in req.get("messages") or []:
        c = m.get("content")
        if isinstance(c, list):
            for i, b in enumerate(c):
                if isinstance(b, dict) and "cache_control" in b:
                    slots.append(("message", c, i))
    return slots


def _limit_breakpoints(req: dict) -> None:
    """At most MAX_BREAKPOINTS cache_control blocks (a fifth is a 400 that fails the whole turn). Over the limit the
    cheapest read points go first: an earlier system breakpoint (identity, when the marks segment has its own; a change
    there still falls back to the tools breakpoint), then the earliest message one."""
    slots = _breakpoints(req)
    while len(slots) > MAX_BREAKPOINTS:
        sys_slots = [s for s in slots if s[0] == "system"]
        msg_slots = [s for s in slots if s[0] == "message"]
        if len(sys_slots) > 1:
            victim = sys_slots[0]
        elif len(msg_slots) > 1:
            victim = msg_slots[0]
        else:
            victim = slots[0]
        _kind, holder, i = victim
        holder[i] = {k: v for k, v in holder[i].items() if k != "cache_control"}
        slots = _breakpoints(req)


def _append_tail(messages: list[dict], text: str) -> None:
    """Put `text` as the last thing the model reads: into the final in-place system message, else a new one after the
    final user turn (a system message may follow a user turn when it is the last entry). Never after an assistant turn
    or a tool round, and never into the cached history."""
    if not text or not messages:
        return
    last = messages[-1]
    if last["role"] == "system":
        c = last["content"]
        if isinstance(c, list):
            if c or "output_config" not in last:
                c.append({"type": "text", "text": text})
                return
        elif isinstance(c, str):
            last["content"] = c + "\n\n" + text
            return
        last["content"] = text   # an effort-only message (empty content): it now carries the text too
        return
    if last["role"] == "user" and not any(isinstance(b, dict) and b.get("type") == "tool_result"
                                          for b in (last["content"] if isinstance(last["content"], list) else [])):
        messages.append({"role": "system", "content": text})


def _tool_uses(messages: list[dict]) -> list[dict]:
    return [b for m in messages if m["role"] == "assistant" and isinstance(m["content"], list)
            for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]


def _tools_for_history(messages: list[dict], recalled: list[dict]) -> list[dict]:
    """Araçsız istekte geçmişte tool_use varsa Claude araç tanımı ister: hatırlananı, yoksa adlardan kurulanı ver."""
    for entry in reversed(recalled):
        if entry.get("tools"):
            return [dict(t) for t in entry["tools"]]
    names: list[str] = []
    for b in _tool_uses(messages):
        if b.get("name") and b["name"] not in names:
            names.append(b["name"])
    return _mark_last_cached([{"name": n, "input_schema": {"type": "object", "properties": {}}} for n in names])


def _tool_betas(tools: list[dict]) -> list[str]:
    """Betas an Anthropic-defined tool in the final list needs (the computer tool), in list order, no duplicates."""
    out: list[str] = []
    for t in tools or []:
        beta = TOOL_BETAS.get(str(t.get("type") or "")) if isinstance(t, dict) else None
        if beta and beta not in out:
            out.append(beta)
    return out


def _fingerprint(system_blocks: list[dict], tools: list[dict]) -> str:
    raw = json.dumps({"system": system_blocks, "tools": tools}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _tool_choice(choice: Any, parallel: Any) -> dict:
    kind = choice.get("type") if isinstance(choice, dict) else choice
    if kind == "none":
        return {"type": "none"}
    out: dict = {"type": "auto"}   # required / any / belirli araç → auto (zorlama bu modellerde 400)
    if parallel is False:
        out["disable_parallel_tool_use"] = True
    return out


def _timeout(value: Any) -> Any:
    """Sayı, httpx2.Timeout ya da openai'nin httpx.Timeout'u → anthropic'in kabul ettiği biçim."""
    if value is None:
        return None
    if isinstance(value, httpx2.Timeout):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    names = ("connect", "read", "write", "pool")
    if all(hasattr(value, n) for n in names):
        return httpx2.Timeout(**{n: getattr(value, n) for n in names})
    return None


def _collapse_single_text(messages: list[dict]) -> None:
    for msg in messages:
        c = msg["content"]
        if isinstance(c, list) and len(c) == 1 and set(c[0]) == {"type", "text"} and c[0]["type"] == "text":
            msg["content"] = c[0]["text"]


def _build_request(kw: dict, stream: bool) -> tuple[dict, bool, dict]:
    """OpenAI kwargs → (anthropic istek kwargs, JSON kipi, hatırlama bağlamı {tools, fp})."""
    kw = dict(kw)
    purpose = kw.pop("_lucy_purpose", None) or _FALLBACK_PURPOSE
    no_dyn_cache = bool(kw.pop("_lucy_no_dyn_cache", False))
    model = kw.get("model") or SONNET_55
    prof = profile_for(purpose, model)
    quiet = _think_off_effort(kw, model, purpose)
    if quiet is not None:   # spoken chat stream, thinking off (Sonnet 5.5 `between_tools`; no other field, no per-message effort)
        prof = ({"thinking": {"type": "disabled"}, "effort": quiet} if _is_haiku(model)
                else {"thinking": {"type": "between_tools"}, "effort": quiet})
    shape = _shape_for(model)
    if shape is not None:
        prof = _shaped_profile(prof, shape, purpose)
    adaptive = prof["thinking"]["type"] in ("adaptive", "enabled")
    system, messages, recalled = _convert_messages(kw.get("messages") or [], model,
                                                   effort_ok=adaptive and str(model) in MODELS_55)
    if HAIKU_TAIL and _is_haiku(model) and not kw.get("tools") and not _tool_uses(messages):
        try:
            from core.prompt_tail import tail_for
            _append_tail(messages, tail_for(purpose))   # spoken paths only; "" for everything else
        except ImportError:
            pass
    default_max = DEFAULT_STREAM_MAX_TOKENS if stream else DEFAULT_MAX_TOKENS
    max_tokens = int(kw.get("max_tokens") or kw.get("max_completion_tokens") or default_max)
    if adaptive:   # düşünme her zaman açık: küçük bütçeyi (critic 420, recovery 380) düşünme yer
        max_tokens = max(max_tokens, default_max)
    req: dict = {"model": model, "max_tokens": max_tokens, "messages": messages}
    if shape is None:   # first-party betas and the server-side fallback exist only there
        req["betas"] = list(BETAS) + ([MID_EFFORT_BETA] if any("output_config" in m for m in messages) else [])
        req["fallbacks"] = "default"
    elif shape.get("version"):
        req["extra_body"] = {"anthropic_version": shape["version"]}
    output_config: dict = {"effort": prof["effort"]} if prof.get("effort") else {}
    json_mode = False
    rf = kw.get("response_format")
    if not isinstance(rf, dict):
        rf = {}
    rf_type = rf.get("type")
    if rf_type == "json_object":
        json_mode = True
        system.append(JSON_INSTRUCTION)
    elif rf_type == "json_schema":
        json_mode = True
        schema = (rf.get("json_schema") or {}).get("schema")
        if isinstance(schema, dict):
            output_config["format"] = {"type": "json_schema", "schema": schema}
    # The TTL is learned per PURPOSE, from every request of it (chat lane and tool lane together). Measured on Eray's
    # 2026-11-29/30 call times (cachecost slice): keying the history per cache line (chat vs tool) cost 11% MORE than
    # this: the chat calls between tool turns are the evidence that he is present and a tool turn is likely soon.
    note_call(purpose)
    prefix_ttl = purpose_ttl(purpose)
    sys_blocks: list[dict] = [{"type": "text", "text": s} for s in system]
    for b, s_ in zip(sys_blocks, system):
        if isinstance(s_, _Cached):   # a stable-but-slower segment after the prefix (marks, slow sections)
            b["cache_control"] = _cache_control(_not_longer(s_.ttl, prefix_ttl))
    for m in messages:   # in-place segments follow the same rule: a 1 h breakpoint may not come after a 5 m one
        if isinstance(m.get("content"), list):
            for blk in m["content"]:
                cc = blk.get("cache_control") if isinstance(blk, dict) else None
                if isinstance(cc, dict) and cc.get("ttl") == "1h" and prefix_ttl != "1h":
                    blk["cache_control"] = dict(_EPHEMERAL)
    if sys_blocks:
        if prefix_ttl:
            sys_blocks[0]["cache_control"] = _cache_control(prefix_ttl)
        req["system"] = sys_blocks
    escape = _escape_only(kw)   # chat lane + its one escape tool: cached and billed like the plain chat stream it is
    tools = _convert_tools(kw.get("tools"))
    if tools:
        if escape:
            # The system block's breakpoint already covers the (one-tool, static) list in front of it: a breakpoint of its
            # own would only spend one of the four slots.
            tools[-1] = {k: v for k, v in tools[-1].items() if k != "cache_control"}
        else:
            _set_prefix_ttl(tools, prefix_ttl)
        req["tool_choice"] = _tool_choice(kw.get("tool_choice"), kw.get("parallel_tool_calls"))
    elif _tool_uses(messages):
        tools = _tools_for_history(messages, recalled)
        _set_prefix_ttl(tools, prefix_ttl)
        req["tool_choice"] = {"type": "none"}
    if tools:
        req["tools"] = tools
        tool_betas = _tool_betas(tools)
        if tool_betas:
            req["betas"] = list(dict.fromkeys([*(req.get("betas") or []), *tool_betas]))
    fp = _fingerprint(sys_blocks, tools)
    if not adaptive:
        # between_tools block_binding almaz: istem öneki değiştiyse eski düşünme blokları 400 verir → at.
        stale = {id(b) for e in recalled if e.get("fp") != fp for b in e["blocks"] if b.get("type") in _THINKING_TYPES}
        if stale:
            for m in messages:
                if m["role"] == "assistant" and isinstance(m["content"], list):
                    m["content"] = [b for b in m["content"] if id(b) not in stale]
    # The history breakpoint pays only where a later request re-sends this prefix: a conversation (an assistant turn
    # in the history) or a tool loop. A single-shot request (understand, live, the judge, her life loop, critic...)
    # ends in its own volatile turn: writing it to cache cost 1.25x and was never read (2026-11-29: understand wrote
    # ~3.9k tokens per call, live ~1.2k). Its stable system prefix keeps its own 1 h breakpoint.
    # A request that marks its own fresh user message `NOCACHE_MARK` (the play call: history + frame change every step, the
    # next request's prefix never contains them) is not written either; its stable system / tool prefix keeps its own.
    no_hist = any(_as_dict(m).get(NOCACHE_MARK) is True for m in (kw.get("messages") or []) if m is not None)
    if not no_hist and ((tools and not escape) or any(m["role"] == "assistant" for m in messages)):
        _mark_history_cached(messages)
    if DYN_BREAKPOINT and not no_dyn_cache and kw.get("tools") and not escape and req.get("tool_choice", {}).get("type") == "auto":
        _mark_dynamic_cached(messages)   # a tool turn's first round: its volatile block is read by round 2
    _collapse_single_text(messages)
    _limit_breakpoints(req)
    req["thinking"] = prof["thinking"]
    if output_config:
        req["output_config"] = output_config
    stop = kw.get("stop")
    if stop:
        req["stop_sequences"] = [stop] if isinstance(stop, str) else list(stop)
    timeout = _timeout(kw.get("timeout"))
    if timeout is not None:
        req["timeout"] = timeout
    return req, json_mode, {"tools": tools, "fp": fp}


# ---------------------------------------------------------------- cevap çevirisi

def _strip_fence(text: str) -> str:
    m = _FENCE_RE.match(text or "")
    return m.group(1).strip() if m else text


def _usage(u: Any) -> dict | None:
    if u is None:
        return None
    inp = int(getattr(u, "input_tokens", 0) or 0)
    read = int(getattr(u, "cache_read_input_tokens", 0) or 0)
    created = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
    out = int(getattr(u, "output_tokens", 0) or 0)
    cc = getattr(u, "cache_creation", None)
    w1h = min(int(getattr(cc, "ephemeral_1h_input_tokens", 0) or 0), created) if cc is not None else 0
    prompt = inp + read + created
    details = getattr(u, "output_tokens_details", None)   # thinking tokens are inside output_tokens (latency, 6e)
    think = int(getattr(details, "thinking_tokens", 0) or 0)
    return {"prompt_tokens": prompt, "completion_tokens": out, "total_tokens": prompt + out,
            "prompt_cache_hit_tokens": read, "thinking_tokens": think,
            # cache writes are billed above the input price: 5 m = 1.25x, 1 h = 2x (see llm_gateway._record_cost)
            "cache_write_5m_tokens": created - w1h, "cache_write_1h_tokens": w1h}


def _after_fallback(blocks: list) -> list:
    """Yanıt ortasında yedek model devraldıysa son `fallback` bloğunda kes: ondan önceki düşünme ve tool_use
    bloklarını (reddeden modelin) at; `fallback` bloğu yerinde kalır."""
    last = max((i for i, b in enumerate(blocks) if b.type == "fallback"), default=-1)
    if last < 0:
        return list(blocks)
    return [b for b in blocks[:last] if b.type not in (*_THINKING_TYPES, "tool_use")] + list(blocks[last:])


def _tool_calls_of(blocks: list) -> list[dict]:
    calls = []
    for b in blocks:
        if b.type == "tool_use":
            args = b.input if isinstance(b.input, dict) else {}
            calls.append({"id": b.id, "type": "function",
                          "function": {"name": b.name, "arguments": json.dumps(args, ensure_ascii=False)}})
    return calls


def _remember(blocks: list, calls: list[dict], ctx: dict) -> None:
    remember_assistant_blocks([c["id"] for c in calls], [b.to_dict(mode="json") for b in blocks],
                              tools=ctx.get("tools"), fingerprint=ctx.get("fp"))


def _tool_turn(message: Any, ctx: dict) -> tuple[list[dict] | None, str]:
    """Son mesajdan (yedek kesiminden sonra) araç çağrıları + finish_reason; araç turunu LRU'ya yazar."""
    stop = message.stop_reason
    finish = _FINISH.get(stop or "", "stop")
    if stop != "tool_use":
        return None, finish
    blocks = _after_fallback(message.content)
    calls = _tool_calls_of(blocks)
    if not calls:
        return None, "stop"
    _remember(blocks, calls, ctx)
    return calls, finish


def _to_completion(message: Any, json_mode: bool, ctx: dict) -> ChatCompletion:
    text = "".join(b.text for b in message.content if b.type == "text")
    tool_calls, finish = _tool_turn(message, ctx)
    if message.stop_reason == "refusal":
        text = ""
    if json_mode:
        text = _strip_fence(text)
    return ChatCompletion.model_validate({
        "id": message.id, "object": "chat.completion", "created": int(time.time()), "model": message.model,
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": {"role": "assistant", "content": text, "tool_calls": tool_calls}}],
        "usage": _usage(message.usage),
    })


class _ChunkMaker:
    def __init__(self, model: str):
        self.id = "chatcmpl-claude"
        self.model = model
        self.created = int(time.time())

    def make(self, delta: dict | None = None, finish: str | None = None, usage: dict | None = None,
             empty: bool = False) -> ChatCompletionChunk:
        choices = [] if empty else [{"index": 0, "delta": delta or {}, "finish_reason": finish}]
        return ChatCompletionChunk.model_validate({
            "id": self.id, "object": "chat.completion.chunk", "created": self.created, "model": self.model,
            "choices": choices, "usage": usage,
        })


def _iter_stream(stream: Any, model: str, ctx: dict) -> Generator[ChatCompletionChunk, None, None]:
    """Claude SSE olayları → OpenAI chunk'ları. Son chunk `choices=[]` + `usage` taşır.

    Metin anında akar. Araç çağrıları akış sonunda (son mesajdan, yedek kesimi uygulanarak) tek parça hâlinde
    verilir: yanıt ortasında yedek model devralırsa reddeden modelin tool_use'u hiç yüzeye çıkmaz.
    """
    mk = _ChunkMaker(model)
    for event in stream:
        et = event.type
        if et == "message_start":
            mk.id, mk.model = event.message.id, event.message.model
        elif et == "content_block_delta":
            d = event.delta
            if d.type == "text_delta" and d.text:
                yield mk.make({"content": d.text})
            elif d.type in ("thinking_delta", "signature_delta"):
                yield mk.make({})   # heartbeat while she thinks: the caller can cut a stream nobody will hear
        elif et == "content_block_start" and getattr(event.content_block, "type", "") in _THINKING_TYPES:
            yield mk.make({})
    final = stream.get_final_message()
    calls, finish = _tool_turn(final, ctx)
    for n, call in enumerate(calls or []):
        yield mk.make({"tool_calls": [{"index": n, **call}]})
    yield mk.make({}, finish=finish)
    yield mk.make(usage=_usage(final.usage), empty=True)


class _ClaudeStream:
    """Akış yineleyicisi: bitince, hata verince, `close()` ile ya da bırakılınca SDK akışını kapatır."""

    def __init__(self, manager: Any, stream: Any, model: str, ctx: dict):
        self._manager = manager
        self._stream = stream
        self._closed = False
        self._gen = _iter_stream(stream, model, ctx)

    def partial_usage(self) -> dict | None:
        """Usage of a stream that is closed before its end (a discarded speculative chat stream, a barge-in). The API
        bills the whole prompt and the output generated so far, but the final usage chunk never comes; `message_start`
        already carried the prompt side (input / cache read / cache write), the SDK keeps it in the running snapshot."""
        try:
            snap = getattr(self._stream, "current_message_snapshot", None)
            return _usage(getattr(snap, "usage", None))
        except Exception:  # noqa: BLE001 — accounting only
            return None

    def __iter__(self) -> "_ClaudeStream":
        return self

    def __next__(self) -> ChatCompletionChunk:
        if self._closed:
            raise StopIteration
        ok = False
        try:
            item = next(self._gen)
            ok = True
            return item
        finally:
            if not ok:
                self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._gen.close()
        finally:
            self._manager.__exit__(None, None, None)

    def __enter__(self) -> "_ClaudeStream":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __del__(self) -> None:
        if getattr(self, "_manager", None) is not None:
            self.close()


# ---------------------------------------------------------------- OpenAI yüzü

class _Completions:
    def __init__(self, owner: "AnthropicChatAdapter"):
        self._owner = owner

    def create(self, **kw):
        return self._owner._create(**kw)


class _Chat:
    def __init__(self, owner: "AnthropicChatAdapter"):
        self.completions = _Completions(owner)


class AnthropicChatAdapter:
    """OpenAI istemcisi gibi davranan Claude istemcisi: `adapter.chat.completions.create(**kw)`.

    `_lucy_purpose` özel anahtarı düşünme/effort profilini seçer ve istekten çıkarılır. `stream=True` OpenAI chunk
    yineleyicisi döner; HTTP hatası (ör. 429) OpenAI istemcisindeki gibi `create` anında yükselir.
    """

    def __init__(self, api_key: str, base_url: str | None = None, client: anthropic.Anthropic | None = None):
        # max_retries=0: tekrar denemeyi ağ geçidi yapar (anahtar soğuması + sıradaki sağlayıcı).
        # A key that is not scoped to a workspace needs the workspace named on every request (Eray's key, 2026-11-28).
        ws = (os.getenv("ANTHROPIC_WORKSPACE_ID") or "").strip()
        self.client = client or anthropic.Anthropic(
            api_key=api_key, base_url=base_url, max_retries=0,
            default_headers={"anthropic-workspace-id": ws} if ws else None)
        self.chat = _Chat(self)

    def _create(self, **kw):
        stream = bool(kw.pop("stream", False))
        req, json_mode, ctx = _build_request(kw, stream)
        if not stream:
            return _to_completion(self.client.beta.messages.create(**req), json_mode, ctx)
        manager = self.client.beta.messages.stream(**req)
        s = manager.__enter__()
        return _ClaudeStream(manager, s, req["model"], ctx)
