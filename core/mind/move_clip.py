"""LucyClip: validate and compile her own moves (single authority; the renderer only plays the compiled form).

Clip format `lucyclip/1` (JSON, one file per move) and the compiled form are specified in
`.superpowers/sdd/2026-12-11-limit-run/ANIM_DESIGN.md`. This module is pure Python (stdlib only, no I/O but the three
generated config files and, for `source` / `base`, the animation pack through `core.mind.move_pak`).

Conventions (see `move_math`):
  * Euler keys are DEGREES in the three.js default order **'XYZ'** (R = Rx * Ry * Rz: a vector is rotated by Z first, then
    Y, then X); a key may instead carry a `quat` [x, y, z, w]. Space = VRM normalized space (rest = identity, she faces +Z,
    her right side is -X). The same order is stated in `config/move_pose_guide.json`.
  * A bone key is a DELTA on the base pose, composed on the right: `absolute = base * delta` (the delta lives in the
    bone's own local frame). Base = `rest` (the idle clip at t = 0) or `"<pak key>@<t>"` (a still pose of a pack clip), and
    for a `source` clip the trimmed / re-timed pack clip itself (bones the source does not animate use the base).
  * Before a track's first key the delta is identity (an implicit key at t = 0); after the last key the last value holds.
    A key's `ease` shapes the way from THIS key to the next: linear | smooth (smoothstep) | in (accelerate, u^2) |
    out (decelerate, 1-(1-u)^2) | hold (stay until the next key). Rotations interpolate by quaternion slerp (shortest arc).
  * Compiled form: 30 fps, frame k at t = min(k/30, duration), `n = ceil(duration * 30) + 1` frames; `duration_s` of the
    compiled clip is (n - 1) / 30. `bones` holds ABSOLUTE unit quaternions as flat lists [x, y, z, w, ...] (only bones the
    clip touches; successive frames share a hemisphere). `hips_y` = ABSOLUTE hips height in the pack's reference-model
    metres (same units as the pack, the renderer rescales it exactly like `packedClips.js`; None when the clip does not move
    the hips; only for layer "full"). `expr` = {name: [weight per frame]}.

Base / loop / blend (A3): `base` = "rest" (standing), "sit" / "lie" (the hold frame of the stock posture clip, measured into
`config/move_bases.json` by `tools/move_bases_build.py`) or "<pak key>@<t>". A move with base sit / lie is upper-body only (legs
and hips stay the base's) and is checked against that pose. `loop` = "once" | "until_stopped" | a count 2..12: the stored clip is ONE
cycle whose first and last values must agree (the validator names the channel that does not close, and by how much); `compile`
repeats the cycle into one clip of at most `max_duration_s` (the runtime has no loop flag to its mixers: a repeat IS the data).
`blend` = "override" | "additive": an additive clip (layer upper, base rest) carries DELTAS and is applied on top of whatever
the body is doing; its limits are checked against the standing rest pose.

Authors: "lucy" / "eray" get their out-of-range keys clamped with a Turkish note; "import" is rejected, never clamped.
Too-fast motion is never clamped: it is an error for every author ("yavaşlat").
"""
from __future__ import annotations

import bisect
import copy
import json
import math
import re
import threading
from pathlib import Path
from typing import Any

from core.mind import move_body, move_pak
from core.mind.move_math import (
    IDENTITY, Quat, angle_deg_wrap, bone_tr, euler_to_quat, qangle, qconj, qdot, qmul, qnorm, quat_to_euler, slerp,
)

ROOT = Path(__file__).resolve().parent.parent.parent
LIMITS_PATH = ROOT / "config" / "move_limits.json"
REST_PATH = ROOT / "config" / "move_rest_pose.json"
BASES_PATH = ROOT / "config" / "move_bases.json"

SCHEMA = "lucyclip/1"
ID_RE = re.compile(r"^own_[a-z0-9_]{1,40}$")
AUTHORS = ("lucy", "eray", "import")
LAYERS = ("upper", "full")
EASES = ("linear", "smooth", "in", "out", "hold")
KINDS = ("jest", "abartili")
EXPR_KEYS = ("happy", "sad", "angry", "surprised", "relaxed", "blink")
VISEMES = ("aa", "ih", "ou", "ee", "oh")
EMOTIONS = ("happy", "sad", "angry", "surprised", "relaxed", "shy", "smug", "neutral")   # = gesture_catalog.EMOTIONS
FPS = 30
CHECK_HZ = 60
RANGE_TOL_DEG = 1.5      # sample-level slack on a limit (curved paths between clamped keys)
SPEED_TOL = 1.02
KEY_CLAMP_EPS_DEG = 0.05
MAX_NOTES_PER_BONE = 4
SPEED_SCALE = (0.25, 3.0)
EDGE_HEAD_S = 0.25       # the body fades a one-shot in over ~0.25 s and out over ~0.3 s; the fade stacks on the clip's own motion,
EDGE_TAIL_S = 0.30       # so the speed cap is tighter at both ends (live: 8.8 rad/s in the clip played as 12.7 on the body)
EDGE_SPEED_FACTOR = 0.65
COLLISION_CHECK_HZ = 15
COLLISION_BISECT = 10
BASE_NAMES = ("sit", "lie")
BLENDS = ("override", "additive")
LOOP_MIN, LOOP_MAX_COUNT = 2, 12
SEAM_ROT_DEG = 0.6       # a looped rotation channel closes when its first and last value agree within this
SEAM_W = 0.02            # ... an expression weight within this
SEAM_Y_M = 0.003         # ... the hips height (pack metres) within this
BASE_TR = {"rest": "ayakta duran hâl", "sit": "oturur hâl", "lie": "yatar hâl"}
BASE_FACT = {"rest": "ayaktasın", "sit": "oturuyorsun", "lie": "yan yatıyorsun"}
POSTURE_FACT = {"standing": "ayaktasın", "walking": "yürüyorsun", "sitting": "oturuyorsun", "ledge_sitting": "pencere kenarında oturuyorsun",
                "lying_side": "yan yatıyorsun", "sleeping": "uyuyorsun", "sulking": "küs duruştasın"}
POSTURE_BASE = {"standing": "rest", "walking": "rest", "sitting": "sit", "ledge_sitting": "sit", "lying_side": "lie",
                "sleeping": "lie"}

