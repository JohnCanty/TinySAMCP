"""MCP tools an AI can call to inspect a tinySA and, when permitted, change settings."""

from __future__ import annotations

import functools
import inspect
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities.types import Image
from mcp.types import ToolAnnotations
from pydantic import Field

from tinysamcp import __version__
from tinysamcp.backend import Backend, choose_backend
from tinysamcp.errors import TinySAError
from tinysamcp.format import dumps, format_trace
from tinysamcp.session import SESSION, AnalyzerSession

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False, idempotent_hint=True)
CONNECT = ToolAnnotations(read_only_hint=False, open_world_hint=False, idempotent_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, open_world_hint=False, idempotent_hint=False)

INSTRUCTIONS = """
TinySAMCP talks to the device selected on the TinySAMCP page: tinySA / tinySA Ultra,
tinySA EasySA, NanoVNA Factory Firmware, NanoVNA DipStick / DipStick Lite, NanoVNA NanoVNApe,
RigExpert (Default Firmware), or RigExpert (MATCHDAY Firmware).
Call connection_status first. It reports the selected device. If nothing is
connected, call list_serial_ports, then connect. USB ID alone does not identify
the radio. connect reads the version and info banners and refuses the connection
when a different listed device answers. Read tools do not change sweep settings.
A tool with no confirmed command on the selected device says so and sends nothing.
Write tools start disabled. They change the radio only after the user turns that
permission on from the TinySAMCP page, and only when that firmware command is
confirmed. connection_status reports which write permissions are on.
Experimental AA-55 packed serial is used only on RigExpert Default Firmware,
and only after VER shows AA-55 firmware above 125. That read returns R and X.
It still needs a real AA-55. MATCHDAY does not use the packed protocol.
""".strip()


