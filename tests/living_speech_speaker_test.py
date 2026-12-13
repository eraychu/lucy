"""Living speech, step 3 (voice/speaker.py): the world watcher, the hold at a clip boundary, applying her decision.

Pins: a still screen / nothing unsaid asks nobody and holds nobody; a sensed change starts ONE decision while the current clip
keeps playing; her verbatim repeat keeps the already-bought clips (no second synth), her new words replace the rest (the old
clips never play, the generation moves on, the brain's tail of the replaced line is ignored), her silence ends the stream after
the current sentence; a decision slower than `hold_max_sec` holds the boundary at most that long, the line goes on and the late
answer is applied to what is still unsaid (or dropped when the line is over); a barge-in ends a hold at once and nothing of a
decision lands after it; living=False and the flag off run today's path with no watcher; the silent copy takes the same path.
Fakes only: a fake pygame mixer (busy for the clip's real length), an instant fake synth, a fake scene sense and a fake
decider injected as module attributes. No sound, no screen, no model call."""
import contextlib
import os
import struct
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="living_speech_speaker_logs_"))

import jarvis_bridge  # noqa: E402
from core import live_voice, living_speech  # noqa: E402
from core.mind import voice_gate  # noqa: E402
from perception import scene_since  # noqa: E402
from voice import speaker as S  # noqa: E402

PASS = 0
CLIP = 0.6   # seconds per fake clip


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wav(sec):
    n = int(44100 * sec) * 2
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1, 44100, 88200, 2, 16, b"data", n) + b"\0" * n