_LOCK = threading.Lock()
_CFG: dict[str, Any] = {}


# ----------------------------------------------------------------------------- config

def _load_json(path: Path) -> dict:
    try:
        st = path.stat()
    except OSError as e:
        raise FileNotFoundError(f"{path.name} missing; run tools/move_guide_build.py") from e
    sig = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        got = _CFG.get(str(path))
        if got and got[0] == sig:
            return got[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    with _LOCK:
        _CFG[str(path)] = (sig, data)
    return data


def limits() -> dict:
    return _load_json(LIMITS_PATH)


def rest() -> dict:
    return _load_json(REST_PATH)


def known_bones() -> list[str]:
    return sorted(limits()["bones"])


def bases() -> dict:
    """The measured hold frames of the seated / lying bases ({"sit": {"pak", "t", "hips_y", ...}, ...})."""
    return _load_json(BASES_PATH)["bases"]


def base_ref(base: Any) -> str | None:
    """The pack reference ("<pak key>@<t>") a base name stands for; a pack reference stays itself; None for rest / unknown."""
    if not isinstance(base, str) or base == "rest":
        return None
    if base in BASE_NAMES:
        b = bases().get(base)
        return f"{b['pak']}@{b['t']}" if b else None
    return base if "@" in base else None


def base_kind(base: Any) -> str:
    """"rest" | "sit" | "lie" for a clip's `base`; a raw pack reference counts as the posture its pak key belongs to (else rest)."""
    if base in BASE_NAMES:
        return str(base)
    if isinstance(base, str) and "@" in base:
        key = base.rpartition("@")[0]
        for name, b in bases().items():
            if b.get("pak") == key:
                return name
    return "rest"


def base_pose(base: Any) -> tuple[dict[str, Quat], float] | None:
    """(merged absolute pose, hips height in pack metres) of a base other than rest; None when it cannot be resolved. Bones the
    pack clip does not animate stay at the standing rest pose."""
    ref = base_ref(base)
    if ref is None:
        return None
    try:
        pose = move_pak.pose_of(ref)
    except (OSError, ValueError, KeyError):
        pose = None
    if pose is None:
        return None
    r = rest()
    merged = {b: tuple(q) for b, q in r["bones"].items()}
    merged.update(pose)
    key, _, ts = ref.rpartition("@")
    y = float(r.get("hips_y", 0.0))
    c = move_pak.load().clip(key)
    got = c.hips_y_at(float(ts)) if c else None
    return merged, (got if got is not None else y)


def posture_base(posture: Any) -> str:
    """The base a posture authority name (`core/posture`: standing, sitting, ledge_sitting, lying_side, ...) corresponds to."""
    return POSTURE_BASE.get(str(posture or ""), "rest")


def base_mismatch(clip: dict | None, posture: Any) -> str:
    """"" when a move can play in `posture`; else the Turkish FACT why it does not (it was written for another base). Only a move
    that names a posture base (sit / lie) is bound to it; a standing-base upper move plays over any posture as it always did."""
    kind = base_kind((clip or {}).get("base"))
    if kind not in BASE_NAMES:
        return ""
    cur = posture_base(posture)
    if cur == kind:
        return ""
    return f"bu hareket {BASE_TR[kind]} için yazıldı; şu an {POSTURE_FACT.get(str(posture), BASE_FACT[cur])}"


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _f(v: float, n: int = 2) -> str:
    return f"{v:.{n}f}".rstrip("0").rstrip(".") if n else f"{v:.0f}"


# ----------------------------------------------------------------------------- easing / sampling

def _ease(u: float, kind: str) -> float:
    if kind == "linear":
        return u
    if kind == "in":
        return u * u
    if kind == "out":
        return 1.0 - (1.0 - u) * (1.0 - u)
    if kind == "hold":
        return 0.0
    return u * u * (3.0 - 2.0 * u)   # smooth


class _Keys:
    """A sorted key list (t, value, ease) with the implicit identity / zero key at t = 0."""

    def __init__(self, keys: list[tuple[float, Any, str]], zero: Any):
        ks = list(keys)
        if not ks or ks[0][0] > 1e-9:
            ks.insert(0, (0.0, zero, "smooth"))
        self.keys = ks
        self.times = [k[0] for k in ks]

    def at(self, t: float, lerp) -> Any:
        ks, ts = self.keys, self.times
        if t >= ts[-1]:
            return ks[-1][1]
        if t <= ts[0]:
            return ks[0][1]
        i = bisect.bisect_right(ts, t) - 1
        span = ts[i + 1] - ts[i]
        u = (t - ts[i]) / span if span > 1e-12 else 1.0
        e = _ease(u, ks[i][2])
        if e <= 0.0:
            return ks[i][1]
        return lerp(ks[i][1], ks[i + 1][1], e)


def _lerp_f(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


# ----------------------------------------------------------------------------- parsing (shape checks)

class _Parsed:
    """The clip after the shape checks: typed tracks + the base machinery. Errors are collected, never raised."""

    def __init__(self, clip: Any, author: str):
        self.errors: list[str] = []
        self.author = author
        self.clip: dict = {}
        self.bones: dict[str, list[dict]] = {}     # bone -> cleaned key dicts (shared with self.clip)
        self.hips: list[dict] = []
        self.expr: dict[str, list[dict]] = {}
        self.base_name = "rest"
        self.loop: str | int = "once"               # "once" | "until_stopped" | a cycle count
        self.base_pose: dict[str, Quat] = {}
        self.base_y: float = 0.0
        self.src: Any = None                        # PakClip
        self.src_cfg: dict = {}
        self._parse(clip)

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    # -- header ----------------------------------------------------------------
    def _parse(self, clip: Any) -> None:
        if not isinstance(clip, dict):
            self.err("Klip bir JSON nesnesi (sözlük) olmalı.")
            return
        if self.author not in AUTHORS:
            self.err(f"Bilinmeyen yazar '{self.author}' (lucy, eray ya da import olmalı).")
        try:
            size = len(json.dumps(clip, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError):
            self.err("Klip JSON'a çevrilemiyor (sayı olmayan ya da döngülü değerler var).")
            return
        lim = limits()["global"]
        if size > lim["max_file_bytes"]:
            self.err(f"Klip çok büyük ({size // 1024} KB); en çok {lim['max_file_bytes'] // 1024} KB olabilir. "
                     "Daha az anahtar kullan.")
            return
        c = copy.deepcopy(clip)
        if c.get("schema") != SCHEMA:
            self.err(f"'schema' \"{SCHEMA}\" olmalı.")
        cid = c.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid):
            self.err("'id' own_ ile başlamalı, sonra küçük harf/rakam/alt çizgi olmalı (en çok 40 karakter), örn. own_selam.")
        rev = c.get("rev", 1)
        if not isinstance(rev, int) or isinstance(rev, bool) or rev < 1:
            self.err("'rev' 1 ya da daha büyük bir tam sayı olmalı.")
            rev = 1
        title = c.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 60:
            self.err("'title' boş olmayan, en çok 60 karakterlik kısa bir Türkçe ad olmalı.")
        dur = c.get("duration_s")
        if not _num(dur) or not (lim["min_duration_s"] <= dur <= lim["max_duration_s"]):
            self.err(f"'duration_s' {_f(lim['min_duration_s'])} ile {_f(lim['max_duration_s'])} saniye arasında bir sayı olmalı.")
            dur = None
        self.loop = self._loop(c.get("loop", "once"), dur)
        blend = c.get("blend", "override")
        if blend not in BLENDS:
            self.err("'blend' \"override\" (üstüne yazar) ya da \"additive\" (yaptığının üstüne ekler) olmalı.")
            blend = "override"
        layer = c.get("layer", "upper")
        if layer not in LAYERS:
            self.err("'layer' \"upper\" (üst beden) ya da \"full\" (tüm beden) olmalı.")
            layer = "upper"
        meaning = self._meaning(c.get("meaning"))
        self.clip = {"schema": SCHEMA, "id": cid, "rev": rev, "author": self.author}
        if _num(c.get("created")):
            self.clip["created"] = c["created"]
        self.clip.update({"title": title, "meaning": meaning, "duration_s": dur, "loop": self.loop, "layer": layer,
                          "blend": blend})
        self._base(c.get("base", "rest"))
        if self.base_name in BASE_NAMES and layer != "upper":
            self.err(f"base \"{self.base_name}\" ile layer \"upper\" olmalı: bacaklar ve kalça tabanın (oturma / yatma) kalır.")
        if blend == "additive":
            if layer != "upper":
                self.err("\"additive\" yalnız layer \"upper\" klipte olur (bacak / kalça izi yok, üstüne eklenen delta).")
            if self.base_name != "rest":
                self.err("\"additive\" klipte base \"rest\" olmalı: delta, o an ne yapıyorsa onun ÜSTÜNE biner.")
            if c.get("source") is not None:
                self.err("\"additive\" klipte 'source' (paket klibi) kullanılamaz.")
        if self.loop != "once" and c.get("source") is not None:
            self.err("'loop' ile 'source' (paket klibi) birlikte kullanılamaz.")
        if "source" in c and c["source"] is not None:
            self._source(c["source"], dur)
        self._tracks(c.get("tracks"), dur, layer, lim)

    def _loop(self, v: Any, dur: float | None) -> str | int:
        """`loop`: "once" | "until_stopped" (true) | a cycle count 2..12. A loop is ONE cycle that the compiler repeats; at least two
        cycles must fit into the longest clip the body plays."""
        if v is None or v is False or v == "once":
            return "once"
        cap = limits()["global"]["max_duration_s"]
        if v is True or v == "until_stopped":
            out: str | int = "until_stopped"
            n = 2
        elif isinstance(v, int) and not isinstance(v, bool) and LOOP_MIN <= v <= LOOP_MAX_COUNT:
            out, n = v, v
        else:
            self.err(f"'loop' \"once\", \"until_stopped\" (ya da true) ya da {LOOP_MIN}..{LOOP_MAX_COUNT} arası bir tur sayısı olmalı.")
            return "once"
        if dur is not None and dur * n > cap + 1e-9:
            self.err(f"'loop': bir tur {_f(dur)} sn; {n} tur {_f(dur * n)} sn eder, ama bedenin oynattığı en uzun klip {_f(cap)} sn. "
                     "Turu kısalt" + (" ya da tur sayısını azalt." if out != "until_stopped" else " (en az 2 tur sığmalı)."))
            return "once"
        return out

    def _meaning(self, m: Any) -> dict:
        out: dict[str, Any] = {"does": "", "short": "", "you_did": "", "feelings": [], "fit": {}, "kind": "jest",
                               "quiet_desk": False}
        if not isinstance(m, dict):
            self.err("'meaning' (does, short, ...) eksik: hareketin ne yaptığını kendi sözlerinle yaz.")
            return out
        for k, mx in (("does", 400), ("short", 60), ("you_did", 200)):
            v = m.get(k, "")
            if not isinstance(v, str) or len(v) > mx or (k in ("does", "short") and not v.strip()):
                self.err(f"meaning.{k} " + ("boş olamaz ve " if k in ("does", "short") else "") + f"en çok {mx} karakterlik bir yazı olmalı.")
            else:
                out[k] = v
        f = m.get("feelings", [])
        if not isinstance(f, list) or len(f) > 8 or any(not isinstance(x, str) or len(x) > 30 for x in f):
            self.err("meaning.feelings en çok 8 kısa yazılık bir liste olmalı.")
        else:
            out["feelings"] = list(f)
        fit = m.get("fit", {})
        if not isinstance(fit, dict) or any(k not in EMOTIONS or not _num(v) or not 0 <= v <= 1 for k, v in fit.items()):
            self.err("meaning.fit {duygu: 0..1} olmalı; duygular: " + ", ".join(EMOTIONS) + ".")
        else:
            out["fit"] = dict(fit)
        kind = m.get("kind", "jest")
        if kind not in KINDS:
            self.err("meaning.kind \"jest\" ya da \"abartili\" olmalı.")
        else:
            out["kind"] = kind
        qd = m.get("quiet_desk", False)
        if not isinstance(qd, bool):
            self.err("meaning.quiet_desk true ya da false olmalı.")
        else:
            out["quiet_desk"] = qd
        return out

    # -- base / source ----------------------------------------------------------
    def _base(self, base: Any) -> None:
        r = rest()
        self.base_name = base if isinstance(base, str) else "rest"
        self.clip["base"] = self.base_name
        self.base_y = float(r.get("hips_y", 0.0))
        if not isinstance(base, str):
            self.err("'base' \"rest\" (ayakta), \"sit\" (otururken), \"lie\" (yatarken) ya da \"<pak anahtarı>@<saniye>\" olmalı.")
            self.base_pose = {b: tuple(q) for b, q in r["bones"].items()}
            return
        if base == "rest":
            self.base_pose = {b: tuple(q) for b, q in r["bones"].items()}
            return
        got = base_pose(base)
        if got is None:
            self.err(f"'base' çözülemedi: \"{base}\" (\"rest\", \"sit\", \"lie\" ya da paket klibi \"<anahtar>@<saniye>\"; "
                     "paket klibi yok ya da saniye aralık dışı).")
            self.base_pose = {b: tuple(q) for b, q in r["bones"].items()}
            return
        # bones the pack clip does not animate stay at rest
        self.base_pose, self.base_y = got

    def _source(self, s: Any, dur: float | None) -> None:
        if not isinstance(s, dict) or not isinstance(s.get("pak"), str):
            self.err("'source' {\"pak\": <anahtar>, \"start\": s, \"end\": s, \"speed\": x} biçiminde olmalı.")
            return
        try:
            pk = move_pak.load()
            c = pk.clip(s["pak"])
        except (OSError, ValueError) as e:
            self.err(f"Animasyon paketi okunamadı: {e}")
            return
        if c is None:
            self.err(f"source.pak paketin içinde yok: \"{s['pak']}\".")
            return
        start = s.get("start", 0.0)
        end = s.get("end", c.duration)
        speed = s.get("speed", 1.0)
        if not (_num(start) and _num(end) and _num(speed)) or not (0.0 <= start < end <= c.duration + 1e-6):
            self.err(f"source start/end 0 ile {_f(c.duration)} sn arasında olmalı ve start < end olmalı.")
            return
        if not SPEED_SCALE[0] <= speed <= SPEED_SCALE[1]:
            self.err(f"source.speed {SPEED_SCALE[0]:g} ile {SPEED_SCALE[1]:g} arasında olmalı.")
            return
        self.src = c
        self.src_cfg = {"start": float(start), "end": float(min(end, c.duration)), "speed": float(speed)}
        self.clip["source"] = {"pak": s["pak"], "start": start, "end": end, "speed": speed}

    # -- tracks ------------------------------------------------------------------
    def _tracks(self, tr: Any, dur: float | None, layer: str, lim: dict) -> None:
        if not isinstance(tr, dict):
            self.err("'tracks' ({\"bones\": {...}, \"hips_y\": [...], \"expr\": {...}}) eksik.")
            return
        d = dur if dur is not None else lim["max_duration_s"]
        total = 0
        outt: dict[str, Any] = {"bones": {}}
        bones = tr.get("bones", {})
        known = limits()["bones"]
        if not isinstance(bones, dict):
            self.err("tracks.bones bir sözlük olmalı: {kemik: [anahtarlar]}.")
            bones = {}
        for bone, keys in bones.items():
            if bone not in known:
                self.err(f"Bilinmeyen kemik '{bone}'. Kullanılabilir kemikler: {', '.join(sorted(known))}.")
                continue
            if layer == "upper" and known[bone].get("lower_body"):
                self.err(f"{bone_tr(bone)} ({bone}) alt beden kemiği; \"upper\" klipte kullanılamaz. "
                         "Bacak/kalça hareketi için layer \"full\" yap.")
                continue
            ck = self._rot_keys(bone, keys, d, lim)
            if ck is not None:
                self.bones[bone] = ck
                outt["bones"][bone] = ck
                total += len(ck)
        hips = tr.get("hips_y")
        if hips is not None:
            if layer == "upper":
                self.err("hips_y yalnız layer \"full\" klipte kullanılabilir (üst beden klibi kalçayı oynatmaz).")
            else:
                ck = self._scalar_keys("hips_y", hips, "m", d, lim, (-1.0, 1.0), "metre")
                if ck is not None:
                    self.hips = ck
                    outt["hips_y"] = ck
                    total += len(ck)
        expr = tr.get("expr")
        if expr is not None:
            if not isinstance(expr, dict):
                self.err("tracks.expr bir sözlük olmalı: {ifade: [{\"t\": s, \"w\": 0..1}]}.")
            else:
                outt["expr"] = {}
                for name, keys in expr.items():
                    if name in VISEMES:
                        self.err(f"expr '{name}' bir ağız şekli: ağzı konuşma dudak senkronu yönetir, buradan oynatılamaz.")
                        continue
                    if name not in EXPR_KEYS:
                        self.err(f"Bilinmeyen ifade '{name}' (kullanılabilir: {', '.join(EXPR_KEYS)}).")
                        continue
                    ck = self._scalar_keys(f"expr.{name}", keys, "w", d, lim, (0.0, 1.0), "ağırlık")
                    if ck is not None:
                        self.expr[name] = ck
                        outt["expr"][name] = ck
                        total += len(ck)
        if total > lim["max_keys_total"]:
            self.err(f"Toplam {total} anahtar var; en çok {lim['max_keys_total']} olabilir.")
        if not self.bones and not self.hips and not self.expr and self.src is None and not self.errors:
            self.err("Klip boş: en az bir kemik izi, hips_y, expr ya da source ver.")
        self.clip["tracks"] = outt

    def _times_ok(self, label: str, keys: list, d: float, lim: dict) -> bool:
        if not isinstance(keys, list) or not keys:
            self.err(f"{label}: anahtar listesi boş ya da liste değil.")
            return False
        if len(keys) > lim["max_keys_per_track"]:
            self.err(f"{label}: {len(keys)} anahtar var; bir izde en çok {lim['max_keys_per_track']} olabilir.")
            return False
        prev = -1.0
        for i, k in enumerate(keys):
            if not isinstance(k, dict) or not _num(k.get("t")):
                self.err(f"{label}: {i + 1}. anahtarın 't' (saniye) değeri sayı olmalı.")
                return False
            t = float(k["t"])
            if t < 0 or t > d + 1e-9:
                self.err(f"{label}: {_f(t)} sn anahtarı klibin süresi (0 .. {_f(d)} sn) dışında.")
                return False
            if t <= prev + 1e-9 and i > 0:
                self.err(f"{label}: anahtar zamanları artarak gitmeli ({_f(prev)} sn'den sonra {_f(t)} sn gelmez).")
                return False
            prev = t
            if k.get("ease", "smooth") not in EASES:
                self.err(f"{label}: ease \"{k.get('ease')}\" geçersiz (linear, smooth, in, out, hold).")
                return False
        return True

    def _rot_keys(self, bone: str, keys: Any, d: float, lim: dict) -> list[dict] | None:
        label = f"{bone_tr(bone)} ({bone})"
        if not self._times_ok(label, keys, d, lim):
            return None
        out = []
        for k in keys:
            t = float(k["t"])
            has_e, has_q = "euler_deg" in k, "quat" in k
            if has_e == has_q:
                self.err(f"{label}, {_f(t)} sn: anahtarda tam olarak biri olmalı: euler_deg [x,y,z] ya da quat [x,y,z,w].")
                return None
            nk: dict[str, Any] = {"t": k["t"]}
            if has_e:
                e = k["euler_deg"]
                if not (isinstance(e, list) and len(e) == 3 and all(_num(v) for v in e)):
                    self.err(f"{label}, {_f(t)} sn: euler_deg üç sayı olmalı [x, y, z] (derece).")
                    return None
                if any(abs(v) > 360 for v in e):
                    self.err(f"{label}, {_f(t)} sn: euler_deg açıları ±360° içinde olmalı.")
                    return None
                nk["euler_deg"] = list(e)
            else:
                q = k["quat"]
                if not (isinstance(q, list) and len(q) == 4 and all(_num(v) for v in q)) \
                        or sum(v * v for v in q) < 1e-9:
                    self.err(f"{label}, {_f(t)} sn: quat dört sayı olmalı [x, y, z, w] ve sıfır olmamalı.")
                    return None
                nk["quat"] = list(q)
            nk["ease"] = k.get("ease", "smooth")
            out.append(nk)
        return out

    def _scalar_keys(self, label: str, keys: Any, field: str, d: float, lim: dict, rng: tuple[float, float],
                     unit: str) -> list[dict] | None:
        if not self._times_ok(label, keys, d, lim):
            return None
        out = []
        for k in keys:
            v = k.get(field)
            if not _num(v):
                self.err(f"{label}, {_f(float(k['t']))} sn: '{field}' ({unit}) sayı olmalı.")
                return None
            out.append({"t": k["t"], field: v, "ease": k.get("ease", "smooth")})
        return out


# ----------------------------------------------------------------------------- the evaluation context

def _key_quat(k: dict) -> Quat:
    if "euler_deg" in k:
        e = k["euler_deg"]
        return euler_to_quat(e[0], e[1], e[2])
    return qnorm(tuple(k["quat"]))


class _Eval:
    """Evaluates a parsed (shape-valid) clip: absolute bone quaternions, hips height and expression weights at time t."""

    def __init__(self, p: _Parsed):
        self.p = p
        self.dur = float(p.clip["duration_s"])
        self.tracks = {b: _Keys([(float(k["t"]), _key_quat(k), k["ease"]) for k in ks], IDENTITY)
                       for b, ks in p.bones.items()}
        self.hips = _Keys([(float(k["t"]), float(k["m"]), k["ease"]) for k in p.hips], 0.0) if p.hips else None
        self.expr = {n: _Keys([(float(k["t"]), float(k["w"]), k["ease"]) for k in ks], 0.0) for n, ks in p.expr.items()}
        self.src = p.src
        self.layer = p.clip["layer"]
        lower = {b for b, e in limits()["bones"].items() if e.get("lower_body")}
        src_bones = set(p.src.rot) if p.src is not None else set()
        if self.layer == "upper":
            src_bones -= lower
        self.src_bones = src_bones
        self.out_bones = sorted(set(self.tracks) | src_bones)

    def src_time(self, t: float) -> float:
        c = self.p.src_cfg
        return min(c["start"] + t * c["speed"], c["end"])

    def base_q(self, bone: str, t: float) -> Quat:
        if bone in self.src_bones:
            return self.src.bone_quat(bone, self.src_time(t))
        return self.p.base_pose.get(bone, IDENTITY)

    def delta_q(self, bone: str, t: float) -> Quat:
        tr = self.tracks.get(bone)
        return IDENTITY if tr is None else tr.at(t, slerp)

    def abs_q(self, bone: str, t: float) -> Quat:
        return qnorm(qmul(self.base_q(bone, t), self.delta_q(bone, t)))

    def base_hips(self, t: float) -> float | None:
        if self.src is not None and self.src.pos is not None:
            return self.src.hips_y_at(self.src_time(t))
        return self.p.base_y

    def hips_y(self, t: float) -> float | None:
        if self.layer == "upper":
            return None
        if self.hips is not None:
            return (self.base_hips(t) or 0.0) + self.hips.at(t, _lerp_f)
        if self.src is not None and self.src.pos is not None:
            return self.src.hips_y_at(self.src_time(t))
        return None


# ----------------------------------------------------------------------------- limits

def _decompose(bone: str, q: Quat) -> dict[str, float]:
    e = limits()["bones"][bone]
    order = e["order"]
    vals = dict(zip("xyz", quat_to_euler(q, order)))
    for ax in (order[0].lower(), order[2].lower()):
        ref = e["rest_deg"][ax]
        vals[ax] = ref + angle_deg_wrap(vals[ax] - ref)
    return vals


def _compose(bone: str, vals: dict[str, float]) -> Quat:
    return euler_to_quat(vals["x"], vals["y"], vals["z"], limits()["bones"][bone]["order"])


def _clamp_keys(p: _Parsed, ev: _Eval, notes: list[str]) -> None:
    lim = limits()["bones"]
    for bone, keys in p.bones.items():
        rng = lim[bone]["range_deg"]
        said = 0
        for key in keys:
            t = float(key["t"])
            base = ev.base_q(bone, t)
            absq = qmul(base, _key_quat(key))
            vals = _decompose(bone, absq)
            new = {ax: min(max(vals[ax], rng[ax][0]), rng[ax][1]) for ax in "xyz"}
            over = [ax for ax in "xyz" if abs(new[ax] - vals[ax]) > KEY_CLAMP_EPS_DEG]
            if not over:
                continue
            if p.author == "import":
                ax = over[0]
                p.err(f"{bone_tr(bone)} ({bone}), {_f(t)} sn: {ax} ekseni {_f(vals[ax], 0)}° — doğal aralığın "
                      f"({_f(rng[ax][0], 0)}° .. {_f(rng[ax][1], 0)}°) dışında; içe aktarılan klip kırpılmaz, reddedildi.")
                continue
            old = key.get("euler_deg") or key.get("quat")
            ndelta = qnorm(qmul(qconj(base), _compose(bone, new)))
            e = quat_to_euler(ndelta)
            if abs(e[1]) < 85:
                key.pop("quat", None)
                key["euler_deg"] = [round(v, 2) for v in e]
            else:
                key.pop("euler_deg", None)
                key["quat"] = [round(v, 5) for v in ndelta]
            new_v = key.get("euler_deg") or key.get("quat")
            if said < MAX_NOTES_PER_BONE:
                what = ", ".join(f"{ax} {_f(vals[ax], 0)}° → {_f(new[ax], 0)}°" for ax in over)
                notes.append(f"{bone_tr(bone)} ({bone}), {_f(t)} sn: mutlak açı (dinlenme duruşu dahil) doğal aralığı "
                             f"aşıyordu ({what}); aralık {', '.join(f'{ax} {_f(rng[ax][0], 0)}°..{_f(rng[ax][1], 0)}°' for ax in over)}. "
                             f"Anahtar kırpıldı: {json.dumps(old)} → {json.dumps(new_v)}.")
            elif said == MAX_NOTES_PER_BONE:
                notes.append(f"{bone_tr(bone)}: başka anahtarlar da kırpıldı (burada hepsi yazılmadı).")
            said += 1


def _clamp_scalar(p: _Parsed, label: str, keys: list[dict], field: str, lo: float, hi: float, notes: list[str],
                  unit: str, offset=None) -> None:
    """Clamp a scalar track to [lo, hi]; `offset(t)` shifts the window (hips: the limits are absolute, keys are deltas)."""
    for k in keys:
        v = float(k[field])
        off = offset(float(k["t"])) if offset else 0.0
        nv = min(max(v, lo - off), hi - off)
        if abs(nv - v) <= 1e-9:
            continue
        if p.author == "import":
            p.err(f"{label}, {_f(float(k['t']))} sn: {field}={_f(v, 3)} {unit}, izin verilen {_f(lo, 3)} .. {_f(hi, 3)}; "
                  "içe aktarılan klip kırpılmaz, reddedildi.")
        else:
            k[field] = round(nv, 4)
            notes.append(f"{label}, {_f(float(k['t']))} sn: {field}={_f(v, 3)} {unit} izin verilen aralığın "
                         f"({_f(lo, 3)} .. {_f(hi, 3)}) dışındaydı, {_f(nv, 3)} yapıldı.")


def _speed_scan(ev: _Eval) -> list[dict]:
    """Worst angular-speed excess of every bone at 60 Hz: [{bone, t, v, cap, edge}] (only bones above their cap)."""
    lim = limits()
    gcap = lim["global"]["max_speed_rad_s"]
    n = int(math.ceil(ev.dur * CHECK_HZ - 1e-9)) + 1
    ts = [min(k / CHECK_HZ, ev.dur) for k in range(n)]
    out: list[dict] = []
    for bone in ev.out_bones:
        cap = min(lim["bones"][bone]["speed_rad_s"], gcap)
        prev = None
        worst: dict | None = None
        for t in ts:
            q = ev.abs_q(bone, t)
            if prev is not None:
                dt = max(t - prev[1], 1e-9)
                v = qangle(prev[0], q) / dt
                edge = t <= EDGE_HEAD_S or t >= ev.dur - EDGE_TAIL_S
                c = cap * (EDGE_SPEED_FACTOR if edge else 1.0)
                if v > c * SPEED_TOL and (worst is None or v / c > worst["v"] / worst["cap"]):
                    worst = {"bone": bone, "t": t, "v": v, "cap": c, "edge": edge}
            prev = (q, t)
        if worst is not None:
            out.append(worst)
    return out


def _motion_checks(p: _Parsed, ev: _Eval) -> None:
    """60 Hz sampling of the eased result: per-bone range (slack RANGE_TOL_DEG) and peak angular speed."""
    lim = limits()
    n = int(math.ceil(ev.dur * CHECK_HZ - 1e-9)) + 1
    ts = [min(k / CHECK_HZ, ev.dur) for k in range(n)]
    errs: list[str] = []
    for bone in ev.out_bones:
        if bone not in ev.tracks:
            continue
        e = lim["bones"][bone]
        worst_r: tuple[float, str, float, float, float] | None = None
        for t in ts:
            vals = _decompose(bone, ev.abs_q(bone, t))
            for ax in "xyz":
                lo, hi = e["range_deg"][ax]
                over = max(lo - vals[ax], vals[ax] - hi)
                if over > RANGE_TOL_DEG and (worst_r is None or over > worst_r[0]):
                    worst_r = (over, ax, vals[ax], lo, hi)
        if worst_r is not None:
            over, ax, val, lo, hi = worst_r
            errs.append(f"{bone_tr(bone)} ({bone}): anahtarlar arasındaki geçişte {ax} açısı {_f(val, 0)}° olabiliyor; doğal "
                        f"aralık {_f(lo, 0)}° .. {_f(hi, 0)}°. Ara anahtar ekle ya da hareketi küçült.")
    for w in _speed_scan(ev):
        tail = (f" Klibin ilk {_f(EDGE_HEAD_S)} ve son {_f(EDGE_TAIL_S)} sn'sinde sınır daha sıkı (beden o sırada yumuşakça "
                "giriyor/çıkıyor): hızlı vuruşları ortaya al." if w["edge"] else "")
        errs.append(f"{bone_tr(w['bone'])} ({w['bone']}): {_f(w['t'])} sn civarında {_f(w['v'], 1)} rad/s hızla dönüyor "
                    f"(en çok {_f(w['cap'], 1)} rad/s olabilir); yavaşlat: iki anahtar arasını uzat ya da açıyı küçült.{tail}")
    if ev.layer == "full" and (ev.hips is not None or (ev.src is not None and ev.src.pos is not None)):
        h = lim["hips_y"]
        worst_v, worst_t = 0.0, 0.0
        prev_y = None
        for t in ts:
            y = ev.hips_y(t)
            if y is None:
                continue
            if y < h["range_m"][0] - 0.02 or y > h["range_m"][1] + 0.02:
                errs.append(f"Kalça yüksekliği {_f(t)} sn'de {_f(y, 2)} m olabiliyor; doğal aralık "
                            f"{_f(h['range_m'][0], 2)} .. {_f(h['range_m'][1], 2)} m.")
                break
            if prev_y is not None and abs(y - prev_y) * CHECK_HZ > worst_v:
                worst_v, worst_t = abs(y - prev_y) * CHECK_HZ, t
            prev_y = y
        if worst_v > h["speed_m_s"] * SPEED_TOL:
            errs.append(f"Kalça {_f(worst_t)} sn civarında {_f(worst_v, 1)} m/s hızla yükseliyor/alçalıyor "
                        f"(en çok {_f(h['speed_m_s'], 1)} m/s); yavaşlat.")
    if len(errs) > 12:
        errs = errs[:12] + [f"... ve {len(errs) - 12} sorun daha."]
    p.errors.extend(errs)


# ----------------------------------------------------------------------------- loop seam

def _seam_errors(p: _Parsed, ev: _Eval) -> list[str]:
    """A looped clip is ONE cycle repeated: its first and last values must agree on every channel. -> Turkish sentences naming
    the channels that do not close and by how much (worst first)."""
    found: list[tuple[float, str]] = []
    for bone in ev.out_bones:
        if bone not in ev.tracks:
            continue
        deg = math.degrees(qangle(ev.abs_q(bone, 0.0), ev.abs_q(bone, ev.dur)))
        if deg > SEAM_ROT_DEG:
            found.append((deg / SEAM_ROT_DEG, f"{bone_tr(bone)} ({bone}): turun sonu başından {_f(deg, 1)}° farklı"))
    for name, ks in ev.expr.items():
        d = abs(ks.at(0.0, _lerp_f) - ks.at(ev.dur, _lerp_f))
        if d > SEAM_W:
            found.append((d / SEAM_W, f"ifade {name}: turun sonu başından {_f(d, 2)} ağırlık farklı"))
    if ev.hips is not None:
        d = abs(ev.hips.at(0.0, _lerp_f) - ev.hips.at(ev.dur, _lerp_f))
        if d > SEAM_Y_M:
            found.append((d / SEAM_Y_M, f"kalça yüksekliği: turun sonu başından {_f(d * 100, 1)} cm farklı"))
    found.sort(key=lambda x: -x[0])
    if not found:
        return []
    out = ["Döngü kapanmıyor (tur sonu = tur başı olmalı; tekrar ederken ani sıçrama olur): "
           + "; ".join(m for _k, m in found[:6]) + (f"; ve {len(found) - 6} kanal daha" if len(found) > 6 else "")
           + ". Çare: son anahtarı ilk değere döndür (script'te end \"rest\")."]
    return out


# ----------------------------------------------------------------------------- self-collision

ARM_BONES = {"right": ("rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"),
             "left": ("leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand")}
SIDE_TR = {"right": "sağ", "left": "sol"}
VOLUME_TR = {"head": "başın", "torso": "gövdenin"}


def _pose_at(ev: _Eval, t: float) -> dict[str, Quat]:
    return {b: ev.abs_q(b, t) for b in ev.out_bones}


def _body_of(p: _Parsed) -> move_body.Body:
    """The skeleton the clip is checked on: the standing one, or (a seated / lying base) the same skeleton resting in the base pose."""
    if p.base_name == "rest" or not p.base_pose:
        return move_body.body()
    return move_body.base_body(p.base_name, p.base_pose, p.base_y)


def _frames_at(ev: _Eval, t: float, bd: move_body.Body, pose: dict[str, Quat] | None = None) -> move_body.Frames:
    dy = 0.0
    if ev.layer == "full":
        y = ev.hips_y(t)
        if y is not None:
            dy = (y - bd.rest_hips_y) / bd.pack_scale
    return bd.frames(pose if pose is not None else _pose_at(ev, t), dy)


def collision_text(h: dict, t: float) -> str:
    return (f"{_f(t)} sn: {SIDE_TR[h['side']]} {h['point']} {VOLUME_TR[h['volume']]} içine {_f(h['depth'] * 100, 0)} cm "
            "giriyor")


def _check_collisions(p: _Parsed, ev: _Eval, notes: list[str]) -> None:
    """Hand / forearm inside the head or torso. Imported clips are rejected; for the others the keys of that arm at
    the offending key time are scaled back towards the base pose until it is clear (+ a note); hits BETWEEN keys are
    only reported (add a key or change the hand's path)."""
    bd = _body_of(p)
    key_times = sorted({float(k["t"]) for b, ks in p.bones.items() if b in sum(ARM_BONES.values(), ()) for k in ks})
    if not key_times and not p.src:
        return
    for tk in key_times:
        hits = bd.collisions(_frames_at(ev, tk, bd))
        if not hits:
            continue
        sides = sorted({h["side"] for h in hits})
        if p.author == "import":
            p.err("İçe aktarılan klip kendi içinden geçiyor, reddedildi: " + collision_text(hits[0], tk) + ".")
            return
        for side in sides:
            keys_at = [(b, k) for b in ARM_BONES[side] for k in p.bones.get(b, []) if abs(float(k["t"]) - tk) < 1e-9]
            if not keys_at:
                continue
            orig = {(b, id(k)): _key_quat(k) for b, k in keys_at}

            def apply(s: float) -> None:
                for b, k in keys_at:
                    q = slerp(IDENTITY, orig[(b, id(k))], s)
                    k.pop("euler_deg", None)
                    k["quat"] = [round(v, 5) for v in q]

            lo, hi = 0.0, 1.0
            for _ in range(COLLISION_BISECT):
                mid = (lo + hi) / 2
                apply(mid)
                ev2 = _Eval(p)
                if any(h["side"] == side for h in bd.collisions(_frames_at(ev2, tk, bd))):
                    hi = mid
                else:
                    lo = mid
            apply(lo)
            ev = _Eval(p)
            h0 = next(h for h in hits if h["side"] == side)
            notes.append(f"{collision_text(h0, tk)}; {SIDE_TR[side]} kolun o anahtardaki hareketi %{_f((1 - lo) * 100, 0)} "
                         "küçültüldü (kol gövdeden/başdan geçmesin diye).")
    n = int(math.ceil(ev.dur * COLLISION_CHECK_HZ - 1e-9)) + 1
    seen: set[str] = set()
    for k in range(n):
        t = min(k / COLLISION_CHECK_HZ, ev.dur)
        hits = bd.collisions(_frames_at(ev, t, bd))
        if hits and hits[0]["side"] not in seen:
            seen.add(hits[0]["side"])
            msg = (f"Anahtarlar arasında {collision_text(hits[0], t)}; ara anahtar ekleyip elin yolunu dışarıdan "
                   "dolaştır.")
            if p.author == "import":
                p.err("İçe aktarılan klip kendi içinden geçiyor, reddedildi: " + msg)
            else:
                notes.append(msg)


# ----------------------------------------------------------------------------- public API

def validate(clip: dict, author: str) -> dict:
    """Check a lucyclip. -> {"ok": bool, "clip": cleaned clip (out-of-range keys clamped), "clipped": [Turkish notes],
    "errors": [Turkish sentences]}. `author` is authoritative (written into the cleaned clip): "lucy" / "eray" get their
    out-of-range keys clamped and a note; "import" is rejected, never clamped. Nothing is saved."""
    p = _Parsed(clip, author)
    notes: list[str] = []
    if not p.errors:
        ev = _Eval(p)
        _clamp_keys(p, ev, notes)
        h = limits()["hips_y"]
        if p.hips:
            _clamp_scalar(p, "kalça yüksekliği (hips_y)", p.hips, "m", h["range_m"][0], h["range_m"][1], notes, "m",
                          offset=lambda t: ev.base_hips(t) or 0.0)
        for name, ks in p.expr.items():
            _clamp_scalar(p, f"ifade {name}", ks, "w", 0.0, 1.0, notes, "")
        if not p.errors:
            ev = _Eval(p)   # keys changed
            _check_collisions(p, ev, notes)
        if not p.errors:
            ev = _Eval(p)
            _motion_checks(p, ev)
        if not p.errors and p.loop != "once":
            p.errors.extend(_seam_errors(p, _Eval(p)))
    out = p.clip
    return {"ok": not p.errors, "clip": out, "clipped": notes, "errors": list(p.errors)}


def compile(clip: dict) -> dict:
    """Compile a VALID clip (run `validate` first) into the renderer's form (30 fps absolute quaternions)."""
    p = _Parsed(clip, clip.get("author", "lucy") if isinstance(clip, dict) else "lucy")
    if p.errors:
        raise ValueError("geçersiz klip, önce validate çalıştır: " + p.errors[0])
    ev = _Eval(p)
    d = ev.dur
    cycles, cap = 1, limits()["global"]["max_duration_s"]
    if p.loop != "once":        # one cycle repeated into the longest clip that fits (or the asked count)
        fit = max(1, int(cap / d + 1e-9))
        cycles = fit if p.loop == "until_stopped" else max(1, min(int(p.loop), fit))
    total = d * cycles
    n = int(math.ceil(total * FPS - 1e-9)) + 1
    ts = [min(k / FPS, total) for k in range(n)]
    additive = p.clip["blend"] == "additive"

    def cyc(t: float) -> float:       # time inside the stored cycle (the seam closes, so a boundary may be either end)
        if cycles == 1:
            return t
        return d if t >= total - 1e-9 else t % d
    bones: dict[str, list[float]] = {}
    for bone in ev.out_bones:
        flat: list[float] = []
        prev = None
        for t in ts:
            tt = cyc(t)
            q = ev.delta_q(bone, tt) if additive else ev.abs_q(bone, tt)
            if prev is not None and qdot(prev, q) < 0:
                q = (-q[0], -q[1], -q[2], -q[3])
            prev = q
            flat.extend(round(v, 6) for v in q)
        bones[bone] = flat
    hips: list[float] | None = None
    ys = [ev.hips_y(cyc(t)) for t in ts]
    if all(y is not None for y in ys):
        hips = [round(y or 0.0, 5) for y in ys]
    expr = {name: [round(max(0.0, min(1.0, ks.at(cyc(t), _lerp_f))), 4) for t in ts] for name, ks in ev.expr.items()}
    out = {"id": p.clip["id"], "rev": p.clip["rev"], "duration_s": round((n - 1) / FPS, 6), "fps": FPS,
           "layer": p.clip["layer"], "bones": bones, "hips_y": hips, "expr": expr}
    if additive:
        out["blend"] = "additive"           # `bones` are DELTAS on the live pose; the player makes an additive clip of them
    if p.base_name != "rest":
        out["base"] = p.base_name           # the posture the move was written for (the hand checks it before it plays)
    if p.loop != "once":
        out["loop"] = {"cycle_s": round(d, 6), "cycles": cycles, "until_stopped": p.loop == "until_stopped", "max_s": cap}
    return out


def bone_in_limits(bone: str, q: Quat, slack_deg: float = 0.0) -> bool:
    """True when the ABSOLUTE local rotation `q` of `bone` is inside its limit box (with `slack_deg` of slack)."""
    e = limits()["bones"].get(bone)
    if e is None:
        return False
    vals = _decompose(bone, q)
    return all(e["range_deg"][ax][0] - slack_deg <= vals[ax] <= e["range_deg"][ax][1] + slack_deg for ax in "xyz")


def speed_issues(clip: dict) -> list[dict] | None:
    """Structured speed violations of a (shape-valid) clip: [{bone, t, v, cap, edge}], worst per bone; None when the clip
    does not even parse. Used by the motion-script compiler to decide which stretch of time to lengthen."""
    p = _Parsed(clip, "lucy")
    if p.errors:
        return None
    return _speed_scan(_Eval(p))


__all__ = ["compile", "validate", "known_bones", "limits", "rest", "bone_in_limits", "speed_issues", "SCHEMA", "ID_RE",
           "bases", "base_ref", "base_kind", "base_pose", "base_mismatch", "posture_base"]
