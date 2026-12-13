"""Edit the personality text blocks of `config/persona.yaml` in place (phone Admin tab, Eray 2026-11-26).

Only the free-text blocks Eray writes by hand are editable: `identity`, `irade` (one voice source, 2026-11-29: the old `style.live_system` copy is gone). The file is NOT
re-dumped through YAML (that would drop its comments and layout): the block's lines are replaced as text, the result is
parsed and compared with the old data (only that one value may differ), a timestamped backup is written, and the new
file replaces the old one atomically. `soul.persona` reloads on mtime, so the change is live on Lucy's next turn.

This is Eray's tool (token-guarded admin API). Nothing in Lucy's own tool set calls it.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import yaml

# key shown to the UI -> (yaml path, indent of the key line)
BLOCKS: dict[str, tuple[tuple[str, ...], int]] = {
    "identity": (("identity",), 0),
    "irade": (("irade",), 0),
}
LABELS = {"identity": "Kimlik ve kişilik", "irade": "İrade"}
MAX_CHARS = 40000
_HEAD = r"^{ind}{key}:[ \t]*\|[-+]?[ \t]*(#.*)?$"


def _path() -> Path:
    from soul import persona
    return Path(persona.PERSONA_PATH)


def _dig(data: dict, path: tuple[str, ...]):
    cur = data
    for k in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def read_blocks() -> list[dict]:
    data = yaml.safe_load(_path().read_text(encoding="utf-8")) or {}
    out = []
    for key, (path, _ind) in BLOCKS.items():
        v = _dig(data, path)
        if isinstance(v, str):
            out.append({"key": key, "label": LABELS.get(key, key), "text": v.rstrip("\n")})
    return out


def _normalise(text: str) -> list[str]:
    lines = [ln.rstrip() for ln in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    pad = min((len(ln) - len(ln.lstrip(" ")) for ln in lines if ln.strip()), default=0)
    return [ln[pad:] if ln.strip() else "" for ln in lines]


def replace_block(src: str, key: str, text: str) -> str:
    """`src` with the literal block of `key` replaced by `text`. ValueError if the block is not found or text is empty."""
    path, ind = BLOCKS[key]
    body = _normalise(text)
    if not body:
        raise ValueError("metin boş olamaz")
    lines = src.split("\n")
    head = re.compile(_HEAD.format(ind=" " * ind, key=re.escape(path[-1])))
    start = None
    parent_ok = len(path) == 1
    for i, ln in enumerate(lines):
        if len(path) == 2 and re.match(rf"^{re.escape(path[0])}:\s*(#.*)?$", ln):
            parent_ok = True
            continue
        if len(path) == 2 and parent_ok and ln.strip() and not ln.startswith(" ") and not ln.startswith("#"):
            parent_ok = False   # left the parent section
        if parent_ok and head.match(ln):
            start = i
            break
    if start is None:
        raise ValueError(f"persona.yaml içinde «{key}» bloğu bulunamadı")
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip(" ")) > ind):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1   # keep the blank lines that separate the block from the next key
    new = [(" " * (ind + 2) + ln) if ln else "" for ln in body]
    return "\n".join(lines[:start + 1] + new + lines[end:])


def write_block(key: str, text: str) -> dict:
    """Replace one block on disk. Returns {"ok", "detail"}; on any doubt the file is left untouched."""
    if key not in BLOCKS:
        return {"ok": False, "detail": "bu bölüm düzenlenemez"}
    if len(str(text)) > MAX_CHARS:
        return {"ok": False, "detail": f"metin çok uzun (en çok {MAX_CHARS} karakter)"}
    p = _path()
    raw = p.read_bytes()
    eol = "\r\n" if b"\r\n" in raw else "\n"   # keep the file's own line endings
    src = raw.decode("utf-8").replace("\r\n", "\n")
    try:
        new_src = replace_block(src, key, text)
        old, new = yaml.safe_load(src) or {}, yaml.safe_load(new_src) or {}
    except (ValueError, yaml.YAMLError) as exc:
        return {"ok": False, "detail": f"kaydedilmedi: {exc}"}
    path = BLOCKS[key][0]
    want = "\n".join(_normalise(text))
    got = _dig(new, path)
    if not isinstance(got, str) or got.rstrip("\n") != want:
        return {"ok": False, "detail": "kaydedilmedi: metin YAML'a birebir yazılamadı (özel karakter?)"}
    # Everything else must be untouched: put the old value back and compare the whole document.
    cur = new
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = _dig(old, path)
    if new != old:
        return {"ok": False, "detail": "kaydedilmedi: değişiklik başka bölümleri de etkileyecekti"}
    if new_src == src:
        return {"ok": True, "detail": {"key": key, "changed": False}}
    bdir = p.parent.parent / "backups" / "persona"
    bdir.mkdir(parents=True, exist_ok=True)
    backup = bdir / f"persona-{time.strftime('%Y%m%d-%H%M%S')}.yaml"
    backup.write_bytes(raw)
    tmp = p.with_suffix(".yaml.tmp")
    tmp.write_bytes(new_src.replace("\n", eol).encode("utf-8"))
    os.replace(tmp, p)
    return {"ok": True, "detail": {"key": key, "changed": True, "backup": backup.name}}
