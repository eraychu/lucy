import asyncio
import os
import queue
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Set
from fastapi import FastAPI, File, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool

from core.jarvis_log import get_logger, swallowed as _swallowed
from core.system_log import system_log, recent as recent_system_logs, ring_size as system_ring_size
from core import state_manager

app = FastAPI(title="Jarvis 3D Bridge")
_BODY_TELEMETRY = os.environ.get("JARVIS_BODY_TELEMETRY") == "1"   # beden telemetrisi günlüğe (fizik ayıklaması)

# ---- Erişim kontrolü (varsayılan KORUMALI) ----
# 1) Host başlığı bizim adresimiz olmalı (DNS rebinding).
# 2) Tarayıcıdan gelen /api isteği Lucy'nin kendi sayfasından gelmeli (CSRF: açık herhangi bir
#    web sayfası 127.0.0.1'e komut gönderemesin). CORS middleware bilerek YOK: tüm meşru
#    istemciler aynı kaynaktan (same-origin) gelir.
# 3) Uzak (LAN/Tailscale) istemci her /api ucu için token ister; yalnız PUBLIC_API açık.
from core import api_auth  # noqa: E402

PUBLIC_API = ("/api/status",)


def _guard_reason(path: str, client_host: str, headers, query) -> tuple[int, str]:
    """(0, "") = izin; aksi halde (HTTP kodu, neden)."""
    if not api_auth.host_ok(headers.get("host")):
        return 403, "host"
    if path.startswith("/api/") or path == "/ws":
        if not api_auth.browser_ok(headers):
            return 403, "kaynak"
        if path not in PUBLIC_API and not api_auth.allowed(
                client_host, headers.get(api_auth.HEADER), query.get("token")):
            return 401, "token"
    return 0, ""


@app.middleware("http")
async def _lan_guard(request: Request, call_next):
    path = request.url.path
    host = request.client.host if request.client else ""
    code, why = _guard_reason(path, host, request.headers, request.query_params)
    if code:
        _phone_log.warning(f"[GÜVENLİK] istek reddedildi ({why}): {host} {request.method} {path} "
                           f"origin={request.headers.get('origin', '-')}")
        return JSONResponse({"status": "error", "error": "yetkisiz"}, status_code=code)
    return await call_next(request)


@app.middleware("http")
async def _log_http_requests(request: Request, call_next):
    """Her API isteğini (statik ve log-poll hariç) system.log'a yazar."""
    import time as _t
    t0 = _t.perf_counter()
    response = await call_next(request)
    try:
        path = request.url.path
        # /api/character-state yüksek frekanslı telemetridir (headpat/poke). Her
        # istekte system.log'a senkron yazmak 479 ms'lik bloklamanın parçasıydı.
        if not (path.startswith("/static/") or path == "/model.vrm"
                or path.startswith("/api/client-log") or path == "/api/character-state"):
            ms = int((_t.perf_counter() - t0) * 1000)
            lvl = "warning" if response.status_code >= 400 else "info"
            system_log(lvl, "http", f"{request.method} {path} -> {response.status_code} {ms}ms")
    except Exception:
        _swallowed()
    return response

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
clients: Set[WebSocket] = set()
on_remote_command = None
# Cevap sesini telefonda çalmak isteyen istemciler ("Sesi aç" düğmesine basan telefonlar).
audio_clients: Set[WebSocket] = set()
# Telefondan 'stop' (barge-in) gelince çağrılır; main.py konuşmayı kesen fonksiyonu bağlar.
on_stop = None
# Poke/headpat tepkisini sese çevirmek için main.py bağlar.
on_interaction = None
_last_interaction = {"kind": "", "at": 0.0}
_phone_log = get_logger("phone")


def _apply_touch_async(kind: str, intensity: float, region: str = "") -> None:
    """Doğrulanmış temasın duygu etkisi POST dışında (disk bloklamasın). Tek kapı: duygu otoritesi."""
    k = str(kind or "").lower()
    try:
        from soul import affect
        from core import emotion_sync
        affect.appraise(affect.AffectEvent("touch", sub=k, region=region, intensity=float(intensity)))
        emotion_sync.push(force=(k == "headpat"))
    except Exception:
        _swallowed()


# Tek worker: art arda headpat/poke'da thread çorbası oluşmasın.
_TOUCH_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lucy-touch")

# Telefon/uzak istemciden gelen komutlar burada birikir; main.py ses döngüsü bunu tüketir.
remote_queue: "queue.Queue[dict]" = queue.Queue()
# Yeni bağlanan istemciye (telefon) son durumu göstermek için.
last_state = {"state": "idle", "emotion": "neutral"}
# Son komut nereden geldi? "phone" (yazı/ses/dosya) ya da "desktop" (PC mikrofonu).
# Cevap sesi buna göre yönlendirilir: telefondan geldiyse yalnızca telefonda çalar.
last_source = {"v": "desktop"}


def set_source(value: str):
    last_source["v"] = value


