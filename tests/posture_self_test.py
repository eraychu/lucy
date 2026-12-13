"""C5 P1: posture `self` source + `entered_source` (who put her into the seat).

Lucy's own decision (source self) leaves any seat (E1 relaxed, ADR-072) and changes between the floor seats (sit <->
lie) as Eray can; never under the pose lock or in the physical flow. Other sources keep their old rules.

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
    if locked or cur in M.PHYSICAL_FLOW:
        return False
    if req in ("sleeping", "sulking", "grabbed", "falling", "landing"):
        return False
    if cur in ("standing", "walking"):
        return req in ("standing", "walking", "sitting", "ledge_sitting", "lying_side")   # lying down: her own choice (6g)
    if cur in ("sitting", "lying_side", "ledge_sitting", "sulking", "sleeping"):   # 6g: no pose without a way out
        # E1 relaxed 2026-12-12 (ADR-072): any seat is hers to leave, whoever put her there; a seat-to-seat change
        # (sit <-> lie) is hers too, as for Eray (no physics bars it). A ledge seat already is a seat; a ledge seat is
        # the shell's geometry, not a change from another seat. Sleeping / sulking (the mood's held poses) are left
        # by standing only.
        if req in ("standing", "walking"):
            return True
        if cur in ("sleeping", "sulking"):
            return False
        if req == "lying_side":
            return True
        return req == "sitting" and cur != "ledge_sitting"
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
    check("eray_oturttu: self stand accepted (E1 relaxed), the reason names whose seat it was",
          d.accepted and m.base == "standing" and "user" in d.reason, d.reason)
    m = fresh("standing")
    m.request("sitting", "user")
    check("eray_oturttu: self walk accepted", m.request("walking", "self").accepted)
    m = fresh("standing")
    m.request("sitting", "user")
    check("eray_oturttu: user 'kalk' accepted", m.request("standing", "user").accepted and m.base == "standing")
    # Eray re-asserts a seat she took herself: the seat becomes his.
    m = fresh("standing")
    m.request("sitting", "self")
    m.request("sitting", "user")
    check("eray_tekrar_oturttu: user owns the seat (recorded) and she still may leave it", m.entered_source == "user"
          and m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "self")
    m.request("sitting", "user")      # 'otur' on the ledge: still a no-op/refusal, but now his seat
    check("eray_kenarda_otur: ledge seat becomes his (recorded) and she still may leave it", m.base == "ledge_sitting"
          and m.entered_source == "user" and m.request("standing", "self").accepted)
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
    check("user sit -> auto lie_down -> self stand accepted (owner stays recorded as user)", m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("sitting", "user")
    m.request("ledge_sitting", "auto")
    check("user sit -> auto ledge -> self stand accepted", m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("sitting", "user")
    check("auto stand from a seat is still refused (only her own decision leaves it)", not m.request("standing", "auto").accepted)
    m = fresh("standing")
    m.request("sitting", "rule")
    m.request("sitting", "physical")
    check("rule seat -> physical same pose: no ownership", m.entered_source == "rule"
          and m.request("standing", "self").accepted, m.entered_source)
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


def test_seat_to_seat() -> None:
    """2026-12-12 rehearsal: lying on her side, "otur" -> `[anim: stand_to_sit]` was refused ("lying_side iken
    kendiliğinden sitting yok"), stricter than physics. Her own decision changes between seats as Eray's does."""
    for entered in ("user", "self", "auto", "rule", "physical"):
        m = fresh("lying_side", entered)
        d = m.request("sitting", "self")
        check(f"lying -> sitting (self, seat of {entered}): accepted", d.accepted and m.base == "sitting", d.reason)
        d = m.request("lying_side", "self")
        check(f"sitting -> lying (self, seat of {entered}): accepted", d.accepted and m.base == "lying_side", d.reason)
    # The same question to the user source gives the same answer (one rule, not two): every floor seat pair.
    for cur, req in (("sitting", "lying_side"), ("lying_side", "sitting")):
        a = fresh(cur, "auto").request(req, "self").accepted
        b = fresh(cur, "auto").request(req, "user").accepted
        check(f"seat change {cur} -> {req}: self == user", a and b, f"self={a} user={b}")
    # The mood's held poses stay left by standing only (a sulk / sleep is not dissolved by a seat tag).
    for cur in ("sleeping", "sulking"):
        check(f"{cur} -> sitting / lying (self): refused, standing is the way out",
              not fresh(cur).request("sitting", "self").accepted and not fresh(cur).request("lying_side", "self").accepted
              and fresh(cur).request("standing", "self").accepted)
    # A seat-to-seat change keeps the stronger owner (no laundering of Eray's word) and never drops the ownership record.
    m = fresh("standing")
    m.request("sitting", "user")
    m.request("lying_side", "self")
    check("user sit -> self lie: owner stays user (recorded)", m.base == "lying_side" and m.entered_source == "user")
    check("... and she may still stand (E1)", m.request("standing", "self").accepted)
    # A ledge seat: sitting is a refusal with the machine's own fact; lying leaves it (the shell leaves the ledge first).
    m = fresh("ledge_sitting", "self")
    d = m.request("sitting", "self")
    check("ledge -> sitting (self): still refused, as a fact", not d.accepted and m.base == "ledge_sitting"
          and "kenarda" in d.reason, d.reason)
    check("ledge -> sitting (user): the same refusal", not fresh("ledge_sitting").request("sitting", "user").accepted)
    m = fresh("ledge_sitting", "self")
    check("ledge -> lying (self) accepted like user", m.request("lying_side", "self").accepted and m.base == "lying_side")
    # A seat change to another ledge seat is the shell's geometry, not a machine change: still refused.
    check("sitting -> ledge_sitting (self) from a floor seat refused", not fresh("sitting").request("ledge_sitting", "self").accepted)
    # What stays: lock, physical flow, auto refusals, requests that are not hers.
    for cur in ("sitting", "lying_side"):
        other = "lying_side" if cur == "sitting" else "sitting"
        m = fresh(cur, "self", locked=True)
        check(f"lock: self {cur} -> {other} refused", not m.request(other, "self").accepted and m.base == cur)
        check(f"auto {cur} -> {other}: unchanged rules (accepted as before, only stand-up refused)",
              fresh(cur).request(other, "auto").accepted and not fresh(cur).request("standing", "auto").accepted)
        for flow in ("grabbed", "falling", "landing"):
            m = fresh(flow, "physical")
            check(f"{flow}: self {other} refused", not m.request(other, "self").accepted and m.base == flow)
        for bad in ("sleeping", "sulking", "falling", "grabbed", "landing"):
            check(f"self {cur} -> {bad}: not her hand", not fresh(cur).request(bad, "self").accepted)


def test_tag_mapping_from_any_posture() -> None:
    """Her tag vocabulary names a TARGET posture (no new tag family): the same tag from standing / sitting / lying."""
    table = {"stand_to_sit": "sitting", "sit": "sitting", "sit_to_stand": "standing", "stand": "standing",
             "lie_down": "lying_side"}
    check("tag -> target table", all(posture.posture_for_action(t) == p for t, p in table.items()),
          str({t: posture.posture_for_action(t) for t in table}))
    import jarvis_bridge
    posture.register_applier(None)
    posture.register_broadcaster(None)
    try:
        want = {
            ("lying_side", "stand_to_sit"): "sitting", ("lying_side", "sit"): "sitting",
            ("lying_side", "sit_to_stand"): "standing", ("lying_side", "lie_down"): "lying_side",
            ("sitting", "lie_down"): "lying_side", ("sitting", "sit_to_stand"): "standing",
            ("sitting", "stand_to_sit"): "sitting", ("standing", "stand_to_sit"): "sitting",
            ("standing", "lie_down"): "lying_side",
        }
        for (start, tag), end in want.items():
            posture.reset_machine()
            m = posture.get_machine()
            m.base, m.entered_source = start, "self"
            res = jarvis_bridge.send_action(tag, {}, source="self")
            check(f"[anim: {tag}] while {start}: her body ends {end}", bool(res) and m.base == end, f"{res} {m.base}")
        posture.reset_machine()
        m = posture.get_machine()
        m.base, m.entered_source, m.locked = "lying_side", "self", True
        res = jarvis_bridge.send_action("stand_to_sit", {}, source="self")
        check("pose lock still refuses her tag (fact with the machine's wording)",
              not res and m.base == "lying_side" and "kilit" in str(getattr(res, "reason", "")), str(getattr(res, "reason", "")))
        for flow in ("grabbed", "falling", "landing"):
            posture.reset_machine()
            m = posture.get_machine()
            m.base = flow
            res = jarvis_bridge.send_action("stand_to_sit", {}, source="self")
            check(f"{flow}: her tag refused", not res and m.base == flow, str(getattr(res, "reason", "")))
    finally:
        posture.reset_machine()


def test_fell_onto_ledge() -> None:
    m = fresh("standing")
    m.request("ledge_sitting", "physical")
    check("kenara_dustu: physical seat -> self stand ok", m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "user")
    check("kenara_user: user ledge seat -> self stand accepted (E1 relaxed)", m.request("standing", "self").accepted)
    m = fresh("standing")
    m.request("ledge_sitting", "rule")
    check("kenara_rule: rule ledge seat -> self stand accepted (E1 relaxed)", m.request("standing", "self").accepted)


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


def test_auto_never_stands_her_up_from_any_seat() -> None:
    """Review W2A H: an automatic path (urge / roam / reflex = source `auto`) never stands her up, whatever the seat and
    whoever's it is; only her own decision (self), his request (user) and physics leave a seat."""
    for seat in sorted(M.SEATED):
        for entered in M.PRIORITY:
            for want in ("standing", "walking"):
                m = fresh(seat, entered)
                d = m.request(want, "auto")
                check(f"auto {seat}({entered}) -> {want} refused, still {seat}", not d.accepted and m.base == seat, f"{d}")
            m = fresh(seat, entered, locked=True)
            check(f"auto {seat}({entered}) locked: still refused", not m.request("standing", "auto").accepted and m.base == seat)
        check(f"{seat}: her own stand still leaves it", fresh(seat, "user").request("standing", "self").accepted)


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
        for src, may_stand in (("user", True), ("rule", True), (None, True)):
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
              posture.get_machine().entered_source == "user" and posture.gate("standing", "self").accepted)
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


