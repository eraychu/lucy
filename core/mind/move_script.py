"""lucymove/1: the motion SCRIPT she writes (beats, named places, semantic body parts) -> a `lucyclip/1` clip.

An LLM is good at "right hand to the chin, elbow out, head tilts" and bad at joint angles (RESEARCH_ANIMATION.md 2.1), so
code owns the angles: named places are computed from the skeleton file (landmarks + body-relative offsets), arms are
solved by analytic two-bone IK (with elbow / palm hints), head / spine / legs / fingers by small semantic parameters.
Then a REPAIR STACK makes the result playable (the order is the order of the work):

  1. resolve every step to a full pose (`_Solver`); unreachable / inside-the-body targets are pulled / pushed with a note
  2. time: each step is stretched until the peak speed and acceleration of every bone fit its limit (never cut amplitude)
  3. anticipation before and overshoot after fast strokes (snap / bounce, or any stroke that is fast anyway); not for linear
  4. pass-through smoothing (no stop at a key where the motion simply goes on)
  5. return to the rest pose (unless end = "hold") + a calm tail (the body fades a one-shot out over ~0.3 s)
  6. leg tracks are sampled densely and reduced (feet stay planted), then `move_clip.validate`: limit clamp, self-collision,
     60 Hz speed check (any residue is turned into more time on the offending step and the clip is rebuilt)

`compile_script(script) -> {"ok", "clip", "notes", "errors", "metrics"}`. Everything she reads is Turkish. Pure stdlib.
"""
from __future__ import annotations

import copy
import math
from typing import Any

from core.mind import move_body, move_clip as mc
from core.mind.move_math import (
    IDENTITY, Quat, Vec, axis_angle, axis_angle_vec, bone_tr, euler_to_quat, frame_quat, qangle, qconj, qmul, qnorm,
    rotate, slerp, swing_twist_angle, vadd, vcross, vdot, vlen, vnorm, vscale, vsub,
)

SCHEMA = "lucymove/2"
SCHEMA_V1 = "lucymove/1"           # legacy amount scales and place reach: kept so a script written for it compiles as it did
DEFAULT_TEMPO = 100.0            # beats per minute: one beat = 0.6 s, the pace of a relaxed hand gesture
MAX_STEPS = 60
MAX_REPEAT = 12
MAX_TOTAL_S = 12.0
EASES = ("soft", "snap", "heavy", "bounce", "linear")
KEY_EASE = {"soft": "smooth", "snap": "out", "heavy": "in", "bounce": "smooth", "linear": "linear"}
PEAK_FACTOR = {"smooth": 1.5, "out": 2.0, "in": 2.0, "linear": 1.0}         # peak speed / mean speed of a stroke
ACCEL_FACTOR = {"smooth": 6.0, "out": 2.0, "in": 2.0, "linear": 0.0}        # peak acceleration x T^2 / angle
SPEED_USE = 0.80                 # plan the stroke at this share of a bone's speed cap (anticipation / overshoot add speed)
ACCEL_USE = 0.80
MIN_STEP_S = 0.12
RETURN_MIN_S = 0.6               # the automatic return to rest
CALM_TAIL_S = 0.35               # held still at the end (the runtime fades the clip out over ~0.3 s)
ANTICIPATE_MIN_DEG = 12.0        # strokes smaller than this get neither anticipation nor overshoot
ANTICIPATE = (0.08, 5.0, 0.10)   # share of the stroke, cap in degrees, max seconds (counter-motion before the stroke)
OVERSHOOT = (0.06, 4.0, 0.14)    # share, cap in degrees, max seconds (past the target, then settle)
BOUNCE_OVERSHOOT = (0.14, 8.0, 0.18)
MAX_FLEX_DEG = 145.0              # elbow / knee never closes further (the limit boxes allow ~150-160)
FORE_TWIST_DEG = (-70.0, -45.0, -25.0, 0.0, 25.0, 45.0, 70.0)   # forearm roll about its own axis, tried in this order
FAST_STROKE_RAD_S = 4.0          # a soft / heavy stroke whose MEAN speed is above this counts as fast
PASS_COS = 0.75                  # two strokes whose directions agree by more than this do not stop at their shared key
KEY_EPS_DEG = 0.15               # a bone whose pose changes less than this in a step gets no key
LEG_SAMPLE_S = 1.0 / 12.0
LEG_TOL_DEG = 0.35
HIPS_TOL_M = 0.002
STRETCH_ROUNDS = 14
VIA_TOL = 0.008                  # waypoints clear a deeper-than-this overlap (the validator only complains past 2 cm)
VIA_ROUNDS = 6                   # rounds in which waypoints may be added for arms that cut through the body

PARTS = ("hand_r", "hand_l", "fingers_r", "fingers_l", "wrist_r", "wrist_l", "sweep_r", "sweep_l", "head", "lean", "twist",
         "shrug", "chest", "bend_knees", "weight", "expr", "bones")
TIMING = ("beats", "hold", "ease")
LOOKS = {"up": (-1.0, 0.0, 0.0), "down": (1.0, 0.0, 0.0), "left": (0.0, -1.0, 0.0), "right": (0.0, 1.0, 0.0),
         "tilt_left": (0.0, 0.0, -1.0), "tilt_right": (0.0, 0.0, 1.0), "center": (0.0, 0.0, 0.0), "forward": (0.0, 0.0, 0.0)}
PLACE_NAMES = ("rest", "hip", "waist", "belly", "chest", "heart", "throat", "chin", "mouth", "nose", "cheek_r", "cheek_l",
               "eye_r", "eye_l", "ear_r", "ear_l", "forehead", "top_of_head", "above_head", "shoulder_r", "shoulder_l", "front",
               "side", "up", "behind_head", "behind_back")
PALMS = ("forward", "back", "in", "out", "up", "down")
ELBOWS = ("down", "out", "back", "up", "in", "forward")
FINGER_PRESETS = ("relaxed", "open", "spread", "fist", "point", "peace", "thumbs_up")
FINGER_NAMES = ("thumb", "index", "middle", "ring", "little")
SPREAD_DEG = 16.0
# Amount scales (degrees at amount 1.0). lucymove/2: 1.0 is the safe full range of the joint chain from the limit table
# (config/move_limits.json), so 0.7 is "most of the way", not a hint. lucymove/1 keeps the old, timid scales.
AMT_V1: dict[str, Any] = {"wrist": (55.0, 25.0, 70.0), "sweep": 40.0, "nod_down": 28.0, "nod_up": 35.0, "turn": 55.0, "tilt": 22.0,
          "fwd": 30.0, "back": 15.0, "side": 12.0, "twist": 35.0, "chest": 8.0, "shrug": 14.0, "knee_drop_m": 0.10,
          "weight_roll": 4.0, "weight_torso": 2.5}
AMT_V2: dict[str, Any] = {"wrist": (70.0, 35.0, 55.0),          # flex, side, twist (twist is held back: the solved arm already uses part of the hand range)
          "sweep": 60.0,                          # upper-arm roll: the forearm swings through about +-60 deg
          "nod_down": 45.0, "nod_up": 60.0, "turn": 80.0, "tilt": 40.0,    # neck + head together
          "fwd": 60.0, "back": 35.0, "side": 30.0, "twist": 60.0,          # whole torso chain, hips (full layer) to chest
          "chest": 18.0, "shrug": 28.0, "knee_drop_m": 0.18, "weight_roll": 8.0, "weight_torso": 5.0}
# share of a torso amount per bone: (hips, spine, chest, upperChest); the hips take a share only in the full layer (feet
# planted by the leg IK), in the upper layer their share goes to the three torso bones in proportion
LEAN_SHARE = {"fwd": (0.35, 0.30, 0.20, 0.15), "back": (0.20, 0.35, 0.25, 0.20), "side": (0.25, 0.30, 0.25, 0.20),
              "twist": (0.0, 0.35, 0.35, 0.30)}
LEAN_SHARE_V1 = (0.0, 0.40, 0.35, 0.25)
HEAD_NECK_SHARE = (0.35, 0.65)         # neck, head
REACH_V1, REACH_V2 = 0.985, 0.997       # share of the full arm length the IK may stretch to (V2: the arm is nearly straight)
CURL = {   # preset -> curl per finger (0 straight .. 1 closed), spread 0..1, hint palm for the hand
    "open": ({f: 0.0 for f in FINGER_NAMES}, 0.1, None),
    "spread": ({f: 0.0 for f in FINGER_NAMES}, 1.0, None),
    "fist": ({"thumb": 0.8, "index": 1.0, "middle": 1.0, "ring": 1.0, "little": 1.0}, 0.0, None),
    "point": ({"thumb": 0.6, "index": 0.0, "middle": 1.0, "ring": 1.0, "little": 1.0}, 0.0, None),
    "peace": ({"thumb": 0.8, "index": 0.0, "middle": 0.0, "ring": 1.0, "little": 1.0}, 0.7, None),
    "thumbs_up": ({"thumb": 0.0, "index": 1.0, "middle": 1.0, "ring": 1.0, "little": 1.0}, 0.0, "in"),
}


def _f(v: float, n: int = 1) -> str:
    return f"{v:.{n}f}"


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ============================================================================= parsing

