"""Optional file and remote-syslog logging for TinySAMCP.

Logging stays off until the user turns it on from the status page. Full mode
records every AI tool request, every command sent to the device, and every
reply the device returns, so a test session can be reconstructed later.
"""

from __future__ import annotations

import json
import socket
import threading
from datetime import datetime, timezone
from typing import Any

from tinysamcp.errors import TinySAError

DEFAULT_FILE_PATH = "tinysamcp.log"
DEFAULT_SYSLOG_HOST = "127.0.0.1"
DEFAULT_SYSLOG_PORT = 514
DEFAULT_SYSLOG_PROTOCOL = "udp"


def default_logging_settings() -> dict[str, Any]:
    return {
        "enabled": False,
        "full": False,
        "dest_file": False,
        "dest_syslog": False,
        "file_path": DEFAULT_FILE_PATH,
        "syslog_host": DEFAULT_SYSLOG_HOST,
        "syslog_port": DEFAULT_SYSLOG_PORT,
        "syslog_protocol": DEFAULT_SYSLOG_PROTOCOL,
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return {"encoding": "hex", "data": value.hex()}
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)


def encode_payload(data: bytes | str) -> dict[str, Any]:
    """Keep text readable and still preserve the exact bytes."""
    if isinstance(data, str):
        raw = data.encode("utf-8", errors="surrogateescape")
        text = data
    else:
        raw = data
        try:
            text = raw.decode("utf-8")
            if "\ufffd" in text:
                raise UnicodeDecodeError("utf-8", raw, 0, 1, "replacement")
        except UnicodeDecodeError:
            return {"encoding": "hex", "length": len(raw), "data": raw.hex()}
    return {"encoding": "utf-8", "length": len(raw), "text": text, "hex": raw.hex()}


