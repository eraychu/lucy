"""Batch text writer: write_files (tools/write_batch.py, exposed by tools/local.py).

No network, no LLM. All files live in throw-away folders under the temp directory.
"""
from __future__ import annotations

import builtins
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:
    os.environ.pop(_k, None)
_LOGS = tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or _LOGS
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_LOGS) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_LOGS) / "moved_paths.json")

from tools import local  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def _make_base() -> Path:
    candidate = Path(tempfile.mkdtemp(prefix="wbatch_"))
    try:
        probe = candidate / "probe"
        probe.mkdir()
        probe.rmdir()
        return candidate
    except OSError:
        # Some restricted Windows sandboxes allow mkdtemp itself but deny children inside it.
        shutil.rmtree(candidate, ignore_errors=True)
        fallback = ROOT / f".wbatch_test_{uuid.uuid4().hex[:8]}"
        fallback.mkdir()
        return fallback


BASE = _make_base()


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(name: str) -> Path:
    d = BASE / (name + "_" + uuid.uuid4().hex[:6])
    d.mkdir(parents=True)
    return d


def expected_bytes(content: str) -> bytes:
    return content.replace("\n", os.linesep).encode("utf-8")


def test_five_exact_files() -> None:
    folder = BASE / "five_new"
    items = [
        {"path": "bir.txt", "content": "merhaba\ndünya\n"},
        {"path": "iki.md", "content": "# Başlık\n\nİçerik.\n"},
        {"path": "uc.json", "content": '{"a": 1}\n'},
        {"path": "dort.csv", "content": "a,b\n1,2\n"},
        {"path": "bes.txt", "content": "tek satır"},
    ]
    res = local.write_files(items, str(folder))
    check("five: all-ok head is verified", res.startswith("Başarılı (doğrulandı): 5 dosya"), res[:160])
    check("five: folder created", folder.is_dir())
    for item in items:
        target = folder / item["path"]
        check(f"five: {item['path']} exists with exact translated bytes",
              target.is_file() and target.read_bytes() == expected_bytes(item["content"]))
        check(f"five: result names {item['path']} with verified success",
              f"'{target}': yazıldı (doğrulandı, {len(item['content'])} karakter)" in res, res)
    check("five: no extra files", sorted(p.name for p in folder.iterdir()) == sorted(i["path"] for i in items))
    check("five: every result line is verified", res.count("yazıldı (doğrulandı") == 5, res)


