"""Varlık (Presence) otoritesi — "Eray burada mı, ne zamandır yok, yeni mi döndü?" (ADR-032).

Vizyon §4 "kullanıcı ne yapıyor, ne bekliyor" ve §7 "bildirim sistemi gibi davranmaz; sessizlik istediğini
fark eder". Önceden bu bilgi `core/mind/initiative.py` içinde dağınık bir boşta sezgisiydi; Lucy Eray
PC'den kalkınca da sesli söyleniyordu (canlı test 2026-11-18).

Tek yazar bu modül. Kanıtlar:
- giriş aygıtı (`GetLastInputInfo`: klavye/fare),
- Eray'ın sesi (mikrofon döngüsü `voice/listener` → `note_voice`; 6m: yazılı/HTTP/WS metin ARTIK kanıt değil),
- sistem sesi (medya çalıyorsa ve girdi yoksa "izliyor olabilir" → `idle`, `away` DEĞİL).
Remote contact (Eray 2026-11-26, away for days): a message from another device (phone over LAN/Tailscale,
`note_remote`) is NOT presence evidence — he is reachable but not at the PC, so `away` and Lucy's autonomy hold.
Its USER_ACTIVITY is skipped here; the view/prompt line says Eray is writing from the phone and the PC is hers.

Durumlar: `present` (etkin) · `idle` (≥3 dk girdi yok) · `away` (≥8 dk girdi, ses ve medya yok).
Dönüş: `away` → `present` geçişi `last_return = {at, away_minutes}` yazar; snapshot dönüşten sonra
`RETURN_WINDOW_SEC` boyunca "yeni döndü" der. Lucy bunu kendi cümlesiyle (isterse) fark eder; kod cümle
yazmaz (ADR-010).
Paylaşıldı (L3, live-1: 311 dk yokluk 8 cevabın 3'ünde yeniden duyuruldu): dönüşten sonra Lucy'nin ilk teslim edilen sözü
(`LUCY_SPOKE`) dönüşü `shared` yapar; satır bilgiyi korur (Eray sorarsa) ama artık haber olarak sunmaz. Bu bir durumdur
(sayaç/saat değil, ADR-044); yeni bir yokluk-dönüş yeniden haberdir.

A return needs evidence (2026-11-30): while an absence is in progress a single keyboard/mouse blip does NOT end it; input
must continue (`RETURN_SPAN_SEC`) or his voice must be heard. `away_calls_blocked()` is the one switch for "no
self-initiated model calls while he is away" (`presence.away_model_calls`).
She sees only while she runs (2026-11-29, "73 dakikadır yoksun" at every restart): the first reading after start
sets the state silently (a restart is not "Eray left"), an absence is counted from the later of his last input and
her start, and a return whose absence began before she was running says so (`unseen_start`). Turns from the test
driver / test channel are not presence evidence (`note_driver`).
Saf makine (`PresenceMachine`) + modül tekili. `PRESENCE_CHANGED` sürümlü olay (v1) yayınlar.
Bayrak: `presence.enabled` (kapalıyken kendiliğinden konuşma kısıtı uygulanmaz; eski davranış).
Dönüş raporu (Adım 4 S4.4): `core/presence/absence` bu olaya abonedir; varlık yalnız olayı yayınlar, yokluk günlüğünün
kararı oradadır (bu modül onu yalnız aboneliği kurulsun diye yükler).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from core.jarvis_log import swallowed as _swallowed

IDLE_SEC = 180.0
AWAY_SEC = 480.0
VOICE_RECENT_SEC = 120.0
RETURN_WINDOW_SEC = 600.0
MEDIA_AUDIO_ON = 0.004
# Media evidence is a noisy analogue level: music has quiet bars and gaps between tracks, and observers that do not
# measure audio (live_voice) used to report 0. Live 2026-11-29 02:58-03:12: idle <-> away every 1-5 s for 14 min while
# music played (≈250 transitions/h). Media counts as playing while a reading at/above the threshold is this recent
# (evidence decay — engineering, not behaviour); `media_audio=None` = "no reading", never "silence".
MEDIA_HOLD_SEC = 90.0
# 6l: a contact from his phone proves he is reachable there for a while, not forever (evidence decay — engineering, not
# behaviour: like MEDIA_HOLD_SEC). Without it "remote latest" stayed true for hours after the last phone message and a
# red-line question was sent to a phone nobody was looking at.
REMOTE_HOLD_SEC = 900.0
# A RETURN needs evidence, not a blip (2026-11-30: one stray input event after 790 min away flipped `away -> present`,
# a reminder was spoken to an empty room and the absence report was cut short). Leaving `away` on keyboard/mouse input
# alone requires that input CONTINUES: stamps of distinct inputs spanning at least RETURN_SPAN_SEC, each less than
# RETURN_RUN_GAP_SEC after the previous one (a person sitting down and working; a lone event never does). His voice
# heard by the microphone (`note_voice`) needs no such span. These are sensing thresholds (what counts as evidence),
# not behaviour timers; Lucy's own synthetic input is already discounted (`own_input`).
RETURN_SPAN_SEC = 15.0
RETURN_RUN_GAP_SEC = 45.0
RETURN_STAMP_EPS_SEC = 1.0    # two input stamps closer than this are the same input (clock jitter between readings)
CONTRACT_VERSION = 1

STATES = ("present", "idle", "away")


@dataclass
class PresenceMachine:
    """Saf durum makinesi: zaman ve kanıtla beslenir, yan etkisi yok (test edilebilir)."""
    state: str = "present"
    since: float = field(default_factory=time.time)
    away_started: float = 0.0
    last_return: dict = field(default_factory=dict)
    last_voice: float = 0.0
    last_input_at: float = 0.0     # last keyboard/mouse on the PC (from observe)
    last_remote: float = 0.0       # last message from another device (phone)
    last_media: float = 0.0        # last audio reading at/above MEDIA_AUDIO_ON
    born: float = 0.0              # she sees nothing from before this (her process start; the singleton sets it)
    observed: bool = True          # False: the first reading after start sets the state without a transition
    unseen_start: bool = False     # the current absence began before she was running (she did not see him go)
    run_start: float = 0.0         # first stamp of the current run of distinct keyboard/mouse inputs
    run_last: float = 0.0          # latest stamp of that run
    blip_note: str = ""            # set when an input that did not prove a return was ignored (the wrapper logs it)
    blip_run: float = 0.0          # the run (`run_start`) the note was last made for: one note per run

    def media_on(self, now: float) -> bool:
        return bool(self.last_media) and 0.0 <= now - self.last_media <= MEDIA_HOLD_SEC

    def note_voice(self, now: float) -> None:
        self.last_voice = now

    def note_remote(self, now: float) -> None:
        self.last_remote = now

    def remote_latest(self, now: float | None = None) -> bool:
        """Eray's latest contact came from another device (not the PC's mic/keyboard/mouse) AND is recent (6l)."""
        now = time.time() if now is None else now
        return (bool(self.last_remote) and self.last_remote > max(self.last_voice, self.last_input_at)
                and 0.0 <= now - self.last_remote <= REMOTE_HOLD_SEC)

    def _note_input_run(self, stamp: float) -> None:
        """Track runs of distinct input stamps (a stamp = when the last keyboard/mouse input happened)."""
        if stamp <= self.run_last + RETURN_STAMP_EPS_SEC:
            return
        if not self.run_start or stamp - self.run_last > RETURN_RUN_GAP_SEC:
            self.run_start = stamp
        self.run_last = stamp

    def input_continues(self, now: float) -> bool:
        """Has keyboard/mouse input continued long enough (and is it still fresh) to be a person at the desk?"""
        return (bool(self.run_start) and self.run_last - self.run_start >= RETURN_SPAN_SEC
                and 0.0 <= now - self.run_last < IDLE_SEC)

    def _return_unproven(self, new: str, now: float, idle: float, voice_idle: float) -> bool:
        """An absence is in progress and this reading would end it (or leave `away`) on input that proves no return."""
        if not self.away_started or new == "away":
            return False
        if voice_idle < IDLE_SEC:       # his voice through the microphone is proof on its own
            return False
        if idle >= AWAY_SEC:            # no fresh input at all (media made it `idle`): no claim of a return is made
            return False
        return not self.input_continues(now)

    def observe(self, now: float, input_idle_sec: float, media_audio: float | None = None) -> str | None:
        """Yeni kanıtla durumu güncelle; geçiş olduysa yeni durumu döndür. `media_audio=None`: this observer did not
        measure audio — the held media evidence decides (never read as silence). While an absence is in progress, a
        move to `present` / `idle` on keyboard/mouse input needs input that continues (`input_continues`) or his voice."""
        voice_idle = (now - self.last_voice) if self.last_voice else 1e9
        if float(input_idle_sec) > 0.0:
            stamp = now - float(input_idle_sec)
            self.last_input_at = max(self.last_input_at, stamp)
            self._note_input_run(stamp)
        if media_audio is not None and float(media_audio) >= MEDIA_AUDIO_ON:
            self.last_media = max(self.last_media, now)
        idle = min(max(0.0, float(input_idle_sec)), voice_idle)
        if idle < IDLE_SEC:
            new = "present"
        elif idle >= AWAY_SEC and not self.media_on(now):
            new = "away"
        else:
            new = "idle"
        if self.observed and new != self.state and self.state != "present" and self._return_unproven(
                new, now, idle, voice_idle):
            if self.blip_run != self.run_start:
                self.blip_run = self.run_start
                self.blip_note = (f"{self.state}: bir girdi geldi ama sürmedi, dönüş sayılmadı "
                                  f"(yokluk {round((now - self.away_started) / 60.0, 1)} dk sürüyor)")
            new = self.state
        if not self.observed:
            # First reading after start: where things stand, not a change she saw (a restart is not "Eray left").
            self.observed = True
            self.state, self.since = new, now
            if new == "away":
                self.away_started = max(now - idle, self.born)
                self.unseen_start = now - idle < self.born
            return None
        if new == self.state:
            return None
        old = self.state
        if new == "away":
            # Yokluk son girdiden itibaren sayılır (8 dk eşiği beklenmez) — but never from before she was running.
            self.away_started = max(now - idle, self.born)
            self.unseen_start = now - idle < self.born
        if new == "present" and (old == "away" or self.away_started):   # an absence that media made `idle` ends here too
            mins = max(0.0, (now - self.away_started) / 60.0) if self.away_started else 0.0
            self.last_return = {"at": now, "away_minutes": round(mins, 1), "shared": False,
                                "unseen_start": bool(getattr(self, "unseen_start", False))}
            self.away_started = 0.0
            self.unseen_start = False
        self.state, self.since = new, now
        return new

    def note_spoken(self, now: float) -> bool:
        """Lucy'nin sözü Eray'a teslim edildi: dönüşten sonraki ilk söz dönüşü paylaşılmış bilgi yapar. Değiştiyse True."""
        ret = self.last_return
        if not ret or ret.get("shared") or self.state != "present" or now < float(ret.get("at") or 0.0):
            return False
        ret["shared"] = True
        ret["shared_at"] = now   # when her first line after the return went out (her return facts say how long ago)
        return True

    def view(self, now: float) -> dict:
        ret = dict(self.last_return)
        fresh_return = bool(ret) and (now - float(ret.get("at") or 0.0)) <= RETURN_WINDOW_SEC
        return {
            "v": CONTRACT_VERSION,
            "state": self.state,
            "for_sec": round(max(0.0, now - self.since)),
            "away_minutes_so_far": round((now - self.away_started) / 60.0, 1) if self.away_started else 0.0,
            "returned": fresh_return,
            "return_ago_sec": round(now - float(ret.get("at") or now)) if fresh_return else None,
            "last_away_minutes": ret.get("away_minutes") if fresh_return else None,
            "return_shared": bool(fresh_return and ret.get("shared")),   # ek alan (v1 geriye uyumlu)
            "return_shared_ago_sec": (round(now - float(ret.get("shared_at") or now))
                                      if fresh_return and ret.get("shared") else None),   # ek alan
            "return_unseen_start": bool(fresh_return and ret.get("unseen_start")),   # ek alan: başını görmedi
            "away_unseen_start": bool(self.away_started and self.unseen_start),      # ek alan
            "remote": self.remote_latest(now),   # ek alan: Eray şu an telefondan/uzaktan ulaşıyor
            "remote_ago_sec": round(now - self.last_remote) if self.remote_latest(now) else None,
        }


_LOCK = threading.RLock()
_M = PresenceMachine(born=time.time(), observed=False)   # her process: sees from now on


def _enabled() -> bool:
    try:
        from core import config
        return bool(config.get("presence.enabled"))
    except (ImportError, KeyError):
        return True


def input_idle_seconds() -> float:
    """Windows son girdi zamanı (klavye/fare). Windows dışında 0."""
    import sys

    if sys.platform != "win32":
        return 0.0
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)
    except OSError:
        return 0.0


# Lucy's own synthetic input (GUI tools: click / type / key) also resets Windows' last-input clock. Without this her
# own click read as "Eray sat back down" (live 2026-11-26: `away → present (374 dk yoktu)` in the middle of her GUI
# work → autonomy stops, K17 parks her next GUI step). Spans are [start, end] wall-clock; an input stamp inside a span
# (plus a short tail for the OS queue) is hers and does not count as Eray's.
_OWN_SPANS: list[list[float]] = []
_OWN_TAIL_SEC = 1.5
_REAL_INPUT = {"at": 0.0}


class own_input:
    """`with presence.own_input(): <inject clicks/keys>` — the input made inside is Lucy's, not presence evidence."""

    def __enter__(self):
        self._span = [time.time(), float("inf")]
        with _LOCK:
            _OWN_SPANS.append(self._span)
            del _OWN_SPANS[:-32]
        return self

    def __exit__(self, *_exc):
        self._span[1] = time.time()
        return False


