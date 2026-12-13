"""Live review 2026-12-08 — an interjection answered by the live voice during a tool job (mind/dialog_loop) + typed vs spoken.

1. The live line answered his interjection but the running job never heard it ("both replied", 11:32). Now the job gets
   the same words through the addenda box, with what she said aloud as a plain fact; nothing is registered for a leftover
   turn (a leftover would answer twice). A silent live voice still passes the words on.
2. The job finished while the live line was being made (11:50:46): the stale line is not spoken; his words are answered by
   a real next turn, understood once (the understood box is carried).
3. Typed text (queue / HTTP / phone) is no speech transcript: `turn_facts.note` stores a "misheard" reading only for
   spoken words (`perception/remote_input.channel_of`).
Reuses the real `run_voice_mode` / `run_text_mode` harness of `tests/ct1_addenda_test.py` (fake listener, speaker, brain).
Run: python tests/loop_interjection_test.py
"""
import importlib.util
import io
import os
import sys
import tempfile
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="loop_interj_logs_"))

_spec = importlib.util.spec_from_file_location("_ct1_addenda_harness", ROOT / "tests" / "ct1_addenda_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)   # the harness (env + helpers); its main() does not run

ASK = H.ARASTIR
SORU = "Baksana, ekranda ne görüyorsun?"
LIVE = "Ekranda ayar menüsü açık, bakıyorum."
PASS = 0
STATUS_BOXES = []   # the `anlam_box` each status reply was called with (the interjection's own box)
LAST_REPLY = ""     # what `jarvis.last_reply()` answers in the typed harness


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _asking():
    """Anlam: he asks something about what she is doing (no target, an answer is wanted) → decision "durum"."""
    return H.A(anlam="Eray ne gördüğünü soruyor", cevap_gerekir=True)


def _voice(live_fn, asks, task_said, main=(ASK,), soru="asking", more=None, extra=()):
    """Real `run_voice_mode` with the harness; only `quick_status_reply` (the live voice) is replaced. `soru`: the
    understanding of the interjection ("asking" = he asks something; None = the understanding failed). `more`: further
    {text: understanding} the run may need."""
    real = SimpleNamespace

    def ns(**kw):
        if "quick_status_reply" in kw:
            kw["quick_status_reply"] = lambda said, status, anlam_box=None: (STATUS_BOXES.append(anlam_box), live_fn(said, status))[1]
        return real(**kw)

    meanings = {ASK: H._research(), SORU: _asking() if soru == "asking" else soru, **(more or {})}
    with patch.object(H, "SimpleNamespace", ns):
        return H._voice_run(list(main), meanings, asks, task_said, extra=extra)


def _set():
    ev = threading.Event()
    ev.set()
    return ev


def _line(text, log):
    """A live line the way `quick_status_reply` hands it over: made, NOT yet committed as said (`SpokenLine`)."""
    from core.live_voice import SpokenLine

    return SpokenLine(text, lambda: log.append(text))


def _probe(nxt):
    """The brain of a carried next turn: it records its text, then the understanding of ITS box turns out to be "not for her"
    (a late reading) and it asks the lane — a turn that runs gated is refused (False), an ungated one goes through."""
    def run(text, kw):
        nxt["next"] = text
        kw["anlam_box"]["anlam"] = H.A(kime="baska", guven=0.95)
        nxt["lane_ok"] = kw["on_lane"]("tool")
        return "Tamam."

    return run


def _job_noread(seen, started, notes=1):
    """A tool turn that never reads its addenda box (its last agent round is already past) and ends once `notes` entries are
    in the box: whatever the loop pushed stays unread."""
    from core.turn import addenda as AD

    def run(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        H._wait(lambda: len(AD._BOXES.get(seen["key"], [])) >= notes or kw["cancel_event"].is_set())
        H._close_job("Baktım, ayarlar açık.")
        return "Baktım, ayarlar açık."

    return run


def _job(seen, started, finish=None):
    """A tool-lane turn that reads its addenda box the way the brain does, once the interjection arrived."""
    from core.turn import addenda as AD

    def run(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        if finish is None:
            H._wait(lambda: bool(AD._BOXES.get(seen["key"])) or kw["cancel_event"].is_set())
        else:
            finish.wait(10)
        seen["ek"] = AD.drain(seen["key"])
        H._close_job("Baktım, ayarlar açık.")
        return "Baktım, ayarlar açık."

    return run


def live_line_reaches_the_job():
    from core.turn import addenda as AD

    H._fresh()
    seen, started = {}, threading.Event()
    out, heard, calls = _voice(lambda said, status: LIVE, [_job(seen, started)], H._interrupts((started, SORU)))
    ek = seen.get("ek") or []
    check(len(ek) == 1 and ek[0]["kaynak"] == "durum", f"the job's box got the interjection as a status note: {ek}")
    check(ek[0]["text"] == SORU and ek[0].get("karsilik") == LIVE, f"his words + what she said aloud, apart: {ek}")
    check("LUCY (CANLI)" in out and LIVE in out, "the live line is still spoken")
    check(calls == [ASK], f"no second turn (a leftover would answer twice): {calls}")
    check(heard.count(SORU) == 1, f"understood once: {heard}")
    check(AD.drain(seen["key"]) == [], "nothing left in the box")


def silent_live_voice_still_tells_the_job():
    H._fresh()
    seen, started = {}, threading.Event()
    out, _heard, calls = _voice(lambda said, status: "", [_job(seen, started)], H._interrupts((started, SORU)))
    ek = seen.get("ek") or []
    check([e["text"] for e in ek] == [SORU], f"silence from the live voice: the job still gets his words: {ek}")
    check("LUCY (CANLI)" not in out and calls == [ASK], f"nothing spoken, no extra turn: {out[-300:]} {calls}")


def unread_interjection_does_not_touch_the_job():
    """Security review 2026-12-08 #2: words the understanding could not read (None -> "durum") are not pushed to the job."""
    from core.turn import addenda as AD

    H._fresh()
    seen, started = {}, threading.Event()

    def job(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        time.sleep(1.5)   # long enough for the loop to take the interjection, understand (fail) and answer live
        seen["ek"] = AD.drain(seen["key"])
        H._close_job("Baktım, ayarlar açık.")
        return "Baktım, ayarlar açık."

    out, _heard, calls = _voice(lambda said, status: LIVE, [job], H._interrupts((started, SORU)), soru=None)
    check(seen.get("ek") == [], f"nothing of the unread words reached the job: {seen.get('ek')}")
    check("LUCY (CANLI)" in out and LIVE in out and calls == [ASK], f"she still answers live, no extra turn: {out[-300:]} {calls}")


def stale_live_line_is_dropped():
    H._fresh()
    seen, started, finish = {}, threading.Event(), threading.Event()
    nxt = {}

    def live(said, status):   # the job ends while the line is being made
        finish.set()
        time.sleep(0.6)
        return LIVE

    out, heard, calls = _voice(live, [_job(seen, started, finish), H._record(nxt)], H._interrupts((started, SORU)))
    check("LUCY (CANLI)" not in out and LIVE not in out, f"the stale live line is not spoken: {out[-400:]}")
    check(calls == [ASK, SORU] and nxt.get("next") == SORU, f"his words get a real answer as the next turn: {calls}")
    check(heard.count(SORU) == 1, f"the understanding is carried, not repeated: {heard}")
    check("Baktım, ayarlar açık." in out, "the job's own answer is still delivered")


def a_line_commits_only_when_it_is_voiced():
    """M3 (live review 2026-12-08): the line the loop hands to the speaker commits (tags, repeat guard, exchange); the line the
    stale branch drops never does."""
    H._fresh()
    seen, started, log = {}, threading.Event(), []
    out, _heard, calls = _voice(lambda said, status: _line(LIVE, log), [_job(seen, started)], H._interrupts((started, SORU)))
    check("LUCY (CANLI)" in out and log == [LIVE], f"spoken: committed exactly once: {log}")
    H._fresh()
    seen, started, finish, log, nxt = {}, threading.Event(), threading.Event(), [], {}

    def live(said, status):   # the job ends while the line is being made
        finish.set()
        time.sleep(0.6)
        return _line(LIVE, log)

    out, _heard, calls = _voice(live, [_job(seen, started, finish), H._record(nxt)], H._interrupts((started, SORU)))
    check("LUCY (CANLI)" not in out and log == [], f"dropped as stale: nothing is committed as said: {log}")
    check(calls == [ASK, SORU], f"…and his words still get their answer: {calls}")


def silent_and_unread_becomes_the_next_turn():
    """S2 (live review 2026-12-08): the live voice stayed silent AND the job never read the note → his words are not lost: the
    next turn, understood once (the understood box is carried)."""
    from core.turn import addenda as AD

    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}
    out, heard, calls = _voice(lambda said, status: "", [_job_noread(seen, started), _probe(nxt)],
                               H._interrupts((started, SORU)))
    check(calls == [ASK, SORU] and nxt.get("next") == SORU, f"unanswered words become the next turn: {calls}")
    check(heard.count(SORU) == 1, f"understood once, the box is carried: {heard}")
    check(nxt.get("lane_ok") is False, "H1: the carried turn runs GATED (a later 'not for her' reading stops it)")
    check("LUCY (CANLI)" not in out, "nothing was spoken for it")
    check(AD._BOXES.get(seen["key"], []) == [], "the box is clean")


def an_unclear_repeat_request_is_not_replayed_in_the_tool_lane():
    """T6b review (Loop): in the tool lane an unclear "Efendim?" (a repeat request, addressee unclear) that the live voice left
    silent and the job never read used to become the NEXT turn (`_addressed_understood` says "cevap") and replay her last line.
    Like in the chat lane it is only a fact she heard (`overheard`), never a turn."""
    from core.understanding import overheard

    H._fresh()
    overheard.reset_for_tests()
    seen, started, nxt = {}, threading.Event(), {}
    efendim = "Efendim?"
    unclear_repeat = H.A(kime="belirsiz", guven=0.6, anlam="kime olduğu belirsiz, tekrar istiyor",
                         hizli_eylem=[{"ad": "tekrarla", "nesne": ""}])
    out, _heard, calls = _voice(lambda said, status: "", [_job_noread(seen, started), H._record(nxt)],
                                H._interrupts((started, efendim)), soru=None, more={efendim: unclear_repeat})
    check(calls == [ASK] and "next" not in nxt, f"no turn of its own: {calls}")
    check("LUCY (CANLI)" not in out, "nothing was spoken for it")
    check(any(e["soz"] == efendim and e["kime"] == "belirsiz" for e in overheard.recent()),
          f"the words stay a fact she heard (overheard, with the unclear addressee): {overheard.recent()}")
    overheard.reset_for_tests()   # the overheard record feeds `turn_facts`: leave nothing for the next test


def silent_and_never_understood_is_dropped():
    """H1 (security re-review 2026-12-08): words the understanding could not read are not pushed to the job, and when the live
    voice is silent too they are NOT a turn either: TV / bystander audio must never open a turn with Eray's authority
    (`decide_interruption`: "anlaşılamayan söz ... yeni tur da açmaz")."""
    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}

    def job(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        time.sleep(1.5)   # long enough for the loop to take the interjection, understand (fail) and stay silent
        H._close_job("Baktım, ayarlar açık.")
        return "Baktım, ayarlar açık."

    out, heard, calls = _voice(lambda said, status: "", [job, H._record(nxt)], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK] and "next" not in nxt, f"unreadable + silent: dropped, no turn: {calls}")
    check(heard.count(SORU) == 1, f"{heard}")
    # …also when the job finished while the (stale) live line was being made
    H._fresh()
    seen, started, finish, nxt = {}, threading.Event(), threading.Event(), {}

    def live(said, status):
        finish.set()
        time.sleep(0.6)
        return LIVE

    out, heard, calls = _voice(live, [_job(seen, started, finish), H._record(nxt)], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK] and "LUCY (CANLI)" not in out, f"stale line + unreadable words: no turn, nothing spoken: {calls}")


def only_understood_and_addressed_words_are_carried():
    """H1: `_unanswered_notes` hands on only words whose understanding ARRIVED, is not None and decides "cevap"; not-for-her
    (`yok_say`), a failed or a late understanding are dropped, and every note still leaves the box."""
    from core.turn import addenda as AD
    from mind.turn_control import _addressed_understood, _unanswered_notes

    def box(anlam, ready=True):
        ev = threading.Event()
        if ready:
            ev.set()
        return {"ev": ev, "anlam": anlam}

    mine, other = box(H.A(anlam="soruyor", cevap_gerekir=True)), box(H.A(kime="baska", guven=0.95))
    check(_addressed_understood(mine) and not _addressed_understood(other), "cevap passes, yok_say does not")
    check(not _addressed_understood(box(None)) and not _addressed_understood(box(H.A(), ready=False))
          and not _addressed_understood(None) and not _addressed_understood({}), "failed / late / no box: not carried")
    AD.reset_for_tests()
    for text in ("sorum", "yan konuşma", "tv", "geç"):
        AD.push("kk", text, "durum")
    told = [{"key": "kk", "text": "sorum", "aloud": False, "box": mine},
            {"key": "kk", "text": "yan konuşma", "aloud": False, "box": other},
            {"key": "kk", "text": "tv", "aloud": False, "box": box(None)},
            {"key": "kk", "text": "geç", "aloud": False, "box": box(H.A(), ready=False)}]
    out = _unanswered_notes(told)
    check([t for t, _b in out] == ["sorum"], f"only the understood, addressed words: {out}")
    check(AD._BOXES.get("kk", []) == [], "every note left the box anyway")


def a_chat_lane_interjection_nobody_understood_stops_nothing():
    """H1: the chat-lane "durum" carry. Words the understanding failed on neither stop her answer nor open a turn; an
    understood, addressed question still takes its own (gated) turn."""
    H._fresh()
    seen, started = {}, threading.Event()

    def chat(text, kw):
        kw["on_lane"]("chat")
        started.set()
        time.sleep(1.5)
        seen["cancel"] = kw["cancel_event"].is_set()
        return "Tamam."

    out, heard, calls = _voice(lambda said, status: "", [chat], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK] and seen["cancel"] is False, f"unreadable words: her answer goes on, no turn: {calls} {seen}")
    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}
    out, heard, calls = _voice(lambda said, status: "", [chat, _probe(nxt)], H._interrupts((started, SORU)))
    check(calls == [ASK, SORU] and nxt.get("next") == SORU, f"an understood question takes its turn: {calls}")
    check(heard.count(SORU) == 1 and nxt.get("lane_ok") is False, f"understood once, and the carried turn is gated: {heard} {nxt}")


