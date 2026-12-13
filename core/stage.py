"""The stage: a surface beside her and subtitles — the single authority (Eray 2026-11-29: "showing what she made beside
her … it must exist"; subtitles while she speaks).

Python owns the state; every page only renders it (the frontend does not decide, there is no second copy):
- surface: one thing shown beside her (markdown/text/code inline or from a file, an image file, an HTML page she made —
  shown in a sandboxed iframe with no access to Lucy's API or the parent page — or a web URL). `show` / `hide` change
  it; each change bumps `rev`, is broadcast to every view (`{"type": "stage", ...}`) and a view asks for the current
  state (`GET /api/pc/stage`, `core/stage_api`) when it opens. A view reports the rev it rendered (`report`): "shown" is
  said only on that evidence (a command is not proof of success).
- subtitles: `subtitle(text, ms)` is called by the speaker when a spoken sentence starts playing; the page fades it out
  after the sentence. Off unless `ui.subtitles` is on (Eray did not ask for them; default off).
The desktop body (`body/stage_window.py`) reads `snapshot()` to place its two small windows; nothing here knows Qt.
"""
from __future__ import annotations

import ipaddress
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from core.jarvis_log import swallowed as _swallowed

KINDS = ("markdown", "text", "code", "image", "html", "url")
_TEXT_KINDS = ("markdown", "text", "code")
MAX_TEXT = 200_000                      # chars shown inline (a surface is for reading, not for a whole log)
MAX_HTML = 2 * 1024 * 1024              # bytes of an HTML page she made
MAX_IMAGE = 25 * 1024 * 1024
MAX_READ = 2 * 1024 * 1024              # bytes read from a text/code file
IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
              ".webp": "image/webp", ".bmp": "image/bmp", ".svg": "image/svg+xml"}
HTML_EXT = (".html", ".htm")
SUBTITLE_MAX_CHARS = 400
SUBTITLE_LINGER_SEC = 1.6               # engineering: the window stays up this long after the sentence (page fade-out)
CLOSED_FACT_SEC = 600.0                 # how long "Eray closed it himself" stays a fact she is told

_LOCK = threading.RLock()
_COND = threading.Condition(_LOCK)
_S: dict = {"rev": 0, "kind": "", "title": "", "text": "", "lang": "", "path": "", "url": "", "html": "",
            "shown_at": 0.0, "acks": set(), "closed": None, "sub_until": 0.0}

_TAG_RE = re.compile(r"\[[^\]\n]{1,80}\]")   # speech tags ([laugh] …): formatting, not meaning


# ---------------------------------------------------------------- what may be shown
def check_url(url: str) -> tuple[bool, str, str]:
    """(ok, detail, normalized). http(s) only, never this machine or a private network: a framed page must not be able
    to be Lucy's own origin (her API, her token), and "preview a web page" is for the open web."""
    raw = str(url or "").strip()
    if not raw:
        return False, "adres boş", ""
    if "://" not in raw and not raw.lower().startswith(("javascript:", "data:", "file:", "about:", "blob:")):
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises ValueError on a malformed port: refused below as unreadable
    except ValueError:
        return False, "adres okunamadı", ""
    if parts.scheme not in ("http", "https"):
        return False, f"yalnız http/https adresi gösterilir ({parts.scheme or 'şemasız'})", ""
    if not host:
        return False, "adreste alan adı yok", ""
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False, "bu bilgisayarın / yerel ağın adresleri gösterilmez", ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified
                           or ip.is_reserved or ip.is_multicast):
        return False, "bu bilgisayarın / yerel ağın adresleri gösterilmez", ""
    try:
        from core import api_auth

        if api_auth.is_own_address(host):
            return False, "bu bilgisayarın adresleri gösterilmez", ""
    except (ImportError, AttributeError, OSError, ValueError):
        _swallowed()
    return True, "", parts.geturl()


