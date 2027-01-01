import asyncio
import json
import socket
import threading
from pathlib import Path

from mcp import Client
from starlette.testclient import TestClient

from tinysamcp.mcp_server import build_mcp
from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app


def _read_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))
    return events


def test_logging_defaults_off_and_page_shows_controls():
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Logging is off" in page.text
        assert "Enable logging" in page.text
        assert "Full logging mode" in page.text
        assert "Write to a file" in page.text
        assert "Remote syslog" in page.text
        assert 'id="logEnabled"' in page.text
        assert "checked" not in page.text.split('id="logEnabled"', 1)[1].split(">", 1)[0]
        status = client.get("/api/status").json()
        logging = status["logging"]
        assert logging["enabled"] is False
        assert logging["full"] is False
        assert logging["dest_file"] is False
        assert logging["dest_syslog"] is False
        api = client.get("/api/logging").json()
        assert api["enabled"] is False
        tools = client.get("/api/tools").json()["tools"]
        names = [item["name"] for item in tools]
        assert "enable_logging" not in names
        assert "set_logging" not in names
        assert all("log" not in name for name in names)


def test_logging_off_does_not_write_a_file(fake_tinysa, tmp_path):
    log_path = tmp_path / "off.log"
    session = AnalyzerSession()
    session.set_logging({"file_path": str(log_path), "dest_file": True, "full": True})
    assert session.logging_settings()["enabled"] is False
    session.connect(fake_tinysa.path)
    session.read_sweep()
    session.disconnect()
    assert not log_path.exists()


def test_file_logging_records_device_traffic(fake_tinysa, tmp_path):
    log_path = tmp_path / "file.log"
    session = AnalyzerSession()
    session.set_logging(
        {
            "enabled": True,
            "full": False,
            "dest_file": True,
            "file_path": str(log_path),
        }
    )
    session.connect(fake_tinysa.path)
    session.read_sweep()
    session.disconnect()
    events = _read_events(log_path)
    kinds = [event["kind"] for event in events]
    assert "device_sent" in kinds
    assert "device_reply" in kinds
    commands = [event.get("command") for event in events]
    assert "sweep" in commands
    assert "version" in commands


def test_full_mode_records_ai_request_command_and_reply(fake_tinysa, tmp_path):
    log_path = tmp_path / "full.log"
    session = AnalyzerSession()
    session.set_logging(
        {
            "enabled": True,
            "full": True,
            "dest_file": True,
            "file_path": str(log_path),
        }
    )
    mcp = build_mcp(session)

    async def run():
        async with Client(mcp, raise_exceptions=True) as client:
            connected = await client.call_tool("connect", {"port": fake_tinysa.path})
            assert connected.is_error is False
            sweep = await client.call_tool("read_sweep", {})
            assert sweep.is_error is False
            await client.call_tool("disconnect", {})

    try:
        asyncio.run(run())
    finally:
        session.disconnect()

    events = _read_events(log_path)
    ai = [event for event in events if event["kind"] == "ai_request"]
    assert any(event["request"]["tool"] == "read_sweep" for event in ai)
    read_sweep = next(event for event in ai if event["request"]["tool"] == "read_sweep")
    assert read_sweep["request"]["arguments"] == {}
    connect = next(event for event in ai if event["request"]["tool"] == "connect")
    assert connect["request"]["arguments"]["port"] == fake_tinysa.path
    sent = [event for event in events if event["kind"] == "device_sent" and event["command"] == "sweep"]
    replies = [event for event in events if event["kind"] == "device_reply" and event["command"] == "sweep"]
    assert sent
    assert replies
    sent_text = sent[0]["payload"]["text"]
    reply_text = replies[0]["payload"]["text"]
    assert sent_text.startswith("sweep")
    assert "sweep" in reply_text
    assert "100000000" in reply_text or "start" in reply_text.lower() or len(reply_text) > 0


def test_syslog_logging_sends_remote_message(fake_tinysa):
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.bind(("127.0.0.1", 0))
    receiver.settimeout(3.0)
    port = receiver.getsockname()[1]
    received: list[bytes] = []

    def collect():
        try:
            while True:
                data, _addr = receiver.recvfrom(65535)
                received.append(data)
                if len(received) >= 1:
                    break
        except socket.timeout:
            return

    thread = threading.Thread(target=collect, daemon=True)
    thread.start()
    session = AnalyzerSession()
    session.set_logging(
        {
            "enabled": True,
            "full": True,
            "dest_syslog": True,
            "syslog_host": "127.0.0.1",
            "syslog_port": port,
            "syslog_protocol": "udp",
        }
    )
    try:
        session.connect(fake_tinysa.path)
        session.read_sweep()
        thread.join(timeout=3.0)
    finally:
        session.disconnect()
        receiver.close()
    assert received
    text = received[0].decode("utf-8", errors="replace")
    assert "tinysamcp:" in text
    assert "device_sent" in text or "device_reply" in text


def test_mcp_has_no_logging_tool():
    mcp = build_mcp(AnalyzerSession())

    async def run():
        async with Client(mcp, raise_exceptions=True) as client:
            listed = await client.list_tools()
            names = [tool.name for tool in listed.tools]
            assert "enable_logging" not in names
            assert "set_logging" not in names
            assert all("logging" not in name for name in names)

    asyncio.run(run())


def test_web_logging_api_updates_settings(tmp_path):
    session = AnalyzerSession()
    app = create_app(session)
    log_path = tmp_path / "from-page.log"
    with TestClient(app) as client:
        updated = client.post(
            "/api/logging",
            json={
                "enabled": True,
                "full": True,
                "dest_file": True,
                "file_path": str(log_path),
            },
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["enabled"] is True
        assert body["full"] is True
        assert body["dest_file"] is True
        status = client.get("/api/status").json()
        assert status["logging"]["enabled"] is True
        off = client.post("/api/logging", json={"enabled": False})
        assert off.json()["enabled"] is False
