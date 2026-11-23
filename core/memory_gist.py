"""Kayan pencere bağlam özeti (gist).

Riko'nun kayan pencere özetinin deterministik, hafif sürümü. `jarvis_bridge.send_chat()`
her sohbet satırını buraya ekler; `brain` `snippet()`'i yalnız oturum geçmişi kısayken prompt'a ekler
(tek özgün değeri yeniden başlatma öncesi kuyruk; oturum içinde `get_history` ile aynıdır).
Ağır LLM özeti yerine son N satırı kısaltıp birleştirir (hızlı, ucuz, bağımlılıksız).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import json
import os
import threading
import time
from pathlib import Path

from core.data_paths import atomic_write_text, data_file, isolated_root, real_data, state_path

BASE_DIR = Path(__file__).resolve().parent.parent


def _default_path() -> Path:
    """`JARVIS_GIST_FILE` > Lucy's process: `memory/gist_tail.jsonl` (historic location) > per-process temp
    (tests and scripts never write Lucy's real conversation tail)."""
    if os.getenv("JARVIS_GIST_FILE"):
        return Path(os.environ["JARVIS_GIST_FILE"])
    if isolated_root() is not None:
        return state_path("memory", "gist_tail.jsonl")
    if real_data():
        return BASE_DIR / "memory" / "gist_tail.jsonl"
    return data_file("JARVIS_GIST_FILE", "gist_tail.jsonl")


GIST_PATH = _default_path()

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
            lines = []
            if GIST_PATH.exists():
                lines = GIST_PATH.read_text(encoding="utf-8").splitlines()[-_MAX_LINES:]
            lines.append(json.dumps(rec, ensure_ascii=False))
            atomic_write_text(GIST_PATH, "\n".join(lines[-_MAX_LINES:]))   # a crash never truncates the tail
    except Exception:
        _swallowed()


def _load() -> list:
    try:
        with _LOCK:   # never read a half-written tail while append_turn rewrites the file
            if not GIST_PATH.exists():
                return []
            return GIST_PATH.read_text(encoding="utf-8").splitlines()[-_MAX_LINES:]
    except (OSError, UnicodeDecodeError):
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
                atomic_write_text(GIST_PATH, "")
    except Exception:
        _swallowed()
