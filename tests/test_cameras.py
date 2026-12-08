from __future__ import annotations

import time
from typing import Any

import pytest

from vectra.cameras.base import (
    CameraDevice,
    CameraFrame,
    CameraNotRunningError,
    CameraSource,
    CameraUnavailableError,
)
from vectra.cameras.manager import CameraManager
from vectra.cameras.opencv import OpenCVCameraSource
from vectra.core.models import DeviceStatus


class FakeCapture:
    def __init__(self, opened: bool = True) -> None:
        self.opened = opened
        self.released = False
        self.reads = 0

    def isOpened(self) -> bool:
        return self.opened and not self.released

    def read(self) -> tuple[bool, Any]:
        self.reads += 1
        return True, {"frame": self.reads}

    def release(self) -> None:
        self.released = True


class FakeCameraSource(CameraSource):
    def __init__(self, camera_id: str, *, fail_open: bool = False) -> None:
        self._device = CameraDevice(camera_id, camera_id, "fake")
        self._open = False
        self.fail_open = fail_open
        self.sequence = 0

    @property
    def device(self) -> CameraDevice:
        return self._device

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        if self.fail_open:
            raise CameraUnavailableError("simulated open failure")
        self._open = True

    def read(self) -> CameraFrame | None:
        if not self._open:
            raise CameraNotRunningError("fake source is stopped")
        self.sequence += 1
        return CameraFrame(
            camera_id=self.device.device_id,
            sequence=self.sequence,
            timestamp_ns=time.monotonic_ns() + self.sequence * 1_000_000,
            image={"sequence": self.sequence},
        )

    def close(self) -> None:
        self._open = False


def test_camera_manager_registers_and_streams_multiple_sources() -> None:
    manager = CameraManager()
    left = FakeCameraSource("phone-left")
    right = FakeCameraSource("phone-right")
    manager.register(left)
    manager.register(right)

    manager.start("phone-left")
    manager.start("phone-right")
    frames = manager.read_all()

    assert set(frames) == {"phone-left", "phone-right"}
    assert frames["phone-left"].sequence == 1
    assert frames["phone-right"].sequence == 1
    assert all(item.status is DeviceStatus.STREAMING for item in manager.health())


def test_camera_manager_rejects_duplicate_ids() -> None:
    manager = CameraManager()
    manager.register(FakeCameraSource("cam-a"))

    with pytest.raises(ValueError, match="already registered"):
        manager.register(FakeCameraSource("cam-a"))


def test_camera_manager_records_open_failure() -> None:
    manager = CameraManager()
    manager.register(FakeCameraSource("cam-fail", fail_open=True))

    with pytest.raises(CameraUnavailableError):
        manager.start("cam-fail")

    status = manager.health()[0]
    assert status.status is DeviceStatus.ERROR
    assert status.detail == "simulated open failure"


def test_camera_manager_stop_disables_frame_reads() -> None:
    manager = CameraManager()
    source = FakeCameraSource("cam-a")
    manager.register(source)
    manager.start("cam-a")
    manager.stop("cam-a")

    assert manager.read("cam-a") is None
    assert manager.health()[0].status is DeviceStatus.DISCONNECTED


def test_opencv_source_uses_injected_capture_and_sequences_frames() -> None:
    capture = FakeCapture()
    source = OpenCVCameraSource(
        CameraDevice("opencv:0", "Camera 0", "opencv", 0),
        capture_factory=lambda index: capture,
    )

    source.open()
    first = source.read()
    second = source.read()

    assert first is not None
    assert second is not None
    assert first.sequence == 1
    assert second.sequence == 2
    assert first.timestamp_ns <= second.timestamp_ns
    source.close()
    assert capture.released


def test_opencv_source_rejects_unavailable_capture() -> None:
    capture = FakeCapture(opened=False)
    source = OpenCVCameraSource(
        CameraDevice("opencv:0", "Camera 0", "opencv", 0),
        capture_factory=lambda index: capture,
    )

    with pytest.raises(CameraUnavailableError):
        source.open()
    assert capture.released
