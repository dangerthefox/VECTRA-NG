from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from vectra.calibration.models import CameraExtrinsics, CameraIntrinsics
from vectra.tracking.triangulation import (
    ImageKeypointObservation,
    TriangulationError,
    triangulate_keypoint,
)


class FakeCV2:
    def triangulatePoints(
        self,
        projection_a: Any,
        projection_b: Any,
        points_a: Any,
        points_b: Any,
    ) -> Any:
        return np.array([[0.0], [0.0], [5.0], [1.0]])

    def Rodrigues(self, rotation: Any) -> tuple[Any, None]:
        return np.zeros((3, 1)), None

    def projectPoints(
        self,
        world_point: Any,
        rotation: Any,
        translation: Any,
        camera_matrix: Any,
        distortion: Any,
    ) -> tuple[Any, None]:
        return np.array([[[0.0, 0.0]]]), None


def calibration(camera_id: str) -> tuple[CameraIntrinsics, CameraExtrinsics]:
    return (
        CameraIntrinsics(
            camera_id=camera_id,
            image_width=640,
            image_height=480,
            camera_matrix=(500.0, 0.0, 320.0, 0.0, 500.0, 240.0, 0.0, 0.0, 1.0),
            distortion_coefficients=(0.0, 0.0, 0.0, 0.0, 0.0),
            reprojection_error_px=0.1,
        ),
        CameraExtrinsics(
            camera_id=camera_id,
            world_to_camera_rotation=(
                1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0
            ),
            world_to_camera_translation_m=(0.0, 0.0, 0.0),
            camera_position_world_m=(0.0, 0.0, 0.0),
            reprojection_error_px=0.1,
            marker_ids=(1,),
        ),
    )


def test_triangulation_returns_normalized_3d_keypoint() -> None:
    intrinsics_a, extrinsics_a = calibration("cam-a")
    intrinsics_b, extrinsics_b = calibration("cam-b")
    result = triangulate_keypoint(
        (
            ImageKeypointObservation("cam-a", "hip", 0.0, 0.0, 0.9),
            ImageKeypointObservation("cam-b", "hip", 0.0, 0.0, 0.8),
        ),
        {"cam-a": intrinsics_a, "cam-b": intrinsics_b},
        {"cam-a": extrinsics_a, "cam-b": extrinsics_b},
        cv2_module=FakeCV2(),
        numpy_module=np,
    )

    assert result.keypoint.position.z == 5.0
    assert result.keypoint.confidence == pytest.approx(0.85)
    assert result.camera_count == 2
    assert result.reprojection_error_px == 0.0


def test_triangulation_requires_two_calibrated_views() -> None:
    with pytest.raises(TriangulationError, match="At least two"):
        triangulate_keypoint(
            (ImageKeypointObservation("cam-a", "hip", 10.0, 20.0, 0.9),),
            {},
            {},
        )


def test_triangulation_rejects_mixed_keypoint_names() -> None:
    intrinsics_a, extrinsics_a = calibration("cam-a")
    intrinsics_b, extrinsics_b = calibration("cam-b")
    with pytest.raises(TriangulationError, match="same keypoint"):
        triangulate_keypoint(
            (
                ImageKeypointObservation("cam-a", "hip", 0.0, 0.0, 0.9),
                ImageKeypointObservation("cam-b", "knee", 0.0, 0.0, 0.9),
            ),
            {"cam-a": intrinsics_a, "cam-b": intrinsics_b},
            {"cam-a": extrinsics_a, "cam-b": extrinsics_b},
            cv2_module=FakeCV2(),
            numpy_module=np,
        )
