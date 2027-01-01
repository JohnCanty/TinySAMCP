"""Device profiles for the tinySA and the listed NanoVNA firmwares.

USB IDs are not enough to tell these radios apart. tinySA and many NanoVNA
units share the STM32 CDC ID 0483:5740. Identification uses the version and
info banners.

Confirmed console facts, from firmware source:

- tinySA / tinySA Ultra (Erik Kaashoek): prompt ``ch> ``, identify with
  ``version``. Reads use ``frequencies``, ``data``, ``sweep``, ``trace``,
  ``rbw``, ``marker``, ``status``, ``vbat``, ``info``, ``help``.
  ``refresh off`` restores the console after other PC apps.
- Factory NanoVNA (ttrftech / edy555): prompt ``ch> ``. ``version`` is only
  the version string. ``info`` starts with board name ``NanoVNA`` and the
  edy555 / ttrftech copyright. Reads: ``frequencies``, ``data 0`` (S11),
  ``data 1`` (S21), ``sweep`` with no arguments, ``trace``, ``marker``,
  ``vbat``, ``help``. There is no ``refresh``, ``rbw``, or ``status``.
  ``sweep`` writes start and stop only. ``scan`` is a write that starts its
  own sweep, so reads do not use it.
- Stock NanoVNA-D (DiSlord), accepted under Factory Firmware when the info
  banner has no custom edition line: same prompt. ``info`` includes DiSlord
  and NanoVNA-D. ``refresh`` exists. ``sweep`` writes start, stop, and points.
- DipStick / DipStick Lite (HamRadioDude, based on NanoVNA-D): ``info``
  includes ``Dude Tested`` and ``DipStick``. Lite is the 2.8 inch NanoVNA-H
  build. PC link must be USB. One ``scan`` over USB has frozen on-screen
  readings on some Lite builds, so reads use ``frequencies`` and ``data``.
- NanoVNApe (TheSmokinApe / Coffee and Ham Radios, based on NanoVNA-D):
  ``version`` stays the NanoVNA-D number. ``info`` adds
  ``NanoVNApe V… by TheSmokinApe``. Reads match NanoVNA-D:
  ``frequencies``, ``data 0``, ``data 1``.
- EasySA (OE4JHW / AlpineRadioWaves, tinySA firmware with new screens):
  ``version`` is ``EasySA4_…`` on the tinySA Ultra and ``EasySA-Lite_…``
  on the tinySA Basic. ``info`` still names the tinySA board and the
  tinySA source URL, so EasySA is identified before the stock tinySA
  check. The measuring console is the tinySA console. ``measure`` stays
  registered and prints that measure is not in EasySA.
"""

from __future__ import annotations

from typing import Any

PROFILE_TINYSA = "tinysa"
PROFILE_EASYSA = "easysa"
PROFILE_FACTORY = "nanovna-factory"
PROFILE_DIPSTICK = "nanovna-dipstick"
PROFILE_NANOVNAPE = "nanovna-nanovnape"
PROFILE_RIGEXPERT = "rigexpert-default"
PROFILE_MATCHDAY = "rigexpert-matchday"

DEFAULT_PROFILE = PROFILE_TINYSA

PROFILES: tuple[dict[str, str], ...] = (
    {"id": PROFILE_TINYSA, "label": "tinySA / tinySA Ultra"},
    {"id": PROFILE_EASYSA, "label": "tinySA (EasySA)"},
    {"id": PROFILE_FACTORY, "label": "NanoVNA (Factory Firmware)"},
    {"id": PROFILE_DIPSTICK, "label": "NanoVNA (DipStick / DipStick Lite)"},
    {"id": PROFILE_NANOVNAPE, "label": "NanoVNA (NanoVNApe)"},
    {"id": PROFILE_RIGEXPERT, "label": "RigExpert (Default Firmware)"},
    {"id": PROFILE_MATCHDAY, "label": "RigExpert (MATCHDAY Firmware)"},
)

# tinySA-style spectrum consoles. EasySA keeps that console.
SPECTRUM_PROFILES = {PROFILE_TINYSA, PROFILE_EASYSA}

