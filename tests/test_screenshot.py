import base64

from starlette.testclient import TestClient

from tinysamcp.fake_device import FakeNanoVNA, FakeRigExpert, FakeTinySA
from tinysamcp.fake_device import fake_rgb565, fake_rle8
from tinysamcp.screenshot import decode_console_capture, encode_png, parse_rle8
from tinysamcp.session import AnalyzerSession
from tinysamcp.web import create_app


def test_rgb565_capture_decodes_to_png():
    raw = fake_rgb565(8, 4, accent=(0, 180, 80))
    decoded = decode_console_capture(raw, 8, 4)
    assert decoded is not None
    rgb, width, height, fmt, used = decoded
    assert (width, height, fmt, used) == (8, 4, "rgb565", 8 * 4 * 2)
    png = encode_png(rgb, width, height)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert rgb[:3] == bytes((0, 180, 80)) or rgb[0] < 20


def test_rle8_capture_round_trip():
    packed = fake_rle8(16, 12, accent=(40, 80, 220))
    parsed = parse_rle8(packed)
    assert parsed is not None
    width, height, rgb, used = parsed
    assert (width, height, used) == (16, 12, len(packed))
    assert len(rgb) == 16 * 12 * 3


def test_fake_tinysa_screenshot(fake_tinysa):
    session = AnalyzerSession()
    try:
        session.connect(fake_tinysa.path)
        shot = session.capture_screenshot()
        assert shot["width"] == 320
        assert shot["height"] == 240
        assert shot["format"] == "rgb565"
        png = base64.b64decode(shot["png_base64"])
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        assert "capture" in fake_tinysa.commands
        version = session.identify()
        assert version["model"] == "tinySA"
        assert session.write_permissions()["writes_enabled"] is False
    finally:
        session.disconnect()


def test_fake_nanovna_factory_screenshot():
    device = FakeNanoVNA("nanovna-factory")
    device.start()
    session = AnalyzerSession()
    try:
        session.set_device_profile("nanovna-factory")
        session.connect(device.path)
        shot = session.capture_screenshot()
        assert shot["width"] == 320
        assert shot["height"] == 240
        assert shot["format"] == "rgb565"
        png = base64.b64decode(shot["png_base64"])
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        assert "capture" in device.commands
    finally:
        session.disconnect()
        device.stop()


def test_rigexpert_serial_screenshot_refused_without_sending():
    device = FakeRigExpert("AA-200")
    device.start()
    session = AnalyzerSession()
    app = create_app(session)
    try:
        with TestClient(app) as client:
            client.post("/api/device-profile", json={"profile": "rigexpert-default"})
            connected = client.post("/api/connect", json={"port": device.path})
            assert connected.status_code == 200
            refused = client.get("/api/screenshot")
            assert refused.status_code == 400
            assert "Nothing was sent" in refused.json()["error"]
            assert "SCREENSHOT" not in {item.upper() for item in device.commands}
            permissions = client.get("/api/permissions").json()
            assert all(enabled is False for enabled in permissions["write_permissions"].values())
    finally:
        session.disconnect()
        device.stop()


def test_matchday_screenshot_sends_nothing():
    session = AnalyzerSession()
    session.set_device_profile("rigexpert-matchday")
    try:
        session.capture_screenshot()
        raise AssertionError("MATCHDAY screenshot should be refused")
    except Exception as exc:
        assert "Nothing was sent" in str(exc) or "not connected" in str(exc).lower() or "No device" in str(exc)
    finally:
        session.disconnect()


def test_page_shows_screen_capture_control():
    app = create_app(AnalyzerSession())
    with TestClient(app) as client:
        page = client.get("/")
        assert "Capture screen" in page.text
        assert "Inspired by Coffee and Ham Radios and TheSmokinApe" in page.text
        script = client.get("/static/app.js")
        assert "/api/screenshot" in script.text


def test_ultra_rle_argument_decodes():
    device = FakeTinySA("tinySA Ultra")
    device.start()
    session = AnalyzerSession()
    try:
        session.connect(device.path)
        link = session._require()
        width, height = 480, 320

        def ready(buf: bytes) -> int | None:
            decoded = decode_console_capture(buf, width, height)
            return None if decoded is None else decoded[4]

        raw = link.capture_bytes("capture rle", ready, timeout=10)
        decoded = decode_console_capture(raw, width, height)
        assert decoded is not None
        assert decoded[3] == "rle8"
        assert decoded[1:3] == (480, 320)
    finally:
        session.disconnect()
        device.stop()
