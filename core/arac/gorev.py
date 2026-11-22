"""Background task / multi-step plan tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})
_BEYIN_TAM = frozenset({"beyin_tam"})


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


ARACLAR = (
    Arac(
        ad='start_background_task',
        tarif=('Uzun sürecek bir işi (paket kurma, kod yazma/test, çok adımlı dosya/araştırma) arka plana atar; ön '
               'yüzde sohbet kesintisiz devam eder.'),
        sema={'type': 'object',
              'properties': {'task_prompt': {'type': 'string',
                                             'description': 'Arka plan ajanının eksiksiz yapacağı görev talimatı.'},
                             'title': {'type': 'string',
                                       'description': "Kısa görev başlığı (ör: 'Test betiği oluşturma')."}},
              'required': ['task_prompt']},
        yurut=_eski('start_background_task'),
        etki='gorev',
        aileler=('arka_plan',),
        kanallar=_BEYIN, grup='yerlesik', sira=220,
    ),
    Arac(
        ad='list_background_tasks',
        tarif='Arka planda çalışan veya tamamlanan görevlerin ID, durum ve ilerleme bilgisini listeler.',
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('list_background_tasks'),
        etki='okuma',
        aileler=('is_yonetimi',),
        kanallar=_BEYIN, grup='yerlesik', sira=230,
    ),
    Arac(
        ad='cancel_background_task',
        tarif="Belirtilen ID'deki (ör: 'T1') arka plan görevini iptal eder.",
        sema={'type': 'object',
              'properties': {'task_id': {'type': 'string', 'description': "İptal edilecek görev ID'si (ör: 'T1')."}},
              'required': ['task_id']},
        yurut=_eski('cancel_background_task'),
        etki='gorev',
        aileler=('is_yonetimi',),
        kanallar=_BEYIN, grup='yerlesik', sira=240,
    ),
    Arac(
        ad='run_multistep_plan',
        tarif=('Birden fazla uygulamayı veya adımı içeren karmaşık bir hedefi (örn: dosyayı bul, veriyi çıkar, '
               'kaydet) alt adımlara böler, her adımda hata olursa otonom B planını devreye sokarak yürütür.'),
        sema={'type': 'object',
              'properties': {'goal': {'type': 'string', 'description': 'Tamamlanacak çok adımlı karmaşık hedef.'}},
              'required': ['goal']},
        yurut=_eski('run_multistep_plan'),
        etki='gorev',
        kanallar=_BEYIN_TAM, grup='otonom', sira=90,
    ),
)
