from tinysamcp.errors import TinySAError
from tinysamcp.session import AnalyzerSession


def test_status_without_radio(session: AnalyzerSession):
    snap = session.snapshot()
    assert snap["connected"] is False
    assert snap["ready"] is True
    assert snap["message"] == "No device is connected. Selected device: tinySA / tinySA Ultra. Ready to connect."
    assert snap["selected_profile"] == "tinysa"
    assert snap["writes_enabled"] is False
    assert snap["write_permissions"]
    assert all(enabled is False for enabled in snap["write_permissions"].values())


def test_connect_identify_and_read_trace(session: AnalyzerSession, fake_tinysa):
    identity = session.connect(fake_tinysa.path)
    assert identity["model"] == "tinySA"
    assert "tinySA_v1.4-test" in identity["firmware"]

    info = session.device_info()
    assert info["battery_volts"] == 4.012
    assert "fake console" in info["info_text"]

    sweep = session.read_sweep()
    assert "100000000" in sweep["sweep_text"]

    trace = session.read_trace(2)
    assert trace["count"] == 5
    assert trace["unit"] == "dBm"
    assert trace["peak"]["level"] == -22.0
    assert trace["frequencies_hz"][0] == 100_000_000

    stored = session.read_trace(1)
    assert stored["levels"][0] == -70.0

    session.disconnect()
    assert session.snapshot()["connected"] is False


def test_ultra_identify(session: AnalyzerSession, fake_ultra):
    identity = session.connect(fake_ultra.path)
    assert identity["model"] == "tinySA Ultra"
    assert identity["kind"] == "ultra"


def test_connect_without_port_or_device(session: AnalyzerSession, monkeypatch):
    monkeypatch.setattr("tinysamcp.session.preferred_port", lambda ports=None: None)
    monkeypatch.setattr(session, "_safe_ports", lambda: [])
    try:
        session.connect()
        raise AssertionError("connect should fail")
    except TinySAError as exc:
        assert "No device is connected" in str(exc)
