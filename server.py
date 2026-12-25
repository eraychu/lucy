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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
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
from core import api_auth, local_session  # noqa: E402

PUBLIC_API = ("/api/status",)
# 6m (F2): "this request comes from this PC" proves nothing — Lucy's own tools run here and can read the token file. The
# admin and PC-page routes that CHANGE something (persona, secrets, brain, restart, body-off, autostart …) therefore need
# the verified API token like a command does. Read-only GETs stay open for the pages that render from them (the Qt
# window's panel included). `core/secret_guard._DOOR_PREFIXES` keeps her tool surface away from the same prefixes.
# S4: her move library (`core/api_own_moves`): reads are open, saving / deleting / restoring / playing need the token.
TOKEN_REQUIRED_PREFIXES = ("/api/admin/", "/api/pc/", "/api/own-moves", "/api/holds")
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def uvicorn_peer_settings() -> dict:
    """6m (F4): the peer address the server sees is the socket's own. uvicorn's default (`proxy_headers=True`, trusted from
    127.0.0.1) would let a local process send `X-Forwarded-For: <another address>` and be taken for Eray's phone
    (`api_auth.phone_session`: token + an address that is not this PC's own). There is no reverse proxy in front of Lucy."""
    return {"proxy_headers": False, "forwarded_allow_ips": ""}


def _guard_reason(path: str, client_host: str, headers, query, method: str = "GET") -> tuple[int, str]:
    """(0, "") = izin; aksi halde (HTTP kodu, neden)."""
    if not api_auth.host_ok(headers.get("host")):
        return 403, "host"
    if path.startswith("/api/") or path == "/ws":
        if not api_auth.browser_ok(headers):
            return 403, "kaynak"
        if path not in PUBLIC_API and not api_auth.allowed(
                client_host, headers.get(api_auth.HEADER), query.get("token")):
            return 401, "token"
        if (str(method or "GET").upper() not in _READ_METHODS and path.startswith(TOKEN_REQUIRED_PREFIXES)
                and not api_auth.verified(headers.get(api_auth.HEADER), query.get("token"))):
            return 401, "token"
    return 0, ""


@app.middleware("http")
async def _lan_guard(request: Request, call_next):
    path = request.url.path
    host = request.client.host if request.client else ""
    code, why = _guard_reason(path, host, request.headers, request.query_params, request.method)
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
        if path.startswith("/static/js/") or path in ("/mobile", "/"):
            # Phones cached stale JS (2026-11-26: page stuck at "Bağlanıyor…"); revalidate (cheap 304 via ETag).
            response.headers["Cache-Control"] = "no-cache"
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
# Eray'ın telefonu (6l): token'ı kanıtlayan VE bu bilgisayarın kendi adreslerinden biri OLMAYAN adresten bağlanan WS
# oturumları. Token'sız LAN istemcisi, bu PC'nin LAN adresindeki kendi tarayıcısı ya da yerel bir araç buraya girmez.
remote_clients: Set[WebSocket] = set()
# Sayfa kendini görünür bildirdi mi (Page Visibility; `view` iletisi). Telefona ulaşılabilirlik yalnız görünür sayfayla.
_ws_visible: dict = {}
# Token'ı kanıtlayan oturumlar (adresi ne olursa olsun): Eray adına söz söyleyebilir.
_ws_verified: Set[WebSocket] = set()


def has_remote_client() -> bool:
    """Eray'ın telefonu şu an ulaşılabilir mi: token'lı, kendi adresimiz olmayan, görünür bir sayfa bağlı mı? (6l)"""
    return any(_ws_visible.get(w) for w in (remote_clients & clients))


def _verified_req(headers, query) -> bool:
    """6l: the request proves the API token itself (header or query), from any address — the only thing that makes a
    request Eray's words. "It comes from this PC" is not enough (Lucy's own tools run here)."""
    return api_auth.verified(headers.get(api_auth.HEADER), query.get("token"))


def _phone_req(host, headers, query) -> bool:
    """6l: Eray's phone — token AND a peer address that is not one of this PC's own (127.x, LAN IPs, Tailscale IP)."""
    return api_auth.phone_session(host, headers.get(api_auth.HEADER), query.get("token"))


def _token_refused(what: str, host: str) -> JSONResponse:
    _phone_log.warning(f"[GÜVENLİK] {what} token'sız reddedildi ({host or '-'})")
    return JSONResponse({"status": "refused", "reason": "token"}, status_code=401)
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
remote_command_effect_lock = threading.RLock()
# Aynı istemci komutunun (özellikle yeniden bağlanma/yeniden gönderimde) iki kez etki etmesini engelle:
# komut kimliği -> (son kullanma, sonuç). Sınırlı boy ve TTL bellek şişmesini önler.
_COMMAND_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_COMMAND_DEDUP_TTL = 300.0
_COMMAND_DEDUP_MAX = 512
_command_dedup: "dict[str, tuple[float, dict]]" = {}
_command_dedup_lock = threading.RLock()


def _valid_command_id(value) -> bool:
    return isinstance(value, str) and bool(_COMMAND_ID_RE.fullmatch(value))


def _command_dedup_lookup_locked(cmd_id: str, now: float):
    expired = [key for key, (expires, _outcome) in _command_dedup.items() if expires <= now]
    for key in expired:
        _command_dedup.pop(key, None)
    item = _command_dedup.pop(cmd_id, None)
    if item is None:
        return None
    expires, outcome = item
    if expires <= now:
        return None
    # Son kullanılan sona gelsin: sınır aşımında en eski kayıt düşer.
    _command_dedup[cmd_id] = (expires, outcome)
    return outcome


def _command_dedup_store_locked(cmd_id: str, now: float, outcome: dict) -> None:
    expired = [key for key, (expires, _outcome) in _command_dedup.items() if expires <= now]
    for key in expired:
        _command_dedup.pop(key, None)
    if _COMMAND_DEDUP_MAX <= 0:
        _command_dedup.clear()
        return
    while len(_command_dedup) >= _COMMAND_DEDUP_MAX:
        oldest = next(iter(_command_dedup))
        del _command_dedup[oldest]
    _command_dedup[cmd_id] = (now + _COMMAND_DEDUP_TTL, outcome)


def _run_command_once(cmd_id, fn):
    """Komut kimliği varsa kontrol + etki + kayıt tek kilidin altında, en fazla bir kez çalışır.

    `fn` senkron olmalı (içinde await yok); WS döngüsü ack'i bunun dışında gönderir. Kimliksiz eski istemciler
    `fn`'i aynen bir kez çalıştırır; böylece eski protokolde ack/tekrar davranışı değişmez.
    """
    if cmd_id is None:
        return fn(), True
    with _command_dedup_lock:
        now = time.monotonic()
        cached = _command_dedup_lookup_locked(cmd_id, now)
        if cached is not None:
            return cached, False
        outcome = fn()
        _command_dedup_store_locked(cmd_id, time.monotonic(), outcome)
        return outcome, True
# Yeni bağlanan istemciye (telefon) son durumu göstermek için.
last_state = {"state": "idle", "emotion": "neutral"}
# Son komut nereden geldi? "phone" (yazı/ses/dosya) ya da "desktop" (PC mikrofonu).
# Cevap sesi buna göre yönlendirilir: telefondan geldiyse yalnızca telefonda çalar.
last_source = {"v": "desktop"}


def set_source(value: str):
    last_source["v"] = value


def audio_goes_to_phone() -> bool:
    """Cevap sesi telefona mı gitmeli? (Telefon sesi açık VE son komut telefondan geldi ya da Eray uzakta telefonda.)"""
    if phone_audio_count() <= 0:
        return False
    if last_source["v"] == "phone":
        return True
    try:
        from core import presence
        return presence.is_away() and presence.remote_reachable()
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        return False
chat_log: list = []  # son mesajlar (kullanıcı/asistan) - telefon sayfası açılınca geçmişi görsün
_CHAT_MAX = 80

if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

from core.api_memory import router as _memory_router  # noqa: E402 — Eray's memory page (token-guarded router)
app.include_router(_memory_router)

from core.stage_api import router as _stage_router  # noqa: E402
app.include_router(_stage_router)   # the surface beside her + subtitles (core/stage; routes under /api/pc/stage)

from core.api_own_moves import router as _own_moves_router  # noqa: E402
app.include_router(_own_moves_router)   # her own move library: /api/own-moves* and the editor page /anim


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
        if _mod == "avatar" and str(e.get("message") or "").startswith("VRM yüklendi"):
            try:   # start-up stage "beden": her body is on screen (measurement for the run record; stamped once)
                from core import self_knowledge
                await asyncio.get_running_loop().run_in_executor(None, self_knowledge.phase, "beden")
            except Exception:  # noqa: BLE001 - a stamp never breaks the log bridge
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
    driver: StrictBool = False   # sent by tools/lucy_drive.py (the test driver): honoured only from localhost


_CHAT_SEQ = [0]
_CHAT_LOCK = threading.RLock()


