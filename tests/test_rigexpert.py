import pytest
from starlette.testclient import TestClient

from tinysamcp.errors import IdentifyError, TinySAError, WriteDisabledError
from tinysamcp.fake_device import FakeMatchdayHid, FakeRigExpert, FakeTinySA
from tinysamcp.profiles import classify_banner, command_catalog
from tinysamcp.protocol import command_allowed, is_write_command
from tinysamcp.rigexpert import LEFT_OUT_DEFAULT, LEFT_OUT_MATCHDAY, classify_rigexpert
from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app


@pytest.fixture
def fake_rigexpert():
    device = FakeRigExpert("AA-54")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def fake_matchday():
    device = FakeMatchdayHid()
    device.start()
    try:
        yield device
    finally:
        device.stop()


def test_rigexpert_catalogs_stay_separate():
    default = command_catalog("rigexpert-default")
    matchday = command_catalog("rigexpert-matchday")
    assert default["label"] == "RigExpert (Default Firmware)"
    assert matchday["label"] == "RigExpert (MATCHDAY Firmware)"
    default_commands = [item["command"] for item in default["commands"]]
    matchday_commands = [item["command"] for item in matchday["commands"]]
    assert "FRX{points}" in default_commands
    assert "FQ{center_Hz}" in default_commands
    assert "off" in default_commands
    assert matchday_commands == ["VER", "FULLINFO"]
    assert "FRX{points}" not in matchday_commands
    assert [item["name"] for item in default["write_tools"]] == ["set_sweep", "pause_sweep"]
    assert matchday["write_tools"] == []
    left_default = {item[0] for item in LEFT_OUT_DEFAULT}
    left_matchday = {item[0] for item in LEFT_OUT_MATCHDAY}
    assert "RESET" in left_default
    assert "FQ" in left_matchday


def test_rigexpert_allowlist_matches_confirmed_commands():
    assert command_allowed("VER", "rigexpert-default", "rigexpert")
    assert command_allowed("FRX5", "rigexpert-default", "rigexpert")
    assert command_allowed("FDB5", "rigexpert-default", "rigexpert")
    assert not command_allowed("FULLINFO", "rigexpert-default", "rigexpert", "com")
    assert command_allowed("FULLINFO", "rigexpert-default", "rigexpert", "hid")
    assert not command_allowed("EFRX5", "rigexpert-default", "rigexpert")
    assert not command_allowed("RESET", "rigexpert-default", "rigexpert")
    assert is_write_command("FQ15000000", "rigexpert-default", "rigexpert")
    assert is_write_command("SW10000000", "rigexpert-default", "rigexpert")
    assert is_write_command("off", "rigexpert-default", "rigexpert")
    assert not is_write_command("ping", "rigexpert-default", "rigexpert")
    assert command_allowed("VER", "rigexpert-matchday", "matchday")
    assert command_allowed("FULLINFO", "rigexpert-matchday", "matchday")
    assert not command_allowed("FRX5", "rigexpert-matchday", "matchday")
    assert not is_write_command("FQ15000000", "rigexpert-matchday", "matchday")
    assert not is_write_command("off", "rigexpert-matchday", "matchday")


def test_match_banner_depends_on_the_selected_firmware():
    version = "180012345,1.15.0a,LIC3"
    info = "NAME\tMatch\nHW\tTest\n"
    default = classify_rigexpert(version, info, "rigexpert-default")
    matchday = classify_rigexpert(version, info, "rigexpert-matchday")
    assert default["profile"] == "rigexpert-default"
    assert default["model"] == "Match"
    assert matchday["profile"] == "rigexpert-matchday"
    banner = classify_banner("AA-54 123 REV 1\n", "")
    assert banner["profile"] == "rigexpert-default"
    assert banner["model"] == "AA-54"


