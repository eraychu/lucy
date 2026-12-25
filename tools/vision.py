import base64
from core.jarvis_log import swallowed as _swallowed
import ctypes
from ctypes import wintypes
import io
import re
import sys
import threading
import time
import httpx
from PIL import Image, ImageDraw, ImageGrab

from config.settings import (
    GEMINI_API_KEY,
    GEMINI_VISION_MODEL,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OPENROUTER_VISION_MODEL,
)


VISION_PROMPT = """Sen bir Windows 11 bilgisayar ekranı ve GUI koordinat uzmanısın.
{monitor_summary}
Kullanıcının amacı/sorusu: {question}

KURALLAR:
1) Sadece sorulan öğeleri ve ana pencereleri madde madde yaz; boş alanları veya sıradan görev çubuğu ikonlarını tek tek sayma, aynı satırı asla tekrarlama.
2) Her öğenin hangi monitörde (`[MON 1]` / `[MON 2]`) olduğunu, üzerindeki önemli yazıyı ve cyan koordinat ızgarasına göre merkez noktasını `(X, Y)` olarak yaz (sol monitörde X negatiftir, ör: `(-540, 620)`).
3) Görmediğin hiçbir şeyi uydurma.
4) Ekranın bir köşesinde küçük bir pencerede duran kedi kulaklı anime kız 3D karakter, asistan Lucy'nin kendi avatarıdır; görürsen "Lucy'nin avatarı" diye adlandır.
5) Lucy'nin kendi pencereleri YALNIZ başlığı "Jarvis 3D", "Jarvis VRM" ya da "Lucy" olan pencerelerdir (run_jarvis3d süreci; görüntüde siyahla kapatılmış olabilir). Claude (masaüstü uygulaması, Claude Code terminali, claude.ai), ChatGPT, Gemini, Copilot gibi başka yapay zekâ uygulamalarının pencereleri Lucy değildir: onları "Lucy'nin penceresi" ya da "asistanın kendi arayüzü" diye anlatma; adlarıyla yaz (ör. "Claude masaüstü uygulaması")."""

_HTTP = httpx.Client(timeout=18.0)


def _usage_of(resp) -> dict:
    """Yanıttaki token kullanımı (OpenAI biçimi ya da Gemini `usageMetadata`) → {prompt_tokens, completion_tokens}."""
    try:
        data = resp.json()
    except (ValueError, AttributeError):
        return {}
    u = data.get("usage") if isinstance(data, dict) else None
    if isinstance(u, dict):
        return u
    g = data.get("usageMetadata") if isinstance(data, dict) else None
    if isinstance(g, dict):
        return {"prompt_tokens": int(g.get("promptTokenCount") or 0),
                "completion_tokens": int(g.get("candidatesTokenCount") or 0)}
    return {}


# A model / provider that answers "gone" (no credit, bad key, decommissioned, no such model) stays gone for this session:
# every look used to pay the same three or four failed round trips again (2026-11-29: OpenRouter's models 263 of 265
# calls failed, Groq's two 12 of 12). Only definitive answers count — a 429, a 5xx or a timeout is transient and
# is retried like before. Which model is primary is not decided here (`FAST_VISION_MODELS` and the callers' order).
_DEAD: dict[tuple[str, str], int] = {}   # (provider, model | "*") -> HTTP status that killed it
_DEAD_LOCK = threading.Lock()
_DEAD_PROVIDER_STATUS = frozenset({401, 402})     # the key / the credit: every model of that provider
_DEAD_MODEL_STATUS = frozenset({403, 404})        # this model is not served to us
_GONE_HINTS = ("decommission", "does not exist", "not found", "no endpoints found", "no longer supported")


def _is_dead(provider: str, model: str = "") -> bool:
    with _DEAD_LOCK:
        return (provider, "*") in _DEAD or (provider, str(model or "")) in _DEAD


def _note_dead(provider: str, model: str, status: int, body: str = "") -> None:
    if status in _DEAD_PROVIDER_STATUS:
        key = (provider, "*")
    elif status in _DEAD_MODEL_STATUS or (status == 400 and any(h in str(body).lower() for h in _GONE_HINTS)):
        key = (provider, str(model or ""))
    else:
        return
    with _DEAD_LOCK:
        first = key not in _DEAD
        _DEAD[key] = status
    if first:
        import logging

        logging.getLogger("vision").warning("vision: %s/%s answered HTTP %s - skipped for the rest of the session",
                                            key[0], key[1], status)


def reset_dead_for_tests() -> None:
    with _DEAD_LOCK:
        _DEAD.clear()


def _metered_post(provider: str, model: str, url: str, **kw):
    """Görme çağrısı: kaçak döngü sigortası + süre/başarı/token/tahmini maliyet ölçümü (P10, Dilim 0).

    Eskiden görme çağrıları model geçidini atladığı için hiç ölçülmüyordu; "tasarruf" kısıtlarının gerçek bedeli
    bilinmiyordu. Hata sınıfı çağıranın beklediği gibi yukarı çıkar (çağıranlar zaten yakalıyor).
    """
    from core import llm_gateway, metrics

    llm_gateway.fuse_check("vision")
    t0 = time.monotonic()
    resp = None
    try:
        resp = _HTTP.post(url, **kw)
        return resp
    finally:
        ok = resp is not None and getattr(resp, "status_code", 0) == 200
        if resp is not None and not ok:
            _note_dead(provider, model or "", int(getattr(resp, "status_code", 0) or 0), str(getattr(resp, "text", "") or "")[:300])
        # metrics.* ve _record_cost hatayı kendi içinde yutar; _usage_of da güvenli → ek try gerekmez.
        metrics.record_call(provider, "vision", time.monotonic() - t0, ok=ok, model=model or "")
        usage = _usage_of(resp) if ok else {}
        if usage:
            metrics.record_llm(provider, "vision", usage)
            llm_gateway._record_cost(provider, model or "", usage)
