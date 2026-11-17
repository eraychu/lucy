"""`core/pet_physics.py` birim testleri (Qt gerekmez).

Çalıştırma:  .venv\\Scripts\\python.exe tests\\pet_physics_test.py
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import pet_physics as pp


def _simulate_depth(cur, target, dt=1 / 60.0, max_t=10.0, rate=pp.DEPTH_RATE):
    t = 0.0
    frames = 0
    prev = cur
    while t < max_t:
        cur, done = pp.depth_step(cur, target, dt, rate=rate)
        frames += 1
        t += dt
        # Hedefi asla aşmamalı (yön ne olursa olsun)
        if target >= prev:
            assert cur <= target + 1e-9, f"aşma: {cur} > {target}"
        else:
            assert cur >= target - 1e-9, f"aşma: {cur} < {target}"
        prev = cur
        if done:
            break
    return cur, t, frames


def main():
    results = []

    # 1) Derinlik: yaklaşma 1.0 -> DEPTH_MAX, ~1.2-2.2 s, aşma yok
    d, t, frames = _simulate_depth(1.0, pp.DEPTH_MAX)
    assert abs(d - pp.DEPTH_MAX) < 1e-6, f"derinlik hedefe ulaşmadı: {d}"
    assert 0.9 <= t <= 2.6, f"yaklaşma süresi beklenen aralıkta değil: {t:.2f}s"
    results.append(f"1. [PASS] depth_step yaklaşma {t:.2f}s / {frames} kare")

    # 2) Derinlik: uzaklaşma 1.0 -> DEPTH_MIN
    d2, t2, _ = _simulate_depth(1.0, pp.DEPTH_MIN)
    assert abs(d2 - pp.DEPTH_MIN) < 1e-6, f"uzaklaşma hedefe ulaşmadı: {d2}"
    assert 0.7 <= t2 <= 2.6, f"uzaklaşma süresi beklenen aralıkta değil: {t2:.2f}s"
    results.append(f"2. [PASS] depth_step uzaklaşma {t2:.2f}s")

    # 3) Hedefte kalma: done=True, değer değişmez
    same, done = pp.depth_step(pp.DEPTH_NEUTRAL, pp.DEPTH_NEUTRAL, 0.016)
    assert done and same == pp.DEPTH_NEUTRAL
    results.append("3. [PASS] depth_step hedefte sabit")

    # 4) Pencere yüksekliği eşlemesi: 450 tabanında 387 / 450 / 549
    h_far = pp.window_height(pp.DEPTH_MIN, 450)
    h_mid = pp.window_height(pp.DEPTH_NEUTRAL, 450)
    h_near = pp.window_height(pp.DEPTH_MAX, 450)
    assert (h_far, h_mid, h_near) == (387, 450, 549), (h_far, h_mid, h_near)
    # Kısa ekran kırpması
    assert pp.window_height(pp.DEPTH_MAX, 450, max_h=500) == 500
    assert pp.window_height(pp.DEPTH_MIN, 450, min_h=400) == 400
    results.append(f"4. [PASS] window_height {h_far}/{h_mid}/{h_near} + kırpma")

    # 5) Perspektif: piksel boyu pencerele doğru orantılı ve artan sıralı
    px = [pp.px_height(h) for h in (h_far, h_mid, h_near)]
    assert px[0] < px[1] < px[2], px
    assert abs(px[2] / px[0] - h_near / h_far) < 1e-9, "orantı bozuk"
    assert abs(pp.px_height(450) - 446.4) < 0.6, pp.px_height(450)
    results.append(f"5. [PASS] px_height {px[0]:.1f}/{px[1]:.1f}/{px[2]:.1f}")

    # 6) EMA: hedefi aşmaz, monotondur, τ=18ms'de ~%63 ilerler
    e = pp.Ema(0.0, tau=0.018)
    prev = 0.0
    for _ in range(120):
        v = e.step(100.0, 1 / 60.0)
        assert v >= prev - 1e-12 and v <= 100.0 + 1e-12, (v, prev)
        prev = v
    assert abs(v - 100.0) < 0.5, v
    e2 = pp.Ema(0.0, tau=0.018)
    assert abs(e2.step(100.0, 0.018) - 63.2) < 1.0, e2.value
    results.append(f"6. [PASS] Ema hedefe yakinsiyor (v={v:.2f}, 1tau={e2.value:.1f})")

    # 7) Kritik sönüm: aşma yok + kare hızından bağımsız
    def run(omega, dt, steps):
        pos, vel = 0.0, 0.0
        peak = 0.0
        for _ in range(steps):
            pos, vel = pp.critically_damped(pos, vel, 1.0, dt, omega)
            peak = max(peak, pos)
        return pos, vel, peak

    p30, v30, peak30 = run(16.0, 1 / 30.0, 60)
    p120, v120, peak120 = run(16.0, 1 / 120.0, 240)
    assert abs(p30 - p120) < 1e-6 and abs(v30 - v120) < 1e-6, (p30, p120)
    assert abs(p30 - 1.0) < 1e-3, p30
    assert peak30 <= 1.0 + 1e-9, f"kritik sönümde aşma: {peak30}"
    results.append(f"7. [PASS] critically_damped aşmasız + dt bağımsız ({p30:.6f})")

    # 8) Hız kırpma
    assert pp.clamp_velocity(99999) == 6000.0
    assert pp.clamp_velocity(-99999) == -6000.0
    assert pp.clamp_velocity(12.5) == 12.5
    results.append("8. [PASS] clamp_velocity")

    # 9) Sallanma büyüklüğü makul: 800 px/s taşımada tahmini yatay sapma
    lean = pp.clamp(800 / 1400.0, -0.34, 0.34)
    hip_h = 0.90
    lateral_m = hip_h * math.sin(abs(lean))
    assert 0.20 <= lateral_m <= 0.31, lateral_m
    results.append(f"9. [PASS] lean(800px/s)={lean:.3f} rad -> {lateral_m * 100:.1f} cm sapma")

    print("\n".join(results))
    print("\nTÜM PET FİZİK TESTLERİ BAŞARIYLA GEÇTİ (9/9).")


if __name__ == "__main__":
    main()
