"""ResultDesk (step 5 MM3): which Eray-mission outcomes are still untold, and the existing path that tells them.

It writes no sentence for Lucy and adds no voice: a result is routed by fact, not by a timer —
- Eray away -> one `absence.record("is_sonucu", ...)` (the desk is the only writer of these for Eray missions; the
  return report tells it);
- Eray present + failed / needs input -> urgent: the existing notifier (`mind/bg_events` ->
  VoiceGate, floor respected);
- Eray present + routine done -> the urge channel `haber` when it exists and `yasam.v1` is on (Lucy tells it when she
  wants to, from her life loop's snapshot), otherwise the same notifier path.
- 12-16 long jobs: `blocked` (his job waits on something only he can fix: model credit / key) is urgent like
  `need_input`; away -> an absence record (`olay`). While he is away, every routed final result, approval wait and block
  also goes to his phone when he paired a Telegram bot (`reach.telefon`, in her words; else the record is the report).
Lucy's own missions (`lucy_hedefi`) and sub-agents (`kind="alt"`, reported through the root) are skipped: autonomy
owns the former (preflight D2). `Mission.anlatildi` is the durable "told" mark; the untold list is rebuilt from the
mission records on recover, so nothing is persisted here.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from core.task_engine import voice

URGENT_KINDS = frozenset({"failed", "need_input", "blocked"})   # a parent failing is Lucy's backlog review (hooks)
_TERMINAL_KIND = {"tamamlandı": "done", "başarısız": "failed"}


def _swallowed() -> None:
    from core.jarvis_log import swallowed
    swallowed()


def _default_away() -> bool:
    try:
        from core import presence
        return bool(presence.is_away())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _default_absence(tur: str, ozet: str, kanit: list, ref: str, basarili) -> str:
    from core.presence import absence
    return str(absence.record(tur, ozet, kanit=kanit, ref=ref, basarili=basarili).get("id") or "")


def _default_feed(strength: float, reason: str) -> bool:
    """Routine news: the urge channel `haber` and a wake of her life loop (she tells it when she wants to); False when
    the channel or yasam is absent."""
    try:
        from core import config
        from core.mind import urges
        if "haber" not in urges.CHANNELS or not config.get("yasam.v1"):
            return False
        urges.feed("haber", strength, reason)
        from core.mind import self_loop

        self_loop.uyandir("is_haber", f"Eray'ın bir işi bitti: {str(reason or '')[:120]}")
        return True
    except (ImportError, AttributeError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def is_eray_mission(m) -> bool:
    if str(getattr(m, "kind", "gorev") or "gorev") == "alt":
        return False
    return str((getattr(m, "yetki", None) or {}).get("kaynak") or "") != "lucy_hedefi"


def _importance(m) -> float:
    """Urge strength from the mission's importance (Eray's `hemen` weighs more). Shape, not a quota."""
    return 1.0 if str(getattr(m, "oncelik", "") or "") == "hemen" else 0.6


class ResultDesk:
    def __init__(self, *, notifier: Callable[[dict], None] | None = None, away: Callable[[], bool] | None = None,
                 absence_record: Callable[..., str] | None = None, feed: Callable[[float, str], bool] | None = None,
                 save: Callable[[Any], None] | None = None, phone: Callable[[Any, str, str], None] | None = None):
        """`notifier(payload)`: the engine's existing notifier (bg_events -> VoiceGate); `save(m)`: persists
        `Mission.anlatildi` (MissionStore.save)."""
        self._notifier = notifier
        self._away = away or _default_away
        self._absence = absence_record or _default_absence
        self._feed = feed or _default_feed
        self._save = save
        # `(m, kind, text)`: his phone while he is away (12-16). None = no phone (tests, copies); only the production
        # entry (`hooks.ensure`) passes `reach.telefon`.
        self._phone = phone
        self._lock = threading.Lock()
        self._untold: dict[str, dict] = {}   # mid -> item (in-memory view; durable mark is Mission.anlatildi)
        self._missions: dict[str, Any] = {}

    # ------------------------------------------------------------------ engine hooks
    def on_finished(self, m) -> str:
        """Engine.on_finished: route a terminal Eray mission's result. Returns the route taken ('' = skipped)."""
        kind = _TERMINAL_KIND.get(str(getattr(m, "phase", "") or ""))
        if kind is None or not is_eray_mission(m) or getattr(m, "anlatildi", False):
            return ""   # vazgeçildi: Eray stopped it himself; yarıda_kaldı is reported by the recover flow (Q2)
        text = voice.done_text(m) if kind == "done" else voice.failed_text(m)
        return self._route(m, kind, text)

    def on_milestone(self, m, kind: str, text: str) -> str:
        """A blocking milestone (need_input) is urgent; others go through the engine's VoicePolicy."""
        if kind not in URGENT_KINDS or not is_eray_mission(m):
            return ""
        return self._route(m, kind, text, final=False)

    def recover(self, missions) -> list[str]:
        """Startup (`hooks._recover`): rebuild the untold view from mission records (finished Eray missions not yet
        told; the away ones were handed to the absence report and are marked told). Each one feeds the `haber` urge
        once and waits as `haber` in her snapshot (Lucy tells it when she wants to); without that channel it
        goes once through the notifier (non-urgent), like a live routine result. Returns the recovered mids."""
        yeni: list = []
        with self._lock:
            for m in missions or ():
                kind = _TERMINAL_KIND.get(str(getattr(m, "phase", "") or ""))
                if kind and is_eray_mission(m) and not getattr(m, "anlatildi", False) and m.id not in self._untold:
                    text = voice.done_text(m) if kind == "done" else voice.failed_text(m)
                    item = self._item(m, kind, text, "baglam", t=float(getattr(m, "updated", 0.0) or 0.0))
                    item["urgent"] = False   # an old result: news Lucy tells when she wants to, not an interruption
                    self._untold[m.id] = item
                    self._missions[m.id] = m
                    yeni.append((m, item))
        for m, item in yeni:   # outside the lock: the urge engine / notifier are called out
            if self._feed(_importance(m), f"görev sonucu (yeniden başlatma): {str(m.goal or '')[:60]}"):
                item["yol"] = "haber"
            elif self._notifier is not None:   # no haber channel: the same notifier path as a live routine result
                try:
                    self._notifier({"mission": m.id, "task_id": getattr(m, "task_id", ""), "kind": item["kind"],
                                    "text": item["text"], "urgent": False, "final": True})
                    item["yol"] = "bildirim"
                except Exception:  # noqa: BLE001 - it stays untold in the desk; the record keeps anlatildi False
                    _swallowed()
        return [m.id for m, _ in yeni]

    # ------------------------------------------------------------------ dialog side
    def untold(self) -> list[dict]:
        """Untold results (data, not her words), urgent first, oldest first; her life loop's snapshot reads them."""
        with self._lock:
            items = list(self._untold.values())
        return sorted(items, key=lambda x: (not x["urgent"], x["t"]))

    def mark_told(self, mid: str) -> bool:
        """Lucy told it (VoiceGate outcome / absence.note_spoken): drop from untold and persist `anlatildi`."""
        with self._lock:
            item = self._untold.pop(str(mid), None)
            m = self._missions.pop(str(mid), None)
        if item is None:
            return False
        if m is not None and item.get("final"):
            self._persist_told(m)
        return True

    def _persist_told(self, m) -> None:
        m.anlatildi = True
        if self._save is not None:
            try:
                self._save(m)
            except (OSError, ValueError, TypeError):
                _swallowed()

    # ------------------------------------------------------------------ internals
    def _call_phone(self, m, kind: str, text: str) -> None:
        if self._phone is None:
            return
        try:
            self._phone(m, kind, str(text)[:400])
        except Exception:  # noqa: BLE001 - the record stays; a phone failure never changes the route
            _swallowed()

    @staticmethod
    def _item(m, kind: str, text: str, yol: str, final: bool = True, t: float | None = None) -> dict:
        return {"mid": m.id, "is_id": str(getattr(m, "task_id", "") or ""), "is_adi": str(m.goal or "")[:120],
                "kind": kind, "text": str(text)[:400], "urgent": kind in URGENT_KINDS, "final": final, "yol": yol,
                "t": time.time() if t is None else t}

    def _route(self, m, kind: str, text: str, final: bool = True) -> str:
        urgent = kind in URGENT_KINDS
        away = self._away()
        if away and kind == "need_input":
            # the waiting approvals are already in the absence log as `onay_bekliyor` (tool_guard); no second record
            with self._lock:
                self._untold[m.id] = self._item(m, kind, text, "baglam", final)
                self._missions[m.id] = m
            self._call_phone(m, kind, text)
            return "baglam"
        if away:
            try:
                tur = "olay" if kind == "blocked" else "is_sonucu"
                rid = self._absence(tur, f"{str(m.goal or '')[:120]}: {text}", [text[:200]], m.id,
                                    kind == "done" if final else None)
            except (ImportError, OSError, ValueError, TypeError, KeyError):
                _swallowed()
                rid = ""
            self._call_phone(m, kind, text)
            if rid:
                with self._lock:   # the return report tells it now; not in the live untold view
                    self._untold.pop(m.id, None)
                    self._missions.pop(m.id, None)
                if final:   # handed over: the absence record is now the one that gets told (no second telling)
                    self._persist_told(m)
                return "yokluk"
        item = self._item(m, kind, text, "acil" if urgent else "haber", final)
        with self._lock:
            self._untold[m.id] = item
            self._missions[m.id] = m
        if not urgent and self._feed(_importance(m), f"görev sonucu: {str(m.goal or '')[:60]}"):
            return "haber"
        if self._notifier is not None:
            try:
                self._notifier({"mission": m.id, "task_id": getattr(m, "task_id", ""), "kind": kind,
                                "text": str(text)[:400], "urgent": urgent, "final": final})
            except Exception:  # noqa: BLE001 — the result stays untold in context if the notifier fails
                _swallowed()
            item["yol"] = "acil" if urgent else "bildirim"
            return item["yol"]
        return "baglam"
