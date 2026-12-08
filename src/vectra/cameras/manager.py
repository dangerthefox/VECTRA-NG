from __future__ import annotations

import time
from dataclasses import dataclass
from threading import RLock

from vectra.cameras.base import CameraDevice, CameraFrame, CameraSource
from vectra.core.models import CameraHealth, DeviceStatus


@dataclass(frozen=True, slots=True)
class CameraDiagnostic:
    camera_id: str
    backend: str
    status: str
    fps: float
    resolution: str
    frame_age_ms: float | None
    dropped_frames: int
    detail: str


@dataclass(slots=True)
class _CameraRuntime:
    source: CameraSource
    status: DeviceStatus = DeviceStatus.DISCONNECTED
    detail: str = ""
    frames_received: int = 0
    started_at_ns: int | None = None
    last_frame_ns: int | None = None
    last_resolution: str = "—"


class CameraManager:
    """Owns camera sources and provides a consistent multi-camera frame API."""

    def __init__(self) -> None:
        self._cameras: dict[str, _CameraRuntime] = {}
        self._lock = RLock()

    @property
    def camera_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._cameras)

    @property
    def devices(self) -> tuple[CameraDevice, ...]:
        with self._lock:
            return tuple(runtime.source.device for runtime in self._cameras.values())

    def register(self, source: CameraSource) -> None:
        camera_id = source.device.device_id.strip()
        if not camera_id:
            raise ValueError("Camera ID cannot be empty.")
        with self._lock:
            if camera_id in self._cameras:
                raise ValueError(f"Camera '{camera_id}' is already registered.")
            self._cameras[camera_id] = _CameraRuntime(source=source)

    def unregister(self, camera_id: str) -> None:
        with self._lock:
            runtime = self._runtime(camera_id)
            runtime.source.close()
            del self._cameras[camera_id]

    def start(self, camera_id: str) -> None:
        with self._lock:
            runtime = self._runtime(camera_id)
            if runtime.source.is_open:
                runtime.status = DeviceStatus.STREAMING
                return
            runtime.status = DeviceStatus.CONNECTING
            runtime.detail = ""
            try:
                runtime.source.open()
            except Exception as exc:
                runtime.status = DeviceStatus.ERROR
                runtime.detail = str(exc)
                raise
            runtime.status = DeviceStatus.STREAMING
            runtime.frames_received = 0
            runtime.started_at_ns = time.monotonic_ns()
            runtime.last_frame_ns = None

    def stop(self, camera_id: str) -> None:
        with self._lock:
            runtime = self._runtime(camera_id)
            runtime.source.close()
            runtime.status = DeviceStatus.DISCONNECTED
            runtime.started_at_ns = None
            runtime.last_frame_ns = None

    def stop_all(self) -> None:
        with self._lock:
            for runtime in self._cameras.values():
                runtime.source.close()
                runtime.status = DeviceStatus.DISCONNECTED
                runtime.started_at_ns = None
                runtime.last_frame_ns = None

    def read(self, camera_id: str) -> CameraFrame | None:
        with self._lock:
            runtime = self._runtime(camera_id)
            if runtime.status is not DeviceStatus.STREAMING:
                return None
            try:
                frame = runtime.source.read()
            except Exception as exc:
                runtime.status = DeviceStatus.ERROR
                runtime.detail = str(exc)
                runtime.source.close()
                raise
            if frame is not None:
                runtime.frames_received += 1
                runtime.last_frame_ns = frame.timestamp_ns
                shape = getattr(frame.image, "shape", ())
                if len(shape) >= 2:
                    runtime.last_resolution = f"{shape[1]}×{shape[0]}"
            return frame

    def read_all(
        self, camera_ids: tuple[str, ...] | None = None
    ) -> dict[str, CameraFrame]:
        frames: dict[str, CameraFrame] = {}
        with self._lock:
            selected_ids = tuple(self._cameras) if camera_ids is None else camera_ids
            missing = set(selected_ids) - set(self._cameras)
            if missing:
                raise KeyError("Unknown camera(s): " + ", ".join(sorted(missing)))
        for camera_id in selected_ids:
            frame = self.read(camera_id)
            if frame is not None:
                frames[camera_id] = frame
        return frames

    def health(self) -> tuple[CameraHealth, ...]:
        with self._lock:
            return tuple(
                CameraHealth(
                    camera_id=camera_id,
                    status=runtime.status,
                    fps=self._fps(runtime),
                    detail=runtime.detail,
                )
                for camera_id, runtime in self._cameras.items()
            )


    def diagnostics(self) -> tuple[CameraDiagnostic, ...]:
        """Return lightweight live health metrics for every registered camera."""
        now_ns = time.monotonic_ns()
        with self._lock:
            results: list[CameraDiagnostic] = []
            for camera_id, runtime in self._cameras.items():
                age_ms = (
                    max(0.0, (now_ns - runtime.last_frame_ns) / 1_000_000)
                    if runtime.last_frame_ns is not None
                    else None
                )
                results.append(
                    CameraDiagnostic(
                        camera_id=camera_id,
                        backend=runtime.source.device.backend,
                        status=runtime.status.value,
                        fps=self._fps(runtime),
                        resolution=runtime.last_resolution,
                        frame_age_ms=age_ms,
                        dropped_frames=int(getattr(runtime.source, "dropped_frames", 0)),
                        detail=runtime.detail,
                    )
                )
            return tuple(results)

    def _fps(self, runtime: _CameraRuntime) -> float:
        if (
            runtime.started_at_ns is None
            or runtime.last_frame_ns is None
            or runtime.frames_received < 2
        ):
            return 0.0
        elapsed_ns = runtime.last_frame_ns - runtime.started_at_ns
        if elapsed_ns <= 0:
            return 0.0
        return (runtime.frames_received - 1) * 1_000_000_000 / elapsed_ns

    def _runtime(self, camera_id: str) -> _CameraRuntime:
        try:
            return self._cameras[camera_id]
        except KeyError as exc:
            raise KeyError(f"Unknown camera: {camera_id}") from exc
