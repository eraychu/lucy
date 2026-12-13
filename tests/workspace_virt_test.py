"""Workspace containment under Windows file virtualization + actionable path-rejection facts.

A path is judged by where it nominally is AND where it really is, both views resolved the same way (the MSIX redirect
`%LOCALAPPDATA%\\X` -> `%LOCALAPPDATA%\\Packages\\<pkg>\\LocalCache\\Local\\X` is mapped back). Real escapes (`..`,
absolute paths elsewhere, junctions pointing out) are still rejected. Temp folders + directory junctions only."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
_SAVED_LA = os.environ.get("LOCALAPPDATA")
_SAVED_ROOT = os.environ.get("JARVIS_DATA_ROOT")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def junction(link: Path, target: Path) -> bool:
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return r.returncode == 0


def fake_appdata():
    """tmp/Local (as LOCALAPPDATA) with a Packages/Claude_x/LocalCache/Local mirror."""
    base = Path(tempfile.mkdtemp(prefix="wv_")).resolve()
    la = base / "Local"
    virt = la / "Packages" / "Claude_x" / "LocalCache" / "Local"
    virt.mkdir(parents=True)
    os.environ["LOCALAPPDATA"] = str(la)
    os.environ.pop("JARVIS_DATA_ROOT", None)
    return base, la, virt


def test_plain_containment():
    from core.task_engine.workspace import WorkspaceError, resolve_in

    ws = Path(tempfile.mkdtemp(prefix="wv_ws_")).resolve()
    (ws / "notlar").mkdir()
    check(resolve_in(ws, "notlar/inceleme.md") == ws / "notlar" / "inceleme.md", "nested new file inside")
    check(resolve_in(ws, ".") == ws, "root itself")
    for bad in ("../x.md", "notlar/../../x.md", str(ws.parent / "baska.md"), "C:/Windows/win.ini"):
        try:
            resolve_in(ws, bad)
            check(False, f"{bad} must be rejected")
        except WorkspaceError as exc:
            msg = str(exc)
            check(bad in msg, f"message names the path checked: {msg}")
            check(os.path.realpath(str(ws)) in msg and "çözümlenen konum" in msg and "izin verilen" in msg,
                  f"message names the resolved path and the allowed root: {msg}")
            check("Ne yapmalı" in msg, f"message says what to do instead: {msg}")


def test_redirected_subfolder_is_inside():
    """The M62 case: the workspace root resolves to itself but its subfolder resolves into the package cache."""
    from core.task_engine.workspace import resolve_in

    base, la, virt = fake_appdata()
    ws = la / "Lucy" / "Arsiv"
    ws.mkdir(parents=True)
    real_notlar = virt / "Lucy" / "Arsiv" / "notlar"
    real_notlar.mkdir(parents=True)
    if not junction(ws / "notlar", real_notlar):
        print("  (junction unavailable: redirect simulation skipped)")
        return
    check(os.path.realpath(str(ws / "notlar")) != str(ws / "notlar"), "precondition: subfolder resolves elsewhere")
    p = resolve_in(ws, "notlar/inceleme.md")
    check(Path(os.path.realpath(str(p))).name == "inceleme.md", f"redirected path accepted: {p}")
    check(resolve_in(ws, "notlar") is not None, "the redirected folder itself is accepted")


def test_junction_out_is_rejected():
    from core.task_engine.workspace import WorkspaceError, resolve_in

    base, la, virt = fake_appdata()
    ws = la / "Lucy" / "Arsiv"
    ws.mkdir(parents=True)
    elsewhere = base / "baska"
    elsewhere.mkdir()
    if not junction(ws / "cikis", elsewhere):
        print("  (junction unavailable: escape check skipped)")
        return
    try:
        resolve_in(ws, "cikis/x.md")
        check(False, "a junction pointing out of the workspace must be rejected")
    except WorkspaceError as exc:
        check("sembolik bağ" in str(exc) or "kavşak" in str(exc), f"escape reason named: {exc}")
    # a junction into the package mirror of a DIFFERENT folder is also out
    other = virt / "Baska"
    other.mkdir()
    if junction(ws / "baska", other):
        try:
            resolve_in(ws, "baska/x.md")
            check(False, "redirect to a different folder is an escape")
        except WorkspaceError:
            check(True, "different mirrored folder rejected")


def test_devirtualize():
    from core.data_paths import devirtualize

    base, la, virt = fake_appdata()
    n = os.path.normcase
    check(devirtualize(virt / "Lucy" / "a") == n(la / "Lucy" / "a"), "Local mirror maps back")
    check(devirtualize(la / "Lucy" / "a") == n(la / "Lucy" / "a"), "nominal path unchanged")
    check(devirtualize(base / "x") == n(base / "x"), "unrelated path unchanged")
    rd = la / "Packages" / "Claude_x" / "LocalCache" / "Roaming" / "R"
    check(devirtualize(rd) == n(la.parent / "Roaming" / "R"), "Roaming mirror maps to AppData\\Roaming")
    check(devirtualize(la / "Packages" / "Claude_x" / "Settings" / "s") == n(la / "Packages" / "Claude_x" / "Settings" / "s"),
          "non-LocalCache package folders stay")


def test_virtualization_detection():
    from core import data_paths

    base, la, virt = fake_appdata()
    data_paths.file_virtualization(refresh=True)
    check(data_paths.file_virtualization(refresh=True) is None, "no redirect: None")
    check(data_paths.virtualization_line() == "", "no redirect: no fact line")
    pid = os.getpid()
    mirror = virt / f"_lucy_probe_{pid}"
    mirror.mkdir()
    link = la / f"_lucy_probe_{pid}"
    if junction(link, mirror):
        info = data_paths.file_virtualization(refresh=True)
        check(info is not None and info["msix"] is True, f"redirect detected: {info}")
        check(os.path.normcase(info["actual_root"]) == os.path.normcase(str(virt / "Lucy")), f"actual root: {info}")
        line = data_paths.virtualization_line()
        check("yönlendirilmiş bir konumda" in line and str(virt / "Lucy") in line, f"fact line: {line}")
        subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True)   # junction only, not its target
    data_paths._VIRT.update(done=False, info=None)


def test_verifier_failure_message_is_actionable():
    from core.task_engine import verify

    ws = Path(tempfile.mkdtemp(prefix="wv_ws_")).resolve()
    ok, detail = verify.run_check({"kind": "file_exists", "params": {"path": "../dis/inceleme.md"}}, ws)
    check(ok is False and "../dis/inceleme.md" in detail and os.path.realpath(str(ws)) in detail
          and "Ne yapmalı" in detail, detail)


def test_proje_tool_message_and_failure_cut():
    from core.task_engine import step_runner, ws_tools

    ws = Path(tempfile.mkdtemp(prefix="wv_ws_")).resolve()
    ctx = type("C", (), {"workspace": str(ws)})()
    out = ws_tools.yaz({"path": "../x.md", "content": "a"}, ctx)
    check(out.startswith("KUM HAVUZU ENGELİ") and "çözümlenen konum" in out and "izin verilen" in out, out)
    long_fail = "a" * 3000 + "SON"
    m = type("M", (), {"goal": "g", "method": {}, "assumptions": [], "workspace": str(ws), "steps": [], "cursor": 0})()
    step = type("S", (), {"idx": 0, "title": "t", "intent": "i", "checks": []})()
    msgs = step_runner.build_messages(m, step, prev_summaries=[], notes=[], last_failure=long_fail)
    check("SON" in msgs[1]["content"], "a 3,000-char failure is no longer cut at 1,500")
    msgs = step_runner.build_messages(m, step, prev_summaries=[], notes=[], last_failure="b" * 9000)
    check(len(msgs[1]["content"]) < 6000, "still bounded")


def main():
    failed = []
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn()
                    print(f"  ok  {name}")
                except Exception as exc:  # noqa: BLE001 - report every failing case
                    import traceback

                    failed.append(name)
                    print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
                    traceback.print_exc(limit=4)
    finally:
        for k, v in (("LOCALAPPDATA", _SAVED_LA), ("JARVIS_DATA_ROOT", _SAVED_ROOT)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if failed:
        print(f"CALISMA ALANI YONLENDIRME TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"CALISMA ALANI YONLENDIRME TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
