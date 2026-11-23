"""Opt-in shell perf telemetry (S5 perf slice, Track B): off unless JARVIS_BODY_TELEMETRY=1.

When on, `install(pet)` wraps (instance attributes only, no behaviour change) the window's Python->JS bridge
(`_js`), its geometry calls (`move`/`setGeometry`/`resize`) and the GUI walk tick (`_pump_moves`), and once per second
writes one `perf` line to system.log: bridge calls/s by kind, geometry calls/s with total and max ms on the GUI thread,
walk-tick count, busy ms and the tick gap p50/p95/max. It also sets `window.__LUCY_PERF = true` in the page after
each load, which turns on the frontend frame probe (frontend/js/perfProbe.js). Report rate = engineering telemetry,
not behaviour (ADR-044).
"""
from __future__ import annotations

import os
import re
import time

from core.jarvis_log import swallowed as _swallowed

ON = os.environ.get("JARVIS_BODY_TELEMETRY") == "1"
_KIND = re.compile(r"(?:__lucy\.|window\.)(\w+)\s*\(")


def _kind(code: str) -> str:
    """Bridge call kind: the last called function name of the snippet (`setLocomotion`, `__setCursor`, ...)."""
    names = _KIND.findall(code[:240])
    return names[-1] if names else "other"


def _pct(xs: list, q: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


class _Stats:
    def __init__(self):
        self.reset()

    def reset(self):
        self.t0 = time.perf_counter()
        self.js: dict = {}
        self.geo_n = 0
        self.geo_ms = 0.0
        self.geo_max = 0.0
        self.tick_n = 0
        self.tick_ms = 0.0
        self.tick_max = 0.0
        self.gaps: list = []

    def line(self) -> str:
        span = max(1e-3, time.perf_counter() - self.t0)
        js_n = sum(self.js.values())
        kinds = ",".join(f"{k}:{v}" for k, v in sorted(self.js.items(), key=lambda kv: -kv[1]))
        return (f"shell span={span:.2f}s js={js_n / span:.1f}/s [{kinds}] "
                f"geo={self.geo_n / span:.1f}/s geo_ms={self.geo_ms:.1f} geo_max={self.geo_max:.2f} "
                f"tick={self.tick_n / span:.1f}/s tick_ms={self.tick_ms:.1f} tick_max={self.tick_max:.2f} "
                f"gap_p50={_pct(self.gaps, .5):.1f} gap_p95={_pct(self.gaps, .95):.1f} "
                f"gap_max={max(self.gaps) if self.gaps else 0.0:.1f}")


def install(pet) -> bool:
    """Wrap the pet window's bridge/geometry/tick when telemetry is on. Call before the walk timer connects."""
    if not ON:
        return False
    from PySide6.QtCore import QTimer

    st = _Stats()
    pet._perf_stats = st
    orig_js = pet._js

    def _js(code):
        k = _kind(str(code))
        st.js[k] = st.js.get(k, 0) + 1
        return orig_js(code)

    pet._js = _js

    def _timed(fn):
        def w(*a, **kw):
            t = time.perf_counter()
            try:
                return fn(*a, **kw)
            finally:
                ms = (time.perf_counter() - t) * 1000.0
                st.geo_n += 1
                st.geo_ms += ms
                st.geo_max = max(st.geo_max, ms)
        return w

    for name in ("move", "setGeometry", "resize"):
        setattr(pet, name, _timed(getattr(pet, name)))

    orig_pump = pet._pump_moves
    last = [0.0]

    def _pump():
        t = time.perf_counter()
        if last[0]:
            st.gaps.append((t - last[0]) * 1000.0)
        last[0] = t
        try:
            return orig_pump()
        finally:
            ms = (time.perf_counter() - t) * 1000.0
            st.tick_n += 1
            st.tick_ms += ms
            st.tick_max = max(st.tick_max, ms)

    pet._pump_moves = _pump

    def _report():
        try:
            from core.system_log import system_log
            system_log("info", "perf", st.line())
        except Exception:  # noqa: BLE001 - telemetry must never break the shell
            _swallowed()
        st.reset()

    timer = QTimer(pet)
    timer.timeout.connect(_report)
    timer.start(1000)
    pet._perf_timer = timer
    try:
        pet.view.loadFinished.connect(lambda _ok: orig_js("window.__LUCY_PERF = true;"))
    except Exception:  # noqa: BLE001
        _swallowed()
    return True