def test_shell_seat_to_seat_same_mechanism() -> None:
    """Lying -> sitting is carried out by the shell the same way for Eray (user) and for her (self): one direct pose
    draw (the frontend switches the seat base), no detour through standing; a ledge seat is left first."""
    posture.register_applier(None)
    drawn = {}
    for src in ("user", "self"):
        posture.reset_machine()
        posture.request("lying_side", "self", "test")
        pet = _bind(FakePet(), "_handle_cmd")
        pet._handle_cmd({"op": "pose", "pose": "sitting", "source": src})
        drawn[src] = list(pet.drawn)
        check(f"shell lying -> sitting ({src}): drawn directly, no stand in between",
              pet.drawn == ["sitting"] and posture.current() == "sitting", str(pet.drawn))
    check("shell: self draws exactly what user draws", drawn["user"] == drawn["self"], str(drawn))
    posture.reset_machine()
    posture.request("sitting", "self", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    pet._handle_cmd({"op": "pose", "pose": "lying_side", "source": "self"})
    check("shell sitting -> lying (self)", pet.drawn == ["lying_side"] and posture.current() == "lying_side", str(pet.drawn))
    posture.reset_machine()
    posture.request("ledge_sitting", "self", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    pet._sitting = object()
    pet._handle_cmd({"op": "pose", "pose": "lying_side", "source": "self"})
    check("shell ledge -> lying (self): the ledge is left first (same leave path as Eray's)",
          pet._sitting is None and pet.drawn == ["lying_side"], str(pet.drawn))
    posture.reset_machine()
    posture.request("lying_side", "self", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    posture.set_locked(True)
    pet._handle_cmd({"op": "pose", "pose": "sitting", "source": "self"})
    check("shell lock: self lying -> sitting refused, nothing drawn", pet.drawn == [] and posture.current() == "lying_side")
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
    check("bridge_may_walk: Eray's seat -> her own walk decision stands her up and walks (E1 relaxed)", consumed is True
          and posture.current() == "standing" and pet._walk_target is not None, str(pet.drawn))
    posture.reset_machine()
    posture.request("sitting", "user", "test")
    pet = _bind(FakePet(), "_handle_cmd")
    pet._handle_cmd({"op": "pose", "pose": "standing", "source": "self"})
    check("pose cmd self on Eray's seat: she may stand", posture.current() == "standing")
    posture.reset_machine()


def main() -> int:
    for fn in (test_priority_order, test_self_decision_table, test_entered_source_written, test_eray_seated_her,
               test_she_sat_herself, test_seat_to_seat, test_tag_mapping_from_any_posture, test_fell_onto_ledge,
               test_lock, test_other_sources_unchanged, test_auto_never_stands_her_up_from_any_seat,
               test_landing_settles_physical, test_shell_set_pose_source, test_shell_sit_on_window_source,
               test_shell_seat_to_seat_same_mechanism, test_shell_may_walk):
        fn()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nPOSTURE SELF TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
