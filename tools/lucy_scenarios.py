"""Lucy canlı senaryo paketi (geliştirici aracı): beden + söz-eylem tutarlılığı, video ile.

Kullanım:
  python tools/lucy_scenarios.py run [--out DIR] [--only NAME] [--review | --no-review]
  python tools/lucy_scenarios.py review DIR [--l0 DIR0]     # Gemini review OUTSIDE the desktop lock -> verdict.json
Lucy çalışmıyorsa `lucy_drive start --dev` ile açar (ve bitince kapatır); çalışıyorsa --dev ile açıldığını varsayar
(`/api/debug/act` 404 verirse hata). Senaryolar: cross_monitor_dev, ask_move_natural, ask_move_serious, idle_life, cross_rl, cross_lr, walk_stop,
sit_window, idle_talk, look_at4, watch_turn (C5 body harness).
Çıktı: DIR/report.md (+ DIR/<senaryo>.mp4/.json/.txt). Hiçbir adım sonsuza beklemez.
"""
import argparse
import glob
import json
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


# ---------- C5 body harness: harness-owned targets, rubrics, new scenarios ----------
HARNESS_WIN_SCRIPT = (
    "import sys,tkinter as tk\n"
    "t,w,h,x,y,bg=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5]),sys.argv[6]\n"
    "r=tk.Tk();r.title(t);r.geometry(f'{w}x{h}+{x}+{y}');r.configure(bg=bg)\n"
    "tk.Label(r,text=t,bg=bg,fg='white',font=('Segoe UI',20)).pack(expand=True)\n"
    "r.attributes('-topmost',True);r.mainloop()\n")


class HarnessWindow:
    """A fixed-title/size/position window the harness owns (ledge or video target); always closed in `finally`.
    No Notepad: it restores Eray's tabs into the clip."""

    def __init__(self, title: str, w: int, h: int, x: int, y: int, bg: str = "#202830"):
        self.title = title
        self.rect = (x, y, w, h)
        self.proc = subprocess.Popen([sys.executable, "-c", HARNESS_WIN_SCRIPT, title, str(w), str(h), str(x), str(y), bg])

    def __enter__(self):
        time.sleep(1.5)
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def primary_origin(st: dict) -> dict:
    """The monitor Lucy stands on (fallback: first / a default) - harness windows go there."""
    mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
    i = monitor_index(st)
    if i is not None and mons:
        return mons[i]
    return mons[0] if mons else {"x": 0, "y": 0, "w": 1920, "h": 1040}


RUBRICS = {
    "cross": ["Lucy walks across the monitor edge continuously, without teleporting or a visible jump cut.",
              "Her feet do not slide on the ground while she walks (no skating).",
              "Her body does not pop or snap between poses (no sudden spine/head/arm jumps).",
              "Her arms stay out of her skirt while walking.",
              "The crossing looks physical (a step/hop/climb over the edge), not an instant relocation."],
    "walk_stop": ["She decelerates and stops with a natural settle, not an abrupt freeze.",
                  "Her feet do not slide when she starts or stops.",
                  "No pop or snap between walking and standing."],
    "sit_window": ["She reaches the window without a teleport.",
                   "She sits on the window edge/top with her body resting on it (no floating, no clipping through).",
                   "Her sitting pose looks relaxed, hands not inside the skirt."],
    "idle_talk": ["She breathes visibly while idle (chest moves slowly).",
                  "Her hands make small natural gestures while speaking and stay out of the skirt.",
                  "Her head does not tilt unnaturally far back."],
    "look_at4": ["Her head and eyes follow the cursor at each of the four points.",
                 "The gaze change is smooth, not a snap.",
                 "Her chin does not point up unnaturally."],
    "watch_turn": ["She turns toward the video window and looks at it.",
                   "The turn is smooth, her body does not pop.",
                   "She does not stand in front of the video blocking it."],
}
RUBRIC_OF = {"cross_rl": "cross", "cross_lr": "cross", "cross_monitor_dev": "cross", "walk_stop": "walk_stop",
             "sit_window": "sit_window", "idle_talk": "idle_talk", "look_at4": "look_at4", "watch_turn": "watch_turn"}


def rubric_prompt(scenario: str) -> str:
    items = RUBRICS[RUBRIC_OF.get(scenario, "cross")]
    qs = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(items))
    return ("You are an animator reviewing a clip of a 3D desktop character. Answer EVERY numbered question with "
            "exactly `N. YES` or `N. NO` followed by one short reason.\n" + qs)


VERDICT_RE = re.compile(r"^\s*\**\s*(?:Q\s*)?(\d+)\s*[.):\-]*\s*\**\s*(YES|NO)\b", re.I | re.M)


def parse_verdict(text: str) -> dict:
    """{item number: True(YES)/False(NO)}; the first answer per item wins; anything else is ignored."""
    out: dict = {}
    for m in VERDICT_RE.finditer(text or ""):
        out.setdefault(int(m.group(1)), m.group(2).upper() == "YES")
    return out


