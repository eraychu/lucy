"""Step 5 CFG: engineering constants live in core/config.py; preferences cannot turn on G-SEC flags."""
from __future__ import annotations

import importlib
import os
import sys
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


def test_gsec_prefs() -> None:
    from core import config

    for k in ("task_engine.enabled", "ozerklik.enabled"):
        os.environ.pop(config.env_name(k), None)
        check(f"{k}: default off", config.get(k) is False)
        check(f"{k}: not a prefs setting", config.SETTINGS[k].prefs is False)
        with patch("core.preferences.get", lambda key, d=None: True):
            check(f"{k}: preferences cannot turn it on", config.get(k) is False and config.source(k) == "default")
    os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
    try:
        check("task_engine.enabled: env still opens it (live test)", config.get("task_engine.enabled") is True)
    finally:
        os.environ.pop("JARVIS_TASK_ENGINE_ENABLED", None)


def test_constants_from_config() -> None:
    from core import config

    pr = importlib.import_module("perception.process_ring")
    check("process ring poll 250-500 ms", 0.25 <= config.get("process_ring.poll_sec") <= 0.5
          and pr.DEFAULT_POLL_S == config.get("process_ring.poll_sec"))
    ev = importlib.import_module("perception.evidence_vault")
    check("kanit disk cap from config", ev.DISK_CAP_BYTES == config.get("kanit.disk_tavani_mb") * 1024 * 1024)
    check("proc_logs disk cap key", config.get("proc_logs.disk_tavani_mb") > 0)
    web = importlib.import_module("tools.web")
    check("web constants", web.OKUMA_AZAMI_BAYT == config.get("web.max_bytes")
          and web.SAYFA_BOLUM_KARAKTER == config.get("web.section_chars"))
    br = importlib.import_module("tools.browser")
    check("browser constants", br.RENDER_TIMEOUT_SN == config.get("browser.render_timeout_sec")
          and br.INDIRME_ZAMAN_ASIMI_SN == config.get("browser.download_timeout_sec"))
    rs = importlib.import_module("tools.research")
    check("research constants", rs.ARAMA_SONUC == config.get("research.search_results")
          and rs.LLM_ZAMAN_ASIMI_SN == config.get("research.llm_timeout_sec"))
    res = importlib.import_module("core.task_engine.resources")
    check("resources constants", res.YAZMA_DURAKSAMA_SN == config.get("resources.typing_pause_sec")
          and res.KENDI_GIRDI_HALKA == config.get("resources.own_input_ring"))
    si = importlib.import_module("tools.sysinspect")
    check("sysinspect constants", si.LIST_LIMIT == config.get("sysinspect.list_limit"))
    for k, s in config.SETTINGS.items():
        if k.split(".")[0] in ("process_ring", "kanit", "proc_logs", "web", "browser", "research", "resources", "sysinspect"):
            check(f"{k}: engineering limit marked", "ADR-044" in s.help)


def main() -> int:
    for fn in (test_gsec_prefs, test_constants_from_config):
        try:
            fn()
        except Exception as exc:
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TESTS FAILED.")
        return 1
    print(f"\nCFG STEP 5 TESTS PASSED ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
