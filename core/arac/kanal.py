"""Channel tools: Lucy reaching Eray where he is (today: a Telegram message, optionally with a file/photo/screenshot).

The recipient is fixed by configuration (`TELEGRAM_CHAT_ID`) — never an argument, never taken from content. Sending to
Eray himself is not a red line (ADR-064); the class is still declared honestly (`disa_acik`: it leaves the PC) and the
red-line gate decides. No capability family fits "write to Eray elsewhere"; the tool is reachable on the lanes that offer
every tool (`diger`, `sistem`).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular


def _yaz(args: dict, b) -> str:
    del b
    from core.kanal.telegram import message_eray

    return message_eray(str(args.get("metin") or ""), str(args.get("dosya") or ""), args.get("ekran") is True)


ARACLAR = (
    Arac(
        ad='message_eray',
        tarif=("Eray'a Telegram'dan mesaj yazar (PC'nin başında değilken ulaşma yolu); dosya, fotoğraf ya da ekran "
               "görüntüsü ekleyebilir. Alıcı hep Eray'ın kendi sohbeti, değiştirilemez. 'GÖNDERİLDİ (doğrulandı)' yoksa "
               "'yazdım' deme."),
        sema={'type': 'object',
              'properties': {'metin': {'type': 'string', 'description': 'Mesaj, kendi cümlenle (dosyayla gidiyorsa alt yazı).'},
                             'dosya': {'type': 'string', 'description': 'Gönderilecek yerel dosyanın tam yolu.'},
                             'ekran': {'type': 'boolean', 'description': 'true: şu anki ekran görüntüsü eklenir.'}}},
        yurut=_yaz,
        etki='disa_acik',
        olgular=Olgular(okuma_alanlari=("dosya",), alici="eray"),
        kanallar=frozenset({"beyin"}), grup='yerlesik', sira=1330,
    ),
)
