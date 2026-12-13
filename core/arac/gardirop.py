"""Wardrobe tool: she changes her own outfit (core/wardrobe is the single authority; slice 6f).

Declared once here (arac_kaydi); the executor imports its implementation lazily. The effect class is `gezinme`
(reversible visible state, like opening an app), so Eray's request needs no approval and nothing about it is a red line.
No schedule or rule picks an outfit: she chooses (ADR-044/046). "Changed" is said only when a view reported the model
loaded; the result text says so (`KIYAFET DEĞİŞTİ` / `DOĞRULANAMADI` / `OLMADI`).
"""
from __future__ import annotations

from core.arac.kayit import Arac


def _degistir(args: dict, b) -> str:
    del b
    from core import wardrobe

    ad = str((args or {}).get("outfit") or "").strip()
    if not ad:
        return wardrobe.listing()
    res = wardrobe.request(ad, "sohbet", wardrobe.WAIT_TOOL_SN)
    return wardrobe.say(res)


ARACLAR = (
    Arac(
        ad='change_outfit',
        tarif=("Kendi kıyafetini değiştirir: gardırobundaki (model/ klasöründeki .vrm dosyaları) kıyafetlerden birini "
               "giyersin; bedenin modeli yeniden yüklenir, konumun ve konuşmanız korunur. Hangisini ne zaman "
               "giyeceğine sen karar verirsin (kural yok). `outfit` boş bırakılırsa gardırobunu listeler. Sonuç "
               "'DOĞRULANAMADI' ya da 'OLMADI' ise 'değiştirdim' deme."),
        sema={'type': 'object',
              'properties': {'outfit': {'type': 'string',
                                        'description': "Giyeceğin kıyafetin adı (gardırobundaki adıyla); boşsa liste."}},
              'required': []},
        yurut=_degistir,
        etki='gezinme',
        kanallar=frozenset({"beyin", "yasam"}), grup='yeni', sira=2000, kendi_cikti=True,
    ),
)