def calibrate(verdict: dict, l0: dict | None) -> dict:
    """An item counts as a pass only if it said YES here AND NO on the L0 baseline clip (the rubric can see the
    flaw). No L0 entry or an L0 YES = `uncalibrated` (neither pass nor fail)."""
    res = {}
    for k, yes in verdict.items():
        if l0 is None or k not in l0 or l0[k]:
            res[k] = "uncalibrated"
        else:
            res[k] = "pass" if yes else "fail"
    return res


def _cross(out: str, a, tag: str, start_idx_fn, runs_natural: int = 3, runs_dev: int = 3) -> dict:
    st = state()
    mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
    if len(mons) < 2 or monitor_index(st) is None:
        return {"status": "SKIP", "notes": ["need >=2 monitors and a readable window position"]}
    src, dst = start_idx_fn(len(mons))
    notes, analyses, fails, clip0 = [], [], 0, None
    for kind, n in (("natural", runs_natural), ("dev", runs_dev)):
        for i in range(n):
            drive.act("walk_to", {"monitor": src, "x": int(mons[src]["x"] + mons[src]["w"] / 2)})
            ok0, _, _ = wait_monitor(src, 20)
            time.sleep(1.0)
            if kind == "dev":
                drive.act("body_state", {"fatigue": (0.9, 0.1, 0.5)[i % 3], "arousal": (0.2, 0.9, 0.5)[i % 3],
                                         "caution": (0.5, 0.2, 0.9)[i % 3], "ttl": 60})
            off = drive._size()
            name = f"{tag}_{kind}{i + 1}"
            clip = Clip(out, name, 24)
            time.sleep(2)
            if kind == "natural":
                side_word = "sol" if dst < src else "sağ"
                drive._http("/api/command", {"text": f"{side_word} ekrana geçer misin"})
            else:
                drive.act("walk_to", {"monitor": dst, "x": int(mons[dst]["x"] + mons[dst]["w"] / 2)})
            ok, dt, _ = wait_monitor(dst, 18)
            an = clip.finish()
            clip0 = clip0 or clip.mp4
            tp = teleports(an)
            if (kind == "dev" and not ok) or (tp or 0) > 0:
                fails += 1
            notes.append(f"{name}: start_ok={ok0} reached={ok} {dt:.1f}s teleports={tp} log_from={off}")
            analyses.append(f"[{name}]\n{an}")
    drive.act("body_state", {"fatigue": 0.5, "arousal": 0.5, "caution": 0.5, "ttl": 1})
    return {"status": "FAIL" if fails else "PASS", "notes": notes, "analysis": "\n".join(analyses), "clip": clip0}


def cross_rl(out: str, a) -> dict:
    """Right-to-left crossing: 3 natural asks + 3 dev-state runs (fatigue/arousal/caution varied)."""
    return _cross(out, a, "cross_rl", lambda n: (n - 1, n - 2))


def cross_lr(out: str, a) -> dict:
    return _cross(out, a, "cross_lr", lambda n: (0, 1))


def walk_stop(out: str, a) -> dict:
    mon = primary_origin(state())
    x0 = int(mon["x"] + mon["w"] * 0.2)
    drive.act("walk_to", {"x": x0})
    time.sleep(6)
    clip = Clip(out, "walk_stop", 14)
    time.sleep(1.5)
    drive.act("walk_to", {"x": int(mon["x"] + mon["w"] * 0.8)})
    time.sleep(2.0)
    cur = (state().get("screen") or {}).get("x")
    r = drive.act("stop")   # a real mid-walk stop (brake), not a walk_to reversal (walk_to x is the centre)
    time.sleep(6)
    an = clip.finish()
    return {"status": "PASS" if r.get("ok") else "FAIL",
            "notes": [f"stop issued at screen x={cur} -> {r}", "clip: " + clip.mp4], "analysis": an,
            "clip": clip.mp4}


def sit_window(out: str, a) -> dict:
    """S1: a harness window on the OTHER monitor (her own if there is one), its top ~330 px above that floor (inside
    her up-jump reach): she walks, crosses, jumps up and sits. Each run starts from where the last one left her."""
    st = state()
    here = primary_origin(st)
    mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
    mon = next((m for m in mons if m["x"] != here["x"]), here)
    top = int(mon["y"] + mon["h"] - 330)
    with HarnessWindow("LucyHarnessLedge", 560, 300, int(mon["x"] + mon["w"] * 0.5), top):
        clip = Clip(out, "sit_window", 45)
        time.sleep(2)
        r = drive.act("gesture", {"name": "sit_on_window"})
        time.sleep(37)
        st2 = state()
        an = clip.finish()
    notes = [f"gesture sit_on_window -> {r}", f"posture={st2.get('posture')} pose={st2.get('pose')}",
             "target: harness window LucyHarnessLedge 640x360", "clip: " + clip.mp4]
    return {"status": "PASS" if r.get("ok") else "FAIL", "notes": notes, "analysis": an, "clip": clip.mp4}


