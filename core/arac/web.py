"""Web search and YouTube lookup tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})
_BEYIN_TAM = frozenset({"beyin_tam"})
# MM4: read-only tools a sub-agent may use ("alt"; default excluded, kayit.py)
_BEYIN_ALT = frozenset({"beyin", "alt"})
_BEYIN_TAM_ALT = frozenset({"beyin_tam", "alt"})


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


def _yt_latest(a: dict) -> str:
    return "okuma" if a.get("open") is False else "gezinme"


ARACLAR = (
    Arac(
        ad='web_search',
        tarif=('İnternette canlı arama yapar; güncel döviz (USD/EUR), canlı hava durumu (şehir adıyla) ve web '
               'sonuçları getirir.'),
        sema={'type': 'object',
              'properties': {'query': {'type': 'string', 'description': 'Temiz ve net arama sorgusu.'}},
              'required': ['query']},
        yurut=_eski('web_search'),
        etki='okuma',
        aileler=('web',),
        cekirdek=True,
        kanallar=_BEYIN_ALT, grup='yerlesik', sira=0,
    ),
    Arac(
        ad='youtube_find',
        tarif=("YouTube'da video ADAYLARINI üst bilgiyle getirir (kanal, süre, izlenme, yükleme tarihi, canlı yayın "
               "kaydı mı, bugünün tarihi). SEÇMEZ: Eray'ın isteğini anlayıp uygun olanı SEN seçersin — kanal "
               "gerçekten o kişi mi (klip/tepki kanalı değil), tür (oynanış/fragman/tepki), güncellik ('bugün çıkan', "
               "'yeni'). İsim yanlış duyulmuş olabilir (ör. 'Elrenin' → Elraenn); kanalı doğru adla ara. Seçtiğini "
               'browser_tab ile aç.'),
        sema={'type': 'object',
              'properties': {'sorgu': {'type': 'string', 'description': "Arama metni (ör: 'GTA 6 oynanış')."},
                             'kanal': {'type': 'string',
                                       'description': "Biliniyorsa kanal/kişi adı, doğru yazımla (ör: 'Elraenn')."},
                             'siralama': {'type': 'string',
                                          'enum': ['yeni', 'alaka'],
                                          'description': "'yeni' = yükleme tarihine göre (güncel istekler için), "
                                                         "'alaka' = genel."}},
              'required': ['sorgu']},
        yurut=_eski('youtube_find'),
        etki='okuma',
        aileler=('video',),
        cekirdek=True,
        kanallar=_BEYIN_TAM_ALT, grup='otonom', sira=0,
    ),
    Arac(
        ad='open_youtube_latest',
        tarif=('ESKİ: ilk sonucu körlemesine açar (yanlış kanalı/eski videoyu açabilir). Bunun yerine youtube_find '
               'ile adaylara bak, uygun olanı seç ve browser_tab ile aç.'),
        sema={'type': 'object',
              'properties': {'query': {'type': 'string',
                                       'description': "Kanal adı veya arama metni (ör: 'MyLifeAsASlime', 'Mita "
                                                      "videoları')."},
                             'open': {'type': 'boolean',
                                      'description': 'true ise videoyu açar (varsayılan), false ise yalnızca bulur ve '
                                                     'bağlantıyı döndürür.'}},
              'required': ['query']},
        yurut=_eski('open_youtube_latest'),
        etki=_yt_latest, etki_ust='gezinme',
        kanallar=_BEYIN_TAM, grup='otonom', sira=30,
    ),
)
