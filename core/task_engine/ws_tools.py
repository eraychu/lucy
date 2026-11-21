"""Proje araçları — görevin çalışma klasöründe dosya, çalıştırma, editör (ADR-041 S3).

Her yol `workspace.resolve_in` ile çalışma klasörüne hapsedilir. Her durum değiştiren araç sonucu kendisi doğrular
(yazdıktan sonra geri okur; çalıştırdıktan sonra çıkış kodunu; editörü açtıktan sonra pencereyi arar) ve sonucu
`tool_result` önekiyle başlatır — model "yazdım" diyemeden önce dünya kontrol edilmiş olur.

Bağlam (`ctx`) motordan gelir: `workspace` (Path), `cancel_event`, `on_spawn(pid)`, `untrusted` (bool),
`run_free` (bool). Onay sorma işi araçta değil motorda (risk → `step_runner`); araçlar saf kalır.

Adım 4 Görev 9 (`kirmizi_cizgi.v1` açık): `run_risk` / `run_reason` ve sabit "R2" risk işlevleri KULLANILMAZ — karar
tek kırmızı çizgi işlevinden (`core.redline.red_line`; motorun `_tek_kapi`'sı). Çalışma klasöründe kod çalıştırma ve
projeye paket kurma serbesttir (Lucy'nin alanı, çizgi 2; K15); taramanın yapısal sonucu (`scan.analyze_workspace`)
karar olgusudur (`ctx["tarama"]`: kişisel yolu silen kod → yıkım). Risk işlevleri eski yol içindir (bayrak kapalı).
"""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from core.task_engine import proc, scan, tek_karar
from core.task_engine.workspace import WorkspaceError, resolve_in
from core.tool_registry import REGISTRY, ToolSpec

BLOCKED_EXTS = {".exe", ".dll", ".sys", ".bat", ".cmd", ".vbs", ".lnk", ".reg", ".scr", ".msi", ".hta", ".com"}
READ_MAX = 12000
LIST_MAX = 200
DOMAIN = "proje"
TOOL_NAMES = ("proje_listele", "proje_oku", "proje_yaz", "proje_duzenle", "proje_calistir", "proje_paket_kur",
              "proje_editorde_ac", "proje_tarayicida_ac")


def _ws(ctx: Any) -> Path:
    ws = getattr(ctx, "workspace", None)
    if not ws:
        raise WorkspaceError("görevin çalışma klasörü yok")
    return Path(ws)


def _guard(fn):
    def wrapped(args: dict, ctx: Any) -> str:
        try:
            return fn(args or {}, ctx)
        except WorkspaceError as exc:
            return f"KUM HAVUZU ENGELİ: {exc}. Yalnız çalışma klasörü içindeki göreli yolları kullan."
        except OSError as exc:
            return f"DOSYA HATASI: {exc}"
    return wrapped


# ---------------------------------------------------------------- dosya
@_guard
def listele(args: dict, ctx: Any) -> str:
    ws = _ws(ctx)
    base = resolve_in(ws, args.get("path") or ".")
    rows = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(ws)
        if rel.parts and rel.parts[0] == ".lucy":
            continue
        rows.append(f"{rel}{'/' if p.is_dir() else f'  ({p.stat().st_size} bayt)'}")
        if len(rows) >= LIST_MAX:
            rows.append("… (kısaltıldı)")
            break
    return "\n".join(rows) if rows else "SONUÇ YOK: klasör boş"


@_guard
def oku(args: dict, ctx: Any) -> str:
    p = resolve_in(_ws(ctx), args.get("path", ""))
    if not p.is_file():
        return f"BULUNAMADI: {args.get('path')}"
    text = p.read_text(encoding="utf-8", errors="replace")
    lim = int(args.get("max_chars") or READ_MAX)
    return text[:lim] + (f"\n… ({len(text) - lim} karakter daha)" if len(text) > lim else "")


def _atlanan_klasorde(ws: Path, p: Path) -> str:
    """Hedef taramanın dolaşmadığı bir klasörde mi (`.lucy`, `venv`, `node_modules`, `__pycache__`, `.git` …): oraya
    yazılan kod taranmadan çalışabilir (`.lucy/pkgs` `PYTHONPATH`'tedir ve pip'indir) → yazılmaz (Görev 9 düzeltme 1).
    Yalnız `kirmizi_cizgi.v1` açıkken (düzeltme 2, N5): bayrak kapalı eski yol birebir."""
    if not tek_karar():
        return ""
    try:
        parts = p.resolve().relative_to(ws.resolve()).parts[:-1]
    except (ValueError, OSError):
        return ""
    return next((d for d in parts if d.casefold() in {s.casefold() for s in scan._SKIP_DIRS}), "")


