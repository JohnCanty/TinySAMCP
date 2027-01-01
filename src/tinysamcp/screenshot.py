"""Decode confirmed analyzer screen captures into PNG images.

tinySA, EasySA, factory NanoVNA, DipStick, and NanoVNApe answer ``capture``
with screen pixels, then the console prompt ``ch> ``. Pixel bytes can contain
CR or LF, so the reader uses the confirmed size or the RLE8 layout, not a
text delimiter.

RigExpert Default Firmware answers ``screenshot`` with the stream AntScope2
turns into an image. MATCHDAY and models AntScope2 marks 0 by 0 cannot.
"""

from __future__ import annotations

import re
import struct
import zlib
from typing import Any

from tinysamcp.errors import TinySAError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
LCD_SIZE = re.compile(r"Lcd:(\d+)x(\d+)", re.IGNORECASE)

# AntScope2 analyzer/analyzerparameters.h: height, width. 0 by 0 means no image.
RIGEXPERT_LCD: dict[str, tuple[int, int]] = {
    "AA-3000 ZOOM": (480, 746),
    "AA-30 ZERO": (0, 0),
    "AA-30.ZERO": (0, 0),
    "AA-30": (64, 133),
    "AA-35 ZOOM": (240, 320),
    "AA-54": (64, 133),
    "AA-55 ZOOM": (240, 320),
    "AA-170": (64, 133),
    "AA-200": (0, 0),
    "AA-2000 ZOOM": (480, 746),
    "AA-230PRO": (0, 0),
    "AA-230 ZOOM": (220, 290),
    "AA-230": (0, 0),
    "Stick 230": (200, 200),
    "Stick Pro": (220, 220),
    "AA-500": (0, 0),
    "AA-520": (0, 0),
    "AA-600": (240, 320),
    "AA-650 ZOOM": (240, 320),
    "AA-700 ZOOM": (0, 0),
    "AA-1000": (240, 320),
    "AA-1400": (240, 320),
    "AA-1500 ZOOM": (240, 320),
    "Zero II": (0, 0),
    "Touch": (0, 0),
    "Touch E-Ink": (0, 0),
    "Stick XPro": (220, 220),
    "Stick 500": (200, 200),
    "WilsonPro CAA": (240, 320),
    "AA-1500 ZOOM SE": (480, 746),
    "AA-1500 SE": (480, 746),
    "Match": (480, 480),
    "MATCH U": (480, 480),
}

# Second Stick serial generations use a larger LCD and a different pixel stream.
STICK_LCD_V2: dict[str, tuple[int, int]] = {
    "Stick 230": (232, 240),
    "Stick 500": (232, 240),
    "Stick Pro": (232, 240),
    "Stick XPro": (232, 240),
}
STICK_PREFIX_V1 = {
    "Stick 230": "4230",
    "Stick 500": "4500",
    "Stick Pro": "4600",
    "Stick XPro": "4999",
}
STICK_PREFIX_V2 = {
    "Stick 230": "4231",
    "Stick 500": "4501",
    "Stick Pro": "4601",
    "Stick XPro": "4998",
}

SERIAL_SCREENSHOT_MODELS = frozenset({"AA-230 ZOOM", "AA-55 ZOOM"})
MONO_HEX_MODELS = frozenset({"AA-30", "AA-54", "AA-170"})
SWAP_RB_MODELS = frozenset(
    {"AA-2000 ZOOM", "AA-3000 ZOOM", "AA-1500 ZOOM SE", "Match"}
)


def rgb565_to_rgb(pixel: int) -> bytes:
    red = ((pixel >> 11) & 31) * 255 // 31
    green = ((pixel >> 5) & 63) * 255 // 63
    blue = (pixel & 31) * 255 // 31
    return bytes((red, green, blue))


def pack_rgb565_be(red: int, green: int, blue: int) -> bytes:
    pixel = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
    return struct.pack(">H", pixel)


