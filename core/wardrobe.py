"""Her wardrobe: what she wears now (Eray 2026-11-29, slice 6f). One authority; every body view follows it.

- **Outfits = the `*.vrm` files directly inside `model/`** (never another folder, never a recursive scan). Adding a file
  adds an outfit, no code change. The id is the file stem; the readable name comes from the optional, hand-editable
  `config/wardrobe.json` (`{"outfits": {"lucyHome": {"name": "Ev kıyafeti", "about": "…"}}, "default": "lucy"}`), else
  from the file name. A file is *usable* only when its GLB header and VRM JSON chunk read (VRM 0.x or 1.0 with a hips
  bone); a broken file is listed with its reason and refused.
- **Single authority** for "what she wears": `current()` (persisted in `data/wardrobe.json`, survives restart). The
  frontend decides nothing: every view (desktop window, `/pc`, phone mirror) asks `target()` and loads that file.
- **A command is not proof of success.** `request()` only sets a *pending* change and tells the views; the outfit becomes
  current when a view reports the model LOADED (`report`). If every view that tried it failed (or nobody answered within
  the engineering timeout) the previous outfit stays, the failure is kept as a fact for her and the views are told to
  go back. With no view open the change waits (pending) until one loads it.
- Published through the WS message `{"type": "outfit", id, url, seq}` (the server registers `on_change`). A view that
  loaded another id than the broadcast one reloads its page: the body keeps nothing but the model (position = the
  shell's window, pose / facing / state = backend authorities re-applied on every page load, conversation = backend).
- She knows it as a fact (`fact_line`, joined by `core/self_knowledge`), changes it as her own act (tool
  `change_outfit`, life-loop decision `giy` -> `core/mind/self_act`), Eray changes it on `/pc` (Ayarlar). No schedule and
  no rule picks an outfit: the choice is hers (ADR-044/046).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import struct
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from core.jarvis_log import swallowed as _swallowed

BASE = Path(__file__).resolve().parent.parent
CONFIRM_SN = 45.0       # engineering: a view that has not answered "loaded" by now is treated as failed
WAIT_TOOL_SN = 25.0     # engineering: how long her tool call waits for the views' answer before saying "pending"
_JSON_MAX = 32 * 1024 * 1024   # engineering: sanity bound of a GLB JSON chunk

_LOCK = threading.RLock()
_COND = threading.Condition(_LOCK)
_S: dict = {"loaded": False, "cur": None, "pending": None, "seq": 0, "last": None, "error": None, "view_fail": {}}
_listeners: list[Callable[[dict], None]] = []
_check_cache: dict = {}   # (path, mtime_ns, size) -> (ok, detail)
_views_fn: Callable[[], list] | None = None   # tests replace; default: body_views.view_ids


# ---------------------------------------------------------------- files
def _model_dir() -> Path:
    env = os.getenv("JARVIS_MODEL_DIR")
    return Path(env) if env else BASE / "model"


def _config_path() -> Path:
    env = os.getenv("JARVIS_WARDROBE_CONFIG")
    return Path(env) if env else BASE / "config" / "wardrobe.json"


def _state_path() -> Path:
    from core.data_paths import data_file

    return data_file("JARVIS_WARDROBE_FILE", "wardrobe.json")


def _config() -> dict:
    try:
        d = json.loads(_config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def check_file(path: Path) -> tuple[bool, str]:
    """Is this a readable VRM? Reads the GLB header and the JSON chunk only (cached by mtime/size)."""
    try:
        st = path.stat()
    except OSError as exc:
        return False, f"dosya okunamadı ({type(exc).__name__})"
    key = (str(path), st.st_mtime_ns, st.st_size)
    hit = _check_cache.get(key)
    if hit is not None:
        return hit
    ok, detail = False, ""
    try:
        with open(path, "rb") as f:
            head = f.read(20)
            if len(head) < 20 or head[:4] != b"glTF":
                detail = "GLB/VRM dosyası değil"
            else:
                _m, _v, total = struct.unpack("<4sII", head[:12])
                clen, ctype = struct.unpack("<II", head[12:20])
                if total != st.st_size:
                    detail = "dosya eksik ya da bozuk (boyut tutmuyor)"
                elif ctype != 0x4E4F534A or clen <= 0 or clen > _JSON_MAX:
                    detail = "JSON bölümü okunamadı"
                else:
                    g = json.loads(f.read(clen).decode("utf-8"))
                    ext = g.get("extensions") or {}
                    if "VRMC_vrm" in ext:
                        hb = (ext["VRMC_vrm"].get("humanoid") or {}).get("humanBones") or {}
                        has_hips = "hips" in hb
                    elif "VRM" in ext:
                        hb = (ext["VRM"].get("humanoid") or {}).get("humanBones") or []
                        has_hips = any(isinstance(b, dict) and b.get("bone") == "hips" for b in hb)
                    else:
                        detail, has_hips = "VRM bilgisi yok", False
                    if not detail:
                        ok, detail = (True, "") if has_hips else (False, "insan iskeleti (hips) yok")
    except (OSError, ValueError, struct.error, UnicodeDecodeError) as exc:
        detail = f"okunamadı ({type(exc).__name__})"
    if len(_check_cache) > 64:
        _check_cache.clear()
    _check_cache[key] = (ok, detail)
    return ok, detail


def _pretty(stem: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", stem.replace("_", " ").replace("-", " ")).strip()
    return (s[:1].upper() + s[1:]) if s else stem


def list_outfits() -> list[dict]:
    """Every `model/*.vrm` (that folder only): id, readable name, about, usable?, why not."""
    d = _model_dir()
    raw = _config().get("outfits")
    cfg = raw if isinstance(raw, dict) else {}
    out = []
    try:
        files = sorted((p for p in d.glob("*.vrm") if p.is_file()), key=lambda p: p.name.lower())
    except OSError:
        return []
    for p in files:
        c = cfg.get(p.stem) if isinstance(cfg.get(p.stem), dict) else {}
        ok, why = check_file(p)
        out.append({"id": p.stem, "file": p.name, "name": str(c.get("name") or "").strip()[:60] or _pretty(p.stem),
                    "about": str(c.get("about") or "").strip()[:200], "ok": ok, "detail": why,
                    "size_mb": round(p.stat().st_size / 1e6, 1)})
    return out


def _find(ident: str) -> dict | None:
    """The outfit an id, file name or readable name points to (exact, case-insensitive; ambiguous -> None)."""
    q = str(ident or "").strip().lower()
    if not q:
        return None
    rows = list_outfits()
    for keyf in ("id", "file", "name"):
        hits = [r for r in rows if str(r[keyf]).lower() == q]
        if len(hits) == 1:
            return hits[0]
    return None


def _default_id() -> str | None:
    rows = [r for r in list_outfits() if r["ok"]]
    if not rows:
        return None
    ids = {r["id"] for r in rows}
    want = str(_config().get("default") or "").strip()
    if want in ids:
        return want
    try:
        from soul import persona

        stem = Path(str((persona.avatar() or {}).get("vrm") or "")).stem
        if stem in ids:
            return stem
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
    return rows[0]["id"]


# ---------------------------------------------------------------- state
def _save() -> None:
    p = _S["pending"]
    d = {"cur": _S["cur"], "seq": _S["seq"], "last": _S["last"], "error": _S["error"],
         "pending": {"id": p["id"], "prev": p["prev"]} if p else None}
    try:
        pth = _state_path()
        pth.parent.mkdir(parents=True, exist_ok=True)
        tmp = pth.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, pth)
    except OSError:
        _swallowed()


def _load() -> None:
    if _S["loaded"]:
        return
    _S["loaded"] = True
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    _S["cur"] = d.get("cur") if isinstance(d.get("cur"), str) else None
    _S["seq"] = int(d.get("seq") or 0) if str(d.get("seq") or "0").isdigit() else 0
    _S["last"] = d.get("last") if isinstance(d.get("last"), dict) else None
    _S["error"] = d.get("error") if isinstance(d.get("error"), dict) else None
    p = d.get("pending")
    if isinstance(p, dict) and isinstance(p.get("id"), str):
        # A change that was never confirmed before the restart: views load it again and confirm (or fail back).
        _S["pending"] = {"id": p["id"], "prev": p.get("prev") or _S["cur"], "seq": _S["seq"], "t": time.time(),
                         "ok": set(), "fail": {}, "expected": set(), "kaynak": "kendi"}


def _usable(oid: str | None) -> bool:
    if not oid:
        return False
    r = _find(oid)
    return bool(r and r["ok"] and r["id"] == oid)


def current() -> str | None:
    """The outfit she wears (verified or the unchanged default). A missing/broken file falls back, honestly."""
    with _LOCK:
        _load()
        if not _usable(_S["cur"]):
            gone = _S["cur"]
            fb = _default_id()
            if gone and fb and gone != fb:
                _S["error"] = {"id": gone, "reason": "dosyası yok ya da bozuk", "t": time.time(), "kept": fb}
            _S["cur"] = fb
            _save()
        return _S["cur"]


def target() -> str | None:
    """What the views load: the pending outfit while a change waits for the views' answer, else the current one."""
    with _LOCK:
        cur = current()
        p = _S["pending"]
        if p and _usable(p["id"]):
            return p["id"]
        if p:   # its file vanished meanwhile
            _revert("dosya artık yok ya da bozuk")
        return cur


