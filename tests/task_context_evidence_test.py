"""Focused checks for the background-task facts in `core.brain_context.tasks_context`."""
import contextlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def task(tid, status="completed", title="iş", result="", error="", progress=""):
    return SimpleNamespace(id=tid, status=status, title=title, result=result, error=error, progress=progress)


def jarvis_with(tasks):
    return SimpleNamespace(tasks=SimpleNamespace(list_tasks=lambda: list(tasks)))


def jarvis_with_snapshot(tasks):
    def stale():
        raise AssertionError("lean/full context must use the snapshot when the manager offers one")

    return SimpleNamespace(tasks=SimpleNamespace(list_tasks_snapshot=lambda: list(tasks), list_tasks=stale))


def task_lines(out):
    return [line for line in out.splitlines() if line.startswith("- ")]


def active_kept_older_than_limit():
    from core import brain_context as B

    tasks = [
        task("T1", "running", "eski çalışan", progress="yarı"),
        task("T2", "completed", "eski biten", result="tamam"),
        task("T3", "waiting_approval", "eski onay", progress="Onay bekleniyor: yaz"),
        task("T4", "completed", "yeni biten", result="bitti"),
        task("T5", "failed", "yeni hata", error="bozuldu"),
    ]
    out = B.tasks_context(jarvis_with(tasks), limit=2)
    lines = task_lines(out)
    ids = [line.split()[1] for line in lines]
    check(ids == ["T1", "T3", "T4", "T5"], f"old active tasks + recent history in order, no duplication: {ids}")
    check(out.count("- T1 ") == 1 and out.count("- T3 ") == 1, "active tasks are emitted once")
    check("T2" not in out, "old completed task falls outside the recent window")

    # An active task inside the recent window is not duplicated.
    out2 = B.tasks_context(jarvis_with([task("A", "running", progress="x")]), limit=6)
    check(out2.count("- A ") == 1, "recent active task appears once")


def preview_sources_are_explicit():
    from core import brain_context as B

    tasks = [
        task("F", "failed", "başarısız", result="eski rapor", error="gerçek hata", progress="ilerliyordu"),
        task("R", "running", "çalışan", result="eski rapor", progress="şu an"),
        task("W", "waiting_approval", "onay", result="eski rapor", progress="Onay bekleniyor: araç"),
        task("C", "cancelled", "iptal", result="eski rapor", progress="İptal edildi"),
        task("D", "completed", "biten", result="dosya yazıldı"),
    ]
    out = B.tasks_context(jarvis_with(tasks), limit=6)
    lines = {line.split()[1]: line for line in task_lines(out)}

    check("hata: gerçek hata" in lines["F"], f"failed task labels its error: {lines['F']}")
    check("eski rapor" not in lines["F"] and "ilerliyordu" not in lines["F"],
          "failed task hides stale result and old progress")
    for tid, preview in (("R", "şu an"), ("W", "Onay bekleniyor: araç"), ("C", "İptal edildi")):
        check(f"ilerleme: {preview}" in lines[tid], f"{tid} labels progress: {lines[tid]}")
        check("eski rapor" not in lines[tid], f"{tid} never shows a stale result")
    check("sonuç (işçi raporu; doğrulanmış etki değil): dosya yazıldı" in lines["D"],
          f"worker result is an explicit, unverified report: {lines['D']}")

    empty = B.tasks_context(jarvis_with([]), limit=6)
    check(empty == "", "no background tasks and no missions gives an empty block")


def mission_note_scoped_to_its_jobs():
    from core import brain_context as B
    from core.task_engine import hooks

    orig = hooks.list_lines
    try:
        hooks.list_lines = lambda last=10: ["- M4 [başarısız] iş :: hata"]
        out = B.mission_records_context()
        check(out.startswith("[GÖREV MOTORU İŞLERİ — kayıt]"), "mission record header preserved")
        check("M4" in out and "[başarısız]" in out, "mission record line preserved")
        check("YALNIZ" in out and "iddia etme" in out, "existing mission note contract preserved")
        check("tek kaynak" not in out and "Bir işin durumunu" not in out, "mission note no longer monopolizes all jobs")
        check("görev motoru" in out and "araç sonuçları" in out and "kendi kaydında" in out,
              "mission note is scoped to its own jobs and tool receipts stay separate")
        hooks.list_lines = lambda last=10: []
        check(B.mission_records_context() == "", "no missions: nothing added")
        hooks.list_lines = lambda last=10: ["- M9 [sürüyor] iş"]
        combined = B.tasks_context(jarvis_with([task("T1", "running", progress="x")]), limit=1)
        check("[CANLI ARKA PLAN GÖREVLERİ]" in combined and "[GÖREV MOTORU İŞLERİ — kayıt]" in combined,
              "background tasks and mission records both remain in the combined block")
        check(combined.index("[CANLI ARKA PLAN GÖREVLERİ]") < combined.index("[GÖREV MOTORU İŞLERİ — kayıt]"),
              "existing block order preserved")
    finally:
        hooks.list_lines = orig