def build_mcp(backend: Backend | None = None) -> MCPServer:
    mcp = MCPServer(
        "TinySAMCP",
        title="TinySAMCP",
        description="Read the selected tinySA, EasySA, NanoVNA, or RigExpert over USB through MCP, and change settings only after the user enables each write permission.",
        instructions=INSTRUCTIONS,
        version=__version__,
        log_level="WARNING",
    )
    state: dict[str, Backend | None] = {"backend": backend}

    def current() -> Backend:
        if state["backend"] is None:
            state["backend"] = choose_backend()
        return state["backend"]  # type: ignore[return-value]

    _install_ai_request_logging(mcp, current)

    def run(fn_name: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(current(), fn_name)(*args, **kwargs)
        except TinySAError as exc:
            raise ToolError(str(exc)) from exc
        except RuntimeError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(annotations=READ)
    def connection_status() -> str:
        """Report connection state, the selected device, serial ports, and which write permissions are on."""
        return dumps(run("snapshot"))

    @mcp.tool(annotations=READ)
    def list_serial_ports() -> str:
        """List serial ports and mark the ones that look like a tinySA."""
        return dumps({"ports": run("list_ports")})

    @mcp.tool(annotations=CONNECT)
    def connect(
        port: Annotated[
            str | None,
            Field(description="Serial device path, for example /dev/ttyACM0. Omit to auto-select."),
        ] = None,
    ) -> str:
        """Open the USB serial port and identify the analyzer. Does not change measurement settings."""
        return dumps(run("connect", port))

    @mcp.tool(annotations=CONNECT)
    def disconnect() -> str:
        """Close the USB serial connection."""
        return dumps(run("disconnect"))

    @mcp.tool(annotations=READ)
    def identify() -> str:
        """Read the firmware banner and check it against the device selected on the page."""
        return dumps(run("identify"))

    @mcp.tool(annotations=READ)
    def read_device_info() -> str:
        """Read model, firmware, hardware info, battery voltage, and sweep status."""
        return dumps(run("device_info"))

    @mcp.tool(annotations=READ)
    def read_sweep() -> str:
        """Read the current sweep start, stop, and point count. Does not change the sweep."""
        return dumps(run("read_sweep"))

    @mcp.tool(annotations=READ)
    def read_trace_settings() -> str:
        """Read trace unit, scale, and reference level. Does not change trace settings."""
        return dumps(run("read_trace_settings"))

    @mcp.tool(annotations=READ)
    def read_rbw() -> str:
        """Read the current resolution bandwidth. Does not change RBW."""
        return dumps(run("read_rbw"))

    @mcp.tool(annotations=READ)
    def read_frequencies() -> str:
        """Read the frequencies of the last sweep."""
        return dumps(run("read_frequencies"))

    @mcp.tool(annotations=READ)
    def read_trace(
        which: Annotated[
            int,
            Field(description="0 = temp trace, 1 = stored trace, 2 = live measurement.", ge=0, le=2),
        ] = 2,
    ) -> str:
        """Read frequencies and levels, or NanoVNA S11/S21 magnitude. Does not change measurement settings. Experimental AA-55 packed serial returns R and X from 14-character lines."""
        return format_trace(run("read_trace", which))

    @mcp.tool(annotations=READ)
    def read_status() -> str:
        """Read whether the analyzer sweep is paused or running."""
        return dumps(run("read_status"))

    @mcp.tool(annotations=READ)
    def read_markers() -> str:
        """Read marker positions and levels. Does not move markers."""
        return dumps(run("read_markers"))

    @mcp.tool(annotations=READ)
    def read_battery() -> str:
        """Read the analyzer battery voltage."""
        return dumps(run("read_battery"))

    @mcp.tool(annotations=READ)
    def list_device_commands() -> str:
        """Ask the analyzer for its help text listing firmware commands."""
        return dumps(run("list_device_commands"))

    @mcp.tool(annotations=READ, structured_output=False)
    def capture_screenshot():
        """Read the analyzer screen and return a PNG image. This is a read and does not change settings."""
        import base64

        payload = run("capture_screenshot")
        png = base64.b64decode(payload["png_base64"])
        summary = {
            key: payload[key]
            for key in ("port", "profile", "model", "command", "format", "width", "height", "mime_type")
            if key in payload
        }
        if payload.get("rotated"):
            summary["rotated"] = True
        return [dumps(summary), Image(data=png, format="png")]

    @mcp.tool(annotations=WRITE)
    def set_sweep(
        start: Annotated[
            str | float,
            Field(description="Sweep start frequency in Hz, or a tinySA token such as 100M."),
        ],
        stop: Annotated[
            str | float,
            Field(description="Sweep stop frequency in Hz, or a tinySA token such as 200M."),
        ],
        points: Annotated[
            int | None,
            Field(description="Optional sweep point count.", ge=1, le=450),
        ] = None,
    ) -> str:
        """Set sweep start, stop, and optional point count. Needs the set_sweep permission."""
        return dumps(run("set_sweep", start, stop, points))

    @mcp.tool(annotations=WRITE)
    def set_rbw(
        value: Annotated[
            str | float,
            Field(description="RBW in kHz, or auto."),
        ],
    ) -> str:
        """Set resolution bandwidth, including auto. Needs the set_rbw permission."""
        return dumps(run("set_rbw", value))

    @mcp.tool(annotations=WRITE)
    def set_marker(
        marker_id: Annotated[int, Field(description="Marker number. tinySA and factory NanoVNA use 1 to 4. NanoVNA-D firmware uses 1 to 8.", ge=1, le=8)],
        action: Annotated[
            str,
            Field(description="on, off, peak, frequency, index, a frequency token, or a point index."),
        ],
        value: Annotated[
            str | float | None,
            Field(description="Frequency or point index when action is frequency or index."),
        ] = None,
    ) -> str:
        """Set or move a marker with the firmware marker command. Needs the set_marker permission."""
        return dumps(run("set_marker", marker_id, action, value))

    @mcp.tool(annotations=WRITE)
    def set_trace_settings(
        unit: Annotated[
            str | None,
            Field(description="Trace unit: dBm, dBmV, dBuV, RAW, V, Vpp, W, or dBV."),
        ] = None,
        scale: Annotated[
            str | float | None,
            Field(description="Trace scale value, or auto."),
        ] = None,
        reflevel: Annotated[
            str | float | None,
            Field(description="Reference level, or auto."),
        ] = None,
    ) -> str:
        """Set trace unit, scale, or reference level. Needs the set_trace_settings permission."""
        return dumps(run("set_trace_settings", unit, scale, reflevel))

    @mcp.tool(annotations=WRITE)
    def pause_sweep() -> str:
        """Pause the sweep. Needs the pause_sweep permission."""
        return dumps(run("pause_sweep"))

    @mcp.tool(annotations=WRITE)
    def resume_sweep() -> str:
        """Resume the sweep. Needs the resume_sweep permission."""
        return dumps(run("resume_sweep"))

    from tinysamcp.nanovna_writes import _WRITE_SPECS

    for spec in _WRITE_SPECS:
        _register_nanovna_write(mcp, run, spec["name"], spec["description"])

    return mcp


def _install_ai_request_logging(mcp: MCPServer, current: Any) -> None:
    original = mcp.tool

    def tool(*args: Any, **kwargs: Any):
        register = original(*args, **kwargs)
        explicit = kwargs.get("name")
        if explicit is None and args and isinstance(args[0], str):
            explicit = args[0]

        def decorator(fn):
            tool_name = explicit or fn.__name__

            @functools.wraps(fn)
            def wrapped(*fn_args: Any, **fn_kwargs: Any):
                _log_ai_request(current, tool_name, fn, fn_args, fn_kwargs)
                return fn(*fn_args, **fn_kwargs)

            wrapped.__signature__ = inspect.signature(fn)  # type: ignore[attr-defined]
            return register(wrapped)

        return decorator

    mcp.tool = tool  # type: ignore[method-assign]


def _log_ai_request(current: Any, tool: str, fn: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
    try:
        bound = inspect.signature(fn).bind_partial(*args, **kwargs)
        bound.apply_defaults()
        arguments = {key: value for key, value in bound.arguments.items()}
    except TypeError:
        arguments = {"args": list(args), "kwargs": kwargs}
    backend = current()
    logger = getattr(backend, "log_ai_request", None)
    if callable(logger):
        logger(tool, arguments)


def _register_nanovna_write(mcp: MCPServer, run: Any, name: str, description: str) -> None:
    @mcp.tool(name=name, annotations=WRITE)
    def nanovna_write(
        arguments: Annotated[
            str,
            Field(description="Firmware arguments for this write, without the command name."),
        ] = "",
    ) -> str:
        return dumps(run("run_nanovna_write", name, arguments))

    nanovna_write.__doc__ = (
        f"{description} Needs the {name} permission. "
        "Sends nothing when that permission is off or this firmware does not have the command."
    )


def run_stdio(session: AnalyzerSession | None = None) -> None:
    backend = choose_backend(session or SESSION)
    build_mcp(backend).run()