def answered_aloud_and_unread_is_dropped():
    """S2: the live voice answered aloud, the job never read the note → it is simply dropped (she already answered)."""
    from core.turn import addenda as AD

    H._fresh()
    seen, started = {}, threading.Event()
    out, heard, calls = _voice(lambda said, status: LIVE, [_job_noread(seen, started)], H._interrupts((started, SORU)))
    check(calls == [ASK], f"answered aloud: no second turn: {calls}")
    check("LUCY (CANLI)" in out and heard.count(SORU) == 1, "she answered live, understood once")
    check(AD._BOXES.get(seen["key"], []) == [], "the unread note left the box")


def an_ek_key_does_not_bring_a_status_note_back():
    """S1 (live review 2026-12-08): an earlier `ekle` interjection registered the turn's key in `ek_keys`; the status note under
    the same key must not come back through `_leftover_addenda` as a second answer to the same words."""
    from core.turn import addenda as AD

    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}
    out, heard, calls = _voice(lambda said, status: LIVE, [_job_noread(seen, started, notes=2), H._record(nxt)],
                               H._interrupts((started, H.NOT_AL), (_set(), SORU)), more={H.NOT_AL: H._note()})
    check(calls == [ASK, H.NOT_AL] and nxt.get("next") == H.NOT_AL,
          f"only the real addendum comes back as the next turn, the status note does not: {calls}")
    check(heard.count(SORU) == 1 and AD._BOXES.get(seen["key"], []) == [], f"{heard} / {AD._BOXES}")
    # the same, but the live voice was silent: both words, in order, as ONE next turn (joined, understood together)
    H._fresh()
    seen, started, nxt = {}, threading.Event(), {}
    both = f"{H.NOT_AL} {SORU}"
    out, heard, calls = _voice(lambda said, status: "", [_job_noread(seen, started, notes=2), H._record(nxt)],
                               H._interrupts((started, H.NOT_AL), (_set(), SORU)),
                               more={H.NOT_AL: H._note(), both: _asking()})
    check(calls == [ASK, both], f"nothing he said vanishes, in order: {calls}")