def snapshot_is_preferred_with_list_fallback():
    from core import brain_context as B
    from core.task_engine import hooks

    orig = hooks.list_lines
    try:
        hooks.list_lines = lambda last=10: []
        calls = []
        fresh = [task("SNAP", "running", "taze kayıt", progress="canlı"),
                 task("DONE", "completed", "biten", result="tamam")]
        stale = [task("OLD", "completed", "bayat kayıt", result="eski")]
        manager = SimpleNamespace(
            list_tasks_snapshot=lambda: (calls.append("snapshot") or fresh),
            list_tasks=lambda: (calls.append("live") or stale),
        )
        out = B.tasks_context(SimpleNamespace(tasks=manager), limit=2)
        check(calls == ["snapshot"], f"snapshot is read once and list_tasks is not called: {calls}")
        check("- SNAP [running] taze kayıt :: ilerleme: canlı" in out, f"snapshot contents used: {out}")
        check("OLD" not in out, "stale live list is ignored when a snapshot exists")

        fallback = [task("LIVE", "waiting_approval", "canlı liste", progress="onay")]
        out2 = B.tasks_context(jarvis_with(fallback), limit=2)
        check("- LIVE [waiting_approval] canlı liste :: ilerleme: onay" in out2,
              f"managers without a snapshot fall back to list_tasks: {out2}")

        def broken_snapshot():
            raise OSError("snapshot kapandı")

        manager2 = SimpleNamespace(list_tasks_snapshot=broken_snapshot,
                                   list_tasks=lambda: [task("FB", "completed", "yedek", result="tamam")])
        out3 = B.tasks_context(SimpleNamespace(tasks=manager2), limit=2)
        check("- FB [completed] yedek :: sonuç (işçi raporu; doğrulanmış etki değil): tamam" in out3,
              f"a failing snapshot falls back to list_tasks: {out3}")
    finally:
        hooks.list_lines = orig


@contextlib.contextmanager
def lean_isolation(budget, mission_lines, jobs_text=""):
    """Real `lean_context.build`, with every unrelated fact source fixed and a chosen lean budget."""
    from core import brain_context as bc
    from core import config
    from core.turn import lean_context as lc

    def cfg_get(key, *default):
        if key == "prompt.lean_budget_chars":
            return budget
        return config.SETTINGS[key].default

    with contextlib.ExitStack() as st:
        st.enter_context(patch.object(bc, "_now_context", return_value="[ŞU AN]: 14 Aralık 2026 Pazartesi, 08:00 (yerel saat)."))
        st.enter_context(patch.object(bc, "watch_context", return_value=""))
        st.enter_context(patch.object(bc, "jobs_context", return_value=jobs_text))
        st.enter_context(patch.object(bc, "interrupted_line", return_value=""))
        st.enter_context(patch.object(bc, "watch_audio", return_value=""))
        st.enter_context(patch.object(bc, "avoid_line", return_value=""))
        st.enter_context(patch.object(bc, "flow_note", return_value=""))
        st.enter_context(patch.object(lc, "_screen_section", return_value=""))
        st.enter_context(patch.object(lc, "_presence_section", return_value=""))
        st.enter_context(patch.object(lc, "_holds_section", return_value=""))
        st.enter_context(patch.object(lc, "_last_conversation", return_value=[]))
        st.enter_context(patch("core.consciousness.lean_lines", return_value=[]))
        st.enter_context(patch("core.nervous_system.consciousness.failures_line", return_value=""))
        st.enter_context(patch("core.understanding.turn_facts.reading_for", return_value=""))
        st.enter_context(patch("core.understanding.turn_facts.unread_line", return_value=""))
        st.enter_context(patch("core.understanding.turn_facts.unread_texts", return_value=[]))
        st.enter_context(patch("core.understanding.overheard.quoted_texts", return_value=[]))
        st.enter_context(patch("core.understanding.overheard.texts", return_value=[]))
        st.enter_context(patch("core.task_engine.hooks.list_lines",
                               side_effect=lambda last=10: list(mission_lines)[-last:] if last > 0 else []))
        st.enter_context(patch("core.system_log.system_log"))
        st.enter_context(patch("core.config.get", side_effect=cfg_get))
        yield