def test_partial_failure_and_no_retry() -> None:
    folder = fresh("partial")
    keep = folder / "keep.txt"
    keep.write_text("OLD", encoding="utf-8")
    writes: list[Path] = []
    real_written = local._written

    def spy_written(target: Path, content: str, tail: bool = False) -> bool:
        writes.append(target)
        return real_written(target, content, tail)

    items = [
        {"path": "new1.txt", "content": "bir\n"},
        {"path": "keep.txt", "content": "SHOULD NOT OVERWRITE"},
        {"path": "bad.exe", "content": "x"},
        {"path": ".env", "content": "SECRET=never"},
        {"path": "sub/evil.txt", "content": "nested"},
        {"path": "obj.txt", "content": 123},
        {"path": "new2.txt", "content": "iki\n"},
    ]
    with patch.object(local, "_written", side_effect=spy_written):
        res = local.write_files(files=items, folder=str(folder))
    check("partial: head is KISMEN", res.startswith("KISMEN: 2 dosya yazıldı (doğrulandı)"), res[:180])
    check("partial: new1 written", (folder / "new1.txt").read_bytes() == expected_bytes("bir\n"))
    check("partial: new2 written", (folder / "new2.txt").read_bytes() == expected_bytes("iki\n"))
    check("partial: existing file untouched", keep.read_text(encoding="utf-8") == "OLD")
    check("partial: blocked targets not created",
          not (folder / "bad.exe").exists() and not (folder / ".env").exists()
          and not (folder / "sub").exists() and not (folder / "obj.txt").exists())
    check("partial: folder has only expected files",
          sorted(p.name for p in folder.iterdir()) == ["keep.txt", "new1.txt", "new2.txt"])
    check("partial: each success read back once (no retry)",
          sorted(str(p) for p in writes) == sorted([str(folder / "new1.txt"), str(folder / "new2.txt")]),
          str(writes))
    check("partial: per-item results include success and error",
          "yazıldı (doğrulandı, 4 karakter)" in res and "HATA — content metin olmalı" in res
          and "ATLANDI —" in res and "keep.txt" in res, res)

    # A pure prevalidation failure must not create the requested folder.
    never = BASE / "never_created"
    res2 = local.write_files([{"path": ".env", "content": "x"}, {"path": "bad.exe", "content": "x"},
                              {"path": "../escape.txt", "content": "x"}], str(never))
    check("partial: all-refused call creates no folder", not never.exists())
    check("partial: all-refused call names all items and does not claim success",
          "hiçbir dosya yazılmadı" in res2 and "(doğrulandı)" not in res2 and "bad.exe" in res2, res2)

    # Write-time I/O error on one item must not hide the sibling success.
    folder_io = BASE / "io_partial"
    real_open = builtins.open

    def flaky_open(path, *args, **kwargs):
        if str(path).endswith("fail.txt"):
            raise OSError("disk full (test)")
        return real_open(path, *args, **kwargs)

    res3 = None
    with patch("tools.write_batch.open", side_effect=flaky_open, create=True):
        res3 = local.write_files([{"path": "ok.txt", "content": "ok"},
                                  {"path": "fail.txt", "content": "fail"}], str(folder_io))
    check("io: partial I/O error is KISMEN", res3.startswith("KISMEN: 1 dosya yazıldı (doğrulandı)"), res3)
    check("io: sibling wrote, failed target absent",
          (folder_io / "ok.txt").read_text(encoding="utf-8") == "ok" and not (folder_io / "fail.txt").exists())
    check("io: failed item is marked HATA", "HATA — yazma hatası" in res3, res3)

    # A failure after the new file was opened must remove the half-written file, not leave a corrupt target.
    folder_half = BASE / "io_half"

    class HalfWriter:
        def __init__(self, inner):
            self.inner = inner
            self.handle = None

        def __enter__(self):
            self.handle = self.inner.__enter__()
            return self

        def write(self, data):
            self.handle.write(data[:1])
            self.handle.flush()
            raise OSError("disk full after partial write (test)")

        def __exit__(self, *exc):
            return self.inner.__exit__(*exc)

    def half_open(path, *args, **kwargs):
        inner = real_open(path, *args, **kwargs)
        return HalfWriter(inner) if str(path).endswith("half.txt") else inner

    with patch("tools.write_batch.open", side_effect=half_open, create=True):
        res5 = local.write_files([{"path": "ok.txt", "content": "ok"},
                                  {"path": "half.txt", "content": "partial"}], str(folder_half))
    check("io: mid-write failure is KISMEN", res5.startswith("KISMEN: 1 dosya yazıldı (doğrulandı)"), res5)
    check("io: half-written file is cleaned up", not (folder_half / "half.txt").exists()
          and (folder_half / "ok.txt").read_text(encoding="utf-8") == "ok", res5)
    check("io: mid-write failure is marked HATA", "HATA — yazma hatası" in res5, res5)

    # A failed open must not unlink a different file that appeared at the target concurrently.
    folder_race = BASE / "io_race"
    folder_race.mkdir()
    race_keep = folder_race / "race.txt"

    def racing_fail_open(path, *args, **kwargs):
        if str(path).endswith("race.txt"):
            race_keep.write_text("OTHER", encoding="utf-8")
            raise OSError("sharing violation (test)")
        return real_open(path, *args, **kwargs)

    with patch("tools.write_batch.open", side_effect=racing_fail_open, create=True):
        res6 = local.write_files([{"path": "race.txt", "content": "mine"}], str(folder_race))
    check("io: failed open leaves concurrently appeared target untouched",
          res6.startswith("HATA:") and "yazma hatası" in res6 and race_keep.read_text(encoding="utf-8") == "OTHER", res6)

    # Read-back mismatch is reported honestly and never retried.
    folder_unv = BASE / "unverified"
    calls: list[Path] = []

    def bad_written(target: Path, content: str, tail: bool = False) -> bool:
        calls.append(target)
        return False

    with patch.object(local, "_written", side_effect=bad_written):
        res4 = local.write_files([{"path": "u.txt", "content": "abc"}], str(folder_unv))
    check("verify: mismatch head is DOĞRULANAMADI", res4.startswith("DOĞRULANAMADI:"), res4)
    check("verify: item line is honest and file was attempted once",
          "DOĞRULANAMADI —" in res4 and "Yazdım" in res4 and len(calls) == 1 and (folder_unv / "u.txt").is_file(),
          res4)


