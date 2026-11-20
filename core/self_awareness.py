import ast
from core.jarvis_log import swallowed as _swallowed
import hashlib
import json
import sqlite3
from pathlib import Path

from config.settings import DEEPSEEK_MODEL, OPENROUTER_VISION_MODEL
from memory.knowledge import connect


BASE_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = BASE_DIR / "config" / "manifest.json"
CODE_STATE_PATH = BASE_DIR / "config" / ".code_state.json"

TRACKED_EXTENSIONS = {".py", ".html", ".js"}
IGNORED_DIRS = {".venv", ".git", "__pycache__", "backups", "logs", "generated"}
IGNORED_FILES = {".env", "jarvis.db", ".code_state.json"}

SELF_QUERY_HINTS = (
    "değiş", "degis", "hisset", "hissed", "güncelle", "guncelle",
    "sürüm", "surum", "versiyon", "yetenek", "özellik", "ozellik",
    "yapabiliyor", "yapabilir", "neler var", "eklendi", "eklen",
    "test", "envanter", "changelog", "araç", "arac", "kendin",
    "3d", "galaksi", "ses", "görüntü", "goruntu", "hafıza", "hafiza",
    "durum", "kod", "dosya",
)

_SESSION_CHANGES = None


def _norm(text):
    if not text:
        return ""
    return text.replace("İ", "i").replace("I", "ı").casefold()


def load_manifest():
    if not MANIFEST_PATH.is_file():
        return {}
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def get_memory_stats():
    try:
        with connect() as db:
            entities = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
            relations = db.execute("SELECT COUNT(*) FROM relations").fetchone()[0]
            return entities, relations
    except sqlite3.Error:
        return 0, 0


def _extract_symbols(file_path: Path):
    if file_path.suffix.lower() != ".py":
        return []
    try:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(content)
        symbols = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                symbols.append(node.name)
            elif isinstance(node, ast.ClassDef):
                symbols.append(node.name)
        return sorted(set(symbols))
    except Exception:
        return []


def _summarize_diff(file_path: Path, old_symbols, new_symbols):
    added_syms = sorted(set(new_symbols) - set(old_symbols))
    removed_syms = sorted(set(old_symbols) - set(new_symbols))

    parts = []
    if added_syms:
        parts.append(f"yeni eklenenler: {', '.join(added_syms[:6])}")
    if removed_syms:
        parts.append(f"kaldırılanlar: {', '.join(removed_syms[:4])}")

    if parts:
        return " | ".join(parts)

    if file_path.suffix.lower() == ".html":
        return "arayüz/görsel kod güncellendi"
    return "mevcut fonksiyonlar/prompt mantığı güncellendi"


