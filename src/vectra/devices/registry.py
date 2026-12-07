from __future__ import annotations

from dataclasses import dataclass
from threading import RLock

from vectra.core.interfaces import CameraSource
from vectra.core.models import CameraHealth, DeviceStatus


@dataclass(frozen=True, slots=True)
class DeviceSnapshot:
    camera_id: str
    status: DeviceStatus
    health: CameraHealth


class DeviceRegistry:
    """Owns camera source lifecycles and exposes stable health snapshots.

    The registry deliberately knows nothing about Qt or tracking algorithms.
    A failed camera is isolated: other registered sources remain usable.
    """

    def __init__(self) -> None:
        self._sources: dict[str, CameraSource] = {}
        self._lock = RLock()

    def register(self, source: CameraSource) -> None:
        camera_id = getattr(source, "camera_id", None)
        if not isinstance(camera_id, str) or not camera_id:
            raise ValueError("Camera sources must expose a non-empty camera_id.")
        with self._lock:
            if camera_id in self._sources:
                raise ValueError(f"Camera {camera_id!r} is already registered.")
            self._sources[camera_id] = source

    def unregister(self, camera_id: str) -> None:
        with self._lock:
            source = self._sources.pop(camera_id, None)
        if source is not None:
            source.close()

    def connect(self, camera_id: str) -> None:
        source = self.get_source(camera_id)
        source.open()

    def disconnect(self, camera_id: str) -> None:
        self.get_source(camera_id).close()

    def get_source(self, camera_id: str) -> CameraSource:
        with self._lock:
            try:
                return self._sources[camera_id]
            except KeyError as exc:
                raise KeyError(f"Unknown camera {camera_id!r}.") from exc

    def sources(self) -> tuple[CameraSource, ...]:
        with self._lock:
            return tuple(self._sources.values())

    def snapshot(self) -> tuple[DeviceSnapshot, ...]:
        result = []
        for source in self.sources():
            health = source.health()
            result.append(DeviceSnapshot(health.camera_id, health.status, health))
        return tuple(result)

    def connect_all(self) -> dict[str, str | None]:
        outcomes: dict[str, str | None] = {}
        for source in self.sources():
            camera_id = source.health().camera_id
            try:
                source.open()
                outcomes[camera_id] = None
            except Exception as exc:  # isolate individual camera failures
                outcomes[camera_id] = str(exc)
        return outcomes

    def close_all(self) -> None:
        for source in self.sources():
            try:
                source.close()
            except Exception:
                # Shutdown must continue even if one driver fails to release.
                continue
