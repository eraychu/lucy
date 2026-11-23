"""core/gelistirme S0 (layout + manifest + registry, ADR-056): temp roots under tests, pinned real root with
OneDrive / known-folder / owner fail-closed, realpath containment, lazy layout (G-SEC gate in Lucy's process),
manifest v1 schema, tree hash + stat cache, registry transitions, one-transaction pointer flip, rollback,
reconcile (stale tests/jobs, `.part`, missing/mismatched active folder), job results (cap, prune on fetch,
CORE-made labels only), generation counter, `FORGET_TABLES`.
Offline: temp dirs and a temp DB only; the real %LOCALAPPDATA%\\Lucy\\Gelistirme and LucyYedek are never touched."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="gelistirme_kayit_test_"))
os.environ["JARVIS_LUCY_GELISTIRME_DIR"] = str(_TMP / "gel")
os.environ["JARVIS_LUCY_YEDEK_DIR"] = str(_TMP / "yedek")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "t.db")

from core import gelistirme  # noqa: E402
from core.gelistirme import manifest, paths, registry  # noqa: E402

FAILS: list[str] = []
_LOCAL = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
REAL_GEL = os.path.join(_LOCAL, "Lucy", "Gelistirme")
REAL_YEDEK = os.path.join(_LOCAL, "LucyYedek")
REAL_GEL_EXISTED = os.path.exists(REAL_GEL)
REAL_YEDEK_EXISTED = os.path.exists(REAL_YEDEK)


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception as e:  # noqa: BLE001 - a test reports the wrong exception type
        print(f"    wrong exception: {type(e).__name__}: {e}")
        return False
    return False


def _junction(link: Path, target: Path) -> bool:
    """Plant a junction (temp dirs only). False when the platform cannot."""
    if sys.platform != "win32":
        try:
            os.symlink(target, link, target_is_directory=True)
            return True
        except OSError:
            return False
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return r.returncode == 0 and link.exists()


def _fresh() -> Path:
    r = _TMP / "gel"
    shutil.rmtree(r, ignore_errors=True)
    Path(os.environ["JARVIS_DB_PATH"]).unlink(missing_ok=True)
    paths._reset_for_tests()
    registry._reset_for_tests()
    return r


GOOD = """
sema_surumu: 1
id: kelime_say
ad: Kelime sayacı
surum: 1.0.0
tur: arac
amac: Metindeki kelimeleri saymak
giris: kelime_say.ana:calistir
araclar:
  - ad: kelime_say
    tarif: Metindeki kelimeleri sayar
    sema: {type: object, properties: {metin: {type: string}}}