_CACHED_GEMINI_MODEL = None
_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)


def _clean_vlm_text(text: str) -> str:
    if not text:
        return ""
    return _THINK_RE.sub("", text).strip()


def _ensure_dpi_aware():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            _swallowed()


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def get_monitors():
    _ensure_dpi_aware()
    monitors = []
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            MonitorEnumProc = ctypes.WINFUNCTYPE(
                ctypes.c_int,
                wintypes.HMONITOR,
                wintypes.HDC,
                ctypes.POINTER(_RECT),
                wintypes.LPARAM,
            )

            def _cb(hmon, hdc, lprect, lparam):
                mi = _MONITORINFO()
                mi.cbSize = ctypes.sizeof(_MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    r = mi.rcMonitor
                    monitors.append({
                        "primary": bool(mi.dwFlags & 1),
                        "left": int(r.left),
                        "top": int(r.top),
                        "right": int(r.right),
                        "bottom": int(r.bottom),
                        "width": int(r.right - r.left),
                        "height": int(r.bottom - r.top),
                    })
                return 1

            user32.EnumDisplayMonitors(None, None, MonitorEnumProc(_cb), 0)
        except Exception:
            _swallowed()

    if not monitors:
        w, h = 1920, 1080
        if sys.platform == "win32":
            try:
                w = int(ctypes.windll.user32.GetSystemMetrics(0)) or 1920
                h = int(ctypes.windll.user32.GetSystemMetrics(1)) or 1080
            except Exception:
                _swallowed()
        monitors = [{"primary": True, "left": 0, "top": 0, "right": w, "bottom": h, "width": w, "height": h}]

    monitors.sort(key=lambda m: (not m["primary"], m["left"], m["top"]))
    for idx, m in enumerate(monitors, 1):
        m["index"] = idx
    return monitors


def normalize_to_screen_coords(norm_x: float, norm_y: float, monitor: int = 1) -> tuple[int, int]:
    """0-1000 normalize koordinatları seçili monitörün gerçek Windows masaüstü (X, Y) pikseline çevirir."""
    monitors = get_monitors()
    idx = max(1, min(int(monitor or 1), len(monitors))) - 1
    m = monitors[idx]
    nx = max(0.0, min(1000.0, float(norm_x)))
    ny = max(0.0, min(1000.0, float(norm_y)))
    real_x = int(round(m["left"] + (nx / 1000.0) * m["width"]))
    real_y = int(round(m["top"] + (ny / 1000.0) * m["height"]))
    return real_x, real_y


def _draw_grid_and_badges(img: Image.Image, origin_x: int, origin_y: int, span_w: int, span_h: int, visible_monitors,
                          max_w: int = 1920, quality: int = 85, max_b64: int = 0):
    """Grid + monitor badges on the shot, scaled to `max_w` FIRST so the labels are drawn at their final size and the
    picture is JPEG-encoded once (a second decode / resize / encode after drawing cost ~30 ms and shrank the labels).
    `max_b64` (0 = no cap): when the encoded text is longer, the JPEG quality is lowered stepwise (not the size) until it fits."""
    if img.width > max_w:
        new_h = max(1, int(img.height * max_w / img.width))
        img = img.resize((max_w, new_h), Image.Resampling.LANCZOS)

    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    iw, ih = base.size

    step = 200 if span_w <= 2200 else 300
    start_x = ((origin_x // step) + 1) * step
    for sx in range(start_x, origin_x + span_w, step):
        px = int((sx - origin_x) * iw / span_w)
        draw.line([(px, 0), (px, ih)], fill=(34, 211, 238, 95), width=1)
        draw.rectangle([(px + 2, 2), (px + 52, 18)], fill=(0, 10, 24, 200))
        draw.text((px + 5, 4), f"X:{sx}", fill=(165, 243, 252, 245))

    start_y = ((origin_y // step) + 1) * step
    for sy in range(start_y, origin_y + span_h, step):
        py = int((sy - origin_y) * ih / span_h)
        draw.line([(0, py), (iw, py)], fill=(34, 211, 238, 95), width=1)
        draw.rectangle([(2, py + 2), (52, py + 18)], fill=(0, 10, 24, 200))
        draw.text((5, py + 4), f"Y:{sy}", fill=(165, 243, 252, 245))

    for m in visible_monitors:
        mx = int((m["left"] - origin_x) * iw / span_w)
        my = int((m["top"] - origin_y) * ih / span_h)
        mw = int(m["width"] * iw / span_w)
        mh = int(m["height"] * ih / span_h)
        if len(visible_monitors) > 1:
            draw.rectangle([(mx + 1, my + 1), (mx + mw - 2, my + mh - 2)], outline=(34, 211, 238, 160), width=2)
        badge = f"MON {m['index']}" + (" (ANA)" if m["primary"] else "")
        draw.rectangle([(mx + 56, my + 4), (mx + 165, my + 24)], fill=(14, 116, 144, 225))
        draw.text((mx + 62, my + 8), badge, fill=(255, 255, 255, 255))

    merged = Image.alpha_composite(base, overlay).convert("RGB")
    q = int(quality)
    while True:
        out = io.BytesIO()
        merged.save(out, format="JPEG", quality=q)
        b64 = base64.b64encode(out.getvalue()).decode("ascii")
        if not max_b64 or len(b64) <= max_b64 or q <= 30:
            return b64, "image/jpeg"
        q -= 10


def _overlay_coordinate_grid(base64_data: str):
    raw = base64.b64decode(base64_data)
    img = Image.open(io.BytesIO(raw))
    monitors = get_monitors()
    m1 = monitors[0]
    b64, mime = _draw_grid_and_badges(img, m1["left"], m1["top"], m1["width"], m1["height"], [m1])
    return b64, mime, img.width, img.height, m1["width"], m1["height"]


def _analyze_with_openrouter(base64_data: str, mime_type: str, prompt_text: str, model: str | None = None):
    if not OPENROUTER_API_KEY or _is_dead("openrouter", model or OPENROUTER_VISION_MODEL):
        return None
    url = f"{OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://jarvis.local",
        "X-Title": "JARVIS-Lucy",
    }
    payload = {
        "model": model or OPENROUTER_VISION_MODEL,
        "temperature": 0.1,
        "frequency_penalty": 0.35,
        "max_tokens": 1400,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt_text},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_data}"}},
            ],
        }],
    }
    for attempt in range(1):
        try:
            resp = _metered_post("openrouter", payload["model"], url, headers=headers, json=payload, timeout=12.0)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(0.5)
                continue
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices") or []
                if choices:
                    raw_msg = (choices[0].get("message") or {}).get("content") or ""
                    clean = _clean_vlm_text(raw_msg)
                    if clean:
                        return clean
            break
        except Exception:
            if attempt == 0:
                time.sleep(0.3)
                continue
            break
    return None


