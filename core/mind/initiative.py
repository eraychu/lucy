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

"Sus" bir RİCADIR (ADR-044): `core/mind/rapport` tutar, Lucy kabul ettiği bir söz olarak; durumu bitince (başka
video, başka iş, gün dönünce) ya da "konuşabilirsin" ile biter. Sönme süresi sabiti yoktur. Eray'ın "daha çok yorum
yap" gibi ricaları da aynı yerden gelir (`rapport.tilt`). Dokunma gibi kullanıcının başlattığı tepkiler bu motora
tabi değildir.

Dürtü motoru (Adım 3, bayrak `canlilik.v1`): kendiliğinden söz `core/mind/urges` zemininden geçer. Zemin Eray'da ya da
Lucy'de iken hiçbir niyet konuşamaz; VoiceGate zemini atomik talep eder (`claim_floor`) ve sözden hemen önce yeniden
denetler. Söz, kanalın dürtüsü ateşlenince doğar: `p = 1 - exp(-k · düzey · alıcılık · dt)`; alıcılık (`receptivity`)
Eray'ın dikkat olasılığıdır (varlık, etkinlik, son etkileşim, rica eğimi, konuşma yorgunluğu). Bu modül dürtülerin
olay girişlerini yazar (ilginç an → yorum, sıkılma → seslenme). Bayrak kapalıyken eski puan yolu aynen çalışır.

Beden (CT1 B9): bayrak açıkken gezinme tetiğe ve Eray'ın yokluğuna bağlı değildir; `hareket` dürtüsü (sessiz kanal,
zemine tabi değil) her tick beslenir ve `body_receptivity` ile yuvarlanır (`core/mind/body_urge`); yer kabukta
(`body/destinations`). Yukarıdaki "gezinme yalnız ... sıkılmışken" maddesi yalnız eski yolu anlatır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
import random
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

IDLE_SEC = 180.0            # bu kadar girdi yoksa "boşta"
CHAT_RECENT_SEC = 90.0      # son sohbetten bu kadar süre "lucy_ile"
# Lucy'yle konuşmak ya da bilgisayardan uzaklaşmak Eray'ın işi değildir (rica çapası; core/mind/rapport).
WORK_TRANSPARENT = ("lucy_ile", "boşta")
AUDIO_ON = 0.004            # sistem sesi çalıyor eşiği

# ---------------------------------------------------------------- iç durum
# ESKİ YOL SABİTLERİ (bayrak kapalı). Bayrak `canlilik.v1` açıkken sıkılmanın hızı, eşikleri ve sözün sıkılmayı ne
# kadar giderdiği persona `ic_dunya.sikilma`'dan gelir (tek yer, günlük kaymalı; `_boredom_params`).
BOREDOM_TAU_SEC = 15 * 60   # sıkılma ~15 dk etkileşimsizlikte %63
BOREDOM_BANDS = (0.4, 0.6, 0.8)

# Davranış başına gereken (istek × izin) puanı.
SPEECH_NEED = {"watch": 0.18, "inner_monologue": 0.30, "jealousy": 0.30, "callout": 0.45}
# Kendiliğinden söz türü → ricadaki davranış (core/mind/rapport; ADR-044).
_RICA_DAVRANIS = {"watch": "yorum", "inner_monologue": "ic_ses", "callout": "seslenme", "jealousy": "konusma",
                  "narration": "anlatim", "proposal": "konusma"}
# Kendiliğinden söz türü → dürtü kanalı (core/mind/urges; Adım 3).
_KANAL = {"watch": "yorum", "inner_monologue": "ic_ses", "callout": "seslenme", "jealousy": "kiskanclik",
          "narration": "anlatim", "proposal": "oneri"}
# Kaynağı dürtü motoruna bağlanmış kanallar: bunlarda söz `urges.should_fire` ile doğar. Kaynakları: sıkılma →
# seslenme (tick), sahne / ilginç an / Ekran Durumu olayı → yorum (watch_react, Omni), düşünce → iç ses
# (inner_monologue → private_voice), anlatım kipi + ekran değişimi → anlatım (narration), ilişki → kıskançlık (CT1 B2:
# Eray Lucy'nin işini başkasına yaptırıyor ya da rakip YZ öndeyken seslenmesini yanıtsız bırakıyor →
# soul/jealousy_guard; rakip penceresi yalnız bağlam), Lucy'nin istekleri → öneri
# (core/mind/will: doğan istek bir kez, yaşayan en güçlü istek tick'te sürekli). Hepsi motorda; beslenmeyen bir kanal
# buraya eklenirse Lucy o türde tamamen susar.
_DURTU_KANALLARI = frozenset({"seslenme", "yorum", "ic_ses", "anlatim", "kiskanclik", "oneri"})

