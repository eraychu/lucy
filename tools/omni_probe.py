"""Omni-Watch ölçüm aracı: N saniye çalıştırıp CPU, bellek, halka doluluğu ve LLM çağrı sayısını basar.

Kullanım:  python tools/omni_probe.py [saniye=60]
Not: Gerçek ekranı yakalar ama hiçbir şeyi diske yazmaz; sistem sesi için loopback kaydediciyi açar.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_OMNI_ENABLED", "1")


def main() -> int:
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    from perception import omni_watch

    llm_calls = {"n": 0}
    try:
        import tools.vision as vision

        orig = vision.analyze_frame_fast

        def counted(*a, **k):
            llm_calls["n"] += 1
            return orig(*a, **k)
        vision.analyze_frame_fast = counted
    except Exception:
        _swallowed()
    rec = None
    try:
        from tools.video_audio import LoopbackRecorder

        rec = LoopbackRecorder()
        if not rec.start():
            print("ses: loopback açılamadı ->", rec.error)
            rec = None
    except Exception as exc:
        print("ses: atlandı ->", exc)
    changes = []
    if not omni_watch.start(on_screen_change=lambda ev: changes.append(ev)):
        print("Omni kapalı (omni.enabled)")
        return 1
    cpu0, t0 = time.process_time(), time.time()
    try:
        while time.time() - t0 < secs:
            time.sleep(5)
            st = omni_watch.status()
            print(f"{time.time() - t0:5.0f}s kare={st['frames']:3d} ({st['frames_mb']} MB) "
                  f"tick={st['tick_ms']} ms değişim={st['changes']} durak='{st['paused']}' "
                  f"ses={st['audio']}")
    finally:
        omni_watch.stop()
        if rec is not None:
            rec.take()
            rec.stop()
    wall = time.time() - t0
    cpu = (time.process_time() - cpu0) / wall * 100
    print(f"\nCPU (süreç, tek çekirdeğe göre): %{cpu:.1f} | LLM/VLM çağrısı: {llm_calls['n']} | "
          f"SCREEN_CHANGED: {len(changes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