# Hızlı şerit (canlı izleme): 512 px + 32 token -> ~1,45 sn, kare başı ~0,00007 $.
# Sıra (15.11.2026 ölçümü): Qwen3-VL-8B 1,47 sn / 166 giriş tokenı (en ucuz-hızlı),
# Gemini Flash-Lite 1,53 sn ama 1110 giriş tokenı (4-5 kat pahalı), Qwen3-VL-30B 1,3-5,0 sn.
# Her modelin gecikmesi öğrenilir (`_fast_stats`), yavaşlayan model geriye düşer.
from core import config as _config  # noqa: E402

FAST_VISION_MODELS = (
    _config.get("vision.fast_model"),
    "google/gemini-3.5-flash-lite",
    "qwen/qwen3-vl-30b-a3b-instruct",
)

_fast_stats: dict[str, dict] = {}
_fast_lock = threading.Lock()


def _rank_fast_models() -> list[str]:
    """Hızlı modelleri ölçülen gecikmeye göre sıralar (yavaş/hatalı model geriye)."""
    models = [m for m in FAST_VISION_MODELS if m and not _is_dead("openrouter", m)]
    try:
        from core import preferences
        pref = (preferences.get("watch.vision_model", "") or "").strip()
        if pref and not _is_dead("openrouter", pref):
            models = [pref] + [m for m in models if m != pref]
    except Exception:
        _swallowed()
    with _fast_lock:
        def score(m):
            s = _fast_stats.get(m) or {}
            return float(s.get("fail", 0)) * 1000.0 + float(s.get("ms", 1900.0))
        return sorted(models, key=score)


def _note_fast(model: str, ms: float | None = None, failed: bool = False):
    with _fast_lock:
        s = _fast_stats.setdefault(model, {"ms": 1900.0, "fail": 0})
        if ms is not None:
            s["ms"] = round(float(s["ms"]) * 0.5 + float(ms) * 0.5, 1)
        s["fail"] = min(5, int(s["fail"]) + 1) if failed else max(0, int(s["fail"]) - 1)


def _openrouter_vision(model: str, base64_data: str, mime_type: str, prompt_text: str,
                       max_tokens: int = 40, timeout: float = 8.0):
    """Tek modelle OpenRouter vision çağrısı; başarısızsa None."""
    if not OPENROUTER_API_KEY or not model or _is_dead("openrouter", model):
        return None
    try:
        resp = _metered_post(
            "openrouter", model,
            f"{OPENROUTER_BASE_URL.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://jarvis.local",
                "X-Title": "JARVIS-Lucy",
            },
            json={
                "model": model,
                "temperature": 0.1,
                "max_tokens": max_tokens,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url",
                         "image_url": {"url": f"data:{mime_type};base64,{base64_data}"}},
                    ],
                }],
            },
            timeout=timeout,
        )
    except Exception:
        _swallowed()
        return None
    if resp.status_code != 200:
        return None
    choices = (resp.json().get("choices") or [])
    if not choices:
        return None
    text = _clean_vlm_text((choices[0].get("message") or {}).get("content") or "")
    return text or None


