from __future__ import annotations

import pytest

from vectra.core.models import (
    CalibrationStatus,
    Keypoint3D,
    Pose3D,
    Vec3,
)
from vectra.tracking.postprocessing import (
    CompositePoseProcessor,
    PoseSmoother,
    SkeletonSolver,
)


def pose(timestamp_ns: int, keypoints: tuple[Keypoint3D, ...]) -> Pose3D:
    return Pose3D(
        timestamp_ns=timestamp_ns,
        keypoints=keypoints,
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.9,
    )


def point(name: str, x: float, y: float, z: float = 0.0) -> Keypoint3D:
    return Keypoint3D(name, Vec3(x, y, z), 0.9, ("cam-a", "cam-b"))


def test_pose_smoother_reduces_single_frame_position_jump() -> None:
    smoother = PoseSmoother(time_constant_ms=100.0)
    first = pose(1_000_000_000, (point("hip", 0.0, 1.0),))
    second = pose(1_020_000_000, (point("hip", 1.0, 1.0),))

    smoother.process(first)
    result = smoother.process(second)

    assert result.keypoints[0].position.x == pytest.approx(0.1813, abs=0.001)
    assert result.timestamp_ns == second.timestamp_ns


def test_pose_smoother_resets_after_long_observation_gap() -> None:
    smoother = PoseSmoother(max_gap_ms=100.0)
    smoother.process(pose(1_000_000_000, (point("hip", 0.0, 1.0),)))
    result = smoother.process(pose(1_500_000_000, (point("hip", 1.0, 1.0),)))

    assert result.keypoints[0].position.x == 1.0


def test_skeleton_solver_derives_tracker_anchors_and_rotations() -> None:
    source = pose(
        10,
        (
            point("left_shoulder", -0.2, 1.4),
            point("right_shoulder", 0.2, 1.4),
            point("left_hip", -0.15, 0.9),
            point("right_hip", 0.15, 0.9),
            point("left_elbow", -0.45, 1.1),
            point("right_elbow", 0.45, 1.1),
            point("left_knee", -0.15, 0.5),
            point("right_knee", 0.15, 0.5),
            point("left_ankle", -0.15, 0.05),
            point("right_ankle", 0.15, 0.05),
        ),
    )

    result = SkeletonSolver().process(source)
    points = {item.name: item for item in result.keypoints}

    assert points["hip"].position.y == pytest.approx(0.9)
    assert points["chest"].position.y == pytest.approx(1.4)
    assert points["left_upper_arm"].position.x == pytest.approx(-0.325)
    assert points["left_upper_arm"].orientation_euler_deg is not None
    assert points["left_knee"].orientation_euler_deg is not None
    assert points["left_ankle"].orientation_euler_deg is not None
    assert points["hip"].orientation_euler_deg is not None


def test_skeleton_solver_preserves_existing_head_orientation() -> None:
    head = Keypoint3D(
        "head",
        Vec3(0.0, 1.7, 0.0),
        0.9,
        orientation_euler_deg=Vec3(0.0, 45.0, 0.0),
    )
    result = SkeletonSolver().process(pose(10, (head,)))

    assert result.keypoints[0].orientation_euler_deg == Vec3(0.0, 45.0, 0.0)


def test_composite_pose_processor_applies_smoothing_then_skeleton() -> None:
    processor = CompositePoseProcessor((PoseSmoother(), SkeletonSolver()))
    source = pose(
        1_000_000_000,
        (
            point("left_shoulder", -0.2, 1.4),
            point("right_shoulder", 0.2, 1.4),
            point("left_hip", -0.15, 0.9),
            point("right_hip", 0.15, 0.9),
        ),
    )

    result = processor.process(source)

    assert "hip" in {item.name for item in result.keypoints}
