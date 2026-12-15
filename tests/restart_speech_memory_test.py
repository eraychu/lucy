"""Restart awareness (log audit 2026-11-29: 7 restarts -> 7 near-identical greetings).

- Lucy's own lines survive the process (`core/memory_gist`: `at` + channel/kind) and reach every speaking prompt
  (`live_voice.context_block`, consciousness `prompt_block` + `inner_voice_context`) with a human-readable age.
- The startup event states facts only (off for how long, same day, where Eray is); no instruction to greet.
- An empty / [SESSIZ] startup answer is silence: no TTS call, no fallback line.
- Nothing is suppressed in code: a line equal to a recent one is still spoken (the model decides).
No network: LLM client is fake; gist / DB are temporary.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="restart_speech_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — loads .env; keys are removed right after

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _FakeLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, **kw):
        from types import SimpleNamespace

        self.calls.append(kw)
        txt = self.answers.pop(0) if self.answers else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=txt))])


class _Speaker:
    def __init__(self):
        self.spoken = []

    def speak(self, text, block=False, interrupt=True, **k):
        self.spoken.append(text)

    def get_epoch(self):
        return 0


def _fresh_gist(name: str):
    from core import memory_gist as G

    G.GIST_PATH = TMP / f"{name}.jsonl"
    G.PROC_START = time.time()
    return G


_CHILD_WRITE = """
import sys, time
sys.path.insert(0, sys.argv[1])
from core import memory_gist as G
G.mark_session()
G.append_turn("user", "Lucy, şu videoyu sonra izleyelim.")
G.append_turn("assistant", "Tamam, akşama bırakıyorum onu.")
"""

_CHILD_READ = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
from core import memory_gist as G
from core import live_voice as LV
now = time.time() + 180
print(json.dumps({"said": LV._said_part(), "gap": G.session_gap(), "own": G.own_lines_prompt(now=now)},
                 ensure_ascii=False))
"""


def _run_child(code: str, gist: Path) -> str:
    env = {k: v for k, v in os.environ.items() if not (k.endswith("_API_KEY") or k.endswith("_API_KEYS"))}
    env.update(JARVIS_GIST_FILE=str(gist), PYTHONIOENCODING="utf-8")
    env.pop("JARVIS_REAL_DATA", None)
    r = subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120, cwd=str(TMP))
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


# ---------------------------------------------------------------- a line survives a real process restart
def restart_survives():
    gist = TMP / "restart.jsonl"
    _run_child(_CHILD_WRITE, gist)
    recs = [json.loads(x) for x in gist.read_text(encoding="utf-8").splitlines() if x.strip()]
    check(any(r.get("olay") == "kapanis" for r in recs), f"normal exit writes a shutdown marker: {recs}")
    check(all(r.get("at") for r in recs), "every record carries an epoch time")
    out = json.loads(_run_child(_CHILD_READ, gist).strip().splitlines()[-1])
    check("Tamam, akşama bırakıyorum onu." in out["said"], f"next process sees her line: {out['said']}")
    check("Tamam, akşama bırakıyorum onu." in out["own"] and "3 dk önce" in out["own"]
          and "önceki açılışta" in out["own"], f"line comes with its age + previous-start mark: {out['own']}")
    check("şu videoyu" not in out["own"], "only Lucy's own lines are in the block")
    check(out["gap"]["kapanis_at"] is not None, f"shutdown time known: {out['gap']}")


def crash_without_marker():
    G = _fresh_gist("crash")
    G.GIST_PATH.write_text(json.dumps({"at": time.time() - 4000, "role": "sistem", "olay": "kapanis", "text": ""})
                           + "\n" + json.dumps({"at": time.time() - 600, "role": "assistant", "text": "Bir bakayım."}),
                           encoding="utf-8")
    gap = G.session_gap()
    check(gap["kapanis_at"] is None and gap["son_iz_at"], f"marker older than last record = no clean shutdown: {gap}")
    G2 = _fresh_gist("empty")
    check(G2.session_gap() == {"kapanis_at": None, "son_iz_at": None}, "no record -> unknown")


