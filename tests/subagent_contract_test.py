"""Step 5 MM4 — engine integration: scheduler/resources adoption, per-mission voice, depth-1 sub-agents.

Sub-agent contract (design 2026-11-22-adim5-coklu-gorev §6, preflight-v2 §E.5, Eray 2.15 "Lucy is the only voice"):
- a fan-out step (`"tur": "dagit"`) spawns one `kind="alt"` child per item; depth 1 (a child cannot fan out);
- a child never speaks (no notifier payload names it), never asks Eray, never writes Lucy's state (no on_progress /
  on_finished for it; Lucy-state tools are not in the "alt" channel and a call to one is refused before the gate);
- a child uses only the tools declaring "alt" + the non-visible workspace tools; every call passes `red_line` once;
- children share one static system prompt and one tool array (prompt-cache prefix, P3); their ids follow it;
- taint handoff: what a child read comes back to the parent (`provenance.absorb`); cancel cascades to children.
Engine adoption: background missions are queued and admitted by the scheduler (G-SEC for Lucy's own), a P3 job
yields its slot to Eray's at a safepoint and resumes without re-running a verified step, HAND waits during a game
(Q1), one VoicePolicy per mission. Helpers: `redline.hedefler`, `paths.canon`, `browser.forget_dom`,
`resources.eray_activity`. Offline: fake planner/worker/external, temp dirs, no network.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="lucy_eval_alt_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(TMP / "logs")

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER it

for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(TMP / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(TMP / "moved_paths.json")
os.environ["JARVIS_LUCY_ACCOUNTS_FILE"] = str(TMP / "lucy_accounts.json")
os.environ["JARVIS_ABSENCE_FILE"] = str(TMP / "absence.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"      # this process only (defaults stay as they are)
os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"   # this process only; G-SEC default stays off (asserted below)
os.environ.pop("JARVIS_KIRMIZI_CIZGI_DISA_GIDEN", None)

RESULTS: list[str] = []


def check(cond, msg: str) -> None:
    RESULTS.append(msg)
    assert cond, msg


def exists(path):
    return {"kind": "file_exists", "params": {"path": path}}


def plan(steps, criteria):
    return json.dumps({"understanding": "test", "assumptions": [], "blocking_questions": [],
                       "methods": [{"name": "Python", "pro": "kurulu", "con": "-"}],
                       "chosen": {"name": "Python", "why": "kurulu"},
                       "success_criteria": criteria, "steps": steps}, ensure_ascii=False)


def step(title, checks):
    return {"title": title, "intent": f"{title} yap", "tool_hints": ["proje_yaz"], "checks": checks}


def call(name, **args):
    return {"id": f"c{time.monotonic_ns()}", "name": name, "arguments": args}


def done(text="tamam"):
    return {"content": text, "tool_calls": []}


class Worker:
    """script[step title](round, messages) -> reply; records every call's (title, system, tool names, user text)."""

    def __init__(self, script):
        self.script, self.seen, self.lock = script, [], threading.Lock()

    def __call__(self, messages, tools):
        user = messages[1]["content"]
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", user).group(1).strip()
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        with self.lock:
            self.seen.append((title, messages[0]["content"], tuple(t["function"]["name"] for t in tools), user,
                              json.dumps(tools, sort_keys=True, ensure_ascii=False)))
        return self.script[title](rnd, messages)


def _defs(*names):
    from core.arac import kayit

    out = []
    for kanal in ("beyin", "beyin_tam"):
        out += [d for d in kayit.tanimlar(kanal, gerekce=False) if d["function"]["name"] in names
                and d["function"]["name"] not in {x["function"]["name"] for x in out}]
    return out


