"""Offline Turkish decoder comparison. No audio hardware or network."""
import os
import tempfile
import time
from pathlib import Path

PHRASES = [
    "Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.",
    "Dur.", "Bir saniye.", "Bekle, daha bitirmedim.", "Tamam, devam et.", "Hayır, onu demedim.",
    "Lusi, masaüstünde bir klasör oluştur... hatta vazgeçtim, belgelerimde oluştur.",
    "Paint'i aç... yok, hesap makinesini aç.",
    "Hayır, mavi kalem yerine sadece kırmızı kalem yaz.",
    "Ali, sen pencereyi açar mısın? Ben birazdan geliyorum.",
]


def main():
    import numpy as np
    from tools.voice_harness import blockers
    from tools.voice_thin_bench import synth
    if blockers():
        raise RuntimeError("busy")
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel
    from voice.fake_mic import load_wav
    from voice.listener import WHISPER_PROMPT
    with tempfile.TemporaryDirectory() as folder:
        clips = [load_wav(synth(Path(folder), s)) for s in PHRASES]
    for size, threads, precision, beam, prompt, pad in [
        ("small", 4, "int8", 5, WHISPER_PROMPT, .98),
        ("small", 6, "int8", 1, WHISPER_PROMPT, .24),
        ("small", 6, "int8", 5, None, .24),
        ("small", 6, "int8", 5, WHISPER_PROMPT, .24),
        ("small", 6, "float32", 5, WHISPER_PROMPT, .24),
        ("base", 6, "int8", 5, WHISPER_PROMPT, .24),
    ]:
        if blockers():
            raise RuntimeError("busy")
        start = time.perf_counter()
        model = WhisperModel(size, device="cpu", compute_type=precision, cpu_threads=threads,
                             local_files_only=True)
        print(size, threads, precision, beam, bool(prompt), pad, "load", round(time.perf_counter()-start, 3))
        for clip in clips:
            active = np.flatnonzero(abs(clip) > .01)
            audio = np.pad(clip[active[0]:active[-1]+1], (6400, int(16000*pad)))
            start = time.perf_counter()
            segs, _ = model.transcribe(audio, language="tr", beam_size=beam,
                                       condition_on_previous_text=False, initial_prompt=prompt)
            result = "".join(s.text for s in segs)
            print(round(time.perf_counter()-start, 3), result, flush=True)
        del model


if __name__ == "__main__":
    main()