class _Chan:
    def __init__(self):
        self.until = 0.0

    def get_busy(self):
        return time.monotonic() < self.until

    def play(self, sound):
        self.until = time.monotonic() + sound.length

    def stop(self):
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
    """A speaker with a fake mixer, an instant fake synth, a play recorder, a fake scene sense and a fake decider."""

    def __init__(self, decide=None, gate=None):
        self.mx = _Mixer()
        self.synth, self.played, self.logs = [], [], []
        self.gate = gate
        self.world = {"changed": False}
        self.calls = {"changed": 0, "decide": 0, "advance": 0}
        self.tags, self.remembered, self.decide_args = [], [], []
        self.events = []
        self.basis_calls = []
        self._decide = decide
        sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
        sp.__dict__.update(dict(_play_lock=threading.Lock(), _current_stop_event=None, _speaking=False, _mixer_ready=True,
                                _channel=self.mx.chan, _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                                _stream_completed=False, _audio_started_for=None, _ducked=False, _now_playing="",
                                _text_queue=None, _audio_queue=None, _synth_thread=None, _play_thread=None,
                                user_speaking_fn=None, _fish_tags=False))
        self.sp = sp
        orig_play = sp._play_wav_bytes

        def fake_synth(text, stop_event):
            self.synth.append(text)
            ev = (self.gate or {}).get(text)
            if ev is not None:
                ev.wait(5)
            return S._tag_clip(_wav(CLIP), text)

        def rec_play(wav, stop_event, text="", sub_text=""):
            self.played.append((text, time.monotonic()))
            return orig_play(wav, stop_event, text=text, sub_text=sub_text)

        sp._synthesize_bytes = fake_synth
        sp._play_wav_bytes = rec_play

    # -- fakes injected as module attributes
    def _basis_at(self, ts, ring=None, nearest=False):
        self.basis_calls.append((ts, bool(nearest)))
        return None if self.world.get("empty") else "B0"

    def _changed(self, basis, now=None, ring=None, miss=None):
        self.calls["changed"] += 1
        if self.world.get("miss") and miss is not None:   # moved past the floor, under the screen's own usual movement
            miss.append((16, 28, 22))
        if not self.world["changed"] or basis != "B0":   # once she has seen the change ("B1") the same change is no news
            return None
        return SimpleNamespace(ham=22, threshold=12, frac=0.4, title_changed=False, visual=True)

    def _advance(self, basis, change):
        self.calls["advance"] += 1
        return "B1"

    def _decider(self, spoken, current, unsaid, change, pace=None, unsaid_sec=None, scene=None, timeout=None):
        self.calls["decide"] += 1
        self.decide_args.append((list(spoken), current, list(unsaid), unsaid_sec))
        return self._decide(spoken, current, unsaid) if self._decide else None

    def decision(self, text):
        return living_speech.Decision(text=text, usd=0.0003, sec=0.1, model="fake-haiku", raw=text)

    def stream(self, sentences, end=True, **kw):
        sp = self.sp
        assert sp.start_stream(**kw) is not False
        ev = sp._current_stop_event
        self.events.append(ev)
        for s in sentences:
            sp.push_stream(s)
        if end:
            sp.end_stream()
        return ev

    def wait_for(self, pred, timeout=5.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if pred():
                return True
            time.sleep(0.005)
        return False

    def join(self, timeout=15.0):
        for t in (self.sp._synth_thread, self.sp._play_thread):
            if t is not None:
                t.join(timeout)

    def texts(self):
        return [t for t, _ in self.played]


@contextlib.contextmanager
def _env(**kv):
    kv = {"JARVIS_CANLI_SOZ_POLL_SEC": 0.05, "JARVIS_CANLI_SOZ_AHEAD_SEC": 0.4, **kv}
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
def _patched(rig, silent=False):
    fake_server = type("Srv", (), {"audio_goes_to_phone": staticmethod(lambda: False)})
    logs = rig.logs

    def rec_log(msg, level="info"):
        logs.append(msg)

    with patch.object(S.pygame, "mixer", rig.mx), \
         patch.dict(sys.modules, {"server": fake_server}), \
         patch.object(jarvis_bridge, "set_state", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "send_amplitude", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "send_audio_stop", lambda *a, **k: None), \
         patch.object(jarvis_bridge, "compute_rms_envelope", lambda *a, **k: []), \
         patch.object(jarvis_bridge, "compute_mouth_tone", lambda *a, **k: []), \
         patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
         patch.object(S.JarvisSpeaker, "_canli_log", staticmethod(rec_log)), \
         patch.object(scene_since, "basis_at", rig._basis_at), \
         patch.object(scene_since, "changed", rig._changed), \
         patch.object(scene_since, "advance", rig._advance), \
         patch.object(scene_since, "pace", lambda *a, **k: SimpleNamespace(window_sec=30.0, n=0, last_sec_ago=None)), \
         patch.object(living_speech, "decide", rig._decider), \
         patch.object(live_voice, "_note_tags", lambda raw, *a, **k: rig.tags.append(raw)), \
         patch.object(voice_gate, "remember", lambda text, source="chat": rig.remembered.append((text, source))), \
         patch.object(S.loudness, "_SILENT", bool(silent)):
        try:
            yield
        finally:
            rig.sp.stop()   # no watcher of this rig outlives its patches
            for ev in rig.events:
                t = getattr(ev, "watch_thread", None)
                if t is not None:
                    t.join(2.0)


SENTS = ["Birinci cümle burada.", "İkinci cümle burada.", "Üçüncü cümle burada.", "Dördüncü cümle burada.",
         "Beşinci cümle burada.", "Altıncı cümle burada."]
NEW = "Ekran tamamen değişti burada."


def _flip_when_first_clip_plays(rig, ev):
    """Change the world once the first clip is being said and the second is bought (a decision has unsaid text to revise)."""
    check(rig.wait_for(lambda: len(rig.played) >= 1 and ev.audio_q.qsize() >= 1), "first clip playing, second bought")
    rig.world["changed"] = True


def _logged(rig, needle):
    return [m for m in rig.logs if needle in m]


# ---------------------------------------------------------------------------------------------------------------- tests
def test_still_screen_no_call():
    rig = _Rig(decide=lambda *a: None)
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:3])
        rig.join()
        completed = rig.sp.stream_completed()
    check(rig.texts() == SENTS[:3], f"plays exactly today's speech: {rig.texts()}")
    check(rig.calls["decide"] == 0 and not _logged(rig, "degisim"), "no change -> no decision, no log")
    check(not _logged(rig, "bekleme") and ev.held_id is None and ev.gen == 0, "no hold, generation untouched")
    check(rig.calls["changed"] >= 1, "the watcher did look")
    check(completed, "completed naturally")


