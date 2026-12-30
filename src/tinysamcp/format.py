"""Turn analyzer readings into text an MCP client can read."""

from __future__ import annotations

import json
from typing import Any


def dumps(payload: Any) -> str:
    return json.dumps(payload, indent=2, sort_keys=True)


def format_trace(payload: dict[str, Any], limit: int = 40) -> str:
    freqs = payload.get("frequencies_hz") or []
    levels = payload.get("levels") or []
    unit = payload.get("unit") or "level"
    lines = [
        f"Trace {payload.get('trace')} on {payload.get('port')}: "
        f"{payload.get('count')} points, unit {unit}."
    ]
    peak = payload.get("peak")
    if peak:
        lines.append(
            f"Peak: {peak['level']} {unit} at {peak['frequency_hz']} Hz "
            f"(index {int(peak['index'])})."
        )
    shown = min(limit, len(levels), len(freqs) if freqs else len(levels))
    if shown:
        lines.append("First points:")
        for i in range(shown):
            freq = freqs[i] if i < len(freqs) else None
            if freq is None:
                lines.append(f"  [{i}] {levels[i]}")
            else:
                lines.append(f"  [{i}] {freq} Hz  {levels[i]}")
        if payload.get("count", 0) > shown:
            lines.append(f"  … {payload['count'] - shown} more points omitted.")
    lines.append("")
    lines.append(dumps({k: payload[k] for k in payload if k != "raw_data"}))
    return "\n".join(lines)
