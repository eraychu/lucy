"""Gerçek pencere kenarı algılama probu (Win32 + Qt).

Kısa süreli bir test penceresi açar ve `core.pet_windows`'un onu bulduğunu,
taşındığında yeni üst kenarı okuduğunu ve kapandığında `None` döndürdüğünü
doğrular. Sonuçlar `logs/system.log`'a `[ledge_probe]` olarak yazılır.

Çalıştırma:
    python tools\\pet_ledge_probe.py
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow

from core import pet_windows
from core.system_log import system_log

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)
    system_log("info" if cond else "warning", "ledge_probe", line)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = QMainWindow()
    win.setWindowTitle("Lucy Ledge Probe")
    win.setGeometry(120, 120, 700, 420)
    win.show()
    win.raise_()
    win.activateWindow()
    app.processEvents()
    time.sleep(0.35)
    app.processEvents()
    hwnd = int(win.winId())

    try:
        rects = pet_windows.list_windows({hwnd})
        mine = [r for r in pet_windows.list_windows() if r.hwnd == hwnd]
        check("pencere listelendi", bool(mine), f"hwnd={hwnd} toplam={len(rects)}")
        r0 = pet_windows.get_window_rect(hwnd)
        check("get_window_rect", r0 is not None, f"{r0}")
        if r0:
            ledge = pet_windows.find_ledge(200, 500, r0.top + 40, exclude_hwnds=set(), tol=70)
            check("üst kenar bulundu", ledge is not None and ledge.hwnd == hwnd, f"{ledge}")
            system_log("info", "ledge_probe",
                       f"found hwnd={hwnd} title={r0.title!r} top={r0.top} "
                       f"petBottom={r0.top + 40} ledge={getattr(ledge, 'hwnd', None)}")

        # Taşı: yeni üst kenar okunmalı
        win.move(220, 320)
        app.processEvents()
        time.sleep(0.25)
        app.processEvents()
        r1 = pet_windows.get_window_rect(hwnd)
        check("taşınınca yeni rect", r1 is not None and r1.top != (r0.top if r0 else -1),
              f"top={getattr(r1, 'top', None)} (önce {getattr(r0, 'top', None)})")
        if r1:
            ledge2 = pet_windows.find_ledge(250, 550, r1.top + 25, tol=70)
            check("yeni üst kenar bulundu", ledge2 is not None and ledge2.top == r1.top,
                  f"{getattr(ledge2, 'top', None)} == {r1.top}")

        # Kapat: rect None olmalı
        win.close()
        app.processEvents()
        time.sleep(0.3)
        app.processEvents()
        r2 = pet_windows.get_window_rect(hwnd)
        check("kapanınca rect None", r2 is None, f"{r2}")
    finally:
        try:
            win.close()
        except Exception:
            _swallowed()

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} LEDGE PROBE BAŞARISIZ.")
        return 1
    print(f"\nTÜM GERÇEK PENCERE KENARI PROBLARI GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())