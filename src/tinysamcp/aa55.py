"""Experimental AA-55 packed serial decode, copied from AntScope2.

AntScope2 turns this on after VER when the name contains AA-55 and the
three version characters are an integer greater than 125. Measurement
lines are 14 hex characters. Frequency is computed by the host.
MATCHDAY does not use this protocol. This path is experimental and still
needs a real AA-55.
"""

from __future__ import annotations

import re

# AntScope2 crc32.cpp CRC8Table, polynomial 0x07.
CRC8_TABLE = (
    0x00, 0x07, 0x0E, 0x09, 0x1C, 0x1B, 0x12, 0x15, 0x38, 0x3F,
    0x36, 0x31, 0x24, 0x23, 0x2A, 0x2D, 0x70, 0x77, 0x7E, 0x79,
    0x6C, 0x6B, 0x62, 0x65, 0x48, 0x4F, 0x46, 0x41, 0x54, 0x53,
    0x5A, 0x5D, 0xE0, 0xE7, 0xEE, 0xE9, 0xFC, 0xFB, 0xF2, 0xF5,
    0xD8, 0xDF, 0xD6, 0xD1, 0xC4, 0xC3, 0xCA, 0xCD, 0x90, 0x97,
    0x9E, 0x99, 0x8C, 0x8B, 0x82, 0x85, 0xA8, 0xAF, 0xA6, 0xA1,
    0xB4, 0xB3, 0xBA, 0xBD, 0xC7, 0xC0, 0xC9, 0xCE, 0xDB, 0xDC,
    0xD5, 0xD2, 0xFF, 0xF8, 0xF1, 0xF6, 0xE3, 0xE4, 0xED, 0xEA,
    0xB7, 0xB0, 0xB9, 0xBE, 0xAB, 0xAC, 0xA5, 0xA2, 0x8F, 0x88,
    0x81, 0x86, 0x93, 0x94, 0x9D, 0x9A, 0x27, 0x20, 0x29, 0x2E,
    0x3B, 0x3C, 0x35, 0x32, 0x1F, 0x18, 0x11, 0x16, 0x03, 0x04,
    0x0D, 0x0A, 0x57, 0x50, 0x59, 0x5E, 0x4B, 0x4C, 0x45, 0x42,
    0x6F, 0x68, 0x61, 0x66, 0x73, 0x74, 0x7D, 0x7A, 0x89, 0x8E,
    0x87, 0x80, 0x95, 0x92, 0x9B, 0x9C, 0xB1, 0xB6, 0xBF, 0xB8,
    0xAD, 0xAA, 0xA3, 0xA4, 0xF9, 0xFE, 0xF7, 0xF0, 0xE5, 0xE2,
    0xEB, 0xEC, 0xC1, 0xC6, 0xCF, 0xC8, 0xDD, 0xDA, 0xD3, 0xD4,
    0x69, 0x6E, 0x67, 0x60, 0x75, 0x72, 0x7B, 0x7C, 0x51, 0x56,
    0x5F, 0x58, 0x4D, 0x4A, 0x43, 0x44, 0x19, 0x1E, 0x17, 0x10,
    0x05, 0x02, 0x0B, 0x0C, 0x21, 0x26, 0x2F, 0x28, 0x3D, 0x3A,
    0x33, 0x34, 0x4E, 0x49, 0x40, 0x47, 0x52, 0x55, 0x5C, 0x5B,
    0x76, 0x71, 0x78, 0x7F, 0x6A, 0x6D, 0x64, 0x63, 0x3E, 0x39,
    0x30, 0x37, 0x22, 0x25, 0x2C, 0x2B, 0x06, 0x01, 0x08, 0x0F,
    0x1A, 0x1D, 0x14, 0x13, 0xAE, 0xA9, 0xA0, 0xA7, 0xB2, 0xB5,
    0xBC, 0xBB, 0x96, 0x91, 0x98, 0x9F, 0x8A, 0x8D, 0x84, 0x83,
    0xDE, 0xD9, 0xD0, 0xD7, 0xC2, 0xC5, 0xCC, 0xCB, 0xE6, 0xE1,
    0xE8, 0xEF, 0xFA, 0xFD, 0xF4, 0xF3,
)

