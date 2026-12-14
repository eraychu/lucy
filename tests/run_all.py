"""Tüm testleri tek komutla çalıştırır (Faz 0 güvenlik ağı).

Her `tests/*_test.py` ayrı süreçte çalışır; biri çökse diğerleri etkilenmez.
Canlı sunucu isteyen testler (pet_visual_test) sunucu kapalıysa ATLANIR.

Kullanım:
    python tests/run_all.py                       # hepsi (SİSTEM Python 3.12; .venv eksik ortam)
    python tests/run_all.py --quick               # hızlı alt küme (~15 sn; pre-commit kancası)
    python tests/run_all.py --only pet_           # ada göre filtre
    python tests/run_all.py --skip agents_test    # birini atla
    python tests/run_all.py --save docs/BASELINE.md
    python tests/run_all.py -j 6                  # 6 test süreci aynı anda (SERIAL_TESTS hep tek başına, sonda)

Çıkış kodu: tüm çalıştırılan testler geçtiyse 0, aksi halde 1.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import tempfile
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
TEST_LOG_DIR = ROOT / "logs" / "test"  # test koşularının günlükleri (üretimden ayrı)
_DURATIONS = TEST_LOG_DIR / "durations.json"  # önceki koşunun test süreleri (uzun testler önce)

# Canlı sunucu (http://127.0.0.1:8765) gerektiren testler.
LIVE_TESTS = {"pet_visual_test"}
LIVE_PORT = 8765
# Hızlı, ağsız, sunucusuz çekirdek sözleşmeler (pre-commit kancası). Yavaş/görsel testler tam koşuda.
QUICK_TESTS = {
    "security_resilience_test", "latency_prompt_test", "memory_quality_test", "mind_test",
    "config_state_test", "bus_modules_test", "posture_machine_test", "brain_structure_test",
    "turn_pipeline_test", "omni_watch_test",
}
DEFAULT_TIMEOUT = 180
# Known slow tests (engineering): seconds used for longest-first ordering when logs/test/durations.json is missing
# (fresh worktrees have no logs/), and as a floor for their timeout. A test's timeout is
# max(--timeout, 2 x its known duration), so a ~170 s test does not time out on a loaded machine.
SLOW_TESTS = {"adim3_final_fixes_test": 170.0, "ct1_motion_test": 100.0,
              "sulk_affect_test": 45.0, "sandbox_eval_test": 90.0, "gelistirme_e2e_test": 120.0,
              "gelistirme_core_branch_test": 200.0, "avatar_page_probe_test": 90.0}
# Paralel koşuda (-j > 1) yük altında zamanlamaya duyarlı ya da paylaşılan kaynağa dokunan testler: en sonda, tek tek.
# task_engine_tools_test: detached-run check waits only 1 s; under parallel load the crashing child has not even
# started Python yet, so it reads as running.
# sandbox_eval_test / gelistirme_e2e_test (step 6 S4/E2E): real AppContainers, icacls and a shared runtime cache under
# %TEMP%\lucy_sandbox_eval (file lock); the entry for a file that does not exist yet is harmless (`ser` only lists
# existing files).
# autonomy_test (2026-11-29 integration pass): passes alone, via the runner alone and beside 10 busy loops, but failed 128/129
# in 3 of 5 full `-j 6` runs (77-88 s vs 28-39 s when green): a load-timing race of the engine threads (see commit a032723).
# avatar_page_probe_test: two software-GL Chromium pages (CPU bound, ~1 min); alone at the end it stays stable and fast.
SERIAL_TESTS = {"latency_prompt_test", "pet_visual_test", "task_engine_tools_test", "sandbox_eval_test",
                "gelistirme_e2e_test", "autonomy_test", "avatar_page_probe_test"}
# Varsayılan iş sayısı: CPU-2 (en çok 8); JARVIS_TEST_JOBS=1 eski sıralı koşu. Bekçi koşuları -j 6 ile sürekli yeşil.
DEFAULT_JOBS = int(os.environ.get("JARVIS_TEST_JOBS", "0") or 0) or max(1, min(8, (os.cpu_count() or 2) - 2))


def _server_up(port: int = LIVE_PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _tail(text: str, n: int = 12) -> str:
    """Last `n` lines, plus the test's own failing check lines (a long passing tail used to push `[FAIL] ...` out of the report)."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    tail = lines[-n:]
    failed = [ln[:600] for ln in lines[:-n] if "[FAIL" in ln or "FAIL " in ln[:12] or "BAŞARISIZ" in ln][:6]
    return "\n".join(failed + tail)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill a timed-out test AND its children: an orphaned ProcessPoolExecutor worker once kept logs open for an
    hour and hung every later test that logged."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    try:
        proc.kill()
    except OSError:
        pass


