"""Screen, UI-tree and pointer tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})
_BEYIN_TAM = frozenset({"beyin_tam"})
# `window` of the UI-tree tools (resolved by `tools.hands.resolve_window`; the same text is in `core/brain_tools.py`).
_PENCERE_OKU = ('Opsiyonel: okunacak pencerenin başlığından bir parça ya da 0x tutamacı (aynı başlıklı birden çok '
                'pencerede tutamaç `windows` aracından gelir); verilmezse öndeki pencere.')
_PENCERE_EYLEM = ('Opsiyonel: hedef pencerenin başlığından bir parça ya da 0x tutamacı (aynı başlıklı birden çok '
                  'pencerede tutamaç `windows` aracından gelir); önce öne alınıp doğrulanır. Verilmezse öndeki pencere.')


_ODAKSIZ_TIK = (' Uygulama izin verirse UI Automation deseniyle (Invoke / Toggle / Select ...) Eray\'ın imlecini ve odağını '
                'almadan çalışır, olmazsa imleçle tıklayıp imleci geri koyar; sonuç hangi yolun kullanıldığını ve geri '
                'okunan durumu söyler.')
_ODAKSIZ_YAZ = (' Uygulama izin verirse değeri UI Automation deseniyle odak, imleç ve pano almadan ayarlayıp geri okur, '
                'olmazsa pencereyi öne alıp klavyeyle yazar; sonuç hangi yolun kullanıldığını söyler.')


def _odaksiz(taban: str, ek: str):
    """`hands.focus_free` açıkken (tools/uia_hands.py) tarif odaksız eli de söyler; kapalıyken baytlar eskisiyle aynıdır
    (golden). Tarif kayıtta bir kez değerlendirilir: bayrak değişince yeniden başlatma ister."""
    def tarif() -> str:
        try:
            from core import config

            return taban + ek if config.get('hands.focus_free') else taban
        except Exception:  # noqa: BLE001 — okunamayan ayar = kapalı
            return taban
    return tarif


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


ARACLAR = (
    Arac(
        ad='screen_click',
        tarif=('Gerçek masaüstü (X, Y) koordinatına tıklar; hangi monitörde olursa olsun see_screen çıktısındaki '
               'koordinatlarla birebir uyumludur.'),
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
        aileler=('uygulama', 'oyun'),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=200,
    ),
    Arac(
        ad='see_screen',
        tarif=('Bir monitörün (monitor verilmezse öndeki pencerenin monitörü) koordinat ızgaralı güncel görüntüsüne bakar; '
               'pencereleri, yazıları, sayıları ve tıklanacak öğelerin gerçek (X, Y) koordinatlarını bildirir. '
               "Ekranda ne olduğu bir sorunun ya da işin cevabıysa (ayar menüsü, oyun, sayı, hata penceresi) Eray'a "
               'sormadan bak: bakmak hızlıdır, ne zaman istersen yapabilirsin.'),
        sema={'type': 'object',
              'properties': {'question': {'type': 'string',
                                          'description': 'Ekranda özellikle neye ve hangi öğenin koordinatına '
                                                         'bakılacağı.'},
                             'monitor': {'type': 'integer',
                                         'description': 'Hangi monitöre bakılacağı. Var olan monitörler, numaraları ve '
                                                        'konumlarıyla her bakışın başında yazar (1 = ana monitör); '
                                                        'başka bir monitörü görmek için aynı aracı onun numarasıyla '
                                                        'çağır. 0 ya da verilmezse öndeki pencerenin monitörü.'}}},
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
                                           'description': 'Listelenecek maksimum öğe sayısı (varsayılan 45).'},
                             'window': {'type': 'string', 'description': _PENCERE_OKU}}},
        yurut=_eski('inspect_ui_tree'),
        etki='okuma',
        aileler=('uygulama',),
        kanallar=_BEYIN_TAM, grup='otonom', sira=40,
    ),
    Arac(
        ad='click_ui_element',
        tarif=_odaksiz('Ekrandaki bir butonu, sekmeyi, menüyü veya bağlantıyı görsel tahmine gerek kalmadan doğrudan UI '
                       'Automation ismiyle bulup merkezine tıklar.', _ODAKSIZ_TIK),
        sema={'type': 'object',
              'properties': {'target_name': {'type': 'string',
                                             'description': 'Tıklanacak buton veya öğenin ekrandaki adı.'},
                             'double_click': {'type': 'boolean', 'description': 'Çift tıklama gerekiyorsa true.'},
                             'right_click': {'type': 'boolean', 'description': 'Sağ tıklama gerekiyorsa true.'},
                             'window': {'type': 'string', 'description': _PENCERE_EYLEM}},
              'required': ['target_name']},
        yurut=_eski('click_ui_element'),
        etki='gui',
        aileler=('uygulama',),
        kanallar=_BEYIN_TAM, grup='otonom', sira=50,
    ),
    Arac(
        ad='type_into_ui_element',
        tarif=_odaksiz('Ekrandaki bir metin kutusunu veya arama alanını UI Automation ismiyle bulur, odaklar ve Türkçe '
                       'karakter destekli olarak metni içine yazar.', _ODAKSIZ_YAZ),
        sema={'type': 'object',
              'properties': {'target_name': {'type': 'string', 'description': 'Metin kutusunun adı.'},
                             'text': {'type': 'string', 'description': 'Yazılacak metin.'},
                             'press_enter': {'type': 'boolean',
                                             'description': 'Yazdıktan sonra Enter tuşuna basılsın mı?'},
                             'window': {'type': 'string', 'description': _PENCERE_EYLEM}},
              'required': ['target_name', 'text']},
        yurut=_eski('type_into_ui_element'),
        etki='gui',
        aileler=('uygulama',),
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
