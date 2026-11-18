"""Animasyon paketi + seçim testleri (Qt/three.js gerekmez).

Doğrular:
  * RKAP paketinde gerçekten 87 klip var.
  * `Sitting_idle.vrma` sandalye/kenar oturmasıdır (kalça düşer, uyluk ~-86°).
    Üç aday dosya (mixamo, female_locomotion_pack) birebir aynıdır → dosya adı
    değiştirmek sorunu çözmez; hizalama Python tarafında yapılır.
  * Okşanma havuzu gerçek `headpat*` kliplerini kullanır; `happy hand gesture`
    artık okşama havuzunda YOK.

Çalıştırma: python tests\\anim_pack_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import anim_pack_inspect as pack

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    raw, index, base = pack.load()
    clips = index["clips"]
    hips_h = float(index["hipsHeight"])
    check("paket: 87 klip", len(clips) == 87, str(len(clips)))
    check("paket: 4 bayt hizalı başlık", base % 4 == 0, str(base))

    # --- Oturma klipleri: gerçek sandalye oturması mı? ---
    sit_keys = [
        "animations/vrma_gen/mixamo/Sitting.vrma",
        "animations/vrma_gen/mixamo/Sitting_idle.vrma",
        "animations/vrma_gen/mixamo/female_locomotion_pack/Sitting_idle.vrma",
        "animations/vrma_gen/mixamo/female_locomotion_pack/Stand To Sit.vrma",
        "animations/vrma_gen/mixamo/female_locomotion_pack/Sit To Stand.vrma",
    ]
    for key in sit_keys:
        check(f"oturma klibi var: {key.split('/')[-1]}", key in clips)

    def mid(key: str):
        c = clips[key]
        d = float(c["d"])
        ys = pack.hips_y(raw, base, c, hips_h)
        q = {b: pack.quat_at(raw, base, c, b, d * 0.5) for b in
             ("leftUpperLeg", "leftLowerLeg", "hips")}
        e = {b: pack.euler_deg(v) for b, v in q.items() if v}
        return ys, e

    ys, e = mid("animations/vrma_gen/mixamo/Sitting_idle.vrma")
    check("Sitting_idle: kalça ayaklardan ~0.52 m yukarıda", 0.50 <= ys[0] <= 0.62, f"{ys[0]:.3f}")
    check("Sitting_idle: uyluk yatay (X <= -75°)", e["leftUpperLeg"][0] <= -75, str(e["leftUpperLeg"]))
    check("Sitting_idle: baldır aşağı (X >= 70°)", e["leftLowerLeg"][0] >= 70, str(e["leftLowerLeg"]))

    # Adaylar birebir aynı mı? (aynı keyframe değerleri)
    ref = mid("animations/vrma_gen/mixamo/Sitting_idle.vrma")
    for alt in ("animations/vrma_gen/mixamo/Sitting.vrma",
                "animations/vrma_gen/mixamo/female_locomotion_pack/Sitting_idle.vrma"):
        other = mid(alt)
        same = (abs(ref[0][0] - other[0][0]) < 1e-4 and
                all(abs(a - b) < 0.2 for a, b in zip(ref[1]["leftUpperLeg"], other[1]["leftUpperLeg"])))
        check(f"oturma adayı aynı poz: {alt.split('/')[-1]}", same)

    # Geçiş klibi: ayakta (hips ~0.99) başlar, oturur (~0.53) biter.
    t_ys, _ = mid("animations/vrma_gen/mixamo/female_locomotion_pack/Stand To Sit.vrma")
    check("Stand To Sit: yüksekten alçağa", t_ys[0] > 0.9 and min(t_ys) < 0.6,
          f"start={t_ys[0]:.2f} min={min(t_ys):.2f}")

    # --- Okşanma klipleri ---
    pet_keys = [
        "animations/vrma/headpat1.vrma",
        "animations/vrma_xr/headpat_cover.vrma",
        "animations/vrma_xr/touch_ears.vrma",
        "animations/vrma_xr/headpat_swat.vrma",
        "animations/vrma_xr/stop_it.vrma",
        "animations/vrma_gen/mixamo/Bashful.vrma",
        "animations/vrma_gen/mixamo/Happy.vrma",
    ]
    for key in pet_keys:
        check(f"okşanma klibi var: {key.split('/')[-1]}", key in clips)

    # headpat1: baş öne eğik (X > 5°) — okşanma tepkisi.
    _, he = mid("animations/vrma/headpat1.vrma")
    check("headpat1: baş öne eğilir", he and pack.quat_at(raw, base, clips["animations/vrma/headpat1.vrma"], "head", 1.85) and
          pack.euler_deg(pack.quat_at(raw, base, clips["animations/vrma/headpat1.vrma"], "head", 1.85))[0] > 5.0,
          str(he.get("leftUpperLeg")))

    # --- Frontend kaynak denetimleri ---
    ic = (ROOT / "frontend/js/vrm/interactionController.js").read_text(encoding="utf-8")
    sg = (ROOT / "frontend/js/vrm/speechGesture.js").read_text(encoding="utf-8")
    tuner = (ROOT / "frontend/js/vrm/springBoneTuner.js").read_text(encoding="utf-8")
    colliders = (ROOT / "frontend/js/vrm/springColliders.js").read_text(encoding="utf-8")
    avatar = (ROOT / "frontend/js/avatar.js").read_text(encoding="utf-8")
    runner = "".join(p.read_text(encoding="utf-8") for p in [ROOT / "run_jarvis3d.py", *sorted((ROOT / "body").glob("*.py"))])

    check("petting havuzu: headpat1 kullanılır", "animations/vrma/headpat1.vrma" in ic)
    check("petting havuzu: eski el-jesti klibi oynatılmıyor", "happy hand gesture.vrma" not in ic)
    check("konuşma jestinde happy hand kalabilir", "happy hand gesture" in sg)
    check("etek gravityPower 0.45 (kilitli tuner)", "gravityPower: 0.45" in tuner)
    check("etek crouch bias kodu", "crouchBias" in tuner and "setCrouch" in tuner)
    check("collider yarıçapı küçültüldü", "LEG_RADII = [0.042, 0.046, 0.042]" in colliders)
    check("hitTest: Box3 cache (modelBounds)", "function modelBounds" in avatar and
          "boundsPose === posture" in avatar)
    check("hitTest: raycast 90 ms", "> 90" in ic)
    check("oturma: LEDGE_SIT_DROP_RATIO", "LEDGE_SIT_BASE_RATIO = 0.29" in runner
          and "LEDGE_SIT_DROP_RATIO = LEDGE_SIT_BASE_RATIO + LEDGE_FOOT_LIFT" in runner)
    check("oturma: seat_drop kullanımı",
          "seat_drop=drop" in runner and "_ledge_seat_drop_px" in runner,
          "seat_drop=drop / _ledge_seat_drop_px")

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM ANİMASYON PAKETİ TESTLERİ GEÇTİ ({len(RESULTS) - len(FAILS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
