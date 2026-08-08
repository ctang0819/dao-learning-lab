import unittest

from action_service import ActionService, LocalActionPolicy
from agent_contract import AppendOnlyTrace, Observation, Session, ToolCall


class FakeBackend:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def execute(self, call):
        self.calls.append(call)
        if self.fail:
            raise RuntimeError("Accessibility permission denied")
        return {"ok": True}


def observation():
    return Observation("obs-current", "2026-08-08T00:00:00+00:00", "com.example.Editor", 7, "macos-global-top-left", "ax", {"nodes": []})


def call(*, risk="read", observation_id="obs-current", target=None):
    return ToolCall("click", target=target or {"bundle_id": "com.example.Editor", "window_id": 7}, args={"x": 10, "y": 11}, precondition={"observation_id": observation_id}, risk=risk)


class ActionServiceTest(unittest.TestCase):
    def setUp(self):
        self.backend, self.trace = FakeBackend(), AppendOnlyTrace()
        self.service = ActionService(self.backend, LocalActionPolicy(), self.trace)
        self.session = Session.create("click save", session_id="sess-1")

    def test_executes_read_action_and_records_trace(self):
        action = self.service.execute(self.session, call(), observation(), action_id="act-1")
        self.assertEqual(action.status, "executed")
        self.assertEqual(len(self.backend.calls), 1)
        self.assertEqual([event.event_type for event in self.trace.events], ["action.requested", "policy.decided", "action.validated", "action.executed"])

    def test_rejects_stale_observation_before_execution(self):
        action = self.service.execute(self.session, call(observation_id="obs-old"), observation())
        self.assertEqual(action.status, "rejected")
        self.assertIn("stale", action.error)
        self.assertEqual(self.backend.calls, [])

    def test_write_requires_explicit_confirmation(self):
        rejected = self.service.execute(self.session, call(risk="write"), observation())
        self.assertEqual(rejected.status, "rejected")
        executed = self.service.execute(self.session, call(risk="write"), observation(), confirmed=True)
        self.assertEqual(executed.status, "executed")

    def test_allow_list_blocks_untrusted_bundle(self):
        service = ActionService(self.backend, LocalActionPolicy(frozenset({"com.example.Safe"})), self.trace)
        action = service.execute(self.session, call(), observation())
        self.assertEqual(action.status, "rejected")
        self.assertIn("allow-listed", action.error)

    def test_backend_error_is_auditable_failure(self):
        service = ActionService(FakeBackend(fail=True), LocalActionPolicy(), self.trace)
        action = service.execute(self.session, call(), observation())
        self.assertEqual(action.status, "failed")
        self.assertIn("permission denied", action.error)
        self.assertEqual(self.trace.events[-1].event_type, "action.failed")


if __name__ == "__main__":
    unittest.main()
