"""C5 X1 crossing planner (pure, body/crossing.py): floor profile, style choice from state (softmax, seeded
distributions), up-gap success, safe trajectories for every style, motor noise, no style memory.

Run: python tests/crossing_test.py
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from body import crossing as cx  # noqa: E402

FAILS: list[str] = []
H = 450.0
# The live layout: left portrait work area [-1080,-545,1080,1920] (floor 1374), primary [0,0,1920,1032] (floor 1031).
LEFT = (-1080, -545, 1080, 1920)
PRIMARY = (0, 0, 1920, 1032)
G = cx.GRAVITY


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    print(line)
    if not cond:
        FAILS.append(line)


def st(f=0.0, a=0.5, p=0.0, c=0.0) -> dict:
    return {"fatigue": f, "arousal": a, "playful": p, "caution": c}


def simulate(p: dict, c: dict, h: float = H, v_carried: float | None = None, dt: float = 1 / 240) -> dict:
    """Integrate the planned flight like locomotion does (analytic parabola, land only descending from above)."""
    d = c["dir"]
    vx = cx.takeoff_vx(p, p["vx"] if v_carried is None else v_carried)
    u0 = 1.0 if p["style"] == "edge_sit" else -p["standoff"]
    b0 = c["from_floor"]
    b_prev, t, worst_void = b0, 0.0, 0.0
    while t < 5.0:
        t += dt
        u = u0 + vx * t
        b = b0 + p["vy"] * t + 0.5 * G * t * t
        vy = p["vy"] + G * t
        floor = cx.floor_under(c, u)
        if floor is not None and vy > 0 and b_prev < floor <= b:
            # (the landing tick snaps to the exact crossing point, as locomotion._flight_tick does)
            return {"floor": floor, "u": u, "t": t, "vy": vy, "void": worst_void, "x": c["edge"] + d * u}
        front = u + cx.FRONT_RATIO * h
        if front > 0 and b > c["to_floor"] + 1:      # body over the target monitor, below its floor = the void
            worst_void = max(worst_void, b - c["to_floor"])
        b_prev = b
    return {"floor": None, "void": worst_void}


def test_profile() -> None:
    xs = cx.crossings(-500, 900, 1374, [LEFT, PRIMARY], H)
    check("left -> primary: one up edge at x=0", len(xs) == 1 and xs[0]["edge"] == 0 and xs[0]["dir"] == 1
          and xs[0]["from_floor"] == 1374 and xs[0]["to_floor"] == 1031, str(xs))
    xs = cx.crossings(900, -500, 1031, [LEFT, PRIMARY], H)
    check("primary -> left: one down edge at x=0", len(xs) == 1 and xs[0]["edge"] == 0 and xs[0]["dir"] == -1
          and xs[0]["from_floor"] == 1031 and xs[0]["to_floor"] == 1374, str(xs))
    check("same monitor: no crossing", cx.crossings(100, 1500, 1031, [LEFT, PRIMARY], H) == [])
    flat = [(0, 0, 1920, 1032), (1920, 0, 1920, 1040)]
    check("floor change within a step: plain walk", cx.crossings(500, 2500, 1031, flat, H) == [])
    check("unknown layout: no crossing", cx.crossings(500, 2500, 1031, [], H) == [])
    three = [LEFT, PRIMARY, (1920, 200, 1920, 1080)]
    xs = cx.crossings(-500, 2500, 1374, three, H)
    check("two edges in order", [c["edge"] for c in xs] == [0, 1920] and xs[1]["to_floor"] == 1279, str(xs))
    gap = [(0, 0, 1000, 1032), (1100, 0, 1000, 1032)]
    xs = cx.crossings(500, 1500, 1031, gap, H)
    check("a void between work areas is a crossing", len(xs) == 1 and xs[0]["gap"] == 100, str(xs))


def _gap(c: dict, reach=900.0) -> dict:
    d = c["dir"]
    return {"dy": c["to_floor"] - c["from_floor"], "dx": c["gap"], "h": H, "reach": reach,
            "runway": ((c["edge"] - c["from_lo"]) if d > 0 else (c["from_hi"] - c["edge"])) - 0.1 * H,
            "span": (c["to_hi"] - c["edge"]) if d > 0 else (c["edge"] - c["to_lo"])}


def test_up_gap_always() -> None:
    c = cx.crossings(-500, 900, 1374, [LEFT, PRIMARY], H)[0]
    rng = random.Random(7)
    n, ok, styles, worst = 0, 0, set(), 0.0
    for f in (0.0, 0.5, 1.0):
        for a in (0.0, 0.5, 1.0):
            for _ in range(60):
                p = cx.plan(_gap(c), 360.0, st(f=f, a=a), rng)
                styles.add(p["style"])
                r = simulate(p, c)
                n += 1
                worst = max(worst, r["void"])
                if r["floor"] == c["to_floor"] and 0 < r["u"] <= _gap(c)["span"] and r["void"] <= 1.0:
                    ok += 1
    check("up-gap: only the up-jump", styles == {"up_jump"}, str(styles))
    check("up-gap success 100 % (lands on the upper floor, never through the void)", ok == n,
          f"{ok}/{n} worst void {worst:.1f}px")
    tired = [cx.plan(_gap(c), 360.0, st(f=1.0, a=0.1), random.Random(i))["clear"] for i in range(200)]
    lively = [cx.plan(_gap(c), 360.0, st(f=0.0, a=1.0, p=0.8), random.Random(i))["clear"] for i in range(200)]
    check("tired barely clears, lively overshoots", sum(tired) / 200 < sum(lively) / 200,
          f"{sum(tired) / 200:.0f} vs {sum(lively) / 200:.0f} px")
    # Short runway: the solver raises the apex until the run-up fits.
    g = dict(_gap(c), runway=60.0)
    p = cx.plan(g, 360.0, st(), random.Random(3))
    r = simulate(p, c)
    check("short runway: still lands up, no void", r["floor"] == c["to_floor"] and r["void"] <= 1.0,
          f"standoff={p['standoff']:.0f} clear={p['clear']:.0f} void={r['void']:.1f}")


def test_down_styles_safe() -> None:
    c = cx.crossings(900, -500, 1031, [LEFT, PRIMARY], H)[0]
    seen: dict = {}
    bad = []
    for i in range(1500):
        rng = random.Random(i)
        s = st(f=rng.random(), a=rng.random(), p=rng.random(), c=rng.random())
        p = cx.plan(_gap(c, reach=rng.choice([60.0, 300.0, 900.0])), 360.0, s, rng)
        for v in ((None,) if not p["carry"] else (p["vx"], 0.5 * p["vx"], 400.0)):
            r = simulate(p, c, v_carried=v)
            seen[p["style"]] = seen.get(p["style"], 0) + 1
            if r["floor"] != c["to_floor"] or r["u"] < 0.02 * H or r["u"] > _gap(c)["span"] - 0.05 * H:
                bad.append((p["style"], r))
    check("down-gap: all four styles occur", set(seen) == {"step_off", "hop", "run_jump", "edge_sit"}, str(seen))
    check("every down-gap trajectory lands on the lower floor, past the edge, on the monitor", not bad,
          str(bad[:2]))
    p = cx.plan(_gap(c), 360.0, st(), random.Random(1))
    check("plan fields", all(k in p for k in ("style", "carry", "standoff", "prep", "crouch", "vx", "vy", "soft")),
          str(sorted(p)))


def test_distributions() -> None:
    c = cx.crossings(900, -500, 1031, [LEFT, PRIMARY], H)[0]
    g = _gap(c)
    probs = [cx.softmax(cx.fit_scores(g, st(f=f, a=0.5, p=0.3, c=0.2))) for f in (0.0, 0.25, 0.5, 0.75, 1.0)]
    sit = [q["edge_sit"] for q in probs]
    run = [q["run_jump"] for q in probs]
    check("fatigue: edge-sit share rises monotonically", all(b > a for a, b in zip(sit, sit[1:])),
          str([round(x, 3) for x in sit]))
    check("fatigue: running-jump share falls monotonically", all(b < a for a, b in zip(run, run[1:])),
          str([round(x, 3) for x in run]))
    # Seeded sampled frequencies follow the probabilities (the choice is the softmax, nothing else).
    for f, q in ((0.0, probs[0]), (1.0, probs[-1])):
        rng = random.Random(42)
        n = 4000
        cnt: dict = {}
        for _ in range(n):
            k = cx.plan(g, 360.0, st(f=f, a=0.5, p=0.3, c=0.2), rng)["style"]
            cnt[k] = cnt.get(k, 0) + 1
        err = max(abs(cnt.get(k, 0) / n - v) for k, v in q.items())
        check(f"seeded sampling matches softmax (fatigue {f})", err < 0.03, f"max err {err:.3f} {cnt}")
    careful = cx.softmax(cx.fit_scores(g, st(c=0.9)))
    bold = cx.softmax(cx.fit_scores(g, st(c=0.0)))
    check("caution: careful climb-down more likely", careful["edge_sit"] > bold["edge_sit"]
          and careful["run_jump"] < bold["run_jump"])
    lively = cx.softmax(cx.fit_scores(g, st(a=1.0, p=0.8)))
    check("arousal + play: running jump more likely", lively["run_jump"] > bold["run_jump"])
    natural = cx.softmax(cx.fit_scores(g, st(a=0.72)))
    check("one natural state: several styles plausible (not a fixed rotation)",
          sum(1 for v in natural.values() if v >= 0.1) >= 3, str({k: round(v, 2) for k, v in natural.items()}))
    rng = random.Random(5)
    triples_same = 0
    for _ in range(200):
        ks = {cx.plan(g, 360.0, st(a=0.72), rng)["style"] for _ in range(3)}
        triples_same += len(ks) == 1
    check("3 crossings in one natural state are rarely all alike", triples_same < 60, f"{triples_same}/200")
    short = cx.softmax(cx.fit_scores(dict(g, reach=40.0), st(a=0.72)))
    check("target just past the edge: running jump less fit", short["run_jump"] < natural["run_jump"])
    # X1 r4 (L-X1 slot): a little tired, low energy, somewhat careful (hurt feelings at half weight) gave edge_sit
    # 0.95-0.97; such a common state keeps other ways down plausible, while a worn-out body mostly sits and slides.
    slot = cx.softmax(cx.fit_scores(dict(g, dy=295.0, h=450.0), st(f=0.48, a=0.3, p=0.06, c=0.335)))
    check("common tired-ish state: no style near-certain", max(slot.values()) <= 0.75
          and sum(1 for v in slot.values() if v >= 0.1) >= 3, str({k: round(v, 2) for k, v in slot.items()}))
    worn = cx.softmax(cx.fit_scores(dict(g, dy=295.0, h=450.0), st(f=0.9, a=0.5)))
    check("worn out: sitting down to slide off is the likeliest", max(worn, key=worn.get) == "edge_sit"
          and worn["edge_sit"] >= 0.5, str({k: round(v, 2) for k, v in worn.items()}))


def test_noise_and_purity() -> None:
    c = cx.crossings(900, -500, 1031, [LEFT, PRIMARY], H)[0]
    g = _gap(c)
    a = cx.plan(g, 360.0, st(), random.Random(11))
    b = cx.plan(g, 360.0, st(), random.Random(11))
    check("pure: same inputs + same rng draw -> same plan (no style memory)", a == b)
    hops = []
    rng = random.Random(0)
    while len(hops) < 2:
        p = cx.plan(g, 360.0, st(), rng)
        if p["style"] == "hop":
            hops.append(p)
    check("motor noise: two hops differ in launch", hops[0]["vx"] != hops[1]["vx"] and hops[0]["vy"] != hops[1]["vy"]
          and hops[0]["crouch"] != hops[1]["crouch"])
    up = cx.crossings(-500, 900, 1374, [LEFT, PRIMARY], H)[0]
    p = cx.plan(_gap(up), 360.0, st(), random.Random(2))
    check("up-jump prepares with a crouch", p["prep"] > 0.1 and p["crouch"] >= 0.3, f"{p['prep']:.2f} {p['crouch']:.2f}")
    e = cx.effort(p, H)
    check("jump effort scales with the launch", e.get("jump", 0) > 0.5, str(e))
    soft = cx.landing(1300.0, H, dict(p, soft=1.0), st())
    hard = cx.landing(1300.0, H, dict(p, soft=0.0), st(f=0.0, a=1.0))
    check("landing squash from impact and state", soft["crouch"] > hard["crouch"] and soft["recover"] > 0.2)


def test_flight_shape() -> None:
    """The air pose follows the launch: a hop tucks more than a step off, an up-jump most; the base crossfade spans
    most of the time in the air (bounded); sliding off a seat keeps the legs forward."""
    rng = random.Random(4)
    dy = 343.0
    shapes = {}
    for style in ("step_off", "hop", "edge_sit"):
        gap = {"dy": dy, "dx": 0.0, "h": H, "reach": 900.0, "runway": 800.0, "span": 900.0}
        p = None
        for _ in range(400):
            q = cx.plan(gap, 300.0, st(f=0.5, a=0.5, c=0.5), rng)
            if q["style"] == style:
                p = q
                break
        shapes[style] = (p, cx.flight_shape(p, dy, H)) if p else None
    up = cx.plan({"dy": -343.0, "dx": 0.0, "h": H, "reach": 900.0, "runway": 800.0, "span": 900.0}, 300.0, st(), rng)
    s_up = cx.flight_shape(up, -343.0, H)
    ok = all(v is not None for v in shapes.values())
    check("flight shape found for step_off / hop / edge_sit", ok, str({k: bool(v) for k, v in shapes.items()}))
    if not ok:
        return
    so, hop, es = (shapes[k][1] for k in ("step_off", "hop", "edge_sit"))
    check("tuck: step_off < hop < up_jump", so["tuck"] < hop["tuck"] < s_up["tuck"] + 1e-9,
          f"{so['tuck']:.2f} {hop['tuck']:.2f} {s_up['tuck']:.2f}")
    check("edge seat slide keeps the legs forward", es["tuck"] >= 0.35, f"{es['tuck']:.2f}")
    t = cx.fall_time(0.0, dy)
    check("time in the air from the launch; crossfade within it and bounded",
          math.isclose(so["t_air"], t) and all(0.12 <= x["fade"] <= 0.45 and x["fade"] <= max(0.12, x["t_air"])
                                               for x in (so, hop, s_up)),
          f"t={t:.3f} fades={[round(x['fade'], 2) for x in (so, hop, es, s_up)]}")
    # X1 r3: the seat unfolds over the whole fall (a 0.35 s fade read as a one-frame cut on the desktop).
    check("edge seat: unfold spans the fall", 0.85 * es["t_air"] <= es["fade"] <= min(1.0, es["t_air"]) + 1e-9,
          f"fade={es['fade']:.2f} t_air={es['t_air']:.2f}")
    # X1 r4: the unfold starts with the scoot, on the shell's clock: scoot time + most of the fall, bounded.
    u0 = -0.04 * H
    uf = cx.unseat_fade(u0, H, dy)
    scoot = (1.0 - u0) / (cx.SCOOT_RATE * H)
    check("unseat: spans scoot + fall (longer than the in-air fade), bounded",
          uf > es["fade"] and scoot + 0.9 * es["t_air"] <= uf <= 1.4
          and cx.unseat_fade(5.0, H, 0.0) == 0.3 and cx.unseat_fade(-H, H, 3 * H) == 1.4,
          f"unseat={uf:.2f} scoot={scoot:.2f} t_air={es['t_air']:.2f}")


def test_predict_landing() -> None:
    """The touchdown solved at takeoff matches the flight tick's rule (descending, the planned floor from above)."""
    c = {"edge": 0, "dir": -1, "from_floor": 1031, "to_floor": 1326, "gap": 0}
    pl = cx.predict_landing(c, 1.0, 130.0, 1031.0, 0.0)
    t = cx.fall_time(0.0, 295.0)
    check("seat slide: lands on the lower floor at the fall time", pl is not None and pl["floor"] == 1326
          and math.isclose(pl["t"], t, rel_tol=1e-6) and pl["vy"] > 0, str(pl))
    up = {"edge": 0, "dir": 1, "from_floor": 1375, "to_floor": 1031, "gap": 0}
    pl = cx.predict_landing(up, -120.0, 260.0, 1375.0, -1374.0)
    check("up-jump: lands on the upper floor while descending", pl is not None and pl["floor"] == 1031
          and pl["vy"] > 0 and pl["u"] > 0, str(pl))
    short = cx.predict_landing(up, -400.0, 50.0, 1375.0, -1374.0)
    check("up-jump that does not clear the edge: back on the start floor", short is not None
          and short["floor"] == 1375, str(short))
    void = {"edge": 0, "dir": 1, "from_floor": 1000, "to_floor": 1000, "gap": 10000}
    check("no floor under her: no prediction", cx.predict_landing(void, 1.0, 100.0, 1000.0, 0.0, t_max=1.0) is None)


def test_constants() -> None:
    import ast
    src = (ROOT / "body" / "pet_config.py").read_text(encoding="utf-8")
    val = None
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "DROP_GRAVITY" for t in node.targets):
            val = ast.literal_eval(node.value)
    check("crossing gravity == pet_config.DROP_GRAVITY", val is not None and math.isclose(val, cx.GRAVITY), str(val))
    src = (ROOT / "body" / "crossing.py").read_text(encoding="utf-8")
    check("no clocks/counters in the planner", "time." not in src and "last_style" not in src)


def main() -> int:
    test_profile()
    test_up_gap_always()
    test_down_styles_safe()
    test_distributions()
    test_noise_and_purity()
    test_flight_shape()
    test_predict_landing()
    test_constants()
    if FAILS:
        print(f"\n{len(FAILS)} FAILED")
        return 1
    print("\nALL CROSSING TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
