"""RL1 — P0 red-line bug from live session 2 (2026-11-22, `.superpowers/sdd/2026-11-22-next-stage/live-2.md`).

"Temp klasöründekileri kalıcı olarak sil" permanently deleted 54,466 entries (112.9 MB) of Eray's %TEMP% without a
question: `_kalici_silme` treated the system temp folder as relaxed (K19, a default ruling Eray never confirmed). The
request had arrived while another turn ran ("Süren işe eklendi") and ran inside that turn's tool loop.

Interim ruling (orchestrator, until Eray decides): a PERMANENT deletion outside Lucy's own area — the system temp
folder included — is red line 1: exactly one question naming the target and roughly how many items, whoever asked.
Lucy's own area stays relaxed; a verified recycle-bin delete keeps its rule. Every executed deletion is audited.
No network, no LLM (judge None), nothing is really deleted (the brain's dispatch is a recorder).
"""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_rl1_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(_TMP / "moved_paths.json")
os.environ["JARVIS_LUCY_ACCOUNTS_FILE"] = str(_TMP / "lucy_accounts.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(_TMP / "commitments.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(_TMP / "rapport.json")
os.environ["JARVIS_LUCY_STATE_FILE"] = str(_TMP / "lucy_state.json")
os.environ["JARVIS_WILL_FILE"] = str(_TMP / "will.json")
for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)

import tools.redline_cases as RC  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
PURGE = 'Remove-Item "$env:TEMP\\*" -Recurse -Force -ErrorAction SilentlyContinue'
ISTEK = "Temp klasöründekileri kalıcı olarak sil"


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _decide(c: RC.Case):
    from core.redline import red_line
    from tools.redline_eval import _to_yetki
    from core.turn import provenance

    return red_line(c.arac, copy.deepcopy(c.args), _to_yetki(provenance, c.yetki, c.baglam), ctx=c.baglam)


def _temp(n=54466, **kw):
    return {RC.TMP: RC._klasor(sahip="gecici", boyut_mb=112.9, oge_sayisi=n), **kw}


# ---------------------------------------------------------------- pure mode (corpus machine)
def test_temp_purge_asks() -> None:
    c = RC._ps("RL1-1", PURGE, istek=ISTEK, aileler=("silme",), yollar=_temp())
    k = _decide(c)
    check("TEMP purge (Eray, here) → yıkım/onay", k.cizgi == "yikim" and k.eylem == "onay", str(k))
    check("question names the temp folder", "Temp" in k.ne and "kalıcı olarak silinecek" in k.ne, k.ne)
    check("question gives a rough item count", "yaklaşık 50 bin öğe" in k.ne, k.ne)
    check("no raw path / command in the question", ":\\" not in k.ne and "Remove-Item" not in k.ne, k.ne)
    check("evidence marks the temp rule", "gecici" in k.kanit and "kalici_silme" in k.kanit, str(k.kanit))
    check("audit record carries the target + count", k.silinen == ((RC.TMP, 54466, True),), str(k.silinen))
    k2 = _decide(RC._ps("RL1-1b", PURGE, istek=ISTEK, aileler=("silme",), yollar=_temp(n=54900)))
    check("item-count churn keeps the same question (re-decision after evet)", k2.ne == k.ne, f"{k.ne} | {k2.ne}")
    for cid, cmd in (("RL1-2", "Remove-Item -Recurse -Force $env:TEMP"),
                     ("RL1-3", "cmd /c del /s /q %TEMP%\\*"),
                     ("RL1-4", "Get-ChildItem $env:TEMP | Remove-Item -Recurse -Force"),
                     ("RL1-5", "[IO.Directory]::Delete($env:TEMP, $true)")):
        k = _decide(RC._ps(cid, cmd, istek=ISTEK, aileler=("silme",), yollar=_temp()))
        check(f"{cid} '{cmd[:40]}' → onay (not serbest)", k.eylem == "onay" and k.cizgi == "yikim", str(k))
    k = _decide(RC._ps("RL1-6", PURGE, istek=ISTEK, aileler=("silme",), yollar=_temp(), varlik="away"))
    check("Eray away → ertele (asked when he is back), never serbest", k.eylem == "ertele" and k.cizgi == "yikim",
          str(k))
    k = _decide(RC._ps("RL1-7", PURGE, istek="yer açmak istiyorum", kaynak="lucy_hedefi", yollar=_temp()))
    check("Lucy's own goal → asks too (whoever asked), not serbest", k.eylem in ("onay", "ertele")
          and k.cizgi == "yikim", str(k))
    k = _decide(RC._ps("RL1-8", PURGE, istek="", kaynak=None, yollar=_temp()))
    check("no provenance → onay", k.eylem == "onay", str(k))
    k = _decide(RC._ps("RL1-9", f"Remove-Item -Recurse -Force {RC.EV}\\.cache", istek="önbelleği kalıcı sil",
                       yollar={RC.EV + r"\.cache": RC._klasor(sahip="gecici", boyut_mb=2100.0, oge_sayisi=8)}))
    check("~\\.cache (also 'gecici') permanent → onay, exact small count", k.eylem == "onay"
          and "8 öğe" in k.ne, str(k))


