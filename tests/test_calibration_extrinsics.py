from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from vectra.calibration.aruco import MarkerObservation
from vectra.calibration.extrinsics import estimate_camera_extrinsics
from vectra.calibration.models import (
    CalibrationError,
    CameraIntrinsics,
    RoomMarkerDefinition,
)


class FakeCV2:
    SOLVEPNP_ITERATIVE = 0

    def __init__(self, projected: Any) -> None:
        self.projected = projected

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
        return self.projected.reshape(-1, 1, 2), None

    def Rodrigues(self, rotation_vector: Any) -> tuple[Any, None]:
        return np.eye(3), None


def make_intrinsics() -> CameraIntrinsics:
    return CameraIntrinsics(
        camera_id="cam-a",
        image_width=1280,
        image_height=720,
        camera_matrix=(900.0, 0.0, 640.0, 0.0, 900.0, 360.0, 0.0, 0.0, 1.0),
        distortion_coefficients=(0.0, 0.0, 0.0, 0.0, 0.0),
        reprojection_error_px=0.2,
    )


def test_intrinsics_validate_camera_matrix_and_dimensions() -> None:
    with pytest.raises(CalibrationError, match="9 values"):
        CameraIntrinsics(
            camera_id="cam-a",
            image_width=1280,
            image_height=720,
            camera_matrix=(1.0, 2.0),
            distortion_coefficients=(0.0, 0.0, 0.0, 0.0),
            reprojection_error_px=0.0,
        )


def test_extrinsics_solver_requires_a_known_marker() -> None:
    with pytest.raises(CalibrationError, match="known room marker"):
        estimate_camera_extrinsics(
            "cam-a",
            observations=(),
            marker_definitions=(),
            intrinsics=make_intrinsics(),
        )


def test_extrinsics_solver_returns_camera_pose_and_error() -> None:
    corners = ((100.0, 100.0), (200.0, 100.0), (200.0, 200.0), (100.0, 200.0))
    observation = MarkerObservation(4, "DICT_6X6_250", corners, (150.0, 150.0), 10000.0)
    definition = RoomMarkerDefinition(
        "DICT_6X6_250",
        4,
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)),
    )
    fake_cv2 = FakeCV2(np.array(corners, dtype=np.float64))

    result = estimate_camera_extrinsics(
        "cam-a",
        observations=(observation,),
        marker_definitions=(definition,),
        intrinsics=make_intrinsics(),
        cv2_module=fake_cv2,
        numpy_module=np,
    )

    assert result.camera_id == "cam-a"
    assert result.camera_position_world_m == (0.0, 0.0, -1.0)
    assert result.reprojection_error_px == 0.0
    assert result.marker_ids == (4,)


def test_extrinsics_solver_rejects_intrinsics_from_another_camera() -> None:
    with pytest.raises(CalibrationError, match="does not match"):
        estimate_camera_extrinsics(
            "cam-b",
            observations=(),
            marker_definitions=(),
            intrinsics=make_intrinsics(),
        )