izinler: {llm: false, ag: false}
bagimliliklar: ["regex==2024.11.6"]
testler: [tests/test_ana.py]
provides: [metin.sayim]
"""


# ---------------------------------------------------------------- paths
def test_temp_roots() -> None:
    _fresh()
    r, b = paths.root(), paths.backup_root()
    check("temp root under tests", r is not None and os.path.normcase(str(r)) == os.path.normcase(str(_TMP / "gel")))
    check("temp backup root under tests",
          b is not None and os.path.normcase(str(b)) == os.path.normcase(str(_TMP / "yedek")))
    check("temp root never the pinned real root", os.path.normcase(str(r)) != os.path.normcase(REAL_GEL))
    saved = os.environ.pop("JARVIS_LUCY_GELISTIRME_DIR")
    try:
        paths._reset_for_tests()
        r2 = paths.root()
        check("no env -> per-process scratch", r2 is not None
              and str(tempfile.gettempdir()).lower() in str(r2).lower())
    finally:
        os.environ["JARVIS_LUCY_GELISTIRME_DIR"] = saved
        paths._reset_for_tests()


def test_check_root() -> None:
    known = {"documents": r"C:\Users\E\OneDrive\Belgeler", "desktop": r"C:\Users\E\Desktop",
             "onedrive": [r"C:\Users\E\OneDrive"]}
    lucy = lambda p: "lucy"  # noqa: E731
    eray = lambda p: "eray"  # noqa: E731
    ok = paths.check_root(r"C:\Users\E\AppData\Local\Lucy\Gelistirme", "lucy", owner_fn=lucy, known=known,
                          real=False)
    check("check_root: lucy-owned local root ok", ok is None, str(ok))
    check("check_root: under OneDrive refused", paths.check_root(r"C:\Users\E\OneDrive\Lucy", "lucy",
          owner_fn=lucy, known=known, real=False) is not None)
    check("check_root: OneDrive-named segment refused", paths.check_root(
        r"C:\Users\E\OneDrive - Firma\Lucy", "lucy", owner_fn=lucy, known=known, real=False) is not None)
    check("check_root: under a known folder refused", paths.check_root(r"C:\Users\E\Desktop\Lucy", "lucy",
          owner_fn=lucy, known=known, real=False) is not None)
    check("check_root: wrong owner refused", paths.check_root(r"C:\Users\E\AppData\Local\Lucy\Gelistirme",
          "lucy", owner_fn=eray, known=known, real=False) is not None)
    check("check_root: backup root wants eray", paths.check_root(r"C:\Users\E\AppData\Local\LucyYedek\eklentiler",
          "eray", owner_fn=eray, known=known, real=False) is None)
    check("check_root: relative refused", paths.check_root("Lucy\\Gelistirme", "lucy", owner_fn=lucy, known=known,
          real=False) is not None)
    check("check_root: UNC refused", paths.check_root(r"\\server\share\Lucy", "lucy", owner_fn=lucy, known=known,
          real=False) is not None)
    check("check_root: drive root refused", paths.check_root("C:\\", "lucy", owner_fn=lucy, known=known,
          real=False) is not None)


def test_real_mode_resolution() -> None:
    _fresh()
    fake_local = _TMP / "local"
    fake_local.mkdir(exist_ok=True)
    seen: list[str] = []

    def own(p, *a, **k):
        seen.append(p)
        return "lucy" if "Gelistirme" in str(p) else "eray"

    with patch.object(paths, "_real_mode", return_value=True), \
            patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local)}), \
            patch("core.redline.paths.owner", side_effect=own), \
            patch("core.redline.paths.real_known", return_value={"onedrive": []}):
        paths._reset_for_tests()
        r = paths.root()
        check("real mode: pinned %LOCALAPPDATA%\\Lucy\\Gelistirme",
              r is not None and os.path.normcase(str(r)) == os.path.normcase(str(fake_local / "Lucy" / "Gelistirme")),
              str(r))
        b = paths.backup_root()
        check("real mode: backup %LOCALAPPDATA%\\LucyYedek\\eklentiler",
              b is not None and os.path.normcase(str(b))
              == os.path.normcase(str(fake_local / "LucyYedek" / "eklentiler")), str(b))
        check("real mode: root not created by root()", not (fake_local / "Lucy").exists())
        with patch("core.mind.autonomy.enabled", return_value=False):
            check("real mode, G-SEC off: ensure_layout -> GsecKapali",
                  _raises(paths.ensure_layout, gelistirme.GsecKapali))
            check("real mode, G-SEC off: nothing created", not (fake_local / "Lucy").exists())
    with patch.object(paths, "_real_mode", return_value=True), \
            patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local)}), \
            patch("core.redline.paths.owner", return_value="eray"), \
            patch("core.redline.paths.real_known", return_value={"onedrive": []}):
        paths._reset_for_tests()
        check("real mode: root not lucy-owned -> None (fail closed)", paths.root() is None)
        check("real mode: require_root -> KokYok", _raises(paths.require_root, gelistirme.KokYok))
    with patch.object(paths, "_real_mode", return_value=True), \
            patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local)}), \
            patch("core.redline.paths.owner", return_value="lucy"), \
            patch("core.redline.paths.real_known", return_value={"onedrive": [str(fake_local)]}):
        paths._reset_for_tests()
        check("real mode: root under OneDrive -> None", paths.root() is None)
    paths._reset_for_tests()


def test_layout_and_containment() -> None:
    r = _fresh()
    got = paths.ensure_layout()
    check("ensure_layout creates root + subdirs",
          got == r and all((r / s).is_dir() for s in paths.LAYOUT), str([s for s in paths.LAYOUT if not (r / s).is_dir()]))
    check("ensure_layout idempotent", paths.ensure_layout() == r)
    check("inside: child", paths.inside(r / "staging" / "x", r))
    check("inside: root itself is not inside", not paths.inside(r, r))
    check("inside: .. escape refused", not paths.inside(r / "staging" / ".." / ".." / "x", r))
    check("inside: other drive / UNC refused", not paths.inside(r"\\server\share\x", r))
    outside = _TMP / "eray_folder"
    outside.mkdir(exist_ok=True)
    link = r / "calisma" / "kacak"
    if _junction(link, outside):
        check("inside: junction escape refused", not paths.inside(link / "dosya.txt", r))
        check("is_link: junction detected", paths.is_link(link))
        check("links_in: planted junction found", "calisma/kacak" in paths.links_in(r))
        os.rmdir(link)
        # a junction planted at a layout dir -> ensure_layout refuses
        shutil.rmtree(r / "venvs")
        if _junction(r / "venvs", outside):
            paths._reset_for_tests()
            check("ensure_layout: junction at a layout dir -> KokYok", _raises(paths.ensure_layout, gelistirme.KokYok))
            os.rmdir(r / "venvs")
        check("junction target untouched", outside.is_dir() and not any(outside.iterdir()))
    else:
        print("[SKIP] junction cases (cannot create a junction here)")
    check("is_link: plain dir is not a link", not paths.is_link(r / "staging"))
    # links_in fails closed on OSError (unreadable folder or entry)
    unreadable = r / "calisma" / "kilitli_sub"
    unreadable.mkdir(parents=True, exist_ok=True)
    real_scandir = os.scandir

    def deny_scandir(p):
        if os.path.normcase(str(p)) == os.path.normcase(str(unreadable)):
            raise PermissionError(5, "Access is denied", str(p))
        return real_scandir(p)

    with patch.object(paths.os, "scandir", deny_scandir):
        got_links = paths.links_in(r / "calisma")
    check("links_in: unreadable subfolder fails closed (reported)", "kilitli_sub" in got_links, str(got_links))
    shutil.rmtree(unreadable)


def test_subpaths() -> None:
    r = _fresh()
    paths.ensure_layout()
    h = "ab" * 8
    check("staging_dir", paths.staging_dir("kelime_say", h) == r / "staging" / "kelime_say" / h)
    check("version_dir", paths.version_dir("kelime_say", "1.2.3") == r / "extensions" / "kelime_say" / "1.2.3")
    check("part_dir", paths.part_dir("kelime_say", "1.2.3") == r / "extensions" / "kelime_say" / "1.2.3.part")
    check("venv_dir", paths.venv_dir(h) == r / "venvs" / h)
    check("calisma_dir", paths.calisma_dir("kelime_say") == r / "calisma" / "kelime_say")
    check("dal_dir", paths.dal_dir("daha-iyi-bellek") == r / "dallar" / "daha-iyi-bellek")
    check("inceleme_file", paths.inceleme_file("daha-iyi-bellek") == r / "inceleme" / "daha-iyi-bellek.md")
    for bad in ("../x", "Kelime", "", "a" * 41, "a-b", "a\\b"):
        check(f"bad id refused {bad!r}", _raises(lambda b=bad: paths.calisma_dir(b), ValueError))
    for bad in ("1.0", "1.0.0/..", "v1.0.0", "1.0.0.part"):
        check(f"bad version refused {bad!r}", _raises(lambda b=bad: paths.version_dir("x", b), ValueError))
    check("bad hash refused", _raises(lambda: paths.venv_dir("XYZ"), ValueError))
    check("bad slug refused", _raises(lambda: paths.dal_dir("Bad_Slug"), ValueError))
    check("slug cannot look like a git option", _raises(lambda: paths.dal_dir("-x"), ValueError))
    for dev in ("nul", "con", "aux", "com1", "lpt9", "prn"):
        check(f"device name refused as id {dev!r}", _raises(lambda d=dev: paths.calisma_dir(d), ValueError))
        check(f"device name refused as slug {dev!r}", _raises(lambda d=dev: paths.inceleme_file(d), ValueError))


# ---------------------------------------------------------------- manifest
def test_manifest() -> None:
    m = manifest.parse(GOOD)
    check("manifest: valid parses", m.id == "kelime_say" and m.tur == "arac" and m.surum == "1.0.0"
          and m.izinler == {"llm": False, "ag": False} and m.bagimliliklar == ("regex==2024.11.6",)
          and m.testler == ("tests/test_ana.py",) and m.araclar[0].ad == "kelime_say")
    check("manifest: deps hash stable + order-free",
          manifest.parse(GOOD).deps_hash() == m.deps_hash() and len(m.deps_hash()) == 64)
    bad = {
        "tur ajan cut": GOOD.replace("tur: arac", "tur: ajan"),
        "no tests": GOOD.replace("testler: [tests/test_ana.py]", "testler: []"),
        "dep unpinned": GOOD.replace('"regex==2024.11.6"', '"regex>=1"'),
        "unknown permission": GOOD.replace("ag: false}", "ag: false, surec: true}"),
        "permission not bool": GOOD.replace("llm: false", "llm: evet"),
        "arac without tools": GOOD.split("araclar:")[0] + "izinler: {llm: false}\ntestler: [t.py]\n",
        "bad id": GOOD.replace("id: kelime_say", "id: Kelime-Say"),
        "bad semver": GOOD.replace("surum: 1.0.0", "surum: '1.0'"),
        "bad entry": GOOD.replace("giris: kelime_say.ana:calistir", "giris: 'os.system(1)'"),
        "test path escape": GOOD.replace("tests/test_ana.py", "../../.env"),
        "test path absolute": GOOD.replace("tests/test_ana.py", "C:/x.py"),
        "unknown key": GOOD + "kanca: x\n",
        "wrong schema version": GOOD.replace("sema_surumu: 1", "sema_surumu: 2"),
        "duplicate dep": GOOD.replace('["regex==2024.11.6"]', '["regex==1.0", "Regex==2.0"]'),
        "not a mapping": "- a\n- b\n",
        "yaml syntax": "id: [unclosed\n",
        "oversize": GOOD + "#" + "x" * (manifest.MAX_BAYT + 1) + "\n",
        "tool schema not object": GOOD.replace("sema: {type: object, properties: {metin: {type: string}}}",
                                               "sema: [1, 2]"),
        "yaml alias (billion laughs)": GOOD.replace("ad: Kelime sayacı", "ad: &a Kelime sayacı")
                                           .replace("amac: Metindeki kelimeleri saymak", "amac: *a"),
        "alias inside a tool schema": GOOD.replace("properties: {metin: {type: string}}",
                                                   "properties: {metin: &t {type: string}, b: *t}"),
        "too deep yaml": "id: " + "[" * 3000 + "]" * 3000 + "\n",
        "schema with a YAML date": GOOD.replace("{metin: {type: string}}", "{metin: {default: 2026-11-22}}"),
        "schema with binary": GOOD.replace("{metin: {type: string}}", "{metin: {default: !!binary aGk=}}"),
        "test path with a stream (:)": GOOD.replace("tests/test_ana.py", "tests/test_ana.py:gizli"),
        "test path with a control char": GOOD.replace("tests/test_ana.py", '"tests/a\\x01.py"'),
        "device name id": GOOD.replace("id: kelime_say", "id: nul"),
    }
    for name, text in bad.items():
        check(f"manifest refused: {name}", _raises(lambda t=text: manifest.parse(t), gelistirme.ManifestHatasi))
    lib = manifest.parse(GOOD.replace("tur: arac", "tur: kutuphane").split("araclar:")[0]
                         + "izinler: {}\ntestler: [t.py]\n")
    check("manifest: kutuphane needs no tools", lib.tur == "kutuphane" and lib.araclar == ()
          and lib.izinler == {"llm": False, "ag": False})
    d = _TMP / "mf"
    shutil.rmtree(d, ignore_errors=True)
    (d / "tests").mkdir(parents=True)
    (d / manifest.DOSYA).write_text(GOOD, encoding="utf-8")
    check("manifest.load: missing test file refused", _raises(lambda: manifest.load(d), gelistirme.ManifestHatasi))
    (d / "tests" / "test_ana.py").write_text("def test(): pass\n", encoding="utf-8")
    check("manifest.load: ok with the test present", manifest.load(d).id == "kelime_say")
    check("manifest.load: no manifest refused",
          _raises(lambda: manifest.load(_TMP / "yok"), gelistirme.ManifestHatasi))


# ---------------------------------------------------------------- tree hash
def test_tree_hash() -> None:
    d = _TMP / "agac"
    shutil.rmtree(d, ignore_errors=True)
    (d / "pkg").mkdir(parents=True)
    (d / "pkg" / "a.py").write_text("print(1)\n", encoding="utf-8")
    (d / "b.txt").write_text("b", encoding="utf-8")
    paths._reset_for_tests()
    h1 = paths.tree_hash(d, cache=True)
    check("tree_hash: hex sha256", len(h1) == 64 and all(c in "0123456789abcdef" for c in h1))
    calls: list[str] = []
    real = paths._file_digest

    def counting(p):
        calls.append(str(p))
        return real(p)

    with patch.object(paths, "_file_digest", side_effect=counting):
        h2 = paths.tree_hash(d, cache=True)
        check("tree_hash: cached (no rehash on unchanged stat)", h2 == h1 and not calls, str(calls))
        h3 = paths.tree_hash(d, cache=False)
        check("tree_hash: cache=False rehashes every file", h3 == h1 and len(calls) == 2)
        calls.clear()
        check("tree_hash: default is uncached (integrity)", paths.tree_hash(d) == h1 and len(calls) == 2)
    (d / "b.txt").write_text("bb", encoding="utf-8")
    check("tree_hash: content change -> new hash", paths.tree_hash(d) != h1)
    (d / "b.txt").write_text("b", encoding="utf-8")
    check("tree_hash: restored content -> same hash", paths.tree_hash(d, cache=False) == h1)
    (d / "c").mkdir()
    check("tree_hash: empty dir ignored", paths.tree_hash(d) == h1)
    (d / "pkg" / "a.py").rename(d / "pkg" / "z.py")
    check("tree_hash: rename -> new hash", paths.tree_hash(d) != h1)
    other = _TMP / "baska"
    other.mkdir(exist_ok=True)
    if _junction(d / "link", other):
        check("tree_hash: link inside -> BaglantiVar", _raises(lambda: paths.tree_hash(d), gelistirme.BaglantiVar))
        os.rmdir(d / "link")
    secret = _TMP / "gizli.env"
    secret.write_text("KEY=x", encoding="utf-8")
    try:
        os.link(secret, d / "sabit.env")
        made = True
    except OSError:
        made = False
    if made:
        check("tree_hash: hard-linked file -> BaglantiVar",
              _raises(lambda: paths.tree_hash(d), gelistirme.BaglantiVar))
        check("tree_hash: hard link refused on the cached path too",
              _raises(lambda: paths.tree_hash(d, cache=True), gelistirme.BaglantiVar))
        check("links_in: hard-linked file found", "sabit.env" in paths.links_in(d), str(paths.links_in(d)))
        (d / "sabit.env").unlink()
        check("links_in: plain tree has none", paths.links_in(d) == [])
    else:
        print("[SKIP] hard link cases (cannot create a hard link here)")
    check("tree_hash: missing dir -> FileNotFoundError",
          _raises(lambda: paths.tree_hash(_TMP / "yok_agac"), FileNotFoundError))


# ---------------------------------------------------------------- registry
H1, H2, H3 = "1" * 64, "2" * 64, "3" * 64


def _promoted(eid: str, ver: str, h: str) -> int:
    sid = registry.snapshot_ekle(eid, h, kaynak="staging", boyut=10)
    registry.snapshot_durum(sid, "test_ediliyor")
    registry.snapshot_durum(sid, "gecti")
    registry.terfi_isaretle(eid, ver, sid, h, yedek_yolu=f"{eid}-{ver}.zip", yedek_hash="f" * 64)
    return sid


def test_transitions() -> None:
    _fresh()
    registry.eklenti_ekle("kelime_say")
    check("eklenti: aday", registry.eklenti("kelime_say")["durum"] == "aday")
    registry.eklenti_ekle("kelime_say")
    check("eklenti_ekle idempotent", len(registry.eklentiler()) == 1)
    sid = registry.snapshot_ekle("kelime_say", H1, kaynak="staging", boyut=10)
    check("snapshot: same hash -> same row", registry.snapshot_ekle("kelime_say", H1, kaynak="staging", boyut=10) == sid)
    check("snapshot: aday -> gecti refused",
          _raises(lambda: registry.snapshot_durum(sid, "gecti"), gelistirme.GecisHatasi))
    check("snapshot: unknown state refused",
          _raises(lambda: registry.snapshot_durum(sid, "harika"), gelistirme.GecisHatasi))
    registry.snapshot_durum(sid, "test_ediliyor")
    check("terfi: untested snapshot refused", _raises(lambda: registry.terfi_isaretle(
        "kelime_say", "1.0.0", sid, H1, yedek_yolu="z", yedek_hash="f" * 64), gelistirme.GecisHatasi))
    registry.snapshot_durum(sid, "gecti")
    before = registry.eklenti("kelime_say")
    check("terfi: hash mismatch refused (tested != promoted)", _raises(lambda: registry.terfi_isaretle(
        "kelime_say", "1.0.0", sid, H2, yedek_yolu="z", yedek_hash="f" * 64), gelistirme.GecisHatasi))
    check("terfi refusal changes nothing", registry.eklenti("kelime_say") == before and registry.surumler("kelime_say") == [])
    registry.terfi_isaretle("kelime_say", "1.0.0", sid, H1, yedek_yolu="k-1.zip", yedek_hash="f" * 64)
    e = registry.eklenti("kelime_say")
    check("pointer flip: active 1.0.0", e["durum"] == "etkin" and e["aktif_surum"] == "1.0.0" and not e["onceki_surum"])
    check("snapshot -> terfi_edildi", registry.snapshot(sid)["durum"] == "terfi_edildi")
    check("terfi: same version twice refused", _raises(lambda: _promoted("kelime_say", "1.0.0", H3),
                                                        gelistirme.GecisHatasi))
    _promoted("kelime_say", "1.1.0", H2)
    e = registry.eklenti("kelime_say")
    vs = {v["surum"]: v["durum"] for v in registry.surumler("kelime_say")}
    check("pointer flip: 1.1.0 active, 1.0.0 previous", e["aktif_surum"] == "1.1.0" and e["onceki_surum"] == "1.0.0"
          and vs == {"1.0.0": "pasif", "1.1.0": "etkin"}, str(vs))
    got = registry.geri_al("kelime_say", neden="saglik kontrolu kaldi")
    e = registry.eklenti("kelime_say")
    vs = {v["surum"]: v["durum"] for v in registry.surumler("kelime_say")}
    check("rollback: previous active, failed one bozuk", got == "1.0.0" and e["aktif_surum"] == "1.0.0"
          and vs == {"1.0.0": "etkin", "1.1.0": "bozuk"}, str((got, vs)))
    got = registry.geri_al("kelime_say", neden="yine kaldi")
    e = registry.eklenti("kelime_say")
    check("rollback without previous -> disabled", got is None and e["durum"] == "devre_disi"
          and e["aktif_surum"] is None, str(e))
    registry.kaldir("kelime_say")
    check("kaldir -> emekli", registry.eklenti("kelime_say")["durum"] == "emekli")
    registry.eklenti_ekle("supheli_x")
    registry.eklenti_durum("supheli_x", "supheli", neden="beyan disi istek")
    check("supheli is terminal for Lucy",
          _raises(lambda: registry.eklenti_durum("supheli_x", "etkin"), gelistirme.GecisHatasi))
    check("bad id refused by registry", _raises(lambda: registry.eklenti_ekle("../x"), ValueError))
    registry.oneri_ekle("daha-iyi-bellek", amac="bellek araması")
    registry.oneri_durum("daha-iyi-bellek", "inceleme_bekliyor", ref="refs/heads/lucy-oneri/20261122-daha-iyi-bellek",
                         commit="a" * 40)
    o = registry.oneri("daha-iyi-bellek")
    check("cekirdek_onerisi: inceleme_bekliyor with ref + commit", o["durum"] == "inceleme_bekliyor"
          and o["ref"].endswith("daha-iyi-bellek") and o["commit"] == "a" * 40)
    check("cekirdek_onerisi: birlesti only after review state",
          _raises(lambda: registry.oneri_durum("daha-iyi-bellek", "hazirlaniyor"), gelistirme.GecisHatasi))


def test_jobs_and_generation() -> None:
    _fresh()
    registry.eklenti_ekle("kelime_say")
    g0 = registry.nesil()
    jid = registry.is_baslat("kelime_say", "calistir")
    check("generation bumps on write", registry.nesil() > g0)
    g1 = registry.nesil()
    registry.eklenti("kelime_say")
    registry.bekleyen_isler()
    check("generation unchanged on read", registry.nesil() == g1)
    check("running job not pending-fetch", registry.bekleyen_isler() == [])
    registry.is_bitir(jid, "x" * (registry.SONUC_MAX + 500) + "SON")
    pend = registry.bekleyen_isler()
    check("finished job listed with CORE-made labels only",
          pend == [{"is_id": jid, "eklenti": "kelime_say", "islem": "calistir", "durum": "bitti"}], str(pend))
    got = registry.is_al(jid)
    check("result size-capped", got is not None and len(got["sonuc"]) <= registry.SONUC_MAX
          and got["kirpildi"] is True)
    again = registry.is_al(jid)
    check("result pruned after fetch", again is not None and again["durum"] == "alindi" and again["sonuc"] is None)
    check("fetched job no longer pending", registry.bekleyen_isler() == [])
    check("finish twice refused", _raises(lambda: registry.is_bitir(jid, "y"), gelistirme.GecisHatasi))
    j2 = registry.is_baslat("kelime_say", "test")
    registry.is_bitir(j2, "patladi", hata=True)
    check("failed job listed as hata", registry.bekleyen_isler()[0]["durum"] == "hata")
    check("bad islem refused", _raises(lambda: registry.is_baslat("kelime_say", "rm -rf"), ValueError))
    for _ in range(registry.ALINDI_SAKLA + 5):
        j = registry.is_baslat("kelime_say", "calistir")
        registry.is_bitir(j, "ok")
        registry.is_al(j)
    with registry._db() as db:
        n = db.execute(f"SELECT COUNT(*) FROM {registry.IS_TABLOSU} WHERE durum='alindi'").fetchone()[0]  # noqa: S608
    check("fetched rows pruned to a bound", n <= registry.ALINDI_SAKLA, str(n))


def test_reconcile() -> None:
    r = _fresh()
    paths.ensure_layout()
    registry.eklenti_ekle("kelime_say")
    sid = registry.snapshot_ekle("kelime_say", H1, kaynak="staging", boyut=1)
    registry.snapshot_durum(sid, "test_ediliyor")
    jid = registry.is_baslat("kelime_say", "calistir")
    with registry._db() as db:   # simulate rows owned by a dead process
        db.execute(f"UPDATE {registry.SNAPSHOT_TABLOSU} SET surec='999999:1.0' WHERE id=?", (sid,))  # noqa: S608
        db.execute(f"UPDATE {registry.IS_TABLOSU} SET surec='999999:1.0' WHERE id=?", (jid,))  # noqa: S608
    # an active version whose folder exists and matches
    vd = paths.version_dir("kelime_say", "1.0.0")
    vd.mkdir(parents=True)
    (vd / "manifest.yaml").write_text(GOOD, encoding="utf-8")
    hv = paths.tree_hash(vd, cache=False)
    s2 = registry.snapshot_ekle("kelime_say", hv, kaynak="staging", boyut=1)
    registry.snapshot_durum(s2, "test_ediliyor")
    registry.snapshot_durum(s2, "gecti")
    registry.terfi_isaretle("kelime_say", "1.0.0", s2, hv, yedek_yolu="k.zip", yedek_hash="f" * 64)
    part = paths.part_dir("kelime_say", "1.1.0")
    part.mkdir()
    (part / "yarim.py").write_text("x", encoding="utf-8")
    spart = r / "staging" / "kelime_say" / ("4" * 16 + ".part")
    spart.mkdir(parents=True)
    dangling_part = paths.part_dir("kelime_say", "9.9.9")
    dangling_target = _TMP / "sarkik_part_hedef"
    dangling_target.mkdir(exist_ok=True)
    has_dangling = _junction(dangling_part, dangling_target)
    if has_dangling:
        shutil.rmtree(dangling_target)
    out = registry.reconcile(restore_fn=lambda *a: False)
    check("reconcile: stale test_ediliyor -> aday", registry.snapshot(sid)["durum"] == "aday", str(out))
    check("reconcile: stale running job -> hata", registry.is_al(jid)["durum"] == "hata")
    check("reconcile: .part removed (extensions + staging)", not part.exists() and not spart.exists())
    if has_dangling:
        check("reconcile: dangling junction .part removed via snapshot.sil", not os.path.lexists(dangling_part))
    check("reconcile: matching active folder untouched",
          {v["surum"]: v["durum"] for v in registry.surumler("kelime_say")} == {"1.0.0": "etkin"})
    # live own-process rows are left alone
    s3 = registry.snapshot_ekle("kelime_say", H3, kaynak="staging", boyut=1)
    registry.snapshot_durum(s3, "test_ediliyor")
    registry.reconcile(restore_fn=lambda *a: False)
    check("reconcile: own live test row kept", registry.snapshot(s3)["durum"] == "test_ediliyor")
    # mismatched active folder: restore fails -> elle_degisti
    (vd / "manifest.yaml").write_text(GOOD + "# elle\n", encoding="utf-8")
    registry.reconcile(restore_fn=lambda *a: False)
    check("reconcile: mismatch + no restore -> elle_degisti",
          registry.surumler("kelime_say")[0]["durum"] == "elle_degisti")
    # missing active folder: restore succeeds -> geri_yuklendi
    shutil.rmtree(vd)
    calls: list[tuple] = []

    def restore(eid, ver, yol, yh):
        calls.append((eid, ver, yol, yh))
        vd.mkdir(parents=True)
        (vd / "manifest.yaml").write_text(GOOD, encoding="utf-8")
        return True

    registry.reconcile(restore_fn=restore)
    check("reconcile: missing folder restored from the verified zip -> geri_yuklendi",
          calls == [("kelime_say", "1.0.0", "k.zip", "f" * 64)]
          and registry.surumler("kelime_say")[0]["durum"] == "geri_yuklendi", str(calls))
    # restore that writes the wrong content does not count
    shutil.rmtree(vd)

    def bad_restore(*a):
        vd.mkdir(parents=True)
        (vd / "manifest.yaml").write_text("bozuk", encoding="utf-8")
        return True

    registry.reconcile(restore_fn=bad_restore)
    check("reconcile: restored content must match the hash",
          registry.surumler("kelime_say")[0]["durum"] == "elle_degisti")
    check("reconcile: active pointer kept", registry.eklenti("kelime_say")["aktif_surum"] == "1.0.0")


def test_reconcile_first_use() -> None:
    _fresh()
    registry.eklenti_ekle("a")
    sid = registry.snapshot_ekle("a", H1, kaynak="staging", boyut=1)
    registry.snapshot_durum(sid, "test_ediliyor")
    with registry._db() as db:
        db.execute(f"UPDATE {registry.SNAPSHOT_TABLOSU} SET surec='999999:1.0' WHERE id=?", (sid,))  # noqa: S608
    registry._reset_for_tests()   # a new process: the next call reconciles first
    check("reconcile runs on first use", registry.snapshot(sid)["durum"] == "aday")


def test_registry_gsec() -> None:
    _fresh()
    with patch.object(paths, "_real_mode", return_value=True),             patch("core.mind.autonomy.enabled", return_value=False):
        check("registry, real mode + G-SEC off: read -> GsecKapali",
              _raises(registry.eklentiler, gelistirme.GsecKapali))
        check("registry, real mode + G-SEC off: write -> GsecKapali",
              _raises(lambda: registry.eklenti_ekle("a"), gelistirme.GsecKapali))
    check("registry, G-SEC off: nothing was written", registry.eklentiler() == [])
    with patch.object(paths, "_real_mode", return_value=True),             patch("core.mind.autonomy.enabled", return_value=True):
        registry.eklenti_ekle("a")
        check("registry, real mode + G-SEC on: works", [e["id"] for e in registry.eklentiler()] == ["a"])


def test_forget_tables() -> None:
    from memory import retention

    check("FORGET_TABLES covers job results", registry.IS_TABLOSU in retention.FORGET_TABLES)


def main() -> int:
    for t in (test_temp_roots, test_check_root, test_real_mode_resolution, test_layout_and_containment,
              test_subpaths, test_manifest, test_tree_hash, test_transitions, test_jobs_and_generation,
              test_reconcile, test_reconcile_first_use, test_registry_gsec, test_forget_tables):
        t()
    check("real Gelistirme root untouched", os.path.exists(REAL_GEL) == REAL_GEL_EXISTED)
    check("real LucyYedek untouched", os.path.exists(REAL_YEDEK) == REAL_YEDEK_EXISTED)
    shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{'OK' if not FAILS else 'FAIL'}: gelistirme_kayit_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
