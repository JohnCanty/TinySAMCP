"""Session backend: local analyzer, or the already-running local service."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Protocol

from tinysamcp.session import SESSION, AnalyzerSession


class Backend(Protocol):
    def snapshot(self) -> dict[str, Any]: ...
    def list_ports(self) -> list[dict[str, Any]]: ...
    def connect(self, port: str | None = None) -> dict[str, Any]: ...
    def disconnect(self) -> dict[str, Any]: ...
    def identify(self) -> dict[str, Any]: ...
    def device_info(self) -> dict[str, Any]: ...
    def read_sweep(self) -> dict[str, Any]: ...
    def read_trace_settings(self) -> dict[str, Any]: ...
    def read_rbw(self) -> dict[str, Any]: ...
    def read_frequencies(self) -> dict[str, Any]: ...
    def read_trace(self, which: int = 2) -> dict[str, Any]: ...
    def read_status(self) -> dict[str, Any]: ...
    def read_markers(self) -> dict[str, Any]: ...
    def read_battery(self) -> dict[str, Any]: ...
    def capture_screenshot(self) -> dict[str, Any]: ...
    def list_device_commands(self) -> dict[str, Any]: ...
    def write_permissions(self) -> dict[str, Any]: ...
    def set_sweep(
        self,
        start: int | float | str,
        stop: int | float | str,
        points: int | None = None,
    ) -> dict[str, Any]: ...
    def set_rbw(self, value: str | int | float) -> dict[str, Any]: ...
    def set_marker(
        self,
        marker_id: int,
        action: str,
        value: int | float | str | None = None,
    ) -> dict[str, Any]: ...
    def set_trace_settings(
        self,
        unit: str | None = None,
        scale: str | float | None = None,
        reflevel: str | float | None = None,
    ) -> dict[str, Any]: ...
    def pause_sweep(self) -> dict[str, Any]: ...
    def resume_sweep(self) -> dict[str, Any]: ...
    def run_nanovna_write(self, name: str, arguments: str = "") -> dict[str, Any]: ...


DEFAULT_HOST = os.environ.get("TINYSAMCP_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("TINYSAMCP_PORT", "8765"))


def service_url(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    return f"http://{host}:{port}"


def service_is_up(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> bool:
    try:
        with urllib.request.urlopen(f"{service_url(host, port)}/api/health", timeout=0.4) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class RemoteBackend:
    """Talk to a TinySAMCP service that already owns the serial port."""

    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def snapshot(self) -> dict[str, Any]:
        return self._get("/api/status")

    def list_ports(self) -> list[dict[str, Any]]:
        return self._get("/api/ports")["ports"]

    def connect(self, port: str | None = None) -> dict[str, Any]:
        return self._post("/api/connect", {"port": port} if port else {})

    def disconnect(self) -> dict[str, Any]:
        return self._post("/api/disconnect", {})

    def identify(self) -> dict[str, Any]:
        return self._get("/api/identify")

    def device_info(self) -> dict[str, Any]:
        return self._get("/api/device")

    def read_sweep(self) -> dict[str, Any]:
        return self._get("/api/sweep")

    def read_trace_settings(self) -> dict[str, Any]:
        return self._get("/api/trace-settings")

    def read_rbw(self) -> dict[str, Any]:
        return self._get("/api/rbw")

    def read_frequencies(self) -> dict[str, Any]:
        return self._get("/api/frequencies")

    def read_trace(self, which: int = 2) -> dict[str, Any]:
        return self._get(f"/api/trace?which={which}")

    def read_status(self) -> dict[str, Any]:
        return self._get("/api/device-status")

    def read_markers(self) -> dict[str, Any]:
        return self._get("/api/markers")

    def read_battery(self) -> dict[str, Any]:
        return self._get("/api/battery")

    def capture_screenshot(self) -> dict[str, Any]:
        return self._request("GET", "/api/screenshot", timeout=90)

    def list_device_commands(self) -> dict[str, Any]:
        return self._get("/api/help")

    def write_permissions(self) -> dict[str, Any]:
        return self._get("/api/permissions")

    def set_sweep(
        self,
        start: int | float | str,
        stop: int | float | str,
        points: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"start": start, "stop": stop}
        if points is not None:
            body["points"] = points
        return self._post("/api/sweep", body)

    def set_rbw(self, value: str | int | float) -> dict[str, Any]:
        return self._post("/api/rbw", {"value": value})

    def set_marker(
        self,
        marker_id: int,
        action: str,
        value: int | float | str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"id": marker_id, "action": action}
        if value is not None:
            body["value"] = value
        return self._post("/api/markers", body)

    def set_trace_settings(
        self,
        unit: str | None = None,
        scale: str | float | None = None,
        reflevel: str | float | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if unit is not None:
            body["unit"] = unit
        if scale is not None:
            body["scale"] = scale
        if reflevel is not None:
            body["reflevel"] = reflevel
        return self._post("/api/trace-settings", body)

    def pause_sweep(self) -> dict[str, Any]:
        return self._post("/api/pause", {})

    def resume_sweep(self) -> dict[str, Any]:
        return self._post("/api/resume", {})

    def run_nanovna_write(self, name: str, arguments: str = "") -> dict[str, Any]:
        return self._post("/api/nanovna-write", {"name": name, "arguments": arguments})

    def log_ai_request(self, tool: str, arguments: dict[str, Any], raw: Any = None) -> None:
        try:
            self._post("/api/logging/ai-request", {"tool": tool, "arguments": arguments, "raw": raw})
        except Exception:
            return

    def _get(self, path: str) -> dict[str, Any]:
        return self._request("GET", path)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", path, body)

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        timeout: float = 30,
    ) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(detail)
                message = payload.get("error") or detail
            except json.JSONDecodeError:
                message = detail or str(exc)
            raise RuntimeError(message) from exc
        if isinstance(payload, dict) and payload.get("error"):
            raise RuntimeError(str(payload["error"]))
        return payload


def choose_backend(session: AnalyzerSession | None = None) -> Backend:
    if service_is_up():
        return RemoteBackend(service_url())
    return session or SESSION
