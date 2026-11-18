"""Kayan pencere bağlam özeti (gist).

Riko'nun kayan pencere özetinin deterministik, hafif sürümü. `jarvis_bridge.send_chat()`
her sohbet satırını buraya ekler; `brain` her turda `snippet()`'i prompt'a ekler.
Ağır LLM özeti yerine son N satırı kısaltıp birleştirir (hızlı, ucuz, bağımlılıksız).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import json
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
GIST_PATH = BASE_DIR / "memory" / "gist_tail.jsonl"

_LOCK = threading.Lock()
_MAX_LINES = 60
_SNIPPET_LINES = 10
_LINE_CAP = 140


def append_turn(role: str, text: str) -> None:
    """Sohbet satırını (user/assistant) gist kuyruğuna ekle."""
    from core.mind.repeat_guard import strip_tags
    text = strip_tags(text)  # [anim]/[pause] kalıbı özete girip modele örnek olmasın
    if not text:
        return
    rec = {"ts": time.strftime("%H:%M:%S"), "role": str(role), "text": text[:400]}
    try:
        with _LOCK:
            GIST_PATH.parent.mkdir(parents=True, exist_ok=True)
            lines = []
            if GIST_PATH.exists():
                lines = GIST_PATH.read_text(encoding="utf-8").splitlines()[-_MAX_LINES:]
            lines.append(json.dumps(rec, ensure_ascii=False))
            GIST_PATH.write_text("\n".join(lines[-_MAX_LINES:]), encoding="utf-8")
    except Exception:
        _swallowed()


def _load() -> list:
    try:
        if not GIST_PATH.exists():
            return []
        return GIST_PATH.read_text(encoding="utf-8").splitlines()[-_MAX_LINES:]
    except Exception:
        return []


def snippet() -> str:
    """Prompt'a eklenecek kısa bağlam özeti (yoksa boş)."""
    lines = _load()
    if not lines:
        return ""
    out = []
    for raw in lines[-_SNIPPET_LINES:]:
        try:
            d = json.loads(raw)
        except Exception:
            continue
        from core.mind.repeat_guard import strip_tags
        txt = strip_tags(d.get("text") or "")  # eski (etiketli) kayıtlar için de
        if not txt:
            continue
        out.append(f"{d.get('role', '?')}: {txt[:_LINE_CAP]}")
    if not out:
        return ""
    return "[SON KONUŞMA ÖZETİ]\n" + "\n".join(out)


def clear() -> None:
    try:
        with _LOCK:
            if GIST_PATH.exists():
                GIST_PATH.write_text("", encoding="utf-8")
    except Exception:
        _swallowed()