PROFILE_IDS = tuple(item["id"] for item in PROFILES)
PROFILE_LABELS = {item["id"]: item["label"] for item in PROFILES}

NANOVNA_PROFILES = {PROFILE_FACTORY, PROFILE_DIPSTICK, PROFILE_NANOVNAPE}
RIGEXPERT_PROFILES = {PROFILE_RIGEXPERT, PROFILE_MATCHDAY}

# Reads confirmed on every listed NanoVNA firmware.
NANOVNA_READ_COMMANDS = {
    "version",
    "info",
    "help",
    "frequencies",
    "data",
    "sweep",
    "trace",
    "marker",
    "vbat",
}


def profile_label(profile_id: str) -> str:
    return PROFILE_LABELS.get(profile_id, profile_id)


def profile_choices() -> list[dict[str, str]]:
    return [dict(item) for item in PROFILES]


def require_profile(profile_id: str) -> str:
    if profile_id not in PROFILE_LABELS:
        raise ValueError(
            "Device must be one of: " + ", ".join(PROFILE_LABELS.values()) + "."
        )
    return profile_id


def classify_banner(version_text: str, info_text: str = "") -> dict[str, str] | None:
    """Name the listed device from version and info text, or None if unclear."""
    blob = f"{version_text}\n{info_text}".lower()
    first = version_text.strip().splitlines()[0] if version_text.strip() else ""
    firmware = first or version_text.strip()
    from tinysamcp.rigexpert import classify_rigexpert, looks_like_rigexpert

    if looks_like_rigexpert(version_text, info_text):
        identified = classify_rigexpert(version_text, info_text, PROFILE_RIGEXPERT)
        if identified:
            return identified
    if "nanovnape" in blob:
        return {
            "profile": PROFILE_NANOVNAPE,
            "model": PROFILE_LABELS[PROFILE_NANOVNAPE],
            "kind": "nanovnape",
            "firmware": firmware,
            "family": "dislord",
        }
    if "dipstick" in blob or "dude tested" in blob:
        kind = "dipstick-lite" if "lite" in blob else "dipstick"
        return {
            "profile": PROFILE_DIPSTICK,
            "model": PROFILE_LABELS[PROFILE_DIPSTICK],
            "kind": kind,
            "firmware": firmware,
            "family": "dislord",
        }
    # EasySA info still contains "tinySA" in the board name and source URL.
    if "easysa" in blob:
        lite = "easysa-lite" in blob or "easysa lite" in blob
        return {
            "profile": PROFILE_EASYSA,
            "model": "EasySA Lite" if lite else "EasySA",
            "kind": "lite" if lite else "ultra",
            "firmware": firmware,
            "family": "easysa",
        }
    if "tinysa4" in blob or ("tinysa" in blob and "ultra" in blob):
        return {
            "profile": PROFILE_TINYSA,
            "model": "tinySA Ultra",
            "kind": "ultra",
            "firmware": firmware,
            "family": "tinysa",
        }
    if "tinysa" in blob:
        return {
            "profile": PROFILE_TINYSA,
            "model": "tinySA",
            "kind": "basic",
            "firmware": firmware,
            "family": "tinysa",
        }
    if any(token in blob for token in ("nanovna", "ttrftech", "edy555", "dislord")):
        family = "dislord" if ("dislord" in blob or "nanovna-d" in blob) else "factory"
        return {
            "profile": PROFILE_FACTORY,
            "model": PROFILE_LABELS[PROFILE_FACTORY],
            "kind": family,
            "firmware": firmware,
            "family": family,
        }
    return None


def mismatch_message(selected: str, observed: dict[str, str] | None, version_text: str, info_text: str) -> str:
    selected_label = profile_label(selected)
    if observed:
        answered = observed["model"]
        if observed["profile"] == PROFILE_TINYSA:
            answered = observed["model"]
        return (
            f"Selected {selected_label}, but {answered} answered. "
            "The connection was refused."
        )
    detail = (version_text or info_text or "no banner").strip().splitlines()
    shown = detail[0] if detail else "no banner"
    return (
        f"Selected {selected_label}, but the serial device did not match that firmware. "
        f"It answered: {shown}. The connection was refused."
    )


