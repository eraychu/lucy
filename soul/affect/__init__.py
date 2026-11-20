"""Lucy duygu otoritesi v2 — duygu takip modülü (ADR-031).

`soul/mood.py` sayısal çekirdek ve TEK depodur (`data/mood.json`, ADR-001). Bu paket onun nedenli
katmanıdır:

- `appraisal`  — olay → etki + Türkçe neden (tek değerlendirme yolu; mood kilidi altında çalışır),
- `grievances` — kırgınlık defteri (K4 ilişki kanalının ilk dilimi),
- `snapshot`   — tek okuma API'si (`AffectSnapshot`, `prompt_block`, `expression`).

Yazma kapıları (hepsi mood çekirdeğine iner): `appraise(AffectEvent)`, `mood.on_user_message`,
`mood.apply_touch`, `mood.apply_absence`, `mood.apply_ignored`, `mood.apply_rival` (C3 kıskançlık), `mood.note_refusal`
(C3 öfkeyle ret). Her değişim `AFFECT_CHANGED` (v1) olarak yayınlanır; avatar,
ses tonu, inisiyatif ve ileride Body Director ("tepki projesi") ile Agenda bunu dinler.
Bayrak: `affect.v2` (kapalıyken prompt eski `mood.prompt_line` yolunu kullanır).
"""
from __future__ import annotations

from dataclasses import dataclass, field

CONTRACT_VERSION = 1


@dataclass(frozen=True)
class AffectEvent:
    kind: str                 # touch | utterance | absence | ignored | rival
    sub: str = ""             # touch: headpat/poke/shake ; utterance: (boş) ; ignored: kaynak (seslenme)
    region: str = ""
    intensity: float = 0.5
    text: str = ""
    minutes: float = 0.0
    meta: dict = field(default_factory=dict)


def enabled() -> bool:
    try:
        from core import config
        return bool(config.get("affect.v2"))
    except (ImportError, KeyError):
        return True


def appraise(event: AffectEvent) -> dict:
    """Tek giriş kapısı: olayı duygu çekirdeğine işle. Güncel durum sözlüğünü döndürür."""
    from soul import mood

    if event.kind == "touch":
        return mood.apply_touch(event.sub, event.region, event.intensity)
    if event.kind == "utterance":
        # A3c: canlı yolda tetik Anlama'nın tutumu (meta["tutum"]); yoksa eski kelime yolu.
        return mood.on_user_message(event.text, signals=event.meta["tutum"] if "tutum" in event.meta else None)
    if event.kind == "absence":
        return mood.apply_absence(event.minutes)
    if event.kind == "ignored":
        # C3 K6: cevapsız seslenme ("umursanmadım" düzeyi = intensity) → hafif kırgınlık + neden (defter değil).
        return mood.apply_ignored(event.intensity, event.sub or "seslenme")
    if event.kind == "rival":
        # C3 K4: ekranda başka bir YZ (soul/jealousy_guard; text = rakibin adı, intensity = yakınlık × yenilik).
        return mood.apply_rival(event.intensity, event.text)
    raise ValueError(f"bilinmeyen duygu olayı: {event.kind}")


def publish_pending() -> int:
    """Bekleyen değerlendirmeleri AFFECT_CHANGED olarak yayınla (mood kilidi dışında çağrılır)."""
    from soul.affect import appraisal

    recs = appraisal.drain()
    if not recs:
        return 0
    try:
        from core import bus
    except ImportError:
        return 0
    for rec in recs:
        try:
            bus.publish(bus.AFFECT_CHANGED, v=CONTRACT_VERSION, kind=rec.get("kind"), cause=rec.get("cause"),
                        effect=rec.get("effect"))
        except (AttributeError, ValueError):
            return 0
    return len(recs)


def snapshot():
    from soul.affect.snapshot import build

    return build()


def prompt_block(user_text: str = "") -> str:
    from soul.affect.snapshot import build

    return build(user_text=user_text).prompt_block()


def expression(user_text: str = ""):
    from soul.affect.snapshot import build

    return build(user_text=user_text).expression()


def _on_presence(**payload) -> None:
    """Eray döndü → yokluğu değerlendir (bağa göre özlem / habersizse hafif kırgınlık)."""
    view = payload.get("view") or {}
    if payload.get("new") == "present" and payload.get("old") == "away" and view.get("returned"):
        try:
            appraise(AffectEvent("absence", minutes=float(view.get("last_away_minutes") or 0.0)))
        except (ValueError, TypeError):
            pass


try:
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="affect")
except (ImportError, AttributeError, ValueError):
    pass
