from __future__ import annotations

import time
from typing import Any

from vectra.cameras.base import CameraDevice, CameraFrame, CameraSource
from vectra.cameras.manager import CameraManager


class FakeImage:
    shape = (480, 640, 3)


class FakeCamera(CameraSource):
    def __init__(self) -> None:
        self._device = CameraDevice("phone_a", "Phone A", "android")
        self._open = False
        self.dropped_frames = 3

    @property
    def device(self) -> CameraDevice:
        return self._device

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def read(self) -> CameraFrame | None:
        return CameraFrame("phone_a", 1, time.monotonic_ns(), FakeImage())

    def close(self) -> None:
        self._open = False


def test_camera_diagnostics_report_status_fps_age_and_drops() -> None:
    manager = CameraManager()
    manager.register(FakeCamera())
    manager.start("phone_a")
    manager.read("phone_a")

    diagnostic = manager.diagnostics()[0]

    assert diagnostic.camera_id == "phone_a"
    assert diagnostic.backend == "android"
    assert diagnostic.status == "streaming"
    assert diagnostic.resolution == "640×480"
    assert diagnostic.frame_age_ms is not None
    assert diagnostic.frame_age_ms >= 0
    assert diagnostic.dropped_frames == 3
