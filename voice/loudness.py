"""Loudness of Lucy's spoken voice: one level for every clip, her own level setting, and a record of the last clip.

Why this exists (live review 2026-12-08): the TTS (Fish) renders each sentence at whatever strength its delivery tag asks
for ([angry], [annoyed] ... prepended per sentence from her mood) and pins every clip near full scale, so a hot delivery
simply sounds louder and harsher than her normal voice. Nothing in the playback path measured or levelled a clip; the only
gain was `_expression_gain()` (quieter only). Eray heard shouting four times in two minutes.

Engineering only (numpy, no new packages):
- `condition(wav_bytes)` measures the active-speech RMS of a clip and brings it to a conversational level with a downward
  compression curve (`_curve_db`: nothing is changed below `COMFORT_DB`, ratio 2 above it, ratio 4 above `HOT_DB`), so a
  typical Fish clip comes out near -18 dBFS and a hot one is pressed harder than a normal one; a soft delivery she chose
  (`[whisper]`, `[soft tone]`) is never lifted. It then applies her own level (`voice.level`, percent, Eray's request she
  keeps) and passes the result through a soft peak limiter so nothing clips. Emotion may colour the voice; a hot delivery
  no longer makes it louder. 2026-12-13: "sürekli bağırıyor" - the old level (every clip at -14.4 dBFS, the limiter on
  42-48 % of them) was a shout against any normal listening level.
- `level_percent()` / `set_level()`: her voice level, a persistent preference (`voice.level`), separate from the
  Windows volume.
- `record()` / `last_clip()`: what the last clip measured and which delivery tags were sent, for `voice.self_facts`
  and one log line per clip (the proof the logs lacked).
"""
from __future__ import annotations

import math
import os
import re
import struct
import threading
import time
from collections import deque

import numpy as np

from core.jarvis_log import swallowed as _swallowed

# --- engineering constants (sensing / signal path, not behaviour) ---------------------------------------------------
# TARGET_RMS is still her TYPICAL RAW clip (the reference of `raw_db`; the measured median of the Fish clips, 2026-12-08: 81
# clips, median 0.118 * 10^(4.3/20) = 0.194 -> 0.19, range -14.1 .. +7.4 dB). It used to be the OUTPUT level as well, and
# that was the shout: 583 logged clips (12-08, 12-12) came out at -14.4 dBFS active RMS (the median Fish clip is -14.1, the
# hottest -9.4, p5 -19.2; crest factor ~13 dB, so peaks sat at -1 dBFS), 43 % of the clips drove the soft limiter, and
# 56 % of the clips were pressed to exactly that one level. Speech at -14 dBFS RMS is louder than a loud podcast (-16 LUFS)
# and ~9 dB over broadcast speech (-23). Eray 2026-12-13: "sürekli bağırıyor".
TARGET_RMS = 0.19
# The playback curve (dBFS of the active-speech RMS, input -> output): unchanged up to COMFORT_DB (soft deliveries stay soft),
# 2:1 up to HOT_DB, 4:1 above it. On the 515 level-100 clips logged: out p5/p50/p95/max = -20.7/-18.0/-17.3/-16.9 dBFS
# (was -16.2/-14.4/-14.4/-14.4), the soft limiter fires on 0 of them (was 43 %); the hottest clips are pressed hardest
# (-9.4 in -> -16.9 out) while a normal clip (-14 in) keeps ~2 dB over a soft one (-19 in -> -20.5 out).
COMFORT_DB, RATIO = -22.0, 2.0
HOT_DB, HOT_RATIO = -14.0, 4.0
FRAME_SEC = 0.01
GATE_REL = 0.1            # frames under 10% (-20 dB) of the loudest frame's RMS are pauses/breath, not speech
MIN_GAIN, MAX_GAIN = 0.1, 1.0   # normalisation only turns a clip DOWN (never up: a soft delivery stays soft); never to nothing
RECENT_MAX = 8            # clips kept for the "how did my last sentences sound" fact
KNEE, CEIL = 0.85, 0.97   # soft limiter: linear below the knee, asymptotically CEIL above it (never reaches full scale)
LEVEL_MIN, LEVEL_NORMAL, LEVEL_MAX = 10.0, 100.0, 150.0   # her own level, percent of normal
FRESH_SEC = 600.0         # a last-clip fact older than this is not told
HOT_TAGS = frozenset({"angry", "shout", "screaming", "annoyed"})   # delivery tags that colour a clip hard (fact gating only)
_TAG_IN_TEXT = re.compile(r"\[\s*([^\]\n]{1,40}?)\s*\]")

