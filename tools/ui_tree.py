import time
from core.jarvis_log import swallowed as _swallowed
import ctypes
from typing import Optional

try:
    import uiautomation as auto
    auto.SetGlobalSearchTimeout(2.5)
except Exception:
    auto = None

try:
    import pyautogui
    pyautogui.FAILSAFE = True
except Exception:
    pyautogui = None


from core.task_engine.resources import InputGuard, own_input

_TYPE_CHUNK = 16   # engineering limit (ADR-044): chars per injected chunk (Eray input inside a chunk is masked)


class _InputStopped(Exception):
    """Eray touched the keyboard/mouse or focus moved between injected chunks."""


_CLICKABLE_TYPES = {
    "ButtonControl", "MenuItemControl", "TabItemControl", "HyperlinkControl",
    "CheckBoxControl", "RadioButtonControl", "ListItemControl", "TreeItemControl",
    "SplitButtonControl", "ComboBoxControl"
}
_EDIT_TYPES = {"EditControl", "DocumentControl", "ComboBoxControl"}


def get_context_snapshot() -> dict:
    """Aktif pencere, imleç konumu ve erişilebilirlik özeti."""
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    win_title = ""
    if auto is not None:
        try:
            fg = auto.GetForegroundControl()
            win_title = (fg.Name or "").strip()
        except Exception:
            _swallowed()
    return {
        "active_window": win_title,
        "cursor": {"x": pt.x, "y": pt.y},
        "uia_ready": auto is not None,
    }


def inspect_ui_tree(max_items: int = 45, max_depth: int = 6) -> str:
    """Aktif penceredeki etkileşimli buton, sekme ve metin kutularını koordinatlarıyla listeler."""
    if auto is None:
        return "HATA: uiautomation kütüphanesi yüklü değil."
    try:
        fg = auto.GetForegroundControl()
        if not fg:
            return "Aktif pencere bulunamadı."
        items = []

        def _walk(ctrl, depth):
            if depth > max_depth or len(items) >= max_items:
                return
            try:
                ctype = ctrl.ControlTypeName
                name = (ctrl.Name or "").strip()
                rect = ctrl.BoundingRectangle
                visible = rect and rect.width() > 2 and rect.height() > 2
                if visible and name and (ctype in _CLICKABLE_TYPES or ctype in _EDIT_TYPES):
                    cx = int((rect.left + rect.right) / 2)
                    cy = int((rect.top + rect.bottom) / 2)
                    kind = "KUTU" if ctype in _EDIT_TYPES else "BUTON"
                    items.append(f"[{kind}] '{name}' ({ctype}) @ ({cx}, {cy})")
                for child in ctrl.GetChildren():
                    if len(items) >= max_items:
                        break
                    _walk(child, depth + 1)
            except Exception:
                _swallowed()

        _walk(fg, 0)
        header = f"Aktif Pencere: '{fg.Name}' | Bulunan Öğe: {len(items)}"
        return header + ("\n" + "\n".join(items) if items else "\nEtkileşimli erişilebilirlik öğesi bulunamadı.")
    except Exception as e:
        return f"HATA (UI Ağacı): {e}"


def _find_control_by_name(target_name: str, prefer_edit: bool = False, max_depth: int = 7):
    if auto is None or not target_name:
        return None
    fg = auto.GetForegroundControl()
    if not fg:
        return None
    needle = target_name.strip().casefold()
    best_ctrl = None
    best_score = -1

    def _walk(ctrl, depth):
        nonlocal best_ctrl, best_score
        if depth > max_depth or best_score >= 100:
            return
        try:
            name = (ctrl.Name or "").strip()
            ctype = ctrl.ControlTypeName
            rect = ctrl.BoundingRectangle
            if rect and rect.width() > 2 and rect.height() > 2 and name:
                low = name.casefold()
                score = 0
                if low == needle:
                    score = 90
                elif needle in low:
                    score = 70
                elif all(w in low for w in needle.split()):
                    score = 55
                if score > 0:
                    if prefer_edit and ctype in _EDIT_TYPES:
                        score += 10
                    elif not prefer_edit and ctype in _CLICKABLE_TYPES:
                        score += 10
                    if score > best_score:
                        best_score = score
                        best_ctrl = ctrl
            for child in ctrl.GetChildren():
                _walk(child, depth + 1)
        except Exception:
            _swallowed()

    _walk(fg, 0)
    return best_ctrl


