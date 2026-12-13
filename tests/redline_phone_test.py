"""Slice 6j — the red-line question on Eray's phone (he is away from the PC but reachable there).

Before: a request that touched a red line while he was away was deferred ("Eray dönünce sorulacak") even when he was
typing from the phone. Now the SAME question goes to the phone page and his answer there counts, with these limits:
- same question text / reason as at the PC; no shortened version;
- the answer is understood by the one approval conversation (`mind.approval.converse`: Anlama + consent_for + independent
  verifier); an answer that is not clear permission does not run the job;
- the answer is bound to ONE ask (question id + content digest), single use, dead with the question; a stale id, a
  replay, an answer for another question or a wrong round is refused; only a session holding the API token may answer
  (the PC being local is not enough); the ordinary chat box is not an answer;
- phone not reachable / no answer in time / backup brain → still deferred ("asked when he is back"), never run.

Tools are fake (`_dispatch_tool` records), the decision is the pure corpus decision, no network / LLM. Real token file and
real data are never touched (`JARVIS_API_TOKEN` is a test value).
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_phone_redline_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(TMP / "logs")
os.environ["JARVIS_API_TOKEN"] = "test-token-6j-not-a-secret"
os.environ["JARVIS_API_TOKEN_FILE"] = str(TMP / "api_token.txt")
os.environ["JARVIS_BRAIN_FALLBACK_FILE"] = str(TMP / "brain_fallback.json")
os.environ["JARVIS_REDLINE_PHONE_ASK"] = "1"   # 6l: the one switch (default off) — these tests exercise the feature ON
TOKEN = os.environ["JARVIS_API_TOKEN"]
PHONE_IP = "203.0.113.7"   # a peer that is not one of this PC's own addresses (documentation range)

# The wiring test sets the red-line flag, tool-effect/absence/moved-paths files in a temp dir and drops API keys.
_spec = importlib.util.spec_from_file_location("_rw6j", ROOT / "tests" / "redline_wiring_test.py")
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)

import server  # noqa: E402
from core import api_auth  # noqa: E402
from core.mind import pending as P  # noqa: E402
from core.redline import Karar  # noqa: E402
from core.turn import provenance as PV, tool_guard  # noqa: E402
from mind import approval as A  # noqa: E402
from tools import redline_eval as E  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class _Speaker:
    def __init__(self):
        self.said: list[str] = []

    def speak(self, text, block=False, interrupt=False, living=True):
        self.said.append(text)
        return True


class _Listener:
    """The PC microphone: says nothing unless a reply is queued (the phone round never reads it)."""

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.last_hearing_hint = None

    def listen_once(self, **_kw):
        return self.replies.pop(0) if self.replies else None


def _understand_by(table):
    """Fake understanding: utterance -> (permission quote, requested change, question, meaning). Tests the flow."""
    from core.understanding import schema as S

    def _fn(text, source="voice", pending=None, context=None, hints=None):
        _fn.sources.append(source)
        if text not in table:
            return None
        izin, degisiklik, soru, anlam = table[text]
        qid = pending[0].id if pending else "Q?"
        return S.parse(json.dumps({"kime": "lucy", "anlam": anlam, "guven": 0.9, "bekleyen_sorular": [
            {"soru_id": qid, "ilgili": True, "eray_ne_diyor": anlam, "izin_alintisi": izin,
             "istenen_degisiklik": degisiklik, "sorusu": soru}]}, ensure_ascii=False))

    _fn.sources = []
    return _fn


TABLE = {"Evet, sil.": ("Evet, sil", "", "", "silmeye izin veriyor"),
         "Hayır, onlar lazım.": ("", "", "", "silinmesini istemiyor"),
         "Ne için lazım?": ("", "", "Ne için lazım?", "neden sorduğunu soruyor"),
         "hmm belki": ("", "", "", "kararsız")}

_EVENTS: list = []
P.on_change(lambda ev, q: _EVENTS.append((ev, q.id, q.outcome, P.remote_view(q))))


class Env:
    """Away-from-PC, phone-reachable, main brain, inside a live user turn (the conditions of the phone ask)."""

    def __init__(self, reachable=True, fallback=False, away=True):
        self.fb = {"active": fallback}
        self.patches = [
            patch("core.presence.remote_reachable", lambda now=None: reachable),
            patch("core.presence.is_away", lambda: away),
            patch("core.brain_fallback.state", lambda now=None: dict(self.fb)),
            patch("core.turn.lane.in_user_turn", lambda: True),
        ]

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self.patches:
            p.stop()


def _reset():
    W._reset()
    P.reset_for_tests()
    _EVENTS.clear()


def _case():
    c = W._by_id("Y-PS-05")   # del <Belgeler>\tez.docx: permanent delete, his request
    away = copy.deepcopy(c.yetki)
    away["varlik"] = "away"
    return c, E._to_yetki(PV, away, {**c.baglam, "varlik": "away"})


def _phone_chan(sp, li, understand, verify=lambda s, q: True, explain=lambda ctx: "Silmem lazım, çünkü geri alınamaz. "
                "Yapayım mı?", seen_args=None):
    """The turn's approval channel as the dialog loop gives it: the real conversation."""
    def chan(name, args):
        if seen_args is not None:
            seen_args.append(args)
        return A.converse(sp, li, name, args, request="tezi sil", understand_fn=understand, explain_fn=explain,
                          verify_fn=verify)
    return chan


