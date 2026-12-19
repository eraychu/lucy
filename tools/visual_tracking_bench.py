"""Offline visual-tracking benchmark: synthetic RGB frames, no OS screen/input."""
import time
from dataclasses import dataclass
import cv2
import numpy as np

W, H = 320, 180
RADIUS = 8
CYAN = (0, 255, 255)
MAGENTA = (255, 0, 255)
GRAY = (128, 128, 128)
BG = (20, 20, 20)
OCC = (85, 65, 16, 50)  # x, y, w, h
TRACK_RADIUS = 54.0


@dataclass
class Observation:
    x: float
    y: float
    confidence: float
    timestamp: float
    epoch: int


def scene(elapsed):
    """Return (RGB frame, ground-truth target center, epoch). Truth stays in harness."""
    epoch = 0 if elapsed < 2.0 else 1
    t = elapsed if epoch == 0 else elapsed - 2.0
    if epoch == 0:
        tx, ty = 40 + 50 * t, 90
        dx, dy = 280 - 60 * t, 145
        ox, oy = 70, 30 + 100 * t  # magenta disk crosses target at ~0.6 s
    else:
        tx, ty = 280 - 50 * t, 90
        dx, dy = 40 + 70 * t, 145
        ox, oy = 240, 160 - 100 * t
    frame = np.full((H, W, 3), BG, dtype=np.uint8)  # RGB order
    cv2.circle(frame, (round(tx), round(ty)), RADIUS, CYAN, -1)
    cv2.circle(frame, (round(dx), round(dy)), RADIUS, CYAN, -1)
    cv2.circle(frame, (round(ox), round(oy)), RADIUS, MAGENTA, -1)
    x, y, w, h = OCC
    cv2.rectangle(frame, (x, y), (x + w - 1, y + h - 1), GRAY, -1)  # drawn last
    return frame, (float(tx), float(ty)), epoch


class Tracker:
    """Color-component tracker seeded by pixel click; returns None on doubt/staleness."""
    def __init__(self):
        self.epoch = None
        self.rgb = None
        self.seed_area = None
        self.last = None
        self.vel = (0.0, 0.0)
        self.last_ts = None
        self.last_obs_ts = None

    def seed(self, frame, x, y, epoch, timestamp):
        h, w = frame.shape[:2]
        xi, yi = int(round(x)), int(round(y))
        if not (0 <= xi < w and 0 <= yi < h):
            return False
        self.rgb = frame[yi, xi].copy()
        self.epoch = epoch
        self.seed_area = None
        self.last = (float(x), float(y))
        self.vel = (0.0, 0.0)
        self.last_ts = float(timestamp)
        self.last_obs_ts = float(timestamp)
        return True

    def update(self, frame, timestamp, epoch):
        if self.epoch is None or epoch != self.epoch or timestamp <= self.last_ts:
            return None  # changed epoch or stale/out-of-order timestamp
        self.last_ts = float(timestamp)
        if frame.shape[:2] != (H, W):
            return None
        lo = np.clip(self.rgb.astype(np.int16) - 24, 0, 255).astype(np.uint8)
        hi = np.clip(self.rgb.astype(np.int16) + 24, 0, 255).astype(np.uint8)
        mask = cv2.inRange(frame, lo, hi)
        n, _, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
        dt = max(timestamp - self.last_obs_ts, 1e-6)
        px = self.last[0] + self.vel[0] * dt
        py = self.last[1] + self.vel[1] * dt
        cands = []
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            if area < 50 or area > 600:
                continue
            cx, cy = float(cents[i][0]), float(cents[i][1])
            dist = float(np.hypot(cx - px, cy - py))
            if dist <= TRACK_RADIUS:
                cands.append((dist, cx, cy, area))
        if len(cands) != 1:
            return None  # absent or ambiguous
        dist, cx, cy, area = cands[0]
        if self.seed_area is None:
            self.seed_area = area
        area_score = max(0.0, 1.0 - abs(area - self.seed_area) / max(self.seed_area, 1))
        dist_score = max(0.0, 1.0 - dist / TRACK_RADIUS)
        confidence = 0.5 * area_score + 0.5 * dist_score
        if dt >= 0.01:
            nx = (cx - self.last[0]) / dt
            ny = (cy - self.last[1]) / dt
            self.vel = (0.6 * nx + 0.4 * self.vel[0], 0.6 * ny + 0.4 * self.vel[1])
        self.last = (cx, cy)
        self.last_obs_ts = float(timestamp)
        return Observation(cx, cy, confidence, float(timestamp), epoch)


class VirtualPointer:
    """Accepts fresh, confident observations until explicitly revoked."""
    def __init__(self, min_confidence=0.55, max_age=0.25):
        self.min_confidence = min_confidence
        self.max_age = max_age
        self.revoked = False
        self.pos = None
        self.last_ts = None
        self.accepted = 0

    def apply(self, obs, now, epoch):
        if self.revoked or obs is None or obs.epoch != epoch or obs.confidence < self.min_confidence:
            return False
        age = now - obs.timestamp
        if age < 0 or age > self.max_age:
            return False
        if self.last_ts is not None and obs.timestamp <= self.last_ts:
            return False
        self.pos = (obs.x, obs.y)
        self.last_ts = obs.timestamp
        self.accepted += 1
        return True

    def revoke(self):
        self.revoked = True
        self.pos = None


def percentile(values, q):
    return float(np.percentile(values, q)) if values else float("nan")


