"""Lucy kemik ekseni kalibrasyon probu (Playwright — canlı sunucuya bağlanır).

Neden: tutma pozunda kolların **aşağı sarkması** ve yanal salınımın doğru yöne
gitmesi, VRM normalize iskeletinin dinlenme yönüne bağlıdır. Tahmin etmek
yerine ölçüyoruz: aday açıları tek bir `evaluate` içinde (rAF araya girmeden)
uygulayıp kemik dünya konumlarını okuyoruz.

Kullanım:
    .venv\\Scripts\\python.exe tools\\pet_bone_probe.py
    .venv\\Scripts\\python.exe tools\\pet_bone_probe.py --url http://127.0.0.1:8765 --size 300x450

Çıktı: kol/bacak sarkıtma taraması + yanal eğilme işareti (JSON).
Bu değerler `frontend/js/vrm/heldPhysics.js` içindeki sabitlere yazılır.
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

PROBE_JS = r"""
() => {
  const av = window.__lucy;
  const eng = av && av.engine;
  const vrm = eng && eng.movement && eng.movement.vrm;
  if (!vrm || !vrm.humanoid) return { error: 'vrm hazır değil' };

  const H = vrm.humanoid;
  const get = (n) => H.getNormalizedBoneNode(n);
  const wp = (n) => {
    const b = get(n);
    if (!b) return null;
    b.updateWorldMatrix(true, false);
    const e = b.matrixWorld.elements;
    return { x: e[12], y: e[13], z: e[14] };
  };
  const snap = () => ({
    hips: wp('hips'), head: wp('head'),
    leftHand: wp('leftHand'), rightHand: wp('rightHand'),
    leftKnee: wp('leftLowerLeg'), rightKnee: wp('rightLowerLeg'),
    leftFoot: wp('leftFoot'), rightFoot: wp('rightFoot'),
  });

  const BONES = ['hips','spine','chest','upperChest','neck','head',
    'leftShoulder','rightShoulder','leftUpperArm','rightUpperArm','leftLowerArm','rightLowerArm',
    'leftUpperLeg','rightUpperLeg','leftLowerLeg','rightLowerLeg','leftFoot','rightFoot'];
  const saved = {};
  for (const b of BONES) { const n = get(b); if (n) saved[b] = [n.rotation.x, n.rotation.y, n.rotation.z]; }
  // Tarama canlı animasyon pozundan etkilenmesin: önce TÜM humanoid kemikleri
  // nötr (T-pozu) yap; ölçüm bitince kayıtlı pozu geri yükle.
  const allNodes = () => {
    const names = H.humanBones ? Object.keys(H.humanBones) : [];
    return names.map((k) => H.getNormalizedBoneNode(k)).filter(Boolean);
  };
  const zero = () => { for (const n of allNodes()) n.rotation.set(0, 0, 0); vrm.scene.updateMatrixWorld(true); };
  const restore = () => {
    for (const b of BONES) { const n = get(b); if (!n) continue; const r = saved[b] || [0, 0, 0]; n.rotation.set(r[0], r[1], r[2]); }
    vrm.scene.updateMatrixWorld(true);
  };
  const reset = zero;
  const rot = (name, x, y, z) => { const n = get(name); if (n) n.rotation.set(x, y, z); };

  // Tanı: nötrleme gerçekten çalışıyor mu? (canlı poz vs T-pozu el yüksekliği)
  const diag = {
    humanoidKeys: Object.keys(H || {}),
    hasHumanBones: !!(H && H.humanBones),
    humanBoneKeys: (H && H.humanBones) ? Object.keys(H.humanBones).slice(0, 6) : [],
    humanBoneValueKeys: (H && H.humanBones) ? Object.keys(Object.values(H.humanBones)[0] || {}) : [],
    zeroCount: allNodes().length,
    handYLive: wp('leftHand') ? +wp('leftHand').y.toFixed(3) : null,
  };
  zero();
  diag.handYZero = wp('leftHand') ? +wp('leftHand').y.toFixed(3) : null;
  diag.footYZero = wp('leftFoot') ? +wp('leftFoot').y.toFixed(3) : null;
  diag.headYZero = wp('head') ? +wp('head').y.toFixed(3) : null;

  reset();
  const base = snap();
  const rel = (m) => ({
    lhY: +(m.leftHand.y - m.hips.y).toFixed(3), rhY: +(m.rightHand.y - m.hips.y).toFixed(3),
    lhX: +(m.leftHand.x - m.hips.x).toFixed(3), rhX: +(m.rightHand.x - m.hips.x).toFixed(3),
    lhZ: +(m.leftHand.z - m.hips.z).toFixed(3), rhZ: +(m.rightHand.z - m.hips.z).toFixed(3),
  });

  // 1) Kolları z ekseniyle sarkıtma taraması (T-pozundan aşağı)
  const armScan = [];
  for (let z = -2.4; z <= 2.4001; z += 0.1) {
    reset();
    rot('leftUpperArm', 0, 0, z);
    rot('rightUpperArm', 0, 0, -z);
    vrm.scene.updateMatrixWorld(true);
    armScan.push({ z: +z.toFixed(2), ...rel(snap()) });
  }

  // 2) Kolları x ekseniyle öne/arkaya savurma (sarkık pozdayken)
  const armSwingZ = armScan.reduce((best, r) => (r.lhY < best.lhY ? r : best), armScan[0]).z;
  const armScanX = [];
  for (let x = -0.9; x <= 0.9001; x += 0.1) {
    reset();
    rot('leftUpperArm', x, 0, armSwingZ);
    rot('rightUpperArm', x, 0, -armSwingZ);
    vrm.scene.updateMatrixWorld(true);
    armScanX.push({ x: +x.toFixed(2), ...rel(snap()) });
  }

  // 3) Bacak yanal salınımı (z) ve öne/geri (x)
  const legScanZ = [];
  for (let z = -0.6; z <= 0.6001; z += 0.1) {
    reset();
    rot('leftUpperLeg', 0, 0, z);
    rot('rightUpperLeg', 0, 0, z);
    vrm.scene.updateMatrixWorld(true);
    const m = snap();
    legScanZ.push({ z: +z.toFixed(2), lfX: +(m.leftFoot.x - m.hips.x).toFixed(3), rfX: +(m.rightFoot.x - m.hips.x).toFixed(3) });
  }
  const legScanX = [];
  for (let x = -0.6; x <= 0.6001; x += 0.1) {
    reset();
    rot('leftUpperLeg', x, 0, 0);
    rot('rightUpperLeg', x, 0, 0);
    vrm.scene.updateMatrixWorld(true);
    const m = snap();
    legScanX.push({ x: +x.toFixed(2), lfZ: +(m.leftFoot.z - m.hips.z).toFixed(3), rfZ: +(m.rightFoot.z - m.hips.z).toFixed(3) });
  }

  // 2b) Dirsek bükme ekseni (sarkık kolda x ekseni öne/arkaya, y burkar)
  const elbowScan = [];
  for (let e = -1.2; e <= 1.2001; e += 0.2) {
    reset();
    rot('leftUpperArm', 0, 0, armSwingZ);
    rot('rightUpperArm', 0, 0, -armSwingZ);
    rot('leftLowerArm', e, 0, 0);
    rot('rightLowerArm', e, 0, 0);
    vrm.scene.updateMatrixWorld(true);
    elbowScan.push({ e: +e.toFixed(1), ...rel(snap()) });
  }

  // 2c) Dirsek bükme ekseni taraması: x etkisiz çıktı → y ve z ayrı ölçülüyor
  const bendScan = (boneL, boneR, axis) => {
    const out = [];
    for (let e = -1.4; e <= 1.4001; e += 0.2) {
      reset();
      rot('leftUpperArm', 0, 0, -1.57);
      rot('rightUpperArm', 0, 0, 1.57);
      rot('leftUpperLeg', 0, 0, 0);
      const r = +e.toFixed(1);
      if (axis === 'x') { rot(boneL, r, 0, 0); rot(boneR, r, 0, 0); }
      else if (axis === 'y') { rot(boneL, 0, r, 0); rot(boneR, 0, -r, 0); }
      else { rot(boneL, 0, 0, r); rot(boneR, 0, 0, -r); }
      vrm.scene.updateMatrixWorld(true);
      const m = snap();
      out.push({
        e: r,
        lhY: +(m.leftHand.y - m.hips.y).toFixed(3), rhY: +(m.rightHand.y - m.hips.y).toFixed(3),
        lhZ: +(m.leftHand.z - m.hips.z).toFixed(3), rhZ: +(m.rightHand.z - m.hips.z).toFixed(3),
        lfY: +(m.leftFoot.y - m.hips.y).toFixed(3), lfZ: +(m.leftFoot.z - m.hips.z).toFixed(3),
      });
    }
    return out;
  };
  const elbowYScan = bendScan('leftLowerArm', 'rightLowerArm', 'y');
  const elbowZScan = bendScan('leftLowerArm', 'rightLowerArm', 'z');
  const kneeXScan = bendScan('leftLowerLeg', 'rightLowerLeg', 'x');
  const kneeYScan = bendScan('leftLowerLeg', 'rightLowerLeg', 'y');

  // 4) Yanal eğilme işareti: hips.z = +0.2 iken baş hangi yöne gider?
  reset();
  rot('hips', 0, 0, 0.2);
  vrm.scene.updateMatrixWorld(true);
  const tilt = snap();
  restore();

  return {
    ok: true,
    diag,
    base,
    armScan,
    armSwingZ,
    armScanX,
    elbowScan,
    elbowYScan,
    elbowZScan,
    kneeXScan,
    kneeYScan,
    legScanZ,
    legScanX,
    tilt: {
      hipsZ: 0.2,
      dxHead: +(tilt.head.x - base.head.x).toFixed(3),
      dyHead: +(tilt.head.y - base.head.y).toFixed(3),
      dxLeftFoot: +(tilt.leftFoot.x - base.leftFoot.x).toFixed(3),
    },
  };
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765/")
    ap.add_argument("--size", default="300x450")
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()
    w, h = (int(x) for x in args.size.lower().split("x"))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": w, "height": h})
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("window.__lucy && window.__lucy.ready === true",
                                   timeout=int(args.timeout * 1000))
        except Exception:
            err = page.evaluate("() => (window.__lucy ? 'lucy var ama hazır değil' : 'window.__lucy yok')")
            print(json.dumps({"ok": False, "error": err}, ensure_ascii=False, indent=2))
            browser.close()
            return 1
        data = page.evaluate(PROBE_JS)
        browser.close()

    if not data.get("ok"):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 1

    arm = data["armScan"]
    best = min(arm, key=lambda r: r["lhY"])
    data["summary"] = {
        "kol_en_asagi_z": best["z"],
        "ele_hips_gore_y": best["lhY"],
        "ele_hips_gore_x": best["lhX"],
        "bacak_yanal_z_+0.3": next((r for r in data["legScanZ"] if abs(r["z"] - 0.3) < 1e-6), None),
        "bacak_onde_x_+0.2": next((r for r in data["legScanX"] if abs(r["x"] - 0.2) < 1e-6), None),
        "hips_z_+0.2_bas_dx": data["tilt"]["dxHead"],
    }
    print(json.dumps(data["summary"], ensure_ascii=False, indent=2))
    out = ROOT / "data" / "pet_bone_probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTam tarama: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

