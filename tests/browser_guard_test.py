"""Isolated headless-Chromium regression tests for the production browser target guard.

Uses only a synthetic local loopback HTTP fixture and a private temporary Chromium
context (no persistent profile, no desktop input, no external network, no live APIs).
Action effects are verified on the local HTTP server, never inferred from page text.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import browser as B  # noqa: E402

HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>Guard Test</title>
<style>
  body { font-family: sans-serif; margin: 20px; }
  .row { margin: 8px 0; }
  .pe { pointer-events: none; }
  #overlay { display: none; position: fixed; inset: 0; z-index: 99999; background: rgba(0,0,0,0.25); }
</style></head>
<body>
<h1 id="heading">Guard Test</h1>
<div class="row">
  <button id="scrolltarget" onclick="record('scroll', 'target')">Scroll target</button>
</div>
<div id="formbox">
  <form id="form" onsubmit="event.preventDefault(); record('form', 'submit');">
    <div class="row"><input id="name" aria-label="Name" oninput="fieldInput('name', this.value)"></div>
    <div class="row"><input id="note" aria-label="Note" oninput="fieldInput('note', this.value)"></div>
    <button type="submit">Submit form</button>
  </form>
</div>
<div class="row">
  <button id="save" onclick="record('stable', 'save')">Save</button>
  <button id="cancel" onclick="record('stable', 'cancel')">Cancel</button>
  <button id="longlabel" onclick="record('long', 'click')">This is a deliberately long button label that must be shortened for display safety</button>
</div>
<div id="targets" class="row">
  <button data-k="alpha">Alpha</button>
  <button data-k="beta">Beta</button>
  <button data-k="gamma">Gamma</button>
</div>
<div class="row">
  <button id="apply" onclick="record('mut', 'save')">Apply</button>
  <button id="disabled" disabled onclick="record('blocked', 'disabled')">Disabled</button>
</div>
<div class="row"><button id="pbtn" class="pe" onclick="record('blocked', 'pointer')">Pointer none</button></div>
<div class="row" inert><button id="inertbtn" onclick="record('blocked', 'inert')">Inert</button></div>
<div class="row"><button id="gone" onclick="record('blocked', 'gone')">Gone</button></div>
<div class="row" id="textzone">
  <button data-k="cancel" onclick="record('text', 'cancel')">Cancel delete</button>
  <button data-k="delete" onclick="record('text', 'delete')">Delete</button>
</div>
<div class="row" id="parzone">
  <p id="approve_par">Approve</p>
  <button data-k="approve" onclick="record('text', 'approve')">Approve</button>
</div>
<div class="row" id="dupzone">
  <button onclick="record('dup', 'one')">Duplicate</button>
  <button onclick="record('dup', 'two')">Duplicate</button>
</div>
<div class="row">
  <button id="slow" onclick="setTimeout(function () {
    var end = Date.now() + 800;
    while (Date.now() < end) {}
    record('slow', 'late');
  }, 20)">Slow</button>
  <button id="delayed" onclick="setTimeout(function () {
    record('async', 'delayed');
    document.getElementById('status').textContent = 'Done';
  }, 350)">Delayed</button>
  <button id="delayednav" onclick="setTimeout(function () {
    location.href = '/next?src=delay#frag';
  }, 350)">Delayed link</button>
  <button id="redirect" onclick="setTimeout(function () {
    location.href = '/redirect';
  }, 150)">Redirect</button>
</div>
<div class="row" id="status">Waiting</div>
<div class="row"><a id="dl" href="/download">Download</a></div>
<div style="height: 3000px"></div>
<div id="overlay"></div>
<script>
function record(kind, target) {
  fetch('/effect', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({kind: kind, target: target})});
}
function fieldInput(name, value) {
  fetch('/field', {method: 'POST', headers: {'Content-Type': 'application/json'},
                   body: JSON.stringify({name: name, value: value})});
  if (name === 'name' && window.__driftAfterInput) {
    window.__driftAfterInput = false;
    document.getElementById('note').focus();
  }
}
document.getElementById('targets').addEventListener('click', function (e) {
  var b = e.target.closest('button');
  if (b && b.dataset.k) record('dynamic', b.dataset.k);
});
function reorderTargets() {
  var box = document.getElementById('targets');
  Array.from(box.children).reverse().forEach(function (el) { box.appendChild(el); });
}
function replaceTargets() {
  document.getElementById('targets').innerHTML =
    '<button data-k="delta">Delta</button><button data-k="epsilon">Epsilon</button>';
}
function cloneAlphaWithId(oldId) {
  var orig = document.querySelector('#targets button[data-k="alpha"]');
  orig.setAttribute('data-jarvis-id', String(oldId));
  var clone = orig.cloneNode(true);
  orig.replaceWith(clone);
}
function mutateApply() {
  var b = document.getElementById('apply');
  b.textContent = 'Remove';
  b.onclick = function () { record('mut', 'delete'); };
}
function replaceForm() {
  var box = document.getElementById('formbox');
  box.innerHTML = '';
  function add(id, label, key) {
    var row = document.createElement('div');
    row.className = 'row';
    var input = document.createElement('input');
    input.id = id;
    input.setAttribute('aria-label', label);
    input.addEventListener('input', function () { fieldInput(key, input.value); });
    row.appendChild(input);
    box.appendChild(row);
  }
  add('name2', 'Name', 'name');
  add('note2', 'Note', 'note');
}
function showOverlay() { document.getElementById('overlay').style.display = 'block'; }
function hideOverlay() { document.getElementById('overlay').style.display = 'none'; }
function removeGone() { var el = document.getElementById('gone'); if (el) el.remove(); }
function mutateDownload() {
  document.getElementById('dl').setAttribute('href', '/download?changed=1');
}
window.__test = {
  reorderTargets: reorderTargets,
  replaceTargets: replaceTargets,
  cloneAlphaWithId: cloneAlphaWithId,
  mutateApply: mutateApply,
  replaceForm: replaceForm,
  showOverlay: showOverlay,
  hideOverlay: hideOverlay,
  removeGone: removeGone,
  mutateDownload: mutateDownload
};
</script>
</body></html>
"""

