"""core/play/notes.py: her per-game pages. Path escapes refused (titles, index entries, a planted junction), atomic writes
(no temp leftovers, old page intact on failure), bounded read plus the "longer" fact, exe index and step lengths, and
that nothing but her `write` ever puts text into a page. Temp folders only.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.play import notes  # noqa: E402


class Space:
    """Point notes._base at a temp games folder."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Lucy Notları"
        self.d = self.root / notes.FOLDER

        def base(create=False):
            if create:
                self.d.mkdir(parents=True, exist_ok=True)
            return self.d

        self.p = patch.object(notes, "_base", base)
        self.p.start()
        return self

    def __exit__(self, *a):
        self.p.stop()
        self.tmp.cleanup()


def test_write_read_roundtrip_and_index():
    with Space() as s:
        assert notes.page_for("C:\\Games\\Foo.exe") is None
        out = notes.write("C:\\Games\\Foo.exe", "Foo Oyunu", "Esc durduruyor.", "yaz")
        assert out.startswith("Not yazıldı")
        pg = notes.page_for("foo.EXE")
        assert pg and pg["title"] == "Foo Oyunu" and pg["file"] == "Foo Oyunu.md" and pg["size"] > 5
        assert (s.d / "Foo Oyunu.md").read_text(encoding="utf-8") == "Esc durduruyor.\n"
        text, fact = notes.read_bounded("foo.exe", 8000)
        assert text.startswith("Esc durduruyor") and fact == ""
        idx = json.loads((s.d / notes.INDEX).read_text(encoding="utf-8"))
        assert list(idx["exes"]) == ["foo.exe"] and idx["exes"]["foo.exe"]["page"] == "Foo Oyunu.md"


def test_append_adds_dated_line_and_keeps_old_text():
    with Space() as s:
        notes.write("a.exe", "A", "ilk satır", "yaz")
        notes.write("a.exe", "A", "ikinci", "ekle", now=0)
        t = (s.d / "A.md").read_text(encoding="utf-8")
        assert t.startswith("ilk satır\n") and "- 1970-01-01" in t and t.rstrip().endswith("ikinci")


def test_title_cannot_escape_the_folder():
    with Space() as s:
        for bad in ("..\\..\\evil", "../../evil", "C:\\evil", "a/b", "..", "...", "con", "nul.md", "x:y*z?"):
            notes.write("a.exe", bad, "x", "yaz")
        outside = [p for p in s.root.rglob("*") if p.is_file() and s.d not in p.parents]
        assert outside == []
        assert all(p.parent == s.d for p in s.d.rglob("*") if p.is_file())
        assert notes.safe_title("..") is None and notes.safe_title("con") is None
        assert notes.safe_title("..\\..\\evil") == "evil"
        assert notes.safe_title("a" * 200) == "a" * 60


def test_index_entry_pointing_outside_is_not_read():
    with Space() as s:
        notes.write("a.exe", "A", "x", "yaz")
        (s.root / "secret.md").write_text("gizli", encoding="utf-8")
        idx = json.loads((s.d / notes.INDEX).read_text(encoding="utf-8"))
        idx["exes"]["a.exe"]["page"] = "..\\secret.md"
        (s.d / notes.INDEX).write_text(json.dumps(idx), encoding="utf-8")
        assert notes.page_for("a.exe") is None and notes.read_full("a.exe") is None
        idx["exes"]["a.exe"]["page"] = "C:\\Windows\\win.ini"
        (s.d / notes.INDEX).write_text(json.dumps(idx), encoding="utf-8")
        assert notes.read_full("a.exe") is None


def test_planted_junction_page_is_refused():
    with Space() as s:
        s.d.mkdir(parents=True)
        target = Path(s.tmp.name) / "outside"
        target.mkdir()
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(s.d / "Hile.md"), str(target)],
                           capture_output=True)
        if r.returncode != 0:
            print("  (junction could not be created here; sub-check skipped)")
            return
        out = notes.write("a.exe", "Hile", "x", "yaz")
        assert out.startswith("Not yazılmadı") and list(target.iterdir()) == []


def test_atomic_write_leaves_no_temp_and_failure_keeps_old_page():
    with Space() as s:
        notes.write("a.exe", "A", "eski", "yaz")
        with patch.object(os, "replace", side_effect=OSError("disk")):
            try:
                notes.write("a.exe", "A", "yeni", "yaz")
            except OSError:
                pass
        assert (s.d / "A.md").read_text(encoding="utf-8") == "eski\n"
        assert [p.name for p in s.d.iterdir() if p.name.startswith(".tmp_")] == []
        notes.write("a.exe", "A", "yeni", "yaz")
        assert (s.d / "A.md").read_text(encoding="utf-8") == "yeni\n"
        assert [p.name for p in s.d.iterdir() if p.name.startswith(".tmp_")] == []


def test_bounded_read_says_when_the_page_is_longer():
    with Space():
        notes.write("a.exe", "A", "x" * 500, "yaz")
        text, fact = notes.read_bounded("a.exe", 100)
        assert len(text) == 100 and "501" in fact and "100" in fact
        assert notes.read_bounded("yok.exe", 100) == ("", "")
        assert len(notes.read_full("a.exe")) == 501


def test_refusals_are_facts_and_write_nothing():
    with Space() as s:
        assert notes.write("", "A", "x", "yaz").startswith("Not yazılmadı")
        assert notes.write("a.exe", "A", "", "yaz").startswith("Not yazılmadı")
        assert notes.write("a.exe", "A", "x", "sil").startswith("Not yazılmadı")
        assert notes.write("a.exe", "A", "x" * (notes.WRITE_MAX + 1), "yaz").startswith("Not yazılmadı")
        assert not s.d.exists() or not [p for p in s.d.iterdir()]


def test_unavailable_own_space_is_a_fact():
    with patch.object(notes, "_base", lambda create=False: None):
        assert notes.write("a.exe", "A", "x", "yaz").startswith("Not yazılmadı")
        assert notes.page_for("a.exe") is None and notes.read_bounded("a.exe", 10) == ("", "")
        notes.record_step_len("a.exe", 3.0)
        assert notes.step_len("a.exe") is None


def test_step_lengths_median_keep_and_summary_fact():
    with Space():
        assert notes.summary_fact("a.exe") == "Bu oyun için notun yok. Adım uzunluğu ölçülmedi."
        for v in (4.0, 6.0, 5.0):
            notes.record_step_len("a.exe", v)
        notes.record_step_len("a.exe", -1)
        notes.record_step_len("a.exe", "x")
        assert notes.step_len("a.exe") == 5.0
        for _ in range(40):
            notes.record_step_len("a.exe", 2.0)
        d = notes._base()
        idx = json.loads((d / notes.INDEX).read_text(encoding="utf-8"))
        assert len(idx["exes"]["a.exe"]["step_secs"]) == notes.STEP_KEEP
        notes.write("a.exe", "A", "x", "yaz")
        f = notes.summary_fact("a.exe")
        assert "notun var: A" in f and "2.0 sn" in f
        assert notes.page_for("a.exe")["title"] == "A"


def test_record_step_len_never_touches_a_page():
    with Space() as s:
        notes.write("a.exe", "A", "benim notum", "yaz")
        before = (s.d / "A.md").read_bytes()
        notes.record_step_len("a.exe", 3.3)
        assert (s.d / "A.md").read_bytes() == before


def test_no_code_path_writes_page_text_except_write():
    src = open(notes.__file__, encoding="utf-8").read()
    assert src.count("_atomic(page,") == 1


def main() -> int:
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
