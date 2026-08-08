#!/usr/bin/env python3
"""A safe, visible local demo of the current Agent runtime contracts."""

from __future__ import annotations

from dataclasses import replace
import json
import platform
import subprocess
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from action_service import ActionService, LocalActionPolicy, MacOSActionBackend
from agent_loop import AgentLoop, AllowListedPlanner
from agent_contract import AppendOnlyTrace, Observation, Session, ToolCall, to_dict, utc_now
from recording_ledger import Annotation, EnvironmentFingerprint, FrameReference, InputEvent, RecordingLedger
from session_archive import SessionArchive
from observation_service import MacOSObservationBackend, ObservationService, ObservationUnavailable


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("LOCAL_AGENT_DATA_DIR", ROOT / ".local-agent-data"))


class DemoState:
    ALLOWED_APPLICATIONS = frozenset({"TextEdit", "Calculator", "Safari"})

    def __init__(self) -> None:
        self.archive = SessionArchive(DATA_DIR)
        session_id = "sess_demo"
        archive_path = self.archive.path_for(session_id)
        self.session = self.archive.load_session(session_id) if archive_path.exists() else Session.create("Safe Local Agent demonstration", session_id=session_id)
        self.trace = self.archive.load_trace(session_id) if archive_path.exists() else AppendOnlyTrace()
        self.service = ActionService(MacOSActionBackend(), LocalActionPolicy(), self.trace)
        self.loop = AgentLoop(AllowListedPlanner(), self.service)
        self.observation: Observation | None = None
        self._screenshot_paths: dict[str, Path] = {}
        self.ledger = RecordingLedger.create(EnvironmentFingerprint("demo macOS", "com.example.Editor", display={"width": 1440, "height": 900}), recording_id="rec_demo")

    def observe(self) -> dict[str, object]:
        self.observation = Observation(
            "obs_demo", "2026-08-08T09:00:00+00:00", "com.example.Editor", 42,
            "macos-global-top-left", "ax",
            {"front_window": {"title": "Quarterly Notes"}, "ax": {"nodes": [
                {"ax_id": "ax:0", "role": "AXWindow", "title": "Quarterly Notes"},
                {"ax_id": "ax:0.0", "role": "AXButton", "title": "Save"},
                {"ax_id": "ax:0.1", "role": "AXTextArea", "title": "Notes"},
            ]}},
            4,
        )
        return to_dict(self.observation)

    def observe_real_front_window(self) -> dict[str, object]:
        """Read only the real frontmost app; no screenshot or AX tree is collected."""
        if platform.system() != "Darwin":
            return {"available": False, "reason": "Real front-window observation requires macOS."}
        script = (
            "tell application \"System Events\"\n"
            "set frontProc to first application process whose frontmost is true\n"
            "set appName to name of frontProc\n"
            "set appId to bundle identifier of frontProc\n"
            "set windowTitle to \"\"\n"
            "if (count of windows of frontProc) > 0 then set windowTitle to name of window 1 of frontProc\n"
            "return appName & linefeed & appId & linefeed & windowTitle\n"
            "end tell"
        )
        result = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True)
        if result.returncode:
            return {"available": False, "reason": result.stderr.strip() or "macOS denied front-window access. Grant Automation/Accessibility permission if prompted."}
        name, bundle_id, title = (result.stdout.rstrip("\n").split("\n") + ["", "", ""])[:3]
        self.observation = Observation(
            "obs_front_window", "live", bundle_id, f"front:{bundle_id}", "macos-global-top-left", "front_window",
            {"front_window": {"app_name": name, "title": title}}, 0,
        )
        return {"available": True, "app_name": name, "bundle_id": bundle_id, "window_title": title, "mode": "read-only front-window metadata", "observation_id": self.observation.observation_id}

    def observe_live_desktop(self) -> dict[str, object]:
        """Read the real AX tree, falling back to a locally served screenshot.

        This is deliberately observation-only.  It neither injects input nor
        uploads the AX data or image; the browser fetches it from this loopback
        server solely for the current local user.
        """
        if platform.system() != "Darwin":
            return {
                "available": False,
                "reason": "真实桌面观察仅支持 macOS。",
                "permissions": {
                    "accessibility": {"status": "unavailable", "detail": "当前不是 macOS。"},
                    "screen_recording": {"status": "unavailable", "detail": "当前不是 macOS。"},
                },
            }
        try:
            backend = MacOSObservationBackend(DATA_DIR / "screenshots")
            observation = ObservationService(backend).observe()
        except ObservationUnavailable as error:
            return {
                "available": False,
                "reason": str(error),
                "permissions": {
                    "accessibility": {"status": "unknown", "detail": "无法完成 AX 观察。"},
                    "screen_recording": {"status": "unknown", "detail": "无法完成截图检查。"},
                },
            }

        self.observation = observation
        front_window = observation.data["front_window"]
        ax = observation.data.get("ax", {})
        screenshot = observation.data.get("screenshot")
        screenshot_path = self._valid_screenshot_path(screenshot)
        if screenshot_path is not None:
            self._screenshot_paths[observation.observation_id] = screenshot_path
        accessibility = dict(backend.accessibility_permission())
        if observation.source == "ax":
            screen_recording = {
                "status": "not_requested",
                "detail": "AX 元素树可用；为减少采集，未请求截图。",
            }
        else:
            screen_recording = {
                "status": "granted",
                "detail": "已在本机创建截图兜底；不会上传。",
            }
        self.trace.record(
            "observation.live",
            self.session.session_id,
            {
                "observation_id": observation.observation_id,
                "source": observation.source,
                "node_count": len(ax.get("nodes", [])),
                "has_screenshot": bool(screenshot),
            },
        )
        self.archive.save(self.session, self.trace)
        return {
            "available": True,
            "app_name": front_window.get("app_name") or front_window.get("title") or observation.app_bundle_id,
            "bundle_id": observation.app_bundle_id,
            "window_title": front_window.get("title") or "",
            "observation_id": observation.observation_id,
            "source": observation.source,
            "freshness_ms": observation.freshness_ms,
            "permissions": {
                "accessibility": accessibility,
                "screen_recording": screen_recording,
            },
            "ax": {"nodes": [_display_ax_node(node) for node in ax.get("nodes", [])], "truncated": bool(ax.get("truncated"))},
            "screenshot_url": f"/api/screenshots/{observation.observation_id}" if screenshot_path else None,
            "screenshot_kind": screenshot.get("kind") if isinstance(screenshot, dict) else None,
            "local_only": True,
        }

    @staticmethod
    def _valid_screenshot_path(screenshot: object) -> Path | None:
        if not isinstance(screenshot, dict) or not isinstance(screenshot.get("path"), str):
            return None
        path = Path(screenshot["path"]).resolve()
        screenshot_dir = (DATA_DIR / "screenshots").resolve()
        if path.suffix.lower() != ".png" or screenshot_dir not in path.parents or not path.is_file():
            return None
        return path

    def screenshot_path(self, observation_id: str) -> Path | None:
        path = self._screenshot_paths.get(observation_id)
        if path is None:
            return None
        return self._valid_screenshot_path({"path": str(path)})

    def launch_application(self, application: str, confirmed: bool) -> dict[str, object]:
        if self.session.status != "active":
            raise ValueError("会话已暂停；恢复后请重新读取真实前台应用。")
        if self.observation is None:
            raise ValueError("请先读取真实前台应用，以创建新鲜观察结果。")
        if application not in self.ALLOWED_APPLICATIONS:
            raise ValueError(f"不允许启动该应用：{application}")
        call = ToolCall("open_app", {"bundle_id": self.observation.app_bundle_id, "window_id": self.observation.window_id}, {"application": application}, {"observation_id": self.observation.observation_id}, "write")
        action = self.service.execute(self.session, call, self.observation, confirmed=confirmed, action_id=f"act_demo_{len(self.trace.events)}")
        self.archive.save(self.session, self.trace)
        return to_dict(action)

    def run_agent(self, task: str, confirmed: bool) -> dict[str, object]:
        if self.session.status != "active":
            raise ValueError("会话已暂停；恢复后请重新读取真实前台应用。")
        if self.observation is None:
            result = self.observe_real_front_window()
            if not result.get("available"):
                raise ValueError(str(result["reason"]))
        result = self.loop.run(self.session, task, self.observation, confirmed=confirmed)
        self.archive.save(self.session, self.trace)
        return result

    def pause(self) -> dict[str, object]:
        if self.session.status == "paused":
            return to_dict(self.session)
        self.session = replace(self.session, status="paused", updated_at=utc_now())
        self.trace.record("session.paused", self.session.session_id, {})
        self.archive.save(self.session, self.trace)
        self.observation = None
        return to_dict(self.session)

    def resume(self) -> dict[str, object]:
        if self.session.status == "active":
            return to_dict(self.session)
        self.session = replace(self.session, status="active", updated_at=utc_now())
        self.trace.record("session.resumed", self.session.session_id, {})
        self.archive.save(self.session, self.trace)
        self.observation = None
        return to_dict(self.session)

    def ledger_event(self) -> dict[str, object]:
        if not self.ledger.events:
            self.ledger.add_frame(FrameReference("frame_demo", "t0", "frames/demo.png", "macos-global-top-left", "com.example.Editor", 42))
            self.ledger.add_input(InputEvent("input_demo", "t1", "mouse", {"button": "left", "x": 680, "y": 28}, "frame_demo"))
        self.ledger.add_annotation(Annotation(f"note_{len(self.ledger.events)}", "t2", "User confirms this saves the current document.", "frame_demo", "input_demo"))
        return {"events": [to_dict(event) for event in self.ledger.events], "jsonl": self.ledger.to_jsonl()}

    def snapshot(self) -> dict[str, object]:
        return {"session": to_dict(self.session), "observation": _display_observation(self.observation), "trace": [to_dict(event) for event in self.trace.events], "ledger_count": len(self.ledger.events), "audit_path": str(self.archive.path_for(self.session.session_id))}


