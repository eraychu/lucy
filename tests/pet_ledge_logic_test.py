"""Pencere kenarına oturma lojiği testleri (Qt açmadan).

Yeni davranış: pencere normal sürüklenince Lucy yumuşakça takip eder;
kapanma/simge/ekran dışı/aşırı sıçrama/daralma durumunda doğal düşer.

Çalıştırma: python tests\\pet_ledge_logic_test.py
"""
from __future__ import annotations

import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import run_jarvis3d as rj

# Phase C: pencere metotları body/ mixin'lerinde; global adlar (time, QTimer, pet_windows, _virtual_bounds)
# o modüllerden çözülür. Sahte nesneyi HEPSİNE koy (yalnız rj'ye koymak gerçek pencereleri kullandırırdı).
import body.bridge  # noqa: E402
import body.geometry  # noqa: E402
import body.ledge  # noqa: E402
import body.locomotion  # noqa: E402
import body.pet_config  # noqa: E402
import body.touch  # noqa: E402

_BODY_MODULES = (rj, body.bridge, body.geometry, body.ledge, body.locomotion, body.pet_config, body.touch)


def _set_global(name, value):
    for mod in _BODY_MODULES:
        if hasattr(mod, name):
            setattr(mod, name, value)
from body import pet_windows as _real_pet_windows  # noqa: E402
from core import self_state

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class FakeWindows:
    def __init__(self):
        self._real = _real_pet_windows
        self.WindowRect = _real_pet_windows.WindowRect
        self.ledge = self.WindowRect(42, "VS Code", 400, 220, 1200, 900)
        self.rect = self.ledge
        self.find_calls = 0

    def find_ledge(self, x_left, x_right, y_bottom, **_kw):
        self.find_calls += 1
        return self.ledge

    def get_window_rect(self, hwnd):
        if self.rect is None or int(hwnd or 0) != int(self.rect.hwnd):
            return None
        return self.rect

    def follow_ledge(self, *args, **kwargs):
        return self._real.follow_ledge(*args, **kwargs)


class StubPet:
    def __init__(self):
        self._x, self._y = 600, 500
        self._w, self._h = 300, 450
        self._sitting = None
        self._ledge_drop = 0
        self._dropping = False
        self._drop_vx = 0.0
        self._drop_vy = 0.0
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._depth = 1.0
        self._depth_target = 1.0
        self._walk_target = None
        self._ledge_log_t = 0.0
        self._ledge_last_poll = 0.0
        self._ledge_dpr = 1.0
        self.pose = "standing"
        self._pose = "standing"
        self.js: list[str] = []
        self.moves: list[tuple[int, int]] = []
        self.loco: list[str] = []

    def width(self): return self._w
    def height(self): return self._h
    def x(self): return self._x
    def y(self): return self._y
    def move(self, x, y):
        self._x, self._y = int(x), int(y)
        self.moves.append((self._x, self._y))
    def winId(self): return 999
    def _bottom_y(self): return 1032 - self._h
    def _clamp_pos(self, x, y): return int(x), int(y)
    def _screen_avail(self): return None
    def _geom(self): return None
    def _set_locomotion(self, d): self.loco.append(d)
    def _set_pose(self, p, reason=""): self.pose = p
    def _apply_pose_js(self, p, tag=""): self.pose = p
    def _record_pose_safe(self, p):
        self.pose = p
        self._pose = p
    def _report_screen(self, force=False): pass
    def _js(self, code): self.js.append(code)
    def _ledge_logical(self, r): return r
    def _screen_bounds_logical(self): return rj._virtual_bounds()
    def _ledge_seat_drop_px(self): return rj.DesktopPetWindow._ledge_seat_drop_px(self)


def bind(pet, name):
    return types.MethodType(getattr(rj.DesktopPetWindow, name), pet)


