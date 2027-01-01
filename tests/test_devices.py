import pytest

from tinysamcp.errors import IdentifyError, TinySAError, WriteDisabledError
from tinysamcp.fake_device import FakeNanoVNA
from tinysamcp.profiles import classify_banner
from tinysamcp.session import AnalyzerSession


@pytest.fixture
def fake_factory():
    device = FakeNanoVNA("nanovna-factory")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def fake_dipstick():
    device = FakeNanoVNA("nanovna-dipstick")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def fake_nanovnape():
    device = FakeNanoVNA("nanovna-nanovnape")
    device.start()
    try:
        yield device
    finally:
        device.stop()


def test_banner_classification():
    factory = FakeNanoVNA.BANNERS["nanovna-factory"]
    dipstick = FakeNanoVNA.BANNERS["nanovna-dipstick"]
    ape = FakeNanoVNA.BANNERS["nanovna-nanovnape"]
    dislord = FakeNanoVNA.BANNERS["nanovna-dislord"]
    assert classify_banner(factory["version"], factory["info"])["profile"] == "nanovna-factory"
    assert classify_banner(dipstick["version"], dipstick["info"])["profile"] == "nanovna-dipstick"
    assert classify_banner(ape["version"], ape["info"])["profile"] == "nanovna-nanovnape"
    assert classify_banner(dislord["version"], dislord["info"])["profile"] == "nanovna-factory"
    assert classify_banner("tinySA_v1.4-test\n", "")["model"] == "tinySA"
    assert classify_banner("1.2.52\n", "") is None


def test_each_profile_identifies_its_fake_banner(session: AnalyzerSession, fake_factory, fake_dipstick, fake_nanovnape):
    session.set_device_profile("nanovna-factory")
    identity = session.connect(fake_factory.path)
    assert identity["profile"] == "nanovna-factory"
    assert "NanoVNA" in identity["info_text"]
    session.disconnect()

    session.set_device_profile("nanovna-dipstick")
    identity = session.connect(fake_dipstick.path)
    assert identity["profile"] == "nanovna-dipstick"
    assert "DipStick" in identity["info_text"]
    session.disconnect()

    session.set_device_profile("nanovna-nanovnape")
    identity = session.connect(fake_nanovnape.path)
    assert identity["profile"] == "nanovna-nanovnape"
    assert "NanoVNApe" in identity["info_text"]
    snap = session.snapshot()
    assert snap["selected_device"] == "NanoVNA (NanoVNApe)"
    assert "NanoVNA (NanoVNApe)" in snap["message"]


def test_nanovna_reads_sweep_without_scan(session: AnalyzerSession, fake_nanovnape):
    session.set_device_profile("nanovna-nanovnape")
    session.connect(fake_nanovnape.path)
    freqs = session.read_frequencies()
    assert freqs["count"] == 5
    assert freqs["frequencies_hz"][0] == 100_000_000
    trace = session.read_trace(2)
    assert trace["parameter"] == "S11"
    assert trace["count"] == 5
    assert trace["unit"] == "dB"
    s21 = session.read_trace(1)
    assert s21["parameter"] == "S21"
    sweep = session.read_sweep()
    assert "100000000" in sweep["sweep_text"]
    assert "scan" not in fake_nanovnape.commands
    assert "data 2" not in fake_nanovnape.commands
    assert "refresh off" in fake_nanovnape.commands


def test_factory_does_not_send_refresh_or_scan(session: AnalyzerSession, fake_factory):
    session.set_device_profile("nanovna-factory")
    session.connect(fake_factory.path)
    session.read_trace(2)
    assert "refresh off" not in fake_factory.commands
    assert "scan" not in fake_factory.commands
    assert "data 0" in fake_factory.commands


def test_mismatched_selection_is_refused(session: AnalyzerSession, fake_tinysa, fake_nanovnape, fake_factory):
    session.set_device_profile("tinysa")
    with pytest.raises(IdentifyError) as caught:
        session.connect(fake_nanovnape.path)
    assert "NanoVNA (NanoVNApe) answered" in str(caught.value)
    assert session.snapshot()["connected"] is False

    session.set_device_profile("nanovna-factory")
    with pytest.raises(IdentifyError) as caught:
        session.connect(fake_tinysa.path)
    assert "tinySA answered" in str(caught.value)
    assert session.snapshot()["connected"] is False

    session.set_device_profile("nanovna-dipstick")
    with pytest.raises(IdentifyError) as caught:
        session.connect(fake_factory.path)
    assert "NanoVNA (Factory Firmware) answered" in str(caught.value)


def test_unsupported_nanovna_tool_sends_nothing(session: AnalyzerSession, fake_dipstick):
    session.set_device_profile("nanovna-dipstick")
    session.connect(fake_dipstick.path)
    before = list(fake_dipstick.commands)
    with pytest.raises(TinySAError) as caught:
        session.read_rbw()
    assert "does not support read_rbw" in str(caught.value)
    assert "Nothing was sent" in str(caught.value)
    with pytest.raises(TinySAError) as status_caught:
        session.read_status()
    assert "does not support read_status" in str(status_caught.value)
    assert fake_dipstick.commands == before


def test_nanovna_writes_stay_off_and_unconfirmed_writes_send_nothing(session: AnalyzerSession, fake_nanovnape):
    session.set_device_profile("nanovna-nanovnape")
    session.connect(fake_nanovnape.path)
    assert all(enabled is False for enabled in session.write_permissions()["write_permissions"].values())
    before = list(fake_nanovnape.commands)
    with pytest.raises(WriteDisabledError):
        session.set_sweep(150_000_000, 250_000_000, 5)
    assert fake_nanovnape.start_hz == 100_000_000
    assert not any(command.startswith("sweep ") for command in fake_nanovnape.commands[len(before) :])

    session.set_write_permission("set_rbw", True)
    before = list(fake_nanovnape.commands)
    with pytest.raises(TinySAError) as caught:
        session.set_rbw(30)
    assert "does not support set_rbw" in str(caught.value)
    assert fake_nanovnape.commands == before

    session.set_write_permission("set_sweep", True)
    session.set_sweep(150_000_000, 250_000_000, 5)
    assert fake_nanovnape.start_hz == 150_000_000
    assert "scan" not in fake_nanovnape.commands


def test_tinysa_still_rejects_nanovna_banner(session: AnalyzerSession, fake_factory):
    with pytest.raises(IdentifyError):
        session.connect(fake_factory.path)


def test_profile_choice_is_stored(session: AnalyzerSession):
    snap = session.set_device_profile("nanovna-nanovnape")
    assert snap["selected_profile"] == "nanovna-nanovnape"
    assert snap["selected_device"] == "NanoVNA (NanoVNApe)"
    labels = [item["label"] for item in snap["device_profiles"]]
    assert labels == [
        "tinySA / tinySA Ultra",
        "tinySA (EasySA)",
        "NanoVNA (Factory Firmware)",
        "NanoVNA (DipStick / DipStick Lite)",
        "NanoVNA (NanoVNApe)",
        "RigExpert (Default Firmware)",
        "RigExpert (MATCHDAY Firmware)",
    ]
