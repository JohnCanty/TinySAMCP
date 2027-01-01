"""A fake tinySA on a pseudo-terminal, for tests and dry runs.

This is not a hardware emulator of the RF path. It speaks enough of the
USB console to exercise connect, identify, reads, and permitted writes.
"""

from __future__ import annotations

import os
import pty
import select
import struct
import threading
import time
import tty

from tinysamcp.protocol import parse_frequency_hz
from tinysamcp.screenshot import color_rle_bytes, mono_hex_bytes, pack_rgb565_be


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
        self.rbw_auto = False
        self.rbw_khz = 850.0
        self.paused = False
        self.trace_unit = "dBm"
        self.trace_scale = 10.0
        self.trace_reflevel = -10.0
        self.markers: dict[int, dict[str, float | bool | None]] = {
            1: {"on": True, "index": 2, "frequency_hz": 150_000_000.0, "level": -22.0},
            2: {"on": False, "index": None, "frequency_hz": None, "level": None},
            3: {"on": False, "index": None, "frequency_hz": None, "level": None},
            4: {"on": False, "index": None, "frequency_hz": None, "level": None},
        }
        self.commands: list[str] = []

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
        if line:
            self.commands.append(line)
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
        if line.split()[0] == "capture":
            self._write_capture(line)
            return
        body = self._body(line)
        self._write(f"{line}\r\n{body}ch> ")

    def screen_size(self) -> tuple[int, int]:
        if self.model in {"tinySA Ultra", "EasySA"}:
            return 480, 320
        return 320, 240

    def _write_capture(self, line: str) -> None:
        width, height = self.screen_size()
        parts = line.split()
        if len(parts) > 1 and self.model in {"tinySA Ultra", "EasySA", "EasySA Lite"}:
            payload = fake_rle8(width, height, accent=(0, 180, 80))
        else:
            payload = fake_rgb565(width, height, accent=(0, 180, 80))
        self._write_bytes(line.encode("ascii") + b"\r\n" + payload + b"ch> ")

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
            return (
                "commands: version info help frequencies data trace rbw sweep "
                "status vbat marker pause resume\r\n"
            )
        if cmd == "frequencies":
            return "".join(f"{freq:.0f}\r\n" for freq in self._freqs())
        if cmd == "data":
            which = parts[1] if len(parts) > 1 else "2"
            series = {"0": self.temp, "1": self.stored, "2": self.levels}.get(which)
            if series is None:
                return "data [0-2]\r\n"
            return "".join(f"{value:.9f}\r\n" for value in series)
        if cmd == "trace":
            return self._trace_command(parts)
        if cmd == "rbw":
            return self._rbw_command(parts)
        if cmd == "sweep":
            return self._sweep_command(parts)
        if cmd == "status":
            return "Paused\r\n" if self.paused else "Resuming\r\n"
        if cmd == "pause":
            self.paused = True
            return ""
        if cmd == "resume":
            self.paused = False
            return ""
        if cmd == "vbat":
            return "4012\r\n"
        if cmd == "marker":
            return self._marker_command(parts)
        if cmd == "deviceid":
            return "0\r\n"
        if cmd == "mode":
            return "low input\r\n"
        if cmd == "threads":
            return "fake threads\r\n"
        return "?\r\n"

    def _sweep_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            return f"{self.start_hz} {self.stop_hz} {self.points}\r\n"
        if len(parts) not in {3, 4}:
            return "usage: sweep {start(Hz)} {stop(Hz)} [points]\r\n"
        start = parse_frequency_hz(parts[1])
        stop = parse_frequency_hz(parts[2])
        if start is None or stop is None:
            return "?\r\n"
        points = self.points
        if len(parts) == 4:
            if not parts[3].isdigit():
                return "?\r\n"
            points = int(parts[3])
        self.start_hz = int(start)
        self.stop_hz = int(stop)
        self._resize(points)
        self._refresh_marker_readout()
        return ""

    def _rbw_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            prefix = "auto\r\n" if self.rbw_auto else ""
            return f"{prefix}{self._rbw_text()}\r\n"
        token = parts[1]
        if token.lower() == "auto":
            self.rbw_auto = True
            self.rbw_khz = 850.0
            return ""
        try:
            khz = float(token[:-3] if token.lower().endswith("khz") else token)
        except ValueError:
            return "?\r\n"
        self.rbw_auto = False
        self.rbw_khz = khz
        return ""

    def _rbw_text(self) -> str:
        if self.rbw_khz >= 1000:
            return f"{self.rbw_khz / 1000:.1f}MHz"
        if self.rbw_khz == int(self.rbw_khz):
            return f"{int(self.rbw_khz)}.0kHz" if self.rbw_khz >= 10 else f"{self.rbw_khz:.1f}kHz"
        return f"{self.rbw_khz:.1f}kHz"

    def _trace_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            return self._trace_text()
        if len(parts) == 2:
            self.trace_unit = parts[1]
            return ""
        if len(parts) == 3 and parts[1] in {"scale", "reflevel"}:
            value = 0.0 if parts[2].lower() == "auto" else float(parts[2])
            if parts[1] == "scale":
                self.trace_scale = 10.0 if parts[2].lower() == "auto" else value
            else:
                self.trace_reflevel = -10.0 if parts[2].lower() == "auto" else value
            return ""
        return "?\r\n"

    def _trace_text(self) -> str:
        return (
            f"1: {self.trace_unit} {self.trace_reflevel:.6f} {self.trace_scale:.6f}\r\n"
        )

    def _marker_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            return self._marker_text()
        if len(parts) != 3 or not parts[1].isdigit():
            return "usage: marker {id} on|off|peak|{freq}|{index}\r\n"
        marker_id = int(parts[1])
        if marker_id not in self.markers:
            return "?\r\n"
        action = parts[2]
        marker = self.markers[marker_id]
        if action.lower() == "off":
            marker["on"] = False
            return ""
        if action.lower() == "on":
            marker["on"] = True
            if marker["index"] is None:
                self._place_marker(marker_id, 0)
            return ""
        if action.lower() == "peak":
            peak_index = max(range(len(self.levels)), key=lambda i: self.levels[i])
            self._place_marker(marker_id, peak_index)
            return self._marker_line(marker_id)
        if action.isdigit() and parse_frequency_hz(action) is not None and int(action) < self.points:
            # Prefer index when the token is a valid point index.
            self._place_marker(marker_id, int(action))
            return ""
        freq = parse_frequency_hz(action)
        if freq is None:
            if action.isdigit():
                index = int(action)
                if 0 <= index < self.points:
                    self._place_marker(marker_id, index)
                    return ""
            return "?\r\n"
        freqs = self._freqs()
        index = min(range(len(freqs)), key=lambda i: abs(freqs[i] - freq))
        self._place_marker(marker_id, index)
        marker["frequency_hz"] = float(freq if self.start_hz <= freq <= self.stop_hz else freqs[index])
        return ""

    def _place_marker(self, marker_id: int, index: int) -> None:
        freqs = self._freqs()
        index = max(0, min(index, len(freqs) - 1))
        marker = self.markers[marker_id]
        marker["on"] = True
        marker["index"] = index
        marker["frequency_hz"] = freqs[index]
        marker["level"] = self.levels[index]

    def _refresh_marker_readout(self) -> None:
        for marker_id, marker in self.markers.items():
            if marker["on"] and marker["index"] is not None:
                self._place_marker(marker_id, int(marker["index"]))

    def _marker_text(self) -> str:
        lines = [
            self._marker_line(marker_id)
            for marker_id, marker in self.markers.items()
            if marker["on"]
        ]
        if not lines:
            return ""
        return "".join(lines)

    def _marker_line(self, marker_id: int) -> str:
        marker = self.markers[marker_id]
        freq = marker["frequency_hz"] or 0
        level = marker["level"] if marker["level"] is not None else 0.0
        return f"{marker_id}: {freq:.0f} Hz {level:.2f} {self.trace_unit}\r\n"

    def _resize(self, points: int) -> None:
        points = max(1, points)
        self.points = points
        self.levels = _resize_series(self.levels, points, -80.0)
        self.stored = _resize_series(self.stored, points, -70.0)
        self.temp = _resize_series(self.temp, points, -60.0)

    def _freqs(self) -> list[float]:
        if self.points == 1:
            return [float(self.start_hz)]
        step = (self.stop_hz - self.start_hz) / (self.points - 1)
        return [self.start_hz + i * step for i in range(self.points)]

    def _write(self, text: str) -> None:
        self._write_bytes(text.encode("ascii"))

    def _write_bytes(self, data: bytes) -> None:
        _write_all(self.master_fd, data)