def queued_texts_join_and_a_single_text_keeps_its_box():
    """`_queue_next`: one text keeps its understood box (not understood twice); a second text joins the first, the box is
    dropped; the carry is GATED either way (H1); texts from different doors are never joined, a joined text keeps its door."""
    from mind.turn_control import _queue_next
    from perception import remote_input as RI

    RI.reset_channels_for_tests()
    carried, box = {}, {"anlam": object(), "ev": threading.Event()}
    check(_queue_next("", "  merhaba   Lucy ", carried, box) == "merhaba Lucy" and carried.get("box") is box
          and carried.get("text") == "merhaba Lucy" and carried.get("gate") == "merhaba Lucy", "a single text: box + gate")
    check(_queue_next("merhaba Lucy", "nasılsın", carried, {"anlam": 1}) == "merhaba Lucy nasılsın"
          and "box" not in carried and carried.get("gate") == "merhaba Lucy nasılsın",
          "two texts are joined in order, re-understood together, gated")
    check(_queue_next("önce", "", carried) == "önce" and _queue_next("", "   ", carried) == "", "nothing to add: unchanged")
    # doors: a typed-in-the-phone text and a spoken one are never joined (the joined text would take the LAST input's door)
    RI.reset_channels_for_tests()
    RI._note_channel("telefondan yazdım", "http")
    RI._LAST.update(kanal="ses", at=time.time())   # the latest input was spoken
    carried = {}
    with redirect_stdout(io.StringIO()):
        out = _queue_next("telefondan yazdım", "sesli söyledim", carried, {"anlam": 1, "ev": threading.Event()})
    check(out == "telefondan yazdım", f"different doors: the second is dropped, not joined into the stricter text: {out!r}")
    # same stricter door: joined, and the joined text is registered under that door (not the last input's)
    RI.reset_channels_for_tests()
    RI._note_channel("birinci", "http")
    RI._note_channel("ikinci", "http")
    RI._LAST.update(kanal="ses", at=time.time())
    out = _queue_next("birinci", "ikinci", {}, None)
    check(out == "birinci ikinci" and RI.channel_of(out) == "http", "joined http texts stay http")
    RI.reset_channels_for_tests()