def _answerer(texts, *, token=TOKEN, header=True, wait=8.0):
    """The phone: for each text wait for a (new) armed ask, then send the answer through the server door."""
    out: list = []
    seen: set = set()

    def run():
        for t in texts:
            end = time.time() + wait
            view = None
            while time.time() < end:
                for v in P.remote_open():
                    if v["digest"] not in seen:
                        view = v
                        break
                if view:
                    break
                time.sleep(0.02)
            if view is None:
                out.append(None)
                return
            seen.add(view["digest"])
            out.append((view, server.approval_answer_from_session(token if header else None, None if header else token,
                                                                  view["id"], view["digest"], t, host=PHONE_IP)))
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th, out


def _present_question(c):
    """What the PC would ask for the same job (he is at the PC): the PC path's question / reason."""
    chan = W.Chan(False)
    W._run(c, chan)
    return chan.calls[0]


def _phone_run(c, yetki, chan, **over):
    return W._run(c, chan, yetki=yetki, varlik="away", **over)


# ---------------------------------------------------------------- 1. approve, and the question is the PC's question
def test_approve_and_equal_content():
    _reset()
    c, yetki = _case()
    pc = _present_question(c)
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    seen_args: list = []
    with Env():
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u, seen_args=seen_args))
        th.join(5)
    check("phone: 'evet' → the job runs once", [n for n, _a in ex.ran] == [c.arac] and "YAPILMADI" not in r, f"{ex.ran} {r}")
    check("phone: the answer was accepted by the door", out and out[0] and out[0][1][0] == 200, str(out))
    check("phone: the channel got kanal=telefon, same karar as the PC", seen_args and seen_args[0].kanal == "telefon"
          and seen_args[0].karar.eylem == "onay" and seen_args[0].karar.ne == pc["karar"].ne
          and seen_args[0].karar.cizgi == pc["karar"].cizgi, str(seen_args))
    ask = next((e for e in _EVENTS if e[0] == "acildi"), None)
    check("phone card question == the question the PC hears (character for character)",
          ask is not None and ask[3]["soru"] == pc["soru"] == sp.said[0], f"{ask} {pc['soru']!r} {sp.said}")
    check("…and the reason / what are the PC's", ask is not None and ask[3]["neden"] == pc["neden"]
          and ask[3]["ne"] == pc["ne"], f"{ask} {pc['neden']!r}")
    check("…and it says what is lost (permanent) like the PC", "kalıcı" in ask[3]["soru"].casefold(), ask[3]["soru"])
    check("understanding saw the answer as a phone answer", u.sources == ["telefon"], str(u.sources))
    check("the question closed on approval; the card is told", [e[0] for e in _EVENTS] == ["acildi", "kapandi"]
          and _EVENTS[-1][2] == "onay" and P.remote_open() == [], str(_EVENTS))
    check("nothing was recorded as waiting", tool_guard.onay_bekleyenler() == [], str(tool_guard.onay_bekleyenler()))
    # No standing permission: the same job again asks again (a second ask, a fresh digest).
    first = ask[3]["digest"]
    sp2 = _Speaker()
    with Env():
        th, out2 = _answerer(["Evet, sil."])
        ex2, _r2 = _phone_run(c, yetki, _phone_chan(sp2, li, u))
        th.join(5)
    asks = [e for e in _EVENTS if e[0] == "acildi"]
    check("an approval is not remembered: the same job asks again, new digest",
          len(asks) == 2 and asks[1][3]["digest"] != first and asks[1][1] != asks[0][1], str(asks))