def _resize_series(values: list[float], points: int, fill: float) -> list[float]:
    if len(values) == points:
        return list(values)
    if not values:
        return [fill] * points
    if points == 1:
        return [values[len(values) // 2]]
    resized: list[float] = []
    last = len(values) - 1
    for i in range(points):
        src = i * last / (points - 1)
        left = int(src)
        right = min(left + 1, last)
        frac = src - left
        resized.append(values[left] * (1 - frac) + values[right] * frac)
    return resized


class FakeEasySA(FakeTinySA):
    """Background console for EasySA or EasySA Lite banners and replies."""

    def __init__(self, model: str = "EasySA") -> None:
        super().__init__(model)
        self._thread = threading.Thread(target=self._serve, name="fake-easysa", daemon=True)
        if model == "EasySA Lite":
            self.points_max = 290
            self.marker_max = 4
            self.rbw_khz = 600.0
        else:
            self.points_max = 450
            self.marker_max = 8
            self.rbw_khz = 850.0
        self.markers = {
            marker_id: {"on": marker_id == 1, "index": 2 if marker_id == 1 else None,
                        "frequency_hz": 150_000_000.0 if marker_id == 1 else None,
                        "level": -22.0 if marker_id == 1 else None}
            for marker_id in range(1, self.marker_max + 1)
        }

    def _body(self, line: str) -> str:
        parts = line.split()
        cmd = parts[0]
        if cmd == "version":
            if self.model == "EasySA Lite":
                return "EasySA-Lite_0.7-test\r\n"
            return "EasySA4_0.34-test\r\nHW Version:fake\r\n"
        if cmd == "info":
            board = "tinySA v0.3" if self.model == "EasySA Lite" else "tinySA ULTRA"
            version = "EasySA-Lite_0.7-test" if self.model == "EasySA Lite" else "EasySA4_0.34-test"
            return (
                f"{board}\r\n"
                "2019-2026 Copyright @Erik Kaashoek\r\n"
                "SW licensed under GPL. See: https://github.com/erikkaashoek/tinySA\r\n"
                f"Version: {version}\r\n"
            )
        if cmd == "help":
            return (
                "commands: version info help frequencies data trace rbw sweep "
                "status vbat marker pause resume refresh\r\n"
            )
        if cmd == "data":
            which = parts[1] if len(parts) > 1 else "2"
            series = {"0": self.temp, "1": self.stored, "2": self.levels}.get(which)
            if series is None:
                return "data [0-2]\r\n"
            return "".join(f"{value:e}\r\n" for value in series)
        if cmd == "status":
            return "Paused\r\n" if self.paused else "Resumed\r\n"
        if cmd == "measure":
            return "measure: not in EasySA, use the original tinySA firmware\r\n"
        return super()._body(line)

    def _marker_line(self, marker_id: int) -> str:
        marker = self.markers[marker_id]
        freq = marker["frequency_hz"] or 0
        level = marker["level"] if marker["level"] is not None else 0.0
        index = marker["index"] if marker["index"] is not None else 0
        return f"{marker_id} {index} {freq:.0f} {level:.2e}\r\n"

    def _marker_command(self, parts: list[str]) -> str:
        if len(parts) == 3 and parts[1].isdigit() and not 1 <= int(parts[1]) <= self.marker_max:
            return "?\r\n"
        return super()._marker_command(parts)


class FakeNanoVNA:
    """Background console for one listed NanoVNA firmware banner."""

    BANNERS = {
        "nanovna-factory": {
            "version": "0.5.0-test\r\n",
            "info": (
                "NanoVNA\r\n"
                "2016-2020 Copyright @edy555\r\n"
                "Licensed under GPL. See: https://github.com/ttrftech/NanoVNA\r\n"
                "Version: 0.5.0-test\r\n"
            ),
            "family": "factory",
        },
        "nanovna-dislord": {
            "version": "1.2.52\r\n",
            "info": (
                "Board: NanoVNA-H 4\r\n"
                "2019-2024 Copyright @DiSlord (based on @edy555 source)\r\n"
                "Licensed under GPL.\r\n"
                "  https://github.com/DiSlord/NanoVNA-D\r\n"
                "Version: 1.2.52\r\n"
            ),
            "family": "dislord",
        },
        "nanovna-dipstick": {
            "version": "1.2.52\r\n",
            "info": (
                "Board: NanoVNA-H\r\n"
                "2019-2024 Copyright @DiSlord (based on @edy555 source)\r\n"
                "Dude Tested edition: DipStick Lite 0.18\r\n"
                "  Support DipStick: https://buymeacoffee.com/hamradiodude\r\n"
                "Version: 1.2.52\r\n"
            ),
            "family": "dislord",
        },
        "nanovna-nanovnape": {
            "version": "1.2.52\r\n",
            "info": (
                "Board: NanoVNA-H 4\r\n"
                "2019-2024 Copyright @DiSlord (based on @edy555 source)\r\n"
                "Version: 1.2.52\r\n"
                "NanoVNApe V0.7 by TheSmokinApe\r\n"
            ),
            "family": "dislord",
        },
    }

    def __init__(self, profile: str = "nanovna-factory") -> None:
        if profile not in self.BANNERS:
            raise ValueError(f"Unknown fake NanoVNA profile: {profile}")
        self.profile = profile
        self.banner = self.BANNERS[profile]
        self.master_fd, self.slave_fd = pty.openpty()
        tty.setraw(self.slave_fd)
        self.path = os.ttyname(self.slave_fd)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, name="fake-nanovna", daemon=True)
        self.points = 5
        self.start_hz = 100_000_000
        self.stop_hz = 200_000_000
        self.s11 = [(0.90, 0.10), (0.70, 0.20), (0.20, 0.05), (0.60, -0.10), (0.85, 0.02)]
        self.s21 = [(0.10, 0.00), (0.20, 0.01), (0.40, 0.02), (0.15, -0.01), (0.05, 0.00)]
        self.paused = False
        self.commands: list[str] = []

    def start(self) -> "FakeNanoVNA":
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

    def __enter__(self) -> "FakeNanoVNA":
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
        if line:
            self.commands.append(line)
        if not line:
            self._write("\r\nch> ")
            return
        if line == "refresh off" and self.banner["family"] == "dislord":
            self._write("refresh off\r\nch> ")
            return
        if line.split()[0] == "capture":
            self._write_capture(line)
            return
        body = self._body(line)
        self._write(f"{line}\r\n{body}ch> ")

    def screen_size(self) -> tuple[int, int]:
        info = self.banner["info"].lower()
        if self.profile == "nanovna-factory":
            return 320, 240
        if "lite" in info:
            return 320, 240
        if "h 4" in info or "h4" in info:
            return 480, 320
        return 320, 240

    def _write_capture(self, line: str) -> None:
        width, height = self.screen_size()
        parts = line.split()
        # NanoVNApe keeps plain capture. DipStick uses RLE8 only when capture has an argument.
        if len(parts) > 1 and self.profile == "nanovna-dipstick":
            payload = fake_rle8(width, height, accent=(40, 80, 220))
        else:
            payload = fake_rgb565(width, height, accent=(40, 80, 220))
        self._write_bytes(line.encode("ascii") + b"\r\n" + payload + b"ch> ")

    def _body(self, line: str) -> str:
        parts = line.split()
        cmd = parts[0]
        if cmd == "version":
            return self.banner["version"]
        if cmd == "info":
            return self.banner["info"]
        if cmd == "help":
            return "Commands: scan data frequencies sweep pause resume trace marker vbat help info version\r\n"
        if cmd == "frequencies":
            return "".join(f"{freq:.0f}\r\n" for freq in self._freqs())
        if cmd == "data":
            which = parts[1] if len(parts) > 1 else "0"
            series = {"0": self.s11, "1": self.s21}.get(which)
            if series is None:
                return "usage: data [array]\r\n"
            return "".join(f"{real:.6f} {imag:.6f}\r\n" for real, imag in series)
        if cmd == "sweep":
            return self._sweep_command(parts)
        if cmd == "trace":
            return "0 logmag CH0 10.000000 7.000000\r\n"
        if cmd == "marker":
            return self._marker_command(parts)
        if cmd == "vbat":
            return "4012 mV\r\n"
        if cmd == "pause":
            self.paused = True
            return ""
        if cmd == "resume":
            self.paused = False
            return ""
        if cmd == "scan":
            return ""
        if cmd in {
            "reset", "freq", "offset", "dac", "saveconfig", "clearconfig",
            "bandwidth", "port", "gain", "power", "sample", "cal", "save",
            "recall", "edelay", "vbat_offset", "transform", "threshold",
            "color", "time", "sd_delete", "dump", "s21offset", "measure",
            "refresh", "touch", "release", "tcxo", "smooth", "config",
            "usart_cfg", "msg", "stat", "sd_list",
        }:
            if len(parts) == 1 and cmd in {
                "dac", "threshold", "vbat_offset", "edelay", "cal", "color",
                "bandwidth", "power", "offset", "tcxo", "time", "smooth",
                "usart_cfg", "s21offset", "dump", "stat", "sd_list",
            }:
                return f"{cmd} read\r\n"
            return ""
        return f"{cmd}?\r\n"

    def _sweep_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            return f"{self.start_hz} {self.stop_hz} {self.points}\r\n"
        if self.banner["family"] == "factory" and len(parts) != 3:
            return "usage: sweep {start(Hz)} [stop(Hz)]\r\n"
        if len(parts) not in {3, 4}:
            return "usage: sweep {start(Hz)} [stop(Hz)] [points]\r\n"
        self.start_hz = int(float(parts[1]))
        self.stop_hz = int(float(parts[2]))
        if len(parts) == 4:
            self.points = int(parts[3])
            self.s11 = _resize_pairs(self.s11, self.points)
            self.s21 = _resize_pairs(self.s21, self.points)
        return ""

    def _marker_command(self, parts: list[str]) -> str:
        if len(parts) == 1:
            return "1 2 150000000\r\n"
        limit = 4 if self.banner["family"] == "factory" else 8
        if parts[0:1] == ["marker"] and len(parts) == 2 and parts[1] in {"on", "off"}:
            return ""
        if len(parts) == 3 and parts[1].isdigit() and 1 <= int(parts[1]) <= limit:
            return ""
        return "marker [n] [on|off|{index}]\r\n"

    def _freqs(self) -> list[float]:
        if self.points == 1:
            return [float(self.start_hz)]
        step = (self.stop_hz - self.start_hz) / (self.points - 1)
        return [self.start_hz + i * step for i in range(self.points)]

    def _write(self, text: str) -> None:
        self._write_bytes(text.encode("ascii"))

    def _write_bytes(self, data: bytes) -> None:
        _write_all(self.master_fd, data)


class FakeRigExpert:
    """Serial COM fake for RigExpert Default Firmware.

    Speaks VER, OK after FQ and SW, and comma-separated FRX or FDB rows.
    AntScope2 sends FQ and SW in hertz and reads reply frequencies in MHz.
    """

    def __init__(self, model: str = "AA-54", version: str = "123") -> None:
        self.model = model
        self.version = version
        self.master_fd, self.slave_fd = pty.openpty()
        tty.setraw(self.slave_fd)
        self.path = os.ttyname(self.slave_fd)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, name="fake-rigexpert", daemon=True)
        self.center_hz = 15_000_000.0
        self.span_hz = 10_000_000.0
        self.points = 5
        self.stopped = False
        self.commands: list[str] = []
        self.packed_lines: list[str] = []

    def start(self) -> "FakeRigExpert":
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

    def __enter__(self) -> "FakeRigExpert":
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
                chunk = os.read(self.master_fd, 256)
            except OSError:
                break
            if not chunk:
                continue
            buf.extend(chunk)
            while True:
                end = _line_end(buf)
                if end is None:
                    break
                raw = bytes(buf[:end])
                del buf[: end + 1]
                while buf[:1] in (b"\n", b"\r"):
                    del buf[:1]
                line = raw.decode("ascii", errors="replace").strip()
                if not line:
                    continue
                self.commands.append(line)
                self._reply(line)

    def _reply(self, line: str) -> None:
        upper = line.upper()
        if upper == "VER":
            self._write(f"{self.model} {self.version} REV 1\r\n")
            return
        if upper.startswith("Z") and self._packed():
            try:
                point = int(line[1:])
            except ValueError:
                self._write("ERROR\r\n")
                return
            if 0 <= point < len(self.packed_lines):
                self._write(self.packed_lines[point] + "\r\n")
            return
        if upper.startswith("FQ"):
            try:
                self.center_hz = float(line[2:])
            except ValueError:
                self._write("ERROR\r\n")
                return
            self._write("OK\r\n")
            return
        if upper.startswith("SW"):
            try:
                self.span_hz = float(line[2:])
            except ValueError:
                self._write("ERROR\r\n")
                return
            self._write("OK\r\n")
            return
        if upper.startswith("FRX") or upper.startswith("FDB"):
            try:
                points = int(line[3:] or "1")
            except ValueError:
                self._write("ERROR\r\n")
                return
            self.points = max(1, points)
            self.stopped = False
            self._write("OK\r\n")
            if self._packed() and upper.startswith("FRX"):
                from tinysamcp.aa55 import encode_line, packed_point_count

                self.packed_lines = []
                # FRX n returns n+1 packed lines, ids 0 through n.
                for index in range(packed_point_count(self.points)):
                    packed = encode_line(50.0, 0.0, index)
                    self.packed_lines.append(packed)
                    self._write(packed + "\r\n")
                return
            start = self.center_hz - self.span_hz / 2.0
            step = 0.0 if self.points == 1 else self.span_hz / (self.points - 1)
            for index in range(self.points):
                fq_mhz = (start + index * step) / 1_000_000.0
                if upper.startswith("FDB"):
                    self._write(f"{fq_mhz:.6f},-12.0,0.0\r\n")
                else:
                    self._write(f"{fq_mhz:.6f},50.0,0.0\r\n")
            return
        if upper == "OFF":
            self.stopped = True
            self._write("OK\r\n")
            return
        if upper == "SCREENSHOT":
            payload = fake_rigexpert_screenshot(self.model)
            if payload is None:
                self._write("ERROR\r\n")
                return
            self._write_bytes(b"screenshot: " + payload)
            return
        self._write("ERROR\r\n")

    def _packed(self) -> bool:
        from tinysamcp.aa55 import uses_packed_serial

        banner = f"{self.model} {self.version} REV 1"
        return uses_packed_serial(banner, self.model, "com")

    def _write(self, text: str) -> None:
        self._write_bytes(text.encode("ascii"))

    def _write_bytes(self, data: bytes) -> None:
        _write_all(self.master_fd, data)