def real_lean_build_keeps_tasks_under_cut():
    from core.turn import lean_context as lc

    active = [
        task(f"A{i}", "running" if i % 2 else "waiting_approval", f"aktif görev {i}",
             progress=("uzun ilerleme metni " * 12) + str(i))
        for i in range(1, 9)
    ]
    recent = [task("R1", "completed", "biten iş", result="rapor"), task("R2", "failed", "bozuk iş", error="hata")]
    missions = ["- M1 [sürüyor] eski iş", "- M2 [başarısız] iş :: hata", "- M3 [sürüyor] iş", "- M4 [bitti] iş"]
    filler = "[ZAMANLANMIŞ İŞLER]\n" + "- dolgu işi\n" * 120
    with lean_isolation(800, missions, jobs_text=filler):
        parts = lc.build(jarvis_with_snapshot(active + recent), "durum nedir", voice_mode=False,
                         memory_context="", interrupted_context=None)
    block = "\n\n".join(parts)
    lines = block.splitlines()
    from core import brain_context as B

    check("…(kısaltıldı)" in block, "tiny budget really cuts the ordinary output")
    check(B.MISSION_RECORDS_NOTE in block, "cut: mission note stays whole")
    check("[GÖREV MOTORU İŞLERİ — kayıt]" in block, "cut: mission header stays")
    for mission in ("M2", "M3", "M4"):
        check(block.count(f"- {mission} ") == 1, f"cut: mission record {mission} appears once")
    check("- M1 " not in block, "cut: mission limit still windows the mission records")
    for t in active:
        tid = t.id
        found = [ln for ln in lines if ln.startswith(f"- {tid} ")]
        check(len(found) == 1, f"cut: active task {tid} appears exactly once: {found}")
        check(f"[{t.status}]" in found[0] and t.title in found[0],
              f"cut: active task {tid} keeps id, status, title: {found[0]}")
        check("::" not in found[0], f"cut: {tid} uses the compact summary, not the long preview: {found[0]}")
        check(f"ilerleme: {t.progress[:20]}" not in block, f"cut: long preview of {tid} is not duplicated")
    for recent_task, needle in ((recent[0], "sonuç (işçi raporu; doğrulanmış etki değil): rapor"),
                                (recent[1], "hata: hata")):
        found = [ln for ln in lines if ln.startswith(f"- {recent_task.id} ")]
        check(len(found) == 1 and needle in found[0],
              f"cut: recent task detail survives where the budget allows: {found}")
    check("[CANLI ARKA PLAN GÖREVLERİ]" in block and "[CANLI ARKA PLAN GÖREVLERİ — son işler]" in block,
          "cut: both compact active summary and recent-task detail headings survive")


def real_lean_build_keeps_full_detail_without_cut():
    from core.turn import lean_context as lc

    active = [task("A1", "running", "araştırma", progress="ilerleme ayrıntısı"),
              task("A2", "waiting_approval", "onay işi", progress="Onay bekleniyor: araç")]
    recent = [task("D1", "completed", "biten iş", result="dosya yazıldı")]
    missions = ["- M1 [sürüyor] iş"]
    with lean_isolation(6000, missions):
        parts = lc.build(jarvis_with_snapshot(active + recent), "durum nedir", voice_mode=False,
                         memory_context="", interrupted_context=None)
    block = "\n\n".join(parts)
    check("…(kısaltıldı)" not in block, "normal budget: no cut")
    for t in active:
        full = f"- {t.id} [{t.status}] {t.title} :: ilerleme: {t.progress}"
        check(block.count(full) == 1, f"no cut: full active detail kept once: {full}")
        check(block.count(f"- {t.id} ") == 1, f"no cut: active {t.id} is not duplicated by a compact summary")
    check("- D1 [completed] biten iş :: sonuç (işçi raporu; doğrulanmış etki değil): dosya yazıldı" in block,
          "no cut: recent full detail kept")
    check("- M1 [sürüyor] iş" in block and "[GÖREV MOTORU İŞLERİ — kayıt]" in block,
          "no cut: mission record kept")


def _tool_jarvis(tasks):
    from core.brain_exec import ToolExecutorMixin

    class _B(ToolExecutorMixin):
        def __init__(self):
            self.tasks = tasks
            self._agent_task_id = ""

    return _B()


