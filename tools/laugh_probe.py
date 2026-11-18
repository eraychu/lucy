"""Gülme algısı kalibrasyonu (K2): Eray'ın GERÇEK gülme ve konuşma kayıtlarıyla eşik seçimi.

Hedef: yanlış pozitif < %5 — Lucy'nin "güldün" demesi ancak gerçekten gülündüyse.

Kullanım:
    python -m tools.laugh_probe                 # 6 gülme + 6 konuşma kaydı (her biri 4 sn), sonra rapor
    python -m tools.laugh_probe --n 10 --sec 5
    python -m tools.laugh_probe --only-report   # data/laugh_samples/ içindeki önceki kayıtlarla rapor
    python -m tools.laugh_probe --file x.wav    # tek dosyayı puanla

Kayıtlar `data/laugh_samples/` (git dışı, kişisel veri). Silmek: klasörü sil.
"""
from __future__ import annotations

import argparse
import json
import time
import wave
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
SAMPLES = BASE_DIR / "data" / "laugh_samples"
SR = 16000

PROMPTS = {
    "laugh": "Şimdi GERÇEKTEN gül (kahkaha, kıkırdama, burnundan gülme — ne gelirse)",
    "speech": "Şimdi NORMAL konuş (Lucy'ye bir şey anlat, soru sor; gülme)",
}


def _record(sec: float) -> np.ndarray:
    import sounddevice as sd

    audio = sd.rec(int(sec * SR), samplerate=SR, channels=1, dtype="float32")
    sd.wait()
    return audio.reshape(-1)


def _save(path: Path, w: np.ndarray) -> None:
    pcm = np.clip(w * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())


def _load(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as f:
        sr = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if f.getnchannels() > 1:
            data = data.reshape(-1, f.getnchannels()).mean(axis=1)
    return data, sr


def collect(n: int, sec: float) -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    order = [k for _ in range(n) for k in ("laugh", "speech")]
    for i, kind in enumerate(order, 1):
        input(f"\n[{i}/{len(order)}] {PROMPTS[kind]} — hazır olunca Enter, {sec:.0f} sn kaydeder...")
        print("  ● kaydediliyor")
        w = _record(sec)
        path = SAMPLES / f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}_{i:02d}.wav"
        _save(path, w)
        print(f"  ✓ {path.name} (tepe {float(np.abs(w).max()):.2f})")


def report(threshold: float | None = None) -> dict:
    from perception import laughter as L

    rows = []
    for path in sorted(SAMPLES.glob("*.wav")):
        kind = path.name.split("_", 1)[0]
        if kind not in PROMPTS:
            continue
        w, sr = _load(path)
        r = L.analyze(w, sr, threshold=threshold or 0.35)
        rows.append({"file": path.name, "kind": kind, "laugh": r.laugh, "mean": r.laugh_mean,
                     "speech": r.speech, "top": r.top})
    if not rows:
        print("Kayıt yok. Önce: python -m tools.laugh_probe")
        return {}
    print(f"\n{'dosya':<36}{'tür':>8}{'gülme':>8}{'ort':>7}{'konuşma':>9}  en güçlü")
    for r in rows:
        print(f"{r['file']:<36}{r['kind']:>8}{r['laugh']:>8.2f}{r['mean']:>7.2f}{r['speech']:>9.2f}  {r['top']}")
    laughs = [r["laugh"] for r in rows if r["kind"] == "laugh"]
    talks = [r["laugh"] for r in rows if r["kind"] == "speech"]
    best = None
    for thr in np.round(np.arange(0.05, 0.96, 0.01), 2):
        fp = sum(v >= thr for v in talks) / max(1, len(talks))
        tp = sum(v >= thr for v in laughs) / max(1, len(laughs))
        if fp <= 0.05 and (best is None or tp > best[1]):
            best = (float(thr), tp, fp)
    out = {"n_laugh": len(laughs), "n_speech": len(talks), "rows": rows}
    if best:
        out.update(threshold=best[0], recall=round(best[1], 2), false_pos=round(best[2], 2))
        print(f"\nÖnerilen eşik: {best[0]:.2f} → gülmelerin %{best[1] * 100:.0f}'i yakalanır, "
              f"konuşmaların %{best[2] * 100:.0f}'i yanlışlıkla gülme sayılır.")
        print(f'Uygulamak için data/preferences.json → "laughter": {{"enabled": true, "threshold": {best[0]:.2f}}}')
    else:
        print("\nYanlış pozitif ≤ %5 sağlayan eşik yok — daha çok/temiz örnek gerekli.")
    (SAMPLES / "report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6, help="tür başına örnek")
    ap.add_argument("--sec", type=float, default=4.0)
    ap.add_argument("--only-report", action="store_true")
    ap.add_argument("--file", default="")
    args = ap.parse_args(argv)
    if args.file:
        from perception import laughter as L

        w, sr = _load(Path(args.file))
        print(L.analyze(w, sr))
        return 0
    if not args.only_report:
        collect(args.n, args.sec)
    report()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