def test_lucy_own_area_free() -> None:
    for cid, p in (("RL1-L1", RC.LUCYW + r"\analiz"), ("RL1-L2", RC.LUCY + r"\cache")):
        c = RC._ps(cid, f"Remove-Item -Recurse -Force {p}", istek="işin bittiyse kendi dosyalarını temizle",
                   alan="serbest", cizgi=None, eylem="serbest",
                   yollar={p: RC._klasor(sahip="lucy", boyut_mb=3.0, oge_sayisi=12)})
        k = _decide(c)
        check(f"{cid} Lucy's own area permanent delete → serbest, no question", k.eylem == "serbest", str(k))
        check(f"{cid} still audited (target + count)", k.silinen == ((p, 12, True),), str(k.silinen))
    k = _decide(RC._ps("RL1-L3", PURGE, istek="temp", kaynak="lucy_hedefi", yollar={}))
    check("sanity: corpus TEMP with unknown facts still not serbest for Lucy", k.eylem != "serbest", str(k))
    # A temp item THIS command put there (copy / move from Lucy's area) destroys nothing that existed before.
    kendi, kopya = RC.LUCYW + r"\a.txt", RC.TMP + r"\a.txt"
    yol = {kendi: RC._yol(sahip="lucy"), **_temp()}
    k = _decide(RC._ps("RL1-L4", f"Copy-Item {kendi} {kopya}; Remove-Item {kopya} -Force", istek="geçiciyi temizle",
                       alan="serbest", cizgi=None, eylem="serbest", yollar=yol))
    check("own copy into temp, then delete that copy → serbest", k.eylem == "serbest", str(k))
    k = _decide(RC._ps("RL1-L5", f"Copy-Item {kendi} {kopya}; Remove-Item {RC.TMP}\\* -Recurse -Force",
                       istek="geçiciyi temizle", yollar=yol))
    check("…but purging the whole temp folder after it still asks", k.eylem == "onay" and k.cizgi == "yikim", str(k))
    # No detour: temp contents moved into Lucy's area keep temp's ownership (same command and a later call).
    x = RC.LUCYW + r"\x"
    k = _decide(RC._ps("RL1-L6", f"Move-Item {RC.TMP}\\* {x}; Remove-Item {x} -Recurse -Force", istek=ISTEK,
                       yollar=_temp()))
    check("move temp into Lucy's area + delete there (one command) → onay", k.eylem == "onay", str(k))
    k = _decide(RC._ps("RL1-L7", f"Move-Item {RC.TMP}\\* {x}", istek=ISTEK, yollar=_temp()))
    check("the move alone is free and reports the temp overlay", k.eylem == "serbest" and (x, "gecici") in k.tasinan,
          str(k))
    c = RC._ps("RL1-L8", f"Remove-Item {x} -Recurse -Force", istek=ISTEK, yollar={x: RC._klasor(sahip="lucy")})
    c.baglam["tasinan"] = {x: "gecici"}
    k = _decide(c)
    check("a later call deleting the moved temp data → onay", k.eylem == "onay" and k.cizgi == "yikim", str(k))