class FakeMatchdayHid:
    """In-memory HID fake for MATCHDAY VER and FULLINFO."""

    def __init__(self, serial: str = "180012345", version: str = "1.15.0a", name: str = "Match") -> None:
        self.serial = serial
        self.version = version
        self.name = name
        self.path = "hid:fake-matchday"
        self.commands: list[str] = []
        self._out = bytearray()
        self._lock = threading.Lock()

    def start(self) -> "FakeMatchdayHid":
        from tinysamcp.rigexpert_link import FAKE_PORTS

        FAKE_PORTS[self.path] = self
        return self

    def stop(self) -> None:
        from tinysamcp.rigexpert_link import FAKE_PORTS

        FAKE_PORTS.pop(self.path, None)

    def close(self) -> None:
        return None

    @property
    def in_waiting(self) -> int:
        with self._lock:
            return len(self._out)

    def write(self, data: bytes) -> int:
        payload = data
        if payload and payload[0] == 7:
            payload = payload[1:]
        if not payload:
            return len(data)
        count = payload[0]
        command = payload[1 : 1 + count].decode("ascii", errors="replace").strip()
        self.commands.append(command)
        upper = command.upper()
        if upper == "VER":
            self._queue(f"{self.serial},{self.version},LIC3\r\n")
        elif upper == "FULLINFO":
            self._queue(f"NAME\t{self.name}\r\nHW\tTest\r\n")
        else:
            self._queue("ERROR\r\n")
        return len(data)

    def read(self, size: int = 1) -> bytes:
        with self._lock:
            if not self._out:
                return b""
            chunk = bytes(self._out[:64])
            del self._out[:64]
            return chunk

    def _queue(self, text: str) -> None:
        raw = text.encode("ascii")
        report = bytearray(64)
        report[0] = 7
        report[1] = len(raw)
        report[2 : 2 + len(raw)] = raw
        with self._lock:
            self._out.extend(report)

    def __enter__(self) -> "FakeMatchdayHid":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()