class _Parse:
    """Turns the raw script into a flat list of steps with checked fields; collects Turkish errors / notes."""

    def __init__(self, script: Any):
        self.errors: list[str] = []
        self.notes: list[str] = []
        self.placed: set[str] = set()      # hands that have a place by this step
        self.steps: list[dict] = []
        self.layer = "upper"
        self.tempo = DEFAULT_TEMPO
        self.end = "rest"
        self.base = "rest"                 # "rest" (standing) | "sit" | "lie": the posture the move is written for
        self.loop: Any = "once"            # "once" | "until_stopped" | a cycle count
        self.blend = "override"            # "override" | "additive"
        self.duration_s: float | None = None
        self.header: dict = {}
        self.version = 2                   # 2 = calibrated amounts (the default); 1 only for a script that says "lucymove/1"
        self._go(script)

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def _go(self, s: Any) -> None:
        if not isinstance(s, dict):
            self.err("Hareket betiği bir JSON nesnesi (sözlük) olmalı: {\"id\", \"title\", \"meaning\", \"steps\": [...]}.")
            return
        sch = s.get("schema", SCHEMA)
        if sch not in (SCHEMA, SCHEMA_V1):
            self.err(f"'schema' \"{SCHEMA}\" olmalı (ya da hiç yazma).")
        elif sch == SCHEMA_V1:
            self.version = 1
            self.notes.append(f"Betik \"{SCHEMA_V1}\" yazıyor: eski küçük miktar ölçekleri (lean 1.0 = 30°) ve eski yer menzili "
                              f"kullanıldı. Yeni ölçekler (lean 1.0 = 60°, side/front/up kol tam açık) için 'schema' alanını hiç yazma.")
        for k in s:
            if k not in ("schema", "id", "title", "meaning", "layer", "tempo", "duration_s", "end", "steps", "author", "rev",
                         "created", "base", "loop", "blend"):
                self.err(f"Betikte bilinmeyen alan '{k}'. Başlık alanları: id, title, meaning, layer, base, loop, blend, tempo, "
                         "duration_s, end, steps.")
        self.header = {k: s[k] for k in ("id", "title", "meaning", "created") if k in s}
        self.layer = s.get("layer", "upper")
        if self.layer not in mc.LAYERS:
            self.err("'layer' \"upper\" (üst beden) ya da \"full\" (tüm beden) olmalı.")
            self.layer = "upper"
        self._base_loop_blend(s)
        tempo = s.get("tempo", DEFAULT_TEMPO)
        if not _num(tempo) or not 20 <= tempo <= 300:
            self.err("'tempo' dakikadaki vuruş sayısı: 20 ile 300 arasında bir sayı olmalı (varsayılan 100; 1 vuruş = 0.6 sn).")
        else:
            self.tempo = float(tempo)
        end = s.get("end", "rest")
        if end not in ("rest", "hold"):
            self.err("'end' \"rest\" (başladığı duruşa dön) ya da \"hold\" (son duruşta kal) olmalı.")
        else:
            self.end = end
        if self.loop != "once" and self.end != "rest":
            self.err("'loop' ile end \"hold\" olmaz: tur başlangıç duruşuna dönmeli ki tekrar ederken sıçrama olmasın (end \"rest\").")
        if "duration_s" in s:
            d = s["duration_s"]
            if not _num(d) or not 0.3 <= d <= MAX_TOTAL_S:
                self.err(f"'duration_s' 0.3 ile {MAX_TOTAL_S:g} sn arasında olmalı (yazmazsan süre vuruşlardan gelir).")
            else:
                self.duration_s = float(d)
        raw = s.get("steps")
        if not isinstance(raw, list) or not raw:
            self.err("'steps' boş olmayan bir liste olmalı: [{\"beats\": 1, \"hand_r\": \"chin\"}, ...].")
            return
        out: list[dict] = []
        self._steps(raw, out, "", 1.0, 0)
        if len(out) > MAX_STEPS:
            self.err(f"Betik {len(out)} adım olmuş (tekrarlar dahil); en çok {MAX_STEPS} olabilir.")
        self.steps = out
        if not self.errors and not any(st["fields"] for st in out):
            self.err("Hiçbir adımda beden parçası yok: en az bir hand_r / hand_l / head / lean / ... yaz.")

    def _base_loop_blend(self, s: dict) -> None:
        b = s.get("base", "rest")
        if b in ("rest", "stand", "standing", None):
            self.base = "rest"
        elif b in mc.BASE_NAMES:
            self.base = b
        else:
            self.err("'base' \"stand\" (ayakta, varsayılan), \"sit\" (otururken) ya da \"lie\" (yatarken) olmalı.")
        if self.base != "rest" and s.get("layer", "upper") != "upper":
            self.err(f"base \"{self.base}\" ile layer \"upper\" olmalı: oturur / yatarken bacaklar ve kalça tabanın kalır, adım ya da diz hareketi yok.")
            self.layer = "upper"
        lp = s.get("loop", "once")
        if lp is None or lp is False or lp == "once":
            self.loop = "once"
        elif lp is True or lp == "until_stopped":
            self.loop = "until_stopped"
        elif isinstance(lp, int) and not isinstance(lp, bool) and mc.LOOP_MIN <= lp <= mc.LOOP_MAX_COUNT:
            self.loop = lp
        else:
            self.err(f"'loop' true / \"until_stopped\" (durdurulana dek, en çok {mc.limits()['global']['max_duration_s']:g} sn'lik klip), "
                     f"{mc.LOOP_MIN}..{mc.LOOP_MAX_COUNT} arası tur sayısı ya da \"once\" olmalı.")
        bl = s.get("blend", "override")
        if bl not in mc.BLENDS:
            self.err("'blend' \"override\" (varsayılan: o an ne yapıyorsa üstüne yazar) ya da \"additive\" (yaptığının ÜSTÜNE ekler) olmalı.")
        else:
            self.blend = bl
        if self.blend == "additive" and (self.layer != "upper" or self.base != "rest"):
            self.err("blend \"additive\" yalnız layer \"upper\" ve ayakta (base \"stand\") yazılan harekette olur: delta, o an hangi duruştaysan onun üstüne biner.")

    def _steps(self, raw: list, out: list[dict], prefix: str, scale: float, depth: int) -> None:
        for i, st in enumerate(raw):
            label = f"{prefix}{i + 1}. adım"
            if not isinstance(st, dict):
                self.err(f"{label}: bir sözlük olmalı.")
                continue
            if "repeat" in st:
                n, decay = st.get("repeat"), st.get("decay", 1.0)
                sub = st.get("steps")
                if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_REPEAT:
                    self.err(f"{label}: 'repeat' 1 ile {MAX_REPEAT} arasında tam sayı olmalı.")
                    continue
                if not _num(decay) or not 0.2 <= decay <= 1.0:
                    self.err(f"{label}: 'decay' 0.2 ile 1 arasında olmalı (her tekrarda hareket bu kadar küçülür).")
                    continue
                if not isinstance(sub, list) or not sub or depth >= 2:
                    self.err(f"{label}: 'repeat' grubunun 'steps' listesi dolu olmalı (en çok iki kat iç içe).")
                    continue
                for k in set(st) - {"repeat", "decay", "steps"}:
                    self.err(f"{label}: tekrar grubunda bilinmeyen alan '{k}'.")
                for r in range(n):
                    self._steps(sub, out, f"{prefix}{i + 1}.{r + 1}/", scale * (decay ** r), depth + 1)
                continue
            self._one(st, label, out, scale)

    def _one(self, st: dict, label: str, out: list[dict], scale: float) -> None:
        for k in st:
            if k not in PARTS and k not in TIMING:
                self.err(f"{label}: bilinmeyen alan '{k}'. Süre alanları: beats, hold, ease. Beden alanları: " + ", ".join(PARTS) + ".")
        beats = st.get("beats", 1.0)
        if not _num(beats) or beats <= 0 or beats > 16:
            self.err(f"{label}: 'beats' (adımın varma süresi, vuruş) 0'dan büyük, en çok 16 bir sayı olmalı; {beats!r} olmaz.")
            beats = 1.0
        hold = st.get("hold", 0.0)
        if not _num(hold) or hold < 0 or hold > 16:
            self.err(f"{label}: 'hold' (bekleme, vuruş) 0 ile 16 arasında olmalı.")
            hold = 0.0
        ease = st.get("ease", "soft")
        if ease not in EASES:
            self.err(f"{label}: 'ease' şunlardan biri olmalı: {', '.join(EASES)} (soft yumuşak, snap çabuk-dur, heavy ağır-başla, "
                     "bounce zıplayarak, linear düz).")
            ease = "soft"
        fields: dict[str, Any] = {}
        for k in PARTS:
            if k in st:
                v = self._field(k, st[k], label, scale)
                if v is not None:
                    fields[k] = v
        out.append({"label": label, "beats": float(beats), "hold": float(hold), "ease": ease, "fields": fields})

    # ---- one body-part field -------------------------------------------------------------------------------------
    def _amt(self, v: Any, name: str, label: str, lo: float = -1.0, hi: float = 1.0) -> float | None:
        if not _num(v):
            self.err(f"{label}: {name} bir sayı olmalı ({_f(lo, 0)} .. {_f(hi, 0)}).")
            return None
        if v < lo or v > hi:
            self.notes.append(f"{label}: {name} = {v:g} sınırın dışındaydı, {min(max(v, lo), hi):g} yapıldı.")
        return float(min(max(v, lo), hi))

    def _field(self, k: str, v: Any, label: str, scale: float) -> Any:
        if v is None:
            return None
        if k in ("hand_r", "hand_l"):
            return self._hand(k, v, label, scale)
        if k in ("fingers_r", "fingers_l"):
            return self._fingers(k, v, label)
        if k in ("wrist_r", "wrist_l"):
            if not isinstance(v, dict) or not set(v) <= {"flex", "side", "twist"}:
                self.err(f"{label}: {k} {{\"flex\": -1..1, \"side\": -1..1, \"twist\": -1..1}} olmalı (flex avuç yönüne kırar, side yana, twist döndürür).")
                return None
            return {a: (self._amt(x, f"{k}.{a}", label) or 0.0) * scale for a, x in v.items()}
        if k in ("sweep_r", "sweep_l", "twist", "chest", "weight", "bend_knees"):
            lo = 0.0 if k == "bend_knees" else -1.0
            if k == "chest" and isinstance(v, str):
                v = {"open": 1.0, "closed": -1.0, "neutral": 0.0}.get(v, v)
            a = self._amt(v, k, label, lo, 1.0)
            if k in ("weight", "bend_knees") and self.layer != "full":
                self.err(f"{label}: {k} bacak hareketidir; layer \"full\" olmalı (üst beden klibi bacağı oynatmaz)." if self.base == "rest"
                         else f"{label}: {k} bacak hareketidir; oturur / yatarken bacaklar ve kalça tabanın kalır, onları hareket ettiremezsin.")
            return None if a is None else a * scale
        if k == "lean":
            if _num(v):
                a = self._amt(v, "lean", label)
                return None if a is None else {"fwd": a * scale, "side": 0.0}
            if isinstance(v, dict) and set(v) <= {"fwd", "side"}:
                return {a: (self._amt(x, f"lean.{a}", label) or 0.0) * scale for a, x in v.items()}
            self.err(f"{label}: lean bir sayı (öne +, arkaya -) ya da {{\"fwd\": -1..1, \"side\": -1..1}} olmalı (side + = sağa).")
            return None
        if k == "shrug":
            if _num(v):
                a = self._amt(v, "shrug", label, 0.0, 1.0)
                return None if a is None else {"right": a * scale, "left": a * scale}
            if isinstance(v, dict) and set(v) <= {"r", "l"}:
                return {("right" if a == "r" else "left"): (self._amt(x, f"shrug.{a}", label, 0.0, 1.0) or 0.0) * scale
                        for a, x in v.items()}
            self.err(f"{label}: shrug 0..1 bir sayı (omuzlar kalkar) ya da {{\"r\": 0..1, \"l\": 0..1}} olmalı.")
            return None
        if k == "head":
            if isinstance(v, str):
                if v not in LOOKS:
                    self.err(f"{label}: head \"{v}\" tanınmıyor; adlar: {', '.join(LOOKS)}; ya da {{\"nod\", \"turn\", \"tilt\"}} sayıları.")
                    return None
                nod, turn, tilt = LOOKS[v]
                if self.version >= 2:       # the words keep their old size (about 55 deg turn, 28 / 35 deg nod): only numbers are full range
                    nod *= (AMT_V1["nod_down"] / AMT_V2["nod_down"]) if nod > 0 else (AMT_V1["nod_up"] / AMT_V2["nod_up"])
                    turn *= AMT_V1["turn"] / AMT_V2["turn"]
                    tilt *= AMT_V1["tilt"] / AMT_V2["tilt"]
                return {"nod": nod * scale, "turn": turn * scale, "tilt": tilt * scale}
            if isinstance(v, dict) and set(v) <= {"nod", "turn", "tilt"}:
                return {a: (self._amt(x, f"head.{a}", label) or 0.0) * scale for a, x in v.items()}
            self.err(f"{label}: head {{\"nod\": -1..1 (+ öne eğ), \"turn\": -1..1 (+ sağa), \"tilt\": -1..1 (+ sağ omza)}} ya da "
                     f"bir ad ({', '.join(LOOKS)}) olmalı.")
            return None
        if k == "expr":
            if not isinstance(v, dict) or not v:
                self.err(f"{label}: expr {{\"happy\": 0..1, ...}} olmalı; ifadeler: {', '.join(mc.EXPR_KEYS)}.")
                return None
            res: dict[str, float] = {}
            for name, w in v.items():
                if name in mc.VISEMES:
                    self.err(f"{label}: expr '{name}' bir ağız şekli; ağzı konuşma yönetir, buradan oynatılamaz.")
                elif name not in mc.EXPR_KEYS:
                    self.err(f"{label}: bilinmeyen ifade '{name}' (kullanılabilir: {', '.join(mc.EXPR_KEYS)}).")
                else:
                    a = self._amt(w, f"expr.{name}", label, 0.0, 1.0)
                    if a is not None:
                        res[name] = a
            return res or None
        if k == "bones":
            return self._bones(v, label)
        return None

    def _bones(self, v: Any, label: str) -> dict | None:
        if not isinstance(v, dict) or not v:
            self.err(f"{label}: bones {{\"rightHand\": {{\"euler_deg\": [x, y, z]}}}} biçiminde olmalı (dinlenme duruşuna eklenen delta; yalnız sözcüklerin yetmediği yerde kullan).")
            return None
        known = mc.limits()["bones"]
        res: dict[str, Quat | None] = {}
        for bone, key in v.items():
            if bone not in known:
                self.err(f"{label}: bilinmeyen kemik '{bone}'. Kullanılabilir kemikler: {', '.join(sorted(known))}.")
                continue
            if self.layer == "upper" and known[bone].get("lower_body"):
                self.err(f"{label}: {bone_tr(bone)} ({bone}) alt beden kemiği; layer \"full\" yap.")
                continue
            if key is None:
                res[bone] = None
            elif isinstance(key, dict) and isinstance(key.get("euler_deg"), list) and len(key["euler_deg"]) == 3 \
                    and all(_num(x) and abs(x) <= 360 for x in key["euler_deg"]):
                e = key["euler_deg"]
                res[bone] = euler_to_quat(e[0], e[1], e[2])
            elif isinstance(key, dict) and isinstance(key.get("quat"), list) and len(key["quat"]) == 4 \
                    and all(_num(x) for x in key["quat"]):
                res[bone] = qnorm(tuple(key["quat"]))
            else:
                self.err(f"{label}: bones.{bone} {{\"euler_deg\": [x, y, z]}} (derece, en çok ±360) ya da {{\"quat\": [x, y, z, w]}} olmalı.")
        return res or None

    def _fingers(self, k: str, v: Any, label: str) -> dict | None:
        if isinstance(v, str):
            if v not in FINGER_PRESETS:
                self.err(f"{label}: {k} \"{v}\" tanınmıyor; hazır duruşlar: {', '.join(FINGER_PRESETS)}; ya da "
                         "{\"index\": 0..1, \"middle\": 0..1, ... \"spread\": 0..1} (0 düz, 1 kıvrık).")
                return None
            return {"preset": v}
        if isinstance(v, dict) and set(v) <= set(FINGER_NAMES) | {"curl", "spread"}:
            curl = {}
            base = self._amt(v["curl"], f"{k}.curl", label, 0.0, 1.0) if "curl" in v else None
            for f in FINGER_NAMES:
                if f in v:
                    a = self._amt(v[f], f"{k}.{f}", label, 0.0, 1.0)
                    if a is not None:
                        curl[f] = a
                elif base is not None:
                    curl[f] = base
            spread = self._amt(v["spread"], f"{k}.spread", label, 0.0, 1.0) if "spread" in v else None
            return {"curl": curl, "spread": spread}
        self.err(f"{label}: {k} bir ad ({', '.join(FINGER_PRESETS)}) ya da {{\"index\": 0..1, ..., \"spread\": 0..1}} olmalı.")
        return None

    def _hand(self, k: str, v: Any, label: str, scale: float) -> dict | None:
        if isinstance(v, str):
            v = {"at": v}
        if not isinstance(v, dict):
            self.err(f"{label}: {k} bir yer adı (örn. \"chin\") ya da {{\"at\": \"chin\", \"offset\": [sağ, yukarı, ileri], "
                     "\"elbow\": \"out\", \"palm\": \"in\"}} olmalı.")
            return None
        extra = set(v) - {"at", "offset", "point", "frame", "elbow", "palm"}
        if extra:
            self.err(f"{label}: {k} içinde bilinmeyen alan '{sorted(extra)[0]}' (at, offset, point, frame, elbow, palm).")
            return None
        spec: dict[str, Any] = {}
        side = "right" if k.endswith("_r") else "left"
        if "at" in v and "point" in v:
            self.err(f"{label}: {k} için ya 'at' (yer adı) ya 'point' (nokta) yaz, ikisini birden değil.")
            return None
        if "at" in v:
            if v["at"] not in PLACE_NAMES:
                self.err(f"{label}: bilinmeyen yer '{v['at']}'. Kullanılabilir yerler: {', '.join(PLACE_NAMES)}.")
                return None
            spec["at"] = v["at"]
        elif "point" in v:
            p = v["point"]
            if not (isinstance(p, list) and len(p) == 3 and all(_num(x) for x in p)):
                self.err(f"{label}: point [sağ, yukarı, ileri] üç sayı olmalı (kol boyu biriminde).")
                return None
            frame = v.get("frame", "chest")
            if frame not in ("chest", "head", "hips", "shoulder", "world"):
                self.err(f"{label}: frame şunlardan biri olmalı: chest, head, hips, shoulder, world.")
                return None
            spec["point"] = [float(x) for x in p]
            spec["frame"] = frame
        elif side in self.placed and set(v) & {"offset", "elbow", "palm"}:
            spec["partial"] = True          # only changes the offset / hints of the place this hand already has
        else:
            self.err(f"{label}: {k} için 'at' (yer adı) ya da 'point' gerekli (yalnız offset / elbow / palm yazmak, elin önceki "
                     "adımda bir yeri varsa olur).")
            return None
        if "offset" in v:
            o = v["offset"]
            if not (isinstance(o, list) and len(o) == 3 and all(_num(x) and abs(x) <= 2 for x in o)):
                self.err(f"{label}: offset [sağ, yukarı, ileri] üç sayı olmalı (kol boyunun katı, en çok ±2).")
                return None
            spec["offset"] = [float(x) * scale for x in o]
        if "elbow" in v:
            if v["elbow"] not in ELBOWS:
                self.err(f"{label}: elbow şunlardan biri olmalı: {', '.join(ELBOWS)}.")
                return None
            spec["elbow"] = v["elbow"]
        if "palm" in v:
            if v["palm"] not in PALMS:
                self.err(f"{label}: palm şunlardan biri olmalı: {', '.join(PALMS)} (avucun baktığı yön).")
                return None
            spec["palm"] = v["palm"]
        if spec.get("at") == "rest":
            self.placed.discard(side)
        elif "at" in spec or "point" in spec:
            self.placed.add(side)
        return spec