def audio_goes_to_phone() -> bool:
    """Cevap sesi telefona mı gitmeli? (Komut telefondan geldi VE telefon sesi açık.)"""
    return last_source["v"] == "phone" and phone_audio_count() > 0
chat_log: list = []  # son mesajlar (kullanıcı/asistan) - telefon sayfası açılınca geçmişi görsün
_CHAT_MAX = 40

if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---- Frontend log köprüsü (bkz. core/system_log.py) ----
@app.post("/api/client-log")
async def api_client_log(request: Request):
    """Tarayıcıdan gelen log(lar)ı birleşik system.log'a yazar. Tek nesne veya liste kabul eder."""
    try:
        data = await request.json()
    except Exception:
        return {"status": "ignored"}
    entries = data if isinstance(data, list) else [data]
    count = 0
    for e in entries[:60]:
        if not isinstance(e, dict):
            continue
        # Beden telemetrisi (yarım saniyede bir bacak açıları, yön/bakış ayrıntısı) system.log'un yarısından fazlasını
        # dolduruyor ve dönen günlüğü ~2 saate indiriyordu. Fizik ayıklaması için JARVIS_BODY_TELEMETRY=1 ile açılır;
        # durum geçişleri (varış, yürüme başlangıcı) her zaman yazılır.
        _mod = str(e.get("module") or "")
        _lvl = str(e.get("level") or "info").lower()
        if not _BODY_TELEMETRY and (_mod == "legs" or (_mod in ("locomotion", "gaze", "render") and _lvl == "debug")):
            continue
        try:
            system_log(
                str(e.get("level") or "info"),
                "web." + str(e.get("module") or "?"),
                str(e.get("message") or "")[:4000],
            )
            count += 1
        except Exception:
            _swallowed()
    return {"status": "ok", "count": count}


@app.get("/api/client-log/recent")
async def api_client_log_recent(n: int = 50):
    """debugPanel'in canlı akışı için son n sistem log satırı."""
    try:
        return {"lines": recent_system_logs(max(1, min(500, int(n)))), "count": system_ring_size()}
    except Exception:
        return {"lines": [], "count": 0}


@app.get("/api/debug/health")
async def api_debug_health():
    """Faz 0: yutulan hata sayacı + Python tarafı son poz izi (debugPanel)."""
    from core.jarvis_log import swallowed_stats
    from core import bus, modules, pose_trace, posture
    from core.mind import actions, voice_gate

    return {"swallowed": swallowed_stats(5), "pose_trace": pose_trace.recent(15),
            "posture": {**posture.snapshot(), "decisions": posture.get_machine().recent(10)},
            "bus": {**bus.stats(), "errors": bus.errors(5)},
            "modules": modules.all_modules(),
            "voice": voice_gate.recent_log(8), "actions": actions.snapshot(),
            "initiative": _initiative_describe(), "omni": _omni_status(),
            "activity": _activity_describe(),
            "lifecycle": _lifecycle_status(), "latency": _latency_summary()}


def _activity_describe() -> dict:
    """Lucy'nin kanıtlı etkinlik kaydı (core/activity) — debugPanel "Etkinlik" satırı."""
    try:
        from core import activity
        return activity.describe()
    except (ImportError, RuntimeError, OSError, ValueError, TypeError):
        return {}


def _latency_summary() -> dict:
    try:
        from core import latency
        return latency.summary()
    except Exception:
        return {}


def _lifecycle_status() -> dict:
    try:
        from core import lifecycle
        return lifecycle.status()
    except Exception:
        return {}


def _omni_status() -> dict:
    try:
        from perception import attention, omni_watch
        return {**omni_watch.status(), "attention": attention.status()}
    except Exception:
        return {}


def _initiative_describe() -> dict:
    try:
        from core.mind import initiative
        return initiative.describe()
    except Exception:
        return {}


# ---- Karakter durumu (pose / ekran / temas) köprüsü ----
@app.post("/api/character-state")
async def api_character_state(request: Request):
    """Frontend'ten gelen pose/ekran/temas bilgisini RAM'de tek batch'te işler."""
    try:
        data = await request.json()
    except Exception:
        return {"status": "ignored"}
    if not isinstance(data, dict):
        return {"status": "ignored"}
    try:
        from core import self_state
        ph0 = data.get("physical")
        if isinstance(ph0, dict) and str(ph0.get("kind") or "").lower() in ("headpat", "poke", "shake", "harsh_shake"):
            # Kanıt kapısı (ADR-033): kabuk tutmuyorken "sallama" vb. ne duyguya ne son-temas kaydına girer.
            from perception import touch_gate
            _ok, _why = touch_gate.check(str(ph0.get("kind")), str(ph0.get("region") or "?"))
            if not _ok:
                data = {k: v for k, v in data.items() if k != "physical"}
                self_state.record_batch(data, flush_after=False)
                return {"status": "rejected", "why": _why}
        # RAM'de anında mutasyon; disk yazımı debounced arka plan flusher'ında.
        self_state.record_batch(data, flush_after=False)

        ph = data.get("physical")
        if isinstance(ph, dict):
            _kind = str(ph.get("kind") or "touch").lower()
            _region = str(ph.get("region") or "?")
            _inten = float(ph.get("intensity") or 0.5)
            if _kind in ("headpat", "poke", "shake", "harsh_shake"):
                # Görsel/duygu tepkisi anında; sesli LLM main tarafında arka planda.
                # (Qt'den gelen dürtme yalnız POST eder; WS+POST çifti 0,8 sn debounce ile elenir.)
                await _emit_interaction(_kind, _region, _inten, "physical")
            # Disk yazımı (mood.json) POST'u bloklamasın: arka plan thread'i.
            if _kind in ("headpat", "poke", "shake", "harsh_shake"):
                _TOUCH_POOL.submit(_apply_touch_async, _kind, _inten, _region)
    except Exception:
        _swallowed()
    return {"status": "ok"}


