"""Serial COM and USB HID links for confirmed RigExpert commands."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Protocol

from tinysamcp.errors import DeviceTimeoutError, TinySAError
from tinysamcp.logging_facility import LoggingFacility
from tinysamcp.rigexpert import (
    COM_BAUDS,
    HID_PID,
    HID_REPORT_ID,
    HID_REPORT_SIZE,
    HID_VID,
    PROFILE_MATCHDAY,
    PROFILE_RIGEXPERT,
    read_allowed,
    write_allowed,
)

FAKE_PORTS: dict[str, Any] = {}


class BytePort(Protocol):
    def write(self, data: bytes) -> int | None: ...
    def read(self, size: int = 1) -> bytes: ...
    def close(self) -> None: ...
    @property
    def in_waiting(self) -> int: ...


class RigExpertLink:
    """One exclusive RigExpert session. There is no tinySA ``ch> `` prompt."""

    def __init__(
        self,
        port: Any,
        timeout: float = 2.0,
        profile: str = PROFILE_RIGEXPERT,
        transport: str = "com",
        traffic: LoggingFacility | None = None,
    ) -> None:
        self.port = port
        self.timeout = timeout
        self.profile = profile
        self.family = "matchday" if profile == PROFILE_MATCHDAY else "rigexpert"
        self.board = transport
        self.transport = transport
        self.traffic = traffic
        self._lock = threading.Lock()
        self._pending = bytearray()
        self._rx = bytearray()

    def close(self) -> None:
        with self._lock:
            self.port.close()

    def command(
        self,
        command: str,
        timeout: float | None = None,
        *,
        write_permitted: bool = False,
        ending: bytes = b"\r",
        collect: str = "ok",
        points: int | None = None,
    ) -> str:
        command = command.strip()
        if read_allowed(command, self.profile, self.transport):
            pass
        elif write_permitted and write_allowed(command, self.profile):
            pass
        else:
            if self.traffic is not None:
                self.traffic.log_device_refused(
                    command, f"Refusing to send a command that can change settings: {command}"
                )
            raise TinySAError(f"Refusing to send a command that can change settings: {command}")
        wait = timeout if timeout is not None else self.timeout
        payload = command.encode("ascii") + ending
        with self._lock:
            self._rx = bytearray()
            self._log_sent(command, payload)
            self._write_payload(payload)
            try:
                if collect == "measure":
                    reply = self._read_measurement(points or 1, wait)
                elif collect == "packed":
                    reply = self._read_packed(points or 1, wait)
                elif collect == "fullinfo":
                    reply = self._read_fullinfo(wait)
                elif collect == "ver":
                    reply = self._read_ver(wait)
                else:
                    reply = self._read_ok(wait)
            except TinySAError:
                self._log_reply(command, bytes(self._rx or self._pending))
                raise
            self._log_reply(command, bytes(self._rx) if self._rx else reply)
            return reply

    def screenshot_bytes(self, decoder: Any, timeout: float = 45.0) -> None:
        """Send screenshot and feed binary bytes until the decoder has a full image."""
        if not read_allowed("screenshot", self.profile, self.transport):
            if self.traffic is not None:
                self.traffic.log_device_refused(
                    "screenshot", "Refusing to send a command that can change settings: screenshot"
                )
            raise TinySAError("Refusing to send a command that can change settings: screenshot")
        payload = b"screenshot\r"
        with self._lock:
            self._log_sent("screenshot", payload)
            self._write_payload(payload)
            received = bytearray()
            if self._pending:
                received.extend(self._pending)
                decoder.feed(bytes(self._pending))
                self._pending = bytearray()
            deadline = time.monotonic() + timeout
            quiet_until = None
            while not decoder.complete():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._log_reply("screenshot", bytes(received))
                    raise DeviceTimeoutError("The RigExpert did not return a complete screenshot.")
                chunk = self._read_binary_chunk()
                if chunk:
                    received.extend(chunk)
                    decoder.feed(chunk)
                    quiet_until = None
                    continue
                if quiet_until is None:
                    quiet_until = time.monotonic() + 0.4
                elif time.monotonic() >= quiet_until and decoder.pixels:
                    break
                time.sleep(min(0.01, remaining))
            if not decoder.complete():
                self._log_reply("screenshot", bytes(received))
                raise TinySAError("The RigExpert screenshot ended before every pixel arrived.")
            self._log_reply("screenshot", bytes(received))

    def _read_binary_chunk(self) -> bytes:
        if self.transport == "hid":
            return self._read_hid_payload()
        waiting = getattr(self.port, "in_waiting", 0) or 0
        return self.port.read(max(1, waiting or 1))

    def _log_sent(self, command: str, payload: bytes) -> None:
        if self.traffic is not None:
            self.traffic.log_device_sent(command, payload)

    def _log_reply(self, command: str, payload: bytes | str) -> None:
        if self.traffic is not None:
            self.traffic.log_device_reply(command, payload)

    def _write_payload(self, payload: bytes) -> None:
        if self.transport == "hid":
            self._write_hid(payload)
            return
        written = self.port.write(payload)
        if written is not None and written != len(payload):
            raise TinySAError("Short write to the serial port.")

    def _write_hid(self, payload: bytes) -> None:
        if len(payload) > 62:
            raise TinySAError("HID command is too long for one RigExpert report.")
        report = bytearray(HID_REPORT_SIZE)
        report[0] = HID_REPORT_ID
        report[1] = len(payload)
        report[2 : 2 + len(payload)] = payload
        written = self.port.write(bytes(report))
        if written is not None and written not in {HID_REPORT_SIZE, HID_REPORT_SIZE - 1}:
            # Some stacks omit the report ID from the written length.
            if written != len(payload) + 2:
                raise TinySAError("Short write to the HID device.")

    def _read_ver(self, timeout: float) -> str:
        text = self._read_until_line(timeout)
        return text.strip()

    def _read_ok(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        collected = ""
        while time.monotonic() < deadline:
            line = self._read_until_line(max(0.05, deadline - time.monotonic()))
            collected += line
            upper = line.strip().upper()
            if "ERROR" in upper:
                raise TinySAError(f"The RigExpert answered ERROR to that command.")
            if "OK" in upper:
                return collected.strip()
        raise DeviceTimeoutError("The analyzer did not answer in time.")

    def _read_fullinfo(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        lines: list[str] = []
        saw_name = False
        quiet_deadline = None
        while time.monotonic() < deadline:
            try:
                line = self._read_until_line(0.25 if saw_name else max(0.05, deadline - time.monotonic()))
            except DeviceTimeoutError:
                if saw_name:
                    break
                raise
            if line.strip():
                lines.append(line.strip())
                if line.upper().startswith("NAME"):
                    saw_name = True
                    quiet_deadline = time.monotonic() + 0.25
            elif saw_name:
                break
            if quiet_deadline is not None and time.monotonic() >= quiet_deadline:
                break
        if not lines:
            raise DeviceTimeoutError("The analyzer did not answer in time.")
        return "\n".join(lines)

    def _read_measurement(self, points: int, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        lines: list[str] = []
        rows = 0
        saw_ok = False
        while time.monotonic() < deadline:
            try:
                line = self._read_until_line(max(0.05, deadline - time.monotonic()))
            except DeviceTimeoutError:
                break
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.upper() == "ERROR":
                raise TinySAError("The RigExpert answered ERROR to that measurement.")
            if "OK" in stripped.upper() and "," not in stripped:
                saw_ok = True
                continue
            if "," in stripped:
                lines.append(stripped)
                rows += max(1, stripped.count(",") // 2)
                if rows >= points:
                    break
        if not lines:
            raise DeviceTimeoutError("The analyzer did not return measurement data.")
        if not saw_ok and rows < points:
            # Some replies put OK after the rows. Keep what arrived if the count matches later.
            pass
        return "\n".join(lines)

    def _read_packed(self, points: int, timeout: float) -> str:
        """Read AA-55 packed FRX lines. Sends z{point} the way AntScope2 does."""
        from tinysamcp.aa55 import MAX_ATTEMPTS, decode_line

        deadline = time.monotonic() + timeout
        rows: list[str] = []
        current = 0
        wait_for_lost = False
        skip_attempts = 0
        disconnect_attempts = MAX_ATTEMPTS
        retries = 0
        while current < points and time.monotonic() < deadline:
            try:
                line = self._read_until_line(max(0.05, deadline - time.monotonic()))
            except DeviceTimeoutError:
                break
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.upper() == "ERROR":
                raise TinySAError("The RigExpert answered ERROR to that measurement.")
            if "OK" in stripped.upper() and "," not in stripped and len(stripped) != 14:
                continue
            decoded = decode_line(stripped)
            if decoded is None or not decoded["valid"]:
                retry = f"z{current}\r\n".encode("ascii")
                self._log_sent(f"z{current}", retry)
                self._write_payload(retry)
                wait_for_lost = True
                skip_attempts = MAX_ATTEMPTS
                disconnect_attempts = MAX_ATTEMPTS
                retries += 1
                if retries > points * MAX_ATTEMPTS:
                    raise TinySAError("The experimental AA-55 packed read kept receiving bad lines.")
                continue
            if wait_for_lost and int(decoded["id"]) != current:
                disconnect_attempts -= 1
                if disconnect_attempts <= 0:
                    raise TinySAError("The experimental AA-55 packed read lost the expected point.")
                skip_attempts -= 1
                if skip_attempts == 0:
                    skip_attempts = MAX_ATTEMPTS
                    retry = f"z{current}\r\n".encode("ascii")
                    self._log_sent(f"z{current}", retry)
                    self._write_payload(retry)
                continue
            wait_for_lost = False
            rows.append(
                f"{decoded['id']},{decoded['r']},{decoded['x']}"
            )
            current += 1
        if len(rows) < points:
            raise DeviceTimeoutError("The analyzer did not return measurement data.")
        return "\n".join(rows)

    def _read_until_line(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        buf = self._pending
        self._pending = bytearray()
        while True:
            if self.transport == "hid":
                chunk = self._read_hid_payload()
                if chunk:
                    buf.extend(chunk)
            newline = _line_end(buf)
            if newline is not None:
                taken = bytes(buf[: newline[0]])
                self._rx.extend(buf[: newline[1]])
                self._pending = bytearray(buf[newline[1] :])
                return taken.decode("utf-8", errors="replace")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if buf:
                    text = bytes(buf).decode("utf-8", errors="replace")
                    self._rx.extend(buf)
                    self._pending = bytearray()
                    return text
                self._pending = buf
                raise DeviceTimeoutError("The analyzer did not answer in time.")
            if self.transport != "hid":
                chunk = self.port.read(max(1, getattr(self.port, "in_waiting", 0) or 1))
                if chunk:
                    buf.extend(chunk)
                else:
                    time.sleep(min(0.01, remaining))
            else:
                time.sleep(min(0.01, remaining))

    def _read_hid_payload(self) -> bytes:
        waiting = getattr(self.port, "in_waiting", 0) or 0
        chunk = self.port.read(HID_REPORT_SIZE if waiting <= 0 else max(waiting, HID_REPORT_SIZE))
        if not chunk:
            return b""
        data = chunk
        if data and data[0] == HID_REPORT_ID:
            data = data[1:]
        if not data:
            return b""
        count = data[0]
        if count > 62 or count > len(data) - 1:
            return b""
        return bytes(data[1 : 1 + count])


def _line_end(buf: bytearray) -> tuple[int, int] | None:
    cr = buf.find(b"\r")
    lf = buf.find(b"\n")
    if cr < 0 and lf < 0:
        return None
    if cr < 0:
        return lf, lf + 1
    if lf < 0:
        return cr, cr + 1
    if cr < lf:
        end = cr + 2 if lf == cr + 1 else cr + 1
        return cr, end
    return lf, lf + 1


def open_com(path: str, baud: int):
    import serial

    ser = serial.Serial(
        port=path,
        baudrate=baud,
        timeout=0.05,
        write_timeout=2,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
    )
    try:
        ser.reset_input_buffer()
        ser.reset_output_buffer()
    except Exception:
        pass
    return ser


def open_hid(path: str):
    return HidRawPort(path)


class HidRawPort:
    """Linux hidraw port. Writes include the report ID."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)

    @property
    def in_waiting(self) -> int:
        return 0

    def write(self, data: bytes) -> int:
        return os.write(self._fd, data)

    def read(self, size: int = 1) -> bytes:
        try:
            return os.read(self._fd, max(size, HID_REPORT_SIZE))
        except BlockingIOError:
            return b""

    def close(self) -> None:
        try:
            os.close(self._fd)
        except OSError:
            pass