# ============================================================================= geometry / solver

def _unit(v: Vec) -> Vec:
    return vnorm(v)


def _rot_about(axis: Vec, v: Vec, rad: float) -> Vec:
    return rotate(axis_angle_vec(axis, rad), v)


def _new_arm() -> dict:
    return {"hand": None, "fingers": None, "wrist": [0.0, 0.0, 0.0], "sweep": 0.0}


def _new_state() -> dict:
    return {"fwd": 0.0, "side": 0.0, "twist": 0.0, "chest": 0.0, "shrug": {"right": 0.0, "left": 0.0},
            "head": [0.0, 0.0, 0.0], "arm": {"right": _new_arm(), "left": _new_arm()}, "bend": 0.0, "weight": 0.0,
            "expr": {}, "raw": {}}


def _apply(state: dict, fields: dict, touched: set[str]) -> None:
    for k, v in fields.items():
        if k in ("hand_r", "hand_l"):
            side = "right" if k.endswith("_r") else "left"
            prev = state["arm"][side]["hand"]
            if v.get("partial") and prev and not prev.get("rest"):
                state["arm"][side]["hand"] = {**prev, **{a: b for a, b in v.items() if a != "partial"}}
            else:
                state["arm"][side]["hand"] = {"rest": True} if v.get("at") == "rest" else v
            touched.add(f"arm_{side}")
        elif k in ("fingers_r", "fingers_l"):
            side = "right" if k.endswith("_r") else "left"
            if "preset" in v and v["preset"] == "relaxed":
                state["arm"][side]["fingers"] = {"relaxed": True}
            elif "preset" in v:
                curl, spread, palm = CURL[v["preset"]]
                state["arm"][side]["fingers"] = {"curl": dict(curl), "spread": spread, "palm": palm}
            else:
                prev = state["arm"][side]["fingers"]
                curl = dict((prev or {}).get("curl") or {f: 0.0 for f in FINGER_NAMES})
                curl.update(v["curl"])
                spread = v["spread"] if v["spread"] is not None else (prev or {}).get("spread", 0.0)
                state["arm"][side]["fingers"] = {"curl": curl, "spread": spread, "palm": None}
            touched.add(f"fingers_{side}")
        elif k in ("wrist_r", "wrist_l"):
            side = "right" if k.endswith("_r") else "left"
            for i, a in enumerate(("flex", "side", "twist")):
                if a in v:
                    state["arm"][side]["wrist"][i] = v[a]
            touched.add(f"arm_{side}")
        elif k in ("sweep_r", "sweep_l"):
            side = "right" if k.endswith("_r") else "left"
            state["arm"][side]["sweep"] = v
            touched.add(f"arm_{side}")
        elif k == "head":
            for i, a in enumerate(("nod", "turn", "tilt")):
                if a in v:
                    state["head"][i] = v[a]
            touched.add("head")
        elif k == "lean":
            state["fwd"] = v.get("fwd", state["fwd"])
            state["side"] = v.get("side", state["side"])
            touched.add("torso")
        elif k == "twist":
            state["twist"] = v
            touched.add("torso")
        elif k == "chest":
            state["chest"] = v
            touched.add("torso")
        elif k == "shrug":
            state["shrug"].update(v)
            touched.add("shoulders")
        elif k == "bend_knees":
            state["bend"] = v
            touched.add("legs")
        elif k == "weight":
            state["weight"] = v
            touched.add("legs")
            touched.add("torso")
        elif k == "expr":
            state["expr"].update(v)
        elif k == "bones":
            for b, q in v.items():
                if q is None:
                    state["raw"].pop(b, None)
                else:
                    state["raw"][b] = q


def _ang(axis: str, deg: float) -> Quat:
    return axis_angle(axis, deg)