def decode_rgb565_be(raw: bytes, width: int, height: int) -> bytes:
    need = width * height * 2
    if len(raw) < need:
        raise TinySAError("The screen capture ended before every pixel arrived.")
    out = bytearray(width * height * 3)
    for index in range(width * height):
        pixel = (raw[index * 2] << 8) | raw[index * 2 + 1]
        out[index * 3 : index * 3 + 3] = rgb565_to_rgb(pixel)
    return bytes(out)


def unpackbits(buf: bytes, pos: int, count: int) -> tuple[bytes, int] | None:
    """PackBits from buf[pos:] until count bytes are out."""
    out = bytearray()
    end = len(buf)
    while len(out) < count:
        if pos >= end:
            return None
        control = buf[pos]
        if control < 128:
            take = control + 1
            if pos + 1 + take > end:
                return None
            out.extend(buf[pos + 1 : pos + 1 + take])
            pos += 1 + take
        elif control > 128:
            if pos + 1 >= end:
                return None
            out.extend(bytes((buf[pos + 1],)) * (257 - control))
            pos += 2
        else:
            pos += 1
    return bytes(out[:count]), pos


def parse_rle8(buf: bytes) -> tuple[int, int, bytes, int] | None:
    """Return width, height, RGB bytes, and bytes used, or None if incomplete."""
    if len(buf) < 2 or buf[:2] != b"BM":
        return None
    if len(buf) < 10:
        return None
    width, height, bpp, compression, palette_size = struct.unpack_from("<HHBBH", buf, 2)
    if bpp != 8 or compression != 1 or width <= 0 or height <= 0 or palette_size <= 0:
        raise TinySAError("The screen capture used an unknown RLE8 header.")
    if palette_size % 2:
        raise TinySAError("The screen capture palette is not RGB565.")
    pos = 10
    if len(buf) < pos + palette_size:
        return None
    palette = []
    for offset in range(0, palette_size, 2):
        pixel = (buf[pos + offset] << 8) | buf[pos + offset + 1]
        palette.append(rgb565_to_rgb(pixel))
    pos += palette_size
    rows: list[bytes] = []
    for _ in range(height):
        if len(buf) < pos + 2:
            return None
        (packed_size,) = struct.unpack_from("<H", buf, pos)
        if len(buf) < pos + 2 + packed_size:
            return None
        unpacked = unpackbits(buf, pos + 2, width)
        if unpacked is None:
            return None
        indexes, _consumed = unpacked
        row = bytearray()
        for index in indexes:
            if index >= len(palette):
                raise TinySAError("The screen capture used a palette index that was not sent.")
            row.extend(palette[index])
        rows.append(bytes(row))
        pos += 2 + packed_size
    return width, height, b"".join(rows), pos


def rotate_quarter_turn(rgb: bytes, width: int, height: int) -> tuple[bytes, int, int]:
    """Turn a landscape capture so a portrait panel is upright."""
    out = bytearray(len(rgb))
    new_width, new_height = height, width
    for y in range(height):
        for x in range(width):
            src = (y * width + x) * 3
            dst_x = height - 1 - y
            dst_y = x
            dst = (dst_y * new_width + dst_x) * 3
            out[dst : dst + 3] = rgb[src : src + 3]
    return bytes(out), new_width, new_height


