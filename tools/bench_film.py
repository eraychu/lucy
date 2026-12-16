"""Bench films: see what Lucy's hands did, step by step, from a recorded bench take.

`python -m tools.computer_eval --run --set ... --monitor 2 --film` records the bench monitor (tools/lucy_video.py,
dxcam, 4 fps, wall clock per frame). Afterwards `make()` cuts the take per case:
  film_<ID>.mp4   the case's clip (real time)
  film_<ID>.png   a storyboard: the first and last frame, a frame right after every hand step, and the frames where
                  the screen changed most; each labelled "+12.3 s | <what the step sent>" from the hands trace.

  python tools/bench_film.py sheets RUN_DIR             # (re)build every case's clip + storyboard
  python tools/bench_film.py frame RUN_DIR U03 41.5 OUT.png   # one full-size frame, 41.5 s into case U03

Eray 12-16: "Sen Lucy'nin ... hangi adımları yaptığını tam olarak ekranda göremiyorsun ... ekran kaydı alıp o şekilde
denesen daha mantıklı olur."
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

THUMB_W = 420
MAX_FRAMES = 20
COLS = 5
FONT = "C:/Windows/Fonts/arial.ttf"


def _load_rows(run_dir: Path) -> list[dict]:
    p = run_dir.parent / f"{run_dir.name}.json"
    return json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else []


def _steps(run_dir: Path) -> list[tuple[float, str]]:
    """Every hand step with its wall time and what it sent, from the hands traces of the run."""
    out = []
    for f in sorted((run_dir / "logs").glob("hands_trace_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for i, st in enumerate(d.get("steps") or (), 1):
            if st.get("t"):
                out.append((float(st["t"]), f"el {i}: {st.get('note') or ('bitti' if not st.get('actions') else '')}"))
    return sorted(out)


def _pick(idx: list[int], frames: list[dict], steps: list[tuple[float, str]]) -> list[int]:
    if not idx:
        return []
    want = {idx[0], idx[-1]}
    times = [frames[i]["wall"] for i in idx]
    for t, _ in steps:                                  # the screen right after each step
        if times[0] <= t <= times[-1] + 1:
            j = next((k for k, w in enumerate(times) if w >= t + 0.4), len(idx) - 1)
            want.add(idx[j])
    moving = sorted(idx, key=lambda i: frames[i].get("gmotion", 0), reverse=True)[:8]
    want.update(i for i in moving if frames[i].get("gmotion", 0) > 0.3)
    pick = sorted(want)
    if len(pick) > MAX_FRAMES:                          # keep the ends, thin the middle evenly
        mid = pick[1:-1]
        keep = [mid[round(k * (len(mid) - 1) / (MAX_FRAMES - 3))] for k in range(MAX_FRAMES - 2)]
        pick = sorted({pick[0], pick[-1], *keep})
    return pick


def _label(t: float, t0: float, steps: list[tuple[float, str]]) -> str:
    last = [s for w, s in steps if t0 <= w <= t]
    return f"+{t - t0:5.1f} s" + (f" | {last[-1]}" if last else "")


def _sheet(thumbs: list[tuple[np.ndarray, str]], title: str, out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    try:
        font, big = ImageFont.truetype(FONT, 14), ImageFont.truetype(FONT, 20)
    except OSError:
        font = big = ImageFont.load_default()
    h0 = thumbs[0][0].shape[0]
    band = 54
    rows = (len(thumbs) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * (THUMB_W + 6) + 6, 36 + rows * (h0 + band + 6)), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    d.text((8, 8), title, fill=(255, 255, 255), font=big)
    for k, (img, text) in enumerate(thumbs):
        x = 6 + (k % COLS) * (THUMB_W + 6)
        y = 36 + (k // COLS) * (h0 + band + 6)
        lines, line = [], ""
        for word in text.split():
            if len(line) + len(word) > 58:
                lines.append(line)
                line = ""
            line = f"{line} {word}".strip()
        lines.append(line)
        for n, ln in enumerate(lines[:3]):
            d.text((x + 2, y + 2 + n * 17), ln, fill=(250, 220, 120) if n == 0 else (220, 220, 220), font=font)
        sheet.paste(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), (x, y + band))
    sheet.save(out)


def make(run_dir: Path, rows: list[dict] | None = None) -> list[Path]:
    run_dir = Path(run_dir)
    meta_p, video_p = run_dir / "film.json", run_dir / "film.mp4"
    if not meta_p.exists() or not video_p.exists():
        return []
    frames = json.loads(meta_p.read_text(encoding="utf-8"))["frames"]
    rows = rows if rows is not None else _load_rows(run_dir)
    steps = _steps(run_dir)
    cases = [r for r in rows if r.get("t_ask") and r.get("t_end")]
    owner = []                                          # frame index -> case id (or None)
    for f in frames:
        owner.append(next((r["id"] for r in cases if r["t_ask"] - 1 <= f["wall"] <= r["t_end"]), None))
    per = {r["id"]: [i for i, o in enumerate(owner) if o == r["id"]] for r in cases}
    pick = {cid: set(_pick(idx, frames, [s for s in steps if frames[idx[0]]["wall"] - 1 <= s[0]]))
            for cid, idx in per.items() if idx}
    cap = cv2.VideoCapture(str(video_p))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 4)
    writers, thumbs, out = {}, {cid: [] for cid in per}, []
    i = 0
    while True:
        ok, img = cap.read()
        if not ok or i >= len(frames):
            break
        cid = owner[i]
        if cid:
            if cid not in writers:
                h, w = img.shape[:2]
                p = run_dir / f"film_{cid}.mp4"
                writers[cid] = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
                out.append(p)
            writers[cid].write(img)
            if i in pick.get(cid, ()):
                r = next(x for x in cases if x["id"] == cid)
                h, w = img.shape[:2]
                small = cv2.resize(img, (THUMB_W, int(h * THUMB_W / w)), interpolation=cv2.INTER_AREA)
                thumbs[cid].append((small, _label(frames[i]["wall"], r["t_ask"], steps)))
        i += 1
    cap.release()
    for wr in writers.values():
        wr.release()
    for r in cases:
        if thumbs.get(r["id"]):
            p = run_dir / f"film_{r['id']}.png"
            say = (r.get("steps") or [{}])[0].get("say", "")
            _sheet(thumbs[r["id"]], f"{r['id']} {r.get('status', '')} {r.get('secs', 0)} s - {say[:110]}", p)
            out.append(p)
    return out


def frame(run_dir: Path, cid: str, sec: float, out: Path) -> bool:
    run_dir = Path(run_dir)
    frames = json.loads((run_dir / "film.json").read_text(encoding="utf-8"))["frames"]
    r = next(x for x in _load_rows(run_dir) if x["id"] == cid)
    target = r["t_ask"] + sec
    i = min(range(len(frames)), key=lambda k: abs(frames[k]["wall"] - target))
    cap = cv2.VideoCapture(str(run_dir / "film.mp4"))
    cap.set(cv2.CAP_PROP_POS_FRAMES, i)
    ok, img = cap.read()
    cap.release()
    return bool(ok) and cv2.imwrite(str(out), img)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="bench films: per-case clips + storyboards")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheets")
    s.add_argument("run_dir")
    f = sub.add_parser("frame")
    f.add_argument("run_dir")
    f.add_argument("case")
    f.add_argument("sec", type=float)
    f.add_argument("out")
    a = ap.parse_args(argv)
    if a.cmd == "sheets":
        for p in make(Path(a.run_dir)):
            print(p)
        return 0
    return 0 if frame(Path(a.run_dir), a.case, a.sec, Path(a.out)) else 1


if __name__ == "__main__":
    sys.exit(main())
