"""Frame budget (frontend/js/frameBudget.js): the pure policy behind the body's draw rate. Run through node (ES module).
Full rate while she is busy or just was; a low rate only after a quiet hold; dt clamped; a slow settle still counts as
moving; avatar.js wires it (wake on messages / shell calls / pointer) and the probes can opt out."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS: list[str] = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(name)


JS = """
import { minFrameGapMs, targetFps, nextDelayMs, clampDt, changedFast, IDLE_FPS, HOLD_MS } from %r;
const t = (name, cond) => console.log((cond ? 'ok ' : 'FAIL ') + name);
const near = (a, b, e = 1e-9) => Math.abs(a - b) <= e;
t('busy -> every vsync', minFrameGapMs({ active: true, sinceActiveMs: 99999 }) === 0);
t('just active -> every vsync', minFrameGapMs({ active: false, sinceActiveMs: 10 }) === 0);
t('inside the hold -> every vsync', minFrameGapMs({ active: false, sinceActiveMs: HOLD_MS - 1 }) === 0);
t('quiet past the hold -> idle gap', near(minFrameGapMs({ active: false, sinceActiveMs: HOLD_MS + 1 }), 1000 / IDLE_FPS));
t('idle rate is 20..30 fps', IDLE_FPS >= 20 && IDLE_FPS <= 30);
t('hold is at least 2 s (spring bones / poke settle)', HOLD_MS >= 2000);
t('custom idle fps honoured', near(minFrameGapMs({ active: false, sinceActiveMs: 1e6, idleFps: 20 }), 50));
t('garbage fps falls back', near(minFrameGapMs({ active: false, sinceActiveMs: 1e6, idleFps: -3 }), 1000 / IDLE_FPS));
t('unknown elapsed time never throttles', minFrameGapMs({ active: false, sinceActiveMs: NaN }) === 0);
t('targetFps busy is unbounded', targetFps({ active: true, sinceActiveMs: 0 }) === Infinity);
t('targetFps idle', near(targetFps({ active: false, sinceActiveMs: 1e6 }), IDLE_FPS));
t('delay: gap spent -> 0', nextDelayMs(33.3, 40) === 0);
t('delay: no gap -> 0', nextDelayMs(0, 5) === 0);
t('delay: subtracts the frame cost and the vsync slack', near(nextDelayMs(33.3, 5, 4), 24.3));
t('delay: never negative / NaN safe', nextDelayMs(33.3, NaN, 4) >= 0 && nextDelayMs(NaN, 1) === 0);
t('dt clamp', clampDt(0.2) === 0.05 && near(clampDt(0.033), 0.033));
t('dt NaN / negative -> 0', clampDt(NaN) === 0 && clampDt(-1) === 0);
t('a 30 fps step is below the clamp (physics stays stable)', clampDt(1 / IDLE_FPS * 1.5) < 0.05 + 1e-12);
t('first sample is not a change', changedFast(null, [1, 2], 0.033) === false);
t('identical samples are not a change', changedFast([1, 2], [1, 2], 0.033) === false);
t('fast change counts', changedFast([0, 0], [0.01, 0], 0.033) === true);
t('slow settle below eps/s does not count', changedFast([0, 0], [0.0004, 0], 0.033) === false);
t('same delta over a long dt is slow', changedFast([0], [0.01], 1.0) === false);
t('mismatched shapes are ignored', changedFast([1], [1, 2], 0.033) === false);
t('NaN entries are skipped', changedFast([NaN, 0], [1, 0], 0.033) === false);
""" % (ROOT.joinpath("frontend", "js", "frameBudget.js").as_uri(),)


def test_policy():
    node = shutil.which("node")
    if not node:
        check("node is available for the frame budget test", False, "node not found")
        return
    res = subprocess.run([node, "--input-type=module", "-e", JS], capture_output=True, text=True, timeout=60,
                         encoding="utf-8")
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    check("frame budget script ran", res.returncode == 0 and lines, res.stderr[:400])
    for ln in lines:
        check("policy: " + ln[3:].strip(), ln.startswith("ok "))


def test_wiring():
    src = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("avatar imports the policy", "from './frameBudget.js'" in src)
    check("the loop schedules through the budget, not a bare rAF in tick",
          "function tick() {" in src and "scheduleNext(t0)" in src and "function drawFrame()" in src)
    check("a failing frame still schedules the next one", "try { drawFrame(); } finally { scheduleNext(t0); }" in src)
    check("messages / shell calls / pointer wake the loop",
          "WAKE_TYPES.has(d.type)) markActive()" in src and "host[name] = function" in src
          and "addEventListener('pointermove', markActive" in src)
    check("probes can opt out (virtual clock)", "__lucyFullRate" in src
          and "__lucyFullRate = true" in (ROOT / "tools" / "avatar_page_probe.py").read_text(encoding="utf-8"))
    check("busy bodies stay at full rate (walk / clip / held / speaking / gaze)",
          all(s in src for s in ("input.state !== 'idle'", "walkDir || walkLoading", "movement.isExternalPlaying",
                                 "physicsStates.isHeld", "gaze.cursor.lastMove")))


def main() -> int:
    for fn in (test_policy, test_wiring):
        print(fn.__name__)
        fn()
    print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall ok")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