def run_one(path: Path, timeout: int) -> dict:
    t0 = time.monotonic()
    env = dict(os.environ)
    tmp_root = Path(tempfile.mkdtemp(prefix="jarvis_test_"))  # the test's single scratch root, removed afterwards
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("JARVIS_AUDIO_MODE", "headphones")  # etkileşimli soru sormasın
    env.setdefault("JARVIS_CALL_SENSE", "0")  # the call sense must not read the developer's real audio sessions
    # Test günlükleri üretim logs/'una karışmasın (system.log, latency_*, metrics, agents, events).
    # One log dir per test (kept for debugging): parallel tests sharing one system.log made RotatingFileHandler
    # rollover fail on Windows (another process holds the file) and every later logging test hung.
    env.setdefault("JARVIS_LOG_DIR", str(TEST_LOG_DIR / path.stem))
    # Her test temiz bir davranış durumuyla başlasın (kullanıcının gerçek sessiz modu/kuralı sızmasın).
    env.setdefault("JARVIS_LUCY_STATE_FILE", str(tmp_root / "lucy_state.json"))
    # Etkinlik kaydı da üretim data/activity.json'una yazılmasın (core/activity).
    env.setdefault("JARVIS_ACTIVITY_FILE", str(tmp_root / "activity.json"))
    env.setdefault("JARVIS_COMMITMENTS_FILE", str(tmp_root / "commitments.json"))
    # Eray'ın ricaları ve Lucy'nin izlenimleri (core/mind/rapport; ADR-044) üretim data/rapport.json'una yazılmasın.
    env.setdefault("JARVIS_RAPPORT_FILE", str(tmp_root / "rapport.json"))
    # Lucy'nin istekleri ve ukdeleri (core/mind/will; Adım 3) üretim data/will.json'una yazılmasın.
    env.setdefault("JARVIS_WILL_FILE", str(tmp_root / "will.json"))
    # Taşınan yollar kaydı (final dalga C1) üretim data/moved_paths.json'una yazılmasın.
    env.setdefault("JARVIS_MOVED_PATHS_FILE", str(tmp_root / "moved_paths.json"))
    # Lucy'nin kendi hayatı (Y1, core/mind/life.py) üretim data/life.json'una yazılmasın.
    env.setdefault("JARVIS_LIFE_FILE", str(tmp_root / "life.json"))
    # 4. adım kalıcı kayıtları da üretime yazılmasın.
    env.setdefault("JARVIS_ABSENCE_FILE", str(tmp_root / "absence.json"))
    env.setdefault("JARVIS_TOOL_EFFECTS_FILE", str(tmp_root / "tool_effects.json"))
    # Lucy'nin duygusu, karakter durumu ve kullanım sayaçları da üretime yazılmasın (soul/mood, core/self_state,
    # core/metrics; slice-end review Y1).
    env.setdefault("JARVIS_MOOD_FILE", str(tmp_root / "mood.json"))
    env.setdefault("JARVIS_CHARACTER_STATE_FILE", str(tmp_root / "character_state.json"))
    env.setdefault("JARVIS_USAGE_FILE", str(tmp_root / "usage.json"))
    proc = subprocess.Popen(
        [sys.executable, str(path)] + (["--live"] if path.stem in LIVE_TESTS else []),
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        errors="replace", env=env, stdin=subprocess.DEVNULL,
    )
    try:
        so, se = proc.communicate(timeout=timeout)
        status = "PASS" if proc.returncode == 0 else "FAIL"
        out = (so or "") + ("\n" + se if se else "")
        code = proc.returncode
    except subprocess.TimeoutExpired:
        status, code = "TIMEOUT", None
        _kill_tree(proc)
        try:
            so, _se = proc.communicate(timeout=10)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            so = ""
        out = so or ""
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    return {
        "name": path.stem,
        "status": status,
        "code": code,
        "secs": round(time.monotonic() - t0, 1),
        "tail": _tail(out),
    }