def nanovna_read_allowed(
    command: str,
    profile: str = PROFILE_FACTORY,
    family: str = "factory",
    board: str | None = None,
) -> bool:
    from tinysamcp.nanovna_writes import console_for, read_allowed

    return read_allowed(command, console_for(profile, family, board))


def nanovna_write_allowed(
    command: str,
    family: str,
    profile: str | None = None,
    board: str | None = None,
) -> bool:
    from tinysamcp.nanovna_writes import console_for, write_allowed

    if profile is None:
        profile = PROFILE_FACTORY if family == "factory" else PROFILE_DIPSTICK
    return write_allowed(command, console_for(profile, family, board))


def unsupported(profile_id: str, tool: str) -> str:
    return (
        f"{profile_label(profile_id)} does not support {tool}. "
        "Nothing was sent to the radio."
    )


def parse_complex_pairs(text: str) -> list[tuple[float, float]]:
    pairs: list[tuple[float, float]] = []
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        try:
            pairs.append((float(parts[0]), float(parts[1])))
        except ValueError:
            continue
    return pairs


def magnitudes_db(pairs: list[tuple[float, float]]) -> list[float]:
    import math

    levels: list[float] = []
    for real, imag in pairs:
        magnitude = math.hypot(real, imag)
        if magnitude <= 0:
            levels.append(-200.0)
        else:
            levels.append(20.0 * math.log10(magnitude))
    return levels


def _plain_hz(token: str) -> bool:
    try:
        value = float(token)
    except ValueError:
        return False
    return value >= 0


def identity_payload(identity: dict[str, Any], port: str | None, version_text: str, info_text: str) -> dict[str, Any]:
    return {
        "port": port,
        "profile": identity["profile"],
        "model": identity["model"],
        "kind": identity["kind"],
        "firmware": identity["firmware"],
        "family": identity.get("family"),
        "packed_serial": bool(identity.get("packed_serial")),
        "experimental": identity.get("experimental") or "",
        "version_text": version_text,
        "info_text": info_text,
    }


# tinySA-only MCP tools. They stay callable so an AI still gets a refusal,
# and they are left off the page list when a NanoVNA firmware is selected.
TINYSA_ONLY_TOOLS = frozenset(
    {"read_rbw", "set_rbw", "read_status", "set_trace_settings"}
)

SESSION_TOOLS: tuple[dict[str, str], ...] = (
    {
        "name": "connection_status",
        "description": "Report connection state, the selected device, serial ports, and which write permissions are on.",
    },
    {
        "name": "list_serial_ports",
        "description": "List serial ports and mark the ones that look like an analyzer.",
    },
    {
        "name": "connect",
        "description": "Open the USB serial port and identify the analyzer. Does not change measurement settings.",
    },
    {
        "name": "disconnect",
        "description": "Close the USB serial connection.",
    },
    {
        "name": "identify",
        "description": "Read the firmware banner and check it against the device selected on the page.",
    },
)


def default_family(profile_id: str) -> str:
    if profile_id == PROFILE_TINYSA:
        return "tinysa"
    if profile_id == PROFILE_EASYSA:
        return "easysa"
    if profile_id == PROFILE_FACTORY:
        return "factory"
    if profile_id == PROFILE_RIGEXPERT:
        return "rigexpert"
    if profile_id == PROFILE_MATCHDAY:
        return "matchday"
    return "dislord"


def command_catalog(
    profile_id: str,
    family: str | None = None,
    board: str | None = None,
) -> dict[str, Any]:
    """Console commands and page tools for one selected firmware.

    Factory Firmware is listed with the factory console until a radio answers.
    A connected stock NanoVNA-D accepted under that selection uses the
    NanoVNA-D family, including ``refresh off`` and ``sweep`` with points.
    """
    profile_id = require_profile(profile_id)
    family = family or default_family(profile_id)
    commands = _commands_for(profile_id, family, board)
    return {
        "profile": profile_id,
        "family": family,
        "board": board,
        "label": profile_label(profile_id),
        "note": _catalog_note(profile_id, family),
        "commands": commands,
        "tools": _tools_for(profile_id, family, commands),
        "write_tools": write_tools_for(profile_id, family, board),
    }


