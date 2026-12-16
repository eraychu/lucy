"""Lucy video kaydi (gelistirici araci): 3D gövdeyi dxcam (DXGI) ile kaydeder, hareketi analiz eder.

Lucy'nin penceresi GPU-composited layered pencere oldugu icin GDI yakalama onu göremez; dxcam görür.
Lucy'yi baslatmaz/durdurmaz.

Kullanim:
  python tools/lucy_video.py record OUT.mp4 --seconds N [--fps 30] [--follow] [--monitor K]
  python tools/lucy_video.py analyze OUT.json [--json] [--log FILE [--log-from OFFSET]]
  python tools/lucy_video.py sheet OUT.mp4 SHEET.png [--n 12]
Cikis kodu 2: Lucy penceresi bulunamadi.
"""
import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

import cv2
import numpy as np

MAX_W = 960
MARGIN = 60
WS_EX_LAYERED = 0x80000
GWL_EXSTYLE = -20

user32 = ctypes.WinDLL("user32", use_last_error=True)   # private: no argtypes/restype on the process-wide windll
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except (OSError, AttributeError):
    try:
        user32.SetProcessDPIAware()
    except (OSError, AttributeError):
        pass

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.GetWindowLongW.restype = ctypes.c_long


def _lucy_pids() -> set:
    """run_jarvis3d.py calistiran python surecleri (bulunamazsa bos küme)."""
    cmd = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*run_jarvis3d*' "
           "-and $_.Name -like 'python*' } | ForEach-Object { $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                             text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {int(x) for x in out.split() if x.isdigit()}