_LOCK = threading.RLock()
# Hazır dürtünün alıcılık düşüşüyle yeniden tartılması için zar (testte tohumlanır).
_RNG = random.Random()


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
    work_activity: str = ""     # son sohbet-dışı / boşta-dışı etkinlik (sohbet sırasındaki ricanın çapası)
    prev_idle_flag: bool = False
    prev_chat_flag: bool = False
    boredom_band: int = 0
    last_ctx: Context = field(default_factory=Context)
    decisions: list = field(default_factory=list)
    callbacks: dict = field(default_factory=dict)  # speak / roam / fidget
    interest: tuple = ()   # (zaman, skor, nedenler) — Omni-Watch'tan son ilginç an
    loaded: bool = False
    rolled: dict = field(default_factory=dict)   # kanal → son ateşleme denemesi (dt'nin başı)
    ready: dict = field(default_factory=dict)    # kanal → (ateşlendiği an, o anki alıcılık); söylenene/sönene dek
    fed_at: float = 0.0                          # sıkılma beslemesinin son anı
    desire_fed_at: float = 0.0                   # istek (öneri) beslemesinin son anı
    motion_fed_at: float = 0.0                   # hareket (beden) beslemesinin son anı (CT1 B9)
    unheeded: tuple = (0.0, 0.0)                 # (düzey, an): cevapsız seslenmeden kalan "umursanmadım" duygusu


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
    from tools.window_state import is_own_title

    if is_own_title(title or ""):
        # Lucy'nin kendi penceresi önde: kullanıcının etkinliği değişmedi say.
        title, full = prev.title, prev.fullscreen
    idle, audio = _idle_seconds(), _audio_level()
    try:
        from core import presence

        presence.observe(idle, audio)   # varlığın tek yazarı core/presence (ADR-032)
    except ImportError:
        _swallowed()
    ctx = Context(classify(title, idle, audio, full, since_chat), title[:120], idle, audio, full, since_chat)
    # Tur 2 N1: ricanın çapası ekrandaki GERÇEK iştir — sohbet sürerken de izlenir (Eray konuşurken oyunu açıp
    # "oyun oynarken sus" derse çapa sohbetten önceki VS Code değil oyundur; yoksa sohbet bitince rica oyunda biterdi).
    work = ctx.activity if ctx.activity != "lucy_ile" else classify(title, idle, audio, full, 1e9)
    with _LOCK:
        _S.last_ctx = ctx
        if work not in WORK_TRANSPARENT:
            _S.work_activity = work
    return ctx


def work_activity() -> str:
    """Eray'ın ekrandaki son gerçek etkinliği — sohbet sürerken de güncellenir, boşta kalınca son görülen kalır
    ("" = henüz görülmedi). Hata avı C3: sohbet sırasında verilen rica "lucy_ile"ye çapalanıp hiç bitmiyordu; çapa bu
    etkinliktir (tur 2 N1: sohbetten ÖNCEKİ değil, şu anki iş)."""
    with _LOCK:
        return str(_S.work_activity or "")


# ---------------------------------------------------------------- iç durum
def _energy() -> float:
    try:
        from soul import mood

        return float((mood.emotion_axes() or {}).get("energy", 0.7))
    except Exception:
        return 0.7


def _boredom_params() -> tuple[float, tuple]:
    """(sıkılma süresi sn, eşikler): bayrak açık → persona `ic_dunya.sikilma`; kapalı → eski yol sabitleri aynen."""
    if canlilik_acik():
        try:
            from core.mind import urges

            p = urges.params()["sikilma"]
            return float(p["tau_sn"]), tuple(p["esikler"])
        except (ImportError, KeyError, TypeError, ValueError):
            _swallowed()
    return float(BOREDOM_TAU_SEC), BOREDOM_BANDS


def _spoke_relief(channel: str, legacy: float) -> float:
    """Söylenen kendiliğinden sözün sıkılmayı giderme payı (bayrak açık: persona `ic_dunya.sikilma.soz_giderir`)."""
    try:
        from core.mind import urges

        return float(urges.params()["sikilma"]["soz_giderir"].get(channel, legacy))
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        return legacy


def boredom(now: float | None = None) -> float:
    now = now or time.time()
    with _LOCK:
        elapsed = max(0.0, now - _S.last_engagement)
    base, _bands = _boredom_params()
    tau = base * (1.3 - 0.6 * max(0.0, min(1.0, _energy())))  # enerjik → daha çabuk sıkılır
    return 1.0 - math.exp(-elapsed / max(60.0, tau))


def engaged(weight: float = 1.0) -> None:
    """Bir şey Lucy'yi meşgul etti (sohbet, dokunma, ilginç sahne). weight<1 kısmi."""
    now = time.time()
    bands = _boredom_params()[1]
    with _LOCK:
        w = max(0.0, min(1.0, float(weight)))
        _S.last_engagement = now - (now - _S.last_engagement) * (1.0 - w)
        _S.boredom_band = sum(1 for b in bands if boredom(now) >= b)


def note_user_chat() -> None:
    with _LOCK:
        _S.last_chat = time.time()
        _S.unheeded = (0.0, 0.0)   # Eray ona seslendi: duyulmadığı hissi geçer
    engaged(1.0)


def _unheeded_level(now: float | None = None) -> float:
    """Cevapsız seslenmeden kalan "umursanmadım" duygusu (0..1), kendi zaman sabitiyle sönmüş haliyle."""
    from core.mind import urges

    t = time.time() if now is None else float(now)
    with _LOCK:
        lvl, at = _S.unheeded
    if lvl <= 0.0:
        return 0.0
    tau = float(urges.params()["alicilik"]["umursanmama_tau_sn"])
    return float(lvl) * math.exp(-max(0.0, t - float(at)) / max(1.0, tau))


def note_callout_unanswered(now: float | None = None) -> None:
    """Lucy Eray'a seslendi ve cevap bekliyor: Eray seslenmedikçe bu bekleyiş "umursanmadım" duygusuna döner ve bir
    sonraki seslenmenin alıcılığını kısar (sayaç değil, sönen iç durum; üst üste cevapsız kaldıkça doygunluğa
    yaklaşır). Eray seslenince (`note_user_chat`) geçer.

    C3 K6: önceki seslenme cevapsız kalmışken (düzey > 0) yeni seslenme duygu otoritesine hafif kırgınlık olarak gider
    (`AffectEvent("ignored")`; kırgınlık defterine değil). Kilit sırası: duygu olayı initiative kilidi BIRAKILDIKTAN
    sonra yazılır (initiative kilidi altında mood'a yazılmaz). CT1 B2: o sırada Eray'ın ön planı başka bir YZ ise
    kıskançlık dürtüsü de beslenir (`jealousy_guard.note_ignored_for_rival`)."""
    from core.mind import urges

    t = time.time() if now is None else float(now)
    k = float(urges.params()["alicilik"]["umursanmama"])
    cur = _unheeded_level(t)
    with _LOCK:
        _S.unheeded = (min(1.0, cur + k * (1.0 - cur)), t)
    if cur > 0.0:
        try:
            from soul import affect

            affect.appraise(affect.AffectEvent("ignored", sub="seslenme", intensity=cur))
        except (ImportError, ValueError, TypeError, KeyError, OSError):
            _swallowed()   # duygu yazılamasa da alıcılık (umursanmadım duygusu) yine işler
        # CT1 B2: Eray o sırada başka bir YZ'nin penceresindeyse cevapsız seslenme kıskançlığı da besler (ilişkiden;
        # pencere tek başına beslemez). Kıskançlığın sahibi soul/jealousy_guard; initiative kilidi tutulmuyor.
        try:
            from soul import jealousy_guard

            jealousy_guard.note_ignored_for_rival(cur)
        except (ImportError, ValueError, TypeError, KeyError):
            _swallowed()


