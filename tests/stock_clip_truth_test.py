"""The stock clips against their names (ANIM-A1, 2026-12-12): does what an action id says match what its clip does?

Her pack clips came from outside (Mixamo, VRMA) and their file names were never a promise; the catalogue
(`config/gesture_catalog.json`) was written by looking at a sparse contact sheet, which aliases swings and quick turns
(`wave` was catalogued as "hand to the face and the chest": it is a real wave, 2-3 swings of 25 cm at head level; `lie_down`
as a "curled ball": a front-only view of a body lying on its back). This test pins what MEASUREMENT says, offline, on her
own model:

  static   every nameable id (the understanding's `BEDEN_EYLEMLERI`, the avatar's `ACTION_CLIPS`) resolves to a clip that is
           in the pack; the catalogue knows the mapping and has an honest verdict (`names`) for every id; entries fixed by
           hand carry the `hand_corrected` mark and say what they fixed;
  measured name-level expectations that can be defended from the numbers (a wave swings a hand at head level, a jump
           leaves the ground, a flip turns the torso over, a sit lowers the hips, a twirl turns 360 degrees, ...) and the
           KNOWN mismatches pinned as such (a `bow` is a floor-level prostration, a `celebrate` never lifts the hands above
           the head, a `cartwheel` is a ground-level twirl), each with the catalogue saying so.

The retarget is not the cause of any mismatch: the pack holds absolute rotations in normalized VRM space, the loader passes
them through (`packedClips.js`), and clips of both families reach high arm elevations (Mixamo flips 157-164 degrees, VRMA
cheers 135-166), so the numbers below are the clips' own content.

The measured part renders nothing (no picture): ONE headless browser samples the mapped clips on her model (software GL, own
port, a few seconds, no Lucy, no network). It is skipped with a note when Playwright or the model file is missing.

    python tests/stock_clip_truth_test.py"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_truth_test_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP)          # nothing here reads or writes the real data/

from core.mind import clip_facts as CF  # noqa: E402
from core.mind import gesture_catalog as GC  # noqa: E402
from core.understanding.schema import BEDEN_EYLEMLERI  # noqa: E402

FAILS: list[str] = []
SKIPS: list[str] = []
NOT_A_CLIP = {"sit_on_window"}        # a Python-shell action (walk to a window edge and sit); the pose machine plays `sit`
IDLE = "animations/vrma_gen/mixamo/Idle.vrma"
ARM_REF = ("animations/vrma/kiss_kit.vrma", "animations/vrma_gen/mixamo/Front Flip.vrma")   # a VRMA and a Mixamo clip that raise arms


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else str(detail)[:300]}".rstrip())
    if not cond:
        FAILS.append(name)


def catalogue() -> dict:
    return json.loads((ROOT / "config" / "gesture_catalog.json").read_text(encoding="utf-8"))


def test_static() -> None:
    fm = GC.frontend_map()
    cat = catalogue()
    pack = GC.pack_clip_hashes()
    check("the avatar maps its action ids to clips", len(fm) >= 25, len(fm))
    nameable = [a for a in BEDEN_EYLEMLERI if a not in NOT_A_CLIP]
    check("every body action the understanding can name has a clip", all(a in fm for a in nameable), [a for a in nameable if a not in fm])
    check("the only nameable id without a clip is the shell's sit_on_window", set(BEDEN_EYLEMLERI) - set(fm) == NOT_A_CLIP, set(BEDEN_EYLEMLERI) - set(fm))
    check("every mapped id resolves to a clip that exists in the pack", all(k in pack for k in fm.values()), [a for a, k in fm.items() if k not in pack])
    check("the catalogue was made for this very mapping", cat.get("actions") == dict(sorted(fm.items())), "catalogue and avatar.js disagree")
    check("every described clip's hash is the pack's hash (no stale entry)", all(pack.get(k) == e.get("hash") for k, e in cat["clips"].items()),
          [k for k, e in cat["clips"].items() if pack.get(k) != e.get("hash")])
    names_ok = all(a in ((cat["clips"].get(k) or {}).get("names") or {}) for a, k in fm.items())
    check("the catalogue has a verdict (`names`) for every id, also those that share a clip", names_ok,
          [a for a, k in fm.items() if a not in ((cat["clips"].get(k) or {}).get("names") or {})])
    check("verdicts are only uyuyor / uymuyor and have a reason", all(v.get("match") in ("uyuyor", "uymuyor") and len(str(v.get("why") or "")) > 15
                                                                     for e in cat["clips"].values() for v in (e.get("names") or {}).values()))
    fixed = {k: e for k, e in cat["clips"].items() if e.get("hand_corrected")}
    check("hand-corrected entries say when, how, what and why", fixed and all(
        {"date", "by", "fields", "why"} <= set(e["hand_corrected"]) and e["hand_corrected"]["fields"] for e in fixed.values()), list(fixed))
    check("the corrected ids are the ones measured wrong", {Path(k).stem for k in fixed} == {"Waving", "Spin", "Greeting", "002_dogeza", "Laying Sleeping"},
          sorted(Path(k).stem for k in fixed))
    check("the catalogue note tells a --force rerun replaces hand corrections", "hand_corrected" in str(cat.get("note")) and "--force" in str(cat.get("note")))
    wave = cat["clips"][fm["wave"]]
    check("wave is catalogued as a wave (uyuyor) and says it is swung", wave["names"]["wave"]["match"] == "uyuyor" and "sallıyor" in wave["does"], wave["names"])
    check("bow is catalogued with the truth that it is a kneeling prostration, not a standing bow",
          "secde" in cat["clips"][fm["bow"]]["names"]["bow"]["why"] and "Ayakta eğilen bir selam değil" in cat["clips"][fm["bow"]]["names"]["bow"]["why"])
    check("celebrate and cartwheel are catalogued as NOT matching", cat["clips"][fm["celebrate"]]["names"]["celebrate"]["match"] == "uymuyor"
          and cat["clips"][fm["cartwheel"]]["names"]["cartwheel"]["match"] == "uymuyor")
    check("turn_around is catalogued as a full twirl", "360" in cat["clips"][fm["turn_around"]]["names"]["turn_around"]["why"])
    check("lie_down is catalogued as lying on the back (not a curled ball)", "Sırtüstü" in cat["clips"][fm["lie_down"]]["does"]
          and "kütle" not in cat["clips"][fm["lie_down"]]["does"])


def lean_range(frames: list[dict]) -> tuple[float, float]:
    """(smallest, largest) torso angle from vertical (deg) over the frames, from hips to head."""
    a = []
    for f in frames:
        h, k = f["p"]["hips"], f["p"]["head"]
        v = (k[0] - h[0], k[1] - h[1], k[2] - h[2])
        a.append(math.degrees(math.acos(max(-1.0, min(1.0, v[1] / math.sqrt(sum(x * x for x in v)))))))
    return min(a), max(a)


def yaw_range(frames: list[dict]) -> float:
    """How far the hips turn about the vertical axis over the clip (deg, unwrapped)."""
    prev = None
    un = []
    for f in frames:
        q = f["q"]["hips"]
        y = math.degrees(2 * math.atan2(q[1], q[3]))
        if prev is None:
            un.append(y)
        else:
            d = (y - prev + 180) % 360 - 180
            un.append(un[-1] + d)
        prev = y
    return max(un) - min(un)


def arm_elev(frames: list[dict], side: str) -> float:
    """The largest upper-arm elevation (deg from hanging straight down) over the frames, from the sampled joint positions."""
    best = 0.0
    for f in frames:
        a, b = f["p"][side + "UpperArm"], f["p"][side + "LowerArm"]
        v = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        best = max(best, math.degrees(math.acos(max(-1.0, min(1.0, -v[1] / math.sqrt(sum(x * x for x in v)))))))
    return best


def feet(frames: list[dict]) -> tuple[float, float, float]:
    """(left foot lift, right foot lift, both-feet lift) in metres above the clip's lowest foot point."""
    fl = CF.zemin_y(frames)
    ly = [f["p"]["leftFoot"][1] - fl for f in frames]
    ry = [f["p"]["rightFoot"][1] - fl for f in frames]
    return max(ly), max(ry), max(min(a, b) for a, b in zip(ly, ry))


