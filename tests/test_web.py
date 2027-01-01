from starlette.testclient import TestClient

from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app


def test_page_reports_ready_without_radio():
    app = create_app(AnalyzerSession())
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "TinySAMCP" in page.text
        status = client.get("/api/status").json()
        assert status["connected"] is False
        assert status["message"] == "No device is connected. Selected device: tinySA / tinySA Ultra. Ready to connect."
        assert "tinySA / tinySA Ultra" in page.text
        assert "tinySA (EasySA)" in page.text
        assert "NanoVNA (Factory Firmware)" in page.text
        assert "NanoVNA (DipStick / DipStick Lite)" in page.text
        assert "NanoVNA (NanoVNApe)" in page.text
        assert "RigExpert (Default Firmware)" in page.text
        assert "RigExpert (MATCHDAY Firmware)" in page.text
        tools_payload = client.get("/api/tools").json()
        tools = tools_payload["tools"]
        names = [item["name"] for item in tools]
        assert "read_trace" in names
        assert "connect" in names
        assert "set_sweep" in names
        assert "read_rbw" in names
        assert "rbw" in [item["command"] for item in tools_payload["commands"]]
        assert "Commands for the selected firmware" in page.text
        assert "Enable all" in page.text
        assert "Disable all" in page.text
        assert "Logging is off" in page.text
        assert "Full logging mode" in page.text
        assert status["logging"]["enabled"] is False
        permissions = status["write_permissions"]
        assert permissions
        assert all(enabled is False for enabled in permissions.values())
        assert "NI6V callsign logo" in page.text
        assert "/static/ni6v-logo.png" in page.text
        assert "Grayscale" in page.text
        assert "NI6V colors" in page.text
        assert "Inspired by Coffee and Ham Radios and TheSmokinApe" in page.text
        logo = client.get("/static/ni6v-logo.png")
        assert logo.status_code == 200
        assert logo.headers["content-type"].startswith("image/png")
        assert logo.content[:8] == b"\x89PNG\r\n\x1a\n"
        gray_logo = client.get("/static/ni6v-logo-grayscale.png")
        assert gray_logo.status_code == 200
        assert gray_logo.headers["content-type"].startswith("image/png")
        assert gray_logo.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert "/static/ni6v-logo-grayscale.png" in page.text
        css = client.get("/static/style.css")
        assert css.status_code == 200
        assert 'data-theme="grayscale"' in css.text
        script = client.get("/static/app.js")
        assert script.status_code == 200
        assert "tinysamcp-theme" in script.text


def test_web_connect_to_fake_device(fake_tinysa):
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        connected = client.post("/api/connect", json={"port": fake_tinysa.path})
        assert connected.status_code == 200
        body = connected.json()
        assert body["connected"] is True
        trace = client.get("/api/trace?which=2").json()
        assert trace["count"] == 5
        client.post("/api/disconnect", json={})
    session.disconnect()
