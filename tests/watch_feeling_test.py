"""C4 T4b (ADR-051) — real feelings while watching: `[his: ad şiddet]` (core/watch_react), `mood.apply_scene`,
`affect.appraise("sahne")`, single voice (ADR-057), D15 encounter privacy; plus the soul/mood flush race fix.

- The tag never reaches VoiceGate, the speaker (Fish TTS), the panel/history, repeat_guard or live_voice._RECENT.
- A scene feeling moves mood axes (never `hurt`), never opens a grievance, never writes an Eray reproach.
- No tag -> no feeling (code never invents one). A silent answer may still carry a feeling.
- Encounters: verified media title only; non-media window, meeting or Omni pause -> none.
- mood flush: a stale (older) pending state can never overwrite a newer one; unique tmp via atomic_write_json.
No network, temp stores only, seconds.
"""
import os
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="watch_feeling_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
import config.settings  # noqa: E402,F401  (loads .env with override=True; env is written AFTER it)

os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")

from soul import mood  # noqa: E402

with mood._WRITE_LOCK:
    mood._PENDING = None
mood.MOOD_PATH = TMP / "mood.json"
mood._STATE = None
mood._STATE_PATH = None

from core import watch_react as WR  # noqa: E402
from core import live_voice as LV  # noqa: E402
from core.mind import initiative, life, repeat_guard, voice_gate  # noqa: E402
from soul.affect import grievances as G  # noqa: E402

for _name, _p in (("life", life.STORE), ("mood", mood.MOOD_PATH)):
    if TMP.resolve() not in Path(_p).resolve().parents:
        raise SystemExit(f"ABORT: {_name} store not under temp dir: {_p}")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh_mood():
    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_", dir=TMP)) / "mood.json"
    mood.reset()


_N = [0]


def _watch(gen_line, media="(3) Valorant Masters - YouTube - Google Chrome", activity="izliyor", paused=False,
           interest=0.9, spoken_sink=None, real_scene=True):
    """Runs the real `_react_live` → `_say_and_note` → VoiceGate path with the model and floor faked.
    Returns (delivered texts, note_encounter calls, apply_scene calls, generated contexts)."""
    delivered = spoken_sink if spoken_sink is not None else []
    notes, scenes, contexts = [], [], []
    _N[0] += 1
    fake_omni = types.ModuleType("perception.omni_watch")
    fake_omni.status = lambda: {"paused": paused}
    saved = sys.modules.get("perception.omni_watch")
    sys.modules["perception.omni_watch"] = fake_omni
    real_apply = mood.apply_scene

    def gen(ctx, fallback="", **k):
        contexts.append((ctx, k))
        return gen_line

    def apply_spy(his, siddet, ozet=""):
        scenes.append((his, siddet, ozet))
        return real_apply(his, siddet, ozet) if real_scene else {}

    try:
        with patch("core.live_voice.generate_live_reaction", gen), \
                patch.object(voice_gate, "_proactive_allowed", lambda intent: (True, "")), \
                patch.object(voice_gate, "_claim", lambda intent: "tok"), \
                patch.object(voice_gate, "_floor_still_mine", lambda tok: True), \
                patch.object(voice_gate, "_release", lambda *a, **k: None), \
                patch.object(voice_gate, "_stale", lambda v: False), \
                patch.object(WR, "is_chat_active", lambda: False), patch.object(WR, "_busy", lambda: False), \
                patch.object(WR, "_cfg", lambda k, d: d), \
                patch.object(initiative, "current_activity", lambda: activity), \
                patch.object(initiative, "feed_event", lambda *a, **k: None), \
                patch.object(mood, "apply_scene", apply_spy), \
                patch.object(life, "note_encounter", lambda *a, **k: notes.append((a, k)) or "k1"):
            WR.set_handler(lambda text: delivered.append(text) or True)
            WR._state["seen_descs"].clear()
            WR._state["lines"].clear()
            WR._react_live(f"yeni bir sahne {_N[0]}: final raundu son saniye", "", 0.9, media, "", False, None,
                           interest)
    finally:
        WR.set_handler(None)
        if saved is None:
            sys.modules.pop("perception.omni_watch", None)
        else:
            sys.modules["perception.omni_watch"] = saved
    return delivered, notes, scenes, contexts


