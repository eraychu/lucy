"""Telefon akışı: ses yönlendirme, PC'ye geri düşme, stop (barge-in), /api/voice, örnekleme. Ağ/LLM gerekmez."""
import io
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import os
import tempfile

# 6l: typed commands / voice are Eray's words only from a session that proves the API token; the test carries a throw-away one.
TOKEN = "tok-phone-test-AbCdEf0123456789_-xyZ"
os.environ["JARVIS_API_TOKEN"] = TOKEN
os.environ["JARVIS_API_TOKEN_FILE"] = os.path.join(tempfile.mkdtemp(prefix="phone_test_tok_"), "api_token.txt")

import numpy as np

import jarvis_bridge
import server


def check(name, cond):
    print(("[PASS] " if cond else "[FAIL] ") + name)
    if not cond:
        raise AssertionError(name)


def connect_burst(ws):
    """What a page gets right after /ws connects: state, ..., lucy_state snapshot (Faz 1 contract), then the current
    `outfit` (wardrobe slice: a page that loaded an older outfit reloads itself). The helper reads all four."""
    msgs = [ws.receive_json() for _ in range(4)]
    check("bağlanma mesajları outfit ile biter", msgs[-1].get("type") == "outfit")


def make_wav(sec=0.5, rate=44100):
    t = np.linspace(0, sec, int(rate * sec), endpoint=False)
    pcm = (np.sin(2 * np.pi * 440 * t) * 12000).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return out.getvalue()


def test_resample():
    small = jarvis_bridge.resample_wav(make_wav(0.5, 44100), 24000)
    with wave.open(io.BytesIO(small), "rb") as w:
        check("örnekleme 24 kHz", w.getframerate() == 24000)
        check("süre korunur (~0,5 sn)", abs(w.getnframes() / 24000 - 0.5) < 0.02)
    check("küçülür", len(small) < len(make_wav(0.5, 44100)))


def test_routing():
    from fastapi.testclient import TestClient
    server.clients.clear()
    server.audio_clients.clear()
    server.set_source("desktop")
    check("telefon yok -> PC", not server.audio_goes_to_phone())
    c = TestClient(server.app)
    with c.websocket_connect("/ws?token=" + TOKEN) as ws:
        connect_burst(ws)
        server.set_source("phone")
        check("telefon bağlı ama ses kapalı -> PC'ye düşer", not server.audio_goes_to_phone())
        ws.send_json({"type": "audio", "on": True})
        ws.send_json({"type": "ping"})
        check("ping/pong", ws.receive_json().get("type") == "pong")
        check("telefondan geldi + ses açık -> telefon", server.audio_goes_to_phone())
        server.set_source("desktop")
        check("PC'den konuşuldu -> PC", not server.audio_goes_to_phone())
        server.set_source("phone")
        ws.send_json({"type": "audio", "on": False})
        ws.send_json({"type": "ping"})
        ws.receive_json()
        check("ses kapatılınca -> PC", not server.audio_goes_to_phone())
        ws.send_json({"type": "audio", "on": True})
        ws.send_json({"type": "ping"})
        ws.receive_json()
    check("telefon kopunca -> PC", not server.audio_goes_to_phone())
    check("audio_clients temizlendi", len(server.audio_clients) == 0)


def test_stop():
    from fastapi.testclient import TestClient
    hits = []
    server.on_stop = lambda: hits.append(1)
    c = TestClient(server.app)
    with c.websocket_connect("/ws?token=" + TOKEN) as ws:
        connect_burst(ws)
        ws.send_json({"type": "stop"})
        ws.send_json({"type": "ping"})
        ws.receive_json()
    check("telefondan stop konuşmayı keser", hits == [1])
    server.on_stop = None


def test_voice_endpoint():
    from fastapi.testclient import TestClient
    from voice import phone_stt
    c = TestClient(server.app)
    while not server.remote_queue.empty():
        server.remote_queue.get_nowait()
    orig = phone_stt.transcribe
    try:
        phone_stt.transcribe = lambda data, ct="": "saat kaç"
        r = c.post("/api/voice", content=b"x" * 3000, headers={"Content-Type": "audio/wav", "x-jarvis-token": TOKEN})
        check("/api/voice ok", r.json().get("status") == "ok" and r.json().get("text") == "saat kaç")
        check("ses komutu kuyruğa düştü", server.remote_queue.get_nowait()["text"] == "saat kaç")
        phone_stt.transcribe = lambda data, ct="": ""
        r = c.post("/api/voice", content=b"x" * 3000, headers={"Content-Type": "audio/wav", "x-jarvis-token": TOKEN})
        check("boş çeviri -> empty", r.json().get("status") == "empty")
        check("boş çeviri kuyruğa girmez", server.remote_queue.empty())
    finally:
        phone_stt.transcribe = orig
    check("çok kısa kayıt çevrilmez", phone_stt.transcribe(b"x" * 100, "audio/wav") == "")


def test_audio_broadcast():
    """tts mesajı yalnızca sesi açmış istemciye gider; kapalı olana gitmez."""
    from fastapi.testclient import TestClient
    import asyncio
    c = TestClient(server.app)
    with c.websocket_connect("/ws?token=" + TOKEN) as a, c.websocket_connect("/ws?token=" + TOKEN) as b:
        for w in (a, b):
            connect_burst(w)
        a.send_json({"type": "audio", "on": True})
        a.send_json({"type": "ping"})
        a.receive_json()
        b.send_json({"type": "ping"})
        b.receive_json()
        n = asyncio.run(server.broadcast_audio({"type": "tts", "data": "AAAA"}))
        check("ses yalnızca 1 telefona gitti", n == 1)
        got = a.receive_json()
        check("açık telefon tts aldı", got.get("type") == "tts")
        b.send_json({"type": "ping"})
        check("kapalı telefon tts almadı", b.receive_json().get("type") == "pong")


def main():
    for fn in (test_resample, test_routing, test_stop, test_voice_endpoint, test_audio_broadcast):
        fn()
    print("\nTELEFON TESTLERI GECTI")


if __name__ == "__main__":
    main()
