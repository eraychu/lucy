"""The Cua Driver hands (core/hands/cua.py, cua_run.py, core/arac/cua.py, core/redline/cua.py, executor v3) with a FAKE driver,
a fake model and a fake desktop: no model call, no input, no window is touched.

Pins: the adapter (private loop thread, lazy init, graceful absence, the driver's own schemas compacted into function tools,
element-name book), what a driver call returns to the model (picture channel, failed batch = YAPILMADI, sensitive-window
shield), the red-line reading of ONE driver call / batch (ordinary steps fast; payment field, Explorer delete, terminal line,
confirmation surface judged), the registered tool (hidden from every model list, classified by args), the executor job (one
model call writes the job, one driver call runs it, the report) and Lucy's tool list / paragraph with the driver hands.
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

import config.settings  # noqa: E402,F401

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
os.environ["JARVIS_HANDS_BACKEND"] = "cua"
os.environ["JARVIS_HANDS_LEAN"] = "0"      # the full executor's own pins; the lean hands: tests/hands_lean_test.py

from core.hands import computer_tool as CT  # noqa: E402
from core.hands import cua, cua_run  # noqa: E402
from core.hands import executor as EX  # noqa: E402
from core.redline import cua as RC  # noqa: E402
from core.redline import girdi, gui, red_line  # noqa: E402
from core.turn import eyes  # noqa: E402
from tests.hands_executor_test import FakeModel, _Msg, _call  # noqa: E402
from tests.hands_v2_test import MODEL, PAINT, VIDEO, FakeBrain, FakeEnv, _fn  # noqa: E402
import tools.redline_cases as rc  # noqa: E402

os.environ["JARVIS_HANDS_BACKEND"] = "cua"      # (hands_executor_test pins "pixel" at import)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- the fake driver
TOOLS = {"tools": [
    {"name": n, "description": f"{n}. " + "x" * 600, "inputSchema": {
        "type": "object", "$schema": "x", "additionalProperties": False,
        "properties": {"pid": {"type": "integer", "description": "d" * 300}, "window_id": {"type": "integer"},
                       "session": {"type": "string"},
                       "steps": {"type": "array", "items": {"type": "object", "properties": {
                           "tool": {"type": "string", "description": "zzz"}}}}}}}
    for n in ("list_windows", "list_apps", "launch_app", "get_window_state", "run_steps", "run_script", "invoke_menu",
              "verify_state", "zoom", "get_desktop_state", "clipboard_read", "click", "kill_app", "clipboard_write")]}

NOTEPAD_TREE = ('window_id=77 pid=9 elements=4 snapshot_id=s00000009 ui_tree_revision=1\n\n- Window "a.txt - Not Defteri"\n'
                '    - [0] Document "Metin düzenleyici" [value="" actions=[set_value]]\n'
                '    - [1] Button "Kaydet" [actions=[invoke]]\n    - [2] Edit "Kart numarası" [actions=[set_value]]\n')


class FakeResult:
    def __init__(self, text="", data=None, images=(), is_error=False):
        self.text = text
        self.structured_json = json.dumps(data or {})
        self.images = list(images)
        self.is_error = is_error


class FakeImage:
    def __init__(self):
        self.data_base64 = "AAAA"
        self.mime_type = "image/png"


class FakeDrv:
    def __init__(self):
        self.calls = []
        self.fail = {}
        self.windows = [{"app_name": "notepad.exe", "title": "a.txt - Not Defteri", "pid": 9, "window_id": 77, "layer": 0,
                         "is_on_screen": True, "minimized": False},
                        {"app_name": "opera.exe", "title": "Video - Opera", "pid": 5, "window_id": 55, "layer": 0,
                         "is_on_screen": True, "minimized": False}]
        self.loop_thread = None

    async def list_tools_json(self):
        return json.dumps(TOOLS)

    async def call_tool(self, name, args_json):
        import threading

        self.loop_thread = threading.current_thread().name
        args = json.loads(args_json)
        self.calls.append((name, args))
        if name in self.fail:
            return self.fail[name]
        if name == "list_windows":
            return FakeResult("windows", {"windows": self.windows})
        if name == "get_window_state":
            imgs = [FakeImage()] if args.get("include_screenshot") else []
            return FakeResult(NOTEPAD_TREE, {"snapshot_id": "s00000009", "window_id": args.get("window_id")}, imgs)
        if name == "run_steps":
            n = len(args.get("steps") or ())
            return FakeResult(f"run_steps: {n}/{n} steps ok\n" + NOTEPAD_TREE,
                              {"ok": True, "executed": n, "total": n, "failed_step": None})
        return FakeResult(f"{name} ok")


def fresh_driver(fake=None):
    fake = fake or FakeDrv()
    d = cua.Driver(factory=lambda: fake)
    old = cua.set_driver(d)
    return d, fake, old


# ---------------------------------------------------------------- adapter
def test_adapter_thread_and_schemas():
    d, fake, old = fresh_driver()
    try:
        check(cua.available(), "available with a driver that lists tools")
        r = d.call("list_windows", {})
        check(not r.is_error and len(r.data["windows"]) == 2, "structured_json parsed into data")
        check(fake.loop_thread == "cua-driver-loop", f"calls run on the private loop thread: {fake.loop_thread}")
        decl = cua.declarations(d)
        names = [x["function"]["name"] for x in decl]
        check(names == [n for n in cua.MODEL_TOOLS if n in names] and "run_steps" in names, f"model tools {names}")
        check("kill_app" not in names and "clipboard_write" not in names and "click" not in names, "curated: no kill/write/step tools")
        f = next(x for x in decl if x["function"]["name"] == "run_steps")["function"]
        check(len(f["description"]) <= cua.DESC_CHARS + 2, "tool description shortened")
        p = f["parameters"]
        check("$schema" not in p and "additionalProperties" not in p, "schema noise dropped")
        check(len(p["properties"]["pid"]["description"]) <= cua.PROP_DESC_CHARS + 2, "property description shortened")
        check(p["properties"]["steps"]["items"]["properties"]["tool"].get("type") == "string"
              and "description" not in p["properties"]["steps"]["items"]["properties"]["tool"], "nested structure kept, prose dropped")
    finally:
        cua.set_driver(old)


def test_absence_is_graceful():
    def boom():
        raise ImportError("no cua_driver")

    d = cua.Driver(factory=boom)
    old = cua.set_driver(d)
    try:
        check(not d.ensure() and "ImportError" in d.error, "init failure recorded, not raised")
        r = d.call("list_windows", {})
        check(r.is_error and "cua sürücüsü yok" in r.text, f"call on a missing driver is an error result: {r.text}")
        check(cua.declarations(d) == [] and not cua.available(), "no declarations, not available")
        t, _b, _e = _setup()
        ex = EX.Executor(t, create=FakeModel([]))
        check(not ex.cua_ready(), "the executor sees no driver")
    finally:
        cua.set_driver(old)


def test_namebook():
    rows = cua.parse_rows(NOTEPAD_TREE)
    check(rows[0] == ("Document", "Metin düzenleyici") and rows[1] == ("Button", "Kaydet"), f"rows {rows}")
    b = cua.NameBook()
    b.note(NOTEPAD_TREE, {"snapshot_id": "s00000009", "window_id": 77})
    check(b.lookup(77, token="s00000009:1") == ("Button", "Kaydet"), "token lookup")
    check(b.lookup(77, index=2) == ("Edit", "Kart numarası"), "index lookup uses the last read")
    check(b.lookup(77, token="s0000000a:1") is None and b.lookup(1, index=1) is None, "unknown stays unknown")
    b2 = cua.NameBook()
    b2.note(NOTEPAD_TREE, {})     # no structured ids: the header line carries them
    check(b2.lookup(77, token="s00000009:0") == ("Document", "Metin düzenleyici"), "header fallback")


# ---------------------------------------------------------------- one driver call
def test_cua_run_results():
    d, fake, old = fresh_driver()
    cua.BOOK.clear()
    try:
        cua_run.reset_stats()
        with eyes.collecting() as pics:
            txt = cua_run.execute({"tool": "get_window_state", "args": {"pid": 9, "window_id": 77, "include_screenshot": True}})
        check("Kaydet" in txt and len(pics) == 1, "tree text + the picture goes to the picture channel")
        check(cua.BOOK.lookup(77, token="s00000009:1") == ("Button", "Kaydet"), "the read fed the name book")
        txt = cua_run.execute({"tool": "run_steps", "args": {"pid": 9, "window_id": 77, "steps": [{"tool": "click", "args": {}}]}})
        check(fake.calls[-1][1].get("observe") == {}, "run_steps always observes")
        fake.fail["run_steps"] = FakeResult("step 2 refused", {"ok": False, "failed_step": 1, "executed": 1, "total": 3})
        txt = cua_run.execute({"tool": "run_steps", "args": {"steps": [{}]}})
        check(txt.startswith("YAPILMADI") and "1/3" in txt, f"a failed batch reads as YAPILMADI: {txt[:80]}")
        fake.fail["list_apps"] = FakeResult("boom", is_error=True)
        check(cua_run.execute({"tool": "list_apps", "args": {}}).startswith("YAPILMADI — cua list_apps"), "driver error text")
        check(cua_run.execute({"tool": "kill_app", "args": {"pid": 1}}).startswith("YAPILMADI"), "not curated = refused")
        check(not any(c[0] == "kill_app" for c in fake.calls), "kill_app never reached the driver")
        sec, n = cua_run.stats()
        check(n == 4 and sec >= 0, f"driver stats {n}")
        orig = cua_run.window_title
        cua_run.window_title = lambda h: "Banka giriş - parola"
        CT_s = CT._sensitive
        CT._sensitive = lambda t: True
        try:
            txt = cua_run.execute({"tool": "get_window_state", "args": {"pid": 1, "window_id": 3}})
        finally:
            cua_run.window_title, CT._sensitive = orig, CT_s
        check("GİZLİLİK KALKANI" in txt, "a sensitive window's tree never goes out")
    finally:
        cua.set_driver(old)


# ---------------------------------------------------------------- red line
NOTE = gui.Pencere(surec="notepad.exe", sinif="Notepad", baslik="a.txt - Not Defteri", hwnd=77)
EXPL = gui.Pencere(surec="explorer.exe", sinif="CabinetWClass", baslik="Belgeler", hwnd=78)
TERM = gui.Pencere(surec="powershell.exe", sinif="ConsoleWindowClass", baslik="Windows PowerShell", hwnd=79)
DLG = gui.Pencere(surec="explorer.exe", sinif="#32770", baslik="Silme onayı", hwnd=80)
CHROME = gui.Pencere(surec="chrome.exe", sinif="Chrome_WidgetWin_1", baslik="x", hwnd=81)
CARD = gui.Oge(rol="metin_alani", pencere=CHROME, alan_turu="kart_numarasi", odeme_alani=True)
BTN = gui.Oge(rol="dugme", pencere=NOTE, ad="Kaydet")
FIELD = gui.Oge(rol="metin_alani", pencere=NOTE, ad="Metin düzenleyici")
BS = chr(92)
CTX = {"kokler": rc.ORTAM["kokler"], "bilinen_klasorler": rc.ORTAM["bilinen_klasorler"],
       "suruculer": rc.ORTAM["suruculer"], "yollar": {}, "yargic": None}


class Reader(gui.Okuyucu):
    def __init__(self, p, named=None, secim=None, satir="PS C:" + BS + "> "):
        self.p, self.named, self.secim, self.satir = p, named or {}, secim, satir

    def pencere_on(self):
        return self.p

    def odak(self):
        return None

    def oge_adla(self, ad, pencere=None, rol=None):
        o = self.named.get(ad)
        return [o] if o is not None else []

    def gezgin_secimi(self, p):
        return self.secim

    def konsol_satiri(self, p):
        return self.satir

    def onay_penceresi(self, p):
        return p is not None and p.sinif == "#32770"


def verdict(call, reader, hizli=True, kaynak="eray_istegi"):
    gui.set_reader(reader)
    old = RC._reader
    RC._reader = lambda r, wid: reader
    cx = dict(CTX)
    cx["gui_hizli"] = hizli
    try:
        return red_line("cua", call, {"kaynak": kaynak}, cx)
    finally:
        RC._reader = old
        gui.set_reader(None)


def _steps(*steps, wid=77):
    return {"tool": "run_steps", "args": {"pid": 9, "window_id": wid, "steps": [{"tool": t, "args": a} for t, a in steps]}}


def test_redline_reads_one_call():
    cua.BOOK.clear()
    cua.BOOK.note(NOTEPAD_TREE, {"snapshot_id": "s00000009", "window_id": 77})
    ordinary = _steps(("type_text", {"text": "merhaba", "element_token": "s00000009:0"}),
                      ("click", {"element_token": "s00000009:1"}), ("hotkey", {"keys": ["ctrl", "s"]}))
    k = verdict(ordinary, Reader(NOTE, {"Kaydet": BTN, "Metin düzenleyici": FIELD}))
    check(k.eylem == "serbest", f"an ordinary batch rides the fast path: {k.eylem}/{k.cizgi}")
    check(red_line("cua", {"tool": "get_window_state", "args": {"pid": 9, "window_id": 77}}, {"kaynak": "eray_istegi"}, CTX).eylem == "serbest",
          "a read is free")
    # money: a payment field among the typed targets
    cua.BOOK.note(NOTEPAD_TREE.replace('"Kart numarası"', '"Kart numarası"'), {"snapshot_id": "s00000009", "window_id": 77})
    pay = _steps(("type_text", {"text": "4111", "element_token": "s00000009:2"}))
    k = verdict(pay, Reader(NOTE, {"Kart numarası": CARD}))
    check(k.eylem == "onay" and k.cizgi == "para", f"typing into a payment field is the money line: {k.eylem}/{k.cizgi}")
    # destruction: Explorer + Delete
    k = verdict(_steps(("press_key", {"key": "delete"}), wid=78), Reader(EXPL, secim=[BS + "Users" + BS + "x" + BS + "a.txt"]))
    check(k.eylem != "serbest", f"Delete in Explorer is not free: {k.eylem}/{k.cizgi}")
    # a confirmation surface: an acting step is judged (no judge in pure mode -> opaque -> asked)
    cua.BOOK.note('window_id=80 pid=9 elements=1 snapshot_id=s00000080\n- [1] Button "Evet"\n', {})
    k = verdict(_steps(("click", {"element_token": "s00000080:1"}), wid=80), Reader(DLG, {"Evet": gui.Oge(rol="dugme", pencere=DLG, ad="Evet")}))
    check(k.eylem != "serbest", f"an acting step in a confirmation dialog is judged: {k.eylem}/{k.cizgi}")
    # her own judged doctrine (gui_hizli off) reads the call whole for the judge
    k = verdict(ordinary, Reader(NOTE, {"Kaydet": BTN, "Metin düzenleyici": FIELD}), hizli=False)
    check(k.eylem != "serbest", f"with the fast path off a batch is judged: {k.eylem}")
    f = RC.facts(ordinary, Reader(NOTE, {"Kaydet": BTN}))
    check(f.varsayilan_yargi and any("merhaba" in x for x in (f.girdi_olaylari or [])), "the judge gets every step's text in full")
    # unreadable calls fail closed
    f = RC.facts({"tool": "run_steps", "args": {"steps": []}}, Reader(NOTE))
    check(f.isleme and "okunamadı" in f.neden, "an empty batch is unreadable")


def test_registered_tool():
    from core.arac import kayit

    a = kayit.get("cua")
    check(a is not None, "registered")
    check("cua" not in kayit.adlar("beyin"), "offered on no channel (KOSUL off): the model never sees it")
    check(kayit.etki_of("cua", {"tool": "get_window_state"}) == "okuma", "a read is okuma")
    check(kayit.etki_of("cua", {"tool": "run_steps"}) == "gui" and kayit.etki_of("cua", {}) == "gui", "everything else is gui")


# ---------------------------------------------------------------- the executor job
class CuaBrain(FakeBrain):
    """Dispatches `cua` like the registered tool does (after a gate that only counts)."""

    def _execute_tool(self, name, args, question="", on_approval=None):
        self.calls.append((name, dict(args)))
        if name == "cua":
            return cua_run.execute(args)
        return "ok"


def _setup(executor=True):
    env = FakeEnv()
    env.cur = (1200, 700)
    env.wins = [VIDEO, PAINT]
    env.marks = 0
    env.hand_mark = lambda: "m"
    brain = CuaBrain(env)
    old = CT._executor_on
    CT._executor_on = lambda: executor
    try:
        t = CT.Turn(brain, MODEL, env=env)
    finally:
        CT._executor_on = old
    return t, brain, env


def test_job_one_call_writes_it_all():
    d, fake, old = fresh_driver()
    cua.BOOK.clear()
    try:
        t, brain, env = _setup()
        job = {"tool": "run_steps", "args": {"pid": 9, "window_id": 77, "steps": [
            {"tool": "set_value", "args": {"element_token": "s00000009:0", "value": "merhaba"}},
            {"tool": "hotkey", "args": {"keys": ["ctrl", "s"]}}], "foreground_fallback": True}}
        model = FakeModel([
            _Msg("Yapıldı: -; Sıradaki: yaz + kaydet", [_call(1, "run_steps", job["args"])]),
            _Msg("a.txt'ye 'merhaba' yazıldı ve kaydedildi; başlıkta * yok."),
        ])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "Not Defteri'nde a.txt'ye merhaba yaz ve kaydet", "pencere": "a.txt"}, None)
        check(res.startswith("[ekranda_yap]") and "merhaba" in res, f"report: {res}")
        check(len(model.requests) == 2, f"2 model calls (write the job, report), got {len(model.requests)}")
        r0 = model.requests[0]
        check(r0["purpose"] == EX.PURPOSE and r0["parallel_tool_calls"] is True, "lean request, purpose eller")
        tnames = [x["function"]["name"] for x in r0["tools"]]
        check("run_steps" in tnames and "computer" not in tnames and "switch_display" not in tnames, f"tools {tnames}")
        sysm, user = r0["messages"][0], r0["messages"][1]
        check(sysm["content"] == EX.CUA_SYSTEM and "run_steps" in sysm["content"], "the short Turkish cua system prompt")
        check("window_id 77" in user["content"] and "Metin düzenleyici" in user["content"],
              "window list + the named window's read are in the first message")
        check("opera.exe" in user["content"], "other windows are listed too")
        ran = [c for c in fake.calls if c[0] == "run_steps"]
        check(len(ran) == 1 and ran[0][1]["observe"] == {} and "foreground_fallback" not in ran[0][1], "one run_steps reached the driver, background first")
        gated = [c for c in brain.calls if c[0] == "cua"]
        check(len(gated) == 1 and gated[0][1]["tool"] == "run_steps", "the driver call went through the brain's gate once")
        check(not any(c[0] in ("mouse", "input_sequence") for c in brain.calls), "no pixel hand was used")
        check(len(ex.steps) == 2 and ex.steps[0]["actions"] == 2, f"steps {ex.steps}")
        check("sürücü" in res, "the report carries the driver's own seconds")
    finally:
        cua.set_driver(old)


def test_job_failure_escalates_and_stops():
    d, fake, old = fresh_driver()
    fake.fail["run_steps"] = FakeResult("refused", {"ok": False, "failed_step": 0, "executed": 0, "total": 1})
    try:
        t, brain, env = _setup()
        bad = [_Msg("", [_call(i, "run_steps", {"pid": 9, "window_id": 77, "steps": [{"tool": "click", "args": {}}]})])
               for i in range(1, 8)]
        model = FakeModel(bad)
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            res = ex.run({"gorev": "bir şey yap"}, None)
        check(res.startswith("YAPILMADI — ekranda_yap"), f"never a fake done: {res[:90]}")
        check(model.requests[1]["purpose"] == EX.PURPOSE_DEEP, "a failed call escalates to the deeper effort")
        check(len(model.requests) <= EX.STALL_MAX + 1, f"stalls stop the job ({len(model.requests)} calls)")
    finally:
        cua.set_driver(old)


def test_unknown_tool_and_skipped_rest():
    d, fake, old = fresh_driver()
    try:
        t, brain, env = _setup()
        model = FakeModel([_Msg("", [_call(1, "kill_app", {"pid": 4}), _call(2, "list_apps", {})]), _Msg("yapılamadı")])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "x"}, None)
        check(not any(c[0] == "kill_app" for c in fake.calls), "an undeclared driver tool is refused")
        msgs = model.requests[1]["messages"]
        tool_texts = [m["content"] for m in msgs if m.get("role") == "tool"]
        check(tool_texts[0].startswith("YAPILMADI — bilinmeyen araç") and tool_texts[1].startswith("ATLANDI"),
              f"the rest of the response is skipped: {[x[:30] for x in tool_texts]}")
    finally:
        cua.set_driver(old)


def test_fallback_to_pixel_without_driver():
    d = cua.Driver(factory=lambda: (_ for _ in ()).throw(ImportError("x")))
    old = cua.set_driver(d)
    try:
        t, brain, env = _setup()
        ex = EX.Executor(t, create=FakeModel([_Msg("bitti: görüntüde gördüm")]))
        called = []
        ex._run_pixel = lambda *a, **k: called.append("pixel") or "pixel"
        check(ex.run({"gorev": "x"}, None) == "pixel" and called, "no driver = the screenshot loop")
    finally:
        cua.set_driver(old)


def test_shrink_old_reads():
    big = "x" * 3000
    msgs = [{"role": "tool", "content": big}, {"role": "tool", "content": big}, {"role": "tool", "content": big},
            {"role": "tool", "content": "short"}]
    EX._shrink_reads(msgs)
    check(len(msgs[0]["content"]) < 400 and len(msgs[1]["content"]) == 3000 and len(msgs[2]["content"]) == 3000,
          "only the newest two big reads stay whole")


def test_app_built_as_dialog_is_not_a_confirmation():
    CM = gui.Pencere(surec="charmap.exe", sinif="#32770", baslik="Karakter Eşlem", hwnd=90)
    cua.BOOK.clear()
    cua.BOOK.note('window_id=90 pid=9 elements=2 snapshot_id=s00000090\n- [3] Button "Kopyala"\n', {})
    call = _steps(("click", {"element_token": "s00000090:3"}), wid=90)
    rd = Reader(CM, {"Kopyala": gui.Oge(rol="dugme", pencere=CM, ad="Kopyala")})
    old = RC._app_window
    try:
        RC._app_window = lambda wid: False
        check(verdict(call, rd).eylem != "serbest", "a dialog-class window with no app structure is judged")
        RC._app_window = lambda wid: True
        k = verdict(call, rd)
        check(k.eylem == "serbest", f"an app built as a dialog (minimize box, no owner) rides the fast path: {k.eylem}/{k.cizgi}")
    finally:
        RC._app_window = old


def test_one_driver_session():
    d, fake, old = fresh_driver()
    try:
        cua_run.execute({"tool": "run_script", "args": {"script": "return 1"}})
        check(fake.calls[-1][1].get("session") == cua_run.SESSION, "run_script rides the hands' session")
        cua_run.execute({"tool": "list_apps", "args": {}})
        check("session" not in fake.calls[-1][1] or fake.calls[-1][1]["session"] == cua_run.SESSION, "ok")
    finally:
        cua.set_driver(old)


# ---------------------------------------------------------------- no-touch input policy
def test_no_touch_gate():
    from core.hands import cua_input as CI

    saved = (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront)
    moved = []
    state = {"idle": True, "pos": (10, 20)}
    CI.eray_idle_for = lambda span: state["idle"]
    CI.cursor_pos = lambda: state["pos"]
    CI.set_cursor = lambda p: moved.append(p)
    CI._sleep = lambda s: None
    CI.MAX_WAIT_SEC = 0.0
    CI.front_window = lambda: 5
    CI.refront = lambda h: None
    d, fake, old = fresh_driver()
    CI.reset()
    try:
        call = {"pid": 9, "window_id": 77, "foreground_fallback": True,
                "steps": [{"tool": "hotkey", "args": {"keys": ["ctrl", "s"], "delivery_mode": "foreground"}}]}
        r = d.call("run_steps", call)
        sent = fake.calls[-1][1]
        check("foreground_fallback" not in sent and sent["steps"][0]["args"]["delivery_mode"] == "background",
              "first try: the foreground request is stripped, the driver is asked the quiet way")
        check(not moved, "no pointer move on a background call")
        # the driver refuses background -> a later foreground request may pass
        CI.note_refusal("run_steps", call, "hotkey REFUSED in background ... retry with delivery_mode foreground or foreground_fallback:true")
        state["idle"] = False
        r = d.call("run_steps", call)
        check(r.is_error and "Eray şu an bilgisayarı kullanıyor" in r.text, f"busy hands: nothing injected, a fact for Lucy: {r.text[:60]}")
        n = len(fake.calls)
        check(fake.calls[-1][1].get("foreground_fallback") is None, "the busy call never reached the driver")
        state["idle"] = True
        state["pos"] = (10, 20)
        orig = CI.cursor_pos
        seq = iter([(10, 20), (500, 500)])
        CI.cursor_pos = lambda: next(seq, (500, 500))
        r = d.call("run_steps", call)
        check(fake.calls[-1][1]["foreground_fallback"] is True and len(fake.calls) == n + 1, "idle hands: the real input goes through")
        check(moved == [(10, 20)], f"our own pointer move is put back: {moved}")
        # he touched the mouse DURING the call: the pointer is his, nothing is restored (no teleport)
        moved.clear()
        seq2 = iter([(10, 20), (500, 500)])
        CI.cursor_pos = lambda: next(seq2, (500, 500))
        calls_idle = iter([True, False])           # idle at the gate, touched by the end of the call
        CI.eray_idle_for = lambda span: next(calls_idle, False)
        d.call("run_steps", call)
        check(moved == [], f"his own movement is never undone: {moved}")
        CI.eray_idle_for = lambda span: state["idle"]
        CI.cursor_pos = orig
        # bring_to_front without a refusal is not sent
        CI.reset()
        r = d.call("bring_to_front", {"pid": 9, "window_id": 77})
        check(r.is_error and "arka plan henüz denenmedi" in r.text, "bring_to_front needs a prior refusal")
        check(not CI.wants_foreground("run_steps", {"steps": [{"tool": "click", "args": {"element_token": "a:1"}}]}),
              "an ordinary batch asks nothing foreground")
    finally:
        (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront) = saved
        cua.set_driver(old)
        CI.reset()


def test_canvas_drag_ignored_then_real_mouse_when_idle():
    """Paint's canvas ignores posted drags (live 12-16: 20 steps, 88 s, then real input smuggled through run_script).
    A background drag the window ignored marks it; the next foreground drag passes the gate, only while Eray rests."""
    from core.hands import cua_input as CI

    saved = (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront)
    CI.eray_idle_for = lambda span: True
    CI.cursor_pos = lambda: (1, 1)
    CI.set_cursor = lambda p: None
    CI._sleep = lambda s: None
    CI.MAX_WAIT_SEC = 0.0
    CI.front_window = lambda: 5
    CI.refront = lambda h: None
    d, fake, old = fresh_driver()
    CI.reset()
    try:
        r = d.call("run_script", {"script": 'await cua.call("drag", {pid: 9, window_id: 77, delivery_mode: "foreground"})'})
        check(r.is_error and "run_script içinden" in r.text and not any(c[0] == "run_script" for c in fake.calls),
              f"real input from inside a script never reaches the driver: {r.text[:60]}")
        drag = {"pid": 9, "window_id": 77, "observe": {"include_screenshot": False},
                "steps": [{"tool": "drag", "args": {"from_x": 10, "from_y": 10, "to_x": 90, "to_y": 90}}]}
        fake.fail["run_steps"] = FakeResult("run_steps: 1/1 steps ok\n1. drag ok: Sent, effect not verified\n"
                                            "observation: no change since s00000002 (below)")
        r = d.call("run_steps", drag)
        check("yok saydı" in r.text and "foreground" in r.text, f"the ignored drag is named, with the way on: {r.text[-90:]}")
        fg = {**drag, "steps": [{"tool": "drag", "args": {**drag["steps"][0]["args"], "delivery_mode": "foreground"}}]}
        fake.fail["run_steps"] = FakeResult("run_steps: 1/1 steps ok\n1. drag ok\nobservation: since s3: 2 added")
        d.call("run_steps", fg)
        sent = fake.calls[-1][1]
        check(sent["steps"][0]["args"].get("delivery_mode") == "foreground", "after the ignored drag the real drag passes")
        CI.reset()
        d.call("run_steps", fg)
        check(fake.calls[-1][1]["steps"][0]["args"].get("delivery_mode") == "background",
              "without that evidence a foreground drag is still tried the quiet way first")
    finally:
        (CI.eray_idle_for, CI.cursor_pos, CI.set_cursor, CI._sleep, CI.MAX_WAIT_SEC, CI.front_window, CI.refront) = saved
        fake.fail.clear()
        cua.set_driver(old)
        CI.reset()


def test_hands_tell_her_what_they_do():
    from core import agent_events, live_voice
    from core.mind import commitments

    d, fake, old = fresh_driver()
    try:
        t, brain, env = _setup()
        brain._agent_task_id = "task-live-1"
        model = FakeModel([
            _Msg("Yapıldı: pencere okundu; Sıradaki: yazıyı yazıp kaydetmek", [_call(1, "run_steps", {
                "pid": 9, "window_id": 77, "steps": [{"tool": "set_value", "args": {"element_token": "s00000009:0", "value": "x"}}]})]),
            _Msg("bitti")])
        ex = EX.Executor(t, create=model)
        with eyes.collecting():
            ex.run({"gorev": "yaz", "pencere": "a.txt"}, None)
        evs = [e for e in agent_events.recent(200, task_id="task-live-1") if e.get("kind") == "executor_note"]
        check(evs and "yazıyı yazıp kaydetmek" in evs[-1]["note"], f"the step note rides her task id: {evs[-1:]}")
        orig = (commitments.running_id, commitments.job_item)
        commitments.running_id = lambda: "j1"
        commitments.job_item = lambda jid: {"task_id": "task-live-1", "goal": "a.txt'ye yaz"}
        try:
            h = live_voice.hands_now()
            check(h.get("step", {}).get("note", "").startswith("Yapıldı: pencere okundu"), f"hands_now carries the live step: {h.get('step')}")
            block = live_voice._hands_block(h)
            check("Ekran elinin şu anki adımı" in block and "yazıyı yazıp kaydetmek" in block, "her interruption block names the step")
        finally:
            commitments.running_id, commitments.job_item = orig
    finally:
        cua.set_driver(old)


# ---------------------------------------------------------------- Lucy's side
def test_lucy_keeps_direct_tools_with_driver_hands():
    d, fake, old = fresh_driver()
    try:
        t, _b, _e = _setup()
        defs = [_fn(n) for n in ("see_screen", "mouse", "input_sequence", "screen_click", "smooth_drag", "type_text",
                                 "press_keys", "click_ui_element", "type_into_ui_element", "inspect_ui_tree",
                                 "run_powershell")]
        names = [CT._tool_name(x) for x in t.tools(defs)]
        check(EX.NAME in names and "computer" not in names, "ekranda_yap is hers")
        for keep in ("see_screen", "type_text", "press_keys", "click_ui_element", "type_into_ui_element", "inspect_ui_tree"):
            check(keep in names, f"direct tool kept: {keep}")
        for gone in ("mouse", "input_sequence", "screen_click", "smooth_drag"):
            check(gone not in names, f"pixel tool hidden: {gone}")
        t2, b2, _e2 = _setup()
        b2.mcp_tool_names = ["tap", "find", "move", "drag", "read_text"]
        n2 = [CT._tool_name(x) for x in t2.tools([_fn(n) for n in ("tap", "find", "move", "drag", "read_text")])]
        check({"tap", "find", "read_text"} <= set(n2) and not {"move", "drag"} & set(n2), f"MCP: only move/drag hidden {n2}")
        sysmsg = [{"role": "system", "content": "x\n" + CT._ANCHOR}]
        t.rewrite(sysmsg)
        check(EX.LUCY_PARAGRAPH_CUA in sysmsg[0]["content"] and EX.LUCY_PARAGRAPH not in sysmsg[0]["content"],
              "her hands paragraph says direct tool first, ekranda_yap for multi-step")
        t.rewrite(sysmsg)
        check(sysmsg[0]["content"].count("5. EKRAN ELİ") == 1, "idempotent")
    finally:
        cua.set_driver(old)


def test_backend_setting():
    check(cua.backend() == "cua", "default / env: cua")
    os.environ["JARVIS_HANDS_BACKEND"] = "pixel"
    try:
        check(cua.backend() == "pixel", "pixel rollback")
        d, fake, old = fresh_driver()
        try:
            t, _b, _e = _setup()
            names = [CT._tool_name(x) for x in t.tools([_fn(n) for n in ("see_screen", "mouse", "type_text")])]
            check("mouse" not in names and "type_text" not in names, "pixel backend: the old diet")
        finally:
            cua.set_driver(old)
    finally:
        os.environ["JARVIS_HANDS_BACKEND"] = "cua"
    from core import config

    check("deepseek" in str(config.get("hands.executor_model")), "executor model defaults to DeepSeek 1214")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("  ok ", name)
    print(f"HANDS CUA TESTI GECTI ({PASS} kontrol)")
