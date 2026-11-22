"""Y2 T1 — Eray looks into Lucy's own space: `AffectEvent("kurcalama")`, `mood.apply_kurcalama`, the confession path
(Understanding tutum `kurcalama`) and its feed into speech / memory.

- Proportionate: diary > unfinished work > archive; a closer bond feels it more; saturating, never above 1.
- Grievance + memory only for the diary and an unfinished work ("sürpriz bozuldu"); archive / finished work: none.
- A noticed look feeds `seslenme` (she may say something); a confession does not (she is already answering).
- One act counted once: confessing a look she already noticed opens nothing new, honesty softens it.
- Confession strength x Understanding confidence; Eray's words never reach the cause; `signals_to_hits` ignores it.
- Apology in the same words repairs this act. `_compute` drift is untouched (separate stream).
No network, temp stores only (mood/rapport/life/will files, hatiralar faked), seconds.
"""
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="kurcalama_affect_test_"))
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

from soul import affect  # noqa: E402
from soul.affect import AffectEvent, appraise  # noqa: E402

if TMP.resolve() not in Path(mood.MOOD_PATH).resolve().parents:
    raise SystemExit(f"ABORT: mood store not under temp dir: {mood.MOOD_PATH}")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Sinks:
    """Fakes for the two outside-the-lock consumers: memory (`hatiralar.add`) and the initiative feed."""

    def __init__(self):
        self.mem, self.feed = [], []
        self.ini = types.ModuleType("core.mind.initiative")
        self.ini.feed_event = lambda ch, kind, scale=1.0, reason="": self.feed.append((ch, kind, scale, reason)) or 1.0

    def __enter__(self):
        self._saved = sys.modules.get("core.mind.initiative")
        sys.modules["core.mind.initiative"] = self.ini
        self._p = patch("memory.hatiralar.add", lambda *a, **k: self.mem.append(a) or "x")
        self._p.start()
        return self

    def __exit__(self, *exc):
        self._p.stop()
        if self._saved is None:
            sys.modules.pop("core.mind.initiative", None)
        else:
            sys.modules["core.mind.initiative"] = self._saved
        return False


def _fresh(affinity=None):
    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="mood_", dir=TMP)) / "mood.json"
    mood.reset()
    if affinity is not None:
        with mood._LOCK:
            d = mood._load()
            d["affinity"] = affinity
            mood._save(d)


def _axes():
    return dict(mood._load()["axes"])


def _upset(before, after):
    return sum(after[k] - before[k] for k in ("anger", "hurt", "flustered"))


def _kurc(grievs):
    return [g for g in grievs if g.get("kind") == "kurcalama"]


def _look(sub, s=1.0, title=""):
    return appraise(AffectEvent("kurcalama", sub=sub, intensity=s, text=title))


def _tutum(konu="gunluk", siddet=0.8):
    return [{"tur": "kurcalama", "siddet": siddet, "konu": konu}]


def test_ordering():
    deltas = {}
    for sub in ("gunluk", "eser_bitmedi", "arsiv"):
        _fresh()
        with _Sinks():
            b = _axes()
            _look(sub)
            deltas[sub] = _upset(b, _axes())
    check(deltas["gunluk"] > deltas["eser_bitmedi"] > deltas["arsiv"] > 0, f"gunluk > eser_bitmedi > arsiv {deltas}")


def test_bond_scaling():
    out = {}
    for aff in (0.15, 0.9):
        _fresh(aff)
        with _Sinks():
            b = _axes()
            _look("gunluk")
            out[aff] = _upset(b, _axes())
    check(out[0.9] > out[0.15] > 0, f"closer bond feels it more {out}")


def test_saturates():
    _fresh(1.0)
    with _Sinks():
        for _ in range(12):
            _look("gunluk")
    ax = _axes()
    check(all(0.0 <= ax[k] <= 1.0 for k in ("anger", "hurt", "flustered", "playful")), f"axes stay in 0..1 {ax}")


def test_grievance_and_memory_only_real_offence():
    for sub, want in (("gunluk", True), ("eser_bitmedi", True), ("eser", False), ("arsiv", False), ("diger", False)):
        _fresh()
        with _Sinks() as sk:
            _look(sub, title="Lucy Günlüğü 2026-11-22" if sub == "gunluk" else "kuş şiiri")
            got = bool(_kurc(mood._load()["grievances"]))
            check(got is want, f"grievance for {sub}: {got}")
            check(bool(sk.mem) is want, f"memory for {sub}: {sk.mem}")
            check(sk.feed and sk.feed[0][:2] == ("seslenme", "kurcalama"), f"noticed look feeds seslenme ({sub})")
    _fresh()
    with _Sinks() as sk:
        _look("eser_bitmedi", title="kuş şiiri")
        rec = mood._load()["appraisals"][-1]
        check(rec["kind"] == "kurcalama" and rec["effect"] == "sürpriz bozuldu", f"surprise spoiled cause {rec}")
        check("«kuş şiiri»" in rec["cause"], "only the item title is quoted")
        check(sk.mem[0][1] == ["kuş şiiri"] and str(sk.mem[0][5]).endswith(":kurcalama"), f"memory shape {sk.mem}")


def test_affect_changed_published():
    from core import bus

    got = []

    def h(**p):
        got.append(p)

    bus.subscribe(bus.AFFECT_CHANGED, h, module="kurcalama_test")
    _fresh()
    with _Sinks():
        _look("gunluk")
    check(any(p.get("kind") == "kurcalama" for p in got), f"AFFECT_CHANGED kind=kurcalama {got}")


