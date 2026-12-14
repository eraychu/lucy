"""Initiative — Lucy's senses of the moment and the drift of her inner state (one mind, ADR-065).

What this module still owns (the rule-driven decision layer — arbiter, advertisers, urge ripening into scored
options — was deleted 2026-11-29; what Lucy does on her own is decided by her life loop, `core/mind/self_loop`):

- **Sensing:** Eray's activity (`classify` / `sense`: foreground title, input idle, system audio, fullscreen, last
  chat), the presence authority's observation, `work_activity` (the anchor of Eray's requests).
- **Inner-state drift:** boredom (`boredom`, `engaged`), the urge channels' feeds (boredom -> seslenme / dalma,
  emotion -> jest, boredom + empty monitor -> hareket; `core/mind/urges` holds the levels), the "unheeded" feeling of
  a line Eray did not answer, Eray's rhythm (`life.note_eray_state`).
- **Wake events** for her loop (`self_loop.uyandir`): tick triggers (activity kind changed, Eray went idle, chat
  ended, a notable screen moment, a boredom crossing) and an urge that rose (`_urge_wakes`: the existing
  probabilistic firing `p = 1 - exp(-k · level · receptivity · dt)`, ADR-044; no clocks, quotas or counters).
- **Gates and hands she acts through:** the speech gate (`allows_speech`: presence -> floor -> "already speaking";
  only her own decided line (intent `kendi`) and Eray's narration mode speak on their own), the floor claim
  (`claim_floor` / `floor_still_mine` / `release_floor`), looking at the screen (`allows_look`, curiosity urge),
  gestures (`allows_gesture` for reply gestures, `play_gesture` for hers), walking (`walk_to`, `roam`, Eray's direct
  request `move_on_request`, her own words `[yuru:]` -> `bind_own_words`), Eray's requests about speaking (rapport
  tilt: `restraint_level`, `speech_boost`).
- **Eray's narration mode** (`core/narration`, his request) is driven from the tick.

"Sus" is a REQUEST (ADR-044): `core/mind/rapport` holds it. Touch reactions started by Eray are not governed here.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import math
import random
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable



def _idle_threshold() -> float:
    """One number for "no input for this long = idle": presence is its authority (sensing). Read lazily: importing
    `core.presence` at module load pulls the whole sensing stack into every importer of this module (seconds on the
    first mood update, 2026-12-08)."""
    from core.presence import IDLE_SEC

    return IDLE_SEC


# ---------------------------------------------------------------- etkinlik
# Sıra önemlidir: ilk eşleşen kazanır. Kurallar tek yerde; yeni uygulama = bir satır.
ACTIVITY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("görüşme", re.compile(r"zoom|microsoft teams|\bteams\b|google meet|meet\.google|skype|webex|"
                           r"discord.*(?:arama|call|voice|ses)", re.I)),
    ("izliyor", re.compile(r"youtube|netflix|prime video|disney\+|twitch|vlc|mpc-hc|media player|"
                           r"\bfilm\b|\bdizi\b|\banime\b|blutv|exxen|\bmubi\b|crunchyroll|"
                           # sıradan kelime olan servis adları ("tabii", "gain") yalnız başlığın kendi bölümüyse
                           r"(?:^|[-|—–]\s*)(?:tabii|gain)\s*(?:[-|—–]|$)", re.I)),
    ("odaklı_iş", re.compile(r"visual studio|vs ?code|\.py\b|pycharm|intellij|\bword\b|excel|powerpoint|"
                             r"notion|obsidian|figma|blender|unity|unreal|photoshop|premiere|cursor", re.I)),
    ("geziniyor", re.compile(r"chrome|edge|firefox|opera|brave|explorer|dosya gezgini", re.I)),
]
GAME_RE = re.compile(
    r"valorant|league of legends|counter-strike|\bcs2\b|dota ?2|minecraft|fortnite|roblox|"
    r"grand theft auto|\bgta\b|genshin|apex legends|overwatch|elden ring|rocket league|pubg|"
    r"call of duty|warzone|rainbow six|ea sports fc|\bfifa\b|euro truck|the sims|terraria|"
    r"hollow knight|cyberpunk 2077|red dead|baldur's gate|steam big picture", re.I)
CHAT_RECENT_SEC = 90.0      # son sohbetten bu kadar süre "lucy_ile" (etkinlik etiketi + tazelik penceresi; yasak değil)
# Lucy'yle konuşmak ya da bilgisayardan uzaklaşmak Eray'ın işi değildir (rica çapası; core/mind/rapport).
WORK_TRANSPARENT = ("lucy_ile", "boşta")
AUDIO_ON = 0.004            # sistem sesi çalıyor eşiği

# ---------------------------------------------------------------- iç durum
# Sıkılmanın hızı, eşikleri ve sözün sıkılmayı ne kadar giderdiği persona `ic_dunya.sikilma`'dan gelir (tek yer,
# günlük kaymalı; `_boredom_params`). Aşağıdaki sabitler yalnız persona okunamazsa düşülen yedektir.
BOREDOM_TAU_SEC = 15 * 60   # sıkılma ~15 dk etkileşimsizlikte %63
BOREDOM_BANDS = (0.4, 0.6, 0.8)

# Kendiliğinden söz türü → ricadaki davranış (core/mind/rapport; ADR-044).
_RICA_DAVRANIS = {"watch": "yorum", "inner_monologue": "ic_ses", "callout": "seslenme", "jealousy": "konusma",
                  "narration": "anlatim", "proposal": "konusma", "news": "konusma"}
# Kendiliğinden söz türü → dürtü kanalı (core/mind/urges; Adım 3).
_KANAL = {"watch": "yorum", "inner_monologue": "ic_ses", "callout": "seslenme", "jealousy": "kiskanclik",
          "narration": "anlatim", "proposal": "oneri", "news": "haber"}
# Her own decided line (`core/mind/self_act`): the only self-initiated speech besides Eray's narration mode.
OWN_INTENT = "kendi"
# Urge channels whose firing wakes her life loop ("an urge rose"): speech pulls are rolled with Eray's receptivity,
# body pulls with the body's, mind-wandering with its own. Sources: boredom -> seslenme / dalma, scene / notable
# moment / screen event -> yorum, a private thought -> ic_ses, relationship -> kiskanclik (soul/jealousy_guard), a
# living wish -> oneri, a finished job of Eray's -> haber (task desk), emotion / a reply's suggestion -> jest,
# boredom + an empty monitor -> hareket. `anlatim` (narration mode) and `merak` (looking) are rolled where they act.
_SOZ_UYANDIRAN = ("seslenme", "yorum", "ic_ses", "kiskanclik", "oneri", "haber")
_UYANDIRAN_DURTULER = (*_SOZ_UYANDIRAN, "jest", "hareket", "dalma")

_LOCK = threading.RLock()
# Urge firing dice (seeded in tests).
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
    callbacks: dict = field(default_factory=dict)  # roam / jest / audible
    interest: tuple = ()   # (zaman, skor, nedenler) — Omni-Watch'tan son ilginç an
    loaded: bool = False
    rolled: dict = field(default_factory=dict)   # kanal → son ateşleme denemesi (dt'nin başı)
    ready: dict = field(default_factory=dict)    # kanal → (ateşlendiği an, o anki alıcılık); söylenene/sönene dek
    fed_at: float = 0.0                          # sıkılma beslemesinin son anı
    motion_fed_at: float = 0.0                   # hareket (beden) beslemesinin son anı (CT1 B9)
    jest_fed_at: float = 0.0                     # C5 G1: last emotion feed of the gesture urge
    dalma_fed_at: float = 0.0                    # C5 G1: last boredom feed of the mind-wandering urge
    unheeded: tuple = (0.0, 0.0)                 # (düzey, an): cevapsız seslenmeden kalan "umursanmadım" duygusu
    # Eray's invitation to roam (§2.16 word = deed): {at, why}; whether she goes is the reply's own `[yuru:]`.
    davet: dict = field(default_factory=dict)
    # Eray asked her to stand up (`soul/self_control`, the body's real answer in her words): {at, did}.
    kalk: dict = field(default_factory=dict)
    # Son istekli yürüyüş (Eray'ın doğrudan isteği ya da Lucy'nin kendi sözü): {id, hedef, kaynak, at, durum, neden};
    # durum kabuktan gelir (`note_walk`): istendi → yola_cikti → vardi | yarida; ya da yer_yok | engellendi.
    yuruyus: dict = field(default_factory=dict)
    yuruyus_ev: threading.Event | None = None
    son_yuruyus_at: float = 0.0                  # beden son yürüyüş komutunu kabul ettiği an (kendi söz bağlama)
    yuruyus_sonrasi: str = ""                    # her posture tag written AFTER her walk tag: done when the walk ends (`note_walk`)
    yuruyus_sonrasi_id: str = ""                 # the id of THE walk it belongs to ("" = the walk is not created yet); other walks' ends never apply it
    kurulu: bool = False                         # one-time wiring of her loop's helpers done (`_kur`)


_S = _State()


# ---------------------------------------------------------------- algı
def _idle_seconds() -> float:
    try:
        from core import dev_overrides

        if dev_overrides.presence_held():
            # Rehearsal seam (JARVIS_DEV_API=1 only, TTL-bound, logged): he is at the PC. A fresh, moving stamp (not 0:
            # presence counts only distinct input stamps as a run, and leaves `away` after ~15 s of continuing input).
            return 0.5
    except ImportError:
        _swallowed()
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
    if idle_sec >= _idle_threshold() and audio < AUDIO_ON:
        return "boşta"
    for name, rx in ACTIVITY_PATTERNS[2:]:
        if rx.search(title):
            return name
    return "diğer"


def _call_on() -> bool:
    """A communication app holds an active audio session (`perception/call_sense`): Eray is in a call even when its window
    is not in front (live 2026-12-08: a Discord call with a friend, a YouTube window in front). A sensed fact; never raises."""
    try:
        from perception import call_sense

        return call_sense.current() is not None
    except Exception:  # noqa: BLE001 — a sense that fails says nothing
        _swallowed()
        return False


def with_call(activity: str, call_on: bool) -> str:
    """The activity as the call sense adds to it: a sensed call reads as "görüşme" over what the foreground title shows.
    A chat with Lucy, a game (teammates on comms are company already) and a call already named stay as they are."""
    return "görüşme" if call_on and activity not in ("lucy_ile", "oyun", "görüşme") else activity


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
        if presence.media_on() and audio < AUDIO_ON:
            # Held media evidence (quiet bar / gap between tracks): the activity reads the same settled evidence as
            # presence, so "boşta" <-> "diğer" does not flicker with the level (live 2026-11-29).
            audio = AUDIO_ON
    except (ImportError, AttributeError):
        _swallowed()
    call_on = _call_on()
    ctx = Context(with_call(classify(title, idle, audio, full, since_chat), call_on), title[:120], idle, audio, full,
                  since_chat)
    # Tur 2 N1: ricanın çapası ekrandaki GERÇEK iştir — sohbet sürerken de izlenir (Eray konuşurken oyunu açıp
    # "oyun oynarken sus" derse çapa sohbetten önceki VS Code değil oyundur; yoksa sohbet bitince rica oyunda biterdi).
    work = ctx.activity if ctx.activity != "lucy_ile" else with_call(classify(title, idle, audio, full, 1e9), call_on)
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
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
        return 0.7


def _boredom_params() -> tuple[float, tuple]:
    """(sıkılma süresi sn, eşikler): persona `ic_dunya.sikilma`; okunamazsa yedek sabitler."""
    try:
        from core.mind import urges

        p = urges.params()["sikilma"]
        return float(p["tau_sn"]), tuple(p["esikler"])
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
    return float(BOREDOM_TAU_SEC), BOREDOM_BANDS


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
    """Eray's openness to hearing Lucy now (0 = none; a multiplier of the firing rate, not a gate).

    Presence (away / idle -> 0), activity (her intuition, persona `ic_dunya.alicilik`), recent interaction (just
    talked -> his attention is near her), request tilt (`rapport.tilt`: "comment more" raises, "be quiet" lowers) and
    speech fatigue. 0 in a call: Eray talks to someone else.

    His active request to comment more IS his attention being open to her (instant spectator, 2026-12-13): it counts
    like having just talked to her (`max(near, boost)`), so "comment while I play" is not multiplied into a 0.003 game
    base. A reaction to the shared screen (`intent="watch"`, a scene moment) reads its own persona openness
    (`alicilik.seyir`, 2026-12-13: he said yes to her watching his matches); other talk in a game stays near-silent.
    The persona number stays her intuition; his word outranks it."""
    ctx = ctx or sense()
    from core import presence
    from core.mind import urges

    if not presence.audible_ok()[0] or ctx.activity == "görüşme":
        return 0.0
    p = urges.params()["alicilik"]
    base = float(p["etkinlik"].get(ctx.activity, p["varsayilan"]))
    if intent == "watch":
        # A reaction to the shared screen (a moment in his match) is not the same ask as talk about something else:
        # persona `alicilik.seyir` (Eray 2026-12-13: yes to her watching his matches). No entry: the activity's own.
        base = float((p.get("seyir") or {}).get(ctx.activity, base))
    near =math.exp(-max(0.0, float(ctx.since_chat)) / p["etkilesim_tau_sn"])
    r = restraint_level(ctx.activity, intent=intent)
    boost = min(1.0, speech_boost(ctx.activity, intent))
    # His "comment more" request (rica) is his attention open to her (12-13: in a game the base is tiny, so a mere
    # multiplier ignored his wish); never lower than the old boost of the chat-near attention.
    attention = max(base + (1.0 - base) * max(near, boost), (base + (1.0 - base) * near) * (1.0 + boost))
    tired = 1.0 - p["yorgunluk"] * _speech_fatigue()
    # A line of hers Eray left unanswered: "he will not hear me now" (callout only).
    heard = 1.0 - _unheeded_level() if intent == "callout" else 1.0
    return max(0.0, attention * (1.0 - r) * tired * heard)


def _roll(channel: str, rec: float, now: float, event: bool = False) -> tuple[bool, float]:
    """Dürtü bu aralıkta söze dönüşüyor mu? Ateşlenen dürtü söylenene ya da kendi ömrü (`tau_sn`) dolana kadar HAZIR
    kalır: ön kontrol ile VoiceGate aynı an için iki kez zar atmaz. Hazırken alıcılık düştüyse (ör. ateşlendikten
    sonra "sus" ricası) istek yeniden tartılır: `min(1, alıcılık_şimdi / alıcılık_ateşte)` olasılıkla geçer, geçmezse
    hazır durum biter ve dürtü yeni alıcılıkla yeniden zar atar. dt = son denemeden bu yana, en çok dürtünün kendi
    ömrü (olay güdümlü seyrek çağrıda "bu istek ömrü içinde söze döner mi?").

    `event=True` (a scene moment: `moment`): the roll belongs to the event, not to the tick. The moment arrives between
    two ticks, so "time since the last roll" would be a few seconds of the tick's own cadence (a strong moment woke her
    ~1 in 12). The event asks the sparse-call question itself: does THIS urge, at its level now, turn into speech
    within its own life? (dt = the urge's `tau_sn`, as a first roll). The tick's last-roll memo is left alone."""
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
    dt = min(max(0.0, now - last), tau) if last and not event else tau
    if not event:
        with _LOCK:
            _S.rolled[channel] = now
    fired = urges.should_fire(channel, rec, dt, now=now)
    if fired:
        with _LOCK:
            _S.ready[channel] = (now, rec)
    return fired, lvl


def _varlik_kapisi() -> str:
    """Presence gate of the speech that is NOT her own decided line (Eray's narration mode): his computer / phone must
    be reachable. "" = open, else why."""
    from core import presence

    here, why_not = presence.audible_ok()
    if not here and not presence.remote_reachable():
        return f"susar: {why_not}"
    return ""


def _soz_kapisi() -> str:
    """Absolute gates of self-initiated speech: the floor (never while it is Eray's or Lucy's) -> wait while Lucy's
    voice is playing. "" = open, else why. Presence is NOT judged here for her own decided line (slice 6d): whether
    her voice reaches Eray now (at the desk / idle / away / the phone path) is a fact she reads BEFORE she decides
    (`self_loop` snapshot, Eray section), so a line she chose to say is not dropped afterwards by a clock
    (`presence.IDLE_SEC`); engineering against talking over herself or over him stays."""
    from core.mind import urges

    holder = urges.floor_state()["holder"]
    if holder in ("eray", "lucy"):
        return f"susar: zemin {'Eray' if holder == 'eray' else 'Lucy'}'de"
    if _lucy_audible():
        return "susar: Lucy şu an konuşuyor"
    return ""


def _yasam_acik() -> bool:
    """Y1 sigortası `yasam.v1` (ADR-058): kapalıyken Lucy kendiliğinden hiçbir şey başlatmaz. Okunamazsa kapalı."""
    try:
        from core import config

        return bool(config.get("yasam.v1"))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def allows_speech(intent: str, ctx: Context | None = None) -> tuple[bool, str]:
    """May Lucy speak on her own NOW? (bool, why). Never raises.

    Presence -> floor (never while it is Eray's / Lucy's) -> wait while her voice plays. Then: her own decided line
    (`OWN_INTENT`, the life loop chose it) speaks; Eray's narration mode (`narration`) speaks when its urge fires
    (`urges.should_fire` with receptivity); every other self-initiated intent does not — what she says on her own is
    her life loop's decision, not a module's. `yasam.v1` off -> nothing."""
    try:
        return _allows_speech(intent, ctx)
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()
        return False, "susar: karar verilemedi"


def _allows_speech(intent: str, ctx: Context | None) -> tuple[bool, str]:
    engel = (_varlik_kapisi() if intent != OWN_INTENT else "") or _soz_kapisi()
    if engel:
        return False, engel
    if not _yasam_acik():
        return False, "susar: yaşam motoru kapalı"
    if intent == OWN_INTENT:
        return True, "konuşur: kendi kararı"
    if intent != "narration":
        return False, "susar: kendiliğinden ne söyleyeceğine Lucy'nin kendisi karar verir"
    ctx = ctx or sense()
    from core.mind import urges

    ch = channel_for(intent)
    now = time.time()
    with _LOCK:
        if ch not in _S.ready and urges.level(ch, now=now) <= 0.0:
            _S.rolled[ch] = now
            return False, f"susar: {ctx.activity} | istek yok"
    rec = receptivity(intent, ctx)
    if rec <= 0.0:
        return False, f"susar: {ctx.activity} | alıcılık yok"
    fired, lvl = _roll(ch, rec, now)
    why = f"{ctx.activity} | dürtü {lvl:.2f} | alıcılık {rec:.2f}"
    return (True, f"konuşur: {why}") if fired else (False, f"susar: {why}")


def _vision_allowed() -> bool:
    """Kullanıcının `screen.vision_on_change` düğmesi (kapalıyken görme yok). Okunamazsa kapalı sayılır."""
    try:
        from core import config

        return bool(config.get("screen.vision_on_change", True))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def _omni_paused() -> bool:
    """Omni-Watch duraklatıldı mı (toplantı / hassas pencere)? Okunamazsa duraklatılmış sayılır (gizlilik)."""
    try:
        from perception import omni_watch

        return bool(omni_watch._state.get("paused"))
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return True


def look_receptivity(ctx: Context | None = None) -> float:
    """Ekrana bakmanın (merak) şu anki açıklığı (C4, ADR-051). Mahremiyet (Omni duraklatması), yokluk, görüşme ve
    kullanıcı kapatması (`screen.vision_on_change`) kesin 0. Diğer: `(1 − sohbet_dikkati · canlılık) · (1 +
    sikilma_merak · sıkılma)`. Konuşma ricası (`rapport`) BAKMAYI etkilemez: "sus" sözü keser, gözü kapatmaz."""
    ctx = ctx or sense()
    from core import presence
    from core.mind import urges

    if ctx.activity == "görüşme" or presence.is_away() or _omni_paused() or not _vision_allowed():
        return 0.0
    p = urges.params()["merak"]
    live = float(urges.floor_state().get("liveliness", 0.0))
    base = (1.0 - p["sohbet_dikkati"] * live) * (1.0 + p["sikilma_merak"] * boredom())
    return max(0.0, base + _izleme_payi())


def _izleme_payi() -> float:
    """Watching share (C4 T4a): while Lucy is watching with Eray (`izle`), looking opens wider."""
    try:
        from perception import watch_activity

        return float(watch_activity.izleme_payi())
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return 0.0


def allows_look(ctx: Context | None = None, now: float | None = None) -> tuple[bool, str]:
    """Lucy şu an merakından ekrana bakabilir mi? (bool, neden). Yalnız bu işlev merak dürtüsünü yuvarlar; görme
    işçileri `urges.should_fire("merak")`'ı doğrudan çağırmaz. Söz kapısından bağımsızdır (zemin sınırlamaz, söz
    başlatmaz). Yalnız ateşlemeler `_decide_log`'a düşer. Hiçbir yolda istisna fırlatmaz."""
    try:
        return _allows_look(ctx, now)
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()
        return False, "bakmaz: karar verilemedi"


def _allows_look(ctx: Context | None, now: float | None) -> tuple[bool, str]:
    from core.mind import urges

    ctx = ctx or sense()
    now = time.time() if now is None else float(now)
    if not _yasam_acik():
        return False, "bakmaz: yaşam motoru kapalı"
    rec = look_receptivity(ctx)
    if rec <= 0.0:
        return False, f"bakmaz: {ctx.activity} | alıcılık yok"
    tau = float(urges.params()["kanallar"]["merak"]["tau_sn"])
    with _LOCK:
        last = float(_S.rolled.get("merak") or 0.0)
        _S.rolled["merak"] = now
    dt = min(max(0.0, now - last), tau) if last else tau   # engineering: ilk denemede dürtü ömrü kadar aralık
    lvl = urges.level("merak", now=now)
    fired = urges.should_fire("merak", rec, dt, now=now)
    why = f"{ctx.activity} | merak {lvl:.2f} | alıcılık {rec:.2f}"
    if fired:
        _decide_log("bakar", why)
        return True, f"bakar: {why}"
    return False, f"bakmaz: {why}"


_LOOK_OUTCOMES = {"looked": "spoke", "failed": "silent", "skipped": "blocked"}


def note_looked(outcome: str) -> None:
    """Bakışın sonucu merakı harcar: `looked` (VLM'e bakıldı) tamamen, `failed` (çağrı başarısız/boş) kısmen,
    `skipped` (bakılamadı: kare yok, bayat, sigorta) hiç. Bilinmeyen sonuç ValueError."""
    if outcome not in _LOOK_OUTCOMES:
        raise ValueError(f"bilinmeyen bakış sonucu: {outcome}")
    from core.mind import urges

    urges.discharge("merak", _LOOK_OUTCOMES[outcome])


def claim_floor(intent: str) -> str:
    """VoiceGate: kendiliğinden söz üretilmeden zemini atomik al. "" = zemin dolu (söz başlamaz); diğer = talep
    jetonu (`floor_still_mine` / `release_floor`)."""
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
    `turn`: kim bir söz söyledi (canlılık); `holder`: zemin kimde."""
    from core.mind import urges

    if turn:
        urges.floor_note_turn(turn)
    if holder:
        urges.floor_set(holder)


def feed_event(channel: str, kind: str, scale: float = 1.0, reason: str = "", now: float | None = None) -> float:
    """Olay girişi (tüketiciler buradan besler; dürtülerin yazarı initiative): `kind` olayının iç dünya miktarı
    (persona `ic_dunya.besleme`) × `scale` kadar kanalı besler. Katılan miktar döner."""
    from core.mind import urges

    try:
        amount = float(urges.params()["besleme"][kind]) * max(0.0, float(scale))
    except (KeyError, TypeError, ValueError):
        return 0.0
    urges.feed(channel, amount, reason or kind, now=now)
    return amount


def clear_ready(intent: str) -> None:
    """Ateşlenmiş (hazır) isteği söze dönmeden bırak: Lucy bakamadı (kare yok, bakarken ekran değişti, maliyet
    sigortası). Dürtü harcanmaz; bir sonraki an yeniden tartılır (hazır istek bayat bir ana taşınmaz)."""
    ch = channel_for(intent)
    if ch:
        with _LOCK:
            _S.ready.pop(ch, None)


def lucy_audible() -> bool:
    """Is Lucy's voice playing now? (public name of `_lucy_audible`)."""
    return _lucy_audible()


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
    # Nedeni dürtünün baskın kaynağı taşır: bekleyen dönüş raporu (D11, `absence` "donus") bu adımın sıkılma
    # katkısından büyükken neden ezilmez (yoksa `_seslenme_donus` hiç doğru olmaz); rapor söylenip düzey
    # harcanınca ya da kendi kendine sönünce sıkılma yeniden nedendir.
    reason = f"sıkılma {b:.2f}"
    try:
        kanal = urges.snapshot(now)["kanallar"]["seslenme"]
        if str(kanal.get("neden") or "") == "donus" and float(kanal.get("duzey") or 0.0) > amount:
            reason = ""
    except (KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
    urges.feed("seslenme", amount, reason, now=now)


def body_receptivity(kind: str, ctx: Context | None = None) -> float:
    """Lucy'nin şu an kendiliğinden hareketine ortamın açıklığı (CT1 B9; C5 `jest` ekler). Ateşleme hızının çarpanı.

    `hareket` için kesin 0: Eray görüşmede; "yerinde dur" kuralı (`state_manager.can("roam")`); Lucy ayakta değil ve
    kendi kalkamayacağı bir duruşta (fiziksel akış: tutulma/düşme/iniş; her oturuş, kimin koyduğundan bağımsız, onun
    kalkabileceği yerdir: dürtü zihnini uyandırır, kalkmak onun `git kalk` kararı, kod kendiliğinden kaldırmaz);
    Lucy ağır iş yapıyor (`body_urge.heavy_work`). Diğer:
    görgü(etkinlik) × (1 + rica eğimi) × dinleme payı(zemin). Eray'ın varlığı alıcılığı SIFIRLAMAZ (B9'un özü).
    `jest`: `_jest_receptivity` (default context = the last perception; no re-sensing per spoken sentence)."""
    from core.mind import body_urge

    if kind not in body_urge.KINDS:
        raise ValueError(f"bilinmeyen beden kanalı: {kind}")
    if kind == body_urge.JEST:
        return _jest_receptivity(ctx or last_context())
    ctx = ctx or sense()
    if ctx.activity == "görüşme":
        return 0.0
    from core.mind import body_urge, urges

    try:
        from core import posture, state_manager

        if not state_manager.can("roam"):
            return 0.0
        if posture.current() != "standing":
            # A seat she may leave herself (any seat, whoever put her there — E1 relaxed, ADR-072): the pull to get
            # up and move wakes her mind like any urge, and her snapshot says how long she has sat; she decides
            # (`git kalk`). This is the seat's natural end (2026-11-29: ledge seats ran 35-56 min, nothing woke her).
            from core.mind import body_fiils

            if not body_fiils.kendi_kalkabilir():
                return 0.0
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    floor = urges.floor_state()
    if body_urge.heavy_work(floor):
        return 0.0
    tilt = speech_boost(ctx.activity, "hareket") - restraint_level(ctx.activity, intent="hareket")
    return max(0.0, body_urge.gorgu(ctx.activity) * (1.0 + tilt) * body_urge.listening_share(floor["holder"]))


def _jest_receptivity(ctx: Context) -> float:
    """C5 G1: openness to a gesture now. 0 while Eray is in a call or away (a gesture is meant to be seen) or while
    she sleeps. Otherwise manners(activity) × (1 + "more/fewer gestures" request tilt) × listening share × (1 − body
    fatigue) × (1 − withdrawal: a hurt, sulking Lucy keeps her body still). A reply turn or a running job does not
    block it: people gesture while they talk and work."""
    if ctx.activity == "görüşme":
        return 0.0
    from core.mind import body_urge, urges

    try:
        from core import presence

        if presence.is_away():
            return 0.0
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    try:
        from core import posture

        if posture.current() == "sleeping":
            return 0.0
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    fatigue = 0.0
    try:
        from core.mind import motion

        fatigue = motion.level()
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
    tilt = speech_boost(ctx.activity, "jest") - restraint_level(ctx.activity, intent="jest")
    share = body_urge.jest_listening_share(urges.floor_state()["holder"])
    still = 1.0 - body_urge.withdrawal()
    return max(0.0, body_urge.jest_gorgu(ctx.activity) * (1.0 + tilt) * share * (1.0 - fatigue) * still)


def allows_gesture(ctx: Context | None = None, now: float | None = None) -> tuple[bool, str]:
    """C5 G1: does the gesture urge turn into a gesture now? `jest` is rolled with its receptivity (the single roller;
    dt = since the last roll, at most the urge's lifetime). No gap, quota or counter: an excited Lucy (urge kept high
    by her emotion) gestures several times in a row, a calm one stays still for long stretches. Firing does not spend
    the urge; the caller reports the outcome (`note_gestured`). Eray's explicit request does not come here."""
    from core.mind import urges

    now = time.time() if now is None else float(now)
    ctx = ctx or last_context()
    rec = body_receptivity("jest", ctx)
    with _LOCK:
        last = float(_S.rolled.get("jest") or 0.0)
        _S.rolled["jest"] = now
    lvl = urges.level("jest", now=now)
    why = f"{ctx.activity} | jest dürtüsü {lvl:.2f} | alıcılık {rec:.2f}"
    if rec <= 0.0 or lvl <= 0.0:
        return False, f"jest yok: {why}"
    tau = float(urges.params()["kanallar"]["jest"]["tau_sn"])
    dt = min(max(0.0, now - last), tau) if last else tau
    fired = urges.should_fire("jest", rec, dt, rng=_RNG, now=now)
    return fired, f"{'jest' if fired else 'jest yok'}: {why}"


def play_gesture(g: str, now: float | None = None) -> tuple[bool, str]:
    """Her own decided gesture (`core/mind/self_act`): catalogue id -> the registered `jest` performer. Hard limits
    only: the performer exists, she is not asleep. Played -> gesture memory (`gesture.performed`) and the urge is
    spent. Returns (played, why)."""
    t = time.time() if now is None else float(now)
    from core.mind import gesture, gesture_catalog

    if not gesture_catalog.known(str(g or "")):
        return False, "bu hareket bedeninde yok"
    try:
        from core import posture

        if posture.current() == "sleeping":
            return False, "uyuyordun"
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    with _LOCK:
        kayitli = "jest" in _S.callbacks
    if not kayitli:
        return False, "beden şu an hareket edemiyor (oynatıcı yok)"
    if not _call("jest", g):
        note_gestured("blocked", now=t)
        return False, "beden hareketi oynatmadı"
    gesture.performed(g, t)
    note_gestured("gestured", now=t)
    _decide_log("jest", g)
    return True, "yaptın"


def note_gestured(outcome: str, now: float | None = None) -> None:
    """Outcome of a gesture the urge allowed: `gestured` spends the urge, `skipped` (nothing fitting) spends part of
    it, `blocked` (body unavailable) does not."""
    from core.mind import urges

    out = {"gestured": "spoke", "skipped": "silent", "blocked": "blocked"}.get(outcome)
    if out is None:
        raise ValueError(f"bilinmeyen jest sonucu: {outcome}")
    urges.discharge("jest", out, now=now)


def _feed_jest(now: float) -> None:
    """Continuous emotion feed of the gesture urge (`body_urge.feed_jest`)."""
    from core.mind import body_urge

    with _LOCK:
        last, _S.jest_fed_at = _S.jest_fed_at, now
    body_urge.feed_jest(last, now, body_urge.vigour())


def _feed_dalma(now: float) -> None:
    """C5 G1: boredom continuously feeds the mind-wandering urge (`dalma`; source `sıkılma · dalma_sikilma`, exact
    solution of the step as `_feed_boredom`). The urge fades with its own `tau_sn`."""
    from core.mind import urges

    with _LOCK:
        last, _S.dalma_fed_at = _S.dalma_fed_at, now
    if not last or now <= last:
        return
    p = urges.params()
    tau = float(p["kanallar"]["dalma"]["tau_sn"])
    b = boredom(now)
    amount = b * p["besleme"]["dalma_sikilma"] * tau * (1.0 - math.exp(-(now - last) / tau))
    urges.feed("dalma", amount, f"sıkılma {b:.2f}", now=now)


def _dalma_receptivity(ctx: Context) -> float:
    """How free her mind is to drift: 0 while Eray is in a call (the room is theirs), otherwise open."""
    return 0.0 if ctx.activity == "görüşme" else 1.0


def invite_move(why: str = "") -> dict:
    """Eray invited / allowed her to roam (`soul/self_control`; from understanding). Word = deed (§2.16): the reply
    that answers him is her voice now, and it walks with its own `[yuru:]` tag if she goes (`bind_own_words`); the
    invitation is recorded for that reply (`davet_satiri`) and wakes her life loop for after the conversation."""
    now = time.time()
    with _LOCK:
        _S.davet = {"at": now, "why": str(why or "")[:80]}
        out = dict(_S.davet)
    _uyandir("davet", str(why or "")[:80])
    return out


def note_stand_request(did: str | None) -> None:
    """Eray asked her to stand up (`soul/self_control`): what she really did (in words) is kept for the reply that answers
    him (`davet_satiri`). `did` None = her own posture tag decides (the default): the FIRST posture act of THIS exchange is
    written into the record ONCE (`settle_stand_request`, called by `gesture.note_posture_act` when it lands; one that
    landed before the request is taken here), or "henüz bir şey yapmadın" when the exchange ends without one
    (`gesture.begin_exchange`). Never read live afterwards: a later turn's act is not this request's. Not a rule, not a lock."""
    if did is None:
        try:
            from core.mind import gesture

            did = str(gesture.first_posture_act().get("did") or "") or None
        except (ImportError, AttributeError, TypeError, ValueError):
            _swallowed()
    with _LOCK:
        _S.kalk = {"at": time.time(), "did": None if did is None else str(did or "")[:100]}


_NOT_YET = "henüz bir şey yapmadın"


def settle_stand_request(did: str | None) -> None:
    """A pending stand-up request (`did` None, her tag decides) takes the exchange's first posture act, or, when the exchange
    ends with none (`did` None here), the plain fact that nothing was done. Written once; a settled request is never touched."""
    with _LOCK:
        if _S.kalk and _S.kalk.get("did") is None:
            _S.kalk["did"] = (str(did or "") or _NOT_YET)[:100]


def _stand_did(k: dict) -> str:
    """What her body did for his stand-up request (the settled words; pending = nothing yet in this exchange)."""
    return str(k.get("did") if k.get("did") is not None else _NOT_YET)


def davet_satiri(now: float | None = None) -> str:
    """Eray's recent invitation to roam / request to stand up, for the reply that answers it (no numbers; only the recent
    one). While she has open holds the line names them (`_tutmalar_notu`), so the turn that moves her shows what she still
    holds; no holds -> nothing added."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        d, k = dict(_S.davet), dict(_S.kalk)
    out = []
    if d and t - float(d.get("at") or 0.0) <= CHAT_RECENT_SEC:
        out.append("Eray seni gezinmeye çağırdı. Gidip gitmemek senin kararın: gideceksen cevabının sonuna [yuru: bos_yer] "
                   "yaz; içinden gelmiyorsa gideceğini söyleme." + _tutmalar_notu())
    did = _stand_did(k) if k else ""
    if did and t - float(k.get("at") or 0.0) <= CHAT_RECENT_SEC:
        out.append(f"Eray ayağa kalkmanı istedi; bedenin: {did}." + _tutmalar_notu())
    try:   # his clip / walk requests are her tags' to do: the fact says what the body really did about them (gesture.body_request_line)
        from core.mind import gesture

        istek = gesture.body_request_line(t, CHAT_RECENT_SEC)
        if istek:
            out.append(istek)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    return " ".join(out)


# Eray'ın doğrudan "şuraya geç" isteğinin yeri (Anlama `hizli_eylem` git; şema GIT_HEDEFLERI) → kabuğa giden ekran
# yönü. Yer geometrisi kabukta çözülür (K4): `{"niyet": "kesif", "ekran": yön}`.
_GIT_EKRAN = {"sol_ekran": "sol", "sag_ekran": "sag", "diger_ekran": "diger", "bos_yer": ""}
# Sense of space (§8C.7): places that depend on Eray's window and cursor. The id is the shell's intent (`niyet`); the
# shell resolves the spot from geometry (`body/destinations`). Offered to her by `core/mind/body_fiils.UZAY_FIILLERI`.
_UZAY_NIYET = ("kenara_cekil", "ortaya_gel", "yaklas", "imlece_git")
_UZAY_ISTEGI = ("kenara_cekil", "ortaya_gel", "yaklas")   # the ones Eray can ask for (`schema.GIT_HEDEFLERI`); the chase is hers


def _ret_istegi() -> tuple[float, str]:
    """Doğrudan bir yer isteğini geri çevirmenin iç sebebi (C3 duygu otoritesi, salt okuma): belirgin/yoğun öfke ya da
    küslük. Güç = o hissin kendisi; sebep yoksa (0, ""). Okunamazsa sebep yok (istek yapılır)."""
    try:
        from soul import mood
        from soul.affect.snapshot import _level

        ax = mood.emotion_axes() or {}
        ofke = float(ax.get("anger") or 0.0)
        guc, neden = 0.0, ""
        if _level(ofke) in ("belirgin", "yoğun"):
            guc, neden = ofke, "Eray'a kızgındın"
        if mood.is_sulking():
            kus = max(float(mood.kus_level() or 0.0), float(ax.get("hurt") or 0.0))
            if kus > guc:
                guc, neden = kus, "Eray'a küstün"
        return max(0.0, min(1.0, guc)), neden
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return 0.0, ""


# Mühendislik (davranış sayısı değil): kabuğun yürüyüşün başlayıp başlamadığını bildirmesi için en uzun bekleme. Kabuk
# kuyruğu kare başına boşaltır (milisaniyeler); bu yalnız kabuk takılırsa turun asılı kalmaması içindir.
YURUYUS_BEKLE_SN = 2.0
_YER_TR = {"sol_ekran": "sol ekrana", "sag_ekran": "sağ ekrana", "diger_ekran": "diğer ekrana", "bos_yer": "boş bir yere",
           "kenara_cekil": "bir kenara", "ortaya_gel": "ekranın ortasına", "yaklas": "Eray'ın penceresinin yanına",
           "imlece_git": "imlecin yanına"}
_YURUYUS_DURUMLARI = ("yola_cikti", "vardi", "yarida", "yer_yok", "engellendi")


def note_walk(istek: str, durum: str, neden: str = "") -> None:
    """Kabuk (GUI iş parçacığı, `body/locomotion`) istekli yürüyüşün gerçek sonucunu bildirir: `yola_cikti` (yer
    çözüldü, yürüme kuruldu), `vardi` (gövde hedef monitörde, hedefte), `yarida` (yürüyüş hedefe varmadan durdu),
    `yer_yok` (o yönde ekran / boş yer yok), `engellendi` (tutuluyordu, ayakta değildi …). Başka isteğin bildirimi
    yok sayılır."""
    if durum not in _YURUYUS_DURUMLARI:
        raise ValueError(f"bilinmeyen yürüyüş sonucu: {durum}")
    with _LOCK:
        y = _S.yuruyus
        if not y or y.get("id") != str(istek or ""):
            return
        y.update(durum=durum, neden=str(neden or "")[:120], durum_at=time.time())
        if durum == "vardi":
            y["varis_ekran"] = _body_screen()   # where the shell verified the arrival (C1 place line)
        ev = _S.yuruyus_ev
        hedef, kaynak = y.get("hedef"), y.get("kaynak")
    _decide_log("yürüyüş", f"{hedef} ({kaynak}): {durum}{' — ' + neden if neden else ''}")
    if ev is not None:
        ev.set()
    if durum in ("vardi", "yarida", "yer_yok", "engellendi"):
        _yuruyus_sonrasi_yap(durum, str(istek or ""))


def drop_walk_sit() -> str:
    """The posture tag she wrote after a walk is dropped unapplied (a new exchange began, Eray barged in, ...): it was written for
    that walk in that exchange and is history, never done at the end of some later walk. -> the tag dropped ("" = none)."""
    with _LOCK:
        etiket, _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = _S.yuruyus_sonrasi, "", ""
    return etiket


def _yuruyus_sonrasi_yap(durum: str, istek: str) -> None:
    """Her posture tag written after her `[yuru:]` tag (walk first, then sit): applied when THAT walk (`istek`, its id) ends, on its
    own thread (the shell thread reports the end). A walk that never happened leaves the pose undone, and she is told so. The end of
    any other walk leaves it alone."""
    with _LOCK:
        if not _S.yuruyus_sonrasi or _S.yuruyus_sonrasi_id != istek:
            return
        etiket, _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = _S.yuruyus_sonrasi, "", ""
    if not etiket:
        return

    def _yap() -> None:
        from core.mind import gesture

        if durum in ("vardi", "yarida"):
            gesture.act_own_posture(etiket)
        else:
            gesture.note_posture_act(etiket, False, "yürüyüş olmadı, yürüyüşten sonra yapacaktın")

    _run_bg(_yap, "yuruyus-sonrasi")


# Engineering bound (not a behaviour number): how long a stand-up request waits for the posture authority to report
# `standing`. The shell drains its queue every frame (milliseconds); this only keeps the turn from hanging when the
# body never answers.
KALKMA_BEKLE_SN = 3.0
# Postures she cannot stand up from: only the physical ones (the machine leaves sleeping / sulking to her own stand, so
# no code line of "uyuyorsun" refuses it before the posture authority is asked).
_KALKAMAZ_DURUS = {"grabbed": "tutuluyorsun", "falling": "düşüyorsun"}


def _kalkma_reddi(t0: float) -> str:
    """The posture authority's own refusal of a stand-up asked since `t0` (its decision log), or ""."""
    try:
        from core import posture

        for h in reversed(posture.get_machine().recent(6)):
            if float(h.get("ts") or 0.0) >= t0 and h.get("requested") == "standing" and not h.get("accepted"):
                return str(h.get("why") or "")
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    return ""


def _ayaga_kalk(cur: str, kaynak: str) -> tuple[bool, str]:
    """She is not standing and an EXPLICIT walk was asked (Eray's request `istek`, her own `[yuru:]` word `kendi_sozu`,
    her life-loop `kendi_karari`): stand up first, on the posture authority's verified state (a request is not proof;
    `posture.current()` must say `standing`). Eray's request is his (`user` source); hers is `self`, which may leave a
    seat of any source (E1 relaxed, ADR-072). No automatic code reaches here: urges and reflexes only wake her mind
    (`body_receptivity`), the walk is her decision. Refusals are the machine's own words.
    -> (standing now, her words when not: "kalkamadın: <neden>")."""
    from core import body_views, posture
    from core import bus

    if cur in _KALKAMAZ_DURUS:
        return False, f"kalkamadın: {_KALKAMAZ_DURUS[cur]}"
    with _LOCK:
        kayitli = "roam" in _S.callbacks
    if not kayitli:
        return False, "kalkamadın: beden şu an yürüyemiyor"
    if body_views.desktop_hidden():
        return False, "kalkamadın: bedenin şu an web sayfasında, masaüstünde değilsin"
    _engel = _roam_engeli(kaynak)
    if _engel:
        return False, f"kalkamadın: {_engel}"
    if cur != "landing":   # a landing settles into standing by itself: only wait for it
        if posture.snapshot().get("locked"):
            return False, "kalkamadın: duruşun kilitli (kendi koyduğun ya da ayarlardan gelen bir kilit)"
    ev = threading.Event()
    unsub = bus.subscribe(bus.POSTURE_CHANGED, lambda **_kw: ev.set(), module="initiative.kalk")
    t0 = time.time()
    try:
        if cur != "landing":
            d = posture.request("standing", "user" if kaynak == "istek" else "self", "yürüme isteği: önce ayağa kalk")
            if d is not None and not d.accepted:   # no shell: decided right here
                return False, f"kalkamadın: {d.reason}"
        bitis = time.monotonic() + KALKMA_BEKLE_SN
        while True:
            if posture.current() == "standing":
                _decide_log("ayağa kalktı", f"{cur} -> standing ({kaynak})")
                return True, ""
            red = _kalkma_reddi(t0)
            if red:
                return False, f"kalkamadın: {red}"
            kalan = bitis - time.monotonic()
            if kalan <= 0:
                return False, "kalkamadın: beden ayağa kalktığını bildirmedi"
            ev.wait(min(kalan, 0.05))
            ev.clear()
    finally:
        unsub()


def _yuruyus_reddi(hedef: str, kaynak: str, neden: str) -> None:
    """A walk that never reached the shell (she could not stand): recorded as the last walk so her consciousness line
    says she did not go (`yuruyus_satiri`), not only the quick-action result."""
    with _LOCK:
        _S.yuruyus = {"id": uuid.uuid4().hex[:12], "hedef": hedef, "kaynak": kaynak, "at": time.time(),
                      "durum": "engellendi", "neden": str(neden or "")[:120]}


def _roam_engeli(kaynak: str) -> str:
    """Why she may not walk now, as a fact for her ("" = she may). The state manager knows the real reason, and whose it is:
    the movement mode is off only because SHE switched it (her behaviour tool) or Eray's UI settings did; his spoken request
    never sets it. Quiet hours and the quiet mode hold back only walks she starts herself, never a walk Eray asks for
    (live 2026-12-12 02:53: she told him "yerinde dur demiştin", which he never said)."""
    from core import state_manager

    why = state_manager.reason("roam")
    if why == "allowed":
        return ""
    if why.startswith("mode_off"):
        return ("dolaşma modun kapalı (kendi davranış aracınla kapattıysan sen, değilse ayarlardan kapatılmış; "
                "Eray'ın bir sözü bunu kapatmaz)")
    if kaynak == "istek":
        return ""
    return "gece sessiz saatlerindesin, kendi başına dolaşmıyorsun" if why == "quiet_hours" else "sessiz moddasın, kendi başına dolaşmıyorsun"


def _yuru(hedef: str, kaynak: str, bagla: bool = False) -> tuple[bool, str]:
    """Yürüyüşü kabuğa ver ve kabuğun GERÇEK cevabını bekle (yola çıktı / yer yok / engellendi). Başarı yalnız kabuk
    yürümeyi kurduysa; varış sonra `note_walk('vardi'|'yarida')` ile gelir, burada varsayılmaz. Oturuyorsa (ya da
    ayakta değilse) önce duruş otoritesinin doğruladığı kalkış (`_ayaga_kalk`); kalkamazsa yürüyüş hiç istenmez ve
    sonuç "kalkamadın: <neden>" der."""
    kalktin = False
    try:
        from core import posture

        cur = posture.current()
    except (ImportError, AttributeError, KeyError, ValueError, OSError):
        _swallowed()
        cur = "standing"
    if cur != "standing":
        ayakta, neden = _ayaga_kalk(cur, kaynak)
        if not ayakta:
            _yuruyus_reddi(hedef, kaynak, neden)
            return False, f"{neden}; {_YER_TR.get(hedef, 'oraya')} yürümedin{_tutmalar_notu()}"
        kalktin = True
    ok, sonuc = _yuru_kabuk(hedef, kaynak, kalktin, bagla)
    if kalktin:
        sonuc = ("ayağa kalktın, " if ok else "ayağa kalktın ama ") + sonuc
    return ok, sonuc + _tutmalar_notu()


def _tutmalar_notu() -> str:
    """A fact appended to a walk's outcome while she has open holds (`core/mind/rapport`: his requests she accepted, her own
    standing choices): their ids and words, so her mind can drop one (`[birak:id]`) when walking contradicts it. Nothing
    reads the words and nothing is blocked or lifted here; no holds -> nothing."""
    try:
        from core.mind import rapport

        acik = rapport.open_holds()
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return ""
    if not acik:
        return ""
    return " (açık tuttukların: " + "; ".join(f"{h['id']} «{str(h['soz'])[:60]}»" for h in acik[-3:]) + ")"


def _yuru_kabuk(hedef: str, kaynak: str, kalktin: bool = False, bagla: bool = False) -> tuple[bool, str]:
    """The walk itself (she is standing): hand it to the shell and wait for its real answer. `bagla`: the posture tag she wrote after
    her walk tag (stored by `bind_own_words`) belongs to THIS walk (its id); a walk without it replaces a stale one."""
    istek = uuid.uuid4().hex[:12]
    ev = threading.Event()
    eski = ""
    with _LOCK:
        _S.yuruyus = {"id": istek, "hedef": hedef, "kaynak": kaynak, "at": time.time(), "durum": "istendi",
                      "neden": ""}
        _S.yuruyus_ev = ev
        if bagla and _S.yuruyus_sonrasi:
            _S.yuruyus_sonrasi_id = istek
        elif _S.yuruyus_sonrasi_id:   # another walk starts: the sit written for the earlier one is never done at this one's end
            eski, _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = _S.yuruyus_sonrasi, "", ""
    if eski:
        try:
            from core.mind import action_ledger

            action_ledger.refused(eski, "başka bir yürüyüş başladı; yürüyüşten sonra yapacaktın, yapılmadı")
        except (ImportError, OSError, ValueError, TypeError):
            _swallowed()
    yer = {"niyet": hedef if hedef in _UZAY_NIYET else "kesif", "istek": istek}
    if _GIT_EKRAN.get(hedef):
        yer["ekran"] = _GIT_EKRAN[hedef]
    r = perform("roam", yer)
    if not r and kalktin:
        # She stood up a moment ago: the shell may still be finishing the stand (leaving a ledge, settling), and it
        # refuses a walk until it is done. Ask again until it accepts or the same engineering bound runs out.
        bitis = time.monotonic() + KALKMA_BEKLE_SN
        while not r and time.monotonic() < bitis:
            time.sleep(0.05)
            r = perform("roam", yer)
    if not r:
        with _LOCK:
            if _S.yuruyus.get("id") == istek:
                _S.yuruyus.update(durum="engellendi", neden="beden yürüyüşü kabul etmedi")
        return False, "yürüyemedin (beden şu an yürüyüşü kabul etmedi)"
    if isinstance(r, dict) and r.get("durum") in _YURUYUS_DURUMLARI:   # eşzamanlı kabuk (araç/sahte) sonucu hemen
        note_walk(istek, str(r["durum"]), str(r.get("neden") or ""))
    ev.wait(YURUYUS_BEKLE_SN)
    with _LOCK:
        y = dict(_S.yuruyus) if _S.yuruyus.get("id") == istek else {}
    durum, neden = str(y.get("durum") or ""), str(y.get("neden") or "")
    yer_tr = _YER_TR.get(hedef, "")
    if durum in ("yola_cikti", "vardi"):
        engaged(0.25)
        return True, (f"{yer_tr} vardın" if durum == "vardi"
                      else f"{yer_tr} doğru yürümeye başladın (henüz varmadın; varınca bilinç bloğunda görünür)")
    if durum in ("yer_yok", "engellendi", "yarida"):
        return False, f"{yer_tr} gidemedin ({neden or durum})"
    return False, "beden yürüyüşe başladığını bildirmedi (yürüyüp yürümediğin belli değil)"


def move_on_request(hedef: str, ciddi: bool = False, rng: random.Random | None = None) -> tuple[bool, str]:
    """Eray Lucy'den doğrudan bir yere/ekrana geçmesini istedi (Anlama; kelime değil). Davetten farkı (§2.16): istek
    neredeyse her zaman yapılır; geri çevirme yalnız bir iç sebeple (öfke, küslük) ve o hissin gücüyle olasılıklı;
    Eray ciddiyse (Anlama `ciddi`) asla. Yürüyüş gezinmeyle aynı yoldan (`perform("roam", …)`, istenen ekran yönüyle);
    dönüş kabuğun gerçek cevabıdır (o yönde ekran yoksa dürüst başarısızlık), varış sonra kabuktan gelir. Dönüş:
    (yapıldı mı, sonuç metni)."""
    if hedef not in _GIT_EKRAN and hedef not in _UZAY_ISTEGI:   # the space places walk the same `_yuru` path (kaynak "istek")
        return False, f"bilinmeyen yer: {hedef}"
    if not ciddi:
        guc, neden = _ret_istegi()
        if guc > 0.0 and (rng or _RNG).random() < guc:
            _decide_log("istek geri çevrildi", f"{hedef}: {neden}")
            return False, f"istemedin ({neden})"
    ok, sonuc = _yuru(hedef, "istek")
    _decide_log("istekle yürüdü" if ok else "istekle yürüyemedi", f"{hedef}: {sonuc}")
    return ok, sonuc


def _body_screen() -> str:
    """The monitor the body is on now (self_state `place`, written by the shell), or ""."""
    try:
        from core import self_state
        return str(((self_state.get() or {}).get("place") or {}).get("screen") or "")
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        _swallowed()
        return ""


def _uzay_yeri_sozu(y: dict) -> str:
    """For a space place (`_UZAY_NIYET`): the spot the shell actually resolved, in her words ("sağ monitörün sağ alt
    köşesine"); "" when the walk was not one, or the shell recorded nothing since the request."""
    if y.get("hedef") not in _UZAY_NIYET:
        return ""
    try:
        from body import destinations

        s = destinations.son_yer(str(y["hedef"]), float(y.get("at") or 0.0) - 1.0)
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return ""
    return str((s or {}).get("yone") or "")


def son_yuruyus() -> dict:
    """The last asked walk as the shell reported it ({id, hedef, kaynak, at, durum, neden}; {} when none): the evidence
    reader of `core/mind/body_fiils` (the chase follows each leg's real outcome)."""
    with _LOCK:
        return dict(_S.yuruyus)


def yuruyus_satiri(now: float | None = None) -> str:
    """Her walk facts for her snapshot: the last asked walk (`_yuruyus_ham`). His requests that still stand are holds
    (`core/mind/rapport`), shown to her in their own block."""
    return _yuruyus_ham(now)


def _yuruyus_ham(now: float | None = None) -> str:
    """Son istekli yürüyüşün kabuktan gelen gerçek durumu, Lucy'nin bilmesi için (sayısız; yalnız az önceki). Varış
    yalnız kabuk doğruladıysa "vardın"; gidemediyse "gideceğini söyleme". Yoksa/eskidiyse ""."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        y = dict(_S.yuruyus)
    if not y or t - float(y.get("at") or 0.0) > CHAT_RECENT_SEC:
        return ""
    yer = _YER_TR.get(str(y.get("hedef") or ""), "bir yere")
    yer = _uzay_yeri_sozu(y) or yer
    kim = {"kendi_sozu": "kendin söylediğin gibi", "kendi_karari": "kendi isteğinle"}.get(
        str(y.get("kaynak") or ""), "Eray'ın isteğiyle")
    neden = str(y.get("neden") or "")
    neden = f" ({neden})" if neden and not re.search(r"\d", neden) else ""
    durum = y.get("durum")
    if durum == "yola_cikti":
        return f"{kim} {yer} doğru yürüyorsun; henüz varmadın."
    if durum == "vardi":
        # The body has since been moved to another monitor (carried, walked back): the arrival is history and
        # would contradict the Beden line ("zaten oradayım" while on the other screen; L-X1 2026-11-22).
        ekran = str(y.get("varis_ekran") or "")
        if ekran and _body_screen() not in ("", ekran):
            return ""
        return f"{kim} {yer} yürüdün ve vardın."
    if durum == "yarida":
        return f"{kim} {yer} yürümeye başlamıştın ama varmadan durdun{neden}."
    if durum in ("yer_yok", "engellendi"):
        return f"{kim} {yer} gitmeye çalıştın ama gidemedin{neden}. Gittiğini ya da gideceğini söyleme."
    return ""


# ---------------------------------------------------------------- kendi sözü (söz = eylem, §2.16)
# Lucy'nin kendi sohbet cevabı bedenini ŞİMDİ bir yere götürecekse (davet / istek olmadan) bunu kendisi beyan eder:
# cevabının sonuna `[yuru: hedef]` irade etiketi yazar (Eray 2026-11-22; ek model çağrısı yok). Etiket sesli okunmaz,
# panelde görünmez (`will.IRADE_ETIKETLERI`). Burada yalnız etiketin sözdizimi okunur (biçim işi: Lucy'nin kendi
# yapısal çıktısı; Eray'ın sözü okunmaz, ADR-043). Yürüyüş başlamadıysa başlatılır; yapılamazsa bilinç bloğu
# "gidemedin, gittiğini söyleme" der (düzeltme Lucy'nin kendi sözüyle). Etiket yalnız beden yürüyebilirken öğretilir.
_YURU_RE = re.compile(r"\[\s*y[uüUÜ]r[uüUÜ]\s*:\s*([a-zA-Z_]{3,20})\s*\]")
# The places a `[yuru: …]` tag names and what each really does: the ONE table of the hand's vocabulary (`_GIT_EKRAN` +
# `_UZAY_NIYET` resolve them; Eray's quick-lane `git` targets are the same ids, `schema.GIT_HEDEFLERI`). The teaching line below
# is generated from it, so a place the hand can go is a place the line lists. `imlece_git` is her own chase (offered by
# `body_fiils.UZAY_FIILLERI`), not a place Eray asks for, so it is not listed here.
_YER_ACIKLAMA = {
    "sol_ekran": "sol monitöre geçmek", "sag_ekran": "sağ monitöre geçmek", "diger_ekran": "diğer monitöre geçmek",
    "bos_yer": "tur atmak, boş bir yere",
    "kenara_cekil": "Eray'ın penceresinden ve imlecinden uzak bir köşeye",
    "ortaya_gel": "ekranın açık ortasına", "yaklas": "Eray'ın çalıştığı pencerenin yanına",
}


def yer_etiketleri() -> tuple[str, ...]:
    """The place ids the tag takes for Eray's requests (the table's order; each is resolvable by the hand)."""
    return tuple(y for y in _YER_ACIKLAMA if y in _GIT_EKRAN or y in _UZAY_NIYET)


_SEAT_TR = {"sitting": "oturuyorsun", "ledge_sitting": "pencere kenarında oturuyorsun", "lying_side": "yan yatıyorsun",
            "sulking": "küs duruşundasın"}


def yuru_satiri(seat: str = "") -> str:
    """The teaching line of the walk tag, generated from the vocabulary table: a description of the hand, same text while she
    stands. The seat clause is a fact about HER body now and is said only while she really is seated / lying (it used to be
    said every turn and was the one place where sitting and `[yuru:]` meet; rehearsal wave2d/2e: a sit request often got an
    unasked walk written after the sit tag)."""
    yerler = yer_etiketleri()
    acik = "; ".join(f"{y} = {_YER_ACIKLAMA[y]}" for y in yerler)
    clause = f"{_SEAT_TR.get(seat, 'bu duruştasın')}: yürürsen beden seni önce kaldırır; " if seat else ""
    return (f"Bedenin şu an yürüyebilir ({clause}yapamazsa bedenin sana söyler). "
            "Cevabında bedenini ŞİMDİ bir yere götüreceğini söylüyorsan (kendi kararınla ya da Eray'ın isteğini kabul ederek) "
            f"cevabının en sonuna [yuru: {'|'.join(yerler)}] yaz (biri; sesli okunmaz; {acik}). "
            "Etiket sözle de sözsüz de çalışır. "
            "Ör.\"Tamam, sağa geçiyorum. [yuru: sag_ekran]\". Etiketsiz söz eylem değildir: "
            "\"geçiyorum\" deyip etiketi yazmazsan bedenin kıpırdamaz ve söylediğin olmaz. Sonraki bir plan, şaka "
            "ya da gitmeyeceğini söylemek için yazma.")


# Bilinç bloğunda (dinamik kısım; statik önek değil) beden yürüyebilirken eklenen sabit satır — her tur aynı metin.
# y1-final ask_move_serious: anlama yarım kalınca Lucy "Sağa geçiyorum" deyip etiketi yazmadı → kıpırdamadı. Kural
# Eray'ın isteğini kabul ettiği cevabı da kapsar (yürüyüş zaten başladıysa etiket çift yürüyüş açmaz: bind_own_words).
YURU_SATIRI = yuru_satiri()


def _yuru_satiri_simdi() -> str:
    """The walk line for her body as it is now: the standing text while she stands, with the seat fact while she is seated / lying."""
    try:
        from core import posture

        cur = str(posture.current() or "")
        return yuru_satiri(cur) if cur in posture.SEATED and cur != "sleeping" else YURU_SATIRI
    except (ImportError, AttributeError, KeyError, ValueError, OSError):
        _swallowed()
        return YURU_SATIRI


def _soz_yurur_mu(oturuken: bool = False) -> bool:
    """`oturuken`: binding her own `[yuru:]` word (not teaching the tag) also accepts a seat she can stand up from
    (`_yuru` stands her up first and says so if it cannot); asleep / held / falling still cannot."""
    try:
        from core import posture, state_manager

        with _LOCK:
            kayitli = "roam" in _S.callbacks
        cur = posture.current()
        durus_ok = cur == "standing" or (oturuken and cur in posture.SEATED and cur != "sleeping")
        return kayitli and _yasam_acik() and state_manager.can("roam") and durus_ok
    except (ImportError, AttributeError, KeyError, ValueError, OSError):
        _swallowed()
        return False


def _oturdu_bu_turda(since: float) -> bool:
    """Did she enter the seat she is in now at/after `since` (Eray's last word)? From the posture authority's own log
    (an accepted change into the current posture); nothing is read from words."""
    try:
        from core import posture

        cur = posture.current()
        if cur not in posture.SEATED:
            return False
        for h in reversed(posture.get_machine().recent(8)):
            if float(h.get("ts") or 0.0) < since:
                break
            if h.get("accepted") and h.get("requested") == cur:
                return True
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
    return False


def _code_moves() -> bool:
    """The rollback switch `beden.anlama_oynatir` (default off): the understanding moves her body in code."""
    try:
        from core import config

        return bool(config.get("beden.anlama_oynatir"))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return False


def _settle_own_pose() -> None:
    """She wrote a posture tag and then a walk: her two tags run in the order she wrote them (no code arbitration). The posture
    tag acts in the reply stream, ahead of the end-of-reply walk tag; only physics is waited for here: the shell may still be
    applying the pose, and the walk must start from the body's real state (a seat she entered: `_yuru` stands her up first,
    because standing up and walking is what she wrote). Bounded by the same engineering wait as a stand-up."""
    try:
        from core import posture
        from core.mind import gesture

        act = gesture.posture_act()
        pose = str(act.get("pose") or "")
        if not act.get("ok") or act.get("by") != "tag" or pose not in posture.SEATED:
            return
        bitis = time.monotonic() + KALKMA_BEKLE_SN
        while posture.current() != pose and time.monotonic() < bitis:
            time.sleep(0.05)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()


def _settle_own_clip() -> None:
    """She wrote a clip tag (a nod) and then a walk: the walk starting cuts a full-body clip short (`action_done` ok False,
    "hareket yarıda kesildi"), so her two tags run in the order she wrote them: the walk starts when the clip has ended. The end is
    the body's own report (`action_ledger.outcome`: done / failed / expired); the bound is the ledger's pending expiry (the
    clip's own length plus engineering slack), no timer of ours decides anything."""
    try:
        from core.mind import action_ledger, gesture

        for cid, since in gesture.clips_sent_this_exchange():
            bitis = time.monotonic() + action_ledger.PENDING_TTL_SEC
            while time.monotonic() < bitis and action_ledger.outcome(cid, since - 0.5)[0] == "pending":
                time.sleep(0.05)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()


def _posture_after_walk(raw: str) -> str:
    """Her own posture tag written AFTER her `[yuru:]` tag in the same reply (walk first, then sit): the walk tag cuts the
    sentence for the stream (`speech._wrap_directives` mutes everything after a will tag), so the posture waits for the walk to
    end. Her tag as written; "" when none (or her posture hand is off)."""
    m = _YURU_RE.search(str(raw or ""))
    if not m:
        return ""
    try:
        from core.lucy_presence import parse_directives
        from core.mind import gesture

        _clean, action, _emo = parse_directives(str(raw)[m.end():])
        return str(action) if action and gesture.own_posture(str(action)) else ""
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return ""


def _yuru_engeli(hedef: str) -> str:
    """Why a walk tag of hers cannot start now, as her fact (the bare guard says only "no")."""
    try:
        from core import posture

        cur = posture.current()
        with _LOCK:
            kayitli = "roam" in _S.callbacks
        if not kayitli:
            return "beden şu an yürüyemiyor"
        if cur in _KALKAMAZ_DURUS:
            return _KALKAMAZ_DURUS[cur]
        return _roam_engeli("kendi_sozu") or "beden şu an yürüyemez"
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return "beden şu an yürüyemez"


def walk_tag(raw: str) -> str:
    """Cevaptaki `[yuru: hedef]` etiketinin hedefi (geçersiz / yok → ""). Biçim işi."""
    m = _YURU_RE.search(str(raw or ""))
    hedef = m.group(1).casefold() if m else ""
    return hedef if hedef in _GIT_EKRAN or hedef in _UZAY_NIYET else ""


def bind_own_words(text: str, now: float | None = None) -> tuple[bool, str]:
    """Lucy'nin ham sohbet cevabı (etiketli): `[yuru: hedef]` beyan ettiyse ve bu cevabın turunda beden zaten
    yürümediyse yürüyüş başlatılır (`_yuru`, kaynak `kendi_sozu`; Lucy'nin kendi kararı, öfke/küslük reddi yok).
    Etiket yoksa hiçbir şey yapılmaz (model çağrısı yok). Dönüş: (bağlandı mı, sonuç)."""
    hedef = walk_tag(text)
    if not hedef:
        return False, "yürüme etiketi yok"
    from core.mind import gesture

    # A walk Eray asked for in this exchange (`git` quick item, a fact of the understanding) that her tag now carries out is
    # his request answered by her: it keeps the source `istek` (the quiet hours never held back a walk he asked for). No dice.
    kaynak = "istek" if gesture.git_asked() else "kendi_sozu"

    def _bitti(ok: bool, sonuc: str) -> tuple[bool, str]:
        gesture.note_body_act("git", hedef, ok, sonuc)   # the true outcome of her tag, for his request's fact
        return ok, sonuc

    if not _soz_yurur_mu(oturuken=True):
        neden = _yuru_engeli(hedef)
        _yuruyus_reddi(hedef, kaynak, neden)   # her next snapshot says she did not go (she wrote the tag; nothing happened)
        _decide_log("kendi sözü", f"{hedef}: yürümedi ({neden})")
        return _bitti(False, neden)
    t = time.time() if now is None else float(now)
    with _LOCK:
        son = float(_S.son_yuruyus_at or 0.0)
        eray_sozu = float(_S.last_chat or 0.0)
    # Bu cevabın turunda (Eray'ın son sözünden beri) beden zaten yürümeye başladıysa söz eylemle uyuşur.
    if son and son >= eray_sozu and t - son < CHAT_RECENT_SEC:
        return _bitti(False, "zaten yürüdü (davet / istek / kendi gezinmesi); söz eylemle uyuşuyor")
    # Her tags run in the order she wrote them. Posture first, walk second: the pose is in place (physics) and `_yuru` stands her
    # up to walk. Walk first, posture second: the posture waits for the walk to end (`_yuruyus_sonrasi_yap`).
    _settle_own_pose()
    _settle_own_clip()
    sonra = _posture_after_walk(text)
    if sonra:
        with _LOCK:
            _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = sonra, ""   # bound to its walk's id when `_yuru_kabuk` creates it
    if _code_moves() and eray_sozu > 0.0 and _oturdu_bu_turda(eray_sozu):
        # Rollback path only (`beden.anlama_oynatir`: the understanding sits her in code). The reply is composed in
        # parallel with Understanding, from the body as it was when the turn began; she sat (what he asked,
        # `soul/self_control`) after that, so this tag was not written knowing she sits. It is not her decision about
        # the seat: no stand-up, and her next snapshot says so (live 2026-12-12: the seat ended in 1 s).
        neden = "bu turda oturdun; cevabın oturmadan önceki görüşünle yazıldığı için yürümedin"
        _yuruyus_reddi(hedef, "kendi_sozu", neden)
        _decide_log("kendi sözü", f"{hedef}: yürümedi ({neden})")
        with _LOCK:
            _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = "", ""
        return _bitti(False, neden)
    ok, sonuc = _yuru(hedef, kaynak, bagla=bool(sonra))
    with _LOCK:
        if _S.yuruyus.get("kaynak") == kaynak and _S.yuruyus.get("durum") == "istendi":
            _S.yuruyus.update(durum="engellendi", neden=sonuc)
        if not ok and _S.yuruyus_sonrasi:
            etiket, _S.yuruyus_sonrasi, _S.yuruyus_sonrasi_id = _S.yuruyus_sonrasi, "", ""   # the walk never began: the posture written after it is not done
        else:
            etiket = ""
    if etiket:
        gesture.note_posture_act(etiket, False, "yürüyüş başlamadı, yürüyüşten sonra yapacaktın")
    _decide_log("kendi sözü", f"{hedef}: {'yürüdü' if ok else 'yürüyemedi'} ({sonuc})")
    return _bitti(ok, sonuc)


def _run_bg(fn: Callable[[], object], name: str) -> None:
    threading.Thread(target=fn, daemon=True, name=name).start()


def note_reply(raw: str) -> bool:
    """Sohbet cevabı kaydedilirken (`core/turn/speech.remember_reply`, ham metin): `[yuru:]` etiketi varsa yürüyüş
    arka planda bağlanır (kabuk raporu beklenir; tur bekletilmez). Dönüş: bağlama başlatıldı mı."""
    if not walk_tag(raw):
        return False
    _run_bg(lambda: bind_own_words(raw), "kendi-sozu")
    return True


def can_walk() -> tuple[bool, str]:
    """Can her body walk now? Hard limits only: a roam performer is registered, Eray's "stay put" rule
    (`state_manager.can("roam")`), she is standing, no heavy work holds her."""
    with _LOCK:
        kayitli = "roam" in _S.callbacks
    if not kayitli:
        return False, "beden şu an yürüyemiyor"
    try:
        from core import body_views

        if body_views.desktop_hidden():
            return False, "bedenin şu an web sayfasında görünüyor; masaüstünde değilsin, orada yürüyemezsin"
    except ImportError:
        _swallowed()
    try:
        from core import posture

        _engel = _roam_engeli("self")
        if _engel:
            return False, _engel
        if posture.current() != "standing":
            return False, "ayakta değilsin (önce kalkman gerekir)"
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
    try:
        from core.mind import body_urge, urges

        if body_urge.heavy_work(urges.floor_state()):
            return False, "ağır bir iş yapıyorsun"
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
    return True, ""


def walk_to(hedef: str, kaynak: str = "kendi_karari") -> tuple[bool, str]:
    """Her decided walk to a screen place (`_GIT_EKRAN`): the shell's real answer (started / no place / blocked)."""
    if hedef not in _GIT_EKRAN and hedef not in _UZAY_NIYET:
        return False, f"bilinmeyen yer: {hedef}"
    ok, neden = can_walk()
    if not ok:
        return False, neden
    ok, sonuc = _yuru(hedef, kaynak)
    _decide_log("yürüdü" if ok else "yürüyemedi", f"{hedef} ({kaynak}): {sonuc}")
    return ok, sonuc


def roam() -> tuple[bool, str]:
    """Her decided free roam (the shell picks the spot): started -> the `hareket` urge is spent."""
    ok, neden = can_walk()
    if not ok:
        return False, neden
    if perform("roam", {"niyet": "kesif"}):
        note_moved("hareket", "moved")
        engaged(0.25)
        _decide_log("gezindi", "kendi kararı")
        return True, "dolaşmaya başladın"
    note_moved("hareket", "blocked")
    return False, "beden gezinmeyi kabul etmedi"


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


def allows_motion(kind: str, ctx: Context | None = None) -> tuple[bool, str]:
    """kind 'roam': can the body walk now (`can_walk`; whether she walks is her decision)."""
    if kind != "roam":
        raise ValueError(f"bilinmeyen hareket türü: {kind}")
    return can_walk()


def register(**callbacks: Callable[..., object]) -> None:
    """roam(yer) / jest(id) / audible() — the modules that perform register here (`audible`: is her voice playing
    now, the speaker's live flag)."""
    with _LOCK:
        _S.callbacks.update({k: v for k, v in callbacks.items() if callable(v)})


def _call(name: str, *args) -> bool:
    return bool(perform(name, *args))


def perform(ad: str, *args) -> object:
    """Run a registered performer and return its raw result (the actuators read their evidence from it). Not
    registered or failed -> None (the failure is logged, never leaks)."""
    with _LOCK:
        fn = _S.callbacks.get(ad)
    if fn is None:
        return None
    try:
        r = fn(*args)
    except Exception:  # kayıtlı geri çağrı yabancı koddur (kabuk, ses, beyin): türü bilinemez
        _swallowed(f"perform {ad}")
        return None
    if ad == "roam" and r:
        with _LOCK:
            _S.son_yuruyus_at = time.time()   # beden yürümeyi kabul etti (kendi sözünü bağlama: zaten yürüdü)
    return r


def _triggers(ctx: Context) -> list[tuple[str, str]]:
    """This step's triggers, structural: `(kind, text)`. The kind wakes her loop (`etkinlik_degisti`, `bosa_dustu`,
    `sohbet_bitti`, `ilginc_an`, `sikilma`); the text is the fact she reads (and a thought's reason)."""
    out: list[tuple[str, str]] = []
    with _LOCK:
        if _S.prev_activity and ctx.activity != _S.prev_activity:
            out.append(("etkinlik_degisti", f"etkinlik {_S.prev_activity}→{ctx.activity}"))
        _S.prev_activity = ctx.activity
        idle_flag = ctx.idle_sec >= _idle_threshold()
        if idle_flag and not _S.prev_idle_flag:
            out.append(("bosa_dustu", "kullanıcı boşa düştü"))
        _S.prev_idle_flag = idle_flag
        chat_flag = ctx.since_chat < CHAT_RECENT_SEC
        if _S.prev_chat_flag and not chat_flag:
            out.append(("sohbet_bitti", "sohbet bitti"))
        _S.prev_chat_flag = chat_flag
        if _S.interest and time.time() - _S.interest[0] < 6.0:
            nedenler = ", ".join(str(r) for r in tuple(_S.interest[2])[:3])
            out.append(("ilginc_an", f"ekranda dikkatini çeken bir an ({nedenler})" if nedenler else
                        "ekranda dikkatini çeken bir an"))
            _S.interest = ()
        bands = _boredom_params()[1]
        band = sum(1 for th in bands if boredom() >= th)
        if band > _S.boredom_band:
            out.append(("sikilma", f"sıkılma eşiği {bands[band - 1]:.1f}"))
        _S.boredom_band = band
    return out


def _autonomy_step() -> None:
    """Her own computer work (`core/mind/autonomy`): finished jobs close on evidence, a job Eray accepted starts.
    Off flag (G-SEC) -> nothing. Whether she starts her own goal is her life loop's decision (`is`)."""
    try:
        from core.mind import autonomy

        autonomy.tick(time.time())
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()


def _watch_step(ctx: Context) -> None:
    """Watching together ends on its own evidence (context gone, no look within the curiosity urge's lifetime)."""
    try:
        from perception import watch_activity

        if watch_activity.tick(ctx, time.time()):
            _uyandir("etkinlik_bitti", "Eray'la birlikte izlemen bitti")
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()


def _feed_motion(now: float) -> None:
    """Feed of the body urge `hareket` (CT1 B9): boredom and an empty monitor. Its firing wakes her loop."""
    from core.mind import body_urge

    with _LOCK:
        last, _S.motion_fed_at = _S.motion_fed_at, now
    body_urge.feed(last, now, boredom(now), body_urge.empty_monitor())


def _note_eray_state(ctx: Context) -> None:
    """Eray'ın ritmi (Lucy'nin hayatı; yalnız tür + zaman, başlık asla): uzaktaysa `yok`, değilse etkinliği. Aynı tür
    art arda yazılmaz (`life` birleştirir). Ritmin tek yazarı burası (varlık otoritesini o an okur)."""
    try:
        from core import presence
        from core.mind import life

        life.note_eray_state("away" if presence.state() == "away" else ctx.activity)
    except (ImportError, AttributeError, KeyError, OSError, TypeError, ValueError):
        _swallowed()


def _will_step(now: float) -> None:
    """Her wishes fade naturally (`will.decay`: a wish below the forgetting threshold closes; a grudge fades)."""
    from core.mind import will

    will.decay(now)


def _tanima_siniri(kind: str) -> None:
    """C6: the acquaintance book is evaluated on a boundary (no payload, D15; no lock held here)."""
    try:
        from core.mind import acquaintance

        acquaintance.on_boundary(kind)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()


def _uyandir(olay: str, ayrinti: str = "", durtu: str = "") -> None:
    try:
        from core.mind import self_loop

        self_loop.uyandir(olay, ayrinti, durtu)
    except ImportError:
        _swallowed()


def _durtu_alicilik(ch: str, ctx: Context) -> float:
    if ch in _SOZ_UYANDIRAN:
        ters = {c: i for i, c in _KANAL.items()}
        return receptivity(ters.get(ch, ch), ctx)
    if ch == "hareket":
        return body_receptivity("hareket", ctx)
    if ch == "dalma":
        return _dalma_receptivity(ctx)
    return 0.0


def _urge_wakes(ctx: Context, now: float) -> list[str]:
    """An urge rose: each waking channel is rolled with its receptivity (`_roll`; jest through its single roller
    `allows_gesture`). A fired channel wakes her life loop (`durtu`); the urge is spent by what she does with it
    (`self_loop`: acted -> spoke, let go -> silent). Returns the fired channels."""
    from core.mind import urges

    # No "talked less than N s ago" clock veto here (ADR-044): the conversation is already in the authorities the roll
    # reads. Speech channels: `urges.should_fire` (floor holder Eray/Lucy -> never; a weak urge waits under the decaying
    # conversation liveliness, a strong one may break through) and `receptivity` (`near`: attention is close to her
    # right after he spoke). Silent body channels are deliberately not floor-bound (`urges.SESSIZ_KANALLAR`).
    out: list[str] = []
    for ch in _UYANDIRAN_DURTULER:
        if ch == "jest":
            fired = allows_gesture(ctx, now)[0]
        else:
            with _LOCK:
                if urges.level(ch, now=now) <= 0.0:
                    _S.rolled[ch] = now
                    continue
            rec = _durtu_alicilik(ch, ctx)
            fired = rec > 0.0 and _roll(ch, rec, now)[0]
            with _LOCK:
                _S.ready.pop(ch, None)   # the roll memo is not needed: the level is the urge's state
        if fired:
            out.append(ch)
            _uyandir("durtu", durtu=ch)
    if out:
        _decide_log("dürtü", ", ".join(out))
    return out


def _kur() -> None:
    """One-time wiring (first tick): her own-space hooks + watcher, the posture subscriptions of body fatigue and the
    watching-together seats, the life loop's bus subscriptions."""
    with _LOCK:
        if _S.kurulu:
            return
        _S.kurulu = True
    for mod in ("core.mind.motion", "core.mind.body_fiils", "core.mind.self_loop", "core.mind.acquaintance"):
        try:
            __import__(mod)
        except ImportError:
            _swallowed()
    try:
        from core import own_space

        own_space.install()
    except (ImportError, AttributeError, OSError, ValueError, RuntimeError):
        _swallowed()


def _narrate() -> bool:
    try:
        from core import narration

        if narration.tick():
            _decide_log("anlattı", "anlatım dürtüsü")
            return True
    except (ImportError, RuntimeError, ValueError):
        _swallowed()
    return False


def tick() -> str:
    """One step: sense -> her own work's bookkeeping -> watching's end -> triggers (wake her loop) -> inner-state
    feeds -> urges that rose (wake her loop) -> Eray's narration mode.
    Returns "narration" when a narration line was spoken, else "" (what she does is her loop's, asynchronously)."""
    ctx = sense()
    _kur()
    _note_eray_state(ctx)
    _autonomy_step()
    _watch_step(ctx)
    trig = _triggers(ctx)
    for tur, metin in trig:
        _uyandir(tur, metin)
        if tur == "sohbet_bitti":
            _tanima_siniri("sohbet_bitti")
    now = time.time()
    _feed_boredom(now)
    for feed in (_feed_motion, _feed_jest, _feed_dalma, _will_step):
        try:
            feed(now)
        except (ImportError, KeyError, OSError, ValueError, TypeError):
            _swallowed()
    if _yasam_acik():
        try:
            _urge_wakes(ctx, now)
        except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
            _swallowed()
    return "narration" if _narrate() else ""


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
    davet = davet_satiri()
    if davet:
        parts.append("- " + davet)
    yuruyus = yuruyus_satiri()
    if yuruyus:
        parts.append("- " + yuruyus)
    if _soz_yurur_mu(oturuken=True):   # `[yuru:]` etiketi yalnız beden yürüyebilirken öğretilir (oturuyorsa kalkıp yürür; dinamik blokta)
        parts.append("- " + _yuru_satiri_simdi())
    b = float(d["boredom"])
    if b >= 0.4:
        # Sayı değil his (ADR-031): model "0.4" görüp sebep uydurmasın.
        parts.append("- " + ("Epey sıkıldın" if b >= 0.7 else "Biraz sıkılmaya başladın")
                     + " (bir süredir seninle ilgilenen olmadı).")
    return "\n".join(parts)


def note_interest(score: float, reasons=()) -> None:
    """Omni-Watch ilginç bir an yakaladı: bir sonraki tick'te tetik olur, sıkılma biraz düşer; an, gücü
    oranında yorum dürtüsünü besler."""
    with _LOCK:
        _S.interest = (time.time(), float(score), tuple(reasons))
    engaged(0.3)
    from core.mind import urges

    amount = max(0.0, float(score)) * urges.params()["besleme"]["ilginc_an"]
    urges.feed("yorum", amount, "ilginç an: " + ", ".join(str(r) for r in tuple(reasons)[:3]))
    feed_event("jest", "jest_ilginc", max(0.0, float(score)), "ilginç an")   # C5 G1: a body reaction may follow


def _seyirci_acik() -> bool:
    """`seyirci.enabled` (default OFF): the instant spectator's moment path. Unreadable -> off."""
    try:
        from core import config

        return bool(config.get("seyirci.enabled"))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def _seyirci_log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "seyirci", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def moment(ani: dict) -> bool:
    """Instant spectator (SPECTATOR_DESIGN 3.3): a sudden moment on his screen / in his sound (`SAHNE_ANI`, facts from
    `perception/fast_sense`). It feeds her own urges the way a notable moment does (`note_interest`: `yorum` and `jest`),
    then rolls the `yorum` channel AT ONCE with the existing dice (`_roll`, receptivity of watching: the same probability
    law as the tick, event-driven; no clock, no quota). A fired roll wakes her life loop with this moment (`seyir_ani`,
    carrying the facts and the frame id): the look, and whatever she says or does, is HER decision there. While Eray's
    narration mode runs the moment only feeds that urge (one speaker per moment). Flag off -> nothing at all.
    Returns True when her life loop was woken."""
    if not _seyirci_acik() or not isinstance(ani, dict):
        return False
    try:
        guc = max(0.0, min(1.0, float(ani.get("guc") or 0.0)))
    except (TypeError, ValueError):
        return False
    if guc <= 0.0:
        return False
    ani_id = str(ani.get("ani_id") or "")
    tur = str(ani.get("tur") or "")
    now = time.time()
    try:
        from core import narration

        if narration.narrating():
            narration._feed(guc, f"seyir ani {ani_id}")
            return False
    except (ImportError, RuntimeError, ValueError, AttributeError):
        _swallowed()
    if not _yasam_acik():
        return False
    why = f"seyir ani: {tur} {guc:.2f}"
    feed_event("yorum", "ilginc_an", scale=guc, reason=why, now=now)
    feed_event("jest", "jest_ilginc", scale=guc, reason=why, now=now)   # a body reaction may follow (as `note_interest`)
    rec = receptivity("watch", last_context())
    with _LOCK:
        was_ready = "yorum" in _S.ready   # a firing the tick already made stays the tick's
    fired = rec > 0.0 and _roll("yorum", rec, now, event=True)[0]
    with _LOCK:
        if not was_ready:
            _S.ready.pop("yorum", None)   # the roll memo is not needed: the level is the urge's state (as `_urge_wakes`)
    if not fired:
        _seyirci_log(f"uyanmadi ani={ani_id} tur={tur} guc={guc:.2f} alicilik={rec:.3f}")
        return False
    _seyirci_log(f"uyandi ani={ani_id} tur={tur} guc={guc:.2f} alicilik={rec:.3f} durtu=yorum")
    try:
        from core.mind import self_loop

        self_loop.uyandir("seyir_ani", durtu="yorum", now=now, ani=ani)
    except ImportError:
        _swallowed()
        return False
    return True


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
    _bus.subscribe(_bus.SAHNE_ANI, lambda **p: moment(p), module="initiative")
except Exception:
    _swallowed()
# Rakip YZ olayının (`screen.rival_ai`) tek abonesi duygunun sahibi soul/jealousy_guard'dır (C3; tek besleme).
# Eskiden abonelik buradaydı; initiative yüklendiği her yerde (sesli kip dahil) sahibi de yüklü olsun diye modül
# burada yüklenir.
try:
    from soul import jealousy_guard as _jealousy_guard  # noqa: F401 — yüklenince abone olur
except ImportError:
    _swallowed()
