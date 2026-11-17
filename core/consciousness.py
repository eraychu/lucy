"""Tekil bilinç anlık görüntüsü — fiziksel duruş + duygu + iç ses + tekrar yasağı."""
from __future__ import annotations

import re
import threading
from collections import deque

_LOCK = threading.Lock()
_EXTRA_LINES: deque[str] = deque(maxlen=40)
_TAG_RE = re.compile(r"\[[^\]\n]{1,24}\]")
_WORD_RE = re.compile(r"[0-9a-zçğıöşü]+")


def _clean(text: str) -> str:
    t = " ".join(str(text or "").split())
    t = _TAG_RE.sub(" ", t)
    return " ".join(t.split())[:220]


def _norm(text: str) -> str:
    return _clean(text).casefold()


def _words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(_norm(text)) if len(w) > 2}


def note_line(text: str) -> None:
    t = _clean(text)
    if not t:
        return
    with _LOCK:
        if _EXTRA_LINES and _norm(_EXTRA_LINES[-1]) == _norm(t):
            return
        _EXTRA_LINES.append(t)


def _history_lines(limit: int = 40) -> list[str]:
    try:
        from memory.database import get_history

        rows = get_history(limit=max(12, limit), min_id=0)
    except Exception:
        return []
    out = []
    for item in rows:
        if str(item.get("role") or "") != "assistant":
            continue
        text = _clean(str(item.get("content") or ""))
        if not text or text.startswith("[Arka Plan Özeti]"):
            continue
        out.append(text)
    return out


def recent_lines(limit: int = 10) -> list[str]:
    """Tüm kaynaklardan son N tekil Lucy cümlesi (en eski → en yeni)."""
    merged: list[str] = []
    merged.extend(_history_lines(limit * 3))
    try:
        from core import inner_monologue

        merged.extend(inner_monologue.recent_lines(limit * 2))
    except Exception:
        pass
    try:
        from core import interaction_react

        merged.extend((interaction_react.status() or {}).get("lines") or [])
    except Exception:
        pass
    with _LOCK:
        merged.extend(list(_EXTRA_LINES))
    seen: set[str] = set()
    out: list[str] = []
    for raw in merged:
        t = _clean(raw)
        if not t:
            continue
        key = _norm(t)
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out[-max(1, int(limit)):]


def too_similar(text: str, limit: int = 10) -> bool:
    words = _words(text)
    if not words:
        return False
    for old in recent_lines(limit):
        old_words = _words(old)
        if not old_words:
            continue
        overlap = len(words & old_words) / max(1, min(len(words), len(old_words)))
        if overlap >= 0.6:
            return True
    return False


def _activity() -> dict:
    out: dict = {}
    try:
        from tools.window_state import foreground_title

        fg = foreground_title()
        if fg:
            out["foreground"] = str(fg)[:120]
    except Exception:
        pass
    try:
        from core.screen_watcher import get_screen_change_status

        ev = get_screen_change_status() or {}
        if ev.get("changed"):
            out["screen_change"] = str(ev.get("active_window") or "")[:120]
    except Exception:
        pass
    return out


def _posture_now(st: dict) -> str:
    """Duruşun tek kaynağı PostureMachine; erişilemezse self_state kaydı."""
    try:
        from core import posture

        return posture.current()
    except Exception:
        return str(st.get("pose") or "standing")


def snapshot() -> dict:
    """Salt okunur birleşik durum. LLM/disk yok."""
    try:
        from core import self_state

        st = self_state.get() or {}
    except Exception:
        st = {}
    try:
        from core import mood

        label = str(mood.label())
        axes = dict(mood.emotion_axes() or {})
        mood_line = str(mood.prompt_line())
    except Exception:
        label, axes, mood_line = "neutral", {}, ""
    try:
        from core import inner_monologue

        inner_status = inner_monologue.status() or {}
    except Exception:
        inner_status = {}
    try:
        from core import interaction_react

        interaction_status = interaction_react.status() or {}
    except Exception:
        interaction_status = {}
    return {
        "pose": _posture_now(st),
        "emotion": str(st.get("emotion") or label),
        "label": label,
        "axes": axes,
        "mood_line": mood_line,
        "affection": st.get("affection"),
        "annoyance": st.get("annoyance"),
        "mood": st.get("mood"),
        "physical": st.get("physical") or {},
        "ledge": st.get("ledge") or {},
        "last_contacts": st.get("last_contacts") or [],
        "last_actions": st.get("last_actions") or [],
        "completed_tasks": st.get("completed_tasks") or [],
        "inner_lines": list(inner_status.get("lines") or [])[-3:],
        "inner_last_at": inner_status.get("last_at") or 0.0,
        "interaction_lines": list(interaction_status.get("lines") or [])[-3:],
        "recent_lines": recent_lines(10),
        "activity": _activity(),
    }


