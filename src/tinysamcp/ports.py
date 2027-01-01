"""Discover serial ports that may be a tinySA."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from tinysamcp.protocol import looks_like_tinysa_port


@dataclass
class SerialPortInfo:
    device: str
    description: str
    hwid: str
    vid: int | None
    pid: int | None
    serial_number: str | None
    likely_tinysa: bool
    likely_analyzer: bool

    def as_dict(self) -> dict:
        return asdict(self)


def list_serial_ports() -> list[SerialPortInfo]:
    from serial.tools import list_ports

    found: list[SerialPortInfo] = []
    for port in list_ports.comports():
        vid = port.vid
        pid = port.pid
        description = port.description or ""
        found.append(
            SerialPortInfo(
                device=port.device,
                description=description,
                hwid=port.hwid or "",
                vid=vid,
                pid=pid,
                serial_number=port.serial_number,
                likely_tinysa=looks_like_tinysa_port(vid, pid, description),
                likely_analyzer=looks_like_tinysa_port(vid, pid, description)
                or "nanovna" in description.lower(),
            )
        )
    try:
        from tinysamcp.rigexpert_link import list_hid_devices

        for item in list_hid_devices():
            found.append(
                SerialPortInfo(
                    device=item["device"],
                    description=item["description"],
                    hwid=item["hwid"],
                    vid=item["vid"],
                    pid=item["pid"],
                    serial_number=item["serial_number"],
                    likely_tinysa=False,
                    likely_analyzer=True,
                )
            )
    except Exception:
        pass
    found.sort(key=lambda item: (not item.likely_analyzer, item.device))
    return found


def preferred_port(ports: list[SerialPortInfo] | None = None) -> str | None:
    ports = ports if ports is not None else list_serial_ports()
    for port in ports:
        if port.likely_analyzer:
            return port.device
    return None
