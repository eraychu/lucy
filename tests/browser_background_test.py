import atexit
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.browser as B


class _FakePage:
    def __init__(self):
        self.closed = False

    def is_closed(self):
        return self.closed

    def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self, startup_pages=0, new_page_error=None, close_error=None):
        self.pages = [_FakePage() for _ in range(startup_pages)]
        self.closed = False
        self.close_error = close_error
        self.new_page_error = new_page_error
        self.new_page_calls = 0
        self.default_timeout = None

    def new_page(self):
        self.new_page_calls += 1
        if self.new_page_error is not None:
            raise self.new_page_error
        page = _FakePage()
        self.pages.append(page)
        return page

    def set_default_timeout(self, value):
        self.default_timeout = value

    def close(self):
        self.closed = True
        if self.close_error is not None:
            raise self.close_error


class _FakeBrowser:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _FakeChromium:
    def __init__(self, persistent_result=None, persistent_error=None, launch_result=None, launch_error=None):
        self.persistent_result = persistent_result
        self.persistent_error = persistent_error
        self.launch_result = launch_result
        self.launch_error = launch_error
        self.persistent_calls = []
        self.launch_calls = []
        self.profile_existed = []

    def launch_persistent_context(self, **kwargs):
        self.persistent_calls.append(dict(kwargs))
        self.profile_existed.append(Path(kwargs["user_data_dir"]).is_dir())
        if self.persistent_error is not None:
            raise self.persistent_error
        return self.persistent_result

    def launch(self, **kwargs):
        self.launch_calls.append(dict(kwargs))
        if self.launch_error is not None:
            raise self.launch_error
        return self.launch_result


class _FakePW:
    def __init__(self, chromium):
        self.chromium = chromium
        self.stopped = False
        self.stop_error = None

    def stop(self):
        self.stopped = True
        if self.stop_error is not None:
            raise self.stop_error


class _RaisingDispose:
    def dispose(self):
        raise RuntimeError("dispose failed")


def _not_allowed(name):
    def fail(*args, **kwargs):
        raise AssertionError(f"{name} must not run for background browser work")
    return fail