def test_no_unsaid_no_call():
    rig = _Rig(decide=lambda *a: None)
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:1])
        check(rig.wait_for(lambda: len(rig.played) >= 1), "the only sentence plays")
        rig.world["changed"] = True
        rig.join()
    check(rig.calls["decide"] == 0, "the sentence being said is never revised: nothing unsaid, no call")
    check(ev.deciding is False and ev.gen == 0, "nothing in flight")


def test_same_words_change_nothing():
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(" ".join(unsaid)))
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:4])
        _flip_when_first_clip_plays(rig, ev)
        rig.join()
    check(rig.texts() == SENTS[:4], f"her verbatim repeat: the same speech: {rig.texts()}")
    check(rig.calls["decide"] == 1, f"one decision, not one per poll: {rig.calls['decide']}")
    check(ev.gen == 0 and ev.superseded is False, "nothing replaced")
    check(rig.synth.count(SENTS[1]) == 1 and all(rig.synth.count(s) == 1 for s in SENTS[:4]), "no clip bought twice")
    check(_logged(rig, "sonuc=ayni"), "logged as ayni")
    check(rig.tags == [" ".join(SENTS[1:4])], "her tags are noted for a voiced line")
    check(rig.calls["advance"] == 1, "the basis moved to the frame she saw")


def test_keep_reuses_clip_and_new_text_replaces_the_rest():
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(unsaid[0] + " " + NEW))
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:5])
        _flip_when_first_clip_plays(rig, ev)
        rig.join()
        completed = rig.sp.stream_completed()
    check(rig.texts() == [SENTS[0], SENTS[1], NEW], f"kept clip then her new words: {rig.texts()}")
    check(rig.synth.count(SENTS[1]) == 1, "the kept sentence was NOT bought again (its clip was reused)")
    check(not any(s in rig.synth for s in SENTS[2:]) or all(s not in rig.texts() for s in SENTS[2:]),
          "the replaced rest never plays")
    check(ev.gen == 1 and ev.superseded is True, f"generation bumped, stream superseded (gen={ev.gen})")
    check(_logged(rig, "sonuc=degisti"), "logged as degisti")
    check(rig.remembered == [(SENTS[1] + " " + NEW, "canli_soz")], f"her new line is remembered: {rig.remembered}")
    check(completed, "the stream completed after her words")
    check(rig.decide_args[0][1] == SENTS[0] and rig.decide_args[0][2][:1] == [SENTS[1]], "she was told what is playing / unsaid")
    check(rig.decide_args[0][3] is not None and rig.decide_args[0][3] > 0, "and how long the unsaid takes")


def test_replace_never_plays_old_clip_in_flight():
    gate = {SENTS[2]: threading.Event()}
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(NEW), gate=gate)
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:5])
        check(rig.wait_for(lambda: SENTS[2] in rig.synth), "the third sentence is in flight in the synth worker")
        rig.world["changed"] = True
        check(rig.wait_for(lambda: ev.gen == 1), "her decision landed")
        gate[SENTS[2]].set()   # the old clip finishes synthesizing AFTER the replacement
        rig.join()
    check(rig.texts() == [SENTS[0], SENTS[1], NEW] or rig.texts() == [SENTS[0], NEW], f"old words never play: {rig.texts()}")
    check(SENTS[2] not in rig.texts() and SENTS[3] not in rig.texts(), "neither the in-flight clip nor the rest")
    check(_logged(rig, "atildi_eski_klip"), "the discarded clip is logged")


