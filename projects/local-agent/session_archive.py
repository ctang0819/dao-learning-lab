"""Local persistence for completed or rejected Agent action traces."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from agent_contract import AppendOnlyTrace, Session, TraceEvent, to_dict


class SessionArchive:
    """Stores audit data locally; loading history never replays actions."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def path_for(self, session_id: str) -> Path:
        return self.directory / f"{session_id}.jsonl"

    def save(self, session: Session, trace: AppendOnlyTrace) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.path_for(session.session_id)
        header = json.dumps({"session": to_dict(session)}, ensure_ascii=False, sort_keys=True)
        events = "".join(json.dumps(asdict(event), ensure_ascii=False, sort_keys=True) + "\n" for event in trace.events)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(header + "\n" + events, encoding="utf-8")
        temporary.replace(path)
        return path

    def load_trace(self, session_id: str) -> AppendOnlyTrace:
        path = self.path_for(session_id)
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            raise ValueError("archive is empty")
        header = json.loads(lines[0])
        if header.get("session", {}).get("session_id") != session_id:
            raise ValueError("archive session id does not match requested session")
        return AppendOnlyTrace(TraceEvent(**json.loads(line)) for line in lines[1:] if line.strip())

    def load_session(self, session_id: str) -> Session:
        path = self.path_for(session_id)
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            raise ValueError("archive is empty")
        session = Session(**json.loads(lines[0]).get("session", {}))
        if session.session_id != session_id:
            raise ValueError("archive session id does not match requested session")
        return session


__all__ = ["SessionArchive"]
