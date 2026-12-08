from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from vectra.calibration.aruco import MarkerObservation
from vectra.calibration.models import (
    CalibrationError,
    CameraExtrinsics,
    CameraIntrinsics,
    RoomMarkerDefinition,
)


def estimate_camera_extrinsics(
    camera_id: str,
    observations: Iterable[MarkerObservation],
    marker_definitions: Iterable[RoomMarkerDefinition],
    intrinsics: CameraIntrinsics,
    *,
    cv2_module: Any | None = None,
    numpy_module: Any | None = None,
) -> CameraExtrinsics:
    """Estimate camera pose in the room frame from known marker corner positions."""
    if intrinsics.camera_id != camera_id:
        raise CalibrationError("Intrinsics camera ID does not match the requested camera.")

    definitions = {
        (definition.dictionary_name, definition.marker_id): definition
        for definition in marker_definitions
    }
    object_points: list[tuple[float, float, float]] = []
    image_points: list[tuple[float, float]] = []
    marker_ids: list[int] = []
    for observation in observations:
        definition = definitions.get((observation.dictionary_name, observation.marker_id))
        if definition is None:
            continue
        if len(observation.corners) != 4:
            continue
        object_points.extend(definition.corners_world_m)
        image_points.extend(observation.corners)
        marker_ids.append(observation.marker_id)

    if len(object_points) < 4:
        raise CalibrationError(
            "At least one fully observed, known room marker is required."
        )

    if numpy_module is None:
        try:
            import numpy as np
        except ImportError as exc:
            raise CalibrationError("NumPy is required for camera pose estimation.") from exc
        numpy_module = np
    if cv2_module is None:
        try:
            import cv2  # type: ignore[import-not-found]
        except ImportError as exc:
            raise CalibrationError("OpenCV is required for camera pose estimation.") from exc
        cv2_module = cv2

    np = numpy_module
    cv2 = cv2_module
    object_array = np.asarray(object_points, dtype=np.float64)
    image_array = np.asarray(image_points, dtype=np.float64)
    camera_matrix = np.asarray(intrinsics.camera_matrix, dtype=np.float64).reshape(3, 3)
    distortion = np.asarray(
        intrinsics.distortion_coefficients, dtype=np.float64
    ).reshape(-1, 1)

    solved, rotation_vector, translation_vector = cv2.solvePnP(
        object_array,
        image_array,
        camera_matrix,
        distortion,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not solved:
        raise CalibrationError("OpenCV could not solve the camera's room pose.")

    projected, _jacobian = cv2.projectPoints(
        object_array,
        rotation_vector,
        translation_vector,
        camera_matrix,
        distortion,
    )
    projected_array = projected.reshape(-1, 2)
    errors = projected_array - image_array
    reprojection_error = float(np.sqrt(np.mean(np.sum(errors * errors, axis=1))))

    rotation_matrix, _jacobian = cv2.Rodrigues(rotation_vector)
    rotation = rotation_matrix.reshape(3, 3)
    translation = translation_vector.reshape(3, 1)
    camera_to_world = rotation.T
    camera_position = (-camera_to_world @ translation).reshape(3)

    return CameraExtrinsics(
        camera_id=camera_id,
        world_to_camera_rotation=tuple(float(value) for value in rotation.flatten()),
        world_to_camera_translation_m=(
            float(translation[0, 0]),
            float(translation[1, 0]),
            float(translation[2, 0]),
        ),
        camera_position_world_m=(
            float(camera_position[0]),
            float(camera_position[1]),
            float(camera_position[2]),
        ),
        reprojection_error_px=reprojection_error,
        marker_ids=tuple(sorted(set(marker_ids))),
    )
