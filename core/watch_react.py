"""What Lucy sees while watching with Eray (one mind, ADR-065).

- A scene description (SCENE_OBSERVED: frame-diff look, Omni's notable moment) is what her eyes saw: the latest one
  is kept for her life loop's snapshot (`last_scene`; never her words — Eray sees the same screen).
- A new scene (frame diff², a sound spike full), a Screen State event (page / playback / watched content changed)
  feeds the `yorum` urge; a notable moment already fed it (`initiative.note_interest`). Whether she says anything is
  her life loop's decision (`core/mind/self_loop`): this module no longer writes lines of its own.
- A feeling the scene stirred is hers to name (`[his: ad şiddet]` in a reply, or `his` in a life-loop decision):
  `split_feeling` reads the tag (format work, ADR-043), `feel_scene` hands it to the affect authority
  (`soul/affect` -> `mood.apply_scene`). No tag -> no feeling (code does not invent one).

The speech output for narration is bound here (`set_handler` / `deliver`; main.py -> speaker.speak).
"""
from core.jarvis_log import swallowed as _swallowed
import inspect
import math
import re
import threading
import time

from core.jarvis_log import get_logger

log = get_logger("watch")

_NEG = {"bir", "bu", "şu", "ve", "ile", "çok", "daha", "gibi", "olan", "var", "yok",
        "için", "de", "da", "ki", "mi", "ama", "görünüyor", "görülüyor", "ekranda"}
_lock = threading.Lock()
_state = {
    "handler": None,
    "last_desc": "",
    "last_at": 0.0,      # epoch of the last kept scene
    "media": "",         # media title of the last kept scene (never a window title)
    "heard": "",
    "skipped": "",
    "seen": 0,
    "self_window_skips": 0,
}
# Engineering: a scene older than this is not "what she sees now" for her snapshot.
SAHNE_TAZE_SN = 120.0


def set_handler(fn) -> None:
    """Lucy konuşsun mu? fn(text) -> bool (konuştuysa True)."""
    with _lock:
        _state["handler"] = fn


def is_chat_active() -> bool:
    """Sohbet sürüyor mu? Konuşma zemini (Eray konuşuyor ya da Lucy'nin sırası; sabit süre yok — core/mind/urges.floor)."""
    from core.mind import initiative

    return initiative.floor_busy()


def _cfg(key, default):
    """Ayar: tek katman (core.config: ortam > preferences.json > varsayılan)."""
    from core import config
    return config.get(key, default)


def _words(text: str) -> set:
    return {w for w in re.findall(r"[0-9a-zçğıöşü]+", (text or "").lower())
            if len(w) > 2 and w not in _NEG}


def _similar(a: str, b: str) -> bool:
    """İki sahne açıklaması aynı şeyi mi anlatıyor?"""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / max(1, min(len(wa), len(wb))) >= 0.6


def _takes_composed_at(fn) -> bool:
    try:
        ps = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "composed_at" or p.kind is inspect.Parameter.VAR_KEYWORD for p in ps)


def deliver(line: str, composed_at: float | None = None) -> bool:
    """Hand a line to the bound speech output (narration uses it). composed_at (time.time) = when the frame the line
    was composed from was taken; passed on only when known and the handler accepts it (canli_soz)."""
    with _lock:
        handler = _state["handler"]
    if handler is None:
        return False
    try:
        if composed_at is not None and _takes_composed_at(handler):
            return bool(handler(line, composed_at=float(composed_at)))
        return bool(handler(line))
    except Exception as exc:  # noqa: BLE001 — a speech output error drops the line
        log.warning(f"söz konuşulamadı: {exc}")
        return False


def has_handler() -> bool:
    with _lock:
        return _state["handler"] is not None


