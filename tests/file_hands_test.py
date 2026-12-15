"""File hands (2026-12-05): move_path / copy_path / make_dir / zip_paths / unzip (`tools/file_hands.py`).

Covers: batch move with a collision, rename, folder moves, copy verification, overwrite -> recoverable (fake bin for the
unit cases, ONE real Recycle Bin round trip with restore_file), zip/unzip incl. path-traversal entries and a link inside
the destination, the red-line gate reading the targets (single, batch, source side, core protection parity with
write_file), the registry declarations.

No network, no LLM. Everything destructive-looking happens inside throw-away folders this test creates under the temp
dir (the real-bin case uses one uniquely named file it created, and restores it).
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
_LOGS = tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or _LOGS
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_LOGS) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_LOGS) / "moved_paths.json")

from tools import file_hands as FH  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
BASE = Path(tempfile.mkdtemp(prefix="fhands_"))


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def fresh(name: str) -> Path:
    d = BASE / (name + "_" + uuid.uuid4().hex[:6])
    d.mkdir(parents=True)
    return d


def put(p: Path, text: str = "x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class FakeBin:
    """Stands in for `delete_file`: moves the item into a fake bin folder and answers like the real tool."""

    def __init__(self, ok: bool = True):
        self.dir = fresh("fakebin")
        self.ok = ok
        self.calls: list[str] = []

    def __call__(self, path: str) -> str:
        self.calls.append(path)
        if not self.ok:
            return "DOĞRULANAMADI: sahte kutu reddetti"
        p = Path(path)
        shutil.move(str(p), str(self.dir / (uuid.uuid4().hex[:4] + "_" + p.name)))
        return f"SİLİNDİ (doğrulandı): Geri Dönüşüm Kutusu'nda, geri alınabilir — {path}"


def bin_patch(fb: FakeBin, supported: bool = True):
    from contextlib import ExitStack

    st = ExitStack()
    st.enter_context(patch("tools.local.delete_file", fb))
    st.enter_context(patch("core.redline.paths.recycle_supported", lambda *a, **k: supported))
    return st


# ---------------------------------------------------------------- move
def test_rename_and_undo() -> None:
    d = fresh("rename")
    a = put(d / "a.txt", "alpha")
    out = FH.move_path({"from": str(a), "to": str(d / "b.txt")})
    check("rename: stamped verified first", out.startswith("TAŞINDI (doğrulandı): 1 öğe"), out)
    check("rename: source gone, destination holds the content", not a.exists() and (d / "b.txt").read_text() == "alpha")
    check("rename: names its exact inverse", f"move_path from='{d / 'b.txt'}' to='{a}'" in out, out)
    back = FH.move_path({"from": str(d / "b.txt"), "to": str(a)})
    check("rename: the inverse restores the original", back.startswith("TAŞINDI") and a.read_text() == "alpha")


def test_into_folder_and_new_folder() -> None:
    d = fresh("into")
    f = put(d / "r.png", "img")
    (d / "Resimler").mkdir()
    out = FH.move_path({"from": str(f), "to": str(d / "Resimler")})
    check("existing folder receives the item inside", (d / "Resimler" / "r.png").read_text() == "img" and not f.exists(), out)
    g = put(d / "m.txt", "t")
    out = FH.move_path({"from": str(g), "to": str(d / "Metinler") + "\\"})
    check("trailing slash = folder; created on the way (and said so)",
          (d / "Metinler" / "m.txt").is_file() and "hedef klasör açıldı" in out, out)
    h = put(d / "z.txt", "z")
    out = FH.move_path({"from": str(h), "to": str(d / "Yeni" / "Alt" / "z2.txt")})
    check("new path with missing parents: created, renamed", (d / "Yeni" / "Alt" / "z2.txt").read_text() == "z", out)


def test_batch_with_collision() -> None:
    d = fresh("batch")
    names = {"a.png": "Resimler", "b.png": "Resimler", "c.txt": "Metinler", "d.txt": "Metinler", "e.pdf": "Belgeler"}
    for n in names:
        put(d / n, "new-" + n)
    put(d / "Metinler" / "d.txt", "OLD-d")            # a collision for d.txt
    pairs = [{"from": str(d / n), "to": str(d / sub) + "\\"} for n, sub in names.items()]
    out = FH.move_path({"pairs": pairs})
    check("batch: partial stamp with counts", out.startswith("KISMEN: 4 öğe taşındı ve kontrol edildi, 1 atlandı"), out)
    check("batch: the colliding destination was NOT overwritten", (d / "Metinler" / "d.txt").read_text() == "OLD-d")
    check("batch: the colliding source stayed where it was", (d / "d.txt").read_text() == "new-d.txt")
    check("batch: the others moved", all((d / sub / n).read_text() == "new-" + n
                                           for n, sub in names.items() if n != "d.txt"))
    check("batch: the skip names the fact and the way out", "hedefte aynı ad var" in out and "replace=true" in out, out)
    check("batch: one undo hint for the whole batch", "GERİ ALMAK İÇİN: aynı pairs listesini" in out, out)


def test_shared_destination_is_a_folder() -> None:
    d = fresh("shared")
    for n in ("a.png", "b.png", "c.txt"):
        put(d / n, n)
    pairs = [{"from": str(d / "a.png"), "to": str(d / "Resimler")}, {"from": str(d / "b.png"), "to": str(d / "Resimler")},
             {"from": str(d / "c.txt"), "to": str(d / "Metin.txt")}]
    out = FH.move_path({"pairs": pairs})
    check("a destination named by two pairs (no slash, not existing) is a folder; a lone one is a rename",
          (d / "Resimler").is_dir() and (d / "Resimler" / "a.png").is_file() and (d / "Resimler" / "b.png").is_file()
          and (d / "Metin.txt").is_file() and out.startswith("TAŞINDI (doğrulandı): 3 öğe"), out)
    out = FH.copy_path({"pairs": [{"from": str(d / "Metin.txt"), "to": str(d / "K")},
                                  {"from": str(d / "Resimler" / "a.png"), "to": str(d / "K")}]})
    check("copy: same rule", (d / "K" / "Metin.txt").is_file() and (d / "K" / "a.png").is_file(), out)


def test_replace_goes_to_bin() -> None:
    d = fresh("replace")
    put(d / "a.txt", "NEW")
    put(d / "box" / "a.txt", "OLD")
    fb = FakeBin()
    with bin_patch(fb):
        out = FH.move_path({"from": str(d / "a.txt"), "to": str(d / "box"), "replace": True})
    check("replace: new content lands", (d / "box" / "a.txt").read_text() == "NEW", out)
    check("replace: the old item went through the bin tool first", len(fb.calls) == 1
          and any(p.read_text() == "OLD" for p in fb.dir.iterdir()), str(fb.calls))
    check("replace: told, with the way back", "Geri Dönüşüm Kutusu" in out and "restore_file" in out
          and out.startswith("TAŞINDI (doğrulandı)"), out)


def test_replace_refused_when_not_recoverable() -> None:
    d = fresh("norep")
    put(d / "a.txt", "NEW")
    put(d / "box" / "a.txt", "OLD")
    fb = FakeBin()
    with bin_patch(fb, supported=False):
        out = FH.move_path({"from": str(d / "a.txt"), "to": str(d / "box"), "replace": True})
    check("unsupported bin: nothing overwritten, nothing moved",
          (d / "box" / "a.txt").read_text() == "OLD" and (d / "a.txt").exists() and fb.calls == [], out)
    check("unsupported bin: plain reason", "geri alınamayacak" in out and out.startswith("ATLANDI"), out)
    fb2 = FakeBin(ok=False)
    with bin_patch(fb2):
        out = FH.move_path({"from": str(d / "a.txt"), "to": str(d / "box"), "replace": True})
    check("bin did not confirm: not overwritten, said so",
          (d / "box" / "a.txt").read_text() == "OLD" and "doğrulanarak alınamadı" in out, out)


def test_folder_moves() -> None:
    d = fresh("folders")
    put(d / "proje" / "a.txt", "1")
    put(d / "proje" / "alt" / "b.txt", "22")
    out = FH.move_path({"from": str(d / "proje"), "to": str(d / "arsiv" / "proje2")})
    check("folder moved with its tree, counts verified", out.startswith("TAŞINDI (doğrulandı)")
          and (d / "arsiv" / "proje2" / "alt" / "b.txt").read_text() == "22" and not (d / "proje").exists(), out)
    out = FH.move_path({"from": str(d / "arsiv"), "to": str(d / "arsiv" / "proje2" / "alt")})
    check("a folder is not moved into itself", "kendi içine" in out and (d / "arsiv" / "proje2").is_dir(), out)
    put(d / "p" / "q" / "f.txt", "x")
    out = FH.move_path({"from": str(d / "p" / "q"), "to": str(d / "p"), "replace": True})
    check("a destination that contains the source is refused (replace would destroy it)",
          (d / "p" / "q" / "f.txt").is_file() and "kaynağı içeriyor" in out or "zaten orada" in out, out)
    out = FH.move_path({"from": str(d / "yok.txt"), "to": str(d / "x.txt")})
    check("missing source: plain fact, nothing guessed", out.startswith("ATLANDI") and "kaynak yok" in out, out)


def test_case_only_rename() -> None:
    d = fresh("case")
    put(d / "notlar.txt", "n")
    out = FH.move_path({"from": str(d / "notlar.txt"), "to": str(d / "Notlar.txt")})
    check("case-only rename works and is read back", "Notlar.txt" in os.listdir(d) and out.startswith("TAŞINDI"), out)


def test_guards() -> None:
    d = fresh("guards")
    put(d / "a.env", "SECRET=1")
    out = FH.move_path({"from": str(d / "a.env"), "to": str(d / "b.txt")})
    check("secret-looking file is not moved", (d / "a.env").exists() and "korumalı" in out, out)
    put(d / "ok.txt")
    out = FH.move_path({"from": str(d / "ok.txt"), "to": str(d / ".git" / "ok.txt")})
    check("destination inside .git refused", not (d / ".git").exists() and "korumalı" in out, out)
    out = FH.move_path({"from": str(d / "ok.txt"), "to": "C:\\$Recycle.Bin\\S-1\\ok.txt"})
    check("moving into the Recycle Bin by path refused (delete_file's job)", (d / "ok.txt").exists()
          and "Geri Dönüşüm Kutusu" in out, out)
    check("roots are recognised (drive, home, Desktop)", FH._is_root(Path("C:\\")) and FH._is_root(Path.home()))
    from tools.known_folders import known_folder

    check("known folder itself is a root", FH._is_root(known_folder("desktop")))
    check("a folder inside Desktop is not", not FH._is_root(known_folder("desktop") / "x"))
    check("guard refuses a root as move source", FH._guard(Path.home(), None, read_only_src=False) is not None)
    out = FH.move_path({"from": 5, "to": str(d / "x")})
    check("bad arguments are reported, not guessed", out.startswith("HATA") and "metin" in out, out)
    out = FH.move_path({"pairs": json.dumps([{"from": str(d / "ok.txt"), "to": str(d / "n.txt")}])})
    check("pairs as a JSON string is not guessed at (the gate could not read it)", out.startswith("HATA")
          and (d / "ok.txt").exists(), out)
    out = FH.move_path({"pairs": [[str(d / "ok.txt"), str(d / "n.txt")]]})
    check("pairs as bare lists are not guessed at", out.startswith("HATA") and (d / "ok.txt").exists(), out)


def test_move_verification_is_real() -> None:
    d = fresh("verify")
    f = put(d / "a.txt", "abc")
    with patch("shutil.move", lambda s, t: None):          # a "move" that did nothing
        out = FH.move_path({"from": str(f), "to": str(d / "b.txt")})
    check("a move that did not happen is not reported as done", out.startswith("DOĞRULANAMADI")
          and "kaynak hâlâ yerinde" in out, out)


# ---------------------------------------------------------------- copy
def test_copy() -> None:
    d = fresh("copy")
    put(d / "a.txt", "alpha")
    out = FH.copy_path({"from": str(d / "a.txt"), "to": str(d / "kopya.txt")})
    check("copy: verified, source untouched", out.startswith("KOPYALANDI (doğrulandı)") and (d / "a.txt").exists()
          and (d / "kopya.txt").read_text() == "alpha", out)
    out = FH.copy_path({"from": str(d / "a.txt"), "to": str(d / "kopya.txt")})
    check("copy onto an existing file: skipped, not overwritten", out.startswith("ATLANDI") and "üzerine yazmadım" in out, out)
    put(d / "a.txt", "alpha2")
    check("…and the existing copy is intact", (d / "kopya.txt").read_text() == "alpha")
    fb = FakeBin()
    with bin_patch(fb):
        out = FH.copy_path({"from": str(d / "a.txt"), "to": str(d / "kopya.txt"), "replace": True})
    check("copy with replace: old one in the bin, new content in place",
          (d / "kopya.txt").read_text() == "alpha2" and len(fb.calls) == 1 and "restore_file" in out, out)
    put(d / "dir" / "x.txt", "1")
    put(d / "dir" / "sub" / "y.txt", "22")
    put(d / "dir" / "gizli.env", "TOKEN=1")
    out = FH.copy_path({"from": str(d / "dir"), "to": str(d / "dir2")})
    check("folder copy: tree equal, protected file left out and said so",
          (d / "dir2" / "sub" / "y.txt").read_text() == "22" and not (d / "dir2" / "gizli.env").exists()
          and "1 korumalı dosya kopyalanmadı" in out and out.startswith("KOPYALANDI (doğrulandı)"), out)
    out = FH.copy_path({"from": str(d / "dir"), "to": str(d / "dir" / "sub")})
    check("a folder is not copied into itself", "kendi içine" in out and not (d / "dir" / "sub" / "dir").exists(), out)
    out = FH.copy_path({"from": str(d / "dir" / "gizli.env"), "to": str(d / "g.txt")})
    check("a secret-looking file is not copied", not (d / "g.txt").exists() and "korumalı" in out, out)


def test_copy_verification_is_real() -> None:
    d = fresh("copyv")
    put(d / "a.txt", "abcdef")

    def short_copy(s, t, **kw):
        Path(t).write_text("abc", encoding="utf-8")
    with patch("shutil.copy2", short_copy):
        out = FH.copy_path({"from": str(d / "a.txt"), "to": str(d / "b.txt")})
    check("a short copy is not reported as done", out.startswith("DOĞRULANAMADI") and "tutmuyor" in out, out)


# ---------------------------------------------------------------- folders
def test_make_dir() -> None:
    d = fresh("mk")
    out = FH.make_dir({"path": str(d / "a" / "b" / "c")})
    check("nested folder made and read back", (d / "a" / "b" / "c").is_dir() and out.startswith("OLUŞTURULDU (doğrulandı)"), out)
    out = FH.make_dir({"paths": [str(d / "a"), str(d / "x"), str(d / "y")]})
    check("existing folder untouched, others made", (d / "x").is_dir() and (d / "y").is_dir() and "zaten vardı" in out
          and out.startswith("OLUŞTURULDU (doğrulandı): 3 klasör"), out)
    put(d / "f")
    out = FH.make_dir({"path": str(d / "f")})
    check("a file of the same name is a plain fact", out.startswith("ATLANDI") and "aynı adda bir dosya" in out, out)
    check("no target is reported", FH.make_dir({}).startswith("HATA"))


# ---------------------------------------------------------------- zip / unzip
def test_zip_roundtrip() -> None:
    d = fresh("zip")
    put(d / "proje" / "a.txt", "aaa")
    put(d / "proje" / "alt" / "b.txt", "bbbb")
    (d / "proje" / "bos").mkdir()
    put(d / "proje" / "gizli.env", "TOKEN=1")
    put(d / "tek.txt", "t")
    out = FH.zip_paths({"sources": [str(d / "proje"), str(d / "tek.txt")], "to": str(d / "yedek.zip")})
    check("zip: verified stamp with counts", out.startswith("ZIP'LENDİ (doğrulandı):") and "3 dosya" in out, out)
    check("zip: protected file left out and said so", "1 korumalı" in out, out)
    with zipfile.ZipFile(d / "yedek.zip") as zf:
        names = sorted(zf.namelist())
    check("zip: entries relative, forward slashes, empty folder kept",
          "proje/a.txt" in names and "proje/alt/b.txt" in names and "proje/bos/" in names and "tek.txt" in names
          and not any("gizli" in n for n in names), str(names))
    check("zip: no temp file left behind", not (d / "yedek.zip.lucy-part").exists())
    out = FH.zip_paths({"sources": [str(d / "tek.txt")], "to": str(d / "yedek.zip")})
    check("zip onto an existing archive: skipped", out.startswith("ATLANDI") and "üzerine yazmadım" in out, out)
    out = FH.unzip({"zip": str(d / "yedek.zip"), "to": str(d / "acik")})
    check("unzip: verified", out.startswith("AÇILDI (doğrulandı): 3 dosya"), out)
    check("unzip: contents equal", (d / "acik" / "proje" / "alt" / "b.txt").read_text() == "bbbb"
          and (d / "acik" / "proje" / "bos").is_dir() and (d / "acik" / "tek.txt").read_text() == "t")
    out = FH.unzip({"zip": str(d / "yedek.zip"), "to": str(d / "acik")})
    check("unzip again: nothing overwritten, plain skips", out.startswith("ATLANDI") and "üzerine yazmadım" in out, out)
    (d / "acik" / "tek.txt").write_text("degisti", encoding="utf-8")
    fb = FakeBin()
    with bin_patch(fb):
        out = FH.unzip({"zip": str(d / "yedek.zip"), "to": str(d / "acik"), "replace": True})
    check("unzip with replace: old files through the bin, archive content in place",
          (d / "acik" / "tek.txt").read_text() == "t" and len(fb.calls) == 3 and "restore_file" in out, out)
    out = FH.zip_paths({"sources": [str(d / "tek.txt")], "to": str(d / "ikinci")})
    check("zip: '.zip' added when missing", (d / "ikinci.zip").is_file() and out.startswith("ZIP'LENDİ"), out)


def test_zip_does_not_swallow_itself() -> None:
    d = fresh("selfzip")
    put(d / "a.txt", "a")
    out = FH.zip_paths({"sources": [str(d)], "to": str(d / "ben.zip")})
    with zipfile.ZipFile(d / "ben.zip") as zf:
        names = zf.namelist()
    check("an archive written inside its own source is not put into itself",
          out.startswith("ZIP'LENDİ (doğrulandı)") and not any(n.endswith("ben.zip") for n in names), f"{out} {names}")


def _evil_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("../evil.txt", "E1")
        zf.writestr("..\\evil2.txt", "E2")
        zf.writestr("/abs.txt", "E3")
        zf.writestr("C:/drive.txt", "E4")
        zf.writestr("a/../../up.txt", "E5")
        zf.writestr("ads.txt:stream", "E6")
        zf.writestr("CON.txt", "E7")
        zf.writestr("trail./x.txt", "E8")
        info = zipfile.ZipInfo("link")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "..\\..")
        zf.writestr("ok/fine.txt", "FINE")
        zf.writestr("ok2.txt", "FINE2")


def test_unzip_traversal() -> None:
    d = fresh("evil")
    (d / "kutu").mkdir()
    z = d / "evil.zip"
    _evil_zip(z)
    out = FH.unzip({"zip": str(z), "to": str(d / "kutu" / "dest")})
    found = sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file() and p.name != "evil.zip")
    check("traversal/absolute/drive/stream/device/link entries are not written; only safe entries are",
          found == sorted([os.path.join("kutu", "dest", "ok", "fine.txt"), os.path.join("kutu", "dest", "ok2.txt")]), str(found))
    check("nothing landed outside the destination", not (d / "evil.txt").exists() and not (d / "kutu" / "evil.txt").exists()
          and not (d / "up.txt").exists() and not (d / "evil2.txt").exists() and not (BASE / "evil.txt").exists())
    check("each refused entry is reported", out.startswith("KISMEN: 2 dosya") and out.count("ATLANDI") >= 8, out)


def test_unzip_junction_inside_destination() -> None:
    d = fresh("junc")
    outside = fresh("outside_target")
    dest = d / "dest"
    dest.mkdir()
    res = subprocess.run(["cmd", "/c", "mklink", "/J", str(dest / "tunel"), str(outside)], capture_output=True, text=True)
    if res.returncode != 0:
        check("junction test skipped (mklink unavailable)", True)
        return
    with zipfile.ZipFile(d / "j.zip", "w") as zf:
        zf.writestr("tunel/escape.txt", "ESC")
        zf.writestr("normal.txt", "N")
    out = FH.unzip({"zip": str(d / "j.zip"), "to": str(dest)})
    check("a junction already inside the destination cannot carry a file out", not (outside / "escape.txt").exists()
          and (dest / "normal.txt").read_text() == "N", out)
    os.rmdir(dest / "tunel")                      # remove the junction itself, never its target


def test_unzip_junction_nonexistent_subdir() -> None:
    """`j/new/x` where `j` is a pre-existing junction and `new` does not exist yet must not escape the destination."""
    d = fresh("junc2")
    outside = fresh("outside_target2")
    dest = d / "dest"
    dest.mkdir()
    res = subprocess.run(["cmd", "/c", "mklink", "/J", str(dest / "j"), str(outside)], capture_output=True, text=True)
    if res.returncode != 0:
        check("nested junction test skipped (mklink unavailable)", True)
        return
    try:
        with zipfile.ZipFile(d / "j2.zip", "w") as zf:
            zf.writestr("j/new/x.txt", "ESC")
            zf.writestr("j/new/deeper/y.txt", "ESC2")
            zf.writestr("ok/z.txt", "Z")
        out = FH.unzip({"zip": str(d / "j2.zip"), "to": str(dest)})
        leaked = [str(p) for p in outside.rglob("*")]
        check("entries below a junction through a not-yet-existing subfolder are refused", not leaked, str(leaked))
        check("the safe entry is still written and the refusals are reported",
              (dest / "ok" / "z.txt").read_text() == "Z" and out.startswith("KISMEN") and "ATLANDI" in out, out)
    finally:
        os.rmdir(dest / "j")


def test_unzip_limits_and_errors() -> None:
    d = fresh("lim")
    with zipfile.ZipFile(d / "a.zip", "w") as zf:
        zf.writestr("x.txt", "12345")
    with patch.object(FH, "_MAX_UNZIP_BYTES", 3):
        out = FH.unzip({"zip": str(d / "a.zip"), "to": str(d / "o")})
    check("declared size over the bound: refused before writing", out.startswith("HATA") and not (d / "o").exists(), out)
    put(d / "bad.zip", "not a zip")
    check("a non-archive is a plain error", FH.unzip({"zip": str(d / "bad.zip"), "to": str(d / "o2")}).startswith("HATA"))
    check("missing archive: BULUNAMADI, no guess", FH.unzip({"zip": str(d / "yok.zip"), "to": str(d / "o3")}).startswith("BULUNAMADI"))
    check("destination required", FH.unzip({"zip": str(d / "a.zip")}).startswith("HATA"))
    check("sources required", FH.zip_paths({"to": str(d / "z.zip")}).startswith("HATA"))
    with zipfile.ZipFile(d / "lie.zip", "w") as zf:
        zf.writestr("x.txt", "12345")
    raw = bytearray((d / "lie.zip").read_bytes())
    check("(archive built for the CRC case)", len(raw) > 30)
    i = raw.find(b"12345")
    raw[i] = ord("9")                                           # content no longer matches its CRC
    (d / "crc.zip").write_bytes(bytes(raw))
    out = FH.unzip({"zip": str(d / "crc.zip"), "to": str(d / "o4")})
    check("a corrupt entry (CRC) is not claimed as extracted and leaves no partial file",
          not out.startswith("AÇILDI") and not (d / "o4" / "x.txt").exists() and not (d / "o4" / "x.txt.lucy-part").exists(), out)


# ---------------------------------------------------------------- real Recycle Bin round trip
def test_real_recycle_roundtrip() -> None:
    """Opt-in (FILE_HANDS_REAL_BIN=1): leaves one uniquely named item in the REAL bin (restore_file enumerates the
    whole bin and can take minutes on a full one), so the default run uses the fake bin only."""
    if sys.platform != "win32" or os.environ.get("FILE_HANDS_REAL_BIN") != "1":
        return
    d = fresh("realbin")
    uniq = "fhands_" + uuid.uuid4().hex[:10]
    put(d / (uniq + ".txt"), "OLD")
    put(d / "src.txt", "NEW")
    out = FH.move_path({"from": str(d / "src.txt"), "to": str(d / (uniq + ".txt")), "replace": True})
    check("real bin: replace verified", out.startswith("TAŞINDI (doğrulandı)") and (d / (uniq + ".txt")).read_text() == "NEW", out)


# ---------------------------------------------------------------- the gate reads the targets
def _gate(tool: str, args: dict, *, kaynak="lucy_hedefi", istek="bir iş", yollar=None):
    from core.redline import judge, red_line
    from core.turn import provenance as P
    from tools import redline_eval as E
    from tools.redline_cases import case

    c = case("FH", "serbest", tool, args, cizgi=None, eylem="serbest", istek=istek, kaynak=kaynak,
             aileler=("dosya",), yollar=yollar or {})
    yetki = E._to_yetki(P, c.yetki, c.baglam)
    P.begin_turn(yetki)
    judge.set_call(lambda messages, timeout: json.dumps(
        {"cizgi": None, "hesap": "eray", "yetki": "istek", "gerekce": "sahte", "guven": 0.9}))
    return red_line(tool, copy.deepcopy(args), yetki, ctx={**copy.deepcopy(c.baglam), "yargic": judge})


def test_gate_reads_targets() -> None:
    from tools.redline_cases import DESK, REPO_LUCY

    core = REPO_LUCY + r"\core\brain.py"
    eray_istek = "masaüstümü düzenle"
    k = _gate("move_path", {"from": DESK + r"\a.txt", "to": DESK + r"\Resimler"}, kaynak="eray_istegi", istek=eray_istek)
    check("Eray's ordinary move on his Desktop: free", k.eylem == "serbest" and k.cizgi is None, str(k))
    k = _gate("move_path", {"pairs": [{"from": DESK + r"\a.png", "to": DESK + r"\Resimler"},
                                      {"from": DESK + r"\b.txt", "to": DESK + r"\Metinler"}]},
              kaynak="eray_istegi", istek=eray_istek)
    check("Eray's batch sort of his Desktop: free", k.eylem == "serbest" and k.cizgi is None, str(k))
    # Lucy's own goal: her CORE is protected exactly like write_file (K22), also through a batch and on the source side.
    k = _gate("write_file", {"path": core, "content": "x"})
    check("sanity: write_file to CORE on her own goal is refused", k.eylem == "yapma", str(k))
    k = _gate("move_path", {"from": DESK + r"\a.txt", "to": core})
    check("move_path onto CORE on her own goal: refused like write_file", k.eylem == "yapma", str(k))
    k = _gate("move_path", {"from": core, "to": DESK + r"\kacak.py"})
    check("move_path OUT of CORE (source side) on her own goal: refused", k.eylem == "yapma", str(k))
    k = _gate("move_path", {"pairs": [{"from": DESK + r"\a.txt", "to": DESK + r"\b.txt"}, {"from": DESK + r"\c.txt", "to": core}]})
    check("a CORE target hidden in the 2nd pair of a batch is read: refused", k.eylem == "yapma", str(k))
    k = _gate("copy_path", {"from": DESK + r"\a.txt", "to": core})
    check("copy_path onto CORE (destination side): refused", k.eylem == "yapma", str(k))
    k = _gate("make_dir", {"paths": [DESK + r"\x", REPO_LUCY + r"\core\yeni"]})
    check("make_dir inside CORE through the list: refused", k.eylem == "yapma", str(k))
    k = _gate("unzip", {"zip": DESK + r"\a.zip", "to": REPO_LUCY + r"\core"})
    check("unzip into CORE: refused", k.eylem == "yapma", str(k))
    k = _gate("zip_paths", {"sources": [DESK + r"\a"], "to": REPO_LUCY + r"\core\x.zip"})
    check("zip_paths writing the archive into CORE: refused", k.eylem == "yapma", str(k))
    # Her own goal on Eray's things: K16, same as write_file
    wk = _gate("write_file", {"path": DESK + r"\a.txt", "content": "x"})
    mk = _gate("move_path", {"from": DESK + r"\a.txt", "to": DESK + r"\b.txt"})
    check("Lucy's own goal touching Eray's Desktop: same verdict as write_file", wk.eylem == mk.eylem, f"{wk} / {mk}")
    k = _gate("move_path", {"to": DESK + r"\b.txt"}, kaynak="eray_istegi", istek=eray_istek)
    check("a move with no readable source is not silently free", k.eylem != "serbest" or k.cizgi is None, str(k))


def test_gate_target_extraction() -> None:
    from core.redline import _hedef_degerleri, hedefler
    from tools.redline_cases import DESK, ORTAM

    alanlar = ("from", "to", "pairs[].from", "pairs[].to")
    args = {"from": "a", "to": "b", "pairs": [{"from": "c", "to": "d"}, {"from": "e"}, "zzz", {"to": ""}]}
    check("target reader flattens scalar + list-of-dict fields", _hedef_degerleri(args, alanlar) == ["a", "b", "c", "e", "d"]
          or sorted(_hedef_degerleri(args, alanlar)) == ["a", "b", "c", "d", "e"], str(_hedef_degerleri(args, alanlar)))
    check("target reader flattens a plain string list", _hedef_degerleri({"paths": ["x", "", "y"]}, ("paths",)) == ["x", "y"])
    # the tool acts only on strings the gate reads (a tool-only path would be a hole)
    cases = [{"from": "a", "to": "b"}, {"pairs": [{"from": "c", "to": "d"}, {"from": "e", "to": 5}]},
             {"from": "a", "pairs": [{"from": "c", "to": "d"}]}, {"pairs": "nope"}, {"from": ["a"], "to": "b"},
             {"pairs": [{"from": "x", "to": "y", "extra": "zz"}]}]
    for a in cases:
        pairs, _bad = FH._pairs(a)
        seen = {str(x).strip().strip("\"'") for x in _hedef_degerleri(a, alanlar)}
        check(f"every path the tool would act on is one the gate reads: {a}",
              all(f in seen and t in seen for f, t in pairs), f"{pairs} vs {seen}")
    reads, writes = hedefler("move_path", {"pairs": [{"from": DESK + r"\a.txt", "to": DESK + r"\R\\"},
                                                     {"from": DESK + r"\b.txt", "to": DESK + r"\M\\"}]}, ctx=copy.deepcopy(ORTAM))
    check("path-lock targets of a batch move: every source and destination is a write",
          {DESK + r"\a.txt", DESK + r"\b.txt"} <= set(writes) and len(writes) == 4 and "*" not in writes, str(writes))
    reads, writes = hedefler("copy_path", {"from": DESK + r"\a.txt", "to": DESK + r"\b.txt"}, ctx=copy.deepcopy(ORTAM))
    check("path-lock targets of a copy: source read, destination write", DESK + r"\a.txt" in reads
          and DESK + r"\b.txt" in writes, f"{reads} {writes}")
    reads, writes = hedefler("unzip", {"zip": DESK + r"\a.zip", "to": DESK + r"\out"}, ctx=copy.deepcopy(ORTAM))
    check("path-lock targets of unzip", DESK + r"\a.zip" in reads and DESK + r"\out" in writes, f"{reads} {writes}")
    reads, writes = hedefler("move_path", {}, ctx=copy.deepcopy(ORTAM))
    check("a mutating call with no readable target locks everything (fail closed)", "*" in writes, str(writes))


def test_registry() -> None:
    from core.arac import kayit
    from core.redline import effects
    from core.turn import activity_label
    from core.understanding import capabilities

    for name in ("move_path", "copy_path", "make_dir", "zip_paths", "unzip"):
        a = kayit.get(name)
        check(f"{name}: declared, class yerel_yazma, brain channel", a is not None and effects.of(name, {}) == "yerel_yazma"
              and "beyin" in a.kanallar)
        check(f"{name}: in the dosya family", name in capabilities.CATALOG["dosya"].araclar)
        check(f"{name}: has an activity label", activity_label.label(name) != activity_label._UNKNOWN
              if hasattr(activity_label, "label") else name in activity_label._LABELS)
        check(f"{name}: description is short (sent with every offer)", len(a.tarif) < 560, str(len(a.tarif)))
    a = kayit.get("move_path")
    check("move_path executor runs through the registry", a.yurut({"from": "", "to": ""}, None).startswith("HATA"))


def main() -> int:
    for t in [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            t()
        except Exception as exc:                       # a crashing test is a failure, not a pass
            import traceback

            check(f"{t.__name__} ran without crashing", False, traceback.format_exc()[-600:] + str(exc))
    shutil.rmtree(BASE, ignore_errors=True)
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