@_guard
def yaz(args: dict, ctx: Any) -> str:
    rel = str(args.get("path") or "")
    p = resolve_in(_ws(ctx), rel)
    atlanan = _atlanan_klasorde(_ws(ctx), p)
    if atlanan:
        return f"KUM HAVUZU ENGELİ: '{atlanan}' klasörüne proje aracıyla yazılmaz (taranmayan klasör; paketler için " \
               "proje_paket_kur)"
    if p.suffix.lower() in BLOCKED_EXTS:
        return f"KUM HAVUZU ENGELİ: {p.suffix} uzantılı dosya yazılmaz"
    content = str(args.get("content") or "")
    p.parent.mkdir(parents=True, exist_ok=True)
    if str(args.get("mode") or "overwrite") == "append":
        with p.open("a", encoding="utf-8") as f:
            f.write(content)
    else:
        p.write_text(content, encoding="utf-8")
    back = p.read_text(encoding="utf-8", errors="replace")
    if content and content not in back:
        return f"DOĞRULANAMADI: {rel} geri okunduğunda içerik eşleşmedi"
    return f"YAZILDI (doğrulandı): {rel} — {back.count(chr(10)) + 1} satır, {p.stat().st_size} bayt"


@_guard
def duzenle(args: dict, ctx: Any) -> str:
    rel = str(args.get("path") or "")
    p = resolve_in(_ws(ctx), rel)
    atlanan = _atlanan_klasorde(_ws(ctx), p)
    if atlanan:
        return f"KUM HAVUZU ENGELİ: '{atlanan}' klasöründe proje aracıyla düzenleme yapılmaz (taranmayan klasör)"
    if not p.is_file():
        return f"BULUNAMADI: {rel}"
    old, new = str(args.get("old_text") or ""), str(args.get("new_text") or "")
    text = p.read_text(encoding="utf-8", errors="replace")
    n = text.count(old) if old else 0
    if n != 1:
        return f"DÜZENLEME HATASI: eski metin {n} kez bulundu (tam 1 olmalı); önce dosyayı oku, benzersiz bir parça seç"
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    ok = new in p.read_text(encoding="utf-8", errors="replace")
    return f"DÜZENLENDİ (doğrulandı): {rel}" if ok else f"DOĞRULANAMADI: {rel}"


# ---------------------------------------------------------------- çalıştırma
def _argv(args: dict) -> list[str]:
    cmd = args.get("command") or []
    if not cmd and args.get("file"):
        cmd = ["python", str(args["file"])]
    return proc.normalize(cmd)


def paket_klasoru(ws: str | Path) -> Path:
    """Projeye kurulan paketlerin klasörü (`proje_paket_kur` hedefi; çalıştırmada `PYTHONPATH`). Tek kaynak: kırmızı
    çizgi taraması buradaki başlangıç kancalarına bakar (Görev 9 düzeltme 1)."""
    return Path(ws) / ".lucy" / "pkgs"


def _pkg_env(ws: Path) -> dict:
    pkgs = paket_klasoru(ws)
    return {"PYTHONPATH": str(pkgs)} if pkgs.exists() else {}


def _ek_ortam(ws: Path, env) -> dict:
    """`proje_calistir`'ın sürece eklediği ortam: paket klasörü + çağrının `env`'i (tek kaynak)."""
    return {**_pkg_env(Path(ws)), **{str(k): str(v) for k, v in (env if isinstance(env, dict) else {}).items()}}


def calisma_ortami(ws: str | Path, env=None) -> dict:
    """`proje_calistir` sürecinin GERÇEK ortamı (`os.environ` + `proc`'un sabitleri + paket klasörü + çağrının `env`'i).
    Görev 9 düzeltme 2 (N1): kırmızı çizgi kodun ortama bağlı değerlerini (`os.environ['X']`, `Path.home()`) Lucy'nin
    kendi ortamıyla değil bununla çözer."""
    return proc.ortam(_ek_ortam(Path(ws), env))


SAFE_MODULES = scan.KUM_HAVUZU_MODULLERI   # tek kaynak (kırmızı çizginin proje biçimi `scan.PROJE_MODULLERI`)


