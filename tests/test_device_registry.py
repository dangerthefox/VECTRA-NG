from vectra.core.models import CameraHealth, DeviceStatus
from vectra.devices.registry import DeviceRegistry


class FakeCamera:
    camera_id = "cam-a"

    def __init__(self):
        self.opened = False

    def open(self):
        self.opened = True

    def read(self):
        return None

    def close(self):
        self.opened = False

    def health(self):
        return CameraHealth(self.camera_id, DeviceStatus.STREAMING if self.opened
                            else DeviceStatus.DISCONNECTED)


def test_registry_owns_camera_lifecycle():
    registry = DeviceRegistry()
    camera = FakeCamera()
    registry.register(camera)
    registry.connect("cam-a")
    assert registry.snapshot()[0].status is DeviceStatus.STREAMING
    registry.disconnect("cam-a")
    assert registry.snapshot()[0].status is DeviceStatus.DISCONNECTED
