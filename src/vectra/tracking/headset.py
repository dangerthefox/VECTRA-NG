from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from vectra.calibration.aruco import MarkerObservation
from vectra.calibration.models import CalibrationError, CameraExtrinsics, CameraIntrinsics
from vectra.core.models import Vec3


@dataclass(frozen=True, slots=True)
class HeadsetMarkerConfig:
    dictionary_name: str = "DICT_4X4_50"
    marker_id: int = 0
    marker_size_m: float = 0.1
    marker_to_head_offset_m: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        if self.marker_id < 0:
            raise ValueError("Headset marker ID cannot be negative.")
        if not math.isfinite(self.marker_size_m) or self.marker_size_m <= 0:
            raise ValueError("Headset marker size must be positive and finite.")
        if len(self.marker_to_head_offset_m) != 3 or not all(
            math.isfinite(value) for value in self.marker_to_head_offset_m
        ):
            raise ValueError("Headset marker offset must contain three finite XYZ values.")


@dataclass(frozen=True, slots=True)
class HeadsetPose:
    camera_id: str
    marker_id: int
    position: Vec3
    orientation_euler_deg: Vec3
    reprojection_error_px: float
    confidence: float


class HeadsetPoseEstimator:
    """Estimate a rigid headset marker pose in the calibrated room frame."""

    def __init__(
        self,
        *,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
    ) -> None:
        self._cv2 = cv2_module
        self._numpy = numpy_module

    def estimate(
        self,
        camera_id: str,
        observations: tuple[MarkerObservation, ...],
        intrinsics: CameraIntrinsics,
        extrinsics: CameraExtrinsics,
        config: HeadsetMarkerConfig,
    ) -> HeadsetPose | None:
        if intrinsics.camera_id != camera_id or extrinsics.camera_id != camera_id:
            raise CalibrationError("Headset camera calibration IDs do not match.")
        observation = next(
            (
                item
                for item in observations
                if item.dictionary_name == config.dictionary_name
                and item.marker_id == config.marker_id
            ),
            None,
        )
        if observation is None:
            return None

        cv2, np = self._get_modules()
        half = config.marker_size_m / 2
        object_points = np.asarray(
            (
                (-half, half, 0.0),
                (half, half, 0.0),
                (half, -half, 0.0),
                (-half, -half, 0.0),
            ),
            dtype=np.float64,
        )
        image_points = np.asarray(observation.corners, dtype=np.float64)
        camera_matrix = np.asarray(intrinsics.camera_matrix, dtype=np.float64).reshape(3, 3)
        distortion = np.asarray(
            intrinsics.distortion_coefficients, dtype=np.float64
        ).reshape(-1, 1)
        solved, rotation_vector, translation_vector = cv2.solvePnP(
            object_points,
            image_points,
            camera_matrix,
            distortion,
            flags=cv2.SOLVEPNP_IPPE_SQUARE,
        )
        if not solved:
            return None

        projected, _jacobian = cv2.projectPoints(
            object_points,
            rotation_vector,
            translation_vector,
            camera_matrix,
            distortion,
        )
        projected_points = projected.reshape(-1, 2)
        errors = projected_points - image_points
        reprojection_error = float(np.sqrt(np.mean(np.sum(errors * errors, axis=1))))

        marker_to_camera, _jacobian = cv2.Rodrigues(rotation_vector)
        world_to_camera = np.asarray(
            extrinsics.world_to_camera_rotation, dtype=np.float64
        ).reshape(3, 3)
        translation_world_to_camera = np.asarray(
            extrinsics.world_to_camera_translation_m, dtype=np.float64
        ).reshape(3, 1)
        camera_to_world = world_to_camera.T
        marker_to_world = camera_to_world @ marker_to_camera
        marker_position_camera = translation_vector.reshape(3, 1)
        marker_position_world = camera_to_world @ (
            marker_position_camera - translation_world_to_camera
        )
        marker_offset = np.asarray(
            config.marker_to_head_offset_m, dtype=np.float64
        ).reshape(3, 1)
        head_position_world = marker_position_world + marker_to_world @ marker_offset
        orientation = self._rotation_to_euler(marker_to_world)

        confidence = max(0.0, min(1.0, 1.0 - reprojection_error / 5.0))
        return HeadsetPose(
            camera_id=camera_id,
            marker_id=config.marker_id,
            position=Vec3(
                float(head_position_world[0, 0]),
                float(head_position_world[1, 0]),
                float(head_position_world[2, 0]),
            ),
            orientation_euler_deg=orientation,
            reprojection_error_px=reprojection_error,
            confidence=confidence,
        )

    def _get_modules(self) -> tuple[Any, Any]:
        if self._cv2 is None:
            try:
                import cv2  # type: ignore[import-not-found]
            except ImportError as exc:
                raise CalibrationError("OpenCV is required for headset pose estimation.") from exc
            self._cv2 = cv2
        if self._numpy is None:
            try:
                import numpy as np
            except ImportError as exc:
                raise CalibrationError("NumPy is required for headset pose estimation.") from exc
            self._numpy = np
        return self._cv2, self._numpy

    @staticmethod
    def _rotation_to_euler(rotation: Any) -> Vec3:
        r00, r01, r02 = (float(value) for value in rotation[0])
        r10, r11, r12 = (float(value) for value in rotation[1])
        _r20, _r21, r22 = (float(value) for value in rotation[2])
        pitch = math.asin(max(-1.0, min(1.0, -r12)))
        cosine_pitch = math.cos(pitch)
        if abs(cosine_pitch) > 1e-6:
            yaw = math.atan2(r02, r22)
            roll = math.atan2(r10, r11)
        else:
            roll = 0.0
            yaw = (
                math.atan2(r01, r00)
                if pitch > 0
                else math.atan2(-r01, r00)
            )
        return Vec3(
            math.degrees(pitch),
            math.degrees(yaw),
            math.degrees(roll),
        )


def fuse_headset_poses(poses: tuple[HeadsetPose, ...]) -> HeadsetPose | None:
    """Confidence-weight headset estimates from multiple calibrated cameras."""
    if not poses:
        return None
    weights = tuple(1.0 / max(pose.reprojection_error_px, 0.1) for pose in poses)
    total_weight = sum(weights)
    x = sum(pose.position.x * weight for pose, weight in zip(poses, weights, strict=True)) / total_weight
    y = sum(pose.position.y * weight for pose, weight in zip(poses, weights)) / total_weight
    z = sum(pose.position.z * weight for pose, weight in zip(poses, weights)) / total_weight

    def average_angle(values: tuple[float, ...]) -> float:
        sine = sum(
            math.sin(math.radians(value)) * weight
            for value, weight in zip(values, weights, strict=True)
        )
        cosine = sum(
            math.cos(math.radians(value)) * weight
            for value, weight in zip(values, weights)
        )
        return math.degrees(math.atan2(sine, cosine))

    orientation = Vec3(
        average_angle(tuple(pose.orientation_euler_deg.x for pose in poses)),
        average_angle(tuple(pose.orientation_euler_deg.y for pose in poses)),
        average_angle(tuple(pose.orientation_euler_deg.z for pose in poses)),
    )
    error = sum(pose.reprojection_error_px * weight for pose, weight in zip(poses, weights)) / total_weight
    confidence = sum(pose.confidence * weight for pose, weight in zip(poses, weights)) / total_weight
    return HeadsetPose(
        camera_id="+".join(sorted(pose.camera_id for pose in poses)),
        marker_id=poses[0].marker_id,
        position=Vec3(x, y, z),
        orientation_euler_deg=orientation,
        reprojection_error_px=error,
        confidence=confidence,
    )
