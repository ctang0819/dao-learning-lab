import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