@app.get("/api/character-state")
async def api_character_state_get():
    """debugPanel'in canlı durum kutusu için character_state.json içeriği."""
    try:
        from core import self_state
        return self_state.get_for_client()
    except Exception:
        return {}


@app.get("/desktop")
async def desktop_panel():
    """Geniş masaüstü sohbet/kontrol paneli (pet modundan tek tıkla geçiş)."""
    f = FRONTEND_DIR / "desktop.html"
    if f.is_file():
        return FileResponse(str(f))
    return HTMLResponse("<h1>desktop.html bulunamadı</h1>", status_code=404)


class CommandPayload(BaseModel):
    text: str
    test: StrictBool = False   # Claude test mode (core/claudetest): honoured only with JARVIS_DEV_API=1 and from localhost


def remember_chat(role: str, text: str):
    """Sohbet günlüğüne ekler (WebSocket yayını jarvis_bridge tarafından ayrıca yapılır)."""
    if not text:
        return
    chat_log.append({"role": role, "text": text})
    del chat_log[:-_CHAT_MAX]


# ---- Dosya yükleme (telefon/masaüstü -> Lucy) ----
# Varsayılan hedef: masaüstünde "Lucy_Gelenler" klasörü. JARVIS_UPLOAD_DIR ile değiştirilebilir.
_default_upload = Path.home() / "OneDrive" / "Desktop" / "Lucy_Gelenler"
if not (Path.home() / "OneDrive").is_dir():
    _default_upload = Path.home() / "Desktop" / "Lucy_Gelenler"
from core import config as _config  # noqa: E402
UPLOAD_DIR = Path(_config.get("upload.dir") or str(_default_upload))
MAX_UPLOAD_MB = _config.get("upload.max_mb")
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".heic"}
_SAFE_RE = re.compile(r"[^\w\s.\-()\[\]]+", re.UNICODE)


def _safe_name(name: str) -> str:
    """Windows'ta sorun çıkarabilecek karakterleri temizler, uzunluğu sınırlar."""
    name = Path(name or "dosya").name.strip().replace("\\", "_")
    stem, ext = Path(name).stem, Path(name).suffix
    stem = _SAFE_RE.sub("_", stem).strip(" .") or "dosya"
    stem = stem[:80]
    ext = _SAFE_RE.sub("", ext)[:12]
    return f"{stem}{ext}"


def _unique_path(folder: Path, name: str) -> Path:
    target = folder / name
    if not target.exists():
        return target
    stem, ext = target.stem, target.suffix
    stamp = datetime.now().strftime("%H%M%S")
    i = 1
    while True:
        candidate = folder / f"{stem}_{stamp}{'' if i == 1 else f'_{i}'}{ext}"
        if not candidate.exists():
            return candidate
        i += 1


def _human_size(num: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} GB"


def lan_addresses():
    """Telefondan açılacak adresleri (LAN + Tailscale) döndürür."""
    found = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")) and ip not in found:
                found.append(ip)
    except Exception:
        _swallowed()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip not in found:
            found.insert(0, ip)
    except Exception:
        _swallowed()
    return found


def phone_audio_count() -> int:
    """Sesi telefonda çalmaya hazır (Sesi aç'a basmış) bağlı istemci sayısı."""
    return len([w for w in audio_clients if w in clients])


async def _send_to(targets, message: dict) -> int:
    sent = 0
    for ws in list(targets):
        try:
            await ws.send_json(message)
            sent += 1
        except Exception:
            clients.discard(ws)
            audio_clients.discard(ws)
    return sent


async def broadcast(message: dict):
    sent = await _send_to(clients, message)
    # Telefona cevap ulaşıyor mu? Teşhis için asistan balonları loglanır.
    if message.get("type") == "chat" and message.get("role") == "assistant":
        _phone_log.info(f"[TELEFON] cevap {sent}/{len(clients)} istemciye gönderildi")


_server_loop: asyncio.AbstractEventLoop | None = None


@app.on_event("startup")
async def _capture_loop():
    global _server_loop
    _server_loop = asyncio.get_running_loop()


