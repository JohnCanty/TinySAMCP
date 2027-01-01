"""Connection state and read-oriented analyzer operations."""

from __future__ import annotations

import threading
from typing import Any, Callable

from tinysamcp.errors import IdentifyError, NotConnectedError, TinySAError, WriteDisabledError
from tinysamcp.link import SerialLink, open_serial
from tinysamcp.logging_facility import LoggingFacility
from tinysamcp.permissions import (
    WRITE_TOOL_NAMES,
    default_write_permissions,
    permission_label,
)
from tinysamcp.ports import SerialPortInfo, list_serial_ports, preferred_port
from tinysamcp.profiles import (
    DEFAULT_PROFILE,
    NANOVNA_PROFILES,
    PROFILE_EASYSA,
    PROFILE_FACTORY,
    PROFILE_MATCHDAY,
    PROFILE_RIGEXPERT,
    PROFILE_TINYSA,
    RIGEXPERT_PROFILES,
    SPECTRUM_PROFILES,
    classify_banner,
    command_catalog,
    identity_payload,
    magnitudes_db,
    mismatch_message,
    parse_complex_pairs,
    profile_choices,
    profile_label,
    require_profile,
    unsupported,
    write_tools_for,
)
from tinysamcp.protocol import (
    TRACE_UNITS,
    format_frequency_token,
    is_write_command,
    parse_frequency_hz,
    parse_numbers,
    parse_rbw_hz,
    parse_trace_unit,
    parse_vbat_volts,
)

PortOpener = Callable[[str], Any]


def open_analyzer_port(path: str) -> Any:
    from tinysamcp.rigexpert_link import FAKE_PORTS, is_hid_path, open_hid

    if path in FAKE_PORTS:
        return FAKE_PORTS[path]
    if is_hid_path(path):
        return open_hid(path)
    return open_serial(path)


