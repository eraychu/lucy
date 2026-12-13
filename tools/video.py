"""Birlikte video izleme: sistem sesini dinler, yazıya döker, başlık/oynatma bilgisiyle birleştirir."""
from core.jarvis_log import swallowed as _swallowed
import re
import threading
import time
from typing import Any
from collections import deque

from core.jarvis_log import get_logger
from tools import video_audio

log = get_logger("video")
CHUNK_SEC = 14.0          # ESKİ parça uzunluğu; izlerken `watch.chunk_sec` (6 sn, örtüşmeli + VAD; ADR-043 A4e)
OVERLAP_SEC = 0.8
KEEP_SEC = 15 * 60        # transkript hafızası
MAX_SESSION_SEC = 4 * 3600
LOOK_WIDTH = 1280         # width of the frame sent to the vision model (the 512 px poll frame only feeds the cheap diff)

_lock = threading.Lock()
_transcript = deque()     # (monotonic_zaman, metin)
_comments = deque(maxlen=6)
_state = {"thread": None, "stop": threading.Event(), "recorder": None, "started": 0.0,
          "error": "", "chunks": 0, "speech": 0, "shared": False}
_HALL_RE = re.compile(r"(altyazı|izlediğiniz için|abone ol|amara\.org|thanks for watching)", re.I)

# Görsel kare örnekleme durumu: "göremedim ama duydum" sorununu çözer.
_vision = {
    "desc": "", "at": 0.0, "sent": 0, "hour": 0, "count": 0,
    "thread": None, "error": "", "prev": None,
}


def _frame_decision(diff: float, spike: bool, activity: str, now: float, dt: float, ctx=None) -> bool:
    """Omni-off fallback (C4 T4, ADR-051): does Lucy look at this frame? The changed scene / audio burst feeds her
    curiosity (`attention.feed_curiosity`, shared habituation) and only `initiative.allows_look` rolls it (privacy:
    meeting / away / Omni pause / `screen.vision_on_change` off -> never). No threshold, timer or quota."""
    from core.mind import initiative
    from perception import attention, interest

    stim = max(interest.scene_part(diff), 1.0 if spike else 0.0)
    attention.feed_curiosity(stim, activity, dt, "yedek izleme: sahne" if not spike else "yedek izleme: ses")
    ok, _why = initiative.allows_look(ctx, now)
    return bool(ok)


def _note_fallback_look(outcome: str, page_version) -> None:
    """After a fallback look: shared habituation (attention is its only writer), curiosity spent, watch evidence."""
    try:
        from core.mind import initiative
        from perception import attention

        if outcome == "looked":
            attention.note_look(None, page_version)
        initiative.note_looked(outcome)
    except (ImportError, ValueError, KeyError, TypeError, OSError):
        _swallowed()
    try:
        from perception import watch_activity

        watch_activity.note_look(outcome)
    except (ImportError, ValueError, TypeError, OSError):
        _swallowed()