def click_ui_element(target_name: str, double_click: bool = False, right_click: bool = False) -> str:
    """Ekrandaki buton, sekme, menü veya bağlantıyı isimle bulup tam merkezine tıklar."""
    if auto is None:
        return "HATA: uiautomation yüklü değil."
    try:
        ctrl = _find_control_by_name(target_name, prefer_edit=False)
        if ctrl is None:
            return f"BULUNAMADI: '{target_name}' isimli UI öğesi aktif pencerede yok."
        rect = ctrl.BoundingRectangle
        cx = int((rect.left + rect.right) / 2)
        cy = int((rect.top + rect.bottom) / 2)
        if pyautogui is not None:
            with own_input():   # Lucy's injected input: not counted as Eray's activity
                pyautogui.moveTo(cx, cy, duration=0.18, tween=pyautogui.easeOutQuad)
                if right_click:
                    pyautogui.rightClick(cx, cy)
                elif double_click:
                    pyautogui.doubleClick(cx, cy)
                else:
                    pyautogui.click(cx, cy)
        else:
            ctrl.Click(simulateMove=True)
        return f"TIKLANDI: '{ctrl.Name}' ({ctrl.ControlTypeName}) @ ({cx}, {cy})"
    except Exception as e:
        return f"HATA (UI Tıklama): {e}"


def type_into_ui_element(target_name: str, text: str, press_enter: bool = False, clear_first: bool = True) -> str:
    """Metin kutusunu isimle bulur, odaklar ve içine metni yazar."""
    if auto is None:
        return "HATA: uiautomation yüklü değil."
    try:
        ctrl = _find_control_by_name(target_name, prefer_edit=True)
        if ctrl is None:
            return f"BULUNAMADI: '{target_name}' isimli metin kutusu aktif pencerede yok."
        rect = ctrl.BoundingRectangle
        cx = int((rect.left + rect.right) / 2)
        cy = int((rect.top + rect.bottom) / 2)
        if pyautogui is not None:
            with own_input():
                pyautogui.moveTo(cx, cy, duration=0.16, tween=pyautogui.easeOutQuad)
                pyautogui.click(cx, cy)
            time.sleep(0.08)
            # Chunked injection (T5): between steps the guard sees Eray's own input / a focus change and stops.
            guard = InputGuard()

            def step(fn) -> None:
                why = guard.check()
                if why:
                    raise _InputStopped(why)
                with guard.inject():
                    fn()

            if clear_first:
                step(lambda: pyautogui.hotkey("ctrl", "a"))
                time.sleep(0.04)
                step(lambda: pyautogui.press("backspace"))
            # Türkçe karakter destekli pano yapıştırma veya doğrudan yazma
            try:
                import pyperclip
                old_clip = pyperclip.paste()
                pyperclip.copy(text)
                try:
                    step(lambda: pyautogui.hotkey("ctrl", "v"))
                    time.sleep(0.05)
                finally:
                    pyperclip.copy(old_clip)
            except _InputStopped:
                raise
            except Exception:
                for i in range(0, len(text), _TYPE_CHUNK):
                    part = text[i:i + _TYPE_CHUNK]
                    step(lambda part=part: pyautogui.write(part, interval=0.015))
            if press_enter:
                time.sleep(0.05)
                step(lambda: pyautogui.press("enter"))
        else:
            ctrl.Click()
            ctrl.SendKeys(text + ("{Enter}" if press_enter else ""))
        return f"YAZILDI: '{ctrl.Name}' kutusuna '{text}' girildi."
    except _InputStopped as stop:
        return f"DURDU: {stop}; yazma tamamlanmadı."
    except Exception as e:
        return f"HATA (UI Yazma): {e}"


def smooth_drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.35) -> str:
    """İnsan benzeri yumuşak sürükle-bırak işlemi."""
    if pyautogui is None:
        return "HATA: pyautogui yüklü değil."
    try:
        with own_input():
            pyautogui.moveTo(x1, y1, duration=0.15, tween=pyautogui.easeOutQuad)
            pyautogui.dragTo(x2, y2, duration=duration, button="left", tween=pyautogui.easeInOutQuad)
        return f"SÜRÜKLENDİ: ({x1}, {y1}) -> ({x2}, {y2})"
    except Exception as e:
        return f"HATA (Sürükleme): {e}"