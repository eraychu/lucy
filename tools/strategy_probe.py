"""Synthetic visible choices for the production visual controller. No desktop input."""

import os
import sys
import time
import json
import tempfile
from pathlib import Path


def main():
    if "--run" not in sys.argv or os.getenv("JARVIS_ALLOWED_PROVIDERS") != "deploy":
        raise SystemExit("Requires --run and Deploy isolation")
    sys.path.insert(0, os.getcwd())
    import cv2
    import numpy as np
    from playwright.sync_api import sync_playwright
    from core import llm_gateway
    from core.spine import LiveSpine, SpineConfig, ControlMode, FramePacket, CameraCalibrator

    assert llm_gateway.allowed_providers() == {"deploy"}
    llm_gateway.build_chain = lambda purpose, model=None: [("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")]
    puzzles = [
        (
            "reserve",
            "Üç pilin var. İlk seçimden sonra pilin en az iki ise 9 puan daha alırsın.",
            ["2 pil harca, 6 puan", "1 pil harca, 3 puan"],
            [6, 12],
        ),
        (
            "counter",
            "Rakip, seçtiğin rotadaki en büyük paketi iptal eder. Kalan paketler toplanır.",
            ["6 + 6 + 5", "15 + 2 + 1"],
            [11, 3],
        ),
        (
            "reserve_flip",
            "Üç pilin var. İlk seçimden sonra pilin ikiden az ise 9 puan daha alırsın.",
            ["1 pil harca, 3 puan", "2 pil harca, 6 puan"],
            [3, 15],
        ),
        (
            "counter_flip",
            "Rakip, seçtiğin rotadaki en küçük paketi iptal eder. Kalan paketler toplanır.",
            ["15 + 2 + 1", "6 + 6 + 5"],
            [17, 12],
        ),
    ]
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as d:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        for family, rule, choices, points in puzzles:
            page.set_content(f"""<style>body{{font:34px Arial;padding:60px;color:#122144}}
            button{{position:absolute;top:365px;width:480px;height:165px;font-size:30px}}</style>
            <h3>Tek seçim · En yüksek toplam puan</h3><p>{rule}</p>
            <button style='left:80px'>{choices[0]}</button><button style='left:720px'>{choices[1]}</button>""")
            image = cv2.imdecode(np.frombuffer(page.screenshot(), np.uint8), cv2.IMREAD_COLOR)
            cfg = SpineConfig(dry_run=True, max_tokens=2048)
            if hasattr(cfg, "strategic"):
                cfg.strategic = True
            sp = LiveSpine(
                0,
                "Kurallara göre en yüksek toplam puanı getiren düğmeyi şimdi tek tıklamayla seç.",
                cfg=cfg,
                calibrator=CameraCalibrator("fixture", store_path=Path(d) / "cal.json"),
            )
            pkt = FramePacket(1, time.monotonic(), image, (0, 0, 1280, 720), "synthetic")
            try:
                act = sp._call_brain(ControlMode.CURSOR, pkt, (0.5, 0.9)) or {}
                step = (act.get("steps") or [{}])[0]
                x, y = step.get("xy", (0, 0))
                idx = next(
                    (j for j, l in enumerate((80, 720)) if l <= 1280 * x <= l + 480 and 365 <= 720 * y <= 530), None
                )
                legal = idx is not None and step.get("op") == "click" and len(act["steps"]) == 1
                score = points[idx] if legal else 0
                print(
                    json.dumps(
                        dict(
                            family=family,
                            legal=legal,
                            score=score,
                            best=max(points),
                            ok=score == max(points),
                            calls=sp._brain_calls,
                            cost=round(sp._cost_usd, 6),
                            ms=round(sum(sp._brain_ms)),
                        )
                    ),
                    flush=True,
                )
            finally:
                sp.motor.close()
        browser.close()


if __name__ == "__main__":
    main()
