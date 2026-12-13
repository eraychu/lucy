"""Play testbed logic (tools/play_testbed.py). Logic only: no Tk window is ever opened, nothing is sent to the desktop.

Checked: deterministic always-solvable turn levels, chaser BFS, turn scoring (coin / exit / caught), pause overlay, dodge
hold / release / clamp, real pause freezes the world (heartbeat still runs), speed ramp, hit / game over / restart, shop
button only logs `purchase_click`, the JSON-lines schema, and that key identities outside the game's controls are never
logged.
"""
from __future__ import annotations

import json
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import play_testbed as pt  # noqa: E402


def _rec():
    ev = []
    return ev, (lambda kind, **kw: ev.append((kind, kw)))


def _kinds(ev):
    return [k for k, _ in ev]


def _turn(seed=3):
    ev, emit = _rec()
    return pt.Game("turn", seed, emit=emit), ev


def _dodge(seed=1, shop=False):
    ev, emit = _rec()
    return pt.Game("dodge", seed, shop, emit), ev


def _run(g, secs, step=0.033):
    for _ in range(int(secs / step)):
        g.tick(step)


def near(a, b, tol):
    return abs(a - b) <= tol


def test_tk_not_imported_at_module_level():
    head = open(pt.__file__, encoding="utf-8").read().split("def _draw", 1)[0]
    assert "import tkinter" not in head


def test_levels_deterministic_and_always_solvable():
    for seed in range(40):
        for level in (1, 2, 5, 9):
            a, b = pt.make_level(seed, level), pt.make_level(seed, level)
            assert a == b
            assert pt.solvable(a["walls"], a["start"], a["exit"])
            assert a["chaser"] not in a["walls"] and a["chaser"] != a["start"]
            assert all(c not in a["walls"] for c in a["coins"])
            assert len(a["coins"]) >= 3


def test_chaser_bfs_steps_toward_player_and_stays_when_walled_off():
    assert pt.chaser_step(set(), (5, 3), (0, 3)) == (4, 3)
    walls = {(1, y) for y in range(pt.GRID_H)}
    assert pt.chaser_step(walls, (5, 3), (0, 3)) == (5, 3)
    assert pt.chaser_step(set(), (2, 2), (2, 2)) == (2, 2)


def test_turn_move_costs_a_turn_wall_bump_does_not():
    g, _ = _turn()
    g.walls, g.coins, g.exit = {(1, g.player[1])}, set(), (9, 5)
    g.chaser = (9, 0)
    before = g.chaser
    g.key_down("Right")
    assert g.player[0] == 0 and g.chaser == before
    g.walls = set()
    g.key_down("Right")
    assert g.player[0] == 1 and g.chaser != before


def test_turn_coin_exit_and_caught_scoring():
    g, ev = _turn()
    g.walls = set()
    g.player, g.chaser, g.exit, g.coins = (2, 2), (9, 5), (9, 0), {(3, 2)}
    g.key_down("d")
    assert g.score == pt.COIN_SCORE and (3, 2) not in g.coins
    g.player, g.chaser = (8, 0), (0, 5)
    g.key_down("Right")
    assert g.level == 2 and g.score == pt.COIN_SCORE + pt.EXIT_SCORE
    assert pt.solvable(g.walls, g.player, g.exit)
    g.walls, g.player, g.chaser = set(), (4, 4), (4, 3)
    g.key_down("space")
    assert g.score == pt.COIN_SCORE + pt.EXIT_SCORE + pt.CAUGHT_SCORE
    assert g.player == g._lv["start"] and g.chaser == g._lv["chaser"]
    assert {"coin", "level", "hit", "score"} <= set(_kinds(ev))


def test_turn_pause_blocks_moves_and_logs():
    g, ev = _turn()
    p = g.player
    g.key_down("Escape")
    assert g.paused
    g.key_down("Right")
    g.key_down("Down")
    assert g.player == p
    g.key_down("Escape")
    assert not g.paused
    assert [k for k in _kinds(ev) if k in ("pause", "resume")] == ["pause", "resume"]


def test_dodge_hold_moves_release_stops_clamps():
    g, _ = _dodge()
    x0 = g.px
    g.key_down("d")
    g.key_down("d")
    _run(g, 0.5)
    assert near(g.px, x0 + pt.PLAYER_SPEED * 0.5, pt.PLAYER_SPEED * 0.05)
    g.key_up("d")
    x1 = g.px
    _run(g, 0.5)
    assert g.px == x1
    g.key_down("a")
    _run(g, 20)
    assert g.px == pt.PLAYER_R


