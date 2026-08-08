import unittest

from observation_service import ObservationService, ObservationUnavailable, WindowContext


class FakeBackend:
    def __init__(self, ax_data=None, ax_error=None):
        self.ax_data = ax_data if ax_data is not None else {"nodes": [{"ax_id": "ax:0", "role": "AXButton"}]}
        self.ax_error = ax_error
        self.screenshot_calls = 0

    def front_window(self):
        return WindowContext("com.example.Editor", 42, "macos-global-top-left", "Draft")

    def ax_snapshot(self, window):
        if self.ax_error:
            raise self.ax_error
        return self.ax_data

    def capture_window(self, window):
        self.screenshot_calls += 1
        return {"path": "/tmp/fallback.png", "kind": "window"}


class ObservationServiceTest(unittest.TestCase):
    def test_prefers_ax_and_records_target_context(self):
        backend = FakeBackend()
        observation = ObservationService(backend).observe()
        self.assertEqual(observation.source, "ax")
        self.assertEqual(backend.screenshot_calls, 0)
        self.assertEqual(observation.app_bundle_id, "com.example.Editor")
        self.assertEqual(observation.window_id, 42)
        self.assertEqual(observation.coordinate_space, "macos-global-top-left")
        self.assertEqual(ObservationService.inspect(observation, "ax:0")["role"], "AXButton")

    def test_falls_back_to_screenshot_when_ax_permission_is_missing(self):
        backend = FakeBackend(ax_error=ObservationUnavailable("Accessibility permission has not been granted"))
        observation = ObservationService(backend).observe()
        self.assertEqual(observation.source, "screenshot")
        self.assertEqual(backend.screenshot_calls, 1)
        self.assertIn("ax_unavailable", observation.data)
        self.assertEqual(observation.data["screenshot"]["path"], "/tmp/fallback.png")

    def test_empty_ax_snapshot_is_not_a_semantic_observation(self):
        backend = FakeBackend(ax_data={"nodes": []})
        observation = ObservationService(backend).observe()
        self.assertEqual(observation.source, "screenshot")
        self.assertEqual(backend.screenshot_calls, 1)
        with self.assertRaises(KeyError):
            ObservationService.inspect(observation, "ax:missing")


if __name__ == "__main__":
    unittest.main()
