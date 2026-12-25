"""Doğrulayıcı kaydı — görev başarısının TEK kaynağı (ADR-041; ilke 11: komut başarı kanıtı değildir).

Her doğrulayıcı `(ok, ayrıntı)` döndürür: True (kanıtlandı) / False (kanıtla başarısız) / None (bakılamadı — ör.
kod çalıştırma onayı yok). Modelin "bitti" demesi hiçbir yerde başarı sayılmaz.

Genişletme: yeni iş türü için `@verifier("ad", ...)` ile bir işlev eklemek yeter; planlayıcı listeyi `describe()`
ile okur, motor değişmez. Bilerek `tools/computer_eval` kontrollerini KULLANMAZ: ölçüm bağımsız kalmalı (ortak bir
hata ikisini birden geçirmesin).

`ekranda` (12-16 long jobs): a GUI step's result is judged on the screen by Lucy's own eye (`screen_judge`): the window's
element tree, her eyes on its picture when the tree cannot tell; only "evet" passes.
"""
from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.task_engine import proc
from core.task_engine.workspace import WorkspaceError, resolve_in

_SKIP_DIRS = {".lucy", "__pycache__", ".venv", "venv", "node_modules", ".git"}
SKIP_DIRS = frozenset(_SKIP_DIRS)   # public view (T10 end critic hashes the same files)


@dataclass
class VerifyContext:
    """Doğrulayıcının dünyaya dokunuş izinleri. `allow_run(komut)` kod çalıştırma onayını sorar (görev içi bellekli)."""
    allow_run: Callable[..., bool] = lambda _cmd, env=None: False   # (komut, env=None); env yalnız verilince geçer
    cancel_event: threading.Event | None = None
    on_spawn: Callable[[int], None] = lambda _pid: None
    notes: list = field(default_factory=list)
    why: str = ""   # why the last `allow_run` said no (the gate's reason; set by the engine, read by the verifiers)
    obsolete: Callable[[], bool] | None = None


@dataclass(frozen=True)
class Verifier:
    kind: str
    fn: Callable
    params: str
    desc: str
    runs_code: bool = False
    reads_artifact: bool = False


VERIFIERS: dict[str, Verifier] = {}


def verifier(kind: str, params: str, desc: str, runs_code: bool = False, *, reads_artifact: bool = False):
    def deco(fn):
        VERIFIERS[kind] = Verifier(kind, fn, params, desc, runs_code, reads_artifact)
        return fn
    return deco


def describe() -> str:
    """Planlayıcı için: kullanılabilir doğrulayıcılar."""
    return "\n".join(f"- {v.kind}({v.params}): {v.desc}" + (" [kodu çalıştırır]" if v.runs_code else "")
                     for v in VERIFIERS.values())


def _fold(s: str) -> str:
    return str(s or "").replace("İ", "i").casefold()


def _files(ws: Path, pattern: str) -> list[Path]:
    return [p for p in ws.glob(pattern) if p.is_file() and not (set(p.relative_to(ws).parts) & _SKIP_DIRS)]


@verifier("file_exists", "path", "çalışma klasöründe dosya var ve boş değil", reads_artifact=True)
def _file_exists(ws: Path, ctx: VerifyContext, path: str):
    p = resolve_in(ws, path)
    if not p.is_file():
        return False, f"{path} yok"
    size = p.stat().st_size
    return size > 0, f"{path} {size} bayt"


@verifier("file_contains", "path, text", "dosya metni içeriyor (büyük/küçük harf duyarsız)", reads_artifact=True)
def _file_contains(ws: Path, ctx: VerifyContext, path: str, text: str):
    if not isinstance(text, str) or not text.strip():
        return False, "aranacak metin boş olamaz"
    p = resolve_in(ws, path)
    try:
        body = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False, f"{path} okunamadı"
    ok = _fold(text) in _fold(body)
    return ok, f"{path}: '{text[:40]}' {'var' if ok else 'yok'}"


@verifier("py_compiles", "glob='**/*.py'", "eşleşen her Python dosyası sözdizimi hatasız (çalıştırmaz)",
          reads_artifact=True)
def _py_compiles(ws: Path, ctx: VerifyContext, glob: str = "**/*.py"):
    files = _files(ws, glob)
    if not files:
        return False, f"{glob} ile eşleşen dosya yok"
    for f in files:
        try:
            compile(f.read_text(encoding="utf-8", errors="replace"), str(f), "exec")
        except SyntaxError as exc:
            return False, f"{f.relative_to(ws)} satır {exc.lineno}: {exc.msg}"
    return True, f"{len(files)} dosya derlendi"


def _izin(ctx: VerifyContext, argv: list, env: dict | None) -> bool:
    """Kod çalıştırma izni. Ortam verilmişse kapıya ortamıyla sorulur (Görev 9 düzeltme 1: yükleme yolunu değiştiren
    ortam kararın olgusudur); verilmemişse eski imza (`allow_run(komut)`) birebir."""
    return bool(ctx.allow_run(argv, env=dict(env)) if env else ctx.allow_run(argv))


@verifier("cmd_exit0", "cmd:[...], timeout=60, env={}", "komut çalışma klasöründe 0 çıkış koduyla biter",
          runs_code=True)
def _cmd_exit0(ws: Path, ctx: VerifyContext, cmd, timeout: float = 60.0, env: dict | None = None):
    argv = proc.normalize(cmd)
    if not argv:
        return False, "boş komut"
    if not _izin(ctx, argv, env):
        return None, "kodu çalıştırma onayı yok" + (f" ({ctx.why})" if ctx.why else "")
    res = proc.run(argv, ws, timeout=min(float(timeout), 600.0), env=env, cancel_event=ctx.cancel_event)
    return res.ok, res.text()[:400]