def _away_blocked() -> bool:
    """The one away switch (`presence.away_calls_blocked`): while Eray is away no model call (frame look, transcription)
    is made for the watch; the loops below keep running and pick up by themselves when he is back."""
    try:
        from core import presence
        return bool(presence.away_calls_blocked())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _vision_worker(stop):
    """Omni kapalıyken yedek sahne takibi: 0,25 sn'de bir ucuz kare farkı; bakış MERAKTAN (`_frame_decision`).

    - Değişen sahne / ses patlaması merakı besler; bakışı yalnız `initiative.allows_look` yuvarlar (ADR-044: eşik,
      zamanlayıcı, kota yok). Aynı sayfaya alışma `perception.attention` ile ortaktır.
    - Analiz sürerken yeni kare biriktirilmez (tek işçi, son kare önceliği).
    """
    from core import preferences

    poll = max(0.2, float(preferences.get("watch.poll_sec", 0.25) or 0.25))   # engineering: cheap frame-diff poll
    width = int(preferences.get("watch.frame_width", 512) or 512)
    spike_on = bool(preferences.get("watch.audio_spike", True))
    prev_thumb = None
    prev_level = 0.0
    last_t = 0.0
    while not stop.is_set():
        if stop.wait(poll):
            break
        try:
            from core import state_manager
            if not state_manager.can("watch"):
                continue
        except Exception:
            _swallowed()
        try:
            if not preferences.get("watch.vision_frames", True):
                continue
            if _away_blocked():
                prev_thumb = None   # what changes while he is away is not a "change" he missed
                continue
            try:
                from core import metrics
                if metrics.economy_mode():
                    continue
            except Exception:
                _swallowed()
            rec = _state.get("recorder")
            level = float(getattr(rec, "level", 0.0) or 0.0) if rec is not None else 0.0
            if level < 0.002:
                prev_thumb = None  # ses yok: döndüğünde "tam değişim" sayılsın
                prev_level = level
                continue
            # Ses patlaması (kahkaha/bağırma/müzik girişi): görüntü sabit olsa da merakı uyandırır.
            spike = bool(spike_on and level > 0.02 and level > max(0.008, prev_level * 2.2))
            prev_level = level
            img = _grab_screen(width)
            thumb = _thumb(img)
            diff = 1.0
            if prev_thumb is not None:
                from core.screen_watcher import compute_frame_diff
                diff = compute_frame_diff(prev_thumb, thumb)
            prev_thumb = thumb   # diff is frame-to-frame; an unlooked change is not re-counted on the next poll
            now = time.time()
            dt = min(max(0.0, now - last_t), 5.0) if last_t else poll   # engineering: a long gap does not inflate feed
            last_t = now
            from core.mind import initiative
            ctx = initiative.sense()
            if not _frame_decision(diff, spike, ctx.activity, now, dt, ctx):
                continue
            # The poll frame is small (cheap diff); the look itself is a fresh full-size grab so small text stays readable
            # for the model (audit D3). A failed grab falls back to the poll frame.
            try:
                look_img = _grab_screen(LOOK_WIDTH)
            except Exception:  # noqa: BLE001
                _swallowed()
                look_img = img
            _fallback_look(look_img, thumb, diff, spike)
        except Exception as exc:
            _vision["error"] = f"{type(exc).__name__}: {exc}"[:120]


def _fallback_look(img, thumb, diff: float, spike: bool) -> str:
    """One VLM look at the grabbed frame; outcome spends curiosity (`_note_fallback_look`). Returns the outcome."""
    from tools import vision as _vis
    from perception import screen_state
    # Kare ana monitörden: damga ana monitör / odak kimliğine göre (tur 2 N3; screen_state.frame_stamp).
    page_version = screen_state.frame_stamp()[0]
    try:
        text = _vis.analyze_frame_fast(_encode_jpeg(img), max_tokens=160)
    except Exception as exc:  # noqa: BLE001 — incl. llm_gateway.RunawayLoop: the look failed, nothing leaks
        _vision["error"] = f"{type(exc).__name__}: {exc}"[:120]
        _note_fallback_look("failed", page_version)
        return "failed"
    if not text:
        _vision["error"] = "hızlı analiz boş döndü"
        _note_fallback_look("failed", page_version)
        return "failed"
    old_desc = _vision.get("desc") or ""
    _vision.update(desc=text[:600], at=time.monotonic(), sent=int(_vision.get("sent", 0)) + 1,
                   count=int(_vision.get("count", 0)) + 1, prev=thumb, error="")
    _note_fallback_look("looked", page_version)
    try:
        from core import metrics
        metrics.count("vision_cagri", 1)
    except Exception:
        _swallowed()
    try:
        from core import bus, modules
        modules.load_builtin()
        heard = " ".join(_recent_transcript(40)[-3:])
        bus.publish(bus.SCENE_OBSERVED, scene=text, prev=old_desc, diff=diff,
                    media=_media_line(), heard=heard, spike=spike,
                    self_window=_own_window_active(), screen_version=page_version)
    except Exception:
        _swallowed()
    return "looked"