class AnalyzerSession:
    """Owns at most one USB serial connection to the selected analyzer."""

    def __init__(self, opener: PortOpener | None = None) -> None:
        self._opener = opener or open_analyzer_port
        self._lock = threading.RLock()
        self._link: SerialLink | None = None
        self._port: str | None = None
        self._identity: dict[str, str] | None = None
        self._last_error: str | None = None
        self._write_permissions = default_write_permissions()
        self._profile = DEFAULT_PROFILE
        self._rigexpert_sweep: dict[str, float | int] | None = None
        self._last_screenshot: bytes | None = None
        self._logging = LoggingFacility()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            ports = [port.as_dict() for port in self._safe_ports()]
            connected = self._link is not None
            write_tools = write_tools_for(self._profile, self._family(), self._board())
            allowed_names = {item["name"] for item in write_tools}
            allowed = [
                name
                for name, on in self._write_permissions.items()
                if on and name in allowed_names
            ]
            selected = profile_label(self._profile)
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
                if self._identity.get("packed_serial"):
                    message += " Experimental AA-55 packed serial protocol."
            elif connected:
                message = f"Connected on {self._port}."
            else:
                message = f"No device is connected. Selected device: {selected}. Ready to connect."
            return {
                "connected": connected,
                "ready": True,
                "message": message,
                "port": self._port,
                "identity": self._identity,
                "last_error": self._last_error,
                "ports": ports,
                "write_permissions": {
                    name: bool(self._write_permissions.get(name))
                    for name in allowed_names
                },
                "write_tools": write_tools,
                "writes_enabled": bool(allowed),
                "selected_profile": self._profile,
                "selected_device": selected,
                "device_profiles": profile_choices(),
                "command_family": self._family(),
                "logging": self._logging.snapshot(),
            }

    def list_ports(self) -> list[dict[str, Any]]:
        return [port.as_dict() for port in self._safe_ports()]

    def device_selection(self) -> dict[str, Any]:
        with self._lock:
            return {
                "selected_profile": self._profile,
                "selected_device": profile_label(self._profile),
                "device_profiles": profile_choices(),
            }

    def set_device_profile(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            try:
                chosen = require_profile(str(profile_id))
            except ValueError as exc:
                raise TinySAError(str(exc)) from exc
            if self._link is not None and chosen != self._profile:
                raise TinySAError("Disconnect before choosing a different device.")
            self._profile = chosen
            self._last_error = None
            return self.snapshot()

    def connect(self, port: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._link is not None:
                raise TinySAError(f"Already connected on {self._port}. Disconnect first.")
            chosen = port or preferred_port(self._safe_ports())
            selected = profile_label(self._profile)
            if not chosen:
                self._last_error = "No likely analyzer serial port was found."
                raise TinySAError(
                    f"No device is connected. Plug in the selected {selected}, "
                    "or pass the serial device path."
                )
            link = None
            serial_port = None
            try:
                if self._profile in RIGEXPERT_PROFILES:
                    identity, version, info, link, serial_port = self._connect_rigexpert(chosen)
                    self._accept_or_refuse(identity, version, info)
                    self._link = link
                    self._port = chosen
                    self._identity = identity
                    self._last_error = None
                    self._rigexpert_sweep = None
                    return self.identify()
                serial_port = self._opener(chosen)
                link = SerialLink(
                    serial_port,
                    profile=self._profile,
                    family=self._family_for_profile(),
                    traffic=self._logging,
                )
                if self._profile in SPECTRUM_PROFILES:
                    link.disable_screen_push()
                else:
                    link.resync()
                identity, version, info = self._read_identity(link)
                self._accept_or_refuse(identity, version, info)
                if identity.get("family") == "dislord":
                    link.profile = self._profile
                    link.family = "dislord"
                    link.disable_screen_push()
                    identity, version, info = self._read_identity(link)
                    self._accept_or_refuse(identity, version, info)
                link.profile = self._profile
                link.family = identity.get("family") or self._family_for_profile()
                link.board = self._board_for(identity, info)
            except IdentifyError as exc:
                self._close_quietly(link, serial_port)
                self._last_error = str(exc)
                raise
            except Exception as exc:
                self._close_quietly(link, serial_port)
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
            self._last_screenshot = None
            return self.snapshot()

    def identify(self) -> dict[str, Any]:
        with self._lock:
            link = self._require()
            if self._profile in RIGEXPERT_PROFILES:
                identity, version, info = self._read_rigexpert_identity(link)
                self._accept_or_refuse(identity, version, info)
                self._identity = identity
                return identity_payload(identity, self._port, version, info)
            identity, version, info = self._read_identity(link)
            self._accept_or_refuse(identity, version, info)
            self._identity = identity
            link.family = identity.get("family") or link.family
            link.board = self._board_for(identity, info)
            return identity_payload(identity, self._port, version, info)

    def device_info(self) -> dict[str, Any]:
        with self._lock:
            link = self._require()
            if self._profile in RIGEXPERT_PROFILES:
                identity, version, info = self._read_rigexpert_identity(link)
                self._accept_or_refuse(identity, version, info)
                self._identity = identity
                return {
                    "port": self._port,
                    "profile": identity["profile"],
                    "model": identity["model"],
                    "firmware": identity["firmware"],
                    "version_text": version,
                    "info_text": info,
                    "battery_volts": None,
                    "vbat_text": unsupported(self._profile, "read_battery"),
                    "status_text": unsupported(self._profile, "read_status"),
                }
            identity, version, info = self._read_identity(link)
            self._accept_or_refuse(identity, version, info)
            self._identity = identity
            battery = None
            vbat_text = ""
            try:
                vbat_text = link.command("vbat")
                battery = parse_vbat_volts(vbat_text)
            except TinySAError as exc:
                vbat_text = str(exc)
            status = ""
            if self._profile in SPECTRUM_PROFILES:
                try:
                    status = link.command("status")
                except TinySAError as exc:
                    status = str(exc)
            else:
                status = unsupported(self._profile, "read_status")
            return {
                "port": self._port,
                "profile": identity["profile"],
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
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "read_sweep"))
            text = self._require().command("sweep")
            return {"sweep_text": text, "port": self._port}

    def read_trace_settings(self) -> dict[str, Any]:
        with self._lock:
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "read_trace_settings"))
            text = self._require().command("trace")
            unit = parse_trace_unit(text) if self._profile in SPECTRUM_PROFILES else None
            return {
                "trace_text": text,
                "unit": unit,
                "port": self._port,
            }

    def read_rbw(self) -> dict[str, Any]:
        with self._lock:
            self._require_tinysa("read_rbw")
            text = self._require().command("rbw")
            return {"rbw_text": text, "rbw_hz": parse_rbw_hz(text), "port": self._port}

    def read_frequencies(self) -> dict[str, Any]:
        if self._profile == PROFILE_MATCHDAY:
            raise TinySAError(unsupported(self._profile, "read_frequencies"))
        if self._profile == PROFILE_RIGEXPERT:
            trace = self.read_trace(2)
            return {
                "frequencies_hz": trace["frequencies_hz"],
                "count": trace["count"],
                "port": self._port,
            }
        with self._lock:
            text = self._require().command("frequencies", timeout=5.0)
            values = parse_numbers(text)
            return {"frequencies_hz": values, "count": len(values), "port": self._port}

    def read_trace(self, which: int = 2) -> dict[str, Any]:
        if self._profile in NANOVNA_PROFILES:
            return self._read_nanovna_trace(which)
        if self._profile in RIGEXPERT_PROFILES:
            return self._read_rigexpert_trace(which)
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
            self._require_tinysa("read_status")
            text = self._require().command("status")
            return {"status_text": text, "port": self._port}

    def read_markers(self) -> dict[str, Any]:
        with self._lock:
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "read_markers"))
            text = self._require().command("marker")
            return {"marker_text": text, "port": self._port}

    def read_battery(self) -> dict[str, Any]:
        with self._lock:
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "read_battery"))
            text = self._require().command("vbat")
            return {
                "vbat_text": text,
                "battery_volts": parse_vbat_volts(text),
                "port": self._port,
            }

    def capture_screenshot(self) -> dict[str, Any]:
        """Read the analyzer screen and return a PNG. This is a read and changes no settings."""
        import base64

        from tinysamcp.screenshot import (
            RigExpertScreenshotDecoder,
            console_screen_size,
            decode_console_capture,
            encode_png,
            rigexpert_screenshot_plan,
            rotate_quarter_turn,
        )

        with self._lock:
            link = self._require()
            if self._profile in RIGEXPERT_PROFILES:
                identity, version, info = self._read_rigexpert_identity(link)
                self._accept_or_refuse(identity, version, info)
                self._identity = identity
                plan = rigexpert_screenshot_plan(
                    self._profile,
                    identity.get("model") or "",
                    getattr(link, "transport", "com"),
                    f"{version}\n{info}",
                )
                decoder = RigExpertScreenshotDecoder(plan)
                link.screenshot_bytes(decoder, timeout=45.0)
                rgb, width, height = decoder.image()
                png = encode_png(rgb, width, height)
                self._last_screenshot = png
                return {
                    "port": self._port,
                    "profile": self._profile,
                    "model": identity.get("model"),
                    "command": "screenshot",
                    "format": "rigexpert",
                    "width": width,
                    "height": height,
                    "mime_type": "image/png",
                    "png_base64": base64.b64encode(png).decode("ascii"),
                }
            identity, version, info = self._read_identity(link)
            self._accept_or_refuse(identity, version, info)
            self._identity = identity
            width, height, portrait = console_screen_size(
                self._profile, identity, version, info
            )

            def ready(buf: bytes) -> int | None:
                decoded = decode_console_capture(buf, width, height)
                if decoded is None:
                    return None
                return decoded[4]

            raw = link.capture_bytes("capture", ready, timeout=45.0)
            decoded = decode_console_capture(raw, width, height)
            if decoded is None:
                raise TinySAError("The screen capture could not be decoded.")
            rgb, got_w, got_h, fmt, _used = decoded
            if portrait:
                rgb, got_w, got_h = rotate_quarter_turn(rgb, got_w, got_h)
            png = encode_png(rgb, got_w, got_h)
            self._last_screenshot = png
            return {
                "port": self._port,
                "profile": self._profile,
                "model": identity.get("model"),
                "command": "capture",
                "format": fmt,
                "width": got_w,
                "height": got_h,
                "rotated": portrait,
                "mime_type": "image/png",
                "png_base64": base64.b64encode(png).decode("ascii"),
            }

    def last_screenshot_png(self) -> bytes:
        with self._lock:
            png = getattr(self, "_last_screenshot", None)
            if not png:
                payload = self.capture_screenshot()
                import base64

                return base64.b64decode(payload["png_base64"])
            return png

    def list_device_commands(self) -> dict[str, Any]:
        with self._lock:
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "list_device_commands"))
            text = self._require().command("help", timeout=5.0)
            return {"help_text": text, "port": self._port}

    def logging_settings(self) -> dict[str, Any]:
        return self._logging.snapshot()

    def set_logging(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._logging.update(body)

    def log_ai_request(self, tool: str, arguments: dict[str, Any], raw: Any = None) -> None:
        self._logging.log_ai_request(tool, arguments, raw=raw)

    def log_ai_raw(self, body: str) -> None:
        self._logging.log_ai_raw(body)

    def listed_commands(self) -> dict[str, Any]:
        with self._lock:
            catalog = command_catalog(self._profile, self._family(), self._board())
            if self._identity and self._identity.get("packed_serial"):
                from tinysamcp.aa55 import PACKED_NOTE

                catalog["note"] = PACKED_NOTE
            return catalog

    def write_permissions(self) -> dict[str, Any]:
        with self._lock:
            write_tools = write_tools_for(self._profile, self._family(), self._board())
            names = [item["name"] for item in write_tools]
            permissions = {name: bool(self._write_permissions.get(name)) for name in names}
            return {
                "write_permissions": permissions,
                "write_tools": write_tools,
                "writes_enabled": any(permissions.values()),
            }

    def set_write_permission(self, name: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            if name not in self._write_permissions:
                raise TinySAError(f"Unknown write permission: {name}")
            self._write_permissions[name] = bool(enabled)
            return self.write_permissions()

    def set_all_write_permissions(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            allowed = {item["name"] for item in write_tools_for(self._profile, self._family(), self._board())}
            for name in WRITE_TOOL_NAMES:
                if name in allowed:
                    self._write_permissions[name] = bool(enabled)
                elif enabled:
                    self._write_permissions[name] = False
            return self.write_permissions()

    def set_sweep(
        self,
        start: int | float | str,
        stop: int | float | str,
        points: int | None = None,
    ) -> dict[str, Any]:
        if self._profile in RIGEXPERT_PROFILES:
            return self._set_rigexpert_sweep(start, stop, points)
        start_token = _frequency_arg(start, "start")
        stop_token = _frequency_arg(stop, "stop")
        command = f"sweep {start_token} {stop_token}"
        if points is not None:
            point_max = 450
            if self._profile == PROFILE_EASYSA:
                from tinysamcp.easysa import point_limit

                point_max = point_limit(self._board())
            if self._profile in NANOVNA_PROFILES:
                from tinysamcp.nanovna_writes import console_for, point_limit

                point_max = point_limit(console_for(self._profile, self._family(), self._board()))
            if not isinstance(points, int) or isinstance(points, bool) or points < 1 or points > point_max:
                raise TinySAError(f"Sweep point count must be an integer from 1 to {point_max}.")
            command = f"{command} {points}"
        with self._lock:
            if self._profile in NANOVNA_PROFILES:
                self._require_connected()
                family = self._family()
                if family == "factory" and points is not None:
                    raise TinySAError(unsupported(self._profile, "set_sweep with a point count"))
                if family == "factory":
                    command = f"sweep {_plain_hz_token(start_token)} {_plain_hz_token(stop_token)}"
                else:
                    command = (
                        f"sweep {_plain_hz_token(start_token)} {_plain_hz_token(stop_token)}"
                    )
                    if points is not None:
                        command = f"{command} {points}"
            reply = self._write("set_sweep", command)
            sweep = self.read_sweep()
            sweep["command"] = command
            sweep["reply"] = reply
            return sweep

    def set_rbw(self, value: str | int | float) -> dict[str, Any]:
        with self._lock:
            self._require_tinysa("set_rbw")
            token = _rbw_arg(value, self._profile, self._board())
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
        if self._profile in NANOVNA_PROFILES:
            from tinysamcp.nanovna_writes import console_for, marker_limit

            limit = marker_limit(console_for(self._profile, self._family(), self._board()))
            if marker_id not in range(1, limit + 1):
                raise TinySAError(f"Marker id must be from 1 to {limit}.")
        elif self._profile == PROFILE_EASYSA:
            from tinysamcp.easysa import marker_limit

            limit = marker_limit(self._board())
            if marker_id not in range(1, limit + 1):
                raise TinySAError(f"Marker id must be from 1 to {limit}.")
        elif self._profile in RIGEXPERT_PROFILES:
            raise TinySAError(unsupported(self._profile, "set_marker"))
        elif marker_id not in {1, 2, 3, 4}:
            raise TinySAError("Marker id must be 1, 2, 3, or 4.")
        action_text = str(action).strip()
        lowered = action_text.lower()
        if self._profile in NANOVNA_PROFILES:
            command = self._nanovna_marker_command(marker_id, lowered, action_text, value)
        elif lowered in {"on", "off", "peak"}:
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
            self._require_tinysa("set_trace_settings")
            replies = [self._write("set_trace_settings", command) for command in commands]
            settings = self.read_trace_settings()
            settings["commands"] = commands
            settings["replies"] = replies
            return settings

    def pause_sweep(self) -> dict[str, Any]:
        with self._lock:
            if self._profile == PROFILE_MATCHDAY:
                raise TinySAError(unsupported(self._profile, "pause_sweep"))
            if self._profile == PROFILE_RIGEXPERT:
                reply = self._write("pause_sweep", "off")
                return {
                    "status_text": unsupported(self._profile, "read_status"),
                    "port": self._port,
                    "command": "off",
                    "reply": reply,
                }
            reply = self._write("pause_sweep", "pause")
            if self._profile in SPECTRUM_PROFILES:
                status = self.read_status()
            else:
                status = {
                    "status_text": unsupported(self._profile, "read_status"),
                    "port": self._port,
                }
            status["command"] = "pause"
            status["reply"] = reply
            return status

    def run_nanovna_write(self, name: str, arguments: str = "") -> dict[str, Any]:
        from tinysamcp.nanovna_writes import EXISTING_NANOVNA_WRITES, build_write, console_for

        with self._lock:
            if self._profile not in NANOVNA_PROFILES:
                raise TinySAError(unsupported(self._profile, name))
            console = console_for(self._profile, self._family(), self._board())
            shown = {item["name"] for item in write_tools_for(self._profile, self._family(), self._board())}
            if name in EXISTING_NANOVNA_WRITES or name not in shown:
                raise TinySAError(unsupported(self._profile, name))
            if not self._write_permissions.get(name):
                label = permission_label(name)
                raise WriteDisabledError(
                    f"Write tool {name} ({label}) is off. "
                    "Turn that permission on from the TinySAMCP page before an AI can change this setting. "
                    "Nothing was sent to the radio."
                )
            self._require_connected()
            try:
                command = build_write(console, name, arguments or "")
            except ValueError as exc:
                raise TinySAError(f"{exc} Nothing was sent to the radio.") from exc
            reply = self._write(name, command)
            return {"command": command, "reply": reply, "port": self._port}

    def resume_sweep(self) -> dict[str, Any]:
        with self._lock:
            if self._profile in RIGEXPERT_PROFILES:
                raise TinySAError(unsupported(self._profile, "resume_sweep"))
            reply = self._write("resume_sweep", "resume")
            if self._profile in SPECTRUM_PROFILES:
                status = self.read_status()
            else:
                status = {
                    "status_text": unsupported(self._profile, "read_status"),
                    "port": self._port,
                }
            status["command"] = "resume"
            status["reply"] = reply
            return status

    def _read_nanovna_trace(self, which: int) -> dict[str, Any]:
        # which 1 is S21. which 0 or 2 is S11. Never send data 2: on NanoVNA that is calibration data.
        # Never send scan: on some DipStick Lite builds one USB scan has frozen on-screen readings.
        if which not in (0, 1, 2):
            raise TinySAError("NanoVNA trace index must be 0 or 2 for S11, or 1 for S21.")
        channel = 1 if which == 1 else 0
        with self._lock:
            link = self._require()
            freq_text = link.command("frequencies", timeout=5.0)
            data_text = link.command(f"data {channel}", timeout=5.0)
            freqs = parse_numbers(freq_text)
            pairs = parse_complex_pairs(data_text)
            values = magnitudes_db(pairs)
            if freqs and values and len(freqs) != len(values):
                raise TinySAError(
                    f"Frequency count {len(freqs)} does not match S-parameter count {len(values)}. "
                    "The sweep may have changed during the read."
                )
            peak = _peak(freqs, values)
            return {
                "port": self._port,
                "trace": which,
                "parameter": "S21" if channel == 1 else "S11",
                "unit": "dB",
                "count": len(values),
                "frequencies_hz": freqs,
                "levels": values,
                "sparameters": [{"real": real, "imag": imag} for real, imag in pairs],
                "peak": peak,
                "raw_data": data_text,
            }

    def _connect_rigexpert(self, chosen: str) -> tuple[dict[str, str], str, str, Any, Any]:
        from tinysamcp.rigexpert_link import FAKE_PORTS, RigExpertLink, com_bauds_for, is_hid_path, open_com

        hid = is_hid_path(chosen) or chosen in FAKE_PORTS
        if hid or self._opener is not open_analyzer_port:
            serial_port = self._opener(chosen)
            transport = "hid" if hid else "com"
            link = RigExpertLink(
                serial_port, profile=self._profile, transport=transport, traffic=self._logging
            )
            try:
                identity, version, info = self._read_rigexpert_identity(link)
            except Exception:
                link.close()
                raise
            return identity, version, info, link, serial_port

        last_error: Exception | None = None
        for baud in com_bauds_for():
            serial_port = None
            link = None
            try:
                serial_port = open_com(chosen, baud)
                link = RigExpertLink(
                    serial_port, profile=self._profile, transport="com", traffic=self._logging
                )
                identity, version, info = self._read_rigexpert_identity(link)
                return identity, version, info, link, serial_port
            except Exception as exc:
                last_error = exc
                self._close_quietly(link, serial_port)
        raise TinySAError(f"Could not identify a RigExpert on {chosen}: {last_error}")

    def _read_rigexpert_identity(self, link: Any) -> tuple[dict[str, str], str, str]:
        from tinysamcp.rigexpert import classify_rigexpert

        version = link.command("VER", timeout=2.0, ending=b"\r\n", collect="ver")
        info = ""
        if getattr(link, "transport", "com") == "hid":
            info = link.command("FULLINFO", timeout=3.0, ending=b"\r\n", collect="fullinfo")
        identity = classify_rigexpert(version, info, self._profile)
        if identity is None:
            raise IdentifyError(mismatch_message(self._profile, None, version, info))
        from tinysamcp.aa55 import PACKED_NOTE, uses_packed_serial

        packed = self._profile == PROFILE_RIGEXPERT and uses_packed_serial(
            version, identity["model"], getattr(link, "transport", "com")
        )
        identity["packed_serial"] = packed
        identity["experimental"] = PACKED_NOTE if packed else ""
        return identity, version, info

    def _read_rigexpert_trace(self, which: int) -> dict[str, Any]:
        from tinysamcp.rigexpert import DEFAULT_POINTS, MAX_DOTS, parse_rx_rows, swr_from_rx

        if self._profile == PROFILE_MATCHDAY:
            raise TinySAError(unsupported(self._profile, "read_trace"))
        if which not in (0, 1, 2):
            raise TinySAError("RigExpert trace index must be 0 or 2 for R/X, or 1 for S21.")
        points = DEFAULT_POINTS
        if self._rigexpert_sweep and self._rigexpert_sweep.get("points"):
            points = int(self._rigexpert_sweep["points"])
        points = max(1, min(points, MAX_DOTS))
        packed = bool((self._identity or {}).get("packed_serial"))
        if packed and which == 1:
            raise TinySAError(
                "Experimental AA-55 packed serial reads R/X with FRX. "
                "AntScope2 serial does not parse packed FDB or S21, so which=1 sends nothing."
            )
        command = f"FDB{points}" if which == 1 else f"FRX{points}"
        # Packed FRX n returns n+1 lines. Text reads keep the existing point count.
        from tinysamcp.aa55 import packed_point_count

        returned = packed_point_count(points) if packed else points
        timeout = max(8.0, returned * 0.2)
        collect = "packed" if packed else "measure"
        with self._lock:
            text = self._require().command(command, timeout=timeout, collect=collect, points=returned)
        if packed:
            rows = self._packed_rows(text, points)
        else:
            rows = parse_rx_rows(text)
        if not rows:
            raise TinySAError("The RigExpert did not return measurement rows.")
        freqs = [None if row[0] is None else row[0] * 1_000_000.0 for row in rows]
        if which == 1:
            levels = [row[1] for row in rows]
            unit = "dB"
            parameter = "S21"
        else:
            levels = [swr_from_rx(row[1], row[2]) for row in rows]
            unit = "SWR"
            parameter = "R/X"
        peak = _peak(freqs, levels) if all(freq is not None for freq in freqs) else None
        return {
            "port": self._port,
            "trace": which,
            "parameter": parameter,
            "unit": unit,
            "count": len(rows),
            "frequencies_hz": freqs,
            "levels": levels,
            "rx": [{"frequency_mhz": row[0], "r": row[1], "x": row[2]} for row in rows],
            "frequency_note": (
                ""
                if all(row[0] is not None for row in rows)
                else "Packed AA-55 lines have no frequency. Set the sweep so TinySAMCP can compute it."
            ),
            "peak": peak,
            "raw_data": text,
            "experimental": (self._identity or {}).get("experimental") or "",
        }

    def _packed_rows(self, text: str, points: int) -> list[tuple[float | None, float, float]]:
        from tinysamcp.aa55 import host_frequency_hz

        sweep = self._rigexpert_sweep
        rows: list[tuple[float | None, float, float]] = []
        for line in text.splitlines():
            parts = line.split(",")
            if len(parts) != 3:
                continue
            index = int(parts[0])
            freq_mhz = None
            if sweep:
                freq_mhz = host_frequency_hz(
                    float(sweep["start_hz"]),
                    float(sweep["span_hz"]),
                    points,
                    index,
                ) / 1_000_000.0
            rows.append((freq_mhz, float(parts[1]), float(parts[2])))
        return rows

    def _set_rigexpert_sweep(
        self,
        start: int | float | str,
        stop: int | float | str,
        points: int | None,
    ) -> dict[str, Any]:
        from tinysamcp.rigexpert import MAX_DOTS, hz_token, model_range_khz

        if self._profile != PROFILE_RIGEXPERT:
            raise TinySAError(unsupported(self._profile, "set_sweep"))
        start_hz = _hz_value(start, "start")
        stop_hz = _hz_value(stop, "stop")
        if stop_hz < start_hz:
            start_hz, stop_hz = stop_hz, start_hz
        if points is not None:
            if not isinstance(points, int) or isinstance(points, bool) or points < 1 or points > MAX_DOTS:
                raise TinySAError(f"Sweep point count must be an integer from 1 to {MAX_DOTS}.")
        with self._lock:
            model = (self._identity or {}).get("model") or ""
            low_khz, high_khz = model_range_khz(model)
            if not self._write_permissions.get("set_sweep"):
                label = permission_label("set_sweep")
                raise WriteDisabledError(
                    f"Write tool set_sweep ({label}) is off. "
                    "Turn that permission on from the TinySAMCP page before an AI can change this setting. "
                    "Nothing was sent to the radio."
                )
            if start_hz < low_khz * 1000 or stop_hz > high_khz * 1000:
                raise TinySAError(
                    f"Sweep must stay between {low_khz} kHz and {high_khz} kHz for this analyzer. "
                    "Nothing was sent to the radio."
                )
            center = (start_hz + stop_hz) / 2.0
            span = stop_hz - start_hz
            fq = f"FQ{hz_token(center)}"
            sw = f"SW{hz_token(span)}"
            fq_reply = self._write("set_sweep", fq)
            sw_reply = self._write("set_sweep", sw)
            stored_points = points if points is not None else (
                int(self._rigexpert_sweep["points"]) if self._rigexpert_sweep else 100
            )
            self._rigexpert_sweep = {
                "start_hz": start_hz,
                "stop_hz": stop_hz,
                "center_hz": center,
                "span_hz": span,
                "points": stored_points,
            }
            return {
                "port": self._port,
                "command": f"{fq}; {sw}",
                "reply": f"{fq_reply}\n{sw_reply}".strip(),
                "start_hz": start_hz,
                "stop_hz": stop_hz,
                "points": stored_points,
            }

    def _read_identity(self, link: SerialLink) -> tuple[dict[str, str], str, str]:
        version = link.command("version")
        info = ""
        try:
            info = link.command("info", timeout=5.0)
        except TinySAError:
            info = ""
        identity = classify_banner(version, info)
        if identity is None and self._profile == PROFILE_TINYSA:
            # tinySA version text is enough when info is unavailable.
            from tinysamcp.protocol import classify_version

            try:
                tiny = classify_version(version)
            except IdentifyError:
                tiny = None
            if tiny:
                identity = {
                    "profile": PROFILE_TINYSA,
                    "model": tiny["model"],
                    "kind": tiny["kind"],
                    "firmware": tiny["firmware"],
                    "family": "tinysa",
                }
        if identity is None:
            raise IdentifyError(mismatch_message(self._profile, None, version, info))
        return identity, version, info

    def _accept_or_refuse(self, identity: dict[str, str], version: str, info: str) -> None:
        if identity["profile"] != self._profile:
            raise IdentifyError(mismatch_message(self._profile, identity, version, info))

    def _nanovna_marker_command(
        self,
        marker_id: int,
        lowered: str,
        action_text: str,
        value: int | float | str | None,
    ) -> str:
        if lowered in {"on", "off"}:
            return f"marker {marker_id} {lowered}"
        if lowered == "index":
            if value is None or not str(value).isdigit():
                raise TinySAError("Moving a marker by index needs a point index.")
            return f"marker {marker_id} {int(value)}"
        if action_text.isdigit() and parse_frequency_hz(action_text) is None:
            return f"marker {marker_id} {int(action_text)}"
        raise TinySAError(unsupported(self._profile, "set_marker with peak or a frequency"))

    def _write(self, permission: str, command: str) -> str:
        if not self._write_permissions.get(permission):
            label = permission_label(permission)
            raise WriteDisabledError(
                f"Write tool {permission} ({label}) is off. "
                "Turn that permission on from the TinySAMCP page before an AI can change this setting. "
                "Nothing was sent to the radio."
            )
        family = self._family()
        if not is_write_command(command, self._profile, family, self._board()):
            raise TinySAError(
                unsupported(self._profile, permission)
                if self._profile in NANOVNA_PROFILES
                else f"Refusing to send a command that can change settings: {command}"
            )
        return self._require().command(command, write_permitted=True)

    def _require_tinysa(self, tool: str) -> None:
        self._require_connected()
        if self._profile not in SPECTRUM_PROFILES:
            raise TinySAError(unsupported(self._profile, tool))

    def _require_connected(self) -> None:
        if self._link is None:
            raise NotConnectedError("No device is connected. Connect first.")

    def _family(self) -> str:
        if self._identity and self._identity.get("family"):
            return self._identity["family"]
        return self._family_for_profile()

    def _board(self) -> str | None:
        if self._link is not None and getattr(self._link, "board", None):
            return self._link.board
        if self._identity:
            return self._board_for(self._identity, "")
        return None

    def _board_for(self, identity: dict[str, str], info: str) -> str | None:
        if identity.get("profile") == PROFILE_EASYSA or self._profile == PROFILE_EASYSA:
            kind = identity.get("kind") or ""
            return kind if kind in {"lite", "ultra"} else None
        from tinysamcp.nanovna_writes import board_from_banner

        return board_from_banner(info, identity.get("kind") or "")

    def _family_for_profile(self) -> str:
        if self._profile == PROFILE_TINYSA:
            return "tinysa"
        if self._profile == PROFILE_EASYSA:
            return "easysa"
        if self._profile == PROFILE_FACTORY:
            return "factory"
        if self._profile == PROFILE_RIGEXPERT:
            return "rigexpert"
        if self._profile == PROFILE_MATCHDAY:
            return "matchday"
        return "dislord"

    def _require(self) -> SerialLink:
        if self._link is None:
            raise NotConnectedError("No device is connected. Connect first.")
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


def _hz_value(value: int | float | str, label: str) -> float:
    if isinstance(value, str):
        parsed = parse_frequency_hz(value)
        if parsed is None:
            try:
                parsed = float(value)
            except ValueError as exc:
                raise TinySAError(f"Invalid sweep {label} frequency: {value}") from exc
        value = parsed
    try:
        hz = float(value)
    except (TypeError, ValueError) as exc:
        raise TinySAError(f"Invalid sweep {label} frequency: {value}") from exc
    if hz < 0:
        raise TinySAError(f"Sweep {label} frequency must be zero or positive.")
    return hz


def _frequency_arg(value: int | float | str, label: str) -> str:
    try:
        return format_frequency_token(value)
    except ValueError as exc:
        raise TinySAError(f"Invalid sweep {label} frequency: {value}") from exc


def _plain_hz_token(token: str) -> str:
    parsed = parse_frequency_hz(token)
    if parsed is None:
        raise TinySAError(f"Invalid sweep frequency: {token}")
    if parsed == int(parsed):
        return str(int(parsed))
    return str(parsed)


def _rbw_arg(value: str | int | float, profile: str = PROFILE_TINYSA, kind: str | None = None) -> str:
    if isinstance(value, str) and value.strip().lower() == "auto":
        return "auto"
    token = str(value).strip()
    if token.lower().endswith("khz"):
        token = token[:-3].strip()
    try:
        khz = float(token)
    except ValueError as exc:
        raise TinySAError("RBW must be auto or a value in kHz.") from exc
    if profile == PROFILE_EASYSA:
        from tinysamcp.easysa import RBW_MIN_KHZ, rbw_max_khz

        high = rbw_max_khz(kind)
        if not RBW_MIN_KHZ <= khz <= high:
            raise TinySAError(f"RBW must be auto or between {RBW_MIN_KHZ} and {high:g} kHz.")
    elif not 0.3 <= khz <= 600:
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
