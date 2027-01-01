"""Local status page and JSON API sharing the analyzer session."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response

from tinysamcp import __version__
from tinysamcp.errors import TinySAError
from tinysamcp.mcp_server import build_mcp
from tinysamcp.session import SESSION, AnalyzerSession

STATIC = Path(__file__).resolve().parent / "static"


def create_app(session: AnalyzerSession | None = None):
    session = session or SESSION
    mcp = build_mcp(session)

    def api(handler: Callable[..., Any]):
        async def endpoint(request: Request) -> Response:
            try:
                if request.method == "POST":
                    body = {}
                    raw = await request.body()
                    if raw:
                        body = json.loads(raw.decode("utf-8"))
                    result = handler(body)
                else:
                    result = handler(request)
                if isinstance(result, list):
                    result = {"ports": result}
                return JSONResponse(result)
            except TinySAError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except json.JSONDecodeError:
                return JSONResponse({"error": "Request body must be JSON."}, status_code=400)
            except Exception as exc:
                return JSONResponse({"error": str(exc)}, status_code=500)

        return endpoint

    @mcp.custom_route("/", methods=["GET"])
    async def index(request: Request) -> Response:
        page = STATIC / "index.html"
        if page.exists():
            return FileResponse(page)
        return HTMLResponse("<p>TinySAMCP</p>")

    @mcp.custom_route("/static/style.css", methods=["GET"])
    async def style(request: Request) -> Response:
        return FileResponse(STATIC / "style.css", media_type="text/css")

    @mcp.custom_route("/static/app.js", methods=["GET"])
    async def script(request: Request) -> Response:
        return FileResponse(STATIC / "app.js", media_type="text/javascript")

    @mcp.custom_route("/static/ni6v-logo.png", methods=["GET"])
    async def callsign_logo(request: Request) -> Response:
        return FileResponse(STATIC / "ni6v-logo.png", media_type="image/png")

    @mcp.custom_route("/static/ni6v-logo-grayscale.png", methods=["GET"])
    async def callsign_logo_grayscale(request: Request) -> Response:
        return FileResponse(STATIC / "ni6v-logo-grayscale.png", media_type="image/png")

    @mcp.custom_route("/api/health", methods=["GET"])
    async def health(request: Request) -> Response:
        return JSONResponse({"ok": True, "name": "TinySAMCP", "version": __version__})

    mcp.custom_route("/api/status", methods=["GET"])(api(lambda request: session.snapshot()))
    mcp.custom_route("/api/ports", methods=["GET"])(api(lambda request: session.list_ports()))
    mcp.custom_route("/api/identify", methods=["GET"])(api(lambda request: session.identify()))
    mcp.custom_route("/api/device", methods=["GET"])(api(lambda request: session.device_info()))
    mcp.custom_route("/api/sweep", methods=["GET"])(api(lambda request: session.read_sweep()))
    mcp.custom_route("/api/trace-settings", methods=["GET"])(
        api(lambda request: session.read_trace_settings())
    )
    mcp.custom_route("/api/rbw", methods=["GET"])(api(lambda request: session.read_rbw()))
    mcp.custom_route("/api/frequencies", methods=["GET"])(
        api(lambda request: session.read_frequencies())
    )
    mcp.custom_route("/api/device-status", methods=["GET"])(api(lambda request: session.read_status()))
    mcp.custom_route("/api/markers", methods=["GET"])(api(lambda request: session.read_markers()))
    mcp.custom_route("/api/battery", methods=["GET"])(api(lambda request: session.read_battery()))
    mcp.custom_route("/api/help", methods=["GET"])(api(lambda request: session.list_device_commands()))
    mcp.custom_route("/api/screenshot", methods=["GET"])(api(lambda request: session.capture_screenshot()))

    @mcp.custom_route("/api/screenshot.png", methods=["GET"])
    async def screenshot_png(request: Request) -> Response:
        try:
            png = session.last_screenshot_png()
        except TinySAError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=500)
        return Response(png, media_type="image/png")

    def read_trace(request: Request) -> dict[str, Any]:
        which = int(request.query_params.get("which", "2"))
        return session.read_trace(which)

    mcp.custom_route("/api/trace", methods=["GET"])(api(read_trace))

    def connect(body: dict[str, Any]) -> dict[str, Any]:
        port = body.get("port") or None
        identity = session.connect(port)
        snap = session.snapshot()
        snap["identity"] = identity
        return snap

    def disconnect(body: dict[str, Any]) -> dict[str, Any]:
        return session.disconnect()

    def select_device(body: dict[str, Any]) -> dict[str, Any]:
        profile = body.get("profile")
        if not profile:
            raise TinySAError("Pass a device profile.")
        return session.set_device_profile(str(profile))

    mcp.custom_route("/api/device-profile", methods=["POST"])(api(select_device))
    mcp.custom_route("/api/connect", methods=["POST"])(api(connect))
    mcp.custom_route("/api/disconnect", methods=["POST"])(api(disconnect))
    mcp.custom_route("/api/permissions", methods=["GET"])(
        api(lambda request: session.write_permissions())
    )

    def update_permissions(body: dict[str, Any]) -> dict[str, Any]:
        if "all" in body:
            return session.set_all_write_permissions(bool(body["all"]))
        name = body.get("name")
        if not name:
            raise TinySAError("Pass a write permission name, or all=true/false.")
        if "enabled" not in body:
            raise TinySAError("Pass enabled true or false.")
        return session.set_write_permission(str(name), bool(body["enabled"]))

    def set_sweep(body: dict[str, Any]) -> dict[str, Any]:
        points = body.get("points")
        return session.set_sweep(body.get("start"), body.get("stop"), points)

    def set_rbw(body: dict[str, Any]) -> dict[str, Any]:
        if "value" not in body:
            raise TinySAError("Pass an RBW value, or auto.")
        return session.set_rbw(body["value"])

    def set_marker(body: dict[str, Any]) -> dict[str, Any]:
        marker_id = int(body.get("id", 0))
        return session.set_marker(marker_id, str(body.get("action", "")), body.get("value"))

    def set_trace_settings(body: dict[str, Any]) -> dict[str, Any]:
        return session.set_trace_settings(
            unit=body.get("unit"),
            scale=body.get("scale"),
            reflevel=body.get("reflevel"),
        )

    mcp.custom_route("/api/permissions", methods=["POST"])(api(update_permissions))
    mcp.custom_route("/api/sweep", methods=["POST"])(api(set_sweep))
    mcp.custom_route("/api/rbw", methods=["POST"])(api(set_rbw))
    mcp.custom_route("/api/markers", methods=["POST"])(api(set_marker))
    mcp.custom_route("/api/trace-settings", methods=["POST"])(api(set_trace_settings))
    mcp.custom_route("/api/pause", methods=["POST"])(api(lambda body: session.pause_sweep()))
    mcp.custom_route("/api/resume", methods=["POST"])(api(lambda body: session.resume_sweep()))

    def nanovna_write(body: dict[str, Any]) -> dict[str, Any]:
        name = body.get("name")
        if not name:
            raise TinySAError("Pass a NanoVNA write name.")
        return session.run_nanovna_write(str(name), str(body.get("arguments") or ""))

    mcp.custom_route("/api/nanovna-write", methods=["POST"])(api(nanovna_write))

    mcp.custom_route("/api/tools", methods=["GET"])(api(lambda request: session.listed_commands()))
    mcp.custom_route("/api/logging", methods=["GET"])(api(lambda request: session.logging_settings()))

    def update_logging(body: dict[str, Any]) -> dict[str, Any]:
        return session.set_logging(body)

    def record_ai_request(body: dict[str, Any]) -> dict[str, Any]:
        tool = str(body.get("tool") or "")
        arguments = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
        session.log_ai_request(tool, arguments, raw=body.get("raw"))
        return {"ok": True}

    mcp.custom_route("/api/logging", methods=["POST"])(api(update_logging))
    mcp.custom_route("/api/logging/ai-request", methods=["POST"])(api(record_ai_request))

    app = mcp.streamable_http_app()
    app.add_middleware(_AIRequestLogMiddleware, session=session)
    app.state.tinysamcp_mcp = mcp
    app.state.tinysamcp_session = session
    return app


class _AIRequestLogMiddleware:
    """Record the raw MCP HTTP body when full logging is on."""

    def __init__(self, app, session: AnalyzerSession) -> None:
        self.app = app
        self.session = session

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or ""
        if path != "/mcp" and not path.startswith("/mcp/"):
            await self.app(scope, receive, send)
            return
        chunks: list[bytes] = []

        async def receive_wrapper():
            message = await receive()
            if message["type"] == "http.request":
                chunks.append(message.get("body") or b"")
                if not message.get("more_body"):
                    body = b"".join(chunks).decode("utf-8", errors="replace")
                    if body:
                        self.session.log_ai_raw(body)
            return message

        await self.app(scope, receive_wrapper, send)
