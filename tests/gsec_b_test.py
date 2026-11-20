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
    check('"run_multistep_plan")' in body or "\"run_multistep_plan\"" in body, "arka plan çok adımlı plan zincirleyemez")
    # brain_exec: on_approval verilince _request_approval (konsol input) hiç çağrılmaz.
    ex = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    check("if on_approval is not None" in ex and "else self._request_approval(name, arguments)" in ex,
          "callback varken konsol yok")


def main():
    for fn in (test_worker_gate, test_background_approval_fail_closed):
        fn()
    print(f"G-SEC (b) TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
