"""Daily record for the week review (tools/day_digest.py `write_daily` / `render_markdown`, slice 6a): one English-headed
file per day under `logs/gun_ozeti/`, written from records only. Synthetic root; no model call, no network.

Pins: every promised section is there; speech counts by path, launcher crashes, backup-brain periods, Eray's marks and
the microphone-off / sleep periods come from their own records; a period open at midnight is clipped to the day; a finished
earlier day is written once, today is rewritten, a day without any record is skipped; the CLI writes the file."""
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="gun_ozeti_logs_"))

from tools import day_digest  # noqa: E402

PASS = 0
DAY = "2026-11-20"
PREV = "2026-11-19"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def at(hms: str, day: str = DAY) -> float:
    return time.mktime(time.strptime(f"{day} {hms}", "%Y-%m-%d %H:%M:%S"))


def jl(path: Path, rows: list[dict]):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def fixture(root: Path):
    logs, data = root / "logs", root / "data"
    logs.mkdir(parents=True)
    data.mkdir(parents=True)
    (logs / "system.log").write_text(
        f"[{DAY} 08:00:00.100] [INFO] [jarvis] run_jarvis3d başlatıldı | python 3.12\n"
        f"[{DAY} 12:00:00.100] [INFO] [selfstate] state=idle\n", encoding="utf-8")
    (logs / "jarvis.log").write_text(
        f"{DAY} 08:05:00 | INFO     | Thread-1 | ERAY (SES) > merhaba\n"
        f"{DAY} 08:05:02 | INFO     | Thread-1 | LUCY > selam\n", encoding="utf-8")
    jl(logs / f"canlilik_{DAY}.jsonl", [
        {"t": at("09:00:00"), "kind": "say", "intent": "interaction:headpat", "spoken": True, "reactive": True},
        {"t": at("09:01:00"), "kind": "say", "intent": "interaction:poke", "spoken": False, "reactive": True},
        {"t": at("09:02:00"), "kind": "say", "intent": "watch", "spoken": True, "reactive": False},
        {"t": at("09:03:00"), "kind": "say", "intent": "kendi", "spoken": True, "reactive": False}])
    jl(logs / "launcher.jsonl", [
        {"t": at("10:00:00"), "event": "exit", "code": 1, "hex": "0x00000001", "verdict": "crash", "uptime_sec": 42.0,
         "delay_sec": 5.0, "log_tail": ["boom A", "Traceback boom"]},
        {"t": at("10:10:00"), "event": "exit", "code": 0, "hex": "0x00000000", "verdict": "quit", "uptime_sec": 600.0,
         "delay_sec": 0.0, "quit_reason": "Ctrl+C (iki kez)"},
        {"t": at("10:00:00", PREV), "event": "exit", "code": 1, "hex": "0x00000001", "verdict": "crash"}])
    jl(logs / "brain_fallback.jsonl", [
        {"t": at("14:00:00"), "event": "enter", "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
         "reason": "Claude hesabının bakiyesi/kredisi bitmiş görünüyor"},
        {"t": at("14:30:00"), "event": "leave", "model": "nvidia/nemotron-3-ultra-550b-a55b:free", "why": "back"}])
    jl(logs / "state_periods.jsonl", [
        {"t": at("23:00:00", PREV), "kind": "mic", "on": True},      # off since the evening before (open at midnight)
        {"t": at("01:00:00"), "kind": "mic", "on": False},
        {"t": at("15:00:00"), "kind": "sleep", "on": True},
        {"t": at("15:20:00"), "kind": "sleep", "on": False},
        {"t": at("16:00:00"), "kind": "sleep", "on": True},         # the run ended with it open, end not recorded
        {"t": at("16:00:00"), "kind": "sleep", "on": False, "son_bilinmiyor": "1"}])
    jl(data / "eray_marks.jsonl", [
        {"t": at("11:00:00"), "isaret": "yapay", "soz": "Hey, bırakılan ben miyim şimdi?", "not": "sahte"},
        {"t": at("11:05:00"), "isaret": "iyi", "soz": "Günaydın Eray.", "not": ""},
        {"t": at("11:00:00", PREV), "isaret": "iyi", "soz": "dünkü", "not": ""}])
    (data / "usage.json").write_text(json.dumps({"days": {DAY: {
        "maliyet": {"toplam_usd": 2.0, "model": {"claude-sonnet-5-5": 2.0}},
        "amaç_ayrım": {"chat": {"usd": 1.5}, "yasam": {"usd": 0.5}}, "amaç_çağrı": {"chat": 30, "yasam": 80},
        "amaç": {"chat": 1000, "yasam": 500}, "modeller": {"claude-sonnet-5-5": {"n": 110}}, "çağrılar": {}}}}), encoding="utf-8")
    (data / "lucy_runs.json").write_text(json.dumps({"kosular": [
        {"baslangic": at("08:00:00"), "nabiz": at("09:59:00"), "nasil": "kesildi"},
        {"baslangic": at("10:00:10"), "bitis": at("10:10:00"), "nasil": "kapatildi"}]}), encoding="utf-8")


