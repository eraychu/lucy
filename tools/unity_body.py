"""Start her Unity body by hand (Lucy normally starts it herself: body/unity_link.launch). LUCY_UNITY_BODY=0 turns
the Unity body off; then the web avatar is her only body.

    python tools/unity_body.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from body import unity_link  # noqa: E402

if __name__ == "__main__":
    ok = unity_link.launch()
    print("Unity body started" if ok else "not started (off, already running, or not built: %s)" % unity_link.EXE)
    if ok:
        time.sleep(1.0)
        unity_link._proc["p"].wait()   # atexit would end the body with this script: stay until its window closes
