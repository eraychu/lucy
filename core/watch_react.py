"""Kendiliğinden tepki motoru (birlikte izleme).

Ekrandaki sahne değiştiğinde Lucy kısa bir yorum yapar — ama spam yapmaz:
- Aynı sahne tekrar yorumlanmaz (kelime benzerliği).
- İki yorum arası en az `watch.react_min_gap_sec` (varsayılan 30 sn).
- 10 dakikada en fazla `watch.react_max_per_10min` (4), saatte `watch.react_max_per_hour` (20).
- Lucy/kullanıcı konuşurken sessiz kalır; tasarruf modunda kapanır.

Ses çıkışı `set_handler()` ile dışarıdan bağlanır (main.py -> speaker.speak).
"""
import re
import threading
import time
from collections import deque

from core.jarvis_log import get_logger

log = get_logger("watch")

_NEG = {"bir", "bu", "şu", "ve", "ile", "çok", "daha", "gibi", "olan", "var", "yok",
        "için", "de", "da", "ki", "mi", "ama", "görünüyor", "görülüyor", "ekranda"}
# Sessizlik sözleşmesi: model "konuşmaya değmez" derse SADECE bu etiketi yazar.
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)
# Cümle içindeki gizli etiketler ([mutlu] vb.) sese/karşılaştırmaya karışmasın.
_TAG_RE = re.compile(r"\[[^\]\n]{1,24}\]", re.IGNORECASE)
_lock = threading.Lock()
_state = {
    "handler": None,
    "last": 0.0,
    "times": deque(maxlen=64),
    "last_desc": "",
    "spoken": 0,
    "last_line": "",
    "skipped": "",
    "styles": 0,
    "lines": deque(maxlen=4),
    "silent": 0,
    # Aynı sahnenin tekrar tekrar yorumlanmasını engelleyen kısa hafıza.
    "seen_descs": deque(maxlen=8),
    "self_window_skips": 0,
    "last_at": 0.0,
    # Sohbet kilidi: kullanıcı konuşurken/cevap beklenirken proaktif yorum yapılmaz.
    "chat_until": 0.0,
}


def _note_scene(scene: str) -> None:
    """Sahneyi işlendi olarak işaretle (LLM sussa/tekrar etse bile tekrar sorulmasın)."""
    with _lock:
        _state["last_desc"] = scene
        try:
            _state["seen_descs"].append(scene)
        except Exception:
            pass


def _scene_seen(scene: str) -> bool:
    with _lock:
        old = list(_state.get("seen_descs") or [])
    return any(_similar(scene, s) for s in old)

# Tepkiler tek düze olmasın: sırayla farklı tavırlar denenir.
STYLES = (
    "Merak et: 'acaba ne olacak' havasında kısa bir soru sor.",
    "Hafif şaşır, tepkini belli et.",
    "Espri yap, hafif dalga geç.",
    "Tahmin yürüt: birazdan ne olacağını söyle.",
    "Eray'a doğrudan kısa bir soru sor.",
    "Heyecanlan, tempoyu yükselt.",
    "Sakin ama fikir belirten bir yorum yap.",
    "Duyduğun söze gönderme yap, bağlantı kur.",
)


def set_handler(fn) -> None:
    """Lucy konuşsun mu? fn(text) -> bool (konuştuysa True)."""
    with _lock:
        _state["handler"] = fn


def set_chat_active(active: bool = True, hold_sec: float = 25.0) -> None:
    """Sohbet kilidi: aktifken `hold_sec` boyunca proaktif yorum üretilmez.

    main tur başında ve cevap bitiminde çağırır. Böylece izleme yorumu
    kullanıcının sorusunun/cevabın ortasına girmez.
    """
    with _lock:
        _state["chat_until"] = (
            time.monotonic() + max(0.0, float(hold_sec)) if active else 0.0
        )


def is_chat_active() -> bool:
    with _lock:
        return time.monotonic() < float(_state.get("chat_until") or 0.0)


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


def _busy() -> bool:
    try:
        from tools.video_audio import lucy_speaking
        if lucy_speaking():
            return True
    except Exception:
        pass
    try:
        from core import metrics
        if metrics.economy_mode():
            return True
    except Exception:
        pass
    return False