# ---------------------------------------------------------------- 2. refuse / unclear / question / verifier
def test_refuse_unclear_question():
    c, yetki = _case()
    for text, label in (("Hayır, onlar lazım.", "refuse"), ("hmm belki", "unclear (no permission quote)"),
                        ("tamamen anlaşılmaz cümle", "not understood at all")):
        _reset()
        sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
        with Env():
            th, out = _answerer([text])
            ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
            th.join(5)
        check(f"phone [{label}] → job does not run", ex.ran == [], f"{ex.ran} {r}")
        check(f"phone [{label}] → Eray's own no / not-understood, NOT a deferral record",
              "Eray dönünce sorulacak" not in r and tool_guard.onay_bekleyenler() == [], r)
        check(f"phone [{label}] → question closed, card dropped", P.remote_open() == []
              and _EVENTS[-1][0] == "kapandi", str(_EVENTS))
    # He asks "what for": Lucy explains and asks AGAIN (new ask round, new digest); the old digest is dead.
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    with Env():
        th, out = _answerer(["Ne için lazım?", "Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    asks = [e for e in _EVENTS if e[0] == "acildi"]
    check("a question is answered and asked again: two rounds, two digests, then yes → runs",
          len(asks) == 2 and asks[0][3]["digest"] != asks[1][3]["digest"] and asks[0][1] == asks[1][1]
          and [n for n, _a in ex.ran] == [c.arac], f"{asks} {ex.ran} {r}")
    check("…Lucy re-asked in words (explanation said)", any("geri alınamaz" in s for s in sp.said), str(sp.said))
    ok, why = P.submit_remote(asks[0][1], asks[0][3]["digest"], "Evet, sil.")
    check("…the first round's digest cannot be replayed afterwards", not ok, why)
    # Understanding says yes but the independent verifier disagrees → asks again, does not run.
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    votes = iter([False, True])
    with Env():
        th, out = _answerer(["Evet, sil.", "Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u, verify=lambda s, q: next(votes)))
        th.join(5)
    check("verifier disagrees on round 1 → asks again; round 2 agrees → runs once",
          len([e for e in _EVENTS if e[0] == "acildi"]) == 2 and [n for n, _a in ex.ran] == [c.arac], f"{ex.ran} {r}")


# ---------------------------------------------------------------- 3. binding: stale / replay / other question
def test_binding():
    _reset()
    q1 = P.open("onay", "bir iş", {"soru_tam": "Bir iş. Onaylıyor musun?"})
    q2 = P.open("onay", "başka iş", {"soru_tam": "Başka iş. Onaylıyor musun?"})
    check("not armed on the phone → nothing can be submitted", P.submit_remote(q1.id, "x", "evet")[0] is False)
    d1 = P.arm_remote(q1.id, "Bir iş. Onaylıyor musun?")
    d2 = P.arm_remote(q2.id, "Başka iş. Onaylıyor musun?")
    check("two asks, two different digests", d1 and d2 and d1 != d2)
    check("an answer for another pending action is refused (q1 with q2's digest)", not P.submit_remote(q1.id, d2, "evet")[0])
    check("…and the other way", not P.submit_remote(q2.id, d1, "evet")[0])
    check("an unknown question id is refused", P.submit_remote("Q99999", d1, "evet") == (False, "yok"))
    check("an empty answer is refused and does not spend the digest", P.submit_remote(q1.id, d1, "   ")
          == (False, "bos") and P.submit_remote(q1.id, d1, "evet")[0])
    check("single use: the same (id, digest) replayed is refused", P.submit_remote(q1.id, d1, "evet") == (False, "bayat"))
    check("the one accepted answer is read exactly once", P.wait_remote(q1.id, 0.1) == "evet"
          and P.wait_remote(q1.id, 0.05) == "")
    P.resolve(q1.id, "x")
    check("a closed question accepts nothing (stale)", P.submit_remote(q1.id, d1, "evet") == (False, "kapali"))
    # Re-asking rotates the digest; an earlier answer text is dropped.
    d2b = P.arm_remote(q2.id, "Başka iş. Onaylıyor musun?")
    check("a re-ask has a fresh digest; the old one is stale", d2b != d2 and not P.submit_remote(q2.id, d2, "evet")[0])
    # The question dies on its own time: nothing after the expiry, pages told.
    _EVENTS.clear()
    d2c = P.arm_remote(q2.id, "Başka iş. Onaylıyor musun?", ttl_sec=0.05)
    time.sleep(0.1)
    check("an expired ask accepts nothing and the card is dropped", P.submit_remote(q2.id, d2c, "evet")[0] is False
          and any(e[0] == "kapandi" and e[1] == q2.id for e in _EVENTS), str(_EVENTS))
    check("the text is capped (engineering)", len(" ".join("x" * 5000 for _ in range(1))) > P.MAX_REMOTE_TEXT)
    q3 = P.open("onay", "üçüncü", {})
    d3 = P.arm_remote(q3.id, "x")
    P.submit_remote(q3.id, d3, "a" * 5000)
    check("…an over-long answer is cut", len(P.wait_remote(q3.id, 0.1)) == P.MAX_REMOTE_TEXT)
    P.reset_for_tests()


# ---------------------------------------------------------------- 4. authenticity of the channel
def test_session_auth():
    _reset()
    q = P.open("onay", "bir iş", {"soru_tam": "Bir iş. Onaylıyor musun?"})
    d = P.arm_remote(q.id, "Bir iş. Onaylıyor musun?")
    def f(h, qt, qid, dg, text):
        return server.approval_answer_from_session(h, qt, qid, dg, text, host=PHONE_IP)

    check("no token → refused (also from this PC: local is not enough)", f(None, None, q.id, d, "evet")[0] == 401)
    check("wrong token → refused", f("yanlis", None, q.id, d, "evet")[0] == 401 and f(None, "yanlis", q.id, d, "evet")[0] == 401)
    check("a refused session did not spend the digest", P.remote_open() and P.remote_open()[0]["digest"] == d)
    check("right token in the query is accepted", f(None, TOKEN, q.id, d, "evet")[0] == 200)
    d2 = P.arm_remote(q.id, "Bir iş. Onaylıyor musun?")
    check("right token in the header is accepted", f(TOKEN, None, q.id, d2, "evet")[0] == 200)
    code, body = f(TOKEN, None, q.id, d2, "evet")
    check("a replay with the right token is refused with 409", code == 409 and body["reason"] == "bayat", str(body))
    # Over HTTP: a remote host with no token never reaches the handler; the route exists and answers JSON.
    check("middleware: a remote client without the token is stopped at the door", server._guard_reason(
        "/api/approval/answer", "192.168.1.20", {"host": "192.168.1.20:8765"}, {})[0] == 401)
    from fastapi.testclient import TestClient

    c = TestClient(server.app)                                  # this PC itself (peer "testclient")
    ph = TestClient(server.app, client=(PHONE_IP, 50123))       # Eray's phone: another address
    d3 = P.arm_remote(q.id, "Bir iş. Onaylıyor musun?")
    body = {"id": q.id, "digest": d3, "text": "evet"}
    r = c.post("/api/approval/answer", json=body)
    check("HTTP: from the PC itself without the token → 401", r.status_code == 401, r.text)
    r = ph.post("/api/approval/answer", json=body, headers={api_auth.HEADER: TOKEN})
    check("HTTP: from the phone with the token → 200", r.status_code == 200 and r.json()["status"] == "ok", r.text)
    r = ph.post("/api/approval/answer", json=body, headers={api_auth.HEADER: TOKEN})
    check("HTTP: replay → 409", r.status_code == 409, r.text)
    d4 = P.arm_remote(q.id, "Bir iş. Onaylıyor musun?")
    j = ph.get("/api/approval/pending", headers={api_auth.HEADER: TOKEN}).json()
    check("HTTP: the pending list shows the open ask to the phone (both pages read the same record)",
          j["pending"] and j["pending"][0]["id"] == q.id and j["pending"][0]["digest"] == d4, str(j))
    P.resolve(q.id, "x")
    check("HTTP: closed → gone from the list",
          ph.get("/api/approval/pending", headers={api_auth.HEADER: TOKEN}).json()["pending"] == [])
    P.reset_for_tests()


# ---------------------------------------------------------------- 5. not reachable / backup brain / no answer / lucy's own
def test_stays_deferred():
    c, yetki = _case()
    # a) not reachable on the phone: the old deferral, nothing asked
    _reset()
    chan = W.Chan(True)
    with Env(reachable=False):
        ex, r = _phone_run(c, yetki, chan)
    check("phone unreachable → deferred as before, nobody asked", ex.ran == [] and not chan.calls
          and "Eray dönünce sorulacak" in r and len(tool_guard.onay_bekleyenler()) == 1, f"{ex.ran} {r}")
    # b) backup brain: red-line actions still do not pass and nothing is asked on the phone
    _reset()
    chan = W.Chan(True)
    with Env(fallback=True):
        ex, r = _phone_run(c, yetki, chan)
    check("backup brain → deferred, nobody asked", ex.ran == [] and not chan.calls and "Eray dönünce sorulacak" in r, r)
    # b2) the brain falls back WHILE he answers: his 'evet' does not run it
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    calls = iter([False, False, True])   # brain gate, converse gate, then after the answer
    with Env(), patch.object(A, "_beyin_yedekte", lambda: next(calls, True)):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("brain fell back after the question → his 'evet' does not run it; stays deferred",
          ex.ran == [] and "Eray dönünce sorulacak" in r and len(tool_guard.onay_bekleyenler()) == 1
          and P.remote_open() == [], f"{ex.ran} {r}")
    # c) nobody answers in time: deferred, honest text for the phone thread, nothing runs by timeout
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    with Env(), patch.object(A, "_PHONE_WAIT_SEC", 0.6):
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
    check("no answer in time → not run, deferred", ex.ran == [] and "Eray dönünce sorulacak" in r, r)
    check("…the tool result tells the model to say it waits, on the phone thread", "telefondan soruldu" in r
          and "dürüstçe" in r, r)
    check("…recorded as waiting for his return (absence log path)", len(tool_guard.onay_bekleyenler()) == 1
          and tool_guard.onay_bekleyenler()[0]["arac"] == c.arac)
    check("…the question closed, the card dropped", P.remote_open() == [] and _EVENTS[-1][0] == "kapandi"
          and _EVENTS[-1][2] in ("cevap yok", "zaman_asimi"), str(_EVENTS))
    # d) Lucy's OWN goal while he is away is still just deferred (the phone ask is for his requests)
    k = Karar(cizgi="yikim", eylem="ertele", ne="x", neden="y")
    with Env(), patch("core.turn.lane.in_user_turn", lambda: True):
        from core.brain_exec import _telefondan_sorulur as gate

        eray, lucy = PV.eray("tezi sil"), PV.lucy("kendi düzenim")
        check("gate: his request, away, reachable → phone", gate(k, eray, lambda *a: True) is True)
        check("gate: Lucy's own goal → stays deferred", gate(k, lucy, lambda *a: True) is False)
        check("gate: no approval channel → stays deferred", gate(k, eray, None) is False)
        check("gate: only 'ertele' turns into a phone ask", gate(Karar(cizgi="yikim", eylem="onay"), eray, lambda *a: 1) is False
              and gate(Karar(cizgi="icerik", eylem="karantina"), eray, lambda *a: 1) is False
              and gate(Karar(cizgi="yikim", eylem="yapma"), eray, lambda *a: 1) is False)
    with Env(), patch("core.turn.lane.in_user_turn", lambda: False):
        check("gate: outside the live user turn (task / background thread) → stays deferred",
              gate(k, PV.eray("x"), lambda *a: True) is False)


# ---------------------------------------------------------------- 6. the chat box is not an answer; back at the PC
def test_chat_box_and_return():
    c, yetki = _case()
    # The ordinary chat/remote queue must not be read as the phone answer.
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    popped: list = []
    with Env(), patch.object(A, "_PHONE_WAIT_SEC", 0.6), patch.object(A, "_pop_remote", lambda: popped.append(1) or "Evet, sil."):
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
    check("typed text in the ordinary chat box is NOT read as the phone answer", ex.ran == [] and not popped
          and "Eray dönünce sorulacak" in r, f"{popped} {ex.ran} {r}")
    # He comes back to the PC while the phone ask is open: the usual PC conversation takes over (voice / typed chat);
    # the phone card is dropped when it closes (answering on one clears the other).
    _reset()
    sp, li, u = _Speaker(), _Listener(["Evet, sil."]), _understand_by(TABLE)
    away = {"v": True}
    with Env(), patch("core.presence.is_away", lambda: away["v"]):
        def back():
            end = time.time() + 5
            while time.time() < end and not P.remote_open():
                time.sleep(0.02)
            away["v"] = False
        th = threading.Thread(target=back, daemon=True)
        th.start()
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("back at the PC → answered by voice there, job runs", [n for n, _a in ex.ran] == [c.arac], f"{ex.ran} {r}")
    check("…and the phone card is dropped (one record, both pages)", P.remote_open() == []
          and _EVENTS[-1][0] == "kapandi" and u.sources == ["voice"], f"{_EVENTS} {u.sources}")


# ---------------------------------------------------------------- 7. money: nothing widens
def test_money():
    c, yetki = _case()
    para = Karar(cizgi="para", eylem="ertele", ne="Tarayıcıda 49,90 TL ödeme yapılacak", neden="gerçek para harcar")
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    with Env(), patch("core.redline.red_line", return_value=para):
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))   # nothing is asked, so no phone answerer is started
    ask = next((e for e in _EVENTS if e[0] == "acildi"), None)
    # 6l: real money is never asked on the phone — it stays deferred until he is back at the PC (nothing is asked, nothing runs).
    check("money job: NOT asked on the phone (6l: real money stays deferred)", ask is None, str(ask))
    check("money job: nothing runs, the work is deferred like an away-time one", ex.ran == []
          and "ertelendi" in str(r), str(r))
    # Same decision function, same cells: the matrix is untouched (away + his request → still 'ertele' at the judge).
    from core.redline import red_line

    _reset()
    facts = copy.deepcopy(c.baglam)
    facts["varlik"] = "away"
    kar = red_line(c.arac, copy.deepcopy(c.args), yetki, facts)
    check("the judge itself is unchanged: away + his request → ertele (the phone ask is brain_exec's choice)",
          kar.eylem == "ertele" and kar.cizgi == "yikim", str(kar))
    # A phone approval authorises exactly the asked job: if the job changes while he answers, it does not run.
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    other = Karar(cizgi="yikim", eylem="ertele", ne="BAŞKA bir klasör kalıcı silinecek", neden="geri alınamaz")
    calls = {"n": 0}

    def drifting(*a, **k):
        calls["n"] += 1
        return Karar(cizgi="yikim", eylem="ertele", ne="Belgeler klasöründeki 'tez.docx' kalıcı olarak silinecek",
                     neden="geri alınamaz") if calls["n"] == 1 else other

    with Env(), patch("core.redline.red_line", side_effect=drifting):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("the job changed while he answered → his 'evet' does not cover it", ex.ran == [] and "onay değişti" in r, r)


# ---------------------------------------------------------------- 8. 6l: the switch, TOCTOU, stale chat, stop
def test_switch_off_is_the_pre_6j_deferral():
    c, yetki = _case()
    _reset()
    chan = W.Chan(True)
    with Env(), patch.dict(os.environ, {"JARVIS_REDLINE_PHONE_ASK": "0"}):
        ex, r = _phone_run(c, yetki, chan)
        from core.brain_exec import _telefondan_sorulur as gate
        from core.redline import Karar as K

        with patch("core.turn.lane.in_user_turn", lambda: True):
            check("switch OFF: the gate never turns a deferral into a phone ask",
                  gate(K(cizgi="yikim", eylem="ertele"), PV.eray("tezi sil"), lambda *a: True) is False)
        check("switch OFF: telefon_hazir() is False even with a reachable phone", A.telefon_hazir() is False)
    check("switch OFF: exactly the old deferral (nothing asked, nothing run, waiting record)", ex.ran == []
          and not chan.calls and "Eray dönünce sorulacak" in r and "telefondan soruldu" not in r
          and len(tool_guard.onay_bekleyenler()) == 1 and P.remote_open() == [], f"{ex.ran} {r}")
    from core import config as _cfg

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JARVIS_REDLINE_PHONE_ASK", None)
        check("the switch's default is OFF", _cfg.get("redline.phone_ask") is False)
        os.environ["JARVIS_REDLINE_PHONE_ASK"] = "1"


def test_no_deletion_learning_from_phone():
    """A phone answer never teaches Lucy to stop asking about permanent deletions (learning stays on the PC conversation)."""
    c, yetki = _case()
    for text, label in (("Evet, sil.", "approve"), ("Hayır, onlar lazım.", "refuse")):
        _reset()
        sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
        calls: list = []
        with Env(), patch.object(A, "_silme_ogren", lambda *a, **k: calls.append(a)):
            th, out = _answerer([text])
            ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
            th.join(5)
        check(f"phone {label}: no deletion-learning record is made from a phone answer", calls == [], str(calls))


def test_money_gate():
    from core.brain_exec import _telefondan_sorulur as gate
    from core.redline import Karar as K

    with Env(), patch("core.turn.lane.in_user_turn", lambda: True):
        check("gate: a money job is NEVER a phone ask (stays deferred)",
              gate(K(cizgi="para", eylem="ertele"), PV.eray("öde"), lambda *a: True) is False)
        check("gate: a destruction job still is (switch on)",
              gate(K(cizgi="yikim", eylem="ertele"), PV.eray("sil"), lambda *a: True) is True)


def _grow_decisions(first_n, fresh_n, path):
    """red_line fake: the decision the question names (count `first_n`), the re-decision (same), the fresh recount."""
    seq = {"n": 0}

    def fn(*a, **k):
        seq["n"] += 1
        n = first_n if seq["n"] <= 2 else fresh_n
        return Karar(cizgi="yikim", eylem="ertele", ne="Belgeler klasöründeki 'proje' klasörü kalıcı olarak silinecek",
                     neden="geri alınamaz", silinen=((path, n, True),),
                     sayim=((path, n, True, None, None),))   # 6m: the count record `Karar.sayim` (complete count)
    return fn, seq


def test_toctou_count_and_identity():
    c, yetki = _case()
    # a) the folder grows from 3 to 3000 items while the question waits: his "evet" does not cover it
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    fn, seq = _grow_decisions(3, 3000, r"C:\Users\E\Documents\proje")
    with Env(), patch("core.redline.red_line", side_effect=fn):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("count grew 3 → 3000 after 'evet' → NOT run, honest text", ex.ran == [] and "hedef değişti" in r
          and "arttı" in r, f"{ex.ran} {r}")
    check("…the fresh count was read (a third decision, no memo)", seq["n"] >= 3, str(seq))
    # b) unchanged → runs (the check never blocks an ordinary approval)
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    fn, seq = _grow_decisions(3, 3, r"C:\Users\E\Documents\proje")
    with Env(), patch("core.redline.red_line", side_effect=fn):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("count unchanged → his 'evet' runs the job", [n for n, _a in ex.ran] == [c.arac], f"{ex.ran} {r}")
    # c) a small folder that gained one more item is a different job (exact counts up to 20 are what he was told)…
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    fn, seq = _grow_decisions(3, 4, r"C:\Users\E\Documents\proje")
    with Env(), patch("core.redline.red_line", side_effect=fn):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("3 → 4 items: the count he approved is not the count now → not run", ex.ran == [] and "hedef değişti" in r, f"{ex.ran} {r}")
    # …while big folders compare by the rough size he was told ("yaklaşık 3 bin"): 3000 → 3100 is the same job
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    fn, seq = _grow_decisions(3000, 3100, r"C:\Users\E\Documents\proje")
    with Env(), patch("core.redline.red_line", side_effect=fn):
        th, out = _answerer(["Evet, sil."])
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("3000 → 3100 (same rough size) is the same job → runs", [n for n, _a in ex.ran] == [c.arac], f"{ex.ran} {r}")
    # d) identity: the folder name is the same but it is now a junction to somewhere else
    from core import brain_exec as B

    base = Path(tempfile.mkdtemp(prefix="lucy_6l_id_"))
    real_a, real_b, link = base / "a", base / "b", base / "x"
    real_a.mkdir()
    real_b.mkdir()
    os.makedirs(link)
    k = Karar(cizgi="yikim", eylem="onay", ne="x klasörü silinecek", silinen=((str(link), 2, True),),
              sayim=((str(link), 2, True, None, None),))
    imza0 = B._imza_karar(k)
    check("_imza_karar carries the resolved target identity", len(imza0) == 3 and imza0[2] and imza0[0] == "yikim", str(imza0))
    link.rmdir()
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real_b)], capture_output=True, text=True).returncode == 0
    if made:
        check("a folder swapped for a junction while the question waited → different identity",
              B._imza_karar(k) != imza0 and "hedef değişti" in B._hedef_degisti(k, imza0, k), str(B._imza_karar(k)))
        subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True)
    else:
        check("(junction could not be created here: identity swap not exercised)", True)
    # e) the real recount: no memo is read inside `taze_sayim`, and the memo is overwritten with what was found
    from core import redline as R
    from core.redline import silme
    from types import SimpleNamespace as NS

    walks = iter([{"n": 3, "capped": False, "sure_doldu": False}, {"n": 3000, "capped": False, "sure_doldu": False},
                  {"n": 3000, "capped": False, "sure_doldu": False}])
    with patch.object(silme, "yuru_zamanli", side_effect=lambda *a, **k: next(walks)), PV.task_scope(None):
        a = R._sayim(NS(pure=False, sure_bitis=0.0, sure_sert=0.0), r"C:\Users\E\Big", False)
        b = R._sayim(NS(pure=False, sure_bitis=0.0, sure_sert=0.0), r"C:\Users\E\Big", False)
        with R.taze_sayim():
            f = R._sayim(NS(pure=False, sure_bitis=0.0, sure_sert=0.0), r"C:\Users\E\Big", False)
        g = R._sayim(NS(pure=False, sure_bitis=0.0, sure_sert=0.0), r"C:\Users\E\Big", False)
    check("memo: the first count is reused; a fresh recount reads the disk again and a retry then sees the new count",
          a[0] == b[0] == 3 and f[0] == 3000 and g[0] == 3000, f"{a[:3]} {b[:3]} {f[:3]} {g[:3]}")


