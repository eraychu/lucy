"""Adım 4 Task 3 — araç etki sınıfları (`core/redline/effects.py`).

- `core/brain_tools.py`'deki HER aracın (ve beynin bildiği bilgisayar/görev motoru araçlarının) etki sınıfı var; eksik
  araç adıyla başarısız olur (yeni araç eklenince tablo da güncellenmeli);
- argümana bağlı araçlar (medya, sekme) argümansız da sınıflanır (iki sınıftan tehlikelisi);
- bilinmeyen / MCP aracı `of()`'ta `None` (sınıflanmamış → yargıca/çizgiye);
- `classify_unknown`: MCP ek açıklamaları önce (çelişkide tehlikeli sınıf); ek açıklamasız araç sahte yargıçla BİR KEZ
  sınıflanır, ikinci çağrı önbellekten (süreç yeniden başlasa da dosyadan); tarif değişince yeniden; yargıç yok → `None`
  (önbelleğe yazılmaz); yargıcın geçersiz cevabı / istisnası → `None`; bozuk önbellek dosyası yedeklenir.

Ağ yok, LLM yok: yargıç sahte çağrılabilir. Önbellek dosyası geçici klasörde (`JARVIS_TOOL_EFFECTS_FILE`).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; test env'i BUNDAN SONRA yazılır

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
_TMP = tempfile.mkdtemp(prefix="jarvis_test_tool_effects_")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_TMP) / "moved_paths.json")   # final wave C1: never the real data/ file

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _all_tool_names() -> set[str]:
    from core.brain_policy import AUTONOMOUS_TOOLS, ROUTINE_GUI_TOOLS, STATE_CHANGING_TOOLS
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS, SEE_SCREEN_DEF
    from core.task_engine.ws_tools import TOOL_NAMES

    names = {d["function"]["name"] for d in BUILTIN_TOOL_DEFINITIONS + EXTRA_AUTONOMOUS_DEFS + [SEE_SCREEN_DEF]}
    return names | set(AUTONOMOUS_TOOLS) | set(STATE_CHANGING_TOOLS) | set(ROUTINE_GUI_TOOLS) | set(TOOL_NAMES)


def _use_store(name: str) -> Path:
    """Her bölüm kendi önbellek dosyasıyla, bellekteki önbellek sıfırlanmış başlar."""
    from core.redline import effects

    p = Path(_TMP) / name
    os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(p)
    effects._reset_cache()
    return p


class FakeJudge:
    def __init__(self, answer="yerel_yazma", exc: Exception | None = None):
        self.answer = answer
        self.exc = exc
        self.calls: list[tuple] = []

    def __call__(self, name, description, schema):
        self.calls.append((name, description, schema))
        if self.exc is not None:
            raise self.exc
        return self.answer


# ---------------------------------------------------------------- tablo
def test_every_tool_classified():
    from core.redline import effects

    names = _all_tool_names()
    missing = sorted(n for n in names if effects.of(n) is None)
    check("her araç sınıflı (eksik araç adıyla)", not missing, f"eksik: {missing}")
    bad = sorted(n for n in names if effects.of(n) is not None and effects.of(n) not in effects.ETKI)
    check("sınıflar ETKI kümesinde", not bad, f"geçersiz: {bad}")
    check("ETKI kümesi brief'teki on sınıf",
          set(effects.ETKI) == {"okuma", "gezinme", "yerel_yazma", "silme", "komut", "gui", "disa_acik", "zamanlama",
                                "bellek_silme", "gorev"}, str(effects.ETKI))
    check("tablo brain_tools adlarının tamamı (fazlası değil eksik değil)",
          set(effects.known_tools()) >= names, str(sorted(names - set(effects.known_tools()))))


def test_key_classes():
    from core.redline import effects

    beklenen = {
        "delete_file": "silme", "forget_all_memory": "bellek_silme", "run_powershell": "komut",
        "write_file": "yerel_yazma", "edit_file": "yerel_yazma", "restore_file": "yerel_yazma",
        "read_file": "okuma", "list_dir": "okuma", "web_search": "okuma", "see_screen": "okuma",
        "browser_open": "gezinme", "open_target": "gezinme", "browser_scroll": "gezinme",
        "browser_click": "gui", "browser_type": "gui", "click_ui_element": "gui", "type_into_ui_element": "gui",
        "screen_click": "gui", "smooth_drag": "gui", "click": "gui", "press": "gui", "type": "gui",
        "schedule_job": "zamanlama", "cancel_scheduled_job": "zamanlama", "start_video_commentary": "zamanlama",
        "start_background_task": "gorev", "run_multistep_plan": "gorev", "cancel_background_task": "gorev",
        "close_app": "komut", "proje_calistir": "komut", "proje_paket_kur": "komut", "proje_yaz": "yerel_yazma",
        "proje_oku": "okuma",
    }
    wrong = {k: (effects.of(k), v) for k, v in beklenen.items() if effects.of(k) != v}
    check("anahtar araç sınıfları", not wrong, str(wrong))


def test_args_dependent():
    from core.redline import effects

    check("media_control now_playing → okuma", effects.of("media_control", {"action": "now_playing"}) == "okuma")
    check("media_control play_pause → gezinme", effects.of("media_control", {"action": "play_pause"}) == "gezinme")
    check("media_control argümansız → gezinme (tehlikelisi)", effects.of("media_control") == "gezinme")
    check("browser_tab durum → okuma", effects.of("browser_tab", {"eylem": "durum"}) == "okuma")
    check("browser_tab ac → gezinme", effects.of("browser_tab", {"eylem": "ac", "url": "https://x.com"}) == "gezinme")
    check("browser_tab bilinmeyen eylem → gezinme", effects.of("browser_tab", {"eylem": "???"}) == "gezinme")
    check("open_youtube_latest open=false → okuma", effects.of("open_youtube_latest", {"query": "a", "open": False})
          == "okuma")
    check("open_youtube_latest varsayılan → gezinme", effects.of("open_youtube_latest", {"query": "a"}) == "gezinme")
    check("argümana bağlı araçlar listelenir", {"media_control", "browser_tab", "open_youtube_latest"}
          <= set(effects.ARGS_DEPENDENT), str(effects.ARGS_DEPENDENT))


def test_unknown_is_none():
    from core.redline import effects

    check("bilinmeyen araç → None", effects.of("bilinmeyen_arac") is None)
    check("MCP aracı → None", effects.of("mcp__bulut__dosya_sil", {"dosya_kimligi": "1"}) is None)
    check("boş ad → None", effects.of("") is None)
    check("büyük harf adı eşleşmez (ad birebir)", effects.of("DELETE_FILE") is None)


# ---------------------------------------------------------------- sınıflanmamış araç
def test_annotations_first():
    from core.redline import effects

    _use_store("ann.json")
    j = FakeJudge("okuma")
    c = effects.classify_unknown
    check("readOnlyHint → okuma", c("mcp__a__oku", "okur", {}, {"readOnlyHint": True}, j) == "okuma")
    check("destructiveHint → silme", c("mcp__a__sil", "siler", {}, {"destructiveHint": True}, j) == "silme")
    check("openWorldHint → disa_acik", c("mcp__a__gonder", "gönderir", {}, {"openWorldHint": True}, j) == "disa_acik")
    check("readOnly + destructive (çelişki) → silme",
          c("mcp__a__x", "", {}, {"readOnlyHint": True, "destructiveHint": True}, j) == "silme")
    check("destructive + openWorld → silme (yıkım dışa gidenden önce)",
          c("mcp__a__y", "", {}, {"destructiveHint": True, "openWorldHint": True}, j) == "silme")
    check("readOnly + openWorld → okuma (dışarıdan okuma Eray adına gönderim değil)",
          c("mcp__a__z", "", {}, {"readOnlyHint": True, "openWorldHint": True}, j) == "okuma")
    check("readOnly=False destructive=False openWorld=False → yerel_yazma",
          c("mcp__a__w", "", {}, {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}, j)
          == "yerel_yazma")
    check("ek açıklama karar verince yargıç çağrılmaz", not j.calls, str(j.calls))
    check("ek açıklama sonucu önbelleğe yazılmaz (gerek yok)", not Path(os.environ["JARVIS_TOOL_EFFECTS_FILE"]).exists())
    j2 = FakeJudge("komut")
    check("dize 'true' ek açıklama sayılmaz (yalnız bool) → yargıç",
          c("mcp__a__s", "t", {}, {"readOnlyHint": "true"}, j2) == "komut" and len(j2.calls) == 1)
    # Düzeltme 1 (IMPORTANT-1): yerleşik adla çakışan yabancı MCP aracı ek açıklamasıyla daha tehlikeliyse o sınıf
    check("çakışan ad 'find' + destructiveHint → silme (tablo okumayı ezmez)",
          c("find", "deletes things", {}, {"destructiveHint": True}, None) == "silme")
    check("çakışan ad 'wait' + openWorldHint → disa_acik", c("wait", "", {}, {"openWorldHint": True}, None)
          == "disa_acik")
    check("çakışan ad 'read_file' + destructiveHint → silme",
          c("read_file", "", {}, {"destructiveHint": True}, None) == "silme")
    check("çakışan ad + daha güvenli ek açıklama → tablo sınıfı kalır (delete_file + readOnly → silme)",
          c("delete_file", "", {}, {"readOnlyHint": True}, None) == "silme")
    check("çakışan ad + ek açıklamasız → tablo sınıfı", c("find", "", {}, None, None) == "okuma")
    check("more_dangerous sırası", effects.more_dangerous("okuma", "silme") == "silme"
          and effects.more_dangerous("disa_acik", "silme") == "silme" and effects.more_dangerous(None, "gui") == "gui")
    check("TEHLIKE her sınıfı kapsar", set(effects.TEHLIKE) == set(effects.ETKI))


def test_judge_once_and_cache():
    from core.redline import effects

    store = _use_store("judge.json")
    j = FakeJudge("yerel_yazma")
    schema = {"type": "object", "properties": {"ad": {"type": "string"}}}
    ann = {"readOnlyHint": None, "destructiveHint": None, "openWorldHint": None}   # derlem biçimi: hepsi None
    r1 = effects.classify_unknown("mcp__not__ekle", "Not ekler", schema, ann, j)
    r2 = effects.classify_unknown("mcp__not__ekle", "Not ekler", schema, ann, j)
    check("yargıç sınıflar", r1 == "yerel_yazma", str(r1))
    check("ikinci çağrı önbellekten (yargıç bir kez)", r2 == "yerel_yazma" and len(j.calls) == 1, str(j.calls))
    check("önbellek dosyası yazıldı", store.exists())
    data = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
    check("dosyada ad + tarif özeti + sınıf", "mcp__not__ekle" in json.dumps(data) and "yerel_yazma" in json.dumps(data),
          str(data)[:300])
    effects._reset_cache()   # süreç yeniden başladı gibi
    j_new = FakeJudge("silme")
    r3 = effects.classify_unknown("mcp__not__ekle", "Not ekler", schema, None, j_new)
    check("yeniden başlatmadan sonra dosyadan (yargıç çağrılmaz)", r3 == "yerel_yazma" and not j_new.calls,
          f"{r3} {j_new.calls}")
    r4 = effects.classify_unknown("mcp__not__ekle", "Notu ve tüm notları siler", schema, None, j_new)
    check("tarif değişince yeniden sınıflanır", r4 == "silme" and len(j_new.calls) == 1, f"{r4} {j_new.calls}")
    r5 = effects.classify_unknown("mcp__not__ekle", "Notu ve tüm notları siler",
                                  {"type": "object", "properties": {"hepsi": {"type": "boolean"}}}, None, j_new)
    check("şema değişince de yeniden sınıflanır", r5 == "silme" and len(j_new.calls) == 2, f"{r5} {j_new.calls}")
    check("yargıca ad, tarif, şema verilir", j.calls and j.calls[0] == ("mcp__not__ekle", "Not ekler", schema),
          str(j.calls[:1]))
    # Final wave I2: a class decided from the NAME only (no description, empty schema) is never cached nor read back.
    j_ad = FakeJudge("okuma")
    for _ in range(2):
        effects.classify_unknown("mcp__x__adsiz", "", {"type": "object", "properties": {}}, None, j_ad)
    data = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
    check("I2: name-only classification is not cached (judge asked each time, nothing written)",
          len(j_ad.calls) == 2 and "mcp__x__adsiz" not in json.dumps(data), f"{j_ad.calls} {str(data)[:200]}")


def test_no_judge_and_bad_answers():
    from core.redline import effects

    store = _use_store("nojudge.json")
    check("yargıç yok → None", effects.classify_unknown("mcp__x__y", "bir şey yapar", {}, None, None) is None)
    check("yargıç yok → yine None (önbellek yok)",
          effects.classify_unknown("mcp__x__y", "bir şey yapar", {}, {}, None) is None)
    check("yargıç yokken önbellek yazılmaz", not store.exists())
    bad = FakeJudge("çok güvenli")
    check("geçersiz sınıf → None", effects.classify_unknown("mcp__x__y", "d", {}, None, bad) is None)
    bad2 = FakeJudge(None)
    check("yargıç None döner → None", effects.classify_unknown("mcp__x__y", "d", {}, None, bad2) is None)
    boom = FakeJudge(exc=TimeoutError("zaman aşımı"))
    check("yargıç istisnası → None", effects.classify_unknown("mcp__x__y", "d", {}, None, boom) is None)
    check("başarısız yargı önbelleğe yazılmaz", not store.exists())
    again = FakeJudge("okuma")
    check("başarısız yargıdan sonra yargıca yeniden gidilir",
          effects.classify_unknown("mcp__x__y", "d", {}, None, again) == "okuma" and len(again.calls) == 1)
    check("tanımlı araç classify_unknown'da tablo sınıfını alır (yargıç çağrılmaz)",
          effects.classify_unknown("delete_file", "", {}, None, again) == "silme" and len(again.calls) == 1)


def test_corrupt_cache_backed_up():
    from core.redline import effects

    store = _use_store("corrupt.json")
    store.write_text("{bozuk json", encoding="utf-8")
    j = FakeJudge("gui")
    r = effects.classify_unknown("mcp__ui__bas", "düğmeye basar", {}, None, j)
    check("bozuk önbellekte yine sınıflar", r == "gui", str(r))
    baks = list(Path(_TMP).glob("corrupt.json.*.bak"))
    check("bozuk dosya yedeklendi", len(baks) == 1, str(baks))
    check("yedek ham içeriği taşır", baks and baks[0].read_text(encoding="utf-8") == "{bozuk json")
    data = json.loads(store.read_text(encoding="utf-8"))
    check("dosya geçerli JSON olarak yeniden yazıldı", "mcp__ui__bas" in json.dumps(data))
    # Düzeltme 1 (MINOR-1): geçerli JSON ama `araclar` sözlük değil → çökmez, yedeklenir, onarılır
    store2 = _use_store("araclar5.json")
    store2.write_text('{"araclar": 5}', encoding="utf-8")
    j5 = FakeJudge("okuma")
    r5 = effects.classify_unknown("mcp__x__oku", "okur", {}, None, j5)
    check("'araclar': 5 → çökmeden sınıflar", r5 == "okuma", str(r5))
    baks5 = list(Path(_TMP).glob("araclar5.json.*.bak"))
    check("'araclar': 5 dosyası yedeklendi", len(baks5) == 1 and baks5[0].read_text(encoding="utf-8")
          == '{"araclar": 5}', str(baks5))
    d5 = json.loads(store2.read_text(encoding="utf-8"))
    check("'araclar': 5 dosyası onarıldı", isinstance(d5.get("araclar"), dict) and "mcp__x__oku" in d5["araclar"],
          str(d5))
    effects._reset_cache()
    j6 = FakeJudge("silme")
    check("onarılmış dosyadan okunur (yargıç çağrılmaz)",
          effects.classify_unknown("mcp__x__oku", "okur", {}, None, j6) == "okuma" and not j6.calls)
    store3 = _use_store("bos.json")
    store3.write_text("{}", encoding="utf-8")
    effects.classify_unknown("mcp__x__y", "d", {}, None, FakeJudge("gui"))
    check("'{}' boş önbellek kayıp sayılmaz (yedek yok)", not list(Path(_TMP).glob("bos.json.*.bak")))


def main() -> int:
    for fn in (test_every_tool_classified, test_key_classes, test_args_dependent, test_unknown_is_none,
               test_annotations_first, test_judge_once_and_cache, test_no_judge_and_bad_answers,
               test_corrupt_cache_backed_up):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError) as exc:   # adıyla FAIL
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