def maybe_react(scene: str, prev: str = "", diff: float = 0.0, media: str = "",
                heard: str = "", spike: bool = False, self_window: bool = False):
    """Sahne yeni ve ilginçse kısa, canlı bir yorum üretir ve konuşturur. Yoksa None.

    `heard`: son duyulan konuşma (transkript) — yorum gerçekçi olsun diye bağlama girer.
    `spike`: ses patlaması (kahkaha/bağırma) — görüntü aynı olsa da tepki verilir.
    """
    scene = " ".join(str(scene or "").split())[:400]
    if not scene:
        return None
    # Kendi penceremiz (Jarvis 3D / Lucy) sahne sanılmasın; bkz. tools/video maskeleme.
    if self_window or "jarvis 3d" in scene.casefold():
        with _lock:
            _state["skipped"] = "self_window"
            _state["self_window_skips"] = int(_state.get("self_window_skips") or 0) + 1
        return None
    try:
        from core import state_manager
        if not state_manager.can("screen_comment"):
            _state["skipped"] = "state_locked"
            return None
    except Exception:
        pass
    if is_chat_active():
        # Kullanıcıyla sohbet sürüyor (veya cevap bekleniyor): proaktif yorum yapma.
        _state["skipped"] = "chat_active"
        return None
    if not bool(_cfg("watch.react", True)):
        return None
    prev = " ".join(str(prev or _state.get("last_desc") or "").split())[:400]
    if not spike and _similar(scene, prev) and float(diff or 0.0) < 0.12:
        _state["skipped"] = "similar"
        return None
    if not spike and _scene_seen(scene) and float(diff or 0.0) < 0.12:
        _state["skipped"] = "same_scene"
        return None
    if _busy():
        _state["skipped"] = "busy"
        return None

    min_gap = float(_cfg("watch.react_min_gap_sec", 30) or 30)
    max_10 = int(_cfg("watch.react_max_per_10min", 4) or 4)
    max_hour = int(_cfg("watch.react_max_per_hour", 20) or 20)
    now = time.monotonic()
    with _lock:
        handler = _state["handler"]
        if handler is None:
            _state["skipped"] = "no_handler"
            return None
        if now - float(_state["last"] or 0.0) < min_gap:
            _state["skipped"] = "min_gap"
            return None
        recent = [t for t in _state["times"] if now - t <= 600]
        if len(recent) >= max_10:
            _state["skipped"] = "10min_limit"
            return None
        if len([t for t in _state["times"] if now - t <= 3600]) >= max_hour:
            _state["skipped"] = "hour_limit"
            return None
        # Yorum üretimi 1 sn sürebilir; yerini ŞİMDİDEN ayır (çift yorum olmasın).
        _state["last"] = now
        _state["times"].append(now)

    with _lock:
        style = STYLES[int(_state.get("styles", 0)) % len(STYLES)]
        _state["styles"] = int(_state.get("styles", 0)) + 1
        recent = " | ".join(list(_state.get("lines") or []))
    heard_txt = " ".join(str(heard or "").split())[:220]
    context = (
        f"Eray seninle birlikte video izliyor. Ekranda şu an: {scene}. "
        f"Önceki sahne: {prev or 'bilinmiyor'}. "
        f"Duyulan son konuşma: {heard_txt or 'yok'}. Medya: {media or 'bilinmiyor'}. "
        f"Tavrın: {style} "
        "En fazla 2 kısa cümle (20 kelimeyi geçme), samimi ve doğal konuş; "
        "görmediğin/duymadığın şeyi uydurma; klişe 'vay canına' deme. "
        "Söyleyecek gerçekten ilginç, komik ya da faydalı bir şeyin yoksa (sahne sıradan, "
        "değişim önemsiz) SADECE [SESSIZ] yaz; boş laf kalabalığı yapma."
        + (f" Şu son yorumlarını TEKRAR ETME: {recent}" if recent else "")
    )
    from core import mind

    def _produce(avoid: str) -> str:
        try:
            from core.live_voice import generate_live_reaction
            ctx = context + (f" {avoid}." if avoid else "")
            raw = (generate_live_reaction(ctx, fallback="") or "").strip()
        except Exception as exc:
            log.warning(f"yorum üretilemedi: {exc}")
            return ""
        line = " ".join(_TAG_RE.sub(" ", raw).split())[:180]
        if not _SILENT_RE.search(raw) and len(_words(line)) < 2:
            return ""
        return raw

    def _deliver(line: str) -> bool:
        try:
            return bool(handler(line))
        except Exception as exc:
            log.warning(f"yorum konuşulamadı: {exc}")
            return False

    res = mind.say("watch", _produce, _deliver)
    if not res.spoken:
        if res.reason == "sessiz/boş":
            _state["silent"] = int(_state.get("silent") or 0) + 1
            _state["skipped"] = "silent_tag"
        elif res.reason.startswith("tekrar"):
            _state["skipped"] = "repeat_line"
        else:
            _state["skipped"] = res.reason or "not_spoken"
        _note_scene(scene)
        return None
    line = res.text

    _note_scene(scene)
    with _lock:
        _state["spoken"] += 1
        _state["last_at"] = now
        _state["last_line"] = line
        _state["lines"].append(line)
        _state["skipped"] = ""
    try:
        from core import agent_events
        agent_events.emit("watch_reaction", scene=scene[:200], line=line, diff=round(float(diff or 0), 3))
    except Exception:
        pass
    log.info(f"kendiliğinden yorum: {line}")
    return line


def status() -> dict:
    with _lock:
        return {"spoken": _state["spoken"], "last_desc": _state["last_desc"],
                "last_line": _state["last_line"], "skipped": _state["skipped"],
                "silent": int(_state.get("silent") or 0),
                "last_at": float(_state.get("last_at") or 0.0),
                "seen": len(_state.get("seen_descs") or []),
                "self_window_skips": int(_state.get("self_window_skips") or 0),
                "chat_active": time.monotonic() < float(_state.get("chat_until") or 0.0),
                "handler": bool(_state["handler"])}


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="watch_react",
    summary="Ekranda yeni/ilginç sahne görünce kısa canlı yorum",
    reads=("scene", "mood", "chat_lock"),
    writes=("voice",),
    subscribes=(_bus.SCENE_OBSERVED, _bus.CHAT_ACTIVE),
    publishes=(),
    flag="JARVIS_MODULE_WATCH_REACT",
))


def _on_scene(scene="", prev="", diff=0.0, media="", heard="", spike=False, self_window=False, **_p):
    if MANIFEST.enabled():
        maybe_react(scene, prev=prev, diff=diff, media=media, heard=heard, spike=spike,
                    self_window=self_window)


def _on_chat_active(hold_sec=25.0, active=True, **_p) -> None:
    set_chat_active(active, hold_sec=hold_sec)


_bus.subscribe(_bus.SCENE_OBSERVED, _on_scene, module="watch_react")
_bus.subscribe(_bus.CHAT_ACTIVE, _on_chat_active, module="watch_react")
