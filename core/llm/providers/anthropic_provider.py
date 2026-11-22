"""Anthropic (Claude) bağdaştırıcısı: OpenAI `chat.completions` biçimi ↔ Claude Messages API (resmî `anthropic` SDK).

Ağ geçidi (`core/llm_gateway.py`) ve beyin OpenAI biçiminde konuşur; bu sınıf onlara OpenAI istemcisiyle aynı yüzü
gösterir (`adapter.chat.completions.create(**kw)`) ve dönüşü gerçek `openai` tipleriyle kurar (ChatCompletion /
ChatCompletionChunk; `model_dump`, `usage.prompt_cache_hit_tokens` dahil). Tasarım: docs/superpowers/specs/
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
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Generator

import anthropic
import httpx2
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from core.jarvis_log import get_logger

log = get_logger("llm")

BETAS = ("server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01")
SONNET_55 = "claude-sonnet-5-5"
OPUS_55 = "claude-opus-5-5"
MODELS_55 = (SONNET_55, OPUS_55)   # konuşma içi `role: system` destekleyen hedef modeller
DEFAULT_MAX_TOKENS = 16000          # akışsız: SDK HTTP zaman aşımının altında kalır
DEFAULT_STREAM_MAX_TOKENS = 64000   # akışta zaman aşımı derdi yok; model kesilmesin
CONTINUE_TEXT = "(devam)"
JSON_INSTRUCTION = "Cevabın yalnız geçerli bir JSON nesnesi olsun; açıklama ya da kod çiti (```) yazma."
_EPHEMERAL = {"type": "ephemeral"}
_VALID_EFFORT = ("low", "medium", "high", "xhigh", "max")
_BETWEEN_TOOLS_MAX_EFFORT = ("low", "medium", "high")   # Sonnet 5.5: between_tools yalnız effort ≤ high
_THINKING_TYPES = ("thinking", "redacted_thinking")

# Spec'teki rol profili tablosu. Yetkili kaynak `core.model_policy.anthropic_profile` (config/agents.json →
# anthropic_profiles); o yoksa (Task 2 öncesi) ya da amacı bilmiyorsa bu tablo kullanılır.
_LOW_LATENCY = {"thinking": {"type": "between_tools"}, "effort": "low"}
_CONVERSE = {"thinking": {"type": "between_tools"}, "effort": "medium"}
_DEEP = {"thinking": {"type": "adaptive"}, "effort": "high"}
_DEFAULT_PROFILES: dict[str, dict] = {
    **{p: _LOW_LATENCY for p in ("understand", "live", "router", "observer")},
    **{p: _CONVERSE for p in ("chat", "summarize", "vision")},
    **{p: _DEEP for p in ("planner", "mission_planner", "mission_worker", "critic", "learn", "tanima", "recovery")},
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
    if kind == "between_tools" and str(model or "").startswith(SONNET_55):
        if effort not in _BETWEEN_TOOLS_MAX_EFFORT:
            effort = "high"
        return {"thinking": {"type": "between_tools"}, "effort": effort}
    return {"thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
            "effort": effort}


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
    return block


def _append(out: list[dict], role: str, blocks: list[dict]) -> None:
    """Ardışık aynı rol tek mesajda birleşir (ör. ardışık `tool` mesajları → tek user, çok tool_result)."""
    if out and out[-1]["role"] == role:
        out[-1]["content"].extend(blocks)
    else:
        out.append({"role": role, "content": list(blocks)})


def _convert_messages(messages: list, model: str) -> tuple[list[str], list[dict], list[dict]]:
    """OpenAI mesajları → (üst düzey sistem metinleri, Claude mesajları, geri çağrılan LRU kayıtları).

    Sistem mesajı yerleşimi: 5.5 modellerinde bir `user`/tool_result turundan sonra gelen ve ya en sonda duran ya da
    ardından asistan gelen sistem mesajı `messages` içinde `role: system` olarak kalır (geçmiş önbelleği bozulmaz).
    Baştakiler ve geçersiz konumdakiler üst düzey `system`e katılır.
    """
    # 1) Ham sıra: (rol, yük). Boşlar atılır; ardışık sistem mesajları bir dizi olarak birlikte yerleşir.
    seq: list[tuple[str, Any]] = []
    recalled: list[dict] = []
    for raw in messages or []:
        m = _as_dict(raw)
        role = m.get("role")
        if role in ("system", "developer"):
            text = _text_of(m.get("content"))
            if not _has_text(text):
                continue
            if seq and seq[-1][0] == "system":
                seq[-1][1].append(text)
            else:
                seq.append(("system", [text]))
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
        valid = in_place and i > 0 and seq[i - 1][0] == "user" and nxt in (None, "assistant")
        if valid:   # konuşma içi sistem mesajı sistemden sonra gelemez: dizi tek mesaj olur
            out.append({"role": "system", "content": "\n\n".join(payload)})
        else:       # üst düzeyde ayrı bloklar: ilk (statik, önbellekli) blok dinamik içerikle karışmaz
            system.extend(payload)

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


def _mark_last_cached(tools: list[dict]) -> list[dict]:
    if tools:
        tools[-1] = {**tools[-1], "cache_control": dict(_EPHEMERAL)}
    return tools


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
    model = kw.get("model") or SONNET_55
    system, messages, recalled = _convert_messages(kw.get("messages") or [], model)
    prof = profile_for(purpose, model)
    adaptive = prof["thinking"]["type"] == "adaptive"
    default_max = DEFAULT_STREAM_MAX_TOKENS if stream else DEFAULT_MAX_TOKENS
    max_tokens = int(kw.get("max_tokens") or kw.get("max_completion_tokens") or default_max)
    if adaptive:   # düşünme her zaman açık: küçük bütçeyi (critic 420, recovery 380) düşünme yer
        max_tokens = max(max_tokens, default_max)
    req: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
        "betas": list(BETAS),
        "fallbacks": "default",
        "cache_control": dict(_EPHEMERAL),
    }
    output_config: dict = {"effort": prof["effort"]}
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
    sys_blocks: list[dict] = [{"type": "text", "text": s} for s in system]
    if sys_blocks:
        sys_blocks[0]["cache_control"] = dict(_EPHEMERAL)
        req["system"] = sys_blocks
    tools = _convert_tools(kw.get("tools"))
    if tools:
        req["tool_choice"] = _tool_choice(kw.get("tool_choice"), kw.get("parallel_tool_calls"))
    elif _tool_uses(messages):
        tools = _tools_for_history(messages, recalled)
        req["tool_choice"] = {"type": "none"}
    if tools:
        req["tools"] = tools
    fp = _fingerprint(sys_blocks, tools)
    if not adaptive:
        # between_tools block_binding almaz: istem öneki değiştiyse eski düşünme blokları 400 verir → at.
        stale = {id(b) for e in recalled if e.get("fp") != fp for b in e["blocks"] if b.get("type") in _THINKING_TYPES}
        if stale:
            for m in messages:
                if m["role"] == "assistant" and isinstance(m["content"], list):
                    m["content"] = [b for b in m["content"] if id(b) not in stale]
    _collapse_single_text(messages)
    req["thinking"] = prof["thinking"]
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
    prompt = inp + read + created
    return {"prompt_tokens": prompt, "completion_tokens": out, "total_tokens": prompt + out,
            "prompt_cache_hit_tokens": read}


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
        self._closed = False
        self._gen = _iter_stream(stream, model, ctx)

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
        self.client = client or anthropic.Anthropic(api_key=api_key, base_url=base_url, max_retries=0)
        self.chat = _Chat(self)

    def _create(self, **kw):
        stream = bool(kw.pop("stream", False))
        req, json_mode, ctx = _build_request(kw, stream)
        if not stream:
            return _to_completion(self.client.beta.messages.create(**req), json_mode, ctx)
        manager = self.client.beta.messages.stream(**req)
        s = manager.__enter__()
        return _ClaudeStream(manager, s, req["model"], ctx)
