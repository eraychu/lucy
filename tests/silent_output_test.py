"""JARVIS_SILENT_OUTPUT (2026-12-11): a driven test copy of Lucy must be inaudible, yet behave as if every clip had played.

One seam, `voice/speaker._play_wav_bytes`: the only place her voice reaches an output device (the PC mixer, or the phone page
over `jarvis_bridge.send_audio`). With the switch set, the bytes handed to the device layer are the same clip with every sample
zero; the lip-sync envelope, the wait for the clip's real length, the loudness log record and the barge state are untouched.
Fake mixer / bridge: nothing is played, no device is opened."""
import importlib.util
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="silent_output_logs_"))
os.environ.pop("JARVIS_SILENT_OUTPUT", None)   # the process starts with the variable unset; tests flip the module flag

import numpy as np  # noqa: E402

import jarvis_bridge  # noqa: E402
from voice import loudness, self_facts  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0
SEC = 0.4


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wav(sec=SEC, sr=44100):
    t = np.arange(int(sr * sec)) / sr
    pcm = (np.sin(2 * np.pi * 220 * t) * 12000).astype("<i2").tobytes()
    n = len(pcm)
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16, b"data", n) + pcm


class _Chan:
    """Busy for the clip's own length after play(): the device layer's clock."""

    def __init__(self, mixer):
        self.mixer = mixer
        self.end = 0.0
        self.volume = None

    def play(self, sound):
        self.mixer.played.append(sound.raw)
        self.end = time.monotonic() + sound.length

    def get_busy(self):
        return time.monotonic() < self.end

    def stop(self):
        self.end = 0.0

    def set_volume(self, v):
        self.volume = v


class _Snd:
    def __init__(self, raw):
        self.raw = raw
        x, sr = loudness._parse_wav(raw)
        self.samples = x
        self.length = x.size / float(sr)

    def get_length(self):
        return self.length

    def set_volume(self, v):
        pass


class _Mixer:
    """Every byte that reaches `Sound(...)` / `Channel.play(...)` is the device layer's input; record it."""

    def __init__(self):
        self.sounds = []
        self.played = []
        self.chan = _Chan(self)

    def init(self, **k):
        pass

    def quit(self):
        pass

    def get_init(self):
        return (44100, -16, 1)

    def set_num_channels(self, n):
        pass

    def Channel(self, i):
        return self.chan

    def Sound(self, f):
        s = _Snd(f.read())
        self.sounds.append(s)
        return s


def _speaker(mixer):
    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.__dict__.update(dict(_play_lock=threading.Lock(), _current_stop_event=None, _speaking=False, _mixer_ready=True,
                            _channel=mixer.chan, _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                            _stream_completed=False, _audio_started_for=None, _ducked=False, _now_playing=""))
    return sp


def _play(silent, phone=False):
    """Run one `_play_wav_bytes` against the fakes; returns (mixer, phone_clips, seconds, record_calls, envelope_inputs)."""
    mx = _Mixer()
    phone_clips, records, env_in = [], [], []

    def fake_send_audio(wav, text=""):
        phone_clips.append(bytes(wav))
        return 1

    def fake_envelope(wav, fps=40):
        env_in.append(bytes(wav))
        return [0.5, 0.4]

    fake_server = type(sys)("server")
    fake_server.audio_goes_to_phone = lambda: phone
    real_record = loudness.record
    with patch.object(S.pygame, "mixer", mx), patch.object(loudness, "_SILENT", silent), \
            patch.object(jarvis_bridge, "set_state", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "send_amplitude", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "compute_rms_envelope", fake_envelope), \
            patch.object(jarvis_bridge, "compute_mouth_tone", lambda *a, **k: []), \
            patch.object(jarvis_bridge, "send_audio", fake_send_audio), \
            patch.object(loudness, "record", lambda *a, **k: (records.append(1), real_record(*a, **k))), \
            patch.dict(sys.modules, {"server": fake_server}):
        sp = _speaker(mx)
        ev = threading.Event()
        t0 = time.monotonic()
        sp._play_wav_bytes(S._Clip(_wav()) if hasattr(S, "_Clip") else _wav(), ev, "merhaba")
        took = time.monotonic() - t0
        check(sp._spoken_texts == ["merhaba"], f"the clip counts as spoken (silent={silent}): {sp._spoken_texts}")
        check(not ev.is_set() and sp._now_playing == "", "no stop was needed and nothing is left 'playing'")
    return mx, phone_clips, took, records, env_in


def _nonzero(samples):
    return bool(np.any(np.abs(samples) > 0))


def device_layer():
    # unset: the device write is made as before, with audible samples
    mx, _ph, took, records, _env = _play(False)
    check(len(mx.played) == 1, "unset: the channel got exactly one clip")
    check(_nonzero(loudness._parse_wav(mx.played[0])[0]), "unset: the device receives non-zero samples")
    check(took >= SEC * 0.9, f"unset: the call takes the clip's length: {took:.2f}s")
    check(len(records) == 1, "unset: one loudness record")
    # set: the device layer still gets one clip of the same length, every sample zero
    mx2, _ph2, took2, records2, env2 = _play(True)
    check(len(mx2.played) == 1, "set: the channel still gets one clip (the playback path is the same)")
    x, sr = loudness._parse_wav(mx2.played[0])
    check(x.size > 0 and not _nonzero(x), "set: the device receives no non-zero sample")
    check(all(not _nonzero(s.samples) for s in mx2.sounds[1:]), "set: every Sound built for playback is silent")
    real_n = loudness._parse_wav(_wav())[0].size
    check(abs(x.size - real_n) <= 1 and sr == 44100, f"set: same length and rate as the clip ({x.size} vs {real_n})")
    check(took2 >= SEC * 0.9 and abs(took2 - took) < 0.35, f"set: takes the clip's real duration: {took2:.2f}s vs {took:.2f}s")
    check(len(records2) == 1, "set: the loudness record (log line) is still written")
    check(len(env2) == 1 and _nonzero(loudness._parse_wav(env2[0])[0]), "set: the lip-sync envelope still comes from the REAL clip")


