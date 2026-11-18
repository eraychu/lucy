"""Gizli bilgi tarayıcısı — koruma katmanı 1 (B1, ADR-026; vizyon §17A "gizli bilgiler Git'e gönderilmez").

Kalıplar `core/secret_filter.py` ile ORTAK (tek kaynak). Çıktı yalnız konum + tür içerir; gizli metni ASLA
yazmaz (rapor da bir sızıntı olmasın).

Kullanım:
    python -m tools.secret_scan --staged      # commit'e girecekler (pre-commit kancası çağırır; bulgu → çıkış 1)
    python -m tools.secret_scan --history     # tüm git geçmişi (eklenen satırlar), rapor
    python -m tools.secret_scan --files a b   # belirli dosyalar

Bilinen test değerleri (herkese açık örnek kart/IBAN/TC) ve `secret-scan: ignore` işaretli satırlar atlanır.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import secret_filter  # noqa: E402

# Yüksek sinyalli türler (kod içinde "password = getpass()" gibi satırlar "parola alanı" diye gürültü üretmesin).
KINDS = {"özel anahtar", "api anahtarı", "token", "IBAN", "kart numarası", "TC kimlik"}
# Herkese açık örnek değerler (testler/belgeler): 4111… test kartı, örnek TR IBAN, örnek TC.
PUBLIC_EXAMPLES = {"4111111111111111", "TR330006100519786457841326", "10000000146"}
SKIP_SUFFIXES = {".pak", ".onnx", ".data", ".vrm", ".png", ".jpg", ".jpeg", ".gif", ".wav", ".mp3", ".ico",
                 ".db", ".sqlite", ".pyc", ".zip", ".exe", ".dll", ".woff", ".woff2", ".ttf", ".bin"}
IGNORE_MARK = "secret-scan: ignore"
SKIP_DIRS = ("frontend/vendor/", "node_modules/", ".venv/", "model/", "data/browser_profile/")
# Açıkça sahte test anahtarı (ör. "sk-ABCDEFGHIJKLMNOP1234"): ardışık alfabe dizisi gerçek anahtarda olmaz.
_FAKE_RE = re.compile(r"ABCDEFGHIJ|abcdefghij|0123456789|XXXXXXXX|xxxxxxxx")


def _git(*args: str) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", check=False)
    return res.stdout


def scan_text(text: str, where: str) -> list[dict]:
    out = []
    for lineno, line in enumerate(str(text or "").splitlines(), 1):
        if IGNORE_MARK in line:
            continue
        for kind, pos in secret_filter.findings(line):
            if kind not in KINDS:
                continue
            token = re.sub(r"[\s-]", "", line[pos:pos + 40])
            if any(token.startswith(ex) for ex in PUBLIC_EXAMPLES) or _FAKE_RE.search(line[pos:pos + 60]):
                continue
            out.append({"where": where, "line": lineno, "kind": kind})
    return out


def _skip(path: str) -> bool:
    p = str(path).replace("\\", "/")
    return Path(p).suffix.lower() in SKIP_SUFFIXES or p.startswith(SKIP_DIRS)


def scan_staged() -> list[dict]:
    names = [n for n in _git("diff", "--cached", "--name-only", "--diff-filter=ACM").splitlines() if n.strip()]
    found = []
    for name in names:
        if _skip(name):
            continue
        found += scan_text(_git("show", f":{name}"), name)
    return found


def scan_history() -> list[dict]:
    """Tüm dallardaki her commit'in EKLEDİĞİ satırlar."""
    found = []
    commit, path = "", ""
    lineno = 0
    for line in _git("log", "--all", "-p", "--no-color", "--unified=0", "--format=@@commit %h").splitlines():
        if line.startswith("@@commit "):
            commit = line.split()[1]
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("@@ "):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) - 1 if m else 0
        elif line.startswith("+") and not line.startswith("+++"):
            lineno += 1
            if path and not _skip(path):
                for f in scan_text(line[1:], f"{commit}:{path}"):
                    f["line"] = lineno
                    found.append(f)
    return found


def scan_files(paths: list[str]) -> list[dict]:
    found = []
    for p in paths:
        if _skip(p):
            continue
        try:
            found += scan_text(Path(p).read_text(encoding="utf-8", errors="replace"), p)
        except OSError:
            continue
    return found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--history", action="store_true")
    g.add_argument("--files", nargs="+")
    args = ap.parse_args(argv)
    found = scan_staged() if args.staged else scan_history() if args.history else scan_files(args.files)
    for f in found:
        print(f"[GİZLİ?] {f['where']}:{f['line']} — {f['kind']}")
    if found:
        print(f"{len(found)} olası gizli bilgi. Gerçekse kaldır; örnek/yanlış pozitifse satıra '{IGNORE_MARK}' ekle.")
        return 1
    scope = "commit'e girecek dosyalar" if args.staged else "git geçmişi" if args.history else "dosyalar"
    print(f"GİZLİ BİLGİ TARAMASI TEMİZ ({scope})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
