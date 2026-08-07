#!/usr/bin/env python3
"""Small local task/stage board for the local desktop-agent project.

The board is intentionally file-based so it can be committed and reviewed in GitHub.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
BOARD_PATH = ROOT / "taskboard.json"
STAGE_STATUSES = ("planned", "in_progress", "blocked", "completed")
TASK_STATUSES = ("todo", "in_progress", "blocked", "done", "cancelled")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load() -> dict[str, Any]:
    if not BOARD_PATH.exists():
        return {"schema_version": 1, "updated_at": now(), "stages": []}
    return json.loads(BOARD_PATH.read_text(encoding="utf-8"))


def save(board: dict[str, Any]) -> None:
    board["updated_at"] = now()
    BOARD_PATH.write_text(json.dumps(board, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_stage(board: dict[str, Any], stage_id: str) -> dict[str, Any]:
    for stage in board["stages"]:
        if stage["id"] == stage_id:
            return stage
    raise SystemExit(f"stage not found: {stage_id}")


def find_task(board: dict[str, Any], task_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    for stage in board["stages"]:
        for task in stage["tasks"]:
            if task["id"] == task_id:
                return stage, task
    raise SystemExit(f"task not found: {task_id}")


def cmd_stage_add(args: argparse.Namespace) -> None:
    board = load()
    stage_id = args.id or f"stage-{len(board['stages']) + 1:02d}"
    if any(s["id"] == stage_id for s in board["stages"]):
        raise SystemExit(f"stage already exists: {stage_id}")
    board["stages"].append({
        "id": stage_id,
        "title": args.title,
        "status": "planned",
        "goal": args.goal,
        "tasks": [],
        "created_at": now(),
        "updated_at": now(),
    })
    save(board)
    print(stage_id)


def cmd_task_add(args: argparse.Namespace) -> None:
    board = load()
    stage = find_stage(board, args.stage)
    task_id = args.id or f"task-{uuid4().hex[:8]}"
    if any(t["id"] == task_id for s in board["stages"] for t in s["tasks"]):
        raise SystemExit(f"task already exists: {task_id}")
    stage["tasks"].append({
        "id": task_id,
        "title": args.title,
        "status": "todo",
        "priority": args.priority,
        "notes": args.notes,
        "depends_on": args.depends_on,
        "created_at": now(),
        "updated_at": now(),
    })
    stage["updated_at"] = now()
    save(board)
    print(task_id)


def cmd_status(args: argparse.Namespace) -> None:
    board = load()
    if args.kind == "stage":
        item = find_stage(board, args.id)
        allowed = STAGE_STATUSES
    else:
        stage, item = find_task(board, args.id)
        allowed = TASK_STATUSES
        stage["updated_at"] = now()
    if args.status not in allowed:
        raise SystemExit(f"invalid {args.kind} status: {args.status}")
    item["status"] = args.status
    item["updated_at"] = now()
    save(board)


def render_markdown(board: dict[str, Any]) -> str:
    lines = ["# Local Agent Task Board", "", f"Updated: `{board['updated_at']}`", ""]
    for stage in board["stages"]:
        lines += [f"## {stage['id']} — {stage['title']} ({stage['status']})", "", stage["goal"], ""]
        if not stage["tasks"]:
            lines += ["_No tasks yet._", ""]
            continue
        lines += ["| Task | Status | Priority | Depends on |", "|---|---|---:|---|"]
        for task in stage["tasks"]:
            deps = ", ".join(task["depends_on"]) or "—"
            lines.append(f"| `{task['id']}` {task['title']} | `{task['status']}` | {task['priority']} | {deps} |")
        lines.append("")
    return "\n".join(lines)


def cmd_list(_: argparse.Namespace) -> None:
    print(render_markdown(load()))


def cmd_sync(args: argparse.Namespace) -> None:
    board = load()
    target = ROOT / "TASKBOARD.md"
    target.write_text(render_markdown(board), encoding="utf-8")
    print(f"wrote {target}")
    if not args.push:
        print("dry run: commit TASKBOARD.md and taskboard.json, then push with your normal Git workflow")
        return
    subprocess.run(["git", "add", str(BOARD_PATH), str(target)], cwd=ROOT.parent.parent, check=True)
    subprocess.run(["git", "commit", "-m", "chore: sync local agent task board"], cwd=ROOT.parent.parent, check=True)
    subprocess.run(["git", "push"], cwd=ROOT.parent.parent, check=True)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="taskboard")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("stage-add"); s.add_argument("title"); s.add_argument("--id"); s.add_argument("--goal", default=""); s.set_defaults(func=cmd_stage_add)
    t = sub.add_parser("task-add"); t.add_argument("stage"); t.add_argument("title"); t.add_argument("--id"); t.add_argument("--priority", type=int, default=2); t.add_argument("--notes", default=""); t.add_argument("--depends-on", action="append", default=[]); t.set_defaults(func=cmd_task_add)
    st = sub.add_parser("status"); st.add_argument("kind", choices=("stage", "task")); st.add_argument("id"); st.add_argument("status"); st.set_defaults(func=cmd_status)
    l = sub.add_parser("list"); l.set_defaults(func=cmd_list)
    sy = sub.add_parser("sync"); sy.add_argument("--push", action="store_true", help="commit and push; otherwise only render TASKBOARD.md"); sy.set_defaults(func=cmd_sync)
    return p


if __name__ == "__main__":
    args = parser().parse_args()
    args.func(args)