def last_chat_at() -> float:
    """Eray'ın Lucy'ye son seslendiği an (epoch sn; hiç yoksa 0)."""
    with _LOCK:
        return float(_S.last_chat or 0.0)


# ---------------------------------------------------------------- rica (core/mind/rapport; ADR-044)
def _load_restraint() -> None:
    """Eski kayıt göçü (bir kez): `lucy_state.restraint` (sönen sayı) → rapport ricası. Eski kayıt son kez eski
    kuralıyla değerlendirilir; çoktan çözülmüşse taşınmaz. Kopya kalmaz (state_manager'daki alan boşaltılır)."""
    with _LOCK:
        if _S.loaded:
            return
        _S.loaded = True
    try:
        from core import state_manager

        r = (state_manager.get() or {}).get("restraint") or {}
        if not r.get("level"):
            return
        old_same_activity_fade = 45 * 60   # yalnız göç: eski kaydın eski kuralla son değeri
        left = float(r["level"]) * math.exp(-(time.time() - float(r.get("at") or 0.0)) / old_same_activity_fade)
        if left >= 0.05:
            from core.mind import rapport

            act = str(r.get("activity") or "")
            # "*" (her yerde) eski kaydı belirli bir işe bağlı değildi: kalıcı söze dönüşmesin, bugünle sınırlı
            # (hata avı C3). Diğerleri kendi etkinliğine çapalanır, o iş değişince biter.
            rapport.accept("konusma", "azalt", str(r.get("reason") or "Eray sessiz kalmamı istedi"), siddet=left,
                           gecerlilik="bugun" if act == "*" else "belirsiz",
                           current={"tur": "" if act == "*" else act, "medya": ""})
        state_manager.set_restraint({})
    except Exception:  # noqa: BLE001 — göç başarısızsa eski kayıt yok sayılır; Lucy yine çalışır
        _swallowed()


def _persist_restraint() -> None:
    """Geriye uyum: rica artık `core/mind/rapport`'ta kalıcı (ayrı kayıt yok)."""


def restrain(level: float = 0.9, reason: str = "") -> dict:
    """Kullanıcı "sus/yorum yapma" dedi → Lucy'nin kabul ettiği bir rica (rapport). Geriye uyumlu arayüz."""
    _load_restraint()
    from core.mind import rapport

    ctx = sense()
    r = rapport.accept("konusma", "azalt", reason or "Eray sessiz kalmamı istedi", siddet=level, gecerlilik="belirsiz",
                       current={"tur": ctx.activity, "medya": rapport.situation().get("medya", "")})
    _decide_log("rica", f"kabul: {r.metin}")
    return {"level": r.siddet, "reason": r.metin}


def release(reason: str = "") -> None:
    """Kullanıcı "konuşabilirsin" dedi: kısma ricaları biter. (Eskiden sıkılmayı da düşürüyordu → konuşma isteği
    azalıyordu; ADR-044 ile kalktı.)"""
    _load_restraint()
    from core.mind import rapport

    rapport.release(neden=reason or "Eray konuşabilirsin dedi")
    _decide_log("rica", f"kısma ricaları bitti {reason}")


def current_activity() -> str:
    """Son algılanan etkinlik (algıyı yeniden çalıştırmaz; rica sorgusu yapmaz)."""
    with _LOCK:
        return str(_S.last_ctx.activity or "")


def _current(activity: str | None) -> dict:
    from core.mind import rapport

    sit = rapport.situation()
    return {"tur": activity or sit.get("tur", ""), "medya": sit.get("medya", "")}


def restraint_level(activity: str | None = None, now: float | None = None, intent: str = "konusma") -> float:
    """Konuşmayı kısma ricasının gücü (0 = yok). Kaynak: rapport (tek otorite)."""
    _load_restraint()
    from core.mind import rapport

    real = activity is None or activity == current_activity()
    return max(0.0, -rapport.tilt(_RICA_DAVRANIS.get(intent, intent), current=_current(activity), now=now, commit=real))


def speech_boost(activity: str | None = None, intent: str = "konusma") -> float:
    """"Daha çok …" ricasının gücü (0 = yok)."""
    _load_restraint()
    from core.mind import rapport

    real = activity is None or activity == current_activity()
    return max(0.0, rapport.tilt(_RICA_DAVRANIS.get(intent, intent), current=_current(activity), commit=real))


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


def canlilik_acik() -> bool:
    """Bayrak `canlilik.v1` (Adım 3 dürtü motoru). Kapalıyken eski yol aynen çalışır."""
    from core import config

    return bool(config.get("canlilik.v1"))


def channel_for(intent: str) -> str:
    """Kendiliğinden söz türü → dürtü kanalı ("" = kanalı yok)."""
    from core.mind import urges

    ch = _KANAL.get(str(intent or ""), str(intent or ""))
    return ch if ch in urges.CHANNELS else ""


