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
"""

from __future__ import annotations

from typing import Any

PROFILE_TINYSA = "tinysa"
PROFILE_FACTORY = "nanovna-factory"
PROFILE_DIPSTICK = "nanovna-dipstick"
PROFILE_NANOVNAPE = "nanovna-nanovnape"

DEFAULT_PROFILE = PROFILE_TINYSA

PROFILES: tuple[dict[str, str], ...] = (
    {"id": PROFILE_TINYSA, "label": "tinySA / tinySA Ultra"},
    {"id": PROFILE_FACTORY, "label": "NanoVNA (Factory Firmware)"},
    {"id": PROFILE_DIPSTICK, "label": "NanoVNA (DipStick / DipStick Lite)"},
    {"id": PROFILE_NANOVNAPE, "label": "NanoVNA (NanoVNApe)"},
)

PROFILE_IDS = tuple(item["id"] for item in PROFILES)
PROFILE_LABELS = {item["id"]: item["label"] for item in PROFILES}

NANOVNA_PROFILES = {PROFILE_FACTORY, PROFILE_DIPSTICK, PROFILE_NANOVNAPE}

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


def nanovna_read_allowed(command: str) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name not in NANOVNA_READ_COMMANDS:
        return False
    if name == "data":
        return len(parts) == 2 and parts[1] in {"0", "1"}
    if name == "marker":
        # ``marker`` with no arguments lists markers. ``marker n`` turns that marker on.
        return len(parts) == 1
    return len(parts) == 1


def nanovna_write_allowed(command: str, family: str) -> bool:
    parts = command.strip().split()
    if not parts:
        return False
    name = parts[0]
    if name in {"pause", "resume"}:
        return len(parts) == 1
    if name == "sweep":
        if family == "factory":
            if len(parts) != 3:
                return False
        elif len(parts) not in {3, 4}:
            return False
        return _plain_hz(parts[1]) and _plain_hz(parts[2]) and (
            len(parts) == 3 or (parts[3].isdigit() and 1 <= int(parts[3]) <= 401)
        )
    if name == "marker":
        if len(parts) != 3 or parts[1] not in {"1", "2", "3", "4"}:
            return False
        return parts[2].lower() in {"on", "off"} or parts[2].isdigit()
    return False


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
        "version_text": version_text,
        "info_text": info_text,
    }
