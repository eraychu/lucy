"""Fast moment sense (instant spectator, 0 tokens): "something just happened" on Eray's screen or in his system sound,
within a fraction of a second, as a FACT.

Design: .superpowers/sdd/2026-12-11-limit-run/SPECTATOR_DESIGN.md (3.1). Law: ADR-073 (code senses; she decides).

* The Omni tick is 1 Hz and grabs the primary monitor only; a jolt in a busy game rarely clears its "normal". This sense
  samples a tiny picture of the monitor of the FOREGROUND window at `seyirci.sample_hz` (8) and reads the system-sound
  level of every audio chunk, and publishes one `SAHNE_ANI` ("scene.moment") event per sudden moment. It never decides
  anything: a consumer (the reflex = involuntary eyes, `initiative.moment` = one roll of her own urge) does that.
* Visual features per sample: luma mean, 16-bin luma histogram, mean saturation, dHash, pixel difference to the previous
  sample. A moment is a deviation ABOVE the screen's own recent activity (EMA, tau = `reflex.JOLT_TAU_S`) from what the
  picture was a moment ago: a flash, a desaturation (a death screen), a round banner, a scene cut. The pixel and dHash
  parts are scaled down by Eray's deliberate mouse travel in the same ~150 ms (pan compensation, like an efference
  copy: a camera flick changes every pixel and is not a startle); luma / histogram / saturation jumps are pan-invariant
  and count in full. No game-specific detector, no OCR, no class list.
* Audio: the loopback callback hands each chunk's RMS to `audio_rms` (one deque append; nothing else runs on the
  PortAudio thread). The sampler thread finds onsets: the fast level against a ~3 s baseline, with hysteresis (a new onset
  needs the level to fall back first: an edge, not a clock). Audio zeroed while Lucy speaks (digital silence) neither
  fires nor moves the baseline.
* Power gating, not a decision about her: it runs only while `seyirci.enabled`, Omni runs and is not paused (its privacy
  pause holds), Eray is here, the activity is one she can watch with him (`watch_activity.BAGLAMLAR`), and no play
  session of hers runs.
* Capture (`seyirci.grab_method`, default `dxgi`): DXGI desktop duplication through `dxcam` (read-only duplication of the
  monitor, a GPU copy; measured ~2.2 ms p90 and ~0.2 % of a core at 8 Hz on 1080p, against ~20 ms / ~6 % for GDI
  StretchBlt and ~20 ms / ~5 % for mss). DXGI answers "no new frame" when nothing on that monitor changed: that is a
  FACT (the picture is the last one), not a failure: no capture cost, no feature work, never a moment; the detector is
  still fed the unchanged picture so time passes for its baselines (no stale-gap reset on a quiet screen). Missing
  dxcam / a camera that cannot be made / repeated errors fall back to GDI (then mss) and say so once in the log.
* Engineering: while Eray plays a game the top rate is `seyirci.game_sample_hz` (4): a game makes a new frame every
  sample (DXGI never says "same"), so every sample is a full GPU->CPU copy competing with his frame rate; round banners,
  death screens and flashes last far longer than 250 ms. The look's big frame also comes from the same DXGI duplication
  (a GDI / mss copy of a full-screen flip-model game can be black), mss only as the fallback.
* Engineering: the sampler slows itself when capture gets slow (p90 of the frames that ARRIVED above the method's limit
  halves the rate: `seyirci.grab_ms_max` for dxgi, `seyirci.grab_ms_max_slow` for the gdi / mss fallbacks); nothing is
  written to disk; the frames of the last 3 moments live in RAM only. The duplication handle is released when the sense
  gates off, when the foreground monitor changes (a new camera for the new monitor) and in `stop()`.
* Sends no input and opens no handle to any game: reading the screen (DXGI / GDI / mss of the desktop) is not input.
* Scene memory (audit 12-13 cause 2): each visual moment keyframes its picture (dHash, refined once it settles) for the
  watching session; a picture within `SCENE_MATCH` bits of an earlier keyframe is "seen again" (`sahne_kez`, `sahne_sira`
  when the shot before it also came before an earlier sighting: a loop). A familiar picture is a weaker stimulus
  (`guc` = raw / times seen; habituation, a sense, not a quota); her look reads the fact, what it means is hers.
"""
from __future__ import annotations

import io
import math
import threading
import time
import uuid
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from core.jarvis_log import swallowed as _swallowed

EKRAN, SES = "ekran", "ses"
KINDS = (EKRAN, SES)

# --- numbers: signal detection / engineering (none is a quota or a gap between her reactions) -----------------------
SAMPLE_W, SAMPLE_H = 96, 54         # the tiny sampled picture
HIST_BINS = 16
BASE_TAU_S = 20.0                   # the screen's own recent activity is "normal" (same as `reflex.JOLT_TAU_S`)
ACT_ATTACK = 0.35                   # how fast "normal" rises toward a busier screen (per sample; it only decays by time)
FAST_TAU_S = 1.5                    # what the picture looked like "a moment ago" (the reference of a jump)
WARMUP_SAMPLES = 6                  # baselines are built before any moment can fire (~0.75 s at 8 Hz)
GAP_RESET_S = 2.0                   # a longer silence between samples = a restart (stale baselines are dropped)
BLACK_MAX = 8                       # a picture whose brightest pixel is below this is "black / not captured": no sample
MOMENT_MIN = 0.20                   # strength at which a moment is born (rising edge)
REARM = 0.08                        # the strength must fall below this before the next moment of that kind
PAN_WINDOW_S = 0.15                 # his hands' travel is read over this much of the sample interval
PAN_FULL_COUNTS = 250               # raw mouse counts in `PAN_WINDOW_S` that count as a full camera flick
PAN_CUT = 0.85                      # share of the pan-sensitive parts removed at a full flick
# component: (minimum above the screen's own normal, span up to full strength)
COMP = {"pix": (0.10, 0.35), "dh": (0.25, 0.50), "luma": (0.10, 0.30), "sat": (0.08, 0.25), "hist": (0.12, 0.40)}
PAN_SENSITIVE = ("pix", "dh")
# audio onset (same shape as `reflex.on_audio_spike`)
AUDIO_TAU_S = 3.0                   # the loudness the ear is used to
AUDIO_RATIO0, AUDIO_RATIO1 = 2.0, 6.0
AUDIO_LOUD = 0.12                   # rms at which a sound is loud in absolute terms
AUDIO_REARM_RATIO = 1.5
AUDIO_MIN_BASE = 0.002
AUDIO_WARMUP_S = 1.0
AUDIO_MOMENT_MIN = 0.15
AUDIO_QUEUE = 600                   # ~12 s of chunks (21 ms each)
# frames for her one look
BEFORE_LEAD_S = 0.3                 # the "before" picture is the ring frame nearest `ts - 0.3`
BEFORE_MAX_AGE_S = 2.8              # ... and no older than this (the ring has 1 Hz frames)
KEEP_MOMENTS = 3
SCENE_MATCH = 10                    # dHash bits (of 64) within which a scene picture is "the same one seen again" (sensing)
SCENE_KEEP = 512                    # engineering: scene keyframes kept for one watching session (RAM, 2 ints each)
TRACE_KEEP = 480                    # engineering: per-sample strengths kept for `intensity` (~2 min at 4 Hz)
HIT_KEEP = 64                       # engineering: moment times kept for `intensity`
IDLE_WAIT_S = 0.5                   # sampler pause while gated off
COVER_S = 2.0                       # `covers` holds this long after the last active sample
THROTTLE_WINDOW = 24                # grab timings per throttle verdict
MIN_HZ = 1.0
DXGI_RETRY_S = 30.0                 # after a failed duplication the sampler uses GDI this long, then tries DXGI again
DXGI_STRIKES = 3                    # consecutive grab errors before DXGI is shelved (a single hiccup is only that sample)

