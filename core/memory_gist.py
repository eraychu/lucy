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
# Engineering: the file is also the source of "what you keep saying today" (`own_lines_prompt`), so it holds about a
# day of speech; every append rewrites it atomically.
_MAX_LINES = 300
_SNIPPET_LINES = 10
_LINE_CAP = 140
# Records written before this moment belong to an earlier process (this module loads before this process's first
# write: every write goes through `append_turn` / `_write_end` here).
PROC_START = time.time()
# Engineering: the "what you recently said" block stays compact in the prompt (not a speech limit).
_OWN_LINES = 7
_OWN_CAP = 120
_PATTERN_LINES = 150   # how far back her own lines are read for recurring patterns


def _append_rec(rec: dict) -> None:
    try:
        with _LOCK:
            lines = []
            if GIST_PATH.exists():
                lines = GIST_PATH.read_text(encoding="utf-8").splitlines()[-_MAX_LINES:]
            lines.append(json.dumps(rec, ensure_ascii=False))
            atomic_write_text(GIST_PATH, "\n".join(lines[-_MAX_LINES:]))   # a crash never truncates the tail
    except Exception:
        _swallowed()


def _speech_meta() -> dict:
    """Channel + kind of Lucy's line, read from the live authorities only if they run in this process (no import side
    effects in scripts): presence (`remote` → the line reached Eray's phone) and the floor (an open self-initiated claim
    → its urge channel; Eray's / Lucy's conversational turn → a reply). Unknown → field left out."""
    import sys

    meta = {}
    pres = sys.modules.get("core.presence")
    if pres is not None:
        try:
            meta["kanal"] = "telefon" if pres.view().get("remote") else "ses"
        except (AttributeError, TypeError, ValueError, RuntimeError):
            _swallowed()
    sk = sys.modules.get("core.self_knowledge")
    if sk is not None:
        try:
            if sk.driver_recent(180.0):
                meta["test"] = True   # said while the test driver was talking to her (Eray's marks list says so)
        except (AttributeError, TypeError, ValueError):
            _swallowed()
    urges = sys.modules.get("core.mind.urges")
    if urges is not None:
        try:
            fl = urges.floor_state()
            if fl.get("talep"):
                meta["tur"] = f"kendiliğinden ({fl['talep']})"
            elif fl.get("holder") in ("eray", "lucy"):
                meta["tur"] = "cevap"
        except (AttributeError, TypeError, ValueError, KeyError, RuntimeError):
            _swallowed()
    return meta


def append_turn(role: str, text: str, tur: str | None = None) -> None:
    """Sohbet satırını (user/assistant) gist kuyruğuna ekle. `at` (epoch) makes the age readable after a restart;
    Lucy's lines also carry channel/kind (`_speech_meta`). `tur`: the source's own label ("devam", "tekrar",
    "canlı durum", "izleme"); when given it overrides the kind `_speech_meta` derives."""
    from core.mind.repeat_guard import strip_tags
    text = strip_tags(text)  # [anim]/[pause] kalıbı özete girip modele örnek olmasın
    if not text:
        return
    rec = {"ts": time.strftime("%H:%M:%S"), "at": round(time.time(), 1), "role": str(role), "text": text[:400]}
    if role == "assistant":
        rec.update(_speech_meta())
        if tur:
            rec["tur"] = str(tur)
    _append_rec(rec)


# ---------------------------------------------------------------- session boundary (restart awareness)
_SESSION = {"marked": False}


def _write_end() -> None:
    _append_rec({"ts": time.strftime("%H:%M:%S"), "at": round(time.time(), 1), "role": "sistem", "olay": "kapanis",
                 "text": ""})


def mark_session() -> None:
    """Lucy's voice process calls this once at startup: its normal exit writes a shutdown marker, so the next start
    knows how long she was off. Only the live process registers it (scripts and tests never write a false marker)."""
    import atexit

    if not _SESSION["marked"]:
        _SESSION["marked"] = True
        atexit.register(_write_end)


def _records() -> list[dict]:
    out = []
    for raw in _load():
        try:
            d = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def session_gap() -> dict:
    """The previous process as recorded: `{"kapanis_at": shutdown time or None, "son_iz_at": last record or None}`.
    A shutdown marker older than the last record means that session ended without one (crash / kill) → None."""
    prev = [d for d in _records() if float(d.get("at") or 0.0) and float(d["at"]) < PROC_START]
    if not prev:
        return {"kapanis_at": None, "son_iz_at": None}
    last = max(float(d["at"]) for d in prev)
    ends = [float(d["at"]) for d in prev if d.get("olay") == "kapanis"]
    end = max(ends) if ends else None
    return {"kapanis_at": end if end is not None and end >= last else None, "son_iz_at": last}


_TR_DAYS = ("pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar")


