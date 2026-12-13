"""Araç etki sınıfı — kırmızı çizginin 1. katmanı (Adım 4, S4.1).

Her aracın dünyada NE yaptığı: bir YETENEK TABLOSUDUR (katalog gibi), Eray'ın sözünü okumaz (ADR-043'e uygun: araç adları
üzerine tablo, söz üzerine anahtar kelime değil). Karar burada verilmez; `red_line` (Görev 6) sınıfa göre hangi yapısal
çözümlemenin (yol sahipliği, kabuk, GUI) çalışacağını seçer.

Sınıflar (`ETKI`):
- `okuma`        — yalnız okur (dosya, ekran, web araması, durum). Dış içerik kaynağı olabilir (Görev 8 taint).
- `gezinme`      — görünür durumu geri alınabilir biçimde değiştirir: sayfa/uygulama/klasör açma, kaydırma, medya
                   oynat/duraklat, Lucy'nin kendi sekmesini/penceresini kapatma. Veri değiştirmez.
- `yerel_yazma`  — yerel dosya ya da Lucy'nin kendi ayarı yazılır (üzerine yazma → anlık görüntü; hedef `paths.owner`).
- `silme`        — dosya/klasör silme (`delete_file` çöpe taşır; çöpün kabulü `paths.recycle_supported` ile doğrulanır).
- `komut`        — kod/komut ya da süreç denetimi (PowerShell, proje kodu, paket kurma, uygulama kapatma). Hedef kabuk
                   çözümleyicisiyle (Görev 4) ya da süreç olgularıyla (K8/K20) okunur.
- `gui`          — fare/klavye/UI olayı; işleme sayılıp sayılmadığı GUI bağlamıyla (Görev 5) okunur. K17 için de önemli.
- `disa_acik`    — dışarıya bir şey gönderir/yayınlar (MCP `openWorldHint`; yerleşik araçta yok). Göndermek çizgi
                   değildir (ADR-064); para/uzakta kalıcı silme olup olmadığını yargıç anlar.
- `zamanlama`    — ileride çalışacak iş kurar/iptal eder (köken devri Görev 2/9).
- `bellek_silme` — Lucy'nin belleğini kalıcı siler (K3: Lucy belleği Eray'ın kişisel verisidir).
- `gorev`        — alt araç çağrıları yapan görev/plan başlatır ya da iptal eder (her alt çağrı kendi kararından geçer).

`of(tool, args)` bilinen araçlar için sınıf, bilinmeyen (MCP dahil) için `None` döner — `None` = sınıflanmamış, varsayılan
onaylı DEĞİLDİR: `classify_unknown` ile ek açıklamalardan ya da yargıçtan sınıflanır; o da olmazsa çizgi (fail-closed).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

ETKI = ("okuma", "gezinme", "yerel_yazma", "silme", "komut", "gui", "disa_acik", "zamanlama", "bellek_silme", "gorev")
# Fail-closed sıralama (yalnız iki kaynak çeliştiğinde tehlikeliyi seçmek için; karar değildir): geri alınamaz yıkım en
# üstte, dışa giden (para / uzakta silme olabilir) onun altında, ardından keyfi kod/süreç, alt çağrı açan görev, işleme olabilen GUI.
TEHLIKE = {"okuma": 0, "gezinme": 1, "yerel_yazma": 2, "zamanlama": 3, "gui": 4, "gorev": 5, "komut": 6,
           "disa_acik": 7, "silme": 8, "bellek_silme": 9}

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ---------------------------------------------------------------- yetenek tablosu
# Kaynak: core/brain_tools.py (BUILTIN_TOOL_DEFINITIONS, SEE_SCREEN_DEF, EXTRA_AUTONOMOUS_DEFS) + beynin bildiği
# bilgisayar MCP araçları (core/brain_policy.py AUTONOMOUS_TOOLS / STATE_CHANGING_TOOLS / ROUTINE_GUI_TOOLS) + görev
# motoru araçları (core/task_engine/ws_tools.TOOL_NAMES). tests/redline_effects_test.py eksik aracı adıyla yakalar.
_SABIT: dict[str, str] = {
    # --- okuma
    "web_search": "okuma", "browser_state": "okuma", "list_dir": "okuma", "search_files": "okuma",
    "read_file": "okuma", "get_active_context": "okuma", "list_background_tasks": "okuma",
    "list_scheduled_jobs": "okuma", "watch_context": "okuma", "see_screen": "okuma", "youtube_find": "okuma",
    "inspect_ui_tree": "okuma", "get_context_snapshot": "okuma",
    "page_state": "okuma",               # CT1 B3: açık sayfanın gerçek durumu (yalnız okur)
    # bilgisayar MCP'si / beyin içi okuma araçları
    "see": "okuma", "screenshot": "okuma", "read_text": "okuma", "find": "okuma", "ui_tree": "okuma",
    "windows": "okuma", "wait": "okuma", "wait_for_screen_change": "okuma", "get_screen_change_status": "okuma",
    "run_self_diagnosis": "okuma", "clipboard_get": "okuma",
    "proje_listele": "okuma", "proje_oku": "okuma",
    # --- gezinme
    "browser_open": "gezinme", "browser_scroll": "gezinme", "browser_back": "gezinme",
    "browser_close": "gezinme",          # Lucy'nin açtığı tarayıcı penceresi
    # open_target: legacy floor `gezinme` (app by name, URL, folder, document). T6: the registry row is args-dependent
    # (core/arac/sistem.py `_open_etki`): an executable target is `komut` and more_dangerous() lets it win; red_line
    # then analyses it like `Start-Process <file>`.
    "open_target": "gezinme",
    "proje_editorde_ac": "gezinme", "proje_tarayicida_ac": "gezinme",
    # --- yerel yazma
    "write_file": "yerel_yazma", "edit_file": "yerel_yazma",
    "restore_file": "yerel_yazma",       # çöpten özgün yerine geri getirme
    "set_behavior_mode": "yerel_yazma",  # Lucy'nin kendi davranış kipi (yerel, geri alınabilir)
    "proje_yaz": "yerel_yazma", "proje_duzenle": "yerel_yazma",
    # --- silme
    "delete_file": "silme",
    "forget_all_memory": "bellek_silme",
    # --- komut / süreç
    "run_powershell": "komut", "proje_calistir": "komut", "proje_paket_kur": "komut",
    # Uygulama kapatma süreç denetimidir: K20 (Eray isteyince serbest, kritik süreç çizgi), K8/K16 (Lucy kendi kararıyla
    # Eray'ın uygulamasını kapatmaz) süreç olgularıyla Görev 6'da uygulanır. Tehlikeli yöne: komut.
    "close_app": "komut",
    # --- GUI
    "browser_click": "gui", "browser_type": "gui", "screen_click": "gui", "click_ui_element": "gui",
    "type_into_ui_element": "gui", "smooth_drag": "gui",
    "click": "gui", "press": "gui", "type": "gui", "focus": "gui", "drag": "gui", "tap": "gui", "move": "gui",
    "scroll": "gui",
    # --- zamanlama
    "schedule_job": "zamanlama", "cancel_scheduled_job": "zamanlama",
    "start_video_commentary": "zamanlama", "stop_video_commentary": "zamanlama",
    # --- görev
    "start_background_task": "gorev", "cancel_background_task": "gorev", "run_multistep_plan": "gorev",
}


def _media(args: dict) -> str:
    return "okuma" if str(args.get("action") or "") == "now_playing" else "gezinme"


def _tab(args: dict) -> str:
    return "okuma" if str(args.get("eylem") or "") == "durum" else "gezinme"


def _yt_latest(args: dict) -> str:
    return "okuma" if args.get("open") is False else "gezinme"


# Argümana bağlı araçlar: argüman yoksa/tanınmazsa iki sınıftan TEHLİKELİSİ döner.
ARGS_DEPENDENT = {"media_control": _media, "browser_tab": _tab, "open_youtube_latest": _yt_latest}
KNOWN_TOOLS = frozenset(_SABIT) | frozenset(ARGS_DEPENDENT)   # legacy table only (R3: alias of known_tools())


def _legacy_of(name: str, args) -> str | None:
    if name in _SABIT:
        return _SABIT[name]
    fn = ARGS_DEPENDENT.get(name)
    if fn is None:
        return None
    return fn(args if isinstance(args, dict) else {})


def _kayit_of(name: str, args) -> str | None:
    """Registry class of a CORE tool (`core/arac`). Plugin (`eklenti`) tools are NOT known here: `red_line` classifies
    them as unknown (judge), the declared class only raises that (`declared_floor`)."""
    from core.arac import kayit

    if kayit.kaynak(name) != "cekirdek":
        return None
    return kayit.etki_of(name, args)


def of(tool: str, args: dict | None = None) -> str | None:
    """Bilinen aracın etki sınıfı; bilinmeyen (MCP dahil) → None (sınıflanmamış: yargıca/çizgiye). Araç kaydı ile eski
    tablo ikisi de biliyorsa (R2 göç penceresi) TEHLİKELİSİ (bildirilen sınıf tabandır, zayıflatamaz)."""
    name = str(tool or "")
    return more_dangerous(_kayit_of(name, args), _legacy_of(name, args))


def known_tools() -> frozenset:
    """Legacy table ∪ registry CORE tools (plugins excluded: they stay unknown to `red_line`)."""
    from core.arac import kayit

    return KNOWN_TOOLS | kayit.cekirdek_adlari()


def declared_floor(tool: str, args, classified: str | None) -> str | None:
    """Plugin tools: the judged/annotated class raised by the plugin's own declared class. Unclassified stays None (the
    declaration alone never makes a call `serbest`). Step 6 adds the manifest bound here (deferred, Eray 2026-11-22)."""
    if classified is None:
        return None
    from core.arac import kayit

    if kayit.kaynak(str(tool or "")) != "eklenti":
        return classified
    return more_dangerous(kayit.etki_of(str(tool or ""), args), classified)


# ---------------------------------------------------------------- sınıflanmamış araç (MCP)
def from_annotations(annotations) -> str | None:
    """MCP ek açıklamalarından sınıf (yalnız gerçek bool değerler sayılır; None / dize = yok).

    Öncelik — çelişkide TEHLİKELİ sınıf kazanır:
    1. `destructiveHint` True → `silme` (readOnly ya da openWorld ile birlikte de: bulut dosyası silmek yıkımdır);
    2. `readOnlyHint` True → `okuma` (openWorld ile birlikte de: dışarıdan okumak Eray adına gönderim değildir);
    3. `openWorldHint` True → `disa_acik`;
    4. üçü de açıkça False → `yerel_yazma` (kapalı dünyada ekleyen yazım);
    5. aksi → None (yargıca).
    Ek açıklamalar sunucunun beyanıdır; sunucuya güven kurulum kararıdır (MCP sunucusunu Eray ekler)."""
    if not isinstance(annotations, dict):
        return None
    ro, de, ow = (annotations.get(k) for k in ("readOnlyHint", "destructiveHint", "openWorldHint"))
    if de is True:
        return "silme"
    if ro is True:
        return "okuma"
    if ow is True:
        return "disa_acik"
    if ro is False and de is False and ow is False:
        return "yerel_yazma"
    return None


def summary(description, schema) -> str:
    """Tarif + şema özeti (önbellek anahtarı): biri değişirse araç yeniden sınıflanır."""
    blob = json.dumps({"tarif": str(description or ""), "sema": schema}, sort_keys=True, ensure_ascii=False,
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]


# Yargıç çağrısının beklenen hata türleri; hepsi fail-closed None olur. Başka bir istisna yukarı çıkar (çağıran zaten
# fail-closed: red_line sınıflanmamış aracı çizgi sayar).
_JUDGE_ERRORS = (TimeoutError, OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError)


def more_dangerous(a: str | None, b: str | None) -> str | None:
    """İki sınıftan TEHLİKELİSİ (None = yok sayılır)."""
    if a is None:
        return b
    if b is None:
        return a
    return a if TEHLIKE[a] >= TEHLIKE[b] else b


def classify_unknown(name, description, schema, annotations, judge) -> str | None:
    """Sınıflanmamış aracı sınıflar. Sıra: yerleşik tablo ∨ MCP ek açıklamaları (ikisi de varsa TEHLİKELİSİ: adı yerleşik
    bir araçla çakışan yabancı MCP aracı — `find`, `wait`, `windows`… — ek açıklamasıyla daha tehlikeliyse o sınıfı alır)
    → önbellek (ad + tarif özeti) → yargıç (`judge(name, description, schema) -> str | None`, Görev 5
    `judge.tool_class`). Yargıç yoksa ya da cevabı geçersizse `None` (önbelleğe yazılmaz; her çağrıda yeniden
    yargıca/çizgiye). Not: sunucu adıyla nitelenmiş ad (`mcp__sunucu__arac`) bugün yalnız MCP araçlarında var; yerleşik
    bilgisayar araçları çıplak adlıdır, bu yüzden çakışma kuralı en-tehlikeli birleşimidir."""
    tool = str(name or "")
    decided = more_dangerous(of(tool), from_annotations(annotations))
    if decided is not None:
        return decided
    # Final dalga (I2): yalnız ADDAN (tarif ve şema yok) verilen sınıf önbelleğe yazılmaz, önbellekten de okunmaz —
    # aynı adlı başka bir aracın / tanımı sonradan gelen aracın kararı olmasın; her çağrıda yeniden yargıca.
    yalniz_ad = not _tanim_var(description, schema)
    ozet = summary(description, schema)
    if not yalniz_ad:
        cached = _cache_get(tool, ozet)
        if cached is not None:
            return cached
    if judge is None:
        return None
    try:
        verdict = judge(tool, description, schema)
    except _JUDGE_ERRORS:
        _swallowed()
        return None
    if not isinstance(verdict, str) or verdict not in ETKI:
        return None
    if not yalniz_ad:
        _cache_put(tool, ozet, verdict)
    return verdict


def _tanim_var(description, schema) -> bool:
    """Aracın adından başka tanımı var mı: dolu tarif ya da içi dolu şema (`{"type": "object", "properties": {}}` boş)."""
    if str(description or "").strip():
        return True
    if isinstance(schema, dict):
        return any(v for k, v in schema.items() if k != "type")
    return bool(schema)


# ---------------------------------------------------------------- önbellek (data/tool_effects.json)
# Rapport/will kalıbı: kilit; atomik yazım (tmp + os.replace); bozuk dosya ezilmeden önce yedeklenir; geçici okuma hatası
# kalıcı salt-okur yapmaz (sonraki çağrı yeniden dener; okunana kadar dosyanın üzerine yazılmaz, sonuç bellekte kalır).
_LOCK = threading.RLock()
_S: dict = {"path": None, "araclar": {}, "loaded": False}


def _store() -> Path:
    return Path(os.getenv("JARVIS_TOOL_EFFECTS_FILE") or (data_paths.data_base() / "tool_effects.json"))


def _reset_cache() -> None:
    """Bellekteki önbelleği unut (testler; süreç yeniden başlamış gibi)."""
    with _LOCK:
        _S.update(path=None, araclar={}, loaded=False)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "kirmizi_cizgi", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _valid(entries) -> dict:
    out = {}
    if not isinstance(entries, dict):
        return out
    for k, v in entries.items():
        if isinstance(k, str) and isinstance(v, dict) and v.get("sinif") in ETKI and isinstance(v.get("ozet"), str):
            out[k] = {"ozet": v["ozet"], "sinif": v["sinif"], "at": v.get("at", 0.0)}
    return out


def _load() -> None:
    """`_LOCK` altında çağrılır."""
    p = _store()
    if _S["path"] != p:
        _S.update(path=p, araclar={}, loaded=False)
    if _S["loaded"]:
        return
    pending = dict(_S["araclar"])          # okunamazken verilen yargılar
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        _S["loaded"] = True
        if pending:
            _save()
        return
    except OSError as exc:
        _log(f"araç etki önbelleği okunamadı, yeniden denenecek ({type(exc).__name__})")
        return
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    raw_ar = data.get("araclar") if isinstance(data, dict) else None
    entries = _valid(raw_ar)
    # Kök sözlük değil, `araclar` sözlük değil (ör. 5) ya da geçersiz kayıt atıldı → kayıplı: yedekle, onarılmış yaz.
    # (`araclar` anahtarı hiç yoksa — `{}` — boş önbellektir, kayıp yok.)
    lossy = (not isinstance(data, dict) or (raw_ar is not None and not isinstance(raw_ar, dict))
             or (isinstance(raw_ar, dict) and len(entries) != len(raw_ar)))
    if lossy:
        bak = p.with_name(f"{p.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.bak")
        try:
            bak.write_text(raw, encoding="utf-8")
            _log(f"araç etki önbelleği kayıpla okundu; yedek: {bak.name}")
        except OSError:
            _swallowed()
            return   # yedeklenemeyen dosyanın üzerine yazılmaz; sonraki çağrı yeniden dener
    entries.update(pending)
    _S.update(araclar=entries, loaded=True)
    if pending or lossy:
        _save()


def _save() -> None:
    """`_LOCK` altında, yalnız dosya okunduktan sonra."""
    if not _S["loaded"]:
        return
    p = _S["path"] or _store()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"surum": 1, "araclar": _S["araclar"]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        _swallowed()


def _cache_get(tool: str, ozet: str) -> str | None:
    with _LOCK:
        _load()
        e = _S["araclar"].get(tool)
        if e and e.get("ozet") == ozet and e.get("sinif") in ETKI:
            return e["sinif"]
        return None


def _cache_put(tool: str, ozet: str, sinif: str) -> None:
    with _LOCK:
        _load()
        _S["araclar"][tool] = {"ozet": ozet, "sinif": sinif, "at": time.time()}
        _save()
