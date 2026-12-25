"""M48: Qt uygulaması, arka plan iş parçacıkları başlamadan önce kurulmalı.

Kaynak sözleşme testi: Qt'yi çalıştırmaz; run_jarvis3d.py'nin __main__ başlangıç
akışındaki QApplication(sys.argv) konumunu doğrular.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    anchor = 'if __name__ == "__main__":\n    if not _single_instance():'
    check("__main__ başlangıç bloğu bulundu", anchor in src)
    if anchor not in src:
        print("\n".join(RESULTS))
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    startup = src[src.index(anchor):]
    qt_pos = startup.find("QApplication(sys.argv)")
    check("QApplication(sys.argv) başlangıç akışında var", qt_pos != -1, f"pos={qt_pos}")
    check("tek QApplication(sys.argv) kurulumu",
          startup.count("QApplication(sys.argv)") == 1,
          str(startup.count("QApplication(sys.argv)")))
    starts = [
        ("start_fastapi thread", "threading.Thread(target=start_fastapi"),
        ("log_phone_urls thread", "threading.Thread(target=log_phone_urls"),
        ("start_jarvis thread", "threading.Thread(target=start_jarvis"),
        ("housekeeping thread", "threading.Thread(target=_housekeeping_loop"),
        ("_net_state.start()", "_net_state.start()"),
        ("_telegram.start()", "_telegram.start()"),
    ]
    for name, needle in starts:
        pos = startup.find(needle)
        check(f"QApplication önce: {name}", pos != -1 and 0 <= qt_pos < pos,
              f"qt={qt_pos} start={pos}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nM48 QT BAŞLANGIÇ SIRASI TESTİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
