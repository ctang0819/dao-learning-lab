"""Stable, serialisable contracts for the local macOS agent runtime.

This module deliberately contains no macOS calls.  It is the boundary between
planner/UI code and the privileged runtime: values are validated here and can
be persisted or audited without importing platform-specific dependencies.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping
from uuid import uuid4


Risk = Literal["read", "write", "destructive"]
SessionStatus = Literal["active", "paused", "completed", "failed"]
ObservationSource = Literal["front_window", "ax", "screenshot", "composite"]
ActionStatus = Literal["requested", "validated", "executed", "rejected", "failed"]

TOOLS = frozenset({"click", "type", "key", "scroll", "drag", "open_app", "observe"})
RISKS = frozenset({"read", "write", "destructive"})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _required(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _mapping(value: Mapping[str, Any], name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return dict(value)


@dataclass(frozen=True)
class Session:
    session_id: str
    task: str
    status: SessionStatus = "active"
    tool_version: str = "1"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        _required(self.session_id, "session_id")
        _required(self.task, "task")
        _required(self.tool_version, "tool_version")
        if self.status not in {"active", "paused", "completed", "failed"}:
            raise ValueError(f"invalid session status: {self.status}")

    @classmethod
    def create(cls, task: str, *, tool_version: str = "1", session_id: str | None = None) -> "Session":
        return cls(session_id or f"sess_{uuid4().hex}", task, tool_version=tool_version)


@dataclass(frozen=True)
class Observation:
    observation_id: str
    timestamp: str
    app_bundle_id: str
    window_id: int | str
    coordinate_space: str
    source: ObservationSource
    data: Mapping[str, Any] = field(default_factory=dict)
    freshness_ms: int = 0

    def __post_init__(self) -> None:
        for value, name in ((self.observation_id, "observation_id"), (self.timestamp, "timestamp"),
                            (self.app_bundle_id, "app_bundle_id"), (self.coordinate_space, "coordinate_space")):
            _required(value, name)
        if self.source not in {"front_window", "ax", "screenshot", "composite"}:
            raise ValueError(f"invalid observation source: {self.source}")
        if not isinstance(self.freshness_ms, int) or self.freshness_ms < 0:
            raise ValueError("freshness_ms must be a non-negative integer")
        _mapping(self.data, "data")


@dataclass(frozen=True)
class ToolCall:
    tool: str
    target: Mapping[str, Any] = field(default_factory=dict)
    args: Mapping[str, Any] = field(default_factory=dict)
    precondition: Mapping[str, Any] = field(default_factory=dict)
    risk: Risk = "read"

    def __post_init__(self) -> None:
        if self.tool not in TOOLS:
            raise ValueError(f"unsupported tool: {self.tool}")
        if self.risk not in RISKS:
            raise ValueError(f"invalid risk: {self.risk}")
        for value, name in ((self.target, "target"), (self.args, "args"), (self.precondition, "precondition")):
            _mapping(value, name)
        if self.tool != "observe" and not self.precondition.get("observation_id"):
            raise ValueError("non-observe tool calls require precondition.observation_id")


@dataclass(frozen=True)
class Action:
    action_id: str
    session_id: str
    call: ToolCall
    status: ActionStatus = "requested"
    result: Mapping[str, Any] = field(default_factory=dict)
    error: str | None = None

    def __post_init__(self) -> None:
        _required(self.action_id, "action_id")
        _required(self.session_id, "session_id")
        if self.status not in {"requested", "validated", "executed", "rejected", "failed"}:
            raise ValueError(f"invalid action status: {self.status}")
        _mapping(self.result, "result")
        if self.status in {"rejected", "failed"} and not self.error:
            raise ValueError("rejected/failed actions require error")

    @classmethod
    def from_call(cls, session_id: str, call: ToolCall, *, action_id: str | None = None) -> "Action":
        return cls(action_id or f"act_{uuid4().hex}", session_id, call)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_confirmation: bool = False
    reason: str = ""
    policy_version: str = "1"

    def __post_init__(self) -> None:
        _required(self.policy_version, "policy_version")
        if not self.allowed and self.requires_confirmation:
            raise ValueError("a denied action cannot require confirmation")


@dataclass(frozen=True)
class TraceEvent:
    sequence: int
    event_type: str
    session_id: str
    timestamp: str
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or self.sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        _required(self.event_type, "event_type")
        _required(self.session_id, "session_id")
        _required(self.timestamp, "timestamp")
        _mapping(self.payload, "payload")


class AppendOnlyTrace:
    """An append-only event log; callers can inspect snapshots but cannot edit history."""

    def __init__(self, events: Iterable[TraceEvent] = ()) -> None:
        self._events: list[TraceEvent] = []
        for event in events:
            self.append(event)

    @property
    def events(self) -> tuple[TraceEvent, ...]:
        return tuple(self._events)

    def append(self, event: TraceEvent) -> None:
        if self._events and event.sequence != self._events[-1].sequence + 1:
            raise ValueError("trace sequence must increase contiguously")
        if not self._events and event.sequence != 0:
            raise ValueError("first trace sequence must be zero")
        self._events.append(event)

    def record(self, event_type: str, session_id: str, payload: Mapping[str, Any], *, timestamp: str | None = None) -> TraceEvent:
        event = TraceEvent(len(self._events), event_type, session_id, timestamp or utc_now(), dict(payload))
        self.append(event)
        return event

    def to_jsonl(self) -> str:
        return "".join(json.dumps(asdict(event), ensure_ascii=False, sort_keys=True) + "\n" for event in self._events)

    def write_jsonl(self, path: str | Path) -> None:
        Path(path).write_text(self.to_jsonl(), encoding="utf-8")

    @classmethod
    def from_jsonl(cls, text: str) -> "AppendOnlyTrace":
        events = [TraceEvent(**json.loads(line)) for line in text.splitlines() if line.strip()]
        return cls(events)


def to_dict(value: Any) -> dict[str, Any]:
    """Convert a contract object into a JSON-compatible dictionary."""
    if not hasattr(value, "__dataclass_fields__"):
        raise TypeError("value must be a contract dataclass")
    return asdict(value)


__all__ = ["Action", "AppendOnlyTrace", "Observation", "PolicyDecision", "Session", "ToolCall", "TraceEvent", "to_dict"]
