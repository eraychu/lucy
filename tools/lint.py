"""Tek komutla kod kalitesi kontrolü (pre-commit kancası da bunu çalıştırır).

    python tools/lint.py            # kapı + dişli + mypy
    python tools/lint.py --fast     # mypy'siz (kanca bunu kullanır)
    python tools/lint.py --report   # dişli kurallarında en kötü dosyalar

1) KAPI: `pyproject.toml` [tool.ruff.lint] kuralları — hata = düşer.
2) DİŞLİ: henüz temizlenmemiş kural sayıları TAVAN'ı aşamaz (yeni kod borcu artıramaz).
   Sayı düşerse tavanı da düşür (betik söyler); asla yükseltme.
3) TİP: MYPY_TARGETS temiz kalmalı. Yeni temiz modülü listeye ekle.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Faz 8 / Dalga 5 ölçümü (2026-11-18). YALNIZ AŞAĞI.
CEILINGS = {
    "S110": 18,     # except-pass (bilinçli dar türler: OSError, ImportError…); geniş olanlar _swallowed()
    "F401": 49,     # kullanılmayan import (bazıları yeniden dışa verme; dikkatle temizle) — 55→54 one mind (2026-11-29); 52→51 model switch (2026-12-15); 51→50 lean hands (2026-12-16); 50→49 spine v3 (2026-12-20)
    "BLE001": 641,  # geniş `except Exception` (çoğu _swallowed() ile görünür; daralt) — 724→718 pano kaldırıldı; 718→714 ADR-043 A3a kelime kapıları kaldırıldı; 714→709 A3b router/veto yolu; 709→703 A3c; 703→702 A4; 700→699 tur 11 R11-3; 699→697 Adım 3 Task 3 (anlatım otoritesi daraltıldı); 697→696 Task 4 (ölü fast_reflex silindi); 696→695 final wave (ceiling = current count); 695→678 canlilik.v1 cleanup + step 4; 677→659 next-stage tracks + step 5 (2026-11-22); 659→654 one mind, rule-driven life layer deleted (2026-11-29); 654→649 private-thought generator deleted (2026-11-29); 649→648 budget shape (2026-11-29); 648→645 integration pass: today's new broad excepts carry a reason (2026-11-29); 643→641 hands gate rewrite (2026-12-16)
}
MYPY_TARGETS = ["-p", "core.mind", "-p", "core.understanding", "-p", "core.turn", "-p", "perception", "-p", "core.activity", "-p", "core.task_engine",
                "-p", "core.llm", "-m", "core.lifecycle", "-m", "core.latency", "-m", "core.api_auth", "-m", "memory.retention",
                "-m", "core.brain_prompt", "-m", "body.pet_config"]


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def gate() -> bool:
    r = _run(["ruff", "check", ".", "--output-format", "concise"])
    ok = r.returncode == 0
    print(f"[{'OK ' if ok else 'HATA'}] ruff kapısı" + ("" if ok else "\n" + r.stdout.strip()))
    return ok


def ratchet(report: bool = False) -> bool:
    r = _run(["ruff", "check", ".", "--select", ",".join(CEILINGS), "--output-format", "json", "--exit-zero"])
    try:
        items = json.loads(r.stdout or "[]")
    except ValueError:
        print("[HATA] ruff json çıktısı okunamadı")
        return False
    counts = Counter(i["code"] for i in items)
    ok = True
    for code, cap in CEILINGS.items():
        n = counts.get(code, 0)
        if n > cap:
            ok = False
            new = [f"{Path(i['filename']).relative_to(ROOT)}:{i['location']['row']}" for i in items if i["code"] == code]
            print(f"[HATA] {code}: {n} > tavan {cap} — yeni borç eklendi. Örnek: {', '.join(new[-3:])}")
        elif n < cap:
            print(f"[OK ] {code}: {n} (tavan {cap}) — tavanı {n}'e düşür: tools/lint.py CEILINGS")
        else:
            print(f"[OK ] {code}: {n} (tavan {cap})")
    if report:
        for code in CEILINGS:
            per = Counter(Path(i["filename"]).relative_to(ROOT).as_posix() for i in items if i["code"] == code)
            print(f"\n{code} en çok:")
            for f, c in per.most_common(8):
                print(f"  {c:4} {f}")
    return ok


def types() -> bool:
    r = _run(["mypy", *MYPY_TARGETS])
    ok = r.returncode == 0
    print(f"[{'OK ' if ok else 'HATA'}] mypy ({len(MYPY_TARGETS) // 2} hedef)" + ("" if ok else "\n" + r.stdout.strip()[-2000:]))
    return ok


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ok = gate()
    ok = ratchet(report="--report" in argv) and ok
    if "--fast" not in argv:
        ok = types() and ok
    print("\nLINT " + ("GEÇTİ" if ok else "BAŞARISIZ"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
