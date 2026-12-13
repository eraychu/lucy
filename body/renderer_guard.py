"""Renderer guard: her body's drawing process (QtWebEngine render process) dies, hangs or loses its WebGL context ->
she notices, brings the page back by herself and knows what happened (VISION_GAP #16).

Why: the Python mind keeps running when the renderer dies (GPU driver reset, out of memory, the PC resuming from sleep);
her body vanishes or freezes while every action is still "sent" - a command is not proof of success.

Pieces (the decision logic is a pure `Guard` with an injected clock and an `act` object, so tests need no WebEngine):
  * detection: `renderProcessTerminated`; a hung-but-alive page (a JS round trip that stops being answered while the
    window is shown); a WebGL context loss (page side `frontend/js/glGuard.js` leaves a breadcrumb that survives the
    page's own reload, the same probe reads it);
  * recovery: reload with a growing gap, bounded tries, then stop and say so; the page's own start-up (WebSocket
    state push, `BridgeMixin._on_load_finished`) restores state, and once the page reports ready the shell-owned
    state is pushed once more (`Driver.repush`, same functions, no copy of state);
  * honesty: pending body actions are failed in the action ledger ("beden yeniden başladı"); one fact for her
    (`fact_line`, read by `core/self_knowledge.facts`) and one bus event (`beden.yenilendi`). What she says is hers.
Nothing here decides anything about her behaviour; the hit-mask needs no change (no mask = window opaque).
"""
from __future__ import annotations

import json
import os
import time

from core.jarvis_log import swallowed as _swallowed

# --- engineering bounds (liveness and retry plumbing, not behaviour) ---
PROBE_EVERY_S = 4.0          # liveness probe cadence while the window is shown
HUNG_AFTER_S = 30.0          # no probe answer this long (window shown, page was up before) = hung
RESUME_GAP_S = 20.0          # a tick gap this long = this process / the PC was suspended: the page gets a fresh grace
LOAD_PAUSE_MAX_S = 120.0     # a page that is still loading is not judged for this long
KILL_WAIT_S = 10.0           # after we killed a hung renderer, the terminated signal should follow within this
BACKOFF_S = (1.0, 4.0, 12.0)  # gap before reload try 1, 2, 3
MAX_TRIES = len(BACKOFF_S)
READY_POLL_S = 1.0
READY_WAIT_S = 60.0          # after a reload the body (VRM) must be ready within this, else the try failed
STABLE_S = 120.0             # a recovered page that stays up this long clears the try counter (no reload storm)
FACT_FRESH_S = 3 * 3600.0    # a recovered crash stays a fact this long; "did not come back" stays until it does

PENDING_REASON = "beden yeniden başladı"

PROBE_JS = ("(()=>{try{const g=sessionStorage.getItem('lucy.gl_lost');if(g)sessionStorage.removeItem('lucy.gl_lost');"
            "return JSON.stringify({ready:!!(window.__lucy&&window.__lucy.ready),rs:document.readyState,gl:g||''})}"
            "catch(e){return JSON.stringify({ready:false,rs:'?',gl:''})}})()")

_STATUS_TR = {
    "abnormal": "beklenmedik biçimde kapandı",
    "crashed": "çöktü",
    "killed": "dışarıdan sonlandırıldı (bellek yetmemesi ya da ekran sürücüsü sıfırlanması olabilir)",
}


def describe(status: str, code: int = 0) -> str:
    """Her reason text for a render-process end."""
    base = _STATUS_TR.get(status, "kapandı")
    return f"{base}, çıkış kodu 0x{int(code) & 0xFFFFFFFF:08X}" if code else base


