import unittest
from unittest.mock import patch
import tempfile

from demo_app import DemoState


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


if __name__ == "__main__":
    unittest.main()
