"""Lucy pet görsel/fizik E2E testi (Playwright).

CANLI sunucuya bağlanır (varsayılan http://127.0.0.1:8765) — frontend dosyaları
diskten servis edildiği için kod değişiklikleri yeniden yüklemede aktiftir.
Qt penceresi açmaz; tarayıcı viewport'unu pencere boyutu gibi kullanır.

Kapsam:
  1. Kadraj: ayaklar tabana ~1 px, kafa kesilmiyor (300x450)
  2. Derinlik: pencere yükselince karakter BÜYÜR (yaklaşma), alçalınca küçülür
  3. Tutma pozu: kollar sarkar, diz bükük, ağırlık 1'e yakın
  4. Sallanma: +X taşımada gövde -X'e yatar, durunca söner
  5. hitTest: gövdeye basış bölgesi doğru
  6. Yön: forward -> yaw~0, back -> yaw~pi
  7. Poz: landing sonrası standing'e döner (takılı kalmaz)

Çalıştırma:
    .venv\\Scripts\\python.exe tests\\pet_visual_test.py
    .venv\\Scripts\\python.exe tests\\pet_visual_test.py --url http://127.0.0.1:8765/
"""
from __future__ import annotations

import argparse
import math
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        RESULTS.append(f"[PASS] {name} {detail}".rstrip())
    else:
        FAILS.append(f"[FAIL] {name} {detail}".rstrip())
        RESULTS.append(FAILS[-1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765/")
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--live", action="store_true",
                    help="çalışan Lucy'ye bağlan (sahte tutma/sallama olayları canlı duyguya yazılır!)")
    args = ap.parse_args()
    if ":8765" in args.url and not args.live:
        # 2026-11-18: bu test canlı sunucuya bağlanıp sahte "sallama" bastı → Lucy otururken kızdı.
        print("pet_visual_test canlı Lucy'ye ancak --live ile bağlanır (olaylar gerçek duyguya yazılır).")
        return 2

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 300, "height": 450})
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true",
                               timeout=int(args.timeout * 1000))
        page.wait_for_timeout(900)   # idle klip otursun

        fm = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("kadraj 300x450 ayak tabani", 0.0 <= fm["feetGapPx"] <= 3.0, f"feet={fm['feetGapPx']}px")
        check("kadraj kafa kesilmiyor", fm["headGapPx"] <= 8.0, f"head={fm['headGapPx']}px")
        check("piksel boy = h/(1+pad)",
              abs(fm["charPxHeight"] - fm["expectedPxHeight"]) <= 2.0,
              f"{fm['charPxHeight']} / {fm['expectedPxHeight']}")

        # --- Derinlik: yaklasma (pencere yukselir) ---
        page.set_viewport_size({"width": 300, "height": 549})
        page.wait_for_timeout(500)
        near = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("yaklas: ayak tabanda", 0.0 <= near["feetGapPx"] <= 3.5, f"feet={near['feetGapPx']}px")
        check("yaklas: karakter buyudu", near["charPxHeight"] > fm["charPxHeight"] * 1.18,
              f"{fm['charPxHeight']} -> {near['charPxHeight']}px")
        check("yaklas: kafa kesilmiyor", near["headGapPx"] <= 8.0, f"head={near['headGapPx']}px")

        # --- Derinlik: uzaklasma (pencere alcalir) ---
        page.set_viewport_size({"width": 300, "height": 387})
        page.wait_for_timeout(500)
        far = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("uzaklas: ayak tabanda", 0.0 <= far["feetGapPx"] <= 3.5, f"feet={far['feetGapPx']}px")
        check("uzaklas: karakter kuculdu", far["charPxHeight"] < fm["charPxHeight"] * 0.90,
              f"{fm['charPxHeight']} -> {far['charPxHeight']}px")

        # --- Fallback: "headroom" modu (pencere sabit yükseklikte, derinlik kamera ile) ---
        page.set_viewport_size({"width": 300, "height": 549})
        page.wait_for_timeout(350)
        page.evaluate("() => window.__lucy.debug.setDepthInfo({depth: 1.22, maxDepth: 1.22, h: 549, headroom: true})")
        page.wait_for_timeout(350)
        hd_near = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        page.evaluate("() => window.__lucy.debug.setDepthInfo({depth: 0.86, maxDepth: 1.22, h: 549, headroom: true})")
        page.wait_for_timeout(350)
        hd_far = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("headroom: yakin buyuk", abs(hd_near["charPxHeight"] - 544.6) < 3.0, f"{hd_near['charPxHeight']}px")
        check("headroom: uzak kucuk", abs(hd_far["charPxHeight"] - 383.9) < 3.0, f"{hd_far['charPxHeight']}px")
        check("headroom: ayak tabanda", hd_far["feetGapPx"] <= 3.0, f"{hd_far['feetGapPx']}px")
        page.evaluate("() => window.__lucy.debug.setDepthInfo({depth: 1, maxDepth: 1.22, h: 450, headroom: false})")

        # --- Tutma pozu (300x450) ---
        page.set_viewport_size({"width": 300, "height": 450})
        page.wait_for_timeout(400)
        page.evaluate("() => { window.__lucy.setLocomotion('stop'); window.__lucy.setPose('grabbed'); }")
        page.wait_for_timeout(1500)
        hs = page.evaluate("() => window.__lucy.debug.holdState()")
        ch = hs["channels"] or {}
        check("tutma: agirlik 1'e yaklasti", ch.get("weight", 0) > 0.9, f"w={ch.get('weight')}")
        wh, wp = hs["world"]["leftHand"], hs["world"]["hips"]
        check("tutma: kollar sarkik", (wp["y"] - wh["y"]) >= -0.02, f"handY-hipsY={wh['y'] - wp['y']:.3f}")
        check("tutma: eller govdeye yakin", abs(wh["x"] - wp["x"]) < 0.22, f"dx={wh['x'] - wp['x']:.3f}")
        ft = hs["world"]["leftFoot"]
        check("tutma: bacaklar geride/sarkik", (ft["z"] - wp["z"]) < -0.10, f"footZ-hipsZ={ft['z'] - wp['z']:.3f}")

        # --- Sallanma: +X taşıma (headless yavaş → polling) ---
        page.evaluate("() => window.__lucy.setMotion(800, 0)")
        peak = 0.0
        foot_min = 0.0
        for _ in range(24):
            page.wait_for_timeout(250)
            s = page.evaluate("() => window.__lucy.debug.holdState()")
            peak = max(peak, float(s["channels"]["lean"]))
            foot_min = min(foot_min, s["world"]["leftFoot"]["x"] - s["world"]["hips"]["x"])
            if peak > 0.08 and foot_min < -0.05:
                break
        check("sallanma: govde hareketin tersine", peak > 0.08, f"peak lean={peak:.3f} rad")
        check("sallanma: bacaklar geride", foot_min < -0.05, f"min footDx={foot_min:.3f} m")

        page.evaluate("() => window.__lucy.setMotion(0, 0)")
        decayed = False
        last_lean = 1.0
        for _ in range(40):
            page.wait_for_timeout(250)
            st = page.evaluate("() => window.__lucy.debug.holdState()")
            last_lean = float(st["channels"]["lean"])
            if abs(last_lean) < 0.02:
                decayed = True
                break
        check("sallanma: durunca sondu", decayed, f"lean={last_lean:.4f} rad")

        # --- hitTest (gogus/bel bolgesi) ---
        ht = page.evaluate("() => window.__lucy.debug.hitTest(0, -0.25)")
        check("hitTest: govde bulundu", bool(ht) and ht["region"] in ("waist", "chest", "legs"), f"{ht}")

        # --- Yon (yaw) ---
        page.evaluate("() => window.__lucy.setPose('standing')")
        page.evaluate("() => window.__lucy.setLocomotion('forward')")
        page.wait_for_timeout(900)
        yaw_fwd = page.evaluate("() => window.__lucy.engine.movement.vrm.scene.rotation.y")
        check("yon: forward yuzu izleyiciye", abs(yaw_fwd) < 0.25, f"yaw={yaw_fwd:.2f}")
        page.evaluate("() => window.__lucy.setLocomotion('back')")
        page.wait_for_timeout(1200)
        yaw_back = page.evaluate("() => window.__lucy.engine.movement.vrm.scene.rotation.y")
        check("yon: back sirti donuk", abs(abs(yaw_back) - math.pi) < 0.35, f"yaw={yaw_back:.2f}")
        page.evaluate("() => window.__lucy.setLocomotion('stop')")
        page.wait_for_timeout(600)

        # --- Poz takilmasi: landing -> standing ---
        page.evaluate("() => window.__lucy.setPose('landing')")
        page.wait_for_timeout(300)
        mid = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
        page.wait_for_timeout(800)
        after = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
        check("poz: landing uygulandi", mid == "landing", f"mid={mid}")
        check("poz: standing'e dondu", after == "standing", f"after={after}")

        # --- Faz 0: kenarda otururken konuşma + jest + periyodik durum mesajı ---
        # Beklenen: alt vücut ledge_sitting KALIR. Bugün kırmızı çıkması hatayı kanıtlar.
        page.evaluate("() => window.__lucy.setPose('ledge_sitting')")
        page.wait_for_timeout(900)
        seat_clip = page.evaluate("() => window.__lucy.engine.movement.baseUrl")
        steps = [
            ("speaking", "{type:'state', value:'speaking'}"),
            ("lip_sync", "{type:'lip_sync', value:0.7}"),
            ("jest wave", "{type:'action', id:'wave'}"),
            ("lucy_state standing", "{type:'lucy_state', pose:'standing'}"),
            ("lucy_state sitting", "{type:'lucy_state', pose:'sitting'}"),
            ("pose standing (WS)", "{type:'pose', value:'standing'}"),
            ("idle", "{type:'state', value:'idle'}"),
        ]
        for label, msg in steps:
            page.evaluate(f"() => window.__lucy.inject({msg})")
            page.wait_for_timeout(500)
            pose_now = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
            clip_now = page.evaluate("() => window.__lucy.engine.movement.baseUrl")
            check(f"kenar: {label} sonrasi ledge_sitting", pose_now == "ledge_sitting", f"pose={pose_now}")
            check(f"kenar: {label} sonrasi oturma klibi", clip_now == seat_clip,
                  f"clip={str(clip_now).rsplit('/', 1)[-1]}")
        page.evaluate("() => window.__lucy.setPose('standing')")

        browser.close()

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM PET GÖRSEL/FİZİK TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        raise SystemExit(2)
