"""Masaüstü ikonlarının ekran koordinatlarını bulur (uiautomation ile).

Kullanım:
    python -m tools.desktop_icons              # tüm masaüstü ikonlarını listele
    python -m tools.desktop_icons "Chrome"     # isimle ara -> {name,x,y}

`core/physical_tasks.py` bunu "yürü ve tıkla" için kullanır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re
import sys


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold()
    return re.sub(r"\s+", " ", t).strip()


def _desktop_listview():
    try:
        import uiautomation as auto
    except Exception as exc:
        return None, f"uiautomation yok: {exc}"
    try:
        root = auto.GetRootControl()
        for top in root.GetChildren():
            try:
                cls = top.ClassName
            except Exception:
                cls = ""
            if cls in ("Progman", "WorkerW"):
                lv = top.ListControl(searchDepth=4, ClassName="SysListView32")
                if lv.Exists(0, 0):
                    return lv, None
        lv = auto.ListControl(searchDepth=6, ClassName="SysListView32")
        if lv.Exists(0, 0):
            return lv, None
        return None, "masaüstü listview bulunamadı"
    except Exception as exc:
        return None, str(exc)


def _center(rect):
    try:
        return int((rect.left + rect.right) // 2), int((rect.top + rect.bottom) // 2)
    except Exception:
        try:
            left, top, right, bottom = rect
            return int((left + right) // 2), int((top + bottom) // 2)
        except Exception:
            return None


def find_icon(target: str):
    """Ada (kısmi/benzer) uyan masaüstü ikonunun merkez koordinatını döndürür."""
    lv, _err = _desktop_listview()
    if not lv:
        return None
    t = _norm(target)
    partial = None
    try:
        items = lv.GetChildren()
    except Exception:
        return None
    for item in items:
        try:
            name = item.Name or ""
        except Exception:
            continue
        if not name:
            continue
        nm = _norm(name)
        try:
            center = _center(item.BoundingRectangle)
        except Exception:
            center = None
        if not center:
            continue
        rec = {"name": name, "x": center[0], "y": center[1]}
        if t and (nm == t or t in nm):
            return rec
        if partial is None and t and nm and (nm in t):
            partial = rec
    return partial


def list_icons():
    lv, _err = _desktop_listview()
    if not lv:
        return []
    out = []
    try:
        for item in lv.GetChildren():
            try:
                out.append({"name": item.Name, "center": _center(item.BoundingRectangle)})
            except Exception:
                continue
    except Exception:
        _swallowed()
    return out


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else ""
    if q:
        print(find_icon(q))
    else:
        for row in list_icons():
            print(row)
