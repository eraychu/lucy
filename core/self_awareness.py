"""Lucy's knowledge of her own code and runtime (self-awareness).

CL2 (2026-11-22, critic C2): Lucy reads her own recent code changes ON DEMAND through the read-only tool
`inspect_own_code_changes` (`core/arac/sistem.py`), called when she decides she needs it. There is no keyword gate on
Eray's words (ADR-043) and no canned instruction text (no-artificiality); `format_self_awareness_context` stays only
for the `brain_context` call site and returns "".

Scan: only the project's code files (`git ls-files`, tracked + untracked-not-ignored; fallback `os.walk` with pruning),
an mtime+size gate before hashing, a capped report. The changelog is rotated (engineering size bounds).
"""
import ast
import hashlib
import json
import os
import sqlite3
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from config.settings import DEEPSEEK_MODEL, OPENROUTER_VISION_MODEL
from core.jarvis_log import swallowed as _swallowed
from memory.knowledge import connect

BASE_DIR = Path(__file__).resolve().parent.parent

TRACKED_EXTENSIONS = {".py", ".html", ".js"}
# Never Lucy's own code: environments, caches, models, runtime data, agent worktrees/ledgers (any dot-dir).
IGNORED_DIRS = {".venv", "venv", ".git", "__pycache__", "backups", "logs", "generated", "node_modules", "model",
                "data", "cache", "dist", "build"}
IGNORED_FILES = {".env", "jarvis.db", ".code_state.json"}

# Engineering bounds (sizes, not behaviour).
MAX_REPORTED_FILES = 40          # files listed in one report / one changelog entry
MAX_SYMBOLS_SHOWN = 6
CHANGELOG_MAX_BYTES = 256 * 1024  # rotate above this size ...
CHANGELOG_KEEP_LINES = 100       # ... keeping the newest lines
GIT_TIMEOUT_SEC = 10

# Paths: None = resolved per call (env override; Lucy's process -> config/; anything else -> per-process temp dir),
# so tests and scripts never write Lucy's real state. Tests may set them directly.
CODE_STATE_PATH: Path | None = None
CHANGELOG_HISTORY_PATH: Path | None = None
MANIFEST_PATH = BASE_DIR / "config" / "manifest.json"

_LOCK = threading.RLock()


def _store_path(env: str, name: str) -> Path:
    from core import data_paths

    val = os.getenv(env)
    if val:
        return Path(val)
    if data_paths.isolated_root() is not None:
        return data_paths.state_path("config", name)
    if data_paths.real_data():
        return BASE_DIR / "config" / name
    return data_paths.data_file(env, name)


def _state_path() -> Path:
    return CODE_STATE_PATH or _store_path("JARVIS_CODE_STATE_FILE", ".code_state.json")


def _changelog_path() -> Path:
    return CHANGELOG_HISTORY_PATH or _store_path("JARVIS_CHANGELOG_FILE", "changelog_history.jsonl")


def load_manifest():
    if not MANIFEST_PATH.is_file():
        return {}
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get_memory_stats():
    try:
        with connect() as db:
            entities = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
            relations = db.execute("SELECT COUNT(*) FROM relations").fetchone()[0]
            return entities, relations
    except sqlite3.Error:
        return 0, 0


# ---------------------------------------------------------------- code scan
def _ignored(rel: str) -> bool:
    parts = rel.split("/")
    if parts[-1] in IGNORED_FILES:
        return True
    return any(p.startswith(".") or p in IGNORED_DIRS for p in parts[:-1])


def _wanted(rel: str) -> bool:
    return Path(rel).suffix.lower() in TRACKED_EXTENSIONS and not _ignored(rel)