def encode_png(rgb: bytes, width: int, height: int) -> bytes:
    if width <= 0 or height <= 0 or len(rgb) != width * height * 3:
        raise TinySAError("The decoded screen is not a complete RGB image.")

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return PNG_SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def console_screen_size(
    profile: str,
    identity: dict[str, str] | None,
    version_text: str,
    info_text: str,
) -> tuple[int, int, bool]:
    """Return capture width, height, and whether to rotate a portrait panel."""
    blob = f"{version_text}\n{info_text}"
    match = LCD_SIZE.search(blob)
    portrait = "portrait screens" in blob.lower()
    if match:
        return int(match.group(1)), int(match.group(2)), portrait
    kind = (identity or {}).get("kind") or ""
    model = (identity or {}).get("model") or ""
    if profile == "tinysa":
        if kind == "ultra" or model == "tinySA Ultra":
            return 480, 320, False
        return 320, 240, False
    if profile == "easysa":
        if "HW Version" in version_text or kind == "ultra":
            return 480, 320, False
        return 320, 240, False
    if profile == "nanovna-factory":
        return 320, 240, False
    if profile == "nanovna-dipstick":
        if kind == "dipstick-lite" or "lite" in blob.lower():
            return 320, 240, False
        return 480, 320, portrait or kind == "dipstick"
    if profile == "nanovna-nanovnape":
        lowered = blob.lower()
        if "h 4" in lowered or "h4" in lowered or "nanovna-h4" in lowered:
            return 480, 320, False
        return 320, 240, False
    raise TinySAError("This device has no confirmed screen size.")


def decode_console_capture(buf: bytes, width: int, height: int) -> tuple[bytes, int, int, str, int] | None:
    """Decode a capture buffer. Return rgb, width, height, format, bytes used."""
    if len(buf) >= 2 and buf[:2] == b"BM":
        parsed = parse_rle8(buf)
        if parsed is None:
            return None
        got_w, got_h, rgb, used = parsed
        return rgb, got_w, got_h, "rle8", used
    need = width * height * 2
    if len(buf) < need:
        return None
    rgb = decode_rgb565_be(buf[:need], width, height)
    return rgb, width, height, "rgb565", need


def rigexpert_lcd(model: str, banner: str) -> tuple[int, int]:
    name = "AA-1500 ZOOM SE" if model == "AA-1500 SE" else model
    if name in STICK_LCD_V2:
        prefix = stick_prefix(banner)
        if prefix == STICK_PREFIX_V2.get(name):
            return STICK_LCD_V2[name]
        if prefix == STICK_PREFIX_V1.get(name):
            return RIGEXPERT_LCD[name]
        raise TinySAError(
            f"{model} screenshot layout depends on the serial prefix, and this banner does not show one. "
            "Nothing was sent to the radio."
        )
    size = RIGEXPERT_LCD.get(name)
    if size is None:
        raise TinySAError(f"{model} has no confirmed AntScope2 screen size. Nothing was sent to the radio.")
    return size


def stick_prefix(banner: str) -> str | None:
    match = re.search(r"\b(\d{4})\d{5,}\b", banner)
    if match:
        prefix = match.group(1)
        known = set(STICK_PREFIX_V1.values()) | set(STICK_PREFIX_V2.values())
        if prefix in known:
            return prefix
    for prefix in set(STICK_PREFIX_V1.values()) | set(STICK_PREFIX_V2.values()):
        if re.search(rf"\b{prefix}\b", banner):
            return prefix
    return None


def firmware_number(banner: str) -> int | None:
    match = re.search(r"\b(\d{2,4})\b", banner)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def rigexpert_screenshot_plan(
    profile: str,
    model: str,
    transport: str,
    banner: str,
) -> dict[str, Any]:
    """Decide whether a RigExpert screenshot can be requested, without sending it."""
    if profile == "rigexpert-matchday":
        raise TinySAError(
            "RigExpert (MATCHDAY Firmware) does not document a screenshot command. "
            "Nothing was sent to the radio."
        )
    if profile != "rigexpert-default":
        raise TinySAError("This device has no confirmed screenshot command. Nothing was sent to the radio.")
    height, width = rigexpert_lcd(model, banner)
    if height == 0 or width == 0:
        raise TinySAError(
            f"AntScope2 marks {model} as 0×0, so it cannot build a screenshot. "
            "Nothing was sent to the radio."
        )
    if transport != "hid" and model not in SERIAL_SCREENSHOT_MODELS:
        raise TinySAError(
            f"Serial screenshot is confirmed only for AA-230 ZOOM and AA-55 ZOOM. "
            f"{model} needs the LCD2Clip utility, and AntScope2 does not send screenshot on this serial link. "
            "Nothing was sent to the radio."
        )
    if model == "AA-55 ZOOM":
        version = firmware_number(banner)
        if version is not None and version > 125:
            raise TinySAError(
                "AA-55 firmware newer than 125 uses the packed serial protocol. "
                "TinySAMCP does not send that protocol, and the screenshot button is off in that mode. "
                "Nothing was sent to the radio."
            )
    name = "AA-1500 ZOOM SE" if model == "AA-1500 SE" else model
    stick_v2 = False
    if name in STICK_PREFIX_V2 and stick_prefix(banner) == STICK_PREFIX_V2[name]:
        stick_v2 = True
    return {
        "model": name,
        "height": height,
        "width": width,
        "stick_v2": stick_v2,
        "command": "screenshot",
    }


