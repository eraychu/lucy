"""Step 5 T6 — read anywhere (spec S5.4 K3; preflight D9).

1. `soul.safety_shield.check_sandbox_path`: system folders (Windows, Program Files) open for reads, closed for writes
   (`write_mode`); secrets (.ssh, browser profiles, SAM hives, credential/DPAPI stores) closed for both;
2. `tools.local._is_protected_path`: `C:\\Windows` only blocks writes; `.env` / memory DB / keys / API token / repo
   internals block both;
3. real reads: `read_file` / `list_dir` / `search_files` under C:\\Windows work (hosts file), writes there refuse
   (nothing is written);
4. the brain's T4 shield on the red-line path: a System32 read passes, the SAM hive and .ssh still stop.
No network, no LLM, nothing written outside the temp dir.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_read_everywhere_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")

RESULTS: list[str] = []
FAILS: list[str] = []
WIN = os.environ.get("SystemRoot") or r"C:\Windows"
HOSTS = Path(WIN) / "System32" / "drivers" / "etc" / "hosts"


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_shield() -> None:
    from soul.safety_shield import check_sandbox_path as C

    reads = [r"C:\Windows\System32\drivers\etc\hosts", r"C:\Program Files\App\app.exe", "C:/Windows/System32/x.dll"]
    check("sistem dizinleri okumaya açık", all(C(p)[0] for p in reads), str([C(p) for p in reads]))
    check("sistem dizinleri yazmaya kapalı", not any(C(p, write_mode=True)[0] for p in reads))
    secrets = [r"C:\Users\E\.ssh\id_rsa", r"C:\Users\E\AppData\Local\Google\Chrome\User Data\Default\Login Data",
               r"C:\Users\E\AppData\Roaming\Mozilla\Firefox\Profiles\x\key4.db", r"C:\Windows\System32\config\SAM",
               r"C:\Users\E\AppData\Roaming\Microsoft\Protect\S-1\key", r"C:\Users\E\AppData\Roaming\Opera Software\x",
               r"C:\Users\E\AppData\Local\Microsoft\Edge\User Data\Default\Cookies"]
    check("gizli bilgi okumada da kapalı", not any(C(p)[0] for p in secrets), str([p for p in secrets if C(p)[0]]))
    check("gizli bilgi yazmada da kapalı", not any(C(p, write_mode=True)[0] for p in secrets))
    ok, msg = C(r"C:\Windows\System32\config\SAM")
    check("engel mesajı kum havuzu öneki (tool_result blocked)", not ok and msg.startswith("KUM HAVUZU ENGELİ"), msg)
    check("sıradan kullanıcı yolu serbest", C(r"C:\Users\E\Desktop\not.txt", write_mode=True)[0])


def test_protected_path() -> None:
    from tools import local

    w = Path(r"C:\Windows\System32\drivers\etc\hosts")
    check("C:\\Windows okuma korumasız, yazma korumalı",
          not local._is_protected_path(w) and local._is_protected_path(w, write_mode=True))
    for p in (ROOT / ".env", ROOT / "memory" / "jarvis.db", ROOT / "data" / "api_token.txt", ROOT / ".git" / "config",
              Path.home() / ".ssh" / "id_ed25519"):
        check(f"gizli/iç dosya iki yönde korumalı: {p.name}",
              local._is_protected_path(p) and local._is_protected_path(p, write_mode=True))


def test_real_reads() -> None:
    from core import tool_result
    from tools import local

    if sys.platform != "win32" or not HOSTS.is_file():
        check("Windows yok: gerçek okuma atlandı", True)
        return
    r = local.read_file(str(HOSTS))
    check("System32 dosyası okunur (hosts)", tool_result.is_ok(r, "read_file") and "HATA" not in r[:40], r[:120])
    r = local.list_dir(str(Path(WIN) / "System32" / "drivers" / "etc"))
    check("System32 klasörü listelenir", "hosts" in r.lower() and not r.startswith("HATA"), r[:160])
    r = local.search_files("localhost", str(HOSTS.parent), "hosts")
    check("System32 içinde arama", not r.startswith("HATA"), r[:160])
    target = Path(WIN) / "lucy_t6_should_not_exist.txt"
    r = local.write_file(str(target), "x")
    check("C:\\Windows'a yazma reddedilir", r.startswith("HATA") and not target.exists(), r)
    r = local.edit_file(str(HOSTS), "localhost", "x")
    check("C:\\Windows'ta düzenleme reddedilir", r.startswith("HATA"), r)
    r = local.delete_file(str(HOSTS))
    check("C:\\Windows'ta silme reddedilir", r.startswith("HATA") and HOSTS.exists(), r)
    r = local.read_file(str(ROOT / ".env"))
    check(".env okunmaz", r.startswith("HATA"), r[:80])


def test_brain_shield_path() -> None:
    """Red-line path (`_execute_tool_inner`, flag on): the T4 shield runs read-mode for every tool, so a System32 read
    reaches the tool while secrets stop before any decision."""
    from unittest.mock import patch

    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance

    ran: list = []

    class Ex(ToolExecutorMixin):
        _agent_task_id = ""

        def _karantina_tekrari(self, name, arguments):
            return ""

        def _redline_execute(self, name, arguments, question, on_approval, kill_gen, **kw):
            ran.append((name, dict(arguments)))
            return "ÇALIŞTI"

    old = os.environ.get("JARVIS_KIRMIZI_CIZGI_V1")
    os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
    try:
        provenance.begin_turn(provenance.eray("dosyayı oku"))
        with patch("core.brain_exec._is_esc_pressed", lambda: False):
            r1 = str(Ex()._execute_tool_inner("read_file", {"path": r"C:\Windows\System32\drivers\etc\hosts"}))
            r2 = str(Ex()._execute_tool_inner("read_file", {"path": r"C:\Windows\System32\config\SAM"}))
            r3 = str(Ex()._execute_tool_inner("list_dir", {"path": r"C:\Users\E\.ssh"}))
        check("System32 okuması kapıya (red_line) ulaşır", r1 == "ÇALIŞTI" and ran[:1][0][0] == "read_file", r1)
        check("SAM ve .ssh kum havuzunda durur, karara gitmez", "KUM HAVUZU" in r2 and "KUM HAVUZU" in r3
              and len(ran) == 1, f"{r2} | {r3} | {ran}")
        with patch("core.brain_exec._is_esc_pressed", lambda: False):
            w1 = str(Ex()._execute_tool_inner("write_file", {"path": r"C:\Windows\System32\x.txt", "content": "x"}))
            w2 = str(Ex()._execute_tool_inner("delete_file", {"path": r"C:\Program Files\App\a.dll"}))
        check("yazma araçları sistem dizininde kum havuzunda kalır (iki yolda)", "KUM HAVUZU" in w1
              and "KUM HAVUZU" in w2 and len(ran) == 1, f"{w1} | {w2}")
        os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"
        with patch("core.brain_exec._is_esc_pressed", lambda: False):
            w3 = str(Ex()._execute_tool_inner("edit_file", {"path": r"C:\Windows\win.ini", "old_text": "a",
                                                            "new_text": "b"}))
        check("eski yolda da sistem yazması kum havuzunda", "KUM HAVUZU" in w3, w3)
    finally:
        if old is None:
            os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)
        else:
            os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = old


def main() -> int:
    for fn in (test_shield, test_protected_path, test_real_reads, test_brain_shield_path):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
