"""Yerel ağ (LAN) API erişim kontrolü.

Kural:
  * Bu bilgisayardan gelen istekler (127.0.0.1 / ::1) her zaman güvenilir —
    masaüstü pet penceresi ve panel değişmeden çalışır.
  * LAN/Tailscale'den gelen komut/ses/dosya/mod istekleri token ister.

Token: `JARVIS_API_TOKEN` ortam değişkeni, yoksa `data/api_token.txt`
(ilk açılışta rastgele üretilir, git'e girmez). Telefon bağlantısı bir kez
`http://<ip>:8765/mobile?token=<token>` ile açılır; tarayıcı token'ı saklar.
"""
from __future__ import annotations

import hmac
import os
import secrets
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TOKEN_PATH = Path(os.getenv("JARVIS_API_TOKEN_FILE") or (BASE_DIR / "data" / "api_token.txt"))
HEADER = "x-jarvis-token"
LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})

_LOCK = threading.Lock()
_TOKEN: str | None = None


def token() -> str:
    """Geçerli API token'ı (gerekirse üretip dosyaya yazar)."""
    global _TOKEN
    with _LOCK:
        if _TOKEN:
            return _TOKEN
        env = (os.getenv("JARVIS_API_TOKEN") or "").strip()
        if env:
            _TOKEN = env
            return _TOKEN
        try:
            saved = TOKEN_PATH.read_text(encoding="utf-8").strip()
        except OSError:
            saved = ""
        if not saved:
            saved = secrets.token_urlsafe(18)
            try:
                TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
                TOKEN_PATH.write_text(saved, encoding="utf-8")
            except OSError:
                pass
        _TOKEN = saved
        return _TOKEN


def is_local(host: str | None) -> bool:
    h = str(host or "").strip().lower()
    return h in LOCAL_HOSTS or h.startswith("127.")


def token_ok(candidate: str | None) -> bool:
    c = str(candidate or "").strip()
    return bool(c) and hmac.compare_digest(c, token())


def allowed(host: str | None, header_token: str | None = None, query_token: str | None = None) -> bool:
    """İstek izinli mi? Yerel her zaman; uzak yalnız doğru token ile."""
    return is_local(host) or token_ok(header_token) or token_ok(query_token)


def phone_url(ip: str, port: int) -> str:
    return f"http://{ip}:{port}/mobile?token={token()}"
