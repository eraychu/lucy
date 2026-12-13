"""Her own move library over HTTP (animation creation, slice S4): the editor page `/anim` and `/api/own-moves*`.

A router only: validating, compiling and storing are `core/mind/move_clip` and `core/mind/own_moves` (single authority);
playing on her body is `jarvis_bridge.send_action` (posture, body-off and the honest done-message stay where they are).

Access follows `server._lan_guard`: reads (GET) are open like the other read-only /api routes; every state-changing
request needs the verified API token (`server.TOKEN_REQUIRED_PREFIXES` lists this prefix; the router repeats the check
so a route mounted elsewhere is guarded too). The page `/anim` follows `/pc`: a static shell (`?code=` stores the key for
this browser, single use), the data routes carry the guard.

Author: a clip that arrives over HTTP is Eray's editor's: "eray" (out-of-range keys are clamped with a note) or, when the
body says `"author": "import"`, an import (strict: rejected, never clamped). Nothing here lets a body claim "lucy".
External input: a JSON body capped at the validator's file limit (+ slack for the wrapper), ids matched against the store's
id rule before anything touches the filesystem, `rev` a positive integer.

Bodies: `POST /api/own-moves[/validate]` take the lucyclip itself; `POST /api/own-moves` also takes a top-level
`"keep": true` (save the draft AND keep it). `validate` saves nothing.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from core import api_auth
from core.jarvis_log import swallowed as _swallowed
from core.mind import gesture_catalog, move_clip, own_moves

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "frontend" / "anim.html"
_GUIDE_FILES = {"pose_guide": "move_pose_guide.json", "limits": "move_limits.json", "rest_pose": "move_rest_pose.json"}
_guide_cache: dict = {}                                                 # static for the process: the files change only with code
BODY_SLACK = 1024           # room for the `keep` flag around a clip at the validator's own size limit
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


async def _guard(request: Request) -> None:
    if request.method.upper() not in _READ_METHODS and not api_auth.verified(
            request.headers.get(api_auth.HEADER), request.query_params.get("token")):
        raise HTTPException(status_code=401, detail="yetkisiz")


router = APIRouter()                                                    # the page
api = APIRouter(prefix="/api/own-moves", dependencies=[Depends(_guard)])


def _bad(detail: str, code: int = 400, **extra) -> JSONResponse:
    return JSONResponse({"ok": False, "detail": detail, **extra}, status_code=code)


def _max_body() -> int:
    try:
        return int(move_clip.limits()["global"]["max_file_bytes"]) + BODY_SLACK
    except (OSError, ValueError, KeyError, TypeError):
        _swallowed()
        return 64 * 1024 + BODY_SLACK


async def _body(request: Request) -> tuple[dict | None, JSONResponse | None]:
    """The JSON object of the request, read with a hard size cap -> (object, None) or (None, the refusal)."""
    cap = _max_body()
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > cap:
        return None, _bad("gövde çok büyük", 413)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > cap:
            return None, _bad("gövde çok büyük", 413)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        return None, _bad("geçersiz JSON")
    if not isinstance(data, dict):
        return None, _bad("gövde bir JSON nesnesi (klip) olmalı")
    return data, None


async def _body_optional(request: Request) -> tuple[dict | None, JSONResponse | None]:
    """Like `_body`, but an empty body is fine (-> None)."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) == 0:
        return None, None
    return await _body(request)


def _bad_id(cid: str) -> JSONResponse | None:
    if not move_clip.ID_RE.match(str(cid or "")):
        return _bad("geçersiz hareket adı (own_ ile başlamalı; küçük harf, rakam, alt çizgi)")
    return None


def _rev(request: Request) -> tuple[int | None, JSONResponse | None]:
    raw = request.query_params.get("rev")
    if raw is None or raw == "":
        return None, None
    if not raw.isdigit() or not 1 <= int(raw) <= 1_000_000:
        return None, _bad("rev pozitif bir tam sayı olmalı")
    return int(raw), None


