"""File tools (list, read, write, edit, recycle-bin delete/restore).

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin"})
# MM4: read-only tools a sub-agent may use ("alt"; default excluded, kayit.py)
_BEYIN_ALT = frozenset({"beyin", "alt"})


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


ARACLAR = (
    Arac(
        ad='delete_file',
        tarif=("Dosya ya da klasörü GERİ DÖNÜŞÜM KUTUSU'na taşır (geri alınabilir) ve gerçekten gittiğini doğrular. "
               "Silme istekleri için HER ZAMAN bunu kullan (run_powershell Remove-Item yalnız Eray açıkça 'kalıcı "
               "olarak sil' derse). 'masaüstü/ad.txt' gibi kısa yol verebilirsin; gerçek masaüstüne çözülür. Sonuç "
               "'BULUNAMADI' ise tahminle başka dosya silme; benzerlerini söyleyip Eray'a sor. 'DOĞRULANAMADI' ise "
               "'sildim' deme."),
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': "Silinecek dosya/klasör yolu (ör. 'masaüstü/api.txt')."}},
              'required': ['path']},
        yurut=_eski('delete_file'),
        etki='silme',
        olgular=Olgular(hedef_alanlari=("path",)),
        aileler=('silme',),
        kanallar=_BEYIN, grup='yerlesik', sira=80,
    ),
    Arac(
        ad='restore_file',
        tarif=("Geri Dönüşüm Kutusu'ndaki dosya/klasörü ÖZGÜN yerine geri getirir (geri alınabilir, onaysız) ve "
               "gerçekten döndüğünü doğrular. 'Geri getir / geri al / geri yükle' istekleri için HER ZAMAN bunu "
               "kullan; run_powershell ile Shell.Application YAZMA. Ad yeter (ör. 'api.txt'). Birden fazla eşleşme ya "
               "da 'BULUNAMADI' dönerse tahmin etme, Eray'a sor."),
        sema={'type': 'object',
              'properties': {'name': {'type': 'string',
                                      'description': "Geri getirilecek öğenin adı (ör. 'api.txt')."}},
              'required': ['name']},
        yurut=_eski('restore_file'),
        etki='yerel_yazma',
        # R3: keeps its own red-line branch (restores to the original place; K16 by item name).
        aileler=('geri_getirme',),
        kanallar=_BEYIN, grup='yerlesik', sira=90,
    ),
    Arac(
        ad='list_dir',
        tarif="Belirtilen klasördeki dosya ve alt klasörleri listeler (ör: '.', 'Desktop', 'C:/Users/Eraychu').",
        sema={'type': 'object',
              'properties': {'path': {'type': 'string', 'description': 'Klasör yolu.'}},
              'required': ['path']},
        yurut=_eski('list_dir'),
        etki='okuma',
        aileler=('dosya', 'geri_getirme', 'silme'),
        cekirdek=True,
        kanallar=_BEYIN_ALT, grup='yerlesik', sira=120,
    ),
    Arac(
        ad='search_files',
        tarif='Klasör ve alt klasörlerdeki dosyalarda metin/regex arar, dosya:satır olarak döndürür.',
        sema={'type': 'object',
              'properties': {'pattern': {'type': 'string', 'description': 'Aranacak metin veya regex.'},
                             'path': {'type': 'string', 'description': "Aranacak kök klasör (varsayılan '.')."},
                             'file_glob': {'type': 'string', 'description': "Dosya filtresi (ör: '*.py')."}},
              'required': ['pattern']},
        yurut=_eski('search_files'),
        etki='okuma',
        aileler=('dosya', 'silme'),
        kanallar=_BEYIN_ALT, grup='yerlesik', sira=130,
    ),
    Arac(
        ad='read_file',
        tarif='Bir metin/kod dosyasının içeriğini hızlıca okur.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string', 'description': 'Okunacak dosya yolu.'}},
              'required': ['path']},
        yurut=_eski('read_file'),
        etki='okuma',
        aileler=('dosya',),
        cekirdek=True,
        kanallar=_BEYIN_ALT, grup='yerlesik', sira=140,
    ),
    Arac(
        ad='write_file',
        tarif='Yeni bir dosya oluşturur, üzerine yazar veya sonuna ekleme yapar.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string', 'description': "Dosya yolu (ör: 'Desktop/durum.txt')."},
                             'content': {'type': 'string', 'description': 'Yazılacak içerik.'},
                             'mode': {'type': 'string', 'enum': ['overwrite', 'append']}},
              'required': ['path', 'content']},
        yurut=_eski('write_file'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("path", "file_path")),
        aileler=('dosya',),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=150,
    ),
    Arac(
        ad='edit_file',
        tarif=('Var olan bir dosyanın sadece belirtilen bölümünü güvenli şekilde değiştirir (baştan yazmaya gerek '
               'bırakmaz).'),
        sema={'type': 'object',
              'properties': {'path': {'type': 'string', 'description': 'Dosya yolu.'},
                             'old_text': {'type': 'string', 'description': 'Dosyadaki birebir eski kod/metin bloğu.'},
                             'new_text': {'type': 'string', 'description': 'Yeni kod/metin bloğu.'}},
              'required': ['path', 'old_text', 'new_text']},
        yurut=_eski('edit_file'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("path", "file_path"), ustune=True),
        aileler=('dosya',),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=160,
    ),
)
