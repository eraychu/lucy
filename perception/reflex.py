"""Reflex layer (vision §8C.6, 0 tokens): the fast bodily reactions that need no thinking.

A sudden loud sound, the mouse rushing at her, a jolt on the screen: her eyes go there and, if it was big and she was
open to it, her face startles for an instant. No model is asked; the brain only comes in if she decides to TALK about
it ("that noise made me jump"). She can, because every reflex enters her own body record (`gesture.note_reflex` ->
`recent_body_line`, the line her consciousness block carries) and is published as `beden.refleks`.

It is not a table "event X -> gesture Y". A stimulus is described by its FEATURES (kind, strength 0..1, where it
came from, how new it still is) and goes through her INNER STATE:

    drive = strength x novelty x responsiveness            (all 0..1-ish, continuous)

* novelty = 1 - habituation of that kind of stimulus. Habituation is an inner-state variable of the natural flow
  of the inner world (every perceived stimulus raises it, it decays with its own time constant): the third bang in
  a minute hardly moves her, the first one after a calm hour does. It is NOT a cooldown or "at most N per minute".
* responsiveness comes from the authorities that know her state: energy / anger / flustered (soul/mood), body
  fatigue (core/mind/motion), absorption in a task (core/mind/body_urge.heavy_work), the hurt she carries (a sulking
  Lucy keeps her body still), drowsiness (the voice loop's sleep), media playing (a video's own cuts are not a window
  popping up). The same bang makes a calm, idle Lucy glance and flinch; an absorbed one barely flicks her eyes.
* firing is probabilistic (drive / EYE_FULL), the response is graded by the drive: below DRIVE_MIN nothing reaches the
  body, then the eyes, and only a strong drive adds a brief face flicker (B19: a `surprised` face on every touch looked
  wrong, so the face is the rare, strong tier and never repaints an angry / sulking / hurt face).

She never fights a deliberate act: asleep or being held / dropped = inert; while she speaks or a gesture is still
running the reflex yields (the stimulus is still perceived, so it still habituates). Eray's switch-off list
(`config/body_off.json`: keys `refleks`, `refleks_goz`, `refleks_yuz`) and the flag `beden.refleks` switch it off.

Stimuli in v1 are the signals that already exist on the bus (`SAHNE_ANI` from the instant spectator sense, when it runs,
replaces the 1 Hz sound / screen paths): `AUDIO_SPIKE` (system sound onset vs its baseline,
published by perception/attention), `SCREEN_CHANGED` (a large frame difference, perception/omni_watch) and `USER_GAZE`
(cursor position in her window's normalised space; the shell's cursor tick must publish it, see report). The body
channels are the existing authorities only: `body/gaze.py` slot `refleks` (short ttl: the glance ends by itself,
whatever deliberate gaze was there comes back) and `jarvis_bridge.set_emotion` (a held face flicker, then the mood face
is pushed back through `core/emotion_sync`).
"""
from __future__ import annotations

import math
import os
import random
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from core.jarvis_log import swallowed as _swallowed

SES, IMLEC, EKRAN = "ses", "imlec", "ekran"
KINDS = (SES, IMLEC, EKRAN)
GAZE_WHY = "refleks"
OFF_ALL, OFF_EYES, OFF_FACE = "refleks", "refleks_goz", "refleks_yuz"   # keys of config/body_off.json "kapali"