class _Solver:
    """Semantic state -> absolute local quaternions of every bone in the touched groups."""

    def __init__(self, layer: str, version: int = 2, base: str = "rest"):
        self.base = base
        self.bd = move_body.body_for(base)       # the standing body, or the same skeleton resting in the seated / lying pose
        self.rest = self.bd.rest
        self.layer = layer
        self.version = version
        self.amt = AMT_V2 if version >= 2 else AMT_V1
        self.reach = REACH_V2 if version >= 2 else REACH_V1
        self.hinge = version >= 2 and layer == "full"       # a lean in the full layer bends at the hips, the feet stay planted
        fr0 = self.bd.frames()
        self.foot_rest = {s: (fr0.pos(f"{s}Foot"), fr0.rot(f"{s}Foot")) for s in ("right", "left")}
        self.notes: list[str] = []
        self._touched: set[str] = set()
        self._said: set[str] = set()
        self._knee_pole: dict[str, Vec] = {}
        for sd in ("right", "left"):
            k, hp, ft = fr0.pos(f"{sd}LowerLeg"), fr0.pos(f"{sd}UpperLeg"), fr0.pos(f"{sd}Foot")
            ax = _unit(vsub(ft, hp))
            self._knee_pole[sd] = vsub(vsub(k, hp), vscale(ax, vdot(vsub(k, hp), ax)))

    def note(self, msg: str) -> None:
        if msg not in self._said:
            self._said.add(msg)
            self.notes.append(msg)

    # ---- torso / head ------------------------------------------------------------------------------------------------
    def _torso_split(self, st: dict) -> dict[str, tuple[float, float, float]]:
        """Lean / twist / chest as degrees per bone, {bone: (pitch, roll, yaw)}. A torso amount is spread over the chain (V2:
        hips -> spine -> chest -> upperChest) so a big lean is a bend of the whole body, not a fold of one joint. The hips take
        their share only in the full layer (`hinge`; the leg IK keeps the feet planted); elsewhere it goes to the torso bones."""
        a = self.amt
        fwd_key = "fwd" if st["fwd"] >= 0 else "back"
        amount = {"fwd": st["fwd"] * a[fwd_key], "side": st["side"] * a["side"] - st["weight"] * a["weight_torso"],
                  "twist": -st["twist"] * a["twist"]}            # + twist = to her right (rotation about +y turns left)
        shares = {"fwd": LEAN_SHARE_V1, "side": LEAN_SHARE_V1, "twist": LEAN_SHARE_V1} if self.version < 2 else \
            {"fwd": LEAN_SHARE[fwd_key], "side": LEAN_SHARE["side"], "twist": LEAN_SHARE["twist"]}
        opn = -st["chest"] * a["chest"]
        out: dict[str, tuple[float, float, float]] = {}
        for i, bone in enumerate(("hips", "spine", "chest", "upperChest")):
            if bone == "hips" and not self.hinge:
                continue
            sh = {}
            for k, v in shares.items():
                sh[k] = v[i] if self.hinge else (v[i] / (1.0 - v[0]) if v[0] < 1.0 else 0.0)
            extra = opn if bone == "chest" else (opn * 0.6 if bone == "upperChest" else 0.0)
            out[bone] = (amount["fwd"] * sh["fwd"] + extra, amount["side"] * sh["side"], amount["twist"] * sh["twist"])
        return out

    def torso(self, st: dict, touched: set[str]) -> dict[str, Quat]:
        pose: dict[str, Quat] = {}
        a = self.amt
        if "torso" in touched:
            for bone, (pitch, roll, yaw) in self._torso_split(st).items():
                if bone == "hips":                  # the hips are posed with the legs (`legs`)
                    continue
                d = qmul(qmul(_ang("X", pitch), _ang("Z", roll)), _ang("Y", yaw))
                pose[bone] = qmul(self.rest[bone], d)
        if "shoulders" in touched:
            for side, sgn in (("right", -1.0), ("left", 1.0)):
                pose[f"{side}Shoulder"] = qmul(self.rest[f"{side}Shoulder"], _ang("Z", sgn * st["shrug"][side] * a["shrug"]))
        if "head" in touched:
            nod, turn, tilt = st["head"]
            nod_deg = nod * (a["nod_down"] if nod >= 0 else a["nod_up"])
            for bone, share in zip(("neck", "head"), HEAD_NECK_SHARE):
                d = qmul(qmul(_ang("X", nod_deg * share), _ang("Z", tilt * a["tilt"] * share)),
                         _ang("Y", -turn * a["turn"] * share))
                pose[bone] = qmul(self.rest[bone], d)
        return pose

    # ---- legs (full layer): feet stay where the idle pose has them --------------------------------------------------
    def _leg_ik(self, side: str, hips_q: Quat, dy: float) -> tuple[Quat, Quat, Quat, bool]:
        """Leg bones that keep the foot where the idle pose has it, for the given hips orientation / height. The IK knows the
        rest rotation of the lower leg (its hinge is not exactly the local x axis) and starts from the rest knee direction."""
        bd = self.bd
        fr = bd.frames({"hips": hips_q}, dy)
        tgt, foot_rot = self.foot_rest[side]
        pr = fr.rot("hips")
        q1, q2, ok, _ = self._two_bone(side + "UpperLeg", side + "LowerLeg", side + "Foot", pr, fr.pos(f"{side}UpperLeg"), tgt,
                                       self._knee_pole[side], (1.0, 0.0, 0.0), rest2=self.rest[side + "LowerLeg"], reach=0.999)
        w2 = qmul(qmul(pr, q1), q2)
        return q1, q2, qnorm(qmul(qconj(w2), foot_rot)), ok

    def legs(self, st: dict, pose: dict[str, Quat]) -> float:
        """Legs / hips of the full layer: hips lower and roll, the feet stay planted (IK). Zero values give the rest pose."""
        bend, weight = st["bend"], st["weight"]
        dy = -bend * self.amt["knee_drop_m"] - abs(weight) * 0.006
        h_pitch, h_roll = 0.0, 0.0
        if self.hinge and "torso" in self._touched:                 # the hips' share of a lean / side lean
            h_pitch, h_roll, _yaw = self._torso_split(st)["hips"]
        hips_q = qmul(self.rest["hips"], qmul(_ang("X", h_pitch), _ang("Z", h_roll - weight * self.amt["weight_roll"])))
        pose["hips"] = hips_q
        for side in ("right", "left"):
            u, l = f"{side}UpperLeg", f"{side}LowerLeg"
            if abs(bend) < 1e-9 and abs(weight) < 1e-9 and abs(h_pitch) < 1e-9 and abs(h_roll) < 1e-9:
                pose[u], pose[l], pose[f"{side}Foot"] = self.rest[u], self.rest[l], self.rest[f"{side}Foot"]
                continue
            q1, q2, qf, ok = self._leg_ik(side, hips_q, dy)
            pose[u], pose[l], pose[f"{side}Foot"] = q1, q2, qf
            if not ok:
                self.note(f"Bacaklar ayakları yerinde tutamadı ({'sağ' if side == 'right' else 'sol'}); diz bükmeyi azalt.")
        return dy

    # ---- generic two-bone IK ----------------------------------------------------------------------------------------
    def _two_bone(self, b1: str, b2: str, b3: str, parent_rot: Quat, s: Vec, target: Vec, pole: Vec, hinge: Vec,
                  max_flex_deg: float = MAX_FLEX_DEG, rest2: Quat = IDENTITY, reach: float = 0.985,
                  ) -> tuple[Quat, Quat, bool, Vec]:
        """Local rotations of bone 1 (parent frame `parent_rot`) and bone 2 so that the END of bone 2 (= origin of b3) is at
        `target` (pulled to the reachable sphere), the middle joint towards `pole`, flexion about `hinge` (local axis of
        bone 2, positive = bends). -> (q1, q2, reached, achieved end point)."""
        bd = self.bd
        l1, l2 = vlen(bd.offset[b2]), vlen(bd.offset[b3])
        d1, d2 = _unit(bd.offset[b2]), _unit(rotate(rest2, bd.offset[b3]))
        hinge = _unit(rotate(rest2, hinge))
        if rest2 != IDENTITY:       # the hinge must be square to both bones, or the end point cannot be exact
            nrm = vcross(d1, d2)
            if vlen(nrm) > 0.05:
                hinge = _unit(nrm) if vdot(nrm, hinge) >= 0 else _unit(vscale(nrm, -1.0))
            else:
                hinge = _unit(vsub(hinge, vscale(d1, vdot(hinge, d1))))
        w = vsub(target, s)
        dist = vlen(w)
        dmax = (l1 + l2) * reach
        dmin = max(abs(l1 - l2) + 0.02, math.sqrt(l1 * l1 + l2 * l2 - 2 * l1 * l2 * math.cos(math.pi - math.radians(max_flex_deg))))
        reached = dmin <= dist <= dmax
        dist_c = min(max(dist, dmin), dmax)
        wn = _unit(w) if dist > 1e-9 else (0.0, -1.0, 0.0)
        cos_a = (l1 * l1 + dist_c * dist_c - l2 * l2) / (2 * l1 * dist_c)
        alpha = math.acos(max(-1.0, min(1.0, cos_a)))
        p = vsub(pole, vscale(wn, vdot(pole, wn)))
        if vlen(p) < 1e-3:
            p = vsub((0.0, -1.0, 0.0), vscale(wn, wn[1] * -1.0))
            if vlen(p) < 1e-3:
                p = (1.0, 0.0, 0.0)
        p = _unit(p)
        u = _unit(vadd(vscale(wn, math.cos(alpha)), vscale(p, math.sin(alpha))))
        e = vadd(s, vscale(u, l1))
        end = vadd(s, vscale(wn, dist_c))
        f = _unit(vsub(end, e))
        n = vcross(u, f)
        n = _unit(n) if vlen(n) > 1e-6 else _unit(vcross(p, u))
        w1 = qmul(frame_quat(u, n), qconj(frame_quat(d1, hinge)))
        q1 = qnorm(qmul(qconj(parent_rot), w1))
        fl = rotate(qconj(w1), f)
        a = _unit(hinge)

        def plane(v: Vec) -> Vec:
            return vsub(v, vscale(a, vdot(v, a)))
        d2p, fp = plane(d2), plane(fl)
        theta = math.atan2(vdot(a, vcross(d2p, fp)), vdot(d2p, fp))
        q2 = qnorm(qmul(axis_angle_vec(a, theta if rest2 != IDENTITY else max(0.0, theta)), rest2))
        return q1, q2, reached, end

    # ---- arms --------------------------------------------------------------------------------------------------------
    def _place(self, fr: move_body.Frames, side: str, spec: dict) -> tuple[Vec, str]:
        """(hand-centre target, default palm word) of a place spec; offsets in arm lengths [right, up, forward]."""
        bd = self.bd
        arm = bd.arm_len(side)
        s = fr.pos(f"{side}UpperArm")
        out = -1.0 if side == "right" else 1.0
        lm = fr.landmark
        if "point" in spec:
            org = {"chest": lm("chest"), "head": lm("head_center"), "hips": fr.pos("hips"), "shoulder": s,
                   "world": (0.0, 0.0, 0.0)}[spec["frame"]]
            r, u, f = spec["point"]
            p = vadd(org, (-r * arm, u * arm, f * arm))
            palm = "back"
        else:
            name = spec["at"]
            sh = {"r": "right", "l": "left"}
            reach = 0.92 * arm
            # V2: the places named "arm out" (side / front / up) are the arm fully stretched in that direction, palm centre
            # included; V1 stopped at 92 % of the arm length, which left the elbow bent by about 75 degrees
            ext = reach if self.version < 2 else self.reach * 0.998 * arm + bd.hands[side]["palm_centre"]
            table: dict[str, tuple[Vec, str]] = {
                "hip": (lm(f"hip_{side[0]}"), "in"),
                "waist": (lm("waist"), "back"), "belly": (lm("belly"), "back"),
                "chest": (lm("chest"), "back"), "heart": (lm("heart"), "back"), "throat": (lm("throat"), "back"),
                "chin": (lm("chin"), "back"), "mouth": (lm("mouth"), "back"), "nose": (lm("nose"), "back"),
                "cheek_r": (lm("cheek_r"), "in" if side == "right" else "back"),
                "cheek_l": (lm("cheek_l"), "in" if side == "left" else "back"),
                "eye_r": (lm("eye_r"), "back"), "eye_l": (lm("eye_l"), "back"),
                "ear_r": (lm("ear_r"), "in" if side == "right" else "back"),
                "ear_l": (lm("ear_l"), "in" if side == "left" else "back"),
                "forehead": (lm("forehead"), "back"), "top_of_head": (lm("top_of_head"), "down"),
                "above_head": (vadd(s, (out * 0.22 * reach, 0.98 * reach, 0.0)), "forward"),
                "front": (vadd(s, (0.0, 0.0, ext)), "down"),
                "side": (vadd(s, (out * ext, 0.0, 0.0)), "down"),
                "up": (vadd(s, (0.0, ext, 0.0)), "forward"),
                "behind_head": (vadd(lm("head_center"), (out * 0.02, 0.01, -(bd.seg["head_radius"] + 0.02))), "forward"),
                "behind_back": (vadd(lm("back"), (out * 0.05, 0.0, 0.0)), "forward"),
            }
            for sd in sh.values():
                sp = fr.pos(f"{sd}UpperArm")
                o = -1.0 if sd == "right" else 1.0
                if sd == side:      # the own shoulder: the hand rests on its front, a hand-width forward (the arm cannot fold more)
                    front = (-o * 0.05, 0.02, 0.13)
                    if self.version >= 2 and spec.get("offset"):
                        front = (0.0, 0.02, 0.0)        # with an offset the offset is measured from the shoulder itself
                    table[f"shoulder_{sd[0]}"] = (vadd(sp, front), "down")
                else:
                    table[f"shoulder_{sd[0]}"] = (vadd(sp, (0.0, 0.045, 0.012)), "down")
            p, palm = table[name]
        off = spec.get("offset")
        if off:
            p = vadd(p, (-off[0] * arm, off[1] * arm, off[2] * arm))
        return p, palm

    def _dir(self, word: str, side: str, table: str) -> Vec:
        out = -1.0 if side == "right" else 1.0
        if table == "palm":
            d = {"forward": (0.0, 0.0, 1.0), "back": (0.0, 0.0, -1.0), "in": (-out, 0.0, 0.0), "out": (out, 0.0, 0.0),
                 "up": (0.0, 1.0, 0.0), "down": (0.0, -1.0, 0.0)}
        else:
            d = {"down": (0.0, -1.0, 0.0), "out": (out, 0.0, 0.0), "back": (0.0, 0.0, -1.0), "up": (0.0, 1.0, 0.0),
                 "in": (-out, 0.0, 0.0), "forward": (0.0, 0.0, 1.0)}
        return d[word]

    def arm(self, side: str, a: dict, torso_pose: dict[str, Quat], dy: float, label: str) -> dict[str, Quat]:
        """The three arm bones for the hand spec in `a` (IK), or the rest arm. Wrist and sweep extras applied."""
        bd = self.bd
        spec = a["hand"]
        pre = f"{'sağ' if side == 'right' else 'sol'} el"
        if spec is None or spec.get("rest"):
            rest_arm = {f"{side}UpperArm": self.rest[f"{side}UpperArm"], f"{side}LowerArm": self.rest[f"{side}LowerArm"],
                        f"{side}Hand": self.rest[f"{side}Hand"]}
            return self._extras(side, rest_arm, a, torso_pose, dy, None)
        fr = bd.frames(torso_pose, dy)
        target, palm_default = self._place(fr, side, spec)
        s = fr.pos(f"{side}UpperArm")
        l1, l2 = bd.seg[f"{side}_upper_arm"], bd.seg[f"{side}_forearm"]
        palm_word = spec.get("palm") or (a["fingers"] or {}).get("palm") or palm_default
        hc = bd.hands[side]["palm_centre"]
        hint = spec.get("elbow")
        name = spec.get("at", "nokta")
        # a target inside the head / torso is pushed out (the move came from a script: fix the target, not the pose)
        p0 = target
        target, vol = bd.push_out(target, fr)
        if vol is not None:
            self.note(f"{label}: {pre} \"{name}\" hedefi {VOL_TR[vol]} içindeydi, {_f(vlen(vsub(target, p0)) * 100)} cm dışarı itildi.")
        res: dict[str, Quat] = {}
        for attempt in range(4):
            res, reached, pull, q3_twist = self._solve_arm(side, fr, s, target, hint, palm_word, hc, l1, l2)
            if attempt == 0 and not reached and pull > 0.015:
                if self.version < 2:
                    self.note(f"{label}: {pre} \"{name}\" yerine ulaşamadı (kol {_f(pull * 100)} cm yetmedi); en uzak ulaşılabilir noktaya çekildi.")
                else:       # the IK clamps the target ALONG the shoulder-to-target ray (same direction, arm stretched)
                    got = bd.frames({**torso_pose, **res}, dy).hand_point(side)
                    self.note(f"{label}: {pre} \"{name}\" hedefi erişimin dışındaydı: aynı yönde, kol tam açık konuma çekildi "
                              f"(istenen {_f(vlen(vsub(target, s)) * 100, 0)} cm, olan {_f(vlen(vsub(got, s)) * 100, 0)} cm).")
            pose2 = dict(torso_pose)
            pose2.update(res)
            hits = bd.collisions(bd.frames(pose2, dy), (side,))
            if not hits:
                break
            if attempt == 3:
                h = hits[0]
                self.note(f"{label}: {pre} {VOL_TR[h['volume']]} içinden geçiyor ({h['point']}, {_f(h['depth'] * 100)} cm); "
                          "elin yerini ya da dirsek yönünü (elbow: out) değiştir.")
                break
            h = hits[0]
            target = vadd(target, vscale(h["normal"], h["depth"] + 0.012))
            target, _v = bd.push_out(target, fr)
            if hint is None:
                hint = "out"
        del q3_twist
        pose2 = dict(torso_pose)
        pose2.update(res)
        miss = vlen(vsub(p0, bd.frames(pose2, dy).hand_point(side)))
        if miss > 0.025 and attempt > 0:
            got = bd.frames(pose2, dy).hand_point(side)
            wd, gd = _unit(vsub(p0, s)), _unit(vsub(got, s))
            dev = math.degrees(math.acos(max(-1.0, min(1.0, vdot(wd, gd)))))
            self.note(f"{label}: {pre} \"{name}\" hedefinden {_f(miss * 100)} cm uzakta durdu (kol gövdeye/başa çarpmasın diye"
                      + (f"; yön {_f(dev, 0)}° saptı)." if self.version >= 2 and dev >= 5.0 else ")."))
        return self._extras(side, res, a, torso_pose, dy, (target, palm_word))

    def _solve_arm(self, side: str, fr: move_body.Frames, s: Vec, target: Vec, hint: str | None, palm_word: str, hc: float,
                   l1: float, l2: float, palm_vec: Vec | None = None) -> tuple[dict[str, Quat], bool, float, float]:
        bd = self.bd
        out = -1.0 if side == "right" else 1.0
        hand = f"{side}Hand"
        hinge = (0.0, 1.0, 0.0) if side == "right" else (0.0, -1.0, 0.0)
        f_loc, p_loc = tuple(bd.hands[side]["finger_axis"]), tuple(bd.hands[side]["palm_normal"])
        palm_dir = palm_vec if palm_vec is not None else self._dir(palm_word, side, "palm")
        parent_rot = fr.rot(f"{side}Shoulder")
        auto = (out * 0.5, -0.8, -0.2)
        poles = [self._dir(hint, side, "elbow")] if hint else [auto]
        if not hint:
            wn = _unit(vsub(target, s))
            poles = [_rot_about(wn, auto, math.radians(a)) for a in (0, 25, -25, 50, -50, 75, -75, 100, -100)]
        best: tuple[float, dict[str, Quat], bool, float, float] | None = None
        for pole in poles:
            f = _unit(vsub(target, s))
            q1 = q2 = IDENTITY
            reached, end = True, target
            for _ in range(3):
                wrist = vsub(target, vscale(f, hc))
                q1, q2, reached, end = self._two_bone(f"{side}UpperArm", f"{side}LowerArm", hand, parent_rot, s, wrist, pole, hinge,
                                                     reach=self.reach)
                w1 = qmul(parent_rot, q1)
                e = vadd(s, rotate(w1, vscale(_unit(bd.offset[f"{side}LowerArm"]), l1)))
                f = _unit(vsub(end, e))
            wh = qmul(frame_quat(f, palm_dir), qconj(frame_quat(f_loc, p_loc)))
            # the roll the palm needs is shared between the forearm (twist about its own axis, after the elbow hinge) and
            # the wrist; the share with the smallest wrist roll that keeps both inside their limits wins
            cand: tuple[float, Quat, Quat, float] | None = None
            for tau in FORE_TWIST_DEG:
                q2t = qnorm(qmul(q2, _ang("X", tau)))
                q3 = qnorm(qmul(qconj(qmul(w1, q2t)), wh))
                tw = abs(math.degrees(swing_twist_angle(q3, f_loc)))
                pen = (0.0 if mc.bone_in_limits(f"{side}LowerArm", q2t, 1.0) else 200.0) + \
                    (0.0 if mc.bone_in_limits(hand, q3, 1.0) else 200.0)
                c = tw + 0.3 * abs(tau) + pen
                if cand is None or c < cand[0]:
                    cand = (c, q2t, q3, tw)
            assert cand is not None
            pole_dev = math.degrees(math.acos(max(-1.0, min(1.0, vdot(_unit(pole), _unit(auto))))))
            cost = cand[0] + 0.15 * pole_dev + (30.0 if pole[1] > 0.5 else 0.0)
            pull = max(0.0, vlen(vsub(target, vadd(end, vscale(f, hc)))))
            res = {f"{side}UpperArm": q1, f"{side}LowerArm": cand[1], hand: cand[2]}
            if best is None or cost < best[0]:
                best = (cost, res, reached, pull, cand[3])
        assert best is not None
        return best[1], best[2], best[3], best[4]

    def via_arm(self, side: str, pose: dict[str, Quat]) -> dict[str, Quat] | None:
        """A waypoint for a moment where the arm cuts through the body on its way: the same hand, but the whole arm swivelled
        about the shoulder-to-wrist line (the elbow swings, the hand stays) by the smallest angle that clears the body.
        None when no swivel clears it."""
        bd = self.bd
        fr = bd.frames(pose, 0.0)
        up = f"{side}UpperArm"
        axis = _unit(vsub(fr.pos(f"{side}Hand"), fr.pos(up)))
        parent = fr.rot(f"{side}Shoulder")
        w1 = fr.rot(up)
        for deg in (12, -12, 24, -24, 36, -36, 50, -50, 65, -65, 80, -80):
            q1 = qnorm(qmul(qconj(parent), qmul(axis_angle_vec(axis, math.radians(deg)), w1)))
            test = dict(pose)
            test[up] = q1
            if not bd.collisions(bd.frames(test, 0.0), (side,), VIA_TOL) and mc.bone_in_limits(up, q1, 0.5):
                return {up: q1}
        return None

    def _extras(self, side: str, res: dict[str, Quat], a: dict, torso_pose: dict[str, Quat], dy: float, hand_info) -> dict[str, Quat]:
        """Wrist flex / side / twist and the forearm sweep, added on top of the solved (or rest) arm."""
        out = dict(res)
        flex, sd, tw = a["wrist"]
        if abs(flex) + abs(sd) + abs(tw) > 1e-9:
            mir = 1.0 if side == "right" else -1.0
            w = self.amt["wrist"]
            d = qmul(qmul(_ang("Z", mir * flex * w[0]), _ang("Y", mir * sd * w[1])), _ang("X", tw * w[2]))
            out[f"{side}Hand"] = qnorm(qmul(out[f"{side}Hand"], d))
        if abs(a["sweep"]) > 1e-9:
            bd = self.bd
            up = f"{side}UpperArm"

            def hand_x(phi: float) -> float:
                q = dict(torso_pose)
                q.update(out)
                q[up] = qmul(out[up], _ang("X", phi))
                return bd.frames(q, dy).hand_point(side)[0]
            sgn = 1.0 if hand_x(5.0) < hand_x(-5.0) else -1.0        # + = towards her right (-x), whichever local sign does that
            out[up] = qnorm(qmul(out[up], _ang("X", sgn * a["sweep"] * self.amt["sweep"])))
        return out

    # ---- fingers --------------------------------------------------------------------------------------------------------
    def fingers(self, side: str, f: dict | None) -> dict[str, Quat]:
        bd = self.bd
        res: dict[str, Quat] = {}
        for finger in ("Thumb", "Index", "Middle", "Ring", "Little"):
            joints = ("Metacarpal", "Proximal", "Distal") if finger == "Thumb" else ("Proximal", "Intermediate", "Distal")
            for j in joints:
                bone = f"{side}{finger}{j}"
                if bone not in bd.rest:
                    continue
                info = bd.fingers.get(bone)
                if f is None or f.get("relaxed") or info is None:
                    res[bone] = self.rest[bone]
                    continue
                curl = f["curl"].get(finger.lower(), 0.0)
                q = _ang(info["axis"].upper(), info["sign"] * info["deg"] * curl)
                if j == "Proximal" and finger != "Thumb" and f.get("spread") and "spread_axis" in info:
                    q = qmul(_ang(info["spread_axis"].upper(), info["spread_sign"] * SPREAD_DEG * f["spread"]), q)
                res[bone] = qnorm(q)
        return res

    # ---- the whole pose --------------------------------------------------------------------------------------------------
    def solve(self, st: dict, touched: set[str], label: str) -> tuple[dict[str, Quat], float]:
        if self.hinge and "torso" in touched and (st["fwd"] or st["side"]):
            touched.add("legs")                 # the hips bend with the lean: the leg IK keeps the feet where they stand
        self._touched = touched
        pose = self.torso(st, touched)
        dy = 0.0
        if "legs" in touched and self.layer == "full":
            dy = self.legs(st, pose)
        arms: dict[str, Quat] = {}
        for side in ("right", "left"):
            if f"arm_{side}" in touched:
                arms.update(self.arm(side, st["arm"][side], pose, dy, label))
            if f"fingers_{side}" in touched:
                arms.update(self.fingers(side, st["arm"][side]["fingers"]))
        pose.update(arms)
        for b, q in st["raw"].items():
            pose[b] = qnorm(qmul(self.rest[b], q))
        return pose, dy