def joined_texts_keep_the_strictest_door():
    """Round 3 (2026-12-08): a text made by joining others was never popped from the input queue, so `channel_of` gave it the
    LAST input's door: an HTTP / phone command joined with a spoken word ran as his voice and escaped the http core-write
    block. Every join (combined turn, leftover addenda, queued next turn) registers the joined text under the strictest door."""
    from core.turn import addenda as AD
    from mind.turn_control import _add_to_turn, _join_texts, _leftover_addenda, _queue_next
    from perception import remote_input as RI

    def reset(last="ses"):
        RI.reset_channels_for_tests()
        RI._LAST.update(kanal=last, at=time.time())

    reset()
    RI._note_channel("telefondan komut", "http")
    RI._LAST.update(kanal="ses", at=time.time())   # the latest input was spoken
    check(RI.channel_of("sesli ek") == "ses" and RI.channel_of("telefondan komut sesli ek") == "ses",
          "premise: an unregistered join would be taken for his voice")
    j = _join_texts("telefondan komut", "sesli ek")
    check(j == "telefondan komut sesli ek" and RI.channel_of(j) == "http", "http + spoken -> http")
    reset()
    RI._note_channel("pencereden yazdım", "qt")
    RI._LAST.update(kanal="ses", at=time.time())
    check(RI.channel_of(_join_texts("pencereden yazdım", "sesli ek")) == "qt", "qt + spoken -> qt")
    reset()
    check(RI.channel_of(_join_texts("sesli bir", "sesli iki")) == "ses", "spoken + spoken stays spoken")
    # the combined turn (`_add_to_turn` "birlesik")
    reset()
    RI._note_channel("telefondan komut", "http")
    RI._LAST.update(kanal="ses", at=time.time())
    ev = threading.Event()
    ev.set()
    kind, joined, _ = _add_to_turn("sesli ek", "telefondan komut", {}, None, {"ev": ev, "anlam": None})
    check(kind == "birlesik" and RI.channel_of(joined) == "http", f"birlesik join keeps the http door: {kind} {joined!r}")
    # leftover addenda of a turn
    reset()
    AD.reset_for_tests()
    RI._note_channel("telefondan ek", "http")
    RI._LAST.update(kanal="ses", at=time.time())
    AD.push("kL", "telefondan ek", "ara")
    AD.push("kL", "sesli ek", "ara")
    left = _leftover_addenda([("kL", "")])
    check(left == "telefondan ek sesli ek" and RI.channel_of(left) == "http", f"leftover join keeps it: {left!r}")
    # a queued next turn (same door)
    reset()
    RI._note_channel("birinci", "http")
    RI._note_channel("ikinci", "http")
    RI._LAST.update(kanal="ses", at=time.time())
    check(RI.channel_of(_queue_next("birinci", "ikinci", {}, None)) == "http", "queued join keeps the http door")
    RI.reset_channels_for_tests()


