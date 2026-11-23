"""C5 P1: posture `self` source + `entered_source` (who put her into the seat).

Lucy may stand up by herself only from a seat she, an automatic source or physics put her in; never from a seat Eray
ordered (E1), never under the pose lock, never from sleeping/sulking. Other sources keep their old rules.

Run: python tests/posture_self_test.py
"""
from __future__ import annotations

import itertools
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.posture import machine as M  # noqa: E402
from core import posture  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(base: str = "standing", entered: str = "auto", locked: bool = False) -> M.PostureMachine:
    m = M.PostureMachine()
    m.base, m.entered_source, m.locked = base, entered, locked
    return m


# ---------------------------------------------------------------- machine
def test_priority_order() -> None:
    order = sorted(M.PRIORITY, key=M.PRIORITY.get)
    check("priority: speech < auto < self < rule < physical < user",
          order == ["speech", "auto", "self", "rule", "physical", "user"], str(order))
    check("tag: cmd:self -> self", posture.source_from_tag("cmd:self") == "self")
    check("api: request keeps self (not auto)", posture.PRIORITY.get("self") is not None)


def _expected(cur: str, req: str, entered: str, locked: bool) -> bool:
    """Spec K3 decision table for src == "self" (independent oracle)."""
    if req == cur:
        return True
    if locked or cur in ("sleeping", "sulking") or cur in M.PHYSICAL_FLOW:
        return False
    if req in ("lying_side", "sleeping", "sulking", "grabbed", "falling", "landing"):
        return False
    if cur in ("standing", "walking"):
        return req in ("standing", "walking", "sitting", "ledge_sitting")
    if cur in ("sitting", "lying_side", "ledge_sitting"):
        return req in ("standing", "walking") and entered in ("self", "auto", "physical")
    return False


def test_self_decision_table() -> None:
    bad = []
    n = 0
    for cur, req, entered, locked in itertools.product(
            M.BASE_POSTURES, M.BASE_POSTURES, tuple(M.PRIORITY), (False, True)):
        m = fresh(cur, entered, locked)
        d = m.request(req, "self")
        n += 1
        want = _expected(cur, req, entered, locked)
        if d.accepted != want or (m.base != (req if want else cur)):
            bad.append(f"{cur}->{req} entered={entered} locked={locked}: got {d.accepted} ({d.reason})")
    check(f"self table: {n} cells match spec", not bad, "; ".join(bad[:6]))


def test_entered_source_written() -> None:
    m = fresh("standing")
    m.request("sitting", "user")
    check("entered: user seat recorded", m.entered_source == "user" and m.snapshot()["entered_source"] == "user")
    m.request("standing", "user")
    m.request("sitting", "self")
    check("entered: self seat recorded", m.entered_source == "self")
    d = m.request("standing", "speech")
    check("entered: rejected request does not rewrite", not d.accepted and m.entered_source == "self")