@verifier("process_survives", "cmd:[...], secs=5, env={}",
          "program başlar, `secs` saniye çöküp Traceback vermeden yaşar (pencereli oyun/uygulama için; "
          "pygame'de env={'SDL_VIDEODRIVER':'dummy'} ile ekransız)", runs_code=True)
def _process_survives(ws: Path, ctx: VerifyContext, cmd, secs: float = 5.0, env: dict | None = None):
    argv = proc.normalize(cmd)
    if not argv:
        return False, "boş komut"
    if not _izin(ctx, argv, env):
        return None, "kodu çalıştırma onayı yok" + (f" ({ctx.why})" if ctx.why else "")
    logs = ws / ".lucy" / f"dogrulama_{int(time.time())}"
    p = proc.launch(argv, ws, env=env, log_dir=logs)
    ctx.on_spawn(p.pid)
    end = time.monotonic() + min(float(secs), 60.0)
    while time.monotonic() < end and p.poll() is None:
        if ctx.cancel_event is not None and ctx.cancel_event.is_set():
            break
        time.sleep(0.2)
    exited = p.poll() is not None
    proc.kill_tree(p.pid)
    try:
        p.wait(5)
    except subprocess.TimeoutExpired:
        ctx.notes.append(f"süreç {p.pid} 5 sn'de kapanmadı")
    err = (logs / "calisma_hata.txt").read_text(encoding="utf-8", errors="replace") if logs.exists() else ""
    if "Traceback" in err:
        tail = err.strip().splitlines()[-1] if err.strip() else ""
        return False, f"hata verdi: {tail[:200]}"
    if exited and p.returncode not in (0, None):
        return False, f"{secs:g} sn dolmadan çıktı (kod {p.returncode}): {err.strip()[-200:]}"
    return True, f"{secs:g} sn çalıştı, hata yok" if not exited else "temiz bitti (kod 0)"


@verifier("window_title", "contains, wait=8", "başlığında metin geçen görünür pencere var (ör. VS Code'da proje adı)")
def _window_title(ws: Path, ctx: VerifyContext, contains: str, wait: float = 8.0):
    if not isinstance(contains, str) or not contains.strip():
        return False, "pencere başlığı seçici boş olamaz"
    from tools.window_state import list_windows

    want = _fold(contains)
    end = time.monotonic() + min(float(wait), 30.0)
    cancel = ctx.cancel_event
    while True:
        if cancel is not None and cancel.is_set():
            return False, f"'{contains}' aranırken iptal edildi"
        titles = list(list_windows().values())
        hit = next((t for t in titles if want in _fold(t)), "")
        if hit or time.monotonic() >= end:
            return bool(hit), (hit[:80] if hit else f"'{contains}' başlıklı pencere yok")
        if cancel is not None:
            if cancel.wait(0.5):
                return False, f"'{contains}' aranırken iptal edildi"
        else:
            time.sleep(0.5)


@verifier("ekranda", "durum, pencere=''",
          "bir pencerede yapılan işin sonucu ekranda görünüyor: `durum` = adım bitince pencerede görünmesi gereken son hal "
          "(görünür olgularla, ör. 'Belge1 başlıklı belgede ilk satır Merhaba'), `pencere` = pencere başlığından ya da "
          "uygulama adından bir parça. Lucy'nin gözü pencerenin öğe ağacına, gerekirse görüntüsüne bakarak yargılar")
def _ekranda(ws: Path, ctx: VerifyContext, durum: str, pencere: str = ""):
    from core.task_engine import screen_judge

    return screen_judge.judge(durum, pencere)


def run_check(check, ws: str | Path, ctx: VerifyContext | None = None) -> tuple[bool | None, str]:
    """Tek kontrol. Bilinmeyen tür, eksik/fazla parametre ya da klasör dışı yol → False (kanıt yok)."""
    kind = getattr(check, "kind", None) or (check.get("kind") if isinstance(check, dict) else "")
    params = getattr(check, "params", None)
    if params is None:
        params = check.get("params") if isinstance(check, dict) else {}
    v = VERIFIERS.get(str(kind))
    if v is None:
        return False, f"bilinmeyen doğrulayıcı: {kind}"
    try:
        return v.fn(Path(ws), ctx or VerifyContext(), **dict(params or {}))
    except WorkspaceError as exc:
        return False, f"geçersiz yol: {exc}"
    except TypeError as exc:
        return False, f"parametre hatası: {re.sub(r'^.*?\(\)', str(kind), str(exc))[:120]}"
    except OSError as exc:
        return False, f"G/Ç hatası: {exc}"[:160]


def run_all(checks, ws: str | Path, ctx: VerifyContext | None = None) -> list[tuple[Any, bool | None, str]]:
    from core.task_engine import model_wait

    obsolete = ctx.obsolete if ctx is not None else None
    results = []
    for check in checks or []:
        if obsolete is not None and obsolete():
            break
        try:
            results.append((check, *run_check(check, ws, ctx)))
        except model_wait.Cancelled:
            if obsolete is None or not obsolete():
                raise
            break
    return results


def reads_artifacts(checks) -> bool:
    """True if each check can independently recover evidence from workspace files."""
    return bool(checks) and all(
        (verifier := VERIFIERS.get(check.kind)) is not None and verifier.reads_artifact for check in checks
    )