def inspect_codebase():
    """
    Proje dosyalarını tarar; önceki hash ve sembol durumuyla kıyaslayıp
    yeni eklenen/değişen dosyaları ve tam olarak hangi fonksiyonların eklendiğini bulur.
    """
    global _SESSION_CHANGES
    if _SESSION_CHANGES is not None:
        return _SESSION_CHANGES

    current_hashes = {}
    current_symbols = {}

    for path in BASE_DIR.rglob("*"):
        if path.is_file() and path.suffix.lower() in TRACKED_EXTENSIONS:
            parts = set(path.parts)
            if parts & IGNORED_DIRS or path.name in IGNORED_FILES:
                continue
            rel = path.relative_to(BASE_DIR).as_posix()
            try:
                current_hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
                current_symbols[rel] = _extract_symbols(path)
            except Exception:
                _swallowed()

    old_hashes = {}
    old_symbols = {}
    if CODE_STATE_PATH.is_file():
        try:
            saved = json.loads(CODE_STATE_PATH.read_text(encoding="utf-8"))
            if "hashes" in saved:
                old_hashes = saved.get("hashes", {})
                old_symbols = saved.get("symbols", {})
            else:
                # Eski format uyumluluğu
                old_hashes = saved
        except Exception:
            _swallowed()

    added = []
    modified = []

    for rel, h in sorted(current_hashes.items()):
        fpath = BASE_DIR / rel
        if rel not in old_hashes:
            syms = current_symbols.get(rel, [])
            detail = f"yeni dosya ({', '.join(syms[:5])})" if syms else "yeni dosya"
            added.append((rel, detail))
        elif old_hashes[rel] != h:
            detail = _summarize_diff(
                fpath,
                old_symbols.get(rel, []),
                current_symbols.get(rel, []),
            )
            modified.append((rel, detail))

    try:
        CODE_STATE_PATH.write_text(
            json.dumps(
                {"hashes": current_hashes, "symbols": current_symbols},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        _swallowed()

    _record_changelog_history(added, modified)
    _SESSION_CHANGES = (added, modified)
    return _SESSION_CHANGES


def _first_model(purpose: str, fallback: str) -> str:
    """Etkin beynin (llm.brain) `purpose` için gerçekte ilk deneyeceği model (ağ geçidi `build_chain`: tek otorite).

    Yalnız anahtarı olan çiftler sayılır: `build_chain` kullanılabilir çift yoksa ilk çifti döndürür (`chain[:1]`),
    ama o yol gerçekte çalışmaz (ör. Claude beyni + Anthropic anahtarı yok → görme OpenRouter'dan, `tools/vision`).
    Kullanılabilir çift yoksa `fallback` (gerçek yedek yolun modeli) — Lucy kendini yanlış modelle anlatmasın."""
    try:
        from core import llm_gateway

        usable = [p for p in llm_gateway.build_chain(purpose) if llm_gateway.has_keys(p[0])]
        return (usable[0][1] if usable else "") or fallback
    except (ImportError, IndexError, KeyError, TypeError, ValueError):
        return fallback


def _chat_model_label() -> str:
    """Sohbet modeli + beyin adı (ör. "deepseek-chat (beyin: deepseek)")."""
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
    norm_q = _norm(query)
    if not any(hint in norm_q for hint in SELF_QUERY_HINTS):
        return ""

    manifest = load_manifest()
    entities, relations = get_memory_stats()
    tool_names = [
        t.get("name") for t in (available_tools or [])
        if t.get("name") and t.get("name") != "indicator"
    ]

    added_files, modified_files = inspect_codebase()
    lines = []

    if added_files or modified_files:
        lines.extend([
            "[CANLI KOD DEĞİŞİKLİĞİ TESPİT EDİLDİ — ÖNCELİKLİ]",
            "DİKKAT: manifest.json henüz güncellenmemiş olsa bile AZ ÖNCE kendi dosyalarında GERÇEK kod değişiklikleri tespit ettin!",
            "KESİNLİKLE 'bir fark göremiyorum / değişiklik yok' DEME.",
            "Eray'a aşağıdaki dosyalarda ve fonksiyonlarda değişiklik gördüğünü doğal ve meraklı bir dille anlat, 'henüz test etmedik, deneyelim mi?' diye sor:",
        ])
        for f, detail in added_files:
            lines.append(f"- YENİ DOSYA {f}: {detail}")
        for f, detail in modified_files:
            lines.append(f"- DEĞİŞEN DOSYA {f}: {detail}")
        lines.append("")
    else:
        lines.extend([
            "[CANLI KOD GÖZLEMİ]",
            "Bu açılışta dosya hash'lerinde yeni bir değişiklik görülmedi.",
            "",
        ])

    lines.extend([
        "[SÜRÜM VE YETENEK ENVANTERİ]",
        f"Kayıtlı Sürüm (manifest.json): v{manifest.get('version', '?')} (Tarih: {manifest.get('updated_at', '?')})",
        f"Aktif Model: {_chat_model_label()}",
        f"Canlı Hafıza: {entities} varlık, {relations} bağlantı",
        f"Canlı Bağlı MCP Araçları ({len(tool_names)}): {', '.join(tool_names) if tool_names else 'Yok (yalnızca sohbet modu)'}",
    ])

    caps = manifest.get("capabilities", {})
    if caps.get("tested"):
        lines.append("")
        lines.append("Doğrulanmış ve Test Edilmiş Yetenekler:")
        for item in caps["tested"]:
            lines.append(f"- {item}")

    if caps.get("partial_or_untested"):
        lines.append("")
        lines.append("Kısmi / Kapsamlı Test Edilmemiş:")
        for item in caps["partial_or_untested"]:
            lines.append(f"- {item}")

    if caps.get("not_implemented"):
        lines.append("")
        lines.append("Henüz Eklenmemiş (Yapılamayan) Özellikler:")
        for item in caps["not_implemented"]:
            lines.append(f"- {item}")

    return "\n".join(lines)

CHANGELOG_HISTORY_PATH = BASE_DIR / "config" / "changelog_history.jsonl"


def _record_changelog_history(added, modified):
    if not added and not modified:
        return
    try:
        from datetime import datetime
        entry = {
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "added": [f"{f}: {d}" for f, d in added],
            "modified": [f"{f}: {d}" for f, d in modified],
        }
        with CHANGELOG_HISTORY_PATH.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        _swallowed()


def get_recent_changelog(limit: int = 5) -> list[str]:
    if not CHANGELOG_HISTORY_PATH.is_file():
        return []
    try:
        lines = CHANGELOG_HISTORY_PATH.read_text(encoding="utf-8").splitlines()[-limit:]
        out = []
        for ln in lines:
            obj = json.loads(ln)
            items = obj.get("added", []) + obj.get("modified", [])
            if items:
                out.append(f"[{obj.get('ts', '?')}] " + " | ".join(items[:4]))
        return out
    except Exception:
        return []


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
        except Exception as e:
            checks.append(f"[HATA] {label} ({mod_name}): {e}")

    entities, relations = get_memory_stats()
    checks.append(f"[OK] Second Brain SQLite: {entities} varlık, {relations} bağlantı")

    try:
        from soul.safety_shield import is_killed
        checks.append(f"[OK] Kill-Switch Durumu: {'TETİKLENDİ' if is_killed() else 'Hazır (Ctrl+Alt+Space)'}")
    except Exception as e:
        checks.append(f"[HATA] Kill-Switch: {e}")

    recent_logs = get_recent_changelog(limit=3)
    if recent_logs:
        checks.append("\nSon Kalıcı Kod Değişiklikleri:")
        checks.extend(f"- {r}" for r in recent_logs)

    return "\n".join(checks)