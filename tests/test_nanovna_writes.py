import pytest

from tinysamcp.errors import TinySAError, WriteDisabledError
from tinysamcp.fake_device import FakeNanoVNA
from tinysamcp.nanovna_writes import console_for, nanovna_write_tools, write_allowed
from tinysamcp.profiles import command_catalog
from tinysamcp.session import AnalyzerSession


def _names(console) -> set[str]:
    return {item["name"] for item in nanovna_write_tools(console)}


def test_factory_writes_exclude_nanovna_d_only_commands():
    names = _names(console_for("nanovna-factory", "factory"))
    assert "dac" in names
    assert "port" in names
    assert "sample" in names
    assert "refresh" not in names
    assert "sd_delete" not in names
    assert "time" not in names
    assert "smooth" not in names
    catalog = command_catalog("nanovna-factory")
    commands = [item["command"] for item in catalog["commands"]]
    assert "refresh off" not in commands
    assert "set_rbw" not in {item["name"] for item in catalog["write_tools"]}


def test_dipstick_and_nanovnape_lists_differ_before_connect():
    dipstick = _names(console_for("nanovna-dipstick", "dislord"))
    ape = _names(console_for("nanovna-nanovnape", "dislord"))
    assert "sd_delete" in dipstick
    assert "smooth" not in dipstick
    assert "usart_cfg" not in dipstick
    assert "sd_delete" not in ape
    assert "measure" not in ape
    assert "dac" not in dipstick
    assert "dac" not in ape
    assert write_allowed("scan 100000000 200000000 5", console_for("nanovna-factory", "factory"))
    assert not write_allowed("scan 100000000 200000000 5 128", console_for("nanovna-dipstick", "dislord"))


def test_disabled_nanovna_write_sends_nothing():
    device = FakeNanoVNA("nanovna-factory")
    device.start()
    session = AnalyzerSession()
    try:
        session.set_device_profile("nanovna-factory")
        session.connect(device.path)
        before = list(device.commands)
        with pytest.raises(WriteDisabledError) as caught:
            session.run_nanovna_write("freq", "145000000")
        assert "Nothing was sent to the radio" in str(caught.value)
        assert device.commands == before
        with pytest.raises(TinySAError):
            session._link.command("freq 145000000")
        assert "freq 145000000" not in device.commands
    finally:
        session.disconnect()
        device.stop()


def test_enabled_factory_write_reaches_fake_radio():
    device = FakeNanoVNA("nanovna-factory")
    device.start()
    session = AnalyzerSession()
    try:
        session.set_device_profile("nanovna-factory")
        session.connect(device.path)
        session.set_write_permission("freq", True)
        result = session.run_nanovna_write("freq", "145000000")
        assert result["command"] == "freq 145000000"
        assert "freq 145000000" in device.commands
        with pytest.raises(WriteDisabledError):
            session.run_nanovna_write("saveconfig", "")
        assert "saveconfig" not in device.commands
        session.set_all_write_permissions(True)
        assert all(session.write_permissions()["write_permissions"].values())
        session.run_nanovna_write("bandwidth", "100")
        assert "bandwidth 100" in device.commands
        session.set_all_write_permissions(False)
        before = list(device.commands)
        with pytest.raises(WriteDisabledError):
            session.run_nanovna_write("bandwidth", "30")
        assert device.commands == before
    finally:
        session.disconnect()
        device.stop()


def test_lite_and_h4_writes_follow_the_identified_board():
    lite = FakeNanoVNA("nanovna-dipstick")
    ape = FakeNanoVNA("nanovna-nanovnape")
    lite.start()
    ape.start()
    session = AnalyzerSession()
    try:
        session.set_device_profile("nanovna-dipstick")
        session.connect(lite.path)
        lite_writes = {item["name"] for item in session.write_permissions()["write_tools"]}
        assert "smooth" in lite_writes
        assert "usart_cfg" in lite_writes
        session.set_write_permission("smooth", True)
        session.run_nanovna_write("smooth", "2")
        assert "smooth 2" in lite.commands
        session.disconnect()

        session.set_device_profile("nanovna-nanovnape")
        session.connect(ape.path)
        ape_writes = {item["name"] for item in session.write_permissions()["write_tools"]}
        assert "sd_delete" in ape_writes
        assert "smooth" in ape_writes
        session.set_write_permission("sd_delete", True)
        session.run_nanovna_write("sd_delete", "trace.s1p")
        assert "sd_delete trace.s1p" in ape.commands
        before = list(ape.commands)
        with pytest.raises(TinySAError):
            session.run_nanovna_write("dac", "100")
        assert ape.commands == before
    finally:
        session.disconnect()
        lite.stop()
        ape.stop()


def test_tinysa_nanovna_write_sends_nothing(session: AnalyzerSession, fake_tinysa):
    session.connect(fake_tinysa.path)
    before = list(fake_tinysa.commands)
    with pytest.raises(TinySAError) as caught:
        session.run_nanovna_write("freq", "145000000")
    assert "does not support freq" in str(caught.value)
    assert fake_tinysa.commands == before
