"""Living speech, step 1 (voice/speaker.py): one sentence ahead, generation tags, clip length, flag-off path.

Pins: with canli_soz on the synth worker buys at most about one sentence ahead of what is heard (tiny clips: two); with it
off the old behaviour is exact (everything synthesized at once, untagged queues, a line under 220 characters is ONE clip);
a clip of a replaced generation (in flight in the synth worker, or already queued) never plays; clip length comes from the
WAV header; a barge cut keeps the same `_last_interrupt` text in both modes; silent output runs the same path.
Fakes only: a fake pygame mixer whose channel is busy for the clip's real length (clips are short), an instant fake synth."""
import contextlib
import os
import struct
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="speaker_ahead_logs_"))

import jarvis_bridge  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wav(sec):
    n = int(44100 * sec) * 2
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1, 44100, 88200, 2, 16, b"data", n) + b"\0" * n


class _Chan:
    """Busy for exactly the length of the sound last played."""

    def __init__(self):
        self.until = 0.0
        self.stopped = 0

    def get_busy(self):
        return time.monotonic() < self.until

    def play(self, sound):
        self.until = time.monotonic() + sound.length

    def stop(self):
        self.stopped += 1
        self.until = 0.0

    def set_volume(self, v):
        pass


class _Mixer:
    def __init__(self):
        self.chan = _Chan()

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
        sec = S._wav_seconds(f.getvalue())
        return type("Snd", (), {"length": sec, "get_length": lambda self: sec, "set_volume": lambda self, v: None})()


class _Rig:
    """A speaker with a fake mixer, an instant fake synth (clip length by `dur_of(text)`) and a play recorder."""

    def __init__(self, dur_of, gate=None):
        self.mx = _Mixer()
        self.synth = []        # (text, played_count_at_call)
        self.played = []       # (text, monotonic)
        self.dur_of = dur_of
        self.gate = gate       # optional {text: Event} the fake synth waits for (a clip "in flight")
        sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
        sp.__dict__.update(dict(_play_lock=threading.Lock(), _current_stop_event=None, _speaking=False, _mixer_ready=True,
                                _channel=self.mx.chan, _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                                _stream_completed=False, _audio_started_for=None, _ducked=False, _now_playing="",
                                _text_queue=None, _audio_queue=None, _synth_thread=None, _play_thread=None,
                                user_speaking_fn=None, _fish_tags=False))
        self.sp = sp
        orig_play = sp._play_wav_bytes

        def fake_synth(text, stop_event):
            self.synth.append((text, len(self.played)))
            ev = (self.gate or {}).get(text)
            if ev is not None:
                ev.wait(5)
            return S._tag_clip(_wav(self.dur_of(text)), text)

        def rec_play(wav, stop_event, text="", sub_text=""):
            self.played.append((text, time.monotonic()))
            return orig_play(wav, stop_event, text=text, sub_text=sub_text)

        sp._synthesize_bytes = fake_synth
        sp._play_wav_bytes = rec_play

    def run_stream(self, sentences, **kw):
        sp = self.sp
        assert sp.start_stream(**kw) is not False
        ev = sp._current_stop_event
        for s in sentences:
            sp.push_stream(s)
        sp.end_stream()
        return ev

    def join(self, timeout=15.0):
        sp = self.sp
        for t in (sp._synth_thread, sp._play_thread):
            if t is not None:
                t.join(timeout)


@contextlib.contextmanager
def _env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    os.environ.update({k: str(v) for k, v in kv.items()})
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@contextlib.contextmanager
def _patched(rig):
    fake_server = type("Srv", (), {"audio_goes_to_phone": staticmethod(lambda: False)})
    with patch.object(S.pygame, "mixer", rig.mx), \
         patch.dict(sys.modules, {"server": fake_server}), \
         patch.object(jarvis_bridge, "set_state", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "send_amplitude", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "send_audio_stop", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "compute_rms_envelope", lambda *a, **k: []), \
         patch.object(jarvis_bridge, "compute_mouth_tone", lambda *a, **k: []), \
         patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
        yield


SENTS = ["Birinci cümle burada.", "İkinci cümle burada.", "Üçüncü cümle burada.", "Dördüncü cümle burada.",
         "Beşinci cümle burada.", "Altıncı cümle burada."]


def test_one_ahead():
    """3 s clips in the design, 0.6 s here with a 0.4 s budget: synth call k happens only once clip k-1 has started."""
    rig = _Rig(lambda t: 0.6)
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=0.4), _patched(rig):
        ev = rig.run_stream(SENTS)
        check(ev.living_on is True, "the stream is living")
        time.sleep(0.25)
        check(len(rig.synth) <= 2, f"one ahead while the first clip plays: {len(rig.synth)} bought")
        rig.join()
    for k, (_text, played_at) in enumerate(rig.synth, start=1):
        check(k <= played_at + 1, f"synth call {k} at {played_at} clips started: never more than one ahead")
    check([t for t, _ in rig.played] == SENTS, f"all played in order: {[t for t, _ in rig.played]}")
    check(rig.sp.stream_completed(), "the stream completed naturally")
    gaps = [rig.played[i + 1][1] - rig.played[i][1] - 0.6 for i in range(len(rig.played) - 1)]
    check(max(gaps) < 0.35, f"instant synth leaves no real gap between clips: {max(gaps):.2f}")