def a_combined_turn_runs_gated():
    """Round 3: the "birlesik" carry (the speculative turn + an addition) is re-understood AND gated: a join the understanding
    reads as not for her does not run as a full ungated turn; a legitimate combined request goes through."""
    H._fresh()
    release, started, nxt = threading.Event(), threading.Event(), {}
    merged = f"{ASK} {H.NOT_AL}"

    def late():
        release.wait(10)
        return H._research()

    def speculative(text, kw):
        started.set()
        H._wait(kw["cancel_event"].is_set)
        return ""

    both = H.A(anlam="araştırıp not almasını istiyor", hedefler=[H.H("web", "araştır", "ekran kartı fiyatları"),
                                                                 H.H("dosya", "not al", "araştırma sonucu")])
    try:
        out, heard, calls = H._voice_run([ASK], {ASK: late, H.NOT_AL: H._note(), merged: both},
                                         [speculative, _probe(nxt)], H._interrupts((started, H.NOT_AL)))
    finally:
        release.set()
    check(calls == [ASK, merged] and heard.count(merged) == 1, f"combined turn, understood afresh: {calls} {heard}")
    check(nxt.get("lane_ok") is False, "the combined turn runs gated (a later 'not for her' reading stops it)")
    H._fresh()
    nxt = {}

    def legit(text, kw):
        nxt["lane_ok"] = kw["on_lane"]("tool")   # the understanding of the join stands: a legitimate request passes the gate
        return "Tamam."

    release, started = threading.Event(), threading.Event()
    try:
        out, heard, calls = H._voice_run([ASK], {ASK: late, H.NOT_AL: H._note(), merged: both},
                                         [speculative, legit], H._interrupts((started, H.NOT_AL)))
    finally:
        release.set()
    check(nxt.get("lane_ok") is True, f"a legitimate combined request is not cancelled by the gate: {nxt}")


def a_queued_carry_does_not_swallow_a_remote_command():
    """A pre-existing bug: with a carry-over turn queued the idle loop popped the phone/web command and threw it away. It now
    stays in the queue and is the following iteration's turn."""
    import queue as _q

    from mind import dialog_loop as D

    H._fresh()
    remote = _q.Queue()
    remote.put("telefondan yazdım")
    gate = threading.Event()   # the command "arrives" once the first turn is over; only the idle loop may take it

    def pop(accept=None):
        if not gate.is_set() or sys._getframe(1).f_code.co_name == "run_task_with_live_voice":
            return None
        try:
            return remote.get_nowait()
        except _q.Empty:
            return None

    seen, started, nxt = {}, threading.Event(), {}

    def job(text, kw):
        run = _job_noread(seen, started)
        out = run(text, kw)
        gate.set()
        return out

    out, heard, calls = _voice(lambda said, status: "", [job, H._record(nxt), H._record(nxt, "third")],
                               H._interrupts((started, SORU)), more={"telefondan yazdım": _asking()},
                               extra=(patch.object(D, "pop_remote_command", pop),))
    check(calls == [ASK, SORU, "telefondan yazdım"], f"the carried turn first, then the phone command (not lost): {calls}")
    check(nxt.get("third") == "telefondan yazdım" and remote.empty(), "the command was taken exactly once")


