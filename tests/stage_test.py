"""The stage (surface beside her + subtitles): state authority, the tool, the HTTP routes, window placement, subtitle
mapping from the speaker, and the safe Markdown renderer. No Lucy, no window, no model call: fakes only."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="lucy_stage_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_API_TOKEN"] = "tok-stage-test-0123456789"
os.environ.pop("JARVIS_UI_SUBTITLES", None)

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from body import stage_geometry as geo  # noqa: E402
from core import config, stage  # noqa: E402
from core.redline import effects  # noqa: E402
from tools import stage as stage_tool  # noqa: E402

FAILS: list[str] = []
SENT: list[dict] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def fresh() -> None:
    stage.reset_for_tests()
    SENT.clear()


def fake_send(payload: dict) -> bool:
    SENT.append(payload)
    return True


def test_state_authority() -> None:
    fresh()
    with patch.object(stage, "_send", fake_send):
        check("nothing shown at start", not stage.visible() and not stage.public_state()["visible"])
        r = stage.show("markdown", "Liste", content="# Başlık\n- bir\n- iki")
        check("show stores the surface and bumps rev", r["ok"] and r["rev"] == 1 and stage.visible())
        check("every change is broadcast to the views", SENT and SENT[-1]["type"] == "stage" and SENT[-1]["rev"] == 1)
        st = stage.public_state()
        check("public state has the text, no file-system path", st["text"].startswith("# Başlık") and "path" not in st)
        check("inline text cannot be opened in an app", not st["can_open"] and stage.open_target() == "")
        r2 = stage.show("code", "kod", content="print(1)", language="python")
        check("a new surface replaces the old one (single surface)", r2["rev"] == 2 and stage.public_state()["kind"] == "code"
              and stage.public_state()["lang"] == "python")
        check("hide clears and bumps rev", stage.hide("lucy") and not stage.visible() and stage.public_state()["rev"] == 3)
        check("hide with nothing shown says so", stage.hide("lucy") is False)
        check("unknown kind is refused", not stage.show("video", "x", content="y")["ok"])
        check("an empty text is refused", not stage.show("markdown", "x", content="  ")["ok"])
        check("a refused show changes nothing", not stage.visible() and stage.public_state()["rev"] == 3)


def test_files_and_refusals() -> None:
    fresh()
    d = TMP / "files"
    d.mkdir(exist_ok=True)
    (d / "not.md").write_text("merhaba **dünya**", encoding="utf-8")
    (d / "resim.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
    (d / "sayfa.html").write_text("<html><body>hi</body></html>", encoding="utf-8")
    (d / "tuhaf.exe").write_bytes(b"MZ")
    (d / ".env").write_text("FAKE=1", encoding="utf-8")
    with patch.object(stage, "_send", fake_send):
        r = stage.show("markdown", "", path=str(d / "not.md"))
        check("a text file is read and titled by its name", r["ok"] and stage.public_state()["title"] == "not.md"
              and "dünya" in stage.public_state()["text"])
        check("a file-backed surface can be opened in its app, exactly that file",
              stage.public_state()["can_open"] and stage.open_target() == str((d / "not.md").resolve()))
        r = stage.show("image", "Resim", path=str(d / "resim.png"))
        check("an image is shown by content route, not by path", r["ok"] and stage.public_state()["content_url"]
              == f"/api/pc/stage/content?rev={r['rev']}")
        got = stage.content_for(r["rev"])
        check("content_for gives that file with the image mime", got and got[0] == "file" and got[2] == "image/png"
              and got[1] == (d / "resim.png").resolve())
        check("a stale rev gives nothing", stage.content_for(r["rev"] - 1) is None and stage.content_for(999) is None)
        r = stage.show("html", "", path=str(d / "sayfa.html"))
        got = stage.content_for(r["rev"])
        check("an html file is served as html", r["ok"] and got and got[2].startswith("text/html"))
        r = stage.show("html", "", content="<h1>x</h1>")
        got = stage.content_for(r["rev"])
        check("inline html is served from memory", got and got[0] == "bytes" and got[1] == b"<h1>x</h1>")
        check("…and has nothing to open in an app", not stage.public_state()["can_open"])
        check("a secret file is refused", not stage.show("text", "x", path=str(d / ".env"))["ok"])
        check("a missing file is refused", not stage.show("image", "x", path=str(d / "yok.png"))["ok"])
        check("an image kind with a non-image file is refused", not stage.show("image", "x", path=str(d / "not.md"))["ok"])
        check("an html kind with a non-html file is refused", not stage.show("html", "x", path=str(d / "not.md"))["ok"])
        r = stage.show("text", "x", path=str(d / "tuhaf.exe"))
        check("a program file is never handed to 'open'", stage.open_target() == "" or not r["ok"])
        # the file behind a shown surface turns into a secret path afterwards: still refused at serve time
        r = stage.show("image", "Resim", path=str(d / "resim.png"))
        with patch("tools.local._is_protected_path", lambda p, write_mode=False: True):
            check("content is re-checked when served", stage.content_for(r["rev"]) is None)


def test_urls() -> None:
    ok, _, n = stage.check_url("https://example.com/a?b=1")
    check("a web address is accepted", ok and n.startswith("https://example.com/"))
    ok, _, n = stage.check_url("example.com")
    check("a bare host gets https", ok and n.startswith("https://example.com"))
    for bad in ("javascript:alert(1)", "file:///C:/x", "data:text/html,hi", "http://localhost:8765/pc",
                "http://127.0.0.1:8765/", "http://[::1]/", "http://192.168.1.5/", "http://10.0.0.2/", "ftp://x.org/f", ""):
        check(f"refused: {bad or '(empty)'}", not stage.check_url(bad)[0])
    fresh()
    with patch.object(stage, "_send", fake_send):
        r = stage.show("url", "", url="https://example.com")
        check("a url surface carries the address; it can be opened", r["ok"] and stage.public_state()["url"]
              == "https://example.com" and stage.open_target() == "https://example.com")
        check("an unsafe url is refused by show", not stage.show("url", "", url="http://127.0.0.1:8765/api/pc/life")["ok"])


def test_ack_and_wait() -> None:
    fresh()
    with patch.object(stage, "_send", fake_send):
        r = stage.show("text", "t", content="x")
        t0 = time.monotonic()
        check("no view reported: wait ends unconfirmed", stage.wait_shown(r["rev"], 0.3) is False
              and time.monotonic() - t0 < 2)
        threading.Timer(0.15, lambda: stage.report("v1", r["rev"], True)).start()
        check("a view's report confirms it", stage.wait_shown(r["rev"], 3.0) is True)
        r2 = stage.show("text", "t2", content="y")
        stage.report("v1", r["rev"], True)
        check("a report for an old rev proves nothing", stage.wait_shown(r2["rev"], 0.2) is False)
        stage.report("v1", r2["rev"], False)
        check("a failed render proves nothing", stage.wait_shown(r2["rev"], 0.2) is False)


def test_fact_line() -> None:
    fresh()
    with patch.object(stage, "_send", fake_send):
        check("no line when nothing is shown", stage.fact_line() == "")
        stage.show("markdown", "Plan", content="a")
        line = stage.fact_line()
        check("the surface is a fact for her", "Plan" in line and "hide" in line, line)
        stage.hide("eray")
        check("Eray closing it is a fact for a while", "Eray kendisi kapattı" in stage.fact_line())
        check("…not forever", stage.fact_line(now=time.time() + 3600) == "")
        stage.show("markdown", "Plan2", content="a")
        stage.hide("lucy")
        check("her own hide is not told back to her", stage.fact_line() == "")


def test_subtitles() -> None:
    fresh()
    with patch.object(stage, "_send", fake_send), patch("core.preferences.get", lambda *_a, **_k: None):
        check("subtitles are OFF by default", config.get("ui.subtitles") is False)
        check("off: nothing is sent", stage.subtitle("Merhaba.", 800) is False and not SENT)
        os.environ["JARVIS_UI_SUBTITLES"] = "1"
        try:
            check("on: a sentence is sent with its duration", stage.subtitle("Merhaba [laugh] dünya.", 1500)
                  and SENT[-1] == {"type": "subtitle", "text": "Merhaba dünya.", "ms": 1500}, str(SENT))
            check("the shell sees an active subtitle", stage.snapshot()["sub_active"])
            check("an empty (tags-only) sentence is not sent", stage.subtitle("[laugh]", 500) is False)
            stage.subtitle_clear()
            check("clear sends an empty line and ends the window", SENT[-1]["text"] == "" and not stage.snapshot()["sub_active"])
            n = len(SENT)
            stage.subtitle_clear()
            check("clearing twice sends once", len(SENT) == n)
            check("a very long sentence is cut", len(SENT[-1]["text"]) == 0 and
                  len(stage.clean_subtitle("a" * 2000)) == stage.SUBTITLE_MAX_CHARS)
        finally:
            os.environ.pop("JARVIS_UI_SUBTITLES", None)
    # the switch writes the preference and reads it back
    store: dict = {}
    with patch("core.preferences.set", lambda k, v: store.__setitem__(k, v) or True), \
            patch("core.preferences.get", lambda k, d=None: store.get(k, d)), patch.object(stage, "_send", fake_send):
        res = stage.set_subtitles(True)
        check("set_subtitles(True) is verified by reading it back", res["ok"] and res["on"] and store["ui.subtitles"] is True)
        check("…and shows in her facts", "altyazı" in stage.fact_line())
        res = stage.set_subtitles(False)
        check("set_subtitles(False)", res["ok"] and not res["on"])
    os.environ["JARVIS_UI_SUBTITLES"] = "1"
    try:
        with patch("core.preferences.set", lambda k, v: True), patch.object(stage, "_send", fake_send):
            res = stage.set_subtitles(False)
        check("an environment override is reported, not hidden", not res["ok"] and res["source"] == "env")
    finally:
        os.environ.pop("JARVIS_UI_SUBTITLES", None)


def test_speaker_hook() -> None:
    from voice import speaker

    fresh()
    os.environ["JARVIS_UI_SUBTITLES"] = "1"
    try:
        with patch.object(stage, "_send", fake_send):
            speaker._show_subtitle("Bir cümle.", 2.0)
            check("the speaker maps a playing sentence to a subtitle (seconds -> ms)",
                  SENT and SENT[-1] == {"type": "subtitle", "text": "Bir cümle.", "ms": 2000}, str(SENT))
            speaker._clear_subtitle()
            check("barge-in clears it", SENT[-1]["text"] == "")
    finally:
        os.environ.pop("JARVIS_UI_SUBTITLES", None)
    with patch.object(stage, "_send", fake_send):
        SENT.clear()
        speaker._show_subtitle("Bir cümle.", 2.0)
        check("subtitles off: the speaker sends nothing", not SENT)
    with patch.object(stage, "subtitle", side_effect=RuntimeError("boom")):
        speaker._show_subtitle("x", 1.0)   # must not raise
        check("a failing subtitle never breaks speech", True)


def test_tool() -> None:
    fresh()
    d = TMP / "tool"
    d.mkdir(exist_ok=True)
    (d / "a.md").write_text("# A", encoding="utf-8")
    with patch.object(stage, "_send", fake_send), patch.object(stage_tool, "WAIT_SHOWN_SEC", 0.2):
        out = stage_tool.run({"content": "# Merhaba", "title": "Not"})
        check("no view confirmed -> DOĞRULANAMADI, no 'shown' claim",
              out.startswith("DOĞRULANAMADI") and "Yanımda gösteriliyor" not in out, out)
        check("…but the surface exists", stage.visible())
        nxt = stage.public_state()["rev"] + 1
        threading.Timer(0.05, lambda: stage.report("v", nxt, True)).start()
        out = stage_tool.run({"kind": "markdown", "content": "# Tekrar", "title": "Not 2"})
        check("a confirming view -> shown", "Yanımda gösteriliyor" in out and "Not 2" in out, out)
        out = stage_tool.run({"action": "hide"})
        check("hide", "kaldırıldı" in out and not stage.visible(), out)
        check("hide with nothing shown", "yoktu" in stage_tool.run({"action": "hide"}))
        check("a missing file is OLMADI with the reason", stage_tool.run({"kind": "image", "path": str(d / "yok.png")})
              .startswith("OLMADI"))
        check("a bad url is OLMADI", stage_tool.run({"url": "http://localhost:8765/"}).startswith("OLMADI"))
        check("nothing to show and nothing to hide", stage_tool.run({}).startswith("OLMADI"))
        check("a url without kind is a url surface", "Not:" in stage_tool.run({"url": "https://example.com"})
              and stage.public_state()["kind"] == "url")
    store: dict = {}
    with patch("core.preferences.set", lambda k, v: store.__setitem__(k, v) or True), \
            patch("core.preferences.get", lambda k, d=None: store.get(k, d)), patch.object(stage, "_send", fake_send):
        out = stage_tool.run({"subtitles": True})
        check("subtitles can be switched by the tool alone", "Altyazı AÇIK" in out and config.get("ui.subtitles") is True, out)
        out = stage_tool.run({"subtitles": False})
        check("…and off", "Altyazı KAPALI" in out, out)


def test_declaration() -> None:
    from core.arac import kayit, sahne
    from core.turn import activity_label

    check("effect class is gezinme (only her own UI)", effects.of("show_beside", {"action": "show"}) == "gezinme"
          and effects.of("show_beside", {"action": "hide"}) == "gezinme")
    check("the tool is declared once, no registry errors", len(sahne.ARACLAR) == 1 and not kayit.topla().hatalar)
    check("the tool has an activity label", activity_label.label("show_beside") != activity_label.label("zzz_unknown"))
    from core.understanding import capabilities as cap
    check("the tool is reachable through the uygulama and dosya families",
          "show_beside" in cap.CATALOG["uygulama"].araclar and "show_beside" in cap.CATALOG["dosya"].araclar)
    check("the tool description stays short", len(sahne.ARACLAR[0].tarif) < 520)


def test_routes() -> None:
    fresh()
    d = TMP / "routes"
    d.mkdir(exist_ok=True)
    (d / "r.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 16)
    (d / "p.html").write_text("<html><script>1</script></html>", encoding="utf-8")
    (d / "secret.txt").write_text("TOP-SECRET-CONTENT", encoding="utf-8")
    tok = {"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]}
    c = TestClient(server.app, headers=tok)
    anon = TestClient(server.app)
    remote = TestClient(server.app, base_url="http://127.0.0.1:8765")
    with patch.object(stage, "_send", fake_send):
        st = c.get("/api/pc/stage").json()
        check("GET state when nothing is shown", st["visible"] is False and st["rev"] == 0)
        r = stage.show("image", "R", path=str(d / "r.png"))
        resp = c.get("/api/pc/stage/content", params={"rev": r["rev"]})
        check("the chosen image is served with its mime", resp.status_code == 200 and resp.headers["content-type"] == "image/png"
              and resp.content.startswith(b"\x89PNG"))
        check("served sandboxed, no sniffing", "sandbox" in resp.headers["content-security-policy"]
              and resp.headers["x-content-type-options"] == "nosniff")
        check("a stale rev is a 404", c.get("/api/pc/stage/content", params={"rev": r["rev"] + 5}).status_code == 404)
        resp = c.get("/api/pc/stage/content", params={"rev": r["rev"], "path": str(d / "secret.txt")})
        check("the client cannot name another file", b"TOP-SECRET" not in resp.content and resp.content.startswith(b"\x89PNG"))
        check("no path parameter exists in the route table", not any(
            "{" in getattr(rt, "path", "") for rt in server.app.routes if getattr(rt, "path", "").startswith("/api/pc/stage")))
        r = stage.show("html", "H", path=str(d / "p.html"))
        resp = c.get("/api/pc/stage/content", params={"rev": r["rev"]})
        csp = resp.headers["content-security-policy"]
        check("an html page is served with scripts allowed but never same-origin",
              csp.startswith("sandbox allow-scripts") and "allow-same-origin" not in csp and resp.status_code == 200)
        check("an html page has no network: exact CSP (default none, inline script/style, data/blob images, no connect/form)",
              csp == ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                      "img-src data: blob:; connect-src 'none'; form-action 'none'"), csp)
        check("a missing rev parameter is refused", c.get("/api/pc/stage/content").status_code == 422)
        # auth: writes need the verified token
        check("close without the token is refused", anon.post("/api/pc/stage/close").status_code == 401)
        check("ack without the token is refused", anon.post("/api/pc/stage/ack", json={"rev": 1}).status_code == 401)
        check("open without the token is refused", anon.post("/api/pc/stage/open").status_code == 401)
        check("…and the surface is still there", stage.visible())
        # ack
        rev = stage.public_state()["rev"]
        check("ack with the token", c.post("/api/pc/stage/ack", json={"rev": rev, "view": "t"}).json()["ok"]
              and stage.wait_shown(rev, 0.2))
        check("ack validates its body", c.post("/api/pc/stage/ack", json={"rev": "x"}).status_code == 422)
        # open: exactly what is shown, nothing from the request
        opened: list = []
        with patch("tools.local.open_target", lambda t, b="": opened.append(t) or "Dosya açıldı"):
            res = c.post("/api/pc/stage/open", json={"target": "C:/Windows/System32/calc.exe"}).json()
        check("open hands the shown file to its app, ignoring the request body",
              res["ok"] and opened == [str((d / "p.html").resolve())], str(opened))
        stage.show("markdown", "m", content="x")
        check("nothing to open for inline text", c.post("/api/pc/stage/open").json()["ok"] is False)
        # close
        check("close with the token hides it as Eray's act", c.post("/api/pc/stage/close").json()["was_open"] is True
              and not stage.visible() and "Eray kendisi kapattı" in stage.fact_line())
        check("closing again is harmless", c.post("/api/pc/stage/close").json()["was_open"] is False)
        del remote


def test_geometry() -> None:
    avail = (0, 0, 1920, 1040)
    pet_right = (1600, 590, 300, 450)    # her window near the right edge: more room on her left
    rect, side, covers = geo.place_panel(pet_right, avail)
    check("the panel goes to the side with more room", side == "left" and not covers)
    check("…beside her, not over her", rect[0] + rect[2] <= pet_right[0] and rect[0] >= 0)
    check("…inside the monitor", rect[1] >= 0 and rect[1] + rect[3] <= 1040)
    check("…sharing her feet line", rect[1] + rect[3] == pet_right[1] + pet_right[3])
    pet_left = (20, 590, 300, 450)
    rect, side, _ = geo.place_panel(pet_left, avail)
    check("on the right when she is on the left", side == "right" and rect[0] >= pet_left[0] + pet_left[2])
    pet_mid = (800, 100, 300, 450)
    rect, side, covers = geo.place_panel(pet_mid, avail)
    check("a middle position takes the larger free side", side in ("left", "right") and not covers
          and (rect[0] + rect[2] <= 800 or rect[0] >= 1100))
    pet_squeezed = (400, 590, 300, 450)
    rect, side, _ = geo.place_panel(pet_squeezed, (0, 0, 1100, 1040))
    check("the width shrinks to the free room", rect[2] <= 1100 - 700 - geo.PANEL_GAP and rect[0] >= 700)
    rect, side, covers = geo.place_panel((250, 100, 300, 450), (0, 0, 800, 600))
    check("a work area with no room says it covers (never silently)", covers)
    sub = geo.place_subtitle(pet_right, avail)
    check("the subtitle sits above her window, centered, in the monitor", sub[1] + sub[3] <= pet_right[1]
          and abs((sub[0] + sub[2] / 2) - (pet_right[0] + 150)) < 200 and sub[0] + sub[2] <= 1920)
    sub = geo.place_subtitle((10, 10, 300, 450), avail)
    check("with no room above it goes below her", sub[1] >= 460)
    sub = geo.place_subtitle((10, 10, 300, 1030), avail)
    check("…and with no room at all at her window's top", sub[1] == 10)


def test_markdown() -> None:
    js = """
