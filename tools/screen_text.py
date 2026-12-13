"""Reading text off the screen without the primary-monitor limit of the external computer-use MCP.

Two sources, both monitor independent (physical virtual-desktop pixels, per-monitor DPI):
- UIA (`uia_snapshot`): value / Text pattern of Edit and Document controls, Text names, tab names of one window. Exact,
  cheap, needs no capture; the first choice for a window's text.
- OCR (`ocr_region`): Windows OCR over an `mss` capture of any virtual-desktop rectangle; the fallback when UIA has
  nothing (canvas, game, image).
The MCP's own `read_text` / `screenshot` / `see` only capture the primary screen ("the capture region is outside the
screen" for a window on another monitor); `tools/hands.py` routes those calls here.

Every function degrades to an empty result instead of raising (the module is best effort, like the rest of the hands).
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time

from core.jarvis_log import swallowed as _swallowed

_WALK_NODES = 700            # engineering: UIA nodes visited per snapshot (a browser tree is huge)
_WALK_DEPTH = 12
_TEXT_CAP = 12000            # chars of window text returned
_VALUE_TYPES = ("EditControl", "DocumentControl")


def _control_value(c) -> str:
    """Value of one UIA element (ValuePattern, then TextPattern); passwords stay hidden."""
    if getattr(c, "IsPassword", False):
        return ""
    value = ""
    try:
        vp = c.GetValuePattern()
        value = str(vp.Value or "") if vp is not None else ""
    except Exception:  # noqa: BLE001 — pattern absent on this element
        value = ""
    if not value:
        try:
            tp = c.GetTextPattern()
            value = str(tp.DocumentRange.GetText(_TEXT_CAP) or "") if tp is not None else ""
        except Exception:  # noqa: BLE001
            value = ""
    return value


def uia_snapshot(hwnd, timeout: float = 3.0) -> dict:
    """{"docs": [(name, role, value)], "tabs": [name], "texts": [name]} of one window; {} when unreadable. Runs in a
    worker with a deadline so a hung app cannot stall the turn."""
    box: list = []

    def _work():
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                root = auto.ControlFromHandle(int(hwnd))
                if root is None:
                    return
                docs, tabs, texts = [], [], []
                seen = [0]
                end = time.monotonic() + timeout - 0.3

                def walk(c, depth):
                    if seen[0] >= _WALK_NODES or depth > _WALK_DEPTH or time.monotonic() > end:
                        return
                    seen[0] += 1
                    role = str(c.ControlTypeName or "")
                    if role in _VALUE_TYPES:
                        docs.append(((c.Name or "").strip(), role, _control_value(c)))   # empty = empty field
                    elif role == "TabItemControl":
                        tabs.append((c.Name or "").strip())
                    elif role == "TextControl":
                        n = (c.Name or "").strip()
                        if n:
                            texts.append(n)
                    for ch in c.GetChildren():
                        walk(ch, depth + 1)

                walk(root, 0)
                box.append({"docs": docs, "tabs": tabs, "texts": texts})
        except Exception:  # noqa: BLE001 — UIA is best effort
            _swallowed()

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    t.join(timeout)
    return box[0] if box else {}


def window_text(snap: dict) -> str:
    """Readable text of a snapshot: editable/document values first (exact), else the visible text labels."""
    if not snap:
        return ""
    docs = [v for _n, _r, v in snap.get("docs", ()) if v.strip()]
    if docs:
        return "\n".join(docs)[:_TEXT_CAP]
    texts = []
    for n in snap.get("texts", ()):
        if n not in texts:
            texts.append(n)
    return "\n".join(texts)[:_TEXT_CAP]


# ----------------------------------------------------------------------------- OCR over any virtual-desktop region
_USER32 = None   # private user32 (created once): argtypes/restype must never be set on the process-wide `windll.user32`


def _user32():
    global _USER32
    if _USER32 is None:
        _USER32 = ctypes.WinDLL("user32", use_last_error=True)
        _USER32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        _USER32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    return _USER32


def _grab_png(x, y, w, h) -> tuple[bytes, int, int, int]:
    """PNG of a virtual-desktop rectangle (physical px) clipped to the virtual screen -> (png, x0, y0, zoom)."""
    import io

    import mss
    from PIL import Image

    old = None
    user32 = None
    try:   # per-monitor-v2 for this thread so coordinates are physical pixels whatever the process awareness is
        user32 = _user32()
        old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    try:
        with mss.mss() as sct:
            vs = sct.monitors[0]   # the whole virtual screen
            x0, y0 = max(int(x), vs["left"]), max(int(y), vs["top"])
            x1 = min(int(x) + int(w), vs["left"] + vs["width"])
            y1 = min(int(y) + int(h), vs["top"] + vs["height"])
            if x1 <= x0 or y1 <= y0:
                return b"", x0, y0, 1
            shot = sct.grab({"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0})
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    finally:
        if old:
            try:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
            except (AttributeError, OSError):
                pass
    zoom = 2 if img.width < 900 or img.height < 500 else 1
    if zoom > 1:
        img = img.resize((img.width * zoom, img.height * zoom), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue(), x0, y0, zoom


async def _ocr_async(png: bytes, lang: str):
    from winsdk.windows.globalization import Language
    from winsdk.windows.graphics.imaging import BitmapDecoder
    from winsdk.windows.media.ocr import OcrEngine
    from winsdk.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    await writer.flush_async()
    stream.seek(0)
    bmp = await (await BitmapDecoder.create_async(stream)).get_software_bitmap_async()
    engine = (OcrEngine.try_create_from_language(Language(lang)) if lang
              else OcrEngine.try_create_from_user_profile_languages())
    if engine is None:
        return None, ""
    res = await engine.recognize_async(bmp)
    return res, engine.recognizer_language.language_tag


def ocr_region(x, y, w, h, lang: str = "", timeout: float = 20.0) -> dict:
    """OCR a virtual-desktop rectangle -> {"lines": [{"text","x","y"}], "lang": str, "box": (x, y, w, h), "zoom": int}
    (x, y = screen point of the line centre, directly usable by click) or {"error": str}."""
    box: list = []

    def _work():
        try:
            import asyncio

            png, x0, y0, zoom = _grab_png(x, y, w, h)
            if not png:
                box.append({"error": "the capture region is outside the virtual screen"})
                return
            res, tag = asyncio.run(_ocr_async(png, lang))
            if res is None:
                box.append({"error": f"Windows OCR has no pack for {lang or 'the user profile'}"})
                return
            lines = []
            for ln in res.lines:
                words = list(ln.words)
                if not words:
                    continue
                left = min(wd.bounding_rect.x for wd in words)
                right = max(wd.bounding_rect.x + wd.bounding_rect.width for wd in words)
                top = min(wd.bounding_rect.y for wd in words)
                bottom = max(wd.bounding_rect.y + wd.bounding_rect.height for wd in words)
                lines.append({"text": ln.text,
                              "x": int(x0 + (left + right) / (2 * zoom)),
                              "y": int(y0 + (top + bottom) / (2 * zoom))})
            box.append({"lines": lines, "lang": tag, "box": (x0, y0, int(w), int(h)), "zoom": zoom})
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            box.append({"error": f"{type(exc).__name__}: {exc}"})

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    t.join(timeout)
    return box[0] if box else {"error": "OCR zaman aşımı"}


def ocr_text(res: dict, region) -> str:
    """The MCP's own `read_text` line format, so the model sees one shape whichever path answered."""
    if "error" in res:
        return "ERROR " + res["error"]
    x, y, w, h = res["box"]
    head = f"READ {len(res['lines'])} lines ({res['lang']}, {w}x{h} at {x},{y}) [yerel OCR, çok monitörlü]"
    return head + "\n" + "\n".join(f"{ln['text']} [{ln['x']},{ln['y']}]" for ln in res["lines"])


ENABLED = sys.platform == "win32"