def _expand_565(data: int, swap_rb: bool) -> bytes:
    red = data & 0x1F
    green = (data >> 5) & 0x3F
    blue = (data >> 11) & 0x1F
    if swap_rb:
        red, blue = blue, red
    red = (red << 3) + (0x07 if red & 0x10 else 0)
    green = (green << 2) + (0x03 if green & 0x20 else 0)
    blue = (blue << 3) + (0x07 if blue & 0x10 else 0)
    return bytes((red, green, blue))


def _hex_nibble(value: int) -> int:
    if value <= ord("9"):
        return value - ord("0")
    if ord("A") <= value <= ord("F"):
        return value - ord("A") + 10
    return value + 10 - ord("a")


class RigExpertScreenshotDecoder:
    """Accumulate AntScope2 screenshot bytes until the LCD is full."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.model = str(plan["model"])
        self.height = int(plan["height"])
        self.width = int(plan["width"])
        self.stick_v2 = bool(plan["stick_v2"])
        self.pixels_needed = self.height * self.width
        self._buf = bytearray()
        self.pixels: list[bytes] = []
        self._prefix_stripped = False

    def feed(self, chunk: bytes) -> None:
        self._buf.extend(chunk)
        self._strip_prefix()
        self._consume()

    def complete(self) -> bool:
        return len(self.pixels) >= self.pixels_needed

    def image(self) -> tuple[bytes, int, int]:
        if not self.complete():
            raise TinySAError("The RigExpert screenshot ended before every pixel arrived.")
        chosen = self.pixels[: self.pixels_needed]
        if self.model in MONO_HEX_MODELS:
            return place_mono_columns(chosen, self.width, self.height), self.width, self.height
        return b"".join(chosen), self.width, self.height

    def _strip_prefix(self) -> None:
        if self._prefix_stripped:
            return
        for lead in (b"", b"\r\n", b"\n", b"\r"):
            body = self._buf[len(lead) :] if lead else self._buf
            if lead and not self._buf.startswith(lead):
                continue
            for prefix in (b"screenshot: ", b"screencomp: "):
                if body.startswith(prefix):
                    del self._buf[: len(lead) + len(prefix)]
                    self._prefix_stripped = True
                    return
                if prefix.startswith(body) or (lead and lead.startswith(self._buf)):
                    return
        self._prefix_stripped = True

    def _consume(self) -> None:
        if not self._prefix_stripped or self.complete():
            return
        if self.stick_v2:
            self._consume_rgb_count()
        elif self.model in MONO_HEX_MODELS:
            self._consume_hex()
        elif self.model in {"Stick 230", "Stick 500"}:
            self._consume_bits()
        elif self.model in {"Stick Pro", "Stick XPro"}:
            self._consume_stick_pro()
        else:
            self._consume_color_rle(swap_rb=self.model in SWAP_RB_MODELS)

    def _consume_hex(self) -> None:
        while len(self._buf) >= 2 and len(self.pixels) < self.pixels_needed:
            c1 = _hex_nibble(self._buf[0])
            c2 = _hex_nibble(self._buf[1])
            del self._buf[:2]
            packed = (c1 << 4) | c2
            for bit in range(8):
                if len(self.pixels) >= self.pixels_needed:
                    break
                black = bool(packed & (0x80 >> bit))
                self.pixels.append(b"\x00\x00\x00" if black else b"\xff\xff\xff")

    def _consume_bits(self) -> None:
        while self._buf and len(self.pixels) < self.pixels_needed:
            value = self._buf[0]
            del self._buf[0]
            mask = 0x80
            for _ in range(8):
                if len(self.pixels) >= self.pixels_needed:
                    break
                self.pixels.append(b"\xff\xff\xff" if value & mask else b"\x00\x00\x00")
                mask >>= 1

    def _consume_rgb_count(self) -> None:
        while len(self._buf) >= 4 and len(self.pixels) < self.pixels_needed:
            red, green, blue, quantity = self._buf[0], self._buf[1], self._buf[2], self._buf[3]
            del self._buf[:4]
            if quantity == 0:
                continue
            color = bytes((red, green, blue))
            for _ in range(quantity):
                if len(self.pixels) >= self.pixels_needed:
                    break
                self.pixels.append(color)

    def _consume_stick_pro(self) -> None:
        while len(self._buf) >= 3 and len(self.pixels) < self.pixels_needed:
            data = (self._buf[0] << 8) | self._buf[1]
            quantity = self._buf[2]
            del self._buf[:3]
            if quantity == 0:
                continue
            blue = data & 0x1F
            green = (data >> 5) & 0x3F
            red = (data >> 11) & 0x1F
            red = (red << 3) + (0x07 if red & 0x10 else 0)
            green = (green << 2) + (0x03 if green & 0x20 else 0)
            blue = (blue << 3) + (0x07 if blue & 0x10 else 0)
            color = bytes((red, green, blue))
            for _ in range(quantity):
                if len(self.pixels) >= self.pixels_needed:
                    break
                self.pixels.append(color)

    def _consume_color_rle(self, swap_rb: bool) -> None:
        while len(self._buf) >= 3 and len(self.pixels) < self.pixels_needed:
            data = (self._buf[0] << 8) | self._buf[1]
            quantity = self._buf[2]
            del self._buf[:3]
            if quantity == 0:
                continue
            color = _expand_565(data, swap_rb)
            for _ in range(quantity):
                if len(self.pixels) >= self.pixels_needed:
                    break
                self.pixels.append(color)


def mono_hex_bytes(width: int, height: int, black: bool = False) -> bytes:
    """Build an AA-30/54/170 hex screenshot. Bits are column-major."""
    pixels = width * height
    packed = bytearray()
    bit_count = 0
    current = 0
    # Stream is column-major: for x in width, for y in height.
    for _x in range(width):
        for _y in range(height):
            current = (current << 1) | (1 if black else 0)
            bit_count += 1
            if bit_count == 8:
                packed.extend(f"{current:02x}".encode("ascii"))
                current = 0
                bit_count = 0
    if bit_count:
        current <<= 8 - bit_count
        packed.extend(f"{current:02x}".encode("ascii"))
    if pixels == 0:
        return b""
    return bytes(packed)


def color_rle_bytes(pixel_count: int, color: int = 0xF800, swap_rb: bool = False) -> bytes:
    """Build a default RigExpert RLE screenshot filled with one RGB565 color."""
    del swap_rb
    out = bytearray()
    left = pixel_count
    while left:
        quantity = min(255, left)
        out.append((color >> 8) & 0xFF)
        out.append(color & 0xFF)
        out.append(quantity)
        left -= quantity
    return bytes(out)


def place_mono_columns(pixels: list[bytes], width: int, height: int) -> bytes:
    """Turn column-major mono pixels into a row-major RGB image."""
    if len(pixels) < width * height:
        raise TinySAError("The monochrome screenshot is incomplete.")
    rgb = bytearray(width * height * 3)
    index = 0
    for x in range(width):
        for y in range(height):
            dest = (y * width + x) * 3
            rgb[dest : dest + 3] = pixels[index]
            index += 1
    return bytes(rgb)