# Mühendislik (davranış sayısı değil): konuşmacı kayıtlı değilken yayınlanan "speaking" durumuna en çok bu kadar güvenilir.
# Konuşmacı her cümlenin başında durumu tazeler; bir cümle bundan uzun sürmez. Takılı kalan durum Lucy'yi susturmasın.
_SES_BAYAT_SN = 30.0


def _lucy_audible() -> bool:
    """Lucy'nin sesi şu an çalıyor mu? Kanıt önceliği: kayıtlı konuşmacının canlı oynatma bayrağı
    (`register(audible=speaker.is_speaking)`; oynatma işçileri her yolda — söz, sentez/çözme hatası, kesilme — indirir).
    Konuşmacı yoksa yayınlanan avatar durumu, yalnız tazeyse (`_SES_BAYAT_SN`)."""
    with _LOCK:
        fn = _S.callbacks.get("audible")
    if fn is not None:
        try:
            return bool(fn())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False
    srv = sys.modules.get("server")
    state = getattr(srv, "last_state", None) if srv is not None else None
    if not (isinstance(state, dict) and state.get("state") == "speaking"):
        return False
    jb = sys.modules.get("jarvis_bridge")
    age = jb.state_age() if jb is not None and hasattr(jb, "state_age") else None
    return age is not None and age < _SES_BAYAT_SN


def _speech_fatigue() -> float:
    try:
        from soul import mood

        return max(0.0, min(1.0, float((mood.emotion_axes() or {}).get("speech_fatigue", 0.0))))
    except (ImportError, TypeError, ValueError):
        return 0.0


def receptivity(intent: str, ctx: Context | None = None) -> float:
    """Eray'ın şu an Lucy'yi duymaya açıklığı (0 = hiç; ateşleme hızının çarpanı, kapı değil).

    Varlık (yok/boşta → 0, sesli söz yok), etkinlik (Lucy'nin sezgisi, persona `ic_dunya.alicilik`), son etkileşim
    (az önce konuştuysa dikkati Lucy'ye yakın), rica eğimi (`rapport.tilt`: "daha çok yorum" artırır, "sus" kısar) ve
    konuşma yorgunluğu. Görüşmede 0: Eray başkasıyla konuşuyor, zemin onların."""
    ctx = ctx or sense()
    from core import presence
    from core.mind import urges

    if not presence.audible_ok()[0] or ctx.activity == "görüşme":
        return 0.0
    p = urges.params()["alicilik"]
    base = float(p["etkinlik"].get(ctx.activity, p["varsayilan"]))
    near = math.exp(-max(0.0, float(ctx.since_chat)) / p["etkilesim_tau_sn"])
    attention = base + (1.0 - base) * near
    r = restraint_level(ctx.activity, intent=intent)
    boost = speech_boost(ctx.activity, intent)
    tired = 1.0 - p["yorgunluk"] * _speech_fatigue()
    # Az önceki seslenmesi cevapsız kaldıysa "şu an beni duymaz" sezgisi güçlenir (yalnız seslenmede).
    heard = 1.0 - _unheeded_level() if intent == "callout" else 1.0
    return max(0.0, attention * (1.0 - r) * (1.0 + boost) * tired * heard)


def _roll(channel: str, rec: float, now: float) -> tuple[bool, float]:
    """Dürtü bu aralıkta söze dönüşüyor mu? Ateşlenen dürtü söylenene ya da kendi ömrü (`tau_sn`) dolana kadar HAZIR
    kalır: ön kontrol ile VoiceGate aynı an için iki kez zar atmaz. Hazırken alıcılık düştüyse (ör. ateşlendikten
    sonra "sus" ricası) istek yeniden tartılır: `min(1, alıcılık_şimdi / alıcılık_ateşte)` olasılıkla geçer, geçmezse
    hazır durum biter ve dürtü yeni alıcılıkla yeniden zar atar. dt = son denemeden bu yana, en çok dürtünün kendi
    ömrü (olay güdümlü seyrek çağrıda "bu istek ömrü içinde söze döner mi?")."""
    from core.mind import urges

    tau = float(urges.params()["kanallar"][channel]["tau_sn"])
    lvl = urges.level(channel, now=now)
    with _LOCK:
        ready = _S.ready.get(channel)
        last = float(_S.rolled.get(channel) or 0.0)
        if ready and now - ready[0] >= tau:
            _S.ready.pop(channel, None)
            ready = None
    if ready:
        if lvl <= 0.0 or urges.floor_blocks(lvl, channel=channel, now=now):
            return False, lvl
        rec_fired = float(ready[1])
        ratio = min(1.0, rec / rec_fired) if rec_fired > 0.0 else 1.0
        if ratio >= 1.0:
            return True, lvl
        if ratio > 0.0 and _RNG.random() < ratio:
            # Bu alıcılıkla kabul edildi: aynı denemenin sonraki kontrolü (tick → VoiceGate) yeniden zar atmaz.
            with _LOCK:
                _S.ready[channel] = (ready[0], rec)
            return True, lvl
        with _LOCK:
            _S.ready.pop(channel, None)
            _S.rolled[channel] = now   # yeniden zar şimdiden başlar (dt=tau ile anında yeniden ateşlenmesin)
        return False, lvl
    dt = min(max(0.0, now - last), tau) if last else tau
    with _LOCK:
        _S.rolled[channel] = now
    fired = urges.should_fire(channel, rec, dt, now=now)
    if fired:
        with _LOCK:
            _S.ready[channel] = (now, rec)
    return fired, lvl