def _discount_own(input_idle_sec: float, now: float) -> float:
    """Input idle with Lucy's own input removed (call under `_LOCK`). Unknown real input → the raw value (Eray counts
    as present: the safe side for a shared desk)."""
    idle = max(0.0, float(input_idle_sec))
    stamp = now - idle
    own = any(t0 - 0.3 <= stamp <= t1 + _OWN_TAIL_SEC for t0, t1 in _OWN_SPANS)
    if not own:
        _REAL_INPUT["at"] = max(_REAL_INPUT["at"], stamp)
        return idle
    return (now - _REAL_INPUT["at"]) if _REAL_INPUT["at"] else idle


def observe(input_idle_sec: float, media_audio: float | None = None, now: float | None = None) -> str | None:
    """Algı döngüsünden (initiative.sense) kanıt; geçiş olursa PRESENCE_CHANGED yayınlar. An observer that does not
    measure audio leaves `media_audio` out (None = no reading)."""
    now = time.time() if now is None else now
    with _LOCK:
        input_idle_sec = _discount_own(input_idle_sec, now)
        old = _M.state
        new = _M.observe(now, input_idle_sec, media_audio)
        view = _M.view(now)
        blip, _M.blip_note = _M.blip_note, ""
    if blip:
        try:
            from core.system_log import system_log
            system_log("info", "presence", blip, echo_console=False)
        except ImportError:
            pass
    if new:
        _publish(old, new, view, now)
    return new


