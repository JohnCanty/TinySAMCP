"""Confirmed NanoVNA text-console writes and the no-argument reads beside them.

Each write is taken from the firmware command table and handler under the
default compile flags. A command the selected firmware does not register is
left out. Binary replies, interactive touch commands, and the NanoRFE V2
register protocol are not included.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from tinysamcp.profiles import (
    PROFILE_DIPSTICK,
    PROFILE_FACTORY,
    PROFILE_NANOVNAPE,
)

_UINT = re.compile(r"^\d+$")
_INT = re.compile(r"^-?\d+$")
_FLOAT = re.compile(r"^-?\d+(\.\d+)?$")
_HEX = re.compile(r"^(0x)?[0-9a-fA-F]+$")
_TOKEN = re.compile(r"^[A-Za-z0-9._-]+$")
_FILENAME = re.compile(r"^[A-Za-z0-9._/-]+$")

FACTORY_SWEEP_TOKENS = ("start", "stop", "center", "span", "cw")
DISLORD_SWEEP_TOKENS = ("start", "stop", "center", "span", "cw", "step", "var")
FACTORY_TRACE_TYPES = (
    "logmag", "phase", "delay", "smith", "polar", "linear", "swr",
    "real", "imag", "r", "x", "q", "off",
)
DISLORD_TRACE_TYPES = (
    "logmag", "phase", "delay", "smith", "polar", "linear", "swr",
    "real", "imag", "r", "x", "z", "zp", "g", "b", "y", "rp", "xp",
    "cs", "ls", "cp", "lp", "q", "rser", "xser", "zser", "rsh", "xsh",
    "zsh", "q21",
)
DISLORD_SMITH = (
    "lin", "log", "ri", "rx", "rlc", "gb", "glc", "rpxp", "rplc",
    "rxsh", "rlcsh", "rxser", "rlcser",
)
TRANSFORM_TOKENS = (
    "on", "off", "impulse", "step", "bandpass", "minimum", "normal", "maximum",
)
FACTORY_CAL = ("load", "open", "short", "thru", "isoln", "done", "on", "off", "reset", "in")
DISLORD_CAL = ("load", "open", "short", "thru", "isoln", "done", "on", "off", "reset")
TIME_FIELDS = ("y", "m", "d", "h", "min", "sec", "ppm")


@dataclass(frozen=True)
class Console:
    profile: str
    family: str
    board: str | None = None


def board_from_banner(info_text: str, kind: str = "") -> str | None:
    """H or H4 from the info banner, or None when the banner does not say."""
    blob = f"{info_text}\n{kind}".lower()
    if "lite" in blob or kind == "dipstick-lite":
        return "h"
    if "h 4" in blob or "h4" in blob or "nanovna-h4" in blob:
        return "h4"
    if "nanovna-h" in blob:
        return "h"
    return None


def console_for(profile: str, family: str, board: str | None = None) -> Console:
    return Console(profile=profile, family=family, board=board)


def point_limit(console: Console) -> int:
    if console.family == "factory":
        return 101
    if console.board is None:
        return 101
    if console.profile == PROFILE_DIPSTICK:
        return 201 if console.board == "h4" else 101
    return 401 if console.board == "h4" else 101


def save_limit(console: Console) -> int:
    """Highest calibration slot id that this console may use."""
    if console.family == "factory":
        return 4
    if console.board == "h4":
        return 6
    return 4


def marker_limit(console: Console) -> int:
    return 4 if console.family == "factory" else 8


def _has_sd(console: Console) -> bool:
    if console.family == "factory":
        return False
    if console.profile == PROFILE_NANOVNAPE and console.board != "h4":
        return False
    return True


def _has_smooth(console: Console) -> bool:
    if console.family != "dislord":
        return False
    if console.profile == PROFILE_DIPSTICK:
        return console.board == "h"
    if console.profile == PROFILE_NANOVNAPE:
        return console.board == "h4"
    return True


def _has_serial(console: Console) -> bool:
    return _has_smooth(console) if console.profile in {PROFILE_DIPSTICK, PROFILE_NANOVNAPE} else console.family == "dislord"


def _has_measure(console: Console) -> bool:
    if console.family != "dislord":
        return False
    if console.profile == PROFILE_NANOVNAPE and console.board != "h4":
        return False
    return True


def _has_msg(console: Console) -> bool:
    return _has_sd(console)


def config_keys(console: Console) -> tuple[str, ...]:
    if console.family != "dislord":
        return ()
    keys = ["auto"]
    if _has_smooth(console):
        keys.append("avg")
    if _has_serial(console):
        keys.append("connection")
    keys.extend(["mode", "grid", "dot"])
    backup = True
    flip = True
    separator = True
    tiff = False
    if console.profile == PROFILE_DIPSTICK:
        backup = console.board == "h"
        tiff = console.board == "h"
    elif console.profile == PROFILE_NANOVNAPE:
        if console.board == "h":
            flip = False
        tiff = console.board == "h4"
        if console.board is None:
            tiff = False
            flip = False
    else:
        tiff = console.board != "h" or console.board is None
        if console.board is None:
            tiff = True
    if console.board is None and console.profile == PROFILE_DIPSTICK:
        backup = False
        tiff = False
    if backup:
        keys.append("bk")
    if flip:
        keys.append("flip")
    if separator:
        keys.append("separator")
    if tiff:
        keys.append("tif")
    return tuple(keys)


def measure_modes(console: Console) -> tuple[str, ...]:
    if not _has_measure(console):
        return ()
    if console.profile == PROFILE_DIPSTICK and console.board != "h":
        return ("none", "lc", "cable")
    return ("none", "lc", "lcshunt", "lcseries", "xtal", "filter", "cable", "resonance")


# Existing write tools stay. New rows use the firmware command name.
_WRITE_SPECS: tuple[dict[str, str], ...] = (
    {"name": "reset", "label": "Reset", "description": "Reset the analyzer. Optional argument dfu enters the bootloader."},
    {"name": "freq", "label": "Set frequency", "description": "Pause the sweep and set one frequency in Hz."},
    {"name": "offset", "label": "Set offset", "description": "Set the frequency offset in Hz."},
    {"name": "dac", "label": "Set DAC", "description": "Set the DAC value from 0 to 4095."},
    {"name": "saveconfig", "label": "Save config", "description": "Save the current configuration."},
    {"name": "clearconfig", "label": "Clear config", "description": "Clear config and calibration data. Requires the key 1234."},
    {"name": "bandwidth", "label": "Set bandwidth", "description": "Set the measurement bandwidth."},
    {"name": "port", "label": "Set port", "description": "Select codec port 0 or 1."},
    {"name": "gain", "label": "Set gain", "description": "Set left gain and optional right gain."},
    {"name": "power", "label": "Set power", "description": "Set output drive strength."},
    {"name": "sample", "label": "Set sample mode", "description": "Set the sample function to gamma, ampl, or ref."},
    {"name": "scan", "label": "Scan", "description": "Run one scan. Reads do not use this command."},
    {"name": "cal", "label": "Calibrate", "description": "Run a calibration step."},
    {"name": "save", "label": "Save calibration", "description": "Save calibration to a slot."},
    {"name": "recall", "label": "Recall calibration", "description": "Recall calibration from a slot."},
    {"name": "trace", "label": "Set trace", "description": "Change a trace type, scale, reference, or turn traces off."},
    {"name": "edelay", "label": "Set electrical delay", "description": "Set electrical delay."},
    {"name": "vbat_offset", "label": "Set battery offset", "description": "Set the battery voltage correction."},
    {"name": "transform", "label": "Set transform", "description": "Set time-domain transform options."},
    {"name": "threshold", "label": "Set threshold", "description": "Set the harmonic-mode frequency threshold."},
    {"name": "color", "label": "Set color", "description": "Set one palette or trace color."},
    {"name": "time", "label": "Set time", "description": "Set the clock."},
    {"name": "sd_delete", "label": "Delete SD file", "description": "Delete one file on the SD card."},
    {"name": "dump", "label": "Dump samples", "description": "Capture samples and choose which codec input is dumped."},
    {"name": "s21offset", "label": "Set S21 offset", "description": "Set the S21 offset in dB."},
    {"name": "measure", "label": "Set measure mode", "description": "Select a measurement mode."},
    {"name": "refresh", "label": "Set refresh", "description": "Turn remote screen refresh on or off. Connect still sends refresh off."},
    {"name": "touch", "label": "Touch", "description": "Send a remote touch press."},
    {"name": "release", "label": "Release", "description": "Send a remote touch release."},
    {"name": "tcxo", "label": "Set TCXO", "description": "Set the TCXO frequency in Hz."},
    {"name": "smooth", "label": "Set smooth", "description": "Set sweep smoothing from 0 to 8."},
    {"name": "config", "label": "Set config flag", "description": "Set one configuration flag to 0 or 1."},
    {"name": "usart_cfg", "label": "Set serial baud", "description": "Set the auxiliary serial baud rate."},
    {"name": "msg", "label": "Show message", "description": "Show a message box for a delay."},
)

NANOVNA_WRITE_NAMES = tuple(item["name"] for item in _WRITE_SPECS)
EXISTING_NANOVNA_WRITES = ("set_sweep", "set_marker", "pause_sweep", "resume_sweep")


def write_registered(console: Console, name: str) -> bool:
    if console.family == "factory":
        return name in {
            "reset", "freq", "offset", "dac", "saveconfig", "clearconfig",
            "bandwidth", "port", "gain", "power", "sample", "scan", "cal",
            "save", "recall", "trace", "edelay", "vbat_offset", "transform",
            "threshold", "color",
        }
    if console.family != "dislord":
        return False
    common = {
        "reset", "freq", "offset", "saveconfig", "clearconfig", "bandwidth",
        "power", "scan", "cal", "save", "recall", "trace", "edelay",
        "vbat_offset", "transform", "threshold", "color", "time", "dump",
        "s21offset", "refresh", "touch", "release", "tcxo", "config",
    }
    if name in common:
        return True
    if name == "sd_delete":
        return _has_sd(console)
    if name == "msg":
        return _has_msg(console)
    if name == "measure":
        return _has_measure(console)
    if name == "smooth":
        return _has_smooth(console)
    if name == "usart_cfg":
        return _has_serial(console)
    return False


def nanovna_write_tools(console: Console) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in _WRITE_SPECS:
        if write_registered(console, item["name"]):
            rows.append(dict(item))
    return rows


def write_usage(console: Console, name: str) -> str:
    usages = {
        "reset": "reset [dfu]",
        "freq": "freq {Hz}",
        "offset": "offset {Hz}",
        "dac": "dac {0-4095}",
        "saveconfig": "saveconfig",
        "clearconfig": "clearconfig 1234",
        "bandwidth": (
            "bandwidth {1000|300|100|30|10}"
            if console.family == "factory"
            else "bandwidth {index} or bandwidth {freq} {extra}"
        ),
        "port": "port {0|1}",
        "gain": "gain {lgain} [rgain]",
        "power": "power {0-3|-1}" if console.family == "factory" else "power {0-3|255}",
        "sample": "sample {gamma|ampl|ref}",
        "scan": "scan {start} {stop} [points] [outmask]",
        "cal": "cal " + "|".join(FACTORY_CAL if console.family == "factory" else DISLORD_CAL),
        "save": f"save 0..{save_limit(console)}",
        "recall": f"recall 0..{save_limit(console)}",
        "trace": "trace write forms",
        "edelay": "edelay {value}",
        "vbat_offset": "vbat_offset {value}",
        "transform": "transform " + "|".join(TRANSFORM_TOKENS),
        "threshold": "threshold {Hz}",
        "color": "color {id} {rgb24}",
        "time": "time {y|m|d|h|min|sec|ppm} {value} or time b {date} {time}",
        "sd_delete": "sd_delete {filename}",
        "dump": "dump {selection}",
        "s21offset": "s21offset {dB}",
        "measure": "measure " + "|".join(measure_modes(console)),
        "refresh": "refresh on|off",
        "touch": "touch {x} {y}",
        "release": "release [x y]",
        "tcxo": "tcxo {Hz}",
        "smooth": "smooth {0-8}",
        "config": "config {" + "|".join(config_keys(console)) + "} {0|1}",
        "usart_cfg": "usart_cfg {baud}",
        "msg": "msg {delay} [text] [header]",
    }
    return usages.get(name, name)


def build_write(console: Console, name: str, arguments: str) -> str:
    if not write_registered(console, name):
        raise ValueError(f"{name} is not a confirmed write on this firmware.")
    parts = arguments.strip().split()
    builder = _BUILDERS[name]
    built = builder(console, parts)
    return built


def write_allowed(command: str, console: Console) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name in {"pause", "resume"}:
        return len(parts) == 1
    if name == "sweep":
        return _sweep_write(console, parts[1:])
    if name == "marker":
        return _marker_write(console, parts[1:])
    if name not in NANOVNA_WRITE_NAMES or not write_registered(console, name):
        return False
    try:
        built = build_write(console, name, " ".join(parts[1:]))
    except ValueError:
        return False
    return built == " ".join(parts)


def read_allowed(command: str, console: Console) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name in {"version", "info", "help", "frequencies", "sweep", "vbat"}:
        return len(parts) == 1
    if name == "data":
        return len(parts) == 2 and parts[1] in {"0", "1"}
    if name == "marker":
        return len(parts) == 1
    if name == "trace":
        if len(parts) == 1:
            return True
        return len(parts) == 2 and parts[1].isdigit() and 0 <= int(parts[1]) <= 3
    if console.family == "factory":
        if name == "stat":
            return len(parts) == 1
        if name == "cal":
            return len(parts) == 1 or (len(parts) == 2 and parts[1] == "data")
        if name in {"dac", "threshold", "vbat_offset", "edelay", "color"}:
            return len(parts) == 1
        return False
    if console.family != "dislord":
        return False
    if name in {
        "cal", "edelay", "s21offset", "threshold", "vbat_offset", "bandwidth",
        "power", "offset", "tcxo", "time", "color", "dump",
    }:
        return len(parts) == 1
    if name == "smooth":
        return _has_smooth(console) and len(parts) == 1
    if name == "usart_cfg":
        return _has_serial(console) and len(parts) == 1
    if name == "sd_list":
        if not _has_sd(console):
            return False
        return len(parts) == 1 or (len(parts) == 2 and bool(_TOKEN.match(parts[1]) or parts[1] in {"*.*", "*"}))
    return False


def command_entries(console: Console) -> list[dict[str, str]]:
    """Extra read and write rows for the page command list."""
    rows: list[dict[str, str]] = []
    if console.family == "factory":
        rows.append(_entry("stat", "read", "Sample statistics. Read."))
        for command, text in (
            ("dac", "Current DAC value. Read."),
            ("threshold", "Current harmonic threshold. Read."),
            ("vbat_offset", "Current battery offset. Read."),
            ("edelay", "Current electrical delay. Read."),
            ("cal", "Calibration status. Read."),
            ("cal data", "Calibration data for the first point. Read."),
            ("color", "Current colors. Read."),
        ):
            rows.append(_entry(command, "read", text))
    else:
        for command, text in (
            ("cal", "Calibration status. Read."),
            ("edelay", "Current electrical delay. Read."),
            ("s21offset", "Current S21 offset. Read."),
            ("threshold", "Current harmonic threshold. Read."),
            ("vbat_offset", "Current battery offset. Read."),
            ("bandwidth", "Current bandwidth. Read."),
            ("power", "Current power. Read."),
            ("offset", "Current frequency offset. Read."),
            ("tcxo", "Current TCXO frequency. Read."),
            ("time", "Current clock. Read."),
            ("color", "Current palette. Read."),
            ("dump", "Sample dump. Read."),
        ):
            rows.append(_entry(command, "read", text))
        if _has_smooth(console):
            rows.append(_entry("smooth", "read", "Current smoothing. Read."))
        if _has_serial(console):
            rows.append(_entry("usart_cfg", "read", "Current auxiliary serial baud. Read."))
        if _has_sd(console):
            rows.append(_entry("sd_list", "read", "List SD card files. Read."))
    for item in nanovna_write_tools(console):
        rows.append(
            _entry(
                write_usage(console, item["name"]),
                "write",
                item["description"] + f" Needs the {item['name']} permission.",
                item["name"],
            )
        )
    return rows


def _entry(command: str, kind: str, description: str, tool: str | None = None) -> dict[str, str]:
    return {
        "command": command,
        "tool": tool or command.split()[0],
        "kind": kind,
        "description": description,
    }


def _require(parts: list[str], count: int | set[int], usage: str) -> None:
    allowed = count if isinstance(count, set) else {count}
    if len(parts) not in allowed:
        raise ValueError(usage)


def _uint(token: str) -> int:
    if not _UINT.match(token):
        raise ValueError(f"Expected an unsigned integer, got {token}.")
    return int(token)


def _int(token: str) -> int:
    if not _INT.match(token):
        raise ValueError(f"Expected an integer, got {token}.")
    return int(token)


def _float(token: str) -> float:
    if not _FLOAT.match(token):
        raise ValueError(f"Expected a number, got {token}.")
    return float(token)


def _hz_range(start: str, stop: str) -> None:
    start_hz = _uint(start)
    stop_hz = _uint(stop)
    if start_hz == 0 or stop_hz == 0 or start_hz > stop_hz:
        raise ValueError("Scan start and stop must be non-zero, and start must not exceed stop.")


def _build_reset(console: Console, parts: list[str]) -> str:
    _require(parts, {0, 1}, "reset accepts no arguments, or dfu.")
    if not parts:
        return "reset"
    if parts[0] != "dfu":
        raise ValueError("reset accepts no arguments, or dfu.")
    return "reset dfu"


def _build_freq(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "freq needs one frequency in Hz.")
    _uint(parts[0])
    return f"freq {parts[0]}"


def _build_offset(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "offset needs one frequency offset in Hz.")
    _int(parts[0])
    return f"offset {parts[0]}"


def _build_dac(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "dac needs one value from 0 to 4095.")
    value = _uint(parts[0])
    if value > 4095:
        raise ValueError("dac value must be from 0 to 4095.")
    return f"dac {value}"


def _build_saveconfig(console: Console, parts: list[str]) -> str:
    _require(parts, 0, "saveconfig takes no arguments.")
    return "saveconfig"


def _build_clearconfig(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "clearconfig needs the protection key 1234.")
    if parts[0] != "1234":
        raise ValueError("clearconfig needs the protection key 1234.")
    return "clearconfig 1234"


def _build_bandwidth(console: Console, parts: list[str]) -> str:
    if console.family == "factory":
        _require(parts, 1, "bandwidth needs 1000, 300, 100, 30, or 10.")
        if parts[0] not in {"1000", "300", "100", "30", "10"}:
            raise ValueError("bandwidth needs 1000, 300, 100, 30, or 10.")
        return f"bandwidth {parts[0]}"
    _require(parts, {1, 2}, "bandwidth needs one value, or a frequency and a second value.")
    for token in parts:
        _uint(token)
    return "bandwidth " + " ".join(parts)


def _build_port(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "port needs 0 or 1.")
    if parts[0] not in {"0", "1"}:
        raise ValueError("port needs 0 or 1.")
    return f"port {parts[0]}"


def _build_gain(console: Console, parts: list[str]) -> str:
    _require(parts, {1, 2}, "gain needs one or two values from 0 to 95.")
    values = [_uint(token) for token in parts]
    if any(value > 95 for value in values):
        raise ValueError("gain values must be from 0 to 95.")
    return "gain " + " ".join(str(value) for value in values)


def _build_power(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "power needs one drive value.")
    if console.family == "factory":
        if parts[0] not in {"0", "1", "2", "3", "-1"}:
            raise ValueError("power needs 0, 1, 2, 3, or -1.")
    elif parts[0] not in {"0", "1", "2", "3", "255"}:
        raise ValueError("power needs 0, 1, 2, 3, or 255.")
    return f"power {parts[0]}"


def _build_sample(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "sample needs gamma, ampl, or ref.")
    if parts[0] not in {"gamma", "ampl", "ref"}:
        raise ValueError("sample needs gamma, ampl, or ref.")
    return f"sample {parts[0]}"


def _build_scan(console: Console, parts: list[str]) -> str:
    _require(parts, {2, 3, 4}, "scan needs start and stop, with optional points and outmask.")
    _hz_range(parts[0], parts[1])
    if len(parts) >= 3:
        points = _uint(parts[2])
        if points < 1 or points > point_limit(console):
            raise ValueError(f"scan points must be from 1 to {point_limit(console)}.")
    if len(parts) == 4:
        mask = _uint(parts[3])
        if console.family == "factory":
            if mask > 7:
                raise ValueError("Factory scan outmask uses bits 1, 2, and 4.")
        elif mask & 0x80:
            raise ValueError("A binary scan reply is not used. Leave the binary outmask bit clear.")
        elif mask > 0xFF:
            raise ValueError("scan outmask must fit in one byte.")
    return "scan " + " ".join(parts)


def _build_cal(console: Console, parts: list[str]) -> str:
    allowed = FACTORY_CAL if console.family == "factory" else DISLORD_CAL
    if not parts or parts[0] not in allowed:
        raise ValueError("cal write needs " + ", ".join(allowed) + ".")
    if parts[0] == "in":
        if console.family != "factory":
            raise ValueError("cal in is a factory firmware form.")
        if len(parts) == 1:
            return "cal in"
        if len(parts) == 2:
            slot = _int(parts[1])
            if slot < 0 or slot > save_limit(console):
                raise ValueError(f"cal in slot must be from 0 to {save_limit(console)}.")
            return f"cal in {slot}"
        raise ValueError("cal in accepts an optional slot.")
    _require(parts, 1, "cal write needs one step.")
    return f"cal {parts[0]}"


def _build_save(console: Console, parts: list[str]) -> str:
    return _slot_command("save", console, parts)


def _build_recall(console: Console, parts: list[str]) -> str:
    return _slot_command("recall", console, parts)


def _slot_command(name: str, console: Console, parts: list[str]) -> str:
    _require(parts, 1, f"{name} needs one slot id.")
    slot = _uint(parts[0])
    if slot > save_limit(console):
        raise ValueError(f"{name} slot must be from 0 to {save_limit(console)}.")
    return f"{name} {slot}"


def _build_trace(console: Console, parts: list[str]) -> str:
    if len(parts) >= 2 and parts[0] == "all" and parts[1] == "off" and len(parts) == 2:
        return "trace all off"
    if not parts or not parts[0].isdigit() or int(parts[0]) > 3:
        raise ValueError("trace write needs a trace id from 0 to 3, or all off.")
    trace_id = parts[0]
    if len(parts) == 1:
        raise ValueError("trace with only an id is a read.")
    types = FACTORY_TRACE_TYPES if console.family == "factory" else DISLORD_TRACE_TYPES
    if parts[1] in types:
        if len(parts) == 2:
            return f"trace {trace_id} {parts[1]}"
        if len(parts) == 3 and parts[2] in {"0", "1"}:
            return f"trace {trace_id} {parts[1]} {parts[2]}"
        raise ValueError("trace type accepts an optional channel 0 or 1.")
    if console.family == "dislord" and parts[1] in DISLORD_SMITH and len(parts) == 2:
        return f"trace {trace_id} {parts[1]}"
    if parts[1] in {"scale", "refpos"} and len(parts) == 3:
        _float(parts[2])
        return f"trace {trace_id} {parts[1]} {parts[2]}"
    if console.family == "dislord" and parts[1] == "off" and len(parts) == 2:
        return f"trace {trace_id} off"
    raise ValueError("That trace write form is not confirmed for this firmware.")


def _build_edelay(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "edelay write needs one value.")
    if parts[0] in {"s11", "s21"}:
        raise ValueError(
            "edelay s11 or s21 with a value is not sent. The firmware parses the channel token as the value."
        )
    _float(parts[0])
    return f"edelay {parts[0]}"


def _build_vbat_offset(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "vbat_offset needs one integer.")
    value = _int(parts[0])
    if value < -32768 or value > 32767:
        raise ValueError("vbat_offset must fit in a signed 16-bit value.")
    return f"vbat_offset {value}"


def _build_transform(console: Console, parts: list[str]) -> str:
    if not parts or any(token not in TRANSFORM_TOKENS for token in parts):
        raise ValueError("transform needs one or more of: " + ", ".join(TRANSFORM_TOKENS) + ".")
    if console.family == "factory":
        # Factory firmware returns after the first token.
        return f"transform {parts[0]}"
    return "transform " + " ".join(parts)


def _build_threshold(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "threshold needs one frequency in Hz.")
    _uint(parts[0])
    return f"threshold {parts[0]}"


def _build_color(console: Console, parts: list[str]) -> str:
    _require(parts, 2, "color needs an id and an rgb24 value.")
    color_id = _int(parts[0])
    if console.family == "factory":
        if color_id < -3 or color_id > 3:
            raise ValueError("Factory color id must be from -3 to 3.")
    elif color_id < 0 or color_id > 31:
        raise ValueError("Palette color id must be from 0 to 31.")
    if not _UINT.match(parts[1]) and not (parts[1].lower().startswith("0x") and _HEX.match(parts[1])):
        raise ValueError("color rgb24 must be a decimal or 0x hex value.")
    rgb = int(parts[1], 0) if parts[1].lower().startswith("0x") else int(parts[1])
    if rgb < 0 or rgb > 0xFFFFFF:
        raise ValueError("color rgb24 must be from 0 to 16777215.")
    return f"color {color_id} {parts[1]}"


def _build_time(console: Console, parts: list[str]) -> str:
    if len(parts) == 3 and parts[0] == "b":
        if not _HEX.match(parts[1]) or not _HEX.match(parts[2]):
            raise ValueError("time b needs a date token and a time token.")
        return f"time b {parts[1]} {parts[2]}"
    _require(parts, 2, "time write needs a field and a value.")
    if parts[0] not in TIME_FIELDS:
        raise ValueError("time field must be y, m, d, h, min, sec, or ppm.")
    if parts[0] == "ppm":
        _float(parts[1])
    else:
        value = _uint(parts[1])
        if value > 99:
            raise ValueError("time field values other than ppm must be from 0 to 99.")
    return f"time {parts[0]} {parts[1]}"


def _build_sd_delete(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "sd_delete needs one filename.")
    if not _FILENAME.match(parts[0]):
        raise ValueError("sd_delete filename must be one token.")
    return f"sd_delete {parts[0]}"


def _build_dump(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "dump write needs one selection value.")
    _int(parts[0])
    return f"dump {parts[0]}"


def _build_s21offset(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "s21offset needs one value in dB.")
    _float(parts[0])
    return f"s21offset {parts[0]}"


def _build_measure(console: Console, parts: list[str]) -> str:
    modes = measure_modes(console)
    _require(parts, 1, "measure needs one mode.")
    if parts[0] not in modes:
        raise ValueError("measure mode must be one of: " + ", ".join(modes) + ".")
    return f"measure {parts[0]}"


def _build_refresh(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "refresh needs on or off.")
    if parts[0] not in {"on", "off"}:
        raise ValueError("refresh needs on or off.")
    return f"refresh {parts[0]}"


def _build_touch(console: Console, parts: list[str]) -> str:
    _require(parts, 2, "touch needs x and y.")
    _int(parts[0])
    _int(parts[1])
    return f"touch {parts[0]} {parts[1]}"


def _build_release(console: Console, parts: list[str]) -> str:
    _require(parts, {0, 2}, "release needs no arguments, or x and y.")
    if not parts:
        return "release"
    _int(parts[0])
    _int(parts[1])
    return f"release {parts[0]} {parts[1]}"


def _build_tcxo(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "tcxo needs one frequency in Hz.")
    _uint(parts[0])
    return f"tcxo {parts[0]}"


def _build_smooth(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "smooth needs a value from 0 to 8.")
    value = _uint(parts[0])
    if value > 8:
        raise ValueError("smooth must be from 0 to 8.")
    return f"smooth {value}"


def _build_config(console: Console, parts: list[str]) -> str:
    _require(parts, 2, "config needs a flag and 0 or 1.")
    if parts[0] not in config_keys(console):
        raise ValueError("config flag must be one of: " + ", ".join(config_keys(console)) + ".")
    if parts[1] not in {"0", "1"}:
        raise ValueError("config value must be 0 or 1.")
    return f"config {parts[0]} {parts[1]}"


def _build_usart_cfg(console: Console, parts: list[str]) -> str:
    _require(parts, 1, "usart_cfg needs one baud rate.")
    _uint(parts[0])
    return f"usart_cfg {parts[0]}"


def _build_msg(console: Console, parts: list[str]) -> str:
    _require(parts, {1, 2, 3}, "msg needs a delay and optional text and header tokens.")
    _uint(parts[0])
    for token in parts[1:]:
        if not _TOKEN.match(token):
            raise ValueError("msg text and header must be single tokens.")
    return "msg " + " ".join(parts)


_BUILDERS = {
    "reset": _build_reset,
    "freq": _build_freq,
    "offset": _build_offset,
    "dac": _build_dac,
    "saveconfig": _build_saveconfig,
    "clearconfig": _build_clearconfig,
    "bandwidth": _build_bandwidth,
    "port": _build_port,
    "gain": _build_gain,
    "power": _build_power,
    "sample": _build_sample,
    "scan": _build_scan,
    "cal": _build_cal,
    "save": _build_save,
    "recall": _build_recall,
    "trace": _build_trace,
    "edelay": _build_edelay,
    "vbat_offset": _build_vbat_offset,
    "transform": _build_transform,
    "threshold": _build_threshold,
    "color": _build_color,
    "time": _build_time,
    "sd_delete": _build_sd_delete,
    "dump": _build_dump,
    "s21offset": _build_s21offset,
    "measure": _build_measure,
    "refresh": _build_refresh,
    "touch": _build_touch,
    "release": _build_release,
    "tcxo": _build_tcxo,
    "smooth": _build_smooth,
    "config": _build_config,
    "usart_cfg": _build_usart_cfg,
    "msg": _build_msg,
}


def _sweep_write(console: Console, args: list[str]) -> bool:
    tokens = FACTORY_SWEEP_TOKENS if console.family == "factory" else DISLORD_SWEEP_TOKENS
    if len(args) == 2 and args[0] in tokens and _UINT.match(args[1]):
        return True
    if console.family == "factory":
        return len(args) == 2 and all(_plain_hz(token) for token in args)
    if len(args) not in {2, 3}:
        return False
    if not _plain_hz(args[0]) or not _plain_hz(args[1]):
        return False
    if len(args) == 3:
        return args[2].isdigit() and 1 <= int(args[2]) <= point_limit(console)
    return True


def _marker_write(console: Console, args: list[str]) -> bool:
    if console.family == "factory" and args == ["off"]:
        return True
    if console.family == "dislord" and args in (["on"], ["off"]):
        return True
    if len(args) not in {2, 3}:
        return False
    if not args[0].isdigit() or not 1 <= int(args[0]) <= marker_limit(console):
        return False
    if len(args) == 2 and (args[1] in {"on", "off"} or args[1].isdigit()):
        return True
    return False


def _plain_hz(token: str) -> bool:
    try:
        value = float(token)
    except ValueError:
        return False
    return value >= 0


def left_out() -> list[dict[str, str]]:
    """Commands the source registers but this app does not send, and why."""
    return [
        {"command": "capture", "reason": "The reply is raw screen pixels, not a text console reply."},
        {"command": "scan_bin", "reason": "The reply is binary."},
        {"command": "sd_read", "reason": "The reply is a binary size followed by file bytes."},
        {"command": "touchcal", "reason": "The command waits for a touch on the analyzer screen."},
        {"command": "touchtest", "reason": "The command waits for a touch on the analyzer screen."},
        {"command": "test", "reason": "Factory test is a debug command. The default body does not change a confirmed setting."},
        {"command": "usart", "reason": "The handler returns without acting while connection mode is set."},
        {"command": "dac", "reason": "Not registered on default NanoVNA-D, DipStick, or NanoVNApe builds."},
        {"command": "port, gain, sample, stat", "reason": "Not registered on default NanoVNA-D, DipStick, or NanoVNApe builds."},
        {"command": "dump, time, threads", "reason": "Not registered on default factory firmware."},
        {"command": "gamma", "reason": "Commented out of the factory command table."},
        {"command": "edelay s11|s21 {value}", "reason": "The handler parses the channel token as the delay value."},
        {"command": "i2c, si, lcd, threads, t, i, b", "reason": "Debug commands behind flags that default builds leave off."},
        {"command": "dtlog, dtcal, dtstack", "reason": "DipStick debug commands, registered only in a debug build."},
    ]
