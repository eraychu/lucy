"""Her per-game notes (design s.2 "Learn"): one page per exe under her own space `Lucy Notları/Oyunlar/<her title>.md`.

Only she writes the pages (`write` is called by her `oyun_notu` hand while she plays, and by the `"oyun_notu"` field of her
life-loop decision while she watches HIS game, `core/mind/speak_timing`; nothing else): code never puts lessons, score
summaries or anything of its own into a page (ADR-073, "diary is not a tool"). The only thing code records is
engineering in the index `_oyunlar.json` (exe -> page, measured step lengths).

Safety: every path is checked by realpath to lie strictly under the games folder (a planted junction / `..` / drive path
is refused), titles are reduced to a plain file name, writes are atomic (temp file + `os.replace`), nothing is deleted.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import tempfile
import threading
import time
from pathlib import Path

FOLDER = "Oyunlar"
INDEX = "_oyunlar.json"
WRITE_MAX = 30000          # engineering: one write's size (characters)
STEP_KEEP = 20             # measured step lengths remembered per exe (engineering: index size)
_LOCK = threading.RLock()
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')   # file-name format cleanup (not intent detection)


def _base(create: bool = False) -> Path | None:
    """The games folder, or None when her own space is unavailable or the folder resolves outside it."""
    from core import own_space

    notes = own_space.notes_dir(create)
    if notes is None:
        return None
    d = notes / FOLDER
    if create:
        d.mkdir(parents=True, exist_ok=True)
    if not _under(d, notes):
        return None
    return d


def _under(p: Path | str, base: Path | str) -> bool:
    try:
        rb = os.path.normcase(os.path.realpath(str(base)))
        rp = os.path.normcase(os.path.realpath(str(p)))
        return rp != rb and os.path.commonpath([rb, rp]) == rb
    except (OSError, ValueError):
        return False


def exe_key(exe: str) -> str:
    return os.path.basename(str(exe or "").replace("\\", "/")).strip().lower()


TITLE_SEPS = (" — ", " – ", " - ", " | ")   # a window title is "<game> <sep> <state / app>": the part before the first one
TITLE_STEM_MAX = 40


def title_stem(title: str) -> str:
    """What identifies the GAME in a window title: the text before the first separator, digits dropped (a score or a level
    in the title must not make a new game), lower-cased. "" when nothing usable remains. Format work only."""
    t = str(title or "")
    cut = min((t.find(sep) for sep in TITLE_SEPS if sep in t), default=-1)
    if cut > 0:
        t = t[:cut]
    t = re.sub(r"\d+", " ", _BAD.sub(" ", t))
    return " ".join(t.split()).strip(" .:-").lower()[:TITLE_STEM_MAX].strip()


def game_key(exe: str, title: str = "") -> str:
    """The key of one game's page: the exe, plus the title stem when there is one (every Python / Tk / pygame game is
    `python.exe`: the exe alone would give them all one page). Without a title the key is the exe's, as before."""
    key = exe_key(exe)
    stem = title_stem(title)
    return f"{key}|{stem}" if key and stem else key


def _default_stem(key: str) -> str | None:
    """A page name from a key when she gave no title: the game's title stem for a composite key, else the exe's name."""
    exe, _, stem = key.partition("|")
    return safe_title(stem) or safe_title(os.path.splitext(exe)[0])


def safe_title(title: str) -> str | None:
    """A plain file stem from her title, or None when nothing usable remains."""
    t = _BAD.sub(" ", str(title or ""))
    t = " ".join(t.split()).strip(" .")
    if t.lower().endswith(".md"):
        t = t[:-3].strip(" .")
    if not t or t.lower() in _RESERVED:
        return None
    return t[:60].strip(" .") or None


# ------------------------------------------------------------------ index
def _read_index(d: Path) -> dict:
    try:
        with open(d / INDEX, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) and isinstance(data.get("exes"), dict) else {"exes": {}}
    except (OSError, ValueError):
        return {"exes": {}}


def _atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".part", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_index(d: Path, data: dict) -> None:
    _atomic(d / INDEX, json.dumps(data, ensure_ascii=False, indent=1))


def _page_path(d: Path, entry: dict) -> Path | None:
    name = str(entry.get("page") or "")
    if not name or os.path.basename(name) != name:
        return None
    p = d / name
    return p if _under(p, d) else None


# ------------------------------------------------------------------ reading
def page_for(exe: str) -> dict | None:
    """{"title", "file", "size", "updated"} for this exe's page, or None."""
    with _LOCK:
        d = _base()
        if d is None or not d.exists():
            return None
        entry = _read_index(d)["exes"].get(exe_key(exe))
        p = _page_path(d, entry) if entry else None
        if p is None or not p.is_file():
            return None
        st = p.stat()
        return {"title": str(entry.get("title") or p.stem), "file": p.name, "size": _chars(p), "updated": st.st_mtime}