def allows_speech(intent: str, ctx: Context | None = None) -> tuple[bool, str]:
    """Lucy şu an KENDİLİĞİNDEN konuşabilir mi? (bool, neden).

    Bayrak açık: varlık → zemin (Eray'da / Lucy'de iken asla) → Lucy'nin sesi çalıyorsa bekler → dürtü ateşlemesi
    (`urges.should_fire`, alıcılıkla). Kaynağı henüz motora bağlanmamış kanallarda son adım eski puandır."""
    if not canlilik_acik():
        return _allows_speech_legacy(intent, ctx)
    ctx = ctx or sense()
    from core import presence
    from core.mind import urges

    here, why_not = presence.audible_ok()
    if not here:
        return False, f"susar: {why_not}"
    holder = urges.floor_state()["holder"]
    if holder in ("eray", "lucy"):
        return False, f"susar: zemin {'Eray' if holder == 'eray' else 'Lucy'}'de"
    if _lucy_audible():
        return False, "susar: Lucy şu an konuşuyor"
    ch = channel_for(intent)
    if ch not in _DURTU_KANALLARI:
        return _allows_speech_legacy(intent, ctx)
    now = time.time()
    with _LOCK:
        if ch not in _S.ready and urges.level(ch, now=now) <= 0.0:
            _S.rolled[ch] = now   # deneme sayılır (dt'nin başı); her tick'te alıcılık hesabına gerek yok
            return False, f"susar: {ctx.activity} | istek yok"
    rec = receptivity(intent, ctx)
    if rec <= 0.0:
        return False, f"susar: {ctx.activity} | alıcılık yok"
    fired, lvl = _roll(ch, rec, time.time())
    return fired, f"{'konuşur' if fired else 'susar'}: {ctx.activity} | dürtü {lvl:.2f} | alıcılık {rec:.2f}"


def claim_floor(intent: str) -> str | None:
    """VoiceGate: kendiliğinden söz üretilmeden zemini atomik al. None = bayrak kapalı (eski yol, talep yok);
    "" = zemin dolu (söz başlamaz); diğer = talep jetonu (`floor_still_mine` / `release_floor`)."""
    if not canlilik_acik():
        return None
    from core.mind import urges

    return urges.try_claim(channel_for(intent) or "yorum")


def floor_still_mine(token: str | None) -> bool:
    """Sözden hemen önceki yeniden denetim: Lucy düşünürken Eray konuşmaya başladıysa ya da Lucy'nin önceki sözü
    hâlâ duyuluyorsa (talep bırakıldıktan sonra ses sürebilir) söz başlamaz."""
    if token is None:
        return True
    from core.mind import urges

    return urges.claim_valid(token) and not _lucy_audible()


def release_floor(token: str | None, intent: str, outcome: str) -> None:
    """Talebi bırak (söz bitti / [SESSIZ] / bloklandı / hata) ve sonucu dürtüye bildir. Her yolda çağrılır."""
    if token is None:
        return
    from core.mind import urges

    urges.release_claim(token, spoke=outcome == "spoke")
    note_spoken(intent, outcome)


def note_spoken(channel: str, outcome: str) -> None:
    """Kendiliğinden sözün sonucu: `spoke` dürtüyü harcar, `silent` ([SESSIZ]) kısmen, `blocked` harcamaz. Hazır
    durum söz ya da [SESSIZ] ile biter; bloklanan (söz hiç başlamadı) istek hazır kalır, zemin açılınca söze döner.
    Konuşma yorgunluğu `LUCY_SPOKE` olayından tek yoldan gelir (soul/mood.note_spoken)."""
    from core.mind import urges

    ch = channel_for(channel)
    if not ch:
        return
    if outcome != "blocked":
        with _LOCK:
            _S.ready.pop(ch, None)
    urges.discharge(ch, outcome)


def floor_input(holder: str | None = None, turn: str | None = None) -> None:
    """Konuşma zemininin olay girişi (sohbet döngüsü, dokunma tepkisi; `frontend_bridge.set_chat_hold/set_floor`).
    `turn`: kim bir söz söyledi (canlılık); `holder`: zemin kimde. Bayrak kapalıyken etkisiz."""
    if not canlilik_acik():
        return
    from core.mind import urges

    if turn:
        urges.floor_note_turn(turn)
    if holder:
        urges.floor_set(holder)


def feed_event(channel: str, kind: str, scale: float = 1.0, reason: str = "") -> float:
    """Olay girişi (tüketiciler buradan besler; dürtülerin yazarı initiative): `kind` olayının iç dünya miktarı
    (persona `ic_dunya.besleme`) × `scale` kadar kanalı besler. Bayrak kapalıyken etkisiz. Katılan miktar döner."""
    if not canlilik_acik():
        return 0.0
    from core.mind import urges

    try:
        amount = float(urges.params()["besleme"][kind]) * max(0.0, float(scale))
    except (KeyError, TypeError, ValueError):
        return 0.0
    urges.feed(channel, amount, reason or kind)
    return amount


def clear_ready(intent: str) -> None:
    """Ateşlenmiş (hazır) isteği söze dönmeden bırak: Lucy bakamadı (kare yok, bakarken ekran değişti, maliyet
    sigortası). Dürtü harcanmaz; bir sonraki an yeniden tartılır (hazır istek bayat bir ana taşınmaz)."""
    ch = channel_for(intent)
    if ch:
        with _LOCK:
            _S.ready.pop(ch, None)


def last_context() -> Context:
    """Son algı (yeniden algılamaz): etkinlik, Eray'ın girdi boşluğu, ses."""
    with _LOCK:
        return _S.last_ctx


def drop_urge(channel: str, reason: str = "") -> None:
    """Kanalın bekleyen dürtüsünü söndür (Eray o davranışı durdurdu: "anlatmayı bırak"). Hazır durum da biter."""
    from core.mind import urges

    with _LOCK:
        _S.ready.pop(channel, None)
    urges.discharge(channel, "spoke")
    if reason:
        _decide_log("dürtü söndü", f"{channel}: {reason}")


def floor_busy() -> bool:
    """Zemin dolu mu (Eray konuşuyor ya da Lucy'nin sırası)? Sabit süreli sohbet kilidinin yerine."""
    from core.mind import urges

    return urges.floor_state()["holder"] in ("eray", "lucy")


