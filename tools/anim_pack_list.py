"""RKAP animasyon paketinin klip listesini döker (üçüncü parti bağımlılık yok).

Kullanım:
    python tools/anim_pack_list.py            # klip anahtarlarını yazar
    python tools/anim_pack_list.py --filter sit
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "frontend" / "animations" / "animations.pak"
MAGIC = 0x50414B52  # 'RKAP'


def read_index(path: Path = PACK) -> dict:
    raw = path.read_bytes()
    magic, version, _flags, json_len = struct.unpack_from("<IHHI", raw, 0)
    if magic != MAGIC:
        raise SystemExit(f"RKAP değil: 0x{magic:08x}")
    return json.loads(raw[12:12 + json_len].decode("utf-8"))


def main(argv: list[str]) -> int:
    index = read_index()
    keys = sorted(index.get("clips", {}).keys())
    needle = ""
    if "--filter" in argv:
        i = argv.index("--filter")
        needle = (argv[i + 1] if i + 1 < len(argv) else "").lower()
    shown = [k for k in keys if needle in k.lower()] if needle else keys
    print(f"v{index.get('version')} hipsHeight={index.get('hipsHeight')} klip={len(keys)}")
    for key in shown:
        clip = index["clips"][key]
        print(f"{clip.get('d', 0):6.2f}s  {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