def hidraw_info(path: str) -> tuple[int, int] | None:
    """Return (vid, pid) for a hidraw node, or None."""
    try:
        import fcntl
        import struct

        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        # HIDIOCGRAWINFO: _IOR('H', 0x03, struct hidraw_devinfo)
        info = fcntl.ioctl(fd, 0x80084803, bytes(8))
        _bustype, vendor, product = struct.unpack("IHH", info)
        return vendor, product
    except OSError:
        return None
    finally:
        os.close(fd)


def list_hid_devices() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    try:
        names = sorted(os.listdir("/dev"))
    except OSError:
        return found
    for name in names:
        if not name.startswith("hidraw"):
            continue
        path = f"/dev/{name}"
        ids = hidraw_info(path)
        if ids is None:
            continue
        vid, pid = ids
        if vid != HID_VID or pid not in {HID_PID, 0xA1DA}:
            continue
        found.append(
            {
                "device": path,
                "description": "RigExpert HID",
                "hwid": f"USB VID:PID={vid:04X}:{pid:04X}",
                "vid": vid,
                "pid": pid,
                "serial_number": None,
                "likely_tinysa": False,
                "likely_analyzer": True,
            }
        )
    return found


def is_hid_path(path: str) -> bool:
    return path.startswith("/dev/hidraw") or path.startswith("hid:")


def com_bauds_for(model_hint: str = "") -> tuple[int, ...]:
    if "230 ZOOM" in model_hint.upper():
        return (115200, 38400)
    return COM_BAUDS
