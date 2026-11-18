"""Görev ve söz defteri — Lucy'nin açık işleri (canlı test 3 bulgusu, 2026-11-18).

Eray "masaüstündeki dosyayı sil" dedi; Lucy adı anlamayıp sordu ("körlemesine silmeyeyim"). Eray netleştirince
cevap sohbet sanıldı, Lucy "bakıyorum, bulunca söylerim" deyip işi unuttu. Eray'ın isteği: "her şeyi kaydetsin,
söylediklerini unutmasın, görevler dahil; anlamadığında o anki ruh haline göre sorsun".

Bu modül bir araç şeridi turunun SONUCUNU okur (agent_events: görev hedefi + araç sonuçları, `core/tool_result`)
ve işi kaydeder:
- netleştirme bekliyor: Lucy soru sorduysa → Eray'ın sonraki kısa cevabı işin devamı sayılır (`plan_turn`),
- yapıldı: doğrulanmış başarılı araç + soru yok,
- başarısız: araç hatası / bulunamadı / doğrulanamadı (Lucy bunu unutmaz, sorulunca dürüstçe söyler),
- vazgeçildi: Eray "vazgeç / boşver / gerek yok" dedi.
Açık işler bilinç bloğunda görünür (en çok 3). Kod cümle yazmaz (ADR-010): yalnız durum bildirir.
Kalıcılık: `data/commitments.json` (son 1 saat; git dışı).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
STORE = Path(os.getenv("JARVIS_COMMITMENTS_FILE") or (BASE_DIR / "data" / "commitments.json"))
OPEN_STATES = ("netleştirme bekliyor", "açık", "başarısız")
FOLLOWUP_SEC = 5 * 60       # netleştirme cevabı bu süre içinde gelirse işin devamı
KEEP_OPEN_SEC = 15 * 60     # açık iş bilinç bloğunda bu kadar kalır
KEEP_FILE_SEC = 60 * 60

_CANCEL_RE = re.compile(r"(?<![a-zçğıöşü])(vazge[çc]|bo[şs]ver|gerek yok|unut gitsin|iptal|kalsın|kalsin)",
                        re.IGNORECASE)
_ASK_RE = re.compile(r"\?\s*$|(?<![a-zçğıöşü])(hangisi|hangisini|emin misin|onu mu|bunu mu|ne demek istedin)",
                     re.IGNORECASE)
_PROMISE_RE = re.compile(r"(?<![a-zçğıöşü])(bakıyorum|bakayım|bulunca söylerim|hallederim|hemen yapıyorum|ilgileniyorum)",
                         re.IGNORECASE)

_LOCK = threading.Lock()
_ITEMS: list[dict] = []
_LOADED = {"v": False}


def _now() -> float:
    return time.time()


def _load() -> None:
    if _LOADED["v"]:
        return
    _LOADED["v"] = True
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
        cutoff = _now() - KEEP_FILE_SEC
        _ITEMS.extend(x for x in (data.get("items") or []) if float(x.get("updated") or 0) >= cutoff)
    except (OSError, ValueError, AttributeError):
        pass


def _save() -> None:
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": _ITEMS[-20:]}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError:
        pass


def pending(now: float | None = None) -> dict | None:
    """En son açık iş (netleştirme bekliyor / açık / başarısız), süresi dolmamışsa."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        for item in reversed(_ITEMS):
            if item["status"] in OPEN_STATES and t - float(item["updated"]) <= KEEP_OPEN_SEC:
                return dict(item)
    return None


def is_followup(message: str, now: float | None = None) -> dict | None:
    """Bu mesaj, netleştirme bekleyen işin cevabı mı? (kısa, iptal değil, birkaç dakika içinde)"""
    t = _now() if now is None else now
    item = pending(t)
    if not item or item["status"] != "netleştirme bekliyor" or t - float(item["updated"]) > FOLLOWUP_SEC:
        return None
    text = str(message or "").strip()
    if not text or _CANCEL_RE.search(text) or len(text) > 140:
        return None
    return item


def note_user(message: str, now: float | None = None) -> None:
    """Eray vazgeçtiyse açık işi kapat."""
    if not _CANCEL_RE.search(str(message or "")):
        return
    t = _now() if now is None else now
    with _LOCK:
        _load()
        for item in reversed(_ITEMS):
            if item["status"] in OPEN_STATES:
                item.update(status="vazgeçildi", updated=t)
                _save()
                return


def on_turn_done(goal: str, answer: str, statuses: list[str], *, lane: str, continuing: bool = False,
                 now: float | None = None) -> dict | None:
    """Araç şeridi turu bitti: işi kaydet/güncelle. `continuing`: tur, açık işin devamıydı."""
    if lane != "tool":
        return None
    t = _now() if now is None else now
    ans = " ".join(str(answer or "").split())
    asked = bool(_ASK_RE.search(ans))
    ok = any(s == "ok" for s in statuses)
    bad = [s for s in statuses if s in ("error", "empty", "unverified", "timeout", "blocked", "denied")]
    if asked:
        status = "netleştirme bekliyor"
    elif "denied" in statuses:
        status = "vazgeçildi"
    elif ok and not bad:
        status = "yapıldı"
    elif bad:
        status = "başarısız"
    elif _PROMISE_RE.search(ans):
        status = "açık"
    else:
        return None
    with _LOCK:
        _load()
        target = None
        if continuing:
            target = next((x for x in reversed(_ITEMS) if x["status"] in OPEN_STATES), None)
        if target is None:
            target = {"goal": str(goal or "")[:160], "created": t}
            _ITEMS.append(target)
        target.update(status=status, updated=t, last=ans[:160], tools=list(statuses)[-6:])
        del _ITEMS[:-20]
        _save()
        return dict(target)


def _ago(sec: float) -> str:
    sec = max(0, int(sec))
    return "az önce" if sec < 90 else f"{sec // 60} dk önce"


def prompt_line(now: float | None = None) -> str:
    """Bilinç bloğu satırı: açık işler (durum bildirimi, cümle değil)."""
    t = _now() if now is None else now
    with _LOCK:
        _load()
        items = [x for x in _ITEMS if x["status"] in OPEN_STATES and t - float(x["updated"]) <= KEEP_OPEN_SEC][-3:]
        done = [x for x in _ITEMS if x["status"] == "yapıldı" and t - float(x["updated"]) <= 600][-2:]
    if not items and not done:
        return ""
    parts = [f"\"{x['goal'][:70]}\" → {x['status']} ({_ago(t - float(x['updated']))})" for x in items]
    parts += [f"\"{x['goal'][:50]}\" → yapıldı, doğrulandı ({_ago(t - float(x['updated']))})" for x in done]
    return ("- İşlerin (görev defteri): " + "; ".join(parts) + ". Açık işi unutma: Eray'ın şimdiki sözü onun devamı "
            "olabilir; bitirince ya da yapamazsan sonucu kendin söyle. Yapılmamış işi yapıldı gibi anlatma.")


def reset_for_tests(path: str | None = None) -> None:
    global STORE
    with _LOCK:
        _ITEMS.clear()
        _LOADED["v"] = True
        if path:
            STORE = Path(path)
