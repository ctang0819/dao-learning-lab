"""Small, transparent planning loop for safe local Agent trials.

This first planner intentionally supports only a narrow allow-list of app-launch
requests. It is deterministic, auditable, and can later be replaced by a local
or configured LLM planner without changing the action boundary.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Mapping

from agent_contract import Action, Observation, Session, ToolCall, to_dict
from action_service import ActionService


class PlanningError(ValueError):
    pass


class AllowListedPlanner:
    APPLICATIONS: Mapping[str, str] = {
        "文本编辑": "TextEdit",
        "textedit": "TextEdit",
        "计算器": "Calculator",
        "calculator": "Calculator",
        "浏览器": "Safari",
        "safari": "Safari",
    }

    def plan(self, task: str, observation: Observation) -> ToolCall:
        normalized = task.strip().lower()
        if not normalized:
            raise PlanningError("请输入任务，例如“打开计算器”。")
        application = next((value for keyword, value in self.APPLICATIONS.items() if keyword in normalized), None)
        if application is None or not any(verb in normalized for verb in ("打开", "启动", "open", "launch")):
            supported = "、".join(("文本编辑", "计算器", "浏览器"))
            raise PlanningError(f"当前仅支持启动以下应用：{supported}。")
        return ToolCall(
            "open_app",
            {"bundle_id": observation.app_bundle_id, "window_id": observation.window_id},
            {"application": application, "task": task},
            {"observation_id": observation.observation_id},
            "write",
        )


class AgentLoop:
    def __init__(self, planner: AllowListedPlanner, actions: ActionService) -> None:
        self._planner = planner
        self._actions = actions

    def run(self, session: Session, task: str, observation: Observation, *, confirmed: bool) -> dict[str, object]:
        call = self._planner.plan(task, observation)
        action = self._actions.execute(session, call, observation, confirmed=confirmed)
        return {"plan": to_dict(call), "action": to_dict(action)}


__all__ = ["AgentLoop", "AllowListedPlanner", "PlanningError"]