def _day_part(h: int) -> str:
    for end, name in ((5, "gece"), (11, "sabah"), (15, "öğlen"), (18, "öğleden sonra"), (23, "akşam")):
        if h < end:
            return name
    return "gece"


def age_tr(at: float, now: float | None = None) -> str:
    """Human-readable Turkish age of a moment: "az önce", "12 dk önce", "2 saat önce", "dün akşam", "3 gün önce"."""
    import datetime as _dt

    now = time.time() if now is None else float(now)
    sec = max(0.0, now - float(at))
    if sec < 90:
        return "az önce"
    if sec < 3600:
        return f"{int(sec // 60)} dk önce"
    t, n = _dt.datetime.fromtimestamp(float(at)), _dt.datetime.fromtimestamp(now)
    days = (n.date() - t.date()).days
    if days == 0:
        return f"{int(sec // 3600)} saat önce" if sec < 3 * 3600 else f"bugün {_day_part(t.hour)} ({t:%H:%M})"
    if days == 1:
        return f"dün {_day_part(t.hour)} ({t:%H:%M})"
    if days < 7:
        return f"{days} gün önce ({_TR_DAYS[t.weekday()]} {_day_part(t.hour)})"
    return f"{days} gün önce"


def duration_tr(sec: float) -> str:
    sec = max(0.0, float(sec))
    if sec < 60:
        return "bir dakikadan az"
    if sec < 3600:
        return f"{int(sec // 60)} dk"
    if sec < 86400:
        h, m = int(sec // 3600), int(sec % 3600 // 60)
        return f"{h} saat" + (f" {m} dk" if m else "")
    return f"{int(sec // 86400)} gün"


def own_lines(n: int = _OWN_LINES) -> list[dict]:
    """Lucy's last `n` lines to Eray that carry a time (oldest first)."""
    return [d for d in _records() if d.get("role") == "assistant" and d.get("at") and d.get("text")][-n:]


def own_lines_prompt(n: int = _OWN_LINES, now: float | None = None, habits: bool = True) -> str:
    """Compact knowledge for every speaking prompt: what Lucy herself recently said to Eray, across restarts, with age,
    channel and kind, then the habits those lines show (`soul.conversation.variety_line`: questions, openings, words
    and chunks she keeps coming back to, with counts). Knowledge only: nothing here suppresses speech; the model decides
    (repeat, refer back, break the pattern, or not). Single source for chat, her own initiative, reactions.
    `habits=False`: only the lines (her life loop, where no reply is being worded)."""
    from core.mind.repeat_guard import strip_tags

    now = time.time() if now is None else float(now)
    items = []
    for d in own_lines(n):
        txt = " ".join(strip_tags(str(d.get("text") or "")).split())
        if not txt:
            continue
        if len(txt) > _OWN_CAP:
            txt = txt[:_OWN_CAP - 1].rstrip() + "…"
        meta = [age_tr(float(d["at"]), now)]
        if float(d["at"]) < PROC_START:
            meta.append("önceki açılışta")
        if d.get("kanal") == "telefon":
            meta.append("telefona")
        if d.get("tur"):
            meta.append(str(d["tur"]))
        items.append(f"«{txt}» ({', '.join(meta)})")
    if not items:
        return ""
    out = ("Eray'a son söylediklerin (kalıcı kayıt, yeniden açılışlar dahil; en yenisi sonda). Kendi sesini bununla "
           "duyuyorsun; aynı kalıba düştüğünü görürsen kır, gerekirse bunlara dayanabilirsin: " + " / ".join(items))
    habit = own_habits(now) if habits else ""
    return out + ("\n- " + habit if habit else "")


def _strip(text) -> str:
    from core.mind.repeat_guard import strip_tags

    return " ".join(strip_tags(str(text or "")).split())


def own_habits(now: float | None = None) -> str:
    """What her own recent lines (this day's worth, across restarts) say about how she speaks; "" when nothing stands out."""
    try:
        from soul import conversation

        recs = own_lines(_PATTERN_LINES)
        return conversation.variety_line([(_strip(d["text"]), float(d["at"]), d.get("tur")) for d in recs], now=now)
    except (ImportError, ValueError, TypeError, KeyError):
        _swallowed()
        return ""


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
        # 2026-12-08: without an age, lines from three days earlier ("Valorant antrenmanı") read as this conversation.
        age = f", {age_tr(float(d['at']))}" if d.get("at") else ""
        who = {"user": "Eray", "assistant": "sen"}.get(str(d.get("role")), str(d.get("role", "?")))
        out.append(f"{who}{age}: {txt[:_LINE_CAP]}")
    if not out:
        return ""
    return "[SON KONUŞMA ÖZETİ] (kayıtlı son satırlar, zamanıyla)\n" + "\n".join(out)


def clear() -> None:
    try:
        with _LOCK:
            if GIST_PATH.exists():
                atomic_write_text(GIST_PATH, "")
    except Exception:
        _swallowed()
