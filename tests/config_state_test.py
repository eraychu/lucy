"""Faz 6: tek ayar katmanı + durum dosyası şeması/migration."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_config() -> None:
    from core import config

    os.environ.pop("JARVIS_ROUTER_BUDGET_SEC", None)
    check("config: varsayılan", config.get("router.budget_sec") == 1.8 and config.source("router.budget_sec") == "default")
    os.environ["JARVIS_ROUTER_BUDGET_SEC"] = "2.5"
    check("config: ortam değişkeni kazanır", config.get("router.budget_sec") == 2.5 and config.source("router.budget_sec") == "env")
    os.environ["JARVIS_ROUTER_BUDGET_SEC"] = "bozuk"
    check("config: bozuk ortam değeri varsayılana düşer", config.get("router.budget_sec") == 1.8)
    os.environ.pop("JARVIS_ROUTER_BUDGET_SEC", None)
    os.environ["JARVIS_SEMANTIC_ROUTER"] = "off"
    check("config: bool çevirimi", config.get("semantic_router") is False)
    os.environ.pop("JARVIS_SEMANTIC_ROUTER", None)
    with patch("core.preferences.get", lambda k, d=None: 99 if k == "watch.react_max_per_hour" else d):
        check("config: preferences.json ikinci sırada", config.get("watch.react_max_per_hour") == 99)
    check("config: özel ortam adı", config.env_name("llm.timeout") == "JARVIS_LLM_TIMEOUT")
    try:
        config.get("yok.boyle.ayar")
        check("config: bilinmeyen anahtar hata verir", False)
    except KeyError:
        check("config: bilinmeyen anahtar hata verir", True)
    check("config: describe tüm ayarları listeler", len(config.describe()) == len(config.SETTINGS))
    sites = {p: (ROOT / p).read_text(encoding="utf-8") for p in
             ("core/router.py", "core/llm_gateway.py", "core/metrics.py", "server.py", "main.py", "mind/dialog_loop.py", "tools/vision.py",
              "mind/turn_control.py", "mind/bg_events.py", "mind/console_io.py")}   # Task 0: döngü yardımcıları
    check("config: dağınık os.getenv('JARVIS_…') kalmadı",
          not any('os.getenv("JARVIS_' in s for s in sites.values()), "")


def test_schema() -> None:
    from core import state_schema as S

    d = S.upgrade("character_state", {"pose": "sitting", "ledge": {"title": "Notepad"}})
    check("şema: eski kenar kaydı ledge_sitting'e taşındı", d["pose"] == "ledge_sitting" and d["schema"] == S.CURRENT["character_state"])
    d = S.upgrade("character_state", {"pose": "sitting", "ledge": {}})
    check("şema: kenarsız oturma değişmez", d["pose"] == "sitting")
    d = S.upgrade("lucy_state", {"version": 1, "pose": "standing"})
    check("şema: lucy_state version -> schema", "version" not in d and d["schema"] == S.CURRENT["lucy_state"])
    d = S.upgrade("lucy_state", {"schema": 2, "modes": {"quiet_mode": True, "screen_comments": False}})
    check("şema v3: eski sessiz mod -> yumuşak kısıtlama", not d["modes"]["quiet_mode"]
          and d["modes"]["screen_comments"] and d["restraint"]["level"] > 0)
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "mood.json"
        bad.write_text("{bozuk json", encoding="utf-8")
        out = S.read_json(bad, "mood")
        backups = list(Path(tmp).glob("mood.corrupt-*.json"))
        check("şema: bozuk dosya yedeklenir, {} döner", out == {} and len(backups) == 1)
        ok = Path(tmp) / "prefs.json"
        ok.write_text(json.dumps({"browser": {"default": "opera"}}), encoding="utf-8")
        check("şema: şemasız dosya sürüm 1'den yükseltilir", S.read_json(ok, "preferences")["schema"] == 1)
        check("şema: olmayan dosya {}", S.read_json(Path(tmp) / "yok.json", "mood") == {})


def test_state_modules_stamp() -> None:
    from core import self_state

    with tempfile.TemporaryDirectory() as tmp:
        old = self_state.STATE_PATH
        try:
            self_state.STATE_PATH = Path(tmp) / "character_state.json"
            self_state.STATE_PATH.write_text(json.dumps({"pose": "sitting", "ledge": {"title": "X"}}), encoding="utf-8")
            self_state._CACHE = None
            st = self_state.get()
            check("self_state: açılışta migration uygulanır", st.get("pose") == "ledge_sitting" and st.get("schema") == 2)
        finally:
            self_state.STATE_PATH = old
            self_state._CACHE = None


def main() -> int:
    for fn in (test_config, test_schema, test_state_modules_stamp):
        try:
            fn()
        except Exception as exc:
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nFAZ 6 TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