def _argv_problem(ws: Path, argv: list[str]) -> str:
    """Çalıştırılamayacak komutun nedeni ("" = uygun). Paket kurma (-m pip) bu yoldan kaçamaz."""
    if not argv:
        return "HATA: command (liste) ya da file ver"
    exe = Path(argv[0]).stem.lower()
    if argv[0] != proc.normalize(["python"])[0] and exe != "node":
        return "KUM HAVUZU ENGELİ: yalnız python ya da node ile çalıştırılır"
    if "-m" in argv:
        mod = argv[argv.index("-m") + 1] if argv.index("-m") + 1 < len(argv) else ""
        if mod.split(".")[0] not in SAFE_MODULES:
            return f"KUM HAVUZU ENGELİ: '-m {mod}' çalıştırılmaz (paket için proje_paket_kur)"
    for a in argv[1:]:
        if a.lower().endswith((".py", ".js", ".pyw", ".mjs")):
            resolve_in(ws, a)   # betik çalışma klasöründe olmalı (dışarıdaysa WorkspaceError)
    return ""


def _inline_hits(argv: list[str]) -> list[str]:
    """`python -c "<kod>"` / `node -e` içeriği de taranır (dosya taramasından kaçmasın)."""
    for flag, lang in (("-c", ".py"), ("-e", ".js"), ("--eval", ".js")):
        if flag in argv and argv.index(flag) + 1 < len(argv):
            return scan.scan_text(argv[argv.index(flag) + 1], "satir_ici" + lang) or []
    return []


def run_risk(args: dict, ctx: Any) -> str:
    """ESKİ YOL (kirmizi_cizgi.v1 kapalı; canlı test 2 sonrası silinecek). Temiz tarama → RUN (G-SEC kapanana kadar
    görev başına bir onay; sonra `run_free` ile serbest). Taramada isabet (dosya ya da satır içi kod) ya da görevde dış
    içerik okunmuş → R2 (nedeniyle sorulur)."""
    try:
        hits = scan.scan_workspace(_ws(ctx))
    except WorkspaceError:
        return "R2"
    if hits or _inline_hits(_argv(args)) or getattr(ctx, "untrusted", False):
        return "R2"
    return "R1" if getattr(ctx, "run_free", False) else "RUN"


def run_reason(ctx: Any, args: dict | None = None) -> str:
    """ESKİ YOL (R2 sorusunun nedeni; bayrak açıkken gerekçe `Karar.neden`'dir)."""
    try:
        hits = scan.scan_workspace(_ws(ctx))
    except WorkspaceError:
        return "çalışma klasörü yok"
    inline = _inline_hits(_argv(args or {}))
    if hits or inline:
        return "kodda dikkat gerektiren işlemler var: " + (scan.reason(hits) or ", ".join(inline[:3]))
    if getattr(ctx, "untrusted", False):
        return "bu görevde internetten içerik okundu"
    return ""


@_guard
def calistir(args: dict, ctx: Any) -> str:
    ws = _ws(ctx)
    argv = _argv(args)
    problem = _argv_problem(ws, argv)
    if problem:
        return problem
    env = _ek_ortam(ws, args.get("env"))
    if args.get("detached"):
        logs = ws / ".lucy" / f"calisma_{int(time.time())}"
        p = proc.launch(argv, ws, env=env, log_dir=logs)
        on_spawn = getattr(ctx, "on_spawn", None)
        if on_spawn:
            on_spawn(p.pid)
        time.sleep(min(float(args.get("check_secs") or 3), 10))
        err = (logs / "calisma_hata.txt").read_text(encoding="utf-8", errors="replace")
        if p.poll() is not None or "Traceback" in err:
            return f"BAŞARISIZ (hemen kapandı, kod {p.poll()}):\n{err.strip()[-1500:]}"
        return f"ÇALIŞIYOR (doğrulandı: {args.get('check_secs') or 3} sn sonra açık, hata yok) — PID {p.pid}"
    timeout = max(5.0, min(float(args.get("timeout") or 60), 600.0))
    return proc.run(argv, ws, timeout=timeout, env=env, cancel_event=getattr(ctx, "cancel_event", None)).text()


@_guard
def paket_kur(args: dict, ctx: Any) -> str:
    """Paket YALNIZ projeye kurulur (`.lucy/pkgs`): Lucy'nin kendi Python ortamı değişmez (CORE bağımlılıkları)."""
    ws = _ws(ctx)
    name = str(args.get("package") or "").strip()
    if not name or not all(c.isalnum() or c in "-_.=<>[]," for c in name):
        return "HATA: geçersiz paket adı"
    target = paket_klasoru(ws)
    target.mkdir(parents=True, exist_ok=True)
    res = proc.run(["python", "-m", "pip", "install", "--target", str(target), "--no-input", name], ws, timeout=300,
                   cancel_event=getattr(ctx, "cancel_event", None))
    return res.text()


