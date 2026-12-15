"""Eray's microphone switch (2026-11-29): one backend authority (core/mic_switch), persisted; OFF means no microphone audio
is captured, transcribed or acted on (PC voice loop capture, phone /api/voice, phone STT), the PC input device is
released for other apps, the pages are told, and she knows it as a fact. Sleep stays a separate thing.
No real microphone or network: fake input stream, fake frames, patched STT."""
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="jarvis_mic_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_MIC_SWITCH_FILE"] = str(TMP / "mic_switch.json")

import config.settings  # noqa: E402,F401 — loads .env; keys are removed right after

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import jarvis_bridge  # noqa: E402

jarvis_bridge.set_state = lambda *a, **k: None

import server  # noqa: E402
from core import listening, mic_switch  # noqa: E402
from voice import listener as L, phone_stt  # noqa: E402

PASS = 0
FILE = Path(os.environ["JARVIS_MIC_SWITCH_FILE"])


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _FakeStream:
    active = True

    def __init__(self):
        self.closed = False

    def stop(self):
        self.active = False

    def close(self):
        self.closed = True


def _listener():
    li = L.JarvisListener.__new__(L.JarvisListener)
    li.ambient_rms = 0.003
    li.speech_threshold = 0.0065
    li._stop_event = threading.Event()
    li._frame_q = queue.Queue(maxsize=250)
    li._stream = _FakeStream()
    li._stream_lock = threading.Lock()
    li._user_speaking = False
    li.last_confidence = None
    li.last_hearing_hint = None
    return li


def authority():
    mic_switch.reset_for_tests()
    FILE.unlink(missing_ok=True)
    check(mic_switch.is_off() is False and mic_switch.state()["kapali"] is False, "default: listening")
    seen = []
    mic_switch.on_change(seen.append)
    st = mic_switch.set_off(True, "sayfa", now=100.0)
    check(st["kapali"] and mic_switch.is_off() and seen and seen[-1]["kapali"] is True, "switched off and published")
    check(FILE.exists(), "persisted at once")
    mic_switch.set_off(True, "sayfa", now=200.0)
    check(len(seen) == 1 and mic_switch.state()["since"] == 100.0, "no change: not published again, since stays")
    mic_switch.reset_for_tests(restart=True)   # a program restart: the next read loads the file
    check(mic_switch.is_off() and mic_switch.state()["since"] == 100.0, "still off after a restart (until Eray switches it)")
    mic_switch.on_change(lambda st: 1 / 0)
    mic_switch.set_off(False, "sayfa", now=300.0)
    check(mic_switch.is_off() is False, "a failing publisher never undoes the switch")
    mic_switch.reset_for_tests(restart=True)
    check(mic_switch.is_off() is False, "and back on after a restart")
    FILE.write_text("{bozuk", encoding="utf-8")
    mic_switch.reset_for_tests(restart=True)
    check(mic_switch.is_off() is False, "unreadable file: listening (the default), no crash")
    mic_switch.reset_for_tests()


def her_fact():
    mic_switch.reset_for_tests()
    listening.reset_for_tests()
    check(mic_switch.fact_line() == "" and listening.fact_line() == "", "on and no voice loop: nothing to say")
    mic_switch.set_off(True, "sayfa", now=1000.0)
    line = listening.fact_line(now=1000.0 + 5 * 60)
    check("Mikrofon kapalı" in line and "duymuyorsun" in line and "yazarsa okursun" in line and "5 dakikadır" in line,
          f"she knows it as a fact (also without the voice loop): {line}")
    listening.note(True, now=1.0)   # asleep as well: still the mic fact first, never "say her name to wake her"
    both = listening.fact_line(now=1000.0 + 5 * 60)
    check(both.startswith("Mikrofon kapalı") and "adını duyunca" not in both and "uyuyorsun" in both, both)
    listening.note(False, now=2.0)
    check("Uyanıksın ve" not in listening.fact_line(now=1400.0), "the sleep fact does not claim she listens")
    mic_switch.set_off(False, "sayfa", now=1500.0)
    check("Uyanıksın ve Eray'ın sesini dinliyorsun" in listening.fact_line(now=1500.0), "switched on: the normal fact")
    src = (ROOT / "core" / "self_knowledge.py").read_text(encoding="utf-8")
    check("listening.fact_line" in src, "her snapshot already carries the listening fact (no change to it needed)")
    mic_switch.reset_for_tests()
    listening.reset_for_tests()