def _clock_text(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


class Guard:
    """Pure state machine. `act` provides: reload(), probe(), kill() -> bool, active() -> bool, repush(),
    fail_pending(reason) -> int, record(event: dict). All times are `clock()` seconds."""

    def __init__(self, act, clock=time.monotonic, wall=time.time):
        self.act, self.clock, self.wall = act, clock, wall
        self.state = "ok"            # ok | waiting (backoff) | loading (reloaded, waiting ready) | gave_up
        self.tries = 0
        self.incident: dict | None = None     # the open one: {t, reason, pending}
        self.last: dict | None = None         # the last closed one (a recorded event)
        now = clock()
        self.last_reply = now
        self.last_tick = now
        self.last_probe = -1e9
        self.ever_ready = False
        self.loading_since: float | None = None
        self.next_at = 0.0
        self.load_deadline = 0.0
        self.stable_since: float | None = None
        self.kill_at: float | None = None
        self.kill_reason = ""
        self.shutting_down = False
        self.crashes = 0
        self.reloads = 0

    # ---- inputs
    def on_terminated(self, status: str, code: int = 0, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        if self.shutting_down or status == "normal" or self.state == "gave_up":
            return   # a deliberate close / our own end / nothing left to try
        reason = self.kill_reason if self.kill_at is not None else describe(status, code)
        self.kill_at, self.kill_reason = None, ""
        self.crashes += 1
        if self.incident is None:
            pending = self.act.fail_pending(PENDING_REASON)
            self.incident = {"t": self.wall(), "reason": reason, "pending": pending}
            self.act.record({"durum": "coktu", "neden": reason, "saat": _clock_text(self.incident["t"]),
                             "deneme": self.tries, "bekleyen": pending})
        else:   # the reloaded page died again: same incident, the next (longer) gap
            self.incident["reason"] = reason
            self.incident["pending"] += self.act.fail_pending(PENDING_REASON)
        self.stable_since = None
        self._schedule(now)

    def on_load_started(self, now: float | None = None) -> None:
        self.loading_since = self.clock() if now is None else now

    def on_load_finished(self, ok: bool, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        self.loading_since = None
        if ok:
            self.last_reply = now   # a page that finished loading is alive

    def on_probe_reply(self, res, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        self.last_reply = now   # any answer at all = the page's JS thread is alive
        data = res if isinstance(res, dict) else _parse(res)
        gl = str(data.get("gl") or "")
        if gl and self.state == "ok":   # the page lost its drawing context and reloaded itself: back already, but her last actions are lost
            pending = self.act.fail_pending(PENDING_REASON)
            self.crashes += 1
            self._close("geri_geldi", "WebGL çizim bağlamı kayboldu, sayfa kendini yeniledi", self.wall(), pending)
        if data.get("ready"):
            self.ever_ready = True
            if self.state == "loading":
                self._recovered(now)
            elif self.state == "ok" and self.stable_since is None:
                self.stable_since = now

    def shutdown(self) -> None:
        self.shutting_down = True

    # ---- the clock
    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        gap, self.last_tick = now - self.last_tick, now
        if self.shutting_down:
            return
        if gap > RESUME_GAP_S:   # we were suspended (sleep): the page's silence is not evidence yet
            self.last_reply = now
            self.load_deadline += gap
            if self.kill_at is not None:
                self.kill_at = now
        active = bool(self.act.active())
        if self.state == "waiting":
            if active and now >= self.next_at:
                self.tries += 1
                self.reloads += 1
                self.state, self.load_deadline, self.last_probe = "loading", now + READY_WAIT_S, -1e9
                self.act.reload()
        elif self.state == "loading":
            if not active:
                self.load_deadline = now + READY_WAIT_S   # a hidden window cannot show readiness; wait
            elif now >= self.load_deadline:
                self._schedule(now)   # this try did not bring the body back
            elif now - self.last_probe >= READY_POLL_S:
                self.last_probe = now
                self.act.probe()
        elif self.state == "ok":
            self._tick_ok(now, active)

    def _tick_ok(self, now: float, active: bool) -> None:
        if self.kill_at is not None:   # we killed a hung renderer: wait for its terminated signal, else synthesize it
            if now - self.kill_at >= KILL_WAIT_S:
                self.on_terminated("killed", 0, now)
            return
        if not active:
            self.last_reply = now   # a hidden window is not judged
            return
        if self.loading_since is not None and now - self.loading_since < LOAD_PAUSE_MAX_S:
            self.last_reply = now   # a (re)loading page answers late; that is not a hang
            return
        if now - self.last_probe >= PROBE_EVERY_S:
            self.last_probe = now
            self.act.probe()
        if self.tries and self.stable_since is not None and now - self.stable_since >= STABLE_S:
            self.tries = 0
        if self.ever_ready and now - self.last_reply > HUNG_AFTER_S:
            self.kill_reason = "yanıt vermez oldu (donmuştu), kapatılıp yeniden açıldı"
            self.kill_at = now
            if not self.act.kill():   # no process to kill (no pid yet): recover as if it had ended
                self.on_terminated("killed", 0, now)

    # ---- transitions
    def _schedule(self, now: float) -> None:
        if self.tries >= MAX_TRIES:
            self.state = "gave_up"
            inc = self.incident or {"t": self.wall(), "reason": "bilinmiyor", "pending": 0}
            self._close("gelmedi", inc["reason"], inc["t"], inc["pending"])
            return
        self.state, self.next_at = "waiting", now + BACKOFF_S[self.tries]

    def _recovered(self, now: float) -> None:
        self.state, self.stable_since, self.last_reply = "ok", now, now
        self.act.repush()   # once, now that the page says its body is drawn
        inc = self.incident or {"t": self.wall(), "reason": "bilinmiyor", "pending": 0}
        self._close("geri_geldi", inc["reason"], inc["t"], inc["pending"])

    def _close(self, durum: str, reason: str, t: float, pending: int) -> None:
        self.incident = None
        self.last = {"durum": durum, "neden": reason, "saat": _clock_text(t), "t": t, "deneme": self.tries,
                     "bekleyen": pending}
        self.act.record(dict(self.last))

    def snapshot(self) -> dict:
        return {"state": self.state, "tries": self.tries, "crashes": self.crashes, "reloads": self.reloads,
                "ever_ready": self.ever_ready, "incident": self.incident, "last": self.last,
                "silent_s": round(max(0.0, self.clock() - self.last_reply), 1)}


def _parse(res) -> dict:
    try:
        d = json.loads(res) if isinstance(res, str) else {}
        return d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        return {}


# --------------------------------------------------------------------------- Qt side

CURRENT: "Driver | None" = None


class Driver:
    """Owns the 1 s timer and the signals on the Qt thread; implements `act` for the Guard with the real window."""

    def __init__(self, pet):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        self.pet = pet
        self.pid = 0   # cache of the page's render pid, written on the Qt thread only (the dev kill reads it elsewhere)
        self.guard = Guard(self)
        page = pet.view.page()
        page.renderProcessTerminated.connect(self._on_terminated)
        try:
            page.renderProcessPidChanged.connect(self._on_pid)
        except (AttributeError, RuntimeError, TypeError):
            _swallowed()
        self._refresh_pid()   # usually still 0 here (the process starts with the first load): loads and ticks refresh it
        pet.view.loadStarted.connect(lambda: self.guard.on_load_started())
        pet.view.loadFinished.connect(self._on_load_finished)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.guard.shutdown)
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

    # -- signals
    def _on_terminated(self, status, code) -> None:
        name = {0: "normal", 1: "abnormal", 2: "crashed", 3: "killed"}.get(int(getattr(status, "value", status)), "abnormal")
        self.pid = 0
        self.guard.on_terminated(name, int(code))

    def _on_pid(self, pid) -> None:
        self.pid = int(pid or 0)

    def _refresh_pid(self) -> None:
        """Read the pid from the page itself (Qt thread). The value at construction time can be 0 and the change
        signal is not reliable across a reload, so every load and every tick re-reads it."""
        try:
            self.pid = int(self.pet.view.page().renderProcessPid() or 0)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            _swallowed()

    def _on_load_finished(self, ok) -> None:
        self._refresh_pid()
        self.guard.on_load_finished(bool(ok))

    def _tick(self) -> None:
        self._refresh_pid()
        try:
            self.guard.tick()
        except (RuntimeError, AttributeError, TypeError, ValueError, OSError):
            _swallowed()

    # -- act
    def active(self) -> bool:
        pet = self.pet
        return bool(pet.isVisible() and not getattr(pet, "_gorunmez", False))

    def probe(self) -> None:
        self.pet.view.page().runJavaScript(PROBE_JS, lambda res: self.guard.on_probe_reply(res))

    def reload(self) -> None:
        try:
            self.pet.view.reload()
        except (RuntimeError, AttributeError):
            _swallowed()
        else:
            return
        from PySide6.QtCore import QUrl
        from body.pet_config import PORT

        self.pet.view.load(QUrl(f"http://127.0.0.1:{PORT}/"))

    def kill(self) -> bool:
        """End this window's render process (a hung one; also the dev probe). Only a QtWebEngine child of ours."""
        if self._on_qt_thread():
            self._refresh_pid()   # the guard's own kill: take the freshest pid
        pid = self.pid
        if pid <= 0:
            return False
        try:
            import psutil

            p = psutil.Process(pid)
            if "QtWebEngineProcess" not in p.name() or p.ppid() != os.getpid():
                return False
            p.kill()
            return True
        except (ImportError, OSError, ValueError):
            return False
        except Exception:  # noqa: BLE001 - psutil.Error subclasses (NoSuchProcess, AccessDenied): nothing to kill
            return False

    def repush(self) -> None:
        """The page says its body is drawn: run the shell's own initial-state pass once more. The load-finished pass
        ran while the page's module scripts were still starting (its `window.__lucy && ...` calls may have found
        nothing), so it is the same function, called again now that the body is ready (no copy of state here)."""
        pet = self.pet
        try:
            pet._push_session()
            pet._cursor_sent = None
            pet._on_load_finished(True)
        except (RuntimeError, AttributeError, TypeError, ValueError, ImportError, OSError):
            _swallowed()

    @staticmethod
    def _on_qt_thread() -> bool:
        try:
            from PySide6.QtCore import QThread
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            return app is not None and QThread.currentThread() == app.thread()
        except (ImportError, RuntimeError):
            return False

    def fail_pending(self, reason: str) -> int:
        """Actions sent to the body that never got their `action_done`: she must not believe she did them."""
        try:
            from core.mind import action_ledger

            ids = list(action_ledger.snapshot().get("pending") or [])
            for aid in ids:
                action_ledger.fail(aid, reason)
            return len(ids)
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            _swallowed()
            return 0

    def record(self, ev: dict) -> None:
        _record(ev)


_LOG_TEXT = {"coktu": "beden çöktü", "geri_geldi": "beden geri geldi", "gelmedi": "beden geri gelmedi"}


def _record(ev: dict) -> None:
    """Log + bus event for one step of an incident (the fact line reads the guard's own state)."""
    try:
        from core.system_log import system_log

        system_log("warning" if ev.get("durum") != "geri_geldi" else "info", "renderer_guard",
                   f"{_LOG_TEXT.get(ev.get('durum'), '?')}: {ev.get('neden')} (deneme {ev.get('deneme')}, "
                   f"bekleyen {ev.get('bekleyen')})")
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()
    try:
        from core import bus

        bus.publish(bus.BEDEN_YENILENDI, v=1, **{k: ev.get(k) for k in ("durum", "neden", "saat", "deneme", "bekleyen")})
    except (ImportError, AttributeError, ValueError, TypeError):
        _swallowed()


def install(pet) -> "Driver | None":
    """Called once from DesktopPetWindow.__init__ after the view exists. Kill switch: JARVIS_RENDERER_GUARD=0."""
    global CURRENT
    if os.environ.get("JARVIS_RENDERER_GUARD") == "0":
        return None
    try:
        CURRENT = Driver(pet)
    except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, OSError):
        CURRENT = None
        _swallowed()
    return CURRENT


# --------------------------------------------------------------------------- her fact + dev probe

def fact_for(snap: dict, now: float | None = None) -> str:
    """Her fact from a guard snapshot (pure; `core/self_knowledge.facts` reads `fact_line`)."""
    t = time.time() if now is None else float(now)
    inc, last = snap.get("incident"), snap.get("last")
    if snap.get("state") in ("waiting", "loading") and inc:
        return (f"Bedenin {_clock_text(inc['t'])}'te çöktü (çizim süreci: {inc['reason']}); şu an kendiliğimden geri "
                f"getirmeye çalışıyorum. Geri gelene kadar ekranda çizilmiyorsun ve bedene gönderdiğin hareketler yapılmıyor.")
    if not last:
        return ""
    tail = f" O sırada bitmemiş {last['bekleyen']} hareketin yapılmadı sayıldı." if last.get("bekleyen") else ""
    if last["durum"] == "gelmedi":
        return (f"Bedenin {last['saat']}'te çöktü ve geri gelmedi (çizim süreci: {last['neden']}; {last['deneme']} deneme "
                f"sonunda bıraktım). Şu an masaüstünde çizilmiyorsun; bedenle yaptığını sandığın şeyler görünmüyor.{tail}")
    if t - float(last.get("t") or 0) > FACT_FRESH_S:
        return ""
    return f"Bedenin {last['saat']}'te çöktü ve kendiliğinden geri geldi (çizim süreci: {last['neden']}).{tail}"


def fact_line() -> str:
    d = CURRENT
    return "" if d is None else fact_for(d.guard.snapshot())


def dev_kill() -> dict:
    """Dev probe only (JARVIS_DEV_API=1): end this window's render process; the guard must notice and recover."""
    if os.environ.get("JARVIS_DEV_API") != "1":
        return {"ok": False, "detail": "needs JARVIS_DEV_API=1"}
    d = CURRENT
    if d is None:
        return {"ok": False, "detail": "renderer guard not installed"}
    pid = d.pid
    return {"ok": d.kill(), "detail": {"pid": pid, "guard": d.guard.snapshot()}}


def dev_state() -> dict:
    d = CURRENT
    return {"ok": d is not None, "detail": None if d is None else {"pid": d.pid, "guard": d.guard.snapshot()}}