def test_confession_after_notice_counts_once():
    _fresh()
    with _Sinks() as sk:
        _look("gunluk", title="Lucy Günlüğü 2026-11-22")
        g0 = _kurc(mood._load()["grievances"])
        sev0, rep0 = float(g0[0]["severity"]), float(g0[0]["repaired"])
        hurt0 = _axes()["hurt"]
        affect.confessed(_tutum("gunluk"), 1.0)
        g1 = _kurc(mood._load()["grievances"])
        check(len(g1) == 1 and float(g1[0]["severity"]) == sev0, f"no new / deeper grievance {g1}")
        check(float(g1[0]["repaired"]) > rep0, "his honesty repairs part of it")
        check(_axes()["hurt"] < hurt0, "honesty softens hurt")
        check(len(sk.mem) == 1, f"one memory for one act {sk.mem}")
        check(len(sk.feed) == 1, "a confession does not feed seslenme")
        check(mood._load()["appraisals"][-1]["effect"] == "dürüstlüğü içini biraz yumuşattı", "honesty cause")
        b = _axes()
        affect.confessed(_tutum("gunluk"), 1.0)   # said again: same act, already known
        check(_axes() == b and len(sk.mem) == 1, "a repeated confession changes nothing")


def test_confession_alone():
    _fresh()
    with _Sinks() as sk:
        b = _axes()
        affect.confessed(_tutum("gunluk"), 1.0)
        check(_upset(b, _axes()) > 0 and _kurc(mood._load()["grievances"]), "unnoticed confession is a new act")
        check(len(sk.mem) == 1 and "kendisi söyledi" in sk.mem[0][0], f"remembered as told {sk.mem}")
        check(not sk.feed, "no speech feed: she is already answering")
    lo, hi = {}, {}
    for g, store in ((0.2, lo), (1.0, hi)):
        _fresh()
        with _Sinks():
            b = _axes()
            affect.confessed(_tutum("arsiv"), g)
            store["d"] = _upset(b, _axes())
    check(hi["d"] > lo["d"] > 0, f"strength x Understanding confidence {lo} {hi}")
    _fresh()
    with _Sinks():
        b = _axes()
        check(affect.confessed([{"tur": "sevgi", "siddet": 0.8}], 1.0) is None, "no kurcalama tutum -> nothing")
        affect.confessed([{"tur": "kurcalama", "siddet": 0.6}], 1.0)   # no konu -> diger
        check(mood._load()["appraisals"][-1]["cause"].startswith("Eray kendi alanındaki"), "missing konu -> diger")


def test_utterance_branch_and_privacy():
    _fresh()
    with _Sinks():
        appraise(AffectEvent(kind="utterance", text="günlüğünü okudum, gizli45 sırrını gördüm",
                             meta={"tutum": _tutum("gunluk"), "ton": None, "guven": 0.9}))
        data = mood._load()
        check(_kurc(data["grievances"]), "utterance tutum kurcalama reaches the handler")
        check(not any("gizli45" in str(a.get("cause")) for a in data["appraisals"]), "Eray's words never in a cause")
        check(not any("gizli45" in str(g.get("cause")) for g in data["grievances"]), "nor in the ledger")
    _fresh()
    with _Sinks():
        appraise(AffectEvent(kind="utterance", text="günlüğünü okudum, özür dilerim",
                             meta={"tutum": _tutum("gunluk") + [{"tur": "ozur", "siddet": 0.9}], "guven": 1.0}))
        g = _kurc(mood._load()["grievances"])
        check(g and float(g[0]["repaired"]) > 0, f"apology in the same words repairs this act {g}")
    hits = mood.signals_to_hits(_tutum("gunluk", 1.0))
    check(hits["insult"] == 0 and hits["ai_label"] == 0 and hits["apology"] == 0, "signals_to_hits ignores it")


def test_bad_input():
    _fresh()
    with _Sinks() as sk:
        b = _axes()
        for s in (0.0, float("nan"), -1.0, "x"):
            _look("gunluk", s)
        check(_axes() == b and not sk.mem and not sk.feed, "zero / bad strength -> nothing")
        _look("bilinmeyen", 1.0)
        check(mood._load()["appraisals"][-1]["cause"].startswith("Eray kendi alanındaki"), "unknown sub -> diger")
        check(not _kurc(mood._load()["grievances"]), "diger opens no grievance")


def test_params_stream():
    from core.mind import urges

    p = urges.params()
    rows = p["duygu"]["kurcalama"]
    check(set(rows) == {"gunluk", "eser_bitmedi", "eser", "arsiv", "diger"}, f"persona rows {sorted(rows)}")
    check(0.0 <= p["duygu"]["kurcalama_durustluk"] <= 1.0 and p["besleme"]["kurcalama"] > 0, "honesty + feed")
    check(rows["arsiv"]["kirginlik"] == 0.0 and rows["eser"]["hatira"] == 0.0, "no grievance/memory shares there")
    raw = {"gunluk_kayma": 0.15, "besleme": {"hareket_davet": 2.5}}
    ekli = {**raw, "duygu": {"kurcalama": {"gunluk": {"anger": 0.9}}, "kurcalama_durustluk": 0.9},
            "besleme": {"hareket_davet": 2.5, "kurcalama": 7.0}}
    a, b = urges._compute(raw, "2026-11-22"), urges._compute(ekli, "2026-11-22")
    a["besleme"].pop("kurcalama", None)
    b["besleme"].pop("kurcalama", None)
    check(a == b, "kurcalama keys do not touch the _compute drift sequence")


def main():
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    mood.flush()
    print(f"kurcalama_affect_test OK ({PASS} checks)")


if __name__ == "__main__":
    main()