def test_default_firmware_connect_read_and_write_gate(session: AnalyzerSession, fake_rigexpert):
    session.set_device_profile("rigexpert-default")
    identity = session.connect(fake_rigexpert.path)
    assert identity["profile"] == "rigexpert-default"
    assert identity["model"] == "AA-54"
    assert "VER" in fake_rigexpert.commands
    assert "refresh off" not in fake_rigexpert.commands
    trace = session.read_trace(2)
    assert trace["count"] == 100
    assert trace["frequencies_hz"][0] == pytest.approx(10_000_000)
    assert any(command.startswith("FRX") for command in fake_rigexpert.commands)
    info = session.device_info()
    assert info["model"] == "AA-54"
    assert all(enabled is False for enabled in session.write_permissions()["write_permissions"].values())
    before = list(fake_rigexpert.commands)
    with pytest.raises(WriteDisabledError) as caught:
        session.set_sweep(10_000_000, 20_000_000, 5)
    assert "Nothing was sent to the radio" in str(caught.value)
    assert fake_rigexpert.commands == before
    assert fake_rigexpert.center_hz == 15_000_000
    session.set_write_permission("set_sweep", True)
    session.set_sweep(10_000_000, 20_000_000, 5)
    assert "FQ15000000" in fake_rigexpert.commands
    assert "SW10000000" in fake_rigexpert.commands
    assert fake_rigexpert.center_hz == 15_000_000
    assert fake_rigexpert.span_hz == 10_000_000
    trace = session.read_trace(2)
    assert trace["count"] == 5
    with pytest.raises(WriteDisabledError):
        session.pause_sweep()
    assert "off" not in fake_rigexpert.commands
    session.set_write_permission("pause_sweep", True)
    session.pause_sweep()
    assert "off" in fake_rigexpert.commands
    with pytest.raises(TinySAError) as unsupported:
        session.resume_sweep()
    assert "does not support resume_sweep" in str(unsupported.value)
    assert "resume" not in fake_rigexpert.commands


def test_matchday_reads_identity_and_refuses_measurement(session: AnalyzerSession, fake_matchday):
    session.set_device_profile("rigexpert-matchday")
    identity = session.connect(fake_matchday.path)
    assert identity["profile"] == "rigexpert-matchday"
    assert identity["model"] == "Match"
    assert identity["firmware"] == "1.15.0a"
    assert fake_matchday.commands[:2] == ["VER", "FULLINFO"]
    info = session.device_info()
    assert "Match" in info["info_text"]
    before = list(fake_matchday.commands)
    with pytest.raises(TinySAError) as caught:
        session.read_trace(2)
    assert "does not support read_trace" in str(caught.value)
    with pytest.raises(TinySAError):
        session.set_sweep(10_000_000, 20_000_000, 5)
    with pytest.raises(TinySAError):
        session.pause_sweep()
    assert fake_matchday.commands == before or fake_matchday.commands[len(before) :] == ["VER", "FULLINFO"]
    assert "FRX" not in " ".join(fake_matchday.commands)
    assert "FQ" not in " ".join(fake_matchday.commands)
    assert session.write_permissions()["write_tools"] == []


def test_matchday_selection_refuses_aa54(session: AnalyzerSession, fake_rigexpert):
    session.set_device_profile("rigexpert-matchday")
    with pytest.raises(IdentifyError) as caught:
        session.connect(fake_rigexpert.path)
    assert "AA-54 answered" in str(caught.value)
    assert session.snapshot()["connected"] is False


def test_default_selection_accepts_match_hid(session: AnalyzerSession, fake_matchday):
    session.set_device_profile("rigexpert-default")
    identity = session.connect(fake_matchday.path)
    assert identity["profile"] == "rigexpert-default"
    assert identity["model"] == "Match"


def test_tinysa_selection_refuses_rigexpert(session: AnalyzerSession, fake_rigexpert):
    with pytest.raises((IdentifyError, TinySAError)):
        session.connect(fake_rigexpert.path)
    assert session.snapshot()["connected"] is False