def _resize_pairs(values: list[tuple[float, float]], points: int) -> list[tuple[float, float]]:
    if points <= 0:
        return []
    if not values:
        return [(1.0, 0.0)] * points
    if len(values) == points:
        return list(values)
    resized: list[tuple[float, float]] = []
    last = len(values) - 1
    for i in range(points):
        src = 0 if points == 1 else i * last / (points - 1)
        left = int(src)
        right = min(left + 1, last)
        frac = src - left
        real = values[left][0] * (1 - frac) + values[right][0] * frac
        imag = values[left][1] * (1 - frac) + values[right][1] * frac
        resized.append((real, imag))
    return resized


def fake_rgb565(width: int, height: int, accent: tuple[int, int, int]) -> bytes:
    """A recognizable RGB565 frame: dark field, colored border, and a center bar."""
    out = bytearray()
    for y in range(height):
        for x in range(width):
            if x < 4 or y < 4 or x >= width - 4 or y >= height - 4:
                color = accent
            elif height // 2 - 6 <= y <= height // 2 + 6:
                color = (240, 240, 240)
            else:
                color = (16, 16, 24)
            out.extend(pack_rgb565_be(*color))
    return bytes(out)


def fake_rle8(width: int, height: int, accent: tuple[int, int, int]) -> bytes:
    """BM RLE8 capture with a two-color palette, matching the firmware header."""
    background = pack_rgb565_be(16, 16, 24)
    mark = pack_rgb565_be(*accent)
    header = struct.pack("<HHHBBH", 0x4D42, width, height, 8, 1, 4)
    palette = background + mark
    rows = bytearray()
    for y in range(height):
        indexes = bytes(1 if y < 8 or y >= height - 8 else 0 for _ in range(width))
        packed = _packbits(indexes)
        rows.extend(struct.pack("<H", len(packed)))
        rows.extend(packed)
    return header + palette + bytes(rows)


def _packbits(indexes: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(indexes):
        run = 1
        while i + run < len(indexes) and indexes[i + run] == indexes[i] and run < 128:
            run += 1
        if run >= 3:
            out.append(257 - run)
            out.append(indexes[i])
            i += run
            continue
        start = i
        i += 1
        while i < len(indexes) and i - start < 128:
            run = 1
            while i + run < len(indexes) and indexes[i + run] == indexes[i] and run < 128:
                run += 1
            if run >= 3:
                break
            i += 1
        literal = indexes[start:i]
        out.append(len(literal) - 1)
        out.extend(literal)
    return bytes(out)


def fake_rigexpert_screenshot(model: str) -> bytes | None:
    if model in {"AA-30", "AA-54", "AA-170"}:
        return mono_hex_bytes(133, 64, black=False)
    if model in {"AA-230 ZOOM", "AA-55 ZOOM"}:
        height, width = (220, 290) if model == "AA-230 ZOOM" else (240, 320)
        return color_rle_bytes(height * width, color=0x07E0)
    return None


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _line_end(buf: bytearray) -> int | None:
    for i, byte in enumerate(buf):
        if byte in (10, 13):  # LF or CR
            return i
    return None