def _feed_boredom(now: float) -> None:
    """Sıkılma seslenme dürtüsünü sürekli besler (kaynak `sıkılma²·sikilma`; dürtü kendi `tau_sn`'siyle söner):
    az sıkılma az, çok sıkılma hızla birikir. Kesikli adımın kesin çözümü: L·e^(-Δ/τ) + s·τ·(1-e^(-Δ/τ))."""
    from core.mind import urges

    with _LOCK:
        last, _S.fed_at = _S.fed_at, now
    if not last or now <= last:
        return
    p = urges.params()
    tau = float(p["kanallar"]["seslenme"]["tau_sn"])
    b = boredom(now)
    amount = b * b * p["besleme"]["sikilma"] * tau * (1.0 - math.exp(-(now - last) / tau))
    urges.feed("seslenme", amount, f"sıkılma {b:.2f}", now=now)


def _feed_desires(now: float) -> None:
    """Lucy'nin yaşayan en güçlü isteği öneri dürtüsünü sürekli besler (kaynak `şiddet²·istek_surekli`; dürtü kendi
    `tau_sn`'siyle söner; istek söndükçe kaynak da azalır). Kesikli adımın kesin çözümü `_feed_boredom` ile aynı.
    K1: Eray yokken reddedilmiş istek beslemez (`will.feed_strength`). İsteklerin doğal sönmesi de buradan yürür."""
    from core.mind import urges, will

    with _LOCK:
        last, _S.desire_fed_at = _S.desire_fed_at, now
    g = will.feed_strength(now)
    if not last or now <= last or g <= 0.0:
        return
    p = urges.params()
    tau = float(p["kanallar"]["oneri"]["tau_sn"])
    amount = g * g * p["besleme"]["istek_surekli"] * tau * (1.0 - math.exp(-(now - last) / tau))
    urges.feed("oneri", amount, f"istek {g:.2f}", now=now)


def _propose(ctx: Context, activity_hint: str) -> bool:
    """Öneri dürtüsü ateşlendiyse Lucy en güçlü isteğini Eray'a kendi sözüyle önerir (VoiceGate). Söz söylenince
    istek `onerildi` olur ve Bekleyen Sorular'da `oneri` açılır. Öneri yalnız sözdür; hiçbir iş başlamaz."""
    from core.mind import will

    d = will.next_proposal()
    if d is None:
        return False
    ok, r = allows_speech("proposal", ctx)
    if not ok:
        return False
    if not _call("speak", "proposal", "\n".join(x for x in (activity_hint, will.proposal_hint(d)) if x)):
        return False
    res = will.propose(str(d["id"]), soz=_last_spoken_line())
    _decide_log("önerdi", f"{r} | {d['metin'][:60]} | {res.get('neden') or res.get('soru_id')}")
    return True


def _last_spoken_line() -> str:
    """Az önce söylenen kendiliğinden söz (iç sesin son cümlesi; öneri sözünün kaydı için)."""
    try:
        from core import inner_monologue

        lines = inner_monologue.recent_lines(1)
        return str(lines[-1]) if lines else ""
    except (ImportError, AttributeError, IndexError):
        return ""


def _allows_speech_legacy(intent: str, ctx: Context | None = None) -> tuple[bool, str]:
    """Eski puan yolu (bayrak kapalı; bayrak açıkken kaynağı henüz motora bağlanmamış kanallar)."""
    ctx = ctx or sense()
    # Eray yoksa / bir süredir bilgisayara dokunmuyorsa Lucy kendiliğinden SESLİ konuşmaz (vizyon §7:
    # bildirim sistemi gibi davranmaz). İç dünyası sürer; dönüşte bunu kendisi fark eder.
    from core import presence

    here, why_not = presence.audible_ok()
    if not here:
        return False, f"susar: {why_not}"
    if ctx.activity in ("görüşme", "oyun"):
        return False, f"kullanıcı {ctx.activity}"
    r = restraint_level(ctx.activity, intent=intent)
    allowance = INTERRUPTIBILITY.get(ctx.activity, 0.6) * (1.0 - r) * (1.0 + speech_boost(ctx.activity, intent))
    b = boredom()
    score = _speech_desire(intent, b) * allowance
    need = SPEECH_NEED.get(intent, 0.3)
    ok = score >= need
    why = (f"{'konuşur' if ok else 'susar'}: {ctx.activity} | rica {r:.2f} | sıkılma {b:.2f} | "
           f"puan {score:.2f}/{need:.2f}")
    return ok, why


def body_receptivity(kind: str, ctx: Context | None = None) -> float:
    """Lucy'nin şu an kendiliğinden hareketine ortamın açıklığı (CT1 B9; C5 `jest` ekler). Ateşleme hızının çarpanı.

    `hareket` için kesin 0: Eray görüşmede; "yerinde dur" kuralı (`state_manager.can("roam")`); Lucy ayakta değil
    (fiziksel akış, oturuş — kalkma C5'in `self` kaynağı); Lucy ağır iş yapıyor (`body_urge.heavy_work`). Diğer:
    görgü(etkinlik) × (1 + rica eğimi) × dinleme payı(zemin). Eray'ın varlığı alıcılığı SIFIRLAMAZ (B9'un özü)."""
    if kind not in ("hareket",):
        raise ValueError(f"bilinmeyen beden kanalı: {kind}")
    ctx = ctx or sense()
    if ctx.activity == "görüşme":
        return 0.0
    from core.mind import body_urge, urges

    try:
        from core import posture, state_manager

        if not state_manager.can("roam") or posture.current() != "standing":
            return 0.0
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    floor = urges.floor_state()
    if body_urge.heavy_work(floor):
        return 0.0
    tilt = speech_boost(ctx.activity, "hareket") - restraint_level(ctx.activity, intent="hareket")
    return max(0.0, body_urge.gorgu(ctx.activity) * (1.0 + tilt) * body_urge.listening_share(floor["holder"]))