def note_voice(now: float | None = None) -> None:
    """Eray konuştu / yazdı: kesin varlık kanıtı."""
    now = time.time() if now is None else now
    with _LOCK:
        _M.note_voice(now)
        old = _M.state
        new = _M.observe(now, 0.0)
        view = _M.view(now)
    if new:
        _publish(old, new, view, now)


def note_remote(text: str = "", now: float | None = None) -> None:
    """Eray wrote/spoke from another device (phone): reachable, not at the PC. No state change."""
    now = time.time() if now is None else now
    with _LOCK:
        _M.note_remote(now)


def note_driver(text: str = "") -> None:
    """A turn from the test driver / test channel: not Eray at the PC, not presence evidence. (Since 6m no typed or HTTP/WS
    text is presence evidence at all, so there is nothing to skip; the call stays for its callers.)"""
    return None


def _on_user_activity(text: str = "", **_p) -> None:
    """6m (F1a): a turn's text is NOT proof that Eray is at the PC. `USER_ACTIVITY` is published for every user turn, and
    typed text can come from HTTP/WS — a local process holding the API token could forge it (`away → present` flipped by a
    command Lucy's own tool posted). Presence rests on what such a process cannot make: real keyboard/mouse input
    (`observe`, `GetLastInputInfo`, Lucy's own synthetic input discounted) and speech through the microphone loop
    (`voice/listener` calls `note_voice` when it has heard words). Kept as a no-op for callers and tests."""
    return None


