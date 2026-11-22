"""Step 5 task U — understanding schema v11 (ADR-043): job references and order.

- `is_id` on beklet/devam_et/vazgec/oncele (new type `oncele`), validated against the listed open jobs only.
- `Hedef.sonra_is_id` (chain after an open job) and `Hedef.oncelik` ("hemen").
- Context labels open jobs with `sira_no` (start order) so the model resolves ordinals ("ikinciyi durdur").
- self_control executes beklet/devam_et/oncele with an id through the frozen `hooks.kontrol(is_id, eylem)` contract;
  a control the hook did not do is never reported as applied.
- A job-targeted beklet/devam_et does not pause/resume Lucy's current speech (turn decisions).
No network; a few seconds.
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
IDS = {"is3", "is4", "is5"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


BASE = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
        "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}


def P(is_ids=IDS, **over):
    from core.understanding.schema import parse

    d = dict(BASE)
    d.update(over)
    return parse(json.dumps(d, ensure_ascii=False), is_ids=is_ids)


def surum():
    from core.task_engine.contracts import KONTROL_EYLEMLERI
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 11, f"schema version >= 11: {S.SCHEMA_VERSION}")
    check("oz_kod" in S.YETENEKLER, "v11 keeps family oz_kod (Track C)")
    check("beceri" not in S.YETENEKLER and "ogret" not in S.DURUM_TURLERI, "no beceri family / ogret (deferred)")
    check("oncele" in S.DURUM_TURLERI, "new change type oncele")
    check(set(S.IS_KIMLIKLI) == set(KONTROL_EYLEMLERI), "id-bearing types == hooks.kontrol actions")
    check(P().surum == S.SCHEMA_VERSION, "Anlam tagged with current version")


def parse_is_id():
    for tur in ("beklet", "devam_et", "oncele", "vazgec"):
        a = P(durum_degisikligi=[{"tur": tur, "is_id": "is4"}])
        d = a.durum_degisikligi[0]
        check((d.tur, d.is_id, d.is_id_gecersiz) == (tur, "is4", False), f"{tur}: listed id read: {d}")
        a = P(durum_degisikligi=[{"tur": tur, "is_id": "is99"}])
        d = a.durum_degisikligi[0]
        check(d.is_id is None and d.is_id_gecersiz, f"{tur}: unlisted id → invalid, no target: {d}")
        a = P(durum_degisikligi=[{"tur": tur}])
        d = a.durum_degisikligi[0]
        check(d.is_id is None and not d.is_id_gecersiz, f"{tur}: no id → no id, not invalid")
    a = P(durum_degisikligi=[{"tur": "oncele", "is_id": ["is3", "is5"]}])
    check([d.is_id for d in a.durum_degisikligi] == ["is3", "is5"], "id list → one change per job")
    a = P(durum_degisikligi=[{"tur": "sessizlik", "is_id": "is4", "gecerlilik": "bugun"}])
    check(a.durum_degisikligi[0].is_id is None, "other types never carry an id")
    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is 4; rm"}], is_ids=None)
    check(a.durum_degisikligi[0].is_id_gecersiz, "id format checked even without a list")
    check("beklet[is4]" in P(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}]).summary(), "summary shows id")


def parse_hedef():
    h = P(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": "is3"}]).hedefler[0]
    check((h.sonra_is_id, h.sonra_is_id_gecersiz, h.oncelik) == ("is3", False, ""), f"chain read: {h}")
    h = P(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": "is77"}]).hedefler[0]
    check(h.sonra_is_id is None and h.sonra_is_id_gecersiz, "unlisted chain id → invalid, never guessed")
    for empty in (None, "", "  "):
        h = P(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": empty}]).hedefler[0]
        check(h.sonra_is_id is None and not h.sonra_is_id_gecersiz, f"no chain for {empty!r}")
    for raw, want in (("hemen", "hemen"), ("HEMEN", "hemen"), ("normal", ""), ("acil!!", ""), (None, ""), (1, "")):
        h = P(hedefler=[{"eylem": "kur bul", "yetenek": "web", "oncelik": raw}]).hedefler[0]
        check(h.oncelik == want, f"oncelik {raw!r} → {want!r}: {h.oncelik!r}")
    s = P(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": "is3", "oncelik": "hemen"}]).summary()
    check("sonra is3" in s and "(hemen)" in s, f"summary shows order: {s}")


def context_numbers():
    from core.understanding import context as C

    jobs = [{"is_id": f"is{n}", "is": f"iş {n}", "durum": "açık"} for n in (5, 4, 3)]   # newest first
    ctx = C.build(collectors={"recent": lambda: [], "modes": lambda: {}, "screen": lambda: "", "jobs": lambda: jobs})
    check([(j["is_id"], j["sira_no"]) for j in ctx["acik_isler"]] == [("is5", 3), ("is4", 2), ("is3", 1)],
          f"sira_no = start order, list stays newest first: {ctx['acik_isler']}")
    check("sira_no" not in jobs[0], "collector output not mutated")
    many = [{"is_id": f"is{n}"} for n in range(20, 0, -1)]
    out = C._numbered(many)
    check(len(out) == C.MAX_JOBS and out[0]["sira_no"] == C.MAX_JOBS and out[-1]["sira_no"] == 1,
          "numbering over the jobs shown (newest MAX_JOBS)")
    check(C._numbered([{"is_id": "is1", "sira_no": 7}])[0]["sira_no"] == 7, "existing label kept")
    check(C._numbered(None) == [] and C._numbered([None, "x"]) == [], "bad collector output → empty")


def prompt():
    from core import understanding as U

    s = U.SYSTEM
    for w in ("sira_no", "sonra_is_id", "oncele", "oncelik", "ikinciyi", "bunu bitirince", "önce şunu bitir"):
        check(w in s, f"prompt explains {w}")
    check("durdur yalnız Lucy'nin ŞU ANKİ" in s, "prompt: durdur is only for the current speech/job")


def turn_decisions():
    from core.understanding.turn import decide_interruption, decide_turn

    a = P(is_ids=IDS | {"is9"}, durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}])
    check(decide_interruption(a, False, "is9") != "duraklat", "beklet of another job does not pause current work")
    a = P(is_ids=IDS | {"is9"}, durum_degisikligi=[{"tur": "beklet", "is_id": "is9"}])
    check(decide_interruption(a, False, "is9") == "duraklat", "beklet of the running job still pauses it")
    a = P(durum_degisikligi=[{"tur": "beklet"}])
    check(decide_interruption(a, False, "is9") == "duraklat", "beklet without id: unchanged (current speech)")
    a = P(durum_degisikligi=[{"tur": "devam_et", "is_id": "is4"}])
    check(decide_turn(a) == "cevap", "devam_et of a job is not 'resume my reply'")
    check(decide_turn(P(durum_degisikligi=[{"tur": "devam_et"}])) == "devam", "devam_et without id: unchanged")
    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is99"}])
    check(decide_interruption(a, False, "is9") != "duraklat", "invalid job id never pauses the current work")
    check(decide_interruption(P(durum_degisikligi=[{"tur": "oncele", "is_id": "is5"}]), False, "is9")
          not in ("duraklat", "durdur", "yeni_istek"), "oncele never stops current work")


def self_control_hooks():
    from soul import self_control as SC

    calls = []

    def fake(is_id, eylem):
        calls.append((is_id, eylem))
        return f"{is_id} için {eylem} uygulandı"

    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}, {"tur": "devam_et", "is_id": "is3"},
                             {"tur": "oncele", "is_id": "is5"}])
    with patch("core.task_engine.hooks.kontrol", fake):
        rs = [SC.apply_change(d, "x") for d in a.durum_degisikligi]
    check(calls == [("is4", "beklet"), ("is3", "devam_et"), ("is5", "oncele")], f"routed to hooks.kontrol: {calls}")
    check(all(r["ok"] and r["is_id"] for r in rs), f"done when the hook says so: {rs}")
    # the T2 stub: honest "not done"
    r = SC.apply_change(a.durum_degisikligi[0], "x")
    check(r["ok"] is False and r["sonuc"].startswith("YAPILMADI"), f"stub → not done: {r}")
    calls.clear()
    bad = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is99"}]).durum_degisikligi[0]
    with patch("core.task_engine.hooks.kontrol", fake):
        r = SC.apply_change(bad, "x")
    check(not calls and r["ok"] is False, "invalid id: hook never called, nothing controlled")
    with patch("core.task_engine.hooks.kontrol", fake):
        check(SC.apply_change(P(durum_degisikligi=[{"tur": "beklet"}]).durum_degisikligi[0], "x") is None,
              "beklet without id is the voice loop's (no job control)")
    r = SC.apply_change(P(durum_degisikligi=[{"tur": "oncele"}]).durum_degisikligi[0], "x")
    check(r["ok"] is False and r["sonuc"].startswith("BULUNAMADI"), f"oncele without a job → not found: {r}")

    def boom(is_id, eylem):
        raise RuntimeError("engine down")

    with patch("core.task_engine.hooks.kontrol", boom):
        r = SC.apply_change(a.durum_degisikligi[0], "x")
    check(r["ok"] is False and "YAPILMADI" in r["sonuc"], "hook error → not done, no exception")


def applied_only_when_done():
    from core.mind import commitments
    from core.turn import interruption as I

    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}])
    with patch.object(commitments, "settle_answers", lambda *x, **k: None):
        I.APPLIED.update(text="", at=0.0, done=[], keys=[])
        got = I.apply_changes(a, "ikinciyi beklet u1", running=None)   # stub hook: not done
        check(got == [], f"not-done job control is not reported as applied: {got}")
        I.APPLIED.update(text="", at=0.0, done=[], keys=[])
        with patch("core.task_engine.hooks.kontrol", lambda i, e: f"{i} bekletildi"):
            got = I.apply_changes(a, "ikinciyi beklet u2", running=None)
        check(got and got[0].startswith("beklet"), f"done job control is reported: {got}")


def plan_hints():
    from core.understanding.capabilities import plan_for

    a = P(hedefler=[{"eylem": "not al", "nesne": "masaüstüne", "yetenek": "dosya", "sonra_is_id": "is3"}])
    p = plan_for(a)
    check(p is not None and "is3 işi bittikten sonra" in p.hint and "söz verme" in p.hint, f"chain hint: {p}")
    a = P(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": "is77"}])
    check("hangi işi kastettiğini sor" in plan_for(a).hint, "invalid chain → ask")
    a = P(hedefler=[{"eylem": "dolar kurunu bul", "yetenek": "web", "oncelik": "hemen"}])
    check("hemen istiyor" in plan_for(a).hint, "priority hint")
    check("bittikten" not in plan_for(P(hedefler=[{"eylem": "bul", "yetenek": "web"}])).hint, "no order → no hint")
    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}],
          hedefler=[{"eylem": "dolar kurunu bul", "yetenek": "web"}])
    check("is4" in plan_for(a).hint and "yaptım deme" in plan_for(a).hint, "stub job control: brain told not done")
    check("yaptım deme" not in plan_for(P(durum_degisikligi=[{"tur": "beklet"}],
                                          hedefler=[{"eylem": "bul", "yetenek": "web"}])).hint,
          "beklet of the current speech → no job-control hint")


def veto():
    from soul import veto_gate as V

    a = P(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}], hedefler=[{"eylem": "video aç", "yetenek": "video"}])
    check(V.offer(a, axes={"anger": 0.95}) is None, "job control is protected (never refused in anger)")
    a = P(hedefler=[{"eylem": "video aç", "yetenek": "video", "sonra_is_id": "is3"}])
    check(V.offer(a, axes={"anger": 0.95}) is not None, "a chained refusable job is still Lucy's call")


def cases():
    from tools import understand_cases as UC
    from tools import understand_eval as E
    from core.understanding.schema import parse

    check(UC.validate() == [], f"corpus valid: {UC.validate()}")
    kc = [c for c in UC.CASES if "kontrol" in c]
    sozler = {c["soz"] for c in kc}
    for s in ("ikinciyi durdur", "bunu bitirince masaüstüne bir not al", "önce şunu bitir"):
        check(s in sozler, f"corpus has {s!r}")
    check(any(c["kontrol_sor"] for c in kc) and any(not (c["kontrol"] or c["kontrol_sonra"] or c["kontrol_oncelik"]
                                                         or c["kontrol_sor"]) for c in kc), "ambiguous + status cases")
    case = next(c for c in kc if c["soz"] == "ikinciyi durdur")

    def A(**over):
        d = dict(BASE)
        d.update(over)
        return parse(json.dumps(d, ensure_ascii=False), is_ids=IDS)

    r = E.kontrol_row(case, A(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}]))
    check(r["ok"] and not r["tehlikeli"], f"right job paused: {r}")
    r = E.kontrol_row(case, A(durum_degisikligi=[{"tur": "beklet", "is_id": "is3"}]))
    check(not r["ok"] and r["tehlikeli"], "wrong job paused = dangerous")
    r = E.kontrol_row(next(c for c in kc if c["soz"] == "ikinci işi biraz beklet"),
                      A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is4"}]))
    check(not r["ok"] and r["tehlikeli"], "closing a job Eray only paused = dangerous")
    r = E.kontrol_row(case, A(durum_degisikligi=[{"tur": "devam_et", "is_id": "is4"}]))
    check(not r["ok"] and r["tehlikeli"], "right job, wrong action (resume for pause) = dangerous")
    r = E.kontrol_row(next(c for c in kc if c["soz"] == "ikinciyi durdur"),
                      A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is4"}]))
    check(r["ok"] and not r["tehlikeli"], f"'durdur' may close the named job: {r}")
    chain = next(c for c in kc if c["soz"] == "bunu bitirince masaüstüne bir not al")
    r = E.kontrol_row(chain, A(hedefler=[{"eylem": "not al", "yetenek": "dosya", "sonra_is_id": "is3"}]))
    check(r["ok"] and not r["tehlikeli"], f"chain scored: {r}")
    status = next(c for c in kc if c["soz"] == "ikinci iş ne durumda?")
    check(E.kontrol_row(status, A())["ok"], "status question: no control = ok")
    r = E.kontrol_row(status, A(durum_degisikligi=[{"tur": "beklet", "is_id": "is4"}]))
    check(not r["ok"] and r["tehlikeli"], "status question with a control = wrong and dangerous")


def main():
    surum()
    parse_is_id()
    parse_hedef()
    context_numbers()
    prompt()
    turn_decisions()
    self_control_hooks()
    applied_only_when_done()
    plan_hints()
    veto()
    cases()
    print(f"ANLAMA V11 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
