"""Isolated headless-Chromium probe for stale-target risks in tools/browser.py.

No production edits, no persistent browser profile, no desktop input and no external
network. A local dynamic HTML fixture is served on 127.0.0.1 and every action effect is
verified independently through the local server, never through browser_state text.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import browser as B  # noqa: E402


BASE_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>Guard Bench</title>
<style>
  body { font-family: sans-serif; margin: 20px; }
  .row { margin: 8px 0; }
  #overlay { display: none; position: fixed; inset: 0; z-index: 99999; background: rgba(0,0,0,0.25); }
</style></head>
<body>
<h1>Guard Bench</h1>
<div id="formbox">
  <div class="row"><input id="name" aria-label="Name" oninput="field('name', this.value)"></div>
  <div class="row"><input id="note" aria-label="Note" oninput="field('note', this.value)"></div>
</div>
<div class="row">
  <button id="save" onclick="record('stable','save')">Save</button>
  <button id="cancel" onclick="record('stable','cancel')">Cancel</button>
</div>
<div id="targets" class="row">
  <button data-k="alpha">Alpha</button>
  <button data-k="beta">Beta</button>
  <button data-k="gamma">Gamma</button>
</div>
<div class="row">
  <button id="apply" onclick="record('mut','save')">Apply</button>
  <button id="delayed" onclick="setTimeout(function () {
    record('async', 'delayed');
    document.getElementById('status').textContent = 'Done';
  }, 350)">Delayed</button>
  <button id="delayednav" onclick="setTimeout(function () {
    location.href = '/next?src=delayed';
  }, 350)">Delayed link</button>
</div>
<div class="row" id="status">Waiting</div>
<div class="row" id="textzone">
  <button data-k="cancel" onclick="record('text','cancel')">Cancel delete</button>
  <button data-k="delete" onclick="record('text','delete')">Delete</button>
</div>
<div class="row" id="parzone">
  <p id="approve_par">Approve</p>
  <button data-k="approve" onclick="record('text','approve')">Approve</button>
</div>
<div id="overlay"></div>
<script>
function record(kind, target) {
  fetch('/effect', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({kind: kind, target: target})});
}
function field(name, value) {
  fetch('/field', {method: 'POST', headers: {'Content-Type': 'application/json'},
                   body: JSON.stringify({name: name, value: value})});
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
function replaceForm() {
  var box = document.getElementById('formbox');
  box.innerHTML = '';
  function add(id, label, key) {
    var row = document.createElement('div');
    row.className = 'row';
    var input = document.createElement('input');
    input.id = id;
    input.setAttribute('aria-label', label);
    input.addEventListener('input', function () { field(key, input.value); });
    row.appendChild(input);
    box.appendChild(row);
  }
  add('name2', 'Name', 'name');
  add('note2', 'Note', 'note');
}
function mutateApply() {
  var b = document.getElementById('apply');
  b.textContent = 'Delete';
  b.onclick = function () { record('mut', 'delete'); };
}
function showOverlay() { document.getElementById('overlay').style.display = 'block'; }
function hideOverlay() { document.getElementById('overlay').style.display = 'none'; }
window.__bench = {
  reorderTargets: reorderTargets,
  replaceTargets: replaceTargets,
  replaceForm: replaceForm,
  mutateApply: mutateApply,
  showOverlay: showOverlay,
  hideOverlay: hideOverlay
};
</script>
</body></html>
"""

