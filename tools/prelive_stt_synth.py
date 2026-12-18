"""Optional portable helper: synthesize the pre-live Turkish STT clips offline.

Requires an already-local Piper voice (.onnx + .onnx.json), espeakng_loader,
onnxruntime, numpy and PyAV. Never downloads models or accesses the network.

Example:
  python tools/prelive_stt_synth.py --voice-dir .prelive_stt_cache --out-dir .prelive_stt_cache
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import unicodedata
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"

import numpy as np

TEXTS = [
    "mavi kalem yaz.",
    "Lusi, masaüstünde bir metin dosyası oluştur. İçine sadece mavi kalem yaz.",
    "Lusi, masaüstünde bir klasör oluştur... hatta vazgeçtim, belgelerimde oluştur.",
    "Paint'i aç... yok, hesap makinesini aç.",
    "Hayır, mavi kalem yerine sadece kırmızı kalem yaz.",
    "Lusi, not defterini aç ve içine mavi kalem yaz.",
]


class EspeakPhonemizer:
    def __init__(self, cfg: dict):
        import espeakng_loader

        self.cfg = cfg
        self.id_map = cfg["phoneme_id_map"]
        self.clusters = {tuple(x) for x in cfg.get("vowel_clusters") or []}
        self.lib = ctypes.CDLL(str(espeakng_loader.get_library_path()))
        self.lib.espeak_Initialize.argtypes = [
            ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
        ]
        self.lib.espeak_Initialize.restype = ctypes.c_int
        data = espeakng_loader.get_data_path()
        if self.lib.espeak_Initialize(2, 0, str(data).encode("utf-8"), 0) <= 0:
            raise RuntimeError("espeak-ng init failed")
        self.lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
        self.lib.espeak_SetVoiceByName.restype = ctypes.c_int
        voice = cfg["espeak"]["voice"].encode("utf-8")
        if self.lib.espeak_SetVoiceByName(voice) != 0:
            raise RuntimeError("espeak-ng voice failed")
        self.fn = self.lib.espeak_TextToPhonemes
        self.fn.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int,
        ]
        self.fn.restype = ctypes.c_char_p

    def _phonemize_text(self, text: str) -> str:
        text = text.strip()
        if not text:
            return ""
        payload = ctypes.create_string_buffer(text.encode("utf-8") + b"\0")
        ptr = ctypes.c_void_p(ctypes.addressof(payload))
        out = []
        while ptr.value:
            chunk = self.fn(ctypes.byref(ptr), 1, 0x02)
            if chunk:
                out.append(chunk.decode("utf-8"))
        return re.sub(r"\([^)]+\)", "", "".join(out))

    def _merge(self, phones: list[str]) -> list[str]:
        max_len = max((len(k) for k in self.clusters), default=0)
        out, i = [], 0
        while i < len(phones):
            match = None
            for n in range(min(max_len, len(phones) - i), 1, -1):
                cand = tuple(phones[i:i + n])
                if cand in self.clusters:
                    match = cand
                    break
            if match is not None:
                out.append("".join(match))
                i += len(match)
            else:
                out.append(phones[i])
                i += 1
        return out

    def phonemize(self, text: str) -> list[list[str]]:
        clean = re.sub(r"\.{3,}|…", " ", text).strip()
        sentences, pos = [], 0
        for m in re.finditer(r"([.!?]+)", clean):
            sentences.append((clean[pos:m.start()], m.group(1)))
            pos = m.end()
        tail = clean[pos:]
        if tail.strip():
            sentences.append((tail, ""))
        result = []
        for body, final_punct in sentences:
            if not body.strip() and not final_punct:
                continue
            phones, pieces = [], re.split(r"([,;:]+)", body)
            j = 0
            while j < len(pieces):
                clause = pieces[j]
                sep = pieces[j + 1] if j + 1 < len(pieces) else ""
                j += 2
                ph = self._phonemize_text(clause)
                if not ph and not sep and not final_punct:
                    continue
                if ph:
                    if phones and not phones[-1].endswith(" "):
                        phones.append(" ")
                    phones.extend(list(unicodedata.normalize("NFD", ph)))
                if sep and sep[-1] in self.id_map:
                    phones.extend([sep[-1], " "])
            if final_punct and final_punct[-1] in self.id_map:
                phones.append(final_punct[-1])
            if phones:
                result.append(self._merge(phones) if self.clusters else phones)
        return result


def synthesize(ph: EspeakPhonemizer, cfg: dict, model_path: Path, text: str,
               length_scale: float = 1.0, volume: float = 1.0) -> np.ndarray:
    import onnxruntime as ort

    id_map = cfg["phoneme_id_map"]
    sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    inf = cfg.get("inference", {})
    scales = np.array(
        [inf.get("noise_scale", 0.667), length_scale, inf.get("noise_w", 0.8)],
        dtype=np.float32,
    )
    chunks = []
    for phonemes in ph.phonemize(text):
        ids = list(id_map["^"]) + list(id_map["_"])
        for p in phonemes:
            if p in id_map:
                ids.extend(id_map[p])
                ids.extend(id_map["_"])
        ids.extend(id_map["$"])
        args = {
            "input": np.array([ids], dtype=np.int64),
            "input_lengths": np.array([len(ids)], dtype=np.int64),
            "scales": scales,
        }
        audio = sess.run(None, args)[0].squeeze().astype(np.float32)
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        audio = audio / peak if peak >= 1e-8 else np.zeros_like(audio)
        chunks.append(np.clip(audio * volume, -1.0, 1.0).astype(np.float32))
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def resample_16k(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    import av

    resampler = av.audio.resampler.AudioResampler(
        format="flt", layout="mono", rate=16000,
    )
    frame = av.AudioFrame.from_ndarray(
        audio.reshape(1, -1), format="flt", layout="mono",
    )
    frame.sample_rate = sample_rate
    out = []
    for batch in (
        resampler.resample(frame),
        resampler.resample(None),
    ):
        frames = [batch] if isinstance(batch, av.AudioFrame) else (batch or [])
        out.extend(f.to_ndarray().reshape(-1) for f in frames)
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--voice-dir", type=Path, default=Path(".prelive_stt_cache"),
                    help="directory with tr_TR-dfki-medium.onnx and .onnx.json")
    ap.add_argument("--model-name", default="tr_TR-dfki-medium")
    ap.add_argument("--out-dir", type=Path, default=Path(".prelive_stt_cache"))
    args = ap.parse_args()
    model_path = args.voice_dir / f"{args.model_name}.onnx"
    cfg_path = args.voice_dir / f"{args.model_name}.onnx.json"
    if not model_path.is_file() or not cfg_path.is_file():
        raise SystemExit(f"missing local voice files: {model_path}, {cfg_path}")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    sample_rate = cfg["audio"]["sample_rate"]
    ph = EspeakPhonemizer(cfg)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for i, text in enumerate(TEXTS):
        audio = synthesize(ph, cfg, model_path, text, length_scale=1.0)
        clip = resample_16k(audio, sample_rate)
        np.save(args.out_dir / f"manual-{i}.npy", clip)
        print(f"manual-{i}.npy {len(clip) / 16000:.2f}s {text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
