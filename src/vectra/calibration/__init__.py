"""Calibration models and marker detection."""

from vectra.calibration.extrinsics import estimate_camera_extrinsics
from vectra.calibration.models import (
    CalibrationError,
    CameraExtrinsics,
    CameraIntrinsics,
    RoomMarkerDefinition,
)
from vectra.calibration.aruco import (
    ArucoMarkerDetector,
    ArucoUnavailableError,
    MarkerObservation,
    MultiDictionaryArucoDetector,
)

__all__ = [
    "CalibrationError",
    "CameraExtrinsics",
    "CameraIntrinsics",
    "RoomMarkerDefinition",
    "estimate_camera_extrinsics",
    "ArucoMarkerDetector",
    "ArucoUnavailableError",
    "MarkerObservation",
    "MultiDictionaryArucoDetector",
]
