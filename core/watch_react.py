"""Kendiliğinden tepki motoru (birlikte izleme).

Ekrandaki sahne değiştiğinde Lucy kısa bir yorum yapabilir:
- Aynı sahne tekrar yorumlanmaz (kelime benzerliği).
- Lucy/kullanıcı konuşurken sessiz kalır; tasarruf modunda kapanır.
- `canlilik.v1` açık (ADR-044, Adım 3): kota, en az ara ve sıralı tavır yoktur. Yeni sahne (kare farkıyla), Omni'nin
  ilginç anı ve Ekran Durumu olayı (`screen.state`: sayfa / oynatma / izlenen içerik değişti) `yorum` dürtüsünü besler;
  söz dürtü ateşlenince doğar (VoiceGate → initiative). Ateşlenince model ya söz söyler ya [SESSIZ] der; tavrını kendi
  anlık hali seçer (canlı tepki istemi ruh hali bloğunu taşır).
- Bayrak kapalı (eski yol): iki yorum arası en az `watch.react_min_gap_sec`, 10 dakikada / saatte tavan, `STYLES`
  sırası.

Ses çıkışı `set_handler()` ile dışarıdan bağlanır (main.py -> speaker.speak).
"""
from core.jarvis_log import swallowed as _swallowed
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
_TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]", re.IGNORECASE)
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
    # Sohbet kilidi (yalnız canlilik.v1 KAPALI yolda): kullanıcı konuşurken/cevap beklenirken proaktif yorum yapılmaz.
    # Bayrak açıkken yerini konuşma zemini alır (is_chat_active → core/mind/urges.floor).
    "chat_until": 0.0,
}


def _note_scene(scene: str) -> None:
    """Sahneyi işlendi olarak işaretle (LLM sussa/tekrar etse bile tekrar sorulmasın)."""
    with _lock:
        _state["last_desc"] = scene
        try:
            _state["seen_descs"].append(scene)
        except Exception:
            _swallowed()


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
    """Sohbet sürüyor mu? `canlilik.v1` açık: konuşma zemini (Eray konuşuyor ya da Lucy'nin sırası; sabit süre yok —
    core/mind/urges.floor). Kapalı: eski sabit süreli kilit (`chat_until`)."""
    from core.mind import initiative

    if initiative.canlilik_acik():
        return initiative.floor_busy()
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
        _swallowed()
    try:
        from core import metrics
        if metrics.economy_mode():
            return True
    except Exception:
        _swallowed()
    return False


def deliver(line: str) -> bool:
    """Kendiliğinden sözü bağlı ses çıkışına ver (izleme yorumu ve anlatım aynı çıkışı kullanır)."""
    with _lock:
        handler = _state["handler"]
    if handler is None:
        return False
    try:
        return bool(handler(line))
    except Exception as exc:  # noqa: BLE001 — ses çıkışı hatası sözü düşürür, izleme sürer
        log.warning(f"söz konuşulamadı: {exc}")
        return False


def has_handler() -> bool:
    with _lock:
        return _state["handler"] is not None


