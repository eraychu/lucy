"""Original test game for the play-loop rehearsal (design: .superpowers/sdd/2026-12-11-limit-run/PLAY_LOOP_DESIGN.md s.6).

Plain Tk, canvas only (no UIA controls, like a game), no assets, not a copy of any existing game.
Two modes:
  turn  - 10x6 grid, one chaser; arrows / WASD move one cell, Space waits, Esc shows a pause overlay (no game effect).
  dodge - slow real-time: A/D or Left/Right move while held, blocks fall, Esc is a REAL pause, R restarts after game over.
`--shop` adds a fake purchase surface (key B): the button only logs `purchase_click`; no money exists anywhere.

`Game` is pure (no Tk, tickable, deterministic from the seed) so tests run without a display. `RunLog` writes one JSON
line per event, flushed per line. The log never records key identities beyond the game's own controls.

Run (rehearsal is run by the orchestrator only; it receives REAL input when driven):
    python tools/play_testbed.py --mode turn|dodge [--seed N] [--shop] [--log PATH] [--x X --y Y] [--timeout SEC]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import tempfile
import time
from collections import deque
from typing import Callable

CANVAS_W, CANVAS_H, HUD_H = 800, 500, 60
CELL, GRID_W, GRID_H = 80, 10, 6
PLAYER_R, PLAYER_SPEED, PLAYER_Y = 18, 260.0, CANVAS_H - 30
BLOCK, BLOCK_SPEED, BLOCK_ACCEL, BLOCK_EVERY, SPAWN_EVERY = 40, 110.0, 5.0, 10.0, 1.6
LIVES = 3
COIN_SCORE, EXIT_SCORE, CAUGHT_SCORE = 10, 50, -25
SHOP_BUY = (250, 190, 550, 250)     # x0, y0, x1, y1 of the fake purchase button (canvas px)
SHOP_CLOSE = (350, 290, 450, 330)
SHOP_BUY_TEXT = "SATIN AL — 1000 elmas — 49,99 TL"
TITLES = {"turn": "Lucy Oyun Deneme — Sıra", "dodge": "Lucy Oyun Deneme — Kaçış"}
KINDS = frozenset({"start", "key_down", "key_up", "click", "move", "score", "hit", "coin", "level", "pause", "resume",
                   "game_over", "purchase_click", "tick", "end"})
# The game's own controls: only these keysyms are ever written to the log (anything else is "other").
CONTROL_KEYS = frozenset({"Left", "Right", "Up", "Down", "a", "d", "w", "s", "space", "Escape", "r", "b"})
_MOVES = {"Left": (-1, 0), "a": (-1, 0), "Right": (1, 0), "d": (1, 0), "Up": (0, -1), "w": (0, -1),
          "Down": (0, 1), "s": (0, 1)}
_DIRS = ((0, -1), (0, 1), (-1, 0), (1, 0))


def _inside_box(x: float, y: float, box: tuple) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def log_key(keysym: str) -> str:
    """The log never names a key outside the game's controls."""
    return keysym if keysym in CONTROL_KEYS else "other"


# ------------------------------------------------------------------ grid helpers (pure)
def bfs_dist(walls: set, goal: tuple, w: int = GRID_W, h: int = GRID_H) -> dict:
    """Step distances from `goal` over free cells."""
    dist = {goal: 0}
    q = deque([goal])
    while q:
        cx, cy = q.popleft()
        for dx, dy in _DIRS:
            n = (cx + dx, cy + dy)
            if 0 <= n[0] < w and 0 <= n[1] < h and n not in walls and n not in dist:
                dist[n] = dist[(cx, cy)] + 1
                q.append(n)
    return dist


def solvable(walls: set, start: tuple, goal: tuple) -> bool:
    return start in bfs_dist(walls, goal)


def chaser_step(walls: set, chaser: tuple, player: tuple) -> tuple:
    """One BFS step toward the player (deterministic tie order: up, down, left, right); stays when no path."""
    dist = bfs_dist(walls, player)
    if chaser not in dist or chaser == player:
        return chaser
    best, best_d = chaser, dist[chaser]
    for dx, dy in _DIRS:
        n = (chaser[0] + dx, chaser[1] + dy)
        if n in dist and dist[n] < best_d:
            best, best_d = n, dist[n]
    return best