def _typed(live, reads=True):
    """Real `run_text_mode`: ASK, then (once the job runs) SORU, then "exit" after the job. `live`: what the live status line
    answers; `reads`: the job reads its addenda box (True) or ends without reading it. Returns (output, what the job read,
    the texts the brain was asked)."""
    import builtins

    from core.turn import addenda as AD
    from mind import dialog_loop as D

    H._fresh()
    seen, started, finished, asked = {}, threading.Event(), threading.Event(), []

    def ask(text, *a, **kw):
        asked.append(text)
        if len(asked) > 1:
            return "Tamam."
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        H._wait(lambda: bool(AD._BOXES.get(seen["key"])) or kw["cancel_event"].is_set())
        if reads:
            seen["ek"] = AD.drain(seen["key"])
        H._close_job("Baktım.")
        finished.set()
        return "Baktım."

    lines = [lambda: (time.sleep(0.1), ASK)[1], lambda: (started.wait(5), SORU)[1],
             lambda: (finished.wait(5), time.sleep(0.8), "exit")[2]]

    def fake_input(prompt=""):
        if not lines:
            threading.Event().wait()
        return lines.pop(0)()

    class _Listener:
        def __init__(self, *a, **k):
            pass

        def calibrate(self):
            pass

        def stop(self):
            pass

        def listen_once(self, timeout=None, abort_event=None, wake_event=None, **k):
            st = time.monotonic()
            while not ((abort_event is not None and abort_event.is_set())
                       or (wake_event is not None and wake_event.is_set())):
                if timeout is not None and time.monotonic() - st >= timeout:
                    break
                time.sleep(0.02)
            return None

    heard = []

    def understand(text, source="voice", hints=None):
        heard.append(text)
        return {ASK: H._research(), SORU: _asking()}[text]

    out, old_input = io.StringIO(), builtins.input
    builtins.input = fake_input
    try:
        with patch.dict(sys.modules, {"server": SimpleNamespace()}), patch.object(D, "JarvisListener", _Listener),                 patch.object(D, "_ensure_background_watchers"), patch.object(D, "_drain_bg_events"),                 patch("mind.turn_control._apply_feelings"), patch("mind.turn_control._apply_will"),                 patch("core.live_voice.generate_live_reaction", return_value=""),                 patch("core.understanding.understand", side_effect=understand),                 patch("core.agent_events.emit"), patch("core.agents.observer.attach"), redirect_stdout(out):
            D.run_text_mode(SimpleNamespace(ask=ask, quick_status_reply=lambda said, status, anlam_box=None: (STATUS_BOXES.append(anlam_box), live)[1],
                                                  last_reply=lambda: LAST_REPLY))
    finally:
        builtins.input = old_input
    return out.getvalue(), seen, asked, heard


def typed_twin():
    """Typed mode: the live status line also goes to the running job."""
    out, seen, _asked, _heard = _typed(LIVE)
    ek = seen.get("ek") or []
    check([(e["text"], e.get("karsilik")) for e in ek] == [(SORU, LIVE)], f"typed twin: the job heard it: {ek}")
    check(f"LUCY (CANLI DURUM) > {LIVE}" in out, "typed twin: the status line is still printed")


def typed_twin_silent_unread_note_becomes_the_next_turn():
    """S2 in typed mode: a silent status line and a job that never read the note → his words are the next turn, understood
    once; an answered note is simply dropped."""
    _out, _seen, asked, heard = _typed("", reads=False)
    check(asked == [ASK, SORU], f"typed: unanswered words become the next turn: {asked}")
    check(heard.count(SORU) == 1, f"typed: understood once (the box is carried): {heard}")
    _out, _seen, asked, _heard = _typed(LIVE, reads=False)
    check(asked == [ASK], f"typed: answered aloud, unread: dropped, no second turn: {asked}")


def typed_text_has_no_transcript_reading():
    from core.understanding import turn_facts as TF
    from core.understanding.schema import parse
    from perception import remote_input as RI

    spoken, typed = "Dağa çıkmasına 4 saat falan var", "Dağa çıkmasına 4 saat falan daha var mı"
    base = {"kime": "lucy", "anlam": "x", "guven": 0.9, "cevap_gerekir": True, "bekleyen_sorular": [],
            "durum_degisikligi": [], "hedefler": [], "hizli_eylem": [],
            "duzeltmeler": [{"duyulan": "Dağa", "kastedilen": "daha", "guven": 0.8}]}
    import json

    anlam = parse(json.dumps(base, ensure_ascii=False))
    TF.reset_for_tests()
    RI.reset_channels_for_tests()
    check("duyulan: «Dağa»" in TF.note(spoken, anlam), "spoken words keep the misheard reading")
    check(TF.reading_for(spoken) != "", "…and the turn gets it")
    RI._note_channel(typed, "http")   # the text came by the queue / HTTP / phone
    check(TF.note(typed, anlam) == "" and TF.reading_for(typed) == "", "typed (http) words get no misheard reading")
    RI._note_channel(spoken + " yazdım", "qt")   # typed in her own window
    check(TF.note(spoken + " yazdım", anlam) == "", "typed (her window) words get no misheard reading")
    RI.reset_channels_for_tests()
    TF.reset_for_tests()