def _look_with_claude(base64_data: str, mime_type: str, prompt: str, max_tokens: int):
    """A look through the gateway's `vision` purpose (the brain, ADR-046): what she knows about the screen is a protected
    fact every turn, so it comes from her own brain's class, not from a weak model (audit 2026-12-13, D3). Returns the
    text; None when Claude is not the brain / has no key / the call failed (the caller then uses the outage route);
    "" when a fuse or the network says no call should be made at all (a fallback model must not dodge the fuse)."""
    from core import llm_gateway, model_policy

    if not model_policy.brain_sees():
        return None
    try:
        resp = llm_gateway.create("vision", max_tokens=int(max_tokens), messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_data}"}},
            ],
        }])
        return _clean_vlm_text(resp.choices[0].message.content or "") or None
    except (llm_gateway.RunawayLoop, llm_gateway.Offline):
        return ""
    except Exception:  # noqa: BLE001 — any provider/SDK error: the outage route below takes over
        _swallowed()
        return None


def analyze_frame_fast(base64_data: str, question: str = "", mime_type: str = "image/jpeg",
                       max_tokens: int = 32) -> str:
    """Event-driven look at one frame (no grid). The answer comes from the brain via the gateway `vision` purpose; the
    cheap Flash-Lite / OpenRouter route below is ONLY the outage route (no Claude key, brain fallback, a failed call).
    Callers send >= 1280 px so small UI text stays readable. Error -> ""."""
    if not base64_data:
        return ""
    prompt = (question or "Tek cümlede ekranda ne olduğunu söyle; önemli yazıları aktar.").strip()
    claude_text = _look_with_claude(base64_data, mime_type, prompt, max_tokens)
    if claude_text is not None:
        return claude_text
    # First choice = the route that really answers (slice 6d, measured 2026-11-29: the Gemini key's Flash-Lite 346 of 365
    # ok, ~2 s; the three OpenRouter models 2 of 795 — no credits, HTTP 402 — and the old order tried them first and, for
    # a small caption, never fell back to Gemini at all, so most looks failed). OpenRouter stays as the fallback.
    if GEMINI_API_KEY and not _is_dead("gemini"):
        t0 = time.monotonic()
        try:
            text = _send_vision_request(base64_data, mime_type, prompt, gemini_api_key=GEMINI_API_KEY,
                                        model="gemini-3.5-flash-lite")
        except Exception:  # noqa: BLE001 — a failed look falls through to the fallback route
            _swallowed()
            text = ""
        text = "" if str(text or "").startswith("EKRAN ANALİZ HATASI") else str(text or "")
        if text:
            _note_fast("gemini-3.5-flash-lite", ms=(time.monotonic() - t0) * 1000.0)
            return text
    for model in _rank_fast_models():
        t0 = time.monotonic()
        text = _openrouter_vision(model, base64_data, mime_type, prompt, max_tokens=int(max_tokens),
                                  timeout=5.0 if max_tokens <= 32 else 8.0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        if text:
            _note_fast(model, ms=elapsed_ms)
            return text
        _note_fast(model, ms=elapsed_ms, failed=True)
    return ""


def _pick_flash_model(api_key: str):
    global _CACHED_GEMINI_MODEL
    if _CACHED_GEMINI_MODEL:
        return _CACHED_GEMINI_MODEL
    try:
        resp = _HTTP.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": api_key},
            timeout=6.0,
        )
        if resp.status_code != 200:
            return None
        models = resp.json().get("models", [])
        candidates = [
            m.get("name", "").replace("models/", "")
            for m in models
            if "generateContent" in (m.get("supportedGenerationMethods") or [])
            and "flash" in m.get("name", "").lower()
        ]
        for preferred in (
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-2.0-flash-lite",
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
        ):
            if preferred in candidates:
                _CACHED_GEMINI_MODEL = preferred
                return preferred
        if candidates:
            _CACHED_GEMINI_MODEL = candidates[0]
            return candidates[0]
    except Exception:
        _swallowed()
    return None


def _analyze_with_claude(base64_data: str, mime_type: str, prompt_text: str):
    """Claude beyni (`llm.brain_model` Claude + anahtar): görme amacı ağ geçidinden (rol zinciri `vision`).

    DeepSeek beyninde ya da anahtar yokken hiç denenmez (None). Hata ya da boş cevap → None; çağıran bugünkü yola
    (OpenRouter/Gemini/Groq) düşer.
    """
    from core import llm_gateway, model_policy

    if not model_policy.brain_sees():
        return None
    try:
        resp = llm_gateway.create("vision", max_tokens=1400, messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt_text},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_data}"}},
            ],
        }])
        return _clean_vlm_text(resp.choices[0].message.content or "") or None
    except Exception:  # noqa: BLE001 — zincirdeki her sağlayıcı hatası (SDK/HTTP/sigorta) → bugünkü yol
        _swallowed()
        return None