# ---------------------------------------------------------------- split_feeling (format work on Lucy's own tag)
def test_split_feeling():
    check(WR.split_feeling("Ahh ne yaptın! [his: sinir 0.8]") == ("Ahh ne yaptın!", "sinir", 0.8), "basic tag")
    t, h, s = WR.split_feeling("[SESSIZ] [HİS: Şaşkınlık 0,6]")
    check(t == "[SESSIZ]" and h == "saskinlik" and abs(s - 0.6) < 1e-9, f"Turkish case/comma folded: {(t, h, s)}")
    check(WR.split_feeling("Vay [his: heyecan") == ("Vay", "heyecan", 0.5), "unclosed tag, no number -> middle")
    check(WR.split_feeling("bu his çok güzel") == ("bu his çok güzel", None, 0.0), "the word 'his' is not a tag")
    check(WR.split_feeling("x [his: bilinmez 0.9] y") == ("x y", None, 0.0), "unknown name stripped, no feeling")
    t, h, s = WR.split_feeling("A [his: keyif 0.3] B [his: heyecan 0.9]")
    check(t == "A B" and h == "heyecan" and abs(s - 0.9) < 1e-9, "strongest of several tags")
    check(WR.split_feeling("Off [his: sinir 7]")[2] == 1.0, "intensity clamped to 1")


# ---------------------------------------------------------------- single voice (ADR-057)
def test_etiket_sizmaz():
    _fresh_mood()
    line = "Ahh ne yaptın, son saniyede kaçırdın bunu! [his: sinir 0.8]"
    delivered, _n, scenes, _c = _watch(line)
    check(delivered == ["Ahh ne yaptın, son saniyede kaçırdın bunu!"], f"VoiceGate delivers tag-free: {delivered}")
    st = WR.status()
    check("[his" not in st["last_line"] and all("[his" not in x for x in WR._state["lines"]),
          "watch_react panel/state lines tag-free")
    log = voice_gate.recent_log(1)[-1]
    check(log["spoken"] and "[his" not in log["text"], f"VoiceGate log tag-free: {log}")
    mem = repeat_guard.guard().recent()
    check(mem and mem[-1] == delivered[0] and all("[his" not in x for x in mem), f"repeat_guard memory tag-free: {mem}")
    check(len(scenes) == 1 and scenes[0][0] == "sinir", f"feeling reaches apply_scene once: {scenes}")
    from voice.speaker import clean_text_for_speech

    check("his" not in clean_text_for_speech("Ahh [his: sinir 0.8] [laugh]", fish_tags=True).replace("Ahh", ""),
          "speaker (Fish TTS path) never sees the his tag")
    from core.lucy_presence import parse_directives

    check("[his" not in parse_directives("Vay [his: heyecan 0.7]")[0], "gesture parser strips the tag")


def test_live_voice_recent():
    LV._RECENT.clear()
    with patch.object(LV, "_call_single", lambda ctx: "Harika bir hamle! [his: heyecan 0.9]"):
        out = LV.generate_live_reaction("olay")
    check("[his: heyecan 0.9]" in out, "caller (watch_react) still receives the tag to read it")
    check(list(LV._RECENT)[-1] == "Harika bir hamle!", f"_RECENT tag-free: {list(LV._RECENT)}")
    LV._RECENT.clear()
    with patch.object(LV, "_call_single", lambda ctx: "[SESSIZ] [his: keyif 0.4]"):
        check(LV.generate_live_reaction("olay") == "", "default: silent -> empty (old callers unchanged)")
        check(LV.generate_live_reaction("olay", keep_silent=True) == "[SESSIZ] [his: keyif 0.4]",
              "keep_silent: silent answer returned as-is")
    check(not LV._RECENT, "silent answers never enter _RECENT")