_CFG_DEFAULTS = {"seyirci.enabled": False, "seyirci.sample_hz": 8.0, "seyirci.game_sample_hz": 4.0,
                 "seyirci.settle_max_sec": 0.4,
                 "seyirci.frame_long_edge": 1024, "seyirci.grab_ms_max": 6.0, "seyirci.grab_ms_max_slow": 25.0,
                 "seyirci.grab_method": "dxgi",
                 "omni.hide_self_from_capture": True, "hands.drift_counts": 4}


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x <= lo else hi if x >= hi else float(x)


def _cfg(key: str):
    try:
        from core import config

        return config.get(key)
    except (ImportError, KeyError, ValueError, TypeError):
        return _CFG_DEFAULTS.get(key)


def enabled() -> bool:
    return bool(_cfg("seyirci.enabled"))


def _log(msg: str, level: str = "info") -> None:
    try:
        from core.system_log import system_log

        system_log(level, "seyirci", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


# ---------------------------------------------------------------------------------------------------- features
@dataclass(frozen=True)
class Feat:
    luma: float
    sat: float
    hist: Any          # np.ndarray (HIST_BINS,), sums to 1
    gray: Any          # np.ndarray (h, w) float32 0..1
    dhash: int
    black: bool


def _dhash(gray) -> int:
    h8, w9 = (gray.shape[0] // 8) * 8, (gray.shape[1] // 9) * 9
    if h8 < 8 or w9 < 9:
        return 0
    blocks = gray[:h8, :w9].reshape(8, h8 // 8, 9, w9 // 9).mean(axis=(1, 3))
    bits = (blocks[:, :-1] > blocks[:, 1:]).astype(np.uint8).ravel()
    return int.from_bytes(np.packbits(bits).tobytes(), "big")


def features(rgb) -> Feat:
    """Features of one tiny RGB picture (uint8, h x w x 3)."""
    f = np.asarray(rgb).astype(np.float32)
    black = float(f.max()) < BLACK_MAX
    gray = (f[..., 0] * 0.299 + f[..., 1] * 0.587 + f[..., 2] * 0.114) / 255.0
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = float(np.mean((mx - mn) / np.maximum(mx, 1.0)))
    idx = np.minimum((gray * HIST_BINS).astype(np.int32), HIST_BINS - 1).ravel()
    hist = np.bincount(idx, minlength=HIST_BINS).astype(np.float32) / max(1, idx.size)
    return Feat(float(gray.mean()), sat, hist, gray.astype(np.float32), _dhash(gray), black)


def _hamming(a: int, b: int) -> int:
    return bin(int(a) ^ int(b)).count("1")


@dataclass(frozen=True)
class Hit:
    """A detected moment (before it gets an id): kind, strength 0..1 and the facts it carries."""
    tur: str
    guc: float
    fark: float = 0.0          # share of the picture that changed (mean abs difference to the previous sample, 0..1)
    parlaklik: float = 0.0     # signed change of the mean brightness against a moment ago
    doygunluk: float = 0.0     # signed change of the mean saturation
    el: float = 0.0            # 0..1 how much of the pixel change his own mouse travel explains (pan)
    kat: float = 0.0           # audio: level as a multiple of the ear's baseline
    dhash: int = 0             # visual: the picture's dHash at the moment (its scene key; 0 = audio)


class VisualDetector:
    """Rising-edge moment detector over the sample features (pure; the caller supplies time and his pan)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.prev_gray = None
        self.prev_hash: int | None = None
        self.base: tuple | None = None            # (luma, sat, hist) a moment ago
        self.act = {k: 0.02 for k in COMP}        # the screen's own recent activity per component
        self.n = 0
        self.armed = True
        self.last_t: float | None = None
        self.last_strength = 0.0

    def feed(self, ft: Feat, t: float, pan: float = 0.0) -> Hit | None:
        pan = _clamp(pan)
        if self.last_t is not None and t - self.last_t > GAP_RESET_S:
            self.reset()
        dt = 0.125 if self.last_t is None else max(0.005, min(GAP_RESET_S, t - self.last_t))
        self.last_t = t
        if self.prev_gray is None or self.base is None or self.prev_gray.shape != ft.gray.shape:
            self.prev_gray, self.prev_hash = ft.gray, ft.dhash
            self.base = (ft.luma, ft.sat, ft.hist)
            self.n = 1
            return None
        raw_pix = float(np.mean(np.abs(ft.gray - self.prev_gray)))
        raw = {"pix": raw_pix, "dh": _hamming(ft.dhash, self.prev_hash or 0) / 64.0,
               "luma": abs(ft.luma - self.base[0]), "sat": abs(ft.sat - self.base[1]),
               "hist": 0.5 * float(np.abs(ft.hist - self.base[2]).sum())}
        scale = 1.0 - PAN_CUT * pan
        strengths = {}
        for k, (lo, span) in COMP.items():
            v = raw[k] * (scale if k in PAN_SENSITIVE else 1.0)
            strengths[k] = _clamp((v - self.act[k] - lo) / span)
        s = max(strengths.values())
        hit = None
        if self.n >= WARMUP_SAMPLES:
            if self.armed and s >= MOMENT_MIN:
                self.armed = False
                hit = Hit(EKRAN, s, fark=raw_pix, parlaklik=ft.luma - self.base[0], doygunluk=ft.sat - self.base[1],
                          el=pan, dhash=ft.dhash)
            elif not self.armed and s < REARM:
                self.armed = True
        # the screen's own activity (slow) and what it looked like a moment ago (fast)
        decay = math.exp(-dt / BASE_TAU_S)
        for k in COMP:
            v = raw[k] * (scale if k in PAN_SENSITIVE else 1.0)
            cur = self.act[k] * decay                 # forgets slowly, follows a busier screen at once (as the reflex)
            self.act[k] = cur + ACT_ATTACK * (v - cur) if v > cur else cur
        a_f = 1.0 - math.exp(-dt / FAST_TAU_S)
        self.base = (self.base[0] + a_f * (ft.luma - self.base[0]), self.base[1] + a_f * (ft.sat - self.base[1]),
                     self.base[2] + a_f * (ft.hist - self.base[2]))
        self.prev_gray, self.prev_hash = ft.gray, ft.dhash
        self.n += 1
        self.last_strength = s
        return hit


class AudioDetector:
    """Onset detector over loopback chunk levels (rms 0..1). Digital silence (a zeroed chunk) is ignored."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.base: float | None = None
        self.first_t: float | None = None
        self.last_t: float | None = None
        self.armed = True
        self.last_ratio = 0.0                 # the latest level as a multiple of the ear's baseline (a sense reading)

    def feed(self, t: float, rms: float) -> Hit | None:
        try:
            level = float(rms)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(level) or level < 1e-6:
            return None                       # zeroed (she speaks) / nothing: neither an onset nor a baseline
        if self.last_t is not None and t - self.last_t > GAP_RESET_S:
            self.reset()
        dt = 0.021 if self.last_t is None else max(0.001, min(GAP_RESET_S, t - self.last_t))
        self.last_t = t
        if self.base is None:
            self.base, self.first_t = level, t
            return None
        ratio = level / max(self.base, AUDIO_MIN_BASE)
        self.last_ratio = ratio
        rel = _clamp((ratio - AUDIO_RATIO0) / (AUDIO_RATIO1 - AUDIO_RATIO0))
        strength = rel * (0.4 + 0.6 * _clamp(level / AUDIO_LOUD))
        hit = None
        if t - (self.first_t or t) >= AUDIO_WARMUP_S:
            if self.armed and strength >= AUDIO_MOMENT_MIN:
                self.armed = False
                hit = Hit(SES, strength, kat=ratio)
            elif not self.armed and ratio < AUDIO_REARM_RATIO:
                self.armed = True
        self.base += (1.0 - math.exp(-dt / AUDIO_TAU_S)) * (level - self.base)
        return hit


# ---------------------------------------------------------------------------------------------------- the sense
class Sense:
    """The sampler. Everything it touches is injected (tests drive fakes and a clock); the module singleton `SENSE` uses
    the real authorities."""

    def __init__(self, *, clock: Callable[[], float] | None = None, grab: Callable | None = None,
                 rect_fn: Callable | None = None, hands_fn: Callable | None = None,
                 gate_fn: Callable | None = None, publish: Callable[..., Any] | None = None,
                 log: Callable[[str], None] | None = None, cfg: Callable[[str], Any] | None = None,
                 ring: Any = None, big_grab: Callable | None = None, sleep: Callable[[float], None] | None = None,
                 primary_fn: Callable | None = None, release_fn: Callable[[], Any] | None = None,
                 game_fn: Callable[[], bool] | None = None):
        self.clock = clock or time.time
        self.game_fn = game_fn or _real_in_game
        self.in_game = False
        self.grab = grab or _real_grab
        self.rect_fn = rect_fn or _real_rect
        self.hands_fn = hands_fn or _real_hands
        self.gate_fn = gate_fn or _real_gate
        self.publish = publish or _publish
        self.log = log or _log
        self.cfg = cfg or _cfg
        self.ring = ring
        self.big_grab = big_grab or _real_big_grab
        self.sleep = sleep or time.sleep
        self.primary_fn = primary_fn or _real_primary
        self.release_fn = release_fn or release_dxgi
        self.vis = VisualDetector()
        self.aud = AudioDetector()
        self.audio: deque = deque(maxlen=AUDIO_QUEUE)
        self.moments: OrderedDict = OrderedDict()
        self._lock = threading.RLock()
        self.active = False
        self.last_active = -1e9
        self.last_sample_t = 0.0
        self.calm_n = 0
        self.hz: float | None = None
        self.grab_ms: deque = deque(maxlen=THROTTLE_WINDOW * 2)
        self.stats: dict[str, Any] = {"samples": 0, "moments": 0, "black": 0, "grab_fail": 0, "throttled": 0, "unchanged": 0,
                                    "gated": ""}
        self.last_ms = 0.0
        self.last_rect: tuple | None = None
        self.method = ""
        self._last_ft: Feat | None = None     # features of the last picture that really arrived (held while DXGI says "same")
        self.trace: deque = deque(maxlen=TRACE_KEEP)   # (t, visual strength) per sample: how busy the screen has been
        self.hits: deque = deque(maxlen=HIT_KEEP)      # (t, kind) of every moment born
        self.aud_last: tuple = (0.0, 0.0)              # (t, level / baseline) of the latest audio chunk
        # Scene memory of this watching session (from the sense waking to its gating off): one [t, dHash] keyframe per
        # visual moment, the hash refined to the settled picture. "Have I seen this picture already?" is a sense.
        self.session_t: float | None = None
        self.scenes: list[list] = []
        self._pending_scene: tuple | None = None       # (ani_id, keyframe, ts) waiting for the picture to settle

    # ------------------------------------------------------------------ audio (called on the PortAudio thread)
    def audio_rms(self, rms: float, ts: float) -> None:
        self.audio.append((ts, rms))

    # ------------------------------------------------------------------ rate
    def top_hz(self) -> float:
        """The configured top rate; while Eray plays a game the lower `seyirci.game_sample_hz` (his frame rate first)."""
        top = float(self.cfg("seyirci.sample_hz") or 8.0)
        if self.in_game:
            top = min(top, float(self.cfg("seyirci.game_sample_hz") or 4.0))
        return max(MIN_HZ, top)

    def period(self) -> float:
        top = self.top_hz()
        hz = min(self.hz, top) if self.hz is not None else top
        return 1.0 / max(MIN_HZ, hz)

    def grab_limit(self) -> float:
        """p90 limit (ms) of the CURRENT capture method: dxgi has its own tight one, the gdi / mss fallbacks a higher one."""
        if self.method in ("gdi", "mss"):
            return float(self.cfg("seyirci.grab_ms_max_slow") or 25.0)
        return float(self.cfg("seyirci.grab_ms_max") or 6.0)

    def _throttle(self) -> None:
        """Capture got slow: halve the rate (and log it); fast again: double back up to the configured rate."""
        if len(self.grab_ms) < THROTTLE_WINDOW:
            return
        xs = sorted(self.grab_ms)
        p90 = xs[min(len(xs) - 1, int(0.9 * len(xs)))]
        top = self.top_hz()
        cur = min(self.hz, top) if self.hz is not None else top
        lim = self.grab_limit()
        if p90 > lim and cur > MIN_HZ:
            self.hz = max(MIN_HZ, cur / 2.0)
            self.stats["throttled"] += 1
            self.log(f"yavasladi: kare yakalama p90 {p90:.1f} ms > {lim:.1f} -> {self.hz:.1f} Hz")
            self.grab_ms.clear()
        elif p90 < 0.5 * lim and cur < top:
            self.hz = min(top, cur * 2.0)
            self.log(f"hizlandi: kare yakalama p90 {p90:.1f} ms -> {self.hz:.1f} Hz")
            self.grab_ms.clear()

    # ------------------------------------------------------------------ one sample
    def reset(self) -> None:
        self.vis.reset()
        self.aud.reset()
        self.calm_n = 0
        self._last_ft = None

    def _release(self) -> None:
        try:
            self.release_fn()
        except Exception:  # noqa: BLE001 — a failing release never stops the sampler
            _swallowed()

    def step(self, now: float | None = None) -> list[dict]:
        """One sampler step: gate -> grab -> features -> moments (published). Returns the published payloads."""
        t = self.clock() if now is None else float(now)
        why = ""
        try:
            why = str(self.gate_fn() or "")
        except Exception:  # noqa: BLE001 — an unreadable gate = no sampling
            _swallowed()
            why = "kapı okunamadı"
        self.stats["gated"] = why
        if why:
            if self.active:
                self.reset()
                self._release()               # no duplication handle is held while the sense sleeps
            self.active = False
            self.audio.clear()
            self.session_t, self._pending_scene = None, None
            self.scenes.clear()               # the watching session ended: its scene memory goes with it
            return []
        if not self.active or self.session_t is None:
            self.session_t = t                # a watching session starts
        self.active = True
        self.last_active = t
        try:
            self.in_game = bool(self.game_fn())
        except Exception:  # noqa: BLE001 — unreadable = the normal rate (the throttle still guards the cost)
            _swallowed()
            self.in_game = False
        out: list[dict] = []
        hit = self._visual(t)
        if hit is not None:
            out.append(self._emit(hit, t))
        for h in self._drain_audio():
            out.append(self._emit(h[1], h[0]))
        return out

    def _visual(self, t: float) -> Hit | None:
        try:
            rect = self.rect_fn()
        except Exception:  # noqa: BLE001
            _swallowed()
            rect = None
        if rect is None:
            return None
        prev_rect, self.last_rect = self.last_rect, tuple(rect)
        if prev_rect is not None and prev_rect != self.last_rect:
            self.vis.reset()                  # another monitor is another picture: not a "jump" from the old one
            self.calm_n = 0
            self._last_ft = None
        try:
            got = self.grab(rect, SAMPLE_W, SAMPLE_H, str(self.cfg("seyirci.grab_method") or "dxgi"))
        except Exception:  # noqa: BLE001 — a failed grab is a missed sample
            _swallowed()
            got = None
        if got is None:
            self.stats["grab_fail"] += 1
            return None
        rgb, ms, method = got
        method = str(method)
        if method != self.method:
            self.grab_ms.clear()              # timings of another method say nothing about this one
        self.method = method
        if rgb is None:                       # DXGI: no new frame = the picture did not change
            self._hold(t)
            return None
        self.last_ms = float(ms)
        self.grab_ms.append(float(ms))        # the throttle sees the real cost of frames that arrived
        self._throttle()
        self.stats["samples"] += 1
        self.last_sample_t = t
        ft = features(rgb)
        self._last_ft = None if ft.black else ft
        if ft.black:
            self.stats["black"] += 1
            self.vis.reset()                  # the picture that comes back is not a "jump" from darkness
            self.calm_n = 0
            return None
        pan = self._pan(t)
        hit = self.vis.feed(ft, t, pan)
        self.calm_n = self.calm_n + 1 if self.vis.last_strength < MOMENT_MIN else 0
        self._settle_scene(ft, t)
        self.trace.append((t, float(self.vis.last_strength)))
        return hit

    def _hold(self, t: float) -> None:
        """DXGI had no new frame: the screen is exactly the last picture. No capture cost, no features, never a moment; the
        detector gets the same picture again so time passes for it (activity decays, the edge re-arms, no gap reset)."""
        self.stats["unchanged"] += 1
        ft = self._last_ft
        if ft is None:
            return None                       # nothing seen yet (or black): stay quiet
        self.last_sample_t = t
        self.vis.feed(ft, t, self._pan(t))
        self.calm_n = self.calm_n + 1 if self.vis.last_strength < MOMENT_MIN else 0
        self._settle_scene(ft, t)
        self.trace.append((t, float(self.vis.last_strength)))
        return None

    def _pan(self, t: float) -> float:
        try:
            counts = float(self.hands_fn(PAN_WINDOW_S) or 0.0)
        except Exception:  # noqa: BLE001 — no hand sense = no compensation
            _swallowed()
            return 0.0
        return _clamp(counts / PAN_FULL_COUNTS)

    def _drain_audio(self) -> list[tuple]:
        out = []
        while True:
            try:
                ts, rms = self.audio.popleft()
            except IndexError:
                break
            hit = self.aud.feed(float(ts), rms)
            if self.aud.last_t == float(ts):  # a chunk the ear really read (a zeroed one leaves it alone)
                self.aud_last = (float(ts), float(self.aud.last_ratio))
            if hit is not None:
                out.append((float(ts), hit))
        return out

    # ------------------------------------------------------------------ a moment
    def _emit(self, hit: Hit, ts: float) -> dict:
        ani_id = uuid.uuid4().hex[:8]
        rect = self.last_rect
        before = self._before(ts)
        sahne = self._scene_seen(ani_id, hit, ts) if hit.tur == EKRAN else {}
        kez = int(sahne.get("kez") or 1)
        # Habituation (perception, not a quota): a picture seen again in this session is a weaker stimulus. The roll on
        # it stays hers (`initiative.moment`); the raw strength rides along as `guc_ham`.
        guc = hit.guc / kez
        with self._lock:
            self.moments[ani_id] = {"ts": ts, "tur": hit.tur, "rect": rect, "before": before, "sahne": sahne}
            while len(self.moments) > KEEP_MOMENTS:
                self.moments.popitem(last=False)
        self.stats["moments"] += 1
        self.hits.append((float(ts), hit.tur))
        payload = dict(v=1, ani_id=ani_id, tur=hit.tur, guc=round(guc, 3), guc_ham=round(hit.guc, 3),
                       fark=round(hit.fark, 3), parlaklik=round(hit.parlaklik, 3), doygunluk=round(hit.doygunluk, 3),
                       el_hareketi=round(hit.el, 2), kat=round(hit.kat, 1), ts=ts,
                       monitor=",".join(str(int(x)) for x in rect) if rect else "",
                       sahne_kez=kez, sahne_sira=int(bool(sahne.get("sira"))),
                       sahne_ilk_sn=float(sahne.get("ilk_sn") or 0.0))
        self.log(f"ani tur={hit.tur} guc={guc:.2f} ham={hit.guc:.2f} sahne_kez={kez} fark={hit.fark:.2f}"
                 f" el={hit.el:.2f} ms={self.last_ms:.1f} id={ani_id}")
        try:
            self.publish(**payload)
        except Exception:  # noqa: BLE001 — a subscriber's error never stops the sampler
            _swallowed()
        return payload

    # ------------------------------------------------------------------ scene memory (this watching session)
    def _scene_fact(self, entry: list) -> dict:
        """How often the picture of keyframe `entry` was seen before it in this session: `kez` (1 = first time),
        `ilk_sn` / `son_sn` (seconds since the first / latest earlier sighting), `sira` (the picture before it also
        came right before an earlier sighting: the sequence repeats). A fact; 0 tokens."""
        idx = next((i for i, e in enumerate(self.scenes) if e is entry), -1)
        if idx < 0:
            return {"kez": 1}
        t, h = entry
        same = [i for i in range(idx) if _hamming(self.scenes[i][1], h) <= SCENE_MATCH]
        out: dict = {"kez": 1 + len(same)}
        if same:
            out["ilk_sn"] = round(max(0.0, t - self.scenes[same[0]][0]), 1)
            out["son_sn"] = round(max(0.0, t - self.scenes[same[-1]][0]), 1)
            if idx > 0:
                ph = self.scenes[idx - 1][1]
                out["sira"] = any(i > 0 and _hamming(self.scenes[i - 1][1], ph) <= SCENE_MATCH for i in same)
        return out

    def _scene_seen(self, ani_id: str, hit: Hit, ts: float) -> dict:
        """Keyframe this visual moment's picture and read how often it was seen (the hash is refined when it settles)."""
        entry = [float(ts), int(hit.dhash)]
        self.scenes.append(entry)
        if len(self.scenes) > SCENE_KEEP:
            del self.scenes[:len(self.scenes) - SCENE_KEEP]
        self._pending_scene = (ani_id, entry, float(ts))
        return self._scene_fact(entry)

    def _settle_scene(self, ft: Feat, t: float) -> None:
        """The picture after a moment has settled (two calm samples): its hash is the scene's key; the fact is re-read
        for the look (`moment_info(ani_id)["sahne"]`). A cut sample can be a blend of two shots."""
        p = self._pending_scene
        if p is None or self.calm_n < 2 or t <= p[2]:
            return
        self._pending_scene = None
        ani_id, entry, _ts = p
        entry[1] = int(ft.dhash)
        fact = self._scene_fact(entry)
        with self._lock:
            slot = self.moments.get(ani_id)
            if slot is not None:
                slot["sahne"] = fact

    def _before(self, ts: float) -> bytes | None:
        """The ring frame nearest `ts - 0.3` (RAM; 1 Hz frames of the PRIMARY monitor). A game on another monitor has no
        true "before" picture: then none (her look gets one picture, honestly)."""
        try:
            rect = self.last_rect
            prim = self.primary_fn()
            if rect is None or prim is None or tuple(rect) != tuple(prim):
                return None
            ring = self.ring
            if ring is None:
                from perception.frame_ring import RING as ring
            frames = ring.between(ts - BEFORE_MAX_AGE_S, ts)
            if not frames:
                return None
            want = ts - BEFORE_LEAD_S
            return min(frames, key=lambda f: abs(f.ts - want)).jpeg
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def frames(self, ani_id: str, wait: bool = True) -> tuple:
        """(before_jpeg | None, after_jpeg | None) for her one look. "after" is one fresh grab of the game monitor once the
        jolt has settled (two calm samples after the moment, at most `seyirci.settle_max_sec` after it). RAM only."""
        with self._lock:
            slot = self.moments.get(str(ani_id))
        if slot is None:
            return None, None
        ts = float(slot["ts"])
        if wait:
            deadline = ts + float(self.cfg("seyirci.settle_max_sec") or 0.4)
            while self.clock() < deadline and not (self.calm_n >= 2 and self.last_sample_t > ts):
                self.sleep(0.02)
        after = None
        rect = slot.get("rect")
        if rect is not None:
            try:
                after = self.big_grab(tuple(rect), int(self.cfg("seyirci.frame_long_edge") or 1024))
            except Exception:  # noqa: BLE001
                _swallowed()
        slot["after_t"] = self.clock()
        return slot.get("before"), after

    def moment_info(self, ani_id: str) -> dict | None:
        with self._lock:
            slot = self.moments.get(str(ani_id))
            return dict(slot) if slot else None

    # ------------------------------------------------------------------ introspection
    def covers(self, kind: str) -> bool:
        """True while this sense is the one source of that kind of stimulus (the 1 Hz paths of the reflex stand down)."""
        return kind in KINDS and self.active and (self.clock() - self.last_active) <= COVER_S

    def status(self) -> dict:
        xs = sorted(self.grab_ms)
        p = (lambda q: round(xs[min(len(xs) - 1, int(q * len(xs)))], 2)) if xs else (lambda q: 0.0)
        return {"on": _ON, "active": self.active, "hz": round(1.0 / self.period(), 1), "in_game": self.in_game,
                "method": self.method,
                "grab_ms_p50": p(0.5), "grab_ms_p90": p(0.9), "grab_ms_limit": self.grab_limit(),
                "last_rect": self.last_rect, **self.stats}

    def intensity(self, window_s: float = 20.0, now: float | None = None) -> dict:
        """How busy his screen and the game's sound have been (facts for a mind deciding WHEN to talk; 0 tokens). Keys:
        `aktif` (the sense is sampling), `simdi` (the latest visual strength, against the screen's own recent activity),
        `ort` / `tepe` (mean / peak strength over the window), `ekran_ani` / `ses_ani` (moments born in the window),
        `son_ani_sn` (seconds since the latest moment, None = none kept), `ses_kat` (latest audio level as a multiple of
        the ear's baseline, 0 = unknown), `sakin_ornek` (consecutive calm samples), `pencere_sn`. Never raises."""
        t = self.clock() if now is None else float(now)
        w = max(0.5, float(window_s))
        try:
            trace = [s for ts, s in list(self.trace) if t - w <= ts <= t]
            hits = list(self.hits)
        except RuntimeError:                  # mutated while copied (sampler thread): one more try is enough
            trace = [s for ts, s in list(self.trace) if t - w <= ts <= t]
            hits = list(self.hits)
        last_hit = max((ts for ts, _k in hits), default=None)
        aud_t, aud_r = self.aud_last
        return {"aktif": bool(self.active), "pencere_sn": w,
                "simdi": float(self.vis.last_strength) if trace else 0.0,
                "ort": (sum(trace) / len(trace)) if trace else 0.0, "tepe": max(trace, default=0.0),
                "ekran_ani": sum(1 for ts, k in hits if k == EKRAN and t - w <= ts <= t),
                "ses_ani": sum(1 for ts, k in hits if k == SES and t - w <= ts <= t),
                "son_ani_sn": None if last_hit is None else max(0.0, t - last_hit),
                "ses_kat": float(aud_r) if aud_t and t - aud_t <= COVER_S else 0.0,
                "sakin_ornek": int(self.calm_n), "ornek": len(trace)}


# ---------------------------------------------------------------------------------------------------- real world
def _publish(**payload) -> None:
    from core import bus

    bus.publish(bus.SAHNE_ANI, **payload)


def _real_gate() -> str:
    """"" = sample, else why not (power gating: CPU, not a decision about her). Cheap reads; cached ~1 s."""
    now = time.monotonic()
    c = _GATE_CACHE
    if now - c["at"] < 1.0:
        return c["why"]
    c["why"] = _gate_now()
    c["at"] = now
    return c["why"]


_GATE_CACHE: dict = {"at": -1e9, "why": "kapali"}


def _gate_now() -> str:
    if not enabled():
        return "kapali (seyirci.enabled)"
    try:
        from perception import omni_watch

        if not omni_watch._state.get("running"):
            return "omni kapali"
        if omni_watch._state.get("paused"):
            return f"omni durdu ({omni_watch._state.get('paused')})"
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return "omni okunamadi"
    try:
        from core import presence

        if presence.is_away():
            return "eray yok"
    except (ImportError, AttributeError):
        _swallowed()
        return "varlik okunamadi"
    try:
        from core.mind import initiative
        from perception import watch_activity

        act = str(initiative.work_activity() or "")
        if act not in watch_activity.BAGLAMLAR:
            return f"etkinlik: {act or '?'}"
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return "etkinlik okunamadi"
    try:
        from core import play

        if play.current() is not None:
            return "oyun oturumu suruyor"
    except (ImportError, AttributeError):
        _swallowed()
    return ""


def _real_in_game() -> bool:
    """Is the activity she is watching his game (`initiative.work_activity() == "oyun"`)? A lock and a read."""
    from core.mind import initiative

    return str(initiative.work_activity() or "") == "oyun"


def _real_hands(window_s: float) -> float:
    """His mouse travel (raw counts) over the last `window_s`, 0 when the sense is not there or it was below the noise."""
    from perception import hand_sense

    h = hand_sense.since(hand_sense.now() - float(window_s))
    if not h.available:
        return 0.0
    floor = int(_cfg("hands.drift_counts") or 4)
    return float(h.travel) if h.peak_travel >= floor else 0.0


# --- Windows plumbing (ctypes; no handle to any game, only the desktop's own DC and monitor geometry) ---------------
_U32: list = []


def _user32():
    """A PRIVATE user32 handle: the argtypes / restype set below must not leak to the process-wide `windll.user32`
    (window_state's own GetMonitorInfoW struct broke once this module had set a different one)."""
    import ctypes

    if not _U32:
        _U32.append(ctypes.WinDLL("user32"))
    return _U32[0]


_G32: list = []


def _gdi32():
    """A PRIVATE gdi32 handle (same reason as `_user32`)."""
    import ctypes

    if not _G32:
        _G32.append(ctypes.WinDLL("gdi32"))
    return _G32[0]


def _monitor_info():
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    return MONITORINFO


def _rect_of_monitor(hmon) -> tuple | None:
    import ctypes

    mi_t = _monitor_info()
    u = _user32()
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(mi_t)]
    mi = mi_t()
    mi.cbSize = ctypes.sizeof(mi_t)
    if not hmon or not u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return None
    r = mi.rcMonitor
    return int(r.left), int(r.top), int(r.right), int(r.bottom)


def _monitor_rect_of(hwnd: int) -> tuple | None:
    import ctypes
    from ctypes import wintypes

    u = _user32()
    u.MonitorFromWindow.restype = ctypes.c_void_p
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    return _rect_of_monitor(u.MonitorFromWindow(hwnd, 2))       # MONITOR_DEFAULTTONEAREST


def _real_primary() -> tuple | None:
    """The primary monitor's rect (what the 1 Hz ring frames show)."""
    try:
        import ctypes
        from ctypes import wintypes

        u = _user32()
        u.MonitorFromPoint.restype = ctypes.c_void_p
        u.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        return _rect_of_monitor(u.MonitorFromPoint(wintypes.POINT(0, 0), 1))   # MONITOR_DEFAULTTOPRIMARY
    except (ImportError, OSError, AttributeError, ValueError):
        _swallowed()
        return None


_LAST_GAME_RECT: dict = {"rect": None}


def _foreground_hwnd() -> int:
    import ctypes

    u = _user32()
    u.GetForegroundWindow.restype = ctypes.c_void_p
    return int(u.GetForegroundWindow() or 0)


def _own_hwnds() -> set:
    try:
        from body import pet_windows

        return {int(h) for h in (pet_windows.get_own_hwnds() or ())}
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return set()


def _covering() -> list:
    """[(hwnd, monitor rect)] of the monitors whose top visible window covers the whole monitor (Lucy's own excluded)."""
    try:
        from tools import window_state

        return list(window_state.covering_windows(_own_hwnds()))
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return []


def _watched_rect() -> tuple | None:
    """The monitor of the media window she is watching with him (watch_activity knows it while watching), else None."""
    try:
        import ctypes
        from ctypes import wintypes

        from perception import watch_activity

        r = (watch_activity.izlenen() or {}).get("rect")
        if not r:
            return None
        u = _user32()
        u.MonitorFromPoint.restype = ctypes.c_void_p
        u.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        pt = wintypes.POINT((int(r[0]) + int(r[2])) // 2, (int(r[1]) + int(r[3])) // 2)
        return _rect_of_monitor(u.MonitorFromPoint(pt, 2))     # MONITOR_DEFAULTTONEAREST
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return None


def _real_rect() -> tuple | None:
    """The monitor where the watched thing is. In order: the foreground window when it covers its monitor (full screen /
    borderless); the monitor of the media window she is watching (watch_activity); a monitor whose top window covers it
    (the last pick when still one, so two covering windows do not flip it); else the FOREGROUND window's monitor (the
    game, on any monitor). Claude or a browser in front on another monitor no longer hides a full-screen picture (live
    bench 2026-12-13). While one of her own windows is in front the last pick stays (as Omni does with the activity)."""
    fg = _foreground_hwnd()
    own = fg in _own_hwnds() if fg else False
    covering = _covering()
    pick = None
    if fg and not own:
        pick = next((m for h, m in covering if h == fg), None)
    if pick is None:
        pick = _watched_rect()
    if pick is None and covering:
        mons = [m for _h, m in covering]
        pick = _LAST_GAME_RECT["rect"] if _LAST_GAME_RECT["rect"] in mons else mons[0]
    if pick is None and fg and not own:
        pick = _monitor_rect_of(fg)
    if pick is not None:
        _LAST_GAME_RECT["rect"] = pick
        return pick
    return _LAST_GAME_RECT["rect"] or _real_primary()


class _Gdi:
    """GDI StretchBlt of a monitor rect straight to a tiny DIB section (HALFTONE). No handle to any other process."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self.ct, self.wt = ctypes, wintypes
        u, g = _user32(), _gdi32()   # PRIVATE handles: the argtypes below must not reach the shared windll
        vp = ctypes.c_void_p
        u.GetDC.restype, u.GetDC.argtypes = vp, [vp]
        u.ReleaseDC.argtypes = [vp, vp]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = vp, [vp]
        g.DeleteDC.argtypes = [vp]
        g.SelectObject.restype, g.SelectObject.argtypes = vp, [vp, vp]
        g.DeleteObject.argtypes = [vp]
        g.SetStretchBltMode.argtypes = [vp, ctypes.c_int]
        g.SetBrushOrgEx.argtypes = [vp, ctypes.c_int, ctypes.c_int, vp]
        g.StretchBlt.argtypes = [vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, vp, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        g.CreateDIBSection.restype = vp
        g.CreateDIBSection.argtypes = [vp, vp, wintypes.UINT, ctypes.POINTER(vp), vp, wintypes.DWORD]
        self.u, self.g = u, g

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]

        self.Hdr = BITMAPINFOHEADER

    def grab(self, rect: tuple, w: int, h: int):
        ct = self.ct
        left, top, right, bottom = (int(x) for x in rect)
        sw, sh = right - left, bottom - top
        if sw <= 0 or sh <= 0:
            return None
        u, g = self.u, self.g
        src = u.GetDC(None)
        if not src:
            return None
        mem = hbm = old = None
        try:
            mem = g.CreateCompatibleDC(src)
            hdr = self.Hdr(ct.sizeof(self.Hdr), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
            bits = ct.c_void_p()
            hbm = g.CreateDIBSection(src, ct.byref(hdr), 0, ct.byref(bits), None, 0)
            if not hbm or not bits.value:
                return None
            old = g.SelectObject(mem, hbm)
            g.SetStretchBltMode(mem, 4)           # HALFTONE
            g.SetBrushOrgEx(mem, 0, 0, None)
            if not g.StretchBlt(mem, 0, 0, w, h, src, left, top, sw, sh, 0x00CC0020):    # SRCCOPY
                return None
            raw = (ct.c_ubyte * (w * h * 4)).from_address(bits.value)
            arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
            return arr[:, :, 2::-1].copy()       # BGRA -> RGB
        finally:
            if old:
                g.SelectObject(mem, old)
            if hbm:
                g.DeleteObject(hbm)
            if mem:
                g.DeleteDC(mem)
            u.ReleaseDC(None, src)


_GDI: dict = {"obj": None, "bad": 0}


def grab_gdi(rect: tuple, w: int = SAMPLE_W, h: int = SAMPLE_H):
    """RGB uint8 (h, w, 3) of `rect` via GDI, or None."""
    if _GDI["obj"] is None:
        _GDI["obj"] = _Gdi()
    return _GDI["obj"].grab(rect, w, h)


def grab_mss(rect: tuple, w: int = SAMPLE_W, h: int = SAMPLE_H):
    """RGB uint8 (h, w, 3) of `rect` via mss: the whole monitor, then strided sampling to ~w x h (cheaper than a mean)."""
    import mss

    left, top, right, bottom = (int(x) for x in rect)
    with mss.mss() as sct:
        raw = sct.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
    arr = np.asarray(raw)                          # BGRA, h x w x 4
    sy, sx = max(1, arr.shape[0] // h), max(1, arr.shape[1] // w)
    return arr[::sy, ::sx, 2::-1][:h, :w].copy()


class _DxgiOpenError(RuntimeError):
    """The duplication of a monitor could not be set up (no dxcam output for the rect, or `dxcam.create` failed)."""


class _Dxgi:
    """DXGI desktop duplication of ONE monitor through `dxcam`: read-only, a GPU copy, no handle to any other process.

    One camera at a time: it follows the monitor of the foreground window (a different rect = release, make a new one).
    Frames come as BGRA views (no colour conversion of the whole frame) and are cut to the tiny picture by strided
    slicing (~0.02 ms; `cv2.resize(INTER_AREA)` of 1080p costs ~1.9 ms, 80 times more, for a picture that only feeds
    difference features). `grab` returns None when DXGI has no new frame since the last call."""

    def __init__(self) -> None:
        import dxcam

        self.dx = dxcam
        self.cam: Any = None
        self.rect: tuple | None = None

    def _locate(self, rect: tuple) -> tuple[int, int]:
        """(device, output) of the DXGI output with the biggest overlap with `rect` (an exact monitor rect overlaps fully)."""
        left, top, right, bottom = rect
        want = max(1, (right - left) * (bottom - top))
        best, best_a = None, 0
        fac = getattr(self.dx, "__factory", None) or self.dx.DXFactory()     # the module's own (DXFactory() prints a warning)
        for di, outs in enumerate(fac.outputs):
            for oi, out in enumerate(outs):
                out.update_desc()
                d = out.desc.DesktopCoordinates
                a = max(0, min(right, d.right) - max(left, d.left)) * max(0, min(bottom, d.bottom) - max(top, d.top))
                if a > best_a:
                    best, best_a = (di, oi), a
        if best is None or best_a < 0.5 * want:
            raise _DxgiOpenError(f"no dxgi output for {rect}")
        return best

    def close(self) -> None:
        cam, self.cam, self.rect = self.cam, None, None
        if cam is not None:
            try:
                cam.release()
            except Exception:  # noqa: BLE001 — dxcam raises untyped errors; a release that fails leaves nothing to do
                _swallowed()

    def _connect(self, rect: tuple) -> None:
        self.close()
        try:
            di, oi = self._locate(rect)
            self.cam = self.dx.create(device_idx=di, output_idx=oi, output_color="BGRA")
        except _DxgiOpenError:
            raise
        except Exception as exc:  # noqa: BLE001 — dxcam / comtypes raise untyped errors at creation
            raise _DxgiOpenError(f"{type(exc).__name__}: {exc}") from exc
        self.rect = rect

    def grab(self, rect: tuple, w: int, h: int):
        rect = tuple(int(x) for x in rect)
        if self.cam is None or self.rect != rect or getattr(self.cam, "is_released", False):
            self._connect(rect)
        frame = self.cam.grab(copy=False)            # a view of dxcam's own buffer; None = no new frame
        if frame is None:
            return None
        sy, sx = max(1, frame.shape[0] // h), max(1, frame.shape[1] // w)
        tiny = frame[::sy, ::sx][:h, :w]
        tiny = tiny[..., 2::-1] if tiny.shape[2] == 4 else tiny[..., ::-1]     # BGRA / BGR -> RGB
        return np.ascontiguousarray(tiny)             # our own small copy: nothing keeps dxcam's buffer

    def grab_full(self, rect: tuple):
        """The whole monitor as RGB uint8 (our own copy), None = no new frame since the last grab. One per look."""
        rect = tuple(int(x) for x in rect)
        if self.cam is None or self.rect != rect or getattr(self.cam, "is_released", False):
            self._connect(rect)
        frame = self.cam.grab(copy=False)
        if frame is None:
            return None
        rgb = frame[..., 2::-1] if frame.shape[2] == 4 else frame[..., ::-1]
        return np.ascontiguousarray(rgb)


_DXGI: dict = {"obj": None, "gone": False, "retry_at": 0.0, "strikes": 0, "told": ""}
_DXGI_LOCK = threading.Lock()


def grab_dxgi(rect: tuple, w: int = SAMPLE_W, h: int = SAMPLE_H):
    """RGB uint8 (h, w, 3) of `rect` via DXGI duplication, None = no new frame (nothing changed); raises when it cannot."""
    with _DXGI_LOCK:
        if _DXGI["obj"] is None:
            _DXGI["obj"] = _Dxgi()
        return _DXGI["obj"].grab(rect, w, h)


def grab_dxgi_full(rect: tuple):
    """RGB uint8 of the whole `rect` monitor via the same DXGI duplication, None = no new frame; raises when it cannot."""
    with _DXGI_LOCK:
        if _DXGI["obj"] is None:
            _DXGI["obj"] = _Dxgi()
        return _DXGI["obj"].grab_full(rect)


def release_dxgi() -> None:
    """Release the duplication handle (idempotent): the sense gates off, the thread ends, the process stops."""
    with _DXGI_LOCK:
        obj, _DXGI["obj"] = _DXGI["obj"], None
        if obj is not None:
            obj.close()


def _dxgi_usable() -> bool:
    return not _DXGI["gone"] and time.monotonic() >= _DXGI["retry_at"]


def _dxgi_failed(exc: BaseException) -> None:
    """A grab error is that sample's problem (GDI takes it); an open error or repeated errors shelve DXGI for a while."""
    d = _DXGI
    d["strikes"] += 1
    if not (isinstance(exc, (ImportError, _DxgiOpenError)) or d["strikes"] >= DXGI_STRIKES):
        return
    release_dxgi()
    d["strikes"] = 0
    if isinstance(exc, ImportError):
        d["gone"] = True                              # no dxcam in this Python: never again
    else:
        d["retry_at"] = time.monotonic() + DXGI_RETRY_S
    key = type(exc).__name__
    if d["told"] != key:                              # once per kind of failure, not per sample
        d["told"] = key
        _log(f"dxgi yakalama kurulamadi ({key}: {str(exc)[:120]}), gdi kullaniliyor", "warning")


def _mask_own_small(arr, rect: tuple) -> None:
    """Only when her windows are not hidden from capture: black out her windows (scaled to the tiny picture)."""
    try:
        from body import pet_windows

        h, w = arr.shape[:2]
        left, top, right, bottom = rect
        sx, sy = w / max(1, right - left), h / max(1, bottom - top)
        for hwnd in pet_windows.get_own_hwnds() or ():
            r = pet_windows.get_window_rect(int(hwnd))
            if r is None:
                continue
            x1, y1 = int((r.left - left) * sx), int((r.top - top) * sy)
            x2, y2 = int((r.right - left) * sx), int((r.bottom - top) * sy)
            if x2 > 0 and y2 > 0 and x1 < w and y1 < h:
                arr[max(0, y1):min(h, y2), max(0, x1):min(w, x2)] = 0
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()


def _real_grab(rect: tuple, w: int, h: int, method: str = "dxgi"):
    """(rgb, ms, method) or None. rgb None = DXGI had no new frame (the picture did not change). `dxgi` falls back to gdi
    and `gdi` to mss (each logs once)."""
    t0 = time.perf_counter()
    arr, used, no_frame = None, method, False
    if method == "dxgi":
        if _dxgi_usable():
            try:
                arr = grab_dxgi(rect, w, h)
                _DXGI["strikes"] = 0
                no_frame = arr is None
            except Exception as exc:  # noqa: BLE001 — dxcam raises untyped errors; any of them means "use GDI for now"
                _swallowed()
                _dxgi_failed(exc)
                arr = None
        if arr is None and not no_frame:
            method = used = "gdi"
    if no_frame:
        return None, (time.perf_counter() - t0) * 1000.0, "dxgi"
    if method == "gdi" and _GDI["bad"] < 3:
        try:
            arr = grab_gdi(rect, w, h)
        except (OSError, AttributeError, ValueError, TypeError):
            _swallowed()
            arr = None
        if arr is None:
            _GDI["bad"] += 1
            if _GDI["bad"] == 3:
                _log("gdi yakalama calismadi, mss kullaniliyor", "warning")
    if arr is None:
        used = "mss"
        arr = grab_mss(rect, w, h)
    ms = (time.perf_counter() - t0) * 1000.0
    if arr is not None and not bool(_cfg("omni.hide_self_from_capture")):
        _mask_own_small(arr, rect)
    return (arr, ms, used) if arr is not None else None


def _big_dxgi(rect: tuple):
    """RGB array of the monitor through DXGI when the sampler uses it, else None (mss then). A black picture (a copy the
    game's present mode hid) or "no new frame" is None too. Its errors are this look's only: they never shelve DXGI."""
    if str(_cfg("seyirci.grab_method") or "dxgi") != "dxgi" or not _dxgi_usable():
        return None
    try:
        arr = grab_dxgi_full(rect)
    except Exception:  # noqa: BLE001 — dxcam raises untyped errors; mss takes this look
        _swallowed()
        return None
    if arr is None or arr.size == 0 or int(arr[::8, ::8].max()) < BLACK_MAX:
        return None
    return arr


def _big_mss(mon: dict):
    import mss
    from PIL import Image

    with mss.mss() as sct:
        raw = sct.grab(mon)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def _real_big_grab(rect: tuple, long_edge: int) -> bytes | None:
    """One fresh JPEG (q75) of the monitor, long edge `long_edge`, her own windows masked like every other look. DXGI
    first (what the sampler saw; a full-screen game's flip-model picture), mss as the fallback."""
    from PIL import Image

    left, top, right, bottom = (int(x) for x in rect)
    mon = {"left": left, "top": top, "width": right - left, "height": bottom - top}
    arr = _big_dxgi((left, top, right, bottom))
    img = Image.fromarray(arr) if arr is not None else _big_mss(mon)
    edge = max(img.width, img.height)
    if edge > long_edge:
        r = long_edge / float(edge)
        img = img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))), Image.Resampling.BILINEAR)
    try:
        from tools.video import _mask_own_windows

        _mask_own_windows(img, mon)
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------- module surface
SENSE = Sense()
_ON = False                       # set by start(): the audio callback does nothing at all while off
_THREAD: dict = {"th": None, "stop": None}


