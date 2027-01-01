import asyncio

from mcp import Client

from tinysamcp.mcp_server import build_mcp
from tinysamcp.session import AnalyzerSession


def test_mcp_lists_read_tools():
    mcp = build_mcp(AnalyzerSession())

    async def run():
        async with Client(mcp, raise_exceptions=True) as client:
            listed = await client.list_tools()
            names = [tool.name for tool in listed.tools]
            for expected in (
                "connect",
                "identify",
                "read_trace",
                "capture_screenshot",
                "read_device_info",
                "read_sweep",
                "connection_status",
            ):
                assert expected in names
            for expected in (
                "set_sweep",
                "set_rbw",
                "set_marker",
                "set_trace_settings",
                "pause_sweep",
                "resume_sweep",
            ):
                assert expected in names
            listed_by_name = {tool.name: tool for tool in listed.tools}
            for write_name in (
                "set_sweep",
                "set_rbw",
                "set_marker",
                "set_trace_settings",
                "pause_sweep",
                "resume_sweep",
            ):
                annotations = listed_by_name[write_name].annotations
                assert annotations is not None
                assert annotations.read_only_hint is False
            status = await client.call_tool("connection_status", {})
            text = status.content[0].text
            assert "No device is connected" in text
            assert "tinySA / tinySA Ultra" in text
            assert "Ready to connect" in text
            assert '"set_sweep": false' in text
            assert '"writes_enabled": false' in text

    asyncio.run(run())


def test_mcp_reads_fake_device(fake_tinysa):
    session = AnalyzerSession()
    mcp = build_mcp(session)

    async def run():
        async with Client(mcp, raise_exceptions=True) as client:
            connected = await client.call_tool("connect", {"port": fake_tinysa.path})
            assert connected.is_error is False
            identified = await client.call_tool("identify", {})
            assert "tinySA" in identified.content[0].text
            trace = await client.call_tool("read_trace", {"which": 2})
            assert "Peak:" in trace.content[0].text
            shot = await client.call_tool("capture_screenshot", {})
            assert shot.is_error is False
            kinds = [block.type for block in shot.content]
            assert "image" in kinds
            assert "320" in shot.content[0].text
            await client.call_tool("disconnect", {})

    try:
        asyncio.run(run())
    finally:
        session.disconnect()