def _resolve_file(raw: str) -> tuple[Path | None, str]:
    """The file she named, resolved like her file tools do (`masaüstü/...` etc.); secrets and repo internals refused."""
    from tools import local

    p = local._resolve_path(raw)
    if local._is_protected_path(p):
        return None, "Güvenlik nedeniyle .env, veritabanı, anahtar ve depo iç dosyaları gösterilemez"
    if not p.is_file():
        return None, f"Dosya bulunamadı: {p}"
    return p, ""


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + f"\n\n[... kısaltıldı, toplam {len(text)} karakter]"


# ---------------------------------------------------------------- state
def show(kind: str, title: str = "", *, content: str = "", path: str = "", url: str = "", language: str = "") -> dict:
    """Put something beside her. Returns {"ok", "rev", "detail"}; nothing is stored when it is refused."""
    kind = str(kind or "").strip().lower()
    if kind not in KINDS:
        return {"ok": False, "detail": f"bilinmeyen tür «{kind}» (olanlar: {', '.join(KINDS)})"}
    title = " ".join(str(title or "").split())[:120]
    content = str(content or "")
    raw_path = str(path or "").strip()
    new = {"kind": kind, "title": title, "text": "", "lang": "", "path": "", "url": "", "html": ""}
    if kind in _TEXT_KINDS:
        text = content
        if not text.strip() and raw_path:
            try:
                p, why = _resolve_file(raw_path)
                if p is None:
                    return {"ok": False, "detail": why}
                if p.stat().st_size > MAX_READ:
                    return {"ok": False, "detail": f"Dosya çok büyük ({p.stat().st_size} B)"}
                text = p.read_text(encoding="utf-8", errors="replace")
                new["path"] = str(p)
                title = title or p.name
            except OSError as exc:
                return {"ok": False, "detail": f"dosya okunamadı: {exc}"}
        if not text.strip():
            return {"ok": False, "detail": "gösterilecek metin yok (content ya da path ver)"}
        new["text"] = _clip(text)
        new["lang"] = " ".join(str(language or "").split())[:24] if kind == "code" else ""
    elif kind == "image":
        if not raw_path:
            return {"ok": False, "detail": "resim için path ver"}
        try:
            p, why = _resolve_file(raw_path)
            if p is None:
                return {"ok": False, "detail": why}
            if p.suffix.lower() not in IMAGE_MIME:
                return {"ok": False, "detail": f"resim türü desteklenmiyor ({p.suffix or 'uzantısız'})"}
            if p.stat().st_size > MAX_IMAGE:
                return {"ok": False, "detail": f"Resim çok büyük ({p.stat().st_size} B)"}
        except OSError as exc:
            return {"ok": False, "detail": f"dosya okunamadı: {exc}"}
        new["path"] = str(p)
        title = title or p.name
    elif kind == "html":
        if content.strip():
            if len(content.encode("utf-8")) > MAX_HTML:
                return {"ok": False, "detail": "HTML çok büyük"}
            new["html"] = content
        elif raw_path:
            try:
                p, why = _resolve_file(raw_path)
                if p is None:
                    return {"ok": False, "detail": why}
                if p.suffix.lower() not in HTML_EXT:
                    return {"ok": False, "detail": f"HTML dosyası değil ({p.suffix or 'uzantısız'})"}
                if p.stat().st_size > MAX_HTML:
                    return {"ok": False, "detail": f"HTML çok büyük ({p.stat().st_size} B)"}
            except OSError as exc:
                return {"ok": False, "detail": f"dosya okunamadı: {exc}"}
            new["path"] = str(p)
            title = title or p.name
        else:
            return {"ok": False, "detail": "HTML için path (ya da content) ver"}
    else:   # url
        ok, why, norm = check_url(url or content or raw_path)
        if not ok:
            return {"ok": False, "detail": why}
        new["url"] = norm
        title = title or (urlsplit(norm).hostname or norm)
    new["title"] = title or {"markdown": "Not", "text": "Not", "code": "Kod"}.get(kind, kind)
    with _COND:
        _S["rev"] += 1
        _S.update(new)
        _S["shown_at"] = time.time()
        _S["acks"] = set()
        _S["closed"] = None
        rev = _S["rev"]
        _COND.notify_all()
    _emit()
    return {"ok": True, "rev": rev, "detail": ""}


