"""Headpat performans + klip doğrulama probu (Playwright, canlı sunucu).

Ölçer:
  1. Okşama sırasında FPS (rAF sayımı) — Box3 cache öncesi/sonrası hedefi ~60.
  2. `hitTest` ortalama süresi (ms) — Box3 traverse cache sayesinde < 3 ms.
  3. Okşama klibi: client-log'da `petting clip → headpat1 / headpat_cover /
     touch_ears` satırı (happy hand gesture OLMAMALI).

Çalıştırma:
    .venv\\Scripts\\python.exe tools\\pet_perf_probe.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765/")
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 300, "height": 450})
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=90000)
        page.wait_for_timeout(1200)

        # --- 1) hitTest maliyeti (100 çağrı ortalaması) ---
        cost = page.evaluate("""() => {
            const t0 = performance.now();
            for (let i = 0; i < 100; i++) {
                window.__lucy.debug.hitTest(((i % 20) - 10) / 20, 0.35);
            }
            return (performance.now() - t0) / 100;
        }""")
        check("hitTest: ortalama < 3 ms", float(cost) < 3.0, f"{cost:.2f} ms")

        # --- 2) Okşama FPS: taban ile kıyasla (headless SwiftShader düşük taban verir) ---
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=90000)
        page.wait_for_timeout(1200)
        base_fps = page.evaluate("""() => new Promise((resolve) => {
            let frames = 0;
            const t0 = performance.now();
            function step() {
                frames++;
                if (performance.now() - t0 < 1600) requestAnimationFrame(step);
                else resolve(frames / ((performance.now() - t0) / 1000));
            }
            requestAnimationFrame(step);
        })""")
        fps = page.evaluate("""() => new Promise((resolve) => {
            window.__lucy.debug.headpatTest(2600);
            let frames = 0;
            const t0 = performance.now();
            function step() {
                frames++;
                if (performance.now() - t0 < 2600) requestAnimationFrame(step);
                else resolve(frames / ((performance.now() - t0) / 1000));
            }
            requestAnimationFrame(step);
        })""")
        ratio = float(fps) / max(0.1, float(base_fps))
        check("okşama FPS: tabanın >= %70'i", ratio >= 0.70,
              f"base={float(base_fps):.1f} pat={float(fps):.1f} ratio={ratio:.2f}")

        # --- 3) Okşama klibi doğru mu? (client log) ---
        page.wait_for_timeout(3200)
        lines = page.evaluate("""async () => {
            const r = await fetch('/api/client-log/recent?n=200');
            const d = await r.json();
            return (d && d.lines) || [];
        }""")
        text = "\n".join(str(x) for x in lines)
        check("okşama klibi headpat havuzundan", "petting clip" in text,
              "log satırı yok" if "petting clip" not in text else "")
        check("okşama klibi: eski el jesti değil", "petting clip → happy hand" not in text)
        check("okşama klibi: headpat1/cover/ears",
              any(k in text for k in ("headpat1", "headpat_cover", "touch_ears")))
        browser.close()

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM HEADPAT PERFORMANS TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