def ages_readable():
    from datetime import datetime, timedelta

    from core import memory_gist as G

    now = datetime(2026, 11, 29, 10, 0).timestamp()
    check(G.age_tr(now - 30, now) == "az önce", "seconds -> az önce")
    check(G.age_tr(now - 12 * 60, now) == "12 dk önce", "minutes")
    check(G.age_tr(now - 2 * 3600, now) == "2 saat önce", "hours")
    y = (datetime(2026, 11, 29, 10, 0) - timedelta(days=1)).replace(hour=20, minute=15).timestamp()
    check(G.age_tr(y, now) == "dün akşam (20:15)", f"yesterday evening: {G.age_tr(y, now)}")
    check(G.age_tr(now - 3 * 86400, now).startswith("3 gün önce"), "days")


def speech_meta_kind():
    G = _fresh_gist("meta")
    from core import presence
    from core.mind import urges

    urges.reset_for_tests()
    presence.reset_for_tests()
    tok = urges.try_claim("seslenme")
    G.append_turn("assistant", "Hey, hâlâ orada mısın?")
    urges.release_claim(tok, spoke=True)
    urges.floor_set("eray")
    G.append_turn("assistant", "Evet, buldum.")
    urges.floor_set("bos")
    presence.note_remote("telefondan")
    G.append_turn("assistant", "Telefondan yazıyorsun galiba.")
    recs = [json.loads(x) for x in G.GIST_PATH.read_text(encoding="utf-8").splitlines()]
    check(recs[0].get("tur") == "kendiliğinden (seslenme)", f"self-initiated + urge channel: {recs[0]}")
    check(recs[1].get("tur") == "cevap" and recs[1].get("kanal") == "ses", f"reply on voice: {recs[1]}")
    check(recs[2].get("kanal") == "telefon", f"line reaching the phone: {recs[2]}")
    block = G.own_lines_prompt()
    check("kendiliğinden (seslenme)" in block and "telefona" in block, f"kind/channel reach the model: {block}")
    presence.reset_for_tests()
    urges.reset_for_tests()


# ---------------------------------------------------------------- startup event: facts, no greeting order
def startup_is_her_first_look():
    """One mind (2026-11-29): no separate opening line from a second model call; the voice loop wakes her life loop
    (`self_loop.acilis`), her own situation comes from `core/self_knowledge`."""
    from core import live_voice as LV

    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("sohbete başlıyorsun" not in src and "Buradayım, dinliyorum." not in src,
          "dialog loop has no greeting order and no canned fallback")
    check("startup_event" not in src and "_self_loop.acilis()" in src, "startup wakes her life loop, no opening call")
    check(not hasattr(LV, "startup_event") and not hasattr(LV, "_gap_fact"), "the old opening-line helpers are gone")


def block_in_prompts_and_no_suppression():
    G = _fresh_gist("prompts")
    G.GIST_PATH.write_text(json.dumps({"at": time.time() - 200, "role": "assistant",
                                       "text": "Az önce o diziden bahsetmiştim."}), encoding="utf-8")
    G.PROC_START = time.time()
    from core import live_voice as LV

    sp = _Speaker()
    fake = _FakeLLM(["Az önce o diziden bahsetmiştim."])
    with patch.object(LV, "_ds", fake), patch("jarvis_bridge.send_chat"):
        LV.speak_live_event(sp, "Eray odaya döndü", block=True)
    sys_txt = "\n".join(m["content"] for m in fake.calls[0]["messages"] if m["role"] == "system")
    check("Az önce o diziden bahsetmiştim." in sys_txt and "3 dk önce" in sys_txt and "önceki açılışta" in sys_txt,
          f"live voice system prompt carries the block with age: {sys_txt[-400:]}")
    check(sp.spoken == ["Az önce o diziden bahsetmiştim."], "an identical line is NOT suppressed by code")

    from core.nervous_system.consciousness import ConsciousnessSnapshot

    snap = ConsciousnessSnapshot(pose="stand", emotion_label="neutral")
    check("Az önce o diziden bahsetmiştim." in snap.prompt_block(), "brain turn context (prompt_block) has it")
    _sys, user = snap.inner_voice_context("spontaneous")
    check("Az önce o diziden bahsetmiştim." in user, "inner voice / call-out prompt has it")


def main():
    ages_readable()
    restart_survives()
    crash_without_marker()
    speech_meta_kind()
    startup_is_her_first_look()
    block_in_prompts_and_no_suppression()
    print(f"RESTART SPEECH MEMORY TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
