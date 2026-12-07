from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from vectra.core.interfaces import VideoFrame
from vectra.core.models import Pose3D
from vectra.sync.synchronizer import FrameSynchronizer
from vectra.vision.contracts import PoseDetector, PoseObservation


class PoseReconstructor(Protocol):
    """Converts calibrated, synchronized 2D observations into a 3D pose."""

    def reconstruct(self, observations: tuple[PoseObservation, ...], *,
                    timestamp_ns: int, skew_ns: int) -> Pose3D | None: ...


@dataclass(frozen=True, slots=True)
class TrackingResult:
    pose: Pose3D | None
    observations: tuple[PoseObservation, ...]
    synchronized: bool
    reason: str


class TrackingEngine:
    """Coordinates detector, synchronizer, and calibrated reconstruction.

    Algorithms are injected through protocols so CPU, GPU, and test backends
    can be swapped without changing the application or UI.
    """

    def __init__(self, detector: PoseDetector, reconstructor: PoseReconstructor,
                 synchronizer: FrameSynchronizer) -> None:
        self.detector = detector
        self.reconstructor = reconstructor
        self.synchronizer = synchronizer

    def ingest(self, frame: VideoFrame) -> TrackingResult:
        self.synchronizer.push(frame)
        group = self.synchronizer.pop_group()
        if group is None:
            return TrackingResult(None, (), False, "Waiting for synchronized camera frames.")
        observations: list[PoseObservation] = []
        for synchronized_frame in group.frames:
            observations.extend(self.detector.detect(synchronized_frame))
        if not observations:
            return TrackingResult(None, (), True, "No body pose detected in synchronized frames.")
        pose = self.reconstructor.reconstruct(tuple(observations),
                                              timestamp_ns=group.timestamp_ns,
                                              skew_ns=group.skew_ns)
        if pose is None:
            return TrackingResult(None, tuple(observations), True,
                                  "3D reconstruction did not produce a valid pose.")
        return TrackingResult(pose, tuple(observations), True, "3D pose reconstructed.")
