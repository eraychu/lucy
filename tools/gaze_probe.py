"""Bakış takibi teşhis aracı: sunucu açıkken headless tarayıcıda imleci pencere içi/dışı gezdirip baş/göz değerlerini basar.

Kullanım: python -m uvicorn server:app --port 8765  ve  python tools/gaze_probe.py
"""
import json

from playwright.sync_api import sync_playwright

JS_STATE = """() => {
  const e = window.__lucy.engine, h = e.movement.vrm.humanoid;
  const hd = h.getNormalizedBoneNode('head'), nk = h.getNormalizedBoneNode('neck');
  const g = e.gaze.getState();
  return {w: g.weight, look: g.look, prox: g.proximity,
          headY: +hd.rotation.y.toFixed(3), headX: +hd.rotation.x.toFixed(3), neckY: +nk.rotation.y.toFixed(3)};
}"""

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 300, "height": 450})
    pg.goto("http://127.0.0.1:8765/", wait_until="domcontentloaded")
    pg.wait_for_function("window.__lucy && window.__lucy.ready === true", timeout=90000)
    pg.wait_for_timeout(1500)

    def move(x, y, inside, label):
        for i in range(25):
            pg.evaluate(f"() => window.__setCursor({x + (0.01 if i % 2 else -0.01)}, {y}, false, {str(inside).lower()})")
            pg.wait_for_timeout(40)
        pg.wait_for_timeout(500)
        print(label, json.dumps(pg.evaluate(JS_STATE)))

    move(0.0, 0.6, True, "PENCERE İÇİ, yüz hizası  ")
    move(0.9, 0.5, True, "PENCERE İÇİ, sağ kenar   ")
    move(5.0, 0.6, False, "PENCERE DIŞI, ekran sağı ")
    move(-5.0, 0.6, False, "PENCERE DIŞI, ekran solu ")
    move(0.0, -5.0, False, "PENCERE DIŞI, aşağı      ")
    pg.wait_for_timeout(8000)
    print("HAREKETSİZ 8 sn          ", json.dumps(pg.evaluate(JS_STATE)))
    # birikme kontrolü: 3 sn daha bekle, baş değişmemeli
    a = pg.evaluate(JS_STATE)
    pg.wait_for_timeout(3000)
    c = pg.evaluate(JS_STATE)
    print("BİRİKME (3 sn fark headY)", round(c["headY"] - a["headY"], 4))
    b.close()
