"""Unbacked-action reading (principle 11, "a command is not proof of success", applied to Lucy's own words).

History: live test 3 (2026-11-18) — a delete request fell into the tool-less chat lane and the model said "Dosyayı
buldum, siliyorum… Silindi." Nothing was deleted, yet the sentence was written to history and Lucy later believed her
own invention. A `ClaimGate` wrapped the chat-lane stream and, on a regex hit, cut the stream and re-ran the turn in
the tool lane.

REMOVED 2026-11-30 (ADR-043): that chat-lane gate is gone. It decided the lane from words: a chat answer to «Nasıl
fark ettin geldiğimi?» contained "açıldı" in an innocent sense and the turn was pushed to the tool lane (14:37:12).
The lane is now decided by the understanding alone (`core/turn/pipeline.py`, late verdicts by `core/turn/lane.py`
`LaneGate`), and the chat lane's own prompt tells her she has no hands in it (`CHAT_LANE_LINE`), so a chat reply
neither needs nor gets a word check.

What is left here is only `claims_action`, which two OTHER places still read; neither flips a lane:
- `core/turn/claim_check.py` — the tool lane's final answer when no tool ran this turn (not voiced; the model is told
  nothing was done and either calls the tool or says so);
- `core/live_voice.py` `claims_done` — a spoken reaction produced while a job is still running.
Both are word readings and remain a debt against ADR-043; replacing them with a model-layer check is an open follow-up
(2026-11-30). Do not call `claims_action` to decide a lane or any other behaviour.
"""
from __future__ import annotations

import re

_W = r"(?<![a-zçğıöşü])"
# Birinci tekil, bilgisayar eylemi, geçmiş/şimdiki zaman; ya da edilgen "…ldı/…ndi" sonuç bildirimi.
ACTION_CLAIM_RE = re.compile(
    _W + r"(?:"
    r"tıkla(?:dım|ndı)|tıklıyorum|tıklanıyor|bas(?:tım|ıyorum)(?=\s*(?:[.!…]|$))|"
    r"(?:düğme(?:ye|sine)|tuş(?:a|una)|buton(?:a|una)|simge(?:ye|sine)) bas(?:tım|ıyorum)|"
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
    """Cümle bir bilgisayar eylemi iddia ediyorsa eşleşen ifade, değilse "". Never a lane decision (see module doc)."""
    m = ACTION_CLAIM_RE.search(str(sentence or "").replace("İ", "i").lower())
    return m.group(0) if m else ""
