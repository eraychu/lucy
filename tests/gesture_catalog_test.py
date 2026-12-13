"""Body knowledge: the catalogue of what each clip really shows (core/mind/gesture_catalog, tools/gesture_catalog).

No network, no browser: catalogue files are written to a temp dir against the real pack hashes; the vision / render
steps of the tool are not run (their pure parts are). Unknown = not used spontaneously; explicit requests still play.
"""
import json
import os
import random
import struct
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core.mind import gesture as G  # noqa: E402
from core.mind import gesture_catalog as C  # noqa: E402
from tests.fixtures import gesture_catalog_fixture as GCF  # noqa: E402

PASS = 0
T0 = 2_000_000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _entry(clip_hash, fit=None, **kw):
    e = {"hash": clip_hash, "duration": 2.0, "file": "x.vrma", "does": "yerinde durup başını eğer.",
         "short": "başını eğer", "you_did": "başını eğdin", "quiet_desk": True, "kind": "jest", "intensity": "düşük",
         "feelings": ["utangaç"], "names": {}, "fit": fit or {"shy": 1.0}}
    e.update(kw)
    return e


def _write_catalog(tmp, actions, clips, schema=C.SCHEMA):
    p = Path(tmp) / "gesture_catalog.json"
    p.write_text(json.dumps({"schema": schema, "actions": actions, "clips": clips}), encoding="utf-8")
    return p


def loader_missing_and_stale():
    GCF.uninstall()
    hashes = C.pack_clip_hashes()
    fmap = C.frontend_map()
    check(len(hashes) > 50 and fmap.get("bashful") in hashes, "real pack + avatar tables readable")
    clip = fmap["bashful"]
    with tempfile.TemporaryDirectory() as tmp:
        # Missing file: nothing known, nothing spontaneous, nothing crashes.
        with patch.object(C, "CATALOG_PATH", Path(tmp) / "nope.json"):
            C._cache.clear()
            check(C.current() == {} and C.spontaneous_pool() == [] and C.candidates("shy") == [], "missing file: empty")
            G.reset_for_tests("miss")
            check(G._pick_light("shy", rng=random.Random(1)) is None, "missing file: no light gesture of a feeling")
            from core.mind import initiative
            with patch.object(initiative, "allows_gesture", lambda now=None: (True, "")), \
                    patch.object(initiative, "feed_event", lambda *a, **k: None), \
                    patch.object(initiative, "note_gestured", lambda *a, **k: None):
                check(G.choose("nod", "happy", "", now=T0)[0] is None, "missing file: a suggestion plays nothing")
            check(G.recent_body_line(T0) == "", "missing file: no body line")
        # Current entry.
        p = _write_catalog(tmp, {"bashful": clip}, {clip: _entry(hashes[clip])})
        with patch.object(C, "CATALOG_PATH", p):
            C._cache.clear()
            check(list(C.current()) == ["bashful"] and C.known("bashful"), "matching hash: known")
            check(C.fit("bashful", "shy") == 1.0 and C.fit("bashful", "angry") == 0.0, "fit per emotion")
        # Stale hash (clip replaced / edited).
        p = _write_catalog(tmp, {"bashful": clip}, {clip: _entry("0" * 16)})
        with patch.object(C, "CATALOG_PATH", p):
            C._cache.clear()
            check(C.current() == {} and C.stale() == ["bashful"], "stale hash: excluded and reported")
            check(C.spontaneous_pool() == [], "stale: not spontaneous")
        # Remapped id: the avatar now plays another clip for this id.
        other = fmap["nod"]
        p = _write_catalog(tmp, {"bashful": other}, {other: _entry(hashes[other])})
        with patch.object(C, "CATALOG_PATH", p):
            C._cache.clear()
            check(C.current() == {}, "id remapped to another clip: excluded")
        # Old schema.
        p = _write_catalog(tmp, {"bashful": clip}, {clip: _entry(hashes[clip])}, schema=1)
        with patch.object(C, "CATALOG_PATH", p):
            C._cache.clear()
            check(C.current() == {}, "other schema: excluded")
        # A clip whose bytes changed in a copy of the pack changes only its own hash.
        raw = bytearray(C.PACK_PATH.read_bytes())
        _m, _v, _f, jl = struct.unpack_from("<IHHI", raw, 0)
        index = json.loads(bytes(raw[12:12 + jl]).decode("utf-8"))
        base = (12 + jl + 3) & ~3
        key = fmap["bashful"]
        bone = sorted(index["clips"][key]["r"])[0]
        raw[base + index["clips"][key]["r"][bone][1]] ^= 0x7F
        pk = Path(tmp) / "mod.pak"
        pk.write_bytes(bytes(raw))
        h2 = C.pack_clip_hashes(pk)
        check(h2[key] != hashes[key] and all(h2[k] == hashes[k] for k in hashes if k != key),
              "editing one clip changes only that clip's hash")
    C._cache.clear()