# ---------------------------------------------------------------- görünür sonuç
@_guard
def editorde_ac(args: dict, ctx: Any) -> str:
    ws = _ws(ctx)
    code = shutil.which("code")
    if not code:
        return "BULUNAMADI: VS Code komutu (code) PATH'te yok"
    target = resolve_in(ws, args.get("path") or ".")
    subprocess.Popen([code, str(ws)] + ([str(target)] if target != ws.resolve() else []),  # noqa: S603 — sabit araç
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    from core.task_engine.verify import VerifyContext, run_check

    ok, detail = run_check({"kind": "window_title", "params": {"contains": ws.name, "wait": 15}}, ws, VerifyContext())
    return f"AÇILDI (doğrulandı): VS Code — {detail}" if ok else f"DOĞRULANAMADI: VS Code penceresi görünmedi ({detail})"


@_guard
def tarayicida_ac(args: dict, ctx: Any) -> str:
    p = resolve_in(_ws(ctx), args.get("path") or "index.html")
    if not p.is_file() or p.suffix.lower() not in (".html", ".htm"):
        return f"BULUNAMADI: {args.get('path')} (yalnız .html açılır)"
    import os

    os.startfile(str(p))   # noqa: S606 — yalnız çalışma klasöründeki .html, varsayılan tarayıcıda
    return f"AÇILDI: {p.name} varsayılan tarayıcıda (sayfa içeriği doğrulanmadı)"


def _p(props: dict, required: tuple = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(required)}


_PATH = {"type": "string", "description": "çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)"}
# Görev 9: bayrak açıkken projeye paket kurma sorulmaz (K15); tarif içe aktarmada bir kez seçilir (bayrak kapalı:
# birebir eski metin).
def _paket_tarifi() -> str:
    """Bayrak ÇAĞRI anında okunur (düzeltme 1); kapalıyken birebir eski metin."""
    return "Eksik Python paketini YALNIZ bu projeye kurar (indirme" + (")." if tek_karar() else "; onay gerekir).")
SPECS = [
    ToolSpec("proje_listele", "Çalışma klasöründeki dosyaları listeler.", _p({"path": _PATH}), listele, DOMAIN,
             lambda _a, _c: "R0"),
    ToolSpec("proje_oku", "Çalışma klasöründen bir dosyayı okur.", _p({"path": _PATH}, ("path",)), oku, DOMAIN,
             lambda _a, _c: "R0"),
    ToolSpec("proje_yaz", "Çalışma klasörüne dosya yazar (yoksa oluşturur; klasörleri de açar) ve geri okuyarak doğrular.",
             _p({"path": _PATH, "content": {"type": "string"},
                 "mode": {"type": "string", "enum": ["overwrite", "append"]}}, ("path", "content")), yaz, DOMAIN),
    ToolSpec("proje_duzenle", "Dosyada benzersiz bir metin parçasını değiştirir (önce oku).",
             _p({"path": _PATH, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
                ("path", "old_text", "new_text")), duzenle, DOMAIN),
    ToolSpec("proje_calistir", "Çalışma klasöründe python/node ile komut çalıştırır; çıkış kodu ve çıktıyı döndürür. "
             "Pencereli program (oyun) için detached=true: açık kalır, birkaç sn sonra çöktü mü bakılır.",
             _p({"command": {"type": "array", "items": {"type": "string"}, "description": "ör. [\"python\", \"main.py\"]"},
                 "file": {"type": "string"}, "timeout": {"type": "number"}, "detached": {"type": "boolean"},
                 "env": {"type": "object"}}), calistir, DOMAIN, run_risk),
    ToolSpec("proje_paket_kur", _paket_tarifi,
             _p({"package": {"type": "string"}}, ("package",)), paket_kur, DOMAIN, lambda _a, _c: "R2"),
    ToolSpec("proje_editorde_ac", "Projeyi VS Code'da açar (Eray görsün) ve pencerenin açıldığını doğrular.",
             _p({"path": _PATH}), editorde_ac, DOMAIN),
    ToolSpec("proje_tarayicida_ac", "Projedeki .html dosyasını varsayılan tarayıcıda açar.", _p({"path": _PATH}),
             tarayicida_ac, DOMAIN),
]
for _spec in SPECS:
    REGISTRY.register(_spec)