def write_tools_for(
    profile_id: str,
    family: str | None = None,
    board: str | None = None,
) -> list[dict[str, str]]:
    from tinysamcp.nanovna_writes import console_for, nanovna_write_tools
    from tinysamcp.permissions import WRITE_TOOLS

    family = family or default_family(profile_id)
    listed: list[dict[str, str]] = []
    if profile_id == PROFILE_MATCHDAY:
        return listed
    for item in WRITE_TOOLS:
        if profile_id in RIGEXPERT_PROFILES and item["name"] not in {"set_sweep", "pause_sweep"}:
            continue
        if profile_id not in SPECTRUM_PROFILES and item["name"] in TINYSA_ONLY_TOOLS:
            continue
        row = dict(item)
        if profile_id == PROFILE_RIGEXPERT and item["name"] == "set_sweep":
            row["description"] = "Set the RigExpert center and span with FQ and SW."
        elif profile_id == PROFILE_RIGEXPERT and item["name"] == "pause_sweep":
            row["label"] = "Stop measurement"
            row["description"] = "Send off to stop the measurement."
        elif profile_id not in SPECTRUM_PROFILES and item["name"] == "set_sweep":
            if family == "factory":
                row["description"] = "Set sweep start and stop."
            else:
                row["description"] = "Set sweep start, stop, and optional point count."
        if profile_id not in SPECTRUM_PROFILES and item["name"] == "set_marker":
            row["description"] = "Turn a marker on or off, or move it to a point index."
        listed.append(row)
    if profile_id in NANOVNA_PROFILES:
        listed.extend(nanovna_write_tools(console_for(profile_id, family, board)))
    return listed


def _catalog_note(profile_id: str, family: str) -> str:
    if profile_id == PROFILE_MATCHDAY:
        from tinysamcp.rigexpert import catalog_note

        return catalog_note(profile_id)
    if profile_id == PROFILE_RIGEXPERT:
        from tinysamcp.rigexpert import catalog_note

        return catalog_note(profile_id)
    if profile_id == PROFILE_EASYSA:
        return (
            "EasySA and EasySA Lite console commands, checked against the EasySA firmware. "
            "Connect sends refresh off. measure is not offered."
        )
    if profile_id == PROFILE_TINYSA:
        return "tinySA / tinySA Ultra console commands. Connect sends refresh off."
    if profile_id == PROFILE_FACTORY and family == "dislord":
        return (
            "This Factory selection identified stock NanoVNA-D. "
            "The list follows that console, including refresh off and sweep with points."
        )
    if profile_id == PROFILE_FACTORY:
        return (
            "Factory NanoVNA firmware. Console commands are version, info, help, "
            "frequencies, data 0, data 1, sweep, trace, marker, and vbat. "
            "sweep writes start and stop."
        )
    if profile_id == PROFILE_DIPSTICK:
        return (
            "DipStick / DipStick Lite is based on NanoVNA-D. "
            "PC link must be USB. Reads use frequencies and data."
        )
    return (
        "NanoVNApe keeps the NanoVNA-D version number and adds NanoVNApe in info. "
        "Reads use frequencies, data 0, and data 1."
    )


def _commands_for(profile_id: str, family: str, board: str | None = None) -> list[dict[str, str]]:
    if profile_id == PROFILE_MATCHDAY:
        from tinysamcp.rigexpert import matchday_commands

        return matchday_commands()
    if profile_id == PROFILE_RIGEXPERT:
        from tinysamcp.rigexpert import default_commands

        return default_commands()
    if profile_id == PROFILE_EASYSA:
        return _easysa_commands()
    if profile_id == PROFILE_TINYSA:
        return _tinysa_commands()
    return _nanovna_commands(profile_id, family, board)