def idle_talk(out: str, a) -> dict:
    clip = Clip(out, "idle_talk", 26)
    time.sleep(3)
    r = drive.act("say", {"text": "Bugün ekranda neler olduğuna bakıyordum, biraz da kendi kendime düşünüyordum."})
    time.sleep(21)
    an = clip.finish()
    return {"status": "PASS" if r.get("ok") else "FAIL", "notes": [f"say -> {r}", "clip: " + clip.mp4],
            "analysis": an, "clip": clip.mp4}


def look_at4(out: str, a) -> dict:
    """Backend gaze target (body/gaze.py via dev look_at, T1): 4 points around her on her monitor, then clear."""
    mon = primary_origin(state())   # Qt logical monitor geometry, the same space as look_at x,y
    pts = [(int(mon["x"] + mon["w"] * fx), int(mon["y"] + mon["h"] * fy)) for fx, fy in
           ((0.15, 0.2), (0.85, 0.2), (0.85, 0.8), (0.15, 0.8))]
    clip = Clip(out, "look_at4", 22)
    time.sleep(2)
    res = []
    for x, y in pts:
        res.append(drive.act("look_at", {"x": x, "y": y, "ttl": 30}))
        time.sleep(3.5)
    clr = drive.act("look_at", {"clear": True})
    time.sleep(3)
    an = clip.finish()
    ok = all(r.get("ok") for r in res) and clr.get("ok")
    return {"status": "PASS" if ok else "FAIL",
            "notes": [f"look_at targets (logical px): {pts} -> {[r.get('ok') for r in res]}",
                      f"clear -> {clr}", "clip: " + clip.mp4], "analysis": an, "clip": clip.mp4}


def watch_turn(out: str, a) -> dict:
    mon = primary_origin(state())
    x, y, w, h = int(mon["x"] + mon["w"] * 0.55), int(mon["y"] + 120), 800, 450
    with HarnessWindow("LucyHarnessVideo", w, h, x, y, bg="#101010"):
        clip = Clip(out, "watch_turn", 24)
        time.sleep(2)
        r = drive.act("watch_start", {"rect": [x, y, x + w, y + h], "fullscreen": False})
        time.sleep(16)
        st2 = state()
        an = clip.finish()
    media = "media_window" in json.dumps(st2.get("activity"), default=str)
    notes = [f"watch_start -> {r}", f"player detected as media_window: {media}", "clip: " + clip.mp4]
    return {"status": "PASS" if r.get("ok") else "FAIL", "notes": notes, "analysis": an, "clip": clip.mp4}


SCENARIOS.update({"cross_rl": cross_rl, "cross_lr": cross_lr, "walk_stop": walk_stop, "sit_window": sit_window,
                  "idle_talk": idle_talk, "look_at4": look_at4, "watch_turn": watch_turn})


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


def review(clip: str, scenario: str | None = None) -> str:
    focus = rubric_prompt(scenario) if scenario in RUBRIC_OF else REVIEW_FOCUS
    try:
        cmd = _find_agy_media()
        if not cmd:
            return "review skipped: agy-media not found (PATH, plugins dir, bash)"
        r = subprocess.run(cmd + [clip, focus, "-t", "flash", "--timeout", "0"], capture_output=True,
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
            if res.get("clip"):
                res["rubric"] = RUBRIC_OF.get(name)
            if res["status"] != "SKIP" and a.review and not a.no_review and res.get("clip"):
                res["review"] = review(res["clip"], name)
    finally:
        if started:
            drive.stop()
    with open(os.path.join(out, "results.json"), "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in r.items() if k in ("name", "status", "clip", "rubric", "notes")} for r in results],
                  f, ensure_ascii=False, indent=1)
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


def review_dir(a) -> int:
    """Run the rubric reviews on a finished run directory (no desktop needed) and write verdict.json."""
    with open(os.path.join(a.dir, "results.json"), encoding="utf-8") as f:
        results = json.load(f)
    l0 = {}
    if a.l0:
        with open(os.path.join(a.l0, "verdict.json"), encoding="utf-8") as f:
            l0 = {k: {int(i): v for i, v in d.get("answers", {}).items()} for k, d in json.load(f).items()}
    verdict = {}
    for r in results:
        if not r.get("clip") or r.get("rubric") is None:
            continue
        txt = review(r["clip"], r["name"])
        ans = parse_verdict(txt)
        verdict[r["name"]] = {"answers": ans, "calibrated": calibrate(ans, l0.get(r["name"]) if a.l0 else None),
                              "text": txt[-1500:]}
    with open(os.path.join(a.dir, "verdict.json"), "w", encoding="utf-8") as f:
        json.dump(verdict, f, ensure_ascii=False, indent=1)
    print("verdict:", os.path.join(a.dir, "verdict.json"))
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Lucy live scenario suite")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out")
    r.add_argument("--only")
    r.add_argument("--review", action="store_true")
    r.add_argument("--no-review", action="store_true", help="skip Gemini here; run `review DIR` outside the lock")
    rv = sub.add_parser("review")
    rv.add_argument("dir")
    rv.add_argument("--l0", help="L0 baseline run dir (its verdict.json calibrates the rubric)")
    args = p.parse_args()
    sys.exit(review_dir(args) if args.cmd == "review" else run(args))