# --- numbers: the natural flow of her inner world (shape of the reaction), none is a quota or a gap between reflexes ---
# Habituation per kind: (step, tau_sn). Each perceived stimulus raises h by step*(0.5+0.5*strength)*(1-h); h decays
# with tau. A bang is forgotten faster than a quiet screen jolt is: sound 60 s, cursor 25 s, screen 90 s.
HABIT = {SES: (0.45, 60.0), IMLEC: (0.35, 25.0), EKRAN: (0.40, 90.0)}
PERCEPT_MIN = 0.05    # a stimulus weaker than this is not perceived (does not even habituate her)
DRIVE_MIN = 0.08      # below this the reflex arc does not reach the body (noise floor)
EYE_FULL = 0.35       # drive at which the glance is certain; below it probability = drive / EYE_FULL
FACE_FROM = 0.55      # a face flicker needs a strong drive: probability (drive - FACE_FROM) / FACE_SPAN
FACE_SPAN = 0.25
# Responsiveness weights (continuous shaping of the inner state; 1 = fully open).
ALERT_BASE, ALERT_ENERGY, ALERT_AROUSAL = 0.55, 0.45, 0.25   # alert = base + energy*e + arousal*max(anger, flustered)
ABSORB_CUT = 0.75     # a task she is deep in removes this share of the reaction
HURT_CUT = 0.5        # a hurt, withdrawn Lucy keeps her body still
FATIGUE_CUT = 0.5
DOZE_GAIN = 0.4       # the voice loop's sleep: drowsy, not dead
MEDIA_GAIN = 0.25     # screen jolts while a video plays are the video's own
# --- engineering (signal detection / durations of the glance itself) ---
GAZE_TTL_BASE, GAZE_TTL_GAIN = 0.6, 1.4      # the glance lasts 0.6 .. 2.0 s with the drive (s)
FACE_HOLD_BASE, FACE_HOLD_GAIN = 500, 500    # the flicker is held 0.5 .. 1.0 s (ms)
FACE_EMOTION = "surprised"
CURSOR_WINDOW_S = 0.30       # closing speed is measured over this much of the cursor's recent path
RUSH_V0, RUSH_V1 = 3.0, 10.0  # closing speed toward her, in window half-widths per second: a rush .. a full flick
NEAR_MAX = 1.8               # a rush only counts when it ends near her (window half-widths from her centre)
SPIKE_RATIO0, SPIKE_RATIO1 = 2.0, 6.0        # sound rms over its baseline: just startling .. as strong as it gets
SPIKE_LOUD = 0.12            # rms at which a sound is loud in absolute terms (a faint blip over silence is not a bang)
JOLT_MIN, JOLT_SPAN = 0.12, 0.5              # screen difference above the recent screen activity: starts .. full
JOLT_TAU_S = 20.0            # how long the screen's own recent activity (a scrolling page, a video) is "normal"
JOLT_STEP = 0.35             # how fast that normal follows a new frame difference


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x <= lo else hi if x >= hi else float(x)


def _covered(kind: str) -> bool:
    """The instant spectator sense (`seyirci.enabled`) delivers this kind of stimulus itself now."""
    try:
        from perception import fast_sense

        return bool(fast_sense.covers(kind))
    except (ImportError, AttributeError, TypeError):
        return False


@dataclass(frozen=True)
class Stimulus:
    """What reached her senses: kind, strength 0..1, and where from (a logical-px point, a physical rect, or neither =
    the screen / active window)."""
    kind: str
    strength: float
    point: tuple | None = None
    rect: tuple | None = None
    detail: str = ""


@dataclass
class Inner:
    """The slice of her inner state a reflex reads (each field is read from its own authority)."""
    asleep: bool = False       # posture `sleeping`
    held: bool = False         # posture grabbed / falling / landing: the physical flow owns the body
    busy: str = ""             # a deliberate act holds the body: "konuşuyor" | "hareket" | "okşanıyor"
    absorbed: float = 0.0      # 1 when a task / brain turn is running (body_urge.heavy_work)
    dozing: bool = False       # the voice loop sleeps (waiting for her name)
    energy: float = 0.72
    anger: float = 0.0
    flustered: float = 0.0
    hurt: float = 0.0
    fatigue: float = 0.0
    face_held: bool = False    # an angry / sulking / hurt face she keeps: a reflex does not repaint it
    media: bool = False        # a video / stream is playing on screen


@dataclass(frozen=True)
class Result:
    fired: bool
    why: str = ""
    drive: float = 0.0
    tepki: tuple = ()
    phrase: str = ""


def responsiveness(inner: Inner) -> float:
    """How open her body is to a reflex now, 0 (shut) .. ~1.2 (keyed up). Continuous in every input."""
    alert = ALERT_BASE + ALERT_ENERGY * _clamp(inner.energy) + ALERT_AROUSAL * max(_clamp(inner.anger),
                                                                                    _clamp(inner.flustered))
    r = _clamp(alert, 0.3, 1.2)
    r *= 1.0 - FATIGUE_CUT * _clamp(inner.fatigue)
    r *= 1.0 - ABSORB_CUT * _clamp(inner.absorbed)
    r *= 1.0 - HURT_CUT * _clamp(inner.hurt)
    if inner.dozing:
        r *= DOZE_GAIN
    return max(0.0, r)


