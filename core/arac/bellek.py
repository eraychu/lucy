"""Memory tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


ARACLAR = (
    Arac(
        ad='forget_all_memory',
        tarif=("Lucy'nin belleğini KALICI olarak siler: konuşma geçmişi, özetler, pano geçmişi, bilgi grafiği. "
               "Hatırlatmalar, rutinler ve ayarlar kalır. GERİ ALINAMAZ; her zaman Eray'ın onayıyla çalışır. Yalnız "
               'Eray belleğinin tamamen silinmesini açıkça isterse kullan (tek bir şeyi unutmak için DEĞİL). '
               'Sonuçtaki silinen kayıt sayısını dürüstçe söyle.'),
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('forget_all_memory'),
        etki='bellek_silme',
        aileler=('unutma',),
        kanallar=_BEYIN, grup='yerlesik', sira=100,
    ),
)
