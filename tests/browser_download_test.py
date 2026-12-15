"""browser_download / browser_read (step 5 T7a): file lands in the target with the right sha256, mission folder,
never overwrites, safe names, honest "no download" with page_check. Fake Playwright objects only (no browser)."""
from __future__ import annotations

import hashlib
import os
os.environ["JARVIS_HANDS_FOCUS_FREE"] = "0"   # this test measures the plain (pointer) path; focus-free is on by default since 2026-12-15
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.redline import icerik  # noqa: E402
from tools import browser as B  # noqa: E402
from tools import web as W  # noqa: E402

DATA = b"PK\x03\x04 sahte zip icerigi " * 100


class _Dl:
    def __init__(self, name="rapor.zip", data=DATA, failure=None):
        self.suggested_filename = name
        self.data = data
        self._failure = failure

    def failure(self):
        return self._failure

    def save_as(self, path):
        Path(path).write_bytes(self.data)


def _tmp() -> Path:
    return Path(tempfile.mkdtemp(prefix="lucy_dl_test_"))


def test_save_download_proof_and_sha():
    d = _tmp()
    out = B.save_download(_Dl(), d)
    assert isinstance(out, icerik.Parcali)
    s = str(out)
    want = hashlib.sha256(DATA).hexdigest()
    assert s.startswith("İNDİRİLDİ: ") and want in s and f"{len(DATA)} bayt" in s
    assert (d / "rapor.zip").read_bytes() == DATA
    assert not list(d.glob("*.part"))


def test_never_overwrites():
    d = _tmp()
    (d / "rapor.zip").write_bytes(b"eski")
    B.save_download(_Dl(), d)
    B.save_download(_Dl(), d)
    assert (d / "rapor.zip").read_bytes() == b"eski"
    assert (d / "rapor (1).zip").read_bytes() == DATA and (d / "rapor (2).zip").exists()


def test_failure_is_honest():
    out = str(B.save_download(_Dl(failure="net::ERR_FAILED"), _tmp()))
    assert out.startswith("İNDİRİLEMEDİ") and "ERR_FAILED" in out


def test_safe_names():
    assert B.safe_name("../../Windows/evil.exe") == "evil.exe"
    assert B.safe_name("..\\..\\x.bat") == "x.bat"
    assert B.safe_name('a<b>:"c|?.txt') == "a_b___c__.txt"
    assert B.safe_name("CON.txt") == "_CON.txt"
    assert B.safe_name("") == "indirilen" and B.safe_name("...") == "indirilen"


def _downloads(path: Path):
    from tools import known_folders

    os.environ["JARVIS_KNOWN_DOWNLOADS"] = str(path)
    known_folders.known_folder.cache_clear()


def test_resolve_target_default_and_mission_folder():
    from core.turn import provenance

    dl = _tmp()
    _downloads(dl)
    assert B.resolve_target("") == (dl, None)
    assert B.resolve_target("alt/klasor/") == (dl / "alt" / "klasor", None)
    assert B.resolve_target("veri.csv") == (dl, "veri.csv")
    ws = _tmp()
    with provenance.task_scope(None) as box:
        box.memo["gorev_klasoru"] = str(ws)
        assert B.resolve_target("") == (ws, None)
        assert B.resolve_target("girdi.csv") == (ws, "girdi.csv")
    assert B.resolve_target("") == (dl, None)   # outside the mission: Downloads again


class _FakeActor:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def call(self, action, _timeout=35.0, **kw):
        self.calls.append((action, _timeout, kw))
        return self.result


def test_browser_download_resolves_mission_folder_on_caller_thread():
    from core.turn import provenance

    fake = _FakeActor("İNDİRİLDİ: x")
    fg = _FakeActor("yanlış aktör")
    old, old_bg = B._ACTOR, B._BG_ACTOR
    B._ACTOR, B._BG_ACTOR = fg, fake
    try:
        ws = _tmp()
        with provenance.task_scope(None) as box:
            box.memo["gorev_klasoru"] = str(ws)
            B.browser_download(url="https://ornek.com/a.zip")
    finally:
        B._ACTOR, B._BG_ACTOR = old, old_bg
    assert not fg.calls   # a URL download runs headless on the background actor
    action, timeout, kw = fake.calls[0]
    assert action == "download" and kw["hedef_dir"] == ws and kw["ad"] is None and timeout > 35


def test_browser_read_uses_web_read_format():
    fake = _FakeActor(W.Rendered(url="https://ornek.com", baslik="Örnek", metin="açık sayfanın metni"))
    old = B._ACTOR
    B._ACTOR = fake
    try:
        out = B.browser_read()
        none = _FakeActor(W.Rendered(url="", hata="açık tarayıcı sayfası yok (önce browser_open)"))
        B._ACTOR = none
        out2 = str(B.browser_read())
    finally:
        B._ACTOR = old
    assert str(out).startswith("[SAYFA https://ornek.com | Örnek | bölüm 1/1")
    assert isinstance(out, icerik.Parcali)
    assert out2.startswith("SAYFA OKUNAMADI") and "browser_open" in out2


# ---------------------------------------------------------------- actor download flow with fake Playwright objects
class _Info:
    def __init__(self):
        self.value = None


class _ExpectDl:
    def __init__(self, page):
        self.page = page
        self.info = _Info()

    def __enter__(self):
        return self.info

    def __exit__(self, et, ev, tb):
        if et is not None:
            return False
        if not self.page.downloads:
            raise B._PWTimeout("no download")
        self.info.value = self.page.downloads.pop(0)
        return False