# ---------------------------------------------------------------------------------------- real inner state / body
def read_inner() -> Inner:
    """Her state from the authorities (each read is independent: one unreadable authority leaves its default)."""
    inner = Inner()
    try:
        from core import posture

        snap = posture.snapshot()
        base = str(snap.get("base") or "")
        inner.asleep = base == "sleeping"
        inner.held = base in ("grabbed", "falling", "landing")
        if str(snap.get("overlay") or "") == "speaking":
            inner.busy = "konuşuyor"
        elif str(snap.get("overlay") or "") == "headpat":
            inner.busy = "okşanıyor"
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    try:
        from core.mind import actions

        if (actions.snapshot().get("pending") or []) and not inner.busy:
            inner.busy = "hareket"   # a clip she sent is still playing (the ledger drops it at action_done / TTL)
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    try:
        from soul import mood

        ax = mood.emotion_axes() or {}
        inner.energy = float(ax.get("energy", inner.energy))
        inner.anger = float(ax.get("anger", 0.0))
        inner.flustered = float(ax.get("flustered", 0.0))
        inner.hurt = float(ax.get("hurt", 0.0))
        inner.face_held = bool(ax.get("sulking")) or str(ax.get("label") or "") in ("angry", "sulk", "annoyed")
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    try:
        from core.mind import body_urge, motion

        inner.absorbed = 1.0 if body_urge.heavy_work() else 0.0
        inner.fatigue = float(motion.level())
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    try:
        from core import listening

        inner.dozing = bool(listening.state().get("uyuyor"))
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    try:
        from perception import screen_state

        scr = screen_state.snapshot()
        inner.media = bool(scr.ts and scr.medya.durum == "oynuyor")
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        _swallowed()
    return inner


class Body:
    """The real body channels: the gaze authority, the face, Eray's switch-off list. Nothing else."""

    def off(self, key: str) -> str:
        try:
            from core.mind import gesture_catalog

            return gesture_catalog.off_reason(key)
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
            return ""

    def gaze(self, rect: tuple | None, point: tuple | None, ttl: float) -> bool:
        try:
            from body import gaze

            return bool(gaze.set_gaze_target(GAZE_WHY, rect_phys=rect, point_logical=point, ttl=ttl))
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
            return False

    def face(self, emotion: str, hold_ms: int) -> bool:
        try:
            import jarvis_bridge

            jarvis_bridge.set_emotion(emotion, hold_ms=int(hold_ms))
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError):
            _swallowed()
            return False
        t = threading.Timer(hold_ms / 1000.0 + 0.15, self._restore_face)
        t.daemon = True
        t.start()
        return True

    @staticmethod
    def _restore_face() -> None:
        """The flicker is over: her mood face (the emotion authority's) goes back on."""
        try:
            from core import emotion_sync

            emotion_sync.push(force=True)
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError, KeyError):
            _swallowed()

    def glance_rect(self) -> tuple | None:
        """Where a direction-less stimulus (a sound from the machine, a jolt on the screen) is looked at: the active
        window, else the primary screen. Physical px (the unit `body/gaze.py` takes for a rect)."""
        try:
            from body import pet_windows

            for win in pet_windows.list_windows(exclude_hwnds=pet_windows.get_own_hwnds()):
                if win.active:
                    return (win.left, win.top, win.right, win.bottom)
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
        try:
            import ctypes

            u = ctypes.windll.user32
            w, h = int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
            return (0, 0, w, h) if w > 0 and h > 0 else None
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
            return None


def _flag_on() -> bool:
    try:
        from core import config

        return bool(config.get("beden.refleks"))
    except (ImportError, KeyError):
        return True


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "refleks", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _record(key: str, phrase: str) -> None:
    try:
        from core.mind import gesture

        gesture.note_reflex(key, phrase)
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()


def _publish(**payload) -> None:
    try:
        from core import bus

        bus.publish(bus.BEDEN_REFLEKS, **payload)
    except (ImportError, AttributeError, ValueError):
        _swallowed()


_WHEN = {SES: "ani bir ses duyunca", IMLEC: "fare birden sana doğru fırlayınca",
         EKRAN: "ekranda ani bir değişiklik olunca"}   # Turkish: what her body record says (runtime, she reads it)


def _phrase(kind: str, eyes: str, face: bool) -> str:
    parts = ["irkildin"] if face else []
    if eyes == "imlec":
        parts.append("gözün imlece kilitlendi")
    elif eyes == "pencere":
        parts.append("gözün o pencereye kaydı")
    elif eyes == "ekran":
        parts.append("gözün ekrana kaydı")
    return f"{_WHEN.get(kind, 'ani bir şey olunca')} " + ", ".join(parts)


