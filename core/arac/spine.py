"""Unified real-time computer & game control tool (`live_control`).

Connects Lucy's main brain directly to `core/spine`:
- `inspect`: one-shot per-window WGC capture + RX 6650 XT DirectML GPU Set-of-Mark grounding (icons + OCR + objects)
  and attaches the annotated picture directly into `core.turn.eyes` when active.
- `run`: launches the 3-loop asynchronous `LiveSpine` (30-60 Hz local tracker/servo + DirectML GPU grounding +
  event-driven strategic brain) on any Windows window (desktop app, browser, or 2D/3D game) with instant Esc/focus-loss
  safety and guaranteed key release.
- `status` / `stop`: inspect or immediately stop an active live spine.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from core.arac.kayit import Arac

_LOCK = threading.Lock()
_ACTIVE: dict[str, Any] = {"spine": None, "last": None}


def is_live_spine_active() -> bool:
    """True while a `LiveSpine` session is running (suppresses parallel background cloud calls)."""
    with _LOCK:
        return _ACTIVE.get("spine") is not None


def _resolve_hwnd(window: str) -> tuple[int, str, str]:
    spec = str(window or "").strip()
    from tools import hands

    if not spec:
        w = hands.foreground_win()
        my_pid = os.getpid()
        if w is not None and w.pid == my_pid:
            for h in hands.BACKEND.top_windows():
                cand = hands.win_of(h)
                if cand is not None and cand.pid != my_pid:
                    return int(cand.hwnd), cand.label(), ""
            return 0, "", "Odakta yalnızca Lucy penceresi var; hedef pencereyi `window` ile belirt."
        if w is None:
            return 0, "", "Odakta geçerli pencere bulunamadı."
        return int(w.hwnd), w.label(), ""
    res = hands.resolve_window(spec)
    if getattr(res, "ambiguous", False):
        return 0, "", hands.ambiguity_text(res)
    if res.win is None:
        return 0, "", f"Pencere bulunamadı: {spec[:60]}"
    return int(res.win.hwnd), res.win.label(), ""


def _run_inspect(window: str, include_ocr: bool) -> str:
    from core.spine import LocalGrounder, encode_b64, format_anchor_table, grab_window_once, render_som_jpeg
    from core.turn import eyes

    hwnd, label, err = _resolve_hwnd(window)
    if err:
        return f"YAPILMADI — {err}"
    pkt = grab_window_once(hwnd, timeout=1.0)
    if pkt is None:
        return f"YAPILMADI — pencere görüntüsü alınamadı ({label})."
    grounder = LocalGrounder(enabled=True)
    try:
        modes = ("icon", "object", "ocr") if include_ocr else ("icon", "object")
        anchors = grounder.detect(pkt.bgr, modes=modes, frame_ts=pkt.ts, world_epoch=1)
        jpg, jw, jh = render_som_jpeg(pkt.bgr, anchors)
        attached = False
        if eyes.armed() and eyes.brain_vision_model():
            attached = eyes.give(encode_b64(jpg), "image/jpeg")
        table = format_anchor_table(anchors, limit=30)
        return (
            f"Canlı GPU taraması ({label}, {pkt.backend}, {jw}x{jh}, GPU {grounder.last_ms:.1f} ms, "
            f"{len(anchors)} çapa, görüntü={'eklendi' if attached else 'metin'}):\n{table}"
        )
    finally:
        grounder.close()


class _SpinePersonalityBridge:
    """Zero-extra-API-call bridge turning inline `SpineEvent(kind='say')` into live Lucy speech.

    Never fires parallel cloud LLM calls while `spine` runs, never steals window focus,
    never blocks Loop 0, and stays deterministic in offline tests.
    """

    def __init__(self, window_label: str, *, emit_fn=None) -> None:
        self.window_label = str(window_label or "")
        self._emit_fn = emit_fn
        self._lock = threading.Lock()
        self.events: list[Any] = []
        self._spine: Any = None

    def bind_spine(self, spine: Any) -> None:
        self._spine = spine

    def handle(self, ev: Any) -> None:
        self.events.append(ev)
        try:
            from core import agent_events
            agent_events.emit(
                "spine_event",
                kind=str(getattr(ev, "kind", "")),
                detail=str(getattr(ev, "detail", "")),
                window=self.window_label,
                metrics=dict(getattr(ev, "metrics", None) or {}),
            )
        except (ImportError, OSError, RuntimeError, ValueError, TypeError):
            pass

        if self._emit_fn is not None:
            try:
                self._emit_fn(ev)
            except (OSError, RuntimeError, ValueError, TypeError):
                pass
            return

        # Only inline `"say"` text produced inside spine's own JSON triggers speech/chat (0 extra API calls)
        if str(getattr(ev, "kind", "")) != "say":
            return
        if os.getenv("PYTEST_CURRENT_TEST"):
            return
        line = str(getattr(ev, "detail", "") or "").strip()
        if not line:
            return
        threading.Thread(target=self._deliver_inline_say, args=(line,), daemon=True).start()

    def _deliver_inline_say(self, line: str) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            from core import mind

            try:
                import jarvis_bridge
                jarvis_bridge.send_chat("assistant", line, tur="oyun")
            except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
                pass
            try:
                import server as _srv
                spk = getattr(_srv, "debug_speaker", None)
                if spk is not None and hasattr(spk, "speak"):
                    spk.speak(line, block=False, interrupt=False)
            except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
                pass
            try:
                mind.remember(line, "spine")
            except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
                pass
        finally:
            self._lock.release()


def _run_live(args: dict, b) -> str:
    entered = time.monotonic()
    from core.jarvis_log import get_logger
    from core.spine import (
        LiveSpine,
        SpineConfig,
        load_play_context,
        normalize_window_key,
        save_play_context,
        sync_mission_progress,
    )
    from core.turn import addenda, lane, voice_draft
    from core.turn.voice_draft import may_dispatch

    cancel = getattr(b, "cancel_event", None)
    if (cancel and cancel.is_set()) or not may_dispatch():
        return "YAPILMADI — talimat değişti veya durduruldu."

    goal = str(args.get("goal") or "").strip()
    if not goal:
        return "YAPILMADI — `goal` (hedef) boş olamaz."
    imported = time.monotonic()
    hwnd, label, err = _resolve_hwnd(str(args.get("window") or ""))
    if err:
        return f"YAPILMADI — {err}"

    if bool(args.get("bring_front", True)):
        from tools import hands
        _win, ok, detail = hands.focus_window(hwnd)
        if not ok:
            return f"YAPILMADI — pencere öne getirilemedi ({label}): {detail}"
        time.sleep(0.08)

    seconds = max(3.0, min(120.0, float(args.get("seconds") or 20.0)))
    max_usd = max(0.01, min(1.5, float(args.get("max_usd") or 0.25)))
    model = str(args.get("model") or "").strip()
    mission_id = str(args.get("mission_id") or "").strip()
    win_key = normalize_window_key(label)
    saved_ctx = None if bool(args.get("reset_memory", False)) else load_play_context(win_key)
    init_mem = saved_ctx.get("working_memory") if isinstance(saved_ctx, dict) else None
    init_spatial = saved_ctx.get("spatial") if isinstance(saved_ctx, dict) else None
    init_compass: tuple[float, float] | None = None
    if isinstance(saved_ctx, dict):
        raw_c = saved_ctx.get("compass")
        updated = float(saved_ctx.get("updated_at") or 0.0)
        if isinstance(raw_c, (list, tuple)) and len(raw_c) == 2 and (time.time() - updated) < 600.0:
            try:
                init_compass = (float(raw_c[0]), float(raw_c[1]))
            except (TypeError, ValueError):
                init_compass = None
    bridge = _SpinePersonalityBridge(label)

    cfg = SpineConfig(
        max_duration_s=seconds,
        max_usd=max_usd,
        model=model,
        include_popups=bool(args.get("include_popups", False)),
    )
    focused = time.monotonic()
    try:
        spine = LiveSpine(
            hwnd,
            goal,
            cfg=cfg,
            initial_memory=init_mem,
            initial_spatial=init_spatial,
            initial_compass=init_compass,
            on_event=bridge.handle,
        )
    except TypeError:
        # Backward compatibility for minimal test doubles patching LiveSpine(hwnd, goal, cfg=...)
        spine = LiveSpine(hwnd, goal, cfg=cfg)
    bridge.bind_spine(spine)
    get_logger("spine").info(f"init imports_ms={(imported-entered)*1000:.1f} focus_ms={(focused-imported)*1000:.1f} "
                             f"construct_ms={(time.monotonic()-focused)*1000:.1f} restored_mem={bool(saved_ctx)}")
    with _LOCK:
        prev = _ACTIVE.get("spine")
        if prev is not None:
            prev.stop("replaced")
    if prev is not None:
        prev._done_ev.wait(timeout=3.0)
    with _LOCK:
        _ACTIVE["spine"] = spine

    # Capture caller-thread ContextVar/turn identity before spawning the watcher thread.
    turn_task = lane.turn_task(threading.current_thread())
    prop = voice_draft.current_proposal()
    applied_revisions: list[str] = []
    seen_rev = prop[1] if prop is not None else 0

    stop_watch = threading.Event()

    def _watch_cancel() -> None:
        nonlocal seen_rev
        while not stop_watch.is_set():
            if cancel and cancel.is_set():
                spine.stop("cancelled")
                break
            if prop is not None:
                hold, _orig_rev, p_cancel, p_pause = prop
                if p_cancel and p_cancel.is_set():
                    spine.stop("cancelled")
                    break
                if hold.revision != seen_rev:
                    if not hold.wait(cancel or p_cancel, p_pause):
                        spine.stop("cancelled")
                        break
                    seen_rev = hold.revision
                    new_revs = addenda.take_revisions(turn_task)
                    if new_revs:
                        applied_revisions.extend(new_revs)
                        spine.update_goal(addenda.review_goal(goal, applied_revisions))
                    else:
                        spine.stop("cancelled")
                        break
            else:
                new_revs = addenda.take_revisions(turn_task)
                if new_revs:
                    applied_revisions.extend(new_revs)
                    spine.update_goal(addenda.review_goal(goal, applied_revisions))
                elif not may_dispatch():
                    spine.stop("cancelled")
                    break
            stop_watch.wait(0.05)

    watcher = threading.Thread(target=_watch_cancel, daemon=True)
    watcher.start()
    try:
        rep = spine.run_until_done()
    finally:
        stop_watch.set()
        watcher.join(timeout=0.5)
        try:
            snap_fn = getattr(spine, "export_memory_snapshot", None)
            if callable(snap_fn):
                snap = snap_fn()
                save_play_context(win_key, window_label=label, goal=goal, snapshot=snap, mission_id=mission_id)
                if mission_id or snap.get("done") or int(snap.get("effective_interactions") or 0) > 0:
                    sync_mission_progress(mission_id, label, goal, snap)
        except (OSError, ValueError, TypeError, RuntimeError):
            pass
        with _LOCK:
            if _ACTIVE.get("spine") is spine:
                _ACTIVE["spine"] = None
            _ACTIVE["last"] = rep

    reasons = getattr(rep, "loop2_reject_reasons", None) or {}
    ret_txt = (", ret=" + ",".join(f"{k}:{v}" for k, v in sorted(reasons.items()))) if reasons else ""
    stop_hint = ""
    if rep.stop_reason in ("esc_pressed", "user_stop", "cancelled", "focus_lost"):
        stop_hint = (
            " (Kullanıcı/odak durdurdu; yeni live_control başlatma, mevcut durumu kullanıcıya kısaca bildir.)"
        )
    return (
        f"Canlı kontrol ({label}) bitti: durum={rep.stop_reason}, tamamlandı={rep.done}. "
        f"Özet: {rep.summary or '(yok)'}. "
        f"{rep.elapsed_s:.2f} sn, Loop0={rep.loop0_frames} kare ({rep.loop0_fps:.1f} FPS, {rep.capture_backend}), "
        f"Loop1={rep.loop1_runs} GPU tarama (medyan {rep.loop1_median_ms:.1f} ms), "
        f"Loop2={rep.loop2_calls} karar (medyan {rep.loop2_median_ms:.0f} ms, bayat atılan {rep.loop2_stale_dropped}), "
        f"girdi={rep.events_sent}, maliyet≈${rep.cost_usd:.5f} ({rep.model}){ret_txt}.{stop_hint}"
    )


def _yurut(args: dict, b) -> str:
    a = args or {}
    action = str(a.get("action") or "inspect").strip().lower()
    if action == "inspect":
        return _run_inspect(str(a.get("window") or ""), bool(a.get("ocr", True)))
    if action == "stop":
        with _LOCK:
            sp = _ACTIVE.get("spine")
        if sp is None:
            return "Çalışan canlı kontrol oturumu yok."
        sp.stop("user_stop")
        return "Canlı kontrol oturumu durduruldu ve basılı tuşlar bırakıldı."
    if action == "status":
        with _LOCK:
            sp = _ACTIVE.get("spine")
            last = _ACTIVE.get("last")
        if sp is not None:
            rep = sp.report()
            return f"Canlı kontrol sürüyor: {rep.goal} ({rep.elapsed_s:.1f} sn, {rep.loop0_fps:.1f} FPS, ${rep.cost_usd:.4f})."
        if last is not None:
            return f"Son canlı kontrol: {last.stop_reason}, tamamlandı={last.done}, {last.elapsed_s:.1f} sn, ${last.cost_usd:.4f}."
        return "Canlı kontrol oturumu yok."
    if action == "run":
        return _run_live(a, b)
    return "YAPILMADI — action yalnızca inspect, run, status veya stop olabilir."


ARACLAR = (
    Arac(
        ad="live_control",
        tarif=(
            "Bütünleşik canlı görsel-motor omurgası (herhangi bir Windows penceresi, tarayıcı veya 2B/3B oyun): "
            "inspect ile pencereyi WGC + yerel GPU (DirectML) üzerinden numaralı [1],[2]... çapalarla anında tarar; "
            "run ile 30-60 Hz yerel görsel takip/refleks + GPU grounding + asenkron karar döngüsüyle hedefi gerçek "
            "zamanlı yürütür (Esc veya odak kaybında anında durup tüm tuşları bırakır)."
        ),
        sema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["inspect", "run", "status", "stop"]},
                "window": {"type": "string", "description": "Hedef pencere başlık parçası veya 0x tutamacı (boşsa öndeki)."},
                "goal": {"type": "string", "description": "run için gerçekleştirilecek hedef (kendi sözlerinle)."},
                "seconds": {"type": "number", "description": "run üst süresi (3-120 sn, varsayılan 20)."},
                "max_usd": {"type": "number", "description": "run harcama sınırı (USD, varsayılan 0.25)."},
                "ocr": {"type": "boolean", "description": "inspect için yerel OCR metin tespiti (varsayılan true)."},
                "include_popups": {"type": "boolean", "description": "Açılır menü/dropdown yakalamak için monitör kırpması."},
                "bring_front": {"type": "boolean", "description": "Başlamadan hedef pencereyi öne getir (varsayılan true)."},
            },
            "required": ["action"],
        },
        yurut=_yurut,
        etki="gorev",
        aileler=("oyun", "uygulama", "ekran"),
        kanallar=frozenset({"beyin"}),
        grup="yerlesik",
        sira=1480,
    ),
)
