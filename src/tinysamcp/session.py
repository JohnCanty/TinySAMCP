"""Connection state and read-oriented analyzer operations."""

from __future__ import annotations

import threading
from typing import Any, Callable

from tinysamcp.errors import IdentifyError, NotConnectedError, TinySAError, WriteDisabledError
from tinysamcp.link import SerialLink, open_serial
from tinysamcp.permissions import (
    WRITE_TOOL_NAMES,
    WRITE_TOOLS,
    default_write_permissions,
    permission_label,
)
from tinysamcp.ports import SerialPortInfo, list_serial_ports, preferred_port
from tinysamcp.protocol import (
    TRACE_UNITS,
    classify_version,
    format_frequency_token,
    is_write_command,
    parse_frequency_hz,
    parse_numbers,
    parse_rbw_hz,
    parse_trace_unit,
    parse_vbat_volts,
)

PortOpener = Callable[[str], Any]


class AnalyzerSession:
    """Owns at most one USB serial connection to a tinySA."""

    def __init__(self, opener: PortOpener | None = None) -> None:
        self._opener = opener or open_serial
        self._lock = threading.RLock()
        self._link: SerialLink | None = None
        self._port: str | None = None
        self._identity: dict[str, str] | None = None
        self._last_error: str | None = None
        self._write_permissions = default_write_permissions()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            ports = [port.as_dict() for port in self._safe_ports()]
            connected = self._link is not None
            allowed = [name for name, on in self._write_permissions.items() if on]
            if connected and self._identity:
                if allowed:
                    message = (
                        f"Connected to {self._identity['model']} on {self._port}. "
                        "Read tools are ready. Some write tools are enabled."
                    )
                else:
                    message = (
                        f"Connected to {self._identity['model']} on {self._port}. "
                        "Ready for read-only measurements."
                    )
            elif connected:
                message = f"Connected on {self._port}."
            else:
                message = "No tinySA is connected. Ready to connect."
            return {
                "connected": connected,
                "ready": True,
                "message": message,
                "port": self._port,
                "identity": self._identity,
                "last_error": self._last_error,
                "ports": ports,
                "write_permissions": dict(self._write_permissions),
                "write_tools": [dict(item) for item in WRITE_TOOLS],
                "writes_enabled": bool(allowed),
            }

    def list_ports(self) -> list[dict[str, Any]]:
        return [port.as_dict() for port in self._safe_ports()]

    def connect(self, port: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._link is not None:
                raise TinySAError(f"Already connected on {self._port}. Disconnect first.")
            chosen = port or preferred_port(self._safe_ports())
            if not chosen:
                self._last_error = "No likely tinySA serial port was found."
                raise TinySAError(
                    "No tinySA is connected. Plug in a tinySA or tinySA Ultra, "
                    "or pass the serial device path."
                )
            try:
                serial_port = self._opener(chosen)
                link = SerialLink(serial_port)
                link.disable_screen_push()
                version = link.command("version")
                identity = classify_version(version)
            except IdentifyError:
                self._close_quietly(locals().get("link"), locals().get("serial_port"))
                self._last_error = "The serial device is not a tinySA."
                raise
            except Exception as exc:
                self._close_quietly(locals().get("link"), locals().get("serial_port"))
                self._last_error = str(exc)
                raise TinySAError(f"Could not connect on {chosen}: {exc}") from exc
            self._link = link
            self._port = chosen
            self._identity = identity
            self._last_error = None
            return self.identify()

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self._link is not None:
                self._link.close()
            self._link = None
            self._port = None
            self._identity = None
            self._last_error = None
            return self.snapshot()

    def identify(self) -> dict[str, Any]:
        with self._lock:
            link = self._require()
            version = link.command("version")
            identity = classify_version(version)
            self._identity = identity
            return {
                "port": self._port,
                "model": identity["model"],
                "kind": identity["kind"],
                "firmware": identity["firmware"],
                "version_text": version,
            }

    def device_info(self) -> dict[str, Any]:
        with self._lock:
            link = self._require()
            info = link.command("info", timeout=5.0)
            version = link.command("version")
            identity = classify_version(version)
            self._identity = identity
            battery = None
            vbat_text = ""
            try:
                vbat_text = link.command("vbat")
                battery = parse_vbat_volts(vbat_text)
            except TinySAError as exc:
                vbat_text = str(exc)
            status = ""
            try:
                status = link.command("status")
            except TinySAError as exc:
                status = str(exc)
            return {
                "port": self._port,
                "model": identity["model"],
                "firmware": identity["firmware"],
                "version_text": version,
                "info_text": info,
                "battery_volts": battery,
                "vbat_text": vbat_text,
                "status_text": status,
            }

    def read_sweep(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("sweep")
            return {"sweep_text": text, "port": self._port}

    def read_trace_settings(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("trace")
            return {
                "trace_text": text,
                "unit": parse_trace_unit(text),
                "port": self._port,
            }

    def read_rbw(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("rbw")
            return {"rbw_text": text, "rbw_hz": parse_rbw_hz(text), "port": self._port}

    def read_frequencies(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("frequencies", timeout=5.0)
            values = parse_numbers(text)
            return {"frequencies_hz": values, "count": len(values), "port": self._port}

    def read_trace(self, which: int = 2) -> dict[str, Any]:
        if which not in (0, 1, 2):
            raise TinySAError("Trace index must be 0 (temp), 1 (stored), or 2 (measurement).")
        with self._lock:
            link = self._require()
            freq_text = link.command("frequencies", timeout=5.0)
            data_text = link.command(f"data {which}", timeout=5.0)
            if "keypad active" in data_text.lower():
                raise TinySAError("The tinySA keypad is open, so there is no sweep data to read.")
            freqs = parse_numbers(freq_text)
            values = parse_numbers(data_text)
            unit = None
            try:
                unit = parse_trace_unit(link.command("trace"))
            except TinySAError:
                unit = None
            if freqs and values and len(freqs) != len(values):
                raise TinySAError(
                    f"Frequency count {len(freqs)} does not match level count {len(values)}. "
                    "The sweep may have changed during the read."
                )
            peak = _peak(freqs, values)
            return {
                "port": self._port,
                "trace": which,
                "unit": unit,
                "count": len(values),
                "frequencies_hz": freqs,
                "levels": values,
                "peak": peak,
                "raw_data": data_text,
            }

    def read_status(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("status")
            return {"status_text": text, "port": self._port}

    def read_markers(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("marker")
            return {"marker_text": text, "port": self._port}

    def read_battery(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("vbat")
            return {
                "vbat_text": text,
                "battery_volts": parse_vbat_volts(text),
                "port": self._port,
            }

    def list_device_commands(self) -> dict[str, Any]:
        with self._lock:
            text = self._require().command("help", timeout=5.0)
            return {"help_text": text, "port": self._port}

    def write_permissions(self) -> dict[str, Any]:
        with self._lock:
            return {
                "write_permissions": dict(self._write_permissions),
                "write_tools": [dict(item) for item in WRITE_TOOLS],
                "writes_enabled": any(self._write_permissions.values()),
            }

    def set_write_permission(self, name: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            if name not in self._write_permissions:
                raise TinySAError(f"Unknown write permission: {name}")
            self._write_permissions[name] = bool(enabled)
            return self.write_permissions()

    def set_all_write_permissions(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            for name in WRITE_TOOL_NAMES:
                self._write_permissions[name] = bool(enabled)
            return self.write_permissions()

    def set_sweep(
        self,
        start: int | float | str,
        stop: int | float | str,
        points: int | None = None,
    ) -> dict[str, Any]:
        start_token = _frequency_arg(start, "start")
        stop_token = _frequency_arg(stop, "stop")
        command = f"sweep {start_token} {stop_token}"
        if points is not None:
            if not isinstance(points, int) or isinstance(points, bool) or points < 1 or points > 450:
                raise TinySAError("Sweep point count must be an integer from 1 to 450.")
            command = f"{command} {points}"
        with self._lock:
            reply = self._write("set_sweep", command)
            sweep = self.read_sweep()
            sweep["command"] = command
            sweep["reply"] = reply
            return sweep

    def set_rbw(self, value: str | int | float) -> dict[str, Any]:
        token = _rbw_arg(value)
        with self._lock:
            reply = self._write("set_rbw", f"rbw {token}")
            current = self.read_rbw()
            current["command"] = f"rbw {token}"
            current["reply"] = reply
            current["requested"] = token
            return current

    def set_marker(
        self,
        marker_id: int,
        action: str,
        value: int | float | str | None = None,
    ) -> dict[str, Any]:
        if marker_id not in {1, 2, 3, 4}:
            raise TinySAError("Marker id must be 1, 2, 3, or 4.")
        action_text = str(action).strip()
        lowered = action_text.lower()
        if lowered in {"on", "off", "peak"}:
            command = f"marker {marker_id} {lowered}"
        elif lowered in {"frequency", "freq"}:
            if value is None:
                raise TinySAError("Moving a marker by frequency needs a frequency.")
            command = f"marker {marker_id} {_frequency_arg(value, 'frequency')}"
        elif lowered == "index":
            if value is None or not str(value).isdigit():
                raise TinySAError("Moving a marker by index needs a point index.")
            command = f"marker {marker_id} {int(value)}"
        elif parse_frequency_hz(action_text) is not None or action_text.isdigit():
            command = f"marker {marker_id} {action_text}"
        else:
            raise TinySAError(
                "Marker action must be on, off, peak, a frequency, or a point index."
            )
        with self._lock:
            reply = self._write("set_marker", command)
            markers = self.read_markers()
            markers["command"] = command
            markers["reply"] = reply
            return markers

    def set_trace_settings(
        self,
        unit: str | None = None,
        scale: str | float | None = None,
        reflevel: str | float | None = None,
    ) -> dict[str, Any]:
        commands: list[str] = []
        if unit is not None:
            unit_text = str(unit).strip()
            if unit_text not in TRACE_UNITS:
                raise TinySAError(
                    "Trace unit must be one of: " + ", ".join(sorted(TRACE_UNITS)) + "."
                )
            commands.append(f"trace {unit_text}")
        if scale is not None:
            commands.append(f"trace scale {_trace_level_arg(scale, 'scale')}")
        if reflevel is not None:
            commands.append(f"trace reflevel {_trace_level_arg(reflevel, 'reflevel')}")
        if not commands:
            raise TinySAError("Set a trace unit, scale, or reference level.")
        with self._lock:
            replies = [self._write("set_trace_settings", command) for command in commands]
            settings = self.read_trace_settings()
            settings["commands"] = commands
            settings["replies"] = replies
            return settings

    def pause_sweep(self) -> dict[str, Any]:
        with self._lock:
            reply = self._write("pause_sweep", "pause")
            status = self.read_status()
            status["command"] = "pause"
            status["reply"] = reply
            return status

    def resume_sweep(self) -> dict[str, Any]:
        with self._lock:
            reply = self._write("resume_sweep", "resume")
            status = self.read_status()
            status["command"] = "resume"
            status["reply"] = reply
            return status

    def _write(self, permission: str, command: str) -> str:
        if not self._write_permissions.get(permission):
            label = permission_label(permission)
            raise WriteDisabledError(
                f"Write tool {permission} ({label}) is off. "
                "Turn that permission on from the TinySAMCP page before an AI can change this setting. "
                "Nothing was sent to the radio."
            )
        if not is_write_command(command):
            raise TinySAError(f"Refusing to send a command that can change settings: {command}")
        return self._require().command(command, write_permitted=True)

    def _require(self) -> SerialLink:
        if self._link is None:
            raise NotConnectedError("No tinySA is connected. Connect first.")
        return self._link

    def _safe_ports(self) -> list[SerialPortInfo]:
        try:
            return list_serial_ports()
        except Exception:
            return []

    @staticmethod
    def _close_quietly(link: SerialLink | None, serial_port: Any) -> None:
        if link is not None:
            try:
                link.close()
                return
            except Exception:
                pass
        if serial_port is not None:
            try:
                serial_port.close()
            except Exception:
                pass


def _frequency_arg(value: int | float | str, label: str) -> str:
    try:
        return format_frequency_token(value)
    except ValueError as exc:
        raise TinySAError(f"Invalid sweep {label} frequency: {value}") from exc


def _rbw_arg(value: str | int | float) -> str:
    if isinstance(value, str) and value.strip().lower() == "auto":
        return "auto"
    token = str(value).strip()
    if token.lower().endswith("khz"):
        token = token[:-3].strip()
    try:
        khz = float(token)
    except ValueError as exc:
        raise TinySAError("RBW must be auto or a value in kHz.") from exc
    if not 0.3 <= khz <= 600:
        raise TinySAError("RBW must be auto or between 0.3 and 600 kHz.")
    if khz == int(khz):
        return str(int(khz))
    return str(khz)


def _trace_level_arg(value: str | float, label: str) -> str:
    if isinstance(value, str) and value.strip().lower() == "auto":
        return "auto"
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TinySAError(f"Trace {label} must be auto or a number.") from exc
    if number == int(number):
        return str(int(number))
    return str(number)


def _peak(freqs: list[float], values: list[float]) -> dict[str, float] | None:
    if not freqs or not values or len(freqs) != len(values):
        return None
    index = max(range(len(values)), key=lambda i: values[i])
    return {"index": float(index), "frequency_hz": freqs[index], "level": values[index]}


SESSION = AnalyzerSession()
