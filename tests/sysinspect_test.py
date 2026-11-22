"""sysinspect: read-only inspection, secret scrub, fault tolerance (fake sources only)."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import sysinspect as si  # noqa: E402


def _inspector():
    return si.SysInspect({
        "processes": lambda: [
            {"pid": 1, "name": "chrome.exe", "exe": r"C:\x\chrome.exe",
             "cmdline": ["chrome.exe", "--password=hunter2", "--api-key", "abcd1234efgh", "https://u:pw@h.com/a?token=zzz"],
             "ppid": 0, "username": "eray"},
            {"pid": 2, "name": "calc.exe", "exe": "", "cmdline": None, "ppid": 1, "username": ""},
        ],
        "services": lambda: [
            {"name": "Spooler", "display_name": "Print", "status": "running", "start_type": "auto",
             "binpath": r"C:\w\spool.exe -token=SECRETVALUE"},
            {"name": "X", "display_name": "x", "status": "stopped", "start_type": "manual", "binpath": ""},
        ],
        "startup": lambda: [{"source": "HKCU\\Run", "name": "App", "command": "app.exe secret=abc123"}],
        "apps": lambda: [{"name": "B", "version": "1"}, {"name": "A", "version": "2"}, {"name": "A", "version": "2"}],
        "disks": lambda: [{"mount": "C:\\", "total": 10, "used": 5, "free": 5, "percent": 50.0}],
        "memory": lambda: {"total": 8, "available": 4, "percent": 50.0},
        "errors": lambda limit: [{"log": "System", "source": "disk", "date": "d",
                                  "message": "failed password=abc999 for user"}][:limit],
    })


def test_scrub_masks_secrets():
    out = si.scrub("run --password=hunter2 --token abc12345 https://u:pw@h.com/a?api_key=zzz Bearer abcdefghijkl")
    for leak in ("hunter2", "abc12345", ":pw@", "zzz", "abcdefghijkl"):
        assert leak not in out, (leak, out)
    assert "[gizli]" in out


def test_scrub_real_looking_secrets():
    """Real-shaped secrets inside longer command lines / event text never survive."""
    cases = {
        'node srv.js {"password":"hunter2x","user":"e"}': "hunter2x",
        "set PGPASSWORD=s3cr3tPg && psql": "s3cr3tPg",
        "aws AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY run": "wJalrXUtnFEMI",
        "curl -H Authorization: Basic dXNlcjpwYXNzd29yZA== x": "dXNlcjpwYXNzd29yZA",
        "git clone https://eray:gh/pw9@github.com/x/y": "gh/pw9",
        "open https://h.com/cb?code=4/0AbCdEf123&state=ok": "0AbCdEf123",
        "open https://h.com/#access_token=ya29.a0AfH6&x=1": "ya29.a0AfH6",
        "app.exe --client-secret=Zx9q --refresh_token R1tq": "R1tq",
        "app.exe --parola Kedi12 --x": "Kedi12",
        "failed: şifre: Kedi1234! for user": "Kedi1234",
        "tool ghp_abcdefghijklmnopqrstuvwxyz0123456789 go": "ghp_abcdef",  # secret-scan: ignore (fake fixture for the scrubber)
        "bot xoxb-123456789012-abcdefABCDEF go": "abcdefABCDEF",  # secret-scan: ignore (fake fixture for the scrubber)
        "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_Xg end": "dozjgNryP4J3",  # secret-scan: ignore (fake fixture for the scrubber)
        "key sk-proj-AbCdEfGhIjKlMnOpQrSt1234 end": "AbCdEfGhIjKl",  # secret-scan: ignore (fake fixture for the scrubber)
        "-----BEGIN RSA PRIVATE KEY-----MIIEow end": "MIIEow",  # secret-scan: ignore (fake fixture for the scrubber)
    }
    for text, leak in cases.items():
        out = si.scrub(text)
        assert leak not in out, (text, out)


def test_scrub_keeps_plain_names_readable():
    """Whole-text password heuristic must not eat process names / event sources / prose."""
    for plain in ("RuntimeBroker.exe", "MsMpEng.exe", "Microsoft-Windows-Kernel-Power", "DefaultAccount-1234",
                  "Session 0 terminated", "The service entered the stopped state.", "10.0.19041.1",
                  r"C:\Program Files\App\app.exe --type=renderer --lang=tr"):
        assert si.scrub(plain) == plain, (plain, si.scrub(plain))
    assert si.scrub("x" * 500, limit=None) == "x" * 500


def test_scrub_long_token_and_bound():
    tok = "a1" * 20
    assert tok not in si.scrub(f"x {tok} y")
    assert len(si.scrub("z" * 5000)) <= si.STR_LIMIT + 3
    assert si.scrub(None) == ""


def test_processes_scrubbed_and_filtered():
    rows = _inspector().processes()
    blob = repr(rows)
    assert "hunter2" not in blob and "abcd1234efgh" not in blob and "token=zzz" not in blob
    assert [r["name"] for r in _inspector().processes("calc")] == ["calc.exe"]
    assert rows[1]["cmdline"] == ""


def test_services_startup_apps_scrubbed():
    insp = _inspector()
    assert "SECRETVALUE" not in repr(insp.services())
    assert [s["name"] for s in insp.services(state="stopped")] == ["X"]
    assert "abc123" not in repr(insp.startup_entries())
    apps = insp.installed_apps()
    assert [a["name"] for a in apps] == ["A", "B"]


def test_errors_scrubbed_and_summary():
    insp = _inspector()
    assert "abc999" not in repr(insp.recent_errors())
    s = insp.summary()
    assert s["process_count"] == 2 and s["memory"]["percent"] == 50.0 and s["disk"][0]["used"] == 5


def test_source_failure_never_raises():
    def boom(*a, **k):
        raise OSError("denied")
    insp = si.SysInspect({k: boom for k in ("processes", "services", "startup", "apps", "disks", "memory", "errors")})
    assert insp.processes() == [] and insp.services() == [] and insp.startup_entries() == []
    assert insp.installed_apps() == [] and insp.disk() == [] and insp.memory() == {}
    assert insp.recent_errors() == []
    assert insp.summary()["process_count"] == 0


def test_limit_applied():
    insp = si.SysInspect({"processes": lambda: [{"pid": i, "name": f"p{i}"} for i in range(50)]})
    assert len(insp.processes(limit=7)) == 7


def test_parse_wevtutil():
    txt = "Event[0]:\n  Source: Srv\n  Date: 2026\n  Description:\n  boom happened\n  more\nEvent[1]:\n  Source: B\n"
    ev = si._parse_wevtutil(txt, "System")
    assert len(ev) == 2 and ev[0]["message"] == "boom happened more" and ev[1]["source"] == "B"


def test_module_is_read_only_and_offline():
    """K8 ratchet: no write/network/destructive primitives in the module source."""
    src = Path(si.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    banned_calls = {"remove", "unlink", "rmtree", "rename", "replace", "kill", "terminate", "system", "popen",
                    "SetValueEx", "CreateKey", "DeleteKey", "DeleteValue", "write_text", "write_bytes",
                    "urlopen", "connect", "socket", "startfile", "Popen", "call", "check_call", "check_output",
                    "send_signal", "suspend", "resume", "nice", "ionice", "cpu_affinity", "putenv", "chmod"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            nm = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            assert nm not in banned_calls, nm
            if nm == "run":  # the only subprocess: a fixed read-only `wevtutil qe` argv
                argv = node.args[0] if node.args else None
                assert isinstance(argv, ast.List) and len(argv.elts) >= 2, ast.dump(node)
                head = [e.value for e in argv.elts[:2] if isinstance(e, ast.Constant)]
                assert head == ["wevtutil", "qe"], head
                assert not any(isinstance(e, ast.Constant) and str(e.value).lower().startswith("/r:")
                               for e in argv.elts), "remote event query"
                kws = {k.arg for k in node.keywords}
                assert "shell" not in kws and "timeout" in kws
            if nm == "open":
                modes = [a.value for a in node.args[1:2] if isinstance(a, ast.Constant)]
                assert not any(set(str(m)) & set("wax+") for m in modes)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] + ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            assert not any(m.split(".")[0] in {"requests", "urllib", "socket", "http", "httpx", "aiohttp"} for m in mods)
    assert "KEY_WRITE" not in src and "KEY_ALL_ACCESS" not in src
    for word in ("taskkill", "sc.exe", "reg add", "reg delete", "environ[", "os.environ.get(\"PATH"):
        assert word not in src, word
    assert "Thread(" not in src  # nothing starts in the background (G-SEC)


def test_process_env_never_collected():
    """Process environment blocks are not read (they carry secrets wholesale)."""
    src = Path(si.__file__).read_text(encoding="utf-8")
    assert '"environ"' not in src and ".environ()" not in src


def test_real_sources_smoke():
    insp = si.SysInspect()
    assert insp.memory().get("total", 1) > 0
    assert isinstance(insp.processes(limit=5), list)
    assert isinstance(insp.disk(), list)


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
