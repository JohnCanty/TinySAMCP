"""A fake tinySA on a pseudo-terminal, for tests and dry runs.

This is not a hardware emulator of the RF path. It speaks enough of the
USB console to exercise connect, identify, and read operations.
"""

from __future__ import annotations

import os
import pty
import select
import threading
import time
import tty


class FakeTinySA:
    """Background console that answers a subset of tinySA commands."""

    def __init__(self, model: str = "tinySA") -> None:
        self.model = model
        self.master_fd, self.slave_fd = pty.openpty()
        tty.setraw(self.slave_fd)
        self.path = os.ttyname(self.slave_fd)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, name="fake-tinysa", daemon=True)
        self.points = 5
        self.start_hz = 100_000_000
        self.stop_hz = 200_000_000
        self.levels = [-80.0, -40.5, -22.0, -55.25, -90.0]
        self.stored = [-70.0, -71.0, -72.0, -73.0, -74.0]
        self.temp = [-60.0, -61.0, -62.0, -63.0, -64.0]
        self.refresh = False

    def start(self) -> "FakeTinySA":
        self._thread.start()
        time.sleep(0.05)
        return self

    def stop(self) -> None:
        self._stop.set()
        try:
            os.write(self.master_fd, b"\n")
        except OSError:
            pass
        self._thread.join(timeout=1.0)
        for fd in (self.master_fd, self.slave_fd):
            try:
                os.close(fd)
            except OSError:
                pass

    def __enter__(self) -> "FakeTinySA":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _serve(self) -> None:
        buf = bytearray()
        while not self._stop.is_set():
            ready, _, _ = select.select([self.master_fd], [], [], 0.1)
            if not ready:
                continue
            try:
                chunk = os.read(self.master_fd, 1024)
            except OSError:
                break
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                cut = _line_end(buf)
                if cut is None:
                    break
                raw = bytes(buf[:cut]).decode("ascii", errors="replace")
                del buf[: cut + 1]
                line = raw.replace("\r", "").strip()
                self._reply(line)

    def _reply(self, line: str) -> None:
        if line == "refresh off":
            self.refresh = False
            self._write("refresh off\r\nch> ")
            return
        if line == "refresh on":
            self.refresh = True
            self._write("refresh on\r\nch> ")
            return
        if not line:
            self._write("\r\nch> ")
            return
        body = self._body(line)
        self._write(f"{line}\r\n{body}ch> ")

    def _body(self, line: str) -> str:
        parts = line.split()
        cmd = parts[0]
        if cmd == "version":
            if self.model == "tinySA Ultra":
                return "tinySA4_v1.4-test\r\nHW Version:fake\r\n"
            return "tinySA_v1.4-test\r\n"
        if cmd == "info":
            return (
                f"tinySA {self.model} fake console\r\n"
                "Firmware: test\r\n"
                "201 points max\r\n"
            )
        if cmd == "help":
            return "commands: version info help frequencies data trace rbw sweep status vbat marker\r\n"
        if cmd == "frequencies":
            return "".join(f"{freq:.0f}\r\n" for freq in self._freqs())
        if cmd == "data":
            which = parts[1] if len(parts) > 1 else "2"
            series = {"0": self.temp, "1": self.stored, "2": self.levels}.get(which)
            if series is None:
                return "data [0-2]\r\n"
            return "".join(f"{value:.9f}\r\n" for value in series)
        if cmd == "trace":
            return "1: dBm -10.000000 10.000000\r\n"
        if cmd == "rbw":
            return "850.0kHz\r\n"
        if cmd == "sweep":
            return f"{self.start_hz} {self.stop_hz} {self.points}\r\n"
        if cmd == "status":
            return "Resuming\r\n"
        if cmd == "vbat":
            return "4012\r\n"
        if cmd == "marker":
            return "1: 150000000 Hz -22.00 dBm\r\n"
        if cmd == "deviceid":
            return "0\r\n"
        if cmd == "mode":
            return "low input\r\n"
        if cmd == "threads":
            return "fake threads\r\n"
        return "?\r\n"

    def _freqs(self) -> list[float]:
        if self.points == 1:
            return [float(self.start_hz)]
        step = (self.stop_hz - self.start_hz) / (self.points - 1)
        return [self.start_hz + i * step for i in range(self.points)]

    def _write(self, text: str) -> None:
        os.write(self.master_fd, text.encode("ascii"))


def _line_end(buf: bytearray) -> int | None:
    for i, byte in enumerate(buf):
        if byte in (10, 13):  # LF or CR
            return i
    return None
