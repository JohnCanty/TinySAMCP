"""Write-tool permissions. Every permission starts off."""

from __future__ import annotations

WRITE_TOOLS: tuple[dict[str, str], ...] = (
    {
        "name": "set_sweep",
        "label": "Set sweep",
        "description": "Set sweep start, stop, and optional point count.",
    },
    {
        "name": "set_rbw",
        "label": "Set RBW",
        "description": "Set resolution bandwidth, including auto.",
    },
    {
        "name": "set_marker",
        "label": "Set marker",
        "description": "Turn a marker on or off, or move it.",
    },
    {
        "name": "set_trace_settings",
        "label": "Set trace settings",
        "description": "Set trace unit, scale, or reference level.",
    },
    {
        "name": "pause_sweep",
        "label": "Pause sweep",
        "description": "Pause the analyzer sweep.",
    },
    {
        "name": "resume_sweep",
        "label": "Resume sweep",
        "description": "Resume the analyzer sweep.",
    },
)

def _nanovna_write_tools() -> tuple[dict[str, str], ...]:
    from tinysamcp.nanovna_writes import _WRITE_SPECS

    return _WRITE_SPECS


WRITE_TOOL_NAMES = tuple(item["name"] for item in WRITE_TOOLS) + tuple(
    item["name"] for item in _nanovna_write_tools()
)
TINYSA_WRITE_NAMES = tuple(item["name"] for item in WRITE_TOOLS)


def default_write_permissions() -> dict[str, bool]:
    return {name: False for name in WRITE_TOOL_NAMES}


def permission_label(name: str) -> str:
    for item in WRITE_TOOLS + _nanovna_write_tools():
        if item["name"] == name:
            return item["label"]
    return name