def test_eray_seated_her() -> None:
    m = fresh("standing")
    m.request("sitting", "user")
    d = m.request("standing", "self")
    check("eray_oturttu: self stand refused", not d.accepted and m.base == "sitting", d.reason)
    check("eray_oturttu: self walk refused", not m.request("walking", "self").accepted)
    check("eray_oturttu: user 'kalk' accepted", m.request("standing", "user").accepted and m.base == "standing")
    # Eray re-asserts a seat she took herself: the seat becomes his.
    m = fresh("standing")
    m.request("sitting", "self")
    m.request("sitting", "user")
    check("eray_tekrar_oturttu: user owns the seat", m.entered_source == "user"
          and not m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "self")
    m.request("sitting", "user")      # 'otur' on the ledge: still a no-op/refusal, but now his seat
    check("eray_kenarda_otur: ledge seat becomes his", m.base == "ledge_sitting" and m.entered_source == "user"
          and not m.request("standing", "self").accepted)
    # A lower source re-asserting does not take ownership away from Eray.
    m = fresh("standing")
    m.request("sitting", "user")
    m.request("sitting", "auto")
    check("auto no-op keeps user ownership", m.entered_source == "user")
    # E1 laundering: a lower source's seat-to-seat change keeps Eray's ownership (R1).
    m = fresh("standing")
    m.request("sitting", "user")
    d = m.request("lying_side", "auto")
    check("user sit -> auto lie_down: seat stays his", d.accepted and m.base == "lying_side"
          and m.entered_source == "user", m.entered_source)
    check("user sit -> auto lie_down -> self stand refused", not m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("sitting", "user")
    m.request("ledge_sitting", "auto")
    check("user sit -> auto ledge -> self stand refused", not m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("sitting", "rule")
    m.request("sitting", "physical")
    check("rule seat -> physical same pose: no ownership", m.entered_source == "rule"
          and not m.request("standing", "self").accepted, m.entered_source)
    m = fresh("standing")
    m.request("sitting", "self")
    m.request("lying_side", "user")
    check("self sit -> user lie_down: the stronger owner wins", m.entered_source == "user")


def test_she_sat_herself() -> None:
    m = fresh("standing")
    check("kendi_oturdu: self sits", m.request("sitting", "self").accepted and m.base == "sitting")
    check("kendi_oturdu: self stands", m.request("standing", "self").accepted and m.base == "standing")
    m = fresh("standing")
    check("self: ledge seat accepted (shell checks geometry)", m.request("ledge_sitting", "self").accepted)
    check("self: from own ledge seat stands", m.request("standing", "self").accepted)


def test_fell_onto_ledge() -> None:
    m = fresh("standing")
    m.request("ledge_sitting", "physical")
    check("kenara_dustu: physical seat -> self stand ok", m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "user")
    check("kenara_user: user ledge seat -> self stand refused", not m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "rule")
    check("kenara_rule: rule ledge seat -> self stand refused", not m.request("standing", "self").accepted)


def test_lock() -> None:
    for cur in ("standing", "sitting", "ledge_sitting"):
        m = fresh(cur, "self", locked=True)
        changed = [r for r in M.BASE_POSTURES if r != cur and m.request(r, "self").accepted]
        check(f"kilit: self changes nothing from {cur}", not changed and m.base == cur, str(changed))


def test_other_sources_unchanged() -> None:
    for entered in M.PRIORITY:
        m = fresh("sitting", entered)
        check(f"auto_aynen: auto stand refused (entered={entered})", not m.request("standing", "auto").accepted)
    for base in M.BASE_POSTURES:
        m = fresh(base, "self")
        req = "sitting" if base != "sitting" else "standing"
        check(f"speech_aynen: {base} kept", not m.request(req, "speech").accepted and m.base == base)
    m = fresh("ledge_sitting", "self")
    check("ledge: rule stand still refused", not m.request("standing", "rule").accepted)
    check("ledge: user stand still accepted", m.request("standing", "user").accepted)


def test_landing_settles_physical() -> None:
    now = [10.0]
    m = M.PostureMachine(clock=lambda: now[0])
    m.request("sitting", "user")
    m.request("grabbed", "physical")
    m.request("falling", "physical")
    m.request("landing", "physical")
    check("landing: self refused while landing", not m.decide("sitting", "self").accepted)
    now[0] += M.LANDING_SEC + 0.01
    check("landing_kendiliginden: standing + physical", m.current() == "standing"
          and m.entered_source == "physical")


# ---------------------------------------------------------------- shell (fake pet)
class FakePet:
    """Just enough of DesktopPetWindow for _handle_cmd / _set_pose / ledge sitting without Qt."""

    def __init__(self):
        self._x, self._y, self._w, self._h = 600, 500, 300, 450
        self._sitting = None
        self._dragging = self._dropping = False
        self._ledge_drop = 0
        self._drop_vx = self._drop_vy = self._hold_vx = self._hold_vy = 0.0
        self._depth = self._depth_target = 1.0
        self._walk_target = None
        self._ledge_dpr = 1.0
        self._pose = "standing"
        self.drawn: list[str] = []
        self.loco: list[str] = []
        self.js: list[str] = []

    def width(self): return self._w
    def height(self): return self._h
    def x(self): return self._x
    def y(self): return self._y
    def move(self, x, y): self._x, self._y = int(x), int(y)
    def _bottom_y(self): return 1032 - self._h
    def _clamp_pos(self, x, y): return int(x), int(y)
    def _own_hwnds(self): return set()
    def _ledge_logical(self, r): return r
    def _screen_bounds_logical(self): return (0, 0, 1920, 1080)
    def _ledge_seat_drop_px(self): return 0
    def _set_locomotion(self, d): self.loco.append(d)
    def _js(self, code): self.js.append(code)
    def _apply_pose_js(self, pose, tag=""): self.drawn.append(pose)
    def _record_pose_safe(self, pose): self._pose = str(pose)
    def _report_screen(self, force=False): pass
    def _leave_ledge(self, reason, restore=False): self._sitting = None
    def _restore_ledge_drop(self): pass


class FakeWindows:
    def __init__(self):
        from body import pet_windows as real
        self.rect = real.WindowRect(42, "Belge", 400, 300, 1200, 900)

    def list_windows(self, _own): return [self.rect]
    def choose_seat_window(self, rects, *_a, **_k): return rects[0] if rects else None
    def follow_ledge(self, ledge, x, w, h, **_k):
        return {"ok": True, "x": x, "y": int(ledge.top) - h, "drop": 0}


def _bind(pet, *names):
    import run_jarvis3d as rj
    for name in names:
        setattr(pet, name, types.MethodType(getattr(rj.DesktopPetWindow, name), pet))
    return pet


def _on_top(pet):
    """She already stands on the fake window's top edge (y 300): the seat needs no route (C5 S1; the route itself
    is tests/sit_window_test.py)."""
    pet._y = 300 - pet._h
    return pet


def test_shell_sit_on_window_source() -> None:
    import body.ledge as ledge_mod
    from core import self_state
    from core.mind import action_ledger

    real_pw = ledge_mod.pet_windows
    saved = (self_state.record_ledge, self_state.record_contact)
    self_state.record_ledge = lambda *a, **k: None
    self_state.record_contact = lambda *a, **k: None
    ledge_mod.pet_windows = FakeWindows()
    posture.register_applier(None)
    try:
        for src, may_stand in (("user", False), ("rule", False), (None, True)):
            posture.reset_machine()
            action_ledger.reset()
            pet = _on_top(_bind(FakePet(), "_handle_cmd", "_set_pose", "_sit_on_window", "_sit_on_ledge"))
            cmd = {"op": "sit_on_window"} if src is None else {"op": "sit_on_window", "source": src}
            pet._handle_cmd(cmd)
            seated = pet._sitting is not None and posture.current() == "ledge_sitting"
            want_src = src or "physical"
            check(f"sit_on_window source={src}: seated, entered={want_src}",
                  seated and posture.get_machine().entered_source == want_src,
                  f"{posture.snapshot()} sitting={pet._sitting}")
            d = posture.gate("standing", "self", "test")
            check(f"sit_on_window source={src}: self stand {'ok' if may_stand else 'refused'}",
                  d.accepted == may_stand, d.reason)
        # A refused source never moves her up onto the window (no hanging in the air).
        posture.reset_machine()
        pet = _on_top(_bind(FakePet(), "_handle_cmd", "_set_pose", "_sit_on_window", "_sit_on_ledge"))
        before = (pet.x(), pet.y())
        pet._handle_cmd({"op": "sit_on_window", "source": "speech"})
        check("sit_on_window speech: refused before moving", pet._sitting is None
              and (pet.x(), pet.y()) == before and posture.current() == "standing")
        # 'pencereye otur' while she already sits on a ledge by herself: the seat becomes Eray's.
        posture.reset_machine()
        pet = _on_top(_bind(FakePet(), "_handle_cmd", "_set_pose", "_sit_on_window", "_sit_on_ledge"))
        pet._handle_cmd({"op": "sit_on_window", "source": "self"})
        pet._handle_cmd({"op": "sit_on_window", "source": "user"})
        check("sit_on_window again by user: claims her own ledge seat",
              posture.get_machine().entered_source == "user" and not posture.gate("standing", "self").accepted)
        # Drag-drop (shell physics) onto a ledge stays physical.
        posture.reset_machine()
        pet = _bind(FakePet(), "_set_pose", "_sit_on_ledge")
        ok = pet._sit_on_ledge(ledge_mod.pet_windows.rect)
        check("drag-drop ledge seat stays physical", ok and posture.get_machine().entered_source == "physical")
    finally:
        ledge_mod.pet_windows = real_pw
        self_state.record_ledge, self_state.record_contact = saved
        posture.reset_machine()


def test_shell_set_pose_source() -> None:
    posture.reset_machine()
    pet = _bind(FakePet(), "_set_pose")
    check("_set_pose: tag only -> physical", pet._set_pose("sitting", "_sit_on_ledge")
          and posture.get_machine().entered_source == "physical")
    posture.reset_machine()
    check("_set_pose: explicit source wins over tag", pet._set_pose("sitting", "_sit_on_ledge", source="user")
          and posture.get_machine().entered_source == "user")
    posture.reset_machine()
    pet._set_pose("sitting", source="self")
    check("_set_pose: explicit self", posture.get_machine().entered_source == "self")
    posture.reset_machine()


def test_shell_may_walk() -> None:
    posture.register_applier(None)
    posture.reset_machine()
    posture.request("sitting", "self", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    pet._handle_cmd({"op": "walk_to", "x": 900, "source": "self"})
    check("bridge_may_walk: own seat -> stands and walks", posture.current() == "standing"
          and pet._walk_target is not None and "standing" in pet.drawn, str(pet.drawn))
    posture.reset_machine()
    posture.request("sitting", "user", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    consumed = pet._handle_cmd({"op": "walk_to", "x": 900, "source": "self"})
    check("bridge_may_walk: Eray's seat -> no walk, command consumed", consumed is True
          and posture.current() == "sitting" and pet._walk_target is None)
    pet._handle_cmd({"op": "pose", "pose": "standing", "source": "self"})
    check("pose cmd self on Eray's seat refused", posture.current() == "sitting")
    posture.reset_machine()


def main() -> int:
    for fn in (test_priority_order, test_self_decision_table, test_entered_source_written, test_eray_seated_her,
               test_she_sat_herself, test_fell_onto_ledge, test_lock, test_other_sources_unchanged,
               test_landing_settles_physical, test_shell_set_pose_source, test_shell_sit_on_window_source,
               test_shell_may_walk):
        fn()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nPOSTURE SELF TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