def main() -> int:
    # Windows konsolu (cp1254) test çıktısındaki Unicode'da çökmesin.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="ada göre filtre (alt dize)")
    ap.add_argument("--quick", action="store_true", help="yalnız hızlı çekirdek testler (QUICK_TESTS)")
    ap.add_argument("--skip", action="append", default=[], help="atlanacak test adı")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("-j", "--jobs", type=int, default=DEFAULT_JOBS, help="aynı anda koşan test süreci sayısı")
    ap.add_argument("--live", action="store_true",
                    help="canlı Lucy'ye bağlanan testleri de koş (sahte tutma/sallama olayları gerçek duyguya yazılır)")
    ap.add_argument("--save", default="", help="sonucu markdown olarak kaydet")
    ap.add_argument("-v", "--verbose", action="store_true", help="geçen testlerin çıktısını da göster")
    args = ap.parse_args()

    files = sorted(p for p in TESTS.glob("*_test.py"))
    if args.only:
        files = [p for p in files if args.only in p.stem]
    if args.quick:
        files = [p for p in files if p.stem in QUICK_TESTS]
    files = [p for p in files if p.stem not in set(args.skip)]

    # 2026-11-18: Lucy açıkken tam koşu pet_visual_test'i canlıya bağlayıp sahte "sallama" bastı → Lucy
    # otururken kızdı. Artık yalnız açık --live ile.
    live = bool(args.live) and _server_up()
    results = []

    def _report(r: dict) -> None:
        print(f"[{r['status']:<7}] {r['name']}  ({r['secs']} sn)", flush=True)
        if r["status"] != "PASS" or args.verbose:
            for ln in r["tail"].splitlines():
                print(f"          {ln}")

    runnable = []
    for path in files:
        if path.stem in LIVE_TESTS and not live:
            results.append({"name": path.stem, "status": "SKIP", "code": None, "secs": 0.0,
                            "tail": "canlı test: run_jarvis3d.py açıkken --live ile çalıştır"})
            print(f"[SKIP]    {path.stem}  (canlı; --live gerekir)")
            continue
        runnable.append(path)

    jobs = max(1, args.jobs)
    if jobs == 1:
        for path in runnable:
            print(f"[....]    {path.stem}", end="\r", flush=True)
            r = run_one(path, args.timeout)
            results.append(r)
            _report(r)
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        # En uzun testler önce başlasın (önceki koşunun süreleri): duvar saati ≈ en uzun tek test, kuyruğa sıkışmaz.
        try:
            _prev = json.loads(_DURATIONS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _prev = {}
        def _dur(p: Path) -> float:
            return float(_prev.get(p.stem, SLOW_TESTS.get(p.stem, 60.0)))

        def _tmo(p: Path) -> int:
            return max(args.timeout, int(2 * max(_dur(p), SLOW_TESTS.get(p.stem, 0.0))))

        par = sorted((p for p in runnable if p.stem not in SERIAL_TESTS), key=lambda p: -_dur(p))
        ser = [p for p in runnable if p.stem in SERIAL_TESTS]
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futs = [pool.submit(run_one, p, _tmo(p)) for p in par]
            for f in as_completed(futs):
                r = f.result()
                results.append(r)
                _report(r)
        for path in ser:
            r = run_one(path, _tmo(path))
            results.append(r)
            _report(r)
        results.sort(key=lambda r: r["name"])
        try:
            _prev.update({r["name"]: r["secs"] for r in results if r["status"] in ("PASS", "FAIL")})
            _DURATIONS.parent.mkdir(parents=True, exist_ok=True)
            _DURATIONS.write_text(json.dumps(_prev, ensure_ascii=False, indent=0), encoding="utf-8")
        except OSError:
            pass

    counts = {k: sum(1 for r in results if r["status"] == k) for k in ("PASS", "FAIL", "TIMEOUT", "SKIP")}
    summary = (f"PASS {counts['PASS']} | FAIL {counts['FAIL']} | TIMEOUT {counts['TIMEOUT']} "
               f"| SKIP {counts['SKIP']} | toplam {len(results)}")
    print("\n" + summary)

    if args.save:
        out = Path(args.save)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Test Baseline",
            "",
            f"Tarih: {datetime.now():%Y-%m-%d %H:%M}  ",
            f"Sunucu: {'açık' if live else 'kapalı'}  ",
            f"Özet: {summary}",
            "",
            "| Test | Durum | Süre (sn) |",
            "|---|---|---|",
        ]
        lines += [f"| {r['name']} | {r['status']} | {r['secs']} |" for r in results]
        bad = [r for r in results if r["status"] in ("FAIL", "TIMEOUT")]
        if bad:
            lines += ["", "## Başarısız / zaman aşımı çıktıları", ""]
            for r in bad:
                lines += [f"### {r['name']}", "", "```", r["tail"], "```", ""]
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Kaydedildi: {out}")

    return 0 if counts["FAIL"] == 0 and counts["TIMEOUT"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
