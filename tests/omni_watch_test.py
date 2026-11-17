"""Omni-Watch: halkalar, ilginçlik skoru, kolaj, gizlilik, kapılı LLM akışı (sentetik veri, ekran/ses gerekmez)."""
from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _jpeg(color) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (512, 288), color).save(buf, format="JPEG")
    return buf.getvalue()


def test_audio_ring() -> None:
    from perception.audio_ring import AudioRing

    r = AudioRing(seconds=4)
    t = 100.0
    for _ in range(1000):
        t += 0.021
        r.push(np.random.randn(336).astype(np.float32) * 0.01, ts=t)
    check("ses halkası sabit boyut (taşınca büyümez)", r.seconds() == 4.0 and r.nbytes() == 4 * 16000 * 4)
    check("son N sn kesiti", len(r.last(1.5)) == 24000)
    check("zaman penceresi", len(r.window(t - 2.0, t - 1.0)) == 16000)
    for _ in range(25):  # ~0,5 sn kahkaha
        t += 0.021
        r.push(np.random.randn(336).astype(np.float32) * 0.3, ts=t)
    s = r.stats(now=t)
    check("ses sürprizi + ani başlangıç yakalanır", s["surprise"] > 3 and s["onset"] > 3, str(s))
    r.clear()
    check("temizleme", r.seconds() == 0.0)


def test_recorder_bounded() -> None:
    import tools.video_audio as va

    rec = va.LoopbackRecorder()
    # callback'i taklit et: take() hiç çağrılmadan 2 dk ses
    with rec._lock:
        pass
    for _ in range(int(120 * 16000 / 1024)):
        out = np.zeros(1024, dtype=np.float32)
        with rec._lock:
            rec._chunks.append(out)
            rec._samples += len(out)
            limit = int(va.MAX_PENDING_SEC * va.TARGET_RATE)
            while rec._samples > limit and len(rec._chunks) > 1:
                rec._samples -= len(rec._chunks.pop(0))
    check("kaydedici bekleyen tampon ≤ 30 sn (sızıntı yok)", rec.buffered_seconds() <= va.MAX_PENDING_SEC + 0.1,
          f"{rec.buffered_seconds():.1f} sn")
    src = (ROOT / "tools/video_audio.py").read_text(encoding="utf-8")
    check("kaydedici ses halkasını besler", "RING.push(out)" in src)


def test_frame_ring_and_novelty() -> None:
    from perception.frame_ring import Frame, FrameRing

    ring = FrameRing(maxlen=5)
    for i in range(12):
        ring.add(Frame(ts=1000 + i, jpeg=b"x" * 10, thumb=b"", dhash=0, title="", diff=0.0))
    check("kare halkası sınırlı", len(ring) == 5)
    check("geçmiş yokken yenilik 0 (açılışta sahte tetik yok)", FrameRing().novelty(123, 2000) == 0)
    check("bilinen görüntü yenilik düşük", ring.novelty(0, 1100) == 0)
    check("hiç görülmemiş görüntü yenilik yüksek", ring.novelty((1 << 64) - 1, 1100) == 64)


def test_interest() -> None:
    from perception import interest as I

    base = dict(level=0.0, surprise=0.0, onset=0.0, novelty_hamming=0, sec_since_title_change=999)
    check("sakin ekran ≈ 0", I.score(diff=0.01, **base).score < 0.05)
    check("yalnız kaydırma eşiğin altında", I.score(diff=0.3, **base).score < 0.6)
    laugh = dict(base, level=0.05, surprise=5, onset=6)
    check("kahkaha eşiği geçer", I.score(diff=0.02, **laugh).score >= 0.6)
    check("yeni sahne + kahkaha çok yüksek", I.score(diff=0.25, **dict(laugh, novelty_hamming=30)).score > 0.85)
    check("sohbetteyken bastırılır", I.score(diff=0.02, **laugh, user_chatting=True).score < 0.3)
    check("az önce tetiklendiyse alışma", I.score(diff=0.02, **laugh, sec_since_last_trigger=5).score < 0.3)
    check("sessizlikte ses yok sayılır", I.audio_part(0.001, 10, 10) == 0.0)


def test_collage_and_parse() -> None:
    from PIL import Image

    from perception.attention import build_collage, parse_vlm, pick_keyframes
    from perception.frame_ring import Frame

    frames = [Frame(ts=1000 + i, jpeg=_jpeg((i * 10, 0, 0)), thumb=b"", dhash=0, title="",
                    diff=0.3 if i in (4, 13) else 0.01) for i in range(20)]
    keys = pick_keyframes(frames)
    ts = [f.ts for f in keys]
    check("6 anahtar kare, zaman sıralı, sonuncu dahil", len(keys) == 6 and ts == sorted(ts) and ts[-1] == 1019, str(ts))
    check("büyük değişimler seçilir", 1004 in ts and 1013 in ts, str(ts))
    img = Image.open(io.BytesIO(build_collage(keys)))
    check("kolaj 3x2 = 768x288", img.size == (768, 288), str(img.size))
    check("VLM JSON çözülür", parse_vlm('ok {"ne": "Gol oldu", "ilginc": 3}') == ("Gol oldu", 3))
    check("bozuk VLM cevabı güvenli", parse_vlm("ne: kod yazıyor ilginc: 0")[1] == 0)