def _author(clip: dict) -> str:
    """The HTTP path is Eray's editor: "eray", or "import" when the clip says so (never "lucy")."""
    return "import" if clip.get("author") == "import" else "eray"


def _split(data: dict) -> tuple[dict, bool]:
    clip = {k: v for k, v in data.items() if k != "keep"}
    return clip, data.get("keep") is True


def _resolve_rev(cid: str, rev: int | None) -> int | None:
    """No rev given: the latest kept revision, else the draft's (a move that was never kept)."""
    if rev is not None:
        return rev
    c = own_moves.get(cid) or own_moves.draft(cid)
    return int(c["rev"]) if c and isinstance(c.get("rev"), int) else None


@api.get("")
async def list_moves():
    return JSONResponse(await asyncio.to_thread(own_moves.list))


@api.post("/validate")
async def validate_clip(request: Request):
    data, err = await _body(request)
    if err is not None:
        return err
    clip, _keep = _split(data)

    def run() -> dict:
        res = move_clip.validate(clip, _author(clip))
        errors, compiled = list(res["errors"]), None
        if res["ok"]:
            try:
                compiled = move_clip.compile(res["clip"])
            except ValueError as e:
                errors.append(str(e))
        return {"ok": not errors, "clipped": res["clipped"], "errors": errors, "compiled": compiled,
                "clip": res["clip"] if not errors else None}

    try:
        return JSONResponse(await asyncio.to_thread(run))
    except OSError:
        _swallowed()
        return _bad("sınır dosyaları okunamadı (config/move_*.json)", 500)


@api.post("")
async def save_clip(request: Request):
    data, err = await _body(request)
    if err is not None:
        return err
    clip, keep = _split(data)

    def run() -> tuple[int, dict]:
        res = own_moves.save_draft(clip, _author(clip))
        out = {"ok": bool(res["ok"]), "id": (res.get("clip") or {}).get("id"), "rev": res.get("rev"),
               "kept": False, "clipped": res.get("clipped", []), "errors": list(res.get("errors", []))}
        if not res["ok"]:
            return 400, {**out, "detail": (out["errors"] or ["geçersiz klip"])[0]}
        if keep:
            kr = own_moves.keep(out["id"])
            out["kept"], out["errors"] = bool(kr["ok"]), list(kr.get("errors", []))
            out["rev"] = kr.get("rev") or out["rev"]
            if not kr["ok"]:
                return 400, {**out, "ok": False, "saved": True, "detail": (out["errors"] or ["saklanamadı"])[0]}
        return 200, out

    try:
        code, out = await asyncio.to_thread(run)
    except OSError:
        _swallowed()
        return _bad("hareket kütüphanesi yazılamadı", 500)
    return JSONResponse(out, status_code=code)


def _read_json(name: str) -> dict:
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


def _build_guide() -> dict:
    out = {key: _read_json(name) for key, name in _GUIDE_FILES.items()}
    clips = (gesture_catalog.raw_catalog().get("clips") or {})
    out["catalog"] = {str(k): {"short": str(v.get("short", "")), "does": str(v.get("does", "")), "duration": v.get("duration")}
                      for k, v in clips.items() if isinstance(v, dict)}
    return out


@api.get("/guide")
async def guide():
    """What the editor needs to write a valid clip: pose guide, limits, rest pose and the pak gestures' short descriptions."""
    if "v" not in _guide_cache:
        try:
            _guide_cache["v"] = await asyncio.to_thread(_build_guide)
        except (OSError, ValueError):
            _swallowed()
            return _bad("rehber dosyaları okunamadı (config/move_*.json)", 500)
    return JSONResponse(_guide_cache["v"])


@api.get("/trash")
async def trash():
    """Deleted moves (rows like the list: ids and titles, restorable via POST /{id}/restore)."""
    return JSONResponse(await asyncio.to_thread(own_moves.trash_list))


