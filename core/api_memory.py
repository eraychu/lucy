"""Eray's memory page: `GET /memory` (the page) and `/api/admin/memory/*` (what she remembers, search, correct, withdraw,
undo). A router only: every change goes through `memory.curation`, which uses the memory modules' own functions.

Access: the page itself is a static shell with no data. EVERY API route needs the API token proven by the request
(header `X-Jarvis-Token` or `?token=`) — from any address, this PC included: "it comes from this PC" proves nothing (Lucy's
own tools run here; `core/secret_guard` also keeps her tool surface off `/api/admin`). The dependency is on the router,
so a route added later is guarded too; `server._lan_guard` adds the Host/Origin checks on top.

External input here: query strings (`kind`, `q`, `limit`, `offset`) and small JSON bodies. Both are bounded: kind is
checked against the fixed set, `q` is cut to 200 characters, `limit` is clamped, ids are matched against a strict
pattern, a body over `MAX_BODY` is refused while it streams in, text is bounded by `curation.MAX_TEXT`.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from core import api_auth
from core.jarvis_log import swallowed as _swallowed

MAX_BODY = 16 * 1024      # engineering: one id + one corrected text
MAX_QUERY = 200
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
PAGE = Path(__file__).resolve().parent.parent / "frontend" / "memory.html"


async def require_token(request: Request) -> None:
    if not api_auth.verified(request.headers.get(api_auth.HEADER), request.query_params.get("token")):
        raise HTTPException(status_code=401, detail="yetkisiz")


router = APIRouter()                                        # the page (no data)
api = APIRouter(prefix="/api/admin/memory", dependencies=[Depends(require_token)])


@router.get("/memory")
async def memory_page():
    try:
        html = PAGE.read_text(encoding="utf-8")
    except OSError:
        return HTMLResponse("<h1>memory.html bulunamadı</h1>", status_code=404)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _bad(detail: str, code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "detail": detail}, status_code=code)


async def _body(request: Request) -> dict | None:
    """The JSON object of the request, read with a hard size cap (None = refuse as 400/413 by the caller)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY:
        return None
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            return None
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _kind(v) -> str | None:
    from memory import curation

    return v if isinstance(v, str) and v in curation.KINDS else None


def _ident(v) -> str | None:
    return str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) and _ID_RE.match(str(v)) else None


async def _call(fn, *args, **kw):
    """Run a curation function off the event loop; a refusal is the user's plain message, anything else a generic one."""
    from memory import curation

    try:
        return JSONResponse({"ok": True, **(await asyncio.to_thread(fn, *args, **kw))})
    except curation.CurationError as exc:
        return _bad(str(exc), 409)
    except Exception:  # noqa: BLE001 — never put an exception text (paths, SQL) on the page
        _swallowed()
        return _bad("Bellek şu an okunamadı ya da yazılamadı.", 500)


@api.get("")
async def memory_list(kind: str = "", q: str = "", limit: int = 200, offset: int = 0):
    from memory import curation

    if kind and _kind(kind) is None:
        return _bad("Bilinmeyen tür.")
    res = await _call(curation.list_items, kind, q[:MAX_QUERY], max(1, min(int(limit), 500)), max(0, int(offset)))
    if res.status_code == 200:
        body = json.loads(res.body)
        body["kinds"] = curation.kinds_info(body.get("counts"))
        return JSONResponse(body)
    return res


@api.get("/changes")
async def memory_changes(limit: int = 40):
    from memory import curation

    return JSONResponse({"ok": True, "changes": await asyncio.to_thread(curation.changes, max(1, min(int(limit), 200)))})


@api.post("/delete")
async def memory_delete(request: Request):
    from memory import curation

    body = await _body(request)
    kind, ident = (_kind(body.get("kind")), _ident(body.get("id"))) if body is not None else (None, None)
    if not kind or not ident:
        return _bad("Tür ve numara gerekli.")
    return await _call(curation.delete, kind, ident)


@api.post("/edit")
async def memory_edit(request: Request):
    from memory import curation

    body = await _body(request)
    kind, ident = (_kind(body.get("kind")), _ident(body.get("id"))) if body is not None else (None, None)
    if not kind or not ident or not isinstance(body.get("text"), str):
        return _bad("Tür, numara ve metin gerekli.")
    title = body.get("title")
    if title is not None and (not isinstance(title, str) or len(title) > 200):
        return _bad("Başlık geçersiz.")
    return await _call(curation.edit, kind, ident, body["text"], title or None)


@api.post("/undo")
async def memory_undo(request: Request):
    from memory import curation

    body = await _body(request)
    change = body.get("change") if body is not None else None
    if isinstance(change, bool) or not isinstance(change, (int, str)) or not str(change).isdigit():
        return _bad("Değişiklik numarası gerekli.")
    return await _call(curation.undo, change)


router.include_router(api)