VOL_TR = {"head": "başın", "torso": "gövdenin"}


# ============================================================================= timeline / keys

def _is_finger(bone: str) -> bool:
    return any(f in bone for f in ("Thumb", "Index", "Middle", "Ring", "Little"))


def _angle_deg(a: Quat, b: Quat) -> float:
    return math.degrees(qangle(a, b))


def _stroke_time(bone: str, ang_rad: float, ease: str, lim: dict) -> float:
    e = lim["bones"][bone]
    key = KEY_EASE[ease]
    cap = min(e["speed_rad_s"], lim["global"]["max_speed_rad_s"]) * SPEED_USE
    t = PEAK_FACTOR[key] * ang_rad / cap
    a = ACCEL_FACTOR[key]
    if a > 0:
        t = max(t, math.sqrt(a * ang_rad / (e.get("accel_rad_s2", 60.0) * ACCEL_USE)))
    return t


class _Plan:
    """Everything between the parsed steps and the lucyclip: poses per step, durations, keys."""

    def __init__(self, ps: _Parse, solver: _Solver):
        self.ps = ps
        self.sv = solver
        self.lim = mc.limits()
        self.notes: list[str] = []
        self.why: dict[int, str] = {}
        self.late_notes: list[str] = []
        self.via: list[tuple[int, float, dict[str, Quat]]] = []   # (step index | len(steps) = the return, fraction, arm pose)
        self.poses: list[dict[str, Quat]] = []
        self.dys: list[float] = []
        self.exprs: list[dict[str, float]] = []
        self.legs_params: list[tuple[float, float, float, float]] = []      # (bend, weight, lean fwd, lean side) per step
        self.touched: set[str] = set()
        self.leg_bones: set[str] = set()
        spb = 60.0 / ps.tempo
        self.tail = CALM_TAIL_S if ps.loop == "once" else 0.0       # a loop closes on itself: no quiet end between two cycles
        self.dur: list[float] = [st["beats"] * spb for st in ps.steps]
        self.hold: list[float] = [st["hold"] * spb for st in ps.steps]
        self.extra: list[float] = [0.0] * len(ps.steps)     # seconds added by the repair stack
        self.return_s = RETURN_MIN_S
        self._solve_all()

    def _solve_all(self) -> None:
        state = _new_state()
        base_pose: dict[str, Quat] = {}
        prev: dict[str, Quat] = {}
        for st in self.ps.steps:
            _apply(state, st["fields"], self.touched)
            pose, dy = self.sv.solve(state, self.touched, st["label"])
            # a bone that was moved earlier but is not part of this step's pose keeps its value
            merged = dict(prev)
            merged.update(pose)
            self.poses.append(merged)
            self.dys.append(dy)
            self.exprs.append(dict(state["expr"]))
            self.legs_params.append((state["bend"], state["weight"], state["fwd"], state["side"]))
            prev = merged
            base_pose.update(pose)
        self.sv.notes = list(dict.fromkeys(self.sv.notes))

    # ---- timing -------------------------------------------------------------------------------------------------------
    def starts(self) -> list[tuple[float, float, float]]:
        """(start, arrive, end) seconds per step."""
        t = 0.0
        res = []
        for i in range(len(self.ps.steps)):
            d = max(MIN_STEP_S, self.dur[i] + self.extra[i])
            res.append((t, t + d, t + d + self.hold[i]))
            t += d + self.hold[i]
        return res

    def stretch_for_speed(self) -> None:
        """Lengthen each step until the planned peak speed / acceleration of every bone it moves fits its limit."""
        prev: dict[str, Quat] = {}
        for i, st in enumerate(self.ps.steps):
            need, who = 0.0, ""
            for b, q in self.poses[i].items():
                if b in self.leg_bones:
                    continue
                ang = qangle(prev.get(b, self.sv.rest[b]), q)
                if ang < math.radians(KEY_EPS_DEG):
                    continue
                t = _stroke_time(b, ang, st["ease"], self.lim)
                if t > need:
                    need, who = t, b
            if need > self.dur[i] + self.extra[i]:
                self.extra[i] = need - self.dur[i]
                self.why[i] = who
            prev = {**prev, **self.poses[i]}
        if self.ps.end == "rest":
            for b, q in prev.items():
                if b not in self.leg_bones:
                    self.return_s = max(self.return_s, _stroke_time(b, qangle(q, self.sv.rest[b]), "soft", self.lim))

    def stretch_notes(self) -> list[str]:
        out = []
        for i, who in sorted(self.why.items()):
            st = self.ps.steps[i]
            out.append(f"{st['label']}: {_f(self.dur[i], 2)} sn yetmiyordu ({bone_tr(who)} sınırdan hızlı dönecekti); "
                       f"{_f(self.dur[i] + self.extra[i], 2)} sn'ye uzatıldı (açı kırpılmadı).")
        return out

    # ---- keys ---------------------------------------------------------------------------------------------------------
    def tracks(self) -> tuple[dict[str, list[list]], float, dict[str, list[list]]]:
        """-> (bone keys [t, q abs, ease of the stroke starting here], total duration, expression keys [t, w, ease])."""
        rest = self.sv.rest
        times = self.starts()
        keys: dict[str, list[list]] = {}
        expr: dict[str, list[list]] = {}
        for i, st in enumerate(self.ps.steps):
            t0, t1, t2 = times[i]
            ek = KEY_EASE[st["ease"]]
            for b, q in self.poses[i].items():
                if b in self.leg_bones:
                    continue
                q0 = keys[b][-1][1] if b in keys else rest[b]
                if qangle(q0, q) < math.radians(KEY_EPS_DEG):
                    continue
                lst = keys.setdefault(b, [])
                if not lst:
                    lst.append([0.0, q0, ek if t0 < 1e-9 else "linear"])
                    if t0 > 1e-9:
                        lst.append([t0, q0, ek])
                elif lst[-1][0] < t0 - 1e-6:
                    lst.append([t0, q0, ek])
                else:
                    lst[-1][2] = ek
                lst.append([t1, q, "linear"])
                if t2 > t1 + 1e-6:
                    lst.append([t2, q, "linear"])
            for name, w in self.exprs[i].items():
                lst = expr.setdefault(name, [[0.0, 0.0, "smooth"]])
                if abs(lst[-1][1] - w) < 1e-6:
                    continue
                if lst[-1][0] < t0 - 1e-6:
                    lst.append([t0, lst[-1][1], "smooth"])
                lst.append([t1, w, "smooth"])
                if t2 > t1 + 1e-6:
                    lst.append([t2, w, "smooth"])
        end_t = times[-1][2]
        total = end_t
        if self.ps.end == "rest":
            ret = self.return_s
            for b, lst in keys.items():
                if qangle(lst[-1][1], rest[b]) <= math.radians(KEY_EPS_DEG):
                    continue
                if lst[-1][0] < end_t - 1e-6:
                    lst.append([end_t, lst[-1][1], "smooth"])
                else:
                    lst[-1][2] = "smooth"
                lst.append([end_t + ret, rest[b], "linear"])
            for lst in expr.values():
                if lst[-1][1] < 1e-6:
                    continue
                if lst[-1][0] < end_t - 1e-6:
                    lst.append([end_t, lst[-1][1], "smooth"])
                lst.append([end_t + ret, 0.0, "smooth"])
            total = end_t + ret
        return keys, total + self.tail, expr

    def apply_via(self, keys: dict[str, list[list]], total: float) -> None:
        """Puts the waypoints (arm swivelled clear of the body) into the finished key lists."""
        times = self.starts()
        end_t = times[-1][2]
        for i, u, vp in self.via:
            if i < len(times):
                t = times[i][0] + u * (times[i][1] - times[i][0])
            else:
                t = end_t + u * self.return_s
            for b, q in vp.items():
                if b in keys and 0.05 < t < total - self.tail - 0.05:
                    lst = keys[b]
                    if not any(abs(k[0] - t) < 0.04 for k in lst):
                        lst.append([t, q, "smooth"])
                        lst.sort(key=lambda k: k[0])

    # ---- anticipation / overshoot -----------------------------------------------------------------------------------
    def shape(self, keys: dict[str, list[list]]) -> None:
        """Adds a small counter-motion before and an overshoot-and-settle after fast strokes (not for ease linear)."""
        times = self.starts()
        for i, st in enumerate(self.ps.steps):
            if st["ease"] == "linear":
                continue
            t0, t1, _t2 = times[i]
            dur = t1 - t0
            for b, lst in keys.items():
                if _is_finger(b):
                    continue
                idx = next((k for k in range(1, len(lst)) if abs(lst[k][0] - t1) < 1e-6 and abs(lst[k - 1][0] - t0) < 1e-6), None)
                if idx is None:
                    continue
                qa, qb = lst[idx - 1][1], lst[idx][1]
                ang = _angle_deg(qa, qb)
                if ang < ANTICIPATE_MIN_DEG:
                    continue
                fast = math.radians(ang) / max(dur, 1e-6) >= FAST_STROKE_RAD_S
                if st["ease"] not in ("snap", "bounce") and not fast:
                    continue
                os_share, os_cap, os_t = BOUNCE_OVERSHOOT if st["ease"] == "bounce" else OVERSHOOT
                add: list[list] = []
                ek = lst[idx - 1][2]
                if dur >= 0.25:
                    a_share, a_cap, a_t = ANTICIPATE
                    u = -min(a_share, a_cap / ang)
                    qant = slerp(qa, qb, u)
                    ta = t0 + min(a_t, 0.18 * dur)
                    if mc.bone_in_limits(b, qant, 0.5):
                        lst[idx - 1][2] = "smooth"
                        add.append([ta, qant, ek])
                if dur >= 0.3:
                    u = 1.0 + min(os_share, os_cap / ang)
                    qos = slerp(qa, qb, u)
                    to = t1 - min(os_t, 0.25 * dur)
                    if mc.bone_in_limits(b, qos, 0.5):
                        add.append([to, qos, "smooth"])
                if add:
                    lst[idx:idx] = add
                    lst.sort(key=lambda k: k[0])

    # ---- smoothing ------------------------------------------------------------------------------------------------------
    def smooth(self, keys: dict[str, list[list]]) -> None:
        """A key where two smooth strokes continue the same way is not a stop: ease out / in / linear around it."""
        for _b, lst in keys.items():
            n = len(lst)
            if n < 3:
                continue
            pas = [False] * n
            for k in range(1, n - 1):
                (ta, qa, ea), (tb, qb, eb), (tc, qc, _ec) = lst[k - 1], lst[k], lst[k + 1]
                if ea != "smooth" or eb != "smooth" or tb - ta < 1e-6 or tc - tb < 1e-6:
                    continue
                if qangle(qa, qb) < math.radians(3) or qangle(qb, qc) < math.radians(3):
                    continue
                v1 = _log(qmul(qb, qconj(qa)))
                v2 = _log(qmul(qc, qconj(qb)))
                n1, n2 = vlen(v1), vlen(v2)
                if n1 > 1e-6 and n2 > 1e-6 and vdot(v1, v2) / (n1 * n2) > PASS_COS:
                    pas[k] = True
            for k in range(n - 1):
                if lst[k][2] != "smooth":
                    continue
                s_pass, e_pass = pas[k], pas[k + 1]
                lst[k][2] = "linear" if s_pass and e_pass else ("out" if s_pass else ("in" if e_pass else "smooth"))