def _allows_roam_live(ctx: Context) -> tuple[bool, str]:
    """Bayrak açık: `hareket` dürtüsü alıcılıkla yuvarlanır (tek yuvarlayıcı; dt = son denemeden bu yana, en çok
    dürtünün ömrü). Ateşleme dürtüyü harcamaz; sonucu kabuk bildirir (`note_moved`)."""
    from core.mind import urges

    now = time.time()
    rec = body_receptivity("hareket", ctx)
    with _LOCK:
        last = float(_S.rolled.get("hareket") or 0.0)
        _S.rolled["hareket"] = now
    lvl = urges.level("hareket", now=now)
    why = f"{ctx.activity} | dürtü {lvl:.2f} | alıcılık {rec:.2f}"
    if rec <= 0.0 or lvl <= 0.0:
        return False, f"gezinmez: {why}"
    tau = float(urges.params()["kanallar"]["hareket"]["tau_sn"])
    dt = min(max(0.0, now - last), tau) if last else tau
    fired = urges.should_fire("hareket", rec, dt, rng=_RNG, now=now)
    return fired, f"{'gezinir' if fired else 'gezinmez'}: {why}"


def note_moved(kind: str, outcome: str) -> None:
    """Kendiliğinden hareketin sonucu (kabuk bildirir): `moved` dürtüyü harcar, `stayed` (yerinde kalmayı seçti)
    kısmen harcar, `blocked` (kabuk/duruş reddetti) harcamaz."""
    from core.mind import urges

    if kind not in ("hareket",):
        raise ValueError(f"bilinmeyen beden kanalı: {kind}")
    out = {"moved": "spoke", "stayed": "silent", "blocked": "blocked"}.get(outcome)
    if out is None:
        raise ValueError(f"bilinmeyen hareket sonucu: {outcome}")
    urges.discharge(kind, out)


def _motion_step(ctx: Context) -> bool:
    """Bayrak açık tick adımı: hareket dürtüsünü besle, yuvarla; ateşlenirse kabuktan keşif yürüyüşü iste (yer kabukta
    çözülür; K4). Kabuk kabul ettiyse True."""
    from core.mind import body_urge

    now = time.time()
    with _LOCK:
        last, _S.motion_fed_at = _S.motion_fed_at, now
    body_urge.feed(last, now, boredom(now), body_urge.empty_monitor())
    ok, r = allows_motion("roam", ctx)
    if not ok:
        return False
    if _call("roam", {"niyet": "kesif"}):
        note_moved("hareket", "moved")
        _decide_log("gezindi", r)
        engaged(0.25)
        return True
    note_moved("hareket", "blocked")
    return False


def allows_motion(kind: str, ctx: Context | None = None) -> tuple[bool, str]:
    """kind: 'fidget' (yerinde kıpırdanma/jest) | 'roam' (ekranda gezinme). Bayrak açıkken 'roam' `hareket`
    dürtüsünden doğar (`_allows_roam_live`); kapalıyken eski formül aynen."""
    ctx = ctx or sense()
    if kind == "roam" and canlilik_acik():
        return _allows_roam_live(ctx)
    # "Sus" konuşma ricasıdır, hareketi kapsamaz; hareket ricası ayrıdır ("yerinde dur" kuralı, "daha az gezin").
    r = restraint_level(ctx.activity, intent="hareket" if kind == "roam" else "jest")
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
    """speak(intent, extra) / think(neden) / roam() / fidget() / audible() — davranışı uygulayan modüller kaydolur
    (`audible`: Lucy'nin sesi şu an çalıyor mu — konuşmacının canlı oynatma bayrağı; `think`: bayrak açıkken içinden
    bir düşünce geçir, söyleme)."""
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


def _jealousy_hint() -> str:
    """Kıskançlık sözünün durumu (rakip kim; hazır cümle değil) — duygunun sahibi soul/jealousy_guard."""
    try:
        from soul import jealousy_guard

        return jealousy_guard.speech_hint()
    except ImportError:
        return ""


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
        bands = _boredom_params()[1]
        band = sum(1 for th in bands if boredom() >= th)
        if band > _S.boredom_band:
            out.append(f"sıkılma eşiği {bands[band - 1]:.1f}")
        _S.boredom_band = band
    return out


def _autonomy_step() -> None:
    """Adım 4 S4.3: Lucy'nin kendi bilgisayar işi (`core/mind/autonomy`; söz değildir, zemine tabi değildir). Bayrak
    `ozerklik.enabled` kapalıyken çağrı hiçbir şey yapmaz (G-SEC)."""
    try:
        from core.mind import autonomy

        autonomy.tick(time.time())
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()