def engine(planner_answers, worker, **kw):
    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore

    answers = list(planner_answers)

    def planner_llm(messages):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    notes: list = []
    kw.setdefault("progress_judge", lambda m: "surdur")
    kw.setdefault("fuse_root", Fuse("test"))
    store = kw.pop("store", None) or MissionStore(tempfile.mkdtemp(prefix="lucy_eval_store_", dir=TMP))
    eng = Engine(store, planner_llm=kw.pop("planner_llm", None) or planner_llm, worker=worker, notifier=notes.append, env_text="- Python 3.12",
                 ws_base=tempfile.mkdtemp(prefix="lucy_eval_ws_", dir=TMP), run_free=False, retry_sec=0.05,
                 wait_tries=5, **kw)
    return eng, notes


def olgular(varlik="present"):
    return patch("core.task_engine.engine._karar_olgulari", lambda: {"yargic": None, "varlik": varlik})


@contextmanager
def eray_turu(soz):
    from core.turn import provenance as P

    P.begin_turn(P.eray(soz, aileler=("arka_plan", "dosya", "web")))
    try:
        yield P.box()
    finally:
        P.adopt(None)


def _wait(eng, mid, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        th = eng._threads.get(mid)
        if th is not None and not th.is_alive():
            return True
        time.sleep(0.02)
    return False


def _sched(store, **kw):
    from core.task_engine.scheduler import MissionScheduler

    kw.setdefault("lucy_ok", lambda: True)
    kw.setdefault("killed", lambda: False)
    kw.setdefault("publish", lambda _p: None)
    kw.setdefault("tick", 0.02)
    return MissionScheduler(store, **kw)


def _free_coordinator(gate=None):
    from core.task_engine.resources import ResourceCoordinator

    return ResourceCoordinator(gate=gate or (lambda: ("", "")), on_holder_change=lambda: None, tick=0.01)


# ---------------------------------------------------------------- 1. fan-out end to end
FANOUT = {
    "understanding": "üç kaynağı ayrı incele, sonra birleştir", "assumptions": [], "blocking_questions": [],
    "methods": [{"name": "dağıt", "pro": "bağımsız", "con": "-"}], "chosen": {"name": "dağıt", "why": "bağımsız"},
    "success_criteria": [exists("karsilastirma.md")],
    "steps": [
        {"tur": "dagit", "title": "Kaynakları incele", "intent": "üç kaynağı yardımcılara dağıt",
         "alt_isler": [{"baslik": "Alfa", "hedef": "Alfa kaynağını incele", "basari_olcutleri": [exists("alfa.txt")]},
                       {"baslik": "Beta", "hedef": "Beta kaynağını incele", "basari_olcutleri": [exists("beta.txt")]},
                       {"baslik": "Gama", "hedef": "Gama kaynağını incele",
                        "basari_olcutleri": [exists("gama.txt")]}]},
        step("Birleştir", [exists("karsilastirma.md")]),
    ],
}


def test_fanout_contract() -> None:
    import core.redline as RL
    from core.arac import kayit
    from core.task_engine import step_runner as SR
    from core.task_engine import ws_tools
    from core.turn import provenance as P

    ext_calls: list = []

    def external(name, args):
        ext_calls.append((name, dict(args)))
        return "Alfa hakkında harici sayfadan gelen uzun bir metin: kaynaklar ve bulgular burada yazıyor."

    def child(fname, read=False, extra=None):
        def f(rnd, _m):
            if rnd == 0:
                calls = ([call("web_search", query="alfa")] if read else []) + list(extra or ()) + \
                    [call("proje_yaz", path=fname, content=f"{fname} bulguları\n")]
                return {"content": "", "tool_calls": calls}
            return done(f"{fname} yazıldı")
        return f

    w = Worker({"Alfa": child("alfa.txt", read=True, extra=[call("remember_fact", fact="x")]),
                "Beta": child("beta.txt", extra=[call("set_behavior_mode", mode="sessiz")]),
                "Gama": child("gama.txt"),
                "Birleştir": lambda rnd, _m: ({"content": "", "tool_calls": [
                    call("proje_yaz", path="karsilastirma.md", content="# Karşılaştırma\n")]} if rnd == 0
                    else done("birleştirildi"))})
    progress, finished, asked = [], [], []
    eng, notes = engine([json.dumps(FANOUT, ensure_ascii=False)], w, external=external,
                        external_tools=_defs("web_search", "remember_fact", "set_behavior_mode"),
                        on_progress=lambda m, _l: progress.append(m.id), on_finished=lambda m: finished.append(m.id),
                        approver=lambda q, m: asked.append(m.id) or True,
                        scheduler=None, resources=_free_coordinator())
    real = RL.red_line
    gated: list = []

    def counting(tool, args, yetki, ctx=None):
        gated.append(str(tool))
        return real(tool, args, yetki, ctx)
    with olgular(), patch.object(RL, "red_line", counting), eray_turu("üç kaynağı paralel inceleyip karşılaştır"):
        m = eng.start("üç kaynağı paralel inceleyip tek karşılaştırma raporu çıkar")
        check(_wait(eng, m.id), "kök görev biter")
        for cid in list(eng.get(m.id).alt_isler):
            _wait(eng, cid, 10)
    m = eng.get(m.id)
    check(m.phase == "tamamlandı", f"kök görev tamamlandı: {m.phase} {m.failure_reason}")
    kids = [eng.get(cid) for cid in m.alt_isler]
    check(len(kids) == 3 and all(c.kind == "alt" and c.parent_id == m.id for c in kids),
          f"üç alt iş, kind=alt, parent_id=kök: {[(c.kind, c.parent_id) for c in kids]}")
    check(all(c.phase == "tamamlandı" for c in kids), f"alt işler kendi ölçütleriyle doğrulandı: "
          f"{[(c.phase, c.failure_reason) for c in kids]}")
    check(all(not c.alt_isler and not any(s.alt_isler for s in c.steps) for c in kids), "derinlik 1: alt iş dağıtmaz")
    check(all(Path(c.workspace).is_relative_to(Path(m.workspace)) for c in kids), "alt işin klasörü ana işin içinde")
    ev = [e for e in m.evidence if e["check"] == "alt_is"]
    check(len(ev) == 3 and all(e["ok"] for e in ev), f"dağıtılan adımın kanıtı alt işlerin doğrulanmış bitişi: {ev}")
    kid_ids = {c.id for c in kids}
    check(notes and all(n["mission"] == m.id for n in notes), f"yalnız Lucy konuşur: bildirimler kök görevin "
          f"({[n['mission'] for n in notes]})")
    check(not (set(progress) & kid_ids) and not (set(finished) & kid_ids) and m.id in finished,
          "alt iş Lucy'nin durumuna yazmaz (on_progress / on_finished yok)")
    check(not asked, "kimse onay sorulmadı (çizgi dışı iş)")
    # closed tool set + Lucy-state tools refused before the gate
    alt_names = set(kayit.adlar("alt"))
    child_seen = [x for x in w.seen if x[0] in ("Alfa", "Beta", "Gama")]
    allowed = alt_names | (set(ws_tools.TOOL_NAMES) - {"proje_editorde_ac", "proje_tarayicida_ac"})
    check(all(set(x[2]) <= allowed for x in child_seen), f"alt işin araçları yalnız 'alt' + görünmez proje araçları: "
          f"{sorted(set().union(*(set(x[2]) for x in child_seen)) - allowed)}")
    check(all("remember_fact" not in x[2] and "set_behavior_mode" not in x[2] for x in child_seen),
          "Lucy'nin durumunu yazan araçlar alt işe verilmez")
    check(not any(n in ("remember_fact", "set_behavior_mode") for n, _a in ext_calls)
          and "remember_fact" not in gated and "set_behavior_mode" not in gated,
          "listede olmayan araç kapıdan önce reddedilir, çalışmaz")
    # exactly one red_line per dispatched call (3 child proje_yaz + 1 web_search + the parent's merge), none for the
    # refused ones
    check(gated.count("proje_yaz") == 4 and gated.count("web_search") == 1 and len(gated) == 5,
          f"her çağrıda TEK red_line: {gated}")
    # one static prefix: same system prompt and same tool array for every child, ids after it
    systems = {x[1] for x in child_seen}
    arrays = {x[4] for x in child_seen}
    check(len(systems) == 1 and SR.ALT_KURALI in next(iter(systems)), "alt işlerin sistem istemi tek ve sabit")
    check(len(arrays) == 1, "alt işlerin araç dizisi bayt bayt aynı (önbellek öneki)")
    check(all(x[3].startswith("ALT İŞ (") and m.id in x[3].split("\n", 1)[0] for x in child_seen),
          "alt işin kimliği ve kök görev sabit önekten SONRA, kullanıcı kısmının başında")
    root_sys = {x[1] for x in w.seen if x[0] == "Birleştir"}
    check(root_sys and SR.ALT_KURALI not in next(iter(root_sys)), "kök görevin işçisi alt kuralını görmez")
    # taint handoff back to the parent
    alfa = next(c for c in kids if c.goal.startswith("Alfa"))
    check(bool((alfa.koken or {}).get("seen")), "dış içerik okuyan alt işin izi kirli")
    check(bool((m.koken or {}).get("seen")), "kök görev alt işin izini emdi (provenance.absorb)")
    check((m.yetki or {}).get("kaynak") == "eray_istegi" and all((c.yetki or {}).get("kaynak") == "eray_istegi"
                                                                 for c in kids),
          "alt iş kökün yetkisiyle (red_line her eylemde aynı yetki)")
    root_fuse = eng._ctx[m.id].fuse
    check(all(eng._ctx[c.id].fuse.scope == f"alt:{c.id}" and eng._ctx[c.id].fuse.parent is root_fuse for c in kids)
          and root_fuse.parent is eng.fuse_root, "alt işin sigortası kök görevin sigortasına bağlı (§6.7)")
    st = eng.alt_durumu(m.id)
    check(len(st) == 3 and all(x["basladi"] and not x["calisiyor"] for x in st),
          f"alt iş durumu: doğrulanmış başlangıç, artık çalışmıyor: {st}")
    P.adopt(None)


# ---------------------------------------------------------------- 2. registry: the "alt" channel
def test_alt_channel_registry() -> None:
    from core.arac import kayit
    from core.redline import effects

    alt = set(kayit.adlar("alt"))
    check(alt and all(effects.of(n, {}) == "okuma" for n in alt), f"'alt' kanalında yalnız okuma araçları: {alt}")
    durum_yazanlar = {"forget_all_memory", "remember_fact", "memory_lookup", "schedule_job", "cancel_scheduled_job",
                      "list_scheduled_jobs", "start_background_task", "cancel_background_task", "run_multistep_plan",
                      "start_video_commentary", "stop_video_commentary", "set_behavior_mode", "media_control",
                      "inspect_own_code_changes", "browser_download", "write_file", "edit_file", "delete_file"}
    check(not (alt & durum_yazanlar), f"Lucy durumu / Eray'ın dosyası yazan araç 'alt' kanalında değil: "
          f"{alt & durum_yazanlar}")
    check({"web_search", "read_file", "list_dir", "search_files", "browser_state", "web_read"} <= alt,
          "web/tarayici/dosya okuyucuları 'alt' kanalını bildirir")


# ---------------------------------------------------------------- 3. depth 1 in the planner
def test_depth_one_planner() -> None:
    from core.task_engine import planner as PL

    check(PL.validate(FANOUT) == [], f"dağıtan plan geçerli: {PL.validate(FANOUT)}")
    check(any("derinlik 1" in e for e in PL.validate(FANOUT, alt=True)), "alt işin planı dağıtamaz")
    bad = json.loads(json.dumps(FANOUT))
    bad["steps"][0]["alt_isler"][0]["basari_olcutleri"] = []
    check(any("başarı ölçütü" in e for e in PL.validate(bad)), "her alt işin kendi doğrulayıcısı zorunlu")
    first = PL.alt_plani(FANOUT["steps"][0]["alt_isler"][0])
    check(PL.validate(first, alt=True) == [] and first["steps"][0]["title"] == "Alfa"
          and first["success_criteria"] == [exists("alfa.txt")], "alt işin ilk planı ana işin maddesinin kendisi")
    msgs_a = PL.build_messages("A", env_text="-", tools_text="-", alt_ust="M2 | ana görev M1: kök")
    msgs_b = PL.build_messages("B", env_text="-", tools_text="-", alt_ust="M3 | ana görev M1: kök")
    check(msgs_a[0] == msgs_b[0] and msgs_a[0]["content"] == PL.SYSTEM_ALT and "dagit" not in PL.SYSTEM_ALT.split(
        "JSON şeması")[1], "alt planlayıcının sistem istemi sabit ve dağıtım şemasız")
    check(msgs_a[1]["content"].startswith("ALT İŞ (M2"), "kimlikler kullanıcı kısmında, önekten sonra")
    check(PL.build_messages("A", env_text="-", tools_text="-")[0]["content"] == PL.SYSTEM, "kök planlayıcı değişmez")


# ---------------------------------------------------------------- 4. cancel cascade
def test_cancel_cascade() -> None:
    from core.task_engine import engine as TE

    gate = threading.Event()
    killed: list = []

    def slow(rnd, _m):
        if rnd == 0:
            return {"content": "", "tool_calls": [call("proje_yaz", path="x.txt", content="x\n")]}
        gate.wait(20)
        return done("bitti")
    p = {**FANOUT, "steps": [FANOUT["steps"][0]]}
    w = Worker({"Alfa": slow, "Beta": slow, "Gama": slow})
    eng, _n = engine([json.dumps(p, ensure_ascii=False)], w, resources=_free_coordinator())
    with olgular(), patch.object(TE, "kill_tree", lambda pid: killed.append(pid)), eray_turu("incele"):
        m = eng.start("üç kaynağı incele")
        end = time.time() + 20
        while time.time() < end and len(eng.get(m.id).alt_isler) < 3:
            time.sleep(0.02)
        kids = list(eng.get(m.id).alt_isler)
        for cid in kids:   # a live child process the cascade must kill
            c = eng.get(cid)
            c.processes.append(4242 + len(c.processes))
        time.sleep(0.2)
        eng.cancel(m.id)
        check(_wait(eng, m.id, 20), "kök görev iptalde biter")
        gate.set()
        for cid in kids:
            check(_wait(eng, cid, 20), f"alt iş iş parçacığı biter: {cid}")
    m = eng.get(m.id)
    check(m.phase == "vazgeçildi", f"kök vazgeçildi: {m.phase}")
    check(all(eng.get(cid).phase == "vazgeçildi" for cid in kids),
          f"iptal alt işlere iner: {[eng.get(c).phase for c in kids]}")
    check(len([k for k in killed if k >= 4242]) >= 3, f"alt işlerin süreç ağacı öldürülür: {killed}")


# ---------------------------------------------------------------- 5. scheduler adoption + G-SEC + preemption
def test_scheduler_adoption_and_gsec() -> None:
    from core.task_engine.mission import MissionStore
    from core.turn import provenance as P

    from core import config

    check(config.SETTINGS["task_engine.enabled"].default is False and config.SETTINGS["ozerklik.enabled"].default
          is False, "G-SEC: task_engine.enabled ve ozerklik.enabled kodda KAPALI")
    ran: list = []
    w = Worker({"Tek": lambda rnd, _m: ran.append(1) or ({"content": "", "tool_calls": [
        call("proje_yaz", path="a.txt", content="a\n")]} if rnd == 0 else done())})
    p = plan([step("Tek", [exists("a.txt")])], [exists("a.txt")])
    store = MissionStore(tempfile.mkdtemp(prefix="lucy_eval_store_", dir=TMP))
    eng, _n = engine([p], w, store=store, scheduler=_sched(store, lucy_ok=lambda: False), resources=_free_coordinator())
    with olgular("away"):
        m = eng.start("kendi işim", yetki=P.lucy("kendi işim"))
        check(m.history[0]["phase"] == "sırada", f"arka plan görevi sırada açılır: {m.history[:1]}")
        check(_wait(eng, m.id), "kabul edilmeyen görevin iş parçacığı biter")
    m = eng.get(m.id)
    check(m.phase == "başarısız" and "özerklik" in m.failure_reason and not ran,
          f"G-SEC kapalı: Lucy'nin işi başlamaz, işçi çağrılmaz: {m.phase} {m.failure_reason}")
    eng2, _n2 = engine([p], w, scheduler=None, resources=_free_coordinator())
    with olgular(), eray_turu("yap"):
        m2 = eng2.start("Eray'ın işi")
        check(_wait(eng2, m2.id), "Eray'ın işi kabul edilip biter")
    check(eng2.get(m2.id).phase == "tamamlandı" and not eng2.scheduler.holds(m2.id),
          "görev bitince yuva bırakılır")


def test_preemption_safepoint() -> None:
    from core.task_engine.mission import MissionStore
    from core.turn import provenance as P

    store = MissionStore(tempfile.mkdtemp(prefix="lucy_eval_store_", dir=TMP))
    holder: dict = {}
    order: list = []

    def lucy1(rnd, _m):
        if rnd == 0:
            with eray_turu("acil iş"):
                holder["eray"] = holder["eng"].start("Eray'ın acil işi")
            end = time.time() + 10   # wait until Eray's job is queued behind the only slot
            while time.time() < end and not any(x["bekliyor"] for x in holder["eng"].scheduler.list()
                                                if x["mid"] == holder["eray"].id):
                time.sleep(0.01)
            return {"content": "", "tool_calls": [call("proje_yaz", path="l1.txt", content="1\n")]}
        order.append("lucy1-bitti")
        return done("l1")

    def lucy2(rnd, _m):
        if rnd == 0:
            order.append("lucy2")
            return {"content": "", "tool_calls": [call("proje_yaz", path="l2.txt", content="2\n")]}
        return done("l2")

    def eray(rnd, _m):
        if rnd == 0:
            order.append("eray")
            return {"content": "", "tool_calls": [call("proje_yaz", path="e.txt", content="e\n")]}
        return done("e")
    w = Worker({"L1": lucy1, "L2": lucy2, "E": eray})
    pl = plan([step("L1", [exists("l1.txt")]), step("L2", [exists("l2.txt")])], [exists("l2.txt")])
    pe = plan([step("E", [exists("e.txt")])], [exists("e.txt")])
    answers = {"Lucy": pl, "Eray": pe}

    def planner_llm(messages):
        return answers["Eray" if "Eray'ın acil" in messages[1]["content"] else "Lucy"]
    eng, _n = engine([pl], w, store=store, planner_llm=planner_llm, scheduler=_sched(store, max_concurrent=1),
                     resources=_free_coordinator())
    holder["eng"] = eng
    with olgular("away"):
        lm = eng.start("kendi notlarımı derle", yetki=P.lucy("notlar"))
        check(_wait(eng, lm.id, 60), "Lucy'nin işi biter")
        check(_wait(eng, holder["eray"].id, 60), "Eray'ın işi biter")
    lm, em = eng.get(lm.id), eng.get(holder["eray"].id)
    check(lm.phase == "tamamlandı" and em.phase == "tamamlandı", f"ikisi de biter: {lm.phase} {em.phase}")
    check(order.index("eray") < order.index("lucy1-bitti") < order.index("lucy2"),
          f"P3 güvenli noktada yuvayı Eray'ın işine verdi, sonra sürdü: {order}")
    check(any(str(h.get("reason") or "").startswith("öncelik") for h in lm.history), "duraklatma nedeni 'öncelik'")
    check([len(s.attempts) for s in lm.steps] == [1, 1], f"doğrulanmış adım yeniden koşmaz: "
          f"{[len(s.attempts) for s in lm.steps]}")


# ---------------------------------------------------------------- 6. resources: Q1 game wait, K17 re-check
def test_resources_hold_q1() -> None:
    from core.task_engine import engine as TE
    from core.task_engine.resources import TUM

    state = {"gate": ("YAPILMADI — bekliyor: Eray oyunda", "etkinlik")}
    eng, _n = engine([plan([step("a", [])], [])], lambda *_: done(),
                     resources=_free_coordinator(gate=lambda: state["gate"]))
    m = eng.store.create("ekran işi")
    m.workspace = str(TMP)
    ctx = TE.MissionContext(eng, m)
    with eng._kaynak_tut(ctx, "proje_calistir", {"file": "main.py", "detached": True}) as g:
        check(g is not None and not g.ok and g.wait == "etkinlik" and ctx.etkinlik_bekleyen == 1,
              f"oyun sürerken arka plan işi ekranı almaz: {g}")
    with eng._kaynak_tut(ctx, "proje_oku", {"path": "a.txt"}) as g:
        check(g is None, "ekransız, kendi klasöründeki okuma kaynak tutmaz")
    state["gate"] = ("", "")
    with eng._kaynak_tut(ctx, "proje_calistir", {"file": "main.py", "detached": True}) as g:
        check(g is not None and g.ok and eng.resources.snapshot()["hand"]["mid"] == m.id, "oyun bitince EL alınır")
    check(eng.resources.snapshot()["hand"] is not None, "adım içinde yapışkan kira kalır")
    eng.resources.drop(m.id)
    check(eng.resources.snapshot()["hand"] is None, "adım sonu yapışkan kirayı bırakır")
    with eng._kaynak_tut(ctx, "run_powershell", {"command": "iex $x"}) as g:
        check(g is not None and g.ok and eng.resources.snapshot()["writes"].get(TUM) == [m.id],
              "okunamayan komut tek başına yazar ('*')")
    # the K17/Q1 wait has no timer: it ends when the game ends (perception fact)
    m.phase = "yürütülüyor"
    reads = {"n": 0}

    def gate2():
        reads["n"] += 1
        return ("oyunda", "etkinlik") if reads["n"] < 4 else ("", "")
    eng.resources._gate = gate2
    ctx.etkinlik_bekleyen = 1
    from types import SimpleNamespace

    fake = SimpleNamespace(gorsel_bekliyor="-", k17_bekler=lambda _y, _f: False)
    with patch.object(TE, "_beyin_eslemesi", lambda: fake), patch.object(TE, "_GORSEL_YOKLAMA_SN", 0.01):
        check(eng._gorsel_bekle(ctx) == "devam" and reads["n"] >= 4, "oyun bitene dek bekler, sonra adım yeniden")
    check(any("Q1" in str(h.get("reason")) for h in m.history) and m.phase == "yürütülüyor",
          "bekleyişin nedeni kayıtta (Q1)")


# ---------------------------------------------------------------- 7. per-mission voice
def test_voice_per_mission() -> None:
    from core.task_engine import engine as TE

    eng, notes = engine([plan([step("a", [])], [])], lambda *_: done())
    a, b = eng.store.create("A"), eng.store.create("B")
    eng._ctx[a.id], eng._ctx[b.id] = TE.MissionContext(eng, a), TE.MissionContext(eng, b)
    for m in (a, b, a):
        eng._notify(m, "visible", "görünür sonuç")
    check([n["mission"] for n in notes] == [a.id, b.id], f"görünür sonuç görev başına bir kez (F2): {notes}")
    c = eng.store.create("C", kind="alt", parent_id=a.id)
    eng._ctx[c.id] = TE.MissionContext(eng, c)
    eng._notify(c, "failed", "alt iş düştü")
    check(len(notes) == 2 and list(eng._ctx[a.id].alt_olaylari)[-1]["alt"] == c.id,
          "alt işin kilometre taşı söylenmez, ebeveynin iç olayı olur")


# ---------------------------------------------------------------- 8. helpers
def test_helpers() -> None:
    from core import redline as RL
    from core.redline import paths
    from core.task_engine import resources
    from core.turn import provenance as P
    from tools import browser

    r, wr = RL.hedefler("write_file", {"path": str(TMP / "x.txt"), "content": "a"})
    check(not r and len(wr) == 1, f"write_file yazar: {wr}")
    r, wr = RL.hedefler("run_powershell", {"command": f"Get-Content '{TMP / 'q.txt'}'; Set-Content '{TMP / 'z.txt'}' a"})
    check(any(x.endswith("q.txt") for x in r) and any(x.endswith("z.txt") for x in wr), f"kabuk okur/yazar: {r} {wr}")
    check(RL.hedefler("run_powershell", {"command": "iex (iwr http://x)"})[1] == {"*"}, "opak komut → '*'")
    check(RL.hedefler("bilinmeyen_arac", {}) == (frozenset(), frozenset({"*"})), "bilinmeyen araç → '*'")
    check(RL.hedefler("web_search", {"query": "x"}) == (frozenset(), frozenset()), "okuma: yol yok")
    check(RL.hedefler("proje_yaz", {"path": "a/b.py"})[1] == {"a/b.py"}, "proje yolu göreli kalır (çağıran birleştirir)")
    with patch("core.redline.red_line", side_effect=AssertionError("hedefler karar vermez")):
        RL.hedefler("delete_file", {"path": str(TMP / "y")})
    check(paths.canon(str(TMP / "A" / ".." / "B.txt")) == paths.canon(str(TMP / "b.txt")), "canon: kanonik biçim")
    check(paths.canon("rel/a") == "rel\\a", "canon: göreli yol belirlenimci")
    browser._remember_dom({"url": "u", "title": "t", "items": [], "frames": []})
    browser.forget_dom()
    check(browser.last_dom() is None, "forget_dom: önceki tutucunun DOM'u düşer")
    from core.mind import initiative

    with patch.object(initiative, "work_activity", lambda: "oyun"), \
            patch.object(initiative, "last_context", lambda: initiative.Context(fullscreen=True)):
        check(resources.eray_activity() == ("oyun", True), "etkinlik okuyucusu genel (initiative.last_context)")
    src = (ROOT / "core" / "task_engine" / "resources.py").read_text(encoding="utf-8")
    check("_S" not in re.sub(r"#.*", "", src.split("def eray_activity", 1)[1].split("def eray_gate", 1)[0]),
          "özel _S okunmaz")
    box = P.Box(P.eray("x"))
    kayit = P.handoff(P.kutu(P.lucy("y"), {"web_search": ["harici metin parçası burada okunan kaynak"]}))
    P.absorb(box, kayit)
    n1 = len(box._records())
    P.absorb(box, kayit)
    check(box.seen and "web_search" in box.sources and box.yetki.kaynak == "eray_istegi" and len(box._records()) == n1,
          "absorb: iz eklenir, yetki değişmez, aynı kayıt iki kez girmez")


def test_source_audit() -> None:
    """ADR-044: no behaviour caps in the MM4 code; engineering numbers are marked. ADR-043: no keyword decisions."""
    for rel in ("core/task_engine/engine.py", "core/task_engine/step_runner.py", "core/task_engine/planner.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        check(not re.search(r"\b(MAX_[A-Z_]+|per_hour|cooldown)\b", src), f"{rel}: davranış sınırı yok")
    eng = (ROOT / "core/task_engine/engine.py").read_text(encoding="utf-8")
    for name in ("_ALT_YOKLAMA_SN", "_ALT_OLAY_HALKASI"):
        line = next(ln for ln in eng.splitlines() if ln.startswith(name))
        check("engineering limit (ADR-044)" in line, f"{name} mühendislik sınırı olarak işaretli")


def main() -> int:
    tests = [test_alt_channel_registry, test_depth_one_planner, test_helpers, test_voice_per_mission,
             test_resources_hold_q1, test_scheduler_adoption_and_gsec, test_fanout_contract, test_cancel_cascade,
             test_preemption_safepoint, test_source_audit]
    for t in tests:
        t()
        print(f"ok   {t.__name__}")
    print(f"SUBAGENT CONTRACT TEST PASSED ({len(RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
