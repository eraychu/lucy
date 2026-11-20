import base64
from core.jarvis_log import swallowed as _swallowed
import ctypes
from ctypes import wintypes
import io
import os
import re
import sys
import threading
import time
import httpx
from PIL import Image, ImageDraw, ImageGrab

from config.settings import (
    GEMINI_API_KEY,
    GEMINI_VISION_MODEL,
    GROQ_API_KEY,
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


def _draw_grid_and_badges(img: Image.Image, origin_x: int, origin_y: int, span_w: int, span_h: int, visible_monitors):
    max_w = 1920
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
    out = io.BytesIO()
    merged.save(out, format="JPEG", quality=85)
    return base64.b64encode(out.getvalue()).decode("ascii"), "image/jpeg"


def _overlay_coordinate_grid(base64_data: str):
    raw = base64.b64decode(base64_data)
    img = Image.open(io.BytesIO(raw))
    monitors = get_monitors()
    m1 = monitors[0]
    b64, mime = _draw_grid_and_badges(img, m1["left"], m1["top"], m1["width"], m1["height"], [m1])
    return b64, mime, img.width, img.height, m1["width"], m1["height"]


def _analyze_with_openrouter(base64_data: str, mime_type: str, prompt_text: str, model: str | None = None):
    if not OPENROUTER_API_KEY:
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
    models = [m for m in FAST_VISION_MODELS if m]
    try:
        from core import preferences
        pref = (preferences.get("watch.vision_model", "") or "").strip()
        if pref:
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
    if not OPENROUTER_API_KEY or not model:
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


def analyze_frame_fast(base64_data: str, question: str = "", mime_type: str = "image/jpeg",
                       max_tokens: int = 32) -> str:
    """İzleme için hızlı/ucuz sahne analizi (ızgara yok, ~1,9 sn). Hata → ""."""
    if not base64_data:
        return ""
    prompt = (question or "Tek cümlede ekranda ne olduğunu söyle; önemli yazıları aktar.").strip()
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


def _analyze_with_groq_vision(base64_data: str, mime_type: str, prompt_text: str):
    if not GROQ_API_KEY:
        return None
    for model_id in ("meta-llama/llama-4-scout-17b-16e-instruct", "llama-3.2-11b-vision-preview"):
        try:
            resp = _metered_post(
                "groq", model_id,
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_id,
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
                },
                timeout=14.0,
            )
            if resp.status_code == 200:
                text = _clean_vlm_text(resp.json()["choices"][0]["message"]["content"] or "")
                if text:
                    return text
        except Exception:
            continue
    return None


def _analyze_with_claude(base64_data: str, mime_type: str, prompt_text: str):
    """Claude beyni (`llm.brain = "claude"` + anahtar): görme amacı ağ geçidinden (rol zinciri `vision`).

    DeepSeek beyninde ya da anahtar yokken hiç denenmez (None). Hata ya da boş cevap → None; çağıran bugünkü yola
    (OpenRouter/Gemini/Groq) düşer.
    """
    from core import llm_gateway

    if llm_gateway.brain() != "claude" or not llm_gateway.has_keys("anthropic"):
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
            "generationConfig": {"temperature": 0.1,
        "frequency_penalty": 0.35, "maxOutputTokens": 2048},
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

    # 3. Son Yedek: Groq Vision
    groq_res = _analyze_with_groq_vision(send_b64, send_mime, prompt_text)
    if groq_res:
        return groq_res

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


def _monitor_label(m):
    parts = ["ANA" if m["primary"] else "YAN"]
    if m["left"] < 0:
        parts.append("SOL")
    elif not m["primary"] and m["left"] > 0:
        parts.append("SAĞ")
    elif m["primary"]:
        parts.append("SAĞ" if any(x["left"] < 0 for x in get_monitors()) else "ANA")
    if m["height"] > m["width"]:
        parts.append("DİKEY")
    return "/".join(parts)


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


def _scaled_image(b64_data: str, mime_type: str, max_width: int = 1280):
    """Hızlı ekran modeli için görüntüyü küçült (tam 1920px görüntü 8B'de 14 sn sürüyor)."""
    try:
        raw = base64.b64decode(b64_data)
        img = Image.open(io.BytesIO(raw))
        if img.width <= max_width:
            return b64_data, mime_type
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=85)
        return base64.b64encode(out.getvalue()).decode("ascii"), "image/jpeg"
    except Exception:
        return b64_data, mime_type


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


def capture_and_analyze_screen(question="", monitor=0):
    monitors = get_monitors()
    try:
        mon_idx = int(monitor or 0)
    except Exception:
        mon_idx = 0

    q_low = (question or "").lower()
    if mon_idx == 0 and len(monitors) > 1:
        if any(k in q_low for k in ("sol ekran", "sol monitör", "sol monitor", "solda", "sol taraf", "2. ekran", "ikinci ekran", "dikey ekran")):
            left_mon = min(monitors, key=lambda m: m["left"])
            mon_idx = left_mon["index"]
        elif any(k in q_low for k in ("sağ ekran", "sag ekran", "ana ekran", "1. ekran", "birinci ekran")):
            prim_mon = next((m for m in monitors if m["primary"]), monitors[0])
            mon_idx = prim_mon["index"]
        elif not any(k in q_low for k in ("iki ekran", "tüm ekran", "tum ekran", "her iki", "bütün ekran", "butun ekran")):
            # "Ekranda ne var" gibi genel sorularda tüm monitörleri birleştirme:
            # ana monitör yeterli; çift ekran görüntüsü 2 kat büyük ve yavaş.
            prim_mon = next((m for m in monitors if m["primary"]), monitors[0])
            mon_idx = prim_mon["index"]

    if 1 <= mon_idx <= len(monitors):
        target_mons = [monitors[mon_idx - 1]]
        ox, oy = target_mons[0]["left"], target_mons[0]["top"]
        span_w, span_h = target_mons[0]["width"], target_mons[0]["height"]
        bbox = (ox, oy, ox + span_w, oy + span_h)
    else:
        target_mons = monitors
        ox = min(m["left"] for m in monitors)
        oy = min(m["top"] for m in monitors)
        mx = max(m["right"] for m in monitors)
        my = max(m["bottom"] for m in monitors)
        span_w, span_h = mx - ox, my - oy
        bbox = (ox, oy, mx, my)

    try:
        shot = ImageGrab.grab(bbox=bbox, all_screens=True)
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

    _mask_own_windows_on_shot(shot, ox, oy)
    send_b64, send_mime = _draw_grid_and_badges(shot, ox, oy, span_w, span_h, target_mons)
    mon_desc = " | ".join(
        f"MON {m['index']} ({_monitor_label(m)}): ({m['left']},{m['top']})..({m['right']},{m['bottom']})"
        for m in target_mons
    )
    prompt_text = VISION_PROMPT.format(
        monitor_summary=f"Aktif Monitörler -> {mon_desc}",
        question=(question or "Tüm monitörlerde ne olduğunu, pencereleri, yazıları ve tıklanacak öğelerin (X, Y) koordinatlarını aktar.").strip(),
    )
    fast_screen_model = _screen_vision_model(question)
    if fast_screen_model:
        send_b64, send_mime = _scaled_image(send_b64, send_mime, max_width=1280)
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
    return f"[MONİTÖRLER: {mon_desc}]\n{analysis}"