def test_duplicates() -> None:
    folder = BASE / "dups"
    res = local.write_files([
        {"path": "a.txt", "content": "first"},
        {"path": "A.txt", "content": "second"},
        {"path": "new.txt", "content": "ok"},
    ], str(folder))
    check("dup: case variants both refused and independent sibling wrote",
          res.startswith("KISMEN: 1 dosya yazıldı") and (folder / "new.txt").read_text(encoding="utf-8") == "ok",
          res)
    check("dup: neither duplicate name exists", not (folder / "a.txt").exists() and not (folder / "A.txt").exists())
    check("dup: duplicate lines explain refusal", res.count("aynı hedef çağrıda birden fazla") == 2, res)

    folder2 = BASE / "dups_abs"
    res2 = local.write_files([
        {"path": str(folder2 / "b.txt"), "content": "one"},
        {"path": "B.txt", "content": "two"},
        {"path": "c.txt", "content": "three"},
    ], str(folder2))
    check("dup: absolute + bare same target refused",
          res2.startswith("KISMEN: 1 dosya yazıldı") and sorted(p.name for p in folder2.iterdir()) == ["c.txt"], res2)


def test_unsafe_targets() -> None:
    folder = BASE / "unsafe"
    outside = fresh("outside")
    outside_file = outside / "escape.txt"
    items = [
        {"path": "../escape.txt", "content": "x"},
        {"path": str(outside_file), "content": "x"},
        {"path": "sub/a.txt", "content": "x"},
        {"path": ".env", "content": "x"},
        {"path": "jarvis.db", "content": "x"},
        {"path": "id_rsa", "content": "x"},
        {"path": "id_ed25519", "content": "x"},
        {"path": "api_token", "content": "x"},
        {"path": "bad.exe", "content": "x"},
        {"path": "bad.DLL", "content": "x"},
        {"path": "bad.sys", "content": "x"},
        {"path": "bad.bat", "content": "x"},
        {"path": "bad.cmd", "content": "x"},
        {"path": "CON", "content": "x"},
        {"path": "nul.txt", "content": "x"},
        {"path": "COM1.log", "content": "x"},
        {"path": "LPT9", "content": "x"},
        {"path": "stream.txt:ads", "content": "x"},
        {"path": "dot.", "content": "x"},
        {"path": "space ", "content": "x"},
        {"path": "bad\x01name.txt", "content": "x"},
        {"path": "nulcontent.txt", "content": "a\x00b"},
        {"path": "bytescontent.txt", "content": b"bytes"},
        {"path": "nonecontent.txt", "content": None},
        {"path": "nopath.txt"},
        {"path": 42, "content": "x"},
        "not-a-dict",
        {"path": "bos.txt", "content": ""},
    ]
    res = local.write_files(items, str(folder))
    check("unsafe: valid empty file succeeds while all others refused",
          res.startswith("KISMEN: 1 dosya yazıldı (doğrulandı)") and (folder / "bos.txt").read_bytes() == b"", res[:200])
    check("unsafe: only bos.txt exists and no outside/nested file",
          sorted(p.name for p in folder.iterdir()) == ["bos.txt"] and not outside_file.exists()
          and not (BASE / "escape.txt").exists() and not (folder / "sub").exists(), res)
    check("unsafe: every refused name appears in result",
          all(name in res for name in ("bad.exe", "CON", "nul.txt", "stream.txt:ads", "dot.", "nulcontent.txt")), res)
    check("unsafe: error lines are explicit",
          res.count("ATLANDI —") >= 15 and res.count("HATA —") >= 6, res)

    # Existing file, directory and symlink targets are never overwritten.
    folder_existing = fresh("existing")
    keep = folder_existing / "keep.txt"
    keep.write_text("OLD", encoding="utf-8")
    subdir = folder_existing / "subdir"
    subdir.mkdir()
    link_note = ""
    link = folder_existing / "link.txt"
    try:
        os.symlink(keep, link)
    except OSError as exc:
        link_note = f"(symlink unavailable: {exc})"
    existing_items = [{"path": "keep.txt", "content": "NEW"}, {"path": "subdir", "content": "NEW"}]
    if link.exists() or os.path.islink(link):
        existing_items.append({"path": "link.txt", "content": "NEW"})
        existing_items.append({"path": "link.txt", "content": "NEW2"})
    res2 = local.write_files(existing_items, str(folder_existing))
    check("existing: all refused and nothing changed",
          "hiçbir dosya yazılmadı" in res2 and keep.read_text(encoding="utf-8") == "OLD"
          and subdir.is_dir() and not link.exists() and not os.path.islink(link) or
          ("hiçbir dosya yazılmadı" in res2 and keep.read_text(encoding="utf-8") == "OLD" and subdir.is_dir()),
          f"{res2} {link_note}")
    check("existing: duplicate symlink variant also refused", res2.count("link.txt") >= 2 if link_note == "" else True, res2)
    check("existing: result names refusals", "keep.txt" in res2 and "subdir" in res2 and "ATLANDI" in res2, res2)

    # Folder-level safety and one-leaf-only rule.
    existing_file = BASE / "not_a_dir.txt"
    existing_file.write_text("FILE", encoding="utf-8")
    res3 = local.write_files([{"path": "a.txt", "content": "x"}], str(existing_file))
    check("folder: existing file as folder refused", res3.startswith("HATA:") and existing_file.read_text(encoding="utf-8") == "FILE", res3)

    missing_parent = BASE / "missing_parent" / "leaf"
    res4 = local.write_files([{"path": "a.txt", "content": "x"}], str(missing_parent))
    check("folder: missing parent refused without creating anything",
          res4.startswith("HATA:") and not missing_parent.exists() and not missing_parent.parent.exists(), res4)

    res5 = local.write_files([{"path": "x.txt", "content": "x"}], "C:\\")
    check("folder: drive root refused", res5.startswith("HATA:") and "kökü" in res5, res5)

    for protected_part in (".git", ".venv", "__pycache__", "backups"):
        protected_folder = BASE / protected_part / "nested_new"
        res_p = local.write_files([{"path": "a.txt", "content": "x"}], str(protected_folder))
        check(f"folder: {protected_part} protected folder refused",
              res_p.startswith("HATA:") and "korumalı" in res_p and not protected_folder.exists(), res_p)

    link_target = fresh("link_target")
    link_folder = BASE / "link_folder"
    try:
        os.symlink(link_target, link_folder, target_is_directory=True)
        symlink_ok = True
    except OSError:
        symlink_ok = False
    if symlink_ok:
        res6 = local.write_files([{"path": "a.txt", "content": "x"}], str(link_folder))
        check("folder: symlink folder refused without writing through it",
              res6.startswith("HATA:") and "bağlantı" in res6 and not any(link_target.iterdir()), res6)
        res7 = local.write_files([{"path": "a.txt", "content": "x"}], str(link_folder / "child_new"))
        check("folder: intermediate symlink refused without writing through it",
              res7.startswith("HATA:") and "bağlantı" in res7 and not (link_target / "child_new").exists(), res7)
    else:
        check("folder: symlink check skipped (not permitted on this host)", True)

    # Structural validation never mutates.
    for name, args in [
        ("empty files", ([], str(BASE / "no_write"))),
        ("non-list files", ("nope", str(BASE / "no_write"))),
        ("non-str folder", ([{"path": "a.txt", "content": "x"}], 123)),
    ]:
        res_s = local.write_files(*args)
        check(f"shape: {name} refused", res_s.startswith("HATA:") and not (BASE / "no_write").exists(), res_s)


