"""Opt-in independent readbacks for desktop_probe. No global input, personal profile or arbitrary target."""

import json
import subprocess
import tempfile
import time
from pathlib import Path


def forms(labels, source, key, value, target, expected):
    from tools import uia_hands as u

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "fields").write_text(json.dumps([list(labels.values()), source]), encoding="utf-8")
        script = r"""
Add-Type -AssemblyName System.Windows.Forms
$fields=Get-Content -LiteralPath fields -Encoding UTF8 -Raw | ConvertFrom-Json
$a=New-Object Windows.Forms.Form
$b=New-Object Windows.Forms.Form
$a.Text='Lucy temporary destination'
$b.Text='Lucy temporary source'
$a.Width=660
$a.Height=420
$i=0
foreach($label in $fields[0]){
 $c=New-Object Windows.Forms.TextBox
 $c.AccessibleName=$label
 $c.Top=30*($i%10)
 $c.Left=210*[math]::Floor($i/10)
 $c.Width=200
 $c.Text='keep'+$i
 $a.Controls.Add($c)
 $i++
}
$s=New-Object Windows.Forms.TextBox
$s.AccessibleName='Etiket'
$s.Text=$fields[1]
$b.Controls.Add($s)
$a.add_Shown({if($s.Text){$b.Show()}; Set-Content handles ($a.Handle.ToString()+','+$b.Handle.ToString())})
$t=New-Object Windows.Forms.Timer
$t.Interval=60
$t.add_Tick({if(Test-Path end){@($s.Text)+@($a.Controls|ForEach-Object {$_.Text})|Set-Content result -Encoding UTF8; $b.Close();$a.Close()}})
$t.Start()
[Windows.Forms.Application]::Run($a)
"""
        p = subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            cwd=root,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if (root / "handles").exists() and (root / "handles").stat().st_size:
                    break
                time.sleep(0.05)
            dest, src = map(int, (root / "handles").read_text().strip().split(","))
            if source:

                def read():
                    be = u.BACKEND
                    obj, _ = be.resolve("Etiket", hex(src), True)
                    if not obj or obj.pid != p.pid or obj.root_hwnd != src:
                        return None
                    return be.read_state(obj, be.patterns(obj.elem)).get("value")

                done, actual, exc = u.BACKEND.call(read, 1)
                if not done or exc or actual != value:
                    return False
                value = actual
            u.act_type(labels[key], value, window=hex(dest))
        finally:
            (root / "end").touch()
            try:
                p.wait(4)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait()
        return (root / "result").read_text("utf-8-sig").splitlines() == [source] + [
            expected if k == target else f"keep{i}" for i, k in enumerate(labels)
        ]


def tabs(labels, key, value, target, expected, *, named=False):
    import re
    from tools import browser as b

    class Fixture(b._BrowserActor):
        def _handle(self, action, kwargs):
            if action == "prepare":
                self._ensure_page()
                if not self._opera_managed:
                    return False
                self.forms = {}
                for k, label in labels.items():
                    page = self._context.new_page()
                    page.set_content(f'<title>{label}</title><input placeholder="TestField">')
                    self.forms[k] = page
                return True
            if action == "check":
                return all(
                    page.locator("input").input_value() == (expected if k == target else "")
                    for k, page in self.forms.items()
                )
            return super()._handle(action, kwargs)

    with tempfile.TemporaryDirectory() as folder:
        old, order = b.PROFILE_DIR, b._opera_preference_order
        b.PROFILE_DIR = Path(folder) / "isolated"
        b._opera_preference_order = lambda: ["opera-gx"]
        actor = Fixture(headed=True)
        try:
            if actor.call("prepare") is not True:
                return False
            listing = actor.call("tabs", operation="list")
            (tid,) = re.findall(r"^\[(\d+)\] " + re.escape(labels[key]) + r"(?: \(etkin\))?(?: — .*)?$", listing, re.M)
            selection = {"expected_title": labels[key]} if named else {"tab_id": int(tid)}
            if not actor.call("tabs", operation="select", **selection).startswith(f"Sekme {tid} seçildi"):
                return False
            state = actor.call("state")
            (eid,) = re.findall(r"^\[(\d+)\] <[^>]+> TestField", state, re.M)
            actor.call("type", element_id=int(eid), text=value, press_enter=False)
            return actor.call("check") is True
        finally:
            actor.close()
            b.PROFILE_DIR, b._opera_preference_order = old, order
