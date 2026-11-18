"""İnisiyatif motoru — Lucy'nin KENDİLİĞİNDEN davranışlarının tek karar yeri.

Katı bir "sessiz mod" yok. Lucy, kullanıcının o an ne yaptığına (etkinlik), kendi
sıkılmasına ve kullanıcının ricasına bakarak kendisi karar verir:

  * kıpırdanma / jest   — en serbest; izlerken bile yerinde hafif olabilir
  * ekranda gezinme     — yalnız kullanıcı meşgul değilken ve Lucy sıkılmışken
  * iç ses / ekran yorumu — izlerken yalnız uygun anda ve rica yoksa
  * kullanıcıya laf atma — yalnız çok sıkılmışken VE bölünebilir bir anda

Rastgele ya da sabit aralıklı zamanlayıcı YOK: `tick()` yalnız durumu yoklar; davranış
ancak bir TETİK olduğunda (etkinlik değişti, video bitti, kullanıcı boşa düştü,
sohbet bitti, sıkılma bir eşiği geçti) ve koşullar uygunsa olur.

"Sus" ricası bayrak değil, bağlama bağlı yumuşak kısıtlamadır (`restrain`): aynı
etkinlik sürdükçe güçlü kalır, etkinlik değişince/zamanla çözülür, "konuşsana" ile
anında kalkar. Dokunma gibi kullanıcının başlattığı tepkiler bu motora tabi değildir.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

# ---------------------------------------------------------------- etkinlik
# Sıra önemlidir: ilk eşleşen kazanır. Kurallar tek yerde; yeni uygulama = bir satır.
ACTIVITY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("görüşme", re.compile(r"zoom|microsoft teams|\bteams\b|google meet|meet\.google|skype|webex|"
                           r"discord.*(?:arama|call|voice|ses)", re.I)),
    ("izliyor", re.compile(r"youtube|netflix|prime video|disney\+|twitch|vlc|mpc-hc|media player|"
                           r"\bfilm\b|\bdizi\b|anime|blutv|exxen|mubi|crunchyroll|tabii|gain", re.I)),
    ("odaklı_iş", re.compile(r"visual studio|vs ?code|\.py\b|pycharm|intellij|\bword\b|excel|powerpoint|"
                             r"notion|obsidian|figma|blender|unity|unreal|photoshop|premiere|cursor", re.I)),
    ("geziniyor", re.compile(r"chrome|edge|firefox|opera|brave|explorer|dosya gezgini", re.I)),
]
GAME_RE = re.compile(
    r"valorant|league of legends|counter-strike|\bcs2\b|dota ?2|minecraft|fortnite|roblox|"
    r"grand theft auto|\bgta\b|genshin|apex legends|overwatch|elden ring|rocket league|pubg|"
    r"call of duty|warzone|rainbow six|ea sports fc|\bfifa\b|euro truck|the sims|terraria|"
    r"hollow knight|cyberpunk 2077|red dead|baldur's gate|steam big picture", re.I)
# Kullanıcının bu etkinlikte bölünebilirliği (0 = asla, 1 = tamamen serbest).
INTERRUPTIBILITY = {
    "görüşme": 0.0, "oyun": 0.1, "izliyor": 0.3, "odaklı_iş": 0.35,
    "diğer": 0.6, "geziniyor": 0.7, "lucy_ile": 0.9, "boşta": 1.0,
}
OWN_WINDOW_RE = re.compile(r"jarvis 3d|lucy|jarvis vrm", re.I)

IDLE_SEC = 180.0            # bu kadar girdi yoksa "boşta"
CHAT_RECENT_SEC = 90.0      # son sohbetten bu kadar süre "lucy_ile"
AUDIO_ON = 0.004            # sistem sesi çalıyor eşiği

# ---------------------------------------------------------------- iç durum
BOREDOM_TAU_SEC = 15 * 60   # sıkılma ~15 dk etkileşimsizlikte %63
RESTRAINT_TAU_SAME = 45 * 60    # rica, aynı etkinlik sürerken yavaş çözülür
RESTRAINT_TAU_OTHER = 5 * 60    # etkinlik değişince hızlı çözülür
BOREDOM_BANDS = (0.4, 0.6, 0.8)

# Davranış başına gereken (istek × izin) puanı.
SPEECH_NEED = {"watch": 0.18, "inner_monologue": 0.30, "jealousy": 0.30, "callout": 0.45}

_LOCK = threading.RLock()


@dataclass
class Context:
    activity: str = "diğer"
    title: str = ""
    idle_sec: float = 0.0
    audio: float = 0.0
    fullscreen: bool = False
    since_chat: float = 1e9


@dataclass
class _State:
    last_engagement: float = field(default_factory=time.time)
    last_chat: float = 0.0
    restraint: dict = field(default_factory=dict)   # {level, activity, at}
    prev_activity: str = ""
    prev_idle_flag: bool = False
    prev_chat_flag: bool = False
    boredom_band: int = 0
    last_ctx: Context = field(default_factory=Context)
    decisions: list = field(default_factory=list)
    callbacks: dict = field(default_factory=dict)  # speak / roam / fidget
    interest: tuple = ()   # (zaman, skor, nedenler) — Omni-Watch'tan son ilginç an
    loaded: bool = False


_S = _State()


# ---------------------------------------------------------------- algı
def _idle_seconds() -> float:
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)
    except Exception:
        return 0.0


def _foreground() -> tuple[str, bool]:
    """(başlık, tam ekran mı)."""
    title, full = "", False
    try:
        from tools.window_state import foreground_title

        title = foreground_title() or ""
    except Exception:
        _swallowed()
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            u = ctypes.windll.user32
            hwnd = u.GetForegroundWindow()
            r = wintypes.RECT()
            if hwnd and u.GetWindowRect(hwnd, ctypes.byref(r)):

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(mi)
                mon = u.MonitorFromWindow(hwnd, 2)
                if mon and u.GetMonitorInfoW(mon, ctypes.byref(mi)):
                    m = mi.rcMonitor
                    full = (r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom)
        except Exception:
            _swallowed()
    return title, full


def _audio_level() -> float:
    try:
        from perception.audio_ring import RING

        if RING.seconds() > 0:
            return float(RING.level_fast)  # yumuşatılmış (anlık tek örnek yerine)
    except Exception:
        _swallowed()
    try:
        from tools import video

        for rec in (video._auto.get("recorder"), video._state.get("recorder")):
            if rec is not None:
                return float(getattr(rec, "level", 0.0) or 0.0)
    except Exception:
        _swallowed()
    return 0.0


def classify(title: str, idle_sec: float, audio: float, fullscreen: bool, since_chat: float) -> str:
    """Saf sınıflandırma (test edilebilir).

    Medya penceresinde ses çalıyorsa "izliyor" son sohbetin ÖNÜNDEDİR (Eray video açıp Lucy'ye "ne
    yapıyorsun?" dediğinde eskiden "lucy_ile" çıkıyordu → video görünmüyordu).
    """
    if since_chat < CHAT_RECENT_SEC:
        if ACTIVITY_PATTERNS[1][1].search(title) and audio >= AUDIO_ON:
            return "izliyor"
        return "lucy_ile"
    for name, rx in ACTIVITY_PATTERNS[:1]:  # görüşme her şeyden önce
        if rx.search(title):
            return name
    media = ACTIVITY_PATTERNS[1][1].search(title)
    # Medya başlığı oyun adından ÖNCE: "GTA 6 – YouTube" bir oyun değil, video (canlı test 3, 2026-11-18:
    # Lucy Eray'ı oyunda sanıp sustu, sahneyi göremedi).
    if media and not fullscreen:
        return "izliyor"
    # Bilinen oyunlar: oyunların neredeyse hepsi ses çıkarır; aşağıdaki "tam ekran + ses = izliyor"
    # kuralı onları yanlışlıkla izliyor (bölünebilirlik 0.3) sayıyordu (eval: activity suite).
    if GAME_RE.search(title) and not media:
        return "oyun"
    if media or (fullscreen and audio >= AUDIO_ON and not ACTIVITY_PATTERNS[2][1].search(title)):
        return "izliyor"
    if fullscreen and not media:
        return "oyun"
    if idle_sec >= IDLE_SEC and audio < AUDIO_ON:
        return "boşta"
    for name, rx in ACTIVITY_PATTERNS[2:]:
        if rx.search(title):
            return name
    return "diğer"


def sense() -> Context:
    title, full = _foreground()
    with _LOCK:
        prev = _S.last_ctx
        since_chat = time.time() - _S.last_chat if _S.last_chat else 1e9
    if OWN_WINDOW_RE.search(title or ""):
        # Lucy'nin kendi penceresi önde: kullanıcının etkinliği değişmedi say.
        title, full = prev.title, prev.fullscreen
    idle, audio = _idle_seconds(), _audio_level()
    try:
        from core import presence

        presence.observe(idle, audio)   # varlığın tek yazarı core/presence (ADR-032)
    except ImportError:
        _swallowed()
    ctx = Context(classify(title, idle, audio, full, since_chat), title[:120], idle, audio, full, since_chat)
    with _LOCK:
        _S.last_ctx = ctx
    return ctx


# ---------------------------------------------------------------- iç durum
def _energy() -> float:
    try:
        from soul import mood

        return float((mood.emotion_axes() or {}).get("energy", 0.7))
    except Exception:
        return 0.7


def boredom(now: float | None = None) -> float:
    now = now or time.time()
    with _LOCK:
        elapsed = max(0.0, now - _S.last_engagement)
    tau = BOREDOM_TAU_SEC * (1.3 - 0.6 * max(0.0, min(1.0, _energy())))  # enerjik → daha çabuk sıkılır
    return 1.0 - math.exp(-elapsed / max(60.0, tau))


def engaged(weight: float = 1.0) -> None:
    """Bir şey Lucy'yi meşgul etti (sohbet, dokunma, ilginç sahne). weight<1 kısmi."""
    now = time.time()
    with _LOCK:
        w = max(0.0, min(1.0, float(weight)))
        _S.last_engagement = now - (now - _S.last_engagement) * (1.0 - w)
        _S.boredom_band = sum(1 for b in BOREDOM_BANDS if boredom(now) >= b)


def note_user_chat() -> None:
    with _LOCK:
        _S.last_chat = time.time()
    engaged(1.0)


# ---------------------------------------------------------------- rica (yumuşak kısıtlama)
def _load_restraint() -> None:
    with _LOCK:
        if _S.loaded:
            return
        _S.loaded = True
    try:
        from core import state_manager

        r = (state_manager.get() or {}).get("restraint") or {}
        if r.get("level"):
            with _LOCK:
                _S.restraint = dict(r)
    except Exception:
        _swallowed()


def _persist_restraint() -> None:
    try:
        from core import state_manager

        state_manager.set_restraint(dict(_S.restraint))
    except Exception:
        _swallowed()


def restrain(level: float = 0.9, reason: str = "") -> dict:
    """Kullanıcı "sus/yorum yapma" dedi: o anki etkinliğe bağlı kısıtlama."""
    _load_restraint()
    ctx = sense()
    with _LOCK:
        _S.restraint = {"level": max(0.0, min(1.0, float(level))), "activity": ctx.activity,
                        "at": time.time(), "reason": str(reason or "")[:80]}
    _persist_restraint()
    _decide_log("rica", f"kısıtlama {level:.2f} ({ctx.activity}) {reason}")
    return dict(_S.restraint)


def release(reason: str = "") -> None:
    """Kullanıcı "konuşsana/artık konuşabilirsin" dedi: kısıtlama anında kalkar."""
    _load_restraint()
    with _LOCK:
        _S.restraint = {}
    _persist_restraint()
    engaged(0.5)
    _decide_log("rica", f"kısıtlama kalktı {reason}")


def restraint_level(activity: str, now: float | None = None) -> float:
    _load_restraint()
    now = now or time.time()
    with _LOCK:
        r = dict(_S.restraint)
    if not r.get("level"):
        return 0.0
    same = r.get("activity") in ("*", activity)
    tau = RESTRAINT_TAU_SAME if same else RESTRAINT_TAU_OTHER
    lvl = float(r["level"]) * math.exp(-max(0.0, now - float(r.get("at") or now)) / tau)
    if not same:
        lvl *= 0.4  # etkinlik değişti (ör. video bitti): rica büyük ölçüde geçerliliğini yitirir
    return lvl if lvl >= 0.05 else 0.0


# ---------------------------------------------------------------- kararlar
def _decide_log(kind: str, text: str) -> None:
    entry = {"ts": time.time(), "kind": kind, "text": text}
    with _LOCK:
        _S.decisions.append(entry)
        del _S.decisions[:-40]
    try:
        from core.system_log import system_log

        system_log("info", "initiative", f"{kind}: {text}", echo_console=False)
    except Exception:
        _swallowed()


def _speech_desire(intent: str, b: float) -> float:
    if intent == "watch":
        return 0.7  # watch_react zaten "ilginç sahne" süzgecinden geçti
    if intent == "jealousy":
        return 0.8
    if intent == "callout":
        return b
    try:
        from soul import mood

        playful = float((mood.emotion_axes() or {}).get("playful", 0.0))
    except Exception:
        playful = 0.0
    return max(b, 0.6 * playful)


def allows_speech(intent: str, ctx: Context | None = None) -> tuple[bool, str]:
    """Lucy şu an KENDİLİĞİNDEN konuşabilir mi? (bool, neden)."""
    ctx = ctx or sense()
    # Eray yoksa / bir süredir bilgisayara dokunmuyorsa Lucy kendiliğinden SESLİ konuşmaz (vizyon §7:
    # bildirim sistemi gibi davranmaz). İç dünyası sürer; dönüşte bunu kendisi fark eder.
    from core import presence

    here, why_not = presence.audible_ok()
    if not here:
        return False, f"susar: {why_not}"
    if ctx.activity in ("görüşme", "oyun"):
        return False, f"kullanıcı {ctx.activity}"
    r = restraint_level(ctx.activity)
    allowance = INTERRUPTIBILITY.get(ctx.activity, 0.6) * (1.0 - r)
    b = boredom()
    score = _speech_desire(intent, b) * allowance
    need = SPEECH_NEED.get(intent, 0.3)
    ok = score >= need
    why = (f"{'konuşur' if ok else 'susar'}: {ctx.activity} | rica {r:.2f} | sıkılma {b:.2f} | "
           f"puan {score:.2f}/{need:.2f}")
    return ok, why


def allows_motion(kind: str, ctx: Context | None = None) -> tuple[bool, str]:
    """kind: 'fidget' (yerinde kıpırdanma/jest) | 'roam' (ekranda gezinme)."""
    ctx = ctx or sense()
    r = restraint_level(ctx.activity)
    b = boredom()
    if ctx.activity == "görüşme":
        return False, "kullanıcı görüşmede"
    if kind == "fidget":
        ok = b >= 0.25 and r < 0.95
        return ok, f"kıpırdanma {'evet' if ok else 'hayır'}: sıkılma {b:.2f} rica {r:.2f}"
    try:
        from core import state_manager

        if not state_manager.can("roam"):
            return False, "gezinme kapalı (kullanıcı 'yerinde dur' dedi)"
    except Exception:
        _swallowed()
    ok = ctx.activity in ("boşta", "geziniyor", "diğer", "lucy_ile") and b >= 0.35 and r < 0.5
    return ok, f"gezinme {'evet' if ok else 'hayır'}: {ctx.activity} sıkılma {b:.2f} rica {r:.2f}"


def register(**callbacks: Callable[..., object]) -> None:
    """speak(intent, extra) / roam() / fidget() — davranışı uygulayan modüller kaydolur."""
    with _LOCK:
        _S.callbacks.update({k: v for k, v in callbacks.items() if callable(v)})


def _call(name: str, *args) -> bool:
    with _LOCK:
        fn = _S.callbacks.get(name)
    if fn is None:
        return False
    try:
        return bool(fn(*args))
    except Exception:
        return False


def _triggers(ctx: Context) -> list[str]:
    out = []
    with _LOCK:
        if _S.prev_activity and ctx.activity != _S.prev_activity:
            out.append(f"etkinlik {_S.prev_activity}→{ctx.activity}")
        _S.prev_activity = ctx.activity
        idle_flag = ctx.idle_sec >= IDLE_SEC
        if idle_flag and not _S.prev_idle_flag:
            out.append("kullanıcı boşa düştü")
        _S.prev_idle_flag = idle_flag
        chat_flag = ctx.since_chat < CHAT_RECENT_SEC
        if _S.prev_chat_flag and not chat_flag:
            out.append("sohbet bitti")
        _S.prev_chat_flag = chat_flag
        if _S.interest and time.time() - _S.interest[0] < 6.0:
            out.append(f"ilginç an ({_S.interest[1]:.2f})")
            _S.interest = ()
        band = sum(1 for th in BOREDOM_BANDS if boredom() >= th)
        if band > _S.boredom_band:
            out.append(f"sıkılma eşiği {BOREDOM_BANDS[band - 1]:.1f}")
        _S.boredom_band = band
    return out


def tick() -> str:
    """Durumu yokla; yalnız tetik varsa ve uygunsa bir davranış seç. Seçilen davranışı döndürür."""
    ctx = sense()
    trig = _triggers(ctx)
    if not trig:
        return ""
    why = ", ".join(trig)
    b = boredom()
    activity_hint = f"Eray şu an: {ctx.activity}" + (f" ({ctx.title[:50]})" if ctx.title else "")
    if all(t.startswith("ilginç an") for t in trig):
        # Ekrandaki ilginç anın SÖZÜ dikkat modülünde (kolaj → watch_react); burada yalnız beden tepkisi,
        # yoksa aynı an için iki kez konuşulur.
        ok, r3 = allows_motion("fidget", ctx)
        if ok and _call("fidget"):
            _decide_log("ekrana tepki", f"{why} | {r3}")
            return "fidget"
        return ""
    # Çok sıkıldıysa ve uygun anda: doğrudan laf at.
    if b >= 0.6:
        ok, r = allows_speech("callout", ctx)
        if ok and _call("speak", "callout", activity_hint):
            _decide_log("laf attı", f"{why} | {r}")
            engaged(0.6)
            return "callout"
    ok, r = allows_speech("inner_monologue", ctx)
    if ok and _call("speak", "inner_monologue", activity_hint):
        _decide_log("iç ses", f"{why} | {r}")
        engaged(0.4)
        return "inner_monologue"
    ok, r2 = allows_motion("roam", ctx)
    if ok and _call("roam"):
        _decide_log("gezindi", f"{why} | {r2}")
        engaged(0.25)
        return "roam"
    ok, r3 = allows_motion("fidget", ctx)
    if ok and _call("fidget"):
        _decide_log("kıpırdandı", f"{why} | {r3}")
        engaged(0.15)
        return "fidget"
    _decide_log("sakin kaldı", f"{why} | {r}")
    return ""


def describe() -> dict:
    """Bilinç bloğu / debugPanel için özet."""
    ctx = _S.last_ctx
    r = restraint_level(ctx.activity)
    return {"activity": ctx.activity, "title": ctx.title, "boredom": round(boredom(), 2),
            "restraint": round(r, 2), "idle_sec": round(ctx.idle_sec), "audio": round(ctx.audio, 4),
            "decisions": list(_S.decisions[-8:])}


def prompt_line() -> str:
    d = describe()
    parts = [f"- Eray şu an: {d['activity']}" + (f" ({d['title'][:60]})" if d["title"] else "")]
    from core import presence

    pl = presence.prompt_line()
    if pl:
        parts.append(pl)
    try:
        from perception import omni_watch, attention

        title, dwell = omni_watch.title_dwell()
        if title and dwell >= 120:
            parts.append(f"- {int(dwell // 60)} dakikadır aynı pencerede ({title[:50]})")
        last = attention.status().get("last_result") or ""
        if last and not last.startswith(("0", "1")):
            parts.append(f"- Ekranda az önce dikkatini çeken an: {last.split(': ', 1)[-1][:100]}")
    except Exception:
        _swallowed()
    if d["restraint"] >= 0.3:
        parts.append(f"- Eray senden şimdilik sessiz kalmanı rica etti (kısıtlama {d['restraint']:.1f}); "
                     "o sormadıkça araya girme, kısa ve sakin ol.")
    b = float(d["boredom"])
    if b >= 0.4:
        # Sayı değil his (ADR-031): model "0.4" görüp sebep uydurmasın.
        parts.append("- " + ("Epey sıkıldın" if b >= 0.7 else "Biraz sıkılmaya başladın")
                     + " (bir süredir seninle ilgilenen olmadı).")
    return "\n".join(parts)


def note_interest(score: float, reasons=()) -> None:
    """Omni-Watch ilginç bir an yakaladı: bir sonraki tick'te tetik olur, sıkılma biraz düşer."""
    with _LOCK:
        _S.interest = (time.time(), float(score), tuple(reasons))
    engaged(0.3)


def reset_for_tests() -> None:
    global _S
    with _LOCK:
        _S = _State()
        _S.loaded = True
    from core import presence

    presence.reset_for_tests()


# Sohbet olayını dinle: kullanıcı konuşunca "lucy_ile" + sıkılma sıfırlanır.
try:
    from core import bus as _bus

    _bus.subscribe(_bus.USER_ACTIVITY, lambda **_p: note_user_chat(), module="initiative")
    _bus.subscribe(_bus.PHYSICAL_CONTACT, lambda **_p: engaged(0.7), module="initiative")
except Exception:
    _swallowed()
