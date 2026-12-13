"""Lucy pet özellik denetimi — tek komutla PASS/FAIL raporu.

Kontrol eder:
  1. VRM + animasyon paketi (mixer klipleri) yüklü mü?
  2. SpringBone canlandırma (joint sayısı + kategoriler)
  3. Rüzgar slider'ı + /api/character-state 'wind' yazımı
  4. Pozlar: standing/grabbed/falling/landing + landing→standing
  5. Yürüme: yön (yaw) ve durdurma
  6. Kadraj: ayak tabanı ~1 px, kafa kesilmiyor
  7. Derinlik: pencere büyüklüğü ↔ piksel boy oranı
  8. Tutma fiziği: kollar sarkık + sallanma kanalları
  9. Spring profil/ivme köprüsü (held)
 10. Debug paneli DOM'da
 11. Sunucu rotaları (/desktop, /api/character-state, /api/client-log/recent)

Çalıştırma:
    .venv\\Scripts\\python.exe tools\\pet_feature_audit.py
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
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


def http_json(url: str, payload: dict | None = None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, json.loads(r.read().decode("utf-8") or "{}")


def http_status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status
    except Exception:
        return 0



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    args = ap.parse_args()
    base = args.url.rstrip("/")

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page(viewport={"width": 300, "height": 450})
        page.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=90000)
        page.wait_for_timeout(1200)

        eng = page.evaluate(
            "() => { const e = window.__lucy.engine;"
            " return {useClips: e.useClips, baseUrl: (e.movement && e.movement.baseUrl) || null,"
            " hasChoreo: !!e.idleChoreo, hasSpeech: !!e.speechGesture}; }")
        check("VRM + paket klipleri", bool(eng["useClips"]), f"base={eng['baseUrl']}")
        check("IdleChoreography/SpeechGesture hazır", eng["hasChoreo"] and eng["hasSpeech"], f"{eng}")

        sp = page.evaluate("() => window.__lucy.engine.springTuner.getSummary()")
        check("SpringBone >150 joint", sp["total"] > 150, f"total={sp['total']}")
        check("kategoriler (Skirt/Hair/Sleeve)",
              all(k in (sp.get("cats") or {}) for k in ("Skirt", "Hair", "Sleeve")),
              f"{sp.get('cats')}")

        # Runtime etek-bacak collider'ları
        col = page.evaluate("() => window.__lucy.debug.colliders()")
        check("runtime collider (2 grup / 6 küre)",
              bool(col.get("installed")) and col.get("groups") == 2 and col.get("count") == 6, f"{col}")
        check("collider etek joint'lerine bağlı", int(col.get("skirtJoints", 0)) > 0, f"{col.get('skirtJoints')}")

        # Göz/baş imleç takibi
        page.evaluate("() => { window.__lucy.debug.setState('idle'); window.__setCursor(0.35,0.55,false,true); }")
        page.wait_for_timeout(700)
        gz = page.evaluate("() => window.__lucy.debug.gazeState()")
        check("gaze aktif (imleç takibi)", bool(gz.get("active")), f"{gz}")
        page.evaluate("() => window.__setCursor(0,0,false,false)")
        it = page.evaluate("() => window.__lucy.debug.interactionState()")
        check("interaction hazır (mood/headpat/poke)",
              it is not None and all(k in it for k in ("affection", "annoyance", "pat", "mood")), f"{it}")

        w = page.evaluate("() => window.__lucy.debug.setWind(0.6)")
        check("rüzgar slider etkisi", abs(w - 0.6) < 1e-6, f"wind={w}")
        page.evaluate("() => window.__lucy.debug.setWind(0)")

        # Tutma + sürekli taşıma: held profili, kumaş ivmesi, sallanma
        page.evaluate("() => window.__lucy.debug.setPose('grabbed')")
        holdprobe = page.evaluate("""async () => {
          let maxExt = 0, maxLean = 0, profile = null;
          const t0 = performance.now();
          while (performance.now() - t0 < 1600) {
            window.__lucy.setMotion(900, 0);
            const sp = window.__lucy.engine.springTuner.getSummary();
            profile = sp.profile;
            maxExt = Math.max(maxExt, Math.abs((sp.ext || {}).x || 0));
            const hs = window.__lucy.debug.holdState();
            maxLean = Math.max(maxLean, (hs.channels || {}).lean || 0);
            await new Promise((r) => requestAnimationFrame(r));
          }
          window.__lucy.setMotion(0, 0);
          return { maxExt, maxLean, profile };
        }""")
        check("spring held profili", holdprobe["profile"] == "held", f"profile={holdprobe['profile']}")
        check("kumaş dış ivmesi", holdprobe["maxExt"] > 0.05, f"maxExt={holdprobe['maxExt']:.3f}")
        check("taşıma sallanması", holdprobe["maxLean"] > 0.08, f"maxLean={holdprobe['maxLean']:.3f}")

        hs = page.evaluate("() => window.__lucy.debug.holdState()")
        wh, wp = hs["world"]["leftHand"], hs["world"]["hips"]
        check("tutma pozu: kollar sarkık", (wp["y"] - wh["y"]) >= -0.02, f"dy={wh['y'] - wp['y']:.3f}")
        check("tutma pozu: diz bükük", (hs["rot"]["leftLowerLeg"] or {}).get("x", 0) > 0.2,
              f"{hs['rot']['leftLowerLeg']}")

        for pose in ("falling", "landing", "standing"):
            page.evaluate(f"() => window.__lucy.setPose('{pose}')")
            page.wait_for_timeout(150)
            got = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
            check(f"poz: {pose}", got == pose, f"got={got}")
        page.evaluate("() => window.__lucy.setPose('landing')")
        page.wait_for_timeout(1100)
        got = page.evaluate("() => window.__lucy.debug.holdState()['pose']")
        check("poz: landing -> standing", got == "standing", f"got={got}")

        # Yürüme yönü + durdurma
        page.evaluate("() => window.__lucy.setLocomotion('right')")
        page.wait_for_timeout(1000)
        yaw = page.evaluate("() => window.__lucy.engine.movement.vrm.scene.rotation.y")
        check("yürüme yönü (sağ)", abs(yaw - 1.5708) < 0.25, f"yaw={yaw:.2f}")
        page.evaluate("() => window.__lucy.setLocomotion('stop')")
        page.wait_for_timeout(800)
        idle = page.evaluate("() => window.__lucy.state")
        check("durdur -> idle", idle == "idle", f"state={idle}")

        # Kadraj + derinlik
        fm = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("kadraj: ayak tabanda", 0 <= fm["feetGapPx"] <= 2.5, f"feet={fm['feetGapPx']}px")
        check("kadraj: kafa içeride", fm["headGapPx"] <= 8, f"head={fm['headGapPx']}px")
        page.set_viewport_size({"width": 300, "height": 549})
        page.wait_for_timeout(500)
        near = page.evaluate("() => window.__lucy.debug.frameMetrics()")
        check("derinlik: yaklaşınca büyür", near["charPxHeight"] > fm["charPxHeight"] * 1.15,
              f"{fm['charPxHeight']} -> {near['charPxHeight']}px")
        page.set_viewport_size({"width": 300, "height": 450})
        page.wait_for_timeout(300)

        # hitTest (the "⚙ Test" drawer left the desktop pet 2026-11-29; it lives in the PC page's Geliştirici tab)
        panel = page.evaluate("() => !!document.getElementById('lucy-debug-toggle')")
        check("masaüstünde test düğmesi yok", not panel)
        ht = page.evaluate("() => window.__lucy.debug.hitTest(0, -0.25)")
        check("hitTest bölgesi", bool(ht) and ht.get("region") in ("waist", "chest", "legs"), f"{ht}")
        b.close()

    # --- Sunucu rotaları ---
    try:
        st, cur = http_json(base + "/api/character-state")
        check("/api/character-state GET", st == 200 and isinstance(cur, dict), f"status={st}")
    except Exception as exc:
        cur = {}
        check("/api/character-state GET", False, f"hata: {exc}")
    prev_wind = cur.get("wind", 0)
    try:
        http_json(base + "/api/character-state", {"wind": 0.42})
        _, after = http_json(base + "/api/character-state")
        ok = abs(float(after.get("wind", -1)) - 0.42) < 1e-6
        check("wind yazımı (JSON)", ok, f"wind={after.get('wind')}")
        check("poz alanı JSON'da", "pose" in after, f"pose={after.get('pose')}")
        http_json(base + "/api/character-state", {"wind": prev_wind})
    except Exception as exc:
        check("wind yazımı (JSON)", False, f"hata: {exc}")
    check("/desktop rotası", http_status(base + "/desktop") == 200)
    try:
        st3, logs = http_json(base + "/api/client-log/recent?n=5")
        check("/api/client-log/recent", st3 == 200 and "lines" in logs,
              f"{len(logs.get('lines') or [])} satır")
    except Exception as exc:
        check("/api/client-log/recent", False, f"hata: {exc}")

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} DENETİM BAŞARISIZ.")
        return 1
    print(f"\nTÜM ÖZELLİKLER DEVREDE ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