# ---------------------------------------------------------------- mood.apply_scene
def test_sinir_icerige():
    _fresh_mood()
    before = mood._load()
    a0, h0 = float(before["axes"]["anger"]), float(before["axes"]["hurt"])
    g0 = list(before.get("grievances") or [])
    out = mood.apply_scene("sinir", 0.8, "Valorant Masters")
    check(float(out["axes"]["anger"]) > a0, "anger rises")
    check(float(out["axes"]["hurt"]) == h0, "hurt untouched")
    check(list(out.get("grievances") or []) == g0 and not G.open_list(out), "grievance ledger unchanged")
    rec = out["appraisals"][-1]
    check(rec["kind"] == "sahne" and "izlediğin sahne" in rec["cause"] and "Eray" not in rec["cause"],
          f"reason is the scene, no Eray reproach: {rec}")
    check(not mood.is_sulking(), "no sulk from content")


def test_heyecan_birikir():
    _fresh_mood()
    p0 = float(mood._load()["axes"]["playful"])
    p1 = float(mood.apply_scene("heyecan", 0.8)["axes"]["playful"])
    p2 = float(mood.apply_scene("heyecan", 0.8)["axes"]["playful"])
    check(p0 < p1 < p2 <= 1.0, f"two excitements accumulate: {p0} {p1} {p2}")
    recs = [r for r in mood._load()["appraisals"] if r.get("kind") == "sahne"]
    check(len(recs) == 1, f"same feeling refreshes its reason record instead of flooding: {len(recs)}")
    data = mood._load()
    data["last_ts"] = float(data["last_ts"]) - 30 * 60
    p3 = float(mood.apply_scene("heyecan", 0.0)["axes"]["playful"])
    check(p3 < p2, f"then decays naturally: {p2} -> {p3}")
    e0 = float(mood._load()["axes"]["energy"])
    check(float(mood.apply_scene("uzuntu", 1.0)["axes"]["energy"]) < e0, "negative effect lowers the axis")
    check(mood.apply_scene("bilinmez", 1.0)["appraisals"][-1]["kind"] == "sahne", "unknown feeling: no new record")


def test_affect_sahne_kapisi():
    _fresh_mood()
    from soul import affect

    seen = []
    with patch.object(mood, "apply_scene", lambda h, s, o="": seen.append((h, s, o)) or {}):
        affect.appraise(affect.AffectEvent("sahne", sub="keyif", intensity=0.6, text="Dune"))
    check(seen == [("keyif", 0.6, "Dune")], f"appraise('sahne') -> mood.apply_scene: {seen}")


# ---------------------------------------------------------------- no tag -> no feeling; silent feeling
def test_etiketsiz_his_yok():
    _fresh_mood()
    delivered, _n, scenes, _c = _watch("Vay be, bu bölüm gerçekten harikaydı sonuna kadar!")
    check(delivered and scenes == [], f"no tag -> apply_scene not called: {scenes}")
    _d, _n, scenes, _c = _watch("Oha bu hamle çok iyiydi gerçekten! [his: bilinmez 0.9]")
    check(scenes == [], "unknown feeling name -> not called")


def test_sessiz_his():
    _fresh_mood()
    delivered, _n, scenes, ctx = _watch("[SESSIZ] [his: keyif 0.6]")
    check(delivered == [], "silent answer is not spoken")
    check(scenes == [("keyif", 0.6, "Valorant Masters")], f"silent feeling still felt, ozet = media title: {scenes}")
    check(ctx and ctx[0][1].get("keep_silent") is True, "watch asks live_voice to keep the silent answer")


# ---------------------------------------------------------------- prompt
def test_istem_kalipsiz():
    import re

    p = WR._live_context("bir sahne", "", "Valorant", "")
    check("(merak, şaşkınlık" not in p and "espri, tahmin" not in p, "no canned attitude/mood list")
    check(not re.search(r"(en fazla|en çok|maks)\s*\d+|\d+\s*(kelime|cümle)", p), "no numeric length cap")
    check("[his:" in p and "[SESSIZ]" in p and "{hisler}" not in p, "feeling + silence contract present")
    check(all(ad in p for ad in WR._his_adlari()), "tag names come from duygu.sahne (single source)")
    import yaml

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    check("{hisler}" in raw["modes"]["watch"], "persona modes.watch carries the his contract")