def _tinysa_commands() -> list[dict[str, str]]:
    return [
        _entry("version", "identify", "read", "Firmware version banner."),
        _entry("info", "read_device_info", "read", "Hardware and firmware info."),
        _entry("help", "list_device_commands", "read", "Firmware help text."),
        _entry("frequencies", "read_frequencies", "read", "Frequencies of the last sweep."),
        _entry("data 0", "read_trace", "read", "Temporary trace levels."),
        _entry("data 1", "read_trace", "read", "Stored trace levels."),
        _entry("data 2", "read_trace", "read", "Live measurement levels."),
        _entry("sweep", "read_sweep", "read", "Current sweep start, stop, and point count."),
        _entry("trace", "read_trace_settings", "read", "Trace unit, scale, and reference level."),
        _entry("rbw", "read_rbw", "read", "Current resolution bandwidth."),
        _entry("status", "read_status", "read", "Whether the sweep is paused or running."),
        _entry("marker", "read_markers", "read", "Marker positions and levels."),
        _entry("vbat", "read_battery", "read", "Battery voltage."),
        _entry(
            "capture",
            "capture_screenshot",
            "read",
            "Read the screen. Raw RGB565, or RLE8 when capture is sent with an argument.",
        ),
        _entry("refresh off", "connect", "write", "Restore the console after other PC apps. Sent on connect."),
        _entry(
            "sweep {start} {stop} [points]",
            "set_sweep",
            "write",
            "Set sweep start, stop, and optional point count.",
        ),
        _entry("rbw auto|{kHz}", "set_rbw", "write", "Set resolution bandwidth, including auto."),
        _entry("marker {id} on|off|peak|{freq}|{index}", "set_marker", "write", "Turn a marker on or off, or move it."),
        _entry("trace {unit}|scale|reflevel", "set_trace_settings", "write", "Set trace unit, scale, or reference level."),
        _entry("pause", "pause_sweep", "write", "Pause the sweep."),
        _entry("resume", "resume_sweep", "write", "Resume the sweep."),
    ]


def _easysa_commands() -> list[dict[str, str]]:
    """Commands confirmed in the EasySA command table and handlers."""
    return [
        _entry("version", "identify", "read", "Firmware version. EasySA4 on the Ultra, EasySA-Lite on the Basic."),
        _entry("info", "read_device_info", "read", "Hardware and firmware info. The Version line names EasySA."),
        _entry("help", "list_device_commands", "read", "Firmware help text."),
        _entry("frequencies", "read_frequencies", "read", "Frequencies of the last sweep."),
        _entry("data 0", "read_trace", "read", "Temporary trace levels."),
        _entry("data 1", "read_trace", "read", "Stored trace levels."),
        _entry("data 2", "read_trace", "read", "Live measurement levels."),
        _entry("sweep", "read_sweep", "read", "Current sweep start, stop, and point count."),
        _entry("trace", "read_trace_settings", "read", "Trace unit, scale, and reference level."),
        _entry("rbw", "read_rbw", "read", "Current resolution bandwidth."),
        _entry("status", "read_status", "read", "Paused or Resumed."),
        _entry("marker", "read_markers", "read", "Enabled markers: id, index, frequency, and level."),
        _entry("vbat", "read_battery", "read", "Battery voltage in millivolts."),
        _entry(
            "capture",
            "capture_screenshot",
            "read",
            "Read the screen. Raw RGB565, or RLE8 when capture is sent with an argument.",
        ),
        _entry("refresh off", "connect", "write", "Restore the console after other PC apps. Sent on connect."),
        _entry(
            "sweep {start} {stop} [points]",
            "set_sweep",
            "write",
            "Set sweep start, stop, and optional point count.",
        ),
        _entry("rbw auto|{kHz}", "set_rbw", "write", "Set resolution bandwidth, including auto."),
        _entry("marker {id} on|off|peak|{freq}|{index}", "set_marker", "write", "Turn a marker on or off, or move it."),
        _entry("trace {unit}|scale|reflevel", "set_trace_settings", "write", "Set trace unit, scale, or reference level."),
        _entry("pause", "pause_sweep", "write", "Pause the sweep."),
        _entry("resume", "resume_sweep", "write", "Resume the sweep."),
    ]