def target_info() -> dict:
    """What a view needs to load: id, name, a cache-safe URL (`?v=` = file mtime) and the change counter."""
    with _LOCK:
        oid = target()
        r = _find(oid) if oid else None
        if not r:
            return {"id": None, "name": "", "url": "/model.vrm", "seq": _S["seq"], "pending": False}
        try:
            v = int((_model_dir() / r["file"]).stat().st_mtime)
        except OSError:
            v = 0
        return {"id": r["id"], "name": r["name"], "url": f"/model.vrm?o={quote(r['id'])}&v={v}",
                "seq": _S["seq"], "pending": bool(_S["pending"])}


def path_of(oid: str) -> Path | None:
    """The file of a usable outfit id (for `/model.vrm?o=`); None for anything not in the wardrobe."""
    r = _find(oid)
    if not r or not r["ok"] or r["id"] != oid:
        return None
    return _model_dir() / r["file"]


def on_change(fn: Callable[[dict], None]) -> None:
    _listeners.append(fn)


def _emit() -> None:
    msg = {"type": "outfit", **target_info()}
    for fn in list(_listeners):
        try:
            fn(msg)
        except Exception:   # noqa: BLE001 - a listener never breaks the authority
            _swallowed()


def _view_ids() -> list:
    try:
        if _views_fn is not None:
            return list(_views_fn())
        from core import body_views

        return list(body_views.view_ids())
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return []