def _log(q: Quat) -> Vec:
    q = qnorm(q)
    if q[3] < 0:
        q = (-q[0], -q[1], -q[2], -q[3])
    s = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2)
    if s < 1e-9:
        return (0.0, 0.0, 0.0)
    ang = 2.0 * math.atan2(s, q[3])
    return (q[0] / s * ang, q[1] / s * ang, q[2] / s * ang)


# ============================================================================= legs (dense, reduced)

def _reduce(samples: list[tuple[float, Any]], err, tol: float) -> list[tuple[float, Any]]:
    """Ramer-Douglas-Peucker over (t, value): keep samples whose error against the line between kept ones exceeds `tol`."""
    keep = [0, len(samples) - 1]

    def rec(a: int, b: int) -> None:
        worst, wi = 0.0, -1
        for k in range(a + 1, b):
            e = err(samples[a], samples[b], samples[k])
            if e > worst:
                worst, wi = e, k
        if wi >= 0 and worst > tol:
            keep.append(wi)
            rec(a, wi)
            rec(wi, b)
    if len(samples) > 2:
        rec(0, len(samples) - 1)
    return [samples[k] for k in sorted(set(keep))]


def _ease_val(u: float, kind: str) -> float:
    if kind == "linear":
        return u
    if kind == "in":
        return u * u
    if kind == "out":
        return 1.0 - (1.0 - u) * (1.0 - u)
    return u * u * (3.0 - 2.0 * u)


def _leg_tracks(plan: _Plan, total_end: float) -> tuple[dict[str, list[list]], list[list]]:
    """Dense leg / hips solve over the timeline (params eased like the steps), reduced to few keys. -> (bone keys, hips keys)."""
    sv = plan.sv
    times = plan.starts()
    steps = plan.ps.steps
    # (t, (bend, weight, lean fwd, lean side), ease of the stroke ending here); the lean is here for its hips share (V2)
    pts: list[tuple[float, tuple, str]] = [(0.0, (0.0, 0.0, 0.0, 0.0), "linear")]
    for i, st in enumerate(steps):
        t0, t1, t2 = times[i]
        pv = plan.legs_params[i]
        pts.append((t1, pv, KEY_EASE[st["ease"]]))
        if t2 > t1 + 1e-6:
            pts.append((t2, pv, "linear"))
    if plan.ps.end == "rest":
        pts.append((total_end, (0.0, 0.0, 0.0, 0.0), "smooth"))
    else:
        pts.append((total_end, pts[-1][1], "linear"))
    grid: list[float] = []
    t = 0.0
    while t < total_end - 1e-9:
        grid.append(t)
        t += LEG_SAMPLE_S
    grid.append(total_end)

    def params(tt: float) -> tuple[float, ...]:
        for k in range(1, len(pts)):
            if tt <= pts[k][0] + 1e-9:
                ta, va, _e = pts[k - 1]
                tb, vb, ek = pts[k]
                u = 0.0 if tb - ta < 1e-9 else (tt - ta) / (tb - ta)
                e = _ease_val(min(max(u, 0.0), 1.0), ek)
                return tuple(a + (b - a) * e for a, b in zip(va, vb))
        return pts[-1][1]
    base = _new_state()
    bone_samples: dict[str, list[tuple[float, Quat]]] = {}
    hips_samples: list[tuple[float, float]] = []
    for tt in grid:
        base["bend"], base["weight"], base["fwd"], base["side"] = params(tt)
        pose: dict[str, Quat] = {}
        dy = sv.legs(base, pose)
        for lb in LEG_BONES:
            bone_samples.setdefault(lb, []).append((tt, pose[lb]))
        hips_samples.append((tt, dy))
    out: dict[str, list[list]] = {}

    def qerr(a, b, k) -> float:
        u = (k[0] - a[0]) / max(b[0] - a[0], 1e-9)
        return _angle_deg(slerp(a[1], b[1], u), k[1])
    for lb, smp in bone_samples.items():
        red = _reduce(smp, qerr, LEG_TOL_DEG)
        if all(qangle(q, sv.rest[lb]) < math.radians(0.2) for _t, q in red):
            continue
        out[lb] = [[t, q, "linear"] for t, q in red]

    def herr(a, b, k) -> float:
        u = (k[0] - a[0]) / max(b[0] - a[0], 1e-9)
        return abs(a[1] + (b[1] - a[1]) * u - k[1])
    hred = _reduce(hips_samples, herr, HIPS_TOL_M / sv.bd.pack_scale)
    return out, [[t, d] for t, d in hred]


