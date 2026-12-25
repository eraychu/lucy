"""Browser tools (Lucy's automated browser, tabs, page state).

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


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        if ad == "browser_state" and getattr(b, "cancel_event", None) is not None:
            return b.beyin._dispatch_legacy(ad, args, b.question, cancel_event=b.cancel_event)
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


def _tab(a: dict) -> str:
    return "okuma" if str(a.get("eylem") or "") == "durum" else "gezinme"


def _sekme_etki(a: dict) -> str:
    return "okuma" if str(a.get("operation") or "list").strip().lower() == "list" else "gezinme"


def _sekme_yurut(args: dict, b) -> str:
    from tools import browser as _browser

    kwargs = {
        "operation": str(args.get("operation") or "list"),
        "tab_id": args.get("tab_id"),
        "expected_title": args.get("expected_title"),
        "cancel_event": getattr(b, "cancel_event", None),
    }
    lock = getattr(b.beyin, "_browser_lock", None)
    if lock is None:
        return _browser.browser_workspace_tabs(**kwargs)
    with lock:
        return _browser.browser_workspace_tabs(**kwargs)


def _yeni_sekme_yurut(args: dict, b) -> str:
    from tools import browser as _browser

    kwargs = {
        "url": str(args.get("url", "")),
        "new_tab": True,
        "cancel_event": getattr(b, "cancel_event", None),
    }
    lock = getattr(b.beyin, "_browser_lock", None)
    if lock is None:
        return _browser.browser_open(**kwargs)
    with lock:
        return _browser.browser_open(**kwargs)


ARACLAR = (
    Arac(
        ad='browser_open',
        tarif=("Görünür Chromium/Edge tarayıcısında URL açar ve sayfadaki numaralı [1], [2]... öğeleri döndürür. "
               "Açıkça yeni bir site/sayfa açma isteğinde sayfa içi tıklama/yazma/gezinme gerekiyorsa ya da açıkça yeni "
               "sekme istendiyse kullan; sayfa içi işlem yoksa `open_target` yeterlidir. Eray'ın mevcut ön plan "
               "penceresinde/sekmesinde işlem yapmak için kullanma; hedef ya da gezinme belirsizse işlemden önce tek "
               "kısa soru sor. Açıkça istenmedikçe aynı adresi kopya sekmede açma, sayfayı yenileme, URL'ini "
               "değiştirme ya da oturum/etkin sekmeyi değiştirme."),
        sema={'type': 'object',
              'properties': {'url': {'type': 'string',
                                     'description': "Açılacak web adresi (ör: 'https://github.com')."}},
              'required': ['url']},
        yurut=_eski('browser_open'),
        etki='gezinme',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=10,
    ),
    Arac(
        ad='browser_state',
        tarif=("Lucy'nin `browser_open` ile yönettiği açık tarayıcı sekmesinin güncel başlığını, URL'ini, numaralı "
               "öğelerini ve görünür metnini okur; Eray'ın ön plandaki penceresini/sekmesini incelemez (onun için "
               "`inspect_ui_tree`, görsel/özel arayüz için `ekranda_yap`). "
               "İsteğe bağlı wait_text ve/veya wait_url ile yalnızca gözlem yaparak eşleşmeyi bekler; eylem yapmaz, "
               'yeniden denemez.'),
        sema={'type': 'object',
              'properties': {
                  'wait_text': {'type': 'string',
                                'description': "Görünür metinde birebir (büyük/küçük harf duyarlı) geçmesi beklenen "
                                               'literal metin. Boşsa metin koşulu yok.'},
                  'wait_url': {'type': 'string',
                               'description': "Tam URL ya da '/' ile başlayan tam yol+query+hash; birebir eşleşme. "
                                              'Boşsa URL koşulu yok.'},
                  'timeout_ms': {'type': 'integer',
                                 'description': 'Koşul bekleme üst sınırı (100-15000 ms, varsayılan 3000).'},
              }},
        yurut=_eski('browser_state'),
        etki='okuma',
        aileler=('tarayici',),
        kanallar=_BEYIN_ALT, grup='yerlesik', sira=20,
    ),
    Arac(
        ad='browser_workspace_tabs',
        tarif=('Tarayıcıdaki açık sekmeleri listeler, seçer veya kapatır. Listede her sekme [numara], başlık, '
               'etkin işareti ve adres kökeniyle döner. Seçerken benzersiz tam başlığı expected_title olarak ver. '
               'Kapatırken tab_id zorunlu. Başlık ve numara uyuşmazsa işlem yapılmaz. '
               "Yalnızca Lucy'nin yönettiği sekmeler görünür; harici pencere sekmeleri kapsam dışıdır."),
        sema={'type': 'object',
              'properties': {
                  'operation': {'type': 'string',
                                'enum': ['list', 'select', 'close'],
                                'description': 'İşlem: list (varsayılan), select veya close.'},
                  'expected_title': {'type': 'string', 'description': 'Tam sekme başlığı, etkin işareti ve adres hariç.'},
                  'tab_id': {'type': 'integer',
                             'description': 'select/close için sekme numarası (list çıktısındaki [numara]).'},
              }},
        yurut=_sekme_yurut,
        etki=_sekme_etki,
        etki_ust='gezinme',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=1440,
    ),
    Arac(
        ad='browser_workspace_open',
        tarif=('Tarayıcıda URL\'yi YENİ bir sekmede açar ve sayfadaki numaralı [1], [2]... öğeleri döndürür. '
               'Açık sekmeyi değiştirmek için browser_open kullan.'),
        sema={'type': 'object',
              'properties': {
                  'url': {'type': 'string',
                          'description': "Yeni sekmede açılacak web adresi (ör: 'https://github.com')."},
              },
              'required': ['url']},
        yurut=_yeni_sekme_yurut,
        etki='gezinme',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=1450,
    ),
    Arac(
        ad='browser_click',
        tarif=('Tarayıcıda bir öğeye tıklar. `browser_state` çıktısında öğenin [numara]sı varsa `element_id` ile '
               'tıkla; görünen metinle (`text`) yalnız numara yoksa tıkla.'),
        sema={'type': 'object',
              'properties': {'element_id': {'type': 'integer', 'description': 'browser_state çıktısındaki [numara].'},
                             'text': {'type': 'string',
                                      'description': 'Alternatif olarak tıklanacak buton/link metni.'}}},
        yurut=_eski('browser_click'),
        etki='gui',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=30,
    ),
    Arac(
        ad='browser_type',
        tarif="Tarayıcıdaki bir giriş alanına metin yazar; istenirse Enter'a basar.",
        sema={'type': 'object',
              'properties': {'text': {'type': 'string', 'description': 'Yazılacak metin.'},
                             'element_id': {'type': 'integer', 'description': "Input alanının [numara] ID'si."},
                             'clear': {'type': 'boolean', 'description': 'Önce alanı temizle (varsayılan true).'},
                             'press_enter': {'type': 'boolean', 'description': "Yazdıktan sonra Enter'a bas."}},
              'required': ['text']},
        yurut=_eski('browser_type'),
        etki='gui',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=40,
    ),
    Arac(
        ad='browser_scroll',
        tarif='Tarayıcı sayfasını yukarı veya aşağı kaydırır.',
        sema={'type': 'object',
              'properties': {'direction': {'type': 'string', 'enum': ['down', 'up']},
                             'amount': {'type': 'integer', 'description': 'Piksel miktarı (varsayılan 650).'}}},
        yurut=_eski('browser_scroll'),
        etki='gezinme',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=50,
    ),
    Arac(
        ad='browser_back',
        tarif='Tarayıcıda bir önceki sayfaya döner.',
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('browser_back'),
        etki='gezinme',
        aileler=('tarayici',),
        kanallar=_BEYIN, grup='yerlesik', sira=60,
    ),
    Arac(
        ad='browser_close',
        tarif="JARVIS'in açtığı tarayıcı penceresini kapatır.",
        sema={'type': 'object', 'properties': {}},
        yurut=_eski('browser_close'),
        etki='gezinme',
        aileler=('tarayici', 'uygulama'),
        kanallar=_BEYIN, grup='yerlesik', sira=70,
    ),
    Arac(
        ad='browser_tab',
        tarif=("Lucy'nin açtığı tarayıcı sekmelerini yönetir (onaysız, doğrulamalı). eylem='ac': URL'yi açar — Eray "
               "önceki videonun/sayfanın YERİNE istiyorsa nerede='ayni' (sekmeler birikmez), ayrı istiyorsa 'yeni'. "
               "eylem='kapat': Lucy'nin açtığı son sekmeyi kapatır (yalnız o sekme aktifse; başkasının sekmesine "
               "dokunmaz). eylem='durum': açtığın sekmeler. Bir sekmeyi/videoyu kapatmak için close_app (tüm "
               'tarayıcıyı kapatır) ya da PowerShell tıklaması KULLANMA; bunu kullan.'),
        sema={'type': 'object',
              'properties': {'eylem': {'type': 'string', 'enum': ['ac', 'kapat', 'durum']},
                             'url': {'type': 'string', 'description': "eylem='ac' için adres."},
                             'baslik': {'type': 'string',
                                        'description': 'Açılan sayfanın beklenen başlığı (doğrulama için; YouTube '
                                                       'adayındaki başlık).'},
                             'nerede': {'type': 'string',
                                        'enum': ['ayni', 'yeni'],
                                        'description': "eylem='ac' için: önceki sekmenin yerine mi, yeni sekme mi."}},
              'required': ['eylem']},
        yurut=_eski('browser_tab'),
        etki=_tab, etki_ust='gezinme',
        aileler=('sekme', 'tarayici', 'uygulama', 'video'),
        cekirdek=True,
        kanallar=_BEYIN_TAM, grup='otonom', sira=10,
    ),
    Arac(
        ad='page_state',
        tarif=('Tarayıcıda açık sayfanın GERÇEK durumunu okur (yalnız okur, onaysız): video oynuyor mu, sayfayı '
               "engelleyen bir şey var mı ve engel senin çözebileceğin türden mi (cozulur) yoksa Eray'ın yapması "
               'gereken bir şey mi (eray_gerekir). Bir engeli çözdükten sonra yeniden doğrulamak için kullan. Başlık '
               'verilmezse son açtığın sekmeye bakar.'),
        sema={'type': 'object',
              'properties': {'baslik': {'type': 'string',
                                        'description': 'İsteğe bağlı: bakılacak sekmenin/pencerenin başlığı.'}}},
        yurut=_eski('page_state'),
        etki='okuma',
        aileler=('sekme', 'tarayici', 'uygulama', 'video'),
        kanallar=_BEYIN_TAM, grup='otonom', sira=20,
    ),
)