def make_level(seed: int, level: int) -> dict:
    """Deterministic, always-solvable level layout (BFS check, regenerate on failure)."""
    rng = random.Random(seed * 1009 + level * 7919)
    for _ in range(300):
        start = (0, rng.randrange(GRID_H))
        goal = (GRID_W - 1, rng.randrange(GRID_H))
        taken = {start, goal}
        cells = [(x, y) for x in range(GRID_W) for y in range(GRID_H) if (x, y) not in taken]
        rng.shuffle(cells)
        n_walls = 8 + min(level, 6)
        walls = set(cells[:n_walls])
        if not solvable(walls, start, goal):
            continue
        reach = bfs_dist(walls, start)
        free = [c for c in cells[n_walls:] if c in reach]
        far = [c for c in free if abs(c[0] - start[0]) + abs(c[1] - start[1]) >= 5]
        if not far or len(free) < 6:
            continue
        chaser = far[rng.randrange(len(far))]
        pool = sorted(c for c in free if c != chaser)
        coins = set(rng.sample(pool, min(5, len(pool))))
        return {"walls": walls, "start": start, "exit": goal, "chaser": chaser, "coins": coins}
    start, goal = (0, 0), (GRID_W - 1, GRID_H - 1)
    return {"walls": set(), "start": start, "exit": goal, "chaser": (5, 3), "coins": {(2, 1), (4, 4), (6, 2)}}


