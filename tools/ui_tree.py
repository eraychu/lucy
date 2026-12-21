import time
from core.jarvis_log import swallowed as _swallowed
import ctypes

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


def _focus_free() -> bool:
    """`hands.focus_free` (default OFF until the live rehearsal passes): named controls are first handled by `tools/uia_hands.py`
    (UIA patterns, then the pointer / keys through `input_hands` with pointer return and give-back; no pyautogui, no
    clipboard). Off = the old pyautogui path below, unchanged."""
    try:
        from core import config

        return bool(config.get("hands.focus_free"))
    except Exception:
        _swallowed()
        return False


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


def _root_control(window="", need_front=False):
    """(control, error text). `window` (title substring, 0x handle or pid-less spec) is resolved to ONE real window by
    the hands layer (`tools.hands.resolve_window`: on-screen, with content, not a frame; equally real ones are listed,
    never guessed); no `window` = the foreground window. `need_front`: a window that will receive clicks / typing is
    fronted and verified first, else the call stops (input must not land in another window)."""
    if auto is None:
        return None, "HATA: uiautomation kütüphanesi yüklü değil."
    if window in (None, ""):
        fg = auto.GetForegroundControl()
        return (fg, "") if fg else (None, "Aktif pencere bulunamadı.")
    from tools import hands

    res = hands.resolve_window(window)
    if res.ambiguous:
        return None, hands.ambiguity_text(res)
    if res.win is None:
        return None, "\n".join(p for p in (f"pencere bulunamadı: {str(window)[:60]}", hands.windows_block(window)) if p)
    if need_front:
        _win, ok, detail = hands.focus_resolved(res.win)
        if not ok:
            return None, f"YAPILMADI — hedef pencere öne alınamadı ({detail}); eylem yapılmadı"
    ctrl = auto.ControlFromHandle(res.win.hwnd)
    return (ctrl, "") if ctrl else (None, f"pencere {res.win.label()} arayüz ağacı sunmuyor")


def inspect_ui_tree(max_items: int = 45, max_depth: int = 6, window: str = "") -> str:
    """Aktif (ya da `window` ile seçilen) penceredeki etkileşimli buton, sekme ve metin kutularını koordinatlarıyla listeler."""
    if auto is None:
        return "HATA: uiautomation kütüphanesi yüklü değil."
    try:
        fg, err = _root_control(window)
        if not fg:
            return err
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


def _fold_en(text: str) -> str:
    return text.replace("\u0130", "i").casefold().replace("\u0307", "")


def _fold_tr(text: str) -> str:
    return text.replace("\u0130", "i").replace("I", "ı").lower()


def _scan_controls(target_name: str, prefer_edit: bool = False, max_depth: int = 7, root=None):
    """Single-pass UIA scan: (best_ctrl_or_none, exact_count_at_best_tier, similar_names)."""
    needle = str(target_name or "").strip()
    if not needle:
        return None, 0, []
    fg = root if root is not None else (auto.GetForegroundControl() if auto is not None else None)
    try:
        has_children = fg is not None and callable(getattr(fg, "GetChildren", None))
    except Exception:  # noqa: BLE001 — unusual root stub falls back cleanly
        _swallowed()
        has_children = False
    if not has_children:
        return None, 0, []

    n_en, n_tr = _fold_en(needle), _fold_tr(needle)
    w_en, w_tr = n_en.split(), n_tr.split()
    best_ctrl = None
    best_score = -1
    exact_count = 0
    similar: list[str] = []
    seen_similar: set[str] = set()

    def _walk(ctrl, depth):
        nonlocal best_ctrl, best_score, exact_count
        if depth > max_depth:
            return
        try:
            name = (ctrl.Name or "").strip()
            ctype = ctrl.ControlTypeName
            rect = ctrl.BoundingRectangle
            eligible = (not prefer_edit) or (ctype in _EDIT_TYPES)
            if eligible and rect and rect.width() > 2 and rect.height() > 2 and name:
                l_en, l_tr = _fold_en(name), _fold_tr(name)
                if l_en == n_en or l_tr == n_tr:
                    score = 100 if (prefer_edit or ctype in _CLICKABLE_TYPES) else 90
                    if score > best_score:
                        best_score = score
                        best_ctrl = ctrl
                        exact_count = 1
                    elif score == best_score:
                        exact_count += 1
                elif all(w in l_en for w in w_en) or all(w in l_tr for w in w_tr):
                    if l_tr not in seen_similar:
                        seen_similar.add(l_tr)
                        similar.append(name)
            for child in ctrl.GetChildren():
                _walk(child, depth + 1)
        except Exception:  # noqa: BLE001 — a stub/provider node error must not break the walk
            _swallowed()

    _walk(fg, 0)
    return (best_ctrl if exact_count == 1 else None), exact_count, similar


