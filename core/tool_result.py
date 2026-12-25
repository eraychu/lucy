"""Yapısal araç sonucu — G-SEC ölçüt (d) (ADR-013), Tool Runtime'ın sınıflandırıcı dilimi (ADR-018).

Araç başarısı önceden metin önekinden ve TUTARSIZ tahmin ediliyordu: `core/brain.py` yalnız "HATA" ile
BAŞLAYANI hata sayıyordu → "DOSYA YAZMA HATASI", "KOMUT HATASI", "Kullanıcı onay vermedi", "KUM HAVUZU ENGELİ"
başarı (ok=True) görünüyordu; `fast_reflex` "AÇMA HATASI"nı "açıldı" sanıyordu. Bu modül tek yerde sınıflar:

    ok | error | denied | blocked | timeout | empty | unverified | deferred

Araçlar bugün metin döndürmeye devam eder (Aşama 3'te tipli `ToolResult` doğrudan dönecek); tüketiciler
(`brain` olayları, gözlemci, planlayıcı, hızlı refleks) yalnız `classify()` kullanır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

STATUSES = ("ok", "error", "denied", "blocked", "timeout", "empty", "unverified", "deferred")
SIBLING_FEEDBACK_PREFIX = "YAN ÖĞE METNİ DEĞİŞTİ —"

_RULES: list[tuple[str, re.Pattern]] = [
    ("denied", re.compile(r"^\s*Kullanıcı onay vermedi")),
    # Adım 4: çizgi işi Eray yokken ertelendi (`onay_bekliyor`; Eray dönünce sorulur) — başarısızlık değil, iş açık.
    ("deferred", re.compile(r"^\s*YAPILMADI — ertelendi\b")),
    ("blocked", re.compile(r"^\s*(?:ACİL KILL-SWITCH|ACİL DURDURMA|KUM HAVUZU ENGELİ|repeat_loop:|YAPILMADI\b|"
                           r"Onaysız kod üretip çalıştırma güvenlik nedeniyle kapalı)")),
    # "Sent, not read back" (ADR-073 hands return evidence): the project's own result formats, listed here and nowhere
    # else. `DOĞRULANAMADI ...` = the hand looked and the effect did not show; `<WORD> (... okunamaz): ...` = the hand
    # could only send (key, request, command) and could not look (`GÖNDERİLDİ (okunamaz)`, `PLANLANDI (kabul edildi,
    # sonucu okunamaz)`). A hand that reads the effect back reports the state it read instead (status stays `ok`).
    ("unverified", re.compile(r"^\s*DOĞRULANAMADI|^\s*[A-ZÇĞİÖŞÜ]+\s\([^)\n]*okunamaz\)")),
    ("timeout", re.compile(r"^\s*[A-ZÇĞİÖŞÜ ]*ZAMAN AŞIMI")),
    ("empty", re.compile(r"^\s*(?:SONUÇ YOK|BULUNAMADI|\[Pano boş\]|BİLGİ: Doğrudan açılacak)")),
    ("error", re.compile(r"^\s*Hata:|^\s*(?:[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ ]*\s)?HATA(?:SI)?\b|^\s*Araç (?:çağrısı işlenemedi|hatası)"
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


_VERI_ACILIS = re.compile(r"^\s*<dis_veri\b[^>]*>\s*")


def unwrap(text) -> str:
    """Kırmızı çizgi 3 veri sınırıyla (`<dis_veri kaynak=…>…</dis_veri>`, `core/redline/icerik.sar`) sarılmış sonucun
    iç metni — sınıflandırma ve önizleme aracın kendi metnine bakar. Sarılmamışsa olduğu gibi."""
    t = str(text or "")
    if not _VERI_ACILIS.match(t):
        return t
    return re.sub(r"\s*</dis_veri>", "", _VERI_ACILIS.sub("", t, count=1), count=1, flags=re.IGNORECASE)


# Only interpret a producer's own status lines. A file or a search hit may contain the same words.
_FILE_BATCH = frozenset({"make_dir", "move_path", "copy_path", "zip_paths", "unzip"})
_DOC_OUTPUT = frozenset({"write_document", "edit_document", "make_qr", "save_screenshot", "transcribe_media"})


def pending_click(tool, text) -> bool:
    return tool == "click_ui_element" and unwrap(text).lstrip().startswith(SIBLING_FEEDBACK_PREFIX)


def classify(text, tool: str = "") -> ToolResult:
    """Araç çıktısı → yapısal sonuç. Boş çıktı `empty` sayılır."""
    t = str(text or "")
    head = unwrap(t).strip()[:120]
    if not head:
        return ToolResult("empty", t, tool)
    if tool in _FILE_BATCH and head.startswith(("KISMEN:", "ATLANDI:")):
        return ToolResult("unverified", t, tool)
    if tool in _DOC_OUTPUT and head.startswith("YAZILMADI:"):
        return ToolResult("blocked", t, tool)
    if tool == "read_document" and head.startswith(("OKUNAMADI:", "SAYFA BULUNAMADI:", "ARALIK ANLAŞILMADI:")):
        return ToolResult("error", t, tool)
    if tool == "ekranda_yap" and head.startswith(("[ekranda_yap] Çizim tuvalde ama",
                                                 "[ekranda_yap] Yapıldı (elin sözü;")):
        return ToolResult("unverified", t, tool)
    if pending_click(tool, head):
        return ToolResult("unverified", t, tool)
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
                          status=r.status, preview=" ".join(unwrap(text).split())[:140], background=True)
    except ImportError:
        pass
    return r
