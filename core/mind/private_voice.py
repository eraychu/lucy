"""Özel iç ses — Lucy'nin içinden geçen ama SÖYLEMEDİĞİ düşünceler ve ukdeleri (Adım 3; ADR-044).

"Düşünmek" ile "söylemek" ayrıdır: iç ses bir düşünce üretir, düşünce buraya yazılır ve gücü oranında `ic_ses`
dürtüsünü besler (`core/mind/initiative.feed_event`); söz yalnız o dürtü ateşlenince doğar (`inner_monologue`).
Söylenmeyen düşünce silinmez, kendiliğinden söner. Ukde (Eray'ın reddiyle içinde kalan istek) aynı yolla, daha yavaş
söner; reddedilen isteğin ukdesinin otoritesi ve kalıcılığı `core/mind/will`dir (`data/will.json`), burada görünür.

- Sayaç ya da kota yoktur: her kaydın gücü `siddet · exp(-yaş / tau)` ile söner; `unutma_esigi`nin altına inen iz
  artık akla gelmez. Sönme süreleri yalnız `config/persona.yaml` → `ic_dunya.ozel_ses` altında (günlük kaymalı).
- Bilinç bloğuna iki satırla girer ("Söylemediğin düşüncelerin", "Ukdelerin"); bölüm `BOLUM_SINIRI` ile sınırlıdır
  (bilinç bloğunu şişirmez, tekrar yasağı satırını dışarı itmez). Sorulursa Lucy bunları anlatabilir.
- Düşünceler saf RAM durumu; tek yazar bu modül; modül kilidiyle korunur.
"""
from __future__ import annotations

import math
import threading
import time
import uuid
from collections import deque

KINDS = ("dusunce", "ukde")
# Mühendislik (bellek sınırı, davranış sayısı değil): sönmüş kayıtlar zaten görünmez; sınır yalnız RAM'i tutar.
_HAFIZA = 64
# Mühendislik (istem bütçesi): bilinç bloğu (`prompt.section_cap_chars` = 3000) içinde özel iç sesin payı.
BOLUM_SINIRI = 480
# Mühendislik: tek bir düşüncenin istemde görünen uzunluğu (istem bütçesi; sözün kendisi kısaltılmaz).
_SATIR_KIRP = 160

_LOCK = threading.RLock()
_ITEMS: deque[dict] = deque(maxlen=_HAFIZA)


def _params() -> dict:
    from core.mind import urges

    return urges.params()["ozel_ses"]


def _strength(item: dict, now: float, p: dict) -> float:
    tau = float(p["ukde_tau_sn"] if item["tur"] == "ukde" else p["dusunce_tau_sn"])
    return float(item["siddet"]) * math.exp(-max(0.0, now - float(item["at"])) / tau)


def note_thought(text: str, kind: str = "dusunce", strength: float = 0.5, screen_version=None,
                 now: float | None = None) -> dict:
    """İçinden geçen bir düşünceyi (ya da ukdeyi) yaz. Söylenmez; gücü zamanla söner."""
    if kind not in KINDS:
        raise ValueError(f"bilinmeyen iç ses türü: {kind}")
    metin = " ".join(str(text or "").split())
    if not metin:
        return {}
    try:
        s = float(strength)
    except (TypeError, ValueError):
        s = 0.0
    s = max(0.0, min(1.0, s)) if math.isfinite(s) else 0.0
    item = {"id": uuid.uuid4().hex[:10], "metin": metin, "tur": kind, "siddet": s,
            "at": time.time() if now is None else float(now), "soylendi": False, "ekran": screen_version}
    with _LOCK:
        _ITEMS.append(item)
    return dict(item)


def recent(limit: int = 8, kind: str | None = None, now: float | None = None) -> list[dict]:
    """Son kayıtlar (eskiden yeniye), sönmüş güçleriyle (`guc`). Unutulmuş izler dahil değildir."""
    t = time.time() if now is None else float(now)
    p = _params()
    with _LOCK:
        items = [dict(i) for i in _ITEMS if kind is None or i["tur"] == kind]
    out = []
    for i in items:
        i["guc"] = _strength(i, t, p)
        if i["guc"] >= float(p["unutma_esigi"]):
            out.append(i)
    if kind in (None, "ukde"):
        out = sorted(out + _will_grudges(t), key=lambda x: float(x["at"]))
    return out[-max(1, int(limit)):]


def _will_grudges(now: float) -> list[dict]:
    """Eray'ın reddinden kalan ukdeler (Task 5): otoritesi ve kalıcılığı `core/mind/will`; burada yalnız görünür
    (kopya tutulmaz; aynı sönme süresi `ozel_ses.ukde_tau_sn`)."""
    try:
        from core.mind import will

        return will.grudges(now=now)
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        return []


def strongest_unspoken(kind: str = "dusunce", usable=None, now: float | None = None) -> dict | None:
    """Henüz söylenmemiş en güçlü (sönmüş haliyle) kayıt. `usable(item)`: çağıranın tazelik denetimi (ör. dayandığı
    ekran hâlâ aynı mı)."""
    cands = [i for i in recent(_HAFIZA, kind=kind, now=now) if not i["soylendi"]]
    if usable is not None:
        cands = [i for i in cands if usable(i)]
    return max(cands, key=lambda i: (i["guc"], i["at"])) if cands else None


def mark_spoken(item_id: str) -> bool:
    with _LOCK:
        for i in _ITEMS:
            if i["id"] == item_id:
                i["soylendi"] = True
                return True
    return False


def _line(head: str, items: list[dict], budget: int) -> str:
    """`head` + en güçlü/en yeni kayıtlar, bütçeye sığdığı kadar (en az biri, kırpılarak)."""
    picked: list[str] = []
    size = len(head) + 2
    for i in sorted(items, key=lambda x: (x["guc"], x["at"]), reverse=True):
        piece = f"«{i['metin'][:_SATIR_KIRP]}»"
        if picked and size + len(piece) + 2 > budget:
            break
        picked.append(piece)
        size += len(piece) + 2
    return (head + "; ".join(picked) + ".")[:budget] if picked else ""


def prompt_lines(now: float | None = None, cap: int = BOLUM_SINIRI) -> list[str]:
    """Bilinç satırları: söylenmeyen düşünceler ve ukdeler (toplam `cap` karakter). Sönmüş kayıt girmez."""
    live = recent(_HAFIZA, now=now)
    thoughts = [i for i in live if i["tur"] == "dusunce" and not i["soylendi"]]
    grudges = [i for i in live if i["tur"] == "ukde"]
    out: list[str] = []
    budget = int(cap)
    if grudges:
        line = _line("- Ukdelerin (içinde kalanlar; sorulursa anlatabilirsin): ", grudges, budget // 2 if thoughts else budget)
        if line:
            out.append(line)
            budget -= len(line) + 1
    if thoughts and budget > 0:
        line = _line("- Söylemediğin düşüncelerin (içinden geçti, söylemedin; sorulursa anlatabilirsin): ", thoughts,
                     budget)
        if line:
            out.insert(0, line)
    return out


def snapshot(now: float | None = None) -> list[dict]:
    """Teşhis: görünür kayıtlar."""
    return recent(_HAFIZA, now=now)


def reset_for_tests() -> None:
    with _LOCK:
        _ITEMS.clear()
