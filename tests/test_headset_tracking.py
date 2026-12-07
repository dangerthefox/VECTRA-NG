from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from vectra.calibration.aruco import MarkerObservation
from vectra.calibration.models import CameraExtrinsics, CameraIntrinsics
from vectra.core.models import Vec3
from vectra.tracking.headset import (
    HeadsetMarkerConfig,
    HeadsetPose,
    HeadsetPoseEstimator,
    fuse_headset_poses,
)


class FakeCV2:
    SOLVEPNP_IPPE_SQUARE = 0

    def solvePnP(
        self,
        object_points: Any,
        image_points: Any,
        camera_matrix: Any,
        distortion: Any,
        *,
        flags: int,
    ) -> tuple[bool, Any, Any]:
        return True, np.zeros((3, 1)), np.array([[0.0], [0.0], [1.0]])

    def projectPoints(
        self,
        object_points: Any,
        rotation_vector: Any,
        translation_vector: Any,
        camera_matrix: Any,
        distortion: Any,
    ) -> tuple[Any, None]:
        return np.array(
            [[[10.0, 10.0]], [[20.0, 10.0]], [[20.0, 20.0]], [[10.0, 20.0]]]
        ), None

    def Rodrigues(self, rotation_vector: Any) -> tuple[Any, None]:
        return np.eye(3), None


def calibration(camera_id: str) -> tuple[CameraIntrinsics, CameraExtrinsics]:
    intrinsics = CameraIntrinsics(
        camera_id,
        1280,
        720,
        (900.0, 0.0, 640.0, 0.0, 900.0, 360.0, 0.0, 0.0, 1.0),
        (0.0, 0.0, 0.0, 0.0, 0.0),
        0.2,
    )
    extrinsics = CameraExtrinsics(
        camera_id,
        (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
        (0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0),
        0.2,
        (10,),
    )
    return intrinsics, extrinsics


def test_headset_marker_pose_is_transformed_into_room_coordinates() -> None:
    intrinsics, extrinsics = calibration("phone_left")
    observation = MarkerObservation(
        7,
        "DICT_4X4_50",
        ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)),
        (15.0, 15.0),
        100.0,
    )
    estimator = HeadsetPoseEstimator(cv2_module=FakeCV2(), numpy_module=np)

    result = estimator.estimate(
        "phone_left",
        (observation,),
        intrinsics,
        extrinsics,
        HeadsetMarkerConfig(marker_id=7, marker_size_m=0.1),
    )

    assert result is not None
    assert result.position == Vec3(0.0, 0.0, 1.0)
    assert result.orientation_euler_deg == Vec3(0.0, 0.0, 0.0)
    assert result.confidence == 1.0


def test_headset_estimator_ignores_other_marker_ids() -> None:
    intrinsics, extrinsics = calibration("phone_left")
    observation = MarkerObservation(
        8,
        "DICT_4X4_50",
        ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)),
        (15.0, 15.0),
        100.0,
    )
    result = HeadsetPoseEstimator(cv2_module=FakeCV2(), numpy_module=np).estimate(
        "phone_left",
        (observation,),
        intrinsics,
        extrinsics,
        HeadsetMarkerConfig(marker_id=7),
    )

    assert result is None


def test_headset_pose_fusion_averages_positions_and_wrap_safe_angles() -> None:
    first = HeadsetPose(
        "phone_left", 7, Vec3(0.0, 1.0, 0.0), Vec3(0.0, 179.0, 0.0), 0.5, 0.9
    )
    second = HeadsetPose(
        "phone_right", 7, Vec3(2.0, 1.0, 0.0), Vec3(0.0, -179.0, 0.0), 0.5, 0.9
    )

    result = fuse_headset_poses((first, second))

    assert result is not None
    assert result.position == Vec3(1.0, 1.0, 0.0)
    assert abs(abs(result.orientation_euler_deg.y) - 180.0) < 0.01
    assert result.camera_id == "phone_left+phone_right"


def test_headset_rotation_conversion_uses_unity_zxy_euler_order() -> None:
    angle = np.radians(30.0)
    rotation = np.array(
        [
            [np.cos(angle), 0.0, np.sin(angle)],
            [0.0, 1.0, 0.0],
            [-np.sin(angle), 0.0, np.cos(angle)],
        ]
    )

    result = HeadsetPoseEstimator._rotation_to_euler(rotation)

    assert result.x == pytest.approx(0.0)
    assert result.y == pytest.approx(30.0)
    assert result.z == pytest.approx(0.0)