def feel_scene(his: str, siddet: float, konu: str = "") -> bool:
    """A feeling she named about what she saw -> the affect authority (`soul/affect.appraise`, kind="sahne"). Only a
    known feeling name counts. `konu`: the media title of what she saw (`last_scene()["medya"]`, already D15-clean;
    never a window title). Returns whether it was handed over."""
    if str(his or "") not in set(his_adlari()):
        return False
    try:
        v = max(0.0, min(1.0, float(siddet)))
    except (TypeError, ValueError):
        return False
    if v <= 0.0:
        return False
    try:
        from soul import affect

        affect.appraise(affect.AffectEvent("sahne", sub=str(his), intensity=v, text=str(konu or "")[:120]))
        return True
    except (ImportError, AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()
        return False


def note_scene(scene: str, prev: str = "", diff: float = 0.0, media: str = "", heard: str = "", spike: bool = False,
               self_window: bool = False, interest: float | None = None, now: float | None = None) -> bool:
    """A scene she saw: kept as what her eyes see now, and a NEW scene feeds the `yorum` urge (diff², a sound spike
    full; a notable moment's `interest` already fed it). Her own window is never a scene. Returns whether kept."""
    scene = " ".join(str(scene or "").split())[:400]
    if not scene:
        return False
    if self_window or "jarvis 3d" in scene.casefold():
        with _lock:
            _state["skipped"] = "self_window"
            _state["self_window_skips"] = int(_state.get("self_window_skips") or 0) + 1
        return False
    if not bool(_cfg("watch.react", True)):
        return False
    with _lock:
        prev = " ".join(str(prev or _state.get("last_desc") or "").split())[:400]
    if not spike and float(diff or 0.0) < 0.12 and _similar(scene, prev):
        with _lock:
            _state["skipped"] = "similar"
        return False
    t = time.time() if now is None else float(now)
    with _lock:
        _state.update(last_desc=scene, last_at=t, media=_media_konu(media), heard=" ".join(str(heard or "").split())[:220],
                      skipped="", seen=int(_state.get("seen") or 0) + 1)
    if interest is None:
        d = max(0.0, min(1.0, float(diff or 0.0)))
        from core.mind import initiative

        initiative.feed_event("yorum", "sahne", scale=max(d * d, 1.0 if spike else 0.0), reason=f"sahne: {scene[:80]}")
    return True


def last_scene(now: float | None = None) -> dict | None:
    """What her eyes saw last, while fresh: {"sahne", "medya", "duyulan", "yas_sn"} or None."""
    t = time.time() if now is None else float(now)
    with _lock:
        d, at = str(_state.get("last_desc") or ""), float(_state.get("last_at") or 0.0)
        media, heard = str(_state.get("media") or ""), str(_state.get("heard") or "")
    if not d or t - at > SAHNE_TAZE_SN:
        return None
    return {"sahne": d, "medya": media, "duyulan": heard, "yas_sn": max(0.0, t - at)}


# ---- C4 sahne hissi etiketi (biçim işi, ADR-043: yalnız Lucy'nin KENDİ yazdığı yapısal etiket okunur) ----
_HIS_RE = re.compile(r"\[\s*h[iıIİ]s\s*:([^\[\]\n]*)\]?", re.IGNORECASE)
_HIS_AD_RE = re.compile(r"[a-zçğıöşü]+")
_HIS_SAYI_RE = re.compile(r"\d+(?:[.,]\d+)?|[.,]\d+")
_ASCII = str.maketrans("çğıöşü", "cgiosu")
# mühendislik: etiket adı var ama şiddet yazılmamışsa orta şiddet okunur (biçim eksiği; his yine Lucy'nin).
_ORTA_SIDDET = 0.5


def his_adlari() -> tuple:
    """Tanınan his adları — tek kaynak `ic_dunya.duygu.sahne` (`urges.params()`)."""
    try:
        from core.mind import urges

        return tuple(urges.params()["duygu"]["sahne"].keys())
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return ()


def _fold(text: str) -> str:
    t = str(text or "").replace("İ", "i").replace("I", "ı").lower()
    return t.translate(_ASCII)


def split_feeling(raw: str) -> tuple[str, str | None, float]:
    """`raw` → (etiketsiz söz, his adı ya da None, şiddet 0..1). Bütün `[his: …]` etiketleri (kapanmamış dahil) sözden
    atılır; birden çok geçerliyse en güçlüsü. Tanınmayan ad ya da etiketsiz cevap → (söz, None, 0.0): kod his uydurmaz.
    `[SESSIZ]` gibi diğer biçim etiketlerine dokunulmaz (sessizliği VoiceGate uygular)."""
    s = str(raw or "")
    adlar = set(his_adlari())
    his, siddet = None, 0.0
    for m in _HIS_RE.finditer(s):
        body = _fold(m.group(1))
        ad = next((w for w in _HIS_AD_RE.findall(body) if w in adlar), None)
        if ad is None:
            continue
        num = _HIS_SAYI_RE.search(body)
        try:
            v = float(num.group(0).replace(",", ".")) if num else _ORTA_SIDDET
        except ValueError:
            v = _ORTA_SIDDET
        v = max(0.0, min(1.0, v)) if math.isfinite(v) else 0.0
        if v > 0.0 and (his is None or v > siddet):
            his, siddet = ad, v
    text = " ".join(_HIS_RE.sub(" ", s).split())
    return text, his, (siddet if his else 0.0)


def _media_konu(media: str) -> str:
    """Karşılaşmanın konusu yalnız bir MEDYA başlığından (D15): olaydaki `media` ham ön plan pencere başlığıdır;
    medya başlığı değilse (belge, posta, sohbet sekmesi…) konu yoktur. Tarayıcı adı/sayaç biçim okumasıyla atılır."""
    try:
        from perception import screen_state

        baslik = screen_state.media_title_of(str(media or ""))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return ""
    # Geniş etkinlik kalıbı (`page_of` "medya") burada kullanılmaz: kalıcı konu yalnız servis sekme sonekiyle
    # kesin tanınan bir yayın başlığıdır; posta/sohbet/editör başlığı asla.
    return " ".join(str(baslik or "").split())[:120]


def status() -> dict:
    chat_active = is_chat_active()   # outside the lock (is_chat_active takes its own)
    with _lock:
        return {"last_desc": _state["last_desc"], "last_at": float(_state.get("last_at") or 0.0),
                "skipped": _state["skipped"], "seen": int(_state.get("seen") or 0),
                "self_window_skips": int(_state.get("self_window_skips") or 0),
                "chat_active": chat_active, "handler": bool(_state["handler"])}


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="watch_react",
    summary="Birlikte izlerken gördüğü sahne: anlık görüntü + yorum dürtüsü (söz Lucy'nin kararı)",
    reads=("scene", "chat_lock"),
    writes=("urges",),
    subscribes=(_bus.SCENE_OBSERVED, _bus.SCREEN_STATE),
    publishes=(),
    flag="JARVIS_MODULE_WATCH_REACT",
))