def _scene_line() -> str:
    """Görülen sahne: Ekran Durumu'nda bu sayfaya ait taze bakış varsa o (ADR-043 A4), yoksa eski otomatik kare."""
    from perception import screen_state

    s = screen_state.snapshot()
    if s.gorsel and s.gorsel.page_version == s.page_version:
        return f"{s.gorsel.metin} (yaklaşık {max(0, int(time.time() - s.gorsel.ts))} sn önce)"
    return last_frame_desc()


def last_frame_desc() -> str:
    """Son alınan karenin (VLM) özeti, yaş bilgisiyle. Yoksa ""."""
    if not _vision.get("desc"):
        return ""
    age = max(0, int(time.monotonic() - float(_vision.get("at") or 0.0)))
    return f"{_vision['desc']} (yaklaşık {age} sn önce)"


def _own_window_active() -> bool:
    """Ön plandaki pencere Lucy/Jarvis'in kendi penceresi mi?"""
    try:
        from body import pet_windows
        own = pet_windows.get_own_hwnds()
        if not own:
            return False
        import ctypes
        return int(ctypes.windll.user32.GetForegroundWindow() or 0) in own
    except Exception:
        return False


def _mask_own_windows(img, mon) -> None:
    """Lucy/Jarvis pencerelerini ekran görüntüsünde siyahla kapat."""
    try:
        from body import pet_windows
        from PIL import ImageDraw
        own = pet_windows.get_own_hwnds()
        if not own:
            return
        sx = img.width / max(1, int(mon.get("width") or img.width))
        sy = img.height / max(1, int(mon.get("height") or img.height))
        draw = ImageDraw.Draw(img)
        for hwnd in own:
            r = pet_windows.get_window_rect(int(hwnd))
            if r is None:
                continue
            x1 = int((int(r.left) - int(mon.get("left", 0))) * sx)
            y1 = int((int(r.top) - int(mon.get("top", 0))) * sy)
            x2 = int((int(r.right) - int(mon.get("left", 0))) * sx)
            y2 = int((int(r.bottom) - int(mon.get("top", 0))) * sy)
            if x2 > 0 and y2 > 0 and x1 < img.width and y1 < img.height:
                draw.rectangle([max(0, x1), max(0, y1), min(img.width, x2), min(img.height, y2)],
                               fill=(0, 0, 0))
    except Exception:
        _swallowed()


def _grab_screen(max_width: int = 640):
    """Ana monitörden küçültülmüş PIL kare (yakalama ~15 ms)."""
    import mss
    from PIL import Image

    with mss.mss() as sct:
        mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.BILINEAR)
    _mask_own_windows(img, mon)
    return img


def _encode_jpeg(img, quality: int = 70) -> str:
    import base64
    import io

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _thumb(img):
    """160x90 gri parmak izi (piksel farkı için)."""
    from PIL import Image

    return img.convert("L").resize((160, 90), Image.Resampling.BILINEAR)


AUDIO_EVIDENCE_SEC = 20.0   # sistem sesi bu kadar sn susarsa "izliyor" kanıtı düşer


def is_playing(window: float = AUDIO_EVIDENCE_SEC) -> bool:
    """Etkinlik kanıtı: dinleme açık VE sistem sesi son `window` sn içinde gerçekten çaldı."""
    return is_listening() and (time.monotonic() - float(_state.get("audio_at") or 0.0)) < window


def _lucy_speaking() -> bool:
    """`video_audio.lucy_speaking` ile aynı kaynak (yayınlanan ön yüz durumu), ama `server`'ı içe AKTARMAZ (yüklü değilse
    — testler, sunucusuz çalışma — konuşma yok sayılır)."""
    import sys

    srv = sys.modules.get("server")
    state = getattr(srv, "last_state", None) if srv is not None else None
    return isinstance(state, dict) and state.get("state") == "speaking"