def run_rate(rate):
    tracker = Tracker()
    pointer = VirtualPointer()
    duration = 4.0
    errors, computes, samples = [], [], 0
    observations = 0
    pointer_after_revoke = 0
    epoch_seen = None
    epoch_refused = 0
    reseeds = 0
    last_frame = last_truth = None
    last_ts = last_epoch = None
    pointer_last_obs = None
    start = time.perf_counter()
    cpu0 = time.process_time()
    i = 0
    while True:
        target = start + i / rate
        if target >= start + duration:
            break
        delay = target - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        now = time.perf_counter()
        elapsed = now - start
        frame, truth, epoch = scene(elapsed)
        samples += 1
        if epoch != epoch_seen:
            if pointer_last_obs is not None:
                if pointer.apply(pointer_last_obs[0], now, epoch):
                    raise AssertionError("pointer accepted an observation from the previous epoch")
                pointer.pos = None
            if tracker.epoch is not None:
                if tracker.update(frame, now, epoch) is None:
                    epoch_refused += 1
            # Seed from the clicked pixel RGB at this epoch start.
            tracker.seed(frame, truth[0], truth[1], epoch, now - 1e-6)
            reseeds += 1
            epoch_seen = epoch
        t0 = time.perf_counter()
        obs = tracker.update(frame, now, epoch)
        computes.append((time.perf_counter() - t0) * 1000.0)
        if obs is not None:
            observations += 1
            errors.append(float(np.hypot(obs.x - truth[0], obs.y - truth[1])))
            pointer_last_obs = (obs, now, epoch)
            moved = pointer.apply(*pointer_last_obs)
            if pointer.revoked and moved:
                pointer_after_revoke += 1
        if elapsed >= 2.5 and not pointer.revoked:
            pointer.revoke()
            # Explicit revocation check: even a fresh confident obs is refused.
            if pointer_last_obs is not None and pointer.apply(*pointer_last_obs):
                raise AssertionError("pointer accepted after revoke")
            if pointer.pos is not None:
                raise AssertionError("pointer kept position after revoke")
        last_frame, last_truth, last_ts, last_epoch = frame, truth, now, epoch
        i += 1
    remaining = start + duration - time.perf_counter()
    if remaining > 0:
        time.sleep(remaining)
    wall = time.perf_counter() - start
    cpu = time.process_time() - cpu0
    # Post-run timestamp and epoch guards, then reseed recovery.
    stale = tracker.update(last_frame, last_ts, last_epoch) is None
    out_of_order = tracker.update(last_frame, last_ts - 0.01, last_epoch) is None
    changed_epoch = tracker.update(last_frame, last_ts + 0.01, last_epoch + 1) is None
    reseeded_ok = tracker.seed(last_frame, last_truth[0], last_truth[1], last_epoch + 1,
                               last_ts + 0.02) and tracker.update(
                                   last_frame, last_ts + 0.03, last_epoch + 1) is not None
    amb_frame = np.full((H, W, 3), BG, dtype=np.uint8)
    cv2.circle(amb_frame, (100, 90), RADIUS, CYAN, -1)
    cv2.circle(amb_frame, (120, 90), RADIUS, CYAN, -1)
    amb_trk = Tracker()
    amb_trk.seed(amb_frame, 100, 90, 0, 0.0)
    ambiguous = amb_trk.update(amb_frame, 0.1, 0) is None
    absent = amb_trk.update(np.full((H, W, 3), BG, dtype=np.uint8), 0.2, 0) is None
    pointer_revoked = pointer.accepted > 0 and pointer.revoked and pointer_after_revoke == 0 and pointer.pos is None
    return {
        "rate": rate, "hz": samples / wall, "samples": samples,
        "coverage": observations / samples if samples else 0.0,
        "p50_err": percentile(errors, 50), "p95_err": percentile(errors, 95),
        "p50_ms": percentile(computes, 50), "p95_ms": percentile(computes, 95),
        "cpu_s": cpu, "cpu_pct": 100.0 * cpu / wall if wall else 0.0,
        "stale": stale, "ooo": out_of_order, "epoch_guard": changed_epoch,
        "epoch_refused": epoch_refused, "reseeds": reseeds, "reseed_ok": reseeded_ok,
        "pointer_ok": pointer_revoked, "pointer_accepts": pointer.accepted,
        "ambiguous": ambiguous, "absent": absent,
    }


def main():
    rows = [run_rate(r) for r in (1, 10, 20, 30, 60)]
    print("rate(Hz) achieved samples coverage p50_px p95_px p50_ms p95_ms cpu_s cpu%")
    for r in rows:
        print(f"{r['rate']:>8} {r['hz']:>8.2f} {r['samples']:>7} {r['coverage']:>8.2%} "
              f"{r['p50_err']:>6.2f} {r['p95_err']:>6.2f} {r['p50_ms']:>6.2f} "
              f"{r['p95_ms']:>6.2f} {r['cpu_s']:>5.3f} {r['cpu_pct']:>5.1f}")
    checks = all(r["stale"] and r["ooo"] and r["epoch_guard"] and r["reseed_ok"]
                 and r["pointer_ok"] and r["epoch_refused"] == 1
                 and r["ambiguous"] and r["absent"] for r in rows)
    print("guards:",
          "OK" if checks else "FAIL",
          f"stale={all(r['stale'] for r in rows)}",
          f"out_of_order={all(r['ooo'] for r in rows)}",
          f"changed_epoch_refused={all(r['epoch_refused'] == 1 for r in rows)}",
          f"reseed_ok={all(r['reseed_ok'] for r in rows)}",
          f"pointer_revoked={all(r['pointer_ok'] for r in rows)}",
          f"ambiguous_none={all(r['ambiguous'] for r in rows)}",
          f"absent_none={all(r['absent'] for r in rows)}")
    return 0 if checks else 1


if __name__ == "__main__":
    raise SystemExit(main())
