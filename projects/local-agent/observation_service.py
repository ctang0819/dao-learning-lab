"""AX-first observation service for the local macOS agent.

The service has no ability to act.  It records the frontmost app/window and
Accessibility snapshot before falling back to an explicitly stored screenshot.
The backend seam lets this policy be tested without macOS permissions.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import platform
import subprocess
import time
from typing import Any, Mapping, Protocol
from uuid import uuid4

from agent_contract import Observation, utc_now


class ObservationUnavailable(RuntimeError):
    """A permission, platform, or runtime capability prevents observation."""


@dataclass(frozen=True)
class WindowContext:
    app_bundle_id: str
    window_id: int | str
    coordinate_space: str = "macos-global-top-left"
    title: str | None = None


class ObservationBackend(Protocol):
    def front_window(self) -> WindowContext: ...

    def ax_snapshot(self, window: WindowContext) -> Mapping[str, Any]: ...

    def capture_window(self, window: WindowContext) -> Mapping[str, Any]: ...


class ObservationService:
    """Produces fresh, targetable observations without exposing privileged APIs."""

    def __init__(self, backend: ObservationBackend) -> None:
        self._backend = backend

    def observe(self) -> Observation:
        started = time.monotonic()
        window = self._backend.front_window()
        ax_error: str | None = None
        try:
            ax_data = dict(self._backend.ax_snapshot(window))
        except ObservationUnavailable as error:
            ax_data = {}
            ax_error = str(error)

        # A snapshot with no nodes has no semantic target for the planner, so it
        # is treated like unavailable AX and uses visual fallback.
        if ax_data.get("nodes"):
            data: dict[str, Any] = {"front_window": _window_data(window), "ax": ax_data}
            source = "ax"
        else:
            screenshot = dict(self._backend.capture_window(window))
            data = {"front_window": _window_data(window), "screenshot": screenshot}
            if ax_data:
                data["ax"] = ax_data
            if ax_error:
                data["ax_unavailable"] = ax_error
            source = "screenshot"

        elapsed_ms = int((time.monotonic() - started) * 1000)
        return Observation(
            observation_id=f"obs_{uuid4().hex}",
            timestamp=utc_now(),
            app_bundle_id=window.app_bundle_id,
            window_id=window.window_id,
            coordinate_space=window.coordinate_space,
            source=source,
            data=data,
            freshness_ms=elapsed_ms,
        )

    @staticmethod
    def inspect(observation: Observation, ax_id: str) -> Mapping[str, Any]:
        """Return a single node only from this immutable observation snapshot."""
        for node in observation.data.get("ax", {}).get("nodes", []):
            if node.get("ax_id") == ax_id:
                return dict(node)
        raise KeyError(f"ax node not found in observation {observation.observation_id}: {ax_id}")


def _window_data(window: WindowContext) -> dict[str, Any]:
    return {
        "bundle_id": window.app_bundle_id,
        "window_id": window.window_id,
        "coordinate_space": window.coordinate_space,
        "title": window.title,
    }


class MacOSObservationBackend:
    """Optional PyObjC-backed macOS observer with `screencapture` fallback.

    A packaged app should replace the command-line screenshot adapter with its
    ScreenCaptureKit bridge; the contract intentionally remains unchanged.
    """

    def __init__(self, screenshot_dir: str | Path) -> None:
        if platform.system() != "Darwin":
            raise ObservationUnavailable("macOS observation requires Darwin")
        self._screenshot_dir = Path(screenshot_dir)

    def _frameworks(self) -> tuple[Any, Any]:
        try:
            import AppKit  # type: ignore[import-not-found]
            import Quartz  # type: ignore[import-not-found]
        except ImportError as error:
            raise ObservationUnavailable("PyObjC AppKit/Quartz is required for AX observation") from error
        return AppKit, Quartz

    def front_window(self) -> WindowContext:
        app_kit, quartz = self._frameworks()
        app = app_kit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            raise ObservationUnavailable("no frontmost application")
        bundle_id = str(app.bundleIdentifier() or "unknown.bundle")
        pid = int(app.processIdentifier())
        app_element = quartz.AXUIElementCreateApplication(pid)
        error, focused = quartz.AXUIElementCopyAttributeValue(app_element, quartz.kAXFocusedWindowAttribute, None)
        if error != quartz.kAXErrorSuccess or focused is None:
            raise ObservationUnavailable("Accessibility permission or focused window unavailable")
        error, title = quartz.AXUIElementCopyAttributeValue(focused, quartz.kAXTitleAttribute, None)
        return WindowContext(bundle_id, f"ax-window:{pid}", title=str(title) if error == quartz.kAXErrorSuccess else None)

    def ax_snapshot(self, window: WindowContext) -> Mapping[str, Any]:
        app_kit, quartz = self._frameworks()
        if not quartz.AXIsProcessTrusted():
            raise ObservationUnavailable("Accessibility permission has not been granted")
        app = app_kit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            raise ObservationUnavailable("no frontmost application")
        root = quartz.AXUIElementCreateApplication(int(app.processIdentifier()))
        error, focused = quartz.AXUIElementCopyAttributeValue(root, quartz.kAXFocusedWindowAttribute, None)
        if error != quartz.kAXErrorSuccess or focused is None:
            raise ObservationUnavailable("focused AX window unavailable")
        nodes: list[dict[str, Any]] = []
        self._walk(quartz, focused, nodes, [])
        return {"nodes": nodes, "truncated": False}

    def _walk(self, quartz: Any, element: Any, nodes: list[dict[str, Any]], path: list[int], limit: int = 500) -> None:
        if len(nodes) >= limit:
            return
        def attr(name: Any) -> Any:
            error, value = quartz.AXUIElementCopyAttributeValue(element, name, None)
            return value if error == quartz.kAXErrorSuccess else None
        node = {"ax_id": "ax:" + ".".join(map(str, path or [0])), "role": str(attr(quartz.kAXRoleAttribute) or ""),
                "title": str(attr(quartz.kAXTitleAttribute) or ""), "value": str(attr(quartz.kAXValueAttribute) or "")}
        nodes.append(node)
        children = attr(quartz.kAXChildrenAttribute) or []
        for index, child in enumerate(children):
            self._walk(quartz, child, nodes, [*path, index], limit)

    def capture_window(self, window: WindowContext) -> Mapping[str, Any]:
        self._screenshot_dir.mkdir(parents=True, exist_ok=True)
        path = self._screenshot_dir / f"{uuid4().hex}.png"
        # Window IDs from AX are not CGWindowIDs, so capture the visible screen
        # until the native ScreenCaptureKit bridge supplies a concrete ID.
        result = subprocess.run(["/usr/sbin/screencapture", "-x", str(path)], capture_output=True, text=True)
        if result.returncode != 0:
            raise ObservationUnavailable(f"screen capture failed: {result.stderr.strip() or result.returncode}")
        return {"path": str(path), "kind": "screen"}


__all__ = ["MacOSObservationBackend", "ObservationBackend", "ObservationService", "ObservationUnavailable", "WindowContext"]
