"""B1 — gizli bilgi tarayıcısı (ADR-026): commit'e anahtar girmez; rapor gizli metni içermez."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import secret_scan as S  # noqa: E402

PASS = 0
FAKE = "sk-" + "q7Wm2Lr9Tz4Kp8Vn3Hx6Bc1Df5"   # rastgele görünümlü sahte anahtar (hiçbir hesaba ait değil)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    f = S.scan_text(f"API_KEY = '{FAKE}'\nnormal satır\n", "x.py")
    check(len(f) == 1 and f[0]["kind"] == "api anahtarı" and f[0]["line"] == 1, f"bulundu: {f}")
    check(FAKE not in repr(f), "bulgu gizli metni içermez")
    check(S.scan_text(f"k = '{FAKE}'  # secret-scan: ignore", "x.py") == [], "işaretli satır atlanır")
    check(S.scan_text("print('sk-ABCDEFGHIJKLMNOP1234')", "t.py") == [], "açıkça sahte anahtar atlanır")
    check(S.scan_text("kart 4111 1111 1111 1111", "d.md") == [], "herkese açık test kartı atlanır")
    check(S.scan_text("password = getpass()", "a.py") == [], "kod içi 'password =' gürültü değil")
    check(S._skip("frontend/vendor/three/three.module.js") and S._skip("model/yamnet/yamnet.onnx"), "vendor/ikili atlanır")

    repo = Path(tempfile.mkdtemp(prefix="scan_repo_"))
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "bad.py").write_text(f"TOKEN = '{FAKE}'\n", encoding="utf-8")
    subprocess.run(["git", "add", "ok.py", "bad.py"], cwd=repo, check=True, env=env)
    with patch.object(S, "ROOT", repo):
        staged = S.scan_staged()
        check([x["where"] for x in staged] == ["bad.py"], f"commit'e girecek anahtar yakalanır: {staged}")
        subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "t"], cwd=repo, check=True, env=env)
        hist = S.scan_history()
        check(len(hist) == 1 and hist[0]["where"].endswith(":bad.py"), f"geçmişte de bulunur: {hist}")
    hook = (ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
    check("tools.secret_scan --staged" in hook, "pre-commit kancası tarar")
    print(f"GIZLI BILGI TARAMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