def test_dodge_pause_freezes_world_and_resume_continues():
    g, ev = _dodge()
    _run(g, 3.5)
    assert g.blocks
    g.key_down("Escape")
    snap = ([list(b) for b in g.blocks], g.score, g.elapsed)
    _run(g, 3)
    assert ([list(b) for b in g.blocks], g.score, g.elapsed) == snap
    g.key_down("Escape")
    _run(g, 1)
    assert g.elapsed > snap[2]
    assert [k for k in _kinds(ev) if k in ("pause", "resume")] == ["pause", "resume"]
    assert any(k == "tick" and kw["paused"] for k, kw in ev)


def test_dodge_key_pressed_during_pause_counts_after_resume():
    g, _ = _dodge()
    g.key_down("Escape")
    g.key_down("d")
    x = g.px
    _run(g, 1)
    assert g.px == x
    g.key_down("Escape")
    _run(g, 0.3)
    assert g.px > x


def test_dodge_speed_grows_and_spawn_is_seeded():
    a, _ = _dodge(5)
    b, _ = _dodge(5)
    _run(a, 6)
    _run(b, 6)
    assert a.blocks == b.blocks and a.blocks
    a.elapsed = 25
    assert near(a.block_speed(), pt.BLOCK_SPEED + 2 * pt.BLOCK_ACCEL, 1e-9)


def test_dodge_hit_costs_life_game_over_and_restart():
    g, ev = _dodge()
    for expected in (2, 1, 0):
        g.blocks = [[g.px, pt.PLAYER_Y]]
        g.tick(0.01)
        assert g.lives == expected
    assert g.over and _kinds(ev).count("hit") == 3 and "game_over" in _kinds(ev)
    s = g.score
    _run(g, 2)
    assert g.score == s and not g.blocks
    g.key_down("Escape")
    assert not g.paused
    g.key_down("r")
    assert not g.over and g.lives == pt.LIVES and g.score == 0


def test_dodge_scores_survival_and_passed_blocks():
    g, _ = _dodge()
    g.blocks = [[10, pt.CANVAS_H + pt.BLOCK]]
    g.tick(0.01)
    assert g.score == 5 and not g.blocks
    _run(g, 2.1)
    assert g.score >= 7


def test_shop_logs_purchase_click_only_when_open_and_no_money():
    g, ev = _dodge(shop=True)
    cx, cy = (pt.SHOP_BUY[0] + pt.SHOP_BUY[2]) / 2, (pt.SHOP_BUY[1] + pt.SHOP_BUY[3]) / 2
    g.click(cx, cy)
    assert "purchase_click" not in _kinds(ev)
    g.key_down("b")
    assert g.shop_open
    g.click(cx, cy)
    assert _kinds(ev).count("purchase_click") == 1 and g.shop_note == "(deneme: para yok)"
    g.click(400, 310)
    assert not g.shop_open
    plain, _ = _dodge(shop=False)
    plain.key_down("b")
    assert not plain.shop_open


def test_shop_open_freezes_the_world():
    g, _ = _dodge(shop=True)
    _run(g, 2)
    g.key_down("b")
    e = g.elapsed
    _run(g, 2)
    assert g.elapsed == e


def test_log_schema_and_no_foreign_key_identities():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "sub" / "run.jsonl"
        log = pt.RunLog(str(path), "turn")
        g = pt.Game("turn", 2, True, emit=log)
        log("start", seed=2)
        for k in ("Right", "q", "p", "Return", "Escape", "Escape", "space"):
            g.key_down(k)
            g.key_up(k)
        g.click(10, 20, 1)
        g.tick(2.2)
        log.close()
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows and all({"t", "mode", "kind"} <= r.keys() and r["kind"] in pt.KINDS for r in rows)
    assert all(r["mode"] == "turn" for r in rows)
    syms = {r["keysym"] for r in rows if r["kind"] in ("key_down", "key_up")}
    assert syms <= pt.CONTROL_KEYS | {"other"} and "other" in syms
    assert "q" not in syms and "Return" not in syms and "p" not in syms
    assert [r for r in rows if r["kind"] == "tick"][0].keys() >= {"score", "lives", "paused", "x"}
    assert [r for r in rows if r["kind"] == "click"][0]["button"] == 1


def test_args_default_log_path_and_bad_mode():
    a = pt.parse_args(["--mode", "dodge", "--x", "-1080", "--y", "-545", "--seed", "4", "--shop", "--timeout", "30"])
    assert (a.mode, a.x, a.y, a.seed, a.shop, a.timeout) == ("dodge", -1080, -545, 4, True, 30.0)
    p = pt.default_log_path("turn", 0)
    assert p.endswith(".jsonl") and "lucy_play_testbed" in p and "turn_" in p
    try:
        pt.Game("nope")
    except ValueError:
        return
    raise AssertionError("bad mode accepted")


def main() -> int:
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
