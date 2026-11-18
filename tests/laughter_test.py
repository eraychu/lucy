"""K2 gerçek gülme algısı (perception/laughter.py) — ön işleme, model akıl sağlığı, gölge mod.

Model (`model/yamnet/`) git'te yok; yoksa model gerektiren kontroller ATLANIR (ön işleme yine test edilir).
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from perception import laughter as L  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_frontend():
    m = L.mel_matrix()
    check(m.shape == (257, 64), f"mel matrisi {m.shape}")
    check(float(m[0].sum()) == 0.0, "DC satırı sıfır (tf.signal ile aynı)")
    check(all(m[:, j].sum() > 0 for j in range(64)), "her mel bandı boş değil")
    w = np.zeros(2 * L.SR, np.float32)
    spec = L.log_mel(w)
    check(spec.shape == (1 + (len(w) - L.WIN) // L.HOP, 64), f"log-mel {spec.shape}")
    p = L.patches(spec)
    check(p.shape[1:] == (1, 96, 64) and len(p) == 1 + (len(spec) - 96) // 48, f"yamalar {p.shape}")
    check(L.patches(L.log_mel(np.zeros(1000, np.float32))).shape[0] == 1, "kısa ses de bir yama verir")
    check(len(L.resample(np.zeros(48000, np.float32), 48000)) == 16000, "48 kHz → 16 kHz")


def test_model_sanity():
    if not L.available():
        print("  (model yok: model/yamnet — akıl sağlığı atlandı)")
        return
    t = np.arange(2 * L.SR) / L.SR
    cases = {
        "silence": (np.zeros(2 * L.SR, np.float32), ("Silence",)),
        "sine": ((0.3 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32), ("Beep, bleep", "Sine wave")),
        "noise": ((0.2 * np.random.RandomState(0).randn(2 * L.SR)).astype(np.float32), ("White noise", "Static", "Noise")),
    }
    names = L.labels()
    check(len(names) == 521 and names[13] == "Laughter" and names[0] == "Speech", "etiketler")
    for key, (w, want) in cases.items():
        sc = L.class_scores(w)
        check(0.0 <= float(sc.min()) and float(sc.max()) <= 1.0, f"{key}: olasılık aralığı (sigmoid)")
        top = names[int(np.argmax(sc.max(axis=0)))]
        check(top in want, f"{key}: en güçlü sınıf {top!r}")
        r = L.analyze(w)
        check(r.laugh < 0.1, f"{key}: gülme sanılmaz ({r.laugh})")


def test_shadow_mode():
    w = (0.2 * np.random.RandomState(1).randn(L.SR)).astype(np.float32)
    with patch.object(L, "enabled", lambda: False):
        check(L.observe(w, text="x") is False, "bayrak kapalıyken hiçbir şey yapmaz")
    if not L.available():
        return
    with patch.object(L, "enabled", lambda: True):
        check(L.observe(w, text="Altyazı M.K.", dropped=True) is True, "açıkken kuyruğa alır")
        t0 = time.time()
        while time.time() - t0 < 10 and not L.recent(1):
            time.sleep(0.05)
    rec = L.recent(1)
    check(bool(rec) and rec[-1]["dropped"] is True and rec[-1]["text"] == "Altyazı M.K.", f"gözlem kaydı: {rec}")
    check({"laugh", "speech", "top", "ms"} <= set(rec[-1]), "kayıt alanları")


def test_wiring_and_probe():
    src = (ROOT / "voice" / "listener.py").read_text(encoding="utf-8")
    check(src.count("_observe_laughter(seg, text, dropped=") == 2, "dinleyici atılan ve kabul edilen parçayı gözler")
    cfg = (ROOT / "core" / "config.py").read_text(encoding="utf-8")
    check('"laughter.enabled": Setting(bool, False' in cfg, "gölge mod kapalı doğar")
    check("data/laugh_samples/" in (ROOT / ".gitignore").read_text(encoding="utf-8"), "kayıtlar git dışı")
    from tools import laugh_probe as P

    d = Path(tempfile.mkdtemp(prefix="laugh_probe_"))
    w = (0.1 * np.sin(np.arange(8000) / 10)).astype(np.float32)
    P._save(d / "laugh_x.wav", w)
    back, sr = P._load(d / "laugh_x.wav")
    check(sr == 16000 and len(back) == len(w) and np.abs(back - w).max() < 1e-3, "wav kaydet/yükle")


def main():
    for fn in (test_frontend, test_model_sanity, test_shadow_mode, test_wiring_and_probe):
        fn()
    print(f"GULME ALGISI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
