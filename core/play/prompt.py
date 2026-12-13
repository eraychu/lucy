"""The lean play prompt (design s.2 "Decide"): pure builder, no I/O, no model call.

Layout (cache-friendly, stable first):
  message 0, role system, two text parts:
    part A  identity core + the play facts + (hard limits)    -> cache breakpoint "1h"
    part B  her own notes for this exe (already bounded)      -> cache breakpoint "5m"  (omitted when she has none)
  message 1, role user (fresh every step): rolling history, the step facts, then the frame as an `image_url` part. It carries
    `NOCACHE_MARK`: its history + frame change every step and never recur in a later prefix, so the provider writes no
    history breakpoint for it (a cache write nobody reads costs 1.25x); the two system parts above stay cached.
The gateway turns a text part carrying `_lucy_cache` into a cache breakpoint (`anthropic_provider.CACHE_MARK`); a
second system message is hoisted into the top-level system blocks, so both parts stay in the cached prefix.

Her runtime text, so Turkish. It states facts and her own notes; it does not give per-game or per-genre instructions,
canned lines or moves (ADR-073). The two red lines are named for what they are: hard limits.
"""
from __future__ import annotations

import base64
import json
import math
from typing import Sequence

CACHE_MARK = "_lucy_cache"   # same literal as core.llm.providers.anthropic_provider.CACHE_MARK (kept local: no SDK import)
NOCACHE_MARK = "_lucy_nocache"   # same literal as anthropic_provider.NOCACHE_MARK: no history breakpoint for this request
CHARS_PER_TOKEN = 3.0        # engineering estimate for Turkish text (budgeting only, never billing)
ARG_MAX = 200                # characters of one hand's arguments kept in the history line

PLAY_FACTS = (
    "Eray sana bir oyunu devretti. Aşağıda göreceğin kare oyun penceresinin kendisidir. Her adımda bir kare görürsün ve "
    "tek bir el çağrısı yaparsın; çağrının sonucu sonraki adımın geçmişinde görünür.\n"
    "Koordinatlar: x,y gördüğün karenin pikselidir (sol üst 0,0); karedeki konumdan masaüstü konumuna çeviriyi sistem yapar.\n"
    "Ellerin: input_sequence, press_keys, mouse, type_text (girdi elleri); bak (karenin bir bölgesini kendi çözünürlüğünde "
    "göster); bekle (süre ya da ekranda hareket olana kadar); oyun_notu (bu oyun için kendi sayfana yaz); soyle (Eray'a "
    "bir şey söyle); birak (oturumu bitir). Her çağrıya `_gerekce` alanında o adımdaki niyetini kısaca yaz; geçmişte görünür.\n"
    "Sert sınırlar: geri dönüşsüz yıkım ve gerçek para. Oyun içi mağaza ya da satın alma yüzeyi sana ait değildir; ona "
    "basılmaz. Çekirdek hile korumalı bir oyun açıkken hiçbir pencereye girdi gönderilmez.\n"
    "Birçok oyun Esc ya da Pause ile durur; denemek ve sonucunu notuna yazmak senin kararındır. "
    "Eray fiziksel olarak klavye ya da fareye dokunursa gönderilen girdi durur; sonrası senin kararındır.\n"
    "Notların senin sayfandır; oraya yalnız sen yazarsın."
)


def est_tokens(text: str) -> int:
    return int(math.ceil(len(text or "") / CHARS_PER_TOKEN))


def _short(v: object, limit: int) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str)
    s = " ".join(str(s).split())
    return s if len(s) <= limit else s[: max(0, limit - 1)] + "…"


def history_line(e: dict) -> str:
    """One history entry as text. Keys: n (step number), intent, hand, args (dict), result (facts only)."""
    n = e.get("n")
    head = f"Adım {n}" if n is not None else "Adım"
    parts = [f"{head}:"]
    if e.get("intent"):
        parts.append(f"niyet: {_short(e['intent'], 300)}")
    hand = str(e.get("hand") or "")
    if hand:
        args = e.get("args")
        parts.append(f"el: {hand}" + (f" {_short(args, ARG_MAX)}" if args else ""))
    if e.get("result"):
        parts.append(f"sonuç: {_short(e['result'], 700)}")
    if e.get("win"):
        parts.append(f"sonra pencere: {_short(e['win'], 80)}")   # what the window did between this step's look and the next
    return " | ".join(parts)


def trim_history(entries: Sequence[dict], budget: int) -> list[dict]:
    """Keep the newest entries that fit `budget` tokens, oldest dropped first. The newest entry always stays (its result
    is cut when it alone is over budget)."""
    kept: list[dict] = []
    used = 0
    for e in reversed(list(entries or [])):
        cost = est_tokens(history_line(e)) + 1
        if kept and used + cost > budget:
            break
        if not kept and cost > budget:
            e = {**e, "result": _short(e.get("result") or "", max(40, int(budget * CHARS_PER_TOKEN) // 3))}
            cost = est_tokens(history_line(e)) + 1
        kept.append(e)
        used += cost
    kept.reverse()
    return kept


def image_part(frame: object) -> dict | None:
    """The frame as an `image_url` part (data URI), or None when `frame` is a fact string / has no picture."""
    jpeg = getattr(frame, "jpeg", None)
    if not jpeg:
        return None
    b64 = base64.b64encode(jpeg).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def build(identity: str, notes: str, history: Sequence[dict], facts: Sequence[str], frame: object, *,
          history_budget: int | None = None, notes_fact: str = "") -> list[dict]:
    """Messages for one decide call. `identity`: her core text; `notes`: her page for this exe, already bounded (empty =
    none); `history`: step entries (see `history_line`); `facts`: finished Turkish fact lines (screen, last step length,
    cost, Eray's words, his hand, presence, anti-cheat); `frame`: a `core.play.frame.Frame`, or a fact string when the
    frame could not be taken. The caller's facts are copied unchanged."""
    if history_budget is None:
        from core import config

        history_budget = int(config.get("play.history_tokens"))
    system_a = [str(identity or "").strip(), PLAY_FACTS]
    parts = [{"type": "text", "text": "\n\n".join(s for s in system_a if s), CACHE_MARK: "1h"}]
    if (notes or "").strip():
        parts.append({"type": "text", "text": "Bu oyun için kendi notların:\n" + notes.strip(), CACHE_MARK: "5m"})
    kept = trim_history(history, history_budget)
    dropped = len(history or []) - len(kept)
    lines: list[str] = []
    if dropped > 0:
        lines.append(f"(Daha eski {dropped} adım geçmişten düştü.)")
    lines.extend(history_line(e) for e in kept)
    block = ["Geçmiş:\n" + "\n".join(lines)] if lines else ["Geçmiş: henüz adım yok."]
    fact_lines = [str(f) for f in (facts or []) if str(f).strip()]
    if notes_fact:
        fact_lines.append(str(notes_fact))
    pic = image_part(frame)
    if pic is not None:
        fact_lines.append(f"Kare: {getattr(frame, 'width', '?')}x{getattr(frame, 'height', '?')} piksel; koordinatlar bu karenindir.")
    elif isinstance(frame, str) and frame.strip():
        fact_lines.append(frame.strip())
    if fact_lines:
        block.append("Bu adımın olguları:\n" + "\n".join(f"- {f}" for f in fact_lines))
    content: list[dict] = [{"type": "text", "text": "\n\n".join(block)}]
    if pic is not None:
        content.append(pic)
    return [{"role": "system", "content": parts}, {"role": "user", "content": content, NOCACHE_MARK: True}]
