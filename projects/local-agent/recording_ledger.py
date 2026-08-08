"""Local, append-only data ledger for demonstration recordings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping
from uuid import uuid4


InputKind = Literal["mouse", "key", "scroll"]


def _required(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


@dataclass(frozen=True)
class EnvironmentFingerprint:
    os_version: str
    app_bundle_id: str
    app_version: str | None = None
    display: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _required(self.os_version, "os_version")
        _required(self.app_bundle_id, "app_bundle_id")
        if not isinstance(self.display, Mapping):
            raise ValueError("display must be an object")


@dataclass(frozen=True)
class FrameReference:
    frame_id: str
    timestamp: str
    path: str
    coordinate_space: str
    app_bundle_id: str
    window_id: int | str

    def __post_init__(self) -> None:
        for value, name in ((self.frame_id, "frame_id"), (self.timestamp, "timestamp"), (self.path, "path"), (self.coordinate_space, "coordinate_space"), (self.app_bundle_id, "app_bundle_id")):
            _required(value, name)


@dataclass(frozen=True)
class InputEvent:
    event_id: str
    timestamp: str
    kind: InputKind
    data: Mapping[str, Any]
    frame_id: str | None = None

    def __post_init__(self) -> None:
        _required(self.event_id, "event_id")
        _required(self.timestamp, "timestamp")
        if self.kind not in {"mouse", "key", "scroll"}:
            raise ValueError(f"unsupported input kind: {self.kind}")
        if not isinstance(self.data, Mapping):
            raise ValueError("data must be an object")
        if self.kind == "key" and {"text", "characters", "value"} & set(self.data):
            raise ValueError("key input data must not include typed text")


@dataclass(frozen=True)
class Annotation:
    annotation_id: str
    timestamp: str
    text: str
    frame_id: str | None = None
    event_id: str | None = None

    def __post_init__(self) -> None:
        for value, name in ((self.annotation_id, "annotation_id"), (self.timestamp, "timestamp"), (self.text, "text")):
            _required(value, name)


@dataclass(frozen=True)
class LedgerEvent:
    sequence: int
    event_type: Literal["frame", "input", "annotation"]
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or self.sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        if self.event_type not in {"frame", "input", "annotation"}:
            raise ValueError(f"unsupported ledger event: {self.event_type}")
        if not isinstance(self.payload, Mapping):
            raise ValueError("payload must be an object")


class RecordingLedger:
    """Local append-only manifest of frame references, sanitized events, and notes."""

    def __init__(self, recording_id: str, environment: EnvironmentFingerprint, events: Iterable[LedgerEvent] = ()) -> None:
        _required(recording_id, "recording_id")
        self.recording_id, self.environment, self._events = recording_id, environment, []
        for event in events:
            self._append(event)

    @classmethod
    def create(cls, environment: EnvironmentFingerprint, *, recording_id: str | None = None) -> "RecordingLedger":
        return cls(recording_id or f"rec_{uuid4().hex}", environment)

    @property
    def events(self) -> tuple[LedgerEvent, ...]:
        return tuple(self._events)

    def add_frame(self, frame: FrameReference) -> LedgerEvent:
        return self._record("frame", asdict(frame))

    def add_input(self, event: InputEvent) -> LedgerEvent:
        if event.frame_id is not None:
            self._require_reference(event.frame_id, "frame", "frame_id")
        return self._record("input", asdict(event))

    def add_annotation(self, annotation: Annotation) -> LedgerEvent:
        if annotation.frame_id is not None:
            self._require_reference(annotation.frame_id, "frame", "frame_id")
        if annotation.event_id is not None:
            self._require_reference(annotation.event_id, "input", "event_id")
        return self._record("annotation", asdict(annotation))

    def _require_reference(self, value: str, event_type: str, key: str) -> None:
        if value not in {event.payload.get(key) for event in self._events if event.event_type == event_type}:
            raise ValueError(f"unknown {event_type} reference: {value}")

    def _record(self, event_type: Literal["frame", "input", "annotation"], payload: Mapping[str, Any]) -> LedgerEvent:
        event = LedgerEvent(len(self._events), event_type, dict(payload))
        self._append(event)
        return event

    def _append(self, event: LedgerEvent) -> None:
        if event.sequence != len(self._events):
            raise ValueError("ledger sequence must increase contiguously")
        self._events.append(event)

    def to_jsonl(self) -> str:
        header = {"recording": {"recording_id": self.recording_id, "environment": asdict(self.environment)}}
        return json.dumps(header, ensure_ascii=False, sort_keys=True) + "\n" + "".join(json.dumps(asdict(event), ensure_ascii=False, sort_keys=True) + "\n" for event in self._events)

    @classmethod
    def from_jsonl(cls, text: str) -> "RecordingLedger":
        lines = [json.loads(line) for line in text.splitlines() if line.strip()]
        if not lines or set(lines[0]) != {"recording"}:
            raise ValueError("recording ledger must start with a recording header")
        header = lines[0]["recording"]
        return cls(header["recording_id"], EnvironmentFingerprint(**header["environment"]), (LedgerEvent(**line) for line in lines[1:]))

    def write_jsonl(self, path: str | Path) -> None:
        Path(path).write_text(self.to_jsonl(), encoding="utf-8")


__all__ = ["Annotation", "EnvironmentFingerprint", "FrameReference", "InputEvent", "LedgerEvent", "RecordingLedger"]
