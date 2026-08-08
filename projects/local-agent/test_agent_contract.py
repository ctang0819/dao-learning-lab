import json
import unittest

from agent_contract import (
    Action,
    AppendOnlyTrace,
    Observation,
    PolicyDecision,
    Session,
    ToolCall,
    TraceEvent,
    to_dict,
)


class AgentContractTest(unittest.TestCase):
    def test_tool_call_requires_fresh_observation_for_actions(self):
        with self.assertRaises(ValueError):
            ToolCall("click")
        call = ToolCall("click", target={"bundle_id": "com.example"}, args={"x": 4, "y": 5},
                        precondition={"observation_id": "obs-1"}, risk="write")
        self.assertEqual(to_dict(call)["precondition"]["observation_id"], "obs-1")

    def test_contracts_round_trip_as_json(self):
        session = Session.create("open calculator", session_id="sess-1")
        observation = Observation("obs-1", "2026-08-08T00:00:00+00:00", "com.apple.Calculator", 12,
                                  "screen", "ax", {"elements": []})
        action = Action.from_call(session.session_id, ToolCall("observe"), action_id="act-1")
        payload = {"session": to_dict(session), "observation": to_dict(observation), "action": to_dict(action)}
        self.assertEqual(json.loads(json.dumps(payload))["action"]["call"]["tool"], "observe")

    def test_policy_rejects_inconsistent_decision(self):
        with self.assertRaises(ValueError):
            PolicyDecision(False, requires_confirmation=True)
        self.assertTrue(PolicyDecision(True, requires_confirmation=True).requires_confirmation)

    def test_trace_is_append_only_and_round_trips_jsonl(self):
        trace = AppendOnlyTrace()
        trace.record("session.started", "sess-1", {"task": "demo"}, timestamp="t0")
        trace.record("action.requested", "sess-1", {"action_id": "act-1"}, timestamp="t1")
        self.assertEqual([event.sequence for event in trace.events], [0, 1])
        with self.assertRaises(ValueError):
            trace.append(TraceEvent(3, "gap", "sess-1", "t2", {}))
        restored = AppendOnlyTrace.from_jsonl(trace.to_jsonl())
        self.assertEqual(restored.events, trace.events)


if __name__ == "__main__":
    unittest.main()
