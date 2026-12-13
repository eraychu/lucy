"""Open Lucy's PC page (/pc) in the default browser on this machine.

6l: typed chat on the PC page counts as Eray's word only with the API token (a request "from this PC" proves nothing:
Lucy's own tools run here). 6m (F7): the token no longer travels in the URL (browser history, the browser's command line).
This tool proves the token to the RUNNING server once (a request header), receives a short-lived single-use CODE and opens
`/pc?code=<code>`; the server redeems the code and stores the key for that browser only. The token and the code are never
printed. Lucy must be running. Usage: `python tools/open_pc_panel.py` (or the `Lucy PC.bat` next to the launcher). Lucy's tool
surface cannot run it (`core/secret_guard`).
"""
from __future__ import annotations

import json
import sys
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def fetch_code(port: int, token: str, timeout: float = 5.0) -> str:
    """Ask the running server for a one-time open code (the request itself proves the token). "" when it is not running."""
    from core import api_auth

    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/pc/open-code", data=b"{}", method="POST",
                                 headers={api_auth.HEADER: token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 — a fixed loopback URL
            return str(json.loads(r.read().decode("utf-8")).get("code") or "")
    except (OSError, ValueError):
        return ""


def main() -> int:
    from body.pet_config import PORT

    from core import api_auth

    code = fetch_code(PORT, api_auth.token())
    if not code:
        print("Lucy çalışmıyor gibi görünüyor (sunucu cevap vermedi ya da anahtarı kabul etmedi). Önce Lucy'yi başlat.")
        return 1
    webbrowser.open(f"http://127.0.0.1:{PORT}/pc?code={code}")
    print("Açıldı: sayfa /pc (adreste anahtar yok, tek kullanımlık kod var)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