def unread_words_become_a_fact_not_a_turn():
    """A8 (ADR-043: no action on words nobody understood; Lucy asks): words heard through the microphone during a running turn
    that the understanding could not read are dropped as before (no turn, no job input, no provenance) — but the FACT that they
    were heard stays: verbatim, when, "not understood", "unknown if meant for her". Her NEXT turn's context carries one line
    about it; it is single use (no timer). Three drop sites: silent live voice on the tool lane, the chat lane, the stale line."""
    from core.turn import addenda as AD
    from core.understanding import turn_facts as TF
    from perception import remote_input as RI

    RI.reset_channels_for_tests()
    # 1. tool lane, silent live voice, understanding failed
    H._fresh()
    TF.reset_for_tests()
    seen, started, nxt = {}, threading.Event(), {}

    def job(text, kw):
        kw["on_lane"]("tool")
        H._open_job(text)
        seen["key"] = H._my_key()
        started.set()
        time.sleep(1.5)
        H._close_job("Baktım, ayarlar açık.")
        return "Baktım, ayarlar açık."

    out, heard, calls = _voice(lambda said, status: "", [job, H._record(nxt)], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK] and "next" not in nxt, f"still no turn: {calls}")
    check(AD._BOXES.get(seen["key"], []) == [], "nothing reached the job")
    from core.turn import provenance as PV

    PV.begin_turn(None)   # a speculative turn that is cancelled: it builds a prompt and never commits
    line = TF.turn_facts("Nexus'ta ne buldun")
    check("[DUYULDU AMA ANLAŞILMADI]" in line and f"«{SORU}»" in line, f"her next turn carries the fact: {line!r}")
    check("saat " in line and "bilinmiyor" in line and "okuyamadı" in line, f"when / unknown addressee / not understood: {line!r}")
    check(TF.unread_texts() == SORU, f"the raw words for the turn's trace: {TF.unread_texts()!r}")
    PV.begin_turn(None)   # the real next turn (another box)
    check(TF.turn_facts("evet") == line, "a turn that never committed did not use the fact up (review 4, M2)")
    TF.settle_unread()   # …it commits
    check(TF.turn_facts("evet") == line, "the same turn's other lane build carries it again (same turn)")
    TF.note_unread("sonradan duyulan")   # heard after the commit, shown by this turn's later build: this turn's
    check("sonradan duyulan" in TF.turn_facts("evet"), "words heard after the commit reach the same turn's later build")
    PV.begin_turn(None)   # the turn after that, with the SAME words (review 4, L3)
    check("DUYULDU" not in TF.turn_facts("evet"), "the turn after that finds it gone, same text or not (single use)")
    check(TF.unread_texts() == "", "…and nothing is left for its trace")
    PV.begin_turn(None)
    check("DUYULDU" not in TF.turn_facts("Nexus'ta ne buldun"), "…and it does not come back")
    TF.note_unread("kutusuz tur")   # no box (an internal call): shown once, dropped at its commit
    PV._LOCAL.box = None
    check("kutusuz tur" in TF.turn_facts("x y"), "a turn without a box still carries the fact")
    TF.settle_unread()
    check("DUYULDU" not in TF.turn_facts("x y"), "…and uses it up at its commit")
    # 2. chat lane: his words stop nothing and open no turn, the fact is kept
    H._fresh()
    TF.reset_for_tests()
    seen, started = {}, threading.Event()

    def chat(text, kw):
        kw["on_lane"]("chat")
        started.set()
        time.sleep(1.5)
        return "Tamam."

    out, heard, calls = _voice(lambda said, status: "", [chat], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK], f"chat lane: no turn: {calls}")
    check(f"«{SORU}»" in TF.turn_facts("sonraki söz"), "chat lane: the fact is kept")
    # 3. stale line: the job ended while the live line was made, the words were never read
    H._fresh()
    TF.reset_for_tests()
    seen, started, finish, nxt = {}, threading.Event(), threading.Event(), {}

    def live(said, status):
        finish.set()
        time.sleep(0.6)
        return LIVE

    out, heard, calls = _voice(live, [_job(seen, started, finish), H._record(nxt)], H._interrupts((started, SORU)), soru=None)
    check(calls == [ASK] and "LUCY (CANLI)" not in out, f"stale line: nothing spoken, no turn: {calls}")
    check(f"«{SORU}»" in TF.turn_facts("sonraki söz"), "stale line: the fact is kept")
    TF.reset_for_tests()