class Reflex:
    """The reflex engine. Everything it touches is injected (tests drive fakes and a clock); the module singleton
    `ENGINE` uses the real authorities."""

    def __init__(self, *, body: Body | None = None, sense: Callable[[], Inner] | None = None,
                 clock: Callable[[], float] | None = None, rng: random.Random | None = None,
                 enabled: Callable[[], bool] | None = None, record: Callable[[str, str], None] | None = None,
                 publish: Callable[..., None] | None = None):
        self.body = body or Body()
        self.sense = sense or read_inner
        self.clock = clock or time.monotonic
        self.rng = rng or random.Random()
        self.enabled = enabled or _flag_on
        self.record = record or _record
        self.publish = publish or _publish
        self._lock = threading.RLock()
        self._hab: dict[str, tuple[float, float]] = {}      # kind -> (level, at)
        self._path: deque = deque()                          # cursor (t, distance from her centre)
        self._rushing = False
        self._screen = (0.0, 0.0)                            # (recent screen activity, at)
        self.seen = {"fired": 0, "yielded": 0, "faint": 0, "inert": 0}
        self.last: Result | None = None
        self._moment_phrase: dict = {}                       # ani_id -> the body line a moment's reflex left (last few)

    # ------------------------------------------------------------------ inner variable: habituation
    def habit(self, kind: str, now: float | None = None) -> float:
        """How used to this kind of stimulus she is now, 0 (fresh) .. <1 (a numbed ear)."""
        t = self.clock() if now is None else float(now)
        with self._lock:
            lvl, at = self._hab.get(kind, (0.0, t))
        tau = HABIT.get(kind, (0.4, 60.0))[1]
        return lvl * math.exp(-max(0.0, t - at) / tau)

    def _expose(self, kind: str, strength: float, now: float) -> None:
        step = HABIT.get(kind, (0.4, 60.0))[0]
        with self._lock:
            cur = self.habit(kind, now)
            self._hab[kind] = (cur + step * (0.5 + 0.5 * _clamp(strength)) * (1.0 - cur), now)

    # ------------------------------------------------------------------ stimuli -> features
    def on_audio_spike(self, rms: float = 0.0, threshold: float = 0.0, **_p) -> Result | None:
        """`AUDIO_SPIKE {rms, threshold}`: threshold is the ambient baseline the onset is measured against."""
        if _covered(SES):
            return None       # the instant spectator (perception/fast_sense) is the one source of sound onsets now
        try:
            level, base = float(rms), float(threshold)
        except (TypeError, ValueError):
            return None
        ratio = level / max(base, 0.002)
        rel = _clamp((ratio - SPIKE_RATIO0) / (SPIKE_RATIO1 - SPIKE_RATIO0))
        strength = rel * (0.4 + 0.6 * _clamp(level / SPIKE_LOUD))
        return self.perceive(Stimulus(SES, strength, detail=f"rms {level:.3f} / taban {base:.3f}"))

    def on_screen_changed(self, event=None, **_p) -> Result | None:
        """`SCREEN_CHANGED {event: {diff_ratio, ...}}`: only a jolt ABOVE the screen's recent activity is a jolt."""
        if _covered(EKRAN):
            return None       # the instant spectator is the one source of screen jolts now (one EMA, not two mixed)
        try:
            diff = float((event or {}).get("diff_ratio") or 0.0)
        except (TypeError, ValueError, AttributeError):
            return None
        now = self.clock()
        with self._lock:
            lvl, at = self._screen
            normal = lvl * math.exp(-max(0.0, now - at) / JOLT_TAU_S)
            self._screen = (normal + JOLT_STEP * (diff - normal), now)
        strength = _clamp((diff - normal - JOLT_MIN) / JOLT_SPAN)
        return self.perceive(Stimulus(EKRAN, strength, detail=f"fark {diff:.2f} / olağan {normal:.2f}"))

    def on_moment(self, ani_id: str = "", tur: str = EKRAN, guc: float = 0.0, **_p) -> Result | None:
        """`SAHNE_ANI {ani_id, tur, guc, ...}` (perception/fast_sense, 0 tokens): a sudden moment on his screen or in his
        sound, already measured above its own recent activity. The involuntary part only: eyes (and on a strong drive a
        face flicker) go to the game window through her inner state and habituation. It never speaks and never picks a
        gesture: whether she looks and says something is her life loop's own roll (`initiative.moment`)."""
        try:
            strength = _clamp(float(guc))
        except (TypeError, ValueError):
            return None
        kind = SES if str(tur) == SES else EKRAN
        res = self.perceive(Stimulus(kind, strength, detail=f"ani {ani_id} guc {strength:.2f}"))
        if ani_id:
            with self._lock:
                self._moment_phrase[str(ani_id)] = res.phrase if res.fired else ""
                while len(self._moment_phrase) > 8:
                    self._moment_phrase.pop(next(iter(self._moment_phrase)))
        return res

    def moment_phrase(self, ani_id: str) -> str:
        """The body line this moment's reflex left ("" = it did not move her)."""
        with self._lock:
            return str(self._moment_phrase.get(str(ani_id), ""))

    def on_user_gaze(self, inside=False, nx=0.0, ny=0.0, x=None, y=None, **_p) -> Result | None:
        """`USER_GAZE {inside, nx, ny, x?, y?}` (cursor in her window's normalised space; x, y = logical px): a rush is
        the cursor closing on her centre fast and ending near her. Cheap per sample; one stimulus per rush."""
        try:
            dist = math.hypot(float(nx), float(ny))
        except (TypeError, ValueError):
            return None
        now = self.clock()
        with self._lock:
            self._path.append((now, dist))
            while self._path and now - self._path[0][0] > CURSOR_WINDOW_S:
                self._path.popleft()
            t0, d0 = self._path[0]
            if now - t0 < 0.05:
                return None
            closing = (d0 - dist) / (now - t0)
            if self._rushing:
                if closing < RUSH_V0 * 0.5 or dist > NEAR_MAX * 1.5:
                    self._rushing = False      # the flick is over; the next one is a new stimulus
                return None
            if closing < RUSH_V0 or dist > NEAR_MAX:
                return None
            self._rushing = True
        strength = 0.25 + 0.75 * _clamp((closing - RUSH_V0) / (RUSH_V1 - RUSH_V0))
        point = (float(x), float(y)) if x is not None and y is not None else None
        return self.perceive(Stimulus(IMLEC, strength, point=point, detail=f"yaklaşma {closing:.1f}/sn"))

    # ------------------------------------------------------------------ the reflex arc
    def perceive(self, s: Stimulus) -> Result:
        """Stimulus features -> inner state -> a small bodily response (or none). Never blocks, never asks a model."""
        res = self._arc(s)
        with self._lock:
            self.last = res
        return res

    def _arc(self, s: Stimulus) -> Result:
        if not self.enabled():
            return Result(False, "kapalı (beden.refleks)")
        if s.strength < PERCEPT_MIN:
            return Result(False, "duyulmadı")      # ordinary screen churn / a faint blip is not a stimulus at all
        if self.body.off(OFF_ALL):
            return Result(False, "Eray kapattı (body_off: refleks)")
        now = self.clock()
        inner = self.sense()
        if inner.asleep or inner.held:
            self.seen["inert"] += 1
            return Result(False, "uyuyor" if inner.asleep else "beden tutuluyor / düşüyor")
        novelty = 1.0 - self.habit(s.kind, now)
        self._expose(s.kind, s.strength, now)          # perceived, so it numbs her whether or not she moves
        if inner.busy:
            self.seen["yielded"] += 1
            return Result(False, f"boyun eğdi: {inner.busy}")
        resp = responsiveness(inner) * (MEDIA_GAIN if (s.kind == EKRAN and inner.media) else 1.0)
        drive = _clamp(s.strength * novelty * resp, 0.0, 1.5)
        if drive < DRIVE_MIN:
            self.seen["faint"] += 1
            return Result(False, f"eşik altı (sürücü {drive:.2f})", drive)
        eyes = self.rng.random() < drive / EYE_FULL
        face = (drive >= FACE_FROM and not inner.face_held
                and self.rng.random() < (drive - FACE_FROM) / FACE_SPAN)
        if not eyes and not face:
            self.seen["faint"] += 1
            return Result(False, f"kıpırdamadı (sürücü {drive:.2f})", drive)
        return self._move(s, drive, eyes, face, f"alışma {1.0 - novelty:.2f} · iç hal {resp:.2f}")

    def _move(self, s: Stimulus, drive: float, eyes: bool, face: bool, why: str) -> Result:
        tepki: list[str] = []
        yon = "yok"
        if eyes and not self.body.off(OFF_EYES):
            ttl = GAZE_TTL_BASE + GAZE_TTL_GAIN * _clamp(drive)
            rect = s.rect if s.rect is not None else (None if s.point is not None else self.body.glance_rect())
            if (s.point is not None or rect is not None) and self.body.gaze(rect, s.point, ttl):
                tepki.append("goz")
                yon = "imlec" if s.point is not None else ("pencere" if s.rect is not None else "ekran")
        if face and not self.body.off(OFF_FACE):
            hold = int(FACE_HOLD_BASE + FACE_HOLD_GAIN * _clamp(drive))
            if self.body.face(FACE_EMOTION, hold):
                tepki.append("yuz")
        if not tepki:
            return Result(False, "beden almadı", drive)
        phrase = _phrase(s.kind, yon, "yuz" in tepki)
        self.seen["fired"] += 1
        self.record(s.kind, phrase)
        self.publish(v=1, tur=s.kind, girdi=round(s.strength, 2), siddet=round(drive, 2), yon=yon,
                     tepki=list(tepki), neden=f"{s.detail}; {why}")
        _log(f"{s.kind} sürücü {drive:.2f} -> {'+'.join(tepki)} ({yon}); {s.detail}; {why}")
        return Result(True, why, drive, tuple(tepki), phrase)

    # ------------------------------------------------------------------ introspection
    def status(self) -> dict:
        now = self.clock()
        with self._lock:
            last = self.last
        return {"habit": {k: round(self.habit(k, now), 3) for k in KINDS}, "seen": dict(self.seen),
                "last": None if last is None else {"fired": last.fired, "why": last.why, "drive": round(last.drive, 2)}}


