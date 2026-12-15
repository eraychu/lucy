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
    """Eray's emergency stop: Escape held down by a PHYSICAL hand. `GetAsyncKeyState` also sees injected keys, so while
    her own hands send Escape (`note_own_escape`, Hands v2) a held Escape counts only when the hand sense saw a physical
    key since (`perception/hand_sense.py` tells physical from injected; unknown = hers)."""
    if sys.platform != "win32":
        return False
    try:
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    except Exception:
        return False
    return down and not _own_escape_now()


OWN_ESC_GRACE_SEC = 1.0   # engineering: how long after her own Escape a held Escape is taken as hers
_OWN_ESC = {"until": 0.0, "mark": None}


def note_own_escape() -> None:
    """Her hands are sending Escape now (called before and again after the key): for a short grace a held Escape is hers
    unless the hand sense sees a physical key press after this moment."""
    import time

    mark = None
    try:
        from perception import hand_sense

        mark = hand_sense.now()   # the sense not up: `since` reports unavailable -> the held Escape is taken as hers
    except Exception:  # noqa: BLE001
        mark = None
    if _OWN_ESC["mark"] is None or time.monotonic() >= _OWN_ESC["until"]:
        _OWN_ESC["mark"] = mark   # the window opens at the first mark; the second call only extends it
    _OWN_ESC["until"] = time.monotonic() + OWN_ESC_GRACE_SEC


def _own_escape_now() -> bool:
    import time

    if time.monotonic() >= _OWN_ESC["until"]:
        return False
    mark = _OWN_ESC["mark"]
    if mark is None:
        return True
    try:
        from perception import hand_sense

        h = hand_sense.since(mark)
        return not (h.available and h.keys > 0)
    except Exception:  # noqa: BLE001
        return True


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


# A tool call the model WROTE AS TEXT instead of calling it (core/brain.py'den taşındı; Task 0, 2026-11-20; widened
# 2026-12-15). DeepSeek writes its native DSML, `<tool_call ...>`, or a bare tag named after a tool (`<list_dir>`,
# `<need_hands/>`, `<windows></windows>`): Eray saw such text in her replies and nothing was done. Format recognition of
# the model's output (which tool names exist comes from the registry), not a reading of her words.
_FIXED_LEAK = r"<\s*[｜|/]*\s*DSML|<\s*/?\s*(?:tool_call|tool_use|function_call|function_calls|invoke|antml:invoke)\b"
_DSML_LEAK_RE = re.compile(r"(?:" + _FIXED_LEAK + r").*", flags=re.DOTALL | re.IGNORECASE)
_EXTRA_TAGS = ("need_hands",)
_NAMES_RE: list = []   # [compiled regex] once the registry has names


def _named_tag_re():
    if _NAMES_RE:
        return _NAMES_RE[0]
    try:
        from core.arac import kayit

        names = set(kayit.adlar()) | set(_EXTRA_TAGS)   # every registered tool name
    except Exception:  # noqa: BLE001 - no registry yet (tests, early start): the fixed forms still apply
        names = set(_EXTRA_TAGS)
    alt = "|".join(sorted((re.escape(n) for n in names if n and n.isascii()), key=len, reverse=True))
    rx = re.compile(r"<\s*/?\s*(?:" + alt + r")(?=[\s/>])", flags=re.IGNORECASE)
    if len(names) > len(_EXTRA_TAGS):
        _NAMES_RE.append(rx)   # cached only when the registry answered
    return rx


# Any tag-shaped token (`<windows>`, `<path ...>`, `</list_dir>`): her replies never carry angle-bracket tags (her own
# body/voice tags are square: `[anim: ...]`, `[whisper]`), and the tool list a backup brain sees is wider than the registry.
_TAG_RE = re.compile(r"<\s*/?\s*(?!think\b)[A-Za-z_][\w\-:.]{1,40}(?:\s[^<>]{0,200})?/?\s*>", flags=re.IGNORECASE)
_THINK_RE = re.compile(r"<\s*think\s*>.*?<\s*/\s*think\s*>", flags=re.DOTALL | re.IGNORECASE)   # thoughts, not a call


def tool_markup_start(text) -> int:
    """Index where a tool call written as text begins, -1 when there is none."""
    if not text:
        return -1
    hits = [m.start() for m in (_DSML_LEAK_RE.search(text), _named_tag_re().search(text), _TAG_RE.search(text)) if m]
    return min(hits) if hits else -1


def _clean_dsml_leak(text):
    """The words before a tool call written as text (the markup and everything after it are not hers to say)."""
    if not text:
        return ""
    text = _THINK_RE.sub("", text)
    i = tool_markup_start(text)
    return (text[:i] if i >= 0 else text).strip()