def only_unread_words_leave_a_fact():
    """A8: the fact is for words that could NOT be understood, not for every dropped one. Understood-but-not-for-her words
    (the understanding read them), words the live voice answered aloud, typed text and words that never reached the loop's
    drop leave nothing; the dropped words never enter provenance or the job's box."""
    from core.turn import addenda as AD
    from core.understanding import turn_facts as TF
    from mind.turn_control import _note_unread, _unanswered_notes
    from perception import remote_input as RI

    def box(anlam, ready=True):
        ev = threading.Event()
        if ready:
            ev.set()
        return {"ev": ev, "anlam": anlam}

    RI.reset_channels_for_tests()
    TF.reset_for_tests()
    AD.reset_for_tests()
    for text in ("anlaşılmayan söz", "başkasına söz", "cevaplanan söz", "geç gelen söz"):
        AD.push("kk", text, "durum")
    told = [{"key": "", "text": "anlaşılmayan söz", "aloud": False, "box": box(None)},
            {"key": "kk", "text": "başkasına söz", "aloud": False, "box": box(H.A(kime="baska", guven=0.95))},
            {"key": "", "text": "cevaplanan söz", "aloud": True, "box": box(None)},
            {"key": "kk", "text": "geç gelen söz", "aloud": False, "box": box(None, ready=False)}]
    out = _unanswered_notes(told)
    check(out == [], f"none of them is carried: {out}")
    said = TF.turn_facts("yeni tur")
    check("«anlaşılmayan söz»" in said and "«geç gelen söz»" in said, f"unread words (failed / not arrived) leave the fact: {said!r}")
    check("başkasına söz" not in said and "cevaplanan söz" not in said,
          f"read (not for her) and answered-aloud words leave none: {said!r}")
    check(AD._BOXES.get("kk", []) == [], "the notes left the box (no job input)")
    TF.reset_for_tests()
    RI._note_channel("yazılan söz", "qt")   # typed in her window: not heard speech
    _note_unread("yazılan söz", box(None))
    check(TF.turn_facts("yeni tur") == "", "typed text is no heard speech: no fact")
    RI.reset_channels_for_tests()
    _note_unread("   ", box(None))
    _note_unread("bir söz", box(H.A()))   # an understanding that arrived: it was read
    check(TF.turn_facts("yeni tur") == "", "empty words / a read understanding: no fact")
    # bounded, deduplicated, quotes cannot break the line
    for i in range(6):
        _note_unread(f"söz {i} «a» b", box(None))
    _note_unread("söz 5 «a» b", box(None))
    line = TF.turn_facts("yeni tur")
    check("söz 5" in line and "söz 3" in line and "söz 2" not in line and line.count("söz 5") == 1, f"newest three, once each: {line!r}")
    TF.reset_for_tests()


def status_reply_gets_the_interjections_own_box():
    """W2-fix3: the status reply is called with the interjection's OWN understanding box, so his hold tags in that line are his
    only when the words were said to her (`chat_escape.said_to_her`); a line triggered by words of unclear addressee still
    quarantines (the box says kime != lucy)."""
    from core.turn import chat_escape as ce

    for kime, hers in (("lucy", True), ("belirsiz", False)):
        H._fresh()
        STATUS_BOXES.clear()
        seen, started = {}, threading.Event()
        a = H.A(anlam="Eray ne gördüğünü soruyor", cevap_gerekir=True, kime=kime)
        _voice(lambda said, status: LIVE, [_job(seen, started)], H._interrupts((started, SORU)), soru=a)
        box = STATUS_BOXES[-1] if STATUS_BOXES else None
        check(isinstance(box, dict) and "ev" in box and box.get("anlam") is a, f"voice, kime={kime}: the status reply got his box: {box}")
        check(ce.said_to_her(box, SORU, no_box=False) is hers, f"voice, kime={kime}: holds in the line are his only if {hers}")
    STATUS_BOXES.clear()
    out, _seen, _asked, _heard = _typed(LIVE)
    box = STATUS_BOXES[-1] if STATUS_BOXES else None
    check(isinstance(box, dict) and "ev" in box and ce.said_to_her(box, SORU, no_box=False), f"typed: the box too: {box}")


def main():
    status_reply_gets_the_interjections_own_box()
    live_line_reaches_the_job()
    silent_live_voice_still_tells_the_job()
    unread_interjection_does_not_touch_the_job()
    stale_live_line_is_dropped()
    a_line_commits_only_when_it_is_voiced()
    silent_and_unread_becomes_the_next_turn()
    an_unclear_repeat_request_is_not_replayed_in_the_tool_lane()
    silent_and_never_understood_is_dropped()
    only_understood_and_addressed_words_are_carried()
    a_chat_lane_interjection_nobody_understood_stops_nothing()
    answered_aloud_and_unread_is_dropped()
    an_ek_key_does_not_bring_a_status_note_back()
    queued_texts_join_and_a_single_text_keeps_its_box()
    joined_texts_keep_the_strictest_door()
    a_combined_turn_runs_gated()
    a_queued_carry_does_not_swallow_a_remote_command()
    typed_twin()
    typed_twin_silent_unread_note_becomes_the_next_turn()
    typed_text_has_no_transcript_reading()
    unread_words_become_a_fact_not_a_turn()
    only_unread_words_leave_a_fact()
    print(f"LOOP INTERJECTION TEST PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
