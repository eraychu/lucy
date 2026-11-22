"""Süreç çalıştırma: süre sınırı, iptal, süreç AĞACINI öldürme (ADR-041; ADR-019 "iptal alt süreci öldürür").

`subprocess.run(timeout=…)` yalnız doğrudan çocuğu öldürür; pygame gibi alt süreçler yetim kalıyordu. Burada her
zaman `taskkill /T /F` (Windows) ile ağaç öldürülür. Komut her zaman LİSTE olarak verilir (kabuk yok → enjeksiyon yok);
"{python}" yer tutucusu bu yorumlayıcıya çevrilir.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

OUT_MAX = 6000
ERR_MAX = 3000
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


@dataclass
class ProcResult:
    code: int | None
    out: str
    err: str
    timed_out: bool = False
    cancelled: bool = False
    secs: float = 0.0

    @property
    def ok(self) -> bool:
        return self.code == 0 and not self.timed_out and not self.cancelled

    def text(self) -> str:
        """Araç sonucu: `tool_result` öneki ile başlar (çıkış kodu ≠ 0 artık "başarılı" sayılmaz)."""
        if self.cancelled:
            head = "HATA: iptal edildi; süreç ağacı durduruldu"
        elif self.timed_out:
            head = f"ZAMAN AŞIMI: {self.secs:.0f} sn içinde bitmedi; süreç ağacı durduruldu"
        elif self.code == 0:
            head = "TAMAM (çıkış 0)"
        else:
            head = f"BAŞARISIZ (çıkış {self.code})"
        parts = [head]
        if self.out.strip():
            parts.append("[çıktı]\n" + self.out.strip()[-OUT_MAX:])
        if self.err.strip():
            parts.append("[hata akışı]\n" + self.err.strip()[-ERR_MAX:])
        return "\n".join(parts)


def normalize(cmd) -> list[str]:
    if isinstance(cmd, str):
        cmd = shlex.split(cmd, posix=False)
    out = [str(c).strip('"') for c in (cmd or [])]
    return [sys.executable if c in ("{python}", "python", "python3", "py") and i == 0 else c
            for i, c in enumerate(out)]


def _env(extra: dict | None) -> dict:
    env = dict(os.environ)
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYGAME_HIDE_SUPPORT_PROMPT": "1"})
    env.update({str(k): str(v) for k, v in (extra or {}).items()})
    return env


def ortam(extra: dict | None = None) -> dict:
    """Çalıştırılan sürecin GERÇEK ortamı (`run`/`launch` ile birebir; Görev 9 düzeltme 2: kırmızı çizgi kodun ortama
    bağlı değerlerini bununla çözer)."""
    return _env(extra)


def kill_tree(pid: int) -> None:
    """Tree kill (single implementation in `core.proc_handles`)."""
    from core import proc_handles

    proc_handles.kill_tree(pid)


def _killed() -> bool:
    try:
        from soul import safety_shield

        return safety_shield.is_killed()
    except ImportError:
        return False


def alive(pid: int) -> bool:
    try:
        import psutil

        p = psutil.Process(int(pid))
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except Exception:  # noqa: BLE001 — psutil.NoSuchProcess/AccessDenied: yaşamıyor say
        return False


def run(cmd, cwd: str | Path, timeout: float = 60.0, env: dict | None = None,
        cancel_event: threading.Event | None = None) -> ProcResult:
    """Komutu çalıştır, çıktıyı topla; süre/iptal aşılırsa süreç ağacını öldür."""
    argv = normalize(cmd)
    t0 = time.monotonic()
    proc = subprocess.Popen(argv, cwd=str(cwd), env=_env(env), stdout=subprocess.PIPE,  # noqa: S603 — liste, kabuk yok
                            stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW | _NEW_GROUP)
    from core import proc_handles

    proc_handles.track(proc.pid, "gorev: " + " ".join(argv)[:120])   # T5: the kill switch reaches this tree
    box: dict = {}

    def pump():
        out, err = proc.communicate()
        box["out"], box["err"] = out, err

    th = threading.Thread(target=pump, daemon=True)
    th.start()
    timed_out = cancelled = False
    while th.is_alive():
        th.join(0.2)
        if (cancel_event is not None and cancel_event.is_set()) or _killed():
            cancelled = True
            break
        if time.monotonic() - t0 > timeout:
            timed_out = True
            break
    if th.is_alive():
        kill_tree(proc.pid)
        th.join(5)
    proc_handles.untrack(proc.pid)
    dec = (lambda b: (b or b"").decode("utf-8", "replace"))
    return ProcResult(code=proc.returncode, out=dec(box.get("out")), err=dec(box.get("err")), timed_out=timed_out,
                      cancelled=cancelled, secs=round(time.monotonic() - t0, 2))


def launch(cmd, cwd: str | Path, env: dict | None = None, log_dir: str | Path | None = None) -> subprocess.Popen:
    """Pencereli programı arka planda başlat (çıktı dosyaya); PID göreve kaydedilir, iptalde öldürülür."""
    argv = normalize(cmd)
    logs = Path(log_dir or Path(cwd) / ".lucy")
    logs.mkdir(parents=True, exist_ok=True)
    out = open(logs / "calisma_cikti.txt", "wb")   # noqa: SIM115 — süreç yaşadıkça açık kalmalı
    err = open(logs / "calisma_hata.txt", "wb")    # noqa: SIM115
    p = subprocess.Popen(argv, cwd=str(cwd), env=_env(env), stdout=out, stderr=err,  # noqa: S603 — liste, kabuk yok
                         stdin=subprocess.DEVNULL, creationflags=_NEW_GROUP)
    from core import proc_handles

    proc_handles.track(p.pid, "gorev penceresi: " + " ".join(argv)[:120])   # T5: the kill switch reaches this tree
    return p