def _revert(why: str) -> None:
    """The pending change did not happen: the previous outfit stays; the views are told to go back."""
    p = _S["pending"]
    if not p:
        return
    _S["pending"] = None
    _S["error"] = {"id": p["id"], "reason": str(why)[:160], "t": time.time(), "kept": _S["cur"]}
    _S["seq"] += 1
    _save()
    _emit()
    _COND.notify_all()
    try:
        from core.system_log import system_log

        system_log("warning", "gardirop", f"kıyafet değişmedi: {p['id']} ({why}); {_S['cur']} kaldı")
    except (ImportError, OSError):
        _swallowed()


def _commit(oid: str) -> None:
    p = _S["pending"]
    _S["cur"] = oid
    _S["pending"] = None
    _S["error"] = None
    _S["last"] = {"id": oid, "t": time.time(), "kaynak": (p or {}).get("kaynak", "kendi"),
                  "from": (p or {}).get("prev")}
    _save()
    _COND.notify_all()
    try:
        from core.system_log import system_log

        system_log("info", "gardirop", f"kıyafet değişti ve doğrulandı: {oid}")
    except (ImportError, OSError):
        _swallowed()


# ---------------------------------------------------------------- the change
def request(ident: str, kaynak: str = "kendi", wait: float = 0.0) -> dict:
    """Ask the views to put on an outfit. `durum`: degisti (a view loaded it) | bekliyor | geri_alindi | zaten | yok |
    bozuk. `wait` > 0 blocks (a worker thread, never the server loop) until the views answer or it runs out."""
    try:
        asyncio.get_running_loop()
        wait = 0.0   # never block an event loop that also has to process the views' answers
    except RuntimeError:
        pass
    with _COND:
        r = _find(ident)
        if r is None:
            return {"ok": False, "durum": "yok", "detail": f"«{str(ident)[:60]}» adında bir kıyafet yok",
                    "outfits": [x["name"] for x in list_outfits() if x["ok"]]}
        if not r["ok"]:
            _S["error"] = {"id": r["id"], "reason": r["detail"], "t": time.time(), "kept": current()}
            _save()
            return {"ok": False, "durum": "bozuk", "detail": f"«{r['name']}» dosyası kullanılamıyor: {r['detail']}"}
        cur = current()
        p = _S["pending"]
        if p is None and cur == r["id"]:
            return {"ok": True, "durum": "zaten", "id": r["id"], "name": r["name"]}
        if p is None or p["id"] != r["id"]:
            _S["seq"] += 1
            _S["pending"] = {"id": r["id"], "prev": cur, "seq": _S["seq"], "t": time.time(), "ok": set(), "fail": {},
                             "expected": set(_view_ids()), "kaynak": str(kaynak)[:20]}
            _save()
            _emit()
        deadline = time.time() + max(0.0, float(wait))
        while _S["pending"] is not None and _S["pending"]["id"] == r["id"] and time.time() < deadline:
            _COND.wait(timeout=min(0.5, max(0.01, deadline - time.time())))
            _tick_locked(time.time())
        if _S["pending"] is not None and _S["pending"]["id"] == r["id"]:
            return {"ok": True, "durum": "bekliyor", "id": r["id"], "name": r["name"],
                    "detail": "görünümler yüklendiğini henüz bildirmedi"
                    + ("" if _S["pending"]["expected"] else " (şu an açık bir görünüm yok; açılınca yüklenir)")}
        if _S["cur"] == r["id"]:
            return {"ok": True, "durum": "degisti", "id": r["id"], "name": r["name"]}
        err = _S["error"] or {}
        return {"ok": False, "durum": "geri_alindi", "id": r["id"], "name": r["name"],
                "detail": f"«{r['name']}» yüklenemedi ({err.get('reason', 'neden bilinmiyor')}); önceki kıyafet kaldı"}