def note_spoken(now: float | None = None) -> bool:
    """`LUCY_SPOKE` (teslim edilmiş söz): dönüş artık haber değil, bilinen bağlam (L3)."""
    now = time.time() if now is None else now
    with _LOCK:
        return _M.note_spoken(now)


def _publish(old: str, new: str, view: dict, at: float | None = None) -> None:
    """`at`: geçişin anı (dönüş raporu yokluğun penceresini buradan kurar; ek alan, v1 sözleşmesi geriye uyumlu)."""
    try:
        from core.system_log import system_log
        extra = (f" ({view['last_away_minutes']} dk yoktu)"
                 if old == "away" and new == "present" and view.get("returned") else "")
        system_log("info", "presence", f"{old} → {new}{extra}", echo_console=False)
    except ImportError:
        pass
    try:
        from core import bus
        bus.publish(bus.PRESENCE_CHANGED, old=old, new=new, view=view, at=time.time() if at is None else at)
    except (ImportError, AttributeError, ValueError):
        pass


def view(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    with _LOCK:
        return _M.view(now)


def state() -> str:
    with _LOCK:
        return _M.state


def last_sign(now: float | None = None) -> float:
    """The latest sign of Eray the presence authority has seen: keyboard/mouse (Lucy's own input discounted), his voice
    through the microphone, a message from his phone. 0.0 = none yet. The unheard-line check reads this."""
    with _LOCK:
        return max(_M.last_input_at, _M.last_voice, _M.last_remote)


def away_calls_blocked(varlik: str | None = None) -> bool:
    """THE one switch for "no model spend while he is away" (config `presence.away_model_calls`, default off): True when
    presence is `away` (`varlik` = a moment's state, else the live one) and the switch does not allow background calls.
    Every self-initiated call site asks this (the life loop's `yasam`, the acquaintance evaluation `tanima`); calls
    Eray causes (a turn, a poke/invitation, the confirmed return, a due reminder delivered to him) never ask. Presence
    off or the state unknown -> False (nothing here can claim he is away); an unreadable switch -> True (no spend)."""
    if not _enabled():
        return False
    if (state() if varlik is None else str(varlik)) != "away":
        return False
    try:
        from core import config
        return not bool(config.get("presence.away_model_calls"))
    except (ImportError, KeyError, ValueError, TypeError):
        return True


def media_on(now: float | None = None) -> bool:
    """Is media audio playing, by the held evidence (the same reading presence decides from)? Activity
    classification reads this instead of the instantaneous level, so both agree and neither flickers."""
    now = time.time() if now is None else now
    with _LOCK:
        return _M.media_on(now)


def is_away() -> bool:
    """Eray bilgisayarın başında değil mi? (Otorite kapalıysa hayır.) Bildirimler bu durumda bekletilir."""
    return _enabled() and state() == "away"


def remote_reachable(now: float | None = None) -> bool:
    """Eray bilgisayarın başında olmasa da telefondan ulaşılabilir mi (aktif telefon WS veya son temas telefondan)?
    PC özerkliğini (`state() == 'away'`) bozmaz; yalnız öneri/söz/bildirimlerin telefona gitmesine izin verir."""
    with _LOCK:
        if _M.remote_latest(now):
            return True
    try:
        import server
        return bool(server.has_remote_client())
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        return False


def audible_ok() -> tuple[bool, str]:
    """Lucy KENDİLİĞİNDEN sesli konuşabilir mi? Eray yoksa/boştaysa hayır (iç dünya sürer)."""
    if not _enabled():
        return True, ""
    s = state()
    if s == "present":
        return True, ""
    if s == "idle" and _watching():
        # Watching a video is sitting still with the sound on (12-13 critic: after IDLE_SEC of no input the urge to
        # comment was zeroed exactly while they watched together). A sense, not a clock: video on screen + its audio.
        return True, ""
    return False, ("Eray yok" if s == "away" else "Eray bir süredir bilgisayara dokunmuyor")


def _watching(now: float | None = None) -> bool:
    """A video is being watched on this PC right now: media audio by the held evidence AND a media window — the one she
    watches with him (`perception.watch_activity`) or a media-player / video title the activity sense saw with the
    audio (`core.activity.feeders.media.is_playing`; a sense, not her choice — 12-13 rehearsal: without her own `izle`
    the gate stayed shut). Music with no media title is not watching."""
    if not media_on(now):
        return False
    try:
        from perception import watch_activity

        if watch_activity.izlenen() is not None:
            return True
    except Exception:  # noqa: BLE001 — an unreadable sense is "not watching" (the old behaviour)
        _swallowed()
    try:
        from core.activity.feeders import media

        return bool(media.is_playing())
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def voice_reach(now: float | None = None) -> dict:
    """Can her voice reach Eray right now? A FACT for her to weigh BEFORE she decides to speak (2026-11-29, slice 6d:
    she used to pay for a decision to speak and then a clock veto dropped it). `{"yol", "ulasir", "neden"}`: yol is
    "masaustu" (he is at the PC), "masaustu_belki" (no input for a while, may still be near), "telefon" (he reaches
    her from the phone), "yok" (nobody to hear it). Nothing here forbids anything."""
    now = time.time() if now is None else now
    if not _enabled():
        return {"yol": "masaustu", "ulasir": True, "neden": ""}
    v = view(now)
    if v["state"] == "present":
        return {"yol": "masaustu", "ulasir": True, "neden": "başında"}
    if v.get("remote") or remote_reachable(now):
        return {"yol": "telefon", "ulasir": True, "neden": "telefondan ulaşıyor"}
    if v["state"] == "idle":
        return {"yol": "masaustu_belki", "ulasir": True,
                "neden": f"{int(v['for_sec'] // 60) + 3} dakikadır bilgisayara dokunmuyor"}
    return {"yol": "yok", "ulasir": False, "neden": "bilgisayarın başında değil, telefondan da ulaşmıyor"}


def voice_reach_line(now: float | None = None) -> str:
    """The one-sentence fact for her snapshot (see `voice_reach`); "" when presence is off."""
    if not _enabled():
        return ""
    r = voice_reach(now)
    return {"masaustu": "Sesin şu an masaüstünden Eray'a ulaşır (başında).",
            "masaustu_belki": f"Sesin masaüstünde çalar ama Eray'ı bulur mu bilmezsin ({r['neden']}).",
            "telefon": "Eray bilgisayarın başında değil; söylediğin telefonuna gider.",
            "yok": f"Sesin şu an kimseye ulaşmaz ({r['neden']}); söylediğin boş odada kalır."}.get(r["yol"], "")


def prompt_line(now: float | None = None) -> str:
    """Bilinç bloğu satırı: yalnız durum (cümle değil)."""
    if not _enabled():
        return ""
    v = view(now)
    if v.get("remote") and v["state"] != "present":
        ago = int(v.get("remote_ago_sec") or 0)
        when = "az önce" if ago < 90 else f"{ago // 60} dk önce"
        mins = v["away_minutes_so_far"] if v["state"] == "away" else int(v["for_sec"] // 60) + 3
        return (f"- Eray bilgisayarın başında değil (yaklaşık {mins:.0f} dk); uzakta, sana "
                f"telefondan yazıyor (son mesajı {when}). Bilgisayar ve masaüstü şu an sende; cevabın telefonuna gider.")
    if v["state"] == "away":
        if v.get("away_unseen_start"):
            return ("- Eray şu an bilgisayarın başında değil; sen açıldığından beri hiç dokunmadı (öncesini "
                    "göremedin).")
        return f"- Eray şu an bilgisayarın başında değil (yaklaşık {v['away_minutes_so_far']:.0f} dk)."
    if v["state"] == "idle":
        return f"- Eray {int(v['for_sec'] // 60) + 3} dakikadır bilgisayara dokunmuyor (orada olabilir de)."
    if v["returned"]:
        ago = int(v["return_ago_sec"] or 0)
        when = "az önce" if ago < 90 else f"{ago // 60} dk önce"
        if v.get("return_shared"):   # she has spoken since he came back (the return facts carry when)
            said = int(v.get("return_shared_ago_sec") or 0)
            said_when = "az önce" if said < 90 else f"{said // 60} dk önce"
            return (f"- Eray yaklaşık {v['last_away_minutes']:.0f} dk bilgisayarın başında yoktu; {when} döndü ve "
                    f"döndükten sonraki ilk sözünü {said_when} söyledin.")
        if v.get("return_unseen_start"):
            return (f"- Eray {when} bilgisayara döndü; sen açıldığından beri ({v['last_away_minutes']:.0f} dk) "
                    "başında değildi, öncesini göremedin.")
        return f"- Eray yaklaşık {v['last_away_minutes']:.0f} dk bilgisayarın başında yoktu; {when} döndü."
    return ""


def reset_for_tests() -> None:
    global _M
    with _LOCK:
        _M = PresenceMachine()
        _OWN_SPANS.clear()
        _REAL_INPUT["at"] = 0.0


try:
    from core import bus as _bus

    _bus.subscribe(_bus.LUCY_SPOKE, lambda **_p: note_spoken(), module="presence")
except (ImportError, AttributeError, ValueError):
    pass

try:   # yokluk günlüğü PRESENCE_CHANGED / LUCY_SPOKE'a abone olsun (yalnız olay; karar absence'te)
    from core.presence import absence as _absence  # noqa: F401,E402
except ImportError:
    pass
