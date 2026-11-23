"""İnisiyatif motoru — Lucy'nin KENDİLİĞİNDEN davranışlarının tek karar yeri.

Katı bir "sessiz mod" yok. Lucy, kullanıcının o an ne yaptığına (etkinlik), kendi
sıkılmasına ve kullanıcının ricasına bakarak kendisi karar verir:

  * kıpırdanma / jest   — en serbest; izlerken bile yerinde hafif olabilir
  * ekranda gezinme     — yalnız kullanıcı meşgul değilken ve Lucy sıkılmışken
  * iç ses / ekran yorumu — izlerken yalnız uygun anda ve rica yoksa
  * kullanıcıya laf atma — yalnız çok sıkılmışken VE bölünebilir bir anda

Rastgele ya da sabit aralıklı zamanlayıcı YOK: `tick()` yalnız durumu yoklar; davranış
ancak bir dürtü olgunlaştığında ya da bir OLAY olduğunda (etkinlik değişti, kullanıcı boşa düştü,
sohbet bitti, sıkılma bir eşiği geçti, varlık değişti) ve koşullar uygunsa olur.

Y1 yaşam motoru (ADR-058): olgunlaşma "aklına geldi" anıdır, NE yapılacağını fayda hakemi seçer (`core/mind/arbiter`
+ `core/mind/advertisers`): tick'te tek karar (söz, gezinme, hatırlama, kendi işi, hiçbir şey), kapıda (VoiceGate →
`allows_speech`) yeni olgunlaşan söz kanalı için "şimdi bu söz mü, başka bir şey mi?". Sabit sıra yoktur. Sigorta
`yasam.v1` kapalıyken Lucy kendiliğinden hiçbir şey başlatmaz (Eray'ın kabul ettiği iş hariç: onun isteğidir).

"Sus" bir RİCADIR (ADR-044): `core/mind/rapport` tutar, Lucy kabul ettiği bir söz olarak; durumu bitince (başka
video, başka iş, gün dönünce) ya da "konuşabilirsin" ile biter. Sönme süresi sabiti yoktur. Eray'ın "daha çok yorum
yap" gibi ricaları da aynı yerden gelir (`rapport.tilt`). Dokunma gibi kullanıcının başlattığı tepkiler bu motora
tabi değildir.

Dürtü motoru (Adım 3): kendiliğinden söz `core/mind/urges` zemininden geçer. Zemin Eray'da ya da
Lucy'de iken hiçbir niyet konuşamaz; VoiceGate zemini atomik talep eder (`claim_floor`) ve sözden hemen önce yeniden
denetler. Söz, kanalın dürtüsü ateşlenince doğar: `p = 1 - exp(-k · düzey · alıcılık · dt)`; alıcılık (`receptivity`)
Eray'ın dikkat olasılığıdır (varlık, etkinlik, son etkileşim, rica eğimi, konuşma yorgunluğu). Bu modül dürtülerin
olay girişlerini yazar (ilginç an → yorum, sıkılma → seslenme).

Beden (CT1 B9): gezinme tetiğe ve Eray'ın yokluğuna bağlı değildir; `hareket` dürtüsü (sessiz kanal,
zemine tabi değil) her tick beslenir ve `body_receptivity` ile yuvarlanır (`core/mind/body_urge`); yer kabukta
(`body/destinations`).
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import contextlib
import contextvars
import math
import random
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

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
IDLE_SEC = 180.0            # bu kadar girdi yoksa "boşta"
CHAT_RECENT_SEC = 90.0      # son sohbetten bu kadar süre "lucy_ile"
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
# Kaynağı dürtü motoruna bağlanmış kanallar: bunlarda söz `urges.should_fire` ile doğar. Kaynakları: sıkılma →
# seslenme (tick), sahne / ilginç an / Ekran Durumu olayı → yorum (watch_react, Omni), düşünce → iç ses
# (inner_monologue → private_voice), anlatım kipi + ekran değişimi → anlatım (narration), ilişki → kıskançlık (CT1 B2:
# Eray Lucy'nin işini başkasına yaptırıyor ya da rakip YZ öndeyken seslenmesini yanıtsız bırakıyor →
# soul/jealousy_guard; rakip penceresi yalnız bağlam), Lucy'nin istekleri → öneri
# (core/mind/will: doğan istek bir kez, yaşayan en güçlü istek tick'te sürekli). Hepsi motorda; beslenmeyen bir kanal
# buraya eklenirse Lucy o türde tamamen susar. Step 5 MM5: Eray'ın biten arka plan işi → haber (görev masası besler;
# `core/task_engine/hooks` hakeme `gorevler` seçeneğini kaydeder).
_DURTU_KANALLARI = frozenset({"seslenme", "yorum", "ic_ses", "anlatim", "kiskanclik", "oneri", "haber"})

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
    callbacks: dict = field(default_factory=dict)  # speak / think / recall / roam / jest / audible
    interest: tuple = ()   # (zaman, skor, nedenler) — Omni-Watch'tan son ilginç an
    loaded: bool = False
    rolled: dict = field(default_factory=dict)   # kanal → son ateşleme denemesi (dt'nin başı)
    ready: dict = field(default_factory=dict)    # kanal → (ateşlendiği an, o anki alıcılık); söylenene/sönene dek
    fed_at: float = 0.0                          # sıkılma beslemesinin son anı
    desire_fed_at: float = 0.0                   # istek (öneri) beslemesinin son anı
    motion_fed_at: float = 0.0                   # hareket (beden) beslemesinin son anı (CT1 B9)
    jest_fed_at: float = 0.0                     # C5 G1: last emotion feed of the gesture urge
    dalma_fed_at: float = 0.0                    # C5 G1: last boredom feed of the mind-wandering urge
    unheeded: tuple = (0.0, 0.0)                 # (düzey, an): cevapsız seslenmeden kalan "umursanmadım" duygusu
    thought_now: bool = False                    # bu adımın tetiği zaten bir düşünce doğurdu (bir anda tek düşünce)
    # Eray'ın gezinme daveti (§2.16 söz = eylem): {bekliyor, at, sonuc ("gitti" | "kalmadi" | ""), neden}
    davet: dict = field(default_factory=dict)
    # Son istekli yürüyüş (Eray'ın doğrudan isteği ya da Lucy'nin kendi sözü): {id, hedef, kaynak, at, durum, neden};
    # durum kabuktan gelir (`note_walk`): istendi → yola_cikti → vardi | yarida; ya da yer_yok | engellendi.
    yuruyus: dict = field(default_factory=dict)
    yuruyus_ev: threading.Event | None = None
    son_yuruyus_at: float = 0.0                  # beden son yürüyüş komutunu kabul ettiği an (kendi söz bağlama)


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


def _spoke_relief(channel: str, legacy: float) -> float:
    """Söylenen kendiliğinden sözün sıkılmayı giderme payı (persona `ic_dunya.sikilma.soz_giderir`)."""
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
    arbiter = sys.modules.get("core.mind.arbiter")   # Y1 Task 6: açık söz deneyimi cevapsız sayılmaz
    if arbiter is not None:
        _hakem("Eray'ın sözü", arbiter.note_user_turn)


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


# C4 tepe anı (ADR-051): izleme yorumunun üretildiği an, anın gücü bu bağlam değişkeninde taşınır (`watch_react`
# `_say_and_note` etrafında kurar, finally'de geri alır). Başka söz ne çalabilir ne bayat tepe devralır; kalıcı
# global durum yok. VoiceGate (kilitli çekirdek) aynı iş parçacığında `allows_speech(intent)` çağırdığı için ctx taşır.
_WATCH_MOMENT: contextvars.ContextVar[float] = contextvars.ContextVar("lucy_watch_moment", default=0.0)


@contextlib.contextmanager
def watch_moment(strength):
    """`with watch_moment(guc):` — içindeki `watch` söz kararı anın gücünü (0..1) görür; çıkışta kesin sıfırlanır."""
    try:
        g = float(strength)
    except (TypeError, ValueError):
        g = 0.0
    g = max(0.0, min(1.0, g)) if math.isfinite(g) else 0.0
    token = _WATCH_MOMENT.set(g)
    try:
        yield g
    finally:
        _WATCH_MOMENT.reset(token)


def _peak_openness(an_gucu) -> float:
    """Tepe anın dikkat açıklığı: an_gucu ^ tepki_us (0..1); okunamazsa 0 (an etkisiz)."""
    try:
        from core.mind import urges

        us = float(urges.params()["merak"]["tepki_us"])
        a = max(0.0, min(1.0, float(an_gucu)))
        return a ** us if us > 0.0 and math.isfinite(us) else 0.0
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return 0.0


_PEAK_ACTIVITIES = frozenset({"oyun", "izliyor"})   # spec §7/E3: peak reactions belong to watching contexts


def _watching_context(activity: str) -> bool:
    """Peak opening applies only while Eray plays/watches or Lucy is in her `izle` verb; focused work (an error
    screen while coding) stays near its base receptivity."""
    if activity in _PEAK_ACTIVITIES:
        return True
    try:
        from perception import watch_activity

        return watch_activity.aktif() is not None
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False


def receptivity(intent: str, ctx: Context | None = None, an_gucu: float = 0.0) -> float:
    """Eray'ın şu an Lucy'yi duymaya açıklığı (0 = hiç; ateşleme hızının çarpanı, kapı değil).

    Varlık (yok/boşta → 0, sesli söz yok), etkinlik (Lucy'nin sezgisi, persona `ic_dunya.alicilik`), son etkileşim
    (az önce konuştuysa dikkati Lucy'ye yakın), rica eğimi (`rapport.tilt`: "daha çok yorum" artırır, "sus" kısar) ve
    konuşma yorgunluğu. Görüşmede 0: Eray başkasıyla konuşuyor, zemin onların. `an_gucu` (Y1.5 sözleşmesi): kapıdaki
    anın gücü; yalnız `watch` (yorum) niyetinde etkilidir: tepe anda dikkat tabanın üstüne `an_gucu^tepki_us` payıyla
    açılır (sıradan an ≈ taban). Rica ("oyunda sus"), yorgunluk, görüşme ve yokluk aynen geçerlidir: an onları aşmaz."""
    ctx = ctx or sense()
    from core import presence
    from core.mind import urges

    if not presence.audible_ok()[0] or ctx.activity == "görüşme":
        return 0.0
    p = urges.params()["alicilik"]
    base = float(p["etkinlik"].get(ctx.activity, p["varsayilan"]))
    near = math.exp(-max(0.0, float(ctx.since_chat)) / p["etkilesim_tau_sn"])
    open_ = near
    if intent == "watch" and float(an_gucu or 0.0) > 0.0 and _watching_context(ctx.activity):
        open_ = max(near, _peak_openness(an_gucu))
    attention = base + (1.0 - base) * open_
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


def _soz_kapisi() -> str:
    """Kendiliğinden sözün mutlak kapıları (hakemden önce, bugünkü sırayla): varlık → zemin (Eray'da / Lucy'de iken
    asla) → Lucy'nin sesi çalıyorsa bekler. "" = açık; değilse neden."""
    from core import presence
    from core.mind import urges

    here, why_not = presence.audible_ok()
    if not here:
        return f"susar: {why_not}"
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


def _hakem_hazir():
    """Hakem modülü; reklamcısı yoksa (ilk kullanım, test sıfırlaması) yerleşik fiil ve reklamcılar kurulur."""
    from core.mind import advertisers, arbiter

    if not arbiter.reklamcilar():
        advertisers.install()
        from perception import watch_activity

        watch_activity.install()   # C4 `izle` verb (its own module; advertisers stays untouched)
        from core.mind import body_fiils

        body_fiils.install()   # C5 V1: watching-together body verbs (its own advertiser)
        from core import own_space

        own_space.install()   # Y2: own-space verbs (each reset) + watcher (once per process)
    return arbiter


def _hakem(ne: str, fn: Callable[..., object], *args) -> tuple[bool, object]:
    """Hakem çağrısı tick'i ya da kapıyı asla düşürmez: her hata görünür kılınır, karar yok sayılır (ön-uçuş D5)."""
    try:
        return True, fn(*args)
    except Exception as exc:  # hakem + reklamcılar + yürütücüler: yabancı kod zinciri; türü bilinemez
        _swallowed(ne)
        try:
            from core.system_log import system_log

            system_log("error", "yasam", f"{ne}: {type(exc).__name__}: {exc}", echo_console=False)
        except (ImportError, OSError):
            _swallowed()
        return False, None


def _kapida_karar(intent: str, ch: str, ctx: Context, an_gucu: float = 0.0) -> tuple[bool, str]:
    """Kapıda yeni olgunlaşan söz kanalı: hakem "şimdi bu söz mü, başka bir şey mi?" diye tartar (ön-uçuş D5). Kendi
    söz seçeneği seçilirse söz kapıyı açan yoldan üretilir (yürütücü `basladi`, deneyim yalnız `spoke` kanıtıyla)."""
    def _tart() -> tuple[bool, str]:
        arbiter = _hakem_hazir()
        if an_gucu > 0.0:
            sec = arbiter.karar({ch}, (), f"kapi:{intent}", ctx, time.time(), an_gucu=an_gucu)
        else:
            sec = arbiter.karar({ch}, (), f"kapi:{intent}", ctx, time.time())
        if sec is None:
            return False, "susar: karar verilemedi"
        son, out = arbiter.yurut_secim(sec)
        kendi = son.secenek.tur == "soz" and son.secenek.kanal == ch
        if kendi and out.durum in ("yapildi", "basladi"):
            return True, f"konuşur: {son.secenek.ad}"
        if kendi:
            return False, "susar: söz başlatılamadı"
        return False, f"susar: başka bir şey seçti: {son.secenek.ad}"

    ok, out = _hakem(f"kapı hakemi {intent}", _tart)
    if not ok or not isinstance(out, tuple):
        return False, "susar: karar verilemedi"
    return out


def allows_speech(intent: str, ctx: Context | None = None) -> tuple[bool, str]:
    """Lucy şu an KENDİLİĞİNDEN konuşabilir mi? (bool, neden). Hiçbir yolda istisna fırlatmaz.

    Varlık → zemin (Eray'da / Lucy'de iken asla) → Lucy'nin sesi çalıyorsa bekler → dürtü ateşlemesi
    (`urges.should_fire`, alıcılıkla). Kanal zaten hazırsa (tick'te ya da bu denemenin ön kontrolünde olgunlaştı) hazır
    yol; kapıda YENİ olgunlaştıysa Y1 hakemi tartar (`_kapida_karar`). Kanalı olmayan niyet konuşmaz. `yasam.v1`
    kapalıyken hazır istek harcanmadan biter, söz yok."""
    try:
        return _allows_speech(intent, ctx)
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()
        return False, "susar: karar verilemedi"


def _allows_speech(intent: str, ctx: Context | None) -> tuple[bool, str]:
    ctx = ctx or sense()
    from core.mind import urges

    engel = _soz_kapisi()
    if engel:
        return False, engel
    ch = channel_for(intent)
    if ch not in _DURTU_KANALLARI:
        return False, "susar: kanal yok"
    if not _yasam_acik():
        clear_ready(intent)
        return False, "susar: yaşam motoru kapalı"
    now = time.time()
    with _LOCK:
        if ch not in _S.ready and urges.level(ch, now=now) <= 0.0:
            _S.rolled[ch] = now   # deneme sayılır (dt'nin başı); her tick'te alıcılık hesabına gerek yok
            return False, f"susar: {ctx.activity} | istek yok"
        onceki = _S.ready.get(ch)
    an = _WATCH_MOMENT.get() if intent == "watch" else 0.0   # yalnız izleme yorumu; başka niyet etkilenmez
    rec = receptivity(intent, ctx, an_gucu=an) if an > 0.0 else receptivity(intent, ctx)
    if rec <= 0.0:
        return False, f"susar: {ctx.activity} | alıcılık yok"
    fired, lvl = _roll(ch, rec, now)
    why = f"{ctx.activity} | dürtü {lvl:.2f} | alıcılık {rec:.2f}"
    if not fired:
        return False, f"susar: {why}"
    with _LOCK:
        simdi = _S.ready.get(ch)
    if onceki is not None and simdi is not None and simdi[0] == onceki[0]:
        return True, f"konuşur: {why}"   # hazır yol: bu olgunlaşma zaten tartıldı
    ok, neden = _kapida_karar(intent, ch, ctx, an) if an > 0.0 else _kapida_karar(intent, ch, ctx)
    if not ok:
        clear_ready(intent)   # harcamadan bırak: bir sonraki an yeniden tartılır (hazır yol hakemi atlamasın)
    return ok, f"{neden} | {why}"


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
        _merak_karari(ctx, now)
        return True, f"bakar: {why}"
    return False, f"bakmaz: {why}"


def _merak_karari(ctx: Context, now: float) -> str:
    """Curiosity fired a look: a decision moment for the arbiter (`merak` event; only `izle` listens), weighed NOW,
    before the look spends the urge (`note_looked`), so `izle` sees the curiosity that drew her in. The event does
    not spend any urge (the look is the only spender). Skipped when there is no `izle` choice in this activity, so
    the decision ring is not filled with empty `hic` rows. Returns the chosen option's name ("" = none)."""
    try:
        from perception import watch_activity

        if not watch_activity.davetli(ctx.activity):
            return ""
    except ImportError:
        _swallowed()
        return ""

    def _tart() -> str:
        arbiter = _hakem_hazir()
        sec = arbiter.karar((), ("merak",), "merak", ctx, now)
        if sec is None:
            return ""
        son, out = arbiter.yurut_secim(sec)
        return son.secenek.ad if out.durum in ("yapildi", "basladi") and son.secenek.tur != "hic" else ""

    ok, out = _hakem("merak kararı", _tart)
    return out if ok and isinstance(out, str) else ""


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
    _soz_sonucu_bildir(ch, outcome)


def _soz_sonucu_bildir(ch: str, outcome: str) -> None:
    """Y1 (ön-uçuş D4): sözün kanıtı hakeme — `spoke` söz deneyimini açar, `silent` bekleyeni düşürür, `blocked` bekler.
    Hakem yüklenmemişse bekleyen söz de yoktur."""
    arbiter = sys.modules.get("core.mind.arbiter")
    if arbiter is None:
        return
    _hakem(f"söz sonucu {ch}", arbiter.note_speech_outcome, ch, outcome)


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
        _soz_sonucu_bildir(ch, "silent")   # söz söylenmedi: bekleyen söz deneyimi açılmaz (harcama değil)


def satisfy(kanal: str, pay: float) -> None:
    """Y1 (ADR-058; ön-uçuş D4): seçilen etkinlik dürtünün bir payını giderdi (`urges.tatmin`). Yalnız VoiceGate'in
    harcamadığı kanallar için (beden). `pay >= 1` → istek tamamen giderildi, hazır durum biter."""
    from core.mind import urges

    if kanal not in urges.CHANNELS:
        _decide_log("tatmin reddedildi", f"bilinmeyen kanal: {kanal}")
        return
    try:
        share = float(pay)
    except (TypeError, ValueError):
        return
    if not math.isfinite(share):
        return
    urges.tatmin(kanal, share)
    if share >= 1.0:
        with _LOCK:
            _S.ready.pop(kanal, None)


def pass_over(kanal: str) -> None:
    """Y1 (ADR-058): kanal olgunlaştı ama Lucy başka bir şey seçti / hiçbir şey yapmamayı seçti: hazır durum biter,
    dürtü bugünkü [SESSIZ] anlamıyla kısmen harcanır (`note_spoken(kanal, "silent")`)."""
    from core.mind import urges

    if kanal not in urges.CHANNELS:
        _decide_log("geçildi reddedildi", f"bilinmeyen kanal: {kanal}")
        return
    note_spoken(kanal, "silent")


def lucy_audible() -> bool:
    """Lucy'nin sesi şu an çalıyor mu? (`_lucy_audible`'ın genel adı; Y1 hakemi okur.)"""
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


def _last_spoken_line() -> str:
    """Az önce söylenen kendiliğinden söz (iç sesin son cümlesi; öneri sözünün kaydı için)."""
    try:
        from core import inner_monologue

        lines = inner_monologue.recent_lines(1)
        return str(lines[-1]) if lines else ""
    except (ImportError, AttributeError, IndexError):
        return ""


def body_receptivity(kind: str, ctx: Context | None = None) -> float:
    """Lucy'nin şu an kendiliğinden hareketine ortamın açıklığı (CT1 B9; C5 `jest` ekler). Ateşleme hızının çarpanı.

    `hareket` için kesin 0: Eray görüşmede; "yerinde dur" kuralı (`state_manager.can("roam")`); Lucy ayakta değil
    (fiziksel akış, oturuş — kalkma C5'in `self` kaynağı); Lucy ağır iş yapıyor (`body_urge.heavy_work`). Diğer:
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

        if not state_manager.can("roam") or posture.current() != "standing":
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
    """C5 G1: how free her mind is to drift. 0 while Eray is in a call (someone is talking; the room is theirs, as for
    every spontaneous channel), otherwise open; Eray's own talk and typing are weighed by the thought gate itself
    (`inner_monologue` quiet), not twice here."""
    return 0.0 if ctx.activity == "görüşme" else 1.0


def _dalma_step(ctx: Context, now: float) -> bool:
    """C5 G1: her mind drifts into a thought of its own. Probabilistic urge (`urges.should_fire`; dt = since the last
    roll, at most the urge's lifetime) instead of a boredom band crossing: no clock, quota or gap. Whether a thought
    really forms is the single thought gate's call (`think` = `inner_monologue.consider`: Eray's quiet × inner drive);
    a born thought spends part of the urge, a moment with no thought spends nothing. Skipped when this moment's
    trigger already birthed a thought (one thought per moment, engineering)."""
    from core.mind import urges

    with _LOCK:
        last = float(_S.rolled.get("dalma") or 0.0)
        _S.rolled["dalma"] = now
        if _S.thought_now:
            return False
    lvl = urges.level("dalma", now=now)
    if lvl <= 0.0:
        return False
    tau = float(urges.params()["kanallar"]["dalma"]["tau_sn"])
    dt = min(max(0.0, now - last), tau) if last else tau
    if not urges.should_fire("dalma", _dalma_receptivity(ctx), dt, rng=_RNG, now=now):
        return False
    why = f"aklı daldı (sıkılma {boredom(now):.2f})"
    if not _call("think", why):
        return False
    urges.discharge("dalma", "silent", now=now)
    _decide_log("düşündü", why)
    with _LOCK:
        _S.thought_now = True
    return True


def _gesture_step(ctx: Context, now: float) -> str:
    """A gesture of her own (not inside a reply): when the urge fires, `core/mind/gesture.spontaneous` picks one that
    fits her emotion and the registered `jest` performer plays it. No performer -> blocked (urge not spent)."""
    if not allows_gesture(ctx, now)[0]:
        return ""
    from core.mind import gesture

    g = gesture.spontaneous(now=now, rng=_RNG)
    if not g:
        note_gestured("skipped", now=now)
        return ""
    if not _call("jest", g):
        note_gestured("blocked", now=now)
        return ""
    gesture.note_played(g)
    note_gestured("gestured", now=now)
    _decide_log("jest", g)
    return g


def invite_receptivity(ctx: Context | None = None) -> float:
    """Eray Lucy'yi kendisi gezinmeye çağırdığında beden alıcılığı (§2.16): görgü, rica eğimi ve dinleme payı sorulmaz
    (çağıran Eray); yalnız kesin engeller `body_receptivity` ile aynı — görüşme, "yerinde dur" kuralı, Lucy ayakta
    değil, ağır iş. Gidip gitmemek yine hakemin tartısı (yorgunluk, his)."""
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
    if body_urge.heavy_work(urges.floor_state()):
        return 0.0
    return 1.0


def rise_receptivity(ctx: Context | None = None) -> float:
    """C5 V1: openness to getting up by herself from a seat (`kalk`; a sulky `uzaklas` while seated). Hard zeros
    only: Eray in a call, heavy work, not seated, or a seat she may not leave by herself (E1: Eray's seat stays his;
    the posture machine enforces it too). Whether she gets up is the arbiter's weighing (satiation, mood). Eray's
    "stay put" rule does not close it (standing up is not roaming; the walking verbs check that rule themselves)."""
    ctx = ctx or last_context()
    if getattr(ctx, "activity", "") == "görüşme":
        return 0.0
    from core.mind import body_urge, urges

    try:
        from core import posture
        from core.posture import machine

        snap = posture.get_machine().snapshot()
        if snap.get("base") not in machine.SELF_LEAVABLE or snap.get("entered_source") not in machine.SELF_LEAVE_FROM:
            return 0.0
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        _swallowed()
        return 0.0
    if body_urge.heavy_work(urges.floor_state()):
        return 0.0
    return 1.0


def _davet_karari(ctx: Context, now: float) -> tuple[str, str] | None:
    """Bekleyen gezinme davetini hakeme tartır ve yürütür (kaynak `davet:hareket`). Karar verilemediyse (uçuş meşgul,
    sigorta kapalı) None: davet bekler, sonraki tick yine dener. Döner (seçenek adı, tür) — `_decide` biçimi."""
    def _tart():
        arbiter = _hakem_hazir()
        sec = arbiter.karar({"hareket"}, (), "davet:hareket", ctx, now)
        if sec is None:
            return None
        return arbiter.yurut_secim(sec)

    ok, r = _hakem("davet hakemi", _tart)
    if not ok or not isinstance(r, tuple):
        return None
    son, out = r
    gitti = son.secenek.tur == "beden" and out.durum in ("yapildi", "basladi")
    with _LOCK:
        _S.davet = {"bekliyor": False, "at": now, "sonuc": "gitti" if gitti else "kalmadi",
                    "neden": str(son.neden_tr or "")}
    _decide_log("davet", f"{'gezindi' if gitti else 'kalmadı'}: {son.secenek.ad} ({son.neden_tr})")
    if out.durum not in ("yapildi", "basladi"):
        return "", ""
    return ("" if son.secenek.tur == "hic" else son.secenek.ad), son.secenek.tur


def invite_move(why: str = "") -> dict:
    """Eray Lucy'yi gezinmeye davet etti / izin verdi (`soul/self_control`; anlamdan). Söz eylemle uyuşsun (Eray
    2026-11-22, §2.16): karar ŞİMDİ verilir — hakem daveti tartar; gidecekse hemen yürür, gitmeyecekse sonuç ve nedeni
    bilinç bloğuna yazılır (gideceğini söylemesin). Uçuş meşgulse davet bekler, bir sonraki tick tartar. Dönüş:
    `{bekliyor, at, sonuc, neden}`."""
    now = time.time()
    with _LOCK:
        _S.davet = {"bekliyor": True, "at": now, "sonuc": "", "neden": "", "why": str(why or "")[:80]}
        ctx = _S.last_ctx
    if _yasam_acik():
        _davet_karari(ctx, now)
    with _LOCK:
        return dict(_S.davet)


def davet_satiri(now: float | None = None) -> str:
    """Son gezinme davetinin sonucu, Lucy'nin bilmesi için (sayısız; yalnız az önceki davet). Gitmediyse "gideceğini
    söyleme" der; söz modelden doğar. Davet yoksa/eskidiyse ""."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        d = dict(_S.davet)
    if not d or t - float(d.get("at") or 0.0) > CHAT_RECENT_SEC:
        return ""
    neden = str(d.get("neden") or "")
    neden = f" ({neden})" if neden and not re.search(r"\d", neden) else ""
    if d.get("sonuc") == "gitti":
        return f"Eray seni gezinmeye çağırdı; kalkıp yürümeye başladın{neden}."
    if d.get("sonuc") == "kalmadi":
        return (f"Eray seni gezinmeye çağırdı ama şu an kalkıp dolaşmak içinden gelmedi{neden}. Şimdi gideceğini "
                "söyleme; istersen nedenini kendi sözünle söyle.")
    return ""


# Eray'ın doğrudan "şuraya geç" isteğinin yeri (Anlama `hizli_eylem` git; şema GIT_HEDEFLERI) → kabuğa giden ekran
# yönü. Yer geometrisi kabukta çözülür (K4): `{"niyet": "kesif", "ekran": yön}`.
_GIT_EKRAN = {"sol_ekran": "sol", "sag_ekran": "sag", "diger_ekran": "diger", "bos_yer": ""}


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
_YER_TR = {"sol_ekran": "sol ekrana", "sag_ekran": "sağ ekrana", "diger_ekran": "diğer ekrana", "bos_yer": "boş bir yere"}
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


def _yuru(hedef: str, kaynak: str) -> tuple[bool, str]:
    """Yürüyüşü kabuğa ver ve kabuğun GERÇEK cevabını bekle (yola çıktı / yer yok / engellendi). Başarı yalnız kabuk
    yürümeyi kurduysa; varış sonra `note_walk('vardi'|'yarida')` ile gelir, burada varsayılmaz."""
    try:
        from core import posture

        if posture.current() != "standing":
            return False, "ayakta değildin (önce kalkman gerekiyordu)"
    except (ImportError, AttributeError, KeyError, ValueError, OSError):
        _swallowed()
    istek = uuid.uuid4().hex[:12]
    ev = threading.Event()
    with _LOCK:
        _S.yuruyus = {"id": istek, "hedef": hedef, "kaynak": kaynak, "at": time.time(), "durum": "istendi",
                      "neden": ""}
        _S.yuruyus_ev = ev
    yer = {"niyet": "kesif", "istek": istek}
    if _GIT_EKRAN[hedef]:
        yer["ekran"] = _GIT_EKRAN[hedef]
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
    if hedef not in _GIT_EKRAN:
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


def yuruyus_satiri(now: float | None = None) -> str:
    """Son istekli yürüyüşün kabuktan gelen gerçek durumu, Lucy'nin bilmesi için (sayısız; yalnız az önceki). Varış
    yalnız kabuk doğruladıysa "vardın"; gidemediyse "gideceğini söyleme". Yoksa/eskidiyse ""."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        y = dict(_S.yuruyus)
    if not y or t - float(y.get("at") or 0.0) > CHAT_RECENT_SEC:
        return ""
    yer = _YER_TR.get(str(y.get("hedef") or ""), "bir yere")
    kim = "kendin söylediğin gibi" if y.get("kaynak") == "kendi_sozu" else "Eray'ın isteğiyle"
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
# Bilinç bloğunda (dinamik kısım; statik önek değil) beden yürüyebilirken eklenen sabit satır — her tur aynı metin.
# y1-final ask_move_serious: anlama yarım kalınca Lucy "Sağa geçiyorum" deyip etiketi yazmadı → kıpırdamadı. Kural
# Eray'ın isteğini kabul ettiği cevabı da kapsar (yürüyüş zaten başladıysa etiket çift yürüyüş açmaz: bind_own_words).
YURU_SATIRI = ("Bedenin şu an yürüyebilir. Cevabında bedenini ŞİMDİ bir yere götüreceğini söylüyorsan (kendi "
               "kararınla ya da Eray'ın isteğini kabul ederek) cevabının en sonuna "
               "[yuru: sol_ekran|sag_ekran|diger_ekran|bos_yer] yaz (biri; sesli okunmaz; bos_yer = tur atmak, boş "
               "bir yere). Ör. \"Tamam, sağa geçiyorum. [yuru: sag_ekran]\". Etiketsiz söz eylem değildir: "
               "\"geçiyorum\" deyip etiketi yazmazsan bedenin kıpırdamaz ve söylediğin olmaz. Sonraki bir plan, şaka "
               "ya da gitmeyeceğini söylemek için yazma.")


def _soz_yurur_mu() -> bool:
    try:
        from core import posture, state_manager

        with _LOCK:
            kayitli = "roam" in _S.callbacks
        return kayitli and _yasam_acik() and state_manager.can("roam") and posture.current() == "standing"
    except (ImportError, AttributeError, KeyError, ValueError, OSError):
        _swallowed()
        return False


def walk_tag(raw: str) -> str:
    """Cevaptaki `[yuru: hedef]` etiketinin hedefi (geçersiz / yok → ""). Biçim işi."""
    m = _YURU_RE.search(str(raw or ""))
    hedef = m.group(1).casefold() if m else ""
    return hedef if hedef in _GIT_EKRAN else ""


def bind_own_words(text: str, now: float | None = None) -> tuple[bool, str]:
    """Lucy'nin ham sohbet cevabı (etiketli): `[yuru: hedef]` beyan ettiyse ve bu cevabın turunda beden zaten
    yürümediyse yürüyüş başlatılır (`_yuru`, kaynak `kendi_sozu`; Lucy'nin kendi kararı, öfke/küslük reddi yok).
    Etiket yoksa hiçbir şey yapılmaz (model çağrısı yok). Dönüş: (bağlandı mı, sonuç)."""
    hedef = walk_tag(text)
    if not hedef:
        return False, "yürüme etiketi yok"
    if not _soz_yurur_mu():
        return False, "beden şu an yürüyemez"
    t = time.time() if now is None else float(now)
    with _LOCK:
        d = dict(_S.davet)
        son = float(_S.son_yuruyus_at or 0.0)
        eray_sozu = float(_S.last_chat or 0.0)
    # Bu cevabın turunda (Eray'ın son sözünden beri) beden zaten yürümeye başladıysa söz eylemle uyuşur.
    if son and son >= eray_sozu and t - son < CHAT_RECENT_SEC:
        return False, "zaten yürüdü (davet / istek / kendi gezinmesi); söz eylemle uyuşuyor"
    if d.get("bekliyor"):
        return False, "Eray'ın daveti hâlâ tartılıyor (karar hakemin)"
    ok, sonuc = _yuru(hedef, "kendi_sozu")
    with _LOCK:
        if _S.yuruyus.get("kaynak") == "kendi_sozu" and _S.yuruyus.get("durum") == "istendi":
            _S.yuruyus.update(durum="engellendi", neden=sonuc)
    _decide_log("kendi sözü", f"{hedef}: {'yürüdü' if ok else 'yürüyemedi'} ({sonuc})")
    return ok, sonuc


def _run_bg(fn: Callable[[], object], name: str) -> None:
    threading.Thread(target=fn, daemon=True, name=name).start()


def note_reply(raw: str) -> bool:
    """Sohbet cevabı kaydedilirken (`core/turn/speech.remember_reply`, ham metin): `[yuru:]` etiketi varsa yürüyüş
    arka planda bağlanır (kabuk raporu beklenir; tur bekletilmez). Dönüş: bağlama başlatıldı mı."""
    if not walk_tag(raw):
        return False
    _run_bg(lambda: bind_own_words(raw), "kendi-sozu")
    return True


def _allows_roam_live(ctx: Context) -> tuple[bool, str]:
    """`hareket` dürtüsü alıcılıkla yuvarlanır (tek yuvarlayıcı; dt = son denemeden bu yana, en çok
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


def allows_motion(kind: str, ctx: Context | None = None) -> tuple[bool, str]:
    """kind: 'roam' (ekranda gezinme), `hareket` dürtüsünden doğar (`_allows_roam_live`). Gestures are the `jest`
    urge (`allows_gesture`); C5 G1 removed the boredom-gated fidget."""
    if kind != "roam":
        raise ValueError(f"bilinmeyen hareket türü: {kind}")
    return _allows_roam_live(ctx or sense())


def register(**callbacks: Callable[..., object]) -> None:
    """speak(intent, extra) / think(neden) / recall(neden, ek) / roam() / jest(id) / audible() — davranışı uygulayan
    modüller kaydolur (`audible`: Lucy'nin sesi şu an çalıyor mu — konuşmacının canlı oynatma bayrağı; `think`:
    tetikte içinden bir düşünce geçir mi diye tart, söyleme; `recall`: Y1 `hatirla` yürütücüsü — verilen anıyı
    doğrudan düşün, düşünceyi döndür)."""
    with _LOCK:
        _S.callbacks.update({k: v for k, v in callbacks.items() if callable(v)})


def _call(name: str, *args) -> bool:
    return bool(perform(name, *args))


def perform(ad: str, *args) -> object:
    """Y1 (ADR-058): kayıtlı davranış geri çağrısını çalıştır, ham dönüşünü ver (yürütücüler kanıtı buradan okur).
    Kayıt yoksa ya da hata verirse None (hata günlüğe yazılır, dışarı sızmaz)."""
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


def _jealousy_hint() -> str:
    """Kıskançlık sözünün durumu (rakip kim; hazır cümle değil) — duygunun sahibi soul/jealousy_guard."""
    try:
        from soul import jealousy_guard

        return jealousy_guard.speech_hint()
    except ImportError:
        return ""


def _triggers(ctx: Context) -> list[tuple[str, str]]:
    """Bu adımın tetikleri, yapısal: `(tür, metin)`. Tür hakemin olay kuyruğuna gider (`etkinlik_degisti`,
    `bosa_dustu`, `sohbet_bitti`, `ilginc_an`, `sikilma`); metin düşüncenin nedenidir (türler metinden çözülmez)."""
    out: list[tuple[str, str]] = []
    with _LOCK:
        if _S.prev_activity and ctx.activity != _S.prev_activity:
            out.append(("etkinlik_degisti", f"etkinlik {_S.prev_activity}→{ctx.activity}"))
        _S.prev_activity = ctx.activity
        idle_flag = ctx.idle_sec >= IDLE_SEC
        if idle_flag and not _S.prev_idle_flag:
            out.append(("bosa_dustu", "kullanıcı boşa düştü"))
        _S.prev_idle_flag = idle_flag
        chat_flag = ctx.since_chat < CHAT_RECENT_SEC
        if _S.prev_chat_flag and not chat_flag:
            out.append(("sohbet_bitti", "sohbet bitti"))
        _S.prev_chat_flag = chat_flag
        if _S.interest and time.time() - _S.interest[0] < 6.0:
            out.append(("ilginc_an", f"ilginç an ({_S.interest[1]:.2f})"))
            _S.interest = ()
        bands = _boredom_params()[1]
        band = sum(1 for th in bands if boredom() >= th)
        if band > _S.boredom_band:
            out.append(("sikilma", f"sıkılma eşiği {bands[band - 1]:.1f}"))
        _S.boredom_band = band
    return out


def _autonomy_step() -> None:
    """Adım 4 S4.3: Lucy'nin kendi bilgisayar işi (`core/mind/autonomy`; söz değildir, zemine tabi değildir). Bayrak
    `ozerklik.enabled` kapalıyken çağrı hiçbir şey yapmaz (G-SEC). Y1 (D1): biten işi kapatır, Eray'ın kabul ettiği işi
    hemen başlatır; Eray uzaktayken aday yalnız OLGUNLAŞIR (hakemin `el:kendi_isi` seçeneği)."""
    try:
        from core.mind import autonomy

        autonomy.tick(time.time())
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()


def _watch_step(ctx: Context) -> None:
    """C4 `izle`: watching ends when its context is gone or no look came within the urge's lifetime."""
    try:
        from perception import watch_activity

        watch_activity.tick(ctx, time.time())
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()


def _feed_motion(now: float) -> None:
    """Hareket (beden) dürtüsünün beslemesi (CT1 B9; eski hareket adımının besleme kısmı, aynen): sıkılma ve boş
    monitör besler. Yuvarlama `_ripen`'de, karar hakemde."""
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


# Tick'te olgunlaşan söz kanalları (niyet sırasıyla). `yorum` sahneden (dikkat → VoiceGate kapısı), `anlatim` anlatım
# kipinden (narration → kapı) olgunlaşır: ikisi kapıda tartılır.
_TICK_SOZ = ("callout", "jealousy", "inner_monologue", "proposal", "news")


def _ripen(ctx: Context, now: float) -> set[str]:
    """Bu adımda "aklına gelen" kanallar: söz kanalları alıcılıkla (`_roll`; hazır kalır), `hareket` beden
    alıcılığıyla. Olgunlaşma karar değildir; ne yapılacağını hakem seçer."""
    from core.mind import urges

    olgun: set[str] = set()
    if not _soz_kapisi():
        for intent in _TICK_SOZ:
            ch = _KANAL[intent]
            with _LOCK:
                if ch not in _S.ready and urges.level(ch, now=now) <= 0.0:
                    _S.rolled[ch] = now
                    continue
            rec = receptivity(intent, ctx)
            if rec > 0.0 and _roll(ch, rec, now)[0]:
                olgun.add(ch)
    if _allows_roam_live(ctx)[0]:
        olgun.add("hareket")
    return olgun


def _decide(ctx: Context, now: float) -> tuple[str, str]:
    """Tek karar: olgunlaşma ya da bekleyen olay varsa hakem seçer ve yürütür. Döner: (seçenek adı, tür); ad yalnız
    yapıldı/başladıysa ve `hic` değilse dolu. Bir şey olmadıysa ("", ""). Bekleyen bir gezinme daveti (uçuş meşguldü)
    önce tartılır; davet az önceki sohbetin parçasıdır, eskidiyse düşer (mühendislik sınırı)."""
    with _LOCK:
        davet = dict(_S.davet)
    if davet.get("bekliyor"):
        if now - float(davet.get("at") or 0.0) <= CHAT_RECENT_SEC:
            r = _davet_karari(ctx, now)
            if r is not None:
                return r
        else:
            with _LOCK:
                _S.davet = {}
    olgun = _ripen(ctx, now)

    def _tart() -> tuple[str, str]:
        arbiter = _hakem_hazir()
        olaylar = arbiter.bekleyen_olaylar()
        if not olgun and not olaylar:
            return "", ""
        sec = arbiter.karar(olgun, olaylar, "tick", ctx, now)
        if sec is None:
            return "", ""   # karar yok (uçuş meşgul / seçenek yok): dürtü harcanmaz
        son, out = arbiter.yurut_secim(sec)
        if out.durum not in ("yapildi", "basladi"):
            return "", ""
        return ("" if son.secenek.tur == "hic" else son.secenek.ad), son.secenek.tur

    ok, out = _hakem("tick hakemi", _tart)
    return out if ok and isinstance(out, tuple) else ("", "")


def _narrate() -> bool:
    try:
        from core import narration

        if narration.tick():
            _decide_log("anlattı", "anlatım dürtüsü")
            return True
    except (ImportError, RuntimeError, ValueError):
        _swallowed()
    return False


def thought_this_moment() -> bool:
    """Bu adımın tetiği zaten bir düşünce doğurdu mu? (Mühendislik tekilleştirmesi, sayaç değil: aynı anda ikinci bir
    LLM düşüncesi — `ic:hatirla` — açılmaz; anı bir sonraki anda düşünülebilir.)"""
    with _LOCK:
        return bool(_S.thought_now)


def tick() -> str:
    """Bir adım (ön-uçuş D7): algı → kendi işi adımı → tetikler (hakemin olay kuyruğuna; tetik bir DÜŞÜNCE de doğurur,
    paralel) → beslemeler → olgunlaşma → hakemin TEK kararı ve yürütmesi → anlatım kipi (kendi kapısından) → tetiğin
    jest dürtüsü (C5 G1; hakemin dışında, sessiz kanal). Sabit sıra yoktur: söz mü, gezinme mi, hiçbir şey mi — hakem tartar.
    Yapılan davranışın adını döndürür ("" = bir şey olmadı)."""
    ctx = sense()
    with _LOCK:
        _S.thought_now = False
    _note_eray_state(ctx)
    _autonomy_step()
    _watch_step(ctx)
    trig = _triggers(ctx)
    for tur, _metin in trig:
        _hakem("olay", lambda t=tur: _hakem_hazir().olay_bildir(t))
    why = ", ".join(metin for _tur, metin in trig)
    sadece_ilginc = bool(trig) and all(tur == "ilginc_an" for tur, _m in trig)
    # C5 G1: a boredom band crossing stays an arbiter event (`sikilma`: e.g. drifting into memories) but no longer
    # births a thought; boredom's thoughts come from the `dalma` urge (`_dalma_step`), probabilistic, not at bands.
    dusunce_tetigi = [metin for tur, metin in trig if tur not in ("ilginc_an", "sikilma")]
    if dusunce_tetigi:
        # Tetik (etkinlik değişti, sohbet bitti, boşa düştü…) bir DÜŞÜNCE doğurur, söz değil: düşünce özel iç sese
        # yazılır ve iç ses dürtüsünü besler (K2: karardan bağımsız, paralel).
        why = ", ".join(dusunce_tetigi)
        if _call("think", why):
            _decide_log("düşündü", why)
            with _LOCK:
                _S.thought_now = True
    now = time.time()
    _feed_boredom(now)
    try:
        _feed_desires(now)
    except (ImportError, KeyError, OSError, ValueError, TypeError):
        _swallowed()
    try:
        _feed_motion(now)
    except (ImportError, KeyError, OSError, ValueError, TypeError):
        _swallowed()
    try:
        _feed_jest(now)
    except (ImportError, KeyError, OSError, ValueError, TypeError):
        _swallowed()
    try:
        _feed_dalma(now)
        _dalma_step(ctx, now)
    except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
        _swallowed()
    try:
        if _yasam_acik():
            ad, tur = _decide(ctx, now)
        else:
            _hakem("olay kuyruğu", lambda: _hakem_hazir().bekleyen_olaylar())   # sigorta kapalı: karar yok
            ad, tur = "", ""
    finally:
        with _LOCK:
            _S.thought_now = False
    if tur != "soz" and _narrate():
        ad = ad or "narration"
    if tur != "beden":
        # C5 G1: her own gesture comes from the `jest` urge (emotion, interesting moment), not from a trigger or a
        # boredom gate. An interesting moment's SPEECH stays in the attention module (collage -> watch_react).
        try:
            g = _gesture_step(ctx, now)
        except (ImportError, KeyError, OSError, ValueError, TypeError, RuntimeError, AttributeError):
            _swallowed()
            g = ""
        if g:
            return ad or "jest"
    if trig and not ad and not sadece_ilginc:
        _decide_log("sakin kaldı", why)
    return ad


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
    if _soz_yurur_mu():   # `[yuru:]` etiketi yalnız beden yürüyebilirken öğretilir (sabit metin, dinamik blokta)
        parts.append("- " + YURU_SATIRI)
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
