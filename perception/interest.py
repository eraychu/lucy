"""0 token "ilginçlik" skoru — LLM çağırmadan "şu an bakmaya değer bir şey oluyor mu?".

Saf fonksiyonlar; girdiler halkalardan gelir, test sentetik değerlerle yapılır.

Bileşenler (her biri 0..1):
  * sahne   : ekran farkı (küçük kıpırtı 0, büyük sahne değişimi 1)
  * ses     : ses sürprizi (seviye / ortamın normali) + ani başlangıç (kahkaha, bağırma, müzik girişi)
  * yenilik : görüntü son dakikalarda hiç görülmemiş (dHash Hamming mesafesi)
  * başlık  : az önce yeni bir pencereye/sekmeye geçildi
Birleşim "en az biri güçlüyse yüksek" (1 - Π(1 - w·c)); ardından sönümler:
  * kullanıcı Lucy'yle konuşuyorsa (zaten dikkati sohbette) × 0.3
  * az önce ilginç an yakalandıysa (alışma) × 0.4
"""
from __future__ import annotations

from dataclasses import dataclass, field

WEIGHTS = {"sahne": 0.55, "ses": 0.65, "yenilik": 0.5, "başlık": 0.35}


def _clamp(x: float) -> float:
    return 0.0 if x <= 0 else 1.0 if x >= 1 else float(x)


@dataclass(frozen=True)
class Interest:
    score: float
    parts: dict = field(default_factory=dict)
    reasons: tuple = ()


def scene_part(diff: float) -> float:
    return _clamp((float(diff) - 0.03) / 0.15)


def audio_part(level: float, surprise: float, onset: float) -> float:
    if level < 0.004:  # sessizlik: ses yok sayılır
        return 0.0
    return _clamp(0.6 * _clamp((surprise - 1.5) / 2.5) + 0.4 * _clamp((onset - 2.0) / 4.0))


def novelty_part(hamming_to_known: int) -> float:
    return _clamp((int(hamming_to_known) - 8) / 16.0)


def title_part(sec_since_title_change: float) -> float:
    return 1.0 if sec_since_title_change < 4.0 else 0.0


def score(*, diff: float, level: float, surprise: float, onset: float, novelty_hamming: int,
          sec_since_title_change: float, user_chatting: bool = False,
          sec_since_last_trigger: float = 1e9) -> Interest:
    parts = {
        "sahne": scene_part(diff),
        "ses": audio_part(level, surprise, onset),
        "yenilik": novelty_part(novelty_hamming),
        "başlık": title_part(sec_since_title_change),
    }
    keep = 1.0
    for k, v in parts.items():
        keep *= 1.0 - WEIGHTS[k] * v
    s = 1.0 - keep
    reasons = [f"{k} {v:.2f}" for k, v in parts.items() if v >= 0.3]
    if user_chatting:
        s *= 0.3
        reasons.append("sohbet sürüyor ×0.3")
    if sec_since_last_trigger < 20.0:
        s *= 0.4
        reasons.append("az önce ilginç an ×0.4")
    return Interest(round(s, 3), {k: round(v, 2) for k, v in parts.items()}, tuple(reasons))