def remember_chat(role: str, text: str) -> dict | None:
    """Sohbet günlüğüne ekler (WebSocket yayını jarvis_bridge tarafından ayrıca yapılır)."""
    if not text:
        return None
    with _CHAT_LOCK:
        _CHAT_SEQ[0] += 1
        entry = {"id": _CHAT_SEQ[0], "role": role, "text": text, "at": time.time()}
        chat_log.append(entry)
        del chat_log[:-_CHAT_MAX]
    if role == "assistant":   # a Telegram message of Eray's waiting for its answer gets this line (no-op otherwise)
        try:
            from core.kanal import telegram as _telegram
            _telegram.on_assistant_line(text)
        except Exception:  # noqa: BLE001 — the chat log never depends on a channel
            _swallowed()
    return entry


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
            remote_clients.discard(ws)
            _ws_verified.discard(ws)
            _ws_visible.pop(ws, None)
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

try:
    # Eray's microphone switch (core/mic_switch): every page (PC page, phone page) is told the moment it changes.
    from core import mic_switch as _mic_switch
    _mic_switch.on_change(lambda st: _posture_broadcast({"type": "mic", **st}))
except Exception:  # noqa: BLE001 — a listener hook never blocks server start
    _swallowed()


try:
    # What she wears (core/wardrobe): every view is told the moment the outfit to load changes.
    from core import wardrobe as _wardrobe
    _wardrobe.on_change(_posture_broadcast)
except Exception:  # noqa: BLE001 — a listener hook never blocks server start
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


def _accept_command(text: str, source: str = "remote", test: bool = False, remote: bool = False,
                    driver: bool = False, qt: bool = False):
    """`remote`: the request came from another device (phone over LAN/Tailscale), not this PC — presence uses it
    to know Eray is reachable but not at the computer. `qt` (6m): the message proved the per-process secret that only
    Lucy's own Qt window holds (`core/local_session`) — the one typed channel a red-line approval at the PC may use."""
    text = (text or "").strip()
    if not text:
        return False
    import time as _time
    with remote_command_effect_lock:
        remember_chat("user", text)
        remote_queue.put({"text": text, "source": source, "test": bool(test), "remote": bool(remote),
                          "driver": bool(driver), "qt": bool(qt), "at": _time.time()})
        if callable(on_remote_command):
            try:
                on_remote_command(text)
            except Exception as exc:
                print(f"[server] remote command hatası: {exc}")
    _phone_log.info(f"[TELEFON] komut ({source}): {text[:100]}")
    return True


APPROVAL_NOT_HERE = ("Şu an Lucy sana bir onay sorusu sormuş durumda. Bu sayfadan yazdığın onay sayılmaz (yalnızca sohbet "
                     "mesajı olarak gider). Cevabı sesle söyle ya da Lucy'nin kendi penceresine yaz.")


def _pc_approval_open() -> bool:
    """A red-line question to Eray at the PC is open right now (the record is `core/mind/pending`)."""
    try:
        from core.mind import pending

        return any(q.kind == "onay" and q.kanal == "pc" for q in pending.get_open())
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        return False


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


@app.get("/api/body-off")
async def api_body_off():
    """Clips the frontend's own pickers (idle fidgets, mood gestures, touch reactions) must skip: the one switch-off
    list `config/body_off.json` (read by `core/mind/gesture_catalog`)."""
    try:
        from core.mind import gesture_catalog
        return JSONResponse({"clips": gesture_catalog.off_clips()})
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        return JSONResponse({"clips": []})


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
async def get_vrm(o: str = ""):
    # Avatar modeli 16,8 MB: telefonda her açılışta yeniden indirmesin.
    # Wardrobe (core/wardrobe): `?o=<outfit id>&v=<mtime>` names one outfit from `model/*.vrm` (long cache: the URL changes
    # with the file); without it the bare URL serves what she wears now and is never cached.
    cache = {"Cache-Control": "public, max-age=86400"}
    try:
        from core import wardrobe

        if o:
            pth = wardrobe.path_of(str(o))
            if pth is None:
                return JSONResponse({"error": "böyle bir kıyafet yok ya da dosyası kullanılamıyor"}, status_code=404)
            return FileResponse(pth, media_type="application/octet-stream", headers=cache)
        pth = wardrobe.path_of(wardrobe.target() or "")
        if pth is not None:
            return FileResponse(pth, media_type="application/octet-stream", headers={"Cache-Control": "no-cache"})
    except Exception:  # noqa: BLE001 — falls through to the candidate list below
        _swallowed()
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
    # 6l: a command is Eray's own word. "From this PC" proves nothing (Lucy's tools run here), so it counts only from a
    # session that proves the API token (the Qt/PC pages and `tools/lucy_drive.py` send it).
    if not _verified_req(request.headers, request.query_params):
        return _token_refused("/api/command", host)
    # Claude test mode is a channel flag (never text): dev switch on + localhost, otherwise silently ignored.
    test = bool(payload.test) and DEV_API and host in api_auth.LOCAL_HOSTS
    driver = bool(payload.driver) and host in api_auth.LOCAL_HOSTS
    ok = _accept_command(payload.text, "http", test=test, remote=_phone_req(host, request.headers, request.query_params),
                         driver=driver)   # never `qt`: an HTTP request cannot carry the Qt window's secret
    out = {"status": "ok" if ok else "empty", "received": payload.text}
    if ok and _pc_approval_open():
        out["note"] = APPROVAL_NOT_HERE   # 6m: it was taken as chat; it is not the answer to the open question
    return out


# ---- 6j: red-line question on Eray's phone (the record is `core/mind/pending`; this is only its door) ----
class ApprovalAnswer(BaseModel):
    id: str
    digest: str
    text: str


def _approval_targets():
    """(phones, verified_own, others): who may learn what of an open phone question (6l). Only a phone session (token +
    an address that is not this PC's own) receives the digest — the key to answer; a verified session on this PC sees the
    question, nothing more; everyone else only that a question is open."""
    phones = [w for w in list(clients) if w in remote_clients and w in _ws_verified]
    own = [w for w in list(clients) if w in _ws_verified and w not in phones]
    rest = [w for w in list(clients) if w not in _ws_verified]
    return phones, own, rest


async def _approval_send(event: str, q) -> None:
    from core.mind import pending
    if event == "acildi":
        phones, own, rest = _approval_targets()
        await _send_to(phones, {"type": "approval", **pending.remote_view(q)})
        await _send_to(own, {"type": "approval", **pending.remote_view(q, with_digest=False)})
        await _send_to(rest, {"type": "approval", "open": True})
    else:
        await broadcast({"type": "approval_closed", "id": q.id, "outcome": q.outcome})


def _approval_broadcast(event: str, q) -> None:
    """Every page (phone and PC) learns an open phone question from the pending record and drops it the moment it
    closes, whoever answered (the PC by voice, the phone by this route, or it ran out). The digest goes to phone sessions
    only (6l)."""
    try:
        asyncio.get_running_loop().create_task(_approval_send(event, q))
    except RuntimeError:
        if _server_loop is not None and _server_loop.is_running():
            asyncio.run_coroutine_threadsafe(_approval_send(event, q), _server_loop)


try:
    from core.mind import pending as _pending_q
    _pending_q.on_change(_approval_broadcast)
except Exception:  # noqa: BLE001 — a listener hook never blocks server start
    _swallowed()


def approval_answer_from_session(header_token, query_token, qid: str, digest: str, text: str, host: str = "") -> tuple[int, dict]:
    """The answer to a phone red-line question. It counts only from a session that PROVES it is Eray's phone: the API
    token itself (header or query) AND a peer address that is not one of this PC's own (127.x, the LAN IPs, the Tailscale
    IP — 6l: the one property Lucy's local tools cannot produce; "local is trusted" and a token read from this PC are not
    enough). Then the answer must hit the ONE open ask (id + digest, single use, `pending.submit_remote`). Only deposits the
    text; its MEANING is decided by the understanding layer in `mind/approval.converse`. Never logs the answer text."""
    if not api_auth.phone_session(host, header_token, query_token):
        _phone_log.warning("[GÜVENLİK] onay cevabı telefon oturumu olarak doğrulanmadı (token yok ya da bu PC'nin kendi adresi)")
        return 401, {"status": "refused", "reason": "token"}
    from core.mind import pending
    ok, why = pending.submit_remote(qid, digest, text)
    if not ok:
        _phone_log.warning(f"[GÜVENLİK] onay cevabı reddedildi ({why}): soru {str(qid)[:12]}")
        return 409, {"status": "refused", "reason": why}
    try:
        from core import presence
        presence.note_remote()   # he answered from the phone: reachable there, not back at the PC
    except Exception:  # noqa: BLE001 — presence bookkeeping never changes the answer
        _swallowed()
    remember_chat("user", " ".join(str(text or "").split())[:600])   # the thread (both pages sync it) shows his answer
    _phone_log.info(f"[TELEFON] onay cevabı alındı: soru {str(qid)[:12]}")
    return 200, {"status": "ok"}


