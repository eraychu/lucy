"""Groq video STT: HTTP 429 soğuması (Retry-After, sınırlar) ve yerel fallback."""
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="video_audio_groq_"))

from tools import video_audio as va  # noqa: E402

PASS = 0
AUDIO = np.ones(va.TARGET_RATE * 2, dtype=np.float32) * 0.1


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Log:
    def __init__(self):
        self.lines = []

    def _add(self, level):
        return lambda msg, *a, **k: self.lines.append((level, str(msg)))

    def __getattr__(self, name):
        if name in ("warning", "info", "debug", "error"):
            return self._add(name)
        raise AttributeError(name)


class _Http:
    def __init__(self, status=429, headers=None, payload=None, text=""):
        self.status, self.headers, self.payload, self.text = status, headers, payload, text
        self.calls = []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return SimpleNamespace(status_code=self.status, headers=self.headers, text=self.text,
                               json=lambda: self.payload)


class _Local:
    def __init__(self, text="yerel metin"):
        self.text = text
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append((audio, kw))
        return [SimpleNamespace(text=self.text, no_speech_prob=0.0)], None


def _run(http=None, local=None, key="test-key", groq_env="1"):
    local = local or _Local()
    log = _Log()
    env_patch = patch.dict(os.environ, {} if groq_env is None else {"JARVIS_VIDEO_STT_GROQ": groq_env})
    ctx = (
        env_patch,
        patch.object(va, "GROQ_API_KEY", key),
        patch.object(va, "_HTTP", http or _Http()),
        patch.object(va, "_local_model", local),
        patch.object(va, "speech_only", lambda a: a),
        patch.object(va, "wav_bytes", lambda a: b"RIFF-test"),
        patch.object(va, "log", log),
    )
    for p in ctx:
        p.start()
    if groq_env is None:
        os.environ.pop("JARVIS_VIDEO_STT_GROQ", None)
    try:
        return va.transcribe(AUDIO), local, log
    finally:
        for p in reversed(ctx):
            p.stop()


def test_429_retry_after_sayisal_clamp_ve_yerel_fallback():
    original = va._groq_cooldown_until
    try:
        for raw, expected in (("120", 120), ("5", 60), ("9999", 600)):
            va._groq_cooldown_until = 0.0
            http = _Http(429, {"retry-after": raw})
            before = time.monotonic()
            out, local, log = _run(http)
            after = time.monotonic()
            check(out == "yerel metin" and len(local.calls) == 1, f"429 ({raw}) sonrası yerel STT devreye girer")
            check(len(http.calls) == 1, "429 alan Groq bir kez çağrılır")
            check(before + expected - 0.5 <= va._groq_cooldown_until <= after + expected + 0.5,
                  f"Retry-After={raw}: {expected} sn soğuma ({va._groq_cooldown_until - before:.1f})")
            check(any(f"{expected} sn soğuma" in msg for level, msg in log.lines if level == "warning"),
                  f"log {expected} sn soğuma süresini içerir: {log.lines}")
    finally:
        va._groq_cooldown_until = original


def test_429_gecersiz_eksik_ve_nan_retry_after_300_saniye():
    original = va._groq_cooldown_until
    try:
        cases = (("{}", "eksik"), ({"retry-after": "abc"}, "geçersiz"), ({"retry-after": None}, "None"),
                 ({"retry-after": "nan"}, "nan"), (None, "başlık yok"))
        for headers, name in cases:
            va._groq_cooldown_until = 0.0
            http = _Http(429, headers)
            before = time.monotonic()
            out, local, log = _run(http)
            after = time.monotonic()
            check(out == "yerel metin" and len(local.calls) == 1, f"{name}: yerel fallback çalışır")
            check(before + 300 - 0.5 <= va._groq_cooldown_until <= after + 300 + 0.5,
                  f"{name}: 300 sn soğuma ({va._groq_cooldown_until - before:.1f})")
            check(any("300 sn soğuma" in msg for level, msg in log.lines if level == "warning"),
                  f"{name}: log 300 sn soğumayı içerir: {log.lines}")
    finally:
        va._groq_cooldown_until = original


def test_soguma_sirasinda_groqa_gidilmez_sure_dolunca_yeniden_denenir():
    original = va._groq_cooldown_until
    try:
        va._groq_cooldown_until = time.monotonic() + 100
        http = _Http(200, {}, {"text": "groq metin"})
        out, local, _log = _run(http)
        check(out == "yerel metin" and len(local.calls) == 1, "soğumada yerel model kullanılır")
        check(len(http.calls) == 0, "soğumada Groq HTTP çağrısı yapılmaz")

        va._groq_cooldown_until = time.monotonic() - 1
        out2, local2, _log2 = _run(http)
        check(out2 == "groq metin" and len(http.calls) == 1, "soğuma bitince Groq yeniden denenir")
        check(len(local2.calls) == 0, "Groq cevap verince yerel model çağrılmaz")
    finally:
        va._groq_cooldown_until = original


def test_groq_varsayilan_kapali_ve_ortam_anahtari_gerekir():
    original = va._groq_cooldown_until
    try:
        for env_value in (None, "", "0", "false", "off"):
            va._groq_cooldown_until = 0.0
            http = _Http(200, {}, {"text": "groq metin"})
            out, local, _log = _run(http, groq_env=env_value)
            check(len(http.calls) == 0 and len(local.calls) == 1 and out == "yerel metin",
                  f"Groq varsayılan kapalı ({env_value!r}): yerel STT kullanılır")
        va._groq_cooldown_until = 0.0
        http = _Http(200, {}, {"text": "groq metin"})
        out, local, _log = _run(http, key="", groq_env="1")
        check(out == "yerel metin" and len(http.calls) == 0 and len(local.calls) == 1,
              "JARVIS_VIDEO_STT_GROQ açık olsa da API anahtarı yoksa yerel STT kullanılır")
        for env_value in ("1", "true", "YES", " on "):
            va._groq_cooldown_until = 0.0
            http = _Http(200, {}, {"text": "groq metin"})
            out, local, _log = _run(http, groq_env=env_value)
            check(out == "groq metin" and len(http.calls) == 1 and len(local.calls) == 0,
                  f"JARVIS_VIDEO_STT_GROQ={env_value!r} Groq'u açar")
    finally:
        va._groq_cooldown_until = original


def main():
    failed = []
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as exc:  # noqa: BLE001
                failed.append(name)
                print("FAIL", name, repr(exc))
    if failed:
        print(f"VİDEO SES GROQ TESTİ BAŞARISIZ: {', '.join(failed)} ({PASS} kontrol geçti)")
        sys.exit(1)
    print(f"VİDEO SES GROQ TESTİ GEÇTİ ({PASS} kontrol)")


if __name__ == "__main__":
    main()
