import re, sys, tempfile, threading, unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.browser import _BrowserActor
class TestActor(_BrowserActor):
    def _launch_managed_context(self):
        tempdir = self._tempdir
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=tempdir, headless=True, chromium_sandbox=True)

class _SummaryPage:
    def __init__(self, title, url):
        self.title = title
        self.url = url

def _url(marker):
    html = (f"<title>Tab {marker}</title><p id='m'>untouched-{marker}</p><a href='#{marker}'>Anchor {marker}</a>"
            f"<button onclick=\"document.getElementById('m').textContent='clicked-'+'{marker}'\">Button {marker}</button>")
    return "data:text/html," + quote(html)

def _tab_ids(listing):
    return {m: int(i) for i, m in re.findall(r"^\[(\d+)\].*?Tab ([AB])\b", listing, re.M)}

def _active(listing):
    line = next((x for x in listing.splitlines() if "(etkin)" in x), "")
    found = re.search(r"Tab ([AB])\b", line)
    return found and found.group(1)

class BrowserWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lucy-browser-test-")
        self.actor = TestActor(headed=False)
        self.actor._tempdir = self.tmp.name

    def tearDown(self):
        try:
            self.actor.close()
        finally:
            self.tmp.cleanup()

    def test_tabs_stale_ids_closed_active_and_cancel(self):
        self.assertIn("untouched-A", self.actor.call("open", url=_url("A"), new_tab=True))
        state_b = self.actor.call("open", url=_url("B"), new_tab=True)
        self.assertIn("untouched-B", state_b)
        listing = self.actor.call("tabs", operation="list")
        self.assertEqual(listing, self.actor.call("tabs", operation="list"))
        ids = _tab_ids(listing)
        self.assertEqual(set(ids), {"A", "B"})
        self.assertEqual(_active(listing), "B")
        for operation in ("select", "close"):
            conflict = self.actor.call("tabs", operation=operation, tab_id=ids["B"], expected_title="Tab A")
            self.assertTrue(conflict.startswith("HATA:"), conflict)
        self.assertEqual(_active(self.actor.call("tabs", operation="list")), "B")
        self.assertIn("seçildi", self.actor.call("tabs", operation="select", expected_title="Tab A"))
        self.assertEqual(_active(self.actor.call("tabs", operation="list")), "A")
        b_id = int(re.search(r"\[(\d+)\] <button> Button B", state_b).group(1))
        self.actor.call("tabs", operation="select", tab_id=ids["A"])
        state_a = self.actor.call("state")
        a_id = int(re.search(r"\[(\d+)\] <button> Button A", state_a).group(1))
        self.assertEqual(_active(self.actor.call("tabs", operation="list")), "A")
        self.assertTrue(self.actor.call("click", element_id=b_id).startswith("HATA:"))
        after_a = self.actor.call("state")
        self.assertIn("\nuntouched-A\n", after_a); self.assertNotIn("clicked-A", after_a)
        self.actor.call("tabs", operation="select", tab_id=ids["B"])
        self.assertTrue(self.actor.call("click", element_id=a_id).startswith("HATA:"))
        after_b = self.actor.call("state")
        self.assertIn("\nuntouched-B\n", after_b); self.assertNotIn("clicked-B", after_b)
        canceled = threading.Event(); canceled.set()
        result = self.actor.call("tabs", operation="close", tab_id=ids["B"], cancel_event=canceled)
        self.assertIn("İPTAL", result)
        self.assertEqual(_active(self.actor.call("tabs", operation="list")), "B")
        self.assertIn("untouched-B", self.actor.call("state"))
        self.assertIn("kapatıldı", self.actor.call("tabs", operation="close", tab_id=ids["B"]))
        self.assertTrue(self.actor.call("state").startswith("HATA:"))
        remaining = self.actor.call("tabs", operation="list")
        self.assertNotIn("B", _tab_ids(remaining)); self.assertIsNone(_active(remaining))
        self.assertIn("seçildi", self.actor.call("tabs", operation="select", tab_id=ids["A"]))
        self.assertIn("untouched-A", self.actor.call("state"))

    def test_tab_summary_omits_secret_url_parts(self):
        pages = [
            _SummaryPage("HTTP", "https://synthetic-user:synthetic-pass@example.test:8443/private/path"
                                 "?token=synthetic-token#synthetic-fragment"),
            _SummaryPage("Data", "data:text/html,synthetic-secret-payload"),
        ]
        self.assertEqual(
            [self.actor._tab_summary(page) for page in pages],
            [("HTTP", "https://example.test:8443"), ("Data", "data:")],
        )

    def test_exact_target_requires_unique_label_and_consistent_id(self):
        from core.tool_policy import unique_target
        labels = {1: "Pano eski", 2: "Pano", 3: "Pano"}
        self.assertIsNone(unique_target(labels, "Pano", 2))
        self.assertIsNone(unique_target(labels, "Pano eski", 2))
        self.assertIsNone(unique_target(labels, "Pan"))
        self.assertEqual(unique_target(labels, "Pano eski"), 1)

    def test_registered_metadata_shape(self):
        from core.arac.tarayici import ARACLAR
        by = {tool.ad: tool for tool in ARACLAR}
        tabs, opened, new_tab = (by[n].sema for n in
                                 ("browser_workspace_tabs", "browser_open", "browser_workspace_open"))
        self.assertEqual(tabs["properties"]["operation"]["enum"], ["list", "select", "close"])
        self.assertEqual(tabs["properties"]["tab_id"]["type"], "integer")
        self.assertEqual(set(opened["properties"]), {"url"})  # legacy schema stays byte-identical
        self.assertEqual(new_tab["properties"]["url"]["type"], "string")
        self.assertEqual(new_tab["required"], ["url"])

if __name__ == "__main__":
    unittest.main()