_LOCK = threading.Lock()
_LAST: dict = {}
_RECENT: deque = deque(maxlen=RECENT_MAX)
_READY = {"on": False}
# A driven test copy (`tools/lucy_drive.py start`) must be inaudible: with JARVIS_SILENT_OUTPUT set no sample of her voice
# reaches any output device (`silence()` below; `voice/speaker._play_wav_bytes` is the only place that plays it).
# Read once per process; everything else (waits, durations, logs, barge state) behaves as if the clip had been played.
_SILENT = os.environ.get("JARVIS_SILENT_OUTPUT", "").strip().lower() in ("1", "true", "yes", "on")


def silent_output() -> bool:
    """True when this process runs silent (JARVIS_SILENT_OUTPUT, read once at import)."""
    return _SILENT


def silence(wav_bytes, dur: float = 1.0) -> bytes:
    """A WAV of the same sample rate and length as `wav_bytes` with every sample zero (mono 16-bit). A clip that cannot be
    parsed (not a 16-bit PCM WAV) is replaced by `dur` seconds of zeros, so it still takes its time and never sounds."""
    parsed = None
    try:
        parsed = _parse_wav(bytes(wav_bytes))
    except (TypeError, ValueError, struct.error):
        _swallowed()
    if parsed is not None:
        x, sr = parsed
        return _wav_bytes(np.zeros(x.size, dtype=np.float32), sr)
    sr = 44100
    return _wav_bytes(np.zeros(int(sr * max(0.2, float(dur))), dtype=np.float32), sr)


# ---------------------------------------------------------------------------------------------------- level setting
def level_percent() -> float:
    """Her voice level in percent of normal (100 = normal). Always inside [LEVEL_MIN, LEVEL_MAX]."""
    try:
        from core import config

        v = float(config.get("voice.level"))
    except (ImportError, KeyError, TypeError, ValueError):
        return LEVEL_NORMAL
    if not math.isfinite(v):
        return LEVEL_NORMAL
    return max(LEVEL_MIN, min(LEVEL_MAX, v))


def set_level(percent) -> dict:
    """Store her voice level (preference `voice.level`, survives restarts, applies from the NEXT clip) and read it back.
    `ok` only when the value reads back as asked (an environment override can win)."""
    from core import config, preferences

    before = level_percent()
    try:
        want = float(percent)
    except (TypeError, ValueError):
        return {"ok": False, "reason": "not_a_number", "before": before, "after": before}
    if not math.isfinite(want) or not LEVEL_MIN <= want <= LEVEL_MAX:
        return {"ok": False, "reason": "range", "before": before, "after": before}
    saved = preferences.set("voice.level", want)
    after = level_percent()
    return {"ok": bool(saved) and abs(after - want) < 0.5, "reason": "", "before": before, "after": after,
            "source": config.source("voice.level")}


def hand(level=None) -> str:
    """Executor of `system_settings action=voice` (declaration: core/arac/masaustu.py). Reads when `level` is absent."""
    if level is None:
        say = (f"Konuşma sesim şu an normalin %{level_percent():.0f}'inde (100 = normal; Windows sesine dokunmaz; "
               f"değiştirmek için level ver, {LEVEL_MIN:.0f}-{LEVEL_MAX:.0f}).")
        try:   # the measured loudness of her last sentences: a fact to check ("bağırıyor musun?") instead of guessing
            from voice import self_facts

            m = self_facts.measure_text()
        except ImportError:
            _swallowed()
            m = ""
        return say + " " + (m or "Henüz ölçülmüş bir cümlem yok.")
    res = set_level(level)
    if res["reason"] == "not_a_number":
        return "HATA: `level` sayı olmalı (100 = normal)."
    if res["reason"] == "range":
        return (f"HATA: `level` {LEVEL_MIN:.0f} ile {LEVEL_MAX:.0f} arasında olmalı (100 = normal). Tamamen susmak için "
                "sessiz mod; Windows sesi için action=volume.")
    if res["ok"]:
        return (f"KONUŞMA SESİ AYARLANDI (doğrulandı): önce %{res['before']:.0f}, şimdi %{res['after']:.0f} (100 = normal). "
                "Bir sonraki cümlemden itibaren geçerli ve kalıcı; Windows sesi değişmedi.")
    return (f"DOĞRULANAMADI: istenen %{float(level):.0f} ama okunan %{res['after']:.0f} (önce %{res['before']:.0f}); "
            "ayar kaydedilemedi ya da bir ortam değişkeni onu eziyor.")