def _format_not_found(target_name: str, prefer_edit: bool, window: str, exact_count: int, similar: list[str]) -> str:
    what = "metin kutusu" if prefer_edit else "UI öğesi"
    if exact_count > 1:
        return (f"YAPILMADI — '{target_name}' için birden fazla eşleşen {what} var ({exact_count} adet); "
                "tahmin etmedim, Eray'a sor.")
    if similar:
        return (f"BULUNAMADI: '{target_name}' tam eşleşmedi; benzerleri: {', '.join(similar[:5])}. "
                "Tahmin etmedim, tam adıyla seç veya Eray'a sor.")
    return f"BULUNAMADI: '{target_name}' isimli {what} {'seçilen' if window else 'aktif'} pencerede yok."


def _find_control_by_name(target_name: str, prefer_edit: bool = False, max_depth: int = 7, root=None):
    """Exact stripped case-insensitive name match only; a tie at the best tier refuses to guess (None)."""
    if auto is None:
        return None
    ctrl, _exact_count, _similar = _scan_controls(target_name, prefer_edit=prefer_edit, max_depth=max_depth, root=root)
    return ctrl


_DEFAULT_FIND_CONTROL = _find_control_by_name


def _control_not_found_message(target_name: str, prefer_edit: bool = False, window: str = "", root=None,
                               max_depth: int = 7) -> str:
    _ctrl, exact_count, similar = _scan_controls(target_name, prefer_edit=prefer_edit, max_depth=max_depth, root=root)
    return _format_not_found(target_name, prefer_edit, window, exact_count, similar)


def _resolve_control(target_name: str, prefer_edit: bool = False, window: str = "", root=None, max_depth: int = 7):
    """Single-pass lookup -> (ctrl, err). Respects monkeypatched `_find_control_by_name` in tests."""
    if _find_control_by_name is _DEFAULT_FIND_CONTROL:
        if auto is None:
            return None, _format_not_found(target_name, prefer_edit, window, 0, [])
        ctrl, exact_count, similar = _scan_controls(target_name, prefer_edit=prefer_edit, max_depth=max_depth, root=root)
        if ctrl is not None:
            return ctrl, ""
        return None, _format_not_found(target_name, prefer_edit, window, exact_count, similar)
    ctrl = _find_control_by_name(target_name, prefer_edit=prefer_edit, max_depth=max_depth, root=root)
    if ctrl is not None:
        return ctrl, ""
    return None, _control_not_found_message(target_name, prefer_edit=prefer_edit, window=window, root=root,
                                            max_depth=max_depth)


def click_ui_element(target_name: str, double_click: bool = False, right_click: bool = False, window: str = "") -> str:
    """Ekrandaki buton, sekme, menü veya bağlantıyı isimle bulup tam merkezine tıklar (`window`: hedef pencere)."""
    if auto is None:
        return "HATA: uiautomation yüklü değil."
    if _focus_free():
        from tools import uia_hands

        return uia_hands.click(target_name, double_click, right_click, window)
    try:
        root, err = _root_control(window, need_front=True)
        if root is None:
            return err
        ctrl, msg = _resolve_control(target_name, prefer_edit=False, window=window, root=root)
        if ctrl is None:
            return msg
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


def type_into_ui_element(target_name: str, text: str, press_enter: bool = False, clear_first: bool = True,
                         window: str = "") -> str:
    """Metin kutusunu isimle bulur, odaklar ve içine metni yazar (`window`: hedef pencere, önce öne alınır)."""
    if auto is None:
        return "HATA: uiautomation yüklü değil."
    if _focus_free():
        from tools import uia_hands

        return uia_hands.type_text(target_name, text, press_enter, clear_first, window)
    try:
        root, err = _root_control(window, need_front=True)
        if root is None:
            return err
        ctrl, msg = _resolve_control(target_name, prefer_edit=True, window=window, root=root)
        if ctrl is None:
            return msg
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
