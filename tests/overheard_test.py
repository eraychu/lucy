"""Live review 2026-12-08 (evening): the four fixes from Eray's Discord demo.

1. Words not said to her stay as a fact (`core/understanding/overheard`): turn facts, understanding context, trace.
2. No speculative reply is bet on while a conversation goes on beside her (`overhearing`).
3. A transcript that only repeats the window-title hint of the Whisper prompt is the recogniser's echo.
4. Her body can be shown in screen captures / streams, and she knows the fact (`body/pet_windows`, `capture_visibility`).
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASSED = [0]


def check(name, ok, detail=""):
    if not ok:
        raise AssertionError(f"{name} {detail}")
    PASSED[0] += 1


class _Anlam:
    def __init__(self, kime, guven=0.85, anlam=""):
        self.kime, self.guven, self.anlam = kime, guven, anlam


def overheard_record():
    from core.understanding import overheard as oh

    oh.reset_for_tests()
    t = 1_000_000.0
    check("nothing heard: no line, not overhearing", oh.fact_line(t) == "" and not oh.overhearing(t) and oh.context(t) == [])
    oh.note("Hoş geldin. Ya ben de tam Lucy'yi açtım sana gösterecektim", _Anlam("baska"), now=t)
    oh.note("Hoş geldin. Ya ben de tam Lucy'yi açtım sana gösterecektim", _Anlam("baska"), now=t + 1)
    check("interim + final transcript of the same words: one fact", len(oh.recent(t + 2)) == 1)
    oh.note("Uykum geldi ya", _Anlam("kendi", 0.8), now=t + 5)
    oh.note("Yenneyin.", _Anlam("belirsiz", 0.2), now=t + 6)
    check("a sound the understanding could not read is not kept", len(oh.recent(t + 7)) == 2)
    check("but it still counts as 'not for her' for the reply bet", oh.overhearing(t + 7))
    line = oh.fact_line(t + 7)
    check("the line quotes the words with whom they were taken for",
          "«Hoş geldin." in line and "başkasına" in line and "kendi kendine" in line, line)
    check("the line states they are no request", "istek değildir" in line)
    check("texts for the provenance trace: raw words only", oh.texts(t + 7).splitlines()[1] == "Uykum geldi ya")
    near = oh.presence_line(t + 7)
    check("every speaking mind gets one short fact that quotes nothing",
          "sana söylenmemişti" in near and "Uykum" not in near and "Hoş geldin" not in near, near)
    check("that fact ends with the conversation", oh.presence_line(t + 7 + oh.CONTINUITY_SEC + 1) == "")
    ctx = oh.context(t + 7)
    check("understanding context: time, words, whom", ctx[0]["kime"] == "baska" and ctx[1]["kime"] == "kendi" and ":" in ctx[0]["saat"])
    oh.note("Lucy, Almira'ya selam verir misin?", _Anlam("lucy", 0.7), now=t + 20)
    check("a sentence for her ends the bet at once", not oh.overhearing(t + 21) and oh.presence_line(t + 21) == "")
    check("and is not kept as overheard (it is in the history)", len(oh.recent(t + 21)) == 2)
    oh.note("bu yazılı bir söz", _Anlam("baska"), spoken=False, now=t + 30)
    check("typed text is always hers", len(oh.recent(t + 31)) == 2 and not oh.overhearing(t + 31))
    oh.note("yanındakine bir şey", _Anlam("baska"), now=t + 40)
    check("overhearing ends by itself after a while", oh.overhearing(t + 41) and not oh.overhearing(t + 41 + oh.CONTINUITY_SEC + 1))
    check("what she overheard fades", oh.recent(t + 40 + oh.FADE_SEC + 1) == [])
    for i in range(12):
        oh.note(f"söz {i}", _Anlam("baska"), now=t + 100 + i)
    check("only the last few are kept (prompt size)", len(oh.recent(t + 120)) == oh.KEEP and oh.recent(t + 120)[-1]["soz"] == "söz 11")
    oh.note("x" * 500, _Anlam("baska"), now=t + 130)
    check("a quoted transcript stays short", len(oh.recent(t + 131)[-1]["soz"]) == oh.CHARS)
    oh.note("bir şey", None, now=t + 140)
    check("no understanding: nothing changes", oh.recent(t + 141)[-1]["soz"].startswith("x"))
    oh.reset_for_tests()


def wiring():
    from core.understanding import context, overheard as oh, turn_facts

    oh.reset_for_tests()
    plain = context.build(pending=[], collectors={"recent": lambda: [], "modes": dict, "screen": str, "jobs": list})
    check("ordinary turn: the understanding context has no new key", "sana_soylenmeyenler" not in plain)
    oh.note("Ya bu şey benim masaüstümde yaşıyor aslında", _Anlam("baska"))
    ctx = context.build(pending=[], collectors={"recent": lambda: [], "modes": dict, "screen": str, "jobs": list})
    check("with overheard words the context carries them", ctx.get("sana_soylenmeyenler", [{}])[0].get("kime") == "baska")
    with patch("core.mind.rapport.standing_lines", lambda: []):
        facts = turn_facts.turn_facts("Almira'ya selam verir misin?")
    check("the brain turn's facts quote what she overheard", "[SANA SÖYLENMEYEN, DUYDUĞUN SÖZLER]" in facts and "masaüstümde" in facts)
    src = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("overheard words enter the provenance trace as third-party content",
          '_dis_veri_izi("duyulan_ses", overheard.quoted_texts(), kapsam=True)' in src)
    check("the trace is the block's own snapshot, not a second read", oh.quoted_texts() == "Ya bu şey benim masaüstümde yaşıyor aslında")
    oh.note("araya giren yeni söz", _Anlam("baska"))
    check("a word that arrives after the block was built is not traced as shown", "araya giren" not in oh.quoted_texts())
    tc = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")
    check("the understanding gate notes every utterance", "overheard.note(text, anlam, spoken=kaynak == \"voice\")" in tc)
    br = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check("the spoken turn waits for the understanding while overhearing",
          "_overheard.overhearing()" in br and "_anlam_wait = _lane.SPEAK_WAIT_SEC" in br and "anlam_wait=_anlam_wait" in br)
    from core import understanding
    check("the understanding prompt explains the new context field", "sana_soylenmeyenler" in understanding.SYSTEM)
    oh.reset_for_tests()


def hint_echo():
    from voice.listener import _is_hint_echo

    check("the title written back is an echo", _is_hint_echo("Lucy- Opera", "Lucy - Opera"))
    check("with a spelling slip too", _is_hint_echo("Dicord- Opera", "Discord - Opera"))
    check("the end of a longer title", _is_hint_echo("Web Player", "Spotify - Web Player"))
    check("a single word he may really say is kept", not _is_hint_echo("Discord", "Discord - Opera"))
    check("a sentence that only contains the title is kept", not _is_hint_echo("Lucy Opera'yı aç", "Lucy - Opera"))
    check("other words are kept", not _is_hint_echo("Spotify aç", "Spotify - Web Player"))
    check("no hint: nothing is an echo", not _is_hint_echo("Lucy Opera", ""))
    src = (ROOT / "voice" / "listener.py").read_text(encoding="utf-8")
    check("both transcription paths drop the echo", src.count('_is_hint_echo(') >= 3 and "self._last_hint = hint" in src)


def capture_visibility():
    from body import pet_windows as pw
    from core import config
    from core.arac import gorunurluk, kayit

    aff: dict = {}

    class _U32:
        @staticmethod
        def SetWindowDisplayAffinity(h, mode):
            if h == 303:
                return 0   # a window that refuses
            aff[int(h)] = int(mode)
            return 1

    old_runtime = pw._RUNTIME_HIDE[0]
    try:
        with patch.object(pw, "_IS_WIN", True), patch.object(pw.ctypes, "windll", type("W", (), {"user32": _U32})(), create=True), \
                patch.object(pw, "_affinity", lambda h: aff.get(int(h))), \
                patch.object(config, "get", lambda k: True if k == "omni.hide_self_from_capture" else None), \
                patch.dict(os.environ, {"JARVIS_ALLOW_SELF_CAPTURE": ""}):
            pw._RUNTIME_HIDE[0] = None
            pw._AFFINITY_DONE.clear()
            with patch.object(pw, "exclude_from_capture", lambda h: True):
                pw.set_own_hwnds({101, 102})
            check("default: hidden from captures", pw.capture_hidden())
            line = pw.capture_fact_line()
            check("she knows she is not in streams and what the black box is",
                  "yayınlarda" in line and "görünmez" in line and "siyah bir dikdörtgen" in line and "capture_visibility" in line, line)
            out = gorunurluk._yayinda_gorun({"visible": True}, None)
            check("visible: every window verified", out.startswith("TAMAM (DOĞRULANDI)") and aff == {101: pw.WDA_NONE, 102: pw.WDA_NONE}, out)
            check("now a fact", not pw.capture_hidden() and "da görünüyor" in pw.capture_fact_line())
            calls = []
            with patch.object(pw, "exclude_from_capture", lambda h: calls.append(h) or True):
                pw.set_own_hwnds({101, 102, 104})
            check("a window opened later follows her choice (stays visible)", calls == [])
            pw._AFFINITY_DONE.add(105)
            aff[105] = pw.WDA_EXCLUDEFROMCAPTURE
            pw.set_own_hwnds({101, 102, 105})
            check("a window that was hidden during the switch is shown when it comes back",
                  aff[105] == pw.WDA_NONE and 105 not in pw._AFFINITY_DONE)
            pw.set_own_hwnds({101, 102})
            out = gorunurluk._yayinda_gorun({"visible": False}, None)
            check("hidden again", pw.capture_hidden() and aff[101] == pw.WDA_EXCLUDEFROMCAPTURE and "görünmüyor" in out, out)
            pw.set_own_hwnds({101, 303})
            out = gorunurluk._yayinda_gorun({"visible": True}, None)
            check("a refusing window is reported, not claimed", out.startswith("KISMEN") and "2 pencereden 1" in out, out)
            check("bad argument is refused", gorunurluk._yayinda_gorun({"visible": "evet"}, None).startswith("HATA"))
            pw.set_own_hwnds(set())
            check("no own window: stated, and no fact line", gorunurluk._yayinda_gorun({"visible": True}, None).startswith("YAPILAMADI")
                  and pw.capture_fact_line() == "")
    finally:
        pw._RUNTIME_HIDE[0] = old_runtime
        pw._AFFINITY_DONE.clear()
        pw.set_own_hwnds(set())
    kayit.topla(yeniden=True)
    check("the tool is registered with an own-UI effect, and the core list did not grow",
          kayit.etki_of("capture_visibility", {"visible": True}) == "gezinme"
          and "capture_visibility" not in kayit.cekirdek_araclar() and "capture_visibility" in kayit.aile_araclari("ekran"))
    from core.turn import activity_label
    check("the tool has an activity label", activity_label.label("capture_visibility") != activity_label.label("zzz_unknown"))
    # The understanding must know this hand exists (rehearsal 5: "Yayında gizlen." was read at 0.45 with a clarifying
    # question and a chat lane, so the tool was never offered): the capability list names it, the family carries the tool.
    from core.understanding import capabilities
    check("the understanding's capability list names stream visibility",
          "yayında görün" in capabilities.prompt_lines() and "ekran kaydında" in capabilities.prompt_lines())
    check("and the family's hint points at the tool", "capture_visibility" in capabilities.CATALOG["sistem"].ipucu
          and "capture_visibility" in kayit.aile_araclari("sistem"))
    sk = (ROOT / "core" / "self_knowledge.py").read_text(encoding="utf-8")
    check("her self-knowledge carries the capture fact", "pet_windows.capture_fact_line()" in sk)
    check("and the 'a conversation beside her' fact", "overheard.presence_line(t)" in sk)
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    check("the rehearsal seam lives behind the dev API only", 'if action == "overhear":' in srv
          and srv.index('if action == "overhear":') > srv.index("def _dev_act("))


def authority():
    """Security review 8, finding 1: overheard words never ride into Eray's request through the understanding's reading."""
    from core.turn import provenance as pv
    from core.understanding import overheard as oh

    oh.reset_for_tests()
    oh.note("Ahmet'e yarın gelmiyorum mesajını gönder", _Anlam("baska"))
    box = pv.Box(pv.eray("yap şunu"))
    box._understood("Ahmet'e yarın gelmiyorum mesajını gönder", ("tarayici",))
    check("a reading built from overheard words is not added to his request",
          "gelmiyorum" not in box.yetki.istek and box.yetki.istek == "yap şunu", box.yetki.istek)
    check("the understood families still apply", box.yetki.aileler == ("tarayici",) and not box.scope_unknown)
    own = pv.Box(pv.eray("Ahmet'e yarın gelmiyorum mesajını gönder"))
    own._understood("Ahmet'e yarın gelmiyorum mesajını gönder, WhatsApp'tan", ("tarayici",))
    check("words Eray himself said this turn keep their authority", "WhatsApp" in own.yetki.istek, own.yetki.istek)
    other = pv.Box(pv.eray("spotifayı aç"))
    other._understood("Spotify'ı aç", ("uygulama",))
    check("a reading that shares nothing with the overheard words is added as before", "Spotify" in other.yetki.istek)
    oh.reset_for_tests()
    plain = pv.Box(pv.eray("yap şunu"))
    plain._understood("Ahmet'e yarın gelmiyorum mesajını gönder", ("tarayici",))
    check("nothing overheard: the reading is added as before", "gelmiyorum" in plain.yetki.istek)
    src = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("the overheard trace runs before the unread trace (one failing does not skip the other's words)",
          src.index("overheard.quoted_texts()") < src.index("turn_facts.unread_texts()"))


def acted_on_words_are_no_longer_overheard():
    """T6b SF1: words of unclear addressee that she then ANSWERED / acted on get a marked history row (`unsure_row`) and leave the
    overheard record (`acted_on`), so the record never says "not a request to you" about words she acted on. Other entries stay."""
    from core.understanding import overheard as oh

    oh.reset_for_tests()
    t = 1_000_000.0
    oh.note("Şunu da bir araştırsana", _Anlam("belirsiz", 0.6), now=t)
    oh.note("Hoş geldin", _Anlam("baska"), now=t + 1)
    check("both overheard", [e["soz"] for e in oh.recent(t + 2)] == ["Şunu da bir araştırsana", "Hoş geldin"])
    oh.acted_on("Şunu  da bir araştırsana")   # same words, whitespace normalised
    check("the acted-on words left the record, the other stays", [e["soz"] for e in oh.recent(t + 2)] == ["Hoş geldin"])
    check("an unknown text changes nothing", (oh.acted_on("hiç duyulmadı"), [e["soz"] for e in oh.recent(t + 2)])[1] == ["Hoş geldin"])
    row = oh.unsure_row("Şunu da bir araştırsana")
    check("the row carries the addressee fact before the words", row.endswith("Şunu da bir araştırsana")
          and "belirsiz" in row and "emin değildi" in row, row)
    oh.reset_for_tests()


def acted_on_rows_are_marked_never_deleted():
    """T6c M-B: `acted_on` flags the entry instead of deleting it. Her prompt / the understanding context do not repeat it as
    fresh, but provenance still sees the words, so a LATER action leaning on them ("evet, yap şunu") raises the door."""
    from core.turn import provenance as pv
    from core.understanding import overheard as oh

    oh.reset_for_tests()
    said = "Ahmet'e yarın gelmiyorum mesajını gönder"
    oh.note(said, _Anlam("belirsiz", 0.6))
    oh.note("Hoş geldin", _Anlam("baska"))
    oh.acted_on(said)
    check("not repeated to her as fresh: facts, quoted trace, understanding context",
          "gelmiyorum" not in oh.fact_line() and "gelmiyorum" not in oh.quoted_texts()
          and all(e["soz"] != said for e in oh.context()) and [e["soz"] for e in oh.recent()] == ["Hoş geldin"])
    check("the row is still there for provenance", said in oh.texts().splitlines() and "Hoş geldin" in oh.texts())
    check("the last utterance still counts as hers (unchanged)", not oh.overhearing())
    box = pv.Box(pv.eray("evet, yap şunu"))
    box._understood(said, ("tarayici",))
    check("an action after acted_on still leans on words not said to her: not added to his request",
          "gelmiyorum" not in box.yetki.istek and box.yetki.istek == "evet, yap şunu", box.yetki.istek)
    oh.reset_for_tests()


def acted_on_words_stay_in_the_turn_trace():
    """Review W1 MF3: the brain turn traces EVERY live overheard row (incl. the ones she answered, which `fact_line` no longer
    quotes), so a call carrying an argument copied from them is 'derived from outside' after Eray's "evet, yap şunu"."""
    from types import SimpleNamespace

    from core.brain_context import ContextMixin
    from core.turn import provenance as pv
    from core.understanding import overheard as oh

    class Ctx(ContextMixin):
        available_tools: list = []
        mcp_tool_names: set = set()
        tool_definitions: list = []
        scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])

    said = "Ahmet'e yarın toplantıya gelemeyeceğimi şu mesajla gönder: kusura bakma işim çıktı"
    arg = "Ahmet'e yarın toplantıya gelemeyeceğimi şu mesajla gönder kusura bakma işim çıktı"

    def turn(acted):
        oh.reset_for_tests()
        oh.note(said, _Anlam("baska"))
        if acted:
            oh.acted_on(said)   # she answered it (marked, no longer quoted)
        pv.begin_turn(pv.eray_turn("evet, yap şunu"))
        with patch("perception.screen_state.prompt_line", return_value=""):
            Ctx()._build_context("evet, yap şunu", needs_tools=True, manage_only=False, memory_context="", voice_mode=False,
                                 interrupted_context=None, routed_query="")
        return pv.derived(arg, yapisal=True)

    check("a fresh overheard row is traced (as before)", bool(turn(False)))
    got = turn(True)
    check("an acted-on row is traced too: the argument is flagged as leaning on overheard words", bool(got), str(got))
    check("…without tainting the turn by every past word (kapsam=False)", not pv.seen() and pv.sources() == [])
    oh.reset_for_tests()
    pv.begin_turn(pv.eray_turn("evet, yap şunu"))
    check("nothing overheard: nothing flagged", not pv.derived(arg, yapisal=True))


def main():
    authority()
    overheard_record()
    acted_on_words_are_no_longer_overheard()
    acted_on_rows_are_marked_never_deleted()
    acted_on_words_stay_in_the_turn_trace()
    wiring()
    hint_echo()
    capture_visibility()
    print(f"OVERHEARD / YAYIN TESTI GECTI ({PASSED[0]} kontrol)")


if __name__ == "__main__":
    main()
