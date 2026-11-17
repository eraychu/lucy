"""Bağımlılık kilidini üret: requirements.txt'deki paketler + bağımlılıklarının KURULU tam sürümleri.

    python tools/freeze_deps.py          # requirements.lock'u yaz
    python tools/freeze_deps.py --check  # kurulu ortam kilitle uyuşuyor mu? (fark varsa listeler)

`pip freeze` sistem Python'daki ilgisiz her şeyi de yazardı; burada yalnız Lucy'nin bağımlılık ağacı.
Kurulum (yeni makine):  python -m pip install -r requirements.lock
"""
from __future__ import annotations

import re
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQ = ROOT / "requirements.txt"
LOCK = ROOT / "requirements.lock"


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _top_level() -> list[str]:
    out = []
    for line in REQ.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(re.split(r"[<>=!~;\[ ]", line, maxsplit=1)[0])
    return out


def closure() -> dict[str, str]:
    """{normalize ad: 'Ad==sürüm'} — Windows'ta kurulu, işaretçisi (marker) tutan bağımlılıklar."""
    seen: dict[str, str] = {}
    stack = list(_top_level())
    while stack:
        name = stack.pop()
        key = _norm(name)
        if key in seen:
            continue
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            seen[key] = f"# EKSİK: {name}"
            continue
        seen[key] = f"{dist.metadata['Name']}=={dist.version}"
        for raw in dist.requires or []:
            try:
                from packaging.requirements import Requirement

                req = Requirement(raw)
                # Ortam işaretçisi bu makinede (Windows, bu Python, extra yok) geçerli mi?
                if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                    continue
                stack.append(req.name)
            except (ImportError, ValueError):  # packaging yok / InvalidRequirement (ValueError alt sınıfı)
                if "extra ==" not in raw:
                    dep = re.split(r"[<>=!~;\[ (]", raw.strip(), maxsplit=1)[0]
                    if dep:
                        stack.append(dep)
    return seen


def main(argv: list[str]) -> int:
    pins = closure()
    lines = sorted(pins.values(), key=str.lower)
    if "--check" in argv:
        want = {l.split("==")[0].lower(): l for l in LOCK.read_text(encoding="utf-8").splitlines()
                if l and not l.startswith("#")}
        have = {l.split("==")[0].lower(): l for l in lines if not l.startswith("#")}
        diff = sorted(set(want.values()) ^ set(have.values()))
        missing = [l for l in lines if l.startswith("# EKSİK")]
        for d in diff:
            print(("kilit: " if d in want.values() else "kurulu: ") + d)
        for m in missing:
            print(m)
        print("UYUŞUYOR" if not diff and not missing else f"{len(diff)} fark")
        return 0 if not diff and not missing else 1
    header = (f"# Otomatik üretildi: python tools/freeze_deps.py (Python {sys.version.split()[0]}, Windows)\n"
              "# Çalıştığı doğrulanmış tam sürümler. Kurulum: python -m pip install -r requirements.lock\n")
    LOCK.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"{LOCK.name}: {len(lines)} paket")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
