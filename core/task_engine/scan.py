"""Çalıştırılacak proje kodunun statik risk taraması (ADR-041; ADR-036 orantılı güvenlik).

Amaç kötü niyetli kodu kesin yakalamak değil (o G-SEC/Y2 kum havuzunun işi); Lucy'nin kendi hatası (T1) ya da dış
içerikten gelen talimatın (T2) çalışma klasörü dışına dokunan bir şeyi onaysız çalıştırmasını önlemek. İsabet varsa
çalıştırma R2 olur: Eray'a NEDENİYLE sorulur. Oyun/uygulama kodunun olağan hali (pygame döngüsü, dosyaya skor yazma)
isabet vermez.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

_RISKY_IMPORTS = {
    "socket": "ağ soketi", "ctypes": "Windows API (ctypes)", "winreg": "kayıt defteri", "_winreg": "kayıt defteri",
    "subprocess": "başka program çalıştırma", "requests": "ağ erişimi", "urllib": "ağ erişimi", "http": "ağ erişimi",
    "ftplib": "ağ erişimi", "smtplib": "e-posta gönderme", "paramiko": "uzak bağlantı", "win32api": "Windows API",
}
# Yalnız `os.`/`shutil.` üzerinde riskli (list.remove, platform.system oyun kodunda olağan → isabet sayılmaz).
_OS_CALLS = {
    "remove": "dosya silme", "unlink": "dosya silme", "rmdir": "klasör silme", "removedirs": "klasör silme",
    "rmtree": "klasör silme", "system": "kabuk komutu", "popen": "kabuk komutu", "startfile": "program/dosya açma",
    "chmod": "izin değiştirme", "kill": "süreç öldürme", "move": "dosya taşıma",
}
_ANY_ATTR_CALLS = {"rmtree": "klasör silme", "unlink": "dosya silme", "startfile": "program/dosya açma"}
_NAME_CALLS = {"eval": "dinamik kod", "exec": "dinamik kod", "__import__": "dinamik içe aktarma"}
_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/])")
_JS_RISKS = [(re.compile(r"child_process|require\(['\"]fs['\"]\)\.(?:unlink|rm)|\bexecSync\b"), "sistem erişimi (JS)"),
             (re.compile(r"\bfetch\(|XMLHttpRequest|WebSocket\("), "ağ erişimi (JS)")]
CODE_EXTS = (".py", ".pyw", ".js", ".mjs", ".ps1", ".bat", ".cmd")
_SKIP_DIRS = {".lucy", "__pycache__", "node_modules", ".git", "venv", ".venv"}


def scan_python(text: str) -> list[str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []   # derlenmeyen kod zaten çalışmaz; doğrulayıcı yakalar
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0]
                if root in _RISKY_IMPORTS:
                    hits.append(f"{_RISKY_IMPORTS[root]} ({a.name})")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _RISKY_IMPORTS:
                hits.append(f"{_RISKY_IMPORTS[root]} ({node.module})")
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute):
                base = fn.value.id if isinstance(fn.value, ast.Name) else ""
                if base in ("os", "shutil") and fn.attr in _OS_CALLS:
                    hits.append(f"{_OS_CALLS[fn.attr]} ({base}.{fn.attr})")
                elif fn.attr in _ANY_ATTR_CALLS:
                    hits.append(f"{_ANY_ATTR_CALLS[fn.attr]} ({fn.attr})")
            elif isinstance(fn, ast.Name) and fn.id in _NAME_CALLS:
                hits.append(f"{_NAME_CALLS[fn.id]} ({fn.id})")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and _ABS_PATH.match(node.value):
            hits.append(f"çalışma klasörü dışı mutlak yol ({node.value[:40]})")
    return sorted(set(hits))


def scan_text(text: str, filename: str) -> list[str]:
    ext = Path(filename).suffix.lower()
    if ext in (".py", ".pyw"):
        return scan_python(text)
    if ext in (".js", ".mjs"):
        return sorted({why for rx, why in _JS_RISKS if rx.search(text)})
    if ext in (".ps1", ".bat", ".cmd"):
        return ["kabuk betiği"]
    return []


def scan_workspace(ws: str | Path) -> dict[str, list[str]]:
    """{göreli dosya: [isabet]} — yalnız isabetli dosyalar."""
    ws = Path(ws)
    out: dict[str, list[str]] = {}
    for p in ws.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in CODE_EXTS or set(p.relative_to(ws).parts) & _SKIP_DIRS:
            continue
        try:
            hits = scan_text(p.read_text(encoding="utf-8", errors="replace"), p.name)
        except OSError:
            continue
        if hits:
            out[str(p.relative_to(ws))] = hits
    return out


def reason(hits: dict[str, list[str]]) -> str:
    return "; ".join(f"{f}: {', '.join(h[:3])}" for f, h in list(hits.items())[:3])