def legacy_start_uses_one_fresh_snapshot_with_evidence():
    from core.brain_exec import _BEKLEME_NOTU

    rec = task("T5", "running", "taze iş", progress="Başlatıldı")
    fresh = [task("T5", "running", "taze iş", progress="tarama %40"),
             task("T4", "completed", "biten", result="eski rapor")]
    calls = []

    def snapshot():
        calls.append("snapshot")
        return list(fresh)

    def stale():
        raise AssertionError("start must use one fresh snapshot, not the live list")

    def submit(prompt, title="", provenance=None):
        calls.append(("submit", prompt, title))
        return rec

    b = _tool_jarvis(SimpleNamespace(submit=submit, list_tasks_snapshot=snapshot, list_tasks=stale))
    with patch("core.task_engine.enabled", lambda: False):
        out = b._dispatch_legacy("start_background_task", {"task_prompt": "uzun iş", "title": "taze iş"})

    check(calls.count("snapshot") == 1, f"start reads the fresh snapshot once: {calls}")
    check(("submit", "uzun iş", "taze iş") in calls, f"submit still gets prompt/title: {calls}")
    check(out.startswith("Arka plan görevi başlatıldı -> ID: T5 | Başlık: taze iş\n"),
          f"start keeps the ID/title prefix: {out}")
    check("- T5 [running] taze iş :: ilerleme: tarama %40" in out,
          f"start emits the matching task_line with live state/evidence: {out}")
    check("kuyruğa alındı" not in out and "sadece kuyruğa alır" not in out,
          f"start no longer claims it only queued work: {out}")
    check(_BEKLEME_NOTU in out and "uygulama/Jarvis kapanırsa" in out
          and "kendiliğinden devam etmez" in out and "sonuç uydurma" in out,
          f"start keeps the shutdown limitation and nonwaiting warning: {out}")


def legacy_start_fast_terminal_snapshot_wins():
    for status, extra, needle in (
        ("completed", {"result": "rapor bitti"}, "sonuç (işçi raporu; doğrulanmış etki değil): rapor bitti"),
        ("failed", {"error": "ağ koptu"}, "hata: ağ koptu"),
    ):
        rec = task("T6", "running", "hızlı iş", progress="Başlatıldı")
        fresh = task("T6", status, "hızlı iş", progress="Başlatıldı", **extra)
        calls = []

        def snapshot(_fresh=[fresh], _calls=calls):
            _calls.append("snapshot")
            return list(_fresh)

        def stale():
            raise AssertionError("start must not read the live list when a snapshot exists")

        manager = SimpleNamespace(submit=lambda prompt, title="", provenance=None, _rec=rec: _rec,
                                  list_tasks_snapshot=snapshot, list_tasks=stale)
        b = _tool_jarvis(manager)
        with patch("core.task_engine.enabled", lambda: False):
            out = b._dispatch_legacy("start_background_task", {"task_prompt": "hızlı", "title": "hızlı iş"})

        check(out.startswith("Arka plan görevi başlatıldı -> ID: T6 | Başlık: hızlı iş\n"),
              f"fast-terminal {status}: prefix preserved: {out}")
        check(f"- T6 [{status}] hızlı iş :: {needle}" in out,
              f"fast-terminal {status}: fresh terminal evidence is reported: {out}")
        check("[running]" not in out and "ilerleme: Başlatıldı" not in out,
              f"fast-terminal {status}: stale running state is not reported: {out}")
        check(calls == ["snapshot"], f"fast-terminal {status}: snapshot read once: {calls}")


def legacy_start_fallback_registers_without_snapshot_records():
    rec = SimpleNamespace(id="T8", title="yalnız başlat", status="running")
    manager = SimpleNamespace(submit=lambda prompt, title="", provenance=None: rec)
    b = _tool_jarvis(manager)
    with patch("core.task_engine.enabled", lambda: False):
        out = b._dispatch_legacy("start_background_task", {"task_prompt": "iş", "title": "yalnız başlat"})
    check(out.startswith("Arka plan görevi başlatıldı -> ID: T8 | Başlık: yalnız başlat\n"),
          f"fallback keeps the ID/title prefix: {out}")
    check("- T8 [running] yalnız başlat" in out, f"fallback has a minimal registration line: {out}")

    rec2 = task("T9", "running", "kısmi iş", progress="Başlatıldı")
    manager2 = SimpleNamespace(
        submit=lambda prompt, title="", provenance=None: rec2,
        list_tasks=lambda: [SimpleNamespace(id="T9", title="kısmi iş")],
    )
    b2 = _tool_jarvis(manager2)
    with patch("core.task_engine.enabled", lambda: False):
        out2 = b2._dispatch_legacy("start_background_task", {"task_prompt": "iş", "title": "kısmi iş"})
    check("- T9 [running] kısmi iş" in out2,
          f"partial record falls back to the submitted registration: {out2}")

    def broken_snapshot():
        raise OSError("snapshot kapandı")

    rec3 = task("T10", "running", "yedek liste")
    fresh3 = task("T10", "completed", "yedek liste", result="tamam")
    manager3 = SimpleNamespace(submit=lambda prompt, title="", provenance=None: rec3,
                               list_tasks_snapshot=broken_snapshot, list_tasks=lambda: [fresh3])
    b3 = _tool_jarvis(manager3)
    with patch("core.task_engine.enabled", lambda: False):
        out3 = b3._dispatch_legacy("start_background_task", {"task_prompt": "iş", "title": "yedek liste"})
    check("- T10 [completed] yedek liste :: sonuç (işçi raporu; doğrulanmış etki değil): tamam" in out3,
          f"snapshot failure falls back to list_tasks for fresh evidence: {out3}")