def set_sense(sense: Sense | None) -> Sense:
    """Tests: replace the module sense (None = a fresh real one)."""
    global SENSE
    SENSE = sense or Sense()
    return SENSE


def audio_rms(rms: float, ts: float) -> None:
    """Called from the loopback callback for every chunk. A deque append and nothing else."""
    if _ON:
        SENSE.audio_rms(rms, ts)


def covers(kind: str) -> bool:
    return SENSE.covers(kind)


def frames(ani_id: str, wait: bool = True) -> tuple:
    return SENSE.frames(ani_id, wait)


def moment_info(ani_id: str) -> dict | None:
    return SENSE.moment_info(ani_id)


def session_started() -> float | None:
    """When the current watching session of this sense began (None while it is gated off)."""
    return SENSE.session_t


def status() -> dict:
    return SENSE.status()


def intensity(window_s: float = 20.0, now: float | None = None) -> dict:
    return SENSE.intensity(window_s, now)


def should_run() -> str:
    """"" when the sampler would sample now, else why not (the gate)."""
    return _gate_now()


def _loop(stop: threading.Event) -> None:
    try:
        while not stop.is_set():
            t0 = time.perf_counter()
            try:
                SENSE.step()
            except Exception as exc:  # noqa: BLE001 — the sampler never dies of one bad sample
                _swallowed()
                _log(f"ornekleme hatasi: {type(exc).__name__}: {exc}", "warning")
            dt = time.perf_counter() - t0
            stop.wait(IDLE_WAIT_S if not SENSE.active else max(0.005, SENSE.period() - dt))
    finally:
        SENSE._release()                  # the thread that used the duplication hands it back


