"""Instant spectator, step 1: perception/fast_sense.py (0 tokens, facts only).

Fakes only: fake frames and audio levels, a fake clock, fake hands, a fake gate, a fake bus publish and a fake frame ring.
No real capture, no audio device, no window, no input, no Lucy, no model.
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_fast_sense_logs_"))

from core import bus  # noqa: E402
from perception import fast_sense as FS  # noqa: E402

PASS = 0
RECT = (0, 0, 1920, 1080)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


NOFRAME = object()      # a queued "frame" meaning: DXGI had no new frame (the screen did not change)


class Rig:
    """A Sense wired to fakes. `frames` feeds the fake grab (NOFRAME = "no new frame"); `travel` is his fake mouse counts in
    the pan window; `rect` is the monitor the fake foreground window is on."""

    def __init__(self, gate="", ms=1.0, cfg=None, primary=RECT):
        self.clock = Clock()
        self.frames = []          # queue of (rgb array) the fake grab returns, oldest first; the last one repeats
        self.last = None
        self.ms = ms
        self.travel = 0.0
        self.gate = gate
        self.published, self.logs, self.grabs, self.big_grabs, self.slept = [], [], [], [], []
        self.ring_frames = []
        self.rect = RECT
        self.released = 0
        conf = {"seyirci.sample_hz": 8.0, "seyirci.settle_max_sec": 0.4, "seyirci.frame_long_edge": 1024,
                "seyirci.grab_ms_max": 6.0, "seyirci.grab_method": "gdi"}
        conf.update(cfg or {})
        self.conf = conf
        ring = SimpleNamespace(between=lambda t0, t1: [f for f in self.ring_frames if t0 <= f.ts <= t1])

        def grab(rect, w, h, method):
            self.grabs.append((rect, w, h, method))
            if self.frames:
                nxt = self.frames.pop(0)
                if nxt is NOFRAME:
                    return (None, 0.2, method)
                self.last = nxt
            return (self.last, self.ms, method) if self.last is not None else None

        def sleep(sec):
            self.slept.append(sec)
            self.clock.t += sec

        self.sense = FS.Sense(clock=self.clock, grab=grab, rect_fn=lambda: self.rect, hands_fn=lambda w: self.travel,
                              gate_fn=lambda: self.gate, publish=lambda **p: self.published.append(p),
                              log=self.logs.append, cfg=lambda k: self.conf.get(k), ring=ring,
                              big_grab=lambda rect, edge: (self.big_grabs.append((rect, edge)) or b"AFTER"),
                              sleep=sleep, primary_fn=lambda: primary,
                              release_fn=lambda: setattr(self, "released", self.released + 1))

    def step(self, rgb=None, dt=0.125):
        if rgb is not None:
            self.frames.append(rgb)
        self.clock.t += dt
        return self.sense.step()

    def run(self, rgbs, dt=0.125):
        out = []
        for f in rgbs:
            out += self.step(f, dt)
        return out


def steady(rng, n, base=None, jitter=2):
    base = base if base is not None else rng.randint(70, 130, (54, 96, 3))
    return [np.clip(base + rng.randint(-jitter, jitter + 1, base.shape), 0, 255).astype(np.uint8) for _ in range(n)], base


def frame_of(v):
    return np.full((54, 96, 3), v, dtype=np.uint8)


def visual_moments():
    rng = np.random.RandomState(1)
    # a steady animated scene: warm-up and 60 samples: no moment
    rig = Rig()
    seq, base = steady(rng, 60)
    check(rig.run(seq) == [], "steady animated scene: no moment")
    check(rig.sense.stats["samples"] == 60 and rig.sense.active, "samples counted, sense active")
    check(all(g[0] == RECT and (g[1], g[2]) == (96, 54) for g in rig.grabs), "grabs the foreground monitor at 96x54")

    # a white flash for two samples, then back: exactly one moment (the flash ending is not a second one)
    flash = [frame_of(250), frame_of(250)]
    steady2, _ = steady(rng, 12, base)
    out = rig.run(flash + steady2)
    check(len(out) == 1, f"flash: one moment ({len(out)})")
    m = out[0]
    check(m["tur"] == "ekran" and m["guc"] >= FS.MOMENT_MIN and m["parlaklik"] > 0.3 and m["v"] == 1,
          f"flash payload: {m}")
    check(len(m["ani_id"]) == 8 and m["monitor"] == "0,0,1920,1080" and "ts" in m and "el_hareketi" in m
          and "doygunluk" in m and "fark" in m, "payload fields")
    check(rig.published == [m] and any(l.startswith("ani tur=ekran") for l in rig.logs), "published once and logged")

    # after it settled, the next flash is a new moment (the edge re-armed)
    more, _ = steady(rng, 20, base)
    out2 = rig.run(more + [frame_of(250)] + steady(rng, 6, base)[0])
    check(len(out2) == 1, f"a second flash after the first settled: {len(out2)}")

    # desaturation (a death screen): the same picture, colour gone (per-pixel luma kept: brightness / histogram unchanged)
    rig = Rig()
    colour = np.stack([rng.randint(150, 250, (54, 96)), rng.randint(10, 70, (54, 96)), rng.randint(10, 70, (54, 96))],
                      axis=2).astype(np.int32)
    luma = (colour[..., 0] * 0.299 + colour[..., 1] * 0.587 + colour[..., 2] * 0.114).astype(np.uint8)
    grey = np.stack([luma] * 3, axis=2)
    seq, _ = steady(rng, 20, colour, jitter=1)
    out = rig.run(seq + [grey] * 6)
    check(len(out) == 1 and out[0]["doygunluk"] < -0.2 and abs(out[0]["parlaklik"]) < 0.08,
          f"desaturation is a moment: {out}")

    # a persistent histogram change (a scene cut): ONE moment while it persists, then quiet
    rig = Rig()
    dark = rng.randint(10, 40, (54, 96, 3))
    bright = rng.randint(180, 230, (54, 96, 3))
    a, _ = steady(rng, 20, dark)
    b, _ = steady(rng, 60, bright)
    out = rig.run(a + b)
    check(len(out) == 1, f"scene cut: one moment, not one per sample ({len(out)})")

    # the screen's own activity is "normal": heavy constant churn settles into it and stops firing
    rig = Rig()
    churn = [rng.randint(0, 256, (54, 96, 3)).astype(np.uint8) for _ in range(400)]
    first = rig.run(churn[:200])
    later = rig.run(churn[200:])
    check(len(first) <= 3 and later == [], f"constant full-frame churn becomes normal ({len(first)} early, {len(later)} later)")


def pan_compensation():
    rng = np.random.RandomState(2)
    base = rng.randint(0, 256, (54, 96, 3)).astype(np.uint8)
    calm, _ = steady(rng, 20, base.astype(np.int32))

    def pan_seq(n):   # a camera turn: every pixel shifts, brightness / colour / histogram stay the same
        return [np.roll(base, 5 * (i + 1), axis=1) for i in range(n)]

    rig = Rig()
    rig.travel = 1000.0           # a full flick of his mouse in the pan window
    check(rig.run(calm + pan_seq(30)) == [], "a camera flick with his mouse travel: no moment")
    rig = Rig()
    out = rig.run(calm + pan_seq(30))
    check(len(out) == 1 and out[0]["el_hareketi"] == 0.0 and out[0]["fark"] > 0.2,
          f"the same pixel storm WITHOUT his hand travel is a moment: {out}")
    # hand travel scales the pixel part only: a luma flash during the flick still counts in full
    rig = Rig()
    rig.travel = 1000.0
    out = rig.run(calm + pan_seq(8) + [frame_of(255)] * 2 + pan_seq(6))
    check(len(out) == 1 and out[0]["parlaklik"] > 0.2 and out[0]["el_hareketi"] == 1.0,
          f"a flash during a flick fires, with the hand factor in the fact: {out}")
    # half a flick cuts the pixel part by half (still a moment: it is not fully explained by his hand)
    rig = Rig()
    rig.travel = 125.0
    check(abs(rig.sense._pan(0.0) - 0.5) < 1e-6, "pan = counts / full flick")
    rig.sense.hands_fn = lambda w: (_ for _ in ()).throw(RuntimeError("no hand sense"))
    check(rig.sense._pan(0.0) == 0.0, "no hand sense -> no compensation, no crash")


def black_and_grab_failures():
    rng = np.random.RandomState(3)
    rig = Rig()
    seq, base = steady(rng, 20)
    rig.run(seq)
    out = rig.run([frame_of(0)] * 10)
    check(out == [] and rig.sense.stats["black"] == 10, "black frames: no moment, counted")
    out = rig.run(steady(rng, 12, base)[0])
    check(out == [], "the picture coming back from black is not a jump")
    rig = Rig()
    check(rig.step() == [] and rig.sense.stats["grab_fail"] == 1, "a failed grab is a missed sample, not an error")
    blk = FS.features(frame_of(3))
    check(blk.black and not FS.features(frame_of(120)).black, "black detection")


def audio_onsets():
    rig = Rig()
    t = 1000.0

    def feed(rms, secs, tick=0.021):
        nonlocal t
        for _ in range(int(secs / tick)):
            t += tick
            rig.sense.audio_rms(rms, t)

    feed(0.01, 2.0)
    check(rig.sense.step() == [] or True, "drained")
    rig.published.clear()
    out = rig.sense.step()
    check(out == [] and rig.published == [], "no onset on a steady level")
    feed(0.20, 1.5)                       # a sustained loud passage: ONE onset at its edge
    rig.clock.t = t
    out = rig.sense.step()
    check(len(out) == 1 and out[0]["tur"] == "ses" and out[0]["guc"] >= FS.AUDIO_MOMENT_MIN and out[0]["kat"] >= 2.0,
          f"loud onset: one moment ({out})")
    feed(0.20, 2.0)
    check(rig.sense.step() == [], "sustained loudness: no second onset")
    feed(0.01, 12.0)                      # falls back (the ear's baseline follows), re-armed
    rig.sense.step()
    feed(0.30, 0.3)
    out = rig.sense.step()
    check(len(out) == 1 and out[0]["tur"] == "ses", f"a new onset after the level fell back: {out}")

    # zeroed audio (she speaks) is neither an onset nor a baseline: the first game sound after her line is not a bang
    rig = Rig()
    t = 2000.0
    feed(0.02, 3.0)
    rig.sense.step()
    rig.published.clear()
    feed(0.0, 6.0)
    check(rig.sense.step() == [], "zeroed audio: nothing")
    feed(0.02, 1.0)
    check(rig.sense.step() == [], "the level coming back after her speech is not an onset (baseline held)")
    # warm-up: a loud start is the baseline, not an onset
    rig = Rig()
    t = 3000.0
    feed(0.2, 0.5)
    check(rig.sense.step() == [], "no onset during warm-up")


def callback_path_only_appends():
    rig = Rig()
    FS.set_sense(rig.sense)
    try:
        was = FS._ON
        FS._ON = False
        FS.audio_rms(0.5, 1.0)
        check(len(rig.sense.audio) == 0, "while the sense is off the callback path appends nothing")
        FS._ON = True
        FS.audio_rms(0.5, 1.0)
        check(len(rig.sense.audio) == 1 and rig.published == [] and rig.grabs == [],
              "the callback path only appends (no grab, no publish, no detection)")
        FS._ON = was
    finally:
        FS.set_sense(None)
    check(FS.AUDIO_QUEUE >= 300, "the queue holds several seconds")


def gating():
    rng = np.random.RandomState(4)
    for why in ("kapali", "omni durdu (görüşme)", "eray yok", "etkinlik: odaklı_iş", "oyun oturumu suruyor"):
        rig = Rig(gate=why)
        rig.sense.audio_rms(0.5, 1.0)
        out = rig.run(steady(rng, 5)[0])
        check(out == [] and rig.grabs == [] and not rig.sense.active and rig.sense.stats["gated"] == why
              and len(rig.sense.audio) == 0, f"gated off ({why}): no grab, no moment, no audio kept")
    # a gate that opens: the sense wakes with fresh baselines; one that closes drops them
    rig = Rig(gate="eray yok")
    seq, _ = steady(rng, 12)
    rig.run(seq[:3])
    rig.gate = ""
    rig.run(seq[3:])
    check(rig.sense.active and rig.sense.stats["samples"] == 9, "gate opened: sampling starts")
    rig.gate = "omni durdu (görüşme)"
    rig.step(seq[0])
    check(not rig.sense.active and rig.sense.vis.n == 0, "gate closed: detector reset")
    check(not rig.sense.covers("ekran") and not rig.sense.covers("ses"), "gated off: covers() is False")

    # the real gate, each condition (everything else patched open)
    from perception import omni_watch, watch_activity
    from core import presence
    from core.mind import initiative
    import core.play as play

    with patch.object(FS, "enabled", lambda: False):
        check(FS._gate_now().startswith("kapali"), "flag off -> gated")
    with patch.object(FS, "enabled", lambda: True), \
            patch.dict(omni_watch._state, {"running": True, "paused": ""}), \
            patch.object(presence, "is_away", lambda: False), \
            patch.object(initiative, "work_activity", lambda: "oyun"), \
            patch.object(play, "current", lambda: None):
        check(FS._gate_now() == "", "flag on, Omni running, Eray here, a game, no play session -> open")
        with patch.dict(omni_watch._state, {"running": True, "paused": "görüşme"}):
            check("omni durdu" in FS._gate_now(), "Omni's privacy pause holds")
        with patch.dict(omni_watch._state, {"running": False}):
            check("omni" in FS._gate_now(), "Omni not running")
        with patch.object(presence, "is_away", lambda: True):
            check("eray yok" in FS._gate_now(), "away")
        with patch.object(initiative, "work_activity", lambda: "izliyor"):
            check(FS._gate_now() == "", "watching is a context too")
        with patch.object(initiative, "work_activity", lambda: "odaklı_iş"):
            check("etkinlik" in FS._gate_now(), "an activity she does not watch")
        with patch.object(play, "current", lambda: object()):
            check("oyun oturumu" in FS._gate_now(), "her own play session -> off")
    check(set(watch_activity.BAGLAMLAR) == {"izliyor", "oyun"}, "the contexts the gate relies on")


def self_throttle():
    rng = np.random.RandomState(5)
    rig = Rig(ms=12.0, cfg={"seyirci.grab_method": "dxgi"})
    seq, base = steady(rng, FS.THROTTLE_WINDOW + 2)
    rig.run(seq)
    check(rig.sense.hz == 4.0 and any("yavasladi" in l for l in rig.logs) and rig.sense.stats["throttled"] == 1,
          f"slow grabs halve the rate and log it ({rig.sense.hz}, {rig.logs[-1:]})")
    check(abs(rig.sense.period() - 0.25) < 1e-9, "the sampler period follows")
    rig.ms = 1.0
    rig.run(steady(rng, FS.THROTTLE_WINDOW + 2, base)[0])
    check(rig.sense.hz == 8.0 and any("hizlandi" in l for l in rig.logs), "capture fast again: back up")
    rig = Rig(ms=50.0, cfg={"seyirci.grab_method": "dxgi"})
    rig.run(steady(rng, 4 * FS.THROTTLE_WINDOW)[0])
    check(rig.sense.hz == FS.MIN_HZ, "never below the floor rate")
    # the gdi / mss fallbacks have their own (higher) limit: 12 ms is fine there, 40 ms is not
    for method in ("gdi", "mss"):
        rig = Rig(ms=12.0, cfg={"seyirci.grab_method": method})
        rig.run(steady(rng, 2 * FS.THROTTLE_WINDOW)[0])
        check(rig.sense.hz is None and rig.sense.grab_limit() == 25.0, f"{method}: 12 ms is within its own limit")
        rig = Rig(ms=40.0, cfg={"seyirci.grab_method": method})
        rig.run(steady(rng, FS.THROTTLE_WINDOW + 2)[0])
        check(rig.sense.hz == 4.0, f"{method}: 40 ms is over its limit")
    # only frames that ARRIVED count: "no new frame" answers neither fill the window nor lower the rate
    rig = Rig(ms=1.0, cfg={"seyirci.grab_method": "dxgi"})
    rig.run(steady(rng, 3)[0] + [NOFRAME] * (3 * FS.THROTTLE_WINDOW))
    check(len(rig.sense.grab_ms) == 3 and rig.sense.hz is None and rig.sense.stats["throttled"] == 0,
          "no-frame answers are not grab timings")
    # a method change (dxgi shelved -> gdi) starts a fresh timing window
    rig = Rig(ms=1.0, cfg={"seyirci.grab_method": "dxgi"})
    rig.run(steady(rng, 5)[0])
    rig.conf["seyirci.grab_method"] = "gdi"
    rig.step(steady(rng, 1)[0][0])
    check(list(rig.sense.grab_ms) == [1.0] and rig.sense.method == "gdi", "a method change clears the timings")


def no_new_frame_is_a_fact():
    rng = np.random.RandomState(8)
    cfg = {"seyirci.grab_method": "dxgi"}
    # a static screen: DXGI answers "no new frame"; the picture is what it was
    rig = Rig(cfg=cfg)
    seq, base = steady(rng, 20, jitter=0)
    rig.run(seq[:12])
    n0, samples = rig.sense.vis.n, rig.sense.stats["samples"]
    out = rig.run([NOFRAME] * 40)                          # 5 s: longer than the 2 s gap-reset
    check(out == [] and rig.published == [], "no new frame: no moment")
    check(rig.sense.stats["unchanged"] == 40 and rig.sense.stats["samples"] == samples
          and len(rig.sense.grab_ms) == samples, "no new frame: not a sample, no grab timing, counted as unchanged")
    check(rig.sense.vis.n >= n0 + 40 and rig.sense.vis.n >= FS.WARMUP_SAMPLES,
          "time passed for the detector: no stale-gap reset on a quiet screen (still past warm-up)")
    check(rig.sense.last_sample_t == rig.clock.t and rig.sense.calm_n >= 40, "held samples are calm samples")
    out = rig.step(frame_of(250))
    check(len(out) == 1 and out[0]["tur"] == "ekran" and out[0]["parlaklik"] > 0.3,
          "a flash after a long static screen is a moment at once (no second warm-up)")
    rig.step(NOFRAME)
    check(rig.sense.stats["moments"] == 1, "the picture holding after the flash is not a second moment")
    # a hold re-arms the edge: the screen holds, then the next flash is a new moment
    rig.run([NOFRAME] * 30)
    check(len(rig.step(frame_of(40))) == 1 and rig.sense.stats["moments"] == 2, "after the hold the next jolt fires again")
    # nothing seen yet / only black seen: a hold stays quiet (and does not crash)
    rig = Rig(cfg=cfg)
    check(rig.run([NOFRAME] * 5) == [] and rig.sense.stats["unchanged"] == 5, "no frame at all yet: quiet")
    rig = Rig(cfg=cfg)
    rig.run([frame_of(0)] * 3 + [NOFRAME] * 5)
    check(rig.sense.stats["black"] == 3 and rig.sense.vis.n == 0, "a black last picture is not fed")
    # the gate closing drops the held picture and releases the capture handle
    rig = Rig(cfg=cfg)
    rig.run(steady(rng, 12)[0])
    check(rig.released == 0, "no release while sampling")
    rig.gate = "eray yok"
    rig.step()
    check(rig.released == 1 and rig.sense._last_ft is None and not rig.sense.active, "gate closed: handle released")
    rig.step()
    check(rig.released == 1, "released once, not on every gated step")
    # a different monitor is a different picture: reset, no spurious moment
    rig = Rig(cfg=cfg)
    rig.run(steady(rng, 20)[0])
    rig.rect = (1920, 0, 3840, 1080)
    out = rig.step(frame_of(220))
    check(out == [] and rig.sense.vis.n == 1 and rig.sense.last_rect == (1920, 0, 3840, 1080),
          "foreground monitor changed: baselines restart, the new picture is not a jump")
    check(rig.grabs[-1][0] == (1920, 0, 3840, 1080), "and it grabs the new monitor")


class FakeCam:
    def __init__(self, idx, frames, color):
        self.idx, self.frames, self.color = idx, frames, color
        self.is_released = False
        self.grabs = 0

    def grab(self, copy=True):
        self.grabs += 1
        if isinstance(self.frames, Exception):
            raise self.frames
        return self.frames.pop(0) if self.frames else None

    def release(self):
        self.is_released = True


def fake_dxcam(outputs, frames_by_idx, created, fail=None):
    def out(l, t, r, b):
        return SimpleNamespace(update_desc=lambda: None,
                               desc=SimpleNamespace(DesktopCoordinates=SimpleNamespace(left=l, top=t, right=r, bottom=b)))

    def create(device_idx=0, output_idx=None, output_color="RGB", **kw):
        if fail:
            raise fail
        cam = FakeCam(output_idx, frames_by_idx[output_idx], output_color)
        created.append(cam)
        return cam

    return SimpleNamespace(DXFactory=lambda: SimpleNamespace(outputs=[[out(*o) for o in outputs]]), create=create)


def bgra_frame(h, w, b, g, r):
    f = np.zeros((h, w, 4), dtype=np.uint8)
    f[..., 0], f[..., 1], f[..., 2], f[..., 3] = b, g, r, 255
    return f


def dxgi_capture():
    logs = []
    tiny = np.full((54, 96, 3), 90, dtype=np.uint8)
    primary, second = (0, 0, 1920, 1080), (-1080, -545, 0, 1375)

    def reset():
        FS.release_dxgi()
        FS._DXGI.update(obj=None, gone=False, retry_at=0.0, strikes=0, told="")

    with patch.object(FS, "_log", lambda msg, level="info": logs.append((level, msg))), \
            patch.object(FS, "grab_gdi", lambda rect, w, h: tiny.copy()), \
            patch.object(FS, "grab_mss", lambda rect, w, h: tiny.copy()), \
            patch.object(FS, "_cfg", lambda k: True if k == "omni.hide_self_from_capture" else None):
        # a real frame: BGRA view -> tiny RGB (96x54), channel order right, own copy, handle opened for the right output
        reset()
        created = []
        frames = {0: [bgra_frame(1080, 1920, 10, 20, 30), None, None], 1: [bgra_frame(1920, 1080, 1, 2, 3)]}
        with patch.dict(sys.modules, {"dxcam": fake_dxcam([primary, second], frames, created)}):
            got = FS._real_grab(primary, 96, 54, "dxgi")
            rgb, ms, method = got
            check(method == "dxgi" and rgb.shape == (54, 96, 3) and rgb.dtype == np.uint8 and ms >= 0
                  and tuple(rgb[0, 0]) == (30, 20, 10) and rgb.flags["C_CONTIGUOUS"], f"dxgi frame -> tiny RGB {rgb.shape}")
            check(len(created) == 1 and created[0].idx == 0 and created[0].color == "BGRA", "camera of the foreground output")
            # no new frame: None picture, not a failure, still method dxgi, nothing falls back
            got = FS._real_grab(primary, 96, 54, "dxgi")
            check(got[0] is None and got[2] == "dxgi" and got[1] >= 0 and len(created) == 1, "None from DXGI = no new frame")
            check(FS.grab_dxgi(primary) is None, "grab_dxgi: None = nothing changed")
            # the monitor changes: the old camera is released, a new one made for the new output
            rgb, ms, method = FS._real_grab(second, 96, 54, "dxgi")
            check(created[0].is_released and len(created) == 2 and created[1].idx == 1 and not created[1].is_released
                  and method == "dxgi" and rgb.shape == (54, 96, 3) and tuple(rgb[0, 0]) == (3, 2, 1),
                  "monitor changed: camera released, a new one for the other output")
            # a camera that dxcam already released (display change) is made again
            created[1].is_released = True
            FS._real_grab(second, 96, 54, "dxgi")
            check(len(created) == 3, "a released camera is replaced")
            # a BGR camera (someone else in this process created it first) still reads right
            created[2].frames = [np.dstack([np.full((1080, 1920), v, np.uint8) for v in (7, 8, 9)])]
            check(tuple(FS.grab_dxgi(second)[0, 0]) == (9, 8, 7), "3-channel BGR frames are handled")
            # stop / gate-off: release frees the handle, idempotent
            FS.release_dxgi()
            FS.release_dxgi()
            check(created[2].is_released and FS._DXGI["obj"] is None, "release_dxgi frees the duplication handle")
            # the camera is made again after a release (the sense woke up)
            FS._real_grab(primary, 96, 54, "dxgi")
            check(len(created) == 4, "after a release the next grab opens a camera again")
            reset()
            check(created[3].is_released, "reset released it")
        check(logs == [], f"nothing logged on the happy path: {logs}")

        # the rect belongs to no output: an open error, GDI takes the sample, logged once, retried later
        reset()
        created = []
        with patch.dict(sys.modules, {"dxcam": fake_dxcam([primary], {0: []}, created)}):
            got = FS._real_grab((5000, 0, 6920, 1080), 96, 54, "dxgi")
            check(got[2] == "gdi" and got[0].shape == (54, 96, 3) and not created, "no output for the rect: gdi")
            check(FS._DXGI["retry_at"] > time.monotonic() and len(logs) == 1 and logs[0][0] == "warning"
                  and "gdi kullaniliyor" in logs[0][1], f"logged once: {logs}")
            check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "gdi" and len(logs) == 1, "shelved: gdi, no second log")
            FS._DXGI["retry_at"] = 0.0                  # the wait is over
            got = FS._real_grab(primary, 96, 54, "dxgi")
            check(FS._DXGI["obj"] is not None and len(logs) == 1 and got[2] in ("dxgi", "gdi"), "tried again after the wait")
        reset()

        # dxcam.create itself fails
        logs.clear()
        with patch.dict(sys.modules, {"dxcam": fake_dxcam([primary], {0: []}, [], fail=OSError("duplication denied"))}):
            check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "gdi", "create failed: gdi")
            check(len(logs) == 1 and "OSError" in logs[0][1], f"create failed: logged once ({logs})")
        reset()

        # dxcam is not installed: gone for good, one log line, gdi (and mss when gdi is broken too)
        logs.clear()
        with patch.dict(sys.modules, {"dxcam": None}):
            for _ in range(3):
                check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "gdi", "no dxcam: gdi")
            check(FS._DXGI["gone"] and len(logs) == 1 and "dxcam" in logs[0][1], f"missing dxcam logged once: {logs}")
            FS._DXGI["retry_at"] = 0.0
            check(not FS._dxgi_usable(), "gone stays gone")
        reset()

        # grab errors at run time: each one is that sample's problem (gdi), the third shelves DXGI
        logs.clear()
        created = []
        with patch.dict(sys.modules, {"dxcam": fake_dxcam([primary], {0: RuntimeError("access lost")}, created)}):
            for i in range(FS.DXGI_STRIKES - 1):
                check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "gdi" and FS._dxgi_usable(), f"error {i + 1}: gdi this sample")
            check(not logs, "a hiccup is not logged")
            check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "gdi" and not FS._dxgi_usable() and len(logs) == 1
                  and created[0].is_released, "repeated errors: shelved, handle released, logged once")
            # a good frame resets the strikes
        reset()
        created = []
        with patch.dict(sys.modules, {"dxcam": fake_dxcam([primary], {0: RuntimeError("x")}, created)}):
            FS._real_grab(primary, 96, 54, "dxgi")
            created[0].frames = [bgra_frame(1080, 1920, 1, 1, 1)]
            check(FS._real_grab(primary, 96, 54, "dxgi")[2] == "dxgi" and FS._DXGI["strikes"] == 0, "a good frame clears the strikes")
        reset()
        # method gdi / mss never touch dxgi
        check(FS._real_grab(primary, 96, 54, "gdi")[2] == "gdi" and FS._DXGI["obj"] is None, "gdi does not open dxgi")
        check(FS._real_grab(primary, 96, 54, "mss")[2] == "mss", "mss is mss")

    # stop() hands the handle back through the sense
    rig = Rig()
    FS.set_sense(rig.sense)
    try:
        FS.stop()
        check(rig.released >= 1, "stop() releases the capture handle")
    finally:
        FS.set_sense(None)
    # the settings
    from core import config
    st = config.SETTINGS
    check(st["seyirci.grab_method"].default == "dxgi" and st["seyirci.grab_ms_max"].default == 6.0
          and st["seyirci.grab_ms_max_slow"].default == 25.0, "config: dxgi default, 6 ms, 25 ms for the fallbacks")
    check(FS._CFG_DEFAULTS["seyirci.grab_method"] == "dxgi", "module default is dxgi")


def frames_for_the_look():
    rng = np.random.RandomState(6)
    rig = Rig()
    rig.ring_frames = [SimpleNamespace(ts=1000.0 + i * 0.5, jpeg=f"R{i}".encode()) for i in range(0, 30)]
    seq, base = steady(rng, 25)
    out = rig.run(seq + [frame_of(250)])
    m = out[0]
    ts = m["ts"]
    before, after = rig.sense.frames(m["ani_id"])
    want = min(rig.ring_frames, key=lambda f: abs(f.ts - (ts - FS.BEFORE_LEAD_S)))
    check(before == want.jpeg and after == b"AFTER", "before = ring frame nearest ts-0.3, after = a fresh grab")
    check(rig.big_grabs[-1] == (RECT, 1024), "after: the game monitor at the configured long edge")
    check(rig.clock.t <= ts + 0.4 + 0.03 and rig.slept, "waits for the jolt to settle, never past settle_max_sec")
    check(rig.sense.frames("nope") == (None, None), "unknown moment -> nothing")
    # the sampler's calm samples end the wait early
    rig2 = Rig()
    rig2.ring_frames = []
    seq2, base2 = steady(rng, 25)
    out = rig2.run(seq2 + [frame_of(250)])
    ani = out[0]
    rig2.run(steady(rng, 3, base2)[0])        # calm samples after the moment
    slept = len(rig2.slept)
    rig2.sense.frames(ani["ani_id"])
    check(len(rig2.slept) == slept and rig2.sense.moment_info(ani["ani_id"])["before"] is None,
          "calm already: no waiting; empty ring -> no before picture")
    # a game on another monitor has no true before picture
    rig3 = Rig(primary=(1920, 0, 3840, 1080))
    rig3.ring_frames = [SimpleNamespace(ts=1000.0 + i * 0.5, jpeg=b"R") for i in range(30)]
    out = rig3.run(steady(rng, 25)[0] + [frame_of(250)])
    check(rig3.sense.frames(out[0]["ani_id"], wait=False)[0] is None, "monitor is not the primary: no before picture")
    # only the last three moments are kept (RAM only)
    rig4 = Rig()
    ids = []
    for i in range(5):
        rig4.clock.t += 5
        ids.append(rig4.sense._emit(FS.Hit(FS.EKRAN, 0.5), rig4.clock.t)["ani_id"])
    check(list(rig4.sense.moments) == ids[-3:], "the last three moments are kept")
    src = Path(FS.__file__).read_text(encoding="utf-8")
    check("open(" not in src and ".save(" in src and "to_file" not in src and "write_bytes" not in src,
          "frames are never written to disk (the one JPEG save is into a RAM buffer)")


def scene_picture(rng):
    """A distinct shot: an 8x9 grid of block brightnesses (its dHash is the grid's left/right order, robust to noise)."""
    grid = rng.randint(20, 236, (8, 9))
    img = np.full((54, 96), 128, dtype=np.int32)
    img[:48, :90] = np.kron(grid, np.ones((6, 10), dtype=np.int32))
    return np.stack([img] * 3, axis=2)


def a_looping_video_is_recognised():
    """Audit 12-13 cause 2: a loop A->B->C->A->B->C. A picture seen again in this watching session is a fact
    (`sahne_kez`, `sahne_sira` when the shot before it also came before the earlier sighting) and a weaker stimulus
    (`guc` = raw / times seen); the settled reading is kept for the look; the session's memory ends with the gate."""
    rng = np.random.RandomState(11)
    shots = [scene_picture(rng) for _ in range(3)]
    rig = Rig()
    out = []
    for i in (0, 1, 2, 0, 1, 2, 0):
        out += rig.run(steady(rng, 40, shots[i], jitter=1)[0], dt=0.5)
    check(len(out) == 6, f"one moment per cut ({len(out)})")
    kez = [m["sahne_kez"] for m in out]
    check(kez == [1, 1, 1, 2, 2, 2], f"first sightings, then each shot seen a second time: {kez}")
    check([m["sahne_sira"] for m in out] == [0, 0, 0, 0, 1, 1], f"the loop shows in the order: {[m['sahne_sira'] for m in out]}")
    check(all(abs(m["guc"] - m["guc_ham"] / m["sahne_kez"]) < 0.002 for m in out) and out[4]["guc"] < out[4]["guc_ham"],
          "a familiar picture is a weaker stimulus; the raw strength rides along")
    check(out[4]["sahne_ilk_sn"] > 0 and any("sahne_kez=2" in line for line in rig.logs), "first-sighting age and the log say it")
    info = rig.sense.moment_info(out[-1]["ani_id"])
    check(info["sahne"]["kez"] == 2 and info["sahne"]["sira"] is True, f"the settled reading is kept for the look: {info['sahne']}")
    check(rig.sense.session_t is not None and FS.SENSE is not rig.sense, "a watching session is open while it samples")
    rig.gate = "eray yok"
    rig.step()
    check(rig.sense.session_t is None and rig.sense.scenes == [], "the session's scene memory ends with the gate")
    rig.gate = ""
    again = []
    for i in (1, 2):
        again += rig.run(steady(rng, 40, shots[i], jitter=1)[0], dt=0.5)
    check(again and all(m["sahne_kez"] == 1 for m in again), "a new session starts with fresh eyes")
    # audio moments carry no scene
    a = rig.sense._emit(FS.Hit(FS.SES, 0.6, kat=4.0), rig.clock.t)
    check(a["sahne_kez"] == 1 and a["guc"] == 0.6 and a["sahne_sira"] == 0, "a sound is not a scene")


def coverage_and_module():
    rng = np.random.RandomState(7)
    rig = Rig()
    check(not rig.sense.covers("ekran"), "not covering before any sample")
    rig.run(steady(rng, 3)[0])
    check(rig.sense.covers("ekran") and rig.sense.covers("ses") and not rig.sense.covers("imlec"), "covers while active")
    rig.clock.t += FS.COVER_S + 1
    check(not rig.sense.covers("ekran"), "stops covering when samples stop")
    check(FS.start.__doc__ and FS.enabled() is False and FS.start() is False and FS._ON is False,
          "seyirci.enabled defaults OFF: start() starts nothing")
    from core import config
    s = config.SETTINGS
    check(s["seyirci.enabled"].default is False and s["seyirci.sample_hz"].default == 8.0
          and s["seyirci.settle_max_sec"].default == 0.4 and s["seyirci.frame_long_edge"].default == 1024
          and s["seyirci.grab_ms_max"].default == 6.0, "config keys and defaults")
    check(bus.SAHNE_ANI == "scene.moment" and bus.SAHNE_ANI in bus.TOPICS, "topic registered")
    st = rig.sense.status()
    check({"on", "active", "hz", "samples", "moments", "grab_ms_p50", "grab_ms_p90"} <= set(st), f"status keys: {sorted(st)}")
    from perception import reflex
    check(FS.BASE_TAU_S == reflex.JOLT_TAU_S, "the screen's normal uses the reflex's tau")
    # the real publisher goes to the bus topic (captured: no real subscriber, no real body, is touched here)
    with patch.object(bus, "publish") as pub:
        FS._publish(v=1, ani_id="x", tur="ekran", guc=0.5)
        check(pub.call_args.args == (bus.SAHNE_ANI,) and pub.call_args.kwargs["ani_id"] == "x",
              "published on the SAHNE_ANI topic")


def window_state_probe():
    from tools import window_state
    return window_state.visible_by_monitor()


def monitor_choice():
    """Which monitor the sense samples: the watched thing's, not simply the foreground window's (live bench 2026-12-13)."""
    mon1, mon2 = (0, 0, 1920, 1080), (-1080, -545, 0, 1375)
    claude, game, own = 501, 502, 503

    def pick(fg=claude, covering=(), watched=None, own_set=(own,), last=None):
        FS._LAST_GAME_RECT["rect"] = last
        mons = {claude: mon2, game: mon1, own: mon1}
        with patch.object(FS, "_foreground_hwnd", lambda: fg), patch.object(FS, "_own_hwnds", lambda: set(own_set)), \
                patch.object(FS, "_covering", lambda: list(covering)), patch.object(FS, "_watched_rect", lambda: watched), \
                patch.object(FS, "_monitor_rect_of", lambda h: mons.get(h)), patch.object(FS, "_real_primary", lambda: mon1):
            return FS._real_rect()

    check(pick() == mon2, "nothing covers, nothing watched: the foreground window's monitor (today's behaviour)")
    check(pick(covering=[(game, mon1)]) == mon1, "a full-screen window on MON 1 while Claude is in front on MON 2: MON 1")
    check(pick(fg=game, covering=[(game, mon1), (claude, mon2)]) == mon1, "the foreground window covers its monitor: it")
    check(pick(fg=claude, covering=[(claude, mon2), (game, mon1)], watched=mon1) == mon2,
          "the foreground window covers its monitor and is in front: it wins over the watched one")
    check(pick(watched=mon1) == mon1, "a non-covering media window she watches on MON 1: MON 1")
    check(pick(covering=[(game, mon1)], watched=mon2) == mon2, "the watch activity's own window beats a guess")
    both = [(game, mon1), (claude, mon2)]
    check(pick(fg=own, covering=both, last=mon2) == mon2 and pick(fg=own, covering=both, last=mon1) == mon1,
          "two covering monitors, own window in front: the last pick holds (no flip-flop)")
    check(pick(fg=own, last=mon2) == mon2 and pick(fg=own) == mon1, "own window in front, nothing known: last pick, else primary")
    check(pick(fg=0) == mon1, "no foreground window at all: primary")
    pick(covering=[(game, mon1)])
    check(FS._LAST_GAME_RECT["rect"] == mon1, "the pick is remembered")
    FS._LAST_GAME_RECT["rect"] = None

    # a changed monitor is a new picture: the detector resets (the DXGI camera follows the rect via its own locate/recreate)
    rig = Rig()
    rng = np.random.RandomState(3)
    rig.rect = mon1
    rig.run(steady(rng, 8)[0])
    rig.rect = mon2
    rig.run(steady(rng, 2)[0])
    check(rig.grabs[-1][0] == mon2 and rig.sense.last_rect == mon2, "the grab follows the chosen monitor")

    import ctypes
    if sys.platform == "win32":
        check(FS._user32() is not ctypes.windll.user32 and FS._user32() is FS._user32(),
              "fast_sense keeps a private user32 (its argtypes must not leak into window_state's calls)")
        FS._rect_of_monitor(None)
        check(isinstance(window_state_probe(), list), "window_state still works after fast_sense touched monitor APIs")

    # the real plumbing: covering_windows needs a real desktop, so only its contract is checked here (no windows made)
    from tools import window_state
    check(window_state.covering_windows(skip_hwnds=(1, 2)) is not None and isinstance(window_state.covering_windows(), list),
          "covering_windows returns a list")


def main():
    for fn in (visual_moments, pan_compensation, black_and_grab_failures, audio_onsets, callback_path_only_appends,
               gating, self_throttle, no_new_frame_is_a_fact, dxgi_capture, frames_for_the_look,
               a_looping_video_is_recognised, coverage_and_module, monitor_choice):
        fn()
    print(f"FAST SENSE TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