def test_stale_chat_and_stop():
    import server as S
    c, yetki = _case()
    # a) phone chat typed during the wait, then he is back at the PC: it is NOT taken as the PC answer (and not lost)
    _reset()
    while not S.remote_queue.empty():
        S.remote_queue.get_nowait()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    away = {"v": True}
    with Env(), patch("core.presence.is_away", lambda: away["v"]), patch.object(A, "_PHONE_WAIT_SEC", 3.0):
        def back():
            end = time.time() + 5
            while time.time() < end and not P.remote_open():
                time.sleep(0.02)
            S.remote_queue.put({"text": "Evet, sil.", "source": "ws", "remote": True, "at": time.time() - 1.0})   # typed on the phone, stale
            time.sleep(0.2)
            away["v"] = False
        th = threading.Thread(target=back, daemon=True)
        th.start()
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("stale phone chat on his return is NOT the PC answer (the job does not run)", ex.ran == [], f"{ex.ran} {r}")
    left = []
    while not S.remote_queue.empty():
        left.append(S.remote_queue.get_nowait()["text"])
    check("…and it is not lost: it stays in the queue as ordinary chat", left == ["Evet, sil."], str(left))
    # b) 6m: text typed in Lucy's OWN window (`qt`) after the ask is his answer; a message from the browser PC page (even
    #    with the API token) is ordinary chat — never an approval, and it stays in the queue
    _reset()
    while not S.remote_queue.empty():
        S.remote_queue.get_nowait()
    S.remote_queue.put({"text": "Evet, sil.", "source": "ws", "remote": False, "at": time.time() - 1.0})
    check("6m: a PC-page (browser) message is NOT an answer", A._pop_remote(time.time() - 5.0) == "")
    check("…and it stays queued as ordinary chat", S.remote_queue.qsize() == 1)
    S.remote_queue.get_nowait()
    S.remote_queue.put({"text": "Evet, sil.", "source": "ws", "remote": False, "qt": True, "at": time.time() - 1.0})
    check("6m: a message typed in Lucy's own window (qt) after the ask IS his answer", A._pop_remote(time.time() - 5.0) == "Evet, sil.")
    S.remote_queue.put({"text": "Evet, sil.", "source": "ws", "remote": False, "qt": True, "at": time.time() - 10.0})
    check("6m: …but not text typed before the question was asked", A._pop_remote(time.time() - 5.0) == "")
    S.remote_queue.get_nowait()
    check("6m: no `since` = no typed answer at all", A._pop_remote() == "")
    # c) the phone's stop ends the wait at once and stops the job
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    with Env(), patch.object(A, "_PHONE_WAIT_SEC", 30.0):
        def stopper():
            end = time.time() + 5
            while time.time() < end and not P.remote_open():
                time.sleep(0.02)
            P.cancel_remote()
        th = threading.Thread(target=stopper, daemon=True)
        t0 = time.time()
        th.start()
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(5)
    check("phone 'stop' ends the wait (well before the 30 s wait), the job does not run, the task stops",
          ex.ran == [] and time.time() - t0 < 10 and "durdur" in r.casefold() and P.remote_open() == [], f"{ex.ran} {r}")
    # d) a trusted phone chat message during the wait goes the same understanding path as the card answer
    from fastapi.testclient import TestClient

    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    ph = TestClient(server.app, client=(PHONE_IP, 50124))
    with Env():
        def typist():
            end = time.time() + 5
            while time.time() < end and not P.remote_open():
                time.sleep(0.02)
            with ph.websocket_connect("/ws?token=" + TOKEN) as ws:
                for _ in range(3):
                    ws.receive_json()
                ws.send_json({"type": "command", "text": "Hayır, onlar lazım."})
                time.sleep(0.4)
        th = threading.Thread(target=typist, daemon=True)
        th.start()
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(8)
    check("a trusted phone chat message during the wait is the answer to THIS question (understood: refusal → not run)",
          ex.ran == [] and u.sources == ["telefon"] and S.remote_queue.empty(), f"{ex.ran} {u.sources} {r}")
    # …and it never counts as approval unless understood as one: 'ne için?' is a question, the ask repeats
    _reset()
    sp, li, u = _Speaker(), _Listener(), _understand_by(TABLE)
    with Env():
        def typist2():
            for rounds, text in ((1, "Ne için lazım?"), (2, "Evet, sil.")):
                end = time.time() + 8
                while time.time() < end and len([e for e in _EVENTS if e[0] == "acildi"]) < rounds:
                    time.sleep(0.02)
                time.sleep(0.15)
                with ph.websocket_connect("/ws?token=" + TOKEN) as ws:
                    for _ in range(3):
                        ws.receive_json()
                    ws.send_json({"type": "command", "text": text})
                    time.sleep(0.5)
        th = threading.Thread(target=typist2, daemon=True)
        th.start()
        ex, r = _phone_run(c, yetki, _phone_chan(sp, li, u))
        th.join(10)
    check("'ne için?' typed in the chat box is understood as a question (asked again), then 'evet' runs it",
          [n for n, _a in ex.ran] == [c.arac] and len([e for e in _EVENTS if e[0] == "acildi"]) >= 2, f"{ex.ran} {r}")
    # e) a token-less / own-address session's chat message is never an answer
    _reset()
    q = P.open("onay", "bir iş", {"soru_tam": "Bir iş. Onaylıyor musun?"})
    P.arm_remote(q.id, "Bir iş. Onaylıyor musun?")
    own = TestClient(server.app)   # this PC
    while not S.remote_queue.empty():
        S.remote_queue.get_nowait()
    with own.websocket_connect("/ws?token=" + TOKEN) as ws:
        for _ in range(3):
            ws.receive_json()
        ws.send_json({"type": "command", "text": "evet"})
        time.sleep(0.3)
    check("a verified session ON THIS PC cannot answer by chat (its message is ordinary chat, the ask stays open)",
          P.remote_open() and P.wait_remote(q.id, 0.05) == "" and not S.remote_queue.empty())
    while not S.remote_queue.empty():
        S.remote_queue.get_nowait()
    P.reset_for_tests()


def main() -> int:
    for fn in (test_approve_and_equal_content, test_refuse_unclear_question, test_binding, test_session_auth,
               test_stays_deferred, test_chat_box_and_return, test_money, test_switch_off_is_the_pre_6j_deferral,
               test_no_deletion_learning_from_phone, test_money_gate, test_toctou_count_and_identity,
               test_stale_chat_and_stop):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, StopIteration,
                RuntimeError, AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