@app.post("/api/approval/answer")
async def approval_answer(payload: ApprovalAnswer, request: Request):
    code, body = approval_answer_from_session(request.headers.get(api_auth.HEADER), request.query_params.get("token"),
                                              payload.id, payload.digest, payload.text,
                                              host=request.client.host if request.client else "")
    return JSONResponse(body, status_code=code)


@app.get("/api/approval/pending")
async def approval_pending(request: Request):
    """The open phone question. A phone session (token + not this PC's address) gets it with its digest; every other
    caller — token-less, or a local process even with a token — learns at most that a question is open (6l)."""
    from core.mind import pending
    host = request.client.host if request.client else ""
    if _phone_req(host, request.headers, request.query_params):
        return JSONResponse({"pending": pending.remote_open()})
    return JSONResponse({"pending": [], "open": pending.open_count()})


# ---- Geliştirici konsolu (yalnız beden; JARVIS_DEV_API=1 ile açılış; aksi halde 404) ----
DEV_API = os.environ.get("JARVIS_DEV_API") == "1"
if DEV_API and os.environ.get("JARVIS_FAKE_MIC") == "1":
    # Voice harness (tools/voice_harness.py): no real input device; WAVs pushed over `mic_wav` feed the real listener.
    # Installed at import, before the voice loop builds its stream (run_jarvis3d imports this module first).
    from voice import fake_mic as _fake_mic
    _fake_mic.install()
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
    """Action ids the dev / admin `gesture` act accepts: the fixed sets plus her KEPT own moves (`own_*`)."""
    from core.mind import gesture
    own: set[str] = set()
    try:
        from core.mind import own_moves
        own = {str(r["id"]) for r in own_moves.list() if r.get("kept")}
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        _swallowed()
    return sorted(gesture.LIGHT | gesture.DRAMATIC | {"sit_on_window"} | own)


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
    """Beden eylemini doğrudan çağırır (beyin/irade/veto atlanır). Dönüş {"ok", "detail"}."""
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
        # An own move may carry `rev` (a draft revision to try before keeping); the bridge looks it up and refuses a missing one.
        own_rev = body.get("rev") if name.startswith("own_") and body.get("rev") is not None else None
        if name not in known and own_rev is None:
            return {"ok": False, "detail": f"unknown gesture {name!r}; known={known}"}
        sent = jarvis_bridge.send_action(name, {"rev": own_rev} if own_rev is not None else {}, source="user")
        if not sent:
            return {"ok": False, "detail": {"gesture": name, "reason": getattr(sent, "reason", "") or "refused"}}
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
    if action == "overhear":
        # Rehearsal seam (dev API only): the driver has no microphone, so a sentence "said to someone else" is put
        # into her overheard record exactly as the understanding gate would (`core/understanding/overheard.note`).
        from types import SimpleNamespace

        from core.understanding import overheard
        text = str(body.get("text") or "").strip()
        kime = str(body.get("kime") or "baska")
        if not text or kime not in ("baska", "kendi", "belirsiz"):
            return {"ok": False, "detail": "overhear needs text and kime=baska|kendi|belirsiz"}
        overheard.note(text, SimpleNamespace(kime=kime, guven=0.85, anlam=""))
        return {"ok": True, "detail": {"heard": len(overheard.recent())}}
    if action == "body_state":
        from core import dev_overrides
        return dev_overrides.set_body_state({k: body.get(k) for k in dev_overrides.KEYS}, body.get("ttl"))
    if action == "presence_hold":
        # Rehearsal seam: a driven copy has nobody at its keyboard; this makes presence read "he is at the PC" for ttl
        # (<= 120 s, call again to renew). Reads input-now at the one source feeding presence (initiative._idle_seconds).
        from core import dev_overrides
        return dev_overrides.set_presence_hold(body.get("ttl"))
    if action in ("watch_start", "watch_stop"):
        # C5 V1 without C4 (Eray away): a watch target (rect = [l,t,r,b] in the dev API's Qt logical space, the
        # `state().monitors` space; space="physical" for a raw Win32 window rect; fullscreen = true|false|omitted
        # -> judged from geometry, ttl <= 120 s) and one verb now (fiil = yanina_git (default) | otur | kalk |
        # uzaklas). watch_stop (or stop=true)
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
    if action == "hit_test":
        # Click-through probe (body/hit_mask.dev_probe): x,y (Qt logical) or nx,ny; apply=true drives the poll with that
        # point and reads the real WS_EX_TRANSPARENT back; dump=true returns the mask rows; clear=true frees the cursor.
        from body import hit_mask
        return hit_mask.dev_probe(body)
    if action == "space_verb":
        # Sense-of-space probe: fire one of her space verbs (kenara_cekil | ortaya_gel | yaklas | imleci_izle) by name.
        from core.mind import body_fiils
        fiil = str(body.get("fiil") or "")
        if fiil not in body_fiils.UZAY_FIILLERI:
            return {"ok": False, "detail": f"unknown fiil {fiil!r}; known={list(body_fiils.UZAY_FIILLERI)}"}
        ok, why = body_fiils.uzay_yap(fiil)
        return {"ok": ok, "detail": {"fiil": fiil, "neden": why, "takip": body_fiils.snapshot().get("takip_son")}}
    if action == "renderer_kill":   # dev probe: end the render process; the guard must notice, reload and re-push
        from body import renderer_guard
        return renderer_guard.dev_kill()
    if action == "renderer_state":
        from body import renderer_guard
        return renderer_guard.dev_state()
    if action == "refleks":
        # Reflex probe (perception/reflex.dev_inject): one stimulus (kind = ses | ekran | imlec, strength 0..1) through
        # the real arc, so a driven copy can be watched without a real bang.
        from perception import reflex
        return reflex.dev_inject(str(body.get("kind") or "ses"), body.get("strength", 0.8))
    if action == "moves_seed":
        return _dev_moves_seed(bool(body.get("force")))
    if action in ("mic_wav", "mic_state", "mic_verified"):
        # Voice harness seam (copy started with JARVIS_FAKE_MIC=1): a WAV's samples go into the listener's own frame
        # stream, so VAD, STT, understanding, reply and barge-in run for real; mic_state = the fake feed's history.
        from voice import fake_mic
        if action == "mic_wav":
            return fake_mic.dev_push(body)
        turn_id = body.get("turn_id")
        if turn_id and not isinstance(turn_id, str):
            return {"ok": False, "detail": "turn_id must be a string"}
        if action == "mic_verified":
            from core import latency

            at = body.get("at_mono")
            if (not fake_mic.installed() or not turn_id or not isinstance(at, (float, int))
                    or not 0 < at <= time.monotonic()):
                return {"ok": False, "detail": "fake mic, turn_id and valid at_mono required"}
            return {"ok": latency.verified_outcome(turn_id, at)}
        res = fake_mic.dev_state()
        if turn_id and fake_mic.installed():
            from core import agent_events, latency

            res["detail"]["turn"] = latency.turn_snapshot(turn_id)
            res["detail"]["answer"] = latency.observed_answer(turn_id)
            res["detail"]["tools"] = [e["name"] for e in agent_events.recent(800)
                                      if e["kind"] == "tool_started" and e.get("voice_turn_id") == turn_id]
        res["detail"]["speaking"] = bool(debug_speaker.is_speaking()) if debug_speaker is not None else None
        return res
    return {"ok": False, "detail": f"unknown action {action!r}; "
                                   "actions=walk_to,stop,look_at,gesture,say,body_state,presence_hold,watch_start,watch_stop,"
                                   "overhear,hit_test,space_verb,refleks,moves_seed,renderer_kill,renderer_state,state,"
                                   "mic_wav,mic_state"}


def _dev_moves_seed(force: bool = False) -> dict:
    """Dev API only: load the fixture moves (`tests/fixtures/moves/own_*.json`) into this process's own-move library as
    Eray's (author "eray") and KEEP them, so a driven dev copy can play them (`act gesture {"name": "own_test_wave"}`).
    A fixture whose id is already kept is skipped unless `force` (then it becomes a new revision)."""
    import json as _json
    from core.mind import own_moves
    fix = BASE_DIR / "tests" / "fixtures" / "moves"
    done: list[dict] = []
    errors: dict = {}
    for p in sorted(fix.glob("own_*.json")):
        if p.name.endswith(".compiled.json"):
            continue
        try:
            clip = _json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors[p.stem] = [f"okunamadı: {exc!r}"]
            continue
        cid = str(clip.get("id") or p.stem) if isinstance(clip, dict) else p.stem
        have = own_moves.get(cid)
        if not force and have is not None:
            done.append({"id": cid, "rev": have.get("rev"), "skipped": "zaten saklı"})
            continue
        res = own_moves.save_draft(clip, "eray")
        kept = own_moves.keep(cid) if res["ok"] else res
        if res["ok"] and kept["ok"]:
            done.append({"id": cid, "rev": kept["rev"], "clipped": res.get("clipped", [])})
        else:
            errors[cid] = list(kept.get("errors") or res.get("errors") or [])
    return {"ok": bool(done) and not errors, "detail": {"moves": done, "errors": errors, "root": str(own_moves.root())}}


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


