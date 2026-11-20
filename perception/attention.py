"""Dikkat — Omni-Watch'ın her adımında ilginçliği ölçer; yalnız GERÇEKTEN ilginç anda LLM'e bakar.

Akış (her yakalama adımında, ~1 Hz):
  1. 0 token skor (`perception.interest`) — halkalardan: ekran farkı, ses sürprizi, yenilik, başlık.
  2. Ses sürprizi güçlüyse `AUDIO_SPIKE` olayı (bugüne kadar yayıncısı yoktu).
  3. Skor ≥ eşik (ve son tetikten ≥20 sn) → inisiyatife "ilginç an" bildirilir ve arka planda:
       a) inisiyatif şu an yorum yapmaya izin vermiyorsa → LLM ÇAĞRILMAZ (kayıt düşülür)
       b) saatlik kolaj sınırı dolmadıysa → son ~20 sn'den 6 anahtar kare → 3x2 kolaj →
          tek VLM çağrısı: kısa betimleme + ilginçlik 0-3
       c) ilginçlik ≥2 → o anın son ~15 sn sesi halkadan Whisper'a (sürekli transkripsiyon yok)
       d) `SCENE_OBSERVED` → mevcut watch_react → VoiceGate → konuşma (yine inisiyatif kapısı)
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from typing import Any

import base64
import io
import json
import re
import threading
import time
from collections import deque

from perception import interest as _interest

_LOCK = threading.RLock()  # status() kilit altında _hour_count() çağırır
_state: dict[str, Any] = {
    "last_score": 0.0, "last_parts": {}, "last_reasons": (), "last_trigger": 0.0,
    "last_spike": 0.0, "busy": False, "last_scene": "", "last_result": "",
    "collage_times": deque(maxlen=200), "skipped": "", "triggers": 0, "collages": 0,
}
COLLAGE_TILE = (256, 144)


def _cfg(key: str, default):
    try:
        from core import config

        return config.get(key, default)
    except Exception:
        return default


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "omni", msg, echo_console=False)
    except Exception:
        _swallowed()


def _user_chatting() -> bool:
    try:
        from core.mind import initiative

        return (time.time() - float(initiative._S.last_chat or 0.0)) < 90.0
    except Exception:
        return False


def on_tick(now: float, diff: float, title: str) -> _interest.Interest:
    """Omni-Watch tick kancası."""
    from perception.audio_ring import RING as AUDIO
    from perception.frame_ring import RING as FRAMES
    from perception import omni_watch

    a = AUDIO.stats(now)
    latest = FRAMES.latest()
    hamming = FRAMES.novelty(latest.dhash, now) if latest is not None else 0
    with omni_watch._LOCK:
        hist = list(omni_watch.TITLE_HISTORY)
    since_title = now - hist[-1][0] if len(hist) >= 2 else 1e9
    with _LOCK:
        since_trig = now - _state["last_trigger"]
    res = _interest.score(diff=diff, level=a["level_fast"], surprise=a["surprise"], onset=a["onset"],
                          novelty_hamming=hamming, sec_since_title_change=since_title,
                          user_chatting=_user_chatting(), sec_since_last_trigger=since_trig)
    with _LOCK:
        _state.update(last_score=res.score, last_parts=res.parts, last_reasons=res.reasons)

    if res.parts.get("ses", 0.0) >= 0.6 and now - _state["last_spike"] >= 5.0:
        _state["last_spike"] = now
        try:
            from core import bus

            bus.publish(bus.AUDIO_SPIKE, rms=a["level_fast"], threshold=a["baseline"])
        except Exception:
            _swallowed()

    thr = float(_cfg("omni.interest_threshold", 0.6))
    if res.score >= thr and since_trig >= 20.0 and not _state["busy"]:
        with _LOCK:
            _state["last_trigger"] = now
            _state["triggers"] += 1
            _state["busy"] = True
        _log("info", f"ilginç an {res.score:.2f}: {', '.join(res.reasons)} | {title[:50]}")
        try:
            from core.mind import initiative

            initiative.note_interest(res.score, res.reasons)
        except Exception:
            _swallowed()
        threading.Thread(target=_consider, args=(now, res, title), name="omni-attention", daemon=True).start()
    return res


# ---------------------------------------------------------------- kolaj + VLM
def pick_keyframes(frames: list, n: int = 6) -> list:
    """Kronolojik sırada n kare: her zaman sonuncu + en büyük farklılar, zamana yayılmış."""
    if len(frames) <= n:
        return list(frames)
    last = frames[-1]
    rest = sorted(frames[:-1], key=lambda f: f.diff, reverse=True)
    chosen = [last]
    min_gap = max(1.0, (frames[-1].ts - frames[0].ts) / (n * 2))
    for f in rest:
        if len(chosen) >= n:
            break
        if all(abs(f.ts - c.ts) >= min_gap for c in chosen):
            chosen.append(f)
    for f in reversed(frames):  # yetmezse en yenilerden tamamla
        if len(chosen) >= n:
            break
        if f not in chosen:
            chosen.append(f)
    return sorted(chosen, key=lambda f: f.ts)


def build_collage(frames: list) -> bytes:
    """3x2 kolaj JPEG (soldan sağa, üstten alta = zaman sırası)."""
    from PIL import Image

    tw, th = COLLAGE_TILE
    canvas = Image.new("RGB", (tw * 3, th * 2), (0, 0, 0))
    for i, f in enumerate(frames[:6]):
        img = Image.open(io.BytesIO(f.jpeg)).convert("RGB").resize((tw, th), Image.Resampling.BILINEAR)
        canvas.paste(img, ((i % 3) * tw, (i // 3) * th))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=70)
    return buf.getvalue()


COLLAGE_PROMPT = (
    "Bu 6 kare kullanıcının ekranının son ~20 saniyesi, zaman sırasıyla (soldan sağa, üstten alta). "
    'YALNIZ tek satır JSON yaz: {"ne": "<Türkçe, en fazla 20 kelime: ne oluyor>", "ilginc": <0-3>}. '
    "0 = sıradan (kaydırma, yazı yazma, menü), 1 = hafif, 2 = dikkat çekici (komik, şaşırtıcı, "
    "önemli bir an, hata ekranı, maç anı), 3 = çok çarpıcı."
)


def parse_vlm(text: str) -> tuple[str, int]:
    t = str(text or "").strip()
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            return str(d.get("ne") or "").strip()[:200], int(d.get("ilginc") or 0)
        except Exception:
            _swallowed()
    n = re.search(r'"?ilginc"?\s*[:=]\s*(\d)', t)
    desc = re.sub(r"[{}\"]|ilginc\s*[:=]\s*\d|ne\s*:", " ", t)
    return " ".join(desc.split())[:200], int(n.group(1)) if n else 0


def _hour_count(now: float) -> int:
    with _LOCK:
        return len([t for t in _state["collage_times"] if now - t <= 3600])


def _consider(now: float, res, title: str) -> None:
    try:
        from core.mind import initiative

        ok, why = initiative.allows_speech("watch")
        if not ok:
            _state["skipped"] = f"inisiyatif: {why}"
            _log("info", f"kolaj atlandı (LLM yok) — {why}")
            return
        if _hour_count(now) >= int(_cfg("omni.collage_per_hour", 30)):
            _state["skipped"] = "saatlik kolaj sınırı"
            _not_looked(initiative)
            return
        from perception import screen_state
        from perception.frame_ring import RING as FRAMES

        # Bakılan anın ekranı (tazelik bekçisi, ADR-043 A4) kareler seçilmeden ÖNCE alınır ve kareler yalnız bu
        # sayfanın kareleridir (hata avı C6: 20 sn'lik pencerede önceki videonun kareleri yeni sayfanın sahnesi
        # diye yayınlanıyordu).
        # Tur 2 N3: kareler ANA monitörden; video 2. monitördeyse kolaj videonun sahnesi değildir → damga ana monitör /
        # odak kimliği (Eray o ekrandan ayrılınca yorum bayatlar) ve sahne Ekran Durumu'na yazılmaz.
        stamp, on_page, frames_from = screen_state.frame_stamp(screen_state.snapshot())
        frames = pick_keyframes(FRAMES.since(max(now - 20.0, float(frames_from or 0.0))))
        if len(frames) < 2:
            _state["skipped"] = "yeterli kare yok"
            _not_looked(initiative)
            return
        jpeg = build_collage(frames)
        with _LOCK:
            _state["collage_times"].append(now)
            _state["collages"] += 1
        try:
            from core import metrics

            metrics.count("omni_kolaj", 1)
        except Exception:
            _swallowed()
        from tools import vision

        raw = vision.analyze_frame_fast(base64.b64encode(jpeg).decode("ascii"), COLLAGE_PROMPT, max_tokens=90)
        desc, level = parse_vlm(raw)
        _state["last_result"] = f"{level}: {desc}"
        _log("info", f"kolaj → ilginçlik {level}: {desc}")
        if not desc or level < 2:
            _state["skipped"] = f"VLM sıradan dedi ({level})"
            if initiative.canlilik_acik():
                initiative.note_spoken("watch", "silent")   # baktı ve söylenecek bir şey görmedi: kısmen harcanır
            return
        if screen_state.stale(stamp):
            _state["skipped"] = "bayat: bakarken ekran değişti"
            _not_looked(initiative)
            return
        if on_page:
            screen_state.set_visual(desc, stamp)
        heard = _transcribe_recent(15.0)
        prev = _state["last_scene"]
        _state["last_scene"] = desc
        from core import bus

        bus.publish(bus.SCENE_OBSERVED, scene=desc, prev=prev, diff=max(f.diff for f in frames),
                    media=title[:120], heard=heard, spike=res.parts.get("ses", 0.0) >= 0.6,
                    self_window=False, interest=res.score, screen_version=stamp)
    except Exception as exc:
        _log("warning", f"dikkat hatası: {type(exc).__name__}: {exc}")
    finally:
        _state["busy"] = False


def _not_looked(initiative) -> None:
    """Ön kontrol yorum isteğini ateşledi ama Lucy bakamadı (sigorta, kare yok, bayat): hazır istek bu ana taşınmaz,
    dürtü harcanmaz (bayrak `canlilik.v1`)."""
    if initiative.canlilik_acik():
        initiative.clear_ready("watch")


def _transcribe_recent(seconds: float) -> str:
    try:
        from perception.audio_ring import RING as AUDIO
        from tools.video_audio import transcribe

        audio = AUDIO.last(seconds)
        if len(audio) < AUDIO.rate * 1.5:
            return ""
        try:
            from core import metrics

            metrics.count("stt_saniye", round(len(audio) / AUDIO.rate))
        except Exception:
            _swallowed()
        return (transcribe(audio) or "").strip()[:300]
    except Exception:
        return ""


def status() -> dict:
    with _LOCK:
        return {"score": _state["last_score"], "parts": dict(_state["last_parts"]),
                "reasons": list(_state["last_reasons"]), "triggers": _state["triggers"],
                "collages": _state["collages"], "collages_hour": _hour_count(time.time()),
                "last_result": _state["last_result"], "skipped": _state["skipped"]}
