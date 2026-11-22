"""Görev sırasında ne zaman ne söylenir — kilometre taşı politikası (ADR-041 S4).

Kod Lucy'nin cümlesini yazmaz (ADR-010): burada üretilen metin bir DURUM bildirimidir; S6'da mevcut bildirim yolu
(`_drain_bg_events` → `summarize_for_speech`) onu Lucy'nin sesine ve ruh haline çevirir.

Söylenenler: seçilen yöntem (+ neden, varsayımlar), görünür ilk sonuç, iki denemeyi aşan sorun ya da yöntem
değişimi, Eray'dan girdi gereksinimi, kanıtlı bitiş ya da nedeniyle dürüst başarısızlık. Sıradan adım bitişi
söylenmez (yalnız ilerleme satırını günceller).

ADR-044 (Adım 3): kilometre taşı bir OLAYDIR; iki cümle arasında sabit en az ara yoktur (görünür ilk sonuç yine bir
kez — "ilk" olayın kendisidir).
"""
from __future__ import annotations

FINAL = {"done", "failed", "cancelled"}
URGENT = {"need_input"}


class VoicePolicy:
    def __init__(self):
        self.said_visible = False

    def milestone(self, m, kind: str, text: str) -> dict | None:
        """Söylenecekse bildirim yükü, değilse None."""
        if kind == "visible":
            if self.said_visible:
                return None
            self.said_visible = True
        return {"mission": m.id, "task_id": m.task_id, "kind": kind, "text": str(text)[:400],
                "urgent": kind in URGENT, "final": kind in FINAL}


def plan_text(m) -> str:
    alts = [a.get("name", "") for a in m.method.get("alternatives", []) if a.get("name") != m.method.get("chosen")]
    parts = [f"Yöntem: {m.method.get('chosen', '')} — {m.method.get('why', '')}"]
    if alts:
        parts.append(f"düşünülen diğerleri: {', '.join(alts)}")
    if m.assumptions:
        parts.append(f"varsayımlar: {'; '.join(m.assumptions[:3])}")
    parts.append(f"{len(m.steps)} adım")
    return ". ".join(parts)


def done_text(m) -> str:
    ok = [e for e in m.evidence if e.get("ok")][-3:]
    proof = "; ".join(f"{e['check']}: {e['detail'][:60]}" for e in ok)
    text = f"Görev bitti ve doğrulandı ({m.method.get('chosen', '')}). Kanıt: {proof}. Klasör: {m.workspace}"
    gaps = list(getattr(m, "bilinen_eksikler", None) or [])
    if gaps:   # T10: the end critic's open gaps are told honestly, never hidden behind "done"
        text += ". Bilinen eksikler: " + "; ".join(str(g)[:120] for g in gaps[:5])
    return text


def failed_text(m) -> str:
    return f"Görev tamamlanamadı: {m.failure_reason}. Klasör: {m.workspace or '-'}"
