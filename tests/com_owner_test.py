"""COM owner thread (`core/com_owner.py`) + the Core Audio hands on it (crash 2026-12-13: a comtypes Release during garbage
collection on the voice thread killed Lucy). Unit part: fakes only. Stress part: the REAL default audio device, read-only
(the volume is set only to the level it already has); skipped when there is no audio device or not on Windows."""
import gc
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import com_owner  # noqa: E402

PASS = 0


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


class Tracked:
    """Stands in for a COM pointer: records the thread that frees it."""
    freed_on: list = []

    def __del__(self):
        Tracked.freed_on.append(threading.current_thread().name)


def test_value_and_thread():
    names = []
    check(com_owner.run(lambda: names.append(threading.current_thread().name) or 7) == 7)
    check(names == ["com-owner"], names)
    check(com_owner.run(lambda: com_owner.run(lambda: "ic")) == "ic", "a job may call run() again (no deadlock)")


def test_locals_die_on_owner_even_on_error():
    Tracked.freed_on.clear()

    def ok():
        t = Tracked()   # noqa: F841 — a local, like the Core Audio pointers
        return 1

    def bad():
        t = Tracked()   # noqa: F841
        raise OSError("aygıt yok")

    com_owner.run(ok)
    try:
        com_owner.run(bad)
        check(False, "error must reach the caller")
    except OSError as exc:
        check("aygıt yok" in str(exc))
    gc.collect()
    check(Tracked.freed_on == ["com-owner", "com-owner"], f"freed on {Tracked.freed_on}: the traceback kept a frame")


def test_timeout():
    ev = threading.Event()
    try:
        com_owner.run(lambda: ev.wait(2.0), timeout=0.05)
        check(False, "timeout expected")
    except TimeoutError:
        check(True)
    ev.set()
    check(com_owner.run(lambda: "sonra") == "sonra", "the owner keeps working after a slow job")


def test_real_audio_stress():
    if sys.platform != "win32":
        print("  (atlandı: Windows değil)")
        return
    from core import self_knowledge
    from tools import desk_system

    try:
        start = desk_system.CoreAudio().get()
    except (OSError, ImportError, ValueError, desk_system._COMError) as exc:
        print(f"  (atlandı: ses aygıtı yok: {type(exc).__name__})")
        return
    audio = desk_system.CoreAudio()

    # regression: the endpoint-volume pointer is a single owner of an AddRef'd reference, not a ctypes.cast cycle
    def probe():
        from comtypes import CLSCTX_ALL, CoCreateInstance

        ifc = desk_system._audio_ifaces()
        dev = CoCreateInstance(ifc["clsid_enum"], ifc["enum"], CLSCTX_ALL).GetDefaultAudioEndpoint(0, 1)
        vol = desk_system._endpoint_volume(dev, ifc)
        in_cycle = any(v is vol for v in (vol._objects or {}).values()) if isinstance(vol._objects, dict) else False
        gc.collect()   # the Activate temporary is gone: our pointer must still own a live reference
        vol.AddRef()
        return in_cycle, vol.Release()

    in_cycle, refs = com_owner.run(probe)
    check(not in_cycle, "endpoint volume pointer sits in its own ctypes _objects cycle (the cast bug)")
    check(1 <= refs < 1000, f"COM refcount {refs}: the pointer does not own its reference (cast = released twice)")

    errors = []

    def worker(i):
        try:
            for _ in range(15):
                s = audio.get()
                check(0.0 <= s["level"] <= 100.0, s)
                if i == 0:
                    audio.set_level(start["level"])   # the level it already has: nothing audible changes
                if i == 1:
                    audio.devices()
                if i == 2:
                    self_knowledge._core_audio_default()
                gc.collect()   # the crash: a collection on a non-owner thread
        except Exception as exc:  # noqa: BLE001 — reported by the main thread
            errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=worker, args=(i,), name=f"stress-{i}") for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    gc.collect()
    check(not errors, errors)
    end = audio.get()
    check(abs(end["level"] - start["level"]) <= desk_system.VOLUME_TOLERANCE, (start, end))


def main():
    for fn in (test_value_and_thread, test_locals_die_on_owner_even_on_error, test_timeout, test_real_audio_stress):
        fn()
    print(f"COM SAHIBI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