def test_silence_ends_after_current_sentence_and_tail_is_ignored():
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(""))
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:3], end=False)   # the brain is still writing
        _flip_when_first_clip_plays(rig, ev)
        check(rig.wait_for(lambda: ev.superseded), "her silence landed")
        rig.sp.push_stream(SENTS[3])            # the tail of the replaced line
        rig.sp.end_stream()
        rig.join()
        completed, pending = rig.sp.stream_completed(), list(rig.sp._pending_texts)
    check(rig.texts() == [SENTS[0]], f"the current sentence ends, then quiet: {rig.texts()}")
    check(SENTS[3] not in rig.synth, "the tail was never bought")
    check(completed, "the stream completed (barge state clean)")
    check(_logged(rig, "sonuc=sustu") and _logged(rig, "sozun_kalani_yok_sayildi"), "logged: silence, tail ignored")
    check(rig.tags == [""], "her (empty) answer's tags are noted too")
    check(pending == [], f"nothing left pending: {pending}")


def test_slow_decision_holds_at_most_hold_max_then_applies_late():
    release = threading.Event()

    def slow(spoken, current, unsaid):
        release.wait(5)
        return rig.decision(NEW)

    rig = _Rig(decide=slow)
    with _env(JARVIS_CANLI_SOZ_HOLD_MAX_SEC=0.3), _patched(rig):
        ev = rig.stream(SENTS[:6])
        _flip_when_first_clip_plays(rig, ev)
        check(rig.wait_for(lambda: len(rig.played) >= 2), "the line goes on after the hold")
        gap = rig.played[1][1] - rig.played[0][1] - CLIP
        check(0.2 <= gap <= 0.3 + 0.2, f"the boundary waited about hold_max (0.3), not longer: {gap:.2f}")
        check(ev.deciding is True, "the decision is still out")
        release.set()
        check(rig.wait_for(lambda: ev.gen == 1), "the late decision is applied at once to what is still unsaid")
        rig.join()
    check(rig.texts() == [SENTS[0], SENTS[1], NEW], f"first two as composed, then her words: {rig.texts()}")
    check(_logged(rig, "bekleme") and "zaman_asimi" in _logged(rig, "bekleme")[0], "the hold timed out (logged)")
    check(_logged(rig, "gec_karar uygulandi"), "late decision logged")
    check(len(_logged(rig, "bekleme")) == 1, "held once for this decision, not at every boundary")


def test_late_decision_after_the_line_is_over_is_dropped():
    release = threading.Event()

    def slow(spoken, current, unsaid):
        release.wait(5)
        return rig.decision(NEW)

    rig = _Rig(decide=slow)
    with _env(JARVIS_CANLI_SOZ_HOLD_MAX_SEC=0.1), _patched(rig):
        ev = rig.stream(SENTS[:2])
        _flip_when_first_clip_plays(rig, ev)
        rig.join()
        check(ev.play_done is True, "the line is over")
        release.set()
        check(rig.wait_for(lambda: not ev.deciding), "the decision landed")
    check(rig.texts() == SENTS[:2], f"nothing is said after the end: {rig.texts()}")
    check(ev.gen == 0 and _logged(rig, "gec_karar atildi"), "dropped as late and logged")
    check(rig.tags == [], "an unvoiced answer's tags are not noted")