def _posture_broadcast(message: dict) -> None:
    """Duruş otoritesi kabuk yokken kabul edilen duruşu tüm istemcilere yayar (her thread'den)."""
    try:
        asyncio.get_running_loop().create_task(broadcast(message))
    except RuntimeError:
        if _server_loop is not None and _server_loop.is_running():
            asyncio.run_coroutine_threadsafe(broadcast(message), _server_loop)


try:
    from core import posture as _posture
    _posture.register_broadcaster(_posture_broadcast)
except Exception:
    _swallowed()


async def broadcast_audio(message: dict) -> int:
    """Ses parçasını yalnızca sesi açmış telefonlara yollar (diğer istemcileri şişirmez)."""
    return await _send_to(audio_clients, message)


async def _emit_interaction(kind: str, region: str = "?", intensity: float = 0.5, source: str = "web"):
    # Aynı tür 0.8 sn içinde tekrar gelirse (WS + POST) iki kez konuşma.
    global _last_interaction
    try:
        if not state_manager.can("pet"):
            return
    except Exception:
        _swallowed()
    now = time.time()
    if _last_interaction.get("kind") == kind and (now - float(_last_interaction.get("at") or 0.0)) < 0.8:
        return
    _last_interaction = {"kind": kind, "at": now}
    try:
        from core import interaction_react
        payload = interaction_react.react(kind, region, intensity)
    except Exception:
        return
    payload["source"] = source
    payload["trigger"] = str(kind or "").strip().lower()
    # Metin boş olsa bile duygu/ifade yayınlanır (madde 1: sesli LLM ayrı kapı).
    _emotion = str(payload.get("emotion") or "")
    if _emotion:
        try:
            from core import self_state as _ss
            _ss.record_emotion(_emotion)
        except Exception:
            _swallowed()
        try:
            asyncio.get_running_loop().create_task(
                broadcast({"type": "emotion", "value": _emotion, "hold": 1200})
            )
        except Exception:
            _swallowed()
    try:
        # POST yanıtı yavaş WS istemcisini beklemesin.
        asyncio.get_running_loop().create_task(broadcast({"type": "lucy_event", **payload}))
    except Exception:
        _swallowed()
    if callable(on_interaction):
        try:
            on_interaction(payload)
        except Exception:
            _swallowed()


def emit_interaction_threadsafe(kind: str, region: str = "?", intensity: float = 0.5,
                                source: str = "pet"):
    """Qt/pet thread'inden fiziksel olayı server event loop'una güvenle gönder."""
    try:
        import jarvis_bridge
        return jarvis_bridge.submit_coroutine(
            _emit_interaction(kind, region, intensity, source)
        )
    except Exception:
        return None


def _accept_command(text: str, source: str = "remote", test: bool = False):
    text = (text or "").strip()
    if not text:
        return False
    remote_queue.put({"text": text, "source": source, "test": bool(test)})
    remember_chat("user", text)
    _phone_log.info(f"[TELEFON] komut ({source}): {text[:100]}")
    if callable(on_remote_command):
        try:
            on_remote_command(text)
        except Exception as exc:
            print(f"[server] remote command hatası: {exc}")
    return True


