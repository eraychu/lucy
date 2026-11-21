"""Yapısal araç sonucu — G-SEC ölçüt (d) (ADR-013), Tool Runtime'ın sınıflandırıcı dilimi (ADR-018).

Araç başarısı önceden metin önekinden ve TUTARSIZ tahmin ediliyordu: `core/brain.py` yalnız "HATA" ile
BAŞLAYANI hata sayıyordu → "DOSYA YAZMA HATASI", "KOMUT HATASI", "Kullanıcı onay vermedi", "KUM HAVUZU ENGELİ"
başarı (ok=True) görünüyordu; `fast_reflex` "AÇMA HATASI"nı "açıldı" sanıyordu. Bu modül tek yerde sınıflar:

    ok | error | denied | blocked | timeout | empty | unverified

Araçlar bugün metin döndürmeye devam eder (Aşama 3'te tipli `ToolResult` doğrudan dönecek); tüketiciler
(`brain` olayları, gözlemci, planlayıcı, hızlı refleks) yalnız `classify()` kullanır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

STATUSES = ("ok", "error", "denied", "blocked", "timeout", "empty", "unverified")

_RULES: list[tuple[str, re.Pattern]] = [
    ("denied", re.compile(r"^\s*Kullanıcı onay vermedi")),
    ("blocked", re.compile(r"^\s*(?:ACİL KILL-SWITCH|ACİL DURDURMA|KUM HAVUZU ENGELİ|repeat_loop:|"
                           r"Onaysız kod üretip çalıştırma güvenlik nedeniyle kapalı)")),
    ("unverified", re.compile(r"^\s*DOĞRULANAMADI")),
    ("timeout", re.compile(r"^\s*[A-ZÇĞİÖŞÜ ]*ZAMAN AŞIMI")),
    ("empty", re.compile(r"^\s*(?:SONUÇ YOK|BULUNAMADI|\[Pano boş\]|BİLGİ: Doğrudan açılacak)")),
    ("error", re.compile(r"^\s*(?:[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ ]*\s)?HATA(?:SI)?\b|^\s*Araç (?:çağrısı işlenemedi|hatası)"
                         r"|^\s*Traceback|^\s*BAŞARISIZ|^\s*\[Hata\]")),
]


@dataclass(frozen=True)
class ToolResult:
    status: str
    text: str = ""
    tool: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def classify(text, tool: str = "") -> ToolResult:
    """Araç çıktısı → yapısal sonuç. Boş çıktı `empty` sayılır."""
    t = str(text or "")
    if not t.strip():
        return ToolResult("empty", t, tool)
    head = t.lstrip()[:120]
    for status, rx in _RULES:
        if rx.search(head):
            return ToolResult(status, t, tool)
    return ToolResult("ok", t, tool)


def is_ok(text, tool: str = "") -> bool:
    return classify(text, tool).ok


_VERIFIED_RE = re.compile(r"(?<![\w])doğrulandı(?![\w])")


def verified(text, tool: str = "") -> bool:
    """Başarılı sonuç aracın kendi doğrulama damgasını ("(doğrulandı)") taşıyor mu? Biçim işi (CT1 B8): Türkçe
    katlamayla sözcük aranır; "doğrulanamadı" sayılmaz. Tek kaynak: denetçi uzlaşması ve beynin denetçi kapısı.
    Damgaya YALNIZ doğrulama sözleşmeli araçlarda güvenilir (`critic.VERIFY_CONTRACT_TOOLS`); seçim çağıranındır."""
    if not classify(text, tool).ok:
        return False
    folded = str(text or "").replace("İ", "i").replace("I", "ı").casefold()
    return bool(_VERIFIED_RE.search(folded))


def note_finished(task_id: str, tool: str, text, sec: float = 0.0) -> ToolResult:
    """Arka plan ajanı da `tool_finished` olayı üretsin (critic/gözlemci kanıt görsün). Sonucu döndürür."""
    r = classify(text, tool)
    try:
        from core import agent_events

        agent_events.emit("tool_finished", task_id=task_id, name=tool, sec=round(float(sec), 2), ok=r.ok,
                          status=r.status, preview=" ".join(str(text or "").split())[:140], background=True)
    except ImportError:
        pass
    return r