def _chars(p: Path) -> int:
    try:
        return len(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return 0


def read_full(exe: str) -> str | None:
    with _LOCK:
        d = _base()
        entry = _read_index(d)["exes"].get(exe_key(exe)) if d is not None and d.exists() else None
        p = _page_path(d, entry) if entry else None
        if p is None or not p.is_file():
            return None
        try:
            return p.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return None


def read_bounded(exe: str, max_chars: int | None = None) -> tuple[str, str]:
    """(text for the prompt, fact). The page is cut to `max_chars` (play.notes_max_chars) from the start; when it is
    longer, the fact says so (shortening it is hers). No page -> ("", "")."""
    if max_chars is None:
        from core import config

        max_chars = int(config.get("play.notes_max_chars"))
    text = read_full(exe)
    if text is None:
        return "", ""
    if len(text) <= max_chars:
        return text, ""
    return text[:max_chars], (f"Bu oyunun notu {len(text)} karakter; isteme ilk {max_chars} karakteri girdi, "
                              f"gerisi görünmüyor.")


def step_len(exe: str) -> float | None:
    """Median of the measured step lengths (s) kept for this exe, or None."""
    with _LOCK:
        d = _base()
        if d is None or not d.exists():
            return None
        vals = [float(v) for v in (_read_index(d)["exes"].get(exe_key(exe)) or {}).get("step_secs", [])
                if isinstance(v, (int, float))]
    return round(statistics.median(vals), 1) if vals else None


def summary_fact(exe: str, title: str = "") -> str:
    """Start-result fact: whether she has notes for this game (exe + title stem) and how long her steps measured."""
    key = game_key(exe, title)
    pg = page_for(key)
    sl = step_len(key)
    parts = [f"Bu oyun için notun var: {pg['title']} ({pg['size']} karakter)." if pg else "Bu oyun için notun yok."]
    parts.append(f"Önceki adımların ölçülen uzunluğu: {sl} sn." if sl is not None else "Adım uzunluğu ölçülmedi.")
    return " ".join(parts)


# ------------------------------------------------------------------ writing (her hand only)
def write(exe: str, title: str, text: str, mode: str = "yaz", now: float | None = None) -> str:
    """Her `oyun_notu`. `yaz`: the page becomes `text` (atomic replace). `ekle`: a dated line is appended. Returns a fact."""
    key = exe_key(exe)
    if not key:
        return "Not yazılmadı: oyunun programı belli değil."
    if mode not in ("yaz", "ekle"):
        return "Not yazılmadı: eylem 'yaz' ya da 'ekle' olabilir."
    body = str(text or "")
    if not body.strip():
        return "Not yazılmadı: metin boş."
    if len(body) > WRITE_MAX:
        return f"Not yazılmadı: metin {len(body)} karakter; bir seferde en çok {WRITE_MAX}."
    with _LOCK:
        d = _base(create=True)
        if d is None:
            return "Not yazılmadı: kendi alanın şu an kullanılamıyor."
        data = _read_index(d)
        entry = data["exes"].get(key) or {}
        stem = safe_title(title) or safe_title(entry.get("title")) or _default_stem(key)
        if not stem:
            return "Not yazılmadı: sayfa başlığından geçerli bir dosya adı çıkmadı."
        page = d / f"{stem}.md"
        if not _under(page, d):
            return "Not yazılmadı: sayfa yolu kendi alanının dışına çıkıyor."
        if mode == "ekle":
            old = page.read_text(encoding="utf-8") if page.is_file() else ""
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))
            new = (old if not old or old.endswith("\n") else old + "\n") + f"- {stamp}: {body.strip()}\n"
        else:
            new = body if body.endswith("\n") else body + "\n"
        _atomic(page, new)
        entry.update({"page": page.name, "title": stem, "updated": now if now is not None else time.time()})
        data["exes"][key] = entry
        _write_index(d, data)
    return f"Not yazıldı: {stem} ({'eklendi' if mode == 'ekle' else 'sayfa yenilendi'}, {len(new)} karakter)."


def record_step_len(exe: str, sec: float) -> None:
    """Engineering: remember how long a step took for this exe (index only; never touches a page)."""
    key = exe_key(exe)
    if not key or not isinstance(sec, (int, float)) or sec <= 0:
        return
    with _LOCK:
        d = _base(create=True)
        if d is None:
            return
        data = _read_index(d)
        entry = data["exes"].setdefault(key, {})
        vals = [v for v in entry.get("step_secs", []) if isinstance(v, (int, float))]
        vals.append(round(float(sec), 2))
        entry["step_secs"] = vals[-STEP_KEEP:]
        _write_index(d, data)