def prompt_block() -> str:
    """Sohbet sistem bağlamına eklenecek tek parça bilinç bloğu."""
    d = snapshot()
    phys = d.get("physical") or {}
    ledge = d.get("ledge") or {}
    lines = [
        "## LUCY BİLİNÇ ANLIK GÖRÜNTÜSÜ (tek doğru kaynak)",
        f"- Beden: duruş={d.get('pose')} | duygu={d.get('emotion')} | "
        f"headpat={phys.get('headpats', 0)} poke={phys.get('pokes', 0)} shake={phys.get('shakes', 0)}",
    ]
    if ledge.get("title"):
        lines.append(f"- Oturduğu pencere kenarı: {ledge.get('title')} (top={ledge.get('top')})")
    if d.get("mood_line"):
        lines.append(str(d["mood_line"]))
    inner = " / ".join(d.get("inner_lines") or []) or "yok"
    lines.append(f"- Son iç seslerin: {inner}")
    recent = " / ".join(d.get("recent_lines") or []) or "yok"
    lines.append(f"- Son 10 cümlen (BUNLARI ASLA TEKRAR ETME): {recent}")
    if d.get("activity"):
        lines.append(f"- Ortam: {d['activity']}")
    try:
        from core import self_state

        snippet = self_state.snippet()
        if snippet:
            lines.append(snippet)
    except Exception:
        pass
    return "\n".join(lines)[:2400]


def inner_voice_context(kind: str, region: str = "", intensity: float = 0.5,
                        extra: str = "") -> tuple[str, str]:
    """Fiziksel temas/spontan an için kısa iç ses istemi (router/critic yok)."""
    d = snapshot()
    recent = " / ".join(d.get("recent_lines") or []) or "yok"
    event_tr = {
        "headpat": "Eray başını okşadı",
        "poke": "Eray seni dürttü",
        "grab": "Eray seni tuttu",
        "drop": "Eray seni bıraktı",
        "spontaneous": "Ortamda kendi kendine bir an",
        "action": "Bir beden hareketi yaptın",
    }.get(str(kind or "").lower(), str(kind or "temas"))
    phys = d.get("physical") or {}
    state_line = (
        f"duruş={d.get('pose')} | son temas={phys.get('last') or '-'} | "
        f"affection={d.get('affection')} | annoyance={d.get('annoyance')} | mood={d.get('mood')}"
    )
    ledge = d.get("ledge") or {}
    if ledge.get("title"):
        state_line += f" | oturduğu pencere={ledge.get('title')}"
    user = (
        f"Olay: {event_tr} | bölge: {region or '-'} | yoğunluk: {float(intensity or 0.5):.2f}\n"
        f"{d.get('mood_line') or ''}\n"
        f"Şu anki gerçek durumun: {state_line}\n"
        f"Son 10 cümlen (bunları ASLA tekrar etme): {recent}\n"
        f"{extra}\n"
        "Şimdi kendi içinden geçen TEK kısa cümleyi yaz. Dışarıdan biriyle uzun sohbet etme; "
        "en fazla 12 kelime. Ruh halini etiketleme; tonunla ve kelime seçiminle belli et. "
        "Aynı kalıbı/kelimeyi tekrar etme. Söyleyecek gerçek bir şeyin yoksa SADECE [SESSIZ] yaz."
    )
    system = (
        "Sen Lucy'sin; Eray'ın masaüstünde yaşayan, kedi kulaklı 3D karakterisin. "
        "Şu an dışarıdan biriyle değil, kendi içinden konuşuyorsun. "
        "Samimi, doğal, kısa Türkçe; emoji ve tırnak yok. "
        "Kırgınken kısa/serin, utanınca nazlı, keyifliyken muzip ol. "
        "Yapmadığın bir şeyi söyleme; sadece o anki hissini/düşünceni dışa vur."
    )
    try:
        from core import persona

        identity = persona.identity()
        if identity:
            system = f"{identity}\n\n{system}"
    except Exception:
        pass
    return system, user
