"""Step 5 MM2 - mission scheduler: slots, tiers, FIFO, preempt P3 only, yield_slot, DAG, G-SEC re-check, restart
recover + one batched Q2 judge, background LLM slots, workspace create race. Fakes only: temp store, no network,
no model, no Lucy start."""
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
LUCY = {"kaynak": "lucy_hedefi", "istek": "kendi işim"}
ERAY = {"kaynak": "eray_istegi", "istek": "iş"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _store():
    from core.task_engine.mission import MissionStore

    return MissionStore(tempfile.mkdtemp(prefix="sched_missions_"))


def _sched(store=None, **kw):
    from core.task_engine.scheduler import MissionScheduler

    kw.setdefault("lucy_ok", lambda: True)
    kw.setdefault("killed", lambda: False)
    kw.setdefault("publish", lambda p: None)
    kw.setdefault("tick", 0.02)
    return MissionScheduler(store or _store(), **kw)


def _new(sched, goal, *, lucy=False, oncelik=None, deps=(), on_dep_fail="sor", t=None, submit=True):
    fields = {"phase": "sırada", "yetki": dict(LUCY if lucy else ERAY), "depends_on": list(deps),
              "on_dep_fail": on_dep_fail}
    if oncelik:
        fields["oncelik"] = oncelik
    elif lucy:
        fields["oncelik"] = "kendi"
    if t is not None:
        fields["sira_t"] = t
    m = sched.store.create(goal, **fields)
    if submit:
        sched.submit(m)
    return m


def _bg_acquire(sched, mid, order, ev=None):
    def run():
        if sched.acquire(mid, ev):
            order.append(mid)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th


def _wait_until(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def cap_fifo_tiers():
    s = _sched(max_concurrent=1)
    a = _new(s, "a", t=1)
    check(s.acquire(a.id) and s.holds(a.id), "boş slot hemen verilir")
    l3 = _new(s, "lucy", lucy=True, t=2)
    e2 = _new(s, "eray", t=3)
    e2b = _new(s, "eray2", t=4)
    h1 = _new(s, "hemen", oncelik="hemen", t=5)
    order: list = []
    ths = [_bg_acquire(s, m.id, order) for m in (l3, e2b, e2, h1)]
    check(_wait_until(lambda: len(s._waiting) == 4), "dört iş sırada bekler")
    check(order == [] and not s.preempt_check(a.id), "slot doluyken kimse girmez; Eray işi kesilmez")
    for _ in range(4):
        holder = order[-1] if order else a.id
        s.release(holder)
        n = len(order)
        check(_wait_until(lambda n=n: len(order) == n + 1), "slot boşalınca sıradaki girer")
    for th in ths:
        th.join(1)
    check(order == [h1.id, e2.id, e2b.id, l3.id], f"P1 > P2 (FIFO) > P3 sırası: {order}")
    lst = s.list()
    check([x["mid"] for x in lst] == [a.id, l3.id, e2.id, e2b.id, h1.id] and lst[1]["kim"] == "Lucy"
          and lst[4]["tier"] == 1, "list() başlangıç sırasında, kim/tier doğru")


def preempt_only_p3():
    s = _sched(max_concurrent=2)
    l_old = _new(s, "lucy eski", lucy=True, t=1)
    l_new = _new(s, "lucy yeni", lucy=True, t=2)
    check(s.acquire(l_old.id) and s.acquire(l_new.id), "iki Lucy işi slotta")
    e = _new(s, "eray", t=3)
    order: list = []
    th = _bg_acquire(s, e.id, order)
    check(_wait_until(lambda: e.id in s._waiting and s._waiting[e.id].ready), "Eray işi hazır bekliyor")
    check(s.preempt_check(l_new.id) and not s.preempt_check(l_old.id), "yalnız en yeni P3 yol verir")
    with s.yield_slot(l_new.id):
        check(_wait_until(lambda: order == [e.id]), "yield_slot slotu Eray işine bırakır")
        check(not s.holds(l_new.id), "bekleme sırasında slot tutulmaz")
        s.release(e.id)
    check(s.holds(l_new.id), "bekleme bitince slot geri alınır")
    th.join(1)
    # an Eray holder is never preempted, even by a P1 waiter
    s2 = _sched(max_concurrent=1)
    e2 = _new(s2, "eray")
    check(s2.acquire(e2.id), "Eray işi slotta")
    h = _new(s2, "hemen", oncelik="hemen")
    ev = threading.Event()
    th2 = _bg_acquire(s2, h.id, [], ev)
    check(_wait_until(lambda: h.id in s2._waiting), "P1 sırada")
    check(not s2.preempt_check(e2.id), "P1 gelince Eray'ın öteki işi duraklatılmaz")
    ev.set()
    th2.join(1)
    check(not th2.is_alive() and s2.why(h.id) == "iptal", "iptal edilen bekleyiş False döner")
    # nested yield is a no-op; yield on a non-holder just runs
    with s2.yield_slot(e2.id), s2.yield_slot(e2.id):
        check(not s2.holds(e2.id), "iç içe yield_slot")
    check(s2.holds(e2.id), "iç içe yield sonrası slot geri")


def dag():
    s = _sched(max_concurrent=3)
    a = _new(s, "a")
    b = _new(s, "b", deps=[a.id])
    try:
        s.chain(a.id, b.id)
        check(False, "döngü reddedilmeli")
    except ValueError:
        check(True, "chain döngüsü reddedilir")
    try:
        c = _new(s, "c", submit=False)
        c.depends_on = [c.id]
        s.submit(c)
        check(False, "kendine bağlı reddedilmeli")
    except ValueError:
        check(True, "kendine bağımlılık reddedilir")
    try:
        _new(s, "d", deps=["M999"])
        check(False, "bilinmeyen üst reddedilmeli")
    except ValueError:
        check(True, "bilinmeyen önceki iş reddedilir")
    order: list = []
    th = _bg_acquire(s, b.id, order)
    check(_wait_until(lambda: b.id in s._waiting) and not s._waiting[b.id].ready and order == [],
          "bağımlı iş üst bitmeden girmez (slot boş olsa da)")
    s.acquire(a.id)
    a.set_phase("planlanıyor")
    a.set_phase("yürütülüyor")
    a.set_phase("doğrulanıyor")
    a.set_phase("tamamlandı")
    s.store.save(a)
    s.finish(a.id)
    check(_wait_until(lambda: order == [b.id]), "üst tamamlanınca bağımlı girer")
    th.join(1)
    check(a.id in s._final, "bağımlısı yaşarken bitmiş üstün aşaması tutulur")
    s.finish(b.id)
    check(a.id not in s._final and b.id not in s._final, "bağımlısı kalmayan bitmiş iş dizinden düşer")
    # parent failed: iptal → False; sor → told once, waits, drop_deps admits
    told: list = []
    s2 = _sched(max_concurrent=2, on_dep_failed=lambda m, pid: told.append((m.id, pid, s2._cv._is_owned())))
    p = _new(s2, "p")
    x = _new(s2, "x", deps=[p.id], on_dep_fail="iptal")
    y = _new(s2, "y", deps=[p.id], on_dep_fail="sor")
    p.set_phase("vazgeçildi", "Eray vazgeçti")
    s2.store.save(p)
    s2.finish(p.id)
    check(not s2.acquire(x.id) and s2.why(x.id) == f"bagimlilik:{p.id}", "iptal: üst düşünce bağımlı girmez")
    order2: list = []
    th2 = _bg_acquire(s2, y.id, order2)
    check(_wait_until(lambda: told == [(y.id, p.id, False)]), "sor: bir kez haber verilir (kilit tutulmadan)")
    time.sleep(0.1)
    check(order2 == [] and len(told) == 1, "sor: Eray'ın sözünü bekler, tekrar haber vermez")
    check(s2.drop_deps(y.id) and _wait_until(lambda: order2 == [y.id]), "Eray 'yine de çalıştır' → girer")
    th2.join(1)
    # chain only a queued mission; persisted on the record
    s3 = _sched(max_concurrent=2)
    q1, q2 = _new(s3, "q1"), _new(s3, "q2")
    check(s3.chain(q2.id, q1.id) and s3.store.load(q2.id).depends_on == [q1.id], "chain kayda yazılır")


def gsec():
    from core import config

    check(config.SETTINGS["task_engine.enabled"].default is False and config.SETTINGS["ozerklik.enabled"].default
          is False, "G-SEC bayrakları kodda kapalı")
    gate = {"ok": False}
    s = _sched(max_concurrent=2, lucy_ok=lambda: gate["ok"])
    lm = _new(s, "lucy", lucy=True)
    check(not s.acquire(lm.id) and s.why(lm.id) == "gsec", "G-SEC kapalı: Lucy'nin işi kabul edilmez")
    em = _new(s, "eray")
    check(s.acquire(em.id), "Eray'ın işi G-SEC'ten bağımsız")
    gate["ok"] = True
    check(s.acquire(lm.id), "G-SEC açılınca Lucy'nin işi her kabulde yeniden denetlenir")
    from core.task_engine import scheduler as S

    s_def = _sched(max_concurrent=1, lucy_ok=None)
    s_def._lucy_ok = S._default_lucy_ok
    lm2 = _new(s_def, "lucy2", lucy=True)
    check(not s_def.acquire(lm2.id), "varsayılan G-SEC denetimi (bayraklar kapalı) kapalı")
    # Eray's "hemen" lifts Lucy's job to P1; "normal" returns it to P3
    check(s.set_priority(lm.id, "hemen") and S.tier_of(lm) == 1, "oncele: P1")
    check(s.set_priority(lm.id, "normal") and S.tier_of(lm) == 3, "Lucy işi normal'e dönünce P3")
    gate["ok"] = False
    s.release(lm.id)
    hm = _new(s, "lucy acil", lucy=True, oncelik="hemen")
    check(S.tier_of(hm) == 1 and not s.acquire(hm.id) and s.why(hm.id) == "gsec",
          "hemen önceliği yükseltir ama Lucy'nin işini G-SEC'ten geçirmez")
    gate["ok"] = True
    try:
        s.set_priority(lm.id, "acil")
        check(False, "bilinmeyen öncelik")
    except ValueError:
        check(True, "bilinmeyen öncelik reddedilir")


def _phase_path(m, *phases):
    for ph in phases:
        m.set_phase(ph)


def recover_and_judge():
    from core.task_engine.mission import Step
    from core.task_engine.scheduler import ERAY_BEKLETTI, ONCELIK_NEDENI

    store = _store()
    s0 = _sched(store)
    q = _new(s0, "sıradaki", submit=False)
    pz = _new(s0, "eray durdurdu", submit=False)
    _phase_path(pz, "planlanıyor", "yürütülüyor")
    pz.set_phase("duraklatıldı", ERAY_BEKLETTI)
    q1 = _new(s0, "eray oyundayken ekran işi", submit=False)   # final review: an engine wait is not Eray's pause
    _phase_path(q1, "planlanıyor", "yürütülüyor")
    q1.set_phase("duraklatıldı", "Eray oyunda / görüşmede; ekran işi bekliyor (Q1)")
    k17 = _new(s0, "lucy görsel adım", lucy=True, submit=False)
    _phase_path(k17, "planlanıyor", "yürütülüyor")
    k17.set_phase("duraklatıldı", "Eray burada; görsel adım bekliyor (K17)")
    pre = _new(s0, "lucy yol verdi", submit=False)
    _phase_path(pre, "planlanıyor", "yürütülüyor")
    pre.set_phase("duraklatıldı", ONCELIK_NEDENI)
    park = _new(s0, "onay bekliyor", submit=False)
    _phase_path(park, "planlanıyor", "onay_bekliyor")
    park.bekleyen_onaylar = [{"ne": "sil"}]
    r1 = _new(s0, "uzun araştırma", submit=False)
    _phase_path(r1, "planlanıyor", "yürütülüyor")
    r1.steps = [Step(0, "kaynak topla", status="doğrulandı"), Step(1, "özet yaz")]
    r1.begin_step(r1.steps[1])
    r1.processes = [4242]
    r2 = _new(s0, "not defterini aç", submit=False)
    _phase_path(r2, "planlanıyor", "yürütülüyor")
    r3 = _new(s0, "emin olunmayan", submit=False)
    _phase_path(r3, "planlanıyor")
    lu = _new(s0, "lucy kendi", lucy=True, submit=False)
    _phase_path(lu, "planlanıyor", "yürütülüyor")
    for m in (q, pz, q1, k17, pre, park, r1, r2, r3, lu):
        store.save(m)
    r2.updated = time.time() - 3600   # cut an hour ago
    store.save(r2)
    s = _sched(store)
    out = s.recover()
    from core.task_engine.scheduler import recover_messages

    r2m = store.load(r2.id)
    check('"kesileli_dk": 60' in recover_messages([r2m])[1]["content"] or
          '"kesileli_dk": 59' in recover_messages([r2m])[1]["content"],
          "yargı süresi kesilmeden önceki son etkinlikten ölçülür (yeniden başlatma damgasından değil)")
    check(out[q.id] == "sirada" and out[pz.id] == "duraklatildi" and out[park.id] == "onay", "kalıcı aşamalar korunur")
    check(out[pre.id] == out[r1.id] == out[lu.id] == "kesildi", "kesilen ve öncelikle duran işler yarıda kaldı")
    check(out[q1.id] == out[k17.id] == "kesildi" and store.load(q1.id).phase == "yarıda_kaldı",
          "a Q1 / K17 wait was cut by the restart (not 'Eray bekletti'): Q2 / autonomy decide, never stuck")
    check(store.load(r1.id).phase == "yarıda_kaldı" and store.load(r1.id).processes == []
          and store.load(r1.id).steps[1].inflight is not None, "yarım adım işareti korunur, ölü süreçler temizlenir")
    check({x["mid"] for x in s.list()} == {q.id, pz.id, park.id}, "dizinde yalnız yaşayan kuyruk")
    calls: list = []

    def judge(ms):
        calls.append(([m.id for m in ms], s._cv._is_owned()))
        return {r1.id: "surdur", r2.id: "vazgec", r3.id: "bilmem"}
    resumed: list = []
    res = s.judge_interrupted(judge, resume=lambda m: resumed.append(m.id) or True)
    check(len(calls) == 1 and set(calls[0][0]) == {pre.id, q1.id, r1.id, r2.id, r3.id} and calls[0][1] is False,
          "TEK toplu yargı çağrısı, yalnız Eray'ın işleri, kilit tutulmadan")
    check(res[r1.id] == "surduruldu" and resumed == [r1.id], "önemli iş son doğrulanmış adımdan sürer")
    check(res[r2.id] == "vazgecildi" and store.load(r2.id).phase == "vazgeçildi", "anlık istek bırakılır")
    check(res[r3.id] == "kaldi" and store.load(r3.id).phase == "yarıda_kaldı", "anlaşılmayan karar: dokunulmaz")
    check(store.load(lu.id).phase == "yarıda_kaldı" and lu.id not in res, "Lucy'nin işi özerkliğe kalır")
    check(s.judge_interrupted(judge) == {} and len(calls) == 1, "yeniden başlatma başına bir yargı")
    # judge failure / no candidates / kill switch
    store2 = _store()
    sa = _sched(store2)
    k = _new(sa, "kesik", submit=False)
    _phase_path(k, "planlanıyor", "yürütülüyor")
    store2.save(k)
    sb = _sched(store2)
    sb.recover()

    def boom(ms):
        raise RuntimeError("sağlayıcı yok")
    check(sb.judge_interrupted(boom) == {k.id: "kaldi"} and store2.load(k.id).phase == "yarıda_kaldı",
          "yargı hatası: dürüst hiçbir şey")
    sc = _sched(_store())
    sc.recover()
    check(sc.judge_interrupted(lambda ms: calls.append("x")) == {} and calls[-1] != "x", "aday yoksa model çağrılmaz")
    store3 = _store()
    s3a = _sched(store3)
    k3 = _new(s3a, "kesik", submit=False)
    _phase_path(k3, "planlanıyor", "yürütülüyor")
    store3.save(k3)
    s3 = _sched(store3, killed=lambda: True)
    s3.recover()
    check(s3.judge_interrupted(lambda ms: {k3.id: "surdur"}, resume=lambda m: True) == {},
          "acil durdurma açıkken hiçbir şey sürmez")


def default_judge():
    from core.task_engine.mission import Mission
    from core.task_engine.scheduler import default_recover_judge, parse_verdicts, recover_messages

    ms = [Mission(id="M1", goal="araştırma", updated=1000.0), Mission(id="M2", goal="aç", updated=1000.0)]
    msgs = recover_messages(ms, now=1000.0 + 600)
    check('"kesileli_dk": 10' in msgs[1]["content"] and "M2" in msgs[1]["content"], "zaman ve iş modele gider")
    seen: list = []
    v = default_recover_judge(ms, llm=lambda m: seen.append(m) or
                              '{"kararlar":[{"id":"M1","karar":"surdur"},{"id":"M9","karar":"vazgec"},'
                              '{"id":"M2","karar":"sil"}]}')
    check(v == {"M1": "surdur"} and len(seen) == 1, "geçersiz kimlik/karar atılır, tek çağrı")
    check(parse_verdicts("bozuk", {"M1"}) == {} and default_recover_judge([]) == {}, "bozuk çıktı / boş liste")


def llm_slots():
    from core.task_engine.scheduler import LlmSlots

    clock = {"t": 0.0}
    sl = LlmSlots(1, tick=0.01, clock=lambda: clock["t"])
    got: list = []

    def bg(tag, ev=None):
        with sl.slot(False, ev) as ok:
            got.append((tag, ok))
            time.sleep(0.05)
    with sl.slot(True) as ok_fg:
        check(ok_fg, "ön plan hiç beklemez")
        th = threading.Thread(target=bg, args=("b1",), daemon=True)
        th.start()
        time.sleep(0.08)
        check(got == [], "ön plan çağrısı sürerken arka plan bekler")
    check(_wait_until(lambda: got == [("b1", True)]), "ön plan bitince arka plan girer")
    th.join(1)
    sl.cool_background(30)
    ev = threading.Event()
    th2 = threading.Thread(target=bg, args=("b2", ev), daemon=True)
    th2.start()
    time.sleep(0.05)
    check(len(got) == 1, "429 soğuması yalnız arka planı bekletir")
    with sl.slot(True) as ok_fg2:
        check(ok_fg2, "soğuma ön planı etkilemez")
    ev.set()
    th2.join(1)
    check(got[-1] == ("b2", False), "iptal edilen arka plan bekleyişi çağrı yapmaz")
    clock["t"] = 31.0
    with sl.slot(False) as ok3:
        check(ok3 and sl.snapshot()["bg"] == 1, "soğuma bitince arka plan yeniden")
    check(sl.snapshot()["bg"] == 0, "slot geri verilir")


def workspace_race():
    from core.task_engine import workspace as W

    base = Path(tempfile.mkdtemp(prefix="ws_race_")) / "yeni"
    paths: list = []
    barrier = threading.Barrier(8)

    def mk():
        barrier.wait()
        paths.append(W.create("satranç", base=base, now=0))
    ths = [threading.Thread(target=mk) for _ in range(8)]
    for th in ths:
        th.start()
    for th in ths:
        th.join(5)
    check(len(paths) == 8 and len(set(paths)) == 8 and all(p.is_dir() for p in paths),
          "eşzamanlı 8 görev 8 ayrı klasör alır")


def lock_not_held_on_callout():
    seen: list = []
    s = _sched(publish=lambda p: seen.append((p["mid"], p["durum"], s._cv._is_owned(), sorted(p))))
    m = _new(s, "x")
    check(seen and seen[0][2] is False and seen[0][3] == sorted(("v", "mid", "is_id", "durum", "kind", "oncelik",
                                                                  "parent_id")),
          "GOREV yayını kilit dışında, sabit alanlarla")
    s.set_priority(m.id, "hemen")
    check(all(x[2] is False for x in seen), "öncelik yayını da kilit dışında")


def source_audit():
    src = (ROOT / "core/task_engine/scheduler.py").read_text(encoding="utf-8")
    check(not re.search(r"\bMAX_[A-Z_]+\s*=|per_hour|cooldown", src), "davranış tavanı/sayaç yok (ADR-044)")
    for line in src.splitlines():
        if re.match(r"^[A-Z_]+ = .*\d", line) and "=" in line and not line.startswith(("P0", "KARARLAR")):
            check("engineering limit" in line, f"sayısal sabit mühendislik sınırı olarak işaretli: {line[:60]}")


def main():
    cap_fifo_tiers()
    preempt_only_p3()
    dag()
    gsec()
    recover_and_judge()
    default_judge()
    llm_slots()
    workspace_race()
    lock_not_held_on_callout()
    source_audit()
    print(f"ZAMANLAYICI MM2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