def _send_vision_request(send_b64: str, send_mime: str, prompt_text: str, gemini_api_key=None, model=None,
                         openrouter_model=None):
    # 0. Claude beyni: ilk deneme ağ geçidinden (hata/boş → aşağıdaki bugünkü yol aynen). Bu deneme hızlı OpenRouter
    #    modelini (`openrouter_model`) yok sayar; o yalnız aşağıdaki OpenRouter adımında kullanılır.
    if model is None and gemini_api_key is None:
        claude_res = _analyze_with_claude(send_b64, send_mime, prompt_text)
        if claude_res:
            return claude_res

    # 1. OpenRouter: basit ekran sorularında hızlı 8B, detay/koordinatta ağır model.
    if model is None and gemini_api_key is None:
        or_res = _analyze_with_openrouter(send_b64, send_mime, prompt_text, model=openrouter_model)
        if or_res:
            return or_res

    # 2. Yedek Motor: Google Gemini Vision
    api_key = gemini_api_key or GEMINI_API_KEY
    if api_key:
        model_name = model or _CACHED_GEMINI_MODEL or GEMINI_VISION_MODEL
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt_text},
                    {"inline_data": {"mime_type": send_mime, "data": send_b64}},
                ]
            }],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2048},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

        for attempt in range(1):
            try:
                resp = _metered_post("gemini", model_name, url, headers=headers, json=payload, timeout=12.0)

                if resp.status_code == 404 and model is None:
                    fallback = _pick_flash_model(api_key)
                    if fallback and fallback != model_name:
                        return _send_vision_request(send_b64, send_mime, prompt_text, gemini_api_key=api_key, model=fallback)

                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(0.6)
                    continue

                if resp.status_code == 200:
                    candidates = resp.json().get("candidates") or []
                    if candidates:
                        parts = (candidates[0].get("content") or {}).get("parts") or []
                        text = _clean_vlm_text("\n".join(p.get("text", "") for p in parts if p.get("text")))
                        if text:
                            return text
                break
            except Exception:
                if attempt == 0:
                    fallback = _pick_flash_model(api_key)
                    if fallback and fallback != model_name:
                        model_name = fallback
                        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                        continue
                break

    # (Groq vision was the last fallback; both of its models are gone on Groq's side - 404 / 400 "decommissioned",
    # 2026-12-08 11:29 - so a look that reaches this point has no working description route left.)
    return "EKRAN ANALİZ HATASI: Görsel analiz servislerine şu an ulaşılamadı."


def analyze_image_base64(
    base64_data,
    mime_type="image/png",
    question="",
    gemini_api_key=None,
    model=None,
    with_grid=True,
):
    if not base64_data:
        return "EKRAN ANALİZ HATASI: Boş görüntü verisi geldi."

    send_b64 = base64_data
    send_mime = mime_type
    monitors = get_monitors()
    m1 = monitors[0]

    if with_grid:
        try:
            send_b64, send_mime, _, _, _, _ = _overlay_coordinate_grid(base64_data)
        except Exception:
            _swallowed()

    prompt_text = VISION_PROMPT.format(
        monitor_summary=f"Monitör 1: {m1['width']}x{m1['height']} ({m1['left']},{m1['top']}..{m1['right']},{m1['bottom']})",
        question=(question or "Ekranda ne olduğunu, yazıları ve önemli öğelerin (X, Y) koordinatlarını aktar.").strip(),
    )
    return _send_vision_request(send_b64, send_mime, prompt_text, gemini_api_key=gemini_api_key, model=model)


def _monitor_label(m, monitors=None):
    """Facts of one monitor from the real layout (nothing hard-coded): primary or side, where it sits relative to the
    primary, orientation, size."""
    monitors = monitors or get_monitors()
    parts = ["ana" if m["primary"] else "yan"]
    prim = next((x for x in monitors if x["primary"]), None)
    if prim is not None and m is not prim and m.get("index") != prim.get("index"):
        dx = (m["left"] + m["right"]) / 2 - (prim["left"] + prim["right"]) / 2
        dy = (m["top"] + m["bottom"]) / 2 - (prim["top"] + prim["bottom"]) / 2
        if abs(dx) >= abs(dy):
            parts.append("ana monitörün solunda" if dx < 0 else "ana monitörün sağında")
        else:
            parts.append("ana monitörün üstünde" if dy < 0 else "ana monitörün altında")
    parts.append("dikey" if m["height"] > m["width"] else "yatay")
    parts.append(f"{m['width']}x{m['height']}")
    return ", ".join(parts)


def _home_monitor() -> int:
    """Eray's standing request `desk.home_monitor` (0 = none): the monitor he asked Lucy to mostly use."""
    try:
        from core import config

        return max(0, int(config.get("desk.home_monitor") or 0))
    except Exception:  # noqa: BLE001 — a missing setting never breaks a look
        return 0


def _monitor_line(m, monitors, shown=()):
    tag = " [BU GÖRÜNTÜDE]" if m["index"] in shown else ""
    if m["index"] == _home_monitor():   # his request, stated as his; where she works stays her call (ADR-073)
        tag += " [Eray kendi işlerinde çoğunlukla bu monitörü kullanmanı istedi]"
    return f"MON {m['index']} ({_monitor_label(m, monitors)}): ({m['left']},{m['top']})..({m['right']},{m['bottom']}){tag}"


def monitor_facts(monitors, target_mons, monitor_given=True):
    """The look's header as facts: ALL monitors that exist (index, role, position, orientation, size, desktop rectangle),
    which one(s) this picture shows, and how another one is seen. -> (text of all monitors, note on the rest or "")."""
    shown = [m["index"] for m in target_mons]
    desc = " | ".join(_monitor_line(m, monitors, shown) for m in monitors)
    others = [m["index"] for m in monitors if m["index"] not in shown]
    if not others:
        return desc, ""
    shown_txt = ", ".join(f"MON {i}" for i in shown)
    note = f"Bu görüntüde yalnız {shown_txt} var; " + ", ".join(f"MON {i}" for i in others) + " bu görüntüde YOK. "
    note += "Başka bir monitörü görmek için aynı aracı monitor=<numara> ile çağır (" + ", ".join(
        f"monitor={i}" for i in others) + ")."
    if not monitor_given:
        note += " monitor verilmediğinde öndeki pencerenin monitörü alınır (o bilinmiyorsa ana monitör)."
    return desc, note


