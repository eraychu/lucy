"""Değişimde net görme — Ekran Durumu'nun "görülen sahne"si (ADR-043 A4d; plan §6F).

Kanıt (2026-11-19 17:33): video açıldıktan sonra Lucy'nin elinde taze kare yoktu (Omni açıkken eski kare-başı görme
kapalı; kolaj yalnız ilginçlik ≥0.6'da), görme de ana monitörden 512 px / 32 token'dı → sahneyi bilmiyordu.

- Medya sayfası değişince (`page_version`) sayfa yerleştikten ~1,2 sn sonra BİR kez bakılır.
- Oynarken sahne değiştiyse (kare dHash farkı) en geç `screen.vision_refresh_sec` (12 sn) sonra tazelenir; başarısız
  bakış da o kadar sonra yeniden denenir.
- Bakılan şey ana monitör değil, medya penceresinin KENDİSİ (hangi monitörde olursa; ≤1280 px), Lucy'nin
  pencereleri maskelenir; pencere bulunamazsa bakılmaz. Hızlı görme ≤160 token: sahne + okunabilen yazılar.
- Sonuç `perception/screen_state.set_visual` ile yazılır; bakış sırasında sayfa değiştiyse yazılmaz.
- Eray yokken ya da hassas pencerede (Omni duraklattı) bakılmaz. Bütçe tavanı yok; tek sınır kaçak döngü
  sigortası (`tools/vision._metered_post` → `llm_gateway.fuse_check`).
Konuşmaz; yalnız bilir. Konuşma kararı inisiyatif/arkadaş motorunda.
"""
from __future__ import annotations

import base64
import threading
import time

from core.jarvis_log import swallowed as _swallowed

SETTLE_SEC = 1.2
CHANGE_BITS = 10
MEDIA_PAGES = ("youtube", "youtube_ana", "medya")
LOOK_PROMPT = ("Bu, kullanıcının ekranındaki bir pencere. Şu an ne gösteriyor? 1-2 kısa cümle: sayfa/sahne ne, "
               "kimler ve neler var, ne oluyor. Okunabilen önemli yazıları (başlık, altyazı, skor, menü) aynen aktar. "
               "Emin olmadığın şeyi uydurma.")

_STATE: dict = {"pv": -1, "at": 0.0, "hash": None, "looks": 0, "last": "", "error": "", "thread": None,
                "stop": None, "failed": False}


def _cfg(key: str, default):
    try:
        from core import config

        return config.get(key, default)
    except Exception:  # noqa: BLE001 — ayar okunamazsa varsayılan
        return default


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "ekran", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def due(now: float, snap, st: dict, latest_hash: int | None) -> str:
    """Bakmak gerekiyor mu? Neden ya da "" (saf fonksiyon)."""
    if not snap.ts or snap.page not in MEDIA_PAGES:
        return ""
    if snap.page_version != st.get("pv"):
        # Yerleşme sayfa değişiminden sayılır (hata avı C1: odak/başlık kıpırtısı yerleşmeyi sonsuza ertelemesin).
        settled = float(getattr(snap, "page_changed_at", 0.0) or snap.changed_at or 0.0)
        return "sayfa değişti" if now - settled >= SETTLE_SEC else ""
    refresh = float(_cfg("screen.vision_refresh_sec", 12.0) or 12.0)
    if st.get("failed") and now - float(st.get("at") or 0.0) >= refresh:
        return "yeniden deneme"   # hata avı C8: başarısız bakış (oynamayan sayfada da) sonra yeniden denenir
    if snap.medya.durum == "oynuyor" and now - float(st.get("at") or 0.0) >= refresh:
        if latest_hash is None or st.get("hash") is None:
            return "tazeleme"
        from perception.frame_ring import hamming

        return "tazeleme" if hamming(int(latest_hash), int(st["hash"])) >= CHANGE_BITS else ""
    return ""


def _norm_title(t: str) -> str:
    """Ekran Durumu'nun sakladığı biçim (`screen_state.update`): boşluklar teke, en fazla 200 karakter."""
    return " ".join(str(t or "").split())[:200]


