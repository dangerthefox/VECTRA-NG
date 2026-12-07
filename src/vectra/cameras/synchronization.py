from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from statistics import median

from vectra.cameras.base import CameraFrame


@dataclass(frozen=True, slots=True)
class SynchronizedFrameSet:
    frames: tuple[CameraFrame, ...]
    timestamp_ns: int
    skew_ns: int
    synchronized: bool
    reason: str = ""


class FrameSynchronizer:
    """Groups camera frames only when their capture timestamps are sufficiently close."""

    def __init__(self, *, max_skew_ms: float = 20.0, min_cameras: int = 2) -> None:
        if max_skew_ms <= 0:
            raise ValueError("max_skew_ms must be positive.")
        if min_cameras < 2:
            raise ValueError("min_cameras must be at least 2.")
        self.max_skew_ns = int(max_skew_ms * 1_000_000)
        self.min_cameras = min_cameras

    def synchronize(
        self, frames: Mapping[str, CameraFrame]
    ) -> SynchronizedFrameSet:
        ordered = tuple(sorted(frames.values(), key=lambda frame: frame.timestamp_ns))
        if len(ordered) < self.min_cameras:
            return SynchronizedFrameSet(
                frames=ordered,
                timestamp_ns=0,
                skew_ns=0,
                synchronized=False,
                reason=f"Need at least {self.min_cameras} camera frames.",
            )

        if any(camera_id != frame.camera_id for camera_id, frame in frames.items()):
            return SynchronizedFrameSet(
                frames=ordered,
                timestamp_ns=0,
                skew_ns=0,
                synchronized=False,
                reason="Frame camera IDs do not match their mapping keys.",
            )

        timestamps = [frame.timestamp_ns for frame in ordered]
        skew_ns = timestamps[-1] - timestamps[0]
        timestamp_ns = int(median(timestamps))
        if skew_ns > self.max_skew_ns:
            return SynchronizedFrameSet(
                frames=ordered,
                timestamp_ns=timestamp_ns,
                skew_ns=skew_ns,
                synchronized=False,
                reason=(
                    f"Camera frame skew {skew_ns / 1_000_000:.2f} ms exceeds "
                    f"the {self.max_skew_ns / 1_000_000:.2f} ms limit."
                ),
            )
        return SynchronizedFrameSet(
            frames=ordered,
            timestamp_ns=timestamp_ns,
            skew_ns=skew_ns,
            synchronized=True,
        )
