from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class DeviceStatus(StrEnum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    STREAMING = "streaming"
    DEGRADED = "degraded"
    ERROR = "error"


class CalibrationStatus(StrEnum):
    MISSING = "missing"
    INTRINSICS_ONLY = "intrinsics_only"
    ROOM_UNCALIBRATED = "room_uncalibrated"
    VALID = "valid"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class Vec2:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Vec3:
    x: float
    y: float
    z: float


@dataclass(frozen=True, slots=True)
class Keypoint2D:
    name: str
    position: Vec2
    confidence: float


@dataclass(frozen=True, slots=True)
class Keypoint3D:
    name: str
    position: Vec3
    confidence: float
    source_cameras: tuple[str, ...] = ()
    orientation_euler_deg: Vec3 | None = None


@dataclass(frozen=True, slots=True)
class CameraHealth:
    camera_id: str
    status: DeviceStatus
    fps: float = 0.0
    latency_ms: float | None = None
    dropped_frames: int = 0
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Pose3D:
    timestamp_ns: int
    keypoints: tuple[Keypoint3D, ...]
    calibration_status: CalibrationStatus
    synchronized: bool
    quality: float
    metadata: Mapping[str, str] = field(default_factory=dict)

    @property
    def is_publishable(self) -> bool:
        return (
            self.calibration_status is CalibrationStatus.VALID
            and self.synchronized
            and bool(self.keypoints)
            and self.quality > 0.0
        )
