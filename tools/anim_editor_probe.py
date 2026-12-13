#!/usr/bin/env python
"""Headless end-to-end probe of the animation editor page (`frontend/anim.html`, js/anim_editor.js + js/anim/*).

Starts `tools/anim_editor_mock.py` on a free port (own-moves HTTP contract on top of the real `core.mind.move_clip` /
`own_moves`, private data root; never 8765, never Lucy), drives the page with Playwright and checks: load, library, play,
scrub, bone pick, slider -> key -> /validate -> preview change, limit note, undo, mirror (numeric + geometric), save draft,
keep, delete, restore, JSON import (+ a limit violation), `.vrma` import (round trip against the fixture), the offline /
404 / 500 banners, hidden-tab pause and zero console errors. Screenshots go to --out-dir. Exit code 0 only when all pass.

    python tools/anim_editor_probe.py --out-dir <dir> [--swiftshader] [--port N]
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures" / "moves"

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    CHECKS.append((name, bool(ok), detail))
    print(f"  [{'ok' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)
    return bool(ok)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "null")


# ------------------------------------------------------------------------------ a tiny .vrma writer (for the import test)
def write_vrma(path: Path, compiled: dict) -> None:
    """A minimal VRMC_vrm_animation glb: identity rest rotations (so node rotation = normalized rotation), one
    rotation channel per bone of the compiled fixture (absolute quaternions, 30 fps)."""
    bones = sorted(compiled["bones"])
    n = len(compiled["bones"][bones[0]]) // 4
    times = [i / compiled["fps"] for i in range(n)]
    nodes = [{"name": "hips", "translation": [0, 0.9, 0], "children": list(range(1, len(bones) + 1))}]
    for b in bones:
        nodes.append({"name": b})
    # `hips` is node 0; if the clip also animates hips its own channel targets node 0 (keep it simple: skip a duplicate node)
    blob = bytearray()
    views, accs, samplers, channels = [], [], [], []

    def add(data: list[float], count: int, typ: str, with_minmax=False):
        off = len(blob)
        blob.extend(struct.pack(f"<{len(data)}f", *data))
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data) * 4})
        a = {"bufferView": len(views) - 1, "componentType": 5126, "count": count, "type": typ}
        if with_minmax:
            a["min"], a["max"] = [min(data)], [max(data)]
        accs.append(a)
        return len(accs) - 1

    t_acc = add(times, n, "SCALAR", True)
    for i, b in enumerate(bones):
        q = compiled["bones"][b]
        o_acc = add(q, n, "VEC4")
        samplers.append({"input": t_acc, "output": o_acc, "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": i + 1, "path": "rotation"}})
    while len(blob) % 4:
        blob.append(0)
    human = {b: {"node": i + 1} for i, b in enumerate(bones)}
    human["hips"] = {"node": 0}
    gltf = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes,
        "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accs,
        "animations": [{"channels": channels, "samplers": samplers}],
        "extensionsUsed": ["VRMC_vrm_animation"],
        "extensions": {"VRMC_vrm_animation": {"specVersion": "1.0", "humanoid": {"humanBones": human}}},
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
                     + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def quat_angle_deg(a, b) -> float:
    d = abs(sum(x * y for x, y in zip(a, b)))
    return 2 * math.degrees(math.acos(min(1.0, d)))


# ------------------------------------------------------------------------------ the run
REAL = False                                  # --real-router: the page runs against core.api_own_moves, not the mock routes


def run(args) -> int:
    global REAL
    REAL = args.real_router
    from playwright.sync_api import sync_playwright

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    port = args.port or free_port()
    if port == 8765:
        print("port 8765 is Lucy's", file=sys.stderr)
        return 2
    data_root = Path(tempfile.mkdtemp(prefix="anim_probe_"))
    log = open(out / "mock.log", "w", encoding="utf-8")
    mock = subprocess.Popen([sys.executable, str(ROOT / "tools" / "anim_editor_mock.py"), "--port", str(port), "--data-root", str(data_root)]
                            + (["--real-router"] if args.real_router else []),
                            stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(base + "/anim", timeout=1).read()
                break
            except OSError:
                if mock.poll() is not None:
                    print("mock server died; see", out / "mock.log", file=sys.stderr)
                    return 2
                time.sleep(0.25)
        else:
            print("mock server did not start", file=sys.stderr)
            return 2
        with sync_playwright() as p:
            flags = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding"]
            flags += ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] if args.swiftshader else \
                ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
            browser = p.chromium.launch(headless=True, args=flags)
            try:
                steps(browser, base, out, data_root)
            finally:
                browser.close()
    finally:
        mock.terminate()
        try:
            mock.wait(timeout=8)
        except subprocess.TimeoutExpired:
            mock.kill()
        log.close()
    bad = [c for c in CHECKS if not c[1]]
    print(f"anim_editor_probe: {'OK' if not bad else 'FAIL'}  ({len(CHECKS) - len(bad)}/{len(CHECKS)} checks; shots in {out})")
    return 0 if not bad else 1


def steps(browser, base: str, out: Path, data_root: Path) -> None:
    ctx = browser.new_context(viewport={"width": 1440, "height": 860}, accept_downloads=True)
    page = ctx.new_page()
    errors: list[str] = []
    phase = {"quiet": False}
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)[:300]))
    console_log: list[str] = []
    page.on("console", lambda m: console_log.append(f"{m.type}: {m.text[:900]}"))
    page.on("console", lambda m: m.type == "error" and not phase["quiet"] and errors.append("console: " + m.text[:300]))
    validates: list[str] = []
    page.on("response", lambda r: r.status >= 400 and not phase["quiet"] and "/api/" in r.url
            and print(f"  [note] HTTP {r.status} {r.request.method} {r.url.split('/api/', 1)[1]}"))
    page.on("request", lambda r: r.url.endswith("/api/own-moves/validate") and validates.append(r.url))

    def shot(name: str):
        page.screenshot(path=str(out / f"{name}.png"))

    def js(expr: str, arg=None):
        return page.evaluate(expr, arg) if arg is not None else page.evaluate(expr)

    def settle(ms=900):
        """Wait until the validator round trip is over (chip no longer 'doğrulanıyor')."""
        page.wait_for_timeout(250)
        page.wait_for_function("() => window.__anim && window.__anim.S.vstate !== 'wait'", timeout=15000)
        page.wait_for_timeout(ms)

    def load():
        page.goto(base + "/anim")
        try:
            page.wait_for_function("() => window.__animReady === true", timeout=60000)
        except Exception:
            print("page never became ready; console:", *console_log[-25:], "errors:", *errors, sep="\n  ")
            shot("load_failed")
            raise
        page.wait_for_timeout(500)

    # ---- 1. empty store
    print("1. empty store")
    load()
    check("page boots, model loaded", js("() => window.__anim.viewport.vrm !== null"))
    check("empty library message", "Henüz kendi hareketin yok" in page.inner_text("#libList") or "Pak klipleri" in page.inner_text("#libList"))
    check("no banner with a healthy server", page.locator("#banner").is_hidden())
    check("pak clips listed (87)", js("() => window.__anim.S.pakKeys.length") == 87, str(js("() => window.__anim.S.pakKeys.length")))
    shot("01_empty")

    # ---- 2. seed the store with the three fixtures (kept) and reload
    print("2. library with fixtures")
    for fx in ("own_test_wave", "own_test_bow", "own_test_nod_shrug"):
        clip = json.loads((FIX / f"{fx}.json").read_text(encoding="utf-8"))
        # the real router never lets an HTTP body claim "lucy": its fixtures are seeded through a test-only route instead
        st, res = http("POST", base + ("/__mock/seed_lucy" if REAL else "/api/own-moves"), {**clip, "keep": True})
        check(f"seed {fx}", st == 200 and res.get("ok") and res.get("kept"), str(res)[:120])
    load()
    page.wait_for_function("() => window.__anim.S.rows.length === 3", timeout=10000)
    txt = page.inner_text("#libList")
    check("library lists 3 kept moves with author badge", "Test selamı" in txt and txt.lower().count("saklı") >= 3 and "lucy" in txt)
    page.fill("#search", "selam")
    check("search filters the library", page.locator("#libList .it[data-id^='own_']").count() >= 1 and "own_test_bow" not in page.inner_html("#libList"))
    page.fill("#search", "")
    shot("02_library")

    # ---- 3. open a fixture, play, scrub
    print("3. open + play + scrub")
    page.click("#libList .it[data-id='own_test_wave']")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_test_wave'", timeout=10000)
    settle()
    check("validator says valid", "geçerli" in page.inner_text("#statusChip"), page.inner_text("#statusChip"))
    check("dope sheet rows (3 bones + expression)", page.locator(".drow").count() == 4, str(page.locator(".drow").count()))
    check("preview built from compiled", js("() => window.__anim.viewport.hasClip") is True)
    q0 = js("() => window.__anim.viewport.boneQuat('rightUpperArm')")
    page.click("#bPlayPause")
    page.wait_for_timeout(700)
    t_play = js("() => window.__anim.S.time")
    check("play advances time", t_play > 0.2, f"t={t_play:.2f}")
    page.click("#bPlayPause")
    js("() => window.__anim.seek(1.0)")
    page.wait_for_timeout(200)
    q1 = js("() => window.__anim.viewport.boneQuat('rightUpperArm')")
    check("scrub poses the arm (quaternion changed > 20 deg)", quat_angle_deg(q0, q1) > 20, f"{quat_angle_deg(q0, q1):.1f} deg")
    shot("03_wave_scrubbed")

    # ---- 4. bone pick, slider -> key -> validate -> preview
    print("4. pick + slider")
    pos = js("() => window.__anim.viewport.boneScreen('rightHand')")
    page.mouse.click(pos[0], pos[1])
    page.wait_for_timeout(300)
    sel = js("() => window.__anim.S.sel.bone")
    check("clicking the body picks a right-arm bone", sel in ("rightHand", "rightLowerArm", "rightUpperArm", "rightShoulder"), str(sel))
    page.click("button[data-bone='rightUpperArm']")
    check("bone list selects rightUpperArm", js("() => window.__anim.S.sel.bone") == "rightUpperArm")
    hint = page.inner_text(".ax")
    check("axis hints in Turkish from the pose guide", "kol yana açılır" in hint, hint[:100].replace("\n", " "))
    n_keys0 = js("() => window.__anim.S.clip.tracks.bones.rightUpperArm.length")
    v0 = len(validates)
    q_before = js("() => window.__anim.viewport.boneQuat('rightUpperArm')")
    js("""() => { const r = document.querySelector('input[type=range][data-ax=z]'); r.value = '-55';
                 r.dispatchEvent(new Event('input', {bubbles: true})); }""")
    settle()
    n_keys1 = js("() => window.__anim.S.clip.tracks.bones.rightUpperArm.length")
    check("slider wrote a key at the scrub time", n_keys1 == n_keys0 + 1 and js("() => window.__anim.S.clip.tracks.bones.rightUpperArm.some(k => Math.abs(k.t - 1.0) < 0.011 && k.euler_deg[2] === -55)"))
    check("edit went through /validate", len(validates) > v0, f"{len(validates) - v0} calls")
    q_after = js("() => window.__anim.viewport.boneQuat('rightUpperArm')")
    check("preview changed after the slider", quat_angle_deg(q_before, q_after) > 5, f"{quat_angle_deg(q_before, q_after):.1f} deg")
    check("a tick appears on the dope sheet", page.locator(".drow.sel .tick").count() == n_keys1)
    shot("04_slider_key")

    # ---- 5. a limit: Turkish note, click to jump
    print("5. limit note")
    page.click("#tabs button[data-tab=bone]")
    page.click("button[data-bone='head']")
    nh0 = js("() => window.__anim.S.clip.tracks.bones.head.length")
    js("""() => { const r = document.querySelector('input[type=number][data-ax=z]'); r.value = '70';
                 r.dispatchEvent(new Event('change', {bubbles: true})); }""")
    settle()
    page.click("#tabs button[data-tab=checks]")
    msgs = page.inner_text("[data-pane=checks]")
    check("limit gives a Turkish note", ("doğal aralığ" in msgs) and ("baş (head)" in msgs), msgs[:160].replace("\n", " "))
    check("clipped note counted on the Kontrol tab", page.locator("#checksCnt").is_visible())
    js("() => window.__anim.selectBone('rightUpperArm')")
    page.click("#tabs button[data-tab=checks]")
    page.click("[data-pane=checks] .msg >> nth=0")
    check("clicking a note jumps to its bone", js("() => window.__anim.S.sel.bone") == "head")
    shot("05_limit_note")
    page.click("#bUndo")
    settle()
    check("undo removes the over-limit key", js("() => window.__anim.S.clip.tracks.bones.head.length") == nh0)
    page.click("#bRedo")
    settle()
    check("redo brings it back", js("() => window.__anim.S.clip.tracks.bones.head.length") == nh0 + 1)
    page.keyboard.press("Control+z")
    settle()
    check("Ctrl+Z works too", js("() => window.__anim.S.clip.tracks.bones.head.length") == nh0)
    page.click("#bUndo")           # back to the clip before the rightUpperArm slider key
    settle()
    check("second undo removes the slider key", js("() => window.__anim.S.clip.tracks.bones.rightUpperArm.length") == n_keys0)

    # ---- 6. mirror
    print("6. mirror")
    js("() => window.__anim.seek(1.0)")
    settle()
    hand_r = js("() => window.__anim.viewport.boneWorld('rightHand')")
    page.click("#tabs button[data-tab=tools]")
    page.click("text=Tüm hareketi aynala")
    settle()
    cl = js("() => window.__anim.S.clip.tracks.bones")
    check("mirror swapped right <-> left bone names", "leftUpperArm" in cl and "rightUpperArm" not in cl, str(list(cl)))
    k_l = cl["leftUpperArm"][1]["euler_deg"]
    check("mirror negates y and z, keeps x", k_l == [0, -40, 90], str(k_l))
    check("mirrored clip still valid", "geçerli" in page.inner_text("#statusChip"), page.inner_text("#statusChip"))
    js("() => window.__anim.seek(1.0)")
    page.wait_for_timeout(250)
    hand_l = js("() => window.__anim.viewport.boneWorld('leftHand')")
    dx, dy, dz = -hand_r[0] - hand_l[0], hand_r[1] - hand_l[1], hand_r[2] - hand_l[2]
    check("geometry: left hand mirrors the old right hand (x flipped, y/z equal)", abs(dx) < 0.12 and abs(dy) < 0.12 and abs(dz) < 0.12,
          f"R={[round(v, 2) for v in hand_r]} L={[round(v, 2) for v in hand_l]}")
    shot("06_mirrored")
    page.click("#bUndo")
    settle()
    check("undo of the mirror", "rightUpperArm" in js("() => window.__anim.S.clip.tracks.bones"))
    page.wait_for_timeout(100)
    page.locator('#dope').screenshot(path=str(out / '06b_dope_after_mirror_undo.png'))

    # ---- 7. unsaved guard, duplicate, draft, keep, delete, restore
    print("7. guard, duplicate, draft, keep, delete, restore")
    js("() => window.__anim.seek(1.2)")
    page.click("#tabs button[data-tab=bone]")
    page.click("button[data-bone='head']")
    js("""() => { const r = document.querySelector('input[type=range][data-ax=z]'); r.value = '12';
                 r.dispatchEvent(new Event('input', {bubbles: true})); }""")
    settle()
    check("unsaved edit shows the dirty dot", page.locator("#dirtyDot").is_visible())
    page.click("#libList .it[data-id='own_test_bow']")
    page.wait_for_selector("#modal .card")
    check("unsaved-changes guard asks before leaving", "Kaydedilmemiş" in page.inner_text("#modal"))
    shot("07a_unsaved_guard")
    page.click("#modal button[data-id=cancel]")
    check("cancel keeps the clip open", js("() => window.__anim.S.clip.id") == "own_test_wave" and page.locator("#modal").is_hidden())
    page.click("#bDup")
    page.wait_for_selector("#modal input")
    page.fill("#modal input", "Bad Id")
    page.click("#modalOk")
    check("bad id is refused with a Turkish reason", "own_" in page.inner_text("#modal .em"), page.inner_text("#modal .em")[:80])
    page.fill("#modal input", "own_probe_copy")
    page.click("#modalOk")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_probe_copy'", timeout=10000)
    settle()
    check("duplicate opens an unsaved copy (author eray)", js("() => window.__anim.S.clip.author") == "eray" and page.locator("#dirtyDot").is_visible())
    page.click("#bDraft")
    page.wait_for_function("() => window.__anim.S.rows.some(r => r.id === 'own_probe_copy')", timeout=10000)
    row = js("() => window.__anim.S.rows.find(r => r.id === 'own_probe_copy')")
    check("draft saved on the server, not kept", row and row["kept"] is False, str(row)[:100])
    check("toast says it is not in her pool", "DEĞİL" in page.inner_text("#toasts"))
    check("dirty dot cleared after save", page.locator("#dirtyDot").is_hidden())
    page.click("#bKeep")
    page.wait_for_selector("#modal .card")
    check("keep confirmation says it enters her pool", "havuz" in page.inner_text("#modal"))
    shot("07b_keep_confirm")
    page.click("#modal button[data-id=yes]")
    page.wait_for_function("() => window.__anim.S.rows.some(r => r.id === 'own_probe_copy' && r.kept)", timeout=10000)
    check("kept: now in her pool", "havuzunda görüyor" in page.inner_text("#toasts"))
    page.click("#bDel")
    page.wait_for_selector("#modal .card")
    check("delete says it is restorable", "geri" in page.inner_text("#modal").lower())
    page.click("#modal button[data-id=yes]")
    page.wait_for_function("() => !window.__anim.S.rows.some(r => r.id === 'own_probe_copy')", timeout=10000)
    page.wait_for_function("() => window.__anim.S.trashRows.some(r => r.id === 'own_probe_copy')", timeout=10000)
    check("deleted -> editor closed, item in the trash list", js("() => window.__anim.S.clip") is None)
    page.click("#chips button[data-chip=trash]")
    shot("07c_trash")
    page.click("#libList .it[data-id='own_probe_copy'] button:has-text('Geri getir')")
    page.wait_for_function("() => window.__anim.S.rows.some(r => r.id === 'own_probe_copy' && r.kept)", timeout=10000)
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_probe_copy'", timeout=10000)
    check("restore brings it back and opens it", True)
    page.click("#chips button[data-chip=all]")

    # ---- 8. JSON import (valid, then a limit violation) + local draft for a clip with errors
    print("8. JSON import")
    good = json.loads((FIX / "own_test_bow.json").read_text(encoding="utf-8"))
    good["id"] = "own_probe_imp"
    gp = out / "import_good.json"
    gp.write_text(json.dumps(good), encoding="utf-8")
    page.click("#tabs button[data-tab=tools]")
    page.set_input_files("#fileJson", str(gp))
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_probe_imp'", timeout=10000)
    settle()
    check("imported JSON is author 'import' and validated", js("() => window.__anim.S.clip.author") == "import" and "geçerli" in page.inner_text("#statusChip"),
          page.inner_text("#statusChip"))
    bad = json.loads((FIX / "own_test_wave.json").read_text(encoding="utf-8"))
    bad["id"] = "own_probe_bad"
    bad["tracks"]["bones"]["head"][1] = {"t": 0.6, "euler_deg": [0, 0, 70], "ease": "smooth"}   # tilt far beyond the natural range
    bp = out / "import_bad.json"
    bp.write_text(json.dumps(bad), encoding="utf-8")
    page.set_input_files("#fileJson", str(bp))        # the good import is an unsaved clip: the guard asks first
    page.wait_for_selector("#modal .card")
    page.click("#modal button[data-id=drop]")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_probe_bad'", timeout=10000)
    settle()
    page.click("#tabs button[data-tab=checks]")
    txt = page.inner_text("[data-pane=checks]")
    check("limit violation in an import is REJECTED with the reason", "reddedildi" in txt and "doğal aralığın" in txt and "baş" in txt, txt[:190].replace("\n", " "))
    check("rejected import cannot be kept", page.locator("#bKeep").is_disabled())
    shot("08_import_rejected")
    phase["quiet"] = True                     # the real router answers a rejected clip with 400 (the mock with 200 ok:false)
    page.click("#bDraft")
    page.wait_for_function("() => localStorage.getItem('lucy_anim_local_drafts') && localStorage.getItem('lucy_anim_local_drafts').includes('own_probe_bad')", timeout=10000)
    phase["quiet"] = False
    check("a clip with errors is saved as a LOCAL draft", "yerel" in page.inner_text("#toasts").lower())
    page.click("#chips button[data-chip=draft]")
    check("local draft listed", page.locator("#libList .it[data-id='own_probe_bad']").count() == 1)
    page.click("#chips button[data-chip=all]")

    # ---- 9. .vrma import: round trip against the fixture's compiled form
    print("9. .vrma import")
    compiled = json.loads((FIX / "own_test_wave.compiled.json").read_text(encoding="utf-8"))
    vp = out / "wave_probe.vrma"
    write_vrma(vp, compiled)
    page.set_input_files("#fileVrma", str(vp))
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id.startsWith('own_imp_wave')", timeout=20000)
    settle()
    c = js("() => window.__anim.S.clip")
    check(".vrma imported as author import with deltas for the 3 bones", c["author"] == "import" and set(c["tracks"]["bones"]) == {"rightUpperArm", "rightLowerArm", "head"},
          str(sorted(c["tracks"]["bones"])))
    check(".vrma import accepted by the validator", js("() => window.__anim.S.result && window.__anim.S.result.ok") is True, page.inner_text("#statusChip"))
    nk = sum(len(v) for v in c["tracks"]["bones"].values())
    comp = js("() => window.__anim.S.compiled")
    worst = 0.0
    for b, flat in compiled["bones"].items():
        got = comp["bones"].get(b)
        if not got:
            worst = 999
            continue
        for i in range(0, min(len(flat), len(got)), 4):
            worst = max(worst, quat_angle_deg(flat[i:i + 4], got[i:i + 4]))
    check(".vrma round trip matches the original motion (max angle)", worst < 4.0, f"{worst:.2f} deg over {nk} keys")
    shot("09_vrma_import")

    # ---- 10. play on Lucy (server says she is not running), raw JSON, export
    print("10. play on Lucy, JSON pane, export")
    page.click("#libList .it[data-id='own_test_wave']")
    page.wait_for_selector("#modal .card")        # the .vrma import is still an unsaved clip
    page.click("#modal button[data-id=drop]")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_test_wave'", timeout=10000)
    settle()
    phase["quiet"] = True                      # the 409 is the point of this step: the browser logs it as a console error
    page.click("#bPlay")
    page.wait_for_function("() => document.querySelector('#toasts').innerText.includes('oynatılamadı')", timeout=15000)
    phase["quiet"] = False
    check("server refusal shown with its reason, button disabled with a hint", page.locator("#bPlay").is_disabled() and "çalışmıyor" in (page.get_attribute("#bPlay", "title") or ""),
          (page.get_attribute("#bPlay", "title") or "")[:80])
    http("POST", base + "/__mock/play_ok", {"ok": True})
    page.wait_for_timeout(6400)
    page.click("#bPlay")
    page.wait_for_function("() => document.querySelector('#toasts').innerText.includes('oynatılıyor')", timeout=15000)
    check("play on Lucy succeeds when the server accepts", True)
    page.click("#jsonDet summary")
    page.wait_for_timeout(200)
    ta = page.input_value("#jsonTa")
    check("raw JSON shows the clip", '"id": "own_test_wave"' in ta)
    page.click("#tabs button[data-tab=clip]")
    page.fill("input[data-f=title]", "Selam (probe)")
    page.wait_for_timeout(300)
    check("UI edit -> JSON pane", "Selam (probe)" in page.input_value("#jsonTa"))
    obj = json.loads(page.input_value("#jsonTa"))
    obj["meaning"]["short"] = "JSON'dan değişti"
    page.fill("#jsonTa", json.dumps(obj))
    page.wait_for_function("() => window.__anim.S.clip.meaning.short === \"JSON'dan değişti\"", timeout=8000)
    check("JSON pane edit -> clip", True)
    page.fill("#jsonTa", "{ not json")
    page.wait_for_timeout(800)
    check("broken JSON is reported, clip untouched", "okunamadı" in page.inner_text("#jsonErr") and js("() => window.__anim.S.clip.id") == "own_test_wave")
    page.click("#jsonDet summary")
    page.click("#tabs button[data-tab=tools]")
    with page.expect_download() as dl:
        page.click("text=JSON dışa aktar")
    exp = json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
    check("export JSON download is the clip", exp["id"] == "own_test_wave" and "tracks" in exp)

    # ---- 11. pak preview, copy pose from a pak clip, ghost toggle
    print("11. pak preview + copy pose + ghost")
    page.click("#chips button[data-chip=pak]")
    page.click("#libList .it >> nth=3")
    page.wait_for_function("() => window.__anim.S.view === 'pak'", timeout=15000)
    check("pak clip previews read-only", js("() => window.__anim.viewport.duration") > 1 and "Pak klibi" in page.inner_text("#viewMsg"))
    shot("11a_pak_preview")
    page.click("#viewMsg button")
    check("back to my clip", js("() => window.__anim.S.view") == "clip")
    page.click("#chips button[data-chip=all]")
    page.click("#tabs button[data-tab=tools]")
    page.fill("input[placeholder='pak klibi ara…']", "hello")
    sel_key = page.eval_on_selector("select[aria-label='Pak klibi']", "e => e.value")
    check("pak picker lists catalogue meaning", sel_key and "hello" in sel_key.lower(), sel_key)
    js("() => window.__anim.seek(0.3)")
    n0 = sum(len(v) for v in js("() => window.__anim.S.clip.tracks.bones").values())
    page.click("text=Pozu bu zamana anahtar olarak yaz")
    settle()
    n1 = sum(len(v) for v in js("() => window.__anim.S.clip.tracks.bones").values())
    check("copy pose wrote keys for many bones at the scrub time", n1 - n0 >= 8, f"+{n1 - n0} keys")
    check("... and the validator took them (valid or clipped)", js("() => window.__anim.S.vstate") == "ok" and js("() => window.__anim.S.result !== null"),
          page.inner_text("#statusChip"))
    shot("11b_copy_pose")
    page.click("#bGhost")
    js("() => window.__anim.selectBone('rightUpperArm')")
    js("() => window.__anim.seek(1.0)")
    page.wait_for_timeout(300)
    check("ghost toggle on without errors", page.locator("#bGhost.on").count() == 1)
    shot("11c_ghost")
    page.click("#bGhost")

    # ---- 12. tab hidden pauses the frame loop
    print("12. hidden tab")
    f0 = js("() => window.__anim.viewport.frames")
    page.wait_for_timeout(300)
    f1 = js("() => window.__anim.viewport.frames")
    check("frames render while visible", f1 > f0, f"{f0}->{f1}")
    js("""() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
                 document.dispatchEvent(new Event('visibilitychange')); }""")
    page.wait_for_timeout(300)
    a0 = js("() => window.__anim.viewport.frames")
    page.wait_for_timeout(500)
    a1 = js("() => window.__anim.viewport.frames")
    check("rAF loop sleeps while hidden", a1 - a0 <= 1, f"{a0}->{a1}")
    js("""() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
                 document.dispatchEvent(new Event('visibilitychange')); }""")
    page.wait_for_timeout(400)
    check("loop resumes when visible again", js("() => window.__anim.viewport.frames") > a1 + 2)

    check("zero console errors in the healthy flow", not errors, "; ".join(errors)[:400])

    # ---- 12b. more editing on a fresh page: tick drag, expression, ease, copy / paste, key mirror, delete key, new move
    print("12b. tick drag, expression, ease, copy/paste, key mirror, new move")
    load()
    page.click("#libList .it[data-id='own_test_wave']")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_test_wave'", timeout=10000)
    settle()
    page.click("button[data-bone='head']")
    box = page.locator(".drow[data-name=head] .tick[data-i='1']").bounding_box()
    t_old = js("() => window.__anim.S.clip.tracks.bones.head[1].t")
    v1 = len(validates)
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + 120, box["y"] + box["height"] / 2, steps=8)
    page.mouse.up()
    settle()
    t_new = js("() => window.__anim.S.clip.tracks.bones.head[1].t")
    check("dragging a tick moves the key in time", t_new > t_old + 0.1, f"{t_old} -> {t_new}")
    check("... and it was validated again", len(validates) > v1)
    page.click("#bUndo")
    settle()
    check("undo of the drag", js("() => window.__anim.S.clip.tracks.bones.head[1].t") == t_old)
    # expression slider
    js("() => window.__anim.seek(1.2)")
    page.click("#tabs button[data-tab=expr]")
    ne0 = js("() => window.__anim.S.clip.tracks.expr.happy.length")
    js("""() => { const r = document.querySelectorAll('[data-pane=expr] input[type=range]')[0]; r.value = '0.4';
                 r.dispatchEvent(new Event('input', {bubbles: true})); }""")
    settle()
    check("expression slider writes an expression key", js("() => window.__anim.S.clip.tracks.expr.happy.length") == ne0 + 1)
    js("() => window.__anim.seek(1.2)")
    page.wait_for_timeout(200)
    w = js("() => window.__anim.viewport.vrm.expressionManager.getValue('happy')")
    check("preview shows the expression weight (about 0.4)", abs(w - 0.4) < 0.06, f"{w:.2f}")
    page.select_option("[data-pane=expr] .box >> nth=0 >> select", "hold")
    check("per-key ease can be changed", js("() => window.__anim.S.clip.tracks.expr.happy.some(k => Math.abs(k.t - 1.2) < 0.011 && k.ease === 'hold')"))
    shot("12b_expression")
    # copy / paste / key mirror
    page.click("#tabs button[data-tab=bone]")
    page.click("button[data-bone='head']")
    js("() => window.__anim.seek(0.6)")
    page.click("button:has-text('Kopyala')")
    page.click("button[data-bone='neck']")
    page.click("button:has-text('Yapıştır')")
    settle()
    nk = js("() => window.__anim.S.clip.tracks.bones.neck")
    hk = js("() => window.__anim.S.clip.tracks.bones.head.find(k => Math.abs(k.t - 0.6) < 0.011)")
    check("paste writes the copied key onto another bone at the scrub time", nk and nk[0]["euler_deg"] == hk["euler_deg"], str(nk)[:80])
    page.keyboard.press("Delete")
    settle()
    check("Delete key removes the key (and the emptied track)", js("() => !window.__anim.S.clip.tracks.bones.neck"))
    page.click("button[data-bone='rightLowerArm']")
    js("() => window.__anim.seek(0.55)")
    page.click("button:has-text('Karşı kemiğe aynala')")
    settle()
    lk = js("() => window.__anim.S.clip.tracks.bones.leftLowerArm.find(k => Math.abs(k.t - 0.55) < 0.011)")
    check("key mirror writes the opposite bone (x kept, y/z negated)", lk and lk["euler_deg"][0] == -60 and lk["euler_deg"][1] == -70, str(lk))
    # a brand-new move from scratch
    page.click("#bNew")
    page.wait_for_selector("#modal .card")      # the edited wave clip is unsaved: the guard comes first
    page.click("#modal button[data-id=drop]")
    page.wait_for_selector("#modal input")
    page.fill("#modal input", "own_probe_new")
    page.click("#modalOk")
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_probe_new'", timeout=10000)
    settle()
    check("new move starts empty with a Turkish validator remark", js("() => window.__anim.S.result.ok") is False and page.locator("#checksCnt").is_visible())
    shot("12c_new_move")
    page.click("#tabs button[data-tab=clip]")
    page.fill("textarea[data-f=does]", "Başını hafifçe öne eğerek selam verir.")
    page.fill("input[data-f=short]", "başıyla selam verir")
    page.click("#tabs button[data-tab=bone]")
    page.click("button[data-bone='head']")
    js("() => window.__anim.seek(0.8)")
    js("""() => { const r = document.querySelector('input[type=range][data-ax=x]'); r.value = '18';
                 r.dispatchEvent(new Event('input', {bubbles: true})); }""")
    settle()
    check("a new move becomes valid once it has a meaning and a key", js("() => window.__anim.S.result.ok") is True, page.inner_text("#statusChip"))
    page.click("#bDraft")
    page.wait_for_function("() => window.__anim.S.rows.some(r => r.id === 'own_probe_new')", timeout=10000)
    check("new move saved as a server draft", True)
    check("zero console errors in the editing flow", not errors, "; ".join(errors)[:400])

    # ---- 13. failure banners: server unreachable, 404, 500, no guide data
    print("13. banners")
    phase["quiet"] = True
    for label, handler, needle in (
        ("unreachable", lambda r: r.abort(), "ulaşılamıyor"),
        ("404", lambda r: r.fulfill(status=404, content_type="application/json", body='{"error":"yok"}'), "404"),
        ("500", lambda r: r.fulfill(status=500, content_type="application/json", body='{"error":"boom"}'), "500"),
    ):
        page.route("**/api/own-moves**", handler)
        page.goto(base + "/anim")
        page.wait_for_function("() => window.__animReady === true", timeout=60000)
        page.wait_for_timeout(500)
        check(f"banner when the store is {label}", page.locator("#banner").is_visible() and needle in page.inner_text("#banner"), page.inner_text("#banner")[:100])
        if label == "unreachable":
            shot("13_banner_offline")
            page.click("#chips button[data-chip=pak]")
            page.click("#libList .it >> nth=2")
            page.wait_for_function("() => window.__anim.S.view === 'pak'", timeout=15000)
            check("pak clips still preview with the store offline", js("() => window.__anim.viewport.duration") > 1)
            page.click("#bNew")
            page.fill("#modal input", "own_offline")
            page.click("#modalOk")
            page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_offline'", timeout=10000)
            page.wait_for_timeout(600)
            check("editor stays usable offline (chip says no validation)", "doğrulama yok" in page.inner_text("#statusChip") and page.locator("#bKeep").is_disabled(),
                  page.inner_text("#statusChip"))
            js("() => window.__anim.selectBone('head')")
            js("""() => { const r = document.querySelector('input[type=range][data-ax=x]'); r.value = '15';
                         r.dispatchEvent(new Event('input', {bubbles: true})); }""")
            check("offline slider still writes keys", js("() => !!window.__anim.S.clip.tracks.bones.head"))
            page.click("#bDraft")
            page.wait_for_timeout(800)
            check("offline draft goes to the local store", "yerel" in page.inner_text("#toasts").lower())
        page.unroute("**/api/own-moves**")
    shot("13_banner_500")
    phase["quiet"] = False
    http("POST", base + "/__mock/guide", {"on": False})
    phase["quiet"] = True                      # the withheld guide answers 404 on purpose
    page.goto(base + "/anim")
    page.wait_for_function("() => window.__animReady === true", timeout=60000)
    page.wait_for_timeout(1200)
    page.click("#libList .it[data-id='own_test_wave']") if page.locator("#libList .it[data-id='own_test_wave']").count() else None
    page.wait_for_function("() => window.__anim.S.clip && window.__anim.S.clip.id === 'own_test_wave'", timeout=10000)
    settle()
    page.click("#tabs button[data-tab=bone]")
    page.click("button[data-bone='rightUpperArm']")
    rest_json = json.loads((ROOT / "config" / "move_rest_pose.json").read_text(encoding="utf-8"))["bones"]
    js("() => window.__anim.viewport.pause()")
    check("without guide data: page works, hints say so", "kılavuzda yok" in page.inner_text(".ax") and js("() => window.__anim.S.guideOk") is False)
    mir = js("() => window.__anim.viewport.mirror")
    rq = rest_json["leftUpperArm"]
    rq = [-rq[0], rq[1], -rq[2], rq[3]] if mir else rq
    got = js("() => window.__anim.viewport.boneQuat('leftUpperArm')")
    check("rest pose falls back to the pack's idle frame (matches the guide's rest file)", quat_angle_deg(rq, got) < 2.0, f"{quat_angle_deg(rq, got):.2f} deg, model VRM0={mir}")
    shot("13b_no_guide")
    http("POST", base + "/__mock/guide", {"on": True})
    phase["quiet"] = False

    check("zero console errors overall (failure phases excluded)", not errors, "; ".join(errors)[:400])


def main(argv=None) -> int:
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "anim_editor_probe"))
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--swiftshader", action="store_true")
    ap.add_argument("--real-router", action="store_true", help="run against the real core.api_own_moves router, not the mock routes")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
