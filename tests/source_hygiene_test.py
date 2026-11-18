"""Kaynak hijyeni: izlenen metin dosyalarında görünmez kontrol karakteri olmasın.

2026-11-18: kabuk heredoc'u ile yazılan bir regex'teki `\b` gerçek geri silme karakterine (0x08) dönüştü;
`tool_policy` "kapa" kalıbı sessizce çalışmadı, katalog üreticisi jest havuzlarını göremedi. Bu test yakalar.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTS = (".py", ".js", ".md", ".json", ".yaml", ".yml", ".html", ".css", ".txt")
SKIP = ("frontend/vendor/",)


def main():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.split("\n")
    bad = []
    for f in files:
        if not f.endswith(EXTS) or f.startswith(SKIP):
            continue
        try:
            s = (ROOT / f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        n = sum(1 for c in s if ord(c) < 32 and c not in "\n\r\t")
        if n:
            bad.append(f"{f} ({n})")
    assert not bad, "kontrol karakteri içeren dosyalar: " + ", ".join(bad)
    print("KAYNAK HIJYENI TESTI GECTI")


if __name__ == "__main__":
    sys.exit(main())