def _nanovna_commands(profile_id: str, family: str, board: str | None = None) -> list[dict[str, str]]:
    commands = [
        _entry(
            "version",
            "identify",
            "read",
            "Firmware version. NanoVNApe keeps the NanoVNA-D number."
            if profile_id == PROFILE_NANOVNAPE
            else "Firmware version.",
        ),
        _entry("info", "identify", "read", _nanovna_info_description(profile_id)),
        _entry("help", "list_device_commands", "read", "Firmware help text."),
        _entry("frequencies", "read_frequencies", "read", "Frequencies of the last sweep."),
        _entry("data 0", "read_trace", "read", "S11 as real and imaginary pairs."),
        _entry("data 1", "read_trace", "read", "S21 as real and imaginary pairs."),
        _entry("sweep", "read_sweep", "read", "Current sweep with no arguments."),
        _entry("trace", "read_trace_settings", "read", "Trace settings text."),
        _entry("marker", "read_markers", "read", "Marker readout with no arguments."),
        _entry("vbat", "read_battery", "read", "Battery voltage."),
        _entry(
            "capture",
            "capture_screenshot",
            "read",
            "Read the screen as RGB565. DipStick can also return RLE8 when capture has an argument.",
        ),
    ]
    if family == "dislord":
        commands.append(
            _entry(
                "refresh off",
                "connect",
                "write",
                "Restore the console after other PC apps. Sent on connect for NanoVNA-D firmware.",
            )
        )
        commands.append(
            _entry(
                "sweep {start} {stop} [points]",
                "set_sweep",
                "write",
                "Set sweep start, stop, and optional point count.",
            )
        )
    else:
        commands.append(
            _entry(
                "sweep {start} {stop}",
                "set_sweep",
                "write",
                "Set sweep start and stop.",
            )
        )
    commands.extend(
        [
            _entry(
                "marker {id} on|off|{index}",
                "set_marker",
                "write",
                "Turn a marker on or off, or move it to a point index.",
            ),
            _entry("pause", "pause_sweep", "write", _pause_description(profile_id)),
            _entry("resume", "resume_sweep", "write", "Resume the sweep."),
        ]
    )
    from tinysamcp.nanovna_writes import command_entries, console_for

    commands.extend(command_entries(console_for(profile_id, family, board)))
    return commands


def _nanovna_info_description(profile_id: str) -> str:
    if profile_id == PROFILE_DIPSTICK:
        return "Hardware info. DipStick banners include Dude Tested and DipStick."
    if profile_id == PROFILE_NANOVNAPE:
        return "Hardware info. NanoVNApe adds a NanoVNApe line from TheSmokinApe."
    return "Hardware info. Factory firmware starts with NanoVNA and the edy555 / ttrftech copyright. Stock NanoVNA-D includes DiSlord."


def _pause_description(profile_id: str) -> str:
    if profile_id == PROFILE_DIPSTICK:
        return (
            "Pause the sweep. On some DipStick Lite builds a PC pause has frozen "
            "on-screen readings until the sweep starts again."
        )
    return "Pause the sweep."


