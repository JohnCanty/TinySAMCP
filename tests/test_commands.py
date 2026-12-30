from starlette.testclient import TestClient

from tinysamcp.fake_device import FakeNanoVNA
from tinysamcp.profiles import command_catalog
from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app

TINYSA_ONLY = {
    "rbw",
    "status",
    "data 2",
    "read_rbw",
    "set_rbw",
    "read_status",
    "set_trace_settings",
    "rbw auto|{kHz}",
    "trace {unit}|scale|reflevel",
}


def _listed_names(payload: dict) -> set[str]:
    names = {item["name"] for item in payload["tools"]}
    names.update(item["command"] for item in payload["commands"])
    names.update(item["name"] for item in payload["write_tools"])
    return names


def _command_names(payload: dict) -> list[str]:
    return [item["command"] for item in payload["commands"]]


def test_factory_selection_does_not_return_tinysa_only_commands():
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        selected = client.post("/api/device-profile", json={"profile": "nanovna-factory"})
        assert selected.status_code == 200
        payload = client.get("/api/tools").json()
        listed = _listed_names(payload)
        assert payload["profile"] == "nanovna-factory"
        assert payload["family"] == "factory"
        for name in TINYSA_ONLY:
            assert name not in listed
        commands = _command_names(payload)
        assert "frequencies" in commands
        assert "data 0" in commands
        assert "data 1" in commands
        assert "sweep {start} {stop}" in commands
        assert "refresh off" not in commands
        assert "scan {start} {stop} [points] [outmask]" in commands
        write_names = [item["name"] for item in selected.json()["write_tools"]]
        assert write_names[:4] == ["set_sweep", "set_marker", "pause_sweep", "resume_sweep"]
        assert "freq" in write_names
        assert "dac" in write_names
        assert "refresh" not in write_names
        assert "sd_delete" not in write_names
        assert "time" not in write_names
        assert "set_rbw" not in selected.json()["write_permissions"]
        assert "set_trace_settings" not in selected.json()["write_permissions"]
        assert all(enabled is False for enabled in selected.json()["write_permissions"].values())


def test_nanovna_profiles_do_not_all_return_the_same_list():
    factory = command_catalog("nanovna-factory")
    dipstick = command_catalog("nanovna-dipstick")
    nanovnape = command_catalog("nanovna-nanovnape")
    lists = [
        tuple(_command_names(factory)),
        tuple(_command_names(dipstick)),
        tuple(_command_names(nanovnape)),
    ]
    assert len(set(lists)) > 1
    assert "refresh off" not in _command_names(factory)
    assert "sweep {start} {stop}" in _command_names(factory)
    assert "refresh off" in _command_names(dipstick)
    assert "refresh off" in _command_names(nanovnape)
    assert "sweep {start} {stop} [points]" in _command_names(dipstick)
    assert "sweep {start} {stop} [points]" in _command_names(nanovnape)
    assert factory["note"] != dipstick["note"]
    assert dipstick["note"] != nanovnape["note"]
    assert "USB" in dipstick["note"]
    assert "NanoVNApe" in nanovnape["note"]


def test_tinysa_selection_keeps_tinysa_commands():
    payload = command_catalog("tinysa")
    commands = _command_names(payload)
    for name in ("rbw", "status", "data 2", "refresh off"):
        assert name in commands
    tool_names = [item["name"] for item in payload["tools"]]
    for name in ("read_rbw", "read_status", "set_rbw", "set_trace_settings"):
        assert name in tool_names


def test_tools_reload_follows_selection_before_connect():
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        tiny = client.get("/api/tools").json()
        assert "read_rbw" in {item["name"] for item in tiny["tools"]}
        client.post("/api/device-profile", json={"profile": "nanovna-dipstick"})
        dipstick = client.get("/api/tools").json()
        assert dipstick["profile"] == "nanovna-dipstick"
        assert "read_rbw" not in {item["name"] for item in dipstick["tools"]}
        assert "refresh off" in _command_names(dipstick)
        client.post("/api/device-profile", json={"profile": "nanovna-nanovnape"})
        ape = client.get("/api/tools").json()
        assert ape["profile"] == "nanovna-nanovnape"
        status = client.get("/api/status").json()
        ape_writes = [item["name"] for item in status["write_tools"]]
        assert ape_writes[:4] == ["set_sweep", "set_marker", "pause_sweep", "resume_sweep"]
        assert "freq" in ape_writes
        assert "sd_delete" not in ape_writes
        assert "dac" not in ape_writes
        script = client.get("/static/app.js").text
        assert "loadTools()" in script
        assert "chooseDevice" in script
        assert "mcpToolsSection" in script
        page = client.get("/").text
        assert "mcpToolsSection" in page
        for profile in ("nanovna-factory", "nanovna-dipstick", "nanovna-nanovnape"):
            client.post("/api/device-profile", json={"profile": profile})
            names = {item["name"] for item in client.get("/api/tools").json()["tools"]}
            for tool in ("read_rbw", "read_status", "set_rbw", "set_trace_settings"):
                assert tool not in names


def test_connected_factory_nanovna_d_follows_identified_firmware():
    device = FakeNanoVNA("nanovna-dislord")
    device.start()
    session = AnalyzerSession()
    try:
        session.set_device_profile("nanovna-factory")
        before = session.listed_commands()
        assert before["family"] == "factory"
        assert "refresh off" not in _command_names(before)
        session.connect(device.path)
        after = session.listed_commands()
        assert after["family"] == "dislord"
        assert "refresh off" in _command_names(after)
        assert "sweep {start} {stop} [points]" in _command_names(after)
        session.disconnect()
        restored = session.listed_commands()
        assert restored["family"] == "factory"
        assert "refresh off" not in _command_names(restored)
    finally:
        session.disconnect()
        device.stop()


def test_nanovna_write_permission_stays_off_and_tinysa_only_write_is_rejected():
    session = AnalyzerSession()
    session.set_device_profile("nanovna-factory")
    permissions = session.write_permissions()["write_permissions"]
    assert permissions
    assert all(enabled is False for enabled in permissions.values())
    assert "set_rbw" not in session.write_permissions()["write_permissions"]
    factory_writes = [item["name"] for item in session.write_permissions()["write_tools"]]
    assert factory_writes[:4] == ["set_sweep", "set_marker", "pause_sweep", "resume_sweep"]
    assert "clearconfig" in factory_writes
    assert "refresh" not in factory_writes
    assert session.write_permissions()["write_permissions"]["set_sweep"] is False