def _on_scene(scene="", prev="", diff=0.0, media="", heard="", spike=False, self_window=False, screen_version=None,
              **_p):
    if MANIFEST.enabled():
        note_scene(scene, prev=prev, diff=diff, media=media, heard=heard, spike=spike, self_window=self_window,
                   interest=_p.get("interest"))


# Ekran Durumu olayları içinde izlenen şeyin kendisinin değiştiği anlar (biçim: olay türü, anlam yorumu değil). Başlık /
# monitör kıpırtısı (terminal spinner, odak değişimi) yorum isteği doğurmaz.
_YORUM_OLAYLARI = ("page_changed", "playback_started", "playback_paused", "media_changed")


def _on_screen_state(kind="", page_title="", **_p) -> None:
    """A Screen State event feeds the `yorum` urge (whether she says anything is her life loop's decision)."""
    if kind not in _YORUM_OLAYLARI or not MANIFEST.enabled():
        return
    from core.mind import initiative

    initiative.feed_event("yorum", "ekran_olayi", reason=f"ekran: {kind} {str(page_title or '')[:60]}".strip())


_bus.subscribe(_bus.SCENE_OBSERVED, _on_scene, module="watch_react")
_bus.subscribe(_bus.SCREEN_STATE, _on_screen_state, module="watch_react")
