"""TurnPipeline — bir sohbet turunun şeridine TEK yerde karar verir.

Eskiden `brain.ask` içinde `fast_lane.classify()` bir turda 4 kez çağrılıyor,
`fast_lane` bayrağı farklı yerlerde yeniden yazılıyordu. Şimdi tur başında bir
kez plan çıkarılır ve tur boyunca değişmez:

    chat   : sohbet. Router LLM, critic, recovery, observer, veto YOK.
    tool   : açık masaüstü/araç görevi. Araçlar + (yan etkili araçta) critic.
    manage : bekleyen iş/hatırlatma yönetimi (yalnız iş yönetimi araçları).

Router yalnız `fast_lane` emin olamadığında ("unknown"/"command") çağrılır ve
bellek bağlamı onunla paralel hazırlanır.

ADR-043 A3b: Eray'ın sözü anlam kutusuyla (`anlam_box`) gelirse şerit ANLAMDAN çıkar (yetenek kataloğu,
`core/understanding/capabilities.plan_for`); `fast_lane`, router ve kelime kuralları çağrılmaz. Anlam henüz hazır
değilse plan spekülatif sohbettir (`speculative`): beyin akışı başlatır, anlam araç derse aynı tur araç şeridine geçer
(`core/turn/lane.LaneGate`). Kelime yolu yalnız anlam kutusu olmayan eski çağıranlar (Lucy'nin kendi metinleri) içindir.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Callable

from core.turn import telemetry as _telemetry

LANES = ("chat", "tool", "manage")
ROUTE_WAIT_SEC = 8.0    # router kendi bütçesiyle çoğunlukla <2 sn; bu yalnız sigorta
MEMORY_WAIT_SEC = 4.0   # bellek geri çağırma bundan uzun sürerse bağlamsız devam


def _fallback_route(message: str) -> dict:
    from core.router import fallback_route

    return fallback_route(message)


@dataclass(frozen=True)
class TurnPlan:
    lane: str
    route_info: dict
    classified: str          # fast_lane sonucu: chat | command | unknown | given
    used_router: bool
    secs: float
    memory_context: str = ""
    notes: tuple = field(default_factory=tuple)
    speculative: bool = False     # A3b: anlam bekleniyor, tur sohbette akıyor
    capability: object = None     # A3b: anlamdan çıkan yetenek planı (capabilities.Plan)

    @property
    def is_chat(self) -> bool:
        return self.lane == "chat"

    @property
    def needs_tools(self) -> bool:
        return self.lane in ("tool", "manage")

    @property
    def manage_only(self) -> bool:
        return self.lane == "manage"


def _chat_route() -> dict:
    from core import fast_lane

    return fast_lane.chat_route()


def plan_turn(
    message: str,
    recent_history=None,
    *,
    route_info: dict | None = None,
    route_fn: Callable | None = None,
    classify_fn: Callable | None = None,
    memory_fn: Callable | None = None,
    wants_job_management: Callable[[str], bool] | None = None,
    anlam_box: dict | None = None,
    anlam_wait: float = 0.0,
    cancel_event=None,
) -> TurnPlan:
    """Turun şeridini ve rotasını çıkar. Yan etkisi yok (durum yazmaz)."""
    t0 = time.monotonic()
    if classify_fn is None:
        from core import fast_lane

        classify_fn = fast_lane.classify
    if route_fn is None:
        from core.router import route_request

        route_fn = route_request

    def _memory() -> str:
        if memory_fn is None:
            return ""
        try:
            return str(memory_fn(message) or "")
        except Exception:
            return ""

    def _timed_memory() -> str:
        if memory_fn is None:
            return ""
        t = time.monotonic()
        value = _memory()
        _telemetry.record_wait("memory", (time.monotonic() - t) * 1000.0, timed_out=False)
        return value

    used_router = False
    route_timed_out = False
    memory_timed_out = False
    notes: list[str] = []
    # Lucy bir iş için netleştirme sorduysa Eray'ın cevabı o işin DEVAMIDIR (canlı test 3: "vücut geliştirme txt
    # dosyası, masaüstünde" sohbet sanılıp iş unutulmuştu). A3c: bu artık ANLAMDAN (Bekleyen Sorular,
    # `core/turn/lane.turn_plan`); eskiden kısa olması ve vazgeçme kalıbı yeterliydi.
    follow = None
    watch_q = None
    speculative = False
    capability = None
    if follow is None and anlam_box is None and not (route_info and route_info.get("needs_tools")):
        # İzlerken "ne oluyor / anlat / devamlı anlat" sohbet değil: Lucy gerçekten bakmalı (canlı test 3: GTA
        # videosunda yalnız başlığı bilip sahne uydurdu).
        from core.activity.feeders import media as _media

        if _media.WATCH_QUESTION_RE.search(message or "") and _media.watching_now():
            watch_q = "narrate" if _media.NARRATE_RE.search(message or "") else "look"
    if watch_q is not None:
        from core.router import IntentType

        classified = "watch"
        route_info = {"intent": IntentType.VISION, "needs_tools": True, "query": message}
        memory = _timed_memory()
        notes.append("izlerken içerik: " + ("sürekli anlatım" if watch_q == "narrate" else "ekrana bak"))
    elif follow is not None:
        from core.router import IntentType

        classified = "followup"
        route_info = {"intent": IntentType.COMPUTER_TASK, "needs_tools": True,
                      "query": f"{follow['goal']} — Eray'ın ek bilgisi: {message}"}
        memory = _timed_memory()
        notes.append(f"açık işin devamı: {follow['goal'][:60]}")
    elif route_info is not None:
        classified = "given"
        memory = _timed_memory()
    elif anlam_box is not None:
        ev = anlam_box["ev"]
        # Bellek anlam beklemesiyle PARALEL (bağımsızlar); bütçe bellek gönderildiği andan ölçülür.
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            _m0 = time.monotonic()
            fut_mem = pool.submit(_memory)
            if not ev.is_set() and anlam_wait > 0:
                _w0 = time.monotonic()
                if cancel_event is None:
                    ev.wait(anlam_wait)
                else:
                    while not ev.is_set() and not cancel_event.is_set():
                        left = anlam_wait - (time.monotonic() - _w0)
                        if left <= 0:
                            break
                        ev.wait(min(left, 0.05))
                _actual = time.monotonic() - _w0
                try:
                    from core import latency

                    latency.record("anlam_wait", _actual * 1000)   # measurement only
                except Exception:
                    _swallowed()
                _telemetry.record_wait("meaning", _actual * 1000.0, ceiling_ms=anlam_wait * 1000.0,
                                       timed_out=not ev.is_set())
            _mw0 = time.monotonic()
            try:
                remaining = max(0.0, MEMORY_WAIT_SEC - (time.monotonic() - _m0))
                if cancel_event is not None:
                    from concurrent.futures import wait

                    while remaining > 0 and not fut_mem.done() and not cancel_event.is_set():
                        wait((fut_mem,), timeout=min(remaining, 0.05))
                        remaining = max(0.0, MEMORY_WAIT_SEC - (time.monotonic() - _m0))
                memory = "" if cancel_event is not None and cancel_event.is_set() else fut_mem.result(timeout=remaining)
            except FutureTimeout:
                memory = ""
                memory_timed_out = True
                notes.append(f"bellek {MEMORY_WAIT_SEC:.0f} sn aştı → bağlamsız")
            _telemetry.record_wait("memory", (time.monotonic() - _mw0) * 1000.0,
                                   ceiling_ms=max(0.0, (MEMORY_WAIT_SEC - (_mw0 - _m0)) * 1000.0),
                                   timed_out=memory_timed_out)
        finally:
            pool.shutdown(wait=False)
        if ev.is_set():
            from core.turn.lane import turn_plan

            capability = turn_plan(anlam_box.get("anlam"), peek=True)   # a follow-up's question closes only when the lane accepts (brain)
            if capability is None:
                classified = "anlam_yok"
                route_info = _chat_route()
                notes.append("anlam alınamadı → sohbet (kelime yedeği yok; sohbet istemi elin olmadığını söyler)")
            else:
                classified = "anlam"
                route_info = capability.route_info()
                if capability.continuing:
                    notes.append(f"açık işin devamı: {capability.query[:60]}")
                if capability.families:
                    notes.append("anlam: " + ",".join(capability.families))
        else:
            classified = "anlam_bekleniyor"
            speculative = True
            route_info = _chat_route()
    else:
        classified = classify_fn(message)
        if classified == "chat":
            route_info = _chat_route()
            memory = _timed_memory()
        elif classified == "command":
            # Komut kesin: LLM yönlendiriciyi BEKLEME, doğrudan araç şeridi (yerel niyet). Yönlendirici çökse de
            # komut sohbete düşmez; ~1.9 sn de kazanılır (canlı test 3, 2026-11-18).
            from core.router import local_route

            route_info = local_route(message)
            pool = ThreadPoolExecutor(max_workers=1)
            _mw0 = time.monotonic()
            try:
                try:
                    memory = pool.submit(_memory).result(timeout=MEMORY_WAIT_SEC)
                except FutureTimeout:
                    memory = ""
                    memory_timed_out = True
                    notes.append(f"bellek {MEMORY_WAIT_SEC:.0f} sn aştı → bağlamsız")
            finally:
                pool.shutdown(wait=False)
            _telemetry.record_wait("memory", (time.monotonic() - _mw0) * 1000.0,
                                   ceiling_ms=MEMORY_WAIT_SEC * 1000.0, timed_out=memory_timed_out)
            notes.append("komut: yerel rota (LLM yönlendirici atlandı)")
        else:
            # Bekleme SINIRLI (eskiden zaman aşımsızdı; `with` çıkışı yavaş belleği de bekliyordu).
            pool = ThreadPoolExecutor(max_workers=2)
            try:
                fut_route = pool.submit(route_fn, message, recent_history)
                fut_mem = pool.submit(_memory)
                _rw0 = time.monotonic()
                try:
                    route_info = fut_route.result(timeout=ROUTE_WAIT_SEC)
                except FutureTimeout:
                    route_info = _fallback_route(message)
                    route_timed_out = True
                    notes.append(f"router {ROUTE_WAIT_SEC:.0f} sn aştı → yerel rota")
                _route_actual = time.monotonic() - _rw0
                _mw0 = time.monotonic()
                try:
                    memory = fut_mem.result(timeout=MEMORY_WAIT_SEC)
                except FutureTimeout:
                    memory = ""
                    memory_timed_out = True
                    notes.append(f"bellek {MEMORY_WAIT_SEC:.0f} sn aştı → bağlamsız")
            finally:
                pool.shutdown(wait=False)
            _telemetry.record_wait("route", _route_actual * 1000.0, ceiling_ms=ROUTE_WAIT_SEC * 1000.0,
                                   timed_out=route_timed_out, used_router=True)
            _telemetry.record_wait("memory", (time.monotonic() - _mw0) * 1000.0,
                                   ceiling_ms=MEMORY_WAIT_SEC * 1000.0, timed_out=memory_timed_out)
            used_router = True

    needs_tools = bool(route_info.get("needs_tools"))
    lane = "tool" if needs_tools else "chat"
    if capability is not None:
        lane = capability.lane
    elif not needs_tools and wants_job_management is not None and anlam_box is None:
        try:
            if wants_job_management(message):
                lane = "manage"
                route_info = {**route_info, "needs_tools": True}
                notes.append("bekleyen iş varken yönetim isteği")
        except Exception:
            _swallowed()
    secs = time.monotonic() - t0
    _telemetry.emit("plan", lane=lane, status=classified, used_router=used_router,
                    speculative=speculative, actual_ms=secs * 1000.0,
                    timed_out=bool(route_timed_out or memory_timed_out))
    return TurnPlan(lane=lane, route_info=route_info, classified=classified,
                    used_router=used_router, secs=secs,
                    memory_context=memory, notes=tuple(notes), speculative=speculative, capability=capability)
