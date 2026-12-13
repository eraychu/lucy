"""Yerel ağ (LAN) API erişim kontrolü.

Kural:
  * Bu bilgisayardan gelen OKUMA istekleri (127.0.0.1 / ::1) token'sız çalışır (masaüstü pet penceresi ve panel çizer).
    6m: yerel olmak hiçbir şeyi KANITLAMAZ (Lucy'nin kendi araçları da burada çalışır ve token dosyasını okuyabilir):
    Eray'ın sözü/cevabı ve durum değiştiren /api/admin|pc uçları doğrulanmış token ister (`server._guard_reason`);
    bir onay cevabı ayrıca ses ya da Lucy'nin kendi penceresinden gelmelidir (`core/local_session`).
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
_TOKEN_STAMP: int | None = None   # mtime of the token FILE the cached value came from (None = env value / not from a file)


def _file_stamp() -> int | None:
    try:
        return TOKEN_PATH.stat().st_mtime_ns
    except OSError:
        return None


def token() -> str:
    """Geçerli API token'ı (gerekirse üretip dosyaya yazar). 6l: the file is the authority — a rotation (`rotate`, or
    `tools/rotate_api_token.py` while Lucy runs) is picked up on the very next call (file mtime), no restart needed."""
    global _TOKEN, _TOKEN_STAMP
    with _LOCK:
        env = (os.getenv("JARVIS_API_TOKEN") or "").strip()
        if env:
            _TOKEN, _TOKEN_STAMP = env, None
            return _TOKEN
        stamp = _file_stamp()
        if _TOKEN and stamp is not None and stamp == _TOKEN_STAMP:
            return _TOKEN
        try:
            saved = TOKEN_PATH.read_text(encoding="utf-8").strip()
        except OSError:
            saved = ""
        if not saved:
            saved = secrets.token_urlsafe(24)
            try:
                TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
                TOKEN_PATH.write_text(saved, encoding="utf-8")
            except OSError:
                pass
        _TOKEN, _TOKEN_STAMP = saved, _file_stamp()
        return _TOKEN


def known_token() -> str:
    """The current token if one exists — never creates one (log filters call this on every line). "" = none yet."""
    env = (os.getenv("JARVIS_API_TOKEN") or "").strip()
    if env:
        return env
    if _TOKEN and _file_stamp() == _TOKEN_STAMP:
        return _TOKEN
    try:
        return TOKEN_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return _TOKEN or ""


def rotate() -> str:
    """6l: a NEW random token, written to the token file (the running server picks it up at once). The old value stops
    working everywhere (phone pages must be opened again from the new link). Returns the new value — callers never print
    it."""
    global _TOKEN, _TOKEN_STAMP
    new = secrets.token_urlsafe(24)
    with _LOCK:
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(new, encoding="utf-8")
        _TOKEN, _TOKEN_STAMP = new, _file_stamp()
    return new


def is_local(host: str | None) -> bool:
    h = str(host or "").strip().lower()
    return h in LOCAL_HOSTS or h.startswith("127.")


def token_ok(candidate: str | None) -> bool:
    c = str(candidate or "").strip()
    # bytes: `hmac.compare_digest` raises TypeError on a str with non-ASCII characters (`?token=é` must be a refusal, not a 500)
    return bool(c) and hmac.compare_digest(c.encode("utf-8", "surrogatepass"), token().encode("utf-8"))


def allowed(host: str | None, header_token: str | None = None, query_token: str | None = None) -> bool:
    """İstek izinli mi? Yerel her zaman; uzak yalnız doğru token ile."""
    return is_local(host) or token_ok(header_token) or token_ok(query_token)


def verified(header_token: str | None = None, query_token: str | None = None) -> bool:
    """6l: the request PROVES its session with the token itself (header or query) — "local is trusted" is not enough
    for anything that speaks as Eray (his words, his answers): Lucy's own tools run on this PC too."""
    return token_ok(header_token) or token_ok(query_token)


# ---- Addresses of THIS machine (6l) ----
# The one property a tool running on this PC cannot produce is a connection that does not come from one of the PC's own
# addresses (127.x, the LAN IPs, the Tailscale IP): connecting to the LAN/Tailscale address from here still shows the
# PC's own address as the peer. Eray's phone is the only caller with another address.
_OWN_TTL = 20.0
_own_cache: dict = {"at": 0.0, "ips": frozenset()}
_own_extra: set = set()   # tests only (`add_own_address_for_tests`)


def _norm_ip(host: str | None) -> str:
    h = str(host or "").strip().lower()
    if h.startswith("::ffff:"):
        h = h[7:]
    return h.split("%", 1)[0]


def own_addresses(refresh: bool = False) -> frozenset:
    """Every IP address of this machine's interfaces (loopback, LAN, Tailscale, virtual), cached briefly."""
    import time as _time

    now = _time.monotonic()
    if not refresh and _own_cache["ips"] and now - _own_cache["at"] < _OWN_TTL:
        return _own_cache["ips"] | frozenset(_own_extra)
    ips: set = {"127.0.0.1", "::1", "localhost"}
    try:
        import psutil

        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.address:
                    ips.add(_norm_ip(a.address))
    except Exception:  # noqa: BLE001, S110 — fall back to the resolver below (psutil may be missing or fail in any way)
        pass
    try:
        import socket

        for info in socket.getaddrinfo(socket.gethostname(), None):
            ips.add(_norm_ip(str(info[4][0])))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ips.add(_norm_ip(s.getsockname()[0]))
    except Exception:  # noqa: BLE001, S110 — no resolver / no route: the addresses found so far stand
        pass
    _own_cache["at"], _own_cache["ips"] = now, frozenset(ips)
    return _own_cache["ips"] | frozenset(_own_extra)


