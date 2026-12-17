"""Replay identical Turkish WAV arrays through both local listener configurations in real time."""
import json
import logging
import math
import os
import statistics
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from tools.voice_decode_bench import PHRASES
from tools.voice_harness import blockers
from tools.voice_thin_bench import synth


def main():
    if blockers():
        raise RuntimeError("busy")
    with ExitStack() as stack:
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        stack.callback(logging.shutdown)
        root = Path(folder)
        os.environ.update(JARVIS_FAKE_MIC="1", JARVIS_DEV_API="1", HF_HUB_OFFLINE="1",
                          JARVIS_DATA_ROOT=folder, JARVIS_LOG_DIR=str(root / "logs"),
                          JARVIS_DB_PATH=str(root / "jarvis.db"))
        from voice import fake_mic
        if not fake_mic.install():
            raise RuntimeError("fake mic required")
        from voice import listener
        if listener.sd.InputStream is not fake_mic.FakeInputStream:
            raise RuntimeError("unexpected input")
        listener.GROQ_API_KEY = ""
        listener.default_context_hint = lambda: ""
        clips = [fake_mic.load_wav(synth(root, phrase)) for phrase in PHRASES]
        indices = [0, *range(len(clips)), 0, 0]
        if "--stress" in sys.argv:
            import numpy as np
            rng = np.random.default_rng(18)
            noisy = clips[3] + rng.normal(0, 0.002, clips[3].shape).astype(np.float32)
            distant = clips[5] * 0.15
            long = fake_mic.load_wav(synth(root, (
                "Lusi, sana biraz uzun bir şey anlatacağım. Sabah belgelerimi düzenledim. "
                "Sonra çalışma masamı topladım. Mavi kalemi arıyordum ama bulamadım. "
                "Şimdi fikrimi değiştirdim. Dosyanın içine sadece kırmızı kalem yaz."
            )))
            clips = [noisy, distant, long]
            indices = [0, 1, 2]
        for mode in ("0", "1"):
            os.environ["JARVIS_LOCAL_OVERLAP"] = mode
            start = time.monotonic()
            mic = listener.JarvisListener()
            print(mode, "load", round(time.monotonic() - start, 3), flush=True)
            rows = []
            try:
                mic.calibrate()
                for index in indices:
                    if reasons := blockers():
                        raise RuntimeError(str(reasons))
                    fake_mic.FEED.push(clips[index], str(index), lead_sec=0.35)
                    text = mic.listen_once(timeout=4, silence_duration=0.95)
                    end = fake_mic.FEED.snapshot()["history"][-1]["speech_end_mono"]
                    if end is None:
                        raise RuntimeError(f"clip {index} did not finish before endpoint")
                    ms = round((time.monotonic() - end) * 1000)
                    print(json.dumps([mode, index, ms, text], ensure_ascii=False), flush=True)
                    rows.append(ms)
                warm = rows[1:]
                p95 = sorted(warm)[math.ceil(.95 * len(warm)) - 1]
                print(mode, "warm median", statistics.median(warm), "p95 nearest rank", p95)
            finally:
                mic.stop()
                del mic


if __name__ == "__main__":
    main()