def test_measured() -> None:
    from tools import own_clip_probe as probe

    fm = GC.frontend_map()
    keys = sorted(set(fm.values()) | {IDLE} | set(ARM_REF))
    res = probe.sample_clips(keys)
    if res.get("error"):
        SKIPS.append("measured part skipped: " + str(res["error"]))
        print("  skip measured part:", res["error"])
        return
    bad = [k for k in keys if "frames" not in res.get(k, {})]
    check("every mapped clip loads and is sampled on her model", not bad, bad)
    if bad:
        return
    fr = {a: res[k]["frames"] for a, k in fm.items()}
    idle = res[IDLE]["frames"]
    idle_hips = min(f["p"]["hips"][1] for f in idle)
    hips = lambda a: [f["p"]["hips"][1] for f in fr[a]]  # noqa: E731
    hand = lambda a, side: CF.el_olgulari(fr[a], side)  # noqa: E731

    # ---- the names that hold
    w = hand("wave", "right")
    check("wave: the right hand reaches head level", w and w["max_d"] >= -0.12, w and w["max_d"])
    sp = max(w["spanlar"], key=lambda s: s["t1"] - s["t0"]) if w and w["spanlar"] else None
    check("wave: it swings side to side at least twice, 15-40 cm end to end",
          sp and sp["eksen"] == "yan" and sp["salinim"]["tam"] >= 2 and 0.15 <= sp["salinim"]["genlik"] <= 0.40, sp and sp["salinim"])
    check("wave: the left hand does not rise", (hand("wave", "left") or {}).get("max_d", 1) < RAISED_LOW)
    cov = CF.yuz_ortusu(fr["wave"])
    check("wave: from the front the swinging hand passes over the face line (the fact the sheet cannot show)", cov and cov["sag"], cov)
    check("jump: both feet leave the ground by at least 20 cm and one foot by 50 cm", feet(fr["jump"])[2] >= 0.20 and max(feet(fr["jump"])[:2]) >= 0.50, feet(fr["jump"]))
    for a in ("flip_forward", "flip_back"):
        lo, hi = lean_range(fr[a])
        check(f"{a}: the torso turns over (>= 140 degrees from upright) with both feet far off the floor", hi >= 140 and feet(fr[a])[2] >= 0.6, (hi, feet(fr[a])))
    check("sit: the hips sit at least 30 cm lower than standing", min(hips("sit")) <= idle_hips - 0.30, (min(hips("sit")), idle_hips))
    check("stand_to_sit: the hips go down 30 cm or more", hips("stand_to_sit")[0] - min(hips("stand_to_sit")) >= 0.30)
    check("sit_to_stand: the hips come up 30 cm or more", max(hips("sit_to_stand")) - hips("sit_to_stand")[0] >= 0.30)
    lo, hi = lean_range(fr["lie_down"])
    check("lie_down: the torso is flat (>= 80 degrees from upright) for the whole clip", lo >= 80, (lo, hi))
    check("walk: the feet lift in turn (each at least 8 cm) and she stays in place", min(feet(fr["walk"])[:2]) >= 0.08 and hand("walk", "right")["yol"] > 0.3)
    check("run: the feet lift more than in the walk (at least 25 cm) and the lean is forward", min(feet(fr["run"])[:2]) >= 0.25 and lean_range(fr["run"])[1] >= 8,
          (feet(fr["run"]), lean_range(fr["run"])))
    check("turn_around: she turns a full circle (>= 330 degrees)", yaw_range(fr["turn_around"]) >= 330, yaw_range(fr["turn_around"]))
    check("dance: a long clip (> 10 s) in which both hands reach shoulder level and the hips dip", res[fm["dance"]]["duration"] > 10
          and hand("dance", "right")["spanlar"] and hand("dance", "left")["spanlar"] and idle_hips - min(hips("dance")) >= 0.10)
    b = CF.bas_olgulari(fr["look_away"])
    check("look_away: the head turns about the vertical axis (a shake axis) by at least 20 degrees", b and b["eksen"] == "y" and b["en_cok"] >= 20, b)

    # ---- the known mismatches, pinned as what they are (and catalogued as such: see test_static)
    lo, hi = lean_range(fr["bow"])
    check("bow KNOWN: the clip is a floor prostration (the torso goes beyond 100 degrees, she starts kneeling: hips under 0.6 m)",
          hi >= 100 and hips("bow")[0] <= 0.6, (hi, hips("bow")[0]))
    check("celebrate KNOWN: neither hand ever rises above the head (the cheer is a fist bounce at chest height)",
          all(hand("celebrate", s)["max_d"] < 0.18 for s in ("right", "left")), [hand("celebrate", s)["max_d"] for s in ("right", "left")])
    check("cartwheel KNOWN: the clip stays upright (torso under 30 degrees), no cartwheel exists in it", lean_range(fr["cartwheel"])[1] < 30, lean_range(fr["cartwheel"]))
    check("cartwheel / turn_around share the twirl clip", fm["cartwheel"] == fm["turn_around"])
    check("come_back and run_away are the generic walk and run (no direction, no calling hand)", fm["come_back"] == fm["walk"] and fm["run_away"] == fm["run"])
    check("greet KNOWN: hands go up to shoulder / face level but never swing side to side twice (a pose, not a wave)",
          all((hand("greet", s) or {}).get("spanlar") for s in ("right",))
          and not any(sp_["eksen"] == "yan" and sp_["salinim"] and sp_["salinim"]["tam"] >= 2
                      for s in ("right", "left") for sp_ in hand("greet", s)["spanlar"]))
    # ---- the retarget is fine: arms of both families rise high, rest poses are quiet and upright
    for k in ARM_REF:
        e = max(arm_elev(res[k]["frames"], s) for s in ("right", "left"))
        check(f"retarget: {Path(k).stem} lifts an upper arm by at least 120 degrees (arm raise is not capped in either family)", e >= 120, e)
    check("the idle clip is upright and its hands hang (the rest pose is the loader's identity: no retarget offset)",
          lean_range(idle)[1] < 12 and all((CF.el_olgulari(idle, s) or {}).get("max_d", 1) < RAISED_LOW for s in ("right", "left")))
    check("the pak is VRM 1.0 for her model (no x/z mirroring applied)", res[IDLE]["mirror"] is False)


RAISED_LOW = CF.RAISED_D       # below shoulder level


def main() -> int:
    for fn in (test_static, test_measured):
        print(fn.__name__)
        fn()
    for s in SKIPS:
        print("  skipped:", s)
    print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall ok")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