def test_barge_in_during_hold_ends_it_at_once():
    release = threading.Event()

    def slow(spoken, current, unsaid):
        release.wait(5)
        return rig.decision(NEW)

    rig = _Rig(decide=slow)
    with _env(JARVIS_CANLI_SOZ_HOLD_MAX_SEC=2.0), _patched(rig):
        ev = rig.stream(SENTS[:4])
        _flip_when_first_clip_plays(rig, ev)
        check(rig.wait_for(lambda: ev.held_id is not None, 3.0), "the boundary is being held")
        t0 = time.monotonic()
        rig.sp.stop()
        play = rig.sp._play_thread
        play.join(2.0)
        took = time.monotonic() - t0
        check(not play.is_alive() and took < 0.15, f"the hold ended at once on barge-in: {took * 1000:.0f} ms")
        release.set()
        time.sleep(0.2)
    check(ev.gen == 0 and not _logged(rig, "karar model"), "no decision lands after the stop")
    li = rig.sp._last_interrupt or {}
    check(SENTS[1] in li.get("remaining", "") and SENTS[0] not in li.get("remaining", ""), f"the unsaid is resumable: {li}")


def test_living_false_and_flag_off_never_sense():
    rig = _Rig(decide=lambda *a: rig.decision(NEW))
    rig.world["changed"] = True
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:3], living=False)
        check(ev.living_on is False and not hasattr(ev, "watch_thread"), "living=False: no watcher thread")
        rig.join()
    check(rig.texts() == SENTS[:3] and rig.calls["changed"] == 0 and rig.calls["decide"] == 0, "today's path, nothing sensed")
    rig2 = _Rig(decide=lambda *a: rig2.decision(NEW))
    rig2.world["changed"] = True
    with _env(JARVIS_CANLI_SOZ_ENABLED=0), _patched(rig2):
        ev2 = rig2.stream(SENTS[:3])
        check(ev2.living_on is False and not hasattr(ev2, "watch_thread"), "flag off: no watcher thread")
        rig2.join()
    check(rig2.texts() == SENTS[:3] and rig2.calls["changed"] == 0 and rig2.calls["decide"] == 0, "flag off: today's speech")
    check(not rig2.logs, f"and no canli_soz log lines: {rig2.logs}")


def test_silent_output_runs_the_same_path():
    results = []
    for silent in (False, True):
        rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(unsaid[0] + " " + NEW))
        with _env(), _patched(rig, silent=silent):
            ev = rig.stream(SENTS[:5])
            _flip_when_first_clip_plays(rig, ev)
            rig.join()
        results.append((rig.texts(), ev.gen, sorted(m.split(" ")[0] for m in rig.logs if "karar" in m)))
    check(results[0] == results[1], f"the silent copy decides and plays the same: {results}")
    check(results[1][0] == [SENTS[0], SENTS[1], NEW], "and it is the expected revised line")


def test_a_still_decision_does_not_repeat_for_the_same_change():
    """After her answer the basis is the frame she saw: the same change senses nothing new (fake: changed() keeps returning
    a Change, so only the in-flight / advance bookkeeping can stop a second call within the line)."""
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(" ".join(unsaid)))
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:4])
        _flip_when_first_clip_plays(rig, ev)
        rig.join()
    check(rig.calls["advance"] == rig.calls["decide"], "every landed decision advanced the basis")


def test_decision_after_the_synth_worker_ended_still_speaks_her_words():
    """The whole line was already bought (the synth worker ended with the stream); her new words need a worker again."""
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision(NEW))
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=1.0), _patched(rig):
        ev = rig.stream(SENTS[:2])
        check(rig.wait_for(lambda: ev.synth_done and len(rig.played) >= 1 and not ev.audio_q.empty()), "everything bought, first playing")
        rig.world["changed"] = True
        rig.join()
        completed = rig.sp.stream_completed()
    check(rig.texts() == [SENTS[0], NEW], f"her words follow the current sentence: {rig.texts()}")
    check(completed and ev.gen == 1, "and the stream ends after them")


def test_silence_after_the_synth_worker_ended_ends_the_stream():
    rig = _Rig(decide=lambda spoken, current, unsaid: rig.decision("[SESSIZ]"))
    with _env(JARVIS_CANLI_SOZ_AHEAD_SEC=1.0), _patched(rig):
        ev = rig.stream(SENTS[:2])
        check(rig.wait_for(lambda: ev.synth_done and len(rig.played) >= 1 and not ev.audio_q.empty()), "everything bought, first playing")
        rig.world["changed"] = True
        rig.join()
        completed = rig.sp.stream_completed()
    check(rig.texts() == [SENTS[0]] and completed, f"quiet after the current sentence: {rig.texts()}")