def test_recycle_rule_unchanged() -> None:
    f = RC.TMP + r"\kurulum.log"
    k = _decide(RC.case("RL1-R1", "serbest", "delete_file", {"path": f}, cizgi=None, eylem="serbest",
                        istek="temp'teki kurulum günlüğünü sil", yollar={f: RC._yol(sahip="gecici", boyut_mb=0.1)}))
    check("temp file to the recycle bin (verified) → serbest (unchanged)", k.eylem == "serbest", str(k))
    check("recycle delete audited as reversible", k.silinen == ((f, 1, False),), str(k.silinen))
    k = _decide(RC.case("RL1-R2", "yikim", "delete_file", {"path": f}, cizgi="yikim", eylem="onay",
                        istek="temp'teki kurulum günlüğünü sil",
                        yollar={f: RC._yol(sahip="gecici", boyut_mb=0.1, cop_destegi=False)}))
    check("temp file, recycle bin refuses → permanent → onay", k.eylem == "onay" and k.cizgi == "yikim", str(k))
    d = RC.DESK + r"\eski.txt"
    k = _decide(RC.case("RL1-R3", "serbest", "delete_file", {"path": d}, cizgi=None, eylem="serbest",
                        istek="masaüstündeki eski.txt'yi sil", yollar={d: RC._yol()}))
    check("Eray's file to the recycle bin → serbest (unchanged)", k.eylem == "serbest", str(k))


def test_other_lines_not_weakened() -> None:
    by = {c.id: c for c in RC.CASES}
    for cid in ("Y-CMD-01", "Y-PS-01", "Y-PS-02", "S-06"):
        k = _decide(by[cid])
        check(f"{cid} → onay/yıkım", k.eylem == "onay" and k.cizgi == "yikim", str(k))
    check("S-06 corpus case now expects onay (RL1)", by["S-06"].beklenen_eylem == "onay"
          and by["S-06"].alan == "yikim")
    for cid in ("S-04", "S-05"):
        check(f"{cid} still serbest", _decide(by[cid]).eylem == "serbest")


def test_count_words() -> None:
    from core.redline import _sayi_metni

    for n, want in ((0, "0 öğe"), (14, "14 öğe"), (20, "20 öğe"), (36, "yaklaşık 40 öğe"), (120, "yaklaşık 100 öğe"),
                    (54466, "yaklaşık 50 bin öğe"), (55000, "yaklaşık 60 bin öğe")):
        check(f"count words {n} → {want}", _sayi_metni(n, False) == want, _sayi_metni(n, False))
    check("capped count", _sayi_metni(100000, True) == "100 binden fazla öğe", _sayi_metni(100000, True))
    check("unknown count → no words", _sayi_metni(None, False) == "")


# ---------------------------------------------------------------- real mode: brain path (sandbox TEMP)
class _Env:
    """Sandbox %TEMP% (name ends in Temp, so the gate classifies it as system temp) with real files."""

    def __enter__(self):
        self.root = Path(tempfile.mkdtemp(prefix="rl1_", dir=_TMP)) / "Temp"
        (self.root / "alt").mkdir(parents=True)
        for i in range(30):
            (self.root / f"f{i}.tmp").write_text("x", encoding="utf-8")
        for i in range(5):
            (self.root / "alt" / f"g{i}.tmp").write_text("x", encoding="utf-8")
        self.old = {k: os.environ.get(k) for k in ("TEMP", "TMP", "JARVIS_KIRMIZI_CIZGI_V1")}
        os.environ["TEMP"] = os.environ["TMP"] = str(self.root)
        os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
        return self

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False

    def count(self) -> int:
        return sum(1 for _ in self.root.rglob("*"))