def _foreground_rect():
    """Desktop rectangle (l, t, r, b) of the front window, or None when there is none / it is one of Lucy's own windows."""
    if sys.platform != "win32":
        return None
    try:
        # A private user32 (12-13): the shared `windll.user32.GetWindowRect` had its argtypes set by another module to a
        # different RECT type, so every call raised ArgumentError and the look fell back to the primary monitor.
        user32 = ctypes.WinDLL("user32")
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd:
            return None
        try:
            from body import pet_windows

            if hwnd in {int(h) for h in (pet_windows.get_own_hwnds() or ())}:
                return None
        except (ImportError, AttributeError, OSError, ValueError, TypeError):
            _swallowed()
        r = _RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
            return None
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except (AttributeError, OSError, ValueError, TypeError, ctypes.ArgumentError):
        _swallowed()
        return None


def monitor_of_rect(rect, monitors) -> int:
    """Index of the monitor a window rectangle overlaps most; 0 = no overlap / no rectangle."""
    if not rect:
        return 0
    best, best_area = 0, 0
    for m in monitors:
        w = min(rect[2], m["right"]) - max(rect[0], m["left"])
        h = min(rect[3], m["bottom"]) - max(rect[1], m["top"])
        if w > 0 and h > 0 and w * h > best_area:
            best, best_area = m["index"], w * h
    return best


def default_monitor(monitors) -> int:
    """`monitor=0` (not given): the monitor that holds the front window, else the primary one. Why not all monitors in one
    picture: a combined shot is scaled to the model's size tier (standard tier: about half its natural size, high tier:
    about four fifths, plus black space between monitors of different heights) and small text stops being readable;
    one monitor at its own size stays legible, and the look's header tells which other monitors exist and that a
    second look with `monitor=<n>` shows them."""
    if len(monitors) == 1:
        return monitors[0]["index"]
    idx = monitor_of_rect(_foreground_rect(), monitors)
    return idx or next((m["index"] for m in monitors if m["primary"]), monitors[0]["index"])


_SCREEN_DETAIL_RE = re.compile(
    r"(tıkla|tikla|koordinat|oku|hata|buton|link|detay|kaydır|kaydir|form|yaz\s+alan)",
    re.I,
)
_FAST_SCREEN_MODEL = _config.get("vision.screen_model")


def _screen_vision_model(question: str):
    """Basit 'ekranda ne var' için 8B; koordinat/okuma/detay için ağır model."""
    if _SCREEN_DETAIL_RE.search(question or ""):
        return None
    return _FAST_SCREEN_MODEL


def _mask_own_windows_on_shot(shot, ox: int, oy: int) -> None:
    """Lucy/Jarvis pencerelerini ekran görüntüsünde siyahla kapat (kendi bedenini sahne sanmasın)."""
    try:
        from body import pet_windows
        own = pet_windows.get_own_hwnds()
        if not own:
            return
        draw = ImageDraw.Draw(shot)
        for hwnd in own:
            r = pet_windows.get_window_rect(int(hwnd))
            if r is None:
                continue
            box = [int(r.left) - int(ox), int(r.top) - int(oy),
                   int(r.right) - int(ox), int(r.bottom) - int(oy)]
            if box[2] > 0 and box[3] > 0 and box[0] < shot.width and box[1] < shot.height:
                draw.rectangle([max(0, box[0]), max(0, box[1]),
                                min(shot.width, box[2]), min(shot.height, box[3])],
                               fill=(0, 0, 0))
    except Exception:
        _swallowed()


def _foreground_capture_exclusion() -> bool | None:
    """Öndeki pencerenin yakalama dışlaması (core.hands.screen.Env): True = kendi penceresi yakalamadan gizli,
    False = ekran kanıtı güvenli, None = durum okunamadı (import/Win32 hatası dahil; fail-closed)."""
    try:
        from core.hands.screen import Env

        excluded = Env().foreground_capture_exclusion()
        if excluded is False:
            return False
        return True if excluded is True else None
    except Exception:  # noqa: BLE001 — ölçülemeyen kapı belirsizdir, güvenli sayılmaz
        _swallowed()
        return None