MAX_ATTEMPTS = 5
PACKED_NOTE = (
    "Experimental AA-55 packed serial protocol. AntScope2 uses it after VER "
    "when the name contains AA-55 and the firmware number is above 125. "
    "TinySAMCP decodes 14-character R/X lines. FRX n returns n+1 points, and the host "
    "computes frequency as start plus the point index times span divided by n. "
    "S21 is not included, because the AntScope2 serial parser does not read packed FDB. "
    "This still needs a real AA-55."
)


def crc8(data: bytes) -> int:
    """AntScope2 CRC32::crc8 hashes every byte except the last one."""
    crc = 0
    for byte in data[:-1]:
        crc = CRC8_TABLE[crc ^ byte] & 0xFF
    return crc


def packed_crc(resistance: int, reactance: int, point_id: int) -> int:
    """CRC AntScope2 checks: first 5 of the 6 little-endian R, X, and id bytes."""
    buf = (
        resistance.to_bytes(2, "little")
        + reactance.to_bytes(2, "little")
        + point_id.to_bytes(2, "little")
    )
    return crc8(buf)


def unpack_impedance(value: int) -> float:
    """AA55BTPacket::ble_uint16_to_float."""
    div_pow = (value & (3 << 13)) >> 13
    sign = value & (1 << 15)
    magnitude = value & 0x1FFF
    result = magnitude * 123.0 / (10 ** (div_pow + 2))
    if sign:
        result *= -1
    return result


def pack_impedance(value: float) -> int:
    """Build a uint16 that AA55BTPacket decodes back to a nearby R or X."""
    sign = 0x8000 if value < 0 else 0
    magnitude = abs(value)
    best = sign
    best_error = None
    for exponent in range(4):
        scale = 123.0 / (10 ** (exponent + 2))
        mantissa = int(round(magnitude / scale)) if scale else 0
        if mantissa > 0x1FFF:
            continue
        encoded = sign | (exponent << 13) | mantissa
        error = abs(unpack_impedance(encoded) - value)
        if best_error is None or error < best_error:
            best = encoded
            best_error = error
    return best


def encode_line(resistance: float, reactance: float, point_id: int) -> str:
    """14 hex characters in the order AA55BTPacket reads: swapped R, X, id, then CRC."""
    raw_r = pack_impedance(resistance)
    raw_x = pack_impedance(reactance)
    crc = packed_crc(raw_r, raw_x, point_id)
    payload = (
        raw_r.to_bytes(2, "little")
        + raw_x.to_bytes(2, "little")
        + point_id.to_bytes(2, "little")
        + bytes((crc,))
    )
    return payload.hex()


def decode_line(line: str) -> dict[str, float | int | bool] | None:
    """Decode one 14-character line the way AA55BTPacket does. None if the length is wrong."""
    text = line.strip()
    if len(text) != 14 or re.fullmatch(r"[0-9A-Fa-f]{14}", text) is None:
        return None
    resistance = int(text[2:4] + text[0:2], 16)
    reactance = int(text[6:8] + text[4:6], 16)
    point_id = int(text[10:12] + text[8:10], 16)
    crc = int(text[12:14], 16)
    valid = packed_crc(resistance, reactance, point_id) == crc
    return {
        "id": point_id,
        "r": unpack_impedance(resistance),
        "x": unpack_impedance(reactance),
        "valid": valid,
    }


def firmware_number(version_text: str, model: str) -> int | None:
    """AntScope2 copies three characters after the model name and calls toInt."""
    first = version_text.strip().splitlines()[0] if version_text.strip() else ""
    index = first.find(model)
    if index < 0:
        return None
    start = index + len(model) + 1
    if len(first) < start + 3:
        return None
    token = first[start : start + 3]
    try:
        return int(token)
    except ValueError:
        return None


def uses_packed_serial(version_text: str, model: str, transport: str) -> bool:
    """Serial only. HID does not use the AA-55 packed path. MATCHDAY does not either."""
    if transport != "com":
        return False
    if "AA-55" not in model:
        return False
    version = firmware_number(version_text, model)
    return version is not None and version > 125


def packed_point_count(frx_points: int) -> int:
    """FRX n returns n+1 points. AntScope2 labels indices 0 through n."""
    return max(1, int(frx_points)) + 1


def host_frequency_hz(start_hz: float, span_hz: float, frx_points: int, index: int) -> float:
    """AA55BTPacket frequency: start plus index times span divided by the FRX argument."""
    if frx_points <= 0:
        return start_hz
    step = int(span_hz) // int(frx_points)
    return float(int(start_hz) + index * step)
