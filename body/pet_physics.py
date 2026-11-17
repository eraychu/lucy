"""Masaüstü pet penceresinin fizik matematiği (Qt'den bağımsız).

Bu modül bilinçli olarak **saf fonksiyonlar** içerir; böylece Qt/QWebEngine
açmadan `tests/pet_physics_test.py` ile doğrulanabilir.

İçerik:
  * Derinlik (ileri/geri yürüme) ölçeklendirmesi: `depth_step`, `window_height`
  * Perspektif doğrulaması: `px_height` (kamera pencereye sığdırdığı için
    karakterin piksel boyu pencere yüksekliğiyle doğru orantılıdır)
  * Pencere takibi: `Ema` (birinci mertebe, gecikmeli ama aşmayan filtre)
  * Sallanma: `critically_damped` (Juckett analitik çözümü — kritik sönüm)

Neden pencere YÜKSEKLİĞİ büyütülür?
  `placeCamera()` kamerayı pencereye göre sığdırır. Genişlik büyütmek yalnızca
  `aspect`'i değiştirir (karakter piksel boyu sabit kalır). Yükseklik büyütmek
  ise görünür dünya yüksekliğini pencereye eşlediği için karakteri **orantılı
  olarak büyütür**: px_height = h / (1 + pad). Alt kenar görev çubuğunda sabit
  tutulduğu için ayaklar yerinde kalır.
"""
from __future__ import annotations

import math

# Derinlik aralığı: 1.0 = nötr (pencere 300x450), >1 yakın, <1 uzak.
DEPTH_MIN = 0.86
DEPTH_NEUTRAL = 1.0
DEPTH_MAX = 1.22
# Saniyedeki derinlik değişimi (yürüme hızıyla uyumlu ~1.2 s'lik geçiş).
DEPTH_RATE = 0.16
# Geçişin sonunda yumuşak oturma mesafesi (derinlik birimi).
DEPTH_SOFT = 0.04


def clamp(value: float, lo: float, hi: float) -> float:
    """Değeri [lo, hi] aralığına sıkıştır."""
    return lo if value < lo else hi if value > hi else value


def smoothstep(t: float) -> float:
    """0..1 arasında yumuşak (3t²-2t³) geçiş."""
    t = clamp(float(t), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def depth_step(cur: float, target: float, dt: float,
               rate: float = DEPTH_RATE, soft: float = DEPTH_SOFT) -> tuple[float, bool]:
    """Derinliği hedefe doğru sabit hızda yaklaştır.

    Dönüş: (yeni_derinlik, hedefe_ulaştı_mı). Hedefi **asla aşmaz**; son `soft`
    mesafede hız azalır (yürümenin bitişinde yumuşak oturma).
    """
    cur = float(cur)
    target = float(target)
    dt = max(0.0, float(dt))
    remaining = target - cur
    if abs(remaining) <= 1e-4 or dt <= 0.0:
        return (target if abs(remaining) <= 1e-4 else cur), abs(remaining) <= 1e-4
    # Uçlarda yavaşla: kalan mesafe `soft`'tan küçükse hız oransal düşer.
    k = 0.30 + 0.70 * smoothstep(abs(remaining) / max(1e-6, soft))
    step = min(abs(remaining), max(0.0, rate) * dt * k)
    cur += math.copysign(step, remaining)
    done = abs(target - cur) <= 1e-4
    if done:
        cur = target
    return cur, done


def window_height(depth: float, base_h: int, max_h: int | None = None,
                  min_h: int | None = None) -> int:
    """Derinliğe karşılık pencere yüksekliği (alt kenar sabit kalacak şekilde).

    `max_h` verilirse (monitörün kullanılabilir yüksekliği) kırpılır; böylece
    kısa ekranlarda pencere ekran dışına taşmaz.
    """
    base_h = max(1, int(base_h))
    h = int(round(base_h * clamp(float(depth), 0.5, 1.6)))
    if min_h is not None:
        h = max(int(min_h), h)
    if max_h is not None:
        h = min(int(max_h), h)
    return max(1, h)


def px_height(h: int, pad: float = 0.008) -> float:
    """Kadraj doğrulaması: karakterin beklenen piksel yüksekliği.

    `pad`, `placeCamera()` içindeki dikey paydır (0.008 → %0.8).
    """
    return float(h) / (1.0 + max(0.0, float(pad)))


class Ema:
    """Birinci mertebe alçak geçiren filtre — pencere takibi / hız yumuşatma.

    İkinci mertebe (yay) yerine EMA kullanılıyor: hedefi asla aşmaz, durduğunda
    kalıcı gecikme (steady-state lag) yaratmaz, sürüklemede titreme yapmaz.

    Not: yalnızca "gk" hissi için τ≈18 ms; hareketin kendisi gecikmesiz
    görünür (2000 px/s'de ≈36 px).
    """

    __slots__ = ("value", "tau")

    def __init__(self, value: float = 0.0, tau: float = 0.018):
        self.value = float(value)
        self.tau = max(1e-4, float(tau))

    def reset(self, value: float = 0.0) -> None:
        self.value = float(value)

    def step(self, target: float, dt: float) -> float:
        dt = max(0.0, float(dt))
        if dt <= 0.0:
            return self.value
        alpha = 1.0 - math.exp(-dt / self.tau)
        self.value += (float(target) - self.value) * alpha
        return self.value


def clamp_velocity(v: float, max_abs: float = 6000.0) -> float:
    """Hız sıçramalarını (imleç ışınlanması, teleport) sınırla."""
    return clamp(float(v), -abs(float(max_abs)), abs(float(max_abs)))


def critically_damped(pos: float, vel: float, target: float, dt: float,
                      omega: float = 16.0) -> tuple[float, float]:
    """Kritik sönümlü yayın (ζ=1) kapalı-form adımı.

    x(t) = (x₀ + (v₀ + ωx₀)·t)·e^(−ωt)
    v(t) = (v₀ − ω·(v₀ + ωx₀)·t)·e^(−ωt)

    Kare hızından bağımsızdır (dt ne olursa olsun aynı yörünge).
    """
    dt = max(0.0, float(dt))
    if dt <= 0.0:
        return float(pos), float(vel)
    w = max(1e-4, float(omega))
    x0 = float(pos) - float(target)
    v0 = float(vel)
    e = math.exp(-w * dt)
    b = v0 + w * x0
    x = (x0 + b * dt) * e
    v = (v0 - w * b * dt) * e
    return float(target) + x, v
