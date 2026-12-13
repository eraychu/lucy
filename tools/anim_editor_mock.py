#!/usr/bin/env python
"""Throw-away dev/test server for the animation editor page (`frontend/anim.html`).

NOT Lucy: it serves `frontend/` under /static, `/model.vrm` and `/anim`, and implements the own-moves HTTP contract
(`ANIM_DESIGN.md`) by calling the real `core.mind.move_clip` / `core.mind.own_moves` against a private data root
(`JARVIS_DATA_ROOT` is set to a temp folder BEFORE the core modules are imported; the real data is never touched).
It never binds 8765. Used by `tools/anim_editor_probe.py`; run by hand with `python tools/anim_editor_mock.py --port 8799`.

Test switches (POST): /__mock/play_ok {"ok": bool}, /__mock/fail {"on": bool} (list endpoint answers 500),
/__mock/guide {"on": bool} (serve / withhold /api/own-moves/guide).
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _mount_real(app, sw):
    """--real-router: the REAL `core.api_own_moves` router (page + /api/own-moves*) on this tiny app. Only the token guard is
    overridden (auth is covered by tests/own_moves_api_test.py) and the body bridge is a fake that refuses/accepts per the
    play_ok switch with the real refusal shape (falsy result carrying `.reason`). guide/fail switches work as middleware."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    import jarvis_bridge
    from core import api_own_moves

    class _Res:
        def __init__(self, ok, reason=""):
            self.ok, self.reason = ok, reason

        def __bool__(self):
            return self.ok

    jarvis_bridge.send_action = lambda *_a, **_k: _Res(True) if sw["play_ok"] else _Res(False, "Lucy şu an çalışmıyor (beden kapalı).")
    app.include_router(api_own_moves.router)
    app.dependency_overrides[api_own_moves._guard] = lambda: None   # noqa: SLF001

    async def seed_lucy(request: Request):
        """Test-only: seed + keep a clip authored as "lucy" straight into the store (HTTP can never claim that author)."""
        from core.mind import own_moves

        clip = await request.json()
        res = own_moves.save_draft({k: v for k, v in clip.items() if k != "keep"}, "lucy")
        kr = own_moves.keep(res["clip"]["id"]) if res["ok"] else {"ok": False}
        return {"ok": bool(res["ok"]) and bool(kr["ok"]), "kept": bool(kr["ok"]), "id": (res.get("clip") or {}).get("id"),
                "errors": res["errors"]}

    sw["seed"] = seed_lucy

    @app.middleware("http")
    async def switches(request, call_next):
        if request.url.path == "/api/own-moves/guide" and not sw["guide"]:
            return JSONResponse({"error": "no guide"}, status_code=404)
        if request.url.path == "/api/own-moves" and request.method == "GET" and sw["fail"]:
            return JSONResponse({"error": "boom"}, status_code=500)
        return await call_next(request)

    return app