def main() -> int:
    fake = FakeWindows()
    real_pw = _real_pet_windows
    real_bounds = rj._virtual_bounds
    saved = (self_state.record_ledge, self_state.clear_ledge, self_state.record_contact)
    self_state.record_ledge = lambda *a, **k: None
    self_state.clear_ledge = lambda *a, **k: None
    self_state.record_contact = lambda *a, **k: None
    _set_global("pet_windows", fake)
    _set_global("_virtual_bounds", lambda: (-1080, -545, 3000, 1920))
    try:
        pet = StubPet()
        pet._sit_on_ledge = bind(pet, "_sit_on_ledge")
        pet._leave_ledge = bind(pet, "_leave_ledge")
        pet._restore_ledge_drop = bind(pet, "_restore_ledge_drop")
        pet._start_drop = bind(pet, "_start_drop")
        pet._fall_from_ledge = bind(pet, "_fall_from_ledge")
        start_drop = pet._start_drop
        sit_tick = bind(pet, "_tick_sitting")

        drop = pet._ledge_seat_drop_px()
        # Faz F: %29 kalça + %8 ayak payı (frontend LEDGE_FOOT_LIFT ile aynı) → 450 px'te 166 px.
        check("seat drop: %37 / 450 px", drop == 166, str(drop))

        # 1) Bırakınca yakın pencere üst kenarına otur (kalça = ledge hizası)
        pet.move(600, 500)
        start_drop()
        check("sit: pose ledge_sitting", pet.pose == "ledge_sitting", pet.pose)
        check("sit: pencere altı = top + drop", pet.y() + pet.height() == fake.ledge.top + drop,
              f"petBottom={pet.y() + pet.height()} top={fake.ledge.top} drop={drop}")
        check("sit: _ledge_drop kaydı", pet._ledge_drop == drop, str(pet._ledge_drop))
        check("sit: _sitting kaydı", isinstance(pet._sitting, dict) and pet._sitting.get("hwnd") == 42,
              f"{pet._sitting}")
        check("sit: düşme kapalı", pet._dropping is False)

        # 2) Pencere 30 px aşağı kayınca YUMUŞAK TAKİP (düşme yok)
        fake.rect = fake.WindowRect(42, "VS Code", 400, 250, 1200, 900)
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 1.0)
        check("follow: tick handled", handled is True)
        check("follow: sitting korunur", pet._sitting is not None)
        check("follow: pose ledge_sitting", pet.pose == "ledge_sitting", pet.pose)
        check("follow: pencere altı yeni top + drop", pet.y() + pet.height() == 250 + drop,
              f"petBottom={pet.y() + pet.height()}")
        check("follow: motion gönderildi", any("setMotion" in j for j in pet.js))

        # 2b) 15 px mikro oynama: 20 px histerezis nedeniyle konum değişmez
        before_y = pet.y()
        fake.rect = fake.WindowRect(42, "VS Code", 400, 265, 1200, 900)
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 1.5)
        check("hysteresis: tick handled", handled is True)
        check("hysteresis: 15 px yoksayıldı", pet.y() == before_y, f"{before_y}->{pet.y()}")

        # 3) Yatay resize: sağ kenar 1200 -> 900, hâlâ takip
        fake.rect = fake.WindowRect(42, "VS Code", 400, 250, 900, 900)
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 2.0)
        check("resize: sitting korunur", handled is True and pet._sitting is not None)
        check("resize: pencere altı top + drop", pet.y() + pet.height() == 250 + drop)

        # 4) Pencere kapanınca düş
        fake.rect = None
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 3.0)
        check("lost: tick handled", handled is True)
        check("lost: sitting temizlendi", pet._sitting is None)
        check("lost: falling pozu", pet.pose == "falling", pet.pose)
        check("lost: dropping başladı", pet._dropping is True)

        # 5) Çok dar pencere -> düş
        fake.rect = fake.WindowRect(42, "dar", 400, 250, 480, 900)
        pet._sitting = {"hwnd": 42, "title": "dar", "top": 250, "left": 400, "right": 480, "bottom": 900}
        pet._dropping = False
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 4.0)
        check("narrow: falling", handled is True and pet.pose == "falling", pet.pose)

        # 6) Aşırı sıçrama -> düş
        fake.rect = fake.WindowRect(42, "VS Code", 400, 1220, 1200, 1900)
        pet._sitting = {"hwnd": 42, "title": "VS Code", "top": 250, "left": 400, "right": 1200, "bottom": 900}
        pet._dropping = False
        pet._ledge_last_poll = 0.0
        handled = sit_tick(time.time() + 5.0)
        check("jump: falling", handled is True and pet.pose == "falling", pet.pose)

        # 7) Ledge yoksa normal bırakma (görev çubuğuna)
        fake.find_ledge = lambda *a, **k: None
        pet2 = StubPet()
        pet2._sit_on_ledge = bind(pet2, "_sit_on_ledge")
        pet2.pose = "grabbed"
        pet2._hold_vx = 800.0
        bind(pet2, "_start_drop")()
        check("no ledge: falling", pet2.pose == "falling", pet2.pose)
        check("no ledge: momentum %50", abs(pet2._drop_vx - 400.0) < 1e-6, f"{pet2._drop_vx}")
        check("no ledge: _sitting yok", pet2._sitting is None)

        # 8) Ekran dışına taşacak ledge reddedilir
        fake.find_ledge = lambda *a, **k: FakeWindows().WindowRect(7, "top", 400, -1000, 1200, 900)
        pet3 = StubPet()
        pet3._sit_on_ledge = bind(pet3, "_sit_on_ledge")
        pet3.pose = "grabbed"
        bind(pet3, "_start_drop")()
        check("off-screen ledge: falling", pet3.pose == "falling", pet3.pose)

        # 9) Poz komutu: lying_side / stand (karar PostureMachine'de)
        from core import posture
        posture.reset_machine()
        pet4 = StubPet()
        pet4._leave_ledge = bind(pet4, "_leave_ledge")
        pet4._restore_ledge_drop = bind(pet4, "_restore_ledge_drop")
        pet4._handle_cmd = bind(pet4, "_handle_cmd")
        pet4._handle_cmd({"op": "pose", "pose": "lying_side"})
        check("pose cmd: lying", pet4.pose == "lying_side" and pet4._pose == "lying_side", pet4.pose)
        pet4._handle_cmd({"op": "stand"})
        check("pose cmd: stand", pet4.pose == "standing" and pet4._pose == "standing", pet4.pose)

        # 9b) Kenarda otururken otomatik/kural istekleri Lucy'yi kaldıramaz
        posture.reset_machine().base = "ledge_sitting"
        pet4._sitting = {"hwnd": 1, "title": "x", "top": 0}
        pet4.pose = pet4._pose = "ledge_sitting"
        for src, want in (("auto", "standing"), ("rule", "sitting"), ("rule", "standing")):
            pet4._handle_cmd({"op": "pose", "pose": want, "source": src})
            check(f"kenar: {src} {want} reddedildi", pet4.pose == "ledge_sitting" and pet4._sitting is not None,
                  pet4.pose)
        pet4._handle_cmd({"op": "pose", "pose": "standing", "source": "user"})
        check("kenar: kullanıcı kaldırdı", pet4.pose == "standing" and pet4._sitting is None, pet4.pose)
        posture.reset_machine()

        # 10) Oturmadan kalkınca pencere drop kadar yukarı döner
        pet5 = StubPet()
        pet5._leave_ledge = bind(pet5, "_leave_ledge")
        pet5._restore_ledge_drop = bind(pet5, "_restore_ledge_drop")
        pet5._handle_cmd = bind(pet5, "_handle_cmd")
        pet5._sitting = {"hwnd": 42, "title": "VS Code", "top": 250, "left": 400, "right": 900, "bottom": 900}
        pet5._ledge_drop = 130
        pet5.move(600, 500)
        pet5._handle_cmd({"op": "stand"})
        check("stand: pencere drop kadar yukarı", pet5.y() == 370, str(pet5.y()))
        check("stand: drop sıfırlandı", pet5._ledge_drop == 0, str(pet5._ledge_drop))

        # 11) follow_ledge birim: seat_drop + ekran altı kırpma + varsayılan
        ledge = real_pw.WindowRect(42, "VS Code", 400, 300, 1200, 900)
        f0 = real_pw.follow_ledge(ledge, 600, 300, 450)
        check("follow_ledge: varsayılan drop=0", f0["y"] == 300 - 450 and f0["drop"] == 0, str(f0))
        f1 = real_pw.follow_ledge(ledge, 600, 300, 450, seat_drop=130)
        check("follow_ledge: drop uygulandı", f1["y"] == 300 - 450 + 130 and f1["drop"] == 130, str(f1))
        # Ekran altı: 1375 - top(1300) = 75 px'den fazlası kırpılır
        low = real_pw.WindowRect(43, "alt", 400, 1300, 1200, 1900)
        f2 = real_pw.follow_ledge(low, 600, 300, 450, seat_drop=130,
                                  screen_bounds=(-1080, -545, 3000, 1920))
        check("follow_ledge: alt kenarda drop kırpılır", f2["ok"] and f2["drop"] == 75
              and f2["y"] + 450 == 1375, str(f2))
    finally:
        _set_global("pet_windows", real_pw)
        _set_global("_virtual_bounds", real_bounds)
        self_state.record_ledge, self_state.clear_ledge, self_state.record_contact = saved

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM LEDGE LOJİK TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
