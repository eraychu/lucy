"""Scheduled-job tools.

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
        ad='schedule_job',
        tarif=("Hatırlatma ('reminder') veya otonom arka plan görevi ('task') kurar. Zaman ya göreli (delay_minutes) "
               'ya da mutlak (run_at) verilir; istenirse periyodik tekrarlar.'),
        sema={'type': 'object',
              'properties': {'title': {'type': 'string', 'description': 'Kısa başlık.'},
                             'delay_minutes': {'type': 'number',
                                               'description': 'Kaç dakika sonra çalışacağı (ör: 15 veya 0.5). run_at '
                                                              'verilmişse gerekmez.'},
                             'run_at': {'type': 'string',
                                        'description': "Mutlak yerel zaman: 'YYYY-MM-DD HH:MM' (ya da bugün/yarın "
                                                       "için 'HH:MM'). [ŞU AN] bilgisinden hesapla."},
                             'kind': {'type': 'string',
                                      'enum': ['reminder', 'task'],
                                      'description': "'reminder' = sesli hatırlatma, 'task' = otonom ajan görevi."},
                             'payload': {'type': 'string',
                                         'description': "reminder için Eray'a SÖYLENECEK nihai cümle; task için "
                                                        'ajanın yapacağı görev talimatı.'},
                             'repeat_minutes': {'type': 'number',
                                                'description': 'Tekrar aralığı (0 = tek seferlik).'}},
              'required': ['title', 'payload']},
        yurut=_eski('schedule_job'),
        etki='zamanlama',
        aileler=('is_yonetimi', 'zamanlama'),
        kanallar=_BEYIN, grup='yerlesik', sira=250,
    ),
    Arac(
        ad='list_scheduled_jobs',
        tarif='Bekleyen zamanlanmış hatırlatma ve görevleri listeler.',
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('list_scheduled_jobs'),
        etki='okuma',
        aileler=('is_yonetimi', 'zamanlama'),
        kanallar=_BEYIN, grup='yerlesik', sira=260,
    ),
    Arac(
        ad='cancel_scheduled_job',
        tarif=('Zamanlanmış hatırlatma/görevi iptal eder: ID ile (job_id) ya da başlığında metin geçenlerin hepsini '
               '(title_contains).'),
        sema={'type': 'object',
              'properties': {'job_id': {'type': 'integer', 'description': "İptal edilecek görev ID'si."},
                             'title_contains': {'type': 'string',
                                                'description': 'Başlığında bu metin geçen tüm bekleyen işleri iptal '
                                                               "eder (ör: 'Video yorumu')."}}},
        yurut=_eski('cancel_scheduled_job'),
        etki='zamanlama',
        aileler=('is_yonetimi', 'zamanlama'),
        kanallar=_BEYIN, grup='yerlesik', sira=270,
    ),
)
