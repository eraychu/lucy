"""Lucy owns her unfinished work (hooks.review_backlog): one model call over every open item with its real record, her
verdict per item executed through the engine's own paths, one line of hers for the whole review, a durable record so
nothing is raised twice across restarts. Fakes only: temp store/ledger/workspace, scripted judge/planner/worker, no
network, no Lucy start."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import task_engine_hooks_test as H  # noqa: E402  (fixtures: plan/worker shapes, env for the engine under test)

PASS = 0
ERAY = {"kaynak": "eray_istegi", "istek": "rüzgar türbini gürültüsü hakkında küçük bir araştırma yap"}
LUCY = {"kaynak": "lucy_hedefi", "istek": "müzik arşivimi düzenlemek"}
GUN = 86400.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _reset(ledger: str | None = None):
    from core.mind import commitments, pending
    from core.task_engine import hooks

    hooks.reset_for_tests()
    pending.reset_for_tests()
    if ledger is not None:
        commitments.reset_for_tests(ledger)


def _build(store, planner_msgs=None):
    """The process engine over `store` (recover + re-queue run, like Lucy's start)."""
    from core.loop_fuse import Fuse
    from core.task_engine import hooks

    plan = H._plan([H._step("Yaz", [H._fx("a.txt")])], [H._fx("a.txt")])

    def planner_llm(messages):
        if planner_msgs is not None:
            planner_msgs.append(messages[1]["content"])
        return plan

    return hooks.build(H._Jarvis(), store=store, planner_llm=planner_llm, worker=H._writer(),
                       ws_base=tempfile.mkdtemp(prefix="br_ws_"), env_text="- Python 3.12", run_free=False,
                       retry_sec=0.05, wait_tries=40, progress_judge=lambda m: "surdur", fuse_root=Fuse("test"))


def _scenario():
    """M4-like failed research (6 days ago, old fallback brain) + M5-like note job queued behind it."""
    from core.mind import commitments
    from core.task_engine.mission import MissionStore

    ledger = str(Path(tempfile.mkdtemp(prefix="br_ledger_")) / "c.json")
    _reset(ledger)
    store = MissionStore(tempfile.mkdtemp(prefix="br_store_"))
    now = time.time()
    p_is = commitments.begin_mission("rüzgar türbini araştırması")
    p = store.create("Rüzgar türbinlerinin gürültüsü hakkında küçük ve öz bir araştırma yap: kaynakları (aerodinamik ve "
                     "mekanik), tipik dB seviyeleri, infrasound tartışması, sağlık etkileri", yetki=dict(ERAY))
    p.task_id, p.phase, p.created = p_is, "başarısız", now - 6 * GUN
    p.failure_reason = "uygulanabilir bir plan çıkaramadım (JSON nesnesi yok)"
    p.maliyet = {"toplam_usd": 0.001, "model": {"deepseek/deepseek-v4.1-flash-1017": 0.001}}
    p.history.append({"t": now - 6 * GUN, "phase": "başarısız", "reason": p.failure_reason})
    store.save(p)
    p.updated = now - 6 * GUN
    store.save(p)
    commitments.attach_mission(p_is, p.id)
    commitments.set_mission_status(p_is, "başarısız", last=p.failure_reason)
    c_is = commitments.begin_mission("sonucu masaüstüne kısa not olarak kaydet")
    c = store.create("Rüzgar türbini gürültüsü araştırması bitince sonucunu masaüstüne KISA bir not olarak kaydet; "
                     "araştırma başarısız olduysa kısa bir araştırmayı kendin yap",
                     yetki={**ERAY, "istek": "bunu bitirince sonucu masaüstüne kısa bir not olarak kaydet"},
                     phase="sırada", depends_on=[p.id], on_dep_fail="sor")
    c.task_id = c_is
    store.save(c)
    commitments.attach_mission(c_is, c.id)
    return store, p, c, ledger


def _geri_notes():
    from core.task_engine import hooks

    return [n for n in hooks.pop_notes() if n["kind"] == "geri_bakis"]


# ---------------------------------------------------------------- tests
def dep_failed_raised_once_across_restarts():
    from core.mind import pending
    from core.task_engine import hooks

    store, p, c, ledger = _scenario()
    _build(store)
    seen: list = []

    def judge(items):
        seen.append(items)
        return {"kararlar": [{"id": c.id, "karar": "sor", "neden": "araştırma eski beyinle düştü",
                              "soru": "Araştırmayı yeni beynimle yeniden yapayım mı, notu ondan sonra yazarım?"}],
                "soz": "Rüzgar türbini araştırması geçen hafta plan çıkaramamıştı; yeniden yapayım mı, notu ondan "
                       "sonra yazarım?"}

    hooks.after_greeting(judge=judge, wait=True)
    it = next(i for i in seen[0] if i["id"] == c.id)
    bag = it["bagli_oldugu_is"]
    check(bag["id"] == p.id and "JSON nesnesi yok" in bag["neden_durdu"] and "6 gün önce" in bag["son_etkinlik"]
          and bag["calistigi_modeller"] == ["deepseek/deepseek-v4.1-flash-1017"] and it["kimin"] == "Eray'ın isteği"
          and "eray_sozu" in it, f"real context: parent, its failure, age, model, whose wish: {json.dumps(it)[:600]}")
    check(len(it["is"]) > 120 and len(bag["is"]) > 120, "goals reach her reasoning uncut (no 80/120 cut)")
    check(all(i["id"] != p.id for i in seen[0]), "the failed parent is judged through its waiting job, not twice")
    notes = _geri_notes()
    check(len(notes) == 1 and notes[0]["told"][0]["soru"], f"she asks ONCE, in her own line: {notes}")
    hooks.review_told(notes[0])   # bg_events handed it to speech
    check(sum(1 for q in pending.get_open() if q.details.get("mission_id") == c.id) == 1, "one open pending question")
    # restart: in-memory dedupe is gone; the record still knows what she said and asked
    _reset()
    _build(store)
    hooks.after_greeting(judge=judge, wait=True)
    it2 = next(i for i in seen[1] if i["id"] == c.id)
    check(it2["eraya_sordun"]["cevap"] == "cevap gelmedi" and it2.get("eraya_soylediklerin"),
          f"next review sees 'asked on <date>, no answer': {it2.get('eraya_sordun')}")
    check(_geri_notes() == [] and store.load(c.id).phase == "sırada", "the same question is not raised again")
    _reset()
    _build(store)
    hooks.after_greeting(judge=lambda items: {"kararlar": [], "soz": ""}, wait=True)
    check(_geri_notes() == [], "an undecided review says nothing")
    rec = store.load(c.id).geri_bakis
    check(sum(1 for k in rec if k["tur"] == "soru") == 1, f"exactly one question on record: {rec}")


def yeniden_reruns_parent_child_proceeds():
    from core.mind import commitments
    from core.task_engine import hooks

    store, p, c, ledger = _scenario()
    msgs: list = []
    eng = _build(store, msgs)

    def judge(items):
        return {"kararlar": [{"id": c.id, "karar": "yeniden", "neden": "o gün eski yedek beyin plan çıkaramamıştı",
                              "yaklasim": "bu sefer kaynakları tek tek okuyup kısa bir özet çıkar"}],
                "soz": "Rüzgar türbini araştırmasını yeni beynimle yeniden başlattım; bitince notu masaüstüne bırakırım."}

    hooks.after_greeting(judge=judge, wait=True)
    yeni = [m for m in store.all() if m.goal == p.goal and m.id != p.id]
    check(len(yeni) == 1, f"the failed parent re-runs as a new mission: {[m.id for m in store.all()]}")
    y = yeni[0]
    check(y.denenen_yontemler and y.denenen_yontemler[-1]["ad"].startswith(f"önceki deneme ({p.id}")
          and "tek tek" in y.denenen_yontemler[-1]["neden"], f"the earlier attempt + her approach: {y.denenen_yontemler}")
    check(y.yetki and y.yetki.get("kaynak") == "eray_istegi" and y.task_id == p.task_id,
          "same authority (Eray's request) and the same ledger job")
    check(eng.get(c.id).depends_on == [y.id], "the waiting job now follows the new run")
    check(H._wait(lambda: store.load(y.id).phase == "tamamlandı", 20)
          and H._wait(lambda: store.load(c.id).phase == "tamamlandı", 20),
          f"parent then child finish: {store.load(y.id).phase} / {store.load(c.id).phase}")
    first = next(t for t in msgs if p.goal in t)
    check("YENİDEN PLAN" in first and "JSON nesnesi yok" in first and "tek tek" in first,
          "the new run's first plan knows why the old one failed")
    check(commitments.mission_item(p.task_id)["gorev_id"] == y.id, "the ledger job follows the new run")
    check(len(_geri_notes()) == 1, "one line for the review")


def birak_eray_needs_reason_lucy_silent():
    from core.mind import commitments
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    store, p, c, ledger = _scenario()
    lu = store.create("müzik ve görsel arşivini düzenlemek", yetki=dict(LUCY), oncelik="kendi")
    lu.phase, lu.failure_reason = "yarıda_kaldı", "Lucy yeniden başlatıldı; görev yarıda kaldı"
    store.save(lu)
    for _ in range(3):   # the same own goal started again and again before
        o = store.create("müzik ve görsel arşivini düzenlemek", yetki=dict(LUCY), oncelik="kendi")
        o.phase = "vazgeçildi"
        store.save(o)
    _build(store)
    seen: list = []
    verdict = {"kararlar": [{"id": c.id, "karar": "birak", "neden": "araştırma yok, not yazılacak bir şey kalmadı"},
                            {"id": lu.id, "karar": "birak", "neden": "dört kez başlayıp yarım kaldı; şimdilik bırakıyorum"}],
               "soz": ""}

    def judge(items):
        seen.append(items)
        return verdict

    hooks.after_greeting(judge=judge, wait=True)
    check(all(i["id"] != lu.id for i in seen[0]),
          "her own cut goal is not in the backlog review: hers to resume or drop in her life loop (2026-11-29)")
    check(store.load(lu.id).phase == "yarıda_kaldı", "left as it was for her own decision")
    check(store.load(c.id).phase == "sırada" and _geri_notes() == [],
          "Eray's wish is not dropped without telling him why")
    verdict["soz"] = "Not işini bıraktım; araştırma olmadan yazacak bir şey kalmadı."
    out = hooks.review_backlog(judge=judge)
    check(out.get(c.id) == "birakildi" and H._wait(lambda: store.load(c.id).phase == "vazgeçildi"),
          f"with her line it is dropped: {out} {store.load(c.id).phase}")
    check(commitments.mission_item(c.task_id)["status"] == "vazgeçildi", "the ledger mirrors it")
    notes = _geri_notes()
    check(len(notes) == 1 and notes[0]["told"][0]["mid"] == c.id, "told once")
    hooks.review_told(notes[0])
    _reset()
    _build(MissionStore(store.root))
    calls: list = []
    hooks.after_greeting(judge=lambda items: calls.append(items) or {"kararlar": [], "soz": ""}, wait=True)
    check(all(i["id"] != c.id for items in calls for i in items), "a told drop is never raised again")


def answer_reaches_her_decision():
    from core.task_engine import hooks

    store, p, c, ledger = _scenario()
    _build(store)
    seen: list = []

    def judge(items):
        seen.append(items)
        it = next((i for i in items if i["id"] == c.id), {})
        if it.get("eraya_sordun", {}).get("cevap", "").startswith("eldeki"):
            return {"kararlar": [{"id": c.id, "karar": "baska_yolla", "neden": "Eray öyle istedi",
                                  "yaklasim": "araştırmayı beklemeden kısa notu kendi bulduklarımla yaz"}],
                    "soz": "Tamam, notu kendi bulduklarımla yazıyorum."}
        return {"kararlar": [{"id": c.id, "karar": "sor", "soru": "Notu eldeki bilgiyle mi yazayım?"}],
                "soz": "Araştırma düşmüştü; notu eldeki bilgiyle mi yazayım?"}

    hooks._S["backlog_judge"] = judge
    hooks.after_greeting(wait=True)
    note = _geri_notes()[0]
    hooks.review_told(note)
    qid = next(iter(hooks._BACKLOG_ASKS))
    anlam = SimpleNamespace(kime="lucy", bekleyen_sorular=[
        SimpleNamespace(soru_id=qid, ilgili=True, eray_ne_diyor="eldeki bilgiyle yaz")])
    check(hooks.take_answers(anlam) == [c.id], "his understood answer is taken by her question")
    check(H._wait(lambda: len(seen) >= 2 and store.load(c.id).phase != "sırada", 10),
          f"she decides again with his answer: {len(seen)} {store.load(c.id).phase}")
    check(H._wait(lambda: store.load(c.id).phase == "tamamlandı", 20)
          and "kendi bulduklarımla" in store.load(c.id).denenen_yontemler[-1]["neden"],
          "the job runs her other way, without the failed parent")


def source_audit():
    src = (ROOT / "core/task_engine/hooks.py").read_text(encoding="utf-8")
    body = src[src.index("# ---------------------------------------------------------------- Lucy owns"):
               src.index("def _on_presence")]
    check("dep_failed" not in body and "kaldi" not in body, "no fixed templates for her review")
    bg = (ROOT / "mind/bg_events.py").read_text(encoding="utf-8")
    check('"dep_failed"' not in bg and '"kaldi"' not in bg, "bg_events: the old fixed lines are gone")


if __name__ == "__main__":
    os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
    try:
        for t in (dep_failed_raised_once_across_restarts, yeniden_reruns_parent_child_proceeds,
                  birak_eray_needs_reason_lucy_silent, answer_reaches_her_decision, source_audit):
            t()
            print(f"[PASS] {t.__name__}")
    finally:
        os.environ.pop("JARVIS_TASK_ENGINE_ENABLED", None)
        _reset()
    print(f"backlog_review_test: {PASS} checks passed")