def pc_capture():
    mic_switch.reset_for_tests()
    li = _listener()
    stream = li._stream
    opened = []

    class _Boom:
        def __init__(self, *a, **k):
            opened.append(1)
            raise AssertionError("the input device must not be opened while the switch is off")

    called = []
    li._capture_segment = lambda **k: called.append("capture")
    li._transcribe_audio = lambda a: called.append("stt") or "merhaba"
    for _ in range(40):
        li._frame_q.put_nowait(np.full(L.FRAME_SAMPLES, 0.5, dtype=np.float32))
    mic_switch.set_off(True, "sayfa")
    with patch.object(L.sd, "InputStream", _Boom):
        t0 = time.monotonic()
        r = li.listen_once(timeout=0.3)
        check(r is None and not called and time.monotonic() - t0 < 2.0, "off: nothing captured, nothing transcribed")
        check(stream.closed and li._stream is None, "the input device was released for other apps")
        check(li._frame_q.empty(), "frames recorded before the switch are thrown away")
        li._ensure_stream()
        check(not opened and li._stream is None, "the device is never reopened while off")
        ev = threading.Event()
        ev.set()
        t0 = time.monotonic()
        check(li.listen_once(timeout=None, wake_event=ev) is None and time.monotonic() - t0 < 0.5,
              "a typed line (wake event) still ends the wait at once")
        t0 = time.monotonic()
        check(li.listen_once(timeout=None) is None and time.monotonic() - t0 < 2.0, "no timeout: still returns (the caller polls again)")
        stop_ev = threading.Event()
        timer = threading.Timer(0.2, mic_switch.set_off, args=(False, "sayfa"))
        timer.start()
        t0 = time.monotonic()
        check(li.listen_once(timeout=5.0, abort_event=stop_ev) is None and time.monotonic() - t0 < 2.0,
              "switching on ends the wait")
        timer.join()
    check(mic_switch.is_off() is False, "(switched back on)")

    # Switched off while she was mid-capture: what he said is dropped and never sent to STT.
    li2 = _listener()
    called2 = []

    def seg_then_off(**k):
        mic_switch.set_off(True, "sayfa")
        return np.full(L.SAMPLE_RATE, 0.3, dtype=np.float32)

    li2._capture_segment = seg_then_off
    li2._transcribe_audio = lambda a: called2.append("stt") or "gizli söz"
    check(li2.listen_once(timeout=1.0) is None and not called2, "switched off mid-sentence: dropped, not transcribed")
    check(li2._stream is None, "and the device is released")
    mic_switch.set_off(False, "sayfa")

    # The real capture loop: off at the top of every pass (frames in the queue are never read as speech).
    li3 = _listener()
    for _ in range(30):
        li3._frame_q.put_nowait(np.full(L.FRAME_SAMPLES, 0.5, dtype=np.float32))
    mic_switch.set_off(True, "sayfa")
    check(li3._capture_segment(timeout=1.0) is None, "capture loop returns nothing while off (no barge-in trigger either)")
    check(li3._frame_q.empty() and li3.barge_at is None, "queue dropped; no barge moment recorded")
    mic_switch.set_off(False, "sayfa")
    li4 = _listener()
    li4._http = None
    called4 = []
    li4._capture_segment = lambda **k: np.full(L.SAMPLE_RATE, 0.3, dtype=np.float32)
    li4._transcribe_audio = lambda a: called4.append("stt") or "merhaba lucy"
    with patch.object(L, "_is_hallucination", lambda t: False), patch.object(L, "_log_stt", lambda *a, **k: None), \
            patch.object(L, "_observe_laughter", lambda *a, **k: None), \
            patch.object(L, "_looks_incomplete", lambda t: False), patch.object(li4, "_has_queued_voice", lambda: False):
        check(li4.listen_once(timeout=1.0) == "merhaba lucy" and called4, "on: normal listening is untouched")

        # Switched off while the sentence was being transcribed (live 2026-12-08 22:16: said two seconds before the
        # switch, reached her 32 ms after it): the transcript goes nowhere.
        li5 = _listener()
        li5._http = None
        li5._capture_segment = lambda **k: np.full(L.SAMPLE_RATE, 0.3, dtype=np.float32)
        li5._has_queued_voice = lambda: False

        def stt_then_off(a):
            mic_switch.set_off(True, "sayfa")
            return "soruya soruyla karşılık veriyor"

        li5._transcribe_audio = stt_then_off
        check(li5.listen_once(timeout=1.0) is None, "switched off during transcription: the words are not handed on")
        check(li5._stream is None, "and the device is released")
    mic_switch.reset_for_tests()


def driven_run_starts_deaf():
    """The test driver's private data root starts with the switch off (2026-12-08: a rehearsal copy heard Eray's call)."""
    import importlib.util
    import json

    spec = importlib.util.spec_from_file_location("_lucy_drive_mic", ROOT / "tools" / "lucy_drive.py")
    drv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drv)
    with tempfile.TemporaryDirectory() as root:
        drv._start_deaf(root)
        d = json.loads((Path(root) / "data" / "mic_switch.json").read_text(encoding="utf-8"))
        check(d["kapali"] is True and d["since"] > 0, f"the driven run's own switch file says off: {d}")
    src = (ROOT / "tools" / "lucy_drive.py").read_text(encoding="utf-8")
    check("if not mic:" in src and '"--mic" in sys.argv' in src, "the microphone is kept only when asked for (--mic)")


