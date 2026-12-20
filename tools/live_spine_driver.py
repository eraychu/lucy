"""CLI driver for running or inspecting `core/spine` on a live Windows window (desktop app or game).

Safety:
- Requires explicit `--run` to send any OS keyboard/mouse input (default is read-only `--inspect`).
- Paid models require `LUCY_DEV_PAID=1` and enforce `--max-usd`.
- Esc / Pause / Alt-Tab (focus loss) immediately stops the spine and releases every held key/button.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODELS = {
    "deploy": "deploy:deepseek-ai/deepseek-v4.1-flash-1214",
    "sonnet": "bedrock:eu.anthropic.claude-sonnet-4-6",
}


def _find_window(spec: str) -> tuple[int, str]:
    from tools import hands

    if not spec:
        w = hands.foreground_win()
        if w is None:
            raise SystemExit("Odakta pencere bulunamadı.")
        return int(w.hwnd), w.label()
    res = hands.resolve_window(spec)
    if getattr(res, "ambiguous", False):
        raise SystemExit(hands.ambiguity_text(res))
    if res.win is None:
        raise SystemExit(f"Pencere bulunamadı: {spec}")
    return int(res.win.hwnd), res.win.label()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="", help="Window title substring or 0x HWND")
    ap.add_argument("--goal", default="", help="Goal text in Turkish or English")
    ap.add_argument("--model", default="deploy", help="deploy | sonnet | full provider:model")
    ap.add_argument("--seconds", type=float, default=25.0)
    ap.add_argument("--max-usd", type=float, default=0.35)
    ap.add_argument("--max-calls", type=int, default=20)
    ap.add_argument("--run", action="store_true", help="Actually send live keyboard/mouse input")
    ap.add_argument("--dry-run", action="store_true", help="Run all 3 loops live without sending OS input")
    ap.add_argument("--include-popups", action="store_true", help="Capture monitor crop to see dropdowns/popups")
    ap.add_argument("--bring-front", action="store_true", help="Bring target window to front before starting")
    ap.add_argument("--ocr", action="store_true", help="Enable OCR in inspect mode")
    ap.add_argument("--save-som", default="", help="Optional path to save inspect SoM JPEG")
    args = ap.parse_args()

    import config.settings  # noqa: F401
    from core.spine import (
        LiveSpine,
        LocalGrounder,
        SpineConfig,
        detect_control_mode,
        format_anchor_table,
        grab_window_once,
        render_som_jpeg,
    )

    hwnd, label = _find_window(args.window)
    print(f"Target window: {label} (hwnd={hex(hwnd)})", flush=True)

    if not args.run and not args.dry_run:
        pkt = grab_window_once(hwnd, timeout=1.5)
        if pkt is None:
            raise SystemExit("WGC/mss kare alınamadı.")
        mode = detect_control_mode(pkt.rect)
        g = LocalGrounder(enabled=True)
        try:
            modes = ("icon", "object", "ocr") if args.ocr else ("icon", "object")
            anchors = g.detect(pkt.bgr, modes=modes, frame_ts=pkt.ts, world_epoch=1)
            jpg, jw, jh = render_som_jpeg(pkt.bgr, anchors)
            if args.save_som:
                Path(args.save_som).write_bytes(jpg)
            print(f"Inspect OK: backend={pkt.backend} mode={mode.value} size={jw}x{jh} gpu_ms={g.last_ms:.1f} anchors={len(anchors)}")
            print(format_anchor_table(anchors, limit=30))
        finally:
            g.close()
        return

    if not args.goal.strip():
        raise SystemExit("--goal gerekli.")

    if args.bring_front:
        from tools import hands

        hands.focus_window(hwnd)
        time.sleep(0.25)

    model_spec = MODELS.get(args.model.lower(), args.model)
    cfg = SpineConfig(
        target_fps=60,
        ground_hz=3.5,
        brain_heartbeat_s=2.8,
        max_duration_s=args.seconds,
        max_usd=args.max_usd,
        max_brain_calls=args.max_calls,
        model=model_spec,
        purpose="spine",
        enable_gpu_grounding=True,
        enable_ocr_in_cursor=args.ocr,
        include_popups=args.include_popups,
        dry_run=args.dry_run or (not args.run),
    )
    print(f"Starting LiveSpine: model={model_spec} dry_run={cfg.dry_run} seconds={cfg.max_duration_s} max_usd=${cfg.max_usd:.2f}", flush=True)
    print("Safety: Esc / Pause / Alt-Tab stops immediately and releases all keys.", flush=True)
    spine = LiveSpine(hwnd, args.goal, cfg=cfg)
    rep = spine.run_until_done()
    out = {
        "window": label,
        "goal": rep.goal,
        "model": rep.model,
        "stop_reason": rep.stop_reason,
        "done": rep.done,
        "summary": rep.summary,
        "elapsed_s": rep.elapsed_s,
        "loop0_frames": rep.loop0_frames,
        "loop0_fps": rep.loop0_fps,
        "loop1_runs": rep.loop1_runs,
        "loop1_median_ms": rep.loop1_median_ms,
        "loop2_calls": rep.loop2_calls,
        "loop2_stale_dropped": rep.loop2_stale_dropped,
        "loop2_median_ms": rep.loop2_median_ms,
        "cost_usd": rep.cost_usd,
        "events_sent": rep.events_sent,
        "capture_backend": rep.capture_backend,
        "history": rep.history,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
