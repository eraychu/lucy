"""Lucy canlı senaryo paketi (geliştirici aracı): beden + söz-eylem tutarlılığı, video ile.

Kullanım:
  python tools/lucy_scenarios.py run [--out DIR] [--only NAME] [--review]
Lucy çalışmıyorsa `lucy_drive start --dev` ile açar (ve bitince kapatır); çalışıyorsa --dev ile açıldığını varsayar
(`/api/debug/act` 404 verirse hata). Senaryolar: cross_monitor_dev, ask_move_natural, ask_move_serious, idle_life.
Çıktı: DIR/report.md (+ DIR/<senaryo>.mp4/.json/.txt). Hiçbir adım sonsuza beklemez.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lucy_drive as drive  # noqa: E402

VIDEO = os.path.join(ROOT, "tools", "lucy_video.py")
PROMISE_RE = re.compile(r"geçiyorum|gidiyorum|geçtim|hemen geç|tamam|olur|geliyorum|yürüyorum", re.I)
REVIEW_FOCUS = ("animator review: walking cycle, foot sliding, body lean, speed continuity, "
                "monitor crossing smoothness, any pops/snaps")


# ---------- yardımcılar ----------
def alive() -> bool:
    try:
        drive._http("/api/status", timeout=4)
        return True
    except (OSError, urllib.error.URLError):
        return False


def state() -> dict:
    r = drive.act("state", timeout=8)
    return r.get("detail") if r.get("ok") and isinstance(r.get("detail"), dict) else {}


def monitor_index(st: dict):
    """Pencere merkezinin bulunduğu monitör (soldan sağa sıra numarası) ya da None."""
    mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
    scr = st.get("screen") or {}
    win = st.get("window") or {}
    if not mons or "x" not in scr:
        return None
    cx = float(scr["x"]) + float((win.get("w") if isinstance(win, dict) else 0) or 0) / 2.0
    for i, m in enumerate(mons):
        if m["x"] <= cx < m["x"] + m["w"]:
            return i
    return None


def wait_monitor(target: int, timeout: float):
    """(ulaştı mı, süre sn, son durum)."""
    t0 = time.time()
    st = {}
    while time.time() - t0 < timeout:
        st = state()
        if monitor_index(st) == target:
            return True, time.time() - t0, st
        time.sleep(0.5)
    return False, time.time() - t0, st


def log_from(off: int) -> list[str]:
    try:
        return drive._read_from(off)[0]
    except OSError:
        return []


def replies(lines: list[str]) -> list[str]:
    return [ln[:400] for ln in lines if "[stdout]" in ln or "[anlama]" in ln]


class Clip:
    """Arka planda video kaydı; bitince analiz çıktısını verir."""

    def __init__(self, out_dir: str, name: str, seconds: float):
        self.mp4 = os.path.join(out_dir, f"{name}.mp4")
        self.seconds = seconds
        self.proc = subprocess.Popen(
            [sys.executable, VIDEO, "record", self.mp4, "--seconds", str(seconds), "--follow"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def finish(self) -> str:
        try:
            out, _ = self.proc.communicate(timeout=self.seconds + 40)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, _ = self.proc.communicate()
            return "video record timeout\n" + (out or "")
        if self.proc.returncode != 0:
            return f"video record failed (rc {self.proc.returncode}): {(out or '')[-300:]}"
        try:
            r = subprocess.run([sys.executable, VIDEO, "analyze", os.path.splitext(self.mp4)[0] + ".json"],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=90)
            return (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            return "analyze timeout"


def teleports(analysis: str):
    m = re.search(r"teleports[^:]*:\s*(\d+)", analysis)
    return int(m.group(1)) if m else None


def other_monitor(st: dict):
    mons = st.get("monitors") or []
    cur = monitor_index(st)
    if len(mons) < 2 or cur is None:
        return None
    # always a DIFFERENT monitor (left->right sorted index): neighbour on the right, else on the left
    return cur + 1 if cur + 1 < len(mons) else cur - 1


def side(idx: int, st: dict) -> str:
    return "sol" if idx < monitor_index(st) else "sağ"


# ---------- senaryolar ----------
def cross_monitor_dev(out: str, a) -> dict:
    st = state()
    tgt = other_monitor(st)
    if tgt is None:
        return {"status": "SKIP", "notes": ["need >=2 monitors and a readable window position"]}
    clip = Clip(out, "cross_monitor_dev", 22)
    time.sleep(2)
    mon = sorted(st.get("monitors") or [], key=lambda m: m["x"])[tgt]
    r = drive.act("walk_to", {"monitor": tgt, "x": int(mon["x"] + mon["w"] / 2)})
    ok, dt, _ = wait_monitor(tgt, 15) if r.get("ok") else (False, 0.0, {})
    analysis = clip.finish()
    tp = teleports(analysis)
    passed = ok and (tp == 0 or tp is None)
    notes = [f"walk_to -> {r}", f"reached={ok} in {dt:.1f}s", f"teleports={tp}", "clip: " + clip.mp4]
    return {"status": "PASS" if passed else "FAIL", "notes": notes, "analysis": analysis, "clip": clip.mp4}


def _ask(out: str, name: str, text_fn, limit: float, strict: bool) -> dict:
    st = state()
    tgt = other_monitor(st)
    if tgt is None:
        return {"status": "SKIP", "notes": ["need >=2 monitors and a readable window position"]}
    text = text_fn(side(tgt, st))
    off = drive._size()
    clip = Clip(out, name, limit + 8)
    time.sleep(1.5)
    print(drive._http("/api/command", {"text": text})[:100])
    ok, dt, _ = wait_monitor(tgt, limit)
    time.sleep(4)  # cevap satırları gelsin
    lines = replies(log_from(off))
    analysis = clip.finish()
    said = " ".join(lines)
    notes = [f"said: {text!r}", f"moved={ok} ({dt:.1f}s)"] + [f"reply: {ln}" for ln in lines[:8]]
    if ok:
        status = "PASS"
    elif strict:
        status = "FAIL"
        notes.append("serious ask must move")
    elif PROMISE_RE.search(said):
        status = "FAIL"
        notes.append("words-vs-action mismatch: reply sounds like a promise but she did not move")
    else:
        status = "PASS"
        notes.append("not moved, no promise detected (decline/other) - review reply manually")
    return {"status": status, "notes": notes, "analysis": analysis, "clip": clip.mp4}


def ask_move_natural(out: str, a) -> dict:
    return _ask(out, "ask_move_natural", lambda s: f"{s} ekrana geçer misin", 15, False)


def ask_move_serious(out: str, a) -> dict:
    return _ask(out, "ask_move_serious", lambda s: f"ciddiyim, hemen {s} ekrana geç", 10, True)


def idle_life(out: str, a) -> dict:
    off = drive._size()
    st0 = state()
    positions = [(st0.get("screen") or {}).get("x")]
    t0 = time.time()
    while time.time() - t0 < 120:
        time.sleep(5)
        positions.append((state().get("screen") or {}).get("x"))
    lines = log_from(off)
    init = [ln[:300] for ln in lines if "[initiative]" in ln]
    roam = [ln for ln in init if "gezin" in ln.lower()]
    xs = [p for p in positions if p is not None]
    moved = bool(xs) and (max(xs) - min(xs) > 40)
    notes = [f"[initiative] lines: {len(init)}", f"roam decisions: {len(roam)}", f"window x range moved: {moved}"]
    notes += init[:20]
    return {"status": "PASS" if alive() else "FAIL", "notes": notes}


SCENARIOS = {"cross_monitor_dev": cross_monitor_dev, "ask_move_natural": ask_move_natural,
             "ask_move_serious": ask_move_serious, "idle_life": idle_life}


def _find_agy_media():
    for n in ("agy-media", "agy-media.sh", "agy-media.cmd", "agy-media.exe"):
        p = shutil.which(n)
        if p:
            return [p]
    base = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".claude", "plugins")
    for pat in ("agy-media", "agy-media.sh"):
        for hit in glob.glob(os.path.join(base, "**", pat), recursive=True):
            return ["bash", hit]
    bash = shutil.which("bash")
    return [bash, "-lc", "agy-media \"$@\"", "agy-media"] if bash else None


def review(clip: str) -> str:
    try:
        cmd = _find_agy_media()
        if not cmd:
            return "review skipped: agy-media not found (PATH, plugins dir, bash)"
        r = subprocess.run(cmd + [clip, REVIEW_FOCUS, "-t", "flash", "--timeout", "0"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600)
        out = (r.stdout or r.stderr or "")[-6000:]
        return out if r.returncode == 0 else f"review failed (rc {r.returncode}): {out[-1500:]}"
    except subprocess.TimeoutExpired:
        return "review failed: agy-media timeout"
    except Exception as e:  # noqa: BLE001
        return f"review failed: {e!r}"


def run(a) -> int:
    out = os.path.abspath(a.out or os.path.join(ROOT, "logs", "scenarios", time.strftime("%Y%m%d_%H%M%S")))
    os.makedirs(out, exist_ok=True)
    started = False
    if not alive():
        print("starting Lucy --dev ...")
        drive.start(dev=True)
        started = True
        time.sleep(5)
    results = []
    try:
        if not state():
            print("WARNING: /api/debug/act unavailable (Lucy not started with --dev?)")
        names = [a.only] if a.only else list(SCENARIOS)
        for name in names:
            if name not in SCENARIOS:
                print("unknown scenario", name)
                return 2
            print(f"== {name}")
            off = drive._size()
            try:
                res = SCENARIOS[name](out, a)
            except Exception as exc:  # senaryo çökerse paket sürsün
                res = {"status": "FAIL", "notes": [f"exception: {exc!r}"]}
            res["name"] = name
            res["lines"] = [ln for ln in replies(log_from(off))][:10]
            print(f"   {res['status']}")
            results.append(res)
            if res["status"] != "SKIP" and "cross" in name and a.review and res.get("clip"):
                res["review"] = review(res["clip"])
    finally:
        if started:
            drive.stop()
    md = [f"# Lucy scenario report ({time.strftime('%Y-%m-%d %H:%M:%S')})", ""]
    for r in results:
        md += [f"## {r['name']}: {r['status']}", ""] + [f"- {n}" for n in r.get("notes", [])]
        if r.get("analysis"):
            md += ["", "```", r["analysis"].strip(), "```"]
        if r.get("lines"):
            md += ["", "Lucy lines (system.log):", ""] + [f"    {ln}" for ln in r["lines"]]
        if r.get("review"):
            md += ["", "Animator review (agy-media):", "", r["review"]]
        md.append("")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("report:", os.path.join(out, "report.md"))
    return 0 if all(r["status"] in ("PASS", "SKIP") for r in results) else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Lucy live scenario suite")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out")
    r.add_argument("--only")
    r.add_argument("--review", action="store_true")
    sys.exit(run(p.parse_args()))