def test_short_clips_two_ahead():
    rig = _Rig(lambda t: 0.15)
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=0.4), _patched(rig):
        rig.run_stream(SENTS)
        rig.join()
    spread = max(k - p for k, (_t, p) in enumerate(rig.synth, start=1))
    check(spread >= 2, f"tiny clips run two ahead: {spread}")
    rig2 = _Rig(lambda t: 0.6)
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=0.4), _patched(rig2):
        rig2.run_stream(SENTS[:4])
        rig2.join()
    spread2 = max(k - p for k, (_t, p) in enumerate(rig2.synth, start=1))
    check(spread2 <= 1, f"normal clips stay one ahead: {spread2}")


def test_flag_off_unbounded():
    """canli_soz.enabled off = today's speaker: everything bought at once, untagged queues, the 220-character rule."""
    rig = _Rig(lambda t: 0.5)
    with _env(JARVIS_CANLI_SOZ_ENABLED="0"), _patched(rig):
        ev = rig.run_stream(SENTS)
        check(ev.living_on is False, "flag off: the stream is not living")
        time.sleep(0.3)
        check(len(rig.synth) == 6, f"all six bought while the first clip plays: {len(rig.synth)}")
        with ev.audio_q.mutex:
            queued = list(ev.audio_q.queue)
        check(queued and all(isinstance(i, tuple) and len(i) == 2 for i in queued if i is not None),
              "untagged (clean, wav) items, as before")
        rig.join()
        check([t for t, _ in rig.played] == SENTS, "flag off plays everything in order")
        rig2 = _Rig(lambda t: 0.1)
    with _env(JARVIS_CANLI_SOZ_ENABLED="0"), _patched(rig2):
        rig2.sp.speak("Bir. İki. Üç.", block=True)
        check(len(rig2.synth) == 1, f"flag off: a line under 220 characters is ONE clip: {len(rig2.synth)}")
    rig3 = _Rig(lambda t: 0.1)
    with _env(JARVIS_CANLI_SOZ_ENABLED="1"), _patched(rig3):
        rig3.sp.speak("Bir. İki. Üç.", block=True)
        check(len(rig3.synth) == 3, f"flag on: every sentence is its own clip: {len(rig3.synth)}")
    rig4 = _Rig(lambda t: 0.1)
    with _env(JARVIS_CANLI_SOZ_ENABLED="1"), _patched(rig4):
        rig4.sp.speak("Bir. İki. Üç.", block=True, living=False)
        check(len(rig4.synth) == 1, "living=False keeps the old single clip even with the flag on")
        check(rig4.sp._current_stop_event.living_on is False, "and the stream is not living")


def _barge(rig, flag):
    texts = ["Bir iki üç dört beş altı.", "İkinci cümle burada geliyor.", "Üçüncü cümle de arkasından."]
    with _env(JARVIS_CANLI_SOZ_ENABLED=flag, JARVIS_CANLI_SOZ_AHEAD_SEC=0.4), _patched(rig):
        rig.run_stream(texts)
        time.sleep(0.3)
        rig.sp.stop()
        rig.join()
    return rig.sp.get_last_interrupt()


def test_barge_mid_stream_same_interrupt():
    on = _barge(_Rig(lambda t: 0.8), "1")
    off = _barge(_Rig(lambda t: 0.8), "0")
    check(on and off, "both modes record the cut")
    check(on["full_text"] == off["full_text"], f"same full text: {on['full_text']!r} / {off['full_text']!r}")
    for it in (on, off):
        check(it["remaining"].endswith("İkinci cümle burada geliyor. Üçüncü cümle de arkasından."),
              f"the unsaid sentences are kept, bought or not: {it['remaining']!r}")
        check(it["cut_word"] in "Bir iki üç dört beş altı.".split(), f"cut inside the first sentence: {it['cut_word']}")


def test_superseded_clip_in_flight_is_dropped():
    """A clip being synthesized while its generation is replaced never plays; a new-generation sentence does."""
    gate = {"Eski cümle.": threading.Event()}
    rig = _Rig(lambda t: 0.2, gate=gate)
    with _patched(rig):
        assert rig.sp.start_stream() is not False
        ev = rig.sp._current_stop_event
        rig.sp.push_stream("Eski cümle.")
        time.sleep(0.15)  # the synth worker is inside the fake synth, waiting on the gate
        check(len(rig.synth) == 1, "the old sentence is in flight")
        with ev.lock:
            ev.gen += 1
        gate["Eski cümle."].set()
        time.sleep(0.2)
        check(rig.played == [], f"the old clip never plays: {rig.played}")
        rig.sp.push_stream("Yeni cümle.")   # tagged with the new generation
        rig.sp.end_stream()
        rig.join()
    check([t for t, _ in rig.played] == ["Yeni cümle."], f"only the new generation plays: {rig.played}")


