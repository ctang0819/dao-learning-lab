"""Policy-enforced executor for declarative local Agent tool calls."""

from __future__ import annotations

from dataclasses import dataclass
import platform
import subprocess
from typing import Mapping, Protocol, Any

from agent_contract import Action, AppendOnlyTrace, Observation, PolicyDecision, Session, ToolCall, to_dict


class ActionBackend(Protocol):
    def execute(self, call: ToolCall) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class LocalActionPolicy:
    """Read-only calls are allowed; write/destructive calls require confirmation."""

    allowed_bundle_ids: frozenset[str] | None = None
    policy_version: str = "1"

    def decide(self, call: ToolCall, observation: Observation) -> PolicyDecision:
        bundle_id = call.target.get("bundle_id", observation.app_bundle_id)
        if bundle_id != observation.app_bundle_id:
            return PolicyDecision(False, reason="target bundle does not match observed frontmost app", policy_version=self.policy_version)
        if self.allowed_bundle_ids is not None and bundle_id not in self.allowed_bundle_ids:
            return PolicyDecision(False, reason=f"bundle is not allow-listed: {bundle_id}", policy_version=self.policy_version)
        if call.risk in {"write", "destructive"}:
            return PolicyDecision(True, requires_confirmation=True, reason=f"{call.risk} action requires confirmation", policy_version=self.policy_version)
        return PolicyDecision(True, reason="read action allowed", policy_version=self.policy_version)


class ActionService:
    """Validates a fresh observation, applies policy, then calls the backend."""

    def __init__(self, backend: ActionBackend, policy: LocalActionPolicy, trace: AppendOnlyTrace) -> None:
        self._backend, self._policy, self._trace = backend, policy, trace

    def execute(self, session: Session, call: ToolCall, observation: Observation, *, confirmed: bool = False, action_id: str | None = None) -> Action:
        action = Action.from_call(session.session_id, call, action_id=action_id)
        self._trace.record("action.requested", session.session_id, {"action": to_dict(action), "observation_id": observation.observation_id})
        error = self._validate(call, observation)
        if error:
            return self._reject(action, error)
        decision = self._policy.decide(call, observation)
        self._trace.record("policy.decided", session.session_id, {"action_id": action.action_id, "decision": to_dict(decision)})
        if not decision.allowed:
            return self._reject(action, decision.reason or "policy denied action")
        if decision.requires_confirmation and not confirmed:
            return self._reject(action, "confirmation required")
        validated = Action(action.action_id, action.session_id, call, status="validated")
        self._trace.record("action.validated", session.session_id, {"action": to_dict(validated)})
        try:
            result = dict(self._backend.execute(call))
        except Exception as exc:
            failed = Action(action.action_id, action.session_id, call, status="failed", error=str(exc))
            self._trace.record("action.failed", session.session_id, {"action": to_dict(failed)})
            return failed
        executed = Action(action.action_id, action.session_id, call, status="executed", result=result)
        self._trace.record("action.executed", session.session_id, {"action": to_dict(executed)})
        return executed

    @staticmethod
    def _validate(call: ToolCall, observation: Observation) -> str | None:
        if call.tool != "observe" and call.precondition.get("observation_id") != observation.observation_id:
            return "stale or mismatched observation precondition"
        if call.target.get("bundle_id", observation.app_bundle_id) != observation.app_bundle_id:
            return "target bundle does not match observed frontmost app"
        if call.target.get("window_id", observation.window_id) != observation.window_id:
            return "target window does not match observed frontmost window"
        return None

    def _reject(self, action: Action, reason: str) -> Action:
        rejected = Action(action.action_id, action.session_id, action.call, status="rejected", error=reason)
        self._trace.record("action.rejected", action.session_id, {"action": to_dict(rejected)})
        return rejected


class MacOSActionBackend:
    """Minimal macOS adapter; only opening an app is enabled without Swift bridge."""

    def execute(self, call: ToolCall) -> Mapping[str, Any]:
        if platform.system() != "Darwin":
            raise RuntimeError("local actions require macOS")
        if call.tool != "open_app":
            raise RuntimeError(f"{call.tool} requires the native macOS action bridge")
        app = call.args.get("application") or call.target.get("bundle_id")
        if not isinstance(app, str) or not app:
            raise RuntimeError("open_app requires args.application or target.bundle_id")
        result = subprocess.run(["/usr/bin/open", "-a", app], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"open failed with exit status {result.returncode}")
        return {"opened": app}


__all__ = ["ActionBackend", "ActionService", "LocalActionPolicy", "MacOSActionBackend"]