def _grab_screen(question="", monitor=0):
    """Capture ONE monitor: the `monitor` argument of the tool (1.. = index in the look's header), 0 = `default_monitor`.
    The words of the question never pick the monitor (ADR-043; `question` stays in the signature for the callers only).
    An index that does not exist is a stated error, not another monitor. Returns (shot, ox, oy, span_w, span_h,
    target_mons), or an error text (str) the callers hand back as the result."""
    monitors = get_monitors()
    try:
        mon_idx = int(monitor or 0)
    except (TypeError, ValueError):
        mon_idx = 0
    if mon_idx == 0:
        mon_idx = default_monitor(monitors)
    if not 1 <= mon_idx <= len(monitors):
        desc, _ = monitor_facts(monitors, [])
        return f"EKRAN YAKALAMA HATASI: monitor={mon_idx} diye bir monitör yok. Var olan monitörler: {desc}"
    target_mons = [monitors[mon_idx - 1]]
    ox, oy = target_mons[0]["left"], target_mons[0]["top"]
    span_w, span_h = target_mons[0]["width"], target_mons[0]["height"]
    bbox = (ox, oy, ox + span_w, oy + span_h)

    excluded = _foreground_capture_exclusion()
    if excluded is True:
        return ("EKRAN YAKALAMA HATASI: öndeki Lucy penceresi yakalamadan gizli olduğu için arkadaki uygulama "
                "pikselleri hedef görüntüsü sayılamaz; ekran kanıtı reddedildi.")
    if excluded is None:
        return ("EKRAN YAKALAMA HATASI: öndeki pencerenin yakalama durumu doğrulanamadığı için ekran kanıtı "
                "reddedildi.")

    try:
        # `all_screens=True` captures the whole virtual desktop and crops (~30 ms more); the primary monitor sits at
        # (0, 0), so a look that stays inside it needs no more than the primary display.
        shot = ImageGrab.grab(bbox=bbox, all_screens=not (bbox[0] >= 0 and bbox[1] >= 0 and target_mons[0]["primary"]))
    except Exception as exc:
        # Yedek 1: mss ile yakala (ImageGrab erişimi reddedildiğinde çoğu zaman çalışır).
        shot = None
        try:
            import mss
            from PIL import Image as _Image

            with mss.mss() as _sct:
                raw = _sct.grab({"left": ox, "top": oy, "width": span_w, "height": span_h})
                shot = _Image.frombytes("RGB", raw.size, raw.rgb)
        except Exception:
            shot = None
        if shot is None:
            # Yedek 2: video izlenirken son kare özeti varsa "göremedim" yerine onu aktar.
            try:
                from tools.video import last_frame_desc
                fb = last_frame_desc()
            except Exception:
                fb = ""
            hint = ""
            if "0x80070005" in str(exc) or "Access is denied" in str(exc) or "erişim" in str(exc).lower():
                hint = " (ekran kilitli veya UAC güvenli masaüstü olabilir)"
            if fb:
                return f"CANLI YAKALAMA BAŞARISIZ ({exc}){hint}. Son izlenen sahne: {fb}"
            return f"EKRAN YAKALAMA HATASI: {exc}{hint}"
    return shot, ox, oy, span_w, span_h, target_mons


def capture_and_analyze_screen(question="", monitor=0):
    grabbed = _grab_screen(question, monitor)
    if isinstance(grabbed, str):
        return grabbed
    shot, ox, oy, span_w, span_h, target_mons = grabbed
    _mask_own_windows_on_shot(shot, ox, oy)
    fast_screen_model = _screen_vision_model(question)
    # The quick model gets one monitor at 1280 px; a collage of several keeps 1920 so its text stays readable.
    send_b64, send_mime = _draw_grid_and_badges(shot, ox, oy, span_w, span_h, target_mons,
                                                max_w=1280 if fast_screen_model and len(target_mons) == 1 else 1920)
    monitors = get_monitors()
    mon_desc = " | ".join(_monitor_line(m, monitors, [t["index"] for t in target_mons]) for m in target_mons)
    prompt_text = VISION_PROMPT.format(
        monitor_summary=f"Aktif Monitörler -> {mon_desc}",
        question=(question or "Tüm monitörlerde ne olduğunu, pencereleri, yazıları ve tıklanacak öğelerin (X, Y) koordinatlarını aktar.").strip(),
    )
    analysis = _send_vision_request(send_b64, send_mime, prompt_text, openrouter_model=fast_screen_model)
    if fast_screen_model and str(analysis).startswith(("EKRAN ANALİZ HATASI", "EKRAN YAKALAMA HATASI")):
        # Claude beyninde Claude burada yeniden denenir; buraya yalnız her yol (Claude dahil) düştüyse gelinir.
        analysis = _send_vision_request(send_b64, send_mime, prompt_text, openrouter_model=None)
    if str(analysis).startswith(("EKRAN ANALİZ HATASI", "EKRAN YAKALAMA HATASI")):
        # VLM servisi cevap veremedi ama video izlerken kare özetimiz olabilir.
        try:
            from tools.video import last_frame_desc
            fb = last_frame_desc()
        except Exception:
            fb = ""
        if fb:
            analysis = f"{analysis}\n[Video izlerken son görülen sahne: {fb}]"
    all_desc, note = monitor_facts(monitors, target_mons, monitor_given=bool(monitor))
    return f"[MONİTÖRLER: {all_desc}]\n" + (f"{note}\n" if note else "") + f"{analysis}"

_OCR_MAX_SIDE = 9000      # px: below the Windows OCR engine's own limit (10000 per side)
_OCR_WAIT_SEC = 8.0       # engineering: longest wait for the local OCR of one look (past it the look counts as unread)
_OCR_ERRORS = (ImportError, OSError, RuntimeError, ValueError, TypeError, AttributeError)
_EYES_MAX_B64 = 3_500_000   # chars: encoded size cap of the picture the brain gets (the API's per-image limit is 5 MB; assumed)


_HUNG_OCR = None   # the OCR worker thread that outlived `_OCR_WAIT_SEC` (a daemon thread cannot be killed); None = none known


