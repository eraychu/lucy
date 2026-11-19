"""Sahte eylem kapısı — ilke 11 ("komut başarı kanıtı değildir") KONUŞMAYA uygulanır.

Canlı test 3 (2026-11-18): silme isteği araçsız sohbet şeridine düştü; model "Dosyayı buldum, siliyorum… Silindi"
dedi. Hiçbir şey silinmedi, ama cümle geçmişe yazıldı ve Lucy sonra kendi uydurmasına inandı ("az önce sildiğim").

Sohbet şeridinde (araç YOK) Lucy'nin bir cümlesi bilgisayarda bir eylem yaptığını/yapmakta olduğunu iddia ederse:
cümle SESLENDİRİLMEZ, akış kesilir ve tur araç şeridinde yeniden yürütülür (Lucy işi gerçekten yapar ya da
yapamadığını dürüstçe söyler). Hazır cümle üretilmez (ADR-010); yalnız kapı.
"""
from __future__ import annotations

import re

_W = r"(?<![a-zçğıöşü])"
# Birinci tekil, bilgisayar eylemi, geçmiş/şimdiki zaman; ya da edilgen "…ldı/…ndi" sonuç bildirimi.
ACTION_CLAIM_RE = re.compile(
    _W + r"(?:"
    r"sil(?:dim|iyorum|iniyor|indi)|kapat(?:tım|ıyorum)|kapatıldı|aç(?:tım|ıyorum)|açıldı|"
    r"indir(?:dim|iyorum)|indirildi|gönder(?:dim|iyorum)|gönderildi|kaydet(?:tim)|kaydediyorum|kaydedildi|"
    r"oluştur(?:dum|uyorum)|oluşturuldu|taşı(?:dım|yorum)|taşındı|kopyala(?:dım|yorum)|kopyalandı|"
    r"yükle(?:dim|yorum)|yüklendi|kur(?:dum|uyorum)|kuruldu|başlat(?:tım|ıyorum)|başlatıldı|"
    r"çalıştır(?:dım|ıyorum)|durdur(?:dum|uyorum)|durduruldu|yeniden adlandırdım|hallettim|tamamladım|"
    # Canlı test 3b / CU tabanı: araçsız "Kestim", "getirdim", "ayarladım" geçiyordu ("yazdım" bilerek yok: sohbet).
    r"kestim|getirdim|ayarla(?:dım|ndı)|iptal ettim|ekledim"
    r")(?![a-zçğıöşü])",
    re.IGNORECASE,
)


def claims_action(sentence: str) -> str:
    """Cümle bir bilgisayar eylemi iddia ediyorsa eşleşen ifade, değilse ""."""
    m = ACTION_CLAIM_RE.search(str(sentence or "").replace("İ", "i").lower())
    return m.group(0) if m else ""


class ClaimGate:
    """Sohbet şeridi cümle sarmalayıcısı. İddia yakalanınca `tripped` olur; o ve sonraki cümleler söylenmez."""

    def __init__(self, on_sentence):
        self._on_sentence = on_sentence
        self.tripped = False
        self.claim = ""

    def __call__(self, sentence: str) -> None:
        if self.tripped:
            return
        hit = claims_action(sentence)
        if hit:
            self.tripped = True
            self.claim = hit
            try:
                from core.system_log import system_log
                system_log("warning", "claims", f"araçsız eylem iddiası yakalandı ({hit!r}) → araç şeridine geçiliyor",
                           echo_console=False)
            except (ImportError, OSError):
                pass
            return
        self._on_sentence(sentence)
