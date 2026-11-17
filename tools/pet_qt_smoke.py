"""Gerçek Qt/QWebEngine penceresinin derinlik (yeniden boyutlandırma) yolu.

Offscreen platformda çalışır: canlı Lucy penceresine dokunmaz. `_report_screen`
gibi telemetri yazan metotlar no-op yapılır ki `data/character_state.json`
kirlenmesin.

Çalıştırma:  python tools\\pet_qt_smoke.py
Çıktı: yükseklik/derinlik/alt kenar zaman serisi + PASS/FAIL
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS",
                      "--disable-gpu --no-sandbox --disable-dev-shm-usage")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication          # noqa: E402

import run_jarvis3d as rj                          # noqa: E402


def main() -> int:
    # Telemetriyi kirletme: bu süreç yalnızca pencere geometrisini test eder.
    rj.DesktopPetWindow._report_screen = lambda self: None
    rj.DesktopPetWindow._record_pose_safe = lambda self, pose: None
    rj.DesktopPetWindow._probe_grab_region = lambda self, pt: None

    app = QApplication(sys.argv)
    win = rj.DesktopPetWindow()
    win.show()

    def pump(sec: float) -> None:
        t0 = time.time()
        while time.time() - t0 < sec:
            app.processEvents()
            time.sleep(0.005)

    pump(6.0)   # sayfa + VRM yüklensin
    loaded = "127.0.0.1" in win.view.url().toString()
    h0 = win.height()
    y0 = win.y()
    print(f"yüklendi={loaded} başlangıç h={h0} y={y0} depth={win._depth:.2f}")

    rows = []
    win.enqueue({"op": "walk_dir", "dir": "forward"})
    for _ in range(14):
        pump(0.35)
        rows.append((win.height(), win.y(), round(win._depth, 3), win._walk_dir))
        print(f"  ileri: h={rows[-1][0]} y={rows[-1][1]} depth={rows[-1][2]} dir={rows[-1][3]}")
    near = rows[-1]

    win.enqueue({"op": "walk_dir", "dir": "back"})
    for _ in range(16):
        pump(0.35)
        rows.append((win.height(), win.y(), round(win._depth, 3), win._walk_dir))
        print(f"  geri:  h={rows[-1][0]} y={rows[-1][1]} depth={rows[-1][2]} dir={rows[-1][3]}")
    far = rows[-1]

    bottom = win._bottom_y() + win.height()
    ok_near = near[0] == 549 and near[2] > 1.2
    ok_far = far[0] == 387 and far[2] < 0.88
    ok_bottom = all(h + y == rows[0][0] + rows[0][1] for h, y, _, _ in rows)
    print(f"\n[{'PASS' if ok_near else 'FAIL'}] ileri: 549px'e büyüdü")
    print(f"[{'PASS' if ok_far else 'FAIL'}] geri: 387px'e küçüldü")
    print(f"[{'PASS' if ok_bottom else 'FAIL'}] alt kenar sabit (ayaklar görev çubuğunda)")
    win.close()
    pump(0.2)
    return 0 if (ok_near and ok_far and ok_bottom) else 1


if __name__ == "__main__":
    raise SystemExit(main())
