from __future__ import annotations

import time
from typing import Protocol

from vectra.core.models import Pose3D


class OutputLockedError(RuntimeError):
    """Raised when a pose is not safe to publish to a live tracking adapter."""


class OutputAdapter(Protocol):
    def publish(self, pose: Pose3D) -> None: ...


class LiveOutputGate:
    """Blocks invalid, unsynchronized, or stale poses at the adapter boundary."""

    def __init__(
        self,
        *,
        max_pose_age_ms: float = 250.0,
        max_future_skew_ms: float = 50.0,
    ) -> None:
        if max_pose_age_ms <= 0:
            raise ValueError("max_pose_age_ms must be positive.")
        if max_future_skew_ms < 0:
            raise ValueError("max_future_skew_ms cannot be negative.")
        self._max_pose_age_ns = int(max_pose_age_ms * 1_000_000)
        self._max_future_skew_ns = int(max_future_skew_ms * 1_000_000)

    def publish(
        self,
        pose: Pose3D,
        output: OutputAdapter,
        *,
        now_ns: int | None = None,
    ) -> None:
        if not pose.is_publishable:
            raise OutputLockedError(
                "Live output is locked: valid room calibration, synchronized "
                "observations, a non-empty 3D pose, and positive quality are required."
            )
        if pose.timestamp_ns <= 0:
            raise OutputLockedError("Live output is locked: pose timestamp is invalid.")
        current_time_ns = time.monotonic_ns() if now_ns is None else now_ns
        age_ns = current_time_ns - pose.timestamp_ns
        if age_ns > self._max_pose_age_ns:
            raise OutputLockedError(
                f"Live output is locked: pose is stale by {age_ns / 1_000_000:.1f} ms."
            )
        if age_ns < -self._max_future_skew_ns:
            raise OutputLockedError(
                "Live output is locked: pose timestamp is too far in the future."
            )
        output.publish(pose)
