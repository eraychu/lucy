"""Body knowledge: what each clip of the animation pack REALLY shows (read side; the writer is tools/gesture_catalog.py).

The clip names of the pack can be unrelated to what the clip shows. `config/gesture_catalog.json` is produced by
LOOKING (the clip rendered off-screen on Lucy's model, described by the vision model), not by naming. The runtime
only reads it:

  * an action id has a *current* entry when the clip it plays today (the avatar's `ACTION_CLIPS` -> `CLIPS` tables) is
    the clip that was described and that clip's bytes in the pack still hash the same. A replaced or edited clip, a
    remapped id or a missing catalogue = no entry = the id is NOT used spontaneously (an explicit request by Eray
    still plays it; that path never asks this module);
  * what a clip suits (`fit`, per runtime emotion label, 0..1) was decided at catalogue-build time by the model, so no
    word list lives in code;
  * a move Eray switched off (`config/body_off.json` "kapali", by action id or clip key) has no entry either, and
    `jarvis_bridge.send_action` skips it for every non-user source; the frontend's own pickers read `off_clips()`
    through `/api/body-off`.

Her own KEPT moves (`core/mind/own_moves`, ids `own_*`) are merged into `current()` with the same entry shape, so every
chooser offers them like a pack clip; an imported move's text is external content and is replaced by a neutral
placeholder until `observed()` (the later vision "look" slice) describes it.

Everything here is a pure reader with an mtime cache; nothing runs on a timer and nothing is written.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import threading
from pathlib import Path
from typing import Any

from core.jarvis_log import swallowed as _swallowed

ROOT = Path(__file__).resolve().parent.parent.parent
CATALOG_PATH = ROOT / "config" / "gesture_catalog.json"
PACK_PATH = ROOT / "frontend" / "animations" / "animations.pak"
AVATAR_JS = ROOT / "frontend" / "js" / "avatar.js"
OFF_PATH = ROOT / "config" / "body_off.json"   # the one switch-off list (hand-edited; see its "note")

# The runtime's emotion labels (soul.mood.avatar_emotion / lucy_presence._EMO_MAP values).
EMOTIONS = ("happy", "sad", "angry", "surprised", "relaxed", "shy", "smug", "neutral")
KINDS = ("jest", "abartili", "durus")     # upper-body gesture / acrobatic or big / posture or location change
FIT_MIN = 0.25                            # below this a clip does not suit that feeling (engineering, not a gate on time)
SCHEMA = 2
_MAGIC = 0x50414B52

_LOCK = threading.Lock()
_cache: dict[str, Any] = {}
_override: dict[str, Any] | None = None   # tests: in-memory catalogue, every entry counts as current


# ----------------------------------------------------------------------------- pack / frontend facts

def pack_clip_hashes(pack: Path | None = None) -> dict[str, str]:
    """Content hash of every clip in the RKAP pack (name, duration, bone set and the raw key data), keyed by clip key.
    The same function serves the builder and the runtime, so a replaced clip is detected as stale."""
    path = Path(pack or PACK_PATH)
    raw = path.read_bytes()
    magic, _ver, _flags, json_len = struct.unpack_from("<IHHI", raw, 0)
    if magic != _MAGIC:
        raise ValueError("not an RKAP pack")
    index = json.loads(raw[12:12 + json_len].decode("utf-8"))
    base = (12 + json_len + 3) & ~3
    out: dict[str, str] = {}
    for key, clip in index.get("clips", {}).items():
        h = hashlib.sha256()
        h.update(f"{key}|{clip.get('n')}|{clip.get('d')}".encode("utf-8"))
        counts = [c for _o, c in clip.get("t", [])]
        for off, n in clip.get("t", []):
            h.update(raw[base + off: base + off + 4 * n])
        for bone in sorted(clip.get("r", {})):
            ti, off = clip["r"][bone]
            h.update(bone.encode("utf-8"))
            h.update(raw[base + off: base + off + 8 * counts[ti]])
        if clip.get("p"):
            ti, off = clip["p"]
            h.update(raw[base + off: base + off + 12 * counts[ti]])
        out[key] = h.hexdigest()[:16]
    return out


def _js_block(src: str, name: str) -> dict[str, str]:
    m = re.search(rf"const {name}\s*=\s*\{{(.*?)\n\}};", src, re.S)
    return dict(re.findall(r"(\w+)\s*:\s*'([^']+)'", m.group(1))) if m else {}


def frontend_map(js: Path | None = None) -> dict[str, str]:
    """Action id -> clip key, from the avatar's own tables (`ACTION_CLIPS` -> `CLIPS`): the list of clips the avatar
    can play. Format work on the frontend source, not meaning."""
    src = Path(js or AVATAR_JS).read_text(encoding="utf-8")
    clips = _js_block(src, "CLIPS")
    return {aid: clips[ck] for aid, ck in _js_block(src, "ACTION_CLIPS").items() if ck in clips}


# ----------------------------------------------------------------------------- loading

def _stat(p: Path) -> tuple[int, int]:
    try:
        st = p.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return (0, 0)


def raw_catalog(path: Path | None = None) -> dict[str, Any]:
    """The catalogue file as written (empty dict when absent or unreadable)."""
    p = Path(path or CATALOG_PATH)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def off_list(path: Path | None = None) -> dict[str, str]:
    """`config/body_off.json` "kapali": action id or clip key -> why it is switched off ({} when absent/unreadable).
    An entry here is never offered to her and never played on her own (or the conversation brain's) choice."""
    p = Path(path or OFF_PATH)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    k = d.get("kapali") if isinstance(d, dict) else None
    return {str(a): str(b) for a, b in k.items()} if isinstance(k, dict) else {}


def off_reason(gid: str) -> str:
    """Why an action id is switched off (its own entry or its clip's), "" when it is not."""
    g = str(gid or "")
    off = off_list()
    if not off:
        return ""
    if g in off:
        return off[g]
    try:
        clip = frontend_map().get(g, "")
    except (OSError, UnicodeDecodeError):
        _swallowed()
        clip = ""
    return off.get(clip, "") if clip else ""


def off_clips() -> list[str]:
    """Clip keys the frontend's own pickers must skip: the listed clip keys, and the clip of a listed id unless another
    id that is not off still plays it (cartwheel off, turn_around on: both play Spin.vrma)."""
    off = off_list()
    try:
        fm = frontend_map()
    except (OSError, UnicodeDecodeError):
        _swallowed()
        fm = {}
    live = {c for a, c in fm.items() if a not in off}
    return sorted({k for k in off if k.startswith("animations/")} | {fm[k] for k in off if k in fm and fm[k] not in live})


def _build_current() -> dict[str, dict[str, Any]]:
    cat = raw_catalog()
    if not cat or cat.get("schema") != SCHEMA:
        return {}
    clips = cat.get("clips") or {}
    actions = cat.get("actions") or {}
    try:
        hashes = pack_clip_hashes()
    except (OSError, ValueError, struct.error):
        _swallowed()
        return {}
    try:
        now_map = frontend_map()
    except (OSError, UnicodeDecodeError):
        _swallowed()
        now_map = dict(actions)           # no frontend source: trust the recorded mapping, the hash still guards
    off = off_list()
    out: dict[str, dict[str, Any]] = {}
    for aid, clip_key in actions.items():
        e = clips.get(clip_key)
        if not e or now_map.get(aid) != clip_key or hashes.get(clip_key) != e.get("hash"):
            continue
        if aid in off or clip_key in off:
            continue                      # switched off (config/body_off.json): not hers to pick
        out[aid] = {**e, "id": aid, "clip": clip_key, "name": (e.get("names") or {}).get(aid) or {}}
    return out


_OWN_LATEST = re.compile(r"^own_[a-z0-9_]{1,40}\.json$")   # the latest KEPT copy of a move (history files carry `.r<n>`)
IMPORT_DOES = "İçe aktarılmış bir hareket; ne yaptığı henüz görülüp betimlenmedi."
IMPORT_SHORT = "içe aktarılmış hareket (henüz izlenmedi)"
IMPORT_DID = "içe aktarılmış bir hareketi oynattın"


def _own_sig() -> tuple:
    """Signature of her move library (name, mtime, size of every kept latest file): a move kept, replaced, deleted or
    restored changes it, so the catalogue follows without a restart. Empty when the library cannot be listed."""
    try:
        from core.mind import own_moves

        out = []
        with os.scandir(own_moves.root()) as it:
            for de in it:
                if _OWN_LATEST.match(de.name):
                    st = de.stat()
                    out.append((de.name, st.st_mtime_ns, st.st_size))
        return tuple(sorted(out))
    except (ImportError, OSError, ValueError):
        _swallowed()
        return ()


def observed(cid: str, rev: int) -> dict[str, Any] | None:
    """TODO(S8, the vision "look" slice): the description of an own move produced by LOOKING at it rendered (does, short,
    you_did, fit, kind, quiet_desk, feelings). None until that exists; an imported move is offered with a neutral
    placeholder until then, and a move she authored keeps her own words."""
    del cid, rev
    return None


OWN_FEELING_FIT = 0.8     # a feeling her script names but gives no number for
OWN_NEUTRAL_FIT = 0.5     # a move that names nothing: modest, so it still suits a plain moment (and only if quiet_desk)


def _own_fit(feelings: list[Any]) -> dict[str, float]:
    """The fit of a kept move of hers whose script gave no `meaning.fit`: each feeling it names (a runtime label or a
    Turkish word the `[ifade:]` tag reads, `lucy_presence._EMO_MAP`) fits 0.8; none named -> only a modest neutral fit. A
    move with an empty fit would suit no feeling and could never be picked by the pool or `candidates`."""
    try:
        from core.lucy_presence import _EMO_MAP
    except ImportError:
        _swallowed()
        _EMO_MAP = {}
    out: dict[str, float] = {}
    for f in feelings or ():
        word = str(f or "").strip().lower().replace(" ", "_")
        label = word if word in EMOTIONS else _EMO_MAP.get(word, "")
        if label in EMOTIONS:
            out[label] = OWN_FEELING_FIT
    return out or {"neutral": OWN_NEUTRAL_FIT}


def _build_own() -> dict[str, dict[str, Any]]:
    """Entries for her KEPT own moves, shaped like the pack entries (id, clip, name, does, short, you_did, kind, fit,
    quiet_desk, feelings ...). A move on `body_off.json` is left out like any other. An imported move's `meaning` is
    external content: its text, fit and flags never reach a prompt (placeholder; `observed()` may replace them)."""
    try:
        from core.mind import own_moves

        rows = [r for r in own_moves.list() if r.get("kept")]
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        return {}
    off = off_list()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        cid = str(r.get("id") or "")
        if not cid or cid in off:
            continue
        c = own_moves.get(cid)
        if not isinstance(c, dict):
            continue
        m: dict[str, Any] = c["meaning"] if isinstance(c.get("meaning"), dict) else {}
        rev = int(c.get("rev") or 0)
        author = str(c.get("author") or "")
        kind = str(m.get("kind") or "jest")
        e: dict[str, Any] = {
            "does": str(m.get("does") or ""), "short": str(m.get("short") or ""), "you_did": str(m.get("you_did") or ""),
            "feelings": list(m.get("feelings") or []), "fit": dict(m.get("fit") or {}),
            "kind": kind if kind in ("jest", "abartili") else "jest", "quiet_desk": bool(m.get("quiet_desk")),
        }
        if author != "import" and not e["fit"]:
            e["fit"] = _own_fit(e["feelings"])      # her script named a feeling but no number (or nothing): a sensible fit
        if author == "import":
            e.update(does=IMPORT_DOES, short=IMPORT_SHORT, you_did=IMPORT_DID, feelings=[], fit={}, kind="jest",
                     quiet_desk=False)          # never picked on a feeling; only chosen by id
            obs = observed(cid, rev)
            if isinstance(obs, dict):
                e.update({k: obs[k] for k in ("does", "short", "you_did", "feelings", "fit", "kind", "quiet_desk") if k in obs})
        h = hashlib.sha256(json.dumps(c, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        out[cid] = {**e, "id": cid, "clip": f"lucyclip:{cid}@{rev}", "name": {}, "names": {}, "hash": h,
                    "duration": c.get("duration_s"), "intensity": "", "model": "", "own": True, "rev": rev,
                    "author": author, "layer": c.get("layer")}
    return out


def current() -> dict[str, dict[str, Any]]:
    """Action id -> entry for every id whose clip is currently described (see the module docstring), plus her KEPT own
    moves (`core/mind/own_moves`; the cache signature includes the library folder)."""
    with _LOCK:
        if _override is not None:
            return _override
        sig = (_stat(CATALOG_PATH), _stat(PACK_PATH), _stat(AVATAR_JS), _stat(OFF_PATH))
        if _cache.get("sig") != sig:
            _cache["sig"], _cache["pak"] = sig, _build_current()
            _cache.pop("key", None)
        key = (sig, _own_sig())
        if _cache.get("key") != key:
            _cache["key"], _cache["cur"] = key, {**_build_own(), **_cache["pak"]}
        return _cache["cur"]


def install_for_tests(entries: dict[str, dict[str, Any]] | None) -> None:
    """Tests: use an in-memory catalogue (id -> entry, all counted current); None restores the file."""
    global _override
    with _LOCK:
        _override = None if entries is None else {k: {"id": k, **v} for k, v in entries.items()}
        _cache.clear()


def stale() -> list[str]:
    """Action ids the catalogue mentions but that are not current (replaced/edited clip, remapped id): for reports."""
    cat = raw_catalog()
    return sorted(set((cat.get("actions") or {})) - set(current()))


# ----------------------------------------------------------------------------- reading entries

def entry(gid: str) -> dict[str, Any] | None:
    return current().get(str(gid or ""))


def known(gid: str) -> bool:
    return entry(gid) is not None


def kind(gid: str) -> str:
    e = entry(gid)
    k = str((e or {}).get("kind") or "jest")
    return k if k in KINDS else "jest"


def fit(gid: str, emotion: str) -> float:
    """How well this clip suits a feeling, 0..1 (build-time judgement of the model; 0 for an unknown clip)."""
    e = entry(gid)
    if not e:
        return 0.0
    try:
        return max(0.0, min(1.0, float((e.get("fit") or {}).get(str(emotion), 0.0))))
    except (TypeError, ValueError):
        return 0.0


def quiet(gid: str) -> bool:
    """Fits a quiet moment at a desk (small, near the body); said by the model when it looked."""
    e = entry(gid)
    return bool(e and e.get("quiet_desk"))


def spontaneous_pool() -> list[str]:
    """Ids her body may pick on its own: described, a small upper-body gesture, quiet enough for a desk moment."""
    return [g for g, e in current().items() if e.get("quiet_desk") and kind(g) == "jest"]


def candidates(emotion: str) -> list[tuple[str, float]]:
    """(id, suitability) of the pool for a feeling; falls back to `neutral` suitability when nothing suits it."""
    pool = spontaneous_pool()
    for feel in (str(emotion or "neutral"), "neutral"):
        out = [(g, fit(g, feel)) for g in pool if fit(g, feel) >= FIT_MIN]
        if out:
            return out
    return []


def describe(gid: str) -> str:
    """One plain Turkish sentence of what the body does (empty when unknown)."""
    return str((entry(gid) or {}).get("does") or "")


def short(gid: str) -> str:
    e = entry(gid) or {}
    return str(e.get("short") or e.get("does") or "")


def did_phrase(gid: str) -> str:
    """The movement as her own recent past ("başını yana çevirip omuz silktin"); empty when unknown."""
    e = entry(gid) or {}
    return str(e.get("you_did") or "")


def offered(ids: list[str] | None = None) -> list[tuple[str, str]]:
    """(id, what the body does) for the ids she may be offered in the `[anim]` instruction: only described clips."""
    cur = current()
    ids = list(cur) if ids is None else [g for g in ids if g in cur]
    return [(g, short(g)) for g in sorted(ids) if short(g)]
