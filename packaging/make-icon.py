#!/usr/bin/env python3
"""Write a small PNG icon without extra image libraries."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path: Path, size: int = 256) -> None:
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # Dark panel with a lime square in the middle.
            if 48 <= x < 208 and 48 <= y < 208:
                row.extend((214, 255, 75))
            else:
                row.extend((16, 20, 15))
        rows.append(bytes(row))
    raw = b"".join(rows)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


if __name__ == "__main__":
    import sys

    write_png(Path(sys.argv[1] if len(sys.argv) > 1 else "tinysamcp.png"))
