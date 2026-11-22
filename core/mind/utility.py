"""Y1 yasam motoru (ADR-058) - fayda matematigi: egriler, birlestirme, bantli secim.

Saf matematik: saat, kota, sayac yok; zaman disaridan verilir, rastgelelik disaridan verilen `random.Random` ile gelir.
Egri sekilleri persona'dan (`ic_dunya.yasam.egriler`) okunur; bozuk/eksik tanim yedek egriye duser.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Mapping, Sequence

EGRI_TURLERI = ("dogrusal", "kuvvet", "lojistik", "ters_lojistik")
_BANT_UST = 0.5  # muhendislik sigortasi: bant en fazla yari


def _sonlu(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _kisit(v: float) -> float:
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v


@dataclass(frozen=True)
class Egri:
    tur: str
    a: float
    b: float = 0.0


def egri(spec: Mapping | None, yedek: Egri) -> Egri:
    """Persona tanimindan egri uret; bilinmeyen tur, sonlu olmayan/eksik parametre -> yedek."""
    try:
        if not isinstance(spec, Mapping):
            return yedek
        tur = spec.get("tur")
        if tur not in EGRI_TURLERI:
            return yedek
        a = spec.get("a")
        b = spec.get("b", 0.0)
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or not _sonlu(a) or not _sonlu(b):
            return yedek
        if tur == "kuvvet" and a <= 0:
            return yedek
        return Egri(tur, float(a), float(b))
    except (TypeError, ValueError, AttributeError, KeyError):
        return yedek


def _lojistik(a: float, b: float, x: float) -> float:
    z = -a * (x - b)
    if z > 60.0:
        return 0.0
    if z < -60.0:
        return 1.0
    return 1.0 / (1.0 + math.exp(z))


def uygula(e: Egri, x: float) -> float:
    """x once [0,1]'e kirpilir (sonlu degilse 0); sonuc [0,1]."""
    x = _kisit(float(x)) if _sonlu(x) else 0.0
    if e.tur == "dogrusal":
        y = e.a * x + e.b
    elif e.tur == "kuvvet":
        y = x ** e.a if e.a > 0 else x
    elif e.tur == "lojistik":
        y = _lojistik(e.a, e.b, x)
    elif e.tur == "ters_lojistik":
        y = 1.0 - _lojistik(e.a, e.b, x)
    else:
        y = 0.0
    return _kisit(y) if _sonlu(y) else 0.0


def birlestir(degerler: Sequence[float], kip: str) -> float:
    """"ve": biri <= 0 ise 0, yoksa geometrik ortalama (bilesen sayisi cezalandirmaz); "veya": 1 - prod(1 - v)."""
    if kip not in ("ve", "veya"):
        raise ValueError(f"bilinmeyen kip: {kip!r}")
    v = [_kisit(float(d)) if _sonlu(d) else 0.0 for d in degerler]
    if not v:
        return 0.0
    if kip == "ve":
        if any(d <= 0.0 for d in v):
            return 0.0
        p = 1.0
        for d in v:
            p *= d
        return _kisit(p ** (1.0 / len(v)))
    p = 1.0
    for d in v:
        p *= 1.0 - d
    return _kisit(1.0 - p)


@dataclass(frozen=True)
class Puanli:
    ad: str
    skor: float
    katkilar: tuple[tuple[str, float], ...] = ()


def sec(adaylar: Sequence[Puanli], bant: float, keskinlik: float, rng: random.Random) -> Puanli | None:
    """En iyi skorun `bant` payi icindekiler arasindan skor**keskinlik agirlikli tek zar."""
    puan = [(p, p.skor if _sonlu(p.skor) else 0.0) for p in adaylar]
    if not puan:
        return None
    e = max(s for _, s in puan)
    if e <= 0.0:
        return None
    b = _kisit(float(bant)) if _sonlu(bant) else 0.0
    b = min(b, _BANT_UST)
    k = float(keskinlik) if _sonlu(keskinlik) else 1.0
    havuz = [(p, s) for p, s in puan if s > 0.0 and s >= e * (1.0 - b)]
    if not havuz:
        return None
    agirlik = [s ** k for _, s in havuz]
    toplam = sum(agirlik)
    if not (toplam > 0.0 and math.isfinite(toplam)):
        return havuz[0][0]
    r = rng.random() * toplam
    acc = 0.0
    for (p, _), w in zip(havuz, agirlik):
        acc += w
        if r < acc:
            return p
    return havuz[-1][0]


def en_cok_katki(p: Puanli, n: int = 2) -> list[str]:
    """Egriden sonra en yuksek degerli n bilesenin adi (buyukten kucuge; esitlikte sira korunur)."""
    sirali = sorted(p.katkilar, key=lambda kv: -kv[1])
    return [ad for ad, _ in sirali[: max(0, n)]]


def en_zayif(p: Puanli) -> str | None:
    if not p.katkilar:
        return None
    return min(p.katkilar, key=lambda kv: kv[1])[0]
