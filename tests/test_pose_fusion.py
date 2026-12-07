from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from vectra.calibration.models import CameraExtrinsics, CameraIntrinsics
from vectra.cameras.base import CameraFrame
from vectra.cameras.synchronization import SynchronizedFrameSet
from vectra.core.models import Vec2
from vectra.tracking.fusion import PoseFusionEngine, PoseFusionError
from vectra.tracking.pose_detection import DetectedPerson
from vectra.core.models import Keypoint2D


class FakeCV2:
    def triangulatePoints(
        self, projection_a: Any, projection_b: Any, points_a: Any, points_b: Any
    ) -> Any:
        return np.array([[0.0], [0.0], [5.0], [1.0]])

    def Rodrigues(self, rotation: Any) -> tuple[Any, None]:
        return np.zeros((3, 1)), None

    def projectPoints(
        self, world_point: Any, rotation: Any, translation: Any,
        camera_matrix: Any, distortion: Any
    ) -> tuple[Any, None]:
        return np.array([[[0.0, 0.0]]]), None


def calibration(camera_id: str) -> tuple[CameraIntrinsics, CameraExtrinsics]:
    return (
        CameraIntrinsics(
            camera_id, 640, 480,
            (500.0, 0.0, 320.0, 0.0, 500.0, 240.0, 0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0, 0.0, 0.0), 0.1,
        ),
        CameraExtrinsics(
            camera_id,
            (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            0.1,
            (1,),
        ),
    )


def person() -> DetectedPerson:
    points = tuple(
        Keypoint2D(name, Vec2(0.0, 0.0), 0.9)
        for name in ("left_shoulder", "right_shoulder", "left_hip", "right_hip")
    )
    return DetectedPerson(0, points, 0.9)


def frame_set(synchronized: bool = True) -> SynchronizedFrameSet:
    return SynchronizedFrameSet(
        frames=(
            CameraFrame("cam-a", 1, 1_000_000, image=None),
            CameraFrame("cam-b", 1, 2_000_000, image=None),
        ),
        timestamp_ns=1_500_000,
        skew_ns=1_000_000,
        synchronized=synchronized,
        reason="" if synchronized else "test skew",
    )


def make_engine() -> PoseFusionEngine:
    intrinsics_a, extrinsics_a = calibration("cam-a")
    intrinsics_b, extrinsics_b = calibration("cam-b")
    return PoseFusionEngine(
        {"cam-a": intrinsics_a, "cam-b": intrinsics_b},
        {"cam-a": extrinsics_a, "cam-b": extrinsics_b},
        minimum_joint_count=4,
        cv2_module=FakeCV2(),
        numpy_module=np,
    )


def test_fusion_builds_publishable_pose_from_two_cameras() -> None:
    pose = make_engine().fuse(
        frame_set(),
        {"cam-a": person(), "cam-b": person()},
    )

    assert pose.is_publishable
    assert len(pose.keypoints) == 4
    assert pose.quality == pytest.approx(0.9)
    assert pose.metadata["camera_count"] == "2"


def test_fusion_blocks_unsynchronized_frames() -> None:
    with pytest.raises(PoseFusionError, match="not synchronized"):
        make_engine().fuse(
            frame_set(synchronized=False),
            {"cam-a": person(), "cam-b": person()},
        )


def test_fusion_requires_two_camera_people() -> None:
    with pytest.raises(PoseFusionError, match="At least two"):
        make_engine().fuse(frame_set(), {"cam-a": person()})


def test_fusion_requires_calibration_for_every_camera() -> None:
    intrinsics_a, extrinsics_a = calibration("cam-a")
    engine = PoseFusionEngine(
        {"cam-a": intrinsics_a},
        {"cam-a": extrinsics_a},
        cv2_module=FakeCV2(),
        numpy_module=np,
    )
    with pytest.raises(PoseFusionError, match="valid intrinsics and extrinsics"):
        engine.fuse(frame_set(), {"cam-a": person(), "cam-b": person()})