def audio_since(t0: float) -> bool:
    """CT1 B3: `t0`'dan (time.monotonic) SONRA, Lucy konuşmuyorken sistem sesi çaldı mı? Açılan sayfanın oynatma kanıtı
    yalnız budur: önceki videonun son 20 sn'lik sesi ya da Lucy'nin kendi sesi yeni sayfanın kanıtı değildir."""
    return is_listening() and float(_state.get("foreign_audio_at") or 0.0) > float(t0)


def _watch_label() -> str:
    """Kanıta dayalı etiket: YouTube yalnız medya/pencere başlığında gerçekten görünüyorsa söylenir."""
    from perception import screen_state

    s = screen_state.snapshot()
    if s.ts:
        page = s.page
    else:   # Omni kapalı: Ekran Durumu yazılmıyor → ön plan başlığının biçimi
        from tools.window_state import foreground_title

        page = screen_state.page_of(foreground_title())[0]
    return "YouTube videosu izliyorum." if page in ("youtube", "youtube_ana") else "Bir video izliyorum."


def _omni_paused() -> bool:
    """Omni görüşme / hassas pencere yüzünden yakalamayı durdurdu mu? O sırada hoparlör sesi (karşı tarafın sesi)
    yazıya dökülmez ve "izliyorum" denmez (hata avı C4)."""
    try:
        from perception import omni_watch

        return bool(omni_watch._state.get("paused"))
    except ImportError:
        return False


def _media_evidence() -> bool:
    """Ekranda medya var mı (Ekran Durumu: medya penceresi görünüyor ya da medya oynuyor)? Kendiliğinden başlayan
    dinlemede "video izliyorum" yalnız bununla denir; oyun / Discord / Spotify sesi video değildir (hata avı C4)."""
    from perception import screen_state

    s = screen_state.snapshot()
    if s.ts:
        return bool(s.media_window) or s.medya.durum == "oynuyor"
    try:   # Omni kapalı: Ekran Durumu yazılmıyor → görünen pencere başlıklarının biçimi
        from tools.window_state import foreground_title, visible_by_monitor

        titles = [foreground_title() or ""] + [t for _n, t in visible_by_monitor()]
        return any(screen_state.page_of(t)[0] in ("youtube", "youtube_ana", "medya") for t in titles if t)
    except Exception:  # noqa: BLE001 — başlıklar okunamazsa "bilinmiyor" ≠ "yok": ses kanıtı yeter
        return True


def _note_audio(rec) -> None:
    """Ses gerçekten çalıyorsa izleme etkinliğini başlat/tazele (core/activity, Aşama 2a)."""
    level = float(getattr(rec, "level", 0.0) or 0.0)
    if level < 0.002 or _omni_paused():
        return
    user_asked = _state.get("origin") == "user"
    if not user_asked and not _media_evidence():
        return
    _state["audio_at"] = time.monotonic()
    if not _lucy_speaking():   # CT1 B3: Lucy'nin kendi sesi sayfa kanıtı sayılmaz (`audio_since`)
        _state["foreign_audio_at"] = _state["audio_at"]
    from core.activity.feeders import media   # `watching` kaydının tek sahibi (stab1): ikinci kayıt açılmaz

    media.note_listening(level, user_asked=user_asked, label=_watch_label(),
                         why="Eray birlikte izlemeyi istedi" if user_asked else "sistem sesi algılanınca birlikte izleme")


def _chunk_sec() -> float:
    try:
        from core import config

        return max(3.0, float(config.get("watch.chunk_sec")))
    except (ImportError, KeyError, TypeError, ValueError):
        return 6.0


