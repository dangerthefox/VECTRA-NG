from __future__ import annotations

from dataclasses import dataclass


class CalibrationError(ValueError):
    """Raised when calibration inputs are incomplete or inconsistent."""


@dataclass(frozen=True, slots=True)
class CameraIntrinsics:
    camera_id: str
    image_width: int
    image_height: int
    camera_matrix: tuple[float, ...]
    distortion_coefficients: tuple[float, ...]
    reprojection_error_px: float

    def __post_init__(self) -> None:
        if not self.camera_id.strip():
            raise CalibrationError("Camera ID cannot be empty.")
        if self.image_width <= 0 or self.image_height <= 0:
            raise CalibrationError("Image dimensions must be positive.")
        if len(self.camera_matrix) != 9:
            raise CalibrationError("Camera matrix must contain 9 values.")
        if len(self.distortion_coefficients) < 4:
            raise CalibrationError("At least 4 distortion coefficients are required.")
        if self.reprojection_error_px < 0:
            raise CalibrationError("Reprojection error cannot be negative.")


@dataclass(frozen=True, slots=True)
class RoomMarkerDefinition:
    dictionary_name: str
    marker_id: int
    corners_world_m: tuple[tuple[float, float, float], ...]

    def __post_init__(self) -> None:
        if len(self.corners_world_m) != 4:
            raise CalibrationError("A room marker must define exactly four 3D corners.")
        if any(len(point) != 3 for point in self.corners_world_m):
            raise CalibrationError("Every marker corner must be an XYZ coordinate.")


@dataclass(frozen=True, slots=True)
class CameraExtrinsics:
    camera_id: str
    world_to_camera_rotation: tuple[float, ...]
    world_to_camera_translation_m: tuple[float, float, float]
    camera_position_world_m: tuple[float, float, float]
    reprojection_error_px: float
    marker_ids: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.world_to_camera_rotation) != 9:
            raise CalibrationError("Rotation matrix must contain 9 values.")
        if len(self.world_to_camera_translation_m) != 3:
            raise CalibrationError("Translation vector must contain 3 values.")
        if len(self.camera_position_world_m) != 3:
            raise CalibrationError("Camera position must contain 3 values.")
        if self.reprojection_error_px < 0:
            raise CalibrationError("Reprojection error cannot be negative.")

@dataclass(frozen=True, slots=True)
class CalibrationProfile:
    profile_id: str
    world_frame: str
    camera_intrinsics: dict[str, CameraIntrinsics]
    camera_extrinsics: dict[str, CameraExtrinsics]
    marker_definitions: tuple[RoomMarkerDefinition, ...]
    created_at_ns: int

    def __post_init__(self) -> None:
        if not self.profile_id or any(
            character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for character in self.profile_id
        ):
            raise CalibrationError("Profile ID may contain only letters, numbers, '_' and '-'.")
        if not self.world_frame.strip():
            raise CalibrationError("World frame name cannot be empty.")
        if self.created_at_ns <= 0:
            raise CalibrationError("Calibration creation timestamp must be positive.")
        for camera_id, intrinsics in self.camera_intrinsics.items():
            if camera_id != intrinsics.camera_id:
                raise CalibrationError("Intrinsics mapping key does not match camera ID.")
        for camera_id, extrinsics in self.camera_extrinsics.items():
            if camera_id != extrinsics.camera_id:
                raise CalibrationError("Extrinsics mapping key does not match camera ID.")

    @property
    def calibrated_camera_ids(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.camera_intrinsics) & set(self.camera_extrinsics)))

    @property
    def is_valid(self) -> bool:
        if len(self.calibrated_camera_ids) < 2:
            return False
        return all(
            self.camera_intrinsics[camera_id].reprojection_error_px <= 5.0
            and self.camera_extrinsics[camera_id].reprojection_error_px <= 5.0
            for camera_id in self.calibrated_camera_ids
        )
