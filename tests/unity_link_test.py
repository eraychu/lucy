"""body/unity_link: avatar payloads -> Unity actor commands, over a real local WebSocket (a fake body on a free port)."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    print(line)
    if not cond:
        FAILS.append(line)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main() -> int:
    from websockets.sync.server import serve

    port = free_port()
    os.environ["LUCY_UNITY_BODY_URL"] = f"ws://127.0.0.1:{port}/"
    os.environ["LUCY_UNITY_BODY"] = "1"
    got: list[dict] = []

    def handler(ws):
        for m in ws:
            got.append(json.loads(m))

    srv = serve(handler, "127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    from body import unity_link as u
    u.URL = os.environ["LUCY_UNITY_BODY_URL"]
    u.mirror({"type": "lip_sync", "value": 0.3})          # starts the link
    for _ in range(40):
        if u.connected:
            break
        time.sleep(0.1)
    check("connects to a running body", u.connected)

    u.mirror({"type": "state", "value": "listening"})
    u.mirror({"type": "lip_sync", "value": 0.5})            # ignored: the body reads the wav itself
    u.mirror({"type": "state", "value": "idle"})            # he stopped talking: hush + nod
    u.mirror({"type": "state", "value": "thinking"})
    u.mirror({"type": "emotion", "value": "shy"})
    u.mirror({"type": "action", "id": "bashful"})
    u.mirror({"type": "action", "id": "cartwheel"})         # no Unity counterpart: nothing
    wav = ROOT / "tests" / "_unity_link_probe.wav"
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes(b"\0\0" * 4410)
    u.say_bytes(wav.read_bytes(), "happy")
    wav.unlink()
    time.sleep(0.5)
    cmds = [g["a"]["cmd"] + ":" + str(g["a"].get("v", "")) for g in got]
    check("every message is an actor command", all(g.get("cmd") == "actor" for g in got), str(len(got)))
    check("listen, hush, nod, think in order",
          cmds[:4] == ["state:listen", "hush:", "nod:", "state:think"], str(cmds[:4]))
    check("shy emotion -> soft happy face", "mood:happy" in cmds, str(cmds))
    check("bashful -> shy reaction", "react:shy" in cmds)
    check("no command for an action the body lacks", not any("cartwheel" in c for c in cmds))
    say = [g["a"] for g in got if g["a"]["cmd"] == "say"]
    check("a spoken clip arrives as a readable wav path", len(say) == 1 and os.path.exists(say[0]["wav"]),
          str(say[:1]))
    check("lip sync is not forwarded", not any(c.startswith("lip") for c in cmds))
    srv.shutdown()
    print(f"{'FAIL' if FAILS else 'OK'}: {len(FAILS)} failed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
