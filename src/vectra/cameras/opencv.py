from __future__ import annotations

import sys
import time
from collections.abc import Callable
from typing import Any, Protocol

from vectra.cameras.base import (
    CameraDevice,
    CameraFrame,
    CameraNotRunningError,
    CameraUnavailableError,
)


class CaptureHandle(Protocol):
    def isOpened(self) -> bool: ...
    def read(self) -> tuple[bool, Any]: ...
    def release(self) -> None: ...


CaptureFactory = Callable[[int], CaptureHandle]


class OpenCVCameraSource:
    """USB/webcam source backed by OpenCV, imported only when opened."""

    def __init__(
        self,
        device: CameraDevice,
        *,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        if device.index is None:
            raise ValueError("OpenCV camera devices require a numeric index.")
        self._device = device
        self._capture_factory = capture_factory
        self._capture: CaptureHandle | None = None
        self._sequence = 0

    @property
    def device(self) -> CameraDevice:
        return self._device

    @property
    def is_open(self) -> bool:
        return self._capture is not None and self._capture.isOpened()

    def _make_capture(self) -> CaptureHandle:
        if self._capture_factory is not None:
            return self._capture_factory(self._device.index or 0)

        import cv2  # type: ignore[import-not-found]

        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        return cv2.VideoCapture(self._device.index, backend)

    def open(self) -> None:
        if self.is_open:
            return
        capture = self._make_capture()
        if not capture.isOpened():
            capture.release()
            raise CameraUnavailableError(
                f"Could not open camera '{self._device.device_id}'."
            )
        self._capture = capture
        self._sequence = 0

    def read(self) -> CameraFrame | None:
        if not self.is_open or self._capture is None:
            raise CameraNotRunningError(
                f"Camera '{self._device.device_id}' is not running."
            )
        ok, image = self._capture.read()
        if not ok:
            return None
        self._sequence += 1
        return CameraFrame(
            camera_id=self._device.device_id,
            sequence=self._sequence,
            timestamp_ns=time.monotonic_ns(),
            image=image,
        )

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None


def discover_local_cameras(max_devices: int = 10) -> tuple[CameraDevice, ...]:
    """Probe local OpenCV camera indices. Returns an empty tuple without OpenCV."""
    if max_devices < 1:
        raise ValueError("max_devices must be at least 1.")
    try:
        import cv2  # type: ignore[import-not-found]
    except ImportError:
        return ()

    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    devices: list[CameraDevice] = []
    for index in range(max_devices):
        capture = cv2.VideoCapture(index, backend)
        try:
            if capture.isOpened():
                devices.append(
                    CameraDevice(
                        device_id=f"opencv:{index}",
                        name=f"Camera {index}",
                        backend="opencv",
                        index=index,
                    )
                )
        finally:
            capture.release()
    return tuple(devices)
