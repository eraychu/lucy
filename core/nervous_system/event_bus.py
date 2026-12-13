"""Nervous system event bus — all inter-module communication.

    from core.nervous_system.event_bus import subscribe, publish, TOPICS
    subscribe(USER_ACTIVITY, handler, module="inner_monologue")
    publish(USER_ACTIVITY, text="selam")

* Olaylar tiplidir: yalnız aşağıda tanımlı konular yayınlanabilir (yazım hatası
  sessizce kaybolmaz, ValueError verir).
* Abone hatası diğer aboneleri durdurmaz ve YUTULMAZ: tek hata kanalına
  (`errors()`, system.log `bus` kategorisi, debugPanel) raporlanır.
* Dağıtım eşzamanlıdır; uzun iş yapan abone kendi thread'ini açar.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

# ---- Konular (topic) — tek liste. Yeni olay = buraya bir satır. ----
USER_ACTIVITY = "user.activity"            # kullanıcı yazdı/konuştu {text}
LUCY_SPOKE = "lucy.spoke"                  # Lucy bir cümle söyledi {text, source}
SCREEN_CHANGED = "screen.changed"          # ekran/aktif pencere değişti {event}
SCENE_OBSERVED = "scene.observed"          # görsel sahne açıklaması {scene, prev, diff, media, heard, spike, self_window}
HEARTBEAT_TICK = "heartbeat.tick"           # adaptive heartbeat cycle {dt, mode}
AUTONOMOUS_IMPULSE = "autonomous.impulse"   # autonomous decision {action, context}
USER_GAZE = "user.gaze"                     # cursor on/near Lucy {inside, nx, ny}
AUDIO_SPIKE = "audio.spike"                 # system audio spike detected {rms, threshold}
BOND_CHANGED = "bond.changed"               # bond stage changed {from, to, up}
RECONCILIATION = "reconciliation.event"     # reconciliation stage {stage, trigger}
AFFECTION_PULSE = "affection.pulse"         # affection level changed {value, delta}
POSTURE_CHANGED = "posture.changed"        # alt vücut değişti {old, new, source}
PHYSICAL_CONTACT = "physical.contact"      # dokunma/aksiyon {kind, region, intensity, deliver}
# Lucy'nin kanıtlı etkinliği değişti (core/activity; sözleşme v1, core/activity/machine.py):
# {v, change: started|ended|paused|resumed, activity, focus, prev_focus, outcome, ts}
ACTIVITY_CHANGED = "activity.changed"
# Eray'ın varlığı değişti (core/presence; sözleşme v1): {old, new, view={v, state, for_sec, returned, ...}}
PRESENCE_CHANGED = "presence.changed"
# Lucy'nin duygu durumu değişti (soul/affect; sözleşme v1): {v, cause, kind, snapshot}
AFFECT_CHANGED = "affect.changed"
# Ekran Durumu değişti (perception/screen_state; ADR-043 A4): {kind, version, page_version, page, page_title, durum}
SCREEN_STATE = "screen.state"
# Ekranda başka bir YZ uygulamasının penceresi belirdi / görünmez oldu (perception/screen_state; kimlik süreçten,
# başlıktan değil): {titles: yeni belirenler, gone: görünmez olanlar, all: görünen rakiplerin tamamı}
SCREEN_RIVAL_AI = "screen.rival_ai"
# Lucy müzakerede tavrını seçti (core/mind/will.choose_stance; will kilidi bırakıldıktan sonra; C3 §5):
# {v, tavir: yag_cekme|tartisma|diretme|gecistirme, guc}
WILL_STANCE = "will.stance"
# Eray döndü, yokluk günlüğü tartıldı (core/presence/absence.on_return; Adım 4 S4.4; sözleşme v1):
# {v, donus, anlat: [kayıt id], kayit: [kayıt id], kaynak: model|yedek}
DONUS_RAPORU = "donus.raporu"
# Lucy'nin kendi işi (core/mind/autonomy; Adım 4 S4.3; sözleşme v1):
# {v, durum: basladi|bitti|beklemede|suruyor, gorev, is_id, will_id, hedef, sonuc, varlik}
OZERK_IS = "ozerk.is"
# Lucy's life loop executed one of her decisions (core/mind/self_act; one mind ADR-065; contract v2):
# {v, secenek, tur, etkinlik, neden, kaynak, sonuc}
YASAM_KARAR = "yasam.karar"
# Step 5 (T2 owns the topic list; payload contracts in core/task_engine/contracts.py EVENTS):
# Loop fuse verdict (core/loop_fuse): {v, kapsam, karar: yontem_degistir|dur, neden}. Consumers: mission record /
# debug panel (T4b, MM2).
SIGORTA = "sigorta"
# Mission phase/schedule/sub-agent change (core/task_engine scheduler/engine): {v, mid, is_id, durum, kind, oncelik,
# parent_id}. Consumers: ResultDesk (MM3), understanding context (MM5).
GOREV = "gorev"
# Novel process triple seen by the 0-token process ring (perception/process_ring): {v, pid, ad, ust, yol, ts}.
# Consumer: core/arac/surec.py process read (T5), will (behind autonomy.enabled()).
SUREC_OLAYI = "surec.olayi"
# Evidence vault capture/verdict (perception/evidence_vault): {v, mid, kanit_id, tur, sonuc}. Consumer: mission
# record / ResultDesk (MM3).
KANIT = "kanit"
# A reflex moved her body (perception/reflex; vision §8C.6; 0 tokens): {v, tur: ses|imlec|ekran, girdi: 0..1 stimulus
# strength, siddet: 0..1 drive after her inner state and habituation, yon: pencere|ekran|imlec|yok,
# tepki: [goz, yuz], neden}. Consumers: the debug panel / logs; her own record is `core/mind/gesture.note_reflex`.
BEDEN_REFLEKS = "beden.refleks"
# A screen tool of the task engine started / ended (core/task_engine/step_runner._tek_karar_yurut; the chat loop's tools
# come through `agent_events` tool_started/tool_finished): {v, durum: basladi|bitti, kimlik, arac, hedef: only the
# target fields (window, pid, x, y, monitor), gorev: mission id}. Consumer: body/activity_gaze (her eyes follow the work).
ARAC_CALISIYOR = "arac.calisiyor"
# Her body's drawing process (the QtWebEngine renderer) died, hung or lost its WebGL context (body/renderer_guard.py):
# {v, durum: coktu|geri_geldi|gelmedi, neden, saat, deneme, bekleyen}. `geri_geldi`/`gelmedi` close the incident.
BEDEN_YENILENDI = "beden.yenilendi"
# A sudden moment on Eray's screen or in his system sound (perception/fast_sense; instant spectator, 0 tokens, FACTS only):
# {v, ani_id, tur: ekran|ses, guc: 0..1 above its own recent activity, fark, parlaklik, doygunluk, el_hareketi, ts,
# monitor}. Consumers: perception/reflex (eyes), core/mind/initiative.moment (one look of her life loop).
SAHNE_ANI = "scene.moment"

TOPICS = frozenset({USER_ACTIVITY, LUCY_SPOKE, SCREEN_CHANGED,
                    SCENE_OBSERVED, HEARTBEAT_TICK, AUTONOMOUS_IMPULSE, USER_GAZE,
                    AUDIO_SPIKE, BOND_CHANGED, RECONCILIATION, AFFECTION_PULSE,
                    POSTURE_CHANGED, PHYSICAL_CONTACT, ACTIVITY_CHANGED,
                    PRESENCE_CHANGED, AFFECT_CHANGED, SCREEN_STATE, SCREEN_RIVAL_AI, WILL_STANCE,
                    DONUS_RAPORU, OZERK_IS, YASAM_KARAR, SIGORTA, GOREV, SUREC_OLAYI, KANIT, BEDEN_REFLEKS,
                    BEDEN_YENILENDI, ARAC_CALISIYOR, SAHNE_ANI})


@dataclass
class _Sub:
    topic: str
    handler: Callable[..., object]
    module: str
    calls: int = 0
    errors: int = 0


@dataclass
class _BusState:
    subs: dict = field(default_factory=dict)        # topic -> list[_Sub]
    published: dict = field(default_factory=dict)   # topic -> sayaç
    errors: deque = field(default_factory=lambda: deque(maxlen=50))


_LOCK = threading.RLock()
_S = _BusState()


def subscribe(topic: str, handler: Callable[..., object], *, module: str) -> Callable[[], None]:
    """Aboneliği kaydet; aynı modül+handler ikinci kez eklenmez. Abonelikten çıkış fonksiyonu döner."""
    if topic not in TOPICS:
        raise ValueError(f"bilinmeyen olay konusu: {topic!r}")
    with _LOCK:
        lst = _S.subs.setdefault(topic, [])
        for s in lst:
            if s.module == module and s.handler is handler:
                return lambda: unsubscribe(topic, handler)
        lst.append(_Sub(topic, handler, str(module)))
    return lambda: unsubscribe(topic, handler)


def unsubscribe(topic: str, handler: Callable[..., object]) -> None:
    with _LOCK:
        _S.subs[topic] = [s for s in _S.subs.get(topic, []) if s.handler is not handler]


def publish(topic: str, **payload) -> int:
    """Olayı tüm abonelere ilet; başarılı teslim sayısını döndür."""
    if topic not in TOPICS:
        raise ValueError(f"bilinmeyen olay konusu: {topic!r}")
    with _LOCK:
        subs = list(_S.subs.get(topic, []))
        _S.published[topic] = _S.published.get(topic, 0) + 1
    ok = 0
    for s in subs:
        try:
            s.handler(**payload)
            s.calls += 1
            ok += 1
        except Exception as exc:
            s.errors += 1
            _report(s, exc)
    return ok


def _report(sub: _Sub, exc: Exception) -> None:
    entry = {"ts": time.time(), "topic": sub.topic, "module": sub.module,
             "error": f"{type(exc).__name__}: {exc}"[:200],
             "where": "".join(traceback.format_exception_only(type(exc), exc)).strip()[:200]}
    with _LOCK:
        _S.errors.append(entry)
    try:
        from core.system_log import system_log

        system_log("error", "bus", f"{sub.module} <- {sub.topic}: {entry['error']}", echo_console=False)
    except Exception:
        _swallowed()


def errors(n: int = 10) -> list[dict]:
    with _LOCK:
        return list(_S.errors)[-max(1, int(n)):]


def stats() -> dict:
    with _LOCK:
        return {
            "published": dict(_S.published),
            "subscribers": {t: [f"{s.module}({s.calls}/{s.errors})" for s in lst]
                            for t, lst in _S.subs.items() if lst},
            "error_count": len(_S.errors),
        }


def reset() -> None:
    """Testler için."""
    global _S
    with _LOCK:
        _S = _BusState()