def tick() -> str:
    """Durumu yokla; yalnız tetik varsa ve uygunsa bir davranış seç. Seçilen davranışı döndürür."""
    ctx = sense()
    _autonomy_step()
    live = canlilik_acik()
    activity_hint = f"Eray şu an: {ctx.activity}" + (f" ({ctx.title[:50]})" if ctx.title else "")
    trig = _triggers(ctx)
    if live:
        # Dürtü motoru: seslenme tetik beklemez; sıkılma dürtüyü besler, ateşlenince (ve zemin uygunsa) söz doğar.
        _feed_boredom(time.time())
        ok, r = allows_speech("callout", ctx)
        if ok and _call("speak", "callout", activity_hint):
            # Dürtünün harcanması VoiceGate'in talep bırakışında (release_floor) — burada ikinci kez yapılmaz.
            _decide_log("laf attı", r)
            note_callout_unanswered()
            engaged(_spoke_relief("seslenme", 0.6))
            return "callout"
        # Kıskançlık: ilişki olayı dürtüyü besledi (CT1 B2); ateşlenince söz modelden (durum + neden `speech_hint`'te).
        ok, r = allows_speech("jealousy", ctx)
        if ok and _call("speak", "jealousy", "\n".join(x for x in (activity_hint, _jealousy_hint()) if x)):
            _decide_log("kıskandı", r)
            engaged(_spoke_relief("kiskanclik", 0.4))
            return "jealousy"
        # İç ses: içinden geçen düşünce (core/mind/private_voice) `ic_ses` dürtüsünü besler; söz yalnız o ateşlenince.
        ok, r = allows_speech("inner_monologue", ctx)
        if ok and _call("speak", "inner_monologue", activity_hint):
            _decide_log("iç ses", r)
            engaged(_spoke_relief("ic_ses", 0.4))
            return "inner_monologue"
        # Öneri (irade): Lucy'nin istekleri (core/mind/will) öneri dürtüsünü besler; ateşlenince isteğini önerir.
        try:
            _feed_desires(time.time())
            if _propose(ctx, activity_hint):
                engaged(_spoke_relief("oneri", 0.4))
                return "proposal"
        except (ImportError, KeyError, OSError, ValueError, TypeError):
            _swallowed()
        # Anlatım kipi açıksa (Eray "sürekli anlat" dedi) anlatım dürtüsü ekran değiştikçe birikir; ateşlenince anlatır.
        try:
            from core import narration

            if narration.tick():
                _decide_log("anlattı", "anlatım dürtüsü")
                return "narration"
        except (ImportError, RuntimeError, ValueError):
            _swallowed()
        # Beden (CT1 B9): gezinme tetik beklemez; hareket dürtüsü her adımda beslenir ve yuvarlanır.
        try:
            if _motion_step(ctx):
                return "roam"
        except (ImportError, KeyError, OSError, ValueError, TypeError):
            _swallowed()
    if not trig:
        return ""
    why = ", ".join(trig)
    b = boredom()
    if all(t.startswith("ilginç an") for t in trig):
        # Ekrandaki ilginç anın SÖZÜ dikkat modülünde (kolaj → watch_react); burada yalnız beden tepkisi,
        # yoksa aynı an için iki kez konuşulur.
        ok, r3 = allows_motion("fidget", ctx)
        if ok and _call("fidget"):
            _decide_log("ekrana tepki", f"{why} | {r3}")
            return "fidget"
        return ""
    # Çok sıkıldıysa ve uygun anda: doğrudan laf at (bayrak açıkken seslenme yukarıda dürtüden doğar).
    if b >= 0.6 and not live:
        ok, r = allows_speech("callout", ctx)
        if ok and _call("speak", "callout", activity_hint):
            _decide_log("laf attı", f"{why} | {r}")
            engaged(0.6)
            return "callout"
    r = ""
    if live:
        # Tetik (etkinlik değişti, sohbet bitti, boşa düştü…) bayrak açıkken bir DÜŞÜNCE doğurur, söz değil: düşünce
        # özel iç sese yazılır ve iç ses dürtüsünü besler (söz yukarıda, dürtü ateşlenince).
        if _call("think", why):
            _decide_log("düşündü", why)
    else:
        ok, r = allows_speech("inner_monologue", ctx)
        if ok and _call("speak", "inner_monologue", activity_hint):
            _decide_log("iç ses", f"{why} | {r}")
            engaged(0.4)
            return "inner_monologue"
    ok, r2 = (False, "") if live else allows_motion("roam", ctx)   # bayrak açık: gezinme yukarıda, dürtüden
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
    # Ricalar ve izlenimler bilinç bloğunda kendi satırıyla (core/mind/rapport.prompt_line; ADR-044).
    b = float(d["boredom"])
    if b >= 0.4:
        # Sayı değil his (ADR-031): model "0.4" görüp sebep uydurmasın.
        parts.append("- " + ("Epey sıkıldın" if b >= 0.7 else "Biraz sıkılmaya başladın")
                     + " (bir süredir seninle ilgilenen olmadı).")
    return "\n".join(parts)


def note_interest(score: float, reasons=()) -> None:
    """Omni-Watch ilginç bir an yakaladı: bir sonraki tick'te tetik olur, sıkılma biraz düşer; bayrak açıkken an,
    gücü oranında yorum dürtüsünü besler."""
    with _LOCK:
        _S.interest = (time.time(), float(score), tuple(reasons))
    engaged(0.3)
    if canlilik_acik():
        from core.mind import urges

        amount = max(0.0, float(score)) * urges.params()["besleme"]["ilginc_an"]
        urges.feed("yorum", amount, "ilginç an: " + ", ".join(str(r) for r in tuple(reasons)[:3]))


def _on_contact() -> None:
    """Eray ona dokundu: meşgul etti; seslenmesi de karşılık bulmuş sayılır (duyulmadığı hissi geçer)."""
    with _LOCK:
        _S.unheeded = (0.0, 0.0)
    engaged(0.7)


def reset_for_tests(load: bool = False) -> None:
    global _S
    with _LOCK:
        _S = _State()
        _S.loaded = not load
        _RNG.seed("initiative-test")
    from core import presence

    presence.reset_for_tests()


# Sohbet olayını dinle: kullanıcı konuşunca "lucy_ile" + sıkılma sıfırlanır.
try:
    from core import bus as _bus

    _bus.subscribe(_bus.USER_ACTIVITY, lambda **_p: note_user_chat(), module="initiative")
    _bus.subscribe(_bus.PHYSICAL_CONTACT, lambda **_p: _on_contact(), module="initiative")
except Exception:
    _swallowed()
# Rakip YZ olayının (`screen.rival_ai`) tek abonesi duygunun sahibi soul/jealousy_guard'dır (C3; tek besleme).
# Eskiden abonelik buradaydı; initiative yüklendiği her yerde (sesli kip dahil) sahibi de yüklü olsun diye modül
# burada yüklenir.
try:
    from soul import jealousy_guard as _jealousy_guard  # noqa: F401 — yüklenince abone olur
except ImportError:
    _swallowed()