def _qt_layered_windows() -> list:
    """[(hwnd, pid, (l,t,r,b))] görünür, Qt sinifli, layered ust düzey pencereler."""
    found = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        if "Qt" not in buf.value:
            return True
        if not user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_LAYERED:
            return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left < 20 or r.bottom - r.top < 20:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append((hwnd, pid.value, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def find_lucy_hwnd():
    wins = _qt_layered_windows()
    if not wins:
        return None
    pids = _lucy_pids()
    mine = [w for w in wins if w[1] in pids] if pids else []
    pool = mine or wins
    return max(pool, key=lambda w: (w[2][2] - w[2][0]) * (w[2][3] - w[2][1]))[0]


def window_rect(hwnd):
    if not hwnd or not user32.IsWindow(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


class Monitors:
    """dxcam cikislari + sanal masaüstü dikdörtgenleri."""

    def __init__(self, dxcam):
        self.dxcam = dxcam
        self.cams = {}
        self.rects = []
        i = 0
        while True:
            try:
                cam = dxcam.create(output_idx=i, output_color="BGR")
            except Exception:  # noqa: BLE001 — dxcam raises untyped errors past the last output; end of enumeration
                cam = None
            if cam is None:
                break
            d = cam._output.desc.DesktopCoordinates
            self.cams[i] = cam
            self.rects.append((d.left, d.top, d.right, d.bottom))
            i += 1
        if not self.cams:
            raise RuntimeError("no dxcam outputs")

    def index_at(self, x, y) -> int:
        best, bd = 0, None
        for i, (l, t, r, b) in enumerate(self.rects):
            dx = max(l - x, 0, x - r + 1)
            dy = max(t - y, 0, y - b + 1)
            d = dx * dx + dy * dy
            if bd is None or d < bd:
                best, bd = i, d
        return best

    def grab(self, i):
        return self.cams[i].grab()

    def close(self):
        for c in self.cams.values():
            try:
                c.release()
            except Exception as exc:  # noqa: BLE001 — best-effort release of a capture handle at exit
                print(f"dxcam release failed: {exc!r}", file=sys.stderr)


def _small_gray(img, size=(64, 64)):
    if img is None or img.size == 0:
        return None
    return cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA).astype(np.int16)


def _mad(a, b) -> float:
    if a is None or b is None:
        return 0.0
    return float(np.abs(a - b).mean())


def _crop_padded(frame, mon_rect, box):
    """box (virtüel koordinat l,t,r,b) -> sabit boyutlu kirpim; monitör disi siyah."""
    bw, bh = box[2] - box[0], box[3] - box[1]
    out = np.zeros((bh, bw, 3), np.uint8)
    ml, mt = mon_rect[0], mon_rect[1]
    fh, fw = frame.shape[:2]
    x0, y0 = max(box[0], ml), max(box[1], mt)
    x1, y1 = min(box[2], ml + fw), min(box[3], mt + fh)
    if x1 > x0 and y1 > y0:
        out[y0 - box[1]:y1 - box[1], x0 - box[0]:x1 - box[0]] = frame[y0 - mt:y1 - mt, x0 - ml:x1 - ml]
    return out


def cmd_record(a) -> int:
    import dxcam
    hwnd = None
    if a.at and a.monitor is None and not a.follow:
        a.monitor = -1                                  # resolved below, once the outputs are open
    if a.monitor is None or a.follow:
        hwnd = find_lucy_hwnd()
        if hwnd is None and a.monitor is None:
            print("Lucy window not found (visible Qt layered window). Is run_jarvis3d.py running?")
            return 2
        if hwnd is None and a.follow:
            print("Lucy window not found; --follow needs it.")
            return 2
    mons = Monitors(dxcam)
    rect0 = window_rect(hwnd)
    if a.monitor == -1:
        x, y = (int(v) for v in a.at.split(","))
        a.monitor = mons.index_at(x, y)
    if a.monitor is not None:
        mon = a.monitor
        if mon not in mons.cams:
            print(f"monitor {mon} not available (0..{len(mons.cams) - 1})")
            mons.close()
            return 2
    else:
        mon = mons.index_at((rect0[0] + rect0[2]) // 2, (rect0[1] + rect0[3]) // 2)
    fixed_box = None
    if a.follow:
        bw = rect0[2] - rect0[0] + 2 * MARGIN
        bh = rect0[3] - rect0[1] + 2 * MARGIN
        bw, bh = bw - bw % 2, bh - bh % 2
        fixed_box = (bw, bh)
        scale = min(1.0, MAX_W / bw)
        out_size = (int(bw * scale) & ~1, int(bh * scale) & ~1)
    else:
        l, t, r, b = mons.rects[mon]
        scale = min(1.0, MAX_W / (r - l))
        out_size = (int((r - l) * scale) & ~1, int((b - t) * scale) & ~1)
    vw = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), a.fps, out_size)
    if not vw.isOpened():
        print("cannot open VideoWriter")
        mons.close()
        return 1
    frames, last_frame, last_rect = [], {}, rect0
    prev_win, prev_all = None, None
    period = 1.0 / a.fps
    t_start = time.perf_counter()
    next_t = t_start
    try:
        while True:
            now = time.perf_counter()
            if now - t_start >= a.seconds:
                break
            if a.stop_file and len(frames) % max(a.fps, 1) == 0 and os.path.exists(a.stop_file):
                break                                   # bench films: the caller ends the take cleanly
            if now < next_t:
                time.sleep(min(next_t - now, 0.005))
                continue
            next_t += period
            if next_t < now - 0.25:
                next_t = now
            rect = window_rect(hwnd) if hwnd else None
            if rect:
                last_rect = rect
            cur = rect or last_rect
            if a.follow and cur:
                mon = mons.index_at((cur[0] + cur[2]) // 2, (cur[1] + cur[3]) // 2)
            f = mons.grab(mon)
            if f is None:
                f = last_frame.get(mon)
            if f is None:
                continue
            last_frame[mon] = f
            mr = mons.rects[mon]
            win_crop = None
            if cur:
                win_crop = _crop_padded(f, mr, (cur[0], cur[1], cur[2], cur[3])) if cur[2] > cur[0] else None
            if a.follow:
                cx, cy = (cur[0] + cur[2]) // 2, (cur[1] + cur[3]) // 2
                box = (cx - fixed_box[0] // 2, cy - fixed_box[1] // 2,
                       cx - fixed_box[0] // 2 + fixed_box[0], cy - fixed_box[1] // 2 + fixed_box[1])
                img = _crop_padded(f, mr, box)
            else:
                img = f
            if img.shape[1] != out_size[0] or img.shape[0] != out_size[1]:
                img = cv2.resize(img, out_size, interpolation=cv2.INTER_AREA)
            vw.write(img)
            sw, sa = _small_gray(win_crop), _small_gray(img)
            frames.append({
                "t": time.perf_counter(),
                "wall": time.time(),
                "rect": list(cur) if cur else None,
                "found": bool(rect),
                "mon": mon,
                "motion": round(_mad(sw, prev_win), 3),
                "gmotion": round(_mad(sa, prev_all), 3),
            })
            prev_win, prev_all = sw, sa
    finally:
        vw.release()
        mons.close()
    meta = {"fps": a.fps, "follow": a.follow, "monitor_rects": mons.rects, "frames": frames}
    with open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    print(f"recorded {len(frames)} frames -> {a.out} (+ .json)")
    return 0


def _segments(mask, times, min_len):
    """True ardisik bolumleri [(t0,t1)], süresi >= min_len."""
    segs, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        if (not m or i == len(mask) - 1) and start is not None:
            end = i if not m else i
            if times[end] - times[start] >= min_len:
                segs.append((times[start], times[end]))
            start = None
    return segs


def _fmt(segs):
    if not segs:
        return "none"
    return ", ".join(f"{s:.1f}-{e:.1f}s" for s, e in segs[:6]) + (f" (+{len(segs) - 6})" if len(segs) > 6 else "")


LOG_TS_RE = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)\]")
MANEUVER_RE = re.compile(r"\[walk\] maneuver(?P<rest>.*)", re.I)
MANEUVER_END = ("end", "land", "landed", "done")
MANEUVER_START = ("start", "begin", "takeoff", "jump")


def parse_maneuvers(lines, pad: float = 0.15):
    """Airborne windows [(wall0, wall1)] from `[walk] maneuver ... start|end` log lines (wall-clock stamped).
    An unmatched start is closed at the last stamp seen; windows are padded by `pad` seconds."""
    wins, open_t, last = [], None, None
    for ln in lines:
        m = LOG_TS_RE.match(ln)
        if not m:
            continue
        try:
            ts = time.mktime(time.strptime(m.group(1)[:19], "%Y-%m-%d %H:%M:%S")) + (
                float("0" + m.group(1)[19:]) if len(m.group(1)) > 19 else 0.0)
        except ValueError:
            continue
        last = ts
        mm = MANEUVER_RE.search(ln)
        if not mm:
            continue
        words = re.findall(r"[a-z]+", mm.group("rest").lower())
        if any(w in MANEUVER_END for w in words):
            if open_t is not None:
                wins.append((open_t - pad, ts + pad))
                open_t = None
        elif any(w in MANEUVER_START for w in words) and open_t is None:
            open_t = ts
    if open_t is not None and last is not None:
        wins.append((open_t - pad, last + pad))
    return wins


def analyze_meta(meta: dict, airborne=None) -> dict:
    """Pure metrics for one recording. `airborne` = wall-clock windows masked out of the jump/teleport count.
    `valid` is False when the frame-time p95 exceeds 2x the frame period (the run is unusable for judging)."""
    fr = meta["frames"]
    out = {"frames": len(fr), "valid": False, "reason": ""}
    if len(fr) < 3:
        out["reason"] = "too few frames"
        return out
    t = np.array([f["t"] for f in fr]) - fr[0]["t"]
    dt = np.diff(t)
    period = 1.0 / max(meta.get("fps") or 30, 1)
    p95 = float(np.percentile(dt, 95))
    out.update(duration=float(t[-1]), frame_p95_ms=p95 * 1000, frame_max_ms=float(dt.max()) * 1000,
               fps=(len(fr) - 1) / max(float(t[-1]), 1e-9))
    out["valid"] = p95 <= 2 * period
    if not out["valid"]:
        out["reason"] = f"frame-time p95 {p95 * 1000:.1f}ms > 2x period {period * 2000:.1f}ms"
    rects = [f["rect"] for f in fr]
    if any(r is None for r in rects):
        out["window_metrics"] = False
        return out
    out["window_metrics"] = True
    c = np.array([((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for r in rects])
    step = np.hypot(*np.diff(c, axis=0).T)
    walls = [f.get("wall") for f in fr][1:]
    air = np.zeros(len(step), bool)
    if airborne and all(w is not None for w in walls):
        for i, w in enumerate(walls):
            air[i] = any(a <= w <= b for a, b in airborne)
    out["airborne_frames"] = int(air.sum())
    ground = step[~air]
    moving = ground[ground > 0.5]
    med = float(np.median(moving)) if moving.size else 0.0
    tt = t[1:]
    tele = [int(i) for i in np.where((step > 3 * med) & (step > 40) & ~air)[0]] if med > 0 else []
    out.update(path_px=float(step.sum()), max_jump_px=float(ground.max()) if ground.size else 0.0,
               median_step_px=med, teleports=len(tele), teleport_at=[round(float(tt[i]), 2) for i in tele[:6]])
    mons = [f["mon"] for f in fr]
    out["monitor_changes"] = sum(1 for i in range(1, len(mons)) if mons[i] != mons[i - 1])
    return out


def cmd_analyze(a) -> int:
    if getattr(a, "json_out", False):
        with open(a.json, encoding="utf-8") as fh:
            meta = json.load(fh)
        air = None
        if a.log:
            try:
                with open(a.log, "rb") as lf:
                    lf.seek(a.log_from or 0)
                    air = parse_maneuvers(lf.read().decode("utf-8", "replace").splitlines())
            except OSError:
                air = None
        print(json.dumps(analyze_meta(meta, air)))
        return 0
    with open(a.json, encoding="utf-8") as fh:
        meta = json.load(fh)
    fr = meta["frames"]
    if len(fr) < 3:
        print("too few frames")
        return 1
    t = np.array([f["t"] for f in fr]) - fr[0]["t"]
    dt = np.diff(t)
    dur = float(t[-1])
    print(f"frames {len(fr)}  duration {dur:.2f}s  fps {(len(fr) - 1) / max(dur, 1e-9):.1f} (target {meta['fps']})")
    print(f"frame-time mean {dt.mean() * 1000:.1f}ms  p95 {np.percentile(dt, 95) * 1000:.1f}ms  max {dt.max() * 1000:.1f}ms")
    rects = [f["rect"] for f in fr]
    if any(r is None for r in rects):
        print("no window rects recorded (monitor-only mode); window metrics skipped")
        gm = np.array([f["gmotion"] for f in fr])
        print(f"no-motion segments (frame diff < 0.05): {_fmt(_segments(gm[1:] < 0.05, t[1:], 0.5))}")
        return 0
    c = np.array([((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for r in rects])
    step = np.hypot(*np.diff(c, axis=0).T)
    med = float(np.median(step[step > 0.5])) if (step > 0.5).any() else 0.0
    print(f"window centre path {step.sum():.0f}px  max jump {step.max():.0f}px  median moving step {med:.1f}px")
    moved = step > 0.5
    motion = np.array([f["motion"] for f in fr])[1:]
    gm = np.array([f["gmotion"] for f in fr])[1:]
    tt = t[1:]
    thr = 0.15
    print(f"sliding/frozen body (window moved, in-window motion < {thr}): {_fmt(_segments(moved & (motion < thr), tt, 0.3))}")
    print(f"no motion at all (window still, frame diff < 0.05): {_fmt(_segments(~moved & (gm < 0.05), tt, 0.5))}")
    tele = np.where(step > 3 * med)[0] if med > 0 else np.array([], int)
    tele = [int(i) for i in tele if step[i] > 40]
    print(f"teleports (jump > 3x median, >40px): {len(tele)}"
          + (" at " + ", ".join(f"{tt[i]:.1f}s({step[i]:.0f}px)" for i in tele[:6]) if tele else ""))
    mons = [f["mon"] for f in fr]
    ch = [(round(float(t[i]), 1), mons[i - 1], mons[i]) for i in range(1, len(mons)) if mons[i] != mons[i - 1]]
    print(f"monitor changes: {len(ch)}" + (" " + ", ".join(f"{s}s {x}->{y}" for s, x, y in ch[:6]) if ch else ""))
    lost = sum(1 for f in fr if not f["found"])
    if lost:
        print(f"window not found in {lost} frames")
    return 0


def cmd_sheet(a) -> int:
    cap = cv2.VideoCapture(a.video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total < 1:
        print("cannot read video")
        return 1
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    times = None
    jp = os.path.splitext(a.video)[0] + ".json"
    if os.path.exists(jp):
        with open(jp, encoding="utf-8") as fh:
            fr = json.load(fh)["frames"]
        if len(fr) == total:
            times = [f["t"] - fr[0]["t"] for f in fr]
    n = max(1, min(a.n, total))
    idxs = sorted({int(round(i * (total - 1) / max(n - 1, 1))) for i in range(n)})
    cols = min(4, len(idxs)) if len(idxs) > 1 else 1
    rows = (len(idxs) + cols - 1) // cols
    cw = 1600 // cols
    tiles = []
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, img = cap.read()
        if not ok:
            continue
        h = int(img.shape[0] * cw / img.shape[1])
        img = cv2.resize(img, (cw, h), interpolation=cv2.INTER_AREA)
        ts = times[i] if times else i / fps
        cv2.putText(img, f"{ts:.2f}s #{i}", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
        cv2.putText(img, f"{ts:.2f}s #{i}", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)
        tiles.append(img)
    cap.release()
    if not tiles:
        print("no frames read")
        return 1
    th = max(t.shape[0] for t in tiles)
    sheet = np.zeros((th * rows, cw * cols, 3), np.uint8)
    for k, tile in enumerate(tiles):
        r, c = divmod(k, cols)
        sheet[r * th:r * th + tile.shape[0], c * cw:c * cw + cw] = tile
    cv2.imwrite(a.sheet, sheet)
    print(f"sheet {sheet.shape[1]}x{sheet.shape[0]} with {len(tiles)} frames -> {a.sheet}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Lucy video recorder/analyzer (dxcam)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("out")
    r.add_argument("--seconds", type=float, required=True)
    r.add_argument("--fps", type=int, default=30)
    r.add_argument("--follow", action="store_true")
    r.add_argument("--monitor", type=int, default=None, help="dxcam output index (no Lucy window needed)")
    r.add_argument("--at", default="", help="X,Y desktop point: record the monitor that holds it (bench films)")
    r.add_argument("--stop-file", default="", help="end the take when this file appears (bench films)")
    an = sub.add_parser("analyze")
    an.add_argument("json")
    an.add_argument("--json", dest="json_out", action="store_true", help="machine-readable metrics")
    an.add_argument("--log", help="system.log for the airborne mask ([walk] maneuver lines)")
    an.add_argument("--log-from", type=int, default=0, help="byte offset where the clip started in --log")
    s = sub.add_parser("sheet")
    s.add_argument("video")
    s.add_argument("sheet")
    s.add_argument("--n", type=int, default=12)
    a = p.parse_args()
    return {"record": cmd_record, "analyze": cmd_analyze, "sheet": cmd_sheet}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
