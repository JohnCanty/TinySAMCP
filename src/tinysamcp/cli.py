"""Command-line entry for TinySAMCP."""

from __future__ import annotations

import argparse
import sys

from tinysamcp import __version__
from tinysamcp.backend import DEFAULT_HOST, DEFAULT_PORT


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="tinysamcp",
        description="Connect the selected tinySA, EasySA, NanoVNA, or RigExpert over USB and expose it to an AI through MCP.",
    )
    parser.add_argument("--version", action="version", version=f"TinySAMCP {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Start the local page, JSON API, and MCP HTTP endpoint.")
    serve.add_argument("--host", default=DEFAULT_HOST)
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)

    sub.add_parser("mcp", help="Run the MCP server on stdio for an AI client.")
    sub.add_parser("ports", help="List serial ports.")

    args = parser.parse_args(argv)
    command = args.command or "serve"

    if command == "serve":
        host = getattr(args, "host", DEFAULT_HOST)
        port = getattr(args, "port", DEFAULT_PORT)
        run_serve(host, port)
        return
    if command == "mcp":
        from tinysamcp.mcp_server import run_stdio

        run_stdio()
        return
    if command == "ports":
        from tinysamcp.ports import list_serial_ports

        ports = list_serial_ports()
        if not ports:
            print("No serial ports found.")
            return
        for item in ports:
            mark = "tinySA?" if item.likely_tinysa else "serial"
            print(f"{item.device}\t{mark}\t{item.description}")
        return
    parser.print_help()
    sys.exit(2)


def run_serve(host: str, port: int) -> None:
    import uvicorn

    from tinysamcp.web import create_app

    print(f"TinySAMCP {__version__}", flush=True)
    print(f"Status page:  http://{host}:{port}/", flush=True)
    print(f"MCP endpoint: http://{host}:{port}/mcp", flush=True)
    print("No device is connected until you choose one and connect from the page or an MCP client.", flush=True)
    uvicorn.run(create_app(), host=host, port=port, log_level="info")
