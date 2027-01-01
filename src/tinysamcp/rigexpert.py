"""Confirmed RigExpert commands for the two TinySAMCP selections.

Default Firmware follows the AntScope2 communication API:
serial COM text commands and USB HID report 7. MATCHDAY documents the
MATCH HID identity path (VER and FULLINFO) and the firmware-update path.
Commands that those repositories do not confirm for a selection stay out.
"""

from __future__ import annotations

import re
from typing import Any

PROFILE_RIGEXPERT = "rigexpert-default"
PROFILE_MATCHDAY = "rigexpert-matchday"

RIGEXPERT_PROFILES = {PROFILE_RIGEXPERT, PROFILE_MATCHDAY}

# AntScope2 analyzer/hid_analyzer.h
HID_VID = 0x0483
HID_PID = 0xA1DE
HID_BOOT_PID = 0xA1DA
HID_REPORT_ID = 7
HID_REPORT_SIZE = 64

# AntScope2 com_analyzer.cpp: 38400 by default, 115200 for AA-230 ZOOM.
COM_BAUDS = (38400, 115200)

# AntScope2 analyzerparameters.h model names and kHz ranges.
# COMPORT is a host mode, not a firmware banner.
MODELS: tuple[tuple[str, int, int], ...] = (
    ("AA-3000 ZOOM", 100, 3_000_000),
    ("AA-30 ZERO", 60, 30_000),
    ("AA-30.ZERO", 60, 170_000),
    ("AA-30", 100, 30_000),
    ("AA-35 ZOOM", 60, 35_000),
    ("AA-54", 100, 54_000),
    ("AA-55 ZOOM", 60, 55_000),
    ("AA-170", 100, 170_000),
    ("AA-200", 100, 200_000),
    ("AA-2000 ZOOM", 100, 2_000_000),
    ("AA-230PRO", 100, 230_000),
    ("AA-230 ZOOM", 100, 230_000),
    ("AA-230", 100, 230_000),
    ("Stick 230", 100, 230_000),
    ("Stick Pro", 100, 600_000),
    ("AA-500", 100, 500_000),
    ("AA-520", 100, 520_000),
    ("AA-600", 100, 600_000),
    ("AA-650 ZOOM", 100, 650_000),
    ("AA-700 ZOOM", 100, 700_000),
    ("AA-1000", 100, 1_000_000),
    ("AA-1400", 100, 1_400_000),
    ("AA-1500 ZOOM", 100, 1_500_000),
    ("Zero II", 100, 1_000_000),
    ("Touch E-Ink", 100, 15_000_000),
    ("Touch", 100, 15_000_000),
    ("Stick XPro", 100, 1_000_000),
    ("Stick 500", 100, 500_000),
    ("WilsonPro CAA", 100, 1_500_000),
    ("AA-1500 ZOOM SE", 100, 1_500_000),
    ("AA-1500 SE", 100, 1_500_000),
    ("MATCH U", 100, 500_000),
    ("Match", 100, 750_000),
)

MATCH_PREFIXES = {"1800", "1810"}
MATCH_U_PREFIXES = {"1801", "1811"}
MATCH_VER = re.compile(
    r"^(\d{9}),(\d{1,3}\.\d{1,3}(?:\.\d{1,3})?a?),LIC(\d+)\s*$",
    re.IGNORECASE,
)
MAX_DOTS = 2000
DEFAULT_POINTS = 100
DEFAULT_MIN_KHZ = 100
DEFAULT_MAX_KHZ = 30_000

