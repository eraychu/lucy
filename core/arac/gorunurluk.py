"""Her body in screen captures / streams: she can switch whether her own windows show up in screenshots, recordings
and screen shares (live review 2026-12-08: Eray shared his screen on Discord to show her and she was simply not there).

Effect class `gezinme`: only her own windows' display affinity changes (`body/pet_windows.set_capture_hidden`), for this
run; reversible, nothing is written or sent. Her own looks paint her windows black either way.
"""
from __future__ import annotations

from core.arac.kayit import Arac


def _yayinda_gorun(args: dict, b) -> str:
    """Her own windows in / out of screen captures (`body/pet_windows.set_capture_hidden`). Only her own UI changes,
    nothing is written or sent; the result states what Windows reports afterwards, not what was asked."""
    del b
    from body import pet_windows

    visible = args.get("visible")
    if not isinstance(visible, bool):
        return "HATA: visible true ya da false olmalı."
    ok, n = pet_windows.set_capture_hidden(not visible)
    if n == 0:
        return "YAPILAMADI: masaüstünde kendi penceren yok (beden şu an bir sayfada gösteriliyor olabilir)."
    durum = "görünüyor" if visible else "görünmüyor"
    if ok == n:
        return f"TAMAM (DOĞRULANDI): bedenin artık ekran görüntüsü, kayıt ve yayınlarda {durum} ({n} pencere)."
    return (f"KISMEN: {n} pencereden {ok} tanesi istenen duruma geçti; kalanlarda Windows değişikliği kabul etmedi. "
            "Bedenin yayında beklendiği gibi görünmeyebilir.")


ARACLAR = (
    Arac(
        ad='capture_visibility',
        tarif=("Bedeninin ekran görüntülerinde, kayıtlarda ve yayınlarda (Discord ekran paylaşımı, OBS) görünüp "
               "görünmeyeceğini değiştirir. Varsayılan: görünmez. Eray seni birine göstermek istediğinde visible=true; "
               "bu açılış boyunca geçerlidir, geri alınabilir."),
        sema={'type': 'object',
              'properties': {'visible': {'type': 'boolean',
                                         'description': 'true: yayın ve kayıtlarda görün; false: yine gizlen.'}},
              'required': ['visible']},
        yurut=_yayinda_gorun,
        etki='gezinme',
        aileler=('uygulama', 'ekran', 'video', 'sistem', 'diger'),
        kanallar=frozenset({"beyin"}), grup='yeni', sira=3600,
    ),
)