def _worker(stop, rec):
    last_text = ""
    prev_chunk_text = ""   # örtüşen kuyruğun önceki parçadaki metni (hata avı C11: sınırda kelime tekrarı)
    tail = None
    while not stop.is_set():
        if time.monotonic() - _state["started"] > MAX_SESSION_SEC:
            break
        if stop.wait(1.0):
            break
        if _omni_paused():
            # Görüşme / hassas pencere: hoparlördeki ses (karşı tarafın sesi) STT'ye gitmez, tampon atılır.
            if rec.buffered_seconds() > 0:
                rec.take()
            tail, prev_chunk_text = None, ""
            continue
        _note_audio(rec)
        if _away_blocked():
            if rec.buffered_seconds() > 0:   # nobody is watching: no transcription call, the buffer is dropped
                rec.take()
            tail, prev_chunk_text = None, ""
            continue
        if rec.buffered_seconds() < _chunk_sec():
            continue
        audio = rec.take()
        # Sessiz parçayı çeviriye gönderme (boş transkript). Konuşma olmayan parçayı VAD ayrıca eler.
        if float(getattr(rec, "level", 0.0) or 0.0) < 0.002:
            tail, prev_chunk_text = None, ""
            continue
        chunk = video_audio.join_tail(tail, audio)
        overlapped = tail is not None and len(tail) > 0
        tail = audio[-int(OVERLAP_SEC * video_audio.TARGET_RATE):] if len(audio) else None
        _state["chunks"] += 1
        try:
            raw = video_audio.transcribe(chunk)
        except Exception as exc:
            log.warning(f"transkripsiyon hatası: {exc}")
            prev_chunk_text = ""
            continue
        raw = (raw or "").strip()
        text = video_audio.drop_overlap(prev_chunk_text, raw) if overlapped else raw
        prev_chunk_text = raw
        if not text or _HALL_RE.search(text) or text == last_text:
            continue
        last_text = text
        _state["speech"] += 1
        with _lock:
            _transcript.append((time.monotonic(), text))
            cutoff = time.monotonic() - KEEP_SEC
            while _transcript and _transcript[0][0] < cutoff:
                _transcript.popleft()
    # Oto-izleme kayıt cihazı paylaşıldıysa onu kapatma (yeniden kullanılacak).
    if not _state.get("shared"):
        rec.stop()
    _state["shared"] = False
    from core.activity.feeders import media

    media.listening_stopped("video dinleme durdu")
    log.info("video dinleme durdu")


def _page_key() -> str:
    """Dinlenen sayfanın kimliği (Ekran Durumu; biçim). Aynı sayfada yeniden başlayan dinleme dökümü korur."""
    try:
        from perception import screen_state

        s = screen_state.snapshot()
        return f"{s.page}|{s.page_title}" if s.ts else ""
    except ImportError:
        return ""


def start_listening(existing_recorder=None, origin: str = "self") -> str:
    """Sistem sesini dinlemeyi başlatır (zaten açıksa dokunmaz; yalnız kökeni "user"a yükseltebilir).

    `existing_recorder`: oto-izleme zaten bir kayıt cihazı açtıysa onu kullan
    (aynı hoparlör kaynağına iki kez bağlanmayalım).
    `origin` (tur 2 N2): "user" YALNIZ Eray'ın açık isteğinde (birlikte izleme / anlatım). Lucy'nin kendi araç
    çağrısı (`watch_context`) ya da oto-izleme "self"dir: medya kanıtı ister, medya gidince kendiliğinden durur.
    """
    origin = "user" if origin == "user" else "self"
    th = _state["thread"]
    if th is not None and th.is_alive():
        if origin == "user":
            _state["origin"] = "user"   # Eray'ın isteği süren kendiliğinden dinlemeyi sahiplenir (oto-durdurma yok)
        return "Video sesini zaten dinliyorum."
    rec = existing_recorder or video_audio.LoopbackRecorder()
    if existing_recorder is None and not rec.start():
        _state["error"] = rec.error
        return f"Video sesini dinleyemiyorum: {rec.error}"
    stop = threading.Event()
    page = _page_key()
    same_page = bool(page) and page == _state.get("page")
    _state.update(stop=stop, recorder=rec, started=time.monotonic(), error="", chunks=0, speech=0,
                  shared=bool(existing_recorder), audio_at=0.0, origin=origin, page=page)
    if not same_page:   # tur 2 N5: aynı videoda duraklat-sürdür sonrası önceki döküm (bağlam) kaybolmaz
        with _lock:
            _transcript.clear()
    t = threading.Thread(target=_worker, args=(stop, rec), name="VideoListen", daemon=True)
    _state["thread"] = t
    t.start()

    # Görsel kare örnekleme: "göremedim ama duydum" yerine gerçek sahne bilgisi.
    _vision.update(desc="", at=0.0, prev=None, error="")
    try:
        from core import preferences
        try:
            from perception import omni_watch
            _omni_on = bool(omni_watch.status().get("running"))
        except Exception:
            _omni_on = False
        # Omni-Watch açıkken kare-başı VLM yok: ilginç anlarda tek kolaj çağrısı (perception.attention).
        if preferences.get("watch.vision_frames", True) and not _omni_on:
            vt = threading.Thread(target=_vision_worker, args=(stop,), name="VideoFrames", daemon=True)
            _vision["thread"] = vt
            vt.start()
    except Exception as exc:
        log.warning(f"kare örnekleme başlatılamadı: {exc}")
    try:
        import jarvis_bridge
        jarvis_bridge.send_status("Videoyu birlikte izliyorum")
    except Exception:
        _swallowed()
    return "Video sesini dinlemeye başladım."


