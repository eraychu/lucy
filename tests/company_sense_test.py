"""Lean context slice 3: who else hears Eray (design `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §4).

The 12-08 guest case: Eray in a Discord call with a friend (her voice only in his speakers), a YouTube window in front.
What this proves, on fake audio sessions (no real Core Audio, no network):
- call sense: a communication app with an ACTIVE session is a call (capture = strong, render only when sustained, held
  through short silences), an idle session / an unknown app is none; never raises; headless = None; cached;
- initiative: a sensed call reads as "görüşme" with another window in front (not over a chat with her or a game);
- schema v14: `yaninda` / `yaninda_bitti` parse strictly; a person whose quote is not in THIS utterance is dropped;
- company store: lifecycle (noted, ended by `yaninda_bitti`, by the call going off, by staleness; "oda" survives the call);
- `company()` is True with only a background call; `kipler.gorusme` / `kipler.yaninda` reach the understanding context;
- the lean `[ORTAM]` block shows the fact; with nothing known the block is unchanged (off path).
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="company_sense_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_CALL_SENSE"] = "0"   # the real machine's audio sessions are never read; fake readers below

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def row(proc, flow="render", state=1):
    return {"proc": proc, "flow": flow, "state": state}


def anlam(**over):
    from core.understanding import schema as S

    base = {"kime": "lucy", "anlam": "test", "guven": 0.9, "cevap_gerekir": True}
    base.update(over)
    return S.parse(json.dumps(base, ensure_ascii=False))


def call_sense_reads_sessions():
    from perception import call_sense as C

    t = [1000.0]
    C.set_reader(lambda: [row("discord", "capture"), row("chrome")])
    c = C.current(now=t[0])
    check(c is not None and c.app == "Discord" and c.evidence == "mikrofon", f"active mic session of Discord -> call: {c}")

    C.set_reader(lambda: [row("discord", "capture", state=0), row("zoom", "render", state=0)])
    check(C.current(now=2000.0) is None, "inactive sessions are no call")
    C.set_reader(lambda: [row("chrome"), row("spotify"), row("python", "capture")])
    check(C.current(now=3000.0) is None, "active sessions of apps that are not communication apps are no call")

    # render-only evidence must span RENDER_MIN_SPAN_SEC (a message ping is 1-2 s); the call app name is the table's
    C.set_reader(lambda: [row("discord", "render")])
    check(C.current(now=4000.0) is None, "a first render-only sighting is no call yet (could be a ping)")
    check(C.current(now=4000.0 + C.CACHE_SEC + 1) is None, "still short of the span")
    c = C.current(now=4000.0 + C.RENDER_MIN_SPAN_SEC + 4)
    check(c is not None and c.app == "Discord" and c.evidence == "ses", f"sustained render session -> call: {c}")

    C.set_reader(lambda: [row("ms-teams", "capture")])
    check(C.current(now=5000.0).app == "Teams", "ms-teams.exe -> Teams")

    # held through a short silence (the reader swapped without resetting the memory), gone after the hold
    C.set_reader(lambda: [row("zoom", "capture")])
    C.current(now=6000.0)
    C._S["reader"] = lambda: []
    check(C.current(now=6000.0 + C.CACHE_SEC + 1) is not None, "a silent moment inside the hold keeps the call")
    check(C.current(now=6000.0 + C.HOLD_SEC + 2 * C.CACHE_SEC) is None, "after the hold with no session the call is over")

    # cached: the reader is not asked again inside CACHE_SEC
    n = []
    C.set_reader(lambda: n.append(1) or [row("slack", "capture")])
    C.current(now=7000.0)
    C.current(now=7000.0 + 1.0)
    check(len(n) == 1, "one sweep inside the cache window")

    # never raises; headless / off = None
    def boom():
        raise OSError("core audio gone")

    C.set_reader(boom)
    check(C.current(now=8000.0) is None, "a failing read is None, not an error")
    C.set_reader(None)
    check(C.current(now=9000.0) is None, "JARVIS_CALL_SENSE=0 / no reader: None without touching Core Audio")
    check(C.COMM_APPS["discord"] == "Discord" and "whatsapp" in C.COMM_APPS and "telegram" in C.COMM_APPS, "the app table")


def with_reader(rows):
    from perception import call_sense as C

    C.set_reader(lambda: list(rows))


def initiative_reads_the_call():
    from core.mind import initiative as I

    check(I.with_call("izliyor", True) == "görüşme", "YouTube in front, call sensed -> görüşme")
    check(I.with_call("geziniyor", True) == "görüşme" and I.with_call("boşta", True) == "görüşme", "browsing / idle + call")
    check(I.with_call("lucy_ile", True) == "lucy_ile", "a chat with her stays (the real activity is `work_activity`)")
    check(I.with_call("oyun", True) == "oyun", "a game stays a game")
    check(I.with_call("izliyor", False) == "izliyor", "no call: the activity is unchanged")
    with_reader([row("discord", "capture")])
    check(I._call_on(), "_call_on reads the call sense")
    with_reader([])
    check(not I._call_on(), "no session -> no call")


def schema_v14():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION == 14, "schema v14")
    a = anlam(yaninda=[{"ad": "Almyra", "kanal": "hat", "alinti": "Sesli konuşuyor bu arada"},
                       {"ad": "Biri", "kanal": "uzay", "alinti": "x"}, {"ad": "", "kanal": "oda", "alinti": "y"},
                       {"ad": "Ece", "kanal": "oda", "alinti": ""}, "bozuk"], yaninda_bitti=True)
    check(a is not None and len(a.yaninda) == 1 and a.yaninda[0].ad == "Almyra" and a.yaninda[0].kanal == "hat",
          f"unknown channel / empty name / no quote -> not kept: {a.yaninda}")
    check(a.yaninda_bitti is True and anlam(yaninda_bitti="true").yaninda_bitti is False, "yaninda_bitti is a real bool only")
    check(anlam().yaninda == () and anlam(yaninda="Almyra").yaninda == () and anlam(yaninda=5).yaninda == (),
          "absent / not a list -> none (older outputs stay valid)")
    check(anlam(kime="baska").surum == 14, "stamped with the current version")
    got = a.company_for("Almyra bu arada sesli konuşuyor mu")
    check(got == (), "a quote that is not in this utterance is a carry-over: dropped")
    got = a.company_for("Sesli konuşuyor bu arada, sana gelmiyor galiba sesi")
    check(len(got) == 1, "the quote is in this utterance (word boundary, case and punctuation folded)")


def store_lifecycle():
    from core.presence import company as K

    K.reset_for_tests()
    with_reader([])
    t0 = 10_000.0
    said = "Almyra sesli konuşuyor bu arada"
    a = anlam(yaninda=[{"ad": "Almyra", "kanal": "hat", "alinti": said}])
    got = K.note(a, said + ", sana gelmiyor sesi", now=t0)
    check(len(got) == 1 and K.people(now=t0 + 5)[0].ad == "Almyra", "he said she is on the line -> kept")
    check(K.note(a, "alakasız bir cümle", now=t0 + 6) == [], "an utterance that does not contain the quote adds nobody")
    check(len(K.people(now=t0 + 10)) == 1, "a 'hat' person is not dropped just because the call sense never saw a call")
    K.note(anlam(yaninda_bitti=True), "kapattık", now=t0 + 20)
    check(K.people(now=t0 + 21) == [], "yaninda_bitti ends it")

    # the call that was on while she was noted ends her when it goes off
    K.reset_for_tests()
    with_reader([row("discord", "capture")])
    K.note(a, said, now=t0)
    check(len(K.people(now=t0 + 1)) == 1, "call on: kept")
    with_reader([])
    from perception import call_sense as C

    C._S["at"] = 0.0
    C._S["last"] = {}
    check(K.people(now=t0 + 2) == [], "the call went off -> the person on the line is gone")

    # a person in the room does not end with a call; staleness is the bound
    K.reset_for_tests()
    with_reader([row("discord", "capture")])
    K.note(anlam(yaninda=[{"ad": "Ece", "kanal": "oda", "alinti": "Ece geldi"}]), "Ece geldi", now=t0)
    with_reader([])
    C._S["at"] = 0.0
    C._S["last"] = {}
    check(len(K.people(now=t0 + 3)) == 1, "'oda' stays when a call ends")
    check(K.people(now=t0 + K.STALE_SEC + 10) == [], "no evidence for hours -> gone (engineering bound)")
    K.note(None, "x")
    check(K.note(anlam(yaninda=[{"ad": "A", "kanal": "oda", "alinti": "a"}]), "a", now=t0) is not None, "never raises")
    K.reset_for_tests()


def company_with_a_background_call():
    from core.mind import initiative
    from core.presence import company as K
    from core.understanding import overheard, turn as T

    K.reset_for_tests()
    with patch.object(initiative, "work_activity", lambda: "izliyor"), \
            patch.object(initiative, "current_activity", lambda: "lucy_ile"), \
            patch.object(overheard, "recent", lambda now=None: []):
        with_reader([])
        check(not T.company(), "YouTube in front, no call, nobody named, nobody overheard -> alone with her")
        with_reader([row("discord", "capture")])
        check(T.company(), "a background Discord call (mic active) -> company, though overheard is empty")
        with_reader([])
        K.note(anlam(yaninda=[{"ad": "Almyra", "kanal": "oda", "alinti": "Almyra yanımda"}]), "Almyra yanımda", now=__import__("time").time())
        check(T.company(), "he said Almyra is with him -> company")
    K.reset_for_tests()


def context_modes_and_line():
    from core.presence import company as K
    from core.understanding import context as UCtx

    K.reset_for_tests()
    with_reader([])
    check(K.modes() == {} and K.fact_line() == "", "nothing sensed, nothing said: no keys, no line")
    with_reader([row("discord", "capture")])
    K.note(anlam(yaninda=[{"ad": "Almyra", "kanal": "hat", "alinti": "Sesli konuşuyor bu arada"}]),
           "Sesli konuşuyor bu arada, sana gelmiyor", now=__import__("time").time())
    m = K.modes()
    check(m["gorusme"].startswith("Discord") and m["yaninda"][0]["ad"] == "Almyra" and m["yaninda"][0]["kanal"] == "hat",
          f"kipler.gorusme / kipler.yaninda: {m}")
    line = K.fact_line()
    check("Discord" in line and "Almyra" in line and "pencere önde olmasa da" in line and "senin kararın" in line
          and "Sesli konuşuyor bu arada" in line, line)
    import re

    check(not re.search(r"\b(sus|cevap verme|yanıt verme)\b", line.lower()), "a fact, no instruction to be silent")

    # the understanding context carries both keys (and only when there is something)
    from core.presence import company as _c

    modes = UCtx._modes()
    check(modes.get("gorusme") and modes.get("yaninda"), f"_modes carries the company keys: {sorted(modes)}")
    with_reader([])
    K.reset_for_tests()
    check(_c.modes() == {}, "reset: nothing")


def lean_ortam_line():
    from core.presence import company as K
    from core.turn import lean_context as L

    K.reset_for_tests()
    with_reader([])
    base = L._presence_section(True)
    check("Yanındaki ses" not in base, "nothing known: the [ORTAM] block has no company line (off path unchanged)")
    with_reader([row("discord", "capture")])
    K.note(anlam(yaninda=[{"ad": "Almyra", "kanal": "hat", "alinti": "Sesli konuşuyor"}]), "Sesli konuşuyor bu arada",
           now=__import__("time").time())
    sec = L._presence_section(True)
    check(sec.startswith("[ORTAM]") and "Yanındaki ses" in sec and "Almyra" in sec and "Discord" in sec, sec)
    check(len(sec) - len(base) < 700, "the company fact stays short")
    # a non-lucy reading reaches her as a fact (slice 1), unchanged here
    from core.understanding import turn_facts

    line = turn_facts.meaning_line(anlam(kime="baska", anlam="Eray Almyra'ya bir şey söylüyor", guven=0.7), lean=True)
    check("Almyra" in line and "cevap verip vermemek senin" in line, line)
    K.reset_for_tests()
    with_reader([])


def main():
    from perception import call_sense as C

    try:
        call_sense_reads_sessions()
        initiative_reads_the_call()
        schema_v14()
        store_lifecycle()
        company_with_a_background_call()
        context_modes_and_line()
        lean_ortam_line()
    finally:
        C.set_reader(None)
    print(f"COMPANY SENSE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
