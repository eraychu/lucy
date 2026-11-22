"""Store hardening (health slice CD2): preferences, commitments, agent_journal, memory_gist."""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="stores_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def test_preferences():
    import copy

    from core import preferences as P

    check(P.PATH is None, "prefs path resolves through data_paths")
    check(Path(tempfile.gettempdir()) in P._path().parents and "lucy_test_data" in str(P._path()),
          f"test process never touches data/preferences.json: {P._path()}")
    pristine = copy.deepcopy(P.DEFAULTS)
    P.PATH = TMP / "prefs.json"
    P._cache.update(sig=None, data=None)
    check(P.set("watch.poll_sec", 9.0) and P.get("watch.poll_sec") == 9.0, "set/get round trip")
    check(P.set("browser.stats.chrome", 3), "nested set")
    check(P.DEFAULTS == pristine, "set() never mutates module DEFAULTS")
    live = P.load()
    live["watch"]["poll_sec"] = -1
    live["browser"]["stats"]["edge"] = 99
    check(P.get("watch.poll_sec") == 9.0 and "edge" not in P.get("browser.stats"), "load() returns a copy")
    sub = P.get("browser.stats")
    sub["opera"] = 5
    check("opera" not in P.get("browser.stats"), "get() of a dict returns a copy")
    check(P.reset() and P.get("watch.poll_sec") == pristine["watch"]["poll_sec"]
          and P.get("browser.stats") == {}, "reset() restores pristine defaults")
    check(P.DEFAULTS == pristine, "reset() leaves DEFAULTS pristine")
    # Concurrent writers: every key lands (lock around load/modify/save).
    errs = []

    def w(i):
        try:
            for j in range(10):
                P.set(f"conc.k{i}_{j}", j)
        except (AssertionError, OSError, ValueError) as e:
            errs.append(e)

    ts = [threading.Thread(target=w, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    on_disk = json.loads(P.PATH.read_text(encoding="utf-8"))
    check(not errs and len(on_disk.get("conc", {})) == 60, f"60 concurrent sets all persisted: {len(on_disk.get('conc', {}))}")
    check(not list(TMP.glob("prefs.json*.tmp")) and not (TMP / "prefs.tmp").exists(), "no tmp leftovers")
    # Env routing
    P.PATH = None
    P._cache.update(sig=None, data=None)
    with patch.dict(os.environ, {"JARVIS_PREFS_FILE": str(TMP / "env_prefs.json")}):
        P.set("tts.fish_state", "x")
        check((TMP / "env_prefs.json").is_file(), "JARVIS_PREFS_FILE honoured")
    P._cache.update(sig=None, data=None)
    # Unread guard: a transient read failure of an existing prefs file never lets set() overwrite it.
    P.PATH = TMP / "prefs_locked.json"
    P._cache.update(sig=None, data=None)
    P.PATH.write_text(json.dumps({"tts": {"fish_voice_id": "PAID-ID"}}), encoding="utf-8")
    with patch.object(type(P.PATH), "read_text", side_effect=PermissionError("locked")):
        check(P.get("tts.fish_voice_id", "") == "", "unreadable prefs fall back to defaults for readers")
        check(P.set("ses.audio_mode", "speakers") is False, "set() refuses while the file is unread")
        check(P.remember_browser("chrome") == "", "habit update is a no-op while unread")
    raw = json.loads(P.PATH.read_bytes().decode("utf-8"))
    check(raw == {"tts": {"fish_voice_id": "PAID-ID"}}, f"unread prefs file untouched: {raw}")
    check(P.get("tts.fish_voice_id") == "PAID-ID" and P.set("ses.audio_mode", "speakers"),
          "next access reads the file and writes resume")
    check(json.loads(P.PATH.read_text(encoding="utf-8"))["tts"]["fish_voice_id"] == "PAID-ID", "id kept")
    # Corrupt prefs: read_json keeps a .corrupt copy, then saving is allowed.
    P.PATH = TMP / "prefs_bad.json"
    P._cache.update(sig=None, data=None)
    P.PATH.write_text("{broken", encoding="utf-8")
    check(P.set("ses.audio_mode", "headphones"), "corrupt prefs can be replaced")
    check(list(TMP.glob("prefs_bad.corrupt-*.json")), "corrupt prefs backed up first")
    # Path switch with a missing file never serves the previous path's cache.
    P.PATH = TMP / "prefs_a.json"
    P._cache.update(sig=None, data=None)
    P.set("watch.poll_sec", 1.5)
    P.PATH = TMP / "missing_b.json"
    check(P.get("watch.poll_sec") == P.DEFAULTS["watch"]["poll_sec"], "cache keyed by path even when missing")
    P._cache.update(sig=None, data=None)
    # CLI that writes a paid clone id runs with real data
    src = (ROOT / "tools" / "fish_voice.py").read_text(encoding="utf-8")
    main = src[src.index('if __name__ == "__main__":'):]
    check('_os.environ["JARVIS_REAL_DATA"] = "1"' in main, "fish_voice CLI writes real prefs")


def test_commitments_unread_guard():
    from core.mind import commitments as C

    store = TMP / "c_unread.json"
    t = 10_000_000.0
    store.write_text(json.dumps({"items": [{"id": "is1", "goal": "eski iş", "created": t, "status": "açık",
                                            "updated": t}]}, ensure_ascii=False), encoding="utf-8")
    C.reset_for_tests(str(store))
    C._LOADED["v"] = False
    with patch.object(C, "_now", return_value=t + 5):
        with patch.object(type(store), "read_text", side_effect=PermissionError("locked")):
            C.begin("yeni iş", task_id="t1", now=t + 5)
            check(not C._LOADED["v"] and C._LOADED["unread"], "transient read error leaves store unread")
            raw = json.loads(store.read_bytes().decode("utf-8"))
            check([x["id"] for x in raw["items"]] == ["is1"], f"unread store was not overwritten: {raw}")
        jobs = C.open_jobs(now=t + 6)
    goals = sorted(j["is"] for j in jobs)
    check(goals == ["eski iş", "yeni iş"], f"after the retry the file job and the in-memory job merge: {jobs}")
    check(len({j["is_id"] for j in jobs}) == 2, f"ids stay unique after merge: {jobs}")
    saved = json.loads(store.read_text(encoding="utf-8"))
    check(len(saved["items"]) == 2, "merged ledger saved")

    bad = TMP / "c_bad.json"
    bad.write_text("{not json", encoding="utf-8")
    C.reset_for_tests(str(bad))
    C._LOADED["v"] = False
    C.begin("iş", task_id="t2", now=t)
    baks = list(TMP.glob("c_bad.json.*.bak"))
    check(len(baks) == 1 and baks[0].read_text(encoding="utf-8") == "{not json",
          f"corrupt store kept as a timestamped .bak: {baks}")
    check(json.loads(bad.read_text(encoding="utf-8"))["items"][0]["goal"] == "iş", "writes resume after backup")
    check(not list(TMP.glob("c_bad*.tmp")), "no tmp leftovers")


def test_agent_journal():
    from memory import agent_journal as J

    J.BASE = TMP / "undo"
    files = []
    for i in range(8):
        f = TMP / f"f{i}.txt"
        f.write_text(f"orig{i}", encoding="utf-8")
        files.append(f)
    ts = [threading.Thread(target=J.snapshot, args=(str(f), "job1")) for f in files]
    [t.start() for t in ts]
    [t.join() for t in ts]
    tdir = J._task_dir("job1")
    entries = J._load_map(tdir)
    check(len(entries) == 8 and len({e["backup"] for e in entries}) == 8,
          f"8 parallel snapshots -> 8 unique backups in the map: {len(entries)}")
    check(all((tdir / e["backup"]).is_file() for e in entries), "every backup file exists")
    for f in files:
        f.write_text("broken", encoding="utf-8")
    check(J.rollback("job1") == 8, "rollback restores all")
    check(all(f.read_text(encoding="utf-8") == f"orig{i}" for i, f in enumerate(files)), "content restored")
    J.cleanup("job1")
    check(J.touched("job1") == 0, "cleanup")


def test_memory_gist():
    from core import memory_gist as G

    check("lucy_test_data" in str(G.GIST_PATH) or os.getenv("JARVIS_GIST_FILE"),
          f"a test process never writes Lucy's real gist tail: {G.GIST_PATH}")
    G.GIST_PATH = TMP / "gist.jsonl"
    errs = []

    def writer():
        for i in range(80):
            G.append_turn("user", f"satır {i}")

    def reader():
        try:
            for _ in range(80):
                s = G.snippet()
                check(s == "" or s.startswith("[SON KONUŞMA ÖZETİ]"), "snippet well formed")
        except (AssertionError, OSError, ValueError) as e:
            errs.append(e)

    ts = [threading.Thread(target=writer), threading.Thread(target=reader)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check(not errs, f"concurrent read during writes: {errs}")
    check(G.snippet().count("\n") == G._SNIPPET_LINES, "snippet shows the last N lines")
    check(not list(TMP.glob("gist.jsonl*.tmp")), "no gist tmp leftovers")


def main():
    test_preferences()
    test_commitments_unread_guard()
    test_agent_journal()
    test_memory_gist()
    print(f"STORES ATOMIC TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
