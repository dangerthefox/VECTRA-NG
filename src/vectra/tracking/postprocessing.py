from __future__ import annotations

import math
from dataclasses import replace
from typing import Protocol

from vectra.core.models import Keypoint3D, Pose3D, Vec3


class PoseProcessor(Protocol):
    def process(self, pose: Pose3D) -> Pose3D: ...


class PoseSmoother:
    """Time-aware exponential smoothing for noisy fused joint positions."""

    def __init__(self, *, time_constant_ms: float = 80.0, max_gap_ms: float = 250.0) -> None:
        if time_constant_ms <= 0 or max_gap_ms <= 0:
            raise ValueError("Smoothing time constants must be positive.")
        self._time_constant_s = time_constant_ms / 1000.0
        self._max_gap_ns = int(max_gap_ms * 1_000_000)
        self._previous_timestamp_ns: int | None = None
        self._previous_points: dict[str, Keypoint3D] = {}

    def process(self, pose: Pose3D) -> Pose3D:
        previous_timestamp = self._previous_timestamp_ns
        if previous_timestamp is None:
            self._remember(pose)
            return pose

        delta_ns = pose.timestamp_ns - previous_timestamp
        if delta_ns <= 0 or delta_ns > self._max_gap_ns:
            self._remember(pose)
            return pose

        delta_s = delta_ns / 1_000_000_000
        alpha = 1.0 - math.exp(-delta_s / self._time_constant_s)
        smoothed: list[Keypoint3D] = []
        for current in pose.keypoints:
            previous = self._previous_points.get(current.name)
            if previous is None:
                smoothed.append(current)
                continue
            position = Vec3(
                previous.position.x + alpha * (current.position.x - previous.position.x),
                previous.position.y + alpha * (current.position.y - previous.position.y),
                previous.position.z + alpha * (current.position.z - previous.position.z),
            )
            smoothed.append(
                replace(
                    current,
                    position=position,
                    orientation_euler_deg=(
                        current.orientation_euler_deg
                        if current.orientation_euler_deg is not None
                        else previous.orientation_euler_deg
                    ),
                )
            )

        result = replace(pose, keypoints=tuple(smoothed))
        self._remember(result)
        return result

    def reset(self) -> None:
        self._previous_timestamp_ns = None
        self._previous_points.clear()

    def _remember(self, pose: Pose3D) -> None:
        self._previous_timestamp_ns = pose.timestamp_ns
        self._previous_points = {point.name: point for point in pose.keypoints}


