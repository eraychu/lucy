"""HTTP side of the stage (core/stage): the routes the pages use. All under `/api/pc/`, so the server's guard applies
(`server._guard_reason`): any request must be local or carry the API token, and everything that CHANGES something
(close, open-in-app, the rendered-ack) needs the verified token like every `/api/pc/` write.

There is no path or URL parameter anywhere: the file served is the one Lucy chose (`stage.content_for(rev)`), named
only by the surface's `rev`; a stale rev is a 404. Served pages cannot act as Lucy's origin (CSP sandbox, no
same-origin), so an HTML page she made has no reach to her API, token or parent page."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, StrictBool

from core import stage

router = APIRouter(prefix="/api/pc/stage")

HTML_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "img-src data: blob:; connect-src 'none'; form-action 'none'")
_NO_SNIFF ={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


class _Ack(BaseModel):
    rev: int
    view: str = ""
    ok: StrictBool = True


@router.get("")
async def stage_state():
    return JSONResponse(stage.public_state(), headers={"Cache-Control": "no-store"})


@router.get("/content")
async def stage_content(rev: int):
    got = stage.content_for(rev)
    if got is None:
        return JSONResponse({"status": "error", "error": "yok"}, status_code=404)
    kind, data, mime = got
    # `sandbox` (no allow-same-origin): the page is an opaque origin even when opened directly; scripts of an HTML page
    # she made run (it is hers) but cannot reach anything of Lucy's.
    # Her own HTML may run inline script/style and show data:/blob: images, but has no network at all (fetch, XHR,
    # WebSocket, images/fonts/frames from anywhere, form posts): nothing it holds can leave the page.
    csp = HTML_CSP if mime.startswith("text/html") else "sandbox"
    headers = {**_NO_SNIFF, "Content-Security-Policy": csp}
    if kind == "bytes":
        return Response(content=data, media_type=mime, headers=headers)
    return FileResponse(str(data), media_type=mime, headers=headers)


@router.post("/close")
async def stage_close():
    return JSONResponse({"ok": True, "was_open": stage.hide("eray")})


@router.post("/open")
async def stage_open():
    """Hand exactly what is shown (its file or address) to its own app — Eray's click; nothing from the request is used."""
    target = stage.open_target()
    if not target:
        return JSONResponse({"ok": False, "detail": "açılacak bir dosya ya da adres yok"})

    def _run() -> str:
        from tools import local

        return local.open_target(target)

    res = await asyncio.to_thread(_run)
    return JSONResponse({"ok": not str(res).startswith(("HATA", "AÇMA HATASI", "TARAYICI AÇMA HATASI", "DOĞRULANAMADI")),
                         "detail": str(res)[:300]})


@router.post("/ack")
async def stage_ack(body: _Ack):
    """A view says it rendered this rev (or that rendering failed)."""
    stage.report(body.view or "page", body.rev, body.ok)
    return JSONResponse({"ok": True})
