"""Görev sırasında ne zaman ne söylenir — kilometre taşı politikası (ADR-041 S4).

Kod Lucy'nin cümlesini yazmaz (ADR-010): burada üretilen metin bir DURUM bildirimidir; S6'da mevcut bildirim yolu
(`_drain_bg_events` → `summarize_for_speech`) onu Lucy'nin sesine ve ruh haline çevirir.

Söylenenler: seçilen yöntem (+ neden, varsayımlar), görünür ilk sonuç, iki denemeyi aşan sorun ya da yöntem
değişimi, Eray'dan girdi gereksinimi, kanıtlı bitiş ya da nedeniyle dürüst başarısızlık. Sıradan adım bitişi
söylenmez (yalnız ilerleme satırını günceller).

`canlilik.v1` açık (ADR-044, Adım 3): kilometre taşı bir OLAYDIR; iki cümle arasında sabit en az ara yoktur (görünür
ilk sonuç yine bir kez — "ilk" olayın kendisidir). Bayrak kapalı (eski yol): acil/son olmayan iki cümle arasında en az
`gap_sec` (ayar `task_engine.speak_gap_sec`).
"""
from __future__ import annotations

import time

ALWAYS = {"plan", "need_input", "done", "failed", "cancelled"}
FINAL = {"done", "failed", "cancelled"}
URGENT = {"need_input"}


def _olay_kipi() -> bool:
    try:
        from core.mind import initiative

        return initiative.canlilik_acik()
    except ImportError:
        return False


class VoicePolicy:
    def __init__(self, gap_sec: float | None = None, clock=time.monotonic):
        self._gap_sec = gap_sec
        self.clock = clock
        self.last = -1e9
        self.said_visible = False

    @property
    def gap(self) -> float:
        """Eski yol (bayrak kapalı): iki kendiliğinden ilerleme cümlesi arası en az süre."""
        if self._gap_sec is not None:
            return float(self._gap_sec)
        try:
            from core import config

            return float(config.get("task_engine.speak_gap_sec"))
        except (ImportError, TypeError, ValueError):
            return 60.0

    def milestone(self, m, kind: str, text: str) -> dict | None:
        """Söylenecekse bildirim yükü, değilse None."""
        now = self.clock()
        if kind == "visible":
            if self.said_visible:
                return None
            self.said_visible = True
        if kind not in ALWAYS and not _olay_kipi() and now - self.last < self.gap:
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
