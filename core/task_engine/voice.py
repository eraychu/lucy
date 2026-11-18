"""Görev sırasında ne zaman ne söylenir — kilometre taşı politikası (ADR-041 S4).

Kod Lucy'nin cümlesini yazmaz (ADR-010): burada üretilen metin bir DURUM bildirimidir; S6'da mevcut bildirim yolu
(`_drain_bg_events` → `summarize_for_speech`) onu Lucy'nin sesine ve ruh haline çevirir.

Söylenenler: seçilen yöntem (+ neden, varsayımlar), görünür ilk sonuç, iki denemeyi aşan sorun ya da yöntem
değişimi, Eray'dan girdi gereksinimi, kanıtlı bitiş ya da nedeniyle dürüst başarısızlık. Sıradan adım bitişi
söylenmez (yalnız ilerleme satırını günceller). Acil/son olmayan iki cümle arasında en az `gap_sec`.
"""
from __future__ import annotations

import time

ALWAYS = {"plan", "need_input", "done", "failed", "cancelled"}
FINAL = {"done", "failed", "cancelled"}
URGENT = {"need_input"}


class VoicePolicy:
    def __init__(self, gap_sec: float | None = None, clock=time.monotonic):
        if gap_sec is None:
            try:
                from core import config

                gap_sec = float(config.get("task_engine.speak_gap_sec"))
            except (ImportError, TypeError, ValueError):
                gap_sec = 60.0
        self.gap = float(gap_sec)
        self.clock = clock
        self.last = -1e9
        self.said_visible = False

    def milestone(self, m, kind: str, text: str) -> dict | None:
        """Söylenecekse bildirim yükü, değilse None."""
        now = self.clock()
        if kind == "visible":
            if self.said_visible:
                return None
            self.said_visible = True
        if kind not in ALWAYS and now - self.last < self.gap:
            return None
        self.last = now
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
    return f"Görev bitti ve doğrulandı ({m.method.get('chosen', '')}). Kanıt: {proof}. Klasör: {m.workspace}"


def failed_text(m) -> str:
    return f"Görev tamamlanamadı: {m.failure_reason}. Klasör: {m.workspace or '-'}"