def test_inference_and_call_styles() -> None:
    folder = BASE / "infer_new"
    items = [
        {"path": str(folder / "a.txt"), "content": "A\n"},
        {"path": str(folder / "b.txt"), "content": "B\n"},
    ]
    res = local.write_files(items)
    check("infer: one shared parent inferred and folder created",
          res.startswith("Başarılı (doğrulandı): 2 dosya") and (folder / "a.txt").read_bytes() == expected_bytes("A\n")
          and (folder / "b.txt").read_bytes() == expected_bytes("B\n"), res)

    dir_a = BASE / "split_a"
    dir_b = BASE / "split_b"
    res2 = local.write_files([{"path": str(dir_a / "a.txt"), "content": "A"},
                              {"path": str(dir_b / "b.txt"), "content": "B"}])
    check("infer: different parents refused as a whole",
          res2.startswith("HATA:") and "folder" in res2 and not dir_a.exists() and not dir_b.exists(), res2)

    dict_folder = BASE / "dict_new"
    res3 = local.write_files({"folder": str(dict_folder), "files": [{"path": "d.txt", "content": "dict"}]})
    check("style: dict payload works",
          res3.startswith("Başarılı (doğrulandı): 1 dosya") and (dict_folder / "d.txt").read_text(encoding="utf-8") == "dict",
          res3)

    swap_folder = BASE / "swap_new"
    res4 = local.write_files(str(swap_folder), [{"path": "s.txt", "content": "swap"}])
    check("style: folder-first positional works",
          res4.startswith("Başarılı (doğrulandı): 1 dosya")
          and (swap_folder / "s.txt").read_text(encoding="utf-8") == "swap", res4)

    malformed_folder = BASE / "malformed_new"
    res5 = local.write_files([
        {"path": "ok.txt", "content": "ok"},
        "bad",
        {"path": "missing_content.txt"},
        {"path": "ok2.txt", "content": 5},
    ], str(malformed_folder))
    check("shape: malformed siblings fail individually while valid sibling writes",
          res5.startswith("KISMEN: 1 dosya yazıldı (doğrulandı)")
          and sorted(p.name for p in malformed_folder.iterdir()) == ["ok.txt"], res5)
    check("shape: malformed entries produce error lines",
          res5.count("HATA —") >= 3 and "dosya[2]" in res5 and "missing_content.txt" in res5
          and "ok2.txt" in res5, res5)

    res6 = local.write_files({"folder": str(BASE / "missing_files")})
    check("shape: dict payload without files refused",
          res6.startswith("HATA:") and not (BASE / "missing_files").exists(), res6)


