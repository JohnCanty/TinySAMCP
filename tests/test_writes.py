import asyncio

import pytest
from mcp import Client

from tinysamcp.errors import TinySAError, WriteDisabledError
from tinysamcp.mcp_server import build_mcp
from tinysamcp.permissions import TINYSA_WRITE_NAMES
from tinysamcp.session import AnalyzerSession
from starlette.testclient import TestClient
from tinysamcp.web import create_app


def test_default_write_permissions_are_off(session: AnalyzerSession):
    permissions = session.write_permissions()["write_permissions"]
    assert set(permissions) == set(TINYSA_WRITE_NAMES)
    assert all(enabled is False for enabled in permissions.values())


def test_write_refused_while_permission_off(session: AnalyzerSession, fake_tinysa):
    session.connect(fake_tinysa.path)
    before = session.read_sweep()["sweep_text"]
    commands_before = list(fake_tinysa.commands)
    with pytest.raises(WriteDisabledError) as caught:
        session.set_sweep(150_000_000, 250_000_000, 5)
    assert "set_sweep" in str(caught.value)
    assert "Nothing was sent to the radio" in str(caught.value)
    assert session.read_sweep()["sweep_text"] == before
    assert fake_tinysa.start_hz == 100_000_000
    assert fake_tinysa.stop_hz == 200_000_000
    assert not any(command.startswith("sweep ") for command in fake_tinysa.commands[len(commands_before) :])


def test_enabled_write_changes_fake_and_later_read(session: AnalyzerSession, fake_tinysa):
    session.connect(fake_tinysa.path)
    session.set_write_permission("set_sweep", True)
    session.set_sweep(150_000_000, 250_000_000, 5)
    sweep = session.read_sweep()["sweep_text"]
    assert "150000000" in sweep
    assert "250000000" in sweep
    assert fake_tinysa.start_hz == 150_000_000

    session.set_write_permission("set_rbw", True)
    session.set_rbw(30)
    rbw = session.read_rbw()
    assert rbw["rbw_hz"] == 30000.0

    session.set_write_permission("set_marker", True)
    session.set_marker(1, "frequency", 175_000_000)
    markers = session.read_markers()["marker_text"]
    assert "175000000" in markers

    session.set_write_permission("set_trace_settings", True)
    session.set_trace_settings(unit="dBuV")
    assert session.read_trace_settings()["unit"] == "dBuV"

    session.set_write_permission("pause_sweep", True)
    session.pause_sweep()
    assert "Paused" in session.read_status()["status_text"]

    session.set_write_permission("resume_sweep", True)
    session.resume_sweep()
    assert "Paused" not in session.read_status()["status_text"]


def test_enable_all_and_disable_all(session: AnalyzerSession):
    enabled = session.set_all_write_permissions(True)["write_permissions"]
    assert all(enabled.values())
    disabled = session.set_all_write_permissions(False)["write_permissions"]
    assert all(value is False for value in disabled.values())


def test_one_permission_does_not_unlock_another(session: AnalyzerSession, fake_tinysa):
    session.connect(fake_tinysa.path)
    session.set_write_permission("set_sweep", True)
    session.set_sweep(110_000_000, 190_000_000)
    with pytest.raises(WriteDisabledError):
        session.set_rbw("auto")
    assert fake_tinysa.rbw_khz == 850.0


def test_link_still_refuses_writes_without_permission_flag(session: AnalyzerSession, fake_tinysa):
    session.connect(fake_tinysa.path)
    with pytest.raises(TinySAError) as caught:
        session._link.command("sweep 150000000 250000000")
    assert "Refusing to send" in str(caught.value)
    assert fake_tinysa.start_hz == 100_000_000


def test_mcp_write_refused_then_allowed(fake_tinysa):
    session = AnalyzerSession()
    mcp = build_mcp(session)

    async def run():
        async with Client(mcp, raise_exceptions=False) as client:
            await client.call_tool("connect", {"port": fake_tinysa.path})
            refused = await client.call_tool(
                "set_sweep",
                {"start": 150000000, "stop": 250000000, "points": 5},
            )
            assert refused.is_error is True
            assert fake_tinysa.start_hz == 100_000_000
            session.set_write_permission("set_sweep", True)
            allowed = await client.call_tool(
                "set_sweep",
                {"start": 150000000, "stop": 250000000, "points": 5},
            )
            assert allowed.is_error is False
            sweep = await client.call_tool("read_sweep", {})
            assert "150000000" in sweep.content[0].text
            await client.call_tool("disconnect", {})

    try:
        asyncio.run(run())
    finally:
        session.disconnect()


def test_web_permission_controls(fake_tinysa):
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        status = client.get("/api/status").json()
        assert all(value is False for value in status["write_permissions"].values())
        client.post("/api/connect", json={"port": fake_tinysa.path})
        refused = client.post(
            "/api/sweep",
            json={"start": 150000000, "stop": 250000000, "points": 5},
        )
        assert refused.status_code == 400
        assert fake_tinysa.start_hz == 100_000_000
        enabled = client.post("/api/permissions", json={"name": "set_sweep", "enabled": True})
        assert enabled.json()["write_permissions"]["set_sweep"] is True
        assert enabled.json()["write_permissions"]["set_rbw"] is False
        changed = client.post(
            "/api/sweep",
            json={"start": 150000000, "stop": 250000000, "points": 5},
        )
        assert changed.status_code == 200
        sweep = client.get("/api/sweep").json()["sweep_text"]
        assert "150000000" in sweep
        all_on = client.post("/api/permissions", json={"all": True}).json()["write_permissions"]
        assert all(all_on.values())
        all_off = client.post("/api/permissions", json={"all": False}).json()["write_permissions"]
        assert all(value is False for value in all_off.values())
        client.post("/api/disconnect", json={})
    session.disconnect()
