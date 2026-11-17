"""Lucy etkileşim/fizik canlı doğrulama probu (Playwright).

Çalışan sunucuya bağlanır (varsayılan http://127.0.0.1:8765) ve şunları ölçer:
  1. Çoklu kemik sarkaç: gövde/bacak TERS yön, tutma bölgesine göre bacak savrulması
  2. 60 Hz hız/ivme girdisi + dinamik SpringBone drag düşüşü
  3. Landing squash (impact tabanlı)
  4. Runtime etek-bacak collider'ları
  5. Göz/baş imleç takibi + shy
  6. Headpat algısı + affection
  7. Poke algısı + annoyance
  8. Pencere kenarı sitting pozu (clip/pose)

Çalıştırma:
    .venv\\Scripts\\python.exe tools\\pet_interaction_probe.py
"""
from __future__ import annotations

import argparse
import json
import sys
import time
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
    ap.add_argument("--timeout", type=float, default=120.0)
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 300, "height": 450})
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true",
                               timeout=int(args.timeout * 1000))
        page.wait_for_timeout(1200)

        # --- 1) Çoklu kemik sarkaç / ters yön / bölge ağırlığı ---
        def grab_peak(region: str, vx: float = 1200.0, ms: int = 700) -> dict:
            page.evaluate("() => { window.__lucy.setPose('standing'); window.__lucy.setMotion(0,0); }")
            page.wait_for_timeout(450)
            page.evaluate(f"() => window.__lucy.setGrabRegion('{region}')")
            page.evaluate("() => window.__lucy.setPose('grabbed')")
            page.wait_for_timeout(450)
            page.evaluate(f"() => window.__lucy.setMotion({vx},0)")
            peak = {"lean": 0.0, "leg": 0.0, "energy": 0.0}
            t0 = time.time()
            latency = None
            while (time.time() - t0) * 1000 < ms:
                page.wait_for_timeout(50)
                st = page.evaluate("() => window.__lucy.debug.holdState()")
                ch = (st or {}).get("channels") or {}
                if abs(float(ch.get("lean", 0))) > 0.06 and latency is None:
                    latency = round((time.time() - t0) * 1000)
                if abs(float(ch.get("lean", 0))) > abs(peak["lean"]):
                    peak["lean"] = float(ch.get("lean", 0))
                if abs(float(ch.get("leg", 0))) > abs(peak["leg"]):
                    peak["leg"] = float(ch.get("leg", 0))
                peak["energy"] = max(peak["energy"], float(ch.get("energy", 0)))
            page.evaluate("() => window.__lucy.setMotion(0,0)")
            peak["latency_ms"] = latency
            peak["anti_phase"] = (peak["lean"] * peak["leg"]) < 0
            return peak

        head = grab_peak("head")
        waist = grab_peak("waist")
        page.wait_for_timeout(500)
        check("sarkaç: gövde tepki verdi", head["lean"] > 0.06, f"peak={head['lean']:.3f} rad")
        check("sarkaç: bacaklar TERS yönde", head["anti_phase"], f"lean={head['lean']:.3f} leg={head['leg']:.3f}")
        check("sarkaç: kafa tutuşu belden daha çok bacak savurur",
              abs(head["leg"]) > abs(waist["leg"]) * 1.15,
              f"headLeg={abs(head['leg']):.3f} waistLeg={abs(waist['leg']):.3f}")
        check("sarkaç: hareket enerjisi", head["energy"] > 0.15, f"energy={head['energy']:.2f}")
        check("sarkaç: tepki gecikmesi < 900 ms (headless)",
              head["latency_ms"] is not None and head["latency_ms"] < 900,
              f"latency={head['latency_ms']}ms")

        # --- 2) Dinamik SpringBone profili ---
        page.evaluate("() => window.__lucy.setGrabRegion('head')")
        page.evaluate("() => window.__lucy.setPose('grabbed')")
        page.evaluate("() => window.__lucy.setMotion(1400,0)")
        page.wait_for_timeout(700)
        sp = page.evaluate("() => window.__lucy.engine.springTuner.getSummary()")
        check("spring: held profili", sp.get("profile") == "held", f"{sp.get('profile')}")
        check("spring: dinamik fast > 0.15", float(sp.get("fast", 0)) > 0.15, f"fast={sp.get('fast')}")
        check("spring: drag düştü (<0.95)", float(sp.get("drag", 1)) < 0.95, f"drag={sp.get('drag')}")
        check("spring: savrulma çarpanı arttı", float(sp.get("sway", 1)) > 1.02, f"sway={sp.get('sway')}")
        page.evaluate("() => window.__lucy.setMotion(0,0)")

        # --- 3) Landing squash ---
        page.evaluate("() => { window.__lucy.setLanding(3200); window.__lucy.setPose('landing'); }")
        landing_peak = 0.0
        for _ in range(12):
            page.wait_for_timeout(50)
            hs = page.evaluate("() => window.__lucy.debug.holdState()")
            landing_peak = max(landing_peak, float(hs.get("landing", 0) or 0))
            if landing_peak > 0.2:
                break
        check("landing: squash > 0.2", landing_peak > 0.2, f"landing={landing_peak:.3f}")
        page.evaluate("() => window.__lucy.setPose('standing')")

        # --- 4) Runtime collider'lar ---
        col = page.evaluate("() => window.__lucy.debug.colliders()")
        check("collider: kuruldu", bool(col.get("installed")), json.dumps(col, ensure_ascii=False))
        check("collider: 2 grup / 6 küre", col.get("groups") == 2 and col.get("count") == 6, f"{col}")
        check("collider: etek joint'lerine bağlı", int(col.get("skirtJoints", 0)) > 0, f"{col.get('skirtJoints')}")

        # --- 5) Göz/baş takibi + shy ---
        # Sunucudan gelen state konuşma olabilir; test için idle'a sabitle.
        page.evaluate("() => { window.__lucy.debug.setState('idle'); window.__lucy.setPose('standing'); window.__lucy.setPointer(false); window.__lucy.setMotion(0,0); }")
        page.wait_for_timeout(350)
        page.evaluate("() => window.__setCursor(0.35,0.55,false,true)")
        page.wait_for_timeout(700)
        gz = page.evaluate("() => window.__lucy.debug.gazeState()")
        check("gaze: aktif", bool(gz.get("active")), f"{gz}")
        check("gaze: sağa baktı", float(gz.get("look", {}).get("x", 0)) > 0.05, f"look={gz.get('look')}")
        center = page.evaluate("() => window.__lucy.debug.hitTest(0,0.55)")
        check("hitTest: kafa bandı", bool(center) and center.get("region") in ("head", "cheek", "ear"), f"{center}")
        page.evaluate("() => window.__setCursor(0.0,0.55,false,true)")
        page.wait_for_timeout(1100)
        gz2 = page.evaluate("() => window.__lucy.debug.gazeState()")
        check("gaze: shy mikro-ifadesi", float(gz2.get("shy", 0)) > 0.1, f"shy={gz2.get('shy')}")
        page.evaluate("() => window.__setCursor(0,0,false,false)")

        # --- 6) Headpat ---
        page.evaluate("() => { window.__lucy.debug.setState('idle'); window.__lucy.setPose('standing'); window.__lucy.setPointer(false); }")
        page.wait_for_timeout(350)
        before = page.evaluate("() => window.__lucy.debug.interactionState()")
        ok = page.evaluate("() => window.__lucy.debug.headpatTest(1800)")
        check("headpat: test başladı", bool(ok))
        page.wait_for_timeout(2400)
        after = page.evaluate("() => window.__lucy.debug.interactionState()")
        check("headpat: algılandı", int(after.get("headpats", 0)) > int(before.get("headpats", 0)),
              f"{before.get('headpats')} -> {after.get('headpats')} (hover={after.get('hoverRegion')})")
        check("headpat: affection arttı", float(after.get("affection", 0)) > float(before.get("affection", 0)),
              f"{before.get('affection')} -> {after.get('affection')}")

        # --- 7) Poke + annoyance ---
        b2 = after
        for region in ("head", "chest", "head"):
            page.evaluate(f"() => window.__lucy.debug.poke('{region}')")
            page.wait_for_timeout(220)
        a2 = page.evaluate("() => window.__lucy.debug.interactionState()")
        check("poke: 3 tepki", int(a2.get("pokes", 0)) >= int(b2.get("pokes", 0)) + 3, f"pokes={a2.get('pokes')}")
        check("poke: annoyance arttı", float(a2.get("annoyance", 0)) > 0.1, f"annoyance={a2.get('annoyance')}")
        check("poke: mood angry/annoyed", a2.get("mood") in ("annoyed", "angry"), f"mood={a2.get('mood')}")

        # --- 8) Sitting pozu ---
        page.evaluate("() => window.__lucy.setPose('sitting')")
        page.wait_for_timeout(600)
        pose = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
        check("sitting: pose", pose == "sitting", f"pose={pose}")
        page.evaluate("() => window.__lucy.setPose('standing')")

        browser.close()

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} ETKİLEŞİM TESTİ BAŞARISIZ.")
        return 1
    print(f"\nTÜM ETKİLEŞİM/FİZİK PROBLARI GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())