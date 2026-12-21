"""Unified real-time computer & game control tool (`live_control`).

Connects Lucy's main brain directly to `core/spine` (v3):
- `inspect`: one-shot per-window WGC capture + optional local GPU Set-of-Mark grounding (desktop inspection only).
- `run`: launches the synchronous v3 `LiveSpine` (`Observe -> Reason -> Act -> Verify`, 0 MB 3D VRAM)
  on any Windows window (desktop app, browser, or 2D/3D game) with Esc/focus-loss monitoring.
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
            return 0, "", "Hedef belirsiz. Hangi pencereyi kullanayım?"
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
    from core.spine.grounding import windows_ocr_items
    from core.turn import eyes

    hwnd, label, err = _resolve_hwnd(window)
    if err:
        return f"YAPILMADI — {err}"
    pkt = grab_window_once(hwnd, timeout=1.0)
    if pkt is None:
        return f"YAPILMADI — pencere görüntüsü alınamadı ({label})."
    grounder = LocalGrounder(enabled=True)
    try:
        items = windows_ocr_items(pkt.bgr) if include_ocr else []
        if items:
            modes, ocr_route = ("icon", "object"), "Windows OCR"
        elif include_ocr:
            modes, ocr_route = ("icon", "object", "ocr"), "RapidOCR istendi"
        else:
            modes, ocr_route = ("icon", "object"), "kapalı"
        anchors = grounder.detect(pkt.bgr, modes=modes, frame_ts=pkt.ts, world_epoch=1, extra_raw=items)
        jpg, jw, jh = render_som_jpeg(pkt.bgr, anchors)
        attached = False
        if eyes.armed() and eyes.brain_vision_model():
            attached = eyes.give(encode_b64(jpg), "image/jpeg")
        table = format_anchor_table(anchors, limit=30)
        return (
            f"Canlı yerel tarama ({label}, {pkt.backend}, {jw}x{jh}, "
            f"yerel işçi {grounder.last_ms:.1f} ms, {len(anchors)} çapa, OCR={ocr_route}, "
            f"görüntü={'eklendi' if attached else 'metin'}):\n{table}"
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
        field_reader,
        load_play_context,
        normalize_window_key,
        save_play_context,
        sync_mission_progress,
    )
    from core.turn import addenda, lane, voice_draft
    from core.turn.voice_draft import may_dispatch

    from core.task_engine.mission import live_owner
    owner = live_owner.get()
    if owner and not owner.current():
        return "YAPILMADI — görev değişti veya durduruldu."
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
        if not may_dispatch() or (cancel and cancel.is_set()) or (owner and not owner.current()):
            return "YAPILMADI — talimat değişti."
        from tools import hands
        _win, ok, detail = hands.focus_window(hwnd)
        if not ok:
            return f"YAPILMADI — pencere öne getirilemedi ({label}): {detail}"
        time.sleep(0.08)

    seconds = max(3.0, min(120.0, float(args.get("seconds") or 45.0)))
    max_usd = max(0.01, min(1.5, float(args.get("max_usd") or 0.25)))
    model = str(args.get("model") or "").strip()
    turn_task = owner.task_id if owner else lane.current_task() or lane.turn_task(threading.current_thread())
    prop = voice_draft.current_proposal()
    win_key = normalize_window_key(label)
    field = str(args.get("field") or "").strip()
    expected = args.get("value")
    state_key = args.get("state_key", "value")
    if field or "value" in args or "state_key" in args:
        if not field or not ((state_key == "value" and isinstance(expected, str)) or
                             (state_key in ("toggle", "selected") and type(expected) is bool)):
            return "YAPILMADI — hedef adı ve beklenen durum eksik veya uyumsuz."
        reader = field_reader(hwnd, field, expected, state_key)
    else:
        reader = None
    # A caller cannot select a Mission by inventing an ID in tool arguments.
    mission_id = owner.mid if owner else ""
    mission_revision = owner.revision if owner else None

    spine = None

    def _unapplied(changes) -> bool:
        raw = getattr(spine, "_applied", ())
        applied = tuple(raw) if isinstance(raw, (tuple, list)) else ()
        return bool(changes) and tuple(changes) != applied

    def control():
        changes = tuple(addenda.pending_steering(turn_task) or ())
        if owner and not owner.current():
            return "revised", 0, changes
        if changes and reader and _unapplied(changes):
            # The original typed assertion is no longer authoritative.
            return "revised", 0, changes
        if cancel and cancel.is_set():
            return "cancelled", 0, changes
        if prop is None:
            return "", 0, changes
        hold, start, p_cancel, pause = prop
        if p_cancel and p_cancel.is_set():
            return "cancelled", 0, changes
        if hold.listening() or (pause and pause.is_set()):
            return "pause", hold.epoch, changes
        if hold.revision - start != len(changes):
            return "revised", hold.epoch, changes
        return "", hold.epoch, changes

    bridge = _SpinePersonalityBridge(label)

    cfg = SpineConfig(
        max_duration_s=seconds,
        max_usd=max_usd,
        strategic=args.get("strategic") is True,
        user_request=owner.ctx.mission.goal if owner else str(getattr(b, "question", "") or ""),
        constraints=str(args.get("constraints") or ""),
        expected=str(args.get("expected") or ""),
        model=model,
        include_popups=bool(args.get("include_popups", False)),
    )
    focused = time.monotonic()
    if not may_dispatch() or control()[0]:
        return "YAPILMADI — talimat değişti."
    revision = prop[1] if prop else 0
    hint = None
    if reader and turn_task:
        # Never use a previous readback as current evidence or replay an action.
        win_key = f"{win_key}:{hwnd}:{mission_id}:{state_key}:{field}"
        prior = load_play_context(win_key, task_id=turn_task, revision=revision)
        if prior and prior.get("mission_id") == mission_id:
            hint = {"state_note": "Aynı görevde bu öğe daha önce geri okundu. Güncel değeri esas al, işlemi tekrarlama."}
    spine = LiveSpine(hwnd, goal, cfg=cfg, verify=reader, on_event=bridge.handle, initial_memory=hint)
    spine.control = control
    bridge.bind_spine(spine)
    get_logger("spine").info(f"init imports_ms={(imported-entered)*1000:.1f} focus_ms={(focused-imported)*1000:.1f} "
                             f"construct_ms={(time.monotonic()-focused)*1000:.1f} scoped={bool(turn_task)}")
    with _LOCK:
        prev = _ACTIVE.get("spine")
        if prev is not None:
            prev.stop("replaced")
    if prev is not None:
        prev._done_ev.wait(timeout=3.0)
    with _LOCK:
        _ACTIVE["spine"] = spine

    rep = None
    try:
        rep = spine.run_until_done()
        _status, _epoch, changes = control()
        if (_status or _unapplied(changes) or not may_dispatch()):
            return "DOĞRULANAMADI — kontrol kesildi veya talimat değişti. Önceki etkiyi tekrarlama."
        if (reader and rep.done and rep.stop_reason in ("verified", "already_satisfied") and reader()):
            _status, _epoch, changes = control()
            if not _status and not _unapplied(changes) and may_dispatch():
                snap = {"task_id": turn_task, "revision": revision,
                        "mission_revision": mission_revision, "proof": "field_readback" if state_key == "value" else state_key + "_readback",
                        "done": True, "stop_reason": rep.stop_reason}
                if turn_task:
                    if mission_id and not sync_mission_progress(mission_id, label, goal, snap):
                        return "DOĞRULANAMADI — görev sürümü eşleşmedi. Önce sonucu kontrol et."
                    save_play_context(win_key, window_label=label, goal=goal, snapshot=snap, mission_id=mission_id)
                from core.turn.effect_verify import mark_verified
                mark_verified("live_control")
                return "Doğrulandı. " + rep.summary
    finally:
        with _LOCK:
            if _ACTIVE.get("spine") is spine:
                _ACTIVE["spine"] = None
                _ACTIVE["last"] = rep

    stop_hint = ""
    if rep.stop_reason in ("esc_pressed", "user_stop", "cancelled", "focus_lost", "user_takeover"):
        stop_hint = (
            " (Kullanıcı/odak durdurdu; yeni live_control başlatma, mevcut durumu kullanıcıya kısaca bildir.)"
        )
    return (
        f"DOĞRULANAMADI — durum={rep.stop_reason}. Beklenen sonucu bağımsız olarak okuyamadım. "
        "Önce etkisini kontrol et, aynı işlemi tekrarlama. "
        f"{rep.elapsed_s:.2f} sn, {rep.steps} adım ({rep.capture_backend}), "
        f"beyin={rep.brain_calls} çağrı (medyan {rep.median_brain_ms:.0f} ms, hata={rep.parse_errors}), "
        f"girdi={rep.events_sent}, kalib={rep.calib_px_x:.0f}px(n={rep.calib_samples}), "
        f"maliyet≈${rep.cost_usd:.5f} ({rep.model}).{stop_hint}"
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
            return f"Canlı kontrol sürüyor: {rep.goal} ({rep.elapsed_s:.1f} sn, {rep.steps} adım, ${rep.cost_usd:.4f})."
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
            "inspect ile masaüstü penceresini WGC + yerel GPU (DirectML) üzerinden numaralı [1],[2]... çapalarla tarar; "
            "run ile senkron görsel kapalı-döngü (0 MB 3B VRAM, otomatik kamera kalibrasyonu, 5 evrensel eylem) "
            "üzerinden hedefi gerçek zamanlı yürütür (Esc veya odak kaybında durup tüm tuşları bırakır)."
        ),
        sema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["inspect", "run", "status", "stop"]},
                "window": {"type": "string", "description": "Hedef pencere başlık parçası veya 0x tutamacı (boşsa öndeki)."},
                "goal": {"type": "string", "description": "run için gerçekleştirilecek hedef (kendi sözlerinle)."},
                "constraints": {"type": "string", "description": "Korunacaklar ve yasaklar, kullanıcının sözüne sadık kal."},
                "expected": {"type": "string", "description": "Bitişte görülmesi gereken somut fark."},
                "field": {"type": "string", "description": "Tek öğenin durumu hedefin tamamıysa benzersiz tam UIA adı."},
                "state_key": {"type": "string", "enum": ["value", "toggle", "selected"],
                              "description": "Metin, işaret veya seçim. Yalnız tek öğe hedefi için."},
                "value": {"type": ["string", "boolean"], "description": "Metnin tam son değeri veya işaret/seçim için true/false."},
                "strategic": {"type": "boolean", "description": "Kaynak çatışması, geri dönüş maliyeti, rakip veya uzun bağımlılık varsa ilk karardan önce true."},
                "seconds": {"type": "number", "description": "run üst süresi (3-120 sn, varsayılan 45)."},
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
