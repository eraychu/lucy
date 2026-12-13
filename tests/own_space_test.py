"""core/own_space.py (Y2 T0): temp root under tests, real-mode resolution (fail closed), escape refused, no delete
API, atomic index under threads, forget moves the diary only, prompt line titles-only and bounded, install hook.
Offline: temp dirs only; the real Recycle Bin and %LOCALAPPDATA%\\Lucy are never touched."""
from __future__ import annotations

import importlib.machinery
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="own_space_test_"))
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(_TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(_TMP / "idx" / "lucy_alan_index.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "t.db")
(_TMP / "alan").mkdir()

from core import data_paths, own_space  # noqa: E402
from core.redline import paths  # noqa: E402

FAILS: list[str] = []
REAL_LUCY = os.path.normcase(str(paths.real_roots()["lucy_alani"]))
REAL_EXISTED = os.path.exists(REAL_LUCY)


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _fresh() -> Path:
    r = _TMP / "alan"
    shutil.rmtree(r, ignore_errors=True)
    r.mkdir()
    Path(os.environ["JARVIS_LUCY_ALAN_INDEX"]).unlink(missing_ok=True)
    own_space._reset_for_tests()
    return r


def test_temp_root() -> None:
    r = own_space.root()
    check("temp root under tests", r is not None and os.path.normcase(str(r)) == os.path.normcase(str(_TMP / "alan")))
    check("temp root never the real lucy_alani", os.path.normcase(str(r)) != REAL_LUCY)
    saved = os.environ.pop("JARVIS_LUCY_ALAN_DIR")
    try:
        r2 = own_space.root()
        check("no env -> per-process scratch, not the real root",
              r2 is not None and os.path.normcase(str(r2)) != REAL_LUCY
              and str(tempfile.gettempdir()).lower() in str(r2).lower())
    finally:
        os.environ["JARVIS_LUCY_ALAN_DIR"] = saved


def test_real_mode_resolution() -> None:
    fake = _TMP / "Local" / "Lucy"
    real = paths.real_roots()
    real["lucy_alani"] = str(fake)
    with patch.object(data_paths, "real_data", lambda: True), patch.object(data_paths, "under_tests", lambda: False), \
            patch.object(paths, "real_roots", lambda: dict(real)):
        own_space._reset_for_tests()
        check("real mode: lucy_alani root", own_space.root() == fake, str(own_space.root()))
        own_space._reset_for_tests()
        with patch.dict(os.environ, {"JARVIS_ALAN_KOK": str(Path.home() / "Documents" / "Lucy")}):
            check("real mode: configured root outside lucy roots -> fail closed", own_space.root() is None)
        own_space._reset_for_tests()
        with patch.dict(os.environ, {"JARVIS_ALAN_KOK": "relative\\Lucy"}):
            check("real mode: relative root refused", own_space.root() is None)
    own_space._reset_for_tests()
    check("real-mode fake root never created", not fake.exists())


def _junction(link: Path, target: Path) -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode == 0 and link.exists()


def test_escape_refused() -> None:
    r = _fresh()
    outside = _TMP / "eray_klasoru"
    outside.mkdir(exist_ok=True)
    check("inside: own file", own_space.inside(r / own_space.ESERLER / "a.md"))
    check("inside: root itself is not inside", not own_space.inside(r))
    check("inside: .. escape refused", not own_space.inside(r / own_space.ESERLER / ".." / ".." / "x"))
    w = own_space.works_dir(create=True)
    (w / "siir.md").write_text("x", encoding="utf-8")
    check("mark: .. slug refused", own_space.mark("..\\..\\eray_klasoru", "bitti") is False)
    check("mark: unknown slug refused", own_space.mark("yok", "bitti") is False)
    try:
        own_space.mark("siir.md", "belki")
        check("mark: bad status raises", False)
    except ValueError:
        check("mark: bad status raises", True)
    # a junction planted as the diary folder pointing at Eray's folder: no write lands there
    if _junction(r / own_space.GUNLUK, outside):
        check("junction: inside() refuses", not own_space.inside(r / own_space.GUNLUK / "x.md"))
        res = own_space.write_diary("bugün güzeldi", now=1_800_000_000.0)
        check("junction: write_diary refused", res is None and not any(outside.iterdir()), str(res))
        os.rmdir(r / own_space.GUNLUK)   # removes the junction only
    else:
        print("[SKIP] junction test (mklink unavailable)")


def test_no_delete_api() -> None:
    src = (ROOT / "core" / "own_space.py").read_text(encoding="utf-8")
    bad = [t for t in ("unlink(", "rmtree", "os.remove", "rmdir", "Remove-Item", "shutil") if t in src]
    check("own_space has no delete/overwrite primitive", not bad, str(bad))
    public = [n for n in dir(own_space) if not n.startswith("_") and callable(getattr(own_space, n))]
    check("no delete-like public API", not [n for n in public if any(k in n.lower() for k in
                                                                      ("delete", "remove", "sil", "wipe"))], str(public))


def test_diary_append_and_redact() -> None:
    _fresh()
    t = 1_800_000_000.0
    p1, s1 = own_space.write_diary("Sabah müzik dinledim.", now=t)
    p2, s2 = own_space.write_diary("Akşam anahtar sk-ABCDEFGHIJKLMNOPQRSTUV gördüm.", now=t + 60)
    txt = p1.read_text(encoding="utf-8")
    check("diary: same day -> same file, distinctive name",
          p1 == p2 and own_space.DIARY_RE.match(p1.name) is not None, p1.name)
    check("diary: append keeps earlier text", "Sabah müzik dinledim." in txt and s2 > s1)
    check("diary: secrets redacted", "sk-ABCDEF" not in txt and "[gizli:" in txt)
    check("diary: empty text writes nothing", own_space.write_diary("   ", now=t) is None)
    idx = own_space.index()
    check("index: diary size recorded", idx["gunluk"].get(p1.stem.split(" ")[-1], {}).get("boyut") == s2, str(idx))
    check("index lives outside the root", not own_space.inside(own_space.index_path()))
    check("index version key is not schema_version", "v" in idx and "schema_version" not in idx)
    with patch.dict(os.environ, {"JARVIS_ALAN_V1": "0"}):
        check("fuse off: no diary write", own_space.write_diary("x", now=t) is None)


def test_threads_atomic() -> None:
    _fresh()
    w = own_space.works_dir(create=True)
    for i in range(6):
        (w / f"eser{i}.md").write_text("icerik", encoding="utf-8")
    errs: list = []

    def run(i: int) -> None:
        try:
            for j in range(5):
                own_space.write_diary(f"satir {i}-{j}", now=1_800_000_000.0 + j)
                own_space.mark(f"eser{i}.md", "bitmedi" if j % 2 else "bitti", gorev=f"g{i}")
        except Exception as exc:  # noqa: BLE001 — test collects any thread failure
            errs.append(repr(exc))

    ts = [threading.Thread(target=run, args=(i,)) for i in range(6)]
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    raw = json.loads(Path(os.environ["JARVIS_LUCY_ALAN_INDEX"]).read_text(encoding="utf-8"))
    diary = own_space.diary_file(1_800_000_000.0).read_text(encoding="utf-8")
    check("threads: no errors", not errs, str(errs[:2]))
    check("threads: index valid with all works", len(raw["eserler"]) == 6 and all(
        e["gorev"] == f"g{e['ad'][-1]}" and e["durum"] == "bitti" for e in raw["eserler"].values()), str(raw))
    check("threads: all 30 diary entries present", all(f"satir {i}-{j}" in diary for i in range(6) for j in range(5)))


def test_scan_reconcile() -> None:
    r = _fresh()
    w = own_space.works_dir(create=True)
    (w / own_space.work_folder_name("Yağmur")).mkdir()
    (w / "Not defteri.md").write_text("gizli metin", encoding="utf-8")
    d = own_space.scan()
    check("scan: new work without mission = bitti", all(e["durum"] == "bitti" for e in d["eserler"].values())
          and len(d["eserler"]) == 2, str(d))
    check("scan: prefix stripped from title", any(e["ad"] == "Yağmur" for e in d["eserler"].values()))
    check("work folder name: distinctive and path-safe",
          own_space.work_folder_name('a/b:c') == "Lucy - a b c" and own_space.work_folder_name("Lucy - x") == "Lucy - x")
    check("mark: existing work", own_space.mark("Lucy - Yağmur", "bitmedi", gorev="m1"))
    shutil.rmtree(w / "Lucy - Yağmur")   # test cleanup of its own temp fixture
    d = own_space.scan()
    check("scan: vanished work leaves the index", "Lucy - Yağmur" not in d["eserler"])
    (r / own_space.ARSIV).mkdir()
    (r / own_space.ARSIV / "linkler.md").write_text("x", encoding="utf-8")
    check("scan: archive listed", own_space.scan()["arsiv"] == ["linkler.md"])


def test_prompt_line() -> None:
    r = _fresh()
    check("prompt: empty space", own_space.prompt_line().endswith("henüz boş"), own_space.prompt_line())
    own_space.write_diary("ICERIK_GIZLI_GUNLUK", now=1_800_000_000.0)
    w = own_space.works_dir(create=True)
    (w / "Lucy - Yarım şiir").mkdir()
    (w / "Lucy - Yarım şiir" / "siir.md").write_text("ICERIK_GIZLI_ESER", encoding="utf-8")
    own_space.mark("Lucy - Yarım şiir", "bitmedi", gorev="m9")
    line = own_space.prompt_line()
    check("prompt: titles + status", "Yarım şiir (bitmedi)" in line and "günlük 1 gün" in line, line)
    check("prompt: never content", "ICERIK_GIZLI" not in line)
    check("prompt: carries the root", str(r) in line)
    for i in range(60):
        (w / f"Lucy - uzun bir eser adı numara {i:02d} ve daha da uzun").mkdir()
    own_space.invalidate()
    line = own_space.prompt_line()
    check("prompt: bounded", len(line) <= own_space._SATIR_MAX, str(len(line)))
    check("prompt: counts the rest", "eserler 61" in line, line)
    (w / "yeni.md").write_text("x", encoding="utf-8")
    check("prompt: new file seen without explicit invalidate", "eserler 62" in own_space.prompt_line())
    with patch.dict(os.environ, {"JARVIS_ALAN_V1": "0"}):
        check("fuse off: empty prompt line", own_space.prompt_line() == "")


def test_forget_diary() -> None:
    r = _fresh()
    own_space.write_diary("dün", now=1_800_000_000.0)
    w = own_space.works_dir(create=True)
    (w / "eser.md").write_text("kalsın", encoding="utf-8")
    bin_dir = _TMP / "fake_bin"
    bin_dir.mkdir(exist_ok=True)
    calls: list = []

    def bad(p: str) -> str:
        calls.append(p)
        return "DOĞRULANAMADI: hâlâ yerinde"

    check("forget: unverified bin reported", own_space.forget_diary(recycle=bad) == "unverified")
    check("forget: index kept after unverified bin", own_space.index()["gunluk"] != {})

    def good(p: str) -> str:
        calls.append(p)
        shutil.move(p, str(bin_dir / Path(p).name))
        return f"SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — {p}"

    check("forget: verified bin", own_space.forget_diary(recycle=good) == "binned")
    check("forget: only the diary folder was binned",
          [Path(c).name for c in calls] == [own_space.GUNLUK] * 2 and (w / "eser.md").exists())
    check("forget: index diary map cleared, works kept",
          own_space.index()["gunluk"] == {} and "eser.md" in own_space.scan()["eserler"])
    check("forget: nothing left -> none", own_space.forget_diary(recycle=good) == "none")
    own_space.write_diary("yine", now=1_800_000_000.0)
    with patch("tools.local.delete_file", side_effect=AssertionError("real bin touched")):
        check("forget: scratch process never uses the real bin", own_space.forget_diary() == "skipped")
        from memory import retention

        out = retention.forget_everything(clear_gist=False)
        check("retention: real path reports gunluk", out.get("gunluk") == "skipped", str(out.get("gunluk")))
        out2 = retention.forget_everything(db_path=_TMP / "other.db", clear_gist=False)
        check("retention: test db_path never forgets the diary", "gunluk" not in out2)
    check("forget: diary still there after skipped", (r / own_space.GUNLUK).is_dir())
    from core import brain_exec

    for g, want in (("unverified", "DOĞRULANAMADI"), ("binned", "Geri Dönüşüm Kutusu")):
        with patch.object(retention, "forget_everything", lambda **_k: {"messages": 2, "gunluk": g}):
            msg = brain_exec.forget_all_memory_tool()
        check(f"forget tool reports the diary result ({g})", want in msg and "toplam 2" in msg, msg)


def test_self_open() -> None:
    r = _fresh()
    p = r / own_space.GUNLUK / "Lucy Günlüğü 2027-01-15.md"
    own_space.note_self_open(str(p))
    own_space.note_self_open(str(_TMP / "elsewhere.txt"))
    check("self-open: own path remembered once", own_space.self_opened(str(p)) and not own_space.self_opened(str(p)))
    check("self-open: outside path ignored", not own_space.self_opened(str(_TMP / "elsewhere.txt")))


def test_install() -> None:
    own_space._reset_for_tests()
    seen: list = []
    mods = {}
    for name in ("core.mind.own_works", "perception.own_space_watch"):
        m = types.ModuleType(name)
        m.__spec__ = importlib.machinery.ModuleSpec(name, None)
        m.install = (lambda n=name: seen.append(n))
        mods[name] = m
    with patch.dict(sys.modules, mods):
        own_space.install()
        own_space.install()
    check("install: verbs every call, watcher once",
          seen.count("core.mind.own_works") == 2 and seen.count("perception.own_space_watch") == 1, str(seen))
    own_space._reset_for_tests()
    own_space.install()   # modules absent (T3/T4 not merged): no error
    check("install: absent modules are fine", True)


def main() -> int:
    for t in (test_temp_root, test_real_mode_resolution, test_escape_refused, test_no_delete_api,
              test_diary_append_and_redact, test_threads_atomic, test_scan_reconcile, test_prompt_line,
              test_forget_diary, test_self_open, test_install):
        t()
    check("real %LOCALAPPDATA%\\Lucy untouched", os.path.exists(REAL_LUCY) == REAL_EXISTED)
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{'OK' if not FAILS else 'FAIL'}: own_space_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
