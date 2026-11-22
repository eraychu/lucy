"""core/mind/own_fiils.py (Y2 T4): own-space verbs `yaz` / `uret` / `duzenle`.

- G-SEC off (decision `ozerklik` False) -> no yaz/uret/duzenle options; `alan.v1` off -> none either.
- G-SEC on + present -> yaz option (needs today's material) and el rows raise a desire carrying `kaynak` alan:* and the
  own-space target; no `autonomy.start`.
- `autonomy.start` of an own-space work presets the mission folder inside `Lucy Eserleri` (critic YÜKSEK 1): status
  `bitmedi`, OZERK_IS `bitti` + verified phase -> `bitti`, failed -> stays `bitmedi`; a non-own work passes no
  workspace (old engine signature still works); no own space -> no start.
- Diary: one `gunluk` call, file appended, `[YOK]` / failure / no material -> no file, no call; prompt has no screen
  title; the activity closes on evidence.
- `hatiralar.since`: created >= t0 only, oldest first, read-only.
Offline: temp dirs, temp DB, fake engine, patched model; the real %LOCALAPPDATA%\\Lucy is never touched.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="own_fiils_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)
for _k, _v in {"JARVIS_LIFE_FILE": "life.json", "JARVIS_WILL_FILE": "will.json", "JARVIS_RAPPORT_FILE": "rapport.json",
               "JARVIS_COMMITMENTS_FILE": "commitments.json", "JARVIS_ABSENCE_FILE": "absence.json",
               "JARVIS_ACTIVITY_FILE": "activity.json", "JARVIS_LUCY_STATE_FILE": "lucy_state.json",
               "JARVIS_MISSIONS_DIR": "missions", "JARVIS_DB_PATH": "t.db",
               "JARVIS_LUCY_ALAN_DIR": "alan", "JARVIS_LUCY_ALAN_INDEX": "idx/lucy_alan_index.json"}.items():
    os.environ[_k] = str(TMP / _v)
(TMP / "alan").mkdir()
os.environ.pop("JARVIS_OZERKLIK_ENABLED", None)   # G-SEC default (off); turned on only inside `gsec()`
os.environ.pop("JARVIS_ALAN_V1", None)

from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

from core import own_space  # noqa: E402
from core.mind import advertisers as AD  # noqa: E402
from core.mind import arbiter as A  # noqa: E402
from core.mind import autonomy, commitments, initiative as I, life, own_fiils as OF, will  # noqa: E402
from core.redline import paths  # noqa: E402

commitments.reset_for_tests(str(TMP / "commitments.json"))
REAL_LUCY = str(paths.real_roots()["lucy_alani"])
REAL_EXISTED = os.path.exists(REAL_LUCY)
PASS = 0
T0 = time.time()


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _guard():
    tmp = TMP.resolve()
    for name, p in (("life", life.STORE), ("will", will.STORE), ("mood", _mood.MOOD_PATH),
                    ("commitments", commitments.STORE), ("alan", own_space.root()), ("index", own_space.index_path())):
        if p is None or tmp not in Path(p).resolve().parents:
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


_guard()


class gsec:
    """G-SEC on for this block only (process env; defaults stay off)."""
    KEYS = {"JARVIS_OZERKLIK_ENABLED": "1", "JARVIS_TASK_ENGINE_ENABLED": "1", "JARVIS_KIRMIZI_CIZGI_V1": "1"}

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        os.environ.update(self.KEYS)

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class FakeEngine:
    def __init__(self, accepts_workspace=True):
        self.started: list = []
        self.missions: dict = {}
        self.accepts = accepts_workspace

    def start(self, goal, task_id="", background=True, yetki=None, **kw):
        if kw and not self.accepts:
            raise TypeError("unexpected kwargs")
        mid = f"F{len(self.started) + 1}"
        m = SimpleNamespace(id=mid, goal=goal, phase="yürütülüyor", active=True, workspace=kw.get("workspace", ""),
                            evidence=[], summary="", failure_reason="", bekleyen_onaylar=[], updated=time.time())
        self.started.append({"goal": goal, "kw": dict(kw)})
        self.missions[mid] = m
        return m

    def get(self, mid):
        return self.missions.get(mid)

    def cancel(self, mid):
        return True


def _fresh():
    import shutil

    from core import presence

    AD.reset_for_tests()
    A.reset_for_tests()
    with A._LOCK:
        A._S.reklamcilar.clear()
    AD.install()
    OF.reset_for_tests()
    OF.install()
    life.reset_for_tests(str(TMP / "life.json"))
    will.reset_for_tests(str(TMP / "will.json"))
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    autonomy.reset_for_tests()
    presence.reset_for_tests()
    r = TMP / "alan"
    shutil.rmtree(r, ignore_errors=True)
    r.mkdir()
    own_space.index_path().unlink(missing_ok=True)
    own_space._reset_for_tests()
    _guard()


def _durum(**kw):
    base = dict(now=T0, kaynak="tick", olgun=frozenset(), olaylar=("sikilma",), ctx=I.Context(idle_sec=30.0), duzey={},
                alicilik={}, beden_alicilik=0.8, zemin={"holder": "bos"}, varlik="present", duygu={"playful": 0.0},
                sikilma=0.6, enerji=0.7, yorgunluk=0.0, eray_etkinlik="diğer", eray_tonu="", simdiki=None,
                yasam=life.view("diğer", now=T0), amaclar=(), ozerklik=False, gorev_motoru=False,
                bos_monitor=False, ses_caliyor=False)
    base.update(kw)
    return A.Durum(**base)


def _katalog_fiili(d):
    """{option name: verb} for catalog options whose verb is an own-space verb."""
    fiil = {f"hobi:{e.anahtar}": e.fiil for e in d.yasam.etkinlikler}
    return {s.ad: fiil.get(s.ad) for s in AD._reklam_katalog(d) if fiil.get(s.ad) in (OF.YAZ, OF.URET, OF.DUZENLE)}


MALZEME = {"anilar": ["Eray'la birlikte bir şarkı dinledik"], "kararlar": ["imleci kovalamak (sıkılmıştın)"], "ruh": "neşeli"}


def _resp(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


# ---------------------------------------------------------------- tests
def test_registered_and_model_policy():
    _fresh()
    f = AD.fiiller()
    check(all(k in f for k in (OF.YAZ, OF.URET, OF.DUZENLE)), "three own verbs registered")
    check(f[OF.YAZ].tur == "ic" and f[OF.URET].tur == "el" and f[OF.DUZENLE].tur == "el", "verb kinds (D5)")
    from core import model_policy

    ch = model_policy.chain_for("gunluk")
    check(ch[0] == ("anthropic", model_policy.CLAUDE_SONNET) and len(ch) >= 2, f"gunluk chain Sonnet + fallbacks {ch}")
    check(model_policy.anthropic_profile("gunluk").get("model") == model_policy.CLAUDE_SONNET, "gunluk profile Sonnet")


def test_gsec_off_no_options():
    _fresh()
    check(not autonomy.enabled(), "G-SEC default off")
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)):
        d = _durum()
        check(_katalog_fiili(d) == {}, f"G-SEC off -> no own-verb options {_katalog_fiili(d)}")
        d2 = _durum(varlik="away")
        check(_katalog_fiili(d2) == {}, "G-SEC off + away -> none")
        names_off = sorted(s.ad for fn in AD._REKLAMCILAR.values() for s in fn(_durum()))
        AD.reset_for_tests()
        AD.install()   # without own verbs
        names_base = sorted(s.ad for fn in AD._REKLAMCILAR.values() for s in fn(_durum()))
        check(names_off == names_base, "G-SEC off: option set identical to the set without own verbs")


def test_gsec_on_present():
    _fresh()
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)):
        d = _durum(ozerklik=True, gorev_motoru=True)
        opts = _katalog_fiili(d)
        check(OF.YAZ in opts.values(), f"G-SEC on + present -> yaz option {opts}")
        check(OF.URET in opts.values() and OF.DUZENLE in opts.values(), "el rows offered (desire path)")
        check(OF.YAZ not in _katalog_fiili(_durum(ozerklik=True, gorev_motoru=True, olaylar=())).values(),
              "no HATIRLA event -> no yaz")
        with patch.dict(os.environ, {"JARVIS_ALAN_V1": "0"}):
            check(_katalog_fiili(d) == {}, "alan.v1 off -> none")
    with patch.object(OF, "malzeme", lambda now=None: {"anilar": [], "kararlar": [], "ruh": "neşeli"}):
        check(OF.YAZ not in _katalog_fiili(_durum(ozerklik=True, gorev_motoru=True)).values(), "no material -> no yaz")
    # an el row raises a desire with the own-space target; nothing starts
    starts = []
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), \
            patch.object(autonomy, "start", lambda *a, **k: starts.append(a) or None):
        d = _durum(ozerklik=True, gorev_motoru=True)
        uret = next(s for s in AD._reklam_katalog(d) if _katalog_fiili(d).get(s.ad) == OF.URET)
        out = uret.yap(A.Secim(id="t", secenek=uret, skor=0.8, neden_tr="", ikinci="", ikinci_engel="",
                               olgun=frozenset(), olaylar=(), kaynak="tick", at=T0))
        check(out.durum == "yapildi", f"el row -> desire {out}")
        rec = next(r for r in will.work_view(T0) if OF.KAYNAK_ESER == r.get("kaynak"))
        check(own_space.ESERLER in rec["is_tanimi"], f"work description names the works folder: {rec['is_tanimi']}")
        check(not starts, "present: no autonomy.start")


def test_autonomy_presets_workspace():
    _fresh()
    eng = FakeEngine()
    autonomy.set_engine(eng)
    with gsec(), patch.object(autonomy, "_varlik", lambda: "away"), patch.object(autonomy, "_acil_durdurma", lambda: False):
        d = will.desire("bir şey üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="bir şey üretmek" + OF._eser_eki(None))
        mid = autonomy.start({"id": d["id"]})
        check(bool(mid), "own work started while away")
        ws = eng.started[-1]["kw"].get("workspace", "")
        w = own_space.works_dir()
        check(ws and Path(ws).parent == w and Path(ws).name.startswith(own_space.ESER_ONEKI),
              f"mission folder preset inside Lucy Eserleri: {ws}")
        ad = Path(ws).name
        check(own_space.index()["eserler"][ad]["durum"] == "bitmedi", "new work is bitmedi")
        OF._on_ozerk_is(durum="basladi", gorev=mid)
        check(own_space.index()["eserler"][ad]["gorev"] == mid, "basladi -> mission id recorded")
        eng.missions[mid].phase = "tamamlandı"
        OF._on_ozerk_is(durum="bitti", gorev=mid)
        check(own_space.index()["eserler"][ad]["durum"] == "bitti", "verified end -> bitti")
        # a failed work stays bitmedi
        d2 = will.desire("başka bir eser üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="başka bir eser")
        mid2 = autonomy.start({"id": d2["id"]})
        ad2 = Path(eng.started[-1]["kw"]["workspace"]).name
        check(ad2 != ad, "second work gets its own folder")
        eng.missions[mid2].phase = "başarısız"
        OF._on_ozerk_is(durum="bitti", gorev=mid2)
        check(own_space.index()["eserler"][ad2]["durum"] == "bitmedi", "failed -> stays bitmedi")
        # archive work: the archive folder itself
        d3 = will.desire("arşivini düzenlemek", 0.9, kaynak=OF.KAYNAK_ARSIV, is_tanimi="arşiv" + OF._arsiv_eki(None))
        autonomy.start({"id": d3["id"]})
        check(Path(eng.started[-1]["kw"]["workspace"]) == own_space.archive_dir(), "archive work -> Lucy Arşivi")
        # a non-own work passes no workspace (old engine signature)
        old = FakeEngine(accepts_workspace=False)
        autonomy.set_engine(old)
        d4 = will.desire("yılan oyunu yazmak", 0.9, kaynak="ic_ses", is_tanimi="yılan oyunu")
        check(bool(autonomy.start({"id": d4["id"]})) and old.started[-1]["kw"] == {}, "non-own work: no workspace kw")
        # no own space -> no start, no engine call
        autonomy.set_engine(eng)
        n = len(eng.started)
        d5 = will.desire("bir şiir üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="şiir")
        with patch.object(own_space, "root", lambda: None):
            check(autonomy.start({"id": d5["id"]}) is None and len(eng.started) == n, "no own space -> not started")
        # the desire closed at the start (race): mission cancelled and its empty folder goes too
        d6 = will.desire("bir masal üretmek", 0.9, kaynak=OF.KAYNAK_ESER, is_tanimi="masal")
        with patch.object(will, "note_started", lambda *a, **k: False):
            check(autonomy.start({"id": d6["id"]}) is None, "race -> not started")
        ws6 = eng.started[-1]["kw"].get("workspace", "")
        check(bool(ws6) and not os.path.exists(ws6), "race -> empty own-space folder removed")
    check(not autonomy.enabled(), "G-SEC back off")
    autonomy.set_engine(None)


def test_discard_only_empty():
    _fresh()
    with gsec():
        ws = OF.mission_workspace(OF.KAYNAK_ESER, "deneme", now=T0)
        check(bool(ws) and os.path.isdir(ws), "folder made")
        (Path(ws) / "siir.md").write_text("x", encoding="utf-8")
        OF.discard_workspace(ws)
        check(os.path.isdir(ws), "non-empty folder kept")
        ws2 = OF.mission_workspace(OF.KAYNAK_ESER, "deneme", now=T0)
        check(ws2 != ws, "collision -> suffixed name")
        OF.discard_workspace(ws2)
        check(not os.path.exists(ws2), "empty unused folder removed")
        OF.discard_workspace(str(own_space.archive_dir(create=True)))
        check(own_space.archive_dir().is_dir(), "archive folder never removed")
    check(OF.mission_workspace("yasam", "x") == "", "non-own kaynak -> no folder")


def test_diary_write():
    _fresh()
    calls = []

    def fake_create(**kw):
        calls.append(kw)
        return _resp("Bugün Eray'la şarkı dinledik, içim ısındı.")

    from core import llm_gateway

    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), patch.object(llm_gateway, "create", fake_create):
        p = OF.write_now(T0)
        check(p is not None and p.is_file(), f"diary file written {p}")
        check("şarkı dinledik" in p.read_text(encoding="utf-8"), "entry text in the file")
        check(len(calls) == 1 and calls[0]["purpose"] == "gunluk", "one gunluk call")
        sistem, kullanici = calls[0]["messages"][0]["content"], calls[0]["messages"][1]["content"]
        check("[YOK]" in sistem and "Eray'la birlikte bir şarkı" not in sistem, "static system prefix, material last")
        check("<dis_veri" in kullanici, "memories inside the data boundary")
        size = p.stat().st_size
        OF.write_now(T0 + 60)
        check(p.stat().st_size > size, "second entry appended (never overwritten)")
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), \
            patch.object(llm_gateway, "create", lambda **kw: _resp("[YOK]")):
        _fresh()
        check(OF.write_now(T0) is None and not list((TMP / "alan").rglob("*.md")), "[YOK] -> no file")

    def boom(**kw):
        raise RuntimeError("provider down")

    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), patch.object(llm_gateway, "create", boom):
        check(OF.write_now(T0) is None and not list((TMP / "alan").rglob("*.md")), "failure -> no file")
    calls.clear()
    with patch.object(OF, "malzeme", lambda now=None: {"anilar": [], "kararlar": [], "ruh": ""}), \
            patch.object(llm_gateway, "create", fake_create):
        check(OF.write_now(T0) is None and not calls, "no material -> no call")
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), patch.object(llm_gateway, "create", fake_create), \
            patch.dict(os.environ, {"JARVIS_ALAN_V1": "0"}):
        check(OF.write_now(T0) is None and not calls, "alan.v1 off -> no call")


def test_material_has_no_screen_text():
    _fresh()
    title = "GIZLI_PENCERE_BASLIGI - Notepad"
    rec = {"id": "r1", "at": T0, "secilen": "hobi:imleci_kovalamak", "tur": "beden", "etkinlik": "imleci_kovalamak",
           "ipucu": "imleci kovalamak", "neden_tr": "sıkılmıştın", "sonuc": "yapildi", "kanitli": True}
    yaz_rec = dict(rec, id="r2", secilen="hobi:gunluk_tutmak", ipucu="günlük tutmak")
    hic = dict(rec, id="r3", tur="hic", ipucu="hiçbir şey yapmamak")
    old = dict(rec, id="r4", at=T0 - 3 * 86400, ipucu="dünkü iş")
    with patch.object(A, "son_kararlar", lambda n=8: [rec, yaz_rec, hic, old]), \
            patch("memory.hatiralar.since", lambda t0, n: [{"id": "m1", "ozet": "bir anı", "at": T0}]):
        m = OF.malzeme(T0)
        check(set(m) == {"anilar", "kararlar", "ruh"}, "material sources: memories, decisions, mood only")
        check(m["kararlar"] == ["imleci kovalamak (sıkılmıştın)"], f"today's real decisions only {m['kararlar']}")
        msgs = OF.build_messages(m, T0)
        check(all(title not in x["content"] for x in msgs), "no window title in the prompt")


def test_yaz_closes_on_evidence():
    _fresh()
    closed = []
    from core import llm_gateway

    sec = SimpleNamespace(id="s1")
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), \
            patch.object(llm_gateway, "create", lambda **kw: _resp("Bir gün daha.")), \
            patch.object(A, "bitti", lambda sid, keyif="kanit", kanit="": closed.append((sid, keyif, kanit))):
        out = OF._yaz_yap(sec)
        check(out.durum == "basladi", "yaz started")
        check(OF._yaz_yap(sec).durum in ("engellendi", "basladi"), "single flight")
        OF.bekle(10)
        check(closed and closed[0][0] == "s1" and "günlüğüne yazdı" in closed[0][2] and closed[0][1] == "kanit",
              f"closed with the file as evidence {closed}")
    closed.clear()
    with patch.object(OF, "malzeme", lambda now=None: dict(MALZEME)), \
            patch.object(llm_gateway, "create", lambda **kw: _resp("[YOK]")), \
            patch.object(A, "bitti", lambda sid, keyif="kanit", kanit="": closed.append((sid, keyif, kanit))):
        OF._yaz_yap(SimpleNamespace(id="s2"))
        OF.bekle(10)
        check(closed and closed[-1][1] is None, "nothing written -> closed without learning")


def test_hatiralar_since():
    from memory import hatiralar

    a = hatiralar.add("eski anı", [], {}, 0.5, "test", "test:eski", now=T0 - 86400)
    b = hatiralar.add("bugünkü anı", [], {}, 0.5, "test", "test:bugun", now=T0)
    check(bool(a) and bool(b), "memories stored in the temp DB")
    got = hatiralar.since(T0 - 10, 10)
    check([g["ozet"] for g in got] == ["bugünkü anı"], f"since: created >= t0 only {got}")
    check(hatiralar.since(T0 - 2 * 86400, 1)[0]["ozet"] == "eski anı", "oldest first, bounded")
    check(hatiralar.since(T0, 0) == [], "n=0 -> empty")


def test_source_audit():
    import re

    src = (ROOT / "core" / "mind" / "own_fiils.py").read_text(encoding="utf-8")
    check(not re.search(r"per_hour|min_gap|cooldown|time\.sleep|ozerklik\.enabled\s*=", src),
          "no behavioural clocks / quotas / flag flips")
    check("core.redline import" not in src.replace("core.redline.icerik import sar", ""), "no red-line import")


def main():
    for fn in (test_registered_and_model_policy, test_gsec_off_no_options, test_gsec_on_present,
               test_autonomy_presets_workspace, test_discard_only_empty, test_diary_write,
               test_material_has_no_screen_text, test_yaz_closes_on_evidence, test_hatiralar_since, test_source_audit):
        fn()
    check(os.path.exists(REAL_LUCY) == REAL_EXISTED, "real %LOCALAPPDATA%\\Lucy untouched")
    print(f"own_fiils_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
