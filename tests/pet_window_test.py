"""Pencere kontrolcüsü birim testleri (Qt PENCERESİ AÇMADAN).

`DesktopPetWindow` metotlarını stub bir nesneye bağlayarak derinlik motorunu,
yön whitelist'ini, watchdog'u, sürükleme dondurmasını ve bırakma momentumunu
doğrular. Gerçek Qt/QWebEngine açılmaz; yalnızca sınıf metotları çalışır.

Çalıştırma:  .venv\\Scripts\\python.exe tests\\pet_window_test.py
"""
from __future__ import annotations

import queue
import sys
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
from body import pet_physics as pp

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class _Clock:
    """`rj.time` yerine geçen sahte saat (testi hızlandırır)."""

    def __init__(self) -> None:
        self.t = 1000.0

    def time(self) -> float:
        return self.t

    def sleep(self, _s: float) -> None:   # pragma: no cover
        pass


class _FakeTimer:
    @staticmethod
    def singleShot(_ms, _fn):             # pragma: no cover
        pass


class _StubPet:
    """Qt penceresinin yalnızca testte gereken davranışları."""

    def __init__(self) -> None:
        self._cmd_q = queue.Queue()
        self._dragging = False
        self._dropping = False
        self._depth = rj.DEPTH_NEUTRAL
        self._depth_target = rj.DEPTH_NEUTRAL
        self._walk_dir = None
        self._walk_target = None
        self._last_tick = 0.0
        self._depth_log_t = 0.0
        self._last_pos = (1000, 500, 450)
        self._last_move_t = 0.0
        self._last_motion_t = 0.0
        self._last_drag_t = 0.0
        self._last_drag_pt = None
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._drop_vy = 0.0
        self._drop_vx = 0.0
        self.h = 450
        self.pos = (1000, 500)
        self.heights: list[int] = []
        self.loco: list[str] = []
        self.js: list[str] = []
        self.motions: list[tuple[float, float]] = []
        self.pose = "standing"

    # --- Qt benzeri API ---
    def width(self): return 300
    def height(self): return self.h
    def x(self): return self.pos[0]
    def y(self): return self.pos[1]
    def move(self, x, y): self.pos = (int(x), int(y))
    def _bottom_y(self): return 1031 - self.height()
    def _clamp_pos(self, x, y):
        x = max(-1080, min(int(x), 1920 - self.width()))
        y = max(-545, min(int(y), 1031 - self.height()))
        return x, y
    def _screen_avail(self): return None
    def _geom(self): return None

    # --- köprüler (kayıt tutan stub'lar) ---
    def _set_locomotion(self, d):
        self._walk_dir = d
        self.loco.append(d)

    def _set_pose(self, p, reason=""):
        self.pose = p

    def _js(self, code):
        self.js.append(code)

    def _bump(self):
        pass

    def _send_motion(self, force=False):
        self.motions.append((self._hold_vx, self._hold_vy))

    def _report_screen(self, force=False):
        pass

    def _log_depth(self, now):
        pass

    def _record_pose_if_settled(self):
        pass

    def _record_pose_safe(self, pose):
        self.pose = pose

    def _apply_depth(self, force=False):
        self.h = pp.window_height(self._depth, 450, max_h=1040)
        self.heights.append(self.h)


def _bind(pet, name):
    return types.MethodType(getattr(rj.DesktopPetWindow, name), pet)


def _tick(pet, pump, clock, frames=1):
    for _ in range(frames):
        clock.t += 1 / 60.0
        pet._last_tick = clock.t - 1 / 60.0
        pump()