NEXT_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Next</title></head>
<body><h1>Next page</h1><button id="save2" onclick="record('nav', 'save')">Save</button>
<script>function record(kind, target) {
  fetch('/effect', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({kind: kind, target: target})});
}</script></body></html>"""

LONG_LABEL = "This is a deliberately long button label that must be shortened for display safety"
LONG_DISPLAY = LONG_LABEL[:67] + "..."


class ServerState:
    def __init__(self):
        self.cond = threading.Condition()
        self.events = []
        self.fields = {}
        self.hits = {}

    def reset(self):
        with self.cond:
            self.events = []
            self.fields = {}
            self.hits = {}
            self.cond.notify_all()

    def add(self, event):
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def add_field(self, event):
        with self.cond:
            self.fields[event["name"]] = event["value"]
            self.events.append(event)
            self.cond.notify_all()

    def hit(self, path):
        with self.cond:
            self.hits[path] = self.hits.get(path, 0) + 1
            self.events.append({"kind": "hit", "target": path, "t": time.monotonic()})
            self.cond.notify_all()

    def snapshot(self):
        with self.cond:
            return {"events": list(self.events), "fields": dict(self.fields), "hits": dict(self.hits)}

    def wait_for(self, kind, target, timeout):
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                if any(e.get("kind") == kind and e.get("target") == target for e in self.events):
                    return True
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self.cond.wait(left)


STATE = ServerState()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, ctype, body, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/":
            self._send(200, "text/html; charset=utf-8", HTML.encode("utf-8"))
        elif path == "/next":
            STATE.hit("/next")
            self._send(200, "text/html; charset=utf-8", NEXT_HTML.encode("utf-8"))
        elif path == "/redirect":
            STATE.hit("/redirect")
            self._send(302, "text/plain", b"", {"Location": "/next?src=redir#frag"})
        elif path == "/download":
            STATE.hit("/download")
            self._send(200, "application/octet-stream", b"download-body",
                       {"Content-Disposition": 'attachment; filename="guard-test.txt"'})
        elif path == "/state":
            body = json.dumps(STATE.snapshot(), ensure_ascii=True).encode("utf-8")
            self._send(200, "application/json", body)
        elif path == "/favicon.ico":
            self._send(204, "text/plain", b"")
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if parsed.path == "/reset":
            STATE.reset()
            self._send(200, "application/json", b'{"ok": true}')
        elif parsed.path == "/effect":
            data = json.loads(raw.decode("utf-8") or "{}")
            STATE.add({"kind": str(data.get("kind") or ""), "target": str(data.get("target") or ""),
                       "t": time.monotonic()})
            self._send(204, "text/plain", b"")
        elif parsed.path == "/field":
            data = json.loads(raw.decode("utf-8") or "{}")
            STATE.add_field({"name": str(data.get("name") or ""),
                             "value": str(data.get("value") or ""), "t": time.monotonic()})
            self._send(204, "text/plain", b"")
        else:
            self._send(404, "text/plain", b"not found")


BASE = ""


def server_snapshot():
    with urllib.request.urlopen(BASE + "/state", timeout=4) as response:
        return json.loads(response.read().decode("utf-8"))


def reset_server():
    request = urllib.request.Request(BASE + "/reset", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=4) as response:
        response.read()


def wait_event(kind, target, timeout=1.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = server_snapshot()
        if any(e.get("kind") == kind and e.get("target") == target for e in snap["events"]):
            return True
        time.sleep(0.03)
    return False


def wait_fields(expected, timeout=1.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        fields = server_snapshot()["fields"]
        if all(fields.get(key) == value for key, value in expected.items()):
            return fields
        time.sleep(0.03)
    return server_snapshot()["fields"]


def id_for(state, label):
    hits = []
    for line in str(state).splitlines():
        match = re.match(r"^\[(\d+)\]\s+<[^>]+>\s+(.*?)(?:\s+->\s+.*)?$", line)
        if match and match.group(2).strip() == label:
            hits.append(int(match.group(1)))
    if len(hits) != 1:
        raise AssertionError(f"expected one visible item {label!r}, got {hits} in:\n{state[:1200]}")
    return hits[0]


def flags(result):
    text = str(result)
    return {
        "text": text,
        "error": ("TARAYICI HATASI" in text or text.startswith("HATA:") or "\nHATA:" in text),
        "timeout": "TARAYICI ZAMAN" in text,
        "changing_warning": "değişiyor" in text,
    }


def is_guard_error(result):
    info = flags(result)
    return info["error"] and "browser_state" in info["text"]


def timed_call(actor, action, **kwargs):
    started = time.monotonic()
    result = actor.call(action, **kwargs)
    return result, round((time.monotonic() - started) * 1000.0, 1)


def eval_js(actor, script):
    result = actor.call("_eval", script=script, _timeout=6)
    if isinstance(result, str) and result.startswith("TARAYICI HATASI"):
        raise AssertionError(f"fixture eval failed: {result}")
    return result


class ProbeActor(B._BrowserActor):
    def _handle(self, action, kwargs):
        if action == "_eval":
            page = self._ensure_page()
            return page.evaluate(kwargs["script"])
        return super()._handle(action, kwargs)


def make_actor():
    actor = ProbeActor(headed=False)

    def isolated_page():
        if actor._page is None:
            actor._context = actor._ensure_headless().new_context(
                service_workers="block", locale="tr-TR", accept_downloads=True,
                viewport={"width": 1366, "height": 900})
            actor._page = actor._context.new_page()
        return actor._page

    actor._ensure_page = isolated_page
    return actor


def open_home(actor):
    opened = actor.call("open", url=BASE + "/")
    if "Guard Test" not in str(opened):
        raise AssertionError(f"fixture did not open: {opened[:300]}")
    state = actor.call("state")
    if "Guard Test" not in str(state):
        raise AssertionError(f"fixture state missing: {state[:300]}")
    return state


CASES = []


def case(fn):
    CASES.append(fn)
    return fn


@case
def stale_region_replacement_and_fresh_id(actor):
    state = open_home(actor)
    old_id = id_for(state, "Alpha")
    eval_js(actor, "window.__test.replaceTargets(); true")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=old_id)
    time.sleep(0.12)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    assert is_guard_error(result), f"expected guarded HATA, got {result!r}"
    assert call_ms < 1000, f"stale rejection too slow: {call_ms}ms"
    assert effects == [], f"stale id had server effect: {effects}"
    fresh = actor.call("state")
    new_id = id_for(fresh, "Delta")
    assert new_id != old_id and new_id > old_id, f"id reuse: old={old_id} new={new_id}"
    reset_server()
    result2, call_ms2 = timed_call(actor, "click", element_id=new_id)
    assert wait_event("dynamic", "delta", 1.0), f"fresh id did not click Delta: {result2!r}"
    assert call_ms2 < 2000, f"fresh click too slow: {call_ms2}ms"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("dynamic", "delta")]


@case
def reorder_keeps_same_node_and_id(actor):
    state = open_home(actor)
    beta_id = id_for(state, "Beta")
    save_id = id_for(state, "Save")
    eval_js(actor, "window.__test.reorderTargets(); true")
    reset_server()
    result, _ = timed_call(actor, "click", element_id=beta_id)
    assert wait_event("dynamic", "beta", 1.0), f"reordered Beta not clicked: {result!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("dynamic", "beta")]
    fresh = actor.call("state")
    assert id_for(fresh, "Beta") == beta_id, "same live node should keep its id across reorder"
    assert id_for(fresh, "Save") == save_id, "same stable node should keep its id"
    eval_js(actor, "window.__test.reorderTargets(); window.__test.replaceTargets(); true")
    reset_server()
    result2, _ = timed_call(actor, "click", element_id=save_id)
    assert wait_event("stable", "save", 1.0), f"stable Save not clicked after churn: {result2!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("stable", "save")]


@case
def omitted_node_requires_fresh_snapshot_even_after_restore(actor):
    state = open_home(actor)
    target_id = id_for(state, "Scroll target")
    eval_js(actor, "window.scrollTo(0, 2500); true")
    actor.call("state")
    dom = B.last_dom()
    assert dom is not None, "scrolled state did not remember DOM"
    assert all(item.get("label") != "Scroll target" for item in dom.get("items", [])), \
        "scroll target should be omitted from scrolled snapshot"
    eval_js(actor, "window.scrollTo(0, 0); true")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=target_id)
    time.sleep(0.12)
    assert is_guard_error(result), f"omitted id should reject after restore: {result!r}"
    assert call_ms < 1000, f"omitted id rejection too slow: {call_ms}ms"
    assert server_snapshot()["events"] == [], "omitted id caused an effect before refresh"
    fresh = actor.call("state")
    refreshed_id = id_for(fresh, "Scroll target")
    assert refreshed_id == target_id, f"restored same node should keep id: {target_id}->{refreshed_id}"
    reset_server()
    result2, _ = timed_call(actor, "click", element_id=target_id)
    assert wait_event("scroll", "target", 1.0), f"freshly observed restored node did not click: {result2!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("scroll", "target")]


@case
def clone_with_same_data_id_rejected(actor):
    state = open_home(actor)
    alpha_id = id_for(state, "Alpha")
    save_id = id_for(state, "Save")
    eval_js(actor, f"window.__test.cloneAlphaWithId({alpha_id}); true")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=alpha_id)
    time.sleep(0.1)
    assert is_guard_error(result), f"expected guarded HATA, got {result!r}"
    assert call_ms < 1000, f"clone rejection too slow: {call_ms}ms"
    assert server_snapshot()["events"] == [], "cloned data-jarvis-id caused an effect"
    fresh = actor.call("state")
    new_alpha = id_for(fresh, "Alpha")
    assert new_alpha != alpha_id and new_alpha > alpha_id, f"cloned node must get new id: {alpha_id}->{new_alpha}"
    eval_js(actor, f"document.getElementById('save').setAttribute('data-jarvis-id', '{new_alpha}'); true")
    reset_server()
    result2, _ = timed_call(actor, "click", element_id=new_alpha)
    assert wait_event("dynamic", "alpha", 1.0), f"fresh Alpha id failed: {result2!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("dynamic", "alpha")]
    reset_server()
    result3, _ = timed_call(actor, "click", element_id=save_id)
    assert wait_event("stable", "save", 1.0), f"page data-jarvis-id hijacked Save: {result3!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("stable", "save")]


@case
def display_label_limit_70_keeps_full_identity(actor):
    state = open_home(actor)
    assert len(LONG_LABEL) > 70 and len(LONG_DISPLAY) == 70
    long_id = id_for(state, LONG_DISPLAY)
    dom = B.last_dom()
    assert dom is not None
    item = next(i for i in dom["items"] if i.get("id") == long_id)
    assert item["label"] == LONG_DISPLAY and len(item["label"]) == 70
    fresh = actor.call("state")
    assert id_for(fresh, LONG_DISPLAY) == long_id, "same long-labelled node changed id on re-observe"
    reset_server()
    result, _ = timed_call(actor, "click", element_id=long_id)
    assert wait_event("long", "click", 1.0), f"long-labelled id click failed: {result!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("long", "click")]
    reset_server()
    result2, _ = timed_call(actor, "click", text=LONG_LABEL)
    assert wait_event("long", "click", 1.0), f"full-label text click failed: {result2!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("long", "click")]


@case
def in_place_label_handler_mutation_rejected(actor):
    state = open_home(actor)
    apply_id = id_for(state, "Apply")
    eval_js(actor, "window.__test.mutateApply(); true")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=apply_id)
    time.sleep(0.1)
    assert is_guard_error(result), f"expected guarded HATA, got {result!r}"
    assert call_ms < 1000, f"mutation rejection too slow: {call_ms}ms"
    assert server_snapshot()["events"] == [], f"mutated node clicked: {server_snapshot()['events']}"
    fresh = actor.call("state")
    new_id = id_for(fresh, "Remove")
    assert new_id != apply_id and new_id > apply_id, f"mutated node id not renewed: {apply_id}->{new_id}"
    reset_server()
    result2, _ = timed_call(actor, "click", element_id=apply_id)
    time.sleep(0.08)
    assert is_guard_error(result2), f"old id should stay stale after re-observe: {result2!r}"
    assert server_snapshot()["events"] == [], "re-observe made the old mutated id clickable"
    reset_server()
    result3, _ = timed_call(actor, "click", element_id=new_id)
    assert wait_event("mut", "delete", 1.0), f"fresh Delete id failed: {result3!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("mut", "delete")]


@case
def overlay_disabled_inert_pointer_events_detached_fast_fail(actor):
    state = open_home(actor)
    save_id = id_for(state, "Save")
    disabled_id = id_for(state, "Disabled")
    inert_id = id_for(state, "Inert")
    pointer_id = id_for(state, "Pointer none")
    gone_id = id_for(state, "Gone")
    subcases = [
        ("disabled", disabled_id, lambda: None),
        ("inert", inert_id, lambda: None),
        ("pointer-events", pointer_id, lambda: None),
        ("covered", save_id, lambda: eval_js(actor, "window.__test.showOverlay(); true")),
    ]
    for name, target_id, setup in subcases:
        setup()
        reset_server()
        try:
            result, call_ms = timed_call(actor, "click", element_id=target_id)
        finally:
            if name == "covered":
                eval_js(actor, "window.__test.hideOverlay(); true")
        time.sleep(0.08)
        assert is_guard_error(result), f"{name}: expected guarded HATA, got {result!r}"
        assert call_ms < 1000, f"{name}: rejection too slow: {call_ms}ms"
        assert server_snapshot()["events"] == [], f"{name}: server effect occurred"
    eval_js(actor, "window.__test.removeGone(); true")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=gone_id)
    time.sleep(0.08)
    assert is_guard_error(result), f"detached: expected guarded HATA, got {result!r}"
    assert call_ms < 1000, f"detached: rejection too slow: {call_ms}ms"
    assert server_snapshot()["events"] == [], "detached: server effect occurred"


@case
def text_fallback_exact_unique_interactive_only(actor):
    open_home(actor)
    reset_server()
    result, _ = timed_call(actor, "click", text="Delete")
    assert wait_event("text", "delete", 1.0), f"Delete text click failed: {result!r}"
    time.sleep(0.1)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    assert effects == [("text", "delete")], f"substring/ambiguous text click affected wrong target: {effects}"
    reset_server()
    result2, _ = timed_call(actor, "click", text="Approve")
    assert wait_event("text", "approve", 1.0), f"Approve text click failed: {result2!r}"
    time.sleep(0.1)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    assert effects == [("text", "approve")], f"paragraph was clicked instead of button: {effects}"
    reset_server()
    result3, call_ms = timed_call(actor, "click", text="Duplicate")
    time.sleep(0.08)
    assert is_guard_error(result3), f"duplicate label should be rejected: {result3!r}"
    assert call_ms < 1000
    assert server_snapshot()["events"] == [], "duplicate label caused an effect"
    reset_server()
    result4, call_ms = timed_call(actor, "click", text="Approv")
    time.sleep(0.08)
    assert is_guard_error(result4), f"partial label should not match: {result4!r}"
    assert call_ms < 1000
    assert server_snapshot()["events"] == []


@case
def element_id_typing_and_replacement(actor):
    state = open_home(actor)
    name_id = id_for(state, "Name")
    eval_js(actor, "window.__test.replaceForm(); true")
    reset_server()
    result, call_ms = timed_call(actor, "type", element_id=name_id, text="Alice")
    time.sleep(0.1)
    assert is_guard_error(result), f"expected guarded HATA, got {result!r}"
    assert call_ms < 1000, f"replaced input rejection too slow: {call_ms}ms"
    assert server_snapshot()["fields"] == {}, f"stale input received value: {server_snapshot()['fields']}"
    fresh = actor.call("state")
    new_id = id_for(fresh, "Name")
    assert new_id != name_id and new_id > name_id, f"replaced input id reuse: {name_id}->{new_id}"
    reset_server()
    result2, _ = timed_call(actor, "type", element_id=new_id, text="Alice")
    fields = wait_fields({"name": "Alice"}, 1.2)
    assert fields.get("name") == "Alice" and fields.get("note") is None, f"fresh type failed: {fields} {result2!r}"


@case
def no_id_typing_requires_same_observed_focus(actor):
    open_home(actor)
    reset_server()
    result, _ = timed_call(actor, "type", text="NoFocus")
    time.sleep(0.08)
    assert is_guard_error(result), f"typing without observed focus should reject: {result!r}"
    assert server_snapshot()["fields"] == {}, "typing without observed focus wrote a field"
    eval_js(actor, "document.getElementById('name').focus(); true")
    state = actor.call("state")
    assert "Name" in str(state)
    eval_js(actor, "document.getElementById('note').focus(); true")
    result2, call_ms = timed_call(actor, "type", text="Alice")
    time.sleep(0.1)
    assert is_guard_error(result2), f"observed focus drift should reject: {result2!r}"
    assert call_ms < 1000, f"focus drift rejection too slow: {call_ms}ms"
    assert server_snapshot()["fields"] == {}, f"focus drift wrote another field: {server_snapshot()['fields']}"
    reset_server()
    eval_js(actor, "document.getElementById('name').focus(); true")
    actor.call("state")
    result3, _ = timed_call(actor, "type", text="Ivy", press_enter=True)
    fields = wait_fields({"name": "Ivy"}, 1.5)
    assert wait_event("form", "submit", 1.0), f"same observed focus did not submit: {result3!r}"
    assert fields.get("name") == "Ivy" and fields.get("note") is None, f"same-focus typing failed: {fields}"


@case
def element_id_focus_drift_never_types_elsewhere(actor):
    state = open_home(actor)
    name_id = id_for(state, "Name")
    eval_js(actor, "window.__driftAfterInput = true; true")
    reset_server()
    result, call_ms = timed_call(actor, "type", element_id=name_id, text="Alice", clear=False, press_enter=True)
    time.sleep(0.15)
    assert is_guard_error(result), f"focus drift during typing should reject: {result!r}"
    assert call_ms < 1000, f"typing drift rejection too slow: {call_ms}ms"
    fields = server_snapshot()["fields"]
    assert fields.get("note") is None, f"drift typed into Note: {fields}"
    assert not any(kind == "form" for kind, _ in [(e.get("kind"), e.get("target")) for e in server_snapshot()["events"]]), \
        "Enter was submitted after focus drift"
    eval_js(actor, "window.__driftAfterInput = true; true")
    reset_server()
    result2, _ = timed_call(actor, "type", element_id=name_id, text="Bob", clear=True, press_enter=True)
    time.sleep(0.15)
    assert is_guard_error(result2), f"focus drift before Enter should reject: {result2!r}"
    fields2 = server_snapshot()["fields"]
    assert fields2.get("note") is None, f"drift before Enter wrote Note: {fields2}"
    assert not any(e.get("kind") == "form" for e in server_snapshot()["events"]), \
        "Enter was submitted after drift before Enter"
    reset_server()
    result3, _ = timed_call(actor, "type", element_id=name_id, text="Bob", clear=True, press_enter=True)
    fields3 = wait_fields({"name": "Bob"}, 1.5)
    assert wait_event("form", "submit", 1.0), f"normal typing/Enter failed: {result3!r}"
    assert fields3.get("name") == "Bob" and fields3.get("note") is None, f"normal typing wrote wrong fields: {fields3}"


@case
def input_values_never_stored_in_state_or_snapshot(actor):
    state = open_home(actor)
    name_id = id_for(state, "Name")
    secret = "s3cr3t-typed-value-9481"
    result = actor.call("type", element_id=name_id, text=secret)
    assert wait_fields({"name": secret}, 1.0).get("name") == secret, f"secret not typed: {result!r}"
    state2 = actor.call("state")
    assert secret not in str(state2), "state output leaked input value"
    dom = B.last_dom()
    assert dom is not None, "state did not remember DOM"
    assert secret not in json.dumps(dom, ensure_ascii=False), "last_dom leaked input value"
    for item in dom["items"]:
        assert "value" not in item, f"remembered item contains input value field: {item}"
    assert "Input values" not in str(state2)


@case
def navigation_and_same_url_reload_never_reuse_ids(actor):
    state = open_home(actor)
    old_save = id_for(state, "Save")
    reset_server()
    actor.call("open", url=BASE + "/next")
    assert "Next page" in str(actor.call("state"))
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=old_save)
    time.sleep(0.1)
    assert is_guard_error(result), f"old id across navigation should reject: {result!r}"
    assert call_ms < 1000
    assert server_snapshot()["events"] == [], "stale id had effect after navigation"
    fresh = actor.call("state")
    new_save = id_for(fresh, "Save")
    assert new_save != old_save and new_save > old_save, f"id reused across navigation: {old_save}->{new_save}"
    result2, _ = timed_call(actor, "click", element_id=new_save)
    assert wait_event("nav", "save", 1.0), f"fresh id after navigation failed: {result2!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("nav", "save")]
    actor.call("open", url=BASE + "/")
    state2 = actor.call("state")
    old_reload = id_for(state2, "Save")
    reset_server()
    actor.call("open", url=BASE + "/")
    reset_server()
    result3, call_ms = timed_call(actor, "click", element_id=old_reload)
    time.sleep(0.1)
    assert is_guard_error(result3), f"old id across same-url reload should reject: {result3!r}"
    assert call_ms < 1000
    assert server_snapshot()["events"] == []
    fresh2 = actor.call("state")
    new_reload = id_for(fresh2, "Save")
    assert new_reload != old_reload and new_reload > old_reload, \
        f"id reused across same-url reload: {old_reload}->{new_reload}"
    reset_server()
    result4, _ = timed_call(actor, "click", element_id=new_reload)
    assert wait_event("stable", "save", 1.0), f"fresh id after reload failed: {result4!r}"
    assert [(e["kind"], e["target"]) for e in server_snapshot()["events"]] == [("stable", "save")]


@case
def timeout_queued_cancelled_vs_inflight_warning(actor):
    state = open_home(actor)
    slow_id = id_for(state, "Slow")
    reset_server()
    result, call_ms = timed_call(actor, "click", element_id=slow_id, _timeout=0.2)
    returned = time.monotonic()
    assert flags(result)["timeout"], f"expected timeout message, got {result!r}"
    assert "başlatıldı" in str(result) and "sonradan gerçekleşebilir" in str(result), \
        f"in-flight timeout message missing effect warning: {result!r}"
    assert "browser_state" in str(result) and "otomatik yeniden deneme" in str(result), \
        f"in-flight timeout message missing verify/no-retry advice: {result!r}"
    assert "iptal" not in str(result), f"in-flight timeout wrongly says cancelled: {result!r}"
    assert call_ms < 350, f"caller timeout returned too late: {call_ms}ms"
    found = wait_event("slow", "late", 2.5)
    assert found, f"in-flight action did not finish on server: {result!r}"
    event = next(e for e in server_snapshot()["events"] if e["kind"] == "slow" and e["target"] == "late")
    assert event["t"] > returned, "in-flight effect should land after caller returned"
    time.sleep(1.2)
    events = [e for e in server_snapshot()["events"] if e["kind"] == "slow"]
    assert len(events) == 1, f"timeout auto-retried or duplicated effect: {events}"
    actor.call("state", _timeout=5)
    reset_server()
    started = {}
    worker = threading.Thread(target=lambda: started.update(
        result=actor.call("click", element_id=slow_id, _timeout=5)), daemon=True)
    worker.start()
    time.sleep(0.18)
    assert worker.is_alive(), "slow action finished before queued timeout probe"
    queued, q_ms = timed_call(actor, "state", _timeout=0.05)
    assert flags(queued)["timeout"], f"queued call should time out: {queued!r}"
    assert "iptal" in str(queued) and "browser_state" in str(queued), \
        f"queued timeout message missing cancellation/verify advice: {queued!r}"
    assert "başlatıldı" not in str(queued), f"queued timeout wrongly marked started: {queued!r}"
    assert q_ms < 300, f"queued timeout returned too late: {q_ms}ms"
    worker.join(timeout=4.0)
    assert not worker.is_alive(), "background slow action did not finish"
    wait_event("slow", "late", 2.0)


@case
def element_id_download_guard(actor):
    state = open_home(actor)
    dl_id = id_for(state, "Download")
    eval_js(actor, "window.__test.mutateDownload(); true")
    reset_server()
    with tempfile.TemporaryDirectory() as tmp:
        result, call_ms = timed_call(actor, "download", element_id=dl_id, hedef_dir=tmp, _timeout=7)
        time.sleep(0.15)
        snap = server_snapshot()
        assert is_guard_error(result), f"stale download should reject with HATA: {result!r}"
        assert call_ms < 1000, f"stale download rejection too slow: {call_ms}ms"
        assert snap["hits"].get("/download") is None, f"stale download hit endpoint: {snap['hits']}"
        assert list(Path(tmp).iterdir()) == [], "stale download saved a file"
        fresh = actor.call("state")
        new_id = id_for(fresh, "Download")
        assert new_id != dl_id and new_id > dl_id, f"mutated download id reuse: {dl_id}->{new_id}"
        reset_server()
        result2, _ = timed_call(actor, "download", element_id=new_id, hedef_dir=tmp, _timeout=7)
        assert "İNDİRİLDİ" in str(result2), f"fresh download failed: {result2!r}"
        files = list(Path(tmp).iterdir())
        assert len(files) == 1 and files[0].read_bytes() == b"download-body", \
            f"downloaded file content mismatch: {files}"
        assert server_snapshot()["hits"].get("/download") == 1, "fresh download did not hit endpoint once"


@case
def delayed_update_after_return_requires_reobserve(actor):
    state = open_home(actor)
    delayed_id = id_for(state, "Delayed")
    reset_server()
    result, _ = timed_call(actor, "click", element_id=delayed_id)
    returned = time.monotonic()
    found = wait_event("async", "delayed", 1.2)
    snap = server_snapshot()
    event = next(e for e in snap["events"] if e["kind"] == "async")
    assert found, "delayed fixture effect never ran"
    if event["t"] <= returned:
        assert "Done" in str(result), "observed update did not appear in returned state"
    else:
        assert "Waiting" in str(result) and "Done" not in str(result), \
            f"returned before async effect but state is not the pre-effect page: {result!r}"
        late = actor.call("state")
        assert "Done" in str(late), f"explicit re-observe after late update did not see Done: {late!r}"
    assert len([e for e in snap["events"] if e["kind"] == "async"]) == 1, "guard retried the action"


@case
def observation_wait_text_and_url_exact_match(actor):
    state = open_home(actor)
    delayed_id = id_for(state, "Delayed")
    reset_server()
    clicked, _ = timed_call(actor, "click", element_id=delayed_id)
    waited, wait_ms = timed_call(actor, "state", wait_text="Done", timeout_ms=2500)
    snap = server_snapshot()
    assert "GÖZLEM BEKLEMESİ: EŞLEŞTİ" in str(waited), f"text wait did not report match: {waited!r}"
    assert "Done" in str(waited) and "URL: " + BASE + "/" in str(waited), \
        f"matched state missing final URL/text: {waited!r}"
    assert "GÖZLEM BEKLEMESİ" not in str(clicked), f"plain action output got wait status: {clicked!r}"
    events = [(e["kind"], e["target"]) for e in snap["events"]]
    assert events == [("async", "delayed")], f"wait duplicated or lost delayed effect: {events}"
    assert wait_ms >= 0 and wait_ms < 2500, f"text wait timing out of bounds: {wait_ms}ms"
    plain = actor.call("state")
    assert "GÖZLEM BEKLEMESİ" not in plain and "Done" in plain, f"plain reobserve changed: {plain!r}"
    assert len([e for e in server_snapshot()["events"] if e["kind"] == "async"]) == 1, \
        "plain reobserve re-ran an action"

    state = open_home(actor)
    link_id = id_for(state, "Delayed link")
    reset_server()
    timed_call(actor, "click", element_id=link_id)
    nav, nav_ms = timed_call(actor, "state", wait_url="/next?src=delay#frag",
                             wait_text="Next page", timeout_ms=3000)
    assert "GÖZLEM BEKLEMESİ: EŞLEŞTİ" in str(nav), f"URL wait did not match: {nav!r}"
    assert "Next page" in str(nav), f"matched navigation state missing page text: {nav!r}"
    assert "URL: " + BASE + "/next?src=delay#frag" in str(nav), \
        f"matched URL is not exact query+fragment: {nav!r}"
    assert nav_ms < 3000, f"navigation wait timing out of bounds: {nav_ms}ms"
    hits = server_snapshot()["hits"]
    assert hits.get("/next") == 1, f"navigation wait retried navigation: {hits}"
    assert (B._wait_url_matches(BASE + "/next?src=delay#frag", "/next?src=delay#frag")
            and B._wait_url_matches(BASE + "/next?src=delay#frag", BASE + "/next?src=delay#frag")
            and B._wait_url_matches(BASE + "/next", "/next")
            and B._wait_url_matches(BASE + "/next", ""))
    assert not B._wait_url_matches(BASE + "/next?src=delay#frag", "/next")
    assert not B._wait_url_matches(BASE + "/next?src=delay#frag", "/next?src=delay")
    assert not B._wait_url_matches(BASE + "/next?x=1", BASE + "/next")
    assert not B._wait_url_matches(BASE + "/next/", "/next")


@case
def observation_wait_survives_redirect_context_loss(actor):
    state = open_home(actor)
    redirect_id = id_for(state, "Redirect")
    reset_server()
    timed_call(actor, "click", element_id=redirect_id)
    waited, wait_ms = timed_call(actor, "state", wait_url="/next?src=redir#frag",
                                 wait_text="Next page", timeout_ms=3500)
    assert "GÖZLEM BEKLEMESİ: EŞLEŞTİ" in str(waited), f"redirect wait failed: {waited!r}"
    assert "URL: " + BASE + "/next?src=redir#frag" in str(waited), \
        f"redirect final URL mismatch: {waited!r}"
    assert "Next page" in str(waited), f"redirect final text missing: {waited!r}"
    assert wait_ms < 3500, f"redirect wait timing out of bounds: {wait_ms}ms"
    hits = server_snapshot()["hits"]
    assert hits.get("/redirect") == 1 and hits.get("/next") == 1, \
        f"redirect chain hit server unexpectedly: {hits}"
    wrong, wrong_ms = timed_call(actor, "state", wait_url="/next?src=redir",
                                 wait_text="NeverThere", timeout_ms=220)
    assert "GÖZLEM BEKLEMESİ: ZAMAN AŞIMI" in str(wrong), \
        f"URL prefix/fragment mismatch falsely matched: {wrong!r}"
    assert "EŞLEŞTİ" not in str(wrong) and 180 <= wrong_ms < 1500, \
        f"timeout wait behaved unexpectedly: {wrong_ms}ms {wrong!r}"
    assert "NeverThere" not in json.dumps(B.last_dom(), ensure_ascii=False)


@case
def observation_wait_timeout_cancel_and_closed_page(actor):
    state = open_home(actor)
    delayed_id = id_for(state, "Delayed")
    reset_server()
    timed_call(actor, "click", element_id=delayed_id)
    missed, missed_ms = timed_call(actor, "state", wait_text="NeverThere", timeout_ms=260)
    assert "GÖZLEM BEKLEMESİ: ZAMAN AŞIMI" in str(missed), f"missing condition matched: {missed!r}"
    assert "EŞLEŞTİ" not in str(missed), f"timeout output claims match: {missed!r}"
    assert "browser_state" in str(missed), f"timeout advice missing verification hint: {missed!r}"
    assert 220 <= missed_ms < 2000, f"wait timeout bounds failed: {missed_ms}ms"
    assert wait_event("async", "delayed", 1.2), "delayed fixture effect never ran after timeout wait"
    assert len([e for e in server_snapshot()["events"] if e["kind"] == "async"]) == 1, \
        "timeout wait duplicated or cancelled delayed effect unexpectedly"
    dom_text = json.dumps(B.last_dom(), ensure_ascii=False)
    assert "NeverThere" not in dom_text, "wait condition leaked into last_dom"
    assert set(B.last_dom()) == {"url", "title", "items", "frames"}, \
        f"last_dom shape changed: {sorted(B.last_dom())}"

    event = threading.Event()
    event.set()
    calls = []
    original_actor = B._ACTOR

    class RecordingActor:
        def call(self, action, **kwargs):
            calls.append((action, kwargs))
            return "should not enqueue"

    try:
        B._ACTOR = RecordingActor()
        pre = B.browser_state(wait_text="Done", cancel_event=event)
    finally:
        B._ACTOR = original_actor
    assert "İPTAL EDİLDİ" in pre and "bekleme başlatılmadı" in pre, \
        f"pre-cancelled wait did not short-circuit: {pre!r}"
    assert calls == [], f"pre-cancelled wait still enqueued actor work: {calls}"

    reset_server()
    timer = threading.Timer(0.25, event.set)
    timer.start()
    try:
        cancelled, cancel_ms = timed_call(actor, "state", wait_text="NeverThere",
                                          timeout_ms=5000, cancel_event=event)
    finally:
        timer.cancel()
    assert "GÖZLEM BEKLEMESİ: İPTAL EDİLDİ" in str(cancelled), \
        f"in-flight wait cancellation not reported: {cancelled!r}"
    assert "EŞLEŞTİ" not in str(cancelled) and cancel_ms < 1800, \
        f"cancelled wait did not return promptly: {cancel_ms}ms"
    assert server_snapshot()["events"] == [], "cancelled wait caused a server effect"

    class ClosingPage:
        def __init__(self):
            self.closed = False

        def is_closed(self):
            return self.closed

    page = ClosingPage()
    original_snapshot = actor._snapshot_dom
    snap_data = {"url": BASE + "/", "title": "Guard Test", "items": [], "frames": []}

    def snapshot_then_close(_page):
        page.closed = True
        return dict(snap_data)

    actor._snapshot_dom = snapshot_then_close
    try:
        closed = actor._wait_state(page, "NeverThere", "", 1000, None)
    finally:
        actor._snapshot_dom = original_snapshot
    assert "GÖZLEM BEKLEMESİ: BELİRSİZ" in closed and "sayfa kapandı" in closed, \
        f"closed page wait did not report uncertainty: {closed!r}"
    assert "EŞLEŞTİ" not in closed and "Guard Test" in closed, \
        f"closed page output lost last observed state or falsely matched: {closed!r}"

    class AlreadyClosedPage:
        def is_closed(self):
            return True

    closed_empty = actor._wait_state(AlreadyClosedPage(), "Done", "", 1000, None)
    assert "GÖZLEM BEKLEMESİ: BELİRSİZ" in closed_empty and "sayfa kapandı" in closed_empty, \
        f"already-closed page wait did not report uncertainty: {closed_empty!r}"
    assert "EŞLEŞTİ" not in closed_empty


@case
def observation_wait_cancel_event_plumbing(actor):
    from core.arac import tarayici
    from core import brain_exec
    from unittest.mock import patch

    event = threading.Event()
    seen = {}

    class FakeBeyin:
        def _dispatch_legacy(self, name, arguments, question="", **kwargs):
            seen["legacy"] = (name, dict(arguments), question, kwargs)
            return "legacy-ok"

    class FakeBaglam:
        beyin = FakeBeyin()
        question = "q"
        cancel_event = event

    result = tarayici._eski("browser_state")({"wait_text": "Done"}, FakeBaglam())
    assert result == "legacy-ok", f"adapter did not return legacy result: {result!r}"
    name, args, question, kwargs = seen["legacy"]
    assert (name, args, question) == ("browser_state", {"wait_text": "Done"}, "q")
    assert kwargs.get("cancel_event") is event, f"adapter dropped cancel_event: {kwargs}"

    captured = {}

    class FakeExecutor:
        _browser_lock = threading.Lock()
        _turn_cancel = event

    def fake_browser_state(**kwargs):
        captured.update(kwargs)
        return "state-ok"

    with patch.object(brain_exec, "browser_state", fake_browser_state):
        out = brain_exec.ToolExecutorMixin._dispatch_legacy(
            FakeExecutor(), "browser_state",
            {"wait_text": "Done", "wait_url": "/next", "timeout_ms": 450},
            "q", cancel_event=event)
    assert out == "state-ok", f"dispatch did not return state result: {out!r}"
    assert captured == {"wait_text": "Done", "wait_url": "/next", "timeout_ms": 450,
                        "cancel_event": event}, f"dispatch did not forward wait args: {captured}"

    event2 = threading.Event()
    FakeExecutor._turn_cancel = event2
    captured.clear()
    with patch.object(brain_exec, "browser_state", fake_browser_state):
        brain_exec.ToolExecutorMixin._dispatch_legacy(
            FakeExecutor(), "browser_state", {"timeout_ms": "500"}, "q")
    assert captured == {"wait_text": "", "wait_url": "", "timeout_ms": "500",
                        "cancel_event": event2}, f"dispatch fallback cancel_event wrong: {captured}"


def main():
    global BASE
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    BASE = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    failures = []
    actor = make_actor()
    try:
        for fn in CASES:
            reset_server()
            started = time.monotonic()
            try:
                fn(actor)
            except Exception as exc:  # noqa: BLE001
                failures.append((fn.__name__, repr(exc)))
                print(f"FAIL {fn.__name__}: {exc!r}")
            else:
                elapsed = round((time.monotonic() - started) * 1000.0, 1)
                print(f"PASS {fn.__name__} ({elapsed}ms)")
    finally:
        try:
            actor.close()
        except Exception:  # noqa: BLE001, S110
            pass
        httpd.shutdown()
        httpd.server_close()
        B.forget_dom()
    if failures:
        print(f"{len(failures)} failed, {len(CASES) - len(failures)} passed")
        return 1
    print(f"{len(CASES)} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