@app.get("/")
async def get_index():
    return HTMLResponse((FRONTEND_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/mobile")
async def get_mobile():
    return HTMLResponse((FRONTEND_DIR / "mobile.html").read_text(encoding="utf-8"))


@app.get("/api/status")
async def api_status():
    return JSONResponse({"state": last_state, "clients": len(clients), "addresses": lan_addresses()})


@app.get("/api/lucy/state")
async def api_lucy_state():
    return JSONResponse(state_manager.get())


@app.get("/api/lucy/emotion")
async def api_lucy_emotion():
    """Çok eksenli duygu anlık görüntüsü (frontend hidrasyonu; yayın yapmaz)."""
    try:
        from core import emotion_sync
        return JSONResponse(emotion_sync.snapshot())
    except Exception:
        return JSONResponse({"label": "neutral", "bond": "close", "sulking": False})


def _apply_lucy_mode(data: dict) -> dict:
    """Panel modu: disk yazan state_manager + poz isteği (senkron; olay döngüsünde ÇALIŞTIRILMAZ)."""
    modes = data.get("modes")
    if isinstance(modes, dict):
        state_manager.set_modes(**{k: bool(v) for k, v in modes.items() if v is not None})
    if data.get("pose"):
        state_manager.set_pose(str(data.get("pose")), locked=data.get("pose_locked"))
    qh = data.get("quiet_hours")
    if isinstance(qh, dict):
        state_manager.set_quiet_hours(qh.get("enabled"), qh.get("start"), qh.get("end"))
    st = state_manager.get()
    try:
        from core import posture
        posture.set_locked(bool(st.get("pose_locked")))
        if data.get("pose"):
            posture.request(str(data.get("pose")), "user", "panel modu")
    except Exception:
        _swallowed()
    try:
        import jarvis_bridge
        jarvis_bridge.send_lucy_state(st)
    except Exception:
        _swallowed()
    return st


@app.post("/api/lucy/mode")
async def api_lucy_mode(request: Request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    # state_manager kilit altında senkron disk yazar + abonelere haber verir: olay döngüsünü bloklamasın.
    st = await asyncio.to_thread(_apply_lucy_mode, data)
    try:
        await broadcast({"type": "lucy_state", **st})
    except Exception:
        _swallowed()
    return JSONResponse(st)


@app.get("/api/chat")
async def api_chat():
    return JSONResponse({"messages": chat_log})


@app.get("/model.vrm")
async def get_vrm():
    # Avatar modeli 16,8 MB: telefonda her açılışta yeniden indirmesin.
    cache = {"Cache-Control": "public, max-age=86400"}
    candidates = []
    try:
        from soul import persona

        vrm = str((persona.avatar() or {}).get("vrm") or "").strip()
        if vrm:
            candidates.append(BASE_DIR / vrm)
    except Exception:
        _swallowed()
    candidates += [BASE_DIR / "model" / "lucy.vrm", BASE_DIR / "model" / "Teala Pounce- VRM-1.vrm"]
    for preferred in candidates:
        if preferred.exists():
            return FileResponse(preferred, media_type="application/octet-stream", headers=cache)
    vrm_files = list((BASE_DIR / "model").rglob("*.vrm")) or list(BASE_DIR.rglob("*.vrm"))
    if not vrm_files:
        return {"error": "Klasörde .vrm dosyası bulunamadı"}
    return FileResponse(vrm_files[0], media_type="application/octet-stream")


@app.post("/api/command")
async def remote_command(payload: CommandPayload, request: Request):
    host = request.client.host if request.client else ""
    # Claude test mode is a channel flag (never text): dev switch on + localhost, otherwise silently ignored.
    test = bool(payload.test) and DEV_API and host in api_auth.LOCAL_HOSTS
    ok = _accept_command(payload.text, "http", test=test)
    return {"status": "ok" if ok else "empty", "received": payload.text}


# ---- Geliştirici konsolu (yalnız beden; JARVIS_DEV_API=1 ile açılış; aksi halde 404) ----
DEV_API = os.environ.get("JARVIS_DEV_API") == "1"
debug_speaker = None  # mind/dialog_loop konuşmacıyı buraya bağlar (dev `say` beyni atlayıp bununla konuşur)
_dev_log = get_logger("devapi")


# Monitor geometry snapshot, written only on the Qt thread (install_monitor_cache) and read by the
# FastAPI thread. Qt logical coordinates, the same space walking uses (Win32 EnumDisplayMonitors gives
# physical px, wrong on DPI-scaled monitors). None = never installed (no Qt app in this process).
_MONITORS: tuple[dict, ...] | None = None


def _monitor_snapshot(screens, exclude=None) -> tuple[dict, ...]:
    out = []
    for i, scr in enumerate(screens):
        if exclude is not None and scr is exclude:
            continue
        g = scr.availableGeometry()
        try:
            dpr = float(scr.devicePixelRatio() or 1.0)
        except (RuntimeError, AttributeError, TypeError, ValueError):
            dpr = 1.0
        out.append({"index": i, "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height(), "dpr": dpr})
    return tuple(sorted(out, key=lambda m: m["x"]))


def install_monitor_cache(app=None) -> None:
    """Qt thread only: snapshot screens() now and refresh on screenAdded / screenRemoved /
    availableGeometryChanged, so `_dev_monitors` never touches Qt from the server thread."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication

    app = app or QGuiApplication.instance()
    if app is None:
        return

    def refresh(*_a, exclude=None) -> None:
        global _MONITORS
        try:
            _MONITORS = _monitor_snapshot(QGuiApplication.screens(), exclude=exclude)
        except (RuntimeError, AttributeError, TypeError) as exc:   # screen object deleted mid-change
            system_log("warning", "dev", f"monitor cache refresh failed: {exc!r}")

    def watch(scr) -> None:
        scr.availableGeometryChanged.connect(refresh)

    def on_added(scr) -> None:
        watch(scr)
        refresh()

    def on_removed(scr) -> None:
        refresh(exclude=scr)                 # the removed screen may still be listed during the signal
        QTimer.singleShot(0, refresh)        # settle once Qt has dropped it

    for scr in QGuiApplication.screens():
        watch(scr)
    app.screenAdded.connect(on_added)
    app.screenRemoved.connect(on_removed)
    refresh()


def _dev_monitors() -> list[dict]:
    """Monitörler soldan sağa (Qt mantıksal koordinat; yürüme x'i ile aynı uzay). Qt iş parçacığında
    tutulan önbellekten okunur; Qt yoksa boş liste."""
    snap = _MONITORS
    return [dict(m) for m in snap] if snap else []


def _dev_pick_monitor(sel) -> tuple[dict | None, str]:
    """monitor=left|right|index -> (monitor dict, "") or (None, reason)."""
    mons = _dev_monitors()
    if not mons:
        return None, "monitor listesi yok (Qt ekran önbelleği kurulmadı)"
    if sel in ("left", "right"):
        return (mons[0] if sel == "left" else mons[-1]), ""
    if isinstance(sel, int) or (isinstance(sel, str) and sel.isdigit()):
        by_idx = [m for m in mons if m["index"] == int(sel)]
        if not by_idx:
            return None, f"monitor index yok: {sel}; monitors={mons}"
        return by_idx[0], ""
    return None, "monitor=left|right|index expected"


def _dev_logical_to_phys(rect) -> list[int] | None:
    """Dev API rect (Qt logical l, t, r, b: the `state().monitors` / walk_to space) -> Win32 physical px, with the
    scale of the monitor under its centre (the uniform-DPI assumption `_ledge_logical` makes the other way)."""
    try:
        l, t, r, b = (float(v) for v in rect)
    except (TypeError, ValueError):
        return None
    cx, cy = (l + r) / 2.0, (t + b) / 2.0
    dpr = 1.0
    for m in _dev_monitors():
        if m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"]:
            dpr = float(m.get("dpr") or 1.0)
            break
    return [int(round(v * dpr)) for v in (l, t, r, b)]


def _dev_gestures() -> list[str]:
    from core.mind import gesture
    return sorted(gesture.LIGHT | gesture.DRAMATIC | {"sit_on_window"})


def _dev_state() -> dict:
    out: dict = {}
    try:
        from core import self_state, posture
        d = self_state.get()
        out.update(position=d.get("position"), screen=d.get("screen"), window=d.get("window"),
                   pose=d.get("pose"), posture=posture.current())
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        out["state_error"] = repr(exc)
    try:
        from core import activity
        out["activity"] = activity.snapshot()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        out["activity_error"] = repr(exc)
    try:
        out["monitors"] = _dev_monitors()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        out["monitors_error"] = repr(exc)
    return out


def _dev_act(body: dict) -> dict:
    """Beden eylemini doğrudan çağırır (beyin/irade/veto/arbiter atlanır). Dönüş {"ok", "detail"}."""
    import jarvis_bridge
    action = str(body.get("action") or "")
    if action == "state":
        return {"ok": True, "detail": _dev_state()}
    if action == "walk_to":
        if "x" in body:
            x = int(body["x"])
        else:
            m, err = _dev_pick_monitor(body.get("monitor"))
            if m is None:
                return {"ok": False, "detail": err or "walk_to needs x or monitor=left|right|index"}
            x = m["x"] + m["w"] // 2
        res = jarvis_bridge.window_command({"op": "walk_to", "x": x, "source": "user"})
        return {"ok": bool(res), "detail": {"x": x, "queued": bool(res)}}
    if action == "stop":
        # Mid-walk: she brakes to a reachable stop point (body/bridge op stop -> locomotion.brake_walk).
        res = jarvis_bridge.window_command({"op": "stop"})
        return {"ok": bool(res), "detail": {"queued": bool(res)}}
    if action == "look_at":
        # Gaze target (body/gaze.py, why="dev"): x,y logical px | rect=[l,t,r,b] physical px |
        # monitor=left|right|index + fx,fy (0..1 of that monitor); clear=true or nothing = clear. ttl <= 120 s.
        ttl = max(1.0, min(120.0, float(body.get("ttl") or 60.0)))
        if body.get("clear"):
            jarvis_bridge.set_gaze_target("dev")
            return {"ok": True, "detail": {"cleared": True}}
        if body.get("rect") is not None:
            ok = jarvis_bridge.set_gaze_target("dev", rect_phys=body.get("rect"), ttl=ttl)
            return {"ok": ok, "detail": {"rect_phys": body.get("rect"), "ttl": ttl}}
        if "x" in body and "y" in body:
            pt = (float(body["x"]), float(body["y"]))
        elif body.get("monitor") is not None:
            m, err = _dev_pick_monitor(body.get("monitor"))
            if m is None:
                return {"ok": False, "detail": err}
            pt = (m["x"] + m["w"] * float(body.get("fx", 0.5)), m["y"] + m["h"] * float(body.get("fy", 0.5)))
        else:
            return {"ok": False, "detail": "look_at needs x,y | rect | monitor(+fx,fy) | clear"}
        ok = jarvis_bridge.set_gaze_target("dev", point_logical=pt, ttl=ttl)
        return {"ok": ok, "detail": {"point_logical": [round(pt[0]), round(pt[1])], "ttl": ttl}}
    if action == "gesture":
        name = str(body.get("name") or "")
        known = _dev_gestures()
        if name not in known:
            return {"ok": False, "detail": f"unknown gesture {name!r}; known={known}"}
        jarvis_bridge.send_action(name, {}, source="user")
        return {"ok": True, "detail": {"gesture": name}}
    if action == "say":
        text = str(body.get("text") or "").strip()
        if not text:
            return {"ok": False, "detail": "empty text"}
        spk = debug_speaker
        if spk is None:
            return {"ok": False, "detail": "speaker not bound yet"}
        started = spk.speak(text, block=False, interrupt=True)
        return {"ok": started is not False, "detail": {"text": text}}
    if action == "body_state":
        from core import dev_overrides
        return dev_overrides.set_body_state({k: body.get(k) for k in dev_overrides.KEYS}, body.get("ttl"))
    if action in ("watch_start", "watch_stop"):
        # C5 V1 without C4 (Eray away): a watch target (rect = [l,t,r,b] in the dev API's Qt logical space, the
        # `state().monitors` space; space="physical" for a raw Win32 window rect; fullscreen = true|false|omitted
        # -> judged from geometry, ttl <= 120 s) and one verb now (fiil = yanina_git (default) | otur | kalk |
        # uzaklas); the arbiter may weigh the verbs on its own while the target lives. watch_stop (or stop=true)
        # clears it.
        from core.mind import body_fiils
        if action == "watch_stop" or body.get("stop"):
            body_fiils.dev_hedef(None)
            return {"ok": True, "detail": {"cleared": True}}
        if body.get("rect") is None:
            return {"ok": False, "detail": "watch_start needs rect=[l,t,r,b] (logical px) | watch_stop"}
        space = str(body.get("space") or "logical")
        if space not in ("logical", "physical"):
            return {"ok": False, "detail": f"space={space!r}; logical|physical"}
        rect = body.get("rect") if space == "physical" else _dev_logical_to_phys(body.get("rect"))
        fs = body.get("fullscreen")
        h = body_fiils.dev_hedef(rect, fullscreen=None if fs is None else bool(fs),
                                 ttl=float(body.get("ttl") or body_fiils.DEV_TTL_MAX))
        if h is None:
            return {"ok": False, "detail": f"bad rect {body.get('rect')!r}"}
        fiil = str(body.get("fiil") or body_fiils.YANINA)
        if fiil not in body_fiils.FIILLER:
            return {"ok": False, "detail": f"unknown fiil {fiil!r}; known={list(body_fiils.FIILLER)}"}
        ok, why = body_fiils.yap(fiil)
        return {"ok": ok, "detail": {"fiil": fiil, "neden": why, "rect_phys": list(h["rect"]),
                                     "fullscreen": h.get("fullscreen"), "ttl_until": h.get("exp")}}
    return {"ok": False, "detail": f"unknown action {action!r}; "
                                   "actions=walk_to,stop,look_at,gesture,say,body_state,watch_start,watch_stop,state"}


@app.post("/api/debug/act")
async def debug_act(request: Request):
    host = request.client.host if request.client else ""
    if not DEV_API or host not in api_auth.LOCAL_HOSTS:
        return JSONResponse({"status": "error", "error": "yok"}, status_code=404)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "detail": "invalid json"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "detail": "body must be an object"}, status_code=400)
    try:
        res = await asyncio.to_thread(_dev_act, body)
    except Exception as exc:  # noqa: BLE001 — dev paneli: eylem yürütücüsü yabancı kod, hata JSON olarak döner
        res = {"ok": False, "detail": f"error: {exc!r}"}
    _dev_log.info(f"[devapi] {body.get('action')} {str({k: v for k, v in body.items() if k != 'action'})[:120]}"
                  f" -> ok={res.get('ok')}")
    return res


@app.post("/api/voice")
async def remote_voice(request: Request):
    """Telefonda kaydedilen konuşma (ham ses gövdesi) -> Groq Whisper -> komut kuyruğu."""
    body = await request.body()
    if len(body) > 15 * 1024 * 1024:
        return JSONResponse({"status": "error", "error": "Kayıt çok uzun"}, status_code=413)
    ctype = request.headers.get("content-type", "audio/webm")
    from voice import phone_stt
    text = await asyncio.to_thread(phone_stt.transcribe, body, ctype)
    if text:
        try:
            from voice.listener import _is_hallucination
            if _is_hallucination(text):
                _phone_log.info(f"[TELEFON] STT halüsinasyon sayıldı: {text!r}")
                text = ""
        except Exception:
            _swallowed()
    if not text:
        return {"status": "empty", "text": ""}
    _accept_command(text, "voice")
    return {"status": "ok", "text": text}


@app.get("/api/upload/info")
async def upload_info():
    return JSONResponse({"dir": str(UPLOAD_DIR), "max_mb": MAX_UPLOAD_MB})


@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), note: str = ""):
    """Telefondan/masaüstünden gelen dosyayı kaydeder ve Lucy'ye haber verir."""
    if not file or not file.filename:
        return JSONResponse({"status": "error", "error": "Dosya adı okunamadı"}, status_code=400)

    original = file.filename
    suffix = Path(original).suffix.lower()
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        target = _unique_path(UPLOAD_DIR, _safe_name(original))
        total = 0
        with open(target, "wb") as fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    fh.close()
                    try:
                        target.unlink(missing_ok=True)
                    except Exception:
                        _swallowed()
                    return JSONResponse(
                        {"status": "error", "error": f"Dosya çok büyük (üst sınır {MAX_UPLOAD_MB} MB)"},
                        status_code=413,
                    )
                await asyncio.to_thread(fh.write, chunk)  # disk yazımı event loop'u bloklamasın
    except Exception as exc:
        print(f"[server] upload hatası: {exc}")
        return JSONResponse({"status": "error", "error": f"Kaydedilemedi: {exc}"}, status_code=500)

    size_txt = _human_size(total)
    kind = "görsel" if suffix in _IMAGE_EXT else "dosya"
    bubble_text = f"📎 {target.name} ({size_txt})"
    remember_chat("user", bubble_text)
    try:
        await broadcast({"type": "chat", "role": "user", "text": bubble_text})
    except Exception:
        _swallowed()

    prompt = (
        f"Eray telefondan bir {kind} gönderdi: {target.name} ({size_txt}). "
        f"Kaydedilen tam yol: {target}. "
    )
    if (note or "").strip():
        prompt += f"Gönderirken eklediği not: \"{note.strip()[:500]}\". "
    prompt += (
        "Henüz ne yapmamı istediğini söylemedi. Kısaca dosyayı aldığını söyle "
        "ve ne yapmamı istediğini sor. Dosyayı okuman gerekirse read_file veya PowerShell kullanabilirsin."
    )
    remote_queue.put({"text": prompt, "source": "upload", "files": [str(target)]})
    if callable(on_remote_command):
        try:
            on_remote_command(prompt)
        except Exception:
            _swallowed()

    return JSONResponse(
        {
            "status": "ok",
            "name": target.name,
            "path": str(target),
            "size": total,
            "size_human": size_txt,
            "dir": str(UPLOAD_DIR),
        }
    )


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    # WebSocket'e CORS uygulanmaz: başka sitenin sayfası ws://127.0.0.1'e bağlanabilir. Kaynağı burada kes.
    if not (api_auth.host_ok(ws.headers.get("host")) and api_auth.browser_ok(ws.headers)):
        _phone_log.warning(f"[GÜVENLİK] yabancı kaynaklı WS reddedildi: origin={ws.headers.get('origin', '-')}")
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    # Uzak istemci token'sızsa yalnız izleyebilir; komut/durdurma/ses kabul edilmez.
    trusted = api_auth.allowed(ws.client.host if ws.client else "",
                               ws.headers.get(api_auth.HEADER), ws.query_params.get("token"))
    try:
        await ws.send_json({"type": "state", "value": last_state["state"]})
        await ws.send_json({"type": "emotion", "value": last_state["emotion"]})
        try:
            await ws.send_json({"type": "lucy_state", **state_manager.get()})
        except Exception:
            _swallowed()
    except Exception:
        _swallowed()
    try:
        while True:
            try:
                data = await ws.receive_json()
            except WebSocketDisconnect:
                break
            except ValueError:
                # Bozuk/JSON olmayan mesaj bağlantıyı düşürmesin.
                continue
            except Exception:
                # Bağlantı kopmuş (ör. RuntimeError): döngüde takılma.
                break
            if not isinstance(data, dict):
                continue
            if data.get("type") in ("command", "audio", "stop") and not trusted:
                _phone_log.warning(f"[GÜVENLİK] token'sız WS {data.get('type')} reddedildi")
                continue
            if data.get("type") == "command":
                _accept_command(data.get("text", ""), "ws")
            elif data.get("type") == "audio":
                # Telefon cevap sesini kendi hoparlöründe çalmak istiyor / istemiyor.
                if data.get("on"):
                    audio_clients.add(ws)
                else:
                    audio_clients.discard(ws)
                _phone_log.info(f"[TELEFON] ses {'açık' if data.get('on') else 'kapalı'} ({phone_audio_count()} telefon)")
            elif data.get("type") == "stop":
                _phone_log.info("[TELEFON] stop (barge-in)")
                if callable(on_stop):
                    try:
                        on_stop()
                    except Exception as exc:
                        _phone_log.warning(f"[TELEFON] stop hatası: {exc}")
            elif data.get("type") == "ping":
                try:
                    await ws.send_json({"type": "pong"})
                except Exception:
                    break
            elif data.get("type") == "poke":
                _phone_log.info(f"[AVATAR] poke: {data.get('region')}")
                from perception import touch_gate
                if not touch_gate.check("poke", str(data.get("region") or "?"))[0]:
                    continue
                await _emit_interaction("poke", str(data.get("region") or "?"), 0.6, "ws")
            elif data.get("type") == "action_done":
                last_state["state"] = "idle"
                try:
                    from core.mind import actions
                    confirmed = actions.confirm(str(data.get("id") or ""))
                except Exception:
                    confirmed = False
                    _swallowed()
                _phone_log.info(f"[AVATAR] aksiyon bitti: {data.get('id')} (doğrulandı={confirmed})")
    finally:
        clients.discard(ws)
        audio_clients.discard(ws)