def _hung_ocr():
    """The stuck OCR worker if it is still alive, else None (and the latch is released: the next look tries OCR again)."""
    global _HUNG_OCR
    if _HUNG_OCR is not None and not _HUNG_OCR.is_alive():
        _HUNG_OCR = None
    return _HUNG_OCR


class _ScreenOcr:
    """Local Windows OCR (no model, no network; the engine `tools/doc_pdf.py` uses) of ONE shot, in its own thread
    (WinRT wants its own apartment) while the caller scales, draws the grid and encodes. `result()` -> the text found
    ("" = the engine ran and found none) or None = could not be read (no WinRT/OCR pack, an error, too slow). After one
    timeout the stuck worker is remembered (`_HUNG_OCR`): while it lives, later looks start no new thread and copy no
    picture, and read as None (unread, opaque); once it has ended the next look reads normally again."""

    def __init__(self, img):
        self._text = None
        self._img = None
        if _hung_ocr() is not None:   # an earlier look's OCR is still stuck: no second thread, no second full-size copy
            self._t = None            # (`result()` -> None: this look counts as unread = opaque, fail closed)
            return
        self._img = img.convert("RGB") if img.mode != "RGB" else img.copy()   # the caller draws on / resizes its own
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        try:
            import asyncio

            from tools import screen_text

            im = self._img
            if max(im.size) > _OCR_MAX_SIDE:
                k = _OCR_MAX_SIDE / max(im.size)
                im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "PNG", compress_level=1)   # speed over size: the bytes only go to the local engine
            res, _tag = asyncio.run(screen_text._ocr_async(buf.getvalue(), ""))
            if res is not None:
                self._text = "\n".join(str(ln.text) for ln in res.lines)
        except _OCR_ERRORS:
            _swallowed()
        finally:
            self._img = None

    def result(self):
        global _HUNG_OCR
        if self._t is None:
            return None
        self._t.join(_OCR_WAIT_SEC)
        if self._t.is_alive():
            if _HUNG_OCR is None:   # first time only: visible once, not once per look
                from core.jarvis_log import get_logger

                get_logger("vision").warning("yerel ekran OCR'ı %.0f sn içinde bitmedi; çalışan iş bitene kadar sonraki "
                                             "bakışlar OCR'sız (okunamayan = opak) sayılır", _OCR_WAIT_SEC)
            _HUNG_OCR = self._t   # latch: later looks skip OCR until this worker has ended
            return None
        return self._text


def screen_fingerprint(img) -> str:
    """Short perceptual fingerprint of a shot (average hash of an 8x8 greyscale thumbnail), spelled in letters a-p in four
    groups ("kcal-pfod-bbao-ielm"): digits / long hex runs would be masked away by `core/loop_fuse.mask`, which would make
    a changed screen look identical to the loop fuse. Same screen -> same text; a changed screen -> a different one."""
    px = list(img.convert("L").resize((8, 8), Image.Resampling.BOX).getdata())
    avg = sum(px) / len(px)
    bits = 0
    for p in px:
        bits = (bits << 1) | (1 if p >= avg else 0)
    letters = "".join(chr(97 + ((bits >> (4 * i)) & 0xF)) for i in range(15, -1, -1))
    return "-".join(letters[i:i + 4] for i in range(0, 16, 4))


def capture_for_eyes(question="", monitor=0, model=""):
    """A look for a brain that takes images: the picture itself, sized for `model` (core/turn/eyes.py), with the same
    coordinate grid and monitor badges as the description path (clicks use those coordinates), Lucy's own windows masked.
    No second model is called. Returns {"monitors": ALL monitors as facts, "shown": [indices of the monitor(s) this
    picture shows], "others": [indices of the monitors it does not show], "monitor_given": bool, "b64", "mime", "size": (w, h), "error": text, "ocr", "fp"}; `error`
    is set (and there is no picture) when the capture failed. `ocr`: the text of the SAME shot read locally (unscaled,
    before the grid is drawn) so the derivation check can trace what the picture shows (None = could not be read);
    `fp`: perceptual fingerprint of the shot (`screen_fingerprint`)."""
    grabbed = _grab_screen(question, monitor)
    if isinstance(grabbed, str):
        return {"error": grabbed, "monitors": "", "b64": "", "mime": "", "size": (0, 0), "ocr": None, "fp": ""}
    shot, ox, oy, span_w, span_h, target_mons = grabbed
    _mask_own_windows_on_shot(shot, ox, oy)
    from core.turn import eyes

    ocr = _ScreenOcr(shot)   # runs beside the scaling / drawing / encoding below
    fp = screen_fingerprint(shot)
    size = eyes.fit_size(shot.width, shot.height, model)
    if size != shot.size:   # resized BEFORE the grid so the labels are drawn at their final size
        shot = shot.resize(size, Image.Resampling.LANCZOS)
    b64, mime = _draw_grid_and_badges(shot, ox, oy, span_w, span_h, target_mons, max_w=shot.width, quality=90,
                                      max_b64=_EYES_MAX_B64)
    monitors = get_monitors()
    all_desc, _note = monitor_facts(monitors, target_mons, monitor_given=bool(monitor))
    shown = [m["index"] for m in target_mons]
    return {"error": "", "monitors": all_desc, "shown": shown, "others": [m["index"] for m in monitors if m["index"] not in shown],
            "monitor_given": bool(monitor), "b64": b64, "mime": mime, "size": size, "ocr": ocr.result(), "fp": fp}
