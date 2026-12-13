"""Hand sense (`perception/hand_sense.py`, 7a): what Eray's physical hands do, as facts.

No real input is read: the sense is attached without its OS thread and driven with `_feed`. Checked: drift below the noise
floor is not deliberate; a key / button / wheel / fast move is; many small drifts over 30 s never add up to a touch;
injected events are ignored; a record carries no key identity (type fields + source audit); memory is bounded and ages
out; the flag turns the sense off; fact lines name kinds only; `ensure()` is idempotent and thread-safe (real thread,
skipped where Raw Input is not there).
"""
from __future__ import annotations

import dataclasses
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import config  # noqa: E402
from perception import hand_sense as hs  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


class Clk:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def make():
    clk = Clk()
    s = hs.HandSense(clock=clk)
    s._attach_for_tests()
    return s, clk


def floor() -> int:
    return int(config.get("hands.drift_counts"))


def test_noise_floor_and_kinds() -> None:
    s, clk = make()
    t0 = clk()
    s._feed("move", 5, t0 + 0.1)
    s._feed("move", 6, t0 + 0.6)
    h = s.since(t0)
    check("drift below the floor is not deliberate", h.available and h.travel == 11 and not s.deliberate(h), str(h))
    check("drift fact line says it does not count", "dokunuş sayılmaz" in hs.fact_line(h), hs.fact_line(h))
    for kind in ("key", "button", "wheel"):
        s2, c2 = make()
        s2._feed(kind, 0, c2() + 0.1)
        check(f"a {kind} is deliberate", s2.deliberate(s2.since(c2())))
    s3, c3 = make()
    s3._feed("move", floor() + 1, c3() + 0.1)
    check("a fast move (floor+1 in one bucket) is deliberate", s3.deliberate(s3.since(c3())))
    s4, c4 = make()
    for i in range(5):                          # five small moves inside ONE bucket add up to a fast move
        s4._feed("move", floor() // 4, c4() + 0.01 * i)
    h4 = s4.since(c4())
    check("small moves inside one bucket coalesce", h4.peak_travel >= floor() and s4.deliberate(h4), str(h4))
    check("a move exactly at the floor counts (>=)", s4.deliberate(hs.Hands(peak_travel=floor(), available=True)))
    check("an unavailable reading is never deliberate",
          not s4.deliberate(hs.Hands(keys=3, available=False)))


def test_slow_drift_does_not_add_up() -> None:
    s, clk = make()
    t0 = clk()
    n = 0
    t = t0
    while t < t0 + 30.0:                      # a drift of 30 counts every bucket for 30 s: 3600 counts in total
        s._feed("move", 30, t)
        t += hs.BUCKET_SEC
        n += 1
    h = s.since(t0)
    check("30 s of small drifts total far above the floor", h.travel >= floor() * 10, str(h))
    check("but it is judged per bucket: not deliberate", h.peak_travel == 30 and not s.deliberate(h), str(h))


def test_since_window_and_last() -> None:
    s, clk = make()
    s._feed("key", 0, clk() - 10)
    s._feed("button", 0, clk() + 1)
    h = s.since(clk())
    check("events before t0 are not in the window", h.keys == 0 and h.buttons == 1, str(h))
    check("last = time of the last physical event", abs(h.last - (clk() + 1)) < 1e-9, str(h))


def test_injected_ignored() -> None:
    s, clk = make()
    t0 = clk()
    s._feed("move", 5000, t0 + 0.1, injected=True)
    s._feed("key", 0, t0 + 0.2, injected=True)
    s._feed("button", 0, t0 + 0.3, injected=True)
    h = s.since(t0)
    check("injected events never reach the window", (h.keys, h.buttons, h.travel, h.last) == (0, 0, 0, 0.0)
          and not s.deliberate(h), str(h))
    check("injected events are only counted per kind (probe evidence)",
          s.injected_counts() == {"move": 1, "key": 1, "button": 1} and s.record_count() == 0, str(s.injected_counts()))


def test_privacy_no_key_identity() -> None:
    fields = {f.name for f in dataclasses.fields(hs._Rec)}
    check("the record has only time, kind, travel", fields == {"t", "kind", "travel"}, str(fields))
    check("Hands has only counts and times", {f.name for f in dataclasses.fields(hs.Hands)}
          == {"keys", "buttons", "wheel", "travel", "peak_travel", "last", "available"})
    s, clk = make()
    s._feed("key", 0, clk() + 0.1)
    rec = list(s._recs)[0]
    check("a key record carries no travel and no identity", rec.kind == "key" and rec.travel == 0
          and not hasattr(rec, "__dict__"), str(rec))
    check("`_feed` has no parameter for a key code",
          list(hs.HandSense._feed.__code__.co_varnames[:5]) == ["self", "kind", "travel", "t", "injected"])
    src = (ROOT / "perception" / "hand_sense.py").read_text(encoding="utf-8")
    bad = re.findall(r"\.(VKey|MakeCode|vkCode|scanCode|wVk|wScan)\b", src)
    check("the module never reads a key code or scan code", not bad, str(bad))
    check("the keyboard struct has no named identity fields",
          not re.search(r'\("(VKey|MakeCode)"', src))
    kinds = {r.kind for r in s._recs}
    check("only kinds are kept", kinds <= {"key", "button", "wheel", "move"})
    check("fact lines name kinds, never keys", "tuş" in hs.fact_line(hs.Hands(keys=2, available=True))
          and "Bu sırada Eray'ın eli: tuşa bastı." == hs.fact_line(hs.Hands(keys=2, available=True)))


def test_bounded_memory_and_ageing() -> None:
    s, clk = make()
    t = clk()
    for i in range(hs.MAX_RECORDS * 3):
        s._feed("key", 0, t + i * 0.001)
    check("the ring never exceeds its bound", s.record_count() <= hs.MAX_RECORDS, str(s.record_count()))
    s2, c2 = make()
    s2._feed("key", 0, c2())
    s2._feed("key", 0, c2() + hs.KEEP_SEC + 5)
    check("records older than KEEP_SEC age out", s2.record_count() == 1, str(s2.record_count()))
    s3, c3 = make()
    for i in range(20000):                      # 1000 Hz mouse for 20 s: moves coalesce per bucket
        s3._feed("move", 1, c3() + i * 0.001)
    check("a 1000 Hz mouse coalesces to ~4 records a second", s3.record_count() <= 20 / hs.BUCKET_SEC + 2,
          str(s3.record_count()))


def test_flag_off_unavailable() -> None:
    s, clk = make()
    orig = config.get

    def off(key, default=None):
        return False if key == "hands.sense_enabled" else orig(key, default)

    config.get = off
    try:
        check("flag off: ensure() is False", s.ensure() is False)
        check("flag off: readings say unavailable", s.since(clk()).available is False)
        check("flag off: nothing is deliberate and no fact line",
              not s.deliberate(hs.Hands(keys=5, available=s.available())) and hs.fact_line(s.since(clk())) == "")
    finally:
        config.get = orig
    check("flag back on: available again", s.since(clk()).available is True)
    fresh = hs.HandSense()
    check("not started, not attached: unavailable", fresh.since(0.0).available is False)


def test_real_thread_idempotent_and_clean_stop() -> None:
    if sys.platform != "win32":
        check("non-Windows: ensure() is False, never raises", hs.HandSense().ensure() is False)
        return
    s = hs.HandSense()
    res = []
    ts = [threading.Thread(target=lambda: res.append(s.ensure())) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    check("8 concurrent ensure() calls agree", len(set(res)) == 1 and len(res) == 8, str(res))
    n = sum(1 for t in threading.enumerate() if t.name == "hand-sense" and t.is_alive())
    if res and res[0]:
        check("one sense thread only", n == 1, str(n))
        check("ensure() again is True and starts nothing", s.ensure() is True
              and sum(1 for t in threading.enumerate() if t.name == "hand-sense") == 1)
        th = s._thread
        s.stop()
        check("stop() ends the thread cleanly", th is not None and not th.is_alive())
        check("after stop the sense is unavailable", s.since(0.0).available is False)
    else:
        check("registration failed here: unavailable, no thread left", n == 0 and s.since(0.0).available is False, str(n))


def main() -> int:
    for fn in (test_noise_floor_and_kinds, test_slow_drift_does_not_add_up, test_since_window_and_last,
               test_injected_ignored, test_privacy_no_key_identity, test_bounded_memory_and_ageing,
               test_flag_off_unavailable, test_real_thread_idempotent_and_clean_stop):
        print(fn.__name__)
        fn()
    if FAILS:
        print(f"HAND SENSE TEST FAILED ({len(FAILS)}): {FAILS}")
        return 1
    print("HAND SENSE TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