# ============================================================================= assembly

def _tidy(lst: list[list]) -> list[list]:
    """Strictly increasing key times (ms precision), drop exact duplicates."""
    out: list[list] = []
    for t, q, e in sorted(lst, key=lambda k: k[0]):
        t = round(t, 3)
        if out and t <= out[-1][0] + 0.0005:
            out[-1] = [out[-1][0], q, e]
            continue
        out.append([t, q, e])
    return out


def _clip_dict(plan: _Plan, header: dict, keys: dict[str, list[list]], total: float, expr: dict[str, list[list]],
               hips: list[list]) -> dict:
    rest = plan.sv.rest
    bones: dict[str, list[dict]] = {}
    for b, lst in sorted(keys.items()):
        lst = _tidy(lst)
        out = []
        for t, q, e in lst:
            d = qnorm(qmul(qconj(rest[b]), q))
            if d[3] < 0:
                d = (-d[0], -d[1], -d[2], -d[3])
            out.append({"t": t, "quat": [round(v, 5) for v in d], "ease": e})
        bones[b] = out
    tracks: dict[str, Any] = {"bones": bones}
    if hips:
        hk = []
        for t, dy in hips:
            hk.append({"t": round(t, 3), "m": round(dy * plan.sv.bd.pack_scale, 5), "ease": "linear"})
        tracks["hips_y"] = hk
    if expr:
        tracks["expr"] = {n: [{"t": round(t, 3), "w": round(w, 4), "ease": e} for t, w, e in _tidy_scalar(lst)]
                          for n, lst in expr.items()}
    meaning = copy.deepcopy(header.get("meaning"))
    clip = {"schema": mc.SCHEMA, "id": header.get("id"), "rev": 1, "author": "lucy", "title": header.get("title"),
            "meaning": meaning, "duration_s": round(max(total, 0.3), 3), "loop": plan.ps.loop, "layer": plan.ps.layer,
            "blend": plan.ps.blend, "base": plan.ps.base, "tracks": tracks}
    if "created" in header:
        clip["created"] = header["created"]
    return clip


def _tidy_scalar(lst: list[list]) -> list[list]:
    out: list[list] = []
    for t, w, e in sorted(lst, key=lambda k: k[0]):
        t = round(t, 3)
        if out and t <= out[-1][0] + 0.0005:
            out[-1] = [out[-1][0], w, e]
            continue
        out.append([t, w, e])
    return out


def _step_at(plan: _Plan, t: float) -> int:
    times = plan.starts()
    for i, (a, b, c) in enumerate(times):
        if t <= c + 1e-6:
            return i
    return len(times) - 1


def _sample(lst: list[list], t: float) -> Quat:
    if t <= lst[0][0]:
        return lst[0][1]
    for k in range(len(lst) - 1):
        ta, qa, ea = lst[k]
        tb, qb, _e = lst[k + 1]
        if t <= tb:
            u = 0.0 if tb - ta < 1e-9 else (t - ta) / (tb - ta)
            return slerp(qa, qb, _ease_val(u, ea))
    return lst[-1][1]


def _add_waypoints(plan: _Plan, keys: dict[str, list[list]], total: float) -> bool:
    """Looks for moments BETWEEN keys where an arm cuts through the torso / head (the straight way from one pose to the next
    often does) and adds a waypoint with the elbow swung out. -> True when something was added (rebuild the keys)."""
    bd = plan.sv.bd
    worst: dict[str, tuple[float, float]] = {}
    t = 0.0
    while t < total - plan.tail:
        pose = {b: _sample(lst, t) for b, lst in keys.items() if b not in plan.leg_bones}
        for h in bd.collisions(bd.frames(pose, 0.0), ("right", "left"), VIA_TOL):
            if h["depth"] > worst.get(h["side"], (0.0, 0.0))[0]:
                worst[h["side"]] = (h["depth"], t)
        t += 1.0 / 15.0
    added = False
    times = plan.starts()
    for side, (_d, tw) in worst.items():
        pose = {b: _sample(lst, tw) for b, lst in keys.items() if b not in plan.leg_bones}
        vp = plan.sv.via_arm(side, pose)
        if vp is None:
            continue
        end_t = times[-1][2]
        if tw > end_t:
            i, u = len(times), min(0.9, max(0.1, (tw - end_t) / max(plan.return_s, 1e-6)))
        else:
            i = _step_at(plan, tw)
            u = min(0.9, max(0.1, (tw - times[i][0]) / max(times[i][1] - times[i][0], 1e-6)))
        if any(v[0] == i and abs(v[1] - u) < 0.04 and set(v[2]) == set(vp) for v in plan.via):
            continue
        plan.via.append((i, u, vp))
        added = True
    return added


def compile_script(script: dict) -> dict:
    """Compile a `lucymove/1` script. -> {"ok": bool, "clip": lucyclip dict | None, "notes": [Turkish], "errors": [Turkish],
    "metrics": {...}}. The clip has passed `move_clip.validate` (limits clamped with a note, no self-collision, no speed
    violation); `compile` of it works."""
    ps = _Parse(script)
    res: dict[str, Any] = {"ok": False, "clip": None, "notes": list(ps.notes), "errors": list(ps.errors), "metrics": {}}
    if ps.errors:
        return res
    sv = _Solver(ps.layer, ps.version, ps.base)
    plan = _Plan(ps, sv)
    if not any(plan.poses):
        res["errors"].append("Yalnız yüz ifadesi olan bir hareket oynatılamaz (beden izi gerekir): bir baş eğimi, omuz ya da el "
                             "hareketi de ekle." if any(plan.exprs) else "Hiçbir kemik hareket etmiyor: adımlarda beden parçası ver.")
        return res
    if ps.layer == "full" and "legs" in plan.touched:
        plan.leg_bones = set(LEG_BONES)
    if ps.duration_s is not None:
        _fit_duration(plan, ps.duration_s)
    plan.stretch_for_speed()
    clip: dict = {}
    late: list[str] = []
    for _rnd in range(STRETCH_ROUNDS):
        keys, total, expr = plan.tracks()
        hk: list[list] = []
        if plan.leg_bones:
            lk, hk = _leg_tracks(plan, total - plan.tail)
            keys.update(lk)
        plan.shape(keys)
        plan.smooth(keys)
        plan.apply_via(keys, total)
        if _rnd < VIA_ROUNDS and _add_waypoints(plan, keys, total):
            continue
        if not any(len(v) > 1 for v in keys.values()):
            res["errors"].append("Hiçbir kemik gerçekten hareket etmiyor (tüm adımlar dinlenme duruşuyla aynı).")
            return res
        if total > MAX_TOTAL_S:
            res["errors"].append(f"Hareket {_f(total, 1)} sn sürüyor (dönüş ve son sessizlik dahil); en çok {MAX_TOTAL_S:g} sn "
                                 "olabilir: adımları kısalt ya da azalt.")
            return res
        clip = _clip_dict(plan, ps.header, keys, total, expr, hk)
        issues = mc.speed_issues(clip) if _shape_ok(clip) else None
        if not issues:
            break
        last_end = plan.starts()[-1][2]
        worst: dict[int, tuple[float, str]] = {}                # per step: biggest factor needed this round
        ret_k = 0.0
        for w in issues:
            k = max(1.08, min(1.6, w["v"] / w["cap"] * 1.05))
            if w["t"] > last_end - 1e-6:                         # inside the automatic return
                ret_k = max(ret_k, k)
            else:
                i = _step_at(plan, w["t"])
                if k > worst.get(i, (0.0, ""))[0]:
                    worst[i] = (k, w["bone"])
        if ret_k:
            plan.return_s *= ret_k
            late.append(f"Dinlenmeye dönüş {_f(plan.return_s, 2)} sn'ye uzatıldı (hız sınırı).")
        for i, (k, b) in worst.items():
            plan.extra[i] += (plan.dur[i] + plan.extra[i]) * (k - 1.0)
            plan.why.setdefault(i, b)
    vr = mc.validate(clip, "lucy")
    notes = list(ps.notes) + sv.notes + plan.stretch_notes() + plan.late_notes + _dedupe(late[-1:]) + list(vr["clipped"])
    res["notes"] = notes
    if not vr["ok"]:
        res["errors"] = list(vr["errors"])
        res["clip"] = vr["clip"]
        return res
    out_clip = vr["clip"]
    comp = mc.compile(out_clip)
    res.update({"ok": True, "clip": out_clip, "metrics": _metrics(plan, comp, vr, notes)})
    try:        # mechanical facts of the solved pose per beat (facts only; a failure here never loses the move)
        beats = [(arrive, st["label"]) for (_s0, arrive, _e), st in zip(plan.starts(), ps.steps)]
        res["facts"] = _frame_facts(ps, comp) + move_body.beat_facts(comp, beats) + _speed_facts(comp, plan.lim) + \
            ([] if notes else ["Düzeltme: istediğin değerlerin hiçbiri sınırlanmadı, çekilmedi, itilmedi ya da uzatılmadı."])
    except (KeyError, ValueError, IndexError, ZeroDivisionError, TypeError):
        res["facts"] = []
    return res


def _frame_facts(ps: _Parse, comp: dict) -> list[str]:
    """Which body the move was solved on, what a loop does and what a layer / blend does: facts she needs to place her words."""
    out: list[str] = []
    if ps.base != "rest":
        h = mc.bases()[ps.base]
        out.append(f"Taban: {mc.BASE_TR[ps.base]}. Hareket, bedenin bu duruşta tuttuğu pozdan ({h['pak'].rsplit('/', 1)[-1]}, {h['t']} sn) "
                   "çözüldü ve denetlendi; aşağıdaki el yerleri o duruşun gövde eksenine göre (yukarı = baş yönü, ön = göğsünün baktığı yön). "
                   "Bacaklar ve kalça tabanın kalır (klipte yok). Oynatma, beden şu an bu duruştaysa yapılır; değilse oynamaz ve nedeni söylenir.")
    lp = comp.get("loop")
    if lp:
        out.append(f"Döngü: bir tur {lp['cycle_s']:.2f} sn; klip {lp['cycles']} tur ({comp['duration_s']:.1f} sn) olarak saklanıyor"
                   + (f" (\"until_stopped\": en çok {lp['max_s']:g} sn'lik klibe sığdığı kadar tur)" if lp["until_stopped"] else "")
                   + f". Tur sonu = tur başı (kapanma doğrulandı). Klip en çok {lp['max_s']:g} sn sürer ve biter; ondan önce yeni bir [anim:], "
                   "yürüme ya da dur komutu keser" + ("; taban hareketinde duruş değişince de kesilir." if ps.base != "rest" else "."))
    if ps.blend == "additive":
        out.append("Blend additive: izler DELTA; o an ne yapıyorsan (otururken, ayakta, yürürken) onun ÜSTÜNE biner, taban duruşunu "
                   "ezmez. Sınırlar ayakta dinlenme duruşuna göre denetlendi; el yerleri aşağıda o duruşa göre.")
    return out


def _shape_ok(clip: dict) -> bool:
    return bool(clip.get("id")) and mc.ID_RE.match(str(clip["id"])) is not None and isinstance(clip.get("meaning"), dict) \
        and isinstance(clip.get("title"), str) and bool(clip["title"].strip())


def _dedupe(msgs: list[str]) -> list[str]:
    return list(dict.fromkeys(msgs))