class SkeletonSolver:
    """Derive tracker anchor points and segment orientations from fused joints."""

    def process(self, pose: Pose3D) -> Pose3D:
        points = {point.name: point for point in pose.keypoints}

        self._add_midpoint(points, "hip", "left_hip", "right_hip")
        self._add_midpoint(points, "chest", "left_shoulder", "right_shoulder")
        self._add_midpoint(points, "left_upper_arm", "left_shoulder", "left_elbow")
        self._add_midpoint(points, "right_upper_arm", "right_shoulder", "right_elbow")

        torso_orientation = self._torso_orientation(points)
        if torso_orientation is not None:
            self._set_orientation(points, "hip", torso_orientation)
            self._set_orientation(points, "chest", torso_orientation)

        self._set_segment_orientation(
            points, "left_upper_arm", "left_shoulder", "left_elbow"
        )
        self._set_segment_orientation(
            points, "right_upper_arm", "right_shoulder", "right_elbow"
        )
        self._set_segment_orientation(points, "left_knee", "left_hip", "left_knee")
        self._set_segment_orientation(points, "right_knee", "right_hip", "right_knee")
        self._set_segment_orientation(points, "left_ankle", "left_knee", "left_ankle")
        self._set_segment_orientation(points, "right_ankle", "right_knee", "right_ankle")

        return replace(pose, keypoints=tuple(points.values()))

    @staticmethod
    def _add_midpoint(
        points: dict[str, Keypoint3D],
        result_name: str,
        first_name: str,
        second_name: str,
    ) -> None:
        if result_name in points:
            return
        first = points.get(first_name)
        second = points.get(second_name)
        if first is None or second is None:
            return
        points[result_name] = Keypoint3D(
            name=result_name,
            position=Vec3(
                (first.position.x + second.position.x) / 2,
                (first.position.y + second.position.y) / 2,
                (first.position.z + second.position.z) / 2,
            ),
            confidence=min(first.confidence, second.confidence),
            source_cameras=tuple(sorted(set(first.source_cameras + second.source_cameras))),
        )

    @classmethod
    def _set_segment_orientation(
        cls,
        points: dict[str, Keypoint3D],
        target_name: str,
        start_name: str,
        end_name: str,
    ) -> None:
        start = points.get(start_name)
        end = points.get(end_name)
        if start is None or end is None:
            return
        direction = Vec3(
            end.position.x - start.position.x,
            end.position.y - start.position.y,
            end.position.z - start.position.z,
        )
        cls._set_orientation(points, target_name, cls._direction_orientation(direction))

    @staticmethod
    def _set_orientation(
        points: dict[str, Keypoint3D], name: str, orientation: Vec3
    ) -> None:
        point = points.get(name)
        if point is not None and point.orientation_euler_deg is None:
            points[name] = replace(point, orientation_euler_deg=orientation)

    @staticmethod
    def _direction_orientation(direction: Vec3) -> Vec3:
        horizontal = math.hypot(direction.x, direction.z)
        yaw = math.degrees(math.atan2(direction.x, direction.z))
        pitch = math.degrees(math.atan2(-direction.y, horizontal))
        return Vec3(pitch, yaw, 0.0)

    @staticmethod
    def _torso_orientation(points: dict[str, Keypoint3D]) -> Vec3 | None:
        left_shoulder = points.get("left_shoulder")
        right_shoulder = points.get("right_shoulder")
        left_hip = points.get("left_hip")
        right_hip = points.get("right_hip")
        if any(
            point is None
            for point in (left_shoulder, right_shoulder, left_hip, right_hip)
        ):
            return None

        assert left_shoulder is not None
        assert right_shoulder is not None
        assert left_hip is not None
        assert right_hip is not None
        side = Vec3(
            right_shoulder.position.x - left_shoulder.position.x,
            right_shoulder.position.y - left_shoulder.position.y,
            right_shoulder.position.z - left_shoulder.position.z,
        )
        shoulder_center = Vec3(
            (left_shoulder.position.x + right_shoulder.position.x) / 2,
            (left_shoulder.position.y + right_shoulder.position.y) / 2,
            (left_shoulder.position.z + right_shoulder.position.z) / 2,
        )
        hip_center = Vec3(
            (left_hip.position.x + right_hip.position.x) / 2,
            (left_hip.position.y + right_hip.position.y) / 2,
            (left_hip.position.z + right_hip.position.z) / 2,
        )
        up = Vec3(
            shoulder_center.x - hip_center.x,
            shoulder_center.y - hip_center.y,
            shoulder_center.z - hip_center.z,
        )
        forward = Vec3(
            side.y * up.z - side.z * up.y,
            side.z * up.x - side.x * up.z,
            side.x * up.y - side.y * up.x,
        )
        horizontal = math.hypot(forward.x, forward.z)
        if horizontal < 1e-6:
            return None
        yaw = math.degrees(math.atan2(forward.x, forward.z))
        pitch = math.degrees(math.atan2(-forward.y, horizontal))
        roll = math.degrees(math.atan2(side.y, math.hypot(side.x, side.z)))
        return Vec3(pitch, yaw, roll)


class CompositePoseProcessor:
    """Apply pose processors in a fixed, testable order."""

    def __init__(self, processors: tuple[PoseProcessor, ...]) -> None:
        self._processors = processors

    def process(self, pose: Pose3D) -> Pose3D:
        for processor in self._processors:
            pose = processor.process(pose)
        return pose

    def reset(self) -> None:
        for processor in self._processors:
            reset = getattr(processor, "reset", None)
            if callable(reset):
                reset()