def phone_path(c):
    mic_switch.reset_for_tests()
    sent = []
    with patch.object(server, "_accept_command", lambda text, src, **k: sent.append(text)), \
            patch.object(phone_stt, "transcribe", lambda data, ct="": "saat kaç"):
        r = c.post("/api/voice", content=b"x" * 4000, headers={"content-type": "audio/wav"}).json()
        check(r["status"] == "ok" and sent == ["saat kaç"], "on: the phone's speech goes through")
        sent.clear()
        mic_switch.set_off(True, "telefon")
        r = c.post("/api/voice", content=b"x" * 4000, headers={"content-type": "audio/wav"}).json()
        check(r == {"status": "mic_off", "text": ""} and not sent, "off: /api/voice refuses, nothing is acted on")
    posts = []
    with patch.object(phone_stt, "GROQ_API_KEY", "k"), patch.object(phone_stt._HTTP, "post", lambda *a, **k: posts.append(1)):
        check(phone_stt.transcribe(b"x" * 4000, "audio/wav") == "" and not posts, "off: the STT service is never called")
    mic_switch.reset_for_tests()


def api_and_pages(c):
    mic_switch.reset_for_tests()
    FILE.unlink(missing_ok=True)
    got = c.get("/api/lucy/mic").json()
    check(got["kapali"] is False, "GET: listening")
    pushed = []
    mic_switch.on_change(lambda st: server._posture_broadcast({"type": "mic", **st}))
    with patch.object(server, "_posture_broadcast", lambda m: pushed.append(m)):
        r = c.post("/api/lucy/mic", json={"kapali": True}).json()
    check(r["ok"] and r["kapali"] is True and pushed and pushed[-1]["type"] == "mic" and pushed[-1]["kapali"] is True,
          "POST off: state returned and published to the pages")
    check(c.get("/api/lucy/mic").json()["kapali"] is True and FILE.exists(), "GET shows the one state; persisted")
    check(c.post("/api/lucy/mic", json={"kapali": "evet"}).status_code == 400, "bool only")
    check(c.post("/api/lucy/mic", json={}).status_code == 400, "kapali required")
    with c.websocket_connect("/ws") as ws:   # a page opened while the mic is off is told at once
        msgs = [ws.receive_json() for _ in range(4)]
    check(any(m.get("type") == "mic" and m.get("kapali") is True for m in msgs), f"new page gets the state: {msgs}")
    listening.reset_for_tests()
    check(c.get("/api/lucy/listening").json().get("uyuyor") is None, "sleep state is a separate thing (untouched)")
    r = c.post("/api/lucy/mic", json={"kapali": False}).json()
    check(r["ok"] and r["kapali"] is False and c.get("/api/lucy/mic").json()["kapali"] is False, "POST on")
    mic_switch.reset_for_tests()
    # the server registered its own publisher at import (ws push to every page)
    check("_mic_switch.on_change" in (ROOT / "server.py").read_text(encoding="utf-8"), "server wires the publisher")


def pages_source():
    pc = (ROOT / "frontend" / "pc.html").read_text(encoding="utf-8")
    mo = (ROOT / "frontend" / "mobile.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "mobile.js").read_text(encoding="utf-8")
    vo = (ROOT / "frontend" / "js" / "mobile_voice.js").read_text(encoding="utf-8")
    for name, html in (("pc", pc), ("mobile", mo)):
        check('id="micSw"' in html and 'id="micBanner"' in html and 'id="micBannerOn"' in html, f"{name} page: switch + banner")
    check(pc.index('id="pcSleep"') < pc.index('id="micSw"') < pc.index('id="pcMain"'), "/pc: next to the sleep link, in the header")
    check("/api/lucy/mic" in js and "d.type === 'mic'" in js and "voice.kill" in js, "pages read, receive and obey the state")
    check("kill()" in vo and "closeMic()" in vo, "the phone's own capture releases the device")
    check("/static/js/mobile_voice.js?v=" in js, "mobile_voice.js is cache-busted (phones cached old modules before)")
    check("micSw.kapali" in js, "no capture can start while off")


def locked_loop_wiring():
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("_mic_switch.is_off()" in src, "idle-sleep does not count a deaf stretch as quiet")


def main():
    c = TestClient(server.app, headers={"X-Jarvis-Token": os.environ.setdefault("JARVIS_API_TOKEN", "test-token-6l-not-a-secret")})
    authority()
    her_fact()
    pc_capture()
    phone_path(c)
    api_and_pages(c)
    pages_source()
    locked_loop_wiring()
    driven_run_starts_deaf()
    print(f"MIKROFON ANAHTARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
