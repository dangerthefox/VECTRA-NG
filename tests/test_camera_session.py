import pytest

from vectra.app.session import CameraTrackingSession
from vectra.devices.registry import DeviceRegistry


class FakeCamera:
    camera_id = "cam-a"

    def __init__(self, fail=False):
        self.fail = fail
        self.opened = False

    def open(self):
        if self.fail:
            raise RuntimeError("camera unavailable")
        self.opened = True

    def read(self):
        return None

    def close(self):
        self.opened = False

    def health(self):
        from vectra.core.models import CameraHealth, DeviceStatus
        return CameraHealth(self.camera_id,
                            DeviceStatus.STREAMING if self.opened else DeviceStatus.DISCONNECTED)


class UnusedEngine:
    pass


def test_session_starts_and_stops_camera_sources():
    devices = DeviceRegistry()
    camera = FakeCamera()
    devices.register(camera)
    session = CameraTrackingSession(devices, UnusedEngine())
    session.start()
    assert session.status().running
    assert session.status().connected_cameras == 1
    session.stop()
    assert not session.status().running


def test_session_fails_cleanly_if_camera_cannot_open():
    devices = DeviceRegistry()
    devices.register(FakeCamera(fail=True))
    session = CameraTrackingSession(devices, UnusedEngine())
    with pytest.raises(RuntimeError, match="Could not start camera session"):
        session.start()
    assert not session.status().running