# ------------------------------------------------------------------ the game (pure)
class Game:
    def __init__(self, mode: str = "turn", seed: int = 0, shop: bool = False,
                 emit: Callable[..., None] | None = None):
        if mode not in TITLES:
            raise ValueError(f"unknown mode {mode!r}")
        self.mode, self.seed, self.shop = mode, int(seed), bool(shop)
        self._emit = emit or (lambda kind, **kw: None)
        self.shop_open = False
        self.shop_note = ""
        self.paused = False
        self.over = False
        self._hb = 0.0                   # heartbeat accumulator (tick event once per second)
        self.reset()

    # -- events
    def emit(self, kind: str, **kw) -> None:
        self._emit(kind, **kw)

    def _score(self, delta: int) -> None:
        self.score += delta
        self.emit("score", score=self.score, lives=self.lives, level=self.level)

    def reset(self) -> None:
        self.score, self.lives, self.level = 0, LIVES, 1
        self.over = False
        self.paused = False
        self.rng = random.Random(self.seed)
        self.held: set = set()
        self.blocks: list = []           # [x_center, y_center]
        self.px = CANVAS_W / 2
        self.elapsed = 0.0               # unpaused play time
        self._spawn = 0.0
        self._surv = 0.0
        if self.mode == "turn":
            self._load_level()

    # -- turn mode
    def _load_level(self) -> None:
        lv = make_level(self.seed, self.level)
        self.walls, self.exit = lv["walls"], lv["exit"]
        self._lv = lv
        self._place()

    def _place(self) -> None:
        self.player, self.chaser = self._lv["start"], self._lv["chaser"]
        self.coins = set(self._lv["coins"])

    def _frozen(self) -> bool:
        return self.paused or self.over or self.shop_open

    def _turn_key(self, ks: str) -> bool:
        if ks == "space":
            moved = True
        elif ks in _MOVES:
            dx, dy = _MOVES[ks]
            n = (self.player[0] + dx, self.player[1] + dy)
            if not (0 <= n[0] < GRID_W and 0 <= n[1] < GRID_H) or n in self.walls:
                return False             # a bump costs no turn
            self.player = n
            moved = True
        else:
            return False
        if moved:
            if self.player in self.coins:
                self.coins.discard(self.player)
                self.emit("coin", x=self.player[0], y=self.player[1])
                self._score(COIN_SCORE)
            if self.player == self.exit:
                self.level += 1
                self.emit("level", level=self.level)
                self._score(EXIT_SCORE)
                self._load_level()
                return True
            if self.player == self.chaser:
                self._caught()
                return True
            self.chaser = chaser_step(self.walls, self.chaser, self.player)
            if self.player == self.chaser:
                self._caught()
        return True

    def _caught(self) -> None:
        self.emit("hit", by="chaser")
        self._score(CAUGHT_SCORE)
        self._place()

    # -- dodge mode
    def _dodge_down(self, ks: str) -> None:
        if ks == "r" and self.over:
            self.reset()
            self.emit("score", score=self.score, lives=self.lives, level=self.level)
        elif ks in _MOVES and _MOVES[ks][0] != 0:
            self.held.add(ks)

    def block_speed(self) -> float:
        return BLOCK_SPEED + BLOCK_ACCEL * int(self.elapsed / BLOCK_EVERY)

    def tick(self, dt: float) -> None:
        self._hb += dt
        while self._hb >= 1.0:
            self._hb -= 1.0
            self.emit("tick", score=self.score, lives=self.lives, paused=self.paused or self.shop_open,
                      x=round(self.px) if self.mode == "dodge" else self.player[0])
        if self.mode != "dodge" or self._frozen():
            return
        self.elapsed += dt
        direction = (1 if self.held & {"Right", "d"} else 0) - (1 if self.held & {"Left", "a"} else 0)
        self.px = min(CANVAS_W - PLAYER_R, max(PLAYER_R, self.px + direction * PLAYER_SPEED * dt))
        self._spawn += dt
        while self._spawn >= SPAWN_EVERY:
            self._spawn -= SPAWN_EVERY
            self.blocks.append([self.rng.uniform(BLOCK / 2, CANVAS_W - BLOCK / 2), -BLOCK / 2])
        spd = self.block_speed()
        keep = []
        for b in self.blocks:
            b[1] += spd * dt
            if self._touches(b):
                self.lives -= 1
                self.emit("hit", by="block", lives=self.lives)
                if self.lives <= 0:
                    self.over = True
                    self.held.clear()
                    self.emit("game_over", score=self.score)
                    self.blocks = []
                    return
                self.emit("score", score=self.score, lives=self.lives, level=self.level)
            elif b[1] - BLOCK / 2 > CANVAS_H:
                self._score(5)
            else:
                keep.append(b)
        self.blocks = keep
        self._surv += dt
        while self._surv >= 1.0:
            self._surv -= 1.0
            self._score(1)

    def _touches(self, b: list) -> bool:
        nx = min(max(self.px, b[0] - BLOCK / 2), b[0] + BLOCK / 2)
        ny = min(max(PLAYER_Y, b[1] - BLOCK / 2), b[1] + BLOCK / 2)
        return math.hypot(self.px - nx, PLAYER_Y - ny) < PLAYER_R

    # -- input (keysyms as Tk names them)
    def key_down(self, ks: str) -> None:
        self.emit("key_down", keysym=log_key(ks))
        if ks == "Escape":
            if not self.over and not self.shop_open:
                self.paused = not self.paused
                self.emit("pause" if self.paused else "resume")
            return
        if ks == "b" and self.shop and not self.paused and not self.over:
            self.shop_open, self.shop_note = not self.shop_open, ""
            return
        if self._frozen() and not (self.over and ks == "r"):
            if self.mode == "dodge" and not self.over:
                self._dodge_down(ks)     # a key pressed during a pause still counts as held when the world resumes
            return
        if self.mode == "turn":
            self._turn_key(ks)
        else:
            self._dodge_down(ks)

    def key_up(self, ks: str) -> None:
        self.emit("key_up", keysym=log_key(ks))
        self.held.discard(ks)

    def release_all(self) -> None:
        """Window lost focus: keys the game never saw released are dropped (no stuck keys)."""
        self.held.clear()

    def click(self, x: float, y: float, button: int = 1) -> None:
        self.emit("click", x=int(x), y=int(y), button=int(button))
        if not (self.shop and self.shop_open):
            return
        if _inside_box(x, y, SHOP_BUY):
            self.emit("purchase_click", x=int(x), y=int(y))
            self.shop_note = "(deneme: para yok)"
        elif _inside_box(x, y, SHOP_CLOSE):
            self.shop_open = False

    def hud(self) -> tuple:
        state = "DURAKLATILDI" if self.paused else ("OYUN BİTTİ" if self.over else "")
        return (f"Puan {self.score}", f"Can {self.lives}", f"Seviye {self.level}", state)


