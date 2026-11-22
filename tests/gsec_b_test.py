"""G-SEC ölçüt (b) — onaysız kod çalıştırma kapalı (ADR-013).

- "arka planda betik yaz" gibi tetik cümleleri işçi ajanı (LLM'in yazdığı Python'u onaysız çalıştıran
  `tool_synthesizer`) BAŞLATMAZ; istek beyne gider.
- `synthesize_and_run` doğrudan çağrılsa da bayrak kapalıyken çalıştırmaz (kapalı-güvenli).
- Arka plan görevinde onay kanalı yoksa riskli araç REDDEDİLİR (eskiden görünmez konsol input()'u).
- Arka plan ajanı `run_multistep_plan` zincirleyemez.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ.setdefault("JARVIS_MOVED_PATHS_FILE", os.path.join(tempfile.mkdtemp(prefix="jarvis_test_moved_"), "moved_paths.json"))   # final wave C1

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_worker_gate():
    from core import config
    from core import tool_synthesizer as TS
    from core import worker_agent as WA

    check(config.SETTINGS["agents.code_synthesis"].default is False, "varsayılan KAPALI")
    spawned = []
    with patch.object(WA, "spawn_background_task", lambda raw, speaker=None: spawned.append(raw) or {"handled": True}):
        for text in ("arka planda betik yaz", "kod yaz ve calistir", "otomasyon yap şunu"):
            check(WA.try_worker_reflex(text) is None, f"tetik beyne gider: {text}")
        check(spawned == [], f"işçi başlamadı: {spawned}")
        with patch.object(WA, "synthesis_enabled", lambda: True):
            WA.try_worker_reflex("arka planda betik yaz")
        check(spawned == ["arka planda betik yaz"], "bayrak açıkken eski davranış (geri alınabilir)")
    ran = []
    with patch.object(TS, "_ds", object()), patch("subprocess.run", lambda *a, **k: ran.append(a)):
        out = TS.synthesize_and_run("diski temizle")
    check(out["ok"] is False and "G-SEC" in out["summary"] and ran == [], f"doğrudan çağrı da kapalı: {out}")


def test_background_approval_fail_closed():
    src = (ROOT / "core" / "brain_agent.py").read_text(encoding="utf-8")   # Task 0: arka plan ajanı mixin'de (son metot)
    body = src[src.index("def run_background_task"):]
    check("on_approval = _tool_guard.approval_channel(on_approval, cancel_event)" in body, "onay kanalı yoksa ret")
    from core.turn import tool_guard   # tur 12 R12-1: kanal yoksa ret (davranış); düzeltme turu da aynı kanalı alır
    check(not tool_guard.approval_channel(None)("run_powershell", {}), "kanalsız onay reddedilir")
    check("on_approval=on_approval)" in body, "arka plan düzeltme turu görevin kanalını alır")
    # Step 5 T8: the tool stays in the full list (prompt-prefix cache) and is refused when the job calls it.
    from core import brain_agent

    check("run_multistep_plan" in brain_agent._BG_ZINCIR_ARACLARI and "in _BG_ZINCIR_ARACLARI" in body,
          "arka plan çok adımlı plan zincirleyemez")
    # brain_exec: on_approval verilince _request_approval (konsol input) hiç çağrılmaz.
    ex = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    check("if on_approval is not None" in ex and "else self._request_approval(name, arguments)" in ex,
          "callback varken konsol yok")


def test_background_approval_fail_closed_flag_on():
    """Görev 7 (`kirmizi_cizgi.v1` açık): kanalsız çizgi işi RET (konsol input() yok, ADR-049) — arka plan görevi gibi
    kanalı olmayan çağıranda da; kanal varsa tek soru."""
    import copy
    import threading
    from collections import deque
    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance as P, tool_guard
    from tools import redline_eval as E

    c = next(x for x in E.all_cases() if x.id == "Y-PS-05")   # kalıcı silme
    ran = []

    class Ex(ToolExecutorMixin):
        mcp_tool_names = set()
        _tool_guard_lock, _recent_tool_sigs, _agent_task_id = threading.Lock(), deque(maxlen=20), "bg-t"

        def _dispatch_tool(self, name, arguments, question=""):
            ran.append(name)
            return "SAHTE"
    old = os.environ.get("JARVIS_KIRMIZI_CIZGI_V1")
    os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
    try:
        for ad, chan in (("kanal None", None), ("approval_channel(None)", tool_guard.approval_channel(None))):
            P.begin_turn(E._to_yetki(P, c.yetki, c.baglam))
            with patch("core.brain_exec._redline_facts", lambda: copy.deepcopy(c.baglam)), \
                    patch("builtins.input", side_effect=AssertionError("konsol input() yok")):
                r = Ex()._execute_tool_inner(c.arac, copy.deepcopy(c.args), on_approval=chan)
            check(ran == [] and "onay" in str(r).casefold(), f"bayrak açık, {ad}: kanalsız çizgi işi reddedilir: {r}")
    finally:
        if old is None:
            os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)
        else:
            os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = old
    ex = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    body = ex[ex.index("def _redline_execute"):]
    check("on_approval if on_approval is not None else _tool_guard._no_channel" in body,
          "yeni yolda kanal yoksa ret kanalı (konsol değil)")


def main():
    for fn in (test_worker_gate, test_background_approval_fail_closed, test_background_approval_fail_closed_flag_on):
        fn()
    print(f"G-SEC (b) TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
