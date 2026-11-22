"""Memory tools.

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin"})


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
        kanallar=_BEYIN, grup='yerlesik', sira=1310,
    ),
)
