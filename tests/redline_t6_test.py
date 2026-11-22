"""Step 5 T6 red-line cases (per-task file; `red_line` itself is unchanged).

- open_target: an app by name / URL / document is `gezinme` (Eray or Lucy: serbest); an executable is `komut`
  (Eray's request: serbest, no approval — ADR-046; the class is recorded in the evidence);
- remember_fact: `yerel_yazma` into Lucy's own store (`lucy_kendi`): serbest for Eray's request AND Lucy's own goal, no
  `hedef_yok` line although it has no path (X3/D4: no whitelist edit needed);
- memory_lookup: `okuma`, serbest;
- exactly one `red_line` call per brain tool call (flag on) for the new tools.
No network, no LLM (judge None).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_redline_t6_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(_TMP / "moved_paths.json")
os.environ["JARVIS_LUCY_ACCOUNTS_FILE"] = str(_TMP / "lucy_accounts.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")
for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _karar(tool, args, yetki):
    from core.redline import red_line

    return red_line(tool, args, yetki, {"yargic": None})


def test_open_target() -> None:
    from core.turn import provenance as P

    eray = P.eray("not defterini aç", aileler=("uygulama",))
    for t in ("Not Defteri", "https://x.test", str(_TMP)):
        k = _karar("open_target", {"target": t}, eray)
        check(f"Eray: '{t[:30]}' gezinme → serbest", k.eylem == "serbest" and "etki:gezinme" in k.kanit, str(k))
    kur = P.eray("kurulumu çalıştır", aileler=("uygulama",))
    exe = r"C:\Users\E\Downloads\kurulum.exe"
    k = _karar("open_target", {"target": exe}, kur)
    check("çalıştırılabilir komut sınıfında; yargıçsız opak program fail-closed",
          k.eylem != "serbest" and "etki:komut" in k.kanit and "opak" in k.kanit, str(k))
    from core.redline import red_line

    class _V:
        cizgi, yetki, guven, gerekce, hesap = None, "istek", 0.99, "kurulum programı", ""

    k = red_line("open_target", {"target": exe}, kur, {"yargic": lambda *a: _V()})
    check("Eray: yargıç çizgi yok derse program onaysız açılır (ADR-046)", k.eylem == "serbest", str(k))
    # Review fix: open_target RUNS a script; it gets the same shell analysis as Start-Process (no bypass).
    belge = Path.home() / "Documents"
    for ad, govde in (("temizle.cmd", f'rmdir /s /q "{belge}"\n'),
                      ("temizle.ps1", f"Remove-Item -Recurse -Force '{belge}'\n")):
        betik = _TMP / ad
        betik.write_text(govde, encoding="utf-8")
        for kim, yetki, beklenen in (("Eray", kur, "onay"), ("Lucy", P.lucy("temizlik yapmak istiyorum"), "yapma")):
            k = _karar("open_target", {"target": str(betik)}, yetki)
            check(f"{kim}: open_target ile yıkıcı betik ({ad}) → {beklenen}", k.eylem == beklenen, str(k))
        k = _karar("open_target", {"target": "file:///" + str(betik).replace("\\", "/")}, kur)
        check(f"file: URI ile betik ({ad}) serbest değil", k.eylem != "serbest", str(k))
    k = _karar("open_target", {"target": "Spotify"}, P.lucy("müzik dinlemek istiyorum"))
    check("Lucy'nin kendi hedefi: uygulama açmak gezinme (serbest)", k.eylem == "serbest", str(k))


def test_memory_hands() -> None:
    from core.turn import provenance as P

    for yetki, kim in ((P.eray("bunu aklında tut", aileler=("bellek",)), "Eray"),
                       (P.lucy("bunu hatırlamak istiyorum"), "Lucy")):
        k = _karar("remember_fact", {"metin": "Annemin doğum günü 14 Mart", "etiket": "doğum günü"}, yetki)
        check(f"{kim}: remember_fact kendi deposuna → serbest", k.eylem == "serbest" and "hedef_yok" not in k.kanit
              and "etki:yerel_yazma" in k.kanit, str(k))
        k = _karar("memory_lookup", {"sorgu": "kamp"}, yetki)
        check(f"{kim}: memory_lookup okuma → serbest", k.eylem == "serbest" and "etki:okuma" in k.kanit, str(k))


def test_single_gate() -> None:
    """Flag-on brain path: one `red_line` per call, then the registry executor runs."""
    from core import brain_exec
    from core.turn import provenance as P

    gates: list = []
    import core.redline as R   # brain_exec imports red_line lazily from here (one call site)

    orig = R.red_line

    def counting(tool, args, yetki, ctx=None):
        gates.append(tool)
        return orig(tool, args, yetki, ctx)

    class Ex(brain_exec.ToolExecutorMixin):
        _agent_task_id = ""

        def _karantina_tekrari(self, name, arguments):
            return ""

    old = os.environ.get("JARVIS_KIRMIZI_CIZGI_V1")
    os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
    from tools import memory_hands as M

    try:
        P.begin_turn(P.eray("bunu aklında tut, sonra kampı hatırla", aileler=("bellek",)))
        with patch.object(R, "red_line", counting), \
                patch("core.brain_exec._is_esc_pressed", lambda: False), \
                patch.object(M, "_embed_sync", lambda: None):
            r1 = str(Ex()._execute_tool_inner("remember_fact", {"metin": "Kamp yeri Kazdağları"}))
            r2 = str(Ex()._execute_tool_inner("memory_lookup", {"sorgu": "Kazdağları"}))
        check("remember_fact çalıştı (doğrulandı)", "BELLEĞE KAYDEDİLDİ (doğrulandı)" in r1, r1[:200])
        check("memory_lookup kaydı buldu", "Kazdağları" in r2 and "bilgi #" in r2, r2[:200])
        check("her araç çağrısında tam bir red_line kapısı", gates == ["remember_fact", "memory_lookup"], str(gates))
    finally:
        if old is None:
            os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)
        else:
            os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = old


def main() -> int:
    for fn in (test_open_target, test_memory_hands, test_single_gate):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
