"""Self-awareness (health slice CL2): pruned code scan, mtime+size gate, capped report, changelog rotation, no
keyword-gated prompt block, on-demand read-only tool `inspect_own_code_changes`. No network, no LLM."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="self_aware_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh(name):
    from core import self_awareness as SA

    d = TMP / name
    proj = d / "proj"
    for rel, text in {
        "core/a.py": "def alpha():\n    return 1\n",
        "web/ui.html": "<p>x</p>\n",
        ".venv/lib/x.py": "def venv_fn(): pass\n",
        ".claude/worktrees/c/core/a.py": "def copy(): pass\n",
        "model/m.js": "var a;\n",
        "data/browser_profile/s.js": "var b;\n",
        "node_modules/p/i.js": "var c;\n",
        "core/__pycache__/a.py": "x = 1\n",
        "notes.txt": "not code\n",
    }.items():
        p = proj / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    SA.CODE_STATE_PATH = d / "state.json"
    SA.CHANGELOG_HISTORY_PATH = d / "changelog.jsonl"
    return SA, proj


def test_paths_never_real():
    from core import self_awareness as SA

    saved = SA.CODE_STATE_PATH, SA.CHANGELOG_HISTORY_PATH
    SA.CODE_STATE_PATH = SA.CHANGELOG_HISTORY_PATH = None
    try:
        for p in (SA._state_path(), SA._changelog_path()):
            check(ROOT not in p.parents, f"test process never writes Lucy's real state: {p}")
    finally:
        SA.CODE_STATE_PATH, SA.CHANGELOG_HISTORY_PATH = saved


def test_walk_prunes():
    SA, proj = _fresh("walk")
    with patch.object(SA, "_git_files", lambda base: None):   # fallback path
        files = SA._code_files(proj)
    check(files == ["core/a.py", "web/ui.html"], f"only code roots, ignored trees pruned: {files}")
    visited = []
    real_walk = os.walk

    def spy(top, *a, **k):
        for root, dirs, fs in real_walk(top, *a, **k):
            visited.append(Path(root).relative_to(proj).as_posix())
            yield root, dirs, fs

    with patch.object(SA, "_git_files", lambda base: None), patch.object(SA.os, "walk", spy):
        SA._code_files(proj)
    bad = [v for v in visited if v.split("/")[0] in (".venv", ".claude", "model", "data", "node_modules")]
    check(not bad, f"never descends into ignored trees: {bad}")


def test_git_scope():
    SA, proj = _fresh("git")
    if shutil.which("git") is None:
        check(SA._git_files(proj) is None, "no git -> fallback")
        return
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    (proj / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    (proj / "ignored").mkdir()
    (proj / "ignored" / "z.py").write_text("x=1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(proj), "add", "core/a.py"], check=True)
    files = SA._git_files(proj)
    check(files is not None and "core/a.py" in files and "web/ui.html" in files,
          f"tracked + untracked-not-ignored code files: {files}")
    check(not any(f.startswith(("ignored/", ".claude/", ".venv/", "model/", "data/", "node_modules/"))
                  for f in files), f"gitignored / dot / data trees excluded: {files}")
    check(SA._git_files(TMP / "nope") is None, "not a repo -> None (fallback)")


def test_inspect_and_gate():
    SA, proj = _fresh("inspect")
    with patch.object(SA, "_git_files", lambda base: None):
        r1 = SA.inspect_codebase(proj)
        check(r1["first"] and not r1["added"] and not r1["modified"] and r1["total"] == 2,
              f"first look = baseline only, nothing reported: {r1}")
        state = json.loads(SA.CODE_STATE_PATH.read_text(encoding="utf-8"))
        check(set(state["hashes"]) == {"core/a.py", "web/ui.html"} and "stat" in state and state.get("ts"),
              f"baseline has hashes + stat + ts: {list(state)}")
        # mtime+size gate: unchanged files are not read again
        reads = []
        real = Path.read_bytes

        def spy(self):
            reads.append(self.name)
            return real(self)

        with patch.object(Path, "read_bytes", spy):
            r2 = SA.inspect_codebase(proj)
        check(not reads and not r2["added"] and not r2["modified"], f"gate skips unchanged files: {reads} {r2}")
        (proj / "core" / "a.py").write_text("def alpha():\n    return 2\n\ndef beta():\n    pass\n", encoding="utf-8")
        (proj / "core" / "b.py").write_text("class Gamma:\n    pass\n", encoding="utf-8")
        (proj / "web" / "ui.html").unlink()
        r3 = SA.inspect_codebase(proj)
    check([x[0] for x in r3["added"]] == ["core/b.py"] and "Gamma" in r3["added"][0][1], f"added: {r3['added']}")
    check([x[0] for x in r3["modified"]] == ["core/a.py"] and "beta" in r3["modified"][0][1],
          f"modified with new symbol: {r3['modified']}")
    check(r3["removed"] == ["web/ui.html"], f"removed: {r3['removed']}")
    log = SA.get_recent_changelog()
    check(len(log) == 1 and "core/b.py" in log[0], f"changelog records the change: {log}")


def test_old_state_noise_not_reported():
    """An old rglob baseline full of .claude/.venv entries must not show up as changes or removals."""
    SA, proj = _fresh("oldstate")
    import hashlib

    h = hashlib.sha256((proj / "core" / "a.py").read_bytes()).hexdigest()
    SA.CODE_STATE_PATH.write_text(json.dumps({"hashes": {"core/a.py": h, ".claude/worktrees/c/core/a.py": "x",
                                                         ".venv/lib/x.py": "y", "web/ui.html": "old"},
                                              "symbols": {}}), encoding="utf-8")
    with patch.object(SA, "_git_files", lambda base: None):
        r = SA.inspect_codebase(proj)
    check(not r["removed"] and not r["added"] and [x[0] for x in r["modified"]] == ["web/ui.html"],
          f"only real code diffs from an old-format baseline: {r}")


def test_cap_and_report():
    SA, proj = _fresh("cap")
    with patch.object(SA, "_git_files", lambda base: None), patch.object(SA, "load_manifest", lambda: {
            "version": "9.9", "updated_at": "t", "capabilities": {"tested": ["sesli sohbet"]}}):
        SA.inspect_codebase(proj)
        n = SA.MAX_REPORTED_FILES + 7
        for i in range(n):
            (proj / "core" / f"n{i:03d}.py").write_text(f"def f{i}(): pass\n", encoding="utf-8")
        out = SA.describe_own_code_changes(proj)
        again = SA.describe_own_code_changes(proj)
    listed = [ln for ln in out.splitlines() if ln.startswith("- yeni core/n")]
    check(len(listed) == SA.MAX_REPORTED_FILES and "(+7 dosya daha)" in out, f"report capped: {len(listed)}")
    check("v9.9" in out and "sesli sohbet" in out, "version + capability inventory in the report")
    low = out.casefold()
    check("kesinlikle" not in low and "deneyelim" not in low and "deme" not in low.split(),
          "no canned instruction text")
    check("bu yana kodda değişiklik yok" in again and "Daha önce kaydedilen" in again,
          f"second look: no new diff, history still known: {again[:300]}")
    entry = json.loads(SA.CHANGELOG_HISTORY_PATH.read_text(encoding="utf-8").splitlines()[-1])
    check(len(entry["added"]) == SA.MAX_REPORTED_FILES and entry["added_more"] == 7, "changelog entry capped")


def test_rotation():
    SA, _proj = _fresh("rotate")
    p = SA.CHANGELOG_HISTORY_PATH
    big = {"ts": "old", "added": [f"f{i}.py: yeni dosya" for i in range(2000)], "modified": []}
    p.write_text("".join(json.dumps(big) + "\n" for _ in range(30)), encoding="utf-8")
    check(p.stat().st_size > SA.CHANGELOG_MAX_BYTES, "fixture above the bound")
    SA.get_recent_changelog()
    lines = p.read_text(encoding="utf-8").splitlines()
    check(p.stat().st_size <= SA.CHANGELOG_MAX_BYTES and lines, f"rotated under the bound: {p.stat().st_size}")
    check(all(len(json.loads(ln)["added"]) <= SA.MAX_REPORTED_FILES for ln in lines), "kept entries capped")
    p.write_text("".join(json.dumps({"ts": str(i), "added": ["a.py: x"]}) + "\n" for i in range(10000)),
                 encoding="utf-8")
    SA._record_changelog_history([("b.py", "yeni dosya")], [])
    lines = p.read_text(encoding="utf-8").splitlines()
    check(len(lines) == SA.CHANGELOG_KEEP_LINES and "b.py" in lines[-1], f"newest lines kept: {len(lines)}")


def test_no_keyword_block():
    from core import self_awareness as SA

    for q in ("sesin nasıl", "durum ne", "kodunda ne değişti", "dosyayı aç", "test edelim"):
        check(SA.format_self_awareness_context(q, []) == "", f"no per-turn keyword-gated block: {q}")
    check(not hasattr(SA, "SELF_QUERY_HINTS"), "keyword list removed")


def test_tool_declared():
    from core.arac import kayit

    a = kayit.get("inspect_own_code_changes")
    check(a is not None and kayit.etki_of("inspect_own_code_changes", {}) == "okuma", "registered, read-only")
    check(kayit.hedefler("inspect_own_code_changes", {}) == frozenset(), "no write targets")
    check("beyin" in a.kanallar and a.grup == "yerlesik", "always offered to the brain (no MCP needed)")
    names = kayit.adlar("beyin")
    legacy = [n for n in names if kayit.get(n).sira < 1000]   # later tasks append more tools (sira 1100s+)
    check(a.sira >= 1000 and all(names.index("inspect_own_code_changes") > names.index(n) for n in legacy),
          "appended after the legacy built-in slots")
    with patch("core.self_awareness.describe_own_code_changes", lambda: "RAPOR"):
        # the report first; her run history (on demand, audit 2026-12-13) follows it
        check(a.yurut({}, kayit.Baglam()).startswith("RAPOR"), "executor calls the report")


def test_tool_reachable():
    """critic C2: a turn about Lucy's own code reaches the tool (understanding family `oz_kod`)."""
    from core.understanding import capabilities as C
    from core.understanding.schema import YETENEKLER, Anlam, Hedef

    check("oz_kod" in YETENEKLER and "oz_kod" in C.CATALOG, "family known to schema and catalog")
    check("oz_kod" in C.prompt_lines(), "family offered to the understanding prompt")
    anlam = Anlam(kime="lucy", anlam="Eray kodunda ne değiştiğini soruyor", guven=0.9,
                  hedefler=(Hedef(eylem="bak", nesne="kendi kodundaki değişiklikler", yetenek="oz_kod"),))
    plan = C.plan_for(anlam)
    check(plan is not None and plan.lane == "tool", f"tool lane, not chat: {plan and plan.lane}")
    check(plan.tools is not None and "inspect_own_code_changes" in plan.tools,
          "explicit tool set (no k=4 ranking) contains inspect_own_code_changes")
    check(plan.route_info()["needs_tools"], "brain sends tool schemas")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    try:
        for t in tests:
            t()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"self_awareness_test: {PASS} checks passed ({len(tests)} tests)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