@api.get("/{cid}")
async def get_clip(cid: str, request: Request):
    bad = _bad_id(cid)
    if bad is not None:
        return bad
    rev, err = _rev(request)
    if err is not None:
        return err

    want_draft = request.query_params.get("draft") in ("1", "true")

    def run() -> dict | None:
        if want_draft and own_moves.draft(cid) is not None:     # the newer, not yet kept version of a kept move
            return own_moves.draft(cid)
        return own_moves.get(cid, rev) if rev is not None else (own_moves.get(cid) or own_moves.draft(cid))

    clip = await asyncio.to_thread(run)
    return JSONResponse(clip) if clip is not None else _bad("böyle bir hareket yok", 404)


@api.get("/{cid}/compiled")
async def get_compiled(cid: str, request: Request):
    bad = _bad_id(cid)
    if bad is not None:
        return bad
    rev, err = _rev(request)
    if err is not None:
        return err
    comp = await asyncio.to_thread(lambda: own_moves.compiled(cid, _resolve_rev(cid, rev)))
    return JSONResponse(comp) if comp is not None else _bad("böyle bir hareket (ya da revizyon) yok", 404)


@api.delete("/{cid}")
async def delete_clip(cid: str):
    bad = _bad_id(cid)
    if bad is not None:
        return bad

    def run() -> tuple[int, dict]:
        if own_moves.get(cid) is None and own_moves.draft(cid) is None:
            return 404, {"ok": False, "detail": "böyle bir hareket yok"}
        res = own_moves.delete(cid)
        return (200, {"ok": True, "id": cid}) if res["ok"] else (400, {"ok": False, "detail": res["errors"][0], **res})

    code, out = await asyncio.to_thread(run)
    return JSONResponse(out, status_code=code)


@api.post("/{cid}/restore")
async def restore_clip(cid: str):
    bad = _bad_id(cid)
    if bad is not None:
        return bad
    res = await asyncio.to_thread(own_moves.restore, cid)
    if res["ok"]:
        return JSONResponse({"ok": True, "id": cid})
    return _bad((res.get("errors") or ["geri getirilemedi"])[0], 400, errors=res.get("errors", []))


@api.post("/{cid}/play")
async def play_clip(cid: str, request: Request):
    """Plays the move on her body as Eray's own command (`send_action(source="user")`: the posture and body-off rules apply
    as for any gesture). `?rev=<n>` plays that revision (a draft too: the editor's "Lucy'de oynat")."""
    bad = _bad_id(cid)
    if bad is not None:
        return bad
    rev, err = _rev(request)
    if err is not None:
        return err
    if rev is None:                                                     # the editor sends {"rev": n} as a JSON body
        data, err = await _body_optional(request)
        if err is not None:
            return err
        raw = (data or {}).get("rev")
        if raw is not None:
            if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= 1_000_000:
                return _bad("rev pozitif bir tam sayı olmalı")
            rev = raw

    def run() -> tuple[int, dict]:
        if own_moves.get(cid, rev) is None and own_moves.draft(cid) is None:
            return 404, {"ok": False, "detail": "böyle bir hareket yok"}
        import jarvis_bridge

        res = jarvis_bridge.send_action(cid, {"rev": rev} if rev is not None else {}, source="user")
        out = {"ok": bool(res), "id": cid, "rev": rev, "reason": getattr(res, "reason", "")}
        return (200, out) if res else (409, {**out, "detail": out["reason"] or "beden hareketi almadı"})

    code, out = await asyncio.to_thread(run)
    return JSONResponse(out, status_code=code)


@router.get("/anim")
async def anim_page(request: Request):
    """The editor page (a static shell; `?code=` stores the API key for this browser exactly like `/pc?code=`)."""
    try:
        html = PAGE.read_text(encoding="utf-8")
    except OSError:
        return HTMLResponse("<h1>anim.html bulunamadı</h1>", status_code=404)
    if api_auth.redeem_open_code(request.query_params.get("code")):
        inject = '<script>try{localStorage.setItem("jarvis_token",' + json.dumps(api_auth.token()) + ')}catch(e){}</script>'
        html = html.replace("<head>", "<head>" + inject, 1) if "<head>" in html else inject + html
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    return HTMLResponse(html)


router.include_router(api)
