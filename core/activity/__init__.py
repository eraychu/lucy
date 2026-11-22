"""Etkinlik otoritesi kapısı — Lucy'nin "şu an ne yapıyorum / neden" TEK kaydı (ADR-017, Aşama 2a).

    from core import activity
    activity.start("watching", key="video", origin="self", evidence_source="tools.video",
                   evidence_detail="sistem sesi çalıyor", probe=video.is_playing)
    activity.end("video", outcome="dinleme durdu")
    activity.snapshot()      # {"focus": {...}|None, "paused": [...], "background": [...]}
    activity.prompt_line()   # bilinç bloğuna giren durum satırı

* Saf karar `machine.ActivityMachine`'de; burada yalnız kalıcılık, olay yayını ve bus bağları var.
* Her değişiklik `activity.changed` olayıyla yayınlanır (sözleşme v1, `machine` docstring'i). Dinleyiciler
  (ileride: kişilik, avatar/Body Director, otonom etkinlik, bellek) yayıncının iş parçacığında çağrılır:
  hafif kalmalı, uzun işi kendi iş parçacığına almalı.
* Kalıcılık: `data/activity.json` (`JARVIS_ACTIVITY_FILE` ile değişir). Yeniden başlatmada önceki
  etkinlikler GERİ YÜKLENMEZ — kanıt yeniden doğrulanana kadar Lucy dinleniyordur; önceki oturumun
  kaydı `last_session` olarak bilgi amaçlı tutulur. Görevlerin kendi kalıcı durumu bu modülün işi değildir
  (Task Runner, Aşama 4); burada yalnız görev kimliğine atıf vardır.
"""
from __future__ import annotations

import atexit
import copy
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from core.activity.machine import ActivityMachine, Decision
from core.activity.registry import KindSpec, get_kind, kinds, register_kind

__all__ = ["ActivityMachine", "Decision", "KindSpec", "register_kind", "kinds", "get_kind",
           "start", "touch", "end", "tick", "is_active", "snapshot", "describe", "prompt_line",
           "flush", "get_machine", "reset_for_tests"]

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FLUSH_DELAY_SEC = 1.0
CHAT_KEY = "chat"

_LOCK = threading.Lock()
_MACHINE: ActivityMachine | None = None
_LAST_SESSION: list[dict[str, Any]] = []
_SESSION_STARTED = time.time()
_PENDING: dict[str, Any] | None = None
_TIMER: threading.Timer | None = None
_BOUND = False


from core.data_paths import data_file as _data_file


def _path() -> Path:
    return _data_file("JARVIS_ACTIVITY_FILE", "activity.json")


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log(level, "activity", msg, echo_console=False)
    except (ImportError, OSError, ValueError):
        return


def get_machine() -> ActivityMachine:
    global _MACHINE
    with _LOCK:
        if _MACHINE is None:
            _MACHINE = ActivityMachine()
            _load(_MACHINE)
    _bind_bus()
    return _MACHINE


def _load(m: ActivityMachine) -> None:
    """Geçmişi yükle; önceki oturumun etkinliklerini ETKİN yapmadan `last_session`a koy."""
    global _LAST_SESSION
    from core import state_schema
    raw = state_schema.read_json(_path(), "activity")
    m.history = [h for h in (raw.get("history") or []) if isinstance(h, dict)][-50:]
    prev = [x for x in (raw.get("current") or []) if isinstance(x, dict)]
    _LAST_SESSION = [{"kind": x.get("kind"), "goal": x.get("goal", ""), "label": x.get("label", ""),
                      "note": "önceki oturum; kanıt yeniden doğrulanmadığı için sürdürülmedi"} for x in prev]
    if _LAST_SESSION:
        _log("info", f"önceki oturumdan {len(_LAST_SESSION)} etkinlik sürdürülmedi (kanıt yok)")


def _schedule_save(m: ActivityMachine) -> None:
    global _PENDING, _TIMER
    snap = m.snapshot()
    current = [x for x in [snap["focus"], *snap["paused"], *snap["background"]] if x]
    data = {"session_started": _SESSION_STARTED, "current": current,
            "history": m.recent(50), "last_session": list(_LAST_SESSION)}
    with _LOCK:
        _PENDING = copy.deepcopy(data)
        if _TIMER is None:
            _TIMER = threading.Timer(FLUSH_DELAY_SEC, flush)
            _TIMER.daemon = True
            _TIMER.start()


def flush() -> bool:
    """Bekleyen kaydı atomik yaz (zamanlayıcı, kapanış ve testler çağırır)."""
    global _PENDING, _TIMER
    with _LOCK:
        data, _PENDING = _PENDING, None
        _TIMER = None
    if data is None:
        return True
    from core import state_schema
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state_schema.stamp("activity", data), ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, path)
        return True
    except (OSError, TypeError, ValueError) as exc:
        _log("error", f"kayıt yazılamadı: {type(exc).__name__}: {exc}")
        return False