# Commands left out, with the reason, for the README and the report.
LEFT_OUT_DEFAULT = (
    ("RESET", "AntScope2 and MATCHDAY use RESET only to enter the firmware bootloader."),
    ("BOOTLOADER", "Serial firmware-update entry, not a measurement command."),
    ("REBOOT", "AntScope2 sends REBOOT after a license update."),
    ("cals", "Developer-mode calibration in AntScope2."),
    ("calt", "Developer-mode calibration in AntScope2."),
    ("calrl", "AntScope2 autocalibration write."),
    ("CALFIVEKOHM", "Developer-mode calibration in AntScope2."),
    (
        "screenshot on MATCHDAY, 0×0 models, and serial models other than AA-230 ZOOM and AA-55 ZOOM",
        "MATCHDAY does not document screenshot. AntScope2 marks some models 0×0. Serial screenshot is confirmed only for AA-230 ZOOM and AA-55 ZOOM.",
    ),
    (
        "AA-55 packed screenshot",
        "AntScope2 turns the screenshot button off when AA-55 firmware uses the packed protocol after firmware 125.",
    ),
    ("FLASHH", "Reads measurements stored on the analyzer; the reply layout is not a confirmed text table."),
    ("FLASHFRX", "Reads one stored measurement; the reply layout is not a confirmed text table."),
    ("EFRX", "User-data measurement mode, not the R/X sweep TinySAMCP returns."),
    ("ping", "Serial keepalive used by AntScope2, not a measurement read."),
    ("license blobs", "AntScope2 licenseagent sends encoded license data. MATCHDAY does not send license commands."),
    ("BLE binary protocol", "Bluetooth frames are not the USB text protocol."),
    ("FDB on experimental AA-55 packed serial", "AntScope2 serial does not parse packed S21. The packed path reads FRX only."),
    ("NanoVNA console", "AntScope2 can talk to a NanoVNA. That is not RigExpert firmware."),
)

LEFT_OUT_MATCHDAY = (
    ("FQ", "MATCHDAY does not send FQ. Measurement commands stay on RigExpert (Default Firmware)."),
    ("SW", "MATCHDAY does not send SW."),
    ("FRX", "MATCHDAY does not send FRX."),
    ("FDB", "MATCHDAY does not send FDB."),
    ("off", "MATCHDAY does not send off."),
    ("RESET", "MATCHDAY sends RESET only to start a firmware update."),
    ("bootloader commands 1, 3, 4, 5, 6", "MATCHDAY uses these only while flashing an official MATCH package."),
    ("MATCH U", "MATCHDAY rejects MATCH U prefixes 1801 and 1811."),
    ("MATCH revision 3 flash", "MATCHDAY can check MATCH revision 3 and does not flash it. Identity reads still use VER and FULLINFO."),
)


def model_range_khz(model: str) -> tuple[int, int]:
    lowered = model.lower()
    for name, low, high in MODELS:
        if name.lower() == lowered or name.lower() in lowered:
            return low, high
    return DEFAULT_MIN_KHZ, DEFAULT_MAX_KHZ


def model_from_banner(version_text: str, info_text: str = "") -> str | None:
    blob = f"{version_text}\n{info_text}"
    match = MATCH_VER.search(version_text.strip().splitlines()[0] if version_text.strip() else "")
    if match:
        prefix = match.group(1)[:4]
        if prefix in MATCH_U_PREFIXES or "match u" in blob.lower():
            return "MATCH U"
        if prefix in MATCH_PREFIXES or re.search(r"(?im)^NAME[\t ]+Match\s*$", info_text):
            return "Match"
    name_line = re.search(r"(?im)^NAME[\t ]+([^\r\n]+)$", info_text)
    if name_line:
        named = name_line.group(1).strip()
        for model, _low, _high in MODELS:
            if named.lower() == model.lower() or model.lower() in named.lower():
                return model
        if named.lower() == "match":
            return "Match"
    for model, _low, _high in MODELS:
        if re.search(rf"\b{re.escape(model)}\b", blob, re.IGNORECASE):
            return model
    return None


def classify_rigexpert(version_text: str, info_text: str, selected: str) -> dict[str, Any] | None:
    model = model_from_banner(version_text, info_text)
    if model is None:
        return None
    first = version_text.strip().splitlines()[0] if version_text.strip() else version_text.strip()
    match_ver = MATCH_VER.search(first)
    firmware = match_ver.group(2) if match_ver else first
    is_match = model == "Match"
    if selected == PROFILE_MATCHDAY:
        if not is_match:
            return {
                "profile": PROFILE_RIGEXPERT,
                "model": model,
                "kind": "com-or-hid",
                "firmware": firmware,
                "family": "rigexpert",
            }
        prefix = match_ver.group(1)[:4] if match_ver else ""
        return {
            "profile": PROFILE_MATCHDAY,
            "model": "Match",
            "kind": f"match-rev-{'3' if prefix == '1810' else '1'}",
            "firmware": firmware,
            "family": "matchday",
        }
    return {
        "profile": PROFILE_RIGEXPERT,
        "model": model,
        "kind": "match" if is_match else "analyzer",
        "firmware": firmware,
        "family": "rigexpert",
    }