def report(vid: str, oid: str, ok: bool, err: str = "", now: float | None = None) -> None:
    """A view says it loaded (ok) or failed to load the model `oid` it was told to wear."""
    with _COND:
        _load()
        p = _S["pending"]
        if p is not None and p["id"] == oid:
            if ok:
                p["ok"].add(vid)
                _commit(oid)
                return
            p["fail"][vid] = str(err)[:120]
            live = set(_view_ids()) | {vid}   # pages that reloaded have new ids: only views alive now count
            if not p["ok"] and live <= set(p["fail"]):
                _revert(f"görünüm yükleyemedi: {err or 'bilinmeyen hata'}")
            return
        if not ok and oid == _S["cur"]:
            _S["view_fail"][vid] = str(err)[:120]   # one view cannot show the current outfit: a fact, no revert
        elif ok:
            _S["view_fail"].pop(vid, None)


def _tick_locked(t: float) -> None:
    p = _S["pending"]
    if p and p["expected"] and not p["ok"] and t - p["t"] > CONFIRM_SN:
        _revert("görünümler zamanında yüklendiğini bildirmedi")


def tick(now: float | None = None) -> None:
    """Engineering heartbeat (server): a change nobody confirmed in time is taken back."""
    with _COND:
        _load()
        _tick_locked(time.time() if now is None else float(now))


# ---------------------------------------------------------------- reading
def state() -> dict:
    """For the API / the PC page."""
    with _LOCK:
        cur = current()
        tgt = target()
        p = _S["pending"]
        rows = list_outfits()
        for r in rows:
            r["current"] = r["id"] == cur
            r["pending"] = bool(p and p["id"] == r["id"])
        return {"current": cur, "target": tgt, "pending": ({"id": p["id"], "prev": p["prev"],
                                                              "answered": sorted(p["ok"] | set(p["fail"]))}
                                                             if p else None),
                "outfits": rows, "last": _S["last"], "error": _S["error"], "seq": _S["seq"],
                "view_fail": dict(_S["view_fail"])}


