from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from vectra.calibration.models import CameraExtrinsics, CameraIntrinsics, CalibrationError
from vectra.core.models import Keypoint3D, Vec3


class TriangulationError(ValueError):
    """Raised when image observations cannot produce a reliable 3D point."""


@dataclass(frozen=True, slots=True)
class ImageKeypointObservation:
    camera_id: str
    name: str
    x: float
    y: float
    confidence: float

    def __post_init__(self) -> None:
        if not self.camera_id.strip() or not self.name.strip():
            raise ValueError("Camera ID and keypoint name are required.")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Keypoint confidence must be between 0 and 1.")


@dataclass(frozen=True, slots=True)
class TriangulatedKeypoint:
    keypoint: Keypoint3D
    reprojection_error_px: float
    camera_count: int


def triangulate_keypoint(
    observations: Iterable[ImageKeypointObservation],
    intrinsics: Mapping[str, CameraIntrinsics],
    extrinsics: Mapping[str, CameraExtrinsics],
    *,
    minimum_confidence: float = 0.25,
    maximum_reprojection_error_px: float = 8.0,
    cv2_module: Any | None = None,
    numpy_module: Any | None = None,
) -> TriangulatedKeypoint:
    """Triangulate one named joint from two or more calibrated camera views."""
    if maximum_reprojection_error_px <= 0:
        raise ValueError("maximum_reprojection_error_px must be positive.")
    if not 0.0 <= minimum_confidence <= 1.0:
        raise ValueError("minimum_confidence must be between 0 and 1.")

    usable = [
        item
        for item in observations
        if item.confidence >= minimum_confidence
        and item.camera_id in intrinsics
        and item.camera_id in extrinsics
    ]
    if len(usable) < 2:
        raise TriangulationError(
            "At least two confident observations with valid camera calibration are required."
        )
    names = {item.name for item in usable}
    if len(names) != 1:
        raise TriangulationError("All observations must describe the same keypoint.")
    camera_ids = [item.camera_id for item in usable]
    if len(set(camera_ids)) != len(camera_ids):
        raise TriangulationError("Only one observation per camera is allowed.")

    if numpy_module is None:
        try:
            import numpy as np
        except ImportError as exc:
            raise TriangulationError("NumPy is required for 3D triangulation.") from exc
        numpy_module = np
    if cv2_module is None:
        try:
            import cv2  # type: ignore[import-not-found]
        except ImportError as exc:
            raise TriangulationError("OpenCV is required for 3D triangulation.") from exc
        cv2_module = cv2

    np = numpy_module
    cv2 = cv2_module
    usable.sort(key=lambda item: item.confidence, reverse=True)
    first, second = usable[:2]
    projection_matrices = []
    for observation in (first, second):
        camera_intrinsics = intrinsics[observation.camera_id]
        camera_extrinsics = extrinsics[observation.camera_id]
        rotation = np.asarray(
            camera_extrinsics.world_to_camera_rotation, dtype=np.float64
        ).reshape(3, 3)
        translation = np.asarray(
            camera_extrinsics.world_to_camera_translation_m, dtype=np.float64
        ).reshape(3, 1)
        camera_matrix = np.asarray(
            camera_intrinsics.camera_matrix, dtype=np.float64
        ).reshape(3, 3)
        projection_matrices.append(camera_matrix @ np.hstack((rotation, translation)))

    image_points_a = np.asarray([[first.x], [first.y]], dtype=np.float64)
    image_points_b = np.asarray([[second.x], [second.y]], dtype=np.float64)
    homogeneous = cv2.triangulatePoints(
        projection_matrices[0],
        projection_matrices[1],
        image_points_a,
        image_points_b,
    ).reshape(4)
    scale = float(homogeneous[3])
    if abs(scale) < 1e-9:
        raise TriangulationError("Triangulation produced a point at infinity.")
    position = homogeneous[:3] / scale
    world_point = np.asarray([position], dtype=np.float64)

    errors: list[float] = []
    for observation in usable:
        camera_intrinsics = intrinsics[observation.camera_id]
        camera_extrinsics = extrinsics[observation.camera_id]
        rotation = np.asarray(
            camera_extrinsics.world_to_camera_rotation, dtype=np.float64
        ).reshape(3, 3)
        translation = np.asarray(
            camera_extrinsics.world_to_camera_translation_m, dtype=np.float64
        ).reshape(3, 1)
        rotation_vector, _jacobian = cv2.Rodrigues(rotation)
        camera_matrix = np.asarray(
            camera_intrinsics.camera_matrix, dtype=np.float64
        ).reshape(3, 3)
        distortion = np.asarray(
            camera_intrinsics.distortion_coefficients, dtype=np.float64
        ).reshape(-1, 1)
        projected, _jacobian = cv2.projectPoints(
            world_point,
            rotation_vector,
            translation,
            camera_matrix,
            distortion,
        )
        projected_point = projected.reshape(2)
        error_x = float(projected_point[0]) - observation.x
        error_y = float(projected_point[1]) - observation.y
        errors.append((error_x * error_x + error_y * error_y) ** 0.5)

    mean_error = sum(errors) / len(errors)
    if mean_error > maximum_reprojection_error_px:
        raise TriangulationError(
            f"Mean reprojection error {mean_error:.2f}px exceeds "
            f"the {maximum_reprojection_error_px:.2f}px limit."
        )

    keypoint = Keypoint3D(
        name=first.name,
        position=Vec3(float(position[0]), float(position[1]), float(position[2])),
        confidence=sum(item.confidence for item in usable) / len(usable),
        source_cameras=tuple(item.camera_id for item in usable),
    )
    return TriangulatedKeypoint(
        keypoint=keypoint,
        reprojection_error_px=mean_error,
        camera_count=len(usable),
    )
