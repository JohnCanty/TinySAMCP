"""Confirmed EasySA text-console commands.

EasySA is alternative firmware for the tinySA Ultra. EasySA Lite is the
tinySA Basic build. Both keep the tinySA USB console (`ch> `). The command
table is in main.c. Handlers live in main.c and sa_cmd.c.

TinySAMCP sends only the measurement commands those handlers still answer
as text. A command that the EasySA build stubs, or that answers in binary,
is left out even when the name is still in the command table.
"""

from __future__ import annotations

from tinysamcp.protocol import (
    FREQ_TOKEN,
    MARKER_ACTIONS,
    NUMBER_TOKEN,
    TRACE_UNITS,
    parse_frequency_hz,
)

# POINTS_COUNT in nanovna.h: 450 on TINYSA4 (EasySA), 290 on TINYSA3 (EasySA Lite).
ULTRA_POINTS = 450
LITE_POINTS = 290
# MARKER_COUNT: 8 on EasySA, 4 on EasySA Lite.
ULTRA_MARKERS = 8
LITE_MARKERS = 4
# cmd_rbw: a < 0.2 is refused on both. Upper bound is 850 on TINYSA4 and 600 on TINYSA3.
RBW_MIN_KHZ = 0.2
ULTRA_RBW_MAX_KHZ = 850.0
LITE_RBW_MAX_KHZ = 600.0

EASYSA_READS = {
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
}


def point_limit(kind: str | None) -> int:
    return LITE_POINTS if kind == "lite" else ULTRA_POINTS


def marker_limit(kind: str | None) -> int:
    return LITE_MARKERS if kind == "lite" else ULTRA_MARKERS


def rbw_max_khz(kind: str | None) -> float:
    return LITE_RBW_MAX_KHZ if kind == "lite" else ULTRA_RBW_MAX_KHZ


def read_allowed(command: str) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name not in EASYSA_READS:
        return False
    if name == "data":
        return len(parts) == 2 and parts[1] in {"0", "1", "2"}
    return len(parts) == 1


def write_allowed(command: str, kind: str | None = None) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name in {"pause", "resume"}:
        return len(parts) == 1
    if name == "sweep":
        if len(parts) not in {3, 4}:
            return False
        if parse_frequency_hz(parts[1]) is None or parse_frequency_hz(parts[2]) is None:
            return False
        if len(parts) == 4:
            return parts[3].isdigit() and 1 <= int(parts[3]) <= point_limit(kind)
        return True
    if name == "rbw":
        if len(parts) != 2:
            return False
        if parts[1].lower() == "auto":
            return True
        token = parts[1]
        if token.lower().endswith("khz"):
            token = token[:-3]
        try:
            khz = float(token)
        except ValueError:
            return False
        return RBW_MIN_KHZ <= khz <= rbw_max_khz(kind)
    if name == "marker":
        if len(parts) != 3 or not parts[1].isdigit():
            return False
        marker_id = int(parts[1])
        if marker_id < 1 or marker_id > marker_limit(kind):
            return False
        action = parts[2]
        if action.lower() in MARKER_ACTIONS:
            return True
        if action.isdigit():
            return True
        return parse_frequency_hz(action) is not None
    if name == "trace":
        if len(parts) == 2 and parts[1] in TRACE_UNITS:
            return True
        if len(parts) == 3 and parts[1] in {"scale", "reflevel"}:
            return parts[2].lower() == "auto" or bool(NUMBER_TOKEN.match(parts[2]))
        return False
    return False


def left_out() -> list[dict[str, str]]:
    """Registered EasySA commands this app does not send, and why."""
    return [
        {
            "command": "measure",
            "reason": "The command stays in the table, but ui_measure prints that measure is not in EasySA.",
        },
        {"command": "scanraw", "reason": "The reply is binary (CMD_BINARY)."},
        {"command": "capture", "reason": "The reply is raw or RLE screen pixels, not a text console reply."},
        {"command": "sd_read", "reason": "The reply is binary file bytes. Registered on the EasySA Ultra build."},
        {"command": "touchcal", "reason": "The command waits for a touch on the analyzer screen."},
        {"command": "touchtest", "reason": "The command waits for a touch on the analyzer screen."},
        {"command": "refresh on|rle", "reason": "Those forms start a remote screen stream. Connect sends only refresh off."},
        {"command": "ui", "reason": "ui off hands the screen to a remote program. Measurement reads do not need it."},
        {"command": "jog", "reason": "EasySA Ultra only. It moves the on-screen jog, not a measurement setting."},
        {"command": "touch, release", "reason": "Remote screen input, not a measurement command."},
        {
            "command": "attenuate, mode, output, level, freq, and other spectrum writes",
            "reason": "The handlers exist, and the existing tinySA tools do not send them. EasySA follows that same tool set.",
        },
        {"command": "single-letter commands", "reason": "Fast debug commands behind __SINGLE_LETTER__."},
        {"command": "selftest, usbdisk, fwupdate", "reason": "They start a self test, USB disk mode, or a firmware install."},
        {"command": "reset, clearconfig, saveconfig", "reason": "They reset the unit or rewrite stored configuration."},
    ]


# Frequency tokens the sweep and marker handlers accept through my_atoui / my_atoi.
_ = FREQ_TOKEN
