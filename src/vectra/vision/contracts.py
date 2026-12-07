from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from vectra.core.interfaces import VideoFrame
from vectra.core.models import Keypoint2D


@dataclass(frozen=True, slots=True)
class PoseObservation:
    camera_id: str
    timestamp_ns: int
    keypoints: tuple[Keypoint2D, ...]
    subject_id: str = "primary"


class PoseDetector(Protocol):
    """Produces per-camera 2D body observations; never claims to produce 3D."""

    def detect(self, frame: VideoFrame) -> tuple[PoseObservation, ...]: ...
