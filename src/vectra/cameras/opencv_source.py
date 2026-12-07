from __future__ import annotations

import importlib
import time
from typing import Any

from vectra.core.interfaces import CameraSource, VideoFrame
from vectra.core.models import CameraHealth, DeviceStatus


class OpenCVCameraSource(CameraSource):
    """USB webcam or OpenCV-supported stream source.

    OpenCV is imported lazily, so the VECTRA-NG core remains usable without
    installing the optional computer-vision dependencies.
    """

    def __init__(
        self,
        camera_id: str,
        source: int | str = 0,
        *,
        width: int | None = None,
        height: int | None = None,
        fps: float | None = None,
        backend: int | None = None,
    ) -> None:
        self.camera_id = camera_id
        self.source = source
        self.width = width
        self.height = height
        self.fps = fps
        self.backend = backend
        self._capture: Any | None = None
        self._status = DeviceStatus.DISCONNECTED
        self._detail = "Camera has not been opened."
        self._last_frame_ns: int | None = None
        self._frame_count = 0
        self._fps_window_start_ns: int | None = None
        self._measured_fps = 0.0
        self._dropped_frames = 0

    def open(self) -> None:
        if self._capture is not None:
            self.close()

        self._status = DeviceStatus.CONNECTING
        self._detail = "Opening camera source."

        try:
            cv2 = importlib.import_module("cv2")
        except ImportError as exc:
            self._status = DeviceStatus.ERROR
            self._detail = "OpenCV is missing. Install VECTRA-NG with the [vision] extra."
            raise RuntimeError(self._detail) from exc

        try:
            if self.backend is None:
                capture = cv2.VideoCapture(self.source)
            else:
                capture = cv2.VideoCapture(self.source, self.backend)

            if not capture.isOpened():
                capture.release()
                self._status = DeviceStatus.ERROR
                self._detail = f"OpenCV could not open source {self.source!r}."
                raise RuntimeError(self._detail)

            if self.width is not None:
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            if self.height is not None:
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            if self.fps is not None:
                capture.set(cv2.CAP_PROP_FPS, self.fps)

            self._capture = capture
            self._status = DeviceStatus.STREAMING
            self._detail = "Camera opened; waiting for frames."
            self._last_frame_ns = None
            self._frame_count = 0
            self._fps_window_start_ns = None
            self._measured_fps = 0.0
        except Exception:
            if self._status is not DeviceStatus.ERROR:
                self._status = DeviceStatus.ERROR
                self._detail = "Unexpected error while opening camera."
            raise

    def read(self) -> VideoFrame | None:
        if self._capture is None:
            return None

        ok, image = self._capture.read()
        timestamp_ns = time.monotonic_ns()

        if not ok or image is None:
            self._dropped_frames += 1
            self._status = DeviceStatus.DEGRADED
            self._detail = "Camera did not return a frame."
            return None

        height, width = image.shape[:2]
        self._frame_count += 1
        if self._fps_window_start_ns is None:
            self._fps_window_start_ns = timestamp_ns
        else:
            elapsed = (timestamp_ns - self._fps_window_start_ns) / 1_000_000_000
            if elapsed >= 1.0:
                self._measured_fps = self._frame_count / elapsed
                self._frame_count = 0
                self._fps_window_start_ns = timestamp_ns

        self._last_frame_ns = timestamp_ns
        self._status = DeviceStatus.STREAMING
        self._detail = "Receiving frames."
        return VideoFrame(
            camera_id=self.camera_id,
            timestamp_ns=timestamp_ns,
            width=int(width),
            height=int(height),
            payload=image,
        )

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        self._status = DeviceStatus.DISCONNECTED
        self._detail = "Camera is closed."

    def health(self) -> CameraHealth:
        latency_ms = None
        if self._last_frame_ns is not None:
            latency_ms = max(0.0, (time.monotonic_ns() - self._last_frame_ns) / 1_000_000)
        return CameraHealth(
            camera_id=self.camera_id,
            status=self._status,
            fps=self._measured_fps,
            latency_ms=latency_ms,
            dropped_frames=self._dropped_frames,
            detail=self._detail,
        )