import { renderMarkdown, inline, escapeHtml } from %r;
const t = (name, cond) => console.log((cond ? 'ok ' : 'FAIL ') + name);
const xss = renderMarkdown('# <img src=x onerror=alert(1)>\\n\\n<script>alert(1)</script> **b** `<b>` [a](javascript:alert(1))');
t('raw html is escaped', !/<script|<img|onerror=/.test(xss.replace(/&lt;[^&]*&gt;/g, '')) && xss.includes('&lt;script&gt;'));
t('no href is ever produced', !/href=/i.test(xss));
t('bold and code work', xss.includes('<strong>b</strong>') && xss.includes('<code>&lt;b&gt;</code>'));
const tbl = renderMarkdown('| a | b |\\n|---|---|\\n| 1 | <x> |');
t('tables', tbl.includes('<table>') && tbl.includes('<th>a</th>') && tbl.includes('<td>&lt;x&gt;</td>'));
const lst = renderMarkdown('- bir\\n- iki\\n\\n1. x\\n2. y');
t('lists', lst.includes('<ul><li>bir</li><li>iki</li></ul>') && lst.includes('<ol><li>x</li><li>y</li></ol>'));
const code = renderMarkdown('```python\\nprint("<a>")\\n```');
t('fenced code is literal', code.includes('<pre class="code"><code>print(&quot;&lt;a&gt;&quot;)</code></pre>'));
t('quote and hr', renderMarkdown('> q\\n\\n---').includes('<blockquote>q</blockquote>') && renderMarkdown('---').includes('<hr>'));
t('NUL cannot smuggle markup', !renderMarkdown('`x` \\u0000 0 \\u0000').includes('undefined'));
t('empty', renderMarkdown('') === '' && renderMarkdown(null) === '');
""" % (ROOT.joinpath("frontend", "js", "stage_md.js").as_uri(),)
    node = shutil.which("node")
    if not node:
        check("node is available for the markdown test", False, "node not found")
        return
    res = subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60, encoding="utf-8")
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    check("markdown test ran", res.returncode == 0 and lines, res.stderr[:400])
    for ln in lines:
        check("md: " + ln[3:].strip(), ln.startswith("ok "))


def main() -> int:
    for fn in (test_state_authority, test_files_and_refusals, test_urls, test_ack_and_wait, test_fact_line,
               test_subtitles, test_speaker_hook, test_tool, test_declaration, test_routes, test_geometry,
               test_markdown):
        print(fn.__name__)
        fn()
    print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall ok")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
