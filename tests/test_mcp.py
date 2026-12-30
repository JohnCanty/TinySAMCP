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
                "read_device_info",
                "read_sweep",
                "connection_status",
            ):
                assert expected in names
            assert "pause" not in names
            assert "set_sweep" not in names
            status = await client.call_tool("connection_status", {})
            text = status.content[0].text
            assert "No tinySA is connected" in text
            assert "Ready to connect" in text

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
            await client.call_tool("disconnect", {})

    try:
        asyncio.run(run())
    finally:
        session.disconnect()