def grab_window(title: str, max_width: int = 1280):
    """Başlığı verilen pencerenin kendisi (hangi monitörde olursa), Lucy'nin pencereleri maskeli. Pencere bulunamazsa
    None: ana monitörü "medya sahnesi" diye yazmak yanlış sahne uydurmaktır (hata avı C7)."""
    try:
        import mss
        from PIL import Image

        from body import pet_windows
        from tools import video
        from tools.window_state import list_windows

        want = _norm_title(title)
        hwnd = next((h for h, t in list_windows().items() if _norm_title(t) == want), None) if want else None
        r = pet_windows.get_window_rect(int(hwnd)) if hwnd else None
        if r is None or int(r.right) - int(r.left) <= 50 or int(r.bottom) - int(r.top) <= 50:
            _STATE["error"] = "medya penceresi bulunamadı (bakılmadı)"
            return None
        region = {"left": int(r.left), "top": int(r.top), "width": int(r.right) - int(r.left),
                  "height": int(r.bottom) - int(r.top)}
        with mss.mss() as sct:
            raw = sct.grab(region)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        video._mask_own_windows(img, region)
        if img.width > max_width:
            img = img.resize((max_width, max(1, int(img.height * max_width / img.width))),
                             Image.Resampling.BILINEAR)
        return img
    except Exception as exc:  # noqa: BLE001 — pencere yakalanamazsa bakış yapılmaz (uydurma sahne yok)
        _STATE["error"] = f"yakalama: {type(exc).__name__}: {exc}"[:120]
        return None


def look(reason: str, now: float | None = None) -> bool:
    """Bir bakış: medya penceresinin karesi → hızlı görme → Ekran Durumu. Yazıldıysa True."""
    from perception import screen_state
    from perception.frame_ring import RING as FRAMES

    snap = screen_state.snapshot()
    pv = snap.page_version
    latest = FRAMES.latest()
    # `failed` başarıyla yazılana dek True: bakış başarısızsa (yakalama/VLM hatası, boş yanıt) bu sayfa için
    # tazeleme aralığı sonra yeniden denenir (hata avı C8; eskiden yalnız "oynuyor"da).
    _STATE.update(pv=pv, at=time.time() if now is None else now, hash=getattr(latest, "dhash", None), failed=True)
    img = grab_window(snap.media_window or snap.fg, int(_cfg("screen.vision_width", 1280) or 1280))
    if img is None:
        return False
    try:
        import io

        from tools import vision

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        text = vision.analyze_frame_fast(base64.b64encode(buf.getvalue()).decode("ascii"), LOOK_PROMPT,
                                         max_tokens=int(_cfg("screen.vision_max_tokens", 160) or 160))
    except Exception as exc:  # noqa: BLE001 — görme çağrısı başarısızsa sahne "bilinmiyor" kalır
        _STATE["error"] = f"görme: {type(exc).__name__}: {exc}"[:120]
        return False
    _STATE["looks"] = int(_STATE["looks"]) + 1
    if not text:
        _STATE["error"] = "görme boş döndü"
        return False
    ok = screen_state.set_visual(text, pv)
    _STATE.update(last=text[:200], error="" if ok else "bakarken sayfa değişti (yazılmadı)", failed=not ok)
    _log("info", f"bakış ({reason}) → {'yazıldı' if ok else 'bayat, atıldı'}: {text[:120]}")
    return ok


def _allowed() -> bool:
    if not bool(_cfg("screen.vision_on_change", True)):
        return False
    try:
        from perception import omni_watch

        if omni_watch._state.get("paused"):
            return False   # görüşme / hassas pencere: bakılmaz
    except ImportError:
        return False
    try:
        from core import presence

        return not presence.is_away()
    except ImportError:
        return True


def tick(now: float | None = None) -> str:
    """Bir denetim adımı (işçi döngüsü). Bakıldıysa nedeni, yoksa ""."""
    from perception import screen_state
    from perception.frame_ring import RING as FRAMES

    now = time.time() if now is None else now
    latest = FRAMES.latest()
    reason = due(now, screen_state.snapshot(), _STATE, getattr(latest, "dhash", None))
    if not reason or not _allowed():
        return ""
    look(reason, now=now)
    return reason


def _loop(stop: threading.Event) -> None:
    while not stop.wait(0.5):
        try:
            tick()
        except Exception as exc:  # noqa: BLE001 — bakış hatası döngüyü durdurmasın; görünür kalsın
            _log("warning", f"bakış hatası: {type(exc).__name__}: {exc}")


def start() -> bool:
    th = _STATE.get("thread")
    if th is not None and th.is_alive():
        return True
    stop = threading.Event()
    th = threading.Thread(target=_loop, args=(stop,), name="screen-vision", daemon=True)
    _STATE.update(thread=th, stop=stop)
    th.start()
    return True


def stop() -> None:
    ev = _STATE.get("stop")
    if ev is not None:
        ev.set()


def status() -> dict:
    return {k: _STATE[k] for k in ("looks", "last", "error")}


def reset_for_tests() -> None:
    _STATE.update(pv=-1, at=0.0, hash=None, looks=0, last="", error="", failed=False)