ENGINE = Reflex()


def set_engine(engine: Reflex | None) -> Reflex:
    """Tests: replace the module engine (None = a fresh real one)."""
    global ENGINE
    ENGINE = engine or Reflex()
    return ENGINE


def moment_phrase(ani_id: str) -> str:
    return ENGINE.moment_phrase(ani_id)


def dev_inject(kind: str = SES, strength: float = 0.8) -> dict:
    """Dev API only (JARVIS_DEV_API=1): put one stimulus of this kind and strength through the real arc, so a driven
    copy can be watched without a real bang. A direction-less stimulus (the cursor one too) looks at the active window
    / screen."""
    if os.environ.get("JARVIS_DEV_API") != "1":
        return {"ok": False, "detail": "dev reflex needs JARVIS_DEV_API=1"}
    if kind not in KINDS:
        return {"ok": False, "detail": f"kind must be one of {KINDS}"}
    try:
        st = _clamp(float(strength))
    except (TypeError, ValueError):
        return {"ok": False, "detail": "strength must be a number"}
    res = ENGINE.perceive(Stimulus(kind, st, detail="dev"))
    return {"ok": True, "detail": {"fired": res.fired, "why": res.why, "drive": round(res.drive, 2),
                                   "tepki": list(res.tepki), "status": ENGINE.status()}}


