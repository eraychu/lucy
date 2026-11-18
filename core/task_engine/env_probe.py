"""Ortam yoklaması — planlayıcı "bu makinede ne var?" sorusunu tahminle değil gerçekle cevaplasın (ADR-041).

Önbellekli (10 dk). Yalnız okur: Python sürümü ve kurulu paketler, VS Code / node / git PATH'te mi, bilinen klasörler,
görev kök klasörü. Ağ yok, model yok.
"""
from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
import time
from dataclasses import dataclass, field

CACHE_SEC = 600.0
PACKAGES = ("pygame", "tkinter", "PIL", "numpy", "requests", "openpyxl", "docx", "pypdf", "matplotlib", "flask")
_CACHE: dict = {}


@dataclass
class Env:
    python: str
    python_exe: str
    os_name: str
    packages: dict = field(default_factory=dict)    # ad -> True/False
    tools: dict = field(default_factory=dict)       # code/node/git -> yol ya da ""
    folders: dict = field(default_factory=dict)     # desktop/documents/downloads/workspace -> yol
    t: float = 0.0

    def summary(self) -> str:
        have = [k for k, v in self.packages.items() if v]
        miss = [k for k, v in self.packages.items() if not v]
        tools = [f"{k}={'var' if v else 'YOK'}" for k, v in self.tools.items()]
        return "\n".join([
            f"- İşletim sistemi: {self.os_name}",
            f"- Python {self.python} ({self.python_exe}); kurulu paketler: {', '.join(have) or 'yok'}; "
            f"kurulu DEĞİL: {', '.join(miss) or '-'}",
            f"- Komut satırı araçları: {', '.join(tools)} (code = VS Code)",
            "- Klasörler: " + "; ".join(f"{k}={v}" for k, v in self.folders.items()),
        ])


def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def probe(refresh: bool = False) -> Env:
    now = time.time()
    env = _CACHE.get("env")
    if env is not None and not refresh and now - env.t < CACHE_SEC:
        return env
    folders: dict = {}
    try:
        from tools.known_folders import known_folder

        folders.update({k: str(known_folder(k)) for k in ("desktop", "documents", "downloads")})
    except ImportError:
        folders["not"] = "bilinen klasörler okunamadı"
    try:
        from core.task_engine.workspace import root

        folders["workspace"] = str(root())
    except (ImportError, OSError):
        folders["workspace"] = ""
    env = Env(python=platform.python_version(), python_exe=sys.executable,
              os_name=f"{platform.system()} {platform.release()}",
              packages={p: _has(p) for p in PACKAGES},
              tools={t: shutil.which(t) or "" for t in ("code", "node", "git")},
              folders=folders, t=now)
    _CACHE["env"] = env
    return env
