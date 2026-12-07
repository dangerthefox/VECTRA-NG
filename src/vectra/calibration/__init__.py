"""Calibration models and marker detection."""

from vectra.calibration.aruco import (
    ArucoMarkerDetector,
    ArucoUnavailableError,
    MarkerObservation,
    MultiDictionaryArucoDetector,
)
from vectra.calibration.extrinsics import estimate_camera_extrinsics
from vectra.calibration.store import CalibrationStore
from vectra.calibration.models import (
    CalibrationError,
    CameraExtrinsics,
    CameraIntrinsics,
    RoomMarkerDefinition,
)

__all__ = [
    "CalibrationStore",
    "CalibrationProfile",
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
