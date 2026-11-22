"""Screen, UI-tree and pointer tools.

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
        ad='screen_click',
        tarif=('1. veya 2. monitördeki gerçek masaüstü (X, Y) koordinatına tıklar (see_screen çıktısındaki '
               'koordinatlarla birebir uyumludur).'),
        sema={'type': 'object',
              'properties': {'x': {'type': 'integer',
                                   'description': 'Masaüstü X koordinatı (sol monitör için negatif olabilir).'},
                             'y': {'type': 'integer', 'description': 'Masaüstü Y koordinatı.'},
                             'button': {'type': 'string', 'enum': ['left', 'right']},
                             'double': {'type': 'boolean'}},
              'required': ['x', 'y']},
        yurut=_eski('screen_click'),
        etki='gui',
        aileler=('sekme', 'tarayici', 'uygulama', 'video'),
        kanallar=_BEYIN, grup='yerlesik', sira=190,
    ),
    Arac(
        ad='get_active_context',
        tarif='Odaktaki Windows penceresinin başlığını ve (birden çok monitörde) her monitörde görünen pencereyi okur.',
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('get_active_context'),
        etki='okuma',
        aileler=('uygulama',),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=200,
    ),
    Arac(
        ad='see_screen',
        tarif=('Belirtilen monitörün (veya tüm monitörlerin) koordinat ızgaralı güncel görüntüsünü analiz eder; '
               'pencereleri, metinleri ve tıklanacak öğelerin gerçek (X, Y) koordinatlarını bildirir.'),
        sema={'type': 'object',
              'properties': {'question': {'type': 'string',
                                          'description': 'Ekranda özellikle neye ve hangi öğenin koordinatına '
                                                         'bakılacağı.'},
                             'monitor': {'type': 'integer',
                                         'description': '1 = Sağ Ana Monitör, 2 = Sol Dikey Monitör, 0 = Tüm '
                                                        'monitörler (varsayılan).'}}},
        yurut=_eski('see_screen'),
        etki='okuma',
        aileler=('anlatim', 'ekran'),
        cekirdek=True,
        kanallar=_BEYIN_TAM, grup='ekran', sira=0,
    ),
    Arac(
        ad='inspect_ui_tree',
        tarif=('Windows Erişilebilirlik Ağacını (UI Automation) okuyarak aktif penceredeki tüm tıklanabilir buton, '
               'sekme ve metin kutularını gerçek isim ve merkez koordinatlarıyla listeler.'),
        sema={'type': 'object',
              'properties': {'max_items': {'type': 'integer',
                                           'description': 'Listelenecek maksimum öğe sayısı (varsayılan 45).'}}},
        yurut=_eski('inspect_ui_tree'),
        etki='okuma',
        kanallar=_BEYIN_TAM, grup='otonom', sira=40,
    ),
    Arac(
        ad='click_ui_element',
        tarif=('Ekrandaki bir butonu, sekmeyi, menüyü veya bağlantıyı görsel tahmine gerek kalmadan doğrudan UI '
               'Automation ismiyle bulup merkezine tıklar.'),
        sema={'type': 'object',
              'properties': {'target_name': {'type': 'string',
                                             'description': 'Tıklanacak buton veya öğenin ekrandaki adı.'},
                             'double_click': {'type': 'boolean', 'description': 'Çift tıklama gerekiyorsa true.'},
                             'right_click': {'type': 'boolean', 'description': 'Sağ tıklama gerekiyorsa true.'}},
              'required': ['target_name']},
        yurut=_eski('click_ui_element'),
        etki='gui',
        kanallar=_BEYIN_TAM, grup='otonom', sira=50,
    ),
    Arac(
        ad='type_into_ui_element',
        tarif=('Ekrandaki bir metin kutusunu veya arama alanını UI Automation ismiyle bulur, odaklar ve Türkçe '
               'karakter destekli olarak metni içine yazar.'),
        sema={'type': 'object',
              'properties': {'target_name': {'type': 'string', 'description': 'Metin kutusunun adı.'},
                             'text': {'type': 'string', 'description': 'Yazılacak metin.'},
                             'press_enter': {'type': 'boolean',
                                             'description': 'Yazdıktan sonra Enter tuşuna basılsın mı?'}},
              'required': ['target_name', 'text']},
        yurut=_eski('type_into_ui_element'),
        etki='gui',
        kanallar=_BEYIN_TAM, grup='otonom', sira=60,
    ),
    Arac(
        ad='smooth_drag',
        tarif='İnsan benzeri yumuşak fare hareketiyle (x1, y1) noktasından (x2, y2) noktasına sürükle-bırak yapar.',
        sema={'type': 'object',
              'properties': {'x1': {'type': 'integer'},
                             'y1': {'type': 'integer'},
                             'x2': {'type': 'integer'},
                             'y2': {'type': 'integer'}},
              'required': ['x1', 'y1', 'x2', 'y2']},
        yurut=_eski('smooth_drag'),
        etki='gui',
        kanallar=_BEYIN_TAM, grup='otonom', sira=70,
    ),
    Arac(
        ad='get_context_snapshot',
        tarif=('Aktif pencere başlığını, fare imlecinin anlık (X, Y) koordinatını ve son pano (clipboard) olayını tek '
               'seferde döndürür.'),
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('get_context_snapshot'),
        etki='okuma',
        kanallar=_BEYIN_TAM, grup='otonom', sira=80,
    ),
    Arac(
        ad='watch_context',
        tarif=('Şu an oynayan videonun/medyanın başlığını, kanalını, oynatma konumunu ve (varsa) o konum çevresindeki '
               "transkriptini ve önceki yorumlarını verir. Eray'la birlikte video izlerken ve videonun ne hakkında "
               'olduğunu öğrenmek için kullan; ekran görüntüsünden tahmin yürütme.'),
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('watch_context'),
        etki='okuma',
        aileler=('anlatim', 'ekran', 'video'),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=280,
    ),
)