def is_own_address(host: str | None) -> bool:
    """The peer address is one of this PC's own (127.x, ::1, any interface IP incl. LAN and Tailscale)."""
    h = _norm_ip(host)
    if not h:
        return True   # unknown peer: never treated as a separate device
    return is_local(h) or h in LOCAL_HOSTS or h in own_addresses()


def phone_session(host: str | None, header_token: str | None = None, query_token: str | None = None) -> bool:
    """6l: Eray's phone = a session that holds the token AND connects from an address that is NOT this PC's own."""
    return verified(header_token, query_token) and not is_own_address(host)


def add_own_address_for_tests(ip: str) -> None:
    _own_extra.add(_norm_ip(ip))


# ---- Tarayıcı kaynaklı saldırılara karşı (CSRF / WebSocket ele geçirme / DNS rebinding) ----
# "Yerel istek güvenilir" kuralı tek başına yetmez: kullanıcının tarayıcısında açık HERHANGİ bir
# web sayfası da 127.0.0.1'e istek atar. Bu yüzden tarayıcıdan gelen isteklerde Origin ve Host
# Lucy'nin kendi adresi olmalı. Origin'i olmayan istemciler (Python, curl, Qt içi) etkilenmez.

def _hostname(hostport: str) -> str:
    h = str(hostport or "").strip().lower()
    if h.startswith("["):  # [::1]:8765
        return h[1:h.find("]")] if "]" in h else h
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def host_ok(host_header: str | None) -> bool:
    """Host başlığı bizim adresimiz mi? (DNS rebinding: evil.com → 127.0.0.1 reddedilir)."""
    import ipaddress

    h = _hostname(host_header or "")
    if not h:
        return True  # HTTP/1.0 / iç istemci
    if h in ("localhost", "testserver", "testclient") or h.endswith(".ts.net"):
        return True
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    extra = (os.getenv("JARVIS_API_ALLOWED_HOSTS") or "").lower().split(",")
    return h in {e.strip() for e in extra if e.strip()}


def origin_ok(origin: str | None, host_header: str | None, fetch_site: str | None = None) -> bool:
    """Tarayıcı isteği Lucy'nin kendi sayfasından mı geliyor?"""
    if str(fetch_site or "").lower() == "cross-site":
        return False
    o = str(origin or "").strip().lower()
    if not o:
        return True  # Origin yok: tarayıcı dışı istemci ya da düz gezinme
    if o == "null":
        return False  # sandbox iframe / file:// sayfası
    o = o.split("://", 1)[-1].rstrip("/")
    return o == str(host_header or "").strip().lower()


def browser_ok(headers) -> bool:
    """Host + Origin + Sec-Fetch-Site birlikte."""
    host = headers.get("host")
    return host_ok(host) and origin_ok(headers.get("origin"), host, headers.get("sec-fetch-site"))


# ---- One-time open code (6m, F7) ----
# `tools/open_pc_panel.py` used to put the API token in the URL it handed to the browser (browser history, the browser's
# command line). Now the tool asks the running server for a short-lived, single-use CODE (the request itself proves the
# token) and opens `/pc?code=<code>`; the server redeems it ONCE and serves the page with the key set for that browser
# only (`server.get_pc`). The code is worthless after one use or `_OPEN_CODE_TTL` seconds; it lives in memory only.
_OPEN_CODE_TTL = 60.0   # engineering: long enough to start the browser, short enough to be useless later
_OPEN_CODES: dict = {}


def mint_open_code(ttl: float = _OPEN_CODE_TTL) -> str:
    import time as _time

    now = _time.monotonic()
    code = secrets.token_urlsafe(18)
    with _LOCK:
        for k in [k for k, exp in _OPEN_CODES.items() if exp <= now]:
            _OPEN_CODES.pop(k, None)
        if len(_OPEN_CODES) >= 16:   # a runaway caller cannot grow the table
            _OPEN_CODES.pop(next(iter(_OPEN_CODES)), None)
        _OPEN_CODES[code] = now + float(ttl)
    return code


def redeem_open_code(code: str | None) -> bool:
    """True exactly once for a live code (constant-time compare against every live code); it is gone after this call."""
    import time as _time

    c = str(code or "").strip()
    if not c:
        return False
    now = _time.monotonic()
    hit = None
    with _LOCK:
        for k, exp in list(_OPEN_CODES.items()):
            if exp <= now:
                _OPEN_CODES.pop(k, None)
            elif hmac.compare_digest(c.encode("utf-8", "surrogatepass"), k.encode("utf-8")):
                hit = k
        if hit is not None:
            _OPEN_CODES.pop(hit, None)
    return hit is not None


def phone_url(ip: str, port: int) -> str:
    """The real link (carries the token): shown only on screen for Eray (`tools/phone_link.py`), never logged."""
    return f"http://{ip}:{port}/mobile?token={token()}"


def phone_url_masked(ip: str, port: int) -> str:
    """The same address with the token masked — the only form that may reach a log."""
    return f"http://{ip}:{port}/mobile?token=[GİZLİ]"