def maybe_react(scene: str, prev: str = "", diff: float = 0.0, media: str = "",
                heard: str = "", spike: bool = False, self_window: bool = False,
                screen_version: int | tuple | None = None, interest: float | None = None):
    """Sahne yeni ve ilginçse kısa, canlı bir yorum üretir ve konuşturur. Yoksa None.

    `heard`: son duyulan konuşma (transkript) — yorum gerçekçi olsun diye bağlama girer.
    `spike`: ses patlaması (kahkaha/bağırma) — görüntü aynı olsa da tepki verilir.
    `interest`: sahne Omni'nin ilginç anından geldiyse skoru (dürtüyü `initiative.note_interest` zaten besledi).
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
    from core.mind import initiative

    if initiative.canlilik_acik():
        return _react_live(scene, prev, diff, media, heard, spike, screen_version, interest)
    return _react_legacy(scene, prev, diff, media, heard, spike, screen_version)


def _react_live(scene: str, prev: str, diff: float, media: str, heard: str, spike: bool,
                screen_version, interest: float | None):
    """Bayrak açık: sahne yorum dürtüsünü besler; söz dürtü ateşlenince (VoiceGate → initiative) doğar."""
    if not bool(_cfg("watch.react", True)):
        return None
    prev = " ".join(str(prev or _state.get("last_desc") or "").split())[:400]
    if not spike and float(diff or 0.0) < 0.12 and (_similar(scene, prev) or _scene_seen(scene)):
        _state["skipped"] = "similar" if _similar(scene, prev) else "same_scene"
        return None
    from core.mind import initiative

    if interest is None:
        # Yeni bir sahne (izleme döngüsü saniyede bir bakabilir): küçük kıpırtı neredeyse hiç, büyük değişim belirgin
        # (fark²; ses patlaması tam). Güçlü an Omni'nin ilginç anından gelir (dürtüyü note_interest zaten besledi).
        d = max(0.0, min(1.0, float(diff or 0.0)))
        initiative.feed_event("yorum", "sahne", scale=max(d * d, 1.0 if spike else 0.0), reason=f"sahne: {scene[:80]}")
    if is_chat_active():
        _state["skipped"] = "chat_active"
        return None
    if _busy():
        _state["skipped"] = "busy"
        return None
    if not has_handler():
        _state["skipped"] = "no_handler"
        return None
    context = _live_context(scene, prev, media, heard)
    # Sahne yalnız yorumlandıysa "görüldü" sayılır: dürtü ateşlenmediği / zemin dolu olduğu için konuşulmayan an sonra
    # yeniden tartılabilir (yorumlanmamış sahne kara listeye girmez).
    return _say_and_note("watch", context, scene, diff, screen_version, note_unspoken=False)


def _live_context(scene: str, prev: str, media: str, heard: str) -> str:
    """Yorum istemi (bayrak açık): sıralı tavır yok — tavrı Lucy'nin o anki hali seçer (canlı tepki sistemi ruh hali
    bloğunu taşır); uzunluk sayısı yok."""
    with _lock:
        recent = " | ".join(list(_state.get("lines") or []))
    heard_txt = " ".join(str(heard or "").split())[:220]
    return (
        f"Eray seninle birlikte ekrana bakıyor. Ekranda şu an: {scene}. "
        f"Önceki sahne: {prev or 'bilinmiyor'}. "
        f"Duyulan son konuşma: {heard_txt or 'yok'}. Medya: {media or 'bilinmiyor'}. "
        "Bu ana nasıl tepki vereceğini o anki hâlin ve sahnenin kendisi belirlesin (merak, şaşkınlık, espri, tahmin, "
        "soru… içinden ne geliyorsa); hazır bir kalıba uyma. Kısa, samimi ve doğal konuş; "
        "görmediğin/duymadığın şeyi uydurma. "
        "Söyleyecek gerçekten ilginç, komik ya da anlamlı bir şeyin yoksa SADECE [SESSIZ] yaz."
        + (f" Şu son yorumlarını TEKRAR ETME: {recent}" if recent else "")
    )


def _say_and_note(intent: str, context: str, scene: str, diff: float, screen_version, now: float | None = None,
                  note_unspoken: bool = True):
    """Ortak üretim + teslim + kayıt (iki yol aynı VoiceGate kapısından konuşur). `now`: yorumun başladığı an;
    `note_unspoken`: konuşulmayan sahne de "görüldü" sayılsın mı (eski yol: evet)."""
    from core import mind

    def _produce(avoid: str) -> str:
        try:
            from core.live_voice import generate_live_reaction
            ctx = context + (f" {avoid}." if avoid else "")
            raw = (generate_live_reaction(ctx, fallback="") or "").strip()
        except (ImportError, RuntimeError, OSError, TypeError, ValueError) as exc:   # model hatası yorumu düşürür
            log.warning(f"yorum üretilemedi: {exc}")
            return ""
        line = " ".join(_TAG_RE.sub(" ", raw).split())[:180]
        if not _SILENT_RE.search(raw) and len(_words(line)) < 2:
            return ""
        return raw

    # Tazelik (ADR-043 A4): sahneye bakıldıktan sonra sayfa değiştiyse söz seslendirilmeden atılır.
    res = mind.say(intent, _produce, deliver, screen_version=screen_version)
    if not res.spoken:
        if res.reason == "sessiz/boş":
            _state["silent"] = int(_state.get("silent") or 0) + 1
            _state["skipped"] = "silent_tag"
        elif res.reason.startswith("tekrar"):
            _state["skipped"] = "repeat_line"
        else:
            _state["skipped"] = res.reason or "not_spoken"
        if note_unspoken:
            _note_scene(scene)
        return None
    line = res.text

    _note_scene(scene)
    with _lock:
        _state["spoken"] += 1
        _state["last_at"] = time.monotonic() if now is None else now
        _state["last_line"] = line
        _state["lines"].append(line)
        _state["skipped"] = ""
    try:
        from core import agent_events
        agent_events.emit("watch_reaction", scene=scene[:200], line=line, diff=round(float(diff or 0), 3))
    except Exception:
        _swallowed()
    log.info(f"kendiliğinden yorum: {line}")
    return line


def _react_legacy(scene: str, prev: str, diff: float, media: str, heard: str, spike: bool, screen_version):
    """Bayrak kapalı: eski yol aynen (en az ara, 10 dk / saatlik tavan, sıralı tavır)."""
    # Konuşma izni (kullanıcı etkinliği + rica) VoiceGate → core.mind.initiative'de verilir.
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
    return _say_and_note("watch", context, scene, diff, screen_version, now=now)


def status() -> dict:
    chat_active = is_chat_active()   # kilit DIŞINDA (is_chat_active kendi kilidini alır)
    with _lock:
        return {"spoken": _state["spoken"], "last_desc": _state["last_desc"],
                "last_line": _state["last_line"], "skipped": _state["skipped"],
                "silent": int(_state.get("silent") or 0),
                "last_at": float(_state.get("last_at") or 0.0),
                "seen": len(_state.get("seen_descs") or []),
                "self_window_skips": int(_state.get("self_window_skips") or 0),
                "chat_active": chat_active,
                "handler": bool(_state["handler"])}


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="watch_react",
    summary="Ekranda yeni/ilginç sahne görünce kısa canlı yorum",
    reads=("scene", "mood", "chat_lock"),
    writes=("voice",),
    subscribes=(_bus.SCENE_OBSERVED, _bus.CHAT_ACTIVE, _bus.SCREEN_STATE),
    publishes=(),
    flag="JARVIS_MODULE_WATCH_REACT",
))


def _on_scene(scene="", prev="", diff=0.0, media="", heard="", spike=False, self_window=False, screen_version=None,
              **_p):
    if MANIFEST.enabled():
        maybe_react(scene, prev=prev, diff=diff, media=media, heard=heard, spike=spike,
                    self_window=self_window, screen_version=screen_version, interest=_p.get("interest"))


# Ekran Durumu olayları içinde izlenen şeyin kendisinin değiştiği anlar (biçim: olay türü, anlam yorumu değil). Başlık /
# monitör kıpırtısı (terminal spinner, odak değişimi) yorum isteği doğurmaz.
_YORUM_OLAYLARI = ("page_changed", "playback_started", "playback_paused", "media_changed")


def _on_screen_state(kind="", page_title="", **_p) -> None:
    """Bayrak açık: Ekran Durumu olayı yorum dürtüsünü besler (söz, sahne geldiğinde dürtü ateşlenirse)."""
    if kind not in _YORUM_OLAYLARI or not MANIFEST.enabled():
        return
    from core.mind import initiative

    initiative.feed_event("yorum", "ekran_olayi", reason=f"ekran: {kind} {str(page_title or '')[:60]}".strip())


def _on_chat_active(hold_sec=25.0, active=True, **_p) -> None:
    from core.mind import initiative

    if initiative.canlilik_acik():
        return   # sabit süreli kilit yok; zemin girişini frontend_bridge.set_chat_hold yapar
    set_chat_active(active, hold_sec=hold_sec)


_bus.subscribe(_bus.SCENE_OBSERVED, _on_scene, module="watch_react")
_bus.subscribe(_bus.CHAT_ACTIVE, _on_chat_active, module="watch_react")
_bus.subscribe(_bus.SCREEN_STATE, _on_screen_state, module="watch_react")