def selection_from_known_weighted():
    GCF.install({
        "alpha": _entry("h", {"happy": 0.9}), "beta": _entry("h", {"happy": 0.3}),
        "gamma": _entry("h", {"happy": 0.0, "sad": 1.0}),
        "loud": _entry("h", {"happy": 1.0}, quiet_desk=False),
        "flip": _entry("h", {"happy": 1.0}, kind="abartili", quiet_desk=False),
        "chair": _entry("h", {"happy": 1.0}, kind="durus", quiet_desk=False),
    })
    G.reset_for_tests("sel")
    c = Counter(G._pick_light("happy", rng=random.Random(i), now=T0) for i in range(600))
    check(set(c) == {"alpha", "beta"}, f"only quiet small known clips that suit the feeling: {set(c)}")
    check(c["alpha"] > 2 * c["beta"], f"weighted by suitability: {c}")
    check("gamma" not in c and "mystery" not in c, "a clip that does not suit / is unknown is never picked")
    # Motion memory still weighs the pick: alpha just performed pulls less.
    G.note_played("alpha", T0)
    c2 = Counter(G._pick_light("happy", rng=random.Random(i), now=T0 + 1) for i in range(600))
    check(c2["alpha"] < c["alpha"], f"motion memory lowers the pull of the clip just performed: {c2} vs {c}")
    check(G._pick_light("happy", exclude="alpha", rng=random.Random(3), now=T0) == "beta", "exclude respected")
    # Nothing suits the feeling -> the neutral fallback; nothing at all -> none (no mismatched gesture).
    check(C.candidates("angry") == [], "no clip suits angry and none suits neutral: no gesture")
    # A suggestion that is not in the catalogue plays NOTHING (never swapped for another clip) and leaves a fact.
    G.reset_for_tests("sel2")
    with patch.object(G, "_mood_emotion", lambda: "happy"):
        outs = set()
        for i in range(60):
            from core.mind import initiative
            with patch.object(initiative, "allows_gesture", lambda now=None: (True, "")), \
                    patch.object(initiative, "feed_event", lambda *a, **k: None), \
                    patch.object(initiative, "note_gestured", lambda *a, **k: None):
                g, _why = G.choose("mystery_clip", "happy", "", now=T0 + 500 * i, rng=random.Random(i))
                outs.add(g)
                g2, _ = G.choose("chair", "happy", "", now=T0 + 500 * i + 250, rng=random.Random(i))
                outs.add(g2)
    check(outs == {None}, f"unknown / posture suggestions play nothing, never a substitute: {outs}")
    from core.mind import action_ledger
    check({f["id"] for f in action_ledger.recent_failures(60)} >= {"mystery_clip", "chair"}, "each refusal left a fact")
    check(G.react("diretme") is None, "event feeling nothing suits (angry): no gesture")


