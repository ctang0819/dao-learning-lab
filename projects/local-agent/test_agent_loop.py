import unittest

from action_service import ActionService, LocalActionPolicy
from agent_contract import AppendOnlyTrace, Observation, Session
from agent_loop import AgentLoop, AllowListedPlanner, PlanningError


class FakeBackend:
    def __init__(self):
        self.calls = []

    def execute(self, call):
        self.calls.append(call)
        return {"opened": call.args["application"]}


def observation():
    return Observation("obs-1", "t0", "com.example.Editor", 7, "screen", "front_window")


class AgentLoopTest(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.loop = AgentLoop(AllowListedPlanner(), ActionService(self.backend, LocalActionPolicy(), AppendOnlyTrace()))
        self.session = Session.create("demo", session_id="sess-1")

    def test_plans_chinese_request_and_requires_confirmation(self):
        result = self.loop.run(self.session, "打开计算器", observation(), confirmed=False)
        self.assertEqual(result["plan"]["args"]["application"], "Calculator")
        self.assertEqual(result["action"]["status"], "rejected")
        self.assertEqual(self.backend.calls, [])

    def test_executes_confirmed_plan(self):
        result = self.loop.run(self.session, "启动文本编辑", observation(), confirmed=True)
        self.assertEqual(result["action"]["status"], "executed")
        self.assertEqual(self.backend.calls[0].tool, "open_app")

    def test_rejects_unsupported_request(self):
        with self.assertRaisesRegex(PlanningError, "仅支持"):
            self.loop.run(self.session, "给张三发邮件", observation(), confirmed=True)


if __name__ == "__main__":
    unittest.main()