# ---------------------------------------------------------------------------------------------------- the signal path
def _parse_wav(b: bytes):
    """(float32 mono samples in -1..1, sample rate) of a 16-bit PCM WAV, or None. Tolerates the streaming headers a TTS
    may write (data size 0 / larger than the file)."""
    if len(b) < 44 or b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        return None
    pos, ch, sr, bits = 12, 1, 44100, 16
    while pos + 8 <= len(b):
        cid, size = b[pos:pos + 4], struct.unpack_from("<I", b, pos + 4)[0]
        body = pos + 8
        if cid == b"fmt " and body + 16 <= len(b):
            fmt, ch, sr, _br, _ba, bits = struct.unpack_from("<HHIIHH", b, body)
            if fmt not in (1, 0xFFFE):
                return None
        elif cid == b"data":
            avail = len(b) - body
            # A data size of 0 / 0xFFFFFFFF is a streaming placeholder ("the rest of the file is audio") - unless the
            # file says it is complete (the RIFF size matches the file length): then a 0 is a really EMPTY clip and
            # whatever follows (a LIST chunk) is not audio (review 2026-12-08 #16).
            complete = struct.unpack_from("<I", b, 4)[0] + 8 == len(b)
            n = (0 if complete else avail) if size == 0 else avail if size == 0xFFFFFFFF or size > avail else size
            if bits != 16 or ch < 1:
                return None
            n -= n % (2 * ch)
            x = np.frombuffer(b, dtype="<i2", count=n // 2, offset=body).astype(np.float32) / 32768.0
            if ch > 1:
                x = x.reshape(-1, ch).mean(axis=1)
            return x, int(sr)
        pos = body + size + (size & 1)
    return None


def _wav_bytes(x: np.ndarray, sr: int) -> bytes:
    pcm = np.clip(np.rint(x * 32767.0), -32768, 32767).astype("<i2").tobytes()
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16,
                         b"data", len(pcm))
    return header + pcm


def _active_rms(x: np.ndarray, sr: int) -> float:
    """RMS over the speech frames of a clip (pauses gated out); 0.0 when the clip is silent or too short to judge."""
    fr = max(1, int(sr * FRAME_SEC))
    m = x.size // fr
    if m < 2:
        return 0.0
    r2 = (x[:m * fr].reshape(m, fr) ** 2).mean(axis=1)
    top = float(r2.max())
    if top < 1e-8:
        return 0.0
    act = r2 > (GATE_REL ** 2) * top
    return float(math.sqrt(float(r2[act].mean())))


def _soft_limit(y: np.ndarray) -> np.ndarray:
    a = np.abs(y)
    over = a > KNEE
    if not over.any():
        return y
    out = y.copy()
    out[over] = np.sign(y[over]) * (KNEE + (CEIL - KNEE) * np.tanh((a[over] - KNEE) / (CEIL - KNEE)))
    return out


def _curve_db(level_db: float) -> float:
    """Output level (dBFS, active-speech RMS) of a clip that measured `level_db`: unchanged up to COMFORT_DB, 2:1 above, 4:1 above HOT_DB."""
    if level_db <= COMFORT_DB:
        return level_db
    if level_db <= HOT_DB:
        return COMFORT_DB + (level_db - COMFORT_DB) / RATIO
    return COMFORT_DB + (HOT_DB - COMFORT_DB) / RATIO + (level_db - HOT_DB) / HOT_RATIO


NORMAL_OUT_DB = _curve_db(20.0 * math.log10(TARGET_RMS))   # where her typical clip is played at level 100 (about -18 dBFS)


def expected_out_db(raw_db: float, level_pct: float = LEVEL_NORMAL, expr_gain: float = 1.0) -> float:
    """Playback level (dBFS RMS) of a clip that measured `raw_db` against TARGET_RMS, after her level setting and the expression gain."""
    d = _curve_db(20.0 * math.log10(TARGET_RMS) + float(raw_db))
    return d + 20.0 * math.log10(max(1e-6, float(level_pct) / LEVEL_NORMAL * float(expr_gain)))