def explicit_request_unknown_plays():
    GCF.install({"alpha": _entry("h", {"happy": 0.9})})
    G.reset_for_tests("req")
    g, why = G.choose("mystery_clip", "sad", "", requested=frozenset({"mystery_clip"}), now=T0)
    check(g == "mystery_clip" and why == G.WHY_REQUESTED, f"Eray asks for a clip by name: it plays: {g} {why}")
    check(not C.known("mystery_clip"), "...though the body does not know it")


def llm_list_and_parse():
    from core import brain_context as BC
    from core import lucy_presence as LP

    GCF.install({
        "relieved_sigh": GCF.CATALOG["relieved_sigh"], "nod": GCF.CATALOG["nod"], "flip_back": GCF.CATALOG["flip_back"],
        "sit": GCF.CATALOG["sit"],
    })
    t = BC.directive_instruction()
    check("nod = başını iki kez aşağı yukarı sallar" in t, "offered as 'id = what the body does'")
    check("relieved_sigh = omuzlarını bırakıp derin nefes verir" in t and "flip_back = geriye takla atar" in t,
          "all known kinds described")
    check("bashful =" not in t and "dance =" not in t and "bashful" not in t,
          "clips the body does not know are not offered as her own (no description); the hand's names for what Eray asks are a separate line")
    check("Eray'ın isteyebileceği" in t and "dance" in t.split("Eray'ın isteyebileceği", 1)[1].split(".", 1)[0],
          "a move Eray can ask for stays nameable by her tag (the one hand vocabulary, `schema.BEDEN_EYLEMLERI`)")
    check("[anim: <jest>, ifade: <duygu>]" in t and "Duygular:" in t, "tag syntax and emotions kept")
    _clean, action, _emo = LP.parse_directives("Hmm. [anim: relieved_sigh, ifade: sakin]")
    check(action == "relieved_sigh", f"an offered id resolves even without an old alias: {action}")
    _clean, action, _emo = LP.parse_directives("[anim: bashful]")
    check(action == "bashful", "old aliases keep working")
    GCF.install({})
    t0 = BC.directive_instruction()
    check("tanımıyorsun" in t0 and "nod =" not in t0 and "Duygular:" in t0, "no catalogue: no gestures offered")
    src = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("protect=(_screen,"  in src and "parts.append(directive_instruction())" in src, "directive in the stable prefix, screen line protected")


def recent_body_in_her_words():
    GCF.install(GCF.CATALOG)
    G.reset_for_tests("rb")
    check(G.recent_body_line(T0) == "", "nothing done yet: no line")
    G.note_played("look_away", T0)
    line = G.recent_body_line(T0 + 5)
    check("başını yana çevirdin" in line and line.startswith("- Bedenin az önce"), f"her own words: {line}")
    G.note_played("nod", T0 + 20)
    line = G.recent_body_line(T0 + 25)
    check(line.index("başını yana çevirdin") < line.index("başını sallayarak onayladın"), f"chronological: {line}")
    check(G.recent_body_line(T0 + 5000) == "", "fades: nothing after a long rest")
    G.reset_for_tests("rb2")
    G.note_played("mystery_clip", T0)
    check(G.recent_body_line(T0 + 1) == "", "a clip the catalogue does not know is not described")
    src = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("gesture.recent_body_line()" in src, "enters the consciousness block")