def hide(source: str = "lucy") -> bool:
    """Take the surface away. True if something was shown."""
    with _COND:
        if not _S["kind"]:
            return False
        _S["closed"] = {"title": _S["title"], "kind": _S["kind"], "by": str(source or "lucy")[:12], "at": time.time()}
        _S.update(kind="", title="", text="", lang="", path="", url="", html="", shown_at=0.0)
        _S["rev"] += 1
        _S["acks"] = set()
        _COND.notify_all()
    _emit()
    return True


def visible() -> bool:
    return bool(_S["kind"])


def can_open() -> bool:
    """A file or a web address (not inline text) can be handed to its own app."""
    with _LOCK:
        return bool(_S["path"] or _S["url"])


def open_target() -> str:
    """What "open in its app" opens: exactly the file / address she chose ("" = nothing, or a program: never run)."""
    with _LOCK:
        target = _S["path"] or _S["url"]
    if not target:
        return ""
    try:
        from tools import apps

        if apps.executable_target(target):
            return ""
    except (ImportError, AttributeError, OSError, ValueError):
        _swallowed()
    return target


def public_state() -> dict:
    """What the pages render (never a file-system path: the page asks the content route for the file by `rev`)."""
    with _LOCK:
        kind = _S["kind"]
        out = {"visible": bool(kind), "rev": _S["rev"], "kind": kind, "title": _S["title"], "text": _S["text"],
               "lang": _S["lang"], "url": _S["url"], "can_open": bool(_S["path"] or _S["url"]),
               "name": Path(_S["path"]).name if _S["path"] else "", "subtitles": False}
        out["content_url"] = (f"/api/pc/stage/content?rev={_S['rev']}"
                              if kind == "image" or (kind == "html") else "")
    out["subtitles"] = subtitles_on()
    return out


def snapshot() -> dict:
    """Cheap, memory-only view for the desktop shell's tick (no disk, no config)."""
    with _LOCK:
        return {"visible": bool(_S["kind"]), "rev": _S["rev"],
                "sub_active": time.monotonic() < _S["sub_until"]}


def content_for(rev: int) -> tuple[str, object, str] | None:
    """The one file (or inline page) behind the CURRENT surface: ("file", Path, mime) | ("bytes", bytes, mime) | None.
    The client names only the rev; the path is Lucy's choice, checked again here (secrets / existence)."""
    with _LOCK:
        if int(rev) != _S["rev"] or _S["kind"] not in ("image", "html"):
            return None
        kind, path, html = _S["kind"], _S["path"], _S["html"]
    if kind == "html" and html:
        return "bytes", html.encode("utf-8"), "text/html; charset=utf-8"
    if not path:
        return None
    try:
        from tools import local

        p = Path(path)
        if local._is_protected_path(p) or not p.is_file():
            return None
    except (ImportError, OSError, ValueError):
        return None
    if kind == "image":
        mime = IMAGE_MIME.get(p.suffix.lower())
        return ("file", p, mime) if mime else None
    return "file", p, "text/html; charset=utf-8"


def report(view: str, rev: int, ok: bool = True) -> None:
    """A view says it rendered `rev` (ok) — the only proof the surface is on a screen."""
    with _COND:
        if int(rev) == _S["rev"] and ok:
            _S["acks"].add(str(view)[:40])
            _COND.notify_all()