def stop_listening() -> str:
    th = _state["thread"]
    if th is None or not th.is_alive():
        return "Zaten dinlemiyordum."
    _state["stop"].set()
    return "Video dinlemeyi bıraktım."


def is_listening() -> bool:
    th = _state["thread"]
    return bool(th and th.is_alive())


_auto: dict[str, Any] = {"thread": None, "stop": threading.Event(), "recorder": None}


def start_auto_watch() -> str:
    """Sistem sesi çalmaya başlayınca izlemeyi KENDİLİĞİNDEN başlatır.

    Mikrofon dinlemesinden bağımsızdır (WASAPI loopback). Sessizlikte hiçbir ücret
    oluşmaz: ses seviyesi eşiğin altındayken kare/transkript işlenmez.
    """
    from core import preferences

    try:
        from core import state_manager
        if not state_manager.can("watch"):
            return "otomatik izleme kapalı (durum kilidi)"
    except Exception:
        _swallowed()
    if not preferences.get("watch.auto_start", True):
        return "otomatik izleme kapalı"
    try:
        from perception import omni_watch
        if omni_watch.status().get("running"):
            return "Omni-Watch açık: izleme onun içinde (ayrı otomatik izleme başlatılmadı)"
    except Exception:
        _swallowed()
    th = _auto.get("thread")
    if th is not None and th.is_alive():
        return "otomatik izleme zaten açık"
    _auto["stop"] = threading.Event()
    stop = _auto["stop"]

    def _loop():
        rec = video_audio.LoopbackRecorder()
        if not rec.start():
            _state["error"] = rec.error
            log.warning(f"oto-izleme: sistem sesi yakalanamadı: {rec.error}")
            return
        _auto["recorder"] = rec
        log.info("oto-izleme: sistem sesi bekleniyor (eşik 0,004)")
        hot = 0
        while not stop.is_set():
            if stop.wait(0.6):
                break
            try:
                lvl = float(getattr(rec, "level", 0.0) or 0.0)
            except Exception:
                lvl = 0.0
            hot = hot + 1 if lvl >= 0.004 else 0
            if hot >= 3 and not is_listening():
                log.info("oto-izleme: ses algılandı -> birlikte izleme başlıyor")
                try:
                    start_listening(existing_recorder=rec)
                    print("\n[İZLEME] Ses algıladım; sahneyi takip etmeye başladım.")
                except Exception as exc:
                    log.warning(f"oto-izleme başlatılamadı: {exc}")
                hot = 0
        try:
            rec.stop()
        except Exception:
            _swallowed()
        _auto["recorder"] = None
        log.info("oto-izleme durdu")

    _auto["thread"] = threading.Thread(target=_loop, name="AutoWatch", daemon=True)
    _auto["thread"].start()
    return "otomatik izleme açık"