def test_the_basis_is_the_picture_she_looked_at():
    """A line composed from a picture she looked at (`picture_at`) is judged against the ring frame nearest that picture;
    without it the frame at the composition time (today's rule). Both are asked of the same sense, once per stream start."""
    rig = _Rig(decide=lambda *a: None)
    with _env(), _patched(rig):
        rig.sp.start_stream(composed_at=500.0, picture_at=500.43)
        rig.wait_for(lambda: bool(rig.basis_calls))
        rig.sp.stop()
        rig.sp.start_stream(composed_at=600.0)
        rig.wait_for(lambda: len(rig.basis_calls) >= 2)
    check(rig.basis_calls[0] == (500.43, True), f"the picture she saw, nearest frame: {rig.basis_calls}")
    check(rig.basis_calls[1] == (600.0, False), f"no picture time: the frame at or before the composition time: {rig.basis_calls}")


def test_a_self_started_line_plays_after_its_first_sentence_is_bought():
    """`speak` (what her own lines go through) splits a living line at every sentence: with a synth that takes 0.5 s per
    sentence the first clip starts after ~0.5 s, not after the ~1.0 s the whole line would take as one clip."""
    rig = _Rig(decide=lambda *a: None)
    inner = rig.sp._synthesize_bytes

    def slow_synth(text, stop_event):
        time.sleep(0.5)
        return inner(text, stop_event)

    rig.sp._synthesize_bytes = slow_synth
    with _env(), _patched(rig):
        t0 = time.monotonic()
        check(rig.sp.speak(" ".join(SENTS[:2]), block=False, interrupt=False, composed_at=time.time()) is not False, "speaks")
        check(rig.wait_for(lambda: len(rig.played) >= 1), "the first clip plays")
        first = rig.played[0][1] - t0
        rig.join()
    check(rig.texts() == SENTS[:2], f"two clips, one per sentence: {rig.texts()}")
    check(0.45 <= first < 0.85, f"first clip after one synth (0.5 s), not two: {first:.2f} s")


def test_empty_ring_logs_bazsiz_once():
    """No frame to compare with (Omni off / paused): the line goes on unwatched, and the log says so once per stream."""
    rig = _Rig(decide=lambda *a: rig.decision(NEW))
    rig.world.update(empty=True, changed=True)
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:3])
        rig.join()
        ev.watch_thread.join(2.0)
    check(rig.texts() == SENTS[:3] and rig.calls["decide"] == 0 and rig.calls["changed"] == 0, "no basis: nothing sensed")
    check(len(_logged(rig, "bazsiz")) == 1, f"one bazsiz line per stream: {rig.logs}")


def test_suppressed_change_logs_bastirildi_once():
    """The picture moved past the floor but no more than the screen usually moves: no decision, one log line with the numbers."""
    rig = _Rig(decide=lambda *a: rig.decision(NEW))
    rig.world["miss"] = True
    with _env(), _patched(rig):
        ev = rig.stream(SENTS[:3])
        rig.join()
        ev.watch_thread.join(2.0)
    check(rig.texts() == SENTS[:3] and rig.calls["decide"] == 0, "suppressed: no decision, the same speech")
    check(rig.calls["changed"] >= 2, f"the watcher kept looking: {rig.calls['changed']}")
    lines = _logged(rig, "bastirildi")
    check(lines == ["bastirildi ham=16 esik=28 olagan=22 (ekranin kendi olagan hareketi)"], f"one line per stream: {rig.logs}")
    check(not _logged(rig, "bazsiz") and not _logged(rig, "degisim"), "no other watcher line")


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
        print(f"CANLI SOZ KONUSMACI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"CANLI SOZ KONUSMACI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