def _tools_for(profile_id: str, family: str, commands: list[dict[str, str]]) -> list[dict[str, str]]:
    tools = [dict(item) for item in SESSION_TOOLS]
    seen = {item["name"] for item in tools}
    for command in commands:
        name = command["tool"]
        if name in seen:
            continue
        if profile_id not in SPECTRUM_PROFILES and name in TINYSA_ONLY_TOOLS:
            continue
        if profile_id in RIGEXPERT_PROFILES and name in {
            "read_sweep",
            "read_trace_settings",
            "read_frequencies",
            "read_markers",
            "read_battery",
            "list_device_commands",
            "set_marker",
            "resume_sweep",
        }:
            continue
        tools.append(
            {
                "name": name,
                "description": command["description"],
                "command": command["command"],
            }
        )
        seen.add(name)
    if profile_id in RIGEXPERT_PROFILES:
        extras = (
            ("read_device_info", "Read model, firmware, and hardware info."),
            ("read_trace", "Read a RigExpert R/X measurement, or S21 when which is 1. Experimental AA-55 packed serial reads R/X only."),
        )
        if profile_id == PROFILE_MATCHDAY:
            extras = (
                ("read_device_info", "Read MATCH identity from VER and FULLINFO."),
            )
        if profile_id == PROFILE_RIGEXPERT:
            extras = extras + (
                ("read_frequencies", "Read frequencies from an R/X measurement."),
                ("capture_screenshot", "Read a RigExpert screenshot when this model can return one."),
                ("set_sweep", "Set center and span with FQ and SW. Needs the set_sweep permission."),
                ("pause_sweep", "Send off to stop the measurement. Needs the pause_sweep permission."),
            )
        for name, description in extras:
            if name not in seen:
                tools.append({"name": name, "description": description})
                seen.add(name)
        return tools
    if profile_id in SPECTRUM_PROFILES:
        for name, description in (
            ("read_device_info", "Read model, firmware, hardware info, battery voltage, and sweep status."),
            ("read_sweep", "Read the current sweep start, stop, and point count. Does not change the sweep."),
            ("read_trace_settings", "Read trace unit, scale, and reference level. Does not change trace settings."),
            ("read_rbw", "Read the current resolution bandwidth. Does not change RBW."),
            ("read_frequencies", "Read the frequencies of the last sweep."),
            ("read_trace", "Read frequencies and levels. Does not change measurement settings."),
            ("read_status", "Read whether the analyzer sweep is paused or running."),
            ("read_markers", "Read marker positions and levels. Does not move markers."),
            ("read_battery", "Read the analyzer battery voltage."),
            ("list_device_commands", "Ask the analyzer for its help text listing firmware commands."),
            ("capture_screenshot", "Read the analyzer screen as a PNG image. Does not change settings."),
            ("set_sweep", "Set sweep start, stop, and optional point count. Needs the set_sweep permission."),
            ("set_rbw", "Set resolution bandwidth, including auto. Needs the set_rbw permission."),
            ("set_marker", "Set or move a marker with the firmware marker command. Needs the set_marker permission."),
            ("set_trace_settings", "Set trace unit, scale, or reference level. Needs the set_trace_settings permission."),
            ("pause_sweep", "Pause the sweep. Needs the pause_sweep permission."),
            ("resume_sweep", "Resume the sweep. Needs the resume_sweep permission."),
        ):
            if name not in seen:
                tools.append({"name": name, "description": description})
                seen.add(name)
    else:
        extras = (
            ("read_device_info", "Read model, firmware, hardware info, and battery voltage."),
            ("read_sweep", "Read the current sweep. Does not change the sweep."),
            ("read_trace_settings", "Read trace settings text. Does not change trace settings."),
            ("read_frequencies", "Read the frequencies of the last sweep."),
            ("read_trace", "Read S11 or S21 magnitude from data 0 or data 1."),
            ("read_markers", "Read marker positions. Does not move markers."),
            ("read_battery", "Read the analyzer battery voltage."),
            ("list_device_commands", "Ask the analyzer for its help text listing firmware commands."),
            ("capture_screenshot", "Read the analyzer screen as a PNG image. Does not change settings."),
            (
                "set_sweep",
                "Set sweep start and stop. Needs the set_sweep permission."
                if family == "factory"
                else "Set sweep start, stop, and optional point count. Needs the set_sweep permission.",
            ),
            ("set_marker", "Turn a marker on or off, or move it to a point index. Needs the set_marker permission."),
            ("pause_sweep", "Pause the sweep. Needs the pause_sweep permission."),
            ("resume_sweep", "Resume the sweep. Needs the resume_sweep permission."),
        )
        for name, description in extras:
            if name not in seen:
                tools.append({"name": name, "description": description})
                seen.add(name)
        for command in commands:
            name = command["tool"]
            if command["kind"] != "write" or name in seen:
                continue
            tools.append(
                {
                    "name": name,
                    "description": command["description"],
                    "command": command["command"],
                }
            )
            seen.add(name)
    return tools


def _entry(command: str, tool: str, kind: str, description: str) -> dict[str, str]:
    return {
        "command": command,
        "tool": tool,
        "kind": kind,
        "description": description,
    }