# ---------------------------------------------------------------- D15 privacy
def test_karsilasma_d15():
    _fresh_mood()
    _d, notes, _s, _c = _watch("İnanılmaz, son saniyede kazandı! [his: heyecan 0.8]", interest=0.9)
    check(len(notes) == 1, f"media + strong feeling -> one encounter: {notes}")
    a, k = notes[0]
    check(a[0] == "Valorant Masters" and a[1] == "izleme" and abs(a[2] - 0.8) < 1e-9,
          f"media title only (browser chrome stripped), strength = feeling: {a}")
    check("final raundu" not in a[3], "evidence carries no scene text")
    for pencere in ("Q3 bütçe raporu.docx - Word", "Gelen Kutusu (12) - eray@posta.com - Outlook",
                    "main.py - Jarvis - Visual Studio Code"):
        _d, notes, scenes, _c = _watch("Bu çok heyecanlıydı gerçekten be! [his: heyecan 0.8]", media=pencere)
        check(notes == [], f"non-media window -> 0 encounters: {pencere}")
        check(scenes and scenes[0][2] == "", f"non-media window title never enters the mood reason: {scenes}")
    _d, notes, _s, _c = _watch("Bu çok heyecanlıydı gerçekten be! [his: heyecan 0.8]", activity="görüşme")
    check(notes == [], "meeting -> 0 encounters")
    _d, notes, _s, _c = _watch("Bu çok heyecanlıydı gerçekten be! [his: heyecan 0.8]", paused=True)
    check(notes == [], "Omni paused -> 0 encounters")
    _d, notes, _s, _c = _watch("Hmm, idare eder bir sahneydi bence. [his: keyif 0.3]", interest=0.9)
    check(notes == [], "a mild feeling is not a strong encounter")


# ---------------------------------------------------------------- mood flush race
def _disk():
    import json

    return json.loads(Path(mood.MOOD_PATH).read_text(encoding="utf-8"))


def test_flush_stale_cannot_overwrite():
    _fresh_mood()
    mood.flush()
    data = mood._load()
    data["valence"] = 0.11
    mood._save(data)
    with mood._WRITE_LOCK:                      # flush A pops the older state, then is delayed before writing
        stale, mood._PENDING = mood._PENDING, None
    data["valence"] = 0.22
    mood._save(data)
    check(mood.flush() and abs(_disk()["valence"] - 0.22) < 1e-9, "newer flush B lands first")
    check(mood._flush_pending(stale) is True, "late stale flush returns without error")
    check(abs(_disk()["valence"] - 0.22) < 1e-9, "stale state never overwrites the newer one")
    leftovers = [p.name for p in Path(mood.MOOD_PATH).parent.iterdir() if p.suffix == ".tmp"]
    check(not leftovers, f"no shared/leftover tmp file: {leftovers}")


def test_flush_concurrent_and_failure():
    _fresh_mood()
    errs = []

    def worker(i):
        try:
            for j in range(15):
                with mood._LOCK:
                    d = mood._load()
                    d["turns"] = i * 100 + j
                    mood._save(d)
                mood.flush()
        except Exception as exc:  # noqa: BLE001 — test collects thread errors
            errs.append(exc)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    mood.flush()
    check(not errs, f"no thread errors: {errs}")
    check(_disk()["turns"] == mood._load()["turns"], "disk equals the last in-memory state")
    # Failure: error is not swallowed silently; the state waits for the next flush.
    d = mood._load()
    d["valence"] = 0.33
    mood._save(d)
    with patch("core.data_paths.atomic_write_json", side_effect=PermissionError("locked")):
        check(mood.flush() is False, "write failure reported")
    check(mood._PENDING is not None, "failed state re-queued")
    check(mood.flush() and abs(_disk()["valence"] - 0.33) < 1e-9, "next flush writes it")
    used = []
    real = __import__("core.data_paths", fromlist=["atomic_write_json"]).atomic_write_json
    with patch("core.data_paths.atomic_write_json", lambda *a, **k: used.append(a[0]) or real(*a, **k)):
        mood._save(mood._load())
        mood.flush()
    check(used and Path(used[0]) == Path(mood.MOOD_PATH), "writes go through data_paths.atomic_write_json")


def main():
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    mood.flush()
    print(f"watch_feeling_test OK ({PASS} checks)")


if __name__ == "__main__":
    main()