def _fit_duration(plan: _Plan, target: float) -> None:
    """Scale the step timings so the whole move (return + calm tail included) takes about `target` seconds."""
    fixed = plan.tail + (plan.return_s if plan.ps.end == "rest" else 0.0)
    cur = sum(plan.dur) + sum(plan.hold)
    want = target - fixed
    if want < 0.3 or cur <= 0:
        plan.late_notes.append(f"duration_s {_f(target, 2)} sn çok kısa; süre vuruşlardan hesaplandı.")
        return
    k = want / cur
    plan.dur = [d * k for d in plan.dur]
    plan.hold = [h * k for h in plan.hold]


# ============================================================================= metrics

LEG_BONES = ("hips", "rightUpperLeg", "rightLowerLeg", "rightFoot", "leftUpperLeg", "leftLowerLeg", "leftFoot")
LIMBS = {"sağ kol": ("rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"),
         "sol kol": ("leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand"),
         "baş": ("neck", "head"), "gövde": ("spine", "chest", "upperChest", "hips"),
         "sağ bacak": ("rightUpperLeg", "rightLowerLeg", "rightFoot"), "sol bacak": ("leftUpperLeg", "leftLowerLeg", "leftFoot")}


def _speed_facts(comp: dict, lim: dict) -> list[str]:
    """Peak angular speed per limb of the finished clip: when, and how close to the bone's own speed cap (a snap)."""
    fps = comp["fps"]
    cap_all = lim["global"]["max_speed_rad_s"]
    rows: list[tuple[float, str, float, float]] = []             # (speed, limb, second, share of the cap)
    for limb, bones in LIMBS.items():
        best = (0.0, 0.0, 0.0)
        for b in bones:
            f = comp["bones"].get(b)
            if not f or b not in lim["bones"]:
                continue
            q = [(f[i], f[i + 1], f[i + 2], f[i + 3]) for i in range(0, len(f), 4)]
            cap = min(lim["bones"][b]["speed_rad_s"], cap_all)
            for k, (a, c) in enumerate(zip(q, q[1:])):
                v = qangle(a, c) * fps
                if v / cap > best[2] or (best[2] == 0.0 and v > best[0]):
                    best = (v, (k + 1) / fps, v / cap)
        if best[0] > 0.05:
            rows.append((best[0], limb, best[1], best[2]))
    rows.sort(reverse=True)
    if not rows:
        return []
    txt = "; ".join(f"{limb} {v:.1f} rad/sn ({t:.1f} sn'de, kendi hız sınırının %{round(sh * 100)}'i)" for v, limb, t, sh in rows[:3])
    snaps = [limb for _v, limb, _t, sh in rows if sh >= 0.85]
    return [f"Hız (en hızlı uzuvlar): {txt}." + (f" Sınıra dayanan ani hamle: {', '.join(snaps)}." if snaps else " Sınıra dayanan ani hamle yok.")]


def _metrics(plan: _Plan, comp: dict, vr: dict, notes: list[str]) -> dict:
    bd = plan.sv.bd
    fps = comp["fps"]
    n = int(round(comp["duration_s"] * fps)) + 1
    frames_q: dict[str, list[Quat]] = {b: [(f[i], f[i + 1], f[i + 2], f[i + 3]) for i in range(0, len(f), 4)]
                                       for b, f in comp["bones"].items()}
    if comp.get("blend") == "additive":      # deltas -> poses on the rest, for the hand paths below
        frames_q = {b: [qnorm(qmul(bd.rest[b], q)) for q in qs] for b, qs in frames_q.items()}
    speed: dict[str, float] = {}
    for limb, bones in LIMBS.items():
        peak = 0.0
        for b in bones:
            q = frames_q.get(b)
            if q:
                peak = max(peak, max((qangle(a, c) * fps for a, c in zip(q, q[1:])), default=0.0))
        if peak > 0:
            speed[limb] = round(peak, 2)
    hands: dict[str, dict] = {}
    for side, tr in (("right", "sağ el"), ("left", "sol el")):
        if not any(b.startswith(side) and "Arm" in b for b in frames_q):
            continue
        path, reach, prev = 0.0, 0.0, None
        arm = bd.arm_len(side)
        for k in range(n):
            pose = {b: q[k] for b, q in frames_q.items()}
            dy = 0.0
            if comp.get("hips_y"):
                dy = (comp["hips_y"][k] - bd.rest_hips_y) / bd.pack_scale
            fr = bd.frames(pose, dy)
            hp = fr.hand_point(side)
            if prev is not None:
                path += vlen(vsub(hp, prev))
            prev = hp
            reach = max(reach, vlen(vsub(hp, fr.pos(f"{side}UpperArm"))) / arm)
        hands[tr] = {"yol_m": round(path, 2), "yol_kol_boyu": round(path / arm, 2), "erisim_orani": round(reach, 2)}
    out = {"sure_s": comp["duration_s"], "adim_sayisi": len(plan.ps.steps), "en_hizli_rad_s": speed, "eller": hands,
           "kirpilan": [n for n in vr["clipped"]], "uzatilan": plan.stretch_notes(), "uyari_sayisi": len(notes),
           "kemik_izi_sayisi": len(comp["bones"])}
    if plan.ps.base != "rest":
        out["taban"] = plan.ps.base
    if comp.get("loop"):
        out["dongu"] = dict(comp["loop"])
    if comp.get("blend") == "additive":
        out["blend"] = "additive"
    return out


# ============================================================================= the guide she reads

SCRIPT_GUIDE = """Hareketi AÇIYLA değil, SÖZCÜKLERLE yaz (create_move 'script'). Kod açıları, hızı, sınırları ve gövdeden geçmeyi halleder; sen niyeti söyle.
Biçim: {"id":"own_x","title":"…","meaning":{"does","short","you_did","feelings":[…],"fit":{"happy":0.8},"kind":"jest"|"abartili"},"layer":"upper"|"full","base":"stand"|"sit"|"lie","loop":true|2..12,"blend":"override"|"additive","tempo":100,"end":"rest"|"hold","steps":[…]}
Süre VURUŞ cinsinden (tempo=dakikada vuruş, 100'de 1 vuruş 0.6 sn). Adım: {"beats":1,"hold":0.5,"ease":"soft", …beden parçaları…}. beats = o adımda varma süresi, hold = durma. Yazmadığın parça önceki durumunda KALIR; sonunda her şey dinlenmeye döner (end:"hold" hariç).
ease: soft (yumuşak, varsayılan) | snap (çabuk vur, otur; önce küçük geri çekiş, sonra hafif aşma) | heavy (ağır kalk, sert bit) | bounce (zıplar) | linear (düz, ekleme yok).
Parçalar (SAĞ/SOL = onun sağı/solu):
 hand_r / hand_l: "yer" ya da {"at":"yer","offset":[sağ,yukarı,ileri],"elbow":"down|out|back|up|in|forward","palm":"forward|back|in|out|up|down"}; offset kol boyu biriminde. {"point":[s,y,i],"frame":"chest|head|hips|shoulder|world"} serbest nokta. "rest" kolu indirir.
 Yerler: rest hip waist belly chest heart throat chin mouth nose cheek_r cheek_l eye_r eye_l ear_r ear_l forehead top_of_head above_head shoulder_r shoulder_l front(kol ileri) side(kol yana) up(kol yukarı: üçü de kolu TAM ve DÜZ açar) behind_head behind_back. shoulder_r/l: offset'siz omzun önünde durur, offset'le omuz eklemi başlangıçtır (yana açık el: shoulder_r + [0.5,0.4,0]). Hedef erişim dışındaysa AYNI YÖNDE, kol tam açık konuma çekilir; gövdeye/başa girerse dışarı itilir; notlarda yazar.
 fingers_r / fingers_l: relaxed open spread fist point peace thumbs_up ya da {"index":0..1,"middle":…,"thumb":…,"spread":0..1} (0 düz, 1 kıvrık).
 wrist_r/l {"flex","side","twist"} -1..1 (bilek) · sweep_r/l -1..1 (üst kolun kendi ekseninde dönüşü: önkol öne-arkaya savrulur).
 Eli bir yere koyduktan sonra sonraki adımda yalnız {"offset":[…]} / elbow / palm yazarsan yer aynı kalır, o değişir (el sallamak: offset'i sağa sola oynat).
 head: {"nod":-1..1 (+öne),"turn":-1..1 (+sağa),"tilt":-1..1 (+sağ omza)} ya da up down left right tilt_left tilt_right center.
 lean: -1..1 (+öne) ya da {"fwd","side"(+sağa)} · twist -1..1 (+sağa) · chest -1..1 ("open"/"closed") · shrug 0..1 (omuzlar) · expr {"happy|sad|angry|surprised|relaxed|blink":0..1} (ağız yok; tek başına yetmez, bir beden izi de gerekir).
 layer "full": bend_knees 0..1 · weight -1..1 (+sağ bacağa yüklen); ayaklar yerinde kalır, adım atılmaz.
 MİKTAR 1.0 = eklemin tam aralığı: lean ≈ 60° öne (reverans 0.6-0.8; full'da kalçadan bükülür, ayaklar yerinde), -1 ≈ 35° geri, side 30°; twist 60°; head nod 45° aşağı, -1 ≈ 60° yukarı, turn 80°, tilt 40° (up/down/left/right adları ≈ 55°/30°); chest 18°; shrug 28°; wrist flex 70° side 35° twist 55°; sweep 60°; bend_knees 18 cm çömelme; weight 8°.
 base "stand" (varsayılan) | "sit" | "lie": hareketi OTURURKEN / YATARKEN yazarsın; el, baş, gövde bedenin o duruşta tuttuğu ÖLÇÜLMÜŞ pozdan çözülür ve denetlenir (yerler gövde eksenine göre, yatarken yukarı = baş yönü). Bacak / kalça tabanın kalır: layer "upper", bend_knees / weight yok. Beden o duruşta değilse hareket OYNAMAZ, nedeni olgu olarak söylenir. Ayakta yazılmış üst beden hareketi her duruşta oynar ama kolu / gövdeyi ayakta poza çeker.
 loop true ("until_stopped") | 2..12: betik TEK TUR'dur, başa döner (end "rest"); kapanmayan kanal ve sapması söylenir. Klip EN ÇOK 12 sn sürer ve biter (tur ≤ 6 sn); yeni [anim:], yürüme, dur ya da (sit/lie hareketinde) duruş değişimi erken keser.
 blend "additive" (yalnız layer "upper", ayakta yazılmış): izler o an ne yapıyorsan ÜSTÜNE biner (otururken, yürürken); baş sallama, omuz silkme gibi eklentiler, tabanı ezmez. "override" (varsayılan) kemiği kendi değerine çeker.
 bones: {"rightHand":{"euler_deg":[x,y,z]}} ham delta (son çare; kemik adları kılavuzda).
 {"repeat":3,"decay":0.8,"steps":[…]} grubu n kez tekrarlar, her turda hareket decay kadar küçülür.
Örnek 1 (düşünme): {"id":"own_dusun","title":"Düşünür","layer":"upper","steps":[{"beats":1.2,"hand_r":{"at":"chin","elbow":"down"},"head":{"tilt":0.4,"nod":0.15}},{"beats":2,"hold":1,"head":"up"}]}
Örnek 2 (selam): {"id":"own_selam","title":"El sallar","steps":[{"beats":1,"hand_r":{"at":"above_head","offset":[0.1,-0.1,0.1],"elbow":"out","palm":"forward"},"fingers_r":"open","expr":{"happy":0.7}},{"repeat":3,"decay":0.85,"steps":[{"beats":0.5,"hand_r":{"offset":[0.35,-0.1,0.1]}},{"beats":0.5,"hand_r":{"offset":[-0.1,-0.1,0.1]}}]}]}
Örnek 3 (sevinç): {"id":"own_sevinc","title":"Sevinç","steps":[{"beats":0.8,"ease":"snap","hand_r":"above_head","hand_l":"above_head","fingers_r":"fist","fingers_l":"fist","lean":-0.3,"head":"up"},{"hold":1,"beats":0.5,"lean":0.1}]}
Yanıt: ok, notes (kırpma/uzatma/itme/çekme: ne kadar olduğunu yazar), errors, metrics, ve her vuruş için ÖLÇÜLEN olgular (ellerin baş/omuza göre yeri, yüzü örtüp örtmediği, gövde eğimi, hız). Önce try_move ile dene, sonra gerekirse düzelt."""


__all__ = ["compile_script", "SCRIPT_GUIDE", "SCHEMA", "PLACE_NAMES"]