def _git_files(base: Path) -> list[str] | None:
    """Code files git knows (tracked + untracked-not-ignored). None = git unavailable / not a repo."""
    try:
        r = subprocess.run(
            ["git", "-C", str(base), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, timeout=GIT_TIMEOUT_SEC,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    names = r.stdout.decode("utf-8", errors="replace").split("\0")
    return sorted({n for n in names if n and _wanted(n) and (base / n).is_file()})


def _walk_files(base: Path) -> list[str]:
    """Fallback: os.walk pruned at directory level (never descends into ignored trees)."""
    out = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS]
        for f in files:
            rel = (Path(root) / f).relative_to(base).as_posix()
            if _wanted(rel):
                out.append(rel)
    return sorted(out)


def _code_files(base: Path) -> list[str]:
    files = _git_files(base)
    return files if files is not None else _walk_files(base)


def _extract_symbols(file_path: Path, content: bytes | None = None):
    if file_path.suffix.lower() != ".py":
        return []
    try:
        text = (content if content is not None else file_path.read_bytes()).decode("utf-8", errors="ignore")
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return []
    symbols = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            symbols.add(node.name)
        elif isinstance(node, ast.ClassDef):
            symbols.add(node.name)
    return sorted(symbols)


def _summarize_diff(file_path: Path, old_symbols, new_symbols):
    added_syms = sorted(set(new_symbols) - set(old_symbols))
    removed_syms = sorted(set(old_symbols) - set(new_symbols))
    parts = []
    if added_syms:
        parts.append(f"yeni eklenenler: {', '.join(added_syms[:MAX_SYMBOLS_SHOWN])}")
    if removed_syms:
        parts.append(f"kaldırılanlar: {', '.join(removed_syms[:4])}")
    if parts:
        return " | ".join(parts)
    if file_path.suffix.lower() == ".html":
        return "arayüz/görsel kod güncellendi"
    return "mevcut fonksiyonlar/prompt mantığı güncellendi"


def _load_state() -> dict:
    p = _state_path()
    if not p.is_file():
        return {}
    try:
        saved = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    if "hashes" not in saved:   # oldest format: {rel: hash}
        return {"hashes": saved}
    return saved


def _scan(base: Path, old: dict) -> tuple[dict, dict, dict]:
    """(hashes, symbols, stat) for the current code files. Unchanged mtime+size reuses the stored hash/symbols."""
    old_hashes = old.get("hashes") or {}
    old_symbols = old.get("symbols") or {}
    old_stat = old.get("stat") or {}
    hashes, symbols, stat = {}, {}, {}
    for rel in _code_files(base):
        path = base / rel
        try:
            st = path.stat()
        except OSError:
            continue
        sig = [st.st_mtime_ns, st.st_size]
        if old_stat.get(rel) == sig and rel in old_hashes:
            hashes[rel], symbols[rel], stat[rel] = old_hashes[rel], old_symbols.get(rel, []), sig
            continue
        try:
            content = path.read_bytes()
        except OSError:
            continue
        hashes[rel] = hashlib.sha256(content).hexdigest()
        symbols[rel] = _extract_symbols(path, content)
        stat[rel] = sig
    return hashes, symbols, stat


def inspect_codebase(base: Path | None = None) -> dict:
    """Compare the code files with the previous inspection and save the new baseline.

    Returns {"added": [(rel, detail)], "modified": [(rel, detail)], "removed": [rel], "first": bool,
    "since": previous inspection time or "", "total": file count}. Lists are complete; callers cap what they show.
    """
    base = base or BASE_DIR
    with _LOCK:
        old = _load_state()
        hashes, symbols, stat = _scan(base, old)
        old_hashes = old.get("hashes") or {}
        old_symbols = old.get("symbols") or {}
        first = not old_hashes
        added, modified = [], []
        if not first:
            for rel, h in sorted(hashes.items()):
                if rel not in old_hashes:
                    syms = symbols.get(rel, [])
                    added.append((rel, f"yeni dosya ({', '.join(syms[:5])})" if syms else "yeni dosya"))
                elif old_hashes[rel] != h:
                    modified.append((rel, _summarize_diff(base / rel, old_symbols.get(rel, []),
                                                          symbols.get(rel, []))))
        # Entries that vanished only because the scope narrowed (old rglob saw .claude/, .venv ...) are not removals.
        removed = sorted(r for r in old_hashes if r not in hashes and _wanted(r)) if not first else []
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            from core.data_paths import atomic_write_json

            atomic_write_json(_state_path(), {"ts": now, "hashes": hashes, "symbols": symbols, "stat": stat})
        except OSError:
            _swallowed()
        _record_changelog_history(added, modified, removed)
        return {"added": added, "modified": modified, "removed": removed, "first": first,
                "since": str(old.get("ts") or ""), "total": len(hashes)}


# ---------------------------------------------------------------- runtime summary
def _first_model(purpose: str, fallback: str) -> str:
    """Etkin beynin (llm.brain_model) `purpose` için gerçekte ilk deneyeceği model (ağ geçidi `build_chain`: tek otorite).

    Yalnız anahtarı olan çiftler sayılır: `build_chain` kullanılabilir çift yoksa ilk çifti döndürür (`chain[:1]`),
    ama o yol gerçekte çalışmaz (ör. Claude beyni + Anthropic anahtarı yok → görme OpenRouter'dan, `tools/vision`).
    Kullanılabilir çift yoksa `fallback` (gerçek yedek yolun modeli) — Lucy kendini yanlış modelle anlatmasın."""
    try:
        from core import llm_gateway, model_policy

        if purpose == "vision" and not model_policy.brain_sees():
            return fallback   # her eyes reach the gateway only on a Claude brain with a key (tools/vision.py)
        usable = [p for p in llm_gateway.build_chain(purpose) if llm_gateway.has_keys(p[0])]
        return (usable[0][1] if usable else "") or fallback
    except (ImportError, IndexError, KeyError, TypeError, ValueError):
        return fallback


def _chat_model_label() -> str:
    """Sohbet modeli + beyin adı (ör. "eu.anthropic.claude-sonnet-4-6 (beyin: claude)")."""
    try:
        from core import llm_gateway

        brain = llm_gateway.brain()
    except ImportError:
        return DEEPSEEK_MODEL
    return f"{_first_model('chat', DEEPSEEK_MODEL)} (beyin: {brain})"


def get_runtime_summary(available_tools=None):
    manifest = load_manifest()
    version = manifest.get("version", "bilinmiyor")
    entities, relations = get_memory_stats()
    tool_names = [
        t.get("name") for t in (available_tools or [])
        if t.get("name") and t.get("name") != "indicator"
    ]
    return (
        f"[SİSTEM DURUMU: JARVIS v{version} | Chat: {_chat_model_label()} | Vision: {_first_model('vision', OPENROUTER_VISION_MODEL)} | "
        f"Aktif MCP Araçları: {len(tool_names)} | "
        f"Second Brain: {entities} varlık, {relations} bağlantı]"
    )


def format_self_awareness_context(query, available_tools=None):
    """Kept for the `brain_context` call site (locked group C, untouched). No per-turn block any more: Lucy reads her
    own code changes on demand (`inspect_own_code_changes`). Returns ""."""
    del query, available_tools
    return ""


# ---------------------------------------------------------------- on-demand tool
def _capped(items: list, fmt) -> list[str]:
    out = [fmt(x) for x in items[:MAX_REPORTED_FILES]]
    if len(items) > MAX_REPORTED_FILES:
        out.append(f"- (+{len(items) - MAX_REPORTED_FILES} dosya daha)")
    return out


def describe_own_code_changes(base: Path | None = None, history: int = 5) -> str:
    """Executor of `inspect_own_code_changes`: factual report, no instructions to the model."""
    r = inspect_codebase(base)
    manifest = load_manifest()
    lines = ["[KENDİ KODUM]",
             f"Kayıtlı sürüm (manifest.json): v{manifest.get('version', '?')} (tarih: {manifest.get('updated_at', '?')})",
             f"Kod dosyası: {r['total']}"]
    if r["first"]:
        lines.append("Önceki bir bakış kaydı yok; şu anki kod temel olarak kaydedildi (karşılaştıracak bir şey yok).")
    elif r["added"] or r["modified"] or r["removed"]:
        lines.append(f"Son bakıştan ({r['since'] or '?'}) bu yana değişenler:")
        lines += _capped(r["added"], lambda x: f"- yeni {x[0]}: {x[1]}")
        lines += _capped(r["modified"], lambda x: f"- değişti {x[0]}: {x[1]}")
        lines += _capped(r["removed"], lambda x: f"- kaldırıldı {x}")
    else:
        lines.append(f"Son bakıştan ({r['since'] or '?'}) bu yana kodda değişiklik yok.")
    recent = get_recent_changelog(limit=history)
    if recent:
        lines.append("Daha önce kaydedilen değişiklikler (en yenisi sonda):")
        lines += [f"- {x}" for x in recent]
    caps = manifest.get("capabilities") or {}
    for key, title in (("tested", "Doğrulanmış yetenekler"), ("partial_or_untested", "Kısmi / az test edilmiş"),
                       ("not_implemented", "Henüz olmayanlar")):
        if caps.get(key):
            lines.append(f"{title}: " + "; ".join(str(x) for x in caps[key]))
    return "\n".join(lines)


# ---------------------------------------------------------------- changelog
def _rotate_changelog(path: Path) -> None:
    """Keep the changelog bounded: above CHANGELOG_MAX_BYTES only the newest CHANGELOG_KEEP_LINES lines stay."""
    try:
        if not path.is_file() or path.stat().st_size <= CHANGELOG_MAX_BYTES:
            return
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    keep = [ln for ln in lines if ln.strip()][-CHANGELOG_KEEP_LINES:]
    # A single huge line (old uncapped entries) would keep the file above the bound: shrink kept entries.
    out = []
    for ln in keep:
        try:
            obj = json.loads(ln)
        except ValueError:
            continue
        out.append(json.dumps(_cap_entry(obj), ensure_ascii=False))
    try:
        from core.data_paths import atomic_write_text

        atomic_write_text(path, "".join(x + "\n" for x in out))
    except OSError:
        _swallowed()


def _cap_entry(obj: dict) -> dict:
    out = dict(obj)
    for k in ("added", "modified", "removed"):
        items = list(obj.get(k) or [])
        if len(items) > MAX_REPORTED_FILES:
            out[k] = items[:MAX_REPORTED_FILES]
            out[f"{k}_more"] = int(obj.get(f"{k}_more") or 0) + len(items) - MAX_REPORTED_FILES
    return out


def _record_changelog_history(added, modified, removed=()):
    if not added and not modified and not removed:
        return
    path = _changelog_path()
    entry = _cap_entry({
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "added": [f"{f}: {d}" for f, d in added],
        "modified": [f"{f}: {d}" for f, d in modified],
        "removed": list(removed),
    })
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        _swallowed()
    _rotate_changelog(path)


def get_recent_changelog(limit: int = 5) -> list[str]:
    path = _changelog_path()
    _rotate_changelog(path)
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            obj = json.loads(ln)
        except ValueError:
            continue
        items = list(obj.get("added") or []) + list(obj.get("modified") or [])
        items += [f"{x}: kaldırıldı" for x in obj.get("removed") or []]
        more = sum(int(obj.get(f"{k}_more") or 0) for k in ("added", "modified", "removed"))
        if items:
            rest = max(0, len(items) - 4) + more
            tail = f" (+{rest} daha)" if rest else ""
            out.append(f"[{obj.get('ts', '?')}] " + " | ".join(items[:4]) + tail)
    return out


def run_self_diagnosis() -> str:
    """Lucy'nin kendi modüllerini, veritabanını, güvenlik kalkanını ve izleyicilerini canlı test eder."""
    checks = []
    modules = [
        ("UI Automation (Paket A)", "tools.ui_tree"),
        ("Güvenlik Kalkanı (Paket B)", "core.safety_shield"),
        ("Çok Adımlı Planlayıcı (Paket C)", "core.task_planner"),
        ("Piksel Değişim İzleyici", "core.screen_watcher"),
        ("Canlı Tepki Sesi", "core.live_voice"),
    ]
    for label, mod_name in modules:
        try:
            __import__(mod_name)
            checks.append(f"[OK] {label} ({mod_name})")
        except Exception as e:  # noqa: BLE001 — diagnosis reports any import failure
            checks.append(f"[HATA] {label} ({mod_name}): {e}")

    entities, relations = get_memory_stats()
    checks.append(f"[OK] Second Brain SQLite: {entities} varlık, {relations} bağlantı")

    try:
        from soul.safety_shield import is_killed
        checks.append(f"[OK] Kill-Switch Durumu: {'TETİKLENDİ' if is_killed() else 'Hazır (Ctrl+Alt+Space)'}")
    except Exception as e:  # noqa: BLE001 — diagnosis reports any failure
        checks.append(f"[HATA] Kill-Switch: {e}")

    recent_logs = get_recent_changelog(limit=3)
    if recent_logs:
        checks.append("\nSon Kalıcı Kod Değişiklikleri:")
        checks.extend(f"- {r}" for r in recent_logs)

    return "\n".join(checks)