def test_superseded_clip_already_queued_is_dropped_by_the_player():
    rig = _Rig(lambda t: 0.2)
    with _patched(rig):
        assert rig.sp.start_stream() is not False
        ev = rig.sp._current_stop_event
        with ev.lock:
            ev.gen = 3
        ev.audio_q.put((2, "Eski klip.", _wav(0.2), 0.2))   # a clip of an older generation
        ev.audio_q.put((3, "Güncel klip.", _wav(0.2), 0.2))
        rig.sp.end_stream()
        rig.join()
    check([t for t, _ in rig.played] == ["Güncel klip."], f"{rig.played}")


def test_stale_text_of_old_generation_is_never_bought():
    rig = _Rig(lambda t: 0.2)
    with _patched(rig):
        assert rig.sp.start_stream() is not False
        ev = rig.sp._current_stop_event
        ev.text_q.put((0, "Eski metin."))   # as if queued before a replacement
        with ev.lock:
            ev.gen = 1
        rig.sp.push_stream("Taze metin.")
        rig.sp.end_stream()
        rig.join()
    check([t for t, _ in rig.synth] == ["Taze metin."], f"old text not synthesized: {rig.synth}")


def test_superseded_stream_ignores_pushes():
    rig = _Rig(lambda t: 0.2)
    with _patched(rig):
        assert rig.sp.start_stream() is not False
        ev = rig.sp._current_stop_event
        rig.sp.push_stream("Birinci.")
        ev.superseded = True
        rig.sp.push_stream("Brain'in artık kuyruğu.")
        rig.sp.end_stream()
        rig.join()
    check(rig.sp._pending_texts == [] or rig.sp._pending_texts == ["Birinci."], f"{rig.sp._pending_texts}")
    check(all("kuyruğu" not in t for t, _ in rig.synth), "nothing of the replaced tail was bought")


def test_stream_state_for_the_watcher():
    rig = _Rig(lambda t: 0.2)
    with _patched(rig):
        t0 = time.time()
        assert rig.sp.start_stream(living=True, composed_at=t0 - 5) is not False
        ev = rig.sp._current_stop_event
        check(ev.composed_at == t0 - 5 and ev.gen == 0 and ev.superseded is False and ev.basis is None,
              "per-stream state is stored")
        check(ev.text_q is rig.sp._text_queue and ev.audio_q is rig.sp._audio_queue, "the stream's queues are reachable")
        rig.sp.stop()
        assert rig.sp.start_stream(living=False) is not False
        check(rig.sp._current_stop_event.living is False and rig.sp._current_stop_event.living_on is False,
              "living=False is stored and switches the stream off")
        rig.sp.stop()


def test_clip_length_from_the_header():
    check(abs(S._wav_seconds(_wav(1.5)) - 1.5) < 0.01, "a normal header")
    streaming = bytearray(_wav(1.0))
    struct.pack_into("<I", streaming, 40, 0xFFFFFFFF)   # streaming writer: bogus data size
    check(abs(S._wav_seconds(bytes(streaming)) - 1.0) < 0.01, "a bogus data size is clamped to the bytes present")
    zero = bytearray(_wav(0.5))
    struct.pack_into("<I", zero, 40, 0)
    check(abs(S._wav_seconds(bytes(zero)) - 0.5) < 0.01, "data size 0 = until the end of the bytes")
    check(abs(S._wav_seconds(b"not a wav at all", "x" * 26) - 2.0) < 0.01, "unreadable: estimated from the text (13 cps)")
    check(S.JarvisSpeaker._clip_sec(_wav(0.8), "") > 0.79, "the speaker's own helper")


def test_ahead_sec_counts_playing_rest_and_current_gen_queue():
    import queue as _q
    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    ev = threading.Event()
    ev.gen = 2
    ev.play_until = time.monotonic() + 1.0
    q = _q.Queue()
    q.put((2, "a", b"", 1.5))
    q.put((1, "old", b"", 9.0))   # another generation does not count
    q.put(None)
    a = sp._ahead_sec(ev, q)
    check(2.4 < a < 2.55, f"1.0 playing + 1.5 queued: {a:.2f}")
    ev.play_until = 0.0
    check(abs(sp._ahead_sec(ev, q) - 1.5) < 0.01, "nothing playing")


def test_silent_output_runs_the_same_path():
    rig = _Rig(lambda t: 0.3)
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=0.2), _patched(rig), patch.object(S.loudness, "_SILENT", True):
        rig.run_stream(SENTS[:3])
        rig.join()
    check([t for t, _ in rig.played] == SENTS[:3], "silent copy plays the same clips")
    check(rig.sp.stream_completed(), "and completes")
    for k, (_t, p) in enumerate(rig.synth, start=1):
        check(k <= p + 1, "still one ahead")


def test_hold_seam_is_a_noop_today():
    t0 = time.monotonic()
    S.JarvisSpeaker.__new__(S.JarvisSpeaker)._hold_for_decision(threading.Event())
    check(time.monotonic() - t0 < 0.05, "no wait until step 3")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"CANLI SOZ BIR CUMLE ILERI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"CANLI SOZ BIR CUMLE ILERI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