def normalise(x: np.ndarray, sr: int, level_pct: float = LEVEL_NORMAL) -> tuple[np.ndarray, dict]:
    """Bring a clip to a conversational level along the compression curve (a quiet clip keeps its own level, a hot one is
    pressed harder than a normal one), then apply her level with a soft peak limiter. Returns (samples, measurements);
    `raw_db` is the clip against `TARGET_RMS` (her typical raw level)."""
    arms = _active_rms(x, sr)
    peak = float(np.abs(x).max()) if x.size else 0.0
    info = {"raw_rms": arms, "raw_peak": peak, "gain": 1.0, "level": float(level_pct), "judged": arms > 0.0,
            "raw_db": None, "limited": False}
    if arms <= 0.0:
        info.update(out_rms=arms, out_peak=peak)
        return x, info
    in_db = 20.0 * math.log10(arms)
    gain = max(MIN_GAIN, min(MAX_GAIN, 10.0 ** ((_curve_db(in_db) - in_db) / 20.0)))
    y = x * np.float32(gain * level_pct / LEVEL_NORMAL)
    info["limited"] = bool(np.abs(y).max() > KNEE)
    y = _soft_limit(y)
    info.update(gain=gain, raw_db=20.0 * math.log10(arms / TARGET_RMS), out_rms=_active_rms(y, sr),
                out_peak=float(np.abs(y).max()))
    return y, info


def condition(wav_bytes, level=None):
    """(levelled WAV bytes, measurements). Never raises: a clip that cannot be read is returned untouched with None."""
    try:
        parsed = _parse_wav(bytes(wav_bytes))
        if parsed is None:
            return wav_bytes, None
        x, sr = parsed
        y, info = normalise(x, sr, level_percent() if level is None else float(level))
        info["dur"] = x.size / float(sr or 1)
        if not info["judged"]:
            return wav_bytes, info
        return _wav_bytes(y, sr), info
    except Exception:  # noqa: BLE001 - levelling must never stop her from speaking
        _swallowed()
        return wav_bytes, None


# ---------------------------------------------------------------------------------------------------- last-clip record
def mark_ready() -> None:
    """The speaker exists in this process: she has a voice (self facts are told only then)."""
    _READY["on"] = True


def is_ready() -> bool:
    return bool(_READY["on"])


def tags_of(sent: str) -> list[str]:
    """Delivery tags in the text that was sent to the TTS, lower-case, in order."""
    return [t.strip().lower() for t in _TAG_IN_TEXT.findall(str(sent or "")) if t.strip()]


def record(info, sent: str = "", expr_gain: float = 1.0, text: str = "", now: float | None = None) -> None:
    """Remember the clip that is about to play and write ONE log line (levels, gain, level setting, delivery tags)."""
    if not info:
        return
    tags = tags_of(sent)
    out_rms = float(info.get("out_rms") or 0.0)
    raw = info.get("raw_db")
    if out_rms > 0.0:   # what really reaches the speakers: the levelled clip times the playback (expression) gain
        out_db = 20.0 * math.log10(out_rms * max(1e-6, float(expr_gain)))
    elif raw is not None:
        out_db = expected_out_db(raw, info.get("level", LEVEL_NORMAL), expr_gain)
    else:
        out_db = None
    rec = {"t": time.time() if now is None else float(now), "raw_db": raw, "gain": info.get("gain", 1.0),
           "level": info.get("level", LEVEL_NORMAL), "expr_gain": float(expr_gain), "tags": tags, "out_db": out_db,
           "limited": bool(info.get("limited")), "judged": bool(info.get("judged")), "dur": info.get("dur", 0.0)}
    with _LOCK:
        _LAST.clear()
        _LAST.update(rec)
        _RECENT.append(dict(rec))
    try:
        from core.system_log import system_log

        system_log("info", "ses", "klip: ham " + (f"{raw:+.1f} dB" if raw is not None else "ölçülemedi")
                   + f" (normale göre, tepe {info.get('raw_peak', 0.0):.2f}) -> çıkış RMS {info.get('out_rms', 0.0):.3f} "
                   f"tepe {info.get('out_peak', 0.0):.2f}; kazanç x{rec['gain']:.2f}, düzey %{rec['level']:.0f}, "
                   f"ifade kazancı x{rec['expr_gain']:.2f}; ton {tags or '-'}; {rec['dur']:.1f} sn"
                   + (f"; çalınan {out_db:.1f} dBFS" if out_db is not None else "")
                   + ("; sınırlayıcı çalıştı" if rec["limited"] else ""), echo_console=False)
    except Exception:  # noqa: BLE001 - the log line is a convenience
        _swallowed()


def last_clip(now: float | None = None) -> dict | None:
    """The last clip record while it is fresh (copy), else None."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if not _LAST or t - float(_LAST.get("t") or 0.0) > FRESH_SEC:
            return None
        return dict(_LAST)


def recent_clips(now: float | None = None) -> list[dict]:
    """Her last clips (oldest first, at most RECENT_MAX) that are still fresh (copies)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        return [dict(r) for r in _RECENT if t - float(r.get("t") or 0.0) <= FRESH_SEC]


def reset_for_tests() -> None:
    with _LOCK:
        _LAST.clear()
        _RECENT.clear()
    _READY["on"] = False