def test_rigexpert_page_lists_writes_off():
    session = AnalyzerSession()
    app = create_app(session)
    with TestClient(app) as client:
        selected = client.post("/api/device-profile", json={"profile": "rigexpert-default"})
        assert selected.status_code == 200
        body = selected.json()
        assert body["selected_device"] == "RigExpert (Default Firmware)"
        assert all(enabled is False for enabled in body["write_permissions"].values())
        assert [item["name"] for item in body["write_tools"]] == ["set_sweep", "pause_sweep"]
        payload = client.get("/api/tools").json()
        assert payload["profile"] == "rigexpert-default"
        assert "FRX{points}" in {item["command"] for item in payload["commands"]}
        matchday = client.post("/api/device-profile", json={"profile": "rigexpert-matchday"}).json()
        assert matchday["selected_device"] == "RigExpert (MATCHDAY Firmware)"
        assert matchday["write_tools"] == []
        page = client.get("/").text
        assert "RigExpert (Default Firmware)" in page
        assert "RigExpert (MATCHDAY Firmware)" in page
        assert "Inspired by Coffee and Ham Radios and TheSmokinApe" in page
        assert "experimental packed protocol" in page


def test_aa55_packet_matches_antscope_decode():
    from tinysamcp.aa55 import decode_line, encode_line, host_frequency_hz, uses_packed_serial

    line = encode_line(50.0, -12.0, 3)
    assert len(line) == 14
    decoded = decode_line(line)
    assert decoded is not None
    assert decoded["valid"] is True
    assert decoded["id"] == 3
    assert decoded["r"] == pytest.approx(50.0, abs=0.2)
    assert decoded["x"] == pytest.approx(-12.0, abs=0.2)
    assert uses_packed_serial("AA-55 ZOOM 126 REV 1", "AA-55 ZOOM", "com")
    assert not uses_packed_serial("AA-55 ZOOM 125 REV 1", "AA-55 ZOOM", "com")
    assert not uses_packed_serial("AA-54 123 REV 1", "AA-54", "com")
    assert not uses_packed_serial("AA-55 ZOOM 126 REV 1", "AA-55 ZOOM", "hid")
    assert host_frequency_hz(10_000_000, 10_000_000, 5, 0) == 10_000_000
    assert host_frequency_hz(10_000_000, 10_000_000, 5, 4) == 18_000_000
    assert host_frequency_hz(10_000_000, 10_000_000, 5, 5) == 20_000_000


def test_packed_aa55_read_returns_rx(session: AnalyzerSession):
    device = FakeRigExpert("AA-55 ZOOM", version="126")
    device.start()
    try:
        session.set_device_profile("rigexpert-default")
        identity = session.connect(device.path)
        assert identity["packed_serial"] is True
        assert "experimental" in identity["experimental"].lower()
        session.set_write_permission("set_sweep", True)
        session.set_sweep(10_000_000, 20_000_000, 5)
        trace = session.read_trace(2)
        assert trace["count"] == 6
        assert trace["rx"][0]["r"] == pytest.approx(50.0, abs=0.2)
        assert trace["rx"][0]["x"] == pytest.approx(0.0, abs=0.2)
        assert trace["frequencies_hz"][0] == pytest.approx(10_000_000)
        assert trace["frequencies_hz"][-1] == pytest.approx(20_000_000)
        assert any(len(line) == 14 for line in device.packed_lines)
        assert "FRX5" in device.commands
        before = list(device.commands)
        with pytest.raises(TinySAError) as caught:
            session.read_trace(1)
        assert "packed FDB" in str(caught.value)
        assert device.commands == before
        note = session.listed_commands()["note"]
        assert "Experimental" in note
    finally:
        session.disconnect()
        device.stop()


def test_aa55_firmware_125_stays_on_text(session: AnalyzerSession):
    device = FakeRigExpert("AA-55 ZOOM", version="125")
    device.start()
    try:
        session.set_device_profile("rigexpert-default")
        identity = session.connect(device.path)
        assert identity["packed_serial"] is False
        trace = session.read_trace(2)
        assert trace["count"] == 100
        assert "," in trace["raw_data"]
        assert device.packed_lines == []
    finally:
        session.disconnect()
        device.stop()


def test_match_u_is_not_matchday():
    identity = classify_rigexpert("180112345,1.15.0a,LIC3", "NAME\tMATCH U\n", "rigexpert-matchday")
    assert identity["profile"] == "rigexpert-default"
    assert identity["model"] == "MATCH U"
