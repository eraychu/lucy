"""Memory tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin"})
_YASAM = frozenset({"yasam"})   # her life loop hands (`el`): read-only memory tools


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


def _hatirla(args: dict, b) -> str:
    del b
    from tools.memory_hands import remember_fact

    return remember_fact(str(args.get("metin") or ""), str(args.get("etiket") or ""))


def _bellekte_ara(args: dict, b) -> str:
    del b
    from tools.memory_hands import memory_lookup

    return memory_lookup(str(args.get("sorgu") or ""), str(args.get("kaynak") or "hepsi"))


def _gecmisi_hatirla(args: dict, b) -> str:
    del b
    from tools.memory_hands import recall_period

    return recall_period(str(args.get("baslangic") or ""), str(args.get("bitis") or ""), str(args.get("konu") or ""),
                         args.get("turler"))


def _unut(args: dict, b) -> str:
    del b
    from tools.memory_hands import forget_memory

    return forget_memory(str(args.get("tur") or ""), str(args.get("numara") or ""), str(args.get("sorgu") or ""))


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
    # T6 (2026-11-22): deliberate memory hands, appended after the legacy slots (sira 1300s; golden prefix intact).
    # Brain channel only: sub-agents never write Lucy's state (Eray 2.15). remember_fact writes Lucy's own store
    # (`lucy_kendi`: no path ownership; content/scope checks stay in red_line), memory_lookup only reads.
    Arac(
        ad='remember_fact',
        tarif=("Eray bir şeyi aklında tutmanı istediğinde (\"aklında tut\", \"bunu unutma\") ya da sen bir bilgiyi "
               "bilerek saklamak istediğinde onu kendi belleğine kaydeder, geri okuyup doğrular ve kayıt numarasını "
               "döndürür. Sonuçta 'BELLEĞE KAYDEDİLDİ (doğrulandı)' yoksa 'aklımda tuttum' deme. Aynı etiketle "
               "yeniden kaydetmek eski bilgiyi günceller (eskisi geçmişte kalır). Eray yazılı not isterse bu değil, "
               "dosya (write_file)."),
        sema={'type': 'object',
              'properties': {'metin': {'type': 'string', 'description': 'Aklında tutulacak bilgi, kendi cümlenle.'},
                             'etiket': {'type': 'string',
                                        'description': "İsteğe bağlı kısa ad (ör. 'annemin doğum günü'); aynı "
                                                       'etiket aynı kaydı günceller.'}},
              'required': ['metin']},
        yurut=_hatirla,
        etki='yerel_yazma',
        olgular=Olgular(hedef="lucy_kendi"),
        aileler=('bellek',),
        kanallar=_BEYIN, grup='yerlesik', sira=1300,
    ),
    Arac(
        ad='memory_lookup',
        tarif=("Kendi kayıtlarında bilerek arar: geçmiş konuşmalar, oturum özetleri ve bellekteki bilgiler. Bir "
               "ayrıntı aklından çıktıysa (dilinin ucundaysa) tahmin etmek yerine bununla bak; bulduğunu kaynağıyla "
               "söyle, bulamazsan bulamadığını dürüstçe söyle. Yalnız okur."),
        sema={'type': 'object',
              'properties': {'sorgu': {'type': 'string', 'description': 'Aranan şey (birkaç anahtar sözcük).'},
                             'kaynak': {'type': 'string', 'enum': ['hepsi', 'konusmalar', 'ozetler', 'bilgiler'],
                                        'description': 'Nerede aranacağı; bilmiyorsan hepsi.'}},
              'required': ['sorgu']},
        yurut=_bellekte_ara,
        etki='okuma',
        aileler=('bellek',),
        kanallar=_BEYIN | _YASAM, grup='yerlesik', sira=1310,
    ),
    # Reversible single forget (Eray's memory page can bring it back): a write into Lucy's own store, not the
    # irreversible `bellek_silme` of `forget_all_memory` (that one stays the red line).
    Arac(
        ad='forget_memory',
        tarif=("Bellekten TEK kaydı unutur (Eray bellek sayfasından geri getirebilir). Önce memory_lookup ile bul; "
               "tür + numarayla sil. Yalnız sorgu verirsen silmez, adayları listeler. 'UNUTULDU (doğrulandı)' yoksa "
               "'unuttum' deme. Hepsi için forget_all_memory."),
        sema={'type': 'object',
              'properties': {'tur': {'type': 'string', 'enum': ['bilgi', 'hatira', 'ozet', 'izlenim', 'beceri'],
                                     'description': 'memory_lookup: "bilgi #12" -> bilgi, "oturum özeti #3" -> ozet.'},
                             'numara': {'type': 'string'},
                             'sorgu': {'type': 'string',
                                       'description': 'Numara yoksa kısa tarif (yalnız aday listeler).'}}},
        yurut=_unut,
        etki='yerel_yazma',
        olgular=Olgular(hedef="lucy_kendi"),
        aileler=('bellek',),
        kanallar=_BEYIN, grup='yerlesik', sira=1320,
    ),
    # Past days / periods from her own records (no model call; every line tagged with its store and time; a coverage
    # line per day says where nothing is recorded). She fills the ISO dates from the date in her prompt.
    Arac(
        ad='hatirla',
        tarif=("Geçmiş bir günü ya da dönemi kendi kayıtlarından hatırlar (\"dün ne yaptık?\", \"geçen hafta ne "
               "konuştuk?\", \"salı günü ne vardı?\"). Tarihleri sen verirsin: bağlamındaki bugünün tarihinden "
               "hesaplayıp baslangic (+ istersen bitis) ver, YYYY-AA-GG, en fazla 31 gün. İstersen konu (birkaç "
               "sözcük) ve turler (konusma, ozet, kendi_hayati, isler) ile daralt. Dönen listede her satırın kaynağı "
               "ve zamanı yazılıdır; KAPSAM satırı hangi günde ne kayıt olduğunu ya da hiç olmadığını söyler: kayıt "
               "olmayan gün ya da saat için 'bilmiyorum' de, uydurma. 'kime olduğu belirsiz' etiketli sözler Eray'ın "
               "sana isteği değildir. 'yaklaşık' tarihli kayıtlar tam gün değildir. Yalnız okur. Belli bir ayrıntıyı "
               "aramak için memory_lookup."),
        sema={'type': 'object',
              'properties': {'baslangic': {'type': 'string',
                                           'description': 'İlk gün, YYYY-AA-GG (dün için bugünün tarihinden bir önceki).'},
                             'bitis': {'type': 'string', 'description': 'Son gün, YYYY-AA-GG; boşsa yalnız baslangic günü.'},
                             'konu': {'type': 'string', 'description': 'İsteğe bağlı: yalnız bu konuyla ilgili kayıtlar.'},
                             'turler': {'type': 'array',
                                        'items': {'type': 'string',
                                                  'enum': ['konusma', 'ozet', 'kendi_hayati', 'isler']},
                                        'description': 'İsteğe bağlı: hangi kayıtlara bakılacağı; boşsa hepsi.'}},
              'required': ['baslangic']},
        yurut=_gecmisi_hatirla,
        etki='okuma',
        aileler=('bellek',),
        kanallar=_BEYIN | _YASAM, grup='yerlesik', sira=1340,
    ),
)
