"""Frozen step-5 contracts (T2): signatures later tasks code against in parallel (U, T3+T8, T4a/b, MM2-MM5, T9).

Changing anything here is a cross-task interface change: say so in the task notes; tests/loop_fuse_test.py pins the
shapes against the code, and the merged-tree suite catches drift.

1. Loop fuse (`core/loop_fuse.py`) - ONE shape for the brain turn, background task, step runner, engine and research
   (no adapter layer):
       signature(tool, args) -> str              outcome(tool, result) -> Outcome(ok, status, iz)
       Verdict(karar: "devam"|"yontem_degistir"|"dur", neden: str = "", kanit: tuple = ())
       message(v: Verdict) -> str                ("" for devam; model-facing system note, not Lucy's words)
       Fuse(scope: str, *, parent: Fuse | None = None)
           .check() -> Verdict                   tripped self/ancestor -> dur (loop safepoints)
           .before(tool, args) -> Verdict         dur = do not run the call
           .after(tool, args, result) -> Verdict  yontem_degistir: append message(v) to the tool output
           .progress(kind, key) -> None           kind in loop_fuse.PROGRESS_KINDS
           .checkpoint(state_fp, method_fp="") -> Verdict
           .trip(neden="") -> Verdict             e.g. llm_gateway.RunawayLoop
           .state() -> dict / Fuse.restore(d, *, parent=None, scope="") -> Fuse   (mission JSON field `fuse`)
       loop_fuse.ROOT                             process-wide total fuse; mission fuses use parent=ROOT;
                                                  sub-agents Fuse(f"alt:{cid}", parent=<root mission fuse>)
   Research: `tools.research.arastir(soru, baglam="", cancel_event=None, *, fuse: Fuse | None = None, llm=None,
   search=None, reader=None)`; the caller passes `Fuse("arastirma", parent=<mission/turn fuse>)`; default is a fresh
   `Fuse(research.FUSE_PURPOSE)`.
   The fuse never owns the quarantine check: `_KARANTINA_IMZALARI` stays in `brain_exec._execute_tool_inner`.

2. Mission control (`core/task_engine/hooks.py`): `kontrol(is_id: str, eylem: str) -> str` with eylem in
   KONTROL_EYLEMLERI. Callers: soul/self_control, soul/veto_gate (U). The returned text is a tool-result-style
   Turkish line read by `core.tool_result.classify`: plain text = done; "YAPILMADI — ..." = not done (blocked);
   "BULUNAMADI: ..." = no such open job (empty). It never raises for a runtime condition; an eylem outside
   KONTROL_EYLEMLERI is a programming error (ValueError). T9/MM5 replace the stub body, not the signature.

3. Engine constructor (`core/task_engine/engine.Engine.__init__`), keyword-only additions and their owners. Existing
   kwargs stay as they are (T4b drops `max_minutes`). A task that adds one uses exactly this name and meaning.

4. Bus payloads for the step-5 topics (core/nervous_system/event_bus.py; every payload carries v=1).
"""
from __future__ import annotations

FUSE_API: dict[str, tuple[str, ...]] = {
    # method -> parameter names (without self); pinned by tests/loop_fuse_test.py
    "check": (),
    "before": ("tool", "args"),
    "after": ("tool", "args", "result"),
    "progress": ("kind", "key"),
    "checkpoint": ("state_fp", "method_fp"),
    "trip": ("neden",),
    "state": (),
    "restore": ("d", "parent", "scope"),
}
FUSE_FUNCS: dict[str, tuple[str, ...]] = {
    "signature": ("tool", "args"),
    "outcome": ("tool", "result"),
    "message": ("v",),
}
VERDICT_FIELDS = ("karar", "neden", "kanit")
OUTCOME_FIELDS = ("ok", "status", "iz")

KONTROL_EYLEMLERI = ("beklet", "devam_et", "vazgec", "oncele")

# name -> (owner task, contract). Types are by duck shape (no import cycles; the owners define the classes).
ENGINE_KWARGS: dict[str, tuple[str, str]] = {
    "scheduler": ("MM2", "MissionScheduler | None: submit/acquire/release/yield_slot/preempt_check/set_priority/"
                         "chain/list/recover; None = Engine builds its own"),
    "resources": ("MM4", "ResourceCoordinator | None (core/task_engine/resources.py): need/hold/drop/abort_hand/"
                         "snapshot; None = process-wide coordinator"),
    "fuse_root": ("T4b", "loop_fuse.Fuse | None: parent of every mission fuse; None = loop_fuse.ROOT"),
    "progress_judge": ("T4b", "Callable[[Mission], str] | None -> 'surdur'|'vazgec'; None = mission_critic role"),
    "hands": ("LJ", "Callable[[MissionContext, dict, Fuse], str] | None: a root mission's GUI hands (`ekranda_yap`, "
                    "12-16 long jobs); None = core/task_engine/gui.run (the live turn's executor in long mode)"),
    "backlog_judge": ("MM2", "Callable[[list[dict]], dict | str | None] | None (hooks, not an Engine kwarg): Lucy's "
                             "ONE batched backlog review (after the greeting / on Eray's return / a parent failing): "
                             "{'kararlar': [{id, karar: surdur|yeniden|baska_yolla|birak|sor, neden, yaklasim, soru}], "
                             "'soz': str}; None = mission_recover role"),
}

EVENTS: dict[str, tuple[str, ...]] = {
    "SIGORTA": ("v", "kapsam", "karar", "neden"),
    "GOREV": ("v", "mid", "is_id", "durum", "kind", "oncelik", "parent_id"),
    "SUREC_OLAYI": ("v", "pid", "ad", "ust", "yol", "ts"),
    "KANIT": ("v", "mid", "kanit_id", "tur", "sonuc"),
}
