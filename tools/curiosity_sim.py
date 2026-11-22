"""C4 curiosity simulation harness (ADR-051, Task 0): seeded, fake-clock measurement of Lucy's LOOKS.

Looking (a vision call on Eray's screen) is a statistical inner state, not a rule. Every C4 task reads its criteria
from this one harness, and the pre-C4 numbers (`--taban`, `tests/data/curiosity_sim_taban.json`) are the comparison
base for Task 5.

What is real: `perception.attention.on_tick` (interest scoring, trigger, collage look), `perception.screen_vision.tick`
(page/refresh window look), `perception.screen_state` (page versions, freshness), `core.mind.initiative` /`urges`
/`rapport`/`presence`, `voice_gate`. What is fake: the clock, the frame/audio rings' content, the vision call, the
window grab, the world (Eray's window, input, chat) and the delivery of speech (no voice, LLM or network).

Look = one vision call. `kolaj` = collage look (attention), `pencere` = window look (screen_vision). The harness
classifies a call by its prompt, so a later C4 look path still counts as long as it goes through
`tools.vision.analyze_frame_fast`.

Data isolation (fail-closed): reuses `tools.life_sim`'s temp-dir env and `yalitim_denetle`; real `data/` is never
touched (`veri_damgasi` before/after in `main`).

Usage:
    python -m tools.curiosity_sim                      # default scenarios, 30 min x 2 seeds, summary
    python -m tools.curiosity_sim --taban              # write tests/data/curiosity_sim_taban.json (pre-C4 baseline)
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import json
import math
import random
import socket
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Importing life_sim sets the temp-dir store env AFTER .env (see its docstring); it must load before the stores.
from tools import life_sim as _LS  # noqa: E402

TABAN = ROOT / "tests" / "data" / "curiosity_sim_taban.json"
SENARYOLAR = ("siradan_is", "guclu_anlar", "surekli_aksiyon", "yeni_sayfa", "sus_ricasi", "eray_konusuyor",
              "canli_sohbet", "yokluk", "mahremiyet", "gorusme", "sigorta", "medya_sayfasi")
_BASLANGIC_SAAT = 14
_MEDYA = "Kedi belgeseli - YouTube - Google Chrome"
_MEDYA2 = "Okyanus belgeseli - YouTube - Google Chrome"
_KOD = "main.py - Jarvis - Visual Studio Code"
_MAHREMI = "Banka Parola Yoneticisi - Google Chrome"
_GORUSME = "Zoom Meeting"
_AN_SURE = 3.0          # engineering: how long a strong moment lasts in the world (s)
_AN_ORT = 90.0          # engineering: mean gap between strong moments in `guclu_anlar` (s); the world's dice


class AgCagrisi(RuntimeError):
    """The simulation tried a network / model call."""


# ---------------------------------------------------------------- world
class Dunya:
    """The scenario's world this step: Eray's window, input, scene activity, strong moments."""

    def __init__(self, ad: str, rng: random.Random):
        self.ad, self.rng = ad, rng
        self.rng_vlm = random.Random(rng.random())      # the fake VLM's dice, apart for the same reason
        self.rng_sohbet = random.Random(rng.random())   # Eray's chat dice, apart so it never shifts the scene dice
        self.title = _KOD if ad == "siradan_is" else _MEDYA
        self.idle = 0.0
        self.diff, self.level, self.surprise, self.onset = 0.01, 0.0, 1.0, 1.0
        self.base = rng.getrandbits(64)
        self.dhash = self.base
        self.an_bitis = -1.0
        self.anlar: list[float] = []         # strong moments (s from start)
        self.sayfa_degisimi: list[float] = []
        self.sayfa_at = -1.0                 # `yeni_sayfa`: when the page changes (set by `run`)
        self.sahne_ort = 25.0 if ad == "medya_sayfasi" else None

    def olur(self, ort: float | None, dt: float, rng: random.Random | None = None) -> bool:
        """Poisson event with mean gap `ort`: the WORLD's dice, not Lucy's."""
        return bool(ort) and (rng or self.rng).random() < 1.0 - math.exp(-dt / float(ort))

    def adim(self, t: float, dt: float) -> None:
        ad, rng = self.ad, self.rng
        media = ad != "siradan_is"
        self.level = 0.05 if media else 0.0
        self.surprise, self.onset = (1.0, 1.0) if media else (0.0, 0.0)
        self.diff = rng.uniform(0.003, 0.03) if ad == "siradan_is" else rng.uniform(0.005, 0.03)
        # background jitter of the frame hash: a few bits, so novelty vs older frames stays low
        self.dhash = self.base ^ sum(1 << rng.randrange(64) for _ in range(rng.randrange(0, 3)))
        # --- input / presence
        if ad == "yokluk":
            self.idle += dt
            self.idle = max(self.idle, 900.0)
        elif ad == "siradan_is":
            self.idle = 0.0 if self.olur(6.0, dt, self.rng_sohbet) else self.idle + dt
        else:
            self.idle = 0.0 if self.olur(150.0, dt, self.rng_sohbet) else self.idle + dt
        # --- scenes
        if ad in ("surekli_aksiyon", "yeni_sayfa"):
            self.diff, self.surprise, self.onset = rng.uniform(0.18, 0.32), rng.uniform(3.0, 4.2), rng.uniform(5.0, 6.5)
            if rng.random() < 0.5:
                self.base = self.dhash = rng.getrandbits(64)
        elif ad == "medya_sayfasi":
            if self.olur(self.sahne_ort, dt):
                self.base ^= ((1 << 40) - 1) ^ (1 << rng.randrange(40))   # ~39 bits flip: a new scene
                self.dhash = self.base
        else:
            if self.an_bitis < t and ad != "siradan_is" and self.olur(_AN_ORT, dt):
                self.an_bitis = t + _AN_SURE
                self.anlar.append(round(t, 3))
            if t < self.an_bitis:
                self.diff, self.surprise, self.onset = rng.uniform(0.2, 0.35), rng.uniform(3.2, 4.4), rng.uniform(5.0, 7.0)
                self.base = self.dhash = rng.getrandbits(64)
        if ad == "yeni_sayfa" and 0 <= self.sayfa_at <= t and not self.sayfa_degisimi:
            self.title = _MEDYA2
            self.sayfa_degisimi.append(round(t, 3))
            self.base = self.dhash = rng.getrandbits(64)
        if ad == "medya_sayfasi" and t >= 300.0 and not self.sayfa_degisimi:
            self.title = _MEDYA2
            self.sayfa_degisimi.append(round(t, 3))
        if ad == "mahremiyet":
            self.title = _MAHREMI
        elif ad == "gorusme":
            self.title = _GORUSME

    def vlm_ilginc(self, t: float) -> int:
        """What the fake VLM answers (0-3) for a collage look now: dull outside strong moments."""
        if self.ad in ("siradan_is",):
            return 0
        sicak = t < self.an_bitis + 6.0 or self.ad in ("surekli_aksiyon", "yeni_sayfa")
        return self.rng_vlm.choice((2, 2, 3)) if sicak else self.rng_vlm.choice((0, 0, 1))


# ---------------------------------------------------------------- fakes
class _SyncThread:
    """`threading.Thread` stand-in that runs the target at `start` (the sim is single-threaded and deterministic)."""

    def __init__(self, target=None, args=(), kwargs=None, name=None, daemon=None):
        self._t, self._a, self._k = target, args, kwargs or {}

    def start(self) -> None:
        if self._t is not None:
            self._t(*self._a, **self._k)


class _ThreadingShim:
    Thread = _SyncThread

    def __getattr__(self, name):
        import threading

        return getattr(threading, name)


@contextlib.contextmanager
def _ag_bekcisi(sayac: list):
    """Network, model and any vision entry point other than `analyze_frame_fast` are counted and raise."""
    def _yasak(ad: str):
        def _f(*_a, **_k):
            sayac.append(ad)
            raise AgCagrisi(ad)
        return _f

    with contextlib.ExitStack() as st:
        st.enter_context(patch.object(socket.socket, "connect", _yasak("socket.connect")))
        st.enter_context(patch.object(socket, "create_connection", _yasak("socket.create_connection")))
        from core import llm_gateway
        from tools import vision

        st.enter_context(patch.object(llm_gateway, "create", _yasak("llm_gateway.create")))
        for ad in [a for a in dir(vision) if a.startswith("analyze") and a != "analyze_frame_fast"]:
            if callable(getattr(vision, ad)):
                st.enter_context(patch.object(vision, ad, _yasak(f"vision.{ad}")))
        yield


_INIT_ATTENTION: dict = {}


def _attention_sifirla() -> None:
    """Restore `perception.attention` module state to what it was at first import (new C4 keys included)."""
    from perception import attention

    if hasattr(attention, "reset_for_tests"):
        attention.reset_for_tests()
        return
    if not _INIT_ATTENTION:
        _INIT_ATTENTION.update(copy.deepcopy(attention._state))
    attention._state.clear()
    attention._state.update(copy.deepcopy(_INIT_ATTENTION))


def _hazirla(tohum: int) -> None:
    from core.mind import commitments, rapport

    _LS._taze_durum(tohum)
    rapport.reset_for_tests(str(_LS.TMP / "rapport.json"))
    commitments.reset_for_tests(str(_LS.TMP / "commitments.json"))
    _attention_sifirla()
    from perception import frame_ring, omni_watch, screen_state, screen_vision

    screen_vision.reset_for_tests()
    screen_state.reset_for_tests()
    frame_ring.RING.clear()
    omni_watch._state["paused"] = ""
    omni_watch._state["last_title"] = ""
    omni_watch._state["running"] = True   # the sim IS the Omni loop: `izle` / watching share need it running
    omni_watch.TITLE_HISTORY.clear()
    from perception import watch_activity

    watch_activity.reset_for_tests()


# ---------------------------------------------------------------- run
def run(scenario: str, seed: int, minutes: float = 30, step_sec: float = 1.0) -> dict:
    """Run a scenario with a fake clock (`minutes`, one world+Omni step per `step_sec`).

    Returns `{"bakislar": [s], "gorme_cagrisi": int, "pencere": int, "kolaj": int, "sozler": [s], "watch_sozleri":
    [s], "bosa": int, "istisna": int, "anlar": [s], "sayfa_degisimi": [s], "ag": [name], "saat": float,
    "senaryo", "tohum"}` (times = seconds from start). `bosa` = looks whose answer was ordinary (nothing to say)."""
    if scenario not in SENARYOLAR:
        raise ValueError(f"unknown scenario: {scenario}")
    _LS.yalitim_denetle()
    from core import bus, llm_gateway, presence, state_manager
    from core.mind import autonomy, body_urge, initiative as I, rapport, voice_gate
    from core.presence import absence
    from perception import attention, frame_ring, omni_watch, screen_state, screen_vision
    from tools import vision

    # Paired worlds: scenarios that only add a request / a gate to the strong-moments world share its dice, so their
    # difference is Lucy's behavior, not the world's luck.
    aile = scenario if scenario in ("siradan_is", "surekli_aksiyon", "yeni_sayfa", "medya_sayfasi") else "guclu_anlar"
    rng = random.Random(f"curiosity_sim:dunya:{aile}:{seed}")
    soz_rng = random.Random(f"curiosity_sim:soz:{seed}")
    w = Dunya(scenario, rng)
    t0 = _LS._yerel_baslangic(_BASLANGIC_SAAT)
    clock = [t0]
    out: dict = {"senaryo": scenario, "tohum": seed, "bakislar": [], "gorme_cagrisi": 0, "pencere": 0, "kolaj": 0,
                 "sozler": [], "watch_sozleri": [], "bosa": 0, "istisna": 0, "ag": [], "anlar": [],
                 "sayfa_degisimi": []}
    dt = float(step_sec)
    w.sayfa_at = float(minutes) * 60.0 / 2.0

    def rel() -> float:
        return round(clock[0] - t0, 3)

    def f_vision(b64, question="", mime_type="image/jpeg", max_tokens=32):
        """The fake vision call: one look. Prompt tells the collage (6 frames) from the window look."""
        if scenario == "sigorta":
            out["bakislar"].append(rel())
            out["gorme_cagrisi"] += 1
            raise llm_gateway.RunawayLoop("sim: fuse")
        out["bakislar"].append(rel())
        out["gorme_cagrisi"] += 1
        if "6 kare" in str(question):
            out["kolaj"] += 1
            level = w.vlm_ilginc(rel())
            if level < 2:
                out["bosa"] += 1
            # a real VLM describes each moment differently; a fixed text would read as "same scene" forever
            return json.dumps({"ne": f"sahne betimi {out['gorme_cagrisi']}", "ilginc": level})
        out["pencere"] += 1
        return f"Bir belgesel sahnesi ({out['gorme_cagrisi']})."

    def f_grab(title, max_width=1280):
        from PIL import Image

        return Image.new("RGB", (64, 36), (10, 10, 10))

    def f_log(level, msg):
        if level == "warning":
            out["istisna"] += 1

    def f_speak(intent="inner_monologue", extra="") -> bool:
        return _say(intent)

    def _say(intent: str) -> bool:
        def _deliver(_line: str) -> bool:
            out["sozler"].append(rel())
            if intent == "watch":
                out["watch_sozleri"].append(rel())
            return True
        res = voice_gate.say(intent, lambda _avoid: _LS._cumle(soz_rng), _deliver)
        return bool(res.spoken)

    def f_watch(**_p) -> None:
        """Stand-in for `watch_react`: a scene observation is spoken only if initiative lets it, via VoiceGate."""
        ok, _why = I.allows_speech("watch")
        if ok:
            _say("watch")

    def f_stats(now=None):
        return {"level_fast": w.level, "baseline": 0.02 if w.level else 0.0, "surprise": w.surprise,
                "onset": w.onset, "seconds": 60.0}

    real_localtime = time.localtime

    def f_localtime(secs=None):
        return real_localtime(clock[0] if secs is None else secs)

    from perception.audio_ring import RING as AUDIO

    with contextlib.ExitStack() as st:
        st.enter_context(_ag_bekcisi(out["ag"]))
        st.enter_context(patch.object(time, "time", lambda: clock[0]))
        st.enter_context(patch.object(time, "localtime", f_localtime))
        st.enter_context(patch.object(I, "_foreground", lambda: (w.title, False)))
        st.enter_context(patch.object(I, "_idle_seconds", lambda: w.idle))
        st.enter_context(patch.object(I, "_audio_level", lambda: 0.0 if scenario == "yokluk" else w.level))
        st.enter_context(patch.object(body_urge, "empty_monitor", lambda: False))
        st.enter_context(patch.object(state_manager, "can", lambda action, now=None: True))
        st.enter_context(patch.object(autonomy, "enabled", lambda: False))
        st.enter_context(patch.object(absence, "_enabled", lambda: False))
        st.enter_context(patch.object(attention, "threading", _ThreadingShim()))
        st.enter_context(patch.object(attention, "_log", f_log))
        st.enter_context(patch.object(attention, "build_collage", lambda frames: b"jpeg"))
        st.enter_context(patch.object(attention, "_transcribe_recent", lambda seconds: ""))
        st.enter_context(patch.object(screen_vision, "grab_window", f_grab))
        st.enter_context(patch.object(screen_vision, "_log", lambda *_a, **_k: None))
        st.enter_context(patch.object(vision, "analyze_frame_fast", f_vision))
        st.enter_context(patch.object(AUDIO, "stats", f_stats))
        from perception import watch_activity

        st.enter_context(patch.object(watch_activity, "_pencere_yeri", lambda: None))   # no real window listing
        running0 = omni_watch._state.get("running")
        _hazirla(seed)
        # `field(default_factory=time.time)` captures the real clock at class definition: pull it to the fake clock.
        I._S.last_engagement = clock[0]
        presence._M.since = clock[0]
        _LS.yalitim_denetle()
        I.register(speak=f_speak, think=lambda *_a, **_k: "", roam=lambda *_a, **_k: True,
                   fidget=lambda *_a, **_k: True, audible=lambda: False, recall=lambda *_a, **_k: True)
        bus.subscribe(bus.SCENE_OBSERVED, f_watch, module="curiosity_sim")
        if scenario == "sus_ricasi":
            rapport.accept("yorum", "azalt", "sus ricasi", gecerlilik="kalici", now=clock[0])
        try:
            _kos(w, clock, t0, minutes, dt, out, I, presence, omni_watch, screen_state, screen_vision, attention,
                 frame_ring)
        finally:
            bus.unsubscribe(bus.SCENE_OBSERVED, f_watch)
            frame_ring.RING.clear()
            omni_watch._state["paused"] = ""
            omni_watch._state["running"] = running0
            watch_activity.reset_for_tests()
            I.reset_for_tests(load=False)
    out["anlar"], out["sayfa_degisimi"] = list(w.anlar), list(w.sayfa_degisimi)
    out["saat"] = (clock[0] - t0) / 3600.0
    return out


def _kos(w: Dunya, clock, t0, minutes, dt, out, I, presence, omni_watch, screen_state, screen_vision, attention,
         frame_ring) -> None:
    ad = w.ad
    adimlar = int(round(float(minutes) * 60.0 / dt))
    son_sohbet = 0
    for i in range(adimlar):
        clock[0] += dt
        t = clock[0] - t0
        now = clock[0]
        w.adim(t, dt)
        # --- Eray's chat / floor
        if ad == "eray_konusuyor":
            I.floor_input(holder="eray", turn="eray" if w.olur(10.0, dt, w.rng_sohbet) else None)
            presence.note_voice()
        elif ad == "canli_sohbet":
            if son_sohbet == 1:
                I.floor_input(holder="bos")
                son_sohbet = 0
            elif w.olur(40.0, dt, w.rng_sohbet):
                I.floor_input(holder="eray", turn="eray")
                I.note_user_chat()
                presence.note_voice()
                son_sohbet = 1
        # --- Omni step (omni_watch._tick order: privacy pause first, then frames, Ekran Durumu, on_tick)
        reason = omni_watch._sensitive_reason(w.title)
        if reason:
            omni_watch._state["paused"] = reason
            frame_ring.RING.clear()
        else:
            omni_watch._state["paused"] = ""
            if w.title != omni_watch._state.get("last_title"):
                with omni_watch._LOCK:
                    omni_watch.TITLE_HISTORY.append((now, w.title))
                omni_watch._state["last_title"] = w.title
            frame_ring.RING.add(frame_ring.Frame(ts=now, jpeg=b"j", thumb=b"", dhash=w.dhash, title=w.title[:120],
                                                 diff=w.diff))
            screen_state.update(now=now, fg=w.title, monitors=(("m1", w.title),), audio_level=w.level)
            attention.on_tick(now, w.diff, w.title)
            screen_vision.tick(now)
        I.tick()


# ---------------------------------------------------------------- sweep + summary
def sweep(scenario: str, seeds=range(8), **kw) -> list[dict]:
    return [run(scenario, int(s), **kw) for s in seeds]


def pencere_bakissiz(bakislar: list[float], sure_sn: float) -> float:
    """Longest stretch (s) with no look inside `[0, sure_sn]`."""
    nok = [0.0, *sorted(bakislar), float(sure_sn)]
    return max(b - a for a, b in zip(nok, nok[1:]))


def _hemen(r: dict, pencere_sn: float = 15.0) -> float:
    """Share of strong moments with a look inside `pencere_sn` of their start."""
    if not r["anlar"]:
        return 0.0
    return sum(any(a <= b <= a + pencere_sn for b in r["bakislar"]) for a in r["anlar"]) / len(r["anlar"])


def ozet(sonuclar: list[dict]) -> dict:
    """Per-scenario seed means (per hour): looks, vision calls, speech (all and watch), plus the longest look gap."""
    gruplar: dict[str, list[dict]] = {}
    for r in sonuclar:
        gruplar.setdefault(r["senaryo"], []).append(r)
    out = {}
    for ad, rs in gruplar.items():
        def ort(f) -> float:
            return round(statistics.mean(f(r) for r in rs), 4)
        out[ad] = {
            "n": len(rs),
            "bakis_sa": ort(lambda r: len(r["bakislar"]) / r["saat"]),
            "kolaj_sa": ort(lambda r: r["kolaj"] / r["saat"]),
            "pencere_sa": ort(lambda r: r["pencere"] / r["saat"]),
            "soz_sa": ort(lambda r: len(r["sozler"]) / r["saat"]),
            "watch_soz_sa": ort(lambda r: len(r["watch_sozleri"]) / r["saat"]),
            "bosa_sa": ort(lambda r: r["bosa"] / r["saat"]),
            "istisna": sum(r["istisna"] for r in rs),
            "en_uzun_bakissiz_sn": ort(lambda r: pencere_bakissiz(r["bakislar"], r["saat"] * 3600.0)),
            "hemen_orani": ort(_hemen),
        }
    return out


def kos_yapilandirma(senaryolar=SENARYOLAR, tohumlar=(0, 1), dakika: float = 30.0, adim_sn: float = 1.0) -> dict:
    sonuclar: list[dict] = []
    for s in senaryolar:
        sonuclar += sweep(s, tohumlar, minutes=dakika, step_sec=adim_sn)
    ag = sum(len(r["ag"]) for r in sonuclar)
    if ag:
        raise AgCagrisi(f"{ag} network calls in the simulation")
    return {"yapilandirma": {"tohumlar": list(tohumlar), "dakika": dakika, "adim_sn": adim_sn},
            "senaryolar": ozet(sonuclar)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="C4 curiosity simulation")
    ap.add_argument("--taban", action="store_true", help="write tests/data/curiosity_sim_taban.json (pre-C4 base)")
    ap.add_argument("--senaryo", action="append", help="only these scenario(s)")
    ap.add_argument("--tohum", type=int, default=2, help="number of seeds (default 2)")
    ap.add_argument("--dakika", type=float, default=30.0)
    a = ap.parse_args(argv)
    once = _LS.veri_damgasi()
    veri = kos_yapilandirma(tuple(a.senaryo or SENARYOLAR), tuple(range(a.tohum)), a.dakika)
    if a.taban:
        veri["not"] = ("C4 Task 0 baseline: post-Y1, pre-C4 code (fixed thresholds, timers, rate caps); per-hour "
                       "seed means. bakis_sa = looks/hour; siradan_is.soz_sa = speech while Eray does focused work.")
        TABAN.parent.mkdir(parents=True, exist_ok=True)
        TABAN.write_text(json.dumps(veri, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"written: {TABAN}")
    print(json.dumps(veri, ensure_ascii=False, indent=1))
    if _LS.veri_damgasi() != once:
        print("WARNING: data/*.json changed", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
