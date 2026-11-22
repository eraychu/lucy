"""Varlık (Presence) otoritesi — "Eray burada mı, ne zamandır yok, yeni mi döndü?" (ADR-032).

Vizyon §4 "kullanıcı ne yapıyor, ne bekliyor" ve §7 "bildirim sistemi gibi davranmaz; sessizlik istediğini
fark eder". Önceden bu bilgi `core/mind/initiative.py` içinde dağınık bir boşta sezgisiydi; Lucy Eray
PC'den kalkınca da sesli söyleniyordu (canlı test 2026-11-18).

Tek yazar bu modül. Kanıtlar:
- giriş aygıtı (`GetLastInputInfo`: klavye/fare),
- Eray'ın sesi / Lucy'ye sözü (`USER_ACTIVITY`),
- sistem sesi (medya çalıyorsa ve girdi yoksa "izliyor olabilir" → `idle`, `away` DEĞİL).

Durumlar: `present` (etkin) · `idle` (≥3 dk girdi yok) · `away` (≥8 dk girdi, ses ve medya yok).
Dönüş: `away` → `present` geçişi `last_return = {at, away_minutes}` yazar; snapshot dönüşten sonra
`RETURN_WINDOW_SEC` boyunca "yeni döndü" der. Lucy bunu kendi cümlesiyle (isterse) fark eder; kod cümle
yazmaz (ADR-010).
Paylaşıldı (L3, live-1: 311 dk yokluk 8 cevabın 3'ünde yeniden duyuruldu): dönüşten sonra Lucy'nin ilk teslim edilen sözü
(`LUCY_SPOKE`) dönüşü `shared` yapar; satır bilgiyi korur (Eray sorarsa) ama artık haber olarak sunmaz. Bu bir durumdur
(sayaç/saat değil, ADR-044); yeni bir yokluk-dönüş yeniden haberdir.

Saf makine (`PresenceMachine`) + modül tekili. `PRESENCE_CHANGED` sürümlü olay (v1) yayınlar.
Bayrak: `presence.enabled` (kapalıyken kendiliğinden konuşma kısıtı uygulanmaz; eski davranış).
Dönüş raporu (Adım 4 S4.4): `core/presence/absence` bu olaya abonedir; varlık yalnız olayı yayınlar, yokluk günlüğünün
kararı oradadır (bu modül onu yalnız aboneliği kurulsun diye yükler).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

IDLE_SEC = 180.0
AWAY_SEC = 480.0
VOICE_RECENT_SEC = 120.0
RETURN_WINDOW_SEC = 600.0
MEDIA_AUDIO_ON = 0.004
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

    def note_voice(self, now: float) -> None:
        self.last_voice = now

    def observe(self, now: float, input_idle_sec: float, media_audio: float = 0.0) -> str | None:
        """Yeni kanıtla durumu güncelle; geçiş olduysa yeni durumu döndür."""
        voice_idle = (now - self.last_voice) if self.last_voice else 1e9
        idle = min(max(0.0, float(input_idle_sec)), voice_idle)
        if idle < IDLE_SEC:
            new = "present"
        elif idle >= AWAY_SEC and float(media_audio) < MEDIA_AUDIO_ON:
            new = "away"
        else:
            new = "idle"
        if new == self.state:
            return None
        old = self.state
        if new == "away":
            # Yokluk son girdiden itibaren sayılır (8 dk eşiği beklenmez).
            self.away_started = now - idle
        if old == "away" and new == "present":
            mins = max(0.0, (now - self.away_started) / 60.0) if self.away_started else 0.0
            self.last_return = {"at": now, "away_minutes": round(mins, 1), "shared": False}
            self.away_started = 0.0
        self.state, self.since = new, now
        return new

    def note_spoken(self, now: float) -> bool:
        """Lucy'nin sözü Eray'a teslim edildi: dönüşten sonraki ilk söz dönüşü paylaşılmış bilgi yapar. Değiştiyse True."""
        ret = self.last_return
        if not ret or ret.get("shared") or self.state != "present" or now < float(ret.get("at") or 0.0):
            return False
        ret["shared"] = True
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
        }


_LOCK = threading.RLock()
_M = PresenceMachine()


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


def observe(input_idle_sec: float, media_audio: float = 0.0, now: float | None = None) -> str | None:
    """Algı döngüsünden (initiative.sense) kanıt; geçiş olursa PRESENCE_CHANGED yayınlar."""
    now = time.time() if now is None else now
    with _LOCK:
        old = _M.state
        new = _M.observe(now, input_idle_sec, media_audio)
        view = _M.view(now)
    if new:
        _publish(old, new, view, now)
    return new


def note_voice(now: float | None = None) -> None:
    """Eray konuştu / yazdı: kesin varlık kanıtı."""
    now = time.time() if now is None else now
    with _LOCK:
        _M.note_voice(now)
        old = _M.state
        new = _M.observe(now, 0.0, 0.0)
        view = _M.view(now)
    if new:
        _publish(old, new, view, now)


def note_spoken(now: float | None = None) -> bool:
    """`LUCY_SPOKE` (teslim edilmiş söz): dönüş artık haber değil, bilinen bağlam (L3)."""
    now = time.time() if now is None else now
    with _LOCK:
        return _M.note_spoken(now)


def _publish(old: str, new: str, view: dict, at: float | None = None) -> None:
    """`at`: geçişin anı (dönüş raporu yokluğun penceresini buradan kurar; ek alan, v1 sözleşmesi geriye uyumlu)."""
    try:
        from core.system_log import system_log
        extra = f" ({view['last_away_minutes']} dk yoktu)" if new == "present" and view.get("returned") else ""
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


def is_away() -> bool:
    """Eray bilgisayarın başında değil mi? (Otorite kapalıysa hayır.) Bildirimler bu durumda bekletilir."""
    return _enabled() and state() == "away"


def audible_ok() -> tuple[bool, str]:
    """Lucy KENDİLİĞİNDEN sesli konuşabilir mi? Eray yoksa/boştaysa hayır (iç dünya sürer)."""
    if not _enabled():
        return True, ""
    s = state()
    if s == "present":
        return True, ""
    return False, ("Eray yok" if s == "away" else "Eray bir süredir bilgisayara dokunmuyor")


def prompt_line(now: float | None = None) -> str:
    """Bilinç bloğu satırı: yalnız durum (cümle değil)."""
    if not _enabled():
        return ""
    v = view(now)
    if v["state"] == "away":
        return f"- Eray şu an bilgisayarın başında değil (yaklaşık {v['away_minutes_so_far']:.0f} dk)."
    if v["state"] == "idle":
        return f"- Eray {int(v['for_sec'] // 60) + 3} dakikadır bilgisayara dokunmuyor (orada olabilir de)."
    if v["returned"]:
        ago = int(v["return_ago_sec"] or 0)
        when = "az önce" if ago < 90 else f"{ago // 60} dk önce"
        if v.get("return_shared"):   # dönüşten sonra konuştunuz: bilinen bağlam, haber değil (L3)
            return (f"- Eray'ın yaklaşık {v['last_away_minutes']:.0f} dk yokluğu ({when} döndü) artık ikinizin de "
                    "bildiği geçmiş bir konu; yeniden haber gibi açma, Eray sorarsa ya da konu oraya gelirse konuş.")
        return (f"- Eray yaklaşık {v['last_away_minutes']:.0f} dk bilgisayarın başında yoktu; {when} döndü. "
                "(Fark ettiysen kendi sözünle, istersen değin; zorunlu değil.)")
    return ""


def reset_for_tests() -> None:
    global _M
    with _LOCK:
        _M = PresenceMachine()


try:
    from core import bus as _bus

    _bus.subscribe(_bus.USER_ACTIVITY, lambda **_p: note_voice(), module="presence")
    _bus.subscribe(_bus.LUCY_SPOKE, lambda **_p: note_spoken(), module="presence")
except (ImportError, AttributeError, ValueError):
    pass

try:   # yokluk günlüğü PRESENCE_CHANGED / LUCY_SPOKE'a abone olsun (yalnız olay; karar absence'te)
    from core.presence import absence as _absence  # noqa: F401,E402
except ImportError:
    pass