def _ago(t: float, now: float) -> str:
    m = max(0, int((now - t) // 60))
    if m < 1:
        return "az önce"
    if m < 60:
        return f"{m} dk önce"
    h = m // 60
    return f"{h} sa önce" if h < 24 else f"{h // 24} gün önce"


def fact_line(now: float | None = None) -> str:
    """Her wardrobe as plain facts (Turkish, for her). Empty with fewer than two usable outfits (nothing to know or
    choose)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        rows = list_outfits()
        usable = [r for r in rows if r["ok"]]
        if len(usable) < 2:
            return ""
        cur = current()
        by = {r["id"]: r for r in rows}
        if cur not in by:
            return ""
        me = by[cur]
        line = f"Şu an «{me['name']}» kıyafetini giyiyorsun"
        if me["about"]:
            line += f" ({me['about']})"
        line += "."
        p = _S["pending"]
        if p and p["id"] in by:
            line += (f" «{by[p['id']]['name']}» kıyafetine geçmeye başladın; görünümler yüklendiğini henüz "
                     "doğrulamadı.")
        last = _S["last"]
        if last and last.get("t"):
            kim = "kendi kararınla" if last.get("kaynak") in ("kendi", "sohbet") else "Eray panelden seçerek"
            line += f" En son {_ago(float(last['t']), t)} {kim} değişti."
        others = [r for r in usable if r["id"] != cur]
        line += " Gardırobunda ayrıca: " + "; ".join(
            f"«{r['name']}»" + (f" ({r['about']})" if r["about"] else "") for r in others[:8]) + "."
        line += " İstersen kıyafetini kendin değiştirebilirsin (kural ya da saat yok; seçim senin)."
        err = _S["error"]
        if err and err.get("id") in by:
            line += (f" Son denemende «{by[err['id']]['name']}» olmadı ({err.get('reason', '?')}); «{me['name']}» kaldı.")
        broken = [r for r in rows if not r["ok"]]
        if broken:
            line += " Kullanılamayan dosya: " + ", ".join(f"{r['file']} ({r['detail']})" for r in broken[:3]) + "."
        if _S["view_fail"]:
            line += f" {len(_S['view_fail'])} görünüm bu kıyafeti çizemiyor."
        return line


def say(res: dict) -> str:
    """The honest sentence for her tool result / the API (she words it; 'changed' only when a view confirmed)."""
    d = res.get("durum")
    n = res.get("name") or ""
    if d == "degisti":
        return f"KIYAFET DEĞİŞTİ: şimdi «{n}» giyiyorsun (görünüm modeli yüklediğini doğruladı)."
    if d == "zaten":
        return f"Zaten «{n}» giyiyorsun."
    if d == "bekliyor":
        return (f"DOĞRULANAMADI: «{n}» kıyafetine geçiş istendi ama {res.get('detail', 'henüz doğrulanmadı')}; "
                "'değiştirdim' deme.")
    if d == "geri_alindi":
        return "OLMADI: " + str(res.get("detail", ""))
    avail = res.get("outfits")
    return "OLMADI: " + str(res.get("detail", "")) + (f". Gardırop: {', '.join(avail)}" if avail else "")


def listing() -> str:
    """Her tool without an argument: what she can wear."""
    rows = [r for r in list_outfits()]
    cur = current()
    if not rows:
        return "Gardırobunda hiç kıyafet dosyası yok."
    return "Gardırobun: " + "; ".join(
        f"«{r['name']}»" + (" (şu an giyiyorsun)" if r["id"] == cur else "") + ("" if r["ok"] else " (kullanılamıyor)")
        for r in rows)


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(loaded=False, cur=None, pending=None, seq=0, last=None, error=None)
        _S["view_fail"] = {}
        _listeners.clear()
        _check_cache.clear()
    globals()["_views_fn"] = None


def install_for_tests(views_fn: Callable[[], list]) -> None:
    globals()["_views_fn"] = views_fn
