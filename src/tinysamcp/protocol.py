"""USB serial protocol helpers for tinySA and tinySA Ultra.

The analyzer speaks a text console over USB CDC. Commands end with CR.
Replies echo the command, then the payload, then the prompt ``ch> ``.
"""

from __future__ import annotations

import re
from typing import Iterable

PROMPT = b"ch> "
COMMAND_TIMEOUT = b"Command timeout\r\n"
BAUD_RATE = 115200

# Shared ST CDC ID used by the original tinySA (and older Ultra firmware).
USB_ID_TINYSA = (0x0483, 0x5740)
# tinySA Ultra firmware V1.4273 and later.
USB_ID_ULTRA = (0x1781, 0x0A44)
KNOWN_USB_IDS = {USB_ID_TINYSA, USB_ID_ULTRA}

# Commands that wait on the sweep thread and may sit for up to ~20 s.
SLOW_COMMANDS = re.compile(
    r"^(data|trace|rbw|vbat|capture|sweeptime|status|sweep|marker|info|frequencies)\b"
)

READ_COMMANDS = {
    "version",
    "info",
    "help",
    "frequencies",
    "data",
    "trace",
    "rbw",
    "sweep",
    "status",
    "vbat",
    "marker",
    "deviceid",
    "mode",
    "threads",
}


def is_slow_command(command: str) -> bool:
    return bool(SLOW_COMMANDS.match(command.strip()))


def strip_reply(command: str, raw: bytes) -> str:
    """Remove the echoed command and trailing prompt from a text reply."""
    text = raw.decode("utf-8", errors="replace")
    echo = command + "\r\n"
    if text.startswith(echo):
        text = text[len(echo) :]
    elif text.startswith(command + "\n"):
        text = text[len(command) + 1 :]
    if text.endswith("ch> "):
        text = text[: -len("ch> ")]
    elif text.endswith("ch>"):
        text = text[: -len("ch>")]
    return text.strip()


def parse_numbers(text: str) -> list[float]:
    values: list[float] = []
    for line in text.splitlines():
        token = line.strip().split()[0] if line.strip() else ""
        if not token:
            continue
        try:
            values.append(float(token))
        except ValueError:
            continue
    return values


def classify_version(version_text: str) -> dict[str, str]:
    """Identify the analyzer from its version banner."""
    first = version_text.strip().splitlines()[0] if version_text.strip() else ""
    lowered = version_text.lower()
    if "nanovna" in lowered:
        raise_identify("That serial device identifies as a NanoVNA, not a tinySA.")
    if "tinysa4" in lowered or "ultra" in lowered:
        model = "tinySA Ultra"
        kind = "ultra"
    elif "tinysa" in lowered:
        model = "tinySA"
        kind = "basic"
    else:
        raise_identify("The connected device does not identify as a tinySA.")
    return {"model": model, "kind": kind, "firmware": first or version_text.strip()}


def raise_identify(message: str) -> None:
    from tinysamcp.errors import IdentifyError

    raise IdentifyError(message)


def parse_trace_unit(trace_text: str) -> str | None:
    match = re.search(r"^\s*\d+:\s*(\S+)", trace_text, re.MULTILINE)
    return match.group(1) if match else None


def parse_rbw_hz(rbw_text: str) -> float | None:
    match = re.search(r"([\d.]+)\s*([kMG]?)Hz\s*$", rbw_text.strip())
    if not match:
        return None
    scale = {"": 1.0, "k": 1e3, "M": 1e6, "G": 1e9}[match.group(2)]
    return float(match.group(1)) * scale


def parse_vbat_volts(vbat_text: str) -> float | None:
    match = re.search(r"(\d+)", vbat_text)
    if not match:
        return None
    millivolts = int(match.group(1))
    if millivolts > 100:  # firmware reports millivolts
        return millivolts / 1000.0
    return float(millivolts)


def looks_like_tinysa_port(vid: int | None, pid: int | None, description: str = "") -> bool:
    if vid is not None and pid is not None and (vid, pid) in KNOWN_USB_IDS:
        return True
    blob = description.lower()
    return "tinysa" in blob or "tiny sa" in blob


def command_allowed(command: str) -> bool:
    """True when a console command is a read-only query this app will send."""
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name not in READ_COMMANDS:
        return False
    if name == "data":
        return len(parts) == 2 and parts[1] in {"0", "1", "2"}
    # Query forms only: no extra arguments that would change settings.
    return len(parts) == 1 or (name == "trace" and parts[1:] == [])


def first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def join_lines(lines: Iterable[str]) -> str:
    return "\n".join(lines)
