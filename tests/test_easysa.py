import pytest

from tinysamcp.easysa import left_out, read_allowed, write_allowed
from tinysamcp.errors import IdentifyError, TinySAError, WriteDisabledError
from tinysamcp.fake_device import FakeEasySA, FakeTinySA
from tinysamcp.profiles import classify_banner, command_catalog
from tinysamcp.protocol import command_allowed, is_write_command
from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app
from starlette.testclient import TestClient


@pytest.fixture
def fake_easysa():
    device = FakeEasySA("EasySA")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def fake_easysa_lite():
    device = FakeEasySA("EasySA Lite")
    device.start()
    try:
        yield device
    finally:
        device.stop()


def test_easysa_banner_is_not_stock_tinysa():
    ultra = classify_banner(
        "EasySA4_0.34-test\nHW Version:fake\n",
        "tinySA ULTRA\nVersion: EasySA4_0.34-test\nSee: https://github.com/erikkaashoek/tinySA\n",
    )
    lite = classify_banner(
        "EasySA-Lite_0.7-test\n",
        "tinySA v0.3\nVersion: EasySA-Lite_0.7-test\n",
    )
    stock = classify_banner("tinySA4_v1.4-test\nHW Version:fake\n", "tinySA Ultra\n")
    assert ultra["profile"] == "easysa"
    assert ultra["kind"] == "ultra"
    assert lite["profile"] == "easysa"
    assert lite["kind"] == "lite"
    assert stock["profile"] == "tinysa"


def test_easysa_catalog_lists_confirmed_commands_only():
    payload = command_catalog("easysa")
    commands = [item["command"] for item in payload["commands"]]
    assert payload["label"] == "tinySA (EasySA)"
    assert "measure" not in commands
    assert "scanraw" not in " ".join(commands)
    assert "data 2" in commands
    assert "rbw" in commands
    assert "status" in commands
    assert "refresh off" in commands
    tools = [item["name"] for item in payload["tools"]]
    for name in ("read_rbw", "read_status", "set_rbw", "set_trace_settings"):
        assert name in tools
    writes = [item["name"] for item in payload["write_tools"]]
    assert writes == [
        "set_sweep",
        "set_rbw",
        "set_marker",
        "set_trace_settings",
        "pause_sweep",
        "resume_sweep",
    ]
    assert "measure" in {item["command"] for item in left_out()}


def test_easysa_allowlist_matches_handlers():
    assert command_allowed("version", "easysa", "easysa")
    assert command_allowed("data 2", "easysa", "easysa")
    assert command_allowed("rbw", "easysa", "easysa")
    assert not command_allowed("measure", "easysa", "easysa")
    assert not command_allowed("scanraw 100000000 200000000 5", "easysa", "easysa")
    assert is_write_command("sweep 100000000 200000000 5", "easysa", "easysa", "ultra")
    assert is_write_command("rbw 0.2", "easysa", "easysa", "ultra")
    assert is_write_command("rbw 850", "easysa", "easysa", "ultra")
    assert not is_write_command("rbw 850", "easysa", "easysa", "lite")
    assert is_write_command("marker 8 peak", "easysa", "easysa", "ultra")
    assert not is_write_command("marker 8 peak", "easysa", "easysa", "lite")
    assert not is_write_command("ui off", "easysa", "easysa", "ultra")
    assert read_allowed("status")
    assert not write_allowed("pause 1", "ultra")


def test_easysa_connect_read_and_write_gate(session: AnalyzerSession, fake_easysa):
    session.set_device_profile("easysa")
    identity = session.connect(fake_easysa.path)
    assert identity["profile"] == "easysa"
    assert identity["model"] == "EasySA"
    assert "refresh off" in fake_easysa.commands
    sweep = session.read_sweep()
    assert "100000000" in sweep["sweep_text"]
    trace = session.read_trace(2)
    assert trace["count"] == 5
    assert trace["frequencies_hz"][0] == 100_000_000
    status = session.read_status()
    assert "Resumed" in status["status_text"]
    markers = session.read_markers()["marker_text"]
    assert markers.startswith("1 ")
    assert all(enabled is False for enabled in session.write_permissions()["write_permissions"].values())
    before = list(fake_easysa.commands)
    with pytest.raises(WriteDisabledError) as caught:
        session.set_sweep(150_000_000, 250_000_000, 5)
    assert "Nothing was sent to the radio" in str(caught.value)
    assert fake_easysa.start_hz == 100_000_000
    assert not any(command.startswith("sweep ") for command in fake_easysa.commands[len(before) :])
    session.set_write_permission("set_sweep", True)
    session.set_sweep(150_000_000, 250_000_000, 5)
    assert fake_easysa.start_hz == 150_000_000
    session.set_write_permission("set_rbw", True)
    session.set_rbw(850)
    assert fake_easysa.rbw_khz == 850.0
    session.set_write_permission("pause_sweep", True)
    session.pause_sweep()
    assert "Paused" in session.read_status()["status_text"]


def test_easysa_lite_limits(session: AnalyzerSession, fake_easysa_lite):
    session.set_device_profile("easysa")
    identity = session.connect(fake_easysa_lite.path)
    assert identity["model"] == "EasySA Lite"
    assert identity["kind"] == "lite"
    session.set_write_permission("set_rbw", True)
    with pytest.raises(TinySAError):
        session.set_rbw(850)
    assert fake_easysa_lite.rbw_khz == 600.0
    session.set_rbw(30)
    assert fake_easysa_lite.rbw_khz == 30.0
    session.set_write_permission("set_marker", True)
    with pytest.raises(TinySAError):
        session.set_marker(8, "on")
    session.set_marker(4, "on")


def test_stock_tinysa_selection_refuses_easysa(session: AnalyzerSession, fake_easysa):
    session.set_device_profile("tinysa")
    with pytest.raises(IdentifyError) as caught:
        session.connect(fake_easysa.path)
    assert "EasySA answered" in str(caught.value)
    assert session.snapshot()["connected"] is False


def test_easysa_selection_refuses_stock_tinysa(session: AnalyzerSession):
    device = FakeTinySA("tinySA")
    device.start()
    try:
        session.set_device_profile("easysa")
        with pytest.raises(IdentifyError) as caught:
            session.connect(device.path)
        assert "tinySA answered" in str(caught.value)
    finally:
        device.stop()


def test_easysa_page_lists_writes_off():
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        selected = client.post("/api/device-profile", json={"profile": "easysa"})
        assert selected.status_code == 200
        body = selected.json()
        assert body["selected_device"] == "tinySA (EasySA)"
        assert all(enabled is False for enabled in body["write_permissions"].values())
        names = [item["name"] for item in body["write_tools"]]
        assert names == [
            "set_sweep",
            "set_rbw",
            "set_marker",
            "set_trace_settings",
            "pause_sweep",
            "resume_sweep",
        ]
        payload = client.get("/api/tools").json()
        assert payload["profile"] == "easysa"
        assert "read_rbw" in {item["name"] for item in payload["tools"]}
        page = client.get("/").text
        assert "tinySA (EasySA)" in page
        assert "Enable all" in page
        assert "Disable all" in page