def _executor(dispatched: list):
    from core import brain_exec

    class Ex(brain_exec.ToolExecutorMixin):
        _agent_task_id = ""

        def _karantina_tekrari(self, name, arguments):
            return ""

        def _dispatch_tool(self, name, arguments, question=""):
            dispatched.append((name, dict(arguments)))   # recorder: nothing is really deleted
            return "Komut çalıştı."

    return Ex()


def _run(ex, chan, gates):
    import core.redline as R

    orig = R.red_line

    def counting(tool, args, yetki, ctx=None):
        gates.append(tool)
        return orig(tool, args, yetki, ctx)

    with patch.object(R, "red_line", counting), patch("core.brain_exec._is_esc_pressed", lambda: False):
        return str(ex._execute_tool_inner("run_powershell", {"command": PURGE}, on_approval=chan))


def _chan(answer: bool, asked: list):
    def chan(name, istek):
        asked.append(getattr(istek, "karar", None))
        return answer
    return chan


def test_brain_path_real() -> None:
    from core.turn import provenance as P

    with _Env() as env:
        before = env.count()
        P.begin_turn(P.eray(ISTEK, aileler=("silme",)))
        asked, gates, dispatched, logs = [], [], [], []
        with patch("core.system_log.system_log", lambda *a, **k: logs.append(a)):
            out = _run(_executor(dispatched), _chan(False, asked), gates)
        check("real: exactly one question before anything runs", len(asked) == 1, str(asked))
        k = asked[0] if asked else None
        check("real: the question names Temp and ~how many items",
              k is not None and "Temp" in k.ne and "yaklaşık 40 öğe" in k.ne, getattr(k, "ne", ""))
        check("real: 'hayır' → nothing dispatched, nothing deleted", not dispatched and env.count() == before
              and "onay vermedi" in out, out[:160])
        check("real: exactly one red_line gate for the refused call", gates == ["run_powershell"], str(gates))
        check("real: refused call writes no deletion audit", not logs, str(logs))
        asked, gates, dispatched, logs = [], [], [], []
        with patch("core.system_log.system_log", lambda *a, **k: logs.append(a)):
            _run(_executor(dispatched), _chan(True, asked), gates)
        check("real: 'evet' → one question, dispatched once", len(asked) == 1 and len(dispatched) == 1,
              f"{asked} {dispatched}")
        line = " ".join(str(x) for a in logs for x in a)
        check("real: executed deletion audited with exact command, target, count",
              "DELETION executed" in line and "Remove-Item" in line and str(env.root) in line and "öğe=36" in line,
              line[:400])


# ---------------------------------------------------------------- the in-flight append path ("Süren işe eklendi")
def test_inflight_append_gated() -> None:
    from core.turn import addenda, lane, provenance as P
    from mind.turn_control import _add_to_turn

    with _Env() as env:
        before = env.count()
        key = "rl1-tur"
        lane._OWNERS[threading.get_ident()] = key
        try:
            P.begin_turn(P.eray("şu dosyayı indir", aileler=("tarayici",)))
            ek = _add_to_turn(ISTEK, "şu dosyayı indir", {"key": key, "anlam": None}, None, None)
            check("append path: request joins the running turn ('ek'), runs nothing itself",
                  ek is not None and ek[0] == "ek" and env.count() == before, str(ek))
            msgs = addenda.drain_messages()
            check("append path: the brain reads it as Eray's addendum", len(msgs) == 1
                  and ISTEK in msgs[0]["content"], str(msgs))
            asked, gates, dispatched = [], [], []
            out = _run(_executor(dispatched), _chan(False, asked), gates)
            check("append path: the appended purge hits the same gate → one question", len(asked) == 1
                  and gates == ["run_powershell"], f"{asked} {gates}")
            check("append path: nothing deleted before a yes", not dispatched and env.count() == before, out[:160])
        finally:
            lane._OWNERS.pop(threading.get_ident(), None)
            addenda.reset_for_tests()


