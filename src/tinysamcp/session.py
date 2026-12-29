"""Connection state and read-oriented analyzer operations."""

from __future__ import annotations

import threading
from typing import Any, Callable

from tinysamcp.errors import IdentifyError, NotConnectedError, TinySAError
from tinysamcp.link import SerialLink, open_serial
from tinysamcp.ports import SerialPortInfo, list_serial_ports, preferred_port
from tinysamcp.protocol import (
    classify_version,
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

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            ports = [port.as_dict() for port in self._safe_ports()]
            connected = self._link is not None
            if connected and self._identity:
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


def _peak(freqs: list[float], values: list[float]) -> dict[str, float] | None:
    if not freqs or not values or len(freqs) != len(values):
        return None
    index = max(range(len(values)), key=lambda i: values[i])
    return {"index": float(index), "frequency_hz": freqs[index], "level": values[index]}


SESSION = AnalyzerSession()
