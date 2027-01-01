"""Serial link to a tinySA console."""

from __future__ import annotations

import threading
import time
from typing import Protocol

from tinysamcp.errors import DeviceTimeoutError, TinySAError
from tinysamcp.logging_facility import LoggingFacility
from tinysamcp.protocol import (
    BAUD_RATE,
    COMMAND_TIMEOUT,
    PROMPT,
    command_allowed,
    is_slow_command,
    is_write_command,
    strip_reply,
)


class BytePort(Protocol):
    def write(self, data: bytes) -> int | None: ...
    def read(self, size: int = 1) -> bytes: ...
    def close(self) -> None: ...
    @property
    def in_waiting(self) -> int: ...


class SerialLink:
    """One exclusive text console session."""

    def __init__(
        self,
        port: BytePort,
        timeout: float = 2.0,
        profile: str = "tinysa",
        family: str = "tinysa",
        board: str | None = None,
        traffic: LoggingFacility | None = None,
    ) -> None:
        self.port = port
        self.timeout = timeout
        self.profile = profile
        self.family = family
        self.board = board
        self.traffic = traffic
        self._lock = threading.Lock()
        self._pending = bytearray()

    def close(self) -> None:
        with self._lock:
            self.port.close()

    def write_raw(self, data: bytes) -> None:
        written = self.port.write(data)
        if written is not None and written != len(data):
            raise TinySAError("Short write to the serial port.")

    def command(
        self,
        command: str,
        timeout: float | None = None,
        *,
        write_permitted: bool = False,
    ) -> str:
        command = command.strip()
        if command_allowed(command, self.profile, self.family, self.board):
            pass
        elif write_permitted and is_write_command(command, self.profile, self.family, self.board):
            pass
        else:
            if self.traffic is not None:
                self.traffic.log_device_refused(
                    command, f"Refusing to send a command that can change settings: {command}"
                )
            raise TinySAError(f"Refusing to send a command that can change settings: {command}")
        slow = is_slow_command(command)
        wait = timeout if timeout is not None else (22.0 if slow else self.timeout)
        sent = (command + "\r").encode("ascii")
        with self._lock:
            self._log_sent(command, sent)
            self.write_raw(sent)
            echo = (command + "\r\n").encode("ascii")
            logged_reply = False
            try:
                self._read_until(echo, min(wait, 3.0) if not slow else wait)
                if slow:
                    payload, which = self._read_until_any([PROMPT, COMMAND_TIMEOUT], 22.0)
                    raw = echo + payload
                    self._log_reply(command, raw)
                    logged_reply = True
                    if which == 1:
                        raise DeviceTimeoutError("The tinySA gave up after 20 s (Command timeout).")
                else:
                    payload = self._read_until(PROMPT, wait)
                    raw = echo + payload
                    self._log_reply(command, raw)
                    logged_reply = True
            except DeviceTimeoutError:
                if not logged_reply:
                    self._log_reply(command, bytes(self._pending))
                raise
            return strip_reply(command, raw)

    def capture_bytes(self, command: str, ready, timeout: float = 45.0) -> bytes:
        """Send a binary console command and read until ready() says the payload is complete.

        Pixel data can contain CR, LF, or the prompt bytes, so this does not
        stop at the first ``ch> ``. After the payload, the trailing prompt is
        consumed so the next text command stays in sync.
        """
        command = command.strip()
        wait = timeout
        sent = (command + "\r").encode("ascii")
        with self._lock:
            self._log_sent(command, sent)
            self.write_raw(sent)
            echo = (command + "\r\n").encode("ascii")
            try:
                self._read_until(echo, min(wait, 5.0))
            except DeviceTimeoutError:
                self._log_reply(command, bytes(self._pending))
                raise
            buf = bytearray(self._pending)
            self._pending = bytearray()
            deadline = time.monotonic() + wait
            while True:
                used = ready(bytes(buf))
                if used is not None:
                    payload = bytes(buf[:used])
                    self._pending = bytearray(buf[used:])
                    self._consume_prompt(max(0.2, deadline - time.monotonic()))
                    self._log_reply(command, echo + payload)
                    return payload
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._pending = buf
                    self._log_reply(command, echo + bytes(buf))
                    raise DeviceTimeoutError("The analyzer did not return a complete screen capture.")
                chunk = self.port.read(max(1, getattr(self.port, "in_waiting", 0) or 1))
                if chunk:
                    buf.extend(chunk)
                else:
                    time.sleep(min(0.01, remaining))

    def _consume_prompt(self, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        buf = self._pending
        self._pending = bytearray()
        while True:
            found = buf.find(PROMPT)
            if found >= 0:
                self._pending = bytearray(buf[found + len(PROMPT) :])
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # A capture that already decoded is usable even if the prompt is late.
                self._pending = buf
                return
            chunk = self.port.read(max(1, getattr(self.port, "in_waiting", 0) or 1))
            if chunk:
                buf.extend(chunk)
            else:
                time.sleep(min(0.01, remaining))

    def resync(self, settle: float = 0.05) -> None:
        with self._lock:
            self._pending.clear()
            self._drain()
            try:
                self._log_sent("", b"\r")
                self.write_raw(b"\r")
                reply = self._read_until(PROMPT, 1.5)
                self._log_reply("", reply)
            except DeviceTimeoutError:
                self._log_reply("", bytes(self._pending))
            time.sleep(settle)
            self._pending.clear()
            self._drain()

    def disable_screen_push(self) -> None:
        """Turn off leftover remote-desktop refresh from other PC apps."""
        with self._lock:
            payload = b"\rrefresh off\r"
            self._log_sent("refresh off", payload)
            self.write_raw(payload)
        time.sleep(0.3)
        self.resync()

    def _log_sent(self, command: str, payload: bytes) -> None:
        if self.traffic is not None:
            self.traffic.log_device_sent(command, payload)

    def _log_reply(self, command: str, payload: bytes) -> None:
        if self.traffic is not None:
            self.traffic.log_device_reply(command, payload)

    def _drain(self) -> None:
        waiting = getattr(self.port, "in_waiting", 0) or 0
        if waiting:
            self.port.read(waiting)

    def _read_until(self, pattern: bytes, timeout: float) -> bytes:
        data, _ = self._read_until_any([pattern], timeout)
        return data

    def _read_until_any(self, patterns: list[bytes], timeout: float) -> tuple[bytes, int]:
        deadline = time.monotonic() + timeout
        buf = self._pending
        self._pending = bytearray()
        while True:
            best = -1
            which = -1
            for index, pattern in enumerate(patterns):
                found = buf.find(pattern)
                if found >= 0 and (best < 0 or found < best):
                    best = found
                    which = index
            if which >= 0:
                end = best + len(patterns[which])
                taken = bytes(buf[:end])
                self._pending = bytearray(buf[end:])
                return taken, which
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._pending = buf
                raise DeviceTimeoutError("The analyzer did not answer in time.")
            chunk = self.port.read(max(1, getattr(self.port, "in_waiting", 0) or 1))
            if chunk:
                buf.extend(chunk)
            else:
                time.sleep(min(0.01, remaining))


def open_serial(path: str, baud: int = BAUD_RATE):
    import serial

    ser = serial.Serial(
        port=path,
        baudrate=baud,
        timeout=0.05,
        write_timeout=2,
    )
    try:
        ser.reset_input_buffer()
        ser.reset_output_buffer()
    except Exception:
        pass
    return ser
