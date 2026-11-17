"""Pencere dikdörtgeni + ledge seçimi birim testleri (Qt/Win32 açmadan).

`core.pet_windows.pick_ledge` saf fonksiyon olduğu için sahte `WindowRect`
listeleriyle doğrulanır.

Çalıştırma:
    python tests\\pet_windows_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import pet_windows as pw

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    vs = pw.WindowRect(1, "Visual Studio Code", 500, 200, 1500, 900)
    chrome = pw.WindowRect(2, "Chrome", 100, 400, 900, 1000)
    small = pw.WindowRect(3, "Küçük", 520, 201, 620, 260)

    # 1) Üst kenar pet tabanına yakın → seçilir
    r = pw.pick_ledge([vs, chrome], 600, 900, 265)
    check("yakın üst kenar seçildi", r == vs, f"{r}")

    # 2) Tolerans dışı → None
    r = pw.pick_ledge([vs], 600, 900, 400, tol=70)
    check("tolerans dışı reddedildi", r is None, f"{r}")

    # 3) Yatay örtüşme yok → None
    r = pw.pick_ledge([vs], 1450, 1700, 265, min_overlap=0.35)
    check("yatay örtüşme yok", r is None, f"{r}")

    # 4) İki adaydan daha yakın olanı seç
    near = pw.WindowRect(10, "Near", 500, 250, 1500, 900)
    far = pw.WindowRect(11, "Far", 500, 190, 1500, 900)
    r = pw.pick_ledge([far, near], 600, 900, 255)
    check("en yakın aday seçildi", r == near, f"{r}")

    # 5) Kendi penceresini hariç tut
    r = pw.pick_ledge([vs], 600, 900, 265, exclude_hwnds={1})
    check("kendi hwnd hariç", r is None, f"{r}")

    # 6) Geçersiz dikdörtgenler yoksayılır
    bad = pw.WindowRect(4, "bad", 500, 900, 1500, 900)
    r = pw.pick_ledge([bad], 600, 900, 900)
    check("geçersiz rect yoksayıldı", r is None, f"{r}")

    # 7) Küçük pencere ceza alır (büyük pencere eşit mesafede kazanır)
    small2 = pw.WindowRect(5, "small2", 600, 265, 800, 700)
    big2 = pw.WindowRect(6, "big2", 100, 265, 1400, 900)
    r = pw.pick_ledge([small2, big2], 600, 900, 265)
    check("büyük pencere tercih edildi", r == big2, f"{r}")

    # 8) rect_distance teşhis yardımcısı
    check("rect_distance iç nokta 0", pw.rect_distance(vs, 800, 400) == 0.0)
    check("rect_distance dış nokta > 0", pw.rect_distance(vs, 100, 100) > 0)

    # 9) Boş liste güvenli
    check("boş liste None", pw.pick_ledge([], 0, 300, 200) is None)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM PENCERE/LEDGE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())