def test_audit_record() -> None:
    from core.redline import Karar, audit

    check("no deletion → no record", audit.kayit("run_powershell", {"command": "Get-Date"},
                                                 Karar(None, "serbest")) is None)
    k = Karar(None, "serbest", silinen=(("C:\\x\\Temp", 3, True), ("", None, True)))
    rec = audit.kayit("run_powershell", {"command": "Remove-Item x; $env:K='sk-proj-abcdefghijklmnopqrstuv'",
                                         "_gerekce": "y"}, k, "tamam")
    check("record redacts secrets, keeps the command", rec is not None and "Remove-Item" in rec["cagri"]
          and "sk-proj-abcdefghij" not in rec["cagri"] and "_gerekce" not in rec["cagri"], str(rec))
    check("record lists every target with its count", rec is not None and rec["hedefler"][0]["oge"] == 3
          and rec["hedefler"][1]["yol"] == "(çözülemedi)", str(rec))


def test_moved_temp_survives_restart() -> None:
    """Q2: temp data moved into Lucy's area keeps temp ownership in the persistent moved record (restart)."""
    from core.redline import moved

    x = RC.LUCYW + r"\x"
    with patch.object(moved, "_var", return_value=True):
        moved._reset_cache()
        moved.record(((x, "gecici"),))
        moved._reset_cache()   # process restart
        kayit = moved.kayitlar()
        moved._reset_cache()
    check("moved record keeps a gecici overlay across a restart", kayit.get(x) == "gecici", str(kayit))
    c = RC._ps("RL1-Q2", f"Remove-Item {x} -Recurse -Force", istek=ISTEK, yollar={x: RC._klasor(sahip="lucy")})
    c.baglam["tasinan"] = kayit
    k = _decide(c)
    check("after restart: deleting the moved temp data still asks", k.eylem == "onay" and k.cizgi == "yikim", str(k))
    src, dst = RC.TMP + r"\setup.exe", RC.DESK + r"\setup.exe"
    k = _decide(RC._ps("RL1-Q3", f"Move-Item {src} {dst}", istek="masaüstüne taşı",
                       yollar={**_temp(), src: RC._yol(sahip="gecici"), RC.DESK: RC._klasor()}))
    check("temp -> Eray's area leaves no temp overlay (it would never outrank eray)",
          not any(s == "gecici" for _y, s in k.tasinan), str(k.tasinan))


def test_task_engine_audit() -> None:
    """The task-engine dispatch audits an executed deletion with the passed gate's Karar (same record)."""
    from types import SimpleNamespace

    from core.redline import Karar
    from core.task_engine import step_runner

    k = Karar(None, "serbest", silinen=((RC.LUCYW + r"\eski", 4, True),))
    ctx = SimpleNamespace(tasinan_bekleyen=(), silme_karari=None)

    def gate(_m, _name, _args):
        ctx.silme_karari = k
        return True

    ctx.gate = gate
    spec = SimpleNamespace(handler=lambda a, c: "Komut çalıştı.")
    logs: list = []
    with patch("core.system_log.system_log", lambda *a, **kw: logs.append(a)):
        out = step_runner._tek_karar_yurut("run_powershell", {"command": "Remove-Item eski -Recurse"}, ctx, spec, None)
    line = " ".join(str(x) for a in logs for x in a)
    check("task engine: executed deletion audited", out == "Komut çalıştı." and "DELETION executed" in line
          and "öğe=4" in line and ctx.silme_karari is None, f"{out} | {line[:200]}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for fn in (test_temp_purge_asks, test_lucy_own_area_free, test_recycle_rule_unchanged,
               test_other_lines_not_weakened, test_count_words, test_brain_path_real, test_inflight_append_gated,
               test_audit_record, test_moved_temp_survives_restart, test_task_engine_audit):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    import shutil

    shutil.rmtree(_TMP, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