def stop_auto_watch() -> str:
    th = _auto.get("thread")
    if th is None or not th.is_alive():
        return "otomatik izleme kapalıydı"
    _auto["stop"].set()
    return "otomatik izleme durduruldu"


def _media_line() -> str:
    """Medya + sayfa + monitörler TEK otoriteden (perception/screen_state; ADR-043 A4). Eskiden PowerShell medya
    sorgusu + 45 sn önbellekti; "medya oturumu yok" Lucy'ye "video yok" diye okunuyordu (2026-11-19 17:33)."""
    from perception import screen_state

    if screen_state.snapshot().ts:
        return screen_state.media_line()
    # Omni kapalı (kod varsayılanı): Ekran Durumu yazılmıyor → ön plan + monitörler (hata avı C12; _watch_label gibi).
    try:
        from tools.window_state import foreground_title, monitors_line

        fg, mons = " ".join(str(foreground_title() or "").split()), monitors_line() or ""
    except Exception:  # noqa: BLE001 — pencere başlıkları okunamazsa yalnız "bilinmiyor"
        fg, mons = "", ""
    out = "Medya: bilinmiyor (Ekran Durumu kapalı; yalnız pencere başlıkları)"
    page, title = screen_state.page_of(fg)
    label = screen_state.page_label(page)
    if label:
        out += f" | Sayfa: {label}" + (f" «{title[:80]}»" if title else "")
    if fg:
        out += f" | Odaktaki (klavye) pencere: {fg[:80]}"
    if mons:
        out += f" | {mons}"
    return out


def _recent_transcript(seconds=150):
    now = time.monotonic()
    with _lock:
        items = [(now - ts, tx) for ts, tx in _transcript if now - ts <= seconds]
    return [f"[{int(age)} sn önce] {tx}" for age, tx in items]


def get_watch_context() -> str:
    """Araç çıktısı: şu an izlenen şey + son konuşmalar (duyulanlar) + önceki yorumlar."""
    if not is_listening():
        start_listening(origin="self")   # Lucy'nin kendi aracı: Eray istemedi (tur 2 N2)
    lines = [_media_line()]
    if _state["error"]:
        lines.append(f"[SES YOK] {_state['error']} — videonun sesini duyamıyorsun, bunu söyle ve uydurma.")
    else:
        rec = _state["recorder"]
        lvl = getattr(rec, "level", 0.0)
        heard = _recent_transcript()
        if heard:
            lines.append("DUYULAN SES (son ~2,5 dk, videodan ve ortamdan gelen konuşma):")
            lines.extend(heard[-10:])
        elif _state["chunks"] == 0:
            lines.append("[Dinleme yeni başladı; henüz duyulan bir şey yok. Birkaç saniye sonra tekrar bak.]")
        elif lvl < 0.002:
            lines.append("[Şu an ses çıkışı sessiz: video duraklatılmış, sessizde ya da müzikli/sözsüz bir bölüm olabilir.]")
        else:
            lines.append("[Ses var ama anlaşılır konuşma yok: müzik/efekt olabilir. Ekrana bakıp görüntüden yorum yap.]")
    frame = _scene_line()
    if frame:
        lines.append(f"EKRANDAKİ SAHNE (otomatik kare): {frame}")
    elif _vision.get("error"):
        lines.append(f"[GÖRSEL KARE ALINAMADI] {_vision['error']} — göremediğin şeyi uydurma; yalnızca gerçekten gerekiyorsa see_screen çağır.")
    else:
        lines.append("[Henüz görsel kare alınmadı. `watch_context` bağlamıyla yetin; yalnızca yeni ayrıntı gerekiyorsa see_screen çağır.]")
    if _comments:
        lines.append("ÖNCEKİ YORUMLARIN (tekrar etme): " + " | ".join(_comments))
    return "\n".join(lines)


def record_comment(text: str):
    text = (text or "").strip()
    if text:
        _comments.append(text[:220])