class LoggingFacility:
    """Process-local logger controlled by the status page."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._settings = default_logging_settings()
        self._last_error: str | None = None
        self._syslog: socket.socket | None = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            payload = dict(self._settings)
            payload["last_error"] = self._last_error
            payload["destinations"] = self._active_destinations_unlocked()
            return payload

    def update(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            next_settings = dict(self._settings)
            if "enabled" in body:
                next_settings["enabled"] = bool(body["enabled"])
            if "full" in body:
                next_settings["full"] = bool(body["full"])
            if "dest_file" in body:
                next_settings["dest_file"] = bool(body["dest_file"])
            if "dest_syslog" in body:
                next_settings["dest_syslog"] = bool(body["dest_syslog"])
            if "file_path" in body:
                path = str(body["file_path"] or "").strip()
                if not path:
                    raise TinySAError("Pass a log file path.")
                next_settings["file_path"] = path
            if "syslog_host" in body:
                host = str(body["syslog_host"] or "").strip()
                if not host:
                    raise TinySAError("Pass a remote syslog host.")
                next_settings["syslog_host"] = host
            if "syslog_port" in body:
                try:
                    port = int(body["syslog_port"])
                except (TypeError, ValueError) as exc:
                    raise TinySAError("Syslog port must be an integer.") from exc
                if port < 1 or port > 65535:
                    raise TinySAError("Syslog port must be from 1 to 65535.")
                next_settings["syslog_port"] = port
            if "syslog_protocol" in body:
                protocol = str(body["syslog_protocol"] or "").strip().lower()
                if protocol not in {"udp", "tcp"}:
                    raise TinySAError("Syslog protocol must be udp or tcp.")
                next_settings["syslog_protocol"] = protocol
            previous = self._settings
            self._close_syslog_unlocked()
            self._settings = next_settings
            self._last_error = None
            if next_settings["enabled"] and next_settings["dest_file"]:
                try:
                    self._ensure_file_unlocked()
                except TinySAError:
                    self._settings = previous
                    raise
            return self.snapshot()

    def close(self) -> None:
        with self._lock:
            self._close_syslog_unlocked()

    def log_ai_request(self, tool: str, arguments: dict[str, Any], raw: Any = None) -> None:
        request = {
            "tool": tool,
            "arguments": _jsonable(arguments),
        }
        if raw is not None:
            request["raw"] = _jsonable(raw)
        if self._full():
            self._emit(
                {
                    "kind": "ai_request",
                    "request": request,
                }
            )
            return
        self._emit({"kind": "ai_request", "tool": tool})

    def log_ai_raw(self, body: str) -> None:
        if not self._full():
            return
        parsed: Any
        try:
            parsed = json.loads(body) if body else body
        except json.JSONDecodeError:
            parsed = body
        self._emit({"kind": "ai_request_raw", "request": _jsonable(parsed), "body": body})

    def log_device_sent(self, command: str, payload: bytes | str) -> None:
        if self._full():
            self._emit(
                {
                    "kind": "device_sent",
                    "command": command,
                    "payload": encode_payload(payload),
                }
            )
            return
        self._emit({"kind": "device_sent", "command": command})

    def log_device_reply(self, command: str, payload: bytes | str) -> None:
        if self._full():
            self._emit(
                {
                    "kind": "device_reply",
                    "command": command,
                    "payload": encode_payload(payload),
                }
            )
            return
        self._emit({"kind": "device_reply", "command": command})

    def log_device_refused(self, command: str, reason: str) -> None:
        self._emit({"kind": "device_refused", "command": command, "reason": reason})

    def _full(self) -> bool:
        with self._lock:
            return bool(self._settings["enabled"] and self._settings["full"])

    def _emit(self, event: dict[str, Any]) -> None:
        with self._lock:
            if not self._settings["enabled"]:
                return
            if not self._settings["dest_file"] and not self._settings["dest_syslog"]:
                return
            record = {"ts": _utc_now(), **event}
            line = json.dumps(record, ensure_ascii=False, default=str)
            if self._settings["dest_file"]:
                self._write_file_unlocked(line)
            if self._settings["dest_syslog"]:
                self._write_syslog_unlocked(line)

    def _active_destinations_unlocked(self) -> list[str]:
        if not self._settings["enabled"]:
            return []
        names = []
        if self._settings["dest_file"]:
            names.append("file")
        if self._settings["dest_syslog"]:
            names.append("syslog")
        return names

    def _ensure_file_unlocked(self) -> None:
        path = self._settings["file_path"]
        try:
            parent = _parent_dir(path)
            if parent:
                import os

                os.makedirs(parent, exist_ok=True)
            with open(path, "a", encoding="utf-8"):
                pass
        except OSError as exc:
            self._last_error = f"Could not open log file {path}: {exc}"
            raise TinySAError(self._last_error) from exc

    def _write_file_unlocked(self, line: str) -> None:
        path = self._settings["file_path"]
        try:
            parent = _parent_dir(path)
            if parent:
                import os

                os.makedirs(parent, exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as exc:
            self._last_error = f"Could not write log file {path}: {exc}"

    def _write_syslog_unlocked(self, line: str) -> None:
        host = self._settings["syslog_host"]
        port = int(self._settings["syslog_port"])
        protocol = self._settings["syslog_protocol"]
        message = _syslog_datagram(line)
        try:
            if protocol == "tcp":
                with socket.create_connection((host, port), timeout=2.0) as sock:
                    sock.sendall(message + b"\n")
                return
            sock = self._udp_socket_unlocked()
            sock.sendto(message, (host, port))
        except OSError as exc:
            self._last_error = f"Could not send syslog to {host}:{port}: {exc}"
            self._close_syslog_unlocked()

    def _udp_socket_unlocked(self) -> socket.socket:
        if self._syslog is None:
            self._syslog = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        return self._syslog

    def _close_syslog_unlocked(self) -> None:
        if self._syslog is not None:
            try:
                self._syslog.close()
            except OSError:
                pass
            self._syslog = None


def _parent_dir(path: str) -> str:
    import os

    parent = os.path.dirname(os.path.abspath(path))
    return parent


def _syslog_datagram(line: str) -> bytes:
    # RFC 3164: user.info
    pri = 14
    host = socket.gethostname() or "localhost"
    stamp = datetime.now().strftime("%b %d %H:%M:%S")
    text = f"<{pri}>{stamp} {host} tinysamcp: {line}"
    return text.encode("utf-8", errors="replace")