def test_reuses_local_policy() -> None:
    folder = BASE / "policy_new"
    protected_calls: list[tuple[str, bool]] = []
    orig_protected = local._is_protected_path
    resolve_calls: list[str] = []
    orig_resolve = local._resolve_path
    written_calls: list[Path] = []
    orig_written = local._written

    def spy_protected(path, write_mode: bool = False):
        protected_calls.append((str(path), bool(write_mode)))
        return orig_protected(path, write_mode=write_mode)

    def spy_resolve(raw):
        resolve_calls.append(str(raw))
        return orig_resolve(raw)

    def spy_written(target, content, tail=False):
        written_calls.append(target)
        return orig_written(target, content, tail)

    with patch.object(local, "_is_protected_path", side_effect=spy_protected), \
         patch.object(local, "_resolve_path", side_effect=spy_resolve), \
         patch.object(local, "_written", side_effect=spy_written):
        res = local.write_files([{"path": "p.txt", "content": "policy"}], str(folder))
    check("policy: write_files reuses local resolve/protected/written helpers",
          res.startswith("Başarılı (doğrulandı)") and str(folder) in resolve_calls
          and any(str(folder / "p.txt") == p and mode for p, mode in protected_calls)
          and written_calls == [folder / "p.txt"], f"{resolve_calls} {protected_calls} {written_calls}")

    # Protected-path policy is consulted for item targets as well, not just the folder.
    protected_calls.clear()
    folder2 = BASE / "policy_env"
    with patch.object(local, "_is_protected_path", side_effect=spy_protected):
        res2 = local.write_files([{"path": ".env", "content": "x"}], str(folder2))
    check("policy: protected item hit was checked and refused without creating folder",
          any(str(folder2 / ".env") == p and mode for p, mode in protected_calls)
          and not folder2.exists() and ".env" in res2, f"{protected_calls} {res2}")


def main() -> int:
    for t in [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            t()
        except Exception as exc:  # noqa: BLE001 — a crashing test is a failure, not a pass
            import traceback

            check(f"{t.__name__} ran without crashing", False, traceback.format_exc()[-600:] + str(exc))
    shutil.rmtree(BASE, ignore_errors=True)
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