# ---- Admin panel (phone "Admin" tab, Eray 2026-11-26): look at Lucy, test the body, change user settings ----
# Token-guarded like every /api route (remote = token). Only `prefs=True` settings are writable; autonomy and the task
# engine stay launcher/env-only (G-SEC: neither Lucy nor a page can switch them). `server.lan` is not writable from
# here (turning it off from the phone would lock the phone out).
_ADMIN_READONLY_PREFS = frozenset({"server.lan"})
_ADMIN_ACTIONS = frozenset({"gesture", "say", "stop", "state", "nudge"})


def _admin_llm() -> dict:
    from core import config as _cfg, llm_gateway, model_policy
    providers = {}
    for name, slots in getattr(llm_gateway, "_slots", {}).items():
        providers[name] = {"keys": len(slots), "calls": sum(s.calls for s in slots),
                           "errors": sum(s.errors for s in slots),
                           "disabled": bool(slots) and all(s.disabled for s in slots)}
    return {"brain": _cfg.get("llm.brain_model"), "chat_chain": [f"{p}:{m}" for p, m in model_policy.chain_for("chat")],
            "providers": providers}


def _admin_autonomy() -> dict:
    """What Lucy's own life is doing: her wishes, her running own work and her last decisions (her life loop's
    journal, `core/mind/self_loop`). Read-only."""
    import time as _t
    from core.mind import autonomy, self_loop, will
    now = _t.time()
    out: dict = {"enabled": bool(autonomy.enabled())}

    def _try(key, fn):
        try:
            out[key] = fn()
        except Exception as exc:  # noqa: BLE001 — a diagnostic row must not take the panel down
            out[key] = {"error": f"{type(exc).__name__}: {exc}"}

    _try("wishes", lambda: [{k: r.get(k) for k in ("id", "metin", "durum", "kaynak", "siddet", "is_tanimi", "reddedildi")}
                            for r in will.view(now)])
    _try("running", lambda: [{k: r.get(k) for k in ("id", "metin", "gorev")} for r in will.running_work()])
    _try("decisions", lambda: self_loop.son_kararlar(12))
    return out


def _admin_overview() -> dict:
    from core import config as _cfg, presence
    out: dict = {"presence": presence.view(), "autonomy": {}}
    for k in ("ozerklik.enabled", "task_engine.enabled", "agents.code_synthesis"):
        try:
            out["autonomy"][k] = {"value": _cfg.get(k), "source": _cfg.source(k)}
        except KeyError:
            continue
    from core import brain_fallback
    for key, fn in (("llm", _admin_llm), ("lucy", state_manager.get), ("activity", _activity_describe),
                    ("yedek_beyin", brain_fallback.state),
                    ("ozerklik", _admin_autonomy),
                    ("lifecycle", _lifecycle_status), ("latency", _latency_summary)):
        try:
            out[key] = fn()
        except Exception as exc:  # noqa: BLE001 — a panel row must not take the whole overview down
            out[key] = {"error": repr(exc)}
    try:
        from core import emotion_sync
        out["emotion"] = emotion_sync.snapshot()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        out["emotion"] = {}
    try:
        out["gestures"] = _dev_gestures()
    except (ImportError, AttributeError, TypeError):
        out["gestures"] = []
    out["clients"] = len(clients)
    out["phone_audio"] = phone_audio_count()
    out.update(_admin_keys())
    return out


def _admin_settings() -> list[dict]:
    from core import config as _cfg
    rows = []
    for d in _cfg.describe():
        s = _cfg.SETTINGS[d["key"]]
        rows.append({**d, "type": s.type.__name__,
                     "editable": bool(s.prefs) and d["key"] not in _ADMIN_READONLY_PREFS and d["source"] != "env"})
    return rows


def _admin_set(key: str, value) -> dict:
    from core import config as _cfg, preferences
    s = _cfg.SETTINGS.get(key)
    if s is None or not s.prefs or key in _ADMIN_READONLY_PREFS:
        return {"ok": False, "detail": "bu ayar buradan değiştirilemez"}
    if _cfg.source(key) == "env":
        return {"ok": False, "detail": "başlatıcı (env) belirliyor; buradan değişmez"}
    try:
        v = _cfg._coerce(s.type, value)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "detail": f"geçersiz değer: {exc}"}
    if not preferences.set(key, v):
        return {"ok": False, "detail": "tercih dosyası yazılamadı"}
    return {"ok": True, "detail": {"key": key, "value": _cfg.get(key)}}


@app.get("/api/admin/overview")
async def admin_overview():
    return JSONResponse(await asyncio.to_thread(_admin_overview))


@app.get("/api/admin/settings")
async def admin_settings():
    return JSONResponse(await asyncio.to_thread(_admin_settings))


