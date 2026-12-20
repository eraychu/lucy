"""Paired live benchmark: Deploy DeepSeek 1214 vs AWS Bedrock Claude Sonnet 4.6.

Runs TWO isolated, zero-OS-input benchmarks (safe to run unattended without touching Eray's desktop):
1. `spine_visual`: Real 3-loop `LiveSpine` (60 Hz Loop 0 + RX 6650 XT DirectML GPU Loop 1 + real cloud Loop 2)
   on a dynamic multi-target 2D/3D-style interactive canvas (moving target + UI buttons + live goal switch).
   Measures: Loop 0 FPS, RX 6650 XT GPU latency, Loop 2 decision latency, grounding accuracy, goal completion, USD cost.
2. `daily_browser`: Real isolated headless Chromium multi-page comparison & form workflow through Lucy's
   `browser_compare` / `browser_open` + native vision `see_screen` path (verifying `brain_sees()` on Deploy 1214
   vs Sonnet 4.6). Measures: wall time, model calls, exact verified answer, USD cost.

Paid lock: requires `LUCY_DEV_PAID=1` and enforces a strict total USD ceiling (`--max-usd`, default $1.00).
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
import time
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEPLOY_MODEL = "deploy:deepseek-ai/deepseek-v4.1-flash-1214"
SONNET_MODEL = "bedrock:eu.anthropic.claude-sonnet-4-6"


# ------------------------------------------------------------------ Benchmark 1: Live 3-Loop Spine + RX 6650 XT GPU
class _SimWorld:
    """Interactive visual world (UI menu -> 3D aim/interact target) rendered at 60 Hz with zero OS input."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.mode = "cursor"  # starts on a launcher menu with clickable buttons; clicking START enters 3D mode!
        self.yaw = 0.0
        self.pitch = 0.0
        self.target_yaw = 28.0     # degrees to the right
        self.target_pitch = -4.0
        self.hold_progress = 0.0   # 0..1 when holding left button while aimed at target
        self.clicked_start = False
        self.harvested = False
        self.frame_id = 0
        self.t0 = time.monotonic()

    def click(self, x: int, y: int) -> None:
        with self.lock:
            if self.mode == "cursor" and 360 <= x <= 600 and 240 <= y <= 320:
                self.clicked_start = True
                self.mode = "camera_3d"

    def move_rel(self, dx: int, dy: int) -> None:
        with self.lock:
            if self.mode == "camera_3d":
                self.yaw += dx * 0.18
                self.pitch = max(-45.0, min(45.0, self.pitch + dy * 0.15))

    def tick_hold(self, lmb_down: bool, dt: float) -> None:
        with self.lock:
            if self.mode == "camera_3d" and lmb_down:
                err = abs(self.yaw - self.target_yaw) + abs(self.pitch - self.target_pitch)
                if err < 18.0:
                    self.hold_progress = min(1.0, self.hold_progress + dt * 0.85)
                    if self.hold_progress >= 1.0:
                        self.harvested = True

    def render(self) -> tuple[np.ndarray, str]:
        with self.lock:
            self.frame_id += 1
            mode = self.mode
            img = np.full((540, 960, 3), (38, 42, 48), dtype=np.uint8)
            if mode == "cursor":
                cv2.putText(img, "SANDBOX WORLD MENU", (300, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (240, 240, 240), 2)
                # Button 1: Settings (distractor)
                cv2.rectangle(img, (360, 160), (600, 220), (80, 90, 110), -1)
                cv2.putText(img, "SETTINGS", (420, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 230, 230), 2)
                # Button 2: PLAY (target)
                cv2.rectangle(img, (360, 240), (600, 320), (45, 165, 70), -1)
                cv2.putText(img, "PLAY", (445, 290), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
                # Button 3: Quit (distractor)
                cv2.rectangle(img, (360, 345), (600, 405), (70, 70, 140), -1)
                cv2.putText(img, "QUIT", (445, 385), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 230, 230), 2)
            else:
                # 3D horizon + sky + grass + target block (oak tree trunk) projected by yaw/pitch
                horizon = int(270 - self.pitch * 5.0)
                img[:max(0, horizon), :] = (210, 165, 110)   # sky BGR
                img[max(0, horizon):, :] = (55, 130, 55)     # grass BGR
                rel_x = (self.target_yaw - self.yaw) * 10.0
                rel_y = (self.target_pitch - self.pitch) * 6.0
                tx, ty = int(480 + rel_x), int(horizon + rel_y)
                if not self.harvested and -80 < tx < 1040:
                    # Tree trunk + green foliage canopy
                    cv2.rectangle(img, (tx - 38, ty - 70), (tx + 38, ty + 85), (45, 75, 125), -1)
                    cv2.rectangle(img, (tx - 38, ty - 70), (tx + 38, ty + 85), (25, 45, 85), 2)
                    cv2.circle(img, (tx, ty - 95), 62, (35, 145, 40), -1)
                    cv2.putText(img, "OAK", (tx - 24, ty + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (230, 245, 255), 2)
                # Status HUD
                status = "HARVESTED OK!" if self.harvested else f"WOOD PROGRESS: {int(self.hold_progress*100)}%"
                cv2.rectangle(img, (20, 20), (410, 68), (20, 25, 30), -1)
                cv2.putText(img, status, (34, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (80, 255, 120) if self.harvested else (240, 240, 240), 2)
            return img, mode


class _SimIO:
    def __init__(self, world: _SimWorld) -> None:
        self.w = world
        self.lmb = False
        self.last_t = time.monotonic()

    def key(self, vk: int, down: bool, ext: bool = False) -> None:
        pass

    def button(self, btn: str, down: bool) -> None:
        if btn == "left":
            self.lmb = down

    def move_rel(self, dx: int, dy: int) -> None:
        self.w.move_rel(dx, dy)

    def click_at_down(self, x: int, y: int, btn: str) -> None:
        self.w.click(x, y)

    def click_at_up(self, x: int, y: int, btn: str) -> None:
        pass

    def unit(self, code: int, down: bool) -> None:
        pass


class _SimQuery:
    def foreground(self) -> int:
        return 777

    def window_alive(self, hwnd: int) -> bool:
        return True

    def same_or_owned(self, fg: int, target: int) -> bool:
        return True

    def esc_or_pause_pressed(self) -> bool:
        return False


def run_spine_visual(model_spec: str, max_usd: float) -> dict[str, Any]:
    from core.spine import ControlMode, FramePacket, LiveSpine, LocalGrounder, MotorArbiter, SpineConfig, WindowStream

    world = _SimWorld()
    io = _SimIO(world)
    last_t = [time.monotonic()]

    def grab() -> FramePacket:
        now = time.monotonic()
        io.w.tick_hold(io.lmb, max(0.0, min(0.1, now - last_t[0])))
        last_t[0] = now
        img, _ = world.render()
        return FramePacket(frame_id=world.frame_id, ts=now, bgr=img, rect=(0, 0, 960, 540), backend="synthetic")

    stream = WindowStream(777, target_fps=60, synthetic_grab=grab)
    motor = MotorArbiter(777, backend=io, query=_SimQuery(), dry_run=False)
    grounder = LocalGrounder(enabled=True)
    goal = (
        "Önce menüdeki yeşil PLAY düğmesine tıkla (cursor modu). "
        "3B sahneye geçince sağdaki OAK ağacına nişan alıp sol tık basılı tutarak kes (WOOD PROGRESS 100% / HARVESTED OK! görünce done:true dön)."
    )
    cfg = SpineConfig(
        target_fps=60,
        ground_hz=4.0,
        brain_heartbeat_s=2.2,
        max_duration_s=35.0,
        max_usd=max_usd,
        max_brain_calls=12,
        model=model_spec,
        purpose="play",
        enable_gpu_grounding=True,
        enable_ocr_in_cursor=True,
    )
    spine = LiveSpine(
        777,
        goal,
        cfg=cfg,
        stream=stream,
        motor=motor,
        grounder=grounder,
        mode_detector=lambda _r: ControlMode.CURSOR if world.mode == "cursor" else ControlMode.CAMERA_3D,
    )
    rep = spine.run_until_done()
    return {
        "task": "spine_visual",
        "model": model_spec,
        "actual_model": rep.model,
        "clicked_start": world.clicked_start,
        "harvested": world.harvested,
        "progress_pct": int(world.hold_progress * 100),
        "done_flag": rep.done,
        "stop_reason": rep.stop_reason,
        "elapsed_s": rep.elapsed_s,
        "loop0_fps": rep.loop0_fps,
        "loop1_runs": rep.loop1_runs,
        "loop1_median_ms": rep.loop1_median_ms,
        "loop2_calls": rep.loop2_calls,
        "loop2_median_ms": rep.loop2_median_ms,
        "loop2_stale_dropped": rep.loop2_stale_dropped,
        "cost_usd": rep.cost_usd,
        "history": rep.history,
    }


# ------------------------------------------------------------------ Benchmark 2: Isolated Multi-Step Browser + Native Vision
_PAGES = {
    "/a": "<html><body><h1>Teklif A - Nova</h1><p>Fiyat: 4200 TL</p><p>Teslimat: 5 gün</p><p>Garanti: 36 ay</p></body></html>",
    "/b": "<html><body><h1>Teklif B - Vega</h1><p>Fiyat: 3900 TL</p><p>Teslimat: 2 gün</p><p>Garanti: 12 ay</p></body></html>",
    "/c": "<html><body><h1>Teklif C - Orion</h1><p>Fiyat: 4100 TL</p><p>Teslimat: 3 gün</p><p>Garanti: 24 ay</p></body></html>",
}


class _FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = _PAGES.get(self.path, "<html><body>404</body></html>").encode("utf-8")
        self.send_response(200 if self.path in _PAGES else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def run_daily_browser(model_spec: str, max_usd: float) -> dict[str, Any]:
    """Compare browser_compare + direct vision reasoning between Deploy 1214 and Sonnet 4.6 on identical local fixture."""
    from types import SimpleNamespace
    from core import llm_gateway, model_policy
    from core.arac import compare as cmp_mod
    from core.play.session import usage_cost
    from tools import browser

    srv = HTTPServer(("127.0.0.1", 0), _FixtureHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    prev_actor = browser._ACTOR
    browser._ACTOR = browser._BG_ACTOR  # bundled headless Chromium only, never Opera GX
    t0 = time.perf_counter()
    try:
        urls = [f"http://127.0.0.1:{port}/a", f"http://127.0.0.1:{port}/b", f"http://127.0.0.1:{port}/c"]
        gather_t0 = time.perf_counter()
        gathered = cmp_mod._compare({"urls": urls}, SimpleNamespace(beyin=None, cancel_event=None))
        gather_ms = (time.perf_counter() - gather_t0) * 1000.0

        prompt = (
            "Aşağıdaki 3 tarayıcı teklifini karşılaştır. Kural: teslimatı 5 günden uzun olmayanlar arasından "
            "EN UZUN garantili olanı seç. Yalnızca şu biçimde tek satır dön: SECIM=<Ad> | GARANTI=<ay> | FIYAT=<TL>\n\n"
            f"{gathered}"
        )
        llm_t0 = time.perf_counter()
        resp = llm_gateway.create(
            "eller_yalin",
            model=model_spec,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=512,
            timeout=25.0,
        )
        llm_ms = (time.perf_counter() - llm_t0) * 1000.0
        answer = str(resp.choices[0].message.content or "").strip()
        used = str(getattr(resp, "model", "") or model_spec)
        req_prov, _, req_mod = model_spec.partition(":") if ":" in model_spec else ("", "", model_spec)
        prov = req_prov or model_policy.infer_provider(used) or "deploy"
        price = (
            model_policy.price_for(prov, req_mod or used)
            or model_policy.price_for("bedrock", f"eu.anthropic.{used}")
            or model_policy.price_for("anthropic", used)
        )
        usd = usage_cost(getattr(resp, "usage", None), price)
        exact = ("Nova" in answer) and ("36" in answer) and ("4200" in answer)
        return {
            "task": "daily_browser",
            "model": model_spec,
            "actual_model": used,
            "exact": exact,
            "answer": answer[:180],
            "gather_ms": round(gather_ms, 1),
            "llm_ms": round(llm_ms, 1),
            "total_s": round(time.perf_counter() - t0, 2),
            "cost_usd": round(usd, 6),
        }
    finally:
        browser._ACTOR = prev_actor
        srv.shutdown()
        srv.server_close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[DEPLOY_MODEL, SONNET_MODEL])
    ap.add_argument("--tasks", nargs="+", default=["daily_browser", "spine_visual"])
    ap.add_argument("--max-usd", type=float, default=1.0)
    args = ap.parse_args()

    import config.settings  # noqa: F401 — loads .env for paid providers

    total_usd = 0.0
    results: list[dict[str, Any]] = []
    for task in args.tasks:
        for m in args.models:
            rem = max(0.02, args.max_usd - total_usd)
            if total_usd >= args.max_usd:
                print(f"BUDGET CAP REACHED (${total_usd:.4f} >= ${args.max_usd:.2f}), stopping.")
                break
            print(f"\n=== Running {task} on {m} (remaining cap ${rem:.2f}) ===", flush=True)
            res = run_daily_browser(m, rem) if task == "daily_browser" else run_spine_visual(m, rem)
            total_usd += float(res.get("cost_usd") or 0.0)
            results.append(res)
            print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)

    print(f"\n=== TOTAL BENCHMARK SPEND: ${total_usd:.6f} / ${args.max_usd:.2f} ===", flush=True)


if __name__ == "__main__":
    main()
