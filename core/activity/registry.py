"""Etkinlik türleri kaydı (Activity Registry).

Her etkinlik TÜRÜ burada bir kez tanımlanır; yeni bir yetenek (araştırma, okuma, kodlama, tarayıcı…)
yalnız `register_kind(...)` ile katılır — makine ya da olay sözleşmesi değişmez.

Katmanlar:
  * "focus"      — dikkat isteyen etkinlikler. Aynı anda birden çoğu kayıtlı olabilir; en yüksek
                   öncelikli olan ODAKTIR, diğerleri DURAKLATILMIŞ sayılır ve odak bitince kendiliğinden
                   devam eder (ör. sohbet videoyu duraklatır).
  * "background" — arka planda eşzamanlı yürüyebilenler (ör. görevler). Odağı etkilemez.

`implemented=False` türler tanımlıdır ama bugün kanıt besleyicisi yoktur (docs/ARCHITECTURE.md ★).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

LAYERS = ("focus", "background")


@dataclass(frozen=True)
class KindSpec:
    kind: str
    label: str                 # prompt'taki durum cümlesi; {user} persona kullanıcı adıyla doldurulur
    layer: str = "focus"
    priority: int = 50         # yalnız focus katmanında anlamlı; büyük olan odak olur
    evidence_ttl: float = 15.0  # kanıt bu kadar sn tazelenmezse kaynağına yeniden sorulur (probe)
    description: str = ""
    implemented: bool = False  # bugün gerçek bir kanıt besleyicisi var mı?


_LOCK = threading.Lock()
_KINDS: dict[str, KindSpec] = {}


def register_kind(spec: KindSpec) -> KindSpec:
    """Yeni etkinlik türü ekle (aynı ad ikinci kez gelirse günceller)."""
    if not spec.kind or not spec.kind.replace("_", "").isalnum():
        raise ValueError(f"geçersiz etkinlik türü: {spec.kind!r}")
    if spec.layer not in LAYERS:
        raise ValueError(f"geçersiz katman: {spec.layer!r}")
    with _LOCK:
        _KINDS[spec.kind] = spec
    return spec


def get_kind(kind: str) -> KindSpec | None:
    with _LOCK:
        return _KINDS.get(str(kind or ""))


def kinds() -> dict[str, KindSpec]:
    with _LOCK:
        return dict(_KINDS)


# ---- Yerleşik türler ----
# "resting" bir örnek değildir: hiçbir etkinlik yokken geçerli olan varsayılan durumdur.
RESTING = KindSpec("resting", "Dinleniyorum.", layer="focus", priority=0,
                   description="kanıtlı hiçbir etkinlik yok", implemented=True)

BUILTIN = (
    KindSpec("conversing", "{user} ile konuşuyorum.", priority=80, evidence_ttl=150.0,
             description="kullanıcı yazdı/konuştu (user.activity); Lucy cevap verdikçe tazelenir",
             implemented=True),
    KindSpec("watching", "Bir video izliyorum.", priority=40, evidence_ttl=20.0,
             description="video dinleme açık VE sistem sesi son 20 sn içinde gerçekten çalıyor",
             implemented=True),
    KindSpec("working", "Bir görev üzerinde çalışıyorum.", layer="background", evidence_ttl=10.0,
             description="arka plan görevi gerçekten çalışıyor (core/tasks.py)", implemented=True),
    # Adım 4 Görev 10 (S4.3): Lucy'nin kendi işi; kanıt = görev motorunun görev kaydı (aşaması etkin, iş parçacığı canlı).
    KindSpec("own_work", "Kendi isteğimle bilgisayarda bir iş yapıyorum.", layer="background", evidence_ttl=10.0,
             description="Lucy'nin kendi işi görev motorunda gerçekten sürüyor (core/mind/autonomy)", implemented=True),
    # Planlı türler (besleyici yok; Aşama 3/7 ile bağlanacak):
    KindSpec("reading", "Bir şey okuyorum.", priority=40, description="içerik okuma"),
    KindSpec("researching", "Bir konuyu araştırıyorum.", priority=45, description="tarayıcı/web araştırması"),
    KindSpec("browsing", "Tarayıcıda geziniyorum.", priority=35, description="tarayıcı kullanımı"),
    KindSpec("coding", "Kod üzerinde çalışıyorum.", priority=45, description="kod yazma/düzenleme"),
    KindSpec("listening_music", "Müzik dinliyorum.", priority=30, description="müzik çalma"),
    KindSpec("sleeping", "Uyuyorum.", priority=10, description="uyku modu"),
)

register_kind(RESTING)
for _spec in BUILTIN:
    register_kind(_spec)
