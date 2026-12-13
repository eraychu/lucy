"""Fiziksel masaüstü görevleri: ikonu bul → pencereyi yürüt → gerçek tıkla.

Akış:
  1. `tools.desktop_icons.find_icon(target)` ile ikonun ekran koordinatı bulunur.
  2. Pencere kontrolcüsüne (run_jarvis3d → DesktopPetWindow) `walk_to` komutu
     gönderilir; pencere koordinata doğru yürür, frontend yürüme animasyonu oynar.
  3. Hedefe varınca `pyautogui.click(x, y)` ile GERÇEK tıklama yapılır.
  4. Sonuç `character_state.json` + `logs/system.log`'a yazılır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log(level, "physical", msg)
    except Exception:
        _swallowed()


def find_icon(target: str):
    try:
        from tools.desktop_icons import find_icon as _find
        return _find(target)
    except Exception as exc:
        _log("warning", f"desktop_icons hata: {exc}")
        return None


def walk_and_click(target: str, dry_run: bool = False):
    """İkonu bul, pencereyi yürüt, gerçek tıkla (dry_run=True ise tıklamaz)."""
    if not dry_run:
        try:
            from tools import hands

            block = hands._anticheat_refusal()
        except Exception:
            _swallowed()
            block = ""
        if block:   # HARD LIMIT (PLAY_LOOP_DESIGN AM-1): no walk, no pointer move, no click while a protected game runs
            _log("warning", f"walk_and_click reddedildi: {block}")
            return {"ok": False, "error": block, "target": target, "clicked": False, "dry_run": False}
    found = find_icon(target)
    if not found:
        _log("warning", f"ikon bulunamadı: {target}")
        return {"ok": False, "error": "icon_not_found", "target": target}

    x, y = found["x"], found["y"]
    moved = False
    try:
        import jarvis_bridge
        moved = bool(jarvis_bridge.window_command({"op": "walk_to", "x": x, "y": y, "duration": 1.8}))
    except Exception as exc:
        _log("warning", f"window_command hata: {exc}")
    _log("info", f"walk_to ikon={found['name']!r} ({x},{y}) moved={moved}")

    clicked = False
    if not dry_run:
        try:
            import pyautogui

            from core.task_engine.resources import own_input
            pyautogui.FAILSAFE = True
            with own_input():   # Lucy's injected input: not counted as Eray's activity
                pyautogui.moveTo(x, y, duration=0.15)
                pyautogui.click(x, y)
            clicked = True
            _log("info", f"pyautogui.click ({x},{y}) OK")
        except ImportError as exc:
            _log("error", f"pyautogui yok (pip install pyautogui): {exc}")
        except Exception as exc:
            _log("error", f"pyautogui.click hata: {exc}")

    try:
        from core import self_state
        self_state.record_task(f"'{found['name']}' simgesine yürüyüp tıklama", ok=(clicked or dry_run))
    except Exception:
        _swallowed()

    return {"ok": True, "target": found, "moved": moved, "clicked": clicked, "dry_run": dry_run}


if __name__ == "__main__":
    import json
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else ""
    if not q:
        print("Kullanım: python -m core.physical_tasks \"Chrome\" [--dry]")
        raise SystemExit(1)
    print(json.dumps(walk_and_click(q, dry_run=("--dry" in sys.argv)), ensure_ascii=False))
