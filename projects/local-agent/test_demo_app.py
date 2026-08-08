import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path

from agent_contract import Observation
from demo_app import DemoState
from observation_service import ObservationUnavailable, WindowContext


class DemoAppTest(unittest.TestCase):
    @patch("demo_app.platform.system", return_value="Darwin")
    @patch("demo_app.subprocess.run")
    def test_real_front_window_returns_read_only_metadata(self, run, system):
        run.return_value.returncode = 0
        run.return_value.stdout = "Safari\ncom.apple.Safari\nExample\n"
        result = DemoState().observe_real_front_window()
        self.assertTrue(result["available"])
        self.assertEqual(result["bundle_id"], "com.apple.Safari")
        self.assertEqual(result["mode"], "read-only front-window metadata")

    @patch("demo_app.platform.system", return_value="Darwin")
    @patch("demo_app.subprocess.run")
    def test_real_front_window_reports_permission_failure(self, run, system):
        run.return_value.returncode = 1
        run.return_value.stderr = "Not authorized"
        result = DemoState().observe_real_front_window()
        self.assertFalse(result["available"])
        self.assertIn("Not authorized", result["reason"])

    def test_launch_requires_live_observation_and_confirmation(self):
        state = DemoState()
        with self.assertRaisesRegex(ValueError, "请先"):
            state.launch_application("TextEdit", confirmed=False)

    def test_launch_rejects_application_outside_allow_list(self):
        state = DemoState()
        state.observe()
        with self.assertRaisesRegex(ValueError, "不允许"):
            state.launch_application("Terminal", confirmed=True)

    def test_existing_audit_is_loaded_without_replaying_actions(self):
        with tempfile.TemporaryDirectory() as directory, patch("demo_app.DATA_DIR", directory):
            state = DemoState()
            state.trace.record("action.rejected", state.session.session_id, {"reason": "confirmation required"}, timestamp="t0")
            state.archive.save(state.session, state.trace)
            restored = DemoState()
            self.assertEqual(restored.trace.events, state.trace.events)

    def test_pause_persists_and_requires_a_new_observation_after_resume(self):
        with tempfile.TemporaryDirectory() as directory, patch("demo_app.DATA_DIR", directory):
            state = DemoState()
            self.assertEqual(state.pause()["status"], "paused")
            with self.assertRaisesRegex(ValueError, "已暂停"):
                state.launch_application("TextEdit", confirmed=True)
            self.assertEqual(DemoState().session.status, "paused")
            state.resume()
            with self.assertRaisesRegex(ValueError, "请先"):
                state.launch_application("TextEdit", confirmed=True)

    @patch("demo_app.platform.system", return_value="Darwin")
    @patch("demo_app.MacOSObservationBackend")
    def test_live_observation_returns_ax_tree_and_local_permission_status(self, backend_class, system):
        backend = backend_class.return_value
        backend.front_window.return_value = WindowContext("com.apple.Safari", "pid:12", title="Safari")
        backend.ax_snapshot.return_value = {
            "nodes": [
                {"ax_id": "ax:0", "role": "AXWindow", "title": "Safari", "value": ""},
                {"ax_id": "ax:0.1", "role": "AXTextField", "title": "Search", "value": "private text"},
            ]
        }
        backend.accessibility_permission.return_value = {"status": "granted", "detail": "AX is available"}

        result = DemoState().observe_live_desktop()

        self.assertTrue(result["available"])
        self.assertEqual(result["source"], "ax")
        self.assertEqual(result["permissions"]["accessibility"]["status"], "granted")
        self.assertEqual(result["permissions"]["screen_recording"]["status"], "not_requested")
        self.assertEqual(result["ax"]["nodes"][1]["value"], "已隐藏")
        self.assertIsNone(result["screenshot_url"])

    @patch("demo_app.platform.system", return_value="Darwin")
    @patch("demo_app.MacOSObservationBackend")
    def test_live_observation_serves_only_a_local_fallback_screenshot(self, backend_class, system):
        with tempfile.TemporaryDirectory() as directory, patch("demo_app.DATA_DIR", Path(directory)):
            screenshot = Path(directory) / "screenshots" / "fallback.png"
            screenshot.parent.mkdir()
            screenshot.write_bytes(b"png")
            backend = backend_class.return_value
            backend.front_window.return_value = WindowContext("com.apple.Safari", "pid:12", title="Safari")
            backend.ax_snapshot.side_effect = ObservationUnavailable("AX unavailable")
            backend.capture_window.return_value = {"path": str(screenshot), "kind": "screen"}
            backend.accessibility_permission.return_value = {"status": "required", "detail": "Grant AX"}

            state = DemoState()
            result = state.observe_live_desktop()

            self.assertTrue(result["available"])
            self.assertEqual(result["source"], "screenshot")
            self.assertEqual(result["permissions"]["screen_recording"]["status"], "granted")
            self.assertEqual(result["screenshot_url"], f"/api/screenshots/{result['observation_id']}")
            self.assertEqual(state.screenshot_path(result["observation_id"]), screenshot.resolve())

    def test_state_snapshot_redacts_ax_values_and_screenshot_paths(self):
        state = DemoState()
        state.observation = Observation(
            "obs_private",
            "now",
            "com.example.Editor",
            "window:1",
            "macos-global-top-left",
            "composite",
            {"front_window": {"title": "Draft"}, "ax": {"nodes": [{"value": "secret"}]}, "screenshot": {"path": "/private/screen.png"}},
            1,
        )
        serialized = str(state.snapshot())

        self.assertNotIn("secret", serialized)
        self.assertNotIn("/private/screen.png", serialized)


if __name__ == "__main__":
    unittest.main()
