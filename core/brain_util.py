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


# Red line 3 backstop (step 4 task 8): a call signature quarantined this many times in one turn/job is not retried
# (the judge is not asked again). Engineering limit (ADR-044), not a behaviour cap. Click/media repeats are the loop
# fuse's job now (step 5 T3; `fused_call`).
KARANTINA_TEKRAR_SINIRI = 2
_REPEAT_GUARD_LIMIT = KARANTINA_TEKRAR_SINIRI   # old name: core/task_engine/engine.py reads it until T4b


def fused_call(fuse, name, args, run):
    """One tool call under the loop fuse (step 5 T3; `core/loop_fuse.py`). `before` says dur -> the call does not run
    (honest blocked result, `tool_result` reads "YAPILMADI"); a repeat with no progress gets the fuse's note appended
    to the real result. `fuse` None -> plain call."""
    if fuse is None:
        return run()
    from core import loop_fuse

    v = fuse.before(name, args)
    if v.dur:
        return f"YAPILMADI — {loop_fuse.message(v)}"
    res = run()
    note = loop_fuse.message(fuse.after(name, args, res))
    return f"{res}\n\n{note}" if note else res


# Modelin metnine sızan DSML / <tool_call> artığı (core/brain.py'den taşındı; Task 0, 2026-11-20).
_DSML_LEAK_RE = re.compile(r"(?:<\s*[｜|/]*\s*DSML.*|<\s*tool_call\b.*)", flags=re.DOTALL | re.IGNORECASE)


def _clean_dsml_leak(text):
    if not text:
        return ""
    return _DSML_LEAK_RE.sub("", text).strip()