def main() -> int:
    real_time = rj.time
    _set_global("time", _Clock())
    _set_global("QTimer", _FakeTimer)
    try:
        clock = rj.time
        pet = _StubPet()
        handle = _bind(pet, "_handle_cmd")
        pump = _bind(pet, "_pump_moves")
        start_drop = _bind(pet, "_start_drop")

        # 1) İleri: derinlik hedefi MAX, konum hedefi yok
        handle({"op": "walk_dir", "dir": "forward"})
        check("ileri: depth_target=MAX", pet._depth_target == rj.DEPTH_MAX, f"{pet._depth_target}")
        check("ileri: konum hedefi yok", pet._walk_target is None)
        check("ileri: locomotion=forward", pet._walk_dir == "forward", f"{pet._walk_dir}")

        # 2) Pencere yüksekliği büyür, monoton, hedefte durur
        _tick(pet, pump, clock, frames=240)
        check("ileri: derinlik hedefe ulaştı", abs(pet._depth - rj.DEPTH_MAX) < 1e-3, f"{pet._depth:.3f}")
        check("ileri: yükseklik 549", pet.h == 549, f"h={pet.h}")
        check("ileri: yükseklik monoton",
              all(b >= a for a, b in zip(pet.heights, pet.heights[1:])), f"{pet.heights[:4]}...")
        check("ileri: bitince stop", pet._walk_dir == "stop", f"{pet._walk_dir}")

        # 3) Zaten hedefteyken ileri → anında dur (asılı klip yok)
        pet.loco.clear()
        handle({"op": "walk_dir", "dir": "forward"})
        check("ileri: hedefteyken stop", bool(pet.loco) and pet.loco[-1] == "stop", f"{pet.loco}")

        # 4) Geri: derinlik MIN'e iner, yükseklik 387
        handle({"op": "walk_dir", "dir": "back"})
        _tick(pet, pump, clock, frames=300)
        check("geri: derinlik hedefe ulaştı", abs(pet._depth - rj.DEPTH_MIN) < 1e-3, f"{pet._depth:.3f}")
        check("geri: yükseklik 387", pet.h == 387, f"h={pet.h}")

        # 5) Bilinmeyen yön: sessizce sağa yürümemeli
        pet.loco.clear()
        before = (pet._walk_dir, pet._walk_target, pet._depth_target)
        handle({"op": "walk_dir", "dir": "zipla"})
        check("bilinmeyen yön: durum değişmedi",
              (pet._walk_dir, pet._walk_target, pet._depth_target) == before, f"{before}")

        # 6) Sağ/sol: walk_dir no longer steps 140 px (C5 W1); side walks go through walk_to
        handle({"op": "walk_dir", "dir": "right"})
        check("sağ walk_dir: sabit adım yok", pet._walk_target is None, f"{pet._walk_target}")
        handle({"op": "walk_to", "x": pet.x() + 600})
        check("walk_to: konum hedefi var", pet._walk_target is not None, f"{pet._walk_target}")
        check("walk_to: locomotion=right", pet._walk_dir == "right")
        handle({"op": "stop"})   # from rest: nothing to brake -> immediate stop
        check("stop: hedef temizlendi", pet._walk_target is None and pet._walk_dir == "stop")

        # 7) Sürükleme sırasında derinlik DONAR
        pet._dragging = True
        pet._depth = 1.0
        pet._depth_target = rj.DEPTH_MIN
        h_before = pet.h
        _tick(pet, pump, clock, frames=30)
        check("tutma: derinlik dondu", abs(pet._depth - 1.0) < 1e-9 and pet.h == h_before,
              f"depth={pet._depth:.3f} h={pet.h}")
        pet._dragging = False
        pet._depth_target = pet._depth

        # 7b) İmleç durunca sürükleme hızı sıfıra söner (yoksa hep yatar kalır)
        pet._dragging = True
        pet._hold_vx = 1200.0
        pet._hold_vy = -800.0
        pet._last_drag_t = 0.0
        _tick(pet, pump, clock, frames=90)
        check("tutma: durunca hız söndü", abs(pet._hold_vx) < 5 and abs(pet._hold_vy) < 5,
              f"vx={pet._hold_vx:.1f} vy={pet._hold_vy:.1f}")
        pet._dragging = False
        pet._hold_vx = 0.0
        pet._hold_vy = 0.0

        # 8) Bırakma momentumu: yatay hızın yarısı
        pet._hold_vx = 1000.0
        pet._hold_vy = 0.0
        start_drop()
        check("bırakma: momentum vx=500", abs(pet._drop_vx - 500.0) < 1e-6, f"{pet._drop_vx}")
        check("bırakma: falling pozu", pet.pose == "falling", f"{pet.pose}")

        # 9) Düşme: aşağı hız → motion vy NEGATİF (saç yukarı savrulur)
        pet.h = 450
        pet.pos = (1000, 300)
        pet._drop_vy = 600.0
        pet._last_tick = clock.t
        clock.t += 1 / 60.0
        pump()
        check("düşme: motion vy negatif", bool(pet.motions) and pet.motions[-1][1] < 0,
              f"{pet.motions[-1] if pet.motions else None}")

        # 10) İniş: landing pozu + aşağı yönlü kumaş darbesi
        pet.js.clear()
        for _ in range(180):
            clock.t += 1 / 60.0
            pet._last_tick = clock.t - 1 / 60.0
            pump()
            if not pet._dropping:
                break
        check("iniş: landing pozu", pet.pose == "landing", f"{pet.pose}")
        check("iniş: düşme bitti", not pet._dropping)
        check("iniş: kumaş darbesi gönderildi",
              any("setMotion(0," in c for c in pet.js), f"{pet.js[-2:]}")
        check("iniş: tabana oturdu", pet.y() == pet._bottom_y(), f"y={pet.y()} bottom={pet._bottom_y()}")

        # 10b) Havada yakalama (canlı test 2026-11-18): düşerken tutulan Lucy, fare hiç
        # kıpırdamasa da yerinde kalmalı; eskiden _dropping açık kalıp yerçekimi sürüyordu.
        pet.pos = (1000, 100)
        pet._dropping = True
        pet._drop_vy = 300.0
        pet._drop_vx = 200.0
        _tick(pet, pump, clock, frames=6)
        check("havada: önce düşüyor", pet._dropping and pet.y() > 100, f"y={pet.y()}")
        pet._sitting = None
        pet._press_global = None
        pet._probe_grab_region = lambda _pt: None
        pet._leave_ledge = lambda _why: None
        caught_at = pet.pos
        _bind(pet, "_begin_grab")(types.SimpleNamespace(x=lambda: 1150, y=lambda: 400), clock.t, mid_air=True)
        pet._dragging = True
        check("havada: düşüş durdu", not pet._dropping and pet._drop_vy == 0.0 and pet.pose == "grabbed",
              f"dropping={pet._dropping} vy={pet._drop_vy} pose={pet.pose}")
        _tick(pet, pump, clock, frames=60)   # 1 sn, fare HİÇ kıpırdamıyor
        check("havada: elde kalır (kaymaz)", pet.pos == caught_at, f"{caught_at} -> {pet.pos}")
        pet._dropping = True                   # yarış: tutulurken düşme bayrağı yeniden açılsa bile
        pet._drop_vy = 500.0
        _tick(pet, pump, clock, frames=10)
        check("havada: tutarken yerçekimi yok", pet.pos == caught_at and not pet._dropping, f"{pet.pos}")
        pet._dragging = False
        touch_src = (ROOT / "body" / "touch.py").read_text(encoding="utf-8")
        check("havada: basınca hemen yakalar",
              'self._begin_grab(self._press_global, self._press_t, mid_air=True)' in touch_src)

        # 11) Derinlik yükseklik eşlemesi + taban sabitliği
        for d, expect in ((0.86, 387), (1.0, 450), (1.22, 549)):
            h = pp.window_height(d, 450)
            check(f"eşleme depth={d}", h == expect, f"h={h}")
    finally:
        _set_global("time", real_time)

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nTÜM PENCERE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
