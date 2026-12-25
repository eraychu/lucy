"""File tools (list, read, write, edit, recycle-bin delete/restore).

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from contextlib import nullcontext

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin"})
# MM4: read-only tools a sub-agent may use ("alt"; default excluded, kayit.py)
_BEYIN_ALT = frozenset({"beyin", "alt"})
# Shared with the legacy write_file literal in core/brain_tools.py (same pattern as _OPEN_TARIF).
_YAZ_TARIF = ("append dosyanın sonuna yalnız yeni metni ekler. content içine eski metni tekrar koyma, gerekli "
              "satır sonunu ekle. overwrite (varsayılan) dosyanın tamamını content ile değiştirir. Dosya yoksa "
              "ikisi de oluşturur.")
_YAZ_TEKRAR = {'type': 'boolean',
               'description': ("Yalnız append modunda: mevcut dosyanın tüm metnini bilerek tekrar eklemek için true "
                               "yap; normalde verme (varsayılan false).")}


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        boundary = nullcontext()
        if ad in {"write_file", "edit_file"}:
            try:
                import server

                boundary = server.remote_command_effect_lock
            except (ImportError, AttributeError):
                pass
        with boundary:
            return b.beyin._dispatch_legacy(ad, args, b.question, cancel_event=b.cancel_event)
    return yurut


def _el(ad: str):
    """File hands (tools/file_hands.py): the implementation is imported lazily, the gate reads the declared target
    fields (`Olgular` below) from the same arguments the executor uses."""
    def yurut(args: dict, b) -> str:
        del b
        from tools import file_hands

        return getattr(file_hands, ad)(args)
    return yurut


_YOL_CIFTI = {'type': 'array',
              'items': {'type': 'object',
                        'properties': {'from': {'type': 'string'},
                                       'to': {'type': 'string'}},
                        'required': ['from', 'to']},
              'description': 'Çoklu öğe: [{from, to}].'}
_REPLACE = {'type': 'boolean',
            'description': "true: aynı adlı hedef önce Geri Dönüşüm Kutusu'na alınır; yoksa atlanır."}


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
        tarif=_YAZ_TARIF,
        sema={'type': 'object',
              'properties': {'path': {'type': 'string', 'description': "Dosya yolu (ör: 'Desktop/durum.txt')."},
                             'content': {'type': 'string', 'description': 'Yazılacak içerik.'},
                             'mode': {'type': 'string', 'enum': ['overwrite', 'append']},
                             'repeat_existing': _YAZ_TEKRAR},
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
    Arac(
        ad='move_path',
        tarif=("Dosya/klasörü TAŞIR ya da yeniden adlandırır (çoklu: pairs). 'to' mevcut klasörse, '/' ile bitiyorsa "
               "ya da birkaç öğe aynı 'to'yu paylaşıyorsa öğe İÇİNE gider; aksi hâlde tam yeni yoldur (ad değişir). "
               "Üzerine YAZMAZ: aynı ad varsa atlar (bkz. replace). Diskte doğrular. run_powershell Move-Item YAZMA."),
        sema={'type': 'object',
              'properties': {'from': {'type': 'string'},
                             'to': {'type': 'string'},
                             'pairs': _YOL_CIFTI, 'replace': _REPLACE},
              'required': []},
        yurut=_el('move_path'),
        etki='yerel_yazma',
        # Source AND destination are targets (ownership/CORE protection like write_file); a move never overwrites
        # (`ustune=False`): an existing destination is skipped, or on `replace` goes to the Recycle Bin first.
        olgular=Olgular(hedef_alanlari=("from", "to", "pairs[].from", "pairs[].to"), ustune=False),
        aileler=('dosya',),
        kanallar=_BEYIN, grup='yeni', sira=1200,
    ),
    Arac(
        ad='copy_path',
        tarif=("Dosya/klasörü KOPYALAR (çoklu: pairs); 'to' kuralı move_path ile aynı. Üzerine YAZMAZ (aynı ad "
               "atlanır; bkz. replace). Gizli anahtar/depo içi dosyaları kopyalamaz. run_powershell Copy-Item YAZMA."),
        sema={'type': 'object',
              'properties': {'from': {'type': 'string'},
                             'to': {'type': 'string'},
                             'pairs': _YOL_CIFTI, 'replace': _REPLACE},
              'required': []},
        yurut=_el('copy_path'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("to", "pairs[].to"), okuma_alanlari=("from", "pairs[].from"), ustune=False),
        aileler=('dosya',),
        kanallar=_BEYIN, grup='yeni', sira=1210,
    ),
    Arac(
        ad='make_dir',
        tarif="Klasör açar (iç içe dahil; varsa dokunmaz). Çoklu: paths. run_powershell New-Item YAZMA.",
        sema={'type': 'object',
              'properties': {'path': {'type': 'string'},
                             'paths': {'type': 'array', 'items': {'type': 'string'}}},
              'required': []},
        yurut=_el('make_dir'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("path", "paths"), ustune=False),
        aileler=('dosya',),
        kanallar=_BEYIN, grup='yeni', sira=1220,
    ),
    Arac(
        ad='zip_paths',
        tarif=("Dosya/klasörleri .zip arşivine koyar ve geri okuyup doğrular. Gizli anahtar/depo içi dosyaları "
               "koymaz. Aynı adlı arşiv varsa dokunmaz (bkz. replace)."),
        sema={'type': 'object',
              'properties': {'sources': {'type': 'array', 'items': {'type': 'string'}},
                             'to': {'type': 'string', 'description': '.zip yolu.'},
                             'replace': _REPLACE},
              'required': ['sources', 'to']},
        yurut=_el('zip_paths'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("to",), okuma_alanlari=("sources",), ustune=False),
        aileler=('dosya',),
        kanallar=_BEYIN, grup='yeni', sira=1230,
    ),
    Arac(
        ad='unzip',
        tarif=("Bir .zip'i HEDEF klasöre açar; hedefin dışına yazmaz (güvensiz adlı girdiyi atlar). Var olan "
               "dosyayı ezmez (atlar; bkz. replace)."),
        sema={'type': 'object',
              'properties': {'zip': {'type': 'string'},
                             'to': {'type': 'string', 'description': 'Hedef klasör.'},
                             'replace': _REPLACE},
              'required': ['zip', 'to']},
        yurut=_el('unzip'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("to",), okuma_alanlari=("zip",), ustune=False),
        aileler=('dosya',),
        kanallar=_BEYIN, grup='yeni', sira=1240,
    ),
)
