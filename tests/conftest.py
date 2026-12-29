import pytest

from tinysamcp.fake_device import FakeTinySA
from tinysamcp.session import AnalyzerSession


@pytest.fixture
def fake_tinysa():
    device = FakeTinySA("tinySA")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def fake_ultra():
    device = FakeTinySA("tinySA Ultra")
    device.start()
    try:
        yield device
    finally:
        device.stop()


@pytest.fixture
def session():
    sess = AnalyzerSession()
    yield sess
    sess.disconnect()