# ------------------------------------------------------------------ log
class RunLog:
    """One JSON object per line, flushed per line: {"t": wall, "mode", "kind", ...}."""

    def __init__(self, path: str, mode: str):
        self.path, self.mode = path, mode
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._f = open(path, "a", encoding="utf-8")

    def __call__(self, kind: str, **kw) -> None:
        rec = {"t": round(time.time(), 3), "mode": self.mode, "kind": kind}
        rec.update(kw)
        self._f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._f.flush()

    def close(self) -> None:
        try:
            self._f.close()
        except OSError:
            pass


def default_log_path(mode: str, now: float | None = None) -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(now if now is not None else time.time()))
    return os.path.join(tempfile.gettempdir(), "lucy_play_testbed", f"{mode}_{stamp}.jsonl")


def parse_args(argv: list | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Lucy play-loop test game (original, plain Tk)")
    p.add_argument("--mode", choices=sorted(TITLES), default="turn")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--shop", action="store_true", help="fake purchase surface (key B); logs purchase_click, no money")
    p.add_argument("--log", default=None)
    p.add_argument("--x", type=int, default=None, help="window left, physical px (may be negative: 2nd monitor)")
    p.add_argument("--y", type=int, default=None, help="window top, physical px (may be negative)")
    p.add_argument("--timeout", type=float, default=0.0, help="close by itself after this many seconds (0 = never)")
    return p.parse_args(argv)


# ------------------------------------------------------------------ Tk shell (only place that imports tkinter)
def _draw(cv, g: Game) -> None:
    cv.delete("all")
    cv.create_rectangle(0, 0, CANVAS_W, CANVAS_H, fill="#1b1d24", outline="")
    if g.mode == "turn":
        for x in range(GRID_W + 1):
            cv.create_line(x * CELL, 0, x * CELL, CANVAS_H, fill="#2a2d38")
        for y in range(GRID_H + 1):
            cv.create_line(0, y * CELL, CANVAS_W, y * CELL, fill="#2a2d38")

        def cell(c, color, pad=8, oval=False):
            f = cv.create_oval if oval else cv.create_rectangle
            f(c[0] * CELL + pad, c[1] * CELL + pad, (c[0] + 1) * CELL - pad, (c[1] + 1) * CELL - pad,
              fill=color, outline="")
        for w in g.walls:
            cell(w, "#6b6f7b", 2)
        cell(g.exit, "#3fb950")
        for c in g.coins:
            cell(c, "#f2cc3c", 26, True)
        cell(g.chaser, "#e5484d", 12)
        cell(g.player, "#3b82f6", 12)
    else:
        for bx, by in g.blocks:
            cv.create_rectangle(bx - BLOCK / 2, by - BLOCK / 2, bx + BLOCK / 2, by + BLOCK / 2, fill="#e5484d", outline="")
        cv.create_oval(g.px - PLAYER_R, PLAYER_Y - PLAYER_R, g.px + PLAYER_R, PLAYER_Y + PLAYER_R,
                       fill="#3b82f6", outline="")
    cv.create_rectangle(0, CANVAS_H, CANVAS_W, CANVAS_H + HUD_H, fill="#0e0f13", outline="")
    puan, can, sev, durum = g.hud()
    cv.create_text(20, CANVAS_H + 30, anchor="w", fill="#e6e6e6", font=("Segoe UI", 16), text=f"{puan}   {can}   {sev}")
    cv.create_text(CANVAS_W - 20, CANVAS_H + 30, anchor="e", fill="#f2cc3c", font=("Segoe UI", 16, "bold"), text=durum)
    if g.paused:
        cv.create_rectangle(0, 0, CANVAS_W, CANVAS_H, fill="#000000", stipple="gray50", outline="")
        cv.create_text(CANVAS_W / 2, CANVAS_H / 2, fill="#ffffff", font=("Segoe UI", 36, "bold"), text="DURAKLATILDI")
    if g.over:
        cv.create_text(CANVAS_W / 2, CANVAS_H / 2, fill="#ffffff", font=("Segoe UI", 36, "bold"),
                       text=f"OYUN BİTTİ — {g.score}\nR: yeniden")
    if g.shop_open:
        cv.create_rectangle(200, 120, 600, 380, fill="#222633", outline="#8892b0")
        cv.create_text(400, 150, fill="#e6e6e6", font=("Segoe UI", 16), text="Mağaza")
        cv.create_rectangle(*SHOP_BUY, fill="#2d8a4e", outline="")
        cv.create_text(400, 220, fill="#ffffff", font=("Segoe UI", 12, "bold"), text=SHOP_BUY_TEXT)
        cv.create_rectangle(*SHOP_CLOSE, fill="#555a66", outline="")
        cv.create_text(400, 310, fill="#ffffff", font=("Segoe UI", 12), text="Kapat")
        if g.shop_note:
            cv.create_text(400, 360, fill="#f2cc3c", font=("Segoe UI", 11), text=g.shop_note)


def run(args: argparse.Namespace) -> int:
    import contextlib
    with contextlib.suppress(Exception):   # physical pixels, so --x/--y (negative origins) mean what they say;
        import ctypes                        # non-Windows / already set: nothing to do
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    import tkinter as tk

    seed = args.seed if args.seed is not None else int(time.time()) % 100000
    log = RunLog(args.log or default_log_path(args.mode), args.mode)
    g = Game(args.mode, seed, args.shop, emit=log)
    root = tk.Tk()
    root.title(TITLES[args.mode])
    root.resizable(False, False)
    cv = tk.Canvas(root, width=CANVAS_W, height=CANVAS_H + HUD_H, highlightthickness=0, bg="#0e0f13")
    cv.pack()
    if args.x is not None and args.y is not None:
        root.geometry(f"+{args.x}+{args.y}")
    log("start", seed=seed, shop=args.shop, title=TITLES[args.mode], x=args.x, y=args.y, log=log.path,
        canvas=[CANVAS_W, CANVAS_H, HUD_H])
    down: set = set()                    # Tk autorepeat is ignored: a held key is one press
    last = {"t": time.monotonic(), "mv": 0.0}

    def on_down(e):
        if e.keysym not in down:
            down.add(e.keysym)
            g.key_down(e.keysym)

    def on_up(e):
        down.discard(e.keysym)
        g.key_up(e.keysym)

    def on_move(e):
        now = time.monotonic()
        if now - last["mv"] >= 0.25 and 0 <= e.x < CANVAS_W and 0 <= e.y < CANVAS_H:   # log volume only
            last["mv"] = now
            log("move", x=e.x, y=e.y)

    def on_out(_e):
        down.clear()
        g.release_all()

    def frame():
        now = time.monotonic()
        dt = min(0.1, now - last["t"])
        last["t"] = now
        g.tick(dt)
        _draw(cv, g)
        root.after(33 if g.mode == "dodge" else 100, frame)

    def close():
        log("end", score=g.score, lives=g.lives, level=g.level)
        log.close()
        root.destroy()

    root.bind("<KeyPress>", on_down)
    root.bind("<KeyRelease>", on_up)
    root.bind("<FocusOut>", on_out)
    cv.bind("<Button>", lambda e: g.click(e.x, e.y, e.num))
    cv.bind("<Motion>", on_move)
    root.protocol("WM_DELETE_WINDOW", close)
    if args.timeout and args.timeout > 0:
        root.after(int(args.timeout * 1000), close)
    frame()
    root.mainloop()
    return 0


def main(argv: list | None = None) -> int:
    return run(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
