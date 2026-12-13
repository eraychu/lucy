"""C4 T4b (ADR-051) — real feelings while watching: `[his: ad şiddet]` (core/watch_react), `mood.apply_scene`,
`affect.appraise("sahne")`, single voice (ADR-057), D15 encounter privacy; plus the soul/mood flush race fix.

- The tag never reaches VoiceGate, the speaker (Fish TTS), the panel/history, repeat_guard or live_voice._RECENT.
- A scene feeling moves mood axes (never `hurt`), never opens a grievance, never writes an Eray reproach.
- No tag -> no feeling (code never invents one). A silent answer may still carry a feeling.
- One mind (ADR-065): the feeling is named in her life loop's decision (`his`); only a verified media title enters
  its reason (D15).
- mood flush: a stale (older) pending state can never overwrite a newer one; unique tmp via atomic_write_json.
No network, temp stores only, seconds.
"""
import os
import sys
import tempfile
import threading
import time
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
from core.mind import life  # noqa: E402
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


def _feel(answer, media="(3) Valorant Masters - YouTube - Google Chrome", real_scene=True):
    """One fresh look of her life loop (fake model answer) right after she saw a scene with `media` on screen.
    Returns the apply_scene calls (what reached her mood)."""
    from core.mind import self_loop as SL

    scenes = []
    real_apply = mood.apply_scene

    def apply_spy(his, siddet, ozet=""):
        scenes.append((his, siddet, ozet))
        return real_apply(his, siddet, ozet) if real_scene else {}

    _N[0] += 1
    WR.note_scene(f"yeni bir sahne {_N[0]}: final raundu son saniye", diff=0.9, media=media)
    SL.reset_for_tests()
    SL.install_for_tests(llm=lambda msgs: (answer, None, "test"), log_path=TMP / f"j{_N[0]}.jsonl",
                         kaynaklar={}, yurutucu=lambda k, an: {"durum": "yapildi", "neden": ""})
    an = SL.An(id=f"w{_N[0]}", t=time.time(), olaylar=("ilginc_an",), durtuler=frozenset(), ayrinti=(),
               varlik="present", uzaktan=False, eray_etkinlik="izliyor", eray_tonu="", since_chat=1e9, sikilma=0.1,
               enerji=0.7)
    fixed = {"ekran": lambda: ("youtube",), "is": lambda: (), "haber": lambda: (), "duygu": lambda: "x",
             "defter": lambda: "d", "beden": lambda: "standing|"}
    with patch.object(mood, "apply_scene", apply_spy):
        SL.isle(an, okuyucular=fixed)
    SL.reset_for_tests()
    return scenes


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
    from voice.speaker import clean_text_for_speech

    check("his" not in clean_text_for_speech("Ahh [his: sinir 0.8] [laugh]", fish_tags=True).replace("Ahh", ""),
          "speaker (Fish TTS path) never sees the his tag")
    from core.lucy_presence import parse_directives

    check("[his" not in parse_directives("Vay [his: heyecan 0.7]")[0], "gesture parser strips the tag")
    _fresh_mood()
    scenes = _feel('{"karar":"soyle","soz":"Ahh, son saniyede kaçırdın!","neden":"sinirlendim",'
                   '"his":{"ad":"sinir","siddet":0.8}}')
    check(len(scenes) == 1 and scenes[0][0] == "sinir" and abs(scenes[0][1] - 0.8) < 1e-9,
          f"a feeling she names in her decision reaches apply_scene once: {scenes}")


def test_live_voice_recent():
    LV._RECENT.clear()
    with patch.object(LV, "_call_single", lambda ctx: "Harika bir hamle! [his: heyecan 0.9]"):
        out = LV.generate_live_reaction("olay")
        raw = LV.generate_live_reaction("olay", keep_silent=True)
    # 2026-12-08: a live line goes to the chat panel/phone/memory as it is returned, so control tags leave it by
    # default (they were printed raw: "[sitem: k719207]"); only a caller that reads the tag itself asks for the raw line.
    check(out == "Harika bir hamle!", f"default: the returned line is tag-free: {out!r}")
    check("[his: heyecan 0.9]" in raw, "keep_silent caller still receives the tag to read it")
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
    check(_feel('{"karar":"hic","neden":"sıradan bir an"}') == [], "no feeling named -> apply_scene not called")
    check(_feel('{"karar":"hic","neden":"x","his":{"ad":"bilinmez","siddet":0.9}}') == [],
          "unknown feeling name -> not called")


def test_sessiz_his():
    _fresh_mood()
    scenes = _feel('{"karar":"hic","neden":"izliyorum","his":{"ad":"keyif","siddet":0.6}}')
    check(scenes == [("keyif", 0.6, "Valorant Masters")], f"silent feeling still felt, ozet = media title: {scenes}")


# ---------------------------------------------------------------- prompt
def test_istem_kalipsiz():
    import re

    from core.mind import self_loop as SL

    p = SL.sabit_istem()
    check("(merak, şaşkınlık" not in p and "espri, tahmin" not in p, "no canned attitude/mood list")
    check(not re.search(r"(en fazla|en çok|maks)\s*\d+|\d+\s*(kelime|cümle)", p), "no numeric length cap")
    check('"his"' in p and "{hisler}" not in p, "the feeling contract is in her instructions")
    check(all(ad in p for ad in WR.his_adlari()), "feeling names come from duygu.sahne (single source)")


# ---------------------------------------------------------------- D15 privacy
def test_karsilasma_d15():
    """D15: only a surely recognised media title enters the feeling's reason; a work / mail window title never."""
    _fresh_mood()
    for pencere in ("Q3 bütçe raporu.docx - Word", "Gelen Kutusu (12) - eray@posta.com - Outlook",
                    "main.py - Jarvis - Visual Studio Code"):
        scenes = _feel('{"karar":"hic","neden":"x","his":{"ad":"heyecan","siddet":0.8}}', media=pencere)
        check(scenes and scenes[0][2] == "", f"non-media window title never enters the mood reason: {scenes}")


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
