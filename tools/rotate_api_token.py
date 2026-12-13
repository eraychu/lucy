"""Rotate Lucy's API token and scrub the old one out of her logs (slice 6l).

The token is the one key between Eray's phone and the tools Lucy runs on this PC. If it ever lands in a log, a ledger or a
tool result it must be replaced: this script (1) masks the current token value and every `token=<value>` shape in the text
logs / ledgers (the lines stay, only the value becomes a mask), then (2) writes a NEW random token to the token file. The
running server picks the new value up on its next request (it re-reads the file when its time stamp changes), so no
restart is needed; every phone page must be opened again from the new link (`Telefon Linki.bat`), and the PC page through
`Lucy PC.bat`.

Never prints a token (only counts). Lucy's tool surface cannot run this script (`core/secret_guard`).
Usage: `python tools/rotate_api_token.py [--scrub-only | --no-scrub]`.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MASK = "[GİZLİ]".encode("utf-8")
_QS = re.compile(rb"(?i)(\btoken=)[A-Za-z0-9_\-%.~]{8,}")
_EXT = (".log", ".jsonl", ".txt", ".md", ".json", ".out", ".err")
_SKIP_DIRS = {".venv", ".git", "node_modules", "model", "browser_profile", "__pycache__", "backups"}


def _log_dirs() -> list:
    out = [ROOT / "logs", ROOT / "data", ROOT / ".superpowers"]
    try:
        from core.data_paths import log_dir

        out.append(Path(log_dir()))
    except Exception:  # noqa: BLE001, S110 — the fixed folders above still apply
        pass
    seen, uniq = set(), []
    for d in out:
        k = str(d.resolve()).casefold()
        if k not in seen and d.is_dir():
            seen.add(k)
            uniq.append(d)
    return uniq


def _text_like(name: str) -> bool:
    low = name.lower()
    return low.endswith(_EXT) or bool(re.search(r"\.(log|jsonl)(\.\d+)?$", low))


def scrub(old: str) -> dict:
    """Mask `old` and every `token=<value>` in the text files under the log / data / ledger folders. Returns counts."""
    tb = old.encode("utf-8") if len(old) >= 8 else b""
    stats = {"files": 0, "changed": 0, "replaced": 0, "locked": 0}
    prot = {os.path.normcase(os.path.realpath(str(ROOT / "data" / "api_token.txt")))}
    for base in _log_dirs():
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if d not in _SKIP_DIRS]
            for f in fn:
                p = Path(dp) / f
                if not _text_like(f) or os.path.normcase(os.path.realpath(str(p))) in prot:
                    continue
                try:
                    if p.stat().st_size > 400_000_000:
                        continue
                    data = p.read_bytes()
                except OSError:
                    continue
                stats["files"] += 1
                new, n = data, 0
                if tb and tb in new:
                    n += new.count(tb)
                    new = new.replace(tb, MASK)
                new, k = _QS.subn(lambda m: m.group(1) + MASK, new)
                n += k
                if n and new != data:
                    try:
                        p.write_bytes(new)
                        stats["changed"] += 1
                        stats["replaced"] += n
                    except OSError:
                        stats["locked"] += 1
    return stats


def main(argv) -> int:
    from core import api_auth

    old = api_auth.known_token()
    if "--no-scrub" not in argv:
        st = scrub(old)
        print(f"Loglar temizlendi: {st['files']} dosya tarandı, {st['changed']} dosyada {st['replaced']} yer maskelendi"
              f"{', ' + str(st['locked']) + ' dosya kilitli (Lucy kapalıyken yeniden çalıştır)' if st['locked'] else ''}.")
    if "--scrub-only" not in argv:
        api_auth.rotate()
        print("Yeni API anahtarı yazıldı. Telefonda bağlantıyı yeniden aç (Telefon Linki.bat); PC sayfası için Lucy PC.bat.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
