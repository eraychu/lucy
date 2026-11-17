"""Tutma salınımı örnekleyici (teşhis aracı).

Canlı sayfada `grabbed` pozu + 800 px/s taşıma uygular ve kanalları ~130 ms'de
bir örnekler. Sallanma eğrisinin doğru olduğunu gözle doğrulamak için.

    .venv\\Scripts\\python.exe tools\\pet_sway_probe.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright

SAMPLE_JS = r"""
async () => {
  const av = window.__lucy;
  if (!av || !av.ready) return { error: 'hazır değil' };
  av.setLocomotion('stop');
  av.setPose('grabbed');
  await new Promise((r) => setTimeout(r, 1400));
  const out = [];
  av.setMotion(800, 0);
  const t0 = performance.now();
  for (let i = 0; i < 14; i++) {
    await new Promise((r) => setTimeout(r, 130));
    const s = av.debug.holdState();
    out.push({
      t: Math.round(performance.now() - t0),
      ch: s.channels,
      legZ: s.rot.leftUpperLeg && s.rot.leftUpperLeg.z,
      armZ: s.rot.leftUpperArm && s.rot.leftUpperArm.z,
      foot: s.world.leftFoot, hips: s.world.hips,
    });
  }
  av.setMotion(0, 0);
  return { out };
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765/")
    args = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page(viewport={"width": 300, "height": 450})
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=90000)
        data = page.evaluate(SAMPLE_JS)
        b.close()
    if data.get("error"):
        print(data)
        return 1
    for row in data["out"]:
        ch = row["ch"]
        print(f"t={row['t']:4d} lean={ch['lean']:+.3f} tgt={ch['tgt']['lean']:+.3f} "
              f"arm={ch['arm']:+.3f} leg={ch['leg']:+.3f} legZ={row['legZ']:+.3f} "
              f"armZ={row['armZ']:+.3f} footDx={row['foot']['x'] - row['hips']['x']:+.3f}")
    print(json.dumps(data["out"][-1]["ch"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