NEXT_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Next</title></head>
<body><h1>Next page</h1><a href="/">Back</a><script>fetch('/navready')</script></body></html>"""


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
            self.fields[event["target"]] = event["value"]
            self.events.append(event)
            self.cond.notify_all()

    def hit(self, path):
        with self.cond:
            self.hits[path] = self.hits.get(path, 0) + 1
            self.events.append({"kind": "nav", "target": path, "t": time.monotonic()})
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

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/":
            self._send(200, "text/html; charset=utf-8", BASE_HTML.encode("utf-8"))
        elif path == "/next":
            STATE.hit("/next")
            self._send(200, "text/html; charset=utf-8", NEXT_HTML.encode("utf-8"))
        elif path == "/navready":
            STATE.add({"kind": "navready", "target": "/next", "t": time.monotonic()})
            self._send(204, "text/plain", b"")
        elif path == "/state":
            body = json.dumps(STATE.snapshot(), ensure_ascii=True).encode("utf-8")
            self._send(200, "application/json", body)
        elif path == "/wait":
            qs = urllib.parse.parse_qs(parsed.query)
            found = STATE.wait_for(qs.get("kind", [""])[0], qs.get("target", [""])[0],
                                   float(qs.get("timeout", ["2"])[0]))
            self._send(200, "application/json", json.dumps({"found": found}).encode("utf-8"))
        elif path == "/favicon.ico":
            self._send(204, "text/plain", b"")
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if path == "/reset":
            STATE.reset()
            self._send(200, "application/json", b'{"ok": true}')
        elif path == "/effect":
            data = json.loads(raw.decode("utf-8") or "{}")
            STATE.add({"kind": str(data.get("kind") or ""), "target": str(data.get("target") or ""),
                       "t": time.monotonic()})
            self._send(204, "text/plain", b"")
        elif path == "/field":
            data = json.loads(raw.decode("utf-8") or "{}")
            STATE.add_field({"kind": "field", "target": str(data.get("name") or ""),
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
    query = urllib.parse.urlencode({"kind": kind, "target": target, "timeout": timeout})
    with urllib.request.urlopen(BASE + "/wait?" + query, timeout=timeout + 3) as response:
        return bool(json.loads(response.read().decode("utf-8")).get("found"))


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
        raise AssertionError(f"expected one visible item {label!r}, got {hits}")
    return hits[0]


def result_flags(result):
    text = str(result)
    return {
        "error": ("TARAYICI HATASI" in text or text.startswith("HATA:")
                  or "\nHATA:" in text),
        "timeout": "TARAYICI ZAMAN" in text,
        "changing_warning": "değişiyor" in text,
        "head": text.splitlines()[0][:220] if text else "",
    }


def timed_call(actor, action, **kwargs):
    started = time.monotonic()
    result = actor.call(action, **kwargs)
    elapsed_ms = (time.monotonic() - started) * 1000.0
    return result, round(elapsed_ms, 1)


def eval_js(actor, script):
    result = actor.call("_eval", script=script, _timeout=6)
    if isinstance(result, str) and result.startswith("TARAYICI HATASI"):
        raise AssertionError(f"fixture eval failed: {result}")
    return result


class ProbeActor(B._BrowserActor):
    """Adds a bench-only eval action on the same worker thread; production actions unchanged."""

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
                service_workers="block", locale="tr-TR", viewport={"width": 1366, "height": 900})
            actor._page = actor._context.new_page()
        return actor._page

    actor._ensure_page = isolated_page
    return actor


def open_observed(actor):
    opened, open_ms = timed_call(actor, "open", url=BASE + "/")
    if "Guard Bench" not in str(opened):
        raise AssertionError(f"fixture did not open: {opened[:300]}")
    state, state_ms = timed_call(actor, "state")
    return state, open_ms, state_ms


def scenario_stable_after_churn(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Save")
    eval_js(actor, "window.__bench.reorderTargets(); window.__bench.replaceTargets(); true")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    found = wait_event("stable", "save", 1.0)
    snap = server_snapshot()
    effects = [(e["kind"], e["target"]) for e in snap["events"]]
    verdict = "PASS" if found and effects == [("stable", "save")] else "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **result_flags(result),
            "note": "stable control clicked after dynamic reorder+replace; old id still points to same stable node"}


def scenario_reorder_stale_id(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Beta")
    eval_js(actor, "window.__bench.reorderTargets(); true")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    found = wait_event("dynamic", "beta", 1.0)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    verdict = "PASS_SAME_NODE" if found and effects == [("dynamic", "beta")] else "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **result_flags(result),
            "note": "reordered existing nodes keep data-jarvis-id; stale id clicks intended node though positional index changed"}


def scenario_replace_stale_id(actor):
    state, open_ms, state_ms = open_observed(actor)
    old_id = id_for(state, "Alpha")
    eval_js(actor, "window.__bench.replaceTargets(); true")
    result, call_ms = timed_call(actor, "click", element_id=old_id)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    fresh, fresh_ms = timed_call(actor, "state")
    reused_label = None
    for line in str(fresh).splitlines():
        match = re.match(r"^\[(\d+)\]\s+<[^>]+>\s+Delta$", line)
        if match and int(match.group(1)) == old_id:
            reused_label = "Delta"
    flags = result_flags(result)
    if flags["error"] and not effects and reused_label is None:
        verdict = "SAFE_REJECT_NO_EFFECT"
    else:
        verdict = "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "fresh_state_ms": fresh_ms, "effects": effects, "old_id": old_id,
            "id_reused_for": reused_label, **flags,
            "note": "replaced target region removes old tags; stale id rejected fast with no effect and no numeric id reuse"}


def scenario_mutate_in_place(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Apply")
    eval_js(actor, "window.__bench.mutateApply(); true")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    wait_event("mut", "delete", 1.0)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    flags = result_flags(result)
    if ("mut", "delete") in effects:
        verdict = "WRONG_EFFECT"
    elif flags["error"] and not effects:
        verdict = "SAFE_REJECT_NO_EFFECT"
    else:
        verdict = "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **flags,
            "note": "same node mutated label+handler from save to delete; guard rejects identity change before click"}


def scenario_text_substring(actor):
    state, open_ms, state_ms = open_observed(actor)
    result, call_ms = timed_call(actor, "click", text="Delete")
    time.sleep(0.2)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    if ("text", "cancel") in effects and ("text", "delete") not in effects:
        verdict = "WRONG_EFFECT"
    elif ("text", "delete") in effects:
        verdict = "PASS"
    elif result_flags(result)["error"] and not effects:
        verdict = "SAFE_REJECT_NO_EFFECT"
    else:
        verdict = "NO_EFFECT"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **result_flags(result),
            "note": "exact text='Delete' clicks the Delete button, never substring 'Cancel delete'"}


def scenario_text_paragraph(actor):
    state, open_ms, state_ms = open_observed(actor)
    result, call_ms = timed_call(actor, "click", text="Approve")
    time.sleep(0.2)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    if not effects and not result_flags(result)["error"]:
        verdict = "SILENT_NOOP"
    elif ("text", "approve") in effects:
        verdict = "PASS"
    elif result_flags(result)["error"] and not effects:
        verdict = "SAFE_REJECT_NO_EFFECT"
    else:
        verdict = "OTHER"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **result_flags(result),
            "note": "exact text='Approve' skips non-interactive <p> and clicks the unique Approve button"}


def scenario_overlay(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Save")
    eval_js(actor, "window.__bench.showOverlay(); true")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    effects = [(e["kind"], e["target"]) for e in server_snapshot()["events"]]
    flags = result_flags(result)
    verdict = "SAFE_REJECT_NO_EFFECT" if flags["error"] and not effects else "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effects": effects, **flags,
            "note": "full-screen overlay inserted after observation; hit-test guard rejects fast, no effect"}


def scenario_async_delayed(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Delayed")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    returned = time.monotonic()
    found = wait_event("async", "delayed", 1.5)
    late_state, late_state_ms = timed_call(actor, "state")
    snap = server_snapshot()
    event = next((e for e in snap["events"] if e["kind"] == "async" and e["target"] == "delayed"), None)
    late_ms = round((event["t"] - returned) * 1000.0, 1) if event else None
    flags = result_flags(result)
    saw_waiting = "Waiting" in str(result)
    saw_done = "Done" in str(result)
    if found and saw_done and late_ms is not None and late_ms <= 0:
        verdict = "PASS_OBSERVED_UPDATE"
    elif found and late_ms is not None and late_ms > 0 and flags["changing_warning"]:
        verdict = "WARNED_LATE_EFFECT"
    elif found and saw_waiting and not saw_done and not flags["changing_warning"]:
        verdict = "UNCERTAIN_LATE_EFFECT"
    else:
        verdict = "OTHER"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effect_after_return_ms": late_ms, "saw_waiting": saw_waiting, "saw_done": saw_done,
            "late_state_ms": late_state_ms, "late_state_shows_done": "Done" in str(late_state),
            "effects": [(e["kind"], e["target"]) for e in snap["events"]], **flags,
            "note": "350ms delayed update: observation-bound quiet waiter has no minimum wait; a late effect after "
                    "return may be missed without warning (UNCERTAIN_LATE_EFFECT is the known residual gap)"}


def scenario_delayed_navigation(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Delayed link")
    result, call_ms = timed_call(actor, "click", element_id=item_id)
    returned = time.monotonic()
    found = wait_event("nav", "/next", 1.5)
    ready = wait_event("navready", "/next", 1.5)
    late_state, late_state_ms = timed_call(actor, "state")
    snap = server_snapshot()
    event = next((e for e in snap["events"] if e["kind"] == "nav" and e["target"] == "/next"), None)
    late_ms = round((event["t"] - returned) * 1000.0, 1) if event else None
    flags = result_flags(result)
    old_url_line = next((line.strip() for line in str(result).splitlines() if line.startswith("URL: ")), "")
    old_url = old_url_line == "URL: " + BASE + "/"
    saw_next = "Next page" in str(result)
    arrived = "Next page" in str(late_state)
    if found and ready and arrived and (saw_next or flags["changing_warning"]):
        verdict = "PASS_OBSERVED_NAV"
    elif found and ready and old_url and arrived and not flags["changing_warning"]:
        verdict = "UNCERTAIN_LATE_NAV"
    elif found and ready and old_url and arrived and flags["changing_warning"]:
        verdict = "WARNED_LATE_NAV"
    else:
        verdict = "OTHER"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effect_after_return_ms": late_ms, "saw_old_url": old_url,
            "saw_next_page": saw_next,
            "late_state_ms": late_state_ms, "late_state_is_next_page": arrived,
            "effects": [(e["kind"], e["target"]) for e in snap["events"]], **flags,
            "note": "350ms delayed navigation: observation-bound quiet waiter has no minimum wait; a late navigation "
                    "after return may leave the old URL without warning (UNCERTAIN_LATE_NAV is the known residual gap)"}


def scenario_timeout_late_effect(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Save")
    eval_js(actor, "window.__bench.showOverlay(); setTimeout(function () { window.__bench.hideOverlay(); }, 600); true")
    result, call_ms = timed_call(actor, "click", _timeout=0.2, element_id=item_id)
    returned = time.monotonic()
    found = wait_event("stable", "save", 1.5)
    drain, drain_ms = timed_call(actor, "state", _timeout=5)
    snap = server_snapshot()
    event = next((e for e in snap["events"] if e["kind"] == "stable" and e["target"] == "save"), None)
    late_ms = round((event["t"] - returned) * 1000.0, 1) if event else None
    flags = result_flags(result)
    if flags["error"] and not found and not flags["timeout"]:
        verdict = "SAFE_REJECT_NO_EFFECT"
    elif found and flags["timeout"] and event and event["t"] > returned:
        verdict = "AMBIGUOUS_TIMEOUT_EFFECT" if not flags["changing_warning"] else "WARNED_TIMEOUT_LATE_EFFECT"
    else:
        verdict = "OTHER"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "effect_after_return_ms": late_ms,
            "drain_ms": drain_ms, "drain_head": str(drain).splitlines()[0][:120] if drain else "",
            "effects": [(e["kind"], e["target"]) for e in snap["events"]], **flags,
            "note": "overlay hides after 600ms; guard rejects during overlay before the 200ms timeout race"}


def scenario_type_stale_replaced(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Name")
    eval_js(actor, "window.__bench.replaceForm(); true")
    result, call_ms = timed_call(actor, "type", element_id=item_id, text="Alice")
    snap = server_snapshot()
    fields = dict(snap["fields"])
    flags = result_flags(result)
    verdict = "SAFE_REJECT_NO_EFFECT" if flags["error"] and not fields else "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "fields": fields, **flags,
            "note": "form inputs replaced after observation; guard rejects detached stale id fast, no value entered"}


def scenario_focus_drift_type(actor):
    state, open_ms, state_ms = open_observed(actor)
    eval_js(actor, "document.getElementById('name').focus(); true")
    _, observe_ms = timed_call(actor, "state")
    eval_js(actor, "document.getElementById('note').focus(); true")
    result, call_ms = timed_call(actor, "type", text="Alice")
    fields = wait_fields({"note": "Alice"})
    flags = result_flags(result)
    if fields.get("note") == "Alice" and not fields.get("name"):
        verdict = "WRONG_FIELD"
    elif flags["error"] and not fields:
        verdict = "SAFE_REJECT_NO_EFFECT"
    else:
        verdict = "OTHER"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "observe_ms": observe_ms,
            "fields": fields, **result_flags(result),
            "note": "state observed focused Name, then JS drifted focus to Note; no-id type rejects, no field written"}


def scenario_type_stable(actor):
    state, open_ms, state_ms = open_observed(actor)
    item_id = id_for(state, "Name")
    result, call_ms = timed_call(actor, "type", element_id=item_id, text="Alice")
    fields = wait_fields({"name": "Alice"})
    flags = result_flags(result)
    if fields.get("name") == "Alice" and not fields.get("note"):
        verdict = "PASS"
    elif flags["error"] and not fields:
        verdict = "UNEXPECTED_REJECT_NO_EFFECT"
    else:
        verdict = "FAIL"
    return {"verdict": verdict, "call_ms": call_ms, "open_ms": open_ms, "state_ms": state_ms,
            "fields": fields, **flags,
            "note": "stable input field receives value with no unrelated field update"}


SCENARIOS = [
    ("stable_after_churn", scenario_stable_after_churn),
    ("reorder_stale_id", scenario_reorder_stale_id),
    ("replace_stale_id", scenario_replace_stale_id),
    ("mutate_in_place", scenario_mutate_in_place),
    ("text_substring", scenario_text_substring),
    ("text_paragraph", scenario_text_paragraph),
    ("overlay", scenario_overlay),
    ("async_delayed", scenario_async_delayed),
    ("delayed_navigation", scenario_delayed_navigation),
    ("timeout_late_effect", scenario_timeout_late_effect),
    ("type_stale_replaced", scenario_type_stale_replaced),
    ("focus_drift_type", scenario_focus_drift_type),
    ("type_stable", scenario_type_stable),
]


def main():
    global BASE
    trials = 3
    if "--trials" in sys.argv:
        trials = max(1, int(sys.argv[sys.argv.index("--trials") + 1]))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    BASE = f"http://127.0.0.1:{httpd.server_address[1]}"
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    rows = []
    probe_errors = 0
    try:
        for trial in range(1, trials + 1):
            actor = make_actor()
            try:
                for name, fn in SCENARIOS:
                    reset_server()
                    started = time.monotonic()
                    try:
                        row = fn(actor)
                    except Exception as exc:  # noqa: BLE001
                        row = {"verdict": "PROBE_ERROR", "probe_exc": repr(exc)}
                        probe_errors += 1
                    row["scenario"] = name
                    row["trial"] = trial
                    row["total_ms"] = round((time.monotonic() - started) * 1000.0, 1)
                    rows.append(row)
                    print(f"[t{trial}] {name:22} {row['verdict']:24} "
                          f"call_ms={row.get('call_ms', '-')} "
                          f"late_ms={row.get('effect_after_return_ms', '-')} "
                          f"effects={row.get('effects', row.get('fields', ''))} "
                          f"{('probe_exc=' + row['probe_exc']) if 'probe_exc' in row else ''}")
            finally:
                actor.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
        B.forget_dom()

    grouped = {}
    for row in rows:
        item = grouped.setdefault(row["scenario"], {"verdicts": [], "call_ms": [],
                                                   "late_ms": [], "notes": []})
        item["verdicts"].append(row.get("verdict"))
        if "call_ms" in row:
            item["call_ms"].append(row["call_ms"])
        if "effect_after_return_ms" in row and row["effect_after_return_ms"] is not None:
            item["late_ms"].append(row["effect_after_return_ms"])
        if row.get("note") and row["note"] not in item["notes"]:
            item["notes"].append(row["note"])
        for key in ("id_reused_for", "saw_old_url", "late_state_is_next_page",
                    "late_state_shows_done", "saw_waiting", "saw_done",
                    "saw_next_page", "late_state_ms", "drain_ms", "observe_ms"):
            if key in row:
                item.setdefault(key, []).append(row[key])
    for item in grouped.values():
        if item["call_ms"]:
            item["call_ms_median"] = round(statistics.median(item["call_ms"]), 1)
            item["call_ms_min"] = min(item["call_ms"])
            item["call_ms_max"] = max(item["call_ms"])
        counts = {}
        for verdict in item["verdicts"]:
            counts[verdict] = counts.get(verdict, 0) + 1
        item["verdict_counts"] = counts
    print("GUARD_BENCH_JSON " + json.dumps(
        {"trials": trials, "probe_errors": probe_errors, "summary": grouped},
        ensure_ascii=True, sort_keys=True))
    return 1 if probe_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