def _display_ax_node(node: object) -> dict[str, object]:
    """Expose useful element semantics without sending text field contents to UI."""
    if not isinstance(node, dict):
        return {}
    value = node.get("value")
    return {
        "ax_id": str(node.get("ax_id", "")),
        "role": str(node.get("role", "")),
        "title": str(node.get("title", "")),
        "value": "已隐藏" if value else "",
    }


def _display_observation(observation: Observation | None) -> dict[str, object] | None:
    """Keep state polling safe: it never includes AX values or file paths."""
    if observation is None:
        return None
    front_window = observation.data.get("front_window")
    return {
        "observation_id": observation.observation_id,
        "timestamp": observation.timestamp,
        "app_bundle_id": observation.app_bundle_id,
        "window_id": str(observation.window_id),
        "source": observation.source,
        "freshness_ms": observation.freshness_ms,
        "front_window": dict(front_window) if isinstance(front_window, dict) else {},
        "ax_node_count": len(observation.data.get("ax", {}).get("nodes", [])),
        "has_screenshot": isinstance(observation.data.get("screenshot"), dict),
    }


STATE = DemoState()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def _json(self, status: int, value: object) -> None:
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _request_body(self) -> dict[str, object]:
        size = int(self.headers.get("Content-Length", "0"))
        if not size:
            return {}
        try:
            return json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("请求体必须是 UTF-8 JSON。") from error

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            data = (ROOT / "demo_app.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/state":
            self._json(200, STATE.snapshot())
        elif path.startswith("/api/screenshots/"):
            screenshot = STATE.screenshot_path(path.removeprefix("/api/screenshots/"))
            if screenshot is None:
                self._json(404, {"error": "该观察没有可显示的本地截图"})
                return
            data = screenshot.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        try:
            path = urlparse(self.path).path
            body = self._request_body()
            if path == "/api/observe":
                result = STATE.observe()
            elif path == "/api/live-observation":
                result = STATE.observe_live_desktop()
            elif path == "/api/real-front-window":
                result = STATE.observe_real_front_window()
            elif path == "/api/launch-app":
                result = STATE.launch_application(self.headers.get("X-Application", ""), self.headers.get("X-Confirmed") == "true")
            elif path == "/api/agent-run":
                result = STATE.run_agent(str(body.get("task", "")), self.headers.get("X-Confirmed") == "true")
            elif path == "/api/pause":
                result = STATE.pause()
            elif path == "/api/resume":
                result = STATE.resume()
            elif path == "/api/ledger":
                result = STATE.ledger_event()
            else:
                self._json(404, {"error": "not found"})
                return
            self._json(200, result)
        except ValueError as error:
            self._json(400, {"error": str(error)})


if __name__ == "__main__":
    port = int(os.environ.get("LOCAL_AGENT_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Safe local Agent demo: http://127.0.0.1:{port}")
    server.serve_forever()