atexit.register(flush)


def _publish(events: list[dict[str, Any]]) -> None:
    if not events:
        return
    from core import bus
    for e in events:
        bus.publish(bus.ACTIVITY_CHANGED, **e)
        a = e["activity"]
        _log("info", f"{e['change']}: {a['kind']} ({a['origin']}) {a['goal'][:60]} "
                     f"[kanıt: {a['evidence']['source']}] {e['outcome']}".strip())


def _apply(events: list[dict[str, Any]]) -> None:
    if events:
        _schedule_save(get_machine())
        _publish(events)


# ---- genel API ----
def start(kind: str, *, evidence_source: str, evidence_detail: str = "", key: str = "",
          origin: str = "system", goal: str = "", why: str = "", label: str = "",
          resources: dict[str, Any] | None = None, probe: Callable[[], bool] | None = None,
          priority: int | None = None) -> Decision:
    d, events = get_machine().start(kind, evidence_source=evidence_source, evidence_detail=evidence_detail,
                                    key=key, origin=origin, goal=goal, why=why, label=label,
                                    resources=resources, probe=probe, priority=priority)
    if not d.accepted:
        _log("warning", f"reddedildi: {kind} ({d.reason})")
    _apply(events)
    return d


def touch(key: str, detail: str | None = None) -> bool:
    return get_machine().touch(key, detail)


def end(key: str, outcome: str = "bitti") -> bool:
    events = get_machine().end(key, outcome)
    _apply(events)
    return bool(events)


def is_active(key: str) -> bool:
    return str(key) in get_machine().items


def tick() -> int:
    """Bayat kanıtları kaynağına sor (inner_monologue döngüsü ~5 sn'de bir çağırır)."""
    events = get_machine().verify()
    _apply(events)
    return len(events)


def snapshot() -> dict[str, Any]:
    tick()
    return get_machine().snapshot()


def describe() -> dict[str, Any]:
    """debugPanel / teşhis için."""
    snap = snapshot()
    return {**snap, "recent": get_machine().recent(8), "last_session": list(_LAST_SESSION),
            "kinds": {k: {"layer": s.layer, "priority": s.priority, "implemented": s.implemented}
                      for k, s in kinds().items()}}


def _label(item: dict[str, Any] | None) -> str:
    if not item:
        spec = get_kind("resting")
        text = spec.label if spec else "Dinleniyorum."
    else:
        text = str(item.get("label") or "")
    try:
        from soul import persona
        user = persona.user_name() or "Eray"
    except ImportError:
        user = "Eray"
    return text.replace("{user}", user)


def prompt_line(snap: dict[str, Any] | None = None) -> str:
    """Bilinç bloğu satırı: yalnız kanıtlı etkinlikler. Ayar `activity.prompt_line` (varsayılan açık)."""
    try:
        from core import preferences
        enabled = bool(preferences.get("activity.prompt_line", True))
    except ImportError:
        enabled = True
    if not enabled:
        return ""
    s = snap if snap is not None else snapshot()
    line = f"- Şu an yaptığın (kanıtlı): {_label(s.get('focus'))}"
    if s.get("paused"):
        line += " | Arada bıraktığın: " + " ".join(_label(x) for x in s["paused"])
    if s.get("background"):
        line += " | Arka planda: " + " ".join(_label(x) for x in s["background"])
    return line + " (Ne yaptığın sorulursa YALNIZ buna dayan; kanıtı olmayan bir etkinlik uydurma.)"


# ---- bus bağları: sohbet kanıtı ----
def _on_user_activity(text: str = "", **_payload: Any) -> None:
    start("conversing", key=CHAT_KEY, origin="user", evidence_source="user.activity",
          evidence_detail=str(text or "")[:60], goal="Eray'la sohbet")


def _on_lucy_spoke(**_payload: Any) -> None:
    touch(CHAT_KEY)   # yalnız süren sohbeti tazeler; Lucy'nin kendi kendine konuşması sohbet başlatmaz


def _bind_bus() -> None:
    global _BOUND
    if _BOUND:
        return
    _BOUND = True
    from core import bus
    bus.subscribe(bus.USER_ACTIVITY, _on_user_activity, module="activity")
    bus.subscribe(bus.LUCY_SPOKE, _on_lucy_spoke, module="activity")


def reset_for_tests(path: str | None = None) -> ActivityMachine:
    """Testler için temiz makine (+ isteğe bağlı kayıt yolu)."""
    global _MACHINE, _LAST_SESSION, _PENDING, _TIMER, _BOUND
    if path is not None:
        os.environ["JARVIS_ACTIVITY_FILE"] = str(path)
    with _LOCK:
        if _TIMER is not None:
            _TIMER.cancel()
        _MACHINE, _LAST_SESSION, _PENDING, _TIMER = None, [], None, None
    _BOUND = False
    return get_machine()
