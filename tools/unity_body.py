"""Start her Unity body next to Lucy (live mode): it listens on ws://127.0.0.1:8790 and Jarvis mirrors every live
moment to it (body/unity_link.py). Stop it by closing its window.

    python tools/unity_body.py [--exe PATH] [--w 432 --h 540]
"""
import os
import subprocess
import sys

EXE = os.environ.get("LUCY_UNITY_EXE", r"C:\Users\Eraychu\LucyUnitySpike\Build\DemoV2Ink\LucyDemo.exe")


def main() -> int:
    a = sys.argv[1:]
    exe = a[a.index("--exe") + 1] if "--exe" in a else EXE
    w = a[a.index("--w") + 1] if "--w" in a else "432"
    h = a[a.index("--h") + 1] if "--h" in a else "540"
    if not os.path.exists(exe):
        print("Unity body not built:", exe)
        return 1
    log = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(exe))), "Logs", "live.log")
    subprocess.Popen([exe, "-screen-width", w, "-screen-height", h, "-screen-fullscreen", "0", "-live", "-motion",
                      "-logFile", log], cwd=os.path.dirname(os.path.dirname(os.path.dirname(exe))))
    print("Unity body started:", exe)
    return 0


if __name__ == "__main__":
    sys.exit(main())
