"""Media control and video commentary tools.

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


def _media(a: dict) -> str:
    return "okuma" if str(a.get("action") or "") == "now_playing" else "gezinme"


ARACLAR = (
    Arac(
        ad='media_control',
        tarif=('Çalan şarkı bilgisini (now_playing) ve müzik/video/ses kontrolünü 1 adımda anında yapar (Spotify, '
               'tarayıcı, YouTube dahil; pencere odaklama veya see_screen gerekmez).'),
        sema={'type': 'object',
              'properties': {'action': {'type': 'string',
                                        'enum': ['now_playing',
                                                 'play_pause',
                                                 'next',
                                                 'prev',
                                                 'stop',
                                                 'volume_up',
                                                 'volume_down',
                                                 'mute'],
                                        'description': "Medya işlemi ('now_playing' çalan şarkıyı ve uygulamayı "
                                                       'döndürür).'}},
              'required': ['action']},
        yurut=_eski('media_control'),
        etki=_media, etki_ust='gezinme',
        aileler=('medya', 'video'),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=180,
    ),
    Arac(
        ad='start_video_commentary',
        tarif=("Eray'la birlikte video izleme / anlatım kipini açar (zamanlayıcı yok). Yorumlar ekran değiştikçe "
               "Lucy'nin içinden gelince doğar; durdurunca kip hemen kapanır. Kendini zincirleyen schedule_job yerine "
               'bunu kullan.'),
        sema={'type': 'object',
              'properties': {'mode': {'type': 'string',
                                      'enum': ['yorum', 'anlatim'],
                                      'description': "yorum: ara sıra fikir; anlatim: Eray 'devamlı anlat' dediyse o "
                                                     'an ne olduğunu sık sık anlat.'},
                             'note': {'type': 'string',
                                      'description': "İsteğe bağlı yorum tarzı notu (ör: 'esprili ol', 'kısa tut')."}}},
        yurut=_eski('start_video_commentary'),
        etki='zamanlama',
        aileler=('anlatim',),
        kanallar=_BEYIN, grup='yerlesik', sira=290,
    ),
    Arac(
        ad='stop_video_commentary',
        tarif='Birlikte video izleme yorumlarını durdurur (zamanlanmış yorum işlerini iptal eder).',
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('stop_video_commentary'),
        etki='zamanlama',
        aileler=('anlatim', 'is_yonetimi'),
        kanallar=_BEYIN, grup='yerlesik', sira=300,
    ),
)
