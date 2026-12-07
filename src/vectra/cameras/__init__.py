"""Camera acquisition contracts and source implementations."""

from vectra.cameras.base import (
    CameraDevice,
    CameraError,
    CameraFrame,
    CameraNotRunningError,
    CameraSource,
    CameraUnavailableError,
)
from vectra.cameras.manager import CameraManager
from vectra.cameras.opencv import OpenCVCameraSource, discover_local_cameras

__all__ = [
    "CameraDevice",
    "CameraError",
    "CameraFrame",
    "CameraManager",
    "CameraNotRunningError",
    "CameraSource",
    "CameraUnavailableError",
    "OpenCVCameraSource",
    "discover_local_cameras",
]