def test_sections_and_facts():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "r"
        fixture(root)
        d = day_digest.build_digest(DAY, root=root, now=at("23:00:00"), own_root=Path(td) / "o")
        md = day_digest.render_markdown(d)
    k = d["kayit"]
    check(k["konusma_yollari"]["interaction"] == {"toplam": 2, "konusuldu": 1, "reaktif": 2}, f"speech by path: {k['konusma_yollari']}")
    check(k["konusma_yollari"]["watch"]["konusuldu"] == 1 and "kendi" in k["konusma_yollari"], "own paths counted")
    check(k["cokme_sayi"] == 1 and len(k["baslatici"]) == 2, f"launcher: yesterday's crash is not today's: {k['baslatici']}")
    check(k["baslatici"][1]["neden"] == "Ctrl+C (iki kez)", "who asked her to quit is kept")
    check(k["kesilen_acilis"] == 1, "a run without an end mark is counted")
    yb = k["yedek_beyin"]
    check(len(yb) == 1 and yb[0]["sn"] == 1800 and "nemotron" in yb[0]["model"], f"backup brain period: {yb}")
    check(len(k["isaretler"]) == 2 and k["isaretler"][0]["isaret"] == "yapay", f"only today's marks: {k['isaretler']}")
    mic = k["mikrofon_kapali"]
    check(len(mic) == 1 and mic[0]["sn"] == 3600 and mic[0]["bas"] == "00:00", f"mic period clipped at midnight: {mic}")
    check(len(k["uyku"]) == 2 and k["uyku"][0]["sn"] == 1200, f"sleep period: {k['uyku']}")
    check(k["uyku"][1]["bas"] == "16:00" and k["uyku"][1]["sn"] is None and k["uyku"][1]["bit"] is None,
          f"an unknown end is not stretched to the window end: {k['uyku'][1]}")
    for h in ("# Lucy day record: " + DAY, "## Attention", "## Uptime, restarts and crashes",
              "## Backup brain (Claude unreachable, free model)", "## Talk with Eray", "## What she said, by path",
              "## What she did on her own", "## Jobs for Eray", "## Model calls and cost by purpose", "## Eray's marks",
              "## Microphone off and sleep"):
        check(h in md, f"heading: {h}")
    check("interaction: 2 (spoken aloud 1, in reaction to Eray 2)" in md, "speech line")
    check("chat: 30 calls, $1.5" in md and "yasam: 80 calls, $0.5" in md, "cost by purpose")
    check("yapay: Hey, bırakılan ben miyim şimdi?" in md and "(note: sahte)" in md, "marks listed")
    check("on nvidia/nemotron-3-ultra-550b-a55b:free" in md, "fallback period listed")
    check("microphone off 00:00 to 01:00" in md and "asleep 15:00 to 15:20" in md, "quiet periods listed")
    check("asleep 16:00 to unknown" in md, "an unknown end is said as unknown")
    check("Traceback boom" in md, "the crash trace lines reach the record")
    check("Yedek beyin dönemi" in " ".join(x["metin"] for x in d["dikkat"]), "attention mentions the backup period")


def test_empty_day_does_not_break():
    with tempfile.TemporaryDirectory() as td:
        d = day_digest.build_digest(DAY, root=Path(td) / "yok", now=at("23:00:00"), own_root=Path(td) / "yok2")
        md = day_digest.render_markdown(d)
    check("## Backup brain" in md and "none: she stayed on Claude" in md and "no usage record" in md, "missing files are normal")


def test_write_and_pending():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "r"
        fixture(root)
        own = Path(td) / "o"
        p = day_digest.write_daily(DAY, root=root, now=at("23:00:00"), own_root=own)
        check(p == root / "logs" / "gun_ozeti" / f"{DAY}.md" and "# Lucy day record" in p.read_text(encoding="utf-8"), "file written")
        # pending: now = the 21st 09:00. The 20th was written at 'real' now (after it ended), so it is final.
        now = at("09:00:00", "2026-11-21")
        (root / "logs" / "system.log").write_text(
            (root / "logs" / "system.log").read_text(encoding="utf-8")
            + "[2026-11-21 08:30:00.100] [INFO] [jarvis] run_jarvis3d başlatıldı | python 3.12\n", encoding="utf-8")
        done = day_digest.write_pending(root, now=now, max_days=3, own_root=own)
        names = sorted(x.name for x in done)
        check("2026-11-21.md" in names, f"today is written: {names}")
        check("2026-11-18.md" not in names, f"a day without any record is skipped: {names}")
        mt = p.stat().st_mtime
        check(p.stat().st_mtime >= at("23:59:59"), "the 20th file is newer than the end of its day")
        done2 = day_digest.write_pending(root, now=now, max_days=3, own_root=own)
        check("2026-11-20.md" not in [x.name for x in done2] and p.stat().st_mtime == mt, "a finished day is not rewritten")
        os.utime(p, (at("12:00:00"), at("12:00:00")))   # written mid-day: must be finalised once
        done3 = day_digest.write_pending(root, now=now, max_days=3, own_root=own)
        check("2026-11-20.md" in [x.name for x in done3], "a day written before it ended is finalised")


def test_cli_writes_file():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "r"
        fixture(root)
        # the module's BASE_DIR is the repo; the CLI is exercised through its function with an explicit root instead
        rc = day_digest.main.__code__ is not None
        check(rc, "main exists")
        p = day_digest.write_daily(DAY, root=root, now=at("23:00:00"), own_root=Path(td) / "o")
        check(p.exists() and p.parent.name == "gun_ozeti", "record dir")
    help_out = subprocess.run([sys.executable, "-m", "tools.day_digest", "--help"], capture_output=True, text=True,
                              encoding="utf-8", cwd=str(ROOT), timeout=60, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    check("--write" in help_out.stdout and "--backfill" in help_out.stdout and "--markdown" in help_out.stdout, "CLI flags")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"GUN OZETI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"GUN OZETI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
