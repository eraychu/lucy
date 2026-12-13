import threading
from core.jarvis_log import swallowed as _swallowed
import time
from typing import Callable, Optional

try:
    import mss
except Exception:
    mss = None

try:
    from PIL import Image, ImageChops, ImageStat
except Exception:
    Image = None

_WATCHER_ACTIVE = False
_LAST_CHANGE_EVENT: dict = {"changed": False, "diff_ratio": 0.0, "active_window": "", "ts": 0.0}
_LOCK = threading.Lock()


def _grab_thumb_gray():
    """Hızlı piksel karşılaştırması için ekranı 160x90 gri tonlamaya indirger."""
    if Image is None:
        return None
    if mss is not None:
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            return img.resize((160, 90), Image.Resampling.BILINEAR).convert("L")
    from PIL import ImageGrab
    img = ImageGrab.grab()
    return img.resize((160, 90), Image.Resampling.BILINEAR).convert("L")


def compute_frame_diff(img_a, img_b) -> float:
    """İki kare arasındaki normalize edilmiş piksel fark oranını (0.0 - 1.0) döndürür."""
    if img_a is None or img_b is None or Image is None:
        return 0.0
    diff = ImageChops.difference(img_a, img_b)
    stat = ImageStat.Stat(diff)
    return round((stat.mean[0] / 255.0), 4)


def wait_for_screen_change(timeout_sec: float = 5.0, threshold: float = 0.018, poll_sec: float = 0.08) -> str:
    """Bir eylem sonrası sabit süre beklemek yerine ekranda görsel değişim olduğu anda döner."""
    base = _grab_thumb_gray()
    if base is None:
        time.sleep(min(timeout_sec, 1.0))
        return "UYARI: Ekran yakalama kütüphanesi hazır değil, standart bekleme uygulandı."
    start = time.time()
    while (time.time() - start) < timeout_sec:
        time.sleep(poll_sec)
        cur = _grab_thumb_gray()
        ratio = compute_frame_diff(base, cur)
        if ratio >= threshold:
            elapsed = round((time.time() - start) * 1000)
            return f"EKRAN DEĞİŞTİ: {elapsed} ms içinde görsel değişim algılandı (fark oranı: {ratio})."
    return f"ZAMAN AŞIMI: {timeout_sec} sn içinde belirgin ekran değişimi olmadı."


def record_change(ev: dict) -> None:
    """Başka bir yakalayıcı (Omni-Watch) ekran değişimi bulduğunda son durumu güncelle."""
    global _LAST_CHANGE_EVENT
    with _LOCK:
        _LAST_CHANGE_EVENT = dict(ev or {})


def get_screen_change_status() -> dict:
    with _LOCK:
        return dict(_LAST_CHANGE_EVENT)


def start_screen_watcher(
    on_screen_change: Optional[Callable[[dict], None]] = None,
    threshold: float = 0.035,
    poll_sec: float = 0.25,
):
    """Arka planda düşük CPU kullanımıyla ekran piksel değişimlerini sürekli izler."""
    global _WATCHER_ACTIVE
    if _WATCHER_ACTIVE:
        return
    _WATCHER_ACTIVE = True

    def _loop():
        global _LAST_CHANGE_EVENT
        prev = _grab_thumb_gray()
        while _WATCHER_ACTIVE:
            try:
                from perception import sight

                time.sleep(max(poll_sec, sight.wait_sec(poll_sec)))   # backs off while locked / failing
                if not sight.before_capture():
                    prev = None
                    continue
            except Exception:  # noqa: BLE001 — sight state unreadable: plain poll
                time.sleep(poll_sec)
            try:
                cur = _grab_thumb_gray()
            except Exception as exc:  # noqa: BLE001 — a failed grab is sight state
                _swallowed()
                try:
                    sight.note_fail(exc)
                except Exception:  # noqa: BLE001
                    _swallowed()
                prev = None
                continue
            try:
                try:
                    sight.note_ok()
                except Exception:  # noqa: BLE001
                    _swallowed()
                if prev is not None and cur is not None:
                    ratio = compute_frame_diff(prev, cur)
                    if ratio >= threshold:
                        win = ""
                        try:
                            from tools.ui_tree import get_context_snapshot
                            win = get_context_snapshot().get("active_window", "")
                        except Exception:
                            _swallowed()
                        ev = {
                            "changed": True,
                            "diff_ratio": ratio,
                            "active_window": win,
                            "ts": time.time(),
                        }
                        with _LOCK:
                            _LAST_CHANGE_EVENT = ev
                        if on_screen_change:
                            on_screen_change(ev)
                prev = cur
            except Exception:
                _swallowed()

    threading.Thread(target=_loop, daemon=True).start()