class _Page:
    def __init__(self, downloads, blocked_until_click=False):
        self.downloads = list(downloads)
        self.blocked = blocked_until_click
        self.pending = list(downloads)
        self.gotos = []

    def expect_download(self, timeout=0):
        if self.blocked:
            self.downloads = []
        else:
            self.downloads = list(self.pending)
        return _ExpectDl(self)

    def goto(self, url, **kw):
        self.gotos.append(url)

    def screenshot(self, **kw):
        return b"blocked" if self.blocked else b"clean"

    def title(self):
        return "İndirme sayfası"

    def wait_for_timeout(self, ms):
        pass


class _Ctx:
    def __init__(self, page):
        self.page = page
        self.closed = False

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True


class _Headless:
    def __init__(self, page):
        self.ctx = _Ctx(page)

    def new_context(self, **kw):
        assert kw.get("accept_downloads") is True
        return self.ctx


def _actor(page):
    a = B._BrowserActor()
    hl = _Headless(page)
    a._ensure_headless = lambda: hl
    return a, hl


def test_url_download_saved_in_target():
    page = _Page([_Dl("veri.csv", b"a,b\n1,2\n")])
    a, hl = _actor(page)
    d = _tmp()
    out = str(a._download({"url": "ornek.com/veri.csv", "hedef_dir": d, "ad": None}))
    assert out.startswith("İNDİRİLDİ") and (d / "veri.csv").read_bytes() == b"a,b\n1,2\n"
    assert page.gotos == ["https://ornek.com/veri.csv"] and hl.ctx.closed


def test_no_download_with_eray_gerekir_blocker_is_honest():
    page = _Page([], blocked_until_click=True)
    a, _hl = _actor(page)

    def classify(shot, title):
        return {"sinif": "eray_gerekir", "engel": "indirmek için giriş yapın (parola)", "gorunen": ""}
    out = str(a._download({"url": "https://ornek.com/x", "hedef_dir": _tmp(), "ad": None, "classify_fn": classify}))
    assert out.startswith("İNDİRİLEMEDİ") and "geçmeye ÇALIŞMA" in out and "İNDİRİLDİ" not in out


def test_cozulur_blocker_dismissed_then_download_retried():
    page = _Page([_Dl("kurulum.exe", b"MZ" * 10)], blocked_until_click=True)
    a, _hl = _actor(page)
    clicked = []

    def classify(shot, title):
        if shot == b"blocked":
            return {"sinif": "cozulur", "engel": "çerez penceresi", "kapat": "Reddet", "gorunen": ""}
        return {"sinif": "yok", "engel": "", "gorunen": "indirme sayfası"}

    def click(page_, label):
        clicked.append(label)
        page_.blocked = False
        return True
    old = B._click_label
    B._click_label = click
    try:
        d = _tmp()
        out = str(a._download({"url": "https://ornek.com/k", "hedef_dir": d, "ad": None, "classify_fn": classify}))
    finally:
        B._click_label = old
    assert clicked == ["Reddet"]
    assert out.startswith("İNDİRİLDİ") and (d / "kurulum.exe").exists(), out


def test_element_download_needs_open_page():
    a = B._BrowserActor()
    out = a._download({"element_id": 3, "hedef_dir": _tmp(), "ad": None})
    assert out.startswith("HATA") and "browser_open" in out


def test_background_work_never_blocks_foreground_actor():
    """Review fix: render / URL download go to _BG_ACTOR; element download and browser_* stay on _ACTOR."""
    import threading

    fg, bg = _FakeActor("fg"), _FakeActor(W.Rendered(url="https://o.com", metin="x"))
    old, old_bg = B._ACTOR, B._BG_ACTOR
    B._ACTOR, B._BG_ACTOR = fg, bg
    try:
        B.render_page("https://o.com")
        B.browser_download(element_id=4, hedef=str(_tmp()))
        B.browser_state()
    finally:
        B._ACTOR, B._BG_ACTOR = old, old_bg
    assert [c[0] for c in bg.calls] == ["render"] and [c[0] for c in fg.calls] == ["download", "state"]
    assert B._ACTOR is not B._BG_ACTOR

    # Two real actors = two worker threads: a long background job does not delay a foreground command.
    gate = threading.Event()
    a_fg, a_bg = B._BrowserActor(), B._BrowserActor()
    a_bg._handle = lambda action, kw: (gate.wait(5), "bg bitti")[1]
    a_fg._handle = lambda action, kw: "fg " + action
    t = threading.Thread(target=lambda: a_bg.call("render", _timeout=10))
    t.start()
    try:
        assert a_fg.call("state", _timeout=2) == "fg state"
    finally:
        gate.set()
        t.join(5)
        a_fg.close()
        a_bg.close()


def test_timed_out_command_is_dropped_not_run_late():
    """Review fix: a command whose caller timed out is skipped by the worker instead of running on a stale page."""
    import threading

    gate, ran = threading.Event(), []
    a = B._BrowserActor()

    def handle(action, kw):
        if action == "slow":
            gate.wait(5)
        ran.append(action)
        return action
    a._handle = handle
    t = threading.Thread(target=lambda: a.call("slow", _timeout=10))
    t.start()
    try:
        out = a.call("click", _timeout=0.2, element_id=1)
        assert out.startswith("TARAYICI ZAMAN AŞIMI") and "iptal" in out
    finally:
        gate.set()
        t.join(5)
    assert a.call("state", _timeout=5) == "state"
    a.close()
    assert ran == ["slow", "state"], ran


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