def phone_path():
    # a phone that opted in gets the clip instead of the PC mixer: in a silent run that clip is silent too
    mx, ph, took, _r, _e = _play(False, phone=True)
    check(not mx.played and len(ph) == 1 and _nonzero(loudness._parse_wav(ph[0])[0]), "unset: the phone gets the audible clip")
    mx2, ph2, took2, _r2, _e2 = _play(True, phone=True)
    check(not mx2.played and len(ph2) == 1, "set: the phone path is still taken (routing unchanged)")
    check(not _nonzero(loudness._parse_wav(ph2[0])[0]), "set: the clip sent to the phone is silent")
    check(took2 >= SEC * 0.9, f"set: the phone path still takes the clip's duration: {took2:.2f}s")


def silence_helper():
    wav = _wav()
    s = loudness.silence(wav)
    x, sr = loudness._parse_wav(s)
    check(not _nonzero(x) and x.size == loudness._parse_wav(wav)[0].size and sr == 44100, "silence(): zeros, same length and rate")
    j = loudness.silence(b"not a wav at all", 0.5)   # an undecodable clip must never be passed through
    xj, srj = loudness._parse_wav(j)
    check(not _nonzero(xj) and abs(xj.size / srj - 0.5) < 0.01, "silence(): an unparseable clip becomes zeros of the given duration")
    check(len(loudness.silence(b"", 0.0)) > 44, "silence(): an empty input does not raise and still has a length")


def read_once_per_process():
    code = "from voice import loudness; print(loudness.silent_output())"
    for val, want in (("1", "True"), ("", "False"), ("0", "False")):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        env.pop("JARVIS_SILENT_OUTPUT", None)
        if val:
            env["JARVIS_SILENT_OUTPUT"] = val
        out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)
        check(out.stdout.strip().endswith(want), f"JARVIS_SILENT_OUTPUT={val!r} -> {want}: {out.stdout!r} {out.stderr[-200:]!r}")
    src = (ROOT / "voice" / "loudness.py").read_text(encoding="utf-8")
    check(src.count('os.environ.get("JARVIS_SILENT_OUTPUT"') == 1, "the variable is read in exactly one place (module level)")


def driver_wiring():
    spec = importlib.util.spec_from_file_location("_lucy_drive_silent", ROOT / "tools" / "lucy_drive.py")
    drv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drv)
    env = {}
    drv._set_silent(env, sound=False)
    check(env.get("JARVIS_SILENT_OUTPUT") == "1", "a driven run is silent by default")
    env = {"JARVIS_SILENT_OUTPUT": "1"}
    drv._set_silent(env, sound=True)
    check("JARVIS_SILENT_OUTPUT" not in env, "--sound keeps her voice audible")
    src = (ROOT / "tools" / "lucy_drive.py").read_text(encoding="utf-8")
    check('sound="--sound" in sys.argv[2:]' in src, "--sound is parsed like --mic")
    check("_set_silent(env, sound)" in src and "def start(dev: bool = False, mic: bool = False, sound: bool = False" in src,
          "start() applies the switch to the child's environment")
    check(src.index("_set_silent(env, sound)") < src.index("subprocess.Popen([sys.executable, \"run_jarvis3d.py\"]"),
          "the switch is set before the child process is spawned")


def her_fact():
    with patch.object(loudness, "_READY", {"on": True}):
        with patch.object(loudness, "_SILENT", False):
            off = " ".join(self_facts.fact_lines())
        with patch.object(loudness, "_SILENT", True):
            on = self_facts.fact_lines()
    check("hoparlörlerden çalınmıyor" not in off, "unset: no silent-run fact")
    check(len([x for x in on if "hoparlörlerden çalınmıyor" in x]) == 1, f"set: exactly one silent-run fact line: {on}")
    check(all("\n" not in x for x in on) and len(on[0]) < 220, "one short sentence")
    from core import self_knowledge
    src = (ROOT / "core" / "self_knowledge.py").read_text(encoding="utf-8")
    check("_loud.silent_output()" in src and "kosu and not _sessiz" in src, "the output-device line is not told in a silent run")
    check(callable(self_knowledge.facts), "self_knowledge still imports")


def only_one_device_write():
    # every place that can put her voice on a device is inside `_play_wav_bytes`
    src = (ROOT / "voice" / "speaker.py").read_text(encoding="utf-8")
    check(src.count(".play(") == 1 and src.count("mixer.Sound(") == 2, "speaker.py: one channel.play, Sound built in one function only")
    for rel in ("core", "mind", "body", "tools", "perception", "soul"):
        for p in (ROOT / rel).rglob("*.py"):
            t = p.read_text(encoding="utf-8", errors="ignore")
            check("pygame.mixer" not in t and "sd.play(" not in t and "OutputStream" not in t and "winsound" not in t,
                  f"{p.relative_to(ROOT)}: no other output-device writer")


def main():
    device_layer()
    phone_path()
    silence_helper()
    read_once_per_process()
    driver_wiring()
    her_fact()
    only_one_device_write()
    print(f"SESSIZ CIKIS TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