def build_app(data_root: Path, frontend: Path, model: Path, real: bool = False):
    os.environ["JARVIS_DATA_ROOT"] = str(data_root)   # must precede the core imports (isolated stores)
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles

    from core.mind import move_clip, own_moves

    sw = {"play_ok": False, "fail": False, "guide": True}
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=str(frontend)), name="static")

    @app.get("/model.vrm")
    async def vrm():
        return FileResponse(str(model), media_type="application/octet-stream")

    @app.post("/__mock/{what}")
    async def switch(what: str, request: Request):
        if what == "seed_lucy" and "seed" in sw:                       # real-router mode: see `_mount_real`
            return await sw["seed"](request)
        body = await request.json()
        sw[{"play_ok": "play_ok", "fail": "fail", "guide": "guide"}[what]] = bool(body.get("ok", body.get("on")))
        return {"ok": True, **sw}

    if real:
        return _mount_real(app, sw)

    @app.get("/anim")
    async def anim():
        return HTMLResponse((frontend / "anim.html").read_text(encoding="utf-8"))

    @app.get("/api/own-moves")
    async def lst():
        if sw["fail"]:
            return JSONResponse({"error": "boom"}, status_code=500)
        return JSONResponse(own_moves.list())

    @app.get("/api/own-moves/trash")
    async def trash():
        out = []
        for d in sorted((own_moves.root() / "_trash").glob("own_*__*")):
            f = next(iter(sorted(d.glob("own_*.json"))), None) or d / "_draft.json"
            c = own_moves._read(f)   # noqa: SLF001 — mock only
            if c:
                out.append(own_moves._row(c, f.name != "_draft.json", False))   # noqa: SLF001
        return JSONResponse(out)

    @app.get("/api/own-moves/guide")
    async def guide():
        if not sw["guide"]:
            return JSONResponse({"error": "no guide"}, status_code=404)
        cfg = ROOT / "config"
        rd = lambda n: json.loads((cfg / n).read_text(encoding="utf-8"))   # noqa: E731
        cat = rd("gesture_catalog.json").get("clips", {})
        return JSONResponse({"pose_guide": rd("move_pose_guide.json"), "limits": rd("move_limits.json"),
                             "rest_pose": rd("move_rest_pose.json"),
                             "catalog": {k: {"short": v.get("short", ""), "does": v.get("does", ""),
                                             "duration": v.get("duration")} for k, v in cat.items()}})

    @app.post("/api/own-moves/validate")
    async def validate(request: Request):
        clip = await request.json()
        res = move_clip.validate(clip, (clip or {}).get("author", "eray") if isinstance(clip, dict) else "eray")
        compiled = None
        if res["ok"]:
            c = dict(res["clip"])
            c["rev"] = c.get("rev") or 1
            compiled = move_clip.compile(c)
        return JSONResponse({"ok": res["ok"], "clipped": res["clipped"], "errors": res["errors"], "compiled": compiled,
                             "clip": res["clip"] if res["ok"] else None})

    @app.post("/api/own-moves")
    async def save(request: Request):
        body = await request.json()
        keep = bool(body.get("keep")) if isinstance(body, dict) else False
        clip = body.get("clip") if isinstance(body, dict) and isinstance(body.get("clip"), dict) else \
            {k: v for k, v in (body or {}).items() if k != "keep"}
        res = own_moves.save_draft(clip, clip.get("author", "eray"))
        out = {"ok": res["ok"], "rev": res["rev"], "clipped": res["clipped"], "errors": res["errors"], "kept": False}
        if res["ok"] and keep:
            k = own_moves.keep(clip["id"])
            out.update(ok=k["ok"], kept=k["ok"], rev=k["rev"] or res["rev"], errors=k["errors"])
        return JSONResponse(out)

    @app.get("/api/own-moves/{cid}/compiled")
    async def compiled(cid: str, rev: int | None = None):
        c = own_moves.compiled(cid, rev)
        return JSONResponse(c) if c else JSONResponse({"error": "yok"}, status_code=404)

    @app.get("/api/own-moves/{cid}")
    async def get_one(cid: str, rev: int | None = None, draft: int = 0):
        c = (own_moves.draft(cid) if draft else None) or own_moves.get(cid, rev) or own_moves.draft(cid)
        return JSONResponse(c) if c else JSONResponse({"error": "yok"}, status_code=404)

    @app.delete("/api/own-moves/{cid}")
    async def delete(cid: str):
        return JSONResponse(own_moves.delete(cid))

    @app.post("/api/own-moves/{cid}/restore")
    async def restore(cid: str):
        return JSONResponse(own_moves.restore(cid))

    @app.post("/api/own-moves/{cid}/play")
    async def play(cid: str):
        if not sw["play_ok"]:
            return JSONResponse({"ok": False, "reason": "Lucy şu an çalışmıyor (beden kapalı)."}, status_code=409)
        return JSONResponse({"ok": True, "id": cid})

    return app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--data-root", default="")
    ap.add_argument("--model", default="")
    ap.add_argument("--real-router", action="store_true", help="serve the real core.api_own_moves router instead of the mock routes")
    args = ap.parse_args(argv)
    if args.port == 8765:
        print("port 8765 is Lucy's", file=sys.stderr)
        return 2
    from tools.anim_probe import default_model

    model = Path(args.model) if args.model else default_model(ROOT)
    data_root = Path(args.data_root) if args.data_root else Path(tempfile.mkdtemp(prefix="anim_mock_"))
    import uvicorn

    app = build_app(data_root, ROOT / "frontend", model, real=args.real_router)
    print(f"anim mock on http://127.0.0.1:{args.port}/anim  (data root {data_root})", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