def wait_shown(rev: int, timeout: float) -> bool:
    """Block (a worker thread) until a view reports `rev` or the time runs out."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    with _COND:
        while int(rev) == _S["rev"] and not _S["acks"]:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            _COND.wait(timeout=min(0.25, left))
        return int(rev) == _S["rev"] and bool(_S["acks"])


def fact_line(now: float | None = None) -> str:
    """What is beside her now, as a plain fact for her (Turkish; she words it)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        kind, title, at, closed = _S["kind"], _S["title"], _S["shown_at"], _S["closed"]
    parts = []
    if kind:
        ad = {"markdown": "metin", "text": "metin", "code": "kod", "image": "resim", "html": "HTML sayfası",
              "url": "web sayfası"}.get(kind, kind)
        parts.append(f"Yanında Eray'a gösterdiğin bir yüzey açık: «{title}» ({ad}), {_ago(t - at)} önce açtın. "
                     "Kaldırmak istersen show_beside action=hide.")
    elif closed and closed.get("by") == "eray" and t - float(closed.get("at") or 0) < CLOSED_FACT_SEC:
        parts.append(f"Yanındaki yüzeyi («{closed.get('title')}») Eray kendisi kapattı, {_ago(t - closed['at'])} önce.")
    try:
        if subtitles_on():
            parts.append("Konuşurken söylediğin cümleler altyazı olarak yanında görünüyor (Eray'ın isteği).")
    except (KeyError, ValueError, OSError):
        _swallowed()
    return " ".join(parts)


def _ago(sec: float) -> str:
    sec = max(0.0, float(sec))
    if sec < 90:
        return "birkaç saniye"
    if sec < 5400:
        return f"{int(round(sec / 60))} dk"
    return f"{sec / 3600:.1f} sa"


# ---------------------------------------------------------------- subtitles
def subtitles_on() -> bool:
    from core import config

    return bool(config.get("ui.subtitles"))


def set_subtitles(on: bool) -> dict:
    """Switch subtitles. `ok` only when the setting reads back as asked (an environment override can win)."""
    from core import config, preferences

    on = bool(on)
    saved = preferences.set("ui.subtitles", on)
    now_on = bool(config.get("ui.subtitles"))
    if not on:
        subtitle_clear()
    _emit()
    return {"ok": bool(saved) and now_on == on, "on": now_on, "source": config.source("ui.subtitles")}


def clean_subtitle(text: str) -> str:
    t = " ".join(_TAG_RE.sub(" ", str(text or "")).split())
    return t[:SUBTITLE_MAX_CHARS]


def subtitle(text: str, ms: float = 0.0) -> bool:
    """The speaker starts a sentence (`ms` = how long it plays). Sent to the pages only while subtitles are on."""
    try:
        if not subtitles_on():
            return False
    except (KeyError, ValueError, OSError, ImportError):
        return False
    t = clean_subtitle(text)
    if not t:
        return False
    ms = max(0.0, min(float(ms or 0.0), 120_000.0))
    with _LOCK:
        _S["sub_until"] = time.monotonic() + ms / 1000.0 + SUBTITLE_LINGER_SEC
    return _send({"type": "subtitle", "text": t, "ms": int(ms)})


def subtitle_clear() -> None:
    """Speech was cut (barge-in) or subtitles went off: the line goes now."""
    with _LOCK:
        was = _S["sub_until"] > 0.0
        _S["sub_until"] = 0.0
    if was:
        _send({"type": "subtitle", "text": "", "ms": 0})


# ---------------------------------------------------------------- broadcast
def _send(payload: dict) -> bool:
    try:
        import jarvis_bridge

        return bool(jarvis_bridge.send_ui_event(payload))
    except Exception:  # noqa: BLE001 — a missing/broken bridge (tests, early start) never breaks the tool or the speaker
        _swallowed()
        return False


def _emit() -> None:
    _send({"type": "stage", **public_state()})


def reset_for_tests() -> None:
    with _COND:
        _S.update({"rev": 0, "kind": "", "title": "", "text": "", "lang": "", "path": "", "url": "", "html": "",
                   "shown_at": 0.0, "acks": set(), "closed": None, "sub_until": 0.0})