def test_privacy() -> None:
    from perception import omni_watch as O

    check("görüşme = dur", O._sensitive_reason("Zoom Meeting") == "görüşme")
    check("şifre/banka penceresi = dur", O._sensitive_reason("Ziraat İnternet Bankacılığı") == "hassas pencere")
    check("normal pencere = devam", O._sensitive_reason("YouTube - Chrome") == "")
    cleared = []
    with patch.object(O, "_foreground_title", lambda: "Microsoft Teams - Arama"), \
         patch.object(O, "_own_window_front", lambda: False), \
         patch.object(O, "_clear_rings", lambda: cleared.append(1)):
        O._state["paused"] = ""
        out = O._tick(None, 0.0)
    check("hassas pencerede yakalama yapılmaz + halkalar boşaltılır", out[0] is None and cleared == [1]
          and O._state["paused"] == "görüşme")
    O._state["paused"] = ""
    src = (ROOT / "body/pet_windows.py").read_text(encoding="utf-8")
    check("Lucy pencereleri yakalamadan dışlanır (WDA_EXCLUDEFROMCAPTURE)", "SetWindowDisplayAffinity" in src)


def test_disabled_default_and_fallback() -> None:
    from perception import omni_watch as O

    os.environ.pop("JARVIS_OMNI_ENABLED", None)
    with patch("core.preferences.get", lambda k, d=None: d):
        check("Omni kapalı doğar", O.enabled() is False)
        check("kapalıyken start False (eski izleyici çalışır)", O.start() is False)
    main = ((ROOT / "main.py").read_text(encoding="utf-8") + (ROOT / "mind/dialog_loop.py").read_text(encoding="utf-8"))
    check("main: Omni yoksa screen_watcher", "if not _omni.start(on_screen_change=publish_screen_change):" in main)


def test_gated_llm_flow() -> None:
    from perception import attention as A
    from perception import interest as I
    from perception.frame_ring import RING as FRAMES
    from perception.frame_ring import Frame

    FRAMES.clear()
    now = time.time()
    for i in range(20):
        FRAMES.add(Frame(ts=now - 19 + i, jpeg=_jpeg((0, i * 10, 0)), thumb=b"", dhash=i, title="YouTube", diff=0.2))
    res = I.Interest(0.9, {"ses": 0.9}, ("ses 0.90",))
    calls, scenes = [], []

    def fake_vlm(b64, prompt="", mime_type="image/jpeg", max_tokens=32):
        calls.append(max_tokens)
        return '{"ne": "Videoda kedi masadan düştü", "ilginc": 3}'

    with patch("core.mind.initiative.allows_speech", lambda intent, ctx=None: (False, "susar: izliyor + rica")), \
         patch("tools.vision.analyze_frame_fast", fake_vlm):
        A._consider(now, res, "YouTube")
    check("inisiyatif izin vermezse LLM ÇAĞRILMAZ", calls == [] and "inisiyatif" in A.status()["skipped"])

    from core import bus
    off = bus.subscribe(bus.SCENE_OBSERVED, lambda **p: scenes.append(p), module="test_omni")
    with patch("core.mind.initiative.allows_speech", lambda intent, ctx=None: (True, "")), \
         patch("tools.vision.analyze_frame_fast", fake_vlm), \
         patch.object(A, "_transcribe_recent", lambda s: "hahaha"):
        A._consider(now, res, "YouTube")
    check("ilginç anda TEK kolaj VLM çağrısı", calls == [90], str(calls))
    check("sonuç SCENE_OBSERVED ile watch_react'e gider", scenes and scenes[-1]["scene"].startswith("Videoda kedi")
          and scenes[-1]["heard"] == "hahaha" and scenes[-1]["interest"] == 0.9, str(scenes[-1:]))

    calls.clear()
    with patch("core.mind.initiative.allows_speech", lambda intent, ctx=None: (True, "")), \
         patch("tools.vision.analyze_frame_fast", lambda *a, **k: calls.append(1) or '{"ne": "Kod yazıyor", "ilginc": 0}'):
        n = len(scenes)
        A._consider(now, res, "VS Code")
    check("VLM 'sıradan' derse konuşma yolu açılmaz", len(scenes) == n and "sıradan" in A.status()["skipped"])
    off()
    FRAMES.clear()
    src = (ROOT / "tools/video.py").read_text(encoding="utf-8")
    check("Omni açıkken kare-başı VLM yok", "and not _omni_on" in src)


def main() -> int:
    for fn in (test_audio_ring, test_recorder_bounded, test_frame_ring_and_novelty, test_interest,
               test_collage_and_parse, test_privacy, test_disabled_default_and_fallback, test_gated_llm_flow):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nOMNI-WATCH TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