def tool_pure_parts():
    from tools import gesture_catalog as T

    ent = T._clean({
        "does": "Başını yana çevirir.", "short": "başını çevirir", "you_did": "başını çevirdin", "quiet_desk": "Evet",
        "feelings": ["utangaç", "çekingen", "x", "y"], "intensity": "Düşük", "kind": "jest (yerinde)",
        "names": {"bashful": {"match": "uymuyor", "why": "kıpırtı yok"}},
        "emotion_fit": {"shy": 1.7, "happy": "x", "angry": -1}}, ["bashful", "nod"])
    check(ent["quiet_desk"] is True and ent["kind"] == "jest" and ent["intensity"] == "düşük", "normalised")
    check(ent["fit"]["shy"] == 1.0 and ent["fit"]["happy"] == 0.0 and ent["fit"]["angry"] == 0.0
          and set(ent["fit"]) == set(C.EMOTIONS), "fit clamped, every runtime emotion label present")
    check(ent["names"]["bashful"]["match"] == "uymuyor" and ent["names"]["nod"]["match"] == "uyuyor"
          and len(ent["feelings"]) == 3, "names and feelings")
    check(T._clean({"does": ""}, []) is None and T._parse_json("no json") is None, "unusable answers rejected")
    check(T._clean({"does": "x", "kind": "abartılı (takla)"}, [])["kind"] == "abartili"
          and T._clean({"does": "x", "kind": "duruş (oturma)"}, [])["kind"] == "durus", "kinds")
    check(set(T.EMOTION_MEANING) == set(C.EMOTIONS), "the tool asks about exactly the runtime's emotion labels")
    check((ROOT / "frontend" / "tools" / "clip_render.html").is_file(), "off-screen renderer page exists")
    src = (ROOT / "core" / "mind" / "gesture.py").read_text(encoding="utf-8")
    check("EMOTION_GESTURES" not in src and "STANCE_GESTURES" not in src and "AFFECT_GESTURES" not in src,
          "no clip-name table decides what suits a feeling any more")


def switch_off_list():
    """config/body_off.json "kapali": an id or its clip key drops out of every pick of hers; "suphe" is only a note."""
    GCF.uninstall()
    hashes = C.pack_clip_hashes()
    fmap = C.frontend_map()
    b, n = fmap["bashful"], fmap["nod"]
    with tempfile.TemporaryDirectory() as tmp:
        p = _write_catalog(tmp, {"bashful": b, "nod": n}, {b: _entry(hashes[b]), n: _entry(hashes[n])})
        off = Path(tmp) / "body_off.json"
        with patch.object(C, "CATALOG_PATH", p), patch.object(C, "OFF_PATH", off):
            C._cache.clear()
            check(C.off_list() == {} and sorted(C.current()) == ["bashful", "nod"], "no list: nothing off")
            off.write_text(json.dumps({"kapali": {"bashful": "kayıyor"}, "suphe": {"nod": "?"}}), encoding="utf-8")
            C._cache.clear()
            check(list(C.current()) == ["nod"] and not C.known("bashful"), "an off id is not hers to pick")
            check(C.off_reason("bashful") == "kayıyor" and C.off_reason("nod") == "", "reason; suphe is not honoured")
            check(C.off_clips() == [b], "frontend gets the clip of an off id")
            check([g for g, _d in C.offered()] == ["nod"], "the life loop's jest list leaves it out")
            off.write_text(json.dumps({"kapali": {n: "klip bozuk"}}), encoding="utf-8")
            C._cache.clear()
            check(list(C.current()) == ["bashful"] and C.off_reason("nod") == "klip bozuk", "a clip key switches off "
                  "every id that plays it")
            off.write_text("{bozuk", encoding="utf-8")
            C._cache.clear()
            check(C.off_list() == {} and len(C.current()) == 2, "unreadable list: nothing off, nothing crashes")
    C._cache.clear()
    import jarvis_bridge
    sent = []
    with patch.object(C, "off_reason", lambda g: "kayıyor" if g == "flip_forward" else ""), \
            patch.object(jarvis_bridge, "_send", lambda m: sent.append(m)):
        jarvis_bridge.send_action("flip_forward", {}, source="rule")
        jarvis_bridge.send_action("flip_forward", {}, source="auto")
        check(sent == [], "the brain's and her own pick of an off move is skipped")
        jarvis_bridge.send_action("flip_forward", {}, source="user")
        check([m.get("id") for m in sent] == ["flip_forward"], "Eray's own command still plays it")


