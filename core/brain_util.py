"""brain yardımcıları: tarih ayrıştırma/biçimleme, Türkçe normalize, ESC kontrolü, araç tekrar sınırı,
DSML artığı temizliği."""
import ctypes
import datetime as _datetime
import re
import sys


_DT_FULL_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?$")


_DT_CLOCK_RE = re.compile(r"^(\d{1,2})[:.](\d{2})$")


def _parse_local_dt(text, now=None):
    """'YYYY-MM-DD HH:MM[:SS]' ya da 'HH:MM' (geçmişse ertesi gün) yerel zamanını epoch saniyeye çevirir."""
    s = (text or "").strip()
    now = now or _datetime.datetime.now()
    try:
        m = _DT_FULL_RE.match(s)
        if m:
            y, mo, d, h, mi, sec = (int(x) if x else 0 for x in m.groups())
            return _datetime.datetime(y, mo, d, h, mi, sec).timestamp()
        m = _DT_CLOCK_RE.match(s)
        if m:
            h, mi = int(m.group(1)), int(m.group(2))
            dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
            if dt <= now:
                dt += _datetime.timedelta(days=1)
            return dt.timestamp()
    except ValueError:
        return None
    return None


def _fmt_when(epoch):
    dt = _datetime.datetime.fromtimestamp(epoch)
    today = _datetime.date.today()
    if dt.date() == today:
        return dt.strftime("%H:%M")
    if dt.date() == today + _datetime.timedelta(days=1):
        return "yarın " + dt.strftime("%H:%M")
    return dt.strftime("%d.%m.%Y %H:%M")


def _norm_tr(text):
    if not text:
        return ""
    return text.lower() + " " + text.replace("İ", "i").replace("I", "ı").casefold()


def _is_esc_pressed():
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    except Exception:
        return False


_REPEAT_GUARD_TOOLS = {
    "screen_click", "click", "tap", "press", "type", "smooth_drag", "drag",
    "media_control", "open_target", "open_youtube_latest", "close_app",
    "browser_click", "browser_type",
}


_REPEAT_GUARD_LIMIT = 2


# Modelin metnine sızan DSML / <tool_call> artığı (core/brain.py'den taşındı; Task 0, 2026-11-20).
_DSML_LEAK_RE = re.compile(r"(?:<\s*[｜|/]*\s*DSML.*|<\s*tool_call\b.*)", flags=re.DOTALL | re.IGNORECASE)


def _clean_dsml_leak(text):
    if not text:
        return ""
    return _DSML_LEAK_RE.sub("", text).strip()