def start() -> bool:
    """Start the sampler thread when `seyirci.enabled` (read once, at Omni start). False = off: no thread, no audio
    appends, the world is exactly as before."""
    global _ON
    if not enabled():
        return False
    if _THREAD["th"] is not None and _THREAD["th"].is_alive():
        return True
    try:
        from perception import hand_sense

        hand_sense.ensure()
    except (ImportError, AttributeError, OSError, RuntimeError):
        _swallowed()
    stop_ev = threading.Event()
    th = threading.Thread(target=_loop, args=(stop_ev,), name="fast-sense", daemon=True)
    _THREAD.update(th=th, stop=stop_ev)
    _ON = True
    th.start()
    _log(f"basladi ({SENSE.cfg('seyirci.sample_hz')} Hz, {SENSE.cfg('seyirci.grab_method')})")
    return True


def stop() -> None:
    global _ON
    _ON = False
    ev, th = _THREAD.get("stop"), _THREAD.get("th")
    if ev is not None:
        ev.set()
    if th is not None and th is not threading.current_thread():
        th.join(0.5)   # engineering: no second sampler during a quick stop -> start
    _THREAD.update(th=None, stop=None)
    SENSE.active = False
    SENSE.reset()
    SENSE.audio.clear()
    SENSE._release()                      # idempotent; waits for an in-flight grab (the lock), then frees the handle


from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="fast_sense",
    summary="instant spectator sense: sudden screen / sound moments as facts (0 tokens), 8 Hz tiny frames of the "
            "foreground monitor + loopback level; switch `seyirci.enabled`",
    reads=("omni_watch", "presence", "initiative", "play", "hand_sense", "frame_ring"),
    writes=("moment_slot",),
    subscribes=(),
    publishes=(_bus.SAHNE_ANI,),
    flag="",       # the one switch is the setting `seyirci.enabled` (core/config.py)
    shutdown=stop,
))