def own_move_without_fit_gets_a_sensible_one():
    """A kept own move whose script gave no `meaning.fit` is offered with a fit read from its `feelings` (labels or her
    Turkish words), else a modest neutral one: it must not be a clip that suits no feeling at all."""
    from core.mind import own_moves

    def clip(cid, meaning, author="lucy"):
        return {"id": cid, "rev": 1, "author": author, "layer": "upper", "duration_s": 1.0,
                "meaning": {"does": "x yapar", "short": "x", "you_did": "x yaptın", "quiet_desk": True, **meaning}}

    clips = {
        "own_a": clip("own_a", {"feelings": ["mutlu"], "fit": {}}),               # Turkish word -> happy
        "own_b": clip("own_b", {"feelings": ["shy", "relaxed"]}),                 # runtime labels
        "own_c": clip("own_c", {}),                                               # nothing said at all
        "own_d": clip("own_d", {"fit": {"sad": 0.9}, "feelings": ["happy"]}),     # her own fit is kept as written
        "own_e": clip("own_e", {"feelings": ["happy"]}, author="import"),         # external content: never picked on a feeling
    }
    with patch.object(own_moves, "list", lambda: [{"id": k, "kept": True} for k in clips]), \
            patch.object(own_moves, "get", lambda cid, rev=None: clips.get(cid)):
        out = C._build_own()
    check(out["own_a"]["fit"].get("happy", 0) >= 0.5, f"Turkish feeling word -> a fit for that label: {out['own_a']['fit']}")
    check(all(out["own_b"]["fit"].get(f, 0) >= 0.5 for f in ("shy", "relaxed")), f"labels -> fit: {out['own_b']['fit']}")
    check(0.0 < out["own_c"]["fit"].get("neutral", 0) < 1.0 and set(out["own_c"]["fit"]) == {"neutral"},
          f"nothing said -> a modest neutral fit only: {out['own_c']['fit']}")
    check(out["own_d"]["fit"] == {"sad": 0.9}, f"her own fit is never overwritten: {out['own_d']['fit']}")
    check(out["own_e"]["fit"] == {}, "an import stays without a feeling fit")
    C.install_for_tests({k: v for k, v in out.items() if k != "own_e"})
    check("own_c" in [g for g, _w in C.candidates("neutral")], "the move with the neutral fit can join the pool")
    GCF.uninstall()


def real_catalogue_posture_kinds():
    """The shipped catalogue: kind "durus" marks only an action that really changes her base posture or place
    (sit / lie / stand / walk / run / sulk). A one-shot gesture that returns to the same posture (the `bow` clip starts
    and ends in place) is a gesture, so a `[anim: bow]` reply tag goes through the ordinary gesture path."""
    from core.mind import gesture as G

    GCF.uninstall()
    C._cache.clear()
    raw = C.raw_catalog()
    ids = sorted((raw.get("actions") or {}))
    check("bow" in ids and C.known("bow"), "bow is a catalogued, current action")
    check(C.kind("bow") in ("jest", "abartili"), f"bow is a gesture, not a posture/travel move: {C.kind('bow')}")
    check(not G._is_body("bow") and G._is_dramatic("bow"), "bow: not a body move, a (dramatic) gesture")
    from core import posture
    check(posture.posture_for_action("bow") is None, "bow leaves her base posture alone (no posture request)")
    posture_kind = [g for g in ids if C.known(g) and C.kind(g) == "durus"]
    wrong = [g for g in posture_kind if not (g in G.BODY or posture.posture_for_action(g))]
    check(not wrong, f"every durus-kind action really changes posture or place: {wrong}")
    check({"sit", "lie_down", "stand_to_sit", "sit_to_stand"} <= set(posture_kind),
          f"the real posture moves stay durus (walk / run are switched off in body_off, so not current): {posture_kind}")


def main():
    real_catalogue_posture_kinds()
    own_move_without_fit_gets_a_sensible_one()
    switch_off_list()
    loader_missing_and_stale()
    selection_from_known_weighted()
    explicit_request_unknown_plays()
    llm_list_and_parse()
    recent_body_in_her_words()
    tool_pure_parts()
    GCF.uninstall()
    print(f"GESTURE CATALOG TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
