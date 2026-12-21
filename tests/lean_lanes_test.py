"""Lean lanes — the plan-time route of a memory-only request, and the PERMANENT lean pass of the lane-sensitive tests.

Why (2026-12-14): `prompt.lean` is now ON by default (OFF requires explicit `JARVIS_PROMPT_LEAN=0`), while the suite used to
run with it OFF when OFF was the default. A lean-mode regression (a fake that no longer matches the lean stream, an assertion
about the chat-lane tool list or line) must not depend on the launcher environment. Two parts:

1. `lane.lean_recall`: under lean, a plan whose only work is the memory family (`bellek`) is a chat-lane turn (her pull hands
   answer a recall inline; a write is one `need_hands` away and opens the tool lane with the family hint and scope kept). It stays
   on the tool lane for any other work, a job control / start order / follow-up, and always with the switch off (byte for byte).
2. The lean pass: the tests that drive the real `_ask_impl` / lane gate / chat-lane request run again as child processes with
   explicit `JARVIS_PROMPT_LEAN=1` (each with its own scratch state, like `tests/run_all.py`). A new lane-sensitive test joins
   `LEAN_PASS`.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="lean_lanes_logs_"))
os.environ.pop("JARVIS_PROMPT_LEAN", None)

# Tests that build a real turn (`_ask_impl`, the lane gate, the chat-lane request/line/tool list); each must pass in BOTH modes.
# They must not pin the switch themselves (a test that pops the env would make its lean pass vacuous: checked below).
LEAN_PASS = (
    "eyes_escape_test", "claims_tool_lane_test", "understanding_lane_test", "understanding_fixes2_test", "look_ahead_test",
    "devam_et_work_turn_test", "secfix1_test", "will_test", "ct1_prompts_screen_test", "critic_before_voice_test",
)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey istiyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"invalid test understanding: {over}"
    return a


def H(yetenek, eylem="hatırla", nesne=""):
    return {"eylem": eylem, "nesne": nesne, "yetenek": yetenek, "guncel": False, "kisitlar": []}


class lean:
    """`prompt.lean` on/off for a block (the env is the switch's own door)."""

    def __init__(self, on=True):
        self.on = on

    def __enter__(self):
        self.old = os.environ.get("JARVIS_PROMPT_LEAN")
        if self.on:
            os.environ["JARVIS_PROMPT_LEAN"] = "1"
        else:
            os.environ["JARVIS_PROMPT_LEAN"] = "0"

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop("JARVIS_PROMPT_LEAN", None)
        else:
            os.environ["JARVIS_PROMPT_LEAN"] = self.old


def test_a_memory_only_plan_goes_to_the_chat_lane_under_lean():
    from core.turn import lane

    recall = A(hedefler=[H("bellek", "hatırla", "dünkü konuşma")])
    with lean(False):
        p = lane.turn_plan(recall, peek=True)
        check(p.lane == "tool" and p.families == ("bellek",), f"off: today's tool lane ({p.lane}, {p.families})")
    with lean(True):
        p = lane.turn_plan(recall, peek=True)
        check(p.lane == "chat" and p.families == ("bellek",), f"lean: chat lane, the family kept as scope ({p.lane}, {p.families})")
        check(p.route_info()["needs_tools"] is False, "lean: the route says no tools")
        check("remember_fact" in p.as_policy()["hint"], "lean: after a `need_hands` escape the family hint is still there")


def test_the_plan_time_path_builds_the_turn_in_the_chat_lane():
    import threading

    from core.turn.pipeline import plan_turn

    ev = threading.Event()
    ev.set()
    box = {"ev": ev, "anlam": A(hedefler=[H("bellek", "hatırla", "geçen hafta")])}
    with lean(True):
        tp = plan_turn("geçen hafta ne konuştuk", anlam_box=box)
        check(tp.lane == "chat" and not tp.needs_tools and not tp.speculative, f"lean: chat lane at plan time ({tp.lane})")
        check(tp.capability.families == ("bellek",), "the plan keeps its scope for a later `need_hands`")
    with lean(False):
        tp = plan_turn("geçen hafta ne konuştuk", anlam_box=box)
        check(tp.lane == "tool" and tp.needs_tools, f"off: the tool lane as before ({tp.lane})")


def test_other_work_and_job_controls_keep_the_tool_lane():
    from core.turn import lane

    with lean(True):
        mixed = A(hedefler=[H("bellek", "hatırla"), H("dosya", "oku", "not.txt")])
        check(lane.turn_plan(mixed, peek=True).lane == "tool", "memory + files: the tool lane")
        web = A(hedefler=[H("bellek", "hatırla")], guncel_bilgi_gerekir=True)
        check(lane.turn_plan(web, peek=True).lane == "tool", "memory + fresh information (web): the tool lane")
        forget_all = A(hedefler=[H("unutma", "unut", "her şey")])
        check(lane.turn_plan(forget_all, peek=True).lane == "tool", "forgetting ALL memory is its own family: the tool lane")
        order = A(hedefler=[{**H("bellek", "hatırla"), "sonra_is_id": None, "oncelik": "hemen"}])
        check(lane.turn_plan(order, peek=True).lane == "tool", "a start-order goal: the tool lane")
        chat = A(hedefler=[])
        check(lane.turn_plan(chat, peek=True).lane == "chat", "plain talk stays chat")


def test_the_lean_block_states_the_memory_hands_as_a_fact():
    from core.turn import lean_context

    with lean(True):
        fact = lean_context.memory_fact(A(hedefler=[H("bellek", "hatırla")]))
        check(fact.startswith("[BELLEK İŞİ]") and "need_hands" in fact and "kayıt numarası" in fact,
              f"the fact names the write door and the honesty rule: {fact[:120]}")
        check(lean_context.memory_fact(A(hedefler=[H("dosya", "oku")])) == "", "no memory work: no line")
        check(lean_context.memory_fact(None) == "", "no understanding: no line")


def test_the_lean_pass_does_not_pin_the_switch_itself():
    for name in LEAN_PASS:
        src = (ROOT / "tests" / f"{name}.py").read_text(encoding="utf-8")
        check(re.search(r"environ\.pop\(\s*[\"']JARVIS_PROMPT_LEAN", src) is None
              and "JARVIS_PROMPT_LEAN" not in src.replace("JARVIS_PROMPT_LEAN=1", ""),
              f"{name} pins the switch: its lean pass would be vacuous")


def _run_lean(name: str) -> tuple[str, int, str]:
    tmp = Path(tempfile.mkdtemp(prefix=f"lean_pass_{name}_"))
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("JARVIS_") and k.endswith("_FILE"):   # own scratch state: the lean children run side by side
            env[k] = str(tmp / (k.lower() + ".json"))
    env.update({"JARVIS_PROMPT_LEAN": "1", "PYTHONIOENCODING": "utf-8", "JARVIS_AUDIO_MODE": "headphones",
                "JARVIS_CALL_SENSE": "0", "JARVIS_LOG_DIR": str(tmp / "logs")})
    try:
        r = subprocess.run([sys.executable, str(ROOT / "tests" / f"{name}.py")], cwd=str(ROOT), env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300, stdin=subprocess.DEVNULL)
        tail = "\n".join([ln for ln in (r.stdout + "\n" + r.stderr).splitlines() if ln.strip()][-6:])
        return name, r.returncode, tail
    finally:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)


def test_the_lane_sensitive_tests_pass_under_lean():
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(_run_lean, LEAN_PASS))
    for name, rc, tail in results:
        check(rc == 0, f"{name} under JARVIS_PROMPT_LEAN=1: rc={rc}\n{tail}")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok  ", name)
    print(f"lean_lanes_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