def looks_like_rigexpert(version_text: str, info_text: str = "") -> bool:
    return model_from_banner(version_text, info_text) is not None


def hz_token(hz: float) -> str:
    """FQ and SW take the hertz values AntScope2 passes into startMeasure."""
    rounded = int(round(hz))
    return str(rounded)


def parse_rx_rows(text: str) -> list[tuple[float, float, float]]:
    rows: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.upper() in {"OK", "ERROR"}:
            continue
        parts = [part.strip() for part in stripped.split(",")]
        if len(parts) < 3:
            continue
        try:
            rows.append((float(parts[0]), float(parts[1]), float(parts[2])))
        except ValueError:
            continue
    return rows


def swr_from_rx(resistance: float, reactance: float, z0: float = 50.0) -> float:
    import math

    denom = (resistance + z0) ** 2 + reactance**2
    if denom <= 0:
        return 99.0
    rho = math.hypot(resistance - z0, reactance) / math.sqrt(denom)
    if rho >= 0.999:
        return 99.0
    return (1.0 + rho) / (1.0 - rho)


def read_allowed(command: str, profile: str, transport: str = "com") -> bool:
    text = command.strip()
    upper = text.upper()
    if profile == PROFILE_MATCHDAY:
        return upper in {"VER", "FULLINFO"}
    if profile != PROFILE_RIGEXPERT:
        return False
    if upper == "VER":
        return True
    if upper == "FULLINFO":
        return transport == "hid"
    if re.fullmatch(r"FRX\d+", text, re.IGNORECASE):
        return True
    if re.fullmatch(r"FDB\d+", text, re.IGNORECASE):
        return True
    if text.lower() == "screenshot":
        return True
    return False


def write_allowed(command: str, profile: str) -> bool:
    if profile != PROFILE_RIGEXPERT:
        return False
    text = command.strip()
    if text.lower() == "off":
        return True
    if re.fullmatch(r"FQ\d+", text, re.IGNORECASE):
        return True
    if re.fullmatch(r"SW\d+", text, re.IGNORECASE):
        return True
    return False


def default_commands() -> list[dict[str, str]]:
    return [
        _entry("VER", "identify", "read", "Firmware identity. Serial COM sends VER. HID also sends FULLINFO."),
        _entry("FULLINFO", "read_device_info", "read", "HID hardware info, including NAME. MATCHDAY and AntScope2 HID both send it."),
        _entry("FRX{points}", "read_trace", "read", "Start an R/X measurement and read frequency, R, and X. Reply frequencies are MHz."),
        _entry("FDB{points}", "read_trace", "read", "Start an S21 measurement. read_trace which=1 uses FDB. Reply frequencies are MHz."),
        _entry(
            "screenshot",
            "capture_screenshot",
            "read",
            "HID screenshot when AntScope2 can build an image. Serial screenshot only for AA-230 ZOOM and AA-55 ZOOM.",
        ),
        _entry("FQ{center_Hz}", "set_sweep", "write", "Set the measurement center frequency in Hz."),
        _entry("SW{span_Hz}", "set_sweep", "write", "Set the measurement span in Hz."),
        _entry("off", "pause_sweep", "write", "Stop the measurement."),
    ]


def matchday_commands() -> list[dict[str, str]]:
    return [
        _entry("VER", "identify", "read", "MATCH identity: serial, version, and license profile."),
        _entry("FULLINFO", "read_device_info", "read", "MATCH FULLINFO. NAME must be Match."),
    ]


def _entry(command: str, tool: str, kind: str, description: str) -> dict[str, str]:
    return {
        "command": command,
        "tool": tool,
        "kind": kind,
        "description": description,
    }


def catalog_note(profile_id: str) -> str:
    if profile_id == PROFILE_MATCHDAY:
        return (
            "MATCHDAY documents MATCH HID identity with VER and FULLINFO. "
            "Measurement commands are not in that updater, so they are not sent here."
        )
    return (
        "RigExpert Default Firmware uses the AntScope2 COM and HID text commands: "
        "VER, FULLINFO on HID, FQ, SW, FRX, FDB, and off. "
        "Experimental: serial AA-55 firmware above 125 uses the AntScope2 packed "
        "14-character R/X lines. That packed path is labeled experimental and still needs a real AA-55. "
        "MATCHDAY does not use it."
    )
