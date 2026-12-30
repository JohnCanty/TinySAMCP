import pytest

from tinysamcp.errors import IdentifyError
from tinysamcp.protocol import (
    classify_version,
    command_allowed,
    is_write_command,
    parse_numbers,
    parse_rbw_hz,
    parse_trace_unit,
    parse_vbat_volts,
    strip_reply,
    write_permission_for_command,
)


def test_strip_reply_removes_echo_and_prompt():
    raw = b"version\r\ntinySA_v1.4\r\nch> "
    assert strip_reply("version", raw) == "tinySA_v1.4"


def test_parse_numbers_skips_text():
    text = "100000000\n150000000.0\nnope\n200000000\n"
    assert parse_numbers(text) == [100000000.0, 150000000.0, 200000000.0]


def test_classify_basic_and_ultra():
    assert classify_version("tinySA_v1.4-123\n")["kind"] == "basic"
    assert classify_version("tinySA4_v1.4-200\nHW Version:x\n")["model"] == "tinySA Ultra"


def test_classify_rejects_nanovna():
    with pytest.raises(IdentifyError):
        classify_version("NanoVNA-H4\n")


def test_parse_helpers():
    assert parse_trace_unit("1: dBm -10.0 10.0\n") == "dBm"
    assert parse_rbw_hz("850.0kHz") == 850000.0
    assert parse_vbat_volts("4012") == 4.012


def test_read_commands_only():
    assert command_allowed("version")
    assert command_allowed("data 2")
    assert not command_allowed("sweep 1M 10M")
    assert not command_allowed("pause")
    assert not command_allowed("scanraw 1M 10M 100")
    assert is_write_command("sweep 100000000 200000000 5")
    assert is_write_command("rbw auto")
    assert is_write_command("rbw 30")
    assert is_write_command("marker 1 peak")
    assert is_write_command("trace dBm")
    assert is_write_command("trace scale 10")
    assert is_write_command("pause")
    assert is_write_command("resume")
    assert not is_write_command("sweep")
    assert not is_write_command("rbw")
    assert not is_write_command("attenuate 10")
    assert write_permission_for_command("pause") == "pause_sweep"
