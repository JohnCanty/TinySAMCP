"""MCP tools an AI can call to inspect a tinySA."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from tinysamcp import __version__
from tinysamcp.backend import Backend, choose_backend
from tinysamcp.errors import TinySAError
from tinysamcp.format import dumps, format_trace
from tinysamcp.session import SESSION, AnalyzerSession

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False, idempotent_hint=True)
CONNECT = ToolAnnotations(read_only_hint=False, open_world_hint=False, idempotent_hint=True)

INSTRUCTIONS = """
TinySAMCP talks to a tinySA or tinySA Ultra over USB serial.
Call connection_status first. If nothing is connected, call list_serial_ports,
then connect. Read tools do not change sweep, frequency, attenuation, or trace
settings. connect only opens the port, turns off leftover screen-push from other
apps, and identifies the analyzer. There is no tool that writes measurement
settings.
""".strip()


def build_mcp(backend: Backend | None = None) -> MCPServer:
    mcp = MCPServer(
        "TinySAMCP",
        title="TinySAMCP",
        description="Read a tinySA or tinySA Ultra over USB through MCP.",
        instructions=INSTRUCTIONS,
        version=__version__,
        log_level="WARNING",
    )
    state: dict[str, Backend | None] = {"backend": backend}

    def current() -> Backend:
        if state["backend"] is None:
            state["backend"] = choose_backend()
        return state["backend"]  # type: ignore[return-value]

    def run(fn_name: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(current(), fn_name)(*args, **kwargs)
        except TinySAError as exc:
            raise ToolError(str(exc)) from exc
        except RuntimeError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(annotations=READ)
    def connection_status() -> str:
        """Report whether a tinySA is connected and list serial ports."""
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
        """Read the firmware version and decide whether this is a tinySA or tinySA Ultra."""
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
        """Read frequencies and levels from a trace. Does not change measurement settings."""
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

    return mcp


def run_stdio(session: AnalyzerSession | None = None) -> None:
    backend = choose_backend(session or SESSION)
    build_mcp(backend).run()