@app.post("/api/admin/setting")
async def admin_setting(request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not body.get("key"):
        return JSONResponse({"ok": False, "detail": "key gerekli"}, status_code=400)
    res = await asyncio.to_thread(_admin_set, str(body["key"]), body.get("value"))
    _phone_log.info(f"[ADMIN] ayar {body.get('key')}={str(body.get('value'))[:40]} -> ok={res.get('ok')}")
    return JSONResponse(res)


@app.post("/api/admin/act")
async def admin_act(request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or str(body.get("action") or "") not in _ADMIN_ACTIONS:
        return JSONResponse({"ok": False, "detail": f"eylemler: {sorted(_ADMIN_ACTIONS)}"}, status_code=400)
    if body.get("action") == "nudge":
        # Test hook: a wake event of her life loop (an edge: she takes a fresh look with every gate intact; nothing is
        # forced, she may still decide to do nothing). From this PC it is a test, not Eray's phone (her own facts).
        from core.mind import self_loop
        host = request.client.host if request.client else ""
        if host in api_auth.LOCAL_HOSTS:
            from core import self_knowledge
            self_knowledge.note_driver("dürtme", "panel")
            self_loop.uyandir("durtme", "bu bilgisayardaki yönetim panelinden bir dürtme (test)")
        else:
            self_loop.uyandir("durtme", "Eray seni telefondan dürttü")
        _phone_log.info("[ADMIN] nudge (durtme olayı)")
        return {"ok": True, "detail": {"olay": "durtme"}}
    try:
        res = await asyncio.to_thread(_dev_act, body)
    except Exception as exc:  # noqa: BLE001 — body executor is foreign code; the error goes back as JSON
        res = {"ok": False, "detail": f"error: {exc!r}"}
    _phone_log.info(f"[ADMIN] {body.get('action')} {str(body.get('name') or body.get('text') or '')[:60]} -> ok={res.get('ok')}")
    return res


_DIGEST_CACHE: dict = {}   # date key -> (monotonic time, digest); the reader scans the logs, so one minute of reuse
_DIGEST_LOCK = threading.Lock()
_RATING_LOCK = threading.Lock()
_DAY_RE = re.compile(r"^\d{4}-\d\d-\d\d$")
_DAY_RATINGS = ("iyi", "bos", "kotu")


def _day_ratings_path() -> Path:
    from core import data_paths
    return data_paths.data_file("JARVIS_DAY_RATINGS_FILE", "day_ratings.jsonl")


def _last_rating(date: str):
    """Newest rating Eray saved for `date` (the file is append-only; a later verdict wins), or None."""
    import json
    found = None
    try:
        with open(_day_ratings_path(), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(j, dict) and j.get("date") == date:
                    found = j
    except OSError:
        return None
    return found


def _admin_digest(date: str) -> dict:
    from tools import day_digest
    key = date or "bugun"
    now = time.monotonic()
    with _DIGEST_LOCK:
        hit = _DIGEST_CACHE.get(key)
        if hit and now - hit[0] < 60:
            d = hit[1]
        else:
            d = day_digest.build_digest(date or None)
            _DIGEST_CACHE[key] = (now, d)
    return {**d, "degerlendirme": _last_rating(d["tarih"]) if _DAY_RE.match(d["tarih"]) else None}


@app.get("/api/admin/digest")
async def admin_digest(date: str = ""):
    date = date.strip()
    if date and date != "24h" and not _DAY_RE.match(date):
        return JSONResponse({"ok": False, "detail": "date: YYYY-MM-DD veya 24h"}, status_code=400)
    try:
        return JSONResponse(await asyncio.to_thread(_admin_digest, date))
    except ValueError:   # a well-formed but impossible date (2026-13-45)
        return JSONResponse({"ok": False, "detail": "geçersiz tarih"}, status_code=400)


@app.post("/api/admin/digest/rating")
async def admin_digest_rating(request: Request):
    """Eray's own verdict on a day (iyi / bos / kotu + note): the measure we track instead of test counts."""
    import json
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not _DAY_RE.match(str(body.get("date") or "")) \
            or body.get("deger") not in _DAY_RATINGS:
        return JSONResponse({"ok": False, "detail": f"date (YYYY-MM-DD) ve deger {list(_DAY_RATINGS)} gerekli"}, status_code=400)
    row = {"t": time.time(), "date": body["date"], "deger": body["deger"], "not": str(body.get("not") or "")[:500]}

    def _write():
        p = _day_ratings_path()
        with _RATING_LOCK:
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    try:
        await asyncio.to_thread(_write)
    except OSError as exc:
        return JSONResponse({"ok": False, "detail": f"yazılamadı: {exc}"}, status_code=500)
    _phone_log.info(f"[ADMIN] gün değerlendirmesi {row['date']} -> {row['deger']}")
    return {"ok": True, "detail": row}


@app.get("/api/lucy/interests")
async def lucy_interests(limit: int = 50):
    """Her curiosities and the small things she made, kept or dropped, and showed (contract: AI_HANDOFF.md)."""
    from core.mind import interests

    rows = await asyncio.to_thread(interests.list_for_api, None, max(1, min(int(limit or 50), 200)))
    return {"ok": True, "items": rows}


@app.get("/api/admin/lines")
async def admin_lines(limit: int = 30):
    """Her recent spoken lines from every path (chat answer / her own initiative / reaction / test), with Eray's
    marks (`core/mind/eray_marks`)."""
    from core.mind import eray_marks

    rows = await asyncio.to_thread(eray_marks.recent_lines, max(1, min(int(limit or 30), 80)))
    return {"ok": True, "lines": rows}


@app.post("/api/admin/lines/mark")
async def admin_lines_mark(request: Request):
    """Eray marks one of her lines `yapay` / `iyi` (+ a short note): it reaches her as knowledge in her own memory."""
    from core.mind import eray_marks

    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or body.get("isaret") not in eray_marks.MARKS or not str(body.get("soz") or "").strip():
        return JSONResponse({"ok": False, "detail": f"soz ve isaret {list(eray_marks.MARKS)} gerekli"}, status_code=400)
    try:
        row = await asyncio.to_thread(
            eray_marks.add, str(body["soz"]), str(body["isaret"]), note=str(body.get("not") or ""),
            source=str(body.get("kaynak") or ""), said_at=float(body.get("t") or 0.0),
            context=str(body.get("onceki") or ""))
    except (OSError, ValueError, TypeError) as exc:
        return JSONResponse({"ok": False, "detail": f"kaydedilemedi: {type(exc).__name__}"}, status_code=500)
    _phone_log.info(f"[ADMIN] söz işareti {row['isaret']}: {row['soz'][:60]}")
    return {"ok": True, "detail": row}


@app.post("/api/admin/lines/unmark")
async def admin_lines_unmark(request: Request):
    """Eray takes his mark off one of her lines (a removal record in the same append-only file)."""
    from core.mind import eray_marks

    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not str(body.get("soz") or "").strip():
        return JSONResponse({"ok": False, "detail": "soz gerekli"}, status_code=400)
    try:
        row = await asyncio.to_thread(eray_marks.remove, str(body["soz"]))
    except (OSError, ValueError, TypeError) as exc:
        return JSONResponse({"ok": False, "detail": f"kaydedilemedi: {type(exc).__name__}"}, status_code=500)
    _phone_log.info(f"[ADMIN] söz işareti kaldırıldı: {row['soz'][:60]}")
    return {"ok": True}


@app.get("/api/admin/persona")
async def admin_persona():
    from soul import persona_edit
    try:
        return JSONResponse({"ok": True, "blocks": await asyncio.to_thread(persona_edit.read_blocks)})
    except (OSError, ValueError) as exc:
        return JSONResponse({"ok": False, "detail": f"okunamadı: {exc}"})


@app.post("/api/admin/persona")
async def admin_persona_set(request: Request):
    """Eray edits Lucy's personality text (identity / irade / speaking style). Backup + whole-file check inside."""
    from soul import persona_edit
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not body.get("key") or not isinstance(body.get("text"), str):
        return JSONResponse({"ok": False, "detail": "key ve text gerekli"}, status_code=400)
    try:
        res = await asyncio.to_thread(persona_edit.write_block, str(body["key"]), body["text"])
    except OSError as exc:
        res = {"ok": False, "detail": f"dosya yazılamadı: {exc}"}
    _phone_log.info(f"[ADMIN] kişilik «{body.get('key')}» ({len(body['text'])} kr) -> ok={res.get('ok')}")
    return JSONResponse(res)


def _admin_screen(max_w: int) -> tuple[bytes, dict]:
    """JPEG of the monitor Lucy stands on + where her window is inside it (0..1). Her window is excluded from screen
    capture (`omni.hide_self_from_capture`), so the phone draws its own live Lucy at that rectangle."""
    import io

    import mss
    from PIL import Image

    lucy = {"x": 0.0, "y": 0.0, "w": 300.0, "h": 450.0}
    dpr = 1.0
    try:
        from core import self_state
        d = self_state.get()
        pos, win = d.get("position") or {}, d.get("window") or {}
        lucy = {"x": float(pos.get("x") or 0.0), "y": float(pos.get("y") or 0.0),
                "w": float(win.get("w") or 300.0), "h": float(win.get("h") or 450.0)}
        cx, cy = lucy["x"] + lucy["w"] / 2, lucy["y"] + lucy["h"] / 2
        for m in (_MONITORS or ()):
            if m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"]:
                dpr = float(m.get("dpr") or 1.0)
                break
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
    px = {k: v * dpr for k, v in lucy.items()}   # Qt logical -> physical px (mss space)
    cx, cy = px["x"] + px["w"] / 2, px["y"] + px["h"] / 2
    with mss.mss() as sct:
        mons = sct.monitors[1:] or sct.monitors[:1]
        mon = next((m for m in mons if m["left"] <= cx < m["left"] + m["width"]
                    and m["top"] <= cy < m["top"] + m["height"]), mons[0])
        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if img.width > max_w:
        img = img.resize((max_w, max(1, round(img.height * max_w / img.width))), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=52, optimize=False)
    rect = {"x": (px["x"] - mon["left"]) / mon["width"], "y": (px["y"] - mon["top"]) / mon["height"],
            "w": px["w"] / mon["width"], "h": px["h"] / mon["height"]}
    return buf.getvalue(), {"rect": rect, "aspect": mon["width"] / max(1, mon["height"])}


@app.get("/api/admin/screen")
async def admin_screen(w: int = 720):
    """Watch view (Eray 2026-11-26: "özerklik sırasında izleyebilmek için"): the desktop as Eray would see it."""
    import json as _json
    try:
        data, meta = await asyncio.to_thread(_admin_screen, max(240, min(1600, int(w))))
    except Exception as exc:  # noqa: BLE001 — capture stack (mss / GDI / PIL) raises foreign error types
        return JSONResponse({"ok": False, "detail": f"ekran alınamadı: {type(exc).__name__}"}, status_code=503)
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-Lucy-Screen": _json.dumps(meta)})


# ---- Admin: keys, brain, restart (Eray 2026-11-26, away from the PC) ----
# Eray types his own key into his own panel; it travels phone -> PC inside the Tailscale tunnel and lands in `.env`.
# The value is never logged, echoed back, sent to a model or kept anywhere but `.env` (which is not in git).
_ADMIN_KEYS = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY")
_ENV_FILE = BASE_DIR / ".env"


def _env_upsert(name: str, value: str) -> None:
    """Set `NAME=value` in `.env` (replace the active line, else append). Other lines and comments stay byte-identical."""
    raw = _ENV_FILE.read_bytes() if _ENV_FILE.exists() else b""
    eol = "\r\n" if b"\r\n" in raw else "\n"
    lines = raw.decode("utf-8").replace("\r\n", "\n").split("\n")
    new, done = f"{name}={value}", False
    for i, ln in enumerate(lines):
        if ln.split("=", 1)[0].strip() == name and not ln.lstrip().startswith("#"):
            lines[i], done = new, True
            break
    if not done:
        if lines and lines[-1] == "":
            lines.insert(len(lines) - 1, new)
        else:
            lines.append(new)
    tmp = _ENV_FILE.with_name(".env.tmp")
    tmp.write_bytes(eol.join(lines).encode("utf-8"))
    os.replace(tmp, _ENV_FILE)


def _billing_forget() -> None:
    """A saved key may have balance again: drop the remembered "no balance" answers so it is tried after the restart."""
    from core import llm_gateway
    llm_gateway.billing_forget()


def _admin_keys() -> dict:
    keys = {k: bool((os.getenv(k) or "").strip()) for k in _ADMIN_KEYS}
    keys["ANTHROPIC_API_KEY"] = keys["ANTHROPIC_API_KEY"] or bool((os.getenv("CLAUDE_API_KEY") or "").strip())
    return {"keys": keys,
            "brain_env": str(_config.get("llm.brain_model") or "").strip()}


@app.post("/api/admin/secret")
async def admin_secret(request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    name = str((body or {}).get("name") or "") if isinstance(body, dict) else ""
    value = (body or {}).get("value") if isinstance(body, dict) else None
    if name not in _ADMIN_KEYS or not isinstance(value, str):
        return JSONResponse({"ok": False, "detail": f"anahtar adı şunlardan biri olmalı: {list(_ADMIN_KEYS)}"},
                            status_code=400)
    value = value.strip()
    if not (20 <= len(value) <= 400) or any(c.isspace() or ord(c) < 33 or ord(c) > 126 or c in "\"'#" for c in value):
        return JSONResponse({"ok": False, "detail": "anahtar biçimi geçersiz (boşluk, tırnak ya da satır içeremez)"},
                            status_code=400)
    try:
        await asyncio.to_thread(_env_upsert, name, value)
    except OSError as exc:
        return JSONResponse({"ok": False, "detail": f".env yazılamadı: {type(exc).__name__}"})
    os.environ[name] = value
    _billing_forget()
    _phone_log.info(f"[ADMIN] anahtar kaydedildi: {name} ({len(value)} karakter)")   # value is never logged
    return JSONResponse({"ok": True, "detail": "Kaydedildi. Yeniden başlatınca geçerli olur."})


@app.post("/api/admin/brain")
async def admin_brain(request: Request):
    """Lucy's brain (`llm.brain_model`): `provider:model`, comma-separated = fallback order; written to `.env` as
    LUCY_BRAIN, live after a restart. Every purpose chain derives from it (core/model_policy.py)."""
    from core import llm_gateway, model_policy
    try:
        body = await request.json()
    except ValueError:
        body = None
    brain = str((body or {}).get("brain") or "").strip() if isinstance(body, dict) else ""
    pairs = model_policy.parse_pairs(brain)
    if not pairs or len(brain) > 400 or any(c.isspace() and c != " " or c in "\"'#" for c in brain):
        return JSONResponse({"ok": False, "detail": "brain: sağlayıcı:model (ör. bedrock:eu.anthropic.claude-sonnet-4-6)"},
                            status_code=400)
    missing = [p for p, _m in pairs if not llm_gateway.slots_for(p)]
    if missing:
        return JSONResponse({"ok": False, "detail": f"Önce şu sağlayıcının anahtarını kaydet: {', '.join(missing)}"})
    value = ",".join(f"{p}:{m}" for p, m in pairs)
    try:
        await asyncio.to_thread(_env_upsert, "LUCY_BRAIN", value)
    except OSError as exc:
        return JSONResponse({"ok": False, "detail": f".env yazılamadı: {type(exc).__name__}"})
    _phone_log.info(f"[ADMIN] beyin -> {value} (yeniden başlatınca)")
    return JSONResponse({"ok": True, "detail": f"Beyin: {value}. Yeniden başlatınca geçerli olur."})


def _relaunch_then_quit() -> None:
    """Leave the restart flag for the launcher loop, then quit cleanly (hard exit if the shutdown hangs)."""
    import time as _t

    # The launcher loop (`jarvisModel.bat`) restarts Lucy when it finds this flag after she exits. A detached relauncher
    # process did not survive her exit (2026-11-28: Lucy quit and never came back, twice).
    # The flag goes where this process's launcher looks (`launch_guard.logs_dir()`): a driven rehearsal copy must not
    # leave it in the repo `logs/`, where the real launcher would restart the real Lucy.
    from tools import launch_guard
    (launch_guard.logs_dir() / "restart.flag").write_text("admin", encoding="utf-8")

    def _quit():
        _t.sleep(1.0)   # let the HTTP answer reach the phone
        try:
            from core import lifecycle
            lifecycle.request_quit("admin: yeniden başlat")
        except Exception:  # noqa: BLE001 — whatever the quit path raises, the hard exit below still frees the port
            _swallowed()
        _t.sleep(5.0)
        try:
            from core import console_out
            console_out.drain(0.5)
        except Exception:  # noqa: BLE001
            _swallowed()
        os._exit(0)     # the launcher loop is waiting; a hung shutdown must not leave Lucy dead while Eray is away

    threading.Thread(target=_quit, name="admin-restart", daemon=True).start()


@app.post("/api/admin/restart")
async def admin_restart():
    if not (BASE_DIR / "jarvisModel.bat").exists():
        return JSONResponse({"ok": False, "detail": "jarvisModel.bat bulunamadı"})
    try:
        await asyncio.to_thread(_relaunch_then_quit)
    except OSError as exc:
        return JSONResponse({"ok": False, "detail": f"yeniden başlatılamadı: {type(exc).__name__}"})
    _phone_log.info("[ADMIN] yeniden başlatma istendi")
    return JSONResponse({"ok": True, "detail": "Lucy yeniden başlıyor; yaklaşık bir dakika içinde geri gelir."})


@app.post("/api/voice")
async def remote_voice(request: Request):
    """Telefonda kaydedilen konuşma (ham ses gövdesi) -> Groq Whisper -> komut kuyruğu."""
    from core import mic_switch
    if not _verified_req(request.headers, request.query_params):   # 6l: spoken text is Eray's word: token, not "local"
        return _token_refused("/api/voice", request.client.host if request.client else "")
    if mic_switch.is_off():   # Eray's microphone switch: nothing is transcribed or acted on (core/mic_switch)
        return {"status": "mic_off", "text": ""}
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
    _accept_command(text, "voice", remote=_phone_req(request.client.host if request.client else "", request.headers,
                                                     request.query_params))
    return {"status": "ok", "text": text}


@app.get("/api/upload/info")
async def upload_info():
    return JSONResponse({"dir": str(UPLOAD_DIR), "max_mb": MAX_UPLOAD_MB})


@app.post("/api/upload")
async def upload_file(request: Request, file: UploadFile = File(...), note: str = ""):
    """Telefondan/masaüstünden gelen dosyayı kaydeder ve Lucy'ye haber verir."""
    if not _verified_req(request.headers, request.query_params):   # 6l: a file "from Eray" is his word: token, not "local"
        return _token_refused("/api/upload", request.client.host if request.client else "")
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
    with remote_command_effect_lock:
        remote_queue.put({"text": prompt, "source": "upload", "files": [str(target)],
                          "remote": _phone_req(request.client.host if request.client else "", request.headers,
                                               request.query_params), "at": time.time()})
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


# ---- Eray's PC page (/pc): a view of the one Lucy on a wide screen (core/pc_view: read-side facts) ----
@app.get("/pc")
async def get_pc(request: Request):
    """6m (F7): `/pc?code=<one-time code>` (minted by `POST /api/pc/open-code`, single use, short-lived) serves the page with
    the key stored for THIS browser by an inline script — the token never travels in a URL, a browser's history or its
    command line. Without a valid code the page is served as before (a key already stored in the browser still works)."""
    html = (FRONTEND_DIR / "pc.html").read_text(encoding="utf-8")
    if api_auth.redeem_open_code(request.query_params.get("code")):
        import json as _json

        inject = ('<script>try{localStorage.setItem("jarvis_token",' + _json.dumps(api_auth.token()) + ')}catch(e){}</script>')
        html = html.replace("<head>", "<head>" + inject, 1) if "<head>" in html else inject + html
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    return HTMLResponse(html)


@app.post("/api/pc/open-code")
async def pc_open_code():
    """A single-use code for `/pc?code=` (token-guarded like every state-changing /api/pc route; the code is never logged)."""
    return JSONResponse({"code": api_auth.mint_open_code()})


@app.get("/api/pc/life")
async def pc_life():
    from core import pc_view
    return JSONResponse(await asyncio.to_thread(pc_view.life))


@app.get("/api/pc/life/read")
async def pc_life_read(kind: str = "", name: str = ""):
    from core import pc_view
    return JSONResponse(await asyncio.to_thread(pc_view.read, str(kind), str(name)))


@app.get("/api/pc/glance")
async def pc_glance():
    """The /pc header card: alive, hears, today's estimated spend, answer time (reads what other modules own; no model, no DB)."""
    from core import pc_view
    return JSONResponse(await asyncio.to_thread(pc_view.glance))


@app.get("/api/pc/self")
async def pc_self():
    from core import pc_view
    return JSONResponse(await asyncio.to_thread(pc_view.self_view))


@app.get("/api/holds")
async def holds_list():
    """Her holds (rapport is the one authority) for Eray's page: open ones first, then the newest dropped / quarantined."""
    from core.mind import rapport
    return JSONResponse({"holds": await asyncio.to_thread(rapport.all_holds), "now": time.time()})


@app.post("/api/holds/{hold_id}/withdraw")
async def holds_withdraw(hold_id: str):
    """Eray takes back one of HIS open holds (token-guarded: `/api/holds` is in TOKEN_REQUIRED_PREFIXES). Hers stay hers."""
    from core.mind import rapport
    if not re.fullmatch(r"h[0-9a-f]{5}", str(hold_id or "")):
        return JSONResponse({"ok": False, "error": "geçersiz kimlik"}, status_code=400)
    ok, why = await asyncio.to_thread(rapport.withdraw_hold, hold_id)
    if ok:
        return JSONResponse({"ok": True})
    code = 404 if why.startswith("böyle") else 409
    return JSONResponse({"ok": False, "error": why}, status_code=code)


@app.get("/api/pc/body-off")
async def pc_body_off():
    from core import pc_view
    return JSONResponse(await asyncio.to_thread(pc_view.body_off))


@app.post("/api/pc/body-off")
async def pc_body_off_move(request: Request):
    from core import pc_view
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not body.get("id"):
        return JSONResponse({"ok": False, "detail": "id gerekli"}, status_code=400)
    return JSONResponse(await asyncio.to_thread(pc_view.body_off_move, str(body["id"]), str(body.get("to") or "")))


# ---- Wardrobe (core/wardrobe): what she wears is one backend state; every view loads it and reports back ----
@app.get("/api/wardrobe")
async def wardrobe_state():
    """Every `model/*.vrm` outfit (readable name, usable?), what she wears, a pending change, the last failure."""
    from core import wardrobe
    return JSONResponse(await asyncio.to_thread(wardrobe.state))


@app.get("/api/wardrobe/now")
async def wardrobe_now():
    """What a view loads at start: {id, name, url, seq, pending}."""
    from core import wardrobe
    return JSONResponse(await asyncio.to_thread(wardrobe.target_info))


@app.post("/api/wardrobe")
async def wardrobe_set(request: Request):
    """Eray's own pick on the PC page: applied directly (his request needs no approval). `{id}` = outfit id / name.
    Answers after the views reported the model loaded (`durum: degisti`), or honestly `bekliyor` / `geri_alindi`."""
    from core import wardrobe
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not body.get("id"):
        return JSONResponse({"ok": False, "detail": "id gerekli"}, status_code=400)
    # In a worker thread (no running loop there): the wait may last until the views answer, the loop keeps serving them.
    res = await asyncio.to_thread(wardrobe.request, str(body["id"]), "eray_panel", wardrobe.WAIT_TOOL_SN)
    res["say"] = wardrobe.say(res)
    return JSONResponse(res)


@app.get("/api/lucy/listening")
async def lucy_listening():
    """Is she listening to Eray's voice or asleep (waiting for her name)? The voice loop's own state (core/listening)."""
    from core import listening
    return JSONResponse(listening.state())


@app.post("/api/lucy/listening")
async def lucy_listening_set(request: Request):
    """Eray's sleep button: ask the voice loop to sleep ({"uyu": true}) or to listen again ({"uyu": false})."""
    from core import listening
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("uyu"), bool):
        return JSONResponse({"ok": False, "detail": "uyu: true/false gerekli"}, status_code=400)
    if listening.state()["uyuyor"] is None:
        return JSONResponse({"ok": False, "detail": "ses döngüsü çalışmıyor"})
    listening.request(bool(body["uyu"]))
    _phone_log.info(f"[PC] uyku düğmesi: {'uyu' if body['uyu'] else 'uyan'}")
    return JSONResponse({"ok": True})


@app.get("/api/lucy/mic")
async def lucy_mic():
    """Eray's microphone switch (core/mic_switch): {"kapali", "since", "kaynak"}. The one state both pages show."""
    from core import mic_switch
    return JSONResponse(mic_switch.page_state())   # + "cihaz": the input device's health (slice 6h)


@app.post("/api/lucy/mic")
async def lucy_mic_set(request: Request):
    """Eray's click: {"kapali": true} = she stops hearing his voice (the device is released), {"kapali": false} = back."""
    from core import mic_switch
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("kapali"), bool):
        return JSONResponse({"ok": False, "detail": "kapali: true/false gerekli"}, status_code=400)
    host = request.client.host if request.client else ""
    st = await asyncio.to_thread(mic_switch.set_off, bool(body["kapali"]),
                                 "bu bilgisayardaki sayfa" if api_auth.is_local(host) else "telefon")
    _phone_log.info(f"[MİKROFON] düğme: {'kapalı' if st['kapali'] else 'açık'}")
    return JSONResponse({"ok": True, **mic_switch.page_state()})


@app.get("/api/lucy/brain")
async def lucy_brain():
    """Backup brain state (core/brain_fallback): {"active", "since", "for_sec", "label", "reason"}; both pages show it."""
    from core import brain_fallback
    return JSONResponse(brain_fallback.state())


@app.get("/api/pc/autostart")
async def pc_autostart():
    from core import autostart
    return JSONResponse({"enabled": autostart.enabled()})


@app.post("/api/pc/autostart")
async def pc_autostart_set(request: Request):
    """Eray's click: a shortcut to the launcher in his own Startup folder (on) or none (off). Local page only."""
    from core import autostart
    if not api_auth.is_local(request.client.host if request.client else ""):
        return JSONResponse({"ok": False, "detail": "yalnız bu bilgisayardaki sayfadan"}, status_code=403)
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("on"), bool):
        return JSONResponse({"ok": False, "detail": "on: true/false gerekli"}, status_code=400)
    res = await asyncio.to_thread(autostart.set_enabled, bool(body["on"]))
    _phone_log.info(f"[PC] Windows ile başlama: {res}")
    return JSONResponse(res)


@app.on_event("startup")
def _resume_pc_page_later() -> None:
    """At start: she was last seen on the PC page -> open it again (core/body_views.resume_page), after the wait that
    lets an already open tab reconnect. Only in Lucy's real run (the desktop shell is attached)."""
    def run():
        time.sleep(8.0)   # engineering: body_views._ACILIS_BEKLE_SN
        try:
            import jarvis_bridge
            from core import body_views
            from body.pet_config import PORT
            if jarvis_bridge._window_controller is None:
                return
            import webbrowser
            # 6m: the one-time code, not the token, goes into the URL the browser sees (history, command line)
            body_views.resume_page(lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/pc?code={api_auth.mint_open_code()}"))
        except (ImportError, OSError, RuntimeError, AttributeError):
            _swallowed()
    threading.Thread(target=run, name="pc-page-resume", daemon=True).start()



# ---- One body, several views (core/body_views): which page shows her, who leads her small moves ----
_view_ids: dict = {}      # ws -> view id (only views that reported themselves)
_views_loop: dict = {"task": None}


async def _views_sync() -> None:
    """Apply the one-visible-body rule and tell each view whether it leads (picks idle fidgets / mood gestures)."""
    from core import body_views
    try:
        body_views.apply()
        lead = body_views.lead()
        from core import wardrobe
        wardrobe.tick()   # an outfit change no view confirmed in time is taken back
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()
        return
    for w, vid in list(_view_ids.items()):
        kind = body_views._S["views"].get(vid, {}).get("tur")
        try:
            await w.send_json({"type": "view_role", "lead": vid == lead or (lead is None and kind == "masaustu")})
        except (RuntimeError, OSError, WebSocketDisconnect):   # a dead socket is cleaned by its own handler
            _swallowed()


async def _views_tick() -> None:
    """Engineering heartbeat: forget silent views and undo a stale hide (fail open)."""
    while True:
        await asyncio.sleep(5.0)
        await _views_sync()


# The body's reason tokens for a movement that was NOT done (frontend `action_done.ok === false`) -> what she reads. Page
# text never goes into her prompt as sent: an unknown token reads as the generic line.
_ACTION_FAIL_TR = {
    "unknown_action": "beden bu hareketi tanımıyor", "no_clip": "hareketin klibi bulunamadı", "no_body": "beden hazır değildi",
    "error": "oynatırken hata oldu", "not_played": "klip oynamadı", "not_started": "klip başlamadı",
    "interrupted": "hareket yarıda kesildi", "weak": "hareket gözle görülür oynamadı", "failed": "hareket oynatılamadı",
}
_REASON_TOKEN = re.compile(r"[^A-Za-z0-9_.\- ]")


def _action_done(data: dict) -> bool:
    """The body's `action_done`: `{id, ok?, played_s?, aborted?, reason?}`. A message without `ok` (older pages) confirms like
    before. `ok === false` is a FAILURE: the ledger records it with the reason (her state then says she did NOT do it), and
    a gesture her motor memory had already taken as done is taken back out (`gesture.not_played`), so "you waved" is never
    said about a movement that did not play. Returns whether the ledger confirmed it."""
    aid = str(data.get("id") or "")
    failed = data.get("ok") is False
    reason = _REASON_TOKEN.sub("", str(data.get("reason") or ""))[:60].strip() or "failed"
    confirmed = False
    try:
        from core.mind import actions
        if failed:
            actions.fail(aid, _ACTION_FAIL_TR.get(reason, "hareket oynatılamadı"))
            try:
                from core.mind import gesture
                gesture.not_played(aid)
            except Exception:  # noqa: BLE001 — the memory take-back never changes the ledger entry
                _swallowed()
        else:
            confirmed = actions.confirm(aid)
    except Exception:  # noqa: BLE001 — a ledger fault must not take the socket loop down
        _swallowed()
    _phone_log.info(f"[AVATAR] aksiyon bitti: {aid} (doğrulandı={confirmed}" + (f", neden={reason})" if failed else ")"))
    return confirmed


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    # WebSocket'e CORS uygulanmaz: başka sitenin sayfası ws://127.0.0.1'e bağlanabilir. Kaynağı burada kes.
    if not (api_auth.host_ok(ws.headers.get("host")) and api_auth.browser_ok(ws.headers)):
        _phone_log.warning(f"[GÜVENLİK] yabancı kaynaklı WS reddedildi: origin={ws.headers.get('origin', '-')}")
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    ws_host = ws.client.host if ws.client else ""
    is_remote = not api_auth.is_local(ws_host)
    # 6l: `verified` = the session proves the token (Eray's words); `phone` = verified AND a peer address that is not one
    # of this PC's own. Only a phone session counts as "Eray's phone reachable" and receives an open question's digest;
    # a token-less LAN client, the PC's own browser on its LAN address or a local tool never do.
    verified = api_auth.verified(ws.headers.get(api_auth.HEADER), ws.query_params.get("token"))
    phone = verified and not api_auth.is_own_address(ws_host)
    if verified:
        _ws_verified.add(ws)
    if phone:
        remote_clients.add(ws)
    # Uzak istemci token'sızsa yalnız izleyebilir; komut/durdurma/ses kabul edilmez.
    trusted = api_auth.allowed(ws_host, ws.headers.get(api_auth.HEADER), ws.query_params.get("token"))
    try:
        await ws.send_json({"type": "state", "value": last_state["state"]})
        await ws.send_json({"type": "emotion", "value": last_state["emotion"]})
        try:
            await ws.send_json({"type": "lucy_state", **state_manager.get()})
        except Exception:
            _swallowed()
        try:
            from core import mic_switch
            if mic_switch.is_off() or mic_switch.device_state()["sorun"]:   # a page opened while the mic is off/deaf shows it at once
                await ws.send_json({"type": "mic", **mic_switch.page_state()})
        except Exception:  # noqa: BLE001 — a page without the mic state still opens
            _swallowed()
        try:
            from core import wardrobe   # a page that loaded an older outfit than the current one reloads itself
            await ws.send_json({"type": "outfit", **wardrobe.target_info()})
        except Exception:  # noqa: BLE001 — a page without the outfit message still opens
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
            if data.get("type") == "command" and not verified:
                # 6l: typed text is Eray's word only from a session that proves the token — also on this PC.
                _phone_log.warning("[GÜVENLİK] token'sız WS command reddedildi (yerel de olsa Eray'ın sözü sayılmaz)")
                continue
            if data.get("type") == "command":
                has_id = "id" in data
                cmd_id = data.get("id")
                if has_id and not _valid_command_id(cmd_id):
                    # Doğrulanmış ama bozuk kimlik: komutu işleme alma, ham değeri geri yansıtma.
                    try:
                        await ws.send_json({"type": "command_ack", "accepted": False, "reason": "invalid_id"})
                    except Exception:  # noqa: BLE001 — a dead socket is cleaned by its own handler
                        _swallowed()
                    continue

                def _apply_ws_command(text_in: str) -> dict:
                    if phone and text_in.strip():
                        # 6l: while a phone question is open, a typed chat message from his phone IS the answer to it
                        # (one understanding path with the card: "dur", "vazgeç", "ne için?" all work; approval only
                        # if it is understood as approval for THIS question).
                        from core.mind import pending as _pq
                        took, _why = _pq.submit_remote_open(text_in)
                        if took:
                            try:
                                from core import presence
                                presence.note_remote()
                            except (ImportError, AttributeError, RuntimeError, OSError, ValueError, TypeError):
                                _swallowed()
                            remember_chat("user", " ".join(text_in.split())[:600])
                            _phone_log.info("[TELEFON] sohbet metni açık telefon sorusunun cevabı sayıldı")
                            return {"accepted": True}
                    # 6m: "typed in Lucy's own window" = the page proved the per-process secret only that window holds.
                    # A browser page / driver / anything with just the API token cannot: its text is chat, never an
                    # approval.
                    qt = bool(verified and not phone and text_in.strip()) and local_session.proves(data.get("qt"))
                    if not _accept_command(text_in, "ws", remote=phone, qt=qt):
                        reason = "empty" if not text_in.strip() else "rejected"
                        return {"accepted": False, "reason": reason}
                    approval_note = bool(not qt and _pc_approval_open())
                    return {"accepted": True, "approval_note": approval_note}

                text_in = str(data.get("text", "") or "")
                if has_id:
                    outcome, fresh = _run_command_once(cmd_id, lambda: _apply_ws_command(text_in))
                    ack = {"type": "command_ack", "id": cmd_id, "accepted": bool(outcome.get("accepted"))}
                    if not ack["accepted"]:
                        ack["reason"] = outcome.get("reason") or "rejected"
                    try:
                        await ws.send_json(ack)
                    except Exception:  # noqa: BLE001
                        _swallowed()
                    if fresh and outcome.get("approval_note"):
                        try:   # tell him plainly instead of letting his answer vanish into the chat
                            await ws.send_json({"type": "approval_note", "text": APPROVAL_NOT_HERE})
                        except Exception:  # noqa: BLE001 — a dead socket is cleaned by its own handler
                            _swallowed()
                else:
                    outcome = _apply_ws_command(text_in)
                    if outcome.get("approval_note"):
                        try:   # tell him plainly instead of letting his answer vanish into the chat
                            await ws.send_json({"type": "approval_note", "text": APPROVAL_NOT_HERE})
                        except Exception:  # noqa: BLE001 — a dead socket is cleaned by its own handler
                            _swallowed()
            elif data.get("type") == "audio":
                # Telefon cevap sesini kendi hoparlöründe çalmak istiyor / istemiyor.
                if data.get("on"):
                    audio_clients.add(ws)
                else:
                    audio_clients.discard(ws)
                _phone_log.info(f"[TELEFON] ses {'açık' if data.get('on') else 'kapalı'} ({phone_audio_count()} telefon)")
            elif data.get("type") == "stop":
                _phone_log.info("[TELEFON] stop (barge-in)")
                if verified:
                    try:   # 6l: his stop on the phone ends an open phone question's wait at once
                        from core.mind import pending as _pq
                        _pq.cancel_remote()
                    except (ImportError, AttributeError, RuntimeError, OSError, ValueError, TypeError):
                        _swallowed()
                if callable(on_stop):
                    try:
                        on_stop()
                    except Exception as exc:
                        _phone_log.warning(f"[TELEFON] stop hatası: {exc}")
            elif data.get("type") == "ping":
                if ws in _view_ids:
                    from core import body_views
                    body_views.seen(_view_ids[ws])
                try:
                    await ws.send_json({"type": "pong"})
                except Exception:
                    break
            elif data.get("type") == "view":
                # A page drawing her avatar: what it is and whether she is on its screen now (Page Visibility).
                from core import body_views
                # Contract (core/body_views): only the PC page on THIS machine takes her body ("web"); every other
                # page, /mobile on this PC included, is a mirror of the desktop body ("telefon").
                kind = ("masaustu" if data.get("kind") == "masaustu" else "web" if data.get("kind") == "pc"
                        else "telefon") if not is_remote else "telefon"
                _view_ids.setdefault(ws, f"v{id(ws):x}")
                _ws_visible[ws] = bool(data.get("visible"))   # 6l: reachable only while his phone page is on screen
                body_views.report(_view_ids[ws], kind, bool(data.get("visible")))
                if _views_loop["task"] is None:
                    _views_loop["task"] = asyncio.get_running_loop().create_task(_views_tick())
                await _views_sync()
            elif data.get("type") == "outfit_state" and trusted:
                # A view says it loaded (or could not load) the outfit it was told to wear: the only proof of a change.
                from core import wardrobe
                await asyncio.to_thread(wardrobe.report, _view_ids.get(ws) or f"w{id(ws):x}",
                                        str(data.get("id") or ""), bool(data.get("ok")), str(data.get("err") or ""))
            elif data.get("type") == "body_fx" and ws in _view_ids:
                # The lead view picked a small move of hers (idle fidget / mood gesture): the other views mirror it.
                from core import body_views
                if _view_ids[ws] == body_views.lead() or (body_views.lead() is None and
                                                          body_views._S["views"].get(_view_ids[ws], {}).get("tur")
                                                          == "masaustu"):
                    msg = {"type": "body_fx", "url": str(data.get("url") or "")[:200],
                           "kind": str(data.get("kind") or "clip")[:20]}
                    for w in [c for c in _view_ids if c is not ws]:
                        try:
                            await w.send_json(msg)
                        except (RuntimeError, OSError, WebSocketDisconnect):
                            _swallowed()
            elif data.get("type") == "poke":
                _phone_log.info(f"[AVATAR] poke: {data.get('region')}")
                from perception import touch_gate
                if not touch_gate.check("poke", str(data.get("region") or "?"))[0]:
                    continue
                await _emit_interaction("poke", str(data.get("region") or "?"), 0.6, "ws")
            elif data.get("type") == "action_done":
                last_state["state"] = "idle"
                _action_done(data)
    finally:
        clients.discard(ws)
        audio_clients.discard(ws)
        remote_clients.discard(ws)
        _ws_verified.discard(ws)
        _ws_visible.pop(ws, None)
        vid = _view_ids.pop(ws, None)
        if vid:
            from core import body_views
            body_views.gone(vid)
            await _views_sync()
            await asyncio.sleep(3.0)   # past body_views' reload grace: fail open if nobody came back
            await _views_sync()
