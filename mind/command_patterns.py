"""Konuşma komut kalıpları — duraklatma/durdurma/devam/çıkış/uyku regex'leri."""

import re

EXIT_PHRASES = (
    "jarvis kapat",
    "lucy kapat",
    "kendini kapat",
    "programı kapat",
    "görüşürüz jarvis",
    "çıkış yap",
    "sohbeti bitir",
)

SLEEP_PHRASES = (
    "uyku moduna geç",
    "beklemeye geç",
    "şimdilik sus",
    "uykuya geç",
    "uyku modu",
)

BARE_STOP_RE = re.compile(r"^(?:tamam\s+)?(?:dur|durdur|sus|kes|iptal|boşver|yeter)[.!?]*$")
PAUSE_RE = re.compile(r"(?<!\w)(?:bekle|duraklat|bir saniye)(?!\w)")
RESUME_RE = re.compile(r"(?<!\w)(?:devam|devam et|sürdür|hadi)(?!\w)")
STOP_RE = re.compile(r"(?<!\w)(?:dur|durdur|iptal|vazgeç|kes|bırak|yeter|boşver|sus)(?!\w)")