# ---------------------------------------------------------------------------------------- bus wiring (boot: modules)
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="reflex",
    summary="0-token bodily reflexes: a sudden sound / mouse rush / screen jolt moves her eyes or startles her",
    reads=("posture", "mood", "motion", "body_urge", "listening", "screen_state", "body_off"),
    writes=("gaze", "face", "body_record"),
    subscribes=(_bus.AUDIO_SPIKE, _bus.SCREEN_CHANGED, _bus.USER_GAZE, _bus.SAHNE_ANI),
    publishes=(_bus.BEDEN_REFLEKS,),
    flag="",      # the one switch is the setting `beden.refleks` (core/config.py)
))


def _on_audio_spike(**p) -> None:
    ENGINE.on_audio_spike(**p)


def _on_screen_changed(**p) -> None:
    ENGINE.on_screen_changed(**p)


def _on_user_gaze(**p) -> None:
    ENGINE.on_user_gaze(**p)


def _on_moment(**p) -> None:
    ENGINE.on_moment(**p)


_bus.subscribe(_bus.AUDIO_SPIKE, _on_audio_spike, module="reflex")
_bus.subscribe(_bus.SCREEN_CHANGED, _on_screen_changed, module="reflex")
_bus.subscribe(_bus.USER_GAZE, _on_user_gaze, module="reflex")
_bus.subscribe(_bus.SAHNE_ANI, _on_moment, module="reflex")