def legacy_list_reuses_task_evidence_and_keeps_old_active():
    from core.task_engine import hooks

    old_active = task("T1", "running", "eski aktif", progress="hâlâ sürüyor")
    old_done = task("T2", "completed", "eski biten", result="eski sonuç")
    recent = [
        task(f"R{i}", "failed" if i % 2 else "completed", f"yeni {i}",
             result=f"sonuç {i}", error=f"hata {i}")
        for i in range(1, 11)
    ]
    calls = []

    def snapshot():
        calls.append("snapshot")
        return [old_active, old_done, *recent]

    def stale():
        raise AssertionError("list must use the snapshot, not the live list")

    b = _tool_jarvis(SimpleNamespace(list_tasks_snapshot=snapshot, list_tasks=stale))
    with patch.object(hooks, "list_lines", return_value=["- M1 [sürüyor] motor işi"]):
        out = b._dispatch_legacy("list_background_tasks", {})
    lines = out.splitlines()
    check(calls == ["snapshot"], f"list reads one snapshot and not live list: {calls}")
    check(lines[0] == "- T1 [running] eski aktif :: ilerleme: hâlâ sürüyor",
          f"old active task stays listed with progress evidence: {lines[:2]}")
    check("- R1 [failed] yeni 1 :: hata: hata 1" in lines,
          f"failed task line includes its error: {lines}")
    check("- R2 [completed] yeni 2 :: sonuç (işçi raporu; doğrulanmış etki değil): sonuç 2" in lines,
          f"completed task line includes its unverified worker result: {lines}")
    check("T2" not in out, "old completed task outside newest 10 is omitted")
    check(len([ln for ln in lines if ln.startswith("- T") or ln.startswith("- R")]) == 11,
          f"old active + newest 10, no duplicates: {lines}")
    check(lines[-1] == "- M1 [sürüyor] motor işi", f"engine mission lines stay appended: {lines}")

    partial = SimpleNamespace(id="T9", title="kısmi", status="running")
    manager2 = SimpleNamespace(list_tasks=lambda: [partial])
    b2 = _tool_jarvis(manager2)
    with patch.object(hooks, "list_lines", return_value=[]):
        out2 = b2._dispatch_legacy("list_background_tasks", {})
    check("- T9 [running] kısmi ::" in out2, f"partial records do not crash list: {out2}")

    empty_manager = SimpleNamespace(list_tasks=lambda: [])
    b3 = _tool_jarvis(empty_manager)
    with patch.object(hooks, "list_lines", return_value=[]):
        empty = b3._dispatch_legacy("list_background_tasks", {})
    check(empty == "Şu an arka planda kayıtlı görev yok.", f"empty list message preserved: {empty}")
    with patch.object(hooks, "list_lines", return_value=["- M2 [sürüyor] yalnız motor"]):
        only_engine = b3._dispatch_legacy("list_background_tasks", {})
    check(only_engine == "- M2 [sürüyor] yalnız motor",
          f"engine-only list is not replaced by the empty message: {only_engine}")


def main():
    active_kept_older_than_limit()
    preview_sources_are_explicit()
    mission_note_scoped_to_its_jobs()
    snapshot_is_preferred_with_list_fallback()
    real_lean_build_keeps_tasks_under_cut()
    real_lean_build_keeps_full_detail_without_cut()
    legacy_start_uses_one_fresh_snapshot_with_evidence()
    legacy_start_fast_terminal_snapshot_wins()
    legacy_start_fallback_registers_without_snapshot_records()
    legacy_list_reuses_task_evidence_and_keeps_old_active()
    print(f"TASK CONTEXT EVIDENCE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