class BrowserBackgroundTest(unittest.TestCase):
    def _actor(self, chromium):
        actor = B._BrowserActor(headed=False)
        actor._pw = _FakePW(chromium)
        atexit.unregister(actor.close)
        self.addCleanup(actor._shutdown_sync)
        return actor

    def _background_launch(self, actor):
        with mock.patch.object(B, "_opera_preference_order", side_effect=_not_allowed("_opera_preference_order")), \
                mock.patch.object(B, "_opera_install_paths", side_effect=_not_allowed("_opera_install_paths")), \
                mock.patch.object(B, "_automation_and_effective", side_effect=_not_allowed("_automation_and_effective")):
            actor._launch_managed_context()

    def test_background_launch_uses_bundled_chromium_with_owned_temp_profile(self):
        ctx = _FakeContext(startup_pages=2)
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        self._background_launch(actor)

        self.assertEqual(len(chromium.persistent_calls), 1)
        self.assertEqual(chromium.launch_calls, [])
        call = chromium.persistent_calls[0]
        self.assertEqual(set(call), {"user_data_dir", "headless", "chromium_sandbox", "timeout"})
        self.assertIs(call["headless"], True)
        self.assertIs(call["chromium_sandbox"], True)
        self.assertEqual(call["timeout"], 12000)
        self.assertTrue(chromium.profile_existed[0])
        profile = Path(call["user_data_dir"])
        self.assertTrue(profile.is_dir())
        self.assertTrue(profile.name.startswith("lucy-browser-bg-"))
        self.assertFalse(profile.is_relative_to(Path(B.PROFILE_DIR)))
        self.assertEqual(actor._tempdir, str(profile))
        self.assertTrue(actor._owns_tempdir)

        self.assertEqual(ctx.default_timeout, 12000)
        self.assertEqual(ctx.new_page_calls, 1)
        self.assertEqual(len(ctx.pages), 3)
        self.assertEqual(actor._startup_pages, ctx.pages[:2])
        self.assertIs(actor._page, ctx.pages[2])
        self.assertIs(actor._context, ctx)
        self.assertEqual(actor._engine, "Chromium")
        self.assertEqual(actor._engine_mode, "headless")
        self.assertEqual(actor._engine_fallback, "")
        self.assertFalse(actor._opera_managed)
        self.assertEqual(actor._managed_tabs(), {1: ctx.pages[2]})

        actor._shutdown_sync()
        self.assertTrue(ctx.closed)
        self.assertFalse(profile.exists())
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._engine)
        self.assertEqual(actor._engine_mode, "")

    def test_background_launch_failure_cleans_temp_profile_without_branded_fallback(self):
        chromium = _FakeChromium(persistent_error=RuntimeError("launch boom"))
        actor = self._actor(chromium)
        with self.assertRaisesRegex(RuntimeError, r"Arka plan tarayıcısı başlatılamadı: launch boom"):
            self._background_launch(actor)

        self.assertEqual(len(chromium.persistent_calls), 1)
        self.assertEqual(chromium.launch_calls, [])
        profile = Path(chromium.persistent_calls[0]["user_data_dir"])
        self.assertFalse(profile.exists())
        self.assertTrue(chromium.profile_existed[0])
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._page)
        self.assertIsNone(actor._engine)
        self.assertEqual(actor._engine_mode, "")

    def test_background_new_page_failure_closes_context_and_cleans_temp_profile(self):
        ctx = _FakeContext(new_page_error=RuntimeError("new page boom"))
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        with self.assertRaisesRegex(RuntimeError, r"Arka plan tarayıcısı başlatılamadı: new page boom"):
            self._background_launch(actor)

        profile = Path(chromium.persistent_calls[0]["user_data_dir"])
        self.assertFalse(profile.exists())
        self.assertTrue(ctx.closed)
        self.assertEqual(chromium.launch_calls, [])
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._page)
        self.assertEqual(actor._tabs, {})
        self.assertEqual(actor._startup_pages, [])
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)

    def test_ensure_page_new_page_failure_cleans_owned_context(self):
        ctx = _FakeContext()
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        with mock.patch.object(B, "_opera_preference_order", side_effect=_not_allowed("_opera_preference_order")), \
                mock.patch.object(B, "_opera_install_paths", side_effect=_not_allowed("_opera_install_paths")), \
                mock.patch.object(B, "_automation_and_effective", side_effect=_not_allowed("_automation_and_effective")):
            page = actor._ensure_page()
            profile = Path(chromium.persistent_calls[0]["user_data_dir"])
            self.assertIs(actor._page, page)
            page.close()
            ctx.new_page_error = RuntimeError("recovery boom")
            with self.assertRaisesRegex(RuntimeError, "recovery boom"):
                actor._ensure_page()

        self.assertTrue(ctx.closed)
        self.assertFalse(profile.exists())
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._page)
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)

    def test_shutdown_cleans_temp_profile_even_if_close_and_stop_raise(self):
        ctx = _FakeContext(startup_pages=1, close_error=RuntimeError("close failed"))
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        self._background_launch(actor)
        profile = Path(chromium.persistent_calls[0]["user_data_dir"])
        actor._pw.stop_error = RuntimeError("stop failed")
        actor._guard_handle = _RaisingDispose()

        def broken_drop_guard():
            raise RuntimeError("drop failed")

        actor._drop_guard = broken_drop_guard
        actor._shutdown_sync()

        self.assertTrue(ctx.closed)
        self.assertTrue(actor._pw is None)
        self.assertFalse(profile.exists())
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._page)
        self.assertEqual(actor._tabs, {})
        self.assertEqual(actor._startup_pages, [])
        self.assertIsNone(actor._read_state)
        self.assertIsNone(actor._engine)
        self.assertEqual(actor._engine_mode, "")

    def test_close_reports_verified_teardown(self):
        ctx = _FakeContext()
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        self._background_launch(actor)

        result = actor._handle("close", {})

        self.assertEqual(result, "Tarayıcı kapatıldı (doğrulandı).")
        self.assertIsNone(actor._context)
        self.assertIsNone(actor._page)

    def test_close_reports_unverified_teardown_failure(self):
        ctx = _FakeContext(close_error=RuntimeError("close failed"))
        chromium = _FakeChromium(persistent_result=ctx)
        actor = self._actor(chromium)
        self._background_launch(actor)

        result = actor._handle("close", {})

        self.assertTrue(result.startswith("DOĞRULANAMADI:"), result)
        from core import tool_result
        self.assertEqual(tool_result.classify(result, "browser_close").status, "unverified")

    def test_browser_close_is_action_and_verify_contract_tool(self):
        from core.agents import action_scope, critic

        self.assertTrue(action_scope.is_action_tool("browser_close"))
        self.assertIn("browser_close", critic.VERIFY_CONTRACT_TOOLS)
        self.assertTrue(critic.verified_turn(
            [{"name": "browser_close", "ok": True, "preview": "Tarayıcı kapatıldı (doğrulandı)."}],
            {}, goals=1, used=("browser_close",),
        ))

    def test_external_temp_profile_is_never_deleted(self):
        external = tempfile.mkdtemp(prefix="lucy-external-profile-")
        self.addCleanup(shutil.rmtree, external, True)
        actor = B._BrowserActor(headed=False)
        atexit.unregister(actor.close)
        actor._tempdir = external
        self.addCleanup(actor._shutdown_sync)
        actor._shutdown_sync()
        self.assertTrue(Path(external).is_dir())
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)

    def test_close_without_worker_cleans_stale_owned_temp_profile(self):
        stale = tempfile.mkdtemp(prefix="lucy-stale-profile-")
        actor = B._BrowserActor(headed=False)
        atexit.unregister(actor.close)
        actor._tempdir = stale
        actor._owns_tempdir = True
        actor.close()
        self.assertFalse(Path(stale).exists())
        self.assertIsNone(actor._tempdir)
        self.assertFalse(actor._owns_tempdir)

    def test_ensure_headless_launches_only_bundled_chromium(self):
        launched = _FakeBrowser()
        chromium = _FakeChromium(launch_result=launched)
        actor = self._actor(chromium)
        self.assertIs(actor._ensure_headless(), launched)
        self.assertIs(actor._ensure_headless(), launched)
        self.assertEqual(chromium.persistent_calls, [])
        self.assertEqual(chromium.launch_calls, [{"headless": True, "timeout": 12000}])

        actor._shutdown_sync()
        self.assertTrue(launched.closed)
        self.assertTrue(actor._pw is None)
        self.assertIsNone(actor._headless)

    def test_ensure_headless_failure_has_no_branded_fallback(self):
        chromium = _FakeChromium(launch_error=RuntimeError("bundled missing"))
        actor = self._actor(chromium)
        with self.assertRaisesRegex(RuntimeError, r"Arka plan tarayıcısı başlatılamadı: bundled missing"):
            actor._ensure_headless()
        self.assertEqual(chromium.persistent_calls, [])
        self.assertEqual(chromium.launch_calls, [{"headless": True, "timeout": 12000}])
        self.assertIsNone(actor._headless)
        self.assertIsNotNone(actor._pw)


if __name__ == "__main__":
    unittest.main()
