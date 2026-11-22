"""Lucy notices Eray looking into her own space (Y2 T3, ADR-059): diary, works, archive, notes.

Edge-triggered on `screen.state` (published only from the omni tick, which stops while capture is paused). Reads the
titles already in the Screen State snapshot (foreground + the top window per monitor), never a fresh foreground read.
Format work only (no keyword decisions, ADR-043) — a title matches when it carries:
  (a) a full path under the own root (Notepad/VS Code "full path in title", Explorer address-in-title);
  (b) an Explorer window (process explorer.exe) whose title is a D6 folder name or a distinctive work folder name
      (`Lucy - <ad>`) that exists in her works folder;
  (c) the distinctive diary file name `Lucy Günlüğü YYYY-MM-DD` of a diary file that exists.
Bare work file names (`notlar.txt`, `siir.md`) never match (critic YUKSEK 3): Eray's own files must not read as
snooping. Accepted blind spots: a work opened by a bare file name, reads via a preview pane, a same-named D6 folder
elsewhere in Explorer (names are distinctive).

Privacy: skips entirely while `alan.v1` is off, omni capture is paused (call / sensitive window) or its state is
unreadable; every candidate title is re-checked with omni's sensitive rule. Window/process ids are queried only
after a title matched. Unmatched titles are never stored or logged; the matched item title is the only thing logged
or passed to the emotion core.

Not Eray: Lucy's own windows/process, and an item Lucy opened herself (`own_space.note_self_open` from
`tools/local.open_target`) — suppressed for the life of the window that appears for it (critic YUKSEK 2).
Dedupe: one appraisal per (item, live window); the set holds only live hwnds of matched items (pruned against
`window_state.list_windows`), so alt-tabbing back is not a new look and closing/reopening is (no cooldown, ADR-044).
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

_LOCK = threading.RLock()
# item key -> {hwnd: "eray" | "self"}; only matched items, only live windows (pruned on each match pass).
_SEEN: dict[str, dict[int, str]] = {}
_S: dict = {"kuruldu": False}
_TITLE_MAX = 200   # perception/screen_state.update cuts fg / monitor titles to this length

_SEP_RE = re.compile(r"\s+[-–—|]\s+")
_EXPLORER_SUFFIX_RE = re.compile(r"\s+[-–—]\s+(?:file explorer|dosya gezgini)$", re.I)
_EXPLORER_TABS_RE = re.compile(r"\s+(?:and \d+ more tabs?|ve \d+ sekme daha)$", re.I)
_DIARY_IN_TITLE_RE = re.compile(r"Lucy Günlüğü (\d{4}-\d{2}-\d{2})(?:\.md)?(?![\w-])")


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "own_space_watch", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _norm(s: str) -> str:
    return " ".join(str(s or "").split())


# ---------------------------------------------------------------- gates
def _omni_paused() -> bool:
    """Capture paused (call / sensitive window) — or its state cannot be read (fail closed = paused)."""
    try:
        from perception import omni_watch

        return bool(omni_watch._state.get("paused"))
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return True


def _sensitive(title: str) -> bool:
    try:
        from perception import omni_watch

        return bool(omni_watch._sensitive_reason(title))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return True


# ---------------------------------------------------------------- title -> item (format work)
def _item(kind: str, path: Path, sub: str, baslik: str) -> dict:
    return {"key": os.path.normcase(str(path)), "path": path, "sub": sub, "baslik": baslik, "kind": kind}


def _work_sub(folder: str) -> tuple[str, str]:
    """(sub, title) of a work folder from the index (single authority); unknown -> finished work."""
    try:
        from core import own_space

        e = own_space.index().get("eserler", {}).get(folder)
        if not isinstance(e, dict):
            e = own_space.scan().get("eserler", {}).get(folder)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        e = None
    if not isinstance(e, dict):
        return "eser", folder
    return ("eser_bitmedi" if e.get("durum") == "bitmedi" else "eser"), _norm(e.get("ad") or folder)


def _classify(root: Path, rel: list[str]) -> dict | None:
    """Item for a path under the root given as its components (rel[0] = top folder). Requires the item on disk."""
    from core import own_space

    if not rel:
        return _item("kok", root, "diger", "kendi alanı")
    top = rel[0]
    top_path = root / top
    if not top_path.exists():
        return None
    if top == own_space.GUNLUK:
        if len(rel) >= 2 and (top_path / rel[1]).is_file() and own_space.DIARY_RE.match(rel[1]):
            p = top_path / rel[1]
            return _item("gunluk", p, "gunluk", p.stem)
        return _item("gunluk", top_path, "gunluk", own_space.GUNLUK)
    if top == own_space.ESERLER:
        if len(rel) >= 2 and (top_path / rel[1]).exists():
            sub, ad = _work_sub(rel[1])
            return _item("eser", top_path / rel[1], sub, ad)
        return _item("eser", top_path, "eser", own_space.ESERLER)
    if top == own_space.ARSIV:
        return _item("arsiv", top_path, "arsiv", own_space.ARSIV)
    if top == own_space.NOTLAR:
        return _item("notlar", top_path, "diger", own_space.NOTLAR)
    return None   # some other file in the root (not one of her four folders): not part of her own space's meaning


def _from_full_path(title: str, root: Path) -> dict | None:
    """(a) the title carries a full path under the root."""
    r = str(root).rstrip("\\/")
    i = title.casefold().find(r.casefold())
    if i < 0:
        return None
    rest = title[i + len(r):]
    if rest and rest[0] not in "\\/":
        # "...\Lucy2" is not the root; only an end, a separator or a title suffix may follow it.
        if not _SEP_RE.match(rest):
            return None
        rest = ""
    # Longest existing prefix first: a work folder name itself carries " - " (`Lucy - <ad>`), and the window suffix
    # (" - Notepad") follows the path.
    cuts = [rest] + [rest[:m.start()] for m in reversed(list(_SEP_RE.finditer(rest)))]
    split = [[p for p in re.split(r"[\\/]+", c) if p] for c in cuts]
    if any(p in (".", "..") for parts in split for p in parts):
        return None
    # Deepest existing path in the title (what Lucy may have opened: a file inside a folder item).
    src = next((root.joinpath(*parts) for parts in split if parts and root.joinpath(*parts).exists()), None)
    best: list[str] = []
    for parts in split:
        if len(parts) >= 2 and (root / parts[0] / parts[1]).exists():
            it = _classify(root, parts[:2])
            break
        best = parts
    else:
        it = _classify(root, best[:1])
    if it is not None and src is not None:
        it["src"] = src
    return it


def _from_explorer_name(title: str, root: Path) -> dict | None:
    """(b) an Explorer title equal to a D6 folder name or an existing distinctive work folder (`Lucy - <ad>`)."""
    from core import own_space

    t = _EXPLORER_TABS_RE.sub("", _EXPLORER_SUFFIX_RE.sub("", title)).strip()
    if t in own_space.KLASORLER:
        return _classify(root, [t])
    if t.startswith(own_space.ESER_ONEKI):
        w = own_space.works_dir()
        if w is not None and (w / t).is_dir():
            return _classify(root, [own_space.ESERLER, t])
    return None


def _from_diary_name(title: str, root: Path) -> dict | None:
    """(c) the distinctive diary file name of an existing diary file."""
    from core import own_space

    m = _DIARY_IN_TITLE_RE.search(title)
    if not m:
        return None
    name = f"{own_space.GUNLUK} {m.group(1)}.md"
    return _classify(root, [own_space.GUNLUK, name]) if (root / own_space.GUNLUK / name).is_file() else None


def match_title(title: str, root: Path) -> tuple[dict | None, bool]:
    """(item, needs_explorer): the item a window title points at, and whether only an Explorer window may count."""
    t = _norm(title)
    if not t:
        return None, False
    it = _from_full_path(t, root) or _from_diary_name(t, root)
    if it is not None:
        return it, False
    it = _from_explorer_name(t, root)
    return it, it is not None


# ---------------------------------------------------------------- windows
def _windows() -> dict:
    try:
        from tools import window_state

        return {int(h): _norm(t) for h, t in window_state.list_windows().items()}
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return {}


def _proc(hwnd: int) -> tuple[int, str]:
    try:
        from tools.close_app import _proc_name

        return _proc_name(hwnd)
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return 0, ""


def _own_window(hwnd: int, title: str, pid: int) -> bool:
    try:
        from tools import window_state

        if window_state.is_own_title(title):
            return True
    except ImportError:
        _swallowed()
    if pid and pid == os.getpid():
        return True
    try:
        from tools.close_app import _own_hwnds

        return hwnd in _own_hwnds()
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return False


def _appraise(it: dict) -> None:
    try:
        from soul import affect

        affect.appraise(affect.AffectEvent("kurcalama", sub=it["sub"], intensity=1.0, text=it["baslik"]))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()


# ---------------------------------------------------------------- event
def check(titles) -> list[dict]:
    """One pass over the visible titles (foreground + per monitor). Returns the items appraised (as Eray's look)."""
    try:
        from core import own_space
    except ImportError:
        return []
    if not own_space.enabled() or _omni_paused():
        return []
    ts = []
    for t in titles:
        t = _norm(t)
        if t and t not in ts:
            ts.append(t)
    if not ts or any(_sensitive(t) for t in ts):
        return []   # a call / sensitive window is visible: nothing is read
    root = own_space.root()
    if root is None:
        return []
    found = []
    for t in ts:
        it, explorer_only = match_title(t, root)
        if it is not None:
            found.append((t, it, explorer_only))
    if not found:
        return []
    live = _windows()
    out: list[dict] = []
    with _LOCK:
        for k in list(_SEEN):
            _SEEN[k] = {h: v for h, v in _SEEN[k].items() if h in live}
            if not _SEEN[k]:
                del _SEEN[k]
        for t, it, explorer_only in found:
            hwnds = [h for h, lt in live.items() if lt[:_TITLE_MAX] == t]   # snapshot titles are cut to this
            seen = _SEEN.setdefault(it["key"], {})
            new = [h for h in hwnds if h not in seen]
            if not hwnds or len(new) < len(hwnds):
                if not seen:
                    del _SEEN[it["key"]]
                continue   # window gone, or this look was already counted / was Lucy's own
            h = new[0]
            pid, exe = _proc(h)
            if _own_window(h, t, pid):
                continue
            if explorer_only and exe != "explorer.exe":
                continue
            # Lucy may have opened a file inside the item (a work file, a note): either path is her own open.
            if own_space.self_opened(str(it["path"])) or ("src" in it and own_space.self_opened(str(it["src"]))):
                seen[h] = "self"
                continue
            seen[h] = "eray"
            out.append(it)
    for it in out:
        _log("info", f"kendi alanına bakıldı: {it['sub']} «{it['baslik'][:60]}»")
        _appraise(it)
    return out


def _on_screen_state(**_p) -> None:
    try:
        from perception import screen_state

        snap = screen_state.snapshot()
        check([snap.fg, *(t for _n, t in snap.monitors)])
    except (ImportError, AttributeError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()


def install() -> None:
    """Once per process (`own_space.install`): the `screen.state` subscription (idempotent in the bus too)."""
    with _LOCK:
        if _S["kuruldu"]:
            return
        try:
            from core import bus

            bus.subscribe(bus.SCREEN_STATE, _on_screen_state, module="own_space_watch")
            _S["kuruldu"] = True
        except (ImportError, ValueError, AttributeError):
            _swallowed()


def _reset_for_tests() -> None:
    with _LOCK:
        _SEEN.clear()
